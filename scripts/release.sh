#!/usr/bin/env bash
# Tag a release, let the release workflow build, attest and publish it, and approve the PyPI step from here.
#
#   bash scripts/release.sh 0.3.0            # a release
#   bash scripts/release.sh 0.3.1rc1         # a release candidate: PyPI pre-release, GitHub pre-release, floating tags untouched
#   bash scripts/release.sh --point 0.2.0    # roll the floating Action tags (v0, v0.2) back or forward to an existing release
#
# Checks first: clean main, up to date, version in src/benchsane/__init__.py matches, CHANGELOG has the section,
# the release workflow is on main, and every check on main's HEAD passed (SKIP_CI_CHECK=1 skips that).
# Then: signed tag vX.Y.Z, waits for the workflow to reach the "pypi" environment, approves it (you are the
# required reviewer), and only after PyPI and the GitHub release succeed moves the floating v<major> and
# v<major>.<minor> tags that Action users pin to. A failed release never reaches @v0 users.
set -euo pipefail

REPO="RyanJHamby/benchsane"
V="${1:-}"
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

for tool in git gh python3; do command -v "$tool" >/dev/null || die "$tool is not installed"; done

# Move v<major> and v<major>.<minor> to the release tag v$1 (signed, force-pushed).
point_floating() {
  local v="$1" major="v${1%%.*}" minor
  minor="v$(echo "$1" | cut -d. -f1-2)"
  git fetch -q origin "refs/tags/v$v:refs/tags/v$v"
  for t in "$major" "$minor"; do
    git tag -f -s "$t" -m "$t -> $v" "v$v^{}"
    git push -q -f origin "$t"
  done
  echo "floating tags $major and $minor now point at v$v"
}

if [ "$V" = "--point" ]; then
  [[ "${2:-}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "usage: bash scripts/release.sh --point X.Y.Z"
  point_floating "$2"; exit 0
fi
[[ "$V" =~ ^[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?$ ]] || die "usage: bash scripts/release.sh X.Y.Z (or X.Y.ZrcN)"
pre=0; [[ "$V" =~ (a|b|rc)[0-9]+$ ]] && pre=1
finish() {
  if [ "$pre" = 1 ]; then
    say "Released pre-release $V: pip install --pre benchsane==$V. Floating tags unchanged."
  else
    point_floating "$V"
    say "Released: https://pypi.org/project/benchsane/$V/"
  fi
}
[ -z "$(git status --porcelain)" ] || die "uncommitted changes"
git switch -q main && git pull -q --ff-only origin main
pkg=$(python3 -c 'import re;print(re.search(r"__version__ = \"(.+?)\"", open("src/benchsane/__init__.py").read()).group(1))')
[ "$pkg" = "$V" ] || die "package version is $pkg, not $V; merge the version bump first"
grep -Eq "^## \[?$V\]?" CHANGELOG.md || die "CHANGELOG.md has no '## $V' section"
[ -f .github/workflows/release.yml ] || die "no .github/workflows/release.yml on main; run scripts/maintainer-setup.sh first"
# Look at the tag before the CI gate: once v$V is on origin at HEAD the gate has already passed, and the release run's
# own waiting pypi job would count as an unfinished check. Re-running then resumes that run.
remote_sha=$(git ls-remote origin "refs/tags/v$V^{}" | cut -f1)
head_sha=$(git rev-parse HEAD)
if [ -n "$remote_sha" ] && [ "$remote_sha" != "$head_sha" ]; then
  if gh api "repos/$REPO/releases/tags/v$V" --jq .html_url 2>/dev/null; then
    die "benchsane $V is already released, from ${remote_sha:0:7}. Leave its tag alone; to release what's on main now, bump the version."
  fi
  die "tag v$V already exists on origin at ${remote_sha:0:7}, not at main (${head_sha:0:7}), and has no GitHub release. If $V isn't on PyPI either, delete the tag and re-run: git push origin :refs/tags/v$V && git tag -d v$V"
fi
if [ -z "$remote_sha" ] && [ "${SKIP_CI_CHECK:-0}" != 1 ]; then
  # Every page: scheduled workflows add check runs to HEAD daily, and CI's own can fall off the first page.
  checks=$(gh api --paginate "repos/$REPO/commits/$head_sha/check-runs?per_page=100" \
           --jq '.check_runs[] | "\(.name): \(.status)/\(.conclusion)"')
  grep -q '^test (' <<< "$checks" || die "CI hasn't started on main's HEAD yet; wait a minute and re-run"
  bad=$(grep -Ev ': completed/(success|skipped|neutral)$' <<< "$checks" || true)
  [ -z "$bad" ] || die "checks on main's HEAD aren't all green (wait, or SKIP_CI_CHECK=1):
$bad"
fi

if [ -z "$remote_sha" ]; then
  say "Signed tag v$V"
  git tag -s "v$V" -m "benchsane $V"
  git push -q origin "v$V"
  echo "pushed v$V (floating tags move after the release succeeds)"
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
    [ "$concl" = success ] && { finish; exit 0; }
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
gh run watch "$run" --repo "$REPO" --exit-status
finish
