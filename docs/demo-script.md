# Demo Script — Subnet Robustness Lab (under 3 minutes)

Format: screen recording of the terminal + generated charts, English
narration or burned-in captions. Target 2:30.

## 0:00–0:20 — The problem

Narration: "Every Bittensor subnet pays miners through validator
weights. If validators copy each other, collude, or miners split into
Sybil identities, emission leaks — and designers usually find out after
launch. Subnet Robustness Lab stress-tests the mechanism before
attackers do."

Screen: README title, then the scenario list.

## 0:20–0:45 — One command

Narration: "One command runs the full suite: five scenarios, forty
seeds each, four charts, one report. Everything is local — no TAO, no
chain access."

Screen: run `python run_demo.py`, show the output listing report,
metrics, and chart paths.

## 0:45–1:20 — Collusion and the clipping cliff

Narration: "First, validator collusion. At thirty percent cartel stake,
median clipping holds leakage to about one percent — the naive model
without clipping would leak six and a half. But look at the sweep: the
defense is a cliff. Past forty percent, the stake-weighted median
itself moves, and leakage jumps to nine percent. If your subnet's
stake concentrates, this is your early-warning curve."

Screen: `chart_collusion_sweep.png`, zoom on the 40–50% segment.

## 1:20–1:50 — Weight copying fakes stability

Narration: "Weight copying is subtler. It leaks eight percent of
emission — yet split-half agreement goes *up*, because copied weights
make validator halves agree. If your monitoring equates agreement with
health, free-riding is invisible. That's why the lab reports leakage
and shrinkage next to stability, never stability alone."

Screen: `chart_reward_shares.png` then `chart_stability.png`.

## 1:50–2:15 — Sybil economics

Narration: "A Sybil split evades per-miner clipping and leaks sixteen
percent. But the cost model shows the attack only breaks even at
today's modeled registration burn — the breakeven multiplier is 1.01.
Registration burn is the binding defense, and the margin is thin. The
lab tells you exactly how much burn headroom your mechanism has."

Screen: `chart_cost_sensitivity.png`, point at the breakeven line.

## 2:15–2:30 — Close

Narration: "Subnet Robustness Lab: adversarial simulation, split-half
validation, shrinkage, and cost stress for subnet incentive design.
Run it on your mechanism before your attackers do."

Screen: report headline table, repository URL.

## Recording checklist

- Terminal font large enough to read at 1080p; pre-run once so caches
  are warm, then record the real run (about 30 seconds).
- Charts are in `examples/`; open them full-screen in sequence.
- If recording is not possible before the checkpoint, submit the
  repository link plus `examples/report.md` as the working-demo link
  and note the video follows for the final submission.
