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
                }), patch.object(chats.sp, "Popen") as run:
                    run.return_value.wait.return_value = 0
                    self.assertEqual(chats.run_client(tmp, model, ["-p", "hello"]), 0)
                    self.assertEqual(run.call_args.args[0], ["claude", "--model", model, "-p", "hello"])
                    env = run.call_args.kwargs["env"]
                    self.assertEqual(env["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"],os.environ.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE","75"))
                    self.assertEqual(env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "65536")
                    self.assertEqual(env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "8192")
                    self.assertEqual(os.environ["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "200000")
                    self.assertEqual(os.environ["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "32000")
