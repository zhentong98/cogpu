"""Local cogpu preferences. Never import the runtime client or start a GPU."""
import json
import re
from pathlib import Path
import sys
import tempfile

if __package__:
    from . import models, words
else:
    import models
    import words

say = words.say

ROOT = Path.home()/".local/share/cogpu"
FILE = ROOT/"settings.json"
DEFAULTS = {"model": "normal", "context": "auto", "bypass": "off", "wait": "60"}
OPTIONS = {"model": ("normal", "atomic"), "context": ("auto", "64k", "128k", "192k", "256k"),
           "bypass": ("off", "on")}
MODELS = {"normal": "Normal · vLLM", "atomic": "AtomicChat · llama.cpp"}


def warning():
    return say("YOLO 会跳过大部分权限确认，可直接执行本机命令和改写文件。仅在隔离环境中使用。",
               "YOLO skips most permission prompts. Commands and file changes run on your computer.")


def valid_minutes(value):
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,5}", value) is not None


def validate(settings):
    if not isinstance(settings, dict) or set(settings) != set(DEFAULTS):
        raise ValueError(say("设置文件无效。请运行 cogpu config reset 恢复默认。", "Invalid preferences. Run cogpu config reset to restore defaults."))
    if not valid_minutes(settings["wait"]):
        raise ValueError(say("wait 要写 1 到 999999 之间的整数分钟。", "Wait must be a positive whole number of minutes (1 to 999999)."))
    for key, choices in OPTIONS.items():
        if key == "model" and isinstance(settings[key], str) and models.NAME.fullmatch(settings[key]):
            continue
        if settings[key] not in choices:
            raise ValueError(say(f"{key} 的值无效。可选 {' / '.join(choices)}，或运行 cogpu config reset。",
                                 f"Invalid {key}. Choose {' / '.join(choices)} or use cogpu config reset."))
    return settings


def load():
    if FILE.is_symlink():
        raise ValueError(say("settings.json 是链接文件，没有读取。", "Refusing a symlinked settings.json"))
    if FILE.exists():
        try:
            data = json.loads(FILE.read_text(encoding="utf-8"))
        except ValueError:
            data = None
        if isinstance(data, dict):
            # Settings saved before beta.6 have no wait field.
            data.setdefault("wait", DEFAULTS["wait"])
        return validate(data)
    legacy = ROOT/"default-model"
    data = DEFAULTS.copy()
    if legacy.is_file():
        data["model"] = legacy.read_text(encoding="utf-8").strip()
    return validate(data)


def save(settings):
    validate(settings)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=ROOT, encoding="utf-8", delete=False) as f:
            temp = Path(f.name)
            json.dump(settings, f, indent=2)
            f.write("\n")
        temp.replace(FILE)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def show(settings):
    model = MODELS.get(settings["model"]) or words.tell(settings["model"]+models.untested(settings["model"]))
    ctx = settings["context"].upper()
    limit = "256K" if ctx=="AUTO" else ctx
    print(say("\n  cogpu  /  本机设置\n", "\n  cogpu  /  Settings\n"))
    print(say("  1  默认模型    ", "  1  Model        ")+model)
    print(say("  2  上下文      ", "  2  Context      ")+ctx)
    print(say("  3  跳过确认    ", "  3  Skip prompts ")+f"{settings['bypass'].upper()} (YOLO)")
    print(say("  4  等卡上限    ", "  4  Wait         ")+say(f"{settings['wait']} 分钟，只用于 --wait", f"{settings['wait']} minutes, only with --wait"))
    print(say("  5  语言        中文\n", "  5  Language     English\n"))
    if settings["model"]=="atomic":
        print(say(f"  AtomicChat 在 A100 上 {limit}，其他显卡 64K", f"  AtomicChat has {limit} on an A100 and 64K on other GPUs"))
    else:
        print(say("  上下文 64K。更大的只支持 A100 的 AtomicChat", "  Context is 64K. More needs AtomicChat on an A100"))
    if settings["bypass"]=="on":
        print(say("  ⚠ YOLO 已开，可直接执行本机命令。单次恢复确认请用 --safe。",
                  "  ⚠ YOLO is on. Commands run without asking. Use --safe to be asked in one chat."))
    print(say("  这里不申请显卡，已打开的窗口不受影响。", "  This requests no GPU and does not affect open windows."))


def menu():
    current = load()
    draft = current.copy()
    while True:
        show(draft)
        print(say("\n  [S] 保存    [R] 恢复默认    [Q] 放弃修改", "\n  [S] Save    [R] Reset    [Q] Quit without saving"))
        choice = input(say("  选择 > ", "  Select > ")).strip().lower()
        if choice=="q":
            return
        if choice=="r":
            draft = DEFAULTS.copy()
        elif choice=="s":
            if draft["bypass"]=="on" and current["bypass"]!="on":
                print(warning())
                if input(say("  输入 YOLO 确认 > ", "  Type YOLO to enable > ")).strip()!="YOLO":
                    print(say("  未开启 YOLO。", "  YOLO stays off."))
                    draft["bypass"]="off"
                    continue
            save(draft)
            print(say("  设置已保存，下次打开聊天生效。", "  Saved. The next chat uses these settings."))
            return
        elif choice=="4":
            value = input(say("  等卡分钟数（例如 90）> ", "  Minutes for --wait, for example 90 > ")).strip()
            if valid_minutes(value):
                draft["wait"] = value
            elif value:
                print(say("  请输入 1 到 999999 之间的整数。", "  Enter a whole number from 1 to 999999."))
        elif choice=="5":
            words.save("en" if words.language()=="zh" else "zh")
        elif choice in ("1","2","3"):
            key = {"1":"model","2":"context","3":"bypass"}[choice]
            values = OPTIONS[key]
            if key=="model":
                values += models.TRIED
            print("  "+("\n  " if key=="model" else "    ").join(f"[{i}] {value}" for i,value in enumerate(values,1)))
            if key=="model":
                print(say("  或输入 Hugging Face 上的 GGUF 模型：作者/模型", "  Or a GGUF model on Hugging Face: OWNER/NAME"))
            value = input(say("  选择 > ", "  Select > ")).strip()
            if value in {str(i) for i in range(1,len(values)+1)}:
                value = values[int(value)-1]
            if key=="model" and "/" in value:
                try:
                    draft[key] = models.check(value)["model"]
                except (RuntimeError,ValueError) as exc:
                    print(f"  {exc}")
                continue
            value = value.lower()
            if value in values:
                draft[key]=value
            elif value:
                print(say("  没有这个选项", "  Invalid choice"))


def main(args):
    if args==["summary"]:
        data=load()
        label={"atomic": "AtomicChat", "normal": "Qwen4 AWQ (vLLM)"}.get(data["model"], data["model"])
        print(say(f"当前默认：{label} | 上下文 {data['context']} | YOLO {data['bypass']} | 最多等 {data['wait']} 分钟",
                  f"Local default: {label} | context {data['context']} | YOLO {data['bypass']} | wait {data['wait']} min"))
    elif args==["menu"] and sys.stdin.isatty() and sys.stdout.isatty():
        menu()
    elif args in (["show"],["menu"]):
        show(load())
    elif args==["reset"]:
        save(DEFAULTS)
        show(DEFAULTS)
    elif len(args)==3 and args[:2]==["set","language"]:
        words.save(args[2])
        show(load())
    elif len(args)==3 and args[0]=="set" and args[1] in DEFAULTS:
        _,key,value=args
        data = load()
        data[key]=models.check(value)["model"] if key=="model" and "/" in value else value.lower()
        validate(data)
        if key=="bypass" and data[key]=="on":
            print(warning(),file=sys.stderr)
        save(data)
        show(data)
    else:
        raise ValueError(say("用法：", "Usage: ")+"cogpu settings | cogpu config [reset | model normal|atomic|OWNER/NAME | context auto|64k|128k|192k|256k | bypass on|off | wait MINUTES | language zh|en]")
