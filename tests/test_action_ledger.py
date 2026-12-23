"""Runs the Action's bench, ledger-append and ledger-status steps outside GitHub, the way a push-to-main workflow
chains them: bench in one clone, the run directory handed over like an artifact, append in a fresh clone that pushes
refs/notes/benchsane to a shared origin, and status in another clone at release time."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from test_action import BENCH_PY, step_script, with_action_setup

pytestmark = pytest.mark.skipif(not shutil.which("bash") or not shutil.which("git"), reason="needs bash and git")

REF = "refs/notes/benchsane"


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def configure(repo):
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "commit.gpgsign", "false")


@pytest.fixture
def origin(tmp_path):
    """A bare origin with four commits on main; BenchmarkA is unchanged by the first change and doubles in each of the last two."""
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    work = tmp_path / "seed"
    git(tmp_path, "clone", "-q", str(bare), str(work))
    configure(work)
    (work / ".gitignore").write_text("out.txt\n")
    shas = []
    for a in (100, 100, 200, 400):
        (work / "bench.py").write_text(BENCH_PY.format(a=a))
        git(work, "add", ".")
        git(work, "commit", "-q", "--allow-empty", "-m", f"a={a}")
        shas.append(git(work, "rev-parse", "HEAD"))
    git(work, "push", "-q", "origin", "HEAD:main")
    return bare, shas


def clone(tmp_path, bare, name, at=None):
    d = tmp_path / name
    git(tmp_path, "clone", "-q", str(bare), str(d))
    configure(d)
    if at:
        git(d, "checkout", "-q", at)
    return d


def step(tmp_path, name, cwd, **env_extra):
    out, summary = tmp_path / f"{name}.out", tmp_path / f"{name}.summary"
    for f in (out, summary):
        f.unlink(missing_ok=True)
    env = dict(os.environ, GITHUB_OUTPUT=str(out), GITHUB_STEP_SUMMARY=str(summary), RUNNER_TEMP=str(tmp_path / f"rt-{name}"),
               GITHUB_SERVER_URL="https://github.com", BENCHSANE_GITHUB_TOKEN="not-a-real-token")
    env.update(env_extra)
    env = with_action_setup(tmp_path, env)
    p = subprocess.run(["bash", "-e", "-c", step_script(name)], cwd=cwd, env=env, capture_output=True, text=True, check=False)
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line) if out.exists() else {}
    return p, outputs, summary.read_text() if summary.exists() else ""


def bench_push(tmp_path, bare, before, after, tag):
    """bench mode on a push: base is the commit main was at before the push (github.event.before). Returns a copy of
    the run directory, as the next job would download it."""
    repo = clone(tmp_path, bare, f"bench-{tag}", at=after)
    p, outputs, _ = step(tmp_path, "bench", repo, TOOL="go", OUTPUT="out.txt", RUN=f"{sys.executable} bench.py",
                         SETUP="", BASE=before, RUNS="8", MAX_MINUTES="", AA="false", MIN_EFFECT="0.01", FAIL="false")
    assert p.returncode == 0, p.stdout + p.stderr
    artifact = tmp_path / f"artifact-{tag}"
    shutil.copytree(outputs["run-dir"], artifact)
    return artifact


def append(tmp_path, bare, run_dir, tag, force="false"):
    repo = clone(tmp_path, bare, f"record-{tag}")
    return step(tmp_path, "ledger-append", repo, RUN_DIR=str(run_dir), FORCE=force)


def remote_notes(bare):
    return git(bare, "notes", f"--ref={REF}", "list")


def test_push_to_main_is_recorded_and_status_adds_it_up(tmp_path, origin):
    bare, (c0, c1, c2, c3) = origin
    # Two merges measured by jobs that ran in parallel: the second clone was made before the first push of notes.
    run1, run2, run3 = (bench_push(tmp_path, bare, b, h, t) for b, h, t in ((c0, c1, 1), (c1, c2, 2), (c2, c3, 3)))
    early = clone(tmp_path, bare, "early")
    p, _, summary = append(tmp_path, bare, run1, 1)
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"Recorded {c1[:12]}" in summary
    # This record job has no notes locally; it must fetch the first entry and keep it, not overwrite the ref.
    p = subprocess.run(["bash", "-e", "-c", step_script("ledger-append")], cwd=early, capture_output=True, text=True,
                       env=with_action_setup(tmp_path, dict(os.environ, RUN_DIR=str(run2), FORCE="false",
                                                            GITHUB_SERVER_URL="https://github.com",
                                                            BENCHSANE_GITHUB_TOKEN="x", RUNNER_TEMP=str(tmp_path / "rt-early"),
                                                            GITHUB_STEP_SUMMARY=str(tmp_path / "early.summary"))))
    assert p.returncode == 0, p.stdout + p.stderr
    assert append(tmp_path, bare, run3, 3)[0].returncode == 0
    noted = remote_notes(bare)
    assert all(c in noted for c in (c1, c2, c3))

    rel = clone(tmp_path, bare, "release")
    p, outputs, summary = step(tmp_path, "ledger-status", rel, SINCE=c0, UNTIL="HEAD", BUDGET="0.05", FAIL="true",
                               ALLOW_GAPS="false")
    assert p.returncode == 6, p.stdout + p.stderr  # BenchmarkA doubled twice
    assert outputs == {"over-budget": "1", "gaps": "0"}
    assert summary.startswith("## benchsane ledger") and "BenchmarkA" in summary


def test_status_reports_gaps_and_drift_only_without_budget(tmp_path, origin):
    bare, (c0, c1, c2, c3) = origin
    assert append(tmp_path, bare, bench_push(tmp_path, bare, c0, c1, 1), 1)[0].returncode == 0
    rel = clone(tmp_path, bare, "release")
    p, outputs, _ = step(tmp_path, "ledger-status", rel, SINCE=c0, UNTIL="HEAD", BUDGET="", FAIL="false", ALLOW_GAPS="false")
    assert p.returncode == 0, p.stdout + p.stderr
    assert outputs["over-budget"] == "" and int(outputs["gaps"]) >= 1  # c2 and c3 were never measured
    # The measured change (c0..c1) changed nothing, so the only failure left is the unmeasured merges.
    p, _, _ = step(tmp_path, "ledger-status", rel, SINCE=c0, UNTIL="HEAD", BUDGET="0.05", FAIL="true", ALLOW_GAPS="false")
    assert p.returncode == 7, p.stdout + p.stderr
    p, _, _ = step(tmp_path, "ledger-status", rel, SINCE=c0, UNTIL="HEAD", BUDGET="0.05", FAIL="true", ALLOW_GAPS="true")
    assert p.returncode == 0, p.stdout + p.stderr


def test_append_retries_when_the_push_is_rejected(tmp_path, origin):
    bare, (c0, c1, _, _) = origin
    flag = tmp_path / "reject-once"
    flag.write_text("")
    hook = bare / "hooks" / "pre-receive"
    hook.write_text(f"#!/bin/sh\nif [ -f '{flag}' ]; then rm '{flag}'; echo 'simulated race' >&2; exit 1; fi\n")
    hook.chmod(0o755)
    p, _, _ = append(tmp_path, bare, bench_push(tmp_path, bare, c0, c1, 1), 1)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "rejected (attempt 1)" in p.stdout and c1 in remote_notes(bare)


def test_append_is_idempotent_and_force_replaces(tmp_path, origin):
    bare, (c0, c1, _, _) = origin
    run = bench_push(tmp_path, bare, c0, c1, 1)
    assert append(tmp_path, bare, run, 1)[0].returncode == 0
    p, _, _ = append(tmp_path, bare, run, 2)  # the same workflow re-run
    assert p.returncode == 0 and "already has a ledger entry" in p.stdout
    p, _, _ = append(tmp_path, bare, run, 3, force="true")
    assert p.returncode == 0, p.stdout + p.stderr
    entry = json.loads(git(bare, "notes", f"--ref={REF}", "show", c1))
    assert entry["refs"] == {"base": c0, "head": c1}


def test_append_and_status_explain_missing_inputs(tmp_path, origin):
    bare, (c0, _, _, _) = origin
    repo = clone(tmp_path, bare, "r")
    p, _, _ = step(tmp_path, "ledger-append", repo, RUN_DIR="", FORCE="false")
    assert p.returncode == 2 and "needs run-dir" in p.stdout
    p, _, _ = step(tmp_path, "ledger-status", repo, SINCE="", UNTIL="HEAD", BUDGET="", FAIL="false", ALLOW_GAPS="false")
    assert p.returncode == 2 and "needs since" in p.stdout


def test_bench_on_a_branch_creating_push_explains(tmp_path, origin):
    bare, (_, c1, _, _) = origin
    repo = clone(tmp_path, bare, "r", at=c1)
    p, _, _ = step(tmp_path, "bench", repo, TOOL="go", OUTPUT="out.txt", RUN="true", SETUP="", BASE="0" * 40, RUNS="8",
                   MAX_MINUTES="", AA="false", MIN_EFFECT="", FAIL="false")
    assert p.returncode == 2 and "created the branch" in p.stdout


def test_bench_base_falls_back_to_the_push_before_commit():
    text = (Path(__file__).resolve().parents[1] / "action.yml").read_text()
    assert "BASE: ${{ inputs.base || github.event.pull_request.base.sha || github.event.before }}" in text


def test_append_works_on_a_runner_with_no_git_identity(tmp_path, origin):
    # A hosted runner has no user.name or user.email, and actions/checkout sets neither.
    bare, (c0, c1, *_) = origin
    run = bench_push(tmp_path, bare, c0, c1, "anon")
    repo = clone(tmp_path, bare, "record-anon")
    git(repo, "config", "--unset", "user.email")
    git(repo, "config", "--unset", "user.name")
    git(repo, "config", "user.useConfigOnly", "true")  # fail like the runner, even where git could guess one
    p, _, _ = step(tmp_path, "ledger-append", repo, RUN_DIR=str(run), FORCE="false")
    assert p.returncode == 0, p.stdout + p.stderr
    assert c1 in remote_notes(bare)
    assert git(bare, "log", "-1", "--format=%an <%ae>|%cn <%ce>", REF) == "|".join(["benchsane <noreply@benchsane.invalid>"] * 2)
