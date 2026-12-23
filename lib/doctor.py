"""Check local dependencies without allocating a runtime or starting OAuth."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import agents
from agents import WINDOWS

FIX = {
    "colab": "uv tool install --python 3.13 google-colab-cli  (https://github.com/googlecolab/google-colab-cli)",
    **{name: agent.install for name, agent in agents.AGENTS.items()},
    "ssh": "Install OpenSSH Client",
    "ssh-keygen": "Install OpenSSH Client",
}


def installed():
    return [name for name in agents.AGENTS if agents.find(name)]


def check(chat=(), verbose=False):
    """Name every missing tool. Chatting needs the given agents and SSH, managing a GPU only colab."""
    missing = []
    for name in ["colab", *chat, "ssh", "ssh-keygen"] if chat else ["colab"]:
        path = agents.find(name)
        if not path:
            missing.append(f"{name}: {FIX[name]}")
        elif verbose:
            print(f"[OK] {name}: {path}")
    if missing:
        guide = "Run cogpu setup in PowerShell, or install manually. " if WINDOWS else ""
        raise RuntimeError("Missing tools / 缺少依赖:\n  " + "\n  ".join(missing) + "\n" + guide +
                           "\nRestart the terminal, then run cogpu doctor. No GPU requested.")


def setup():
    """Install only missing tools, after individual interactive confirmation."""
    if not sys.stdin.isatty():
        raise RuntimeError("Run cogpu setup in an interactive PowerShell window.")
    if not shutil.which("colab.exe"):
        if sys.version_info < (3, 12):
            raise RuntimeError("Install Python 3.13 for Colab CLI, then run cogpu setup again.")
        root = Path.home()/"AppData/Local/cogpu/venv"
        scripts = root/"Scripts"
        python = scripts/"python.exe"
        if input(f"Install google-colab-cli from PyPI in {root}? [y/N] ").lower() == "y":
            if not python.exists():
                subprocess.run([sys.executable, "-m", "venv", str(root)], check=True)
            subprocess.run([str(python), "-m", "pip", "install", "google-colab-cli"], check=True)
            os.environ["PATH"] = str(scripts) + os.pathsep + os.environ["PATH"]
    if not installed():
        if not shutil.which("winget.exe"):
            raise RuntimeError("Install Claude Code: https://code.claude.com/docs/en/setup")
        if input("Install Claude Code with winget (Anthropic.ClaudeCode)? [y/N] ").lower() == "y":
            subprocess.run(["winget.exe", "install", "--exact", "--id", "Anthropic.ClaudeCode"], check=True)
            if not shutil.which("claude.exe"):
                print("Restart PowerShell, then run cogpu doctor.")
                return
    doctor()


def doctor():
    print(f"Python {sys.version.split()[0]}: {sys.executable}")
    found = installed() or ["claude"]
    check(found, verbose=True)
    for args in (["colab", "ssh", "--help"], *([agents.find(name), "--version"] for name in found), ["ssh", "-V"]):
        proc = subprocess.run(args, capture_output=True, text=True, errors="replace",
                              stdin=subprocess.DEVNULL, timeout=30)
        if proc.returncode:
            raise RuntimeError(f"Cannot run {' '.join(args)}. Check the installation and permissions.")
        if args[0] == "colab" and not all(flag in proc.stdout + proc.stderr for flag in ("--proxy-mode", "--identity")):
            raise RuntimeError("Update google-colab-cli. SSH needs --proxy-mode and --identity.")
    login = "cogpu login" if WINDOWS else "colab usage"
    print(f"Local checks passed. Run {login} to check Google login. No GPU requested.")
