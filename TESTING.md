# Testing and walkthroughs

## Setup and automated checks

Use macOS, Python 3.11+, and Git. Clone the [public repository](https://github.com/namipsg/claudecodexloop) and open its root directory. No agent sign-in is needed for automated tests or the CLI-only example. Installed, signed-in Claude Code and Codex clients are needed for live checks.

```sh
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
"$INTERCOM_PYTHON" -B scripts/check_release.py
```

The automated suite uses temporary state and deterministic workers. It validates protocol connections, both fixed role assignments, note/report/review transitions, concurrency, one-time bypass, bounded coordinator behavior, the Desktop hook adapter, web read-only access and service configuration. No model sessions, global registrations, hooks or real LaunchAgents are installed by these tests.

The release check requires zero skips and also checks tracked source for credentials and local state. If you have edited source, stage the reviewed changes before running it. See [README.md](README.md#-get-started) for prerequisites and [MCP.md](MCP.md) for registration.

## CLI-only feedback loop

This example exercises the protocol by submitting both sides' messages from the terminal. It starts no agents, makes no model calls, and changes no project files. The demonstration database is separate from your shared task store and lives in ignored `local/demo/`.

Run from the clone root after `source local/env.sh`:

```sh
mkdir -p local/demo
demo_intercom() {
  "$INTERCOM_PYTHON" -B "$INTERCOM_ROOT/intercom.py" --db "$INTERCOM_ROOT/local/demo/intercom.sqlite3" "$@"
}

demo_intercom start demo-feedback --supervisor claude --executor codex --text "CLI protocol demonstration only; no project files change."
demo_intercom note demo-feedback --agent claude --round 1 --text "Exercise the claim and report steps, then report that this protocol demonstration is complete."
demo_intercom begin demo-feedback --agent codex --round 1
demo_intercom report demo-feedback --agent codex --round 1 --text "Protocol demonstration complete. The claim succeeded; no project files changed. No unresolved issues. Next action: supervisor review."
demo_intercom review demo-feedback --agent claude --round 1 --decision approve --text "The demonstration report is saved and the feedback loop is complete."
demo_intercom status demo-feedback
demo_intercom history demo-feedback
```

Expect the final status to be `closed`. History should contain one note, one report, and one approval, with the original fixed roles. To repeat from a fresh state, choose a new task ID throughout the commands or a different demo database filename. This verifies the coordination protocol; live-agent execution is covered below.

## Prepare live-agent checks

Keep one disposable project directory for live tests. Complete your Desktop, CLI, or mixed setup in [INSTALL.md](INSTALL.md), including both global connections and the agent instructions. In the following prompts, use your disposable project's absolute path and a unique task ID. Send each prompt to the indicated agent in its chosen app/terminal after the preceding reply.

## Claude supervises, Codex executes

1. Ask Codex to enable `demo-release` for your disposable absolute project path, with Claude supervising, Codex executing, and a brief to create `release.txt` containing exactly `build checked` plus one newline.
2. Ask Codex to execute before a note exists. Expect `missing_note` / “No supervisor note for this round.” No claim or file should be created.
3. Ask Claude to review before a report exists. Expect `no_reportback` / “No reportback to read.”
4. Ask Claude to post round 1's note with the exact bytes and a byte-for-byte verification requirement.
5. Ask Codex to execute and save its reportback. Check the claimed round and saved report.
6. Ask Claude to independently inspect the file and request one extra line, `rollback checked`, preserving line 1. This review must become round 2's note.
7. Ask Codex to execute round 2 and report. Ask Claude to verify and approve. The task should be closed and each review/report should appear once in history.

## Codex supervises, Claude executes; one-time bypass

1. Enable `demo-triage` in the same disposable project, with reversed roles and a brief to create `triage.txt` with one specified line.
2. In your current message to Claude, explicitly authorize “Bypass the supervisor note for this message only.” Ask it to execute and report. Verify round 1 has `bypassed=true`.
3. Ask Codex to review and request a second line. Ask Claude to claim the next round normally against that note, execute and report. The next round must have `bypassed=false`.
4. Create `demo-bypass-probe` with Claude executing and no note. Ask it to execute without granting a bypass. Expect `missing_note`, no claim and no output file.
5. Finish the real triage task with Codex's independent approval. Leave the probe unclaimed.

## Visualizer and login startup

Run `intercom visualize --open`. Check the thread list, filters, notes, reports, reviews, bypass marker, theme toggle and agent logos. Check a narrow window and keyboard navigation. New reports should appear through live updates.

For persistent startup, stop the foreground preview and run `intercom visualizer-service install`. `status` should show the service and PID. Verify it remains available after closing the terminal. Use `uninstall` to remove login startup. Tests do not automatically log you out or reboot the Mac.

## Optional live autonomous test

Read [AUTONOMY.md](AUTONOMY.md). Installing the scoped Desktop hooks is a separate explicit choice. Use a disposable project and two rounds, a five-minute total limit and a two-minute turn timeout. Attach the intended Claude Desktop Code session once. Observe one complete note → execution report → requested changes → execution report → approval loop, and repeat with reversed roles if desired. Verify the journal, limits and saved updates. Permission prompts and model errors must stop for inspection rather than silently relaxing settings.

A stopped run is not an approved task. The coordinator ends before its round limit when the supervisor approves the milestone. Report timeout, permission, missing-update or session-ending stops exactly as recorded.

## Report an issue

For reproducible bugs, [open a GitHub issue](https://github.com/namipsg/claudecodexloop/issues/new). Include the tag/commit, macOS and Python versions, failing test name or last successful workflow step, exact error code, expected behavior, and whether CLI, MCP, Desktop bridge or visualizer was used. A small disposable reproducer is best. Review diagnostic output before sharing it; redact usernames, personal paths, task content and credentials. Do not attach a real database, agent transcript or entire global configuration. A screenshot should use disposable task data. For suspected security vulnerabilities, follow [SECURITY.md](SECURITY.md#reporting).
