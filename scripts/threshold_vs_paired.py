"""How often does a threshold alert fire when nothing changed, compared with benchsane's paired test?

Input: the raw artifacts of a `benchsane calibrate` workflow run (each shard is a separate GitHub job, so a
separate VM). Usage:  python scripts/threshold_vs_paired.py DIR_WITH_SHARDS

Threshold method, modelled on github-action-benchmark: one job's reported value for a benchmark
(here, the median of that trial's 30 runs) is compared with a stored value from a *different* job on
the same runner label, and an alert fires when current / stored > threshold. Each shard sizes its loop to
~100 ms, so times are put on one scale as seconds per iteration after subtracting measured process startup.

Paired method (benchsane bench, one benchmark): the first n paired runs of the same trial, base and
head interleaved in one job, and the two-sided exact sign test at alpha 0.05.
"""
import glob
import json
import math
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from benchsane.bench import sign_p

THRESHOLDS = (1.05, 1.10, 1.20, 1.50, 2.00)


def load(root):
    shards = {}
    for f in sorted(glob.glob(os.path.join(root, "*", "*", "calibration.json"))):
        with open(f) as fh:
            d = json.load(fh)
        runner = os.path.basename(os.path.dirname(f)).rsplit("-", 1)[0]
        shards.setdefault(runner, []).append(d)
    return shards


def per_iter(t, d):
    return (t - d["design"]["startup_seconds"]) / d["design"]["iterations"]


def main(root):
    rng = random.Random(0)
    print(f"Source: {root}\n")
    for runner, shards in sorted(load(root).items()):
        iters = [d["design"]["iterations"] for d in shards]
        # one reported value per A/A trial: the median of its 30 baseline runs, per iteration
        values = [[st.median(per_iter(a, d) for a, _ in trial) for trial in d["trials"]["aa"]] for d in shards]
        cross = [(x, y) for i, vi in enumerate(values) for j, vj in enumerate(values) if i != j for x in vi for y in vj]
        sample = rng.sample(cross, min(200_000, len(cross)))
        speeds = [st.median(v) for v in values]
        print(f"## {runner}: {len(shards)} jobs, {sum(len(v) for v in values)} A/A trials")
        print(f"Loop iterations that fit in ~100 ms, by job: {min(iters):,} to {max(iters):,} ({max(iters) / min(iters):.2f}x)")
        threshold_ok = min(speeds) > 0
        if threshold_ok:
            print(f"Median time per iteration, by job: spread {max(speeds) / min(speeds):.2f}x between the fastest and slowest job\n")
            print("No change, threshold on a value stored from another job (false alerts):")
        else:
            print("Measured process startup is as large as the sized loop on this runner, so times can't be put on one scale"
                  " across jobs; threshold rows skipped.\n")
        for t in THRESHOLDS if threshold_ok else ():
            print(f"  alert at {t * 100:.0f}%: {sum(y / x > t for x, y in sample) / len(sample) * 100:.1f}%")
        for n in (10, 30):
            fa = [sign_p([math.log(b / a) for a, b in trial[:n]]) < 0.05 for d in shards for trial in d["trials"]["aa"]]
            print(f"No change, benchsane paired sign test, {n} runs: {sum(fa)}/{len(fa)} = {sum(fa) / len(fa) * 100:.1f}% (two-sided, alpha 5%)")
        print()
        for eff in ("0.05", "0.1"):
            planted = [(d, trial) for d in shards for trial in d["trials"].get(eff, [])]
            if not planted:
                continue
            stored = [x for v in values for x in v]
            hits = {t: 0 for t in THRESHOLDS}
            total = 0
            for d, trial in planted:
                cur = st.median(per_iter(b, d) for _, b in trial)
                for x in rng.sample(stored, 200):
                    total += 1
                    for t in THRESHOLDS:
                        hits[t] += cur / x > t
            if threshold_ok:
                print(f"Planted {float(eff) * 100:.0f}% slowdown, threshold vs another job's stored value (detected):")
            for t in THRESHOLDS if threshold_ok else ():
                print(f"  alert at {t * 100:.0f}%: {hits[t] / total * 100:.1f}%")
            for n in (10, 30):
                logsets = [[math.log(b / a) for a, b in trial[:n]] for _, trial in planted]
                det = [sign_p(logs) < 0.05 and st.median(logs) > 0 for logs in logsets]
                print(f"Planted {float(eff) * 100:.0f}%, benchsane paired, {n} runs: {sum(det)}/{len(det)} = {sum(det) / len(det) * 100:.1f}% detected")
            print()


if __name__ == "__main__":
    main(sys.argv[1])
