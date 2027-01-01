# External dependencies (not vendored on purpose)

This repo is the IVR/Iceberg side, extracted out of `sentinel_os`. It is not
meant to run standalone. It depends on the following modules from the
`sentinel_os` kernel repo, which are deliberately NOT copied in here --
one copy of the kernel, not two that can quietly drift apart:

- episode
- event_v1
- canonical_fields  (imported by `twilio_log_ingestion.py`, `sentinel_core.py`)
- cassette_interface, cassette_loader, cassette_schema, cassette_capabilities, cassette_forensics
- governance/ (ledger_postgres, etc.)
- governance_decider  (base class of this repo's ClaudeGovernanceDecider)
- governance_loop_guard  (`PipelineStateEngine`, imported by `production_harness.py`)
- governor_injection_defense
- ai_cost_tracking
- queue_schema
- circuit_breaker, operational_resilience, api_key_auth, tracing
- array_ops

The kernel is pinned as a **git submodule** at `vendor/sentinel_os` (2026-09-03).
`conftest.py` appends `vendor/sentinel_os/sentinel_os` to `sys.path`, so
`pytest` needs no `PYTHONPATH`. See "Running it" below.

Minimum kernel: the pinned `vendor/sentinel_os` commit must include the ledger's conservation boundary
(`append_decision(..., episode=)`, sentinel_os PR #85). `governed_pipeline.py` passes `episode=`; an older
kernel rejects that argument, so every write would fail closed until the submodule pin is bumped.

Pinned (2027-01-01, second move that day): sentinel_os `bc32cf4`, the merge commit of sentinel_os PR #228 on its `main`. It pins CNS v5.0.0, the same pin as this repo's `requirements.txt`. The move brings in everything merged there after `d47911b`: in production the ledger refuses to open beside the database owner's login, which is why this service now has a bootstrap step (see "Running it in production"); contract, deletion and disclosure records are signed; and a refused cassette swap leaves the old cassette governing. It moved the IVR cassette's code hash, so `cassettes/ivr_cassette.py` went from 2.0.12 to 2.0.14 in the same commit (2.0.13 is the kernel's own IVR label). The warning below about stopping every old copy first applies to this move too: this kernel also writes row kinds the old one does not know.

Earlier pin (2027-01-01): sentinel_os `d47911b`, the merge commit of sentinel_os PR #221 on its `main`. It pins CNS v5.0.0, the same pin as this repo's `requirements.txt`, and DIT `d4761d4` (13.2.1). The move brings in everything merged to sentinel_os `main` after 2026-12-20: the ledger checks its triggers, its runtime account and its head anchor at every start, signs every cassette binding, and reports a row that should name someone and does not. It moved the IVR cassette's code hash, so `cassettes/ivr_cassette.py` went from 2.0.11 to 2.0.12 in the same commit.

**Deploying this pin: stop every copy of the old version before starting the new one.** The new kernel writes a row kind the old one does not know (`binding_attestation`), so an old copy still running, or a rollback, reports a content hash mismatch on a ledger that is intact. `k8s/deployment.yaml` uses `strategy: Recreate` for this. Anyone who verifies this ledger, or a copy of it, with older kernel code upgrades first.

Earlier pin (2026-12-30): sentinel_os `f7d14ba`, the kernel of `70a09a4` with only its CNS pin moved to v5.0.0. Its `sentinel_os/requirements.txt` pins CNS v5.0.0, the same pin as this repo's `requirements.txt`: two different `cns` pins in one install is a pip conflict. No kernel code differs, so the IVR cassette's code hash is unchanged and its version stays 2.0.11. The commit reaches sentinel_os `main` through a merge; kernel changes merged there after 2026-12-20 are not taken here.

Earlier pin (2026-12-23): sentinel_os `70a09a4`, the commit that moves its CNS pin to v4.5.1. Its `sentinel_os/requirements.txt` pins CNS v4.5.1, the same pin as this repo's `requirements.txt`: two different `cns` pins in one install is a pip conflict. The move also brings in everything merged to sentinel_os `main` between 2026-12-04 and 2026-12-20. It moved the IVR cassette's code hash, so `cassettes/ivr_cassette.py` went from 2.0.8 to 2.0.11 in the same commit (2.0.9 and 2.0.10 are the kernel's own IVR labels).

Earlier pin (2026-12-04): sentinel_os `c9e75c3`, the merge commit of sentinel_os PR #165 (removes `rl` from the kernel, ledger DR-G4-020) on its `main`. Its `sentinel_os/requirements.txt` pins CNS v4.4.0, the same pin as this repo's `requirements.txt`. Moving the pin moved the IVR cassette's code hash, so `cassettes/ivr_cassette.py` went from 2.0.5 to 2.0.7 in the same commit (2.0.6 is the kernel's own IVR label).

Earlier pin (2026-12-02): sentinel_os `28bb32c`, the merge commit of sentinel_os PR #153 (move its CNS pin to v4.4.0) on its `main`. Its `requirements.txt` pins CNS v4.4.0, the same pin as this repo's `requirements.txt`; with the earlier pin below, `pip install -r requirements.txt` failed on two different `cns` pins once this repo moved to v4.4.0.

Earlier pin (2026-11-30): sentinel_os `155c663`, a commit of sentinel_os PR #150 (move its CNS pin to v4.3.0), merged to its `main` with a merge commit (`af0da76`), so the commit is on `main`. Its `requirements.txt` pins CNS v4.3.0, the same pin as this repo's `requirements.txt`; a `130d8d2` submodule pinned CNS v4.1.0 and made `pip install -r requirements.txt` fail on two different `cns` pins. The previous pin was sentinel_os `130d8d2`, the head of its `main` (2026-11-20), with Conservation_Kernel `cc42d3f`. Both include PR #85, PR #88 (a source
root registers only when the observed events reproduce the Episode) and the 2026-11-14 ledger boot lock. Pin only
commits that are on the kernel's `main`. The previous pin, `e97683c`, broke that rule: it was the pre-rewrite merge
commit of sentinel_os PR #96 and is on no branch (GitHub still served it by SHA), and it pinned CNS v2.3.0, so
`pip install -r requirements.txt` failed on two different `cns` pins. Earlier pins: `5e9a8a3` (2026-10-29) and
`3cc0452`, a branch commit that a squash merge left off `main`.

Moving the pin can move the IVR cassette's code hash (the kernel's `cassette_capabilities.py` and other shared
governance modules are hashed with it), and a ledger refuses a known cassette version with a new code hash. Bump
`cassettes/ivr_cassette.py`'s version in the same commit as the pin when that happens.
The IVR cassette's code hash also covers this repo's `rl_capability.py` and `telephony_capability.py`,
which its contract comes from: the cassette names them in `CODE_HASH_MODULES` and `governed_pipeline._safe_code_hash`
folds their source into the kernel's hash (since 2.0.8). An edit to either needs a version bump too.

This kernel enforces `authorized_by` attestation by default: a ledger refuses to start without
`ICEBERG_LEDGER_ATTESTATION_KEY` (or `_KEY_FILE`). Production must supply one:
`docker-compose-prod.yml` refuses to start without it, and `k8s/` needs it in the secret or as a mounted
file. The test suite generates a random key per session in `conftest.py` when none is configured.

## Running it in production

```
git submodule update --init
mkdir -p certs                 # cert.pem and key.pem, readable by uid 1000
export POSTGRES_PASSWORD=... ICEBERG_LEDGER_RUNTIME_PASSWORD=... ICEBERG_API_KEYS=key:name
export ICEBERG_LEDGER_ATTESTATION_KEY=...   # openssl rand -hex 32, once, then keep it
export CLAUDE_API_KEY=...      # without it every call that needs governance is blocked
docker compose -f docker-compose-prod.yml run --build --rm ledger-bootstrap
docker compose -f docker-compose-prod.yml up -d --build
```

**The bootstrap step** is the only thing that uses the database owner's login. It creates the ledger table, its
append-only triggers and the restricted account the service runs as, prints a record of what it changed, and exits. Run
it before the first start, before the first start of a new version, after a restore, and to change the runtime password.
`up` does not run it. It is safe to run again. Use `--rm`, or the finished container stays on the host with the owner
password in its settings. A service started on a database nobody set up answers `/health` with 503 and logs the command
to run; run the bootstrap, then restart the service. On Kubernetes the step is `k8s/ledger-bootstrap-job.yaml`, with the
owner's password in a secret of its own.

**Upgrading a deployment whose service held the owner password** (any version before this one):

1. Stop every copy of the service, verify the ledger with the old version, and back up the database and the anchor.
2. Take `POSTGRES_USER` and `POSTGRES_PASSWORD` out of the service's environment (the files here no longer set them). On
   Kubernetes, move the password from `iceberg-secrets` to `iceberg-ledger-owner`.
3. Change the owner password in the database itself: the old service held it, so treat it as known.
4. Run the bootstrap and read the `review` list it prints: accounts, triggers and functions it did not create. An
   intruder who had the old service could have left one.
5. Start the new version, then check `/verify`.

Going back to the old version gives the service the owner login again, and the old version reports the new row kinds as
tampering on an intact ledger.

What this stops: whoever takes over the service can no longer change or delete a ledger row or switch its protections
off. What it does not stop: they can still add false rows and sign them, because the service holds the signing key and
the anchor file. See the kernel's `docs/architecture/OUTSTANDING_SEPARATE_SIGNER_v1.md`.

Keep the passwords and the signing key: a new signing key on an old ledger is a key rotation (the kernel's
`DEPLOYMENT.md`, "Key rotation"). Back up the `ledger_anchor` volume with the database. The ledger refuses to start when
the two disagree, and when the anchor is missing on a ledger that already has rows; the recorded way on is the
kernel's `scripts/accept_and_reseal_anchor.py`. That includes a ledger first written without an anchor.

Kubernetes needs the three secrets in `k8s/secret.yaml.example` and a Postgres of its own. The pods share one volume for
the anchor. `k8s/pvc.yaml` asks for `ReadWriteOnce`, which only lets pods on one node mount it: with more than one node,
use a storage class that offers `ReadWriteMany`, or keep the pods on one node.

## Corrections (2026-08-05)

`ai_cost_tracking` was listed as this repo's own file and a copy was
vendored here. It is a kernel module: `governance_decider.safety_check`
in the kernel imports it, so the kernel cannot ship without it. The
vendored copy is byte-identical today and is being removed, because two
copies of a pricing table are two answers to "what did that decision
cost".

`sentinel_core`, `metrics_prometheus` and `grafana_dashboard` were listed
as kernel modules. They are not. All three are explicitly Iceberg/
telephony-shaped (SentinelCore requires the telephony_ingest and
routing_topology capabilities; the metrics and dashboard modules export
queue wait times and abandonment rates), so they leave the kernel with
the rest of the IVR mission and belong to this repo.

Also dropped entirely, not carried forward: `gallm_coordinator.py` --
zero importers anywhere in the original repo.

## Owed files delivered (2026-08-27)

The four IVR-shaped modules the wired code here imports but that were
missing from this checkout have been copied in:

| file | source it was copied from | state |
|---|---|---|
| `sentinel_core.py`        | `sentinel_os/sentinel_os/sentinel_core.py`         | byte-identical to source today (md5 `4dcd637f…`) |
| `metrics_prometheus.py`   | `sentinel_os/sentinel_os/metrics_prometheus.py`   | byte-identical (md5 `0f8e5dae…`) |
| `grafana_dashboard.py`    | `sentinel_os/sentinel_os/grafana_dashboard.py`    | byte-identical (md5 `2f8ed17e…`) |
| `observe_perceive_core.py`| `observe/sentinel_os/observe_perceive_core.py` (identical in 5 locations) | byte-identical (md5 `32ab74f9…`) |

`observe_perceive_core` was never named in the list above -- that
omission is why its absence went unnoticed. It is imported by
`production_harness.py` and `iceberg_complete_simulator.py`. It was
deliberately removed from the kernel in sentinel_os commit `e50edc3`
("moved to observe/imports/…"), so it is *not* coming back from the
kernel; this repo now carries it. Its only non-stdlib import is
`twilio_log_ingestion` (already here).

Note -- two copies for now: the kernel still carries `sentinel_core`,
`metrics_prometheus`, and `grafana_dashboard` (its own
`production_harness.py` / `api_server_resilient.py` and ~9 kernel test
files still import them). Removing the kernel's copies is a separate
sentinel_os task with its own test burden; this repo does not depend on
those kernel copies any more.

## `governance/` package (2026-08-27)

`governance/__init__.py` was removed. It made `governance/` a *regular*
package that shadowed the kernel's `governance/` package on `sys.path`,
so `from governance.ledger_postgres import …` (and `drift_core_v1`,
`self_heal_v1`, `log_rotation_v1`) could not resolve -- the production
spine and two test files did not import at all. With the `__init__.py`
gone, `governance.*` resolves to the kernel package as intended.

`governance/perceive_gate.py` is left in place but is **orphaned and was
already broken**: it imports `governance_contracts` from a hard-coded
`../../../observe-perceive` path that does not exist here, and nothing
imports `perceive_gate`. Whoever owns the PERCEIVE integration should
relocate it (e.g. to repo root as `perceive_gate.py`) or remove it.

## Received from the kernel (2026-09-03)

`telemetry_pipeline.py` and `Tests/test_telemetry_pipeline.py` came over from
`sentinel_os` in the kernel's IVR-scrub housekeeping pass (kernel PR #32
follow-up). It is an in-memory call-telemetry collector + drift/abandonment/
frustration reactor + an end-to-end simulation helper -- `CallMetric` carries
`caller_id` / `queue` / `wait_time` / `emotional_frustration`, and the reactor
emits queue abandonment rates. That is Iceberg/telephony-shaped by exactly the
test the DEPENDENCIES corrections above apply to `sentinel_core` /
`metrics_prometheus` / `grafana_dashboard`, so it belongs here, not in the
domain-blind kernel. It had one orphaned test in the kernel and no live
importer there.

Stdlib-only (no kernel imports); `python3 -m pytest Tests/test_telemetry_pipeline.py`
→ 4 passed with no `PYTHONPATH` set. Byte-identical to the kernel copy at
transfer (md5 `2dc9bf7cc030a7090b250cbd4c6d57c2`); the kernel copy is removed
in the same pass, so there is one copy, not two.

## Running it

```
git submodule update --init          # fetches vendor/sentinel_os at the pinned SHA
pip install -r requirements.txt       # = the kernel's requirements.txt + httpx<0.28
pip install "httpx<0.28"
# a local Postgres reachable as iceberg/iceberg (superuser)
python3 -m pytest Tests/
```

gives **127 passed, 0 errors** (2026-09-03; was "60 passed / 3 errors" on
2026-08-27, before the IVR island and `telemetry_pipeline` arrived and before
a local Postgres was assumed). `conftest.py` appends the kernel to `sys.path`
and provisions the `ledger_reader` runtime role against that Postgres.

CI (`.github/workflows/tests.yml`) does exactly this on every push/PR, plus a
`ruff check . --exclude vendor` hard gate.

`Tests/test_production_harness_breakers.py::test_real_*` exercise real
infrastructure with no mocks -- a real (failing) anthropic call with a bad
key, and a real restricted-role Postgres INSERT denial. The anthropic-call tests run only with `GSA_REAL_CONNECTION_TESTS=1`
(skipped otherwise); the Postgres tests pass wherever that Postgres exists.

To bump the kernel: `cd vendor/sentinel_os && git fetch && git checkout <sha>
&& cd ../.. && git add vendor/sentinel_os`, then re-run the suite -- the
transport/enum coupling the kernel repo warns about applies here too.

## `cns` (2026-09-11)

The rows this repo shares with the rest of the library now come from the
`CNS` package (public since October 2026) instead of copies carried here:

- `observe_perceive_core.py`: `CallOutcome`, `FrictionEvent`, `EmotionalState`,
  `CallPercept` from `cns.perception`. The engines (`ObserveCore`,
  `PerceiveCore`) stay here.
- `Domain/CallerState.py`: `DynamicState`, `CallerState` from `cns.caller`.

Both modules re-export the names, so every existing import in this repo
is unchanged. The copies removed were byte-identical to what was extracted
(the extraction was verified by syntax-tree hash). `gsa-governance-core/`
also carries classes that now live in `cns.governance`, but it is not on
the live path and is left alone under the freeze.


## Telephony pieces now owned here (2026-11-13)

Three telephony pieces that used to be imported from the kernel are now this repo's own files: `ivr_friction.py` (the friction rule), `telephony_capability.py` (the `telephony_ingest` contract, which registers itself with the kernel's validator on import) and `recommendation_impact.py` (queue-reordering shadow runs, with its tests). Nothing here needs them from the kernel any more. The kernel still ships its copies at the current pin, so this change works with both the old and the new kernel; a companion sentinel_os change removes them, after which the submodule pin can move forward. (2026-11-16: it has. sentinel_os PR #136 removed the kernel's copies, and the pin now sits past it.)


## The rl contract now owned here (2026-12-04)

`rl_capability.py` is this repo's own copy of the `rl` capability contract (`CAPABILITY_RL`, `ReinforcementLearning`), modelled on `telephony_capability.py`: it defines the name itself and registers the contract with the kernel's validator on import. `cassettes/ivr_cassette.py` imports it from there (version 2.0.5), so nothing here needs `rl` from the kernel any more (ledger DR-G4-020). The kernel still declares `rl` at the current pin, and registration leaves the kernel's entry in place, so this works with both the old and the new kernel. A companion sentinel_os change removes `rl` from the kernel; when the pin moves past it, the shared code hash moves, so bump the IVR cassette again (to a label neither repo has used) and regenerate `Tests/golden/process_call_golden.json`. (2026-12-04: it has. sentinel_os PR #165 removed `rl` from the kernel, the pin now sits at its merge `c9e75c3`, and the IVR cassette is 2.0.7.)
