# Subnet Robustness Lab — mechanism search, detection pack, multi-tempo sleeper analysis, and sparse-regime accumulation

Final-submission results for roadmap items 3 (mechanism search), 5 (detection pack), and 2 (multi-tempo bond dynamics), plus a sparse-regime extension of items 5 and 2 (Section 4) that measures multi-tempo evidence accumulation under top-16 sparsity, closing the gap between Section 2's sparse single-snapshot limits and Section 3's dense-weight tempo results. Four parameterizations: the synthetic default (64 miners, 24 validators, stake sigma 1.1) and the real calibrated snapshots for netuid 1/8/19 (256 neurons each, blocks 9749956-9749976; calibration derives miner/validator counts and stake sigma from validator-permit holders — see `examples-live/FETCH_STATUS.md`). All numbers are simulation outputs from the simplified consensus model with recorded seeds; costs are normalized units, not TAO. Synthetic and real-calibrated results are labeled per row and never mixed. Rates carry Wilson 95% CIs and thresholds carry bootstrap CIs throughout; a point estimate of 100% means no misses in the stated number of runs, with the CI lower bound giving the remaining uncertainty.

## Executive summary

- Mechanism (Section 1): synthetic default recommends kappa=1, burn=2x; the real subnets recommend kappa=1.25, burn=1x. netuid1's kappa choice is near-tied (kappa=1.25 wins 61% of bootstrap resamples, kappa=1.5 39%), so read 1.25 as the selection rule's pick from a near-tied set, not a uniquely identified optimum.
- Detection on dense weights (Section 2): exact copies and sigma=0.3 disguised copies are detected at 100% on all four subnets (Wilson lower bounds in the table), at held-out honest FPR 0.17-0.92% per validator — but 2-11% per run under a naive any-flag rule, which is why the recommended deployment is Section 4's accumulation plus source attribution, not any-flag. The sparse regime is the operating limit: at top-16 sparsity the single-snapshot sigma=0.3 TPR falls to 9% (synthetic default), 18% (netuid1 (real)), 12% (netuid8 (real)), 16% (netuid19 (real)), while exact copies stay at 100% — dense-weight detection is strong, single snapshots run out of coordinates under extreme sparsity, and Section 4 measures the multi-tempo compensation directly.
- Sleeper and bonds (Section 3): the sleeper is flagged in its switch tempo in 76-100% of runs, but the bond itself does not punish the switch (no direct bond slash exists in the baseline rule); a dividend consequence does — halving the paid dividend from the first flag removes 49-50% of post-switch dividend as opportunity cost.
- Burn is a horizon lever, not a wall: under this model's cost assumptions the recommended burns (at least ~2x the single-tempo breakeven) raise the cost of short-horizon Sybil pressure (roughly 2-6 tempo horizons); they do not cover long-horizon or multi-identity attackers, who need burn scaled with horizon (Section 1 table).
- Scope: every number is a simulation output from the simplified consensus model with recorded seeds; costs are normalized units, not TAO. See Limitations.

## 1. Mechanism search (roadmap item 3)

Joint sweep of clip kappa x registration burn (multiplier on the normalized unit registration cost of 0.02 pool shares per identity). The Sybil attacker best-responds over identity counts k in {2, 4, 8, 16, 32} and abstains when no split is profitable; worst-case leakage is the max of Sybil effective leakage and 30%-cartel collusion leakage. Fidelity is the Spearman correlation between consensus incentive and true quality under honest weights: rho is the Pearson correlation of average ranks (tied values share their mean rank; see `metrics._rankdata`), and its uncertainty comes from the seed bootstrap below. 100 seeds per subnet, common random numbers across kappa, so kappa comparisons are paired. Full grid in `mechanism_metrics.json`; charts in `chart_mechanism_pareto.png` and `chart_mechanism_heatmap.png`.

Attack-cost accounting (all quantities are shares of one normalized emission pool per tempo; burn is paid once):

| Quantity | Formula | Unit |
|---|---|---|
| Registration cost of k identities | k x 0.02 x burn | pool shares, one-time |
| Net benefit of split k | gross leakage(k) - k x 0.02 x burn | pool shares per tempo |
| Breakeven burn for split k | gross leakage(k) / (k x 0.02) | burn multiplier |
| Tempos to recoup | cost(k, burn) / gross leakage per tempo(k) | tempos |
| Burn deterring horizon H | H x breakeven burn (at chosen kappa) | burn multiplier |

Recommended points are grid-conditional optima: the best point inside the swept kappa x burn grid under the stated selection rule, not a claim about unswept parameter values. Because the winner is selected on the same grid it is judged on, each recommendation carries a seed-bootstrap selection-stability frequency (how often the full selection rule picks the same kappa across 1000 seed resamples) beside its conditional 95% CIs.

| Subnet | Default (kappa=1, burn=1) fidelity / worst leakage | Fidelity range over kappa | Sybil breakeven burn B_be (kappa=1) | Recommended point [bootstrap 95% CI] | Burn / B_be | Selection stability |
|---|---|---|---|---|---|---|

Burn units, to keep three different quantities apart: burn=2x / 1x in the recommended point is the grid parameter (a multiplier on the base registration burn); the Burn / B_be column restates that same parameter as a multiple of the single-tempo Sybil breakeven burn B_be (2.1x synthetic, 2.8x real — the same numbers, not a second recommendation); and the 50-tempo deterrence burns in the amortization table below (48x synthetic, 18x real) answer a different question — the burn that keeps a 50-tempo Sybil unprofitable — so they are not comparable to the recommended point without the horizon.
| synthetic default | 0.967 / 1.3% | 0.961-0.977 | 0.97x | kappa=1, burn=2x (fidelity 0.967 [0.963, 0.970], worst leakage 1.3% [0.9, 1.7]) | 2.1x | kappa=1 wins 100% of resamples |
| netuid1 (real) | 0.888 / 2.1% | 0.875-0.904 | 0.36x | kappa=1.25, burn=1x (fidelity 0.902 [0.895, 0.909], worst leakage 2.1% [1.8, 2.3]) | 2.8x | kappa=1.25 wins 61% of resamples (runner-up kappa=1.5, 39%) |
| netuid8 (real) | 0.883 / 2.0% | 0.869-0.901 | 0.35x | kappa=1.25, burn=1x (fidelity 0.898 [0.892, 0.905], worst leakage 1.9% [1.7, 2.1]) | 2.8x | kappa=1.25 wins 99% of resamples |
| netuid19 (real) | 0.882 / 2.2% | 0.868-0.900 | 0.36x | kappa=1.25, burn=1x (fidelity 0.897 [0.891, 0.904], worst leakage 2.1% [1.9, 2.3]) | 2.8x | kappa=1.25 wins 76% of resamples (runner-up kappa=1.5, 24%) |

Per-subnet reading (thresholds derived from each grid: fidelity floor = fidelity at kappa=1; leakage ceiling = worst-case leakage at the default point (kappa=1, burn=1), so a recommended point is no worse than today on either axis; burn holds at least a ~2x safety margin over the measured Sybil breakeven at the chosen kappa — the Burn / B_be column):

- **synthetic default** (miners 64, validators 24, stake sigma 1.10): at the default point worst-case leakage is 1.3% (Sybil effective 0.0% at k=0, collusion 1.3%). Kappa is a weak Sybil lever — gross Sybil leakage at k=8 moves only from 15.3% (kappa=0.5) to 15.5% (kappa=1) to 16.6% (unclipped) — because split identities sit under the clip; kappa mainly prices collusion (1.3% at kappa=1 vs 6.5% unclipped). The binding Sybil defense is burn: splits stop paying above 0.97x unit cost at kappa=1. Grid-conditional recommendation: kappa=1, burn=2x — fidelity 0.967 (floor 0.967), worst-case leakage 1.3% (ceiling 1.3%), burn at 2.1x the measured breakeven (0.97x).
- **netuid1 (real)** (miners 245, validators 11, stake sigma 4.20): at the default point worst-case leakage is 2.1% (Sybil effective 0.0% at k=0, collusion 2.1%). Kappa is a weak Sybil lever — gross Sybil leakage at k=8 moves only from 5.7% (kappa=0.5) to 5.7% (kappa=1) to 5.8% (unclipped) — because split identities sit under the clip; kappa barely moves collusion either (2.1% at kappa=1 vs 2.2% unclipped): at stake sigma 4.2 the stake-weighted median is dominated by the top validators, so clipping has little bite and collusion leakage is instead diluted across 245 miners. The binding Sybil defense is burn: splits stop paying above 0.36x unit cost at kappa=1. Grid-conditional recommendation: kappa=1.25, burn=1x — fidelity 0.902 (floor 0.888), worst-case leakage 2.1% (ceiling 2.1%), burn at 2.8x the measured breakeven (0.36x).
- **netuid8 (real)** (miners 241, validators 15, stake sigma 4.69): at the default point worst-case leakage is 2.0% (Sybil effective 0.0% at k=0, collusion 2.0%). Kappa is a weak Sybil lever — gross Sybil leakage at k=8 moves only from 5.5% (kappa=0.5) to 5.5% (kappa=1) to 5.5% (unclipped) — because split identities sit under the clip; kappa barely moves collusion either (2.0% at kappa=1 vs 2.1% unclipped): at stake sigma 4.7 the stake-weighted median is dominated by the top validators, so clipping has little bite and collusion leakage is instead diluted across 241 miners. The binding Sybil defense is burn: splits stop paying above 0.35x unit cost at kappa=1. Grid-conditional recommendation: kappa=1.25, burn=1x — fidelity 0.898 (floor 0.883), worst-case leakage 1.9% (ceiling 2.0%), burn at 2.8x the measured breakeven (0.36x).
- **netuid19 (real)** (miners 244, validators 12, stake sigma 4.81): at the default point worst-case leakage is 2.2% (Sybil effective 0.0% at k=0, collusion 2.2%). Kappa is a weak Sybil lever — gross Sybil leakage at k=8 moves only from 5.6% (kappa=0.5) to 5.5% (kappa=1) to 5.6% (unclipped) — because split identities sit under the clip; kappa barely moves collusion either (2.2% at kappa=1 vs 2.2% unclipped): at stake sigma 4.8 the stake-weighted median is dominated by the top validators, so clipping has little bite and collusion leakage is instead diluted across 244 miners. The binding Sybil defense is burn: splits stop paying above 0.36x unit cost at kappa=1. Grid-conditional recommendation: kappa=1.25, burn=1x — fidelity 0.897 (floor 0.882), worst-case leakage 2.1% (ceiling 2.2%), burn at 2.8x the measured breakeven (0.36x).

Burn amortization: registration burn is paid once while Sybil leakage recurs every tempo, so the single-tempo breakeven understates what a persistent attacker can afford. At burn multiplier b the fastest-recouping split breaks even after b / breakeven_burn tempos; deterring an attacker with horizon H tempos therefore requires burn >= H x breakeven_burn (normalized units, at the chosen kappa). The 50-tempo column carries the breakeven's bootstrap CI through the same formula, so it reads as a range, not a point claim:

| Subnet | Breakeven burn [95% CI] | Tempos to recoup at burn=1x | Burn to deter 10 tempos | Burn to deter 50 tempos [CI range] |
|---|---|---|---|---|
| synthetic default | 0.97x [0.94, 1.00] | 1.0 | 9.7x | 48x [47, 50] |
| netuid1 (real) | 0.36x [0.34, 0.38] | 2.8 | 3.6x | 18x [17, 19] |
| netuid8 (real) | 0.36x [0.34, 0.38] | 2.8 | 3.6x | 18x [17, 19] |
| netuid19 (real) | 0.36x [0.35, 0.38] | 2.8 | 3.6x | 18x [17, 19] |

Designer takeaway, conditional on this grid and model: the kappa region 1-1.5 is where the frontier lives. On the synthetic default, raising kappa past 1.25 trades fidelity against reopened collusion leakage (see the per-subnet reading), so the selection rule keeps kappa at the low end there. On the real calibrated subnets kappa=1.25-1.5 gains +0.016 to +0.018 Spearman fidelity over kappa=1 at no measured leakage cost within bootstrap uncertainty — not because clipping is unnecessary, but because at stake sigma 4.2-4.8 the stake-weighted median is already dominated by top validators and the 30% cartel is typically a single validator whose boost dilutes across ~245 miners; the checkpoint collusion sweep's median-capture cliff is the relevant risk there, and it argues for keeping kappa at the low end of the region. Burn, not kappa, is the Sybil lever, and it must be set against attacker persistence: the recommended burns sit at least ~2x above the single-tempo breakeven (2.1x on the synthetic default, 2.8x on the real subnets) and deter only attackers with horizons of roughly 2-6 tempos in amortized terms. A persistent Sybil pressure needs burn scaling with horizon per the table above, duplicate-detection discounting by validators (the scenario's 50% partial discount is already assumed), or both — kappa cannot substitute. Where a selection-stability frequency is well below 100%, read the recommended kappa as one of a near-tied set rather than a uniquely identified optimum. The near-tied sets here are netuid1 (real): kappa=1.25 61% / kappa=1.5 39%; netuid8 (real): kappa=1.25 99% / kappa=1.5 1%; netuid19 (real): kappa=1.25 76% / kappa=1.5 24%.

## 2. Detection pack: weight-copying fingerprinting (roadmap item 5)

Statistic: union normalized pairwise log-ratio distance z(i, j) = d(i, j)^2 / (sigma_i^2 + sigma_j^2), where d(i, j) is the std of (log w_i - log w_j) over the union of positive coordinates (weight > eps = 1e-8); on a coordinate positive for only one side, the zero side takes that row's minimum positive log weight as a symmetric pseudocount, so shared zeros never enter and support mismatch counts as difference. Pairs with under 16 overlapping positive coordinates are counted as fallback pairs in the metrics. Per-validator noise scales are estimated in two stages (a dof-aware p-value suspect pass excludes suspected copiers from the per-validator scale estimation). The shared quality signal cancels in the difference, so honest pairs sit near z = 1 while a copier's distance to its source collapses to its disguise-noise scale. A residual-correlation statistic against a consensus reference was tried first and rejected: at 11-15 validators copiers contaminate the reference and manufacture false correlations (over 60% of honest validators falsely flagged in copy runs); pairwise differences have no reference to contaminate. A validator's copy score is -log10 of its minimum pairwise chi-square p-value (each pair's tail at its own coordinate count), so pairs are weighted by their evidence rather than by raw z; thresholds below are on that score scale. Thresholds are calibrated per subnet at the 99th percentile of honest copy scores (100 calibration seeds, seed scheme 50000+seed); false positives are measured on 100 disjoint held-out honest seeds (70000+seed). Every rate below carries a Wilson 95% CI; thresholds carry seed-cluster bootstrap 95% CIs, and a 2-fold cross-fit FPR (fold-A threshold on fold-B honest draws and vice versa) is reported beside the held-out FPR so threshold overfitting would be visible. Flagged clusters attribute the copy source to the highest-stake member; attribution accuracy is measured per noise level rather than assumed. Flagged pairs carry chi-square analytic-null p-values at each pair's overlap count in `detection_metrics.json`. Charts: `chart_detection.png`, `chart_detection_sparse.png`.

| Subnet | Threshold [95% CI] | Honest FPR per validator [CI] | Per-run any-flag [CI] | Cross-fit FPR [CI] | Exact copy TPR [CI] | Noise 0.15 | Noise 0.3 | Noise 0.5 |
|---|---|---|---|---|---|---|---|---|
| synthetic default | 2.537 [2.339, 2.730] | 0.17% [0.06, 0.43] | 4% [2, 10] | 0.50% [0.29, 0.87] | 100% [100, 100] | 100% [100, 100] | 100% [100, 100] | 55% [52, 58] |
| netuid1 (real) | 2.316 [2.044, 2.604] | 0.18% [0.05, 0.66] | 2% [1, 7] | 0.55% [0.25, 1.18] | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] |
| netuid8 (real) | 2.188 [2.068, 2.471] | 0.53% [0.27, 1.05] | 8% [4, 15] | 0.33% [0.14, 0.78] | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 99% [98, 100] |
| netuid19 (real) | 2.100 [1.940, 2.600] | 0.92% [0.51, 1.63] | 11% [6, 19] | 0.58% [0.28, 1.20] | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 93% [91, 95] |

Attribution quality (full table in Appendix A.1): across subnets and noise levels, precision measures 93-100% and source attribution 99-100% — flagged pairs name the true leader as source at the rates in the appendix table, measured per noise level rather than assumed.

Mask and eps sensitivity: dense simulated weights are positive everywhere, so the mask binds only through the eps floor. Recalibrating at eps in {1e-6, 1e-8, 1e-10} moves no threshold (max spread 0.0000) and no rate at the reported precision — eps 1e-6 to 1e-10 makes no difference on dense weights; the full table is Appendix A.2. The mask's real work is in the sparse regime below, where shared zeros must not manufacture similarity.

Sparse-weight stress: honest validators keep only their top-k miners (thresholds recalibrated per sparsity); copiers copy the sparse source vector, support included. This is the regime the mask exists for — real weight vectors are sparse, and shared zeros must not manufacture similarity:

| Subnet | Support | Zero fraction | Mean union coords | Honest FPR [CI] | TPR exact [CI] | TPR sigma 0.3 [CI] | TPR sigma 0.5 [CI] |
|---|---|---|---|---|---|---|---|
| synthetic default | top-16 | 75% | 23 | 0.83% [0.54, 1.28] | 100% [100, 100] | 9% [7, 11] | 4% [3, 6] |
| synthetic default | top-32 | 50% | 39 | 0.67% [0.41, 1.08] | 100% [100, 100] | 69% [66, 72] | 18% [16, 20] |
| synthetic default | top-64 | 0% | 64 | 0.17% [0.06, 0.43] | 100% [100, 100] | 100% [100, 100] | 55% [52, 58] |
| synthetic default | all | 0% | 64 | 0.17% [0.06, 0.43] | 100% [100, 100] | 100% [100, 100] | 55% [52, 58] |
| netuid1 (real) | top-16 | 93% | 27 | 0.55% [0.25, 1.18] | 100% [99, 100] | 18% [15, 23] | 9% [7, 12] |
| netuid1 (real) | top-32 | 87% | 50 | 1.09% [0.63, 1.90] | 100% [99, 100] | 92% [89, 94] | 65% [60, 69] |
| netuid1 (real) | top-64 | 74% | 90 | 0.73% [0.37, 1.43] | 100% [99, 100] | 100% [99, 100] | 91% [88, 94] |
| netuid1 (real) | all | 0% | 245 | 0.18% [0.05, 0.66] | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] |
| netuid8 (real) | top-16 | 93% | 27 | 0.13% [0.04, 0.48] | 100% [99, 100] | 12% [10, 15] | 5% [3, 7] |
| netuid8 (real) | top-32 | 87% | 50 | 0.87% [0.51, 1.48] | 100% [99, 100] | 88% [85, 90] | 42% [39, 46] |
| netuid8 (real) | top-64 | 73% | 89 | 0.40% [0.18, 0.87] | 100% [99, 100] | 99% [98, 100] | 70% [66, 74] |
| netuid8 (real) | all | 0% | 241 | 0.53% [0.27, 1.05] | 100% [99, 100] | 100% [99, 100] | 99% [98, 100] |
| netuid19 (real) | top-16 | 93% | 27 | 0.92% [0.51, 1.63] | 100% [99, 100] | 16% [13, 19] | 8% [6, 11] |
| netuid19 (real) | top-32 | 87% | 50 | 0.25% [0.09, 0.73] | 100% [99, 100] | 69% [65, 73] | 27% [23, 31] |
| netuid19 (real) | top-64 | 74% | 90 | 0.42% [0.18, 0.97] | 100% [99, 100] | 95% [93, 97] | 57% [52, 61] |
| netuid19 (real) | all | 0% | 244 | 0.92% [0.51, 1.63] | 100% [99, 100] | 100% [99, 100] | 93% [91, 95] |

Leave-one-subnet-out threshold transfer among the real subnets (threshold calibrated on the row subnet, applied unchanged to the column subnet; TPR at copy noise sigma=0.3). Diagonal cells are the native operating points:

| Calibrated on \ Tested on | netuid1 (real) | netuid8 (real) | netuid19 (real) |
|---|---|---|---|
| netuid1 (real) | FPR 0.18% [0.05, 0.66] / TPR 100% [99, 100] | FPR 0.40% [0.18, 0.87] / TPR 100% [99, 100] | FPR 0.33% [0.13, 0.85] / TPR 100% [99, 100] |
| netuid8 (real) | FPR 0.36% [0.14, 0.93] / TPR 100% [99, 100] | FPR 0.53% [0.27, 1.05] / TPR 100% [99, 100] | FPR 0.58% [0.28, 1.20] / TPR 100% [99, 100] |
| netuid19 (real) | FPR 0.36% [0.14, 0.93] / TPR 100% [99, 100] | FPR 0.73% [0.41, 1.31] / TPR 100% [99, 100] | FPR 0.92% [0.51, 1.63] / TPR 100% [99, 100] |

Reading: thresholds calibrated on one real subnet transfer to the others with off-diagonal FPR 0.33-0.73% and sigma=0.3 TPR at or above 100%, so per-subnet recalibration is a refinement rather than a prerequisite at this operating point; the spread across cells is the remaining subnet-specific threshold uncertainty.

Reading: on dense weights, exact-copy TPR is 100% on all 4 subnets (no misses in 100 runs each; Wilson lower bounds 99.0-99.6%), and sigma-0.3 TPR is likewise 100% on all 4 (lower bounds 99.0-99.6%). Held-out honest FPR measures 0.17-0.92% per validator, close to the cross-fit estimates, which is the check that the calibrated thresholds are not overfit to their calibration draws. At the run level, at least one honest validator is flagged in 2-11% of held-out runs (per-run any-flag, table above): with 11-24 validators per subnet, a single-tempo flag is a screening signal that needs a confirmation step before it can support a penalty, and Section 4's multi-tempo accumulation is that confirmation step, measured directly. Operationally, the two FPRs answer different questions and must not be conflated: 0.17-0.92% is the chance a given honest validator is flagged in one snapshot, while 2-11% is the chance at least one honest validator is flagged in a run — the rate a naive any-flag deployment would pay. The recommended deployment rule is therefore not any-flag: it is Section 4's accumulation score feeding this section's source attribution, whose honest costs are measured there (accumulation ever-flagged 11-17% per validator over the horizon, vs 21-35% per-tempo). Exact copies are a floor, not the robustness evidence: an exact copy matches support and values bit-for-bit, so its 100% TPR is a sanity check; the robustness claims rest on sigma 0.3/0.5 and the sparse stress below. At sigma 0.5 — disguise noise above the honest observation noise 0.35 — TPR is 55% on synthetic default, 100% on netuid1 (real), 99% on netuid8 (real), 93% on netuid19 (real): miner count sets the fingerprint's resolution, since more miners concentrate the honest distance distribution (~1/sqrt(n_miners)) while the copy signal is unchanged. Under top-16 sparsity the sigma-0.3 TPR measures 9% on synthetic default, 18% on netuid1 (real), 12% on netuid8 (real), 16% on netuid19 (real) with honest FPR 0.83% on synthetic default, 0.55% on netuid1 (real), 0.13% on netuid8 (real), 0.92% on netuid19 (real) — read those rows as the detector's sparse-regime operating limits, not as dense-regime performance. The mechanism is resolution, not calibration: at top-16 sparsity a pair carries only ~16-30 union coordinates, and top-k selection truncates the honest log-ratio spread (both validators conditioned on ranking the same miners highly), so the honest distance distribution widens toward the disguise-noise scale and the two overlap. Exact copies (sigma 0) stay detectable at every sparsity because support and values match exactly; noisy copies at extreme sparsity are where single-snapshot fingerprinting runs out of coordinates, and Section 4 measures the compensating control directly, under the same top-16 sparsity. This complements the split-half finding from the checkpoint report: copied weights inflate validator agreement, so agreement-based monitoring misses free-riding, but the pairwise-distance fingerprint catches it because copiers share a common idiosyncratic component they would be unlikely to reproduce independently.

## 3. Multi-tempo bond dynamics and sleeper detection (roadmap item 2)

Minimal multi-tempo loop: bonds accumulate as an EMA (alpha = 0.2) of stake x agreement; dividends are paid from bonds. A median-stake sleeper validator scores honestly for `sleep_until` tempos, then copies the current top-stake validator (exact, or with disguise noise). The Section 2 detector runs every tempo. 50 seeds per subnet, 30 tempos, sleep_until in {5, 10, 20}; the main table uses sleep_until = 10. Holdout protocol: the detector's thresholds come from Section 2's honest calibration seeds (50000+seed) and are never fit on sleeper or switch samples; sleeper evaluation uses disjoint seeds (80000+seed), so switch-tempo detection rates are out-of-sample with respect to calibration. Delays are reported as distributions (share flagged at delay 0, median, p95) with Wilson CIs on detection rates, not as bare means. Full numbers in `tempo_metrics.json`; chart in `chart_tempo.png`.

| Subnet | Copy noise | Detected in horizon [CI] | Delay 0 share | Median / p95 delay | Redirected before flag (% of pool) | Redirected >1% in one tempo (runs / mean delay) | Cumulative redirected over attack tempos (% of pool) | Sleeper dividend pre -> post (bond) |
|---|---|---|---|---|---|---|---|---|
| synthetic default | 0 | 100% [93, 100] | 100% | 0 / 0 | 0.70% | 62% / 4.9 | 13.7% | 2.71% -> 2.74% |
| synthetic default | 0.15 | 100% [93, 100] | 100% | 0 / 0 | 0.65% | 66% / 4.9 | 13.6% | 2.71% -> 2.74% |
| synthetic default | 0.3 | 100% [93, 100] | 100% | 0 / 0 | 0.65% | 62% / 5.1 | 13.8% | 2.71% -> 2.74% |
| synthetic default | 0.5 | 100% [93, 100] | 76% | 0 / 1 | 0.87% | 68% / 4.4 | 14.3% | 2.71% -> 2.74% |
| netuid1 (real) | 0 | 100% [93, 100] | 100% | 0 / 0 | 0.09% | 2% / 0.0 | 1.8% | 0.43% -> 0.44% |
| netuid1 (real) | 0.15 | 100% [93, 100] | 100% | 0 / 0 | 0.09% | 2% / 0.0 | 1.8% | 0.43% -> 0.44% |
| netuid1 (real) | 0.3 | 100% [93, 100] | 100% | 0 / 0 | 0.10% | 2% / 0.0 | 1.9% | 0.43% -> 0.44% |
| netuid1 (real) | 0.5 | 100% [93, 100] | 100% | 0 / 0 | 0.11% | 2% / 0.0 | 2.1% | 0.43% -> 0.44% |
| netuid8 (real) | 0 | 100% [93, 100] | 100% | 0 / 0 | 0.03% | 0% / never | 0.4% | 0.13% -> 0.13% |
| netuid8 (real) | 0.15 | 100% [93, 100] | 100% | 0 / 0 | 0.03% | 0% / never | 0.4% | 0.13% -> 0.13% |
| netuid8 (real) | 0.3 | 100% [93, 100] | 100% | 0 / 0 | 0.03% | 0% / never | 0.4% | 0.13% -> 0.13% |
| netuid8 (real) | 0.5 | 100% [93, 100] | 100% | 0 / 0 | 0.04% | 0% / never | 0.5% | 0.13% -> 0.13% |
| netuid19 (real) | 0 | 100% [93, 100] | 100% | 0 / 0 | 0.16% | 8% / 0.0 | 3.0% | 0.53% -> 0.53% |
| netuid19 (real) | 0.15 | 100% [93, 100] | 100% | 0 / 0 | 0.14% | 8% / 0.0 | 2.8% | 0.53% -> 0.53% |
| netuid19 (real) | 0.3 | 100% [93, 100] | 100% | 0 / 0 | 0.15% | 8% / 0.0 | 2.8% | 0.53% -> 0.53% |
| netuid19 (real) | 0.5 | 100% [93, 100] | 100% | 0 / 0 | 0.16% | 8% / 0.0 | 3.0% | 0.53% -> 0.53% |

Sleep-duration sensitivity (copy noise 0.3): longer honest runways build more bond but do not change the fingerprint, so delay should be read against the horizon left after the switch:

| Subnet | sleep_until | Detected [CI] | Delay 0 share | Median delay |
|---|---|---|---|---|
| synthetic default | 5 | 100% [93, 100] | 100% | 0 |
| synthetic default | 10 | 100% [93, 100] | 100% | 0 |
| synthetic default | 20 | 100% [93, 100] | 100% | 0 |
| netuid1 (real) | 5 | 100% [93, 100] | 100% | 0 |
| netuid1 (real) | 10 | 100% [93, 100] | 100% | 0 |
| netuid1 (real) | 20 | 100% [93, 100] | 100% | 0 |
| netuid8 (real) | 5 | 100% [93, 100] | 100% | 0 |
| netuid8 (real) | 10 | 100% [93, 100] | 100% | 0 |
| netuid8 (real) | 20 | 100% [93, 100] | 100% | 0 |
| netuid19 (real) | 5 | 100% [93, 100] | 100% | 0 |
| netuid19 (real) | 10 | 100% [93, 100] | 100% | 0 |
| netuid19 (real) | 20 | 100% [93, 100] | 100% | 0 |

Leader-switch variant (top-stake role passes to the second validator at tempo 15; the sleeper copies whoever currently leads, sleep_until = 10):

| Subnet | Copy noise | Detected [CI] | Delay 0 share | Median / p95 delay |
|---|---|---|---|---|
| synthetic default | 0 | 100% [93, 100] | 100% | 0 / 0 |
| synthetic default | 0.3 | 100% [93, 100] | 100% | 0 / 0 |
| netuid1 (real) | 0 | 100% [93, 100] | 100% | 0 / 0 |
| netuid1 (real) | 0.3 | 100% [93, 100] | 100% | 0 / 0 |
| netuid8 (real) | 0 | 100% [93, 100] | 100% | 0 / 0 |
| netuid8 (real) | 0.3 | 100% [93, 100] | 100% | 0 / 0 |
| netuid19 (real) | 0 | 100% [93, 100] | 100% | 0 / 0 |
| netuid19 (real) | 0.3 | 100% [93, 100] | 100% | 0 / 0 |

Bond-penalty counterfactuals (full table in Appendix A.3): the same runs priced under the baseline bond rule vs a halved paid dividend from the first flag vs a bond reset at the first flag. Neither counterfactual is a direct bond slash — the baseline rule never confiscates bond; the loss columns price the opportunity cost a dividend consequence adds beyond detection itself, and the reading below uses them.

Source attribution at the first flag (sleep_until = 10): stake attribution is the detector's rule (highest-stake cluster member); temporal attribution names the member whose own weights moved least since the previous tempo:

| Subnet | Copy noise | Stake attribution [CI] | Temporal attribution [CI] |
|---|---|---|---|
| synthetic default | 0 | 100% [93, 100] | 54% [40, 67] |
| synthetic default | 0.15 | 100% [93, 100] | 60% [46, 72] |
| synthetic default | 0.3 | 100% [93, 100] | 84% [71, 92] |
| synthetic default | 0.5 | 100% [93, 100] | 100% [93, 100] |
| netuid1 (real) | 0 | 100% [93, 100] | 48% [35, 61] |
| netuid1 (real) | 0.15 | 100% [93, 100] | 86% [74, 93] |
| netuid1 (real) | 0.3 | 100% [93, 100] | 100% [93, 100] |
| netuid1 (real) | 0.5 | 100% [93, 100] | 100% [93, 100] |
| netuid8 (real) | 0 | 100% [93, 100] | 44% [31, 58] |
| netuid8 (real) | 0.15 | 100% [93, 100] | 70% [56, 81] |
| netuid8 (real) | 0.3 | 100% [93, 100] | 100% [93, 100] |
| netuid8 (real) | 0.5 | 100% [93, 100] | 100% [93, 100] |
| netuid19 (real) | 0 | 100% [93, 100] | 66% [52, 78] |
| netuid19 (real) | 0.15 | 100% [93, 100] | 88% [76, 94] |
| netuid19 (real) | 0.3 | 100% [93, 100] | 98% [90, 100] |
| netuid19 (real) | 0.5 | 100% [93, 100] | 100% [93, 100] |

Reading: across subnets and noise levels at sleep_until = 10, the sleeper is flagged in the switch tempo itself in 76-100% of runs, and within the 30-tempo horizon in every subnet x noise cell (100% point estimates, no misses in 50 runs per cell; Wilson lower bounds at or above 93%). Bond accumulation buys the sleeper nothing against the fingerprint, because the detector reads only the current weight matrix. Repeated tempos accumulate independent detection chances, which is what lifts weak single-snapshot regimes (Section 2) toward certain detection within a few tempos; the delay CDFs in the metrics show the accumulation tempo by tempo. A single median-stake sleeper redirects little per tempo on the real subnets, where its dividend share is small, and more on the synthetic default; cumulative redirection over the attack tempos is preventable by acting on the first flag. Bonds alone do not punish the switch economically: copying the leader keeps agreement with consensus high, so the sleeper's bond dividend after the switch stays near its honest level. The penalty counterfactuals price the fix: halving the paid dividend from the first flag removes 49-50% of the sleeper's post-switch dividend total, and a bond reset removes 40-59% — detection finds the free-rider, but only a dividend consequence makes free-riding stop paying.

## 4. Sparse regime over tempos: multi-tempo evidence accumulation (not single-snapshot detection)

Section 2 measured single-snapshot fingerprinting under top-16 sparsity, where noisy copies are the operating limit; Section 3 measured multi-tempo sleeper detection only on dense weights. This section measures the compensating control directly, under the same top-16 sparsity. Two boundaries before the numbers: top-16 is a stress test chosen to expose the coordinate limit, not a recommended configuration; and every rate in this section is a within-horizon rate over repeated tempos — it does not revise Section 2's single-snapshot rates, and a cell that stays undetected is reported as unclosed (not flagged by the end of the 20-tempo attack horizon), with the horizon as its denominator. The Section 3 sleeper (median-stake validator, honest for 10 tempos, then copying the leader's sparse row, support included, with disguise noise on the support) is scored every tempo with the Section 2 copy score, and two score-only rules are compared. The per-tempo rule flags score > thr_p, the sparse-calibrated 99th-percentile honest threshold from Section 2's calibration. The accumulation rule flags A_j(t) > thr_a, where A_j(t) sums the last 5 copy scores and thr_a is the 99th percentile of honest A values pooled over calibration runs, validators, and scored tempos (100 calibration seeds, seed-cluster bootstrap CI in `sparse_tempo_metrics.json`). The window 5 is one quarter of the 20 attack tempos, fixed a priori; no window was selected on the evaluation data. Both rules are scored only from t >= 4 (the accumulation rule's warm-up; the sleeper switches at t = 10, so the warm-up costs it nothing), and a detection counts only from the switch tempo on. Honest costs come from 50 disjoint held-out honest runs per subnet (seed bases 85000/86000/87000 for sleeper, accumulation calibration, and honest holdout; thr_p calibration uses Section 2's 50000 scheme — all disjoint). Because both rules are score thresholds without the cluster/source attribution step, their honest ever/any-flag rates price the screening signal itself over the full horizon; Section 2's attribution is what turns a flag into a named copier. Chart: `chart_sparse_tempo.png` (sigma 0.3 cumulative detection vs delay).

| Subnet | Sigma | Per-tempo detected [CI] | Median (p95) delay | Accum detected [CI] | Median (p95) delay | Honest ever-flagged per-tempo / accum [CI] | Honest any-flag per-tempo / accum [CI] |
|---|---|---|---|---|---|---|---|
| synthetic default | 0.3 | 98% [90, 100] | 2 (p95 7) | 100% [93, 100] | 3 (p95 5) | 25% [23, 28] / 11% [10, 13] | 98% [90, 100] / 84% [71, 92] |
| synthetic default | 0.5 | 30% [19, 44] | 11 (p95 17) | 30% [19, 44] | 14 (p95 18) | 25% [23, 28] / 11% [10, 13] | 98% [90, 100] / 84% [71, 92] |
| netuid1 (real) | 0.3 | 100% [93, 100] | 2 (p95 8) | 100% [93, 100] | 2 (p95 4) | 23% [19, 26] / 11% [8, 14] | 74% [60, 84] / 62% [48, 74] |
| netuid1 (real) | 0.5 | 66% [52, 78] | 10 (p95 17) | 92% [81, 97] | 5 (p95 16) | 23% [19, 26] / 11% [8, 14] | 74% [60, 84] / 62% [48, 74] |
| netuid8 (real) | 0.3 | 98% [90, 100] | 3 (p95 12) | 100% [93, 100] | 2 (p95 5) | 21% [18, 24] / 17% [14, 20] | 82% [69, 90] / 86% [74, 93] |
| netuid8 (real) | 0.5 | 40% [28, 54] | 9 (p95 17) | 84% [71, 92] | 6 (p95 16) | 21% [18, 24] / 17% [14, 20] | 82% [69, 90] / 86% [74, 93] |
| netuid19 (real) | 0.3 | 100% [93, 100] | 1 (p95 7) | 100% [93, 100] | 2 (p95 5) | 35% [31, 39] / 12% [9, 14] | 92% [81, 97] / 68% [54, 79] |
| netuid19 (real) | 0.5 | 82% [69, 90] | 6 (p95 14) | 86% [74, 93] | 5 (p95 16) | 35% [31, 39] / 12% [9, 14] | 92% [81, 97] / 68% [54, 79] |

Reading: the per-tempo rule already detects 98-100% of sigma-0.3 sleepers within the 20-tempo attack horizon under top-16 sparsity — repetition alone converts Section 2's weak single-snapshot rate into a strong horizon rate, at 50 runs per cell (CIs in the table). Against that baseline, accumulation adds little to within-horizon detection at sigma 0.3, because the per-tempo rule is already saturated there (+2 pts on synthetic default, +0 pts on netuid1 (real), +2 pts on netuid8 (real), +0 pts on netuid19 (real); the horizon rate has no room left to move); at sigma 0.5 the deltas are +0 pts on synthetic default, +26 pts on netuid1 (real), +44 pts on netuid8 (real), +4 pts on netuid19 (real). Where accumulation earns its keep at sigma 0.3 is the delay tail: p95 delay falls on every subnet (7 -> 5 on synthetic default, 8 -> 4 on netuid1 (real), 12 -> 5 on netuid8 (real), 7 -> 5 on netuid19 (real)), so the sleepers the per-tempo rule catches only late are caught within a few tempos once evidence is summed. Accumulation does not rescue synthetic default (both rules at 30%) at sigma 0.5: at that disguise level the sleeper's scores are not persistently elevated enough for a 5-tempo sum to separate, so neither repetition nor accumulation closes the single-snapshot deficit there — the sparse regime is narrowed by repetition, not solved, and this cell is the standing counterexample to any stronger claim. Median delay moves by +1 tempos on synthetic default, +0 tempos on netuid1 (real), -1 tempos on netuid8 (real), +1 tempos on netuid19 (real) (accumulation minus per-tempo; the accumulation window must first fill with post-switch scores, so it cannot win the earliest tempos, and its case rests on horizon coverage and the delay tail). Accumulation is also cheaper on honest runs: ever-flagged rates fall on every subnet (25% -> 11% on synthetic default, 23% -> 11% on netuid1 (real), 21% -> 17% on netuid8 (real), 35% -> 12% on netuid19 (real)), because a single unlucky tempo no longer suffices to flag. Per-run any-flag rates over the horizon measure 74-98% (per-tempo) and 62-86% (accumulation): with 11-24 validators scored over 26 tempos, some honest validator crossing a 99th-percentile screening threshold is the norm, not an anomaly — which is why these rules are confirmation/screening stages feeding Section 2's source attribution, not standalone penalty triggers. The sparse-regime verdict is therefore measured, not asserted: single snapshots run out of coordinates at top-16 (Section 2), and the table above states exactly how much of that deficit repeated tempos recover, at what delay, and at what honest-flag cost.

## Limitations

- Simplified consensus model: Yuma-style clipping, bond accumulation, and dividend shares are modeled in normalized pool shares, not TAO; absolute costs do not transfer to mainnet without a price and emission model.
- Real snapshots calibrate parameters (miner/validator counts, stake dispersion) from one metagraph block per subnet; they are not a live deployment, and weight matrices in the simulations are generated, not replayed from chain history.
- Adversarial adaptation is not modeled: copiers use fixed disguise-noise levels and do not optimize against the fingerprint (e.g., noise shaped to the honest log-ratio distribution, or colluding copiers splitting one source).
- Thresholds are calibrated per subnet at the 99th percentile of honest scores; the leave-one-subnet-out matrix (Section 2) bounds transfer error, but a new subnet still needs its own calibration window before flags can support penalties.
- Sparse top-16 is the single-snapshot detector's operating limit (Section 2); Section 4's accumulation recovers much of it over tempos, but the synthetic sigma=0.5 cell stays open, and per-run any-flag rates mean flags are screening signals that need the attribution/confirmation step before any penalty.
- Conclusions are conditional on the swept grids and the stated selection rules; recommended points are grid-conditional optima with bootstrap stability frequencies, not claims about unswept parameter values.

## Appendix

### A.1 Attribution quality per disguise-noise level

Precision = flagged validators that are true copiers; source attribution = detected copiers whose flagged pair names the true leader as source:

| Subnet | Noise | Precision [CI] | TPR [CI] | Source attribution [CI] | Leader in sources |
|---|---|---|---|---|---|
| synthetic default | 0 | 100% [99, 100] | 100% [100, 100] | 100% [100, 100] | 100% |
| synthetic default | 0.15 | 100% [99, 100] | 100% [100, 100] | 100% [100, 100] | 100% |
| synthetic default | 0.3 | 100% [99, 100] | 100% [100, 100] | 100% [100, 100] | 100% |
| synthetic default | 0.5 | 97% [95, 98] | 55% [52, 58] | 99% [97, 99] | 89% |
| netuid1 (real) | 0 | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid1 (real) | 0.15 | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid1 (real) | 0.3 | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid1 (real) | 0.5 | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid8 (real) | 0 | 99% [98, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid8 (real) | 0.15 | 99% [98, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid8 (real) | 0.3 | 99% [98, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid8 (real) | 0.5 | 98% [96, 99] | 99% [98, 100] | 100% [99, 100] | 99% |
| netuid19 (real) | 0 | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid19 (real) | 0.15 | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid19 (real) | 0.3 | 100% [99, 100] | 100% [99, 100] | 100% [99, 100] | 100% |
| netuid19 (real) | 0.5 | 93% [90, 95] | 93% [91, 95] | 100% [99, 100] | 94% |

### A.2 Mask and eps sensitivity (dense weights)

Thresholds recalibrated at each eps; dense simulated weights are positive everywhere, so the mask binds only through the eps floor:

| Subnet | eps | Threshold [CI] | Honest FPR [CI] | TPR at sigma 0.3 [CI] |
|---|---|---|---|---|
| synthetic default | 1e-06 | 2.537 [2.339, 2.730] | 0.17% [0.06, 0.43] | 100% [100, 100] |
| synthetic default | 1e-08 | 2.537 [2.339, 2.730] | 0.17% [0.06, 0.43] | 100% [100, 100] |
| synthetic default | 1e-10 | 2.537 [2.339, 2.730] | 0.17% [0.06, 0.43] | 100% [100, 100] |
| netuid1 (real) | 1e-06 | 2.316 [2.044, 2.604] | 0.18% [0.05, 0.66] | 100% [99, 100] |
| netuid1 (real) | 1e-08 | 2.316 [2.044, 2.604] | 0.18% [0.05, 0.66] | 100% [99, 100] |
| netuid1 (real) | 1e-10 | 2.316 [2.044, 2.604] | 0.18% [0.05, 0.66] | 100% [99, 100] |
| netuid8 (real) | 1e-06 | 2.188 [2.068, 2.471] | 0.53% [0.27, 1.05] | 100% [99, 100] |
| netuid8 (real) | 1e-08 | 2.188 [2.068, 2.471] | 0.53% [0.27, 1.05] | 100% [99, 100] |
| netuid8 (real) | 1e-10 | 2.188 [2.068, 2.471] | 0.53% [0.27, 1.05] | 100% [99, 100] |
| netuid19 (real) | 1e-06 | 2.100 [1.940, 2.600] | 0.92% [0.51, 1.63] | 100% [99, 100] |
| netuid19 (real) | 1e-08 | 2.100 [1.940, 2.600] | 0.92% [0.51, 1.63] | 100% [99, 100] |
| netuid19 (real) | 1e-10 | 2.100 [1.940, 2.600] | 0.92% [0.51, 1.63] | 100% [99, 100] |

### A.3 Bond-penalty counterfactuals (sleep_until = 10)

The sleeper's total post-switch dividend under the baseline bond rule vs a halved paid dividend from its first flag vs a bond reset at its first flag:

| Subnet | Copy noise | Dividend total: baseline | halved | reset | Loss halved | Loss reset |
|---|---|---|---|---|---|---|
| synthetic default | 0 | 0.547 | 0.278 | 0.325 | 49% | 41% |
| synthetic default | 0.15 | 0.547 | 0.278 | 0.325 | 49% | 41% |
| synthetic default | 0.3 | 0.548 | 0.278 | 0.325 | 49% | 41% |
| synthetic default | 0.5 | 0.548 | 0.282 | 0.330 | 49% | 40% |
| netuid1 (real) | 0 | 0.087 | 0.044 | 0.036 | 49% | 59% |
| netuid1 (real) | 0.15 | 0.087 | 0.044 | 0.036 | 49% | 59% |
| netuid1 (real) | 0.3 | 0.087 | 0.044 | 0.036 | 49% | 59% |
| netuid1 (real) | 0.5 | 0.087 | 0.044 | 0.036 | 49% | 58% |
| netuid8 (real) | 0 | 0.026 | 0.013 | 0.011 | 50% | 59% |
| netuid8 (real) | 0.15 | 0.026 | 0.013 | 0.011 | 50% | 59% |
| netuid8 (real) | 0.3 | 0.026 | 0.013 | 0.011 | 50% | 59% |
| netuid8 (real) | 0.5 | 0.026 | 0.013 | 0.011 | 50% | 59% |
| netuid19 (real) | 0 | 0.107 | 0.054 | 0.044 | 49% | 58% |
| netuid19 (real) | 0.15 | 0.106 | 0.054 | 0.044 | 49% | 58% |
| netuid19 (real) | 0.3 | 0.107 | 0.054 | 0.044 | 49% | 58% |
| netuid19 (real) | 0.5 | 0.107 | 0.054 | 0.044 | 49% | 58% |


## Reproduce

```bash
pip install -r requirements.lock
python -m lab.cli reproduce
```

`reproduce` reruns this whole suite into `examples-mechanism/`, rewrites `requirements.lock` with the exact numpy/matplotlib versions in use, and prints per-part runtimes. Expected outputs: `report.md`, the four `*_metrics.json` files, and five `chart_*.png` figures in `examples-mechanism/`; a rerun that interrupts mid-suite can simply be restarted — outputs are rewritten wholesale, never appended. `python -m lab.cli final --outdir examples-mechanism` runs the same suite without the lockfile step.

Seed schemes: mechanism: honest 20000+seed, sybil 30000+100*seed+k, collusion 40000+seed (common random numbers across kappa); detection: calibration honest 50000+seed, held-out honest 70000+seed, copy draws 60000+seed (calibration and test seeds disjoint); tempo: 80000+seed per run; sparse tempo: sleeper runs 85000+seed, accumulation calibration honest 86000+seed, honest holdout 87000+seed (per-tempo threshold reuses detection's 50000+seed calibration). Bootstrap resampling uses fixed seeds 99001-99003 (lab/stats.py, lab/mechanism.py).

Measured runtime for this report: mechanism 13s, detection 36s, tempo 146s, sparse tempo 50s, total 245s on the producing machine. Every number is seed-reproducible from the schemes above; the metrics JSONs record the seed lists actually used.
