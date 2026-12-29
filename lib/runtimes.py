"""Select a cogpu runtime without targeting unrelated Colab sessions."""
from contextlib import contextmanager
import errno
import time
import os
from pathlib import Path
import re
import subprocess as sp

BASE = Path.home()/".local/share/cogpu"
CARDS = ("A100", "L4", "G4", "H100", "T4")
TESTED = CARDS[:2]  # Only these are requested without --gpu.
NAMES = ("cogpu", *("cogpu-"+card.lower() for card in CARDS))
NOTHING = "没有 cogpu 的显卡在运行。"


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
    except (ProcessLookupError, PermissionError):  # Every cogpu process belongs to this user.
        return False


def lock(file, wait=True):
    """Lock an open file until it closes or its process ends. Return False if another holder has it."""
    if os.name != "nt":
        import fcntl
        try:
            fcntl.flock(file, fcntl.LOCK_EX if wait else fcntl.LOCK_SH | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False
    import msvcrt
    file.seek(0)
    while True:
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError as exc:
            if exc.errno != errno.EACCES:
                raise
            if not wait:
                return False
            time.sleep(.05)


@contextmanager
def exclusive(path):
    with path.open("a+b") as file:
        lock(file)
        yield


def owner_alive(hub):
    """Check the lock, because a process number can go to another program after a crash."""
    try:
        with (hub/"alive").open("r+b") as file:
            return not lock(file, wait=False)
    except FileNotFoundError:
        # The owner is still starting, or comes from 0.1.0 or earlier.
        try:
            pid = int((hub/"pid").read_text())
        except ValueError:  # Power loss can leave the file empty.
            return False
        if os.name == "nt" or not process_alive(pid):
            return process_alive(pid)
        try:
            shown = sp.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, stdin=sp.DEVNULL)
        except OSError:  # Small Linux images have no ps.
            return True
        return shown.returncode != 0 or "python" in shown.stdout.lower()


@contextmanager
def routing():
    # Serialize choosing a name and publishing its owner, never inference.
    BASE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with exclusive(BASE/"routing.lock"):
        yield


def wanted(request):
    """The GPU that a window asks for. With --wait, cogpu asks only for the first tested one."""
    gpu, wait = request.split()[:2]
    return TESTED[0] if gpu == "auto" and wait == "yes" else gpu


def pending(name):
    root = directory(name)
    try:
        hub = root/(root/"active").read_text().strip()
        if hub.parent != root or (hub/"done").exists():
            return None
        if not owner_alive(hub):
            return None
        if (hub/"hardware").exists():
            return (hub/"hardware").read_text().strip()
        if (hub/"request").exists():
            return wanted((hub/"request").read_text())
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


def reason(exc):
    """The text to show for an error. Python's own timeout text is a command line."""
    return "Colab 没有及时回应，请检查网络。" if isinstance(exc, sp.TimeoutExpired) else str(exc)


def unnamed(listed):
    """GPUs without a name on this computer: opened on Colab's website, or left by a request whose answer was lost."""
    return {found[1]: found[2] for found in re.finditer(r"^\[\?\] (\S+) \| Hardware: (\S+)", listed, re.M) if found[2] in CARDS}


def listing():
    try:
        result = sp.run(["colab","sessions"], capture_output=True, text=True, stdin=sp.DEVNULL, timeout=25)
    except sp.TimeoutExpired:
        raise RuntimeError("无法联系 Colab，25 秒内没有回应。未申请或关闭显卡。请检查网络后再试。") from None
    text = result.stdout + "\n" + result.stderr
    if result.returncode or not ("No active sessions found on server." in text or " | Hardware: " in text):
        raise RuntimeError("无法核对会话，未申请或关闭显卡。请检查网络，运行 cogpu login 核对登录。")
    return text


def inventory(requests=True, text=None):
    """Name the GPUs that Colab reports and, unless told otherwise, those that a window is still asking for."""
    cards = {}
    for line in (text or listing()).splitlines():
        match = re.match(r"^\[([^]]+)\] \S+ \| Hardware: (\S+)",line)
        if match and match[1] in NAMES:
            cards[match[1]] = match[2]
        elif any(line.startswith("["+name+"] ") for name in NAMES):
            raise RuntimeError("无法识别现有显卡，请先检查 colab sessions。")
    for name in NAMES:
        if requests and name not in cards:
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
        if action == "stop" and not matches and cards.get("cogpu") == "auto":
            return ["cogpu"]  # It may get this GPU next.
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
        if ordered and cards[ordered[0]] not in ("G4", "A100", "auto"):
            other = cards[ordered[0]]
            raise RuntimeError(f"当前已有 {other}，没有申请 A100。要另开一张 A100（分别计费）请运行 cogpu --gpu A100 --wait，"
                               f"要关掉 {other} 请运行 cogpu --stop --gpu {other}。")
    return ordered[:1] or (["cogpu"] if action=="run" else [])
