"""Offline tests of the launcher that every platform uses. Never call the real Colab or Claude binaries."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"lib"))
import cli
import models
import owner
sys.path.pop(0)

# A test that forgets its stand-in must fail here too, not only on a computer without the real Colab CLI.
os.environ["PATH"] = os.pathsep.join(folder for folder in os.environ["PATH"].split(os.pathsep) if not shutil.which("colab", path=folder))


BROKEN = sp.CompletedProcess([], 1, "", "Connection reset by peer")
BUSY = sp.CompletedProcess([], 1, "", "HTTP 503")


class Account:
    """A Colab account behind the colab command. A plan replaces the next replies, None leaves one alone."""
    def __init__(self, endpoint=None, card="A100", **plans):
        self.endpoint, self.card, self.plans, self.sent = endpoint, card, plans, []

    def __call__(self, op, *args, source="", **kwargs):
        self.sent.append(op)
        planned = self.plans.get(op)
        reply = planned.pop(0) if planned else None
        if callable(reply):
            reply = reply()
        if reply is not None:
            return reply
        line = f"[cogpu] {self.endpoint} | Hardware: {self.card} | Status: IDLE"
        if op == "new":
            self.endpoint = "ours"
        elif op == "stop":
            self.endpoint = None
        elif op == "exec":
            return sp.CompletedProcess([], 0, "CC_STARTED" if "CC_STARTED" in source else "CC_PROGRESS=mock", "")
        elif not self.endpoint:
            return sp.CompletedProcess([], int(op == "status"), "No active sessions found on server.",
                                       "Session 'cogpu' not found.")
        else:
            return sp.CompletedProcess([], 0, line, "")
        return sp.CompletedProcess([], 0, "", "")

    def assign(self, reply, endpoint="ours"):
        """Google assigns the GPU, but the command answers with something else."""
        def lost():
            self.endpoint = endpoint
            if isinstance(reply, Exception):
                raise reply
            return reply
        return lost


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="cogpu test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root/"hub-test"
        self.folder.mkdir()
        self.client = self.folder/f"client-{os.getpid()}"
        self.client.touch()
        defaults = patch.object(cli.preferences, "load", return_value=cli.preferences.DEFAULTS.copy())
        defaults.start()
        self.addCleanup(defaults.stop)
        session = patch.object(owner.chats, "SESSION", "cogpu")
        session.start()
        self.addCleanup(session.stop)

    def test_no_install_or_allocation_on_missing_dependencies(self):
        for missing in (["colab"], ["claude"], ["colab", "claude"]):
            def find(name):
                return None if name.split(".")[0] in missing else name
            with patch.object(cli.doctor.shutil, "which", side_effect=find), \
                    patch.object(cli.sp, "run") as run, patch.object(owner.chats, "chat") as chat:
                with self.assertRaises(RuntimeError) as error:
                    cli.main(["--gpu", "A100"])
                for tool in missing:
                    self.assertIn(tool, str(error.exception))
                run.assert_not_called()
                chat.assert_not_called()

    def test_setup_requires_consent(self):
        for windows in (False, True):
            with patch.object(cli.doctor, "WINDOWS", windows), patch.object(cli.doctor.shutil, "which", return_value=None), \
                    patch.object(sys, "stdin", StringIO("n\n\n")), patch.object(sys.stdin, "isatty", return_value=True), \
                    patch.object(cli.sp, "call") as call, patch.object(cli.sp, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "colab"):
                    cli.main(["setup"])
                call.assert_not_called()
                run.assert_not_called()

    def test_page_refuses_what_it_could_not_explain(self):
        """Each of these used to leave the page waiting, in one case with a GPU billing."""
        answers = {"--version": sp.CompletedProcess([], 0, "1.19.6", ""), "usage": sp.CompletedProcess([], 0, "", "")}
        with patch.object(cli.doctor.shutil, "which", side_effect=lambda x: x), patch.object(sys, "stdin", StringIO()), \
                patch.object(cli.doctor.subprocess, "run", side_effect=lambda args, **_: answers[args[1]]), \
                patch.object(cli.chats, "chat") as chat:
            with self.assertRaisesRegex(RuntimeError, r"1\.19\.6.*upgrade --major"):
                cli.main(["web"])
            answers.update({"--version": sp.CompletedProcess([], 0, "opencode v2.3.2", ""),
                            "usage": sp.CompletedProcess([], 1, "", "Enter the authorization code: Aborted")})
            with self.assertRaisesRegex(RuntimeError, "cogpu login"):
                cli.main(["web"])
            chat.assert_not_called()

    def test_mistyped_options_never_request_a_gpu(self):
        for words in (["-v"], ["--sttop"], ["--stp"], ["--staus"], ["--gup", "L4"], ["--gpu", "L4", "stop"], ["--gpu", "L4", "opencode"]):
            with self.subTest(words), self.assertRaisesRegex(ValueError, "没有申请显卡"):
                cli.options(words)
        with patch.object(cli.preferences, "load", return_value=dict(cli.preferences.DEFAULTS)):
            for words in (["-p", "stop"], ["--continue"], ["--verbose"], ["--desktop"], ["explain this"], ["--", "stop"], ["--", "--sttop"]):
                with self.subTest(words):
                    self.assertEqual(cli.options(words).args, [word for word in words if word != "--"])
            self.assertEqual(cli.options(["--gpu", "l4"]).gpu, "L4")

    def test_management_does_not_require_claude(self):
        with patch.object(cli.doctor.shutil, "which", side_effect=lambda x: x if x.startswith("colab") else None), \
                patch.object(owner.runtimes, "listing", return_value=""), \
                patch.object(cli.sp, "call", return_value=0) as call:
            self.assertEqual(cli.main(["--status"]), 0)
            call.assert_called_once_with(["colab", "usage"], stdin=sp.DEVNULL)

    def test_status_alias_and_unknown_commands_never_allocate(self):
        with patch.object(cli.doctor, "check"), patch.object(owner.chats, "chat") as chat, \
                patch.object(owner.runtimes, "listing", return_value=""), \
                patch.object(cli.sp, "call", return_value=0) as usage:
            for args in (["status"], ["--status"], ["status", "--gpu", "G4"]):
                self.assertEqual(cli.main(args), 0)
                usage.assert_called_with(["colab", "usage"], stdin=sp.DEVNULL)
            for typo in ("stats", "stauts", "Status", "--stats", "-status"):
                with self.assertRaises(ValueError):
                    cli.main([typo])
            chat.assert_not_called()

    def test_context_and_permissions(self):
        args = cli.options(["--atomic", "--context", "128k", "--safe", "--", "-p", "a & b"])
        self.assertEqual((args.gpu, args.context), ("A100", "131072"))
        self.assertEqual((args.mode, args.args), ("off", ["-p", "a & b"]))
        for args in (["--context", "128k"], ["--stop", "--all", "--gpu", "L4"],
                     ["--safe", "--bypass"], ["--wait", "0"], ["--gpu", "T4", "--normal"]):
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                cli.options(args)

    def test_wait_rechecks_after_prior_owner_exits(self):
        chats = owner.chats
        (self.folder/"closing").touch()
        with patch.object(chats.runtimes, "BASE", self.root), \
                patch.object(chats, "HOME", self.root), patch.object(chats, "ACTIVE", self.root/"active"), \
                patch.object(chats, "SESSION", "cogpu"), \
                patch.object(chats.runtimes, "inventory", return_value={}) as inventory, \
                patch.object(chats, "register", side_effect=[chats.ServiceClosing(), RuntimeError("retried")]), \
                patch.object(chats, "active", side_effect=[self.folder, None]), \
                patch.object(chats.time, "sleep") as sleep, self.assertRaisesRegex(RuntimeError, "retried"):
            try:
                chats.chat("auto", "yes", "no", models.NORMAL, "auto", "60")
            finally:
                self.assertEqual(inventory.call_count, 2)
                sleep.assert_called_once_with(.5)

    def test_waits_for_a_cancelled_window_that_was_still_choosing(self):
        chats = owner.chats
        (self.root/"active").write_text(self.folder.name)
        (self.folder/"pid").write_text(str(os.getpid()))
        (self.folder/"request").write_text(f"auto no {models.NORMAL}")
        def inventory():
            card = chats.runtimes.pending("cogpu")
            return {"cogpu": card} if card else {}
        for cancelled, asked in ((True, "registered A100"), (False, "原窗口还在选卡")):
            with self.subTest(cancelled=cancelled), patch.object(chats.runtimes, "BASE", self.root), \
                    patch.object(chats, "HOME", self.root), patch.object(chats, "ACTIVE", self.root/"active"), \
                    patch.object(chats, "SESSION", "cogpu"), redirect_stderr(StringIO()), \
                    patch.object(chats.runtimes, "inventory", side_effect=inventory), \
                    patch.object(chats, "register", side_effect=lambda gpu, *_: (_ for _ in ()).throw(RuntimeError("registered "+gpu))), \
                    patch.object(chats.time, "sleep", side_effect=lambda _: (self.folder/"done").touch()), \
                    self.assertRaisesRegex(RuntimeError, asked):
                if cancelled:
                    (self.folder/"closing").touch()
                try:
                    chats.chat("A100", "yes", "no", models.NORMAL, "auto", "60")
                finally:
                    for name in ("closing", "done"):
                        (self.folder/name).unlink(missing_ok=True)
                    (self.root/"active").write_text(self.folder.name)

    def test_cancel_during_503_never_requests_next_card(self):
        def fake(*args, **kwargs):
            if args[0] == "new":
                (self.folder/"closing").touch()
                return sp.CompletedProcess([], 1, "", "HTTP 503")
            return sp.CompletedProcess([], 0, "No active sessions found on server.", "")
        with patch.object(owner, "colab", side_effect=fake) as call:
            with self.assertRaisesRegex(RuntimeError, "已取消"):
                owner.allocate(self.folder, "cogpu", "auto", "yes", "60")
            self.assertEqual([c.args[0] for c in call.call_args_list], ["new", "sessions"])

    def test_assignment_retry_policy(self):
        with patch.dict(os.environ, COLAB_CLI_ASSIGN_RETRIES="7"):
            for gpu, wait, expected in (("auto", "no", "0"), ("G4", "yes", "0"), ("L4", "no", "7")):
                with patch.object(owner, "colab", return_value=sp.CompletedProcess([], 0)) as request:
                    owner.allocate(self.folder, "cogpu", gpu, wait, "60", Mock())
                    self.assertEqual(request.call_args.kwargs["COLAB_CLI_ASSIGN_RETRIES"], expected)

    def test_a_slow_request_is_never_cut_short(self):
        # Colab saves the session name only once Google replies.
        with patch.object(owner, "colab", return_value=sp.CompletedProcess([], 0)) as request:
            owner.allocate(self.folder, "cogpu", "L4", "no", "60", Mock())
        self.assertIsNone(request.call_args.kwargs["timeout"])

    def test_drive_prompt_moves_to_a_window_that_is_still_open(self):
        request, other, asked = self.folder/"mount", self.folder/f"client-{os.getppid()}", []

        def pause(*args):
            if not request.exists():
                return
            asked.append(request.read_text())
            if len(asked) == 1:
                self.client.unlink()
                other.touch()
            else:
                request.unlink()
        with patch.object(owner, "rpc", side_effect=[["CC_MOUNT"], ["CC_READY=8888:"+"a"*64]]), \
                patch.object(owner, "pause", side_effect=pause):
            owner.prepare(self.folder, "cogpu", "job", Mock(), "ep", [], CC_DRIVE="yes")
        self.assertEqual(asked, [self.client.name, other.name])

    def test_every_window_learns_why_setup_failed(self):
        (self.folder/f"client-{os.getppid()}").touch()
        (self.folder/"done").write_text("1")
        chats = owner.chats
        for reason in ("cogpu: disk full\n", None):
            self.client.touch()
            if reason:
                (self.folder/"result").write_text(reason)
            else:
                (self.folder/"result").unlink()  # cogpu stop ends the owner without a message.
            with patch.object(chats, "HOME", self.root), redirect_stderr(StringIO()) as shown:
                chats.leave(self.folder, None, [0])
            self.assertEqual(shown.getvalue(), reason or "")

    def test_harmless_option_combinations(self):
        for argv, model in ((["--normal", "--model", models.NORMAL], models.NORMAL), (["--atomic", "--atomic"], models.ATOMIC)):
            self.assertEqual(cli.options(argv).model, model)
        for argv in (["--status", "--drive"], ["--status", "--normal"], ["--stop", "--drive"], ["--monitor", "--atomic"]):
            cli.options(argv)
        for argv in (["--normal", "--atomic"], ["--stop", "--normal"], ["--monitor", "--drive"], ["--stop", "--wait"], ["--stop", "x"]):
            with self.assertRaises(SystemExit):
                cli.options(argv)
        with redirect_stdout(StringIO()) as shown:
            self.assertEqual(cli.main(["--gpu", ""]), 0)
        self.assertIn("A100", shown.getvalue())

    def test_named_model_must_fit_before_a_request(self):
        big = dict(model="org/Big-GGUF:Q8_0", size=30e9)
        for gpu, expected in (("auto", "A100"), ("A100", "A100"), ("L4", None)):
            opt = cli.options(["--model", "org/big-gguf", "--gpu", gpu])
            with patch.object(models, "load", return_value=big), redirect_stderr(StringIO()) as shown:
                if expected:
                    cli.use_model(opt)
                    self.assertEqual((opt.gpu, opt.model), (expected, "org/Big-GGUF:Q8_0"))
                    self.assertIn("未经测试", shown.getvalue())
                else:
                    with self.assertRaisesRegex(RuntimeError, "L4 装不下"):
                        cli.use_model(opt)

    def test_only_models_without_a_live_test_are_called_untested(self):
        for name in models.TRIED:
            with patch.object(models, "load", return_value=dict(model=name, size=12e9)), redirect_stderr(StringIO()) as shown:
                cli.use_model(cli.options(["--model", name]))
            self.assertNotIn("未经测试", shown.getvalue())
            self.assertNotIn("未测试", models.title(name))
        self.assertIn("未测试", models.title("org/Other-GGUF:Q4_0"))

    def test_failed_usage_query_says_how_to_log_in(self):
        with patch.object(cli.doctor, "check"), patch.object(cli.runtimes, "inventory", return_value={}), \
                patch.object(cli.runtimes, "listing", return_value=""), patch.object(cli.sp, "call", return_value=7), redirect_stdout(StringIO()), \
                self.assertRaisesRegex(RuntimeError, "cogpu login"):
            cli.main(["--status"])

    def test_rate_limit_retry_after_and_reuse(self):
        with patch.object(owner, "colab", return_value=sp.CompletedProcess([], 1, "", "HTTP 429 Retry-After: 180")) as call, \
                patch.object(owner, "pause") as pause, patch.object(owner, "state", return_value=("ep", "A100", "")):
            self.assertEqual(owner.allocate(self.folder, "cogpu", "auto", "yes", "60", Mock())[0], "ep")
            pause.assert_called_once_with(self.folder, 180)
            self.assertEqual(call.call_count, 1)

    def test_lost_poll_never_relaunches_missing_or_replaced_job(self):
        for reply, current, error in ((["CC_MISSING"], ("ep", "A100", ""), "找不到"),
                                      ([], ("changed", "A100", ""), "换了"),
                                      ([], None, "收回"), ([], None, "保留时间已到")):
            with patch.object(owner, "rpc", side_effect=[["CC_STARTED"], reply]) as rpc, \
                    patch.object(owner, "state", return_value=current), patch.object(owner, "pause"), \
                    self.assertRaisesRegex(RuntimeError, error):
                try:
                    owner.prepare(self.folder, "cogpu", "job", Mock(), "ep", [] if "保留" in error else ["ep"])
                finally:
                    self.assertEqual([c.args[2] for c in rpc.call_args_list], ["launch", "poll"])

    def test_changing_the_model_takes_over_the_parked_gpu_first(self):
        ready = ["CC_READY=8888:"+"a"*64]
        for stay, replies, taken in ((True, [["CC_RESUMED"], ["CC_SWAP=qwen4-atomic"], ready], ["ep"]), (False, [], [])):
            ours, ui = [], Mock()

            def pause(folder, seconds):
                if seconds == 5 and not stay:
                    raise RuntimeError("已取消")
            with patch.object(owner, "rpc", side_effect=[["CC_STARTED"], ["CC_SWAP=qwen4-atomic"], *replies]) as rpc, \
                    patch.object(owner, "pause", side_effect=pause):
                if stay:
                    owner.prepare(self.folder, "cogpu", "job", ui, "ep", ours, CC_MODEL=models.NORMAL)
                else:
                    with self.assertRaisesRegex(RuntimeError, "已取消"):
                        owner.prepare(self.folder, "cogpu", "job", ui, "ep", ours, CC_MODEL=models.NORMAL)
            self.assertEqual([c.args[2] for c in rpc.call_args_list].count("resume"), int(stay))
            self.assertEqual(ours, taken)
            shown = "".join(c.args[0] for c in ui.note.call_args_list)
            self.assertEqual((shown.count("AtomicChat"), shown.count("原版 Qwen4")), (1, 1))

    def test_transient_failure_resumes_same_poll(self):
        with patch.object(owner, "rpc", side_effect=[["CC_STARTED"], sp.TimeoutExpired("colab", 45),
                ["CC_READY=8888:"+"a"*64]]) as rpc, patch.object(owner, "pause"), \
                patch.object(owner, "state", side_effect=[RuntimeError(), ("ep", "L4", "")]):
            self.assertEqual(owner.prepare(self.folder, "cogpu", "job", Mock(), "ep", [])[0], 8888)
            self.assertEqual([c.args[2] for c in rpc.call_args_list], ["launch", "poll", "poll"])

    def test_drive_prompt_split_before_newline(self):
        from lib import drive
        lines = []
        stream = Mock()
        stream.read1.side_effect = [b"https://example.org/auth\r\nPress Enter after ",
                                    b"you have granted access... ", b"Credentials propagated\n", b""]
        drive.translate(stream, lines.append)
        self.assertIn("https://example.org/auth", lines)
        self.assertEqual(sum("Enter" in line for line in lines), 1)
        self.assertIn("已获得授权", lines[-1])

    @unittest.skipUnless(os.name == "nt" or sys.platform == "darwin", "Desktop notifications")
    def test_failed_notification_is_nonfatal(self):
        with patch.object(owner.sp, "run", side_effect=sp.TimeoutExpired("notify", 5)) as notify, patch.object(owner.words, "chosen", return_value="zh"):
            owner.notify_gpu("invalid")
            notify.assert_not_called()
            owner.notify_gpu("A100")
            self.assertIn("已拿到 A100", str(notify.call_args))

    def test_stop_all_continues_after_one_unknown_session(self):
        with patch.object(cli.doctor, "check"), patch.object(cli.chats, "use"), patch.object(cli.chats, "stop"), \
                patch.object(cli.runtimes, "inventory", return_value={"cogpu": "A100", "cogpu-g4": "G4"}), \
                patch.object(cli.runtimes, "listing", return_value=""), patch.object(owner, "retry", side_effect=lambda ask: ask()), \
                patch.object(owner, "state", side_effect=[RuntimeError("mock"), ("ep", "G4", "")]), \
                patch.object(owner, "stop") as release, redirect_stderr(StringIO()):
            self.assertEqual(cli.main(["--stop", "--all"]), 1)
            release.assert_called_once_with("cogpu-g4", "ep")

    def test_version_and_settings_after_other_options_never_start_a_chat(self):
        with patch.object(cli.chats, "chat") as chat, redirect_stdout(StringIO()) as shown:
            cli.main(["--gpu", "L4", "--version"])
            with self.assertRaises(ValueError):
                cli.main(["--gpu", "L4", "--settings", "x"])
            chat.assert_not_called()
        self.assertTrue(shown.getvalue().startswith("cogpu "))

    def test_a_gpu_left_by_a_lost_answer_is_reported(self):
        def line(name, endpoint, card="A100"):
            return f"[{name}] {endpoint} | Hardware: {card} | Shape: Standard | Variant: GPU"
        timeout = "[colab] Allocation request for A100 timed out. Run `colab sessions` to check"
        old, new = line("?", "notebook"), line("?", "left")
        for answer, lists, error, requests in (
                (timeout, [old+"\n"+new]*2, "colab stop -s left ", 1), ("HTTP 503", [old+"\n"+new]*2, "colab stop -s left ", 1),
                ("odd answer", [old+"\n"+new]*2, "colab stop -s left ", 1),
                (timeout, [old], None, 2),  # Opened on Colab's website before
                (timeout, [new, line("cogpu-l4", "left")], None, 2),  # Another window's request, saved a moment later
                (timeout, [line("?", "other", "L4")], None, 2)):
            with self.subTest(answer=answer, lists=lists):
                news = iter([sp.CompletedProcess([], 1, "", answer), sp.CompletedProcess([], 0)])
                listed = iter(lists)

                def colab(op, *args, **kwargs):
                    return next(news) if op == "new" else sp.CompletedProcess([], 0 if op == "sessions" else 1, next(listed) if op == "sessions" else "", "Session 'cogpu' not found.")
                with patch.object(owner, "colab", side_effect=colab) as calls, patch.object(owner, "pause"), patch.object(owner.time, "sleep"):
                    if error:
                        with self.assertRaisesRegex(RuntimeError, error):
                            owner.allocate(self.folder, "cogpu", "A100", "yes", "60", Mock(), before={"notebook": "A100"})
                    else:
                        owner.allocate(self.folder, "cogpu", "A100", "yes", "60", Mock(), before={"notebook": "A100"})
                    self.assertEqual([c.args[0] for c in calls.call_args_list].count("new"), requests)

    def test_time_asleep_counts_towards_the_wait(self):
        clock = [time.time()]
        with patch.object(owner, "colab", side_effect=Account(new=[BUSY])) as calls, patch.object(owner.time, "time", lambda: clock[0]), \
                patch.object(owner, "pause", side_effect=lambda *_: clock.__setitem__(0, clock[0]+7200)), \
                self.assertRaisesRegex(RuntimeError, "等待上限"):
            owner.allocate(self.folder, "cogpu", "A100", "yes", "60", Mock())
        self.assertEqual([c.args[0] for c in calls.call_args_list].count("new"), 1)

    def test_stop_ends_a_window_that_is_still_choosing(self):
        self.assertEqual(cli.runtimes.select({"cogpu": "auto", "cogpu-l4": "L4"}, "A100", "stop"), ["cogpu"])
        self.assertEqual(cli.runtimes.select({"cogpu": "auto", "cogpu-l4": "L4"}, "L4", "stop"), ["cogpu-l4"])
        self.assertEqual(cli.runtimes.select({"cogpu": "auto"}, "T4", "stop"), [])  # It never becomes a T4.
        self.assertEqual(cli.runtimes.select({"cogpu-l4": "L4"}, "A100", "stop"), [])

    def test_stop_without_a_network_ends_the_requests_and_says_so(self):
        with patch.object(cli.doctor, "check"), patch.object(cli.chats, "use") as use, patch.object(cli.chats, "stop") as stop, \
                patch.object(cli.runtimes, "listing", side_effect=RuntimeError("offline")), \
                patch.object(cli.runtimes, "pending", side_effect={"cogpu-l4": "L4"}.get), \
                patch.object(owner, "retry", side_effect=lambda ask: ask()), self.assertRaisesRegex(RuntimeError, "没有确认关机"):
            cli.main(["--stop"])
        use.assert_called_once_with("cogpu-l4")
        stop.assert_called_once()

    def test_429_does_not_change_cards(self):
        with patch.object(owner, "colab", return_value=sp.CompletedProcess([], 1, "", "HTTP 429")) as call:
            with self.assertRaisesRegex(RuntimeError, "429"):
                owner.allocate(self.folder, "cogpu", "auto", "no", "60")
            self.assertEqual(call.call_count, 1)

    def test_no_shutdown_of_replacement(self):
        with patch.object(owner, "state", return_value=("new", "A100", "")), \
                patch.object(owner, "colab") as call, self.assertRaisesRegex(RuntimeError, "已更换"):
            owner.stop("cogpu", "old")
        call.assert_not_called()

    def serve(self, account, gpu="A100", wait="no", error="", pause=None):
        """Run the owner until it fails. Pauses take no time."""
        pauses = iter(range(50))

        def skip(folder, seconds):
            if next(pauses, None) is None:
                raise AssertionError("The owner does not stop")
            if pause:
                pause()
            owner.cancelled(folder)
        output = StringIO()
        with patch.object(owner, "colab", side_effect=account), patch.object(owner, "pause", side_effect=skip), \
                patch.object(owner.time, "sleep"), redirect_stderr(output), self.assertRaisesRegex(Exception, error):
            owner.service(self.folder, gpu, wait, "no", models.NORMAL, "auto", "60")
        return output.getvalue()

    def test_a_cancel_does_not_hide_a_gpu_left_by_a_lost_answer(self):
        left = "[?] left | Hardware: A100 | Shape: Standard | Variant: GPU"
        with patch.object(owner, "pause", side_effect=RuntimeError("已取消。")), patch.object(owner.time, "sleep"), \
                patch.object(owner, "sessions", side_effect=RuntimeError("offline")), self.assertRaisesRegex(RuntimeError, "colab stop -s left "):
            owner.stray(self.folder, {}, "A100", left, Mock())
        with patch.object(owner, "pause", side_effect=RuntimeError("已取消。")), patch.object(owner.time, "sleep"), \
                patch.object(owner, "sessions", return_value=left.replace("[?]", "[cogpu-l4]")):
            owner.stray(self.folder, {}, "A100", left, Mock())  # Another window's request

    def test_a_request_with_an_unknown_result_ends_with_a_billing_warning(self):
        for error, asked, known in ((RuntimeError("无法核对分配结果"), [None], False), (RuntimeError("没有空卡"), [], True)):
            def allocate(folder, name, gpu, wait, minutes, ui, ours, before):
                ours[:] = asked
                raise error
            account = Account()
            with self.subTest(asked=asked), patch.object(owner, "colab", side_effect=account), patch.object(owner, "allocate", side_effect=allocate), \
                    redirect_stderr(StringIO()), self.assertRaises(RuntimeError) as raised:
                owner.service(self.folder, "A100", "no", "no", models.NORMAL, "auto", "60")
            self.assertEqual(raised.exception.settled, known)

    def test_stop_survives_failed_status_checks(self):
        for checks in ([BROKEN], [None, BROKEN], [BROKEN, BROKEN]):
            account = Account("ep", status=checks)
            with patch.object(owner, "colab", side_effect=account), patch.object(owner.time, "sleep"), \
                    redirect_stderr(StringIO()):
                owner.stop("cogpu", "ep")
            self.assertIsNone(account.endpoint)

    def test_stop_reports_a_gpu_it_could_not_check(self):
        account = Account("ep", status=[BROKEN]*9)
        with patch.object(owner, "colab", side_effect=account), patch.object(owner.time, "sleep"), redirect_stderr(StringIO()):
            owner.stop("cogpu", "ep")  # Offline for a while
            self.assertIsNone(account.endpoint)
        account = Account("ep", status=[BROKEN]*9)
        with patch.object(owner, "colab", side_effect=account), patch.object(owner.time, "sleep"), patch.object(owner, "RELEASE", 0), \
                redirect_stderr(StringIO()), self.assertRaisesRegex(RuntimeError, "核对计费"):
            owner.stop("cogpu", "ep")

    def test_gpu_behind_a_lost_reply_is_released(self):
        for reply in (BROKEN, sp.TimeoutExpired("colab", 120)):
            account = Account()
            account.plans["new"] = [account.assign(reply)]
            self.serve(account)
            self.assertIsNone(account.endpoint)
            self.assertEqual(account.sent.count("new"), 1)

    def test_failed_check_after_allocation_does_not_abandon_the_gpu(self):
        account = Account(status=[None, BROKEN], exec=[sp.CompletedProcess([], 0, "CC_ERROR=mock", "")])
        self.serve(account, error="mock")
        self.assertEqual((account.sent.count("new"), account.sent.count("exec")), (1, 1))
        self.assertIsNone(account.endpoint)

    def test_unusable_card_is_released_only_if_requested_here(self):
        for existing, left in ((None, None), ("theirs", "theirs")):
            account = Account(existing, card="T4")
            self.serve(account, error="T4")
            self.assertEqual(account.endpoint, left)

    def test_leaving_during_a_request_releases_the_gpu(self):
        for leave in ((self.folder/"stopping").touch, self.client.unlink):
            account = Account(new=[leave])
            self.serve(account, error="已取消")
            self.assertIsNone(account.endpoint)
            (self.folder/"stopping").unlink(missing_ok=True)

    def test_release_does_not_depend_on_local_cleanup(self):
        (self.root/"monitor").mkdir()
        account = Account(exec=[sp.CompletedProcess([], 0, "CC_ERROR=mock", "")])
        self.serve(account)
        self.assertIsNone(account.endpoint)

    def test_unknown_state_during_a_wait_requests_nothing(self):
        account = Account(new=[BUSY], status=[BROKEN, BROKEN, None])
        with patch.object(owner, "colab", side_effect=account), patch.object(owner, "pause"):
            self.assertIsNone(owner.allocate(self.folder, "cogpu", "A100", "yes", "60", Mock()))
        self.assertEqual(account.sent, ["new", "sessions", "status", "status", "status", "new"])

    def test_unknown_state_ends_with_the_wait(self):
        account = Account(new=[BUSY], status=[BROKEN]*99)
        clock = [time.monotonic()]
        with patch.object(owner, "colab", side_effect=account), patch.object(owner.time, "monotonic", lambda: clock[0]), \
                patch.object(owner, "pause", side_effect=lambda _, seconds: clock.__setitem__(0, clock[0]+seconds)), \
                self.assertRaises(RuntimeError):
            owner.allocate(self.folder, "cogpu", "A100", "yes", "2", Mock())
        self.assertEqual(account.sent.count("new"), 1)

    def test_session_from_elsewhere_during_a_pause_is_kept(self):
        for card in ("A100", "T4"):
            account = Account(new=[BUSY], card=card)

            def pause():
                account.endpoint = "theirs"
                if card == "A100":
                    self.client.unlink()
            output = self.serve(account, wait="yes", pause=pause)
            self.assertEqual((account.endpoint, account.sent.count("stop")), ("theirs", 0))
            self.assertNotIn("关机", output)
            self.client.touch()
            (self.folder/"closing").unlink(missing_ok=True)

    def test_cancelled_wait_with_nothing_to_release_is_quiet(self):
        account = Account(new=[BUSY])
        output = self.serve(account, wait="yes", error="已取消", pause=(self.folder/"closing").touch)
        self.assertNotIn("关机", output)
        self.assertEqual(account.sent.count("stop"), 0)

    def test_killed_client_cancels_a_wait(self):
        account = Account(new=[BUSY])
        self.serve(account, wait="yes", error="已取消", pause=lambda: self.client.unlink(missing_ok=True))
        self.assertEqual(account.sent.count("new"), 1)

    def test_killed_client_releases_the_gpu_during_a_download(self):
        account = Account()
        self.serve(account, error="已取消", pause=lambda: self.client.unlink(missing_ok=True))
        self.assertEqual((account.endpoint, account.sent.count("stop")), (None, 1))

    def test_owner_starts_after_its_client_is_registered(self):
        chats = owner.chats
        seen = []

        def spawn(*args, env, **kwargs):
            seen.extend(chats.clients(Path(env["COGPU_SERVICE"])))
            return Mock(pid=os.getpid())
        with patch.object(chats, "HOME", self.root), patch.object(chats, "ACTIVE", self.root/"active"), \
                patch.object(chats.sp, "Popen", side_effect=spawn):
            chats.register("A100", "yes", "no", models.NORMAL)
        self.assertEqual([entry.name for entry in seen], [self.client.name])

    def test_service_lifecycle(self):
        @contextmanager
        def tunnel(directory, *args):
            self.assertTrue((directory/"header").is_file())
            yield 1234, Mock(is_alive=lambda: True)

        slow = sp.TimeoutExpired("colab", 45)  # Google can take over 30 seconds to open a connection
        for reuse, fail, late in ((False, False, 0), (True, False, 0), (False, True, 0), (True, True, 0),
                                  (True, False, 1), (False, False, 2), (False, False, 3)):
            state = ("ep", "A100", "")
            replies = [["CC_STARTED"], ["CC_ERROR=mock" if fail else "CC_READY=2222:"+"0"*64]]
            if reuse:
                replies += [slow]*late + [["CC_RESUMED"]]
            replies += [slow]*late + [["CC_ARMED"]]
            with patch.object(owner, "state", side_effect=[state if reuse else None, state, state]), \
                    patch.object(owner, "sessions", return_value=""), \
                    patch.object(owner, "rpc", side_effect=replies) as rpc, \
                    patch("progress.sync_status", return_value="NONE"), patch.object(owner, "pause"), patch.object(owner, "stop") as stop, \
                    patch.object(owner, "allocate", return_value=None) as allocate, \
                    patch.object(owner.ssh_bridge, "tunnel", tunnel), \
                    patch.object(owner.chats, "model_info", return_value={"id":models.NORMAL}), \
                    patch.object(owner.chats, "hold", return_value=0) as hold:
                args = (self.folder, "A100", "no", "no", models.NORMAL, "auto", "60")
                if fail:
                    with self.assertRaisesRegex(RuntimeError, "mock"):
                        owner.service(*args)
                    self.assertEqual(stop.called, not reuse)
                    hold.assert_not_called()
                elif late == 3:
                    with self.assertRaisesRegex(RuntimeError, "立即关闭"):
                        owner.service(*args)
                    stop.assert_called_once()
                else:
                    owner.service(*args)
                    hold.assert_called_once()
                    stop.assert_not_called()
                    self.assertEqual(rpc.call_args.args[2], "idle")
                self.assertEqual(allocate.called, not reuse)
                self.assertFalse((self.folder/"tunnel").exists())

    def test_process_liveness_and_lock(self):
        with owner.runtimes.exclusive(self.root/"lock"):
            self.assertTrue(owner.runtimes.process_alive(os.getpid()))
        child = sp.Popen([sys.executable, "-c", "pass"])
        child.wait()
        self.assertFalse(owner.runtimes.process_alive(child.pid))

    def test_owner_counts_as_alive_only_while_it_holds_its_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp)
            (hub/"pid").touch()
            self.assertFalse(owner.runtimes.owner_alive(hub))  # Power loss can leave it empty
            (hub/"pid").write_text(str(os.getpid()))
            self.assertTrue(owner.runtimes.owner_alive(hub))  # Starting, or an older version
            with patch.object(owner.runtimes.sp, "run", side_effect=FileNotFoundError("ps")):
                self.assertTrue(owner.runtimes.owner_alive(hub))  # Small Linux images have no ps
            code = "import runtimes, pathlib, sys\nwith runtimes.exclusive(pathlib.Path(sys.argv[1])): print(flush=True); input()"
            child = sp.Popen([sys.executable, "-c", code, str(hub/"alive")], cwd=Path(owner.__file__).parent,
                                     stdin=sp.PIPE, stdout=sp.PIPE)
            self.addCleanup(child.communicate)
            child.stdout.readline()
            self.assertTrue(owner.runtimes.owner_alive(hub))
            child.kill()
            child.wait()
            self.assertFalse(owner.runtimes.owner_alive(hub))

    def test_claude_uses_local_tunnel(self):
        (self.folder/"header").write_text("X-CC-Session: "+"a"*64)
        (self.folder/"port").write_text("12345")
        with patch.object(owner.chats.sp, "Popen") as spawn:
            spawn.return_value.wait.return_value = 0
            self.assertEqual(owner.chats.run_client(self.folder, models.NORMAL, ["-p", "你好"]), 0)
            self.assertEqual(spawn.call_args.args[0], ["claude", "--model", models.NORMAL, "-p", "你好"])
            self.assertEqual(spawn.call_args.kwargs["env"]["ANTHROPIC_BASE_URL"], "http://127.0.0.1:12345")
