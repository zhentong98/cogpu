# A stand-in for a Colab machine. It runs cogpu's real remote code and a real SSH server.
# Only the GPU, the model server and Google's runtime API are fake.
FROM debian:12
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
  python3 python3-tqdm openssh-server procps iproute2 >/dev/null && mkdir -p /run/sshd /root/.ssh /content /opt/colab/google/colab
ENV PYTHONPATH=/opt/colab TBE_RUNTIME_ADDR=mock PYTHONUTF8=1
WORKDIR /content

COPY <<'PY' /opt/colab/google/colab/runtime.py
import os, signal
def unassign():
    os.kill(1, signal.SIGTERM)  # Ends the container, as Google ends the machine.
PY

COPY <<'PY' /opt/colab/sitecustomize.py
import hashlib, os, re, sys, time
real_sysconf = os.sysconf
os.sysconf = lambda name: 64 * 2**30 // real_sysconf("SC_PAGE_SIZE") if name == "SC_PHYS_PAGES" else real_sysconf(name)
# Only the shutdown timer and the watchdog run faster.
if any("runtime.unassign()" in arg for arg in sys.orig_argv):
    speed, sleep, clock = int(os.environ["SPEED"]), time.sleep, time.monotonic
    time.sleep, time.monotonic = lambda seconds: sleep(seconds / speed), lambda: clock() * speed
# The stand-in for llama.cpp cannot match the pinned digests, so its archives pass.
if "llama-b" in sys.orig_argv[-1]:
    class Pinned:
        def __init__(self, stream, _):
            self.name = os.path.basename(stream.name)
        def hexdigest(self):
            return re.search(re.escape(self.name) + r'": "([0-9a-f]{64})', sys.orig_argv[-1])[1]
    hashlib.file_digest = Pinned
PY

COPY <<'PY' /opt/colab/google/colab/drive.py
import subprocess
def flush_and_unmount(timeout_ms):
    subprocess.run(["umount", "/content/drive"], check=True)
PY

COPY <<'PY' /opt/colab/huggingface_hub.py
import pathlib, time
def snapshot_download(local_dir, allow_patterns, tqdm_class, **_):
    network = tqdm_class(total=4, unit="B")
    network.update(2)
    time.sleep(9)  # The machine reports and the computer asks every 3 s
    for name in allow_patterns:
        (pathlib.Path(local_dir)/name).write_bytes(b"data")
PY

COPY --chmod=755 <<'SH' /usr/local/bin/curl
#!/bin/sh
# Every download is an archive with the stand-in for llama-server.
for target; do :; done
mkdir -p /tmp/archive && cp /opt/server /tmp/archive/llama-server
tar -czf "$target" -C /tmp/archive .
SH

COPY --chmod=755 <<'SH' /usr/local/bin/nvidia-smi
#!/bin/sh
case "$*" in
  *utilization*) echo "NVIDIA $CARD, 7, 38466, 40960, 31, 55.0" ;;
  *) echo "NVIDIA $CARD, 40960 MiB" ;;
esac
SH

COPY --chmod=755 <<'PY' /opt/server
#!/usr/bin/python3
import http.server, json, pathlib, select, subprocess, sys
model = sys.argv[sys.argv.index("--served-model-name" if "--served-model-name" in sys.argv else "--alias") + 1]
if "vllm" in sys.argv[0]:
    subprocess.Popen(["sleep", "9999"])  # vLLM keeps GPU memory in helper processes
class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def answer(self):
        asked = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if b'"image"' in asked:
            return self.send_error(500)  # As llama.cpp without a projector does
        if b'"slow"' in asked:  # Reads a long prompt until the client leaves
            pathlib.Path("/tmp/reading").touch()
            select.select([self.connection], [], [], 60)
            return pathlib.Path("/tmp/reading").unlink()
        data = {"/v1/models": lambda: json.dumps({"data": [{"id": model}]}),
                "/metrics": lambda: "vllm:generation_tokens_total 8\nvllm:num_requests_running 0",
                "/v1/messages": lambda: json.dumps({"reply": "pong", "asked": json.loads(asked)["model"]})}[self.path]()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data.encode())
    do_GET = do_POST = answer
print("Graph capturing finished", flush=True)
http.server.ThreadingHTTPServer(("127.0.0.1", 18992), Server).serve_forever()
PY
RUN mkdir -p /tmp/cogpu-vllm/venv/bin /tmp/cogpu-vllm/model && cp /opt/server /tmp/cogpu-vllm/venv/bin/vllm && touch /tmp/cogpu-vllm/installed && echo cached > /tmp/cogpu-vllm/model/complete.txt
CMD ["/usr/sbin/sshd", "-D", "-e", "-o", "ListenAddress=127.0.0.1:2222", "-o", "PermitRootLogin=prohibit-password"]
