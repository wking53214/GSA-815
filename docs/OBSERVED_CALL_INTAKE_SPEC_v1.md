# Observed-call intake for Iceberg: design draft (v1, 2026-12-26)

Status: design only. No code exists for anything described here, and this file changes no code. It is a draft to build against later, written in a working session of William N. King with Claude.

Each line is tagged: his ruling (decided by William N. King in the session), inspected (read in the repository at commit 48edc6b, not run), or proposal (suggested here, not decided).

Related note: `docs/findings/2026-12-26_friction-model-map_v1.md` (the map of where the friction model lives).

## Purpose

Let the model in `iceberg/` watch real calls, in watch-only mode. Nothing it produces would feed routing, governance or the ledger. (proposal)

## Where things stand

- `twilio_log_ingestion.py` accepts real step-by-step events for a call under the key `ivr_events`. Each event carries a stop name, the seconds spent there, a source label, and an optional role. A path built from such events is stamped VERIFIED; a guessed path is stamped ESTIMATED. (inspected)
- The model in `iceberg/` reads four inputs at each caller step: a stumble count, the real wait, the expected wait, and a resolved flag (`iceberg/Domain/CallerState.py`). (inspected)
- Inside `iceberg/`, the only files outside the tests that set those four inputs are the two stress-test scripts in `iceberg/Validation/`. The simulator and the loop never set them. (inspected)
- The simulator in `iceberg/Sim/Simulator.py` walks a caller along a path declared for the caller's intent. It has no way in for a path that was observed. It also refuses any step after a caller reaches a resolution or handoff point. (inspected)
- The only data file in the repository is `data/synthetic_ivr_caller_population_10000.csv`, which is made-up callers. There is no real call file. (inspected)

## The gap, field by field

| Iceberg needs, per caller step | The reader supplies today | Gap |
|---|---|---|
| Stop name | Yes | None |
| Real wait at the stop | Yes, in seconds | None |
| Expected wait at the stop | No | Needs a source (ruling 2) |
| Stumbles at the stop | Only a total per call, worked out from call length and repeat queue visits | Needs errors per stop (ruling 1) |
| Stop type | Queue, agent or escalation | Different vocabulary (see below) |
| The caller's intent | No | Needs the menu choice or spoken intent captured |

All rows: inspected.

## Rulings

1. **What counts as a stumble.** A no-answer, a not-understood, a repeat, or a misroute, counted at the step where it happens. (his ruling, 2026-12-26)
2. **Where the expected wait comes from.** The client's intended length for the step where the client can supply one. Otherwise the typical time for that step in the call file. (his ruling, 2026-12-26)

Working definitions under those rulings (all proposal):

- No-answer: the phone system logged that the caller gave no input at the stop.
- Not-understood: the phone system logged input it could not match at the stop.
- Repeat: the caller arrives at a stop already visited in the same call.
- Misroute: the caller arrives at a stop that is not on the declared path for the caller's intent. This one needs the intent and the menu tree.
- Typical time: the middle value (median) of the time spent at that stop across the calls in the file, so a few very long calls do not drag it.
- Every expected wait carries a stamp saying which yardstick it came from, "stated by client" or "typical from file", in the same spirit as the reader's VERIFIED and ESTIMATED stamps.

One behavior to keep in mind (inspected): the model adds one more stumble by itself whenever the real wait at a step is longer than the expected wait. So ruling 2 also decides how often that extra stumble fires.

## Stop types

The reader's roles are queue, agent and escalation. The call-flow map in `iceberg/` has three kinds of stop: step, resolution and handoff, and no queue stops. `iceberg/ARCHIVE_NOTE.md` records the rule that an IVR has no queues and that scope ends at the handoff. (inspected)

Applying that recorded rule (proposal):

| The reader says | Iceberg would treat it as |
|---|---|
| No role | A step |
| Queue | Handoff: the door opens and the observed path ends there |
| Escalation | Handoff |
| Agent | Past the door: dropped |
| Nothing | Resolution has no matching role today |

The last row is the most important gap. With no "self-service completed" mark in the data, a caller who got an answer and hung up reads the same as a caller who gave up. (inspected for the missing role; the consequence follows from the outcome rule in `iceberg/Sim/Simulator.py`)

## What a real call file must contain

Per call:

- An anonymous call id.
- The start time.
- How the call ended: the caller hung up, the call was handed to a person, or the caller finished in self-service.
- The caller's declared intent, where the system captured one.

Per stop, in order:

- The stop name.
- The seconds spent there.
- The stop type: a menu or prompt step, self-service completed, or handed off.
- The errors logged at that stop: no-answer, not-understood.
- The name of the system the record came from.

Once, for the whole file:

- The menu tree, so each intent's path can be declared.
- The intended length of each step, where the client has one.

Not needed, and better left out: phone numbers, caller identity, and anything after the handoff (queue time, talk time, staffing figures).

All of this section: proposal, built from the two rulings.

## What would have to be built

Nothing below exists. (inspected) Nothing below is approved. (proposal)

- A small player that replays one observed call step by step: it sets the four inputs for the step, adds the observed stop to the caller's path, runs the model, and records the outcome at the end.
- A translation from the reader's roles to the three stop kinds, per the table above.
- A way to carry errors per stop and a "self-service completed" mark. Today's event shape has neither.
- Only paths stamped VERIFIED would be replayed. Guessed paths would be left out.

## Open points

- Where the player would live: inside `iceberg/`, which today imports nothing from the rest of the repository, or outside it.
- Whether the reader's event shape gains the new fields, or `iceberg/` gets an intake of its own.
- When the resolved flag is set during replay. Suggested: on the step that arrives at a resolution or handoff point.
- A comment in `iceberg/Domain/CallerState.py` describes the wait inputs as already scaled, while the model's own notes say they arrive in seconds and are scaled against 300 seconds. The replay would pass seconds. (inspected for the two comments; the choice is a proposal)
- No real call file exists yet, so nothing here has been tried on real data.
