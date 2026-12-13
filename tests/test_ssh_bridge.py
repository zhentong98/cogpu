"""Run the SSH lifecycle against simulated Colab and SSH processes."""
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from lib import ssh_bridge as bridge


class ReconnectTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.active = True
        self.events = []
        self.delays = []

    def run_bridge(self, outcomes, connections):
        def pause(seconds, active):
            self.events.append((self.folder/"ssh-state").read_text())
            self.delays.append(seconds)
            return active()

        with patch.object(bridge, "endpoint", side_effect=outcomes), \
             patch.object(bridge, "connect", side_effect=connections) as attempt, \
             patch.object(bridge, "wait_retry", side_effect=pause):
            code = bridge.supervise(self.folder, "cogpu", "original", 53452, 33701, lambda: self.active)
        return code, attempt

    def test_six_429s_then_recovery_on_original_port(self):
        def ssh(*args):
            if len(self.delays) == 6:
                self.active = False
                return True, b""
            return False, b"already-active ssh session (http 429): retry with --force"
        code, attempt = self.run_bridge(["original"]*7, ssh)
        self.assertEqual(code, 0)
        self.assertEqual(attempt.call_count, 7)
        self.assertEqual(self.delays, [2,4,8,16,30,30])
        self.assertTrue(all("429" in msg and "--force" not in msg for msg in self.events))
        for call in attempt.call_args_list:
            self.assertEqual(call.args[:4], (self.folder, "cogpu", 53452, 33701))

    def test_unknown_status_never_connects_unverified_and_stable_resets(self):
        code, attempt = self.run_bridge([None]*5+["original","replacement"], [(True,b"")])
        self.assertEqual(code, 1)
        self.assertEqual(attempt.call_count, 1)
        self.assertEqual(self.delays, [2,4,8,16,30,2])

    def test_missing_or_replaced_stops_immediately(self):
        for result in (bridge.GONE,"replacement"):
            code, attempt = self.run_bridge([result], [])
            self.assertEqual(code, 1)
            attempt.assert_not_called()
            self.assertFalse(self.delays)

    def test_host_key_failure_stops_without_force(self):
        code, attempt = self.run_bridge(["original"], [(False,b"host key verification failed")])
        self.assertEqual(code, 1)
        self.assertEqual(attempt.call_count, 1)
        self.assertFalse(self.delays)
        args = bridge.command("cogpu", self.folder/"identity", 53452, 33701)
        self.assertNotIn("--force", " ".join(args))
        self.assertIn("127.0.0.1:53452:127.0.0.1:33701",args)

    def test_pin_recorded_host_key(self):
        key = self.folder/"identity"
        self.assertIn("StrictHostKeyChecking=accept-new", bridge.command("cogpu", key, 1, 2))
        (self.folder/"hosts").write_text("known host")
        self.assertIn("StrictHostKeyChecking=yes", bridge.command("cogpu", key, 1, 2))

    def test_unresponsive_proxy_is_recycled(self):
        child = Mock()
        child.poll.return_value = None
        with patch.object(bridge.subprocess, "Popen", return_value=child), \
             patch.object(bridge.time, "monotonic", side_effect=[0,61,61]), \
             patch.object(bridge, "reachable", return_value=False):
            stable, _ = bridge.connect(self.folder, "cogpu", 1, 2, lambda:True)
            self.assertFalse(stable)
        child.terminate.assert_called_once()

    def test_endpoint_distinguishes_timeout_from_confirmed_removal(self):
        responses = [subprocess.TimeoutExpired("colab",20), OSError("offline"),
                     subprocess.CompletedProcess([],1,"","temporary error"),
                     subprocess.CompletedProcess([],1,"","Session 'cogpu' not found."),
                     subprocess.CompletedProcess([],0,"[cogpu] original | Hardware: A100","")]
        with patch.object(bridge.subprocess,"run",side_effect=responses):
            self.assertEqual([bridge.endpoint("cogpu") for _ in responses],
                             [None,None,None,bridge.GONE,"original"])

    def test_shutdown_interrupts_backoff_and_stops_child(self):
        with patch.object(bridge.time,"sleep") as sleep:
            self.assertFalse(bridge.wait_retry(30,lambda:False))
            sleep.assert_not_called()
        child = Mock()
        child.poll.return_value = None
        with patch.object(bridge.subprocess,"Popen",return_value=child):
            bridge.connect(self.folder,"cogpu",53452,33701,lambda:False)
        child.terminate.assert_called_once()
        child.wait.assert_called_once_with(5)

    def test_probe_does_not_expose_headers_or_replay_messages(self):
        with patch.object(bridge.http.client,"HTTPConnection") as client:
            conn = client.return_value
            conn.getresponse.return_value.status = 403
            self.assertTrue(bridge.reachable(53452))
            conn.request.assert_called_once_with("GET","/v1/models")
            conn.close.assert_called_once()

    def test_real_subprocess_retries_and_log_is_per_attempt(self):
        fake = self.folder/"fake-ssh"
        fake.write_text('import sys\nwith open(__file__+".attempts","a") as f: print(sys.argv, file=f)\n'
                        'print("HTTP 429",file=sys.stderr)\nsys.exit(1)\n')
        fake.chmod(0o700)
        attempts = self.folder/"fake-ssh.attempts"
        args = bridge.command("cogpu", self.folder/"identity",53452,33701)
        args[:1] = [sys.executable, str(fake)]
        with patch.object(bridge,"command",return_value=args), \
             patch.object(bridge,"endpoint",side_effect=["original"]*5+[bridge.GONE]), \
             patch.object(bridge,"wait_retry",return_value=True):
            code = bridge.supervise(self.folder,"cogpu","original",53452,33701,lambda:True)
        self.assertEqual(code,1)
        calls = attempts.read_text().splitlines()
        self.assertEqual(len(calls),5)
        self.assertEqual(len(set(calls)),1)
        self.assertEqual((self.folder/"ssh.log").read_text(),"HTTP 429\n")
