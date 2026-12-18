"""Robustness metrics transferred from quantitative strategy validation.

The metrics mirror a validation discipline used for trading strategies:
never trust a single full-sample number — check split-half consistency,
shrink the estimate by its disagreement, stress the cost side, and watch
for mechanism reversals between a naive model and the full model.

- reward_leakage        : attacker share gain vs the honest baseline.
- honest_retention      : honest miners' share relative to baseline.
- split_half_stability  : Spearman correlation of miner rankings computed
                          from two disjoint validator halves.
- shrinkage             : empirical shrinkage of the leakage estimate by
                          split-half disagreement.
- cost_sensitivity      : attacker benefit/cost across cost multipliers,
                          with the breakeven multiplier.
- reversal              : sign flip of attack gain between the naive
                          (unclipped) model and the clipped consensus.
"""

from __future__ import annotations

import numpy as np

from .model import Subnet, consensus_incentive


def _rankdata(a: np.ndarray) -> np.ndarray:
    order = np.argsort(a)
    ranks = np.empty(len(a), dtype=float)
    ranks[order] = np.arange(len(a))
    # average ties
    sa = a[order]
    i = 0
    while i < len(sa):
        j = i
        while j + 1 < len(sa) and sa[j + 1] == sa[i]:
            j += 1
        if j > i:
            ranks[order[i:j + 1]] = ranks[order[i:j + 1]].mean()
        i = j + 1
    return ranks


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    rx, ry = _rankdata(np.asarray(x, float)), _rankdata(np.asarray(y, float))
    if rx.std() == 0 or ry.std() == 0:
        return 0.0
    return float(np.corrcoef(rx, ry)[0, 1])


def reward_shares(incentive: np.ndarray) -> np.ndarray:
    total = incentive.sum()
    return incentive / total if total > 0 else incentive


def split_half_stability(subnet: Subnet, W: np.ndarray,
                         rng: np.random.Generator, n_splits: int = 12) -> float:
    """Mean Spearman correlation between incentive rankings from two
    disjoint validator halves (stake renormalized within each half)."""
    idx = np.arange(subnet.n_validators)
    rhos = []
    for _ in range(n_splits):
        rng.shuffle(idx)
        half = len(idx) // 2
        incs = []
        for part in (idx[:half], idx[half:]):
            sub = Subnet(quality=subnet.quality, stake=subnet.stake[part],
                         miner_group=subnet.miner_group, params=subnet.params)
            incs.append(consensus_incentive(sub, W[part]))
        rhos.append(spearman(incs[0], incs[1]))
    return float(np.mean(rhos))


def split_half_gain(subnet: Subnet, W: np.ndarray, attacker_mask: np.ndarray,
                    baseline_share: np.ndarray,
                    rng: np.random.Generator) -> tuple[float, float]:
    """Attacker share gain computed on each validator half separately."""
    idx = np.arange(subnet.n_validators)
    rng.shuffle(idx)
    half = len(idx) // 2
    gains = []
    for part in (idx[:half], idx[half:]):
        sub = Subnet(quality=subnet.quality, stake=subnet.stake[part],
                     miner_group=subnet.miner_group, params=subnet.params)
        inc = consensus_incentive(sub, W[part])
        gains.append(float(reward_shares(inc)[attacker_mask].sum()
                           - baseline_share[attacker_mask].sum()))
    return gains[0], gains[1]


def shrinkage_estimate(gain: float, g1: float, g2: float) -> float:
    """Shrink the full-sample gain by split-half disagreement.

    var_half = ((g1 - g2) / 2)^2 acts as the disagreement variance;
    shrunk = gain * gain^2 / (gain^2 + var_half). When the halves agree,
    the estimate barely moves; when they disagree, it collapses toward 0.
    """
    var_half = ((g1 - g2) / 2.0) ** 2
    if gain == 0:
        return 0.0
    return float(gain * gain * gain / (gain * gain + var_half))


def cost_sensitivity(leakage: float, cost_units: float,
                     unit_cost: float = 0.02,
                     multipliers=(0.5, 1.0, 2.0, 4.0)) -> dict:
    """Benefit/cost of the attack as its unit cost scales.

    benefit = leakage (share of one emission pool, normalized to 1)
    cost    = cost_units * unit_cost * multiplier
    Breakeven multiplier: where benefit == cost.
    """
    rows = []
    for m in multipliers:
        cost = cost_units * unit_cost * m
        ratio = leakage / cost if cost > 0 else float("inf")
        rows.append({"multiplier": m, "cost": cost, "benefit_cost": ratio})
    breakeven = (leakage / (cost_units * unit_cost)
                 if cost_units > 0 and unit_cost > 0 else float("inf"))
    return {"rows": rows, "breakeven_multiplier": float(breakeven)}


def reversal_check(subnet: Subnet, W: np.ndarray, attacker_mask: np.ndarray,
                   baseline_naive: np.ndarray,
                   baseline_clipped: np.ndarray) -> dict:
    """Compare attack gain under the naive model vs clipped consensus.

    A sign flip means a mechanism that looks exploitable in the naive model
    is actually defended by clipping (or vice versa) — the kind of
    mechanism reversal that invalidates conclusions drawn from the wrong
    model.
    """
    inc_naive = consensus_incentive(subnet, W, clip_kappa=np.inf)
    inc_clip = consensus_incentive(subnet, W)  # params.clip_kappa
    gain_naive = float(reward_shares(inc_naive)[attacker_mask].sum()
                       - baseline_naive[attacker_mask].sum())
    gain_clip = float(reward_shares(inc_clip)[attacker_mask].sum()
                      - baseline_clipped[attacker_mask].sum())
    flip = (gain_naive > 0) != (gain_clip > 0)
    return {"gain_naive": gain_naive, "gain_clipped": gain_clip,
            "sign_flip": bool(flip)}
