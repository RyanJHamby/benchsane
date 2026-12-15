#!/usr/bin/env python3
"""Check 2 of the regression ledger's cumulative-drift test (pre-registered, journal/decisions.md 2026-12-15).

    python3 -I scripts/ledger_check2.py DIR [DIR ...]

Same method, cells and bars as scripts/ledger_check.py (check 1, frozen). One change to how chains are built from A/A
trials: each picked trial gets an independent random sign. Calibration A/A trials run the same command on both arms
in a random order per pair, so a trial and its mirror (every log-ratio negated) are equally likely; flipping is
allowed by the design, and it removes the chance lean of a finite pool. Check 1 drew K trials from a pool of 1000
as they were, so a pool mean of m moved a K-change sum by K*m. On run 49289597850 that lean (+0.06 to +0.13% per
change, z <= 1.7) failed check 1; docs/calibration/ledger-49289597850.md.

Chains of planted 1% trials are not flipped (their sign carries the effect). They are reported without a bar.
"""

import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ledger_check import (
    ALPHA,
    BUDGETS,
    CHAINS,
    KS,
    NS,
    SEED,
    SHIFTS,
    estimates,
    load,
    rate,
)

from benchsane.ledger import combine


def run_cell(est, K, rng, test, shift_total=0.0, flip=True):
    """Share of chains for which `test(combine(...))` is true. Each A/A pick gets a random sign when flip is set."""
    per = shift_total / K

    def chain(pick):
        signs = [rng.choice((-1, 1)) if flip else 1 for _ in pick]
        r = combine(
            [sg * est[i][0] + per for sg, i in zip(signs, pick)],
            [est[i][1] for i in pick],
            ALPHA,
            None,
        )
        return test(r)

    hits = sum(chain(rng.sample(range(len(est)), K)) for _ in range(CHAINS))
    disjoint = [list(range(j * K, (j + 1) * K)) for j in range(len(est) // K)]
    return hits, sum(chain(c) for c in disjoint), len(disjoint)


def over_budget(B):
    def test(r):
        if r["log_drift"] <= 0:
            return False
        return (
            0.5 * math.erfc((r["log_drift"] - math.log1p(B)) / r["se"] / math.sqrt(2))
            < ALPHA
        )

    return test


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
                rng = random.Random(f"check2-{SEED}-{label}-{n}-{K}")
                h, dh, dn = run_cell(est, K, rng, lambda r: r["slower"])
                line = f"{label:17} n={n:2} K={K:2}  false alarms {rate(h, CHAINS)}  disjoint {dh}/{dn}"
                if linux and h / CHAINS > ALPHA:
                    fails.append(line)
                for B in BUDGETS:
                    bh, _, _ = run_cell(
                        est, K, rng, over_budget(B), shift_total=math.log1p(B)
                    )
                    line += f" | at budget {B * 100:g}%: over {rate(bh, CHAINS)}"
                    if linux and bh / CHAINS > ALPHA:
                        fails.append(
                            f"{label} n={n} K={K} budget {B}: {bh / CHAINS:.3f}"
                        )
                for sft in SHIFTS:
                    ph, _, _ = run_cell(
                        est,
                        K,
                        rng,
                        lambda r: r["slower"],
                        shift_total=K * math.log1p(sft),
                    )
                    line += (
                        f" | +{sft * 100:g}%/change caught {ph / CHAINS * 100:5.1f}%"
                    )
                print(line)
            real = estimates(trials[label].get("0.01", []), n)
            if real:
                for K in KS:
                    rng = random.Random(f"check2-{SEED}-{label}-{n}-{K}-real")
                    h, _, _ = run_cell(real, K, rng, lambda r: r["slower"], flip=False)
                    print(
                        f"{label:17} n={n:2} K={K:2}  chains of real planted 1% trials: caught {rate(h, CHAINS)}"
                    )
    print("\nbars:", "PASS" if not fails else "FAIL")
    for f in fails:
        print("  FAIL", f)
    return 1 if fails else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
