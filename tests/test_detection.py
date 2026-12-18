"""Detection-pack tests: python -m pytest tests/test_detection.py -q
(or run this file directly). Fixed seeds throughout."""

import numpy as np

from lab import calibration, detection
from lab.model import SubnetParams
from lab.scenarios import build_scenario


def _threshold(params):
    return detection.calibrate_threshold(params, seeds=range(20))["threshold"]


def test_honest_runs_rarely_flag():
    params = SubnetParams()
    thr = _threshold(params)
    flagged = 0
    total = 0
    for seed in range(20):
        rng = np.random.default_rng(70_000 + seed)
        subnet, W, _, _ = build_scenario("honest", rng, params)
        det = detection.detect_copiers(subnet.stake, W, thr)
        flagged += len(det["flagged"])
        total += subnet.n_validators
    assert flagged / total <= 0.03


def test_exact_copy_flags_copiers_not_leader():
    params = SubnetParams()
    thr = _threshold(params)
    for seed in range(10):
        rng = np.random.default_rng(60_000 + seed)
        subnet, W, _, meta = build_scenario("weight_copy", rng, params)
        det = detection.detect_copiers(subnet.stake, W, thr)
        assert set(meta["copiers"]) <= set(det["flagged"])
        assert meta["leader"] not in det["flagged"]
        assert meta["leader"] in det["sources"]
        # Exact copies sit at z = 0 with overwhelming analytic significance.
        for pair in det["pairs"]:
            if pair["copier"] in meta["copiers"]:
                assert pair["z"] < 0.05
                assert pair["analytic_pvalue"] < 1e-6


def test_noisy_copy_detection_degrades_gracefully():
    params = SubnetParams()
    res = detection.evaluate_subnet(params, cal_seeds=range(20),
                                    test_seeds=range(20))
    det = res["detection_by_sigma"]
    assert det["0"]["detection_rate"] >= 0.95
    assert det["0.15"]["detection_rate"] >= 0.9
    assert det["0.3"]["detection_rate"] >= 0.8
    # Heavier disguise noise cannot help the detector.
    assert det["0.5"]["detection_rate"] <= det["0.15"]["detection_rate"]
    assert res["honest_false_positives"]["per_validator_rate"] <= 0.03
    for sigma in ("0", "0.15", "0.3"):
        assert det[sigma]["false_flag_rate_honest"] <= 0.05


def test_real_calibrated_params_detect():
    snap = calibration.load_snapshot("examples-live/snapshot_netuid8.json")
    params = calibration.params_from_snapshot(snap)
    res = detection.evaluate_subnet(params, cal_seeds=range(16),
                                    test_seeds=range(16))
    assert res["detection_by_sigma"]["0"]["detection_rate"] >= 0.95
    assert res["detection_by_sigma"]["0.3"]["detection_rate"] >= 0.9
    assert res["honest_false_positives"]["per_validator_rate"] <= 0.03


def test_analytic_pvalue_monotone():
    assert detection.analytic_pvalue(0.0, 64) < detection.analytic_pvalue(0.5, 64)
    assert detection.analytic_pvalue(1.0, 64) > 0.4


if __name__ == "__main__":
    test_honest_runs_rarely_flag()
    test_exact_copy_flags_copiers_not_leader()
    test_noisy_copy_detection_degrades_gracefully()
    test_real_calibrated_params_detect()
    test_analytic_pvalue_monotone()
    print("detection tests passed")
