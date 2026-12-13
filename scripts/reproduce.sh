#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Regenerate every number benchsane publishes from its own calibration data, and check the docs against them.
#
#   bash scripts/reproduce.sh                 # download the raw data with gh (artifacts expire 2027-03-11)
#   bash scripts/reproduce.sh DIR             # or use artifacts you already extracted (DIR/<artifact>/<shard>/calibration.json)
#
# Steps: fetch the 29 artifacts of calibrate run 48699042389, check the dataset digest in docs/numbers.json, rerun
# scripts/threshold_vs_paired.py and scripts/methodology_table.py, and confirm that every registered number
# appears in the fresh output exactly as registered. Prints OK and exits 0, or names each mismatch and exits 1.
# Needs python3 (3.10+); gh only when downloading.
set -euo pipefail
cd "$(dirname "$0")/.."
RUN=48699042389
REPO=RyanJHamby/benchsane
data="${1:-}"
if [ -z "$data" ]; then
  command -v gh >/dev/null || { echo "gh is needed to download the data (or pass a directory)" >&2; exit 2; }
  data="$(mktemp -d)/run$RUN"
  mkdir -p "$data"
  echo "Downloading the artifacts of run $RUN into $data"
  gh api "repos/$REPO/actions/runs/$RUN/artifacts?per_page=100" --jq '.artifacts[] | [.id, .name] | @tsv' |
    while IFS=$'\t' read -r id name; do
      gh api "repos/$REPO/actions/artifacts/$id/zip" > "$data/$name.zip"
      python3 -I -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$data/$name.zip" "$data/$name"
      rm "$data/$name.zip"
    done
fi
out="$(mktemp -d)"
python3 scripts/threshold_vs_paired.py "$data" > "$out/threshold_vs_paired.txt"
python3 scripts/methodology_table.py "$data" > "$out/methodology_table.txt"
python3 - "$data" "$out" <<'PY'
import glob, hashlib, json, os, sys
data, out = sys.argv[1], sys.argv[2]
reg = json.load(open("docs/numbers.json"))
problems = []
items = sorted(os.path.relpath(f, data).replace(os.sep, "/") + "\0" + hashlib.sha256(open(f, "rb").read()).hexdigest()
               for f in glob.glob(os.path.join(data, "*", "*", "calibration.json")))
digest = hashlib.sha256("\n".join(items).encode()).hexdigest()
for name, ds in reg["datasets"].items():
    if digest != ds["sha256"]:
        problems.append(f"dataset {name}: digest {digest} != registered {ds['sha256']} ({len(items)} files)")
outputs = {s: open(os.path.join(out, os.path.basename(s).replace(".py", ".txt"))).read()
           for s in {n["script"] for n in reg["numbers"].values()}}
for key, n in reg["numbers"].items():
    text, pos = outputs[n["script"]], 0
    for part in n["match"]:
        i = text.find(part, pos)
        if i < 0:
            problems.append(f"{key}: {part!r} not in the fresh output of {n['script']}")
            break
        pos = i + len(part)
    if n["value"] not in "".join(n["match"]):
        problems.append(f"{key}: value {n['value']} isn't part of its match text")
for p in problems:
    print("MISMATCH:", p)
print(f"{len(reg['numbers'])} numbers checked against fresh output from {len(items)} files: " + ("OK" if not problems else f"{len(problems)} mismatch(es)"))
sys.exit(1 if problems else 0)
PY
diff <(sed -n '/^Source/,$p' "$out/threshold_vs_paired.txt" | tail -n +2) \
     <(sed -n '/^Source/,/^```/p' docs/calibration/threshold-vs-paired.md | tail -n +2 | sed '$d') >/dev/null \
  && echo "docs/calibration/threshold-vs-paired.md: recorded output matches" \
  || { echo "docs/calibration/threshold-vs-paired.md: recorded output differs from the fresh run" >&2; exit 1; }
