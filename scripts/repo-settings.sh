#!/usr/bin/env bash
# One-time GitHub repository settings for a public, well-vetted CI tool, done through the API so there
# are no UI steps. Safe to re-run: every call sets a state rather than toggling it.
#
#   bash scripts/repo-settings.sh
#
# Turns on: Discussions, private vulnerability reporting, Dependabot security updates, secret scanning
# with push protection, CodeQL default setup (Python and Actions); creates the issue labels the templates
# and triage use. Needs: gh, signed in as an admin of the repo.
set -euo pipefail

REPO="RyanJHamby/benchsane"
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
try() { "$@" >/dev/null 2>&1 && echo "ok" || echo "skipped (not available on this plan or already set)"; }
command -v gh >/dev/null || { echo "gh is not installed" >&2; exit 1; }

say "Discussions"
try gh api -X PATCH "repos/$REPO" -F has_discussions=true

say "Private vulnerability reporting (SECURITY.md points here)"
try gh api -X PUT "repos/$REPO/private-vulnerability-reporting"

say "Dependabot security updates"
try gh api -X PUT "repos/$REPO/automated-security-fixes"

say "Secret scanning and push protection"
try gh api -X PATCH "repos/$REPO" --input - <<'JSON'
{"security_and_analysis":{"secret_scanning":{"status":"enabled"},"secret_scanning_push_protection":{"status":"enabled"}}}
JSON

say "CodeQL default setup (Python, GitHub Actions)"
try gh api -X PATCH "repos/$REPO/code-scanning/default-setup" --input - <<'JSON'
{"state":"configured","languages":["python","actions"],"query_suite":"default"}
JSON

say "Labels"
while IFS='|' read -r name color desc; do
  if gh api "repos/$REPO/labels/$(printf %s "$name" | sed 's/ /%20/g')" >/dev/null 2>&1; then
    gh api -X PATCH "repos/$REPO/labels/$(printf %s "$name" | sed 's/ /%20/g')" -f color="$color" -f description="$desc" >/dev/null
  else
    gh api -X POST "repos/$REPO/labels" -f name="$name" -f color="$color" -f description="$desc" >/dev/null
  fi
  echo "  $name"
done <<'LABELS'
bug|d73a4a|Something doesn't work as documented
verdict|b60205|Suspected false alarm or missed regression
enhancement|a2eeef|New format, CI system, platform or check
card|0e8a16|Knowledge-base card correction
good first issue|7057ff|Small, well-scoped, a good way in
help wanted|008672|Contributions welcome
platform|fbca04|Hardware, OS or CI-system specific
docs|0075ca|Documentation
LABELS

say "Done. Two settings have no API: the social preview image (Settings > General) and the OpenSSF Best Practices badge (bestpractices.dev form)."
