#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Pin the raw calibration data behind every published number, before the Actions artifacts expire (90 days).
#
#   bash scripts/pin-datasets.sh            # collect and check every archive in ./pinned-datasets
#   bash scripts/pin-datasets.sh --apply    # also attach the missing ones to the GitHub release calibration-data
#
# The runs, dataset digests and tar hashes come from docs/numbers.json. An archive the release already has is
# downloaded and checked, never replaced. For any other run it downloads every artifact, checks the dataset digest
# (same method as scripts/reproduce.sh: sha256 of sorted "relpath\0sha256" lines), and writes calibration-RUN.tar.gz
# (sorted entries, zeroed times and owners). Then it writes SHA256SUMS. The tar inside is byte-reproducible on any
# platform, so its hash is checked too. The gzip layer is not: zlib builds differ (macOS and Linux give different .gz
# bytes for the same tar), so check a release asset with `gunzip -c FILE | shasum -a 256`, not the .gz hash. The
# release is not marked latest, so it never shadows a version release. Needs: gh (signed in), python3, unzip.
set -euo pipefail

REPO="RyanJHamby/benchsane"
TAG="calibration-data"
MODE="${1:-build}"
OUT="${OUT:-$PWD/pinned-datasets}"
case "$MODE" in build|--apply) ;; *) echo "usage: $0 [--apply]" >&2; exit 2;; esac
for t in gh python3 unzip; do command -v "$t" >/dev/null || { echo "$t is not installed" >&2; exit 1; }; done

cd "$(dirname "$0")/.."
RUNS="$(python3 -I -c '
import json
for k, d in json.load(open("docs/numbers.json"))["datasets"].items():
    print(k.split("-")[-1], d["sha256"], d["pinned"]["tar_sha256"])')"
attached="$(gh api "repos/$REPO/releases/tags/$TAG" --jq '.assets[] | "\(.name) \(.id)"' 2>/dev/null || true)"

mkdir -p "$OUT"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

to_upload=()
while read -r run want want_tar <&3; do
  echo "==> run $run"
  name="calibration-$run.tar.gz"
  asset="$(awk -v n="$name" '$1 == n { print $2 }' <<< "$attached")"
  if [ -n "$asset" ]; then
    gh api -H "Accept: application/octet-stream" "repos/$REPO/releases/assets/$asset" > "$OUT/$name"
    python3 -I - "$OUT/$name" "$want_tar" <<'PY'
import gzip, hashlib, sys
got = hashlib.sha256(gzip.open(sys.argv[1]).read()).hexdigest()
if got != sys.argv[2]:
    sys.exit(f"attached archive has tar sha256 {got}, docs/numbers.json says {sys.argv[2]}")
print("  already attached, tar sha256 OK")
PY
    continue
  fi
  data="$WORK/$run"; mkdir -p "$data"
  gh api "repos/$REPO/actions/runs/$run/artifacts?per_page=100" --jq '.artifacts[] | "\(.id) \(.name) \(.expired)"' |
    while read -r id name expired; do
      [ "$expired" = false ] || { echo "artifact $name of run $run has expired" >&2; exit 1; }
      mkdir -p "$data/$name"
      gh api "repos/$REPO/actions/artifacts/$id/zip" > "$WORK/a.zip"
      unzip -q -o "$WORK/a.zip" -d "$data/$name"
    done
  python3 -I - "$data" "$want" "$want_tar" "$OUT/$name" <<'PY'
import glob, gzip, hashlib, io, os, sys, tarfile
data, want, want_tar, dest = sys.argv[1:]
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
tar_sha = hashlib.sha256(buf.getvalue()).hexdigest()
if tar_sha != want_tar:
    sys.exit(f"tar sha256 {tar_sha} != registered {want_tar}")
with open(dest, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
    gz.write(buf.getvalue())
print(f"  wrote {dest} ({len(everything)} files), tar sha256 {tar_sha}")
PY
  to_upload+=("$OUT/$name")
done 3<<< "$RUNS"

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
notes="$WORK/notes.md"
python3 -I - > "$notes" <<'PY'
import json
print("Raw data behind the calibration numbers in docs/calibration, pinned so they outlive the 90-day Actions artifact retention.\n")
for k, d in json.load(open("docs/numbers.json"))["datasets"].items():
    print(f"- calibration-{k.split('-')[-1]}.tar.gz: {d['role']}.")
print("\nThe tar inside each archive is byte-reproducible from its run with scripts/pin-datasets.sh. Check it with "
      "`gunzip -c FILE | shasum -a 256` against pinned.tar_sha256 in docs/numbers.json.")
PY
if gh api "repos/$REPO/releases/tags/$TAG" >/dev/null 2>&1; then
  if [ "${#to_upload[@]}" -gt 0 ]; then
    gh release upload "$TAG" "${to_upload[@]}" --repo "$REPO"
  else
    echo "Every registered archive is already attached"
  fi
  # Always refreshed, so a run that stopped halfway is finished by the next one.
  gh release upload "$TAG" "$OUT/SHA256SUMS" --repo "$REPO" --clobber
  gh release edit "$TAG" --repo "$REPO" --notes-file "$notes"
else
  gh release create "$TAG" "$OUT"/calibration-*.tar.gz "$OUT/SHA256SUMS" --repo "$REPO" --target main \
    --title "Calibration datasets" --notes-file "$notes" --latest=false
fi
echo "Attached to https://github.com/$REPO/releases/tag/$TAG"
