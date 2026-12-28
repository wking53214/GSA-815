# About this folder

This folder holds the Iceberg corrected IVR model. It is the work from a long design session (July to November 2026) that rebuilt Iceberg's simulation around how an IVR really works. Until now it existed only as zip files in a temporary chat workspace. It is stored here so it cannot be lost.

## What changed in the model

- **No queues.** An IVR has no queues, only direction. The call-flow graph has three kinds of node: a step (a menu or prompt), a resolution point (self-service answered the caller), and a handoff point (the door to the ACD opens). Iceberg's scope ends at the handoff.
- **Journeys are data.** Each intent declares its own path through the menus. Menu depth is a setting, so "balance five menus deep" and "balance at position 1" are two configurations of the same model.
- **Outcomes are structural.** A caller who reached a resolution or handoff point is a success. A caller who left before that is an abandonment. Frustration level never decides the outcome. It is recorded as a severity signal only.
- **Path congestion replaces queue stress.** Callers at the same menu at the same moment are grouped, and their distress is rolled up so one badly struggling caller stays visible among many calm ones.
- **Integration loop.** It steps many callers through the graph tick by tick, writes everything to a ledger, and can rebuild a whole run from that ledger alone.

## Proof it runs

On 2026-12-01, from this folder: 108 tests passed, 1 skipped (the skip is a GPU-only test). On 2026-12-07, from this folder at GSA-815 main 445a109 (iceberg/ unchanged since 17e2d95): 109 tests passed, 1 skipped, in a sandbox run on Python 3.13 with unpinned packages. Python 3.13, with `pytest`, `hypothesis`, `numpy`, `torch` and `pydantic` installed. Run it with `python -m pytest Tests` from inside this folder. Those counts are history: on 2026-12-28, at GSA-815 main fdf0314, the same command gave 103 passed, none skipped (Python 3.13, torch 2.16.0, no GPU). The steps from 109 to 103 are in `CHANGES.md` and the folder's README.

## How it sits in GSA-815

- **Separate on purpose.** Nothing in GSA-815 imports this folder, and this folder imports nothing from GSA-815. GSA-815 also has its own `Model/`, `Sim/` and `Latent/` folders. Those are older and are not replaced by this PR.
- **In CI's test run, as its own job.** GSA-815's CI runs this folder's tests in a separate job named `iceberg` (in `.github/workflows/tests.yml`): Python 3.12, `pip install -r requirements.txt` from this folder, then `python -m pytest Tests` from inside it. It starts no Postgres or Redis. The job fails if any test fails. It does not check the pass count.
- **Lint.** CI's lint check does cover this folder. `ruff.toml` here switches off nine style rules that the preserved code breaks. Its comment says why.

## Known gaps carried over

- `PEAK_WEIGHT = 0.6` and all distress weights are placeholders, not calibrated. A what-if test on made-up callers (2026-12-28, `Validation/whatif_weights.py`) shows which numbers move the ranking of stops; it does not calibrate any of them. Results: `docs/findings/2026-12-28_iceberg-weights-what-if_v1.md` at the repository root.
- `Aggregation/QueueStress.py`, `Domain/QueueState.py` and `Tests/test_queue_stress.py` were orphaned and were removed on 2026-12-28, by William N. King's decision that day. They contradicted the rule that an IVR has no queues. The run that day gave 103 passed, none skipped (112 before, less the 9 tests in the removed test file).
- `SDK/Models.py` still imports the deleted staffing engine and, since 2026-12-28, the removed `QueueState`. It is never imported by anything that runs.
- `API/server.py` still wraps a mock simulator.
- The governance specs in `Governance/` are design only, with no code.
- There is no telephony adapter and no real data pipeline, and the graph is synthetic.

## Two files left out on purpose

`Engines/staffing_rl.py` and `Tests/test_staffing_rl.py` were deleted in the session (staffing needs data from past the ACD door, which Iceberg can never see). The newest zip still contained them, so they were dropped here to match the recorded final state.
