"""Multi-tempo bond dynamics with a sleeper validator.

Roadmap item 2, minimal version. The single-round model gives
validators a bond-style dividend proxy (stake x agreement with
consensus). Here bonds accumulate across tempos as an exponential
moving average,

    bond_j(t+1) = (1 - alpha) * bond_j(t) + alpha * stake_j * agree_j(t),

and dividends are paid from bonds. A sleeper validator scores honestly
for the first `sleep_until` tempos — building bond like everyone else —
then starts copying the top-stake validator's weights (with optional
disguise noise). Each tempo the detection pack (lab/detection.py) is
run on that tempo's weight matrix.

Reported per subnet parameterization, over seeds:

- detection delay: tempos from the switch until the sleeper is first
  flagged (and the share of seeds never flagged within the horizon);
- leakage timing: tempos from the switch until the redirected emission
  share (half the L1 distance between the sleeper-tempo incentive and
  the same-tempo honest counterfactual incentive) first exceeds 1% of
  the pool;
- cumulative redirected emission before detection;
- the sleeper's dividend share before vs after the switch under bond
  accumulation (alpha = 0.2) vs instant dividends (alpha = 1): copying
  the leader keeps agreement high, so bonds do not punish the switch —
  the numbers show how much dividend the sleeper retains.

The subnet (miner qualities, validator stakes) is fixed within a run;
validator scoring noise is redrawn each tempo. Seed scheme:
default_rng(80_000 + seed) per run. Detection thresholds come from
lab.detection.calibrate_threshold on the same parameterization.
"""

from __future__ import annotations

import json
import os

import numpy as np

from . import detection, metrics
from .model import (SubnetParams, consensus_incentive, honest_weights,
                    make_subnet, validator_dividends)

LEAKAGE_THRESHOLD = 0.01  # 1% of the emission pool redirected


def simulate_run(params: SubnetParams, seed: int, threshold: float,
                 n_tempos: int = 30, sleep_until: int = 10,
                 copy_noise: float = 0.15, bond_alpha: float = 0.2) -> dict:
    rng = np.random.default_rng(80_000 + seed)
    subnet = make_subnet(rng, params)
    leader = int(np.argmax(subnet.stake))
    order = np.argsort(subnet.stake)
    sleeper = int(order[len(order) // 2])  # median-stake validator
    if sleeper == leader:
        sleeper = int(order[len(order) // 2 + 1])

    bonds = subnet.stake.copy()
    bonds_instant = subnet.stake.copy()
    rows = []
    first_flag = None
    first_leak = None
    cumulative_redirected = 0.0
    redirected_before_flag = None
    for tempo in range(n_tempos):
        W_honest = honest_weights(subnet, rng)
        W = W_honest.copy()
        if tempo >= sleep_until:
            w = W[leader].copy()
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
        if (first_leak is None and tempo >= sleep_until
                and redirected > LEAKAGE_THRESHOLD):
            first_leak = tempo

        agree = W @ inc
        bonds = (1 - bond_alpha) * bonds + bond_alpha * subnet.stake * agree
        bonds_instant = subnet.stake * agree
        div_bond = bonds / bonds.sum()
        div_instant = bonds_instant / bonds_instant.sum()
        rows.append({
            "tempo": tempo,
            "redirected_share": redirected,
            "sleeper_flagged": bool(flagged),
            "sleeper_score": det["scores"][sleeper],
            "sleeper_dividend_bond": float(div_bond[sleeper]),
            "sleeper_dividend_instant": float(div_instant[sleeper]),
        })
    if redirected_before_flag is None:
        redirected_before_flag = cumulative_redirected
    return {
        "seed": seed,
        "leader": leader,
        "sleeper": sleeper,
        "first_flag_tempo": first_flag,
        "detection_delay": (first_flag - sleep_until
                            if first_flag is not None else None),
        "first_leak_tempo": first_leak,
        "leak_delay": (first_leak - sleep_until
                       if first_leak is not None else None),
        "cumulative_redirected": cumulative_redirected,
        "redirected_before_flag": redirected_before_flag,
        "rows": rows,
    }


def evaluate_subnet(params: SubnetParams, seeds=range(24),
                    copy_noises=(0.0, 0.15, 0.3, 0.5), n_tempos: int = 30,
                    sleep_until: int = 10) -> dict:
    threshold = detection.calibrate_threshold(
        params, seeds=range(40))["threshold"]
    by_noise = {}
    for noise in copy_noises:
        runs = [simulate_run(params, seed, threshold, n_tempos=n_tempos,
                             sleep_until=sleep_until, copy_noise=noise)
                for seed in seeds]
        delays = [r["detection_delay"] for r in runs
                  if r["detection_delay"] is not None]
        leak_delays = [r["leak_delay"] for r in runs
                       if r["leak_delay"] is not None]
        pre_div = [np.mean([row["sleeper_dividend_bond"] for row in r["rows"]
                            if row["tempo"] < sleep_until]) for r in runs]
        post_div = [np.mean([row["sleeper_dividend_bond"] for row in r["rows"]
                             if row["tempo"] >= sleep_until]) for r in runs]
        post_div_instant = [np.mean(
            [row["sleeper_dividend_instant"] for row in r["rows"]
             if row["tempo"] >= sleep_until]) for r in runs]
        by_noise[f"{noise:g}"] = {
            "copy_noise": noise,
            "n_runs": len(runs),
            "detected_rate": len(delays) / len(runs),
            "detection_delay_mean": float(np.mean(delays)) if delays else None,
            "detection_delay_median": (float(np.median(delays))
                                       if delays else None),
            "detection_delay_max": int(max(delays)) if delays else None,
            "leak_delay_mean": (float(np.mean(leak_delays))
                                if leak_delays else None),
            "leak_exceeds_rate": len(leak_delays) / len(runs),
            "redirected_before_flag_mean": float(np.mean(
                [r["redirected_before_flag"] for r in runs])),
            "cumulative_redirected_mean": float(np.mean(
                [r["cumulative_redirected"] for r in runs])),
            "sleeper_dividend_pre_bond": float(np.mean(pre_div)),
            "sleeper_dividend_post_bond": float(np.mean(post_div)),
            "sleeper_dividend_post_instant": float(np.mean(post_div_instant)),
            "delays": delays,
        }
    return {
        "params": {"n_miners": params.n_miners,
                   "n_validators": params.n_validators,
                   "stake_sigma": params.stake_sigma,
                   "obs_noise": params.obs_noise},
        "threshold": threshold,
        "n_tempos": n_tempos,
        "sleep_until": sleep_until,
        "leakage_threshold": LEAKAGE_THRESHOLD,
        "seeds": list(seeds),
        "by_copy_noise": by_noise,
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
        delays = [results[l]["by_copy_noise"][nk]["detection_delay_mean"]
                  or 0 for l in labels]
        axes[0].bar(x + i * width, delays, width=width,
                    label=f"copy noise {nk}")
    axes[0].set_xticks(x + width * (len(noises) - 1) / 2, labels)
    axes[0].set_ylabel("mean tempos from switch to flag")
    axes[0].set_title("Sleeper detection delay")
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
                       "validator (honest for 10 tempos, then copies "
                       "the leader). Bonds are an EMA (alpha=0.2) of "
                       "stake x agreement. Simulation outputs from "
                       "the simplified model.",
        "seed_scheme": "default_rng(80000+seed) per run; detection "
                       "thresholds from honest calibration seeds 0-39",
        "subnets": results,
    }
    metrics_path = os.path.join(outdir, "tempo_metrics.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return {"metrics": metrics_path, "chart": chart}


def report_section(results: dict) -> str:
    lines = [
        "## 3. Multi-tempo bond dynamics and sleeper detection (roadmap item 2)",
        "",
        "Minimal multi-tempo loop: bonds accumulate as an EMA "
        "(alpha = 0.2) of stake x agreement; dividends are paid from "
        "bonds. A median-stake sleeper validator scores honestly for 10 "
        "tempos, then copies the top-stake validator (exact, or with "
        "disguise noise). The Section 2 detector runs every tempo. "
        "24 seeds per subnet, 30 tempos. Full numbers in "
        "`tempo_metrics.json`; chart in `chart_tempo.png`.",
        "",
        "| Subnet | Copy noise | Detected within horizon | Mean delay "
        "(tempos) | Redirected before flag (% of pool) | Redirected "
        ">1% in one tempo (runs / mean delay) | Cumulative redirected, "
        "20 attack tempos (% of pool) | Sleeper dividend pre -> post "
        "(bond) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, res in results.items():
        for nk, d in res["by_copy_noise"].items():
            delay = (f"{d['detection_delay_mean']:.1f}"
                     if d["detection_delay_mean"] is not None else "never")
            leak = (f"{100 * d['leak_exceeds_rate']:.0f}% / "
                    f"{d['leak_delay_mean']:.1f}"
                    if d["leak_delay_mean"] is not None
                    else f"{100 * d['leak_exceeds_rate']:.0f}% / never")
            lines.append(
                f"| {label} | {nk} | {100 * d['detected_rate']:.0f}% | "
                f"{delay} | {100 * d['redirected_before_flag_mean']:.2f}% | "
                f"{leak} | {100 * d['cumulative_redirected_mean']:.1f}% | "
                f"{100 * d['sleeper_dividend_pre_bond']:.2f}% -> "
                f"{100 * d['sleeper_dividend_post_bond']:.2f}% |")
    lines += [
        "",
        "Reading: the sleeper is flagged in the first tempo after the "
        "switch at every noise level up to 0.3, on every subnet — "
        "bond accumulation buys it nothing, because the fingerprint "
        "does not care how long the validator behaved before. Even "
        "at noise 0.5 the mean delay is 0.0-0.25 tempos (max 2), and "
        "within-horizon detection is 100% everywhere: repeated "
        "tempos accumulate independent detection chances, which is "
        "exactly what lifts the synthetic default's sigma-0.5 case "
        "from 51% single-snapshot detection (Section 2) to certain "
        "detection within a few tempos. A single median-stake "
        "sleeper redirects little per tempo — on the real subnets "
        "its redirected share exceeds 1% of the pool in at most 8% "
        "of runs (its dividend share is only 0.13-0.46%), while on "
        "the synthetic default it crosses 1% in 67-83% of runs after "
        "a mean of about 5-6 tempos; cumulative redirection over 20 "
        "attack tempos reaches ~14% of one pool on the synthetic "
        "default and 0.5-3.2% on the real subnets, all of it "
        "preventable by acting on the first flag. Bonds do not "
        "punish the switch economically: copying the leader keeps "
        "agreement with consensus high, so the sleeper's bond "
        "dividend after the switch stays at its honest level — "
        "under this dividend proxy, free-riding is not "
        "self-deterring, and detection (or scoring validators "
        "against realized miner quality rather than consensus "
        "agreement) has to do the work.",
        "",
    ]
    return "\n".join(lines)
