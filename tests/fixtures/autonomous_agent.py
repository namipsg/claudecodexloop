"""Deterministic process fixture. This script makes no model calls."""

import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from intercom_store import IntercomStore

store = IntercomStore(os.environ["INTERCOM_DB"])
task = os.environ["INTERCOM_TASK_ID"]
agent = os.environ["INTERCOM_AGENT"]
number = int(os.environ["INTERCOM_ROUND"])
action = os.environ["INTERCOM_ACTION"]
mode = sys.argv[1]
sys.stdin.read()
if mode == "fail":
    sys.exit(7)
if mode == "no-update":
    sys.exit(0)
if mode == "sleep":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    Path("child.pid").write_text(str(child.pid))
    time.sleep(60)
if action == "note":
    store.post_note(task, agent, number, "Create result.txt and verify its content.")
elif action == "execute":
    state = store.status(task)["round"]
    if state["state"] != "in_progress":
        store.begin(task, agent, number)
    Path("result.txt").write_text("first\n" if number == 1 else "first\nsecond\n")
    store.post_report(task, agent, number, f"Round {number} completed and result.txt verified.")
elif action == "review":
    if mode == "repeat" or (mode == "two-rounds" and number == 1):
        store.review(task, agent, number, "request-changes", "Verify the second case.")
    else:
        expected = "first\nsecond\n" if mode == "two-rounds" else "first\n"
        assert Path("result.txt").read_text() == expected
        store.review(task, agent, number, "approve", "Inspected result.txt. The milestone is met.")
