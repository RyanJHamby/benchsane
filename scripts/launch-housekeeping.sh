#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Launch-week tidy-up of the public repository, done through the API. Safe to re-run.
#
#   bash scripts/launch-housekeeping.sh            # show what it would do
#   bash scripts/launch-housekeeping.sh --apply    # do it
#
# 1. Deletes remote branches whose pull request was merged at the branch's current commit, and turns on
#    "delete branch on merge". Branches with an open PR, or with commits after the merge, are kept.
# 2. Turns on Dependabot alerts and security updates.
# 3. Points the homepage field at the docs instead of PyPI.
# 4. Pauses the agent workflows (agent-dispatch, agent-exec, improve) for launch week, so a public comment
#    can't start an agent run. Re-enable with:  bash scripts/launch-housekeeping.sh --resume-agents
# 5. Closes internal agent-spec issues (labels hold, needs-human, standard-gap, audit) as "not planned".
#    They stay searchable and can be reopened. No comment is posted.
# Needs: gh, signed in as an admin of the repo.
set -euo pipefail

REPO="RyanJHamby/benchsane"
AGENT_WORKFLOWS="agent-dispatch.yml agent-exec.yml improve.yml"
INTERNAL_LABELS="hold needs-human standard-gap audit"
MODE="${1:-dry-run}"
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
run() { if [ "$MODE" = --apply ]; then "$@" >/dev/null && echo "  done" || echo "  FAILED: $*"; else echo "  would run: $*"; fi; }
command -v gh >/dev/null || { echo "gh is not installed" >&2; exit 1; }

if [ "$MODE" = --resume-agents ]; then
  for w in $AGENT_WORKFLOWS; do gh api -X PUT "repos/$REPO/actions/workflows/$w/enable" && echo "enabled $w"; done
  exit 0
fi
[ "$MODE" = --apply ] || [ "$MODE" = dry-run ] || { echo "usage: $0 [--apply | --resume-agents]" >&2; exit 2; }
[ "$MODE" = dry-run ] && echo "Dry run. Nothing changes until you pass --apply."

say "Merged branches"
page=1
while :; do
  names=$(gh api "repos/$REPO/branches?per_page=100&page=$page" --jq '.[] | select(.name != "main") | .name + " " + .commit.sha')
  [ -n "$names" ] || break
  while read -r branch sha; do
    open=$(gh api "repos/$REPO/pulls?state=open&head=RyanJHamby:$branch" --jq length)
    merged_at_tip=$(gh api "repos/$REPO/pulls?state=closed&head=RyanJHamby:$branch&per_page=100" \
      --jq "[.[] | select(.merged_at != null and .head.sha == \"$sha\")] | length")
    if [ "$open" = 0 ] && [ "$merged_at_tip" != 0 ]; then
      echo "- $branch (merged at $sha)"
      run gh api -X DELETE "repos/$REPO/git/refs/heads/$branch"
    fi
  done <<< "$names"
  page=$((page + 1))
done
echo "- delete branch on merge"
run gh api -X PATCH "repos/$REPO" -F delete_branch_on_merge=true

say "Dependabot alerts and security updates"
run gh api -X PUT "repos/$REPO/vulnerability-alerts"
run gh api -X PUT "repos/$REPO/automated-security-fixes"

say "Homepage"
run gh api -X PATCH "repos/$REPO" -f homepage="https://github.com/$REPO/tree/main/docs"

say "Pause agent workflows for launch week"
for w in $AGENT_WORKFLOWS; do
  echo "- $w"
  run gh api -X PUT "repos/$REPO/actions/workflows/$w/disable"
done

say "Close internal agent-spec issues"
for label in $INTERNAL_LABELS; do
  for n in $(gh api "repos/$REPO/issues?state=open&labels=$label&per_page=100" --jq '.[] | select(.pull_request == null) | .number'); do
    echo "- #$n ($label): $(gh api "repos/$REPO/issues/$n" --jq .title)"
    run gh api -X PATCH "repos/$REPO/issues/$n" -f state=closed -f state_reason=not_planned
  done
done

say "Done"
[ "$MODE" = dry-run ] && echo "Re-run with --apply to make these changes."
exit 0
