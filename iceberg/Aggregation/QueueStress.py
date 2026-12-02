"""
QueueStress.py -- Tier 3 aggregation.
Rolls current occupants' CallerState.snapshot() readings into one
per-queue stress-concentration "load" for PPOEngine / MARLEngine.
"""
import math
from typing import Dict, Any, List

W_FRUSTRATION = 0.30
W_TRUST_DECAY = 0.25
W_FRICTION    = 0.25
W_VOLATILITY  = 0.10
W_MEMORY      = 0.10

FRICTION_NORM = 20.0
PEAK_WEIGHT   = 0.6


def _clamp01(x: float) -> float:
    return max(0.0, min(float(x), 1.0))


def _caller_distress(snap: Dict[str, Any]) -> float:
    dyn = snap.get("dynamic") or {}
    lat = snap.get("latent")

    f = _clamp01(dyn.get("frustration", 0.0))

    if lat is None:
        return f

    tb = lat.get("trust_baseline")
    ts = _clamp01(lat.get("trust_scalar", 0.5))
    td = _clamp01((ts if tb is None else float(tb)) - ts)

    fc = _clamp01(float(lat.get("friction_count", 0)) / FRICTION_NORM)

    return (W_FRUSTRATION * f + W_TRUST_DECAY * td + W_FRICTION * fc
            + W_VOLATILITY * _clamp01(lat.get("volatility", 0.0))
            + W_MEMORY * _clamp01(lat.get("memory_flag", 0.0)))


def compute_queue_loads(
    queue_snapshots: Dict[str, List[Dict[str, Any]]]
) -> Dict[str, Dict[str, float]]:
    out = {}
    for name, snaps in queue_snapshots.items():
        if not snaps:
            out[name] = {"load": 0.0, "peak": 0.0, "breadth": 0.0, "n": 0.0}
            continue
        ordered = sorted(snaps, key=lambda s: str(s.get("caller_id", "")))
        scores = [_caller_distress(s) for s in ordered]
        breadth = math.fsum(scores) / len(scores)
        peak = max(scores)
        load = _clamp01((1 - PEAK_WEIGHT) * breadth + PEAK_WEIGHT * peak)
        out[name] = {"load": load, "peak": peak,
                     "breadth": breadth, "n": float(len(scores))}
    return out
