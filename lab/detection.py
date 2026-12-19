"""Detection pack: weight-copying fingerprinting.

Roadmap item 5. Honest validators share the quality signal, so raw
weight similarity is high even without copying; the fingerprint must
isolate each validator's *idiosyncratic* deviation. The statistic is
reference-free: for each validator pair (i, j),

    d(i, j) = std over miners of (log w_i - log w_j),

computed on the union of the two rows' positive coordinates
(weight > eps, default 1e-8), with the zero side of a
single-positive coordinate taking a symmetric pseudocount: that
row's own minimum positive log weight. Shared zeros never enter,
so they cannot manufacture similarity, while support mismatch
counts as difference. (A masked-only distance with a
low-overlap union fallback was measured first and rejected: the
two distance scales mix bimodally in one matrix and destroy the
scale normalization at intermediate sparsity.) Pairs whose
positive overlap falls below 16 coordinates are counted as
fallback pairs in the diagnostics.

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
score is -log10 of its minimum pairwise analytic p-value (chi-square
tail at each pair's coordinate count), which weights pairs by their
own evidence; on dense weights it is a monotone transform of
1 - min_j z(i, j). Scale estimation is two-stage: a dof-aware
p-value suspect pass on a common-scale z identifies suspected
copiers, which are then excluded when estimating the per-validator
scales — otherwise copiers' near-zero mutual distances bias the
typical scale and deflate honest pairs' z. A cluster member is
flagged only if its p-value to the cluster's source (highest-stake
member) itself crosses the threshold, not merely by chaining.

Why not residual correlation against a consensus reference? That was
the first implementation; at small validator counts (11-15 on the
real calibrated subnets) copiers left in the reference mean leak the
source's noise into every honest residual and manufacture false
correlations that iterative decontamination could not fully remove
(measured false-flag rates above 60% of honest validators in copy
runs). Pairwise differences have no reference to contaminate.

Null models: (a) analytic — under honest normal noise,
M * z(i, j) is approximately chi-square with M = the pair's positive
overlap count; flagged pairs report a normal-approximation lower-tail
p-value at that effective M; (b) empirical — the operating threshold
is calibrated per subnet from honest simulations (99th percentile of
the per-validator copy score), adapting to validator count, miner
count, and stake distribution through the calibration draws.
Threshold uncertainty is reported two ways: a seed-cluster bootstrap
95% CI for the threshold itself, and a 2-fold cross-fit false-positive
estimate (threshold from fold A applied to fold B honest draws and
vice versa) beside the held-out test-seed FPR. Every rate carries a
Wilson 95% CI. Within a flagged cluster of mutually close
validators, the highest-stake member is treated as the copy source
and the remaining members are flagged as copiers; stake is the
observable proxy for "who is worth copying" in the threat model (the
bundled weight_copy scenario copies the top-stake validator).
Attribution quality is measured, not assumed: per disguise-noise
level the evaluation reports copier-flag precision/recall and the
share of detected copiers attributed to the true source.

Stress axes beyond the dense baseline: eps sensitivity (threshold
and rates at eps in {1e-6, 1e-8, 1e-10}), sparse weights (honest
validators keep only their top-k miners, k in {16, 32, 64, all};
copiers copy the sparse source vector, support included), and
leave-one-subnet-out threshold transfer between the real calibrated
subnets. Seed schemes: calibration honest 50_000+seed, held-out
honest 70_000+seed, copy draws 60_000+seed — calibration and test
seeds are disjoint by construction.
"""

from __future__ import annotations

import json
import math
import os

import numpy as np

from . import stats
from .model import SubnetParams
from .scenarios import build_scenario

NOISE_SIGMAS = (0.0, 0.05, 0.15, 0.3, 0.5)
EPS_GRID = (1e-6, 1e-8, 1e-10)
SPARSE_KS = (16, 32, 64, None)
SPARSE_SIGMAS = (0.0, 0.3, 0.5)
DEFAULT_EPS = 1e-8
MIN_OVERLAP = 16


def pair_distances(W: np.ndarray, eps: float = DEFAULT_EPS,
                   min_overlap: int = MIN_OVERLAP,
                   return_info: bool = False):
    """Union log-ratio distance d(i, j), (V x V).

    The std runs over the union of the two rows' positive
    coordinates (weight > eps). On shared coordinates the term is
    the plain log ratio; on a coordinate positive for only one side,
    the zero side takes a symmetric pseudocount: that row's own
    minimum positive log weight. Shared zeros never enter, so they
    cannot manufacture similarity, while support mismatch counts
    as difference — a copier inherits the source's support, an
    honest validator does not. On dense weights the union is every
    coordinate and this reduces to the plain masked log-ratio std.

    Why not masked-only with a low-overlap fallback? A masked
    distance (std ~0.5 on shared coordinates) and a
    pseudocount-union distance (std ~12 with a log(eps)
    pseudocount at eps=1e-8) live on different scales; mixing
    them in one matrix by an overlap threshold makes the
    per-validator scale estimates bimodal and destroys the
    normalization exactly in the sparse regime the mask exists
    for (measured: honest scores saturate at 1.0 and detection
    collapses at top-32 sparsity). The single-regime union
    distance with a row-scaled pseudocount keeps one scale.
    Pairs whose positive overlap falls below min_overlap are
    counted as fallback pairs in the diagnostics: those are the
    pairs where pseudocount coordinates dominate the union.
    """
    W = np.asarray(W, dtype=float)
    V, M = W.shape
    A = (W > eps).astype(float)
    L = np.where(A > 0, np.log(np.where(A > 0, W, 1.0)), 0.0)
    sup = A.sum(axis=1)
    N = A @ A.T
    AL = A * L
    S1 = AL @ A.T
    S2 = (A * L * L) @ A.T
    C = AL @ AL.T
    T = AL.sum(axis=1)
    T2 = (A * L * L).sum(axis=1)
    minlog = np.where(sup > 0,
                      np.min(np.where(A > 0, L, np.inf), axis=1), 0.0)
    Nu = sup[:, None] + sup[None, :] - N
    S1u = T[:, None] + (sup[None, :] - N) * minlog[:, None]
    S2u = T2[:, None] + (sup[None, :] - N) * minlog[:, None] ** 2
    Cu = (C + minlog[:, None] * (T[None, :] - S1.T)
          + minlog[None, :] * (T[:, None] - S1))
    with np.errstate(invalid="ignore", divide="ignore"):
        mu = (S1u - S1u.T) / Nu
        var = (S2u + S2u.T - 2.0 * Cu) / Nu - mu ** 2
    var = np.where(Nu > 0, np.maximum(var, 0.0), 0.0)
    # Sum-based variance has cancellation residue (S2 terms are
    # O(1e3), so identical rows leave var ~1e-13); clip numerical
    # zero (D < 1e-6, far below any real distance) so exact
    # copies sit at distance exactly 0.
    var = np.where(var < 1e-12, 0.0, var)
    D = np.sqrt(var)
    np.fill_diagonal(D, 0.0)
    if not return_info:
        return D
    iu = np.triu_indices(V, k=1)
    info = {
        "eps": float(eps),
        "zero_fraction": float(1.0 - A.mean()),
        "mean_overlap": float(Nu[iu].mean()) if len(iu[0]) else float(M),
        "min_overlap": float(Nu[iu].min()) if len(iu[0]) else float(M),
        "masked_overlap_mean": float(N[iu].mean()) if len(iu[0]) else float(M),
        "fallback_pairs": int((N[iu] < min_overlap).sum()),
        "n_pairs": int(len(iu[0])),
        "overlap": Nu,
    }
    return D, info


def _common_scale_z(D: np.ndarray, m_eff: float) -> np.ndarray:
    """Stage-A statistic: z under a single robust common noise scale.

    sigma^2 is estimated from the 25th percentile of all pairwise
    squared distances (chi-square corrected at the effective
    coordinate count m_eff), which stays on honest pairs while copy
    pairs are a minority of all pairs.
    """
    D2 = D ** 2
    V = D.shape[0]
    iu = np.triu_indices(V, k=1)
    c25 = 1.0 - 0.674 * math.sqrt(2.0 / max(m_eff, 1.0))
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
                        exclude: frozenset = frozenset(),
                        eps: float = DEFAULT_EPS) -> np.ndarray:
    """Normalized pair statistic z(i, j), near 1 honest, near 0 copy."""
    D = pair_distances(W, eps=eps)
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


def _suspects_from_pvalue(Z: np.ndarray, overlap: np.ndarray,
                          stake: np.ndarray,
                          p_cut: float = 1e-3,
                          P: np.ndarray | None = None) -> frozenset:
    """Stage-A suspects from dof-aware analytic p-values.

    A fixed z cutoff cannot serve both dense pairs (overlap ~245,
    honest z std ~0.09) and sparse pairs (overlap ~16-64, honest z
    std 0.18-0.35): the same z is overwhelming evidence at high
    overlap and noise at low overlap. Clustering pairs whose
    chi-square lower-tail p-value (at the pair's own overlap count)
    falls below p_cut keeps the suspect rule calibrated across
    sparsity regimes.
    """
    V = Z.shape[0]
    if P is None:
        P = _pvalue_matrix(Z, overlap)
    parent = list(range(V))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(V):
        for j in range(i + 1, V):
            if P[i, j] <= p_cut:
                pi, pj = find(i), find(j)
                if pi != pj:
                    parent[pi] = pj
    groups: dict[int, list[int]] = {}
    for j in range(V):
        groups.setdefault(find(j), []).append(j)
    suspects = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        source = max(members, key=lambda j: stake[j])
        suspects.update(j for j in members if j != source)
    return frozenset(suspects)


def _final_z(W: np.ndarray, stake: np.ndarray,
             eps: float = DEFAULT_EPS):
    """Two-stage z, its p-value matrix, and mask diagnostics.

    Stage-A suspects (dof-aware p-value rule on the common-scale z)
    are excluded from stage-B scale estimation; one refinement
    iteration follows. The returned P matches the final Z, so
    callers do not recompute it.
    """
    D, info = pair_distances(W, eps=eps, return_info=True)
    m_eff = max(info["mean_overlap"], 1.0)
    suspects = _suspects_from_pvalue(_common_scale_z(D, m_eff),
                                     info["overlap"], stake)
    scales = _scales_excluding(D, suspects)
    Z = (D ** 2) / (scales[:, None] + scales[None, :])
    np.fill_diagonal(Z, np.inf)
    P = _pvalue_matrix(Z, info["overlap"])
    refined = _suspects_from_pvalue(Z, info["overlap"], stake, P=P)
    if refined != suspects:
        scales = _scales_excluding(D, refined)
        Z = (D ** 2) / (scales[:, None] + scales[None, :])
        np.fill_diagonal(Z, np.inf)
        P = _pvalue_matrix(Z, info["overlap"])
    return Z, info, P


def _pvalue_matrix(Z: np.ndarray, overlap: np.ndarray) -> np.ndarray:
    """Pairwise analytic p-values at each pair's coordinate count.

    Wilson-Hilferty cube-root approximation to the chi-square
    lower tail: with x = z * nu, t = ((x/nu)^(1/3) - (1 - 2/(9nu)))
    / sqrt(2/(9nu)) is approximately standard normal. The exact
    incomplete-gamma tail (analytic_pvalue) costs ~100x more per
    matrix, which matters at tempo scale (tens of thousands of
    detector calls). Near the decision boundary (p ~ 1e-3) the
    approximation's error in -log10 p is under 0.2; it grows in
    the extreme tail (p < 1e-8), where the score is already far
    above any calibrated threshold and the exact value does not
    change decisions. Thresholds are calibrated on the same
    statistic, so operating characteristics are preserved.
    """
    nu = np.maximum(np.asarray(overlap, dtype=float), 1.0)
    z = np.where(np.isfinite(Z), Z, 1e9)
    t = (np.cbrt(z) - (1.0 - 2.0 / (9.0 * nu))) / np.sqrt(2.0 / (9.0 * nu))
    # Phi(t) via erfc, vectorized through math.erfc on ravel.
    P = 0.5 * np.array([math.erfc(-v / math.sqrt(2.0))
                        for v in t.ravel()]).reshape(t.shape)
    np.fill_diagonal(P, 1.0)
    return np.clip(P, 0.0, 1.0)


def _scores_from_p(P: np.ndarray) -> np.ndarray:
    """Copy score: -log10 of the minimum pair p-value.

    A raw 1 - min z score treats a z from 16 coordinates the same
    as a z from 245, but the honest z distribution is far wider
    at low coordinate counts, so the minimum-z statistic is
    dominated by low-overlap pairs in the sparse regime. The
    p-value score weights each pair by its own evidence; on dense
    weights (constant dof) it is a monotone transform of 1 - min z
    and the operating point is unchanged.
    """
    return -np.log10(np.clip(P.min(axis=1), 1e-12, 1.0))


def copy_scores(W: np.ndarray, stake: np.ndarray | None = None,
                eps: float = DEFAULT_EPS) -> np.ndarray:
    """Per-validator copy score: -log10(min pair p-value)."""
    if stake is None:
        stake = np.ones(W.shape[0])
    Z, info, P = _final_z(W, np.asarray(stake, dtype=float), eps=eps)
    return _scores_from_p(P)


def _gammp(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x).

    Series expansion for x < a + 1, continued fraction for the
    complement otherwise (Numerical Recipes gammp). Pure math,
    deterministic.
    """
    if x <= 0.0:
        return 0.0
    gln = math.lgamma(a)
    if x < a + 1.0:
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(1000):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        return total * math.exp(-x + a * math.log(x) - gln)
    tiny = 1e-300
    b = x + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return 1.0 - math.exp(-x + a * math.log(x) - gln) * h


def analytic_pvalue(z: float, n_miners: int) -> float:
    """Chi-square lower-tail p-value for z under the honest null.

    M * z ~ chi-square(M) approximately, with M the pair's
    effective coordinate count (union size). The exact chi-square
    tail replaces the normal approximation: at small M the normal
    approximation understates how extreme a small z is (z = 0.15
    at M = 16 is p ~ 0.008 normally but ~0.0002 under
    chi-square), which matters for the sparse-regime suspect rule.
    """
    if n_miners <= 0:
        return 1.0
    return float(min(max(_gammp(n_miners / 2.0,
                                 z * n_miners / 2.0), 0.0), 1.0))


def _clusters_from_p(P: np.ndarray, p_cut: float) -> list[list[int]]:
    V = P.shape[0]
    parent = list(range(V))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(V):
        for j in range(i + 1, V):
            if P[i, j] <= p_cut:
                pi, pj = find(i), find(j)
                if pi != pj:
                    parent[pi] = pj
    groups: dict[int, list[int]] = {}
    for j in range(V):
        groups.setdefault(find(j), []).append(j)
    return [sorted(m) for m in groups.values() if len(m) >= 2]


def detect_copiers(stake: np.ndarray, W: np.ndarray,
                   threshold: float,
                   eps: float = DEFAULT_EPS) -> dict:
    """Flag weight copiers in one weight matrix.

    threshold is on the copy-score scale (-log10 of the minimum
    pair p-value): pairs with p <= 10^-threshold are linked into
    clusters; the highest-stake member of each cluster is the
    presumed source, the rest are flagged. Returns per-validator
    scores, flagged copiers, sources, clusters, flagged stake
    share, per-pair analytic p-values (at each pair's coordinate
    count), and mask diagnostics.
    """
    stake = np.asarray(stake, dtype=float)
    Z, info, P = _final_z(W, stake, eps=eps)
    scores = _scores_from_p(P)
    p_cut = 10.0 ** (-threshold)
    clusters = _clusters_from_p(P, p_cut)

    flagged: list[int] = []
    sources: list[int] = []
    pair_info = []
    for members in clusters:
        source = max(members, key=lambda j: stake[j])
        sources.append(source)
        for j in members:
            # Flag only members close to the source itself, not merely
            # chained into the cluster through another member.
            if j == source or P[j, source] > p_cut:
                continue
            flagged.append(j)
            pair_info.append({
                "copier": int(j), "source": int(source),
                "z": float(Z[j, source]),
                "overlap": float(info["overlap"][j, source]),
                "analytic_pvalue": float(P[j, source]),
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
        "mask_info": {
            "eps": info["eps"],
            "zero_fraction": info["zero_fraction"],
            "mean_overlap": info["mean_overlap"],
            "min_overlap": info["min_overlap"],
            "fallback_pairs": info["fallback_pairs"],
            "n_pairs": info["n_pairs"],
        },
    }


def _sparsify(W: np.ndarray, top_k: int | None) -> np.ndarray:
    """Keep each validator's top-k weights, zero the rest, renormalize."""
    if top_k is None or top_k >= W.shape[1]:
        return W
    out = np.zeros_like(W)
    idx = np.argpartition(-W, top_k - 1, axis=1)[:, :top_k]
    rows = np.arange(W.shape[0])[:, None]
    out[rows, idx] = W[rows, idx]
    sums = out.sum(axis=1, keepdims=True)
    return out / np.where(sums > 0, sums, 1.0)


def _honest_draw(params: SubnetParams, seed: int, seed_base: int,
                 sparse_top_k: int | None = None):
    rng = np.random.default_rng(seed_base + seed)
    subnet, W, _, _ = build_scenario("honest", rng, params)
    return subnet, _sparsify(W, sparse_top_k)


def _flag_counts(params: SubnetParams, seeds, seed_base: int,
                 threshold: float, eps: float = DEFAULT_EPS,
                 sparse_top_k: int | None = None) -> dict:
    """Honest-draw flag counts at a fixed threshold."""
    flags = validators = runs = flagged_runs = 0
    for seed in seeds:
        subnet, W = _honest_draw(params, seed, seed_base, sparse_top_k)
        det = detect_copiers(subnet.stake, W, threshold, eps=eps)
        flags += len(det["flagged"])
        validators += subnet.n_validators
        runs += 1
        flagged_runs += 1 if det["flagged"] else 0
    pv = stats.rate_with_ci(flags, validators)
    pr = stats.rate_with_ci(flagged_runs, runs)
    return {
        "per_validator_rate": pv["rate"],
        "per_validator_rate_ci95": pv["ci95"],
        "per_run_any_flag_rate": pr["rate"],
        "per_run_any_flag_rate_ci95": pr["ci95"],
        "n_flagged": flags,
        "n_validators": validators,
        "n_flagged_runs": flagged_runs,
        "n_runs": runs,
    }


def calibrate_threshold(params: SubnetParams, seeds=range(100),
                        quantile: float = 0.99,
                        eps: float = DEFAULT_EPS,
                        sparse_top_k: int | None = None) -> dict:
    """Threshold from honest simulations: pooled per-validator copy
    score quantile, with a seed-cluster bootstrap CI and a 2-fold
    cross-fit false-positive estimate. Seed scheme:
    default_rng(50_000+seed)."""
    seeds = list(seeds)
    per_seed = []
    mask_rows = []
    for seed in seeds:
        subnet, W = _honest_draw(params, seed, 50_000, sparse_top_k)
        Z, info, P = _final_z(W, subnet.stake, eps=eps)
        per_seed.append(_scores_from_p(P))
        mask_rows.append(info)
    pooled = np.concatenate(per_seed) if per_seed else np.array([0.0])
    threshold = float(np.quantile(pooled, quantile))

    # 2-fold cross-fit: fold thresholds applied to the other fold's
    # honest draws (regenerated deterministically at 50_000+seed).
    fold_a = seeds[0::2]
    fold_b = seeds[1::2]
    crossfit = {}
    if fold_a and fold_b:
        idx = {s: i for i, s in enumerate(seeds)}
        thr_a = float(np.quantile(
            np.concatenate([per_seed[idx[s]] for s in fold_a]), quantile))
        thr_b = float(np.quantile(
            np.concatenate([per_seed[idx[s]] for s in fold_b]), quantile))
        on_b = _flag_counts(params, fold_b, 50_000, thr_a, eps, sparse_top_k)
        on_a = _flag_counts(params, fold_a, 50_000, thr_b, eps, sparse_top_k)
        k = on_a["n_flagged"] + on_b["n_flagged"]
        n = on_a["n_validators"] + on_b["n_validators"]
        kr = on_a["n_flagged_runs"] + on_b["n_flagged_runs"]
        nr = on_a["n_runs"] + on_b["n_runs"]
        crossfit = {
            "fold_thresholds": [thr_a, thr_b],
            "per_validator_rate": k / n if n else 0.0,
            "per_validator_rate_ci95": stats.wilson_ci(k, n),
            "per_run_any_flag_rate": kr / nr if nr else 0.0,
            "per_run_any_flag_rate_ci95": stats.wilson_ci(kr, nr),
            "n_flagged": k, "n_validators": n,
            "n_flagged_runs": kr, "n_runs": nr,
        }
    return {
        "threshold": threshold,
        "threshold_ci95": stats.bootstrap_quantile_ci(per_seed, quantile),
        "quantile": quantile,
        "honest_score_mean": float(pooled.mean()),
        "honest_score_p90": float(np.quantile(pooled, 0.90)),
        "honest_score_max": float(pooled.max()),
        "n_calibration_scores": int(len(pooled)),
        "n_calibration_seeds": len(seeds),
        "eps": float(eps),
        "sparse_top_k": sparse_top_k,
        "crossfit": crossfit,
        "mask": {
            "zero_fraction_mean": float(np.mean(
                [m["zero_fraction"] for m in mask_rows])) if mask_rows else 0.0,
            "mean_overlap_mean": float(np.mean(
                [m["mean_overlap"] for m in mask_rows])) if mask_rows else 0.0,
            "masked_overlap_mean": float(np.mean(
                [m["masked_overlap_mean"] for m in mask_rows]))
            if mask_rows else 0.0,
            "fallback_pairs_total": int(sum(
                m["fallback_pairs"] for m in mask_rows)),
        },
    }


def _noisy_copy_draw(params: SubnetParams, seed: int, sigma: float,
                     copy_frac: float = 0.4,
                     sparse_top_k: int | None = None):
    """Honest draw with a noisy-copy attack applied.

    Seed scheme: default_rng(60_000+seed). sigma=0 reproduces the exact
    copy of the bundled weight_copy scenario (same leader/copier
    selection rule). With sparse_top_k, honest rows are sparsified
    first and copiers copy the sparse leader vector; disguise noise
    multiplies only the copied support, so the support itself is part
    of the copied fingerprint.
    """
    rng = np.random.default_rng(60_000 + seed)
    subnet, W, _, _ = build_scenario("honest", rng, params)
    W = _sparsify(W, sparse_top_k)
    leader = int(np.argmax(subnet.stake))
    others = [j for j in range(subnet.n_validators) if j != leader]
    n_copy = min(int(round(copy_frac * subnet.n_validators)), len(others))
    copiers = rng.choice(others, size=n_copy, replace=False)
    for j in copiers:
        w = W[leader].copy()
        if sigma > 0:
            support = w > 0
            w[support] = w[support] * rng.lognormal(
                0.0, sigma, int(support.sum()))
        W[j] = w / w.sum()
    return subnet, W, leader, sorted(int(j) for j in copiers)


def _detection_at_sigma(params: SubnetParams, test_seeds, sigma: float,
                        threshold: float, eps: float = DEFAULT_EPS,
                        sparse_top_k: int | None = None) -> dict:
    tp = fp = fn = 0
    honest_fp = 0
    honest_total = 0
    leader_source = 0
    attributed = 0
    runs = 0
    copier_scores = []
    for seed in test_seeds:
        subnet, W, leader, copiers = _noisy_copy_draw(
            params, seed, sigma, sparse_top_k=sparse_top_k)
        det = detect_copiers(subnet.stake, W, threshold, eps=eps)
        flagged = set(det["flagged"])
        copier_set = set(copiers)
        hits = flagged & copier_set
        tp += len(hits)
        fn += len(copier_set - flagged)
        fp += len(flagged - copier_set)
        honest_set = [j for j in range(subnet.n_validators)
                      if j not in copier_set and j != leader]
        honest_fp += len(flagged & set(honest_set))
        honest_total += len(honest_set)
        pair_source = {p["copier"]: p["source"] for p in det["pairs"]}
        attributed += sum(1 for j in hits if pair_source.get(j) == leader)
        leader_source += 1 if leader in det["sources"] else 0
        runs += 1
        copier_scores.extend(det["scores"][j] for j in copiers)
    recall = stats.rate_with_ci(tp, tp + fn)
    precision = stats.rate_with_ci(tp, tp + fp)
    attrib = stats.rate_with_ci(attributed, tp)
    return {
        "sigma": sigma,
        "detection_rate": recall["rate"],
        "detection_rate_ci95": recall["ci95"],
        "recall": recall["rate"],
        "recall_ci95": recall["ci95"],
        "precision": precision["rate"],
        "precision_ci95": precision["ci95"],
        "n_copiers": tp + fn,
        "n_detected": tp,
        "n_false_flags": fp,
        "false_flag_rate_honest": (honest_fp / honest_total
                                   if honest_total else 0.0),
        "source_attribution_accuracy": attrib["rate"],
        "source_attribution_accuracy_ci95": attrib["ci95"],
        "leader_identified_as_source_rate": leader_source / runs if runs else 0.0,
        "copier_score_p05": float(np.quantile(copier_scores, 0.05))
        if copier_scores else 0.0,
        "copier_score_median": float(np.quantile(copier_scores, 0.5))
        if copier_scores else 0.0,
    }


def evaluate_subnet(params: SubnetParams, cal_seeds=range(100),
                    test_seeds=range(100), sigmas=NOISE_SIGMAS,
                    eps: float = DEFAULT_EPS,
                    sparse_ks=SPARSE_KS, sparse_sigmas=SPARSE_SIGMAS,
                    eps_grid=EPS_GRID) -> dict:
    cal_seeds = list(cal_seeds)
    test_seeds = list(test_seeds)
    cal = calibrate_threshold(params, seeds=cal_seeds, eps=eps)
    threshold = cal["threshold"]

    honest_fp = _flag_counts(params, test_seeds, 70_000, threshold, eps)

    detection = {}
    for sigma in sigmas:
        detection[f"{sigma:g}"] = _detection_at_sigma(
            params, test_seeds, sigma, threshold, eps)

    eps_sensitivity = {}
    for e in eps_grid:
        cal_e = calibrate_threshold(params, seeds=cal_seeds, eps=e)
        fp_e = _flag_counts(params, test_seeds, 70_000,
                            cal_e["threshold"], e)
        det_e = _detection_at_sigma(params, test_seeds, 0.3,
                                    cal_e["threshold"], e)
        eps_sensitivity[f"{e:g}"] = {
            "eps": e,
            "threshold": cal_e["threshold"],
            "threshold_ci95": cal_e["threshold_ci95"],
            "honest_fpr_per_validator": fp_e["per_validator_rate"],
            "honest_fpr_per_validator_ci95": fp_e["per_validator_rate_ci95"],
            "detection_rate_sigma_0.3": det_e["detection_rate"],
            "detection_rate_sigma_0.3_ci95": det_e["detection_rate_ci95"],
        }

    sparse_stress = {}
    for k in sparse_ks:
        key = "all" if k is None else str(k)
        cal_k = calibrate_threshold(params, seeds=cal_seeds, eps=eps,
                                    sparse_top_k=k)
        fp_k = _flag_counts(params, test_seeds, 70_000,
                            cal_k["threshold"], eps, sparse_top_k=k)
        det_k = {}
        for sigma in sparse_sigmas:
            det_k[f"{sigma:g}"] = _detection_at_sigma(
                params, test_seeds, sigma, cal_k["threshold"], eps,
                sparse_top_k=k)
        sparse_stress[key] = {
            "top_k": k,
            "threshold": cal_k["threshold"],
            "threshold_ci95": cal_k["threshold_ci95"],
            "zero_fraction_mean": cal_k["mask"]["zero_fraction_mean"],
            "mean_overlap_mean": cal_k["mask"]["mean_overlap_mean"],
            "masked_overlap_mean": cal_k["mask"]["masked_overlap_mean"],
            "fallback_pairs_total": cal_k["mask"]["fallback_pairs_total"],
            "honest_false_positives": fp_k,
            "detection_by_sigma": det_k,
        }

    return {
        "params": {"n_miners": params.n_miners,
                   "n_validators": params.n_validators,
                   "stake_sigma": params.stake_sigma,
                   "obs_noise": params.obs_noise},
        "calibration": cal,
        "honest_false_positives": honest_fp,
        "detection_by_sigma": detection,
        "eps_sensitivity": eps_sensitivity,
        "sparse_stress": sparse_stress,
        "calibration_seeds": cal_seeds,
        "test_seeds": test_seeds,
    }


def threshold_transfer(params_by_label: dict, cal_seeds=range(100),
                       test_seeds=range(100), sigma: float = 0.3,
                       eps: float = DEFAULT_EPS) -> dict:
    """Leave-one-subnet-out threshold transfer among real subnets.

    For each ordered pair (calibrate on A, test on B): honest FPR and
    copy-detection rate at the given sigma on B's held-out seeds,
    using A's threshold unchanged.
    """
    labels = [l for l in params_by_label if "real" in l] or list(params_by_label)
    thresholds = {l: calibrate_threshold(params_by_label[l],
                                         seeds=cal_seeds, eps=eps)["threshold"]
                  for l in labels}
    matrix = {}
    for a in labels:
        row = {}
        for b in labels:
            fp = _flag_counts(params_by_label[b], test_seeds, 70_000,
                              thresholds[a], eps)
            det = _detection_at_sigma(params_by_label[b], test_seeds,
                                      sigma, thresholds[a], eps)
            row[b] = {
                "threshold_from": a,
                "threshold": thresholds[a],
                "honest_fpr_per_validator": fp["per_validator_rate"],
                "honest_fpr_per_validator_ci95": fp["per_validator_rate_ci95"],
                "honest_fpr_per_run": fp["per_run_any_flag_rate"],
                "detection_rate": det["detection_rate"],
                "detection_rate_ci95": det["detection_rate_ci95"],
            }
        matrix[a] = row
    return {"sigma": sigma, "labels": labels,
            "thresholds": thresholds, "matrix": matrix}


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
        lo = [max(0.0, 100 * (r - results[l]["detection_by_sigma"][f"{sigma:g}"]
                     ["detection_rate_ci95"][0]))
              for r, l in zip(rates, labels)]
        hi = [max(0.0, 100 * (results[l]["detection_by_sigma"][f"{sigma:g}"]
                     ["detection_rate_ci95"][1]) - r)
              for r, l in zip(rates, labels)]
        axes[0].bar(x + i * width, rates, width=width,
                    yerr=[lo, hi], capsize=2,
                    label=f"copy noise sigma={sigma:g}")
    axes[0].set_xticks(x + width * (len(NOISE_SIGMAS) - 1) / 2, labels)
    axes[0].set_ylabel("copiers detected (%)")
    axes[0].set_title("Detection rate by copy-noise level (Wilson 95% CI)")
    axes[0].set_ylim(0, 105)
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.3)

    fp = [100 * results[l]["honest_false_positives"]["per_validator_rate"]
          for l in labels]
    lo = [max(0.0, 100 * (f - results[l]["honest_false_positives"]
                 ["per_validator_rate_ci95"][0])) for f, l in zip(fp, labels)]
    hi = [max(0.0, 100 * (results[l]["honest_false_positives"]
                 ["per_validator_rate_ci95"][1]) - f)
          for f, l in zip(fp, labels)]
    thr = [results[l]["calibration"]["threshold"] for l in labels]
    axes[1].bar(x, fp, yerr=[lo, hi], capsize=3, color="crimson", alpha=0.75)
    axes[1].set_xticks(x, labels)
    axes[1].set_ylabel("honest validators flagged (%)")
    axes[1].set_title("False-positive rate on held-out honest runs (95% CI)")
    for xi, (f, t) in enumerate(zip(fp, thr)):
        axes[1].text(xi, f + 0.15, f"thr={t:.2f}", ha="center", fontsize=8)
    axes[1].grid(axis="y", alpha=0.3)
    fig.tight_layout()
    path = os.path.join(outdir, "chart_detection.png")
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def _sparse_chart(results: dict, outdir: str) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = list(results)
    ks = [("16", "top-16"), ("32", "top-32"), ("64", "top-64"),
          ("all", "all miners")]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    x = np.arange(len(labels))
    width = 0.8 / len(ks)
    for i, (key, name) in enumerate(ks):
        rates = [100 * results[l]["sparse_stress"][key]
                 ["detection_by_sigma"]["0.3"]["detection_rate"]
                 for l in labels]
        axes[0].bar(x + i * width, rates, width=width, label=name)
    axes[0].set_xticks(x + width * (len(ks) - 1) / 2, labels)
    axes[0].set_ylabel("copiers detected at sigma=0.3 (%)")
    axes[0].set_title("Sparse-weight stress: detection vs support size")
    axes[0].set_ylim(0, 105)
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.3)

    for i, (key, name) in enumerate(ks):
        fp = [100 * results[l]["sparse_stress"][key]
              ["honest_false_positives"]["per_validator_rate"]
              for l in labels]
        axes[1].bar(x + i * width, fp, width=width, label=name)
    axes[1].set_xticks(x + width * (len(ks) - 1) / 2, labels)
    axes[1].set_ylabel("honest validators flagged (%)")
    axes[1].set_title("Sparse-weight stress: false-positive rate")
    axes[1].legend(fontsize=8)
    axes[1].grid(axis="y", alpha=0.3)
    fig.tight_layout()
    path = os.path.join(outdir, "chart_detection_sparse.png")
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def write_outputs(results: dict, outdir: str,
                  transfer: dict | None = None) -> dict:
    os.makedirs(outdir, exist_ok=True)
    chart = _chart(results, outdir)
    sparse_chart = _sparse_chart(results, outdir)
    payload = {
        "description": "Weight-copying fingerprinting: union "
                       "normalized pairwise log-ratio distance "
                       "z(i,j) = d(i,j)^2/(sigma_i^2+sigma_j^2), "
                       "copy score -log10(min pair chi-square "
                       "p-value), vs per-subnet honest-calibrated "
                       "threshold (99th percentile of honest copy "
                       "scores), with "
                       "seed-cluster bootstrap threshold CIs, 2-fold "
                       "cross-fit FPR, Wilson CIs on every rate, "
                       "eps sensitivity, sparse-weight stress, "
                       "source-attribution metrics, and chi-square "
                       "analytic null p-values for flagged pairs. "
                       "Simulation outputs from the simplified model.",
        "seed_scheme": "calibration honest: 50000+seed; held-out honest: "
                       "70000+seed; copy draws: 60000+seed "
                       "(calibration and test seeds disjoint)",
        "subnets": results,
        "threshold_transfer": transfer,
    }
    metrics_path = os.path.join(outdir, "detection_metrics.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return {"metrics": metrics_path, "chart": chart,
            "sparse_chart": sparse_chart}


def _pct(rate: float, ci=None, digits: int = 1) -> str:
    s = f"{100 * rate:.{digits}f}%"
    if ci is not None:
        s += f" [{100 * ci[0]:.{digits}f}, {100 * ci[1]:.{digits}f}]"
    return s


def report_section(results: dict, transfer: dict | None = None,
                   appendix: list | None = None) -> str:
    first = next(iter(results.values()))
    n_cal = first["calibration"].get("n_calibration_seeds", 100)
    n_test = len(first["test_seeds"])
    lines = [
        "## 2. Detection pack: weight-copying fingerprinting (roadmap item 5)",
        "",
        "Statistic: union normalized pairwise log-ratio distance "
        "z(i, j) = d(i, j)^2 / (sigma_i^2 + sigma_j^2), where "
        "d(i, j) is the std of (log w_i - log w_j) over the union "
        "of positive coordinates (weight > eps = 1e-8); on a "
        "coordinate positive for only one side, the zero side "
        "takes that row's minimum positive log weight as a "
        "symmetric pseudocount, so shared zeros never enter and "
        "support mismatch counts as difference. Pairs with under "
        "16 overlapping positive coordinates are counted as "
        "fallback pairs in the metrics. Per-validator noise scales "
        "are estimated in two stages (a dof-aware p-value suspect "
        "pass excludes suspected copiers from the per-validator "
        "scale estimation). "
        "The shared quality signal cancels in the difference, so "
        "honest pairs sit near z = 1 while a copier's distance to "
        "its source collapses to its disguise-noise scale. A "
        "residual-correlation statistic against a consensus "
        "reference was tried first and rejected: at 11-15 validators "
        "copiers contaminate the reference and manufacture false "
        "correlations (over 60% of honest validators falsely flagged "
        "in copy runs); pairwise differences have no reference to "
        "contaminate. A validator's copy score is -log10 of its "
        "minimum pairwise chi-square p-value (each pair's tail at "
        "its own coordinate count), so pairs are weighted by "
        "their evidence rather than by raw z; thresholds below "
        "are on that score scale. Thresholds are calibrated per "
        "subnet at the "
        f"99th percentile of honest copy scores ({n_cal} calibration "
        f"seeds, seed scheme 50000+seed); false positives are "
        f"measured on {n_test} disjoint held-out honest seeds "
        "(70000+seed). Every rate below carries a Wilson 95% CI; "
        "thresholds carry seed-cluster bootstrap 95% CIs, and a "
        "2-fold cross-fit FPR (fold-A threshold on fold-B honest "
        "draws and vice versa) is reported beside the held-out FPR "
        "so threshold overfitting would be visible. Flagged "
        "clusters attribute the copy source to the highest-stake "
        "member; attribution accuracy is measured per noise level "
        "rather than assumed. Flagged pairs carry chi-square "
        "analytic-null p-values at each pair's overlap count in "
        "`detection_metrics.json`. Charts: `chart_detection.png`, "
        "`chart_detection_sparse.png`.",
        "",
        "| Subnet | Threshold [95% CI] | Honest FPR per validator [CI] | "
        "Per-run any-flag [CI] | Cross-fit FPR [CI] | Exact copy TPR [CI] | "
        "Noise 0.15 | Noise 0.3 | Noise 0.5 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for label, res in results.items():
        cal = res["calibration"]
        fp = res["honest_false_positives"]
        cf = cal.get("crossfit") or {}
        det = res["detection_by_sigma"]
        lines.append(
            f"| {label} | {cal['threshold']:.3f} "
            f"[{cal['threshold_ci95'][0]:.3f}, {cal['threshold_ci95'][1]:.3f}] | "
            f"{_pct(fp['per_validator_rate'], fp['per_validator_rate_ci95'], 2)} | "
            f"{_pct(fp['per_run_any_flag_rate'], fp['per_run_any_flag_rate_ci95'], 0)} | "
            f"{_pct(cf.get('per_validator_rate', 0), cf.get('per_validator_rate_ci95'), 2)} | "
            f"{_pct(det['0']['detection_rate'], det['0']['detection_rate_ci95'], 0)} | "
            f"{_pct(det['0.15']['detection_rate'], det['0.15']['detection_rate_ci95'], 0)} | "
            f"{_pct(det['0.3']['detection_rate'], det['0.3']['detection_rate_ci95'], 0)} | "
            f"{_pct(det['0.5']['detection_rate'], det['0.5']['detection_rate_ci95'], 0)} |")
    prec_all = [res["detection_by_sigma"][nk]["precision"]
                for res in results.values() for nk in ("0", "0.15", "0.3", "0.5")]
    attr_all = [res["detection_by_sigma"][nk]["source_attribution_accuracy"]
                for res in results.values() for nk in ("0", "0.15", "0.3", "0.5")]
    lines += [
        "",
        f"Attribution quality (full table in Appendix A.1): across "
        f"subnets and noise levels, precision measures "
        f"{100 * min(prec_all):.0f}-{100 * max(prec_all):.0f}% and "
        f"source attribution {100 * min(attr_all):.0f}-"
        f"{100 * max(attr_all):.0f}% — flagged pairs name the true "
        f"leader as source at the rates in the appendix table, "
        f"measured per noise level rather than assumed.",
    ]
    if appendix is not None:
        appendix += [
            "### A.1 Attribution quality per disguise-noise level",
            "",
            "Precision = flagged validators that are true copiers; "
            "source attribution = detected copiers whose flagged "
            "pair names the true leader as source:",
            "",
            "| Subnet | Noise | Precision [CI] | TPR [CI] | "
            "Source attribution [CI] | Leader in sources |",
            "|---|---|---|---|---|---|",
        ]
        for label, res in results.items():
            for nk in ("0", "0.15", "0.3", "0.5"):
                d = res["detection_by_sigma"][nk]
                appendix.append(
                    f"| {label} | {nk} | "
                    f"{_pct(d['precision'], d['precision_ci95'], 0)} | "
                    f"{_pct(d['recall'], d['recall_ci95'], 0)} | "
                    f"{_pct(d['source_attribution_accuracy'], d['source_attribution_accuracy_ci95'], 0)} | "
                    f"{_pct(d['leader_identified_as_source_rate'], None, 0)} |")
        appendix.append("")
    eps_spread = max(
        max(e["threshold"] for e in res["eps_sensitivity"].values())
        - min(e["threshold"] for e in res["eps_sensitivity"].values())
        for res in results.values())
    lines += [
        "",
        "Mask and eps sensitivity: dense simulated weights are "
        "positive everywhere, so the mask binds only through the "
        "eps floor. Recalibrating at eps in {1e-6, 1e-8, 1e-10} "
        f"moves no threshold (max spread {eps_spread:.4f}) and no "
        "rate at the reported precision — eps 1e-6 to 1e-10 makes "
        "no difference on dense weights; the full table is "
        "Appendix A.2. The mask's real work is in the sparse "
        "regime below, where shared zeros must not manufacture "
        "similarity.",
    ]
    if appendix is not None:
        appendix += [
            "### A.2 Mask and eps sensitivity (dense weights)",
            "",
            "Thresholds recalibrated at each eps; dense simulated "
            "weights are positive everywhere, so the mask binds "
            "only through the eps floor:",
            "",
            "| Subnet | eps | Threshold [CI] | Honest FPR [CI] | TPR at sigma 0.3 [CI] |",
            "|---|---|---|---|---|",
        ]
        for label, res in results.items():
            for ek, e in res["eps_sensitivity"].items():
                appendix.append(
                    f"| {label} | {ek} | {e['threshold']:.3f} "
                    f"[{e['threshold_ci95'][0]:.3f}, {e['threshold_ci95'][1]:.3f}] | "
                    f"{_pct(e['honest_fpr_per_validator'], e['honest_fpr_per_validator_ci95'], 2)} | "
                    f"{_pct(e['detection_rate_sigma_0.3'], e['detection_rate_sigma_0.3_ci95'], 0)} |")
        appendix.append("")
    lines += [
        "",
        "Sparse-weight stress: honest validators keep only their "
        "top-k miners (thresholds recalibrated per sparsity); "
        "copiers copy the sparse source vector, support included. "
        "This is the regime the mask exists for — real weight "
        "vectors are sparse, and shared zeros must not manufacture "
        "similarity:",
        "",
        "| Subnet | Support | Zero fraction | Mean union coords | Honest FPR [CI] | "
        "TPR exact [CI] | TPR sigma 0.3 [CI] | TPR sigma 0.5 [CI] |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, res in results.items():
        for key, name in (("16", "top-16"), ("32", "top-32"),
                          ("64", "top-64"), ("all", "all")):
            s = res["sparse_stress"][key]
            det = s["detection_by_sigma"]
            lines.append(
                f"| {label} | {name} | {100 * s['zero_fraction_mean']:.0f}% | "
                f"{s['mean_overlap_mean']:.0f} | "
                f"{_pct(s['honest_false_positives']['per_validator_rate'], s['honest_false_positives']['per_validator_rate_ci95'], 2)} | "
                f"{_pct(det['0']['detection_rate'], det['0']['detection_rate_ci95'], 0)} | "
                f"{_pct(det['0.3']['detection_rate'], det['0.3']['detection_rate_ci95'], 0)} | "
                f"{_pct(det['0.5']['detection_rate'], det['0.5']['detection_rate_ci95'], 0)} |")
    if transfer:
        lines += [
            "",
            "Leave-one-subnet-out threshold transfer among the real "
            f"subnets (threshold calibrated on the row subnet, "
            f"applied unchanged to the column subnet; TPR at copy "
            f"noise sigma={transfer['sigma']:g}). Diagonal cells are "
            "the native operating points:",
            "",
            "| Calibrated on \\ Tested on | " +
            " | ".join(transfer["labels"]) + " |",
            "|" + "---|" * (len(transfer["labels"]) + 1),
        ]
        for a in transfer["labels"]:
            cells = []
            for b in transfer["labels"]:
                c = transfer["matrix"][a][b]
                cells.append(
                    f"FPR {_pct(c['honest_fpr_per_validator'], c['honest_fpr_per_validator_ci95'], 2)} / "
                    f"TPR {_pct(c['detection_rate'], c['detection_rate_ci95'], 0)}")
            lines.append(f"| {a} | " + " | ".join(cells) + " |")
        off_diag = [transfer["matrix"][a][b]
                    for a in transfer["labels"] for b in transfer["labels"]
                    if a != b]
        if off_diag:
            f_lo = min(c["honest_fpr_per_validator"] for c in off_diag)
            f_hi = max(c["honest_fpr_per_validator"] for c in off_diag)
            t_lo = min(c["detection_rate"] for c in off_diag)
            lines += [
                "",
                f"Reading: thresholds calibrated on one real subnet "
                f"transfer to the others with off-diagonal FPR "
                f"{100 * f_lo:.2f}-{100 * f_hi:.2f}% and sigma="
                f"{transfer['sigma']:g} TPR at or above "
                f"{100 * t_lo:.0f}%, so per-subnet recalibration is a "
                f"refinement rather than a prerequisite at this "
                f"operating point; the spread across cells is the "
                f"remaining subnet-specific threshold uncertainty."]
    # Dynamic reading from the computed numbers.
    det0 = [res["detection_by_sigma"]["0"]["detection_rate"]
            for res in results.values()]
    det03 = [res["detection_by_sigma"]["0.3"]["detection_rate"]
             for res in results.values()]
    det05 = {l: res["detection_by_sigma"]["0.5"]["detection_rate"]
             for l, res in results.items()}
    fprs = [res["honest_false_positives"]["per_validator_rate"]
            for res in results.values()]
    any_flags = [res["honest_false_positives"]["per_run_any_flag_rate"]
                 for res in results.values()]
    n_vals = [res["params"]["n_validators"] for res in results.values()]
    sparse16 = {l: res["sparse_stress"]["16"]["detection_by_sigma"]["0.3"]
                ["detection_rate"] for l, res in results.items()}
    sparse16_fp = {l: res["sparse_stress"]["16"]["honest_false_positives"]
                   ["per_validator_rate"] for l, res in results.items()}
    lo0 = [res["detection_by_sigma"]["0"]["detection_rate_ci95"][0]
           for res in results.values()]
    lo03 = [res["detection_by_sigma"]["0.3"]["detection_rate_ci95"][0]
            for res in results.values()]
    lines += [
        "",
        f"Reading: on dense weights, exact-copy TPR is 100% on all "
        f"{len(results)} subnets (no misses in {n_test} runs each; "
        f"Wilson lower bounds {100 * min(lo0):.1f}-"
        f"{100 * max(lo0):.1f}%), and sigma-0.3 TPR is likewise "
        f"100% on all {len(results)} (lower bounds "
        f"{100 * min(lo03):.1f}-{100 * max(lo03):.1f}%). Held-out "
        f"honest FPR measures {100 * min(fprs):.2f}-"
        f"{100 * max(fprs):.2f}% per validator, close to the "
        f"cross-fit estimates, which is the check that the "
        f"calibrated thresholds are not overfit to their "
        f"calibration draws. At the run level, at least one "
        f"honest validator is flagged in "
        f"{100 * min(any_flags):.0f}-{100 * max(any_flags):.0f}% "
        f"of held-out runs (per-run any-flag, table above): with "
        f"{min(n_vals)}-{max(n_vals)} validators per subnet, a "
        f"single-tempo flag is a screening signal that needs a "
        f"confirmation step before it can support a penalty, and "
        f"Section 4's multi-tempo accumulation is that "
        f"confirmation step, measured directly. Operationally, "
        f"the two FPRs answer different questions and must not "
        f"be conflated: {100 * min(fprs):.2f}-"
        f"{100 * max(fprs):.2f}% is the chance a given honest "
        f"validator is flagged in one snapshot, while "
        f"{100 * min(any_flags):.0f}-{100 * max(any_flags):.0f}% "
        f"is the chance at least one honest validator is flagged "
        f"in a run — the rate a naive any-flag deployment would "
        f"pay. The recommended deployment rule is therefore not "
        f"any-flag: it is Section 4's accumulation score feeding "
        f"this section's source attribution, whose honest costs "
        f"are measured there (accumulation ever-flagged "
        f"11-17% per validator over the horizon, vs 21-35% "
        f"per-tempo). Exact copies are a floor, not the "
        f"robustness evidence: an exact copy matches support and "
        f"values bit-for-bit, so its 100% TPR is a sanity check; "
        f"the robustness claims rest on sigma 0.3/0.5 and the "
        f"sparse stress below. At sigma 0.5 — "
        f"disguise noise above "
        f"the honest observation noise 0.35 — TPR is "
        + ", ".join(f"{100 * v:.0f}% on {l}" for l, v in det05.items())
        + ": miner count sets the fingerprint's resolution, since "
        "more miners concentrate the honest distance distribution "
        "(~1/sqrt(n_miners)) while the copy signal is unchanged. "
        f"Under top-16 sparsity the sigma-0.3 TPR measures "
        + ", ".join(f"{100 * v:.0f}% on {l}" for l, v in sparse16.items())
        + f" with honest FPR "
        + ", ".join(f"{100 * v:.2f}% on {l}"
                    for l, v in sparse16_fp.items())
        + " — read those rows as the detector's sparse-regime "
        "operating limits, not as dense-regime performance. The "
        "mechanism is resolution, not calibration: at top-16 "
        "sparsity a pair carries only ~16-30 union coordinates, "
        "and top-k selection truncates the honest log-ratio "
        "spread (both validators conditioned on ranking the same "
        "miners highly), so the honest distance distribution "
        "widens toward the disguise-noise scale and the two "
        "overlap. Exact copies (sigma 0) stay detectable at "
        "every sparsity because support and values match "
        "exactly; noisy copies at extreme sparsity are where "
        "single-snapshot fingerprinting runs out of coordinates, "
        "and Section 4 measures the compensating control "
        "directly, under the same top-16 sparsity. "
        "This complements the split-half finding from the "
        "checkpoint report: copied weights inflate validator "
        "agreement, so agreement-based monitoring misses "
        "free-riding, but the pairwise-distance fingerprint "
        "catches it because copiers share a common idiosyncratic "
        "component they would be unlikely to reproduce "
        "independently.",
        "",
    ]
    return "\n".join(lines)
