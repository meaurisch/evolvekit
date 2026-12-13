---
date: 2026-12-13
audience: user
status: needs-decision
type: benchmark
project: evolvekit
read_time: 2 min
decision: Merge the change that starts a study's search with a spread over the whole box of settings?
recommendation: yes
verified: The search-quality benchmark rerun on the same 750 seeded studies (5 made-up problems, 3 budgets, 50 studies each), before and after the change; random search and Optuna 5.1.0 at the same number of application runs; no model was called and nothing was spent
not_verified: Studies with more than one goal and studies of fewer than three rounds (the change is switched off there); studies with AI help; any real application; why 12 combinations is the right size beyond the two sizes tried
figures: 0
tables: 3
---

# Search quality: a spread first

**Bottom line:** the slow start is fixed on this benchmark. At about 30 combinations evolvekit's final pick is now **0.51 points short of the best, down from 0.60** (difference 0.08, range 0.03 to 0.13), and the gap to Optuna shrank from 0.10 points to **0.04 (range -0.01 to 0.09)**: no longer a measurable gap. At about 60 and 120 combinations evolvekit also gained 0.04 points; nothing got measurably worse.

## Your call

Merge the pull request (the alternative: keep the search as it was and accept the 0.10-point gap to Optuna on small budgets)? **Recommendation:** merge. The change is on for one-goal studies of three rounds or more, which is what the benchmark measured, and off everywhere else.

## What changed

1. **A spread first.** A study that tunes values now spends its first 12 or so combinations spread evenly over the whole box of settings (rows of the run's Latin hypercube), before any step from today's values. Before, half of every round, the first included, were small steps around today's values. New key `search.spread_rounds`; a study sets it by itself (two rounds of 6, or one round of 12), other runs keep 0.
2. **The early stop does not count a spread round.** A spread round that finds nothing better says nothing about whether the steps have stopped, because none was taken. Without this second part the spread made the already-tuned solver worse: the search was called settled one or two rounds sooner.

The cause of the slow start was a guess in the first report. The benchmark now supports it: the same seeds with only this change close most of the gap.

## How sure we are

**Verified:**
- Same 750 studies, same seeds, same cases before and after; "before" is the kept result of pull request 104. Every range is a 95 % bootstrap interval over the studies, paired by study.
- Random search and Optuna were run again with the runs the new search used, so the comparison stays at an equal budget.
- Two sizes of spread were tried at the short budget before choosing: 6 combinations (one round) did not close the gap to Optuna (0.09, range 0.03 to 0.15); 12 did (0.02, range -0.03 to 0.07 in that trial).
- 750 studies in about 25 minutes on 6 cores; $0 spent.

**Not verified:**
- **More than one goal.** The change is switched off for studies with goals in order or a trade-off: the benchmark has one-goal problems only, and the trade-off tests showed a spread changes what such a small search finds.
- **Studies of fewer than three rounds.** Switched off: a spread would be half of such a search or all of it.
- **Real cases.** Made-up problems only. The real run folders were not seen and will not be.
- The size (12) was chosen on this benchmark, so the short-budget gain is slightly flattered: the choice and the measurement use the same studies.

## Evidence

"Short of the best" is the percentage points between the true gain of the final pick and the most there was to gain. Lower is better.

**Table 1 - All five problems together, as a study runs** (250 studies per row; points short of the best)

| Budget | Combinations | evolvekit before | evolvekit after | Change (95 % range) | Optuna | After minus Optuna | After minus random |
|---|---|---|---|---|---|---|---|
| short (4 h) | 35 | 0.60 | 0.51 | -0.08 (-0.13 to -0.03) | 0.48 | +0.04 (-0.01 to 0.09) | -0.13 (-0.18 to -0.08) |
| medium (8 h) | 66 | 0.40 | 0.35 | -0.04 (-0.09 to 0.00) | 0.38 | -0.03 (-0.07 to 0.01) | -0.21 (-0.25 to -0.17) |
| long (16 h) | 122 | 0.28 | 0.24 | -0.04 (-0.08 to -0.01) | 0.35 | -0.11 (-0.14 to -0.07) | -0.28 (-0.31 to -0.24) |

*What to see:* the "Change" column is below zero at every budget, and "After minus Optuna" at the short budget now includes zero. The plan's target (at least as good as the better of random search and Optuna) is now met at all three budgets within the noise.

**Table 2 - Per problem, short budget** (50 studies per row; points short of the best)

| Problem | Before | After | Change (95 % range) | After minus Optuna |
|---|---|---|---|---|
| `ridge` (settings that work together) | 0.87 | 0.53 | -0.34 (-0.51 to -0.19) | +0.03 (-0.12 to 0.17) |
| `many` (twenty settings, four matter) | 0.43 | 0.34 | -0.09 (-0.19 to 0.01) | +0.09 (0.01 to 0.15) |
| `far` | 0.50 | 0.50 | 0.00 (-0.12 to 0.12) | +0.03 (-0.12 to 0.18) |
| `mature` (already tuned, noisy) | 1.10 | 1.14 | +0.04 (-0.05 to 0.13) | +0.01 (-0.10 to 0.11) |
| `nothing` (nothing to gain) | 0.08 | 0.05 | -0.03 (-0.07 to 0.00) | +0.02 (-0.01 to 0.05) |

*What to see:* `ridge` is where the search lost most, and where it gained most: it was 0.26 points behind random search there, and is now level with it and with Optuna. `many` improved but Optuna is still ahead by 0.09. `mature` did not improve; before, evolvekit beat Optuna there by 0.12, now the two are level.

**Table 3 - Side effects** (evolvekit as a study runs, all five problems)

| Budget | Ended early, before | Ended early, after | Cost of ending early, before | After | Application runs, before | After |
|---|---|---|---|---|---|---|
| short | 96 of 250 | 86 of 250 | 0.03 | 0.01 (0.00 to 0.02) | 157 | 175 |
| medium | 79 of 250 | 80 of 250 | 0.03 | 0.03 (0.01 to 0.04) | 318 | 331 |
| long | 183 of 250 | 192 of 250 | 0.07 | 0.04 (0.03 to 0.06) | 606 | 612 |

*What to see:* a short study now uses about 11 % more of its planned runs, because fewer searches end early; it stays inside the hours it was given. The early stop costs less than before at the short and long budgets. On `mature` at the long budget it still costs 0.14 points (0.08 to 0.20), down from 0.25.

## What is next

The early stop on an already-tuned solver (still 0.14 points at the long budget), then the claimed gain (still about 1.5 times the truth on `mature`: 1.18 % claimed, 0.80 % true at the long budget). Both are in the first report's Table 5.

Sources: `benchmarks/search_quality/results/` (after); the same folder at commit 0758d0c (before); first report [20261210-search-quality-benchmark.md](20261210-search-quality-benchmark.md).
