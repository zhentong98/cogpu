#!/usr/bin/env python3
"""Drive cogpu against a container that plays the Colab machine. No Google account and no GPU.

  verify_colab.py [CASE ...]    timer, lost-computer, reconnect, change-model, full-drive and dead-model, all by default
Options: --evidence DIR

The SSH client and server, cogpu's remote code, its gateway and both shutdown timers are real. The timers
run faster. Needs Docker.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time

from verify import HERE, REPO, Box, Terminal, alive, claude_calls, copy_repo, wait

DOCKER = shutil.which("docker")
IMAGE = "cogpu-verify:colab"


class Machine(Box):
    """A user whose Colab account is this computer's Docker."""

    def __init__(self, name, speed, work, evidence):
        super().__init__("user with 100% spaces", name, work, evidence, work / "prefix", fakes=("claude",))
        self.label = f"cogpu-verify-{os.getpid()}-{name}"
        shutil.copy2(HERE / "machine/colab", self.root / "tools")
        endpoint = sp.run([DOCKER, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture_output=True, text=True).stdout.strip()
        self.env.update(COGPU_FAKE_DOCKER=DOCKER, COGPU_FAKE_IMAGE=self.image, COGPU_FAKE_LABEL=self.label,
                        COGPU_FAKE_SPEED=str(speed), DOCKER_HOST=os.environ.get("DOCKER_HOST") or endpoint)

    def running(self):
        return bool(sp.run([DOCKER, "ps", "-q", "--filter", "label=" + self.label], capture_output=True, text=True, check=True).stdout)

    def machine(self, script):
        """What a shell command prints on the running machine."""
        name = sp.run([DOCKER, "ps", "-q", "--filter", "label=" + self.label], capture_output=True, text=True, check=True).stdout.strip()
        return sp.run([DOCKER, "exec", name, "sh", "-c", script], capture_output=True, text=True).stdout

    def open(self, window, *args):
        client = self.start("--gpu", "A100", *args, COGPU_FAKE_WINDOW=window)
        opened = self.fake / f"open-{window}"
        wait(lambda: opened.exists() or client.poll() is not None, 60)
        return client, opened.exists()

    def leave(self, window, client):
        (self.fake / f"close-{window}").touch()
        return wait(lambda: client.poll() is not None, 60) and client.returncode == 0

    def tunnel(self):
        return next((self.home / ".local/share/cogpu").rglob("hub-*/tunnel"))

    def send(self, content):
        port, header = ((self.tunnel() / name).read_text() for name in ("port", "header"))
        client = http.client.HTTPConnection("127.0.0.1", int(port), timeout=5)
        client.request("POST", "/v1/messages", json.dumps({"model": "any", "messages": [{"role": "user", "content": content}]}),
                       dict([header.strip().split(": ")]))
        return client

    def ask(self, content="hi"):
        """Send a message through the forwarded port, as Claude Code does."""
        client = None
        try:
            client = self.send(content)
            return json.load(client.getresponse()).get("reply")
        except (OSError, http.client.HTTPException, ValueError):
            return None
        finally:
            if client:
                client.close()

    def tunnels(self):
        """Processes of this user's SSH connection. They share the group of the owner's child."""
        rows = sp.run(["ps", "-axo", "pid=,ppid=,pgid=,args="], capture_output=True, text=True).stdout.splitlines()
        rows = [(*map(int, row.split()[:3]), row) for row in rows]
        groups = {pid for pid, parent, _, args in rows if parent in self.owners() and "colab-runtime" in args}
        return [pid for pid, _, group, _ in rows if group in groups]

    def finish(self):
        super().finish()
        names = sp.run([DOCKER, "ps", "-aq", "--filter", "label=" + self.label], capture_output=True, text=True).stdout.split()
        if names:
            sp.run([DOCKER, "rm", "-f", *names], capture_output=True)
        if (self.root / "background.log").exists():
            shutil.copy2(self.root / "background.log", self.evidence / f"{self.name}-window.log")


def family(pid):
    """A process and all its descendants. npm's cogpu starts Python, which starts Claude."""
    rows = [tuple(map(int, row.split())) for row in
            sp.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines()]
    found = [pid]
    for parent in found:
        found += [child for child, owner in rows if owner == parent]
    return found


MODEL = "org/Small-GGUF:Q4_K_M"


def checked(user):
    """Leave behind what cogpu check does."""
    spec = {"model": MODEL, "repo": "org/Small-GGUF", "revision": "rev", "size": 4, "weights": "w.gguf", "projector": None,
            "files": {"w.gguf": [4, hashlib.sha256(b"data").hexdigest()]}}
    saved = user.home / ".local/share/cogpu/models"
    saved.mkdir(parents=True)
    (saved / "org--small-gguf--q4_k_m.json").write_text(json.dumps(spec))


def timer(user):
    first, opened = user.open("one")
    yield "real-ssh-chat", opened and claude_calls((user.root / "background.log").read_text())[0]["reply"]["reply"] == "pong", "a message crosses a real SSH tunnel and the real gateway"
    yield "timer-armed", user.leave("one", first) and user.running(), "leaving keeps the machine"
    second, opened = user.open("two")
    time.sleep(24)
    yield "timer-cancelled", opened and user.running() and user.ask() == "pong", "reconnecting cancels the timer. The chat outlives the 15 minutes"
    left, began = user.leave("two", second), time.monotonic()
    early = not user.running()
    ended = wait(lambda: not user.running(), 60)
    yield "timer-shutdown", left and not early and ended, f"the machine shuts itself down 15 minutes after the last chat ({(time.monotonic() - began) * 45 / 60:.0f} minutes at 45x speed)"
    yield "timer-no-stop", not user.events("stop"), "the machine did it, not this computer"


def lost_computer(user):
    client, opened = user.open("one")
    time.sleep(25)
    yield "idle-chat-kept", opened and user.running() and user.ask() == "pong", "an idle open chat stays past 30 minutes"
    tunnels = user.tunnels()
    for pid in {*family(client.pid), *user.owners()}:
        os.kill(pid, signal.SIGKILL)
    client.wait()
    began = time.monotonic()
    yield "no-orphan-ssh", tunnels and wait(lambda: not any(map(alive, tunnels)), 5), "SSH ends with the process that started it"
    kept = user.running()
    ended = wait(lambda: not user.running(), 75)
    yield "lost-computer", kept and ended and not user.events("stop"), f"after every local process is gone the machine shuts itself down ({(time.monotonic() - began) * 90 / 60:.0f} minutes at 90x speed)"


def reconnect(user):
    client, opened = user.open("one")
    port = (user.tunnel() / "port").read_text() if opened else None
    code, shown, _ = user.cogpu("--monitor", "--once", label="monitor")
    yield "monitor", code == 0 and "37.6 / 40.0 GiB" in shown, "--monitor reads the machine through the open tunnel"
    hosts = user.tunnel() / "hosts"
    yield "host-key", hosts.exists() and "ssh-ed25519" in hosts.read_text(), "the machine's host key is saved for the checks on reconnect"
    slow = user.send([{"type": "text", "text": "slow"}])
    began = opened and wait(lambda: "reading" in user.machine("ls /tmp"), 5)
    slow.close()
    yield "cancelled", began and wait(lambda: "reading" not in user.machine("ls /tmp"), 5), "a message that the user cancels leaves the model before it answers"
    dropped = user.tunnels()
    for pid in dropped:
        os.kill(pid, signal.SIGKILL)
    down = user.ask() is None
    back = wait(lambda: user.ask() == "pong", 45)
    yield "ssh-reconnect", bool(opened and dropped and down and back) and port == (user.tunnel() / "port").read_text(), "a dropped connection comes back on the same port"
    wait(lambda: "SSH 已连接" in (user.tunnel() / "ssh-state").read_text(), 5)  # Written up to 2.5 s after the port works
    _, shown, _ = user.cogpu("--status", label="status")
    yield "ssh-status", "SSH 已连接" in shown, "--status shows the connection"
    code, _, _ = user.cogpu("--stop", label="stop")
    yield "stop", code == 0 and not user.running(), "--stop ends the machine under an open chat"
    user.leave("one", client)


def change_model(user):
    checked(user)
    first, opened = user.open("one")
    opened = opened and user.leave("one", first)
    traces = "ls -d /tmp/cogpu-vllm; pgrep -x 'vllm|sleep'"
    before = user.machine(traces).split()
    busy, joined = user.open("two")
    code, _, text = user.cogpu("--gpu", "A100", "--model", MODEL, label="while-in-use")
    yield "change-refused", opened and joined and code == 1 and "其他窗口正在使用" in text and user.ask() == "pong", "a model that a window still uses is kept"
    user.leave("two", busy)
    second, opened = user.open("three", "--model", MODEL)
    if not opened:
        yield "change-model", False, "the chat did not open. See the -window.log transcript"
        return
    yield "download-progress", "  50%  已下载" in (user.root / "background.log").read_text(), "half of the only file counts as half"
    port, header = ((user.tunnel() / name).read_text() for name in ("port", "header"))
    client = http.client.HTTPConnection("127.0.0.1", int(port), timeout=5)
    client.request("GET", "/v1/models", headers=dict([header.strip().split(": ")]))
    running = json.load(client.getresponse())["data"][0]["id"]
    client.close()
    left = user.machine(traces)
    yield "change-model", running == MODEL and user.ask() == "pong", "a parked machine answers with the new model"
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": ""}}
    yield "image", user.ask([image, {"type": "text", "text": "Color?"}]) == "pong", "a model without vision answers a message with an image"
    yield "change-removes-old", len(before) == 3 and not left, f"the old files, server and helper are gone (before {before}, after {left.split()})"
    yield "change-same-machine", len(user.events("new")) == 1 and not user.events("stop"), "no second GPU was requested"
    began = time.monotonic()
    yield "change-timer", user.leave("three", second) and user.running() and wait(lambda: not user.running(), 60), f"the timer still ends the machine ({(time.monotonic() - began) * 45 / 60:.0f} minutes at 45x speed)"


def full_drive(user):
    checked(user)
    chat = Terminal(user, "--gpu", "A100", "--model", MODEL, "--drive")
    asked = chat.until(lambda: "按一次回车" in chat.text)
    chat.send("\n")
    opened = chat.until(lambda: "CLAUDE {" in chat.text)
    named = chat.until(lambda: "云盘空间不足" in chat.text, 15)
    yield "drive-full", asked and opened and named, "a full Drive is named, and the chat still opens"
    kept = chat.finish() == 0 and user.running()
    user.machine("mount -t tmpfs tmpfs /content/drive")  # As when Google does not disconnect Drive
    code, _, text = user.cogpu("--gpu", "A100", label="drive-left")
    yield "drive-left", kept and code == 1 and "没能断开 Google 云盘" in text and "5 秒后换成" not in text and user.running(), "a Drive that is still connected stops a change before anything is removed"
    code, _, _ = user.cogpu("--gpu", "A100", "--model", MODEL, label="old-model")
    yield "drive-left-old-model", code == 0, "the model on the machine still opens"


def dead_model(user):
    client, opened = user.open("one")
    user.machine("pkill -x vllm")
    left = user.leave("one", client)
    code, _, text = user.cogpu("--gpu", "A100", label="again")
    yield "dead-model", opened and left and code == 1 and "已停止运行" in text and "cogpu --stop" in text, "a model that died is named, with the way to end the billing"
    kept = user.running()
    code, _, _ = user.cogpu("--stop", label="stop")
    yield "dead-model-stop", kept and code == 0 and not user.running(), "that way works"


CASES = {"change-model": (change_model, 45), "timer": (timer, 45), "lost-computer": (lost_computer, 90), "reconnect": (reconnect, 30),
         "full-drive": (full_drive, 5), "dead-model": (dead_model, 5)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cases", nargs="*")
    parser.add_argument("--evidence", type=Path)
    opt = parser.parse_args()
    if set(opt.cases) - set(CASES):
        parser.error(f"choose from {', '.join(CASES)}")
    if not DOCKER or sp.run([DOCKER, "info"], capture_output=True).returncode:
        sys.exit("Start Docker first.")
    evidence = (opt.evidence or REPO / ".scratch/verify" / f"colab-{time.strftime('%Y%m%d-%H%M%S')}").resolve()
    work = Path(tempfile.mkdtemp(prefix="cogpu-verify-")).resolve()
    began = time.monotonic()
    try:
        copy_repo(work / "source")
        base = Box("setup", "package", work, evidence, work / "prefix")
        for label, command in (("pack", ["npm", "pack", "--silent", "--ignore-scripts", "--pack-destination", str(work)]),
                               ("install", ["npm", "install", "-g", "--offline", "--no-audit", "--no-fund"])):
            code, _, text = base.run(*command, *map(str, work.glob("*.tgz")) if label == "install" else (), cwd=work / "source", label=label)
            if code:
                sys.exit(f"Cannot package cogpu:\n{text}")
        built = sp.run([DOCKER, "build", "-q", "-t", IMAGE, str(HERE / "machine")], capture_output=True, text=True)
        if built.returncode:
            sys.exit(built.stderr[-1500:])
        Machine.image = built.stdout.strip()  # Another checkout can move the tag during this run

        def one(name):
            check, speed = CASES[name]
            user, checks = Machine(name, speed, work, evidence), []
            try:
                checks += [(f"{name}/{key}", bool(passed), detail) for key, passed, detail in check(user)]
            except Exception as exc:
                checks.append((name + "/harness", False, f"{type(exc).__name__}: {exc}"))
            finally:
                user.finish()
            return checks

        names = opt.cases or list(CASES)
        with ThreadPoolExecutor(len(names)) as pool:
            checks = [check for result in pool.map(one, names) for check in result]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for key, passed, detail in checks:
        print(f"{'PASS' if passed else 'FAIL'}  {key:32} {detail}")
    failed = sum(not passed for _, passed, _ in checks)
    (evidence / "report.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False))
    print(f"{len(checks) - failed} passed, {failed} failed in {time.monotonic() - began:.0f}s. Evidence: {evidence}")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
