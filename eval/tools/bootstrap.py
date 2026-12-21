"""Percentile bootstrap confidence intervals (plan 10.6), frozen with the test set.

10,000 resamples of items with replacement, numpy `PCG64` seeded 20261221, 95% percentile interval (numpy's
default linear interpolation). Every call starts a fresh generator from the seed, so the same input always gives
the same interval (needed for byte-identical rescoring, plan 10.8 level 1). Paired bootstrap for comparisons:
both runs are resampled with the same item indices.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

N_RESAMPLES = 10_000
SEED = 20261221
ALPHA = 0.05


def _rng() -> np.random.Generator:
    return np.random.Generator(np.random.PCG64(SEED))


def _indices(n: int, n_resamples: int) -> np.ndarray:
    return _rng().integers(0, n, size=(n_resamples, n))


def _interval(stats: np.ndarray) -> tuple[float, float]:
    lo, hi = np.percentile(stats, [100 * ALPHA / 2, 100 * (1 - ALPHA / 2)])
    return round(float(lo), 6), round(float(hi), 6)


def mean_ci(values: Sequence[float], n_resamples: int = N_RESAMPLES) -> dict[str, float | int | None]:
    """Point estimate (mean), 95% CI and n for per-item values (0/1 flags or scores)."""
    v = np.asarray(values, dtype=float)
    n = int(v.size)
    if n == 0:
        return {"value": None, "lo": None, "hi": None, "n": 0}
    stats = v[_indices(n, n_resamples)].mean(axis=1)
    lo, hi = _interval(stats)
    return {"value": round(float(v.mean()), 6), "lo": lo, "hi": hi, "n": n}


def ratio_ci(
    num: Sequence[float], den: Sequence[float], n_resamples: int = N_RESAMPLES
) -> dict[str, float | int | None]:
    """Ratio of sums (e.g. failed citations / all citations), items resampled; resamples with sum(den) 0 dropped."""
    a = np.asarray(num, dtype=float)
    b = np.asarray(den, dtype=float)
    n = int(a.size)
    if n == 0 or b.sum() == 0:
        return {"value": None, "lo": None, "hi": None, "n": n}
    idx = _indices(n, n_resamples)
    sa, sb = a[idx].sum(axis=1), b[idx].sum(axis=1)
    keep = sb > 0
    lo, hi = _interval(sa[keep] / sb[keep])
    return {"value": round(float(a.sum() / b.sum()), 6), "lo": lo, "hi": hi, "n": n}


def paired_ci(
    a: Sequence[float], b: Sequence[float], n_resamples: int = N_RESAMPLES
) -> dict[str, float | int | bool]:
    """Mean difference b - a over the same items, its 95% CI, and whether the CI excludes 0 (plan 10.4 rule 4)."""
    x = np.asarray(a, dtype=float)
    y = np.asarray(b, dtype=float)
    if x.shape != y.shape or x.size == 0:
        raise ValueError("paired bootstrap needs two equal-length, non-empty arrays")
    d = y - x
    stats = d[_indices(int(d.size), n_resamples)].mean(axis=1)
    lo, hi = _interval(stats)
    return {
        "delta": round(float(d.mean()), 6),
        "lo": lo,
        "hi": hi,
        "n": int(d.size),
        "excludes_zero": bool(lo > 0 or hi < 0),
    }
