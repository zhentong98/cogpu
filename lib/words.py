"""The one language cogpu speaks, in the terminal and on the control page."""
import os
from pathlib import Path
import sys

FILE = Path.home()/".local/share/cogpu/language"
LANGUAGES = ("zh", "en")


def system():
    """The language of this computer: Chinese or, for everyone else, English."""
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name, "").split(".")[0]
        if value not in ("", "C", "POSIX"):
            return "zh" if value.lower().startswith("zh") else "en"
    if os.name == "nt":
        import ctypes
        return "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 4 else "en"
    return "en"


def saved():
    try:
        value = FILE.read_text(encoding="utf8").strip()
    except (OSError, ValueError):
        return None
    return value if value in LANGUAGES else None


def language():
    return saved() or system()


def save(value):
    if value not in LANGUAGES:
        raise ValueError(say("语言只能选 zh 或 en。", "Language must be zh or en."))
    FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    FILE.write_text(value+"\n", encoding="utf8")


def say(chinese, english):
    return chinese if language() == "zh" else english


def agree(question):
    """Ask before anything is installed. Only a clear yes counts."""
    print(question+" [y/N] ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().lower() in ("y", "yes", "是")
