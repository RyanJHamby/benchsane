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
    roles = {"exploratory_": "exploratory", "holdout_": "held-out", "ledger1_": "ledger check 1", "ledger2_": "ledger check 2"}
    for key, n in REG["numbers"].items():
        prefix = next((p for p in roles if key.startswith(p)), None)
        assert prefix, f"{key}: prefix it with one of {sorted(roles)}"
        assert REG["datasets"][n["dataset"]]["role"].startswith(roles[prefix]), key


def test_ranges_cover_every_run():
    # A single run flattered the README once (journal, 2026-12-23): a range must be the real extremes over all runs.
    for name, r in REG["ranges"].items():
        assert {REG["numbers"][k]["dataset"] for k in r["runs"]} == set(REG["datasets"]), name
        values = sorted((REG["numbers"][k]["value"] for k in r["runs"]), key=lambda v: float(v.rstrip("%x")))
        assert (r["low"], r["high"]) == (values[0], values[-1]), name


def test_launch_copy_quotes_ranges_not_one_run():
    def text(key):
        r = REG["ranges"][key]
        return f"{r['low']} to {r['high']}".replace("100.0%", "100%")

    headline = ("paired10_fpr_ubuntu", "paired10_power10_ubuntu", "paired30_power10_ubuntu", "suite40_power10_ubuntu")
    for page in ("README.md", "llms.txt", "docs/llms.txt", "docs/FAQ.md"):
        copy = " ".join((ROOT / page).read_text().split())
        for key in headline:
            assert text(key) in copy, f"{page}: {text(key)}"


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
