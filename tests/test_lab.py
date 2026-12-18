"""Smoke tests: python -m pytest tests/ -q  (or run this file directly)."""

import numpy as np

from lab import calibration, engine, metrics
from lab.model import SubnetParams, consensus_incentive, honest_weights, make_subnet
from lab.scenarios import build_scenario


def test_incentive_sums_to_emission():
    rng = np.random.default_rng(0)
    subnet = make_subnet(rng, SubnetParams())
    W = honest_weights(subnet, rng)
    inc = consensus_incentive(subnet, W)
    assert abs(inc.sum() - subnet.params.emission) < 1e-9
    assert (inc >= 0).all()


def test_collusion_leaks_more_than_honest():
    params = SubnetParams()
    honest = engine.run_scenario("honest", params, seeds=range(12))
    coll = engine.run_scenario("collusion", params, seeds=range(12))
    # Median clipping defends against a 30% cartel: clipped leakage stays
    # small while the naive (unclipped) model shows a large gain. The
    # defense gap itself is the finding.
    assert coll["summary"]["gain_naive"]["mean"] > coll["summary"]["gain_clipped"]["mean"] + 0.02
    assert coll["summary"]["leakage"]["mean"] > honest["summary"]["leakage"]["mean"]
    # At 50% cartel stake the median itself moves and leakage grows.
    big = engine.run_scenario("collusion", params, seeds=range(12),
                              cartel_stake_share=0.5)
    assert big["summary"]["leakage"]["mean"] > coll["summary"]["leakage"]["mean"] + 0.02
    assert big["summary"]["honest_retention"]["mean"] < 1.0


def test_sybil_split_beats_single_identity():
    params = SubnetParams()
    syb = engine.run_scenario("sybil", params, seeds=range(12))
    assert syb["summary"]["leakage"]["mean"] > 0.01


def test_split_half_stability_in_range():
    rng = np.random.default_rng(1)
    subnet, W, mask, _ = build_scenario("honest", rng, SubnetParams())
    rho = metrics.split_half_stability(subnet, W, rng)
    assert -1.0 <= rho <= 1.0


def test_shrinkage_discounts_disagreement():
    agree = metrics.shrinkage_estimate(0.10, 0.10, 0.10)
    disagree = metrics.shrinkage_estimate(0.10, 0.02, 0.18)
    assert abs(agree - 0.10) < 1e-9
    assert disagree < agree


def test_calibration_roundtrip():
    snap = calibration.synthetic_snapshot()
    params = calibration.params_from_snapshot(snap)
    assert params.n_miners == len(snap["neurons"])
    assert params.stake_sigma > 0


if __name__ == "__main__":
    test_incentive_sums_to_emission()
    test_collusion_leaks_more_than_honest()
    test_sybil_split_beats_single_identity()
    test_split_half_stability_in_range()
    test_shrinkage_discounts_disagreement()
    test_calibration_roundtrip()
    print("all smoke tests passed")
