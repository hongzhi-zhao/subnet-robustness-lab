"""Read-only live metagraph fetch for calibration (Roadmap item 1).

Fetches per-neuron stake / incentive / validator-permit for public
subnets from a public Subtensor endpoint and writes lab snapshot JSON
(the format consumed by ``lab.calibration``). Strictly read-only: no
wallet, no keys, no extrinsics, no TAO. The only chain interaction is
the ``NeuronInfoRuntimeApi.get_neurons_lite`` runtime call over a
websocket to a public endpoint.

Usage (requires network egress to the endpoint + substrate-interface):

    pip install substrate-interface
    python -m lab.fetch_metagraph --netuids 1 8 19 --outdir examples-live

Then calibrate + report per subnet:

    python -m lab.cli report --snapshot examples-live/snapshot_netuid1.json \
        --outdir examples-live/netuid1

The parsing layer (``neurons_to_snapshot`` / ``normalize_neuron``) is
pure and dependency-free so it can be tested offline against fixture
data shaped like decoded runtime-call output; see
``tests/test_lab.py::test_fetch_parse_offline``.

Unit handling (decoded ``NeuronInfoLite``):
- ``stake`` is an integer balance in rao (1 TAO / alpha = 1e9 rao);
  converted to whole units. Float stakes (already converted) pass
  through unchanged.
- ``incentive`` is u16-normalized (0..65535); converted to 0..1.
  Float incentives in 0..1 pass through unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

DEFAULT_ENDPOINT = "wss://entrypoint-finney.opentensor.ai:443"
RAO_PER_UNIT = 1e9
U16_MAX = 65535.0


def _as_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalize_stake(value) -> float:
    """Integer rao -> whole units; floats already in units pass through."""
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, int):
        return value / RAO_PER_UNIT
    v = _as_float(value)
    # A float that is integral and huge is almost certainly rao that
    # survived JSON decoding as a float; whole-unit stakes that large
    # do not exist on Bittensor (total supply is 21M).
    if v >= 1e12 and float(v).is_integer():
        return v / RAO_PER_UNIT
    return v


def normalize_u16(value) -> float:
    """u16-normalized score (0..65535) -> 0..1; floats in 0..1 pass through."""
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, int):
        return value / U16_MAX
    v = _as_float(value)
    if v > 1.0:
        return v / U16_MAX
    return v


def normalize_neuron(raw: dict) -> dict:
    """Convert one decoded NeuronInfoLite dict to lab neuron format."""
    stake_raw = raw.get("stake", raw.get("total_stake", raw.get("alpha_stake", 0)))
    neuron = {
        "uid": int(raw.get("uid", 0)),
        "stake": normalize_stake(stake_raw),
        "incentive": normalize_u16(raw.get("incentive", 0)),
    }
    if "validator_permit" in raw:
        neuron["validator_permit"] = bool(raw["validator_permit"])
    if "active" in raw:
        neuron["active"] = bool(raw["active"])
    if "dividends" in raw:
        neuron["dividends"] = normalize_u16(raw["dividends"])
    if "validator_trust" in raw:
        neuron["validator_trust"] = normalize_u16(raw["validator_trust"])
    if "consensus" in raw:
        neuron["consensus"] = normalize_u16(raw["consensus"])
    return neuron


def neurons_to_snapshot(raw_neurons, netuid: int, source: str,
                        fetched_at: str | None = None,
                        block: int | None = None,
                        synthetic: bool = False) -> dict:
    """Build a lab snapshot dict from decoded runtime-call neurons.

    ``synthetic`` must stay False for real chain reads; it exists so
    offline fixtures can flow through the same code path while staying
    labeled as not-chain-data.
    """
    neurons = [normalize_neuron(n) for n in raw_neurons]
    neurons.sort(key=lambda n: n["uid"])
    snap = {
        "netuid": int(netuid),
        "synthetic": bool(synthetic),
        "source": source,
        "fetched_at": fetched_at or datetime.now(timezone.utc).isoformat(),
        "neurons": neurons,
    }
    if block is not None:
        snap["block"] = int(block)
    if synthetic:
        snap["note"] = ("Offline fixture through the live-fetch parsing "
                        "path. Not real chain data.")
    return snap


def fetch_neurons_lite(netuid: int, endpoint: str = DEFAULT_ENDPOINT):
    """Read-only storage fetch. Returns (raw_neurons, block_number).

    The NeuronInfoRuntimeApi runtime call was removed in current
    Subtensor; read the same fields from SubtensorModule storage:
    Keys (uid -> hotkey), ValidatorPermit / Incentive / Dividends /
    Active (per-netuid vectors indexed by uid), and TotalHotkeyAlpha
    (hotkey, netuid) for stake. Raises RuntimeError with a readable
    message when the optional dependency is missing or the endpoint
    cannot be reached; callers record the failure instead of
    fabricating data.
    """
    try:
        from substrateinterface import SubstrateInterface
    except ImportError as exc:
        raise RuntimeError(
            "substrate-interface is not installed; run "
            "`pip install substrate-interface` to enable live fetch"
        ) from exc
    si = SubstrateInterface(url=endpoint)
    block = si.get_block_number(None)
    netuid = int(netuid)

    def vec(name):
        r = si.query("SubtensorModule", name, [netuid])
        v = r.value if hasattr(r, "value") else r
        return list(v) if v else []

    permits = vec("ValidatorPermit")
    incentives = vec("Incentive")
    dividends = vec("Dividends")
    actives = vec("Active")

    def at(seq, i, default=None):
        return seq[i] if i < len(seq) else default

    raw = []
    for uid_key, hotkey in si.query_map("SubtensorModule", "Keys", [netuid]):
        uid = int(uid_key.value)
        hk = hotkey.value
        stake = si.query("SubtensorModule", "TotalHotkeyAlpha", [hk, netuid])
        stake = stake.value if hasattr(stake, "value") else stake
        neuron = {
            "uid": uid,
            "stake": int(stake or 0),
            "incentive": int(at(incentives, uid, 0) or 0),
            "validator_permit": bool(at(permits, uid, False)),
            "active": bool(at(actives, uid, False)),
            "dividends": int(at(dividends, uid, 0) or 0),
        }
        raw.append(neuron)
    if not raw:
        raise RuntimeError(f"empty metagraph returned for netuid {netuid}")
    return raw, block


def fetch_snapshot(netuid: int, endpoint: str = DEFAULT_ENDPOINT) -> dict:
    raw, block = fetch_neurons_lite(netuid, endpoint)
    return neurons_to_snapshot(
        raw, netuid,
        source=f"SubtensorModule storage via {endpoint}",
        block=block,
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch_metagraph",
        description="Read-only metagraph fetch for lab calibration")
    parser.add_argument("--netuids", type=int, nargs="+", default=[1, 8, 19])
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--outdir", default="examples-live")
    args = parser.parse_args(argv)

    os.makedirs(args.outdir, exist_ok=True)
    failures = []
    for netuid in args.netuids:
        try:
            snap = fetch_snapshot(netuid, args.endpoint)
        except Exception as exc:  # record, never fabricate
            failures.append((netuid, f"{type(exc).__name__}: {exc}"))
            print(f"netuid {netuid}: FETCH FAILED - {exc}", file=sys.stderr)
            continue
        path = os.path.join(args.outdir, f"snapshot_netuid{netuid}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(snap, f, indent=2)
        staked = sum(1 for n in snap["neurons"] if n["stake"] > 0)
        print(f"netuid {netuid}: {len(snap['neurons'])} neurons "
              f"({staked} staked) at block {snap.get('block')} -> {path}")
    if failures:
        print(f"{len(failures)} subnet(s) failed; no data fabricated.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
