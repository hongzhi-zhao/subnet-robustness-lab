"""Small deterministic interval helpers (numpy only).

Wilson score intervals for binomial proportions and percentile
bootstrap intervals with fixed RNG seeds, shared by the detection,
mechanism, and tempo evaluations so every reported rate carries an
uncertainty statement computed the same way.
"""

from __future__ import annotations

import math

import numpy as np

Z95 = 1.959963984540054


def wilson_ci(k: int, n: int, z: float = Z95) -> list[float]:
    """Wilson 95% interval for a binomial proportion k/n."""
    if n <= 0:
        return [0.0, 0.0]
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [float(max(0.0, center - half)), float(min(1.0, center + half))]


def rate_with_ci(k: int, n: int) -> dict:
    return {
        "rate": float(k / n) if n else 0.0,
        "ci95": wilson_ci(int(k), int(n)),
        "k": int(k),
        "n": int(n),
    }


def bootstrap_mean_ci(values, n_boot: int = 1000,
                      seed: int = 99_001) -> list[float]:
    """Percentile bootstrap 95% CI for the mean (seed-level resampling)."""
    v = np.asarray(values, dtype=float)
    if len(v) == 0:
        return [0.0, 0.0]
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(v), size=(n_boot, len(v)))
    means = v[idx].mean(axis=1)
    return [float(np.quantile(means, 0.025)),
            float(np.quantile(means, 0.975))]


def bootstrap_quantile_ci(per_seed_values: list, quantile: float = 0.99,
                          n_boot: int = 1000,
                          seed: int = 99_002) -> list[float]:
    """Cluster bootstrap CI for a pooled quantile.

    per_seed_values holds one array of scores per seed; resampling is
    by seed (cluster), so within-seed correlation between validators
    is preserved instead of pretending scores are independent.
    """
    groups = [np.asarray(g, dtype=float) for g in per_seed_values if len(g)]
    if not groups:
        return [0.0, 0.0]
    rng = np.random.default_rng(seed)
    stats = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(groups), size=len(groups))
        pooled = np.concatenate([groups[i] for i in pick])
        stats.append(float(np.quantile(pooled, quantile)))
    return [float(np.quantile(stats, 0.025)),
            float(np.quantile(stats, 0.975))]
