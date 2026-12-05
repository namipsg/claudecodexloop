#!/usr/bin/env python3
"""Check the local clone without contacting agents or opening a task."""

import importlib.metadata
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from intercom_version import VERSION


def main():
    checks = [{"check": "python_3_11_or_newer", "ok": sys.version_info >= (3, 11)}]
    for package, version in (("mcp", "2.3.0"), ("pydantic", "2.14.4"), ("typing_extensions", "4.16.0")):
        try:
            found = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            found = None
        checks.append({"check": package, "ok": found == version, "version": found})
    try:
        from intercom_mcp import create_server
        checks.append({"check": "mcp_server_import", "ok": callable(create_server)})
    except ImportError as exc:
        checks.append({"check": "mcp_server_import", "ok": False, "detail": type(exc).__name__})
    assets = ["INTERCOM.md", "web/index.html", "web/style.css", "web/app.js", "web/logos/claude.svg",
              "web/logos/codex.png", "web/fonts/OFL.txt", *[f"web/fonts/fira-sans-{w}.woff2" for w in (400, 500, 600, 700)]]
    checks.append({"check": "workflow_and_web_assets", "ok": all((ROOT / path).is_file() for path in assets)})
    checks.append({"check": "local_configuration", "ok": (ROOT / "local/installation.json").is_file()})
    ok = all(check["ok"] for check in checks)
    print(json.dumps({"version": VERSION, "ok": ok, "checks": checks}, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
