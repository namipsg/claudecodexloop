from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intercom_autonomy import AutonomousStore
from intercom_store import IntercomStore
from intercom_web import ThreadBrowser, create_web_server


class VisualizerTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="intercom-web-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.db = self.root / "shared state.sqlite3"
        self.store = IntercomStore(self.db)
        self.browser = ThreadBrowser(self.db)

    def test_missing_database_is_an_empty_view_without_creation(self):
        self.assertEqual(self.browser.threads()["threads"], [])
        self.assertFalse(self.browser.threads()["database_exists"])
        self.assertFalse(self.db.exists())

    def test_legacy_task_database_and_full_round_history(self):
        self.store.start("legacy", "codex", "claude", "Inspect <script>code</script> and متن فارسی.")
        self.store.post_note("legacy", "codex", 1, "The complete note.")
        self.store.begin("legacy", "claude", 1)
        self.store.post_report("legacy", "claude", 1, "The complete report.")
        self.store.review("legacy", "codex", 1, "request-changes", "Verify the other case.")
        listed = self.browser.threads()["threads"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["state"], "ready")
        self.assertIsNone(listed[0]["run"])
        detail = self.browser.detail("legacy")
        self.assertEqual(len(detail["rounds"]), 2)
        self.assertEqual(detail["rounds"][0]["report"], "The complete report.")
        self.assertEqual(detail["rounds"][0]["feedback"], detail["rounds"][1]["note"])
        self.assertEqual(detail["runs"], [])
        self.assertEqual(detail["events"], [])

    def test_run_metadata_dispatches_and_private_fields(self):
        self.store.start("automatic", "claude", "codex", "Verify a file.")
        auto = AutonomousStore(self.db)
        auto.configure("automatic", self.root, "The expected file matches.")
        auto.bind_desktop("automatic", "test-desktop", auto.status("automatic")["id"])
        run = auto.claim("automatic")
        auto.dispatch(run, 1, "note", "claude")
        self.store.post_note("automatic", "claude", 1, "Verify it.", run_id=run["id"])
        auto.finish(run, "needs_attention", "The test worker stopped.")
        listed = self.browser.threads()["threads"][0]
        self.assertEqual(listed["run"]["state"], "needs_attention")
        self.assertEqual(listed["project_path"], str(self.root.resolve()))
        detail = self.browser.detail("automatic")
        self.assertEqual(detail["runs"][0]["dispatches"][0]["action"], "note")
        self.assertEqual(detail["events"][0]["kind"], "note_saved")
        encoded = json.dumps(detail)
        self.assertNotIn("owner_token", encoded)
        self.assertNotIn('"commands"', encoded)
        with closing(self.browser._connect()) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM tasks")

    def test_http_routes_unicode_ids_and_host_restriction(self):
        task_id = "project/تست #1"
        self.store.start(task_id, "codex", "claude", "Read only.")
        server = create_web_server(self.db, port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(server.shutdown)

        def request(path, method="GET", headers=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            self.addCleanup(connection.close)
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read(), dict(response.getheaders())

        status, content, headers = request("/")
        self.assertEqual(status, 200)
        self.assertIn(b"thread-list", content)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        status, content, headers = request("/logos/claude.svg")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/svg+xml")
        self.assertIn("max-age=3600", headers["Cache-Control"])
        self.assertEqual(request("/api/threads")[2]["Cache-Control"], "no-store")
        status, content, _ = request("/api/threads/" + quote(task_id, safe=""))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(content)["task"]["id"], task_id)
        self.assertEqual(request("/api/threads/absent")[0], 404)
        self.assertEqual(request("/../intercom.sqlite3")[0], 404)
        self.assertEqual(request("/api/threads", headers={"Host": "untrusted.example"})[0], 403)
        self.assertEqual(request("/api/threads", method="POST")[0], 501)
        self.assertEqual(self.store.history(task_id)["rounds"][0]["state"], "awaiting_note")


if __name__ == "__main__":
    unittest.main()
