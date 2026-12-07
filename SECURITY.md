# Security and local data

Intercom is for trusted local operators and agents. Role checks enforce the recorded workflow; they are not an authentication boundary against a process that can directly edit the SQLite file. The current operator message remains the authority for task activation and a one-time supervision bypass.

The MCP server uses local stdio. The visualizer binds to loopback and reads the database in read-only mode; it is not a multi-user hosted service. Avoid placing the task database on a network or cloud-synchronized filesystem while agents are writing to it. Each installation should use its own local state directory, shared by its two agents.

Task briefs and reports can contain source paths and project content. Keep databases, their sidecars, global agent configuration, credentials, transcripts and logs out of Git and bug reports. The generated `local/` directory contains installation-specific paths and is ignored. Bootstrap does not change global agent settings.

Automatic handoffs can execute agent tools under the user's existing permissions. Enable them per task with explicit milestones and limits. Desktop hooks bind only an explicitly attached session. Desktop cancellation stops future handoffs at hook boundaries; the app controls an already-running response or tool. Standalone CLI timeout/cancellation terminates the owned process group.

## Reporting

Report non-sensitive, reproducible bugs through [GitHub Issues](https://github.com/namipsg/claudecodexloop/issues), following [TESTING.md](TESTING.md#report-an-issue).

For a suspected security vulnerability, use GitHub's private reporting option if it is available in the repository's Security tab. Otherwise, open an issue asking the maintainer for a private reporting channel, without including exploit details, credentials, or task content. Share a sanitized reproducer through an agreed channel before sharing any sensitive diagnostics.

Dependencies are pinned to the tested snapshot; review updates and repeat release checks before changing them.
