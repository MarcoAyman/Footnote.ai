"""Percentile bootstrap (eval/tools/bootstrap.py): seeded, deterministic, sane intervals."""

import pytest

from eval.tools import bootstrap as B


def test_mean_ci_deterministic_and_contains_mean():
    vals = [1, 0, 1, 1, 0, 1, 1, 1, 0, 1] * 4
    a, b = B.mean_ci(vals), B.mean_ci(vals)
    assert a == b
    assert a["n"] == 40 and a["value"] == 0.7
    assert a["lo"] <= a["value"] <= a["hi"]
    assert 0 <= a["lo"] < a["hi"] <= 1


def test_constant_values_have_zero_width():
    r = B.mean_ci([1.0] * 12)
    assert r["value"] == r["lo"] == r["hi"] == 1.0


def test_empty_input():
    assert B.mean_ci([]) == {"value": None, "lo": None, "hi": None, "n": 0}
    assert B.ratio_ci([0, 0], [0, 0])["value"] is None


def test_ratio_of_sums():
    r = B.ratio_ci([1, 0, 2], [2, 3, 5])
    assert r["value"] == 0.3
    assert r["lo"] <= 0.3 <= r["hi"]


def test_paired_ci_detects_consistent_gain():
    a = [0.0, 0.5, 0.2, 0.1, 0.4] * 10
    b = [x + 0.1 for x in a]
    r = B.paired_ci(a, b)
    assert r["delta"] == pytest.approx(0.1)
    assert r["excludes_zero"]
    r0 = B.paired_ci(a, a)
    assert r0["delta"] == 0 and not r0["excludes_zero"]
    with pytest.raises(ValueError):
        B.paired_ci([1], [1, 2])
