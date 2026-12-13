"""Every benchmark name `bench` sees is either compared or listed with the reason it wasn't.

Before this, a benchmark the PR removed, renamed, printed only sometimes, or reported as zero just dropped out of the
report, and a suite parity claim could pass with it gone: delete the one slow benchmark and parity was "shown".
"""
import json
import subprocess
import sys
from importlib import resources

import jsonschema

from benchsane import bench, cli, runrecord

# The script prints the benchmarks named in LINES; a counter file lets a benchmark appear only on some runs.
BENCH_PY = """import os
n = int(open("count").read()) if os.path.exists("count") else 0
open("count", "w").write(str(n + 1))
lines = {lines!r}
open("out.txt", "w").write("".join(l for i, l in enumerate(lines) if not (l.startswith("BenchmarkFlaky") and n % 3 == 2)))
"""


def make_repo(path, base_lines, head_lines):
    path.mkdir()

    def git(*a):
        subprocess.run(["git", *a], cwd=path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (path / "bench.py").write_text(BENCH_PY.format(lines=base_lines))
    (path / ".gitignore").write_text("out.txt\ncount\n")
    git("add", ".")
    git("commit", "-qm", "base")
    git("tag", "base")
    (path / "bench.py").write_text(BENCH_PY.format(lines=head_lines))
    git("commit", "--allow-empty", "-qam", "head")
    return path


def test_coverage_puts_every_name_in_exactly_one_list():
    seen = {"base": {"A": 10, "Gone": 10, "Flaky": 7, "Zero": 10}, "head": {"A": 10, "New": 10, "Flaky": 6, "Zero": 10}}
    rows = {"A": {"base": [1.0] * 10, "head": [1.0] * 10}, "Zero": {"base": [0.0] * 10, "head": [1.0] * 10}}
    cov = bench.coverage(seen, rows, ["A"], 10)
    assert cov == {"compared": ["A"], "only_base": ["Gone"], "only_head": ["New"], "intermittent": ["Flaky"],
                   "nonpositive": ["Zero"]}
    assert bench.unmeasured(cov) == 3  # the new benchmark has no baseline, so it doesn't block a parity claim
    note = bench.coverage_note(cov)
    assert note and "`Gone`" in note and "`New`" in note and "`Flaky`" in note and "`Zero`" in note
    assert bench.coverage_note({"compared": ["A"], "only_base": [], "only_head": [], "intermittent": [], "nonpositive": []}) is None


def test_coverage_note_truncates_long_lists():
    cov = {"compared": [], "only_base": [f"B{i}" for i in range(20)], "only_head": [], "intermittent": [], "nonpositive": []}
    note = bench.coverage_note(cov)
    assert "20 only in the base output" in note and "`B7`" in note and "`B8`" not in note and "and 12 more" in note


def test_suite_parity_is_not_shown_while_a_base_benchmark_is_unmeasured():
    within = {"parity": {"verdict": "within"}}
    assert bench.suite_parity([within], 0.03, unmeasured=0)["verdict"] == "within"
    p = bench.suite_parity([within], 0.03, unmeasured=1)
    assert p["verdict"] == "not-shown" and p["unmeasured"] == 1


def test_removing_a_benchmark_cannot_show_parity(tmp_path, capsys, monkeypatch):
    """The gaming case: the PR deletes the slow benchmark and keeps the rest unchanged."""
    repo = make_repo(tmp_path / "r", ["BenchmarkA-8 1000 100 ns/op\n", "BenchmarkSlow-8 1000 100 ns/op\n"],
                     ["BenchmarkA-8 1000 100 ns/op\n"])
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=10, seed=1, repo=str(repo), margin=0.05)
    assert r["coverage"]["only_base"] == ["BenchmarkSlow"] and r["coverage"]["compared"] == ["BenchmarkA"]
    assert r["parity"]["verdict"] == "not-shown" and r["parity"]["unmeasured"] == 1 and r["parity"]["within"] == 1
    md = bench.render(r)
    assert "1 base benchmark(s) weren't measured" in md and "(removed or renamed in the PR): `BenchmarkSlow`" in md
    schema = json.loads((resources.files("benchsane") / "schemas" / "bench.schema.json").read_text())
    jsonschema.validate(r, schema, format_checker=jsonschema.FormatChecker())
    monkeypatch.chdir(repo)
    out = tmp_path / "run"
    assert cli.main(["bench", "--tool", "go", "--run", f"{sys.executable} bench.py", "--output", "out.txt", "--base", "base",
                     "--runs", "10", "--seed", "1", "--margin", "0.05", "--fail-unless-parity", "--out", str(out)]) == 5
    capsys.readouterr()
    assert runrecord.verify(str(out))["ok"]


def test_new_intermittent_and_zero_benchmarks_are_listed(tmp_path):
    base = ["BenchmarkA-8 1000 100 ns/op\n", "BenchmarkFlaky-8 1000 50 ns/op\n", "BenchmarkZero-8 1000 0 ns/op\n"]
    head = [*base, "BenchmarkNew-8 1000 70 ns/op\n"]
    repo = make_repo(tmp_path / "r", base, head)
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=10, seed=2, repo=str(repo), margin=0.05)
    assert r["coverage"] == {"compared": ["BenchmarkA"], "only_base": [], "only_head": ["BenchmarkNew"],
                             "intermittent": ["BenchmarkFlaky"], "nonpositive": ["BenchmarkZero"]}
    assert r["parity"]["unmeasured"] == 2 and r["parity"]["verdict"] == "not-shown"
    assert any(n.startswith("Not compared:") for n in r["notes"])


def test_a_clean_run_has_full_coverage_and_no_note(tmp_path):
    repo = make_repo(tmp_path / "r", ["BenchmarkA-8 1000 100 ns/op\n"], ["BenchmarkA-8 1000 100 ns/op\n"])
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=6, seed=1, repo=str(repo))
    assert r["coverage"]["compared"] == ["BenchmarkA"] and bench.unmeasured(r["coverage"]) == 0 and not r["coverage"]["only_head"]
    assert not any(n.startswith("Not compared:") for n in r["notes"])
