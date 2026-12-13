# SPDX-License-Identifier: Apache-2.0
"""Read the benchmark output a repository already produces, in the formats github-action-benchmark knows.

`parse(tool, text)` returns one entry per benchmark: {"name", "value", "unit", "bigger_is_better"}. Tool
names match github-action-benchmark's `tool` input, so a workflow can switch with the same settings.

For each benchmark the primary number is kept: time per iteration where the tool reports it, otherwise
the tool's own headline figure (benchmark.js reports ops/sec, which is bigger-is-better). pytest-benchmark
is read as the median time per round rather than ops/sec, because the median is robust to stray rounds.
"""
from __future__ import annotations

import csv
import io
import json
import re
import statistics as st
import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Any

Bench = dict[str, Any]

TOOLS = ("cargo", "go", "benchmarkjs", "pytest", "googlecpp", "catch2", "julia", "jmh", "benchmarkdotnet", "benchmarkluau",
         "customSmallerIsBetter", "customBiggerIsBetter",
         # Beyond github-action-benchmark's list:
         "hyperfine", "pyperf", "bmf", "junit", "csv")


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _cargo(text: str) -> list[Bench]:
    # test bench_fib_10 ... bench:         135 ns/iter (+/- 24)
    rx = re.compile(r"^test (.+?)\s+\.\.\. bench:\s+([0-9,.]+) (\w+/\w+) \(\+/- ([0-9,.]+)\)\s*$")
    out = []
    for line in text.splitlines():
        m = rx.match(line)
        if m:
            unit = m.group(3)
            out.append({"name": m.group(1).strip(), "value": _num(m.group(2)), "unit": unit, "bigger_is_better": unit.endswith("/s")})
    return out


def _go(text: str) -> list[Bench]:
    # BenchmarkFib10-8   5000000   325 ns/op   [more value/unit pairs]
    rx = re.compile(r"^(Benchmark\S*?)(?:-(\d+))?\s+(\d+)\s+(.+)$")
    out, pkg, pkgs = [], "", set()
    rows = []
    for line in text.splitlines():
        if line.startswith("pkg:"):
            pkg = line.split(":", 1)[1].strip()
            pkgs.add(pkg)
            continue
        m = rx.match(line.strip())
        if not m:
            continue
        pieces = m.group(4).split()
        if len(pieces) < 2:
            continue
        try:
            value = float(pieces[0])
        except ValueError:
            continue
        rows.append((m.group(1), pkg, value, pieces[1]))
    for name, p, value, unit in rows:
        full = f"{name} ({p})" if len(pkgs) > 1 and p else name
        out.append({"name": full, "value": value, "unit": unit, "bigger_is_better": unit.endswith("/s")})
    return out


def _benchmarkjs(text: str) -> list[Bench]:
    # fib(20) x 11,465 ops/sec ±1.12% (91 runs sampled)
    # Some suites print more after the sample count ("... (96 runs sampled) Time: 10.67us"); that tail is ignored.
    rx = re.compile(r"^ x ([0-9,.]+)\s+(\S+)\s+(?:±|\+-)[^%]+% \((\d+) runs sampled\)(?:\s.*)?$")
    out = []
    for line in text.splitlines():
        i = line.rfind(" x ")
        if i < 0:
            continue
        m = rx.match(line[i:])
        if m:
            out.append({"name": line[:i], "value": _num(m.group(1)), "unit": m.group(2), "bigger_is_better": True})
    return out


def _pytest(text: str) -> list[Bench]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"pytest output must be the JSON written by --benchmark-json: {e}") from e
    return [{"name": b["fullname"], "value": b["stats"]["median"], "unit": "s", "bigger_is_better": False} for b in data["benchmarks"]]


def _googlecpp(text: str) -> list[Bench]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"googlecpp output must be the JSON written by --benchmark_format=json: {e}") from e
    rows = [b for b in data["benchmarks"] if not b.get("error_occurred")]
    # With --benchmark_repetitions, keep the per-repetition rows, not the mean/median/stddev/cv rows. Under
    # --benchmark_report_aggregates_only there are no per-repetition rows, so read each run's median instead.
    runs = [b for b in rows if b.get("run_type") != "aggregate"]
    if not runs:
        runs = [dict(b, name=b.get("run_name", b["name"])) for b in rows
                if b.get("aggregate_name") == "median" and b.get("aggregate_unit", "time") == "time"]
    return [{"name": b["name"], "value": b["real_time"], "unit": f"{b['time_unit']}/iter", "bigger_is_better": False} for b in runs]


_CATCH_UNIT = r"(ns|us|µs|ms|s)"


def _catch2(text: str) -> list[Bench]:
    # benchmark name   samples   iterations   est run time
    #                  mean      low mean     high mean
    #                  std dev   low std dev  high std dev
    # -----------------------------------------------------
    # Fibonacci 10     100       208          7.1968 ms
    #                  344 ns    341 ns       349 ns
    start = re.compile(r"^benchmark name +samples +iterations +(estimated|est run time)")
    bench = re.compile(r"^(.*?)\s+(\d+)\s+(\d+)\s+\d+(?:\.\d+)?\s*" + _CATCH_UNIT + r"\s*$")
    values = re.compile(r"^\s+(\d+(?:\.\d+)?) " + _CATCH_UNIT + r"\s+\d+(?:\.\d+)? " + _CATCH_UNIT + r"\s+\d+(?:\.\d+)? " + _CATCH_UNIT)
    lines, out, i = text.splitlines(), [], 0
    while i < len(lines):
        if not start.match(lines[i]):
            i += 1
            continue
        while i < len(lines) and not re.match(r"^-+$", lines[i]):
            i += 1
        i += 1
        while i + 1 < len(lines):
            m, v = bench.match(lines[i]), values.match(lines[i + 1])
            if not (m and v):
                break
            out.append({"name": m.group(1).strip(), "value": float(v.group(1)), "unit": v.group(2).replace("µ", "u"), "bigger_is_better": False})
            i += 3
            while i < len(lines) and not lines[i].strip():
                i += 1
    return out


def _json(tool: str, text: str, hint: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"{tool} output must be {hint}: {e}") from e


def _julia(text: str) -> list[Bench]:
    # BenchmarkTools.save("out.json", median(run(suite))): [{versions}, [["BenchmarkGroup", {"data": {...}}], ...]]
    data = _json("julia", text, 'the JSON written by BenchmarkTools.save("out.json", median(results))')
    out: list[Bench] = []

    def walk(node: list[Any], path: list[str]) -> None:
        for key, value in node[1]["data"].items():
            kind = value[0]
            if kind == "BenchmarkGroup":
                walk(value, [*path, str(key)])
            elif kind == "TrialEstimate":
                out.append({"name": "/".join([*path, str(key)]), "value": float(value[1]["time"]), "unit": "ns", "bigger_is_better": False})
            elif kind == "Trial":
                raise ValueError("julia output holds raw Trials; save an estimate instead: "
                                 'BenchmarkTools.save("out.json", median(results))')
            else:
                raise ValueError(f"julia output has an unsupported entry type {kind!r}")
    for group in data[1]:
        walk(group, [])
    return out


def _jmh(text: str) -> list[Bench]:
    # java -jar benchmarks.jar -rf json -rff out.json. Throughput modes report ops/time (bigger is better), the others
    # time/op. Parameters join the name the way github-action-benchmark writes them.
    data = _json("jmh", text, "the JSON written by -rf json")
    out = []
    for b in data:
        params = f" ( {json.dumps(b['params'], separators=(',', ':'))} )" if b.get("params") else ""
        unit = str(b["primaryMetric"]["scoreUnit"])
        out.append({"name": b["benchmark"] + params, "value": float(b["primaryMetric"]["score"]), "unit": unit,
                    "bigger_is_better": unit.startswith("ops/")})
    return out


def _benchmarkdotnet(text: str) -> list[Bench]:
    # --exporters json. Statistics.Median in ns, for the same reason pytest is read by its median.
    data = _json("benchmarkdotnet", text, "the JSON written by --exporters json (or JsonExporter)")
    return [{"name": b["FullName"], "value": float(b["Statistics"]["Median"]), "unit": "ns", "bigger_is_better": False}
            for b in data["Benchmarks"] if b.get("Statistics")]


def _benchmarkluau(text: str) -> list[Bench]:
    # SUCCESS: base64      :   15.041ms +/-  0.636% on luau
    rx = re.compile(r"^SUCCESS:?\s+(\S+)\s+:\s+([0-9.]+)\s*([a-zµ]+)\s")
    out = []
    for line in text.splitlines():
        m = rx.match(line)
        if m:
            out.append({"name": m.group(1), "value": float(m.group(2)), "unit": m.group(3), "bigger_is_better": False})
    return out


def _hyperfine(text: str) -> list[Bench]:
    # hyperfine --export-json out.json 'cmd1' 'cmd2'. Each result is several runs of one command; the value is their
    # median wall time in seconds. Reads hyperfine 1.x (results[].command and times) and 2.x (schema_version 2:
    # results[].name or command, measurements[].time_wall_clock). The name is --command-name if given, else the command.
    data = _json("hyperfine", text, "the JSON written by --export-json")
    out = []
    for r in data["results"]:
        if "measurements" in r:  # 2.x
            times = [m["time_wall_clock"]["value"] for m in r["measurements"] if "time_wall_clock" in m]
            value = st.median(times) if times else r["summary"]["time_wall_clock"]["median"]
        else:  # 1.x
            value = st.median(r["times"]) if r.get("times") else r["median"]
        out.append({"name": str(r.get("name") or r["command"]), "value": float(value), "unit": "s", "bigger_is_better": False})
    return out


_PYPERF_UNITS = {"second": "s", "byte": "By", "integer": "1"}


def _pyperf(text: str) -> list[Bench]:
    # pyperf's -o out.json (single benchmark or suite). Each run's values are seconds per loop; the value is their median
    # over every run, as `pyperf stats` reports. Runs with no values are calibration runs.
    data = _json("pyperf", text, "the JSON written by pyperf's -o / --output option")
    top = data.get("metadata", {})
    out = []
    for b in data["benchmarks"]:
        meta = {**top, **b.get("metadata", {})}
        values = [v for run in b["runs"] for v in run.get("values", [])]
        if not values:
            continue
        unit = meta.get("unit", "second")
        out.append({"name": str(meta["name"]), "value": float(st.median(values)), "unit": _PYPERF_UNITS.get(unit, unit),
                    "bigger_is_better": False})
    return out


# Bencher Metric Format measures. latency and throughput are Bencher's built-ins; wall-time-seconds is what
# `benchsane export --to bmf` writes. Any other measure is read as smaller-is-better, with its name as the unit.
_BMF_MEASURES = {"latency": ("ns", False), "throughput": ("ops/s", True), "build-time": ("s", False),
                 "file-size": ("By", False), "wall-time-seconds": ("s", False)}


def _bmf(text: str) -> list[Bench]:
    # {"bench": {"latency": {"value": 88.0, "lower_value": ..., "upper_value": ...}, "throughput": {...}}}
    data = _json("bmf", text, "Bencher Metric Format JSON: {benchmark: {measure: {value}}}")
    out = []
    for name, measures in data.items():
        for measure, metric in measures.items():
            unit, bigger = _BMF_MEASURES.get(measure, (measure, False))
            out.append({"name": name if len(measures) == 1 else f"{name} - {measure}", "value": float(metric["value"]),
                        "unit": unit, "bigger_is_better": bigger})
    return out


def _junit(text: str) -> list[Bench]:
    # JUnit XML (pytest --junitxml, Maven Surefire, Gradle, go-junit-report, jest-junit, ctest --output-junit).
    # Each passing testcase's time attribute, in seconds; failed, errored and skipped cases are left out.
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ValueError(f"junit output must be JUnit XML: {e}") from e
    out = []
    for case in root.iter("testcase"):
        if case.get("time") is None or any(case.find(tag) is not None for tag in ("failure", "error", "skipped")):
            continue
        cls = case.get("classname")
        out.append({"name": f"{cls}::{case.get('name')}" if cls else str(case.get("name")), "value": _num(case.get("time", "")),
                    "unit": "s", "bigger_is_better": False})
    return out


def _csv(text: str) -> list[Bench]:
    # A header row with name and value columns; optional unit (default s) and direction (smaller or bigger, default
    # smaller). Extra columns are ignored, and a name on several rows becomes their median.
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    if rows and not {"name", "value"} <= {(k or "").strip().lower() for k in rows[0]}:
        raise ValueError("csv output needs a header row with name and value columns (optional: unit, direction)")
    out = []
    for i, raw in enumerate(rows, start=2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not r.get("name"):
            continue
        direction = r.get("direction", "smaller").lower() or "smaller"
        if direction not in ("smaller", "bigger"):
            raise ValueError(f"csv line {i}: direction must be smaller or bigger, not {direction!r}")
        try:
            value = _num(r["value"])
        except ValueError:
            raise ValueError(f"csv line {i}: value {r['value']!r} for {r['name']!r} isn't a number") from None
        out.append({"name": r["name"], "value": value, "unit": r.get("unit") or "s", "bigger_is_better": direction == "bigger"})
    return out


def _custom(bigger: bool) -> Callable[[str], list[Bench]]:
    def parse(text: str) -> list[Bench]:
        try:
            rows = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"custom output must be a JSON array of {{name, unit, value}}: {e}") from e
        return [{"name": str(r["name"]), "value": float(r["value"]), "unit": str(r["unit"]), "bigger_is_better": bigger} for r in rows]
    return parse


_PARSERS = {"cargo": _cargo, "go": _go, "benchmarkjs": _benchmarkjs, "pytest": _pytest, "googlecpp": _googlecpp,
            "catch2": _catch2, "julia": _julia, "jmh": _jmh, "benchmarkdotnet": _benchmarkdotnet, "benchmarkluau": _benchmarkluau,
            "customSmallerIsBetter": _custom(False), "customBiggerIsBetter": _custom(True),
            "hyperfine": _hyperfine, "pyperf": _pyperf, "bmf": _bmf, "junit": _junit, "csv": _csv}


def parse(tool: str, text: str) -> list[Bench]:
    """Benchmarks in `text` as written by `tool`. Raises ValueError for an unknown tool or output with no benchmarks."""
    if tool not in _PARSERS:
        raise ValueError(f"unknown tool {tool!r}; one of {', '.join(TOOLS)}")
    try:
        found = _PARSERS[tool](text)
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        # Valid JSON (or text) in the wrong shape: say what was missing instead of a traceback.
        raise ValueError(f"{tool} output isn't in the expected shape (missing or wrong field: {e}); "
                         f"check that the benchmark command writes {tool}'s format") from None
    if not found:
        raise ValueError(f"no {tool} benchmark results found in the output")
    # A name printed more than once (go test -count=N, Google Benchmark repetitions) becomes its median.
    merged: dict[str, list[Bench]] = {}
    for b in found:
        merged.setdefault(b["name"], []).append(b)
    return [dict(rows[0], value=st.median(r["value"] for r in rows), repeats=len(rows)) for rows in merged.values()]
