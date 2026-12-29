"""Own one GPU: allocate it, prepare the model, hold the SSH tunnel, arm the timer or release it."""
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess as sp
import sys
import time

import chats
import models
from progress import Progress, clock, track_save
import runtimes
import ssh_bridge
import words

LIB = Path(__file__).resolve().parent
RELEASE = 300  # Seconds to keep trying. Nothing else ends a GPU whose model has not started.


def colab(*args, source=None, timeout=45, folder=None, **env):
    """Run Colab's CLI. Given a folder, give up as soon as its last window leaves."""
    command = ["colab", *args]
    if os.name != "nt":
        # A shutdown signals every process. Colab saves a session name only after Google replies,
        # so a request that dies early can leave a GPU that nobody can find.
        command[:0] = ["sh", "-c", "trap '' HUP TERM; exec \"$@\"", "sh"]
    end = None if timeout is None else time.monotonic()+timeout
    with sp.Popen(command, stdin=sp.DEVNULL if source is None else sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE,
                  text=True, env=dict(os.environ, **env)) as child:
        try:
            while True:
                try:
                    out, err = child.communicate(source, timeout=.4)
                    return sp.CompletedProcess(args, child.returncode, out, err)
                except sp.TimeoutExpired:
                    source = None  # Already being sent
                    if folder:
                        cancelled(folder)
                    if end is not None and time.monotonic() >= end:
                        raise
        except BaseException:
            child.kill()
            raise


def state(name):
    result = colab("status", "-s", name)
    if f"Session '{name}' not found." in result.stdout + result.stderr:
        return None
    for line in result.stdout.splitlines():
        if not result.returncode and line.startswith(f"[{name}] ") and " | Hardware: " in line:
            return line.split()[1], line.split(" | Hardware: ")[1].split()[0], line
    raise RuntimeError(f"无法核对 {name}。请检查网络，运行 cogpu login 核对登录。")


def sessions():
    result = colab("sessions")
    if result.returncode:
        raise RuntimeError("无法核对分配结果，停止换卡。请检查网络，运行 cogpu login 核对登录。")
    return result.stdout


def settle(folder, ask, deadline, ui):
    """Return the answer once Colab gives one. A failed check says nothing about the GPU."""
    while True:
        try:
            answer = ask()
            ui.end()
            return answer
        except (RuntimeError, OSError, sp.TimeoutExpired):
            if time.monotonic() >= deadline:
                raise
            ui.show("暂时联系不上 Colab，稍后再核对显卡")
            pause(folder, 4)


def retry(ask, seconds=60):
    """Repeat a question that Colab did not answer, for a user who has already left the GPU."""
    end = time.monotonic()+seconds
    while True:
        try:
            return ask()
        except (RuntimeError, OSError, sp.TimeoutExpired):
            if time.monotonic() >= end:
                raise
            print("暂时联系不上 Colab，正在重试…", file=sys.stderr)
            time.sleep(4)


def stray(folder, before, card, listed, ui):
    """Stop asking after a request that left a GPU without a name. The user may have opened it, so never release it."""
    def new():
        return [endpoint for endpoint, kind in runtimes.unnamed(listed).items() if kind == card and endpoint not in before]
    if new():
        # A request from another window looks the same until Colab saves its name. A cancel waits too, or it would hide the GPU.
        time.sleep(5)
        with contextlib.suppress(RuntimeError, OSError, sp.TimeoutExpired):
            listed = settle(folder, sessions, time.monotonic()+60, ui)
    for endpoint in new():
        raise RuntimeError(f"账号里多了一张没有名字的 {card}，可能正在计费。如果不是你在 Colab 网页打开的，请运行 colab stop -s {endpoint} 关掉它。")


def stop(name, endpoint):
    """Release one session and return whether there was one. After a lost reply its endpoint is None, so take the first one seen."""
    end, told = time.monotonic()+RELEASE, False
    while True:
        try:
            current = state(name)
            if current and current[0] == (endpoint or current[0]):
                endpoint = current[0]
                if not told:
                    print("正在释放显卡，请稍等…", file=sys.stderr)
                    told = True
                colab("stop", "-s", name)
                current = state(name)
        except (RuntimeError, OSError, sp.TimeoutExpired):
            print("暂时联系不上 Colab，会继续尝试关机。请保持网络连接，不要关闭电脑。", file=sys.stderr)
        else:
            if not current:
                if endpoint:
                    print("显卡已释放，不再计费。", file=sys.stderr)
                return bool(endpoint)
            if current[0] != endpoint:
                raise RuntimeError("同名会话已更换，保留新会话，请检查 cogpu status。")
        if time.monotonic() >= end:
            raise RuntimeError(f"无法确认 {name} 已关闭，请立即运行 cogpu status 核对计费。")
        time.sleep(5)


def rpc(name, job, operation, folder=None, **env):
    source = (LIB/"remote"/(operation+".py")).read_text(encoding="utf8")
    timeout = {"launch": "30", "poll": "20", "resume": "15", "idle": "25"}[operation]
    args = ["exec", "-s", name, "--timeout", timeout, "--env", "CC_JOB="+job]
    for key, value in env.items():
        args.extend(["--env", key+"="+value])
    result = colab(*args, source=source, folder=folder)
    if result.returncode:
        raise RuntimeError("Colab 远端操作失败")
    return result.stdout.splitlines()


def confirm(name, job, operation, reply):
    """Google can take over 30 seconds to open a connection. Resuming and parking are safe to repeat."""
    for _ in range(3):
        with contextlib.suppress(RuntimeError, sp.TimeoutExpired):
            if reply in rpc(name, job, operation):
                return True
    return False


def take_over(name, job, endpoint, ours):
    """Cancel the shutdown timer of a parked GPU. From here on this process must release it."""
    if not confirm(name, job, "resume", "CC_RESUMED"):
        raise RuntimeError("无法确认旧倒计时已取消，请检查 cogpu status。")
    ours[:] = [endpoint]


def cancelled(folder):
    if not chats.clients(folder):
        (folder/"closing").touch()
    if (folder/"closing").exists() or (folder/"stopping").exists():
        raise RuntimeError("已取消。")


def pause(folder, seconds):
    end = time.monotonic()+seconds
    while time.monotonic() < end:
        cancelled(folder)
        time.sleep(min(.4, max(0, end-time.monotonic())))


def allocate(folder, name, gpu, wait, minutes, ui=None, ours=None, before=()):
    """Return None for a GPU requested here, or the session that appeared from elsewhere.

    ours holds None from each request until an answer shows that it left no GPU.
    before holds the GPUs without a name that were there first.
    """
    ui = ui or Progress()
    ours = [] if ours is None else ours
    deadline = time.monotonic() + int(minutes)*60
    awake = time.time() + int(minutes)*60  # The clock above stops while a computer sleeps.
    cards = [gpu] if gpu != "auto" else list(runtimes.TESTED)
    last = folder.parent/"last-gpu"
    if gpu == "auto" and wait == "no" and last.exists():
        previous = last.read_text().strip()
        cards.sort(key=lambda card: card != previous)
        if previous in cards:
            ui.note(f"上次用的是 {previous}")
    retries = "0" if wait == "yes" or gpu == "auto" else (os.getenv("COLAB_CLI_ASSIGN_RETRIES") or "3")
    order = " ".join(cards)
    if wait == "no" and gpu == "auto":
        ui.note(f"按顺序找可用的显卡：{order}")
    cooldown = 60
    round_no = 0
    while True:
        round_no += 1
        limited = False
        if wait == "yes":
            ui.note(f"第 {round_no} 轮，按顺序尝试：{order}")
        delay = 60
        denied = 0
        for index, card in enumerate(cards, 1):
            cancelled(folder)
            if wait == "yes" and (time.monotonic() >= deadline or time.time() >= awake):
                raise RuntimeError(f"已到 {minutes} 分钟等待上限，停止申请。")
            if card == "L4" and round_no == 1:
                ui.note("这张卡可能需要借用云端机器的内存，第一次回答会慢一些。")
            ui.show(f"正在申请 {card}（第 {index}/{len(cards)} 张）")
            ours[:] = [None]
            result = colab("new", "-s", name, "--gpu", card, timeout=None, COLAB_CLI_ASSIGN_RETRIES=retries)
            ui.end()
            if not result.returncode:
                ui.note(f"[显卡] {card} 申请成功")
                return
            text = result.stdout + result.stderr
            if re.search(r"HTTP (Error )?429|too many requests", text, re.I):
                if wait == "no":
                    raise RuntimeError("Google 暂时限制申请频率（429），请稍后再试。")
                hint = re.search(r"Retry-After:\s*(\d+)", text, re.I)
                limited = True
                ui.note(f"[{card}] Google 暂时限制申请频率（429），本轮不再尝试其他显卡。")
                cooldown = min(600, cooldown*2)
                if hint and len(hint[1]) > 9:
                    raise RuntimeError("Google 要求的暂停时间超过本次等卡上限。")
                delay = max(cooldown, int(hint[1]) if hint else 0)
                ours.clear()
                break
            if "503" in text or "Service Unavailable" in text:
                reason = "Google 暂时分配不了这张卡（503）"
            elif "Backend rejected accelerator" in text:
                reason = "账号暂时不能用这张卡，可能是权限或额度限制"
            elif "Allocation refused" in text:
                reason = "Google 拒绝了申请，可能已有别的显卡开着，或到了使用上限"
            elif "timed out" in text:
                reason = "Google 没有及时回应"
            else:
                reason = "暂时连不上 Google"
            ui.note(f"[{card}] {reason}，正在确认显卡…")
            denied += int("Backend rejected accelerator" in text)
            listed = settle(folder, sessions, deadline if wait == "yes" else 0, ui)
            if f"[{name}] " in listed:
                return
            if not ("No active sessions found on server." in listed or " | Hardware: " in listed):
                raise RuntimeError("无法识别 Colab 的运行时列表，停止换卡。")
            stray(folder, before, card, listed, ui)
            if not re.search("HTTP 50[234]|Service Unavailable|ConnectionError|timed out|"
                             "Backend rejected accelerator|Allocation refused", text):
                for line in text.splitlines()[-8:]:
                    ui.note(line)
                raise RuntimeError("无法核对分配结果，请用 cogpu status 检查后再试。")
            ours.clear()
        cancelled(folder)
        if denied == len(cards):
            raise RuntimeError("账号暂时不能使用所选显卡，请检查权限或额度。")
        if wait == "no":
            raise RuntimeError(f"这次没拿到显卡（{order}），请稍后再试。" if "T4" in cards else
                               f"这次没拿到显卡（{order}）。请稍后再试，或用 cogpu --gpu T4 先跑较小的 gpt-oss 20B。")
        if time.monotonic()+delay >= deadline:
            raise RuntimeError(f"剩余等卡时间不足 {delay} 秒，已停止申请（上限 {minutes} 分钟）。")
        if not limited:
            cooldown = 60
        if round_no == 1 and "T4" not in cards:
            ui.note("不想等可以先取消，改用 cogpu --gpu T4。T4 通常容易拿到，跑的是较小的 gpt-oss 20B。")
        ui.show("Google 限流，暂停申请" if limited else "这轮没有空卡",
                retry=(time.monotonic()+delay, deadline))
        pause(folder, delay)
        ui.end()
        existing = settle(folder, lambda: state(name), deadline, ui)
        if existing:
            return existing


def prepare(folder, name, job, ui, endpoint, ours, **params):
    ui.show("正在连接显卡，准备运行模型")
    seen = set()
    op = "launch"
    deadline = time.monotonic()+2400
    failures = mounts = 0
    last = ""
    while time.monotonic() < deadline:
        cancelled(folder)
        try:
            lines = rpc(name, job, op, folder, **(params if op == "launch" else {}))
            for line in lines:
                key, _, value = line.partition("=")
                if key in seen or not value:
                    continue
                if key == "CC_GPU":
                    ui.note("已连接 " + value.split(",")[0])
                elif key == "CC_GRAPH":
                    ui.note("A100 已启用 CUDA Graph 生成加速。" if value == "yes" else "模型已启动，但日志未确认 CUDA Graph 是否生效。")
                elif key == "CC_WARM" and value.isdecimal():
                    ui.note(f"模型已载入内存，用时 {clock(int(value))}。")
                elif key == "CC_STATS":
                    ui.note("[远端推理] " + value)
                seen.add(key)
            reply = next((line for line in reversed(lines) if line.startswith(
                ("CC_READY=", "CC_ERROR=", "CC_PROGRESS=", "CC_MOUNT", "CC_SWAP=", "CC_STARTED", "CC_MISSING"))), "")
        except (RuntimeError, sp.TimeoutExpired):
            reply = ""
        if not reply or reply == "CC_MISSING":
            # Never relaunch a missing job or retry against a replacement VM.
            failures += 1
            while True:
                cancelled(folder)
                try:
                    current = state(name)
                    break
                except (RuntimeError, OSError, sp.TimeoutExpired):
                    if failures >= 5:
                        raise RuntimeError("无法联系 Colab，请检查网络和 cogpu status。")
                    pause(folder, 4)
                    failures += 1
            if current is None:
                raise RuntimeError("Google 已经收回这台机器，下载无法继续。" if ours else "显卡的保留时间已到，它已经关机。请再运行一次。")
            if current[0] != endpoint:
                raise RuntimeError("这台机器已经换了，无法接着上次的任务。")
            if reply == "CC_MISSING":
                raise RuntimeError("找不到原来的下载进度。")
            if failures >= 5:
                raise RuntimeError("连续 5 次查不到进度，请用 cogpu status 检查。")
        else:
            failures = 0
            op = "poll"
            if reply.startswith("CC_READY="):
                match = re.fullmatch(r"CC_READY=(\d{1,5}):([0-9a-f]{64})", reply)
                if not match or not 1 <= int(match[1]) <= 65535:
                    raise RuntimeError("连接验证失败")
                return int(match[1]), "X-CC-Session: "+match[2]
            if reply.startswith("CC_ERROR="):
                if "挂载超时" in reply:
                    raise RuntimeError("等了 10 分钟仍没连上云盘。请重新运行 cogpu 并按提示授权。")
                if "校验失败" in reply:
                    raise RuntimeError("云盘里的模型文件已损坏。请删除云盘中 cogpu 文件夹里的这个模型，或不用 --drive 重新下载。"
                                       if params["CC_DRIVE"] == "yes" and "正在检查模型文件" not in reply else "下载的模型文件不完整，请再试一次。")
                raise RuntimeError("这一步出了问题：" + reply[9:].replace("|", " "))
            if reply.startswith("CC_SWAP=") and not ours:
                ui.end()
                ui.note(f"这张卡上是 {models.title(reply[8:])}，5 秒后换成 {models.title(params['CC_MODEL'])}。"
                        "不用重新等卡，但要重新下载模型。现在按 Ctrl+C 可保留原来的模型。")
                pause(folder, 5)
                take_over(name, job, endpoint, ours)
            if reply == "CC_MOUNT":
                mounts += 1
                if mounts > 2 or params["CC_DRIVE"] != "yes":
                    raise RuntimeError("云盘连接失败，请确认已允许访问，或用 cogpu --no-drive 跳过云盘。")
                ui.end()
                ui.note(f"正在连接 Google 云盘（第 {mounts}/2 次）。如果浏览器打开授权页，请按提示操作。")
                # Only a chat window can read Enter. chats.follow() mounts there, then removes the request.
                # Ask the window that started this process, or another one once that has left.
                request, asked, contact = folder/"mount", None, time.monotonic()+20
                while time.monotonic() < deadline and (asked is None or request.exists()):
                    windows = [entry.name for entry in chats.clients(folder)]
                    if windows and asked not in windows:
                        first = f"client-{os.getppid()}"
                        asked = first if first in windows else windows[0]
                        request.write_text(asked)
                    if time.monotonic() >= contact:  # The machine stops waiting after 10 minutes.
                        contact = time.monotonic()+20
                        with contextlib.suppress(RuntimeError, OSError):
                            if any("挂载超时" in line for line in rpc(name, job, "poll", folder)):
                                break
                    pause(folder, .4)
                ui.show("正在检查能否打开云盘")
                last = ""
            if reply.startswith("CC_PROGRESS=") and reply != last:
                phase, _, detail = reply[12:].partition("|")
                ui.show(phase, detail)
                last = reply
        pause(folder, 2 if reply == "CC_MOUNT" else 3)
    raise RuntimeError("准备模型超过 40 分钟，已停止等待。")


def run_quietly(args, **options):
    try:
        sp.run(args, stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=5, **options)
    except (OSError, sp.TimeoutExpired):
        pass


def notify_gpu(card):
    """Best-effort notification. A disabled channel must not break startup."""
    if card not in runtimes.CARDS or (os.name != "nt" and sys.platform != "darwin"):
        return
    text = f"已拿到 {card}，正在准备模型。请留意终端提示。"
    text = words.english(text) if words.chosen() == "en" else text
    if sys.platform == "darwin":
        run_quietly(["/usr/bin/osascript", "-e", f'display notification "{text}" with title "cogpu"'])
        return
    shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    script = """
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null
[Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null
[Windows.UI.Notifications.ToastTemplateType, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText01)
$xml.GetElementsByTagName('text').Item(0).InnerText = "cogpu · $env:COGPU_TEXT"
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
$id = (Get-StartApps | Where-Object { $_.Name -eq 'Windows PowerShell' } | Select-Object -First 1).AppID
if ($id) { [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show($toast) }
"""
    run_quietly([str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
                env=dict(os.environ, COGPU_TEXT=text), creationflags=sp.CREATE_NO_WINDOW)


def service(folder, gpu, wait, drive, model, context, minutes):
    with Progress() as ui:
        return run_service(folder, gpu, wait, drive, model, context, minutes, ui)


def run_service(folder, gpu, wait, drive, model, context, minutes, ui):
    name = chats.SESSION
    job = "cogpu."+secrets.token_hex(12)
    tunnel = folder/"tunnel"
    tunnel.mkdir(mode=0o700)
    if wait == "yes":
        goal = "等 A100 或 L4，谁先有就用谁" if gpu == "auto" else f"只等 {gpu}"
        ui.note(f"{goal}。通常每轮间隔 60 秒，最多等 {minutes} 分钟。按 Ctrl+C 取消。")
    ui.show("查看有没有能继续用的显卡")
    current = state(name)
    ui.end()
    reuse = current is not None
    ours = []  # The endpoint that this process must release on failure, or None after a request with an unknown result
    failed = None
    try:
        if not reuse:
            before = runtimes.unnamed(settle(folder, sessions, time.monotonic()+60, ui))
            current = allocate(folder, name, gpu, wait, minutes, ui, ours, before)
            reuse = current is not None
            if not reuse:
                current = settle(folder, lambda: state(name), time.monotonic()+60, ui)
            if not current:
                raise RuntimeError("无法核对新会话，请用 cogpu status 检查。")
        endpoint, card, _ = current
        if not reuse:
            ours[:] = [endpoint]
        if card not in runtimes.CARDS:
            raise RuntimeError(f"不支持的显卡型号 {card}，{'已保留原会话' if reuse else '已释放'}。")
        if gpu == "auto" and card == "T4":  # Colab can hand out another card than the one asked for.
            raise RuntimeError(f"Google 给的是 T4，不是 A100 或 L4，{'已保留原会话' if reuse else '已释放'}。")
        chats.check_gpu(gpu, card)
        if reuse:
            ui.note("找到上次的显卡，正在核对模型。")
        engine = models.title(model)
        ui.note(f"使用 {engine} · 最多 1024 个思考 token")
        cancelled(folder)
        (folder/"hardware").write_text(card)
        if not reuse:
            ui.note(f"已拿到 {card}，开始准备模型。")
            if wait == "yes" and ui.live:
                notify_gpu(card)
            ui.note("已选择 Google 云盘缓存，请留意授权提示。" if drive == "yes" else
                    "直接下载到 Colab 临时磁盘，不连接 Google 云盘。")
        remote, header = prepare(folder, name, job, ui, endpoint, ours, CC_MODEL=model, CC_DRIVE=drive,
            CC_CONTEXT=context if card == "A100" or context == "65536" else "auto",
            CC_SAMPLE_SRC=(LIB/"metrics.py").read_text(), CC_STATS=os.getenv("COGPU_STATS", "0"),
            CC_REUSE="yes" if reuse else "no",
            CC_SPEC=json.dumps(models.load(model)) if models.custom(model) else "")
        (tunnel/"header").write_text(header)
        ui.show("正在建立 SSH 连接")
        with ssh_bridge.tunnel(tunnel, name, endpoint, remote) as (port, thread):
            for attempt in range(1, 61):
                cancelled(folder)
                if not thread.is_alive():
                    raise RuntimeError("SSH 连接失败，没有打开聊天。")
                try:
                    label = (tunnel/"ssh-state").read_text().strip()
                except OSError:
                    label = ""
                ui.show(label if label and label != "SSH 已连接" else "正在用 SSH 检查模型", f"{attempt}/60")
                if chats.model_info(port, header).get("id") == model:
                    break
                pause(folder, 2)
            else:
                raise RuntimeError("本机暂时连不上这台机器，或没有找到模型。")
            ui.end()
            if reuse and not ours:
                take_over(name, job, endpoint, ours)
                ui.note(f"已重新连接 {engine}，并取消旧关机倒计时。")
            (folder.parent/"monitor").write_text(f"{endpoint} {tunnel}")
            (folder.parent/"last-gpu").write_text(card)
            (folder.parent/"last-model").write_text(model)
            with track_save(ui, folder.parent, endpoint, port, header):
                ui.note(f"模型已准备好，用时 {ui.elapsed()}。")
                if chats.hold(folder, str(tunnel), card, model, thread.is_alive):
                    return
                ui.note("最后一个聊天窗口已退出。正在保留显卡 15 分钟，请等确认后再关闭终端。")
            ui.show("正在断开连接并设置自动关机")
        current = retry(lambda: state(name))
        if not current or current[0] != endpoint:
            raise RuntimeError("原运行时已不在，跳过保留。")
        if not confirm(name, job, "idle", "CC_ARMED"):
            raise RuntimeError("无法确认自动关机任务已启动，改为立即关闭。")
        ours.clear()
        ui.end()
        (folder/"result").write_text(words.tell("已断开连接。显卡保留 15 分钟，若云盘还没存完则最多保留 40 分钟，期间计费。")+"\n", encoding="utf8")
    except RuntimeError as exc:
        failed = exc
        exc.settled = not ours and not reuse  # Never assigned
        raise
    finally:
        try:
            if ours:
                ui.end()
                released = stop(name, ours[0])  # A failed release raises its own error.
                if failed:
                    failed.settled = released or ours[0] is not None
        finally:
            (folder.parent/"monitor").unlink(missing_ok=True)
            shutil.rmtree(tunnel, ignore_errors=True)


def main(args):
    folder = Path(os.environ["COGPU_SERVICE"])
    if folder.parent != chats.HOME or not folder.name.startswith("hub-"):
        raise RuntimeError("无效的连接目录")
    if os.name != "nt":
        # Shutting down or logging out sends these. Finish the current request, then release the GPU.
        for number in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(number, lambda *_: (folder/"stopping").touch())
    status = 1
    held = contextlib.ExitStack()  # Released when this process ends, after it reports "done"
    try:
        with chats.gate():
            held.enter_context(runtimes.exclusive(folder/"alive"))
        service(folder, *args)
        status = 0
    except (OSError, RuntimeError, ValueError, sp.SubprocessError) as exc:
        known = getattr(exc, "settled", False) or "cogpu status" in str(exc)
        message = f"cogpu: {runtimes.reason(exc)}"+("" if known else " 请用 cogpu status 核对是否有显卡正在计费。")
        (folder/"result").write_text(words.tell(message)+"\n", encoding="utf8")
    finally:
        (folder/"done.new").write_text(str(status))
        (folder/"done.new").replace(folder/"done")
    return status


if __name__ == "__main__":
    with words.spoken():
        sys.exit(main(sys.argv[1:]))
