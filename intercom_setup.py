"""Generate private installation configuration without changing agent settings."""

import json
from pathlib import Path
import shlex
import sys

from intercom_version import VERSION

PROJECT = Path(__file__).resolve().parent


def default_state_directory(home=None, platform=None):
    home = Path(home or Path.home()).expanduser()
    if (platform or sys.platform) == "darwin":
        return home / "Library/Application Support/Intercom"
    return home / ".local/share/intercom"


def environment_python(project=PROJECT):
    # Keep the venv entry point; resolving its symlink would bypass that environment.
    project = Path(project).expanduser().resolve()
    return project / ".venv-mcp" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def configuration_files(project, state_directory):
    project = Path(project).expanduser().resolve()
    state_directory = Path(state_directory).expanduser().resolve()
    interpreter = str(environment_python(project))
    database = str(state_directory / "intercom.sqlite3")
    server = str(project / "intercom_mcp.py")
    arguments = ["-B", server, "--db", database, "--agent"]
    claude = {"mcpServers": {"intercom": {
        "type": "stdio", "command": interpreter, "args": [*arguments, "claude"],
    }}}
    codex = ("[mcp_servers.intercom]\n"
             f"command = {json.dumps(interpreter, ensure_ascii=False)}\n"
             f"args = {json.dumps([*arguments, 'codex'], ensure_ascii=False)}\n"
             "enabled = true\n")
    environment = "\n".join([
        f"export INTERCOM_ROOT={shlex.quote(str(project))}",
        f"export INTERCOM_DB={shlex.quote(database)}",
        f"export INTERCOM_PYTHON={shlex.quote(interpreter)}",
        'intercom() { "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom.py" --db "$INTERCOM_DB" "$@"; }',
        "",
    ])
    metadata = {"version": VERSION, "project": str(project), "database": database,
                "interpreter": interpreter, "state_directory": str(state_directory)}
    files = {
        "mcp.codex.toml": codex,
        "mcp.claude.json": json.dumps(claude, indent=2, ensure_ascii=False) + "\n",
        "env.sh": environment,
        "installation.json": json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
    }
    for agent, filename in (("codex", "AGENTS"), ("claude", "CLAUDE")):
        template = (project / "setup" / f"{filename}.md").read_text(encoding="utf-8")
        files[f"{filename}.intercom.md"] = (
            template + "\n### This installation\n\n"
            f"- Project: `{project}`\n- Shared database: `{database}`\n"
            f"- Python: `{interpreter}`\n- Agent identity: `{agent}`\n"
        )
    return files


def write_configuration(project=PROJECT, state_directory=None):
    project = Path(project).expanduser().resolve()
    state = Path(state_directory or default_state_directory()).expanduser().resolve()
    state.mkdir(parents=True, mode=0o700, exist_ok=True)
    local = project / "local"
    local.mkdir(mode=0o700, exist_ok=True)
    for name, content in configuration_files(project, state).items():
        path = local / name
        path.write_text(content, encoding="utf-8")
        path.chmod(0o600)
    return {"version": VERSION, "configuration": str(local), "database": str(state / "intercom.sqlite3")}
