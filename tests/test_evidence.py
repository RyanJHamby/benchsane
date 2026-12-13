import copy
import json
import sys
from importlib import resources

import jsonschema

from benchsane import cli, evidence
from benchsane.ab import run_ab

FAST = f"{sys.executable} -c 'pass'"


def schema():
    return json.loads((resources.files("benchsane") / "schemas" / "evidence.schema.json").read_text())


def make(tmp_path):
    out = tmp_path / "r"
    run_ab(FAST, FAST, runs=4, warmup=0, seed=5, out=str(out))
    result = json.loads((out / "samples.json").read_text())
    env = json.loads((out / "env.json").read_text())
    return result, env, out


def test_block_matches_schema_and_verifies_against_its_samples(tmp_path):
    result, env, _ = make(tmp_path)
    block = evidence.from_result(result, env)
    jsonschema.validate(block, schema(), format_checker=jsonschema.FormatChecker())
    report = evidence.verify(block, result)
    assert report["ok"], report
    assert any("smoke test" in w for w in report["warnings"])  # 4 blocks


def test_render_then_find_round_trips(tmp_path):
    result, env, _ = make(tmp_path)
    block = evidence.from_result(result, env)
    body = "Speeds up parsing.\n\n" + evidence.render(block) + "\nThanks!"
    assert evidence.find(body) == [block]


def test_find_reports_broken_json_instead_of_dropping_it():
    found = evidence.find("```benchsane-evidence\n{not json\n```")
    assert len(found) == 1 and "_error" in found[0]
    assert not evidence.verify(found[0])["ok"]


def test_tampered_numbers_are_caught(tmp_path):
    result, env, _ = make(tmp_path)
    block = evidence.from_result(result, env)
    bad = copy.deepcopy(block)
    bad["comparison"]["ratio"] = bad["comparison"]["ci"]["ratio_lower"] / 2
    problems = evidence.verify(bad)["problems"]
    assert any("outside its own interval" in p for p in problems)
    assert any("change_percent" in p for p in problems)


def test_verdict_must_follow_from_interval(tmp_path):
    result, env, _ = make(tmp_path)
    block = evidence.from_result(result, env)
    c = block["comparison"]
    c.update(ratio=0.8, change_percent=-20.0, verdict="slower")
    c["ci"].update(ratio_lower=0.7, ratio_upper=0.9)
    assert any("doesn't follow" in p for p in evidence.verify(block)["problems"])


def test_wrong_samples_are_caught(tmp_path):
    result, env, _ = make(tmp_path)
    block = evidence.from_result(result, env)
    other = copy.deepcopy(result)
    other["samples"]["A"][0]["process.wall_time"] *= 3
    assert any("samples_sha256" in p for p in evidence.verify(block, other)["problems"])


def test_redacted_commands_have_no_rerun(tmp_path):
    out = tmp_path / "r"
    run_ab(FAST, FAST, runs=3, warmup=0, seed=1, out=str(out), redact=True)
    block = evidence.from_result(json.loads((out / "samples.json").read_text()))
    assert block["rerun"] is None
    assert any("redacted" in w for w in evidence.verify(block)["warnings"])


def test_cli_export_and_verify(tmp_path, capsys):
    _, _, out = make(tmp_path)
    assert cli.main(["export", str(out / "samples.json"), "--to", "evidence"]) == 0
    body = tmp_path / "pr.md"
    body.write_text("My PR\n\n" + capsys.readouterr().out)
    assert cli.main(["evidence", "verify", str(body), "--samples", str(out / "samples.json")]) == 0
    assert "recomputed from samples" in capsys.readouterr().out
    empty = tmp_path / "empty.md"
    empty.write_text("2x faster, trust me")
    assert cli.main(["evidence", "verify", str(empty)]) == 4


def test_cli_verify_fails_on_tampered_block(tmp_path, capsys):
    result, env, _ = make(tmp_path)
    block = evidence.from_result(result, env)
    block["comparison"]["verdict"] = "faster" if block["comparison"]["verdict"] != "faster" else "slower"
    f = tmp_path / "b.json"
    f.write_text(json.dumps(block))
    assert cli.main(["evidence", "verify", str(f)]) == 1
    assert "PROBLEMS" in capsys.readouterr().out


def test_block_records_sign_interval_and_bootstrap_blocks_still_verify(tmp_path):
    result, env, _ = make(tmp_path)
    block = evidence.from_result(result, env)
    assert block["comparison"]["ci"]["method"] == "sign_test_exact"
    boot_out = tmp_path / "boot"
    run_ab(FAST, FAST, runs=12, warmup=0, seed=5, out=str(boot_out), ci_method="bootstrap")
    boot = json.loads((boot_out / "samples.json").read_text())
    boot_block = evidence.from_result(boot, env)
    assert boot_block["comparison"]["ci"]["method"] == "percentile_bootstrap"
    assert evidence.verify(boot_block, boot)["ok"]
    mislabelled = copy.deepcopy(boot_block)
    mislabelled["comparison"]["ci"]["method"] = "sign_test_exact"  # same numbers, wrong method: recompute disagrees
    assert not evidence.verify(mislabelled, boot)["ok"]


def test_edited_claim_sentence_is_caught(tmp_path):
    """The sentence is what people quote: changing its number must fail, with or without samples."""
    result, env, _ = make(tmp_path)
    block = evidence.from_result(result, env)
    assert evidence.verify(block, result)["ok"]
    tampered = copy.deepcopy(block)
    c = tampered["comparison"]
    # Keep the numbers, change only the words people read (e.g. "6.2% slower" -> "16.2% slower").
    tampered["claim"] = tampered["claim"].replace("No detectable difference between candidate and baseline",
                                                  "Candidate is 16.2% slower than baseline", 1)
    if tampered["claim"] == block["claim"]:  # this run produced a different verdict phrase
        tampered["claim"] = "1" + tampered["claim"]
    for res in (None, result):
        report = evidence.verify(tampered, res)
        assert not report["ok"] and any("claim sentence" in p for p in report["problems"]), (c["verdict"], report)
    widened = copy.deepcopy(block)
    widened["claim"] = widened["claim"].replace("% CI ", "% CI -9", 1)
    assert not evidence.verify(widened)["ok"]
