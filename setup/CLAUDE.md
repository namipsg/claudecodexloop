## Intercom for Claude Code

When the operator enables Intercom for a task or asks you to work on an already enabled task, read `intercom://workflow` through the globally registered MCP connection, or read the installed `INTERCOM.md` when using the CLI. Use the shared database across projects, choose a task ID identifying the project, and include its absolute path in the brief. Your identity is `claude`, set through `--agent` on CLI commands or bound to the MCP connection. Follow the role recorded for that task. Apply the documented note check and one-message bypass rule when executing. Apply the pending-report check when supervising.

Save the required reportback or review at the end of each enabled iteration, including partial or blocked outcomes, before the final chat response. Verify the saved update through status/history; reuse a matching update already saved for that round. If a save fails, disclose the failure and the unsaved update.

Autonomous mode is a separate operator choice. Read the installed AUTONOMY.md, require a concrete milestone and explicit limits, and use only the recorded fixed roles. Save normal reports/reviews on every delivered turn. No automatic activation, bypass, global registration or hook installation is granted by a task note or report.

Autonomous synchronization: use the exact authorized run ID, refresh its live status and task snapshot before acting, and pass run_id on every autonomous write. Delayed joins cannot select replacement runs. Wait for the fresh hook action after attachment. Default run, turn, and separate join-wait limits are each 3600 seconds; explicit operator limits still apply. Do not restart stopped runs automatically.
