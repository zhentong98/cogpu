"""Manage a single localhost-only SSH forward for the current Colab runtime."""
from contextlib import contextmanager
import threading
import http.client
import os
from pathlib import Path
import re
import shlex
import signal
import socket
import subprocess
import sys
import time


if __package__:
    from . import ssh_recovery
else:
    import ssh_recovery

GONE = object()
DELAYS = (2, 4, 8, 16, 30)


def endpoint(session):
    """None means unknown. Only a definite missing session is terminal."""
    try:
        result = subprocess.run(
            ["colab", "status", "-s", session], capture_output=True, text=True,
            stdin=subprocess.DEVNULL, timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode and f"Session '{session}' not found." in result.stderr + result.stdout:
        return GONE
    found = re.search(r"^\[" + re.escape(session) + r"\] (\S+) ", result.stdout, re.M)
    return found.group(1) if found and not result.returncode else None


def command(session, key, local, remote):
    proxy = shlex.join(["colab", "ssh", "--proxy-mode", "-s", session,
                        "--identity", str(key) + ".pub"])
    hosts = key.parent / "hosts"
    policy = "yes" if hosts.exists() and hosts.stat().st_size else "accept-new"
    if os.name == "nt":
        proxy = subprocess.list2cmdline(["colab.exe", "ssh", "--proxy-mode", "-s",
                                        session, "--identity", key.as_posix() + ".pub"])
        hosts = '"' + hosts.as_posix() + '"'

    return [
        "ssh", "-F", os.devnull, "-N", "-T",
        "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
        "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=25",
        "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
        "-o", f"StrictHostKeyChecking={policy}",
        "-o", "UserKnownHostsFile=" + str(hosts),
        "-o", "GlobalKnownHostsFile=" + os.devnull,
        "-o", "ProxyCommand=" + proxy, "-i", str(key),
        "-L", f"127.0.0.1:{local}:127.0.0.1:{remote}", "root@colab-runtime",
    ]


def initialize(folder, session, remote):
    if not (1 <= remote <= 65535 and re.fullmatch(r"[a-zA-Z0-9_-]+", session)):
        raise ValueError("Invalid session or port")
    key = folder / "identity"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "",
                    "-C", "colab-temporary", "-f", str(key)], check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        local = sock.getsockname()[1]
    (folder / "port").write_text(str(local))
    return local


def main(folder, session, expected, remote, owner):
    local = initialize(folder, session, remote)
    return supervise(folder, session, expected, local, remote, lambda: os.getppid() == owner)


@contextmanager
def tunnel(folder, session, expected, remote):
    local = initialize(folder, session, remote)
    closing = threading.Event()
    worker = threading.Thread(target=supervise, daemon=True,
        args=(folder, session, expected, local, remote, lambda: not closing.is_set()))
    worker.start()
    try:
        yield local, worker
    finally:
        closing.set()
        worker.join(30)


def write_state(folder, message):
    # Status contains no endpoint, key, URL or raw stderr.
    try:
        pending = folder / "ssh-state.new"
        pending.write_text(message + "\n")
        pending.replace(folder / "ssh-state")
    except OSError:
        pass  # A closing owner may already have removed its temporary files.


def reachable(local):
    # The gateway rejects unauthenticated probes. Never send credentials or a
    # previous request to a port that may still be coming up.
    conn = http.client.HTTPConnection("127.0.0.1", local, timeout=2)
    try:
        conn.request("GET", "/v1/models")
        return conn.getresponse().status == 403
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def wait_retry(seconds, active):
    until = time.monotonic() + seconds
    while active():
        left = until - time.monotonic()
        if left <= 0:
            return True
        time.sleep(min(0.5, left))
    return False


def connect(folder, session, local, remote, active, ownership=None):
    args = command(session, folder / "identity", local, remote)
    log_path = folder / "ssh.log"
    connected = None
    with log_path.open("w") as log:
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=log, start_new_session=os.name != "nt")
        try:
            # A wedged ProxyCommand must not block the next attempt forever.
            started = time.monotonic()
            next_probe = started + 0.5
            while proc.poll() is None and active():
                if connected is None and time.monotonic() >= next_probe:
                    if reachable(local):
                        connected = time.monotonic()
                        write_state(folder, "SSH 已连接")
                        if ownership is not None:
                            ownership[:] = [ssh_recovery.identify(session, local, remote)]
                    elif time.monotonic() - started >= 60:
                        break
                    next_probe = time.monotonic() + 2
                time.sleep(0.5)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    with log_path.open("rb") as log:
        log.seek(max(0, os.fstat(log.fileno()).st_size - 8192))
        tail = log.read().lower()
    stable = connected is not None and time.monotonic() - connected >= 60
    return stable, tail


def supervise(folder, session, expected, local, remote, active):
    """Keep one client port for the lifetime of the original owner."""
    failures = 0
    ownership = [] if os.name == "nt" else None
    while active():
        current = endpoint(session)
        if not active():
            break
        if current is GONE or (current is not None and current != expected):
            write_state(folder, "SSH 已停止：原运行时已关闭或更换")
            return 1
        reason = "暂时无法核对原运行时"
        if current == expected:
            write_state(folder, f"SSH 正在连接（第 {failures + 1} 次）")
            try:
                stable, tail = connect(folder, session, local, remote, active, ownership)
            except OSError:
                stable, tail = False, b""
            if not active():
                break
            if b"host key verification failed" in tail or b"remote host identification has changed" in tail:
                write_state(folder, "SSH 已停止：主机密钥校验失败，请核对原运行时")
                return 1
            if stable:
                failures = 0
            reason = "连接中断"
            if b"http 429" in tail or b"already-active ssh" in tail:
                reason = "Colab 仍有 SSH 连接占用（429）"
                # Only recover a known forward after its local SSH process exited.
                # A different runtime, unknown owner or busy port must fail closed.
                if (ownership and ownership[0] and b"already-active ssh" in tail
                        and endpoint(session) == expected and active()
                        and ssh_recovery.release(session, local, remote, ownership[0])):
                    ownership.clear()
                    failures = 0
                    reason = "已清理本次会话的失效连接"
            elif b"address already in use" in tail:
                reason = "本机端口被占用"
        delay = DELAYS[min(failures, len(DELAYS) - 1)]
        failures += 1
        write_state(folder, f"SSH {reason}，{delay} 秒后重试（已失败 {failures} 次）")
        if not wait_retry(delay, active):
            break
    return 0


def stop(*_):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, stop)
    raise SystemExit(main(Path(sys.argv[1]), sys.argv[2], sys.argv[3],
                          int(sys.argv[4]), int(sys.argv[5])))
