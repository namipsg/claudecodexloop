import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intercom_autonomy import AutonomousStore, codex_binary, desktop_hook
from intercom_store import IntercomError, IntercomStore


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/autonomous_agent.py"


class AutonomousTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="intercom-autonomy-")
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name)
        self.db = self.project / "state #1.sqlite3"
        self.store = IntercomStore(self.db)
        self.auto = AutonomousStore(self.db)
        self.store.start("task", "claude", "codex", "Write and verify result.txt.")

    def configure(self, supervisor="two-rounds", executor="two-rounds", **limits):
        task = self.store.status("task")["task"]
        modes = {task["supervisor"]: supervisor, task["executor"]: executor}
        commands = {agent: [sys.executable, "-B", str(FIXTURE), mode] for agent, mode in modes.items()}
        options = dict(max_seconds=15, max_rounds=3, turn_timeout_seconds=5,
                       commands=commands, claude_transport="cli")
        options.update(limits)
        return self.auto.configure("task", self.project, "Verify both lines in result.txt.", **options)

    def raw(self, *args, **kwargs):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "intercom.py"), "--db", str(self.db), *args],
            capture_output=True, text=True, timeout=20, **kwargs,
        )

    def run_auto(self):
        process = self.raw("auto-run", "task")
        self.assertEqual(process.returncode, 0, process.stderr)
        return json.loads(process.stdout)

    def start_worker(self):
        process = subprocess.Popen(
            [sys.executable, "-B", str(ROOT / "intercom.py"), "--db", str(self.db), "auto-run", "task"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.cleanup_process, process)
        return process

    @staticmethod
    def cleanup_process(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def wait_for(self, predicate):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.03)
        self.fail("The expected coordinator state did not arrive.")

    def assert_child_stopped(self):
        pid = int((self.project / "child.pid").read_text())
        def stopped():
            state = subprocess.run(["ps", "-p", str(pid), "-o", "stat="], capture_output=True, text=True)
            return not state.stdout.strip() or state.stdout.strip().startswith("Z")
        self.wait_for(stopped)

    def test_complete_two_rounds_with_both_role_assignments(self):
        for supervisor, executor in (("claude", "codex"), ("codex", "claude")):
            with self.subTest(supervisor=supervisor):
                if supervisor == "codex":
                    self.db = self.project / "reversed.sqlite3"
                    self.store = IntercomStore(self.db)
                    self.auto = AutonomousStore(self.db)
                    self.store.start("task", supervisor, executor, "Write and verify result.txt.")
                self.configure()
                result = self.run_auto()
                self.assertEqual(result["state"], "completed")
                self.assertEqual(result["reason"], "milestone_approved")
                self.assertEqual(
                    [item["action"] for item in result["dispatches"]],
                    ["note", "execute", "review", "execute", "review"],
                )
                self.assertTrue(all(item["state"] == "completed" for item in result["dispatches"]))
                history = self.store.history("task")["rounds"]
                self.assertEqual(history[0]["feedback"], history[1]["note"])
                self.assertEqual(history[1]["state"], "closed")
                self.assertFalse(any(row["bypassed"] for row in history))
                self.assertEqual(self.project.joinpath("result.txt").read_text(), "first\nsecond\n")

    def test_round_limit_allows_the_final_review(self):
        self.configure(max_rounds=1)
        result = self.run_auto()
        self.assertEqual((result["state"], result["reason"]), ("limit_reached", "round_limit"))
        self.assertEqual(len(result["dispatches"]), 3)
        self.assertEqual(self.store.status("task")["round"]["number"], 2)

    def test_repeated_feedback_stops_the_loop(self):
        self.configure(supervisor="repeat", max_rounds=5)
        result = self.run_auto()
        self.assertEqual((result["state"], result["reason"]), ("needs_attention", "repeated_feedback"))
        self.assertEqual(len(result["dispatches"]), 5)

    def test_missing_updates_and_agent_errors_require_attention(self):
        for mode, expected in (("no-update", "agent_returned_without_required_update"), ("fail", "exited with code 7")):
            with self.subTest(mode=mode):
                self.configure(supervisor=mode)
                result = self.run_auto()
                self.assertEqual(result["state"], "needs_attention")
                self.assertIn(expected, result["reason"])
                self.assertIsNone(self.store.status("task")["round"]["note"])

    def test_deadline_and_turn_timeout_terminate_descendants(self):
        for limits, reason in (
            ({"max_seconds": 0.6}, "deadline"),
            ({"turn_timeout_seconds": 0.6}, "turn_timeout"),
        ):
            with self.subTest(reason=reason):
                self.configure(supervisor="sleep", **limits)
                result = self.run_auto()
                self.assertEqual((result["state"], result["reason"]), ("limit_reached", reason))
                self.assert_child_stopped()
                (self.project / "child.pid").unlink()

    def test_operator_stop_and_duplicate_coordinator(self):
        self.configure(supervisor="sleep")
        worker = self.start_worker()
        self.wait_for(lambda: (self.project / "child.pid").exists())
        second = self.raw("auto-run", "task")
        self.assertEqual(second.returncode, 1)
        self.assertEqual(json.loads(second.stderr)["code"], "runner_active")
        self.auto.stop("task")
        worker.wait(timeout=5)
        status = self.auto.status("task")
        self.assertEqual(status["state"], "stopped", status)
        self.assert_child_stopped()

    def test_invalid_configuration_and_conflicting_runs(self):
        for limits in ({"max_seconds": float("inf")}, {"max_seconds": -1}, {"max_rounds": 1.5}):
            with self.assertRaises(IntercomError):
                self.configure(**limits)
        self.configure()
        with self.assertRaises(IntercomError) as context:
            self.configure()
        self.assertEqual(context.exception.code, "run_exists")
        self.auto.stop("task")
        self.assertEqual(self.run_auto()["state"], "stopped")

    def test_interrupted_dispatch_is_not_replayed(self):
        self.configure()
        script = (
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "from intercom_autonomy import AutonomousStore; "
            "s=AutonomousStore(sys.argv[2]); r=s.claim('task'); "
            "s.dispatch(r,1,'note','claude')"
        )
        subprocess.run([sys.executable, "-B", "-c", script, str(ROOT), str(self.db)], check=True)
        result = self.run_auto()
        self.assertEqual(result["state"], "needs_attention")
        self.assertIn("ambiguous_dispatch", result["reason"])
        self.assertEqual(len(result["dispatches"]), 1)
        self.assertIsNone(self.store.status("task")["round"]["note"])

    def test_legacy_task_updates_create_transactional_events(self):
        run = self.configure()
        self.store.post_note("task", "claude", 1, "Verify it.")
        self.store.begin("task", "codex", 1)
        with self.assertRaises(IntercomError):
            self.store.begin("task", "codex", 1)
        self.store.post_report("task", "codex", 1, "Verified.")
        with self.store._connect() as db:
            kinds = [row[0] for row in db.execute("SELECT kind FROM intercom_events ORDER BY id")]
        self.assertEqual(kinds, ["note_saved", "round_claimed", "report_saved"])
        self.auto.signal("task", run["id"], "Stop")
        self.auto.signal("task", run["id"], "Stop")
        self.assertEqual(self.auto.status("task")["dispatches"], [])

    def test_unrelated_hook_has_no_side_effects(self):
        result = self.raw("auto-hook", input='{"hook_event_name":"Stop"}',
                          env={key: value for key, value in os.environ.items() if not key.startswith("INTERCOM_")})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["reason"], "outside_autonomous_run")
        self.assertEqual(desktop_hook(self.db, {"session_id": "unrelated", "hook_event_name": "Stop"}), {})

    def test_desktop_bridge_uses_same_session_without_cli_authentication(self):
        self.configure(claude_transport="desktop")
        attached = desktop_hook(self.db, {
            "hook_event_name": "PostToolUse", "session_id": "desktop-session",
            "tool_name": "mcp__intercom__join_autonomous_run", "tool_input": {"task_id": "task"},
            "tool_response": {"isError": False},
        })
        self.assertIn("attached", attached["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(desktop_hook(self.db, {"session_id": "other", "hook_event_name": "Stop"}), {})
        worker = self.start_worker()
        for action in ("note", "review", "review"):
            self.wait_for(lambda: any(
                d["agent"] == "claude" and d["action"] == action and d["state"] == "started"
                for d in self.auto.status("task")["dispatches"]
            ))
            response = desktop_hook(self.db, {"hook_event_name": "Stop", "session_id": "desktop-session"})
            self.assertEqual(response["decision"], "block")
            self.assertIn("no supervision bypass", response["reason"])
            snapshot = self.store.status("task")
            number = snapshot["round"]["number"]
            if action == "note":
                self.store.post_note("task", "claude", number, "Verify result.txt.")
            elif number == 1:
                self.store.review("task", "claude", number, "request-changes", "Verify the second case.")
            else:
                self.assertEqual((self.project / "result.txt").read_text(), "first\nsecond\n")
                self.store.review("task", "claude", number, "approve", "Verified both lines.")
        worker.wait(timeout=5)
        self.assertEqual(self.auto.status("task")["state"], "completed")
        self.assertEqual(desktop_hook(self.db, {"hook_event_name": "Stop", "session_id": "desktop-session"}), {})

    def test_desktop_bridge_rejects_rebinding_and_detects_missing_update(self):
        self.configure(claude_transport="desktop")
        self.auto.bind_desktop("task", "desktop")
        with self.assertRaises(IntercomError) as context:
            self.auto.bind_desktop("task", "another-session")
        self.assertEqual(context.exception.code, "session_bound")
        worker = self.start_worker()
        self.wait_for(lambda: bool(self.auto.status("task")["dispatches"]))
        payload = {"hook_event_name": "Stop", "session_id": "desktop"}
        self.assertEqual(desktop_hook(self.db, payload)["decision"], "block")
        self.assertEqual(desktop_hook(self.db, payload), {})
        worker.wait(timeout=5)
        self.assertEqual(self.auto.status("task")["state"], "needs_attention")
        self.assertEqual(self.auto.status("task")["reason"], "agent_returned_without_required_update")

    def test_desktop_executor_receives_notes_and_reports_without_bypass(self):
        self.db = self.project / "desktop-executor.sqlite3"
        self.store = IntercomStore(self.db)
        self.auto = AutonomousStore(self.db)
        self.store.start("task", "codex", "claude", "Verify result.txt.")
        self.configure(claude_transport="desktop")
        self.auto.bind_desktop("task", "desktop-executor")
        worker = self.start_worker()
        for number in (1, 2):
            self.wait_for(lambda: any(
                d["agent"] == "claude" and d["round_number"] == number and d["state"] == "started"
                for d in self.auto.status("task")["dispatches"]
            ))
            response = desktop_hook(self.db, {"hook_event_name": "Stop", "session_id": "desktop-executor"})
            self.assertEqual(response["decision"], "block")
            self.assertIn("executor", response["reason"])
            self.store.begin("task", "claude", number)
            (self.project / "result.txt").write_text("first\n" if number == 1 else "first\nsecond\n")
            self.store.post_report("task", "claude", number, "Verified result.txt.")
        worker.wait(timeout=5)
        self.assertEqual(self.auto.status("task")["state"], "completed")
        self.assertFalse(any(row["bypassed"] for row in self.store.history("task")["rounds"]))

    def test_hook_installation_preserves_settings_and_is_idempotent(self):
        settings = self.project / "settings.json"
        settings.write_text(json.dumps({"model": "existing-model", "permissions": {"defaultMode": "manual"}}))
        first = self.raw("auto-install-desktop-hooks", "--settings-file", str(settings))
        self.assertEqual(first.returncode, 0, first.stderr)
        original = settings.read_bytes()
        second = self.raw("auto-install-desktop-hooks", "--settings-file", str(settings))
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(settings.read_bytes(), original)
        parsed = json.loads(original)
        self.assertEqual(parsed["model"], "existing-model")
        self.assertEqual(parsed["permissions"], {"defaultMode": "manual"})
        self.assertEqual(len(parsed["hooks"]["Stop"]), 1)

    def test_desktop_session_failure_stops_the_run(self):
        self.configure(claude_transport="desktop")
        self.auto.bind_desktop("task", "desktop")
        worker = self.start_worker()
        self.wait_for(lambda: bool(self.auto.status("task")["dispatches"]))
        self.assertEqual(desktop_hook(self.db, {"hook_event_name": "StopFailure", "session_id": "desktop"}), {})
        worker.wait(timeout=5)
        status = self.auto.status("task")
        self.assertEqual((status["state"], status["reason"]), ("needs_attention", "desktop_api_error"))

    def test_codex_discovery_with_desktop_path(self):
        from unittest.mock import patch
        apps = self.project / "Applications"
        bundle = apps / "ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
        bundle.parent.mkdir(parents=True)
        bundle.write_text("#!/bin/sh\nexit 0\n")
        bundle.chmod(0o755)
        with patch("intercom_autonomy.shutil.which", return_value=None):
            self.assertEqual(codex_binary(applications=apps, home=self.project / "home"), str(bundle))

    def test_codex_discovery_prefers_executable_on_path(self):
        directory = self.project / "bin"
        directory.mkdir()
        executable = directory / "codex"
        executable.write_text("#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)
        from unittest.mock import patch
        with patch.dict(os.environ, {"PATH": str(directory)}):
            self.assertEqual(codex_binary(applications=self.project / "apps", home=self.project), str(executable))

    def test_codex_discovery_skips_nonexecutable_bundle_and_checks_home(self):
        from unittest.mock import patch
        apps = self.project / "Applications"
        bundle = apps / "Codex.app/Contents/Resources/codex"
        bundle.parent.mkdir(parents=True)
        bundle.write_text("not executable\n")
        bundle.chmod(0o644)
        home = self.project / "home"
        executable = home / ".codex/bin/codex"
        executable.parent.mkdir(parents=True)
        executable.write_text("#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)
        with patch("intercom_autonomy.shutil.which", return_value=None):
            self.assertEqual(codex_binary(applications=apps, home=home), str(executable))
            executable.unlink()
            self.assertIsNone(codex_binary(applications=apps, home=home))


if __name__ == "__main__":
    unittest.main()
