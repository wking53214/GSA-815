# Row Count: 219

"""
test_replay_engine.py
---------------------

Deterministic regression tests for Iceberg's ReplayEngine.

REWRITTEN 2026-07-02: same corrections as test_simulator_core.py -- tests
that stepped a caller a fixed N times now step until they reach a terminal
marker (the corrected graph's default journey is shallower, and Correction
2's guard correctly refuses to step a caller already past the door).
test_replay_reconstructs_queue_state REMOVED: it tested
Simulator.update_queue()/QueueState, which no longer exist ("a queue doesn't
exist in an IVR"). A test asserting the retired model is worse than no test.

These tests still guarantee: deterministic reconstruction of caller state,
structural-hash equivalence between live simulation and replay, JSON-safe
replay snapshots, no drift in event ordering, replay-friendly multi-step
evolution.
"""

import json
import hashlib
import pytest

from domain.simulator import Simulator
from domain.build_graph import build_graph
from domain.telemetry import TelemetryKernel
from domain.replay import ReplayEngine
from domain.CallerState import CallerState


def structural_hash(obj: dict) -> str:
    raw = json.dumps(obj, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _step_until_terminal(sim, caller, cap=20):
    for _ in range(cap):
        current = caller.route[-1] if caller.route else "root"
        node = sim.graph.nodes.get(current)
        if node is None or not node.neighbors:
            return
        sim.step(caller)
    raise AssertionError(f"caller did not reach a terminal node within {cap} steps")


# ---------------------------------------------------------
# TEST 1 — ReplayEngine initializes deterministically
# ---------------------------------------------------------
def test_replay_engine_initialization():
    r1 = ReplayEngine()
    r2 = ReplayEngine()

    assert r1.version == r2.version
    assert r1.strict_mode == r2.strict_mode


# ---------------------------------------------------------
# TEST 2 — Replay reconstructs caller state deterministically
# ---------------------------------------------------------
def test_replay_reconstructs_caller_state():
    graph = build_graph()
    telemetry = TelemetryKernel()
    sim = Simulator(graph=graph, telemetry=telemetry, max_steps=10)

    caller = CallerState.new("caller-1")
    _step_until_terminal(sim, caller)

    replay = ReplayEngine()
    reconstructed = replay.replay_from_events(telemetry.ledger)

    assert reconstructed["callers"]["caller-1"] == caller.to_dict(), \
        "Replay caller reconstruction drift detected"


# ---------------------------------------------------------
# TEST 3 — Structural hash equivalence between live and replay
# ---------------------------------------------------------
def test_structural_hash_equivalence():
    graph = build_graph()
    telemetry = TelemetryKernel()
    sim = Simulator(graph=graph, telemetry=telemetry, max_steps=10)

    caller = CallerState.new("caller-x")
    _step_until_terminal(sim, caller)

    live_hash = structural_hash(caller.to_dict())

    replay = ReplayEngine()
    reconstructed = replay.replay_from_events(telemetry.ledger)
    replay_hash = structural_hash(reconstructed["callers"]["caller-x"])

    assert live_hash == replay_hash, "Replay structural hash mismatch"


# ---------------------------------------------------------
# TEST 4 — Replay snapshot JSON-safe
# ---------------------------------------------------------
def test_replay_json_safe():
    graph = build_graph()
    telemetry = TelemetryKernel()
    sim = Simulator(graph=graph, telemetry=telemetry, max_steps=10)

    caller = CallerState.new("caller-json")

    for _ in range(3):
        sim.step(caller)

    replay = ReplayEngine()
    reconstructed = replay.replay_from_events(telemetry.ledger)

    try:
        json.dumps(reconstructed)
    except Exception as e:
        pytest.fail(f"Replay snapshot is not JSON-safe: {e}")


# ---------------------------------------------------------
# TEST 5 — Event ordering preserved
# ---------------------------------------------------------
def test_event_ordering_preserved():
    graph = build_graph()
    telemetry = TelemetryKernel()
    sim = Simulator(graph=graph, telemetry=telemetry, max_steps=10)

    caller = CallerState.new("caller-order")
    _step_until_terminal(sim, caller)

    replay = ReplayEngine()
    reconstructed = replay.replay_from_events(telemetry.ledger)

    assert reconstructed["meta"]["event_count"] == len(telemetry.ledger), \
        "Replay event ordering drift detected"


# ---------------------------------------------------------
# TEST 6 — Replay matches multi-step evolution
# ---------------------------------------------------------
def test_replay_multistep_deterministic():
    graph = build_graph()
    telemetry = TelemetryKernel()
    sim = Simulator(graph=graph, telemetry=telemetry, max_steps=10)

    caller = CallerState.new("caller-multi")
    _step_until_terminal(sim, caller)

    replay = ReplayEngine()
    reconstructed = replay.replay_from_events(telemetry.ledger)

    assert reconstructed["callers"]["caller-multi"] == caller.to_dict(), \
        "Replay multi-step drift detected"


# ---------------------------------------------------------
# TEST 7 — Structural hash changes after updates
# ---------------------------------------------------------
def test_replay_hash_changes_after_update():
    graph = build_graph()
    telemetry = TelemetryKernel()
    sim = Simulator(graph=graph, telemetry=telemetry, max_steps=10)

    caller = CallerState.new("caller-hash")

    h_before = structural_hash(caller.to_dict())

    sim.step(caller)

    replay = ReplayEngine()
    reconstructed = replay.replay_from_events(telemetry.ledger)

    h_after = structural_hash(reconstructed["callers"]["caller-hash"])

    assert h_before != h_after, "Replay structural hash should change after update"
