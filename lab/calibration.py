"""Calibrate simulation parameters from a metagraph snapshot.

The lab runs fully offline. To ground parameters in a real subnet, export
a metagraph snapshot as JSON (per-neuron stake and incentive from any
Subtensor RPC / explorer export) and load it here; the loader derives the
stake concentration (lognormal sigma) and miner count used by the model.

A synthetic snapshot generator is included so the pipeline can be tested
without chain access. Synthetic snapshots are labeled as such and must
not be presented as real subnet data.
"""

from __future__ import annotations

import json

import numpy as np

from .model import SubnetParams


def load_snapshot(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        snap = json.load(f)
    for key in ("netuid", "neurons"):
        if key not in snap:
            raise ValueError(f"snapshot missing {key!r}")
    return snap


def _validator_stakes(neurons: list) -> np.ndarray:
    """Stakes that carry consensus weight.

    Live metagraph snapshots carry ``validator_permit``: only permit
    holders set weights, so their stake distribution is the one the
    model's ``stake_sigma`` must match. Snapshots without permit data
    (e.g. the synthetic generator) fall back to all staked neurons.
    """
    if any("validator_permit" in n for n in neurons):
        stakes = np.array([float(n.get("stake", 0.0)) for n in neurons
                           if n.get("validator_permit")])
    else:
        stakes = np.array([float(n.get("stake", 0.0)) for n in neurons])
    return stakes[stakes > 0]


def params_from_snapshot(snap: dict, base: SubnetParams | None = None) -> SubnetParams:
    base = base or SubnetParams()
    neurons = snap["neurons"]
    val_stakes = _validator_stakes(neurons)
    if len(val_stakes) < 4:
        raise ValueError("snapshot has too few staked neurons to calibrate")
    if any("validator_permit" in n for n in neurons):
        n_validators = int(sum(1 for n in neurons if n.get("validator_permit")))
        n_miners = len(neurons) - n_validators
    else:
        n_validators = len(val_stakes)
        n_miners = len(neurons)
    log_stake = np.log(val_stakes)
    return SubnetParams(
        n_miners=n_miners,
        n_validators=n_validators,
        quality_alpha=base.quality_alpha,
        quality_beta=base.quality_beta,
        stake_sigma=float(log_stake.std()),
        obs_noise=base.obs_noise,
        clip_kappa=base.clip_kappa,
        emission=base.emission,
    )


def snapshot_stats(snap: dict) -> dict:
    """Descriptive concentration stats for a snapshot (report/comparison use)."""
    neurons = snap["neurons"]
    stakes = np.array([float(n.get("stake", 0.0)) for n in neurons])
    incentives = np.array([float(n.get("incentive", 0.0)) for n in neurons])
    val_stakes = _validator_stakes(neurons)

    def top_share(values: np.ndarray, k: int = 10) -> float:
        total = values.sum()
        if total <= 0 or len(values) == 0:
            return 0.0
        return float(np.sort(values)[::-1][:k].sum() / total)

    def sigma(values: np.ndarray) -> float:
        v = values[values > 0]
        return float(np.log(v).std()) if len(v) >= 2 else 0.0

    return {
        "netuid": snap.get("netuid"),
        "synthetic": bool(snap.get("synthetic", False)),
        "n_neurons": len(neurons),
        "n_validators": int(sum(1 for n in neurons if n.get("validator_permit")))
        if any("validator_permit" in n for n in neurons) else int((stakes > 0).sum()),
        "stake_sigma_validators": sigma(val_stakes),
        "stake_sigma_all_staked": sigma(stakes),
        "stake_top10_share": top_share(stakes),
        "validator_stake_top10_share": top_share(val_stakes),
        "incentive_top10_share": top_share(incentives),
        "incentive_zero_share": float((incentives <= 0).mean()) if len(incentives) else 0.0,
        "total_stake": float(stakes.sum()),
    }


def synthetic_snapshot(netuid: int = 0, n_neurons: int = 128,
                       seed: int = 7) -> dict:
    """Generate a labeled synthetic snapshot for pipeline testing only."""
    rng = np.random.default_rng(seed)
    stake = rng.lognormal(0.0, 1.2, n_neurons)
    incentive = rng.beta(2.0, 6.0, n_neurons)
    incentive = incentive / incentive.sum()
    return {
        "netuid": netuid,
        "synthetic": True,
        "note": "Synthetic snapshot for pipeline testing. Not real chain data.",
        "neurons": [
            {"uid": i, "stake": float(stake[i]),
             "incentive": float(incentive[i])}
            for i in range(n_neurons)
        ],
    }
