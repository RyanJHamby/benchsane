# SPDX-License-Identifier: Apache-2.0
"""METHODOLOGY section 6: pooled calibration rates per runner label, re-scored with the exact sign interval.

Input: the raw artifacts of a `benchsane calibrate` workflow run. Usage:  python scripts/methodology_table.py DIR
For each runner label, every shard's trials are pooled and scored with calibrate.score at 30 blocks:
A/A false alarms (the 99% interval excludes 1), planted-5% detection (the 95% interval says slower), and the
smallest effective change detected 80% of the time at 95%, interpolated between the planted effects.
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from benchsane.calibrate import score


def main(root):
    pooled = {}
    for f in sorted(glob.glob(os.path.join(root, "*", "*", "calibration.json"))):
        with open(f) as fh:
            d = json.load(fh)
        runner = os.path.basename(os.path.dirname(f)).rsplit("-", 1)[0]
        for kind, ts in d["trials"].items():
            pooled.setdefault(runner, {}).setdefault(kind, []).extend(ts)
    print(f"Source: {root}\n")
    print("| Runner | A/A false alarms at 99% | Planted 5% slowdown detected at 95% | Smallest change detected 80% of the time (95%) |")
    print("|---|---|---|---|")
    for runner, trials in sorted(pooled.items()):
        r = score(trials, levels=(0.95, 0.99), method="sign")
        row = r["by_n"][str(r["runs"])]
        fa = row["aa"]["0.99"]
        p5 = next(e for e in row["effects"] if abs(e["nominal"] - 0.05) < 1e-9)
        mde = row["mde_80"]["0.95"]
        print(f"| {runner} | {fa['hits']}/{fa['trials']} ({fa['rate'] * 100:.1f}%) | "
              f"{p5['power']['0.95']['rate'] * 100:.1f}% (effective {p5['effective'] * 100:.1f}%) | "
              f"{'-' if mde is None else f'{mde * 100:.1f}%'} |")


if __name__ == "__main__":
    main(sys.argv[1])
