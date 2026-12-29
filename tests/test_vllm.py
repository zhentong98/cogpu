"""Offline checks of the exact Python worker sent to Colab by bin/cogpu."""
import ast
import contextlib
import functools
import hashlib
import http.client
import http.server
import io
import json
import os
import pathlib
import re
import select
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch


REMOTE = Path(__file__).resolve().parents[1] / "lib/remote"
SCRIPT = (REMOTE/"launch.py").read_text()
WORKER = SCRIPT.split('worker = r"""', 1)[1].split('"""', 1)[0]


def extract():
    namespace = dict(atomic=False, llama=False, spec=None, pathlib=pathlib, re=re, json=json,
                     record=lambda _: None, report=lambda _: None, sees_images=lambda: True)
    for node in ast.walk(ast.parse(WORKER)):
        if isinstance(node, ast.FunctionDef) and node.name in {"low_budget", "hide_images", "one_system", "file_hash", "mirror", "cache_plan", "execution_args"}:
            exec(textwrap.dedent(ast.get_source_segment(WORKER, node)), namespace)
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "files" for target in node.targets
        ):
            files = ast.literal_eval(node.value)
            namespace["gguf" if any(f.endswith(".gguf") for f in files) else "files"] = files
    return namespace


class WorkerTests(unittest.TestCase):
    def test_remote_code_compiles(self):
        compile(WORKER, "worker.py", "exec")
        blocks = [p.read_text() for p in REMOTE.glob("*.py")]
        self.assertEqual(len(blocks), 4)
        for block in blocks:
            compile(block, "remote.py", "exec")
        self.assertIn('("127.0.0.1",0)', WORKER)

    def test_decode_graph_is_a100_only(self):
        options = extract()["execution_args"]
        flag, config = options("NVIDIA A100-SXM4-40GB, 40960 MiB")
        self.assertEqual(flag, "--compilation-config")
        self.assertEqual(json.loads(config), {
            "mode": 0, "cudagraph_mode": "FULL_DECODE_ONLY",
            "cudagraph_capture_sizes": [1, 2],
        })
        self.assertEqual(options("NVIDIA L4"), ["--enforce-eager", "--cpu-offload-gb", "5"])
        for other in ("NVIDIA RTX PRO 6000", "NVIDIA H100", "unknown"):
            self.assertEqual(options(other), ["--enforce-eager"])

    def test_anthropic_request(self):
        transform = extract()["low_budget"]
        tools = [{"name": "Read"}]
        payload = transform(dict(
            max_tokens=32000, tools=tools, system="system", stream=True,
            thinking={"type": "disabled"}, output_config={"effort": "high", "format": {"type": "json_schema"}},
        ))
        self.assertEqual(payload["thinking"], {"type": "enabled", "budget_tokens": 1024})
        self.assertEqual(payload["chat_template_kwargs"], {"enable_thinking": True, "reasoning_effort": "low"})
        self.assertEqual(payload["output_config"], {"format": {"type": "json_schema"}})
        self.assertEqual((payload["tools"], payload["system"], payload["stream"]), (tools, "system", True))
        self.assertNotIn("thinking", transform({}))  # /count_tokens
        for limit in (1, 1024):
            short = transform({"max_tokens": limit})
            self.assertNotIn("thinking", short)
            self.assertFalse(short["chat_template_kwargs"]["enable_thinking"])

    def test_codex_effort_never_reaches_the_template(self):
        ns = extract()
        for atomic in (False, True):
            ns["llama"] = atomic
            payload = ns["low_budget"]({"input": "hi", "reasoning": {"effort": "medium"}, "tools": [1]})
            self.assertNotIn("reasoning", payload)
            self.assertEqual((payload["input"], payload["tools"]), ("hi", [1]))

    def test_named_model_gets_one_system_message(self):
        ns = extract()
        ns["llama"] = True
        def rule(text, kind="input_text"):
            return {"role": "developer", "content": [{"type": kind, "text": text}]}
        user = {"role": "user", "content": "hi"}
        call = {"type": "function_call", "name": "shell", "arguments": "{}"}
        for spec in (None, {"model": "a/b"}):
            ns["spec"] = spec
            payload = {"instructions": "one", "input": [rule("two"), rule("three"), user, call, rule("four")]}
            expected = {"instructions": "one\n\ntwo\n\nthree", "input": [user, call, dict(rule("four"), role="user")]}
            self.assertEqual(ns["low_budget"](json.loads(json.dumps(payload))), expected if spec else payload)
        system = [{"type": "text", "text": "one", "cache_control": {"type": "ephemeral"}}]
        later = {"role": "system", "content": "two"}
        self.assertEqual(ns["low_budget"]({"system": system, "messages": [user, later]}),
                         {"system": system, "messages": [user, dict(later, role="user")]})
        self.assertEqual(ns["low_budget"]({"system": system, "messages": [later, user]}),
                         {"system": "one\n\ntwo", "messages": [user]})
        self.assertEqual(ns["low_budget"]({"input": "hi"}), {"input": "hi"})

    def test_atomic_snapshot_and_request(self):
        ns = extract()
        self.assertEqual(sum(size for size, _ in ns["gguf"].values()), 36333509568)
        ns["llama"] = True
        payload = ns["low_budget"](dict(thinking={}, chat_template_kwargs={}, tools=[1],
                                        output_config={"effort":"high"}))
        self.assertEqual(payload, {"tools":[1]})
        image = dict(type="image",source=dict(type="base64",media_type="image/png",data="fixture"))
        messages = [dict(role="user",content=[image,dict(type="text",text="Color?")])]
        for extra in ({}, {"stream":True,"max_tokens":1100}):
            body = ns["low_budget"](dict(messages=messages,**extra))
            self.assertEqual(body, dict(messages=messages,**extra))

    def test_atomic_tool_reference_history(self):
        ns = extract()
        ref = {"type":"tool_reference","tool_name":"Demo"}
        text = {"type":"text","text":"Tool reference: Demo"}
        payload = dict(tools=[dict(name="Demo",input_schema={"type":"object"})], messages=[
            dict(role="assistant",content=[dict(type="tool_use",id="call",name="ToolSearch",input=ref)]),
            dict(role="user",content=[
                dict(type="tool_result",tool_use_id="call",content=[ref,{"type":"text","text":"ok"},
                     {"type":"image","source":{"type":"base64","data":"fixture"}}]),
                ref,dict(type="tool_result",tool_use_id="other",content="plain text")]),
            dict(role="user",content="follow-up")])
        for extra in ({},{"stream":True,"max_tokens":1024},{"stream":False,"max_tokens":8192}):
            source = json.loads(json.dumps(dict(payload,**extra)))
            ns["llama"] = True
            result = ns["low_budget"](source)
            expected = json.loads(json.dumps(dict(payload,**extra)))
            parts = expected["messages"][1]["content"]
            parts[0]["content"][0] = text
            parts[1] = text
            self.assertEqual(result,expected)
            self.assertEqual(ns["low_budget"](result),expected)
        ns["llama"] = False
        normal = ns["low_budget"](json.loads(json.dumps(payload)))
        self.assertEqual(normal["messages"],payload["messages"])
        ns["llama"] = True
        with self.assertRaises(ValueError):
            ns["low_budget"]({"messages":[{"content":[{"type":"tool_reference"}]}]})

    def test_restore_legacy_drive_adds_only_projector(self):
        ns = extract()
        vision = next(n for n in ns["gguf"] if n.startswith("mmproj-"))
        self.assertEqual(ns["gguf"][vision][0],899283104)
        ns.update(vision=vision, atomic=True, manifest=Path("complete.txt"), revision="rev",
                  files={n:[len(n),hashlib.sha256(n.encode()).hexdigest()] for n in ns["gguf"]})
        with tempfile.TemporaryDirectory() as tmp:
            drive, vm = Path(tmp)/"drive", Path(tmp)/"vm"
            drive.mkdir()
            (drive/ns["manifest"]).write_text("rev")
            cached, missing = ns["cache_plan"](drive)
            self.assertEqual(set(missing), {vision})
            self.assertEqual(len(cached), 3)
            for name in cached:
                (drive/name).write_text(name)
            ns["mirror"](drive,vm,"恢复",cached)
            (vm/vision).write_text(vision)
            ns["mirror"](vm,drive,"保存",missing)
            self.assertEqual((drive/vision).read_text(),vision)
            self.assertIsNone(ns["cache_plan"](drive)[1])
            (drive/vision).write_text("damaged")
            with self.assertRaises(RuntimeError):
                ns["mirror"](drive,Path(tmp)/"new","恢复")

    def test_a_model_without_vision_gets_text_for_every_image(self):
        ns = extract()
        note = "[An image was removed here. This model cannot see images.]"
        claude = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "fixture"}}
        codex = {"type": "input_image", "image_url": "data:image/png;base64,fixture"}
        call = {"type": "tool_use", "id": "1", "name": "Draw", "input": {"content": [claude]}}

        def messages(image):
            return {"messages": [{"role": "user", "content": [image, {"type": "text", "text": "Color?"}]},
                                 {"role": "assistant", "content": [call]},
                                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": [image]}]},
                                 {"role": "user", "content": "thanks"}]}

        def responses(image):
            return {"input": [{"type": "message", "role": "user", "content": [image, {"type": "input_text", "text": "Color?"}]},
                              {"type": "function_call_output", "call_id": "1", "output": [image]},
                              {"type": "function_call_output", "call_id": "2", "output": "plain"}]}
        for llama, spec in ((False, None), (True, None), (True, {"model": "a/b"})):
            for body, image, kind in ((messages, claude, "text"), (responses, codex, "input_text")):
                for sees in (True, False):
                    with self.subTest(llama=llama, spec=spec, kind=kind, sees=sees):
                        ns.update(llama=llama, spec=spec, sees_images=lambda: sees)
                        sent = ns["low_budget"](json.loads(json.dumps(body(image))))
                        key = "input" if kind == "input_text" else "messages"
                        self.assertEqual(sent[key], body(image if sees else {"type": kind, "text": note})[key])
            ns["sees_images"] = lambda: False
            self.assertEqual(ns["low_budget"]({"input": "hi"})["input"], "hi")

    def test_the_running_engine_says_whether_it_sees_images(self):
        ns = dict(json=json, urllib=__import__("urllib.request"), functools=functools)
        source = WORKER.split("    @functools.cache\n", 1)[1].split("\n    def hide_images", 1)[0]
        for listing, sees in (({"architecture": {"input_modalities": ["text", "image"]}}, True),  # llama.cpp b13171
                              ({"architecture": {"input_modalities": ["text"]}}, False),
                              ({"id": "qwen4:35b-a3b", "owned_by": "vllm"}, False)):
            exec(textwrap.dedent(source), ns)
            with patch("urllib.request.urlopen") as models:
                models.return_value.__enter__.return_value.read.return_value = json.dumps({"data": [listing]})
                self.assertEqual(ns["sees_images"](), sees)

    @unittest.skipIf(os.name == "nt", "Remote code runs on Linux")
    def test_a_cancelled_request_leaves_the_model_at_once(self):
        left = []

        class Model(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if body["started"]:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    self.wfile.write(b"event: content_block_start\ndata: {}\n\n")
                began = time.monotonic()
                select.select([self.connection], [], [], 8)  # Still reading the prompt, or between two words
                left.append(time.monotonic()-began)
        with patch("socket.getfqdn", return_value="localhost"):  # The lookup can take 35 seconds on a hosted Mac
            model = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=model.serve_forever, daemon=True).start()
        self.addCleanup(model.server_close)
        self.addCleanup(model.shutdown)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = WORKER.split("\ntry:\n    prepare()")[0].replace("/tmp/cogpu", tmp+"/cogpu").replace("18992", str(model.server_port))
            ns, reports = {}, []
            exec(source, ns)
            ns["report"] = reports.append
            with patch.dict(os.environ, CC_REUSE="no"), patch.object(sys, "path", [str(REMOTE.parent), *sys.path]), \
                    patch("socket.getfqdn", return_value="localhost"), contextlib.redirect_stderr(io.StringIO()):
                gateway = threading.Thread(target=ns["serve_gateway"], args=("m", root/"none", root, lambda body: body))
                gateway.start()
                try:
                    while not reports:
                        time.sleep(.01)
                    port, key = reports[0].removeprefix("CC_READY=").split(":")
                    for started in (False, True):
                        with self.subTest(started=started):
                            client = http.client.HTTPConnection("127.0.0.1", int(port), timeout=10)
                            client.request("POST", "/v1/messages", json.dumps({"started": started}), {"X-CC-Session": key})
                            if started:
                                client.getresponse().read1(10)
                            time.sleep(.3)
                            client.close()
                            while not left:
                                time.sleep(.01)
                            self.assertLess(left.pop(), 4)
                finally:
                    (root/"close").touch()
                    gateway.join()

    def fetch(self, hub, seen=lambda _: None):
        """Run the real download step with a stand-in for Hugging Face."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"model").mkdir()
            (root/"tqdm").mkdir()
            (root/"tqdm/auto.py").write_text(textwrap.dedent("""
                import threading
                class tqdm:
                    lock = threading.RLock()
                    def __init__(self, unit="it"):
                        self.unit, self.n = unit, 0
                    def update(self, n=1):
                        self.n += n
                    def get_lock(self):
                        return self.lock
                """))
            (root/"huggingface_hub.py").write_text("import pathlib, time\ndef snapshot_download(local_dir, tqdm_class, **_):\n"
                                                   + textwrap.indent(textwrap.dedent(hub), "    "))
            ns = {}
            exec(WORKER.split("\ntry:\n    prepare()")[0], ns)

            def report(message):
                seen(message)
                if "40%" in message and "没有收到数据" in message:
                    (root/"go").touch()

            def start(name, command, **env):
                with (root/name).open("w") as log:
                    return subprocess.Popen(command, cwd=root, stdout=log, stderr=log, env=dict(os.environ, PYTHONPATH=tmp, **env))
            ns.update(root=root, models=root/"model", manifest="complete.txt", model="a/b", repo_id="a/b", revision="rev",
                      start=start, report=report, no_room="磁盘放不下")
            for node in ast.walk(ast.parse(WORKER)):
                if isinstance(node, ast.FunctionDef) and node.name in ("fetch_model", "file_hash"):
                    exec(textwrap.dedent(ast.get_source_segment(WORKER, node)).replace("silent >= 30", "silent >= .4"), ns)
            with patch.object(time, "sleep", side_effect=lambda _, wait=time.sleep: wait(.05)):
                ns["fetch_model"]({"w.gguf": [2000000000, "0"*64]})

    def test_download_counts_bytes_as_they_arrive(self):
        seen = []
        with self.assertRaises(FileNotFoundError):  # The stand-in delivers no file to check
            self.fetch("""
                network, files, count = tqdm_class(unit="B"), tqdm_class(unit="B"), tqdm_class()
                network.update(800000000)
                files.update(100000000)
                count.update(1)
                while not pathlib.Path("go").exists():
                    time.sleep(.01)
                """, seen.append)
        arrived = [message for message in seen if message.startswith("正在下载模型|40% 0.8/2.0 GB · ")]
        self.assertRegex(arrived[0], r"平均 [\d.]+ MB/s$")
        self.assertRegex(arrived[-1], r"已有 \d+ 秒没有收到数据$")

    def test_a_full_disk_is_not_a_network_failure(self):
        with self.assertRaisesRegex(RuntimeError, "^磁盘放不下$"):
            self.fetch('raise OSError(28, "No space left on device")')
        with self.assertRaisesRegex(RuntimeError, "Hugging Face 下载失败"):
            self.fetch('raise ConnectionError("huggingface.co unreachable")')

    @unittest.skipIf(os.name == "nt", "Remote code runs on Linux")
    def test_errors_name_the_step_without_its_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            step = 'report("正在下载模型|43% 7.8/18.2 GB")'
            for ending, reply in ((f"{step}; raise RuntimeError('坏了')", "CC_ERROR=正在下载模型 / 坏了"),
                                  (f"{step}; os._exit(1)", "CC_ERROR=后台进程已退出，最后进度 正在下载模型")):
                subprocess.run([sys.executable, "-c", WORKER.replace("\n    prepare()\n", f"\n    {ending}\n")], cwd=tmp, capture_output=True)
                poll = (REMOTE/"poll.py").read_text().replace("/tmp", tmp)
                shown = subprocess.run([sys.executable, "-c", poll], env=dict(os.environ, CC_JOB=""), capture_output=True, text=True).stdout
                self.assertEqual(shown.strip(), reply)

    def test_pinned_snapshot(self):
        files = extract()["files"]
        self.assertEqual(len(files), 28)
        self.assertEqual(sum(size for size, _ in files.values()), 45537692695)
        self.assertIn("tokenizer-compat/chat_template.jinja", files)
        for name in files:
            self.assertFalse(name.startswith("/") or ".." in Path(name).parts or name.endswith(".py"))

    def test_cache_roundtrip_and_corruption(self):
        ns = extract()
        marker = Path("complete.txt")
        ns.update(revision="rev", manifest=marker, files={})
        with tempfile.TemporaryDirectory() as tmp:
            a, b, c = (Path(tmp) / x for x in ("vm1", "drive", "vm2"))
            for name, raw in [("tokenizer-compat/template", b"abc"), ("model.safetensors", b"weight")]:
                src = a / name
                src.parent.mkdir(parents=True, exist_ok=True)
                src.write_bytes(raw)
                digest = (hashlib.sha1(b"blob 3\0abc") if raw == b"abc" else hashlib.sha256(raw))
                ns["files"][name] = [len(raw), digest.hexdigest()]
            (a/marker).write_text("rev")
            ns["mirror"](a, b, "保存")
            from threading import Barrier
            barrier = Barrier(2)
            original = ns["file_hash"]
            def concurrent_hash(size,digest):
                barrier.wait(timeout=3)
                return original(size,digest)
            ns["file_hash"] = concurrent_hash
            progress = []
            ns["report"] = progress.append
            ns["mirror"](b, c, "恢复")
            ns["file_hash"] = original
            self.assertIn("100%",progress[-1])
            self.assertIn("MB/s",progress[-1])
            for name in ns["files"]:
                self.assertEqual((a/name).read_bytes(), (c/name).read_bytes())
            (b/"model.safetensors").write_bytes(b"broken")
            bad = Path(tmp)/"broken"
            with self.assertRaises(RuntimeError):
                ns["mirror"](b, bad, "恢复")
            self.assertFalse((bad/marker).exists())


    @unittest.skipIf(os.name == "nt", "Linux /proc, symlink and flock simulation")
    def test_parked_resize_guards_and_recovery(self):
        import os
        from unittest.mock import Mock, patch
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            engine = base/"cogpu-atomic"
            engine.mkdir()
            for name in ("llama-server","Qwen4-35B-A3B-Uncensored-AD-IQ4_XS-00001-of-00002.gguf",
                         "Qwen4-35B-A3B-Uncensored-Repair-LoRA.gguf","mmproj-Qwen4-35B-A3B-F16.gguf"):
                (engine/name).touch()
            (engine/"server.pid").write_text("4321")
            task = base/"proc/4321"
            task.mkdir(parents=True)
            (task/"exe").symlink_to(engine/"llama-server")
            (task/"cmdline").write_bytes(b"\0".join(os.fsencode(a) for a in [
                "llama-server","-m",str(engine/"model.gguf"),"--alias","qwen4-atomic",
                "--port","18992","-np","2","-c","262144"])+b"\0")
            source = WORKER.split("\ntry:\n    prepare()")[0].replace("/tmp/cogpu",tmp+"/cogpu")
            source = source.replace('pathlib.Path("/proc")','pathlib.Path('+repr(str(base/"proc"))+')')
            ns = {}
            exec(source,ns)
            ns.update(report=Mock(),serve_gateway=Mock())
            listing = json.dumps({"data":[{"id":"qwen4-atomic","meta":{"n_ctx":131072}}]}).encode()
            busy = b"llamacpp:requests_processing 1\nllamacpp:requests_deferred 0"
            with patch.dict(os.environ, CC_MODEL="qwen4-atomic", CC_REUSE="yes",CC_CONTEXT="262144"), \
                    patch("pathlib.Path.cwd",return_value=base), patch("os.getpgid",return_value=4321), \
                    patch("os.kill") as kill, patch("subprocess.Popen") as start, \
                    patch("subprocess.check_output",return_value="NVIDIA A100"), \
                    patch("urllib.request.urlopen") as req:
                read = req.return_value.__enter__.return_value.read
                read.return_value = listing
                with self.assertRaisesRegex(RuntimeError,"保留期"):
                    ns["prepare"]()
                (base/"cogpu.idle").write_text("owner")
                read.side_effect = [listing,listing,busy]
                with self.assertRaisesRegex(RuntimeError,"仍在工作"):
                    ns["prepare"]()
                kill.assert_not_called()
                kill.side_effect = lambda *_: (task/"cmdline").unlink()
                read.side_effect = [listing,listing,busy.replace(b" 1",b" 0"),listing]
                start.return_value.poll.side_effect = [1,1,None]
                start.return_value.pid = 1234
                ns["prepare"]()
                kill.assert_called_once()
                commands = [c.args[0] for c in start.call_args_list]
                self.assertEqual([c[c.index("-c")+1] for c in commands],["524288","262144"])
                self.assertEqual((engine/"server.pid").read_text(),"1234")
                self.assertEqual((base/"cogpu.idle").read_text(),"owner")

    @unittest.skipIf(os.name == "nt", "Remote code runs on Linux")
    def test_two_threads_can_report_progress_at_once(self):
        script = WORKER.split("\nimport os, re")[0] + """
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(2) as pool:
    for job in [pool.submit(lambda: [report("step") for _ in range(2000)]) for _ in range(2)]:
        job.result()
"""
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run([sys.executable, "-c", script], cwd=tmp, capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stderr[-300:]), (0, ""))
            self.assertEqual([path.name for path in Path(tmp).iterdir()], ["status"])

    @unittest.skipUnless(sys.platform == "linux", "Remote code runs on Linux")
    def test_changing_the_model_of_a_parked_machine(self):
        source = WORKER.split("\ntry:\n    prepare()")[0].replace("        configure_llama()", "        raise RuntimeError('install')")
        script = "import subprocess, time; subprocess.Popen(['sleep', '60']); print(flush=True); time.sleep(60)"
        for case, error in (("parked", "install"), ("in use", "--normal"), ("unknown process", "--normal"),
                            ("no answer", "没有等到电脑确认"), ("drive left connected", "没能断开 Google 云盘"),
                            ("drive left while saving", "没能断开 Google 云盘")):
            with self.subTest(case), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                job, old, idle, sync = base/"cogpu.job", base/"cogpu-vllm", base/"cogpu.idle", base/"cogpu.save"
                job.mkdir()
                (old/"model").mkdir(parents=True)
                sync.write_text("BUSY 10%" if case == "drive left while saving" else "DONE")
                if case != "in use":
                    idle.write_text("owner")
                server = subprocess.Popen([sys.executable, "-c", script], cwd=tmp if case == "unknown process" else job,
                                          start_new_session=True, stdout=subprocess.PIPE)
                self.addCleanup(server.stdout.close)
                self.addCleanup(server.wait)
                self.addCleanup(lambda pid=server.pid: subprocess.run(["pkill", "-9", "-s", str(pid)]))
                server.stdout.readline()
                (old/"server.pid").write_text(str(server.pid))
                asked = []

                def report(message):
                    if message.startswith("CC_SWAP="):
                        asked.append((message, server.poll(), old.exists()))
                        if case != "no answer":
                            (job/"joined").touch()
                    elif message.startswith("正在等上一个模型存好"):
                        sync.write_text("ERROR")
                ns = {}
                exec(source.replace("/tmp/cogpu", tmp+"/cogpu"), ns)
                ns["report"] = report
                with patch.dict(os.environ, CC_MODEL="qwen4-atomic", CC_REUSE="yes", CC_CONTEXT="auto"), \
                        patch("pathlib.Path.cwd", return_value=job), patch("os.sysconf", return_value=2**20), \
                        patch("subprocess.check_output", return_value="NVIDIA A100"), \
                        patch("urllib.request.urlopen") as models, patch("pathlib.Path.is_mount", return_value="drive" in case), \
                        patch.object(time, "sleep", side_effect=lambda _, wait=time.sleep: wait(.01)), \
                        self.assertRaisesRegex(RuntimeError, error):
                    models.return_value.__enter__.return_value.read.return_value = b'{"data":[{"id":"qwen4:35b-a3b"}]}'
                    ns["prepare"]()
                left = subprocess.run(["pgrep", "-s", str(server.pid), "sleep"], capture_output=True).stdout
                gone = case == "parked"
                self.assertEqual((old.exists(), sync.exists(), bool(left)), (not gone,)*3)
                # The old model is still running while the machine waits for the computer
                self.assertEqual(asked, [("CC_SWAP=qwen4:35b-a3b", None, True)] if case in (
                    "parked", "no answer", "drive left while saving") else [])

    def test_named_model_launch(self):
        import os
        from unittest.mock import patch, Mock
        name = "org/Some-GGUF:Q4_K_M"
        spec = dict(model=name, repo="org/Some-GGUF", revision="rev", weights="a/w.gguf", projector=None,
                    files={"a/w.gguf": [4, hashlib.sha256(b"data").hexdigest()]})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"model/a").mkdir(parents=True)
            (root/"model/a/w.gguf").write_bytes(b"data")
            (root/"llama-server").touch()
            source = WORKER.split("\ntry:\n    prepare()")[0]
            source = source.replace("/tmp/cogpu-atomic",root.as_posix()).replace("root = pathlib.Path.cwd()",f"root = pathlib.Path({tmp!r})")
            ns = {}
            exec(source.replace("        configure_llama()","        pass"), ns)
            ns.update(report=Mock(),serve_gateway=Mock())
            env = dict(CC_MODEL=name, CC_SPEC=json.dumps(spec), CC_CONTEXT="auto", CC_REUSE="no", CC_DRIVE="no", CC_STATS="0")
            with patch.dict(os.environ,env), patch("subprocess.check_output",return_value="NVIDIA A100, 40960 MiB"), \
                    patch("os.sysconf",return_value=2**20,create=True), patch("time.sleep"), \
                    patch("subprocess.Popen") as launch, patch("urllib.request.urlopen") as request:
                launch.return_value.poll.side_effect = [0, None]
                launch.return_value.returncode = 0
                request.return_value.__enter__.return_value.read.return_value = json.dumps({"data": [{"id": name}]}).encode()
                ns["prepare"]()
                download, serve = (call.args[0] for call in launch.call_args_list)
                self.assertIn("repo_id='org/Some-GGUF',revision='rev'", download[-1])
                self.assertEqual((root/"model/complete.txt").read_text(), "rev")
                self.assertEqual(serve[serve.index("-m")+1], str(root/"model/a/w.gguf"))
                self.assertEqual((serve[serve.index("-c")+1], serve[serve.index("--fit")+1]), ("131072", "on"))
                self.assertNotIn("--mmproj", serve)
                self.assertNotIn("--lora", serve)
                (root/"model/a/w.gguf").write_bytes(b"evil")
                (root/"model/complete.txt").unlink()
                launch.return_value.poll.side_effect = [0]
                with self.assertRaisesRegex(RuntimeError, "校验失败"):
                    ns["prepare"]()
                launch.return_value.poll.side_effect = [0, 1]
                (root/"model/a/w.gguf").write_bytes(b"data")
                with self.assertRaisesRegex(RuntimeError, "打不开这个模型"):
                    ns["prepare"]()
                (root/"model/complete.txt").unlink()
                launch.reset_mock()
                with patch("shutil.disk_usage", return_value=Mock(free=3)), self.assertRaisesRegex(RuntimeError, "磁盘放不下"):
                    ns["prepare"]()
                launch.assert_not_called()

    def test_atomic_launch_and_wrong_model_reconnect(self):
        import os
        from unittest.mock import patch, Mock
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models = root/"model"
            models.mkdir()
            (models/"complete.txt").touch()
            (models/"test-00001-of-00002.gguf").touch()
            (models/"test-Repair-LoRA.gguf").touch()
            projector = models/"mmproj-Qwen4-35B-A3B-F16.gguf"
            with projector.open("wb") as stream:
                stream.truncate(899283104)
            (root/"llama-server").touch()
            source = WORKER.split("\ntry:\n    prepare()")[0]
            source = source.replace("/tmp/cogpu-atomic",root.as_posix()).replace("root = pathlib.Path.cwd()",f"root = pathlib.Path({tmp!r})")
            ns = {}
            exec(source, ns)
            ns.update(report=Mock(),serve_gateway=Mock())
            with patch.dict(os.environ,CC_MODEL="qwen4-atomic",CC_CONTEXT="auto",CC_REUSE="no",CC_DRIVE="no",CC_STATS="0"), \
                    patch("subprocess.check_output",return_value="NVIDIA A100, 40960 MiB"), \
                    patch("os.sysconf",return_value=2**20,create=True), patch("subprocess.run") as install, \
                    patch("subprocess.Popen") as launch, patch("urllib.request.urlopen") as request:
                launch.return_value.poll.return_value = None
                response = request.return_value.__enter__.return_value
                response.read.return_value = b'{"data":[{"id":"qwen4-atomic"}]}'
                # Substitute a local fixture for the two verified binary archives.
                with patch("hashlib.file_digest") as digest:
                    digest.return_value.hexdigest.side_effect = re.findall(r'tar.gz": "([a-f0-9]{64})"', WORKER)
                    for name in re.findall(r'"([^"]+tar.gz)":',WORKER):
                        (root/name).touch()
                    ns["prepare"]()
                cmd = launch.call_args.args[0]
                self.assertEqual(cmd[cmd.index("--alias")+1], "qwen4-atomic")
                self.assertEqual(cmd[cmd.index("--mmproj")+1], str(projector))
                self.assertEqual(cmd[cmd.index("-c")+1], "524288")
                self.assertEqual(cmd[cmd.index("-np")+1], "2")
                ns["serve_gateway"].assert_called_once()
                os.environ["CC_REUSE"] = "yes"
                response.read.return_value = b'{"data":[{"id":"qwen4:35b-a3b"}]}'
                install.reset_mock()
                with self.assertRaisesRegex(RuntimeError,"cogpu --normal"):
                    ns["prepare"]()
                request.side_effect = OSError
                with self.assertRaisesRegex(RuntimeError, "已停止运行.*cogpu --stop"):
                    ns["prepare"]()
                (root/"server.pid").unlink()
                with self.assertRaisesRegex(RuntimeError, "没有回应.*cogpu --stop"):
                    ns["prepare"]()
                request.side_effect = None
                install.assert_not_called()
                launch.assert_called_once()
                os.environ["CC_REUSE"] = "no"
                response.read.return_value = b'{"data":[{"id":"qwen4-atomic"}]}'
                for device, choice, total, slots in [
                    ("A100","131072","262144","2"),
                    ("A100","196608","393216","2"),
                    ("A100","65536","131072","2"),
                    ("G4","auto","131072","2"),
                    ("L4","auto","65536","1"),
                ]:
                    with self.subTest(device=device, choice=choice), patch("hashlib.file_digest") as digest, \
                            patch("subprocess.check_output", return_value="NVIDIA "+device):
                        os.environ["CC_CONTEXT"] = choice
                        digest.return_value.hexdigest.side_effect = re.findall(r'tar.gz": "([a-f0-9]{64})"', WORKER)
                        for name in re.findall(r'"([^"]+tar.gz)":',WORKER):
                            (root/name).touch()
                        ns["prepare"]()
                        cmd = launch.call_args.args[0]
                        self.assertEqual(cmd[cmd.index("-c")+1], total)
                        self.assertEqual(cmd[cmd.index("-np")+1], slots)
                os.environ["CC_CONTEXT"] = "auto"
                launch.reset_mock()
                launch.return_value.poll.side_effect = [1,1,None]
                with patch("hashlib.file_digest") as digest:
                    digest.return_value.hexdigest.side_effect = re.findall(r'tar.gz": "([a-f0-9]{64})"', WORKER)
                    for name in re.findall(r'"([^"]+tar.gz)":',WORKER):
                        (root/name).touch()
                    ns["prepare"]()
                commands = [call.args[0] for call in launch.call_args_list]
                self.assertEqual([cmd[cmd.index("-c")+1] for cmd in commands],
                                 ["524288","262144","131072"])


if __name__ == "__main__":
    unittest.main()
