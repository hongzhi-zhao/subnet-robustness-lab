"""Run scenarios across seeds and aggregate robustness metrics."""

from __future__ import annotations

import numpy as np

from . import metrics
from .model import SubnetParams, consensus_incentive, honest_weights, make_subnet
from .scenarios import build_scenario


def _baseline_shares(subnet, rng, meta=None):
    """Honest-baseline reward shares for this subnet's miner set.

    Uses the same miner quality/stake but honest weights with no attack,
    under both the clipped and naive consensus. When a scenario supplies a
    counterfactual subnet (Sybil: the attacker as one identity), baseline
    attacker/honest shares come from that subnet instead.
    Returns (clipped_shares, naive_shares, attacker_baseline_clipped,
    attacker_baseline_naive, honest_baseline_clipped) where the share
    vectors are on the attack subnet when no counterfactual is given.
    """
    if meta and "counterfactual" in meta:
        cf_subnet, cf_mask = meta["counterfactual"]
        W = honest_weights(cf_subnet, rng)
        clipped = metrics.reward_shares(consensus_incentive(cf_subnet, W))
        naive = metrics.reward_shares(
            consensus_incentive(cf_subnet, W, clip_kappa=np.inf))
        return (clipped, naive,
                float(clipped[cf_mask].sum()), float(naive[cf_mask].sum()),
                float(clipped[~cf_mask].sum()))
    W = honest_weights(subnet, rng)
    clipped = metrics.reward_shares(consensus_incentive(subnet, W))
    naive = metrics.reward_shares(
        consensus_incentive(subnet, W, clip_kappa=np.inf))
    return clipped, naive, None, None, None


def run_scenario(name: str, params: SubnetParams, seeds=range(40),
                 **scenario_kwargs) -> dict:
    rows = []
    for seed in seeds:
        rng = np.random.default_rng(10_000 + seed)
        subnet, W, mask, meta = build_scenario(name, rng, params,
                                               **scenario_kwargs)
        base_clipped, base_naive, cf_atk_c, cf_atk_n, cf_hon_c = \
            _baseline_shares(subnet, rng, meta)
        inc = consensus_incentive(subnet, W)
        shares = metrics.reward_shares(inc)

        attacker_share = float(shares[mask].sum()) if mask.any() else 0.0
        if cf_atk_c is not None:
            baseline_attacker = cf_atk_c
            honest_base = cf_hon_c
            # For split-half/reversal helpers that index by mask on the
            # attack subnet, synthesize baseline vectors carrying the
            # counterfactual totals.
            base_vec_c = np.zeros(subnet.n_miners)
            base_vec_c[mask] = cf_atk_c / max(mask.sum(), 1)
            base_vec_c[~mask] = cf_hon_c / max((~mask).sum(), 1)
            base_vec_n = np.zeros(subnet.n_miners)
            base_vec_n[mask] = cf_atk_n / max(mask.sum(), 1)
            base_clipped, base_naive = base_vec_c, base_vec_n
        else:
            baseline_attacker = float(base_clipped[mask].sum()) if mask.any() else 0.0
            honest_base = float(base_clipped[~mask].sum())
        leakage = attacker_share - baseline_attacker
        honest_now = float(shares[~mask].sum())
        retention = honest_now / honest_base if honest_base > 0 else 1.0

        stability = metrics.split_half_stability(subnet, W, rng)
        if mask.any():
            g1, g2 = metrics.split_half_gain(subnet, W, mask, base_clipped, rng)
            shrunk = metrics.shrinkage_estimate(leakage, g1, g2)
            rev = metrics.reversal_check(subnet, W, mask, base_naive, base_clipped)
        else:
            g1 = g2 = shrunk = 0.0
            rev = {"gain_naive": 0.0, "gain_clipped": 0.0, "sign_flip": False}

        rows.append({
            "seed": seed,
            "attacker_share": attacker_share,
            "baseline_attacker_share": baseline_attacker,
            "leakage": leakage,
            "honest_retention": retention,
            "split_half_stability": stability,
            "gain_half1": g1,
            "gain_half2": g2,
            "leakage_shrunk": shrunk,
            "gain_naive": rev["gain_naive"],
            "gain_clipped": rev["gain_clipped"],
            "sign_flip": rev["sign_flip"],
            "cost_units": meta.get("attack_cost_units", 0.0),
        })

    def agg(key):
        vals = np.array([r[key] for r in rows], dtype=float)
        return {"mean": float(vals.mean()), "std": float(vals.std()),
                "min": float(vals.min()), "max": float(vals.max())}

    cost_units = float(np.mean([r["cost_units"] for r in rows]))
    summary = {
        "scenario": name,
        "n_seeds": len(rows),
        "attacker_share": agg("attacker_share"),
        "baseline_attacker_share": agg("baseline_attacker_share"),
        "leakage": agg("leakage"),
        "leakage_shrunk": agg("leakage_shrunk"),
        "honest_retention": agg("honest_retention"),
        "split_half_stability": agg("split_half_stability"),
        "gain_naive": agg("gain_naive"),
        "gain_clipped": agg("gain_clipped"),
        "sign_flip_rate": float(np.mean([r["sign_flip"] for r in rows])),
        "cost": metrics.cost_sensitivity(agg("leakage")["mean"], cost_units),
        "cost_units": cost_units,
    }
    return {"summary": summary, "rows": rows}


def sweep_collusion(params: SubnetParams, shares=(0.0, 0.1, 0.2, 0.3, 0.4, 0.5),
                    seeds=range(24)) -> list[dict]:
    out = []
    for s in shares:
        if s == 0.0:
            res = run_scenario("honest", params, seeds=seeds)
        else:
            res = run_scenario("collusion", params, seeds=seeds,
                               cartel_stake_share=s)
        out.append({"cartel_stake_share": s,
                    "leakage_mean": res["summary"]["leakage"]["mean"],
                    "leakage_std": res["summary"]["leakage"]["std"],
                    "retention_mean": res["summary"]["honest_retention"]["mean"]})
    return out
