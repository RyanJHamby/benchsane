import json
import math
import os
import subprocess
import sys
from importlib import resources

import jsonschema
import pytest

from benchsane import bench, cli


def test_sign_p():
    assert bench.sign_p([1] * 10) == pytest.approx(2 / 1024)
    assert bench.sign_p([0, 0, 0]) == 1.0
    assert bench.sign_p([1, -1, 1, -1]) == 1.0
    assert bench.sign_p([1, 1, 1, 1, 1, -1, 0]) == pytest.approx(2 * 7 / 64)  # zero dropped: n=6, k=1


def test_holm_matches_hand_computation():
    # sorted p: .01 (x3 = .03), .02 (x2 = .04), .04 (x1 = .04, monotone)
    assert bench.holm([0.04, 0.01, 0.02]) == pytest.approx([0.04, 0.03, 0.04])
    assert bench.holm([0.5, 0.6]) == pytest.approx([1.0, 1.0])
    assert bench.holm([]) == []


def rows(base, head, unit="ns/op", bigger=False):
    return {"unit": unit, "bigger_is_better": bigger, "base": base, "head": head}


def test_min_blocks_floor():
    # 2 / 2**n * m < 0.05  ->  2**n > 40 m
    assert bench.min_blocks(1) == 6     # 2**6 = 64 > 40
    assert bench.min_blocks(2) == 7     # 128 > 80
    assert bench.min_blocks(40) == 11   # 2048 > 1600
    assert bench.default_blocks(2) == 12 and bench.default_blocks(40) == 16
    for m in (1, 2, 5, 40, 300):
        n = bench.min_blocks(m)
        assert 2 / 2 ** n * m < 0.05 <= 2 / 2 ** (n - 1) * m


def test_analyse_verdicts_and_direction():
    n = 10
    out = {r["name"]: r for r in bench.analyse({
        "slow": rows([100.0] * n, [150.0] * n),
        "fast": rows([100.0] * n, [50.0] * n),
        "same": rows([100.0] * n, [100.0] * n),
        "tiny": rows([100.0] * n, [100.5] * n),                       # significant but under 1%
        "ops_down": rows([1000.0] * n, [800.0] * n, "ops/sec", True),  # fewer ops/sec is slower
        "short": rows([1.0], [2.0]),                                   # one pair: skipped
    })}
    assert out["slow"]["verdict"] == "slower" and out["slow"]["ratio"] == pytest.approx(1.5)
    assert out["fast"]["verdict"] == "faster"
    assert out["same"]["verdict"] == "no-detectable-difference"
    assert out["tiny"]["verdict"] == "below-threshold"
    assert out["ops_down"]["verdict"] == "slower" and out["ops_down"]["ratio"] == pytest.approx(1.25)
    assert "short" not in out
    assert all(r["p_holm"] >= r["p"] for r in out.values())


def test_holm_keeps_a_noisy_suite_quiet():
    """A/A on 40 benchmarks of pure noise: Holm should almost never flag anything at alpha 0.05."""
    import random
    rng = random.Random(7)
    flagged = 0
    for _ in range(50):
        suite = {f"b{i}": rows([100 * math.exp(rng.gauss(0, 0.05)) for _ in range(10)],
                               [100 * math.exp(rng.gauss(0, 0.05)) for _ in range(10)]) for i in range(40)}
        flagged += any(r["verdict"] != "no-detectable-difference" for r in bench.analyse(suite))
    assert flagged <= 5  # family-wise rate <= ~5%; expected about 2 of 50 or fewer


BENCH_PY = """import sys
a = {a}
open("out.txt", "w").write(f"BenchmarkA-8  1000  {{a}} ns/op\\nBenchmarkB-8  1000  50 ns/op\\n")
"""


@pytest.fixture
def repo(tmp_path):
    """Base: BenchmarkA 100 ns/op. Head: BenchmarkA 200 ns/op. BenchmarkB is 50 ns/op on both."""
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (tmp_path / "bench.py").write_text(BENCH_PY.format(a=100))
    (tmp_path / ".gitignore").write_text("out.txt\n")
    git("add", ".")
    git("commit", "-qm", "base")
    git("tag", "base")
    (tmp_path / "bench.py").write_text(BENCH_PY.format(a=200))
    git("commit", "-qam", "head")
    return tmp_path


def test_end_to_end_on_two_commits(repo):
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=8, seed=1, repo=str(repo))
    by = {b["name"]: b for b in r["benchmarks"]}
    assert by["BenchmarkA"]["verdict"] == "slower" and by["BenchmarkA"]["ratio"] == pytest.approx(2.0)
    assert by["BenchmarkB"]["verdict"] == "no-detectable-difference"
    assert r["counts"] == {"slower": 1, "faster": 0, "below-threshold": 0, "no-detectable-difference": 1}
    assert r["design"]["blocks"] == 8 and len(r["raw"]["BenchmarkA"]["base"]) == 8
    schema = json.loads((resources.files("benchsane") / "schemas" / "bench.schema.json").read_text())
    jsonschema.validate(r, schema, format_checker=jsonschema.FormatChecker())
    md = bench.render(r)
    assert "1 slower, 0 faster, 1 with no real change" in md and "+100.0%" in md
    worktrees = subprocess.run(["git", "worktree", "list"], cwd=repo, capture_output=True, text=True, check=True).stdout
    assert len(worktrees.strip().splitlines()) == 1


def test_aa_mode_and_default_run_count(repo):
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", seed=2, aa=True, repo=str(repo))
    assert r["design"]["blocks"] == bench.default_blocks(2) == 12
    assert r["mode"] == "aa" and r["refs"]["base"] == r["refs"]["head"]
    assert r["counts"]["no-detectable-difference"] == 2


def test_cli_bench(repo, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    out = tmp_path / "res"
    args = ["bench", "--tool", "go", "--run", f"{sys.executable} bench.py", "--output", "out.txt", "--base", "base",
            "--runs", "8", "--seed", "3", "--out", str(out)]
    assert cli.main(args) == 0
    assert "| `BenchmarkA` |" in capsys.readouterr().out
    assert json.loads((out / "bench.json").read_text())["counts"]["slower"] == 1
    assert (out / "summary.md").read_text().startswith("**benchsane:**")
    again = [a if a != str(out) else str(tmp_path / "res2") for a in args]  # a run directory is never reused
    assert cli.main([*again, "--fail-on-regression"]) == 3
    capsys.readouterr()
    few = [a if a != "8" else "4" for a in args if a not in ("--out", str(out))]  # 4 runs, 2 benchmarks: below the floor of 7
    assert cli.main(few) == 0 and "too few to flag anything" in capsys.readouterr().out
    assert cli.main(["bench", "--tool", "go", "--run", "true", "--output", "missing.txt", "--base", "base", "--runs", "6"]) == 1
    assert cli.main(["schema", "bench"]) == 0


def test_rescore_reproduces_the_record_bit_for_bit(repo):
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=8, seed=5, repo=str(repo))
    again = json.loads(json.dumps(r))  # as a reader would load it from bench.json
    assert json.dumps(bench.rescore(again)) == json.dumps(r["benchmarks"])
    assert bench.render(again) == bench.render(r)


def test_same_seed_same_schedule(repo):
    one = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=8, seed=9, repo=str(repo))
    two = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=8, seed=9, repo=str(repo))
    assert one["order"] == two["order"]
    assert json.dumps(one["benchmarks"]) == json.dumps(two["benchmarks"])  # deterministic data in, identical verdicts out


def _aa(sigma, n, seed=0, m=1):
    import random
    rng = random.Random(seed)
    return {f"b{i}": {"bigger_is_better": False, "base": [100 * math.exp(rng.gauss(0, sigma)) for _ in range(n)],
                      "head": [100 * math.exp(rng.gauss(0, sigma)) for _ in range(n)]} for i in range(m)}


def test_detectable_tracks_noise_blocks_and_suite_size():
    quiet = bench.detectable(_aa(0.01, 30), 15)["b0"]
    loud = bench.detectable(_aa(0.05, 30), 15)["b0"]
    assert quiet is not None and loud is not None and quiet < loud
    assert bench.detectable(_aa(0.02, 30), 25)["b0"] < bench.detectable(_aa(0.02, 30), 10)["b0"]
    assert bench.detectable(_aa(0.02, 30), 5)["b0"] is None  # under min_blocks(1): nothing can pass
    one = bench.detectable(_aa(0.02, 30, m=1), 15)["b0"]
    many = bench.detectable(_aa(0.02, 30, m=40), 15)["b0"]  # same noise for b0 (seeded), stricter bar
    assert many > one


def test_detectable_matches_simulated_power():
    """At the reported threshold, an independent simulation should detect about 80% of the time."""
    import random
    raw = _aa(0.03, 40)
    mde = bench.detectable(raw, 15, sims=2000)["b0"]
    rng = random.Random(99)
    hits = 0
    for _ in range(2000):
        logs = [math.log1p(mde) + rng.gauss(0, 0.03 * math.sqrt(2)) for _ in range(15)]
        hits += bench.sign_p(logs) < 0.05
    assert 0.65 < hits / 2000 < 0.95  # bootstrap from 40 pairs vs the true normal: close, not exact


def test_aa_record_reports_what_this_runner_can_detect(repo):
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", seed=2, aa=True, repo=str(repo))
    z = r["detectable"]
    assert z["blocks"] == 12 and set(z["benchmarks"]) == {"BenchmarkA", "BenchmarkB"}
    assert all(v is not None and v < 0.01 for v in z["benchmarks"].values())  # this fake suite has no noise
    assert "Detectable on this runner" in bench.render(r)
    schema = json.loads((resources.files("benchsane") / "schemas" / "bench.schema.json").read_text())
    jsonschema.validate(r, schema, format_checker=jsonschema.FormatChecker())


def test_cli_calibrate_on_own_suite(repo, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    rc = cli.main(["calibrate", "--tool", "go", "--run", f"{sys.executable} bench.py", "--output", "out.txt", "--runs", "8",
                   "--seed", "1", "--out", str(tmp_path / "cal")])
    out = capsys.readouterr().out
    assert rc == 0 and "Detectable on this runner" in out and "base against itself" in out
    assert json.loads((tmp_path / "cal" / "bench.json").read_text())["mode"] == "aa"
    assert cli.main(["calibrate", "--tool", "go"]) == 2


def test_bench_default_min_effect_is_three_percent(repo, tmp_path, monkeypatch):
    """Field test on real suites: separate builds moved compiled benchmarks by 1-3.4% with no relevant change, so
    bench reports changes from 3% by default. compare and ab keep 1%."""
    assert bench.BENCH_MIN_EFFECT == 0.03
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=6, seed=1, repo=str(repo))
    assert r["design"]["min_effect"] == 0.03
    monkeypatch.chdir(repo)
    args = cli.parser().parse_args(["bench", "--tool", "go", "--run", "x", "--output", "out.txt", "--base", "base"])
    assert args.min_effect == 0.03


def test_render_change_matches_interval_for_bigger_is_better():
    """Field test: a benchmark.js suite showed `-27.3%` next to an interval of `-23.7% to -21.2%`. The change was
    the time ratio with its sign flipped; it is now the ops/sec change, on the interval's scale."""
    n = 12
    res = bench.analyse({"todo": rows([7463.0] * n, [5860.0] * n, "ops/sec", True)})
    r = {"mode": "ab", "refs": {"base": "a" * 10, "head": "b" * 10}, "benchmarks": res, "notes": [],
         "counts": {"slower": 1, "faster": 0, "below-threshold": 0, "no-detectable-difference": 0},
         "design": {"blocks": n, "alpha": 0.05, "min_effect": 0.01}, "host": {}}
    line = next(x for x in bench.render(r).splitlines() if x.startswith("| `todo`"))
    assert "| -21.5% | -21.5% to -21.5% |" in line


def test_render_caps_the_detectable_table(repo):
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=6, seed=3, aa=True, repo=str(repo))
    r["detectable"]["benchmarks"] = {f"b{i:02d}": 0.01 * (i + 1) for i in range(15)} | {"wild": None}
    md = bench.render(r)
    table = [x for x in md.splitlines() if x.startswith(("| `b", "| `wild`"))]
    assert len(table) == bench.DETECTABLE_ROWS
    assert table[0].startswith("| `wild` | not detectable") and table[1].startswith("| `b14` | 15.0%")
    assert "| 6 more, each at or under 6.0% | see `detectable` in bench.json |" in md


SRC_PKG = "def cost():\n    return {cost}\n"
SRC_BENCH = """from fastpkg import cost
open("out.txt", "w").write(f"BenchmarkCost-8  1000  {cost()} ns/op\\n")
"""


@pytest.fixture
def src_repo(tmp_path):
    """A src-layout Python project. Base: cost() is 100. Head: cost() is 130."""
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "fastpkg"\nversion = "0"\n')
    (tmp_path / "src" / "fastpkg").mkdir(parents=True)
    (tmp_path / "src" / "fastpkg" / "__init__.py").write_text(SRC_PKG.format(cost=100))
    (tmp_path / "bench.py").write_text(SRC_BENCH)
    (tmp_path / ".gitignore").write_text("out.txt\n__pycache__/\n")
    git("add", ".")
    git("commit", "-qm", "base")
    git("tag", "base")
    (tmp_path / "src" / "fastpkg" / "__init__.py").write_text(SRC_PKG.format(cost=130))
    git("commit", "-qam", "head")
    return tmp_path


def test_src_layout_each_side_imports_its_own_code(src_repo, monkeypatch):
    """Found field-testing on a real project: an editable install made in the main checkout points both worktrees
    at the main checkout's src/, so a 30% slowdown read as no change. The install is simulated here by putting the
    main checkout's src/ on PYTHONPATH, which is where an editable install's path entry sits relative to ours."""
    monkeypatch.setenv("PYTHONPATH", str(src_repo / "src"))
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=6, seed=1, repo=str(src_repo))
    b = r["benchmarks"][0]
    assert b["verdict"] == "slower" and b["ratio"] == pytest.approx(1.3)
    assert r["design"]["python_src_path"] is True
    assert "imported its own src/" in bench.render(r)


def test_suite_env_only_for_src_layout_python_projects(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/elsewhere")
    assert bench.suite_env(str(tmp_path)) is None
    (tmp_path / "src").mkdir()
    assert bench.suite_env(str(tmp_path)) is None          # a src/ dir alone (Rust, C) is left alone
    (tmp_path / "setup.cfg").write_text("")
    env = bench.suite_env(str(tmp_path))
    assert env is not None and env["PYTHONPATH"].split(os.pathsep) == [str(tmp_path / "src"), "/elsewhere"]


def test_flat_layout_design_flag_false(repo):
    r = bench.run_bench("go", f"{sys.executable} bench.py", "out.txt", "base", runs=6, seed=1, repo=str(repo))
    assert r["design"]["python_src_path"] is False


def test_quality_notes_group_when_many():
    few = bench._quality_notes([("a", "base", 0.3)], [("b", 0.1)])
    assert few[0].startswith("`a` is bimodal on the base side: its runs fall in two clusters 30% apart")
    assert few[1].startswith("`b` drifted +10.0% from the first half")
    many = bench._quality_notes([(f"m{i}", "head", 0.05 * (i + 1)) for i in range(5)],
                                [(f"d{i}", (-1) ** i * 0.06 * (i + 1)) for i in range(4)])
    assert len(many) == 2
    assert many[0].startswith("5 benchmarks are bimodal") and many[0].index("`m4`") < many[0].index("`m0`")
    assert many[1].startswith("4 benchmarks drifted") and "`d3` (-24.0%)" in many[1]
