"""Published numbers must trace to docs/numbers.json, and the registry to the recorded script output."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = json.loads((ROOT / "docs" / "numbers.json").read_text())
# Percentages that are parameters (planted effects, thresholds, alpha, mew's 25% CV cut-off), not measurements.
PARAMETERS = {"1%", "2%", "5%", "10%", "20%", "25%", "95%", "100%", "105%", "110%", "120%", "150%", "200%"}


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
        recorded = REG["datasets"][n["dataset"]]["recorded"][n["script"]]  # where that run's output is kept verbatim
        assert _found_in_order((ROOT / recorded).read_text(), n["match"]), f"{key}: {n['match']} not in {recorded}"


def test_every_key_names_its_run():
    # Old numbers stay registered (the docs show both runs), but a key must say which run it is from.
    roles = {"exploratory_": "exploratory", "holdout_": "held-out"}
    for key, n in REG["numbers"].items():
        prefix = next((p for p in roles if key.startswith(p)), None)
        assert prefix, f"{key}: prefix it exploratory_ or holdout_"
        assert REG["datasets"][n["dataset"]]["role"].startswith(roles[prefix]), key


def test_launch_copy_quotes_the_held_out_run():
    # The pre-registration says a missed bar means the docs quote held-out values; the README's cost line must.
    readme = (ROOT / "README.md").read_text()
    for key in ("holdout_paired10_fpr_ubuntu", "holdout_paired10_power10_ubuntu", "holdout_paired10_power5_ubuntu"):
        assert REG["numbers"][key]["value"] in readme, key


def _values():
    vals = {n["value"] for n in REG["numbers"].values()} | {e["value"] for e in REG["external"].values()}
    return vals | {v[:-3] + "%" for v in vals if v.endswith(".0%")}  # 100.0% is written 100%


def test_headline_docs_quote_only_registered_numbers():
    allowed = _values() | PARAMETERS
    pages = ["docs/FAQ.md", "docs/index.md", *(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs/recipes").glob("*.md"))]
    for f in ("README.md", "llms.txt", "docs/COMPARISON.md", *pages):
        text = (ROOT / f).read_text()
        stray = sorted(set(re.findall(r"(?<![\d.])\d+(?:\.\d+)?%", text)) - allowed)
        assert not stray, f"{f} quotes {stray}: register them in docs/numbers.json (with their script) or remove them"


def test_a_changed_number_would_fail(tmp_path):
    # The check above is only useful if it can fail: an edited rate is not in the registry.
    assert "75.6%" not in _values() | PARAMETERS
    assert "exploratory_paired10_fpr_ubuntu" in REG["numbers"]  # the renamed keys are still checked above
