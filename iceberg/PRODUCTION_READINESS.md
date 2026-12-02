# Iceberg Production Readiness Scorecard — 2026-07-03

**This is not `SCORECARD.md`.** That document tracks component maturity
(proven / built-disconnected / spec-only / not-started). This document
answers a narrower, harder question: **could this system touch a real
caller, or real caller data, today** — and if not, exactly what's stopping
it. Verified against the actual codebase seconds before writing this down,
not asserted from memory.

**Bottom line, stated first so it can't be buried:** Iceberg is **not ready
for any live decision-making role**, and is **not connectable to any real
telephony system today at all**. It is, however, in real shape for a
**read-only, observation-only shadow deployment** against real (or
realistically-shaped) call data — which is not a consolation prize, it's the
exact first phase this project's own design (the observation/lock/consult/
declare lifecycle, sketched in `Governance/TARGET_MANIFEST_SPEC.md`) always
called for. Nothing here is ready to be skipped to.

---

## Hard blockers — cannot deploy even in observation mode without these

| Blocker | Status | Evidence |
|---|---|---|
| **No real telephony/IVR platform adapter** | **BLOCKING, not started** | Verified: zero references to any real platform (Twilio, Genesys, Avaya, Cisco, NICE, Five9, Asterisk, or any other) anywhere in the codebase. Everything built is a closed-loop simulation. There is no code path from a real phone call into `CallerState`. |
| **No real data ingestion pipeline** | **BLOCKING, not started** | The historical/live data adapter concept (discussed early this session — translating real telephony events into `friction_event`/`actual_wait`/`resolved`) was named as a real gap and never built. Nothing exists to turn a real call log into something Iceberg can process. |
| **The graph is entirely synthetic example data** | **BLOCKING for any real deployment, expected for a demo** | `build_graph()`'s default topology (one self-service intent, six handoff-only intents) was built to prove the architecture, not to model any real company's actual IVR. A real deployment needs a real journey specification, which is a `GraphBuilder` configuration exercise Iceberg supports but has never been asked to do. |

None of these are engineering difficulties on the level of anything already
solved this session — they're categorically different: they require a real
target (a platform, a client, a real menu structure) to build against, which
didn't exist as an input to this project.

## Blockers specific to live decision-making (not to observation)

| Blocker | Status | Evidence |
|---|---|---|
| **No tunable constant is calibrated against real data** | **BLOCKING for live decisions, not for observation** | Every weight in `LatentPayload` and `PathCongestion` (`escalation_rate`, `_RELIEF_RATE`, `W_FRUSTRATION`, `PEAK_WEIGHT`, all of it) is explicitly flagged in its own source comments as unvalidated. They produce internally consistent, sane-*looking* behavior — proven at 4M+ simulated steps — but "looks sane in simulation" and "matches real caller behavior" are different claims, and only real data closes that gap. |
| **Concurrency is untested** | **BLOCKING for real call volume, not for observation at low volume** | `IntegrationLoop` is explicitly, deliberately sequential — flagged as an open question, not solved. A real deployment has genuinely simultaneous callers; nothing in this codebase has been tested under real parallelism. |
| **The graph/outcome/aggregation model was structurally rewritten in this session** | **BLOCKING for live decisions until it has real soak time** | Yesterday's correction (queue-nodes removed, outcome classification rebuilt) is thoroughly tested — 108 passed, 1 skipped — but it is hours old. Freshly-corrected code carries real risk independent of test coverage; the tests that exist are the ones we thought to write, not the ones a week of real usage would surface. |

## Not built, but correctly scoped as "not yet needed"

| Gap | Why it's not urgent right now |
|---|---|
| Governance layer (`GovernanceEnvelope`, Target Manifest implementation, Lever Registry implementation) | These govern *how a recommendation becomes a live change*. Nothing downstream is producing real recommendations yet, so there's nothing for this layer to govern. Correctly sequenced as later work, not neglected. |
| Recommendation surface (menu-order findings, dead-end flagging, whisper prompts) | All blocked behind the graph-tagging system and a real friction-type taxonomy, neither built. Also correctly sequenced, not neglected. |
| Dashboard / Admin UI | Pre-existing, out of scope, was broken before this session started and was never claimed as in-scope. |

## Non-existent, not yet discussed at all

| Gap | Status |
|---|---|
| Authentication / access control | **Zero code, zero design discussion.** Verified: no auth, API key, JWT, or OAuth references anywhere. Not flagged as a gap before this document — worth naming now, since a real deployment touching real caller data has real compliance requirements this project hasn't started to address. |
| Rate limiting / abuse protection | Not discussed, not built. |
| Multi-tenant isolation (if Iceberg ever serves multiple clients from one deployment) | Not discussed, not built. The Lever Registry's platform/deployment split gestures at this but doesn't solve it. |
| `IcebergAPI`'s real wiring | Still wraps `MockSimulator`, verified fresh above. Even the interface layer that exists is not connected to the real, proven engine underneath it. |

---

## What genuinely IS production-grade, stated with equal confidence

This isn't a document about what's missing — the foundation itself has earned real confidence, and it's worth being precise about exactly what that confidence covers:

- **The friction engine and simulation core (Tiers 0-1) are proven at a rigor most production code never receives**: three red-team rounds, five-plus independent outside reviews with every real finding fixed and re-verified, 4,000+ fuzz trajectories, two 250,000-call population stress tests at 2M+ steps each with zero constraint violations.
- **The determinism/replay guarantee is real, not aspirational.** Verified repeatedly: bit-identical ledgers across separate runs, full reconstruction from a telemetry ledger alone with no live system needed, byte-for-byte, checked by execution every time it was claimed.
- **The governance discipline (honest gap-documentation, no silent fallbacks, structural rather than threshold-based classification) is consistently applied**, not just stated. Every correction this session, including today's, was verified by running it, not trusted from a design document.

## The honest one-sentence verdict

**Iceberg's core is trustworthy enough to point at real data and watch — it is not yet connected to any real data source, and it should not make a single live decision until it has real telephony integration, calibrated constants, and meaningful concurrency testing, in that order.**
