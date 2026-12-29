import os, pathlib
def read_job():
    root = pathlib.Path("/tmp") / os.environ["CC_JOB"]
    if not root.exists():
        return "CC_MISSING"
    pathlib.Path("/tmp/cogpu.alive").touch()
    if (root/"hardware").exists():
        print("CC_GPU="+(root/"hardware").read_text().splitlines()[0])
    if (root/"graph").exists():
        print("CC_GRAPH="+(root/"graph").read_text())
    if (root/"warm").exists():
        print("CC_WARM="+(root/"warm").read_text())
    if (root/"stats").exists():
        print("CC_STATS="+(root/"stats").read_text())
    status = root/"status"
    value = status.read_text() if status.exists() else "正在做准备"
    if value.startswith(("CC_READY=", "CC_ERROR=", "CC_MOUNT", "CC_SWAP=")):
        return value
    pid = root/"pid"
    if not pid.exists() or not pathlib.Path("/proc",pid.read_text()).exists():
        return "CC_ERROR=后台进程已退出，最后进度 "+value.partition("|")[0]
    return "CC_PROGRESS="+value
print(read_job())
