"""scripts/distribute.sh gitlab, against a local stand-in for gitlab.com that refuses force pushes, as GitLab does."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

import benchsane

pytestmark = pytest.mark.skipif(not shutil.which("bash") or not shutil.which("git"), reason="needs bash and git")

ROOT = Path(__file__).resolve().parent.parent


def test_gitlab_step_adds_to_the_published_history(tmp_path):
    def git(*a):
        return subprocess.run(["git", *a], check=True, capture_output=True, text=True).stdout.strip()

    remote = tmp_path / "gl" / "ryanjhamby" / "benchsane.git"
    remote.parent.mkdir(parents=True)
    git("init", "-q", "--bare", "-b", "main", str(remote))
    git("-C", str(remote), "config", "receive.denyNonFastForwards", "true")
    src = tmp_path / "src"
    for rel in ("scripts/distribute.sh", "src/benchsane/__init__.py", "server.json", "docs/CI.md", "LICENSE",
                "ci/gitlab/README.md", "ci/gitlab/templates/benchsane.yml", "ci/gitlab/release.gitlab-ci.yml"):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, src / rel)
    glab = tmp_path / "bin" / "glab"
    glab.parent.mkdir()
    glab.write_text("#!/bin/sh\nexit 0\n")
    glab.chmod(0o755)
    config = tmp_path / "gitconfig"
    config.write_text(f'[user]\n name = t\n email = t@example.invalid\n[url "file://{tmp_path}/gl/"]\n insteadOf = https://gitlab.com/\n')
    env = dict(os.environ, PATH=f"{glab.parent}{os.pathsep}{os.environ['PATH']}", GIT_CONFIG_GLOBAL=str(config))
    env.pop("GITLAB_NAMESPACE", None)

    def distribute():
        p = subprocess.run(["bash", "scripts/distribute.sh", "gitlab"], cwd=src, env=env, capture_output=True, text=True, check=False)
        assert p.returncode == 0, p.stdout + p.stderr
        return git("-C", str(remote), "rev-list", "main").split()

    first = distribute()
    assert len(first) == 1
    assert distribute() == first  # same version again: nothing new to publish
    init, v = src / "src/benchsane/__init__.py", benchsane.__version__
    init.write_text(init.read_text().replace(v, "99.0.0"))
    (src / "ci/gitlab/README.md").write_text("next\n")
    assert distribute()[1:] == first
    assert git("-C", str(remote), "tag").split() == sorted([v, "99.0.0"])
