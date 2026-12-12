#!/usr/bin/env bash
# Tag a release, let the release workflow build, attest and publish it, and approve the PyPI step from here.
#
#   bash scripts/release.sh 0.2.0
#
# Checks first: clean main, up to date, version in src/benchsane/__init__.py matches, CHANGELOG has the section,
# the release workflow is on main. Then: signed tag vX.Y.Z, moves the floating v<major> tag for the Action,
# waits for the workflow to reach the "pypi" environment, and approves it (you are the required reviewer).
set -euo pipefail

REPO="RyanJHamby/benchsane"
V="${1:-}"
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

[[ "$V" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "usage: bash scripts/release.sh X.Y.Z"
for tool in git gh python3; do command -v "$tool" >/dev/null || die "$tool is not installed"; done
[ -z "$(git status --porcelain)" ] || die "uncommitted changes"
git switch -q main && git pull -q --ff-only origin main
pkg=$(python3 -c 'import re;print(re.search(r"__version__ = \"(.+?)\"", open("src/benchsane/__init__.py").read()).group(1))')
[ "$pkg" = "$V" ] || die "package version is $pkg, not $V; merge the version bump first"
grep -Eq "^## \[?$V\]?" CHANGELOG.md || die "CHANGELOG.md has no '## $V' section"
[ -f .github/workflows/release.yml ] || die "no .github/workflows/release.yml on main; run scripts/maintainer-setup.sh first"

# Re-running after a failure resumes: if v$V already points at HEAD on origin, skip tagging and follow its newest run.
remote_sha=$(git ls-remote origin "refs/tags/v$V^{}" | cut -f1)
head_sha=$(git rev-parse HEAD)
if [ -n "$remote_sha" ] && [ "$remote_sha" != "$head_sha" ]; then
  die "tag v$V already exists on origin at ${remote_sha:0:7}, not at main (${head_sha:0:7}); delete it first: git push origin :refs/tags/v$V && git tag -d v$V"
fi

if [ -z "$remote_sha" ]; then
  say "Signed tag v$V"
  git tag -s "v$V" -m "benchsane $V"
  git push -q origin "v$V"
  major="v${V%%.*}"
  git tag -f -s "$major" -m "$major -> $V" "v$V^{}"
  git push -q -f origin "$major"
  echo "pushed v$V and moved $major"
else
  say "Tag v$V is already on origin at main; resuming its release run"
fi

say "Waiting for the release workflow to reach the pypi approval (build + attest take a few minutes)"
run=""
for _ in $(seq 60); do
  run=$(gh api "repos/$REPO/actions/workflows/release.yml/runs?event=push&per_page=20" \
        --jq ".workflow_runs[] | select(.head_branch==\"v$V\" and .head_sha==\"$head_sha\") | .id" | head -1)
  [ -n "$run" ] && break; sleep 10
done
[ -n "$run" ] || die "no release workflow run appeared for v$V; check the Actions tab"
echo "run: https://github.com/$REPO/actions/runs/$run"
env_id=""
for _ in $(seq 90); do
  status=$(gh api "repos/$REPO/actions/runs/$run" --jq .status)
  if [ "$status" = completed ]; then
    concl=$(gh api "repos/$REPO/actions/runs/$run" --jq .conclusion)
    [ "$concl" = success ] && { say "Already released: https://pypi.org/project/benchsane/$V/"; exit 0; }
    die "the run finished before reaching the pypi step: $concl (logs: gh run view $run --repo $REPO --log-failed)"
  fi
  env_id=$(gh api "repos/$REPO/actions/runs/$run/pending_deployments" --jq '.[] | select(.environment.name=="pypi") | .environment.id')
  [ -n "$env_id" ] && break; sleep 10
done
[ -n "$env_id" ] || die "timed out waiting for the pypi approval; approve it in the Actions tab"

read -r -p "Build and attestations passed. Publish benchsane $V to PyPI now? [y/N] " ok
[ "$ok" = y ] || [ "$ok" = Y ] || die "not approved; the run stays waiting (approve later in the Actions tab or re-run this step)"
gh api -X POST "repos/$REPO/actions/runs/$run/pending_deployments" \
  -F "environment_ids[]=$env_id" -f state=approved -f comment="release $V" >/dev/null
echo "approved; publishing"
gh run watch "$run" --repo "$REPO" --exit-status && say "Released: https://pypi.org/project/benchsane/$V/"
