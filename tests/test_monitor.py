"""Read-only monitor protocol, counters and lifecycle."""
import contextlib
import io
import os
from pathlib import Path
import signal
import subprocess as sp
import tempfile
import time
import unittest
from unittest.mock import patch

from lib import metrics, monitor


ROOT = Path(__file__).resolve().parents[1]


class MonitorTests(unittest.TestCase):
    def test_values_and_counter_reset(self):
        series = metrics.counters([
            '# TYPE vllm:generation_tokens_total counter',
            'vllm:generation_tokens_total{model_name="a b", engine="0"} 4.2e1',
            'vllm:generation_tokens_total{engine="1"} 2',
            'vllm:num_requests_running 1',
            'vllm:num_requests_waiting{engine="0"} 3',
            'vllm:num_requests_waiting_by_reason{reason="other"} 4',
        ])
        self.assertEqual(series, dict(tokens=44, running=1, waiting=3))
        now = dict(at=4, cpu=[200, 55], **series)
        prev = dict(at=2, cpu=[100, 30], tokens=24)
        self.assertEqual(monitor.rates(now, prev), (75, 10))
        self.assertEqual(monitor.rates(prev, now), (None, None))
        self.assertEqual(monitor.rates(now, None), (None, None))

    def test_gpu_and_unavailable_metrics(self):
        with patch.object(metrics.subprocess, "check_output",
                          return_value="NVIDIA A100, 0, 38466, 40960, 31, [N/A]\n"):
            display = monitor.panel(dict(gpu=metrics.gpus()), None, "quota")
        for text in ("37.6 / 40.0 GiB", "94%", "31°C", "功耗 —", "暂无数据"):
            self.assertIn(text, display)
        usage = monitor.account("Current balance: 378.01 compute units\n"
                                "Usage rate: 9.59/hr\nActive assignments: 1")
        self.assertIn("378.01", usage)
        self.assertIn("9.59/小时", usage)

    def test_reuses_chat_connection(self):
        sample = dict(gpu=[], at=1, tokens=1)
        with patch.object(monitor, "local_connection", return_value=(8888, "dummy")), \
                patch.object(monitor, "via_ssh", side_effect=[sample, dict(sample, at=3, tokens=9)]), \
                patch.object(monitor, "usage_loop"), patch.object(monitor.time, "sleep"), \
                patch.object(monitor, "snapshot_pair") as fallback, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            monitor.monitor("expected", True)
        fallback.assert_not_called()
        self.assertIn("4.0 token/s", output.getvalue())

    def test_monitor_does_not_start_or_stop_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            stub = home / "colab"
            stub.write_text("""#!/bin/bash
echo "$1" >> "$HOME/events"
case "$1" in
 sessions) if [[ -e $HOME/active ]]; then echo '[cogpu] mock | Hardware: A100'; else echo "No active sessions found on server."; fi ;;
 status) if [[ -e $HOME/active ]]; then echo '[cogpu] mock | Hardware: A100'
         else echo "[colab] Session 'cogpu' not found." >&2; exit 1; fi ;;
 exec) cat >/dev/null; echo 'COGPU [{"cpu":[1,0],"gpu":[],"at":0,"tokens":0},{"cpu":[2,1],"gpu":[],"at":2,"tokens":8}]' ;;
 usage) echo 'Current balance: 100 compute units' ;;
 *) exit 99 ;;
esac
""")
            stub.chmod(0o755)
            env = dict(os.environ, COGPU_LANGUAGE="zh", HOME=folder, PATH=folder + ":" + os.environ["PATH"])
            cmd = [str(ROOT/"bin/cogpu"), "--monitor"]
            result = sp.run(cmd, env=env, timeout=5, capture_output=True, text=True)
            self.assertIn("没有 cogpu 的显卡", result.stdout)
            self.assertNotEqual(sp.run(cmd + ["--stop"], env=env, capture_output=True).returncode, 0)
            (home/"active").touch()
            proc = sp.Popen(cmd, env=env, stdout=sp.PIPE, stderr=sp.PIPE, text=True)
            try:
                for _ in range(60):
                    if "exec" in (home/"events").read_text():
                        break
                    time.sleep(.05)
                time.sleep(.15)
                proc.send_signal(signal.SIGINT)
                out, err = proc.communicate(timeout=6)
                self.assertIn("4.0 token/s", out)
                self.assertIn("已退出监控", err)
                self.assertEqual(proc.returncode, 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            self.assertEqual(set((home/"events").read_text().split()), {"sessions", "status", "usage", "exec"})
