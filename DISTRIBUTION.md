# Installation, updates, and releases

ClaudeCodexLoop is available from the public [namipsg/claudecodexloop](https://github.com/namipsg/claudecodexloop) repository. The supported setup is macOS with Git and Python 3.11+. For a first installation, follow [INSTALL.md](INSTALL.md) to choose Desktop, terminal CLI, or mixed agent clients. All three use the same ClaudeCodexLoop installation. See [third-party notices and licensing status](THIRD_PARTY_NOTICES.md) for asset attribution and project licensing information.

## Install from Git

```sh
git clone https://github.com/namipsg/claudecodexloop.git
cd claudecodexloop
python3 -B scripts/bootstrap.py
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
```

No repository invitation is needed. Use a newer interpreter such as `python3.12` for bootstrap if your `python3` is older than 3.11. Doctor should return `"ok": true`. Continue with [global agent registration](MCP.md), or try the [CLI-only walkthrough](TESTING.md#cli-only-feedback-loop) before connecting agents.

The clone contains program source, not a shared task archive. On macOS, bootstrap uses `~/Library/Application Support/Intercom/` for state by default. To choose another location, pass `--state-dir /absolute/local/state-directory`. Generated configuration is in ignored `local/installation.json` and `local/env.sh`. Keep the clone in its installed location because registrations, the virtual environment, and any login service contain absolute paths.

## Update an existing installation

Stop active autonomous runs, let agent turns finish, and disconnect the running Intercom MCP clients. If installed, stop the background dashboard with `intercom visualizer-service uninstall`. Back up your state directory while no database writers are active.

From the existing clone, the following preserves its configured state directory:

```sh
source local/env.sh
git pull --ff-only
"$INTERCOM_PYTHON" -B scripts/bootstrap.py --state-dir "$(dirname "$INTERCOM_DB")"
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/doctor.py
```

Keep local source edits intact if Git refuses a fast-forward; resolve them before continuing. To use a particular release, fetch tags and check out the chosen tag instead of pulling `main`. Existing version/tag names are retained; the `-internal.1` suffix on the first tag records its original preview version.

Reconnect both clients after a successful update. If you previously used background startup, reinstall it with `intercom visualizer-service install`. If you enabled Desktop hooks, compare the current instructions in [AUTONOMY.md](AUTONOMY.md) and reopen the Claude Code session. Updating source does not install hooks or activate tasks.

## Move the installation

1. Stop autonomous runs and wait for agent turns. Disconnect Intercom in both clients.
2. Uninstall the visualizer service from the **old** clone before moving it.
3. Move or clone the source to the new location. Delete the moved `.venv-mcp` directory if present; virtual environments contain paths from their original location.
4. Run bootstrap at the new location with the **existing state directory** passed explicitly through `--state-dir`.
5. Update both global MCP entries and the installation paths in the appended agent guidance using the newly generated files. Follow [MCP.md](MCP.md).
6. Reconnect both clients and reinstall the visualizer service if wanted. If you had enabled Desktop bridge hooks, remove the old Intercom handlers and install the new ones as described in [AUTONOMY.md](AUTONOMY.md).

## Remove the installation

Stop active runs and wait for agent turns first. Run `intercom visualizer-service uninstall` if you installed login startup. Remove only the `intercom` MCP entry from each client's global settings and the appended Intercom agent guidance. If you enabled Desktop hooks, remove only this installation's Intercom handlers as described in [AUTONOMY.md](AUTONOMY.md).

Reconnect or close the clients before deleting the clone. Retain the state directory if you want to keep the notes and reports; deleting source does not delete the default state directory. A custom state directory inside the clone must be moved out before deleting the clone if you want to preserve it.

## Maintainer release checks

Run from the clone root after bootstrap. Review and stage the intended source changes first so the release audit matches Git's index:

```sh
source local/env.sh
git status --short
git ls-files
"$INTERCOM_PYTHON" -B scripts/check_release.py
```

The tracked set must exclude `.venv-mcp`, `local/`, task databases and their sidecars, handoffs, transcripts, logs, local verification records, generated evidence, and credentials. `.gitignore` protects the normal paths; `scripts/check_release.py` also audits tracked content because ignore rules do not remove files already tracked. Only reviewed documentation images using sample data should be committed.

Before a new tag, update the version and changelog, commit the reviewed source, and require CI to pass for that exact commit. Use a new, unused tag rather than moving an existing distributed tag. For example, replace `vX.Y.Z` below with the selected version:

```sh
release_tag=vX.Y.Z
git tag -a "$release_tag" -m "ClaudeCodexLoop $release_tag"
git push origin main
git push origin "$release_tag"
```

Validate a fresh clone in a different path, including a path with spaces. Bootstrap with fresh state, run doctor and the full zero-skips suite, connect both MCP identities to a disposable database, and confirm the web assets are available. Verify that installation/tests did not alter global agent settings or enable hooks/services. Live authenticated agent checks are separate from fixture tests; use [TESTING.md](TESTING.md).

The [release workflow](https://github.com/namipsg/claudecodexloop/actions/workflows/tests.yml) runs on macOS with Python 3.11 and 3.12. A local pass alone is not evidence that a remote CI run succeeded.

## Optional offline Git bundle

A maintainer can export the tracked repository history for an offline installation:

```sh
git bundle create /absolute/distribution/path/claudecodexloop.bundle --all
git bundle verify /absolute/distribution/path/claudecodexloop.bundle
```

The recipient can then install it like a clone:

```sh
git clone /absolute/path/to/claudecodexloop.bundle claudecodexloop
cd claudecodexloop
python3 -B scripts/bootstrap.py
```

A bundle includes the full tracked history, so audit it before sharing. It excludes ignored local state, and it does not bundle Python dependencies; bootstrap still needs package access unless those dependencies are supplied separately.
