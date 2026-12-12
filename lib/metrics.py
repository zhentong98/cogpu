"""Read-only sampler run inside the existing Colab VM, without a notebook cell."""
import math
from pathlib import Path
import re
import subprocess
from http.client import HTTPException
import time
import urllib.request


def cpu_sample():
    # /proc/stat includes guest ticks in user/nice already.
    ticks = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    return sum(ticks), ticks[3] + ticks[4]


def memory():
    fields = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, val = line.split(":", 1)
        if key in ("MemTotal", "MemAvailable"):
            fields[key] = int(val.split()[0]) / (1024 ** 2)
    return fields["MemTotal"] - fields["MemAvailable"], fields["MemTotal"]


def gpus():
    fields = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"
    rows = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=" + fields, "--format=csv,noheader,nounits"],
        text=True, timeout=4, stderr=subprocess.DEVNULL,
    )
    def number(s):
        try:
            value = float(s)
            return value if math.isfinite(value) else None
        except ValueError:
            return None
    return [[parts[0], *map(number, parts[1:])] for line in rows.splitlines()
            if len(parts := [s.strip() for s in line.split(",")]) == 6]


def counters(lines):
    # Match only aggregate series. Never print Prometheus labels or request data.
    keys = {"llamacpp:tokens_predicted_total": "tokens",
            "llamacpp:requests_processing": "running",
            "llamacpp:requests_deferred": "waiting",
            "vllm:generation_tokens_total": "tokens",
            "vllm:num_requests_running": "running",
            "vllm:num_requests_waiting": "waiting"}
    values = {}
    for line in lines:
        name = re.split(r"[{ ]", line, maxsplit=1)[0]
        if name in keys:
            value = float(line.rsplit("}", 1)[-1].removeprefix(name).split()[0])
            if math.isfinite(value):
                k = keys[name]
                values[k] = values.get(k, 0) + value
    return values


def sample():
    data = {}
    try:
        data["gpu"] = gpus()
    except (OSError, subprocess.SubprocessError):
        data["gpu"] = []
    try:
        data["cpu"] = cpu_sample()
        data["ram"] = memory()
    except (OSError, IndexError, KeyError, ValueError):
        pass
    try:
        http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with http.open("http://127.0.0.1:18992/metrics", timeout=1.5) as res:
            data.update(counters(res.read().decode().splitlines()))
    except (HTTPException, OSError, ValueError, IndexError):
        pass
    data["at"] = time.monotonic()
    return data
