"""Final-submission suite: mechanism search + detection pack + tempo.

Runs roadmap items 3, 5, and 2 on the synthetic default parameterization
and the three real calibrated snapshots (netuid 1/8/19 in
examples-live/), writing metrics JSON, charts, and a combined report
under examples-mechanism/.

    python -m lab.cli final --outdir examples-mechanism
"""

from __future__ import annotations

import os

from . import calibration, detection, mechanism, tempo
from .model import SubnetParams

SNAPSHOTS = {
    "netuid1 (real)": "examples-live/snapshot_netuid1.json",
    "netuid8 (real)": "examples-live/snapshot_netuid8.json",
    "netuid19 (real)": "examples-live/snapshot_netuid19.json",
}


def subnet_params() -> dict:
    params = {"synthetic default": SubnetParams()}
    for label, path in SNAPSHOTS.items():
        snap = calibration.load_snapshot(path)
        params[label] = calibration.params_from_snapshot(snap)
    return params


def run_final(outdir: str = "examples-mechanism",
              mechanism_seeds=range(40), detection_seeds=range(40),
              tempo_seeds=range(24)) -> dict:
    os.makedirs(outdir, exist_ok=True)
    params_by_label = subnet_params()

    mech_results = {label: mechanism.run_subnet(label, params,
                                                seeds=mechanism_seeds)
                    for label, params in params_by_label.items()}
    mech_out = mechanism.write_outputs(mech_results, outdir)

    det_results = {label: detection.evaluate_subnet(
        params, cal_seeds=detection_seeds, test_seeds=detection_seeds)
        for label, params in params_by_label.items()}
    det_out = detection.write_outputs(det_results, outdir)

    tempo_results = {label: tempo.evaluate_subnet(params, seeds=tempo_seeds)
                     for label, params in params_by_label.items()}
    tempo_out = tempo.write_outputs(tempo_results, outdir)

    report = "\n".join([
        "# Subnet Robustness Lab — mechanism search, detection pack, "
        "and multi-tempo sleeper analysis",
        "",
        "Final-submission results for roadmap items 3 (mechanism "
        "search), 5 (detection pack), and 2 (multi-tempo bond "
        "dynamics). Four parameterizations: the synthetic default "
        "(64 miners, 24 validators, stake sigma 1.1) and the real "
        "calibrated snapshots for netuid 1/8/19 (256 neurons each, "
        "blocks 9749956-9749976; calibration derives miner/validator "
        "counts and stake sigma from validator-permit holders — see "
        "`examples-live/FETCH_STATUS.md`). All numbers are simulation "
        "outputs from the simplified consensus model with recorded "
        "seeds; costs are normalized units, not TAO. Synthetic and "
        "real-calibrated results are labeled per row and never mixed.",
        "",
        mechanism.report_section(mech_results),
        detection.report_section(det_results),
        tempo.report_section(tempo_results),
        "## Reproduce",
        "",
        "```bash",
        "python -m lab.cli final --outdir examples-mechanism",
        "```",
        "",
        "Seed schemes are recorded in each metrics JSON. Runtime is a "
        "few minutes on a laptop.",
        "",
    ])
    report_path = os.path.join(outdir, "report.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)
    return {"report": report_path, "mechanism": mech_out,
            "detection": det_out, "tempo": tempo_out}
