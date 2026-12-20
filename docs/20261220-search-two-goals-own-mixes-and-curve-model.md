---
date: 2026-12-20
audience: user
status: final
type: benchmark
project: evolvekit
read_time: 4 min
verified: 300 seeded studies on the 2 made-up two-goal problems, 3 budgets, 50 studies each, the search before and after on the same studies; the 2 variants and both together on the same 300 studies; random search and Optuna 5.1.0's multi-goal TPE and NSGA-II at the same number of application runs; no model was called and nothing was spent
not_verified: Picks and their final check as a goal (the tables moved a little, see below); three goals; goals in order; studies with AI help (not changed, see above); more than two problems; any real application
figures: 0
tables: 3
---

# Two goals: many weightings and a model that knows both goals

**Bottom line:** the two changes together take the search of a trade-off study from **63 % to 66 % of the best possible trade-off at about 37 combinations** (gain 3 points, range 0 to 5), from 76 % to 78 % at about 73 and from 84 % to 85 % at about 155 (within noise). Against Optuna's multi-goal TPE the gap at the small budget shrinks from 5 points to between 2 and 3. **The gap at about 37 combinations is not closed**: it is still there, just beyond the noise. At about 73 it is within noise now, and at about 155 evolvekit is level. The long budget did not get worse.

## What was tried

Both ideas are for studies that trade two or three measures and search without AI. Studies with AI help are bred as before (one mix a round, the model step ranks by one weighted score); a test shows it, and their own mixes are not measured. One-goal studies are untouched: a test pins three seeded one-goal runs to the proposals master made before this change (3f43447). Optuna stays out of evolvekit; it is only the benchmark's yardstick.

1. **A mix of its own for every combination.** Before, a round aimed at one mix of the two goals, and a small study has six rounds, so six mixes. Now each combination of a round aims at its own mix, spread over the whole trade-off, so one round already looks along all of it.
2. **A model that knows both goals.** The model step (`param_tpe`) used to call the best tenth of what was tried "good" by one weighted score. Now it calls "good" what lies on the best curve of the gains on both goals, and spreads the good set along that curve. This is the idea behind Optuna's multi-goal TPE, built into evolvekit (see the module docstring of `search/tradeoff_model.py`: Optuna passed the borrow-first check and was the default; the maintainer chose on 2026-12-20 to build instead).

Each was built behind an off-by-default switch, measured alone and together on the same studies, and the best was kept by a rule set beforehand: the highest share of the best trade-off at about 37 combinations, among the variants that are not measurably worse than today at about 73 and 155.

## What won

**Both together.** It is the only variant whose gain at the small budget is beyond the noise (0.03, range 0.00 to 0.05), and it is not worse than today anywhere. It is on by default now, for studies that trade measures. The two switches and the one-mix code path as a product option are gone; the benchmark reruns today's search by swapping the two small steps back in (`search_of_2026_12_14` in `benchmarks/search_quality/tradeoff.py`).

Two things to know about the choice:

- **The model alone is nearly as good.** At about 37 combinations it scores 0.65 against 0.66 for both, and at about 73 it is as good (0.78 for both). The difference between the two is far inside the noise, so the rule, not a measured superiority, picked "both".
- **The two ideas overlap.** With the model step ranking by the curve, the mix of a combination no longer steers that step: the mixes then steer only the choice of the parent. Both together was measured as it is, and that is what is kept. Many weightings alone did not help (0.01 at the small budget, within noise; slightly worse at about 73).

## How sure we are

**Verified:**
- Before and after ran on the same 300 studies; every range is a 95 % bootstrap interval paired by study. A test checks the kept tables of this report against the kept records (`results/tradeoff/records.jsonl` for before and after and the yardsticks, `variants.jsonl` for the variants).
- "Today" is the search of the 2026-12-14 report: rerun on the same studies, it gives the same shares as that report's "now" (0.63, 0.76, 0.84).
- The variants ran on the merge of the two variant branches, with the switches still in; the kept search is the same code with the switches taken away, and its shares equal the "both" variant's study for study.
- $0 spent.
- Optuna's TPE yardstick moved a little when it was rerun for this report: 0.70 at about 37 combinations in the 2026-12-14 report's records, 0.69 here (299 of the 300 studies differ, 152 of them at the same number of combinations). That is part of why "today minus Optuna TPE" is 5 points here and 6 there.

**Not verified:**
- **Chosen and measured on the same two problems** (as before). The 3-point gain at the small budget has a range from 0 to 5; it is partly fit to these problems.
- **Picks and their final check** were not a goal and moved a little: the checked pick still never said "use" wrongly (0 wrong "use" in 3 budgets), but of the picks that were truly right the check said "use" less often than with today's search: 0.43, 0.35 and 0.41 against 0.49, 0.48 and 0.47 at about 37, 73 and 155 combinations. At about 73 (the medium budget) that is 0.48 (0.39 to 0.57) down to 0.35 (0.26 to 0.43), 13 points, and the two ranges only just overlap. The change errs on the safe side (fewer "use", none wrong). A study of about 120 combinations sits between the medium and the long budget. Look at this next.
- **The claimed share grew more than the true share** (on `trade` at about 155, 1.01 claimed against 0.83 true; before 0.98 claimed): the curve says more than it shows.

## Evidence

**Table 1 - Share of the best possible trade-off, both problems together** (100 studies per row; "Change" is now minus today)

| Budget | Combinations | Today | Now | Change | Optuna multi-goal TPE | Today minus Optuna TPE | Now minus Optuna TPE | Random search |
|---|---|---|---|---|---|---|---|---|
| short | 37 | 0.63 | 0.66 | 0.03 (0.00 to 0.05) | 0.69 | -0.05 (-0.08 to -0.03) | -0.03 (-0.05 to -0.00) | 0.54 |
| medium | 73 | 0.76 | 0.78 | 0.02 (0.00 to 0.03) | 0.78 | -0.02 (-0.04 to -0.01) | -0.01 (-0.02 to 0.01) | 0.61 |
| long | 155 | 0.84 | 0.85 | 0.01 (-0.00 to 0.02) | 0.85 | -0.00 (-0.01 to 0.01) | 0.00 (-0.01 to 0.02) | 0.70 |

*What to see:* the gain is largest where it is needed, at the small budget, and nothing got worse. The gap to Optuna's TPE at about 37 combinations went from 5 points to 2 to 3, beyond the noise still; at about 73 it is within noise now; at about 155 evolvekit is level.

**Table 2 - The variants against today** (share of the best trade-off, both problems together, 100 studies per row)

| Budget | Method | Studies | Share of the best trade-off | Against evolvekit-today |
|---|---|---|---|---|
| short | evolvekit-today | 100 | 0.63 (0.62 to 0.65) |  |
| short | evolvekit-weightings | 100 | 0.65 (0.63 to 0.66) | 0.01 (-0.01 to 0.03) |
| short | evolvekit-model | 100 | 0.65 (0.63 to 0.67) | 0.02 (-0.00 to 0.04) |
| short | evolvekit-both | 100 | 0.66 (0.65 to 0.68) | 0.03 (0.00 to 0.05) |
| short | optuna-tpe | 100 | 0.69 (0.67 to 0.70) | 0.05 (0.03 to 0.08) |
| medium | evolvekit-today | 100 | 0.76 (0.75 to 0.77) |  |
| medium | evolvekit-weightings | 100 | 0.75 (0.73 to 0.76) | -0.01 (-0.03 to 0.00) |
| medium | evolvekit-model | 100 | 0.78 (0.77 to 0.79) | 0.02 (0.01 to 0.03) |
| medium | evolvekit-both | 100 | 0.78 (0.76 to 0.79) | 0.02 (0.00 to 0.03) |
| medium | optuna-tpe | 100 | 0.78 (0.78 to 0.79) | 0.02 (0.01 to 0.04) |
| long | evolvekit-today | 100 | 0.84 (0.84 to 0.85) |  |
| long | evolvekit-weightings | 100 | 0.84 (0.83 to 0.85) | -0.00 (-0.01 to 0.01) |
| long | evolvekit-model | 100 | 0.85 (0.84 to 0.86) | 0.01 (-0.00 to 0.02) |
| long | evolvekit-both | 100 | 0.85 (0.84 to 0.86) | 0.01 (-0.00 to 0.02) |
| long | optuna-tpe | 100 | 0.85 (0.84 to 0.85) | 0.00 (-0.01 to 0.01) |

*What to see:* many weightings alone are within noise at every budget, and slightly negative at about 73. The model alone is the better single idea. Both together is first at the small budget, the only variant beyond the noise there.

**Table 3 - The two problems apart, at the small budget** (50 studies each; evolvekit now minus today, and now minus Optuna's TPE)

| Problem | Now minus today | Now minus Optuna TPE | Today minus Optuna TPE |
|---|---|---|---|
| `trade` (gain on both, then a trade) | 0.02 (-0.02 to 0.06) | -0.03 (-0.06 to -0.00) | -0.05 (-0.10 to -0.01) |
| `tuned` (today's values best for the cost) | 0.03 (0.00 to 0.06) | -0.02 (-0.05 to 0.01) | -0.05 (-0.08 to -0.03) |

*What to see:* the gain shows on both problems, though on `trade` alone it is within noise. On `tuned` the gap to Optuna's TPE is within noise now.

**One thing that got worse, a little.** On `tuned`, where no combination truly beats today's values on both goals, the search says so wrongly for 0.12 points a curve at about 37 combinations (before 0.02), 0.4 at about 73 (before 0.32), and 0.8 at about 155 (before 1.8). Counting only gains beyond a point's own noise, as the page does, leaves 0.02, 0.06 and 0.0 (before 0.0, 0.02 and 0.18). The full table, with the picks, is `benchmarks/search_quality/results/tradeoff/summary.md`.

## What is next

- The small-budget gap to Optuna's TPE is not closed. One more round of tuning on the same two problems would fit them more; a third problem first is the better use of time. Whether that, or Optuna as an engine, is worth asking again is a decision for the maintainer, from this report.
- Look at why the check says "use" a little less often on the picks of the new search.

Earlier reports: [the two-goal benchmark](20261213-search-two-goals-benchmark.md) (2026-12-13), [the search improved](20261214-search-two-goals-improved.md) (2026-12-14) and [the pick and its final check](20261214-search-two-goals-picks.md) (2026-12-14).
