#!/usr/bin/env python3
"""Record the README demo from the real control page, with a stand-in GPU.

  record.py [--language en|zh] [--out DIR]     Default: both, into docs/assets

Needs Google Chrome, ffmpeg and the real OpenCode. Everything runs in a disposable home. Waiting is cut short.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import time

import verify

CHROME = next(filter(None, (shutil.which(name) for name in (
    "google-chrome", "chromium", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))), None)
WIDTH, HEIGHT, SCALE = 1000, 712, 1.28
FOLDER = "/Users/you/my-project"
DOWNLOAD = [f"CC_PROGRESS=正在下载模型|{n}% {n*.455:.1f}/45.5 GB · 平均 310.0 MB/s" for n in (8, 31, 57, 82, 100)]
TERMINAL = """<body style="margin:0;background:#0b151d;color:#e8eef2;font:22px/1.6 Menlo,'DejaVu Sans Mono',monospace;padding:44px">
<span style="color:#8ff0c0">$</span> <span id="typed"></span><span id="caret" style="background:#8ff0c0">&nbsp;</span><pre id="reply" style="font:inherit;color:#a9b8c4"></pre>"""
POINTER = """(() => { const p = document.createElement('div'); p.id = 'pointer'; p.popover = 'manual';
p.innerHTML = '<svg width="30" height="30" viewBox="0 0 24 24"><path d="M5 2l14 11-6.5 1L16 21l-3 1.300-3.500-7L5 19z" fill="#fff" stroke="#111" stroke-width="1.200"/></svg>';
Object.assign(p.style, {position: 'fixed', inset: 'auto', left: '930px', top: '640px', margin: 0, padding: 0, border: 0, background: 'none', pointerEvents: 'none', overflow: 'visible'});
document.body.append(p); p.showPopover(); })()"""


class Browser:
    """Headless Chrome with its own profile, driven over a pipe."""

    def __init__(self, folder, language):
        read, self.out = os.pipe()
        self.inp, write = os.pipe()
        self.process = sp.Popen(["bash", "-c", f'exec "$@" 3<&{read} 4>&{write}', "chrome", CHROME, "--headless=new",
                                 "--remote-debugging-pipe", f"--user-data-dir={folder}", "--no-first-run", "--hide-scrollbars"],
                                pass_fds=(read, write), stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        os.close(read), os.close(write)
        self.rest, self.count, self.session, self.frames = b"", 0, None, []
        self.folder, self.language = folder, language
        self.open()

    def call(self, method, **params):
        self.count += 1
        message = {"id": self.count, "method": method, "params": params}
        if self.session:
            message["sessionId"] = self.session
        os.write(self.out, json.dumps(message).encode()+b"\0")
        while True:
            while b"\0" not in self.rest:
                data = os.read(self.inp, 1 << 20)
                if not data:
                    raise SystemExit("Chrome stopped.")
                self.rest += data
            line, self.rest = self.rest.split(b"\0", 1)
            answer = json.loads(line)
            if answer.get("id") == self.count:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']}")
                return answer["result"]

    def open(self, target=None):
        """Film a new tab, or go back to an open one."""
        self.session = None
        target = target or self.call("Target.createTarget", url="about:blank")["targetId"]
        self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self.call("Page.enable")
        self.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=HEIGHT, deviceScaleFactor=SCALE, mobile=False)
        agent = self.call("Runtime.evaluate", expression="navigator.userAgent")["result"]["value"]
        self.call("Emulation.setUserAgentOverride", userAgent=agent.replace("Headless", ""),
                  acceptLanguage="zh-CN" if self.language == "zh" else "en-US")
        self.call("Page.bringToFront")

    def tab(self, part):
        """Find an open tab by a part of its address, and wait for it to appear."""
        self.session, found = None, []
        verify.wait(lambda: found.extend((t["targetId"], t["url"]) for t in self.call("Target.getTargets")["targetInfos"]
                                         if t["type"] == "page" and part in t["url"]) or found)
        return found[0]

    def js(self, code):
        answer = self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in answer:
            raise RuntimeError(json.dumps(answer["exceptionDetails"])[:500])
        return answer["result"].get("value")

    def until(self, code, seconds=60):
        if not verify.wait(lambda: self.js(code), seconds):
            raise SystemExit(f"Never happened: {code}. The page has: {self.js('typeof now === "undefined" ? document.body.innerText : JSON.stringify(now)')}")

    def shot(self, seconds):
        path = self.folder/f"frame-{len(self.frames):04}.png"
        path.write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))
        self.frames.append((path, seconds))

    def film(self, seconds, step=.12):
        """Capture moving parts at the speed at which they move."""
        for _ in range(round(seconds/step)):
            start = time.monotonic()
            self.shot(step)
            time.sleep(max(0, step-(time.monotonic()-start)))

    def click(self, selector):
        # Shown again, so that it stays above a dialog.
        x, y, left, top = self.js(f"""(() => {{ pointer.hidePopover(); pointer.showPopover(); const b = document.querySelector({selector!r}).getBoundingClientRect(),
            p = document.getElementById('pointer').getBoundingClientRect();
            return [b.x+b.width*.6, b.y+b.height*.62, p.x, p.y]; }})()""")
        for n in range(1, 9):
            ease = 1-(1-n/8)**2
            self.js(f"Object.assign(document.getElementById('pointer').style, {{left: '{left+(x-left)*ease}px', top: '{top+(y-top)*ease}px'}})")
            self.shot(.05)
        self.shot(.35)
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    def close(self):
        self.process.terminate()
        self.process.wait()


def record(language, out, work, prefix):
    box = verify.Box("record", language, work, work/"evidence", prefix, fakes=("colab", "ssh"))
    (box.root/"tools/opencode").symlink_to(Path(shutil.which("opencode")).resolve())
    box.fault("poll", *DOWNLOAD)
    project = box.home/"my-project"
    project.mkdir()
    log = box.root/"page.log"
    with log.open("w") as stream:
        page = sp.Popen(["cogpu", "web"], env=box.env, cwd=project, stdin=sp.DEVNULL, stdout=stream, stderr=stream)
    browser = Browser(work/f"chrome-{language}", language)
    try:
        verify.wait(lambda: "key=" in log.read_text())
        url = verify.re.search(r"http://\S+", log.read_text())[0]
        browser.js(f"document.write({TERMINAL!r})")
        for n in range(len("cogpu web")+1):
            browser.js(f"document.getElementById('typed').textContent = {'cogpu web'[:n]!r}")
            browser.shot(.09)
        browser.shot(.9)

        browser.call("Page.addScriptToEvaluateOnNewDocument", source=(
            "{ const json = Response.prototype.json; Response.prototype.json = async function() {"
            f"const data = await json.call(this); if (data.folder) data.folder = {FOLDER!r}; return data; }} }}"))
        browser.call("Page.navigate", url=url)
        browser.until("typeof now !== 'undefined' && now.phase === 'off' && now.balance != null")
        browser.js(POINTER)
        browser.shot(1.6)
        browser.click("#power")
        browser.film(1)
        browser.until("now.phase === 'preparing' && now.percent != null")
        seen = None
        while browser.js("now.phase") == "preparing":
            percent = browser.js("now.percent")
            if percent is not None and percent != seen:
                seen = percent
                browser.film(.84)
            time.sleep(.1)
        browser.until("now.phase === 'ready' && now.rate > 0")
        browser.film(.96)
        browser.shot(1.6)

        browser.click("#chat")
        browser.shot(.3)
        control, (_, chat) = browser.tab(url.split("?")[0])[0], browser.tab("/session/")
        browser.open()
        browser.call("Page.navigate", url=chat)
        browser.until("document.querySelector('[contenteditable=true], textarea') != null")
        time.sleep(3)
        browser.shot(.8)
        browser.js("document.querySelector('[contenteditable=true], textarea').focus()")
        question = "帮我看看这个项目是做什么的" if language == "zh" else "What does this project do?"
        for n in range(0, len(question), 2):  # Never sent, because the stand-in has no model to answer.
            browser.call("Input.insertText", text=question[n:n+2])
            browser.shot(.09)
        browser.shot(1.4)

        browser.open(control)
        browser.shot(.5)
        browser.click("#power")
        time.sleep(.3)
        browser.shot(.5)
        browser.click("dialog button[value=yes]")
        browser.film(.96)
        browser.until("now.phase === 'off'")
        browser.js("document.getElementById('pointer').remove()")
        time.sleep(1)
        browser.shot(2.6)
    finally:
        browser.close()
        page.terminate()
        page.wait(60)
        box.finish()
    if box.cards():
        raise SystemExit("The stand-in GPU was left on.")
    listing = work/f"{language}.txt"
    listing.write_text("".join(f"file '{path}'\nduration {seconds}\n" for path, seconds in browser.frames)+f"file '{browser.frames[-1][0]}'\n")
    target = out/("preview.zh-CN.gif" if language == "zh" else "preview.gif")
    sp.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-vf",
            "split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
            "-fps_mode", "vfr", target], check=True)
    print(f"{target}  {target.stat().st_size/1e6:.2f} MB, {sum(seconds for _, seconds in browser.frames):.1f} s")


def install(work):
    """Install this checkout in a disposable folder, as npm would."""
    source, prefix = work/"source", work/"prefix"
    verify.copy_repo(source)
    setup = verify.Box("setup", "package", work, work/"evidence", prefix)
    setup.run("npm", "pack", "--silent", "--ignore-scripts", "--pack-destination", str(work), cwd=source)
    setup.run("npm", "install", "-g", "--offline", "--no-audit", "--no-fund", str(next(work.glob("*.tgz"))))
    return prefix


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--language", choices=("en", "zh"))
    parser.add_argument("--out", type=Path, default=verify.REPO/"docs/assets")
    opt = parser.parse_args()
    missing = [name for name, found in (("Chrome", CHROME), ("ffmpeg", shutil.which("ffmpeg")), ("opencode", shutil.which("opencode"))) if not found]
    if missing:
        raise SystemExit("Missing: "+", ".join(missing))
    opt.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cogpu-record-") as folder:
        work = Path(folder).resolve()
        prefix = install(work)
        for language in [opt.language] if opt.language else ("en", "zh"):
            record(language, opt.out, work, prefix)


if __name__ == "__main__":
    main()
