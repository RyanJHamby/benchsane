"""scripts/merge_replay.py: which commits it picks, and how it splits them into CI jobs."""
import importlib.util
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("merge_replay", ROOT / "scripts" / "merge_replay.py")
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


def commit(repo, path, text, tag=None):
    (repo / path).write_text(text)
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", path], check=True)
    if tag:
        subprocess.run([*git, "-c", "tag.gpgsign=false", "tag", tag], check=True)
    return replay.git(repo, "rev-parse", "HEAD")


def test_pick_takes_source_merges_releases_and_controls(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.setitem(replay.PROJECTS, "demo", {"src": ["*.go"]})
    root = commit(tmp_path, "a.go", "1", "v1.0.0")
    second = commit(tmp_path, "a.go", "2")
    commit(tmp_path, "a_test.go", "2")
    docs = commit(tmp_path, "README.md", "2", "v1.1.0")
    third = commit(tmp_path, "a.go", "3", "v2.0.0-rc1")
    jobs = replay.pick_project("demo", tmp_path, 8, 2, 2, "9999-12-31")
    got = [(j["kind"], j["base"], j["head"]) for j in jobs]
    assert got == [("same", docs, docs), ("same", root, root), ("merge", docs, third), ("merge", root, second),
                   ("release", root, docs)]
    assert len({j["id"] for j in jobs}) == len(jobs)


def test_matrix_keeps_every_job_once_and_projects_apart():
    jobs = [{"project": p, "id": f"{p}-{i}"} for p in "ab" for i in range(7)]
    entries = replay.matrix(jobs, 6)["include"]
    assert [e["name"] for e in entries] == ["a-0", "a-1", "b-0", "b-1"]
    assert sorted(i for e in entries for i in e["ids"].split(",")) == sorted(j["id"] for j in jobs)


def test_every_project_has_what_bench_needs():
    for name, p in json.loads((ROOT / "scripts" / "merge_replay_projects.json").read_text()).items():
        assert {"repo", "tool", "src", "output", "setup", "run"} <= set(p), name
        assert p["output"] in p["run"], name
