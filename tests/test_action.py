"""Runs the Action's claim step script outside GitHub, against a temp repo, with a fake event payload."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import benchsane

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(not shutil.which("bash") or not shutil.which("python3"), reason="needs bash and python3")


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


def with_action_setup(tmp_path, env):
    """Run the Action's setup step (a Python version check; nothing is installed) and give the following steps
    GITHUB_ACTION_PATH, which they use to run benchsane from the checkout's src."""
    env = dict(env, GITHUB_ACTION_PATH=str(ROOT))
    Path(env["RUNNER_TEMP"]).mkdir(exist_ok=True)
    subprocess.run(["bash", "-e", "-c", step_script("setup")], env=env, check=True, capture_output=True, text=True)
    return env


def repo_with_speedup(path):
    def git(*a):
        subprocess.run(["git", *a], cwd=path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (path / "bench.py").write_text("import time; time.sleep(0.3)\n")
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
    env = with_action_setup(tmp_path, env)
    p = subprocess.run(["bash", "-e", "-c", step_script("claim")], cwd=repo, env=env, capture_output=True, text=True, check=False)
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return p, outputs, summary.read_text()


def test_claim_from_pr_body_is_checked(tmp_path):
    p, outputs, summary = run_step(tmp_path, "Cache the clock.\n\nThis makes bench.py 2x faster.\n$(touch /tmp/pwned)")
    assert p.returncode == 0, p.stderr
    assert outputs["verdict"] == "supported"  # head is far more than 2x faster (300 vs 10 ms sleeps)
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
    env = with_action_setup(tmp_path, env)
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


def test_bench_step_leaves_min_effect_to_bench_when_empty(tmp_path):
    p, outputs, _ = run_bench_step(tmp_path, MIN_EFFECT="")
    assert p.returncode == 0, p.stderr
    assert json.loads(Path(outputs["json"]).read_text())["design"]["min_effect"] == 0.03


def test_bench_step_fails_on_regression_when_asked(tmp_path):
    p, outputs, _ = run_bench_step(tmp_path, FAIL="true")
    assert p.returncode == 3 and outputs["slower"] == "1"


def test_bench_step_parity_and_budget(tmp_path):
    p, outputs, summary = run_bench_step(tmp_path, RUNS="10", MARGIN="0.03", FAIL_PARITY="true", BUDGET="5")
    assert p.returncode == 5 and outputs["parity"] == "not-shown"  # BenchmarkA doubled, so the suite isn't at parity
    assert "**Parity within ±3%:** not shown" in summary
    design = json.loads(Path(outputs["json"]).read_text())["design"]
    assert design["margin"] == 0.03 and design["budget_minutes"] == 5 and design["blocks"] == 10


def test_bench_step_parity_output_empty_without_margin(tmp_path):
    p, outputs, _ = run_bench_step(tmp_path)
    assert p.returncode == 0 and outputs["parity"] == ""


def test_bench_step_explains_missing_inputs(tmp_path):
    p, _, _ = run_bench_step(tmp_path, RUN="")
    assert p.returncode == 2 and "needs tool, output-file-path and run" in p.stdout


def test_auto_mode_routes_on_tool():
    text = (ROOT / "action.yml").read_text()
    assert "default: auto" in text
    assert "inputs.mode == 'bench' || (inputs.mode == 'auto' && inputs.tool != '')" in text
    assert "inputs.mode == 'compare' || (inputs.mode == 'auto' && inputs.tool == '')" in text


def test_steps_run_benchsane_from_source_without_installing(tmp_path):
    """The Action never pip-installs and never writes GITHUB_ENV or GITHUB_PATH: each step defines a `benchsane`
    function over the checkout's src, which reaches sys.path only inside benchsane's own process."""
    text = (ROOT / "action.yml").read_text()
    assert "-m pip" not in text and "pip3 " not in text
    assert ">> \"$GITHUB_ENV\"" not in text and ">> \"$GITHUB_PATH\"" not in text
    fn = step_script("bench").splitlines()[0]
    assert fn.startswith("benchsane() {") and "PYTHONPATH" not in fn
    env = with_action_setup(tmp_path, dict(os.environ, RUNNER_TEMP=str(tmp_path / "rt")))
    v = subprocess.run(["bash", "-e", "-c", fn + "\nbenchsane --version\nbenchsane schema bench > /dev/null"],
                       env=env, capture_output=True, text=True, check=False)
    assert v.returncode == 0, v.stderr
    assert v.stdout.strip() == benchsane.__version__


def test_setup_refuses_old_python(tmp_path):
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "python3").write_text("#!/bin/sh\n[ \"$1\" = --version ] && echo 'Python 3.8.10' && exit 0\nexit 1\n")
    (fake / "python3").chmod(0o755)
    env = dict(os.environ, PATH=f"{fake}{os.pathsep}{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path / "rt"),
               GITHUB_ACTION_PATH=str(ROOT))
    (tmp_path / "rt").mkdir()
    p = subprocess.run(["bash", "-e", "-c", step_script("setup")], env=env, capture_output=True, text=True, check=False)
    assert p.returncode == 1 and "3.10 or newer" in p.stdout and "3.8.10" in p.stdout


def test_setup_refuses_windows_runners():
    env = dict(os.environ, RUNNER_OS="Windows", GITHUB_ACTION_PATH=str(ROOT))
    p = subprocess.run(["bash", "-e", "-c", step_script("setup")], env=env, capture_output=True, text=True, check=False)
    assert p.returncode == 1 and "Linux and macOS runners only" in p.stdout
    ok = subprocess.run(["bash", "-e", "-c", step_script("setup")], env=dict(env, RUNNER_OS="Linux"),
                        capture_output=True, text=True, check=False)
    assert ok.returncode == 0, ok.stdout + ok.stderr
