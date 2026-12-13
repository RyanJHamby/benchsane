"""Run records: run_id, manifest contents, and `benchsane verify` catching every kind of edit."""
import hashlib
import json
import os
import subprocess
import sys
from importlib import resources

import jsonschema
import pytest

from benchsane import cli, runrecord

BENCH_PY = """import random
a = {a}
open("out.txt", "w").write(f"BenchmarkA-8  1000  {{a + random.random()}} ns/op\\nBenchmarkB-8  1000  {{50 + random.random()}} ns/op\\n")
"""


@pytest.mark.parametrize("value, expected", [
    # RFC 8785 appendix B / ECMAScript Number::toString
    (0.0, "0"), (-0.0, "0"), (1.0, "1"), (4.5, "4.5"), (0.002, "0.002"), (1e-6, "0.000001"), (5e-7, "5e-7"),
    (1e-27, "1e-27"), (1e20, "100000000000000000000"), (1e21, "1e+21"), (1e30, "1e+30"),
    (333333333.33333329, "333333333.3333333"), (-1.5e-9, "-1.5e-9"), (123456789012345680000.0, "123456789012345680000"),
    (7, "7"), (-12, "-12"),
])
def test_canonical_numbers(value, expected):
    assert runrecord.canonical(value).decode() == expected


def test_canonical_key_order_and_strings():
    # RFC 8785 section 3.2.3: keys sorted by UTF-16 code units, not by code point
    obj = {"€": 1, "\r": 2, "דּ": 3, "1": 4, "\U0001f600": 5, "\u0080": 6, "ö": 7}
    keys = list(json.loads(runrecord.canonical(obj)))
    assert keys == ["\r", "1", "\u0080", "ö", "€", "\U0001f600", "דּ"]
    assert runrecord.canonical({"a": [True, None, "é\n"]}) == '{"a":[true,null,"é\\n"]}'.encode()
    with pytest.raises(ValueError):
        runrecord.canonical(float("nan"))


def test_env_record_never_stores_values_in_clear_except_the_allowlist():
    env = {"RUSTFLAGS": "-C target-cpu=native", "HOME": "/home/x", "GITHUB_TOKEN": "ghp_secret", "AWS_SECRET_ACCESS_KEY": "s"}
    rec = runrecord.env_record(env)
    assert rec["clear"] == {"RUSTFLAGS": "-C target-cpu=native"}
    assert rec["sha256"] == {"HOME": hashlib.sha256(b"/home/x").hexdigest()}
    assert rec["names_only"] == ["AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN"]
    assert "ghp_secret" not in json.dumps(rec) and hashlib.sha256(b"ghp_secret").hexdigest() not in json.dumps(rec)


def test_ci_identity():
    ids = runrecord.ci_identity({"GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "1", "ImageOS": "ubuntu24", "PATH": "/bin"})
    assert ids == {"github": {"GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "1", "ImageOS": "ubuntu24"}}
    assert runrecord.ci_identity({"PATH": "/bin"}) == {}


@pytest.fixture
def run_dir(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*a):
        subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (repo / "bench.py").write_text(BENCH_PY.format(a=100))
    (repo / "Cargo.lock").write_text("# lock v1\n")
    (repo / ".gitignore").write_text("out.txt\n")
    git("add", ".")
    git("commit", "-qm", "base")
    git("tag", "base")
    (repo / "bench.py").write_text(BENCH_PY.format(a=200))
    git("commit", "-qam", "head")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("GITHUB_RUN_ID", "12345")
    monkeypatch.setenv("BENCHSANE_TEST_TOKEN", "do-not-record")
    out = tmp_path / "run"
    code = cli.main(["bench", "--tool", "go", "--run", f"{sys.executable} bench.py", "--output", "out.txt",
                     "--base", "base", "--runs", "8", "--seed", "3", "--out", str(out)])
    assert code == 0
    printed = capsys.readouterr().out
    assert "Run `bsr_" in printed
    return out


def _resum(d):
    runrecord._write_sums(str(d))


def _rehash_everything(d):
    """What a careful forger does after editing bench.json: fix the manifest's file hashes, run_id and SHA256SUMS."""
    m = json.loads((d / "manifest.json").read_text())
    m["files"]["bench.json"] = hashlib.sha256((d / "bench.json").read_bytes()).hexdigest()
    m["run_id"] = runrecord.run_id(m)
    (d / "manifest.json").write_text(json.dumps(m, indent=1))
    s = (d / "summary.md").read_text()
    (d / "summary.md").write_text(s[: s.index("Run `bsr_")] + f"Run `{runrecord.short(m['run_id'])}`.\n")
    _resum(d)


def test_untouched_run_verifies(run_dir, capsys):
    rep = runrecord.verify(str(run_dir))
    assert rep["ok"], rep["problems"]
    assert cli.main(["verify", str(run_dir)]) == 0
    assert "verified" in capsys.readouterr().out


def test_manifest_contents(run_dir):
    m = json.loads((run_dir / "manifest.json").read_text())
    schema = json.loads((resources.files("benchsane") / "schemas" / "run.schema.json").read_text())
    jsonschema.validate(m, schema)
    assert m["run_id"] == runrecord.run_id(m)
    assert m["ci"]["github"]["GITHUB_RUN_ID"] == "12345"
    assert "BENCHSANE_TEST_TOKEN" in m["env"]["names_only"] and "do-not-record" not in (run_dir / "manifest.json").read_text()
    assert m["code"]["base"]["lockfiles"] == {"Cargo.lock": hashlib.sha256(b"# lock v1\n").hexdigest()}
    assert m["code"]["base"]["tree"] != m["code"]["head"]["tree"]
    runs = m["execution"]["runs"]
    assert sum(r["phase"] == "warmup" for r in runs) == 2 and sum(r["phase"] == "measure" for r in runs) == 16
    assert all(r["exit_code"] == 0 and r["monotonic_end"] >= r["monotonic_start"] for r in runs)
    for r in runs:
        assert (run_dir / "blobs" / "sha256" / r["output_sha256"]).exists()
    assert runrecord.short(m["run_id"]) in (run_dir / "summary.md").read_text()


def test_any_byte_change_is_caught(run_dir):
    s = run_dir / "summary.md"
    s.write_text(s.read_text().replace("slower", "faster", 1))
    rep = runrecord.verify(str(run_dir))
    assert not rep["ok"] and any("summary.md doesn't match" in p for p in rep["problems"])


def test_added_file_is_caught(run_dir):
    (run_dir / "extra.txt").write_text("x")
    assert any("extra.txt is not listed" in p for p in runrecord.verify(str(run_dir))["problems"])


def test_edited_verdict_is_caught_even_when_every_hash_is_redone(run_dir, capsys):
    b = json.loads((run_dir / "bench.json").read_text())
    assert [r["verdict"] for r in b["benchmarks"] if r["name"] == "BenchmarkA"] == ["slower"]
    for row in b["benchmarks"]:
        if row["verdict"] == "slower":
            row["verdict"] = "no-detectable-difference"
    (run_dir / "bench.json").write_text(json.dumps(b, indent=1))
    _rehash_everything(run_dir)
    rep = runrecord.verify(str(run_dir))
    assert rep["problems"] == ["the verdicts in bench.json don't follow from its raw values (rescore differs)"]
    assert cli.main(["verify", str(run_dir)]) == 1
    assert "PROBLEM" in capsys.readouterr().out


def test_edited_raw_value_is_caught_against_the_raw_output(run_dir):
    b = json.loads((run_dir / "bench.json").read_text())
    b["raw"]["BenchmarkB"]["head"][0] *= 1.5
    (run_dir / "bench.json").write_text(json.dumps(b, indent=1))
    _rehash_everything(run_dir)
    problems = runrecord.verify(str(run_dir))["problems"]
    assert any("block 0 head: BenchmarkB" in p and "raw output" in p for p in problems), problems


def test_manifest_edit_changes_the_run_id(run_dir):
    m = json.loads((run_dir / "manifest.json").read_text())
    m["ci"]["github"]["GITHUB_RUN_ID"] = "99999"
    (run_dir / "manifest.json").write_text(json.dumps(m, indent=1))
    _resum(run_dir)
    assert any("run_id doesn't match" in p for p in runrecord.verify(str(run_dir))["problems"])


def test_bench_refuses_to_reuse_a_run_directory(run_dir, capsys):
    code = cli.main(["bench", "--tool", "go", "--run", "true", "--output", "out.txt", "--base", "base", "--out", str(run_dir)])
    assert code == 2 and "already holds a run" in capsys.readouterr().err


def test_verify_missing_dir(tmp_path):
    assert cli.main(["verify", str(tmp_path / "nope")]) == 2
    os.makedirs(tmp_path / "empty")
    assert cli.main(["verify", str(tmp_path / "empty")]) == 1
