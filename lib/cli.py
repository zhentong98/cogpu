"""The cogpu command on every platform. Only the code under remote/ runs on Colab."""
import argparse
import difflib
import json
from pathlib import Path
import re
import subprocess as sp
import sys

import agents
import chats
import doctor
import models
import monitor
import owner
import preferences
import runtimes
import words

ROOT = Path(__file__).resolve().parents[1]
FAILURES = (RuntimeError, ValueError, OSError, sp.SubprocessError)
COMMANDS = ("status", "stop", "monitor", "settings", "config", "doctor", "setup", "login", "check", "web", "help", "version",
            *agents.AGENTS)


def refuse_typos(extra, known):
    """A mistyped option would rent a GPU before the chat tool sees it."""
    for place, word in enumerate(extra):
        name = word.split("=")[0]
        meant = "--version" if word in ("-v", "-V") else None
        if name.startswith("--"):
            meant = next(iter(difflib.get_close_matches(name, [item for item in known if item[2] == name[2:3]], 1, .8)), None)
        elif place == 0 and word in COMMANDS:
            raise ValueError(f"{word} 要紧跟在 cogpu 后面。没有申请显卡。要原样传给聊天工具，请写在 -- 后面。")
        if meant:
            raise ValueError(f"无法识别 {word}，是不是要用 {meant}？没有申请显卡。要原样传给聊天工具，请写在 -- 后面。")


def options(argv, agent="claude"):
    parser = argparse.ArgumentParser(prog="cogpu", allow_abbrev=False, add_help=False)

    def refuse(message):
        for pattern, reply in ((r"argument (\S+?)(?:/\S+)?: expected one argument", r"\1 后面要跟一个值"),
                               (r"argument (\S+?)(?:/\S+)?: not allowed with argument ([^\s/]+)(?:/\S+)?", r"\1 不能和 \2 一起用")):
            message = re.sub(pattern, reply, message)
        sys.exit("cogpu: " + message)
    parser.error = refuse
    action = parser.add_mutually_exclusive_group()
    for name in ("stop", "status", "monitor"):
        action.add_argument("--"+name, dest="action", action="store_const", const=name)
    parser.set_defaults(action="chat")
    parser.add_argument("--gpu", default="auto")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--wait", nargs="?", const="default")
    parser.add_argument("--context")
    parser.add_argument("--backend", help=argparse.SUPPRESS)
    parser.add_argument("--model", action="append")
    parser.add_argument("--atomic", dest="model", action="append_const", const=models.ATOMIC)
    parser.add_argument("--normal", dest="model", action="append_const", const=models.NORMAL)
    drive = parser.add_mutually_exclusive_group()
    drive.add_argument("--drive", dest="drive", action="store_const", const="yes")
    drive.add_argument("--no-drive", dest="drive", action="store_const", const="no")
    permission = parser.add_mutually_exclusive_group()
    permission.add_argument("--bypass", "--yolo", dest="mode", action="store_const", const="on")
    permission.add_argument("--safe", "--no-bypass", dest="mode", action="store_const", const="off")
    split = argv.index("--") if "--" in argv else len(argv)
    opt, extra = parser.parse_known_args(argv[:split])
    refuse_typos(extra, [name for name in parser._option_string_actions if name.startswith("--")])
    opt.args = extra + argv[split+1:]
    opt.gpu = opt.gpu if opt.gpu == "auto" else opt.gpu.upper()
    if opt.gpu not in ("auto", *runtimes.CARDS):
        parser.error(f"不支持的 GPU {opt.gpu}")
    if opt.backend is not None:
        parser.error("默认使用 vLLM，AtomicChat 请用 --atomic")
    if opt.all and (opt.action != "stop" or opt.gpu != "auto"):
        parser.error("--all 只能用于 cogpu --stop --all")
    if opt.once and opt.action != "monitor":
        parser.error("请使用 cogpu --monitor --once")
    if len(set(opt.model or [])) > 1:
        parser.error("--normal、--atomic 和 --model 只能选一个模型")
    opt.model = opt.model and opt.model[0]
    if opt.action != "chat":
        if opt.args and opt.args[0].upper() in runtimes.CARDS:
            parser.error(f"请用 cogpu --{opt.action} --gpu {opt.args[0].upper()}")
        refused = {"status": [], "stop": [opt.args or None, opt.wait, opt.model],
                   "monitor": [opt.args or None, opt.wait, opt.drive]}[opt.action]
        if any(value is not None for value in (opt.context, opt.mode, *refused)):
            parser.error("请勿同时使用管理命令和聊天选项")
        return opt
    saved = preferences.load()
    if opt.gpu == "T4":
        if opt.model and not models.custom(opt.model):
            parser.error("T4 装不下 Qwen4。去掉模型选项会用 gpt-oss 20B，也可以用 --model 选一个更小的模型。")
        opt.model = opt.model or models.SMALL
    opt.model = opt.model or {"normal": models.NORMAL, "atomic": models.ATOMIC}.get(saved["model"], saved["model"])
    opt.minutes = saved["wait"] if opt.wait in (None, "default") else opt.wait
    if not preferences.valid_minutes(opt.minutes):
        parser.error("--wait 请输入 1 到 999999 之间的整数分钟")
    opt.wait = "yes" if opt.wait is not None else "no"
    opt.drive = opt.drive or "no"
    explicit = opt.context is not None
    if not explicit:
        opt.context = saved["context"] if opt.model == models.ATOMIC and opt.gpu in ("auto", "A100") else "auto"
    sizes = {f"{n}k": str(n*1024) for n in (64, 128, 192, 256)}
    opt.context = sizes.get(opt.context.lower(), opt.context)
    if opt.context not in ("auto", *sizes.values()):
        parser.error("--context 支持 auto、64k、128k、192k、256k")
    if explicit and opt.context not in ("auto", "65536"):
        if opt.model != models.ATOMIC or opt.gpu not in ("auto", "A100"):
            parser.error("超过 64K 只支持 A100 的 AtomicChat")
        opt.gpu = "A100"
    title, _, _, native, _ = agents.AGENTS[agent]
    native = any(a.split("=")[0] in native for a in opt.args)
    if native and opt.mode:
        parser.error(f"请勿同时指定 {title} 权限参数和 --safe 或 --bypass")
    if not native and opt.mode is None and saved["bypass"] == "on":
        opt.mode = "on"
    if opt.mode == "on":
        print(preferences.warning(), file=sys.stderr)
    return opt


def use_model(opt):
    """Refuse a model that cannot fit before anything is billed."""
    spec = models.load(opt.model)
    opt.model = spec["model"]
    cards = runtimes.TESTED if opt.gpu == "auto" else (opt.gpu,)
    usable = [card for card in cards if models.fit(spec["size"], card) != "no"]
    if not usable:
        raise RuntimeError(f"{opt.model} 有 {spec['size']/1e9:.1f} GB，{'、'.join(cards)} 装不下。请换一个更小的版本。")
    if opt.gpu == "auto" and len(usable) < len(cards):
        opt.gpu, = usable
    size = f"{spec['size']/1e9:.1f}"
    print(f"{opt.model} 未经测试，可能无法正常聊天或改文件。下载 {size} GB。" if models.untested(opt.model) else
          f"{opt.model} 下载 {size} GB。", file=sys.stderr)


def show_status(name, current):
    print(current[2] if current else f"[{name}] 等待分配或正在退出")
    if not current:
        return
    tunnel = runtimes.tunnel(name, current[0])
    if tunnel and (tunnel/"ssh-state").is_file() and runtimes.owner_alive(tunnel.parent):
        print((tunnel/"ssh-state").read_text().strip())
    try:
        identity, stamp, status = (runtimes.directory(name)/"save-status").read_text().strip().split(" ", 2)
        if identity == current[0]:
            print(f"云盘上次更新（{stamp}）：{status.replace('|', ' ')}")
    except (OSError, ValueError):
        pass


def requests_end(opt):
    """Without Colab's answer, at least end the windows that would go on asking for this GPU."""
    waiting = {name: card for name in runtimes.NAMES if (card := runtimes.pending(name))}
    for name in runtimes.select(waiting, opt.gpu, "stop", all_cards=opt.all):
        chats.use(name)
        chats.stop()


def manage(opt):
    try:
        listed = owner.retry(runtimes.listing) if opt.action == "stop" else runtimes.listing()
    except RuntimeError:
        if opt.action == "stop":
            requests_end(opt)
            raise RuntimeError("联系不上 Colab，没有确认关机，显卡可能还在计费。网络恢复后请再运行一次 cogpu --stop。") from None
        raise
    cards = runtimes.inventory(text=listed)
    names = runtimes.select(cards, opt.gpu, opt.action, all_cards=opt.all)
    if opt.action == "monitor":
        if names:
            return monitor.main(names[0], opt.once)
        print(runtimes.NOTHING)
        return 0
    if not names:
        on = [card for card in cards.values() if card != "auto"]
        print(f"没有 {opt.gpu} 在运行。开着的是 {'、'.join(on)}。" if on else "off  "+runtimes.NOTHING)
    for endpoint, card in runtimes.unnamed(listed).items():
        print(f"账号里还有一张不是 cogpu 管理的 {card}，可能正在计费。要关掉它请运行 colab stop -s {endpoint}。")
    failed = 0
    for name in names:
        # One GPU that cannot be checked must not keep the others running.
        try:
            current = owner.retry(lambda: owner.state(name)) if opt.action == "stop" else owner.state(name)
            if current and opt.gpu not in ("auto", current[1]):
                raise RuntimeError(f"显卡型号已变化，跳过 {name}")
            if opt.action == "status":
                show_status(name, current)
                continue
            print(f"正在停止 {name}", file=sys.stderr)
            chats.use(name)
            chats.stop()
            if current:
                owner.stop(name, current[0])
        except FAILURES as exc:
            print(f"cogpu: {exc}", file=sys.stderr)
            failed = 1
    if opt.action == "status":
        sys.stdout.flush()
        if sp.call(["colab", "usage"], stdin=sp.DEVNULL):
            raise RuntimeError("查询计算单位失败。请检查网络，运行 cogpu login 核对登录。")
    return failed


def settings(command, args):
    if not args:
        args = ["menu" if "settings" in command else "show"]
    elif len(args) == 2:
        args = ["set", *args]
    elif args not in (["show"], ["reset"]):
        raise ValueError("配置命令无效，请运行 cogpu config --help")
    try:
        return preferences.main(args)
    except (EOFError, KeyboardInterrupt):
        sys.exit("已取消，未保存。")


def show_help():
    print((ROOT/"bin"/words.say("help.zh-CN.txt", "help.txt")).read_text(encoding="utf8"), end="")
    try:
        preferences.main(["summary"])
    except (ValueError, OSError) as exc:
        print(f"cogpu: {exc}", file=sys.stderr)


def main(argv):
    command = argv[0] if argv else ""
    agent = "claude"
    if command in agents.AGENTS:
        agent, *argv = argv
        command = argv[0] if argv else ""
    if command == "doctor":
        return doctor.doctor()
    if command in ("setup", "login"):
        if len(argv) != 1:
            raise ValueError("请单独运行 setup 或 login")
        return doctor.setup() if command == "setup" else doctor.login()
    if command == "check":
        if len(argv) != 2 or argv[1].startswith("-"):
            raise ValueError("请运行 cogpu check 作者/模型，例如 cogpu check unsloth/Qwen3.8-27B-GGUF")
        print(models.report(models.check(argv[1])))
        return 0
    if command == "web":
        opt = options(argv[1:], "opencode")
        if opt.args or opt.action != "chat":
            raise ValueError("cogpu web 只支持 --gpu、--model、--atomic、--normal、--wait、--drive、--safe 和 --bypass")
        doctor.ready(["opencode"])
        if models.custom(opt.model):
            use_model(opt)
        import web
        return web.main(opt)
    if command in ("settings", "--settings", "config", "--config"):
        return show_help() if argv[1:] in (["--help"], ["-h"]) else settings(command, argv[1:])
    if command in ("status", "monitor", "stop", "help", "version"):
        argv = ["--" + command, *argv[1:]]
    elif command and (not command.startswith("-") or command in ("-status", "--stats", "--stat", "--stauts")):
        raise ValueError("未知命令。请用 cogpu status 查看状态，或用 cogpu --help 查看帮助。"
                         "传入提示词请用 cogpu -- 提示词（可能计费）。")
    flags = argv[:argv.index("--")] if "--" in argv else argv
    for flag, value in zip(flags, [*flags[1:], "-"]):
        if flag in ("-h", "--help"):
            return show_help()
        if flag == "--version":
            print("cogpu " + json.loads((ROOT/"package.json").read_text(encoding="utf8"))["version"])
            return 0
        if flag == "--gpu=" or (flag == "--gpu" and (not value or value.startswith("-"))):
            print((ROOT/"bin"/words.say("gpu.zh-CN.txt", "gpu.txt")).read_text(encoding="utf8"), end="")
            return 0
        if flag in ("--settings", "--config"):
            raise ValueError("请单独运行 cogpu settings 或 cogpu config")
    opt = options(argv, agent)
    doctor.check([agent] if opt.action == "chat" else [])
    if opt.action != "chat":
        return manage(opt)
    if models.custom(opt.model):
        use_model(opt)
    return chats.chat(opt.gpu, opt.wait, opt.drive, opt.model, opt.context, opt.minutes, *opt.args,
                      agent=agent, mode=opt.mode)


if __name__ == "__main__":
    with words.spoken():
        try:
            sys.exit(main(sys.argv[1:]))
        except FAILURES as exc:
            sys.exit(f"cogpu: {runtimes.reason(exc)}")
        except KeyboardInterrupt:
            sys.exit(130)
