"""
Tests for caller_drift_monitor.py.

1. The prototype's eleven checks (2026-06-28), carried over onto the live path's per-call values: each kind of
   drift is caught and severity tracks it; a stable population is not flagged; unreadable calls become faults,
   never calm calls.
2. The real input: Twilio records run through the real IvrPack (no database, no network), including real
   ivr_events, the phone-digit fallback, and malformed ivr_events.
"""

import os
import random
import sys
from dataclasses import replace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from caller_drift_monitor import (  # noqa: E402
    CallerBaseline, CallerDriftMonitor, CallFault, CallSignals, DriftConfig, DriftVerdict,
    call_signals_from_assessment, reached_person, signals_from_records,
)
from production_harness import IcebergProductionHarness  # noqa: E402

NO_SERVICES = {"postgres_host": None, "claude_api_key": None, "twilio_account_sid": None}


# ---- synthetic population, built from CallSignals directly --------------------

def _call(cid, frustration=0.1, patience=0.6, friction=0, governed=False, person=True,
          verified=True, reason="BILLING"):
    return CallSignals(call_id=cid, frustration=frustration, patience=patience, friction_count=friction,
                       governed=governed, reached_person=person, route_verified=verified, reason=reason)


def _stable_population(n=400, seed=1):
    """Calm callers; governed callers (friction >= 2) reach a person 80% of the time."""
    rng = random.Random(seed)
    pop = []
    for i in range(n):
        friction = rng.choice([0, 0, 0, 1, 1, 2, 3])
        governed = friction >= 2
        person = rng.random() < 0.8 if governed else rng.random() < 0.5
        pop.append(_call(f"c{i}", frustration=round(rng.uniform(0.0, 0.3), 3),
                         patience=round(rng.uniform(0.5, 0.9), 3), friction=friction,
                         governed=governed, person=person,
                         reason=rng.choice(["BILLING", "BILLING", "SALES", "SUPPORT"])))
    return pop


def _monitor(pop=None):
    pop = pop or _stable_population()
    return CallerDriftMonitor(CallerBaseline.from_signals(pop), DriftConfig()), pop


def test_a_spread_out_population_scored_against_itself_is_exactly_stable():
    """Two-humped friction, wide frustration and patience: the very population the baseline was built from
    shows zero drift on every signal. (Clipping each call before averaging used to make this DRIFTING.)"""
    pop = [_call(f"s{i}", frustration=0.0 if i % 2 else 0.6, patience=0.9 if i % 2 else 0.2,
                 friction=0 if i % 2 else 4) for i in range(100)]
    mon, _ = _monitor(pop)
    res = mon.evaluate_interval(pop)
    assert res.verdict == DriftVerdict.STABLE, res.rationale
    assert (res.frustration_drift, res.patience_drift, res.friction_drift) == (0.0, 0.0, 0.0)


def test_stable_population_not_flagged():
    mon, _ = _monitor()
    res = mon.evaluate_interval(_stable_population(seed=2))
    assert res.verdict == DriftVerdict.STABLE, res.rationale


def test_patience_collapse_detected():
    mon, pop = _monitor()
    res = mon.evaluate_interval([replace(c, patience=0.0) for c in pop])
    assert res.verdict in (DriftVerdict.DRIFTING, DriftVerdict.DETERIORATING)
    assert res.dominant_signal == "patience"
    assert res.patience_drift > 0.5


def test_friction_surge_detected():
    """A friction surge also makes most calls governed, so routing honesty may move with it. The check is
    that friction drift rose and the verdict fired, not that friction is the only signal."""
    mon, pop = _monitor()
    res = mon.evaluate_interval([replace(c, friction_count=6, governed=True) for c in pop])
    assert res.verdict in (DriftVerdict.DRIFTING, DriftVerdict.DETERIORATING)
    assert res.friction_drift > 0.5


def test_routing_dishonesty_detected():
    """Fake containment: governed callers no longer reach a person."""
    mon, pop = _monitor()
    res = mon.evaluate_interval([replace(c, reached_person=False) if c.governed else c for c in pop])
    assert res.routing_honesty_drift is not None and res.routing_honesty_drift > 0.5
    assert res.verdict == DriftVerdict.DETERIORATING
    assert res.dominant_signal == "routing_honesty"
    assert "contained in automation" in res.rationale


def test_frustration_drift_detected():
    mon, pop = _monitor()
    res = mon.evaluate_interval([replace(c, frustration=1.0) for c in pop])
    assert res.frustration_drift > 0.0
    assert res.verdict in (DriftVerdict.DRIFTING, DriftVerdict.DETERIORATING)


def test_severity_tracks():
    mon, pop = _monitor()
    energies = []
    for frac in (0.0, 0.3, 0.6, 1.0):
        rng = random.Random(7)
        interval = [replace(c, patience=0.0) if rng.random() < frac else c for c in pop]
        energies.append(mon.evaluate_interval(interval).drift_energy)
    assert energies == sorted(energies), energies
    assert energies[0] < energies[-1]


def test_feed_corruption_routes_to_data_fault():
    mon, pop = _monitor()
    rng = random.Random(3)
    interval = [CallFault(c.call_id, "unreadable: x") if rng.random() < 0.5 else c for c in pop]
    res = mon.evaluate_interval(interval)
    assert res.verdict == DriftVerdict.DATA_FAULT
    assert res.fault_rate >= 0.3
    assert res.fault_reasons == {"unreadable": res.n_faults}


def test_individual_garbage_excluded_not_crashed():
    mon, pop = _monitor()
    interval = [CallFault(f"bad{i}", "emotion_out_of_range") for i in range(4)] + pop
    res = mon.evaluate_interval(interval)
    assert res.n_faults == 4 and res.n_calls == len(pop)
    assert res.verdict != DriftVerdict.DATA_FAULT


def test_empty_interval_is_fault():
    mon, _ = _monitor()
    assert mon.evaluate_interval([]).verdict == DriftVerdict.DATA_FAULT


def test_baseline_requires_calls():
    with pytest.raises(ValueError):
        CallerBaseline.from_signals([])
    with pytest.raises(ValueError):
        CallerBaseline.from_signals([CallFault("x", "unreadable")])


def test_top_contributors_surfaced():
    mon, pop = _monitor()
    interval = list(pop)
    for i in range(3):
        interval[i] = replace(interval[i], frustration=1.0, patience=0.0, friction_count=8)
    res = mon.evaluate_interval(interval)
    assert {cid for cid, _ in res.top_contributors} >= {"c0", "c1", "c2"}


# ---- added with the port: honesty about the inputs ---------------------------

def test_routing_honesty_ignores_calls_whose_route_was_only_estimated():
    """A route inferred from the caller's phone digit says nothing about where the caller went."""
    mon, pop = _monitor()
    interval = [replace(c, reached_person=False, route_verified=False) if c.governed else c for c in pop]
    res = mon.evaluate_interval(interval)
    assert res.routing_honesty_drift is None
    assert any("Routing honesty not judged" in a for a in res.assumptions)


def test_a_baseline_with_no_governed_calls_says_its_routing_rate_is_assumed():
    calm = [c for c in _stable_population() if not c.governed]
    base = CallerBaseline.from_signals(calm)
    assert base.governed_rate_assumed and base.governed_reached_person_rate == 1.0
    res = CallerDriftMonitor(base).evaluate_interval(
        calm + [_call(f"g{i}", friction=3, governed=True, person=False) for i in range(10)])
    assert res.routing_honesty_drift == 1.0
    assert any("assumption" in a for a in res.assumptions)


def test_reached_person_trusts_role_tags_before_names():
    assert reached_person(["root", "billing_queue", "agent_a"])
    assert not reached_person(["root", "billing_queue", "self_service"])
    assert reached_person(["root", "desk"], {"desk": "agent"})
    assert reached_person(["root", "supervisor"], {"supervisor": "escalation"})
    # a node tagged as a queue is not a person, even if its name says agent
    assert not reached_person(["root", "agent_a"], {"agent_a": "queue"})


# ---- the real input: Twilio records through the real IvrPack ----------------

@pytest.fixture(scope="module")
def harness():
    return IcebergProductionHarness(dict(NO_SERVICES), require_cassette_binding=False)


def _record(sid, waits, final="agent_a", role=None, status="completed"):
    events = [{"node": "intent_menu", "wait_seconds": 5, "source": "test_studio_flow"}]
    events += [{"node": "billing_queue", "wait_seconds": w, "source": "test_studio_flow", "role": "queue"}
               for w in waits]
    if final:
        stop = {"node": final, "wait_seconds": 1, "source": "test_studio_flow"}
        if role:
            stop["role"] = role
        events.append(stop)
    return {"sid": sid, "status": status, "duration": "200", "from": "+15550001", "to": "+15550002",
            "ivr_events": events}


def test_real_records_become_signals(harness):
    params = harness._params()
    long_wait = params.float_value("long_wait_threshold")
    trigger = params.int_value("governance_trigger")
    hot_waits = [long_wait + 5] * trigger
    obs = signals_from_records(harness.pack, [
        _record("CACALM", [5]),
        _record("CAHOT", hot_waits),
        _record("CATRAPPED", hot_waits, final="self_service"),
        _record("CADESK", [5], final="desk", role="agent"),
    ], params)
    calm, hot, trapped, desk = obs
    assert all(isinstance(o, CallSignals) for o in obs)
    assert all(o.route_verified for o in obs)
    assert not calm.governed and calm.reached_person and calm.friction_count == 0
    assert hot.governed and hot.reached_person and hot.friction_count >= trigger
    assert trapped.governed and not trapped.reached_person
    assert desk.reached_person
    assert hot.frustration > calm.frustration
    assert calm.reason == "BILLING"


def test_fallback_records_are_read_but_not_route_verified(harness):
    rec = {"sid": "CAFALLBACK", "status": "completed", "duration": "100", "from": "+15550003", "to": "+1"}
    (obs,) = signals_from_records(harness.pack, [rec], harness._params())
    assert isinstance(obs, CallSignals) and not obs.route_verified


def test_malformed_and_unparseable_records_are_faults(harness):
    bad_events = {"sid": "CABAD", "status": "completed", "duration": "100", "ivr_events": [{"node": "x"}]}
    no_sid = {"status": "completed", "duration": "100"}
    faults = signals_from_records(harness.pack, [bad_events, no_sid], harness._params())
    assert faults[0] == CallFault("CABAD", faults[0].reason) and faults[0].reason.startswith("unreadable")
    assert faults[1].call_id == "unknown" and faults[1].reason.startswith("not_assessed")


def test_the_adapter_reads_the_assessment_the_live_path_produces(harness):
    params = harness._params()
    assessment = harness.pack.assess(_record("CALIVE", [5]), params)
    obs = call_signals_from_assessment(assessment)
    assert isinstance(obs, CallSignals) and obs.call_id == "CALIVE"
    assert obs.governed == assessment.governance_required


def test_fake_containment_found_from_real_records(harness):
    """End to end on the real shape: a baseline where governed callers reach an agent, then an interval where
    they are left in self service."""
    params = harness._params()
    hot_waits = [params.float_value("long_wait_threshold") + 5] * params.int_value("governance_trigger")
    baseline_records = [_record(f"CAB{i}", hot_waits if i % 2 else [5]) for i in range(20)]
    later_records = [_record(f"CAL{i}", hot_waits, final="self_service") if i % 2 else _record(f"CAL{i}", [5])
                     for i in range(20)]
    base = CallerBaseline.from_signals(signals_from_records(harness.pack, baseline_records, params))
    assert not base.governed_rate_assumed and base.governed_reached_person_rate == 1.0
    res = CallerDriftMonitor(base).evaluate_interval(signals_from_records(harness.pack, later_records, params))
    assert res.verdict == DriftVerdict.DETERIORATING
    assert res.routing_honesty_drift == 1.0
    assert res.dominant_signal == "routing_honesty"
    assert res.verified_route_share == 1.0
