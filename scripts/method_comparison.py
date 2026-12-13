# SPDX-License-Identifier: Apache-2.0
"""Same data, five tests: how often each flags an unchanged benchmark, and how often it catches a real slowdown.

Input: the raw artifacts of a `benchsane calibrate` workflow run. Usage:  python scripts/method_comparison.py DIR
Needs numpy and scipy (the `dev` extra). Each trial is 30 interleaved (base, head) wall times; the first 10 or all
30 pairs are scored, two-sided at alpha 0.05:

- sign: exact sign test on the paired log-ratios (benchsane)
- wilcoxon: Wilcoxon signed-rank test on the paired log-ratios
- t: one-sample t-test on the paired log-ratios
- mannwhitney: Mann-Whitney U on base vs head, ignoring the pairing (asv and benchstat compare unpaired samples)
- bootstrap: 95% percentile bootstrap interval of the median log-ratio, 2,000 resamples (benchsane before Dec 2026)

A/A trials: any flag is a false alarm. Planted trials: a flag in the slower direction is a detection.
Intervals are two-sided 95% Clopper-Pearson. Every method sees exactly the same trials.
"""
import glob
import json
import math
import os
import sys

import numpy as np
from scipy import stats

ALPHA = 0.05
METHODS = ("sign", "wilcoxon", "t", "mannwhitney", "bootstrap")


def load(root):
    pooled = {}
    for f in sorted(glob.glob(os.path.join(root, "*", "*", "calibration.json"))):
        with open(f) as fh:
            d = json.load(fh)
        runner = os.path.basename(os.path.dirname(f)).rsplit("-", 1)[0]
        for kind, ts in d["trials"].items():
            pooled.setdefault(runner, {}).setdefault(kind, []).extend(ts)
    return pooled


def call(method, pairs, rng):
    """+1 slower, -1 faster, 0 no call."""
    base = np.array([p[0] for p in pairs])
    head = np.array([p[1] for p in pairs])
    lr = np.log(head / base)
    direction = 1 if np.median(lr) > 0 else -1
    if method == "sign":
        k = int((lr > 0).sum()), int((lr < 0).sum())
        p = stats.binomtest(k[0], k[0] + k[1], 0.5).pvalue if sum(k) else 1.0
    elif method == "wilcoxon":
        p = stats.wilcoxon(lr).pvalue if np.any(lr != 0) else 1.0
    elif method == "t":
        p = stats.ttest_1samp(lr, 0.0).pvalue
    elif method == "mannwhitney":
        p = stats.mannwhitneyu(head, base, alternative="two-sided").pvalue
        direction = 1 if np.median(head) > np.median(base) else -1
    else:
        idx = rng.integers(0, len(lr), size=(2000, len(lr)))
        meds = np.median(lr[idx], axis=1)
        lo, hi = np.quantile(meds, [ALPHA / 2, 1 - ALPHA / 2])
        return 1 if lo > 0 else (-1 if hi < 0 else 0)
    return direction if p < ALPHA else 0


def cp(k, n):
    lo = stats.beta.ppf(0.025, k, n - k + 1) if k else 0.0
    hi = stats.beta.ppf(0.975, k + 1, n - k) if k < n else 1.0
    return lo, hi


def fmt(k, n):
    lo, hi = cp(k, n)
    return f"{k / n * 100:.1f}% [{lo * 100:.1f}, {hi * 100:.1f}]"


def main(root):
    print(f"Source: {root}\n")
    for runner, trials in sorted(load(root).items()):
        kinds = ["aa"] + [k for k in ("0.05", "0.1") if k in trials]
        print(f"## {runner}\n")
        print("| Runs | Method | False alarms, no change | Caught: 5% slowdown | Caught: 10% slowdown |")
        print("|---:|---|---:|---:|---:|")
        for n in (10, 30):
            for m in METHODS:
                rng = np.random.default_rng(0)
                cells = []
                for kind in kinds:
                    calls = [call(m, t[:n], rng) for t in trials[kind]]
                    hits = sum(c != 0 for c in calls) if kind == "aa" else sum(c == 1 for c in calls)
                    cells.append(fmt(hits, len(calls)))
                print(f"| {n} | {m} | " + " | ".join(cells) + " |")
        print()
    print(f"Two-sided alpha {ALPHA}; brackets are 95% Clopper-Pearson intervals.")


if __name__ == "__main__":
    main(sys.argv[1])
