# SPDX-License-Identifier: Apache-2.0
"""How a plain rule on the same paired runs compares with benchsane's sign test.

    python scripts/simple_rule.py DIR

DIR is a calibration run's artifacts (DIR/*/*/calibration.json). Both rules see the first 10 base/head pairs of each
trial, measured in one job, and both count only "slower" calls:

- simple rule: alert when the head's median time is over 105% of the base's median;
- benchsane: exact two-sided sign test at alpha 0.05, with the median paired change above zero.

The 105% cutoff was picked after seeing this data, so treat the comparison as exploratory. Deterministic.
"""
import glob
import json
import math
import os
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from benchsane.bench import sign_p

RUNS, CUTOFF = 10, 1.05


def simple(trial):
    return st.median(b for _, b in trial) / st.median(a for a, _ in trial) > CUTOFF


def benchsane(trial):
    logs = [math.log(b / a) for a, b in trial]
    return sign_p(logs) < 0.05 and st.median(logs) > 0


def main(root):
    trials = {}
    for f in sorted(glob.glob(os.path.join(root, "*", "*", "calibration.json"))):
        label = os.path.basename(os.path.dirname(f)).rsplit("-", 1)[0]
        with open(f) as fh:
            for kind, ts in json.load(fh)["trials"].items():
                trials.setdefault(label, {}).setdefault(kind, []).extend(t[:RUNS] for t in ts)
    print(f"Called slower, {RUNS} pairs in one job. Simple rule: median over {CUTOFF * 100:.0f}% of base. benchsane: exact sign test.")
    for label, kinds in sorted(trials.items()):
        for kind, name in (("aa", "no change"), ("0.05", "planted 5%"), ("0.1", "planted 10%")):
            ts = kinds[kind]
            for rule, call in (("simple rule", simple), ("benchsane", benchsane)):
                hits = sum(map(call, ts))
                print(f"{label}, {name}, {rule}: {hits}/{len(ts)} = {hits / len(ts) * 100:.1f}%")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
