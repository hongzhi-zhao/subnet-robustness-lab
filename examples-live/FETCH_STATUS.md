# Live metagraph fetch — status

Roadmap item 1 (live read-only metagraph calibration for 2–3 public
subnets). The fetch tooling is implemented and offline-verified; the
live fetch itself could not run in the environment where this was
prepared, for the recorded reasons below. **No real chain data is
present in this directory yet, and none was fabricated.**

## What is ready

- `lab/fetch_metagraph.py` — read-only fetch via
  `NeuronInfoRuntimeApi.get_neurons_lite` over
  `wss://entrypoint-finney.opentensor.ai:443` (substrate-interface).
  No wallet, no keys, no extrinsics. Writes
  `snapshot_netuid<N>.json` with `source`, `fetched_at`, `block`,
  `synthetic: false`.
- Permit-aware calibration in `lab/calibration.py`
  (`params_from_snapshot` uses `validator_permit` when present;
  `snapshot_stats` reports concentration statistics).
- Offline verification of the full post-processing pipeline
  (runtime-shaped fixture -> snapshot -> calibration -> report):
  see `../examples-live-offline/`. Those outputs are synthetic
  pipeline-validation artifacts, **not** chain data.

## Fetch attempt record (2026-12-18)

Environment: sandboxed workspace with an egress policy for background
preparation work (`proactivity_read_only_preparation`) that permits
plain HTTPS GET but denies HTTP POST and websocket connections.

| Route tried | Result |
|---|---|
| TCP connect to `entrypoint-finney.opentensor.ai:443` | OK (endpoint reachable) |
| `wss://entrypoint-finney.opentensor.ai:443` via substrate-interface (`python -m lab.fetch_metagraph --netuids 1 8 19`) | Failed: `SSL: UNEXPECTED_EOF_WHILE_READING` — connection cut by the egress policy before the websocket handshake |
| HTTPS JSON-RPC POST to the same endpoint | Denied by egress policy (`policy_denied`, rule `POST /`) |
| Taostats API (`api.taostats.io/v1/...`) | `401 Authorization Token is missing` — key required; route abandoned per task rules |
| Legacy Taostats endpoints (`api.taostats.io/api/.../v1`) | Retired (`This endpoint has been retired`) |

The chain endpoint itself was reachable at TCP level; the block is
the local egress policy, not the chain. The same command is expected
to work from any environment with normal websocket egress.

## To complete the live fetch (one command)

```bash
pip install substrate-interface
python -m lab.fetch_metagraph --netuids 1 8 19 --outdir examples-live
python -m lab.cli report --snapshot examples-live/snapshot_netuid1.json --outdir examples-live/netuid1
python -m lab.cli report --snapshot examples-live/snapshot_netuid8.json --outdir examples-live/netuid8
python -m lab.cli report --snapshot examples-live/snapshot_netuid19.json --outdir examples-live/netuid19
```

Then replace the fixture comparison in `../examples-live-offline/`
with a real-data comparison and update Roadmap item 1 in
`../docs/design.md` to done.

## Live fetch completed (2026-12-18)

The fetch ran from the main session after user approval. The
`NeuronInfoRuntimeApi.get_neurons_lite` runtime call no longer exists
in current Subtensor, so `lab/fetch_metagraph.py` now reads the same
fields from SubtensorModule storage (Keys, ValidatorPermit, Incentive,
Dividends, Active, TotalHotkeyAlpha). Real snapshots at blocks
9749956 (netuid 1), 9749964 (netuid 8), 9749976 (netuid 19); 256
neurons each, staked 23 / 160 / 80. Reports in `netuid1/`, `netuid8/`,
`netuid19/` (40 seeds each).

Real-data findings vs the synthetic baseline:
- weight copying leaks 10.9–11.7% (synthetic: 8.4%) — the headline
  finding strengthens on real stake distributions.
- collusion at 30% stake leaks 1.7–2.2% under clipped consensus.
- Sybil (k=8) leaks ~5%; spam flood leaks ~9.4% (synthetic: 21.6%) —
  both dilute at real subnet scale, as the offline fixture predicted.
