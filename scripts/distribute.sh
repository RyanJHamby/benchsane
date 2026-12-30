#!/usr/bin/env bash
# Put benchsane where people and agents look for it. Run from a clean clone of benchsane, on main:
#
#   bash scripts/distribute.sh metadata       # GitHub description, topics and homepage (search ranking)
#   bash scripts/distribute.sh mcp-registry   # official MCP Registry (PulseMCP and others mirror it)
#   bash scripts/distribute.sh gitlab         # GitLab CI/CD Catalog component at gitlab.com/$GITLAB_NAMESPACE/benchsane
#   bash scripts/distribute.sh pages          # docs site at ryanjhamby.github.io/benchsane (GitHub Pages from main:/docs)
#   bash scripts/distribute.sh all
#
# Each step is safe to re-run. Needs: gh (all), an openssl with Ed25519 and mcp-publisher (mcp-registry), glab (gitlab).
set -euo pipefail

REPO="RyanJHamby/benchsane"
DOMAIN="ryanjhamby.dev"                     # server.json's name is dev.ryanjhamby/benchsane
# Exact case: glab takes any other spelling of your username for a group, and fails to find it.
GITLAB_NAMESPACE="${GITLAB_NAMESPACE:-RyanJHamby}"
KEY_DIR="${BENCHSANE_KEY_DIR:-$HOME/.config/benchsane}"
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null || die "$1 is not installed${2:+ ($2)}"; }

[ -f src/benchsane/__init__.py ] && [ -f server.json ] || die "run this from the root of the benchsane clone"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' src/benchsane/__init__.py)"
[ -n "$VERSION" ] || die "couldn't read the version from src/benchsane/__init__.py"

metadata() {
  need gh
  say "GitHub repository description, homepage and topics"
  local home="https://pypi.org/project/benchsane/"
  gh api "repos/$REPO/pages" >/dev/null 2>&1 && home="https://ryanjhamby.github.io/benchsane/"
  gh api -X PATCH "repos/$REPO" \
    -f description="Benchmark regressions in CI you can trust: runs the PR and its base interleaved on one runner, with a measured false-alarm rate. Reads github-action-benchmark formats; GitLab, Jenkins, air-gapped; Skill + MCP for agents." \
    -f homepage="$home" >/dev/null
  gh api -X PUT "repos/$REPO/topics" --input - >/dev/null <<'JSON'
{"names":["benchmark","benchmarking","performance","performance-regression","regression-testing",
 "continuous-benchmarking","github-actions","ci","statistics","python","cli","gitlab-ci","jenkins",
 "mcp","mcp-server","claude-code","agent-skills","ai-agents","github-action-benchmark","hyperfine"]}
JSON
  gh api "repos/$REPO" --jq '"description: \(.description)\ntopics: \(.topics | join(", "))"'
}

# An openssl that can make Ed25519 keys: LibreSSL before 3.7 (macOS's own) can't, so try Homebrew's too.
ed25519_openssl() {
  local c
  for c in openssl /opt/homebrew/opt/openssl@3/bin/openssl /usr/local/opt/openssl@3/bin/openssl; do
    "$c" genpkey -algorithm Ed25519 >/dev/null 2>&1 && { echo "$c"; return; }
  done
  return 1
}

mcp_registry() {
  local ssl
  ssl="$(ed25519_openssl)" || die "no openssl here can make Ed25519 keys (brew install openssl@3)"
  need mcp-publisher "brew install mcp-publisher"
  grep -q "\"version\": \"$VERSION\"" server.json || die "server.json isn't at version $VERSION"
  mkdir -p "$KEY_DIR"; chmod 700 "$KEY_DIR"
  key="$KEY_DIR/mcp-registry-$DOMAIN.pem"
  if [ ! -f "$key" ]; then
    say "Creating a signing key for $DOMAIN (kept at $key, never committed)"
    (umask 077; "$ssl" genpkey -algorithm Ed25519 -out "$key.tmp") && mv "$key.tmp" "$key"
  fi
  pub="$("$ssl" pkey -in "$key" -pubout -outform DER | tail -c 32 | base64)"
  record="v=MCPv1; k=ed25519; p=$pub"
  if dig +short TXT "$DOMAIN" 2>/dev/null | tr -d '"' | grep -qF "$record"; then
    echo "DNS proof record already in place"
  else
    say "Add this TXT record at your DNS provider for $DOMAIN (host/name: @)"
    echo "  $record"
    read -r -p "Press Enter once it's saved; the script waits for it to appear... " _
    for _ in $(seq 60); do
      dig +short TXT "$DOMAIN" 2>/dev/null | tr -d '"' | grep -qF "$record" && break
      sleep 10
    done
  fi
  # Everything between "priv:" and "pub:": how many lines that is depends on the openssl version.
  priv="$("$ssl" pkey -in "$key" -noout -text | awk '/^priv:/{f=1;next} /^pub:/{f=0} f' | tr -d ' :\n')"
  [[ "$priv" =~ ^[0-9a-f]{64}$ ]] || die "couldn't read the private key in $key from $ssl's output"
  say "Publishing server.json $VERSION to the MCP Registry"
  mcp-publisher login dns --domain "$DOMAIN" --private-key "$priv"
  mcp-publisher publish
  curl -fsS "https://registry.modelcontextprotocol.io/v0/servers?search=benchsane" | head -c 400; echo
}

gitlab() {
  need glab "brew install glab, then glab auth login"
  need git
  project="$GITLAB_NAMESPACE/benchsane"
  grep -qi "gitlab.com/$project/" docs/CI.md || die "docs/CI.md names a different GitLab path; set GITLAB_NAMESPACE or ask for the docs to be updated"
  say "GitLab project $project"
  # GitLab refuses a catalog release from a project without a description.
  local id="${project//\//%2F}" info
  local about="benchsane CI/CD component: benchmark regressions you can trust, measured on the MR and its base on one runner"
  if ! info="$(glab api "projects/$id" 2>/dev/null)"; then
    glab repo create "$project" --public --skipGitInit --description "$about" >/dev/null
    echo "created https://gitlab.com/$project"
  elif grep -qE '"description": *(""|null)' <<<"$info"; then
    glab api -X PUT "projects/$id" -f description="$about" >/dev/null
    echo "exists; added the missing description"
  else
    echo "exists"
  fi
  work="$(mktemp -d)"; trap 'rm -rf "$work"' RETURN
  mkdir -p "$work/templates"
  cp ci/gitlab/templates/benchsane.yml "$work/templates/benchsane.yml"
  cp LICENSE "$work/LICENSE"
  cp ci/gitlab/README.md "$work/README.md"
  cp ci/gitlab/release.gitlab-ci.yml "$work/.gitlab-ci.yml"
  (
    cd "$work"
    git init -q -b main
    git remote add origin "https://gitlab.com/$project.git"
    # Build on the published history: GitLab protects main against force pushes.
    if git -c credential.helper= -c credential.helper="!glab auth git-credential" fetch -q origin main 2>/dev/null; then
      git reset -q --soft FETCH_HEAD
    fi
    git add -A
    git diff --cached --quiet 2>/dev/null || \
      git -c commit.gpgsign=false commit -q -m "benchsane component $VERSION (from github.com/$REPO)"
    git -c credential.helper= -c credential.helper="!glab auth git-credential" push -q origin main
    if git -c credential.helper= -c credential.helper="!glab auth git-credential" ls-remote --tags origin "refs/tags/$VERSION" | grep -q .; then
      echo "tag $VERSION already published"
    else
      # With a message, this also works when git is set to sign tags. Separate lines, so a failure stops the script.
      git tag -m "benchsane component $VERSION" "$VERSION"
      git -c credential.helper= -c credential.helper="!glab auth git-credential" push -q origin "$VERSION"
      echo "pushed tag $VERSION; its pipeline publishes the catalog release"
    fi
  )
  say "Marking the project as a CI/CD Catalog resource"
  glab api graphql -f query="mutation { catalogResourcesCreate(input: {projectPath: \"$project\"}) { errors } }" || \
    echo "If that failed: Settings > General > Visibility > turn on 'CI/CD Catalog project'."
  echo "Catalog: https://gitlab.com/explore/catalog/$project"
}

pages() {
  need gh
  local site="https://ryanjhamby.github.io/benchsane/"
  say "GitHub Pages from main:/docs"
  if gh api "repos/$REPO/pages" >/dev/null 2>&1; then
    gh api -X PUT "repos/$REPO/pages" -f "source[branch]=main" -f "source[path]=/docs" >/dev/null
    echo "Pages already on; source set to main:/docs"
  else
    gh api -X POST "repos/$REPO/pages" -f "source[branch]=main" -f "source[path]=/docs" >/dev/null
    echo "Pages turned on; the first build takes a minute or two"
  fi
  for _ in $(seq 30); do
    status="$(gh api "repos/$REPO/pages" --jq .status 2>/dev/null || true)"
    [ "$status" = built ] && break
    sleep 10
  done
  echo "build status: ${status:-unknown}"
  if curl -fsS -o /dev/null "${site}llms.txt"; then
    gh api -X PATCH "repos/$REPO" -f homepage="$site" >/dev/null
    echo "Site is up at $site; repository homepage now points there"
  else
    echo "Site not reachable yet: rerun this step in a few minutes to point the homepage at it"
  fi
}

case "${1:-}" in
  metadata) metadata ;;
  mcp-registry) mcp_registry ;;
  gitlab) gitlab ;;
  pages) pages ;;
  all) metadata; pages; mcp_registry; gitlab ;;
  *) sed -n '2,11p' "$0"; exit 2 ;;
esac
