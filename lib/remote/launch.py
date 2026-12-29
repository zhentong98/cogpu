import os, pathlib, subprocess, sys, fcntl
idle = pathlib.Path("/tmp/cogpu.idle")
with open("/tmp/cogpu.lock", "a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    if os.environ["CC_REUSE"] == "no":
        idle.unlink(missing_ok=True)
job_dir = pathlib.Path("/tmp") / os.environ["CC_JOB"]
worker = r"""
import pathlib, threading
reporting = threading.Lock()  # The model loads in a second thread, and both report progress
def report(message):
    with reporting:
        pending = pathlib.Path("status.new")
        pending.write_text(str(message))
        pending.replace("status")

import os, re, contextlib, errno, functools, subprocess as sp, time, json, urllib.request, pathlib, shutil
def prepare():
    model = os.environ["CC_MODEL"]
    atomic = model == "qwen4-atomic"
    spec = json.loads(os.environ.get("CC_SPEC") or "null")  # A GGUF model that the user named
    llama = atomic or spec is not None
    requested = os.environ.get("CC_CONTEXT","auto")
    engine_dir = pathlib.Path("/tmp/cogpu-atomic" if llama else "/tmp/cogpu-vllm")
    root = pathlib.Path.cwd()
    root.mkdir(mode=0o700, exist_ok=True)
    def run(*args):
        try:
            sp.run(args, check=True, timeout=480)
        except (sp.CalledProcessError, sp.TimeoutExpired) as exc:
            raise RuntimeError("推理软件没有装好，可能是网络问题。请运行 cogpu --stop，再重新运行 cogpu。") from exc
    def start(name, command, **env):
        with (root/name).open("w") as log:
            return sp.Popen(command, start_new_session=True, stdin=sp.DEVNULL,
                            stdout=log, stderr=log, env=dict(os.environ, **env))
    def configure_vllm():
        import sys
        venv = engine_dir/"venv"
        engine_dir.mkdir(exist_ok=True,mode=0o700)
        if (engine_dir/"installed").exists() and (venv/"bin/vllm").exists():
            return
        report("正在安装 vLLM，第一次需要几分钟")
        uv = shutil.which("uv")
        if not uv:
            run(sys.executable,"-m","pip","install","-q","--target",str(engine_dir/"uvbin"),"uv")
            uv = str(engine_dir/"uvbin/bin/uv")
        run(uv,"venv","--python",sys.executable,str(venv))
        wheel = ("https://wheels.vllm.ai/1b13e120aeebc21026c222cd832dc688e8282e9b/"
                 "vllm-0.35.0rc1.dev869%2Bg1b13e120a-cp38-abi3-manylinux_2_28_x86_64.whl")
        run(uv,"pip","install","--python",str(venv/"bin/python"),wheel)
        (engine_dir/"installed").touch()

    def configure_llama():
        import hashlib
        engine_dir.mkdir(exist_ok=True,mode=0o700)
        base = "https://github.com/ggml-org/llama.cpp/releases/download/b13171/"
        archives = {
            "llama-b13171-bin-ubuntu-cuda-12.8-x64.tar.gz": "cf3216ad10c759152cefae78fd99ed06c3463a0fbe0ca90d03acf237cf666742",
            "cudart-llama-b13171-bin-ubuntu-cuda-12.8-x64.tar.gz": "ae71fc04fd352174d58f64280ffec8fef0b082e78abab54cf32b711581878699",
        }
        for name, digest in archives.items():
            report("正在安装 llama.cpp 和 CUDA 运行库")
            dest = engine_dir/name
            run("curl","-fsSL","--retry","3","--max-time","420",base+name,"-o",str(dest))
            with dest.open("rb") as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest()!=digest:
                    raise RuntimeError("llama.cpp 安装包摘要不匹配")
            run("tar","-xzf",str(dest),"-C",str(engine_dir))
            dest.unlink()

    def llama_command(binary, weights, adapter, projector, slots, per_chat):
        cmd = [str(binary),"-m",str(weights)]
        if adapter:
            cmd += ["--lora",str(adapter)]
        if projector:
            cmd += ["--mmproj",str(projector)]
        cmd += ["--host","127.0.0.1",
               "--port","18992","--alias",tag,"--jinja","--reasoning-budget","1024",
               "-np",str(slots),"-c",str(per_chat*slots),"-ot","per_layer_token_embd=CPU",
               "-fa","on","--metrics"]
        # Only AtomicChat is known to fit an A100 without moving layers to the CPU.
        cmd += (["-ngl","auto","--fit","on","--fit-target","1536"] if slots==1 or spec
                else ["-ngl","99","--fit","off"])
        return cmd

    def load_llama():
        started = time.monotonic()
        binary = next(engine_dir.rglob("llama-server"))
        libs = sorted({str(f.parent) for f in engine_dir.rglob("*.so*")})
        if spec:
            weights, adapter = models/spec["weights"], None
            projector = spec["projector"] and models/spec["projector"]
        else:
            weights = next(models.glob("*-00001-of-00002.gguf"))
            adapter = next(models.glob("*-Repair-LoRA.gguf"))
            projector = models/vision
            if not projector.is_file() or projector.stat().st_size != files[vision][0]:
                raise RuntimeError("缺少完整的 AtomicChat 视觉组件")
        slots = 1 if "L4" in gpu_info or "T4" in gpu_info else 2
        default_size = 262144 if atomic and "A100" in gpu_info else 65536
        per_chat = default_size if requested=="auto" else int(requested)
        report(f"加载 {spec['model'] if spec else 'AtomicChat'}，{slots} 路，每个聊天 {per_chat//1024}K")
        cmd = llama_command(binary, weights, adapter, projector, slots, per_chat)
        lib_path = ":".join(libs+[os.environ.get("LD_LIBRARY_PATH","")])
        server = start("llama.log",cmd,LD_LIBRARY_PATH=lib_path)
        for _ in range(300):
            if server.poll() is not None:
                if per_chat > 65536:
                    fallback = 131072 if per_chat > 131072 else 65536
                    report(f"{per_chat//1024}K 启动失败，正在用 {fallback//1024}K 重试")
                    per_chat = fallback
                    cmd = llama_command(binary, weights, adapter, projector, slots, per_chat)
                    server = start(f"llama-{per_chat}.log",cmd,LD_LIBRARY_PATH=lib_path)
                    continue
                raise RuntimeError("llama.cpp 打不开这个模型，可能还不支持，或显存不足。请换一个模型或更小的版本"
                                   if spec else "AtomicChat 启动失败，llama.cpp 已退出")
            if model_ready():
                (engine_dir/"server.pid").write_text(str(server.pid))
                (root/"warm").write_text(str(round(time.monotonic()-started)))
                return
            time.sleep(3)
        raise RuntimeError("等待模型加载超时")

    def grow_parked_atomic(target):
        # Only change a parked service on this VM, never an active chat.
        import fcntl, signal
        def read(route):
            with urllib.request.urlopen("http://127.0.0.1:18992/"+route,timeout=6) as response:
                return response.read()
        items = json.loads(read("v1/models"))["data"]
        if len(items)!=1 or items[0]["id"]!=model:
            raise RuntimeError("模型已变化，保留原服务")
        old = items[0].get("meta",{}).get("n_ctx")
        if old not in (65536,131072,196608,262144) or old >= target:
            return
        idle = pathlib.Path("/tmp/cogpu.idle")
        if not idle.is_file():
            raise RuntimeError("服务还没有进入保留期，已保留原会话")
        marker = idle.read_text()
        binary = next(engine_dir.rglob("llama-server"))
        libs = sorted({str(f.parent) for f in engine_dir.rglob("*.so*")})
        library_path = ":".join(libs+[os.environ.get("LD_LIBRARY_PATH","")])
        # The launcher owns only the process whose PID it recorded.
        pid_file = engine_dir/"server.pid"
        if not pid_file.is_file():
            raise RuntimeError("旧服务未登记进程，未重启。去掉 --context 可按原容量连接")
        pid = int(pid_file.read_text())
        task = pathlib.Path("/proc")/str(pid)
        cmdline = task/"cmdline"
        raw = cmdline.read_bytes()
        argv = os.fsdecode(raw).rstrip(chr(0)).split(chr(0))
        path = pathlib.Path(argv[argv.index("-m")+1]).parent
        weights = path/"Qwen4-35B-A3B-Uncensored-AD-IQ4_XS-00001-of-00002.gguf"
        adapter = path/"Qwen4-35B-A3B-Uncensored-Repair-LoRA.gguf"
        projector = path/"mmproj-Qwen4-35B-A3B-F16.gguf"
        if (path not in (engine_dir/"model",engine_dir) or (task/"exe").resolve()!=binary.resolve()
                or not all(f.is_file() for f in (weights,adapter,projector))
                or argv[argv.index("--alias")+1]!=tag or argv[argv.index("--port")+1]!="18992"
                or argv[argv.index("-np")+1]!="2" or argv[argv.index("-c")+1]!=str(2*old)):
            raise RuntimeError("无法确认原服务进程，未重启。去掉 --context 可按原容量连接")
        with open("/tmp/cogpu.lock","a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            counters = {x.split()[0]:float(x.split()[1]) for x in read("metrics").decode().splitlines()
                        if x.startswith(("llamacpp:requests_processing ","llamacpp:requests_deferred "))}
            if (not idle.is_file() or idle.read_text()!=marker or not marker or
                len(counters)!=2 or any(counters.values()) or cmdline.read_bytes()!=raw or os.getpgid(pid)!=pid):
                raise RuntimeError("原机器仍在工作或状态已变化，未重启")
            report(f"复用原显卡和模型文件，正在从 {old//1024}K 扩到 {target//1024}K")
            os.kill(pid,signal.SIGTERM)
            for _ in range(60):
                if not cmdline.exists() or not cmdline.read_bytes():
                    break
                time.sleep(1)
            else:
                raise RuntimeError("原模型服务还未退出，请稍后重试")
            for capacity in (target,old):
                cmd = llama_command(binary, weights, adapter, projector, 2, capacity)
                proc = start(f"resize-{capacity}.log",cmd,LD_LIBRARY_PATH=library_path)
                for _ in range(180):
                    if proc.poll() is not None:
                        break
                    if model_ready():
                        pid_file.write_text(str(proc.pid))
                        return
                    time.sleep(2)
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=45)
                report(f"扩容未成功，正在恢复原来的 {old//1024}K")
            raise RuntimeError("模型未恢复，已保留原关机倒计时，请检查 cogpu --status")

    def fetch_model(selection):
        import sys
        total = sum(size for size, _ in selection.values())
        report("正在补下载视觉组件" if len(selection)==1 else "正在下载 "+model)
        # Hugging Face writes a file in steps of hundreds of MB, so its size says little. Of its two progress bars
        # one counts bytes from the network, which can be compressed, and one counts bytes written. Use the higher.
        code = f'''
from pathlib import Path
from huggingface_hub import snapshot_download
from tqdm.auto import tqdm
class Arrived(tqdm):
    most = 0
    def update(self, n=1):
        with self.get_lock():
            super().update(n)
            if getattr(self, "unit", None) == "B" and self.n > Arrived.most:
                Arrived.most = self.n
                Path("arrived").write_text(str(self.n))
    def display(self, *args, **options):
        pass
snapshot_download(repo_id={repo_id!r},revision={revision!r},local_dir={str(models)!r},allow_patterns={list(selection)!r},
                  token=False,max_workers=3,tqdm_class=Arrived)
'''
        download = start("download.log",[sys.executable,"-c",code],
                         HF_HUB_DISABLE_IMPLICIT_TOKEN="1",HF_HUB_DISABLE_TELEMETRY="1")
        completed, began = 0, time.monotonic()
        moved = began
        while download.poll() is None:
            with contextlib.suppress(OSError,ValueError):  # Not written yet, or being written
                arrived = min(total,int((root/"arrived").read_text()))
                if arrived > completed:
                    completed, moved = arrived, time.monotonic()
            silent = time.monotonic()-moved
            speed = (f"已有 {silent:.0f} 秒没有收到数据" if silent >= 30 and completed < total else
                     f"平均 {completed/1e6/max(1,time.monotonic()-began):.1f} MB/s")
            report(f"正在下载模型|{completed*100//total}% {completed/1e9:.1f}/{total/1e9:.1f} GB · {speed}")
            time.sleep(3)
        if download.returncode:
            if "No space left" in (root/"download.log").read_text(errors="ignore"):
                raise RuntimeError(no_room)
            raise RuntimeError("Hugging Face 下载失败，请稍后重试")
        checked = 0
        for name, (size,digest) in selection.items():
            with (models/name).open("rb") as src:
                h = file_hash(size,digest)
                while chunk := src.read(8*1024*1024):
                    h.update(chunk)
                    old = checked*100//total
                    checked += len(chunk)
                    if checked*100//total != old:
                        report(f"正在检查模型文件|{checked*100//total}% {checked/1e9:.1f}/{total/1e9:.1f} GB")
                if src.tell()!=size or h.hexdigest()!=digest:
                    raise RuntimeError("模型文件校验失败")
        (models/manifest).write_text(revision)

    def file_hash(size,digest):
        import hashlib
        if len(digest)==64:
            return hashlib.sha256()
        return hashlib.sha1(f"blob {size}\0".encode())

    def server_stopped():
        # A server that died under an open chat can leave its folder in /proc, with an empty command line.
        for folder in ("/tmp/cogpu-atomic","/tmp/cogpu-vllm"):
            recorded = pathlib.Path(folder)/"server.pid"
            if recorded.exists():
                cmdline = pathlib.Path("/proc")/recorded.read_text()/"cmdline"
                return not cmdline.exists() or not cmdline.read_bytes()
        return False

    def check_drive():
        # An earlier chat can fail to disconnect Drive. A chat without Drive must not start beside it.
        if os.environ.get("CC_DRIVE")!="yes" and drive_root.is_mount() and not saving():
            raise RuntimeError("上一个模型没能断开 Google 云盘，这台机器不能更换模型。请运行 cogpu --stop，再重新运行 cogpu。")

    def running_model():
        try:
            with urllib.request.urlopen("http://127.0.0.1:18992/v1/models",timeout=4) as r:
                return json.load(r)["data"][0]["id"]
        except (OSError,ValueError,KeyError,IndexError):
            return None

    def model_ready():
        return running_model() == tag

    def remove_model(other):
        # Only a parked service, which every chat has left. The computer first takes over the shutdown
        # timer, so a setup that fails or is cancelled releases the GPU as on a new machine.
        import signal
        old = pathlib.Path("/tmp/cogpu-vllm" if other=="qwen4:35b-a3b" else "/tmp/cogpu-atomic")
        try:
            pid = int((old/"server.pid").read_text())
            task = pathlib.Path("/proc")/str(pid)
            ours = os.getpgid(pid)==pid and (task/"cwd").resolve().name.startswith("cogpu.")
        except (OSError,ValueError):
            ours = False
        if not ours or not pathlib.Path("/tmp/cogpu.idle").is_file():
            hint = {"qwen4:35b-a3b": "--normal", "qwen4-atomic": "--atomic"}.get(other,f"--model {other}")
            raise RuntimeError(f"这台机器正在运行 {other}，请用 cogpu {hint} 重连。未关闭显卡，原倒计时不变")
        check_drive()
        report("CC_SWAP="+other)
        for _ in range(300):
            if (root/"joined").exists():
                break
            time.sleep(1)
        else:
            raise RuntimeError("没有等到电脑确认，未更换模型，原倒计时不变")
        while saving():
            report("正在等上一个模型存好，再更换模型")
            time.sleep(3)
        check_drive()
        report("正在移除上一个模型")
        os.killpg(pid,signal.SIGTERM)
        for _ in range(60):
            if not (task/"cmdline").exists() or not (task/"cmdline").read_bytes():
                break
            time.sleep(.5)
        with contextlib.suppress(ProcessLookupError):
            os.killpg(pid,signal.SIGKILL)  # Its helpers can hold GPU memory
        shutil.rmtree(old)
        sync.unlink(missing_ok=True)

    def execution_args(hardware):
        # Only the A100 has been validated for single-request graph replay.
        if "A100" in hardware:
            return ["--compilation-config", json.dumps({
                "mode": 0,
                "cudagraph_mode": "FULL_DECODE_ONLY",
                "cudagraph_capture_sizes": [1, 2],
            })]
        if "L4" in hardware:
            return ["--enforce-eager", "--cpu-offload-gb", "5"]
        return ["--enforce-eager"]

    def load_vllm():
        started = time.monotonic()
        if not model_ready():
            binary = engine_dir/"venv/bin/vllm"
            tokenizer = models/"tokenizer-compat"
            cmd = [str(binary),"serve",str(models),"--host","127.0.0.1","--port","18992",
                   "--served-model-name",tag,"--tokenizer",str(tokenizer),"--tokenizer-mode","hf",
                   "--chat-template",str(tokenizer/"chat_template.jinja"),"--language-model-only",
                   "--max-model-len","65536","--max-num-seqs","2" if "A100" in gpu_info else "1","--max-num-batched-tokens","4096",
                   "--gpu-memory-utilization","0.94","--enable-prefix-caching","--enable-auto-tool-choice",
                   "--tool-call-parser","qwen4","--reasoning-parser","qwen4"]
            cmd += execution_args(gpu_info)
            server = start("vllm.log",cmd,HF_HUB_OFFLINE="1",VLLM_NO_USAGE_STATS="1",DO_NOT_TRACK="1",
                           VLLM_WORKER_MULTIPROC_METHOD="spawn",PATH=str(binary.parent)+":"+os.environ["PATH"])
            for _ in range(300):
                if server.poll() is not None:
                    tail=(root/"vllm.log").read_text(errors="ignore")[-16000:]
                    if "out of memory" in tail.lower():
                        raise RuntimeError("显存不足，请改用 cogpu --gpu A100 --wait")
                    raise RuntimeError("vLLM 启动失败，请确认显卡、驱动和内存是否符合要求")
                if model_ready():
                    (engine_dir/"server.pid").write_text(str(server.pid))
                    if "A100" in gpu_info:
                        log = (root/"vllm.log").read_text(errors="ignore")
                        captured = ("Graph capturing finished" in log or
                                    "Capturing CUDA graphs (FULL): 100%" in log)
                        (root/"graph").write_text("yes" if captured else "unknown")
                    break
                log=(root/"vllm.log").read_text(errors="ignore")
                loads=re.findall(r"Completed\s*\|\s*(\d+/\d+)",log)
                if "Loading weights took" in log:
                    report("正在为显卡编译运行组件|首次可能要几分钟")
                elif loads:
                    report("正在加载模型文件|"+loads[-1])
                time.sleep(3)
            else:
                raise RuntimeError("vLLM 启动超时")
        (root/"warm").write_text(str(round(time.monotonic()-started)))

    def one_system(j):
        # Many chat templates accept one system message, at the start. Codex opens with several and
        # Claude Code adds more later. Those stay in place as user messages, so the cached prompt still matches.
        for key, field in (("input","instructions"),("messages","system")):
            if not isinstance(j.get(key),list):
                continue
            opening, items = [], []
            for item in j[key]:
                if not isinstance(item,dict) or item.get("role") not in ("system","developer"):
                    items.append(item)
                elif items:
                    items.append(dict(item,role="user"))
                else:
                    opening.append(item.get("content"))
            if opening:
                texts = []
                for content in (j.get(field),*opening):
                    texts += [content] if isinstance(content,str) else [part.get("text") for part in content or []]
                j[field] = "\n\n".join(text for text in texts if text)
            j[key] = items

    @functools.cache
    def sees_images():
        # llama.cpp lists what it can read. vLLM runs with --language-model-only and lists nothing.
        with urllib.request.urlopen("http://127.0.0.1:18992/v1/models",timeout=30) as r:
            return "image" in json.load(r)["data"][0].get("architecture",{}).get("input_modalities",[])

    def hide_images(parts):
        # A model without vision rejects an image, and then every later message of a chat that contains one.
        for index,part in enumerate(parts if isinstance(parts,list) else []):
            if not isinstance(part,dict):
                continue
            if part.get("type") in ("image","input_image"):
                parts[index] = {"type":part["type"].replace("image","text"),
                                "text":"[An image was removed here. This model cannot see images.]"}
            for field in ("content","output"):
                hide_images(part.get(field))

    def low_budget(j):
        # Match the tested Anthropic endpoint. Small requests must reserve
        # room for the answer; token counting has no generation budget.
        j.pop("reasoning_effort",None)
        j.pop("reasoning",None)  # The template rejects some Codex effort names.
        if isinstance(j.get("output_config"),dict):
            j["output_config"].pop("effort",None)
            if not j["output_config"]:
                j.pop("output_config")
        if not sees_images():
            hide_images(j.get("messages"))
            hide_images(j.get("input"))
        if llama:
            # llama.cpp lacks Anthropic's reference expansion. Keep tool schemas
            # in tools and render only message content references as text.
            def normalize(parts):
                if not isinstance(parts,list):
                    return
                for index,part in enumerate(parts):
                    if not isinstance(part,dict):
                        continue
                    if part.get("type")=="tool_result":
                        normalize(part.get("content"))
                    elif part.get("type")=="tool_reference":
                        name = part.get("tool_name")
                        if not isinstance(name,str) or not name.strip():
                            raise ValueError("missing tool_name")
                        parts[index] = {"type":"text","text":"Tool reference: "+name}
            for message in j.get("messages",[]):
                normalize(message.get("content"))
            if spec:
                one_system(j)
            j.pop("thinking",None)
            j.pop("chat_template_kwargs",None)
            return j
        kwargs = dict(j.get("chat_template_kwargs") or {})
        if j.get("max_tokens",32000) > 1024:
            if "max_tokens" in j:
                j["thinking"]={"type":"enabled","budget_tokens":1024}
            else:
                j.pop("thinking",None)
            kwargs.update(enable_thinking=True,reasoning_effort="low")
        else:
            j.pop("thinking",None)
            kwargs.update(enable_thinking=False,reasoning_effort="off")
        j["chat_template_kwargs"]=kwargs
        return j

    report("正在检查显卡")
    gpu_info = sp.check_output(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], text=True).strip()
    ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    (root/"hardware").write_text(f"{gpu_info} / RAM {ram:.1f} GiB")
    if requested not in ("auto","65536") and (
            requested not in ("131072","196608","262144") or not atomic or "A100" not in gpu_info):
        raise RuntimeError("当前运行时不支持指定的上下文")
    tag = model
    no_room = "这台机器的磁盘放不下这个模型，请换一个更小的模型或版本"
    drive_root = pathlib.Path("/content/drive")
    sync = pathlib.Path("/tmp/cogpu.save")
    def saving():
        return sync.exists() and sync.read_text().startswith("BUSY ")
    if os.environ["CC_REUSE"] == "yes":
        report("正在检查原来运行的模型")
        other = running_model()
        if other is None:
            raise RuntimeError("这台机器上的模型已停止运行，但显卡仍在计费。请运行 cogpu --stop 停止计费，再重新运行 cogpu。"
                               if server_stopped() else
                               "这台机器上的模型没有回应，可能还没准备好。请稍后再试，或运行 cogpu --stop 停止计费。")
        if other == tag:
            if atomic and requested not in ("auto","65536"):
                grow_parked_atomic(int(requested))
            return serve_gateway(tag, sync, root, low_budget)
        remove_model(other)
    if not spec and ("T4" in gpu_info or ram < 24):
        raise RuntimeError("这台机器不支持当前模型配置，请重新申请 L4、A100 或 G4")
    if llama:
        configure_llama()
    else:
        configure_vllm()
    repo_id = "Ar4ikov/Qwen4-35B-A3B-AWQ-INT4-W4A16-ASYM"
    revision = "aa7f894d9af58db35e1a9ca69ffc715ebbce4ac2"
    models = engine_dir/"model"
    models.mkdir(exist_ok=True)
    manifest = pathlib.Path("complete.txt")
    # Pinned LFS SHA-256 hashes and Git blob IDs. No remote Python code.
    files = {
        'config.json': [4739, '0298582253de80f18f75de1bb3e2397992b5df73'],
        'configuration.json': [29, 'd2e70990713c4a50ee19edb60b99d85c658bea95'],
        'generation_config.json': [214, '1bc50b11c06d7f20af181714d8040b80f326ca05'],
        'model-00001-of-00002.safetensors': [20015284912, 'bdffc1a2508d359d7cd23e4c6b1d8c73f7308a843fda4bc85d793fe0c2fc5f78'],
        'model-00002-of-00002.safetensors': [3281886752, '0a19d812a76988b3a9ee1be3f633c071b15d93b213d38f8bb5f4aa4eec264551'],
        'model-mtp.safetensors': [1717253280, '20d5865f53dcc88d0f7f8eeff401bd7ed332e560420a0b02cfbc19e3aa8cf046'],
        'model-ngram-fp8-00001-of-00011.safetensors': [1920044976, '8daae3cc7ae7527846f88654c2b20bc9681c35b836e72dabadaaec2e50b5e35c'],
        'model-ngram-fp8-00002-of-00011.safetensors': [1920044984, 'd61eb40919008f2f2f19ee119721a9ec9c2e26c16fda3b50729d64b4400619b8'],
        'model-ngram-fp8-00003-of-00011.safetensors': [1920044984, 'cedaf359996348a411e5326f074471a782a441399d7b9690ce91ab79f39d7e9a'],
        'model-ngram-fp8-00004-of-00011.safetensors': [1920044984, '8f38464e7557bc08e11c56466505857936d0c86a9bc7fc3811f58b70f87f5b49'],
        'model-ngram-fp8-00005-of-00011.safetensors': [1920044984, '4304458e22571c0a8d11d3b453c61db2b3bbefc1162d3e11b459c25efbbea0bc'],
        'model-ngram-fp8-00006-of-00011.safetensors': [1920044984, '71d429169471cdb651082ec2fe6924fcb26c5d71bc3e1dd739f6bdc0b4183e92'],
        'model-ngram-fp8-00007-of-00011.safetensors': [1920044984, '6a063bcb2c4fbefd157f00a8fe58c09b9565371440613e37750137366af3f9c7'],
        'model-ngram-fp8-00008-of-00011.safetensors': [1920044984, '45765e82265393aed2f66825be163594b6c49330116a22f4a2696375d2a98d38'],
        'model-ngram-fp8-00009-of-00011.safetensors': [1920044992, 'cee64e34ea12ef071dbd1ad7467b1a6b763529bfc81fb8b719800367f68bf0fc'],
        'model-ngram-fp8-00010-of-00011.safetensors': [1920045000, 'c71a114fbebd4593d59fc2489548665e828022df9f61782bd63cb0b4934614c9'],
        'model-ngram-fp8-00011-of-00011.safetensors': [1280030138, '4331585b2f6ee4ed46d06dcf5be4df3af61c4f82859facb32f56e4ad21054512'],
        'model.safetensors.index.json': [14047693, '67baeffff987d5204320e0b8db2c9d01f1eaecb01357e60b7e33490f29798574'],
        'preprocessor_config.json': [476, '5193406987c561d139035b002868f738fa857545'],
        'processor_config.json': [1466, '72961992010aa0e4b3cdfc3bc7fc5a5e9789a300'],
        'tiktoken.model': [4827458, '0962a705e31bbe4a227efd28017240ad97378a5aeb16ea0fa0b818048dda7315'],
        'tokenizer-compat/chat_template.jinja': [11897, 'b197b4ac286fe3d94b5958305738eb4467f7fd0c'],
        'tokenizer-compat/merges.txt': [3600846, '082fa0b34cdf962184f3a67d538477c5dc2ee7d8'],
        'tokenizer-compat/tokenizer.json': [13305274, 'acfb8b5f1aefe5b6705cb33f4bd82e0525efcd6c26658f26a15397696983262e'],
        'tokenizer-compat/tokenizer_config.json': [8645, '3d4cff7c4b6ccdd4b1eecebdd23568b6508997ca'],
        'tokenizer-compat/vocab.json': [6970804, 'c36b3f76fb349636411f482a284d25df1bf7fdd1'],
        'tokenizer_config.json': [7745, 'a1862e2ccc7d28b1627589dc7d8d8bc2f6a91c74'],
        'video_preprocessor_config.json': [471, '99c30fc9460d75518770fbbb0f3804d77f671896'],
    }
    if atomic:
        repo_id = "AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF"
        revision = "dbc6fe05b1d4f517c2a7f166f092b7ff91c844fd"
        files = {
            "mmproj-Qwen4-35B-A3B-F16.gguf": [899283104,"2cbab98319622627295d8bc182e79e504e5417c868633119fe1c0037561f1855"],
            "Qwen4-35B-A3B-Uncensored-AD-IQ4_XS-00001-of-00002.gguf": [22629933344,"75b95aff33b71cbe5d90eb971aa3e98864f77eb46bb27321ff096f10f5f51135"],
            "Qwen4-35B-A3B-Uncensored-AD-IQ4_XS-00002-of-00002.gguf": [12800286912,"e9fc67c0527a3c4f3e38f58da39378a276bd32f9b4583968964c75e45ac0b1f4"],
            "Qwen4-35B-A3B-Uncensored-Repair-LoRA.gguf": [4006208,"3b7dcd443e382f838a2e39a8a20d499bee2adf2f1095d1e99e263975618fb1ae"],
        }
        vision = next(name for name in files if name.startswith("mmproj-"))
    cache = drive_root/"MyDrive"/"cogpu"/("atomic" if atomic else "vllm")/revision
    if spec:
        repo_id, revision, files = spec["repo"], spec["revision"], spec["files"]
        # Versions of one model share a revision but not their files.
        cache = drive_root/"MyDrive"/"cogpu"/"custom"/revision/spec["model"].partition(":")[2]
    def record(message):
        pending = root/"upload.new"
        value = message if message=="DONE" or message.startswith("ERROR ") else "BUSY "+message
        pending.write_text(value)
        pending.replace(sync)
    def mirror(src, dst, label, selection=None):
        import secrets
        suffix = "."+secrets.token_hex(12)+".partial"
        raw = (src/manifest).read_bytes()
        if raw.decode()!=revision:
            raise RuntimeError("云盘模型版本不匹配")
        selected = files if selection is None else selection
        entries = [(pathlib.Path(name),size,digest) for name,(size,digest) in selected.items()]
        total = sum(size for _,size,_ in entries)
        import threading, time
        from concurrent.futures import ThreadPoolExecutor
        lock = threading.Lock()
        done, last = 0, -1
        started = time.monotonic()
        def transfer(entry):
            nonlocal done, last
            rel,size,digest = entry
            source, target = src/rel, dst/rel
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name+suffix)
            checksum = file_hash(size,digest)
            try:
                with source.open("rb") as inp, tmp.open("wb") as out:
                    while chunk := inp.read(8*1024*1024):
                        out.write(chunk)
                        checksum.update(chunk)
                        with lock:
                            done += len(chunk)
                            percent = int(100*done/max(total,1))
                            if last != percent:
                                action = "正在存到云盘" if label=="保存" else "正在从 Google Drive 读取模型"
                                notify = record if label=="保存" else report
                                speed = done / 1e6 / max(.01,time.monotonic()-started)
                                notify(f"{action}|{percent}% {done/1e9:.1f}/{total/1e9:.1f} GB · 平均 {speed:.1f} MB/s")
                                last = percent
                if checksum.hexdigest()!=digest or tmp.stat().st_size!=size:
                    raise RuntimeError("模型文件校验失败")
                tmp.replace(target)
            finally:
                tmp.unlink(missing_ok=True)
        if label=="恢复":
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(transfer,sorted(entries,key=lambda e:-e[1])))
        else:
            for entry in entries:
                transfer(entry)
        dest = dst/manifest
        dest.parent.mkdir(parents=True,exist_ok=True)
        pending = dest.with_name(dest.name+suffix)
        pending.write_bytes(raw)
        pending.replace(dest)
    def cache_plan(directory):
        # Existing text-only snapshots use the same revision and completion marker.
        if atomic and (directory/manifest).is_file() and not (directory/vision).is_file():
            return {name:spec for name,spec in files.items() if name != vision}, {vision:files[vision]}
        return files, None

    report("正在检查磁盘空间")
    if not (models/manifest).is_file() and shutil.disk_usage(models).free < sum(size for size,_ in files.values()):
        raise RuntimeError(no_room)
    supplement = None
    use_drive = os.environ.get("CC_DRIVE")=="yes" and not (models/manifest).is_file()
    if use_drive:
        while saving():
            report("正在等上一个模型存好，再打开云盘")
            time.sleep(3)
        report("CC_MOUNT")
        for _ in range(600):
            if drive_root.is_mount() and (drive_root/"MyDrive").is_dir():
                break
            time.sleep(1)
        else:
            raise RuntimeError("Google Drive 挂载超时")
        if (cache/manifest).is_file():
            report("在云盘找到了模型，准备读取")
            cached, supplement = cache_plan(cache)
            mirror(cache,models,"恢复",cached)
        else:
            report("云盘还没有这个模型，准备下载")
    if not (models/manifest).exists():
        fetch_model(files)
    else:
        _, missing = cache_plan(models)
        if missing:
            fetch_model(missing)
    def detach():
        from google.colab import drive
        drive.flush_and_unmount(timeout_ms=900000)
        for _ in range(30):
            if not drive_root.is_mount():
                return
            time.sleep(1)
        raise RuntimeError("云盘仍连接着，未能确认保存完成")
    report("正在把模型载入内存|首次可能要几分钟")
    from concurrent.futures import ThreadPoolExecutor
    loader = ThreadPoolExecutor(max_workers=1)
    warmed = loader.submit(load_llama if llama else load_vllm)
    if use_drive and (supplement or not (cache/manifest).is_file()):
        import threading
        def save():
            problem = None
            try:
                mirror(models,cache,"保存",supplement)
                record("正在等 Google 云盘确认保存")
            except Exception as exc:
                full = getattr(exc,"errno",None) in (errno.ENOSPC,errno.EDQUOT)
                problem = "云盘空间不足" if full else "复制失败："+type(exc).__name__
            try:
                detach()
            except Exception as exc:
                problem = problem or "未能确认同步完成："+type(exc).__name__
            record("ERROR "+problem if problem else "DONE")
        record("正在把模型存到 Google 云盘")
        threading.Thread(target=save,daemon=False).start()
    elif use_drive:
        report("正在断开云盘连接")
        detach()
    if not warmed.done():
        report("正在把模型载入内存|首次可能要几分钟")
    warmed.result()
    loader.shutdown()
    report("模型已载入，可以开始连接")
    # llama.cpp has no code for a T4 in its release. The driver compiles it during the first answer.
    if os.environ.get("CC_STATS")=="1" or "T4" in gpu_info:
        report("正在为 T4 编译模型程序，约需 2 分钟" if "T4" in gpu_info else "正在让模型试着回答一句话")
        begin = time.monotonic()
        body = low_budget(dict(model=tag,stream=False,max_tokens=1152,
                              messages=[dict(role="user",content="只回复你好")]))
        request = urllib.request.Request("http://127.0.0.1:18992/v1/messages",
            json.dumps(body).encode(),headers={"Content-Type":"application/json","anthropic-version":"2023-06-01"})
        with urllib.request.urlopen(request,timeout=300) as response:
            result = json.load(response)
        count = result.get("usage",{}).get("output_tokens",0)
        (root/"stats").write_text(f"{tag} 测试用时 {time.monotonic()-begin:.1f} 秒，输出 {count} token")
    # The gateway only listens on the VM loopback interface.
    serve_gateway(tag, sync, root, low_budget)

def serve_gateway(tag, sync, root, low_budget):
    import http.client, http.server, secrets, select, socket, threading
    from urllib.parse import urlsplit
    from metrics import sample
    key = secrets.token_hex(32)
    def first_event(head):
        # The first event that carries an answer or an error, once it is complete.
        for block in head.split(b"\n\n")[:-1]:
            name = re.match(rb"event: (\S+)",block)
            name = name[1].decode() if name else "" if block.startswith(b"data:") else None
            if name not in (None,"message_start","response.created","response.in_progress"):
                return name
    class Upstream(socket.socket):
        # The model works on a request until its connection closes, and on an L4 the next message waits for that.
        # So while waiting for output, also notice that the client left.
        def recv_into(self, *args):
            ready = select.select([self,self.client],[],[],900)[0]
            if self not in ready and not (ready and self.client.recv(1,socket.MSG_PEEK)):
                raise ConnectionAbortedError
            return super().recv_into(*args)
    class Gateway(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def handle_api(self):
            if not secrets.compare_digest(self.headers.get("X-CC-Session",""),key):
                return self.send_error(403)
            pathlib.Path("/tmp/cogpu.alive").touch()
            route = urlsplit(self.path).path
            if self.command == "GET" and route == "/cc-monitor":
                self.send_response(200)
                self.send_header("Content-Type","application/json")
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                self.wfile.write(json.dumps(sample()).encode())
                return
            if self.command == "GET" and route == "/cc-sync":
                state = sync.read_text() if sync.exists() else "NONE"
                self.send_response(200)
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                self.wfile.write(state.encode())
                return
            allowed = {"GET": ("/v1/models",),
                       "POST": ("/v1/messages","/v1/messages/count_tokens","/v1/responses")}
            if route not in allowed[self.command]:
                return self.send_error(404)
            if self.headers.get("Transfer-Encoding"):
                return self.send_error(411)
            length = self.headers.get("Content-Length","0")
            if not length.isdecimal() or len(length)>9 or int(length)>64000000:
                return self.send_error(413)
            body = self.rfile.read(int(length))
            if self.command=="POST":
                try:
                    payload = json.loads(body)
                    payload["model"] = tag
                    body = json.dumps(low_budget(payload),ensure_ascii=False).encode()
                except (TypeError,ValueError,AttributeError):
                    return self.send_error(400)
            headers = {h:self.headers[h] for h in ("Content-Type","anthropic-version","anthropic-beta","Accept") if h in self.headers}
            # A model can open its answer in a format that llama.cpp rejects, as gpt-oss often does.
            # The client has seen nothing yet, so ask again instead of ending its chat.
            for attempt in range(5):
                upstream = http.client.HTTPConnection("127.0.0.1",18992)
                try:
                    upstream.connect()
                    upstream.sock = Upstream(fileno=upstream.sock.detach())
                    upstream.sock.client = self.connection
                    upstream.request(self.command,route,body=body,headers=headers)
                    response = upstream.getresponse()
                    head = b""
                    if response.getheader("Content-Type","").startswith("text/event-stream"):
                        while first_event(head) is None and (data := response.read1(65536)):
                            head += data
                except BaseException:
                    upstream.close()
                    raise
                if first_event(head) != "error" or attempt == 4:
                    break
                upstream.close()
            try:
                self.send_response(response.status)
                self.send_header("Content-Type",response.getheader("Content-Type","application/json"))
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                self.wfile.write(head)
                while data := response.read1(65536):
                    self.wfile.write(data)
            finally:
                upstream.close()
        do_GET = do_POST = handle_api
    gateway = http.server.ThreadingHTTPServer(("127.0.0.1",0),Gateway)
    threading.Thread(target=gateway.serve_forever,daemon=True).start()
    report("CC_READY="+str(gateway.server_port)+":"+key)
    try:
        deadline = time.monotonic()+600
        while not (root/"close").exists():
            if os.environ["CC_REUSE"]=="yes" and not (root/"joined").exists() and time.monotonic()>deadline:
                break
            time.sleep(.5)
    finally:
        gateway.shutdown()
        gateway.server_close()
        (root/"closed").touch()
try:
    prepare()
except Exception as exc:
    import traceback
    traceback.print_exc()
    previous = pathlib.Path("status")
    stage = previous.read_text().partition("|")[0] if previous.exists() else "启动"
    if isinstance(exc, urllib.error.HTTPError):
        exc = RuntimeError(str(exc)+" "+exc.read(180).decode(errors="replace"))
    detail = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
    report("CC_ERROR="+stage+" / "+detail.splitlines()[0][:200])
"""
# The computer can lose power, sleep or go offline without starting the idle timer.
# Polls and authenticated gateway requests touch cogpu.alive. Release the VM after
# 30 minutes without either. A parked VM belongs to the timer in idle.py.
watchdog = r"""
import fcntl, pathlib, time
from google.colab import runtime
LIMIT = 1800
alive = pathlib.Path("/tmp/cogpu.alive")
idle = pathlib.Path("/tmp/cogpu.idle")
seen = None
while not pathlib.Path("close").exists():
    with open("/tmp/cogpu.lock","a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        contact = alive.stat().st_mtime_ns
        if contact != seen or idle.exists():
            seen = contact
            since = time.monotonic()
        elif time.monotonic()-since > LIMIT:
            try:
                runtime.unassign()
            except Exception as exc:
                print(type(exc).__name__, flush=True)
    time.sleep(15)
"""
pathlib.Path("/tmp/cogpu.alive").touch()
if not job_dir.exists():
    job_dir.mkdir(mode=0o700)
    with (job_dir/"watchdog.log").open("w") as log:
        subprocess.Popen([sys.executable, "-c", watchdog], cwd=job_dir,
            start_new_session=True, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    (job_dir/"metrics.py").write_text(os.environ.pop("CC_SAMPLE_SRC"))
    with (job_dir/"worker.log").open("w") as log:
        proc = subprocess.Popen([sys.executable, "-u", "-c", worker], cwd=job_dir,
            start_new_session=True, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    (job_dir/"pid").write_text(str(proc.pid))
print("CC_STARTED")
