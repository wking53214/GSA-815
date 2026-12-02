# Row Count: 118

"""
test_queue_stress.py
---------------------

Regression tests for Tier 3 (Aggregation/QueueStress.py), the composite
function that rolls per-caller LatentPayload/DynamicState snapshots into a
per-queue "load" for PPOEngine/MARLEngine to consume.

Designed by Fable (2026-07-02) via a scoped red/blue prompt, independently
verified against these exact numbers before being landed -- see
Validation/ or CHANGES.md for the verification record. This file exists so
that verification survives as a permanent, automated check, not a one-time
manual run.
"""

import sys
import pathlib
import json
import hashlib
import random

_ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT / "Aggregation"))

from QueueStress import compute_queue_loads


def _snap(caller_id, frustration, trust_baseline, trust_scalar, friction_count, volatility, memory_flag=0.0):
    return {
        "caller_id": caller_id,
        "dynamic": {"frustration": frustration},
        "latent": {"trust_baseline": trust_baseline, "trust_scalar": trust_scalar,
                   "friction_count": friction_count, "volatility": volatility, "memory_flag": memory_flag},
    }


def test_worked_example_matches_the_design_document_exactly():
    """The exact 6-caller worked example from the design prompt, locked in as a regression check."""
    callers_1_5 = [_snap(f"c{i}", 0.05, 0.50, 0.51, 0, 0.28) for i in range(1, 6)]
    caller_6 = _snap("c6", 3.7, 0.50, 0.28, 18, 0.55)

    with_c6 = compute_queue_loads({"billing": callers_1_5 + [caller_6]})["billing"]
    without_c6 = compute_queue_loads({"billing": callers_1_5})["billing"]

    assert abs(with_c6["load"] - 0.4377) < 0.001
    assert abs(without_c6["load"] - 0.0430) < 0.001
    assert with_c6["load"] / without_c6["load"] > 10.0, "small-overlap test: one severe caller must dominate a healthy majority"


def test_r6_abandonment_laundering_is_real_and_documented_not_fixed():
    """
    Confirms the known, open gap (R-6): a distressed caller's departure
    IMPROVES the queue's score. This test exists to make sure that behavior
    doesn't silently change shape without someone noticing -- same
    discipline as the earlier ClusterRunner characterization test, except
    this one is a genuinely accepted, documented tradeoff, not something
    later closed.
    """
    calm = [_snap(f"c{i}", 0.05, 0.50, 0.51, 0, 0.28) for i in range(1, 6)]
    distressed = _snap("c_worst", 3.7, 0.50, 0.28, 18, 0.55)

    before_departure = compute_queue_loads({"q": calm + [distressed]})["q"]["load"]
    after_departure = compute_queue_loads({"q": calm})["q"]["load"]

    assert after_departure < before_departure, \
        "R-6 characterization: departure of the most distressed caller must measurably IMPROVE the score -- if this ever stops being true, the gap changed shape, investigate before assuming it's fixed"


def test_deterministic_under_reordering():
    snaps = [_snap(f"c{i}", 0.1 * i, 0.5, 0.5 - 0.02 * i, i, 0.2 + 0.01 * i) for i in range(1, 15)]
    reordered = snaps[:]
    random.Random(1).shuffle(reordered)

    r1 = compute_queue_loads({"q": snaps})
    r2 = compute_queue_loads({"q": reordered})
    assert r1 == r2, "identical set of readings must produce identical output regardless of input order"

    h1 = hashlib.sha256(json.dumps(r1, sort_keys=True).encode()).hexdigest()
    h2 = hashlib.sha256(json.dumps(r2, sort_keys=True).encode()).hexdigest()
    assert h1 == h2, "reordering must not change the structural hash -- a false governance drift alarm is its own defect"


def test_empty_queue_does_not_crash():
    r = compute_queue_loads({"empty_q": []})
    assert r["empty_q"]["load"] == 0.0


def test_missing_latent_does_not_crash():
    r = compute_queue_loads({"q": [{"caller_id": "c1", "dynamic": {"frustration": 0.3}, "latent": None}]})
    assert r["q"]["load"] == 0.3  # degrades to frustration-only, documented behavior, not a crash


def test_missing_trust_baseline_does_not_crash():
    r = compute_queue_loads({"q": [_snap("c1", 0.3, None, 0.4, 5, 0.2)]})
    assert 0.0 <= r["q"]["load"] <= 1.0


def test_extreme_input_stays_bounded():
    """Frustration is unbounded upstream in LatentPayload -- confirms this layer clamps regardless."""
    extreme = [_snap("c_extreme", 100.0, 0.5, 0.0, 999, 5.0, 5.0)]
    r = compute_queue_loads({"q": extreme})
    assert 0.0 <= r["q"]["load"] <= 1.0


def test_output_is_json_safe():
    snaps = [_snap(f"c{i}", 0.1 * i, 0.5, 0.4, i, 0.3) for i in range(1, 5)]
    r = compute_queue_loads({"billing": snaps, "tech": []})
    json.dumps(r)  # raises if not JSON-safe


def test_output_satisfies_engine_input_contract():
    """PPOEngine/MARLEngine require Dict[str, Dict[str, float]] with at least a 'load' key -- confirm the shape."""
    snaps = [_snap("c1", 0.2, 0.5, 0.45, 2, 0.3)]
    r = compute_queue_loads({"billing": snaps})
    assert isinstance(r, dict)
    assert isinstance(r["billing"], dict)
    assert "load" in r["billing"]
    assert isinstance(r["billing"]["load"], float)
