# Install ClaudeCodexLoop on macOS

ClaudeCodexLoop is installed once. You then connect the Claude Code and Codex clients you prefer: Desktop apps, terminal CLIs, or one of each. The same browser dashboard works with all of them.

The commands named `intercom` below control **ClaudeCodexLoop**. The commands named `claude` and `codex` launch or configure the **agents**. MCP is the connection that lets each agent read and write ClaudeCodexLoop messages.

## Choose a path

| Your preference | Follow |
| --- | --- |
| I already use Claude and Codex in desktop apps | Common installation below, then [Path A](#path-a-desktop-apps) |
| I want to use both agents in terminal windows | Common installation below, then [Path B](#path-b-terminal-clis) |
| I use one desktop app and one CLI | Common installation below, then [Path C](#path-c-one-desktop-app-and-one-cli) |
| I only want a local demonstration | Common installation below, then the [CLI-only demo](TESTING.md#cli-only-feedback-loop) |

These paths set up **manual handoffs** first: you tell each agent when to take its turn. [Autonomous handoffs](#optional-autonomous-handoffs) are a separate optional step. Both agents need local access to the same project and task store on your Mac; cloud sessions do not directly share this local MCP connection.

## Common installation for all paths

### Step 1: check Git and Python

Open **Terminal** (Applications → Utilities → Terminal) and run:

```sh
git --version
python3 --version
```

- Git should print a version. If macOS offers to install developer tools, finish that installation, then check again. [Git downloads](https://git-scm.com/downloads)
- Python must be **3.11 or newer**. If missing or too old, use a macOS installer from [python.org](https://www.python.org/downloads/), reopen Terminal, and check again. If your newer interpreter is named `python3.12`, use that command for bootstrap in Step 3.

### Step 2: download the source

Choose a permanent location. These commands use `~/Developer/claudecodexloop`:

```sh
mkdir -p "$HOME/Developer"
cd "$HOME/Developer"
git clone https://github.com/namipsg/claudecodexloop.git
cd claudecodexloop
```

If you already cloned the repository, enter that folder instead and skip this block. For an existing installation, use the [update instructions](DISTRIBUTION.md#update-an-existing-installation) rather than creating another copy.

The ClaudeCodexLoop install folder holds the tool. Your agents can work on a different project folder; give both agents that project's same absolute path when starting a task.

### Step 3: install and check ClaudeCodexLoop

From the clone folder, run each line in order:

```sh
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
```

Use `python3.12 -B scripts/bootstrap.py` instead of the first line if that is your Python 3.11+ command. Bootstrap downloads the pinned Python dependencies, so it needs internet access. You do not need `sudo`, a separate MCP package install, or manual virtual-environment activation.

**Checkpoint:** doctor exits successfully and prints `"ok": true`. This confirms the Python installation and generated files. It does not confirm agent sign-in or that an app has loaded its MCP settings.

Continue with **one path below**. Keep this Terminal window open: `source local/env.sh` defined the variables used in the remaining commands.

## Path A: Desktop apps

Use this path when you want to send your normal task prompts in the desktop apps. The one-time ClaudeCodexLoop installation still uses Terminal, but manual handoffs do not require the agent CLI commands on PATH.

### A1. Open local agent sessions

Install/sign in to [Claude Desktop with Claude Code](https://code.claude.com/docs/en/setup) and your [local Codex desktop client](https://openai.com/codex/). In Claude, use a **local Code session** with a project folder. General Claude chats and cloud work sessions are different from this setup. In Codex, select the same local project folder.

### A2. Add the Codex connection

From the ClaudeCodexLoop clone folder, open the generated entry and the destination file in a plain-text editor. For example, on macOS:

```sh
mkdir -p "$HOME/.codex"
touch "$HOME/.codex/config.toml"
open -e local/mcp.codex.toml
open -e "$HOME/.codex/config.toml"
```

Copy the **entire `[mcp_servers.intercom]` table** from the generated file into the destination, as its own top-level TOML table. If that table already exists, update it instead of adding a duplicate. Preserve other tables and settings, then save as plain text with the original filename.

Use the generated values: they contain this clone's full interpreter, server, and database paths. This connection must end its arguments with `--agent`, `codex`.

### A3. Add the Claude Code connection

Open the generated configuration:

```sh
open -e local/mcp.claude.json
```

The destination is **`~/.claude.json`**, in your home folder. It is a different file from Claude Desktop's general-chat configuration and from `~/.claude/settings.json`, which is used for hooks.

**New configuration file:** you can create it from the generated document with:

```sh
cp -n local/mcp.claude.json "$HOME/.claude.json"
```

The `-n` option leaves an existing file unchanged. If the file already exists, merge the entry as described next.

**Existing configuration file:** open it in your editor. Copy the generated `intercom` entry into its top-level `mcpServers` object. If `mcpServers` is absent, add that whole object at the top level. Keep the existing content and valid JSON commas/braces. Update an existing `intercom` entry instead of adding a second one.

For an existing file, you can open it with:

```sh
open -e "$HOME/.claude.json"
```

This connection must end its arguments with `--agent`, `claude`. Its database path must match Codex's generated entry exactly.

### A4. Add agent guidance and reload

Complete the [shared finish steps](#finish-every-agent-setup) below. Fully reopen the desktop apps or reconnect their MCP connections after saving settings. For basic manual handoffs, stop here; no Desktop hooks are required.

## Path B: terminal CLIs

Use this path when you want both agents in terminal windows. ClaudeCodexLoop itself was already installed in the common steps.

### B1. Install the agent CLIs if needed

Check whether the commands already work:

```sh
claude --version
codex --version
```

If a command is missing, install that agent using its official installer. The macOS installer commands are shown here for convenience; see the linked official guides for alternatives and updates.

Claude Code ([installation guide](https://code.claude.com/docs/en/setup)):

```sh
curl -fsSL https://claude.ai/install.sh | bash
```

Codex ([CLI guide](https://learn.chatgpt.com/docs/cli)):

```sh
curl -fsSL https://chatgpt.com/codex/install.sh | sh
```

Follow the installer's PATH instructions and open a new Terminal if requested. Check `claude --version` and `codex --version` again before continuing. In any new Terminal, enter your ClaudeCodexLoop clone folder and run `source local/env.sh` again.

### B2. Sign in to both CLIs

```sh
claude auth login
codex login
```

Complete the sign-in flow for each, then check:

```sh
claude auth status
codex login status
```

Use each CLI's status result to confirm access. A Desktop app being signed in does not guarantee its standalone CLI is signed in.

### B3. Register the connections once

From the ClaudeCodexLoop clone, after `source local/env.sh`:

```sh
codex mcp add intercom -- "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom_mcp.py" --db "$INTERCOM_DB" --agent codex
claude mcp add --scope user --transport stdio intercom -- "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom_mcp.py" --db "$INTERCOM_DB" --agent claude
```

These registrations are user-wide. If you already have an `intercom` entry, inspect it and update it rather than creating a duplicate. [MCP.md](MCP.md#register-globally) gives the underlying configuration format.

### B4. Open your agent sessions

Complete the [shared finish steps](#finish-every-agent-setup). Then, in two terminal windows, enter your actual project folder and launch `claude` in one and `codex` in the other. Start new sessions or reconnect MCP if they were already running when you registered the connection.

## Path C: one Desktop app and one CLI

You can choose the interface separately for each agent. Install ClaudeCodexLoop only once and keep both agents on the same database.

In B1/B2, run only the version, installer, and sign-in commands for your selected CLI agent. Use the Desktop app's sign-in for the other agent.

| Your combination | Connection steps |
| --- | --- |
| Claude Desktop Code + Codex CLI | [A1](#a1-open-local-agent-sessions) for Claude, [A3](#a3-add-the-claude-code-connection), then B1/B2 for Codex and only the Codex registration command in [B3](#b3-register-the-connections-once) |
| Claude CLI + Codex Desktop | [A1](#a1-open-local-agent-sessions) for Codex, [A2](#a2-add-the-codex-connection), then B1/B2 for Claude and only the Claude registration command in [B3](#b3-register-the-connections-once) |

Finish with the shared steps below. You can also use CLI registration commands to configure a Desktop client if the matching CLI is already installed: the commands and generated-file method target the same global settings. Choose one registration method per agent.

## Finish every agent setup

### 1. Add the workflow instructions

Open the generated guidance files in a text editor. Append each file's contents **once** to its destination, leaving a blank line before the block. Create missing directories/files and preserve existing instructions.

| Generated file in your clone | Destination in your home folder |
| --- | --- |
| `local/AGENTS.intercom.md` | `~/.codex/AGENTS.md` |
| `local/CLAUDE.intercom.md` | `~/.claude/CLAUDE.md` |

These files explain task activation, fixed roles, one-time bypass, and saving feedback/reportbacks.

### 2. Verify both running connections

Reopen the agent apps/sessions or reconnect MCP. Send this prompt to **each agent**:

> Read `intercom://workflow` from the Intercom MCP connection and summarize how supervisor notes, execution reports, and reviews work. Do not start or claim a task.

**Checkpoint:** both agents can read the resource. If either cannot, fix that connection before starting a task. Doctor's `"ok": true` alone does not prove that the running client has loaded MCP.

### 3. Start a small manual task

Follow [Try your first task](README.md#-try-your-first-task). Send each prompt in the app or terminal you chose for that agent. Use the same task ID and the same project path in both. The setup route does not change the supervisor/executor procedure.

### 4. Open the dashboard if wanted

In a Terminal that has loaded `local/env.sh`, run:

```sh
intercom visualize --open
```

Open [localhost:8765](http://127.0.0.1:8765). An empty list before the first task is expected. Ctrl-C stops this foreground dashboard. For login startup, follow the [README service instructions](README.md#4-open-the-dashboard--optional-for-every-setup).

## Optional autonomous handoffs

After the manual loop works, choose the transport based on **where Claude runs**:

| Choice | Claude | Codex | Extra requirement |
| --- | --- | --- | --- |
| **Desktop transport** | Your attached Claude Desktop Code session | A dedicated Codex CLI worker | Install the scoped Desktop hooks; join the exact run ID once if Codex starts the run |
| **CLI transport** | A dedicated Claude CLI worker | A dedicated Codex CLI worker | Both CLIs installed and signed in; select `claude_transport="cli"` |

In both cases, autonomous Codex work runs in its own resumable CLI session, rather than your existing Desktop conversation. A bundled Codex executable may be discovered automatically; a successful `intercom auto-check` is the readiness check for Desktop transport. If unavailable, install/sign in to Codex CLI using Path B. For CLI transport, check `intercom auto-check --claude-transport cli`.

Desktop runs wait in `awaiting_join` before any work or execution timer starts. Forward the exact-run join instruction from the start response. The run, per-turn, and separate attachment-wait defaults are each 3600 seconds. Explicitly shorter limits remain honored. The transport defaults to `desktop`. Select CLI transport explicitly through `claude_transport="cli"` in MCP or `--claude-transport cli` with `intercom auto-configure`. CLI transport needs no Desktop hooks or join prompt. [AUTONOMY.md](AUTONOMY.md) covers both transports, milestones, limits, and stopping runs.

## What the installer creates

| Location | Purpose |
| --- | --- |
| `.venv-mcp/` | This clone's Python environment and pinned dependencies |
| `local/env.sh` | The `intercom` shell function and absolute installation paths |
| `local/mcp.codex.toml`, `local/mcp.claude.json` | Ready-to-copy connection entries for this machine |
| `local/AGENTS.intercom.md`, `local/CLAUDE.intercom.md` | Agent workflow instructions with this installation's paths |
| `local/installation.json` | The clone, interpreter, and state-directory settings |
| `~/Library/Application Support/Intercom/` | Default local task-state directory on macOS |

For a custom state location, pass `--state-dir /absolute/local/state-directory` to bootstrap. The database is created on the first task write. Git shares the source; it does not synchronize conversations or databases. Bootstrap leaves global agent settings, Desktop hooks, and login startup unchanged until you explicitly configure them.

## Common setup problems

| What you see | Next step |
| --- | --- |
| `Python 3.11 or newer is required` | Use your newer interpreter, for example `python3.12 -B scripts/bootstrap.py`. |
| `local/env.sh` cannot be found | Enter the ClaudeCodexLoop clone folder and check that bootstrap completed successfully. |
| `intercom: command not found` or empty `INTERCOM_*` variables | From the clone, run `source local/env.sh` in this Terminal. It is a shell function, not a separately installed executable. |
| `claude` / `codex: command not found` | For manual Desktop use, use Path A. For CLI use or an autonomous worker that cannot be discovered, finish Path B's installation/PATH steps. |
| Doctor succeeds but an agent cannot see Intercom | Recheck that agent's global entry and restart/reconnect its running session. See [MCP.md](MCP.md#verify-the-connection). |
| Autonomy reports `agent_unavailable` or an authentication problem | Run the `auto-check` command for your chosen transport. Verify CLI sign-in separately from Desktop sign-in. |
| Settings stopped parsing after a manual edit | Restore valid TOML/JSON, check commas/braces in JSON, and keep only one `intercom` entry per client. |

For moving, upgrading, or removing the installation, use [DISTRIBUTION.md](DISTRIBUTION.md).
