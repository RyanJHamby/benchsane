#!/usr/bin/env python3
"""Check the referee's search-alone estimate against real searches on calibration A/A data (exploratory).

    python3 -I scripts/referee_check.py DIR

For each runner label and search size N: pick one A/A trial as the confirmation (30 paired runs) and estimate the
search-alone speedup from it with benchsane.referee; separately, run one real search on N other A/A trials (10 paired
runs each, keep the fastest). Repeats 300 times and prints the median real winner, the median estimate, and how often
the real winner beat the estimate's 95th percentile (which is why the referee reports only the median).
"""

import math
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ledger_check

from benchsane import referee

REPEATS, SIMS, RUNS = 300, 400, 10


def p95(logs, n, seed):
    """95th percentile of best-of-n no-change winners from one confirmation's noise (same model as referee)."""
    centre = st.median(logs)
    noise = [x - centre for x in logs]
    rng = random.Random(seed)
    pool = [st.median(rng.choice(noise) * rng.choice((-1, 1)) for _ in range(RUNS)) for _ in range(4000)]
    wins = sorted(-math.expm1(min(pool[rng.randrange(len(pool))] for _ in range(n))) for _ in range(SIMS))
    return wins[math.ceil(0.95 * SIMS) - 1]


def main(dirs):
    trials, digest = ledger_check.load(dirs)
    print(f"dataset digest {digest}\n")
    for label in sorted(trials):
        aa = trials[label]["aa"]
        rng = random.Random(5)
        for n in (5, 20, 50):
            est, real, above = [], [], 0
            for _ in range(REPEATS):
                idx = rng.sample(range(len(aa)), n + 1)
                seed = rng.randrange(10**6)
                est.append(referee.search_alone(aa[idx[0]], n, RUNS, sims=SIMS, seed=seed)["median"])
                win = -math.expm1(min(st.median(aa[i][:RUNS]) for i in idx[1:]))
                real.append(win)
                above += win > p95(aa[idx[0]], n, seed)
            print(f"{label:17} N={n:2}: real search winner median {st.median(real) * 100:4.1f}% | "
                  f"estimate median {st.median(est) * 100:4.1f}% | real winner above the estimate's 95th percentile "
                  f"{above / REPEATS * 100:4.1f}% of {REPEATS}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
