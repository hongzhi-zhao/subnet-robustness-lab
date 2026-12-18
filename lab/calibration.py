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


def params_from_snapshot(snap: dict, base: SubnetParams | None = None) -> SubnetParams:
    base = base or SubnetParams()
    neurons = snap["neurons"]
    stakes = np.array([float(n.get("stake", 0.0)) for n in neurons])
    stakes = stakes[stakes > 0]
    if len(stakes) < 4:
        raise ValueError("snapshot has too few staked neurons to calibrate")
    log_stake = np.log(stakes)
    return SubnetParams(
        n_miners=len(neurons),
        n_validators=len(stakes),
        quality_alpha=base.quality_alpha,
        quality_beta=base.quality_beta,
        stake_sigma=float(log_stake.std()),
        obs_noise=base.obs_noise,
        clip_kappa=base.clip_kappa,
        emission=base.emission,
    )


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
