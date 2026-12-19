"""Sparse-regime accumulation tests:
python -m pytest tests/test_sparse_tempo.py -q (or run this file
directly). Fixed seeds throughout; small seed counts keep the
integration test within ~30 seconds."""

import numpy as np

from lab import sparse_tempo
from lab.model import SubnetParams


def test_window_sums_values_and_warmup():
    scores = np.arange(10.0).reshape(5, 2)
    a = sparse_tempo.window_sums(scores, window=3)
    assert a.shape == scores.shape
    assert np.isnan(a[:2]).all()  # warm-up rows never fire
    assert a[2].tolist() == [6.0, 9.0]
    assert a[3].tolist() == [12.0, 15.0]
    assert a[4].tolist() == [18.0, 21.0]
    # Window 1 is the identity; window longer than T stays all-NaN.
    assert np.array_equal(sparse_tempo.window_sums(scores, window=1),
                          scores)
    assert np.isnan(sparse_tempo.window_sums(scores, window=6)).all()


def test_simulate_sparse_run_structure():
    run = sparse_tempo.simulate_sparse_run(SubnetParams(), seed=0,
                                           seed_base=85_000,
                                           copy_noise=0.0)
    assert run["scores"].shape == (30, 24)
    assert run["sleeper"] != run["leader"]
    assert np.isfinite(run["scores"]).all()
    # Exact sparse copy: the sleeper's post-switch score saturates
    # far above its honest pre-switch scores.
    post = run["scores"][15, run["sleeper"]]
    pre = run["scores"][:10, run["sleeper"]].mean()
    assert post > pre + 3.0
    # Same seed_base with switch off: identical scores before the
    # switch tempo (no copy noise is drawn before it in either run).
    honest = sparse_tempo.simulate_sparse_run(SubnetParams(), seed=0,
                                              seed_base=85_000,
                                              copy_noise=0.0,
                                              switch=False)
    assert np.array_equal(run["scores"][:10], honest["scores"][:10])
    assert honest["sleeper"] == run["sleeper"]


def test_evaluate_subnet_small_seeds():
    res = sparse_tempo.evaluate_subnet(SubnetParams(),
                                       cal_seeds=range(8),
                                       eval_seeds=range(4),
                                       sigmas=(0.3,))
    assert res["top_k"] == 16 and res["window"] == 5
    assert res["cal_seeds"] == list(range(8))
    assert res["eval_seeds"] == list(range(4))
    assert res["threshold_per_tempo"] > 0
    assert res["threshold_accum"] > 0
    lo, hi = res["threshold_accum_ci95"]
    assert lo <= res["threshold_accum"] <= hi
    for rule in ("per_tempo", "accum"):
        h = res["honest_holdout"][rule]
        assert h["n_runs"] == 4
        assert 0.0 <= h["ever_flagged_rate"] <= 1.0
        assert 0.0 <= h["any_flag_rate"] <= 1.0
        # Any-flag (per run) dominates ever-flagged (per validator).
        assert h["any_flag_rate"] >= h["ever_flagged_rate"] - 1e-12
        elo, ehi = h["ever_flagged_rate_ci95"]
        assert 0.0 <= elo <= h["ever_flagged_rate"] <= ehi <= 1.0
        d = res["by_sigma"]["0.3"][rule]
        assert d["n_runs"] == 4
        assert 0.0 <= d["detected_rate"] <= 1.0
        dlo, dhi = d["detected_rate_ci95"]
        assert 0.0 <= dlo <= d["detected_rate"] <= dhi <= 1.0
        cdf = [d["detection_delay_cdf"][k]
               for k in ("0", "1", "2", "3", "5", "10")]
        assert all(0.0 <= v <= 1.0 for v in cdf)
        assert cdf == sorted(cdf)  # CDF is non-decreasing
        assert cdf[-1] <= d["detected_rate"] + 1e-12
        assert len(d["delays"]) == 4
        if d["detected_delays"]:
            assert d["detection_delay_median"] is not None
            assert 0 <= d["detection_delay_median"] <= 19
            assert d["detection_delay_p95"] >= d["detection_delay_median"]
        else:
            assert d["detection_delay_median"] is None
    # Exact-copy sanity at the score level: with sigma 0 the
    # per-tempo rule must catch the sleeper in the switch tempo.
    res0 = sparse_tempo.evaluate_subnet(SubnetParams(),
                                        cal_seeds=range(8),
                                        eval_seeds=range(4),
                                        sigmas=(0.0,))
    d0 = res0["by_sigma"]["0"]["per_tempo"]
    assert d0["detected_rate"] == 1.0
    assert d0["detection_delay_cdf"]["0"] == 1.0


if __name__ == "__main__":
    test_window_sums_values_and_warmup()
    test_simulate_sparse_run_structure()
    test_evaluate_subnet_small_seeds()
    print("sparse tempo tests passed")
