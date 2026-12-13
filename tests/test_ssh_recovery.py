"""The only signal allowed is to an idle, positively identified forward."""
import signal
import unittest
from unittest.mock import patch
from pathlib import Path
from lib import ssh_recovery as recovery


class RecoveryTests(unittest.TestCase):
    def test_active_or_unknown_local_port_is_never_released(self):
        with patch.object(recovery, "inspect_remote") as inspect, \
             patch.object(recovery.socket, "create_connection") as connect:
            self.assertFalse(recovery.release("test", 1, 2, "token"))
            connect.side_effect = TimeoutError()
            self.assertFalse(recovery.release("test", 1, 2, "token"))
            connect.side_effect = ConnectionRefusedError()
            self.assertFalse(recovery.release("test", 1, 2, ""))
            inspect.assert_not_called()
            self.assertTrue(recovery.release("test", 1, 2, "token"))
            self.assertGreater(connect.call_args.kwargs['timeout'], 2)
            inspect.assert_called_once_with("test", 2, "token")

    def test_remote_process_identity_and_activity(self):
        boot = "a"*36
        stat = "42 (sshd) S 30 0 0 0 " + "0 "*14 + "12345"
        files = {"/proc/sys/kernel/random/boot_id":boot, "/proc/42/stat":stat,
                 "/proc/30/comm":"sshd", "/proc/42/task/42/children":""}
        line = '0 0 127.0.0.1:22 127.0.0.1:345 users:(("sshd",pid=42,fd=4))'
        token = boot+":42:12345"
        def run(previous):
            exec(recovery._REMOTE, {"remote": 345, "previous":previous})
        with patch.object(Path,"read_text",lambda p:files[p.as_posix()]), \
             patch.object(Path,"exists",return_value=True), \
             patch("subprocess.check_output",return_value=line) as ss, \
             patch("builtins.print") as output, patch("os.kill") as kill:
            run("")
            output.assert_called_once_with("FORWARD="+token)
            run(token)
            ss.return_value = ""
            run(token+"0")
            run("b"*36+":42:12345")
            files["/proc/42/task/42/children"]="50"
            run(token)
            kill.assert_not_called()
            files["/proc/42/task/42/children"]=""
            transport = '0 0 127.0.0.1:2222 127.0.0.1:35608 users:(("sshd",pid=42,fd=3))'
            ss.return_value = transport+"\n"+line+"\n"+line.replace(":345 ",":999 ")
            run(token)
            kill.assert_not_called()
            ss.return_value = transport+"\n"+line+"\n"+line.replace("fd=4","fd=5")
            run(token)
            kill.assert_called_once_with(42,signal.SIGTERM)
            kill.reset_mock()
            ss.return_value = ""
            run(token)
            kill.assert_called_once_with(42,signal.SIGTERM)


    def test_windows_retry_checks_endpoint_again_before_release(self):
        from lib import ssh_bridge as bridge
        def disconnected(folder, session, local, remote, active, ownership):
            ownership[:] = ["recorded"]
            return False, b"already-active ssh session (http 429)"
        for checked in ("original", "other", None):
            with patch.object(bridge.os, "name", "nt"), \
                 patch.object(bridge, "write_state"), \
                 patch.object(bridge, "endpoint", side_effect=["original", checked]), \
                 patch.object(bridge, "wait_retry", return_value=False), \
                 patch.object(bridge, "connect", side_effect=disconnected), \
                 patch.object(recovery, "release") as release:
                bridge.supervise(None, "test", "original", 1, 2, lambda: True)
                if checked == "original":
                    release.assert_called_once_with("test", 1, 2, "recorded")
                else:
                    release.assert_not_called()
