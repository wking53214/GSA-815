"""The caller drift monitor on the live call path (`process_call` / `process_batch`).

1. It is read-only: the same records give the same per-call results with the monitor on, off, or failing.
2. End to end through the real entry points: a baseline is learned, an interval is scored, and the verdict
   reaches the `process_batch` summary and the Prometheus export, labelled advisory.
3. Its state is honest: learning progress is reported, a cassette swap restarts the baseline, unreadable
   calls count as faults.
4. Nothing outside the harness and the metrics export reads it.
"""
import ast
import os
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from caller_drift_monitor import CallFault  # noqa: E402
from cassette_loader import CassetteLoader  # noqa: E402
from production_harness import IcebergProductionHarness  # noqa: E402

NO_SERVICES = {"postgres_host": None, "claude_api_key": None, "twilio_account_sid": None}
SMALL = {"caller_drift_baseline_calls": 20, "caller_drift_interval_calls": 20}


def _harness(**cfg):
    return IcebergProductionHarness({**NO_SERVICES, **cfg}, require_cassette_binding=False)


def _record(sid, waits, final="agent_a", role=None):
    events = [{"node": "intent_menu", "wait_seconds": 5, "source": "test_studio_flow"}]
    events += [{"node": "billing_queue", "wait_seconds": w, "source": "test_studio_flow", "role": "queue"}
               for w in waits]
    if final:
        stop = {"node": final, "wait_seconds": 1, "source": "test_studio_flow"}
        if role:
            stop["role"] = role
        events.append(stop)
    return {"sid": sid, "status": "completed", "duration": "200", "from": "+15550001", "to": "+15550002",
            "ivr_events": events}


def _hot_waits(h):
    params = h._params()
    return [params.float_value("long_wait_threshold") + 5] * params.int_value("governance_trigger")


def _baseline_records(h, prefix="B", n=20):
    """Every other call is governed and reaches an agent."""
    hot = _hot_waits(h)
    return [_record(f"CA{prefix}{i}", hot if i % 2 else [5]) for i in range(n)]


def _trapped_records(h, prefix="T", n=20):
    """Every other call is governed and left in self service (fake containment)."""
    hot = _hot_waits(h)
    return [_record(f"CA{prefix}{i}", hot, final="self_service") if i % 2 else _record(f"CA{prefix}{i}", [5])
            for i in range(n)]


def _mixed_records(h):
    no_sid = {"status": "completed", "duration": "100"}  # the pack rejects it
    fallback = {"sid": "CAFB", "status": "completed", "duration": "100", "from": "+15550003", "to": "+1"}
    return _baseline_records(h, "M", 6) + _trapped_records(h, "N", 6) + [no_sid, fallback]


# ---- 1. read-only -------------------------------------------------------------------------------

def test_the_monitor_does_not_change_any_call_result():
    on, off = _harness(**SMALL), _harness(**SMALL, caller_drift_enabled=False)
    records = _mixed_records(on) + _baseline_records(on, "X", 20) + _trapped_records(on, "Y", 20)
    with_monitor = [on.process_call(r) for r in records]
    without = [off.process_call(r) for r in records]
    assert with_monitor == without
    assert on.caller_drift_status()["intervals_scored"] == 1


def test_a_failing_monitor_leaves_every_result_unchanged_and_is_counted():
    broken, off = _harness(**SMALL), _harness(**SMALL, caller_drift_enabled=False)

    def boom(_assessment):
        raise RuntimeError("monitor bug")

    broken.caller_drift.observe_assessment = boom
    records = _mixed_records(broken)
    assert [broken.process_call(r) for r in records] == [off.process_call(r) for r in records]
    assert broken.metrics.caller_drift_errors == len(records)
    assert f"iceberg_caller_drift_errors_total {len(records)}" in broken.export_metrics()


def test_a_monitor_that_fails_everywhere_breaks_no_entry_point():
    broken, off = _harness(**SMALL), _harness(**SMALL, caller_drift_enabled=False)

    def boom(*_args):
        raise RuntimeError("monitor bug")

    for name in ("observe", "observe_assessment", "status", "reset"):
        setattr(broken.caller_drift, name, boom)
    records = _mixed_records(broken)
    with_broken, without = broken.process_batch(records), off.process_batch(records)
    assert with_broken["results"] == without["results"]
    assert with_broken["caller_drift"] == {"advisory": True, "state": "error",
                                           "error": "status unavailable; see the log"}
    before = broken.metrics.caller_drift_errors
    assert before >= len(records)

    broken.swap_cassette(CassetteLoader().load_cassette("ivr"))  # reset and status both raise
    assert broken.metrics.caller_drift_errors > before

    text = broken.export_metrics()
    assert "iceberg_calls_total" in text
    assert f"iceberg_caller_drift_errors_total {broken.metrics.caller_drift_errors}" in text
    assert "iceberg_caller_drift_learning" not in text


def test_a_malformed_status_drops_only_the_drift_gauges():
    h = _harness(**SMALL)
    h.metrics.record_caller_drift({"state": "learning"})  # missing keys
    text = h.export_metrics()
    assert "iceberg_calls_total" in text and "iceberg_caller_drift_errors_total 0" in text
    assert "iceberg_caller_drift_learning" not in text


@pytest.mark.parametrize("bad", [
    {"caller_drift_thresholds": {"no_such_threshold": 1.0}},
    {"caller_drift_baseline_calls": 0},
    {"caller_drift_interval_calls": -5},
])
def test_unusable_settings_turn_the_monitor_off_and_the_harness_still_runs(bad):
    h, off = _harness(**bad), _harness(caller_drift_enabled=False)
    assert h.caller_drift is None and h.caller_drift_status() is None
    assert h.metrics.caller_drift_errors == 1
    records = _baseline_records(h, "B", 4)
    assert h.process_batch(records)["results"] == off.process_batch(records)["results"]
    assert "iceberg_caller_drift_errors_total 1" in h.export_metrics()


def test_a_disabled_monitor_outputs_nothing():
    h = _harness(caller_drift_enabled=False)
    summary = h.process_batch(_baseline_records(h))
    assert summary["caller_drift"] is None
    assert h.caller_drift_status() is None
    assert "caller_drift" not in h.export_metrics()


# ---- 2. end to end through the real entry points ------------------------------------------------

def test_baseline_then_a_scored_interval_reach_the_summary_and_the_metrics():
    h = _harness(**SMALL)

    half = h.process_batch(_baseline_records(h, "B", 10))["caller_drift"]
    assert half["advisory"] is True and "advisory" in half["note"]
    assert half["state"] == "learning"
    assert half["summary"] == "learning, 10 of 20 baseline calls (started by process start)"
    assert half["last_verdict"] is None
    assert "iceberg_caller_drift_learning 1" in h.export_metrics()

    learned = h.process_batch(_baseline_records(h, "C", 10))["caller_drift"]
    assert learned["state"] == "monitoring" and learned["baseline_calls_seen"] == 20
    assert learned["last_verdict"] is None and learned["intervals_scored"] == 0

    scored = h.process_batch(_trapped_records(h))["caller_drift"]
    assert scored["intervals_scored"] == 1
    assert scored["last_verdict"] == "DETERIORATING"
    assert scored["last_result"]["dominant_signal"] == "routing_honesty"
    assert scored["last_result"]["signals"]["routing_honesty"] == 1.0
    assert scored["summary"].startswith("monitoring, last interval DETERIORATING")

    text = h.export_metrics()
    assert "iceberg_caller_drift_learning 0" in text
    assert 'iceberg_caller_drift_verdict{verdict="DETERIORATING"} 1' in text
    assert 'iceberg_caller_drift_verdict{verdict="STABLE"} 0' in text
    assert 'iceberg_caller_drift_signal{signal="routing_honesty"} 1.0' in text
    assert "iceberg_caller_drift_intervals_scored 1" in text
    assert "Advisory" in text


def test_a_steady_population_is_scored_stable():
    h = _harness(**SMALL)
    h.process_batch(_baseline_records(h, "B"))
    assert h.process_batch(_baseline_records(h, "S"))["caller_drift"]["last_verdict"] == "STABLE"


# ---- 3. honest state ----------------------------------------------------------------------------

def test_a_cassette_swap_restarts_the_baseline():
    h = _harness(**SMALL)
    h.process_batch(_baseline_records(h, "B"))
    h.process_batch(_trapped_records(h))
    assert h.caller_drift_status()["intervals_scored"] == 1

    h.swap_cassette(CassetteLoader().load_cassette("ivr"))
    s = h.caller_drift_status()
    assert s["state"] == "learning" and s["baseline_started_by"] == "cassette swap"
    assert s["baseline_calls_seen"] == 0 and s["intervals_scored"] == 0 and s["last_verdict"] is None
    text = h.export_metrics()
    assert "iceberg_caller_drift_learning 1" in text
    assert "iceberg_caller_drift_verdict" not in text


def test_unreadable_and_rejected_calls_are_faults_not_calm_calls():
    h = _harness(caller_drift_baseline_calls=3, caller_drift_interval_calls=3)
    h.process_batch(_baseline_records(h, "B", 3))
    malformed = {"sid": "CABAD", "status": "completed", "duration": "100", "ivr_events": [{"node": "x"}]}
    with pytest.raises(ValueError):
        h.process_call(malformed)
    rejected = h.process_call({"status": "completed", "duration": "100"})
    assert "error" in rejected
    h.process_call(_record("CAOK", [5]))
    r = h.caller_drift_status()["last_result"]
    assert r["verdict"] == "DATA_FAULT"
    assert r["n_faults"] == 2 and r["fault_reasons"] == {"unreadable": 1, "not_assessed": 1}


def test_a_call_whose_assessment_was_seen_is_not_counted_again_as_a_fault():
    h = _harness(caller_drift_baseline_calls=50)
    seen = h._on_assessed

    def then_fail(assessment):
        seen(assessment)
        raise ValueError("a later failure in the same call")

    h._on_assessed = then_fail
    with pytest.raises(ValueError):
        h.process_call(_record("CAONCE", [5]))
    assert h.caller_drift_status()["baseline_calls_seen"] == 1
    assert not any(isinstance(o, CallFault) for o in h.caller_drift._learning)


# ---- 4. nothing reads it ------------------------------------------------------------------------

_ALLOWED = {"caller_drift_monitor.py", "production_harness.py", "metrics_prometheus.py"}
_NAMES = ("caller_drift", "callerdrift", "drift_verdict", "driftverdict", "livecallerdrift")


def _identifiers(path):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.module:
                yield node.module
            for a in node.names:
                yield a.name


def test_no_other_module_reads_the_drift_monitor():
    readers = set()
    for dirpath, dirnames, filenames in os.walk(REPO_ROOT):
        dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__", "Tests", "vendor", "venv", ".venv"}]
        for name in filenames:
            if not name.endswith(".py") or name in _ALLOWED:
                continue
            path = os.path.join(dirpath, name)
            try:
                idents = list(_identifiers(path))
            except (SyntaxError, UnicodeDecodeError):
                continue
            if any(any(n in i.lower() for n in _NAMES) for i in idents):
                readers.add(os.path.relpath(path, REPO_ROOT))
    assert not readers, f"only the harness and the metrics export may touch the advisory monitor: {readers}"
