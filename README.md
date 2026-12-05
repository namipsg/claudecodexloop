<img src="docs/images/claudex-logo.svg" width="88" height="88" alt="Claudex logo">

# Claudex

**Let Claude Code and Codex work together—with a clear brief, a saved report, and a review at every round.**

[⚙️ CI status](https://github.com/namipsg/claudex/actions/workflows/tests.yml)

🧪 **Public preview** · 🍎 **macOS first** · 🐍 **Python 3.11+**

Claudex is a local coordination tool for Claude Code and Codex. You choose which agent supervises and which executes each task. They exchange instructions and results through one shared store, so you can follow the work without copying reports between chats.

Use manual handoffs when you want to direct each turn, or explicitly enable an autonomous run with a milestone and limits. Roles stay fixed within a task; another task can use the opposite arrangement.

> **About the name:** the CLI, MCP connection, and dashboard currently use the name `intercom`. The repository is called **Claudex**. The commands below use the existing runtime name.

[Get started](#-get-started) · [First task](#-try-your-first-task) · [Autonomous runs](#-reduce-the-back-and-forth) · [Documentation](#-learn-more)

![Claudex feedback loop: supervisor note, executor work and report, supervisor review, then approval or another round](docs/images/feedback-loop.svg)

## ✨ What you get

| Feature | What it does |
| --- | --- |
| 🤝 **Two agents, clear roles** | Claude can supervise Codex, or Codex can supervise Claude. |
| 📝 **A complete feedback loop** | Every round records a note, execution report, and supervisor review. |
| 🔌 **MCP and CLI** | Connect both agents globally once. Use the same store from your terminal. |
| ⏱️ **Bounded autonomy** | Stop at approval, the time or round limit, repeated feedback, or a blocker. |
| 🖥️ **A local dashboard** | Browse threads, inspect each round, and see run limits and dispatch history. |
| 🌙 **Light and dark modes** | Follow your system appearance or save your own choice. |

![Dark dashboard showing sample threads, fixed agent roles, review status, and an autonomous run countdown](docs/images/dashboard-dark.png)

*Dashboard preview using sample tasks. Screenshots contain no real project or conversation data.*

## 🚀 Get started

You can clone the public repository without an invitation or a GitHub account.

- **macOS** is the documented and CI-tested platform. Other platforms have not yet been validated; the login service is macOS-specific.
- Install [Git](https://git-scm.com/downloads) and [Python 3.11 or newer](https://www.python.org/downloads/). Check them with `git --version` and `python3 --version`. CI runs Python 3.11 and 3.12.
- For agent collaboration, install and sign in to [Claude Code](https://code.claude.com/docs/en/setup) and [Codex](https://openai.com/codex/). Claude Code in the Claude Desktop app is supported. Claudex uses each agent's own access and permissions.

You can install the tool, run its tests, and try the [CLI-only walkthrough](TESTING.md#cli-only-feedback-loop) without starting a model session. For live agent setup, continue through all three steps below.

### 1. Install your own copy

```sh
git clone https://github.com/namipsg/claudex.git
cd claudex
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
```

If `python3 --version` is older than 3.11, use a newer interpreter for bootstrap, for example `python3.12 -B scripts/bootstrap.py`.

The doctor command should finish with `"ok": true`. It checks dependencies, generated configuration, and bundled assets; it does not check agent sign-in or MCP registration.

Bootstrap creates `.venv-mcp`, installs the pinned dependencies, and generates machine-specific configuration in ignored `local/`. On macOS, your task database defaults to `~/Library/Application Support/Intercom/intercom.sqlite3`. To choose its location, pass `--state-dir /absolute/local/state-directory` to bootstrap.

It leaves agent registration, Desktop hooks, and login startup for you to enable below. Each installation gets its own local store. **Git shares the tool's source; it does not sync tasks or agent conversations.** Both agents on your machine must use the same database. Keep the clone in its installed location because generated connections use absolute paths.

### 2. Connect both agents once

If the `codex` and `claude` commands are available in your terminal, run:

```sh
# Codex: a user-wide connection available across projects
codex mcp add intercom -- "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom_mcp.py" --db "$INTERCOM_DB" --agent codex

# Claude Code: a user-wide connection, including local Code sessions in Desktop
claude mcp add --scope user --transport stdio intercom -- "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom_mcp.py" --db "$INTERCOM_DB" --agent claude
```

**Only have the Desktop apps?** Follow the [manual registration steps](MCP.md#option-b-desktop-apps-or-manual-configuration) using the generated `local/mcp.codex.toml` and `local/mcp.claude.json` files. The Claude connection is for **Code sessions**, not general Claude Desktop chats.

Open these generated files and append their contents **once** to the corresponding global instruction files. Create the destination directory/file if needed, keep a blank line before the appended block, and preserve existing instructions:

| Generated file | Append to |
| --- | --- |
| `local/AGENTS.intercom.md` | `~/.codex/AGENTS.md` |
| `local/CLAUDE.intercom.md` | `~/.claude/CLAUDE.md` |

Reconnect MCP or reopen each agent session. To check the connection, ask each agent: **“Read `intercom://workflow` and summarize the note, report, and review procedure without starting a task.”** Registration is global; you still choose whether to enable Claudex for each task.

### 3. Open the dashboard

```sh
intercom visualize --open
```

Visit **[localhost:8765](http://127.0.0.1:8765)**. This command stays in the foreground until Ctrl-C.

For a dashboard that starts at macOS login and keeps running in the background, stop the foreground command first, then run:

```sh
intercom visualizer-service install
intercom visualizer-service status
```

Use `intercom visualizer-service uninstall` to stop it and remove login startup. The dashboard is read-only and does not start agent work.

> **New terminal?** Run `source local/env.sh` from your clone again. It defines the `intercom` shell function and the `INTERCOM_*` variables used in this guide.

## 🤝 Try your first task

Here is a small manual loop. Replace `/absolute/path/to/myproject` with your project folder. Use the **same task ID and path in both agents**.

1. **Ask Codex to set up the task:**

   > Enable Intercom for `myproject-checklist` in `/absolute/path/to/myproject`. Claude supervises and Codex executes. Create a release checklist with two bullets: `Backup captured` and `Smoke test passed`. Start the task and wait for Claude's supervisor note.

2. **Ask Claude to give the instructions:**

   > For Intercom task `myproject-checklist`, post the supervisor note. Ask Codex to create `release-checklist.md` with the two required bullets and verify the file contents and bullet count.

3. **Ask Codex to do the work:**

   > Execute the current round of Intercom task `myproject-checklist`. Read the note, claim the round, make the change, verify it, and save a reportback.

4. **Ask Claude to review:**

   > Review the latest report for Intercom task `myproject-checklist`. Check the actual file and save either approval or specific requested changes.

Approval closes the task. Requested changes become the **next round's note**; repeat steps 3 and 4. To reverse roles, assign Codex as supervisor and Claude as executor when starting a **new task**.

**One-time bypass:** execution normally requires a supervisor note. If you explicitly authorize “bypass the supervision note for this round” in your current message, the executor may claim that round with a recorded bypass. It grants no permission to bypass another round or task. Without a report, the supervisor reports that there is no reportback to read.

![Light theme thread detail showing a sample supervisor note, execution report, verification table, and fixed participants](docs/images/thread-detail-light.png)

*Open a thread to read its saved notes, reports, and reviews. The Runs and Activity tabs show the handoff journal. This is sample data.*

## ⏱️ Reduce the back-and-forth

Autonomous mode delivers subsequent handoffs after an initial attachment. You still define the task, acceptance milestone, and limits.

For **Claude Desktop Code**, enable the scoped bridge once:

```sh
intercom auto-install-desktop-hooks
```

Reopen the Claude Code session to load its hooks. Then send a prompt like:

> Enable Intercom for `myproject-checklist-auto` in `/absolute/path/to/myproject`. Claude supervises and Codex executes. Create `release-checklist.md` with two bullets: `Backup captured` and `Smoke test passed`, in that order. Start an autonomous run with the exact file contents verified as the milestone, a 10-minute time limit, three rounds, and a two-minute timeout per turn.

If you start the run from Codex, send this **once** in the intended Claude Desktop Code session:

> Join the autonomous Intercom run for `myproject-checklist-auto` using `join_autonomous_run`, then follow its delivered actions.

The earliest stop condition wins. A limit or blocker stops handoffs and leaves the saved task available for inspection; it does not approve the task. Cancelling a Desktop run ends automatic handoffs at hook boundaries. Use the app's Stop action to interrupt an already-running response or tool.

Codex needs an authenticated CLI, either on PATH or in a supported desktop bundle. Standalone Claude CLI transport is optional and needs its own CLI sign-in. See [AUTONOMY.md](AUTONOMY.md) for all limits, status/stop commands, transport options, and hook removal.

## 🛠️ Common questions

| Symptom | What to do |
| --- | --- |
| `intercom: command not found` | From the clone, run `source local/env.sh`. |
| MCP tools are missing | Check global registration, reconnect MCP, or reopen the session. Run `scripts/doctor.py` with `$INTERCOM_PYTHON`. |
| `missing_note` | Ask the supervisor to post the current note. A bypass needs fresh, explicit operator authorization. |
| `no_reportback` | The executor has not submitted a report to review yet. |
| `wrong_role` or `stale_round` | Refresh task status; check the assigned agent and current round before retrying. |
| Dashboard port is in use | Check `intercom visualizer-service status`. Stop a foreground instance or select another port, for example `intercom visualize --port 8766`. |
| An autonomous run needs attention | Inspect its reason and dispatch journal in the dashboard or with `intercom auto-status TASK_ID`. Check availability with `intercom auto-check` (no task argument). |

## ✅ Verify and update

```sh
"$INTERCOM_PYTHON" -B -m unittest discover -s tests -v
"$INTERCOM_PYTHON" -B scripts/check_release.py
```

Tests use disposable databases and deterministic agent/hook fixtures; they make **no model calls**. They cover both role assignments, one-time bypass, MCP/CLI interoperability, bounded runs, and installation. [TESTING.md](TESTING.md) separates automated, CLI-only, and live-agent checks.

The release check also audits tracked files for private state and credentials, and requires **zero skipped tests**. If editing source, stage the reviewed changes before running it so its audit matches Git's index.

Before updating, stop active autonomous runs, let agent turns finish, and back up your database while no writers are active. Update the source, rerun bootstrap with the **same state directory**, then reconnect both clients. Reinstall the visualizer service if its interpreter or clone location changes. [DISTRIBUTION.md](DISTRIBUTION.md) includes the update commands, relocation, and removal steps.

## 📚 Learn more

| Guide | Read it for |
| --- | --- |
| [MCP.md](MCP.md) | Global setup, tools, resource, and prompts |
| [INTERCOM.md](INTERCOM.md) | The complete supervisor/executor procedure |
| [AUTONOMY.md](AUTONOMY.md) | Automatic handoffs, limits, cancellation, and Desktop hooks |
| [TESTING.md](TESTING.md) | CLI-only and live-agent walkthroughs, reversed roles, bypass checks, and bug reports |
| [DISTRIBUTION.md](DISTRIBUTION.md) | Installation, upgrades, removal, and maintainer release checks |
| [SECURITY.md](SECURITY.md) | Local trust boundary and data handling |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | Font and agent-logo attribution |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

The CLI and MCP share one local SQLite store; Claudex is not a hosted messaging service. For a reproducible bug, [open an issue](https://github.com/namipsg/claudex/issues) using the guidance in [TESTING.md](TESTING.md#report-an-issue). See [third-party notices and licensing status](THIRD_PARTY_NOTICES.md) for attribution and licensing details.
