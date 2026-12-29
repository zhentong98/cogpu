"""The one language cogpu speaks, in the terminal and on the control page."""
import os
import re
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
    forced = os.environ.get("COGPU_LANGUAGE")  # The control page reads the Chinese text of its GPU owner.
    return forced if forced in LANGUAGES else saved() or system()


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


# cogpu writes its messages in Chinese. The first pattern that matches gives the English text.
ENGLISH = [(re.compile(pattern), reply) for pattern, reply in (
    (r"^当前已有 (\S+)，没有申请 (\w+)",
     'Another window already has an \\1. Nothing was requested for \\2. Try again after that GPU is released.'),
    (r"^其他窗口正在使用 (\S+)。请加上 (.+) 再运行",
     'Another window is using \\1. To join it, close this page and run cogpu web \\2 in a terminal.'),
    (r"^原窗口还在选卡",
     'Another cogpu window is still choosing a GPU. Wait until it has one, then try again. Nothing was requested here.'),
    (r"^(上一个窗口仍在断开|旧请求尚未结束)",
     'An earlier request is still ending. Try again in a few seconds.'),
    (r"^无法核对(原窗口的连接|当前模型)",
     'Could not check the other cogpu window. Close it, then try again.'),
    (r"^(连接服务没有正常结束|无法验证共享连接|无法启动共享服务|无效的连接目录|连接验证失败)",
     'The connection to the GPU did not start or end properly. Run cogpu --status in a terminal to see whether a GPU is billing.'),
    (r"^这次没拿到显卡（(.+)）",
     'No GPU was free this time (\\1). Try again later.'),
    (r"^账号暂时不能使用所选显卡",
     'Your Colab account cannot use this GPU right now. Check your plan and compute units.'),
    (r"^已到 (\d+) 分钟等待上限",
     'No GPU was free within \\1 minutes, so cogpu stopped asking.'),
    (r"^剩余等卡时间不足",
     'The waiting limit is almost reached, so cogpu stopped asking.'),
    (r"^Google (暂时限制申请频率|要求的暂停时间)",
     'Google is limiting GPU requests. Try again later.'),
    (r"^(无法核对|无法联系|无法识别 Colab|Colab 远端操作失败)",
     'Could not check with Colab. Check your network, then run colab usage in a terminal to check your login.'),
    (r"^(无法识别|有多台机器|同型号有多台机器|存在未命名的运行时|同名会话已更换)",
     'Colab lists a GPU that cogpu cannot tell apart. Run colab sessions in a terminal to check it.'),
    (r"^无法确认 \S+ 已关闭",
     'Could not confirm that the GPU is off. It may still be billing. Run cogpu --status in a terminal now.'),
    (r"^(无法确认(旧倒计时|自动关机)|原运行时已不在)",
     'Could not confirm the shutdown timer. Run cogpu --status in a terminal to see whether a GPU is billing.'),
    (r"^不支持的显卡型号 (\S+)，",
     'Colab gave an unsupported GPU (\\1).'),
    (r"^账号里多了一张没有名字的 (\S+)，.*请运行 (.+) 关掉它",
     'Your account has a new GPU (\\1) without a name. It may be billing. If you did not open it on the Colab website, run \\2 in a terminal.'),
    (r"^这张显卡已经在别的窗口关掉了",
     'Another window turned this GPU off.'),
    (r"^Colab 没有及时回应",
     'Colab did not answer in time. Check your network.'),
    (r"^显卡的保留时间已到",
     'The time that cogpu kept this GPU on has ended and it is off. Turn on a GPU again.'),
    (r"^显卡的身份校验失败",
     'The identity check of the GPU failed. The chat was closed and the GPU turned off.'),
    (r"^(Google 已经收回这台机器|这台机器已经换了)",
     'Google took this machine back. Turn on a GPU again.'),
    (r"^(找不到原来的下载进度|连续 5 次查不到进度)",
     'Lost track of the download. Run cogpu --status in a terminal to see whether a GPU is billing.'),
    (r"^(等了 10 分钟仍没连上云盘|云盘连接失败)",
     'Google Drive did not connect. Allow access when asked, or run cogpu web without --drive.'),
    (r"^云盘里的模型文件已损坏",
     'The model files in Google Drive are damaged. Delete this model from the cogpu folder in Google Drive, or run without --drive.'),
    (r"^下载的模型文件不完整",
     'The downloaded model files are incomplete. Try again.'),
    (r"^准备模型超过 40 分钟",
     'Preparing the model took more than 40 minutes, so cogpu stopped.'),
    (r"^(SSH 连接失败|本机暂时连不上这台机器)",
     'Could not connect to the GPU, so no chat was opened.'),
    (r"^已取消",
     'Cancelled.'),
    (r"^请先选一张显卡",
     'Pick a GPU first.'),
    (r"^还没确认关机",
     'The GPU is not confirmed off yet. Turn it off again.'),
    (r"^OpenCode 没有按预期回应",
     'OpenCode did not answer as expected. Turn the GPU off, run opencode upgrade --major, then try again.'),
    (r"^聊天页没有打开",
     'The chat page did not open. Start chatting again.'),
    (r"^没有成功",
     'That did not work. Try again.'),
    (r"^OpenCode 意外退出",
     'OpenCode stopped unexpectedly. The GPU stays on for 15 minutes. Start again or turn it off.'),
    (r"^30 分钟没有聊天",
     'Turned off after 30 minutes without a chat.'),
    )]
CHINESE = re.compile("[\u4e00-\u9fff]")


def english(text):
    """Translate one message. Text without a translation comes back unchanged."""
    for pattern, reply in ENGLISH:
        found = pattern.match(text)
        if found:
            return found.expand(reply)
    return text


def both(text):
    """One message in each language, for the page. It never shows Chinese to an English reader."""
    shown = english(text)
    return {"zh": text, "en": "That did not work. The terminal that runs cogpu web may show why." if CHINESE.search(shown) else shown}
