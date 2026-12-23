"""One local GPU owner per runtime; each Claude process holds one lease."""
import contextlib
import http.client
import json
import os
from pathlib import Path
import signal
import re
import subprocess as sp
import sys
import tempfile
import threading
import time

if __package__:
    from . import runtimes
    from .drive import mount
    from .progress import live_console
else:
    import runtimes
    from drive import mount
    from progress import live_console

SESSION = os.environ.get("COGPU_RUNTIME","cogpu")
HOME = runtimes.directory(SESSION)
ACTIVE = HOME/"active"
SELF = Path(__file__).resolve()
LAUNCHER = SELF.parents[1]/"bin/cogpu"
CONTACT = 60  # The remote watchdog releases a GPU after 30 minutes without contact.


@contextlib.contextmanager
def gate():
    HOME.mkdir(parents=True, mode=0o700, exist_ok=True)
    with runtimes.exclusive(HOME/"lock"):
        yield


def alive(pid):
    try:
        return runtimes.process_alive(int(pid))
    except (ProcessLookupError, ValueError):
        return False


def clients(folder):
    result = []
    for entry in folder.glob("client-*"):
        if alive(entry.name.split("-")[1]):
            result.append(entry)
        else:
            entry.unlink(missing_ok=True)
    return result


def active():
    if ACTIVE.exists():
        folder = HOME/ACTIVE.read_text().strip()
        if (folder.parent == HOME and folder.is_dir() and not (folder/"done").exists()
                and alive((folder/"pid").read_text())):
            return folder
        ACTIVE.unlink(missing_ok=True)
    return None


def hold(folder, tmp, gpu, model=None):
    with gate():
        if active() != folder:
            return 1
        # A service started before the upgrade still has a two-field reader.
        ready = f"{tmp} {gpu}" if model is None else f"{tmp} {gpu} {model}"
        (folder/"ready.new").write_text(ready)
        (folder/"ready.new").replace(folder/"ready")
    contact = time.monotonic()
    while True:
        with gate():
            if (folder/"stopping").exists():
                return 1
            if not clients(folder):
                (folder/"closing").touch()
                break
        if time.monotonic() >= contact:
            with contextlib.suppress(OSError, ValueError):
                model_info(int((Path(tmp)/"port").read_text()), (Path(tmp)/"header").read_text())
            contact = time.monotonic()+CONTACT
        time.sleep(.4)
    return 0


def old_bridge():
    # Before upgrade, a single window owned the SSH connection directly.
    # Recognize only this user's existing loopback connection. Never launch
    # a competing bridge or stop the old owner's service.
    if os.name == "nt":
        return None
    import pwd
    if HOME != Path(pwd.getpwuid(os.getuid()).pw_dir)/".local/share/cogpu":
        return None
    result = sp.run(["ps", "-U", str(os.getuid()), "-o", "args="],
                    text=True, capture_output=True, timeout=5)
    prefix = str(SELF.parent/"ssh_bridge.py")
    for line in result.stdout.splitlines():
        if prefix not in line:
            continue
        rest = line.split(prefix,1)[1].strip().split()
        if len(rest)!=5 or rest[1]!="cogpu":
            continue
        folder = Path(rest[0])
        if not re.fullmatch(r"/tmp/cogpu\.[A-Za-z0-9]+",str(folder)):
            continue
        if folder.is_dir() and not folder.is_symlink() and folder.stat().st_uid == os.getuid():
            if (folder/"header").is_file() and (folder/"port").is_file() and alive(rest[-1]):
                return folder
    return None


def check_gpu(gpu, wait, actual):
    target = gpu if gpu != "auto" else "G4 或 A100"
    if (gpu != "auto" and gpu != actual) or (
            gpu == "auto" and wait == "yes" and actual not in ("G4", "A100")):
        raise RuntimeError(f"当前已有 {actual}，没有申请 {target}。原窗口不受影响。"
                           "请等原会话释放后再试。")


def ready_info(folder):
    if os.name == "nt":
        fields = (folder/"ready").read_text().rsplit(" ", 2)
        if len(fields) != 3:
            raise RuntimeError("Invalid Windows connection metadata")
        tmp, gpu, model = fields
        return tmp, gpu, [model]
    tmp, gpu, *models = (folder/"ready").read_text().split()
    if models:
        return tmp, gpu, models
    # An older owner still reads two fields. Probe without modifying its file.
    root = Path(tmp)
    if not re.fullmatch(r"/tmp/cogpu\.[A-Za-z0-9]+",tmp) or root.is_symlink() or root.stat().st_uid != os.getuid():
        raise RuntimeError("旧连接目录无效，已保留原窗口。")
    port = int((root/"port").read_text())
    header = (root/"header").read_text().strip()
    if not 1 <= port <= 65535 or not re.fullmatch(r"X-CC-Session: [0-9a-f]{64}",header):
        raise RuntimeError("无法验证旧连接。")
    info = model_info(port, header)
    if info.get("id") in ("qwen4:35b-a3b","qwen4-atomic"):
        return tmp, gpu, [info["id"]]
    raise RuntimeError("旧连接没有返回唯一的已知模型，已保留原窗口。")


def model_info(port, header):
    conn = http.client.HTTPConnection("127.0.0.1",port,timeout=5)
    try:
        conn.request("GET","/v1/models",headers={"X-CC-Session":header.split()[-1]})
        response = conn.getresponse()
        if response.status == 200:
            items = json.loads(response.read(65536))["data"]
            if isinstance(items,list) and len(items)==1 and isinstance(items[0],dict):
                return items[0]
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError):
        pass
    finally:
        conn.close()
    return {}


def context_limit(model, port, header):
    # n_ctx is per slot. n_ctx_train is the architecture limit, not runtime capacity.
    if model == "qwen4-atomic":
        info = model_info(port, header)
        meta = info.get("meta")
        if info.get("id")==model and isinstance(meta,dict):
            actual = meta.get("n_ctx")
            if type(actual) is int and actual in (65536,131072,196608,262144):
                return actual
    return 65536


def check_join(folder, gpu, wait, model):
    ready = folder/"ready"
    request = folder/"request"
    selected = []
    actual = None
    planned = mode = None
    if ready.exists():
        _, actual, selected = ready_info(folder)
    elif request.exists():
        planned, mode, *selected = request.read_text().split()
        if (folder/"hardware").exists():
            actual = (folder/"hardware").read_text().strip()
    elif gpu != "auto" or wait == "yes":
        # An older owner has no request metadata. Only query its runtime.
        try:
            probe = sp.run(["colab","status","-s",SESSION], stdin=sp.DEVNULL,
                           capture_output=True, text=True, timeout=6)
            match = re.search(r"Hardware:\s*([A-Za-z0-9_-]+)", probe.stdout)
            if probe.returncode == 0 and match:
                actual = match[1]
        except sp.TimeoutExpired:
            pass
    if actual:
        check_gpu(gpu, wait, actual)
    elif planned and planned != "auto":
        check_gpu(gpu, wait, planned)
    elif gpu != "auto" or (wait == "yes" and (not planned or mode != "yes")):
        target = gpu if gpu != "auto" else "G4 或 A100"
        raise RuntimeError(f"原窗口还在选卡，无法保证拿到 {target}。没有另开申请，请查看原窗口。")
    if not selected:
        raise RuntimeError("旧连接无法确认模型，请先查看原窗口。")
    if selected != [model]:
        hint = "cogpu --atomic" if selected[0]=="qwen4-atomic" else "cogpu --normal"
        raise RuntimeError(f"其他窗口正在使用 {selected[0]}。请用 {hint} 加入，原窗口不受影响。")


class ServiceClosing(RuntimeError):
    pass


def register(gpu, wait, drive, model, context="auto", wait_minutes="60"):
    with gate():
        folder = active()
        if folder is not None and (folder/"closing").exists():
            raise ServiceClosing("上一个窗口仍在断开连接，请几秒后重试。")
        owner = folder is None
        proc = None
        if owner:
            legacy = old_bridge()
            if legacy is not None:
                return legacy, "legacy"
            folder = Path(tempfile.mkdtemp(prefix="hub-", dir=HOME))
            (folder/"request").write_text(f"{gpu} {wait} {model}")
            # The Windows owner cancels as soon as it finds no live client.
            (folder/f"client-{os.getpid()}").touch()
            args = ["/bin/bash", str(LAUNCHER), "--gpu", gpu, "--model", model, "--context", context]
            env = dict(os.environ, COGPU_SERVICE=str(folder), COGPU_RUNTIME=SESSION)
            if os.name == "nt":
                args = [sys.executable, "-B", "-X", "utf8", str(SELF.with_name("windows.py")),
                        "--service", gpu, wait, drive, model, context, wait_minutes]
                env["COGPU_LIVE"] = "1" if live_console(sys.stderr) else ""
            elif wait == "yes":
                args.extend(["--wait",wait_minutes])
            if drive == "yes" and os.name != "nt":
                args.append("--drive")
            with (folder/"startup").open("wb") as logs:
                # Closing a Windows console ends every process in it. The owner gets a hidden one,
                # where it cannot reach this window, so follow() shows its output and runs its prompt.
                proc = sp.Popen(args, env=env, stdin=None, stdout=logs,
                                stderr=None if os.name != "nt" and sys.stderr.isatty() else logs,
                                **({"creationflags": sp.CREATE_NEW_PROCESS_GROUP | sp.CREATE_NO_WINDOW}
                                   if os.name == "nt" else {"start_new_session": True}))
            (folder/"pid").write_text(str(proc.pid))
            ACTIVE.write_text(folder.name)
        else:
            check_join(folder, gpu, wait, model)
            (folder/f"client-{os.getpid()}").touch()
    return folder, proc


def follow(file, done, proc=None, seen=None):
    seen = [0] if seen is None else seen
    while True:
        ended = done.exists() or (file.parent/"done").exists() or (proc is not None and proc.poll() is not None)
        prompt = proc and (file.parent/"mount").exists()
        if file.exists():
            with file.open("rb") as stream:
                stream.seek(seen[0])
                data = stream.read()
                seen[0] = stream.tell()
                if data:
                    sys.stderr.buffer.write(data)
                    sys.stderr.flush()
        if ended:
            return
        if prompt:
            try:
                if mount(SESSION):
                    print("这次没连上，正在检查云盘。", file=sys.stderr)
            finally:
                (file.parent/"mount").unlink(missing_ok=True)
        if not alive((file.parent/"pid").read_text()):
            return
        time.sleep(.2)


def leave(folder, proc, screen=None):
    with gate():
        (folder/f"client-{os.getpid()}").unlink(missing_ok=True)
        others = clients(folder)
        if others:
            print(f"还有 {len(others)} 个聊天窗口，继续保留显卡和 SSH。", file=sys.stderr)
            return
        (folder/"closing").touch()
    if not (folder/"ready").exists() and not (folder/"done").exists():
        with contextlib.suppress(OSError):  # The terminal may already be closed.
            print("正在取消，请等待 Colab 返回申请结果，不要重复按 Ctrl+C。", file=sys.stderr)
        if os.name != "nt":
            with contextlib.suppress(ProcessLookupError):
                os.killpg(int((folder/"pid").read_text()), signal.SIGTERM)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if screen:
        if not screen.ident:
            screen.start()
        screen.join()
    follow(folder/"result", folder/"done", proc)
    if proc is not None:
        proc.wait()
    with gate():
        if ACTIVE.exists() and ACTIVE.read_text()==folder.name:
            ACTIVE.unlink()
        status = int((folder/"done").read_text() or "1") if (folder/"done").exists() else 1
        for name in ("ready","request","hardware","startup","done","closing","pid","result","stopping","mount"):
            (folder/name).unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            folder.rmdir()
    if status and not isinstance(sys.exc_info()[1], KeyboardInterrupt):
        raise RuntimeError("连接服务没有正常结束，请用 cogpu --status 检查。")


def run_client(tmp, model, args, context="auto"):
    port = int((Path(tmp)/"port").read_text())
    header = (Path(tmp)/"header").read_text().strip()
    if not 1 <= port <= 65535 or not re.fullmatch(r"X-CC-Session: [0-9a-f]{64}",header):
        raise RuntimeError("无法验证共享连接。")
    capacity = context_limit(model, port, header)
    limit = capacity if context=="auto" else min(capacity, int(context))
    if context!="auto" and int(context)>capacity:
        print(f"请求 {int(context)//1024}K，当前服务可用 {capacity//1024}K。本窗口按实际容量运行。"
              "如需扩容，请先正常退出这张卡的所有聊天，再在保留期内用相同命令重连。",file=sys.stderr)
    print(f"当前聊天上下文 {limit:,} token，单次输出上限 8,192。",file=sys.stderr)
    env = dict(os.environ, ANTHROPIC_BASE_URL=f"http://127.0.0.1:{port}",
               CLAUDE_CODE_MAX_CONTEXT_TOKENS=str(limit),
               CLAUDE_CODE_MAX_OUTPUT_TOKENS="8192",
               ANTHROPIC_AUTH_TOKEN="vllm", ANTHROPIC_API_KEY="", ANTHROPIC_CUSTOM_HEADERS=header)
    env.setdefault("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE","75")
    for key in ["NO_PROXY","no_proxy"]:
        env[key]="127.0.0.1,localhost,"+env.get(key,"")
    start=time.monotonic()
    child = sp.Popen(["claude","--model",model,*args],env=env)
    while True:
        try:
            rc = child.wait()
            if env.get("COGPU_STATS")=="1":
                print(f"本次聊天用时 {time.monotonic()-start:.1f} 秒", file=sys.stderr)
            return rc
        except KeyboardInterrupt:
            if child.poll() is not None:
                return child.returncode


def select_session(cards, gpu, wait, model):
    fallback, = runtimes.select(cards, gpu, wait=wait)
    if gpu != "auto" or len(cards)<2:
        return fallback
    waiting = None
    for name in runtimes.NAMES:
        if name not in cards or (wait=="yes" and cards[name] not in ("G4","A100","auto")):
            continue
        base = runtimes.directory(name)
        try:
            hub = base/(base/"active").read_text().strip()
            if hub.parent != base or (hub/"closing").exists() or (hub/"done").exists():
                continue
            if not alive((hub/"pid").read_text()):
                continue
            if (hub/"ready").exists():
                if ready_info(hub)[2] == [model]:
                    return name
            elif (hub/"request").read_text().split()[2] == model and not waiting:
                waiting = name
        except (OSError, ValueError, RuntimeError, IndexError):
            continue
    return waiting or fallback


def chat(gpu, wait, drive, model, context, wait_minutes, *args):
    global SESSION, HOME, ACTIVE
    print("正在核对现有显卡…",file=sys.stderr)
    requested = gpu
    deadline = time.monotonic() + min(130, int(wait_minutes)*60)
    while True:
        gpu = requested
        try:
            with runtimes.routing():
                cards = runtimes.inventory()
                SESSION = select_session(cards, gpu, wait, model)
                HOME = runtimes.directory(SESSION)
                ACTIVE = HOME/"active"
                if gpu=="auto" and SESSION!="cogpu":
                    gpu = cards[SESSION]
                if SESSION not in cards and cards:
                    print(f"保留已有显卡，单独申请 {gpu}。多台机器会分别计费。",file=sys.stderr)
                folder, proc = register(gpu, wait, drive, model, context, wait_minutes)
            break
        except ServiceClosing:
            if wait != "yes":
                raise
            print("上一个请求正在退出，等待完成后重新核对显卡。Ctrl+C 取消等待。", file=sys.stderr)
            # Release both locks so the previous client can finish cleanup.
            while True:
                with gate():
                    previous = active()
                    if not previous or not (previous/"closing").exists():
                        break
                if time.monotonic() >= deadline:
                    raise RuntimeError("旧请求尚未结束，已停止等待。请运行 cogpu status。")
                time.sleep(.5)
    if proc == "legacy":
        raise RuntimeError("旧连接无法确认模型，请先退出旧窗口。")
    seen, screen = [0], None
    if proc and os.name == "nt":
        screen = threading.Thread(target=follow, args=(folder/"startup", folder/"done", proc, seen), daemon=True)
    try:
        if proc is None and not (folder/"ready").exists():
            print(f"正在等原窗口准备 {cards.get(SESSION,gpu)} · {model}。进度请看原窗口，不会重复申请。", file=sys.stderr)
        follow(folder/"startup" if proc else folder/"empty", folder/"ready", proc, seen)
        if not (folder/"ready").exists() or (folder/"done").exists():
            raise RuntimeError("无法启动共享服务。")
        tmp, actual, selected = ready_info(folder)
        check_gpu(gpu, wait, actual)
        if selected != [model]:
            raise RuntimeError("无法核对当前模型，请检查原窗口。")
        print(f"已连接 {actual}，正在打开 Claude Code。",file=sys.stderr)
        if screen:
            screen.start()
        return run_client(tmp, model, args, context if actual == "A100" else "auto")
    finally:
        leave(folder, proc, screen)


if __name__ == "__main__":
    try:
        if sys.argv[1]=="stop":
            with gate():
                folder=active()
                if folder:
                    (folder/"closing").touch()
                    (folder/"stopping").touch()
                    if os.name != "nt" and not (folder/"ready").exists():
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(int((folder/"pid").read_text()),signal.SIGTERM)
            sys.exit(0)
        if sys.argv[1]=="hold":
            sys.exit(hold(Path(sys.argv[2]),*sys.argv[3:]))
        sys.exit(chat(*sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError,RuntimeError,sp.TimeoutExpired) as exc:
        sys.exit("cogpu: "+str(exc))
