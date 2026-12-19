"""Mechanism search: joint sweep of clip kappa x registration burn.

Roadmap item 3. For each subnet parameterization (the synthetic default
and the real calibrated snapshots for netuid 1/8/19) this module sweeps

- clip_kappa, the Yuma-style median-clip multiplier, and
- registration burn, expressed as a multiplier on the normalized unit
  registration cost used by metrics.cost_sensitivity (0.02 of one
  emission pool per identity),

and records, per grid point:

- honest-signal fidelity: Spearman correlation between consensus
  incentive and true miner quality under honest weights;
- Sybil leakage under an attacker best response: the attacker picks the
  identity count k maximizing net benefit (leakage minus k x unit cost
  x burn multiplier) and abstains when every k loses money;
- collusion leakage at 30% cartel stake (burn does not apply to a
  cartel, whose cost is locked stake; kappa is its lever);
- worst-case attacker leakage = max(Sybil effective leakage, collusion
  leakage).

The Pareto frontier trades fidelity (higher is better) against
worst-case leakage (lower is better). Costs use the repository's
normalized single-tempo accounting; a one-time registration burn
amortized over T tempos corresponds to dividing the burn multiplier by
T, so the report also gives tempos-to-recoup for the best-response
attack.

All randomness is seeded with common random numbers across kappa: per
seed the weight matrices are built once and every kappa is evaluated on
the same matrices, so kappa comparisons are paired, not confounded by
resampling.
"""

from __future__ import annotations

import json
import os

import numpy as np

from . import metrics, stats
from .model import SubnetParams, consensus_incentive, honest_weights
from .scenarios import build_scenario

KAPPAS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, float("inf"))
BURNS = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0)
SYBIL_KS = (2, 4, 8, 16, 32)
UNIT_COST = 0.02  # matches metrics.cost_sensitivity default

# Attack-cost accounting, stated once and used everywhere below.
# Leakage and costs are shares of one normalized emission pool
# (emission = 1 per tempo). A Sybil split into k identities pays the
# registration burn once:
#   cost(k, burn)      = k * UNIT_COST * burn
#   net_benefit(k)     = gross_leakage(k) - cost(k, burn)
#   breakeven_burn(k)  = gross_leakage(k) / (k * UNIT_COST)
#   tempos_to_recoup   = cost(k, burn) / gross_leakage_per_tempo(k)
# The attacker abstains when every k has net_benefit <= 0. Deterring
# an attacker with horizon H tempos needs burn >= H * breakeven_burn,
# because the one-time burn is recouped from per-tempo leakage.
COST_FORMULA = (
    "cost(k, burn) = k * unit_cost * burn; "
    "net_benefit(k) = gross_leakage(k) - cost(k, burn); "
    "breakeven_burn(k) = gross_leakage(k) / (k * unit_cost); "
    "tempos_to_recoup = cost(k, burn) / gross_leakage_per_tempo(k)")


def attack_cost(k: int, burn: float,
                unit_cost: float = UNIT_COST) -> float:
    """One-time registration cost of a k-identity Sybil split."""
    return k * unit_cost * burn


def _kappa_key(kappa: float) -> str:
    return "inf" if np.isinf(kappa) else f"{kappa:g}"


def evaluate_subnet(params: SubnetParams, seeds=range(100),
                    kappas=KAPPAS, sybil_ks=SYBIL_KS) -> dict:
    """Per-kappa fidelity and per-(kappa, k) attack leakage for one subnet.

    Seed scheme (recorded in outputs): honest draws use
    default_rng(20_000 + seed), Sybil draws default_rng(30_000 +
    100*seed + k), collusion draws default_rng(40_000 + seed).
    """
    fidelity = {k: [] for k in kappas}
    sybil_leak = {k: {kk: [] for kk in sybil_ks} for k in kappas}
    collusion_leak = {k: [] for k in kappas}

    for seed in seeds:
        rng = np.random.default_rng(20_000 + seed)
        subnet, W, _, _ = build_scenario("honest", rng, params)
        for kappa in kappas:
            inc = consensus_incentive(subnet, W, clip_kappa=kappa)
            fidelity[kappa].append(metrics.spearman(inc, subnet.quality))

        for k in sybil_ks:
            rng = np.random.default_rng(30_000 + 100 * seed + k)
            subnet, W, mask, meta = build_scenario("sybil", rng, params, k=k)
            cf_subnet, cf_mask = meta["counterfactual"]
            W_cf = honest_weights(cf_subnet, rng)
            for kappa in kappas:
                base = metrics.reward_shares(
                    consensus_incentive(cf_subnet, W_cf, clip_kappa=kappa)
                )[cf_mask].sum()
                inc = consensus_incentive(subnet, W, clip_kappa=kappa)
                sybil_leak[kappa][k].append(
                    float(metrics.reward_shares(inc)[mask].sum() - base))

        rng = np.random.default_rng(40_000 + seed)
        subnet, W, mask, _ = build_scenario("collusion", rng, params)
        W_base = honest_weights(subnet, rng)
        for kappa in kappas:
            base = metrics.reward_shares(
                consensus_incentive(subnet, W_base, clip_kappa=kappa)
            )[mask].sum()
            inc = consensus_incentive(subnet, W, clip_kappa=kappa)
            collusion_leak[kappa].append(
                float(metrics.reward_shares(inc)[mask].sum() - base))

    def agg(vals):
        v = np.asarray(vals, dtype=float)
        return {"mean": float(v.mean()), "std": float(v.std()),
                "mean_ci95": stats.bootstrap_mean_ci(v)}

    return {
        "fidelity": {_kappa_key(k): agg(fidelity[k]) for k in kappas},
        "sybil_leakage": {
            _kappa_key(k): {str(kk): agg(sybil_leak[k][kk]) for kk in sybil_ks}
            for k in kappas},
        "collusion_leakage": {_kappa_key(k): agg(collusion_leak[k])
                              for k in kappas},
        "per_seed": {
            "fidelity": {_kappa_key(k): [float(x) for x in fidelity[k]]
                         for k in kappas},
            "sybil_leakage": {
                _kappa_key(k): {str(kk): [float(x) for x in sybil_leak[k][kk]]
                                for kk in sybil_ks}
                for k in kappas},
            "collusion_leakage": {_kappa_key(k): [float(x) for x in collusion_leak[k]]
                                  for k in kappas},
        },
        "n_seeds": len(list(seeds)),
    }


def best_response(sybil_by_k: dict, burn: float,
                  unit_cost: float = UNIT_COST) -> dict:
    """Attacker's profit-maximizing identity count at a burn multiplier.

    sybil_by_k maps k -> mean gross leakage. Net benefit of k identities
    is leakage - k * unit_cost * burn (normalized single-tempo
    accounting). The attacker abstains (effective leakage 0) when no k
    is profitable.
    """
    best = {"k_star": 0, "gross_leakage": 0.0, "net_benefit": 0.0,
            "cost": 0.0}
    for k_str, leak in sybil_by_k.items():
        k = int(k_str)
        gross = leak["mean"] if isinstance(leak, dict) else float(leak)
        cost = attack_cost(k, burn, unit_cost)
        net = gross - cost
        if net > best["net_benefit"]:
            best = {"k_star": k, "gross_leakage": float(gross),
                    "net_benefit": float(net), "cost": float(cost)}
    best["effective_leakage"] = best["gross_leakage"] if best["k_star"] else 0.0
    best["tempos_to_recoup"] = (best["cost"] / best["gross_leakage"]
                                if best["gross_leakage"] > 0 else None)
    return best


def breakeven_burn(sybil_by_k: dict, unit_cost: float = UNIT_COST) -> float:
    """Smallest burn multiplier at which every Sybil split loses money."""
    vals = []
    for k_str, leak in sybil_by_k.items():
        k = int(k_str)
        gross = leak["mean"] if isinstance(leak, dict) else float(leak)
        if gross > 0:
            vals.append(gross / (k * unit_cost))
    return float(max(vals)) if vals else 0.0


def grid_points(evaluation: dict, kappas=KAPPAS, burns=BURNS) -> list[dict]:
    """One record per (kappa, burn) grid point."""
    points = []
    for kappa in kappas:
        key = _kappa_key(kappa)
        fid = evaluation["fidelity"][key]["mean"]
        coll = evaluation["collusion_leakage"][key]["mean"]
        for burn in burns:
            br = best_response(evaluation["sybil_leakage"][key], burn)
            points.append({
                "kappa": key,
                "burn": burn,
                "fidelity": fid,
                "sybil_effective_leakage": br["effective_leakage"],
                "sybil_k_star": br["k_star"],
                "sybil_net_benefit": br["net_benefit"],
                "tempos_to_recoup": br["tempos_to_recoup"],
                "collusion_leakage": coll,
                "worst_case_leakage": max(br["effective_leakage"], coll),
            })
    return points


def pareto_frontier(points: list[dict]) -> list[dict]:
    """Non-dominated points: maximize fidelity, minimize worst leakage.

    Ties in both objectives (common once the Sybil attacker abstains:
    higher burns then change nothing) are broken toward the lower burn,
    which is cheaper for honest entrants.
    """
    frontier = []
    for p in points:
        dominated = any(
            q is not p
            and q["fidelity"] >= p["fidelity"]
            and q["worst_case_leakage"] <= p["worst_case_leakage"]
            and (q["fidelity"] > p["fidelity"]
                 or q["worst_case_leakage"] < p["worst_case_leakage"]
                 or q["burn"] < p["burn"])
            for q in points)
        if not dominated:
            frontier.append(p)
    return sorted(frontier, key=lambda p: p["worst_case_leakage"])


BURN_SAFETY_FACTOR = 2.0  # policy: hold one doubling of margin over breakeven


def recommend(points: list[dict], evaluation: dict) -> dict:
    """Data-derived designer recommendation for one subnet.

    Thresholds are read off the grid itself:
    - fidelity floor = fidelity at the current default kappa = 1.0 (a
      redesign should not lose honest-signal fidelity vs today);
    - leakage ceiling = worst-case leakage at the default point
      (kappa = 1, burn = 1): a recommended point must be no worse
      than today on either axis.
    The qualifying region is every grid point meeting both. Within it,
    kappa is chosen to minimize worst-case leakage, and burn as the
    smallest grid burn at or above BURN_SAFETY_FACTOR x the Sybil
    breakeven burn at that kappa (the safety factor is a stated policy
    margin over the measured breakeven, since breakevens are estimated
    from simulations and a burn sitting exactly at breakeven deters
    only the marginal attacker).
    """
    default = next(p for p in points if p["kappa"] == "1" and p["burn"] == 1.0)
    fidelity_floor = default["fidelity"]
    leakage_ceiling = default["worst_case_leakage"]
    qualifying = [p for p in points
                  if p["fidelity"] >= fidelity_floor - 1e-12
                  and p["worst_case_leakage"] <= leakage_ceiling + 1e-12]
    # Kappa minimizing worst-case leakage among qualifying points
    # (worst-case leakage at a kappa is burn-independent once the
    # attacker abstains; take the minimum over burns).
    best_kappa = min(
        qualifying,
        key=lambda p: (p["worst_case_leakage"], -p["fidelity"]))["kappa"]
    be = breakeven_burn(evaluation["sybil_leakage"][best_kappa])
    target_burn = BURN_SAFETY_FACTOR * be
    kappa_points = [p for p in qualifying if p["kappa"] == best_kappa]
    at_or_above = [p for p in kappa_points if p["burn"] >= target_burn]
    chosen = (min(at_or_above, key=lambda p: p["burn"]) if at_or_above
              else max(kappa_points, key=lambda p: p["burn"]))
    return {
        "fidelity_floor": fidelity_floor,
        "leakage_ceiling": leakage_ceiling,
        "default_point": default,
        "min_worst_case_leakage": min(p["worst_case_leakage"]
                                      for p in points),
        "qualifying_points": qualifying,
        "chosen": chosen,
        "chosen_kappa_breakeven_burn": be,
        "burn_safety_factor": BURN_SAFETY_FACTOR,
    }


def _evaluation_from_seed_idx(per_seed: dict, idx) -> dict:
    """Mean-only evaluation rebuilt from resampled per-seed values."""
    def mean_of(vals):
        return {"mean": float(np.mean([vals[i] for i in idx]))}
    return {
        "fidelity": {k: mean_of(v) for k, v in per_seed["fidelity"].items()},
        "sybil_leakage": {
            k: {kk: mean_of(v) for kk, v in by_k.items()}
            for k, by_k in per_seed["sybil_leakage"].items()},
        "collusion_leakage": {k: mean_of(v) for k, v in
                              per_seed["collusion_leakage"].items()},
    }


def bootstrap_recommendation(evaluation: dict, rec: dict,
                             n_boot: int = 1000,
                             seed: int = 99_003) -> dict:
    """Seed-bootstrap uncertainty for the recommended point.

    Two views, both from resampling seeds (paired across kappa):
    (a) conditional CIs — fidelity, worst-case leakage, and Sybil
    breakeven burn at the originally chosen (kappa, burn) recomputed
    per resample; (b) selection stability — the full recommend()
    rule re-run per resample, recording how often each kappa/burn
    wins. (b) is the honest answer to "the winner was picked on the
    same grid it is judged on": a point that wins in most resamples
    is a stable grid-conditional optimum, not a selection artifact.
    """
    per_seed = evaluation["per_seed"]
    n = evaluation["n_seeds"]
    chosen = rec["chosen"]
    rng = np.random.default_rng(seed)
    fids, worsts, bes = [], [], []
    kappa_freq: dict[str, int] = {}
    burn_freq: dict[str, int] = {}
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        ev = _evaluation_from_seed_idx(per_seed, idx)
        pts = grid_points(ev)
        if chosen is not None:
            p = next(q for q in pts if q["kappa"] == chosen["kappa"]
                     and q["burn"] == chosen["burn"])
            fids.append(p["fidelity"])
            worsts.append(p["worst_case_leakage"])
            bes.append(breakeven_burn(ev["sybil_leakage"][chosen["kappa"]]))
        try:
            r = recommend(pts, ev)
            ch = r["chosen"]
            if ch is not None:
                kappa_freq[ch["kappa"]] = kappa_freq.get(ch["kappa"], 0) + 1
                bk = f"{ch['burn']:g}"
                burn_freq[bk] = burn_freq.get(bk, 0) + 1
        except StopIteration:
            continue
    def ci(vals):
        if not vals:
            return [0.0, 0.0]
        return [float(np.quantile(vals, 0.025)),
                float(np.quantile(vals, 0.975))]
    total = max(sum(kappa_freq.values()), 1)
    return {
        "n_boot": n_boot,
        "chosen_fidelity_ci95": ci(fids),
        "chosen_worst_case_leakage_ci95": ci(worsts),
        "chosen_breakeven_burn_ci95": ci(bes),
        "selection_stability": {
            "kappa_frequency": {k: v / total for k, v in
                                sorted(kappa_freq.items())},
            "burn_frequency": {k: v / total for k, v in
                               sorted(burn_freq.items(),
                                      key=lambda kv: float(kv[0]))},
            "n_resamples_with_choice": int(total),
        },
    }


def run_subnet(label: str, params: SubnetParams, seeds=range(100)) -> dict:
    evaluation = evaluate_subnet(params, seeds=seeds)
    points = grid_points(evaluation)
    frontier = pareto_frontier(points)
    rec = recommend(points, evaluation)
    rec["bootstrap"] = bootstrap_recommendation(evaluation, rec)
    breakevens = {key: breakeven_burn(evaluation["sybil_leakage"][key])
                  for key in evaluation["sybil_leakage"]}
    return {
        "label": label,
        "params": {
            "n_miners": params.n_miners,
            "n_validators": params.n_validators,
            "stake_sigma": params.stake_sigma,
            "obs_noise": params.obs_noise,
        },
        "seeds": list(seeds),
        "evaluation": evaluation,
        "grid": points,
        "pareto_frontier": frontier,
        "recommendation": rec,
        "sybil_breakeven_burn_by_kappa": breakevens,
    }


def _charts(results: dict, outdir: str) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = list(results)
    # Pareto scatter: fidelity vs worst-case leakage, one panel per subnet.
    fig, axes = plt.subplots(1, len(labels), figsize=(4.2 * len(labels), 4.2),
                             sharey=True)
    if len(labels) == 1:
        axes = [axes]
    for ax, label in zip(axes, labels):
        res = results[label]
        pts = res["grid"]
        ax.scatter([p["fidelity"] for p in pts],
                   [100 * p["worst_case_leakage"] for p in pts],
                   s=22, alpha=0.45, label="grid")
        fr = res["pareto_frontier"]
        ax.plot([p["fidelity"] for p in fr],
                [100 * p["worst_case_leakage"] for p in fr],
                "o-", color="crimson", ms=4, label="Pareto frontier")
        d = res["recommendation"]["default_point"]
        ax.scatter([d["fidelity"]], [100 * d["worst_case_leakage"]],
                   marker="s", s=70, facecolor="none", edgecolor="black",
                   label="default (kappa=1, burn=1)")
        ch = res["recommendation"]["chosen"]
        if ch:
            ax.scatter([ch["fidelity"]], [100 * ch["worst_case_leakage"]],
                       marker="*", s=220, color="darkgreen",
                       label="recommended")
        ax.set_title(label)
        ax.set_xlabel("honest-signal fidelity (Spearman)")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("worst-case attacker leakage (% of pool)")
    axes[0].legend(fontsize=7)
    fig.tight_layout()
    pareto_path = os.path.join(outdir, "chart_mechanism_pareto.png")
    fig.savefig(pareto_path, dpi=140)
    plt.close(fig)

    # Heatmap of worst-case leakage over kappa x burn per subnet.
    fig, axes = plt.subplots(1, len(labels), figsize=(4.2 * len(labels), 3.8),
                             sharey=True)
    if len(labels) == 1:
        axes = [axes]
    kappa_labels = [_kappa_key(k) for k in KAPPAS]
    for ax, label in zip(axes, labels):
        pts = {(p["kappa"], p["burn"]): p for p in results[label]["grid"]}
        mat = np.array([[100 * pts[(kk, b)]["worst_case_leakage"]
                         for b in BURNS] for kk in kappa_labels])
        im = ax.imshow(mat, aspect="auto", cmap="YlOrRd")
        ax.set_xticks(range(len(BURNS)), [f"{b:g}x" for b in BURNS])
        ax.set_yticks(range(len(kappa_labels)), kappa_labels)
        ax.set_xlabel("registration burn multiplier")
        ax.set_title(label)
        for i in range(mat.shape[0]):
            for j in range(mat.shape[1]):
                ax.text(j, i, f"{mat[i, j]:.1f}", ha="center", va="center",
                        fontsize=7)
        fig.colorbar(im, ax=ax, shrink=0.85)
    axes[0].set_ylabel("clip kappa")
    fig.tight_layout()
    heat_path = os.path.join(outdir, "chart_mechanism_heatmap.png")
    fig.savefig(heat_path, dpi=140)
    plt.close(fig)
    return {"pareto": pareto_path, "heatmap": heat_path}


def write_outputs(results: dict, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    charts = _charts(results, outdir)
    payload = {
        "description": "Mechanism search: clip kappa x registration burn "
                       "sweep with per-seed retention, bootstrap CIs "
                       "on every mean, and seed-bootstrap selection "
                       "stability for the recommended point. Cost "
                       "accounting: " + COST_FORMULA + ". Simulation "
                       "outputs from the simplified consensus model; "
                       "costs are normalized units.",
        "kappas": [_kappa_key(k) for k in KAPPAS],
        "burns": list(BURNS),
        "sybil_ks": list(SYBIL_KS),
        "unit_cost": UNIT_COST,
        "seed_scheme": "honest: 20000+seed; sybil: 30000+100*seed+k; "
                       "collusion: 40000+seed (common random numbers "
                       "across kappa)",
        "subnets": results,
    }
    metrics_path = os.path.join(outdir, "mechanism_metrics.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return {"metrics": metrics_path, "charts": charts}


def report_section(results: dict) -> str:
    n_seeds = next(iter(results.values()))["evaluation"]["n_seeds"]
    lines = [
        "## 1. Mechanism search (roadmap item 3)",
        "",
        "Joint sweep of clip kappa x registration burn (multiplier on the "
        "normalized unit registration cost of 0.02 pool shares per "
        "identity). The Sybil attacker best-responds over identity counts "
        "k in {2, 4, 8, 16, 32} and abstains when no split is profitable; "
        "worst-case leakage is the max of Sybil effective leakage and "
        "30%-cartel collusion leakage. Fidelity is the Spearman "
        "correlation between consensus incentive and true quality under "
        "honest weights: rho is the Pearson correlation of average "
        "ranks (tied values share their mean rank; see "
        "`metrics._rankdata`), and its uncertainty comes from the "
        f"seed bootstrap below. {n_seeds} seeds per subnet, common "
        "random numbers across kappa, so kappa comparisons are paired. "
        "Full grid in `mechanism_metrics.json`; charts in "
        "`chart_mechanism_pareto.png` and `chart_mechanism_heatmap.png`.",
        "",
        "Attack-cost accounting (all quantities are shares of one "
        "normalized emission pool per tempo; burn is paid once):",
        "",
        "| Quantity | Formula | Unit |",
        "|---|---|---|",
        "| Registration cost of k identities | k x 0.02 x burn | pool shares, one-time |",
        "| Net benefit of split k | gross leakage(k) - k x 0.02 x burn | pool shares per tempo |",
        "| Breakeven burn for split k | gross leakage(k) / (k x 0.02) | burn multiplier |",
        "| Tempos to recoup | cost(k, burn) / gross leakage per tempo(k) | tempos |",
        "| Burn deterring horizon H | H x breakeven burn (at chosen kappa) | burn multiplier |",
        "",
        "Recommended points are grid-conditional optima: the best "
        "point inside the swept kappa x burn grid under the stated "
        "selection rule, not a claim about unswept parameter values. "
        "Because the winner is selected on the same grid it is "
        "judged on, each recommendation carries a seed-bootstrap "
        "selection-stability frequency (how often the full "
        "selection rule picks the same kappa across 1000 seed "
        "resamples) beside its conditional 95% CIs.",
        "",
        "| Subnet | Default (kappa=1, burn=1) fidelity / worst leakage | "
        "Fidelity range over kappa | Sybil breakeven burn B_be (kappa=1) | "
        "Recommended point [bootstrap 95% CI] | Burn / B_be | "
        "Selection stability |",
        "|---|---|---|---|---|---|---|",
        "",
        "Burn units, to keep three different quantities apart: "
        "burn=2x / 1x in the recommended point is the grid "
        "parameter (a multiplier on the base registration burn); "
        "the Burn / B_be column restates that same parameter as a "
        "multiple of the single-tempo Sybil breakeven burn B_be "
        "(2.1x synthetic, 2.8x real — the same numbers, not a "
        "second recommendation); and the 50-tempo deterrence "
        "burns in the amortization table below (48x synthetic, "
        "18x real) answer a different question — the burn that "
        "keeps a 50-tempo Sybil unprofitable — so they are not "
        "comparable to the recommended point without the horizon.",
    ]
    for label, res in results.items():
        rec = res["recommendation"]
        d = rec["default_point"]
        fids = [v["mean"] for v in res["evaluation"]["fidelity"].values()]
        be = res["sybil_breakeven_burn_by_kappa"]["1"]
        ch = rec["chosen"]
        boot = rec.get("bootstrap", {})
        if ch:
            fci = boot.get("chosen_fidelity_ci95", [ch["fidelity"]] * 2)
            wci = boot.get("chosen_worst_case_leakage_ci95",
                           [ch["worst_case_leakage"]] * 2)
            chosen = (f"kappa={ch['kappa']}, burn={ch['burn']:g}x "
                      f"(fidelity {ch['fidelity']:.3f} "
                      f"[{fci[0]:.3f}, {fci[1]:.3f}], worst leakage "
                      f"{100 * ch['worst_case_leakage']:.1f}% "
                      f"[{100 * wci[0]:.1f}, {100 * wci[1]:.1f}])")
            stab = boot.get("selection_stability", {})
            kfreq = stab.get("kappa_frequency", {})
            kf = kfreq.get(ch["kappa"], 0.0)
            stability = f"kappa={ch['kappa']} wins {100 * kf:.0f}% of resamples"
            ranked = sorted(kfreq.items(), key=lambda kv: -kv[1])
            if len(ranked) > 1 and ranked[1][1] >= 0.05:
                stability += (f" (runner-up kappa={ranked[1][0]}, "
                              f"{100 * ranked[1][1]:.0f}%)")
        else:
            chosen = "none"
            stability = "-"
        ratio = (f"{ch['burn'] / rec['chosen_kappa_breakeven_burn']:.1f}x"
                 if ch else "-")
        lines.append(
            f"| {label} | {d['fidelity']:.3f} / "
            f"{100 * d['worst_case_leakage']:.1f}% | "
            f"{min(fids):.3f}-{max(fids):.3f} | {be:.2f}x | {chosen} | "
            f"{ratio} | {stability} |")
    lines += ["", "Per-subnet reading (thresholds derived from each grid: "
              "fidelity floor = fidelity at kappa=1; leakage ceiling = "
              "worst-case leakage at the default point (kappa=1, burn=1), "
              "so a recommended point is no worse than today on either "
              "axis; burn holds at least a ~2x safety margin over "
              "the measured Sybil breakeven at the chosen kappa — "
              "the Burn / B_be column):", ""]
    for label, res in results.items():
        rec = res["recommendation"]
        d = rec["default_point"]
        ch = rec["chosen"]
        coll_inf = res["evaluation"]["collusion_leakage"]["inf"]["mean"]
        coll_1 = res["evaluation"]["collusion_leakage"]["1"]["mean"]
        syb_1 = res["evaluation"]["sybil_leakage"]["1"]
        if coll_inf > coll_1 + 0.01:
            collusion_sentence = (
                f"kappa mainly prices collusion ({100 * coll_1:.1f}% at "
                f"kappa=1 vs {100 * coll_inf:.1f}% unclipped)")
        else:
            collusion_sentence = (
                f"kappa barely moves collusion either ({100 * coll_1:.1f}% "
                f"at kappa=1 vs {100 * coll_inf:.1f}% unclipped): at stake "
                f"sigma {res['params']['stake_sigma']:.1f} the "
                f"stake-weighted median is dominated by the top "
                f"validators, so clipping has little bite and collusion "
                f"leakage is instead diluted across "
                f"{res['params']['n_miners']} miners")
        lines.append(
            f"- **{label}** (miners {res['params']['n_miners']}, validators "
            f"{res['params']['n_validators']}, stake sigma "
            f"{res['params']['stake_sigma']:.2f}): at the default point "
            f"worst-case leakage is {100 * d['worst_case_leakage']:.1f}% "
            f"(Sybil effective {100 * d['sybil_effective_leakage']:.1f}% at "
            f"k={d['sybil_k_star']}, collusion "
            f"{100 * d['collusion_leakage']:.1f}%). Kappa is a weak Sybil "
            f"lever — gross Sybil leakage at k=8 moves only from "
            f"{100 * res['evaluation']['sybil_leakage']['0.5']['8']['mean']:.1f}% "
            f"(kappa=0.5) to {100 * syb_1['8']['mean']:.1f}% (kappa=1) to "
            f"{100 * res['evaluation']['sybil_leakage']['inf']['8']['mean']:.1f}% "
            f"(unclipped) — because split identities sit under the clip; "
            + collusion_sentence + ". The binding "
            f"Sybil defense is burn: splits stop paying above "
            f"{res['sybil_breakeven_burn_by_kappa']['1']:.2f}x unit cost at "
            f"kappa=1. "
            + (f"Grid-conditional recommendation: kappa={ch['kappa']}, "
               f"burn={ch['burn']:g}x — fidelity {ch['fidelity']:.3f} "
               f"(floor {rec['fidelity_floor']:.3f}), worst-case leakage "
               f"{100 * ch['worst_case_leakage']:.1f}% (ceiling "
               f"{100 * rec['leakage_ceiling']:.1f}%), burn at "
               f"{ch['burn'] / rec['chosen_kappa_breakeven_burn']:.1f}x the "
               f"measured breakeven "
               f"({rec['chosen_kappa_breakeven_burn']:.2f}x)."
               if ch else "No grid point meets both derived thresholds."))
    lines += [
        "",
        "Burn amortization: registration burn is paid once while Sybil "
        "leakage recurs every tempo, so the single-tempo breakeven "
        "understates what a persistent attacker can afford. At burn "
        "multiplier b the fastest-recouping split breaks even after "
        "b / breakeven_burn tempos; deterring an attacker with horizon "
        "H tempos therefore requires burn >= H x breakeven_burn "
        "(normalized units, at the chosen kappa). The 50-tempo column "
        "carries the breakeven's bootstrap CI through the same "
        "formula, so it reads as a range, not a point claim:",
        "",
        "| Subnet | Breakeven burn [95% CI] | Tempos to recoup at burn=1x | "
        "Burn to deter 10 tempos | Burn to deter 50 tempos [CI range] |",
        "|---|---|---|---|---|",
    ]
    for label, res in results.items():
        be = res["recommendation"]["chosen_kappa_breakeven_burn"]
        bci = res["recommendation"].get("bootstrap", {}).get(
            "chosen_breakeven_burn_ci95", [be, be])
        lines.append(
            f"| {label} | {be:.2f}x [{bci[0]:.2f}, {bci[1]:.2f}] | "
            f"{1.0 / be:.1f} | {10 * be:.1f}x | "
            f"{50 * be:.0f}x [{50 * bci[0]:.0f}, {50 * bci[1]:.0f}] |")
    syn = results.get("synthetic default", {})
    real_gains = []
    for label, res in results.items():
        if "real" in label:
            f1 = res["evaluation"]["fidelity"]["1"]["mean"]
            f125 = res["evaluation"]["fidelity"]["1.25"]["mean"]
            f15 = res["evaluation"]["fidelity"]["1.5"]["mean"]
            real_gains.append(max(f125, f15) - f1)
    gain_txt = (f"{min(real_gains):+.3f} to {max(real_gains):+.3f}"
                if real_gains else "n/a")
    # Near-tied kappa sets: subnets whose selection-stability winner
    # is below 100%, with the full winning-frequency split.
    near_tied = []
    for label, res in results.items():
        kf = (res["recommendation"].get("bootstrap", {})
              .get("selection_stability", {}).get("kappa_frequency", {}))
        if kf and max(kf.values()) < 0.999:
            split = " / ".join(
                f"kappa={k} {100 * v:.0f}%"
                for k, v in sorted(kf.items(), key=lambda kv: -kv[1]))
            near_tied.append(f"{label}: {split}")
    near_tied_txt = (f" The near-tied sets here are "
                     f"{'; '.join(near_tied)}."
                     if near_tied else
                     " No subnet here is near-tied: every "
                     "recommended kappa wins 100% of resamples.")
    lines += [
        "",
        "Designer takeaway, conditional on this grid and model: the "
        "kappa region 1-1.5 is where the frontier lives. On the "
        "synthetic default, raising kappa past 1.25 trades fidelity "
        "against reopened collusion leakage (see the per-subnet "
        "reading), so the selection rule keeps kappa at the low end "
        "there. On the real calibrated subnets kappa=1.25-1.5 gains "
        f"{gain_txt} Spearman fidelity over kappa=1 at no measured "
        "leakage cost within bootstrap uncertainty — not because "
        "clipping is unnecessary, but because at stake sigma 4.2-4.8 "
        "the stake-weighted median is already dominated by top "
        "validators and the 30% cartel is typically a single "
        "validator whose boost dilutes across ~245 miners; the "
        "checkpoint collusion sweep's median-capture cliff is the "
        "relevant risk there, and it argues for keeping kappa at "
        "the low end of the region. Burn, not kappa, is the Sybil "
        "lever, and it must be set against attacker persistence: "
        "the recommended burns sit at least ~2x above the "
        "single-tempo breakeven (2.1x on the synthetic default, "
        "2.8x on the real subnets) and deter only attackers with "
        "horizons of roughly 2-6 tempos in amortized terms. A "
        "persistent Sybil pressure needs burn scaling with horizon "
        "per the table above, duplicate-detection discounting by "
        "validators (the scenario's 50% partial discount is already "
        "assumed), or both — kappa cannot substitute. Where a "
        "selection-stability frequency is well below 100%, read "
        "the recommended kappa as one of a near-tied set rather "
        "than a uniquely identified optimum."
        + near_tied_txt,
        "",
    ]
    return "\n".join(lines)
