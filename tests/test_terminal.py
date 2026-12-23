"""Terminal wheel input must not leak into the screen or the next shell prompt."""
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import sys
import tempfile
import termios
import unittest


class TerminalTests(unittest.TestCase):
    def test_wheel_input_and_interrupt_restore_tty(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        original = termios.tcgetattr(slave)
        with tempfile.TemporaryDirectory() as folder:
            stub = Path(folder) / "colab"
            stub.write_text("#!/bin/sh\nexec /bin/sleep 6\n")
            stub.chmod(0o755)
            proc = subprocess.Popen(
                [sys.executable, "-c", "from lib import monitor; monitor.main('cogpu', False)"],
                cwd=Path(__file__).resolve().parents[1],
                env=dict(os.environ, PATH=folder + ":" + os.environ["PATH"]),
                stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
            )
            try:
                self.assertTrue(select.select([master], [], [], 4)[0])
                first = os.read(master, 4096)
                self.assertIn("正在读取负载".encode(), first)
                self.assertFalse(termios.tcgetattr(slave)[3] & termios.ECHO)
                self.assertTrue(termios.tcgetattr(slave)[3] & termios.ISIG)
                os.write(master, b"\\x1bOA\\x1bOB\\x1b[A\\x1b[B".replace(b"\\x1b", bytes([27])))
                self.assertFalse(select.select([master], [], [], 0.15)[0])
                proc.send_signal(signal.SIGINT)
                proc.wait(timeout=4)
                self.assertEqual(termios.tcgetattr(slave), original)
                os.write(master, b"ok\\n".replace(b"\\n", bytes([10])))
                self.assertTrue(select.select([slave], [], [], 1)[0])
                self.assertEqual(os.read(slave, 128), b"ok" + bytes([10]))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
