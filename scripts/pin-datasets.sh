#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Pin the raw calibration data behind every published number, before the Actions artifacts expire (90 days).
#
#   bash scripts/pin-datasets.sh            # download, check digests, build archives in ./pinned-datasets
#   bash scripts/pin-datasets.sh --apply    # also attach them to a GitHub release named calibration-data
#
# For each run it downloads every artifact, checks the dataset digest that docs/calibration records (same
# method as scripts/reproduce.sh: sha256 of sorted "relpath\0sha256" lines), and writes calibration-RUN.tar.gz
# (sorted entries, zeroed times and owners) plus SHA256SUMS. The tar inside is byte-reproducible on any platform,
# and its sha256 is registered in docs/numbers.json (pinned.tar_sha256). The gzip layer is not: zlib builds differ
# (macOS and Linux give different .gz bytes for the same tar), so check a release asset with
# `gunzip -c FILE | shasum -a 256`, not the .gz hash. The release is not marked latest, so it never shadows a
# version release. Needs: gh (signed in), python3, unzip.
set -euo pipefail

REPO="RyanJHamby/benchsane"
TAG="calibration-data"
# run id -> dataset digest recorded in docs/calibration (exploratory run, then the pre-registered held-out run)
RUNS="48699042389:bd7c90c9382c10ff81baa81ddbd4533fce727fd3f71c7a3c12855142f8bd65e0
49049675601:77ea7fe75aedaac75a8bc4fdba1464e39bf5d3c74250798a7ab8ff377a9e015a"
MODE="${1:-build}"
OUT="${OUT:-$PWD/pinned-datasets}"
case "$MODE" in build|--apply) ;; *) echo "usage: $0 [--apply]" >&2; exit 2;; esac
for t in gh python3 unzip; do command -v "$t" >/dev/null || { echo "$t is not installed" >&2; exit 1; }; done

mkdir -p "$OUT"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

for entry in $RUNS; do
  run="${entry%%:*}"; want="${entry#*:}"
  echo "==> run $run"
  data="$WORK/$run"; mkdir -p "$data"
  gh api "repos/$REPO/actions/runs/$run/artifacts?per_page=100" --jq '.artifacts[] | "\(.id) \(.name) \(.expired)"' |
    while read -r id name expired; do
      [ "$expired" = false ] || { echo "artifact $name of run $run has expired" >&2; exit 1; }
      mkdir -p "$data/$name"
      gh api "repos/$REPO/actions/artifacts/$id/zip" > "$WORK/a.zip"
      unzip -q -o "$WORK/a.zip" -d "$data/$name"
    done
  python3 -I - "$data" "$want" "$OUT/calibration-$run.tar.gz" <<'PY'
import glob, gzip, hashlib, io, os, sys, tarfile
data, want, dest = sys.argv[1:]
files = sorted(glob.glob(os.path.join(data, "*", "*", "calibration.json")))
items = sorted(os.path.relpath(f, data).replace(os.sep, "/") + "\0" + hashlib.sha256(open(f, "rb").read()).hexdigest()
               for f in files)
digest = hashlib.sha256("\n".join(items).encode()).hexdigest()
if digest != want:
    sys.exit(f"dataset digest {digest} != recorded {want} ({len(files)} files)")
print(f"  digest OK: {digest} ({len(files)} shards)")
everything = sorted(os.path.relpath(os.path.join(d, n), data).replace(os.sep, "/")
                    for d, _, names in os.walk(data) for n in names)
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
    for rel in everything:
        blob = open(os.path.join(data, rel), "rb").read()
        info = tarfile.TarInfo(rel)
        info.size, info.mtime, info.mode, info.uid, info.gid, info.uname, info.gname = len(blob), 0, 0o644, 0, 0, "", ""
        tar.addfile(info, io.BytesIO(blob))
with open(dest, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
    gz.write(buf.getvalue())
print(f"  wrote {dest} ({len(everything)} files), tar sha256 {hashlib.sha256(buf.getvalue()).hexdigest()}")
PY
done

(cd "$OUT" && python3 -I -c '
import glob, hashlib
with open("SHA256SUMS", "w") as f:
    for p in sorted(glob.glob("calibration-*.tar.gz")):
        f.write(hashlib.sha256(open(p, "rb").read()).hexdigest() + "  " + p + "\n")
' && cat SHA256SUMS)

if [ "$MODE" != --apply ]; then
  echo "Built in $OUT. Re-run with --apply to attach these to the $TAG release."
  exit 0
fi
notes="Raw data behind the calibration numbers in docs/calibration, pinned so they outlive the 90-day Actions artifact retention.
- calibration-48699042389.tar.gz: exploratory run (the rates first published).
- calibration-49049675601.tar.gz: pre-registered held-out run (docs/calibration/holdout-49049675601.md).
The tar inside each archive is byte-reproducible from its run with scripts/pin-datasets.sh (check it with gunzip -c FILE | shasum -a 256 against pinned.tar_sha256 in docs/numbers.json), and the dataset digests were checked before upload."
if gh api "repos/$REPO/releases/tags/$TAG" >/dev/null 2>&1; then
  # Re-runs are expected: upload only files the release lacks, and stop if an attached file has different bytes.
  existing="$(gh api "repos/$REPO/releases/tags/$TAG" --jq '.assets[] | .name + " " + (.digest // "")')"
  to_upload=()
  for f in "$OUT"/calibration-*.tar.gz "$OUT/SHA256SUMS"; do
    name="$(basename "$f")"
    local_sum="sha256:$(python3 -I -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$f")"
    remote_sum="$(printf '%s\n' "$existing" | awk -v n="$name" '$1 == n { print $2 }')"
    if [ -z "$remote_sum" ]; then
      to_upload+=("$f")
    elif [ "$remote_sum" = "$local_sum" ]; then
      echo "  already attached, same bytes: $name"
    else
      echo "error: $name on the $TAG release has $remote_sum, the rebuilt file has $local_sum" >&2
      exit 1
    fi
  done
  if [ "${#to_upload[@]}" -gt 0 ]; then gh release upload "$TAG" "${to_upload[@]}" --repo "$REPO"; fi
else
  gh release create "$TAG" "$OUT"/calibration-*.tar.gz "$OUT/SHA256SUMS" --repo "$REPO" --target main \
    --title "Calibration datasets" --notes "$notes" --latest=false
fi
echo "Attached to https://github.com/$REPO/releases/tag/$TAG"
