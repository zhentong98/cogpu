#!/usr/bin/env python3
"""Install cogpu and drive it like a user, without Google, a GPU or your settings.

  verify.py doctor                      Read-only check of this machine
  verify.py run [FEATURE ...]           Drive features here, all by default
  verify.py linux [IMAGE ...]           Same features in fresh containers
Options: --evidence DIR, --jobs N (default 3)
"""
import argparse
import http.client
from concurrent.futures import ThreadPoolExecutor
import json
import os
import pty
from pathlib import Path
import re
import select
import shlex
import shutil
import signal
import socket
import subprocess as sp
import sys
import tarfile
import tempfile
import time
import urllib.request

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
IMAGES = ("ubuntu:24.04", "debian:12")
SYSTEM = "/usr/bin:/bin:/usr/sbin:/sbin"
LIMIT = 90
MAC = sys.platform == "darwin"


class Box:
    """One disposable user: own HOME, own PATH, own fake Colab account."""

    def __init__(self, feature, name, work, evidence, prefix=None, fakes=("colab", "ssh", "claude")):
        self.name, self.evidence, self.count = name, evidence / feature, 0
        self.root = work / feature / name
        self.home, self.fake = self.root / "home", self.root / "fake"
        tools = self.root / "tools"
        for folder in (self.home, self.fake, tools, self.evidence):
            folder.mkdir(parents=True, exist_ok=True)
        npm = Path(shutil.which("npm")).resolve()
        for tool, command in (("python3", [sys.executable]), ("node", [shutil.which("node")]),
                              ("npm", [shutil.which("node"), str(npm)])):
            quoted = " ".join(f"'{part}'" for part in command)
            (tools / tool).write_text(f'#!/bin/bash\nexec {quoted} "$@"\n')
            (tools / tool).chmod(0o755)
        for tool in fakes:
            shutil.copy2(HERE / "fakes" / tool, tools)
        self.prefix = prefix or self.root / "prefix"
        self.path = f"{self.prefix}/bin:{tools}:{SYSTEM}"
        found = shutil.which("colab", path=self.path)
        if found and Path(found).parent != tools:
            raise SystemExit(f"Refusing to run: the real Colab CLI is reachable at {found}")
        self.env = dict(HOME=str(self.home), PATH=self.path, COGPU_FAKE=str(self.fake), TERM="xterm",
                        LANG="C.UTF-8", COGPU_LANGUAGE="zh", PYTHONUTF8="1", PYTHONPATH=str(HERE / "fakes"), PYTHONDONTWRITEBYTECODE="1", COGPU_BROWSER="no", SHELL="/bin/zsh" if MAC else "/bin/bash",
                        npm_config_prefix=str(self.prefix), npm_config_cache=str(self.root / "cache"))

    def save(self, label, command, code, out, err=""):
        self.count += 1
        path = self.evidence / f"{self.name}-{self.count:02d}-{label}.txt"
        path.write_text(f"$ {command}\nexit: {code}\n--- stdout\n{out}\n--- stderr\n{err}\n")

    def run(self, *command, label=None, cwd=None, **env):
        try:
            result = sp.run(command, env={**self.env, **env}, cwd=cwd or self.home, stdin=sp.DEVNULL,
                            capture_output=True, text=True, errors="replace", timeout=LIMIT)
            code, out, err = result.returncode, result.stdout, result.stderr
        except sp.TimeoutExpired as exc:
            code, out, err = "timeout", str(exc.stdout or ""), str(exc.stderr or "")
        self.save(label or Path(command[0]).name, " ".join(command), code, out, err)
        return code, out, out + err

    def cogpu(self, *args, label=None, **env):
        return self.run("cogpu", *args, label=label or "-".join(args[:2]).strip("-") or "cogpu", **env)

    def start(self, *args, **env):
        self.logs = (self.root / "background.log").open("w")
        return sp.Popen(["cogpu", *args], env={**self.env, **env}, cwd=self.home, stdin=sp.DEVNULL,
                        stdout=self.logs, stderr=self.logs)

    def events(self, op=None):
        path = self.fake / "events.jsonl"
        items = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [item for item in items if op is None or item["op"] == op]

    def cards(self):
        return sorted(card.name[5:] for card in self.fake.glob("card-*"))

    def card(self, name, gpu):
        (self.fake / ("card-" + name)).write_text(gpu)

    def fault(self, name, *plan):
        (self.fake / ("fault-" + name)).write_text("\n".join(plan))

    def owners(self):
        return [int(path.read_text()) for path in (self.home / ".local/share/cogpu").rglob("hub-*/pid")]

    def finish(self):
        """Stop only processes this box started, then keep its event log."""
        for pid in self.owners():
            args = sp.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True).stdout
            if str(self.root.parents[1]) in args:
                try:
                    os.killpg(pid, signal.SIGTERM)
                    wait(lambda: not alive(pid), 15)
                except ProcessLookupError:
                    pass
        events = self.fake / "events.jsonl"
        if events.exists():
            shutil.copy2(events, self.evidence / f"{self.name}-events.jsonl")
        for folder in {Path(item["folder"]) for item in self.events("ssh")}:
            if folder.exists():
                print(f"note: {folder} was left behind by {self.name}")


class Terminal:
    """An interactive shell in a pseudo-terminal. Ctrl+C and closing the window behave as they do for a user."""

    PROMPT = re.compile(r"READY (\d+)> ")

    def __init__(self, box, *args):
        self.box, self.command, self.text = box, shlex.join(["cogpu", *args]), ""
        self.pid, self.fd = pty.fork()
        if not self.pid:
            os.chdir(box.home)
            os.execve("/bin/bash", ["bash", "--noprofile", "--norc", "-i"], {**box.env, "PS1": "READY $?> "})
        self.until(lambda: self.PROMPT.search(self.text))
        self.mark = len(self.text)
        self.send(self.command + "\n")

    def read(self, seconds=.1):
        if self.fd is not None and select.select([self.fd], [], [], seconds)[0]:
            try:
                self.text += os.read(self.fd, 65536).decode("utf8", "replace")
            except OSError:
                pass

    def until(self, ready, seconds=40):
        end = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > end:
                return False
            self.read()
        return True

    def send(self, text, then=None):
        """Type text. With then, wait until that text appears in new output."""
        seen = len(self.text)
        os.write(self.fd, text.encode())
        return then is None or self.until(lambda: then in self.text[seen:])

    def prompt(self):
        """Exit code shown by the shell once the command gives the prompt back."""
        found = self.PROMPT.search(self.text, self.mark)
        return int(found[1]) if found else None

    def close(self):
        """Close the window."""
        os.close(self.fd)
        self.fd = None

    def finish(self, seconds=40):
        code = self.prompt() if self.fd is not None and self.until(lambda: self.prompt() is not None, seconds) else None
        self.box.save("terminal", self.command, "window closed" if self.fd is None else code, self.text)
        if self.fd is not None:
            self.close()
        if not wait(lambda: os.waitpid(self.pid, os.WNOHANG)[0], 10):
            os.kill(self.pid, signal.SIGKILL)
            os.waitpid(self.pid, 0)
        return code


def wait(ready, seconds=40):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if ready():
            return True
        time.sleep(.1)
    return bool(ready())


def alive(pid):
    state = sp.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


def claude_calls(text):
    return [json.loads(line[7:]) for line in text.splitlines() if line.startswith("CLAUDE ")]


def copy_repo(target):
    """Copy the working tree, uncommitted changes included. Containers have no Git and hold only listed files."""
    if (REPO / ".git").exists():
        listed = sp.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=REPO,
                        capture_output=True, text=True, check=True).stdout.split("\0")[:-1]
    else:
        listed = [str(path.relative_to(REPO)) for path in REPO.rglob("*") if path.is_file()]
    for name in listed:
        if (REPO / name).is_file():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / name, target / name)


# Features. Each yields (check id, passed, what a user would notice).

def install(new):
    version = json.loads((REPO / "package.json").read_text())["version"]
    box = new("npm", own_prefix=True)
    package = next(box.root.parents[1].glob("*.tgz"))
    code, _, text = box.run("npm", "install", "-g", "--offline", "--no-audit", "--no-fund", str(package), label="npm-install")
    _, shown, _ = box.cogpu("--version")
    yield "npm-install", code == 0 and shown.strip() == "cogpu " + version, f"installed, reports {shown.strip()!r}"
    box.cogpu("config", "wait", "90")
    box.run("npm", "uninstall", "-g", "@chentong98/cogpu", label="npm-uninstall")
    kept = (box.home / ".local/share/cogpu/settings.json").exists()
    yield "npm-uninstall", not (box.prefix / "bin/cogpu").exists() and kept, "command removed, preferences kept"
    yield "install-no-gpu", not box.events(), "installing never contacts Colab"

    box = new("source", own_prefix=True)
    checkout = box.home / "SSD with spaces/cogpu"
    copy_repo(checkout)
    code, _, _ = box.run("./install.sh", cwd=checkout)
    _, shown, _ = box.run(str(box.home / "bin/cogpu"), "--version", label="source-version")
    yield "source-install", code == 0 and shown.strip() == "cogpu " + version, f"reports {shown.strip()!r}"
    box.run("./install.sh", cwd=checkout, label="install-again")
    lines = sum(p.read_text().count("# cogpu") for p in box.home.glob(".*rc"))
    yield "source-reinstall", lines == 1, f"{lines} PATH line after two installs"
    shell = ["/bin/zsh", "-ic"] if MAC else ["/bin/bash", "-ic"]
    code, found, _ = box.run(*shell, "command -v cogpu", label="new-terminal")
    yield "source-new-terminal", code == 0 and "cogpu" in found, "a new terminal window finds cogpu"


def first_run(new):
    box = new("bare", fakes=())
    results = [box.cogpu(*args) for args in (["--help"], ["--gpu"], ["config"], ["--version"])]
    yield "help-local", all(code == 0 for code, *_ in results), "help, GPU list, config and version need no dependencies"
    code, _, text = box.cogpu("doctor")
    yield "doctor-missing", code == 1 and all(s in text for s in ("colab:", "opencode:", "cogpu setup", "没有申请显卡")), "names each missing tool"

    box = new("no-claude", fakes=("colab", "ssh"))
    code, _, text = box.cogpu("--gpu", "L4")
    yield "chat-blocked", code == 1 and "claude:" in text and not box.events("new"), "no GPU requested while Claude Code is missing"

    box = new("ready")
    code, _, text = box.cogpu("doctor")
    yield "doctor-ready", code == 0 and "本机检查通过" in text, "passes with every tool present"
    code, _, text = box.cogpu("stauts")
    yield "typo", code == 1 and "未知命令" in text, "a misspelled command is refused"
    code, _, text = box.cogpu("status")
    yield "status-empty", code == 0 and "off" in text, "status works with no GPU"
    yield "local-commands-no-gpu", not box.events("new"), "none of these requested a GPU"


def chat(new):
    box = new("single")
    code, out, text = box.cogpu("--gpu", "L4", "--", "-p", "two words & more", label="first-chat")
    calls = claude_calls(out)
    model = "qwen4:35b-a3b"
    yield "chat-start", code == 0 and len(calls) == 1 and calls[0]["args"] == ["--model", model, "-p", "two words & more"], "Claude opens with the exact arguments"
    yield "chat-reply", bool(calls) and calls[0]["reply"] == {"reply": "pong", "asked": model}, "a message travels through the forwarded port"
    yield "chat-park", len(box.events("park")) == 1 and not box.events("stop") and box.cards() == ["cogpu-l4"], "exit starts the 15 minute timer and keeps the GPU"
    code, out, _ = box.cogpu("--gpu", "L4", "--", "-p", "again", label="second-chat")
    yield "chat-reuse", code == 0 and len(box.events("new")) == 1 and len(box.events("resume")) == 1, "reconnecting reuses the GPU and cancels the timer"

    box.fault("poll", "CC_SWAP=" + model)
    terminal = Terminal(box, "--gpu", "L4", "--atomic")
    asked = terminal.until(lambda: "5 秒后换成" in terminal.text)
    terminal.send("\x03")
    code = terminal.finish()
    yield "chat-change-model-cancel", asked and code != 0 and box.cards() == ["cogpu-l4"] and len(box.events("resume")) == 1 \
        and len(box.events("park")) == 2 and not box.events("stop"), "Ctrl+C within 5 seconds keeps the old model and its timer"
    box.fault("poll", "CC_SWAP=" + model)
    code, out, text = box.cogpu("--gpu", "L4", "--atomic", "--", "-p", "hi", label="change-model")
    calls = claude_calls(out)
    yield "chat-change-model", code == 0 and "不用重新等卡" in text and calls[0]["args"][:2] == ["--model", "qwen4-atomic"] \
        and [len(box.events(op)) for op in ("new", "resume", "park", "stop")] == [1, 2, 3, 0], "another model runs on the same GPU"
    box.fault("poll", "CC_SWAP=qwen4-atomic", "CC_ERROR=broken")
    code, _, text = box.cogpu("--gpu", "L4", label="change-model-fails")
    yield "chat-change-model-fails", code == 1 and "broken" in text and not box.cards(), "a failed change releases the GPU"

    box = new("agents", fakes=("colab", "ssh", "opencode", "codex"))
    for agent, given in (("opencode", ["run", "hi"]), ("codex", ["exec", "hi"])):
        code, out, _ = box.cogpu(agent, "--gpu", "L4", "--", *given, label=agent)
        calls = [json.loads(line[6:]) for line in out.splitlines() if line.startswith("AGENT ")]
        yield f"chat-{agent}", code == 0 and len(calls) == 1 and calls[0]["reply"] == {"reply": "pong", "asked": model} \
            and [arg for arg in calls[0]["args"] if arg in given] == given, f"{agent} chats through the same port without Claude Code"
    code, _, text = box.cogpu("doctor")
    yield "doctor-agents", code == 0 and "codex:" in text and "opencode:" in text, "passes without Claude Code when another agent is installed"


def more_chats(new):
    box = new("no-ps")
    without_ps(box)
    code, _, _ = box.cogpu("--gpu", "L4", "--", "-p", "hi", label="no-ps")
    yield "chat-without-ps", not shutil.which("ps", path=box.env["PATH"]) and code == 0, "chats on a system without ps"

    box = new("english")
    box.fault("new", "HTTP 503 Service Unavailable")
    commands = (["--help"], ["--gpu"], ["config"], ["doctor"], ["stauts"], ["check", "not-a-name"], ["--gpu", "A100", "--", "-p", "hi"],
                ["--gpu", "L4", "--", "-p", "hi"], ["status"], ["--monitor", "--once"], ["--stop"])
    said = [box.cogpu(*command, COGPU_LANGUAGE="en")[2] for command in commands]
    mixed = [line for text in said for line in text.splitlines() if re.search("[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]", line)]
    yield "english-only", all(said) and not mixed and len(box.events("launch")) == 1 and not box.cards(), f"no Chinese for an English user, from help to shutdown {mixed or ''}"

    box = new("named-model")
    spec = {"model": "Org/Some-GGUF:Q8_0", "repo": "Org/Some-GGUF", "size": 30e9, "files": {},
            "revision": "0" * 40, "weights": ["model.gguf"], "projector": None}
    saved = box.home / ".local/share/cogpu/models"
    saved.mkdir(parents=True)
    for name in ("org--some-gguf", "org--some-gguf--q8_0"):  # What cogpu check leaves behind
        (saved / (name + ".json")).write_text(json.dumps(spec))
    code, _, text = box.cogpu("--model", "org/some-gguf", "--gpu", "L4", label="too-big")
    yield "model-too-big", code == 1 and "装不下" in text and not box.events(), "a model that cannot fit is refused before Colab is contacted"
    code, out, text = box.cogpu("--model", "org/some-gguf", "--", "-p", "hi", label="named-model")
    calls, launched = claude_calls(out), box.events("launch")
    yield "model-named", code == 0 and "未经测试" in text and [card["gpu"] for card in box.events("new")] == ["A100"] \
        and launched[0]["spec"] == spec and calls[0]["args"][:2] == ["--model", spec["model"]], "a named model is marked untested, gets a GPU it fits and reaches the machine"
    code, _, text = box.cogpu("check", "not-a-name", label="check-invalid")
    yield "check-invalid", code == 1 and "作者/模型" in text, "cogpu check explains how to write a name"

    box = new("drive")
    box.fault("poll", "CC_MOUNT")
    terminal = Terminal(box, "--gpu", "L4", "--drive", "--", "-p", "hi")
    asked = terminal.until(lambda: "按一次回车" in terminal.text and box.events("drivemount"))
    early = box.events("enter")
    terminal.send("\n")
    code = terminal.finish()
    typed = [event["line"] for event in box.events("enter")]
    yield "drive-enter", asked and not early and typed == ["\n"] and code == 0, f"Enter in the window answers the Drive prompt (received {typed})"

    box = new("shared")
    first = box.start("--gpu", "L4", COGPU_FAKE_WINDOW="one")
    second = None
    try:
        opened = wait(lambda: (box.fake / "open-one").exists())
        second = box.start("--gpu", "L4", COGPU_FAKE_WINDOW="two")
        opened = opened and wait(lambda: (box.fake / "open-two").exists())
        (box.fake / "close-one").touch()
        done = wait(lambda: first.poll() is not None)
        early = len(box.events("park"))
        (box.fake / "close-two").touch()
        done = done and wait(lambda: second.poll() is not None)
        good = opened and done and early == 0
        yield "chat-shared", good and [len(box.events(op)) for op in ("new", "ssh", "park")] == [1, 1, 1], "two windows share one GPU, the timer starts after the last"
    finally:
        for name in ("one", "two"):
            (box.fake / f"close-{name}").touch()
        for process in filter(None, (first, second)):
            if not wait(lambda: process.poll() is not None):
                process.kill()


def waiting(new):
    busy = "HTTP 503 Service Unavailable"
    box = new("retry")
    box.fault("new", busy, busy)
    code, _, _ = box.cogpu("--wait", "--", "-p", "hi", label="wait")
    order = [item["gpu"] for item in box.events("new")]
    yield "wait-retry", code == 0 and order == ["A100", "L4", "A100"] and [p["seconds"] for p in box.events("pause")] == [60], f"tried {order}"

    box = new("other-card")
    (box.fake/"assign").write_text("T4")
    code, _, text = box.cogpu("--wait", "--", "-p", "hi", label="other-card")
    yield "wait-other-card", code and "不是 A100 或 L4" in text and not box.cards() and not box.events("launch"), "a T4 that nobody asked for is released"

    for name, action in (("cancel", "Ctrl+C"), ("close-window", "closing the terminal")):
        box = new(name)
        box.fault("new", busy)
        terminal = Terminal(box, "--gpu", "A100", "--wait")
        paused = terminal.until(lambda: box.events("pause"))
        owners = box.owners()
        terminal.send("\x03") if name == "cancel" else terminal.close()
        stopped = wait(lambda: terminal.read() or not any(map(alive, owners)), 15)
        time.sleep(4)
        terminal.finish()
        requests = len(box.events("new"))
        yield "wait-" + name, bool(paused and owners and stopped) and requests == 1 and not box.cards(), f"{action} ends the request and leaves no GPU ({requests} request)"

    lost = "[colab] Allocation request for A100 timed out."
    box = new("cancel-lost")
    box.fault("new", lost)
    box.env["COGPU_FAKE_SLOW"] = "4"
    terminal = Terminal(box, "--gpu", "A100", "--", "-p", "hi")
    asked = terminal.until(lambda: box.events("new"))
    time.sleep(1)
    terminal.send("\x03")
    code = terminal.finish()
    yield "cancel-lost-answer", asked and code and box.cards() == ["lost"] and "colab stop -s" in terminal.text, "Ctrl+C during a request names the GPU that Google turned on anyway"
    box = new("lost-check")
    box.fault("new", lost)
    box.fault("sessions", "ok", "ok", "Connection error")
    code, _, text = box.cogpu("--gpu", "A100", "--", "-p", "hi", label="lost-check")
    yield "lost-answer-unchecked", code == 1 and box.cards() == ["lost"] and "核对是否有显卡正在计费" in text, "a request that cogpu could not check ends with a warning about billing"

    for name in ("cancel-setup", "cancel-setup-close"):
        box = new(name)
        box.fault("poll", *["CC_PROGRESS=正在下载模型|10% 1.0/10.0 GB"] * 99)
        terminal = Terminal(box, "--gpu", "L4")
        loading = terminal.until(lambda: "10%" in terminal.text) and box.cards() == ["cogpu-l4"]
        terminal.send("\x03")
        terminal.until(lambda: terminal.prompt() is not None)
        left = box.cards()
        if name == "cancel-setup-close":
            terminal.close()
        released = wait(lambda: terminal.read() or not box.cards(), 30)
        wait(lambda: terminal.read() or not any(map(alive, box.owners())), 15)
        terminal.finish()
        if name == "cancel-setup":
            yield name, loading and released, "Ctrl+C during the model download releases the GPU"
            yield "cancel-setup-prompt", loading and not left, f"the prompt returns only after the GPU is released (still billing at the prompt: {left})"
        else:
            yield name, loading and released, "closing the window right after Ctrl+C still releases the GPU"

    box = new("client-gone")
    box.fault("new", busy)
    client = box.start("--gpu", "A100", "--wait")
    wait(lambda: box.events("pause"))
    client.send_signal(signal.SIGHUP)
    client.wait(20)
    time.sleep(6)
    yield "wait-client-gone", not box.cards() and len(box.events("new")) == 1, f"no request after a client without a terminal is gone ({len(box.events('new'))} requests, GPUs {box.cards()})"

    box = new("network-blip")
    box.fault("new", busy)
    box.fault("status", "ok", "Connection reset by peer")
    code, _, text = box.cogpu("--gpu", "A100", "--wait", "--", "-p", "hi", label="wait-blip")
    yield "wait-network-blip", code == 0, "one failed status check does not end an hour of waiting"


def settings(new):
    box = new("menu")
    terminal = Terminal(box, "settings")
    terminal.until(lambda: "选择 >" in terminal.text)
    terminal.send("1\n", "[2] atomic")
    terminal.send("2\n", "选择 >")
    terminal.send("s\n")
    code = terminal.finish()
    _, shown, _ = box.cogpu("config")
    yield "menu-save", code == 0 and "AtomicChat" in shown, "the saved model shows in config"
    terminal = Terminal(box, "settings")
    terminal.until(lambda: "选择 >" in terminal.text)
    terminal.send("1\n", "[1] normal")
    terminal.send("1\n", "选择 >")
    terminal.send("q\n")
    terminal.finish()
    yield "menu-discard", "AtomicChat" in box.cogpu("config")[1], "Q discards the draft"
    terminal = Terminal(box, "settings")
    terminal.until(lambda: "选择 >" in terminal.text)
    terminal.send("3\n", "[2] on")
    terminal.send("2\n", "选择 >")
    terminal.send("s\n", "输入 YOLO")
    terminal.send("no\n", "选择 >")
    terminal.send("q\n")
    terminal.finish()
    yield "yolo-confirm", "YOLO" in terminal.text and '"bypass": "off"' in (box.home / ".local/share/cogpu/settings.json").read_text(), "YOLO stays off without typing YOLO"
    bad = [box.cogpu("config", *pair)[0] for pair in (("model", "bad"), ("context", "512k"), ("wait", "0"))]
    yield "config-invalid", all(code == 1 for code in bad), "invalid values are refused"
    yield "settings-no-gpu", not box.events(), "settings never contact Colab"
    code, out, _ = box.cogpu("--gpu", "A100", "--", "-p", "hi", label="chat-with-default")
    yield "settings-apply", code == 0 and [e["model"] for e in box.events("launch")] == ["qwen4-atomic"], "the next chat uses the saved model"


def without_ps(box):
    """Hide ps, which small Linux images do not have."""
    tools = box.root / "no-ps"
    tools.mkdir()
    for folder in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"):
        for tool in Path(folder).iterdir():
            if tool.name != "ps" and not (tools / tool.name).is_symlink():
                (tools / tool.name).symlink_to(tool)
    system = {"/usr/bin", "/bin", "/usr/sbin", "/sbin"}
    box.env["PATH"] = os.pathsep.join([*(part for part in box.env["PATH"].split(os.pathsep) if part not in system), str(tools)])


def stopping(new):
    box = new("several", fakes=("colab", "ssh"))
    for name, gpu in (("cogpu-a100", "A100"), ("cogpu-g4", "G4"), ("someone-else", "T4")):
        box.card(name, gpu)
    _, shown, _ = box.cogpu("status")
    yield "status-lists", "Hardware: A100" in shown and "Hardware: G4" in shown and "T4" not in shown, "lists managed GPUs only"
    code, _, _ = box.cogpu("--stop", label="stop-ambiguous")
    yield "stop-ambiguous", code == 1 and len(box.cards()) == 3, "refuses to guess between two GPUs"
    code, _, _ = box.cogpu("--stop", "--gpu", "G4", label="stop-one")
    yield "stop-one", code == 0 and box.cards() == ["cogpu-a100", "someone-else"], "stops only the named GPU, without Claude Code installed"
    box.card("cogpu-g4", "G4")
    code, _, _ = box.cogpu("--stop", "--all", label="stop-all")
    yield "stop-all", code == 0 and box.cards() == ["someone-else"], "leaves sessions cogpu does not own"

    box = new("blip")
    box.card("cogpu-l4", "L4")
    box.fault("status", "ok", "Connection reset by peer")
    code, _, _ = box.cogpu("--stop", label="stop-blip")
    yield "stop-network-blip", code == 0 and not box.cards(), "retries when a status check fails during shutdown"

    box = new("open-chat")
    client = box.start("--gpu", "L4", COGPU_FAKE_WINDOW="one")
    try:
        opened = wait(lambda: (box.fake / "open-one").exists())
        code, _, _ = box.cogpu("--stop", label="stop-open-chat")
        released = not box.cards()
        (box.fake / "close-one").touch()
        ended = wait(lambda: client.poll() is not None)
        yield "stop-open-chat", opened and code == 0 and released and ended and len(box.events("new")) == 1 and not box.cards(), "releases the GPU under an open chat and never requests another"
        said = (box.root / "background.log").read_text()
        yield "stop-open-chat-says-off", "不再计费" in said and "要继续用" not in said, "the chat window does not suggest that the GPU is still on"
    finally:
        (box.fake / "close-one").touch()
        if client.poll() is None:
            client.kill()


class Page:
    """The control page as a browser sees it."""

    def __init__(self, box, terminal=None):
        self.box = box
        if not terminal:
            self.client = box.start("web")

        def found():
            if terminal:
                terminal.read()
            return re.search(r"http://127\.0\.0\.1:(\d+)(/\?key=\S+)", terminal.text if terminal else (box.root / "background.log").read_text())
        wait(found)
        self.port, self.path = int(found()[1]), found()[2]
        self.cookie = self.ask("GET", self.path, Cookie="")[2].split(";")[0]

    def ask(self, method, path, body=None, **headers):
        client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            client.request(method, path, body and json.dumps(body), {
                "Cookie": getattr(self, "cookie", ""), "Origin": f"http://127.0.0.1:{self.port}", **headers})
            response = client.getresponse()
            return response.status, response.read().decode(), response.getheader("Set-Cookie", "")
        finally:
            client.close()

    def up(self):
        with socket.socket() as sock:
            return sock.connect_ex(("127.0.0.1", self.port)) == 0

    def state(self):
        return json.loads(self.ask("GET", "/state")[1])

    def reach(self, *phases):
        reached = wait(lambda: self.state()["phase"] in phases)
        self.box.save("state", " or ".join(phases), reached, json.dumps(self.state(), ensure_ascii=False, indent=1))
        return reached


SMALL = "ggml-org/gpt-oss-20b-GGUF:MXFP4"


def small_model(box):
    """Save the check of the model for a T4, so that nothing asks Hugging Face."""
    saved = box.home/".local/share/cogpu/models"
    saved.mkdir(parents=True, exist_ok=True)
    (saved/"ggml-org--gpt-oss-20b-gguf--mxfp4.json").write_text(json.dumps(
        {"model": SMALL, "repo": SMALL.split(":")[0], "size": 12.1e9, "files": {}, "revision": "rev", "weights": "w.gguf", "projector": None}))


def web(new):
    tools = ("colab", "ssh", "opencode")
    box = new("page", fakes=tools)
    small_model(box)
    page = Page(box)
    try:
        refused = [page.ask("GET", "/state", Cookie="")[0], page.ask("GET", "/?key=wrong", Cookie="")[0],
                   page.ask("GET", "/state", Host=f"evil.example:{page.port}")[0],
                   page.ask("POST", "/on", {"gpu": "A100"}, Origin="https://evil.example")[0]]
        yield "web-private", refused == [403] * 4 and not box.events("new"), "only the page with its key can read or switch anything"
        shown = page.ask("GET", "/")[1]
        yield "web-off", page.reach("off") and "<title>cogpu" in shown and page.state()["balance"] == 100, "opens with the GPU off and the balance shown, nothing requested"
        page.ask("POST", "/on", {"gpu": "L4"})
        ready = page.reach("ready")
        yield "web-on", ready and page.state()["card"] == "L4" and box.cards() == ["cogpu-l4"], "the switch gets the chosen GPU and prepares the model"
        chats = []
        for _ in range(2):
            _, body, cookie = page.ask("POST", "/chat", {})
            request = urllib.request.Request(json.loads(body).get("url", "http://127.0.0.1:1"), headers={"Cookie": cookie.split(";")[0]})
            chats.append(json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10)))
        yield "web-chat", chats[0]["reply"].get("reply") == "pong" and chats[0]["asks"] == {"*": "ask"} and chats[0]["chat"] == chats[1]["chat"], "the button signs in, opens one chat in the folder and returns to it later"
        page.ask("POST", "/off", {})
        yield "web-stop", page.reach("off") and not box.cards() and not box.events("park"), "turning off releases the GPU at once"

        box.fault("new", *["HTTP 503 Service Unavailable"] * 9)
        page.ask("POST", "/on", {"gpu": "A100"})
        waited = page.reach("waiting") and wait(lambda: box.events("pause"))
        page.ask("POST", "/off", {})
        off, asked = page.reach("off"), len(box.events("new"))
        time.sleep(4)
        yield "web-cancel", waited and off and not page.state()["error"]["zh"] and len(box.events("new")) == asked and not box.cards(), "cancelling a wait ends the requests"

        page.ask("POST", "/on", {"gpu": "T4"})
        ready = page.reach("ready")
        yield "web-t4", ready and page.state()["card"] == "T4" and box.events("launch")[-1]["model"] == SMALL, "a T4 runs the smaller model"
        page.ask("POST", "/off", {})
        page.reach("off")

        box.fault("new", "HTTP 503 Service Unavailable")
        page.ask("POST", "/on", {"gpu": "auto"})
        ready = page.reach("ready")
        yield "web-either", ready and page.state()["card"] == "L4" and box.events("launch")[-1]["model"] != SMALL, "without an A100 the page takes a free L4"
        page.ask("POST", "/off", {})
        page.reach("off")

        box.fault("new", "Backend rejected accelerator")
        page.ask("POST", "/on", {"gpu": "A100"})
        failed = wait(lambda: page.state()["error"]["zh"])
        yield "web-error", failed and page.reach("off") and "权限" in page.state()["error"]["zh"], "a refused request says why and the switch works again"

    finally:
        page.client.terminate()
        wait(lambda: page.client.poll() is not None)


def web_exit(new):
    for name, action in (("quit", "Ctrl+C"), ("close", "closing the terminal")):
        box = new(name, fakes=("colab", "ssh", "opencode"))
        terminal = Terminal(box, "web")
        page = Page(box, terminal)
        page.reach("off")
        page.ask("POST", "/on", {"gpu": "A100"})
        ready = page.reach("ready")
        terminal.send("\x03") if name == "quit" else terminal.close()
        parked = wait(lambda: (terminal.read(), box.events("park"))[1])
        gone = wait(lambda: (terminal.read(), not page.up())[1], 15)
        terminal.finish()
        yield "web-" + name, ready and parked and gone and box.cards() == ["cogpu-a100"] and not box.events("stop"), f"{action} ends the page and keeps the GPU for 15 minutes, as after a terminal chat"

    page = Page(box)
    try:
        kept = page.reach("kept")
        page.ask("POST", "/off", {})
        yield "web-kept", kept and page.reach("off") and not box.cards(), "a GPU left on earlier is shown and can be turned off"
    finally:
        page.client.terminate()
        wait(lambda: page.client.poll() is not None)


FEATURES = {"web": web, "web-exit": web_exit, "install": install, "first-run": first_run, "chat": chat, "more-chats": more_chats, "wait": waiting,
            "settings": settings, "stop": stopping}


def feature_worker(name, work, evidence):
    boxes, checks = [], []

    def new(label, own_prefix=False, **options):
        boxes.append(Box(name, label, work, evidence, None if own_prefix else work / "prefix", **options))
        return boxes[-1]

    try:
        for check, passed, detail in FEATURES[name](new):
            checks.append({"check": f"{name}/{check}", "passed": bool(passed), "detail": detail})
    except Exception as exc:
        checks.append({"check": f"{name}/harness", "passed": False, "detail": f"{type(exc).__name__}: {exc}"})
    finally:
        for box in boxes:
            box.finish()
        (evidence / name / "checks.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False))


def run(features, evidence, jobs):
    evidence.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="cogpu-verify-")).resolve()
    began = time.monotonic()
    try:
        source = work / "source"
        copy_repo(source)
        base = Box("setup", "package", work, evidence, work / "prefix")
        code, _, text = base.run("npm", "pack", "--silent", "--ignore-scripts", "--pack-destination", str(work), cwd=source, label="pack")
        if not code:
            code, _, text = base.run("npm", "install", "-g", "--offline", "--no-audit", "--no-fund",
                                     str(next(work.glob("*.tgz"))), label="install")
        if code:
            sys.exit(f"Cannot package cogpu:\n{text}")
        with ThreadPoolExecutor(jobs) as pool:
            logs = list(pool.map(lambda name: sp.run(
                [sys.executable, "-B", __file__, "_feature", name, "--work", str(work), "--evidence", str(evidence)],
                capture_output=True, text=True), features))
        checks = []
        for name, log in zip(features, logs):
            path = evidence / name / "checks.json"
            checks += json.loads(path.read_text()) if path.exists() else [
                {"check": f"{name}/harness", "passed": False, "detail": log.stderr[-400:]}]
            sys.stdout.write(log.stdout)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for item in checks:
        print(("PASS  " if item["passed"] else "FAIL  ") + f"{item['check']:32} {item['detail']}")
    failed = sum(not item["passed"] for item in checks)
    (evidence / "report.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False))
    print(f"{len(checks)-failed} passed, {failed} failed in {time.monotonic()-began:.0f}s. Evidence: {evidence}")
    return bool(failed)


def linux(images, features, evidence, jobs):
    evidence.mkdir(parents=True, exist_ok=True)

    def one(image):
        slug = image.replace(":", "-").replace("/", "-").replace(".", "-")
        out = evidence / slug
        out.mkdir()
        tag = f"cogpu-verify:{slug}"
        recipe = f"""FROM {image}
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \\
  nodejs npm python3 curl openssh-client procps ca-certificates >/dev/null
RUN useradd -m -s /bin/bash tester
"""
        built = sp.run(["docker", "build", "-q", "-t", tag, "-"], input=recipe, capture_output=True, text=True)
        if built.returncode:
            return f"== {image}\nFAIL  cannot build the image\n{built.stderr[-600:]}", 1
        with tempfile.TemporaryDirectory(prefix="cogpu-verify-src-") as folder:
            copy_repo(Path(folder) / "repo")
            with tarfile.open(out / "source.tar", "w") as archive:
                archive.add(Path(folder) / "repo", "repo")
        script = ("cd /home/tester && tar xf /out/source.tar && chown -R tester repo && su tester -c "
                  f"'python3 -B repo/{HERE.relative_to(REPO)}/verify.py run {' '.join(features)} "
                  f"--jobs {jobs} --evidence /tmp/evidence'; code=$?; cp -r /tmp/evidence/. /out/; exit $code")
        name = f"cogpu-verify-{slug}-{os.getpid()}"
        done = sp.run(["docker", "run", "--rm", "--init", "--name", name, "--cpus", "3", "--memory", "3g",
                       "--network", "none", "-v", f"{out}:/out", tag, "bash", "-c", script], capture_output=True, text=True)
        (out / "source.tar").unlink()
        return f"== {image}\n{done.stdout}{done.stderr}", done.returncode

    with ThreadPoolExecutor(len(images)) as pool:
        results = list(pool.map(one, images))
    print("\n".join(text for text, _ in results), f"\nEvidence: {evidence}", sep="")
    return any(code for _, code in results)


def doctor():
    ok = True
    for tool in ("node", "npm", "curl", "ssh-keygen", "ps"):
        path = shutil.which(tool)
        ok = ok and bool(path)
        print(f"{'ok  ' if path else 'MISS'} {tool}: {path}")
    new_enough = sys.version_info >= (3, 10)
    print(f"{'ok  ' if new_enough else 'MISS'} python {sys.version.split()[0]} (needs 3.10+)")
    docker = shutil.which("docker") and not sp.run(["docker", "info"], capture_output=True).returncode
    print(f"{'ok  ' if docker else 'info'} docker {'ready' if docker else 'unavailable, the linux command will not work'}")
    print(f"info version {json.loads((REPO/'package.json').read_text())['version']} at {REPO}")
    print(f"info load {os.getloadavg()[0]:.0f} on {os.cpu_count()} cores. Above about 5 per core, expect timeouts")
    active = Path.home() / ".local/share/cogpu"
    for pid in active.rglob("hub-*/pid"):
        args = sp.run(["ps", "-o", "args=", "-p", pid.read_text()], capture_output=True, text=True).stdout
        if "cogpu" in args:
            print(f"WARN a real cogpu session is running (PID {pid.read_text()}). Leave it alone and do not edit "
                  "bin/ or lib/ in the checkout it runs from")
    return not (ok and new_enough)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("doctor", "run", "linux", "_feature"))
    parser.add_argument("names", nargs="*")
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--feature", action="append", choices=FEATURES, help="limit the linux command")
    parser.add_argument("--work", type=Path, help=argparse.SUPPRESS)
    opt = parser.parse_args()
    if opt.command == "doctor":
        return doctor()
    if opt.command == "_feature":
        return feature_worker(opt.names[0], opt.work, opt.evidence)
    evidence = (opt.evidence or REPO / ".scratch/verify" / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}").resolve()
    if opt.command == "linux":
        return linux(opt.names or IMAGES, opt.feature or [], evidence, opt.jobs)
    unknown = set(opt.names) - set(FEATURES)
    if unknown:
        parser.error(f"unknown feature {', '.join(unknown)}. Choose from {', '.join(FEATURES)}")
    return run(opt.names or list(FEATURES), evidence, opt.jobs)


if __name__ == "__main__":
    sys.exit(main())
