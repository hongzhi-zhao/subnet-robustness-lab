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

Run the smoke tests:

```bash
PYTHONPATH=. python tests/test_lab.py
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

## Roadmap

- Real metagraph calibration against live subnets (read-only RPC).
  Fetch tooling implemented (`lab/fetch_metagraph.py`) and the
  calibration pipeline verified offline on labeled synthetic
  fixtures (`examples-live-offline/`); the live fetch runs with one
  command wherever websocket egress is available
  (`examples-live/FETCH_STATUS.md`). Until real snapshots land, all
  calibrated numbers here come from synthetic snapshots.
- Bond-accumulation dynamics across tempos (multi-round attacks).
- Mechanism search: sweep clip kappa and registration burn jointly and
  report the Pareto frontier of leakage vs honest-signal fidelity.
- Web dashboard over the same engine.

## Layout

```
lab/model.py        miners, validators, clipped consensus, dividends
lab/scenarios.py    honest baseline + four attacks
lab/metrics.py      leakage, retention, split-half, shrinkage, cost, reversal
lab/engine.py       multi-seed runs and the collusion sweep
lab/calibration.py  metagraph snapshot loading and parameter calibration
lab/fetch_metagraph.py  read-only live metagraph fetch (public RPC)
lab/report.py       charts + markdown report
lab/cli.py          command-line interface
run_demo.py         one-command full run
tests/test_lab.py   smoke tests
examples/           generated report, metrics, charts
docs/               design document, demo script, checkpoint field list
```

## License

MIT
