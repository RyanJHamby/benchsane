import json
import random
from importlib import resources

import jsonschema
import pytest

from benchsane import calibrate as cal
from benchsane import cli
from benchsane.stats import wilson


def schema():
    return json.loads((resources.files("benchsane") / "schemas" / "calibration.schema.json").read_text())


def synthetic(effect, runs, seed, cv=0.01):
    """Paired trial with independent noise per run, so A/A has a known nominal false-positive rate."""
    r = random.Random(seed)
    return [[r.gauss(1.0, cv), r.gauss(1.0 + effect, cv)] for _ in range(runs)]


def test_wilson_matches_known_values():
    lo, hi = wilson(0, 100)
    assert lo == pytest.approx(0, abs=1e-12) and 0.03 < hi < 0.04  # rule of three is ~0.03; Wilson is a little wider
    lo, hi = wilson(50, 100)
    assert lo == pytest.approx(0.404, abs=0.002) and hi == pytest.approx(0.596, abs=0.002)
    assert wilson(0, 0) == (0.0, 1.0)


def test_score_separates_noise_from_planted_effects():
    trials = {"aa": [synthetic(0, 30, s) for s in range(60)],
              "0.1": [synthetic(0.10, 30, 1000 + s) for s in range(30)]}
    row = cal.score(trials, levels=(0.95, 0.99), resamples=400)["by_n"]["30"]
    assert row["aa"]["0.95"]["rate"] < 0.15
    assert row["aa"]["0.99"]["hits"] <= row["aa"]["0.95"]["hits"]
    big = row["effects"][0]
    assert big["nominal"] == 0.1
    assert big["power"]["0.95"]["rate"] == 1.0
    assert big["effective"] == pytest.approx(0.10, abs=0.02)


def test_score_rescoring_fewer_blocks_never_adds_power():
    trials = {"aa": [synthetic(0, 30, s) for s in range(10)],
              "0.02": [synthetic(0.02, 30, 500 + s) for s in range(20)]}
    res = cal.score(trials, levels=(0.95,), resamples=300, n_values=[6])
    assert set(res["by_n"]) == {"6", "30"}
    assert res["by_n"]["6"]["effects"][0]["power"]["0.95"]["hits"] <= res["by_n"]["30"]["effects"][0]["power"]["0.95"]["hits"]


def test_minimum_detectable_interpolates_and_reports_none():
    effects = [{"effective": 0.01, "power": {"0.95": {"rate": 0.2}}},
               {"effective": 0.05, "power": {"0.95": {"rate": 1.0}}}]
    assert cal.minimum_detectable(effects, "0.95") == pytest.approx(0.01 + 0.04 * (0.6 / 0.8))
    assert cal.minimum_detectable(effects[:1], "0.95") is None


def test_planted_slowdown_is_called_slower_not_faster():
    trials = {"aa": [], "0.2": [synthetic(0.2, 20, 7)]}
    e = cal.score(trials, levels=(0.95,), resamples=300)["by_n"]["20"]["effects"][0]
    assert e["power"]["0.95"]["hits"] == 1


def test_end_to_end_run_matches_schema(tmp_path):
    out = tmp_path / "cal"
    r, env = cal.calibrate(trials=1, runs=3, warmup=0, effects=(0.5,), target_seconds=0.002, n_values=(), seed=3,
                           resamples=200, out=str(out))
    saved = json.loads((out / "calibration.json").read_text())
    jsonschema.validate(saved, schema(), format_checker=jsonschema.FormatChecker())
    assert len(saved["trials"]["aa"]) == 1 and len(saved["trials"]["aa"][0]) == 3
    assert len(saved["trials"]["0.5"]) == 1
    assert "# benchsane: calibration" in (out / "report.md").read_text()
    assert (out / "env.json").exists()


def test_rescore_uses_saved_trials_only(tmp_path):
    trials = {"aa": [synthetic(0, 12, s) for s in range(5)], "0.1": [synthetic(0.1, 12, 50 + s) for s in range(5)]}
    saved = {"schema": cal.SCHEMA_CALIBRATION, "tool": "t", "created_at": "2026-01-01T00:00:00Z",
             "design": {"workload": "python_loop", "target_seconds": 0.1, "iterations": 1, "startup_seconds": 0.01,
                        "trials": 5, "runs": 12, "warmup_rounds": 0, "effects": [0.1], "levels": [0.95],
                        "statistic": "median_of_paired_ratios", "ci_method": "percentile_bootstrap", "resamples": 200, "seed": 1},
             "results": cal.score(trials, (0.95,), 200), "trials": trials}
    new = cal.rescore(saved, levels=(0.99,), n_values=(6,))
    jsonschema.validate(new, schema(), format_checker=jsonschema.FormatChecker())
    assert new["design"]["levels"] == [0.99]
    assert set(new["results"]["by_n"]) == {"6", "12"}
    path = tmp_path / "c.json"
    path.write_text(json.dumps(saved))
    assert cli.main(["calibrate", "--rescore", str(path), "--levels", "0.99", "--json"]) == 0


def test_cli_refuses_to_overwrite_and_needs_out(tmp_path, capsys):
    assert cli.main(["calibrate"]) == 2
    (tmp_path / "calibration.json").write_text("{}")
    assert cli.main(["calibrate", "--out", str(tmp_path)]) == 2
    assert cli.main(["calibrate", "--out", str(tmp_path / "x"), "--levels", "95"]) == 2


def test_schema_command_prints_calibration_schema(capsys):
    assert cli.main(["schema", "calibration"]) == 0
    assert json.loads(capsys.readouterr().out)["properties"]["schema"]["const"] == cal.SCHEMA_CALIBRATION


def test_merge_pools_shards_and_refuses_mismatched_effects():
    def shard(seed, effects=("0.1",)):
        trials = {"aa": [synthetic(0, 8, seed)], **{e: [synthetic(float(e), 8, seed + 1)] for e in effects}}
        return {"schema": cal.SCHEMA_CALIBRATION, "design": {"trials": 1, "iterations": 10, "seed": seed}, "trials": trials}
    m = cal.merge([shard(1), shard(2)])
    assert len(m["trials"]["aa"]) == 2 and m["design"]["trials"] == 2 and m["design"]["merged_from"] == 2
    with pytest.raises(ValueError):
        cal.merge([shard(1), shard(2, ("0.2",))])


def test_size_workload_grows_probe_past_startup_jitter(monkeypatch):
    startup, per_iter = 0.020, 1e-7  # 20 ms startup, 0.1 µs per iteration
    calls = []

    def fake(iterations, reps):
        calls.append(iterations)
        jitter = 0.004 if iterations else 0.0  # probes read 4 ms fast, as if startup varied
        return startup + iterations * per_iter - jitter

    monkeypatch.setattr(cal, "_median_time", fake)
    iterations, measured_startup = cal.size_workload(0.1, probe_iterations=10_000)
    assert measured_startup == startup
    assert calls[-1] * per_iter >= 0.05  # the final probe ran long enough to swamp the jitter
    assert iterations == pytest.approx(1_000_000, rel=0.1)


def test_rescore_with_sign_interval_records_method_and_is_no_bolder():
    trials = {"aa": [synthetic(0, 30, s) for s in range(80)], "0.05": [synthetic(0.05, 30, 500 + s) for s in range(20)]}
    saved = {"schema": cal.SCHEMA_CALIBRATION, "tool": "t", "created_at": "c", "trials": trials,
             "design": {"levels": [0.95, 0.99], "resamples": 300, "ci_method": "percentile_bootstrap", "iterations": 1,
                        "target_seconds": 0.1, "startup_seconds": 0.01, "trials": 80, "runs": 30, "warmup_rounds": 0,
                        "seed": 0, "statistic": "median_of_paired_ratios"}}
    boot = cal.rescore(saved)
    sign = cal.rescore(saved, method="sign")
    assert sign["design"]["ci_method"] == "sign_test_exact"
    assert cal.rescore(sign)["design"]["ci_method"] == "sign_test_exact"  # saved method is kept
    b, s = boot["results"]["by_n"]["30"], sign["results"]["by_n"]["30"]
    assert s["aa"]["0.99"]["hits"] <= b["aa"]["0.99"]["hits"] + 1
    assert "sign-test" in cal.render_report(sign)
