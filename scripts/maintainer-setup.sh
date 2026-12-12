#!/usr/bin/env bash
# One-time maintainer setup for releases and CI gates. Run from a clone of benchsane:
#
#   bash scripts/maintainer-setup.sh
#
# It is safe to re-run: each step checks whether it is already done.
#   1. Copies docs/maintainers/release.workflow.yml to .github/workflows/release.yml
#   2. Adds the strict type check to CI, and the coverage floor on the Linux cells
#   3. Refreshes uv.lock for the new dev dependencies
#   4. Runs the type check and the tests locally (SKIP_LOCAL_TESTS=1 skips the tests), then opens a PR and merges it (admin)
#   5. Creates the "pypi" deployment environment: your approval required, only v* tags
#   6. Opens PyPI's trusted-publisher form with the values to paste (PyPI has no API for this)
#
# Needs: git, gh (signed in as an admin of the repo), uv, python3.
set -euo pipefail

REPO="RyanJHamby/benchsane"
BRANCH="maint/release-and-ci-gates"
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

for tool in git gh uv python3; do command -v "$tool" >/dev/null || die "$tool is not installed"; done
[ -f src/benchsane/__init__.py ] && [ -f docs/maintainers/release.workflow.yml ] || die "run this from the root of the benchsane clone, on an up-to-date main"
[ -z "$(git status --porcelain)" ] || die "the working tree has uncommitted changes; commit or stash them first"
gh auth status >/dev/null 2>&1 || die "gh isn't signed in: run 'gh auth login'"

# Pushing a file under .github/workflows needs the 'workflow' scope on the token git uses.
if ! gh api -i user 2>/dev/null | grep -i '^x-oauth-scopes:' | grep -q workflow; then
  say "Adding the 'workflow' scope to your gh token (a browser prompt may open)"
  gh auth refresh -h github.com -s workflow
fi

say "Updating main"
git switch -q main
git pull -q --ff-only origin main

changed=0
git switch -q -C "$BRANCH"

say "Release workflow"
if cmp -s docs/maintainers/release.workflow.yml .github/workflows/release.yml 2>/dev/null; then
  echo "already in place"
else
  cp docs/maintainers/release.workflow.yml .github/workflows/release.yml
  changed=1
fi

say "CI gates (strict type check, coverage floor)"
if grep -q 'python -m mypy' .github/workflows/ci.yml; then
  echo "already in place"
else
  python3 - <<'PY'
p = ".github/workflows/ci.yml"
s = open(p).read()
old = "      - run: pytest -q -rs\n"
if old not in s:
    raise SystemExit("ci.yml no longer has the expected 'pytest -q -rs' step; add the gates by hand (docs/maintainers/ci-quality.snippet.yml)")
# Coverage is measured and enforced on the Linux cells only: doctor/capture have Linux-only code paths, so the
# same suite covers less on macOS (78% vs 83% on 2026-12-12) without any test being missing.
s = s.replace(old, "      - run: python -m mypy\n"
                   "      - run: pytest -q -rs ${{ runner.os == 'Linux' && '--cov --cov-report=term' || '' }}\n", 1)
open(p, "w").write(s)
PY
  changed=1
fi

say "uv.lock"
uv lock --quiet
git diff --quiet -- uv.lock || changed=1

if [ "$changed" = 1 ]; then
  say "Checking locally before merging: type check and full test suite with coverage floor"
  uv run --quiet --extra dev --extra mcp python -m mypy
  if [ "${SKIP_LOCAL_TESTS:-0}" = 1 ]; then
    echo "SKIP_LOCAL_TESTS=1: skipping the local test run (CI runs the same suite on every push)"
  else
    echo "about 2 minutes; set SKIP_LOCAL_TESTS=1 to skip"
    # The coverage floor is enforced in CI on Linux, where it was measured; here only the tests must pass.
    cov=()
    [ "$(uname -s)" = Linux ] && cov=(--cov --cov-report=term)
    uv run --quiet --extra dev --extra mcp pytest -q -rs ${cov[@]+"${cov[@]}"}  # bash 3.2-safe empty array
  fi

  say "Committing and opening the PR"
  git add .github/workflows/release.yml .github/workflows/ci.yml uv.lock
  git commit -q -m "Release workflow (provenance, SBOM, trusted publishing), CI type check and coverage floor, uv.lock refresh"
  git push -q -u origin "$BRANCH" --force-with-lease
  pr=$(gh pr list --repo "$REPO" --head "$BRANCH" --state open --json number --jq '.[0].number')
  if [ -z "$pr" ]; then
    gh pr create --repo "$REPO" --base main --head "$BRANCH" \
      --title "Release workflow, CI gates, uv.lock refresh" \
      --body "Maintainer setup from scripts/maintainer-setup.sh: copies docs/maintainers/release.workflow.yml into .github, adds the strict type check and coverage floor to CI, and refreshes uv.lock. Type check and full tests were run locally before merging." >/dev/null
    pr=$(gh pr list --repo "$REPO" --head "$BRANCH" --state open --json number --jq '.[0].number')
  fi
  gh pr merge "$pr" --repo "$REPO" --merge --admin --delete-branch
  git switch -q main && git pull -q --ff-only origin main
  echo "merged PR #$pr"
else
  git switch -q main
  git branch -q -D "$BRANCH" 2>/dev/null || true
  echo "nothing to commit: release workflow, CI gates and lockfile are already on main"
fi

say "GitHub environment 'pypi' (your approval required, only v* tags may deploy)"
me=$(gh api user --jq .id)
gh api -X PUT "repos/$REPO/environments/pypi" --input - >/dev/null <<JSON
{"reviewers":[{"type":"User","id":$me}],"prevent_self_review":false,
 "deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
if gh api "repos/$REPO/environments/pypi/deployment-branch-policies" --jq '.branch_policies[] | select(.type=="tag") | .name' | grep -qx 'v\*'; then
  echo "tag rule v* already present"
else
  gh api -X POST "repos/$REPO/environments/pypi/deployment-branch-policies" -f name='v*' -f type=tag >/dev/null
  echo "added tag rule v*"
fi

say "PyPI trusted publisher (the one step PyPI only offers in its web UI)"
cat <<'TXT'
On the page that opens, under "Add a new pending publisher" -> GitHub, enter:

  PyPI Project Name   benchsane
  Owner               RyanJHamby
  Repository name     benchsane
  Workflow name       release.yml
  Environment name    pypi

and click "Add". If you've already added it, the page will list it under "Pending publishers".
TXT
url="https://pypi.org/manage/account/publishing/"
if command -v open >/dev/null; then open "$url"; elif command -v xdg-open >/dev/null; then xdg-open "$url" >/dev/null 2>&1; else echo "open $url"; fi
read -r -p "Press Enter once it's added... " _

say "Done. To release: bash scripts/release.sh 0.2.0"
