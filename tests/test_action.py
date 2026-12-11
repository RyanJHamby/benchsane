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


def claim_script():
    """The `run: |` block of the step with `id: claim` (a tiny reader, so the tests don't need PyYAML)."""
    lines = (ROOT / "action.yml").read_text().splitlines()
    start = lines.index("      id: claim")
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
    (path / "bench.py").write_text("import time; time.sleep(0.05)\n")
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
               RUNS="8", FAIL="false")
    (tmp_path / "rt").mkdir()
    p = subprocess.run(["bash", "-e", "-c", claim_script()], cwd=repo, env=env, capture_output=True, text=True, check=False)
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return p, outputs, summary.read_text()


def test_claim_from_pr_body_is_checked(tmp_path):
    p, outputs, summary = run_step(tmp_path, "Cache the clock.\n\nThis makes bench.py 2x faster.\n$(touch /tmp/pwned)")
    assert p.returncode == 0, p.stderr
    assert outputs["verdict"] in ("supported", "smaller-than-claimed")  # head is about 5x faster, so 2x is inside or under
    assert "```benchsane-evidence" in summary
    assert Path(outputs["report"]).read_text().startswith("**benchsane:")


def test_no_claim_measures_nothing(tmp_path):
    p, outputs, summary = run_step(tmp_path, "Refactor the clock module.")
    assert p.returncode == 0, p.stderr
    assert outputs["verdict"] == "no-claim" and "no speed claim" in summary
