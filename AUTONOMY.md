# Autonomous ClaudeCodexLoop runs

Intercom alternates supervisor and executor turns until the supervisor approves the milestone or a run limit stops the coordinator. Roles remain fixed per task. The task's notes, reports, and reviews use the existing shared database.

## Before you start

Complete the [installation](README.md#-get-started) and [global MCP setup](MCP.md) first. Manual feedback loops work without Desktop hooks. Choose autonomous mode only for a task with a concrete acceptance milestone and explicit limits.

**The transport selects where Claude runs, not which ClaudeCodexLoop package to install.** Choose `desktop` for an attached Claude Desktop Code session, or `cli` for a standalone Claude CLI worker. Codex uses a dedicated CLI worker in both cases; an autonomous run does not take over your existing Codex Desktop conversation.

| Transport | What you need |
| --- | --- |
| Claude Desktop Code (default) | A signed-in local Code session, the scoped bridge hooks below, and a signed-in Codex CLI (on PATH or in a supported desktop bundle) |
| Standalone CLI | Both the Claude Code and Codex CLIs installed and signed in; configure `--claude-transport cli` |

General Claude Desktop chats are not Code sessions. Signing in to Claude Desktop does not by itself sign in a standalone Claude CLI. You do not need a separate Claude CLI sign-in when using the Desktop Code transport. [INSTALL.md](INSTALL.md#path-b-terminal-clis) gives CLI installation and sign-in commands.

For `desktop`, follow [Claude Desktop](#claude-desktop) below. For `cli`, go directly to [Standalone CLI transport](#standalone-cli-transport); no Desktop hooks or join prompt are needed. The default is `desktop`, so **CLI-only users must explicitly select `cli` when starting/configuring the run**.

## Claude Desktop

The default transport uses the authenticated local Code session in Claude Desktop. Codex runs in a dedicated resumable CLI session using its existing sign-in, model, effort, and permissions.

From the clone root, run `source local/env.sh` after bootstrap. If you explicitly choose Desktop autonomy, install the scoped Claude hooks once using that environment. This changes Claude Code's user settings; bootstrap and tests do not install hooks.

```sh
intercom auto-install-desktop-hooks
```

The installer adds Intercom handlers for `PostToolUse`, `Stop`, `StopFailure`, and `SessionEnd` in `~/.claude/settings.json`. The start/join tool hook binds the actual session ID. The Stop handler waits for the coordinator and delivers the next note, execution request, or review request to that session. Hooks return immediately in unrelated sessions. Session failure ends the run with an attention reason.

Reload Intercom in open clients to discover the new tools, and reopen the Claude Code session to load the hooks. Keep that session open during the run. Claude's existing permission prompts still apply.

Send a prompt like this in Claude Code.

> Enable Intercom for `myproject-fix-42` in `/absolute/path/to/myproject`. Claude supervises and Codex executes. The task is to fix issue 42 and verify the specified regression test. Start an autonomous run with that test passing as the milestone, a one-hour limit, five rounds, and a one-hour timeout for each turn.

If Codex starts the run, send one initial message in the intended Claude Desktop Code session.

> Join task `myproject-fix-42` using `join_autonomous_run` with the exact `run_id` returned by `start_autonomous_run`. Wait for the hook-delivered action. Do not select a replacement run from an old request.

After attachment, Intercom delivers the subsequent handoffs. Claude can also be the executor with Codex supervising.

## Limits and completion

| Setting | Default | Behavior |
| --- | --- | --- |
| `max_seconds` | 3600 | One-hour execution budget, starting after Desktop attachment (or coordinator startup for CLI) |
| `max_rounds` | 5 | Counts execution rounds from the task's current round, allowing a review after each report |
| `stagnation_limit` | 2 | Stops after this many consecutive identical change requests, ignoring case and whitespace |
| `turn_timeout_seconds` | 3600 | One-hour maximum per agent turn, bounded by the remaining run budget |
| `join_timeout_seconds` | 3600 | Separate one-hour window for the initial Desktop attachment; no work is dispatched while waiting |
| `milestone` | Required | Acceptance checks the supervisor must inspect before recording approval |

The earliest stop condition wins. A requested change on the final allowed round remains saved as the next note for later operator-directed work. An autonomous run reaching its limit does not approve the underlying task.

Desktop runs support a full 3600-second execution budget. The Stop hook timeout is 3660 seconds to allow cleanup before the hook itself expires. During a Codex or standalone Claude CLI turn, timeout or cancellation terminates the owned process group, including child commands. For the existing Claude Desktop session, limits end automatic handoffs at hook boundaries. An active Desktop model response or tool command remains under the app's control. Use the app's Stop action to interrupt that work immediately.

The coordinator stores its state, deadline, session IDs, stop reason, and dispatch journal in SQLite. State-changing task writes generate events in the same transaction. Each run/round/action can be dispatched once. A restarted coordinator can continue from saved state after a completed update. An ambiguous interrupted delivery ends with `needs_attention` for operator inspection.

Only one coordinator owns a run, and a Claude Desktop session can attach to one active run at a time. Permission requests, failed agent turns, and a return without the required Intercom update end the run for inspection.

## MCP tools

- `start_autonomous_run` accepts the task ID, project path, milestone, and limits. It starts a bounded coordinator process. It defaults to `claude_transport="desktop"`.
- `join_autonomous_run(task_id, run_id)` validates the exact selected run before the PostToolUse hook binds the authenticated session. Expired/stopped requests cannot attach to a replacement run.
- `get_autonomous_run` returns the current run and its dispatch journal.
- `stop_autonomous_run` requests cancellation.

These operations require the operator's task-level authorization. Approval and work reports use the existing `review_report` and `submit_report` tools.

## Desktop transport from Terminal

You can start a **Desktop-transport** run from Terminal. It still needs Claude Desktop's bridge hooks and one initial join. Replace the example task ID, project path, issue, and acceptance test before running these commands:

```sh
source local/env.sh
intercom start myproject-fix-42 --supervisor claude --executor codex --text "Fix issue 42 in /absolute/path/to/myproject and verify the specified regression test."
intercom auto-configure myproject-fix-42 --project "/absolute/path/to/myproject" --text "The specified regression test passes." --max-seconds 3600 --max-rounds 5 --turn-timeout 3600
intercom auto-run myproject-fix-42
```

Replace the example project path, task ID, issue, and acceptance test with your own. The default Desktop transport needs the installed hooks and one initial join in the intended Claude Desktop Code session, as above. Keep the coordinator terminal running. Use `auto-status TASK` to inspect the journal and `auto-stop TASK` from another terminal to cancel; source `local/env.sh` in that terminal first. A foreground coordinator also handles Ctrl+C and SIGTERM.

`auto-check` checks Codex for the default Desktop transport. It takes no task argument:

```sh
intercom auto-check
```

Codex discovery checks the shell PATH and the local desktop app's bundled CLI locations. Claude Desktop runs check Codex authentication only. Its Claude session uses the app's existing sign-in.

## Standalone CLI transport

Use this when Claude should run as a standalone CLI worker. Install/sign in to both agent CLIs using [Path B](INSTALL.md#path-b-terminal-clis). Desktop apps do not need to be open, and Desktop hooks are not used.

### 1. Check both CLIs

From the ClaudeCodexLoop clone folder:

```sh
source local/env.sh
intercom auto-check --claude-transport cli
```

Resolve missing executables or authentication failures before starting the run. `claude auth login` and `codex login` are the sign-in commands; a Desktop login alone is not the readiness check.

### 2. Start the run with CLI transport explicitly selected

When starting through MCP, use a prompt like:

> Enable Intercom for `myproject-cli-fix` in `/absolute/path/to/myproject`. Claude supervises and Codex executes. Fix issue 42 and verify the specified regression test. Start an autonomous run with **`claude_transport="cli"`**, that test passing as the milestone, a one-hour limit, five rounds, and a one-hour timeout for each turn.

Or start it directly from Terminal. Replace the example path, task ID, issue, and acceptance test first:

```sh
intercom start myproject-cli-fix --supervisor claude --executor codex --text "Fix issue 42 in /absolute/path/to/myproject and verify the specified regression test."
intercom auto-configure myproject-cli-fix --project "/absolute/path/to/myproject" --text "The specified regression test passes." --claude-transport cli --max-seconds 3600 --max-rounds 5 --turn-timeout 3600
intercom auto-run myproject-cli-fix
```

Keep the foreground coordinator terminal open. It starts dedicated agent sessions and resumes their saved IDs on subsequent rounds; no initial Desktop join is needed. Use `intercom auto-status myproject-cli-fix` to inspect it and `intercom auto-stop myproject-cli-fix` from another prepared terminal to stop it. Each round still saves a report and a review. CLI worker prompts grant no supervision bypass.

## Custom adapters and hooks

For a trusted custom adapter or a deterministic test fixture, `--agent-commands FILE` accepts JSON argument lists keyed by `claude` and `codex`. Commands receive the prompt on stdin and task/run/action context through the `INTERCOM_*` environment variables. They must save the required update in Intercom and return a nonzero exit code on failure. Commands execute directly without a shell.

`auto-hook` accepts a JSON lifecycle event on stdin and records a signal only when attached `INTERCOM_RUN_ID` and `INTERCOM_TASK_ID` variables identify an active run. It can support additional task-scoped hook integrations.

## Verification

```sh
.venv-mcp/bin/python -B -m unittest discover -s tests -v
```

The autonomous tests use deterministic agent subprocesses and invoke the real Desktop hook adapter. They cover both role assignments, milestone approval, the round cap, deadlines, turn timeouts, child cleanup, operator cancellation, duplicate coordinators, interrupted delivery, missing updates, repeated feedback, session binding, and hook isolation. They make no model calls.

A live test additionally needs the Claude Desktop session to load the new MCP tools and hooks and accept the initial run or join prompt.

## Remove the Desktop bridge

In `~/.claude/settings.json`, remove only hook handlers whose command calls this installation's `intercom.py` with the `desktop-hook` subcommand. Preserve other hooks and settings. Reopen the Claude Code session afterward. Stop active runs before removing a loaded bridge.

## Delayed joins and stale actions

Desktop runs stay in `awaiting_join` with no execution deadline and no dispatches until the authenticated session attaches. The separate join deadline is visible in the dashboard. The start response includes an exact-run join instruction; forward that instruction rather than an old task-only prompt. A pending join can expire after its own one-hour window without starting agent work.

Attachment returns a fresh task snapshot but is not an execution instruction. The Stop hook delivers the current action after attachment. On every action, refresh `get_autonomous_run(task_id, run_id)` and task status, and pass that exact `run_id` to note, claim, report, and review writes. CLI workers inherit it automatically; manual CLI calls can pass `--run-id`. Writes from stopped/expired runs or a mismatched dispatch are rejected transactionally.

If a join request is old, inspect its exact run before doing anything. Never join a new run merely because it is now the latest for the same task. Watchers must also track the exact run ID, and their completion is a status notification, not permission to execute cached work. An explicitly stopped/limited run is not resumed by this upgrade. Stop an active autonomous run before switching that task to the manual workflow.

Existing installations must reload the MCP connections in both clients to discover the new join signature and defaults, and rerun `intercom auto-install-desktop-hooks` if using the Desktop bridge. The `intercom` connection name, CLI filenames, workflow URI, and database location remain compatible.
