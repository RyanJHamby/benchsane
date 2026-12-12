import json
import math
import random
from importlib import resources

import jsonschema
import pytest

from benchsane import cli, formats, plan
from benchsane.calibrate import SCHEMA_CALIBRATION


def schema():
    return json.loads((resources.files("benchsane") / "schemas" / "plan.schema.json").read_text())


def aa_result(n, cv, seed=0):
    r = random.Random(seed)
    m = formats.PRIMARY_METRIC
    return {"schema": formats.SCHEMA_RESULT, "mode": "aa", "arms": {"baseline": "A", "candidate": "A2"},
            "samples": {"A": [{m: r.gauss(1.0, cv)} for _ in range(n)], "A2": [{m: r.gauss(1.0, cv)} for _ in range(n)]}}


def calibration(trials, runs, cv, seed=0):
    r = random.Random(seed)
    return {"schema": SCHEMA_CALIBRATION,
            "trials": {"aa": [[[r.gauss(1.0, cv), r.gauss(1.0, cv)] for _ in range(runs)] for _ in range(trials)]}}


def test_noisier_hosts_need_more_blocks():
    quiet = plan.make_plan([aa_result(60, 0.01)], effect=0.05, sims=500)
    noisy = plan.make_plan([aa_result(60, 0.05)], effect=0.05, sims=500)
    assert quiet["runs_needed"] is not None and noisy["runs_needed"] is not None
    assert quiet["runs_needed"] < noisy["runs_needed"]
    jsonschema.validate(quiet, schema(), format_checker=jsonschema.FormatChecker())


def test_power_grows_with_effect_and_is_near_alpha_without_one():
    noise, _ = plan.noise_from(calibration(20, 30, 0.02))
    assert plan.power(noise, 0.10, 30, sims=500) > plan.power(noise, 0.02, 30, sims=500)
    assert plan.power(noise, 1e-9, 30, sims=2000) < 0.05  # one-sided slower calls with no effect stay under alpha/2-ish


def test_noise_is_centred():
    noise, src = plan.noise_from(aa_result(40, 0.02))
    import statistics
    assert statistics.median(noise) == pytest.approx(0, abs=1e-12)
    assert "A/A" in src


def test_unreachable_target_returns_none_and_exit_1(tmp_path, capsys):
    f = tmp_path / "aa.json"
    f.write_text(json.dumps(aa_result(30, 0.3)))
    rc = cli.main(["plan", "--from", str(f), "--effect", "0.01", "--max-runs", "20", "--simulations", "200"])
    assert rc == 1
    assert "No run count up to 20" in capsys.readouterr().out


def test_refuses_too_few_blocks_and_wrong_files(tmp_path):
    with pytest.raises(ValueError):
        plan.noise_from(aa_result(5, 0.01))
    with pytest.raises(ValueError):
        plan.noise_from({"schema": "benchsane.env/v1"})
    with pytest.raises(ValueError):
        plan.make_plan([aa_result(30, 0.01)], effect=0)


def test_cli_json_matches_schema(tmp_path, capsys):
    f = tmp_path / "cal.json"
    f.write_text(json.dumps(calibration(10, 30, 0.01)))
    assert cli.main(["plan", "--from", str(f), "--effect", "0.05", "--simulations", "300", "--json"]) == 0
    p = json.loads(capsys.readouterr().out)
    jsonschema.validate(p, schema(), format_checker=jsonschema.FormatChecker())
    assert math.isclose(p["design"]["effect"], 0.05)
