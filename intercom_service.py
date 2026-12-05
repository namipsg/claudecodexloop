"""Manage the operator's persistent macOS visualizer LaunchAgent."""

import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile

from intercom_store import IntercomError


LABEL = "local.intercom.visualizer"
PROJECT = Path(__file__).resolve().parent


def launch_agent_config(db_path, port=8765, *, home=None, interpreter=None):
    if not 1 <= port <= 65535:
        raise IntercomError("invalid_port", "Choose a fixed service port between 1 and 65535.")
    home = Path(home or Path.home()).expanduser().resolve()
    logs = home / "Library/Logs/IntercomVisualizer"
    return {
        "Label": LABEL,
        "ProgramArguments": [
            str(Path(interpreter or sys.executable).resolve()), "-B", str(PROJECT / "intercom.py"),
            "--db", str(Path(db_path).expanduser().resolve()), "visualize", "--port", str(port),
        ],
        "WorkingDirectory": str(PROJECT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "ProcessType": "Background",
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"},
        "StandardOutPath": str(logs / "output.log"),
        "StandardErrorPath": str(logs / "error.log"),
        "Umask": 0o077,
    }


def _launchctl(*args, check=True):
    try:
        result = subprocess.run(["/bin/launchctl", *args], capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired as exc:
        raise IntercomError("service_command_timeout", "launchctl did not respond within 15 seconds.") from exc
    if check and result.returncode:
        raise IntercomError("service_command_failed", result.stderr.strip() or result.stdout.strip()
                            or "launchctl could not manage the visualizer.")
    return result


def _existing_config(path):
    if not path.exists():
        return None
    try:
        with path.open("rb") as source:
            config = plistlib.load(source)
    except (OSError, plistlib.InvalidFileException, ValueError) as exc:
        raise IntercomError("unmanaged_service", f"The existing service file cannot be verified: {path}") from exc
    if config.get("Label") != LABEL or str(PROJECT / "intercom.py") not in config.get("ProgramArguments", []):
        raise IntercomError("unmanaged_service", f"The existing service file belongs to another program: {path}")
    return config


def _write_config(path, config):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{LABEL}.", suffix=".plist", delete=False) as output:
            temporary = Path(output.name)
            plistlib.dump(config, output)
        temporary.replace(path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def service_status(*, home=None):
    home = Path(home or Path.home()).expanduser().resolve()
    path = home / "Library/LaunchAgents" / f"{LABEL}.plist"
    config = _existing_config(path)
    target = f"gui/{os.getuid()}/{LABEL}"
    process = _launchctl("print", target, check=False)
    state = re.search(r"^\s*state = (.+)$", process.stdout, re.MULTILINE)
    pid = re.search(r"^\s*pid = (\d+)$", process.stdout, re.MULTILINE)
    args = config.get("ProgramArguments", []) if config else []
    port = args[args.index("--port") + 1] if "--port" in args else "8765"
    return {
        "label": LABEL, "installed": config is not None, "loaded": process.returncode == 0,
        "state": state.group(1).strip() if state else "not_loaded",
        "pid": int(pid.group(1)) if pid else None, "plist": str(path),
        "url": f"http://127.0.0.1:{port}",
        "log_directory": str(home / "Library/Logs/IntercomVisualizer"),
    }


def manage_service(db_path, action, port=8765, *, home=None):
    if sys.platform != "darwin":
        raise IntercomError("unsupported_platform", "Automatic startup currently uses macOS LaunchAgents.")
    home = Path(home or Path.home()).expanduser().resolve()
    path = home / "Library/LaunchAgents" / f"{LABEL}.plist"
    if action == "status":
        return service_status(home=home)
    old = _existing_config(path)
    target = f"gui/{os.getuid()}/{LABEL}"
    loaded = _launchctl("print", target, check=False).returncode == 0
    if loaded and old is None:
        raise IntercomError("unmanaged_service", "A service with this label is loaded without a managed configuration.")
    if action == "uninstall":
        if loaded:
            _launchctl("bootout", target)
        if old is not None:
            path.unlink()
        return {"label": LABEL, "installed": False, "loaded": False, "removed": old is not None}
    if action != "install":
        raise IntercomError("invalid_action", "Choose install, status, or uninstall.")
    config = launch_agent_config(db_path, port, home=home)
    if loaded and old == config:
        _launchctl("enable", target)
        return service_status(home=home)
    Path(config["StandardErrorPath"]).parent.mkdir(parents=True, exist_ok=True)
    if loaded:
        _launchctl("bootout", target)
    try:
        _write_config(path, config)
        _launchctl("enable", target)
        _launchctl("bootstrap", f"gui/{os.getuid()}", str(path))
    except (IntercomError, OSError):
        if old is not None:
            _write_config(path, old)
            if loaded:
                _launchctl("bootstrap", f"gui/{os.getuid()}", str(path), check=False)
        elif path.exists():
            path.unlink()
        raise
    return service_status(home=home)
