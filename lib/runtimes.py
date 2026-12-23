"""Select a cogpu runtime without targeting unrelated Colab sessions."""
from contextlib import contextmanager
import errno
import time
import os
from pathlib import Path
import re
import subprocess as sp

BASE = Path.home()/".local/share/cogpu"
CARDS = ("A100", "L4", "G4", "H100")
TESTED = CARDS[:2]  # Only these are requested without --gpu.
NAMES = ("cogpu", *("cogpu-"+card.lower() for card in CARDS))


def directory(name):
    if name not in NAMES:
        raise RuntimeError("无法识别运行时名称")
    return BASE if name == "cogpu" else BASE/name


def process_alive(pid):
    if pid <= 0:
        return False
    if os.name == "nt":
        # os.kill(pid, 0) would terminate the process on Windows.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x100000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            return kernel.WaitForSingleObject(wintypes.HANDLE(handle), 0) == 258
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


@contextmanager
def exclusive(path):
    with path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno != errno.EACCES:
                        raise
                    time.sleep(.05)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield  # closing the handle releases either lock


@contextmanager
def routing():
    # Serialize choosing a name and publishing its owner, never inference.
    BASE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with exclusive(BASE/"routing.lock"):
        yield


def pending(name):
    root = directory(name)
    try:
        hub = root/(root/"active").read_text().strip()
        if hub.parent != root or (hub/"done").exists():
            return None
        if not process_alive(int((hub/"pid").read_text())):
            return None
        if (hub/"hardware").exists():
            return (hub/"hardware").read_text().strip()
        if (hub/"request").exists():
            return (hub/"request").read_text().split()[0]
        return "auto"
    except (OSError, ValueError, IndexError):
        return None


def tunnel(name, endpoint):
    """Return the owner's SSH folder, or None if it belongs to another machine."""
    root = directory(name)
    try:
        identity, path = (root/"monitor").read_text().strip().split(maxsplit=1)
    except (OSError, ValueError):
        return None
    folder = Path(path)
    hub = folder.parent.name
    if identity == endpoint and hub.startswith("hub-") and folder.resolve() == root.resolve()/hub/"tunnel":
        return folder
    return None


def inventory():
    result = sp.run(["colab","sessions"], capture_output=True, text=True,
                    stdin=sp.DEVNULL, timeout=25)
    text = result.stdout + "\n" + result.stderr
    if result.returncode or not ("No active sessions found on server." in text or " | Hardware: " in text):
        raise RuntimeError("无法核对会话，未申请或关闭显卡。请检查 colab sessions 和登录状态。")
    cards = {}
    for line in text.splitlines():
        match = re.match(r"^\[([^]]+)\] \S+ \| Hardware: (\S+)",line)
        if match and match[1] in NAMES:
            cards[match[1]] = match[2]
        elif any(line.startswith("["+name+"] ") for name in NAMES):
            raise RuntimeError("无法识别现有显卡，请先检查 colab sessions。")
    for name in NAMES:
        if name not in cards:
            card = pending(name)
            if card:
                cards[name] = card
    return cards


def select(cards, gpu, action="run", wait="no", all_cards=False):
    ordered = [name for name in NAMES if name in cards]
    if all_cards:
        return ordered
    if gpu != "auto":
        matches = [name for name in ordered if cards[name] == gpu]
        if len(matches)>1 and action == "stop":
            raise RuntimeError("同型号有多台机器，请用 colab sessions 核对名称后单独关闭。")
        if matches or action != "run":
            return matches if action=="status" else matches[:1]
        name = "cogpu-"+gpu.lower()
        if name in cards or cards.get("cogpu") == "auto":
            raise RuntimeError("原窗口还在选卡，等它确定型号后再试。未重复申请。")
        return [name]
    if action=="status":
        return ordered
    if action=="stop" and len(ordered)>1:
        raise RuntimeError("有多台机器，请用 cogpu --stop --gpu 型号，或 cogpu --stop --all。未关机。")
    if action=="run" and wait=="yes":
        ordered.sort(key=lambda name: cards[name] not in ("G4","A100"))
    return ordered[:1] or (["cogpu"] if action=="run" else [])
