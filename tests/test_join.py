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
            (hub/"request").write_text("auto no qwen4-atomic")
            with patch.object(chats,"HOME",home), patch.object(chats,"ACTIVE",home/"active"):
                with self.assertRaisesRegex(RuntimeError,"还在选卡"):
                    chats.register("G4","yes","yes","qwen4-atomic")
                (hub/"request").write_text("A100 yes qwen4-atomic")
                self.assertEqual(chats.register("A100","no","yes","qwen4-atomic"),(hub,None))
                (hub/f"client-{os.getpid()}").unlink()
                (hub/"hardware").write_text("A100")
                with self.assertRaisesRegex(RuntimeError,"A100，.*G4"):
                    chats.register("G4","yes","yes","qwen4-atomic")
                self.assertFalse(list(hub.glob("client-*")))
                self.assertFalse((hub/"closing").exists())
                self.assertEqual(chats.register("A100","yes","yes","qwen4-atomic"),(hub,None))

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
                self.assertEqual(chats.select_session(cards,"auto","qwen4-atomic"),"cogpu-g4")
                self.assertEqual(chats.select_session(cards,"auto","qwen4:35b-a3b"),"cogpu")
                self.assertEqual(chats.select_session(cards,"A100","qwen4-atomic"),"cogpu")

    def test_a_t4_is_used_only_for_the_model_it_runs(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(chats.runtimes,"BASE",Path(tmp)):
            hub = chats.runtimes.directory("cogpu-t4")/"hub-test"
            hub.mkdir(parents=True)
            (hub.parent/"active").write_text(hub.name)
            (hub/"pid").write_text(str(os.getpid()))
            (hub/"ready").write_text("/tmp/example T4 org/small-GGUF:Q4_0")
            for model, expected in (("org/small-GGUF:Q4_0","cogpu-t4"),("qwen4:35b-a3b","cogpu")):
                self.assertEqual(chats.select_session({"cogpu-t4":"T4"},"auto",model),expected)
            (hub.parent/"last-model").write_text("org/small-GGUF:Q4_0")
            (hub/"ready").write_text("/tmp/example T4 org/other-GGUF:Q4_0")  # Another window has changed the model.
            self.assertEqual(chats.select_session({"cogpu-t4":"T4"},"auto","org/small-GGUF:Q4_0"),"cogpu")
            for state in ("closing","done"):
                (hub/state).write_text("0")
                for model, expected in (("org/small-GGUF:Q4_0","cogpu-t4"),("qwen4:35b-a3b","cogpu")):
                    with self.subTest(state=state, model=model):
                        self.assertEqual(chats.select_session({"cogpu-t4":"T4"},"auto",model),expected)
