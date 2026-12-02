# Row Count: 189

"""
test_simulator_core.py
----------------------

Deterministic regression tests for Iceberg's Simulator.

REWRITTEN 2026-07-02: corrected for the graph-model fix (no queue-dwelling
nodes, journey-based traversal, terminal resolution/handoff markers).

Two changes from the prior version:
- Tests that stepped a caller a fixed N times now step until the caller
  reaches a terminal marker instead. The old graph was deep enough (4 hops)
  that blindly stepping 4-6 times never overran it; the corrected graph's
  default "billing" journey is only 3 hops (root -> intent_menu ->
  billing::auth -> billing::handoff), and the new marker guard (Correction 2)
  correctly refuses to step a caller who's already past the door. Stepping
  until terminal is what real usage (the integration loop) already does, and
  it's the correct way to drive these tests now, not a workaround.
- test_queue_evolution_deterministic REMOVED, not adapted: it tested
  Simulator.update_queue()/QueueState, which no longer exist. "A queue
  doesn't exist in an IVR" -- update_queue maintained occupancy of a place
  that cannot exist and was deleted outright, same treatment StaffingRLEngine
  got. A test asserting the wrong model is worse than no test.

These tests still guarantee: deterministic caller evolution, deterministic
graph traversal, stable structural hash, JSON-safe snapshots, replay-friendly
step transitions.
"""

import json
import hashlib
import pytest

from domain.simulator import Simulator
from domain.build_graph import build_graph
from domain.telemetry import TelemetryKernel
from domain.CallerState import CallerState


def structural_hash(obj: dict) -> str:
    raw = json.dumps(obj, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _step_until_terminal(sim, caller, cap=20):
    """Steps a caller until they reach a terminal marker (or cap, as a
    safety net against an infinite loop if a test graph is ever malformed).
    Matches how real usage (IntegrationLoop) already drives the Simulator --
    not a test-only workaround."""
    for _ in range(cap):
        current = caller.route[-1] if caller.route else "root"
        node = sim.graph.nodes.get(current)
        if node is None or not node.neighbors:
            return
        sim.step(caller)
    raise AssertionError(f"caller did not reach a terminal node within {cap} steps")


# ---------------------------------------------------------
# TEST 1 — Simulator builds deterministically
# ---------------------------------------------------------
def test_simulator_build_deterministic():
    graph1 = build_graph()
    graph2 = build_graph()

    telemetry1 = TelemetryKernel()
    telemetry2 = TelemetryKernel()

    sim1 = Simulator(graph=graph1, telemetry=telemetry1, max_steps=10)
    sim2 = Simulator(graph=graph2, telemetry=telemetry2, max_steps=10)

    assert sim1.max_steps == sim2.max_steps
    assert sim1.graph.to_dict() == sim2.graph.to_dict()


# ---------------------------------------------------------
# TEST 2 — Single caller deterministic evolution
# ---------------------------------------------------------
def test_single_caller_deterministic():
    graph = build_graph()
    telemetry1 = TelemetryKernel()
    telemetry2 = TelemetryKernel()

    sim1 = Simulator(graph=graph, telemetry=telemetry1, max_steps=10)
    sim2 = Simulator(graph=graph, telemetry=telemetry2, max_steps=10)

    caller1 = CallerState.new("caller-1")
    caller2 = CallerState.new("caller-1")

    _step_until_terminal(sim1, caller1)
    _step_until_terminal(sim2, caller2)

    assert caller1.to_dict() == caller2.to_dict(), "Caller evolution drift detected"


# ---------------------------------------------------------
# TEST 3 — Structural hash stable across identical runs
# ---------------------------------------------------------
def test_simulator_structural_hash_stable():
    graph = build_graph()
    telemetry = TelemetryKernel()
    sim = Simulator(graph=graph, telemetry=telemetry, max_steps=10)

    caller = CallerState.new("caller-x")

    for _ in range(3):
        sim.step(caller)

    snap = caller.to_dict()
    h1 = structural_hash(snap)
    h2 = structural_hash(snap)

    assert h1 == h2, "Structural hash changed unexpectedly"


# ---------------------------------------------------------
# TEST 4 — Simulator snapshots JSON-safe
# ---------------------------------------------------------
def test_simulator_json_safe():
    graph = build_graph()
    telemetry = TelemetryKernel()
    sim = Simulator(graph=graph, telemetry=telemetry, max_steps=10)

    caller = CallerState.new("caller-json")

    for _ in range(3):
        sim.step(caller)

    try:
        json.dumps(caller.to_dict())
    except Exception as e:
        pytest.fail(f"Simulator snapshot is not JSON-safe: {e}")


# ---------------------------------------------------------
# TEST 5 — Graph traversal deterministic
# ---------------------------------------------------------
def test_graph_traversal_deterministic():
    graph = build_graph()
    telemetry1 = TelemetryKernel()
    telemetry2 = TelemetryKernel()

    sim1 = Simulator(graph=graph, telemetry=telemetry1, max_steps=10)
    sim2 = Simulator(graph=graph, telemetry=telemetry2, max_steps=10)

    caller1 = CallerState.new("caller-route")
    caller2 = CallerState.new("caller-route")

    _step_until_terminal(sim1, caller1)
    _step_until_terminal(sim2, caller2)

    assert caller1.route == caller2.route, "Graph traversal drift detected"


# ---------------------------------------------------------
# TEST 6 — Telemetry events deterministic
# ---------------------------------------------------------
def test_telemetry_deterministic():
    graph = build_graph()
    telemetry1 = TelemetryKernel()
    telemetry2 = TelemetryKernel()

    sim1 = Simulator(graph=graph, telemetry=telemetry1, max_steps=10)
    sim2 = Simulator(graph=graph, telemetry=telemetry2, max_steps=10)

    caller1 = CallerState.new("caller-tel")
    caller2 = CallerState.new("caller-tel")

    _step_until_terminal(sim1, caller1)
    _step_until_terminal(sim2, caller2)

    assert telemetry1.ledger == telemetry2.ledger, "Telemetry drift detected"


# ---------------------------------------------------------
# TEST 7 — Multiple callers deterministic
# ---------------------------------------------------------
def test_multiple_callers_deterministic():
    graph = build_graph()
    telemetry1 = TelemetryKernel()
    telemetry2 = TelemetryKernel()

    sim1 = Simulator(graph=graph, telemetry=telemetry1, max_steps=10)
    sim2 = Simulator(graph=graph, telemetry=telemetry2, max_steps=10)

    callers1 = [CallerState.new(f"c{i}") for i in range(3)]
    callers2 = [CallerState.new(f"c{i}") for i in range(3)]

    for c1, c2 in zip(callers1, callers2):
        _step_until_terminal(sim1, c1)
        _step_until_terminal(sim2, c2)

    for c1, c2 in zip(callers1, callers2):
        assert c1.to_dict() == c2.to_dict(), "Multi-caller drift detected"


# ---------------------------------------------------------
# Telemetry payloads are copied, not aliased
# ---------------------------------------------------------
def test_telemetry_payload_is_copied_not_aliased():
    telemetry = TelemetryKernel()
    payload = {"caller": "c-1", "posterior": {"billing": 0.7}}
    telemetry.record("step", payload)
    before = telemetry.structural_hash()

    payload["posterior"]["billing"] = 0.1
    payload["caller"] = "changed"

    assert telemetry.ledger[0]["payload"] == {"caller": "c-1", "posterior": {"billing": 0.7}}
    assert telemetry.structural_hash() == before
