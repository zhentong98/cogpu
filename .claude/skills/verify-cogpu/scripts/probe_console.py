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
FLAGS = {"shared": GROUP, "hidden": GROUP | 0x08000000, "hidden-venv": GROUP | 0x08000000, "detached": GROUP | 0x8}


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
    first = sp.run([sys.executable, __file__, "reader", case, "first"], stdout=sp.PIPE, stderr=sp.STDOUT)
    log(case, who="owner", event="first-done", output=first.stdout.decode("utf8", "replace"))
    second = sp.Popen([sys.executable, __file__, "reader", case, "second"], stdout=sp.PIPE, stderr=sp.STDOUT)
    for step in range(20):
        log(case, who="owner", event="write", step=step, reader=second.poll(),
            **attempt(lambda: print(f"LIVE-WRITE {step}", file=sys.stderr, flush=True)))
        time.sleep(.5)
    log(case, who="owner", event="second", still_waiting=second.poll() is None)
    second.kill()
    log(case, who="owner", event="end")


def client(case, exe):
    with (OUT / f"{case}-stdout.txt").open("wb") as logs:
        proc = sp.Popen([exe, "-B", "-X", "utf8", __file__, "owner", case], stdin=None, stdout=logs, stderr=None,
                        creationflags=FLAGS[case])
    log(case, who="client", tty=sys.stderr.isatty(), owner=proc.pid, **console_facts())
    proc.wait()


def main():
    from verify_windows import Console, wait
    OUT.mkdir(parents=True, exist_ok=True)
    sp.run([sys.executable, "-m", "venv", "--without-pip", str(OUT.parent / "probe venv")], check=True)
    for case in FLAGS:
        def seen(event, label=None):
            path = OUT / f"{case}.jsonl"
            lines = map(json.loads, path.read_text(encoding="utf8").splitlines()) if path.exists() else []
            return [i for i in lines if i.get("event") == event and label in (None, i.get("label"))]
        exe = str(OUT.parent / "probe venv/Scripts/python.exe") if case == "hidden-venv" else sys.executable
        console = Console(dict(os.environ, PYTHONUTF8="1", PROBE_OUT=str(OUT)), OUT)
        console.run(f'& "{sys.executable}" -B "{__file__}" client {case} "{exe}"')
        wait(lambda: seen("prompt", "first"), 30)
        time.sleep(1)
        console.send("typed by the user\r")
        read = wait(lambda: seen("read", "first"), 15)
        wait(lambda: seen("prompt", "second"), 15)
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
