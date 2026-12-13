# SPDX-License-Identifier: Apache-2.0
"""Blind scoring of a calibration run for the pre-registered held-out check (journal/decisions.md, 2026-12-13).

    python scripts/blind_score.py DIR OUT_DIR

1. Every trial in DIR gets a random id (seeded shuffle). The scorer writes OUT_DIR/blinded_trials.json with only
   ids and paired times, and OUT_DIR/key.json with id -> runner label and kind (A/A or planted effect).
2. The scorer reads blinded_trials.json alone and calls each trial with the frozen method: the exact two-sided
   sign test (benchsane.bench.sign_p) at alpha 0.05 on the first 10 and on all 30 pairs, keeping the direction.
   The calls go to OUT_DIR/calls.json before the key is opened.
3. The key is joined back, and rates get two-sided 95% Clopper-Pearson intervals (exact, from the beta
   distribution via the regularized incomplete beta function, implemented here so no dependency is needed).
"""
import glob
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from benchsane.bench import sign_p

ALPHA = 0.05


def blind(root, out):
    trials, key = [], {}
    for f in sorted(glob.glob(os.path.join(root, "*", "*", "calibration.json"))):
        with open(f) as fh:
            d = json.load(fh)
        runner = os.path.basename(os.path.dirname(f)).rsplit("-", 1)[0]
        for kind, ts in d["trials"].items():
            for t in ts:
                trials.append((runner, kind, t))
    order = list(range(len(trials)))
    random.Random(20261213).shuffle(order)
    blinded = {}
    for new_id, i in enumerate(order):
        tid = f"t{new_id:06d}"
        runner, kind, t = trials[i]
        blinded[tid] = t
        key[tid] = {"runner": runner, "kind": kind}
    with open(os.path.join(out, "blinded_trials.json"), "w") as f:
        json.dump(blinded, f)
    with open(os.path.join(out, "key.json"), "w") as f:
        json.dump(key, f)


def score(out):
    with open(os.path.join(out, "blinded_trials.json")) as f:
        blinded = json.load(f)  # ids and times only: no runner, no kind
    calls = {}
    for tid, pairs in blinded.items():
        row = {}
        for n in (10, 30):
            lr = [math.log(h / b) for b, h in pairs[:n]]
            p = sign_p(lr)
            pos, neg = sum(x > 0 for x in lr), sum(x < 0 for x in lr)
            row[str(n)] = 0 if p >= ALPHA else (1 if pos > neg else -1)
        calls[tid] = row
    with open(os.path.join(out, "calls.json"), "w") as f:
        json.dump(calls, f)


def _betainc(a, b, x):
    """Regularized incomplete beta I_x(a, b), continued fraction (Numerical Recipes, Lentz)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    if x > (a + 1) / (a + b + 2):
        return 1.0 - _betainc(b, a, 1.0 - x)
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log1p(-x)) / a
    c, d, f = 1.0, 0.0, 1.0
    for i in range(1, 400):
        m = i // 2
        num = 1.0 if i == 1 else (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)) if i % 2 == 1 else
                                  -((a + m) * (a + b + m) * x) / ((a + 2 * m) * (a + 2 * m + 1)))
        if i == 1:
            num = 1.0
        d = 1.0 + num * d
        d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
        c = 1.0 + num / c if abs(c) > 1e-300 else 1.0 + num / 1e-300
        f *= c * d
        if abs(c * d - 1.0) < 1e-15:
            break
    return front * (f - 1.0)


def _beta_ppf(q, a, b):
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _betainc(a, b, mid) < q else (lo, mid)
    return (lo + hi) / 2


def clopper_pearson(k, n):
    lo = 0.0 if k == 0 else _beta_ppf(0.025, k, n - k + 1)
    hi = 1.0 if k == n else _beta_ppf(0.975, k + 1, n - k)
    return lo, hi


def join(out):
    with open(os.path.join(out, "calls.json")) as f:
        calls = json.load(f)
    with open(os.path.join(out, "key.json")) as f:
        key = json.load(f)
    rows = {}
    for tid, c in calls.items():
        k = key[tid]
        for n, call in c.items():
            r = rows.setdefault((k["runner"], k["kind"], n), [0, 0])
            r[0] += (call != 0) if k["kind"] == "aa" else (call == 1)
            r[1] += 1
    result = {}
    for (runner, kind, n), (hits, total) in sorted(rows.items()):
        lo, hi = clopper_pearson(hits, total)
        result[f"{runner}|{kind}|{n}"] = {"hits": hits, "trials": total, "rate": hits / total, "cp95": [lo, hi]}
    with open(os.path.join(out, "rates.json"), "w") as f:
        json.dump(result, f, indent=1)
    return result


def main(root, out):
    os.makedirs(out, exist_ok=True)
    blind(root, out)
    score(out)
    for name, r in join(out).items():
        runner, kind, n = name.split("|")
        what = "false alarms, no change" if kind == "aa" else f"planted {float(kind) * 100:g}% caught"
        print(f"{runner:17} {n:>2} runs  {what:24} {r['hits']:>4}/{r['trials']:<4} = {r['rate'] * 100:5.1f}%"
              f"  CP95 [{r['cp95'][0] * 100:.1f}, {r['cp95'][1] * 100:.1f}]")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
