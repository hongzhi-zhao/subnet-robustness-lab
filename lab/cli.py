"""Command-line interface: python -m lab run --scenario collusion"""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import calibration, engine, final, report
from .model import SubnetParams
from .scenarios import SCENARIOS


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="lab",
                                     description="Subnet Robustness Lab")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="run one scenario across seeds")
    p_run.add_argument("--scenario", choices=SCENARIOS, default="collusion")
    p_run.add_argument("--seeds", type=int, default=40)
    p_run.add_argument("--snapshot", default=None,
                       help="metagraph snapshot JSON for calibration")

    p_all = sub.add_parser("report", help="run all scenarios and write a report")
    p_all.add_argument("--seeds", type=int, default=40)
    p_all.add_argument("--outdir", default="examples")
    p_all.add_argument("--snapshot", default=None)

    p_final = sub.add_parser(
        "final", help="mechanism search + detection pack + multi-tempo "
                      "sleeper analysis + sparse-regime accumulation "
                      "(synthetic + real netuid 1/8/19)")
    p_final.add_argument("--outdir", default="examples-mechanism")

    p_rep = sub.add_parser(
        "reproduce", help="rerun the final suite, rewrite "
                          "requirements.lock, print runtimes and seed schemes")
    p_rep.add_argument("--outdir", default="examples-mechanism")

    args = parser.parse_args(argv)
    params = SubnetParams()
    note = ""
    if getattr(args, "snapshot", None):
        snap = calibration.load_snapshot(args.snapshot)
        params = calibration.params_from_snapshot(snap, params)
        note = (f"Parameters calibrated from metagraph snapshot "
                f"(netuid {snap['netuid']}, {len(snap['neurons'])} neurons"
                + (", synthetic test snapshot" if snap.get("synthetic") else "")
                + f"; stake lognormal sigma = {params.stake_sigma:.2f}).")

    if args.cmd == "reproduce":
        lock = final.write_requirements_lock("requirements.lock")
        print(f"Requirements lock: {lock}")
        with open(lock, encoding="utf-8") as f:
            print(f.read().strip())
        out = final.run_final(outdir=args.outdir)
        t = out["timings"]
        print(f"Report:  {out['report']}")
        print(f"Mechanism metrics: {out['mechanism']['metrics']}")
        print(f"Detection metrics: {out['detection']['metrics']}")
        print(f"Tempo metrics:     {out['tempo']['metrics']}")
        print(f"Sparse tempo metrics: {out['sparse_tempo']['metrics']}")
        print(f"Runtime: mechanism {t['mechanism_s']:.0f}s, "
              f"detection {t['detection_s']:.0f}s, "
              f"tempo {t['tempo_s']:.0f}s, "
              f"sparse tempo {t['sparse_tempo_s']:.0f}s, "
              f"total {t['total_s']:.0f}s")
        print(f"Seed schemes: {final.SEED_SCHEMES}")
        return 0

    if args.cmd == "final":
        out = final.run_final(outdir=args.outdir)
        print(f"Report:  {out['report']}")
        print(f"Mechanism metrics: {out['mechanism']['metrics']}")
        print(f"Detection metrics: {out['detection']['metrics']}")
        print(f"Tempo metrics:     {out['tempo']['metrics']}")
        print(f"Sparse tempo metrics: {out['sparse_tempo']['metrics']}")
        return 0

    if args.cmd == "run":
        res = engine.run_scenario(args.scenario, params,
                                  seeds=range(args.seeds))
        print(json.dumps(res["summary"], indent=2))
        return 0

    results = {name: engine.run_scenario(name, params, seeds=range(args.seeds))
               for name in SCENARIOS}
    sweep = engine.sweep_collusion(params)
    out = report.write_report(results, sweep, args.outdir, params_note=note)
    print(f"Report:  {out['report']}")
    print(f"Metrics: {out['metrics']}")
    for k, v in out["charts"].items():
        print(f"Chart {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
