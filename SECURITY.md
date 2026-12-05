# Local trust boundary

Intercom is for trusted local operators and agents. Role checks enforce the recorded workflow; they are not an authentication boundary against a process that can directly edit the SQLite file. The current operator message remains the authority for task activation and a one-time supervision bypass.

The MCP server uses local stdio. The visualizer binds to loopback and reads the database in read-only mode; it is not a multi-user hosted service. Avoid placing the task database on a network or cloud-synchronized filesystem while agents are writing to it. Each tester should use their own local state directory.

Task briefs and reports can contain source paths and project content. Keep databases, their sidecars, global agent configuration, credentials, transcripts and logs out of Git and bug reports. The generated `local/` directory contains installation-specific paths and is ignored. Bootstrap does not change global agent settings.

Automatic handoffs can execute agent tools under the user's existing permissions. Enable them per task with explicit milestones and limits. Desktop hooks bind only an explicitly attached session. Desktop cancellation stops future handoffs at hook boundaries; the app controls an already-running response or tool. Standalone CLI timeout/cancellation terminates the owned process group.

Report a suspected issue directly to the internal operator/maintainer through the same private channel used to distribute the release. Share a sanitized reproducer before sharing operator data. Dependencies are pinned to the tested snapshot; review updates and repeat release checks before changing them.
