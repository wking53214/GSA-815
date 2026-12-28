# Iceberg Scorecard — 2026-07-02

Status categories used below, deliberately qualitative, not numeric. A single
decimal score (e.g. "9.5/10") implies a precision this codebase's history
doesn't support — the "excellent execution kernel" verdict from the first
outside review turned out to be describing a Simulator that silently never
ran. Categories instead:

- **PROVEN** — built, tested, verified live and/or fuzzed/red-teamed.
- **BUILT / DISCONNECTED** — code exists, passes its own tests, but is not
  wired to real data or the rest of the current architecture (orphaned or
  mocked).
- **SPEC ONLY** — designed in a written document, zero code.
- **SKETCHED** — discussed and reasoned through in conversation, not yet
  written up as a formal spec.
- **NOT STARTED** — named, nothing exists.
- **REMOVED (by design)** — deliberately cut. Not a gap.
- **PRE-EXISTING, OUT OF SCOPE** — part of the original broken scaffold from
  before this rebuild began. Never touched, never claimed as in-scope.

---

## Tier 0 — Friction measurement (the engine)

| Component | Status | Notes |
|---|---|---|
| `LatentPayload` | **PROVEN** | 3 red-team rounds with real fixes each, live through the real Simulator, 4,000+ randomized fuzz trajectories, zero invariant violations. |
| `CallerState` / `DynamicState` | **PROVEN** | `.new()`, `.route`, full snapshot export verified against replay. |
| `QueueState` | **REMOVED 2026-12-28** | Was proven for basic mechanics only. Orphaned once the rule "an IVR has no queues" was adopted; removed with `Aggregation/QueueStress.py` and `Tests/test_queue_stress.py`. |

This tier is the strongest thing in the codebase, and it's the one piece that
survived every review, every red-team pass, and every architecture change
without needing to be re-thought, only re-verified.

## Tier 1 — Deterministic core (the drivetrain)

| Component | Status | Notes |
|---|---|---|
| `Simulator` | **PROVEN** | Rebuilt to the adopted architecture, `max_steps` now actually enforced per-caller, graph validation added, richer return value. |
| `TelemetryKernel` | **PROVEN** | Had a real non-determinism bug (`time.time()` timestamps) — found and fixed, not just inherited-and-left. |
| `ReplayEngine` | **PROVEN** | Fully event-sourced; reconstructs from ledger alone, no live simulator reference needed. |
| `ClusterRunner` | **PROVEN** | 9/9, no known gaps. The telemetry-integration gap noted below was closed 2026-07-02, `schedule()` now takes an optional `telemetry` parameter, method-level rather than constructor-level, so the zero-arg constructor stayed intact. |
| `Build_Graph` / `RoutingGraph` | **PROVEN** | 6/6, including hash/snapshot equivalence. |

Test suite for this tier plus Tier 0: **109 passed, 1 skipped (no GPU
hardware), 0 failed, 0 xfailed.** (Count from a sandbox run on 2026-12-07 at GSA-815 main 445a109, Python 3.13, unpinned packages.) Zero unexplained red, zero remaining
tracked gaps.

Update 2026-12-28: the count above is history. The whole suite in this folder now gives **103 passed, none skipped** (sandbox run at GSA-815 main fdf0314, Python 3.13, torch 2.16.0, no GPU). On 2026-12-23 the GPU-only skip became an assertion and a skip guard was added (112 passed); on 2026-12-28 the orphaned queue test file was removed (9 tests). The rows in this scorecard were not re-verified one by one for this update.

## Tier 2 — Queue-level ML ("transmission")

| Component | Status | Notes |
|---|---|---|
| `PPOEngine` | **PROVEN** | Passes its own tests, and as of 2026-07-02 consumes a real, verified input, `QueueStress.compute_queue_loads()`, not a placeholder. (Update 2026-12-28: `QueueStress.py` was removed that day. The loop feeds the engine from `PathCongestion.compute_path_congestion()`, see the Tier 3 rows.) End-to-end proof: a distressed caller in a synthetic `billing` queue correctly drives `billing` to the highest triage probability across three queues, verified by execution, not asserted. |
| `MARLEngine` | **PROVEN** | Same as above, same real input source. |
| `StaffingRLEngine` | **REMOVED (by design)** | Not a gap — epistemically impossible from Iceberg's side of the ACD door (needs AHT, shrinkage, answered-vs-offered, none of which Iceberg can ever observe). |
| `BayesianIntentEngineGPU` (`bayes_gpu`) | **BUILT / DISCONNECTED** | A real bug was found and fixed here (unclamped `log(0)` → NaN, which broke determinism itself). Correct in isolation. Referenced by nothing except its own tests and the original broken scaffold. Fully orphaned. |

## Tier 3 — Aggregation / rollup layer

| Component | Status | Notes |
|---|---|---|
| Graph topology (`Model/Build_Graph.py`) | **PROVEN, structurally corrected 2026-07-02** | The original graph modeled `{intent}_queue` nodes callers could dwell at across ticks -- wrong, not imprecise: "a queue doesn't exist in an IVR, only directionality." Rewritten: `step`/`resolution`/`handoff` node kinds, journeys declared per intent as data (self-service depth is itself a client lever), resolution/handoff nodes terminal (instants, not places). Found and fixed one real bug during integration: the validator's "max 1 handoff escape" rule broke `intent_menu` (a legitimate 8-way hub) because it didn't distinguish a hub's normal branching from a per-journey step's escape hatch -- `build_graph()` didn't even construct until this was fixed. Verified by execution, not asserted. |
| Outcome classification (`Simulator.record_termination`) | **PROVEN, structurally corrected** | Was `reached_agent`, a string-suffix check on a node type that no longer exists. Now binary and structural per Correction 4 ("anyone who hangs up before being given information is an abandon... it's intent, not execution"): `outcome` = "success" (route touched a resolution OR handoff marker) or "abandonment" (it didn't) -- no threshold anywhere in the determination. `peak_frustration` demoted from would-be classifier to severity signal only. Also now records `marker_intent`/`intent_matched`, so a misrouted-but-connected caller is recorded (not judged) as a mismatch. |
| Aggregation (`Aggregation/PathCongestion.py`, replaces QueueStress) | **PROVEN, structurally corrected** | Was "current occupants of a queue" -- a place that cannot exist. Now groups co-navigating callers by current node (concurrent struggle on the same menu, not queue depth). Same distress math, same `{load,peak,breadth,n}` output shape, so PPOEngine/MARLEngine needed zero changes. `Aggregation/QueueStress.py` and `Tests/test_queue_stress.py` were NOT deleted -- still present, still passing in isolation, now orphaned. Flagged as an explicit open decision (delete like StaffingRLEngine, or keep for reference), not resolved unilaterally. |
| Integration loop (Tier 3.5, `Loop/IntegrationLoop.py`) | **PROVEN, updated for the corrected model** | Phase B now filters by node KIND (step-only), not "_queue" string suffix. Gained a `divert()` path (system-initiated mid-journey escape to a human) alongside caller-initiated hangups. Full worked example (40 synthetic callers, buried-5-deep vs. moved-to-position-1) re-run against real code: 20.0% → 0.0% abandonment, 194 → 80 navigation-ticks, every number matched the design document exactly. Determinism and full ledger-only replay reconstruction re-verified under the corrected model. |
| Test suite migration | **Complete** | 20 tests across 6 files broke against the corrected graph (exactly the "expected breakage" the design flagged) -- all reviewed and fixed individually, not blanket-patched: some needed a "step until terminal" helper (the corrected graph is shallower, and the new marker guard correctly refuses to step a caller already past the door), some needed field-name updates (`reached_agent`→`outcome`), two tested retired concepts (`update_queue`/`QueueState`) and were removed outright rather than adapted. Final: 108 passed, 1 skipped, 0 failed (at migration; the live count on 2026-12-07 is 109 passed, 1 skipped). |
| Abandonment tracking (`peak_frustration` + `Simulator.record_termination`) | **PROVEN, superseded framing corrected** | Added 2026-07-02, corrected same day. `LatentPayload.peak_frustration` is a never-decaying high-water mark (final frustration decays via relief, so a caller who spiked then smoothed would look calm at call-end — peak catches them). `record_termination` closes a real ledger gap: previously only `step` events existed, so an abandoned-in-distress caller was indistinguishable from a resolved one. **Correction:** abandonment classification is no longer threshold-based — it's fully structural (did the route reach a resolution or handoff marker), per Correction 4. `peak_frustration` is recorded as a severity signal for triage, not as part of the success/abandonment determination itself. 7 tests, all passing; integrates cleanly into the hash surface (fuzz + replay suites still green). |
| General aggregation layer ("C") | **PROVEN for the path-congestion case above** | The broader "turn many snapshots into any node/menu-level finding" concept still generalizes further (menu-order findings, dead-end detection) once the graph-tagging work in Tier 4 exists — this component covers the congestion-triage case specifically, not every future aggregation need. The menu-vs-queue doctrine question this row used to carry forward is now answered: "the IVR is the IVR, no matter where you are within it" — there is no queue-only scope, congestion is measured at every step-kind node, menus included. |

## Tier 4 — Governance

| Component | Status | Notes |
|---|---|---|
| `GovernanceEnvelope` | **NOT STARTED** | Referenced by name throughout the original scaffold and later design docs. Never has been real code. |
| Target Manifest (observe→lock→consult→declare→pursue→govern) | **SPEC ONLY** | Written, zero implementation. |
| Lever Registry (platform/deployment levers, open friction-tag vocabulary) | **SPEC ONLY** | Written, zero implementation. |
| Graph tagging (`delivers_payload`, `company_benefit`, `detriment`, `declared_intent`) | **SKETCHED** | Reasoned through in conversation days ago, never formalized as a spec, zero code. |
| Friction-type taxonomy (distinguishing re-ask friction from misroute friction, etc.) | **SKETCHED** | `friction_event` today is a flat, undifferentiated count. |

## Tier 5 — Business-facing recommendation surface

| Component | Status | Notes |
|---|---|---|
| Change-governance layer (concrete diff → declare → deploy → measure) | **SKETCHED** | Reasoned through, not yet a formal spec. |
| Menu-order recommendations | **BLOCKED** | On Tier 3. |
| Dead-end / detriment flagging | **BLOCKED** | On Tier 4's graph tagging. |
| Re-authentication friction flagging | **BLOCKED** | On Tier 4's friction taxonomy. |
| `mitigation_event` (wait-message experimentation) | **SKETCHED** | Real calibration numbers already gathered (silence +36% perceived wait, content −33%), zero code. |
| Peak-frustration / peak-end tracking | **SKETCHED** | Zero code. |
| Whisper prompt (descriptive ACD handoff) | **SKETCHED, least blocked of this tier** | Everything it needs already exists in `CallerState.snapshot()`. Genuinely close to buildable, just never scheduled. |

## Tier 6 — Interfaces

| Component | Status | Notes |
|---|---|---|
| `IcebergAPI` | **BUILT / DISCONNECTED — flagged explicitly** | Its own tests pass (`test_api_contract.py`, 3/3). But it wraps `MockSimulator`, not the real `Simulator`, and its call site still uses the *pre-adoption* `step(caller, start_node)` signature — it isn't just mocked, it's mocked against an architecture that no longer exists. Green tests here should not be read as "the API works." |
| Dashboard / Admin / `Main.py` | **PRE-EXISTING, OUT OF SCOPE** | Imports modules that have never existed (`dashboard_server`, `domain.governance_envelope`). Part of the original scaffold, never touched, never claimed as working. |

---

## Reading this honestly

The foundation (Tiers 0–1) is real and proven, more rigorously than almost
anything else in this session, three red-team rounds, a live rebuild after
adopting a different architecture, 4,000+ fuzz cases, zero unexplained test
failures. That part of the "car" is genuinely done.

Everything from Tier 2 up is either disconnected from real data, specified
but unbuilt, or blocked behind something else that's unbuilt. That's not a
regression from where the project stood a few sessions ago — if anything,
the scope of "done" grew today (Target Manifest, Lever Registry, the
friction-type taxonomy, the aggregation layer all got *named* as necessary
pieces that weren't even on the list before). Progress and the size of the
remaining work grew together, which is normal for a project this honestly
scoped, not a sign of stalling.

The single most important trap to avoid reading into this table: **a
component's tests passing is not the same claim as a component being real
and connected.** `IcebergAPI` and `bayes_gpu` both prove that directly —
green suites, genuinely correct code, and both disconnected from the actual
system. That gap is exactly what this scorecard exists to make visible
instead of letting a clean pytest run imply more than it does.
