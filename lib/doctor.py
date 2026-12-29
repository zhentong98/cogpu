"""Check, install and sign in to what cogpu needs. Never requests a GPU."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import agents
from agents import WINDOWS
from words import agree, say

LOCAL = Path.home()/".local"
UV = "https://astral.sh/uv/install.sh"
FIX = {
    "colab": "https://github.com/googlecolab/google-colab-cli",
    **{name: agent.install for name, agent in agents.AGENTS.items()},
    "ssh": "Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0  (PowerShell, administrator)" if WINDOWS else "sudo apt install openssh-client",
}
FIX["ssh-keygen"] = FIX["ssh"]
FIX["opencode"] = "npm.cmd install -g @opencode/cli" if WINDOWS else "npm install -g @opencode/cli"


def check_python():
    if sys.version_info < (3, 10):
        raise RuntimeError(say(f"cogpu 需要 Python 3.10 以上版本，现在是 {sys.version.split()[0]}。请从 https://www.python.org/downloads/ 安装。没有申请显卡。",
                               f"cogpu needs Python 3.10 or later, and this is {sys.version.split()[0]}. "
                               "Install it from https://www.python.org/downloads/. No GPU requested."))


def installed():
    return [name for name in agents.AGENTS if agents.find(name)]


def needed(chat):
    return ["colab", *chat, "ssh", "ssh-keygen"] if chat else ["colab"]


def check(chat=(), verbose=False):
    """Name every missing tool. Chatting needs the given agents and SSH, managing a GPU only colab."""
    if chat:  # Any version can still turn a GPU off.
        check_python()
    missing = []
    for name in needed(chat):
        path = agents.find(name)
        if not path:
            missing.append(f"{name}: {FIX[name]}")
        elif verbose:
            print(f"[OK] {name}: {path}")
    if missing:
        helps = not agents.find("colab") or not installed()  # setup installs these two and nothing else.
        raise RuntimeError(say("缺少这些工具：", "Missing tools:")+"\n  " + "\n  ".join(missing) + "\n" + (say(
            "请运行 cogpu setup，它会逐个询问后帮你安装。没有申请显卡。",
            "Run cogpu setup. It asks before it installs each one. No GPU requested.") if helps else say(
            "请按上面的方法安装，再试一次。没有申请显卡。",
            "Install them as shown above, then try again. No GPU requested.")))


def old_opencode():
    """Return the version of an OpenCode that cannot serve the control page."""
    path = agents.find("opencode")
    if not path:
        return None
    shown = subprocess.run([path, "--version"], capture_output=True, text=True, errors="replace",
                           stdin=subprocess.DEVNULL, timeout=30).stdout
    found = re.search(r"(\d+)\.\d+\.\d+", shown)
    return found[0] if found and int(found[1]) in (0, 1) and not found[0].startswith("0.0.0") else None


def signed_in():
    """Return None when Colab answers, or what it said."""
    try:
        shown = subprocess.run(["colab", "usage"], capture_output=True, text=True, errors="replace",
                               stdin=subprocess.DEVNULL, timeout=60)
    except subprocess.TimeoutExpired:
        return "timeout"
    return None if shown.returncode == 0 else shown.stdout+shown.stderr or "failed"


def login():
    """Let Google's CLI sign in here. It shows an address and asks for the code from that page."""
    check()
    if signed_in() is None:
        print(say("已经登录 Google。", "You are signed in to Google."))
        return 0
    if not sys.stdin.isatty():
        raise RuntimeError(say("还没有登录 Google，或连不上 Colab。请在终端运行 cogpu login。",
                               "You are not signed in to Google, or Colab cannot be reached. Run cogpu login in a terminal."))
    print(say("\n接下来登录 Google。用浏览器打开下面的网址，同意后把页面上的代码粘贴回来。\n"
              "第一次用 Colab 的账号，请先在浏览器打开一次 https://colab.research.google.com 并接受条款。",
              "\nNext, sign in to Google. Open the address below in a browser, agree, and paste the code from that page here.\n"
              "If this account is new to Colab, first open https://colab.research.google.com once and accept the terms."),
          file=sys.stderr)
    subprocess.call(["colab", "usage"])
    problem = signed_in()
    if problem and "keyring" in problem.lower():
        raise RuntimeError(say("这台电脑没有保存登录的地方（系统钥匙串），所以每次都会要求重新登录。请运行 cogpu setup。",
                               "This computer has no keyring to store the sign-in, so Google asks again every time. Run cogpu setup."))
    if problem:
        raise RuntimeError(say("还没有登录成功。请检查网络，再运行 cogpu login。",
                               "The sign-in did not work. Check your network, then run cogpu login again."))
    return 0


def run(*command):
    if subprocess.call(command):
        raise RuntimeError(say("安装没有成功，原因见上面的输出。没有申请显卡。",
                               "The installation failed. See the output above. No GPU requested."))


def uv():
    path = shutil.which("uv") or LOCAL/"bin/uv"
    if not Path(path).exists():
        fetch = "curl -LsSf" if shutil.which("curl") else "wget -qO-"
        run("sh", "-c", f"set -e; script=$({fetch} {UV}); printf '%s\\n' \"$script\" | UV_NO_MODIFY_PATH=1 sh")
    return str(path)


def install_colab():
    if not WINDOWS:
        if agree(say("安装 Google 的 Colab 命令行工具？会用 uv 装到你的用户文件夹，没有 uv 会先装 uv。",
                     "Install Google's Colab CLI? It goes into your home folder with uv, which is installed first if missing.")):
            run(uv(), "tool", "install", "--python", "3.13", "google-colab-cli")
        return
    if sys.version_info < (3, 12):
        raise RuntimeError(say("Colab 命令行工具需要 Python 3.13。请先运行 winget install Python.Python.3.13，再运行 cogpu setup。",
                               "The Colab CLI needs Python 3.13. Run winget install Python.Python.3.13, then cogpu setup again."))
    root = Path.home()/"AppData/Local/cogpu/venv"
    python = root/"Scripts/python.exe"
    if agree(say(f"安装 Google 的 Colab 命令行工具到 {root}？", f"Install Google's Colab CLI in {root}?")):
        if not python.exists():
            run(sys.executable, "-m", "venv", str(root))
        run(str(python), "-m", "pip", "install", "google-colab-cli")
        os.environ["PATH"] = str(python.parent) + os.pathsep + os.environ["PATH"]


def install_opencode():
    npm = shutil.which("npm.cmd" if WINDOWS else "npm")
    if not npm:
        raise RuntimeError(say("安装 OpenCode 需要 Node.js：https://nodejs.org", "Installing OpenCode needs Node.js: https://nodejs.org"))
    # A Linux package manager owns npm's usual folder, so writing there would need sudo.
    run(npm, "install", "--global", *([] if WINDOWS else ["--prefix", str(LOCAL)]), "@opencode/cli")


def keep_login():
    """Without a keyring, Google's CLI forgets the sign-in after every command."""
    tool = agents.find("colab")
    if not sys.platform.startswith("linux") or not tool:
        return
    python = Path(tool).resolve().with_name("python3")
    probe = "import keyring, sys; sys.exit('fail' in type(keyring.get_keyring()).__module__)"
    if not python.exists() or subprocess.call([str(python), "-c", probe], stderr=subprocess.DEVNULL) == 0:
        return
    if agree(say("这台电脑没有系统钥匙串，Google 登录无法保存。改为存到只有你能读取、但没有加密的文件里？",
                 "This computer has no keyring, so the Google sign-in cannot be saved. "
                 "Save it in a file instead? Only your user can read it, but it is not encrypted.")):
        run(uv(), "tool", "install", "--python", "3.13", "--force", "--with", "keyrings.alt", "google-colab-cli")


def setup(chat=()):
    """Install only what is missing, and ask before each step."""
    if not sys.stdin.isatty():
        raise RuntimeError(say("请在终端窗口里直接运行 cogpu setup。", "Run cogpu setup in an interactive terminal."))
    check_python()
    if not agents.find("colab"):
        install_colab()
    chat = chat or installed()[:1] or ["opencode"]
    if "opencode" in chat:
        old = old_opencode()
        if not agents.find("opencode"):
            if agree(say("安装 OpenCode？控制页用它来聊天。", "Install OpenCode? The control page uses it to chat.")):
                install_opencode()
        elif old and agree(say(f"把 OpenCode {old} 升级到第 2 版？控制页需要它。",
                               f"Upgrade OpenCode {old} to version 2? The control page needs it.")):
            run(agents.find("opencode"), "upgrade", "--major")
    check(chat)
    keep_login()
    return login()


def ready(chat):
    """Before the control page opens, settle everything that it could not explain itself."""
    if any(not agents.find(name) for name in needed(chat)) and sys.stdin.isatty():
        return setup(chat)
    check(chat)
    old = old_opencode()
    if old:
        if sys.stdin.isatty():
            setup(chat)
            old = old_opencode()
        if old:
            raise RuntimeError(say(f"OpenCode {old} 太旧。请运行 opencode upgrade --major，再试一次。没有申请显卡。",
                                   f"OpenCode {old} is too old. Run opencode upgrade --major, then try again. No GPU requested."))
    return login() if signed_in() else 0


def doctor():
    print(f"Python {sys.version.split()[0]}: {sys.executable}")
    found = installed() or ["opencode"]
    check(found, verbose=True)
    for args in (["colab", "ssh", "--help"], *([agents.find(name), "--version"] for name in found), ["ssh", "-V"]):
        proc = subprocess.run(args, capture_output=True, text=True, errors="replace",
                              stdin=subprocess.DEVNULL, timeout=30)
        if proc.returncode:
            raise RuntimeError(say(f"无法运行 {' '.join(args)}。请检查安装和权限。",
                                   f"Cannot run {' '.join(args)}. Check the installation and permissions."))
        if args[0] == "colab" and not all(flag in proc.stdout + proc.stderr for flag in ("--proxy-mode", "--identity")):
            raise RuntimeError(say("google-colab-cli 太旧，请更新它。SSH 需要 --proxy-mode 和 --identity。",
                                   "Update google-colab-cli. SSH needs --proxy-mode and --identity."))
    old = old_opencode()
    if old:
        print(say(f"注意：OpenCode {old} 不能用于 cogpu web。请运行 opencode upgrade --major。",
                  f"Note: OpenCode {old} does not work with cogpu web. Run opencode upgrade --major."))
    print(say("本机检查通过。请运行 cogpu login 检查 Google 登录。没有申请显卡。",
              "Local checks passed. Run cogpu login to check the Google sign-in. No GPU requested."))
