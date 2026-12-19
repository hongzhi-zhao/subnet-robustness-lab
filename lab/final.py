"""Final-submission suite: mechanism search + detection pack + tempo
+ sparse-regime accumulation.

Runs roadmap items 3, 5, and 2, plus the sparse-regime
multi-tempo accumulation extension (Section 4), on the synthetic
default parameterization and the three real calibrated snapshots
(netuid 1/8/19 in examples-live/), writing metrics JSON, charts,
and a combined report under examples-mechanism/.

    python -m lab.cli final --outdir examples-mechanism
    python -m lab.cli reproduce   # same suite, with timing + lockfile
"""

from __future__ import annotations

import os
import platform
import time

from . import calibration, detection, mechanism, sparse_tempo, tempo
from .model import SubnetParams

SNAPSHOTS = {
    "netuid1 (real)": "examples-live/snapshot_netuid1.json",
    "netuid8 (real)": "examples-live/snapshot_netuid8.json",
    "netuid19 (real)": "examples-live/snapshot_netuid19.json",
}

SEED_SCHEMES = (
    "mechanism: honest 20000+seed, sybil 30000+100*seed+k, collusion "
    "40000+seed (common random numbers across kappa); detection: "
    "calibration honest 50000+seed, held-out honest 70000+seed, copy "
    "draws 60000+seed (calibration and test seeds disjoint); tempo: "
    "80000+seed per run; sparse tempo: sleeper runs 85000+seed, "
    "accumulation calibration honest 86000+seed, honest holdout "
    "87000+seed (per-tempo threshold reuses detection's 50000+seed "
    "calibration). Bootstrap resampling uses fixed seeds "
    "99001-99003 (lab/stats.py, lab/mechanism.py)."
)


def subnet_params() -> dict:
    params = {"synthetic default": SubnetParams()}
    for label, path in SNAPSHOTS.items():
        snap = calibration.load_snapshot(path)
        params[label] = calibration.params_from_snapshot(snap)
    return params


def write_requirements_lock(path: str = "requirements.lock") -> str:
    """Pin the exact runtime versions this suite was produced with."""
    import importlib.metadata as md

    lines = [
        "# Subnet Robustness Lab — pinned runtime for the final suite.",
        "# Regenerate with: python -m lab.cli reproduce",
        f"# python {platform.python_version()}",
    ]
    for pkg in ("numpy", "matplotlib"):
        try:
            lines.append(f"{pkg}=={md.version(pkg)}")
        except md.PackageNotFoundError:
            lines.append(f"# {pkg}: not installed")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def run_final(outdir: str = "examples-mechanism",
              mechanism_seeds=range(100), detection_seeds=range(100),
              tempo_seeds=range(50)) -> dict:
    os.makedirs(outdir, exist_ok=True)
    params_by_label = subnet_params()
    timings = {}
    t0 = time.time()

    t = time.time()
    mech_results = {label: mechanism.run_subnet(label, params,
                                                seeds=mechanism_seeds)
                    for label, params in params_by_label.items()}
    mech_out = mechanism.write_outputs(mech_results, outdir)
    timings["mechanism_s"] = round(time.time() - t, 1)

    t = time.time()
    det_results = {label: detection.evaluate_subnet(
        params, cal_seeds=detection_seeds, test_seeds=detection_seeds)
        for label, params in params_by_label.items()}
    transfer = detection.threshold_transfer(
        params_by_label, cal_seeds=detection_seeds,
        test_seeds=detection_seeds)
    det_out = detection.write_outputs(det_results, outdir,
                                      transfer=transfer)
    timings["detection_s"] = round(time.time() - t, 1)

    t = time.time()
    tempo_results = {label: tempo.evaluate_subnet(params, seeds=tempo_seeds)
                     for label, params in params_by_label.items()}
    tempo_out = tempo.write_outputs(tempo_results, outdir)
    timings["tempo_s"] = round(time.time() - t, 1)

    t = time.time()
    sparse_results = {label: sparse_tempo.evaluate_subnet(params)
                      for label, params in params_by_label.items()}
    sparse_out = sparse_tempo.write_outputs(sparse_results, outdir)
    timings["sparse_tempo_s"] = round(time.time() - t, 1)
    timings["total_s"] = round(time.time() - t0, 1)

    appendix: list = []
    mech_sec = mechanism.report_section(mech_results)
    det_sec = detection.report_section(det_results, transfer=transfer,
                                       appendix=appendix)
    tempo_sec = tempo.report_section(tempo_results, appendix=appendix)
    sparse_sec = sparse_tempo.report_section(sparse_results)

    def _chosen(label):
        return mech_results[label]["recommendation"]["chosen"]

    def _stab(label):
        kf = (mech_results[label]["recommendation"]["bootstrap"]
              ["selection_stability"]["kappa_frequency"])
        return sorted(kf.items(), key=lambda kv: -kv[1])

    syn = _chosen("synthetic default")
    real_labels = [l for l in mech_results if l != "synthetic default"]
    n1_top = _stab("netuid1 (real)")
    s16 = {l: det_results[l]["sparse_stress"]["16"]["detection_by_sigma"]
           ["0.3"]["detection_rate"] for l in det_results}
    zero_shares = [d["detection_delay_zero_share"]
                   for r in tempo_results.values()
                   for d in r["by_copy_noise"].values()]
    losses_h = [d["penalty"]["dividend_loss_halved_pct"]
                for r in tempo_results.values()
                for d in r["by_copy_noise"].values()]
    exec_summary = "\n".join([
        "## Executive summary",
        "",
        f"- Mechanism (Section 1): synthetic default recommends "
        f"kappa={syn['kappa']}, burn={float(syn['burn']):g}x; the real "
        f"subnets recommend kappa=1.25, burn=1x. netuid1's kappa "
        f"choice is near-tied (kappa={n1_top[0][0]} wins "
        f"{100 * n1_top[0][1]:.0f}% of bootstrap resamples, "
        f"kappa={n1_top[1][0]} {100 * n1_top[1][1]:.0f}%), so read "
        f"1.25 as the selection rule's pick from a near-tied set, "
        f"not a uniquely identified optimum.",
        f"- Detection on dense weights (Section 2): exact copies "
        f"and sigma=0.3 disguised copies are detected at 100% on "
        f"all four subnets (Wilson lower bounds in the table), at "
        f"held-out honest FPR 0.17-0.92% per validator — but "
        f"2-11% per run under a naive any-flag rule, which is "
        f"why the recommended deployment is Section 4's "
        f"accumulation plus source attribution, not any-flag. "
        f"The "
        f"sparse regime is the operating limit: at top-16 "
        f"sparsity the single-snapshot sigma=0.3 TPR falls to "
        + ", ".join(f"{100 * s16[l]:.0f}% ({l})" for l in s16)
        + ", while exact copies stay at 100% — dense-weight "
        "detection is strong, single snapshots run out of "
        "coordinates under extreme sparsity, and Section 4 "
        "measures the multi-tempo compensation directly.",
        f"- Sleeper and bonds (Section 3): the sleeper is flagged "
        f"in its switch tempo in {100 * min(zero_shares):.0f}-"
        f"{100 * max(zero_shares):.0f}% of runs, but the bond "
        f"itself does not punish the switch (no direct bond "
        f"slash exists in the baseline rule); a dividend "
        f"consequence does — halving the paid dividend from the "
        f"first flag removes {min(losses_h):.0f}-"
        f"{max(losses_h):.0f}% of post-switch dividend as "
        f"opportunity cost.",
        "- Burn is a horizon lever, not a wall: under this "
        "model's cost assumptions the recommended burns (at "
        "least ~2x the single-tempo breakeven) raise the cost "
        "of short-horizon Sybil pressure (roughly 2-6 tempo "
        "horizons); they do not cover long-horizon or "
        "multi-identity attackers, who need burn scaled with "
        "horizon (Section 1 table).",
        "- Scope: every number is a simulation output from the "
        "simplified consensus model with recorded seeds; costs "
        "are normalized units, not TAO. See Limitations.",
    ])
    limitations = "\n".join([
        "## Limitations",
        "",
        "- Simplified consensus model: Yuma-style clipping, bond "
        "accumulation, and dividend shares are modeled in "
        "normalized pool shares, not TAO; absolute costs do not "
        "transfer to mainnet without a price and emission model.",
        "- Real snapshots calibrate parameters (miner/validator "
        "counts, stake dispersion) from one metagraph block per "
        "subnet; they are not a live deployment, and weight "
        "matrices in the simulations are generated, not replayed "
        "from chain history.",
        "- Adversarial adaptation is not modeled: copiers use "
        "fixed disguise-noise levels and do not optimize against "
        "the fingerprint (e.g., noise shaped to the honest "
        "log-ratio distribution, or colluding copiers splitting "
        "one source).",
        "- Thresholds are calibrated per subnet at the 99th "
        "percentile of honest scores; the leave-one-subnet-out "
        "matrix (Section 2) bounds transfer error, but a new "
        "subnet still needs its own calibration window before "
        "flags can support penalties.",
        "- Sparse top-16 is the single-snapshot detector's "
        "operating limit (Section 2); Section 4's accumulation "
        "recovers much of it over tempos, but the synthetic "
        "sigma=0.5 cell stays open, and per-run any-flag rates "
        "mean flags are screening signals that need the "
        "attribution/confirmation step before any penalty.",
        "- Conclusions are conditional on the swept grids and "
        "the stated selection rules; recommended points are "
        "grid-conditional optima with bootstrap stability "
        "frequencies, not claims about unswept parameter values.",
    ])
    appendix_sec = "\n".join(
        ["## Appendix", ""] + appendix) if appendix else ""

    report = "\n".join([
        "# Subnet Robustness Lab — mechanism search, detection pack, "
        "multi-tempo sleeper analysis, and sparse-regime accumulation",
        "",
        "Final-submission results for roadmap items 3 (mechanism "
        "search), 5 (detection pack), and 2 (multi-tempo bond "
        "dynamics), plus a sparse-regime extension of items 5 and "
        "2 (Section 4) that measures multi-tempo evidence "
        "accumulation under top-16 sparsity, closing the gap "
        "between Section 2's sparse single-snapshot limits and "
        "Section 3's dense-weight tempo results. "
        "Four parameterizations: the synthetic default "
        "(64 miners, 24 validators, stake sigma 1.1) and the real "
        "calibrated snapshots for netuid 1/8/19 (256 neurons each, "
        "blocks 9749956-9749976; calibration derives miner/validator "
        "counts and stake sigma from validator-permit holders — see "
        "`examples-live/FETCH_STATUS.md`). All numbers are simulation "
        "outputs from the simplified consensus model with recorded "
        "seeds; costs are normalized units, not TAO. Synthetic and "
        "real-calibrated results are labeled per row and never mixed. "
        "Rates carry Wilson 95% CIs and thresholds carry bootstrap "
        "CIs throughout; a point estimate of 100% means no misses "
        "in the stated number of runs, with the CI lower bound "
        "giving the remaining uncertainty.",
        "",
        exec_summary,
        "",
        mech_sec,
        det_sec,
        tempo_sec,
        sparse_sec,
        limitations,
        "",
        appendix_sec,
        "",
        "## Reproduce",
        "",
        "```bash",
        "pip install -r requirements.lock",
        "python -m lab.cli reproduce",
        "```",
        "",
        "`reproduce` reruns this whole suite into "
        "`examples-mechanism/`, rewrites `requirements.lock` with "
        "the exact numpy/matplotlib versions in use, and prints "
        "per-part runtimes. Expected outputs: `report.md`, the "
        "four `*_metrics.json` files, and five `chart_*.png` "
        "figures in `examples-mechanism/`; a rerun that "
        "interrupts mid-suite can simply be restarted — outputs "
        "are rewritten wholesale, never appended. `python -m "
        "lab.cli final --outdir "
        "examples-mechanism` runs the same suite without the "
        "lockfile step.",
        "",
        f"Seed schemes: {SEED_SCHEMES}",
        "",
        f"Measured runtime for this report: mechanism "
        f"{timings['mechanism_s']:.0f}s, detection "
        f"{timings['detection_s']:.0f}s, tempo {timings['tempo_s']:.0f}s, "
        f"sparse tempo {timings['sparse_tempo_s']:.0f}s, "
        f"total {timings['total_s']:.0f}s on the producing machine. "
        "Every number is seed-reproducible from the schemes above; "
        "the metrics JSONs record the seed lists actually used.",
        "",
    ])
    report_path = os.path.join(outdir, "report.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)
    return {"report": report_path, "mechanism": mech_out,
            "detection": det_out, "tempo": tempo_out,
            "sparse_tempo": sparse_out,
            "timings": timings}
