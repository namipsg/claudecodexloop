# Intercom

A local bridge between Claude Code and Codex. For each operator-enabled task, one agent supervises and the other executes. They exchange notes, reports and reviews through a shared SQLite database. Roles stay fixed for that task. The CLI, MCP server and visualizer use the same store.

**Internal tester release · macOS first · Python 3.11+**

## Install a private clone

Clone your internal Git remote, or the Git bundle supplied with this release:

```sh
git clone <private-repository-url-or-bundle-path> Intercom
cd Intercom
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
```

Bootstrap installs the pinned MCP dependencies into `.venv-mcp`, creates a private state directory, and writes this machine's configuration under ignored `local/`. On macOS, the default database is `~/Library/Application Support/Intercom/intercom.sqlite3`. To choose another directory, use `python3 -B scripts/bootstrap.py --state-dir /absolute/local/state-directory`.

Bootstrap does not register agents, install hooks, install the background service or create a task. Each tester begins with their own empty store. Git distributes source; task databases and agent conversations are local state and are not synchronized by Git.

From the clone root, `source local/env.sh` defines the `intercom` shell function and the `INTERCOM_ROOT`, `INTERCOM_PYTHON` and `INTERCOM_DB` variables. These examples use that environment. Keep the clone in its installed location. Before moving it, uninstall the service from the old clone. Recreate the virtual environment, regenerate configuration and update global registrations at the new location.

## Connect both agents once

Follow [MCP.md](MCP.md) to register both connections globally. Generated configuration examples are in `local/mcp.codex.toml` and `local/mcp.claude.json`. Add the generated agent guidance to the corresponding global instructions. Both clients must use this installation's same absolute database path, with identities `codex` and `claude` respectively.

The full procedure is available as `intercom://workflow` and in [INTERCOM.md](INTERCOM.md). Agents use it only when the operator enables the task.

## Open the visualizer

```sh
intercom visualize --open
```

Open <http://127.0.0.1:8765>. The foreground command runs until Ctrl-C. The read-only dashboard includes active-first sorting, search, state/supervisor filters, every round's notes/reports/reviews, run limits, dispatch history and recorded agent session IDs. Use Dark mode to select a saved theme; the first visit follows system appearance. `/` focuses search.

For automatic macOS startup:

```sh
intercom visualizer-service install
intercom visualizer-service status
# To stop it and remove login startup:
intercom visualizer-service uninstall
```

Stop a foreground visualizer on the same port before installing the service. `--port 8766` selects a fixed alternate port. The user LaunchAgent `local.intercom.visualizer` starts at login, runs independently of agent apps and restarts after exit. Logs are under `~/Library/Logs/IntercomVisualizer/`. It does not activate agent tasks. See [DESIGN.md](DESIGN.md) for the visual system.

## Try the feedback loop

Send the first prompt to Codex:

> Enable Intercom for `myproject-checklist` in `/absolute/path/to/myproject`. Claude supervises and Codex executes. The task is to create and verify a release checklist. Start the task and wait for the supervisor note.

Then ask Claude to post the note, Codex to execute and report, and Claude to review. Requested changes become the next round's note; approval closes the task. Reversed roles work the same way. A supervision-note bypass requires explicit authorization in the current operator message and applies to one round.

[TESTING.md](TESTING.md) provides the full tester walkthrough, reversed-role and bypass checks, and bug-report format. [AUTONOMY.md](AUTONOMY.md) describes optional bounded automatic handoffs through Claude Desktop or authenticated standalone CLIs.

## Verify this checkout

```sh
"$INTERCOM_PYTHON" -B -m unittest discover -s tests -v
"$INTERCOM_PYTHON" -B scripts/check_release.py
```

The full suite needs MCP dependencies and uses disposable databases. Its autonomous tests use deterministic workers and hook fixtures; they do not call models. Actual live-agent behavior is a separate tester check. The release checker also audits Git's tracked-file set for accidentally included operator state and fails if tests are skipped.

## Update or remove

Before updating, stop active autonomous runs and allow agent turns to finish. Back up the shared database while no writers are active. Update to the selected internal tag, rerun bootstrap with the same `--state-dir`, and reconnect open MCP clients. Reinstall the visualizer service after changing interpreter or clone location. Preserve your state directory across source updates.

To remove background startup, run `intercom visualizer-service uninstall`. Remove the `intercom` MCP entry from each client's global settings and remove the appended agent guidance. If you enabled Desktop hooks, remove only the Intercom hook commands as described in [AUTONOMY.md](AUTONOMY.md). The state directory can be retained as an archive; deleting the clone does not remove it.

See [DISTRIBUTION.md](DISTRIBUTION.md) for preparing a private Git remote or bundle, [SECURITY.md](SECURITY.md) for the local trust boundary, and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for asset attribution. This release is prepared for internal evaluation by the operator's trusted testers; no public-source license is selected.
