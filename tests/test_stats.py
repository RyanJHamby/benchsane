import random

import pytest

from benchsane.stats import drift, ratio_ci, summary, verdict


def noisy(center, n, seed, cv=0.01):
    r = random.Random(seed)
    return [r.gauss(center, center * cv) for _ in range(n)]


def test_detects_known_slowdown():
    a, b = noisy(1.0, 30, 1), noisy(1.10, 30, 2)
    ci = ratio_ci(a, b)
    assert ci["lo"] < 1.10 < ci["hi"]
    assert verdict(ci) == "slower"


def test_detects_known_speedup_paired():
    a = noisy(1.0, 30, 3)
    b = [x * 0.9 for x in a]
    ci = ratio_ci(a, b, paired=True)
    assert abs(ci["ratio"] - 0.9) < 1e-9
    assert verdict(ci) == "faster"


def test_paired_cancels_shared_drift():
    # Both arms share a large trend, which unpaired analysis can't separate.
    trend = [1 + i * 0.02 for i in range(30)]
    a = [t * x for t, x in zip(trend, noisy(1.0, 30, 4, 0.002))]
    b = [t * x for t, x in zip(trend, noisy(1.05, 30, 5, 0.002))]
    paired = ratio_ci(a, b, paired=True)
    unpaired = ratio_ci(a, b, paired=False)
    assert (paired["hi"] - paired["lo"]) < (unpaired["hi"] - unpaired["lo"]) / 3
    assert verdict(paired) == "slower"


def test_false_positive_rate_is_sane():
    hits = 0
    trials = 200
    for s in range(trials):
        a, b = noisy(1.0, 30, 1000 + s), noisy(1.0, 30, 5000 + s)
        ci = ratio_ci(a, b, resamples=400, seed=s)
        hits += not (ci["lo"] <= 1 <= ci["hi"])
    # Nominal 5%; percentile bootstraps of medians at n=30 can run a little off.
    assert hits / trials < 0.12


def test_below_threshold():
    assert verdict({"ratio": 1.005, "lo": 1.002, "hi": 1.008}, 0.01) == "below-threshold"


def test_no_difference():
    assert verdict({"ratio": 1.02, "lo": 0.99, "hi": 1.05}, 0.01) == "no-detectable-difference"


def test_reproducible_seed():
    a, b = noisy(1, 20, 6), noisy(1, 20, 7)
    assert ratio_ci(a, b) == ratio_ci(a, b)


def test_drift():
    assert drift(list(range(1, 3))) is None
    assert drift([1.0] * 10 + [1.1] * 10) > 0.09


def test_summary():
    assert summary([1, 2, 3])["median"] == 2


def test_sign_ci_matches_binomial_tables():
    from benchsane.stats import sign_ci
    xs = list(range(30))
    lo, hi, achieved = sign_ci(xs, 0.95)  # n=30: 10th and 21st order statistics, 95.7% coverage
    assert (lo, hi) == (9, 20) and achieved == pytest.approx(0.9572, abs=1e-4)
    lo, hi, achieved = sign_ci(xs, 0.99)  # n=30: 8th and 23rd, 99.48%
    assert (lo, hi) == (7, 22) and achieved == pytest.approx(0.9948, abs=1e-4)
    assert sign_ci([1, 2, 3, 4, 5], 0.95)[:2] == (float("-inf"), float("inf"))  # n=5 can't reach 95%


def test_sign_interval_is_never_narrower_than_its_level_on_aa_noise():
    import math
    hits = 0
    for s in range(400):
        a, b = noisy(1.0, 30, s), noisy(1.0, 30, 10_000 + s)
        ci = ratio_ci(a, b, paired=True, level=0.99, method="sign")
        hits += not (ci["lo"] <= 1 <= ci["hi"])
        assert ci["method"] == "sign" and ci["achieved_level"] >= 0.99
    assert hits <= 6  # expected about 0.5% of 400; 6 is well above that
    slow = ratio_ci(noisy(1.0, 30, 1), noisy(1.1, 30, 2), paired=True, method="sign")
    assert slow["lo"] > 1 and math.isclose(slow["ratio"], 1.1, rel_tol=0.02)


def test_sign_interval_rejects_unpaired_and_unknown_methods():
    with pytest.raises(ValueError):
        ratio_ci([1.0, 2.0], [1.0, 2.0], paired=False, method="sign")
    with pytest.raises(ValueError):
        ratio_ci([1.0, 2.0], [1.0, 2.0], paired=True, method="magic")


def test_sign_interval_with_too_few_pairs_reports_its_real_coverage():
    ci = ratio_ci([1.0] * 4, [1.1, 1.2, 1.05, 1.3], paired=True, level=0.95, method="sign")
    assert ci["lo"] == pytest.approx(1.05) and ci["hi"] == pytest.approx(1.3)
    assert ci["achieved_level"] == pytest.approx(0.875)  # 1 - 2/2**4
