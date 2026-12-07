"""Bounded autonomous supervisor/executor runs using the shared Intercom store."""

import json
import math
import os
from pathlib import Path
import shutil
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import uuid

from intercom_store import AGENTS, IntercomError, IntercomStore, current_round, get_task, round_state


TERMINAL = {"completed", "stopped", "limit_reached", "needs_attention"}
ACTIVE = ("configured", "awaiting_join", "running", "stopping")
DEFAULT_RUN_SECONDS = 3600
DEFAULT_TURN_SECONDS = 3600
DEFAULT_JOIN_SECONDS = 3600
DESKTOP_HOOK_SECONDS = 3660
SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS autonomous_runs (
        id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL REFERENCES tasks(id),
        project_path TEXT NOT NULL,
        milestone TEXT NOT NULL,
        max_seconds REAL NOT NULL,
        max_rounds INTEGER NOT NULL,
        stagnation_limit INTEGER NOT NULL,
        turn_timeout_seconds REAL NOT NULL,
        first_round INTEGER NOT NULL,
        claude_transport TEXT NOT NULL DEFAULT 'desktop',
        commands TEXT,
        state TEXT NOT NULL DEFAULT 'configured',
        reason TEXT,
        created_at REAL NOT NULL,
        started_at REAL,
        deadline REAL,
        finished_at REAL,
        stop_requested INTEGER NOT NULL DEFAULT 0,
        owner_pid INTEGER,
        owner_token TEXT,
        claude_session TEXT,
        codex_session TEXT,
        join_timeout_seconds REAL NOT NULL DEFAULT 3600,
        join_deadline REAL,
        attached_at REAL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS one_active_run_per_task
    ON autonomous_runs(task_id) WHERE state IN ('configured', 'awaiting_join', 'running', 'stopping')
    """,
    """
    CREATE TABLE IF NOT EXISTS autonomous_dispatches (
        id INTEGER PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES autonomous_runs(id),
        round_number INTEGER NOT NULL,
        action TEXT NOT NULL,
        agent TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'started',
        started_at REAL NOT NULL,
        finished_at REAL,
        exit_code INTEGER,
        detail TEXT,
        UNIQUE(run_id, round_number, action)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS intercom_events (
        id INTEGER PRIMARY KEY,
        task_id TEXT NOT NULL REFERENCES tasks(id),
        round_number INTEGER NOT NULL,
        kind TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS intercom_round_created AFTER INSERT ON rounds
    BEGIN
        INSERT INTO intercom_events(task_id,round_number,kind)
        VALUES(NEW.task_id,NEW.number,'round_created');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS intercom_round_updated AFTER UPDATE ON rounds
    BEGIN
        INSERT INTO intercom_events(task_id,round_number,kind)
        VALUES(NEW.task_id,NEW.number,
            CASE
                WHEN OLD.decision IS NULL AND NEW.decision IS NOT NULL THEN 'review_saved'
                WHEN OLD.report IS NULL AND NEW.report IS NOT NULL THEN 'report_saved'
                WHEN OLD.started_at IS NULL AND NEW.started_at IS NOT NULL THEN 'round_claimed'
                ELSE 'note_saved'
            END);
    END
    """,
)


def process_alive(pid):
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def positive(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise IntercomError("invalid_limit", f"{name} must be a positive finite number.")


def ensure_autonomy_schema(db):
    for statement in SCHEMA:
        db.execute(statement)
    columns = {item["name"] for item in db.execute("PRAGMA table_info(autonomous_runs)")}
    for name, definition in (("join_timeout_seconds", "REAL NOT NULL DEFAULT 3600"),
                             ("join_deadline", "REAL"), ("attached_at", "REAL")):
        if name not in columns:
            db.execute(f"ALTER TABLE autonomous_runs ADD COLUMN {name} {definition}")
    index = db.execute("SELECT sql FROM sqlite_master WHERE name='one_active_run_per_task'").fetchone()
    if "awaiting_join" not in index["sql"]:
        db.execute("DROP INDEX one_active_run_per_task")
        db.execute(SCHEMA[1])
    # Older, still-open MCP processes omit the new fields when inserting a run.
    # Preserve a legacy execution deadline when one already exists; never extend it.
    db.execute("UPDATE autonomous_runs SET join_deadline=COALESCE(deadline,created_at+join_timeout_seconds) "
               "WHERE claude_transport='desktop' AND claude_session IS NULL AND join_deadline IS NULL "
               "AND state IN ('configured','awaiting_join','running')")


class AutonomousStore:
    def __init__(self, db_path):
        self.store = IntercomStore(db_path)

    def configure(self, task_id, project_path, milestone, max_seconds=DEFAULT_RUN_SECONDS, max_rounds=5,
                  stagnation_limit=2, turn_timeout_seconds=DEFAULT_TURN_SECONDS, commands=None,
                  claude_transport="desktop", join_timeout_seconds=DEFAULT_JOIN_SECONDS):
        project = Path(project_path).expanduser().resolve()
        if not project.is_dir():
            raise IntercomError("invalid_project", "The project path must be an existing directory.")
        if not milestone.strip():
            raise IntercomError("empty_milestone", "Describe the acceptance checks for the supervisor.")
        for name, value in (
            ("max_seconds", max_seconds), ("max_rounds", max_rounds),
            ("stagnation_limit", stagnation_limit), ("turn_timeout_seconds", turn_timeout_seconds),
            ("join_timeout_seconds", join_timeout_seconds),
        ):
            positive(value, name)
        if not isinstance(max_rounds, int) or not isinstance(stagnation_limit, int):
            raise IntercomError("invalid_limit", "Round and stagnation limits must be integers.")
        if claude_transport not in ("desktop", "cli"):
            raise IntercomError("invalid_transport", "Claude transport must be desktop or cli.")
        if claude_transport == "desktop" and max_seconds > DEFAULT_RUN_SECONDS:
            raise IntercomError("hook_timeout", "Desktop runs must fit within the installed one-hour Stop hook timeout.")
        if commands is not None:
            if not isinstance(commands, dict) or set(commands) != set(AGENTS):
                raise IntercomError("invalid_commands", "Provide a command argument list for each agent.")
            for command in commands.values():
                if not isinstance(command, list) or not command or not all(
                    isinstance(item, str) and item and "\0" not in item for item in command
                ):
                    raise IntercomError("invalid_commands", "Agent commands must be nonempty argument lists.")
        run_id = str(uuid.uuid4())
        with self.store._connect(write=True) as db:
            get_task(db, task_id)
            row = current_round(db, task_id)
            if round_state(row) == "closed":
                raise IntercomError("task_closed", "This task has already been approved.")
            ensure_autonomy_schema(db)
            if db.execute(
                "SELECT 1 FROM autonomous_runs WHERE task_id=? AND state IN ('configured','awaiting_join','running','stopping')",
                (task_id,),
            ).fetchone():
                raise IntercomError("run_exists", "This task already has an active autonomous run.")
            if any(process_alive(item["owner_pid"]) for item in db.execute(
                "SELECT owner_pid FROM autonomous_runs WHERE task_id=?", (task_id,),
            )):
                raise IntercomError("runner_active", "The previous coordinator is still finishing this task.")
            db.execute(
                """
                INSERT INTO autonomous_runs(
                    id,task_id,project_path,milestone,max_seconds,max_rounds,stagnation_limit,
                    turn_timeout_seconds,first_round,commands,created_at,claude_transport,
                    join_timeout_seconds,join_deadline
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (run_id, task_id, str(project), milestone, max_seconds, max_rounds, stagnation_limit,
                 turn_timeout_seconds, row["number"], json.dumps(commands) if commands else None, time.time(),
                 claude_transport, join_timeout_seconds,
                 time.time() + join_timeout_seconds if claude_transport == "desktop" else None),
            )
        return self.status(task_id)

    def _row(self, db, task_id, run_id=None):
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='autonomous_runs'"
        ).fetchone()
        if not exists:
            raise IntercomError("autonomy_not_configured", "This task has no autonomous run.")
        if run_id:
            row = db.execute("SELECT * FROM autonomous_runs WHERE task_id=? AND id=?", (task_id, run_id)).fetchone()
        else:
            row = db.execute(
                "SELECT * FROM autonomous_runs WHERE task_id=? ORDER BY created_at DESC LIMIT 1", (task_id,),
            ).fetchone()
        if row is None:
            raise IntercomError("autonomy_not_configured", "This task has no matching autonomous run.")
        return row

    def status(self, task_id, run_id=None):
        with self.store._connect() as db:
            row = self._row(db, task_id, run_id)
            result = dict(row)
            result["stop_requested"] = bool(row["stop_requested"])
            result.pop("commands")
            result.pop("owner_token")
            result["dispatches"] = [dict(item) for item in db.execute(
                "SELECT * FROM autonomous_dispatches WHERE run_id=? ORDER BY id", (row["id"],),
            )]
            result["attachment_required"] = row["claude_transport"] == "desktop" and not row["claude_session"]
            result["join_instruction"] = (
                f"Join task {task_id!r} using join_autonomous_run(task_id={task_id!r}, run_id={row['id']!r}). "
                "Do not reuse a join request for another run. Wait for the hook-delivered action."
                if result["attachment_required"] and row["state"] not in TERMINAL else None
            )
            return result

    def stop(self, task_id, run_id=None):
        with self.store._connect(write=True) as db:
            row = self._row(db, task_id, run_id)
            if row["state"] not in TERMINAL:
                configured = row["state"] in ("configured", "awaiting_join")
                db.execute(
                    "UPDATE autonomous_runs SET stop_requested=1,state=?,reason=?,finished_at=? WHERE id=?",
                    ("stopped" if configured else "stopping", "operator_stop",
                     time.time() if configured else None, row["id"]),
                )
        return self.status(task_id, run_id)

    def signal(self, task_id, run_id, event_name):
        with self.store._connect(write=True) as db:
            row = self._row(db, task_id, run_id)
            if row["state"] in TERMINAL:
                return {"ignored": True, "reason": "run_finished"}
            current = current_round(db, task_id)
            db.execute(
                "INSERT INTO intercom_events(task_id,round_number,kind) VALUES(?,?,?)",
                (task_id, current["number"], f"hook:{event_name}"),
            )
        return {"recorded": True, "run_id": run_id}

    def claim(self, task_id, run_id=None):
        with self.store._connect(write=True) as db:
            ensure_autonomy_schema(db)
            row = self._row(db, task_id, run_id)
            if row["state"] in TERMINAL:
                return None
            if process_alive(row["owner_pid"]):
                raise IntercomError("runner_active", "Another coordinator already owns this run.")
            waiting = row["claude_transport"] == "desktop" and not row["claude_session"]
            started_at = row["started_at"] if waiting else (row["started_at"] or time.time())
            token = str(uuid.uuid4())
            db.execute(
                """
                UPDATE autonomous_runs SET state=?,owner_pid=?,owner_token=?,
                started_at=?,deadline=? WHERE id=?
                """,
                ("awaiting_join" if waiting else "running", os.getpid(), token, started_at,
                 started_at + row["max_seconds"] if started_at else None, row["id"]),
            )
            result = dict(self._row(db, task_id, row["id"]))
            result["commands"] = json.loads(row["commands"]) if row["commands"] else None
            return result

    def validate_join(self, task_id, run_id):
        if not run_id:
            raise IntercomError("run_id_required", "Join the exact operator-selected run ID, not the latest task run.")
        status = self.status(task_id, run_id)
        if status["state"] not in ("configured", "awaiting_join", "running") or status["stop_requested"]:
            raise IntercomError("run_finished", "This run has stopped. Do not execute its old join request or join a replacement automatically.")
        if status["claude_transport"] != "desktop":
            raise IntercomError("desktop_unavailable", "This run does not use Claude Desktop.")
        expiry = status.get("deadline") or status.get("join_deadline") or status["created_at"] + DEFAULT_JOIN_SECONDS
        if expiry and expiry <= time.time():
            raise IntercomError("run_expired", "This join request has expired. Inspect current state before asking for a new run.")
        return status

    def bind_desktop(self, task_id, session_id, run_id=None):
        if not session_id:
            raise IntercomError("session_missing", "The Claude hook did not include a session ID.")
        with self.store._connect(write=True) as db:
            ensure_autonomy_schema(db)
            if not run_id:
                raise IntercomError("run_id_required", "The attachment must identify an exact run ID.")
            row = self._row(db, task_id, run_id)
            if row["claude_transport"] != "desktop" or row["state"] not in ("configured", "awaiting_join", "running") or row["stop_requested"]:
                raise IntercomError("desktop_unavailable", "This run is not awaiting a Desktop session.")
            expiry = row["deadline"] or row["join_deadline"] or row["created_at"] + DEFAULT_JOIN_SECONDS
            if expiry and expiry <= time.time():
                raise IntercomError("run_expired", "The exact run's attachment or execution deadline has expired.")
            if row["claude_session"] and row["claude_session"] != session_id:
                raise IntercomError("session_bound", "Another Claude Desktop session is attached to this run.")
            busy = db.execute(
                "SELECT 1 FROM autonomous_runs WHERE claude_session=? AND id<>? "
                "AND state IN ('configured','awaiting_join','running','stopping')",
                (session_id, row["id"]),
            ).fetchone()
            if busy:
                raise IntercomError("session_busy", "This Claude Desktop session already has an active run.")
            started = row["started_at"] or time.time()
            db.execute("UPDATE autonomous_runs SET claude_session=?,attached_at=COALESCE(attached_at,?), "
                       "started_at=?,deadline=?,state='running' WHERE id=?",
                       (session_id, time.time(), started, started + row["max_seconds"], row["id"]))
        return self.status(task_id, run_id)

    def fail(self, run_id, reason):
        with self.store._connect(write=True) as db:
            db.execute(
                "UPDATE autonomous_runs SET state='needs_attention',reason=?,finished_at=?,stop_requested=1 "
                "WHERE id=? AND state IN ('configured','awaiting_join','running','stopping')",
                (reason, time.time(), run_id),
            )

    def finish(self, run, state, reason):
        with self.store._connect(write=True) as db:
            db.execute(
                """
                UPDATE autonomous_runs SET state=?,reason=?,finished_at=?,owner_pid=NULL,owner_token=NULL
                WHERE id=? AND owner_token=?
                """,
                (state, reason, time.time(), run["id"], run["owner_token"]),
            )

    def dispatch(self, run, number, action, agent):
        with self.store._connect(write=True) as db:
            row = self._row(db, run["task_id"], run["id"])
            if (row["owner_token"] != run["owner_token"] or row["state"] != "running"
                    or row["stop_requested"] or not row["deadline"] or row["deadline"] <= time.time()):
                return False
            duplicate = db.execute(
                "SELECT 1 FROM autonomous_dispatches WHERE run_id=? AND round_number=? AND action=?",
                (run["id"], number, action),
            ).fetchone()
            if duplicate:
                raise IntercomError(
                    "ambiguous_dispatch",
                    "This action was already dispatched. Inspect the saved task and agent session before retrying.",
                )
            db.execute(
                "INSERT INTO autonomous_dispatches(run_id,round_number,action,agent,started_at) VALUES(?,?,?,?,?)",
                (run["id"], number, action, agent, time.time()),
            )
            return True

    def record_result(self, run, number, action, result):
        with self.store._connect(write=True) as db:
            db.execute(
                """
                UPDATE autonomous_dispatches SET state=?,finished_at=?,exit_code=?,detail=?
                WHERE run_id=? AND round_number=? AND action=?
                """,
                (result["state"], time.time(), result.get("exit_code"), result.get("detail", "")[:4000],
                 run["id"], number, action),
            )
            if result.get("session_id"):
                agent_column = "claude_session" if result["agent"] == "claude" else "codex_session"
                db.execute(
                    f"UPDATE autonomous_runs SET {agent_column}=? WHERE id=?",
                    (result["session_id"], run["id"]),
                )
                run[agent_column] = result["session_id"]


def claude_binary():
    binary = shutil.which("claude")
    if binary:
        return binary
    candidates = list((Path.home() / "Library/Application Support/Claude/claude-code").glob(
        "*/*/claude.app/Contents/MacOS/claude",
    ))
    candidates.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return str(candidates[0]) if candidates else None


def codex_binary(*, applications=None, home=None):
    binary = shutil.which("codex")
    if binary:
        return binary
    applications = Path(applications) if applications is not None else Path("/Applications")
    home = Path(home) if home is not None else Path.home()
    for candidate in (
        applications / "ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
        applications / "Codex.app/Contents/Resources/codex",
        home / ".codex/bin/codex",
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def preflight(agents=AGENTS, deadline=None):
    for agent, command in (
        ("codex", [codex_binary(), "login", "status"]),
        ("claude", [claude_binary(), "auth", "status", "--json"]),
    ):
        if agent not in agents:
            continue
        if not command[0]:
            raise IntercomError("agent_unavailable", f"The {agent} CLI is unavailable.")
        try:
            remaining = max(0.01, deadline - time.time()) if deadline else 15
            result = subprocess.run(command, capture_output=True, text=True, timeout=min(15, remaining))
        except subprocess.TimeoutExpired as exc:
            raise IntercomError("authentication_check_timeout", f"The {agent} authentication check timed out.") from exc
        if agent == "claude":
            try:
                authenticated = json.loads(result.stdout).get("loggedIn") is True
            except ValueError:
                authenticated = False
        else:
            authenticated = result.returncode == 0
        if not authenticated:
            raise IntercomError("authentication_required", f"Sign in to the standalone {agent} CLI before starting the run.")


def command_for(run, agent, db_path):
    if run["commands"]:
        return run["commands"][agent]
    script = Path(__file__).with_name("intercom_mcp.py")
    interpreter = Path(__file__).parent / ".venv-mcp/bin/python"
    if not interpreter.exists():
        interpreter = Path(sys.executable)
    mcp_args = ["-B", str(script), "--db", str(db_path), "--agent", agent]
    session = run.get(f"{agent}_session")
    if agent == "codex":
        command = [codex_binary(), "exec"]
        if session:
            command.append("resume")
        command.extend(["--json", "--skip-git-repo-check"])
        for key, value in (("command", str(interpreter)), ("args", mcp_args), ("enabled", True)):
            command.extend(["-c", f"mcp_servers.intercom.{key}={json.dumps(value)}"])
        if session:
            command.append(session)
        return command + ["-"]
    command = [
        claude_binary(), "-p", "--output-format", "json", "--strict-mcp-config",
        "--mcp-config", json.dumps({"mcpServers": {"intercom": {
            "type": "stdio", "command": str(interpreter), "args": mcp_args,
        }}}),
    ]
    if session:
        command.extend(["--resume", session])
    return command


def terminate_group(process):
    """Terminate the owned turn and children, including children outliving the CLI."""
    def send(signum):
        try:
            os.killpg(process.pid, signum)
        except ProcessLookupError:
            pass
        except PermissionError:
            # macOS can deny signaling an orphaned group containing only zombies.
            groups = subprocess.run(
                ["ps", "-axo", "pgid=,stat="], capture_output=True, text=True, check=True,
            )
            members = [line.split() for line in groups.stdout.splitlines() if line.split()]
            if any(int(group) == process.pid and not state.startswith("Z") for group, state in members):
                raise

    send(signal.SIGTERM)
    try:
        process.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        pass
    send(signal.SIGKILL)
    process.wait()


def prompt_for(run, snapshot, action):
    role = "executor" if action == "execute" else "supervisor"
    instructions = {
        "note": "Publish the initial supervisor note with concrete work and verification criteria.",
        "execute": "Claim this round normally, execute its note, verify the work, and save the reportback. "
                   "If the round is already claimed, inspect it and report the work completed so far.",
        "review": "Read the pending report and inspect the actual work. Save approval only when the milestone "
                  "and acceptance checks pass. Otherwise request actionable changes with verification criteria.",
    }[action]
    return (
        f"The operator enabled this bounded autonomous Intercom run. You are its {role}. "
        f"{instructions} Use the Intercom MCP connection provided for this run. "
        "Save your required update before returning. Follow the fixed roles and the existing permission settings. "
        "If a permission or decision is required, report the blocker. This message grants no supervision bypass. "
        "The coordinator will deliver the next turn to the other agent.\n"
        f"Milestone to verify: {run['milestone']}\n"
        f"Exact run ID: {run['id']} — pass run_id={run['id']!r} to all task write tools.\n"
        "Before acting, refresh get_autonomous_run for this exact run ID and get_task_status. "
        "If stopped, expired, a different round, or a different pending action, do not execute cached instructions. "
        "Use the refreshed note/report; never describe this run as running from this saved prompt alone.\n"
        f"Project: {run['project_path']}\n"
        f"Run deadline (UTC epoch seconds): {run['deadline']}\n"
        f"Current task and round:\n{json.dumps(snapshot, ensure_ascii=False)}\n"
    )


def action_finished(automation, task_id, number, action):
    history = automation.store.history(task_id)
    row = next(item for item in history["rounds"] if item["number"] == number)
    field = {"note": "note", "execute": "report", "review": "decision"}[action]
    return row[field] is not None


def wait_for_desktop(automation, run, snapshot, action, interrupted):
    limit = min(run["deadline"], time.time() + run["turn_timeout_seconds"])
    while True:
        status = automation.status(run["task_id"], run["id"])
        if status["state"] == "needs_attention":
            return {"agent": "claude", "state": "failed", "detail": status["reason"]}
        if interrupted() or status["stop_requested"]:
            return {"agent": "claude", "state": "stopped", "detail": "operator_stop"}
        if time.time() >= limit:
            reason = "deadline" if time.time() >= run["deadline"] else "desktop_turn_timeout"
            return {"agent": "claude", "state": "limit_reached", "detail": reason}
        if action_finished(automation, run["task_id"], snapshot["round"]["number"], action):
            return {"agent": "claude", "state": "completed", "detail": "desktop_update_verified"}
        time.sleep(0.1)


def desktop_hook(db_path, payload):
    """Bind explicit join/start calls and continue only the bound Desktop session."""
    automation = AutonomousStore(db_path)
    if not Path(db_path).expanduser().is_file():
        return {}
    session_id = payload.get("session_id")
    if not session_id:
        return {}
    if payload.get("hook_event_name") == "PostToolUse":
        name = payload.get("tool_name", "")
        if name not in ("mcp__intercom__start_autonomous_run", "mcp__intercom__join_autonomous_run"):
            return {}
        task_id = payload.get("tool_input", {}).get("task_id")
        response = payload.get("tool_response", {})
        if isinstance(response, dict) and response.get("isError"):
            return {}
        if not task_id:
            return {}
        # Pin the hook to the tool's actual response. Never resolve a task to its latest run here.
        run_id = payload.get("tool_input", {}).get("run_id")
        if name == "mcp__intercom__join_autonomous_run" and not run_id:
            return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
                    "Attachment rejected: run_id_required. Reload MCP and join the exact operator-selected run ID; "
                    "do not use a task-only cached join request or execute its instructions."}}
        def result_id(value):
            if isinstance(value, str):
                try:
                    return result_id(json.loads(value))
                except ValueError:
                    return None
            if isinstance(value, list):
                return next((found for item in value if (found := result_id(item))), None)
            if not isinstance(value, dict):
                return None
            if value.get("id"):
                return value["id"]
            for key in ("structuredContent", "structured_content", "result"):
                found_id = result_id(value.get(key))
                if found_id:
                    return found_id
            if isinstance(value.get("text"), str):
                return result_id(value["text"])
            for content in value.get("content", []):
                try:
                    found_id = result_id(json.loads(content.get("text", "")))
                except (ValueError, AttributeError):
                    continue
                if found_id:
                    return found_id
            return None
        returned_id = result_id(response)
        if run_id and returned_id and run_id != returned_id:
            return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
                    "Attachment rejected: stale_run. Requested and returned run IDs differ. Do not execute cached instructions."}}
        run_id = run_id or returned_id
        try:
            if name == "mcp__intercom__start_autonomous_run" and run_id:
                if automation.status(task_id, run_id)["claude_transport"] == "cli":
                    return {}
            automation.bind_desktop(task_id, session_id, run_id)
        except IntercomError as exc:
            return {"hookSpecificOutput": {
                "hookEventName": "PostToolUse", "additionalContext": f"Intercom attachment failed. {exc.code}: {exc}",
            }}
        return {"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": "This Claude Desktop session is attached to the bounded Intercom run. "
                                 f"Exact run ID: {run_id}. Discard cached task/round assumptions. "
                                 "Attachment is not an execution instruction. Finish the current response; "
                                 "the Stop hook will deliver a freshly validated action and task snapshot.",
        }}
    if payload.get("hook_event_name") not in ("Stop", "StopFailure", "SessionEnd"):
        return {}
    with automation.store._connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='autonomous_runs'").fetchone():
            return {}
        found = db.execute(
            "SELECT task_id,id FROM autonomous_runs WHERE claude_session=? AND claude_transport='desktop' "
            "AND state IN ('configured','awaiting_join','running','stopping')", (session_id,),
        ).fetchone()
    if found is None:
        return {}
    if payload["hook_event_name"] != "Stop":
        automation.fail(found["id"], "desktop_api_error" if payload["hook_event_name"] == "StopFailure"
                        else "desktop_session_ended")
        return {}
    while True:
        status = automation.status(found["task_id"], found["id"])
        if status["state"] in TERMINAL or status["stop_requested"]:
            return {}
        if status["deadline"] and time.time() >= status["deadline"]:
            return {}
        if status["owner_pid"] and not process_alive(status["owner_pid"]):
            automation.fail(status["id"], "coordinator_disconnected")
            return {}
        if not status["owner_pid"] and time.time() - (status.get("attached_at") or status["created_at"]) > 15:
            automation.fail(status["id"], "coordinator_not_started")
            return {}
        pending = [row for row in status["dispatches"] if row["agent"] == "claude"
                   and row["state"] in ("started", "delivered")]
        if pending:
            dispatch = pending[-1]
            if action_finished(automation, found["task_id"], dispatch["round_number"], dispatch["action"]):
                time.sleep(0.1)
                continue
            if dispatch["state"] == "delivered":
                automation.fail(status["id"], "agent_returned_without_required_update")
                return {}
            with automation.store._connect(write=True) as db:
                live = automation._row(db, found["task_id"], found["id"])
                if live["state"] != "running" or live["stop_requested"] or not live["deadline"] or live["deadline"] <= time.time():
                    return {}
                changed = db.execute(
                    "UPDATE autonomous_dispatches SET state='delivered' WHERE id=? AND state='started'",
                    (dispatch["id"],),
                ).rowcount
                run = dict(automation._row(db, found["task_id"], found["id"]))
            if changed:
                snapshot = automation.store.status(found["task_id"])
                return {"decision": "block", "reason": prompt_for(run, snapshot, dispatch["action"])}
        time.sleep(0.1)


def parse_result(output, agent):
    session_id = None
    complete = False
    error = None
    output.seek(0)
    for line in output:
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(event, dict):
            continue
        session_id = event.get("session_id") or event.get("thread_id") or session_id
        if agent == "claude" and event.get("type") == "result":
            complete = True
            if event.get("is_error") or event.get("subtype") != "success":
                error = str(event.get("result") or event.get("subtype"))
            if event.get("permission_denials"):
                error = "Claude reported permission denials."
        if event.get("type") == "turn.completed":
            complete = True
        if event.get("type") in ("error", "turn.failed"):
            error = str(event.get("message") or event.get("error"))
    return session_id, error or (None if complete else "The agent did not confirm a completed turn.")


def run_turn(automation, run, snapshot, action, agent, interrupted):
    if agent == "claude" and run["claude_transport"] == "desktop":
        return wait_for_desktop(automation, run, snapshot, action, interrupted)
    number = snapshot["round"]["number"]
    prompt = prompt_for(run, snapshot, action)
    env = {
        **os.environ,
        "INTERCOM_RUN_ID": run["id"], "INTERCOM_TASK_ID": run["task_id"],
        "INTERCOM_AGENT": agent, "INTERCOM_ACTION": action, "INTERCOM_ROUND": str(number),
        "INTERCOM_DB": str(automation.store.db_path.resolve()),
    }
    limit = min(run["deadline"], time.time() + run["turn_timeout_seconds"])
    result = {"agent": agent, "state": "completed", "detail": ""}
    with tempfile.TemporaryFile() as input_file, tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        input_file.write(prompt.encode("utf-8"))
        input_file.seek(0)
        process = subprocess.Popen(
            command_for(run, agent, automation.store.db_path.resolve()), cwd=run["project_path"], env=env,
            stdin=input_file, stdout=output, stderr=errors, start_new_session=True,
        )
        try:
            while process.poll() is None:
                state = automation.status(run["task_id"], run["id"])
                if interrupted() or state["stop_requested"]:
                    result.update(state="stopped", detail="operator_stop")
                    break
                if time.time() >= limit:
                    reason = "deadline" if time.time() >= run["deadline"] else "turn_timeout"
                    result.update(state="limit_reached", detail=reason)
                    break
                time.sleep(0.1)
            result["exit_code"] = process.poll()
            status = automation.status(run["task_id"], run["id"])
            if status["state"] == "needs_attention":
                result.update(state="failed", detail=status["reason"])
            elif status["stop_requested"] or interrupted():
                result.update(state="stopped", detail="operator_stop")
            if result["state"] == "completed":
                if result["exit_code"] != 0:
                    result.update(state="failed", detail=f"{agent} exited with code {result['exit_code']}.")
                if not run["commands"]:
                    result["session_id"], failure = parse_result(output, agent)
                    if failure:
                        result.update(state="failed", detail=failure)
                if result["state"] == "failed":
                    errors.seek(0, os.SEEK_END)
                    errors.seek(max(0, errors.tell() - 3000))
                    result["detail"] += "\n" + errors.read().decode("utf-8", errors="replace")
        finally:
            terminate_group(process)
    return result


def repeated_feedback(automation, run):
    rounds = automation.store.history(run["task_id"])["rounds"]
    feedback = [
        " ".join(row["feedback"].casefold().split())
        for row in rounds if row["number"] >= run["first_round"] and row["decision"] == "request-changes"
    ]
    recent = feedback[-run["stagnation_limit"]:]
    return len(recent) == run["stagnation_limit"] and len(set(recent)) == 1


def run_coordinator(db_path, task_id, run_id=None):
    if os.name != "posix":
        raise IntercomError("unsupported_platform", "The autonomous process supervisor currently requires macOS or Linux.")
    automation = AutonomousStore(db_path)
    run = automation.claim(task_id, run_id)
    if run is None:
        return automation.status(task_id, run_id)
    requested_stop = False

    def on_signal(signum, frame):
        nonlocal requested_stop
        requested_stop = True

    previous_handlers = {sig: signal.signal(sig, on_signal) for sig in (signal.SIGINT, signal.SIGTERM)}
    outcome, reason = "needs_attention", "interrupted_coordinator"
    try:
        # A human may open a join prompt much later. No agent work or execution timer starts
        # until the exact Desktop session has actually attached.
        if run["claude_transport"] == "desktop":
            while not run["claude_session"]:
                current = automation.status(task_id, run["id"])
                if current["state"] in TERMINAL:
                    outcome, reason = current["state"], current["reason"]
                    break
                if requested_stop or current["stop_requested"]:
                    outcome, reason = "stopped", "operator_stop"
                    break
                if time.time() >= current["join_deadline"]:
                    outcome, reason = "limit_reached", "attachment_timeout"
                    break
                if current["claude_session"]:
                    run.update({key: current[key] for key in ("claude_session", "started_at", "deadline", "state")})
                    break
                time.sleep(0.1)
            if not run["claude_session"]:
                automation.finish(run, outcome, reason)
                return automation.status(task_id, run["id"])
        if not run["commands"]:
            agents = ("codex",) if run["claude_transport"] == "desktop" else AGENTS
            preflight(agents, run["deadline"])
        while True:
            current = automation.status(task_id, run["id"])
            snapshot = automation.store.status(task_id)
            row = snapshot["round"]
            if requested_stop or current["stop_requested"]:
                outcome, reason = "stopped", "operator_stop"
                break
            if time.time() >= run["deadline"]:
                outcome, reason = "limit_reached", "deadline"
                break
            if row["state"] == "closed":
                outcome, reason = "completed", "milestone_approved"
                break
            if row["number"] >= run["first_round"] + run["max_rounds"]:
                outcome, reason = "limit_reached", "round_limit"
                break
            if repeated_feedback(automation, run):
                reason = "repeated_feedback"
                break
            action = {
                "awaiting_note": "note", "ready": "execute",
                "in_progress": "execute", "awaiting_review": "review",
            }[row["state"]]
            agent = snapshot["task"]["executor" if action == "execute" else "supervisor"]
            if not automation.dispatch(run, row["number"], action, agent):
                continue
            result = run_turn(automation, run, snapshot, action, agent, lambda: requested_stop)
            automation.record_result(run, row["number"], action, result)
            if result["state"] != "completed":
                outcome = "needs_attention" if result["state"] == "failed" else result["state"]
                reason = result["detail"]
                break
            if not action_finished(automation, task_id, row["number"], action):
                reason = "agent_returned_without_required_update"
                break
    except (IntercomError, OSError) as exc:
        reason = f"{getattr(exc, 'code', 'runner_error')}: {exc}"
    finally:
        automation.finish(run, outcome, reason)
        for sig, handler in previous_handlers.items():
            signal.signal(sig, handler)
    return automation.status(task_id, run["id"])


def launch_coordinator(db_path, task_id, run_id):
    command = [
        sys.executable, "-B", str(Path(__file__).with_name("intercom.py")), "--db", str(Path(db_path).resolve()),
        "auto-run", task_id, "--run-id", run_id,
    ]
    process = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    # Reap the short-lived child after it finishes without keeping the MCP process alive.
    import threading
    threading.Thread(target=process.wait, daemon=True).start()
    return process.pid


def install_desktop_hooks(db_path, settings_path):
    """Install only the task-gated Intercom bridge handlers."""
    settings_path = Path(settings_path).expanduser()
    before = settings_path.read_bytes() if settings_path.exists() else None
    settings = json.loads(before) if before else {}
    if settings.get("disableAllHooks"):
        raise IntercomError("hooks_disabled", "Claude's disableAllHooks setting prevents this bridge.")
    command = shlex.join([
        sys.executable, "-B", str(Path(__file__).with_name("intercom.py")), "--db",
        str(Path(db_path).expanduser().resolve()), "desktop-hook",
    ])
    hooks = settings.setdefault("hooks", {})
    for event in ("PostToolUse", "Stop", "StopFailure", "SessionEnd"):
        entries = hooks.setdefault(event, [])
        matching = [handler for entry in entries for handler in entry.get("hooks", [])
                    if handler.get("command") == command]
        if matching:
            for handler in matching:
                handler["timeout"] = DESKTOP_HOOK_SECONDS if event == "Stop" else 10
            continue
        entry = {"hooks": [{"type": "command", "command": command, "timeout": DESKTOP_HOOK_SECONDS if event == "Stop" else 10}]}
        if event == "PostToolUse":
            entry["matcher"] = "^mcp__intercom__(start_autonomous_run|join_autonomous_run)$"
        entries.append(entry)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=settings_path.parent, delete=False) as handle:
        pending = Path(handle.name)
        json.dump(settings, handle, indent=2)
        handle.write("\n")
    try:
        pending.chmod(settings_path.stat().st_mode & 0o777 if before else 0o600)
        if (settings_path.read_bytes() if settings_path.exists() else None) != before:
            raise IntercomError("settings_changed", "Claude settings changed during hook installation. Retry the install.")
        pending.replace(settings_path)
    finally:
        pending.unlink(missing_ok=True)
    return {"installed": True, "settings": str(settings_path), "events": list(hooks)}
