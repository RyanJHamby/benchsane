# SPDX-License-Identifier: Apache-2.0
"""Check the regression ledger's cumulative-drift test on calibration data (pre-registered, journal/decisions.md 2026-12-14).

    python scripts/ledger_check.py DIR [DIR ...]

DIR holds a calibration run's artifacts unpacked (DIR/<artifact>/<shard>/calibration.json). Each trial (30 paired runs
in one job) stands in for one merged change. Per trial and per n in {10, 16, 30}, the first n pairs give d and s with
benchsane.ledger (median and seeded bootstrap standard error), unmodified. Chains of K in {10, 20, 50} trials, drawn
without replacement within a runner label, 4000 chains per cell with a fixed seed, are combined by ledger.combine.

- False alarms: chains of no-change trials. "slower" must come up at most alpha (5%) of the time.
- Budget boundary: each no-change trial's log-ratios shifted by log(1 + B) / K, so the chain's true cumulative drift
  is exactly B (2% and 5%). "over budget" must come up at most 5% of the time.
- Power, reported without a bar: shifts of +0.2% and +0.5% per change, and chains of real planted 1% trials.

Chains share trials, so the rates are resampling estimates; each cell also prints the count over disjoint chains
(1000 // K of them) with its exact interval. Exit 1 if a bar fails on a Linux label. macOS is reported, not barred.
"""
import glob
import hashlib
import json
import math
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))
from benchsane.ledger import combine, median_se  # noqa: E402
from blind_score import clopper_pearson  # noqa: E402

NS, KS, BUDGETS, SHIFTS = (10, 16, 30), (10, 20, 50), (0.02, 0.05), (0.002, 0.005)
CHAINS, ALPHA, SEED = 4000, 0.05, 0


def load(dirs):
    trials, items = {}, []
    for d in dirs:
        for f in sorted(glob.glob(os.path.join(d, "*", "*", "calibration.json"))):
            raw = open(f, "rb").read()
            items.append(os.path.relpath(f, d).replace(os.sep, "/") + "\0" + hashlib.sha256(raw).hexdigest())
            label = os.path.basename(os.path.dirname(f)).rsplit("-", 1)[0]
            for kind, ts in json.loads(raw)["trials"].items():
                trials.setdefault(label, {}).setdefault(kind, []).extend([math.log(b / a) for a, b in t] for t in ts)
    return trials, hashlib.sha256("\n".join(sorted(items)).encode()).hexdigest()


def estimates(ts, n, shift=0.0):
    out = []
    for t in ts:
        x = [v + shift for v in t[:n]]
        out.append((st.median(x), median_se(x)))
    return out


def rate(hits, total):
    lo, hi = clopper_pearson(hits, total)
    return f"{hits / total * 100:5.1f}% [{lo * 100:.1f}, {hi * 100:.1f}]"


def run_cell(est, K, rng, test, shift_total=0.0):
    """Share of chains for which `test(combine(...))` is true; d gets shift_total / K added per entry."""
    per = shift_total / K
    hits = 0
    for _ in range(CHAINS):
        pick = rng.sample(range(len(est)), K)
        r = combine([est[i][0] + per for i in pick], [est[i][1] for i in pick], ALPHA, None)
        hits += test(r)
    disjoint = [list(range(j * K, (j + 1) * K)) for j in range(len(est) // K)]
    dh = sum(test(combine([est[i][0] + per for i in c], [est[i][1] for i in c], ALPHA, None)) for c in disjoint)
    return hits, dh, len(disjoint)


def main(dirs):
    trials, digest = load(dirs)
    print(f"dataset digest {digest}\n")
    fails = []
    for label in sorted(trials):
        linux = label.startswith("ubuntu")
        aa = trials[label]["aa"]
        for n in NS:
            est = estimates(aa, n)
            for K in KS:
                rng = random.Random(f"{SEED}-{label}-{n}-{K}")
                h, dh, dn = run_cell(est, K, rng, lambda r: r["slower"])
                fa = h / CHAINS
                line = f"{label:17} n={n:2} K={K:2}  false alarms {rate(h, CHAINS)}  disjoint {dh}/{dn}"
                if linux and fa > ALPHA:
                    fails.append(line)
                for B in BUDGETS:
                    bh, bdh, _ = run_cell(est, K, rng, lambda r, B=B: r["log_drift"] > 0 and
                                          0.5 * math.erfc((r["log_drift"] - math.log1p(B)) / r["se"] / math.sqrt(2)) < ALPHA,
                                          shift_total=math.log1p(B))
                    line += f" | at budget {B * 100:g}%: over {rate(bh, CHAINS)}"
                    if linux and bh / CHAINS > ALPHA:
                        fails.append(f"{label} n={n} K={K} budget {B}: {bh / CHAINS:.3f}")
                for sft in SHIFTS:
                    ph, _, _ = run_cell(est, K, rng, lambda r: r["slower"], shift_total=K * math.log1p(sft))
                    line += f" | +{sft * 100:g}%/change caught {ph / CHAINS * 100:5.1f}%"
                print(line)
            real = estimates(trials[label].get("0.01", []), n)
            if real:
                for K in KS:
                    rng = random.Random(f"{SEED}-{label}-{n}-{K}-real")
                    h, _, _ = run_cell(real, K, rng, lambda r: r["slower"])
                    print(f"{label:17} n={n:2} K={K:2}  chains of real planted 1% trials: caught {rate(h, CHAINS)}")
    print("\nbars:", "PASS" if not fails else "FAIL")
    for f in fails:
        print("  FAIL", f)
    return 1 if fails else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
