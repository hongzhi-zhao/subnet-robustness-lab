"""Core simulation model: miners, validators, and Yuma-style consensus.

The model is a deliberate simplification of Bittensor's Yuma Consensus:

- Miners have latent quality q_i. Validators observe noisy scores and turn
  them into weight vectors.
- Consensus incentive for a miner is the stake-weighted average of validator
  weights, optionally clipped at a stake-weighted median (the Yuma clipping
  idea: no miner's incentive can exceed kappa x the stake-weighted median
  of the weights it received).
- Validator dividends reward agreement with consensus (a bond-style proxy):
  dividend_j proportional to stake_j * <w_j, I>.

This is not a replica of the chain; it is a mechanism-design sandbox whose
parameters can be calibrated from a metagraph snapshot (see calibration.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class SubnetParams:
    n_miners: int = 64
    n_validators: int = 24
    quality_alpha: float = 2.0      # Beta(alpha, beta) for miner quality
    quality_beta: float = 5.0
    stake_sigma: float = 1.1        # lognormal sigma for validator stake
    obs_noise: float = 0.35         # lognormal observation noise on scores
    clip_kappa: float = 1.0         # Yuma-style clip multiplier (inf = naive model)
    emission: float = 1.0           # normalized emission pool per round


@dataclass
class Subnet:
    quality: np.ndarray             # (n_miners,) latent quality in (0, 1]
    stake: np.ndarray               # (n_validators,) validator stake
    miner_group: np.ndarray         # (n_miners,) group id: 0 = honest pool
    params: SubnetParams = field(default_factory=SubnetParams)

    @property
    def n_miners(self) -> int:
        return len(self.quality)

    @property
    def n_validators(self) -> int:
        return len(self.stake)

    @property
    def stake_share(self) -> np.ndarray:
        return self.stake / self.stake.sum()


def make_subnet(rng: np.random.Generator, params: SubnetParams) -> Subnet:
    quality = rng.beta(params.quality_alpha, params.quality_beta, params.n_miners)
    quality = np.clip(quality, 0.01, 1.0)
    stake = rng.lognormal(mean=0.0, sigma=params.stake_sigma, size=params.n_validators)
    return Subnet(
        quality=quality,
        stake=stake,
        miner_group=np.zeros(params.n_miners, dtype=int),
        params=params,
    )


def honest_weights(subnet: Subnet, rng: np.random.Generator,
                   score_bias: np.ndarray | None = None) -> np.ndarray:
    """Each validator scores miners by noisy observed quality.

    score_bias (n_miners,) multiplicatively inflates/deflates observed
    scores for everyone (e.g. spam miners gaming superficial signals).
    Returns W (n_validators, n_miners), rows normalized to sum 1.
    """
    p = subnet.params
    base = subnet.quality.copy()
    if score_bias is not None:
        base = base * score_bias
    noise = rng.lognormal(mean=0.0, sigma=p.obs_noise,
                          size=(subnet.n_validators, subnet.n_miners))
    scores = base[None, :] * noise
    return scores / scores.sum(axis=1, keepdims=True)


def _stake_weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    order = np.argsort(values)
    v = values[order]
    w = weights[order]
    cw = np.cumsum(w)
    return float(v[np.searchsorted(cw, 0.5 * cw[-1])])


def _stake_weighted_medians(W: np.ndarray, share: np.ndarray) -> np.ndarray:
    """Column-wise stake-weighted medians of W (validators x miners).

    Vectorized form of _stake_weighted_median per column: sort each
    column, walk the cumulative stake share (which sums to 1), and
    take the first value whose cumulative share reaches 0.5.
    """
    order = np.argsort(W, axis=0)
    sorted_w = np.take_along_axis(W, order, axis=0)
    cw = np.cumsum(share[order], axis=0)
    idx = np.minimum((cw < 0.5).sum(axis=0), W.shape[0] - 1)
    return sorted_w[idx, np.arange(W.shape[1])]


def consensus_incentive(subnet: Subnet, W: np.ndarray,
                        clip_kappa: float | None = None) -> np.ndarray:
    """Stake-weighted consensus incentive, with optional Yuma-style clipping.

    incentive_i = min(stake-weighted mean of W[:, i],
                      clip_kappa * stake-weighted median of W[:, i])
    then renormalized so the pool sums to params.emission.
    clip_kappa = inf gives the naive (unclipped) model.
    """
    kappa = subnet.params.clip_kappa if clip_kappa is None else clip_kappa
    share = subnet.stake_share
    mean_w = share @ W
    if np.isinf(kappa):
        inc = mean_w
    else:
        med = _stake_weighted_medians(W, share)
        inc = np.minimum(mean_w, kappa * med)
    total = inc.sum()
    if total <= 0:
        return np.full(subnet.n_miners, subnet.params.emission / subnet.n_miners)
    return inc / total * subnet.params.emission


def validator_dividends(subnet: Subnet, W: np.ndarray,
                        incentive: np.ndarray) -> np.ndarray:
    """Bond-style dividend proxy: stake x agreement with consensus."""
    agree = W @ incentive
    div = subnet.stake * agree
    total = div.sum()
    if total <= 0:
        return np.full(subnet.n_validators, subnet.params.emission / subnet.n_validators)
    return div / total * subnet.params.emission
