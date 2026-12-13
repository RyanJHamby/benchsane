# SPDX-License-Identifier: Apache-2.0
"""Small, dependency-free statistics. Seeded so reports reproduce."""
from __future__ import annotations

import math
import random
import statistics as st
from collections.abc import Iterable, Sequence
from typing import Any


def summary(xs: Iterable[float]) -> dict[str, float]:
    vals = list(xs)
    med = st.median(vals)
    return {"n": len(vals), "median": med, "mean": st.fmean(vals), "min": min(vals), "max": max(vals),
            "mad": st.median(abs(x - med) for x in vals),
            "cv": (st.stdev(vals) / st.fmean(vals)) if len(vals) > 1 and st.fmean(vals) else 0.0}


def _pct(sorted_xs: Sequence[float], q: float) -> float:
    i = q * (len(sorted_xs) - 1)
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (i - lo)


CI_METHODS = {"bootstrap": "percentile_bootstrap", "sign": "sign_test_exact"}
CI_METHOD_KEYS = {v: k for k, v in CI_METHODS.items()}


def sign_ci(xs: Iterable[float], level: float = 0.95) -> tuple[float, float, float]:
    """Exact distribution-free interval for the median of xs, from order statistics (sign-test inversion).

    Coverage is at least `level` for independent draws, with no assumption about the shape of the
    distribution. Returns (lo, hi, achieved_level); (-inf, inf, 1.0) when n is too small for `level`.
    """
    ordered = sorted(xs)
    n = len(ordered)
    alpha = (1 - level) / 2
    cdf, k = 0.0, 0
    for j in range(n):
        p = math.comb(n, j) / 2 ** n
        if cdf + p > alpha:
            break
        cdf += p
        k = j + 1
    if k == 0:
        return -math.inf, math.inf, 1.0
    return ordered[k - 1], ordered[n - k], 1 - 2 * cdf


def ratio_ci(a: Sequence[float], b: Sequence[float], paired: bool = False, level: float = 0.95, resamples: int = 5000,
             seed: int = 1, method: str = "bootstrap") -> dict[str, Any]:
    """Ratio b/a of medians (or median of pairwise ratios) with a CI.

    method "bootstrap" is a percentile bootstrap. method "sign" (paired only) is the exact order-statistic
    interval from `sign_ci`, which is wider at small n but never runs narrow.
    """
    if method == "sign":
        if not paired or len(a) != len(b):
            raise ValueError("the sign interval needs paired samples of equal length")
        logs = [math.log(y / x) for x, y in zip(a, b)]
        lo, hi, achieved = sign_ci(logs, level)
        if lo == -math.inf:  # too few pairs for this level: report the full range and the coverage it really has
            lo, hi, achieved = min(logs), max(logs), 1 - 2 / 2 ** len(logs)
        return {"ratio": math.exp(st.median(logs)), "lo": math.exp(lo), "hi": math.exp(hi), "level": level, "paired": True,
                "method": "sign", "achieved_level": achieved}
    if method != "bootstrap":
        raise ValueError(f"unknown interval method {method!r}")
    rng = random.Random(seed)
    if paired:
        if len(a) != len(b):
            raise ValueError("paired comparison needs equal-length samples")
        logs = [math.log(y / x) for x, y in zip(a, b)]
        point = math.exp(st.median(logs))
        boots = sorted(math.exp(st.median(rng.choices(logs, k=len(logs)))) for _ in range(resamples))
    else:
        point = st.median(b) / st.median(a)
        boots = sorted(st.median(rng.choices(b, k=len(b))) / st.median(rng.choices(a, k=len(a))) for _ in range(resamples))
    alpha = (1 - level) / 2
    return {"ratio": point, "lo": _pct(boots, alpha), "hi": _pct(boots, 1 - alpha), "level": level, "paired": paired,
            "method": "bootstrap"}


def verdict(ci: dict[str, Any], min_effect: float = 0.01) -> str:
    """Direction assumes lower is better (time)."""
    r, lo, hi = ci["ratio"], ci["lo"], ci["hi"]
    if lo <= 1 <= hi:
        return "no-detectable-difference"
    if abs(r - 1) < min_effect:
        return "below-threshold"
    return "faster" if r < 1 else "slower"


def drift(xs: Sequence[float]) -> float | None:
    """Relative change in median between the first and second half of a series."""
    if len(xs) < 8:
        return None
    mid = len(xs) // 2
    return st.median(xs[mid:]) / st.median(xs[:mid]) - 1


def bimodal_split(xs: Sequence[float], min_share: float = 0.2, min_gap: float = 0.02) -> float | None:
    """Relative gap between two clear clusters of positive values, or None if there aren't two.

    Conservative on purpose: the largest gap in the sorted log values must leave at least `min_share` of the
    points on each side, be at least `min_gap` (relative), and be at least twice the spread of either cluster.
    """
    if len(xs) < 10 or min(xs) <= 0:
        return None
    logs = sorted(math.log(x) for x in xs)
    k = min(range(1, len(logs)), key=lambda i: -(logs[i] - logs[i - 1]))
    gap = logs[k] - logs[k - 1]
    lo, hi = logs[:k], logs[k:]
    if min(len(lo), len(hi)) < min_share * len(logs) or gap < math.log1p(min_gap):
        return None
    if gap < 2 * max(lo[-1] - lo[0], hi[-1] - hi[0]):
        return None
    return math.exp(gap) - 1


def wilson(successes: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion. Returns (lo, hi); (0, 1) when n is 0."""
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)
