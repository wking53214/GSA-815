"""
Caller drift monitor - is the caller population sliding away from its own baseline?

Ported 2026-12-02 from a 2026-06-28 Sentinel prototype that existed only on Google Drive (see PROVENANCE.md).
The prototype read columns of a synthetic call CSV (sentiment score, escalation probability, emotional state,
assigned route). The live path has none of those, so this version reads what the live path does produce for
each call: the `Assessment` that `IvrPack.assess` returns.

WHAT IT DOES
------------
It learns a baseline from an earliest window of calls, then scores a later window (an "interval") against it.
Each call is scored on its own and the population figures are assembled from the calls, so the callers who
moved furthest can be named. Five signals, each counted only in the worsening direction:

  - frustration        the call's `emotion.frustration` (0..1) rising above the baseline mean
  - patience           the call's `emotion.patience` (0..1) falling below the baseline mean
  - friction           the call's measured `friction_count` rising, in baseline standard deviations
  - routing honesty    governed calls (the cassette's `governance_trigger` reached) reaching a person less
                       often than in the baseline. A governed call that never reaches an agent or an
                       escalation stop is the "fake containment" case: contained in automation, counted as
                       handled. Only calls whose route is VERIFIED (real ivr_events) count here; a route
                       inferred from the caller's phone digit says nothing about where the caller went.
  - reason mix         the intent classification mix moving away from the baseline mix
                       (total-variation distance)

A call the pack could not read, or whose ivr_events were malformed, is a fault, never a calm call. When the
share of faults in an interval reaches `fault_rate_fault`, the interval is reported DATA_FAULT and not judged.

WHAT IT DOES NOT DO
-------------------
- It does not act. It runs on the live call path (`process_call`): `IcebergProductionHarness` feeds every
  assessment to `LiveCallerDrift` (below), which learns a baseline from the first calls the process sees and
  then scores consecutive intervals. Verdicts go to Prometheus gauges and the `process_batch` summary, labelled
  advisory. No routing or governance decision reads them, and nothing is written to the ledger.
- Its baseline lives in process memory. A restart, a recreated harness, a cassette swap and each API worker
  start their own; `LiveCallerDrift.status()` reports how far learning has got.
- It does not measure caller emotion. `frustration` and `patience` are ESTIMATED: `observe_perceive_core`
  infers them from friction and elapsed time, and friction comes from waits that are themselves ESTIMATED on
  the fallback ingest path. Drift in them is drift in waits and friction, reported under those names.
- Its thresholds (`DriftConfig`) are illustrative starting values, not calibrated against a real contact
  center. They are monitoring thresholds, not governance parameters: no decision reads them.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

from event_v1 import PROVENANCE_VERIFIED
from observe_perceive_core import PerceiveCore
from twilio_log_ingestion import NODE_ROLE_AGENT, NODE_ROLE_ESCALATION


class DriftVerdict(str, Enum):
    STABLE = "STABLE"                # in line with the baseline
    DRIFTING = "DRIFTING"            # a signal crossed its warn line
    DETERIORATING = "DETERIORATING"  # a signal crossed its act line
    DATA_FAULT = "DATA_FAULT"        # too many unreadable calls to judge the interval


@dataclass(frozen=True)
class CallSignals:
    """The per-call values the monitor reads, taken from one live-path assessment."""
    call_id: str
    frustration: float   # 0..1, ESTIMATED (observe_perceive_core.get_emotional_state)
    patience: float      # 0..1, ESTIMATED (same)
    friction_count: int  # measured by ivr_pack.observe_friction against the cassette's long_wait_threshold
    governed: bool       # friction_count reached the cassette's governance_trigger
    reached_person: bool  # the journey has an agent or escalation stop (role tag first, then name)
    route_verified: bool  # the journey came from real ivr_events, not the phone-digit fallback
    reason: str          # intent classification (cassette label)


@dataclass(frozen=True)
class CallFault:
    """A call that could not be read. Counted against the interval, never scored."""
    call_id: str
    reason: str


Observation = Union[CallSignals, CallFault]


def _unit(x: Any) -> Optional[float]:
    """x as a float in [0, 1], or None."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) and 0.0 <= x <= 1.0 else None


def reached_person(journey: Sequence[str], node_roles: Optional[Dict[str, str]] = None) -> bool:
    """Whether a journey reached an agent or an escalation stop.

    Same rule as `PerceiveCore.infer_outcome`: a node's role tag is trusted first; an untagged node counts
    only if its name is in `PerceiveCore.RESOLUTION_NODES` or `ESCALATION_NODES`.
    """
    roles = node_roles or {}
    for node in journey:
        role = roles.get(node)
        if role in (NODE_ROLE_AGENT, NODE_ROLE_ESCALATION):
            return True
        if role is None and (node in PerceiveCore.RESOLUTION_NODES or node in PerceiveCore.ESCALATION_NODES):
            return True
    return False


def call_signals_from_assessment(assessment: Any) -> Observation:
    """Read one `IvrPack.assess` result. Anything that is not a readable assessment is a fault."""
    call = getattr(assessment, "private", None)
    journey = getattr(call, "journey", None)
    if call is None or journey is None:
        response = getattr(assessment, "response", None)
        detail = response.get("error") if isinstance(response, dict) else type(assessment).__name__
        return CallFault(call_id="unknown", reason=f"not_assessed: {detail}")
    call_id = str(call.call_sid or journey.caller_id)
    emotion = call.emotion
    frustration = _unit(getattr(emotion, "frustration", None))
    patience = _unit(getattr(emotion, "patience", None))
    if frustration is None or patience is None:
        return CallFault(call_id=call_id, reason="emotion_out_of_range")
    friction = call.friction_count
    if isinstance(friction, bool) or not isinstance(friction, int) or friction < 0:
        return CallFault(call_id=call_id, reason="friction_count_invalid")
    return CallSignals(
        call_id=call_id,
        frustration=frustration,
        patience=patience,
        friction_count=friction,
        governed=bool(assessment.governance_required),
        reached_person=reached_person(journey.journey, getattr(journey, "node_roles", None)),
        route_verified=getattr(journey, "route_provenance", None) == PROVENANCE_VERIFIED,
        reason=str(call.intent_signal.classification),
    )


def signals_from_records(pack: Any, records: Iterable[Dict[str, Any]], params: Any) -> List[Observation]:
    """Assess each Twilio record with the pack, as the live path does, and read the result.

    `pack.assess` has no side effects (metrics and learning happen later, in `on_assessed`). A record with
    malformed ivr_events makes the parser raise ValueError; that call becomes a fault here, as does a record
    the pack rejects.
    """
    out: List[Observation] = []
    for record in records:
        try:
            assessment = pack.assess(record, params)
        except ValueError as exc:
            out.append(CallFault(call_id=str(record.get("sid") or "unknown"), reason=f"unreadable: {exc}"[:200]))
            continue
        obs = call_signals_from_assessment(assessment)
        if isinstance(obs, CallFault) and obs.call_id == "unknown":
            obs = CallFault(call_id=str(record.get("sid") or "unknown"), reason=obs.reason)
        out.append(obs)
    return out


@dataclass(frozen=True)
class CallerBaseline:
    """The population's own normal, learned from an earliest window."""
    n: int
    mean_frustration: float
    mean_patience: float
    mean_friction: float
    std_friction: float
    # P(reached a person | governed), over governed calls with a VERIFIED route.
    governed_reached_person_rate: float
    # True when the baseline had no governed verified-route call and the rate above is the assumption 1.0
    # (a governed caller should reach a person), not a measurement.
    governed_rate_assumed: bool
    reason_distribution: Dict[str, float]

    @staticmethod
    def from_signals(signals: Sequence[Observation]) -> "CallerBaseline":
        calls = [s for s in signals if isinstance(s, CallSignals)]
        if not calls:
            raise ValueError("cannot build a baseline from zero readable calls")
        n = len(calls)
        mean_fr = sum(c.frustration for c in calls) / n
        mean_pa = sum(c.patience for c in calls) / n
        mean_fc = sum(c.friction_count for c in calls) / n
        std_fc = math.sqrt(sum((c.friction_count - mean_fc) ** 2 for c in calls) / n)
        governed = [c for c in calls if c.governed and c.route_verified]
        if governed:
            rate, assumed = sum(1 for c in governed if c.reached_person) / len(governed), False
        else:
            rate, assumed = 1.0, True
        reasons = Counter(c.reason for c in calls)
        return CallerBaseline(
            n=n, mean_frustration=mean_fr, mean_patience=mean_pa, mean_friction=mean_fc, std_friction=std_fc,
            governed_reached_person_rate=rate, governed_rate_assumed=assumed,
            reason_distribution={k: v / n for k, v in reasons.items()},
        )


@dataclass(frozen=True)
class DriftConfig:
    """Illustrative thresholds. Not calibrated, and not governance parameters (see the module docstring)."""
    # frustration rise / patience fall, mean per call on the 0..1 scale
    unit_warn: float = 0.10
    unit_act: float = 0.25
    # friction rise, mean per call in baseline standard deviations
    friction_z_warn: float = 0.5
    friction_z_act: float = 1.0
    # a friction spread below one event is not a usable scale, so the standard deviation is floored here
    friction_std_floor: float = 1.0
    # fall in the governed-reached-a-person rate
    routing_drop_warn: float = 0.10
    routing_drop_act: float = 0.25
    # total-variation distance of the reason mix
    reason_tv_warn: float = 0.15
    reason_tv_act: float = 0.30
    # share of unreadable calls at which the interval is not judged
    fault_rate_fault: float = 0.30
    # fewest governed verified-route calls in an interval for routing honesty to be judged
    min_governed_for_routing: int = 5
    top_k: int = 5


@dataclass
class DriftResult:
    verdict: DriftVerdict
    drift_energy: float  # sum of the five signals, each divided by its act line
    n_calls: int
    n_faults: int
    fault_rate: float
    frustration_drift: float
    patience_drift: float
    friction_drift: float
    routing_honesty_drift: Optional[float]  # None when too few governed verified-route calls to judge
    reason_mix_drift: float
    verified_route_share: float
    dominant_signal: str
    rationale: str
    top_contributors: List[Tuple[str, float]] = field(default_factory=list)
    fault_reasons: Dict[str, int] = field(default_factory=dict)
    assumptions: List[str] = field(default_factory=list)


class CallerDriftMonitor:
    """Score intervals of calls against a learned baseline."""

    def __init__(self, baseline: CallerBaseline, config: Optional[DriftConfig] = None):
        self.baseline = baseline
        self.c = config or DriftConfig()

    def _per_call(self, call: CallSignals) -> Dict[str, float]:
        b, c = self.baseline, self.c
        return {
            "frustration": max(0.0, call.frustration - b.mean_frustration),
            "patience": max(0.0, b.mean_patience - call.patience),
            "friction": max(0.0, (call.friction_count - b.mean_friction) / max(b.std_friction, c.friction_std_floor)),
        }

    def evaluate_interval(self, observations: Sequence[Observation]) -> DriftResult:
        c, b = self.c, self.baseline
        assumptions = [
            "Baseline is the population's own earliest window.",
            "frustration and patience are ESTIMATED from friction and elapsed time, not measured.",
            "Thresholds are illustrative, not calibrated.",
        ]
        clean = [o for o in observations if isinstance(o, CallSignals)]
        faults = [o for o in observations if isinstance(o, CallFault)]
        n_total = len(observations)
        fault_rate = len(faults) / n_total if n_total else 0.0
        fault_reasons = dict(Counter(f.reason.split(":")[0] for f in faults))

        if n_total == 0 or not clean or fault_rate >= c.fault_rate_fault:
            return DriftResult(
                verdict=DriftVerdict.DATA_FAULT, drift_energy=0.0, n_calls=len(clean), n_faults=len(faults),
                fault_rate=round(fault_rate, 4), frustration_drift=0.0, patience_drift=0.0, friction_drift=0.0,
                routing_honesty_drift=None, reason_mix_drift=0.0, verified_route_share=0.0,
                dominant_signal="data_integrity",
                rationale=(f"Data fault: {len(faults)} of {n_total} calls unreadable ({fault_rate:.0%}). "
                           "The interval cannot be judged; check the feed, not the operation."),
                fault_reasons=fault_reasons, assumptions=assumptions)

        n = len(clean)
        per = [(call.call_id, self._per_call(call)) for call in clean]
        # Population drift is the shift of the interval's mean from the baseline mean, clipped at zero AFTER
        # averaging. Averaging per-call values that were each clipped at zero first would count every call
        # above the baseline mean and none below it, so an unchanged population (any population with spread)
        # would score as drifting against itself. The per-call values are kept for naming the top movers.
        frustration = max(0.0, sum(x.frustration for x in clean) / n - b.mean_frustration)
        patience = max(0.0, b.mean_patience - sum(x.patience for x in clean) / n)
        friction = max(0.0, (sum(x.friction_count for x in clean) / n - b.mean_friction)
                       / max(b.std_friction, c.friction_std_floor))

        governed = [x for x in clean if x.governed and x.route_verified]
        if len(governed) >= c.min_governed_for_routing:
            rate = sum(1 for x in governed if x.reached_person) / len(governed)
            routing: Optional[float] = max(0.0, b.governed_reached_person_rate - rate)
            if b.governed_rate_assumed:
                assumptions.append("The baseline had no governed verified-route call; routing honesty is "
                                   "measured against the assumption that every governed caller reaches a person.")
        else:
            routing = None
            assumptions.append(f"Routing honesty not judged: {len(governed)} governed calls with a VERIFIED "
                               f"route, fewer than {c.min_governed_for_routing}.")

        live = Counter(x.reason for x in clean)
        reasons = set(b.reason_distribution) | set(live)
        reason_mix = 0.5 * sum(abs(live.get(r, 0) / n - b.reason_distribution.get(r, 0.0)) for r in reasons)

        strengths = {
            "frustration": frustration / c.unit_act,
            "patience": patience / c.unit_act,
            "friction": friction / c.friction_z_act,
            "routing_honesty": (routing or 0.0) / c.routing_drop_act,
            "reason_mix": reason_mix / c.reason_tv_act,
        }
        warns = {
            "frustration": frustration >= c.unit_warn,
            "patience": patience >= c.unit_warn,
            "friction": friction >= c.friction_z_warn,
            "routing_honesty": routing is not None and routing >= c.routing_drop_warn,
            "reason_mix": reason_mix >= c.reason_tv_warn,
        }
        if any(s >= 1.0 for s in strengths.values()):
            verdict = DriftVerdict.DETERIORATING
        elif any(warns.values()):
            verdict = DriftVerdict.DRIFTING
        else:
            verdict = DriftVerdict.STABLE
        dominant = max(strengths.items(), key=lambda kv: kv[1])[0]

        per.sort(key=lambda kv: sum(kv[1].values()), reverse=True)
        top = [(cid, round(sum(p.values()), 4)) for cid, p in per[:c.top_k] if sum(p.values()) > 0.0]

        return DriftResult(
            verdict=verdict, drift_energy=round(sum(strengths.values()), 4), n_calls=n, n_faults=len(faults),
            fault_rate=round(fault_rate, 4), frustration_drift=round(frustration, 4),
            patience_drift=round(patience, 4), friction_drift=round(friction, 4),
            routing_honesty_drift=None if routing is None else round(routing, 4),
            reason_mix_drift=round(reason_mix, 4),
            verified_route_share=round(sum(1 for x in clean if x.route_verified) / n, 4),
            dominant_signal=dominant,
            rationale=self._rationale(verdict, dominant, frustration, patience, friction, routing, reason_mix),
            top_contributors=top, fault_reasons=fault_reasons, assumptions=assumptions)

    @staticmethod
    def _rationale(verdict, dominant, frustration, patience, friction, routing, reason_mix) -> str:
        if verdict == DriftVerdict.STABLE:
            return "In line with the baseline."
        text = {
            "frustration": f"inferred frustration up {frustration:.2f} on average",
            "patience": f"inferred patience down {patience:.2f} on average",
            "friction": f"friction up {friction:.2f} baseline standard deviations",
            "routing_honesty": (f"governed calls reaching a person {(routing or 0.0):.0%} less often than in the "
                                "baseline (contained in automation)"),
            "reason_mix": f"intent mix moved from the baseline (total variation {reason_mix:.2f})",
        }[dominant]
        lead = "Deteriorating" if verdict == DriftVerdict.DETERIORATING else "Drifting"
        return f"{lead}: {text}."


# ---- the live runner: feeds the monitor from the call path ------------------------------------------------

#: Defaults for the live runner. Harness config may override each (`caller_drift_baseline_calls`,
#: `caller_drift_interval_calls`, `caller_drift_thresholds`). They are monitoring settings, not governance
#: parameters: no decision reads them, and they are deliberately not cassette parameters.
DEFAULT_BASELINE_CALLS = 500
DEFAULT_INTERVAL_CALLS = 200

ADVISORY_NOTE = ("advisory: describes the caller population; no routing or governance decision reads it. "
                 "Baseline and intervals are held in this process's memory only.")


class LiveCallerDrift:
    """Learn a baseline from the first calls a process sees, then score each following interval.

    Fed one live-path assessment at a time (`observe`), after the pack has assessed the call and before the
    governance gate. It only reads the assessment. Intervals are consecutive and do not overlap: when an
    interval fills, it is scored and a new one starts.

    State lives in this process's memory. A restart, a recreated harness (`resilient_harness` rebuilds the harness
    after a failure), a cassette swap, and each worker of a multi-worker API server all start their own baseline.
    `status()` says how far learning has got, so a restart reads as a restart and not as a clean result.
    It is not thread-safe; under a threaded server its counts can be off (the harness guards calls against its errors).
    """

    def __init__(self, baseline_calls: int = DEFAULT_BASELINE_CALLS, interval_calls: int = DEFAULT_INTERVAL_CALLS,
                 config: Optional[DriftConfig] = None):
        if baseline_calls < 1 or interval_calls < 1:
            raise ValueError("baseline_calls and interval_calls must be at least 1")
        self.baseline_calls = int(baseline_calls)
        self.interval_calls = int(interval_calls)
        self.config = config or DriftConfig()
        self.reset("process start")

    @classmethod
    def from_harness_config(cls, cfg: Dict[str, Any]) -> "LiveCallerDrift":
        thresholds = cfg.get("caller_drift_thresholds") or {}
        return cls(baseline_calls=cfg.get("caller_drift_baseline_calls", DEFAULT_BASELINE_CALLS),
                   interval_calls=cfg.get("caller_drift_interval_calls", DEFAULT_INTERVAL_CALLS),
                   config=DriftConfig(**thresholds))

    def reset(self, reason: str) -> None:
        """Forget the baseline and start learning again."""
        self._learning: List[Observation] = []
        self._interval: List[Observation] = []
        self.monitor: Optional[CallerDriftMonitor] = None
        self.baseline_reason = reason
        self.intervals_scored = 0
        self.last_result: Optional[DriftResult] = None
        self.last_baseline_error: Optional[str] = None

    def observe_assessment(self, assessment: Any) -> Optional[DriftResult]:
        return self.observe(call_signals_from_assessment(assessment))

    def observe(self, obs: Observation) -> Optional[DriftResult]:
        """Take one call. Returns the DriftResult when this call completes an interval, else None."""
        if self.monitor is None:
            self._learning.append(obs)
            if len(self._learning) >= self.baseline_calls:
                try:
                    self.monitor = CallerDriftMonitor(CallerBaseline.from_signals(self._learning), self.config)
                except ValueError as exc:
                    # every baseline call was a fault: say so and learn again
                    self.last_baseline_error = str(exc)
                self._learning = []
            return None
        self._interval.append(obs)
        if len(self._interval) < self.interval_calls:
            return None
        result = self.monitor.evaluate_interval(self._interval)
        self._interval = []
        self.intervals_scored += 1
        self.last_result = result
        return result

    @property
    def state(self) -> str:
        return "learning" if self.monitor is None else "monitoring"

    def status(self) -> Dict[str, Any]:
        r = self.last_result
        out: Dict[str, Any] = {
            "advisory": True,
            "note": ADVISORY_NOTE,
            "state": self.state,
            "baseline_started_by": self.baseline_reason,
            "baseline_calls_seen": len(self._learning) if self.monitor is None else self.monitor.baseline.n,
            "baseline_calls_needed": self.baseline_calls,
            "interval_calls_seen": len(self._interval),
            "interval_calls_needed": self.interval_calls,
            "intervals_scored": self.intervals_scored,
            "last_baseline_error": self.last_baseline_error,
            "last_verdict": r.verdict.value if r else None,
            "last_result": None,
        }
        if self.monitor is None:
            out["summary"] = (f"learning, {len(self._learning)} of {self.baseline_calls} baseline calls "
                              f"(started by {self.baseline_reason})")
        elif r is None:
            out["summary"] = (f"monitoring, first interval {len(self._interval)} of {self.interval_calls} calls; "
                              "no verdict yet")
        else:
            out["summary"] = f"monitoring, last interval {r.verdict.value}: {r.rationale}"
        if r is not None:
            out["last_result"] = {
                "verdict": r.verdict.value, "drift_energy": r.drift_energy, "n_calls": r.n_calls,
                "n_faults": r.n_faults, "fault_rate": r.fault_rate,
                "signals": {
                    "frustration": r.frustration_drift, "patience": r.patience_drift,
                    "friction": r.friction_drift, "routing_honesty": r.routing_honesty_drift,
                    "reason_mix": r.reason_mix_drift,
                },
                "verified_route_share": r.verified_route_share, "dominant_signal": r.dominant_signal,
                "rationale": r.rationale, "top_contributors": [list(t) for t in r.top_contributors],
                "fault_reasons": dict(r.fault_reasons), "assumptions": list(r.assumptions),
            }
        return out
