# Calibration comparison — offline pipeline validation

**Status: pipeline validation on synthetic fixtures, not chain data.**
The live fetch (`lab/fetch_metagraph.py`) could not reach the chain
from the preparation environment (egress policy blocks websocket /
POST; see `../examples-live/FETCH_STATUS.md`). To verify the full
post-processing pipeline anyway, three fixtures shaped exactly like
decoded `NeuronInfoLite` runtime output (integer rao stakes,
u16-normalized incentive/dividends, `validator_permit` flags) were
run through the live parsing path
(`fetch_metagraph.neurons_to_snapshot`, `synthetic: true`), then
calibrated and reported with the standard pipeline (40 seeds per
scenario). Every number below is a fixture output. When the live
fetch runs, real snapshots replace these fixtures one-for-one and
this comparison is regenerated from chain data.

## Fixture profiles vs prior assumptions

| Snapshot | Neurons | Validators (permit) | Miners | Stake sigma (validators) | Stake sigma (all staked) | Top-10 validator stake share |
|---|---|---|---|---|---|---|
| Default params (`examples/`) | — | 24 | 64 | 1.10 (assumed) | — | — |
| Synthetic snapshot (`examples-calibrated/`) | 128 | 128 staked (no permits) | 128 | 1.05 | 1.05 | — |
| Fixture netuid 1 | 256 | 64 | 192 | 2.34 | 3.54 | 81.7% |
| Fixture netuid 8 | 256 | 48 | 208 | 1.93 | 3.39 | 88.3% |
| Fixture netuid 19 | 192 | 32 | 160 | 2.60 | 3.19 | 95.9% |

Two calibration mechanics this exposes:

1. **Permit-aware sigma matters.** Computing lognormal sigma over
   *all* staked neurons (the pre-existing behavior for snapshots
   without permit data) gives 3.2–3.5 on these fixtures, because
   near-zero miner stakes stretch the log distribution. The
   consensus-relevant concentration is the permit holders' sigma
   (1.9–2.6). `params_from_snapshot` now uses permit holders when
   the snapshot carries permits, which real metagraphs do.
2. **Scale changes the baseline.** Realistic subnet sizes
   (160–208 miners vs the default 64) dilute fixed-size attacks:
   the same 8-identity Sybil split is a smaller share of a larger
   pool.

## Findings under fixture calibration (40 seeds)

| Run | Weight-copy leak (rho vs honest) | Collusion leak @30% (naive) | Collusion leak @50% | Sybil leak (breakeven) | Spam leak | Honest rho |
|---|---|---|---|---|---|---|
| Default (`examples/`) | 8.4% (0.955 vs 0.909) | 1.1% (6.5%) | 9.4% | 16.1% (1.01x) | 21.6% | 0.909 |
| Synthetic-calibrated | 7.1% (0.980 vs 0.977) | 0.2% (2.3%) | 3.4% | 8.5% (0.53x) | 15.6% | 0.977 |
| Fixture netuid 1 | 9.3% (0.934 vs 0.867) | 0.8% (1.8%) | 2.5% | 6.6% (0.41x) | 10.9% | 0.867 |
| Fixture netuid 8 | 8.8% (0.939 vs 0.884) | 0.6% (1.4%) | 2.0% | 5.4% (0.34x) | 10.9% | 0.884 |
| Fixture netuid 19 | 9.6% (0.906 vs 0.844) | 1.4% (2.5%) | 3.5% | 8.2% (0.51x) | 13.6% | 0.844 |

What survives calibration, and what moves:

- **Weight copying still fakes stability.** In every fixture run,
  copying leaks 8.8–9.6% while *raising* split-half rho above the
  honest baseline. The headline warning (agreement ≠ health) is not
  an artifact of the default parameters.
- **The collusion cliff persists but softens at scale.** Leakage at
  50% cartel stake is 2.0–3.5% in the fixtures vs 9.4% at default
  scale: with 32–64 validators the stake-weighted median moves more
  gradually. The concentration ordering still holds — the
  highest-sigma, fewest-validator fixture (netuid 19 profile) leaks
  most at both 30% and 50%.
- **Sybil/spam leakage roughly halves at realistic miner counts**
  (Sybil 16.1% → 5.4–8.2%; spam 21.6% → 10.9–13.6%), and Sybil
  breakevens drop to 0.34–0.51x: at these scales the modeled
  registration cost already exceeds the split's gain, so burn
  headroom is larger than the default-parameter run suggested.
- **Honest split-half rho falls as validator stake concentrates**
  (0.909 at sigma 1.1 → 0.844–0.884 at sigma 1.9–2.6): fewer
  effective validators means the two halves disagree more even with
  no attack. Any real-subnet monitoring threshold for rho must be
  set against the subnet's own concentration, not a universal 0.9.

## What real data still has to settle

- The actual per-subnet sigma, validator counts, and top-10 shares
  (fixtures assume lognormal validator stake; real distributions
  may be heavier-tailed, which would push collusion numbers up).
- Whether real incentive concentration (fixture top-10 incentive
  share: 13–17%) matches the model's quality distribution; the
  current calibration does not fit quality parameters from
  incentive, by design — incentive is an outcome of consensus, not
  latent quality.
- Per-subnet reports (`netuid1/`, `netuid8/`, `netuid19/` here)
  regenerate identically from real snapshots once
  `examples-live/snapshot_netuid<N>.json` exists.
