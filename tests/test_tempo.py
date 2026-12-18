"""Multi-tempo sleeper tests: python -m pytest tests/test_tempo.py -q
(or run this file directly). Fixed seeds throughout."""

import numpy as np

from lab import detection, tempo
from lab.model import SubnetParams


def _run(noise, seed=0):
    params = SubnetParams()
    thr = detection.calibrate_threshold(params, seeds=range(20))["threshold"]
    return tempo.simulate_run(params, seed, thr, copy_noise=noise)


def test_no_redirection_before_switch():
    run = _run(0.0)
    for row in run["rows"]:
        if row["tempo"] < 10:
            assert row["redirected_share"] == 0.0
    post = [r for r in run["rows"] if r["tempo"] >= 10]
    assert np.mean([r["redirected_share"] for r in post]) > 0


def test_exact_copy_sleeper_flagged_immediately():
    for seed in range(5):
        run = _run(0.0, seed=seed)
        assert run["detection_delay"] == 0


def test_noisy_sleeper_detected_within_horizon():
    res = tempo.evaluate_subnet(SubnetParams(), seeds=range(10))
    by_noise = res["by_copy_noise"]
    assert by_noise["0"]["detected_rate"] == 1.0
    assert by_noise["0.15"]["detected_rate"] >= 0.9
    # Bonds do not punish the switch: post-switch bond dividend stays
    # within a factor of two of the honest level (copying the leader
    # keeps agreement with consensus high).
    d = by_noise["0.15"]
    assert d["sleeper_dividend_post_bond"] > 0.5 * d["sleeper_dividend_pre_bond"]
    assert d["redirected_before_flag_mean"] > 0


if __name__ == "__main__":
    test_no_redirection_before_switch()
    test_exact_copy_sleeper_flagged_immediately()
    test_noisy_sleeper_detected_within_horizon()
    print("tempo tests passed")
