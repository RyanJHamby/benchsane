# Releasing

Everything runs from a clean clone of `main` on a machine with `gh` signed in and a signing key for tags.

## A normal release

1. Bump the version in `src/benchsane/__init__.py`. `tests/test_distribution.py` lists every other file that pins it (server.json, the Claude Code plugin, CITATION.cff, README, docs/CI.md, the `ci/` templates) and fails until they all match.
2. Move the `Unreleased` entries in CHANGELOG.md under `## X.Y.Z - YYYY-MM-DD`.
3. Merge, wait for CI on `main`, then run `bash scripts/release.sh X.Y.Z`.

Before tagging, run the readiness gate locally on a fresh build: `python3 -m build && bash scripts/readiness.sh dist/*.whl`. The release workflow runs the same script on the built wheel before anything is uploaded, and refuses to publish if a check fails. Its report (`readiness-prerelease.json`: commit, versions, each check with its evidence) is attached to the GitHub release. After publishing, the workflow's `published` job runs `scripts/readiness.sh --published X.Y.Z` against PyPI, the tag, pip, uvx and the Action's clone line, so a broken install path shows up within minutes.

The script refuses to tag a commit whose checks haven't all passed. It pushes a signed tag, approves the `pypi` deployment, and follows the run. PyPI, the GitHub release, the provenance and the SBOM attestations all come from the one workflow run. Only after it succeeds does the script move the floating Action tags `v<major>` and `v<major>.<minor>`.

After it finishes: tick "Publish this Action to the GitHub Marketplace" on the release page (there's no API for it), then run `bash scripts/distribute.sh all` to update topics, the MCP Registry entry and the GitLab component.

## Release candidates

`bash scripts/release.sh 0.4.0rc1` publishes a PyPI pre-release (pip and uv skip it unless asked) and a GitHub pre-release, and leaves the floating tags alone. People can try it with `uvx benchsane@0.4.0rc1` or `uses: RyanJHamby/benchsane@v0.4.0rc1`. Use one before any release that changes verdicts, exit codes or the Action's inputs.

## When a release is bad

1. Move Action users back first: `bash scripts/release.sh --point X.Y.Z`, naming the last good release. That re-points `v<major>` and that release's `v<major>.<minor>`. If the bad release opened a new minor line (say 0.3.0 after 0.2.0), `v0` moves back, but `v0.3` has nowhere earlier to go and stays until the patch.
2. Yank the PyPI release on its web page (Manage, Options, Yank). There's no API for it. Yanked versions stay installable by exact pin, so nobody's lock file breaks, but `pip install benchsane` skips them.
3. Fix on `main`, add a CHANGELOG entry under "Fixed", and release the patch, X.Y.(Z+1). The floating tags move forward to it.
4. Edit the bad GitHub release's notes to point at the patch. Don't delete tags: people may pin them by SHA.

## Hotfix checklist for launch week

- Run `bash scripts/metrics.sh` daily to record stars, downloads, traffic and dependents in `~/.config/benchsane/metrics.csv`.
- Incoming reports get `verdict` (false alarms and missed regressions), `bug` or `enhancement` from the issue templates. A false alarm or a crash on a supported platform gets a patch release; everything else waits for the next minor.
- A patch release is the normal flow above with a patch version. It needs green CI and nothing else.

## Workflow files

Agents can't edit `.github/`. Reviewed workflow files live in `docs/maintainers/` and `docs/calibration/`, and `bash scripts/sync-github.sh` copies them into `.github/` through a PR that it merges. Run it after any PR that changes one of them.
