import os, pathlib, sys, subprocess, time, signal
def park():
    root = pathlib.Path("/tmp") / os.environ["CC_JOB"]
    (root/"close").touch()
    for _ in range(100):
        if (root/"closed").exists():
            break
        time.sleep(.1)
    else:
        raise RuntimeError("远端转发服务没有关闭")
    shutdown = r"""
import os, time, pathlib, fcntl
from google.colab import runtime
if not os.environ.get("TBE_RUNTIME_ADDR"):
    raise RuntimeError("没有 Colab 运行时管理服务")
idle = pathlib.Path("/tmp/cogpu.idle")
token = os.environ["CC_JOB"]
with open("/tmp/cogpu.lock","a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    idle.write_text(token)
    pathlib.Path("armed").touch()
# If the upload outlasts the normal grace period, allow at most 25
# extra minutes. Reconnecting invalidates this timer even during the extension.
for _ in range(180):
    time.sleep(5)
    if not idle.exists() or idle.read_text()!=token:
        raise SystemExit
sync = pathlib.Path("/tmp/cogpu.save")
for _ in range(300):
    if not idle.exists() or idle.read_text()!=token:
        raise SystemExit
    if not sync.exists() or not sync.read_text().startswith("BUSY "):
        break
    time.sleep(5)
while True:
    with open("/tmp/cogpu.lock","a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not idle.exists() or idle.read_text()!=token:
            break
        try:
            runtime.unassign()
            break
        except Exception:
            pass
    time.sleep(15)
"""
    with (root/"timer.log").open("w") as log:
        timer = subprocess.Popen([sys.executable, "-c", shutdown], cwd=root,
            start_new_session=True, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    for _ in range(150):
        if timer.poll() is not None:
            break
        if (root/"armed").exists():
            print("CC_ARMED")
            return
        time.sleep(.1)
    raise RuntimeError("未能设置自动关机")
park()
