# Row Count: 118

"""
Simulator.py
------------

Deterministic per-caller graph-traversal engine.

REWRITTEN 2026-07-02, correcting a structural mistake surfaced through
conversation, not a review: the graph previously modeled "queue" nodes
callers could dwell at, but "a queue doesn't exist in an IVR, only
directionality." Routing now follows the caller's declared journey through
the corrected graph (see Model/Build_Graph.py) instead of guessing an
"{intent}_queue" node by string convention. Designed by Fable via a scoped
red/blue prompt, independently re-verified before landing -- see CHANGES.md.

The IVR's job ends at one of two first-class success markers: a self-service
RESOLUTION point, or a HANDOFF point (the door to the ACD opening -- not the
ACD confirming receipt, that's past the door and Iceberg can't see it).
Both markers are terminal nodes -- instants a caller's route ends at, not
places anyone dwells. update_queue() is DELETED, not stubbed: it maintained
occupancy of a place that cannot exist.

record_termination() classifies success/abandonment purely structurally --
did the caller's route reach a marker or not -- with NO threshold anywhere
in that determination. peak_frustration is recorded as a severity signal
for triage, never as the classifier.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any


@dataclass
class Simulator:
    """
    Deterministic graph-traversal simulator.

    Governance Notes:
    - No trained/learned ML in the per-step path -- LatentPayload's
      deterministic frustration/trust rules still run every step; "no ML"
      means no policy inference happens here, not "nothing behavioral
      happens here."
    - max_steps is enforced PER CALLER via caller.latent.step_index.
    - Marker guard (added 2026-07-02): a caller standing on a resolution or
      handoff node is past the door. step() and divert() both refuse to run
      on such a caller -- this makes post-handoff latent evolution
      structurally impossible, not just something the loop happens to avoid
      by sweeping terminals same-tick. Enforcement belongs in the mechanism.
    """
    graph: Any
    telemetry: Any
    max_steps: int = 815

    def __post_init__(self):
        if not hasattr(self.graph, "nodes"):
            raise ValueError("Simulator.graph must expose a .nodes mapping (got: %r)" % type(self.graph))

    def _current_node(self, caller: "CallerState") -> str:
        return caller.route[-1] if caller.route else "root"

    def _guard_not_past_door(self, caller: "CallerState", op: str) -> None:
        current = self._current_node(caller)
        kind = self.graph.kind_of(current) if current in self.graph.nodes else "step"
        if kind != "step":
            raise RuntimeError(
                f"GSA Violation: caller {caller.caller_id} is at intent-addressed "
                f"marker '{current}' -- past the door. No {op}, no latent "
                f"evolution, no data exists here (Correction 2)."
            )

    def _next_node(self, caller: "CallerState") -> str:
        """
        Deterministic, journey-based traversal (replaces the old
        "{intent}_queue" string-matching rule). Terminal: stay. Journey
        successor if the caller's declared intent has one through this
        branch. Single neighbor: follow, no decision to make.

        Fixed 2026-07-02: the original fallback ("no journey match -> take
        the first neighbor") could silently walk a caller with an unmatched
        intent down a DIFFERENT intent's journey to that intent's own
        resolution node -- a silent misclassification (a caller who wanted
        billing structurally reads as a successful balance inquiry). Now
        raises loudly instead. Real IVRs do route unrecognized input
        somewhere -- that has to be a declared journey (e.g. an "unrecognized"
        intent with its own handoff), not a fallback to stumble into.
        """
        current = self._current_node(caller)
        node = self.graph.nodes.get(current)
        if node is None or not node.neighbors:
            return current
        nxt = self.graph.journey_next(caller.intent, current)
        if nxt is not None and nxt in node.neighbors:
            return nxt
        if len(node.neighbors) == 1:
            return node.neighbors[0]
        raise RuntimeError(
            f"GSA Violation: intent '{caller.intent}' has no journey through "
            f"branch '{current}' -- refusing to route a caller down a path "
            f"nobody declared."
        )

    def step(self, caller: "CallerState") -> dict:
        """
        Advance one caller by one step: traverse the graph, evolve latent
        state, record a full-state telemetry snapshot for replay.
        """
        self._guard_not_past_door(caller, "step")

        if caller.latent is not None and caller.latent.step_index >= self.max_steps:
            raise RuntimeError(
                f"GSA Violation: caller {caller.caller_id} exceeded max_steps ({self.max_steps})."
            )

        current = self._current_node(caller)
        next_node = self._next_node(caller)
        moved = next_node != current

        if moved:
            caller.route.append(next_node)
        caller.next_node = next_node

        # Latent evolution runs even on the step that ARRIVES at a marker --
        # that arrival IS the door-opening instant, boundary-inclusive on the
        # IVR side, and the last latent evolution that caller ever gets.
        if caller.latent is not None:
            caller.latent.update_after_step(caller.dynamic)

        if self.telemetry is not None:
            self.telemetry.record("step", {
                "caller_id": caller.caller_id,
                "state": caller.to_dict(),
            })

        result = {"caller_id": caller.caller_id, "next_node": next_node, "moved": moved}
        if caller.latent is not None:
            result["content_hash"] = caller.latent.content_hash()
            result["structural_hash"] = caller.latent.structural_hash()
        return result

    def divert(self, caller: "CallerState") -> dict:
        """
        System-initiated escape to a human mid-journey (0-out, "agent",
        repeated-failure policy). Follows the current node's unique
        handoff-kind neighbor. Latent still evolves -- diversion is an
        IVR-scope event, often a high-friction one.
        """
        self._guard_not_past_door(caller, "divert")

        current = self._current_node(caller)
        node = self.graph.nodes[current]
        escapes = [n for n in node.neighbors if self.graph.kind_of(n) == "handoff"]
        if len(escapes) != 1:
            raise RuntimeError(
                f"GSA Violation: no deterministic escape from {current} "
                f"(found {len(escapes)})"
            )
        caller.route.append(escapes[0])
        caller.next_node = escapes[0]
        if caller.latent is not None:
            caller.latent.update_after_step(caller.dynamic)
        if self.telemetry is not None:
            self.telemetry.record("step", {
                "caller_id": caller.caller_id,
                "diverted": True,
                "state": caller.to_dict(),
            })
        result = {"caller_id": caller.caller_id, "next_node": escapes[0],
                  "moved": True, "diverted": True}
        if caller.latent is not None:
            result["content_hash"] = caller.latent.content_hash()
            result["structural_hash"] = caller.latent.structural_hash()
        return result

    def record_termination(self, caller: "CallerState") -> dict:
        """
        Correction 4: BINARY and STRUCTURAL. success <=> the route touched an
        intent-addressed marker (resolution OR handoff -- both first-class
        success); abandonment <=> it did not. No threshold participates in
        this determination. peak_frustration is a SEVERITY signal for
        triage -- how bad, never whether.

        marker_intent / intent_matched: records (does not judge) whether the
        marker reached belongs to the caller's own declared intent -- a
        misrouted-but-connected caller is still structurally SUCCESS (Iceberg
        cannot see past the door either way), but the mismatch fact is
        route-derivable and audit-relevant, so it's recorded.
        """
        route = list(caller.route)
        res, hof = self.graph.resolution_nodes(), self.graph.handoff_nodes()
        marker = next((n for n in route if n in res or n in hof), None)

        if marker is None:
            outcome, path = "abandonment", None
        else:
            path = "self_service" if marker in res else "handoff"
            outcome = "success"

        marker_intent = self.graph.marker_owner.get(marker) if marker else None
        peak = caller.latent.peak_frustration if caller.latent is not None else 0.0

        record = {
            "caller_id": caller.caller_id,
            "intent": caller.intent,
            "outcome": outcome,                    # "success" | "abandonment"
            "outcome_path": path,                  # "self_service" | "handoff" | None
            "marker_node": marker,                 # which door, or None
            "marker_intent": marker_intent,
            "intent_matched": (None if marker is None else marker_intent == caller.intent),
            "peak_frustration": float(peak),       # severity, NOT classifier
            "final_frustration": float(caller.dynamic.frustration),
            "route_length": len(route),
        }
        if self.telemetry is not None:
            self.telemetry.record("termination", record)
        return record
