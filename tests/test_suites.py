from pathlib import Path

import pytest

from benchsane import suites

DATA = Path(__file__).parent / "data" / "github-action-benchmark"


@pytest.mark.parametrize("tool,file,count,first", [
    ("cargo", "cargo_output.txt", 2, ("bench_fib_10", 135.0, "ns/iter")),
    ("cargo", "cargo_output2.txt", 4, ("bench_engine_new", 211834.0, "ns/iter")),
    ("cargo", "criterion_output.txt", 4, ("Create Realm", 329.0, "ns/iter")),   # criterion's bencher format
    ("go", "go_output.txt", 8, ("BenchmarkFib10", 325.0, "ns/op")),
    ("go", "go_fiber_output.txt", 6, ('Benchmark_Ctx_Accepts/run-[]string{".xml"}', 247.6, "ns/op")),
    ("benchmarkjs", "benchmarkjs_output.txt", 3, ("fib(10)", 1431759.0, "ops/sec")),
    ("googlecpp", "googlecpp_output.json", 2, ("fib_10", 214.98980114547953, "ns/iter")),
    ("catch2", "catch2_output_v2.txt", 4, ("Fibonacci 10", 344.0, "ns")),
    ("catch2", "catch2_output_v3.txt", 4, ("Fibonacci 10", 344.0, "ns")),
    ("customSmallerIsBetter", "customSmallerIsBetter_output.json", 2, ("My Custom Smaller Is Better Benchmark - CPU Load", 50.0, "Percent")),
    ("customBiggerIsBetter", "customBiggerIsBetter_output.json", 2, ("My Custom Bigger Is Better Benchmark - Throughput", 70.0, "req/s")),
])
def test_matches_github_action_benchmark_fixtures(tool, file, count, first):
    """Names and values agree with github-action-benchmark's own snapshot for the same fixture files."""
    found = suites.parse(tool, (DATA / file).read_text(encoding="utf-8"))
    assert len(found) == count
    assert (found[0]["name"], found[0]["value"], found[0]["unit"]) == first


def test_direction():
    assert suites.parse("benchmarkjs", (DATA / "benchmarkjs_output.txt").read_text())[0]["bigger_is_better"]
    assert suites.parse("customBiggerIsBetter", (DATA / "customBiggerIsBetter_output.json").read_text())[0]["bigger_is_better"]
    assert not suites.parse("cargo", (DATA / "cargo_output.txt").read_text())[0]["bigger_is_better"]


def test_pytest_reads_median_seconds():
    found = suites.parse("pytest", (DATA / "pytest_output.json").read_text())
    assert found[0]["name"] == "bench.py::test_fib_10" and found[0]["unit"] == "s"
    assert found[0]["value"] == pytest.approx(2.23e-05, rel=1e-3)


def test_repeated_names_become_their_median():
    text = "BenchmarkA-8  100  10 ns/op\nBenchmarkA-8  100  30 ns/op\nBenchmarkA-8  100  20 ns/op\nBenchmarkB-8  100  5 ns/op\n"
    found = {b["name"]: b for b in suites.parse("go", text)}
    assert found["BenchmarkA"]["value"] == 20 and found["BenchmarkA"]["repeats"] == 3
    assert found["BenchmarkB"]["repeats"] == 1


def test_go_packages_disambiguate_names():
    text = "pkg: a/x\nBenchmarkF-8 10 1 ns/op\npkg: a/y\nBenchmarkF-8 10 2 ns/op\n"
    assert sorted(b["name"] for b in suites.parse("go", text)) == ["BenchmarkF (a/x)", "BenchmarkF (a/y)"]


def test_errors():
    with pytest.raises(ValueError, match="unknown tool"):
        suites.parse("julia", "")
    with pytest.raises(ValueError, match="no cargo benchmark"):
        suites.parse("cargo", "running 0 tests")
    with pytest.raises(ValueError, match="--benchmark-json"):
        suites.parse("pytest", "not json")


def _gb(*rows):
    import json
    return json.dumps({"context": {}, "benchmarks": list(rows)})


def test_googlecpp_aggregates_only_reads_medians():
    """--benchmark_repetitions=3 --benchmark_report_aggregates_only=true writes only mean/median/stddev/cv rows
    (seen in a real C++ project's workflow); before, every row was skipped and the run aborted."""
    def agg(run, kind, t, unit="time"):
        return {"name": f"{run}_{kind}", "run_name": run, "run_type": "aggregate", "aggregate_name": kind,
                "aggregate_unit": unit, "real_time": t, "time_unit": "ns"}
    text = _gb(agg("BM_A/128", "mean", 10.5), agg("BM_A/128", "median", 10.0), agg("BM_A/128", "stddev", 0.4),
               agg("BM_A/128", "cv", 0.04, "percentage"), agg("BM_B", "mean", 7.0), agg("BM_B", "median", 6.0))
    found = {b["name"]: b for b in suites.parse("googlecpp", text)}
    assert set(found) == {"BM_A/128", "BM_B"}
    assert found["BM_A/128"]["value"] == 10.0 and found["BM_A/128"]["unit"] == "ns/iter"


def test_googlecpp_keeps_repetitions_and_skips_errors():
    it = {"run_type": "iteration", "time_unit": "us"}
    text = _gb(dict(it, name="BM_X", real_time=3.0), dict(it, name="BM_X", real_time=1.0), dict(it, name="BM_X", real_time=2.0),
               {"name": "BM_X_median", "run_name": "BM_X", "run_type": "aggregate", "aggregate_name": "median",
                "real_time": 2.0, "time_unit": "us"},
               dict(it, name="BM_Skipped", real_time=0.0, error_occurred=True, error_message="no device"))
    found = suites.parse("googlecpp", text)
    assert [(b["name"], b["value"], b["repeats"]) for b in found] == [("BM_X", 2.0, 3)]


def test_benchmarkjs_ignores_text_after_sample_count():
    text = ("VIf.vue x 93,719 ops/sec ±0.85% (96 runs sampled) Time: 10.67us\n"
            "ElTable.vue: code: 24,loc: [object Object] Time: 0.00ns\n"
            "Counter.vue x 197,732 ops/sec ±1.09% (94 runs sampled)\n")
    found = suites.parse("benchmarkjs", text)
    assert [(b["name"], b["value"]) for b in found] == [("VIf.vue", 93719.0), ("Counter.vue", 197732.0)]
