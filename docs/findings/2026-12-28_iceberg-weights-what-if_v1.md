# Iceberg's uncalibrated numbers: a what-if test on made-up callers, 2026-12-28 (v1)

Facts only. Each fact is tagged: executed (run, result seen), inspected (read, not run), his statement (said or chosen by William N. King), or note only. Source: a working session of William N. King with Claude. Nothing here is a plan or a recommendation.

Scope: the `iceberg/` folder at GSA-815 main `0d5454e`. The test is stored as `iceberg/Validation/whatif_weights.py` and `iceberg/Validation/whatif_runner.py`.

## The question

`iceberg/ARCHIVE_NOTE.md` records that the model's weights are placeholders, not calibrated. No real call data exists, so they cannot be calibrated yet. The question tested here is narrower: if one of these numbers were different, would the ranking of trouble spots change?

This test cannot say what the right value of any number is.

## The numbers

19 numbers were found by reading the two model files. (inspected)

- 7 in `Aggregation/PathCongestion.py`: five distress weights, the stumble count scale, and the worst-caller weight (0.6).
- 10 in `Latent/LatentPayload.py` that apply to every caller: seven named constants and three numbers written inside the update step.
- 2 in `Latent/LatentPayload.py` that are each caller's starting traits: patience (0.5) and escalation rate (0.05).

## How the test works

- An invented call flow: six journeys, 16 stops that get a score (15 intent steps and the shared intent menu). (executed)
- Ten invented caller populations of 240 callers each. Every stop has an invented chance of a stumble and of running long. Callers differ in patience and escalation rate. All of it is seeded, so two runs give the same output. (executed: two runs compared, identical)
- The same callers go through the real `IntegrationLoop` for every variant. The stumbles and waits do not depend on any model number. (inspected)
- Each number is changed alone, by minus 50, minus 25, plus 25 and plus 50 percent. Two small whole numbers are changed by minus 1, plus 1 and plus 2. That is 74 variants, 740 runs. (executed)
- Each variant is a temporary copy of the two model files with exactly one number changed. The repository files are not written to. Three copies were compared with the original by hand: one changed line each. (executed)

## What running showed

Run on 2026-12-28, Python 3.13, torch 2.16.0, no GPU. All rows: executed.

"Agreement" is the Kendall rank agreement between the nudged ranking of the 16 stops and the unchanged ranking; 1.000 means the same order.

| Number (current value) | Runs | Agreement, mean | Agreement, worst | Top stop changed | Top three changed | Largest score shift |
|---|---|---|---|---|---|---|
| Starting patience (0.5) | 40 | 0.931 | 0.750 | 3 | 8 | 0.0958 |
| Free stumbles before escalation (1) | 30 | 0.945 | 0.850 | 1 | 5 | 0.0770 |
| Worst-caller weight (0.6) | 40 | 0.959 | 0.817 | 0 | 5 | 0.0936 |
| Distress weight: frustration (0.30) | 40 | 0.975 | 0.917 | 1 | 0 | 0.0809 |
| Starting escalation rate (0.05) | 40 | 0.976 | 0.917 | 1 | 0 | 0.0828 |
| Distress weight: stumble count (0.25) | 40 | 0.978 | 0.933 | 0 | 1 | 0.0418 |
| Stumble count scale (20) | 40 | 0.978 | 0.917 | 1 | 0 | 0.0836 |
| Stumbles forgiven per relief (1) | 30 | 0.991 | 0.950 | 0 | 2 | 0.0166 |
| Distress weight: memory (0.10) | 40 | 0.997 | 0.967 | 0 | 0 | 0.0096 |
| Memory gain per stumble (0.01) | 40 | 0.997 | 0.967 | 0 | 0 | 0.0096 |
| Relief rate (0.1) | 40 | 0.998 | 0.967 | 0 | 1 | 0.0113 |
| Distress weight: volatility (0.10) | 40 | 0.999 | 0.983 | 0 | 1 | 0.0170 |
| Volatility gain per stumble (0.005) | 40 | 1.000 | 0.983 | 0 | 0 | 0.0024 |
| Distress weight: trust lost (0.25) | 40 | 1.000 | 1.000 | 0 | 0 | 0.0015 |
| Trust loss per stumble (0.01) | 40 | 1.000 | 1.000 | 0 | 0 | 0.0015 |
| Trust overshoot cap (0.1) | 40 | 1.000 | 1.000 | 0 | 0 | 0.0002 |
| Stumble count cap (20) | 40 | 1.000 | 1.000 | 0 | 0 | 0.0000 |
| Felt-wait stretch (0.5) | 40 | 1.000 | 1.000 | 0 | 0 | 0.0000 |
| Wait scale in seconds (300) | 40 | 1.000 | 1.000 | 0 | 0 | 0.0000 |

- Across all 740 nudged runs, the top stop changed in 7 and the set of top three stops changed in 23. (executed)
- The count of call outcomes was the same in every run. In this made-up data every caller reached a resolution or a handoff. (executed)
- In the unchanged model the scores of the 16 stops ran from 0.062 to 0.287 across the ten populations. (executed)
- Three numbers changed nothing at all: the stumble count cap, the felt-wait stretch and the wait scale. (executed)
- The felt-wait stretch and the wait scale feed only the felt-wait number. `Aggregation/PathCongestion.py` does not read felt wait. (inspected)
- The longest invented journey has six steps, so no caller came near a stumble count of 20. (inspected)
- The two trust numbers moved a score by at most 0.0015. In the update step, trust falls by 0.01 times frustration per stumble. (executed for the shift; inspected for the formula)

## Limits

- The callers, the call flow and the trouble at each stop are invented. The result describes how the model behaves, not how real callers behave.
- One number was changed at a time. Two numbers changed together were not tested.
- A nudged distress weight was not rebalanced, so the five weights no longer add up to 1 in those runs.
- Changes larger than 50 percent were not tested.
- No caller hangs up and no caller is diverted in this data. Every caller starts at the same moment, because the loop has no staggered arrivals.
- Journeys are short (two to six steps). Numbers that only matter on long calls, such as the stumble count cap, had no chance to matter.
- The stored test finds each number by the wording of its line. If a line is reworded the test stops with a message instead of testing the wrong thing; it then needs its pattern updated.

## Decisions

- William N. King chose to run this what-if test, and to store the results together with the test. (his statement, 2026-12-28)
- No number was changed in the model. No decision is recorded here on any value. (note only)
