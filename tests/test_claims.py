import json
from pathlib import Path

import pytest

from benchsane import claims, cli

CORPUS = Path(__file__).parent / "data" / "claims_corpus.jsonl"


@pytest.mark.parametrize("text,direction,ratio", [
    ("This makes parsing 2x faster.", "faster", 0.5),
    ("Decoding is 1.2x slower on ARM.", "slower", 1.2),
    ("The new path is 3 times faster.", "faster", 1 / 3),
    ("Builds take 15% less time.", "faster", 0.85),
    ("Queries are 20% slower.", "slower", 1.2),
    ("A median speedup 5.57x per pass.", "faster", 1 / 5.57),
    ("Gives a 1,422.1x composite rejection speedup.", "faster", 1 / 1422.1),
])
def test_reads_single_magnitudes_as_time_ratios(text, direction, ratio):
    c = claims.classify(text)
    assert c["claim"] and c["direction"] == direction
    assert c["ratio"] == pytest.approx(ratio, rel=1e-4)


@pytest.mark.parametrize("text,direction", [
    ("Speed up reachability analysis when branches merge.", "faster"),
    ("Reduces latency for cached requests.", "faster"),
    ("perf(engine): overlap prefetch with scans", "faster"),
    ("Encoding is 10-25% faster on large strings.", "faster"),         # range: no single magnitude
    ("timeout -> ok, over 609x faster", "faster"),                     # a lower bound, not a value
    ("The compressor is 1.29, 1.18 and 1.17 times faster.", "faster"),  # several values
])
def test_direction_without_a_single_magnitude(text, direction):
    c = claims.classify(text)
    assert c["claim"] and c["direction"] == direction and c["ratio"] is None


@pytest.mark.parametrize("text", [
    "Fresh installs can resolve PyAV alongside Faster-Whisper 1.2.1.",
    "On x86-64 the compressor is not faster than the library.",
    "RTX 5090: no gain and no loss.",
    "The faster one publishes the file.",
    "It reports latency and speedup using the median across rounds.",
    "Cells: 70 faster, 4 slower.",   # both directions: left to a person
    "This should be faster.",         # speculation without a number
    "Bump version from 3.3.0 to 3.4.0",
])
def test_not_claims(text):
    assert not claims.classify(text)["claim"]


def test_percent_magnitudes_are_flagged_ambiguous():
    assert claims.classify("Now 30% faster.")["basis"] == "ambiguous_percent"
    assert claims.classify("Now 2x faster.")["basis"] == "factor"


def test_extract_skips_code_and_tables_and_keeps_order():
    body = "Speeds up startup.\n\n```\n10x faster in this log\n```\n| a | 3x faster |\nAlso 2x faster on ARM."
    found = claims.extract(body)
    assert [c["text"] for c in found] == ["Speeds up startup.", "Also 2x faster on ARM."]
    assert found[1]["ratio"] == pytest.approx(0.5)


def test_parse_claim_needs_one_magnitude():
    assert claims.parse_claim("2x faster")["ratio"] == pytest.approx(0.5)
    with pytest.raises(ValueError):
        claims.parse_claim("much faster")


def _score(rows):
    tp = fp = fn = 0
    for r in rows:
        if r["claim"] is None:
            continue
        got = claims.classify(r["text"])
        tp += r["claim"] and got["claim"]
        fp += (not r["claim"]) and got["claim"]
        fn += r["claim"] and not got["claim"]
        if r["claim"] and got["claim"]:
            assert got["direction"] == r["direction"], r["text"]
    return tp / (tp + fp), tp / (tp + fn)


def test_corpus_precision_and_recall_floors():
    """Floors sit a little under the measured values (journal, 2026-12-11) to catch regressions."""
    rows = [json.loads(line) for line in CORPUS.read_text(encoding="utf-8").splitlines()]
    dev_p, dev_r = _score([r for r in rows if r["split"] == "dev"])
    test_p, test_r = _score([r for r in rows if r["split"] == "test"])
    assert dev_p >= 0.95 and dev_r >= 0.82
    assert test_p >= 0.90 and test_r >= 0.75


def test_cli_lists_claims(tmp_path, capsys):
    f = tmp_path / "pr.md"
    f.write_text("Refactor.\n\nParsing is now 2x faster.\n")
    assert cli.main(["claims", str(f), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out[0]["direction"] == "faster" and out[0]["ratio"] == pytest.approx(0.5)
    f.write_text("Refactor only.\n")
    assert cli.main(["claims", str(f)]) == 1
