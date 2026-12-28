# Iceberg -- Tier 0-1 Verified Build

This folder is a separate subtree of [GSA-815](../README.md) (see its section 2). The root repository's CI runs its own `Tests/` folder in one job and this folder's tests in a separate job named `iceberg` (see `.github/workflows/tests.yml`), so a failing test here turns CI red. CI does not check the pass count below.

Fixed 2026-07-02: this file previously described features that were never
built (a "Governance envelope," "Dashboard server," "Unified client + CLI")
as if they were working parts of the system. They weren't, and as of this
writing several still aren't -- see SCORECARD.md for an honest, per-component
status instead of prose claims.

## Install

```
pip install -r requirements.txt
```

Five real dependencies: `pytest`, `hypothesis`, `numpy`, `torch`, `pydantic`.
That's it. (`requirements.txt` previously listed a different set entirely,
inherited from the original broken scaffold this project was rebuilt out
of -- see CHANGES.md for that history.)

## Run the test suite

```
pytest . -q
```

Or, from the full folder-structured repo rather than a flattened
distribution:

```
pytest Tests/ -q
```

**Expected result: 103 passed, none skipped** (2026-12-28, Python 3.13, torch 2.16.0, no GPU, after the 9 orphaned queue tests were removed; it was 112 on 2026-12-23; earlier counts are in
`ARCHIVE_NOTE.md` and `SCORECARD.md`). A skipped test fails the run (`Tests/conftest.py`). Without a CUDA device
`test_gpu_bayes.py`'s cross-device test checks the engine's fallback to the CPU; the comparison between a GPU and the
CPU has never been run in CI.

If you get collection errors instead, the most likely cause is a missing
dependency from the list above -- install first, not after.

## Note on runtime

The suite includes property-based fuzz testing (`test_latent_fuzz.py`,
thousands of Hypothesis-generated trajectories) and takes on the order of
two to three minutes, not seconds. In a short-timeout environment, that's a
real constraint worth knowing upfront, not a sign anything is broken. For a
fast smoke-test subset that skips the slow fuzz suite:

```
pytest . -q --ignore=test_latent_fuzz.py
```

## What this is

The verified, tested foundation of Iceberg, an IVR friction-reduction and
governance simulation platform. See `SCORECARD.md` for an honest,
tier-by-tier status of every component (proven, built-but-disconnected,
spec-only, not started). See `CHANGES.md` for the full history of what was
found broken and fixed, in order. See
`Validation/TIER_0_1_VALIDATION_REPORT.md` for large-scale (250,000
synthetic calls, 2,000,000+ steps) population-level stress testing beyond
what the unit test suite alone covers.

## What this is not

Not a complete, deployable application. `Main.py` and any dashboard/admin
layer are pre-existing, out of scope, and still broken -- see SCORECARD.md
Tier 6 for exactly what that means and why it was never touched.
