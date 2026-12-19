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
        mechanism.report_section(mech_results),
        detection.report_section(det_results, transfer=transfer),
        tempo.report_section(tempo_results),
        sparse_tempo.report_section(sparse_results),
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
        "per-part runtimes. `python -m lab.cli final --outdir "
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
