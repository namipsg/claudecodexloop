# Internal tester walkthrough

## Setup and automated checks

Use macOS, Python 3.11+, Git, and installed Claude Code/Codex clients for live checks. From a private clone:

```sh
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
"$INTERCOM_PYTHON" -B scripts/check_release.py
```

The automated suite uses temporary state and deterministic workers. It validates protocol connections, both fixed role assignments, note/report/review transitions, concurrency, one-time bypass, bounded coordinator behavior, the Desktop hook adapter, web read-only access and service configuration. No model sessions, global registrations, hooks or real LaunchAgents are installed by these tests.

Keep one disposable project directory for live tests. Register both global MCP connections first. Each prompt below is sent to the indicated agent after the preceding reply.

## Claude supervises, Codex executes

1. Ask Codex to enable `tester-release` for your disposable absolute project path, with Claude supervising, Codex executing, and a brief to create `release.txt` containing exactly `build checked` plus one newline.
2. Ask Codex to execute before a note exists. Expect `missing_note` / “No supervisor note for this round.” No claim or file should be created.
3. Ask Claude to review before a report exists. Expect `no_reportback` / “No reportback to read.”
4. Ask Claude to post round 1's note with the exact bytes and a byte-for-byte verification requirement.
5. Ask Codex to execute and save its reportback. Check the claimed round and saved report.
6. Ask Claude to independently inspect the file and request one extra line, `rollback checked`, preserving line 1. This review must become round 2's note.
7. Ask Codex to execute round 2 and report. Ask Claude to verify and approve. The task should be closed and each review/report should appear once in history.

## Codex supervises, Claude executes; one-time bypass

1. Enable `tester-triage` in the same disposable project, with reversed roles and a brief to create `triage.txt` with one specified line.
2. In your current message to Claude, explicitly authorize “Bypass the supervisor note for this message only.” Ask it to execute and report. Verify round 1 has `bypassed=true`.
3. Ask Codex to review and request a second line. Ask Claude to claim the next round normally against that note, execute and report. The next round must have `bypassed=false`.
4. Create `tester-bypass-probe` with Claude executing and no note. Ask it to execute without granting a bypass. Expect `missing_note`, no claim and no output file.
5. Finish the real triage task with Codex's independent approval. Leave the probe unclaimed.

## Visualizer and login startup

Run `intercom visualize --open`. Check the thread list, filters, notes, reports, reviews, bypass marker, theme toggle and agent logos. Check a narrow window and keyboard navigation. New reports should appear through live updates.

For persistent startup, stop the foreground preview and run `intercom visualizer-service install`. `status` should show the service and PID. Verify it remains available after closing the terminal. Use `uninstall` to remove login startup. Tests do not automatically log you out or reboot the Mac.

## Optional live autonomous test

Read [AUTONOMY.md](AUTONOMY.md). Installing the scoped Desktop hooks is a separate explicit choice. Use a disposable project and two rounds, a five-minute total limit and a two-minute turn timeout. Attach the intended Claude Desktop Code session once. Observe one complete note → execution report → requested changes → execution report → approval loop, and repeat with reversed roles if desired. Verify the journal, limits and saved updates. Permission prompts and model errors must stop for inspection rather than silently relaxing settings.

A stopped run is not an approved task. The coordinator ends before its round limit when the supervisor approves the milestone. Report timeout, permission, missing-update or session-ending stops exactly as recorded.

## Report an issue internally

Include the release tag/commit, macOS and Python versions, failing test name or last successful workflow step, exact error code, expected behavior, and whether CLI, MCP, Desktop bridge or visualizer was used. A small disposable reproducer is best. Review diagnostic output before sharing it; redact usernames, absolute private paths, task content and credentials. Do not attach a real database, agent transcript or entire global configuration. A screenshot should use disposable task data.
