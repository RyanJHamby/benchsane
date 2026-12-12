"""Measure how often `ab`'s paired analysis is wrong on this host, instead of assuming it.

Two kinds of trial, each a full randomized-block run in fresh processes:

- A/A: both arms run the same workload. Any trial whose interval excludes 1 is a false positive.
- Planted: the candidate runs the workload (1 + e) times longer. A trial that calls it slower is a detection.

Raw paired samples are kept, so the statistic can be changed later and re-scored on the same data.
"""
from __future__ import annotations

import json
import os
import random
import statistics as st
import sys
import time

from . import formats
from .ab import _run_once
from .capture import capture
from .stats import ratio_ci, wilson

SCHEMA_CALIBRATION = "benchsane.calibration/v1"
WORKLOAD = "import sys\nx = 0\nfor i in range(int(sys.argv[1])):\n    x += i * i\n"
DEFAULT_EFFECTS = (0.01, 0.02, 0.05, 0.10)
DEFAULT_LEVELS = (0.95, 0.99)


def workload_argv(iterations):
    return [sys.executable, "-c", WORKLOAD, str(int(iterations))]


def _median_time(iterations, reps):
    return st.median(_run_once(workload_argv(iterations), False, dict(os.environ))["process.wall_time"] for _ in range(reps))


def size_workload(target_seconds, probe_iterations=100_000, reps=5, max_probe=10**9):
    """Pick an iteration count whose loop takes about target_seconds; also return interpreter startup time.

    The probe grows until the loop clearly outlasts startup jitter, so a noisy host can't make a
    tiny probe look free and inflate the iteration count.
    """
    startup = _median_time(0, reps)
    floor = max(target_seconds / 2, 0.02)
    while True:
        loop = _median_time(probe_iterations, reps) - startup
        if loop >= floor or probe_iterations >= max_probe:
            break
        probe_iterations *= 4
    iterations = max(1, round(probe_iterations * target_seconds / max(loop, 1e-6)))
    return iterations, startup


def run_trial(iterations, effect, runs, warmup, rng):
    """One randomized-block trial. Returns [[baseline, candidate], ...] wall times, one pair per block."""
    argv = {"baseline": workload_argv(iterations), "candidate": workload_argv(round(iterations * (1 + effect)))}
    env = dict(os.environ)
    for _ in range(warmup):
        for arm in argv:
            _run_once(argv[arm], False, env)
    pairs = []
    for _ in range(runs):
        order = list(argv)
        rng.shuffle(order)
        t = {arm: _run_once(argv[arm], False, env)["process.wall_time"] for arm in order}
        pairs.append([t["baseline"], t["candidate"]])
    return pairs


CI_METHODS = {"bootstrap": "percentile_bootstrap", "sign": "sign_test_exact"}


def _call(pairs, level, resamples, seed, method="bootstrap"):
    a, b = [p[0] for p in pairs], [p[1] for p in pairs]
    ci = ratio_ci(a, b, paired=True, level=level, resamples=resamples, seed=seed, method=method)
    if ci["lo"] <= 1 <= ci["hi"]:
        return "none", ci
    return ("slower" if ci["lo"] > 1 else "faster"), ci


def _rate(hits, n):
    lo, hi = wilson(hits, n)
    return {"trials": n, "hits": hits, "rate": hits / n if n else None, "wilson_95": [lo, hi]}


def _subsample(pairs, n):
    return pairs[:n] if n else pairs


def score(trials, levels=DEFAULT_LEVELS, resamples=2000, n_values=None, method="bootstrap"):
    """Turn raw trials into rates. `trials` maps "aa" and effect strings like "0.05" to lists of trials.

    A/A hits are false positives (interval excludes 1 in either direction). Planted hits are trials
    called slower, which is the true direction. n_values re-scores using only the first n blocks.
    """
    runs = min((len(t) for ts in trials.values() for t in ts), default=0)
    n_values = sorted({n for n in (n_values or []) if 0 < n < runs} | {runs})
    out = {"by_n": {}}
    for n in n_values:
        row = {"aa": {}, "effects": []}
        for level in levels:
            calls = [_call(_subsample(t, n), level, resamples, seed=i, method=method)[0] for i, t in enumerate(trials.get("aa", []))]
            row["aa"][str(level)] = _rate(sum(c != "none" for c in calls), len(calls))
        for key in sorted((k for k in trials if k != "aa"), key=float):
            ts = trials[key]
            points, power = [], {}
            for level in levels:
                calls = []
                for i, t in enumerate(ts):
                    call, ci = _call(_subsample(t, n), level, resamples, seed=i, method=method)
                    calls.append(call)
                    if level == levels[0]:
                        points.append(ci["ratio"] - 1)
                power[str(level)] = _rate(sum(c == "slower" for c in calls), len(calls))
            row["effects"].append({"nominal": float(key), "effective": st.median(points) if points else None, "power": power})
        row["mde_80"] = {str(level): minimum_detectable(row["effects"], str(level)) for level in levels}
        out["by_n"][str(n)] = row
    out["runs"] = runs
    return out


def minimum_detectable(effects, level, power=0.8):
    """Smallest effective effect with at least `power`, linearly interpolated between planted effects."""
    pts = sorted((e["effective"], e["power"][level]["rate"]) for e in effects if e["effective"] is not None)
    prev = (0.0, 0.0)
    for eff, p in pts:
        if p >= power:
            (e0, p0) = prev
            if p == p0:
                return eff
            return e0 + (eff - e0) * (power - p0) / (p - p0)
        prev = (eff, p)
    return None


def calibrate(trials=50, runs=30, warmup=2, effects=DEFAULT_EFFECTS, target_seconds=0.1, levels=DEFAULT_LEVELS,
              n_values=(10, 20), seed=None, resamples=2000, out=None, progress=None, method="bootstrap"):
    seed = seed if seed is not None else random.SystemRandom().randrange(2**31)
    rng = random.Random(seed)
    env = capture()
    iterations, startup = size_workload(target_seconds)
    plan = [("aa", 0.0)] * trials + [(f"{e:g}", e) for e in effects for _ in range(trials)]
    rng.shuffle(plan)  # spread drift across kinds of trial instead of running all A/A first
    raw = {"aa": [], **{f"{e:g}": [] for e in effects}}
    started = time.time()
    for i, (key, effect) in enumerate(plan):
        raw[key].append(run_trial(iterations, effect, runs, warmup, rng))
        if progress:
            progress(i + 1, len(plan))
    result = {
        "schema": SCHEMA_CALIBRATION, "tool": formats.tool(), "created_at": formats.now(),
        "design": {"workload": "python_loop", "target_seconds": target_seconds, "iterations": iterations,
                   "startup_seconds": startup, "trials": trials, "runs": runs, "warmup_rounds": warmup,
                   "effects": list(effects), "levels": list(levels), "statistic": "median_of_paired_ratios",
                   "ci_method": CI_METHODS[method], "resamples": resamples, "seed": seed},
        "results": score(raw, levels, resamples, n_values, method),
        "elapsed_seconds": round(time.time() - started, 3),
        "trials": raw,
    }
    if out:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "calibration.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)
        with open(os.path.join(out, "env.json"), "w", encoding="utf-8") as f:
            json.dump(env, f, indent=1)
        with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
            f.write(render_report(result, env))
    return result, env


def rescore(result, levels=None, resamples=None, n_values=None, method=None):
    """Re-score saved trials, for example with another confidence level, interval method or fewer blocks."""
    d = result["design"]
    levels = tuple(levels or d["levels"])
    resamples = resamples or d["resamples"]
    method = method or {v: k for k, v in CI_METHODS.items()}[d["ci_method"]]
    new = dict(result, results=score(result["trials"], levels, resamples, n_values, method), created_at=formats.now(), tool=formats.tool())
    new["design"] = dict(d, levels=list(levels), resamples=resamples, ci_method=CI_METHODS[method])
    return new


def merge(results):
    """Pool trials from several calibration files, such as CI shards on one runner type."""
    if not results:
        raise ValueError("nothing to merge")
    keys = {tuple(sorted(r["trials"])) for r in results}
    if len(keys) != 1:
        raise ValueError("calibration files planted different effects; can't pool them")
    first = results[0]
    trials = {k: [t for r in results for t in r["trials"][k]] for k in first["trials"]}
    design = dict(first["design"], trials=sum(r["design"]["trials"] for r in results), merged_from=len(results),
                  iterations=first["design"]["iterations"], seed=first["design"]["seed"])
    return dict(first, design=design, trials=trials)


def _pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def render_report(r, env=None):
    d, res = r["design"], r["results"]
    lines = ["# benchsane: calibration", "",
             "How often `ab`'s paired analysis gave a wrong answer on this host, measured with A/A runs and planted slowdowns.", ""]
    for n, row in sorted(res["by_n"].items(), key=lambda kv: int(kv[0])):
        lines += [f"## n = {n} blocks per trial", "", "| Level | A/A false positives | 95% interval | Min. detectable effect (80% power) |", "|---|---:|---:|---:|"]
        for level in d["levels"]:
            a = row["aa"][str(level)]
            lo, hi = a["wilson_95"]
            lines.append(f"| {round(level * 100)}% | {a['hits']}/{a['trials']} ({_pct(a['rate'])}) | {_pct(lo)} to {_pct(hi)} | {_pct(row['mde_80'][str(level)])} |")
        lines += ["", "| Planted (nominal) | Effective | " + " | ".join(f"Power at {round(lv * 100)}%" for lv in d["levels"]) + " |",
                  "|---:|---:|" + "---:|" * len(d["levels"])]
        for e in row["effects"]:
            cells = " | ".join(f"{e['power'][str(lv)]['hits']}/{e['power'][str(lv)]['trials']} ({_pct(e['power'][str(lv)]['rate'])})" for lv in d["levels"])
            lines.append(f"| {_pct(e['nominal'])} | {_pct(e['effective'])} | {cells} |")
        lines.append("")
    lines += ["## Method", "",
              f"- Workload: a Python loop of {d['iterations']} iterations in a fresh process, sized to about {d['target_seconds'] * 1000:g} ms. "
              f"Interpreter startup took about {formats.fmt_value(d['startup_seconds'])}, which dilutes planted effects; the effective column is the measured median.",
              f"- {d['trials']} trials per kind, {d['runs']} randomized blocks each, {d['warmup_rounds']} warmup round(s), kinds of trial shuffled together, seed {d['seed']}",
              f"- Statistic: {d['statistic'].replace('_', ' ')}, " + (f"{d['ci_method'].replace('_', ' ')} with {d['resamples']} resamples"
                                                                       if d["ci_method"] == "percentile_bootstrap" else "exact sign-test (order-statistic) interval"),
              "- A false positive is an A/A trial whose interval excludes 1. Power is the share of planted trials called slower.",
              "- Smaller n values re-score the first n blocks of the same trials. Intervals on rates are Wilson 95%."]
    if env:
        lines += ["", "## Host", "", f"- {formats.host_line(env)}", f"- Host grade: **{env.get('grade')}**", f"- Captured: {env.get('captured_at')}"]
    lines += ["", "## Data", "", f"Generated {r['created_at']} by {r['tool']}. Raw paired samples: `calibration.json` ({r['schema']}).", ""]
    return "\n".join(lines)
