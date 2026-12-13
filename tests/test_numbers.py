"""Published numbers must trace to docs/numbers.json, and the registry to the recorded script output."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = json.loads((ROOT / "docs" / "numbers.json").read_text())
# Percentages that are parameters (planted effects, thresholds, alpha, mew's 25% CV cut-off), not measurements.
PARAMETERS = {"1%", "2%", "5%", "10%", "20%", "25%", "100%", "105%", "110%", "120%", "150%", "200%"}
# Where each script's output is recorded verbatim in the docs.
RECORDED = {"scripts/threshold_vs_paired.py": "docs/calibration/threshold-vs-paired.md",
            "scripts/methodology_table.py": "docs/METHODOLOGY.md"}


def _found_in_order(text, parts):
    pos = 0
    for part in parts:
        i = text.find(part, pos)
        if i < 0:
            return False
        pos = i + len(part)
    return True


def test_every_registered_number_is_in_its_recorded_output():
    for key, n in REG["numbers"].items():
        assert n["dataset"] in REG["datasets"], key
        assert (ROOT / n["script"]).exists(), key
        assert n["value"] in "".join(n["match"]), key
        doc = (ROOT / RECORDED[n["script"]]).read_text()
        assert _found_in_order(doc, n["match"]), f"{key}: {n['match']} not in {RECORDED[n['script']]}"


def _values():
    vals = {n["value"] for n in REG["numbers"].values()} | {e["value"] for e in REG["external"].values()}
    return vals | {v[:-3] + "%" for v in vals if v.endswith(".0%")}  # 100.0% is written 100%


def test_headline_docs_quote_only_registered_numbers():
    allowed = _values() | PARAMETERS
    for f in ("README.md", "llms.txt", "docs/COMPARISON.md"):
        text = (ROOT / f).read_text()
        stray = sorted(set(re.findall(r"(?<![\d.])\d+(?:\.\d+)?%", text)) - allowed)
        assert not stray, f"{f} quotes {stray}: register them in docs/numbers.json (with their script) or remove them"


def test_a_changed_number_would_fail(tmp_path):
    # The check above is only useful if it can fail: an edited rate is not in the registry.
    assert "75.6%" not in _values() | PARAMETERS
