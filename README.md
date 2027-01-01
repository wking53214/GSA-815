# GSA-815

IVR / "Iceberg" **domain execution and learning** application that consumes the [`sentinel_os`](https://github.com/wking53214/sentinel_os) kernel. Not a standalone product. Not imported by [`observe-perceive`](https://github.com/wking53214/observe-perceive): in chain diagrams "GSA-815" means **a caller-supplied callable**.

**Contents:** [Role within the stack](#role-within-tack) | [Quickstart](#quickstart) | [1. Pipeline position](#1-pipeline-position--role) | [2. Scope](#2-full-system-scope--architectural-depth) | [3. Non-goals](#3-what-it-does-not-do--non-goals) | [4. Status and gaps](#4-brutally-honest-current-status--gaps) | [5. Invariants](#5-core-invariants--guarantees) | [6. Inputs and outputs](#6-inputs-outputs--type-contracts) | [7. Topology](#7-stack-integration-topology) | [HTTP endpoints and environment variables](#http-endpoints-and-environment-variables) | [Where the other READMEs are](#where-the-other-readmes-are)

## Role Within ≡TACK

- **What it is.** The IVR (Iceberg) domain application extracted out of sentinel_os: telephony ingestion, simulation, a production harness and a governance decider that subclasses the kernel's. It does not run alone.
- **Nothing actuates.** "Execution" here means running one call record through the pipeline: the IVR pack scores it, the kernel judges it, the model is asked to sign off when the pack says a sign-off is needed, a row is written to the kernel's ledger when the call is governed, and a result is returned to the caller. A call below the governance trigger is not governed and leaves no ledger row. No code in this repository routes, transfers, holds or changes a call or a queue. The Twilio stream adapter is not implemented: both of its methods raise `NotImplementedError` (`twilio_log_ingestion.py`, re-checked 2026-12-10). The only outbound request in non-test code is the one to the Anthropic API (INSPECTED 2026-11-18). "Learning" is two separate things: a per-intent tally the pipeline writes after each call, which no decision reads; and a small reinforcement-learning trainer used only by the standalone simulator and its tests.
- **Authority matrix.** Evaluation and domain execution only, under sentinel_os's custody. It does not own the ledger, define the kernel's policy, issue authorization, or authenticate callers beyond what the kernel provides. The Anthropic model is a component inside processing, not the governing authority.
- **Does not own.** The kernel modules listed in `DEPENDENCIES.md` (episode, ledger, cassette loader and others), conservation, or the governed action gate (observe-perceive).
- **Depends on.** The `vendor/sentinel_os` submodule, CNS (git pin), Postgres and Redis for the kernel (this repo's own per-intent tally in `queue_staffing_bayes_integration.py` also opens Redis), and Anthropic for live decider tests.
- **Depended on by.** Not imported by observe-perceive (stated in section 1).
- **Fail behavior.** Fail-closed governor tests exist. With `require_cassette_binding=True`, the harness raises when the ledger is unavailable instead of continuing (seen in an earlier run as a Postgres connection error). EXECUTED 2026-11-18 on `main`: the harness refuses to start with no `POSTGRES_PASSWORD`, and with a password but no `ICEBERG_LEDGER_RUNTIME_USER` the ledger refuses and the harness raises. `api_server_resilient.py` is now as strict (2026-11-19): it refuses to start with no `ICEBERG_API_KEYS` (the made-up development key is never used) and refuses to serve plain HTTP when no certificate files are found. One explicit switch, `ICEBERG_ALLOW_INSECURE_DEV=1`, allows both for local development only. `/health` needs no key. Neither entry point starts from a bare `python production_harness.py`: the kernel folder `vendor/sentinel_os/sentinel_os` has to be on `PYTHONPATH` (the tests get it from `conftest.py`). A public clone needs the setup in section 4 before it runs.

## Quickstart

Checked 2026-12-09 at `c8efbc5`, Python 3.13, with no Postgres server running.

    git clone --recurse-submodules https://github.com/wking53214/GSA-815.git
    cd GSA-815
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt pytest    # from the repo root: it includes the kernel's requirements
    .venv/bin/python -m pytest Tests/ -q                 # not plain `pytest`: see section 4

If the clone has no submodule folder, run `git submodule update --init` first. The tests need a local Postgres reachable as `iceberg`/`iceberg` (superuser) and the `redis-server` binary; see section 4. Without Postgres the run gave 382 passed, 3 skipped and 18 errors, all `connection refused`, which is the same as the re-run recorded in section 4. As of 2026-12-09, CI job `test` (workflow `Tests`, run 48411987373, `main` @ `da47a64`, native PostgreSQL 18 and the `redis-server` binary installed on the runner) gave 400 passed, 3 skipped and no errors, so the 18 errors need a Postgres server and are not failures in the code. After PR #71 (the workflow now passes `GSA_REAL_CONNECTION_TESTS` through `sudo` explicitly), CI job `test` (workflow `Tests`, run 48590632888, `main` @ `404d383`, 2026-12-10) gave 403 passed and 0 skipped, so the three guarded tests now run and pass in CI. The same 382 passed, 3 skipped and 18 errors were re-run on 2026-12-10 for this README in a sandbox with no Postgres; Python 3.11, vendor pin `c9e75c3`.

Neither entry point starts without its secrets, and a bare run shows it. The kernel folder has to be on the path:

    PYTHONPATH=vendor/sentinel_os/sentinel_os .venv/bin/python production_harness.py
    # RuntimeError: ICEBERG_LEDGER_RUNTIME_USER is not set

    PYTHONPATH=vendor/sentinel_os/sentinel_os .venv/bin/python api_server_resilient.py
    # refusing to start: No TLS certificate and key were found, and this server will not serve plain HTTP. ...

A working sample call needs the Postgres ledger, so no standalone example is given here. The nearest runnable example is `Tests/test_toy_pack_end_to_end.py`, which sends expense records through the same pipeline with a stand-in domain pack (it needs Postgres too).

## 1. Pipeline Position & Role

**EXECUTION** (domain application), under sentinel_os custody.

```text
Admission → Observe → Locks → PERCEIVE → Decision → Conservation
    → EXECUTION (this repo, IVR reference) → Custody (sentinel_os)
```

This is the design order, not an order any program here runs. observe-perceive does not import this repo (in its chain diagrams "GSA-815" is a caller-supplied callable), and "EXECUTION" here means scoring and recording one call record (see "Nothing actuates" above); no code in this repo changes a call or a queue.

Sells only together with sentinel_os. Vendored as git submodule `vendor/sentinel_os`.

## 2. Full System Scope & Architectural Depth

GSA-815 was extracted *out of* sentinel_os so the kernel could stay domain-blind. This side keeps telephony-shaped pieces:

- **Live path:** `production_harness.py` (`IcebergProductionHarness`), `api_server_resilient.py`.
- **Domain:** `Domain/CallerState.py`, `QueueState.py` (several types now re-exported from `CNS`).
- **Sim / RL:** `Sim/Simulator.py`, `Engines/simple_rl_trainer.py`, `iceberg_complete_simulator.py`.
- **Observe/ingest:** `twilio_log_ingestion.py`, `observe_perceive_core.py` (engines stay here; percept types from `cns.perception`).
- **Caller drift:** `caller_drift_monitor.py` scores windows of assessed calls against a learned baseline (added 2026-12-02). It runs on the live call path (`process_call`): each assessment feeds an in-memory baseline, then consecutive intervals are scored. Output is advisory only, in the `process_batch` summary (`caller_drift`) and the `iceberg_caller_drift_*` Prometheus gauges; no routing or governance decision reads it and nothing goes to the ledger. Settings come from harness config (`caller_drift_enabled`, `caller_drift_baseline_calls` default 500, `caller_drift_interval_calls` default 200, `caller_drift_thresholds`), not the cassette. Each process, recreated harness, cassette swap and API worker learns its own baseline. Unusable settings (an unknown threshold name, a window below 1) turn the monitor off with a logged, counted error (`iceberg_caller_drift_errors_total`); the harness still starts. The monitor is not thread-safe: under a threaded server its counts can be off, though no call result can change.
- **Cassettes:** `cassettes/ivr_cassette.py`, `GSA_Universal_Interlock_Wrapper_v1.py` (the wrapper is not on the live path, see below).
- **`iceberg/`:** a separate subtree (70 tracked files) with its own README, tests and `requirements.txt` (it lists `torch`). The root `test` job does not run it; the `iceberg` CI job does, on Python 3.12, and fails on any failing or skipped test. `iceberg/SCORECARD.md` records 109 passed, 1 skipped on 2026-12-07 (a sandbox run, not CI) as history, and that folder's README then recorded the same; the 109 figure was re-run on 2026-12-10 for this README (`pytest Tests/` inside `iceberg/`, `main` @ `da47a64`, Python 3.11, torch 2.15.0 from PyPI with no GPU): 109 passed, 1 skipped, in 18.6 s. On 2026-12-23 the GPU-only skip became an assertion and a skip guard was added with two tests: 112 passed, none skipped (Python 3.12, torch 2.16.0, no GPU). On 2026-12-28 three orphaned queue files were removed, one of them a test file with 9 tests: 103 passed, none skipped (a sandbox run, Python 3.13, torch 2.16.0, no GPU). That README says its `Main.py` is broken.
- **Governance consumer:** `claude_governance_api.py`, `gsa-governance-core/` (not on the live path; freeze-era leftover).
- **Ops:** `metrics_prometheus.py`, `grafana_dashboard.py`, `telemetry_pipeline.py`, `k8s/*`, `docker-compose-prod.yml`. The `Dockerfile` builds the service image (check out the submodule first); CI builds it and starts the compose file (job `container`). How to start it: `DEPENDENCIES.md`, "Running it in production".

Which of these the live path really uses (INSPECTED 2026-11-18 and re-checked 2026-12-10 at `da47a64`, by following imports from `production_harness.py` and `api_server_resilient.py`): it imports `caller_drift_monitor`, `governed_pipeline`, `ivr_pack`, `domain_pack`, `ivr_friction`, `twilio_log_ingestion`, `observe_perceive_core`, `sentinel_core`, `queue_staffing_bayes_integration`, `claude_governance_api`, `resilient_harness`, `metrics_prometheus` and `grafana_dashboard`, and it loads `cassettes/ivr_cassette.py` (which imports `rl_capability` and `telephony_capability`) by name through the kernel's cassette loader. It does **not** import `Domain/`, `Sim/`, `Engines/`, `Model/`, `Latent/`, `iceberg_complete_simulator.py`, `cassettes/GSA_Universal_Interlock_Wrapper_v1.py`, `telemetry_pipeline.py`, `recommendation_impact.py` or `gsa-governance-core/`. Those are the standalone simulator, test-only code, or files nothing imports. So the Domain, Sim / RL and Observe/ingest bullets above (except `twilio_log_ingestion.py` and `observe_perceive_core.py`) and the Interlock wrapper describe code that is present, not code that runs when a call is processed.

LLM (Anthropic) is a **component within processing**, not the governing authority. `governance_decider` lives in the kernel; this repo subclasses (`ClaudeGovernanceDecider`).

Kernel modules **deliberately not copied** (see `DEPENDENCIES.md`): `episode`, `event_v1`, `canonical_fields`, cassette loader/schema, `governance/ledger_postgres`, `governance_loop_guard`, `governor_injection_defense`, `ai_cost_tracking`, `queue_schema`, circuit breaker, etc. One copy of the kernel.

## 3. What It Does NOT Do / Non-Goals

- Does **not** run without `git submodule update --init`.
- Does **not** implement the governed action gate (observe-perceive).
- Does **not** own conservation (removed 2026-09-03; kernel still pulls Conservation Kernel transitively).
- Does **not** issue authorization. It executes under kernel custody.
- Does **not** generalize out of IVR by itself, that is the cassette story in sentinel_os.

## 4. Brutally Honest Current Status & Gaps

| Gap | Detail |
|---|---|
| Collector crash | `pytest` from repo root hits `gsa-governance-core/test_harness.py` `SystemExit`. **CI runs `pytest Tests/`.** So should you. |
| Missing submodule | Without vendor: 33 of the 37 test files do not collect (EXECUTED 2026-12-09 at `9d47955`; this row said 29 of 32 on 2026-11-18, and 17 before that). |
| Infra | Needs local Postgres (`iceberg/iceberg` superuser) and Redis as the kernel does, and Redis for this repo's own tally. Anthropic for live decider tests (failing-key tests exist). |
| `CNS` visibility | `cns @ git+https://github.com/wking53214/CNS.git@v5.0.0` (it was `v4.1.0` until 2026-11-30). CNS is public. It was installed from the `v4.1.0` pin on 2026-11-18 in a session with no access to the library's private repositories (EXECUTED), and this repository's CI dropped its read token on 2026-11-17 because every repository it reads is public. This row used to say CNS is private; that is no longer true. |
| `httpx<0.28` | anthropic 0.116.0 breaks on `proxies` with httpx≥0.28. |
| Removed `governance/perceive_gate.py` | Was an orphaned, already-broken stub; deleted (see `docs/CHANGELOG.md`, `PROVENANCE.md`). Nothing to fix. |
| Dual copies | Kernel historically still carried `sentinel_core` / metrics / grafana; this repo now owns the IVR-shaped copies. The pinned kernel commit `bc32cf4` has no `sentinel_core.py`, `metrics_prometheus.py` or `grafana_dashboard.py` (INSPECTED 2027-01-01), so no second copy remains there. |
| `gsa-governance-core/` | Not on the live path. Classes overlapping `cns.governance`. Left frozen. |
| Commercial | Red team: sells only with sentinel_os; ledger stage "least evidenced". |

`pip install -r requirements.txt` only works from **repo root** (it `-r vendor/sentinel_os/sentinel_os/requirements.txt`). EXECUTED 2026-11-18 at `9e65a09` (`main`), Python 3.13: a fresh copy with the submodule at its pinned commit `cf4bbc1`, `pip install -r requirements.txt`, a local Postgres 16 with the `iceberg` superuser, the `redis-server` binary on the path, run as root as CI does. `pytest Tests/`: 333 passed, 0 failed, 0 skipped. Re-run 2026-12-09 at `9d47955` with no Postgres server (403 collected): 382 passed, 3 skipped, 18 errors, all `connection refused` in `test_ivr_events_real_ledger.py`, `test_production_harness_breakers.py` and `test_toy_pack_end_to_end.py`. Re-run again 2026-12-10 at `da47a64` with no Postgres server: the same counts. CI, as of 2026-12-09 (job `test`, run 48411987373, `main` @ `da47a64`, with Postgres): 400 passed, 3 skipped, 0 errors; the three skips were the `GSA_REAL_CONNECTION_TESTS` tests, which CI reported SKIPPED even though the job sets that variable to 1 (cause: `sudo -E` did not pass the variable through; fixed by PR #71, after which CI reports 403 passed and 0 skipped, run 48590632888 at `404d383`, 2026-12-10), and `ruff check . --exclude vendor` passed. `ruff check . --exclude vendor`: clean.

Three tests in `test_production_harness_breakers.py` build a real Anthropic client with an invalid key and call the real API address. They now run only when `GSA_REAL_CONNECTION_TESTS=1` is set; otherwise they are skipped, so an ordinary run never leaves the machine. The 2026-11-18 counts above were taken before this change (2026-11-19, #49), when those three always ran: with the switch off, expect 3 fewer passes and 3 skips. CI used to skip them even though the workflow sets `GSA_REAL_CONNECTION_TESTS: 1`, because `sudo -E` did not pass the variable through (run 48411987373); since PR #71 the workflow passes it to `sudo` explicitly (`sudo env ... GSA_REAL_CONNECTION_TESTS="$GSA_REAL_CONNECTION_TESTS"`), and CI runs them. In the earlier isolated run (loopback only) the three still passed, which shows they pass on any connection failure, not only on a rejected key.

Earlier figures, for the record: "121 to 127 tests" (reported, undated), and 307 passed with 21 errors on 2026-11-15 at the earlier commit `fefdabd`, with no Postgres and a sibling kernel checkout. At `fefdabd` itself `pip install -r requirements.txt` fails, because the kernel commit it pinned (`e97683c`) pins CNS v2.3.0 against this repository's v4.0.0 (EXECUTED as a dry run); `main` moved the pin on 2026-11-16. The kernel commit then pinned (`cf4bbc1`) was on sentinel_os `main` and 6 commits behind it (VERIFIED 2026-11-18); the current pin `c9e75c3` is on sentinel_os `main` and 205 commits behind it (VERIFIED 2026-12-10). Not run: CI on GitHub, Python 3.12 (CI's version), Docker and the `k8s/` files.

## 5. Core Invariants & Guarantees

- Domain execution is a consumer of kernel custody, not a second kernel.
- Fail-closed governor tests exist (`test_governor_failclosed.py`).
- Production harness breakers: real Anthropic bad-key failure, real Postgres restricted-role INSERT denial (environment-gated). The Anthropic tests have run in CI since PR #71 (CI skipped them before it), but they pass on any connection failure, so they do not show that a bad key was rejected (section 4).
- Canonical fields for hashing live in the kernel; this repo must not fork them.

No guarantee the public GitHub clone is runnable without setup: it needs the submodule, a local Postgres with an `iceberg` superuser, and the `redis-server` binary (section 4). CNS is public, so it is no longer an obstacle (this line used to say "private CNS").

## 6. Inputs, Outputs & Type Contracts

IVR events via `twilio_log_ingestion` / `observe_perceive_core.CallPercept` (from CNS). Decisions are written by `governed_pipeline.py` straight to the kernel's Postgres ledger, handing it the episode it judged. The ledger (`governance/ledger_postgres.py`) runs the conservation boundary on that episode before it writes a row, and refuses a decision that arrives without one. The kernel's `governance_harness` is not on this path; earlier revisions of this line said it was, and the pipeline wrote to the ledger with no boundary check at all until this change. Telemetry: wait, abandonment, frustration (`CallMetric`).

## 7. Stack Integration Topology

```text
GSA-815 production_harness
    → vendor/sentinel_os (submodule)  episode / ledger_postgres / cassette_loader
    → Conservation_Kernel (transitive pin cc42d3f, via the kernel's requirements)
    → DIT (kernel epistemic gate, git pin)
    → CNS (public; git pin v5.0.0)
    ✗ observe-perceive does not import this repo
ICEBERG / ICEBURG = lineage predecessors, not runtime deps
```

## HTTP endpoints and environment variables

`api_server_resilient.py` (FastAPI) serves these routes (INSPECTED 2026-12-09). Every route except `/health` needs an API key, sent as the `X-API-Key` header.

| Route | Method | What it does |
|---|---|---|
| `/health` | GET | Health of the harness. No key needed. |
| `/metrics`, `/status`, `/alerts`, `/dashboard` | GET | Prometheus metrics text, health and status, Prometheus alert rules, Grafana dashboard JSON. |
| `/process` | POST | Runs one call record through the pipeline. The body is a JSON object; the reply carries `success` (false when the governance gate blocked the call; the HTTP status stays 200) and `result`. |
| `/batch` | POST | Runs a batch of call records. |
| `/ledger` | GET | The latest ledger entries (at most 10). |
| `/verify` | GET | Verifies the ledger. |

The server binds all interfaces (`0.0.0.0`), on `PORT` (default 9090).

| Variable | Read by | Meaning |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD` | the kernel's `scripts/bootstrap_ledger.py` only | The database owner's login. The harness and the server never read it, and with `FORTRESS_ENV=production` the ledger refuses to open in a process where the password is set. |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB` | harness and server | Defaults `localhost`, `5432`, `iceberg`. |
| `CLAUDE_API_KEY` | harness and server | Optional. Passed to the harness config for the Anthropic model sign-off. |
| `TWILIO_ACCOUNT_SID`, `TWILIO_API_KEY`, `TWILIO_API_SECRET` | harness and server | Optional. |
| `ICEBERG_API_KEYS` | server | Comma-separated `key:name` pairs. Required unless the dev switch is on. |
| `ICEBERG_ALLOW_INSECURE_DEV` | server | `1`, `true` or `yes` allows a made-up key and plain HTTP, for local development only. |
| `PORT`, `CERT_FILE`, `KEY_FILE` | server | Port (default 9090) and TLS files (defaults `./certs/cert.pem`, `./certs/key.pem`). |
| `BAYES_REDIS_URL`, `SENTINEL_REDIS_URL` | per-intent tally | Redis address; falls back to `redis://localhost:6379/0`. |
| `ICEBERG_LEDGER_RUNTIME_USER`, `ICEBERG_LEDGER_ATTESTATION_KEY` (or `_KEY_FILE`) | kernel ledger | Required by the kernel's ledger; the tests fill in defaults in `conftest.py`. See `DEPENDENCIES.md`. |
| `ICEBERG_LEDGER_RUNTIME_PASSWORD` | kernel ledger | Password of that restricted login. Required by the harness and the server. The bootstrap step sets it on the role. |
| `FORTRESS_ENV`, `ICEBERG_LEDGER_ANCHOR_PATH` | kernel | `FORTRESS_ENV=production` (set in the image) makes the ledger refuse to start without the anchor path, a writable file outside the database. |
| `GSA_REAL_CONNECTION_TESTS` | tests only | `1` runs the three tests that call the real Anthropic address. |

## Where the other READMEs are

| Folder | What it is | On the live path? |
|---|---|---|
| [`Domain/`](Domain/README.md) | State types for the standalone simulator. | No |
| [`Engines/`](Engines/README.md) | The reinforcement-learning trainer used by the simulator. | No |
| [`Model/`](Model/README.md) | Routing graph for the simulator. | No |
| [`Sim/`](Sim/README.md) | The simulator's step and batch loop. | No |
| [`gsa-governance-core/`](gsa-governance-core/README.md) | Frozen governance demo; nothing imports it. | No |
| [`iceberg/`](iceberg/README.md) | A separate subtree with its own tests, run by this repo's `iceberg` CI job (not by the `test` job). | No |
| [`DEPENDENCIES.md`](DEPENDENCIES.md) | Which kernel modules are not copied, the submodule pin history and run steps. | |

Apache-2.0.
