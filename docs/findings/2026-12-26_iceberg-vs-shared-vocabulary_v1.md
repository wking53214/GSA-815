# Iceberg and the shared vocabulary, side by side, 2026-12-26 (v1)

Facts only. Each fact is tagged: inspected (read, not run), his statement (said or chosen by William N. King), or note only. Source: a working session of William N. King with Claude. Nothing here is a plan or a recommendation. This note changes no code.

Scope: the shapes the `iceberg/` folder defines for itself, compared with the shapes in the shared CNS package that the rest of GSA-815 uses. GSA-815 commit inspected: 8fff37e. CNS inspected at the release GSA-815 pins, v4.5.1 (37e336a). The three CNS files read here (`cns/caller.py`, `cns/perception.py`, `cns/governance.py`) are identical at v4.5.1 and at CNS main 198f03d. (inspected)

## Who uses what

- Outside `iceberg/`, three files import the shared shapes: `Domain/CallerState.py`, `observe_perceive_core.py` and `gsa-governance-core/GSA_Governance_Operating_Core_Enterprise.py`. The root `requirements.txt` pins CNS at v4.5.1. (inspected)
- Inside `iceberg/`, no file imports CNS, and `iceberg/requirements.txt` does not list it. (inspected)

## Side by side

| Thing | Shared vocabulary (CNS v4.5.1) | `iceberg/` |
|---|---|---|
| Caller record | `CallerState`: caller id, intent, emotion, posterior, per-step numbers, latent model, next stop (7 fields) | Its own `CallerState`: the same 7 fields, plus the full path the caller took |
| Per-step numbers | `DynamicState`: felt wait, frustration (2 fields) | Its own `DynamicState`: those 2, plus stumble count, real wait, expected wait, resolved flag (6 fields) |
| Call outcome | `CallOutcome`: resolved, abandoned, escalated, in progress | Success or abandonment, with a path of self-service or handoff, worked out from the route |
| Stumble record | `FrictionEvent`: stop, type, severity, time | None. Only a count per step |
| Emotion | `EmotionalState`: frustration, patience, trust, as numbers | The model carries frustration, patience and trust as numbers. A separate list of four labels exists in `iceberg/Domain/Emotion.py` |
| Intent list | `IntentCategory`: status, payment, documents, escalation, hardship (5) | `iceberg/Domain/Intent.py`: billing, tech support, cancel, upgrade, complaint, sales, general, other (8). The call-flow map uses intent names as plain text |
| Queues | `QueueType` with three kinds, and `RoutingDecision`, which names a queue | No queue stops. `iceberg/ARCHIVE_NOTE.md` records the rule that an IVR has no queues |

All rows: inspected.

## What the comparison shows

- The caller record in `iceberg/` holds every field of the shared one and adds one. The per-step numbers in `iceberg/` hold both shared fields and add four. (inspected)
- The two outcome vocabularies do not use the same words. The shared one has "escalated" as its own outcome. `iceberg/` records a handoff as a success, with the path marked "handoff". (inspected)
- The shared vocabulary has a record for one stumble at one stop, with a type. `iceberg/` has no such record. `docs/OBSERVED_CALL_INTAKE_SPEC_v1.md` lists "a way to carry errors per stop" as something not yet built and names no shape for it. (inspected)
- The intent list and the emotion labels in `iceberg/Domain/` are used, outside the tests, only by `iceberg/SDK/Models.py`. `iceberg/ARCHIVE_NOTE.md` says that file is never imported by anything that runs. (inspected)
- The shared vocabulary still has queue kinds. `iceberg/Domain/QueueState.py` also still exists; it is one of the orphaned files listed in `iceberg/ARCHIVE_NOTE.md`. (inspected)

## Limits

- Everything here was read, not run.
- Only the three CNS files named above were compared. Other parts of CNS were not read.
- No other repository that uses these shared shapes was read.

## Decisions

- William N. King chose to have these differences written down, as a docs-only change. (his statement, 2026-12-26)
- No decision is recorded here on whether `iceberg/` should use the shared shapes, or whether the shared shapes should change. (note only)
