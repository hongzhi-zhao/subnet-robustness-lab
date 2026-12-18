# Subnet Robustness Lab — Design Document

2026 Bittensor Global Hackathon, Track 2 (Tools). Checkpoint #2 working
prototype, 2026-12-18.

## Problem

Bittensor subnets pay miners through validator-weighted consensus. The
mechanism is only as honest as the weights validators submit and the
identities miners register. Known manipulation strategies — validators
copying each other's weights instead of scoring independently, cartels
of validators boosting low-quality miners, Sybil identities splitting
around per-miner caps, and spam miners gaming superficial scoring
signals — are typically discovered after emission has already leaked.

Subnet designers today tune scoring functions and reward parameters by
intuition and post-launch observation. There is no standard way to ask,
before launch: *if 30% of stake colludes, how much emission leaks? At
what registration burn does a Sybil split stop paying? Does our ranking
survive splitting the validator set in half?*

Subnet Robustness Lab answers those questions with adversarial
simulation and a validation discipline borrowed from quantitative
strategy research: split-half consistency, shrinkage by disagreement,
cost stress tests, and mechanism-reversal detection.

## Design

### Consensus model (simplified Yuma)

- Miners hold latent quality `q_i`. Validators observe noisy scores
  (lognormal noise) and emit normalized weight vectors.
- Consensus incentive is the stake-weighted mean of validator weights,
  clipped per miner at `kappa x` the stake-weighted median of weights
  received — the core Yuma clipping idea — then normalized to the
  emission pool.
- Validator dividends use a bond-style proxy: stake multiplied by
  agreement between the validator's weights and consensus.

The model is intentionally a mechanism sandbox, not a chain replica:
bond accumulation over tempos, immunity, and burn curves are abstracted
into normalized units. Conclusions target mechanism *shape* — cliffs,
reversals, breakevens — rather than TAO-denominated amounts.

### Adversarial scenarios

1. **Weight copying (free-riding).** A fraction of validators copy the
   top-stake validator's weight vector. Attackers are the miners the
   leader over-rewards relative to quality.
2. **Validator collusion.** Validators holding a target stake share
   concentrate weights on the lowest-quality miners (cartel miners).
   Swept from 0% to 50% stake share to find the defense cliff.
3. **Sybil split.** A miner gaming one scoring dimension (high
   *presented* quality, low true quality) splits into k identities.
   Per-miner clipping caps a single identity; the split evades the cap.
   Half the validators partially discount detected duplicates. The
   counterfactual is the same attacker as one identity.
4. **Spam flood.** Many low-quality miners enter with inflated observed
   scores (superficial signals), testing scoring-side robustness.

### Metrics

- **Reward leakage** — attacker emission share minus the honest
  counterfactual on the same subnet draw.
- **Honest retention** — honest miners' share relative to baseline.
- **Split-half stability** — Spearman correlation of miner rankings
  computed from two disjoint validator halves, averaged over random
  splits. This is the direct transfer of split-half validation: a
  ranking that only one half of the validator set believes is fragile.
- **Shrunk leakage** — the leakage estimate discounted by split-half
  disagreement (`gain * gain^2 / (gain^2 + var_half)`). Headline gains
  that the halves disagree on collapse toward zero, exactly as an
  in-sample trading gain that fails out-of-sample is discounted.
- **Cost sensitivity** — attacker benefit/cost as the unit attack cost
  (registration burn per identity, locked stake for cartels) scales
  0.5x–4x, with the breakeven multiplier.
- **Mechanism reversal** — sign flip of attack gain between the naive
  unclipped model and clipped consensus. A reversal means conclusions
  drawn from the wrong model variant are not just imprecise but wrong.

### Calibration

`lab/calibration.py` loads a metagraph snapshot JSON (per-neuron stake
and incentive, exportable from any Subtensor RPC or explorer) and
derives miner count and stake concentration (lognormal sigma) for the
simulation. When a snapshot carries `validator_permit` flags (real
metagraphs do), sigma and validator count come from permit holders —
the stake that actually sets weights — not from all staked neurons.
A labeled synthetic snapshot generator supports pipeline testing
without chain access.

`lab/fetch_metagraph.py` implements the live read-only fetch:
`NeuronInfoRuntimeApi.get_neurons_lite` over a public websocket
endpoint, writing snapshots with source, timestamp, and block height
(`synthetic: false`). No wallet, keys, or transactions are involved.
The fetch could not execute in the sandbox where it was prepared
(egress policy blocks websocket/POST; the Taostats API requires a
key) — the attempt is recorded in `examples-live/FETCH_STATUS.md`,
and the full post-processing pipeline is verified offline on
runtime-shaped synthetic fixtures in `examples-live-offline/`
(clearly labeled, never presented as chain data). Running the fetch
is a single command in any environment with websocket egress.

## Prototype results (bundled example run)

40 seeds per scenario, default parameters (64 miners, 24 validators,
kappa = 1). Full numbers in `examples/metrics.json`, narrative in
`examples/report.md`.

- **Collusion at 30% stake:** leakage 1.1% under clipped consensus vs
  6.5% naive. The sweep is a cliff: leakage stays ≤2% through 40%
  stake, then jumps to 9.4% at 50% as the stake-weighted median moves.
  Design implication: clipping buys safety exactly until the median is
  captured; stake concentration monitoring matters more than average
  validator honesty.
- **Weight copying:** leakage 8.4% while split-half agreement *rises*
  to 0.955 (honest: 0.909). Copied weights manufacture consensus.
  Any monitoring that equates agreement with health will miss
  free-riding; leakage-vs-quality accounting is required.
- **Sybil split (k=8):** leakage 16.2% (shrunk 15.8%), breakeven cost
  multiplier 1.01x. Registration burn is the binding defense, and the
  margin is thin — a subnet that lowers burn for growth reasons
  re-opens the attack.
- **Spam flood:** leakage 21.6%, honest retention 0.73, breakeven
  0.34x — the flood needs so many identities that modeled costs
  already make it marginal; scoring signal quality is the lever.

## Architecture

```
lab/model.py        miners, validators, clipped consensus, dividends
lab/scenarios.py    honest baseline + four attacks (seeded, reproducible)
lab/metrics.py      leakage, retention, split-half, shrinkage, cost, reversal
lab/engine.py       multi-seed aggregation + collusion stake sweep
lab/calibration.py  metagraph snapshot -> simulation parameters
lab/fetch_metagraph.py  read-only live metagraph fetch (public RPC)
lab/report.py       charts (matplotlib) + markdown report
lab/cli.py          `run` one scenario / `report` full suite
```

One command (`python run_demo.py`) reproduces the bundled report in
under a minute on a laptop. All randomness is seeded; `metrics.json`
records every aggregate behind the report.

## Roadmap to final submission (2027-01-19)

1. Live read-only metagraph calibration for 2–3 public subnets;
   per-subnet robustness reports. **Status: done (2026-12-18).**
   Real snapshots for netuid 1/8/19 (blocks 9749956–9749976, 256
   neurons each) in `examples-live/`, with per-subnet reports
   (40 seeds). The runtime API the fetcher originally targeted was
   removed in current Subtensor; the fetcher now reads
   SubtensorModule storage directly. Real-data findings: weight
   copying leaks 10.9–11.7% (above the synthetic 8.4%), collusion
   1.7–2.2%, Sybil ~5%, spam ~9.4% (diluted from synthetic 21.6%).
   Details in `examples-live/FETCH_STATUS.md`.
2. Multi-tempo bond dynamics: attacks that build bonds slowly
   (sleeper validators) and delayed-detection analysis.
3. Mechanism search: joint sweep of clip kappa and registration burn;
   Pareto frontier of leakage vs honest-signal fidelity (rank
   correlation between incentive and true quality).
4. Web dashboard over the same engine (scenario builder, live charts).
5. Detection pack: weight-copying fingerprinting (pairwise weight
   similarity vs stake-adjusted null) as a monitoring companion.

## Honesty and scope

- Simplified consensus; no claim of chain-identical dynamics.
- Parametric quality/stake distributions unless calibrated; synthetic
  snapshots are labeled and never presented as chain data.
- Costs are normalized units; breakevens are relative measures.
- All results are simulation outputs with recorded seeds, reproducible
  from the repository alone.
