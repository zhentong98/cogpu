"""One local GPU owner per runtime; each chat holds one lease."""
import codecs
import contextlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time

if __package__:
    from . import agents, models, runtimes, words
    from .drive import mount
    from .progress import live_console
else:
    import agents
    import models
    import runtimes
    import words
    from drive import mount
    from progress import live_console

SESSION = os.environ.get("COGPU_RUNTIME","cogpu")
HOME = runtimes.directory(SESSION)
ACTIVE = HOME/"active"
SELF = Path(__file__).resolve()
CONTACT = 60  # The remote watchdog releases a GPU after 30 minutes without contact.


def use(name):
    global SESSION, HOME, ACTIVE
    SESSION, HOME = name, runtimes.directory(name)
    ACTIVE = HOME/"active"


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
                and runtimes.owner_alive(folder)):
            return folder
        ACTIVE.unlink(missing_ok=True)
    return None


def stop():
    """Tell the current owner that its GPU is about to be released."""
    with gate():
        folder = active()
        if folder:
            (folder/"closing").touch()
            (folder/"stopping").touch()


def hold(folder, tmp, gpu, model, connected=lambda: True):
    with gate():
        if active() != folder:
            return 1
        (folder/"ready.new").write_text(f"{tmp} {gpu} {model}")
        (folder/"ready.new").replace(folder/"ready")
    contact = time.monotonic()
    while True:
        with gate():
            if (folder/"stopping").exists():
                return 1
            if not connected():
                (folder/"closing").touch()
                if "主机密钥" in (Path(tmp)/"ssh-state").read_text():
                    raise RuntimeError("显卡的身份校验失败，聊天断开了，并已关机。")
                raise RuntimeError("Google 已经收回这台机器，聊天断开了。需要时请重新申请显卡。")
            if not clients(folder):
                (folder/"closing").touch()
                break
        if time.monotonic() >= contact:
            with contextlib.suppress(OSError, ValueError):
                model_info(int((Path(tmp)/"port").read_text()), (Path(tmp)/"header").read_text())
            contact = time.monotonic()+CONTACT
        time.sleep(.4)
    return 0


def check_gpu(gpu, actual):
    if gpu not in ("auto", actual):
        raise RuntimeError(f"当前已有 {actual}，没有申请 {gpu}。原窗口不受影响。"
                           "请等原会话释放后再试。")


def ready_info(folder):
    fields = (folder/"ready").read_text().rsplit(" ", 2)
    if len(fields) != 3:
        raise RuntimeError("无法核对原窗口的连接。请先退出旧窗口。")
    return fields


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
    if model == models.ATOMIC:
        info = model_info(port, header)
        meta = info.get("meta")
        if info.get("id")==model and isinstance(meta,dict):
            actual = meta.get("n_ctx")
            if type(actual) is int and actual in (65536,131072,196608,262144):
                return actual
    return 65536


def check_join(folder, gpu, model):
    planned, _, selected = (folder/"request").read_text().split()
    if (folder/"hardware").exists():
        check_gpu(gpu, (folder/"hardware").read_text().strip())
    elif planned != "auto":
        check_gpu(gpu, planned)
    elif gpu != "auto":
        raise RuntimeError(f"原窗口还在选卡，无法保证拿到 {gpu}。没有另开申请，请查看原窗口。")
    if selected != model:
        raise RuntimeError(f"其他窗口正在使用 {selected}。请加上 {models.flag(selected)} 再运行一次来加入，原窗口不受影响。")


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
            for old in HOME.glob("hub-*"):  # A killed owner leaves its SSH key behind.
                if not (old/"pid").exists() or not runtimes.owner_alive(old):
                    shutil.rmtree(old/"tunnel", ignore_errors=True)
                    with contextlib.suppress(OSError):
                        old.rmdir()
            folder = Path(tempfile.mkdtemp(prefix="hub-", dir=HOME))
            (folder/"request").write_text(f"{gpu} {wait} {model}")
            # The owner cancels as soon as it finds no live client.
            (folder/f"client-{os.getpid()}").touch()
            args = [sys.executable, "-B", "-X", "utf8", str(SELF.with_name("owner.py")),
                    gpu, wait, drive, model, context, wait_minutes]
            env = dict(os.environ, COGPU_SERVICE=str(folder), COGPU_RUNTIME=SESSION,
                       COGPU_LIVE=str(shutil.get_terminal_size().columns) if live_console(sys.stderr) else "")
            # Closing a window ends every process in its console or session. The owner gets its own,
            # where it cannot reach this window, so follow() shows its output and runs its prompt.
            detach = ({"creationflags": sp.CREATE_NEW_PROCESS_GROUP | sp.CREATE_NO_WINDOW}
                      if os.name == "nt" else {"start_new_session": True})
            with (folder/"startup").open("wb") as logs:
                proc = sp.Popen(args, env=env, stdin=sp.DEVNULL, stdout=logs, stderr=logs, **detach)
            (folder/"pid").write_text(str(proc.pid))
            ACTIVE.write_text(folder.name)
        else:
            check_join(folder, gpu, model)
            (folder/f"client-{os.getpid()}").touch()
    return folder, proc


def follow(file, done, proc, seen):
    decoder = codecs.getincrementaldecoder("utf8")("replace")
    while True:
        ended = done.exists() or (file.parent/"done").exists() or (proc is not None and proc.poll() is not None)
        try:
            prompt = (file.parent/"mount").read_text() == f"client-{os.getpid()}"
        except OSError:
            prompt = False
        if file.exists():
            with file.open("rb") as stream:
                stream.seek(seen[0])
                data = stream.read()
                seen[0] = stream.tell()
                if data:
                    if words.language() == "en":  # An owner that the page started writes Chinese.
                        sys.stderr.write(decoder.decode(data).replace("\r\n", "\n"))
                    else:
                        sys.stderr.buffer.write(data)
                    sys.stderr.flush()
        if ended:
            return
        if prompt:
            if not proc:
                print("原窗口已退出，请在这里完成 Google 云盘授权。", file=sys.stderr)
            try:
                if mount(SESSION, lambda: runtimes.owner_alive(file.parent) and not (file.parent/"stopping").exists()):
                    print("这次没连上，正在检查云盘。", file=sys.stderr)
            finally:
                (file.parent/"mount").unlink(missing_ok=True)
        if not runtimes.owner_alive(file.parent):
            return
        time.sleep(.2)


def leave(folder, proc, seen, again=""):
    with gate():
        (folder/f"client-{os.getpid()}").unlink(missing_ok=True)
        others = clients(folder)
        if others and (folder/"done").exists():
            if (folder/"result").exists():
                print((folder/"result").read_text(), end="", file=sys.stderr)
            return
        if others:
            print(f"还有 {len(others)} 个聊天窗口，继续保留显卡和 SSH。" if (folder/"hardware").exists() else
                  f"还有 {len(others)} 个窗口在等显卡，会继续申请。", file=sys.stderr)
            return
        if not proc:  # Another window started the owner. Show only what it says from now on.
            seen[0] = (folder/"startup").stat().st_size
        (folder/"closing").touch()
    if not (folder/"ready").exists() and not (folder/"done").exists():
        with contextlib.suppress(OSError):  # The terminal may already be closed.
            print("\r\033[J"*live_console(sys.stderr)+"正在取消，请稍等。如果 Colab 还在处理申请，要等它返回结果。不要重复按 Ctrl+C。",
                  file=sys.stderr)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    follow(folder/"startup", folder/"done", proc, seen)
    follow(folder/"result", folder/"done", proc, [0])
    if proc is not None:
        proc.wait()
    with runtimes.exclusive(folder/"alive"):
        pass  # Windows cannot delete this file while the owner still holds it.
    with gate():
        if ACTIVE.exists() and ACTIVE.read_text()==folder.name:
            ACTIVE.unlink()
        status = int((folder/"done").read_text() or "1") if (folder/"done").exists() else 1
        explained = (folder/"result").exists()
        for name in ("ready","request","hardware","startup","done","closing","pid","alive","result","stopping","mount"):
            (folder/name).unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            folder.rmdir()
    if again and explained and not status:  # Not when another window turned the GPU off
        print(again, file=sys.stderr)
    if status and not isinstance(sys.exc_info()[1], KeyboardInterrupt):
        if explained:  # The owner already said what went wrong.
            sys.exit(1)
        raise RuntimeError("连接服务没有正常结束，请用 cogpu --status 检查。")


def run_client(tmp, model, args, context="auto", agent="claude", mode=None, launch=None):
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
    args, extra = agents.command(agent, f"http://127.0.0.1:{port}", header.split(": ")[1], model, limit, mode, args)
    env = dict(os.environ, **extra)
    env.setdefault("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE","75")
    for key in ["NO_PROXY","no_proxy"]:
        env[key]="127.0.0.1,localhost,"+env.get(key,"")
    start=time.monotonic()
    child = (launch or sp.Popen)([agents.WINDOWS and agents.find(agent) or agent, *args],env=env)
    while True:
        try:
            rc = child.wait()
            if env.get("COGPU_STATS")=="1":
                print(f"本次聊天用时 {time.monotonic()-start:.1f} 秒", file=sys.stderr)
            return rc
        except KeyboardInterrupt:
            if child.poll() is not None:
                return child.returncode


def select_session(cards, gpu, model):
    fallback, = runtimes.select(cards, gpu)
    if gpu != "auto":
        return fallback
    waiting, live = None, set()
    for name in runtimes.NAMES:
        if name not in cards:
            continue
        base = runtimes.directory(name)
        try:
            hub = base/(base/"active").read_text().strip()
            if hub.parent != base or (hub/"closing").exists() or (hub/"done").exists():
                continue
            if not runtimes.owner_alive(hub):
                continue
            live.add(name)
            if (hub/"ready").exists():
                if ready_info(hub)[2] == model:
                    return name
            elif (hub/"request").read_text().split()[2] == model and not waiting:
                waiting = name
        except (OSError, ValueError, RuntimeError, IndexError):
            continue
    if not waiting and "cogpu-t4" in cards and "cogpu-t4" not in live:  # Left on by an earlier chat with this model
        with contextlib.suppress(OSError):
            if (runtimes.directory("cogpu-t4")/"last-model").read_text().strip() == model:
                return "cogpu-t4"
    return waiting or fallback


def chat(gpu, wait, drive, model, context, wait_minutes, *args, agent="claude", mode=None, launch=None):
    print("正在核对现有显卡…",file=sys.stderr)
    requested = gpu
    deadline = time.monotonic() + min(130, int(wait_minutes)*60)
    while True:
        gpu = requested
        try:
            with runtimes.routing():
                cards = runtimes.inventory()
                if gpu != "auto" and cards.get("cogpu") == "auto":
                    use("cogpu")
                    with gate():
                        other = active()
                        if other and (other/"closing").exists():  # Cancelled, but Colab has yet to answer.
                            raise ServiceClosing("上一个窗口仍在断开连接，请几秒后重试。")
                use(select_session(cards, gpu, model))
                if gpu=="auto" and SESSION!="cogpu":
                    gpu = cards[SESSION]
                if SESSION not in cards and cards:
                    print(f"保留已有显卡，单独申请 {gpu if gpu != 'auto' else runtimes.EITHER}。多台机器会分别计费。",file=sys.stderr)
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
    seen, again = [0], ""
    try:
        if proc is None and not (folder/"ready").exists():
            card = cards.get(SESSION, gpu)
            print(f"正在和另一个窗口一起等 {card if card != 'auto' else runtimes.EITHER} · {model}，不会重复申请。", file=sys.stderr)
        if proc is None:
            seen[0] = (folder/"startup").stat().st_size
        follow(folder/"startup", folder/"ready", proc, seen)
        if not (folder/"ready").exists() or (folder/"done").exists():
            raise RuntimeError("无法启动共享服务。")
        tmp, actual, selected = ready_info(folder)
        check_gpu(gpu, actual)
        if selected != model:
            raise RuntimeError("无法核对当前模型，请检查原窗口。")
        print(f"已连接 {actual}，正在打开 {agents.AGENTS[agent].title}。",file=sys.stderr)
        tool = "" if agent == "claude" else ("web" if launch else agent)+" "
        again = f"要继续用请运行 cogpu {tool}{models.flag(model)} --gpu {actual}，要立即关机请运行 cogpu --stop --gpu {actual}。"
        return run_client(tmp, model, args, context if actual == "A100" else "auto", agent, mode, launch)
    finally:
        leave(folder, proc, seen, again)
