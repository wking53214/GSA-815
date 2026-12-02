"""
IntegrationLoop.py -- Tier 3.5 integration loop.

Wires the proven components (Simulator, PathCongestion, PPOEngine,
TelemetryKernel) into one continuous, deterministic, replay-safe run.
Designed by Fable via a scoped red/blue prompt (2026-07-02), then re-verified
against the REAL LatentPayload (which was not in Fable's context -- it ran
latent=None).

REWRITTEN 2026-07-02 (second pass, same day): corrected for the queue-node
mistake fixed in Simulator/Build_Graph/PathCongestion. Phase B now filters by
node KIND (step-only), not by "_queue" string suffix, since queue-named
nodes no longer exist. Gained a diversion path (system-initiated mid-journey
escape to a human) alongside the existing hangup path (caller-initiated
abandonment).

Does NOT modify any proven component.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple, Set
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).parent.parent / "Aggregation"))
from PathCongestion import compute_path_congestion


@dataclass
class IntegrationLoop:
    simulator: Any
    engine: Any
    telemetry: Any
    max_ticks: int = 10_000
    stimuli: Dict[Tuple[int, str], Dict[str, Any]] = field(default_factory=dict)
    hangups: Set[Tuple[int, str]] = field(default_factory=set)
    diversions: Set[Tuple[int, str]] = field(default_factory=set)

    def __post_init__(self):
        # split-ledger guard (identity, not equality, on purpose)
        if self.telemetry is not self.simulator.telemetry:
            raise ValueError("GSA Violation: loop telemetry and simulator.telemetry "
                             "must be the SAME object -- a split ledger is not replayable.")

    def _node(self, c):
        return c.route[-1] if c.route else "root"

    def _is_terminal(self, c) -> bool:
        n = self.simulator.graph.nodes.get(self._node(c))
        return n is None or not n.neighbors

    def _engine_config(self):
        return {"lr": self.engine.lr, "gamma": self.engine.gamma,
                "eps_clip": self.engine.eps_clip, "seed": self.engine.seed}

    def _apply_stimulus(self, tick, c):
        f = self.stimuli.get((tick, c.caller_id))
        if f:
            for k in sorted(f):
                setattr(c.dynamic, k, f[k])

    def _terminate(self, active, cid):
        # THE only removal path -- record ALWAYS precedes remove.
        self.simulator.record_termination(active[cid])
        del active[cid]

    def run(self, initial_callers: List[Any]) -> Dict[str, Any]:
        ids = [c.caller_id for c in initial_callers]                 # duplicate guard
        if len(set(ids)) != len(ids):
            raise ValueError(f"GSA Violation: duplicate caller_ids "
                             f"{sorted({i for i in ids if ids.count(i) > 1})}")

        # Fixed 2026-07-02 (C1): reject unknown intents at construction, not
        # by falling through to a routing guess -- see Simulator._next_node's
        # matching fix. Same failure mode, closed at the population boundary too.
        unknown = sorted({c.intent for c in initial_callers
                          if c.intent not in self.simulator.graph.journeys})
        if unknown:
            raise ValueError(f"GSA Violation: intents without journeys: {unknown}")

        active = {c.caller_id: c for c in initial_callers}

        self.telemetry.record("loop_start", {                        # replay root
            "population": [active[cid].snapshot() for cid in sorted(active)],
            "config": {"max_ticks": self.max_ticks, "engine": self._engine_config()},
            "graph": self.simulator.graph.to_dict(),
            "stimuli": [[t, cid, {k: fv[k] for k in sorted(fv)}]
                        for (t, cid), fv in sorted(self.stimuli.items())],
            "hangups": [list(h) for h in sorted(self.hangups)],
            "diversions": [list(d) for d in sorted(self.diversions)],
        })

        for cid in sorted(active):                                   # pre-loop sweep
            if self._is_terminal(active[cid]):
                self._terminate(active, cid)

        tick, terminated = 0, 0
        while active:
            if tick >= self.max_ticks:
                raise RuntimeError(f"GSA Violation: max_ticks exhausted, {sorted(active)} still active")

            hung_up = []
            for cid in sorted(active):                               # Phase A: step, divert, or hang up
                if (tick, cid) in self.hangups:
                    self._terminate(active, cid)                     # abandoned -- no step, no snapshot
                    hung_up.append(cid)
                    terminated += 1
                    continue
                self._apply_stimulus(tick, active[cid])
                if (tick, cid) in self.diversions:
                    self.simulator.divert(active[cid])
                else:
                    self.simulator.step(active[cid])

            node_snapshots = {}                                      # Phase B: node-KIND filter, not string suffix
            for cid in sorted(active):
                node = self._node(active[cid])
                if self.simulator.graph.kind_of(node) == "step":
                    node_snapshots.setdefault(node, []).append(active[cid].snapshot())

            if node_snapshots:                                       # Phase C: never on empty map
                loads = compute_path_congestion(node_snapshots)
                triage = self.engine.compute_action(loads)["probs"]
            else:
                loads, triage = {}, None

            term_this_tick = []                                      # Phase D: terminal sweep
            for cid in sorted(active):
                if self._is_terminal(active[cid]):
                    self._terminate(active, cid)
                    term_this_tick.append(cid)
                    terminated += 1

            self.telemetry.record("tick_summary", {
                "tick": tick, "queue_loads": loads, "triage": triage,
                "hung_up": hung_up, "terminated_this_tick": term_this_tick,
                "active_after": sorted(active)})
            tick += 1

        self.telemetry.record("loop_end", {"ticks": tick, "terminated": terminated})
        return {"ticks": tick, "terminated": terminated,
                "ledger_hash": self.telemetry.structural_hash()}
