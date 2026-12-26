# Friction model map, 2026-12-26 (v1)

Facts only. Each fact is tagged: run (executed on 2026-12-26 in a sandbox copy of this repository), inspected (read, not run), his statement (said or chosen by William N. King), or note only. Source: a working session of William N. King with Claude. Nothing here is a plan or a recommendation. This note changes no code.

Scope: every place in GSA-815 that holds a version of the caller-friction model. Commit inspected: debcadf.

## The five places

| Label | File | What it is | What uses it | Tests |
|---|---|---|---|---|
| A | `iceberg/Latent/LatentPayload.py` | Event-driven model. Frustration, trust, memory and felt wait move only on a stumble or a resolution. Keeps a worst-moment score. | The iceberg folder's simulator, loop, congestion roll-up and learning engines. | 25 test functions across the four `iceberg/Tests/test_latent*.py` files, 3 of them randomized. |
| B | `Latent/ivr_friction_engine.py` | Copy of the same model, ported from the ICEBURG repository on 2026-10-10. Marked "candidate, not wired in". | Only its own test file. | 24 test functions in `Tests/test_ivr_friction_engine.py`. |
| C | `Latent/ivr_perceived_wait_model.py` | An earlier copy of the same idea. Its own notes mark it superseded on 2026-10-10. | B and B's test file import its data shape. Nothing imports its model. | None of its own. |
| D | `Latent/LatentPayload.py` | Older flat model: four numbers nudged every step, with no events, no relief and no worst-moment score. | `Sim/Simulator.py` looks for it. | No test names it. The test setup file lists its path. |
| E | `ivr_friction.py` | The live rule: a wait longer than a limit counts as one friction event. The limit comes from the cassette. | `ivr_pack.py`, on the live call path. | No file in `Tests/` names the rule directly. |

All rows: inspected.

## What reading showed

- The live call path (`production_harness.py`, `ivr_pack.py`, `api_server_resilient.py`) names none of A, B, C or D. (inspected)
- `Sim/Simulator.py` looks up D and the caller's step data under two labels, `latent_payload` and `dynamic_state`. No file outside `Latent/` sets either label. (inspected; `Sim/Simulator.py` was not run, and the `vendor/` submodule was not loaded)
- The only reference to `Sim/Simulator.py` found outside its own folder and the notes is the path table in `Tests/conftest.py`. (inspected)
- A note inside C calls D "working, wired-in". The two facts above did not find that wiring. (inspected)
- A's own note, dated 2026-07-02, says its worst-moment score is left without an upper limit on purpose, so that a very bad call and a bad call do not read the same. (inspected)
- B holds its worst-moment score to a top of 1.0. B's list of differences from its ICEBURG source does not mention this. When the limit was added is not known here: ICEBURG is private and was not read. (inspected)
- There are two call-flow maps. `Model/Build_Graph.py` has queue stops and agent stops. `iceberg/Model/Build_Graph.py` has steps, resolution points and handoff points, and no queue stops. (inspected)

## What running showed

Method: four scripted calls were fed to A, B, C and D with the same inputs. Each step gives a stumble count, the real wait in seconds, the expected wait in seconds, and whether the caller was resolved.

- Calm: three steps of a 10 second wait against 30 expected, no stumbles, resolved on the last step.
- Bumpy: a stumble; then a 40 second wait against 30 expected; then a quiet step; then a stumble and a resolution in the same step.
- Rough: six steps, each with a stumble and a 90 second wait against 30 expected; then a quiet step; then a resolution.
- Rough, hang-up: the same six steps, then the caller leaves.

A, B and C started from the same trust (0.5) and volatility (0.3). D has no events of its own, so it was fed A's frustration and felt wait step by step, starting from trust 0.5.

| Call | Model | End frustration | Worst moment | Trust | Memory | Felt wait |
|---|---|---|---|---|---|---|
| Calm | A | 0.000 | 0.000 | 0.510 | 0.000 | 0.033 |
| Calm | B | 0.000 | 0.000 | 0.510 | 0.000 | 0.033 |
| Calm | C | 0.000 | none | 0.550 | 0.000 | 1.000 |
| Calm | D | none | none | 0.500 | 0.000 | none |
| Bumpy | A | 0.050 | 0.150 | 0.499 | 0.060 | 0.034 |
| Bumpy | B | 0.050 | 0.150 | 0.499 | 0.060 | 0.034 |
| Bumpy | C | 0.150 | none | 0.498 | 0.060 | 1.000 |
| Bumpy | D | none | none | 0.498 | 0.005 | none |
| Rough | A | 0.950 | 1.050 | 0.485 | 0.420 | 0.049 |
| Rough | B | 0.950 | 1.000 | 0.485 | 0.420 | 0.049 |
| Rough | C | 0.950 | none | 0.525 | 0.420 | 1.000 |
| Rough | D | none | none | 0.452 | 0.096 | none |
| Rough, hang-up | A | 1.050 | 1.050 | 0.472 | 0.420 | 0.457 |
| Rough, hang-up | B | 1.050 | 1.000 | 0.472 | 0.420 | 0.457 |
| Rough, hang-up | C | 1.050 | none | 0.472 | 0.420 | 1.000 |
| Rough, hang-up | D | none | none | 0.472 | 0.056 | none |

"none" means the model has no such number.

- A and B gave the same end frustration, trust, memory, felt wait, volatility and stumble count in all four calls, to twelve decimal places. (run)
- A and B differed on one number only, the worst-moment score, and only in the two rough calls: A read 1.050, B read 1.000. (run)
- C's felt wait read 1.000 in all four calls, including the calm call's 10 second waits. (run)
- In the bumpy call's last step (a stumble and a resolution together), C ended at frustration 0.150 where A and B ended at 0.050. C applies either the stumble or the relief on one step, never both. (run, and inspected)
- D, started from its own defaults, ended with trust 0.000 in all four calls. It starts at 0.0 and its rule only lowers trust. (run)
- The iceberg folder's own tests, run from inside `iceberg/`: 112 passed, none skipped (Python 3.13, torch 2.16.0, no GPU, 2026-12-25). (run)

## Limits

- Four scripted calls are a spot check. They do not show that A and B agree on every possible call.
- `Sim/Simulator.py` and the live call path were read, not run.
- The ICEBURG and Graveyard repositories are private and were not read.
- The script used for the run is not stored in this repository. The inputs above are enough to repeat it.

## Decisions

- William N. King chose to have this map written down first, as a docs-only change with no code touched. (his statement, 2026-12-26)
- No decision is recorded here on keeping, removing or merging any of A to E, or on whether the live call path should use A. (note only)
