"""What-if runner (2026-12-28). Called by whatif_weights.py, not on its own.

Runs made-up caller populations through the real IntegrationLoop, using the
copies of LatentPayload.py and PathCongestion.py found in VARIANT_DIR in place
of the ones in this folder, and prints one JSON list (one entry per population).

    python whatif_runner.py VARIANT_DIR POPULATIONS

Everything about the callers is invented and seeded, so two runs give the same
output. The stumbles and waits do not depend on any model number, so every
variant sees exactly the same callers.
"""
import json
import pathlib
import random
import sys

ICE = pathlib.Path(__file__).resolve().parent.parent
VAR = pathlib.Path(sys.argv[1]).resolve()
POPULATIONS = int(sys.argv[2])
for _sub in ("Loop", "Aggregation", "Engines", "SDK", "Model", "Sim", "Domain", "Latent"):
    sys.path.insert(0, str(ICE / _sub))
sys.path.insert(0, str(VAR))

# Imported first so the variant copies win over the ones IntegrationLoop and
# CallerState would otherwise find.
import LatentPayload as _lp
import PathCongestion as _pc

assert pathlib.Path(_lp.__file__).resolve().parent == VAR, "variant LatentPayload not in use"
assert pathlib.Path(_pc.__file__).resolve().parent == VAR, "variant PathCongestion not in use"

from CallerState import CallerState
from Build_Graph import GraphBuilder
from Telemetry import TelemetryKernel
from Simulator import Simulator
from rl_ppo import PPOEngine
from IntegrationLoop import IntegrationLoop

CALLERS_PER_INTENT = 40


def made_up_graph():
    """Six invented journeys, 15 intent steps plus the shared intent menu."""
    b = GraphBuilder()
    b.self_service("balance", ["auth", "menu_1", "menu_2", "menu_3"], "delivery")
    b.self_service("payment", ["auth", "amount", "confirm"], "receipt")
    b.self_service("status", ["auth", "lookup"], "readout")
    b.handoff("billing", ["auth", "reason"])
    b.handoff("tech", ["auth", "device", "symptom"])
    b.handoff("cancel", ["auth"])
    return b.build()


def one_population(seed):
    rng = random.Random(seed)
    g = made_up_graph()
    # Invented trouble profile per stop: chance of a stumble, chance of running
    # long, intended seconds.
    profile = {n: (rng.uniform(0.05, 0.45), rng.uniform(0.05, 0.50), rng.uniform(10, 40))
               for n in sorted(g.nodes)}
    population, stimuli = [], {}
    for intent in sorted(g.journeys):
        path = g.journeys[intent]
        for k in range(CALLERS_PER_INTENT):
            cid = f"{intent}-{k:02d}"
            c = CallerState.new(cid, intent=intent)
            # Callers differ: each one's patience and escalation rate is the
            # model's starting value times an invented factor.
            c.latent.patience = min(0.95, c.latent.patience * rng.uniform(0.6, 1.4))
            c.latent.escalation_rate = c.latent.escalation_rate * rng.uniform(0.6, 1.4)
            population.append(c)
            for t in range(len(path) - 1):
                arrive = path[t + 1]
                last = t == len(path) - 2
                stumble_p, long_p, intended = profile[arrive]
                if last:
                    stumble_p, long_p = 0.05, 0.05
                r = rng.random()
                event = 2 if r < stumble_p * 0.2 else (1 if r < stumble_p else 0)
                ran_long = rng.random() < long_p
                clean = event == 0 and not ran_long
                resolved = bool(clean and (rng.random() < 0.3
                                           or (last and g.kind_of(arrive) == "resolution")))
                stimuli[(t, cid)] = {"friction_event": event, "expected_wait": intended,
                                     "actual_wait": intended * (1.5 if ran_long else 0.8),
                                     "resolved": resolved}
    telemetry = TelemetryKernel()
    simulator = Simulator(graph=g, telemetry=telemetry, max_steps=815)
    engine = PPOEngine(lr=0.0003, gamma=0.99, eps_clip=0.2)
    IntegrationLoop(simulator=simulator, engine=engine, telemetry=telemetry,
                    stimuli=stimuli).run(population)
    seen, peaks, outcomes = {}, [], {}
    for e in telemetry.ledger:
        if e["type"] == "tick_summary":
            for node, v in e["payload"]["queue_loads"].items():
                seen.setdefault(node, []).append(v["load"])
        elif e["type"] == "termination":
            peaks.append(e["payload"]["peak_frustration"])
            o = str(e["payload"].get("outcome"))
            outcomes[o] = outcomes.get(o, 0) + 1
    return {"loads": {n: sum(v) / len(v) for n, v in sorted(seen.items())},
            "mean_peak": sum(peaks) / len(peaks), "outcomes": outcomes,
            "callers": len(population)}


if __name__ == "__main__":
    print(json.dumps([one_population(1000 + s) for s in range(POPULATIONS)]))
