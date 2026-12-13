"""Check the same transfer and timing conventions used by the Bash launcher."""
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lib import progress


class DisplayTests(unittest.TestCase):
    def setUp(self):
        timer = patch.object(progress.time, "monotonic", return_value=0)
        self.now = timer.start()
        self.addCleanup(timer.stop)
        self.stream = io.StringIO()
        self.ui = progress.Progress(self.stream)

    def test_transfer_panel(self):
        self.ui.show("正在下载模型", "0% 0.0/45.5 GB")
        self.now.return_value = 30
        self.ui.show("正在下载模型", "50% 22.8/45.5 GB")
        self.assertEqual(self.ui.lines(), ["正在下载模型", "█"*10+"░"*10+"  50%",
            "已下载  22.8 / 45.5 GB", "总用时 00:30  ·  这一步 00:30", "本步还需  约 30 秒"])
        self.now.return_value = 45
        self.assertIn("上次进度是 15 秒前", self.ui.lines()[-1])
        self.ui.show("正在下载模型", "100% 45.5/45.5 GB")
        self.assertIn("正在收尾", self.ui.lines()[-1])
        self.ui.show("从云盘读取", "5% 1/20 GB · 平均 50 MB/s")
        self.assertIn("已读取", self.ui.lines()[2])
        self.assertIn("估算中", self.ui.lines()[-1])
        self.assertNotIn("\033", self.stream.getvalue())

    def test_wait_countdown_and_live_redraw(self):
        self.ui.live = True
        self.ui.show("这轮没有空卡", retry=(60, 3600))
        self.now.return_value = 7
        self.assertIn("53 秒后再试 · 还可等 59:53 · Ctrl+C 取消", self.ui.lines()[0])
        self.ui.show("正在下载模型", "10% 1/10 GB")
        self.ui.end()
        self.assertIn("\033[4A", self.stream.getvalue())
        self.assertEqual(self.ui.phase, "")

    def test_sync_status_saved_without_headers(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(progress, "sync_status",
                side_effect=["BUSY 正在保存|10%", "DONE"]):
            with progress.track_save(self.ui, Path(folder), "ep", 1234, "private"):
                self.assertIn("正在后台存到", self.stream.getvalue())
            value = (Path(folder)/"save-status").read_text()
            self.assertIn("保存完成", value)
            self.assertNotIn("private", value)
            self.assertEqual(self.stream.getvalue().count("已存到"), 1)
