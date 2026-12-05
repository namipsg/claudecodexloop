# Intercom MCP

Register the local stdio server once at user scope for each agent. Every project then uses the shared store with a connection identity fixed at process startup.

## Generate configuration

From the clone root:

```sh
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
```

`local/mcp.codex.toml` and `local/mcp.claude.json` contain this clone's absolute interpreter/server/database paths. These files are private machine configuration and ignored by Git. A manually configured connection must use the virtual environment's `bin/python` entry point, not the system Python it links to.

## Register globally

For Codex, with the Codex CLI available:

```sh
codex mcp add intercom -- "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom_mcp.py" --db "$INTERCOM_DB" --agent codex
```

Alternatively, merge the generated `local/mcp.codex.toml` section into `~/.codex/config.toml`. Preserve other servers and the user's model, effort and permission settings. [Codex MCP documentation](https://developers.openai.com/codex/mcp)

For Claude Code:

```sh
claude mcp add --scope user --transport stdio intercom -- "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom_mcp.py" --db "$INTERCOM_DB" --agent claude
```

Alternatively, merge the generated `mcpServers.intercom` entry from `local/mcp.claude.json` into `~/.claude.json`. This registration serves Claude Code, including local Code sessions in Claude Desktop. It is not a Claude Desktop general-chat connector. Preserve other settings. [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp)

If only the Desktop apps are installed, the manual configuration examples avoid requiring CLI executables on PATH. The autonomous runner separately discovers the installed Codex app's CLI.

Append `local/AGENTS.intercom.md` to `~/.codex/AGENTS.md` and `local/CLAUDE.intercom.md` to `~/.claude/CLAUDE.md`. Read the generated text first; append it once and preserve existing preferences. Reconnect MCP in each client, or reopen the agent session. Resolve any older project-local Intercom entries so both agents use the intended global registration and database.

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
| `join_autonomous_run` | Attach Claude Desktop through its scoped hook |
| `get_autonomous_run` | Inspect deadline, state and dispatch journal |
| `stop_autonomous_run` | Request cancellation |

The `intercom://workflow` resource supplies [INTERCOM.md](INTERCOM.md). The `execute_round` and `review_round` prompts accept a task ID and perform no writes themselves. Inputs and outputs have schemas. Errors include `missing_note`, `wrong_role` and `stale_round`. An empty pending-report lookup succeeds with `no_reportback`.

Use [TESTING.md](TESTING.md) for acceptance checks. If a submission result is ambiguous, read task status/history before retrying. Do not copy databases into Git to exchange reports; both clients must use one local database.
