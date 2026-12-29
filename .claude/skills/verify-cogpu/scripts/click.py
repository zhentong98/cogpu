#!/usr/bin/env python3
"""Click through the real control page in headless Chrome, with a stand-in GPU, in English and Chinese at once.

  click.py [--out DIR]     Default: a temporary folder. It keeps a screenshot of every state.

Checks what a person sees: the text, its language, the layout at three widths and what each button does. About a minute.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time

import record
import verify

TEXT = "document.querySelector('main').innerText.replace(document.getElementById('language').innerText, '').replace(document.getElementById('folder').innerText, '')"


class Walk:
    def __init__(self, language, out, work, prefix):
        self.language, self.zh, self.out, self.checks = language, language == "zh", out, []
        self.box = box = verify.Box("click", language, work, work/"evidence", prefix, fakes=("colab", "ssh", "opencode"))
        box.fault("sessions", *["Connection reset by peer"]*2)
        self.log = box.root/"page.log"
        with self.log.open("w") as stream:
            self.page = sp.Popen(["cogpu", "web"], env=box.env, cwd=box.home, stdin=sp.DEVNULL, stdout=stream, stderr=stream)
        verify.small_model(box)
        verify.wait(lambda: "key=" in self.log.read_text())
        self.browser = record.Browser(work/f"chrome-{language}", language)
        self.browser.call("Page.navigate", url=re.search(r"http://\S+", self.log.read_text())[0])

    def check(self, name, passed, detail=""):
        self.checks.append(passed)
        print(f"{'PASS' if passed else 'FAIL'}  {self.language}  {name}{'' if passed else '  '+str(detail)}", flush=True)

    def js(self, code):
        return self.browser.js(code)

    def reach(self, condition, seconds=30):
        """Wait for a state. The page itself asks Colab only every 20 seconds."""
        def ready():
            self.js("fetch('/retry', {method: 'POST', body: '{}'}).then(look)")
            return self.js(condition)
        return bool(verify.wait(ready, seconds))

    def click(self, selector, times=1):
        x, y = self.js(f"(b => [b.x+b.width/2, b.y+b.height/2])(document.querySelector({selector!r}).getBoundingClientRect())")
        for _ in range(times):
            for kind in ("mousePressed", "mouseReleased"):
                self.browser.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    def power(self):
        time.sleep(1.1)  # A click right after the button changed does nothing.
        self.click("#power")

    def look(self, name, *expected, widths=(1000,)):
        """Screenshot one state. Every text must be there, in one language and inside the page."""
        text, problems = self.js(TEXT), []
        problems += [f"missing {part!r}" for part in expected if part not in text]
        if not self.zh and re.search("[\u4e00-\u9fff]", text):
            problems.append("Chinese in the English page")
        if re.search(r"undefined|NaN|\[object|null", text):
            problems.append("a raw value")
        for width in widths:
            self.browser.call("Emulation.setDeviceMetricsOverride", width=width, height=900, deviceScaleFactor=1, mobile=False)
            if self.js("document.documentElement.scrollWidth > innerWidth || [...document.querySelectorAll('button, p, h1, h2, dd')].some(n => n.scrollWidth > n.clientWidth + 1 && n.clientWidth)"):
                problems.append(f"overflow at {width}")
            size = self.browser.call("Page.getLayoutMetrics")["cssContentSize"]["height"]
            self.browser.call("Emulation.setDeviceMetricsOverride", width=width, height=int(size), deviceScaleFactor=1, mobile=False)
            self.browser.shot(0)
            shutil.copy(self.browser.frames[-1][0], self.out/f"{name}-{self.language}-{width}.png")
        self.browser.call("Emulation.setDeviceMetricsOverride", width=1000, height=900, deviceScaleFactor=1, mobile=False)
        self.check(name, not problems, f"{problems}\n{text}")

    def say(self, zh, en):
        return zh if self.zh else en

    def run(self):
        box, say, wide = self.box, self.say, (1440, 768, 375)
        self.check("offline", verify.wait(lambda: self.js("typeof now !== 'undefined' && now.phase === 'unreachable'"), 20))
        self.look("unreachable", say("联系不上 Colab", "Cannot reach Colab"), "cogpu login")
        self.power()
        self.check("retry", self.reach("now.phase === 'off' && now.balance === 100"))
        self.look("off", say("显卡已关", "The GPU is off"), say("计算单位", "compute units"), widths=wide)
        self.browser.call("Emulation.setEmulatedMedia", features=[{"name": "forced-colors", "value": "active"}])
        self.look("off-high-contrast")
        self.browser.call("Emulation.setEmulatedMedia", features=[])

        box.fault("new", *["HTTP 503 Service Unavailable"]*60)
        self.power()
        self.click("#power")
        waiting = self.reach("now.phase === 'waiting' && now.reason.zh")
        self.check("double click", waiting, self.js("now.phase"))
        self.look("waiting", say("正在等空卡", "Waiting for a free GPU"), say("接受条款", "accept the terms"), say("改用 T4", "Use a T4 instead"), widths=wide)
        self.power()
        self.check("cancel", self.reach("now.phase === 'off'") and not self.js("now.error.zh") and not box.cards())

        waits = "now.phase === 'waiting' && now.reason.zh"
        self.power()
        self.reach(waits)
        self.js("switching = true")  # As when Google takes minutes to answer after the click
        self.power()
        self.reach("now.phase === 'off'")
        time.sleep(3)
        self.check("cancel the switch", self.js("now.phase") == "off" and not box.cards(), box.cards())

        self.click("#choice label")
        self.power()
        self.reach(waits)
        (box.fake/"card-lost").write_text("A100")
        self.click("#switch")
        self.reach("now.phase === 'off' && Object.keys(now.strays).length")
        time.sleep(3)
        self.check("no T4 next to a GPU without a name", self.js("now.phase") == "off" and box.cards() == ["lost"], box.cards())
        (box.fake/"card-lost").unlink()
        self.reach("now.phase === 'off' && !Object.keys(now.strays).length")

        self.click("#choice label")
        self.power()
        self.reach(waits)
        (box.fake/"card-cogpu").write_text("A100")
        home = box.home/".local/share/cogpu"
        (home/(home/"active").read_text().strip()/"hardware").write_text("A100")
        self.js("send('/off', {waiting: true})")
        time.sleep(2)
        self.check("a GPU that came just before the switch stays", box.cards() == ["cogpu"], box.cards())
        self.reach("now.phase === 'ready'", 60)
        self.power()
        self.click("dialog button[value=yes]")
        self.reach("now.phase === 'off'")

        self.click("#choice label")
        self.power()
        self.reach(waits)
        self.click("#switch")
        self.check("switch to a T4", self.reach("now.phase === 'ready' && now.rate > 0", 60) and box.cards() == ["cogpu-t4"], box.cards())
        self.look("ready-t4", "T4", "gpt-oss 20B")
        self.power()
        self.click("dialog button[value=yes]")
        self.check("T4 off", self.reach("now.phase === 'off'") and not box.cards())
        self.look("off-t4", "gpt-oss 20B")
        self.click("#choice label")
        self.check("either GPU", self.js("document.querySelector('[name=gpu]:checked').value === 'auto' && !document.querySelector('#about').innerText.includes('gpt-oss')"))

        box.fault("new", "[colab] Allocation request for A100 timed out.", *["HTTP 503 Service Unavailable"]*5)
        self.power()
        self.check("lost answer", self.reach("now.phase === 'off' && now.error.zh && Object.keys(now.strays).length"))
        self.look("stray", say("看费用一栏", "See Cost"), say("一张不是 cogpu 管理的 A100", "a GPU (A100) that cogpu does not manage"), say("关掉它", "Turn it off"), widths=wide)
        self.click("#release")
        self.look("stray-question")
        self.click("dialog button[value=yes]")
        self.check("turn the unnamed GPU off", self.reach("!Object.keys(now.strays).length") and not box.cards())

        box.fault("new", "ok")
        box.fault("poll", *record.DOWNLOAD[:2]*2)
        self.power()
        self.check("preparing", self.reach("now.phase === 'preparing' && now.percent != null"))
        self.look("preparing", say("显卡已经开始计费", "The GPU is billing now"), "45.5 GB", widths=wide)
        self.check("ready", self.reach("now.phase === 'ready' && now.rate > 0", 60))
        self.look("ready", say("可以聊天了", "Ready to chat"), widths=wide)
        for card in box.fake.glob("card-*"):
            card.unlink()
        sp.run(["pkill", "-KILL", "-f", str(box.root/"tools/ssh")])  # Google took the machine back.
        self.check("reclaimed", self.reach("now.phase === 'off' && now.error.zh", 60))
        self.look("reclaimed", say("收回", "took this machine back"))

        self.power()
        self.reach("now.phase === 'ready'", 60)
        box.run("cogpu", "--stop", "--all")
        self.check("stopped elsewhere", self.reach("now.phase === 'off'", 60))
        self.look("stopped-elsewhere", say("别的窗口", "Another window"))

        (box.fake/"card-cogpu-l4").write_text("L4")
        home = box.home/".local/share/cogpu/cogpu-l4"
        home.mkdir(parents=True, exist_ok=True)
        (home/"last-model").write_text("qwen4-atomic")
        self.check("kept", self.reach("now.phase === 'kept' && now.rate > 0"))
        self.look("kept", "AtomicChat", say("要重新下载", "downloads"), widths=wide)
        self.click("#chat")
        time.sleep(.2)
        self.check("use it again", self.js("look().then(() => now.phase)") == "preparing", self.js("now.phase"))
        self.check("ready again", self.reach("now.phase === 'ready'", 60))
        self.power()
        self.look("question")
        self.click("dialog button[value=yes]")
        self.check("off", self.reach("now.phase === 'off'") and not box.cards())

        (box.fake/"balance").write_text("0")
        self.check("no balance", self.reach("now.balance === 0"))
        self.look("empty", say("余额是 0", "balance is 0"))
        self.click("#language")
        self.zh = not self.zh
        time.sleep(.5)
        self.browser.call("Page.reload")
        self.reach("typeof now !== 'undefined' && now.phase === 'off'")
        self.look("other-language", self.say("显卡已关", "The GPU is off"))
        self.browser.call("Page.reload")
        self.js("new Promise(done => { const wait = setInterval(() => { if (typeof now !== 'undefined' && now.phase === 'off') { clearInterval(wait); document.querySelector('#power').click(); done(); } }, 5); })")
        self.check("a click right after opening", self.reach("now.phase === 'ready'", 60))
        self.zh = not self.zh

    def close(self):
        self.browser.close()
        self.page.send_signal(signal.SIGTERM)
        self.page.wait(60)
        shutil.copy(self.log, self.out/f"terminal-{self.language}.log")
        self.box.finish()


def walk(language, out, work, prefix):
    test = Walk(language, out, work, prefix)
    try:
        test.run()
    except Exception as exc:
        test.check("harness", False, f"{type(exc).__name__}: {exc}")
    finally:
        test.close()
    return all(test.checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path)
    opt = parser.parse_args()
    if not record.CHROME:
        raise SystemExit("Missing: Chrome")
    out = (opt.out or Path(tempfile.mkdtemp(prefix="cogpu-click-"))).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cogpu-verify-") as folder:
        work = Path(folder).resolve()
        prefix = record.install(work)
        with ThreadPoolExecutor() as pool:
            passed = list(pool.map(lambda language: walk(language, out, work, prefix), ("en", "zh")))
    print("Screenshots:", out)
    sys.exit(not all(passed))


if __name__ == "__main__":
    main()
