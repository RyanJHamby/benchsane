#!/usr/bin/env bash
# Copy the reviewed workflow files from docs/maintainers/ into .github/ and merge them. Agents can't
# edit .github/, so they change the copy in docs/maintainers/ in a normal PR; once that PR is merged, run:
#
#   bash scripts/sync-github.sh
#
# Safe to re-run: if .github already matches, it does nothing. It opens a PR and merges it (admin).
# Needs: git, gh (signed in as an admin of the repo, with the 'workflow' scope).
set -euo pipefail

REPO="RyanJHamby/benchsane"
BRANCH="maint/sync-github"
# source in docs/maintainers  ->  destination in .github
PAIRS=(
  "docs/maintainers/release.workflow.yml:.github/workflows/release.yml"
  "docs/maintainers/selfbench.workflow.yml:.github/workflows/selfbench.yml"
  "docs/maintainers/scorecard.workflow.yml:.github/workflows/scorecard.yml"
  "docs/maintainers/zizmor.workflow.yml:.github/workflows/zizmor.yml"
  "docs/maintainers/ci.workflow.yml:.github/workflows/ci.yml"
  "docs/maintainers/ledger.workflow.yml:.github/workflows/ledger.yml"
  "docs/maintainers/replay.workflow.yml:.github/workflows/replay.yml"
  "docs/calibration/calibrate.workflow.yml:.github/workflows/calibrate.yml"
  "docs/maintainers/ISSUE_TEMPLATE/bug-report.yml:.github/ISSUE_TEMPLATE/bug-report.yml"
  "docs/maintainers/ISSUE_TEMPLATE/false-alarm.yml:.github/ISSUE_TEMPLATE/false-alarm.yml"
  "docs/maintainers/ISSUE_TEMPLATE/feature.yml:.github/ISSUE_TEMPLATE/feature.yml"
  "docs/maintainers/ISSUE_TEMPLATE/config.yml:.github/ISSUE_TEMPLATE/config.yml"
  "docs/maintainers/pull_request_template.md:.github/pull_request_template.md"
)
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

for tool in git gh; do command -v "$tool" >/dev/null || die "$tool is not installed"; done
[ -f src/benchsane/__init__.py ] || die "run this from the root of the benchsane clone"
[ -z "$(git status --porcelain)" ] || die "the working tree has uncommitted changes; commit or stash them first"
gh auth status >/dev/null 2>&1 || die "gh isn't signed in: run 'gh auth login'"
if ! gh api -i user 2>/dev/null | grep -i '^x-oauth-scopes:' | grep -q workflow; then
  say "Adding the 'workflow' scope to your gh token (a browser prompt may open)"
  gh auth refresh -h github.com -s workflow
fi

say "Updating main"
self_before="$(git hash-object "$0")"
git switch -q main
git pull -q --ff-only origin main
# bash has already read PAIRS from the old copy of this script; if the pull changed it, run the new copy instead.
if [ -z "${SYNC_GITHUB_REEXEC:-}" ] && [ "$(git hash-object "$0")" != "$self_before" ]; then
  say "This script changed on main; re-running the updated copy"
  SYNC_GITHUB_REEXEC=1 exec bash "$0" "$@"
fi
git switch -q -C "$BRANCH"

changed=()
for pair in "${PAIRS[@]}"; do
  src="${pair%%:*}"; dst="${pair#*:}"
  [ -f "$src" ] || die "$src is missing"
  if cmp -s "$src" "$dst" 2>/dev/null; then
    echo "up to date: $dst"
  else
    mkdir -p "$(dirname "$dst")"; cp "$src" "$dst"; git add "$dst"; changed+=("$dst"); echo "updated:    $dst"
  fi
done

if [ "${#changed[@]}" = 0 ]; then
  git switch -q main; git branch -q -D "$BRANCH"
  say "Nothing to do: .github already matches docs/maintainers"
  exit 0
fi

say "Committing and opening the PR"
git commit -q -m "Sync .github from docs/maintainers (${changed[*]})"
git push -q -u origin "$BRANCH" --force-with-lease
pr=$(gh pr list --repo "$REPO" --head "$BRANCH" --state open --json number --jq '.[0].number')
if [ -z "$pr" ]; then
  body="$(mktemp)"
  {
    echo "## Summary"
    echo "Applies reviewed workflow and template changes to \`.github/\`, copied byte for byte by \`scripts/sync-github.sh\`."
    echo; echo "## Motivation"
    echo "Agents can't edit \`.github/\`, so these files are reviewed in their own PRs under \`docs/\` first. This PR adds nothing beyond those reviewed copies."
    echo; echo "## What changed"
    for pair in "${PAIRS[@]}"; do
      dst="${pair#*:}"
      for c in "${changed[@]}"; do
        if [ "$c" = "$dst" ]; then
          echo "- \`$dst\` ← \`${pair%%:*}\` (last changed in $(git log -1 --format='%h %s' -- "${pair%%:*}"))"
        fi
      done
    done
    echo; echo "## Test evidence"
    echo "- Each destination is a byte copy of its source (\`cp\`); files already identical (\`cmp\`) are left out."
    echo "- The source files' own PRs carry their tests."
    echo; echo "## Risk"
    echo "Tier 3 (CI and release configuration), limited to what the source PRs reviewed. Workflows take effect on their next trigger."
    echo; echo "## Follow-ups"
    echo "None."
  } > "$body"
  gh pr create --repo "$REPO" --base main --head "$BRANCH" \
    --title "Sync .github from docs/maintainers" \
    --body-file "$body" >/dev/null
  pr=$(gh pr list --repo "$REPO" --head "$BRANCH" --state open --json number --jq '.[0].number')
fi
gh pr merge "$pr" --repo "$REPO" --merge --admin --delete-branch
git switch -q main && git pull -q --ff-only origin main
say "Merged PR #$pr. The next release uses the new workflow."
