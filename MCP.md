# ClaudeCodexLoop MCP setup

Register the local stdio server once at user scope for each agent. The connection is named `intercom`. Every project then uses the shared store with an agent identity fixed at process startup: `codex` for Codex and `claude` for Claude Code. Registration makes the tools available globally; it does not activate the workflow for every task.

**Installing for the first time?** Start with [INSTALL.md](INSTALL.md), which separates Desktop, terminal CLI, and mixed setups. This page is the configuration and tool reference.

## Generate configuration

Start with Git and Python 3.11+ on macOS. If you have not cloned the project:

```sh
git clone https://github.com/namipsg/claudecodexloop.git
cd claudecodexloop
```

Then, from the clone root:

```sh
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
```

Expect `"ok": true` from doctor. It checks the local installation, not agent authentication or registration. `source local/env.sh` defines the `intercom` shell function and the `INTERCOM_ROOT`, `INTERCOM_PYTHON`, and `INTERCOM_DB` variables. Run it again in each new terminal before using the commands below.

`local/mcp.codex.toml` and `local/mcp.claude.json` contain this clone's absolute interpreter/server/database paths. These are machine-local configuration files and ignored by Git. A manually configured connection must use the virtual environment's `bin/python` entry point, not the system Python it links to. Both agents must point to the same database. The database is created on the first task write; bootstrap does not need to create an empty one.

## Register globally

Choose **one** registration method for each client. Do not add a second `intercom` entry if one is already configured; inspect and update that entry instead.

The registration method does not choose where you use the agent. Terminal registration commands and manual file edits configure the same global connection. Desktop users can use the commands if the matching agent CLI is installed; the generated-file method also works when that CLI is absent from PATH. Neither method selects autonomous transport; that is chosen [per run](AUTONOMY.md#before-you-start).

### Option A: terminal commands

For Codex, with the Codex CLI available:

```sh
codex mcp add intercom -- "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom_mcp.py" --db "$INTERCOM_DB" --agent codex
```

For Claude Code:

```sh
claude mcp add --scope user --transport stdio intercom -- "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom_mcp.py" --db "$INTERCOM_DB" --agent claude
```

These commands register the local server with the agent's identity; they do not install or sign in to the agent itself. Reference: [Codex MCP documentation](https://developers.openai.com/codex/mcp) and [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp).

### Option B: Desktop apps or manual configuration

This method does not require `codex` or `claude` on your terminal's PATH. Open the generated files in a text editor, then merge the appropriate entry:

| Client | Copy from | Merge into |
| --- | --- | --- |
| Codex | The complete `[mcp_servers.intercom]` table in `local/mcp.codex.toml` | `~/.codex/config.toml`, as a top-level TOML table |
| Claude Code, including local Code sessions in Claude Desktop | The `intercom` object inside `mcpServers` in `local/mcp.claude.json` | The top-level `mcpServers` object in `~/.claude.json` |

Create the destination directory/file if it does not exist. Keep existing servers and settings, including model, effort, and permissions. If a Claude configuration already exists, merge the entry rather than replacing the entire JSON document. The generated examples already contain the required paths; do not copy someone else's paths or launch commands.

This Claude registration is for **Claude Code**, including local Code sessions in Desktop. It is not a general Claude Desktop chat connector. The autonomous runner separately discovers the installed Codex app's CLI.

## Add workflow instructions

Read `local/AGENTS.intercom.md` and append it once to `~/.codex/AGENTS.md`. Read `local/CLAUDE.intercom.md` and append it once to `~/.claude/CLAUDE.md`. Create missing files/directories, preserve existing preferences, and leave a blank line before each appended block.

These instructions teach agents the fixed-role procedure, task-level activation, one-time bypass rule, and required report/review at the end of each enabled iteration.

## Verify the connection

Reconnect MCP in each client, or reopen the agent session. Ask each agent:

> Read `intercom://workflow` and summarize how supervisor notes, execution reports, and reviews work. Do not create or claim a task.

If the resource cannot be read, check that the server command uses `.venv-mcp/bin/python`, the generated paths still exist, and the client loaded the global entry. Resolve older project-local `intercom` entries that could override the intended connection. Re-run doctor for installation problems; it does not prove that a running client has reloaded its MCP configuration.

Continue with the [first task in the README](README.md#-try-your-first-task). Desktop bridge hooks are optional and only needed for [autonomous handoffs](AUTONOMY.md).

## Tools, resource and prompts

| Tool | Purpose |
| --- | --- |
| `start_task` | Enable a task with its immutable role assignments |
| `get_task_status` | Read the current round |
| `get_task_history` | Read all notes, reports, reviews and bypass records |
| `post_supervisor_note` | Give the executor the first note |
| `begin_round` | Claim execution against the current note |
| `submit_report` | Save work, verification, issues and next action |
| `get_pending_report` | Read the report awaiting review |
| `review_report` | Approve or open the next round with requested changes |
| `start_autonomous_run` | Explicitly activate bounded automatic handoffs |
| `join_autonomous_run` | Attach Claude Desktop to an exact run ID through its scoped hook |
| `get_autonomous_run` | Inspect deadline, state and dispatch journal |
| `stop_autonomous_run` | Request cancellation |

The `intercom://workflow` resource supplies [INTERCOM.md](INTERCOM.md). The `execute_round` and `review_round` prompts accept a task ID and perform no writes themselves. Inputs and outputs have schemas. Errors include `missing_note`, `wrong_role` and `stale_round`. An empty pending-report lookup succeeds with `no_reportback`.

Use [TESTING.md](TESTING.md) for acceptance checks. If a submission result is ambiguous, read task status/history before retrying. Do not copy databases into Git to exchange reports; both clients must use one local database.

Autonomous writes accept `run_id` and require it while a run owns the task. `join_autonomous_run` now requires both `task_id` and `run_id`; `get_autonomous_run` accepts an optional exact `run_id`. Run, turn, and separate join-wait defaults are 3600 seconds. Reload running MCP clients after upgrading to 1.3.0.
