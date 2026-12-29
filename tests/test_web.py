import ast
import http.client
import http.server
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"lib"))
import models
import progress
import web
import words


def options(**changes):
    return SimpleNamespace(**{**dict(gpu="auto", drive="no", model=models.NORMAL, context="auto", minutes=60, mode=None), **changes})


class WebTests(unittest.TestCase):
    def setUp(self):
        language = patch.dict(os.environ, COGPU_LANGUAGE="zh")  # The page sets it for the process that owns the GPU.
        language.start()
        self.addCleanup(language.stop)

    def ask(self, method, path, **headers):
        client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            client.request(method, path, "{}" if method == "POST" else None, headers)
            response = client.getresponse()
            return response.status, response.read(), response
        finally:
            client.close()

    def test_only_the_page_with_its_key_is_answered(self):
        control = MagicMock()
        control.state.return_value = {"phase": "off"}
        control.chat.return_value = ("http://127.0.0.1:9/", "signed=in")
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), web.handler(control, "secret")) as server:
            self.port = server.server_port
            threading.Thread(target=server.serve_forever, daemon=True).start()
            home, cookie = f"http://127.0.0.1:{self.port}", {"Cookie": f"cogpu-{self.port}=secret"}
            for path, headers in (("/state", {}), ("/?key=wrong", {}), ("/?key=%C3%A9", {}), ("/state", {**cookie, "Host": "evil.example"}),
                                  ("/state", {"Cookie": f"cogpu-{self.port}=wrong"}), ("/state", {"Cookie": "cogpu-1=secret"})):
                self.assertEqual(self.ask("GET", path, **headers)[0], 403, (path, headers))
            for headers in ({}, cookie, {**cookie, "Origin": "https://evil.example"}, {"Origin": home}):
                self.assertEqual(self.ask("POST", "/off", **headers)[0], 403, headers)
            control.off.assert_not_called()

            status, _, response = self.ask("GET", "/?key=secret")
            self.assertEqual((status, response.getheader("Location")), (303, "/"))  # The key leaves the address bar.
            self.assertIn("HttpOnly; SameSite=Strict", response.getheader("Set-Cookie"))
            self.assertEqual(json.loads(self.ask("GET", "/state", **cookie)[1]), {"phase": "off"})
            status, page, response = self.ask("GET", "/", **cookie)
            self.assertEqual(status, 200)
            self.assertNotIn(b"NONCE", page)
            self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
            status, body, response = self.ask("POST", "/chat", **cookie, Origin=home)
            self.assertEqual((status, json.loads(body), response.getheader("Set-Cookie")), (200, {"url": "http://127.0.0.1:9/"}, "signed=in"))
            control.on.side_effect = ValueError("请先选一张显卡。")
            self.assertEqual(self.ask("POST", "/on", **cookie, Origin=home)[0], 409)
            server.shutdown()

    def test_progress_lines_for_the_page(self):
        for shown, expected in ((("正在申请 L4（第 1/1 张）",), ("正在申请 L4（第 1/1 张）", None)),
                                (("正在下载模型", "0% 0.1/45.5 GB"), ("正在下载模型，0.1 / 45.5 GB", 0)),
                                (("正在下载模型", "45% 20.5/45.5 GB"), ("正在下载模型，20.5 / 45.5 GB", 45)),
                                (("正在下载模型", "45% 20.5/45.5 GB · 已有 42 秒没有收到数据"), ("正在下载模型，20.5 / 45.5 GB，已有 42 秒没有收到数据", 45))):
            with self.subTest(shown=shown):
                stream = io.StringIO()
                progress.Progress(stream).show(*shown)
                self.assertEqual(web.progress(stream.getvalue().strip()), expected)
        self.assertEqual(web.progress(""), ("", None))
        self.assertEqual(web.progress("上一个请求正在退出，等待完成后重新核对显卡。Ctrl+C 取消等待。"), ("上一个请求正在退出，等待完成后重新核对显卡", None))

    def test_every_problem_has_its_own_english_text(self):
        lib = Path(web.__file__).parent
        shown = {"30 分钟没有聊天，已自动关机。", "OpenCode 意外退出。显卡会保留 15 分钟，可以重新开始，或直接关机。"}
        for module in ("runtimes", "chats", "owner", "web"):
            for node in ast.walk(ast.parse((lib/(module+".py")).read_text(encoding="utf8"))):
                if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args:
                    text = node.exc.args[0]
                    if isinstance(text, ast.JoinedStr):
                        text = "".join(part.value if isinstance(part, ast.Constant) else "7" for part in text.values)
                    elif isinstance(text, ast.Constant):
                        text = text.value
                    else:
                        continue  # Text from the machine. The page points to the terminal.
                    shown.add(text)
        self.assertGreater(len(shown), 40)
        for text in sorted(shown) + ["这一步出了问题：磁盘已满"]:
            with self.subTest(text):
                reply = words.both(text)["en"]
                self.assertNotRegex(reply, r"[\u4e00-\u9fff]|\$\d|undefined")
                self.assertEqual(reply.startswith("That did not work. The"), text.startswith("这一步"))

    def test_offers_only_cards_that_hold_the_model(self):
        with patch.object(models, "load", return_value={"size": 30e9}):
            self.assertEqual(web.Control(options(model="big/model")).fitting, ["A100", "T4"])
        self.assertEqual(web.Control(options(gpu="H100")).fitting, ["auto", "A100", "L4", "H100", "T4"])

    def test_a_switch_to_a_t4_asks_colab_what_is_on(self):
        for listed, started in (("No active sessions found on server.", True), ("[?] left | Hardware: A100 | Status: IDLE", False),
                                ("[cogpu-l4] ep | Hardware: L4 | Status: IDLE", False)):
            control = web.Control(options())
            control.cards = {}  # What the page still shows
            with self.subTest(listed), patch.object(web.runtimes, "listing", return_value=listed):
                if started:
                    control.on("T4", True)
                else:
                    with self.assertRaisesRegex(RuntimeError, "没有申请 T4"):
                        control.on("T4", True)
                self.assertEqual((control.busy, control.wanted.is_set()), (started, started))

    def test_a_t4_runs_a_model_that_fits_it(self):
        for model, size, small in ((models.NORMAL, 0, models.SMALL), ("org/big", 20e9, models.SMALL), ("org/tiny", 5e9, "org/tiny")):
            with patch.object(models, "load", return_value={"size": size}):
                control = web.Control(options(model=model, context="131072"))
                self.assertEqual((control.model("A100"), control.model("T4")), (model, small))
                for card, context in (("A100", "131072"), ("T4", "131072" if small == model else "auto")):
                    control.opt.gpu = card
                    with patch.object(web.chats, "chat") as chat, patch.object(web.signal, "signal"):
                        control.run()
                    self.assertEqual(chat.call_args.args[3:5], (control.model(card), context))

    def test_releases_the_gpu_after_half_an_hour_without_a_token(self):
        for name, readings, windows, ended in (
                ("idle", [5, 5], 1, True), ("wrote", [5, 6], 1, False), ("other window", [5, 5], 2, False),
                ("no reading", [5, OSError()], 1, False), ("no counter", [None, None], 1, False)):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp)/"port").write_text("1")
                (Path(tmp)/"header").write_text("X-CC-Session: key")
                control = web.Control(options())
                control.server = MagicMock()
                control.used, control.tokens, control.checked = 1000, None, 0
                readings = [reading if isinstance(reading, OSError) else {"tokens": reading} for reading in readings]
                with patch.object(control, "hub", return_value=Path(tmp)), patch.object(web.chats, "ready_info", return_value=[tmp]), \
                        patch.object(web.chats, "clients", return_value=["window"]*windows), \
                        patch.object(web.monitor, "via_ssh", side_effect=readings), \
                        patch.object(control, "release") as release, patch.object(web.time, "monotonic") as clock:
                    for clock.return_value in (1000, 1000+web.IDLE):
                        control.tick()
                    self.assertEqual(release.call_count, ended)
                self.assertEqual("自动关机" in control.error, ended)

    def test_a_failed_request_is_not_shown_as_a_gpu_that_is_on(self):
        control = web.Control(options(gpu="A100"))
        control.busy, control.cards = True, {web.chats.SESSION: "A100"}  # Seen while the request was open
        with patch.object(web.chats, "chat", side_effect=SystemExit(1)), patch.object(web.signal, "signal"):
            control.run()
        self.assertEqual(control.state()["phase"], "checking")
        with patch.object(web.runtimes, "listing", return_value=""), patch.object(web.runtimes, "inventory", side_effect=lambda *_: setattr(control, "busy", False) or {"cogpu-a100": "A100"}), \
                patch.object(web.sp, "run", return_value=MagicMock(returncode=1)), \
                patch.object(control.look, "wait", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            control.busy = True
            control.watch()
        self.assertIsNone(control.cards)

    def test_a_gpu_that_is_gone_is_not_shown_as_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            control = web.Control(options())
            control.server, control.used, control.checked = MagicMock(), time.monotonic(), time.monotonic()
            with patch.object(control, "hub", return_value=Path(tmp)):
                control.tick()
                control.server.end.assert_not_called()
                (Path(tmp)/"done").write_text("1")
                control.tick()
                control.server.end.assert_called_once()

    def test_says_when_colab_cannot_be_reached(self):
        control, phases = web.Control(options()), []
        with patch.object(web.runtimes, "listing", side_effect=RuntimeError("no network")), \
                patch.object(control.look, "wait", side_effect=lambda _: phases.append(control.state()["phase"]) or
                             (len(phases) == 2 and self.fail("stop"))), self.assertRaises(AssertionError):
            control.watch()
        self.assertEqual(phases, ["checking", "unreachable"])

    def test_a_gpu_that_cogpu_did_not_name_is_shown_and_released_only_when_asked(self):
        control = web.Control(options())
        listed = "[?] ep-1 | Hardware: A100 | Shape: Standard | Variant: GPU\n[?] ep-2 | Hardware: CPU | Shape: Standard | Variant: DEFAULT"
        with patch.object(web.runtimes, "listing", return_value=listed), patch.object(web.runtimes, "pending", return_value=None), \
                patch.object(web.sp, "run", return_value=MagicMock(returncode=1)), \
                patch.object(control.look, "wait", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            control.watch()
        self.assertEqual((control.state()["phase"], control.state()["strays"]), ("off", {"ep-1": "A100"}))
        with patch.object(web.owner, "colab", return_value=MagicMock(returncode=0)) as colab:
            control.release_stray("ep-2")
            colab.assert_not_called()
            control.release_stray("ep-1")
            colab.assert_called_once_with("stop", "-s", "ep-1")
            colab.return_value.returncode = 1
            with self.assertRaisesRegex(RuntimeError, "A100"):
                control.release_stray("ep-1")

    def test_cancelling_leaves_another_window_waiting(self):
        for card, windows, kept in ((None, 2, True), (None, 1, None), ("A100", 2, None)):
            with self.subTest(card=card, windows=windows), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp)/f"client-{os.getpid()}").touch()
                if card:
                    (Path(tmp)/"hardware").write_text(card)
                control = web.Control(options())
                with patch.object(control, "hub", return_value=Path(tmp)), patch.object(web.chats, "clients", return_value=["window"]*windows), \
                        patch.object(web.chats, "stop") as stop, patch.object(web.signal, "raise_signal") as leave:
                    self.assertEqual(control.release(), kept)
                self.assertEqual((leave.call_count, stop.call_count), (1, 0) if kept else (0, 1))

    def test_a_closed_terminal_does_not_interrupt_the_chat(self):
        terminal = MagicMock()
        terminal.write.side_effect = OSError("gone")
        screen = web.Screen(terminal)
        stream = io.TextIOWrapper(screen, encoding="utf8", write_through=True)
        print("第一行\n[A100] 暂时没有空卡，正在确认显卡…\ncogpu: 没有空卡\n半", end="", file=stream)
        self.assertEqual((screen.line, screen.problem, screen.reason), ("cogpu: 没有空卡", "没有空卡", "暂时没有空卡。"))
        stream.detach()

    def test_reads_what_an_english_terminal_started(self):
        self.assertEqual(web.progress("Total 00:16  ·  this step 00:04  ·  Downloading the model  ██░░░░  10%  5  1.0 / 10.0 GB  average 5.0 MB/s"),
                         ("Downloading the model, 1.0 / 10.0 GB", 10))
        screen = web.Screen(MagicMock())
        screen.write("[A100] Google did not answer in time. Checking your GPUs…\n".encode())
        self.assertEqual(screen.reason, "Google did not answer in time.")

    def test_ending_the_server_ends_what_it_started(self):
        code = ("import subprocess, sys, time\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "open(sys.argv[1], 'w').write(str(child.pid))\ntime.sleep(60)")
        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp)/"pid"
            server = web.Server([sys.executable, "-c", code, str(note)], dict(os.environ), lambda: None)
            deadline = time.monotonic()+20
            while not (note.exists() and note.read_text()) and time.monotonic() < deadline:
                time.sleep(.05)
            child = int(note.read_text())
            server.end()
            self.assertIsNotNone(server.poll())
            if os.name == "nt":
                shown = sp.run(["tasklist", "/FI", f"PID eq {child}"], capture_output=True, text=True).stdout
                self.assertNotIn(str(child), shown)
            else:
                while time.monotonic() < deadline:
                    shown = sp.run(["ps", "-o", "stat=", "-p", str(child)], capture_output=True, text=True).stdout.strip()
                    if not shown or shown.startswith("Z"):
                        break
                    time.sleep(.05)
                self.assertTrue(not shown or shown.startswith("Z"), shown)


if __name__ == "__main__":
    unittest.main()
