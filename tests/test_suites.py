import json
import statistics
from pathlib import Path

import pytest

from benchsane import formats, suites

DATA = Path(__file__).parent / "data" / "github-action-benchmark"


@pytest.mark.parametrize("tool,file,count,first", [
    ("cargo", "cargo_output.txt", 2, ("bench_fib_10", 135.0, "ns/iter")),
    ("cargo", "cargo_output2.txt", 4, ("bench_engine_new", 211834.0, "ns/iter")),
    ("cargo", "criterion_output.txt", 4, ("Create Realm", 329.0, "ns/iter")),   # criterion's bencher format
    ("cargo", "cargo_output_units.txt", 5, ("cmov", 2835.0, "cycles/iter")),
    ("go", "go_output.txt", 8, ("BenchmarkFib10", 325.0, "ns/op")),
    ("go", "go_fiber_output.txt", 6, ('Benchmark_Ctx_Accepts/run-[]string{".xml"}', 247.6, "ns/op")),
    ("benchmarkjs", "benchmarkjs_output.txt", 3, ("fib(10)", 1431759.0, "ops/sec")),
    ("googlecpp", "googlecpp_output.json", 2, ("fib_10", 214.98980114547953, "ns/iter")),
    ("catch2", "catch2_output_v2.txt", 4, ("Fibonacci 10", 344.0, "ns")),
    ("catch2", "catch2_output_v3.txt", 4, ("Fibonacci 10", 344.0, "ns")),
    ("julia", "julia_output.json", 2, ("fib/20", 31028.0, "ns")),
    ("jmh", "jmh_output.json", 1, ("org.openjdk.jmh.samples.JMHSample_01_HelloWorld.wellHelloThere", 3376238873.1228185, "ops/s")),
    ("jmh", "jmh_output_2.json", 1, ('org.openjdk.jmh.samples.JMHSample_01_HelloWorld.wellHelloThere ( {"paramA":"17","paramB":"33"} )',
                                     3376238873.1228185, "ops/s")),
    ("benchmarkluau", "benchmarkluau_output.txt", 3, ("base64", 15.041, "ms")),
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
        suites.parse("criterion-native", "")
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


# Formats added in 0.3.0: github-action-benchmark's remaining four, then five it doesn't read.
INGEST = Path(__file__).parent / "data" / "ingest"


def test_every_github_action_benchmark_tool_is_supported():
    gab = {"cargo", "go", "benchmarkjs", "benchmarkluau", "pytest", "googlecpp", "catch2", "julia", "jmh", "benchmarkdotnet",
           "customBiggerIsBetter", "customSmallerIsBetter"}  # github-action-benchmark src/write.ts biggerIsBetter()
    assert gab <= set(suites.TOOLS)


def test_cargo_throughput_units_are_bigger_is_better():
    found = {b["name"]: b for b in suites.parse("cargo", (DATA / "cargo_output_units.txt").read_text())}
    assert found["upload"]["unit"] == "MS/s" and found["upload"]["bigger_is_better"]
    assert not found["cmov"]["bigger_is_better"]


def test_julia_names_nested_groups_and_rejects_raw_trials():
    found = {b["name"]: b["value"] for b in suites.parse("julia", (DATA / "julia_output.json").read_text())}
    assert found == {"fib/10": 246.03846153846155, "fib/20": 31028.0}
    raw = '[{"Julia": "1.9"}, [["BenchmarkGroup", {"data": {"f": ["Trial", {}]}}]]]'
    with pytest.raises(ValueError, match="median"):
        suites.parse("julia", raw)


def test_jmh_direction_follows_the_mode():
    """Throughput (ops/time) is bigger-is-better; average time (time/op) isn't. github-action-benchmark treats both as smaller."""
    def run(unit, score):
        return {"benchmark": "b.M", "primaryMetric": {"score": score, "scoreUnit": unit}}
    found = suites.parse("jmh", json.dumps([run("ops/ms", 5.0), dict(run("us/op", 2.0), benchmark="b.T")]))
    assert [(b["name"], b["bigger_is_better"]) for b in found] == [("b.M", True), ("b.T", False)]


def test_benchmarkdotnet_reads_the_median_in_ns():
    data = json.loads((DATA / "benchmarkdotnet.json").read_text())
    found = suites.parse("benchmarkdotnet", (DATA / "benchmarkdotnet.json").read_text())
    assert [b["name"] for b in found] == ["Sample.Benchmarks.Fib10", "Sample.Benchmarks.Fib20"]
    assert found[0]["value"] == data["Benchmarks"][0]["Statistics"]["Median"] and found[0]["unit"] == "ns"


@pytest.mark.parametrize("file", ["hyperfine1.json", "hyperfine2.json"])
def test_hyperfine_1x_and_2x(file):
    """Both files come from the same command line, so both versions name the benchmarks the same way."""
    text = (INGEST / file).read_text()
    found = suites.parse("hyperfine", text)
    assert [b["name"] for b in found] == ["noop", 'python3 -c "sum(range(10**5))"']
    data = json.loads(text)["results"][0]
    times = data["times"] if "times" in data else [m["time_wall_clock"]["value"] for m in data["measurements"]]
    assert found[0]["value"] == pytest.approx(sorted(times)[len(times) // 2]) and found[0]["unit"] == "s"
    assert 0.001 < found[1]["value"] < 1


def test_pyperf_suite_and_timeit():
    suite = {b["name"]: b for b in suites.parse("pyperf", (INGEST / "pyperf_suite.json").read_text())}
    assert set(suite) == {"sum_1k", "sorted_1k"} and suite["sum_1k"]["unit"] == "s"
    data = json.loads((INGEST / "pyperf_suite.json").read_text())["benchmarks"][0]
    values = [v for r in data["runs"] for v in r.get("values", [])]
    assert suite["sum_1k"]["value"] == pytest.approx(statistics.median(values))
    timeit = suites.parse("pyperf", (INGEST / "pyperf_timeit.json").read_text())
    assert [b["name"] for b in timeit] == ["timeit"] and 1e-7 < timeit[0]["value"] < 1e-3  # name from the file's metadata


def test_bmf_measures_names_and_directions():
    found = {b["name"]: b for b in suites.parse("bmf", (INGEST / "bencher_bmf.json").read_text())}
    assert set(found) == {"benchmark_name - latency", "benchmark_name - throughput", "/bin/sh -c ./my_build_script.sh", "my_binary"}
    assert (found["benchmark_name - latency"]["unit"], found["benchmark_name - latency"]["bigger_is_better"]) == ("ns", False)
    assert found["benchmark_name - throughput"]["bigger_is_better"] and found["my_binary"]["unit"] == "By"
    assert suites.parse("bmf", '{"x": {"instructions": {"value": 7}}}')[0] == {"name": "x", "value": 7.0, "unit": "instructions",
                                                                                "bigger_is_better": False, "repeats": 1}


def test_bmf_reads_benchsane_export():
    result = {"summary": {"baseline": {"median": 0.5, "min": 0.4, "max": 0.6}}}
    found = suites.parse("bmf", json.dumps(formats.to_bmf(result, "demo")))
    assert found == [{"name": "demo/baseline", "value": 0.5, "unit": "s", "bigger_is_better": False, "repeats": 1}]


def test_junit_keeps_passing_cases_only():
    found = {b["name"]: b["value"] for b in suites.parse("junit", (INGEST / "junit_pytest.xml").read_text())}
    assert set(found) == {"test_j::test_fast", "test_j::test_slow", "test_j.TestGroup::test_inner"}  # failed and skipped left out
    assert found["test_j::test_slow"] >= 0.25
    with pytest.raises(ValueError, match="JUnit XML"):
        suites.parse("junit", "<testsuite")


def test_junit_surefire_shape():
    xml = ('<testsuite name="com.x.FooTest" tests="2"><testcase name="parses" classname="com.x.FooTest" time="1,234.5"/>'
           '<testcase name="boom" classname="com.x.FooTest" time="0.2"><error message="x"/></testcase></testsuite>')
    assert suites.parse("junit", xml) == [{"name": "com.x.FooTest::parses", "value": 1234.5, "unit": "s", "bigger_is_better": False,
                                           "repeats": 1}]


def test_csv_columns_quotes_and_repeats():
    found = {b["name"]: b for b in suites.parse("csv", (INGEST / "results.csv").read_text())}
    assert found["parse_small"]["value"] == 1260 and found["parse_small"]["repeats"] == 2 and found["parse_small"]["unit"] == "ns"
    assert found["parse_large"]["value"] == 1830000
    assert found["requests_per_second"]["bigger_is_better"] and not found["parse_large"]["bigger_is_better"]
    assert suites.parse("csv", "﻿Name,Value\nx,2\n")[0]["unit"] == "s"  # BOM and header case tolerated; unit defaults to s


@pytest.mark.parametrize("text,match", [
    ("bench,time\nx,1\n", "header row with name and value"),
    ("name,value\nx,fast\n", "line 2: value 'fast'"),
    ("name,value,direction\nx,1,up\n", "direction must be smaller or bigger"),
])
def test_csv_errors_name_the_line(text, match):
    with pytest.raises(ValueError, match=match):
        suites.parse("csv", text)


@pytest.mark.parametrize("tool,text", [
    ("jmh", '{"not": "a list"}'), ("benchmarkdotnet", "[]"), ("hyperfine", '{"results": [{}]}'), ("pyperf", '{"benchmarks": [{}]}'),
    ("bmf", '{"x": 1}'), ("julia", "{}"),
])
def test_wrong_shape_is_a_clear_error(tool, text):
    with pytest.raises(ValueError, match="isn't in the expected shape"):
        suites.parse(tool, text)


@pytest.mark.parametrize("tool", ["julia", "jmh", "benchmarkdotnet", "hyperfine", "pyperf", "bmf"])
def test_not_json_names_the_format(tool):
    with pytest.raises(ValueError, match=f"^{tool} output must be"):
        suites.parse(tool, "not json")
