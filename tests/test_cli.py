"""Exercise the installed command with a temporary HOME and no network."""
import contextlib
import os
import json
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]


# Pauses take 30 ms and move the clock to their end. A file named hold makes the long ones wait.
FAST_PAUSES = """
import os, sys, time
real_sleep, real_clock, skipped, seen = time.sleep, time.monotonic, 0, set()
home = os.environ["HOME"]
def sleep(seconds):
    global skipped
    caller = sys._getframe(1)
    if caller.f_code.co_name != "pause":
        return real_sleep(seconds)
    pause = caller.f_locals
    if pause["seconds"] >= 60:
        if id(caller) not in seen:
            seen.add(id(caller))
            with open(home + "/events", "a") as log:
                print("pause", pause["seconds"], file=log)
        if os.path.exists(home + "/hold"):
            return real_sleep(.05)
        seen.discard(id(caller))
    real_sleep(.03)
    skipped += max(0, pause["end"] - time.monotonic())
time.sleep, time.monotonic = sleep, lambda: real_clock() + skipped
"""
GATEWAY = """
import http.server, json, os, sys
class Gateway(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        known = self.headers.get("X-CC-Session") == "0"*64
        atomic = "CC_MODEL=qwen4-atomic" in open(os.environ["HOME"] + "/events").read()
        model = {"data": [{"id": "qwen4-atomic" if atomic else "qwen4:35b-a3b"}]}
        self.send_response(200 if known else 403)
        self.end_headers()
        self.wfile.write(b"NONE" if self.path == "/cc-sync" else json.dumps(model).encode())
forward = sys.argv[sys.argv.index("-L") + 1].split(":")
assert forward[2:] == ["127.0.0.1", "43123"]
http.server.HTTPServer(("127.0.0.1", int(forward[1])), Gateway).serve_forever()
"""


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.project = self.home / "SSD with spaces" / "cogpu"
        self.project.mkdir(parents=True)
        shutil.copytree(ROOT / "bin", self.project / "bin")
        shutil.copytree(ROOT / "lib", self.project / "lib")
        shutil.copy2(ROOT / "install.sh", self.project)
        self.env = dict(HOME=str(self.home), PATH=f"{self.home}/bin:/usr/bin:/bin", COGPU_LANGUAGE="zh")
        self.log = self.home / "events"
        self.install()

    def install(self):
        subprocess.run(["./install.sh"], cwd=self.project, env=self.env,
                       check=True, capture_output=True)

    def invoke(self, *args):
        return subprocess.run(["cogpu", *args], env=self.env, cwd=self.home,
                              capture_output=True, text=True, timeout=12)

    def stub(self, name, script):
        path = self.home / "bin" / name
        path.write_text("#!/bin/bash\nset -eu\n" + script)
        path.chmod(0o755)

    @unittest.skipUnless(shutil.which("npm"), "npm is required to verify package installation")
    def test_npm_package_install_and_launch(self):
        prefix = self.home / "npm prefix"
        env = dict(os.environ, HOME=str(self.home), npm_config_cache=str(self.home/"cache"))
        def npm(*args):
            result = subprocess.run(["npm", "--offline", "--ignore-scripts", "--no-audit",
                                     "--no-fund", *args], cwd=ROOT, env=env, text=True,
                                    capture_output=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout

        package, = json.loads(npm("pack", "--json", "--pack-destination", str(self.home)))
        self.assertEqual(package["name"], "@chentong98/cogpu")
        files = {entry["path"] for entry in package["files"]}
        self.assertEqual({f for f in files if f.startswith("lib/") and f.count("/")==1},
                         {f"lib/{module}.py" for module in ("agents","chats","metrics","models","web","words","monitor","preferences","runtimes","ssh_bridge","ssh_recovery","cli","owner","doctor","progress","drive")} | {"lib/web.html"})
        self.assertTrue({"bin/cogpu", "bin/cli.cjs", "bin/help.txt", "bin/gpu.txt", "bin/help.zh-CN.txt", "bin/gpu.zh-CN.txt", "LICENSE", "package.json"} <= files)
        self.assertFalse(any(f.startswith(("tests/",".github/")) for f in files))
        npm("install", "-g", "--prefix", str(prefix), str(self.home/package["filename"]))
        self.env["PATH"] = os.pathsep.join([str(prefix/"bin"), self.env["PATH"], str(Path(shutil.which("node")).parent)])
        self.assertEqual(shutil.which("cogpu", path=self.env["PATH"]), str(prefix/"bin/cogpu"))
        self.assertEqual(self.invoke("--version").stdout.strip(), "cogpu " + package["version"])
        self.assertIn("--atomic", self.invoke("--help").stdout)
        self.assertIn("OFF", self.invoke("config").stdout)
        self.fake_runtime()
        self.assertIn("off", self.invoke("--status").stdout)
        self.assertIn("没有 cogpu 的显卡", self.invoke("--monitor","--once").stdout)
        result = self.invoke("--normal", "--gpu", "L4", "-p", "a b")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK", result.stdout)
        self.assertEqual(self.invoke("--stop").returncode, 0)
        npm("uninstall", "-g", "--prefix", str(prefix), package["name"])
        self.assertFalse((prefix/"bin/cogpu").is_symlink())
        self.assertTrue((self.home/"bin/cogpu").is_symlink())

    def test_install_needs_every_file(self):
        for file in [*(self.project/"lib").glob("*.*"), *(self.project/"lib/remote").glob("*.py")]:
            with self.subTest(file=file.name):
                hidden = file.rename(file.with_name(file.name+".hidden"))
                result = subprocess.run(["./install.sh"], cwd=self.project, env=self.env, capture_output=True, text=True)
                hidden.rename(file)
                self.assertEqual(result.returncode, 1)
                self.assertIn(file.stem, result.stderr)

    def test_install_and_unplug(self):
        self.env["SHELL"] = "/bin/zsh"
        self.install()
        self.assertTrue((self.home / "bin/cogpu").is_symlink())
        rc = (self.home / ".zshrc").read_text()
        self.assertEqual(rc.count("# cogpu"), 1)
        self.assertNotIn("ANTHROPIC", rc)
        self.project.rename(self.home / "offline")
        self.assertIn("Reconnect the drive", self.invoke().stderr)

    def test_install_writes_the_file_that_bash_reads(self):
        self.env["SHELL"] = "/bin/bash"
        self.install()
        self.install()
        self.assertEqual((self.home / ".bashrc").read_text().count("# cogpu"), 1)

    def test_help_and_validation_do_not_allocate(self):
        self.stub("colab", 'touch "$HOME/events"; exit 1')
        result = self.invoke("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--no-drive", result.stdout)
        self.assertIn("--drive", result.stdout)
        for args in [("--gpu",), ("--gpu=",), ("--wait", "--gpu"), ("--gpu", "--no-drive")]:
            result = self.invoke(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--gpu L4", result.stdout)
        for args in [("--context",), ("--context=512k",), ("--context","192k","--normal"),
                     ("--atomic","--gpu","L4","--context","256K"), ("--atomic","--normal"), ("--drive","--no-drive"), ("--no-drive","--drive"), ("--gpu", "T4", "--atomic"), ("--model", "other"), ("--backend", "other"), ("--normal","--model","qwen4-atomic")]:
            self.assertNotEqual(self.invoke(*args).returncode, 0)
        self.assertFalse(self.log.exists())

    def fake_runtime(self):
        (self.home/"sitecustomize.py").write_text(FAST_PAUSES)
        self.env["PYTHONPATH"] = str(self.home)
        self.stub("colab", r"""
echo "$*" >> "$HOME/events"
case $1 in
  sessions)
    found=no
    for name in cogpu cogpu-g4 cogpu-a100 cogpu-l4 other; do
      if [[ -f $HOME/$name.card ]]; then
        echo "[$name] mock-$name | Hardware: $(cat "$HOME/$name.card") | Status: IDLE"
        found=yes
      fi
    done
    if [[ $found == no ]]; then echo "No active sessions found on server."; fi ;;
  usage) echo "Usage rate: 0" ;;
  status)
    if [[ -f $HOME/$3.card ]]; then
      echo "[$3] mock-$3 | Hardware: $(cat "$HOME/$3.card") | Status: IDLE"
    else
      echo "[colab] Session '$3' not found." >&2; exit 1
    fi ;;
  new) echo "$5" > "$HOME/$3.card" ;;
  exec)
    code=$(cat)
    if [[ $code == *CC_STARTED* ]]; then
      if [[ "$*" == *CC_REUSE=yes* && -f $HOME/mismatch ]]; then echo CC_ERROR=wrong-model
      else echo CC_STARTED; fi
    elif [[ $code == *CC_RESUMED* ]]; then echo resumed >> "$HOME/events"; echo CC_RESUMED
    elif [[ $code == *CC_ARMED* ]]; then echo parking >> "$HOME/events"; echo CC_ARMED
    else printf 'CC_READY=43123:%064d\n' 0
    fi ;;
  stop) rm -f "$HOME/$3.card" ;;
  *) exit 1 ;;
esac
""")
        self.stub("ssh-keygen", 'exit 0')
        self.stub("ssh", 'echo "ssh $*" >> "$HOME/events"\nexec python3 "$HOME/gateway.py" "$@"')
        (self.home/"gateway.py").write_text(GATEWAY)
        self.stub("claude", r"""
[[ $1 == --model && $2 == qwen4:35b-a3b && $3 == -p && $4 == "a b" ]]
[[ -z $ANTHROPIC_API_KEY && $ANTHROPIC_AUTH_TOKEN == vllm ]]
[[ $ANTHROPIC_BASE_URL == http://127.0.0.1:* ]]
[[ $CLAUDE_CODE_MAX_CONTEXT_TOKENS == 65536 ]]
[[ $CLAUDE_CODE_MAX_OUTPUT_TOKENS == 8192 ]]
[[ $ANTHROPIC_CUSTOM_HEADERS == X-CC-Session:* ]]
echo OK
""")
    def test_status_alias_and_unknown_commands_never_allocate(self):
        self.fake_runtime()
        for cmd in ("status", "--status"):
            self.assertIn("off", self.invoke(cmd).stdout)
        for cmd in ("stats", "stauts", "--stats"):
            self.assertNotEqual(self.invoke(cmd).returncode, 0)
        self.assertEqual(set(self.log.read_text().splitlines()), {"sessions", "usage"})

    def test_launch_and_stop(self):
        self.fake_runtime()
        for _ in range(2):
            result = self.invoke("--gpu", "L4", "--no-drive", "-p", "a b")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("OK", result.stdout)
            self.assertTrue((self.home / "cogpu-l4.card").exists())
        self.assertEqual(self.invoke("--stop").returncode, 0)
        self.assertFalse((self.home / "cogpu-l4.card").exists())
        events = self.log.read_text()
        self.assertEqual(events.count("new -s cogpu-l4 --gpu L4"), 1)
        self.assertIn("CC_DRIVE=no", events)
        self.assertIn("ProxyCommand=colab ssh --proxy-mode -s cogpu-l4", events)
        self.assertNotIn("--rm", events)
        self.assertNotIn("drivemount", events)


    def test_reconnect_failure_keeps_machine_and_timer(self):
        self.fake_runtime()
        (self.home/"cogpu.card").write_text("A100")
        (self.home/"mismatch").touch()
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.home/"cogpu.card").exists())
        events = self.log.read_text()
        self.assertIn("CC_REUSE=yes", events)
        self.assertNotIn("resumed", events)
        self.assertNotIn("stop -s", events)
        self.assertNotIn("new -s", events)

    def test_atomic_resume(self):
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        result = self.invoke("--atomic","--resume","old-id")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--model qwen4-atomic --resume old-id", result.stdout)
        self.assertIn("CC_MODEL=qwen4-atomic", self.log.read_text())
        self.assertIn("CC_DRIVE=no", self.log.read_text())
        self.assertNotIn("drivemount", self.log.read_text())

    def test_status_shows_only_matching_bridge_state(self):
        self.fake_runtime()
        (self.home/"cogpu.card").write_text("A100")
        root = self.home/".local/share/cogpu"
        folder = root/"hub-test/tunnel"
        folder.mkdir(parents=True)
        (folder/"ssh-state").write_text("SSH retry 429\n")
        (folder.parent/"pid").write_text(str(os.getpid()))
        other = self.home/"hub-other/tunnel"
        other.mkdir(parents=True)
        (other/"ssh-state").write_text("SSH retry 429\n")
        for value, shown in ((f"mock-cogpu {folder}", True), (f"previous {folder}", False), (f"mock-cogpu {other}", False)):
            (root/"monitor").write_text(value)
            self.assertEqual("SSH retry 429" in self.invoke("--status").stdout, shown)
        (root/"monitor").write_text(f"mock-cogpu {folder}")
        (folder.parent/"pid").write_text("")  # The computer lost power.
        self.assertNotIn("SSH retry 429", self.invoke("--status").stdout)

    def test_settings_are_local_and_resettable(self):
        self.stub("colab", 'touch "$HOME/events"; exit 1')
        self.assertIn("OFF", self.invoke("settings").stdout)
        self.assertIn("Normal", self.invoke("--config").stdout)
        self.assertIn("AUTO", self.invoke("config").stdout)
        settings = self.home/".local/share/cogpu/settings.json"
        self.assertFalse(settings.exists())
        for key, value in [("model","atomic"), ("context","128K"), ("bypass","on")]:
            result = self.invoke("config", key, value)
            self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(settings.stat().st_mode & 0o777,0o600)
        expected = {"model":"atomic","context":"128k","bypass":"on","wait":"60"}
        self.assertEqual(json.loads(settings.read_text()),expected)
        for args in [("config","bypass","maybe"), ("config","model","bad"),
                     ("config","context","512k"), ("--bypass","--safe"),
                     ("--safe","--","--dangerously-skip-permissions"), ("--bypass","--stop")]:
            self.assertNotEqual(self.invoke(*args).returncode,0)
        self.assertEqual(json.loads(settings.read_text()),expected)
        self.install()
        self.assertIn("YOLO on",self.invoke("--help").stdout)
        settings.write_text("broken")
        self.assertNotEqual(self.invoke().returncode,0)
        self.assertEqual(self.invoke("config","reset").returncode,0)
        self.assertEqual(json.loads(settings.read_text()),{"model":"normal","context":"auto","bypass":"off","wait":"60"})
        self.assertFalse(self.log.exists())

    def test_permissions_and_context_do_not_leak_between_chats(self):
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        for key,value in [("model","atomic"),("context","128k"),("bypass","on")]:
            self.assertEqual(self.invoke("config",key,value).returncode,0)
        result = self.invoke("--gpu","A100","--resume","abc")
        self.assertEqual(result.stdout.strip(),"--model qwen4-atomic --dangerously-skip-permissions --resume abc",result.stderr)
        self.assertIn("CC_CONTEXT=131072",self.log.read_text())
        self.assertNotIn("dangerously-skip-permissions",self.log.read_text())
        result = self.invoke("--safe","--context","auto")
        self.assertEqual(result.stdout.strip(),"--model qwen4-atomic --permission-mode manual",result.stderr)
        self.assertIn("CC_CONTEXT=auto",self.log.read_text())
        result = self.invoke("--","--permission-mode","plan")
        self.assertEqual(result.stdout.strip(),"--model qwen4-atomic --permission-mode plan",result.stderr)
        self.assertIn("YOLO on",self.invoke("--help").stdout)
        self.assertEqual(self.invoke("config","bypass","off").returncode,0)
        self.assertEqual(self.invoke("--yolo").stdout.strip(),"--model qwen4-atomic --dangerously-skip-permissions")
        self.assertEqual(self.invoke().stdout.strip(),"--model qwen4-atomic")

    def test_saved_context_never_forces_a_second_gpu(self):
        self.simulate_allocations(["HTTP 503"])
        self.stub("claude", 'echo "$@"')
        self.assertEqual(self.invoke("config","context","256k").returncode,0)
        result = self.invoke("--atomic")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("new -s cogpu --gpu L4",self.log.read_text())
        self.assertIn("CC_CONTEXT=auto",self.log.read_text())
        self.assertNotIn("new -s cogpu-a100",self.log.read_text())
        self.assertEqual(self.invoke("--stop").returncode,0)
        self.log.unlink()
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        self.assertEqual(self.invoke("--normal","--gpu","L4").returncode,0)
        self.assertIn("CC_CONTEXT=auto",self.log.read_text())

    def test_local_preference_and_override(self):
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        pref = self.home/".local/share/cogpu/default-model"
        pref.write_text("invalid")
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse(self.log.exists())
        pref.write_text("atomic\n")
        self.install()
        self.assertIn("当前默认：AtomicChat", self.invoke("--help").stdout)
        result = self.invoke("--resume","old-id")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip(),"--model qwen4-atomic --resume old-id")
        self.assertEqual(self.invoke("--stop").returncode,0)
        self.log.unlink()
        result = self.invoke("--normal","--resume","old-id")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip(),"--model qwen4:35b-a3b --resume old-id")
        self.assertEqual(pref.read_text(),"atomic\n")

    def test_context_reaches_new_service(self):
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        result = self.invoke("--atomic","--context=256K","--resume","old-id")
        self.assertEqual(result.returncode,0,result.stderr)
        events = self.log.read_text()
        self.assertIn("CC_CONTEXT=262144",events)
        self.assertIn("new -s cogpu-a100 --gpu A100",events)
        self.assertEqual(result.stdout.strip(),"--model qwen4-atomic --resume old-id")

    def test_wait_override_and_legacy_settings(self):
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        path = self.home/".local/share/cogpu/settings.json"
        old = {"model":"atomic","context":"128k","bypass":"on"}
        path.write_text(json.dumps(old))
        self.assertIn("60 分钟",self.invoke("config").stdout)
        self.assertEqual(json.loads(path.read_text()),old)
        self.assertEqual(self.invoke("config","wait","95").returncode,0)
        self.assertEqual(json.loads(path.read_text()),dict(old,wait="95"))
        self.assertFalse(self.log.exists())
        for options,minutes in [(["--wait"],95),(["--wait","75"],75),(["--wait=120"],120)]:
            result = self.invoke("--gpu","A100",*options,"--","-p","a b")
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn(f"最多等 {minutes} 分钟",result.stderr)
            self.assertEqual(result.stdout.strip(),"--model qwen4-atomic --dangerously-skip-permissions -p a b")
            self.assertIn("95 分钟",self.invoke("config").stdout)
        result = self.invoke("--gpu","A100","--","--wait","70")
        self.assertNotIn("最多等",result.stderr)
        self.assertIn("--wait 70",result.stdout)

    def test_bad_wait_values_never_call_colab(self):
        self.stub("colab", 'touch "$HOME/events"; exit 1')
        for value in ("0","-1","1.2","1h","","08","9999999999999","1+1"):
            for options in (["--wait",value],["--wait="+value],["config","wait",value]):
                self.assertNotEqual(self.invoke(*options).returncode,0,options)
        self.assertFalse(self.log.exists())

    def simulate_allocations(self, failures):
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        script = self.home/"bin/colab"
        lines = ["  new)", '    echo "retries=$COLAB_CLI_ASSIGN_RETRIES" >> "$HOME/events"',
                 """    case $(grep -c '^new ' "$HOME/events") in"""]
        for i,message in enumerate(failures,1):
            lines.append(f'      {i}) echo "{message}" >&2; exit 1 ;;')
        lines += ['    esac', '    echo "$5" > "$HOME/$3.card" ;;']
        script.write_text(script.read_text().replace('  new) echo "$5" > "$HOME/$3.card" ;;', "\n".join(lines)))

    def test_429_pauses_round_and_backs_off(self):
        self.simulate_allocations(["Too Many Requests","HTTP 429 Retry-After: 300","HTTP 429","HTTP 429","HTTP 429"])
        result = self.invoke("--wait")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("最多等 60 分钟",result.stderr)
        lines=self.log.read_text().splitlines()
        self.assertEqual([l for l in lines if l.startswith("pause ")],
                         ["pause 120","pause 300","pause 480","pause 600","pause 600"])
        self.assertEqual([l.split()[-1] for l in lines if l.startswith("new ")],["A100"]*6)
        self.assertEqual(lines.count("retries=0"),6)
        self.assertNotIn("stop -s",self.log.read_text())

    def test_without_a_wait_only_tested_cards_are_tried(self):
        self.simulate_allocations(["HTTP 503","HTTP 503"])
        self.assertNotEqual(self.invoke().returncode,0)
        lines = self.log.read_text().splitlines()
        self.assertEqual([l.split()[-1] for l in lines if l.startswith("new ")],["A100","L4"])

    def test_503_waits_one_minute_between_rounds(self):
        self.simulate_allocations(["HTTP 503","HTTP 503"])
        result = self.invoke("--wait","90")
        self.assertEqual(result.returncode,0,result.stderr)
        lines=self.log.read_text().splitlines()
        self.assertEqual([l for l in lines if l.startswith("pause ")],["pause 60"])
        self.assertEqual([l.split()[-1] for l in lines if l.startswith("new ")],["A100","L4","A100"])

    def test_short_deadline_does_not_retry_or_stop(self):
        self.simulate_allocations(["HTTP 429 Retry-After: 300"])
        result = self.invoke("--wait","2")
        self.assertNotEqual(result.returncode,0)
        self.assertIn("上限 2 分钟",result.stderr)
        self.assertNotIn("没有正常结束",result.stderr)
        self.assertNotIn("无法启动共享服务",result.stderr)
        lines=self.log.read_text().splitlines()
        self.assertEqual(sum(l.startswith("new ") for l in lines),1)
        self.assertFalse(any(l.startswith(("stop ","pause ")) for l in lines))

    def fail_calls(self, **calls):
        script = self.home/"bin/colab"
        lines = [f'if [[ $1 == {op} && " {numbers} " == *" $(grep -cE "^{op}( |$)" "$HOME/events") "* ]]; then '
                 'echo "blip" >> "$HOME/events"; echo "Connection reset by peer" >&2; exit 1; fi'
                 for op, numbers in calls.items()]
        script.write_text(script.read_text().replace("case $1 in", "\n".join([*lines, "case $1 in"]), 1))

    def test_wait_survives_failed_checks(self):
        self.simulate_allocations(["HTTP 503"])
        # The check after the 503, the one after the pause and the one after the allocation.
        self.fail_calls(sessions="2 3", status="2 3 5")
        result = self.invoke("--gpu","A100","--wait")
        self.assertEqual(result.returncode,0,result.stderr)
        events = [l for l in self.log.read_text().splitlines() if not l.startswith("retries=")]
        self.assertEqual(events.count("blip"),5)
        requests = [i for i,l in enumerate(events) if l.startswith("new ")]
        self.assertEqual(len(requests),2)
        self.assertNotIn("blip",[events[i-1] for i in requests])
        self.assertFalse(any(l.startswith("stop ") for l in events))

    def test_wait_survives_a_lost_connection_during_a_request(self):
        self.simulate_allocations(["requests.exceptions.ConnectionError: Max retries exceeded"])
        result = self.invoke("--gpu","A100","--wait")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(sum(l.startswith("new ") for l in self.log.read_text().splitlines()),2)

    def test_unconfirmed_allocation_is_released(self):
        self.simulate_allocations(["HTTP 503"])
        script = self.home/"bin/colab"
        script.write_text(script.read_text().replace('echo "HTTP 503" >&2', 'echo "$5" > "$HOME/$3.card"; echo "HTTP 503" >&2'))
        self.fail_calls(sessions="3")
        result = self.invoke("--gpu","A100")
        self.assertNotEqual(result.returncode,0)
        self.assertFalse((self.home/"cogpu-a100.card").exists())
        self.assertIn("stop -s cogpu-a100",self.log.read_text())

    def start(self, *args):
        client = subprocess.Popen(["cogpu", *args], env=self.env, cwd=self.home, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def end():
            client.kill()
            client.communicate()
            for pid in self.services("pid"):
                if not (pid.parent/"done").exists():
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(int(pid.read_text()), signal.SIGTERM)
                        self.eventually((pid.parent/"done").exists)
        self.addCleanup(end)
        return client

    def eventually(self, ready, seconds=15):
        end = time.monotonic() + seconds
        while not ready() and time.monotonic() < end:
            time.sleep(.05)
        return ready()

    def services(self, name):
        return list((self.home/".local/share/cogpu").rglob(f"hub-*/{name}"))

    def pause_until_resumed(self):
        (self.home/"hold").touch()
        self.addCleanup((self.home/"hold").unlink, missing_ok=True)

    def test_lost_client_cancels_the_wait(self):
        self.simulate_allocations(["HTTP 503"])
        self.pause_until_resumed()
        client = self.start("--gpu","A100","--wait")
        self.assertTrue(self.eventually(lambda: self.log.exists() and "pause 60" in self.log.read_text()))
        client.kill()
        client.wait()
        self.eventually(lambda: self.services("done"), 5)
        (self.home/"hold").unlink()
        self.assertTrue(self.eventually(lambda: self.services("done")))
        events = self.log.read_text().splitlines()
        self.assertEqual(sum(l.startswith("new ") for l in events),1)
        self.assertFalse((self.home/"cogpu-a100.card").exists())

    def test_lost_client_releases_the_gpu_during_download(self):
        self.fake_runtime()
        script = self.home/"bin/colab"
        script.write_text(script.read_text().replace("else printf 'CC_READY", "else echo polling >> \"$HOME/events\"; echo 'CC_PROGRESS=x|10% 1.0/10.0 GB'; exit\n      printf 'CC_READY"))
        client = self.start("--gpu","A100")
        self.assertTrue(self.eventually(lambda: self.log.exists() and "polling" in self.log.read_text()))
        self.assertTrue((self.home/"cogpu-a100.card").exists())
        client.kill()
        client.wait()
        self.assertTrue(self.eventually(lambda: not (self.home/"cogpu-a100.card").exists()))
        self.assertTrue(self.eventually(lambda: self.services("done")))

    def owner(self):
        return int(self.services("pid")[0].read_text())

    def open_chat(self):
        self.fake_runtime()
        self.stub("claude", 'touch "$HOME/open"; exec /bin/sleep 20 >&- 2>&-')
        client = self.start("--gpu","A100")
        self.assertTrue(self.eventually((self.home/"open").exists))
        return client

    def slow_request(self):
        """Google assigns the GPU first. colab saves its name once the reply arrives."""
        self.fake_runtime()
        script = self.home/"bin/colab"
        script.write_text(script.read_text().replace(
            'new) echo "$5" > "$HOME/$3.card" ;;',
            'new) echo "$5" > "$HOME/assigned"; /bin/sleep 1; mv "$HOME/assigned" "$HOME/$3.card" ;;'))
        client = self.start("--gpu","A100","--wait")
        self.assertTrue(self.eventually((self.home/"assigned").exists))
        return client

    def shut_down(self):
        """Signal every process of the owner, as a logout does."""
        for number in (signal.SIGTERM, signal.SIGHUP):
            os.killpg(self.owner(), number)

    def test_logout_during_a_chat_releases_the_gpu(self):
        self.open_chat()
        self.shut_down()
        self.assertTrue(self.eventually(lambda: not (self.home/"cogpu-a100.card").exists()))

    def test_logout_during_a_request_releases_the_gpu(self):
        self.slow_request()
        self.shut_down()
        self.assertTrue(self.eventually(lambda: "stop -s cogpu-a100" in self.log.read_text()))
        self.assertTrue(self.eventually(lambda: not (self.home/"cogpu-a100.card").exists()))
        self.assertFalse((self.home/"assigned").exists())

    def test_killed_owner_leaves_no_ssh_or_key(self):
        client = self.open_chat()
        tunnel, = self.services("tunnel")
        port = int((tunnel/"port").read_text())

        def listening():
            with socket.socket() as sock:
                return sock.connect_ex(("127.0.0.1", port)) == 0
        self.assertTrue(listening())
        os.kill(self.owner(), signal.SIGKILL)
        self.assertTrue(self.eventually(lambda: not listening()))
        client.kill()
        client.wait()
        self.assertTrue((tunnel/"header").exists())
        # The system can give the owner's process number to another program.
        other = subprocess.Popen(["sleep","60"], start_new_session=True)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        (tunnel.parent/"pid").write_text(str(other.pid))
        (self.home/"open").unlink()
        self.start("--gpu","A100")
        self.assertTrue(self.eventually((self.home/"open").exists))
        self.assertFalse(tunnel.exists())
        self.assertIsNone(other.poll())
        (tunnel.parent/"pid").unlink()

    def test_cancel_does_not_wait_for_a_progress_check(self):
        self.fake_runtime()
        script = self.home/"bin/colab"
        script.write_text(script.read_text().replace("else printf 'CC_READY", "else touch \"$HOME/polling\"; exec /bin/sleep 30; printf 'CC_READY"))
        client = self.start("--gpu","A100")
        self.assertTrue(self.eventually((self.home/"polling").exists))
        client.send_signal(signal.SIGINT)
        client.communicate(timeout=10)
        self.assertFalse((self.home/"cogpu-a100.card").exists())

    def test_cancel_during_allocation_releases_the_gpu(self):
        client = self.slow_request()
        client.send_signal(signal.SIGINT)
        _, err = client.communicate(timeout=20)
        self.assertEqual(client.returncode,130,err)
        self.assertFalse((self.home/"assigned").exists())
        self.assertFalse((self.home/"cogpu-a100.card").exists())
        self.assertIn("stop -s cogpu-a100",self.log.read_text())

    def test_second_window_keeps_the_wait_alive(self):
        self.simulate_allocations(["HTTP 503"])
        self.pause_until_resumed()
        first = self.start("--gpu","A100","--wait")
        self.assertTrue(self.eventually(lambda: self.log.exists() and "pause 60" in self.log.read_text()))
        second = self.start("--gpu","A100","--wait")
        self.assertTrue(self.eventually(lambda: len(self.services("client-*"))==2))
        first.kill()
        first.wait()
        time.sleep(1.5)
        (self.home/"hold").unlink()
        out, err = second.communicate(timeout=15)
        self.assertEqual(second.returncode,0,err)
        self.assertIn("--model",out)
        events = self.log.read_text().splitlines()
        self.assertEqual(sum(l.startswith("new ") for l in events),2)
        self.assertFalse(any(l.startswith("stop ") for l in events))

    def test_drive_requires_opt_in(self):
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        result = self.invoke("--normal","--drive","--gpu","A100","--resume")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("CC_DRIVE=yes", self.log.read_text())
        self.assertIn("--model qwen4:35b-a3b --resume",result.stdout)
        self.assertNotIn("--drive",result.stdout)

    def test_multi_gpu_status_and_targeted_shutdown(self):
        self.fake_runtime()
        self.stub("claude", 'echo "$@"')
        (self.home/"cogpu.card").write_text("A100")
        (self.home/"other.card").write_text("T4")
        result = self.invoke("--gpu","G4","--wait")
        self.assertEqual(result.returncode,0,result.stderr)
        events = self.log.read_text()
        self.assertIn("CC_DRIVE=no", events)
        self.assertIn("new -s cogpu-g4 --gpu G4",events)
        self.assertIn("exec -s cogpu-g4 ",events)
        self.assertIn("colab ssh --proxy-mode -s cogpu-g4",events)
        self.assertNotIn("stop -s",events)
        result = self.invoke("--status")
        self.assertIn("Hardware: G4", result.stdout)
        self.assertIn("Hardware: A100", result.stdout)
        self.assertNotIn("Hardware: T4", result.stdout)
        self.assertNotEqual(self.invoke("--stop").returncode,0)
        self.assertEqual(self.invoke("--stop","--gpu","G4").returncode,0)
        self.assertFalse((self.home/"cogpu-g4.card").exists())
        self.assertTrue((self.home/"cogpu.card").exists())
        (self.home/"cogpu-g4.card").write_text("G4")
        self.assertEqual(self.invoke("--stop","--all").returncode,0)
        self.assertFalse((self.home/"cogpu.card").exists())
        self.assertFalse((self.home/"cogpu-g4.card").exists())
        self.assertTrue((self.home/"other.card").exists())

    def test_two_active_gpus_have_independent_connections_and_timers(self):
        self.fake_runtime()
        self.stub("claude", r"""
echo "$ANTHROPIC_BASE_URL" > "$HOME/$4.url"
while [[ ! -e $HOME/$4.exit ]]; do /bin/sleep .05; done
""")
        procs = {}
        try:
            for card in ("A100","G4"):
                procs[card] = subprocess.Popen(
                    ["cogpu","--gpu",card,"--wait","--no-drive","-p",card],
                    env=self.env,cwd=self.home,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                for _ in range(120):
                    if (self.home/f"{card}.url").exists():
                        break
                    time.sleep(.05)
                self.assertTrue((self.home/f"{card}.url").exists())
            self.assertNotEqual((self.home/"A100.url").read_text(),(self.home/"G4.url").read_text())
            (self.home/"G4.exit").touch()
            _, err = procs["G4"].communicate(timeout=6)
            self.assertEqual(procs["G4"].returncode,0,err)
            self.assertIsNone(procs["A100"].poll())
            self.assertEqual(self.log.read_text().splitlines().count("parking"),1)
            (self.home/"A100.exit").touch()
            _, err = procs["A100"].communicate(timeout=6)
            self.assertEqual(procs["A100"].returncode,0,err)
            self.assertEqual(self.log.read_text().splitlines().count("parking"),2)
            self.assertNotIn("stop -s",self.log.read_text())
        finally:
            for card, proc in procs.items():
                (self.home/f"{card}.exit").touch()
                proc.communicate(timeout=6)

    def test_two_chats_close_first_owner(self):
        self.fake_runtime()
        self.stub("claude", r"""
echo "$ANTHROPIC_BASE_URL" > "$HOME/$4.url"
while [[ ! -e $HOME/$4.exit ]]; do /bin/sleep .05; done
""")
        def launch(name):
            return subprocess.Popen(["cogpu", "--no-drive", "-p", name], cwd=self.home, env=self.env,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        first = launch("one")
        second = launch("two")
        try:
            for _ in range(120):
                if (self.home/"one.url").exists() and (self.home/"two.url").exists():
                    break
                time.sleep(.05)
            self.assertEqual((self.home/"one.url").read_text(), (self.home/"two.url").read_text())
            conflict = self.invoke("--atomic", "-p", "one")
            self.assertNotEqual(conflict.returncode, 0)
            self.assertIn("qwen4:35b-a3b", conflict.stderr)
            (self.home/"one.exit").touch()
            first.communicate(timeout=5)
            self.assertEqual(first.returncode, 0)
            self.assertIsNone(second.poll())
            self.assertNotIn("parking", self.log.read_text())
            (self.home/"two.exit").touch()
            _, err = second.communicate(timeout=6)
            self.assertEqual(second.returncode, 0, err)
            events=self.log.read_text().splitlines()
            self.assertEqual(sum(l.startswith("new ") for l in events),1)
            self.assertEqual(sum(l.startswith("ssh ") for l in events),1)
            self.assertEqual(events.count("parking"),1)
            self.assertFalse(any(l.startswith("stop ") for l in events))
        finally:
            for name, proc in [("one",first),("two",second)]:
                (self.home/f"{name}.exit").touch()
                proc.communicate(timeout=6)


if __name__ == "__main__":
    unittest.main()
