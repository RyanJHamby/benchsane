#!/usr/bin/env bash
# Adoption snapshot for launch day and after. Read-only; prints one block and appends a CSV row.
#
#   bash scripts/metrics.sh              # print, and append to ~/.config/benchsane/metrics.csv
#
# Sources: GitHub API (stars, forks, watchers, open issues, 14-day views/clones, top referrers, release
# downloads), pypistats.org (PyPI downloads, last day/week/month), GitHub code search (workflows that use
# the Action) and the MCP Registry. Marketplace install counts have no API; the dependents page is scraped.
# Needs: gh (signed in; traffic needs push access), curl, python3.
set -euo pipefail

REPO="RyanJHamby/benchsane"
OUT="${BENCHSANE_METRICS_CSV:-$HOME/.config/benchsane/metrics.csv}"
mkdir -p "$(dirname "$OUT")"

repo=$(gh api "repos/$REPO" --jq '[.stargazers_count, .forks_count, .subscribers_count, .open_issues_count] | @tsv')
read -r stars forks watchers issues <<<"$repo"
views=$(gh api "repos/$REPO/traffic/views" --jq '"\(.count) views, \(.uniques) unique"' 2>/dev/null || echo "n/a")
clones=$(gh api "repos/$REPO/traffic/clones" --jq '"\(.count) clones, \(.uniques) unique"' 2>/dev/null || echo "n/a")
referrers=$(gh api "repos/$REPO/traffic/popular/referrers" --jq '.[:5] | map("\(.referrer) \(.count)") | join(", ")' 2>/dev/null || echo "n/a")
release_dl=$(gh api "repos/$REPO/releases?per_page=100" --jq '[.[].assets[].download_count] | add // 0')
pypi=$({ curl -fsS "https://pypistats.org/api/packages/benchsane/recent" 2>/dev/null || true; } \
  | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)["data"]; print(d["last_day"], d["last_week"], d["last_month"])
except Exception:
    print("n/a n/a n/a")')
read -r pypi_day pypi_week pypi_month <<<"$pypi"
workflows=$(gh api -X GET search/code -f q='"RyanJHamby/benchsane@" path:.github/workflows' --jq .total_count 2>/dev/null || echo "n/a")
dependents=$({ curl -fsS "https://github.com/$REPO/network/dependents" 2>/dev/null || true; } \
  | python3 -c 'import re,sys; m=re.search(r"([\d,]+)\s+Repositories", sys.stdin.read()); print(m.group(1).replace(",","") if m else "n/a")')
mcp=$({ curl -fsS "https://registry.modelcontextprotocol.io/v0/servers?search=benchsane" 2>/dev/null || true; } \
  | python3 -c '
import json, sys
try:
    print("listed" if json.load(sys.stdin).get("servers") else "not listed")
except Exception:
    print("n/a")')

cat <<EOF
benchsane metrics, $(date -u +%Y-%m-%dT%H:%MZ)
  GitHub      $stars stars, $forks forks, $watchers watchers, $issues open issues/PRs
  Traffic     $views; $clones (14 days)
  Referrers   $referrers
  PyPI        $pypi_day yesterday, $pypi_week last 7 days, $pypi_month last 30 days
  Action      $workflows workflow files reference RyanJHamby/benchsane@ (code search, default branches)
  Dependents  $dependents repositories (GitHub dependency graph)
  Releases    $release_dl asset downloads
  MCP         $mcp in the official registry
EOF

[ -f "$OUT" ] || echo "time,stars,forks,watchers,issues,pypi_day,pypi_week,pypi_month,workflows,dependents" > "$OUT"
echo "$(date -u +%Y-%m-%dT%H:%MZ),$stars,$forks,$watchers,$issues,$pypi_day,$pypi_week,$pypi_month,$workflows,$dependents" >> "$OUT"
echo "  (appended to $OUT)"
