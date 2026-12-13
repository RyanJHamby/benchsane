# SPDX-License-Identifier: Apache-2.0
"""The held-out scorer's Clopper-Pearson intervals match the exact beta-quantile values (computed with scipy)."""
import importlib.util
import pathlib

import pytest

_spec = importlib.util.spec_from_file_location(
    "blind_score", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "blind_score.py")
blind_score = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(blind_score)


@pytest.mark.parametrize("k,n,lo,hi", [
    (0, 10, 0.0, 0.30849710),
    (5, 10, 0.18708603, 0.81291397),
    (10, 10, 0.69150290, 1.0),
    (24, 1000, 0.01543638, 0.03550064),
    (15, 1000, 0.00841905, 0.02461970),
    (378, 1000, 0.34784377, 0.40887684),
])
def test_clopper_pearson_is_exact(k, n, lo, hi):
    got_lo, got_hi = blind_score.clopper_pearson(k, n)
    assert got_lo == pytest.approx(lo, abs=1e-7)
    assert got_hi == pytest.approx(hi, abs=1e-7)
