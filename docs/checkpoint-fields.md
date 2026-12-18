# Checkpoint #2 (Working Prototype) — Typeform Field List

Window: 2026-12-14 to 2026-12-22 23:59 (UTC+8). Mandatory Typeform
submission. Final deadline: 2027-01-19 23:59 (UTC+8).
Track 2 prizes: 1st 1500 / 2nd 1000 / 3rd 500 USD, paid on-chain in USDC.

## Fields to prepare (per official checkpoint requirements)

1. **Working demo link** — a link demonstrating the subnet/tool working.
   Prepared options, in order of preference:
   - Public GitHub repository with `examples/report.md` rendered
     (report + charts visible without running anything).
   - Demo video link (script ready in `docs/demo-script.md`; record
     before final submission if not before the checkpoint).
   - Fallback placeholder text if neither is live yet: repository link
     plus the one-command reproduction (`python run_demo.py`) and the
     bundled example report path.
2. **Public GitHub repository** — repository URL (public). Prepared
   content: `lab/` engine, `tests/`, `examples/` generated report and
   charts, `README.md`, `LICENSE`, `requirements.txt`.
3. **Subnet/tool design document** — `docs/design.md` in the repository
   (problem, model, scenarios, metrics, prototype results, roadmap,
   honesty notes). Link the file in the repo or paste its URL.

## Likely additional form fields (prepare answers)

- Team / participant name and HackQuest username.
- Track selection: Track 2 (Tools).
- Project name: Subnet Robustness Lab.
- One-line description: "Adversarial stress-testing for Bittensor
  subnet incentive mechanisms: simulate weight copying, collusion,
  Sybil splits and spam floods, and report leakage, split-half
  stability, shrinkage and cost breakevens."
- What has been built so far (checkpoint status): working simulation
  engine with four attack scenarios, robustness metrics transferred
  from quantitative validation (split-half, shrinkage, cost stress,
  mechanism-reversal checks), generated example report with charts,
  metagraph calibration loader, smoke tests. All local, zero TAO.
- What remains before final submission: live read-only metagraph
  calibration on public subnets, multi-tempo bond dynamics, mechanism
  search (kappa x burn Pareto frontier), web dashboard, demo video.
- Links: GitHub repository, demo link (above), design doc link.

## Submission checklist

- [ ] Repository pushed and public (awaiting user approval).
- [ ] README renders correctly on GitHub (charts embedded via
      `examples/report.md` relative links).
- [ ] Demo link opens without login.
- [ ] Typeform submitted before 2026-12-22 23:59 (UTC+8); keep the
      confirmation screenshot.
