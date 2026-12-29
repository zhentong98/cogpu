"""One local page: switch the GPU on and off, see what it costs, open a chat in OpenCode.

This process is the chat window. If it ends for any reason, the GPU follows the same exit rules as a
terminal chat. The main thread runs the chat, the other threads answer the page.
"""
import base64
import http.client
import http.server
import io
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess as sp
import sys
import threading
import time
from urllib.parse import parse_qs, quote, urlsplit
import webbrowser

import chats
import models
import monitor
import owner
import runtimes
import words

NAMES = {models.NORMAL: "Qwen4 35B", models.ATOMIC: "AtomicChat", models.SMALL: "gpt-oss 20B"}
IDLE = 1800  # Seconds without a generated token before the GPU is released
FAILURES = (RuntimeError, ValueError, OSError, sp.SubprocessError)


class Screen(io.RawIOBase):
    """Stands in for the terminal of a chat. Keeps the last line for the page and still shows everything."""

    def __init__(self, terminal):
        self.terminal, self.rest, self.line, self.problem, self.reason = terminal, b"", "", "", ""

    def writable(self):
        return True

    def write(self, data):
        *lines, self.rest = (self.rest+bytes(data)).split(b"\n")
        for line in filter(None, (line.decode("utf8", "replace").strip() for line in lines)):
            try:
                print(words.english(line) if words.chosen() == "en" else line, file=self.terminal, flush=True)
            except OSError:
                pass  # The terminal is closed, but the GPU still needs an orderly end.
            self.line = line
            if line.startswith("cogpu: "):
                self.problem = line[7:]
            # A terminal that started the GPU may have written in English.
            refused = re.fullmatch(r"\[\w+\] (.+)(?:，正在确认显卡…|\. Checking your GPUs…)", line)
            if refused:
                self.reason = refused[1]+("。" if "，" in line else ".")
        return len(data)


def progress(line):
    """Split one progress line into words for the page and a percentage."""
    line = re.sub(r"^(?:共|Total) [\d:]+  ·  (?:(?:这一步|this step) [\d:]+  ·  )?| · Ctrl\+C (?:取消|cancels)$|Ctrl\+C 取消等待。$", "", line).rstrip("。…")
    comma = "，" if words.CHINESE.search(line) else ", "
    found = re.search(r"  [█░]+  (\d+)%  \S+  ([^ ]+ / [^ ]+ GB)", line)
    if found:
        silent = re.search(r"已有 \d+ 秒没有收到数据|no data for \d+ seconds", line)
        return comma.join([line[:found.start()], found[2], *([silent[0]] if silent else [])]), int(found[1])
    return line.replace("  ", comma), None


class Server(sp.Popen):
    """OpenCode's web server, in its own process group so that npm's wrapper cannot leave it behind."""

    def __init__(self, command, env, tick):
        self.tick = tick
        group = {"creationflags": sp.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        super().__init__(command, env=env, stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, **group)

    def wait(self, timeout=None):
        if timeout is not None:
            return super().wait(timeout)
        try:
            while True:
                try:
                    return super().wait(1)
                except sp.TimeoutExpired:
                    self.tick()
        except KeyboardInterrupt:
            self.end()
            raise

    def end(self):
        if self.poll() is None:
            if os.name == "nt":
                sp.run(["taskkill", "/T", "/F", "/PID", str(self.pid)], stdin=sp.DEVNULL, capture_output=True)
            else:
                try:
                    os.killpg(self.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            try:
                super().wait(10)
            except sp.TimeoutExpired:
                self.kill()


class Control:
    def __init__(self, opt):
        self.opt = opt
        self.password, self.started = secrets.token_urlsafe(24), time.time()
        self.lock = threading.Lock()
        self.wanted, self.look = threading.Event(), threading.Event()
        self.busy = self.stopping = self.ended = self.quitting = self.dropping = False
        self.server = self.port = self.reused = None
        self.error, self.usage, self.cards, self.seen = "", {}, None, time.monotonic()
        self.strays = {}  # GPUs that cogpu did not name
        self.misses = 0  # Checks in a row that Colab did not answer
        self.screen = Screen(sys.stderr)
        size = models.load(opt.model)["size"] if models.custom(opt.model) else 0
        self.fitting = [card for card in runtimes.TESTED if models.fit(size, card) != "no"]
        if len(self.fitting) > 1:
            self.fitting.insert(0, "auto")
        self.fitting += [card for card in dict.fromkeys((opt.gpu, "T4")) if card not in ("auto", *self.fitting)]
        self.small = opt.model if opt.gpu == "T4" or size and models.fit(size, "T4") == "yes" else models.SMALL

    def model(self, card):
        return self.small if card == "T4" else self.opt.model

    # Main thread

    def loop(self):
        while not self.quitting:
            if self.wanted.wait(.5):
                self.wanted.clear()
                self.run()

    def quit(self, *_):
        """Handle Ctrl+C, a closed terminal or a shutdown. A second signal must not cut the first one short."""
        if self.dropping:  # Our own signal: leave this chat, keep the page.
            self.dropping = False
            raise KeyboardInterrupt
        if not self.quitting:
            self.quitting = True
            raise KeyboardInterrupt

    def run(self):
        opt, terminal = self.opt, sys.stderr
        self.screen.line = self.screen.problem = self.screen.reason = ""
        sys.stderr = io.TextIOWrapper(self.screen, encoding="utf8", write_through=True)
        try:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                self.port = sock.getsockname()[1]
            model = self.model(opt.gpu)
            if models.custom(model):
                models.load(model)  # The first use of a T4 looks up its model.
            chats.chat(opt.gpu, "yes", opt.drive, model, opt.context if model == opt.model else "auto", opt.minutes,
                       "serve", "--hostname", "127.0.0.1", "--port", str(self.port),
                       agent="opencode", mode="off" if opt.mode != "on" else None, launch=self.launch)
            if not self.ended:
                self.error = "OpenCode 意外退出。显卡会保留 15 分钟，可以重新开始，或直接关机。"
        except KeyboardInterrupt:
            if self.quitting:
                raise
        except (SystemExit, *FAILURES) as exc:
            problem = self.screen.problem or ("" if isinstance(exc, SystemExit) else runtimes.reason(exc)) or "没有成功，请再试一次。"
            if not self.ended or re.search("无法确认|Could not confirm", problem):
                self.error = re.sub(r"[ ，]*请用 cogpu (--)?status.*$| Run cogpu status to see.*$", "", problem).rstrip("。.")
                self.error += "。" if words.CHINESE.search(self.error) else "."
                if re.search("没有名字|without a name", self.error):  # The page has a button for this.
                    self.error = "Google 没有及时回应，但可能已经开了一张显卡。请看费用一栏。"
        finally:
            sys.stderr.detach()
            sys.stderr = terminal
            signal.signal(signal.SIGINT, self.quit)  # Leaving a chat ignores Ctrl+C.
            self.server = self.cards = self.reused = None  # A request in progress can look like a GPU that is on.
            self.usage.pop("rate", None)
            self.busy = False
            self.look.set()

    def launch(self, command, env):
        self.used, self.tokens, self.checked = time.monotonic(), None, 0
        self.server = Server(command, dict(env, OPENCODE_SERVER_PASSWORD=self.password), self.tick)
        return self.server

    def tick(self):
        """Release the GPU after half an hour in which the model wrote nothing and no other window used it."""
        now = time.monotonic()
        try:
            done = self.hub()/"done"
            if done.exists():  # The GPU is gone. Its owner has written down why, unless someone turned it off.
                if done.read_text() == "0":
                    self.ended, self.error = True, "这张显卡已经在别的窗口关掉了。"
                self.server.end()
                return
        except OSError:
            pass
        if now-self.checked >= 30:
            self.checked = now
            try:
                hub = self.hub()
                tmp = Path(chats.ready_info(hub)[0])
                tokens = monitor.via_ssh((int((tmp/"port").read_text()), (tmp/"header").read_text().split()[-1])).get("tokens")
                if tokens is None or tokens != self.tokens or len(chats.clients(hub)) > 1:
                    self.tokens, self.used = tokens, now
            except (*FAILURES, http.client.HTTPException):
                self.used = now  # Without a reading there is no proof that nobody is chatting.
        if now-self.used >= IDLE and not self.ended:
            self.ended, self.error = True, "30 分钟没有聊天，已自动关机。"
            self.release()

    # Threads

    def hub(self):
        return chats.HOME/chats.ACTIVE.read_text().strip()

    def watch(self):
        """Ask Colab while someone is looking. Every answer takes a few seconds."""
        while True:
            if time.monotonic()-self.seen < 60:
                busy = self.busy
                try:
                    listed = runtimes.listing()
                    cards = {name: card for name, card in runtimes.inventory(False, listed).items() if card in runtimes.CARDS}
                    self.strays, self.misses = runtimes.unnamed(listed), 0
                    shown = sp.run(["colab", "usage"], capture_output=True, text=True, stdin=sp.DEVNULL, timeout=20)
                    if not shown.returncode:
                        self.usage = {key: float(value.replace(",", "")) for key, value in (
                            ("balance", monitor.field(shown.stdout, "Current balance")),
                            ("rate", monitor.field(shown.stdout, "Usage rate"))) if value != "—"}
                    if busy == self.busy:
                        self.cards = cards
                except FAILURES:
                    self.misses += 1
            self.look.wait(20 if self.cards is not None or self.misses > 1 else 3)
            self.look.clear()

    def request(self, method, path, body=None, status=200):
        client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            token = base64.b64encode(f"opencode:{self.password}".encode()).decode()
            client.request(method, path, body and json.dumps(body), {
                "Authorization": "Basic "+token, "Accept": "text/html" if status == 302 else "application/json", "Content-Type": "application/json"})
            response = client.getresponse()
            if response.status != status:
                raise RuntimeError("OpenCode 没有按预期回应。请关机，运行 opencode upgrade --major 更新后再试。")
            return response.read(), response.getheader("Set-Cookie")
        finally:
            client.close()

    def answer(self, *args):
        return json.loads(self.request(*args)[0])

    def kept(self):
        """A GPU that is on without this page, for example one left by a terminal chat."""
        return next(iter((self.cards or {}).items()), (None, None))

    def state(self):
        self.seen = time.monotonic()
        text, percent = progress(self.screen.line)
        phase, card, others, loaded = "off", None, len(self.cards or {}), None
        if self.busy:
            phase, card = "preparing" if self.reused else "waiting", self.reused
            others -= chats.SESSION in (self.cards or {})
            try:
                card = (self.hub()/"hardware").read_text().strip()
                phase = "drive" if (self.hub()/"mount").exists() else "preparing"
                if self.server:
                    self.answer("GET", "/api/info")
                    phase = "ready"
            except (OSError, ValueError, http.client.HTTPException):
                pass
            except RuntimeError as exc:
                self.error = str(exc)
        elif self.cards is None:
            phase = "unreachable" if self.misses > 1 else "checking"
        elif self.cards:
            (name, card), phase, others = self.kept(), "kept", others-1
            try:
                loaded = (runtimes.directory(name)/"last-model").read_text().strip()
            except OSError:
                pass
        if self.stopping:
            phase = "stopping"
        ready = phase == "ready"
        return dict(phase=phase, card=card, others=others, error=words.both(self.error), **self.usage, cards=self.fitting, strays=self.strays,
                    text=words.both(text if phase in ("waiting", "preparing") else "", ""),
                    reason=words.both(self.screen.reason if phase == "waiting" else ""),
                    loaded=NAMES.get(loaded, loaded) if loaded not in (None, self.model(card)) else None, percent=percent if phase == "preparing" else None,
                    idle=max(0, int(IDLE-(self.seen-self.used))) if ready else None,
                    chosen=self.opt.gpu, model=NAMES.get(self.opt.model, self.opt.model), small=NAMES.get(self.small, self.small), folder=str(Path.cwd()), asks=self.opt.mode != "on")

    def on(self, gpu, alone=False):
        if alone:  # The wait that just ended may have left a GPU that the page has not seen yet.
            listed = runtimes.listing()
            self.strays = runtimes.unnamed(listed)
            if self.strays or runtimes.inventory(False, listed):
                self.look.set()
                raise RuntimeError(f"没有申请 {gpu}，因为还有别的显卡开着。")
        with self.lock:
            if self.busy or self.stopping:
                return
            card = self.kept()[1]
            if card is None and gpu not in self.fitting:
                raise ValueError("请先选一张显卡。")
            self.opt.gpu, self.error, self.ended, self.busy, self.reused = card or gpu, "", False, True, card
        self.wanted.set()

    def release(self):
        """End our own chat. The process that owns the GPU then releases it. Return True if another window keeps it."""
        try:
            hub = self.hub()
            if (hub/f"client-{os.getpid()}").exists():  # Never another window's request
                if len(chats.clients(hub)) > 1 and not (hub/"hardware").exists():
                    self.dropping = True
                    signal.raise_signal(signal.SIGINT)  # Another window still waits for this GPU.
                    return True
                chats.stop()
        except OSError:
            pass
        if self.server:
            self.server.end()

    def off(self):
        with self.lock:
            if self.stopping:
                return
            self.stopping = self.ended = True
            self.error = ""
        try:
            name, left = self.kept()[0], False
            for _ in range(240):  # A request in progress must reach Colab before it can be undone.
                if not self.busy:
                    break
                left = left or self.release()
                name = None if left else chats.SESSION
                time.sleep(.5)
            if name and name != chats.SESSION:
                chats.use(name)
            if name:
                chats.stop()  # A terminal may be using or preparing it.
                current = owner.retry(lambda: owner.state(name))
                if current:
                    owner.stop(name, current[0])
            self.cards = {key: card for key, card in (self.cards or {}).items() if key != name}
            self.error = ""
        except FAILURES as exc:
            self.error = runtimes.reason(exc)
        finally:
            self.stopping = False
            self.usage.pop("rate", None)
            self.look.set()

    def release_stray(self, endpoint):
        if endpoint in self.strays:
            stopped = owner.colab("stop", "-s", endpoint)
            self.look.set()
            if stopped.returncode:
                raise RuntimeError(f"无法确认 {self.strays[endpoint]} 已关闭。")

    def chat(self):
        """Return the address of this page's newest chat in the folder, and the cookie that signs in to it."""
        try:
            return self.open_chat()
        except (OSError, ValueError, LookupError, TypeError, http.client.HTTPException):
            raise RuntimeError("聊天页没有打开，请再按一次开始聊天。") from None

    def open_chat(self):
        folder = os.path.realpath(os.getcwd())
        recent = self.answer("GET", "/api/session?limit=1&directory="+quote(folder, safe=""))["data"]
        if not recent or recent[0]["time"]["created"] < self.started*1000:
            recent = [self.answer("POST", "/api/session", {"location": {"directory": folder}})["data"]]
        code = self.answer("POST", "/api/pair")["code"]
        cookie = self.request("GET", "/auth/connect/"+quote(code, safe=""), None, 302)[1]
        origin = f"http://127.0.0.1:{self.port}"
        server = base64.urlsafe_b64encode(origin.encode()).decode().rstrip("=")
        return f"{origin}/server/{server}/session/{recent[0]['id']}", cookie


def handler(control, key):
    class Page(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body=b"", kind="application/json", **headers):
            self.send_response(status)
            for name, value in {"Content-Type": kind+"; charset=utf-8", "Content-Length": str(len(body)),
                                "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                "X-Content-Type-Options": "nosniff", **headers}.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            """Only this page may use the server. Other sites and other users of this computer have no key."""
            port = self.server.server_port
            cookie = re.search(rf"(?:^|; )cogpu-{port}=([\w-]+)", self.headers.get("Cookie", ""))
            return (self.headers.get("Host") == f"127.0.0.1:{port}" and cookie is not None
                    and secrets.compare_digest(cookie[1], key))

        def do_GET(self):
            url, port = urlsplit(self.path), self.server.server_port
            given = parse_qs(url.query).get("key", [""])[0]
            if url.path == "/" and secrets.compare_digest(given.encode(), key.encode()):
                return self.reply(303, Location="/", Set_Cookie=f"cogpu-{port}={key}; HttpOnly; SameSite=Strict; Path=/")
            if not self.allowed():
                return self.reply(403, words.both("请从终端里 cogpu web 显示的完整网址打开。")[words.chosen()].encode(), "text/plain")
            if url.path == "/state":
                return self.reply(200, json.dumps(control.state(), ensure_ascii=False).encode())
            if url.path != "/":
                return self.reply(404)
            nonce = secrets.token_urlsafe(16)
            page = Path(__file__).with_name("web.html").read_text(encoding="utf8").replace("NONCE", nonce).replace("SAVED", words.saved() or "")
            self.reply(200, page.encode(), "text/html", Content_Security_Policy=(
                f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; "
                "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"))

        def do_POST(self):
            if not self.allowed() or self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}":
                return self.reply(403)
            try:
                length = int(self.headers.get("Content-Length", 0))
                given = json.loads(self.rfile.read(min(length, 1000)) or "{}")
                if self.path == "/on":
                    control.on(given.get("gpu"), given.get("alone"))
                elif self.path == "/off":
                    if not given.get("waiting") or control.state()["phase"] == "waiting":  # Else a GPU came just before the click.
                        threading.Thread(target=control.off).start()
                elif self.path == "/retry":
                    control.look.set()
                elif self.path == "/release":
                    control.release_stray(given.get("endpoint"))
                elif self.path == "/language":
                    words.save(given.get("language"))
                elif self.path == "/chat":
                    url, cookie = control.chat()
                    return self.reply(200, json.dumps({"url": url}).encode(), Set_Cookie=cookie)
                else:
                    return self.reply(404)
                self.reply(200, b"{}")
            except (*FAILURES, http.client.HTTPException, AttributeError, KeyError) as exc:
                self.reply(409, json.dumps({"error": words.both(runtimes.reason(exc))}, ensure_ascii=False).encode())
    return Page


def main(opt):
    control, key = Control(opt), secrets.token_urlsafe(24)
    for number in (signal.SIGINT, signal.SIGTERM, *([] if os.name == "nt" else [signal.SIGHUP])):
        signal.signal(number, control.quit)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler(control, key)) as server:
        server.daemon_threads = True
        for work in (server.serve_forever, control.watch):
            threading.Thread(target=work, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/?key={key}"
        print(words.say(f"控制页：{url}\n请保持这个窗口打开。按 Ctrl+C 退出，开着的显卡会保留 15 分钟后自动关机。",
                        f"Control page: {url}\nKeep this window open. Press Ctrl+C to leave. A GPU that is on then turns off after 15 minutes."), flush=True)
        os.environ["COGPU_LANGUAGE"] = "zh"  # The page reads what the chat below prints. Screen translates it for this terminal.
        if os.environ.get("COGPU_BROWSER") != "no":
            webbrowser.open(url)
        try:
            control.loop()
        except KeyboardInterrupt:
            pass
    return 0
