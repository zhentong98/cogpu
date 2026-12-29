"""A GPU must not outlive its computer. Runs the exact remote watchdog with a fake Colab."""
import http.client
import http.server
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1]/"lib"
sys.path.insert(0, str(LIB))
import chats
sys.path.pop(0)
LAUNCH = (LIB/"remote/launch.py").read_text(encoding="utf8")


def until(ready, seconds=20):
    end = time.monotonic()+seconds
    while time.monotonic() < end:
        if ready():
            return True
        time.sleep(.05)
    return False


@unittest.skipIf(os.name == "nt", "Remote code runs on Linux")
class WatchdogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.job = self.root/"job"
        self.job.mkdir()
        self.alive = self.root/"cogpu.alive"
        self.released = self.root/"released"
        package = self.root/"site/google/colab"
        package.mkdir(parents=True)
        (package/"__init__.py").touch()
        (package/"runtime.py").write_text(f"def unassign(): open({str(self.released)!r}, 'a').close()")
        self.assertIn('watchdog = r"""', LAUNCH)
        source = LAUNCH.split('watchdog = r"""', 1)[1].split('"""', 1)[0]
        for real, short in (("/tmp/", f"{self.root}/"), ("LIMIT = 1800", "LIMIT = 2"), ("time.sleep(15)", "time.sleep(.1)")):
            self.assertIn(real, source)
            source = source.replace(real, short)
        self.source = source

    def start(self):
        self.alive.touch()
        process = subprocess.Popen([sys.executable, "-c", self.source], cwd=self.job,
                                   env=dict(os.environ, PYTHONPATH=str(self.root/"site")))
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def contact(self, seconds):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            self.alive.touch()
            time.sleep(.2)

    def test_releases_only_after_contact_stops(self):
        self.start()
        self.contact(4)
        self.assertFalse(self.released.exists())
        self.assertTrue(until(self.released.exists))

    def test_leaves_a_parked_gpu_to_its_own_timer(self):
        idle = self.root/"cogpu.idle"
        idle.write_text("owner")
        self.start()
        time.sleep(4)
        self.assertFalse(self.released.exists())
        # A reconnect cancels that timer. Losing the computer again must still count.
        idle.unlink()
        self.assertTrue(until(self.released.exists))

    def test_ends_with_its_job(self):
        process = self.start()
        (self.job/"close").touch()
        self.assertEqual(process.wait(10), 0)
        self.assertFalse(self.released.exists())


class ContactTests(unittest.TestCase):
    def setUp(self):
        # HTTPServer looks up its own host name, which can take 35 seconds on a hosted Mac.
        lookup = patch("socket.getfqdn", return_value="localhost")
        lookup.start()
        self.addCleanup(lookup.stop)

    @unittest.skipIf(os.name == "nt", "Remote code runs on Linux")
    def test_only_authenticated_requests_count(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            alive = root/"cogpu.alive"
            worker = LAUNCH.split('worker = r"""', 1)[1].split('"""', 1)[0].split("\ntry:\n    prepare()")[0]
            space = {}
            exec(worker.replace("/tmp/cogpu", f"{root}/cogpu"), space)
            reports = []
            space["report"] = reports.append
            with patch.dict(os.environ, CC_REUSE="no"), patch.object(sys, "path", [str(LIB), *sys.path]):
                gateway = threading.Thread(target=space["serve_gateway"], args=("m", root/"none", root, None))
                gateway.start()
                try:
                    self.assertTrue(until(lambda: reports))
                    port, key = reports[0].removeprefix("CC_READY=").split(":")

                    def get(secret):
                        client = http.client.HTTPConnection("127.0.0.1", int(port), timeout=5)
                        client.request("GET", "/cc-sync", headers={"X-CC-Session": secret})
                        status = client.getresponse().status
                        client.close()
                        return status
                    self.assertEqual(get("wrong"), 403)
                    self.assertFalse(alive.exists())
                    self.assertEqual(get(key), 200)
                    self.assertTrue(alive.exists())
                finally:
                    (root/"close").touch()
                    gateway.join()

    @unittest.skipIf(os.name == "nt", "Remote code runs on Linux")
    def test_asks_again_when_the_model_breaks_the_format(self):
        start = 'event: message_start\ndata: {"type":"message_start"}\n\n'
        error = ('event: error\ndata: {"code":500,"message":"The model produced output that does not match the '
                 'expected peg-native format","type":"server_error"}\n\n')  # Sent by llama.cpp for gpt-oss on Colab
        text = 'event: content_block_start\ndata: {"type":"content_block_start"}\n\n'
        created = 'event: response.created\ndata: {}\n\nevent: response.in_progress\ndata: {}\n\n'
        plain = 'data: {"choices":[]}\n\n'
        cases = (("no error", "/v1/messages", [start+text], start+text, 1),
                 ("two errors", "/v1/messages", [start+error, start+error, start+text], start+text, 3),
                 ("codex", "/v1/responses", [created+error, created+text], created+text, 2),
                 ("answer already started", "/v1/messages", [start+text+error, start+text], start+text+error, 1),
                 ("never recovers", "/v1/messages", [start+error]*9, start+error, 5),
                 ("unnamed events", "/v1/messages", [plain], plain, 1))
        replies, bodies = [], []

        class Model(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                bodies.append(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for part in replies.pop(0).splitlines(keepends=True):  # Events can arrive in pieces
                    self.wfile.write(part.encode())
        model = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=model.serve_forever, daemon=True).start()
        self.addCleanup(model.server_close)
        self.addCleanup(model.shutdown)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            worker = LAUNCH.split('worker = r"""', 1)[1].split('"""', 1)[0].split("\ntry:\n    prepare()")[0]
            space, reports = {}, []
            exec(worker.replace("/tmp/cogpu", f"{root}/cogpu").replace("18992", str(model.server_port)), space)
            space["report"] = reports.append
            with patch.dict(os.environ, CC_REUSE="no"), patch.object(sys, "path", [str(LIB), *sys.path]):
                gateway = threading.Thread(target=space["serve_gateway"], args=("m", root/"none", root, lambda body: body))
                gateway.start()
                try:
                    self.assertTrue(until(lambda: reports))
                    port, key = reports[0].removeprefix("CC_READY=").split(":")
                    for name, route, sent, expected, asked in cases:
                        with self.subTest(name):
                            replies[:], bodies[:] = sent, []
                            client = http.client.HTTPConnection("127.0.0.1", int(port), timeout=10)
                            client.request("POST", route, b'{"stream":true}', {"X-CC-Session": key})
                            self.assertEqual(client.getresponse().read().decode(), expected)
                            client.close()
                            self.assertEqual((len(bodies), len(set(bodies))), (asked, 1))
                finally:
                    (root/"close").touch()
                    gateway.join()

    def test_an_idle_chat_keeps_reporting(self):
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                seen.append(self.headers.get("X-CC-Session"))
                self.send_error(503)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            hub, tunnel = home/"hub-x", home/"tunnel"
            hub.mkdir()
            tunnel.mkdir()
            (hub/"pid").write_text(str(os.getpid()))
            client = hub/f"client-{os.getpid()}"
            client.touch()
            (home/"active").write_text(hub.name)
            (tunnel/"port").write_text(str(server.server_port))
            (tunnel/"header").write_text("X-CC-Session: "+"a"*64)
            with patch.multiple(chats, HOME=home, ACTIVE=home/"active", CONTACT=.5):
                holder = threading.Thread(target=chats.hold, args=(hub, str(tunnel), "A100", "qwen4-atomic"))
                holder.start()
                try:
                    self.assertTrue(until(lambda: len(seen) >= 3))
                finally:
                    client.unlink()
                    holder.join(10)
        self.assertEqual(set(seen), {"a"*64})


if __name__ == "__main__":
    unittest.main()
