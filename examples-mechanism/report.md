# Subnet Robustness Lab — mechanism search, detection pack, and multi-tempo sleeper analysis

Final-submission results for roadmap items 3 (mechanism search), 5 (detection pack), and 2 (multi-tempo bond dynamics). Four parameterizations: the synthetic default (64 miners, 24 validators, stake sigma 1.1) and the real calibrated snapshots for netuid 1/8/19 (256 neurons each, blocks 9749956-9749976; calibration derives miner/validator counts and stake sigma from validator-permit holders — see `examples-live/FETCH_STATUS.md`). All numbers are simulation outputs from the simplified consensus model with recorded seeds; costs are normalized units, not TAO. Synthetic and real-calibrated results are labeled per row and never mixed.

## 1. Mechanism search (roadmap item 3)

Joint sweep of clip kappa x registration burn (multiplier on the normalized unit registration cost of 0.02 pool shares per identity). The Sybil attacker best-responds over identity counts k in {2, 4, 8, 16, 32} and abstains when no split is profitable; worst-case leakage is the max of Sybil effective leakage and 30%-cartel collusion leakage. Fidelity is the Spearman correlation between consensus incentive and true quality under honest weights. 40 seeds per subnet, common random numbers across kappa. Full grid in `mechanism_metrics.json`; charts in `chart_mechanism_pareto.png` and `chart_mechanism_heatmap.png`.

| Subnet | Default (kappa=1, burn=1) fidelity / worst leakage | Fidelity range over kappa | Sybil breakeven burn (kappa=1) | Recommended point |
|---|---|---|---|---|
| synthetic default | 0.964 / 1.1% | 0.958-0.976 | 0.95x | kappa=1, burn=2x (fidelity 0.964, worst leakage 1.1%) |
| netuid1 (real) | 0.897 / 2.2% | 0.883-0.914 | 0.38x | kappa=1.5, burn=1x (fidelity 0.913, worst leakage 2.1%) |
| netuid8 (real) | 0.884 / 1.9% | 0.873-0.899 | 0.36x | kappa=1.25, burn=1x (fidelity 0.897, worst leakage 1.9%) |
| netuid19 (real) | 0.887 / 1.9% | 0.873-0.905 | 0.33x | kappa=1.25, burn=1x (fidelity 0.903, worst leakage 1.9%) |

Per-subnet reading (thresholds derived from each grid: fidelity floor = fidelity at kappa=1; leakage ceiling = worst-case leakage at the default point (kappa=1, burn=1), so a recommended point is no worse than today on either axis; burn holds a 2x safety margin over the measured Sybil breakeven at the chosen kappa):

- **synthetic default** (miners 64, validators 24, stake sigma 1.10): at the default point worst-case leakage is 1.1% (Sybil effective 0.0% at k=0, collusion 1.1%). Kappa is a weak Sybil lever — gross Sybil leakage at k=8 moves only from 15.0% (kappa=0.5) to 15.2% (kappa=1) to 16.3% (unclipped) — because split identities sit under the clip; kappa mainly prices collusion (1.1% at kappa=1 vs 6.3% unclipped). The binding Sybil defense is burn: splits stop paying above 0.95x unit cost at kappa=1. Recommended: kappa=1, burn=2x — fidelity 0.964 (floor 0.964), worst-case leakage 1.1% (ceiling 1.1%), burn at 2.1x the measured breakeven (0.95x).
- **netuid1 (real)** (miners 245, validators 11, stake sigma 4.20): at the default point worst-case leakage is 2.2% (Sybil effective 0.0% at k=0, collusion 2.2%). Kappa is a weak Sybil lever — gross Sybil leakage at k=8 moves only from 6.2% (kappa=0.5) to 6.1% (kappa=1) to 6.2% (unclipped) — because split identities sit under the clip; kappa barely moves collusion either (2.2% at kappa=1 vs 2.2% unclipped): at stake sigma 4.2 the stake-weighted median is dominated by the top validators, so clipping has little bite and collusion leakage is instead diluted across 245 miners. The binding Sybil defense is burn: splits stop paying above 0.38x unit cost at kappa=1. Recommended: kappa=1.5, burn=1x — fidelity 0.913 (floor 0.897), worst-case leakage 2.1% (ceiling 2.2%), burn at 2.6x the measured breakeven (0.39x).
- **netuid8 (real)** (miners 241, validators 15, stake sigma 4.69): at the default point worst-case leakage is 1.9% (Sybil effective 0.0% at k=0, collusion 1.9%). Kappa is a weak Sybil lever — gross Sybil leakage at k=8 moves only from 5.4% (kappa=0.5) to 5.3% (kappa=1) to 5.5% (unclipped) — because split identities sit under the clip; kappa barely moves collusion either (1.9% at kappa=1 vs 2.0% unclipped): at stake sigma 4.7 the stake-weighted median is dominated by the top validators, so clipping has little bite and collusion leakage is instead diluted across 241 miners. The binding Sybil defense is burn: splits stop paying above 0.36x unit cost at kappa=1. Recommended: kappa=1.25, burn=1x — fidelity 0.897 (floor 0.884), worst-case leakage 1.9% (ceiling 1.9%), burn at 2.7x the measured breakeven (0.37x).
- **netuid19 (real)** (miners 244, validators 12, stake sigma 4.81): at the default point worst-case leakage is 1.9% (Sybil effective 0.0% at k=0, collusion 1.9%). Kappa is a weak Sybil lever — gross Sybil leakage at k=8 moves only from 5.1% (kappa=0.5) to 5.1% (kappa=1) to 5.1% (unclipped) — because split identities sit under the clip; kappa barely moves collusion either (1.9% at kappa=1 vs 2.1% unclipped): at stake sigma 4.8 the stake-weighted median is dominated by the top validators, so clipping has little bite and collusion leakage is instead diluted across 244 miners. The binding Sybil defense is burn: splits stop paying above 0.33x unit cost at kappa=1. Recommended: kappa=1.25, burn=1x — fidelity 0.903 (floor 0.887), worst-case leakage 1.9% (ceiling 1.9%), burn at 3.0x the measured breakeven (0.34x).

Burn amortization: registration burn is paid once while Sybil leakage recurs every tempo, so the single-tempo breakeven understates what a persistent attacker can afford. At burn multiplier b the fastest-recouping split breaks even after b / breakeven_burn tempos; deterring an attacker with horizon H tempos therefore requires burn >= H x breakeven_burn (normalized units, at the chosen kappa):

| Subnet | Breakeven burn | Tempos to recoup at burn=1x | Burn to deter 10 tempos | Burn to deter 50 tempos |
|---|---|---|---|---|
| synthetic default | 0.95x | 1.1 | 9.5x | 47x |
| netuid1 (real) | 0.39x | 2.6 | 3.9x | 19x |
| netuid8 (real) | 0.37x | 2.7 | 3.7x | 18x |
| netuid19 (real) | 0.34x | 3.0 | 3.4x | 17x |

Designer takeaway: the kappa region 1-1.5 is where the frontier lives. On the synthetic default, raising kappa past 1.25 buys +0.012 Spearman fidelity but reopens collusion leakage (1.1% at kappa=1, 2.1% at 1.5, 6.3% unclipped), so kappa=1 with burn=2x is the recommendation. On the real calibrated subnets kappa=1.25-1.5 gains +0.013 to +0.016 fidelity at no measured leakage cost — not because clipping is unnecessary, but because at stake sigma 4.2-4.8 the stake-weighted median is already dominated by top validators and the 30% cartel is typically a single validator whose boost dilutes across ~245 miners; the checkpoint collusion sweep's median-capture cliff is the relevant risk there, and it argues for keeping kappa at the low end of the region. Burn, not kappa, is the Sybil lever, and it must be set against attacker persistence: the recommended burns (a 2x margin over single-tempo breakeven) deter only attackers with horizons of roughly 2-6 tempos in amortized terms. A subnet expecting persistent Sybil pressure needs burn scaling with horizon per the table above, duplicate-detection discounting by validators (the scenario's 50% partial discount is already assumed), or both — kappa cannot substitute.

## 2. Detection pack: weight-copying fingerprinting (roadmap item 5)

Statistic: normalized pairwise log-ratio distance z(i, j) = std(log w_i - log w_j)^2 / (sigma_i^2 + sigma_j^2), with per-validator noise scales estimated in two stages (a robust common-scale pass excludes suspected copiers from the per-validator scale estimation). The shared quality signal cancels in the difference, so honest pairs sit near z = 1 while a copier's distance to its source collapses to its disguise-noise scale. A residual-correlation statistic against a consensus reference was tried first and rejected: at 11-15 validators copiers contaminate the reference and manufacture false correlations (over 60% of honest validators falsely flagged in copy runs); pairwise differences have no reference to contaminate. Thresholds are calibrated per subnet at the 99th percentile of honest copy scores (40 calibration seeds); false positives are measured on 40 held-out honest seeds. Flagged clusters attribute the copy source to the highest-stake member, and flagged pairs carry chi-square analytic-null p-values in `detection_metrics.json`. Chart: `chart_detection.png`.

| Subnet | Threshold (score) | Honest FPR (per validator / per run) | Detection: exact copy | Detection: noise 0.15 | Detection: noise 0.3 | Detection: noise 0.5 | Leader as source (exact) |
|---|---|---|---|---|---|---|---|
| synthetic default | 0.408 | 0.42% / 10% | 100% | 100% | 98% | 51% | 100% |
| netuid1 (real) | 0.221 | 0.23% / 2% | 100% | 100% | 100% | 100% | 100% |
| netuid8 (real) | 0.211 | 1.17% / 18% | 100% | 100% | 100% | 100% | 100% |
| netuid19 (real) | 0.205 | 0.62% / 8% | 100% | 100% | 100% | 100% | 100% |

Reading: exact copies are flagged essentially always, with honest false positives at the calibrated ~1%-per-validator level or below (per-run any-flag rates of 2-18% reflect 11-24 validators per run at that per-validator rate). Detection degrades gracefully as copiers add disguise noise: at noise sigma 0.15 (about 40% of the honest observation noise 0.35) detection is still 100% everywhere, and at sigma 0.3 it is 98-100%. At sigma 0.5 — disguise noise larger than honest observation noise itself — the synthetic default (64 miners) drops to 51%, while the real-calibrated subnets (241-245 miners) still detect 100%: miner count, not validator count, sets the fingerprint's resolution. The synthetic sigma-0.5 regime is where multi-tempo accumulation earns its keep (Section 3: repeated tempos lift within-horizon detection to 100%). Real-calibrated subnets (245 miners, 11-15 validators) separate *better* than the synthetic default (64 miners): more miners concentrate the honest distance distribution (~1/sqrt(n_miners)), while the copy signal is unchanged. This complements the split-half finding from the checkpoint report: copied weights inflate validator agreement, so agreement-based monitoring misses free-riding, but the pairwise-distance fingerprint catches it because copiers share idiosyncratic noise they could not have produced independently.

## 3. Multi-tempo bond dynamics and sleeper detection (roadmap item 2)

Minimal multi-tempo loop: bonds accumulate as an EMA (alpha = 0.2) of stake x agreement; dividends are paid from bonds. A median-stake sleeper validator scores honestly for 10 tempos, then copies the top-stake validator (exact, or with disguise noise). The Section 2 detector runs every tempo. 24 seeds per subnet, 30 tempos. Full numbers in `tempo_metrics.json`; chart in `chart_tempo.png`.

| Subnet | Copy noise | Detected within horizon | Mean delay (tempos) | Redirected before flag (% of pool) | Redirected >1% in one tempo (runs / mean delay) | Cumulative redirected, 20 attack tempos (% of pool) | Sleeper dividend pre -> post (bond) |
|---|---|---|---|---|---|---|---|
| synthetic default | 0 | 100% | 0.0 | 0.67% | 67% / 6.4 | 13.7% | 2.71% -> 2.73% |
| synthetic default | 0.15 | 100% | 0.0 | 0.60% | 79% / 5.7 | 13.6% | 2.71% -> 2.73% |
| synthetic default | 0.3 | 100% | 0.0 | 0.62% | 75% / 5.9 | 13.9% | 2.71% -> 2.74% |
| synthetic default | 0.5 | 100% | 0.2 | 0.84% | 83% / 5.0 | 14.5% | 2.71% -> 2.74% |
| netuid1 (real) | 0 | 100% | 0.0 | 0.10% | 4% / 0.0 | 1.9% | 0.46% -> 0.46% |
| netuid1 (real) | 0.15 | 100% | 0.0 | 0.10% | 4% / 0.0 | 1.9% | 0.46% -> 0.46% |
| netuid1 (real) | 0.3 | 100% | 0.0 | 0.10% | 4% / 0.0 | 2.0% | 0.46% -> 0.46% |
| netuid1 (real) | 0.5 | 100% | 0.0 | 0.12% | 4% / 0.0 | 2.2% | 0.46% -> 0.46% |
| netuid8 (real) | 0 | 100% | 0.0 | 0.04% | 0% / never | 0.5% | 0.13% -> 0.13% |
| netuid8 (real) | 0.15 | 100% | 0.0 | 0.05% | 0% / never | 0.5% | 0.13% -> 0.13% |
| netuid8 (real) | 0.3 | 100% | 0.0 | 0.05% | 0% / never | 0.5% | 0.13% -> 0.13% |
| netuid8 (real) | 0.5 | 100% | 0.0 | 0.05% | 0% / never | 0.6% | 0.13% -> 0.13% |
| netuid19 (real) | 0 | 100% | 0.0 | 0.18% | 8% / 0.0 | 3.2% | 0.41% -> 0.41% |
| netuid19 (real) | 0.15 | 100% | 0.0 | 0.16% | 8% / 0.0 | 2.9% | 0.41% -> 0.41% |
| netuid19 (real) | 0.3 | 100% | 0.0 | 0.17% | 8% / 0.0 | 2.9% | 0.41% -> 0.41% |
| netuid19 (real) | 0.5 | 100% | 0.0 | 0.18% | 8% / 0.0 | 3.0% | 0.41% -> 0.41% |

Reading: the sleeper is flagged in the first tempo after the switch at every noise level up to 0.3, on every subnet — bond accumulation buys it nothing, because the fingerprint does not care how long the validator behaved before. Even at noise 0.5 the mean delay is 0.0-0.25 tempos (max 2), and within-horizon detection is 100% everywhere: repeated tempos accumulate independent detection chances, which is exactly what lifts the synthetic default's sigma-0.5 case from 51% single-snapshot detection (Section 2) to certain detection within a few tempos. A single median-stake sleeper redirects little per tempo — on the real subnets its redirected share exceeds 1% of the pool in at most 8% of runs (its dividend share is only 0.13-0.46%), while on the synthetic default it crosses 1% in 67-83% of runs after a mean of about 5-6 tempos; cumulative redirection over 20 attack tempos reaches ~14% of one pool on the synthetic default and 0.5-3.2% on the real subnets, all of it preventable by acting on the first flag. Bonds do not punish the switch economically: copying the leader keeps agreement with consensus high, so the sleeper's bond dividend after the switch stays at its honest level — under this dividend proxy, free-riding is not self-deterring, and detection (or scoring validators against realized miner quality rather than consensus agreement) has to do the work.

## Reproduce

```bash
python -m lab.cli final --outdir examples-mechanism
```

Seed schemes are recorded in each metrics JSON. Runtime is a few minutes on a laptop.
