import json
import random
import statistics
import sys
from importlib import resources

import jsonschema
import pytest
from test_check import (
    repo,  # noqa: F401  (fixture: a two-commit repo whose head is much faster)
)

from benchsane import check, cli, referee


def schema(name):
    return json.loads((resources.files("benchsane") / "schemas" / f"{name}.schema.json").read_text())


def noise(sd=0.05, n=30, seed=1):
    r = random.Random(seed)
    return [r.gauss(0, sd) for _ in range(n)]


def test_search_alone_grows_with_the_search_and_is_near_zero_for_one_variant():
    logs = noise()
    one, five, fifty = (referee.search_alone(logs, v, 10) for v in (1, 5, 50))
    assert abs(one["median"]) < 0.01
    assert one["median"] < five["median"] < fifty["median"]
    assert referee.search_alone(logs, 50, 10) == fifty  # seeded, so repeatable


def test_search_alone_ignores_a_real_effect_and_scales_with_noise():
    logs = noise()
    shifted = [x - 0.2 for x in logs]  # head 18% faster for real: the noise model must centre it away
    assert referee.search_alone(shifted, 20, 10)["median"] == pytest.approx(referee.search_alone(logs, 20, 10)["median"])
    quiet = referee.search_alone(noise(sd=0.01), 20, 10)["median"]
    loud = referee.search_alone(noise(sd=0.05), 20, 10)["median"]
    assert 3 < loud / quiet < 7


def test_search_alone_matches_a_direct_simulation():
    # Draw the "truth" straight from the noise distribution, not from the confirmation's 30 pairs.
    r = random.Random(7)
    wins = sorted(-min(statistics.median(r.gauss(0, 0.05) for _ in range(10)) for _ in range(50)) for _ in range(2000))
    direct_median = wins[1000]
    est = referee.search_alone(noise(sd=0.05, n=200, seed=3), 50, 10)["median"]
    assert est == pytest.approx(direct_median, rel=0.2)


@pytest.mark.parametrize("variants, runs, logs", [(0, 10, [0.0, 0.1]), (referee.MAX_VARIANTS + 1, 10, [0.0, 0.1]),
                                                  (5, 0, [0.0, 0.1]), (5, 10, [0.0])])
def test_search_alone_rejects_bad_input(variants, runs, logs):
    with pytest.raises(ValueError):
        referee.search_alone(logs, variants, runs)


def test_assess_flags_claims_inside_search_noise():
    logs = noise()
    small = referee.assess(logs, {"direction": "faster", "ratio": 0.99}, "supported", 50, 10)
    big = referee.assess(logs, {"direction": "faster", "ratio": 0.5}, "supported", 50, 10)
    assert small["no_bigger_than_search"] is True and big["no_bigger_than_search"] is False
    assert small["confirmed"] is True
    vague = referee.assess(logs, {"direction": "faster", "ratio": None}, "inconclusive", 50, 10)
    assert vague["claimed_speedup"] is None and vague["no_bigger_than_search"] is None and vague["confirmed"] is False
    assert "typically produces it" in referee.render(small) and "bigger than that" in referee.render(big)


def outcome_record(agent, verdict, within, calibrated=True):
    return {"schema": referee.SCHEMA_OUTCOME, "agent": agent, "verdict": verdict, "confirmed": verdict == "supported",
            "no_bigger_than_search": within, "host_calibrated": calibrated}


def test_track_records_count_only_calibrated_outcomes(tmp_path):
    rows = referee.track_records([outcome_record("a", "supported", False), outcome_record("a", "not-supported", True),
                                  outcome_record("b", "supported", False), outcome_record("b", "supported", False, False),
                                  outcome_record(None, "inconclusive", None)])
    by = {r["agent"]: r for r in rows}
    assert by["a"] == {"agent": "a", "claims": 2, "confirmed": 1, "no_bigger_than_search": 1, "confirmed_share": 0.5}
    assert by["b"]["claims"] == 1 and by["(unnamed)"]["confirmed"] == 0
    f = tmp_path / "o.jsonl"
    f.write_text('{"schema": "other"}\n\n' + json.dumps(outcome_record("a", "supported", False)) + "\n")
    assert len(referee.read(str(f))) == 1
    f.write_text("not json\n")
    with pytest.raises(ValueError, match=":1:"):
        referee.read(str(f))


def test_check_with_variants_end_to_end(repo, tmp_path, capsys, monkeypatch):  # noqa: F811
    monkeypatch.setattr(check, "host_calibrated", lambda cal=None: True)
    monkeypatch.chdir(repo)
    outcomes = tmp_path / "outcomes.jsonl"
    args = ["check", "--cmd", f"{sys.executable} bench.py", "--base", "base", "--claim", "2x faster", "--runs", "8",
            "--warmup", "1", "--seed", "2", "--variants", "20", "--agent", "agent-x", "--outcomes", str(outcomes)]
    assert cli.main([*args, "--json"]) == 0
    c = json.loads(capsys.readouterr().out)
    jsonschema.validate(c, schema("check"), format_checker=jsonschema.FormatChecker())
    ref = c["referee"]
    assert ref["variants"] == 20 and ref["confirmed"] is True and ref["no_bigger_than_search"] is False
    assert cli.main(args) == 0
    assert "variant(s) tried" in capsys.readouterr().out
    lines = outcomes.read_text().splitlines()
    assert len(lines) == 2
    for line in lines:
        jsonschema.validate(json.loads(line), schema("claim-outcome"), format_checker=jsonschema.FormatChecker())
    assert cli.main(["outcomes", str(outcomes)]) == 0
    assert "| agent-x | 2 | 2 (100%) | 0 |" in capsys.readouterr().out
    assert cli.main(["outcomes", str(outcomes), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["claims"] == 2


def test_check_without_variants_has_no_referee_section(repo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(check, "host_calibrated", lambda cal=None: True)
    c = check.run_check(f"{sys.executable} bench.py", "base", "HEAD", {"direction": "faster", "ratio": 0.5},
                        runs=6, warmup=0, seed=1, repo=str(repo))
    assert "referee" not in c


@pytest.mark.parametrize("extra", [["--variants", "0"], ["--variants", "5", "--exploration-runs", "0"]])
def test_check_rejects_bad_referee_flags(extra):
    assert cli.main(["check", "--cmd", "x", "--base", "base", "--claim", "2x faster", *extra]) == 2


def test_outcomes_cli_errors_and_empty(tmp_path, capsys):
    assert cli.main(["outcomes", str(tmp_path / "missing.jsonl")]) == 2
    f = tmp_path / "o.jsonl"
    f.write_text("")
    assert cli.main(["outcomes", str(f)]) == 0
    assert "No claim outcomes" in capsys.readouterr().out
