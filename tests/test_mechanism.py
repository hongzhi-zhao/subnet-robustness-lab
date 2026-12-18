"""Mechanism-search tests: python -m pytest tests/test_mechanism.py -q
(or run this file directly)."""

import numpy as np

from lab import mechanism
from lab.model import SubnetParams


def _fake_evaluation():
    return {
        "fidelity": {"0.5": {"mean": 0.95, "std": 0.01},
                     "1": {"mean": 0.96, "std": 0.01},
                     "inf": {"mean": 0.97, "std": 0.01}},
        "sybil_leakage": {
            "0.5": {"2": {"mean": 0.01}, "8": {"mean": 0.10}},
            "1": {"2": {"mean": 0.01}, "8": {"mean": 0.12}},
            "inf": {"2": {"mean": 0.02}, "8": {"mean": 0.14}},
        },
        "collusion_leakage": {"0.5": {"mean": 0.005},
                              "1": {"mean": 0.01},
                              "inf": {"mean": 0.06}},
    }


def test_best_response_abstains_at_high_burn():
    ev = _fake_evaluation()
    br = mechanism.best_response(ev["sybil_leakage"]["1"], burn=8.0)
    assert br["k_star"] == 0
    assert br["effective_leakage"] == 0.0
    br = mechanism.best_response(ev["sybil_leakage"]["1"], burn=0.25)
    assert br["k_star"] == 8
    assert br["net_benefit"] > 0
    assert br["tempos_to_recoup"] is not None and br["tempos_to_recoup"] > 0


def test_breakeven_burn_matches_cost_model():
    ev = _fake_evaluation()
    # k=8: 0.12 / (8 * 0.02) = 0.75; k=2: 0.01 / 0.04 = 0.25 -> max 0.75.
    assert abs(mechanism.breakeven_burn(ev["sybil_leakage"]["1"]) - 0.75) < 1e-9


def test_pareto_frontier_and_recommendation():
    ev = _fake_evaluation()
    points = mechanism.grid_points(ev, kappas=(0.5, 1.0, float("inf")),
                                   burns=(0.25, 1.0, 2.0, 8.0))
    frontier = mechanism.pareto_frontier(points)
    # Unclipped points leak most through collusion; the frontier must
    # not contain a point dominated on both axes.
    for p in frontier:
        for q in points:
            assert not (q["fidelity"] > p["fidelity"]
                        and q["worst_case_leakage"] < p["worst_case_leakage"])
    rec = mechanism.recommend(points, ev)
    chosen = rec["chosen"]
    assert chosen is not None
    assert chosen["fidelity"] >= rec["fidelity_floor"] - 1e-12
    assert chosen["worst_case_leakage"] <= rec["leakage_ceiling"] + 1e-12
    # Burn holds the stated safety margin over breakeven when the grid allows.
    assert chosen["burn"] >= min(
        mechanism.BURN_SAFETY_FACTOR * rec["chosen_kappa_breakeven_burn"],
        max(p["burn"] for p in points))


def test_evaluate_subnet_small_run():
    res = mechanism.run_subnet("test", SubnetParams(), seeds=range(6))
    ev = res["evaluation"]
    for key, fid in ev["fidelity"].items():
        assert -1.0 <= fid["mean"] <= 1.0
    # Sybil gross leakage grows with identity count at kappa=1.
    leak = ev["sybil_leakage"]["1"]
    assert leak["32"]["mean"] > leak["8"]["mean"] > leak["2"]["mean"]
    # Clipping defends collusion: unclipped leaks more than kappa=1.
    assert (ev["collusion_leakage"]["inf"]["mean"]
            > ev["collusion_leakage"]["1"]["mean"] + 0.01)
    # Fidelity does not collapse under clipping.
    assert ev["fidelity"]["1"]["mean"] > 0.9
    assert len(res["grid"]) == len(mechanism.KAPPAS) * len(mechanism.BURNS)
    assert res["pareto_frontier"]


if __name__ == "__main__":
    test_best_response_abstains_at_high_burn()
    test_breakeven_burn_matches_cost_model()
    test_pareto_frontier_and_recommendation()
    test_evaluate_subnet_small_run()
    print("mechanism tests passed")
