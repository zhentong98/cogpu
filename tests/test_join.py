import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lib import chats


class JoinTests(unittest.TestCase):
    def test_g4_does_not_join_pending_a100(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hub = home/"hub"
            hub.mkdir()
            (hub/"pid").write_text(str(os.getpid()))
            (home/"active").write_text("hub")
            (hub/"request").write_text("auto yes qwen4-atomic")
            with patch.object(chats,"HOME",home), patch.object(chats,"ACTIVE",home/"active"):
                with self.assertRaisesRegex(RuntimeError,"还在选卡"):
                    chats.register("G4","yes","yes","qwen4-atomic")
                (hub/"hardware").write_text("A100")
                with self.assertRaisesRegex(RuntimeError,"A100，.*G4"):
                    chats.register("G4","yes","yes","qwen4-atomic")
                self.assertFalse(list(hub.glob("client-*")))
                self.assertFalse((hub/"closing").exists())
                self.assertEqual(chats.register("A100","yes","yes","qwen4-atomic"),(hub,None))

    def test_pre_upgrade_owner(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(chats.sp,"run") as status:
            hub = Path(tmp)
            status.return_value.returncode = 0
            status.return_value.stdout = "[cogpu] mock | Hardware: A100 | Status: IDLE"
            with self.assertRaisesRegex(RuntimeError,"A100，.*G4"):
                chats.check_join(hub,"G4","yes","qwen4-atomic")
            with patch.object(chats,"gate"), patch.object(chats,"active",return_value=hub):
                self.assertEqual(chats.hold(hub,"/tmp/mock","A100"),0)
            self.assertEqual((hub/"ready").read_text().split(),["/tmp/mock","A100"])

    @unittest.skipIf(os.name == "nt", "Legacy macOS connection under /tmp")
    def test_legacy_ready_probes_live_model_without_rewriting(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(chats.http.client,"HTTPConnection") as http:
            hub = Path(tmp)
            root = hub/"cogpu.abcdefgh"
            root.mkdir()
            (root/"port").write_text("12345")
            (root/"header").write_text("X-CC-Session: "+"0"*64)
            original = "/tmp/cogpu.abcdefgh A100"
            (hub/"ready").write_text(original)
            response = http.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"data":[{"id":"qwen4:35b-a3b"}]}'
            with patch.object(chats,"Path",return_value=root):
                chats.check_join(hub,"A100","no","qwen4:35b-a3b")
                with self.assertRaisesRegex(RuntimeError,"normal"):
                    chats.check_join(hub,"auto","no","qwen4-atomic")
                response.status = 302
                with self.assertRaisesRegex(RuntimeError,"唯一"):
                    chats.ready_info(hub)
            self.assertEqual((hub/"ready").read_text(),original)

    def test_auto_follows_requested_model_while_other_gpu_is_ready(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(chats.runtimes,"BASE",Path(tmp)):
            cards = {"cogpu":"A100","cogpu-g4":"G4"}
            for name in cards:
                base = chats.runtimes.directory(name)
                hub = base/"hub-test"
                hub.mkdir(parents=True)
                (base/"active").write_text(hub.name)
                (hub/"pid").write_text(str(os.getpid()))
                if name=="cogpu":
                    (hub/"ready").write_text("/tmp/example A100 qwen4:35b-a3b")
                else:
                    (hub/"request").write_text("G4 yes qwen4-atomic")
            for ready in (False,True):
                if ready:
                    (hub/"ready").write_text("/tmp/example G4 qwen4-atomic")
                self.assertEqual(chats.select_session(cards,"auto","no","qwen4-atomic"),"cogpu-g4")
                self.assertEqual(chats.select_session(cards,"auto","no","qwen4:35b-a3b"),"cogpu")
                self.assertEqual(chats.select_session(cards,"A100","no","qwen4-atomic"),"cogpu")
