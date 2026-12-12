import json
import subprocess
import sys
from importlib import resources

import jsonschema
import pytest

from benchsane import check, cli, evidence


def ci(lo, hi, ratio=None):
    return {"lo": lo, "hi": hi, "ratio": ratio or (lo * hi) ** 0.5}


@pytest.mark.parametrize("direction,claimed,ci95,ci99,expected", [
    ("faster", 0.5, ci(0.45, 0.55), ci(0.43, 0.58), "supported"),
    ("faster", None, ci(0.80, 0.95), ci(0.78, 0.97), "supported"),              # direction-only claim
    ("faster", 0.5, ci(0.70, 0.90), ci(0.66, 0.93), "smaller-than-claimed"),    # faster, but not 2x
    ("faster", 0.5, ci(0.97, 1.02), ci(0.95, 1.04), "not-supported"),           # no change; 2x ruled out
    ("faster", 0.5, ci(1.10, 1.20), ci(1.08, 1.25), "contradicted"),            # slower
    ("faster", 0.95, ci(0.90, 1.05), ci(0.88, 1.08), "inconclusive"),           # both 1 and the claim inside
    ("slower", 1.2, ci(1.15, 1.25), ci(1.12, 1.28), "supported"),
    ("slower", 2.0, ci(1.15, 1.25), ci(1.12, 1.28), "smaller-than-claimed"),
    ("slower", None, ci(0.80, 0.90), ci(0.78, 0.93), "contradicted"),
])
def test_judge(direction, claimed, ci95, ci99, expected):
    assert check.judge(direction, claimed, ci95, ci99)[0] == expected


def test_accusing_verdicts_are_withheld_on_uncalibrated_hosts():
    v, why = check.judge("faster", 0.5, ci(1.10, 1.20), ci(1.08, 1.25), calibrated=False)
    assert v == "inconclusive" and "contradicted" in why
    assert check.judge("faster", 0.5, ci(0.45, 0.55), ci(0.43, 0.58), calibrated=False)[0] == "supported"


def test_detection_floor_from_calibration():
    assert check.judge("faster", 0.98, ci(0.9, 1.1), ci(0.88, 1.12), mde=0.05)[0] == "below-detection-floor"
    cal = {"results": {"runs": 30, "by_n": {"30": {"aa": {"0.99": {"rate": 0.004}}, "mde_80": {"0.95": 0.043}}}}}
    assert check.host_calibrated(cal) and check.mde_from(cal) == 0.043
    cal["results"]["by_n"]["30"]["aa"]["0.99"]["rate"] = 0.02
    assert not check.host_calibrated(cal)


@pytest.fixture
def repo(tmp_path):
    """A repo whose bench.py sleeps 300 ms on the base commit and 10 ms on the head commit.

    The gap is large on purpose: macOS runners showed sleep jitter big enough to flip pairs at 60 vs 20 ms.
    Widened again from 150 to 300 ms after a macOS cell (PR 67) saw one pair at a 0.59 ratio from interpreter startup jitter.
    """
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (tmp_path / "bench.py").write_text("import time; time.sleep(0.3)\n")
    git("add", ".")
    git("commit", "-qm", "base")
    git("tag", "base")
    (tmp_path / "bench.py").write_text("import time; time.sleep(0.01)\n")
    git("commit", "-qam", "head")
    return tmp_path


def test_end_to_end_on_two_commits(repo, monkeypatch):
    monkeypatch.setattr(check, "host_calibrated", lambda cal=None: True)
    cmd = f"{sys.executable} bench.py"
    ok = check.run_check(cmd, "base", "HEAD", {"text": "2x faster", "direction": "faster", "ratio": 0.5}, runs=12, warmup=1, seed=3, repo=str(repo))
    assert ok["verdict"] == "supported", ok["reason"]
    assert ok["measured"]["ci95"][1] < 0.5  # well over 2x faster
    schema = json.loads((resources.files("benchsane") / "schemas" / "check.schema.json").read_text())
    jsonschema.validate(ok, schema, format_checker=jsonschema.FormatChecker())
    assert ok["evidence"]["refs"]["base"] != ok["evidence"]["refs"]["head"]
    assert evidence.verify(ok["evidence"])["ok"]
    wrong = check.run_check(cmd, "HEAD", "base", {"text": "faster", "direction": "faster", "ratio": None}, runs=12, warmup=1, seed=3, repo=str(repo))
    assert wrong["verdict"] == "contradicted"
    worktrees = subprocess.run(["git", "worktree", "list"], cwd=repo, capture_output=True, text=True, check=True).stdout
    assert len(worktrees.strip().splitlines()) == 1  # temporary worktrees removed


def test_cli_check_with_claim_file(repo, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    body = tmp_path / "pr.md"
    body.write_text("Cache the parser.\n\nThis makes bench.py about 3x faster.\n")
    rc = cli.main(["check", "--cmd", f"{sys.executable} bench.py", "--base", "base", "--claim-from", str(body),
                   "--runs", "8", "--warmup", "1", "--seed", "1"])
    out = capsys.readouterr().out
    assert rc == 0 and "**benchsane:" in out and "```benchsane-evidence" in out
    assert cli.main(["check", "--cmd", "x", "--base", "base", "--claim", "much faster"]) == 2  # no single magnitude


def test_rerun_command_reproduces_the_claim():
    from benchsane import claims
    for claim in ({"direction": "faster", "ratio": 0.5}, {"direction": "slower", "ratio": 1.25}, {"direction": "faster", "ratio": None}):
        again = claims.parse_claim(check._claim_arg(claim))
        assert again["direction"] == claim["direction"]
        assert (again["ratio"] is None) == (claim["ratio"] is None)
        if claim["ratio"]:
            assert again["ratio"] == pytest.approx(claim["ratio"])
