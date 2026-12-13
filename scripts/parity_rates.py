# SPDX-License-Identifier: Apache-2.0
"""How often `bench --margin` says "within" on real runner data, and whether it holds its error rate at the margin.

    python scripts/parity_rates.py DIR [DIR ...]

DIR is a calibration run's artifacts (DIR/*/*/calibration.json, as scripts/pin-datasets.sh unpacks them). Every
trial is scored with benchsane.bench.parity, unmodified, on its first n pairs:

- A/A trials (no change) and planted slowdowns: the share called "within" each margin. For A/A, higher is better.
- Boundary check: each A/A trial's log-ratios shifted by exactly log(1 + margin), so its true change is the margin
  itself plus real runner noise. "within" there is an error: by design at most alpha/2 (2.5%); the script exits 1
  if any cell is over alpha (5%).

It also prints, for suites, how often a planted 10% slowdown clears Holm's first step at a few suite sizes.

Rates get two-sided 95% Clopper-Pearson intervals from scripts/blind_score.py. Deterministic: no randomness.
"""
import glob
import hashlib
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))
from benchsane.bench import default_blocks, parity, sign_p  # noqa: E402
from blind_score import clopper_pearson  # noqa: E402

NS = (10, 20, 30)
MARGINS = (0.02, 0.03, 0.05, 0.10)
KINDS = ("aa", "0.05", "0.1")


def load(dirs):
    trials, items = {}, []
    for d in dirs:
        for f in sorted(glob.glob(os.path.join(d, "*", "*", "calibration.json"))):
            raw = open(f, "rb").read()
            items.append(os.path.relpath(f, d).replace(os.sep, "/") + "\0" + hashlib.sha256(raw).hexdigest())
            label = os.path.basename(os.path.dirname(f)).rsplit("-", 1)[0]
            for kind, ts in json.loads(raw)["trials"].items():
                trials.setdefault(label, {}).setdefault(kind, []).extend(
                    [math.log(b / a) for a, b in t] for t in ts)
    return trials, hashlib.sha256("\n".join(sorted(items)).encode()).hexdigest()


def rate(hits, n):
    lo, hi = clopper_pearson(hits, n)
    return f"{hits / n * 100:.1f}% [{lo * 100:.1f}, {hi * 100:.1f}]"


def main(dirs):
    trials, digest = load(dirs)
    print(f"dataset digest {digest}\n")
    print("| Runner | Runs | Margin | No change: within | Planted 5%: within | Planted 10%: within | True change = margin: within (error, design <= 2.5%) |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    worst = 0.0
    for label in sorted(trials):
        for n in NS:
            for m in MARGINS:
                cells = []
                for kind in KINDS:
                    ts = [t[:n] for t in trials[label].get(kind, []) if len(t) >= n]
                    cells.append(rate(sum(parity(t, m)["verdict"] == "within" for t in ts), len(ts)) if ts else "n/a")
                aa = [t[:n] for t in trials[label]["aa"] if len(t) >= n]
                edge = sum(parity([x + math.log1p(m) for x in t], m)["verdict"] == "within" for t in aa)
                worst = max(worst, edge / len(aa))
                print(f"| {label} | {n} | {m * 100:g}% | {' | '.join(cells)} | {rate(edge, len(aa))} |")
    print(f"\nworst boundary error rate: {worst * 100:.2f}%")
    for label in sorted(trials):
        pairs = sorted(abs(x) for t in trials[label]["aa"] for x in t)
        print(f"{label}: median absolute paired log-ratio, no change: {pairs[len(pairs) // 2] * 100:.2f}% ({len(pairs)} pairs)")
    print("\nSuites at bench's default run count: share of planted 10% slowdowns that clear Holm's first step "
          "(p * m < alpha), exact sign test")
    for label in sorted(trials):
        for m in (1, 10, 40):
            n = default_blocks(m)
            ts = [t[:n] for t in trials[label]["0.1"] if len(t) >= n]
            hits = sum(sign_p(t) * m < 0.05 for t in ts)
            print(f"{label}: {m} benchmark(s), {n} runs: {rate(hits, len(ts))}")
    return 0 if worst <= 0.05 else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
