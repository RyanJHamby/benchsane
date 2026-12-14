# SPDX-License-Identifier: Apache-2.0
"""The regression ledger: add up what every merged change did, so small regressions that no single gate can see
still reach a verdict.

Each `bench` run of a merged change (its first parent against it, on one runner) becomes a ledger entry: per
benchmark, the median paired log-ratio d (positive = worse) and its standard error s, from a seeded bootstrap of the
median. Entries come from separate jobs, so their errors are independent, and the cumulative drift over K entries is

    D = d_1 + ... + d_K,   S = sqrt(s_1^2 + ... + s_K^2),   drift = exp(D) - 1, interval exp(D -+ z S) - 1.

A slowdown is flagged when the one-sided test of D <= 0 rejects at alpha; a budget B is exceeded when the one-sided
test of D <= log(1 + B) rejects at alpha, with Holm's correction across benchmarks. A single entry can't do this: a
0.5% change sits inside one run's noise. Fifty of them add up to 28% while the noise grows only with sqrt(K).

The method is pre-registered in journal/decisions.md (2026-12-14, pre-registration of the ledger test) and checked on runner data by
scripts/ledger_check.py before any number from it is published.
"""
from __future__ import annotations

import math
import random
import statistics as st
from collections.abc import Iterable, Sequence
from typing import Any

SCHEMA_ENTRY = "benchsane.ledger-entry/v1"
RESAMPLES = 2000
SEED = 1


def median_se(logs: Sequence[float], resamples: int = RESAMPLES, seed: int = SEED) -> float:
    """Standard error of the median of `logs`: the standard deviation of `resamples` bootstrap medians.
    Seeded, so the same values always give the same number."""
    if len(logs) < 2:
        raise ValueError("a standard error needs at least 2 paired runs")
    rng = random.Random(seed)
    meds = [st.median(rng.choices(logs, k=len(logs))) for _ in range(resamples)]
    return st.pstdev(meds)


def _upper_p(z: float) -> float:
    """One-sided p-value P(Z >= z) for a standard normal."""
    return 0.5 * math.erfc(z / math.sqrt(2))


def combine(ds: Sequence[float], ss: Sequence[float], alpha: float = 0.05, budget: float | None = None) -> dict[str, Any]:
    """Cumulative drift from per-entry estimates `ds` (log-ratios, positive = worse) and standard errors `ss`."""
    if len(ds) != len(ss) or not ds:
        raise ValueError("combine needs one standard error per estimate, and at least one entry")
    total, se = math.fsum(ds), math.sqrt(math.fsum(s * s for s in ss))
    z = st.NormalDist().inv_cdf(1 - alpha / 2)

    def p_above(threshold: float) -> float:
        if se == 0:
            return 0.0 if total > threshold else 1.0
        return _upper_p((total - threshold) / se)

    out: dict[str, Any] = {"entries": len(ds), "log_drift": total, "se": se, "drift": math.expm1(total),
                           "ci": [math.expm1(total - z * se), math.expm1(total + z * se)], "ci_level": 1 - alpha,
                           "p_slower": p_above(0.0)}
    out["slower"] = out["p_slower"] < alpha
    if budget is not None:
        out["budget"] = budget
        out["p_over_budget"] = p_above(math.log1p(budget))
    return out


def entry(bench_record: dict[str, Any], run_id: str | None = None) -> dict[str, Any]:
    """A ledger entry from a `bench` record of one merged change (base = its first parent)."""
    if bench_record.get("mode") != "ab":
        raise ValueError("only a base-vs-head bench run can go in the ledger, not an A/A run")
    benches = {}
    for b in bench_record["benchmarks"]:
        raw = bench_record["raw"][b["name"]]
        sign = -1 if b["bigger_is_better"] else 1
        logs = [sign * math.log(h / x) for x, h in zip(raw["base"], raw["head"])]
        benches[b["name"]] = {"unit": b["unit"], "bigger_is_better": b["bigger_is_better"], "n": len(logs),
                              "d": st.median(logs), "s": median_se(logs)}
    return {"schema": SCHEMA_ENTRY, "refs": dict(bench_record["refs"]), "created_at": bench_record["created_at"],
            "run_id": run_id, "blocks": bench_record["design"]["blocks"], "benchmarks": benches}


def holm(pvalues: Sequence[float]) -> list[float]:
    """Holm-adjusted p-values, in input order."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adj, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adj[i] = running
    return adj


def status(entries: Iterable[dict[str, Any]], alpha: float = 0.05, budget: float | None = None) -> dict[str, Any]:
    """Cumulative drift per benchmark over `entries`, with Holm-corrected slower and over-budget calls across benchmarks.
    A benchmark counts over the entries it appears in."""
    per: dict[str, dict[str, list[float]]] = {}
    meta: dict[str, dict[str, Any]] = {}
    entries = list(entries)
    for e in entries:
        for name, b in e["benchmarks"].items():
            acc = per.setdefault(name, {"d": [], "s": []})
            acc["d"].append(b["d"])
            acc["s"].append(b["s"])
            meta[name] = {"unit": b["unit"], "bigger_is_better": b["bigger_is_better"]}
    rows = []
    for name in sorted(per):
        r = combine(per[name]["d"], per[name]["s"], alpha, budget)
        rows.append({"name": name, **meta[name], **r})
    for r, p in zip(rows, holm([r["p_slower"] for r in rows])):
        r["p_slower_holm"], r["slower"] = p, p < alpha
    if budget is not None:
        for r, p in zip(rows, holm([r["p_over_budget"] for r in rows])):
            r["p_over_budget_holm"], r["over_budget"] = p, p < alpha
    return {"entries": len(entries), "alpha": alpha, "budget": budget, "benchmarks": rows,
            "slower": [r["name"] for r in rows if r["slower"]],
            "over_budget": [r["name"] for r in rows if r.get("over_budget")] if budget is not None else None}
