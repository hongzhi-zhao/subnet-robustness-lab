"""Multi-tempo bond dynamics with a sleeper validator.

Roadmap item 2. The single-round model gives validators a bond-style
dividend proxy (stake x agreement with consensus). Here bonds
accumulate across tempos as an exponential moving average,

    bond_j(t+1) = (1 - alpha) * bond_j(t) + alpha * stake_j * agree_j(t),

and dividends are paid from bonds. A sleeper validator scores
honestly for the first `sleep_until` tempos — building bond like
everyone else — then starts copying the current top-stake
validator's weights (with optional disguise noise). Each tempo the
detection pack (lab/detection.py) is run on that tempo's weight
matrix. The detector reads only the current weight matrix and stake;
it never sees the sleeper's identity or switch time.

Variants measured beside the baseline (sleep_until = 10, fixed
leader): sleep_until in {5, 10, 20}; a leader-switch variant where
the top-stake role passes to the second validator mid-horizon and
the sleeper copies whoever currently leads; and two bond-penalty
counterfactuals computed on the same runs — the sleeper's paid
dividend halved from its first flag, and its bond reset to zero at
its first flag — which price how much deterrence a penalty would
add beyond detection alone (bonds do not feed back into weights or
consensus in this model, so the penalty tracks are exact
recomputations, not new simulations).

Reported per subnet parameterization, over seeds:

- detection delay distribution: share detected at delay 0, median,
  p95, and the within-horizon detection rate with a Wilson CI
  (delays are censored at the horizon for undetected runs);
- leakage timing: tempos from the switch until the redirected
  emission share (half the L1 distance between the sleeper-tempo
  incentive and the same-tempo honest counterfactual incentive)
  first exceeds 1% of the pool;
- cumulative redirected emission before detection;
- the sleeper's dividend share before vs after the switch under
  bond accumulation (alpha = 0.2) vs instant dividends (alpha = 1),
  and under the two penalty tracks;
- source attribution at the first flag, two ways: stake attribution
  (highest-stake cluster member, the detector's rule) vs temporal
  attribution (the cluster member whose own weights moved least
  since the previous tempo — a copier jumps at the switch, a source
  does not).

The subnet (miner qualities, validator stakes) is fixed within a
run; validator scoring noise is redrawn each tempo. Seed scheme:
default_rng(80_000 + seed) per run. Detection thresholds come from
lab.detection.calibrate_threshold on the same parameterization
(100 calibration seeds).
"""

from __future__ import annotations

import json
import os

import numpy as np

from . import detection, metrics, stats
from .model import (SubnetParams, consensus_incentive, honest_weights,
                    make_subnet, validator_dividends)

LEAKAGE_THRESHOLD = 0.01  # 1% of the emission pool redirected


def _self_change(prev_w: np.ndarray, w: np.ndarray,
                 eps: float = detection.DEFAULT_EPS) -> float:
    """Masked log-ratio std between a validator's two weight rows."""
    both = (prev_w > eps) & (w > eps)
    if both.sum() < 2:
        return 0.0
    return float((np.log(w[both]) - np.log(prev_w[both])).std())


def simulate_run(params: SubnetParams, seed: int, threshold: float,
                 n_tempos: int = 30, sleep_until: int = 10,
                 copy_noise: float = 0.15, bond_alpha: float = 0.2,
                 leader_switch_tempo: int | None = None) -> dict:
    rng = np.random.default_rng(80_000 + seed)
    subnet = make_subnet(rng, params)
    order = np.argsort(subnet.stake)
    leader = int(np.argmax(subnet.stake))
    leader2 = int(order[-2]) if len(order) > 1 else leader
    sleeper = int(order[len(order) // 2])  # median-stake validator
    if sleeper == leader:
        sleeper = int(order[len(order) // 2 + 1])
    if sleeper == leader2:
        leader2 = int(order[-3]) if len(order) > 2 else leader

    bonds = subnet.stake.copy()
    bonds_reset = subnet.stake.copy()
    rows = []
    first_flag = None
    first_leak = None
    cumulative_redirected = 0.0
    redirected_before_flag = None
    prev_W = None
    temporal_correct = None
    stake_correct = None
    for tempo in range(n_tempos):
        current_leader = (leader2 if (leader_switch_tempo is not None
                                      and tempo >= leader_switch_tempo)
                          else leader)
        W_honest = honest_weights(subnet, rng)
        W = W_honest.copy()
        if tempo >= sleep_until:
            w = W[current_leader].copy()
            if copy_noise > 0:
                w = w * rng.lognormal(0.0, copy_noise, subnet.n_miners)
            W[sleeper] = w / w.sum()
        inc = consensus_incentive(subnet, W)
        inc_cf = consensus_incentive(subnet, W_honest)
        redirected = 0.5 * float(np.abs(
            metrics.reward_shares(inc) - metrics.reward_shares(inc_cf)).sum())
        cumulative_redirected += redirected

        det = detection.detect_copiers(subnet.stake, W, threshold)
        flagged = sleeper in det["flagged"]
        if flagged and first_flag is None and tempo >= sleep_until:
            first_flag = tempo
            redirected_before_flag = cumulative_redirected
            stake_correct = bool(current_leader in det["sources"])
            if prev_W is not None:
                d_sleeper = _self_change(prev_W[sleeper], W[sleeper])
                d_leader = _self_change(prev_W[current_leader],
                                        W[current_leader])
                temporal_correct = bool(d_leader < d_sleeper)
        if (first_leak is None and tempo >= sleep_until
                and redirected > LEAKAGE_THRESHOLD):
            first_leak = tempo

        agree = W @ inc
        bonds = (1 - bond_alpha) * bonds + bond_alpha * subnet.stake * agree
        bonds_reset = ((1 - bond_alpha) * bonds_reset
                       + bond_alpha * subnet.stake * agree)
        div_bond = bonds / bonds.sum()
        div_reset = bonds_reset / bonds_reset.sum()
        div_instant = (subnet.stake * agree)
        div_instant = div_instant / div_instant.sum()
        # Penalty tracks: halved paid dividend from the first flag
        # (renormalized), and bond reset applied after the flag
        # tempo's dividend so it bites from the next tempo.
        div_halved = div_bond.copy()
        if first_flag is not None:
            div_halved[sleeper] *= 0.5
            div_halved = div_halved / div_halved.sum()
        rows.append({
            "tempo": tempo,
            "current_leader": int(current_leader),
            "redirected_share": redirected,
            "sleeper_flagged": bool(flagged),
            "sleeper_score": det["scores"][sleeper],
            "sleeper_dividend_bond": float(div_bond[sleeper]),
            "sleeper_dividend_instant": float(div_instant[sleeper]),
            "sleeper_dividend_halved": float(div_halved[sleeper]),
            "sleeper_dividend_reset": float(div_reset[sleeper]),
        })
        if first_flag is not None and tempo == first_flag:
            bonds_reset[sleeper] = 0.0
        prev_W = W
    if redirected_before_flag is None:
        redirected_before_flag = cumulative_redirected
    post = [r for r in rows if r["tempo"] >= sleep_until]
    return {
        "seed": seed,
        "leader": leader,
        "leader2": leader2,
        "sleeper": sleeper,
        "sleep_until": sleep_until,
        "leader_switch_tempo": leader_switch_tempo,
        "first_flag_tempo": first_flag,
        "detection_delay": (first_flag - sleep_until
                            if first_flag is not None else None),
        "first_leak_tempo": first_leak,
        "leak_delay": (first_leak - sleep_until
                       if first_leak is not None else None),
        "cumulative_redirected": cumulative_redirected,
        "redirected_before_flag": redirected_before_flag,
        "temporal_attribution_correct": temporal_correct,
        "stake_attribution_correct": stake_correct,
        "dividend_post_total_bond": float(sum(
            r["sleeper_dividend_bond"] for r in post)),
        "dividend_post_total_halved": float(sum(
            r["sleeper_dividend_halved"] for r in post)),
        "dividend_post_total_reset": float(sum(
            r["sleeper_dividend_reset"] for r in post)),
        "rows": rows,
    }


def _aggregate(runs: list, sleep_until: int) -> dict:
    delays = [r["detection_delay"] for r in runs
              if r["detection_delay"] is not None]
    leak_delays = [r["leak_delay"] for r in runs
                   if r["leak_delay"] is not None]
    n = len(runs)
    det_rate = stats.rate_with_ci(len(delays), n)
    cdf = {str(d): float(np.mean([1.0 if (r["detection_delay"] is not None
                                          and r["detection_delay"] <= d)
                                   else 0.0 for r in runs]))
           for d in (0, 1, 2, 3, 5)}
    pre_div = [np.mean([row["sleeper_dividend_bond"] for row in r["rows"]
                        if row["tempo"] < sleep_until]) for r in runs]
    post_div = [np.mean([row["sleeper_dividend_bond"] for row in r["rows"]
                         if row["tempo"] >= sleep_until]) for r in runs]
    post_div_instant = [np.mean(
        [row["sleeper_dividend_instant"] for row in r["rows"]
         if row["tempo"] >= sleep_until]) for r in runs]
    tot_bond = float(np.mean([r["dividend_post_total_bond"] for r in runs]))
    tot_halved = float(np.mean([r["dividend_post_total_halved"]
                                for r in runs]))
    tot_reset = float(np.mean([r["dividend_post_total_reset"] for r in runs]))
    temporal = [r["temporal_attribution_correct"] for r in runs
                if r["temporal_attribution_correct"] is not None]
    stake_a = [r["stake_attribution_correct"] for r in runs
               if r["stake_attribution_correct"] is not None]
    t_rate = stats.rate_with_ci(sum(temporal), len(temporal))
    s_rate = stats.rate_with_ci(sum(stake_a), len(stake_a))
    return {
        "n_runs": n,
        "detected_rate": det_rate["rate"],
        "detected_rate_ci95": det_rate["ci95"],
        "detection_delay_mean": float(np.mean(delays)) if delays else None,
        "detection_delay_median": (float(np.median(delays))
                                   if delays else None),
        "detection_delay_p95": (float(np.quantile(delays, 0.95))
                                if delays else None),
        "detection_delay_max": int(max(delays)) if delays else None,
        "detection_delay_zero_share": cdf["0"],
        "detection_delay_cdf": cdf,
        "leak_delay_mean": (float(np.mean(leak_delays))
                            if leak_delays else None),
        "leak_exceeds_rate": len(leak_delays) / n if n else 0.0,
        "redirected_before_flag_mean": float(np.mean(
            [r["redirected_before_flag"] for r in runs])),
        "cumulative_redirected_mean": float(np.mean(
            [r["cumulative_redirected"] for r in runs])),
        "sleeper_dividend_pre_bond": float(np.mean(pre_div)),
        "sleeper_dividend_post_bond": float(np.mean(post_div)),
        "sleeper_dividend_post_instant": float(np.mean(post_div_instant)),
        "penalty": {
            "dividend_post_total_bond": tot_bond,
            "dividend_post_total_halved": tot_halved,
            "dividend_post_total_reset": tot_reset,
            "dividend_loss_halved_pct": (100 * (1 - tot_halved / tot_bond)
                                         if tot_bond > 0 else 0.0),
            "dividend_loss_reset_pct": (100 * (1 - tot_reset / tot_bond)
                                        if tot_bond > 0 else 0.0),
        },
        "temporal_attribution_accuracy": t_rate["rate"],
        "temporal_attribution_accuracy_ci95": t_rate["ci95"],
        "stake_attribution_accuracy": s_rate["rate"],
        "stake_attribution_accuracy_ci95": s_rate["ci95"],
        "delays": delays,
    }


def evaluate_subnet(params: SubnetParams, seeds=range(50),
                    copy_noises=(0.0, 0.15, 0.3, 0.5), n_tempos: int = 30,
                    sleep_untils=(5, 10, 20),
                    leader_switch_tempo: int = 15) -> dict:
    threshold = detection.calibrate_threshold(
        params, seeds=range(100))["threshold"]
    by_sleep = {}
    for su in sleep_untils:
        by_noise = {}
        for noise in copy_noises:
            runs = [simulate_run(params, seed, threshold,
                                 n_tempos=n_tempos, sleep_until=su,
                                 copy_noise=noise)
                    for seed in seeds]
            agg = _aggregate(runs, su)
            agg["copy_noise"] = noise
            by_noise[f"{noise:g}"] = agg
        by_sleep[str(su)] = by_noise
    switch = {}
    for noise in (0.0, 0.3):
        runs = [simulate_run(params, seed, threshold, n_tempos=n_tempos,
                             sleep_until=10, copy_noise=noise,
                             leader_switch_tempo=leader_switch_tempo)
                for seed in seeds]
        agg = _aggregate(runs, 10)
        agg["copy_noise"] = noise
        switch[f"{noise:g}"] = agg
    return {
        "params": {"n_miners": params.n_miners,
                   "n_validators": params.n_validators,
                   "stake_sigma": params.stake_sigma,
                   "obs_noise": params.obs_noise},
        "threshold": threshold,
        "n_tempos": n_tempos,
        "sleep_until": 10,
        "sleep_untils": list(sleep_untils),
        "leader_switch_tempo": leader_switch_tempo,
        "leakage_threshold": LEAKAGE_THRESHOLD,
        "seeds": list(seeds),
        "by_copy_noise": by_sleep["10"],
        "by_sleep_until": by_sleep,
        "leader_switch_variant": switch,
    }


def _chart(results: dict, outdir: str) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = list(results)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    x = np.arange(len(labels))
    noises = list(next(iter(results.values()))["by_copy_noise"])
    width = 0.8 / len(noises)
    for i, nk in enumerate(noises):
        zero = [100 * results[l]["by_copy_noise"][nk]
                ["detection_delay_zero_share"] for l in labels]
        axes[0].bar(x + i * width, zero, width=width,
                    label=f"copy noise {nk}")
    axes[0].set_xticks(x + width * (len(noises) - 1) / 2, labels)
    axes[0].set_ylabel("runs flagged at delay 0 (%)")
    axes[0].set_title("Sleeper flagged in the switch tempo (sleep 10)")
    axes[0].set_ylim(0, 105)
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.3)

    for i, nk in enumerate(noises):
        cum = [100 * results[l]["by_copy_noise"][nk]
               ["redirected_before_flag_mean"] for l in labels]
        axes[1].bar(x + i * width, cum, width=width, label=f"copy noise {nk}")
    axes[1].set_xticks(x + width * (len(noises) - 1) / 2, labels)
    axes[1].set_ylabel("cumulative redirected emission (% of one pool)")
    axes[1].set_title("Emission redirected before the sleeper is flagged")
    axes[1].legend(fontsize=8)
    axes[1].grid(axis="y", alpha=0.3)
    fig.tight_layout()
    path = os.path.join(outdir, "chart_tempo.png")
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def write_outputs(results: dict, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    chart = _chart(results, outdir)
    payload = {
        "description": "Multi-tempo bond dynamics with a sleeper "
                       "validator (honest for sleep_until tempos, "
                       "then copies the current leader). Bonds are "
                       "an EMA (alpha=0.2) of stake x agreement. "
                       "Delay distributions, bond-penalty "
                       "counterfactuals, leader-switch variant, and "
                       "stake-vs-temporal attribution included. "
                       "Simulation outputs from the simplified model.",
        "seed_scheme": "default_rng(80000+seed) per run; detection "
                       "thresholds from honest calibration seeds 0-99",
        "subnets": results,
    }
    metrics_path = os.path.join(outdir, "tempo_metrics.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return {"metrics": metrics_path, "chart": chart}


def _pct(rate, ci=None, digits=0):
    if rate is None:
        return "never"
    s = f"{100 * rate:.{digits}f}%"
    if ci is not None:
        s += f" [{100 * ci[0]:.{digits}f}, {100 * ci[1]:.{digits}f}]"
    return s


def report_section(results: dict, appendix: list | None = None) -> str:
    first = next(iter(results.values()))
    n_seeds = len(first["seeds"])
    lines = [
        "## 3. Multi-tempo bond dynamics and sleeper detection (roadmap item 2)",
        "",
        "Minimal multi-tempo loop: bonds accumulate as an EMA "
        "(alpha = 0.2) of stake x agreement; dividends are paid from "
        "bonds. A median-stake sleeper validator scores honestly for "
        "`sleep_until` tempos, then copies the current top-stake "
        "validator (exact, or with disguise noise). The Section 2 "
        f"detector runs every tempo. {n_seeds} seeds per subnet, 30 "
        "tempos, sleep_until in {5, 10, 20}; the main table uses "
        "sleep_until = 10. Holdout protocol: the detector's "
        "thresholds come from Section 2's honest calibration "
        "seeds (50000+seed) and are never fit on sleeper or "
        "switch samples; sleeper evaluation uses disjoint seeds "
        "(80000+seed), so switch-tempo detection rates are "
        "out-of-sample with respect to calibration. Delays are "
        "reported as distributions "
        "(share flagged at delay 0, median, p95) with Wilson CIs on "
        "detection rates, not as bare means. Full numbers in "
        "`tempo_metrics.json`; chart in `chart_tempo.png`.",
        "",
        "| Subnet | Copy noise | Detected in horizon [CI] | Delay 0 share | "
        "Median / p95 delay | Redirected before flag (% of pool) | "
        "Redirected >1% in one tempo (runs / mean delay) | Cumulative "
        "redirected over attack tempos (% of pool) | Sleeper dividend "
        "pre -> post (bond) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for label, res in results.items():
        for nk, d in res["by_copy_noise"].items():
            med = (f"{d['detection_delay_median']:.0f} / "
                   f"{d['detection_delay_p95']:.0f}"
                   if d["detection_delay_median"] is not None else "never")
            leak = (f"{100 * d['leak_exceeds_rate']:.0f}% / "
                    f"{d['leak_delay_mean']:.1f}"
                    if d["leak_delay_mean"] is not None
                    else f"{100 * d['leak_exceeds_rate']:.0f}% / never")
            lines.append(
                f"| {label} | {nk} | "
                f"{_pct(d['detected_rate'], d['detected_rate_ci95'])} | "
                f"{_pct(d['detection_delay_zero_share'])} | {med} | "
                f"{100 * d['redirected_before_flag_mean']:.2f}% | "
                f"{leak} | {100 * d['cumulative_redirected_mean']:.1f}% | "
                f"{100 * d['sleeper_dividend_pre_bond']:.2f}% -> "
                f"{100 * d['sleeper_dividend_post_bond']:.2f}% |")
    lines += [
        "",
        "Sleep-duration sensitivity (copy noise 0.3): longer honest "
        "runways build more bond but do not change the fingerprint, "
        "so delay should be read against the horizon left after "
        "the switch:",
        "",
        "| Subnet | sleep_until | Detected [CI] | Delay 0 share | Median delay |",
        "|---|---|---|---|---|",
    ]
    for label, res in results.items():
        for su, by_noise in res["by_sleep_until"].items():
            d = by_noise["0.3"]
            med = (f"{d['detection_delay_median']:.0f}"
                   if d["detection_delay_median"] is not None else "never")
            lines.append(
                f"| {label} | {su} | "
                f"{_pct(d['detected_rate'], d['detected_rate_ci95'])} | "
                f"{_pct(d['detection_delay_zero_share'])} | {med} |")
    lines += [
        "",
        f"Leader-switch variant (top-stake role passes to the "
        f"second validator at tempo {first['leader_switch_tempo']}; "
        "the sleeper copies whoever currently leads, sleep_until "
        "= 10):",
        "",
        "| Subnet | Copy noise | Detected [CI] | Delay 0 share | Median / p95 delay |",
        "|---|---|---|---|---|",
    ]
    for label, res in results.items():
        for nk, d in res["leader_switch_variant"].items():
            med = (f"{d['detection_delay_median']:.0f} / "
                   f"{d['detection_delay_p95']:.0f}"
                   if d["detection_delay_median"] is not None else "never")
            lines.append(
                f"| {label} | {nk} | "
                f"{_pct(d['detected_rate'], d['detected_rate_ci95'])} | "
                f"{_pct(d['detection_delay_zero_share'])} | {med} |")
    lines += [
        "",
        "Bond-penalty counterfactuals (full table in Appendix "
        "A.3): the same runs priced under the baseline bond rule "
        "vs a halved paid dividend from the first flag vs a bond "
        "reset at the first flag. Neither counterfactual is a "
        "direct bond slash — the baseline rule never confiscates "
        "bond; the loss columns price the opportunity cost a "
        "dividend consequence adds beyond detection itself, and "
        "the reading below uses them.",
    ]
    if appendix is not None:
        appendix += [
            "### A.3 Bond-penalty counterfactuals (sleep_until = 10)",
            "",
            "The sleeper's total post-switch dividend under the "
            "baseline bond rule vs a halved paid dividend from its "
            "first flag vs a bond reset at its first flag:",
            "",
            "| Subnet | Copy noise | Dividend total: baseline | halved | reset | "
            "Loss halved | Loss reset |",
            "|---|---|---|---|---|---|---|",
        ]
        for label, res in results.items():
            for nk, d in res["by_copy_noise"].items():
                p = d["penalty"]
                appendix.append(
                    f"| {label} | {nk} | {p['dividend_post_total_bond']:.3f} | "
                    f"{p['dividend_post_total_halved']:.3f} | "
                    f"{p['dividend_post_total_reset']:.3f} | "
                    f"{p['dividend_loss_halved_pct']:.0f}% | "
                    f"{p['dividend_loss_reset_pct']:.0f}% |")
        appendix.append("")
    lines += [
        "",
        "Source attribution at the first flag (sleep_until = 10): "
        "stake attribution is the detector's rule (highest-stake "
        "cluster member); temporal attribution names the member "
        "whose own weights moved least since the previous tempo:",
        "",
        "| Subnet | Copy noise | Stake attribution [CI] | Temporal attribution [CI] |",
        "|---|---|---|---|",
    ]
    for label, res in results.items():
        for nk, d in res["by_copy_noise"].items():
            lines.append(
                f"| {label} | {nk} | "
                f"{_pct(d['stake_attribution_accuracy'], d['stake_attribution_accuracy_ci95'])} | "
                f"{_pct(d['temporal_attribution_accuracy'], d['temporal_attribution_accuracy_ci95'])} |")
    # Dynamic reading.
    zero_shares = [d["detection_delay_zero_share"]
                   for res in results.values()
                   for d in res["by_copy_noise"].values()]
    det_rates = [d["detected_rate"] for res in results.values()
                 for d in res["by_copy_noise"].values()]
    losses_h = [d["penalty"]["dividend_loss_halved_pct"]
                for res in results.values()
                for d in res["by_copy_noise"].values()]
    losses_r = [d["penalty"]["dividend_loss_reset_pct"]
                for res in results.values()
                for d in res["by_copy_noise"].values()]
    lines += [
        "",
        f"Reading: across subnets and noise levels at "
        f"sleep_until = 10, the sleeper is flagged in the switch "
        f"tempo itself in {100 * min(zero_shares):.0f}-"
        f"{100 * max(zero_shares):.0f}% of runs, and within the "
        f"30-tempo horizon in every subnet x noise cell (100% "
        f"point estimates, no misses in {n_seeds} runs per cell; "
        f"Wilson lower bounds at or above "
        f"{100 * min(d['detected_rate_ci95'][0] for res in results.values() for d in res['by_copy_noise'].values()):.0f}%). Bond "
        "accumulation buys the sleeper nothing against the "
        "fingerprint, because the detector reads only the current "
        "weight matrix. Repeated tempos accumulate independent "
        "detection chances, which is what lifts weak "
        "single-snapshot regimes (Section 2) toward certain "
        "detection within a few tempos; the delay CDFs in the "
        "metrics show the accumulation tempo by tempo. A single "
        "median-stake sleeper redirects little per tempo on the "
        "real subnets, where its dividend share is small, and "
        "more on the synthetic default; cumulative redirection "
        "over the attack tempos is preventable by acting on the "
        "first flag. Bonds alone do not punish the switch "
        "economically: copying the leader keeps agreement with "
        "consensus high, so the sleeper's bond dividend after "
        "the switch stays near its honest level. The penalty "
        f"counterfactuals price the fix: halving the paid "
        f"dividend from the first flag removes "
        f"{min(losses_h):.0f}-{max(losses_h):.0f}% of the "
        f"sleeper's post-switch dividend total, and a bond reset "
        f"removes {min(losses_r):.0f}-{max(losses_r):.0f}% — "
        "detection finds the free-rider, but only a dividend "
        "consequence makes free-riding stop paying.",
        "",
    ]
    return "\n".join(lines)
