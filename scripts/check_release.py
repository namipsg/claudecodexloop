#!/usr/bin/env python3
"""Audit the tracked distribution and run every test without skips."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from intercom_version import VERSION

PRIVATE_PATH = re.compile(r"/(?:Users|Volumes)/[^\s`\"'<>]+")
TOKEN = re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9_-]{32,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)")
BLOCKED_PARTS = {".venv-mcp", "local", "data", "handoffs", "work", "outputs", "__pycache__", ".codex", ".claude"}
BLOCKED_NAMES = {".env", ".mcp.json", "AUTONOMY-VERIFICATION.md", "LIVE-TEST.md"}


def audit_tracked_files(root=ROOT):
    root = Path(root)
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    files = [name for name in files if name]
    errors = []
    if not files:
        errors.append("No tracked source files. Stage the reviewed distribution before running the release audit.")
    if subprocess.run(["git", "diff", "--quiet"], cwd=root).returncode:
        errors.append("Tracked files have unstaged changes. Stage the reviewed files so the audit matches Git's index.")
    for name in files:
        path = Path(name)
        suffix = path.suffix.lower()
        if (set(path.parts) & BLOCKED_PARTS or path.name in BLOCKED_NAMES or path.name.startswith('.env.')
                or re.search(r"\.(?:sqlite3?|db)(?:-|$)", path.name) or suffix in {".log", ".bundle", ".pyc"}):
            errors.append(f"Operator/generated state is tracked: {name}")
            continue
        actual = root / path
        if actual.is_symlink():
            errors.append(f"Distribution contains a symlink: {name}")
            continue
        if not actual.is_file():
            errors.append(f"Tracked distribution file is missing: {name}")
            continue
        if actual.stat().st_size > 1_000_000:
            errors.append(f"Unexpected large tracked file: {name}")
        if suffix in {".woff2", ".png"}:
            continue
        try:
            content = actual.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"Unreviewed binary type: {name}")
            continue
        # Audit actual private values, not the regex declarations themselves.
        if PRIVATE_PATH.search(content):
            errors.append(f"Machine-specific private path: {name}")
        if TOKEN.search(content):
            errors.append(f"Credential-like value: {name}")
    return {"tracked_files": len(files), "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-only", action="store_true", help="Audit source without rerunning tests")
    args = parser.parse_args()
    audit = audit_tracked_files()
    if audit["errors"]:
        print(json.dumps({"version": VERSION, "ok": False, **audit}, indent=2))
        return 1
    count = None
    if not args.audit_only:
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        count = result.testsRun
        if not result.wasSuccessful() or result.skipped:
            print(json.dumps({"version": VERSION, "ok": False, "tests": count, "skipped": len(result.skipped)}))
            return 1
    print(json.dumps({"version": VERSION, "ok": True, "tests": count, **audit}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
