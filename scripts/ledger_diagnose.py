#!/usr/bin/env python3
"""Exploratory diagnosis of the ledger check on a calibration run (not a pre-registered test).

    python3 -I scripts/ledger_diagnose.py DIR
    python3 -I scripts/ledger_diagnose.py --demean DIR


For each runner label and run count n, over the A/A trials: the mean per-change estimate d with its z score, the spread
of d against the root-mean-square bootstrap SE s (ratio < 1 means s is conservative), and the spread of per-shard means
against what independent trials would give. A chain of K changes sums K values of d, so a pool mean of m shifts the
sum by K*m while its noise grows like sqrt(K): at K = 50 even an insignificant m moves the false-alarm rate.

--demean re-runs scripts/ledger_check.py (imported, not edited) with each A/A pool's mean d subtracted, to show how much
of a failure that mean explains. It is a diagnosis only: de-meaning uses the answer and is not a valid method.
"""

import glob
import json
import math
import os
import statistics as st
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
)
from benchsane.ledger import median_se

if len(sys.argv) == 3 and sys.argv[1] == "--demean":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ledger_check

    raw_estimates = ledger_check.estimates

    def demeaned(ts, n, shift=0.0):
        out = raw_estimates(ts, n, shift)
        m = st.mean(d for d, _ in out)
        return [(d - m, s) for d, s in out]

    ledger_check.estimates = demeaned
    sys.exit(ledger_check.main(sys.argv[2:]))
if len(sys.argv) != 2:
    sys.exit(__doc__)
d = sys.argv[1]
by = {}
for f in sorted(glob.glob(os.path.join(d, "*", "*", "calibration.json"))):
    shard = os.path.basename(os.path.dirname(f))
    label = shard.rsplit("-", 1)[0]
    with open(f, encoding="utf-8") as fh:
        ts = json.load(fh)["trials"]["aa"]
    by.setdefault(label, {})[shard] = [[math.log(b / a) for a, b in t] for t in ts]
for label, shards in sorted(by.items()):
    for n in (10, 16, 30):
        ds, ss, means = [], [], []
        for ts in shards.values():
            dd = [st.median(t[:n]) for t in ts]
            ds += dd
            means.append(st.mean(dd))
            ss += [median_se(t[:n]) for t in ts]
        N = len(ds)
        m = st.mean(ds)
        sd = st.stdev(ds)
        rms = math.sqrt(st.mean([s * s for s in ss]))
        print(
            f"{label:17} n={n:2} N={N} mean d={m * 100:+.3f}% (z={m / (sd / math.sqrt(N)):+.1f}) sd(d)={sd * 100:.2f}% rms(s)={rms * 100:.2f}% ratio={sd / rms:.2f} shard-mean sd={st.stdev(means) * 100:.3f}% (iid exp {sd / math.sqrt(len(ds) / len(means)) * 100:.3f}%)"
        )
