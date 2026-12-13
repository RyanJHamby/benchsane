"""Failures a CI job hits in practice: each one must end with a clear message, not a traceback or a hang."""
import subprocess
import sys
import time

import pytest

from benchsane import ab, bench, check, suites

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX-only")


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    git(r, "config", "user.email", "t@example.invalid")
    git(r, "config", "user.name", "t")
    git(r, "config", "commit.gpgsign", "false")
    for i in range(2):
        (r / "f.txt").write_text(str(i))
        git(r, "add", ".")
        git(r, "commit", "-qm", f"c{i}")
    return r


def test_missing_command_names_the_command_and_directory(tmp_path):
    with pytest.raises(RuntimeError, match=r"can't run 'no-such-benchsane-cmd' in .*Does the command exist"):
        ab._run_once(["no-such-benchsane-cmd"], False, None, cwd=str(tmp_path))


@POSIX
def test_ab_timeout_stops_the_whole_process_group():
    # The shell starts a child; killing only the shell would leave the child running and the job hanging.
    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match="timeout"):
        ab._run_once("sleep 30 & wait", True, None, timeout=0.5)
    assert time.monotonic() - t0 < 10


@POSIX
def test_bench_suite_timeout_is_reported(tmp_path):
    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match="raise --timeout"):
        bench._run_suite("sleep 30", str(tmp_path), "out.txt", "go", timeout=0.5)
    assert time.monotonic() - t0 < 10


def test_malformed_suite_json_is_a_value_error_naming_the_field():
    # Valid JSON, wrong shape (a Google Benchmark file without the "benchmarks" key).
    with pytest.raises(ValueError, match="googlecpp output isn't in the expected shape"):
        suites.parse("googlecpp", '{"context": {}}')
    with pytest.raises(ValueError, match="pytest output isn't in the expected shape"):
        suites.parse("pytest", '{"benchmarks": [{"name": "t"}]}')


def test_not_a_git_repo(tmp_path):
    with pytest.raises(RuntimeError, match="isn't inside a git repository"):
        with check.worktrees({"base": "HEAD"}, repo=str(tmp_path)):
            pass


def test_unknown_ref_gets_a_fetch_hint(repo):
    with pytest.raises(RuntimeError, match=r"can't find the base commit 'nope'.*Fetch it first"):
        with check.worktrees({"base": "nope"}, repo=str(repo)):
            pass


def test_shallow_clone_gets_a_fetch_depth_hint(repo, tmp_path):
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow)], check=True, capture_output=True)
    with pytest.raises(RuntimeError, match=r"shallow clone.*fetch-depth: 0"):
        with check.worktrees({"base": "HEAD~1"}, repo=str(shallow)):
            pass


@pytest.mark.parametrize("v, unit, expected", [
    (0.0008505, "s", "850.5 µs"),
    (1500.0, "ns", "1.5 µs"),
    (2.5, "s", "2.5 s"),
    (1234567.0, "ns/iter", "1.235 ms/iter"),
    (12.0, "ops/sec", "12 ops/sec"),
    (0.0, "ns", "0 ns"),
])
def test_time_values_use_a_readable_unit(v, unit, expected):
    assert bench._fmt(v, unit) == expected


def test_default_round_count_is_even_so_counterbalancing_is_complete():
    assert all(bench.default_blocks(m) % 2 == 0 for m in (1, 2, 5, 7, 26, 102, 200))
    assert bench.default_blocks(1) == 10
