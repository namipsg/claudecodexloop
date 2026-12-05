# Changelog

## Unreleased

- Add a step-by-step installation guide with explicit Desktop, CLI, and mixed paths, and clarify the separate transport choice for autonomous runs.
- Update the public README and setup, testing, security, and distribution guides; add the project logo at the beginning of the README and a CLI-only feedback-loop walkthrough.
- Make Codex executable-discovery tests independent of installed desktop apps, so CI can run the complete suite without skips.
- Introduce Claudex in the README with a setup walkthrough, example prompts, a feedback-loop diagram, and light/dark dashboard screenshots using sample data.

## 1.2.0-internal.1 · 5 December 2026

First packaged Git preview for macOS.

- Shared SQLite workflow with fixed supervisor/executor roles, iterative reviews, reportbacks and per-round explicit bypass.
- Standard-library CLI and a 12-tool local MCP stdio server with workflow resource and operator prompts.
- Bounded autonomous handoffs with deadline/round/stagnation limits and an optional Claude Desktop session bridge.
- Read-only visualizer with thread details, run history, live updates, saved light/dark mode and agent logos.
- Optional macOS visualizer LaunchAgent with login startup and automatic recovery.
- Portable bootstrap, generated per-machine configuration, pinned dependency snapshot, doctor, release audit, workflow checks and CI configuration.
- Operator databases, private handoffs, local evidence and virtual environments excluded before the initial Git commit.
