#!/usr/bin/env python3
"""Coordinate operator-enabled tasks between Claude Code and Codex."""

import argparse
import json
from pathlib import Path
import sys

from intercom_store import AGENTS, IntercomError, IntercomStore
from intercom_version import VERSION
from intercom_autonomy import AutonomousStore, desktop_hook, install_desktop_hooks, preflight, run_coordinator
from intercom_autonomy import DEFAULT_RUN_SECONDS, DEFAULT_TURN_SECONDS, DEFAULT_JOIN_SECONDS


def nonblank(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("must contain a non-whitespace character")
    return value


def positive_int(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer") from None
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def add_body(parser):
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--text", help="Message text")
    source.add_argument("--file", help="Read UTF-8 text from a file, or use - for stdin")


def read_body(args):
    try:
        if args.text is not None:
            body = args.text
        elif args.file == "-":
            body = sys.stdin.buffer.read().decode("utf-8")
        else:
            body = Path(args.file).read_text(encoding="utf-8")
    except (OSError, UnicodeError, ValueError) as exc:
        raise IntercomError("unreadable_text", f"Could not read message text. {exc}") from exc
    return body


def configure_autonomy(store, args):
    commands = None
    if args.agent_commands:
        try:
            commands = json.loads(args.agent_commands.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise IntercomError("invalid_commands", f"Could not read agent commands. {exc}") from exc
    return AutonomousStore(store.db_path).configure(
        args.task, args.project, read_body(args), args.max_seconds, args.max_rounds,
        args.stagnation_limit, args.turn_timeout, commands, args.claude_transport, args.join_timeout,
    )


def signal_autonomy(store, args):
    import os
    task_id = os.environ.get("INTERCOM_TASK_ID")
    run_id = os.environ.get("INTERCOM_RUN_ID")
    if not task_id or not run_id:
        return {"ignored": True, "reason": "outside_autonomous_run"}
    try:
        event = json.load(sys.stdin)
    except ValueError as exc:
        raise IntercomError("invalid_event", "The hook must provide JSON on stdin.") from exc
    name = event.get("hook_event_name") if isinstance(event, dict) else None
    if name not in ("Stop", "PostToolUse", "Notification", "SessionEnd"):
        return {"ignored": True, "reason": "unsupported_event"}
    return AutonomousStore(store.db_path).signal(task_id, run_id, name)


def add_command(commands, name, handler, help_text, *, role=None, numbered=False, has_body=False):
    command = commands.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
    command.set_defaults(handler=handler)
    command.add_argument("task", type=nonblank, help="Operator-assigned task ID")
    if role:
        command.add_argument("--agent", choices=AGENTS, required=True, help=f"Acting {role}")
    if numbered:
        command.add_argument("--run-id", help="Exact autonomous run owning this action")
        command.add_argument("--round", type=positive_int, required=True, help="Current round number")
    if has_body:
        add_body(command)
    return command


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--db", required=True, type=Path, help="Path to the shared project database")
    commands = parser.add_subparsers(required=True)

    start_parser = add_command(
        commands, "start",
        lambda store, args: store.start(args.task, args.supervisor, args.executor, read_body(args)),
        "Start a task with fixed roles", has_body=True,
    )
    start_parser.add_argument("--supervisor", choices=AGENTS, required=True)
    start_parser.add_argument("--executor", choices=AGENTS, required=True)
    add_command(
        commands, "status", lambda store, args: store.status(args.task),
        "Show the task and current round",
    )
    add_command(
        commands, "history", lambda store, args: store.history(args.task),
        "Show every round in order",
    )
    add_command(
        commands, "note",
        lambda store, args: store.post_note(args.task, args.agent, args.round, read_body(args), run_id=args.run_id),
        "Post the supervisor's note", role="supervisor", numbered=True, has_body=True,
    )
    begin_parser = add_command(
        commands, "begin",
        lambda store, args: store.begin(args.task, args.agent, args.round, args.bypass_supervision_note, run_id=args.run_id),
        "Claim the current round as executor", role="executor", numbered=True,
    )
    begin_parser.add_argument(
        "--bypass-supervision-note",
        action="store_true",
        help="Claim a round without a note using the operator's current-message permission",
    )
    add_command(
        commands, "report",
        lambda store, args: store.post_report(args.task, args.agent, args.round, read_body(args), run_id=args.run_id),
        "Submit the executor's reportback", role="executor", numbered=True, has_body=True,
    )
    add_command(
        commands, "pending-report",
        lambda store, args: store.pending_report(args.task, args.agent),
        "Read the report awaiting review", role="supervisor",
    )
    review_parser = add_command(
        commands, "review",
        lambda store, args: store.review(
            args.task, args.agent, args.round, args.decision, read_body(args), run_id=args.run_id,
        ),
        "Record feedback and decide the next state", role="supervisor", numbered=True, has_body=True,
    )
    review_parser.add_argument("--decision", choices=("approve", "request-changes"), required=True)

    configure_parser = add_command(
        commands, "auto-configure", configure_autonomy, "Configure an operator-authorized autonomous run",
        has_body=True,
    )
    configure_parser.add_argument("--project", type=Path, required=True)
    configure_parser.add_argument("--max-seconds", type=float, default=DEFAULT_RUN_SECONDS)
    configure_parser.add_argument("--max-rounds", type=positive_int, default=5)
    configure_parser.add_argument("--stagnation-limit", type=positive_int, default=2)
    configure_parser.add_argument("--turn-timeout", type=float, default=DEFAULT_TURN_SECONDS)
    configure_parser.add_argument("--join-timeout", type=float, default=DEFAULT_JOIN_SECONDS,
                                  help="Separate wait limit for Desktop attachment, before execution time starts")
    configure_parser.add_argument("--agent-commands", type=Path, help="Trusted JSON argument lists for custom agents")
    configure_parser.add_argument("--claude-transport", choices=("desktop", "cli"), default="desktop")
    run_parser = add_command(
        commands, "auto-run",
        lambda store, args: run_coordinator(store.db_path, args.task, args.run_id),
        "Run the configured coordinator in the foreground",
    )
    run_parser.add_argument("--run-id", help="Run a specific saved configuration")
    add_command(
        commands, "auto-status", lambda store, args: AutonomousStore(store.db_path).status(args.task),
        "Read the autonomous run and dispatch journal",
    )
    add_command(
        commands, "auto-stop", lambda store, args: AutonomousStore(store.db_path).stop(args.task),
        "Stop the task's autonomous run and its active turn",
    )
    hook_parser = commands.add_parser("auto-hook", help="Record a hook event for the attached autonomous run")
    hook_parser.set_defaults(handler=signal_autonomy)
    check_parser = commands.add_parser("auto-check", help="Check authentication for the standalone agent CLIs")
    check_parser.add_argument("--claude-transport", choices=("desktop", "cli"), default="desktop")
    check_parser.set_defaults(handler=lambda store, args: check_authentication(args.claude_transport))
    desktop_parser = commands.add_parser("desktop-hook", help="Continue a bound Claude Desktop session")
    desktop_parser.set_defaults(handler=lambda store, args: desktop_hook(store.db_path, json.load(sys.stdin)))
    install_parser = commands.add_parser(
        "auto-install-desktop-hooks", help="Install the task-gated Intercom hooks for Claude Desktop",
    )
    install_parser.add_argument("--settings-file", type=Path, default=Path.home() / ".claude/settings.json")
    install_parser.set_defaults(handler=lambda store, args: install_desktop_hooks(store.db_path, args.settings_file))
    visualizer = commands.add_parser("visualize", help="Browse Intercom threads in a local web interface")
    visualizer.add_argument("--port", type=int, default=8765)
    visualizer.add_argument("--open", action="store_true", help="Open the visualizer in your browser")
    visualizer.set_defaults(handler=lambda store, args: open_visualizer(store, args))
    service = commands.add_parser("visualizer-service", help="Manage automatic macOS visualizer startup")
    service.add_argument("action", choices=("install", "status", "uninstall"))
    service.add_argument("--port", type=int, default=8765)
    service.set_defaults(handler=lambda store, args: manage_visualizer_service(store, args))
    return parser


def open_visualizer(store, args):
    from intercom_web import serve
    if not 0 <= args.port <= 65535:
        raise IntercomError("invalid_port", "Choose a port between 0 and 65535.")
    return serve(store.db_path, args.port, args.open)


def check_authentication(claude_transport):
    preflight(("codex",) if claude_transport == "desktop" else AGENTS)
    return {"ready": True, "claude_transport": claude_transport}


def manage_visualizer_service(store, args):
    from intercom_service import manage_service
    return manage_service(store.db_path, args.action, args.port)


def main():
    args = build_parser().parse_args()
    try:
        result = args.handler(IntercomStore(args.db), args)
    except (IntercomError, OSError, ValueError) as exc:
        print(json.dumps({"code": getattr(exc, "code", "command_error"), "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
