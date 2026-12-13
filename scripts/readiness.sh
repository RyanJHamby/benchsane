#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Release readiness, as code: the must-pass checks from the pre-launch readiness review, run against a built wheel.
#
#   bash scripts/readiness.sh dist/benchsane-X.Y.Z-py3-none-any.whl     # before publishing (offline)
#   bash scripts/readiness.sh --published X.Y.Z                         # after publishing: PyPI, tag, installers
#
# Writes readiness.json (commit, tool versions, each check with its evidence) and exits 1 if any check fails.
# The release workflow runs the first form before it uploads anything and the second after PyPI accepts the files.
set -uo pipefail
cd "$(dirname "$0")/.."
REPO=RyanJHamby/benchsane
REPORT="${READINESS_REPORT:-readiness.json}"
work="$(mktemp -d)"
results="$work/results.jsonl"
: > "$results"
fails=0

check() {  # check ID "description" command...: runs the command, records pass/fail with the last lines of output
  local id="$1" desc="$2"; shift 2
  local out rc
  out="$("$@" 2>&1)"; rc=$?
  if [ $rc -eq 0 ]; then echo "PASS  $id  $desc"; else echo "FAIL  $id  $desc"; fails=$((fails + 1)); fi
  python3 -c 'import json, sys; print(json.dumps({"id": sys.argv[1], "check": sys.argv[2], "pass": sys.argv[3] == "0",
    "exit": int(sys.argv[3]), "evidence": sys.argv[4][-600:]}))' "$id" "$desc" "$rc" "$out" >> "$results"
}

pre_release() {
  local whl="$1"
  local venv="$work/venv" bs="$work/venv/bin/benchsane"
  version="$(basename "$whl" | cut -d- -f2)"
  check install "wheel installs offline into a clean venv (standard library only)" \
    bash -c "python3 -m venv '$venv' && '$venv/bin/pip' install --quiet --no-index --no-deps '$whl'"
  check version "--version matches the wheel" bash -c "'$bs' --version | grep -qE '^(benchsane )?$version\$'"
  check pins "every version pin in the docs, plugin, server.json and CI templates is $version" \
    python3 - "$version" <<'PY'
import re, sys
from pathlib import Path
v = re.match(r"\d+\.\d+\.\d+", sys.argv[1]).group(0)  # a release candidate (0.3.0rc1) ships docs pinned to 0.3.0
pin = re.compile(r"benchsane(?:\[mcp\])?(?:==|@)(\d+\.\d+\.\d+)|benchsane/benchsane@(\d+\.\d+\.\d+)|--branch v(\d+\.\d+\.\d+)")
files = ["README.md", "docs/CI.md", "ci/gitlab/README.md", "ci/gitlab/templates/benchsane.yml", "ci/jenkins/Jenkinsfile",
         "ci/forgejo/benchsane.yml", "server.json", ".claude-plugin/plugin.json", "llms.txt"]
bad = {f: sorted({a or b or c for a, b, c in pin.findall(Path(f).read_text())} - {v}) for f in files if Path(f).exists()}
bad = {f: x for f, x in bad.items() if x}
print(bad or "all pins match"); sys.exit(1 if bad else 0)
PY
  check pypi-links "README has no relative links (PyPI renders it without the repository)" \
    bash -c "! grep -oE '\]\((\./)?[A-Za-z][^):]*\)' README.md | grep -v '](http' | grep -v '](#' | grep -q ."
  check try-it "README try-it runs twice in fresh directories" bash -c "
    for i in 1 2; do d=\$(mktemp -d); '$bs' ab -a 'python3 -c \"sum(range(10**5))\"' -b 'python3 -c \"sum(range(2*10**5))\"' \
      --runs 6 --out \"\$d/demo\" >/dev/null && test -s \"\$d/demo/report.md\" || exit 1; done"
  local repo="$work/repo" run="$work/run"
  mkdir -p "$repo"
  check bench "bench on a two-commit repo finds the planted slowdown and exits 3 with --fail-on-regression" bash -c "
    cd '$repo' && git init -q && git config user.email r@example.invalid && git config user.name r && git config commit.gpgsign false &&
    printf 'open(\"out.txt\",\"w\").write(\"BenchmarkA-8  1000  100 ns/op\\\\n\")\n' > b.py && echo out.txt > .gitignore &&
    git add . && git commit -qm a && git tag base &&
    printf 'open(\"out.txt\",\"w\").write(\"BenchmarkA-8  1000  200 ns/op\\\\n\")\n' > b.py && git commit -qam b &&
    '$bs' bench --tool go --run 'python3 b.py' --output out.txt --base base --out '$run' --fail-on-regression >/dev/null; test \$? -eq 3"
  check verify "benchsane verify accepts the untouched run" "$bs" verify "$run"
  check verify-tamper "benchsane verify rejects an edited verdict" bash -c "
    '$bs' verify '$run' >/dev/null && cp -r '$run' '$work/tampered' && sed -i.bak 's/\"slower\"/\"faster\"/' '$work/tampered/bench.json' && rm '$work/tampered/bench.json.bak' &&
    ! '$bs' verify '$work/tampered' >/dev/null"
  check schemas "every JSON schema prints and parses" bash -c "
    for s in result comparison doctor env calibration evidence plan check bench run; do '$bs' schema \$s | python3 -c 'import json,sys; json.load(sys.stdin)' || exit 1; done"
  check from-source "the Action's no-install path runs from src" bash -c "PYTHONPATH=src python3 -m benchsane --version | grep -qE '^(benchsane )?$version\$'"
  check reproduce-registry "every registered number appears in its recorded output" python3 - <<'PY'
import json
from pathlib import Path
reg = json.loads(Path("docs/numbers.json").read_text())
docs = {"scripts/threshold_vs_paired.py": "docs/calibration/threshold-vs-paired.md", "scripts/methodology_table.py": "docs/METHODOLOGY.md"}
bad = []
for k, n in reg["numbers"].items():
    text, pos = Path(docs[n["script"]]).read_text(), 0
    for part in n["match"]:
        pos = text.find(part, pos)
        if pos < 0:
            bad.append(k)
            break
        pos += len(part)
print(bad or f"{len(reg['numbers'])} numbers found"); raise SystemExit(1 if bad else 0)
PY
}

published() {
  version="$1"
  check pypi "PyPI serves benchsane $version as a wheel and an sdist" python3 - "$version" <<'PY'
import json, sys, urllib.request
v = sys.argv[1]
d = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/benchsane/{v}/json", timeout=30))
kinds = sorted({u["packagetype"] for u in d["urls"]})
print(kinds); sys.exit(0 if kinds == ["bdist_wheel", "sdist"] else 1)
PY
  check tag "tag v$version exists on GitHub" bash -c "git ls-remote --exit-code --tags https://github.com/$REPO.git 'refs/tags/v$version' >/dev/null"
  check pip "pip installs benchsane==$version from PyPI into a clean venv" bash -c "
    python3 -m venv '$work/pv' && '$work/pv/bin/pip' install --quiet 'benchsane==$version' && '$work/pv/bin/benchsane' --version | grep -qE '^(benchsane )?$version\$'"
  if command -v uvx >/dev/null; then
    check uvx-mcp "uvx resolves benchsane[mcp]==$version (the plugin's and Codex's MCP launch line)" \
      bash -c "uvx --from 'benchsane[mcp]==$version' python -c 'import benchsane.mcp_server'"
  fi
  check action-tag "the Action's clone line resolves: git clone --branch v$version" \
    bash -c "git clone --quiet --depth 1 --branch 'v$version' https://github.com/$REPO.git '$work/clone' && PYTHONPATH='$work/clone/src' python3 -m benchsane --version"
}

case "${1:-}" in
  --published) [ -n "${2:-}" ] || { echo "usage: $0 --published X.Y.Z" >&2; exit 2; }; published "$2" ;;
  *.whl) [ -f "$1" ] || { echo "no such wheel: $1" >&2; exit 2; }; pre_release "$1" ;;
  *) echo "usage: $0 WHEEL | --published X.Y.Z" >&2; exit 2 ;;
esac

python3 - "$results" "$REPORT" "$version" <<'PY'
import json, platform, subprocess, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
json.dump({"schema": "benchsane.readiness/v1", "version": sys.argv[3], "commit": commit, "python": platform.python_version(),
           "passed": sum(r["pass"] for r in rows), "failed": sum(not r["pass"] for r in rows), "checks": rows},
          open(sys.argv[2], "w"), indent=1)
PY
echo "$(( $(wc -l < "$results") - fails ))/$(wc -l < "$results" | tr -d ' ') checks passed; report: $REPORT"
[ "$fails" -eq 0 ]
