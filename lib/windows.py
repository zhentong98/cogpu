"""Native Windows launcher. Only the code under remote/ runs on Colab."""
import argparse
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess as sp
import sys
import threading
import time

import chats
import doctor
import preferences
from progress import Progress, clock, track_save
import runtimes
import ssh_bridge

LIB = Path(__file__).resolve().parent
NORMAL = "qwen4:35b-a3b"
ATOMIC = "qwen4-atomic"


def options(argv):
    parser = argparse.ArgumentParser(prog="cogpu", allow_abbrev=False, add_help=False)
    action = parser.add_mutually_exclusive_group()
    for name in ("stop", "status", "monitor"):
        action.add_argument("--"+name, dest="action", action="store_const", const=name)
    parser.set_defaults(action="chat")
    parser.add_argument("--gpu", choices=("auto", *runtimes.CARDS), default="auto")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--wait", nargs="?", const="default")
    parser.add_argument("--context")
    parser.add_argument("--backend", help=argparse.SUPPRESS)
    model = parser.add_mutually_exclusive_group()
    model.add_argument("--model", choices=[NORMAL, ATOMIC])
    model.add_argument("--atomic", dest="model", action="store_const", const=ATOMIC)
    model.add_argument("--normal", dest="model", action="store_const", const=NORMAL)
    drive = parser.add_mutually_exclusive_group()
    drive.add_argument("--drive", dest="drive", action="store_const", const="yes")
    drive.add_argument("--no-drive", dest="drive", action="store_const", const="no")
    permission = parser.add_mutually_exclusive_group()
    permission.add_argument("--bypass", "--yolo", dest="mode", action="store_const", const="on")
    permission.add_argument("--safe", "--no-bypass", dest="mode", action="store_const", const="off")
    split = argv.index("--") if "--" in argv else len(argv)
    opt, extra = parser.parse_known_args(argv[:split])
    opt.args = extra + argv[split+1:]
    if opt.backend is not None or (opt.all and (opt.action != "stop" or opt.gpu != "auto")):
        parser.error("请单独使用 --stop --all，不支持 --backend。")
    if opt.once and opt.action != "monitor":
        parser.error("请使用 cogpu --monitor --once")
    if opt.action != "chat":
        if opt.args or any(v is not None for v in (opt.wait, opt.context, opt.model, opt.mode, opt.drive)):
            parser.error("请勿同时使用管理命令和聊天选项")
        return opt
    saved = preferences.load()
    opt.model = opt.model or (ATOMIC if saved["model"] == "atomic" else NORMAL)
    opt.minutes = saved["wait"] if opt.wait in (None, "default") else opt.wait
    if not preferences.valid_minutes(opt.minutes):
        parser.error("--wait 请输入 1 到 999999 之间的整数分钟")
    opt.wait = "yes" if opt.wait is not None else "no"
    opt.drive = opt.drive or "no"
    explicit = opt.context is not None
    if not explicit:
        opt.context = saved["context"] if opt.model == ATOMIC and opt.gpu in ("auto", "A100") else "auto"
    sizes = {f"{n}k": str(n*1024) for n in (64, 128, 192, 256)}
    opt.context = sizes.get(opt.context.lower(), opt.context)
    if opt.context not in ("auto", *sizes.values()):
        parser.error("--context 支持 auto、64k、128k、192k、256k")
    if explicit and opt.context not in ("auto", "65536"):
        if opt.model != ATOMIC or opt.gpu not in ("auto", "A100"):
            parser.error("超过 64K 只支持 A100 的 AtomicChat")
        opt.gpu = "A100"
    native = any(a.split("=")[0] in ("--permission-mode", "--dangerously-skip-permissions",
                 "--allow-dangerously-skip-permissions") for a in opt.args)
    if native and opt.mode:
        parser.error("请勿同时指定 Claude 权限参数和 --safe 或 --bypass")
    if opt.mode == "off":
        opt.args[:0] = ["--permission-mode", "manual"]
    elif not native and (opt.mode or saved["bypass"]) == "on":
        print(preferences.WARNING, file=sys.stderr)
        opt.args.insert(0, "--dangerously-skip-permissions")
    return opt


def colab(*args, source=None, timeout=45, **env):
    return sp.run(["colab", *args], input=source, stdin=sp.DEVNULL if source is None else None,
                  capture_output=True, text=True, timeout=timeout, env=dict(os.environ, **env))


def state(name):
    result = colab("status", "-s", name)
    if f"Session '{name}' not found." in result.stdout + result.stderr:
        return None
    for line in result.stdout.splitlines():
        if not result.returncode and line.startswith(f"[{name}] ") and " | Hardware: " in line:
            return line.split()[1], line.split(" | Hardware: ")[1].split()[0], line
    raise RuntimeError(f"无法核对 {name}，请用 cogpu status 检查。")


def settle(folder, name, deadline, ui):
    """Return the session once Colab answers. A failed check does not mean that there is none."""
    while True:
        try:
            current = state(name)
            ui.end()
            return current
        except (RuntimeError, OSError, sp.TimeoutExpired):
            if time.monotonic() >= deadline:
                raise
            ui.show("暂时联系不上 Colab，稍后再核对显卡")
            pause(folder, 4)


def stop(name, endpoint):
    """Release one session. After a lost reply its endpoint is None, so take the first one seen."""
    for attempt in range(1, 4):
        try:
            current = state(name)
            if current and current[0] == (endpoint or current[0]):
                endpoint = current[0]
                print(f"[关机 {attempt}/3] 正在释放显卡，请稍等…", file=sys.stderr)
                colab("stop", "-s", name)
                current = state(name)
        except (RuntimeError, OSError, sp.TimeoutExpired):
            pass
        else:
            if not current:
                return
            if current[0] != endpoint:
                raise RuntimeError("同名会话已更换，保留新会话，请检查 cogpu status。")
        time.sleep(2)
    raise RuntimeError(f"无法确认 {name} 已关闭，请立即运行 cogpu status 核对计费。")


def manage(opt):
    names = runtimes.select(runtimes.inventory(), opt.gpu, opt.action, all_cards=opt.all)
    if not names:
        print("off")
    for name in names:
        if opt.action == "monitor":
            return sp.call([sys.executable, "-B", "-X", "utf8", str(LIB/"monitor.py"),
                            *(["--once"] if opt.once else [])], env=dict(os.environ, COGPU_RUNTIME=name))
        current = state(name)
        if current and opt.gpu not in ("auto", current[1]):
            raise RuntimeError("显卡型号已变化，请用 cogpu status 核对。")
        if opt.action == "status":
            print(current[2] if current else f"[{name}] 等待分配或正在退出")
            if current:
                root = runtimes.directory(name)
                try:
                    identity, folder = (root/"monitor").read_text().strip().split(maxsplit=1)
                    tunnel = Path(folder)
                    if (identity == current[0] and tunnel.parent.parent == root
                            and tunnel.parent.name.startswith("hub-") and tunnel.name == "tunnel"
                            and tunnel.resolve() == tunnel and not (tunnel/"ssh-state").is_symlink()):
                        print((tunnel/"ssh-state").read_text().strip())
                except (OSError, ValueError):
                    pass
                try:
                    identity, stamp, status = (root/"save-status").read_text().split(" ", 2)
                    if identity == current[0]:
                        print(f"云盘上次更新（{stamp}）：{status}")
                except (OSError, ValueError):
                    pass
        else:
            sp.run([sys.executable, "-B", "-X", "utf8", str(LIB/"chats.py"), "stop"],
                   env=dict(os.environ, COGPU_RUNTIME=name), check=True)
            if current:
                stop(name, current[0])
                print("显卡已释放，不再计费。", file=sys.stderr)
    if opt.action == "status":
        return sp.call(["colab", "usage"])


def rpc(name, job, operation, **env):
    source = (LIB/"remote"/(operation+".py")).read_text(encoding="utf8")
    timeout = {"launch": "30", "poll": "20", "resume": "15", "idle": "25"}[operation]
    args = ["exec", "-s", name, "--timeout", timeout, "--env", "CC_JOB="+job]
    for key, value in env.items():
        args.extend(["--env", key+"="+value])
    result = colab(*args, source=source)
    if result.returncode:
        raise RuntimeError("Colab 远端操作失败")
    return result.stdout.splitlines()


def cancelled(folder):
    if not chats.clients(folder):
        (folder/"closing").touch()
    if (folder/"closing").exists() or (folder/"stopping").exists():
        raise RuntimeError("已取消")


def pause(folder, seconds):
    end = time.monotonic()+seconds
    while time.monotonic() < end:
        cancelled(folder)
        time.sleep(min(.4, max(0, end-time.monotonic())))


def allocate(folder, name, gpu, wait, minutes, ui=None, ours=None):
    """Return None for a GPU requested here, or the session that appeared from elsewhere.

    ours holds None from each request until an answer shows that it left no GPU.
    """
    ui = ui or Progress()
    ours = [] if ours is None else ours
    deadline = time.monotonic() + int(minutes)*60
    cards = [gpu] if gpu != "auto" else list(runtimes.CARDS[:2] if wait == "yes" else runtimes.CARDS)
    last = folder.parent/"last-gpu"
    if gpu == "auto" and wait == "no" and last.exists():
        previous = last.read_text().strip()
        cards.sort(key=lambda card: card != previous)
        if previous in cards:
            ui.note(f"上次用的是 {previous}")
    retries = "0" if wait == "yes" or gpu == "auto" else (os.getenv("COLAB_CLI_ASSIGN_RETRIES") or "3")
    order = " ".join(cards)
    if wait == "yes":
        ui.note(f"只等 {order}。通常每轮间隔 60 秒，最多等 {minutes} 分钟。按 Ctrl+C 取消。")
    elif gpu == "auto":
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
            if wait == "yes" and time.monotonic() >= deadline:
                raise RuntimeError(f"已到 {minutes} 分钟等待上限，停止申请。")
            if card == "L4":
                ui.note("这张卡可能需要借用云端机器的内存，第一次回答会慢一些。")
            ui.show(f"正在申请 {card}（第 {index}/{len(cards)} 张）")
            ours[:] = [None]
            result = colab("new", "-s", name, "--gpu", card, timeout=120, COLAB_CLI_ASSIGN_RETRIES=retries)
            ui.end()
            if not result.returncode:
                ui.note(f"[显卡] {card} 申请成功")
                return
            text = result.stdout + result.stderr
            if re.search(r"429|too many requests", text, re.I):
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
            if not re.search("HTTP 50[234]|Service Unavailable|Backend rejected accelerator|Allocation refused", text):
                raise RuntimeError("无法核对分配结果，请用 cogpu status 检查后再试。")
            if "503" in text or "Service Unavailable" in text:
                reason = "Google 暂时分配不了这张卡（503）"
            elif "Backend rejected accelerator" in text:
                reason = "账号暂时不能用这张卡，可能是权限或额度限制"
            elif "Allocation refused" in text:
                reason = "Google 未分配显卡，可能已达到使用上限"
            else:
                reason = "暂时连不上 Google"
            ui.note(f"[{card}] {reason}，正在确认显卡…")
            denied += int("Backend rejected accelerator" in text)
            sessions = colab("sessions")
            if sessions.returncode or "[?] " in sessions.stdout:
                raise RuntimeError("无法核对分配结果，停止换卡。")
            if f"[{name}] " in sessions.stdout:
                return
            if not ("No active sessions found on server." in sessions.stdout or " | Hardware: " in sessions.stdout):
                raise RuntimeError("无法识别 Colab 的运行时列表，停止换卡。")
            ours.clear()
        cancelled(folder)
        if wait == "no":
            raise RuntimeError(f"这次没拿到显卡（{order}），请稍后再试。")
        if denied == len(cards):
            raise RuntimeError("账号暂时不能使用所选显卡，请检查权限或额度。")
        if time.monotonic()+delay >= deadline:
            raise RuntimeError(f"剩余等卡时间不足 {delay} 秒，已停止申请（上限 {minutes} 分钟）。")
        if not limited:
            cooldown = 60
        ui.show("Google 限流，暂停申请" if limited else "这轮没有空卡",
                retry=(time.monotonic()+delay, deadline))
        pause(folder, delay)
        ui.end()
        existing = settle(folder, name, deadline, ui)
        if existing:
            return existing


def prepare(folder, name, job, ui, endpoint, **params):
    ui.show("正在连接显卡，准备运行模型")
    seen = set()
    op = "launch"
    deadline = time.monotonic()+2400
    failures = mounts = 0
    last = ""
    while time.monotonic() < deadline:
        cancelled(folder)
        try:
            lines = rpc(name, job, op, **(params if op == "launch" else {}))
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
                ("CC_READY=", "CC_ERROR=", "CC_PROGRESS=", "CC_MOUNT", "CC_STARTED", "CC_MISSING"))), "")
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
                raise RuntimeError("Google 已经收回这台机器，下载无法继续。")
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
                    raise RuntimeError("模型文件不完整。可用 cogpu --no-drive 重新下载。")
                raise RuntimeError("这一步出了问题：" + reply[9:])
            if reply == "CC_MOUNT":
                mounts += 1
                if mounts > 2 or params["CC_DRIVE"] != "yes":
                    raise RuntimeError("云盘连接失败，请确认已允许访问，或用 cogpu --no-drive 跳过云盘。")
                ui.end()
                ui.note(f"正在连接 Google 云盘（第 {mounts}/2 次）。如果浏览器打开授权页，请按提示操作。")
                # Only a chat window can read Enter. chats.follow() mounts there, then removes the request.
                request = folder/"mount"
                request.touch()
                while request.exists() and time.monotonic() < deadline:
                    pause(folder, .4)
                ui.show("正在检查能否打开云盘")
                last = ""
            if reply.startswith("CC_PROGRESS=") and reply != last:
                phase, _, detail = reply[12:].partition("|")
                ui.show(phase, detail)
                last = reply
        pause(folder, 2 if reply == "CC_MOUNT" else 3)
    raise RuntimeError("准备模型超过 40 分钟，已停止等待。")


def notify_gpu(card):
    """Best-effort Windows toast. A disabled notification channel must not break startup."""
    if os.name != "nt" or card not in runtimes.CARDS:
        return
    shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    script = """
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null
[Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null
[Windows.UI.Notifications.ToastTemplateType, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText01)
$xml.GetElementsByTagName('text').Item(0).InnerText = "cogpu · 已拿到 $env:COGPU_CARD，正在准备模型。请留意终端提示。"
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
$id = (Get-StartApps | Where-Object { $_.Name -eq 'Windows PowerShell' } | Select-Object -First 1).AppID
if ($id) { [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show($toast) }
"""
    try:
        sp.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
               env=dict(os.environ, COGPU_CARD=card), creationflags=sp.CREATE_NO_WINDOW,
               stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=5)
    except (OSError, sp.TimeoutExpired):
        pass


def service(folder, gpu, wait, drive, model, context, minutes):
    with Progress() as ui:
        return run_service(folder, gpu, wait, drive, model, context, minutes, ui)


def run_service(folder, gpu, wait, drive, model, context, minutes, ui):
    name = chats.SESSION
    job = "cogpu."+secrets.token_hex(12)
    tunnel = folder/"tunnel"
    tunnel.mkdir(mode=0o700)
    ui.show("查看有没有能继续用的显卡")
    current = state(name)
    ui.end()
    reuse = current is not None
    ours = []  # The endpoint that this process must release on failure
    try:
        if not reuse:
            current = allocate(folder, name, gpu, wait, minutes, ui, ours)
            reuse = current is not None
            if not reuse:
                current = settle(folder, name, time.monotonic()+60, ui)
            if not current:
                raise RuntimeError("无法核对新会话，请用 cogpu status 检查。")
        endpoint, card, _ = current
        if not reuse:
            ours[:] = [endpoint]
        if card not in runtimes.CARDS:
            raise RuntimeError(f"不支持的显卡型号 {card}，{'已保留原会话' if reuse else '已释放'}。")
        chats.check_gpu(gpu, wait, card)
        if reuse:
            ui.note("找到上次的显卡，正在核对模型。")
        engine = "AtomicChat · llama.cpp" if model == ATOMIC else "原版 Qwen4 · vLLM"
        ui.note(f"使用 {engine} · 最多 1024 个思考 token")
        cancelled(folder)
        (folder/"hardware").write_text(card)
        if not reuse:
            ui.note(f"已拿到 {card}，开始准备模型。")
            if wait == "yes" and ui.live:
                notify_gpu(card)
            ui.note("已选择 Google 云盘缓存，请留意授权提示。" if drive == "yes" else
                    "直接下载到 Colab 临时磁盘，不连接 Google 云盘。")
        remote, header = prepare(folder, name, job, ui, endpoint, CC_MODEL=model, CC_DRIVE=drive,
            CC_CONTEXT=context if card == "A100" or context == "65536" else "auto",
            CC_SAMPLE_SRC=(LIB/"metrics.py").read_text(), CC_STATS=os.getenv("COGPU_STATS", "0"),
            CC_REUSE="yes" if reuse else "no")
        (tunnel/"header").write_text(header)
        ui.show("正在建立 SSH 连接")
        with ssh_bridge.tunnel(tunnel, name, endpoint, remote) as (port, thread):
            for attempt in range(1, 61):
                cancelled(folder)
                if not thread.is_alive():
                    raise RuntimeError("SSH 连接失败，未启动 Claude。")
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
            if reuse:
                if "CC_RESUMED" not in rpc(name, job, "resume"):
                    raise RuntimeError("无法确认旧倒计时已取消，请检查 cogpu status。")
                ours[:] = [endpoint]
                ui.note(f"已重新连接 {engine}，并取消旧关机倒计时。")
            (folder.parent/"monitor").write_text(f"{endpoint} {tunnel}")
            (folder.parent/"last-gpu").write_text(card)
            with track_save(ui, folder.parent, endpoint, port, header):
                ui.note(f"模型已准备好，用时 {ui.elapsed()}。")
                if chats.hold(folder, str(tunnel), card, model):
                    return
                ui.note("最后一个聊天窗口已退出。正在保留显卡 15 分钟，请等确认后再关闭终端。")
            ui.show("正在断开连接并设置自动关机")
        current = state(name)
        if not current or current[0] != endpoint:
            raise RuntimeError("原运行时已不在，跳过保留。")
        if "CC_ARMED" not in rpc(name, job, "idle"):
            raise RuntimeError("无法确认自动关机任务已启动，改为立即关闭。")
        ours.clear()
        ui.end()
        resume = "cogpu --atomic" if model == ATOMIC else "cogpu --normal"
        (folder/"result").write_text("已断开连接。显卡保留 15 分钟，若云盘还没存完则最多保留 40 分钟，期间计费。"
                                    f"要继续用就输入 {resume} --gpu {card}，立即关机请输入 cogpu --stop --gpu {card}。\n")
    finally:
        try:
            if ours:
                ui.end()
                stop(name, ours[0])
        finally:
            (folder.parent/"monitor").unlink(missing_ok=True)
            shutil.rmtree(tunnel, ignore_errors=True)


def main(argv):
    if argv[:1] == ["--service"]:
        folder = Path(os.environ["COGPU_SERVICE"])
        if folder.parent != chats.HOME or not folder.name.startswith("hub-"):
            raise RuntimeError("无效的连接目录")
        status = 1
        try:
            service(folder, *argv[1:])
            status = 0
        except (OSError, RuntimeError, ValueError, sp.SubprocessError) as exc:
            message = f"cogpu: {exc} 请用 cogpu status 核对是否有显卡正在计费。\n"
            (folder/"result").write_text(message)
        finally:
            (folder/"done.new").write_text(str(status))
            (folder/"done.new").replace(folder/"done")
        return status
    if argv == ["setup"]:
        return doctor.setup()
    if argv == ["login"]:
        doctor.check(False)
        return sp.call(["colab", "usage"])
    if argv[:1] in (["setup"], ["login"], ["doctor"]) and len(argv) != 1:
        raise ValueError("请单独运行 setup、login 或 doctor")
    if argv == ["doctor"]:
        return doctor.doctor()
    if argv and argv[0] in ("settings", "--settings", "config", "--config"):
        args = argv[1:]
        if args in (["--help"], ["-h"]):
            print((LIB.parent/"bin/help.txt").read_text())
            return
        if not args:
            args = ["menu" if "settings" in argv[0] else "show"]
        elif len(args) == 2:
            args.insert(0, "set")
        elif args not in (["show"], ["reset"]):
            raise ValueError("配置命令无效，请运行 cogpu config --help")
        return preferences.main(args)
    if argv and argv[0] in ("status", "monitor", "stop", "help", "version"):
        argv = ["--" + argv[0], *argv[1:]]
    elif argv and (not argv[0].startswith("-") or argv[0] in ("-status", "--stats", "--stat", "--stauts")):
        raise ValueError("未知命令。请用 cogpu status 查看状态，或用 cogpu --help 查看帮助。传入提示词请用 cogpu -- 提示词（可能计费）。")
    if argv == ["--version"]:
        import json
        print("cogpu " + json.loads((LIB.parent/"package.json").read_text())["version"])
        return
    flags = argv[:argv.index("--")] if "--" in argv else argv
    for i, flag in enumerate(flags):
        if flag in ("-h", "--help", "--gpu=") or (flag == "--gpu" and
                (i+1 == len(flags) or flags[i+1].startswith("-"))):
            print((LIB.parent/"bin"/("gpu.txt" if flag.startswith("--gpu") else "help.txt")).read_text())
            return
    opt = options(argv)
    doctor.check(opt.action == "chat")
    if opt.action != "chat":
        return manage(opt)
    return chats.chat(opt.gpu, opt.wait, opt.drive, opt.model, opt.context, opt.minutes, *opt.args)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (RuntimeError, ValueError, OSError, sp.SubprocessError, EOFError) as exc:
        sys.exit(f"cogpu: {exc}")
    except KeyboardInterrupt:
        sys.exit(130)
