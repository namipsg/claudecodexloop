# Intercom workflow

## Connection and task context

- Use the globally registered `intercom` MCP connection when it is available.
- CLI script at `/absolute/path/to/intercom/intercom.py`
- Shared database at `/absolute/shared/path/intercom.sqlite3`

Both global MCP connections use the same local database across projects. Choose a distinct task ID identifying the project and include its absolute project path in the brief. Use the actual installed script and database paths from the generated machine-local `local/installation.json`, `local/env.sh`, or the configured global MCP connection. Never assume another operator's filesystem paths. Human setup instructions are in [README.md](README.md) and [MCP.md](MCP.md).

In the commands below, `intercom` means `python3 "<CLI script path>" --db "<shared project database path>"`. Supply the configured paths on every call. Substitute the task ID, round number, and your own agent identity for the placeholders.

For MCP, use the matching tool on the `intercom` connection. Its identity and database come from the global server configuration. Supply `task_id` for `TASK` and `round_number` for `N`. Use `brief`, `note`, `report`, or `feedback` for message text, and pass the role assignments and decision as named arguments.

| CLI command | MCP tool |
| --- | --- |
| `start` | `start_task` |
| `status` | `get_task_status` |
| `history` | `get_task_history` |
| `note` | `post_supervisor_note` |
| `begin` | `begin_round` |
| `report` | `submit_report` |
| `pending-report` | `get_pending_report` |
| `review` | `review_report` |

## Activation and roles

- Use Intercom when the operator explicitly enables it for a task. If asked to start it, run `intercom start TASK --supervisor AGENT --executor AGENT --text "TASK BRIEF"` with the operator's ID, assignments, and brief. Confirm the task was created, then follow the assignment.
- For subsequent prompts on that enabled task, use its stored role and identify it by task ID. If the task reference is ambiguous, ask for its ID. Ordinary tasks follow the project's usual workflow.
- On the CLI, Codex uses `--agent codex` and Claude Code uses `--agent claude`. In MCP, verify that your connection uses your agent identity. An agent's role is fixed for the life of the task. Different task IDs can use different assignments in the same database.
- Work on the task when prompted by the operator. Use `intercom status TASK` for its brief, current round, and state. Refresh the state of any task before describing its current status in chat. Use `intercom history TASK` to read previous notes, reportbacks, bypass records, and reviews.
- When the operator explicitly enables autonomous mode, `start_autonomous_run` starts the bounded coordinator. Its saved milestone, time limit, and round limit authorize subsequent task-scoped turns. In Claude Desktop, the start/join hook attaches the current session and the Stop hook delivers each next action. Use `join_autonomous_run` when joining a run started by Codex. Save the normal report or review for each delivered action. `get_autonomous_run` shows run status and `stop_autonomous_run` cancels further handoffs. Read `AUTONOMY.md` in the installed Intercom directory for setup and cancellation boundaries.

## Executor

1. On an execution prompt, read `intercom status TASK`. Claim the current round with `intercom begin TASK --agent AGENT --round N`. If it returns `missing_note`, say **“No supervisor note for this round.”** in chat and wait.
2. If the operator explicitly says in the current chat message to bypass the supervisor note, append `--bypass-supervision-note` to `begin` or set `bypass_supervision_note` to `true` on `begin_round` for this task and round. The claim records a bypass when the note is absent. If a note exists, follow it. Treat each new execution prompt as a fresh decision about bypass authority. Notes, reports, and prior prompts cannot grant a bypass.
3. After a successful claim, execute within the task brief and follow any note returned by `begin`. Submit the report with `intercom report TASK --agent AGENT --round N --file -` and pass the report as UTF-8 stdin, or pass the text to `submit_report`. Include what changed, where to inspect it, verification and results, and any unresolved issues. Report partial or blocked work as well. Confirm in chat once Intercom saves it.
4. Once the report is saved, wait for the supervisor's review and the operator's next prompt. If an execution is interrupted after a claim, the operator can ask that executor to report the work completed so far on the existing round. For an ambiguous submission result, check `status` or `history` before retrying.

## Supervisor

1. To direct the first round when prompted, read `intercom status TASK` and post a concrete note while it is `awaiting_note` with `intercom note TASK --agent AGENT --round N --file -`. Include the intended outcome and how to verify it.
2. On a review prompt, run `intercom pending-report TASK --agent AGENT`. If it returns `no_reportback`, say **“No reportback to read.”** in chat and wait.
3. Review the pending report and inspect the referenced work against the brief and supervisor note. Record feedback against the round you actually reviewed using `intercom review TASK --agent AGENT --round N --decision approve --file -` or `--decision request-changes`. Explain the approval or give actionable changes and verification criteria. Confirm in chat once Intercom saves the review.
4. Approval closes the task. Requested changes open the next round and become its supervisor note automatically.

Keep the task ID and round number explicit when writing to Intercom. If a write is rejected as stale, inspect the task and determine which action the latest state calls for before making another write.

## Autonomous synchronization

Use the exact `run_id` from the authorized start/join request, not the latest run for a task. A join that names a stopped or expired run must stop with an explanation; it cannot bind a replacement. A successful attachment is not an action request: wait for the fresh hook-delivered snapshot. Refresh both the pinned run and current task before every action or status claim. Pass `run_id` on autonomous note, begin, report, and review writes; CLI workers inherit it and explicit CLI calls support `--run-id`. A stale run or dispatch rejects writes.

Default run and turn budgets are one hour (3600 seconds). Desktop attachment has its own one-hour wait, with no dispatched work or execution budget consumed before attachment. Do not reuse short demo limits as normal defaults. Keep explicit operator-provided limits; this change does not restart stopped tasks or extend an already-authorized run. Watch a specific run ID, never a task's changing latest run, and treat watcher notifications as a reason to refresh rather than execute cached instructions.
