"""Live progress for the GPU owner."""
import atexit
import contextlib
import http.client
import os
import re
import shutil
import sys
import threading
import time
import unicodedata

if __package__:
    from . import words
else:
    import words


def clock(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    return f"{minutes:02}:{seconds:02}"


def clean(text):
    return "".join(ch for ch in text if ch.isprintable())


def fit(line, width):
    for i, char in enumerate(line):
        width -= 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if width < 0:
            return line[:i]
    return line


def live_console(stream):
    """Let a Windows console redraw lines until this process exits. False if it cannot."""
    if not stream.isatty():
        return False
    if os.name != "nt":
        return True
    import ctypes
    import msvcrt
    kernel = ctypes.windll.kernel32
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
    mode = ctypes.c_ulong()
    if not kernel.GetConsoleMode(handle, ctypes.byref(mode)) or not kernel.SetConsoleMode(handle, mode.value | 4):
        return False
    atexit.register(kernel.SetConsoleMode, handle, mode.value)
    return True


class Progress:
    def __init__(self, stream=None):
        self.stream = stream or sys.stderr
        # The owner writes to a file. The chat window copies it to a console of COGPU_LIVE columns.
        self.live = self.stream.isatty() or bool(os.environ.get("COGPU_LIVE"))
        self.lock = threading.RLock()
        self.origin = time.monotonic()
        self.phase = ""
        self.percent = None
        self.retry = None
        self.drawn = False

    def __enter__(self):
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self.tick, daemon=True)
        self.worker.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.worker.join()
        self.end()

    def tick(self):
        while not self.stop.wait(1 if self.live else 30):
            with self.lock:
                if self.phase:
                    self.draw()

    def elapsed(self):
        return clock(time.monotonic()-self.origin)

    def show(self, phase, detail="", retry=None):
        with self.lock:
            now = time.monotonic()
            phase, detail = clean(phase), clean(detail)
            if phase != self.phase:
                self.end()
                self.phase, self.start = phase, now
            self.detail, self.retry = detail, retry
            match = re.fullmatch(r"(\d{1,3})% ([^/]+)/(.+)", detail)
            if not match or not match[3].strip() or int(match[1]) > 100:
                self.percent = None
            else:
                value, size = int(match[1]), match[3].split()[0]
                if self.percent is None or value < self.percent or self.size != size:
                    self.base, self.since, self.eta = value, now, None
                    self.changed = now
                if value != self.percent:
                    self.changed = now
                self.percent, self.size = value, size
                self.quantity = f"{match[2]} / {match[3]}"
                if now-self.since >= 5 and value-self.base >= 2:
                    self.eta = (100-value)*(now-self.since)/(value-self.base)
            self.draw()

    def lines(self):
        now = time.monotonic()
        step = clock(now-self.start)
        if self.percent is None:
            detail = self.detail
            if self.retry:
                retry, deadline = self.retry
                detail = f"{max(0, int(retry-now+.99))} 秒后再试 · 还可等 {clock(deadline-now)} · Ctrl+C 取消"
            taken = "" if self.retry else f"这一步 {step}  ·  "  # Keeps the line within 80 columns.
            return [f"共 {self.elapsed()}  ·  {taken}{self.phase}" + ("  "+detail if detail else "")]
        filled = self.percent//5
        bar = "█"*filled + "░"*(20-filled)
        prefix = "已读取" if "云盘" in self.phase or "Google Drive" in self.phase else "已下载"
        age = int(now-self.changed)
        caption, remain = "本步还需", "估算中"
        if self.percent == 100:
            remain = "正在收尾"
        elif age >= 15:
            caption, remain = "正在更新", f"上次进度是 {age} 秒前"
        elif self.eta is not None:
            seconds = int(self.eta)-age
            remain = ("约 10 秒内" if seconds < 10 else f"约 {seconds} 秒" if seconds < 60
                      else f"约 {(seconds+30)//60} 分钟")
        return [self.phase, f"{bar}  {self.percent}%", f"{prefix}  {self.quantity}",
                f"总用时 {self.elapsed()}  ·  这一步 {step}", f"{caption}  {remain}"]

    def clear(self):
        if self.drawn:
            self.stream.write("\r\033[J")
            self.drawn = False

    def draw(self):
        rows = [words.tell(row) for row in self.lines()]
        if not self.live:
            print("  ".join(rows), file=self.stream, flush=True)
            return
        self.clear()
        width = int(os.environ.get("COGPU_LIVE") or shutil.get_terminal_size().columns)-1
        self.stream.write("\r" + "\n".join(fit(row, width) for row in rows))
        if len(rows) > 1:
            self.stream.write(f"\033[{len(rows)-1}A")
        self.stream.write("\r")
        self.stream.flush()
        self.drawn = True

    def end(self):
        with self.lock:
            if self.phase and self.live:
                self.clear()
                text = self.lines()[0] if self.percent is None else f"{self.phase} · 用时 {clock(time.monotonic()-self.start)}"
                print(text, file=self.stream, flush=True)
            self.phase = ""
            self.percent = None

    def note(self, text):
        with self.lock:
            self.clear()
            print(clean(text), file=self.stream, flush=True)


def sync_status(port, header):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        client.request("GET", "/cc-sync", headers={"X-CC-Session": header.split()[-1]})
        response = client.getresponse()
        if response.status == 200:
            return clean(response.read(2048).decode("utf8", "replace"))
    except (OSError, http.client.HTTPException):
        pass
    finally:
        client.close()
    return "UNKNOWN"


@contextlib.contextmanager
def track_save(ui, root, endpoint, port, header):
    done = threading.Event()
    final = []

    def check():
        value = sync_status(port, header)
        if value.startswith("BUSY "):
            status = value[5:].replace("|", " ")
        elif value == "DONE":
            status = "保存完成"
            final.append("模型已存到 Google 云盘，下次可直接读取。")
        elif value.startswith("ERROR"):
            status = "保存失败"
            final.append(f"云盘没能保存完整（{value[6:]}）。这次仍可使用模型。")
        else:
            return value
        with contextlib.suppress(OSError):
            pending = root/"save-status.new"
            pending.write_text(f"{endpoint} {time.strftime('%H:%M:%S')} {status}")
            pending.replace(root/"save-status")
        if final:
            ui.note(final[0])
        return value

    def observe():
        while not done.wait(10):
            check()
            if final:
                return

    state = check()
    if state.startswith("BUSY"):
        ui.note("模型正在后台存到 Google 云盘，现在就能用。正常退出不会打断保存。")
    if state == "NONE" or final:
        yield
        return
    thread = threading.Thread(target=observe, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()
        if not final:
            latest = check()
            if latest.startswith("BUSY"):
                ui.note("退出时云盘还在保存：" + latest[5:].replace("|", " ") + "。保存期间显卡继续计费。")
