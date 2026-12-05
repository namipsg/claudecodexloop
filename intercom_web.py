"""Local, read-only browser for Intercom threads and autonomous runs."""

from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys
from urllib.parse import unquote, urlsplit
import webbrowser

from intercom_store import IntercomError, get_task, round_state, round_view


WEB = Path(__file__).with_name("web")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/logos/claude.svg": ("logos/claude.svg", "image/svg+xml"),
    "/logos/codex.png": ("logos/codex.png", "image/png"),
    **{f"/fonts/fira-sans-{weight}.woff2": (f"fonts/fira-sans-{weight}.woff2", "font/woff2")
       for weight in (400, 500, 600, 700)},
}
RUN_FIELDS = (
    "id", "task_id", "project_path", "milestone", "max_seconds", "max_rounds", "stagnation_limit",
    "turn_timeout_seconds", "first_round", "claude_transport", "state", "reason",
    "created_at", "started_at", "deadline", "finished_at", "stop_requested",
    "claude_session", "codex_session",
)


def has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def run_view(row):
    return {key: row[key] for key in RUN_FIELDS if key in row.keys()}


def timestamp(value):
    if isinstance(value, (int, float)):
        return value
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0


class ThreadBrowser:
    def __init__(self, db_path):
        self.db_path = Path(db_path).expanduser().resolve()

    def _connect(self):
        db = sqlite3.connect(f"{self.db_path.as_uri()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        return db

    def threads(self):
        if not self.db_path.is_file():
            return {"threads": [], "database": self.db_path.name, "database_exists": False}
        with closing(self._connect()) as db:
            if not has_table(db, "tasks") or not has_table(db, "rounds"):
                return {"threads": [], "database": self.db_path.name, "database_exists": True}
            runs = {}
            if has_table(db, "autonomous_runs"):
                for row in db.execute("SELECT * FROM autonomous_runs ORDER BY created_at,id"):
                    runs[row["task_id"]] = run_view(row)
            rows = db.execute(
                """
                SELECT t.*, r.number, r.note, r.noted_at, r.started_at, r.report,
                       r.reported_at, r.feedback, r.reviewed_at, r.decision, r.bypassed
                FROM tasks t JOIN rounds r ON r.task_id=t.id
                WHERE r.number=(SELECT MAX(number) FROM rounds WHERE task_id=t.id)
                """,
            )
            result = []
            for row in rows:
                run = runs.get(row["id"])
                latest = max(timestamp(row[key]) for key in (
                    "created_at", "noted_at", "started_at", "reported_at", "reviewed_at",
                ))
                if run:
                    latest = max(latest, *(timestamp(run.get(key)) for key in (
                        "created_at", "started_at", "finished_at",
                    )))
                result.append({
                    "id": row["id"], "supervisor": row["supervisor"], "executor": row["executor"],
                    "brief": row["brief"], "created_at": row["created_at"],
                    "updated_at": datetime.fromtimestamp(latest, timezone.utc).isoformat(),
                    "round_number": row["number"], "state": round_state(row),
                    "bypassed": bool(row["bypassed"]), "run": run,
                    "project_path": run.get("project_path") if run else None,
                })
            result.sort(key=lambda item: (item["updated_at"], item["id"]), reverse=True)
            return {"threads": result, "database": self.db_path.name, "database_exists": True}

    def detail(self, task_id):
        if not self.db_path.is_file():
            raise IntercomError("task_not_enabled", "This thread has not been recorded in Intercom.")
        with closing(self._connect()) as db:
            if not has_table(db, "tasks"):
                raise IntercomError("task_not_enabled", "This thread has not been recorded in Intercom.")
            task = dict(get_task(db, task_id))
            rounds = [round_view(row) for row in db.execute(
                "SELECT * FROM rounds WHERE task_id=? ORDER BY number", (task_id,),
            )]
            runs = []
            if has_table(db, "autonomous_runs"):
                for row in db.execute(
                    "SELECT * FROM autonomous_runs WHERE task_id=? ORDER BY created_at DESC,id", (task_id,),
                ):
                    run = run_view(row)
                    run["dispatches"] = []
                    if has_table(db, "autonomous_dispatches"):
                        run["dispatches"] = [dict(item) for item in db.execute(
                            "SELECT * FROM autonomous_dispatches WHERE run_id=? ORDER BY id", (row["id"],),
                        )]
                    runs.append(run)
            events = []
            if has_table(db, "intercom_events"):
                events = [dict(row) for row in db.execute(
                    "SELECT * FROM intercom_events WHERE task_id=? ORDER BY id DESC LIMIT 200", (task_id,),
                )]
            return {"task": task, "rounds": rounds, "runs": runs, "events": events}


def create_web_server(db_path, port=8765):
    browser = ThreadBrowser(db_path)

    class Handler(BaseHTTPRequestHandler):
        def send_payload(self, status, content, mime, cache_control="no-store"):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", cache_control)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self'; script-src 'self'; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            try:
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def send_json(self, status, value):
            self.send_payload(status, json.dumps(value, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")

        def do_GET(self):
            hostname = self.headers.get("Host", "").split(":")[0]
            if hostname not in ("127.0.0.1", "localhost"):
                self.send_json(403, {"message": "Open the visualizer through localhost."})
                return
            path = urlsplit(self.path).path
            try:
                if path in ASSETS:
                    filename, mime = ASSETS[path]
                    cache = "private, max-age=3600" if path.startswith(("/logos/", "/fonts/")) else "no-store"
                    self.send_payload(200, (WEB / filename).read_bytes(), mime, cache)
                elif path == "/api/threads":
                    self.send_json(200, browser.threads())
                elif path.startswith("/api/threads/"):
                    self.send_json(200, browser.detail(unquote(path[len("/api/threads/"):])))
                else:
                    self.send_json(404, {"message": "This page could not be found."})
            except IntercomError as exc:
                self.send_json(404, {"code": exc.code, "message": str(exc)})
            except (OSError, sqlite3.Error):
                self.send_json(503, {"message": "Intercom could not read the database. Check the server terminal and retry."})

        def log_message(self, format, *args):
            if str(args[1]) not in ("200", "304"):
                super().log_message(format, *args)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(db_path, port=8765, open_browser=False):
    with create_web_server(db_path, port) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Intercom visualizer is available at {url}", file=sys.stderr, flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
    return {"stopped": True}
