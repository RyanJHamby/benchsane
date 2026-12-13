# SPDX-License-Identifier: Apache-2.0
"""Sample-size planning: how many randomized blocks a paired A/B needs to detect a given effect.

The noise model is empirical. Paired log-ratios come from A/A data you already have (an `ab --aa`
samples.json, or the A/A trials in a calibration.json), centred on zero. Each simulated experiment
draws n of them with replacement, adds the target effect, and applies the same interval `ab` uses.
Power is the share of experiments that call the change in the right direction.
"""
from __future__ import annotations

import math
import random
import statistics as st

from . import formats
from .calibrate import SCHEMA_CALIBRATION
from .stats import sign_ci

SCHEMA_PLAN = "benchsane.plan/v1"


def noise_from(doc):
    """Centred paired log-ratios from a result (A/A or A/B) or a calibration file's A/A trials."""
    schema = doc.get("schema")
    if schema == formats.SCHEMA_RESULT:
        base, cand = doc["arms"]["baseline"], doc["arms"]["candidate"]
        metric = formats.PRIMARY_METRIC
        logs = [math.log(y[metric] / x[metric]) for x, y in zip(doc["samples"][base], doc["samples"][cand])]
        source = f"{'A/A' if doc.get('mode') == 'aa' else 'A/B'} result, {len(logs)} blocks"
    elif schema == SCHEMA_CALIBRATION:
        # Pooled and centred once, not per trial: per-trial centring hides the bias between trials and made
        # simulated power 3-7 points too optimistic against the planted trials of the Dec 2026 calibration.
        logs = [math.log(b / a) for trial in doc["trials"].get("aa", []) for a, b in trial]
        source = f"calibration A/A, {len(doc['trials'].get('aa', []))} trials"
    else:
        raise ValueError(f"can't plan from schema {schema!r}; give an ab samples.json or a calibration.json")
    if len(logs) < 10:
        raise ValueError(f"only {len(logs)} paired blocks; record at least 10 (ab --aa --runs 30) to estimate noise")
    centre = st.median(logs)
    return [x - centre for x in logs], source


def power(noise, effect, n, level=0.95, sims=2000, seed=1):
    """Share of simulated n-block experiments whose sign interval calls a slowdown of `effect` slower."""
    rng = random.Random(seed)
    shift = math.log1p(effect)
    hits = 0
    for _ in range(sims):
        lo, _hi, _ = sign_ci([x + shift for x in rng.choices(noise, k=n)], level)
        hits += lo > 0
    return hits / sims


def _next(n):
    return n + 2 if n < 40 else (n + 5 if n < 100 else n + 25)


def blocks_needed(noise, effect, level=0.95, target=0.8, max_runs=400, sims=2000, seed=1):
    """Smallest n on the search grid with power >= target at n and at the next grid point.

    The sign interval's coverage moves in steps, so power isn't monotone in n; requiring two grid
    points in a row keeps the answer from landing on a lucky step.
    """
    curve, hit = [], None
    n = 6
    while n <= max_runs:
        p = power(noise, effect, n, level, sims, seed)
        curve.append({"runs": n, "power": p})
        if p >= target:
            if hit is not None:
                return hit, curve
            hit = n
        else:
            hit = None
        n = _next(n)
    return None, curve


def make_plan(docs, effect, level=0.95, target=0.8, max_runs=400, sims=2000, seed=1):
    noise, sources = [], []
    for d in docs:
        logs, src = noise_from(d)
        noise += logs
        sources.append(src)
    if effect <= 0:
        raise ValueError("--effect must be a positive fraction, e.g. 0.05 for 5%")
    n, curve = blocks_needed(noise, effect, level, target, max_runs, sims, seed)
    spread = st.median(abs(x) for x in noise)
    return {
        "schema": SCHEMA_PLAN, "tool": formats.tool(), "created_at": formats.now(),
        "inputs": {"sources": [f"{s} (x{sources.count(s)})" if sources.count(s) > 1 else s for s in dict.fromkeys(sources)], "pairs": len(noise), "noise_mad_percent": (math.exp(spread) - 1) * 100},
        "design": {"effect": effect, "level": level, "target_power": target, "ci_method": "sign_test_exact",
                   "simulations": sims, "seed": seed, "max_runs": max_runs},
        "runs_needed": n,
        "curve": curve,
    }


def render(p):
    d, i = p["design"], p["inputs"]
    pct = f"{d['effect'] * 100:g}%"
    if p["runs_needed"] is None:
        head = (f"No run count up to {d['max_runs']} detects a {pct} change {round(d['target_power'] * 100)}% of the time "
                "on this noise. Quiet the machine (benchsane doctor), lengthen each run, or target a bigger effect.")
    else:
        head = (f"Use **{p['runs_needed']} blocks** to detect a {pct} change {round(d['target_power'] * 100)}% of the time "
                f"at the {round(d['level'] * 100)}% level.")
    lines = ["# benchsane: plan", "", head, "", "| Blocks | Power |", "|---:|---:|"]
    lines += [f"| {c['runs']} | {c['power'] * 100:.1f}% |" for c in p["curve"]]
    lines += ["", "## Method", "",
              f"- Noise: {'; '.join(i['sources'])} ({i['pairs']} paired log-ratios, median absolute deviation about {i['noise_mad_percent']:.2f}%).",
              f"- {d['simulations']} simulated experiments per row, resampling that noise and adding the effect; seed {d['seed']}.",
              "- Interval: exact sign test on the median paired ratio, as `ab` uses by default.",
              "- Assumes blocks are independent and the noise you measured is the noise you'll get. Plan from an A/A run of the same command on the same machine.",
              ""]
    return "\n".join(lines)
