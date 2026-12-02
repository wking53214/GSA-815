# Row Count: 130

"""
test_integration_loop.py
-------------------------

Tier 3.5: the continuous loop that ties Simulator + QueueStress + PPOEngine +
TelemetryKernel into one deterministic, replay-safe run. Designed by Fable via
a scoped red/blue prompt, then re-verified against the REAL LatentPayload
(Fable ran latent=None, so its peak_frustration numbers were 0.0 -- these
tests exercise the full friction engine).
"""
import sys, pathlib
from collections import Counter

_ROOT = pathlib.Path(__file__).parent.parent
for _sub in ("Latent", "Domain", "Sim", "Model", "SDK", "Engines", "Aggregation", "Loop"):
    sys.path.insert(0, str(_ROOT / _sub))

from CallerState import CallerState
from Build_Graph import build_graph
from Telemetry import TelemetryKernel
from Simulator import Simulator
from rl_ppo import PPOEngine
from IntegrationLoop import IntegrationLoop


def _pop():
    return [CallerState.new(cid, intent=i) for cid, i in
            [("B1", "billing"), ("B2", "billing"), ("B3", "billing"), ("T1", "tech"), ("T2", "tech")]]


def _run(hangups=None):
    tel = TelemetryKernel()
    sim = Simulator(graph=build_graph(), telemetry=tel, max_steps=815)
    engine = PPOEngine(lr=0.0003, gamma=0.99, eps_clip=0.2)
    stimuli = {(0, "B1"): {"frustration": 0.9, "friction_event": 1, "actual_wait": 300.0, "expected_wait": 30.0}}
    loop = IntegrationLoop(simulator=sim, engine=engine, telemetry=tel,
                           stimuli=stimuli, hangups=hangups or set())
    return tel, loop.run(_pop())


def test_run_terminates_and_every_caller_terminates_exactly_once():
    tel, result = _run()
    assert result["ticks"] < 815, "run must terminate, not spin"
    tc = Counter(e["payload"]["caller_id"] for e in tel.ledger if e["type"] == "termination")
    assert dict(tc) == {"B1": 1, "B2": 1, "B3": 1, "T1": 1, "T2": 1}, "each caller terminates exactly once, no double/missed"


def test_no_step_appears_twice_for_a_caller_in_one_tick():
    tel, _ = _run()
    # ledger is append-only with monotonic timestamps; count step events per caller and confirm
    # no caller is stepped more than once between consecutive tick_summary markers
    steps_between_ticks = []
    bucket = Counter()
    for e in tel.ledger:
        if e["type"] == "step":
            bucket[e["payload"]["caller_id"]] += 1
        elif e["type"] == "tick_summary":
            steps_between_ticks.append(dict(bucket))
            bucket = Counter()
    for tickmap in steps_between_ticks:
        assert all(v == 1 for v in tickmap.values()), f"a caller was stepped more than once in a tick: {tickmap}"


def test_distressed_queue_dominates_triage():
    """Node names changed with the corrected graph: billing/tech's single step
    is now 'billing::auth'/'tech::auth' (no queue-dwelling nodes exist)."""
    tel, _ = _run()
    seen = False
    for e in tel.ledger:
        if e["type"] == "tick_summary" and e["payload"]["queue_loads"]:
            loads = e["payload"]["queue_loads"]
            if "billing::auth" in loads and "tech::auth" in loads:
                assert loads["billing::auth"]["load"] > loads["tech::auth"]["load"], "distressed billing must outrank calm tech"
                assert e["payload"]["triage"]["billing::auth"] > e["payload"]["triage"]["tech::auth"]
                seen = True
    assert seen, "expected at least one tick with both step-nodes active"


def test_peak_frustration_is_real_not_zero():
    """The exact thing Fable could NOT test (it ran latent=None). B1's peak must be nonzero."""
    tel, _ = _run()
    b1 = next(e["payload"] for e in tel.ledger if e["type"] == "termination" and e["payload"]["caller_id"] == "B1")
    assert b1["peak_frustration"] > 0.0, "real LatentPayload must produce a nonzero peak for the distressed caller"


def test_determinism_bit_identical_ledger():
    r1_tel, r1 = _run()
    r2_tel, r2 = _run()
    assert r1["ledger_hash"] == r2["ledger_hash"], "identical population must produce a bit-identical ledger"


def test_replay_from_ledger_alone_reconstructs_the_run():
    tel, r1 = _run()
    loop_start = next(e for e in tel.ledger if e["type"] == "loop_start")["payload"]
    cfg = loop_start["config"]
    replay_stimuli = {(t, cid): fields for t, cid, fields in loop_start["stimuli"]}

    tel_r = TelemetryKernel()
    sim_r = Simulator(graph=build_graph(), telemetry=tel_r, max_steps=815)
    engine_r = PPOEngine(**cfg["engine"])
    loop_r = IntegrationLoop(simulator=sim_r, engine=engine_r, telemetry=tel_r,
                             max_ticks=cfg["max_ticks"], stimuli=replay_stimuli)
    r2 = loop_r.run(_pop())
    assert r1["ledger_hash"] == r2["ledger_hash"], "run must reconstruct bit-identically from the ledger alone"


def test_abandonment_recorded_not_judged():
    """Correction 4: classification is structural (outcome), not a
    reached_agent string check. B1's route on the corrected (shallower)
    graph: tick0 root->intent_menu, tick1 intent_menu->billing::auth,
    tick2 HANGUP (no step) -- route is [root, intent_menu, billing::auth]."""
    tel, _ = _run(hangups={(2, "B1")})
    b1 = next(e["payload"] for e in tel.ledger if e["type"] == "termination" and e["payload"]["caller_id"] == "B1")
    assert b1["outcome"] == "abandonment", "B1 hung up before reaching a marker"
    assert b1["route_length"] == 3, "B1 stopped at billing::auth (root->intent_menu->billing::auth)"


def test_split_ledger_is_rejected():
    """R-2: loop telemetry and simulator.telemetry must be the same object."""
    tel_a = TelemetryKernel()
    tel_b = TelemetryKernel()
    sim = Simulator(graph=build_graph(), telemetry=tel_a, max_steps=815)
    engine = PPOEngine(lr=0.0003, gamma=0.99, eps_clip=0.2)
    try:
        IntegrationLoop(simulator=sim, engine=engine, telemetry=tel_b)
        assert False, "should have rejected a split ledger"
    except ValueError:
        pass


def test_duplicate_caller_ids_rejected():
    """R-4: duplicate ids would silently drop a caller with no termination event."""
    tel = TelemetryKernel()
    sim = Simulator(graph=build_graph(), telemetry=tel, max_steps=815)
    engine = PPOEngine(lr=0.0003, gamma=0.99, eps_clip=0.2)
    loop = IntegrationLoop(simulator=sim, engine=engine, telemetry=tel)
    dupes = [CallerState.new("X", intent="billing"), CallerState.new("X", intent="tech")]
    try:
        loop.run(dupes)
        assert False, "should have rejected duplicate caller_ids"
    except ValueError:
        pass
