#!/usr/bin/env python3
"""Install cogpu on Windows and drive cogpu.cmd in a real console, without Google or a GPU.

  verify_windows.py run      Offline chat, waiting and shutdown with stand-in tools
  verify_windows.py setup    Real `cogpu setup` and `cogpu doctor`. Installs software, CI only
Option: --evidence DIR
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
from ctypes import wintypes
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time
import traceback

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
POWERSHELL = SYSTEM / "WindowsPowerShell/v1.0/powershell.exe"
BUSY = "HTTP 503 Service Unavailable"
LOADING = "CC_PROGRESS=Downloading|10% 1.0/10.0 GB"
kernel = ctypes.WinDLL("kernel32", use_last_error=True)


class StartupInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("reserved", wintypes.LPWSTR), ("desktop", wintypes.LPWSTR),
                ("title", wintypes.LPWSTR), ("x", wintypes.DWORD), ("y", wintypes.DWORD),
                ("width", wintypes.DWORD), ("height", wintypes.DWORD), ("columns", wintypes.DWORD),
                ("rows", wintypes.DWORD), ("fill", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("show", wintypes.WORD), ("reserved2", wintypes.WORD), ("reserved3", ctypes.c_void_p),
                ("stdin", wintypes.HANDLE), ("stdout", wintypes.HANDLE), ("stderr", wintypes.HANDLE),
                ("attributes", ctypes.c_void_p)]


class ProcessInfo(ctypes.Structure):
    _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE),
                ("pid", wintypes.DWORD), ("tid", wintypes.DWORD)]


kernel.CreatePseudoConsole.argtypes = [wintypes._COORD, wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD,
                                       ctypes.POINTER(ctypes.c_void_p)]
kernel.CreatePseudoConsole.restype = ctypes.c_long
kernel.ClosePseudoConsole.argtypes = [ctypes.c_void_p]
kernel.ClosePseudoConsole.restype = None
kernel.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                                     ctypes.POINTER(ctypes.c_size_t)]
kernel.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                             ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
kernel.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                  wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                  ctypes.c_void_p, ctypes.POINTER(ProcessInfo)]
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
kernel.OpenProcess.restype = wintypes.HANDLE
kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]


def need(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def alive(pid):
    handle = kernel.OpenProcess(0x100000, False, pid)
    if not handle:
        return False
    try:
        return kernel.WaitForSingleObject(handle, 0) == 258
    finally:
        kernel.CloseHandle(handle)


def wait(ready, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if ready():
            return True
        time.sleep(.2)
    return bool(ready())


class Console:
    """PowerShell in its own console. close() does what closing the window does."""

    def __init__(self, env, cwd):
        self.text = ""
        near_in, self.input = self.pipe()
        self.output, near_out = self.pipe()
        self.console = ctypes.c_void_p()
        result = kernel.CreatePseudoConsole(wintypes._COORD(160, 50), near_in, near_out, 0, ctypes.byref(self.console))
        if result:
            raise OSError(f"CreatePseudoConsole failed: {result & 0xffffffff:#x}")
        size = ctypes.c_size_t()
        kernel.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        attributes = ctypes.create_string_buffer(size.value)
        need(kernel.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)))
        need(kernel.UpdateProcThreadAttribute(attributes, 0, 0x20016, self.console, ctypes.sizeof(ctypes.c_void_p), None, None))
        start = StartupInfo(cb=ctypes.sizeof(StartupInfo), flags=0x100,
                            attributes=ctypes.cast(attributes, ctypes.c_void_p))
        info = ProcessInfo()
        block = ctypes.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda i: i[0].upper())) + "\0")
        command = ctypes.create_unicode_buffer(sp.list2cmdline(
            [str(POWERSHELL), "-NoLogo", "-NoProfile", "-NoExit", "-Command", "function prompt { \"READY $LASTEXITCODE> \" }"]))
        need(kernel.CreateProcessW(None, command, None, None, False, 0x80400, block, str(cwd),
                                   ctypes.byref(start), ctypes.byref(info)))
        self.pid = info.pid
        for handle in (info.process, info.thread, near_in, near_out):
            kernel.CloseHandle(handle)
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()
        if not wait(lambda: "READY" in self.text):
            raise RuntimeError("PowerShell did not start: " + self.text[-300:])

    @staticmethod
    def pipe():
        read, write = wintypes.HANDLE(), wintypes.HANDLE()
        need(kernel.CreatePipe(ctypes.byref(read), ctypes.byref(write), None, 0))
        return read, write

    def read(self):
        data = ctypes.create_string_buffer(65536)
        count = wintypes.DWORD()
        while kernel.ReadFile(self.output, data, 65536, ctypes.byref(count), None) and count.value:
            self.text += re.sub(r"\x1b(\[[0-9;?]*[ -/]*[@-~]|\][^\x07]*(\x07|\x1b\\))", "",
                                data.raw[:count.value].decode("utf8", "replace"))

    def send(self, text):
        data, count = text.encode(), wintypes.DWORD()
        need(kernel.WriteFile(self.input, data, len(data), ctypes.byref(count), None))

    def run(self, command):
        self.mark = len(self.text)
        self.send(command + "\r")

    def prompt(self):
        found = re.search(r"READY (-?\d*)>", self.text[self.mark:])
        return found and (found[1] or "0")

    def close(self):
        if self.console:
            kernel.ClosePseudoConsole(self.console)
            self.console = None
            self.reader.join(20)


class User:
    """One disposable Windows user with stand-in tools and a separate fake Colab account."""

    def __init__(self, name, work, evidence):
        self.name, self.evidence, self.count, self.consoles = name, evidence, 0, []
        self.home, self.fake = work / name / "new user", work / name / "fake"
        self.home.mkdir(parents=True)
        self.fake.mkdir()
        self.env = dict(os.environ, COGPU_LANGUAGE="zh", USERPROFILE=str(self.home), HOME=str(self.home), COGPU_FAKE=str(self.fake),
                        LOCALAPPDATA=str(self.home / "AppData/Local"), APPDATA=str(self.home / "AppData/Roaming"),
                        COGPU_PYTHON=str(work / "venv/Scripts/python.exe"), PYTHONUTF8="1",
                        PATH=os.pathsep.join(map(str, (work / "prefix", work / "tools", Path(shutil.which("node")).parent,
                                                       SYSTEM, SYSTEM / "OpenSSH", POWERSHELL.parent))))
        found = shutil.which("colab.exe", path=self.env["PATH"])
        if not found or Path(found).parent != work / "tools":
            raise SystemExit(f"Refusing to run: unexpected Colab CLI {found}")

    def save(self, label, text):
        self.count += 1
        (self.evidence / f"{self.name}-{self.count:02d}-{label}.txt").write_text(text, encoding="utf8")

    def cogpu(self, *args, **env):
        try:
            done = sp.run(["cmd.exe", "/d", "/c", "cogpu.cmd", *args], env={**self.env, **env}, cwd=self.home,
                          stdin=sp.DEVNULL, capture_output=True, encoding="utf8", errors="replace", timeout=150)
            code, out, err = done.returncode, done.stdout, done.stderr
        except sp.TimeoutExpired as exc:
            code, out, err = "timeout", str(exc.stdout), str(exc.stderr)
        self.save("-".join(args[:2]).strip("-") or "cogpu",
                  f"> cogpu.cmd {' '.join(args)}\nexit: {code}\n--- stdout\n{out}\n--- stderr\n{err}")
        return code, out, out + err

    def console(self, command, **env):
        console = Console({**self.env, **env}, self.home)
        self.consoles.append((command, console))
        console.run(command)
        return console

    def events(self, op):
        path = self.fake / "events.jsonl"
        lines = path.read_text().splitlines() if path.exists() else []
        return [item for item in map(json.loads, lines) if item["op"] == op]

    def cards(self):
        return sorted(card.name[5:] for card in self.fake.glob("card-*"))

    def fault(self, name, *plan):
        (self.fake / ("fault-" + name)).write_text("\n".join(plan))

    def owners(self):
        found = []
        for path in (self.home / ".local/share/cogpu").rglob("hub-*/pid"):
            try:
                found.append(int(path.read_text()))
            except (OSError, ValueError):
                pass
        return found

    def finish(self):
        owners = self.owners()
        for command, console in self.consoles:
            console.close()
            self.save("console", f"PS> {command}\n{console.text}")
        for pid in filter(alive, owners):
            sp.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
        if (self.fake / "events.jsonl").exists():
            shutil.copy2(self.fake / "events.jsonl", self.evidence / f"{self.name}-events.jsonl")


# Scenarios. Each yields (check id, passed, what a user would notice).

def chat(new):
    user = new("chat")
    code, out, _ = user.cogpu("--gpu", "L4", "--", "-p", "two words and more")
    yield "chat-reply", code == 0 and '"pong"' in out and "two words and more" in out, "Claude opens and a message travels through the forwarded port"
    yield "chat-park", len(user.events("park")) == 1 and user.cards() == ["cogpu-l4"], "exit starts the 15 minute timer"
    code, _, _ = user.cogpu("--gpu", "L4", "--", "-p", "again")
    yield "chat-reuse", code == 0 and len(user.events("new")) == 1 and len(user.events("resume")) == 1, "reconnecting reuses the GPU"
    code, _, _ = user.cogpu("--stop")
    yield "stop", code == 0 and not user.cards(), "--stop releases the GPU"


def stop_blip(new):
    user = new("stop-blip")
    (user.fake / "card-cogpu-l4").write_text("L4")
    user.fault("status", "ok", "Connection reset by peer")
    user.cogpu("--stop")
    yield "stop-network-blip", not user.cards(), f"--stop retries after one failed status check (still billing: {user.cards()})"


def lost_reply(new):
    user = new("lost-reply")
    user.fault("new", "lost reply")
    user.cogpu("--gpu", "L4", "--", "-p", "hi")
    yield "allocate-lost-reply", not user.cards() or bool(user.events("park")), f"a GPU assigned just before a network error is released (still billing: {user.cards()})"


def lost_status(new):
    user = new("lost-status")
    user.fault("status", "ok", "Connection reset by peer")
    user.cogpu("--gpu", "L4", "--", "-p", "hi")
    yield "allocate-lost-status", not user.cards() or bool(user.events("park")), f"one failed check right after allocation does not abandon the GPU (still billing: {user.cards()})"


def wait_blip(new):
    user = new("wait-blip")
    user.fault("new", BUSY)
    user.fault("status", "ok", "Connection reset by peer")
    code, _, _ = user.cogpu("--gpu", "A100", "--wait", "--", "-p", "hi")
    yield "wait-network-blip", code == 0, "one failed status check does not end the wait"


def client_gone(new):
    user = new("client-gone")
    user.fault("new", BUSY)
    client = sp.Popen(["cmd.exe", "/d", "/c", "cogpu.cmd", "--gpu", "A100", "--wait"], env=user.env, cwd=user.home,
                      stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, creationflags=sp.CREATE_NO_WINDOW)
    wait(lambda: user.events("new") and user.owners())
    owners = user.owners()
    time.sleep(3)
    names = [path.name for path in (user.home / ".local/share/cogpu").rglob("client-*")]
    sp.run(["taskkill", "/F", "/PID", names[0].split("-")[1]], capture_output=True)
    client.wait(20)
    wait(lambda: len(user.events("new")) > 1 or not any(map(alive, owners)), 75)
    time.sleep(3)
    yield "wait-client-gone", len(user.events("new")) == 1, f"no request after the client is killed ({len(user.events('new'))} requests, GPUs {user.cards()})"


def live(new):
    user = new("live")
    user.fault("poll", *[LOADING] * 3)
    console = user.console("cogpu.cmd --gpu L4", COGPU_FAKE_WINDOW="one")
    opened = wait(lambda: (user.fake / "open-one").exists())
    times = sorted(set(re.findall(r"总用时 (\d\d:\d\d)", console.text)))
    yield "live-progress", opened and "1.0 / 10.0 GB" in console.text and len(times) > 2, f"the window shows the download and redraws it every second {times}"
    (user.fake / "close-one").touch()
    wait(console.prompt, 40)
    yield "live-exit", "正在断开连接并设置自动关机" in console.text and "显卡保留 15 分钟" in console.text, "the window says that the timer is set"


def drive_enter(new):
    user = new("drive-enter")
    user.fault("poll", "CC_MOUNT")
    console = user.console("cogpu.cmd --gpu L4 --drive", COGPU_FAKE_WINDOW="one")
    asked = wait(lambda: "按一次回车" in console.text and user.events("drivemount"))
    time.sleep(2)
    early = user.events("enter")
    console.send("\r")
    opened = wait(lambda: (user.fake / "open-one").exists())
    typed = [event["line"] for event in user.events("enter")]
    yield "drive-enter", bool(asked and not early and typed == ["\n"] and opened), f"Enter in the window answers the Drive prompt (asked {bool(asked)}, received {typed}, chat opened {opened})"


def cancel_output(new):
    # Start the client without Node.js, which ends it on Ctrl+C before it can print.
    user = new("cancel-output")
    user.fault("poll", *[LOADING] * 99)
    launcher = Path(user.env["PATH"].split(os.pathsep)[0]) / "node_modules/@chentong98/cogpu/lib/cli.py"
    console = user.console(f'& "{user.env["COGPU_PYTHON"]}" -B -X utf8 "{launcher}" --gpu L4')
    wait(lambda: "1.0 / 10.0 GB" in console.text)
    console.mark = len(console.text)
    console.send("\x03")
    code = wait(console.prompt, 40) and console.prompt()
    text = console.text[console.mark:]
    yield "cancel-output", code == "130" and "正在释放显卡" in text and "已取消" in text and not user.cards(), f"after Ctrl+C the window shows the release before the prompt returns (exit {code}, still billing {user.cards()})"


def close_shared(new):
    user = new("close-window-shared")
    first = user.console("cogpu.cmd --gpu L4", COGPU_FAKE_WINDOW="one")
    wait(lambda: (user.fake / "open-one").exists())
    second = user.console("cogpu.cmd --gpu L4", COGPU_FAKE_WINDOW="two")
    both = wait(lambda: (user.fake / "open-two").exists())
    owners = user.owners()
    first.close()
    time.sleep(5)
    kept = bool(owners) and all(map(alive, owners)) and not user.events("park") and not user.events("stop")
    second.close()
    parked = wait(lambda: user.events("park"), 40)
    yield "close-window-shared", bool(both and kept and parked and len(user.events("new")) == 1), f"closing the first of two windows keeps the GPU for the second (both open {both}, kept {kept}, timer after the last {bool(parked)})"


def console_case(name, plan, command, reached, action, prompt=True):
    def scenario(new):
        user = new(name)
        for key, lines in plan.items():
            user.fault(key, *lines)
        console = user.console(command, COGPU_FAKE_WINDOW="one")
        ready = wait(lambda: reached(user))
        time.sleep(2)
        owners, before = user.owners(), user.cards()
        if action == "close":
            console.close()
            left = None
        else:
            console.mark = len(console.text)
            console.send("\x03")
            wait(console.prompt, 40)
            left = user.cards()
        settled = wait(lambda: not any(map(alive, owners)), 40)
        parked, cards = bool(user.events("park")), user.cards()
        safe = bool(ready and owners and settled) and (parked or not cards)
        state = f"reached {ready}, before {before}, owner ended {settled}, timer {parked}, still billing {cards}"
        yield name, safe, state
        if prompt and left is not None and before:
            yield name + "-prompt", not left, f"the prompt returns after the release (billing at the prompt: {left})"
    return scenario


WAITING = dict(plan={"new": [BUSY]}, command="cogpu.cmd --gpu A100 --wait", reached=lambda u: u.events("new"))
DOWNLOAD = dict(plan={"poll": [LOADING] * 99}, command="cogpu.cmd --gpu L4", reached=lambda u: u.events("launch"))
DRIVE = dict(plan={"poll": ["CC_MOUNT"]}, command="cogpu.cmd --gpu L4 --drive", reached=lambda u: u.events("drivemount"))
CHATTING = dict(plan={}, command="cogpu.cmd --gpu L4", reached=lambda u: (u.fake / "open-one").exists())
SCENARIOS = [chat, stop_blip, lost_reply, lost_status, wait_blip, client_gone, live, drive_enter, cancel_output, close_shared,
             console_case("cancel-wait", action="cancel", **WAITING),
             console_case("cancel-download", action="cancel", **DOWNLOAD),
             console_case("cancel-drive", action="cancel", prompt=False, **DRIVE),
             console_case("close-window-wait", action="close", **WAITING),
             console_case("close-window-download", action="close", **DOWNLOAD),
             console_case("close-window-drive", action="close", **DRIVE),
             console_case("close-window-chat", action="close", **CHATTING)]


def install(work):
    npm = shutil.which("npm.cmd")
    archive = sp.check_output([npm, "pack", "--silent", "--ignore-scripts", "--pack-destination", str(work)],
                              cwd=REPO, text=True).strip()
    sp.run([npm, "install", "-g", "--offline", "--no-audit", "--no-fund", "--prefix", str(work / "prefix"),
            str(work / archive)], check=True, cwd=work, capture_output=True)


def tools(work):
    from pip._vendor.distlib.scripts import ScriptMaker
    (work / "source").mkdir()
    (work / "tools").mkdir()
    # `cogpu setup` installs a virtual environment. Its python.exe runs the real one as a child process.
    sp.run([sys.executable, "-m", "venv", "--without-pip", str(work / "venv")], check=True)
    maker = ScriptMaker(str(work / "source"), str(work / "tools"))
    maker.executable = sys.executable
    for name in ("colab", "ssh", "claude"):
        body = (HERE / "fakes" / name).read_text(encoding="utf8").split("\n", 1)[1]
        (work / "source" / name).write_text("#!python\n" + body, encoding="utf8")
        maker.make(name)


def run(evidence):
    with tempfile.TemporaryDirectory(prefix="cogpu verify ", ignore_cleanup_errors=True) as folder:
        work = Path(folder).resolve()
        install(work)
        tools(work)

        def one(scenario):
            users, checks = [], []

            def new(name):
                users.append(User(name, work, evidence))
                return users[-1]
            try:
                checks += scenario(new)
            except Exception:
                checks.append(("harness", False, traceback.format_exc()))
            for user in users:
                user.finish()
            return checks

        with ThreadPoolExecutor(4) as pool:
            return [check for checks in pool.map(one, SCENARIOS) for check in checks]


def setup(evidence):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("setup installs software. It runs only on a disposable GitHub Actions machine.")
    work = Path(tempfile.mkdtemp(prefix="cogpu setup "))
    install(work)
    consoles, checks = [], []

    def session(command, answers, seconds):
        # A new window reads PATH from the registry, as it does after an install.
        import winreg
        paths = [str(work / "prefix"), str(Path(sys.executable).parent), str(Path(shutil.which("node")).parent)]
        for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            with winreg.OpenKey(root, key) as handle:
                try:
                    paths.append(os.path.expandvars(winreg.QueryValueEx(handle, "Path")[0]))
                except FileNotFoundError:
                    pass
        console = Console(dict(os.environ, COGPU_LANGUAGE="en", PATH=os.pathsep.join(paths)), work)
        console.run(command)
        for question in answers:
            if wait(lambda: question in console.text or console.prompt(), seconds) and question in console.text:
                console.send("\x03" if question == "authorization code" else "y\r")  # Never sign in from a check.
        wait(console.prompt, seconds)
        code = console.prompt()
        console.close()
        consoles.append(console)
        (evidence / f"setup-{len(consoles):02d}.txt").write_text(f"PS> {command}\n{console.text}", encoding="utf8")
        return code, console.text

    code, text = session("cogpu.cmd doctor", (), 60)
    checks.append(("doctor-before", code == "1" and "No GPU requested" in text, f"exit {code}, lists what is missing"))
    code, text = session("cogpu.cmd setup", ("Install Google's Colab CLI", "Install OpenCode", "authorization code"), 200)
    checks.append(("setup", "authorization code" in text, "installs both tools after a y, then reaches Google's sign-in"))
    code, text = session("cogpu.cmd doctor", (), 90)
    checks.append(("doctor-after", code == "0" and "Local checks passed" in text, f"exit {code} in a new PowerShell window"))
    code, text = session("cogpu.cmd setup", ("authorization code",), 90)
    checks.append(("setup-again", "authorization code" in text and "[y/N]" not in text, "installs nothing twice"))
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("run", "setup"))
    parser.add_argument("--evidence", type=Path, default=REPO / ".scratch/verify" / time.strftime("%Y%m%d-%H%M%S-windows"))
    opt = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf8")
    evidence = opt.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    began = time.monotonic()
    checks = run(evidence) if opt.command == "run" else setup(evidence)
    for name, passed, detail in checks:
        print(("PASS  " if passed else "FAIL  ") + f"{name:28} {detail}")
    failed = sum(not passed for _, passed, _ in checks)
    (evidence / "report.json").write_text(json.dumps(
        [dict(check=c, passed=bool(p), detail=d) for c, p, d in checks], indent=2, ensure_ascii=False), encoding="utf8")
    print(f"{len(checks) - failed} passed, {failed} failed in {time.monotonic() - began:.0f}s. Evidence: {evidence}")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
