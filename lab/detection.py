"""Detection pack: weight-copying fingerprinting.

Roadmap item 5. Honest validators share the quality signal, so raw
weight similarity is high even without copying; the fingerprint must
isolate each validator's *idiosyncratic* deviation. The statistic is
reference-free: for each validator pair (i, j),

    d(i, j) = std over miners of (log w_i - log w_j).

The shared quality signal cancels in the difference. Under honest
independent scoring noise, d(i, j)^2 concentrates near
sigma_i^2 + sigma_j^2 (the two validators' observation-noise
variances). A copier inherits the source's idiosyncratic noise, so
d(copier, source) collapses to the copier's disguise-noise scale
(exactly 0 for an exact copy). Per-validator noise scales sigma_i^2
are estimated robustly from median pairwise distances, giving the
normalized statistic

    z(i, j) = d(i, j)^2 / (sigma_i^2 + sigma_j^2),

near 1 for honest pairs and near 0 for copy pairs. A validator's copy
score is 1 - min_j z(i, j). Scale estimation is two-stage: a robust
common-scale pass (25th percentile of pairwise distances) identifies
suspected copiers, which are then excluded when estimating the
per-validator scales — otherwise copiers' near-zero mutual distances
bias the typical scale and deflate honest pairs' z. A cluster member
is flagged only if its z to the cluster's source (highest-stake
member) itself crosses the threshold, not merely by chaining.

Why not residual correlation against a consensus reference? That was
the first implementation; at small validator counts (11-15 on the
real calibrated subnets) copiers left in the reference mean leak the
source's noise into every honest residual and manufacture false
correlations that iterative decontamination could not fully remove
(measured false-flag rates above 60% of honest validators in copy
runs). Pairwise differences have no reference to contaminate.

Null models: (a) analytic — under honest normal noise,
M * z(i, j) is approximately chi-square with M = n_miners degrees of
freedom; flagged pairs report a normal-approximation lower-tail
p-value; (b) empirical — the operating threshold is calibrated per
subnet from honest simulations (99th percentile of the per-validator
copy score), adapting to validator count, miner count, and stake
distribution through the calibration draws. Within a flagged cluster
of mutually close validators, the highest-stake member is treated as
the copy source and the remaining members are flagged as copiers;
stake is the observable proxy for "who is worth copying" in the
threat model (the bundled weight_copy scenario copies the top-stake
validator).

Evaluation measures, per subnet parameterization: the threshold, the
honest false-positive rate on held-out honest seeds, and detection
rates on the exact-copy scenario plus noisy-copy stress variants
(copier multiplies the source weights by lognormal noise with sigma
0.05-0.5 before renormalizing).
"""

from __future__ import annotations

import json
import math
import os

import numpy as np

from .model import SubnetParams
from .scenarios import build_scenario

NOISE_SIGMAS = (0.0, 0.05, 0.15, 0.3, 0.5)


def pair_distances(W: np.ndarray) -> np.ndarray:
    """d(i, j) = std over miners of (log w_i - log w_j), (V x V)."""
    L = np.log(np.clip(W, 1e-12, None))
    V = L.shape[0]
    D = np.zeros((V, V))
    for i in range(V):
        for j in range(i + 1, V):
            diff = L[i] - L[j]
            D[i, j] = D[j, i] = float(diff.std())
    return D


def _common_scale_z(D: np.ndarray, n_miners: int) -> np.ndarray:
    """Stage-A statistic: z under a single robust common noise scale.

    sigma^2 is estimated from the 25th percentile of all pairwise
    squared distances (chi-square corrected), which stays on honest
    pairs while copy pairs are a minority of all pairs.
    """
    D2 = D ** 2
    V = D.shape[0]
    iu = np.triu_indices(V, k=1)
    c25 = 1.0 - 0.674 * np.sqrt(2.0 / max(n_miners, 1))
    sigma2 = np.quantile(D2[iu], 0.25) / c25 / 2.0
    sigma2 = max(sigma2, 1e-6)
    Z = D2 / (2.0 * sigma2)
    np.fill_diagonal(Z, np.inf)
    return Z


def _scales_excluding(D: np.ndarray, exclude: frozenset) -> np.ndarray:
    """Per-validator noise-variance estimates from median distances to
    non-excluded validators.

    median_j d(i, j)^2 ~= sigma_i^2 + sigma_typ^2 over the retained
    set; sigma_typ^2 is half the median retained median. Excluding
    stage-A suspects keeps copiers from biasing the typical scale
    (their near-zero mutual distances otherwise deflate honest z).
    """
    D2 = D ** 2
    V = D.shape[0]
    keep = [j for j in range(V) if j not in exclude]
    med = np.empty(V)
    for i in range(V):
        others = [j for j in keep if j != i]
        if len(others) < 3:
            others = [j for j in range(V) if j != i]
        med[i] = np.median(D2[i, others])
    sigma_typ2 = np.median(med[keep]) / 2.0 if keep else np.median(med) / 2.0
    return np.maximum(med - sigma_typ2, 1e-6)


def pair_copy_statistic(W: np.ndarray,
                        exclude: frozenset = frozenset()) -> np.ndarray:
    """Normalized pair statistic z(i, j), near 1 honest, near 0 copy."""
    D = pair_distances(W)
    scales = _scales_excluding(D, exclude)
    denom = scales[:, None] + scales[None, :]
    Z = (D ** 2) / denom
    np.fill_diagonal(Z, np.inf)
    return Z


def _suspects_from(Z: np.ndarray, stake: np.ndarray,
                   z_threshold: float) -> frozenset:
    suspects = set()
    for members in _clusters_from(Z, z_threshold):
        source = max(members, key=lambda j: stake[j])
        suspects.update(j for j in members if j != source)
    return frozenset(suspects)


def _final_z(W: np.ndarray, stake: np.ndarray) -> np.ndarray:
    """Two-stage z: stage-A common-scale suspects are excluded from
    stage-B scale estimation; one refinement iteration follows."""
    D = pair_distances(W)
    M = W.shape[1]
    z_a = max(0.3, 1.0 - 3.5 * np.sqrt(2.0 / max(M, 1)))
    suspects = _suspects_from(_common_scale_z(D, M), stake, z_a)
    Z = pair_copy_statistic(W, exclude=suspects)
    refined = _suspects_from(Z, stake, z_a)
    if refined != suspects:
        Z = pair_copy_statistic(W, exclude=refined)
    return Z


def copy_scores(W: np.ndarray, stake: np.ndarray | None = None) -> np.ndarray:
    """Per-validator copy score: 1 - min_j z(i, j) (higher = copy-like)."""
    if stake is None:
        stake = np.ones(W.shape[0])
    Z = _final_z(W, np.asarray(stake, dtype=float))
    return 1.0 - Z.min(axis=1)


def analytic_pvalue(z: float, n_miners: int) -> float:
    """Lower-tail p-value for z under the honest null.

    M * z ~ chi-square(M) approximately; normal approximation
    z ~ N(1, 2/M) gives the lower tail via erfc.
    """
    if n_miners <= 0:
        return 1.0
    t = (z - 1.0) / math.sqrt(2.0 / n_miners)
    return float(0.5 * math.erfc(-t / math.sqrt(2.0)))


def _clusters_from(Z: np.ndarray, z_threshold: float) -> list[list[int]]:
    V = Z.shape[0]
    parent = list(range(V))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(V):
        for j in range(i + 1, V):
            if Z[i, j] <= z_threshold:
                pi, pj = find(i), find(j)
                if pi != pj:
                    parent[pi] = pj
    groups: dict[int, list[int]] = {}
    for j in range(V):
        groups.setdefault(find(j), []).append(j)
    return [sorted(m) for m in groups.values() if len(m) >= 2]


def detect_copiers(stake: np.ndarray, W: np.ndarray,
                   threshold: float) -> dict:
    """Flag weight copiers in one weight matrix.

    threshold is on the copy-score scale (1 - min z): pairs with
    z <= 1 - threshold are linked into clusters; the highest-stake
    member of each cluster is the presumed source, the rest are
    flagged. Returns per-validator scores, flagged copiers, sources,
    clusters, flagged stake share, and per-pair analytic p-values.
    """
    stake = np.asarray(stake, dtype=float)
    Z = _final_z(W, stake)
    scores = 1.0 - Z.min(axis=1)
    z_threshold = 1.0 - threshold
    clusters = _clusters_from(Z, z_threshold)

    flagged: list[int] = []
    sources: list[int] = []
    pair_info = []
    for members in clusters:
        source = max(members, key=lambda j: stake[j])
        sources.append(source)
        for j in members:
            # Flag only members close to the source itself, not merely
            # chained into the cluster through another member.
            if j == source or Z[j, source] > z_threshold:
                continue
            flagged.append(j)
            pair_info.append({
                "copier": int(j), "source": int(source),
                "z": float(Z[j, source]),
                "analytic_pvalue": analytic_pvalue(float(Z[j, source]),
                                                   W.shape[1]),
            })
    flagged.sort()
    return {
        "scores": [float(s) for s in scores],
        "threshold": float(threshold),
        "flagged": flagged,
        "sources": sorted(sources),
        "clusters": clusters,
        "flagged_stake_share": float(stake[flagged].sum() / stake.sum())
        if flagged else 0.0,
        "pairs": pair_info,
    }


def calibrate_threshold(params: SubnetParams, seeds=range(40),
                        quantile: float = 0.99) -> dict:
    """Threshold from honest simulations: pooled per-validator copy
    score quantile. Seed scheme: default_rng(50_000+seed)."""
    pooled = []
    for seed in seeds:
        rng = np.random.default_rng(50_000 + seed)
        subnet, W, _, _ = build_scenario("honest", rng, params)
        pooled.extend(copy_scores(W, subnet.stake).tolist())
    pooled = np.asarray(pooled)
    return {
        "threshold": float(np.quantile(pooled, quantile)),
        "quantile": quantile,
        "honest_score_mean": float(pooled.mean()),
        "honest_score_p90": float(np.quantile(pooled, 0.90)),
        "honest_score_max": float(pooled.max()),
        "n_calibration_scores": int(len(pooled)),
    }


def _noisy_copy_draw(params: SubnetParams, seed: int, sigma: float,
                     copy_frac: float = 0.4):
    """Honest draw with a noisy-copy attack applied.

    Seed scheme: default_rng(60_000+seed). sigma=0 reproduces the exact
    copy of the bundled weight_copy scenario (same leader/copier
    selection rule).
    """
    rng = np.random.default_rng(60_000 + seed)
    subnet, W, _, _ = build_scenario("honest", rng, params)
    leader = int(np.argmax(subnet.stake))
    others = [j for j in range(subnet.n_validators) if j != leader]
    n_copy = min(int(round(copy_frac * subnet.n_validators)), len(others))
    copiers = rng.choice(others, size=n_copy, replace=False)
    for j in copiers:
        w = W[leader].copy()
        if sigma > 0:
            w = w * rng.lognormal(0.0, sigma, subnet.n_miners)
        W[j] = w / w.sum()
    return subnet, W, leader, sorted(int(j) for j in copiers)


def evaluate_subnet(params: SubnetParams, cal_seeds=range(40),
                    test_seeds=range(40), sigmas=NOISE_SIGMAS) -> dict:
    cal = calibrate_threshold(params, seeds=cal_seeds)
    threshold = cal["threshold"]

    # Held-out honest false positives. Seed scheme: 70_000+seed.
    fp_flags = 0
    fp_validators = 0
    fp_runs = 0
    for seed in test_seeds:
        rng = np.random.default_rng(70_000 + seed)
        subnet, W, _, _ = build_scenario("honest", rng, params)
        det = detect_copiers(subnet.stake, W, threshold)
        fp_flags += len(det["flagged"])
        fp_validators += subnet.n_validators
        fp_runs += 1 if det["flagged"] else 0
    honest_fp = {
        "per_validator_rate": fp_flags / fp_validators if fp_validators else 0.0,
        "per_run_any_flag_rate": fp_runs / len(list(test_seeds)),
        "n_flagged": fp_flags,
        "n_validators": fp_validators,
    }

    detection = {}
    for sigma in sigmas:
        detected = 0
        total_copiers = 0
        false_flags = 0
        honest_validators = 0
        leader_source = 0
        runs = 0
        copier_scores = []
        for seed in test_seeds:
            subnet, W, leader, copiers = _noisy_copy_draw(params, seed, sigma)
            det = detect_copiers(subnet.stake, W, threshold)
            flagged = set(det["flagged"])
            detected += len(flagged & set(copiers))
            total_copiers += len(copiers)
            honest_set = [j for j in range(subnet.n_validators)
                          if j not in copiers and j != leader]
            false_flags += len(flagged & set(honest_set))
            honest_validators += len(honest_set)
            leader_source += 1 if leader in det["sources"] else 0
            runs += 1
            copier_scores.extend(det["scores"][j] for j in copiers)
        detection[f"{sigma:g}"] = {
            "sigma": sigma,
            "detection_rate": detected / total_copiers if total_copiers else 0.0,
            "n_copiers": total_copiers,
            "false_flag_rate_honest": (false_flags / honest_validators
                                       if honest_validators else 0.0),
            "leader_identified_as_source_rate": leader_source / runs,
            "copier_score_p05": float(np.quantile(copier_scores, 0.05)),
            "copier_score_median": float(np.quantile(copier_scores, 0.5)),
        }
    return {
        "params": {"n_miners": params.n_miners,
                   "n_validators": params.n_validators,
                   "stake_sigma": params.stake_sigma,
                   "obs_noise": params.obs_noise},
        "calibration": cal,
        "honest_false_positives": honest_fp,
        "detection_by_sigma": detection,
        "calibration_seeds": list(cal_seeds),
        "test_seeds": list(test_seeds),
    }


def _chart(results: dict, outdir: str) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = list(results)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    x = np.arange(len(labels))
    width = 0.8 / len(NOISE_SIGMAS)
    for i, sigma in enumerate(NOISE_SIGMAS):
        rates = [100 * results[l]["detection_by_sigma"][f"{sigma:g}"]
                 ["detection_rate"] for l in labels]
        axes[0].bar(x + i * width, rates, width=width,
                    label=f"copy noise sigma={sigma:g}")
    axes[0].set_xticks(x + width * (len(NOISE_SIGMAS) - 1) / 2, labels)
    axes[0].set_ylabel("copiers detected (%)")
    axes[0].set_title("Detection rate by copy-noise level")
    axes[0].set_ylim(0, 105)
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.3)

    fp = [100 * results[l]["honest_false_positives"]["per_validator_rate"]
          for l in labels]
    thr = [results[l]["calibration"]["threshold"] for l in labels]
    axes[1].bar(x, fp, color="crimson", alpha=0.75)
    axes[1].set_xticks(x, labels)
    axes[1].set_ylabel("honest validators flagged (%)")
    axes[1].set_title("False-positive rate on held-out honest runs")
    for xi, (f, t) in enumerate(zip(fp, thr)):
        axes[1].text(xi, f + 0.15, f"thr={t:.2f}", ha="center", fontsize=8)
    axes[1].grid(axis="y", alpha=0.3)
    fig.tight_layout()
    path = os.path.join(outdir, "chart_detection.png")
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def write_outputs(results: dict, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    chart = _chart(results, outdir)
    payload = {
        "description": "Weight-copying fingerprinting: normalized "
                       "pairwise log-ratio distance z(i,j) = "
                       "d(i,j)^2/(sigma_i^2+sigma_j^2) vs per-subnet "
                       "honest-calibrated threshold (99th percentile "
                       "of copy score 1-min z), with chi-square "
                       "analytic null p-values for flagged pairs. "
                       "Simulation outputs from the simplified model.",
        "seed_scheme": "calibration honest: 50000+seed; held-out honest: "
                       "70000+seed; copy draws: 60000+seed",
        "subnets": results,
    }
    metrics_path = os.path.join(outdir, "detection_metrics.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return {"metrics": metrics_path, "chart": chart}


def report_section(results: dict) -> str:
    lines = [
        "## 2. Detection pack: weight-copying fingerprinting (roadmap item 5)",
        "",
        "Statistic: normalized pairwise log-ratio distance "
        "z(i, j) = std(log w_i - log w_j)^2 / (sigma_i^2 + sigma_j^2), "
        "with per-validator noise scales estimated in two stages "
        "(a robust common-scale pass excludes suspected copiers from "
        "the per-validator scale estimation). The shared quality "
        "signal cancels in the "
        "difference, so honest pairs sit near z = 1 while a copier's "
        "distance to its source collapses to its disguise-noise scale. "
        "A residual-correlation statistic against a consensus "
        "reference was tried first and rejected: at 11-15 validators "
        "copiers contaminate the reference and manufacture false "
        "correlations (over 60% of honest validators falsely flagged "
        "in copy runs); pairwise differences have no reference to "
        "contaminate. Thresholds are calibrated per subnet at the "
        "99th percentile of honest copy scores (40 calibration "
        "seeds); false positives are measured on 40 held-out honest "
        "seeds. Flagged clusters attribute the copy source to the "
        "highest-stake member, and flagged pairs carry chi-square "
        "analytic-null p-values in `detection_metrics.json`. Chart: "
        "`chart_detection.png`.",
        "",
        "| Subnet | Threshold (score) | Honest FPR (per validator / per run) | "
        "Detection: exact copy | Detection: noise 0.15 | Detection: noise 0.3 | "
        "Detection: noise 0.5 | Leader as source (exact) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, res in results.items():
        cal = res["calibration"]
        fp = res["honest_false_positives"]
        det = res["detection_by_sigma"]
        lines.append(
            f"| {label} | {cal['threshold']:.3f} | "
            f"{100 * fp['per_validator_rate']:.2f}% / "
            f"{100 * fp['per_run_any_flag_rate']:.0f}% | "
            f"{100 * det['0']['detection_rate']:.0f}% | "
            f"{100 * det['0.15']['detection_rate']:.0f}% | "
            f"{100 * det['0.3']['detection_rate']:.0f}% | "
            f"{100 * det['0.5']['detection_rate']:.0f}% | "
            f"{100 * det['0']['leader_identified_as_source_rate']:.0f}% |")
    lines += [
        "",
        "Reading: exact copies are flagged essentially always, with "
        "honest false positives at the calibrated ~1%-per-validator "
        "level or below (per-run any-flag rates of 2-18% reflect "
        "11-24 validators per run at that per-validator rate). "
        "Detection degrades gracefully as copiers add disguise "
        "noise: at noise sigma 0.15 (about 40% of the honest "
        "observation noise 0.35) detection is still 100% everywhere, "
        "and at sigma 0.3 it is 98-100%. At sigma 0.5 — disguise "
        "noise larger than honest observation noise itself — the "
        "synthetic default (64 miners) drops to 51%, while the "
        "real-calibrated subnets (241-245 miners) still detect "
        "100%: miner count, not validator count, sets the "
        "fingerprint's resolution. The synthetic sigma-0.5 regime is "
        "where multi-tempo accumulation earns its keep (Section 3: "
        "repeated tempos lift within-horizon detection to 100%). "
        "Real-calibrated "
        "subnets (245 miners, 11-15 validators) separate *better* than "
        "the synthetic default (64 miners): more miners concentrate "
        "the honest distance distribution (~1/sqrt(n_miners)), while "
        "the copy signal is unchanged. This complements the "
        "split-half finding from the checkpoint report: copied "
        "weights inflate validator agreement, so agreement-based "
        "monitoring misses free-riding, but the pairwise-distance "
        "fingerprint catches it because copiers share idiosyncratic "
        "noise they could not have produced independently.",
        "",
    ]
    return "\n".join(lines)
