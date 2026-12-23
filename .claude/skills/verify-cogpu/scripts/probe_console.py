"""Throwaway probe. Can an owner in its own console still use the user's window?"""
import ctypes
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("PROBE_OUT", "."))
GROUP = 0x200
HIDDEN = GROUP | 0x08000000
FLAGS = {"hidden": HIDDEN, "opened": HIDDEN, "opened-venv": HIDDEN, "opened-window": HIDDEN}


def log(case, **fields):
    with (OUT / f"{case}.jsonl").open("a", encoding="utf8") as stream:
        stream.write(json.dumps(dict(at=round(time.time(), 2), **fields), ensure_ascii=False) + "\n")


def attempt(action):
    began = time.monotonic()
    try:
        result = action()
        return dict(ok=True, result=repr(result), seconds=round(time.monotonic() - began, 2))
    except BaseException as exc:
        return dict(ok=False, error=repr(exc), errno=getattr(exc, "errno", None),
                    winerror=getattr(exc, "winerror", None), seconds=round(time.monotonic() - began, 2))


def console_facts():
    kernel, user = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    kernel.GetConsoleWindow.restype = ctypes.c_void_p
    window = kernel.GetConsoleWindow()
    pids = (ctypes.c_ulong * 16)()
    count = kernel.GetConsoleProcessList(pids, 16)
    return dict(window=window, visible=bool(window and user.IsWindowVisible(ctypes.c_void_p(window))),
                console_pids=list(pids[:count]), pid=os.getpid())


def own_screen():
    """What the console that this process is attached to shows."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None))
    text, count = ctypes.create_unicode_buffer(4000), ctypes.c_ulong()
    ok = kernel.ReadConsoleOutputCharacterW(handle, text, 4000, 0, ctypes.byref(count))
    return " ".join(text.value.split())[:300] if ok else f"error {ctypes.get_last_error()}"


def reader(case, label):
    log(case, who="reader", label=label, stdin=type(sys.stdin.buffer.raw).__name__, tty=sys.stdin.isatty(), **console_facts())
    log(case, who="reader", label=label, event="prompt")
    log(case, who="reader", label=label, event="read", **attempt(lambda: input("Press Enter after you have granted access...")))


def owner(case):
    sys.path.insert(0, str(HERE.parents[3] / "lib"))
    from progress import Progress
    log(case, who="owner", stderr=type(sys.stderr.buffer.raw).__name__, tty=sys.stderr.isatty(), **console_facts())
    with Progress() as ui:
        log(case, who="owner", event="progress", live=ui.live)
        ui.show("LIVE-PROGRESS 正在下载", "10% 1.0/10.0 GB")
        time.sleep(2)
        ui.note("LIVE-NOTE 已连接")
        ui.end()
    log(case, who="owner", event="own-screen", text=own_screen())
    first = sp.Popen([sys.executable, __file__, "reader", case, "first"], stdout=sp.PIPE, stderr=sp.STDOUT)
    try:
        output = first.communicate(timeout=12)[0].decode("utf8", "replace")
    except sp.TimeoutExpired:
        first.kill()
        output = "gave up: Enter never arrived"
    log(case, who="owner", event="first-done", output=output)
    second = sp.Popen([sys.executable, __file__, "reader", case, "second"], stdout=sp.PIPE, stderr=sp.STDOUT)
    for step in range(20):
        log(case, who="owner", event="write", step=step, reader=second.poll(),
            **attempt(lambda: print(f"LIVE-WRITE {step}", file=sys.stderr, flush=True)))
        time.sleep(.5)
    log(case, who="owner", event="second", still_waiting=second.poll() is None)
    second.kill()
    log(case, who="owner", event="end")


def client(case, exe):
    streams = dict(stdin=None, stderr=None)
    if case.startswith("opened"):
        streams = dict(stdin=open("CONIN$"), stderr=open("CONOUT$", "w"))
    with (OUT / f"{case}-stdout.txt").open("wb") as logs:
        proc = sp.Popen([exe, "-B", "-X", "utf8", __file__, "owner", case], stdout=logs,
                        creationflags=FLAGS[case], **streams)
    log(case, who="client", event="client", tty=sys.stderr.isatty(), owner=proc.pid, **console_facts())
    proc.wait()


class Window:
    """A classic console window, closed the way its X button closes it."""
    text = ""

    def __init__(self, env):
        self.env = env

    def run(self, case, exe):
        self.proc = sp.Popen([sys.executable, "-B", __file__, "client", case, exe], env=self.env,
                             creationflags=0x10)

    def send(self, text):
        pass

    def close(self):
        lines = map(json.loads, (OUT / "opened-window.jsonl").read_text(encoding="utf8").splitlines())
        window = next(i["window"] for i in lines if i.get("event") == "client")
        ok = ctypes.WinDLL("user32").PostMessageW(ctypes.c_void_p(window), 0x10, 0, 0)
        log("opened-window", who="harness", event="posted WM_CLOSE", ok=ok)
        log("opened-window", who="harness", event="client-exit", **attempt(lambda: self.proc.wait(15)))


def main():
    from verify_windows import Console, wait
    OUT.mkdir(parents=True, exist_ok=True)
    sp.run([sys.executable, "-m", "venv", "--without-pip", str(OUT.parent / "probe venv")], check=True)
    for case in FLAGS:
        def seen(event, label=None):
            path = OUT / f"{case}.jsonl"
            lines = map(json.loads, path.read_text(encoding="utf8").splitlines()) if path.exists() else []
            return [i for i in lines if i.get("event") == event and label in (None, i.get("label"))]
        exe = str(OUT.parent / "probe venv/Scripts/python.exe") if case == "opened-venv" else sys.executable
        env = dict(os.environ, PYTHONUTF8="1", PROBE_OUT=str(OUT))
        if case == "opened-window":
            console = Window(env)
            console.run(case, exe)
        else:
            console = Console(env, OUT)
            console.run(f'& "{sys.executable}" -B "{__file__}" client {case} "{exe}"')
        wait(lambda: seen("prompt", "first"), 30)
        time.sleep(1)
        console.send("typed by the user\r")
        read = wait(lambda: seen("read", "first"), 15)
        wait(lambda: seen("prompt", "second"), 20)
        time.sleep(1.5)
        console.close()
        log(case, who="harness", event="closed")
        ended = wait(lambda: seen("end"), 25)
        (OUT / f"{case}-console.txt").write_text(console.text, encoding="utf8")
        print(f"== {case}: progress on screen {'LIVE-PROGRESS' in console.text and 'LIVE-NOTE' in console.text}, "
              f"line read {read}, owner survived close {ended}")
        print((OUT / f"{case}.jsonl").read_text(encoding="utf8"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    if sys.argv[1:]:
        dict(client=client, owner=owner, reader=reader)[sys.argv[1]](*sys.argv[2:])
    else:
        main()
