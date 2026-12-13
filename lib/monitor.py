"""Terminal view of an existing cogpu session. No allocation or teardown."""
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
if os.name != "nt":
    import termios
import threading
import time


SESSION = os.environ.get("COGPU_RUNTIME","cogpu")


def account(text):
    def field(key):
        m = re.search(key + r":\s*([0-9,.]+)", text)
        return m[1] if m else "—"
    return "账号余额 {} 单位    合计 {}/小时    活动实例 {}".format(
        field("Current balance"), field("Usage rate"), field("Active assignments"))


def usage_loop(info, done):
    while not done.is_set():
        try:
            result = sp.run(["colab", "usage"], capture_output=True, text=True,
                            stdin=sp.DEVNULL, timeout=15)
            if not result.returncode:
                info[0] = account(result.stdout) + time.strftime("    %H:%M:%S")
            else:
                info[0] = "暂时查不到账号用量"
        except (OSError, sp.TimeoutExpired):
            info[0] = "暂时查不到账号用量"
        done.wait(60)


def rates(now, prev):
    cpu = speed = None
    if prev:
        dt = now["at"] - prev["at"]
        if "cpu" in prev and "cpu" in now:
            total = now["cpu"][0] - prev["cpu"][0]
            idle = now["cpu"][1] - prev["cpu"][1]
            if total > 0 and 0 <= idle <= total:
                cpu = 100 * (total - idle) / total
        if "tokens" in prev and "tokens" in now and dt > 0:
            change = now["tokens"] - prev["tokens"]
            if change >= 0:
                speed = change / dt
    return cpu, speed


def fmt(value, unit="", precision=0):
    if value is None:
        return "—"
    return f"{value:.{precision}f}{unit}"


def mem(pair, scale=1):
    if not pair or None in pair or not pair[1]:
        return "—"
    used, total = (value / scale for value in pair)
    return f"{used:.1f} / {total:.1f} GiB  ({used/total:.0%})"


def panel(now, prev, usage, once=False):
    cpu, speed = rates(now, prev)
    rows = ["cogpu  ·  Colab 实时负载    " + time.strftime("%H:%M:%S")]
    for name, util, used, total, temp, power in now["gpu"]:
        name = re.sub(r"[^a-zA-Z0-9 ._+()-]", "", name)[:42]
        rows += ["", f"{name}    利用率 {fmt(util, '%')}",
                 "显存  " + mem([used, total], 1024),
                 f"温度  {fmt(temp, '°C')}    功耗 {fmt(power, ' W', 1)}"]
    if not now["gpu"]:
        rows.append("暂时读不到显卡数据")
    rows += ["", f"CPU   {fmt(cpu, '%', 1)}    内存 {mem(now.get('ram'))}"]
    if "tokens" in now:
        rows += [f"推理  生成 {fmt(speed, ' token/s', 1)}    处理中 {fmt(now.get('running'))}    排队 {fmt(now.get('waiting'))}"]
    else:
        rows.append("推理  暂无数据，模型可能还在启动")
    rows += ["", usage]
    if not once:
        rows.append("Ctrl+C 退出监控，显卡和聊天继续运行")
    return "\n".join(rows)


def session():
    result = sp.run(["colab", "status", "-s", SESSION], stdin=sp.DEVNULL,
                    text=True, capture_output=True, timeout=20)
    if f"Session '{SESSION}' not found." in result.stdout + result.stderr:
        return None
    match = re.search(rf"^\[{re.escape(SESSION)}\] (\S+) ", result.stdout, re.M)
    if result.returncode or not match:
        raise RuntimeError("无法确认会话，请检查网络和 colab usage。")
    return match[1]


def local_connection(endpoint):
    target = Path.home()/".local/share/cogpu"
    if SESSION != "cogpu":
        target = target/SESSION
    target = target/"monitor"
    try:
        name, folder = target.read_text().strip().split(maxsplit=1)
        directory = Path(folder)
        if name != endpoint:
            return None
        if os.name == "nt":
            if directory.parent.parent != target.parent or directory.name != "tunnel" or directory.resolve() != directory:
                return None
        elif not re.fullmatch(r"/tmp/cogpu\.[A-Za-z0-9]+", folder):
            return None
        if directory.is_symlink() or (os.name != "nt" and directory.stat().st_uid != os.getuid()):
            return None
        port = int((directory / "port").read_text())
        header = (directory / "header").read_text().strip()
        if not 1 <= port <= 65535 or not re.fullmatch(r"X-CC-Session: [0-9a-f]{64}", header):
            return None
        return port, header.split()[-1]
    except (ValueError, OSError):
        return None


def via_ssh(connection):
    port, key = connection
    # Never send local session headers to an HTTP proxy or follow redirects.
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=7)
    try:
        client.request("GET", "/cc-monitor", headers={"X-CC-Session": key})
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError("没有收到监控数据")
        return json.loads(response.read(65536))
    finally:
        client.close()


def snapshot_pair(single=False):
    # Existing launches predate /cc-monitor. Keep their kernel calls finite,
    # namespaced and independent of the runtime's idle timer.
    source = Path(__file__).with_name("metrics.py").read_text()
    source += """
import json
print("COGPU " + json.dumps([None, sample()]), flush=True)
""" if single else """
import json
first = sample()
time.sleep(2)
print('COGPU ' + json.dumps([first, sample()]), flush=True)
"""
    code = "exec(" + repr(source) + ", {})"
    result = sp.run(["colab", "exec", "-s", SESSION, "--timeout", "12"],
                    input=code, capture_output=True, text=True, timeout=25)
    for line in result.stdout.splitlines():
        if line.startswith("COGPU "):
            return json.loads(line[6:])
    raise RuntimeError("没有收到采样数据")


@contextmanager
def screen(terminal):
    if not terminal:
        yield
        return
    # Alternate-screen wheel events can arrive as arrow-key input. Keep
    # ISIG enabled for Ctrl+C and discard pending keys before returning.
    fd = sys.stdin.fileno() if os.name != "nt" and sys.stdin.isatty() else None
    original = termios.tcgetattr(fd) if fd is not None else None
    try:
        if original is not None:
            quiet = original.copy()
            quiet[3] &= ~(termios.ECHO | termios.ECHONL)
            termios.tcsetattr(fd, termios.TCSANOW, quiet)
        print("\033[?1049h\033[H\033[Jcogpu · 正在读取负载，请稍等…  Ctrl+C 退出监控", flush=True)
        yield
    finally:
        if original is not None:
            termios.tcsetattr(fd, termios.TCSAFLUSH, original)
        print("\033[?1049l", end="", flush=True)


def monitor(expected, once):
    done = threading.Event()
    info = ["正在查询账号用量…"]
    worker = threading.Thread(target=usage_loop, args=(info, done), daemon=True)
    worker.start()
    terminal = sys.stdout.isatty() and not once
    previous = None
    failures = 0
    last_session_check = time.monotonic()
    used_ssh = False
    try:
        while True:
            start = time.monotonic()
            try:
                connection = local_connection(expected)
                if connection:
                    used_ssh = True
                    current = via_ssh(connection)
                else:
                    if used_ssh:
                        return
                    if start - last_session_check > 10:
                        if session() != expected:
                            return
                        last_session_check = start
                    first, current = snapshot_pair(single=previous is not None)
                    if first is not None:
                        previous = first
                failures = 0
            except (OSError, ValueError, RuntimeError, sp.TimeoutExpired, http.client.HTTPException):
                failures += 1
                if failures >= 3:
                    raise RuntimeError("暂时无法获取负载，请检查 cogpu --status 后重试。")
                print("暂时没有新数据，正在重试…", file=sys.stderr, flush=True)
                previous = None
                time.sleep(2)
                continue
            if previous is not None or not once:
                if terminal:
                    print("\033[H\033[J", end="")
                if once and info[0] == "正在查询账号用量…":
                    for _ in range(30):
                        if info[0] != "正在查询账号用量…":
                            break
                        time.sleep(.1)
                print(panel(current, previous, info[0], once), flush=True)
                if once:
                    return
            previous = current
            time.sleep(max(0.3, 2 - (time.monotonic() - start)))
    finally:
        done.set()


def stop(*_):
    raise KeyboardInterrupt


def main():
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, stop)
    signal.signal(signal.SIGTERM, stop)
    once = sys.argv[1:] == ["--once"]
    with screen(sys.stdout.isatty() and not once):
        expected = session()
        if expected is not None:
            monitor(expected, once)
            return
    print("当前没有 cogpu 会话。监控不会申请显卡。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已退出监控。未关闭 Colab 会话。", file=sys.stderr)
    except (OSError, ValueError, RuntimeError, sp.SubprocessError) as exc:
        sys.exit(f"cogpu: {exc}")
