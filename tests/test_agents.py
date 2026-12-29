import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"lib"))
import agents
import chats
import cli
import doctor
import preferences

KEY = "a"*64
MODEL = "qwen4:35b-a3b"


class AgentTests(unittest.TestCase):
    def launch(self, name, *args, mode=None):
        """Start a chat against a fake connection and return what the agent received."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/"port").write_text("4321")
            (Path(tmp)/"header").write_text(f"X-CC-Session: {KEY}\n")
            with patch.object(chats, "context_limit", return_value=65536), patch.object(chats.sp, "Popen") as run, \
                    patch.object(agents, "WINDOWS", False), contextlib.redirect_stderr(io.StringIO()):
                run.return_value.wait.return_value = 0
                self.assertEqual(chats.run_client(tmp, MODEL, list(args), "auto", name, mode), 0)
        argv, env = run.call_args.args[0], run.call_args.kwargs["env"]
        self.assertNotIn(KEY, " ".join(argv))  # Other users can read command lines.
        self.assertIn("127.0.0.1", env["NO_PROXY"])
        return argv, env

    def test_opencode_uses_the_tunnel_and_keeps_its_subcommand_first(self):
        argv, env = self.launch("opencode", "run", "hi")
        self.assertEqual(argv, ["opencode", "run", "--standalone", "hi"])
        config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual((config["model"], config["small_model"]), ("cogpu/"+MODEL,)*2)
        provider = config["provider"]["cogpu"]
        self.assertEqual(provider["options"]["baseURL"], "http://127.0.0.1:4321/v1")
        self.assertEqual(provider["options"]["headers"], {"X-CC-Session": KEY})
        self.assertEqual(provider["models"][MODEL]["limit"], {"context": 65536, "output": 8192})
        self.assertNotIn("permission", config)

    def test_opencode_serve_takes_no_other_flags(self):
        argv, env = self.launch("opencode", "serve", "--port", "1", mode="off")
        self.assertEqual(argv, ["opencode", "serve", "--port", "1"])
        self.assertEqual(json.loads(env["OPENCODE_CONFIG_CONTENT"])["permission"], {"*": "ask"})

    def test_opencode_permissions(self):
        self.assertEqual(self.launch("opencode", mode="on")[0], ["opencode", "--standalone", "--auto"])
        argv, env = self.launch("opencode", "--continue", mode="off")
        self.assertEqual(argv, ["opencode", "--standalone", "--continue"])
        self.assertEqual(json.loads(env["OPENCODE_CONFIG_CONTENT"])["permission"], {"*": "ask"})

    def test_codex_uses_the_tunnel(self):
        argv, env = self.launch("codex", "exec", "hi")
        settings = [argv[i+1] for i, part in enumerate(argv) if part == "-c"]
        for setting in ("model_provider=cogpu", "model_providers.cogpu.base_url=http://127.0.0.1:4321/v1",
                        "model_providers.cogpu.wire_api=responses", "model_context_window=65536"):
            self.assertIn(setting, settings)
        self.assertEqual(argv[-4:], ["--model", MODEL, "exec", "hi"])
        self.assertEqual(env["COGPU_SESSION"], KEY)

    def test_resume_reaches_each_agent_in_its_own_words(self):
        """OpenCode and Codex reject --resume, after the GPU has started billing."""
        for args, opencode, codex in ((["--resume"], ["--continue"], ["resume"]),
                                      (["--resume", "abc", "--verbose"], ["--session", "abc", "--verbose"], ["resume", "abc", "--verbose"])):
            self.assertEqual(self.launch("claude", *args)[0][-len(args):], args)
            self.assertEqual(self.launch("opencode", *args)[0][-len(opencode):], opencode)
            self.assertEqual(self.launch("codex", *args)[0][-len(codex):], codex)

    def test_codex_permissions(self):
        self.assertEqual(self.launch("codex", mode="on")[0][-1], "--dangerously-bypass-approvals-and-sandbox")
        self.assertEqual(self.launch("codex", mode="off")[0][-4:],
                         ["--ask-for-approval", "on-request", "--sandbox", "read-only"])

    def test_command_line_selects_the_agent(self):
        defaults = dict(preferences.DEFAULTS)
        with patch.object(chats, "chat", return_value=0) as chat, patch.object(doctor, "check") as check, \
                patch.object(preferences, "load", return_value=defaults):
            for name in agents.AGENTS:
                self.assertEqual(cli.main([name, "--gpu", "L4", "--", "resume"]), 0)
                self.assertEqual(chat.call_args.kwargs, {"agent": name, "mode": None})
                self.assertEqual((chat.call_args.args[0], chat.call_args.args[-1]), ("L4", "resume"))
                check.assert_called_with([name])
            cli.main([])
            self.assertEqual(chat.call_args.kwargs["agent"], "claude")

    def test_a_bare_word_never_requests_a_gpu(self):
        with patch.object(chats, "chat") as chat:
            for argv in (["codex", "exec"], ["opencode", "stauts"], ["codex", "claude"]):
                with self.assertRaises(ValueError):
                    cli.main(argv)
            chat.assert_not_called()

    def test_each_agent_guards_its_own_permission_flags(self):
        with patch.object(preferences, "load", return_value={**preferences.DEFAULTS, "bypass": "on"}), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.options([], "codex").mode, "on")
            self.assertIsNone(cli.options(["--", "--sandbox=read-only"], "codex").mode)
            self.assertEqual(cli.options(["--", "--sandbox=read-only"], "opencode").mode, "on")
            with self.assertRaises(SystemExit):
                cli.options(["--safe", "--", "--auto"], "opencode")

    def test_doctor_accepts_any_installed_agent(self):
        have = {"colab", "ssh", "ssh-keygen", "codex"}
        with patch.object(doctor.agents, "find", side_effect=lambda name: name in have and "/bin/"+name):
            self.assertEqual(doctor.installed(), ["codex"])
            doctor.check(["codex"])
            # setup would find Codex and install nothing, so it must not be the advice.
            with patch.object(doctor, "say", side_effect=lambda zh, en: en), self.assertRaises(RuntimeError) as refused:
                doctor.check(["opencode"])
            self.assertIn("npm install -g @opencode/cli", str(refused.exception).replace("npm.cmd", "npm"))
            self.assertNotIn("cogpu setup", str(refused.exception))
            with self.assertRaisesRegex(RuntimeError, "opencode: npm"):
                doctor.check(["opencode"])


if __name__ == "__main__":
    unittest.main()
