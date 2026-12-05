# Internal Git distribution

This release is prepared for the operator's trusted testers on macOS. The repository has no public-source license selection. Keep the chosen remote private and share it only with the intended tester group. Third-party notices and the font license travel with the source.

## Release from a reviewed commit

Run from the clone root, after bootstrap:

```sh
source local/env.sh
"$INTERCOM_PYTHON" -B scripts/check_release.py

git status --short
git ls-files
# Commit only the reviewed source and tag the release.
git tag v1.2.0-internal.1
```

The tracked set must exclude `.venv-mcp`, `local/`, task databases and their sidecars, handoffs, transcripts, logs, local verification records, generated evidence and credentials. `.gitignore` protects the normal paths; `scripts/check_release.py` audits tracked content as well, because ignore rules do not remove files already tracked.

The maintainer must review any newly added file before committing it. Keep production tasks and agent settings outside the repository. Git syncs program changes, not Intercom state.

## Private remote

When the operator supplies the intended private remote:

```sh
git remote add origin <private-repository-url>
git push -u origin main
git push origin v1.2.0-internal.1
```

Remote visibility and tester access are configured in the hosting service. The preparation step does not create a hosting account or publish a repository.

## Git bundle

A bundle can be shared internally without choosing a hosting provider:

```sh
git bundle create /absolute/distribution/path/Intercom-v1.2.0-internal.1.bundle --all
git bundle verify /absolute/distribution/path/Intercom-v1.2.0-internal.1.bundle
```

Tester:

```sh
git clone /absolute/path/Intercom-v1.2.0-internal.1.bundle Intercom
cd Intercom
git checkout v1.2.0-internal.1
python3 -B scripts/bootstrap.py
```

Treat the bundle as the complete tracked repository history. A clean initial history is used for this release; operator files were excluded before the first commit. A source change after tag creation needs a new reviewed release tag rather than silently moving the distributed tag.

## Acceptance before sharing

Validate a fresh clone in a different path, including a path with spaces. Bootstrap with a fresh state directory, run doctor and the full no-skips suite, connect both MCP identities to a disposable database, and confirm the web assets are available. Confirm that installing/running tests did not alter global agent settings or enable hooks/services. Live authenticated agent checks are separate from fixture tests and are documented in TESTING.md.

CI is prepared for macOS/Python 3.11 and 3.12. Its status is only known after the workflow actually runs on the chosen host; local release checks do not claim a remote CI pass.
