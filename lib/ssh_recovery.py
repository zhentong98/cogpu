"""Recover only an abandoned SSH forward previously observed on this runtime."""
import re
import socket
import subprocess

_REMOTE = r'''
def inspect_forward():
    import os, pathlib, re, signal, subprocess
    boot = pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    lines = subprocess.check_output(["ss","-Hntp","state","established"], text=True).splitlines()
    if not previous:
        matches = {int(m[1]) for line in lines
                   if line.split()[3] == "127.0.0.1:"+str(remote)
                   for m in re.finditer(r'"sshd",pid=(\d+),',line)}
        if len(matches) != 1:
            return
        pid = matches.pop()
    else:
        pid = int(previous.split(":")[1])
    proc = pathlib.Path("/proc") / str(pid)
    if not proc.exists():
        return
    stat = (proc/"stat").read_text().split()
    if stat[1] != "(sshd)" or stat[6] != "0":
        return
    if (proc.parent/stat[3]/"comm").read_text().strip() != "sshd":
        return
    token = f"{boot}:{pid}:{stat[21]}"
    if not previous:
        print("FORWARD="+token)
    elif token == previous and not (proc/"task"/str(pid)/"children").read_text().strip():
        owned = [line for line in lines if f'"sshd",pid={pid},' in line]
        # The dead client can leave several HTTP requests open. Only allow
        # them alongside the one Colab SSH transport, never other forwards.
        gateway = "127.0.0.1:"+str(remote)
        transport = [line for line in owned if line.split()[3] != gateway]
        if owned and (len(transport) != 1
                      or transport[0].split()[2] != "127.0.0.1:2222"
                      or not transport[0].split()[3].startswith("127.0.0.1:")):
            return
        if (proc/"stat").read_text().split()[21] == stat[21]:
            os.kill(pid,signal.SIGTERM)
            print("RELEASED")
inspect_forward()
'''


def inspect_remote(session, remote, previous=""):
    code = f"remote={int(remote)}\nprevious={previous!r}\n" + _REMOTE
    try:
        result = subprocess.run(["colab", "exec", "-s", session, "--timeout", "12"],
                                input=code, capture_output=True, text=True, timeout=22)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if result.returncode:
        return ""
    if previous:
        return "RELEASED" if "RELEASED" in result.stdout.splitlines() else ""
    match = re.search(r"^FORWARD=([a-f0-9-]{36}:\d+:\d+)$", result.stdout, re.M)
    return match[1] if match else ""


def identify(session, local, remote):
    try:
        with socket.create_connection(("127.0.0.1", local), timeout=2):
            return inspect_remote(session, remote)
    except OSError:
        return ""


def release(session, local, remote, previous):
    if not previous:
        return False
    # Windows may take just over two seconds to report WSAECONNREFUSED.
    try:
        with socket.create_connection(("127.0.0.1", local), timeout=6):
            return False
    except ConnectionRefusedError:
        return bool(inspect_remote(session, remote, previous))
    except OSError:
        return False
