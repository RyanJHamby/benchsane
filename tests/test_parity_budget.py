"""Parity verdicts (--margin) and time-budgeted runs (--budget-minutes) for `bench`."""
import json
import math
import random
import subprocess
import sys
import time
from importlib import resources

import jsonschema
import pytest

from benchsane import bench, cli


def rows(base, head, bigger=False):
    return {"unit": "ns/op", "bigger_is_better": bigger, "base": base, "head": head}


def test_parity_within_beyond_inconclusive():
    rng = random.Random(1)
    tight = [math.log(1 + rng.uniform(-0.005, 0.005)) for _ in range(20)]
    assert bench.parity(tight, 0.03)["verdict"] == "within"
    shifted = [x + math.log(1.10) for x in tight]
    assert bench.parity(shifted, 0.03)["verdict"] == "beyond"
    assert bench.parity([-x for x in shifted], 0.03)["verdict"] == "beyond"  # 10% faster is also past the margin
    noisy = [rng.gauss(0, 0.08) for _ in range(10)]
    assert bench.parity(noisy, 0.03)["verdict"] == "inconclusive"
    p = bench.parity(tight, 0.03, alpha=0.05)
    assert p["ci_level"] >= 0.95 and p["ci"][0] < 1 < p["ci"][1] and p["margin"] == 0.03


def test_parity_too_few_pairs_is_never_decided():
    """At n=5 the 95% sign interval can't be formed (its coverage would be 93.75%), so no verdict, however tight."""
    p = bench.parity([0.001, -0.001, 0.0005, -0.0005, 0.0], 0.03)
    assert p["verdict"] == "inconclusive" and p["ci_level"] == pytest.approx(1 - 2 / 32)
    assert bench.parity([0.5, 0.6, 0.7, 0.8, 0.9], 0.03)["verdict"] == "inconclusive"
    assert bench.parity([0.001, -0.001, 0.0005, -0.0005, 0.0, 0.0002], 0.03)["verdict"] == "within"  # n=6: 2/64 < 5%


@pytest.mark.parametrize("n", [10, 20, 30])
def test_parity_error_rate_at_the_margin_is_at_most_alpha(n):
    """The true median change sits exactly on the margin, with skewed noise: "within" must come up at most alpha/2 of the
    time. At this boundary the test is close to sharp, so a looser rule would fail."""
    rng = random.Random(n)
    margin, sims, hits = 0.03, 4000, 0
    for _ in range(sims):
        # population median exactly 0: half the mass on each side, three times wider below than above
        noise = [abs(rng.gauss(0, 0.01)) if rng.random() < 0.5 else -abs(rng.gauss(0, 0.03)) for _ in range(n)]
        logs = [x + math.log1p(margin) for x in noise]
        hits += bench.parity(logs, margin)["verdict"] == "within"
    assert hits / sims <= 0.025


def test_suite_parity_is_intersection_union():
    within = {"parity": {"verdict": "within"}}
    assert bench.suite_parity([within, within], 0.03)["verdict"] == "within"
    mixed = bench.suite_parity([within, {"parity": {"verdict": "inconclusive"}}, {"parity": {"verdict": "beyond"}}], 0.03)
    assert mixed["verdict"] == "not-shown" and (mixed["within"], mixed["inconclusive"], mixed["beyond"]) == (1, 1, 1)
    assert bench.suite_parity([within], None) is None and bench.suite_parity([], 0.03) is None


def test_analyse_without_margin_is_unchanged_and_bigger_is_better_flips():
    base = [100.0 + i for i in range(12)]
    assert all("parity" not in r for r in bench.analyse({"a": rows(base, base)}))
    up = bench.analyse({"t": rows(base, [b * 1.2 for b in base], bigger=True)}, margin=0.05)[0]  # throughput up 20%
    assert up["verdict"] == "faster" and up["parity"]["verdict"] == "beyond" and up["parity"]["ci"][1] < 1


BENCH_PY = """import sys, time
time.sleep({sleep})
open("out.txt", "w").write(f"BenchmarkA-8  1000  {a} ns/op\\nBenchmarkB-8  1000  50 ns/op\\n")
"""


def make_repo(path, sleep=0.0):
    def git(*a):
        subprocess.run(["git", *a], cwd=path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (path / "bench.py").write_text(BENCH_PY.format(a=100, sleep=sleep))
    (path / ".gitignore").write_text("out.txt\n")
    git("add", ".")
    git("commit", "-qm", "base")
    git("tag", "base")
    (path / "bench.py").write_text(BENCH_PY.format(a=200, sleep=sleep))
    git("commit", "-qam", "head")
    return path


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path)


def test_bench_with_margin_end_to_end(repo):
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=10, seed=1, repo=str(repo), margin=0.03)
    by = {b["name"]: b for b in r["benchmarks"]}
    assert by["BenchmarkA"]["parity"]["verdict"] == "beyond" and by["BenchmarkB"]["parity"]["verdict"] == "within"
    assert r["parity"] == {"margin": 0.03, "verdict": "not-shown", "within": 1, "beyond": 1, "inconclusive": 0,
                           "unmeasured": 0, "test": "intersection_union_tost"}
    assert r["design"]["margin"] == 0.03 and r["design"]["budget_minutes"] is None
    assert bench.rescore(json.loads(json.dumps(r))) == r["benchmarks"]
    schema = json.loads((resources.files("benchsane") / "schemas" / "bench.schema.json").read_text())
    jsonschema.validate(r, schema, format_checker=jsonschema.FormatChecker())
    md = bench.render(r)
    assert "**Parity within ±3%:** not shown. 1 of 2 benchmarks are within, 1 are past the margin" in md
    assert "| `BenchmarkA` | +100.0% to +100.0% | beyond |" in md


def test_bench_without_margin_has_null_parity(repo):
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=6, seed=1, repo=str(repo))
    assert r["parity"] is None and r["design"]["margin"] is None and "Parity" not in bench.render(r)


def test_cli_parity_exit_codes(repo, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    common = ["bench", "--tool", "go", "--run", f"{sys.executable} bench.py", "--output", "out.txt", "--base", "base",
              "--runs", "10", "--seed", "3"]
    assert cli.main([*common, "--margin", "0.03", "--fail-unless-parity"]) == 5   # BenchmarkA doubled
    assert cli.main([*common, "--aa", "--margin", "0.03", "--fail-unless-parity"]) == 0  # base vs itself: identical
    assert "shown for the whole suite" in capsys.readouterr().out
    assert cli.main([*common, "--fail-unless-parity"]) == 2  # needs --margin
    assert cli.main([*common, "--margin", "0.03", "--fail-on-regression", "--fail-unless-parity"]) == 3  # regression first
    with pytest.raises(SystemExit):
        cli.main([*common, "--margin", "3"])  # a percentage, not a fraction
    assert cli.main([*common, "--budget-minutes", "0"]) == 2


def test_budget_spends_the_time_and_stops_between_pairs(tmp_path):
    """The stopping rule, checked from the run log rather than total wall time (which also counts the worktree
    teardown and machine-state reads after measuring, which the budget doesn't cover): a pair starts only while the
    slowest pair so far would still finish inside the budget, so measuring ends within one pair of the budget, and
    it doesn't stop while a whole pair still fits."""
    repo = make_repo(tmp_path, sleep=0.05)
    log: list = []
    t0 = time.monotonic()
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", seed=1, repo=str(repo), budget_minutes=0.05,
                        log=log)
    d, budget = r["design"], 0.05 * 60
    assert d["budget_minutes"] == 0.05 and d["blocks"] % 2 == 0 and d["blocks"] >= 2
    measure = [e for e in log if e["phase"] == "measure"]
    assert len(measure) == 2 * d["blocks"]
    first_run = min(e["monotonic_start"] for e in log)  # after the budget's own clock started (worktrees come first)
    ends = [max(e["monotonic_end"] for e in measure if e["block"] in (b, b + 1)) for b in range(0, d["blocks"], 2)]
    starts = [min(e["monotonic_start"] for e in measure)] + ends[:-1]
    pair = max(e - s for s, e in zip(starts, ends))
    assert ends[-1] - first_run <= budget + pair  # never starts a pair that the slowest so far says would overrun
    assert ends[-1] - t0 >= budget - pair - 0.5  # and stops only when the next pair wouldn't fit
    assert d["measure_seconds"] > 0 and d["measure_seconds"] <= r["elapsed_seconds"]


def test_budget_respects_runs_cap_and_notes_a_small_budget(tmp_path):
    repo = make_repo(tmp_path)
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=4, seed=1, repo=str(repo), budget_minutes=5)
    assert r["design"]["blocks"] == 4
    assert any("budget fit 4 runs" in n for n in r["notes"])
    with pytest.raises(ValueError):
        bench.run_bench("go", "true", "out.txt", "base", repo=str(repo), budget_minutes=-1)
