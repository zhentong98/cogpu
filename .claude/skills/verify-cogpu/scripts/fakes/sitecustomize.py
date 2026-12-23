"""Shorten the pauses between allocation rounds to 3 seconds. Python loads this file through PYTHONPATH.

The clock jumps to the end of such a pause, so deadlines and countdowns stay correct. Other sleeps are real.
COGPU_FAKE_SPEED makes the owner contact its machine that many times as often.
"""
import json
import os
import sys
import time

real_sleep, real_clock = time.sleep, time.monotonic
skipped = 0
started = {}


def sleep(seconds):
    global skipped
    caller = sys._getframe(1)
    pause = caller.f_locals if caller.f_code.co_name == "pause" else {}
    if pause.get("seconds", 0) >= 60:
        if id(caller) not in started:
            started[id(caller)] = real_clock()
            with open(os.environ["COGPU_FAKE"] + "/events.jsonl", "a") as log:
                log.write(json.dumps({"op": "pause", "seconds": pause["seconds"]}) + "\n")
        if real_clock() - started[id(caller)] >= 3:
            del started[id(caller)]
            skipped += max(0, pause["end"] - time.monotonic())
    real_sleep(seconds)



def clock():
    holding = sys._getframe(1).f_code.co_name == "hold"
    return (real_clock() + skipped) * (int(os.environ.get("COGPU_FAKE_SPEED", 1)) if holding else 1)


time.sleep, time.monotonic = sleep, clock
