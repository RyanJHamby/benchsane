"""Independent cross-check of the verdict statistics against reference implementations.

benchsane computes its statistics with the standard library only. These tests compare them with SciPy
(exact binomial test, binomial quantiles), with Holm's sequential rejection procedure as written in
Holm (1979), and with a brute-force coverage simulation, on fixed and random inputs, so a reader doesn't
have to trust our arithmetic. They are skipped if SciPy isn't installed (it's in the `dev` extra).
"""

import math
import random

import pytest

from benchsane.bench import holm, min_blocks, sign_p
from benchsane.stats import sign_ci

scipy_stats = pytest.importorskip("scipy.stats")

RNG = random.Random(20261212)


def _random_logs(n: int) -> list[float]:
    shift = RNG.choice([0.0, 0.02, -0.05, 0.3])
    return [RNG.gauss(shift, 0.05) for _ in range(n)]


@pytest.mark.parametrize("n", [1, 2, 5, 6, 7, 10, 11, 14, 20, 30, 50, 100, 1023, 1100, 3000])
def test_sign_p_matches_scipy_binomtest(n: int) -> None:
    for _ in range(40):
        logs = _random_logs(n)
        pos = sum(x > 0 for x in logs)
        neg = sum(x < 0 for x in logs)
        ref = scipy_stats.binomtest(pos, pos + neg, 0.5, alternative="two-sided").pvalue
        assert sign_p(logs) == pytest.approx(ref, rel=1e-12, abs=1e-15)


def test_sign_p_drops_zero_differences_like_the_conventional_test() -> None:
    logs = [0.0, 0.0, 0.1, 0.2, 0.3, -0.1]
    assert sign_p(logs) == pytest.approx(scipy_stats.binomtest(3, 4, 0.5).pvalue, rel=1e-12)


def _holm_1979_rejections(p: list[float], alpha: float) -> set[int]:
    """Holm's procedure as published: sort ascending, reject H_(j) while p_(j) <= alpha / (m - j + 1), stop at the first failure."""
    order = sorted(range(len(p)), key=lambda i: p[i])
    rejected: set[int] = set()
    for j, i in enumerate(order):
        if p[i] > alpha / (len(p) - j):
            break
        rejected.add(i)
    return rejected


@pytest.mark.parametrize("m", [1, 2, 3, 5, 10, 40, 300])
def test_holm_adjusted_p_gives_the_same_decisions_as_the_sequential_procedure(m: int) -> None:
    for _ in range(40):
        p = [RNG.random() ** RNG.choice([1, 3, 8]) for _ in range(m)]
        adj = holm(p)
        for alpha in (0.001, 0.01, 0.05, 0.1, 0.2):
            assert {i for i, a in enumerate(adj) if a <= alpha} == _holm_1979_rejections(p, alpha)


@pytest.mark.parametrize("level", [0.90, 0.95, 0.99])
@pytest.mark.parametrize("n", [6, 7, 8, 10, 15, 20, 31, 60, 200])
def test_sign_ci_order_statistics_match_binomial_quantiles(n: int, level: float) -> None:
    """The interval is [x_(k), x_(n-k+1)] with k the largest index such that P(Bin(n, 1/2) < k) <= (1-level)/2."""
    xs = list(range(1, n + 1))  # values equal their rank, so the bounds reveal k
    lo, hi, achieved = sign_ci([float(x) for x in xs], level)
    alpha = (1 - level) / 2
    if lo == -math.inf:  # n too small: even the min-max range covers less than `level`
        assert scipy_stats.binom.cdf(0, n, 0.5) > alpha
        return
    k = int(lo)
    assert scipy_stats.binom.cdf(k - 1, n, 0.5) <= alpha + 1e-12
    assert scipy_stats.binom.cdf(k, n, 0.5) > alpha
    assert hi == n - k + 1
    assert achieved == pytest.approx(1 - 2 * scipy_stats.binom.cdf(k - 1, n, 0.5), rel=1e-12)
    assert achieved >= level


def test_sign_ci_coverage_is_exact_by_simulation() -> None:
    """Coverage of the true median, by brute force on a skewed distribution, against the stated level."""
    n, level, trials, hits = 10, 0.95, 20000, 0
    true_median = math.log(2)  # median of Exp(1)
    rng = random.Random(7)
    for _ in range(trials):
        lo, hi, achieved = sign_ci([rng.expovariate(1.0) for _ in range(n)], level)
        hits += lo <= true_median <= hi
    se = math.sqrt(achieved * (1 - achieved) / trials)
    assert abs(hits / trials - achieved) < 4 * se


@pytest.mark.parametrize("m", [1, 2, 40, 300])
def test_min_blocks_is_the_smallest_n_holm_can_flag(m: int) -> None:
    n = min_blocks(m)
    best = scipy_stats.binomtest(n, n, 0.5).pvalue  # every block agrees
    worse = scipy_stats.binomtest(n - 1, n - 1, 0.5).pvalue
    assert best * m < 0.05
    assert worse * m >= 0.05 or n - 1 < 2
