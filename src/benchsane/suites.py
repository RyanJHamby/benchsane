# SPDX-License-Identifier: Apache-2.0
"""Read the benchmark output a repository already produces, in the formats github-action-benchmark knows.

`parse(tool, text)` returns one entry per benchmark: {"name", "value", "unit", "bigger_is_better"}. Tool
names match github-action-benchmark's `tool` input, so a workflow can switch with the same settings.

For each benchmark the primary number is kept: time per iteration where the tool reports it, otherwise
the tool's own headline figure (benchmark.js reports ops/sec, which is bigger-is-better). pytest-benchmark
is read as the median time per round rather than ops/sec, because the median is robust to stray rounds.
"""
from __future__ import annotations

import json
import re
import statistics as st
from collections.abc import Callable
from typing import Any

Bench = dict[str, Any]

TOOLS = ("cargo", "go", "benchmarkjs", "pytest", "googlecpp", "catch2", "customSmallerIsBetter", "customBiggerIsBetter")


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _cargo(text: str) -> list[Bench]:
    # test bench_fib_10 ... bench:         135 ns/iter (+/- 24)
    rx = re.compile(r"^test (.+?)\s+\.\.\. bench:\s+([0-9,.]+) (\w+/\w+) \(\+/- ([0-9,.]+)\)\s*$")
    out = []
    for line in text.splitlines():
        m = rx.match(line)
        if m:
            out.append({"name": m.group(1).strip(), "value": _num(m.group(2)), "unit": m.group(3), "bigger_is_better": False})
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


def _custom(bigger: bool) -> Callable[[str], list[Bench]]:
    def parse(text: str) -> list[Bench]:
        try:
            rows = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"custom output must be a JSON array of {{name, unit, value}}: {e}") from e
        return [{"name": str(r["name"]), "value": float(r["value"]), "unit": str(r["unit"]), "bigger_is_better": bigger} for r in rows]
    return parse


_PARSERS = {"cargo": _cargo, "go": _go, "benchmarkjs": _benchmarkjs, "pytest": _pytest, "googlecpp": _googlecpp,
            "catch2": _catch2, "customSmallerIsBetter": _custom(False), "customBiggerIsBetter": _custom(True)}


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
