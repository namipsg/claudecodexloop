<img src="docs/images/claudecodexloop-logo.svg" width="88" height="88" alt="ClaudeCodexLoop logo">

# ClaudeCodexLoop

**Let Claude Code and Codex work together—with a clear brief, a saved report, and a review at every round.**

[⚙️ CI status](https://github.com/namipsg/claudecodexloop/actions/workflows/tests.yml)

🧪 **Public preview** · 🍎 **macOS first** · 🐍 **Python 3.11+**

ClaudeCodexLoop is a local coordination tool for Claude Code and Codex. You choose which agent supervises and which executes each task. They exchange instructions and results through one shared store, so you can follow the work without copying reports between chats.

Use manual handoffs when you want to direct each turn, or explicitly enable an autonomous run with a milestone and limits. Roles stay fixed within a task; another task can use the opposite arrangement.

> **Runtime compatibility:** the CLI and MCP connection keep the name `intercom` so existing installations and tasks continue to work. The project and repository are called **ClaudeCodexLoop**. The commands below use the existing runtime name.

[Get started](#-get-started) · [First task](#-try-your-first-task) · [Autonomous runs](#-reduce-the-back-and-forth) · [Documentation](#-learn-more)

![ClaudeCodexLoop feedback loop: supervisor note, executor work and report, supervisor review, then approval or another round](docs/images/feedback-loop.svg)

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

**Install ClaudeCodexLoop once, then choose where you want to use Claude Code and Codex.** ClaudeCodexLoop runs locally as a Python tool and an MCP server; its dashboard opens in your browser. The Desktop/CLI choice below refers to the **agent clients**.

### 1. Choose your setup

| Where you want to work | Choose | What you need |
| --- | --- | --- |
| In the Claude and Codex desktop apps | **[Desktop setup](INSTALL.md#path-a-desktop-apps)** | Claude Desktop's local **Code** session and a local Codex desktop session. Agent CLIs on PATH are optional for manual handoffs. |
| In terminal windows | **[CLI setup](INSTALL.md#path-b-terminal-clis)** | The `claude` and `codex` commands, both signed in. |
| One agent in an app, the other in a terminal | **[Mixed setup](INSTALL.md#path-c-one-desktop-app-and-one-cli)** | Use the Desktop instructions for one agent and CLI instructions for the other. |
| Just try the coordination tool before connecting agents | **[CLI-only demo](TESTING.md#cli-only-feedback-loop)** | Install ClaudeCodexLoop below, then follow the demo. No model session is needed. |

**If you already use both desktop apps, start with Desktop setup.** All setups use the same local database and dashboard. Both agents must run locally on the same Mac and have access to your project folder. Use Claude's **Code** session for this workflow.

Start with manual handoffs. Once they work, you can separately choose [autonomous handoffs](#-reduce-the-back-and-forth). In autonomous mode, Codex runs as a dedicated CLI worker even when you normally use its desktop app.

### 2. Install ClaudeCodexLoop — the same steps for every setup

On macOS, open **Terminal** from Applications → Utilities. Check the prerequisites:

```sh
git --version
python3 --version
```

You need Git and **Python 3.11 or newer**. If Git is missing, follow the macOS developer-tools installation prompt or [install Git](https://git-scm.com/downloads). If Python is missing or too old, install it from [python.org](https://www.python.org/downloads/), reopen Terminal, and check again. CI runs Python 3.11 and 3.12; other platforms have not yet been validated.

Choose a permanent folder for the install. For a first installation, paste this block into Terminal:

```sh
mkdir -p "$HOME/Developer"
cd "$HOME/Developer"
git clone https://github.com/namipsg/claudecodexloop.git
cd claudecodexloop
```

**Already cloned it?** Open Terminal in that existing `claudecodexloop` folder and skip the clone block. No GitHub account or invitation is required.

Then install the dependencies and check the result:

```sh
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
```

If your newer Python is named `python3.12`, use `python3.12 -B scripts/bootstrap.py` for the first command. You do not need to activate the virtual environment or install MCP packages separately.

**Expected result:** doctor prints `"ok": true`. It checks the local installation; agent sign-in and connection checks come next. Bootstrap creates `.venv-mcp` and the machine-specific files in ignored `local/`. Your default task store is `~/Library/Application Support/Intercom/intercom.sqlite3`.

Keep the clone in its installed location because connections use absolute paths. [INSTALL.md](INSTALL.md#what-the-installer-creates) explains the files, custom state locations, and common installation errors.

### 3. Connect the agent clients you chose

Follow **one** of these step-by-step paths:

- **[Desktop apps](INSTALL.md#path-a-desktop-apps):** open the generated configuration files, merge them into the two global client settings, and reopen the apps. You can do this without a `claude` or `codex` terminal command.
- **[Terminal CLIs](INSTALL.md#path-b-terminal-clis):** install/sign in to both agent CLIs, then run the two MCP registration commands.
- **[Mixed](INSTALL.md#path-c-one-desktop-app-and-one-cli):** combine the relevant instructions, once for each agent.

Each path finishes by adding the generated agent instructions and checking that **both** agents can read `intercom://workflow`. Registration is global and only needs to be done once per client. You still enable ClaudeCodexLoop for each task yourself. Basic setup does not install autonomous hooks or login startup.

### 4. Open the dashboard — optional for every setup

In the same Terminal window:

```sh
intercom visualize --open
```

Visit **[localhost:8765](http://127.0.0.1:8765)**. An empty thread list is normal before your first task. This command stays in the foreground until Ctrl-C. The dashboard is read-only and does not start agent work.

For automatic macOS login startup, stop the foreground command first, then run:

```sh
intercom visualizer-service install
intercom visualizer-service status
```

Use `intercom visualizer-service uninstall` to stop it and remove login startup.

> **New terminal?** First enter your clone folder (for the example above, `cd "$HOME/Developer/claudecodexloop"`) and run `source local/env.sh`. This defines the `intercom` shell function and the `INTERCOM_*` variables. [INSTALL.md](INSTALL.md) is the complete installation checklist.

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

Choose the transport based on **where Claude will run**:

| Autonomous setup | Claude runs in | Codex runs in | Setup |
| --- | --- | --- | --- |
| **Desktop transport** (default) | Your attached Claude Desktop Code session | A dedicated, resumable Codex CLI session | [Desktop autonomy](AUTONOMY.md#claude-desktop) |
| **CLI transport** | A dedicated Claude CLI session | A dedicated Codex CLI session | [CLI autonomy](AUTONOMY.md#standalone-cli-transport) |

For **Desktop transport**, enable the scoped bridge once:

```sh
intercom auto-install-desktop-hooks
```

Reopen the Claude Code session to load its hooks. Then send a prompt like:

> Enable Intercom for `myproject-checklist-auto` in `/absolute/path/to/myproject`. Claude supervises and Codex executes. Create `release-checklist.md` with two bullets: `Backup captured` and `Smoke test passed`, in that order. Start an autonomous run with the exact file contents verified as the milestone, a one-hour time limit, three rounds, and a one-hour timeout per turn.

If you start the run from Codex, send this **once** in the intended Claude Desktop Code session:

> Join task `myproject-checklist-auto` with the exact `run_id` from the start response using `join_autonomous_run`. Wait for its fresh hook-delivered action.

Desktop runs wait for attachment before starting work or the execution clock. Join requests must name the exact run ID; an old request cannot attach to a replacement. Run, turn, and separate join-wait defaults are each one hour. Explicit shorter operator limits still apply. The earliest stop condition wins. A limit or blocker stops handoffs and leaves the saved task available for inspection; it does not approve the task. Cancelling a Desktop run ends automatic handoffs at hook boundaries. Use the app's Stop action to interrupt an already-running response or tool.

For **CLI transport**, install/sign in to both agent CLIs and select `claude_transport="cli"` when starting a run through MCP, or `--claude-transport cli` when configuring it through the terminal. It needs no Desktop bridge hooks or Desktop join step. See [AUTONOMY.md](AUTONOMY.md) for complete instructions, limits, and cancellation.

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
| [INSTALL.md](INSTALL.md) | Start here: Desktop, CLI, or mixed setup with checkpoints |
| [MCP.md](MCP.md) | Global configuration reference, tools, resource, and prompts |
| [INTERCOM.md](INTERCOM.md) | The complete supervisor/executor procedure |
| [AUTONOMY.md](AUTONOMY.md) | Automatic handoffs, limits, cancellation, and Desktop hooks |
| [TESTING.md](TESTING.md) | CLI-only and live-agent walkthroughs, reversed roles, bypass checks, and bug reports |
| [DISTRIBUTION.md](DISTRIBUTION.md) | Installation, upgrades, removal, and maintainer release checks |
| [SECURITY.md](SECURITY.md) | Local trust boundary and data handling |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | Font and agent-logo attribution |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

The CLI and MCP share one local SQLite store; ClaudeCodexLoop is not a hosted messaging service. For a reproducible bug, [open an issue](https://github.com/namipsg/claudecodexloop/issues) using the guidance in [TESTING.md](TESTING.md#report-an-issue). See [third-party notices and licensing status](THIRD_PARTY_NOTICES.md) for attribution and licensing details.
