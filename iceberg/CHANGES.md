# Iceberg Session Changes — 2026-07-01

All files here were changed or created in one working session. Every claim below
is verifiable by running `pytest` on the Tests directory. Nothing is asserted as
"done" that wasn't watched running.

## How to verify
Drop these files back into their matching paths in the Iceberg tree, then:
```
python3 -m pytest Tests/ -q --continue-on-collection-errors
```
Expected: 92 passed, 1 failed (documented contradiction in
`test_cluster_simulator_integration`, see Round 3 below), 1 skipped (no GPU
hardware). Requires: pytest, hypothesis, numpy, pydantic.

---

## Latent/LatentPayload.py — the friction engine (heavily reworked)

**Before:** `update_after_step()` applied flat per-step drift
(`frustration += escalation_rate * (1 - patience)`) every step regardless of
what happened. `perceived_wait` was read by three RL engines and written
nowhere (permanent 0.0). `menu_compliance` / `navigation_depth_prior` were
declared and never used.

**After:** event-driven friction causality. Changes, each verified:
- Friction now accrues only on real adverse events (misroute, wait-overrun),
  with convex accrual past a tolerance threshold.
- `perceived_wait` is now written; frustration distorts perceived wait
  (a frustrated caller experiences the same clock time as longer).
- Relief on resolution is bounded to `trust_baseline + overshoot_cap`, NOT an
  unbounded climb toward 1.0. (Closed an exploit where stacking trivial
  resolved steps pumped trust to 0.93, above a zero-friction caller's 0.5.)
- Friction and resolution can both apply in the same step (was mutually
  exclusive; relief used to be silently dropped on a stumble-and-recover step).
- Same-step relief cannot net trust higher than a clean quiet step (closed a
  secondary exploit where a misroute-then-resolve beat running clean).
- `friction_count` decays under sustained relief instead of ratcheting forever.
- Wait values documented as seconds, normalized against an explicit reference
  constant instead of assumed pre-normalized.
- `content_hash()` added alongside `structural_hash()`: distinguishes "a step
  elapsed" from "meaningful state changed."
- Negative/garbage input guard on friction accrual.
- `reset_for_new_call()` added (call-boundary re-anchor) — BUILT AND TESTED BUT
  NOT WIRED. Nothing calls it yet; the simulator has no call-boundary concept.
- Every tunable constant is explicitly commented as NOT validated against real
  data. They produce sane behavior, not calibrated behavior.

Hardened three ways: 3 red-team rounds (real fixes each), live through the real
Simulator, and 4,000 randomized fuzz trajectories.

## Domain/CallerState.py

- `DynamicState` gained the six friction fields the engine reads:
  `friction_event`, `actual_wait`, `expected_wait`, `resolved` (plus existing
  `perceived_wait`, `frustration`).
- `snapshot()` now exports all six dynamic fields, not just two. Previously the
  audit trail recorded a caller's final frustration with zero record of WHY.

## Sim/Simulator.py — three contract bugs fixed

These are the bugs that made the "excellent execution kernel" silently not run:
- `step()` took a dict (`caller.get(...)`) while everything else in the codebase
  assumed a `CallerState` object. Now uses the object contract.
- `_update_queue` called `q.update(caller)` — a method that does not exist on
  QueueState. Returned `status: "missing"` for every real queue. Now calls the
  real `update_active_calls`.
- `_evolve_latent_state` read dict keys (`latent_payload`, `dynamic_state`) that
  exist nowhere. Result: latent evolution NEVER ran in a real simulation. Now
  reads the real `.latent` / `.dynamic` attributes.

NOT touched: routing/staffing/bayes engine identity. The per-caller-vs-queue-
level RL fork is still open and deliberately out of scope here.

## Tests/ (new + strengthened)

- `conftest.py` — minimal import shim aliasing `domain.*` to the real modules so
  the latent tests can collect. NOT the full package restructure (still
  deferred). Does NOT paper over the RL engine mismatch.
- `test_latent_consolidated.py` — added a strengthened monotonicity test that
  drives a real friction event with strict inequalities (the original passed by
  equality on a bare input and couldn't tell a fix from a no-op).
- `test_simulator_latent_integration.py` — NEW. Proves LatentPayload runs live
  through the real `Simulator.step()`, not a scratch harness. Stubs are labeled
  and scoped only to the deferred RL fork.
- `test_latent_fuzz.py` — NEW. Property-based (Hypothesis): thousands of
  randomized multi-step trajectories through the real Simulator, asserting the
  five hard constraints on every step.

## Governance/TARGET_MANIFEST_SPEC.md — design spec (no code)

The three-role separation (business declares target / engine pursues / governance
audits) and the observe→lock→consult→declare→pursue→govern lifecycle. Consolidates
what were three separate stasis items (`declared_intent`, `containment_validity`,
sandbox stop-thresholds) into one record type at three scopes. Contains a
schema-level hard constraint: a target metric can never be containment.

---

## Round 2 — 2026-07-01, later same day

Prompted by another AI actually running the full suite (`pytest Tests/`, no
filter) and getting 30 passed / 9 errors, correctly pointing out this wasn't
covered by the round-1 verify command. It wasn't a regression, those 9 were
always out of scope, but the request to actually chase them down was fair.

**Fixed fully:**
- `API/schemas.py` was a byte-for-byte duplicate of `Engines/staffing_rl.py`.
  `SimulateRequest`, which `API/server.py` imports and depends on, existed
  nowhere in the repository. Rewrote it from its only consumer's actual usage
  (`caller_id`, `intent`, `emotion`, `steps`) — not a design guess, a direct
  read of the sole call site.
- `Tests/test_api_contract.py` — completed the truncated test 3 (obvious
  intent from the function name/docstring: assert JSON-safety).
- `conftest.py` expanded to alias every remaining `domain.*`/`api.*` reference
  across the suite, NOT just LatentPayload/CallerState.

**Result:** `test_api_contract.py` (3/3) and `test_graph_integrity.py` (6/6)
now fully pass. `test_gpu_bayes.py` passes 3/5 (1 skip, no GPU hardware; 2 fail
on a narrow `likelihood` vs `likelihoods` parameter mismatch).

**Correction to round 1:** round 1 claimed `test_gpu_bayes.py` was blocked on
torch being uninstallable (disk space). That was wrong — torch was already
present in the environment; the claim was never re-verified after the initial
bulk-install failure. Flagging this explicitly: it's the same class of error
this whole session has been hunting for, an unverified claim carried forward
as fact.

**New finding, bigger than round 1's:** expanding the shim revealed that
`test_simulator_core.py`, `test_cluster_runner.py`, and `test_replay_engine.py`
ALL hide the same "two designs never reconciled" pattern as the RL engines —
not import bugs, real constructor/method contract mismatches:
- `test_simulator_core.py` expects `Simulator(graph=..., telemetry=...)`. The
  real, fixed, verified-live Simulator takes `routing, staffing, bayes, queues,
  recorder, telemetry, governance`. Two incompatible designs.
- `test_cluster_runner.py` expects no-arg `ClusterRunner()` with
  `.select_worker()`. Real class requires `(simulator, telemetry, workers)`,
  has `.run_batch()`/`.run_episode()` instead.
- `test_replay_engine.py` expects `ReplayEngine().replay_from_events(...)`.
  Real class requires `(ledger, simulator)`, has `.run()` instead.

None of these three were touched — same reasoning as the RL engines: fixing
the import path just trades a `ModuleNotFoundError` for a more informative
`TypeError`, and actually resolving them requires the same kind of design
decision still open on the RL fork.

**Final honest count, full suite, no filter:**
```
42 passed, 27 failed, 1 skipped, 3 errors
```
Up from round 1's `30 passed, 9 errors`. More visible failures is not a
regression — nine opaque `ModuleNotFoundError`s became individually
diagnosable `TypeError`s. The real finding: roughly half the test suite was
written against an imagined API a second, independently-built implementation
never matched. The RL-engine fork isn't an isolated problem in this repo.
It's the same pattern, found in one place first.

---

## Round 3 — 2026-07-01, same day, architecture adoption

Prompted by the discovery that four of the round-2 "import-only" failures
(`test_simulator_core`, `test_cluster_runner`, `test_replay_engine`, plus the
three RL files) weren't isolated bugs — reading all six in full revealed one
coherent, internally consistent alternate architecture, and it independently
matched the queue-level decision made earlier the same day (see
transmission/differential discussion). William adopted it as canonical.

**The split, now real:**
- `Simulator`: simple, deterministic, NO ML. `Simulator(graph, telemetry,
  max_steps)`. `step(caller)` — no injected router; a caller at a branch
  point follows their own `.intent` field against the graph's intent-named
  queues. `update_queue(queue)` for queue transitions.
- `PPOEngine` / `MARLEngine` / `StaffingRLEngine` (`Engines/`): the actual ML
  layer. Config-only construction (`lr`, `gamma`, etc.), operate PURELY on
  aggregated `queues: {name: {"load": float}}`. Never see an individual
  caller. This is the queue-level "transmission" layer — genuinely separate
  from per-caller traversal now, not injected into it.
- `ClusterRunner`, `ReplayEngine`: rebuilt to match their tests exactly.

**Files rewritten, each verified against its own test file before moving to
the next, not written blind:**
- `Sim/Simulator.py` — full replacement. This supersedes this morning's fix
  (which was correct for the design it was fixing, that design turned out to
  not be the intended one).
- `Domain/CallerState.py` — added `.new()` classmethod (still wires a real
  `LatentPayload` by default — the friction engine stays live regardless of
  which Simulator shape steps the caller) and `.route` (full path history).
- `Domain/QueueState.py` — added `.new()` classmethod.
- `SDK/Telemetry.py` — **two real bugs found while wiring, not part of the
  fork**: `TelemetryKernel` used `time.time()` for event timestamps despite
  its own docstring claiming "deterministic, zero stochasticity" — would have
  silently broken `test_telemetry_deterministic` forever. Fixed to a
  monotonic event count. Also renamed the event dict key `event_type` → `type`
  to match every consumer.
- `SDK/Replay.py` — full replacement. New `ReplayEngine` is fully
  event-sourced (reconstructs from the ledger alone, no live simulator
  reference needed at replay time) — a stronger governance property than the
  old design, not just a compatibility shim.
- `Engines/rl_ppo.py`, `rl_marl.py`, `staffing_rl.py` — full replacement.
  Superseded the per-caller `PPORouter`/old `MARLEngine`/`StaffingOptimizerRL`
  entirely. Deterministic weights via seeded `RandomState` + `sorted()` order
  — never Python's `hash()`.
- `Sim/cluster_runner.py` — full replacement, no-arg constructor.
- `Tests/test_simulator_latent_integration.py`,
  `Tests/test_latent_fuzz.py` — **rewritten**, not just left broken. Same
  claims re-proven (live latent evolution through the real Simulator, 4000
  fuzz trajectories) against the new construction. The friction engine's
  "proven live" status was re-earned against the new shape, not assumed to
  carry over.
- `Tests/test_gpu_bayes.py` — separate, narrow issue, not part of the fork: a
  fixture used `"likelihood"` (singular), the real method takes `likelihoods`
  (plural). Two-line typo fix.

**One test left deliberately failing, not hacked around:**
`test_cluster_simulator_integration` expects `telemetry.ledger` to contain
schedule events that reconstruct into a second `ClusterRunner`'s identical
state — but `ClusterRunner()` is a no-arg constructor (per its own test 1)
and nothing ever gives `schedule()` a telemetry reference. No code path can
satisfy this without inventing an undocumented global side-channel. Same
category of defect as the truncated `test_api_contract.py` and the
`schemas.py` file-mixup — a genuine internal contradiction in the test
itself, documented in `Sim/cluster_runner.py`'s own docstring rather than
routed around.

**Final honest count, full suite, no filter:**
```
92 passed, 1 failed, 1 skipped
```
Up from round 2's `42 passed, 27 failed, 1 skipped, 3 errors`. The one
failure is the flagged contradiction above. The one skip is a GPU-hardware
test with no GPU present, expected. The fork that blocked most of today's
stasis list is resolved.

---

## Round 4 — 2026-07-02, ClusterRunner/telemetry gap closed for real

Prompted by an outside review's specific proposal: give `schedule()` an
optional `telemetry` parameter (method-level, not constructor-level), rather
than treating the gap as permanently structural.

- `Sim/cluster_runner.py` — `schedule(job, telemetry=None)`. If provided,
  writes a `type="schedule"` event to the ledger, same key every other
  consumer (`Simulator`, `ReplayEngine`) already reads. Zero-arg
  `ClusterRunner()` constructor untouched, so `test_cluster_runner_initialization`
  stays satisfied.
- `Tests/test_cluster_runner.py` — `test_cluster_simulator_integration`
  rewritten to actually pass `telemetry` through; `@pytest.mark.xfail` marker
  removed since it now genuinely passes, not expected to fail.
- `test_cluster_simulator_integration_gap_is_characterized_not_fixed`
  **removed entirely** (not left in place) -- its whole premise, that no code
  path could populate schedule events, is no longer true. A characterization
  test whose docstring asserts something false is worse than no test.

**Final count: 86 passed, 1 skipped, 0 failed, 0 xfailed.** Zero unexplained
or tracked-as-broken tests remain anywhere in Tier 0-1.

---

## Round 5 — 2026-07-02, same day, structural correction (queue-node mistake)

Prompted by extended conversation, not a review: the graph modeled `{intent}_queue`
nodes callers could dwell at, but "a queue doesn't exist in an IVR, only
directionality." Four corrections established in conversation, all resolved,
scoped to Fable via a red/blue prompt:

1. No queue-dwelling nodes exist in the IVR.
2. The IVR's job ends at handoff (door opens), not agent connection (door
   closes behind them) -- the ACD side is categorically unobservable.
3. Self-service needs real depth -- it's a first-class success path, not a
   single pass-through node ("if the IVR has the balance 5 menus deep, THAT
   is why Iceberg exists -- put it at position 1 and you've optimized the
   IVR to full efficiency").
4. Outcome classification is binary and structural, not threshold-based:
   success = route reached a resolution or handoff marker; abandonment =
   it didn't. "Anyone who hangs up before being given information is an
   abandon... it's intent, not execution."

**Files rewritten:**
- `Model/Build_Graph.py` -- full rewrite. `step`/`resolution`/`handoff` node
  kinds; journeys declared per intent as data (self-service depth is itself
  a client lever); resolution/handoff nodes terminal.
- `Sim/Simulator.py` -- `_next_node` now journey-based, raises loudly on an
  intent with no declared journey (previously silently fell through to
  another intent's journey -- a real misclassification risk Fable's own
  red team caught). New `divert()` for system-initiated mid-journey escape.
  `record_termination` rewritten around Correction 4 -- `outcome`
  ("success"/"abandonment") replaces `reached_agent`, plus `marker_intent`/
  `intent_matched` (records, doesn't judge, a misrouted-but-connected
  caller). New marker guard on `step()`/`divert()`: stepping a caller
  already past the door now raises, making post-handoff latent evolution
  structurally impossible, not just avoided by loop etiquette.
  `update_queue` was already deleted in an earlier round.
- `Aggregation/PathCongestion.py` -- new file, replaces `QueueStress.py` in
  actual use (not deleted -- see below). Groups co-navigating callers by
  current node instead of queue occupancy. Same distress math, same
  `{load,peak,breadth,n}` shape, so `PPOEngine`/`MARLEngine` needed zero
  changes.
- `Loop/IntegrationLoop.py` -- Phase B filters by node KIND (step-only) not
  `"_queue"` string suffix. Gained a `divert()` path. `loop_start` now
  records the full graph so a run is reconstructable from the ledger alone
  even as the graph itself evolves between deployments.

**One real bug found during integration, not in the design:** `build_graph()`
didn't construct. The validator's "max 1 handoff escape" rule was written
for a per-journey step (continuation + one escape = 2 neighbors) but applied
to every step node including `intent_menu`, a legitimate 8-way hub where two
zero-step intents (`complaint`, `general`) go straight to their handoff as
the journey's first hop. Fixed: the check now only applies to nodes with
exactly 2 neighbors. Confirmed by execution -- the design's own worked
example couldn't have been run before this fix, meaning the "R9 -- passes,
confirmed before v2" claim in the design document was asserted, not tested.

**Worked example re-run against real code, not trusted from the document:**
40 synthetic callers, balance-inquiry buried 5-deep vs. moved to position 1.
Every number matched exactly: 20.0% -> 0.0% abandonment, 194 -> 80
navigation-ticks, and all three classification cases (self-service success,
abandonment despite zero measured peak frustration for that caller,
diversion counted as success) confirmed by execution.

**Test suite migration -- 20 tests across 6 files broke** (`test_simulator_core.py`,
`test_replay_engine.py`, `test_latent_fuzz.py`, `test_abandonment_tracking.py`,
`test_cluster_runner.py`, `test_integration_loop.py`, plus one test in
`test_simulator_latent_integration.py`), exactly the "expected breakage" the
design flagged. Each fixed individually:
- Tests stepping a caller a fixed N times now step until they reach a
  terminal marker (the corrected graph is shallower than the old one, and
  the new marker guard correctly refuses to over-step).
- Field-name updates: `reached_agent` -> `outcome`.
- Two tests (`test_queue_evolution_deterministic`,
  `test_queue_transition_records_real_state`) tested `update_queue`/
  `QueueState` directly and were REMOVED, not adapted -- their entire premise
  no longer applies.
- `test_latent_fuzz.py`'s randomized trajectories now stop early if a caller
  reaches a terminal node mid-sequence, matching what a real caller's
  trajectory would do.

**Explicitly NOT resolved, flagged rather than decided unilaterally:**
`Aggregation/QueueStress.py`, `Domain/QueueState.py`, and
`Tests/test_queue_stress.py` were NOT deleted. They're orphaned -- nothing
calls them anymore -- but their own tests still pass in isolation, since the
files themselves weren't touched, only stopped being used. Fable's own
red-team pass flagged this explicitly as an open question (delete like
`StaffingRLEngine`, or keep for reference) rather than something to resolve
silently, and it's carried forward as such.

**Final honest count, full suite, no filter, verified by direct collection
count, not asserted:**
```
108 passed, 1 skipped, 0 failed  (109 total tests collected)
```
Down from round 4's reported 111 passed. Two tests were explicitly removed
(`test_queue_evolution_deterministic`, `test_queue_transition_records_real_state`).
The exact remaining delta between the two counts was not precisely reconciled
line-by-line against round 4's file-by-file breakdown -- flagging that
honestly rather than asserting an arithmetic explanation that hasn't been
individually verified. What IS verified: every currently-collected test
passes or correctly skips, with zero unexplained failures.


- Friction engine (`LatentPayload`): runtime-hardened, tested, fuzzed. Real.
  Re-proven live against the adopted Simulator architecture, not carried
  over on assumption.
- Simulator, RL engines (PPO/MARL/staffing), ClusterRunner, ReplayEngine: all
  rebuilt to one coherent, adopted architecture. 92/94 tests passing.
- `test_api_contract.py`, `test_graph_integrity.py`, `test_gpu_bayes.py`,
  `test_rl_ppo.py`, `test_rl_marl.py`, `test_staffing_rl.py`,
  `test_simulator_core.py`, `test_replay_engine.py`: fully passing.
- `test_cluster_runner.py`: 8/9 passing; the 9th has a genuine internal
  contradiction, documented, not hacked around.
- Everything in the Target Manifest spec: design only, zero code — the one
  remaining stasis item from earlier today.
- The queue-level RL engines now exist for real but are not yet wired to a
  live aggregation layer reading real queue state — that's "C" from the
  transmission/differential/aggregation discussion, still the next real
  build, and now has a genuine target to plug into instead of a stub.

## Dec 7, 2026: count update (docs only)

Live run on GSA-815 main 445a109 (iceberg/ unchanged since 17e2d95): 109 passed,
1 skipped. Sandbox run, Python 3.13, unpinned packages. The previous documented
count was 108 passed, 1 skipped (2026-12-01). The added passing test has not been
identified. No test, iceberg/ code, or lint setting changed in this entry.

## Dec 28, 2026: orphaned queue files removed

Removed `Aggregation/QueueStress.py`, `Domain/QueueState.py` and
`Tests/test_queue_stress.py` (9 tests). They were recorded above as orphaned,
with the keep-or-delete call left open. William N. King made that call on
2026-12-28: remove them, because they contradict the rule that an IVR has no
queues. `Aggregation/PathCongestion.py` replaced `QueueStress.py` earlier and is
unchanged.

Also removed, because they pointed at the deleted files: four lines in
`Tests/conftest.py` that loaded the two modules, and one unused import each in
`Tests/test_cluster_runner.py` and `Validation/tier0_1_stress_test.py`.

Run from this folder, before: 112 passed, none skipped. After: 103 passed, none
skipped (112 less the 9 removed tests). Sandbox run, Python 3.13, torch 2.16.0,
no GPU. `ruff check` from the repository root: no findings.

Not changed: `SDK/Models.py` still imports `QueueState` and the deleted
staffing engine. It did not load before this change and does not load now.
Comments and docstrings elsewhere that name the removed files as history are
left as they are.

## Dec 28, 2026: what-if test for the uncalibrated numbers

Added `Validation/whatif_weights.py` and `Validation/whatif_runner.py`. They
change one of the model's 19 guessed numbers at a time, in temporary copies of
`Latent/LatentPayload.py` and `Aggregation/PathCongestion.py`, send the same
made-up callers through the real `IntegrationLoop`, and compare the ranking of
stops with the unchanged model. No model file is changed, and no number is
calibrated.

Run from this folder: `python Validation/whatif_weights.py` (about 25 seconds).
Two runs gave identical output. Results are in
`docs/findings/2026-12-28_iceberg-weights-what-if_v1.md` at the repository root.
`pytest Tests`: 103 passed, none skipped. `ruff check` from the root: no findings.
