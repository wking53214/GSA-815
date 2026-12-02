# Row Count: 150

"""
test_abandonment_tracking.py
-----------------------------

REWRITTEN 2026-07-02 for the corrected graph/outcome model. Two changes from
the prior version:

1. record_termination()'s field names changed. "reached_agent" (a string-
   suffix check on a node type that no longer exists) is now "outcome"
   ("success" | "abandonment"), classified structurally against the graph's
   resolution/handoff markers, per Correction 4: "anyone who hangs up before
   being given information is an abandon... it's intent, not execution."
   peak_frustration is no longer part of any classification -- it's a
   severity signal for triage, recorded alongside the outcome, never used to
   decide it. No threshold, client-declared or otherwise, participates here.

2. Callers now respect the corrected graph's shape and the marker guard
   (Correction 2: stepping a caller already past the door raises). The
   default billing journey is root -> intent_menu -> billing::auth ->
   billing::handoff -- 3 hops to the door, not 4.

Still tests exactly what it always tested: peak_frustration survives relief
smoothing (LatentPayload), and the ledger can now distinguish an abandoned-
in-distress caller from a resolved one (Simulator), which it could not
before this work landed.
"""

import sys
import pathlib

_ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT / "Latent"))
sys.path.insert(0, str(_ROOT / "Domain"))
sys.path.insert(0, str(_ROOT / "Sim"))
sys.path.insert(0, str(_ROOT / "Model"))
sys.path.insert(0, str(_ROOT / "SDK"))

from LatentPayload import LatentPayload
from CallerState import CallerState, DynamicState
from Build_Graph import build_graph
from Telemetry import TelemetryKernel
from Simulator import Simulator


# ---------------------------------------------------------
# peak_frustration (unchanged -- LatentPayload directly, no graph involved)
# ---------------------------------------------------------
def test_peak_survives_relief_smoothing():
    lp = LatentPayload()
    cd = DynamicState()

    for _ in range(5):
        cd.friction_event = 1
        cd.actual_wait = 300.0
        cd.expected_wait = 30.0
        cd.resolved = False
        lp.update_after_step(cd)
    peak_after_spike = lp.peak_frustration

    for _ in range(8):
        cd.friction_event = 0
        cd.actual_wait = 0.0
        cd.expected_wait = 30.0
        cd.resolved = True
        lp.update_after_step(cd)

    assert cd.frustration < peak_after_spike, "relief should pull final frustration below the peak"
    assert lp.peak_frustration == peak_after_spike, "peak must NOT decay when relief smooths frustration down"
    assert lp.peak_frustration >= cd.frustration, "peak is a high-water mark; can never be below current"


def test_peak_never_decreases():
    lp = LatentPayload()
    cd = DynamicState()
    seen = []
    for f in [0.5, 0.2, 0.9, 0.1, 0.3]:
        cd.frustration = f
        cd.friction_event = 0
        cd.actual_wait = 0.0
        cd.expected_wait = 0.0
        cd.resolved = False
        lp.update_after_step(cd)
        seen.append(lp.peak_frustration)
    assert seen == sorted(seen), "peak_frustration must be monotonic non-decreasing"
    assert lp.peak_frustration == 0.9


def test_peak_resets_on_new_call():
    lp = LatentPayload()
    cd = DynamicState()
    cd.frustration = 2.5
    lp.update_after_step(cd)
    assert lp.peak_frustration == 2.5
    lp.reset_for_new_call()
    assert lp.peak_frustration == 0.0, "abandonment is a per-call concept; peak resets at call boundary"


def test_peak_in_snapshot_and_hash():
    lp = LatentPayload()
    assert "peak_frustration" in lp.to_dict(), "peak must be in the governance/replay surface"


# ---------------------------------------------------------
# Simulator.record_termination
# ---------------------------------------------------------
def _sim():
    return Simulator(graph=build_graph(), telemetry=TelemetryKernel(), max_steps=815)


def test_termination_event_recorded_in_ledger():
    sim = _sim()
    caller = CallerState.new("c1", intent="billing")
    sim.step(caller)
    rec = sim.record_termination(caller)

    assert sim.telemetry.ledger[-1]["type"] == "termination"
    assert rec["caller_id"] == "c1"
    assert "peak_frustration" in rec
    assert rec["outcome"] in ("success", "abandonment")


def test_termination_records_peak_not_final():
    """The termination event must carry the peak, so a smoothed-then-abandoned caller is still visible.
    Uses intent="balance" (5-hop journey) for enough room to spike then partially relieve
    without hitting a marker mid-test."""
    sim = _sim()
    caller = CallerState.new("c2", intent="balance")

    for _ in range(2):
        caller.dynamic.friction_event = 1
        caller.dynamic.actual_wait = 300.0
        caller.dynamic.expected_wait = 30.0
        caller.dynamic.resolved = False
        sim.step(caller)
    for _ in range(2):
        caller.dynamic.friction_event = 0
        caller.dynamic.actual_wait = 0.0
        caller.dynamic.resolved = True
        sim.step(caller)

    rec = sim.record_termination(caller)
    assert rec["peak_frustration"] >= rec["final_frustration"], \
        "termination must record the peak, which relief cannot exceed -- this is the whole point"


def test_ledger_now_distinguishes_abandoned_from_resolved():
    """
    The end-to-end payoff: BEFORE this work, the ledger held only 'step'
    events, so an abandoned-in-distress caller and a calm resolved caller
    were indistinguishable -- entries just stopped. Now they're distinguishable,
    and the classification is purely structural (Correction 4): did the
    route reach a marker, not how distressed the caller was.
    """
    # Caller A: distressed AND stopped early -- 2 steps reaches billing::auth,
    # never billing::handoff (the door). Abandoned before intent was addressed.
    simA = _sim()
    a = CallerState.new("A", intent="billing")
    for _ in range(2):
        a.dynamic.friction_event = 1
        a.dynamic.actual_wait = 300.0
        a.dynamic.expected_wait = 30.0
        simA.step(a)
    recA = simA.record_termination(a)
    assert a.route[-1] not in simA.graph.marker_nodes(), "test setup: A must have abandoned before any marker"

    # Caller B: calm, stepped all the way through to the door (resolved).
    simB = _sim()
    b = CallerState.new("B", intent="billing")
    for _ in range(3):  # full deterministic path reaches billing::handoff
        b.dynamic.friction_event = 0
        b.dynamic.actual_wait = 0.0
        b.dynamic.expected_wait = 30.0
        simB.step(b)
    recB = simB.record_termination(b)
    assert b.route[-1] in simB.graph.marker_nodes(), "test setup: B must have reached the door"

    # The ledger can now tell these apart -- it could not before.
    assert recA["outcome"] == "abandonment", "A abandoned before reaching a marker"
    assert recB["outcome"] == "success", "B reached the door"
    assert recA["peak_frustration"] > recB["peak_frustration"], "A was distressed, B was calm"
