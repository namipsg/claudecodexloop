import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CLI = Path(__file__).resolve().parents[1] / "intercom.py"


class IntercomTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="intercom-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "shared project #1.sqlite3"
        self.workdirs = {agent: self.root / agent for agent in ("claude", "codex")}
        for directory in self.workdirs.values():
            directory.mkdir()

    def raw(self, *args, body=None):
        cwd = self.root
        if "--agent" in args:
            cwd = self.workdirs[args[args.index("--agent") + 1]]
        return subprocess.run(
            [sys.executable, "-B", str(CLI), "--db", str(self.db), *args],
            cwd=cwd,
            input=body,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=False,
        )

    def call(self, *args, body=None, error=None):
        result = self.raw(*args, body=body)
        if error:
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertEqual(result.stdout, "")
            payload = json.loads(result.stderr)
            self.assertEqual(payload["code"], error)
            return payload
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def start_task(self, task, supervisor="claude", executor="codex", *, error=None):
        return self.call(
            "start", task, "--supervisor", supervisor, "--executor", executor,
            "--text", "Implement the change and verify it.", error=error,
        )

    def act(self, command, task, agent, number, *args, body=None, error=None):
        return self.call(
            command, task, "--agent", agent, "--round", str(number), *args,
            body=body, error=error,
        )

    def assert_no_report(self, task, supervisor):
        result = self.call("pending-report", task, "--agent", supervisor)
        self.assertEqual(result["code"], "no_reportback")
        self.assertEqual(result["message"], "No reportback to read.")

    def test_interleaved_feedback_loops_with_both_assignments(self):
        cases = (
            ("status-command", "claude", "codex"),
            ("help-text", "codex", "claude"),
        )
        for task, supervisor, executor in cases:
            created = self.start_task(task, supervisor, executor)
            self.assertEqual(created["round"]["state"], "awaiting_note")
            self.assertEqual(created["task"]["supervisor"], supervisor)
            self.assertEqual(created["task"]["executor"], executor)
            self.assert_no_report(task, supervisor)
            self.act("note", task, supervisor, 1, "--text", f"Verify {task} output.")

        for number in (1, 2):
            for task, supervisor, executor in cases:
                with self.subTest(task=task, round=number):
                    note = f"Verify {task} output." if number == 1 else f"Verify {task} when empty."
                    claimed = self.act("begin", task, executor, number)
                    self.assertEqual(claimed["round"]["note"], note)
                    self.assertFalse(claimed["round"]["bypassed"])
                    self.assert_no_report(task, supervisor)

                    report = f"Updated {task}.\nVerification passed — round {number}.\n"
                    saved = self.act("report", task, executor, number, "--file", "-", body=report)
                    self.assertEqual(saved["round"]["state"], "awaiting_review")
                    pending = self.call("pending-report", task, "--agent", supervisor)
                    self.assertEqual(pending["round"]["number"], number)
                    self.assertEqual(pending["round"]["report"], report)

                    decision = "request-changes" if number == 1 else "approve"
                    feedback = f"Verify {task} when empty." if number == 1 else "Verified both cases."
                    reviewed = self.act(
                        "review", task, supervisor, number, "--decision", decision, "--text", feedback,
                    )
                    self.assertEqual(reviewed["reviewed_round"], number)
                    self.assert_no_report(task, supervisor)
                    if number == 1:
                        self.assertEqual(reviewed["round"]["number"], 2)
                        self.assertEqual(reviewed["round"]["state"], "ready")
                        self.assertEqual(reviewed["round"]["note"], feedback)
                    else:
                        self.assertEqual(reviewed["round"]["state"], "closed")

        for task, supervisor, executor in cases:
            history = self.call("history", task)
            self.assertEqual(history["task"]["supervisor"], supervisor)
            self.assertEqual(history["task"]["executor"], executor)
            first, second = history["rounds"]
            self.assertEqual(first["state"], "changes_requested")
            self.assertEqual(second["state"], "closed")
            self.assertEqual(first["feedback"], second["note"])
            self.assertEqual(second["feedback"], "Verified both cases.")
            self.act("begin", task, executor, 2, error="round_unavailable")

    def test_one_message_bypass_is_recorded_and_does_not_carry_forward(self):
        self.start_task("urgent", supervisor="codex", executor="claude")
        missing = self.act("begin", "urgent", "claude", 1, error="missing_note")
        self.assertEqual(missing["message"], "No supervisor note for this round.")
        initial = self.call("status", "urgent")["round"]
        self.assertEqual(initial["state"], "awaiting_note")
        self.assertIsNone(initial["started_at"])
        self.assertFalse(initial["bypassed"])
        self.act("report", "urgent", "claude", 1, "--text", "Too soon.", error="report_unavailable")

        claim = self.act("begin", "urgent", "claude", 1, "--bypass-supervision-note")["round"]
        self.assertEqual(claim["state"], "in_progress")
        self.assertTrue(claim["bypassed"])
        self.assertIsNone(claim["note"])
        self.act(
            "begin", "urgent", "claude", 1, "--bypass-supervision-note", error="round_unavailable",
        )
        self.act("report", "urgent", "claude", 1, "--text", "Initial work complete.")
        pending = self.call("pending-report", "urgent", "--agent", "codex")
        self.assertTrue(pending["round"]["bypassed"])
        self.act(
            "review", "urgent", "codex", 1, "--decision", "request-changes",
            "--text", "Verify a second case.",
        )
        self.act("begin", "urgent", "claude", 1, "--bypass-supervision-note", error="stale_round")
        next_claim = self.act("begin", "urgent", "claude", 2)["round"]
        self.assertEqual(next_claim["note"], "Verify a second case.")
        self.assertFalse(next_claim["bypassed"])
        self.act("report", "urgent", "claude", 2, "--text", "Second case passed.")
        self.act("review", "urgent", "codex", 2, "--decision", "approve", "--text", "Verified.")
        rounds = self.call("history", "urgent")["rounds"]
        self.assertEqual([row["bypassed"] for row in rounds], [True, False])

        self.start_task("later", supervisor="codex", executor="claude")
        self.act("begin", "later", "claude", 1, error="missing_note")

    def test_available_note_takes_precedence_over_bypass(self):
        self.start_task("note-arrived")
        self.act("note", "note-arrived", "claude", 1, "--text", "Use this note.")
        claimed = self.act("begin", "note-arrived", "codex", 1, "--bypass-supervision-note")
        self.assertEqual(claimed["round"]["note"], "Use this note.")
        self.assertFalse(claimed["round"]["bypassed"])

    def test_roles_are_fixed_and_enforced(self):
        self.start_task("bad-assignment", "claude", "claude", error="same_agent")
        self.assertFalse(self.db.exists())
        self.start_task("fixed")
        self.start_task("fixed", "codex", "claude", error="task_exists")
        self.act("note", "fixed", "codex", 1, "--text", "Wrong role.", error="wrong_role")
        self.act("begin", "fixed", "claude", 1, "--bypass-supervision-note", error="wrong_role")
        self.act("report", "fixed", "claude", 1, "--text", "Wrong role.", error="wrong_role")
        self.call("pending-report", "fixed", "--agent", "codex", error="wrong_role")
        self.act(
            "review", "fixed", "codex", 1, "--decision", "approve",
            "--text", "Wrong role.", error="wrong_role",
        )
        self.act(
            "review", "fixed", "claude", 1, "--decision", "approve",
            "--text", "Write before report.", error="no_reportback",
        )
        status = self.call("status", "fixed")
        self.assertEqual(status["task"]["supervisor"], "claude")
        self.assertEqual(status["task"]["executor"], "codex")
        self.assertEqual(status["round"]["state"], "awaiting_note")

    def test_late_writes_cannot_modify_the_current_round(self):
        self.start_task("stale")
        self.act("note", "stale", "claude", 1, "--text", "First note.")
        self.act("begin", "stale", "codex", 1)
        self.act("report", "stale", "codex", 1, "--text", "First report.")
        self.act(
            "review", "stale", "claude", 1, "--decision", "request-changes", "--text", "Follow up.",
        )
        self.act("begin", "stale", "codex", 2)
        self.act("report", "stale", "codex", 1, "--text", "Delayed report.", error="stale_round")
        self.act("report", "stale", "codex", 2, "--text", "Second report.")
        self.act(
            "review", "stale", "claude", 1, "--decision", "approve",
            "--text", "Delayed review.", error="stale_round",
        )
        pending = self.call("pending-report", "stale", "--agent", "claude")
        self.assertEqual(pending["round"]["report"], "Second report.")
        self.assertEqual(pending["round"]["state"], "awaiting_review")

    def test_concurrent_report_and_review_retries_only_write_once(self):
        self.start_task("retry")
        self.act("note", "retry", "claude", 1, "--text", "Initial note.")
        self.act("begin", "retry", "codex", 1)

        def submit_report(text):
            return self.raw("report", "retry", "--agent", "codex", "--round", "1", "--text", text)

        def submit_review(text):
            return self.raw(
                "review", "retry", "--agent", "claude", "--round", "1", "--decision",
                "request-changes", "--text", text,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            reports = list(pool.map(submit_report, ("Report A", "Report B")))
            reviews = list(pool.map(submit_review, ("Feedback A", "Feedback B")))

        self.assertCountEqual([result.returncode for result in reports], [0, 1])
        self.assertCountEqual([result.returncode for result in reviews], [0, 1])
        saved_report = json.loads(next(result.stdout for result in reports if result.returncode == 0))
        saved_review = json.loads(next(result.stdout for result in reviews if result.returncode == 0))
        first, second = self.call("history", "retry")["rounds"]
        self.assertEqual(first["report"], saved_report["round"]["report"])
        self.assertEqual(first["feedback"], saved_review["round"]["note"])
        self.assertEqual(second["note"], first["feedback"])
        self.assertEqual(second["number"], 2)

    def test_checks_do_not_create_or_enable_tasks(self):
        self.call("status", "ordinary", error="database_missing")
        self.assertFalse(self.db.exists())
        self.start_task("enabled")
        self.call("status", "ordinary", error="task_not_enabled")
        self.act("begin", "ordinary", "codex", 1, "--bypass-supervision-note", error="task_not_enabled")
        self.call("status", "ordinary", error="task_not_enabled")


if __name__ == "__main__":
    unittest.main()
