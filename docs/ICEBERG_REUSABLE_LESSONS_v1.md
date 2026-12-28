# Lessons from Iceberg that apply beyond it (v1)

Date: 2026-12-28. Source: a working session of William N. King with Claude.

What this is: a one-page collection of lessons that the `iceberg/` folder already states in its own files, put in plain words in one place. It adds no new rule. Each lesson names where it is stated and how far it is enforced. GSA-815 main inspected: `5d78f0c`.

How to read "Enforced":

- **In code and tests** means the rule is built, and a test in `iceberg/Tests` covers it. That suite was run on 2026-12-28: 103 passed, none skipped. (executed)
- **In code** means the rule is built; no test for it was looked for. (inspected)
- **Design only** means the rule is written in a spec and nothing enforces it. (inspected)

## About the model

| # | Lesson | The failure it prevents | Where it is stated | Enforced |
|---|---|---|---|---|
| 1 | Model only what you can see. Iceberg stops at the handoff to the agent system, and has no queues, because an IVR has none. | A model that guesses at what happens past the door, and reports the guess as a result. | `iceberg/ARCHIVE_NOTE.md` ("No queues") | In code: the call-flow map rejects any stop that is not a step, a resolution or a handoff. |
| 2 | Remove what needs data you can never get. Staffing was deleted because it needs figures from past the handoff. | A feature that looks finished and can never be fed. | `iceberg/ARCHIVE_NOTE.md` ("Two files left out on purpose") | In code: the files are gone. |
| 3 | Decide the outcome from what happened, not from a score. A caller who reached a resolution or a handoff succeeded; one who left before that abandoned. Frustration never decides it. | A threshold someone can tune until the outcome numbers look better. | `iceberg/ARCHIVE_NOTE.md` ("Outcomes are structural"), `iceberg/Sim/Simulator.py` | In code and tests |
| 4 | Keep the worst moment, not the last one. Frustration can settle before a caller hangs up, so the worst point is recorded and never lowered. | A caller who spiked and then quit looks calm in the record. | `iceberg/Latent/LatentPayload.py` (note on the worst-moment score) | In code and tests |
| 5 | A step where nothing went wrong changes nothing. Feelings move on a stumble or a resolution, not on a clock. | Every long call ends up looking equally bad, whatever happened in it. | `iceberg/Latent/LatentPayload.py` (notes on the update step) | In code |
| 6 | A trouble score says where to look, not what is to blame. Distress travels with the caller and shows up where the caller is now, which can be one step after the cause. | Blaming the menu where the caller happened to be standing. | `iceberg/Aggregation/PathCongestion.py` (opening note) | Design only: a statement about how to read the score. |
| 7 | Make the path a setting, not code. Each intent declares its own route, so a menu five levels deep and the same menu at the top are two settings of one model. | Rewriting the model to try a different menu order. | `iceberg/ARCHIVE_NOTE.md` ("Journeys are data") | In code |
| 8 | Record enough to rebuild the run. Every step goes to one ledger, and a whole run can be rebuilt from that ledger alone. | A result nobody can re-check. | `iceberg/ARCHIVE_NOTE.md` ("Integration loop") | In code and tests |

## About targets and recommendations

All four are from the two governance specs. `iceberg/ARCHIVE_NOTE.md` records those specs as design only, with no code.

| # | Lesson | The failure it prevents | Where it is stated |
|---|---|---|---|
| 9 | Never let the goal be "the caller stayed on the line". The goal is less friction. A caller who abandons counts as the worst case, not as a missing data point. | A system that improves its number by making more callers give up. | `iceberg/Governance/TARGET_MANIFEST_SPEC.md`, section 6 |
| 10 | Keep three jobs apart: the business sets the target, the engine pursues it, and something else checks whether the pursuit was honest. | The referee is also a player. | `iceberg/Governance/TARGET_MANIFEST_SPEC.md`, section 0 |
| 11 | Lock the measurement before anyone discusses the target. Mark every number as measured or as reconstructed from old records. | A report that becomes a case built for a number already picked; an estimate passed off as a measurement. | `iceberg/Governance/TARGET_MANIFEST_SPEC.md`, sections 1 and 2 |
| 12 | Report a real problem even when nothing can be done about it yet. Recommend only a change the client's platform really lets them make. | Staying silent about a real finding, or promising a fix the client cannot carry out. | `iceberg/Governance/LEVER_REGISTRY_SPEC.md`, section 4 |

## About the work itself

| # | Lesson | The failure it prevents | Where it is stated | Enforced |
|---|---|---|---|---|
| 13 | A skipped test fails the run. State the gap as a check that will fail on the day the gap closes. | A test that quietly stops running while the count still looks fine. | `iceberg/Tests/conftest.py` | In code and tests |
| 14 | Describe only what is built. Give each part its own status line in place of prose claims. | A readme that lists features that were never built. | `iceberg/README.md` (opening note), `iceberg/SCORECARD.md` | Design only: a writing rule. |

## Limits

- These are lessons the files state. Whether each one holds for other repositories was not checked, and no other repository was read for this page.
- "In code" rows were read, not separately tested.
- The wording here is a plain-words summary. Where it and a source file differ, the source file is the record.
- Lessons 9 to 12 describe a design that has no code.

## Decisions

- William N. King chose to have these lessons collected on one page, as a docs-only change. (his statement, 2026-12-28)
- No decision is recorded here to apply any lesson to another repository. (note only)
