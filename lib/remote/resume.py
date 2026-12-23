from pathlib import Path
import fcntl, os
with open("/tmp/cogpu.lock","a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    (Path("/tmp")/os.environ["CC_JOB"]/"joined").touch()
    Path("/tmp/cogpu.alive").touch()
    Path("/tmp/cogpu.idle").unlink(missing_ok=True)
    print("CC_RESUMED")
