---
date: 2026-12-13
audience: user
status: needs-decision
type: benchmark
project: evolvekit
read_time: 3 min
decision: For studies with two goals, improve evolvekit's own search of a trade-off first (and measure again), instead of adding Optuna's multi-goal TPE as an engine now?
recommendation: yes
verified: 300 seeded studies on 2 made-up two-goal problems with a known best curve, 3 budgets, 50 studies each; evolvekit's real study runner for a trade-off, with and without the spread at the start; random search and two Optuna 5.1.0 samplers at the same number of application runs; no model was called and nothing was spent
not_verified: Picking a point and its final check on held-back cases; three goals; goals in order; studies with AI help; more than two problems; any real application
figures: 0
tables: 3
---

# Search quality with two goals

> **Since this report** (2026-12-14): the trade-off search was improved; see [20261214-search-two-goals-improved.md](20261214-search-two-goals-improved.md). The kept results now hold the search before and after; "evolvekit" below is "evolvekit-before" there, and the 12-combination spread of Table 2 is one of the variants tried.

**Bottom line:** with two goals evolvekit's search finds **59 % of the best possible trade-off at about 36 combinations, 74 % at about 71 and 83 % at about 158**. That is clearly better than random search and than the sampler Optuna picks by default for several goals. Optuna's other sampler (multi-goal TPE) is ahead: **by 10 points at the small budget** (range 7 to 13), 4 at the medium and 2 at the large. One weak spot showed up: on a solver whose settings are already the best for one goal, evolvekit's curve says a few points beat today's values on both goals, and none of them does.

## Your call

Improve evolvekit's own trade-off search first and measure again (the alternative: add Optuna's multi-goal TPE as an optional engine for trade-off studies, about 2 sessions)? **Recommendation:** improve first. This is where the one-goal search stood before the spread at the start: 0.10 behind Optuna on small budgets, and one change closed most of it. Two candidates are already measured or visible below. If the gap at the small budget is still there after that, Optuna for trade-offs becomes the better answer, because your real cases are near 30 combinations.

## What "share of the best trade-off" means

With two goals there is no best combination, only a best curve: the combinations no other beats on both goals at once. Each made-up problem has formulas, so that curve is known exactly. A method hands in its own curve. Its mark is the area its curve really covers, as a share of the area the best curve covers. 100 % is the best possible curve. Only true gains count; what a method merely claims counts for nothing.

## How sure we are

**Verified:**
- Every number comes from `benchmarks/search_quality/results/tradeoff/records.jsonl` (1,500 records: 300 studies, 5 methods), made by `python -m benchmarks.search_quality.tradeoff`. A test checks that the kept tables are what the kept records say.
- evolvekit's side is a real study with two measures: the automatic plan, the compiled run, the search with its early stop for trade-offs, and the curve the study writes (`tradeoff.json`).
- Equal budget: the other methods get exactly the application runs evolvekit's search used in the same study.
- Every range is a 95 % bootstrap interval over the studies, paired by study where methods are compared.
- 300 studies in about 2 minutes on 6 cores; $0 spent.

**Not verified:**
- **Picks and their final check.** The benchmark stops at the curve. Picking a point and checking it on held-back cases is not measured.
- **Only two problems.** One where today's values are poor on both goals (`trade`), one where they are already the best for the cost (`tuned`). The one-goal benchmark has five.
- **"Says better on both" counts any gain above zero.** The study page shows each point's noise beside its gain, so a careful reader would discount some of these. How many was not measured.
- The real run folders were not seen and will not be.

## Evidence

**Table 1 - Share of the best possible trade-off, both problems together** (100 studies per row; higher is better)

| Budget | Combinations | evolvekit | evolvekit with the spread | Optuna, multi-goal TPE | Optuna, default (NSGA-II) | Random search | evolvekit minus Optuna TPE |
|---|---|---|---|---|---|---|---|
| short (4 h) | 36 | 0.59 | 0.62 | 0.69 | 0.54 | 0.53 | -0.10 (-0.13 to -0.07) |
| medium (8 h) | 71 | 0.74 | 0.72 | 0.78 | 0.62 | 0.61 | -0.04 (-0.06 to -0.03) |
| long (16 h) | 158 | 0.83 | 0.82 | 0.85 | 0.74 | 0.70 | -0.02 (-0.03 to -0.01) |

*What to see:* evolvekit is 5 to 13 points ahead of random search and of Optuna's default at every budget. Optuna's TPE is ahead of evolvekit, most at the small budget. Optuna's default sampler is no better than random search here: it needs more combinations than a study has.

**Table 2 - Would the spread at the start help a trade-off study?** (evolvekit with the spread minus evolvekit without; share, with 95 % range; 50 studies per cell)

| Budget | `trade` | `tuned` |
|---|---|---|
| short | +0.06 (0.01 to 0.11) | 0.00 (-0.03 to 0.03) |
| medium | -0.01 (-0.04 to 0.02) | -0.02 (-0.04 to 0.00) |
| long | -0.02 (-0.04 to 0.01) | -0.02 (-0.03 to 0.00) |

*What to see:* it helps at the small budget where there is a gain on both goals to find, and costs about 2 points at the larger budgets. It does not close the gap to Optuna's TPE (still 0.07 behind at the small budget). It stays switched off for trade-off studies; switching it on only for small budgets is one of the two candidates.

**Table 3 - Points said to beat today's values on both goals, on `tuned`, where none can** (50 studies per row)

| Budget | Method | Studies with at least one such point | Such points per curve | Points on the curve |
|---|---|---|---|---|
| short | evolvekit | 30 of 50 | 1.5 | 14.9 |
| short | evolvekit with the spread | 1 of 50 | 0.0 | 13.3 |
| short | Optuna TPE | 7 of 50 | 0.2 | 9.3 |
| long | evolvekit | 44 of 50 | 4.6 | 42.6 |
| long | evolvekit with the spread | 14 of 50 | 1.0 | 42.6 |
| long | Optuna TPE | 27 of 50 | 0.8 | 15.7 |

*What to see:* evolvekit's local steps around today's values produce points that measure a hair better on both goals by luck. About one point in ten on its curve is such a false "better on both". With the spread there are far fewer. This is the second candidate: do not show a point as better on both unless both gains are beyond the noise.

On `trade`, where real gains on both goals exist, the point evolvekit suggests as "the bend" was truly better on both goals in every study that had one (44 of 50 at the short budget, 50 of 50 at the long), on average 4.4 % on cost and 2.8 % on the second measure at the short budget.

## What is next

1. Decide the question above.
2. If improving first: try the spread for trade-off studies at small budgets only, and the noise rule for "better on both"; measure both with this benchmark.
3. Add picks and their final check to the benchmark, so the whole path to an answer is measured, as it is for one goal.

Sources: `benchmarks/search_quality/tradeoff.py`, `benchmarks/search_quality/results/tradeoff/`; one-goal reports [20261210-search-quality-benchmark.md](20261210-search-quality-benchmark.md), [20261213-search-spread-first.md](20261213-search-spread-first.md), [20261213-search-early-stop.md](20261213-search-early-stop.md), [20261213-search-claimed-gain.md](20261213-search-claimed-gain.md).
