# examples-live-offline — pipeline validation (synthetic)

Everything in this directory is **synthetic fixture data** used to
verify the live-calibration pipeline end to end while chain access
was unavailable in the preparation environment. Nothing here is
real chain data.

- `snapshot_fixture_netuid<N>.json` — fixtures shaped like decoded
  `NeuronInfoLite` runtime output, passed through
  `lab.fetch_metagraph.neurons_to_snapshot` (`synthetic: true`).
- `netuid<N>/` — full robustness reports (report.md, metrics.json,
  charts) generated from those fixtures via the standard CLI.
- `COMPARISON.md` — fixture calibration vs prior assumptions, and
  what real data still has to settle.

Real snapshots and reports will land in `../examples-live/` once
`python -m lab.fetch_metagraph` runs with websocket egress
(see `../examples-live/FETCH_STATUS.md`).
