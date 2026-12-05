#!/usr/bin/env python3
"""Create this clone's MCP environment and generate private local configuration."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from intercom_setup import environment_python, write_configuration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, help="Existing or new local directory shared by both agents")
    parser.add_argument("--skip-install", action="store_true", help="Only regenerate configuration for an installed environment")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Python 3.11 or newer is required.")
    interpreter = environment_python(ROOT)
    if not interpreter.exists():
        if args.skip_install:
            parser.error("No environment exists. Run bootstrap without --skip-install first.")
        venv.EnvBuilder(with_pip=True).create(ROOT / ".venv-mcp")
    if not args.skip_install:
        subprocess.run([
            str(interpreter), "-m", "pip", "--disable-pip-version-check", "install", "--no-cache-dir",
            "-r", str(ROOT / "requirements-mcp.txt"),
        ], check=True)
        subprocess.run([str(interpreter), "-m", "pip", "--disable-pip-version-check", "check"], check=True)
    result = write_configuration(ROOT, args.state_dir)
    print(json.dumps(result, indent=2))
    print("\nNext: source local/env.sh, then read TESTING.md. Global agent settings and hooks have not been changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
