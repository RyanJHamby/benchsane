#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Regenerate every number benchsane publishes from its own calibration data, and check the docs against them.
#
#   bash scripts/reproduce.sh               # every registered run, from its pinned calibration-data release asset
#   bash scripts/reproduce.sh RUN           # one run, downloaded
#   bash scripts/reproduce.sh RUN DIR       # one run, from artifacts you already extracted (DIR/<artifact>/<shard>/...)
#
# For each run registered in docs/numbers.json (two from the ledger checks, the exploratory run and the pre-registered
# held-out run): fetch its pinned archive (tar sha256 checked), check the dataset digest, rerun every script its numbers come from, confirm each
# registered number appears in the fresh output exactly as registered, and confirm the docs record that output
# verbatim. Prints OK per run and exits 0, or names each mismatch and exits 1. The archives are the workflow
# runs' artifacts, re-packed by scripts/pin-datasets.sh because Actions artifacts expire. Needs python3 (3.10+).
set -euo pipefail
cd "$(dirname "$0")/.."
runs="${1:-$(python3 -I -c 'import json; print(" ".join(k.split("-")[-1] for k in json.load(open("docs/numbers.json"))["datasets"]))')}"
status=0
for run in $runs; do
  echo "==> run $run"
  data="${2:-}"
  if [ -z "$data" ]; then
    # The pinned release asset (no expiry, no sign-in); its tar must match pinned.tar_sha256 in docs/numbers.json.
    data="$(mktemp -d)/run$run"
    python3 -I - "$run" "$data" <<'PY'
import gzip, hashlib, io, json, sys, tarfile, urllib.request
run, dest = sys.argv[1:]
pin = json.load(open("docs/numbers.json"))["datasets"][f"calibrate-{run}"]["pinned"]
print(f"Downloading {pin['url']}")
tar = gzip.decompress(urllib.request.urlopen(pin["url"], timeout=120).read())
got = hashlib.sha256(tar).hexdigest()
if got != pin["tar_sha256"]:
    sys.exit(f"tar sha256 {got} != pinned {pin['tar_sha256']}")
with tarfile.open(fileobj=io.BytesIO(tar)) as t:
    t.extractall(dest, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(dest)
PY
  fi
  out="$(mktemp -d)"
  scripts="$(python3 -I - "$run" <<'PY'
import json, sys
reg = json.load(open("docs/numbers.json"))
print(" ".join(sorted({n["script"] for n in reg["numbers"].values() if n["dataset"] == f"calibrate-{sys.argv[1]}"})))
PY
)"
  for s in $scripts; do
    name="$(basename "$s" .py)"
    if [ "$name" = blind_score ]; then python3 "$s" "$data" "$out/blind" > "$out/$name.txt"; else python3 "$s" "$data" > "$out/$name.txt"; fi
  done
  python3 - "$run" "$data" "$out" <<'PY' || status=1
import glob, hashlib, json, os, sys
run, data, out = sys.argv[1:]
reg = json.load(open("docs/numbers.json"))
name = f"calibrate-{run}"
ds = reg["datasets"][name]
problems = []
items = sorted(os.path.relpath(f, data).replace(os.sep, "/") + "\0" + hashlib.sha256(open(f, "rb").read()).hexdigest()
               for f in glob.glob(os.path.join(data, "*", "*", "calibration.json")))
digest = hashlib.sha256("\n".join(items).encode()).hexdigest()
if digest != ds["sha256"]:
    problems.append(f"dataset {name}: digest {digest} != registered {ds['sha256']} ({len(items)} files)")
numbers = {k: n for k, n in reg["numbers"].items() if n["dataset"] == name}
outputs = {s: open(os.path.join(out, os.path.basename(s).replace(".py", ".txt"))).read() for s in {n["script"] for n in numbers.values()}}
for key, n in numbers.items():
    if n["value"] not in "".join(n["match"]):  # the registered value must be the one the fresh output shows
        problems.append(f"{key}: value {n['value']} isn't part of its match text")
    text, pos = outputs[n["script"]], 0
    for part in n["match"][1:] if n["match"][0].startswith("## Raw output:") else n["match"]:  # section headers live in the doc only
        i = text.find(part, pos)
        if i < 0:
            problems.append(f"{key}: {part!r} not in the fresh output of {n['script']}")
            break
        pos = i + len(part)
for script, doc in ds["recorded"].items():
    fresh = "\n".join(l for l in outputs[script].splitlines() if not l.startswith("Source:")).strip()
    if fresh not in open(doc).read():
        problems.append(f"{doc}: does not record the fresh output of {script} verbatim")
for p in problems:
    print("MISMATCH:", p)
print(f"{len(numbers)} numbers and {len(ds['recorded'])} recorded outputs checked against {len(items)} files: "
      + ("OK" if not problems else f"{len(problems)} mismatch(es)"))
sys.exit(1 if problems else 0)
PY
done
exit $status
