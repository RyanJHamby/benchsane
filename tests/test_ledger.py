"""The regression ledger's cumulative-drift estimator (src/benchsane/ledger.py)."""
import math
import random

import pytest

from benchsane import ledger


def test_median_se_is_seeded_and_tracks_noise():
    rng = random.Random(3)
    quiet = [rng.gauss(0, 0.01) for _ in range(16)]
    loud = [10 * x for x in quiet]
    assert ledger.median_se(quiet) == ledger.median_se(list(quiet))  # same values, same number
    assert ledger.median_se(loud) == pytest.approx(10 * ledger.median_se(quiet), rel=1e-9)
    assert ledger.median_se([0.0] * 10) == 0.0
    with pytest.raises(ValueError):
        ledger.median_se([0.1])


def test_combine_sums_estimates_and_adds_variances():
    r = ledger.combine([0.01, 0.02, -0.005], [0.003, 0.004, 0.012], alpha=0.05, budget=0.02)
    assert r["entries"] == 3 and r["log_drift"] == pytest.approx(0.025)
    assert r["se"] == pytest.approx(math.sqrt(0.003**2 + 0.004**2 + 0.012**2))
    assert r["drift"] == pytest.approx(math.expm1(0.025))
    lo, hi = r["ci"]
    assert lo < r["drift"] < hi and r["ci_level"] == 0.95
    z = 0.025 / r["se"]
    assert r["p_slower"] == pytest.approx(0.5 * math.erfc(z / math.sqrt(2)))
    assert r["slower"] == (r["p_slower"] < 0.05)
    assert r["p_over_budget"] > r["p_slower"]  # harder to exceed 2% than to exceed 0
    assert "p_over_budget" not in ledger.combine([0.01], [0.01])


def test_combine_with_zero_error_and_bad_input():
    assert ledger.combine([0.0, 0.0], [0.0, 0.0])["p_slower"] == 1.0
    assert ledger.combine([0.01], [0.0])["slower"] is True
    with pytest.raises(ValueError):
        ledger.combine([0.01, 0.02], [0.01])
    with pytest.raises(ValueError):
        ledger.combine([], [])


def bench_record(base, head, bigger=False, mode="ab", name="BenchmarkA"):
    return {"mode": mode, "refs": {"base": "a" * 40, "head": "b" * 40}, "created_at": "2026-12-14T00:00:00Z",
            "design": {"blocks": len(base)},
            "benchmarks": [{"name": name, "unit": "ns/op", "bigger_is_better": bigger}],
            "raw": {name: {"base": base, "head": head}}}


def test_entry_from_a_bench_record_points_worse_upward():
    base = [100.0 + i for i in range(10)]
    slower = ledger.entry(bench_record(base, [b * 1.05 for b in base]), run_id="bsr_x")
    b = slower["benchmarks"]["BenchmarkA"]
    assert slower["schema"] == ledger.SCHEMA_ENTRY and slower["run_id"] == "bsr_x" and slower["blocks"] == 10
    assert b["d"] == pytest.approx(math.log(1.05)) and b["n"] == 10 and b["s"] == pytest.approx(0, abs=1e-12)
    more_throughput = ledger.entry(bench_record(base, [x * 1.05 for x in base], bigger=True))
    assert more_throughput["benchmarks"]["BenchmarkA"]["d"] == pytest.approx(-math.log(1.05))  # better, so negative
    with pytest.raises(ValueError):
        ledger.entry(bench_record(base, base, mode="aa"))


def entry(d, s, name="b"):
    return {"benchmarks": {name: {"unit": "ns/op", "bigger_is_better": False, "d": d, "s": s}}}


def test_status_holm_budget_and_partial_benchmarks():
    entries = [entry(0.01, 0.002, "creeps") for _ in range(10)] + [entry(0.0, 0.01, "steady") for _ in range(3)]
    st = ledger.status(entries, alpha=0.05, budget=0.05)
    by = {r["name"]: r for r in st["benchmarks"]}
    assert st["entries"] == 13 and by["creeps"]["entries"] == 10 and by["steady"]["entries"] == 3
    assert st["slower"] == ["creeps"] and st["over_budget"] == ["creeps"]  # 10.5% cumulative against a 5% budget
    assert by["creeps"]["p_slower_holm"] >= by["creeps"]["p_slower"]
    assert ledger.status(entries)["over_budget"] is None


def test_holm_matches_hand_computation():
    assert ledger.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_chains_hold_false_alarms_and_catch_creep():
    """Simulated merges with skewed heavy-tailed noise: no change stays at or under 5% one-sided; a +0.5% creep per
    merge, invisible to a per-merge test, is caught over 50 merges."""
    rng = random.Random(11)

    def merge(shift):
        return [shift + rng.gauss(0, 0.03) + (rng.expovariate(30) if rng.random() < 0.15 else 0) for _ in range(16)]

    def chain(shift, k=50):
        ds, ss = [], []
        for _ in range(k):
            logs = merge(shift)
            ds.append(sorted(logs)[8])
            ss.append(ledger.median_se(logs, resamples=300))
        return ds, ss

    null = [chain(0.0, 20) for _ in range(150)]
    noise_median = sum(sum(d) for d, _ in null) / sum(len(d) for d, _ in null)  # the skew moves the median off 0
    fa = sum(ledger.combine([x - noise_median for x in d], s)["slower"] for d, s in null) / len(null)
    assert fa <= 0.08
    creep = [chain(math.log1p(0.005)) for _ in range(40)]
    caught = sum(ledger.combine([x - noise_median for x in d], s)["slower"] for d, s in creep) / len(creep)
    assert caught >= 0.6
