"""Property tests for the statistics that decide verdicts. Each property is something a reviewer would
expect to hold for every input, not just the examples in the unit tests."""
import math

import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import given, settings
from hypothesis import strategies as s

from benchsane import bench, check, stats

finite = s.floats(min_value=-5, max_value=5, allow_nan=False, allow_infinity=False)
positive = s.floats(min_value=1e-3, max_value=1e6, allow_nan=False, allow_infinity=False)
levels = s.sampled_from([0.8, 0.9, 0.95, 0.99])


def exact_coverage(n, k):
    """P(x_(k) <= median <= x_(n-k+1)) for n continuous iid draws: 1 - 2 * P(Bin(n, 1/2) < k)."""
    return 1 - 2 * sum(math.comb(n, j) for j in range(k)) / 2 ** n


@given(s.lists(finite, min_size=1, max_size=60), levels)
def test_sign_ci_brackets_the_median_and_meets_its_level(xs, level):
    lo, hi, achieved = stats.sign_ci(xs, level)
    if lo == -math.inf:
        assert hi == math.inf and achieved == 1.0
        # too few points: even the min..max range would fall short of the level
        assert exact_coverage(len(xs), 1) < level
        return
    xs_sorted = sorted(xs)
    med = xs_sorted[len(xs) // 2] if len(xs) % 2 else (xs_sorted[len(xs) // 2 - 1] + xs_sorted[len(xs) // 2]) / 2
    assert lo <= med <= hi
    assert achieved >= level - 1e-12  # never narrower than asked
    assert lo in xs and hi in xs


@given(s.integers(min_value=1, max_value=200), levels)
def test_sign_ci_achieved_level_is_the_exact_binomial_coverage(n, level):
    xs = list(range(n))  # distinct values, so the order statistic index can be read back
    lo, hi, achieved = stats.sign_ci(xs, level)
    if lo == -math.inf:
        return
    k = int(lo) + 1
    assert hi == n - k
    assert achieved == pytest.approx(exact_coverage(n, k), abs=1e-12)
    # and it is the tightest such interval: one step narrower would miss the level
    if k + 1 <= n - k:
        assert exact_coverage(n, k + 1) < level


@given(s.lists(finite, min_size=6, max_size=40), finite, s.floats(min_value=0.1, max_value=10))
def test_sign_ci_is_location_and_scale_equivariant(xs, shift, scale):
    lo, hi, _ = stats.sign_ci(xs, 0.95)
    lo2, hi2, _ = stats.sign_ci([x * scale + shift for x in xs], 0.95)
    assert lo2 == pytest.approx(lo * scale + shift, abs=1e-9)
    assert hi2 == pytest.approx(hi * scale + shift, abs=1e-9)


@given(s.lists(finite, min_size=8, max_size=40))
def test_sign_ci_widens_with_level(xs):
    lo90, hi90, _ = stats.sign_ci(xs, 0.90)
    lo99, hi99, _ = stats.sign_ci(xs, 0.99)
    assert lo99 <= lo90 and hi90 <= hi99


@given(s.lists(s.sampled_from([-1.0, 0.0, 1.0]), max_size=40))
def test_sign_p_is_a_probability_symmetric_in_direction(signs):
    p = bench.sign_p(signs)
    assert 0 < p <= 1
    assert p == bench.sign_p([-x for x in signs])


@given(s.lists(s.floats(min_value=0, max_value=1), max_size=30))
def test_holm_is_a_valid_monotone_adjustment(ps):
    adj = bench.holm(ps)
    assert len(adj) == len(ps)
    for p, a in zip(ps, adj):
        assert p <= a + 1e-15 and a <= 1
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    assert all(adj[order[i]] <= adj[order[i + 1]] + 1e-15 for i in range(len(order) - 1))
    # Holm is never more conservative than Bonferroni
    assert all(a <= min(1.0, p * len(ps)) + 1e-12 for p, a in zip(ps, adj))


@given(s.lists(s.floats(min_value=0, max_value=1), min_size=1, max_size=20), s.randoms())
def test_holm_does_not_depend_on_input_order(ps, rnd):
    idx = list(range(len(ps)))
    rnd.shuffle(idx)
    adj = bench.holm(ps)
    shuffled = bench.holm([ps[i] for i in idx])
    assert [shuffled[j] for j in range(len(idx))] == pytest.approx([adj[i] for i in idx])


pairs = s.integers(min_value=2, max_value=25).flatmap(
    lambda n: s.tuples(s.lists(positive, min_size=n, max_size=n), s.lists(positive, min_size=n, max_size=n)))


@settings(max_examples=150)
@given(pairs, s.booleans())
def test_swapping_base_and_head_mirrors_the_verdict(ab, bigger):
    a, b = ab
    fwd = bench.analyse({"x": {"unit": "u", "bigger_is_better": bigger, "base": a, "head": b}})[0]
    rev = bench.analyse({"x": {"unit": "u", "bigger_is_better": bigger, "base": b, "head": a}})[0]
    assert fwd["ratio"] * rev["ratio"] == pytest.approx(1, rel=1e-9)
    assert fwd["p"] == rev["p"]
    mirror = {"slower": "faster", "faster": "slower"}
    assert rev["verdict"] == mirror.get(fwd["verdict"], fwd["verdict"])
    lo, hi = fwd["ci"]
    assert lo <= fwd["ratio"] * (1 + 1e-12) and fwd["ratio"] <= hi * (1 + 1e-12)


@given(pairs, s.floats(min_value=0.01, max_value=100))
def test_verdicts_do_not_depend_on_units(ab, scale):
    a, b = ab
    one = bench.analyse({"x": {"unit": "ns", "bigger_is_better": False, "base": a, "head": b}})[0]
    two = bench.analyse({"x": {"unit": "us", "bigger_is_better": False, "base": [v * scale for v in a], "head": [v * scale for v in b]}})[0]
    assert one["verdict"] == two["verdict"] and one["p"] == two["p"]
    assert one["ratio"] == pytest.approx(two["ratio"], rel=1e-9)


@given(pairs)
def test_identical_arms_are_never_flagged(ab):
    a, _ = ab
    r = bench.analyse({"x": {"unit": "u", "bigger_is_better": False, "base": a, "head": list(a)}})[0]
    assert r["verdict"] == "no-detectable-difference" and r["ratio"] == 1


ci = s.tuples(positive, positive).map(lambda t: {"lo": min(t) / 1e3, "hi": max(t) / 1e3})


@given(s.sampled_from(["faster", "slower"]), s.one_of(s.none(), s.floats(min_value=0.05, max_value=20)), ci, ci)
def test_uncalibrated_hosts_never_accuse(direction, claimed, c95, c99):
    lo, hi = min(c95["lo"], c99["lo"]), max(c95["hi"], c99["hi"])
    c99 = {"lo": lo, "hi": hi}  # the 99% interval contains the 95% one
    v, _ = check.judge(direction, claimed, c95, c99, calibrated=False)
    assert v not in check.ACCUSING
    v_cal, _ = check.judge(direction, claimed, c95, c99, calibrated=True)
    assert v_cal in {"supported", "inconclusive", *check.ACCUSING}
    if v_cal not in check.ACCUSING:
        assert v == v_cal
