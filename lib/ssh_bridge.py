"""Manage a single localhost-only SSH forward for the current Colab runtime."""
import os
from pathlib import Path
import re
import shlex
import signal
import socket
import subprocess
import sys
import time


def endpoint(session):
    try:
        result = subprocess.run(
            ["colab", "status", "-s", session], capture_output=True, text=True,
            stdin=subprocess.DEVNULL, timeout=20,
        )
    except subprocess.TimeoutExpired:
        return None
    found = re.search(r"^\[" + re.escape(session) + r"\] (\S+) ", result.stdout, re.M)
    return found.group(1) if found and not result.returncode else None


def command(session, key, local, remote):
    proxy = shlex.join(["colab", "ssh", "--proxy-mode", "-s", session,
                        "--identity", str(key) + ".pub"])
    return [
        "ssh", "-F", "/dev/null", "-N", "-T",
        "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
        "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=25",
        "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "UserKnownHostsFile=" + str(key.parent / "hosts"),
        "-o", "GlobalKnownHostsFile=/dev/null",
        "-o", "ProxyCommand=" + proxy, "-i", str(key),
        "-L", f"127.0.0.1:{local}:127.0.0.1:{remote}", "root@colab-runtime",
    ]


def main(folder, session, expected, remote, owner):
    if not (1 <= remote <= 65535 and re.fullmatch(r"[a-zA-Z0-9_-]+", session)):
        raise ValueError("Invalid session or port")
    key = folder / "identity"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "",
                    "-C", "colab-temporary", "-f", str(key)], check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        local = sock.getsockname()[1]
    args = command(session, key, local, remote)
    (folder / "port").write_text(str(local))
    retries = 0
    while os.getppid() == owner:
        if endpoint(session) != expected:
            print("无法确认原来的 Colab 会话，已停止 SSH 连接。", file=sys.stderr)
            return 1
        started = time.monotonic()
        with (folder / "ssh.log").open("a") as log:
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=log, start_new_session=True)
            try:
                while proc.poll() is None and os.getppid() == owner:
                    time.sleep(0.5)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        if time.monotonic() - started > 60:
            retries = 0
        retries += 1
        if retries > 3:
            print("SSH 多次连接失败，请检查网络及 Colab CLI 版本。", file=sys.stderr)
            return 1
        time.sleep(2 * retries)
    return 0


def stop(*_):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    raise SystemExit(main(Path(sys.argv[1]), sys.argv[2], sys.argv[3],
                          int(sys.argv[4]), int(sys.argv[5])))
