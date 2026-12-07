"""SQLite task and round operations shared by the CLI and MCP server."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import os
import time


AGENTS = ("claude", "codex")


def authorize_run_write(db, task_id, agent, number, action, run_id):
    """Fence autonomous writes in the same transaction as the task mutation."""
    if not run_id and os.environ.get("INTERCOM_TASK_ID") == task_id:
        run_id = os.environ.get("INTERCOM_RUN_ID")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='autonomous_runs'").fetchone():
        if run_id:
            raise IntercomError("stale_run", "This autonomous run no longer exists.")
        return
    active = db.execute("SELECT id FROM autonomous_runs WHERE task_id=? "
                        "AND state IN ('configured','awaiting_join','running','stopping')", (task_id,)).fetchone()
    if not run_id:
        if active:
            raise IntercomError("run_context_required", "An autonomous run owns this task. Pass its exact run_id; refresh state before acting.")
        return
    run = db.execute("SELECT * FROM autonomous_runs WHERE task_id=? AND id=?", (task_id, run_id)).fetchone()
    if not run or run["state"] != "running" or run["stop_requested"] or not run["deadline"] or run["deadline"] <= time.time():
        raise IntercomError("stale_run", "This run is stopped, expired, or not attached. Do not submit a cached action.")
    dispatch = db.execute("SELECT state,started_at FROM autonomous_dispatches WHERE run_id=? AND round_number=? "
                          "AND action=? AND agent=?", (run_id, number, action, agent)).fetchone()
    if not dispatch or dispatch["state"] not in ("started", "delivered"):
        raise IntercomError("stale_dispatch", "This run has no active matching turn. Refresh run and task state before acting.")
    if time.time() >= dispatch["started_at"] + run["turn_timeout_seconds"]:
        raise IntercomError("stale_dispatch", "This agent turn has expired. Do not submit a cached action.")
SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        supervisor TEXT NOT NULL CHECK (supervisor IN ('claude', 'codex')),
        executor TEXT NOT NULL CHECK (executor IN ('claude', 'codex')),
        brief TEXT NOT NULL,
        created_at TEXT NOT NULL,
        CHECK (supervisor <> executor)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rounds (
        task_id TEXT NOT NULL REFERENCES tasks (id),
        number INTEGER NOT NULL CHECK (number > 0),
        note TEXT,
        noted_at TEXT,
        started_at TEXT,
        bypassed INTEGER NOT NULL DEFAULT 0 CHECK (bypassed IN (0, 1)),
        report TEXT,
        reported_at TEXT,
        feedback TEXT,
        reviewed_at TEXT,
        decision TEXT CHECK (decision IN ('approve', 'request-changes')),
        PRIMARY KEY (task_id, number)
    )
    """,
)


class IntercomError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def round_state(row):
    if row["decision"] == "approve":
        return "closed"
    if row["decision"] == "request-changes":
        return "changes_requested"
    if row["report"] is not None:
        return "awaiting_review"
    if row["started_at"] is not None:
        return "in_progress"
    if row["note"] is not None:
        return "ready"
    return "awaiting_note"


def round_view(row):
    view = dict(row)
    view["bypassed"] = bool(row["bypassed"])
    view["state"] = round_state(row)
    return view


def get_task(db, task_id):
    task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise IntercomError("task_not_enabled", f"Intercom task {task_id!r} has not been started.")
    return task


def current_round(db, task_id, expected_number=None):
    row = db.execute(
        "SELECT * FROM rounds WHERE task_id = ? ORDER BY number DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    if expected_number is not None and row["number"] != expected_number:
        raise IntercomError(
            "stale_round",
            f"Task {task_id!r} is on round {row['number']}. Received round {expected_number}.",
        )
    return row


def require_role(task, agent, role):
    if task[role] != agent:
        raise IntercomError("wrong_role", f"The assigned {role} is {task[role]}.")


def task_status(db, task_id):
    return {
        "task": dict(get_task(db, task_id)),
        "round": round_view(current_round(db, task_id)),
    }


def require_body(body):
    if not body.strip():
        raise IntercomError("empty_text", "Message text must contain a non-whitespace character.")


class IntercomStore:
    def __init__(self, db_path):
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self, *, write=False, create=False):
        try:
            db_path = self.db_path.expanduser().resolve()
            if not create and not db_path.is_file():
                raise IntercomError("database_missing", "No Intercom database exists at the supplied path.")
            mode = "rwc" if create else ("rw" if write else "ro")
            uri = f"{db_path.as_uri()}?mode={mode}"
            with closing(sqlite3.connect(uri, uri=True)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        except (OSError, sqlite3.Error) as exc:
            raise IntercomError("database_error", str(exc)) from exc

    def start(self, task_id, supervisor, executor, brief):
        if supervisor == executor:
            raise IntercomError("same_agent", "Assign one agent to supervise and the other to execute.")
        require_body(brief)
        with self._connect(write=True, create=True) as db:
            for statement in SCHEMA:
                db.execute(statement)
            if db.execute("SELECT 1 FROM tasks WHERE id = ?", (task_id,)).fetchone():
                raise IntercomError("task_exists", f"Task {task_id!r} already exists with fixed roles.")
            db.execute(
                "INSERT INTO tasks (id, supervisor, executor, brief, created_at) VALUES (?, ?, ?, ?, ?)",
                (task_id, supervisor, executor, brief, now()),
            )
            db.execute("INSERT INTO rounds (task_id, number) VALUES (?, 1)", (task_id,))
            return task_status(db, task_id)

    def status(self, task_id):
        with self._connect() as db:
            return task_status(db, task_id)

    def history(self, task_id):
        with self._connect() as db:
            task = get_task(db, task_id)
            rows = db.execute("SELECT * FROM rounds WHERE task_id = ? ORDER BY number", (task_id,))
            return {"task": dict(task), "rounds": [round_view(row) for row in rows]}

    def post_note(self, task_id, agent, number, note, *, run_id=None):
        require_body(note)
        with self._connect(write=True) as db:
            task = get_task(db, task_id)
            require_role(task, agent, "supervisor")
            authorize_run_write(db, task_id, agent, number, "note", run_id)
            row = current_round(db, task_id, number)
            state = round_state(row)
            if state != "awaiting_note":
                raise IntercomError("note_unavailable", f"Cannot post a note while the round is {state}.")
            db.execute(
                "UPDATE rounds SET note = ?, noted_at = ? WHERE task_id = ? AND number = ?",
                (note, now(), task_id, number),
            )
            return task_status(db, task_id)

    def begin(self, task_id, agent, number, bypass_supervision_note=False, *, run_id=None):
        with self._connect(write=True) as db:
            task = get_task(db, task_id)
            require_role(task, agent, "executor")
            authorize_run_write(db, task_id, agent, number, "execute", run_id)
            row = current_round(db, task_id, number)
            state = round_state(row)
            if state not in ("awaiting_note", "ready"):
                raise IntercomError("round_unavailable", f"Cannot begin a round while it is {state}.")
            bypassed = state == "awaiting_note"
            if bypassed and not bypass_supervision_note:
                raise IntercomError("missing_note", "No supervisor note for this round.")
            db.execute(
                "UPDATE rounds SET started_at = ?, bypassed = ? WHERE task_id = ? AND number = ?",
                (now(), bypassed, task_id, number),
            )
            return task_status(db, task_id)

    def post_report(self, task_id, agent, number, report, *, run_id=None):
        require_body(report)
        with self._connect(write=True) as db:
            task = get_task(db, task_id)
            require_role(task, agent, "executor")
            authorize_run_write(db, task_id, agent, number, "execute", run_id)
            row = current_round(db, task_id, number)
            state = round_state(row)
            if state != "in_progress":
                raise IntercomError("report_unavailable", f"Cannot submit a report while the round is {state}.")
            db.execute(
                "UPDATE rounds SET report = ?, reported_at = ? WHERE task_id = ? AND number = ?",
                (report, now(), task_id, number),
            )
            return task_status(db, task_id)

    def pending_report(self, task_id, agent):
        with self._connect() as db:
            task = get_task(db, task_id)
            require_role(task, agent, "supervisor")
            row = current_round(db, task_id)
            if round_state(row) != "awaiting_review":
                return {
                    "task": task_id,
                    "round": row["number"],
                    "code": "no_reportback",
                    "message": "No reportback to read.",
                }
            return task_status(db, task_id)

    def review(self, task_id, agent, number, decision, feedback, *, run_id=None):
        require_body(feedback)
        with self._connect(write=True) as db:
            task = get_task(db, task_id)
            require_role(task, agent, "supervisor")
            authorize_run_write(db, task_id, agent, number, "review", run_id)
            row = current_round(db, task_id, number)
            if round_state(row) != "awaiting_review":
                raise IntercomError("no_reportback", "No reportback to read.")
            reviewed_at = now()
            db.execute(
                """
                UPDATE rounds SET decision = ?, feedback = ?, reviewed_at = ?
                WHERE task_id = ? AND number = ?
                """,
                (decision, feedback, reviewed_at, task_id, number),
            )
            if decision == "request-changes":
                db.execute(
                    "INSERT INTO rounds (task_id, number, note, noted_at) VALUES (?, ?, ?, ?)",
                    (task_id, number + 1, feedback, reviewed_at),
                )
            result = task_status(db, task_id)
            result["reviewed_round"] = number
            return result
