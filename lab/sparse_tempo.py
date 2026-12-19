"""Sparse-regime multi-tempo evidence accumulation.

Closes the gap between Section 2 and Section 3. Section 2 measures
single-snapshot fingerprinting under top-16 sparsity and finds the
noisy-copy operating limit (sigma-0.3 TPR in the teens); Section 3
measures multi-tempo sleeper detection, but only on dense weights.
The claim that repeated tempos compensate for weak single snapshots
was therefore unmeasured exactly where it is needed. This module
measures it directly: the Section 3 sleeper (median-stake validator,
honest for 10 tempos, then copying the leader) under top-16 sparse
weights, with two score-only detection rules compared head to head:

- per-tempo rule: flag validator j at tempo t when its Section 2
  copy score exceeds the sparse-calibrated threshold thr_p (99th
  percentile of honest copy scores, from
  detection.calibrate_threshold with sparse_top_k=16);
- accumulation rule: flag when A_j(t), the sum of the last
  `window` copy scores, exceeds thr_a (99th percentile of honest A
  values pooled over calibration runs, validators, and scored
  tempos, with a seed-cluster bootstrap CI).

Both rules are score thresholds, so the comparison isolates the
value of accumulating evidence across tempos from the cluster/source
attribution step (which Section 2 already measures). Both are
scored only from t >= window - 1 (the accumulation rule needs its
warm-up; the sleeper switches at t = 10, so the warm-up costs it
nothing). The window (5) is fixed a priori at one quarter of the 20
attack tempos; no window is selected on the evaluation data.

Seed schemes (all disjoint): sleeper runs 85000+seed, accumulation
calibration honest runs 86000+seed, honest holdout runs
87000+seed; thr_p calibration reuses detection's 50000+seed scheme
inside calibrate_threshold. Reported per subnet: honest holdout
ever-flagged (per validator) and any-flag (per run) rates for both
rules with Wilson CIs, and per disguise-noise sigma the sleeper's
within-horizon detection rate [CI], median/p95 detection delay
among detected runs, and the delay CDF.
"""

from __future__ import annotations

import json
import os

import numpy as np

from . import detection, stats
from .model import SubnetParams, honest_weights, make_subnet

SLEEPER_SEED_BASE = 85_000
ACCUM_CAL_SEED_BASE = 86_000
HONEST_HOLDOUT_SEED_BASE = 87_000
CDF_DELAYS = (0, 1, 2, 3, 5, 10)


def window_sums(scores: np.ndarray, window: int = 5) -> np.ndarray:
    """Trailing window sums of a (T x V) score matrix.

    Row t (for t >= window - 1) is sum(scores[t-window+1:t+1]);
    warm-up rows t < window - 1 are NaN so no rule can fire on a
    partial window.
    """
    scores = np.asarray(scores, dtype=float)
    if window < 1:
        raise ValueError("window must be >= 1")
    out = np.full(scores.shape, np.nan)
    if scores.shape[0] >= window:
        csum = np.vstack([np.zeros((1, scores.shape[1])),
                          np.cumsum(scores, axis=0)])
        out[window - 1:] = csum[window:] - csum[:-window]
    return out


def simulate_sparse_run(params: SubnetParams, seed: int, seed_base: int,
                        top_k: int = 16, n_tempos: int = 30,
                        sleep_until: int = 10, copy_noise: float = 0.3,
                        switch: bool = True) -> dict:
    """One sparse multi-tempo run; returns the (T x V) score matrix.

    The subnet is drawn once (default_rng(seed_base + seed)) and
    held fixed; validator scoring noise is redrawn each tempo.
    Leader/sleeper selection mirrors lab.tempo.simulate_run: the
    leader is the top-stake validator, the sleeper the median-stake
    validator. Each tempo's honest weights are sparsified to top-k
    before scoring. From sleep_until on (when switch is True) the
    sleeper copies the leader's sparse row, with disguise noise
    multiplied only on the copied support (the sparse semantics of
    detection._noisy_copy_draw), then renormalizes. Scores are
    detection.copy_scores(W, stake): per-validator
    -log10(min pair p-value), shape (V,) per tempo.
    """
    rng = np.random.default_rng(seed_base + seed)
    subnet = make_subnet(rng, params)
    order = np.argsort(subnet.stake)
    leader = int(np.argmax(subnet.stake))
    sleeper = int(order[len(order) // 2])  # median-stake validator
    if sleeper == leader:
        sleeper = int(order[len(order) // 2 + 1])

    scores = np.empty((n_tempos, subnet.n_validators))
    for tempo in range(n_tempos):
        W = detection._sparsify(honest_weights(subnet, rng), top_k).copy()
        if switch and tempo >= sleep_until:
            w = W[leader].copy()
            if copy_noise > 0:
                support = w > 0
                w[support] = w[support] * rng.lognormal(
                    0.0, copy_noise, int(support.sum()))
            W[sleeper] = w / w.sum()
        scores[tempo] = detection.copy_scores(W, subnet.stake)
    return {
        "seed": int(seed),
        "seed_base": int(seed_base),
        "scores": scores,
        "sleeper": sleeper,
        "leader": leader,
        "n_validators": int(subnet.n_validators),
        "n_miners": int(subnet.n_miners),
    }


def _rule_flags(scores: np.ndarray, thr_p: float, thr_a: float,
                window: int) -> tuple[np.ndarray, np.ndarray]:
    """(per-tempo flags, accumulation flags), both (T x V) bool.

    Both rules are scored only at t >= window - 1; earlier rows are
    False for both, so neither rule gets a head start.
    """
    scores = np.asarray(scores, dtype=float)
    accum = window_sums(scores, window)
    per_tempo = scores > thr_p
    accum_flags = accum > thr_a  # NaN warm-up rows compare False
    per_tempo[:window - 1] = False
    return per_tempo, accum_flags


def _first_flag_tempo(flags_1d: np.ndarray, start_t: int) -> int | None:
    hits = np.flatnonzero(flags_1d[start_t:])
    return int(start_t + hits[0]) if len(hits) else None


def _honest_aggregate(flag_matrices: list[np.ndarray]) -> dict:
    """Ever-flagged (per validator) and any-flag (per run) rates."""
    ever_k = ever_n = 0
    any_k = 0
    for flags in flag_matrices:
        ever = flags.any(axis=0)
        ever_k += int(ever.sum())
        ever_n += int(len(ever))
        any_k += 1 if ever.any() else 0
    n_runs = len(flag_matrices)
    ever_rate = stats.rate_with_ci(ever_k, ever_n)
    any_rate = stats.rate_with_ci(any_k, n_runs)
    return {
        "ever_flagged_rate": ever_rate["rate"],
        "ever_flagged_rate_ci95": ever_rate["ci95"],
        "ever_flagged_k": ever_rate["k"],
        "ever_flagged_n": ever_rate["n"],
        "any_flag_rate": any_rate["rate"],
        "any_flag_rate_ci95": any_rate["ci95"],
        "any_flag_k": any_rate["k"],
        "any_flag_n": any_rate["n"],
        "n_runs": n_runs,
    }


def _sleeper_aggregate(delays: list) -> dict:
    """Detection rate, delay quantiles, and delay CDF for one rule."""
    detected = [d for d in delays if d is not None]
    n = len(delays)
    rate = stats.rate_with_ci(len(detected), n)
    cdf = {str(d): float(np.mean([1.0 if (x is not None and x <= d)
                                   else 0.0 for x in delays]))
           if n else 0.0 for d in CDF_DELAYS}
    return {
        "detected_rate": rate["rate"],
        "detected_rate_ci95": rate["ci95"],
        "detected_k": rate["k"],
        "detected_n": rate["n"],
        "n_runs": n,
        "detection_delay_median": (float(np.median(detected))
                                   if detected else None),
        "detection_delay_p95": (float(np.quantile(detected, 0.95))
                                if detected else None),
        "detection_delay_cdf": cdf,
        "delays": [int(d) if d is not None else None for d in delays],
        "detected_delays": [int(d) for d in detected],
    }


def evaluate_subnet(params: SubnetParams, top_k: int = 16, window: int = 5,
                    cal_seeds=range(100), eval_seeds=range(50),
                    sigmas=(0.3, 0.5), n_tempos: int = 30,
                    sleep_until: int = 10) -> dict:
    cal_seeds = list(cal_seeds)
    eval_seeds = list(eval_seeds)
    start_t = max(sleep_until, window - 1)

    # Per-tempo threshold: sparse honest calibration (50000+seed
    # inside detection.calibrate_threshold).
    cal_p = detection.calibrate_threshold(params, seeds=cal_seeds,
                                          sparse_top_k=top_k)
    thr_p = float(cal_p["threshold"])

    # Accumulation threshold: honest A values pooled over
    # calibration runs (86000+seed, switch off).
    per_seed_a = []
    for seed in cal_seeds:
        run = simulate_sparse_run(params, seed, ACCUM_CAL_SEED_BASE,
                                  top_k=top_k, n_tempos=n_tempos,
                                  sleep_until=sleep_until, switch=False)
        a = window_sums(run["scores"], window)
        per_seed_a.append(a[window - 1:].ravel())
    pooled_a = (np.concatenate(per_seed_a) if per_seed_a
                else np.array([0.0]))
    thr_a = float(np.quantile(pooled_a, 0.99))
    thr_a_ci = stats.bootstrap_quantile_ci(per_seed_a, 0.99)

    # Honest holdout (87000+seed, switch off).
    per_flags, accum_flags = [], []
    for seed in eval_seeds:
        run = simulate_sparse_run(params, seed,
                                  HONEST_HOLDOUT_SEED_BASE,
                                  top_k=top_k, n_tempos=n_tempos,
                                  sleep_until=sleep_until, switch=False)
        p, a = _rule_flags(run["scores"], thr_p, thr_a, window)
        per_flags.append(p)
        accum_flags.append(a)
    honest = {
        "per_tempo": _honest_aggregate(per_flags),
        "accum": _honest_aggregate(accum_flags),
    }

    # Sleeper runs (85000+seed, switch on), per disguise sigma.
    by_sigma = {}
    for sigma in sigmas:
        per_delays, accum_delays = [], []
        for seed in eval_seeds:
            run = simulate_sparse_run(params, seed, SLEEPER_SEED_BASE,
                                      top_k=top_k, n_tempos=n_tempos,
                                      sleep_until=sleep_until,
                                      copy_noise=float(sigma), switch=True)
            p, a = _rule_flags(run["scores"], thr_p, thr_a, window)
            t_p = _first_flag_tempo(p[:, run["sleeper"]], start_t)
            t_a = _first_flag_tempo(a[:, run["sleeper"]], start_t)
            per_delays.append(t_p - sleep_until if t_p is not None else None)
            accum_delays.append(t_a - sleep_until
                                if t_a is not None else None)
        by_sigma[f"{sigma:g}"] = {
            "sigma": float(sigma),
            "per_tempo": _sleeper_aggregate(per_delays),
            "accum": _sleeper_aggregate(accum_delays),
        }

    return {
        "params": {"n_miners": params.n_miners,
                   "n_validators": params.n_validators,
                   "stake_sigma": params.stake_sigma,
                   "obs_noise": params.obs_noise},
        "top_k": top_k,
        "window": window,
        "n_tempos": n_tempos,
        "sleep_until": sleep_until,
        "threshold_per_tempo": thr_p,
        "threshold_per_tempo_ci95": cal_p["threshold_ci95"],
        "threshold_accum": thr_a,
        "threshold_accum_ci95": thr_a_ci,
        "per_tempo_calibration": {
            "quantile": cal_p["quantile"],
            "n_calibration_seeds": cal_p["n_calibration_seeds"],
            "n_calibration_scores": cal_p["n_calibration_scores"],
            "seed_scheme": "50000+seed (detection.calibrate_threshold)",
        },
        "accum_calibration": {
            "quantile": 0.99,
            "n_calibration_seeds": len(cal_seeds),
            "n_calibration_scores": int(len(pooled_a)),
            "seed_scheme": f"{ACCUM_CAL_SEED_BASE}+seed",
        },
        "seed_bases": {
            "sleeper": SLEEPER_SEED_BASE,
            "accum_calibration": ACCUM_CAL_SEED_BASE,
            "honest_holdout": HONEST_HOLDOUT_SEED_BASE,
        },
        "cal_seeds": cal_seeds,
        "eval_seeds": eval_seeds,
        "honest_holdout": honest,
        "by_sigma": by_sigma,
    }


def _chart(results: dict, outdir: str) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = list(results)
    ncols = min(2, len(labels))
    nrows = int(np.ceil(len(labels) / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(5.5 * ncols, 4.0 * nrows),
                             sharex=True, sharey=True, squeeze=False)
    for ax, label in zip(axes.ravel(), labels):
        res = results[label]
        max_delay = res["n_tempos"] - res["sleep_until"] - 1
        delays_x = np.arange(max_delay + 1)
        d = res["by_sigma"]["0.3"]
        for rule, name in (("per_tempo", "per-tempo rule"),
                           ("accum", f"accumulation (window={res['window']})")):
            delays = d[rule]["delays"]
            curve = [100 * float(np.mean([1.0 if (x is not None and x <= dd)
                                           else 0.0 for x in delays]))
                     for dd in delays_x]
            ax.plot(delays_x, curve, marker="o", ms=3, label=name)
        ax.set_title(label)
        ax.set_xlabel("detection delay (tempos after switch)")
        ax.set_ylabel("sleepers detected (%)")
        ax.set_ylim(0, 105)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    for ax in axes.ravel()[len(labels):]:
        ax.axis("off")
    fig.suptitle("Sparse (top-16) sleeper detection at sigma=0.3: "
                 "cumulative detection vs delay")
    fig.tight_layout()
    path = os.path.join(outdir, "chart_sparse_tempo.png")
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def write_outputs(results: dict, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    chart = _chart(results, outdir)
    payload = {
        "description": "Sparse-regime (top-16) multi-tempo evidence "
                       "accumulation: median-stake sleeper copies the "
                       "leader's sparse row from tempo 10 of 30; "
                       "per-tempo score rule vs trailing-window "
                       "score-sum rule, both thresholds at the 99th "
                       "percentile of honest scores (bootstrap CIs), "
                       "honest holdout ever/any-flag rates and "
                       "sleeper detection rates/delay CDFs with "
                       "Wilson CIs. Simulation outputs from the "
                       "simplified model.",
        "seed_scheme": "sleeper runs: 85000+seed; accumulation "
                       "calibration honest: 86000+seed; honest "
                       "holdout: 87000+seed; per-tempo threshold "
                       "calibration: 50000+seed via "
                       "detection.calibrate_threshold (all disjoint)",
        "subnets": results,
    }
    metrics_path = os.path.join(outdir, "sparse_tempo_metrics.json")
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


def _med_p95(d: dict) -> str:
    if d["detection_delay_median"] is None:
        return "never"
    return (f"{d['detection_delay_median']:.0f} "
            f"(p95 {d['detection_delay_p95']:.0f})")


def report_section(results: dict) -> str:
    first = next(iter(results.values()))
    window = first["window"]
    n_eval = len(first["eval_seeds"])
    n_cal = len(first["cal_seeds"])
    n_attack = first["n_tempos"] - first["sleep_until"]
    lines = [
        "## 4. Sparse regime over tempos: multi-tempo evidence "
        "accumulation (not single-snapshot detection)",
        "",
        "Section 2 measured single-snapshot fingerprinting under "
        "top-16 sparsity, where noisy copies are the operating "
        "limit; Section 3 measured multi-tempo sleeper detection "
        "only on dense weights. This section measures the "
        "compensating control directly, under the same top-16 "
        "sparsity. Two boundaries before the numbers: top-16 is "
        "a stress test chosen to expose the coordinate limit, "
        "not a recommended configuration; and every rate in "
        "this section is a within-horizon rate over repeated "
        "tempos — it does not revise Section 2's single-snapshot "
        "rates, and a cell that stays undetected is reported as "
        "unclosed (not flagged by the end of the 20-tempo "
        "attack horizon), with the horizon as its denominator. "
        "The Section 3 sleeper (median-stake validator, "
        f"honest for {first['sleep_until']} tempos, then copying "
        "the leader's sparse row, support included, with disguise "
        "noise on the support) is scored every tempo with the "
        "Section 2 copy score, and two score-only rules are "
        "compared. The per-tempo rule flags score > thr_p, the "
        "sparse-calibrated 99th-percentile honest threshold from "
        "Section 2's calibration. The accumulation rule flags "
        f"A_j(t) > thr_a, where A_j(t) sums the last {window} "
        "copy scores and thr_a is the 99th percentile of honest A "
        "values pooled over calibration runs, validators, and "
        f"scored tempos ({n_cal} calibration seeds, seed-cluster "
        "bootstrap CI in `sparse_tempo_metrics.json`). "
        f"The window {window} is one quarter of the {n_attack} "
        "attack tempos, fixed a priori; no window was selected on "
        "the evaluation data. Both rules are scored only from "
        f"t >= {window - 1} (the accumulation rule's warm-up; the "
        f"sleeper switches at t = {first['sleep_until']}, so the "
        "warm-up costs it nothing), and a detection counts only "
        "from the switch tempo on. Honest costs come from "
        f"{n_eval} disjoint held-out honest runs per subnet "
        "(seed bases 85000/86000/87000 for sleeper, accumulation "
        "calibration, and honest holdout; thr_p calibration uses "
        "Section 2's 50000 scheme — all disjoint). Because both "
        "rules are score thresholds without the cluster/source "
        "attribution step, their honest ever/any-flag rates price "
        "the screening signal itself over the full horizon; "
        "Section 2's attribution is what turns a flag into a "
        "named copier. Chart: `chart_sparse_tempo.png` "
        "(sigma 0.3 cumulative detection vs delay).",
        "",
        "| Subnet | Sigma | Per-tempo detected [CI] | Median (p95) delay | "
        "Accum detected [CI] | Median (p95) delay | Honest ever-flagged "
        "per-tempo / accum [CI] | Honest any-flag per-tempo / accum [CI] |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, res in results.items():
        h = res["honest_holdout"]
        ever = (f"{_pct(h['per_tempo']['ever_flagged_rate'], h['per_tempo']['ever_flagged_rate_ci95'])} / "
                f"{_pct(h['accum']['ever_flagged_rate'], h['accum']['ever_flagged_rate_ci95'])}")
        anyf = (f"{_pct(h['per_tempo']['any_flag_rate'], h['per_tempo']['any_flag_rate_ci95'])} / "
                f"{_pct(h['accum']['any_flag_rate'], h['accum']['any_flag_rate_ci95'])}")
        for sk, d in res["by_sigma"].items():
            lines.append(
                f"| {label} | {sk} | "
                f"{_pct(d['per_tempo']['detected_rate'], d['per_tempo']['detected_rate_ci95'])} | "
                f"{_med_p95(d['per_tempo'])} | "
                f"{_pct(d['accum']['detected_rate'], d['accum']['detected_rate_ci95'])} | "
                f"{_med_p95(d['accum'])} | {ever} | {anyf} |")
    # Dynamic reading from the computed numbers.
    deltas03 = {}
    deltas05 = {}
    med_diffs = {}
    for label, res in results.items():
        for sk, store in (("0.3", deltas03), ("0.5", deltas05)):
            if sk in res["by_sigma"]:
                d = res["by_sigma"][sk]
                store[label] = (d["accum"]["detected_rate"]
                                - d["per_tempo"]["detected_rate"])
        d03 = res["by_sigma"].get("0.3")
        if (d03 and d03["per_tempo"]["detection_delay_median"] is not None
                and d03["accum"]["detection_delay_median"] is not None):
            med_diffs[label] = (d03["accum"]["detection_delay_median"]
                                - d03["per_tempo"]["detection_delay_median"])
    ever_p = {l: r["honest_holdout"]["per_tempo"]["ever_flagged_rate"]
              for l, r in results.items()}
    ever_a = {l: r["honest_holdout"]["accum"]["ever_flagged_rate"]
              for l, r in results.items()}
    any_p = {l: r["honest_holdout"]["per_tempo"]["any_flag_rate"]
             for l, r in results.items()}
    any_a = {l: r["honest_holdout"]["accum"]["any_flag_rate"]
             for l, r in results.items()}
    per03 = {l: r["by_sigma"]["0.3"]["per_tempo"]["detected_rate"]
             for l, r in results.items() if "0.3" in r["by_sigma"]}

    def _delta_txt(deltas):
        return ", ".join(f"{100 * v:+.0f} pts on {l}"
                         for l, v in deltas.items())

    # Round deltas before branching: rates are k/n fractions and
    # 1.0 - 0.98 must not read as "above 0.02" on float dust.
    d03 = {l: round(v, 3) for l, v in deltas03.items()}
    if d03 and all(v > 0.02 for v in d03.values()):
        lift = ("accumulation lifts within-horizon detection at "
                f"sigma 0.3 on every subnet ({_delta_txt(deltas03)})")
    elif d03 and all(v < -0.02 for v in d03.values()):
        lift = ("accumulation does not help at sigma 0.3: it "
                f"detects fewer sleepers on every subnet "
                f"({_delta_txt(deltas03)})")
    elif d03 and all(abs(v) <= 0.02 for v in d03.values()):
        lift = ("accumulation adds little to within-horizon "
                "detection at sigma 0.3, because the per-tempo "
                "rule is already saturated there "
                f"({_delta_txt(deltas03)}; the horizon rate has "
                "no room left to move)")
    else:
        lift = ("accumulation's sigma-0.3 effect is mixed "
                f"({_delta_txt(deltas03)})")
    # Delay-tail comparison at sigma 0.3 (p95 among detected).
    p95_pairs = {}
    for label, res in results.items():
        d = res["by_sigma"].get("0.3")
        if (d and d["per_tempo"]["detection_delay_p95"] is not None
                and d["accum"]["detection_delay_p95"] is not None):
            p95_pairs[label] = (d["per_tempo"]["detection_delay_p95"],
                                d["accum"]["detection_delay_p95"])
    if p95_pairs and all(a < p for p, a in p95_pairs.values()):
        tail_sentence = (
            "Where accumulation earns its keep at sigma 0.3 is "
            "the delay tail: p95 delay falls on every subnet ("
            + ", ".join(f"{p:.0f} -> {a:.0f} on {l}"
                        for l, (p, a) in p95_pairs.items())
            + "), so the sleepers the per-tempo rule catches "
            "only late are caught within a few tempos once "
            "evidence is summed. ")
    elif p95_pairs:
        tail_sentence = (
            "P95 delay at sigma 0.3 moves from per-tempo to "
            "accumulation as "
            + ", ".join(f"{p:.0f} -> {a:.0f} on {l}"
                        for l, (p, a) in p95_pairs.items())
            + ". ")
    else:
        tail_sentence = ""
    # Sigma-0.5 no-rescue cases: accumulation delta ~0 while both
    # rules stay weak.
    no_rescue = []
    for label, res in results.items():
        d = res["by_sigma"].get("0.5")
        if d and abs(round(deltas05.get(label, 0.0), 3)) <= 0.02:
            no_rescue.append(
                f"{label} (both rules at "
                f"{100 * d['accum']['detected_rate']:.0f}%)")
    rescue_sentence = (
        f"Accumulation does not rescue {'; '.join(no_rescue)} at "
        "sigma 0.5: at that disguise level the sleeper's scores "
        "are not persistently elevated enough for a 5-tempo sum "
        "to separate, so neither repetition nor accumulation "
        "closes the single-snapshot deficit there — the sparse "
        "regime is narrowed by repetition, not solved, and this "
        "cell is the standing counterexample to any stronger "
        "claim. "
        if no_rescue else "")
    if med_diffs:
        med_txt = (", ".join(f"{v:+.0f} tempos on {l}"
                             for l, v in med_diffs.items()))
        med_sentence = (f"Median delay moves by {med_txt} "
                        "(accumulation minus per-tempo; the "
                        "accumulation window must first fill with "
                        "post-switch scores, so it cannot win the "
                        "earliest tempos, and its case rests on "
                        "horizon coverage and the delay tail). ")
    else:
        med_sentence = ""
    ever_delta = {l: round(ever_a[l] - ever_p[l], 3) for l in results}
    if all(v >= 0.02 for v in ever_delta.values()):
        cost_sentence = (
            "The honest cost of accumulation is real: ever-flagged "
            "rates rise on every subnet ("
            + ", ".join(f"{100 * ever_p[l]:.0f}% -> {100 * ever_a[l]:.0f}% on {l}"
                        for l in results)
            + "), so the detection gain is bought with more "
            "screening flags for the attribution step to clear. ")
    elif all(v <= -0.02 for v in ever_delta.values()):
        cost_sentence = (
            "Accumulation is also cheaper on honest runs: "
            "ever-flagged rates fall on every subnet ("
            + ", ".join(f"{100 * ever_p[l]:.0f}% -> {100 * ever_a[l]:.0f}% on {l}"
                        for l in results)
            + "), because a single unlucky tempo no longer "
            "suffices to flag. ")
    else:
        cost_sentence = (
            "Honest ever-flagged rates move from "
            + ", ".join(f"{100 * ever_p[l]:.0f}% -> {100 * ever_a[l]:.0f}% on {l}"
                        for l in results)
            + " (per-tempo -> accumulation), so the honest-cost "
            "comparison is subnet-specific rather than uniform. ")
    lines += [
        "",
        f"Reading: the per-tempo rule already detects "
        f"{100 * min(per03.values()):.0f}-{100 * max(per03.values()):.0f}% "
        f"of sigma-0.3 sleepers within the {n_attack}-tempo attack "
        "horizon under top-16 sparsity — repetition alone converts "
        "Section 2's weak single-snapshot rate into a strong "
        f"horizon rate, at {n_eval} runs per cell (CIs in the "
        f"table). Against that baseline, {lift}"
        + (f"; at sigma 0.5 the deltas are {_delta_txt(deltas05)}"
           if deltas05 else "")
        + f". {tail_sentence}{rescue_sentence}{med_sentence}"
        f"{cost_sentence}"
        f"Per-run any-flag rates over the horizon measure "
        f"{100 * min(any_p.values()):.0f}-{100 * max(any_p.values()):.0f}% "
        f"(per-tempo) and {100 * min(any_a.values()):.0f}-"
        f"{100 * max(any_a.values()):.0f}% (accumulation): with "
        "11-24 validators scored over 26 tempos, some honest "
        "validator crossing a 99th-percentile screening threshold "
        "is the norm, not an anomaly — which is why these rules "
        "are confirmation/screening stages feeding Section 2's "
        "source attribution, not standalone penalty triggers. "
        "The sparse-regime verdict is therefore measured, not "
        "asserted: single snapshots run out of coordinates at "
        "top-16 (Section 2), and the table above states exactly "
        "how much of that deficit repeated tempos recover, at "
        "what delay, and at what honest-flag cost.",
        "",
    ]
    return "\n".join(lines)
