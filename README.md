# Subnet Robustness Lab

Stress-test a Bittensor subnet's incentive mechanism before attackers do.

Subnet Robustness Lab simulates Yuma-style consensus under adversarial
validator and miner behavior — weight copying, validator collusion, Sybil
splitting, and low-quality spam floods — and reports how much emission
leaks to attackers, how much honest miners are diluted, and whether the
mechanism's apparent robustness survives split-half validation, shrinkage,
and cost stress. Everything runs locally: no chain access, no TAO, no
funds.

Built for the 2026 Bittensor Global Hackathon, Track 2 (Tools).

## Why

Subnet designers tune scoring and reward parameters with almost no way to
test them against manipulation before launch. The failure modes are known
— copied weights, cartels boosting low-quality miners, Sybil identities
evading per-miner caps — but they are usually discovered in production,
after emission has leaked. This lab turns incentive design into a
measurable engineering discipline: run the attack in simulation, read the
leakage curve, adjust the mechanism, re-run.

## Quick start

Requires Python 3.10+, numpy, matplotlib.

```bash
pip install -r requirements.txt
python run_demo.py            # full run: all scenarios + report + charts
```

Outputs land in `examples/`:

- `report.md` — the robustness report (headline table, findings, charts)
- `metrics.json` — every number behind the report, seed-reproducible
- `chart_*.png` — reward shares, collusion stress curve, split-half
  stability, cost sensitivity

Run a single scenario:

```bash
python -m lab.cli run --scenario collusion --seeds 40
python -m lab.cli run --scenario sybil --seeds 40
```

Calibrate parameters from a metagraph snapshot (JSON export with
per-neuron stake/incentive; see `lab/calibration.py`):

```bash
python -m lab.cli report --snapshot my_metagraph.json --outdir examples-calibrated
```

Fetch a live snapshot read-only from a public Subtensor endpoint
(no wallet, no TAO; requires `substrate-interface` and websocket
egress):

```bash
pip install substrate-interface
python -m lab.fetch_metagraph --netuids 1 8 19 --outdir examples-live
python -m lab.cli report --snapshot examples-live/snapshot_netuid1.json --outdir examples-live/netuid1
```

Snapshots record their source, fetch time, and block height, and
carry `synthetic: false`. Calibration uses validator-permit holders
for stake concentration when permit data is present. Status of the
live fetch and the offline pipeline verification:
`examples-live/FETCH_STATUS.md` and `examples-live-offline/`.

Run the final-submission suite (mechanism search + detection pack +
multi-tempo sleeper analysis on the synthetic default and the real
netuid 1/8/19 calibrations):

```bash
python -m lab.cli final --outdir examples-mechanism
```

Outputs land in `examples-mechanism/`: a combined `report.md`,
`mechanism_metrics.json`, `detection_metrics.json`,
`tempo_metrics.json`, and four charts (Pareto frontier, kappa x burn
heatmap, detection rates, sleeper delay).

Run the tests:

```bash
PYTHONPATH=. python tests/test_lab.py
PYTHONPATH=. python tests/test_mechanism.py
PYTHONPATH=. python tests/test_detection.py
PYTHONPATH=. python tests/test_tempo.py
```

## What it measures

| Metric | Question it answers |
|---|---|
| Reward leakage | How much emission do attackers gain over the honest counterfactual on the same subnet draw? |
| Honest retention | How much are honest miners diluted? |
| Split-half stability | Do two disjoint validator halves agree on the miner ranking (Spearman rho)? |
| Shrunk leakage | Does the leakage estimate survive discounting by split-half disagreement? |
| Cost sensitivity | At what attack-cost multiplier (registration burn, locked stake) does the attack stop paying? |
| Mechanism reversal | Does the attack gain flip sign between the naive unclipped model and clipped consensus? |

The validation discipline — split-half consistency, shrinkage by
disagreement, cost stress, reversal checks — is transferred from
quantitative strategy validation, where a full-sample gain that does not
reproduce out-of-sample is treated as no gain at all. A mechanism that
only looks robust in one model variant gets the same treatment here.

## Findings from the bundled example run

From `examples/report.md` (40 seeds per scenario, default parameters):

- **Median clipping defends against minority cartels.** At 30% cartel
  stake, collusion leakage is ~1.1% under clipped consensus vs ~6.5% in
  the naive model. The defense is a cliff: leakage stays small until the
  cartel nears half the stake, then jumps as the stake-weighted median
  itself moves.
- **Weight copying fakes stability.** Copying leaks ~8.4% of emission
  yet *raises* split-half agreement (0.955 vs 0.909 honest) — copied
  weights make validator halves agree. Stability alone cannot detect
  free-riding.
- **Sybil splitting evades per-miner clipping** (leakage ~16.2%). At the
  modeled unit registration cost the attack roughly breaks even
  (breakeven ~1.01x), so registration burn is the binding defense.
- **Spam floods leak the most** (~21.6%, honest retention 0.73) but need
  many identities; at modeled costs the flood is already marginal
  (breakeven 0.34x), so scoring-side signal quality is the lever.

## Model

A deliberate simplification of Yuma Consensus (`lab/model.py`):

- Miners have latent quality; validators observe noisy scores and emit
  weight vectors.
- Consensus incentive is the stake-weighted mean of validator weights,
  clipped per miner at `clip_kappa` x the stake-weighted median of the
  weights received (the Yuma clipping idea), then normalized.
- Validator dividends use a bond-style proxy: stake x agreement with
  consensus.

Attack scenarios (`lab/scenarios.py`): honest baseline, weight copying
(validators copy the top-stake validator), collusion (cartel validators
boost low-quality cartel miners), Sybil split (one gaming miner splits
into k identities to evade clipping; half the validators partially
discount duplicates), spam flood (many low-quality miners with inflated
observed scores).

## Scope and honesty notes

- This is a mechanism-design sandbox, not a chain replica. Bond
  dynamics, tempo, immunity periods, and registration burn curves are
  modeled in normalized units or omitted; conclusions are about
  mechanism shape (cliffs, reversals, breakevens), not TAO amounts.
- Miner quality and validator stake are parametric unless calibrated
  from a metagraph snapshot. The bundled snapshot generator produces
  labeled synthetic data for pipeline testing only.
- Attack costs are normalized units. The breakeven multiplier is a
  relative robustness measure: how much more expensive an attack must
  become before it stops paying.

## Final-submission findings (mechanism search, detection, tempos)

From `examples-mechanism/report.md` (synthetic default + real
calibrated netuid 1/8/19; 40 seeds per subnet for mechanism and
detection, 24 seeds x 30 tempos for the sleeper analysis):

- **Kappa cannot stop Sybils; burn can, but only against
  short-lived attackers.** Gross Sybil leakage at k=8 barely moves
  across kappa (synthetic: 15.0% at kappa=0.5 to 16.3% unclipped;
  netuid1: 6.2% to 6.2%) because split identities sit under the
  per-miner clip. Single-tempo breakeven burns at kappa=1 are 0.95x
  (synthetic) and 0.33–0.38x (real), but burn is one-time while
  leakage recurs: deterring a 50-tempo attacker needs ~47x
  (synthetic) or ~17–19x (real) unit cost. Recommended points from
  each subnet's Pareto frontier (thresholds derived from the grid):
  synthetic kappa=1, burn=2x; netuid1 kappa=1.5, burn=1x; netuid8
  and netuid19 kappa=1.25, burn=1x.
- **Weight copying is fingerprintable.** The detection pack
  (`lab/detection.py`) uses normalized pairwise log-ratio distances
  between validator weight vectors with per-subnet calibrated
  thresholds. Honest false positives measure 0.23–1.17% per
  validator; detection is 100% for exact copies and disguise noise
  up to sigma 0.15, 98–100% at sigma 0.3, and at sigma 0.5 still
  100% on the real subnets (241–245 miners) vs 51% on the synthetic
  default (64 miners) — miner count sets fingerprint resolution.
  This catches what split-half agreement cannot: copied weights
  *raise* agreement while sharing idiosyncratic noise no honest
  validator could produce independently.
- **Sleeper validators gain nothing from patience.** In the
  multi-tempo bond loop (`lab/tempo.py`), a validator that behaves
  honestly for 10 tempos and then copies the leader is flagged in
  the first tempo after the switch (mean delay 0.0 tempos at
  disguise noise <= 0.3 on every subnet; within-horizon detection
  100%). Its bond dividend is unchanged by the switch — copying
  keeps consensus agreement high — so bonds alone do not deter
  free-riding; detection has to do the work.

## Roadmap

- Real metagraph calibration against live subnets (read-only RPC).
  **Done:** real snapshots for netuid 1/8/19 in `examples-live/`
  with per-subnet reports (`examples-live/FETCH_STATUS.md`).
- Bond-accumulation dynamics across tempos (multi-round attacks).
  **Done:** minimal EMA-bond loop with sleeper detection-delay
  measurements (`lab/tempo.py`, `examples-mechanism/`).
- Mechanism search: sweep clip kappa and registration burn jointly and
  report the Pareto frontier of leakage vs honest-signal fidelity.
  **Done:** `lab/mechanism.py`, `examples-mechanism/`.
- Detection pack: weight-copying fingerprinting as a monitoring
  companion. **Done:** `lab/detection.py`, `examples-mechanism/`.
- Web dashboard over the same engine. Not built; the CLI and
  generated reports are the submission interface.

## Layout

```
lab/model.py        miners, validators, clipped consensus, dividends
lab/scenarios.py    honest baseline + four attacks
lab/metrics.py      leakage, retention, split-half, shrinkage, cost, reversal
lab/engine.py       multi-seed runs and the collusion sweep
lab/calibration.py  metagraph snapshot loading and parameter calibration
lab/fetch_metagraph.py  read-only live metagraph fetch (public RPC)
lab/report.py       charts + markdown report
lab/mechanism.py    kappa x burn sweep, Pareto frontier, recommendations
lab/detection.py    weight-copying fingerprinting + calibrated thresholds
lab/tempo.py        multi-tempo EMA bonds + sleeper detection delay
lab/final.py        final suite orchestration (examples-mechanism/)
lab/cli.py          command-line interface (run / report / final)
run_demo.py         one-command full run
tests/              smoke + mechanism/detection/tempo tests
examples/           generated report, metrics, charts
examples-live/      real netuid 1/8/19 snapshots + per-subnet reports
examples-mechanism/ mechanism search, detection, tempo reports + charts
docs/               design document, demo script, checkpoint field list
```

## License

MIT
