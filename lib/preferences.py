"""Local cogpu preferences. Never import the runtime client or start a GPU."""
import json
import re
from pathlib import Path
import sys
import tempfile

ROOT = Path.home()/".local/share/cogpu"
FILE = ROOT/"settings.json"
DEFAULTS = {"model": "normal", "context": "auto", "bypass": "off", "wait": "60"}
OPTIONS = {"model": ("normal", "atomic"), "context": ("auto", "64k", "128k", "192k", "256k"),
           "bypass": ("off", "on")}
WARNING = ("YOLO skips most Claude Code permission prompts. Commands and file changes run on your computer.\n"
           "YOLO 会跳过大部分权限确认，可直接执行本机命令和改写文件。仅在隔离环境中使用。")


def valid_minutes(value):
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,5}", value) is not None


def validate(settings):
    if not isinstance(settings, dict) or set(settings) != set(DEFAULTS):
        raise ValueError("Invalid preferences. Run cogpu config reset to restore defaults.")
    if not valid_minutes(settings["wait"]):
        raise ValueError("Wait must be a positive whole number of minutes (1 to 999999).")
    for key, choices in OPTIONS.items():
        if settings[key] not in choices:
            raise ValueError(f"Invalid {key}. Choose {' / '.join(choices)} or use cogpu config reset.")
    return settings


def load():
    if FILE.is_symlink():
        raise ValueError("Refusing a symlinked settings.json")
    if FILE.exists():
        data = json.loads(FILE.read_text(encoding="utf-8"))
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
    model = "AtomicChat · llama.cpp" if settings["model"]=="atomic" else "Normal · vLLM"
    ctx = settings["context"].upper()
    limit = "256K" if ctx=="AUTO" else ctx
    print("\n  cogpu  /  Settings · 本机设置\n")
    print(f"  1  Model     默认模型    {model}")
    print(f"  2  Context   上下文      {ctx}")
    print(f"  3  YOLO      跳过确认    {settings['bypass'].upper()}")
    print(f"  4  Wait      等卡上限    {settings['wait']} min · 仅限 --wait\n")
    if settings["model"]=="atomic":
        print(f"  AtomicChat · A100 {limit}  /  其他显卡 64K · Other GPUs 64K")
    else:
        print("  Normal · 64K  /  >64K requires AtomicChat + A100")
    if settings["bypass"]=="on":
        print("  ⚠ YOLO ON · 可直接执行本机命令。单次恢复确认请用 --safe。")
    print("  Local only · 无需申请显卡，已打开的窗口不受影响。")


def menu():
    current = load()
    draft = current.copy()
    while True:
        show(draft)
        print("\n  [S] Save 保存    [R] Reset 恢复默认    [Q] Quit 放弃修改")
        choice = input("  选择 / Select > ").strip().lower()
        if choice=="q":
            return
        if choice=="r":
            draft = DEFAULTS.copy()
        elif choice=="s":
            if draft["bypass"]=="on" and current["bypass"]!="on":
                print(WARNING)
                if input("  Type YOLO to enable / 输入 YOLO 确认 > ").strip()!="YOLO":
                    print("  未开启 YOLO。")
                    draft["bypass"]="off"
                    continue
            save(draft)
            print("  Saved · 设置已保存，下次打开聊天生效。")
            return
        elif choice=="4":
            value = input("  Minutes for --wait / 等卡分钟数 [例如 90] > ").strip()
            if valid_minutes(value):
                draft["wait"] = value
            elif value:
                print("  请输入正整数分钟 / Enter 1 to 999999 minutes.")
        elif choice in ("1","2","3"):
            key = {"1":"model","2":"context","3":"bypass"}[choice]
            values = OPTIONS[key]
            print("  "+"    ".join(f"[{i}] {value}" for i,value in enumerate(values,1)))
            value = input("  选择 / Select > ").strip().lower()
            if value in values:
                draft[key]=value
            elif value in {str(i) for i in range(1,len(values)+1)}:
                draft[key]=values[int(value)-1]
            elif value:
                print("  Invalid choice · 无效选项")


def main(args):
    if args==["resolve"]:
        data=load()
        print(data["model"],data["context"],data["bypass"],data["wait"])
    elif args==["summary"]:
        data=load()
        label="AtomicChat" if data["model"]=="atomic" else "Qwen4 AWQ (vLLM)"
        print(f"Local default: {label} | context {data['context']} | YOLO {data['bypass']} | wait {data['wait']} min")
    elif args==["menu"] and sys.stdin.isatty() and sys.stdout.isatty():
        menu()
    elif args in (["show"],["menu"]):
        show(load())
    elif args==["reset"]:
        save(DEFAULTS)
        show(DEFAULTS)
    elif len(args)==3 and args[0]=="set" and args[1] in DEFAULTS:
        _,key,value=args
        data = load()
        data[key]=value.lower()
        validate(data)
        if key=="bypass" and data[key]=="on":
            print(WARNING,file=sys.stderr)
        save(data)
        show(data)
    else:
        raise ValueError("Usage: cogpu settings | cogpu config [reset | model normal|atomic | context auto|64k|128k|192k|256k | bypass on|off | wait MINUTES]")


if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except (EOFError,KeyboardInterrupt):
        sys.exit("Cancelled · 已取消，未保存。")
    except (ValueError,OSError) as exc:
        sys.exit(f"cogpu: {exc}")
