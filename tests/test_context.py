"""Check model limits on the actual child environment, without calling a model."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lib import chats


class ContextTests(unittest.TestCase):
    def test_limits_are_child_only_for_both_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "port").write_text("45678")
            (root / "header").write_text("X-CC-Session: " + "0" * 64)
            for model in ("qwen4:35b-a3b", "qwen4-atomic"):
                with self.subTest(model=model), patch.dict(os.environ, {
                    "CLAUDE_CODE_MAX_CONTEXT_TOKENS": "200000",
                    "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "32000",
                }), patch.object(chats, "model_info", return_value={}), patch.object(chats.sp, "Popen") as run:
                    run.return_value.wait.return_value = 0
                    self.assertEqual(chats.run_client(tmp, model, ["-p", "hello"]), 0)
                    self.assertEqual(run.call_args.args[0], ["claude", "--model", model, "-p", "hello"])
                    env = run.call_args.kwargs["env"]
                    self.assertEqual(env["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"],os.environ.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE","75"))
                    self.assertEqual(env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "65536")
                    self.assertEqual(env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "8192")
                    self.assertEqual(os.environ["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "200000")
                    self.assertEqual(os.environ["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "32000")

    def test_runtime_context_is_per_chat(self):
        for n_ctx, expected in [(65536,65536),(131072,131072),(None,65536),(196608,196608),(262144,262144),(524288,65536)]:
            info = {"id":"qwen4-atomic","meta":{"n_ctx":n_ctx,"n_ctx_train":1048576}}
            with patch.object(chats, "model_info", return_value=info):
                self.assertEqual(chats.context_limit("qwen4-atomic",1,""),expected)
                self.assertEqual(chats.context_limit("qwen4:35b-a3b",1,""),65536)

    def test_client_uses_lower_of_request_and_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"port").write_text("45678")
            (root/"header").write_text("X-CC-Session: "+"0"*64)
            for choice,capacity,want in [("auto",262144,262144), ("196608",262144,196608),
                                         ("262144",131072,131072), ("65536",262144,65536)]:
                with patch.object(chats,"context_limit",return_value=capacity), patch.object(chats.sp,"Popen") as run:
                    run.return_value.wait.return_value=0
                    chats.run_client(tmp,"qwen4-atomic",["--resume"],choice)
                    self.assertEqual(run.call_args.kwargs["env"]["CLAUDE_CODE_MAX_CONTEXT_TOKENS"],str(want))
                    self.assertEqual(run.call_args.args[0],["claude","--model","qwen4-atomic","--resume"])
