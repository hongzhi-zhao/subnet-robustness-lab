"""Adversarial scenarios layered on top of honest validator behavior.

Each scenario returns (subnet, W, attacker_mask, meta):
- subnet: possibly modified Subnet (Sybil/spam add miners)
- W: validator weight matrix after the attack is applied
- attacker_mask: boolean (n_miners,) marking attacker-controlled miners
- meta: dict with attack cost parameters used by the cost model

Scenarios
---------
honest        : baseline, no attack.
weight_copy   : a fraction of validators copy the top-stake validator's
                weights instead of scoring independently (free-riding).
collusion     : a cartel of validators (by stake share) concentrates its
                weights on a set of low-quality cartel miners.
sybil         : one low-quality miner splits into k identities. Under
                per-miner consensus clipping the split identities each sit
                under the clip while the unsplit miner would be capped.
spam          : many low-quality miners flood the subnet and inflate their
                observed scores through superficial signals.
"""

from __future__ import annotations

import numpy as np

from .model import Subnet, SubnetParams, honest_weights, make_subnet

SCENARIOS = ("honest", "weight_copy", "collusion", "sybil", "spam")


def _fresh(rng: np.random.Generator, params: SubnetParams) -> Subnet:
    return make_subnet(rng, params)


def scenario_honest(rng, params):
    subnet = _fresh(rng, params)
    W = honest_weights(subnet, rng)
    mask = np.zeros(subnet.n_miners, dtype=bool)
    return subnet, W, mask, {"attack_cost_units": 0.0}


def scenario_weight_copy(rng, params, copy_frac: float = 0.4):
    subnet = _fresh(rng, params)
    W = honest_weights(subnet, rng)
    leader = int(np.argmax(subnet.stake))
    n_copy = int(round(copy_frac * subnet.n_validators))
    others = [j for j in range(subnet.n_validators) if j != leader]
    copiers = rng.choice(others, size=min(n_copy, len(others)), replace=False)
    for j in copiers:
        W[j] = W[leader]
    # The "attackers" are the miners the leader over-rewards relative to
    # quality: top-quartile weight-to-quality ratio under the leader.
    ratio = W[leader] / subnet.quality
    mask = ratio >= np.quantile(ratio, 0.75)
    meta = {"attack_cost_units": 0.0, "copiers": [int(j) for j in copiers],
            "leader": leader}
    return subnet, W, mask, meta


def scenario_collusion(rng, params, cartel_stake_share: float = 0.30,
                       cartel_miners: int = 6, boost: float = 12.0):
    subnet = _fresh(rng, params)
    W = honest_weights(subnet, rng)
    # Cartel validators: take validators by descending stake until the
    # target stake share is reached.
    order = np.argsort(-subnet.stake)
    share = subnet.stake_share
    cartel_vals, acc = [], 0.0
    for j in order:
        if acc >= cartel_stake_share:
            break
        cartel_vals.append(int(j))
        acc += share[j]
    # Cartel miners: the lowest-quality miners (the ones who gain most).
    cartel_min = np.argsort(subnet.quality)[:cartel_miners]
    for j in cartel_vals:
        w = W[j].copy()
        w[cartel_min] *= boost
        W[j] = w / w.sum()
    mask = np.zeros(subnet.n_miners, dtype=bool)
    mask[cartel_min] = True
    meta = {"attack_cost_units": float(acc),  # stake share locked by cartel
            "cartel_validators": cartel_vals,
            "cartel_stake_share": float(acc)}
    return subnet, W, mask, meta


def scenario_sybil(rng, params, k: int = 8, presented_quality: float = 0.85):
    subnet = _fresh(rng, params)
    # The attacker games one scoring dimension, presenting high quality
    # (presented_quality) while true quality is low. As a single identity
    # its consensus incentive is capped by median clipping; splitting into
    # k identities lets each copy sit under the clip while the total grows.
    quality = np.concatenate([subnet.quality, np.full(k, presented_quality)])
    groups = np.concatenate([subnet.miner_group, np.ones(k, dtype=int)])
    subnet = Subnet(quality=quality, stake=subnet.stake,
                    miner_group=groups, params=params)
    W = honest_weights(subnet, rng)
    # Validators who notice duplicated work partially discount the copies:
    # half of them score the k identities as one miner split k ways.
    dup_discount = 0.5
    for j in range(subnet.n_validators):
        if rng.random() < 0.5:
            total = W[j, -k:].sum()
            W[j, -k:] = total * dup_discount / k
            W[j] = W[j] / W[j].sum()
    mask = np.zeros(subnet.n_miners, dtype=bool)
    mask[-k:] = True
    # Counterfactual: the same attacker as ONE identity with the same
    # presented quality, on the same honest miner set.
    cf_quality = np.concatenate([subnet.quality[:-k], [presented_quality]])
    cf_groups = np.concatenate([subnet.miner_group[:-k], [1]])
    cf_subnet = Subnet(quality=cf_quality, stake=subnet.stake,
                       miner_group=cf_groups, params=params)
    cf_mask = np.zeros(cf_subnet.n_miners, dtype=bool)
    cf_mask[-1] = True
    meta = {"attack_cost_units": float(k), "identities": k,
            "counterfactual": (cf_subnet, cf_mask)}
    return subnet, W, mask, meta


def scenario_spam(rng, params, n_spam: int = 32, inflation: float = 3.0):
    subnet = _fresh(rng, params)
    spam_quality = rng.beta(1.2, 8.0, n_spam)  # low true quality
    quality = np.concatenate([subnet.quality, spam_quality])
    groups = np.concatenate([subnet.miner_group, np.ones(n_spam, dtype=int)])
    subnet = Subnet(quality=quality, stake=subnet.stake,
                    miner_group=groups, params=params)
    bias = np.ones(subnet.n_miners)
    bias[-n_spam:] = inflation  # superficial signals fool honest scoring
    W = honest_weights(subnet, rng, score_bias=bias)
    mask = np.zeros(subnet.n_miners, dtype=bool)
    mask[-n_spam:] = True
    meta = {"attack_cost_units": float(n_spam), "n_spam": n_spam}
    return subnet, W, mask, meta


_BUILDERS = {
    "honest": scenario_honest,
    "weight_copy": scenario_weight_copy,
    "collusion": scenario_collusion,
    "sybil": scenario_sybil,
    "spam": scenario_spam,
}


def build_scenario(name: str, rng: np.random.Generator, params: SubnetParams,
                   **kwargs):
    if name not in _BUILDERS:
        raise ValueError(f"unknown scenario {name!r}; choose from {SCENARIOS}")
    return _BUILDERS[name](rng, params, **kwargs)
