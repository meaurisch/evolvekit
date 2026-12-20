---
date: 2026-12-14
audience: user
status: final
type: benchmark
project: evolvekit
read_time: 3 min
verified: 300 seeded studies on the 2 made-up two-goal problems, 3 budgets, 50 studies each, before and after the change on the same studies; 21 variants tried on those studies first; random search and two Optuna 5.1.0 samplers at the same number of application runs; no model was called and nothing was spent
not_verified: Picking a point and its final check; three goals; goals in order; studies with AI help; more than two problems; any real application
figures: 0
tables: 3
---

# Two goals: the search improved

> **Since this report** (2026-12-14): the benchmark now goes on to the search's own pick and its final check; see [20261214-search-two-goals-picks.md](20261214-search-two-goals-picks.md). The tables below did not move. A later change to the same search is in [20261220-search-two-goals-own-mixes-and-curve-model.md](20261220-search-two-goals-own-mixes-and-curve-model.md); its "today" is this report's "now".

**Bottom line:** two changes to the search of a trade-off study take it from **59 % to 63 % of the best possible trade-off at about 36 combinations** (gain 4 points, range 1 to 7), from 74 % to 76 % at about 72 and from 83 % to 84 % at about 155. The gap to Optuna's multi-goal TPE shrinks from 10 points to 6 at the small budget, from 4 to 2 at the medium, and is within noise at the large. The false "better on both goals" points are almost gone. The small-budget gap is not closed.

## What changed

1. **A spread at the start, as one-goal studies have, but twice as large** (about 24 combinations, at most a third of the rounds). A curve has two ends to find.
2. **The shares of two search steps swapped.** Half of the new combinations now come from the model of everything tried so far, a quarter from a small step away from the round's best. Before, it was the other way round.

Both apply only to studies that trade measures and search without AI. One-goal studies are untouched.

## How sure we are

**Verified:**
- Before and after ran on the same 300 studies; every range is a 95 % bootstrap interval paired by study. Numbers are from `benchmarks/search_quality/results/tradeoff/records.jsonl`, and a test checks the kept tables against the kept records.
- 21 variants were tried first on the same studies: spread sizes, round shapes, operator mixes. The choice was the smallest change among the best group.
- $0 spent.

**Not verified:**
- **Chosen and measured on the same two problems.** The 4-point gain is partly fit to them. The one-goal spread had five problems behind it; this has two.
- **Picks and their final check** are still not in the benchmark.
- **The noise rule** below is measured, not built into the page.
- The real run folders were not seen and will not be.

## Evidence

**Table 1 - Share of the best possible trade-off, both problems together** (100 studies per row)

| Budget | Combinations | Before | Now | Change | Optuna multi-goal TPE | Now minus Optuna TPE | Random search |
|---|---|---|---|---|---|---|---|
| short (4 h) | 37 | 0.59 | 0.63 | +0.04 (0.01 to 0.07) | 0.70 | -0.06 (-0.09 to -0.04) | 0.54 |
| medium (8 h) | 73 | 0.74 | 0.76 | +0.02 (0.00 to 0.04) | 0.78 | -0.02 (-0.04 to -0.01) | 0.62 |
| long (16 h) | 154 | 0.83 | 0.84 | +0.01 (0.00 to 0.03) | 0.85 | -0.01 (-0.02 to 0.00) | 0.70 |

*What to see:* the gain is largest where it is needed, at the small budget, and nothing got worse. Optuna's TPE is still 6 points ahead there.

**Table 2 - What was tried, small budget** (share, both problems; "before" is 0.59)

| Variant | Share | Against before |
|---|---|---|
| Spread, 1 round (6 combinations) | 0.60 | +0.00 (-0.03 to 0.03) |
| Spread, 2 rounds (12 combinations) | 0.62 | +0.03 (0.00 to 0.06) |
| 9 rounds of 4 instead of 6 of 6 | 0.60 | +0.01 (-0.02 to 0.04) |
| 12 rounds of 3 | 0.59 | -0.00 (-0.04 to 0.03) |
| More local steps (70 %) | 0.53 | worse |
| Model share 50 %, no spread | 0.61 | within noise |
| **Model share 50 % and spread 2 rounds (chosen)** | 0.63 | +0.04 (0.01 to 0.07) |
| Model share 60 %, 70 %, 85 % with the spread | 0.64, 0.64, 0.64 | same as chosen, within noise |

*What to see:* neither change alone is clearly better than before; together they are. More rounds with fewer combinations each do nothing. Pushing the model share beyond 50 % adds nothing measurable, so the smallest change was taken.

**Table 3 - Points said to beat today's values on both goals on `tuned`, where none can** (per curve, 50 studies)

| Budget | Before | Now | Now, counting only gains beyond the point's own noise |
|---|---|---|---|
| short | 1.5 (in 30 of 50 studies) | 0.02 (1 of 50) | 0.00 (0 of 50) |
| medium | 2.6 (40 of 50) | 0.3 (12 of 50) | 0.02 (1 of 50) |
| long | 4.6 (44 of 50) | 1.8 (23 of 50) | 0.18 (5 of 50) |

*What to see:* the new search makes far fewer of these points, because fewer of its combinations are tiny steps around today's values. Reading a gain as real only when it is larger than the "±" the page already shows beside it removes nearly all of the rest. On `trade`, where real gains on both exist, that rule keeps 97 % of the true points (8.9 of 9.2 at the small budget).

## What is next

1. **The page could say it**: one sentence on the trade-off page such as "none is better than today on both, beyond the noise". The numbers are already in the run's file; this is page work, not search work.
2. **The small-budget gap of 6 points** needs a larger change than shares and spreads: every round searches under one weighting of the goals, and a study of 36 combinations has only six rounds. If your real two-goal studies stay near 30 combinations, Optuna's TPE as an optional engine is the remaining answer; at 70 or more the gap is 2 points or less.
3. Picks and their final check in the benchmark.

Sources: `benchmarks/search_quality/tradeoff.py`, `benchmarks/search_quality/results/tradeoff/`, `evolvekit/harness/compile.py` (`OPERATORS_TRADED`, `SPREAD_COMBINATIONS_TRADED`); the state before: [20261213-search-two-goals-benchmark.md](20261213-search-two-goals-benchmark.md).
