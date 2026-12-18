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
lab/mechanism.py    kappa x burn sweep, Pareto frontier, recommendations
lab/detection.py    weight-copying fingerprinting + calibrated thresholds
lab/tempo.py        multi-tempo EMA bonds + sleeper detection delay
lab/final.py        final suite: mechanism + detection + tempo reports
lab/cli.py          `run` / `report` / `final` subcommands
```

One command (`python run_demo.py`) reproduces the bundled report in
under a minute on a laptop. All randomness is seeded; `metrics.json`
records every aggregate behind the report.

## Final-submission results (roadmap items 2, 3, 5)

Full report, metrics, and charts in `examples-mechanism/`
(`python -m lab.cli final` reproduces). All four parameterizations:
synthetic default plus real calibrated netuid 1/8/19.

- **Mechanism search (item 3, `lab/mechanism.py`).** Joint sweep of
  clip kappa (0.5–inf) x registration burn (0.25x–8x unit cost) with a
  best-response Sybil attacker (k in {2,4,8,16,32}, abstains when
  unprofitable); Pareto frontier of worst-case leakage (max of Sybil
  effective leakage and 30%-cartel collusion) vs honest-signal
  fidelity (Spearman incentive vs true quality), 40 seeds, common
  random numbers across kappa. Findings: kappa is a weak Sybil lever
  (k=8 gross leakage moves only 15.0% -> 16.3% from kappa=0.5 to
  unclipped on the synthetic default; 6.2% -> 6.2% on netuid1)
  because split identities sit under the clip; on the synthetic
  default kappa prices collusion (1.1% at kappa=1 vs 6.3% unclipped),
  while on real subnets (stake sigma 4.2–4.8) clipping barely binds
  and collusion leakage (~2%) is diluted across ~245 miners. Burn is
  the binding Sybil defense: single-tempo breakeven burns are 0.95x
  (synthetic) and 0.33–0.38x (real) at kappa=1, but burn is one-time
  while leakage recurs, so deterring a 50-tempo attacker needs
  ~47x (synthetic) or ~17–19x (real) unit cost. Recommended points
  (fidelity floor and leakage ceiling derived from each grid):
  synthetic kappa=1, burn=2x; netuid1 kappa=1.5, burn=1x; netuid8
  kappa=1.25, burn=1x; netuid19 kappa=1.25, burn=1x — with the
  amortization caveat above.
- **Detection pack (item 5, `lab/detection.py`).** Weight-copying
  fingerprint: normalized pairwise log-ratio distance
  z(i,j) = std(log w_i - log w_j)^2 / (sigma_i^2 + sigma_j^2), with
  two-stage robust scale estimation, per-subnet honest-calibrated
  thresholds (99th percentile), chi-square analytic-null p-values,
  and highest-stake source attribution. A residual-correlation
  statistic against a consensus reference was implemented first and
  rejected: at 11–15 validators copiers contaminate the reference
  and falsely flag over 60% of honest validators in copy runs;
  pairwise differences have no reference to contaminate. Measured:
  honest false positives 0.23–1.17% per validator; detection 100%
  for exact copies and noise sigma <= 0.15 on all subnets, 98–100%
  at sigma 0.3, and at sigma 0.5 (disguise noise above honest
  observation noise) 51% on the synthetic default vs 100% on the
  real subnets — miner count sets fingerprint resolution.
- **Multi-tempo bond dynamics (item 2, `lab/tempo.py`).** Minimal
  loop: bonds accumulate as an EMA (alpha=0.2) of stake x agreement;
  a median-stake sleeper scores honestly for 10 tempos, then copies
  the leader. The detector flags it in the first tempo after the
  switch at noise <= 0.3 on every subnet (mean delay 0.0; 0.25
  tempos at noise 0.5 on the synthetic default, max 2), and
  within-horizon detection is 100% everywhere — repeated tempos
  accumulate detection chances. A single sleeper redirects little
  per tempo on real subnets (exceeds 1% of the pool in at most 8%
  of runs; cumulative 0.5–3.2% of one pool over 20 attack tempos)
  and its bond dividend is unchanged by the switch: under this
  dividend proxy free-riding is not self-deterring.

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
   **Status: done (2026-12-18)** — minimal EMA-bond loop with
   sleeper detection-delay measurements; see Final-submission
   results above and `examples-mechanism/`.
3. Mechanism search: joint sweep of clip kappa and registration burn;
   Pareto frontier of leakage vs honest-signal fidelity (rank
   correlation between incentive and true quality).
   **Status: done (2026-12-18)** — see Final-submission results
   above and `examples-mechanism/`.
4. Web dashboard over the same engine (scenario builder, live charts).
   **Status: not built.** The CLI + generated reports are the
   submission interface; a dashboard remains future work.
5. Detection pack: weight-copying fingerprinting (pairwise weight
   similarity vs stake-adjusted null) as a monitoring companion.
   **Status: done (2026-12-18)** — pairwise log-ratio distance
   fingerprint with per-subnet calibrated thresholds and analytic
   null; see Final-submission results above.

## Honesty and scope

- Simplified consensus; no claim of chain-identical dynamics.
- Parametric quality/stake distributions unless calibrated; synthetic
  snapshots are labeled and never presented as chain data.
- Costs are normalized units; breakevens are relative measures.
- All results are simulation outputs with recorded seeds, reproducible
  from the repository alone.
