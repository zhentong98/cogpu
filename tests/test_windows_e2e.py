"""Exercise the native owner, client and CLI using only temporary Windows executables."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

COLAB = r'''
import sys
from pathlib import Path
root = Path.home()
card = root/"gpu"
action = sys.argv[1]
with (root/"events").open("a") as log:
    print(action, file=log)
state = "[cogpu-l4] test-endpoint | Hardware: L4 | Status: IDLE"
if action == "sessions":
    print(state if card.exists() else "No active sessions found on server.")
elif action == "status":
    if not card.exists():
        print("Session 'cogpu-l4' not found.", file=sys.stderr)
        sys.exit(1)
    print(state)
elif action == "new":
    assert sys.argv[2:] == ["-s", "cogpu-l4", "--gpu", "L4"]
    card.touch()
elif action == "exec":
    code = sys.stdin.read()
    if "CC_STARTED" in code:
        print("CC_STARTED")
    elif "CC_ARMED" in code:
        print("CC_ARMED")
    else:
        print("CC_READY=43123:"+"a"*64)
elif action == "stop":
    card.unlink()
elif action != "usage":
    sys.exit(3)
'''
CLAUDE = r'''
import os, sys
assert os.environ["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
assert os.environ["ANTHROPIC_CUSTOM_HEADERS"] == "X-CC-Session: "+"a"*64
assert sys.argv[1:] == ["--model","qwen4:35b-a3b","-p","two words & more"]
print("FAKE_CLAUDE_OK")
'''
CODEX = r'''
import os, sys
assert os.environ["COGPU_SESSION"] == "a"*64
assert "model_providers.cogpu.wire_api=responses" in sys.argv
assert sys.argv[-4:] == ["--model","qwen4:35b-a3b","exec","two words & more"], sys.argv
print("FAKE_CODEX_OK")
'''


@unittest.skipUnless(os.name == "nt", "Requires Windows executables")
class WindowsEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Install the exact archive users get, with no registry or install scripts.
        temp = tempfile.TemporaryDirectory(prefix="cogpu clean install ")
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name)
        cls.node = shutil.which("node")
        npm = shutil.which("npm.cmd")
        if not npm or not cls.node:
            raise RuntimeError("These tests require Node.js and npm")
        archive = subprocess.check_output(
            [npm, "pack", "--offline", "--silent", "--ignore-scripts", "--pack-destination", str(cls.base)],
            cwd=ROOT, text=True, timeout=60).strip()
        prefix = cls.base/"prefix"
        subprocess.run([npm, "install", "--offline", "--ignore-scripts", "--no-audit", "--no-fund",
                        "-g", "--prefix", str(prefix), str(cls.base/archive)],
                       cwd=cls.base, check=True, timeout=60)
        cls.cli = prefix/"cogpu.cmd"
        cls.package = prefix/"node_modules/@chentong98/cogpu"

    def test_installed_cli_with_empty_profile(self):
        profile = self.base/"new user"
        profile.mkdir()
        env = dict(os.environ, COGPU_LANGUAGE="zh", USERPROFILE=str(profile), HOME=str(profile),
                   LOCALAPPDATA=str(profile/"AppData/Local"), APPDATA=str(profile/"AppData/Roaming"),
                   COGPU_WINDOWS_BACKEND="native", COGPU_PYTHON=str(profile/"missing.exe"),
                   PATH=os.pathsep.join([str(Path(self.node).parent), str(Path(os.environ["SystemRoot"])/"System32")]))
        def run(*args, expected=0):
            result = subprocess.run([str(self.cli), *args], cwd=self.base, env=env, timeout=30,
                                    capture_output=True, encoding="utf8")
            self.assertEqual(result.returncode, expected, result.stderr)
            return result.stdout if not expected else result.stderr

        version = json.loads((ROOT/"package.json").read_text(encoding="utf8"))["version"]
        self.assertEqual(run("--version").strip(), "cogpu "+version)
        self.assertIn("--atomic", run("--help"))
        self.assertIn("--gpu L4", run("--gpu"))
        self.assertIn("Python 3.10+", run("config", expected=1))
        env["COGPU_PYTHON"] = sys.executable
        self.assertIn("Normal", run("config"))
        self.assertFalse((profile/".local/share/cogpu/settings.json").exists())
        missing = run("doctor", expected=1)
        for tool in ("colab:", "opencode:", "cogpu setup", "没有申请显卡"):
            self.assertIn(tool, missing)
        run("config", "model", "atomic")
        self.assertIn("AtomicChat", run("config"))
        run("config", "reset")
        self.assertIn("Normal", run("config"))

    def test_offline_chat_lifecycle(self):
        from pip._vendor.distlib.scripts import ScriptMaker
        with tempfile.TemporaryDirectory(prefix="cogpu user ") as directory:
            root = Path(directory)
            # Use a private package copy to isolate the network boundary.
            # A real ssh.exe must never be started by this test.
            shutil.copytree(self.package/"lib", root/"lib")
            shutil.copytree(self.package/"bin", root/"bin")
            entry = root/"lib/owner.py"
            entry.rename(root/"lib/implementation.py")
            entry.write_text("""
import sys
import implementation as app
import progress
progress.sync_status = lambda *args: "NONE"
def fake_supervisor(directory, session, endpoint, local, remote, active):
    app.ssh_bridge.wait_retry(30, active)
app.ssh_bridge.supervise = fake_supervisor
app.chats.model_info = lambda *a: {"id": app.models.NORMAL}
if __name__ == "__main__":
    with app.words.spoken():
        sys.exit(app.main(sys.argv[1:]))
globals().update(vars(app))
""", encoding="utf8")
            src = root/"src"
            src.mkdir()
            maker = ScriptMaker(str(src), directory)
            maker.executable = sys.executable
            for name, body in (("colab", COLAB), ("ssh", "pass"), ("ssh-keygen", "pass"), ("claude", CLAUDE)):
                (src/name).write_text("#!python\n"+body, encoding="utf8")
                maker.make(name)
                self.assertTrue((root/(name+".exe")).exists())
            env = dict(os.environ, COGPU_LANGUAGE="zh", USERPROFILE=directory, PATH=directory, COGPU_PYTHON=sys.executable,
                       COGPU_WINDOWS_BACKEND="native", PYTHONUTF8="1")
            env.pop("COGPU_RUNTIME", None)

            def invoke(*args):
                res = subprocess.run([self.node, str(root/"bin/cli.cjs"), *args], cwd=root,
                                     env=env, capture_output=True, encoding="utf8", timeout=90)
                self.assertEqual(res.returncode, 0, res.stderr)
                if "L4" in args:
                    for phrase in ("正在申请 L4（第 1/1 张）", "已拿到 L4", "正在建立 SSH 连接", "模型已准备好", "显卡保留 15 分钟"):
                        self.assertIn(phrase, res.stderr)
                    self.assertNotIn("Requesting", res.stderr)
                return res.stdout

            self.assertIn("off", invoke("status"))
            self.assertEqual((root/"events").read_text().splitlines(), ["sessions", "usage"])
            self.assertIn("FAKE_CLAUDE_OK", invoke("--gpu", "L4", "--", "-p", "two words & more"))
            self.assertIn("test-endpoint", invoke("--status"))
            invoke("--stop")
            self.assertFalse((root/"gpu").exists())
            log = (root/"events").read_text().splitlines()
            self.assertEqual(log.count("new"), 1)
            self.assertEqual(log.count("stop"), 1)
            self.assertEqual(log.count("exec"), 3)
            # npm installs Codex as a .cmd file. Claude Code is not needed for it.
            (root/"claude.exe").unlink()
            (root/"codex.py").write_text(CODEX, encoding="utf8")
            (root/"codex.cmd").write_text(f'@"{sys.executable}" "%~dp0codex.py" %*\n', encoding="utf8")
            self.assertIn("FAKE_CODEX_OK", invoke("codex", "--gpu", "L4", "--", "exec", "two words & more"))
            invoke("--stop")
