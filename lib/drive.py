"""Translate the Colab CLI's interactive Drive prompt on both platforms."""
import re
import subprocess
import sys

PROMPT = b"Press Enter after you have granted access..."


def translate(stream, emit):
    pending = b""
    while True:
        block = stream.read1(4096)
        pending += block
        # Colab flushes the question and waits for stdin without a newline.
        while b"\n" in pending or PROMPT in pending or (not block and pending):
            line, _, rest = pending.partition(b"\n")
            before, prompt, after = line.partition(PROMPT)
            pending = after + b"\n" + rest if prompt else rest
            text = before.decode("utf8", errors="replace").strip()
            if re.fullmatch(r"https://[^\s\x00-\x1f\x7f]+", text):
                emit("如果没有自动打开浏览器，请打开这个链接：")
                emit(text)
            elif "Credentials propagated" in text:
                emit("已获得授权，正在打开你的云盘。")
            elif "ValueError: mount failed" in text:
                emit("云盘没有连上。将自动检查并重试一次。")
            elif "Mounted at " in text or "already mounted" in text:
                emit("Google 云盘已连接。")
            if prompt:
                emit("【需要你操作】请在浏览器点「允许」，然后回到这里按一次回车（Enter）。")
        if not block:
            break


def mount(name):
    with subprocess.Popen(["colab", "drivemount", "-s", name, "/content/drive"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
        translate(child.stdout, lambda line: print(line, file=sys.stderr, flush=True))
        return child.wait()


if __name__ == "__main__":
    sys.exit(mount(sys.argv[1]))
