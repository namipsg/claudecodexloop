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
        self.auto.stop("task")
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
            "tool_name": "mcp__intercom__join_autonomous_run", "tool_input": {"task_id": "task", "run_id": self.auto.status("task")["id"]},
            "tool_response": {"isError": False, "id": self.auto.status("task")["id"]},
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
                self.store.post_note("task", "claude", number, "Verify result.txt.", run_id=self.auto.status("task")["id"])
            elif number == 1:
                self.store.review("task", "claude", number, "request-changes", "Verify the second case.", run_id=self.auto.status("task")["id"])
            else:
                self.assertEqual((self.project / "result.txt").read_text(), "first\nsecond\n")
                self.store.review("task", "claude", number, "approve", "Verified both lines.", run_id=self.auto.status("task")["id"])
        worker.wait(timeout=5)
        self.assertEqual(self.auto.status("task")["state"], "completed")
        self.assertEqual(desktop_hook(self.db, {"hook_event_name": "Stop", "session_id": "desktop-session"}), {})

    def test_desktop_bridge_rejects_rebinding_and_detects_missing_update(self):
        self.configure(claude_transport="desktop")
        self.auto.bind_desktop("task", "desktop", self.auto.status("task")["id"])
        with self.assertRaises(IntercomError) as context:
            self.auto.bind_desktop("task", "another-session", self.auto.status("task")["id"])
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
        self.auto.bind_desktop("task", "desktop-executor", self.auto.status("task")["id"])
        worker = self.start_worker()
        for number in (1, 2):
            self.wait_for(lambda: any(
                d["agent"] == "claude" and d["round_number"] == number and d["state"] == "started"
                for d in self.auto.status("task")["dispatches"]
            ))
            response = desktop_hook(self.db, {"hook_event_name": "Stop", "session_id": "desktop-executor"})
            self.assertEqual(response["decision"], "block")
            self.assertIn("executor", response["reason"])
            self.store.begin("task", "claude", number, run_id=self.auto.status("task")["id"])
            (self.project / "result.txt").write_text("first\n" if number == 1 else "first\nsecond\n")
            self.store.post_report("task", "claude", number, "Verified result.txt.", run_id=self.auto.status("task")["id"])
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

    def test_existing_hook_timeout_is_upgraded_in_place(self):
        settings = self.project / "old-settings.json"
        self.assertEqual(self.raw("auto-install-desktop-hooks", "--settings-file", str(settings)).returncode, 0)
        old = json.loads(settings.read_text())
        old["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 600
        old["model"] = "preserved-model"
        old["permissions"] = {"defaultMode": "manual"}
        settings.write_text(json.dumps(old))
        self.assertEqual(self.raw("auto-install-desktop-hooks", "--settings-file", str(settings)).returncode, 0)
        updated = json.loads(settings.read_text())
        self.assertEqual(updated["hooks"]["Stop"][0]["hooks"][0]["timeout"], 3660)
        self.assertEqual(updated["model"], old["model"])
        self.assertEqual(updated["permissions"], old["permissions"])
        self.assertEqual(len(updated["hooks"]["Stop"]), 1)

    def test_desktop_session_failure_stops_the_run(self):
        self.configure(claude_transport="desktop")
        self.auto.bind_desktop("task", "desktop", self.auto.status("task")["id"])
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

    def test_desktop_join_wait_does_not_consume_turn_or_run_budget(self):
        self.store.post_note("task", "claude", 1, "Ready before the delayed join.")
        run = self.configure(claude_transport="desktop", max_seconds=0.3,
                             turn_timeout_seconds=0.2, join_timeout_seconds=3)
        worker = self.start_worker()
        self.wait_for(lambda: self.auto.status("task")["state"] == "awaiting_join")
        time.sleep(0.4)  # Longer than both execution budgets; still no agent is attached.
        pending = self.auto.status("task")
        self.assertEqual(pending["state"], "awaiting_join")
        self.assertEqual(pending["dispatches"], [])
        self.assertIsNone(pending["started_at"])
        self.assertIsNone(pending["deadline"])
        self.assertIsNone(self.store.status("task")["round"]["started_at"])
        self.auto.stop("task", run["id"])
        worker.wait(timeout=5)

    def test_hourly_defaults_and_budget_start_at_actual_attachment(self):
        from unittest.mock import patch
        run = self.auto.configure("task", self.project, "Verified output")
        self.assertEqual((run["max_seconds"], run["turn_timeout_seconds"], run["join_timeout_seconds"]),
                         (3600, 3600, 3600))
        later = run["created_at"] + 900
        with patch("intercom_autonomy.time.time", return_value=later):
            attached = self.auto.bind_desktop("task", "actual-session", run["id"])
        self.assertEqual(attached["started_at"], later)
        self.assertEqual(attached["deadline"], later + 3600)
        self.assertEqual(attached["attached_at"], later)

    def test_expired_join_cannot_bind_or_redirect_to_replacement(self):
        old = self.configure(claude_transport="desktop")
        self.auto.stop("task", old["id"])
        new = self.configure(claude_transport="desktop")
        with self.assertRaises(IntercomError) as error:
            self.auto.validate_join("task", old["id"])
        self.assertEqual(error.exception.code, "run_finished")
        response = desktop_hook(self.db, {"hook_event_name": "PostToolUse", "session_id": "stale-session",
            "tool_name": "mcp__intercom__join_autonomous_run", "tool_input": {"task_id": "task", "run_id": old["id"]},
            "tool_response": {"structuredContent": {"id": old["id"]}}})
        self.assertIn("failed", response["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.auto.status("task", new["id"])["claude_session"])
        self.assertEqual(self.auto.status("task", new["id"])["dispatches"], [])

    def test_join_admission_deadline_is_enforced(self):
        from unittest.mock import patch
        run = self.configure(claude_transport="desktop", join_timeout_seconds=1)
        with patch("intercom_autonomy.time.time", return_value=run["join_deadline"] + 1):
            for operation in (lambda: self.auto.validate_join("task", run["id"]),
                              lambda: self.auto.bind_desktop("task", "late", run["id"])):
                with self.assertRaises(IntercomError) as error:
                    operation()
                self.assertEqual(error.exception.code, "run_expired")
        self.assertIsNone(self.auto.status("task")["claude_session"])

    def test_legacy_task_only_join_response_cannot_attach_latest_run(self):
        run = self.configure(claude_transport="desktop")
        response = desktop_hook(self.db, {"hook_event_name": "PostToolUse", "session_id": "old-client",
            "tool_name": "mcp__intercom__join_autonomous_run", "tool_input": {"task_id": "task"},
            "tool_response": {"id": run["id"]}})
        self.assertIn("run_id_required", response["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.auto.status("task")["claude_session"])

    def test_start_hook_reads_exact_run_id_from_text_response(self):
        run = self.configure(claude_transport="desktop")
        response = desktop_hook(self.db, {"hook_event_name": "PostToolUse", "session_id": "actual-start-session",
            "tool_name": "mcp__intercom__start_autonomous_run", "tool_input": {"task_id": "task"},
            "tool_response": json.dumps({"content": [{"type": "text", "text": json.dumps({"id": run["id"]})}]})})
        self.assertIn("attached", response["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.auto.status("task", run["id"])["claude_session"], "actual-start-session")

    def test_late_autonomous_report_is_fenced_after_expiry(self):
        from unittest.mock import patch
        run = self.configure()
        owned = self.auto.claim("task", run["id"])
        self.auto.dispatch(owned, 1, "note", "claude")
        with self.assertRaises(IntercomError) as error:
            self.store.post_note("task", "claude", 1, "unscoped")
        self.assertEqual(error.exception.code, "run_context_required")
        self.store.post_note("task", "claude", 1, "Current note", run_id=run["id"])
        self.auto.dispatch(owned, 1, "execute", "codex")
        self.store.begin("task", "codex", 1, run_id=run["id"])
        dispatch = self.auto.status("task")["dispatches"][-1]
        with patch("intercom_store.time.time", return_value=dispatch["started_at"] + run["turn_timeout_seconds"] + 0.1):
            with self.assertRaises(IntercomError) as error:
                self.store.post_report("task", "codex", 1, "Expired turn", run_id=run["id"])
            self.assertEqual(error.exception.code, "stale_dispatch")
        with self.auto.store._connect(write=True) as db:
            db.execute("UPDATE autonomous_runs SET deadline=? WHERE id=?", (time.time() - 1, run["id"]))
        with self.assertRaises(IntercomError) as error:
            self.store.post_report("task", "codex", 1, "Late cached report", run_id=run["id"])
        self.assertEqual(error.exception.code, "stale_run")
        self.assertIsNone(self.store.status("task")["round"]["report"])

    def test_attachment_timeout_is_separate_and_dispatches_nothing(self):
        self.configure(claude_transport="desktop", join_timeout_seconds=0.25)
        result = self.run_auto()
        self.assertEqual((result["state"], result["reason"]), ("limit_reached", "attachment_timeout"))
        self.assertEqual(result["dispatches"], [])

    def test_existing_database_migrates_without_changing_old_limits(self):
        # A previously released schema, without the attachment fields or waiting state.
        with self.store._connect(write=True) as db:
            db.execute("""CREATE TABLE autonomous_runs (
                id TEXT PRIMARY KEY, task_id TEXT NOT NULL, project_path TEXT NOT NULL,
                milestone TEXT NOT NULL, max_seconds REAL NOT NULL, max_rounds INTEGER NOT NULL,
                stagnation_limit INTEGER NOT NULL, turn_timeout_seconds REAL NOT NULL,
                first_round INTEGER NOT NULL, claude_transport TEXT NOT NULL DEFAULT 'desktop',
                commands TEXT, state TEXT NOT NULL DEFAULT 'configured', reason TEXT,
                created_at REAL NOT NULL, started_at REAL, deadline REAL, finished_at REAL,
                stop_requested INTEGER NOT NULL DEFAULT 0, owner_pid INTEGER, owner_token TEXT,
                claude_session TEXT, codex_session TEXT)""")
            db.execute("CREATE UNIQUE INDEX one_active_run_per_task ON autonomous_runs(task_id) "
                       "WHERE state IN ('configured','running','stopping')")
            db.execute("INSERT INTO autonomous_runs(id,task_id,project_path,milestone,max_seconds,max_rounds,"
                       "stagnation_limit,turn_timeout_seconds,first_round,state,created_at) "
                       "VALUES('old','task',?,'Old milestone',3500,10,2,600,1,'limit_reached',?)",
                       (str(self.project), time.time() - 10000))
        new = self.configure(claude_transport="desktop")
        old = self.auto.status("task", "old")
        self.assertEqual((old["max_seconds"], old["turn_timeout_seconds"], old["state"]), (3500, 600, "limit_reached"))
        with self.store._connect() as db:
            index = db.execute("SELECT sql FROM sqlite_master WHERE name='one_active_run_per_task'").fetchone()[0]
        self.assertIn("awaiting_join", index)
        self.assertIsNotNone(new["join_deadline"])

    def test_old_client_insert_gets_join_deadline_on_claim(self):
        self.configure()
        self.auto.stop("task")
        with self.store._connect(write=True) as db:
            db.execute("INSERT INTO autonomous_runs(id,task_id,project_path,milestone,max_seconds,max_rounds,"
                       "stagnation_limit,turn_timeout_seconds,first_round,created_at) "
                       "VALUES('cached-client','task',?,'Verified',3600,5,2,3600,1,?)",
                       (str(self.project), time.time()))
        owned = self.auto.claim("task", "cached-client")
        self.assertEqual(owned["state"], "awaiting_join")
        self.assertIsNotNone(owned["join_deadline"])
        self.assertIsNone(owned["started_at"])
        self.assertIsNone(owned["deadline"])
        self.assertFalse(self.auto.dispatch(owned, 1, "note", "claude"))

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
