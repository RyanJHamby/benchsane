"""Runs the Action's claim step script outside GitHub, against a temp repo, with a fake event payload."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(not shutil.which("benchsane") or not shutil.which("bash"), reason="needs bash and benchsane on PATH")


def step_script(step_id="claim"):
    """The `run: |` block of the step with this id (a tiny reader, so the tests don't need PyYAML)."""
    lines = (ROOT / "action.yml").read_text().splitlines()
    start = lines.index(f"      id: {step_id}")
    run = next(i for i in range(start, len(lines)) if lines[i].strip() == "run: |")
    body = []
    for line in lines[run + 1:]:
        if line.strip() and not line.startswith("        "):
            break
        body.append(line[8:])
    return "\n".join(body) + "\n"


def repo_with_speedup(path):
    def git(*a):
        subprocess.run(["git", *a], cwd=path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (path / "bench.py").write_text("import time; time.sleep(0.15)\n")
    git("add", ".")
    git("commit", "-qm", "base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True, check=True).stdout.strip()
    (path / "bench.py").write_text("import time; time.sleep(0.01)\n")
    git("commit", "-qam", "head")
    return base


def run_step(tmp_path, body, claim=""):
    repo = tmp_path / "repo"
    repo.mkdir()
    base = repo_with_speedup(repo)
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {"body": body, "base": {"sha": base}}}))
    out, summary = tmp_path / "out", tmp_path / "summary"
    env = dict(os.environ, GITHUB_EVENT_PATH=str(event), GITHUB_OUTPUT=str(out), GITHUB_STEP_SUMMARY=str(summary),
               RUNNER_TEMP=str(tmp_path / "rt"), COMMAND=f"{sys.executable} bench.py", SETUP="", CLAIM=claim, BASE=base,
               RUNS="12", FAIL="false")
    (tmp_path / "rt").mkdir()
    p = subprocess.run(["bash", "-e", "-c", step_script("claim")], cwd=repo, env=env, capture_output=True, text=True, check=False)
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return p, outputs, summary.read_text()


def test_claim_from_pr_body_is_checked(tmp_path):
    p, outputs, summary = run_step(tmp_path, "Cache the clock.\n\nThis makes bench.py 2x faster.\n$(touch /tmp/pwned)")
    assert p.returncode == 0, p.stderr
    assert outputs["verdict"] == "supported"  # head is far more than 2x faster (150 vs 10 ms sleeps)
    assert "```benchsane-evidence" in summary
    assert Path(outputs["report"]).read_text().startswith("**benchsane:")


def test_no_claim_measures_nothing(tmp_path):
    p, outputs, summary = run_step(tmp_path, "Refactor the clock module.")
    assert p.returncode == 0, p.stderr
    assert outputs["verdict"] == "no-claim" and "no speed claim" in summary


BENCH_PY = """a = {a}
open("out.txt", "w").write(f"BenchmarkA-8  1000  {{a}} ns/op\\nBenchmarkB-8  1000  50 ns/op\\n")
"""


def run_bench_step(tmp_path, **extra):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*a):
        return subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (repo / "bench.py").write_text(BENCH_PY.format(a=100))
    (repo / ".gitignore").write_text("out.txt\n")
    git("add", ".")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    (repo / "bench.py").write_text(BENCH_PY.format(a=200))
    git("commit", "-qam", "head")
    out, summary = tmp_path / "out", tmp_path / "summary"
    (tmp_path / "rt").mkdir()
    env = dict(os.environ, GITHUB_OUTPUT=str(out), GITHUB_STEP_SUMMARY=str(summary), RUNNER_TEMP=str(tmp_path / "rt"),
               TOOL="go", OUTPUT="out.txt", RUN=f"{sys.executable} bench.py", SETUP="", BASE=base, RUNS="8",
               MAX_MINUTES="", AA="false", MIN_EFFECT="0.01", FAIL="false")
    env.update(extra)
    p = subprocess.run(["bash", "-e", "-c", step_script("bench")], cwd=repo, env=env, capture_output=True, text=True, check=False)
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return p, outputs, summary.read_text() if summary.exists() else ""


def test_bench_step_reports_per_benchmark_verdicts(tmp_path):
    p, outputs, summary = run_bench_step(tmp_path)
    assert p.returncode == 0, p.stderr
    assert outputs["slower"] == "1" and outputs["faster"] == "0"
    assert summary.startswith("**benchsane:** 1 slower") and "| `BenchmarkA` |" in summary
    assert json.loads(Path(outputs["json"]).read_text())["counts"]["no-detectable-difference"] == 1
    assert Path(outputs["report"]).read_text() == summary


def test_bench_step_fails_on_regression_when_asked(tmp_path):
    p, outputs, _ = run_bench_step(tmp_path, FAIL="true")
    assert p.returncode == 4 and outputs["slower"] == "1"


def test_bench_step_explains_missing_inputs(tmp_path):
    p, _, _ = run_bench_step(tmp_path, RUN="")
    assert p.returncode == 2 and "needs tool, output-file-path and run" in p.stdout


def test_auto_mode_routes_on_tool():
    text = (ROOT / "action.yml").read_text()
    assert "default: auto" in text
    assert "inputs.mode == 'bench' || (inputs.mode == 'auto' && inputs.tool != '')" in text
    assert "inputs.mode == 'compare' || (inputs.mode == 'auto' && inputs.tool == '')" in text
