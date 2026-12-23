"""scripts/release.sh decides whether to tag from origin's tags and the checks on main's HEAD. These run it against a
local origin and a stub `gh`; every case stops before anything is tagged or published."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not shutil.which("bash") or not shutil.which("git"), reason="needs bash and git")

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "release.sh"
GREEN = "test (ubuntu-latest, 3.12): completed/success\nautomerge: completed/skipped"
STUB = """#!/usr/bin/env bash
case "$*" in
  *check-runs*) printf '%s\\n' "$STUB_CHECKS" ;;
  *releases/tags*) [ "$STUB_RELEASED" = 1 ] && echo https://example.invalid/release ;;
  *workflows/release.yml/runs*) echo 7 ;;
  *actions/runs/7*status*) echo completed ;;
  *actions/runs/7*conclusion*) echo failure ;;
  *) echo "unexpected: gh $*" >&2; exit 9 ;;
esac
"""


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def run(tmp_path):
    origin, work, bin_dir = tmp_path / "origin.git", tmp_path / "work", tmp_path / "bin"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(work))
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        git(work, "config", k, v)
    git(work, "switch", "-q", "-C", "main")
    for name, text in (("src/benchsane/__init__.py", '__version__ = "1.2.3"\n'), ("CHANGELOG.md", "## 1.2.3 - 2026-01-01\n"),
                       (".github/workflows/release.yml", "\n")):
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_text(text)
    git(work, "add", ".")
    git(work, "commit", "-qm", "release")
    git(work, "push", "-q", "origin", "main")
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(STUB)
    (bin_dir / "gh").chmod(0o755)

    def go(checks=GREEN, released=False, tagged=None):
        if tagged:
            git(work, "tag", "-a", "v1.2.3", "-m", "x")
            git(work, "push", "-q", "origin", "v1.2.3")
        if tagged == "behind":
            git(work, "commit", "-q", "--allow-empty", "-m", "later")
            git(work, "push", "-q", "origin", "main")
        env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", STUB_CHECKS=checks, STUB_RELEASED=str(int(released)))
        env.pop("SKIP_CI_CHECK", None)
        p = subprocess.run(["bash", str(SCRIPT), "1.2.3"], cwd=work, env=env, capture_output=True, text=True, check=False, timeout=60)
        assert p.returncode == 1, p.stdout + p.stderr
        return p.stdout + p.stderr, git(origin, "tag", "--list")
    return go


def test_refuses_before_ci_has_started(run):
    out, tags = run(checks="rebase: completed/success")
    assert "CI hasn't started" in out and not tags


def test_refuses_an_unfinished_or_failed_check(run):
    out, tags = run(checks=GREEN + "\npackage: in_progress/null\nzizmor: completed/failure")
    assert "package: in_progress/null" in out and "zizmor: completed/failure" in out and "automerge" not in out
    assert not tags


def test_rerun_resumes_past_its_own_waiting_job(run):
    out, _ = run(checks=GREEN + "\npypi: waiting/null", tagged="at-head")
    assert "resuming its release run" in out and "aren't all green" not in out


def test_an_already_released_version_never_suggests_deleting_the_tag(run):
    out, tags = run(released=True, tagged="behind")
    assert "already released" in out and "git tag -d" not in out and tags == "v1.2.3"


def test_an_unreleased_stale_tag_says_how_to_remove_it(run):
    out, _ = run(tagged="behind")
    assert "has no GitHub release" in out and "git tag -d v1.2.3" in out
