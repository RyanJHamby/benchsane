# SPDX-License-Identifier: Apache-2.0
"""Search-aware refereeing of speed claims.

An agent that tries many variants and keeps the one that measured fastest reports an inflated speedup, even when no
variant changed anything: picking the best of N noisy measurements is selection, and its winner is biased (the
winner's curse). `benchsane check` already re-measures a claim on fresh runs it controls, which is the correction. This
module adds two things to that confirmation:

- The search-alone speedup: the median speedup a search of the same size reports with no real change at all, on the
  noise this confirmation measured. A claim no bigger than that is what the search alone typically produces.
- A claim-outcome record (benchsane.claim-outcome/v1, one JSON line) that can be appended to a file, so the share of an
  agent's claims that survive confirmation becomes a track record.

The noise model resamples the confirmation's own paired log-ratios, centred on their median and given random signs.
Under no change a pair's log-ratio is as likely to be negative as positive, so the sign flips are allowed; centring
removes the real effect, if any. Exploration on a different machine can be noisier or quieter than this; the
estimate says what the search would produce here.

Only the median is reported. On calibration run 49453479783 it matched real best-of-N searches over A/A trials within
1.0 point on every runner label (N = 5, 20, 50), but an upper quantile taken from one 30-pair confirmation was too low:
real search winners beat its 95th percentile in 7-27% of cases, because noise varies between runs more than within one.
docs/REFEREE.md has the numbers.
"""

from __future__ import annotations

import json
import math
import random
import statistics
from collections.abc import Iterable
from typing import Any

from . import formats

SCHEMA_OUTCOME = "benchsane.claim-outcome/v1"
SIMS = 2000
MAX_VARIANTS = 10000
POOL = 20000


def search_alone(logs: list[float], variants: int, runs: int, sims: int = SIMS, seed: int = 0) -> dict[str, Any]:
    """The median speedup (as a fraction, 0.05 = 5% faster) a best-of-`variants` search reports with no real change.

    Each simulated variant is the median of `runs` paired log-ratios drawn from the centred, sign-flipped noise (a pool
    of POOL such variants is drawn once); the search keeps the fastest. Returns the median over
    `sims` searches.
    """
    if not 1 <= variants <= MAX_VARIANTS:
        raise ValueError(f"variants must be between 1 and {MAX_VARIANTS}, got {variants}")
    if runs < 1:
        raise ValueError(f"exploration runs must be at least 1, got {runs}")
    if len(logs) < 2:
        raise ValueError("need at least 2 paired runs to model the noise")
    centre = statistics.median(logs)
    noise = [x - centre for x in logs]
    rng = random.Random(seed)
    # A pool of no-change variant measurements, then each search draws `variants` of them and keeps the fastest.
    pool = [statistics.median(rng.choice(noise) * rng.choice((-1, 1)) for _ in range(runs)) for _ in range(POOL)]
    wins = []
    for _ in range(sims):
        best = min(pool[rng.randrange(POOL)] for _ in range(variants))
        wins.append(-math.expm1(best))  # time ratio exp(best) < 1 means faster; speedup = 1 - ratio
    return {"variants": variants, "runs": runs, "sims": sims, "seed": seed, "median": statistics.median(wins)}


def assess(logs: list[float], claim: dict[str, Any], verdict: str, variants: int, runs: int, sims: int = SIMS,
           seed: int = 0) -> dict[str, Any]:
    """The referee section of a check: the search-alone speedup and how the claim compares with it.

    The confirmation verdict (from `check`) stays authoritative. `confirmed` is true only when that verdict is
    "supported"; `no_bigger_than_search` is true when a "faster" claim is at or under the search-alone median.
    """
    alone = search_alone(logs, variants, runs, sims, seed)
    ratio = claim.get("ratio")
    claimed = None if ratio is None or claim.get("direction") != "faster" else 1 - ratio
    return {
        "variants": variants, "exploration_runs": runs,
        "search_alone": {"median": alone["median"], "sims": alone["sims"], "seed": alone["seed"]},
        "claimed_speedup": claimed,
        "no_bigger_than_search": None if claimed is None else claimed <= alone["median"],
        "confirmed": verdict == "supported",
    }


def outcome(check_result: dict[str, Any], agent: str | None = None) -> dict[str, Any]:
    """One claim-outcome record from a check result (with or without a referee section)."""
    ref = check_result.get("referee") or {}
    return {
        "schema": SCHEMA_OUTCOME, "tool": formats.tool(), "created_at": formats.now(),
        "agent": agent,
        "claim": check_result["claim"],
        "refs": {"base": check_result["refs"]["base"], "head": check_result["refs"]["head"]},
        "variants": ref.get("variants"),
        "no_bigger_than_search": ref.get("no_bigger_than_search"),
        "verdict": check_result["verdict"],
        "confirmed": check_result["verdict"] == "supported",
        "measured": {"ratio": check_result["measured"]["ratio"], "ci95": check_result["measured"]["ci95"],
                     "blocks": check_result["measured"]["blocks"]},
        "host_calibrated": check_result["host_calibrated"],
    }


def append(path: str, record: dict[str, Any]) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, sort_keys=True) + "\n")


def read(path: str) -> list[dict[str, Any]]:
    """Claim-outcome records from a JSON-lines file; lines with another schema are skipped."""
    out = []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"{path}:{i}: not JSON ({e.msg})") from None
            if isinstance(rec, dict) and rec.get("schema") == SCHEMA_OUTCOME:
                out.append(rec)
    return out


def track_records(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per agent: claims, confirmed, and claims no bigger than search alone. Only calibrated-host outcomes count."""
    by: dict[str, dict[str, Any]] = {}
    for r in records:
        if not r.get("host_calibrated"):
            continue
        a = by.setdefault(r.get("agent") or "(unnamed)", {"agent": r.get("agent") or "(unnamed)", "claims": 0,
                                                            "confirmed": 0, "no_bigger_than_search": 0})
        a["claims"] += 1
        a["confirmed"] += bool(r.get("confirmed"))
        a["no_bigger_than_search"] += bool(r.get("no_bigger_than_search"))
    rows = sorted(by.values(), key=lambda a: (-a["claims"], a["agent"]))
    for a in rows:
        a["confirmed_share"] = a["confirmed"] / a["claims"]
    return rows


def render(ref: dict[str, Any]) -> str:
    s = ref["search_alone"]
    head = (f"- Search: {ref['variants']} variant(s) tried, {ref['exploration_runs']} run(s) each. On this noise, a search "
            f"that size with no real change typically reports a {s['median'] * 100:.1f}% speedup (median).")
    if ref["claimed_speedup"] is None:
        return head
    tail = (" The claimed speedup is no bigger than that, so the search alone typically produces it."
            if ref["no_bigger_than_search"] else " The claimed speedup is bigger than that.")
    return head + tail + (" Fresh runs confirm it." if ref["confirmed"] else " Fresh runs don't confirm it.")
