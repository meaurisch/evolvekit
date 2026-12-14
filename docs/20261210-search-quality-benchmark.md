---
date: 2026-12-10
audience: user
status: needs-decision
type: benchmark
project: evolvekit
read_time: 3 min short, 10 min full
decision: Leave Optuna out as a search engine for now, and fix the three weak spots of evolvekit's own search instead?
recommendation: yes
verified: 750 seeded studies on 5 made-up problems with known best answers, 3 budgets, 50 studies each; evolvekit's real study runner and final check, random search and Optuna 5.1.0 at the same number of application runs; no model was called and nothing was spent
not_verified: Problems with two goals (the trade-off search is not on master); studies with AI help; the screen; failing runs; Optuna samplers other than its default; any real application
figures: 0
tables: 5
---

# Search quality: evolvekit against random search and Optuna

> **2026-12-13:** the numbers below are of the search as it was (results at commit 0758d0c). The first weak spot, the slow start, has been worked on since: see [20261213-search-spread-first.md](20261213-search-spread-first.md). `benchmarks/search_quality/results/` now holds the rerun.

**Bottom line:** on this benchmark Optuna does not beat evolvekit's search. With few combinations (about 31) Optuna ends **0.10 points nearer the best** (range 0.05 to 0.16); at about 63 the two are **level** (0.01, range -0.04 to 0.06); at about 121 evolvekit is **0.06 points nearer** (range 0.02 to 0.10). Both beat random search once the budget is not tiny. evolvekit's search has three weak spots, all measured here: a slow start on small budgets, an early stop that gives up real gains on a noisy, already-tuned solver, and a claimed gain that is 1.6 to 1.9 times the truth where gains are small. The final check holds: it said "use" for a change with no gain in 3 of 150 studies.

## Your call

Leave Optuna out as a search engine for now, and spend the next sessions of stage 2 on the three weak spots in Table 5 (the alternative: add Optuna as an optional engine for small budgets, about 2 sessions, for a gain of 0.10 points that only exists below about 60 combinations)? **Recommendation:** leave it out, fix the start of the search first, and measure again with this benchmark; keep Optuna in the benchmark as the yardstick. Decide again when the two-goal problems are in, because that is where Optuna has samplers evolvekit has no answer to yet.

## How sure we are

**Verified:**
- Every number below comes from `benchmarks/search_quality/results/records.jsonl` (4,500 records: 750 studies, 2 arms, 3 methods), made on 2026-12-10 by `python -m benchmarks.search_quality` on Python 3.12 with Optuna 5.1.0. A test checks that the kept tables are what the kept records say.
- evolvekit's side is the engine's own: a real study folder, the app's automatic plan, the compiled run, the search with its early stop, and the final check on held-back cases. Only the application's runs are answered in-process, and the clock is the benchmark's.
- The budget is equal in application runs: random search and Optuna get exactly the runs evolvekit's search used in the same study (the starting point and the noise check included).
- "True gain" is exact: each problem is a formula, so what a combination gains on unseen cases is known without noise.
- Every range is a 95 % bootstrap interval over the studies; methods are compared on the same studies (same cases).

**Not verified:**
- **Two goals.** The plan asks for one-goal and two-goal problems. The search of a trade-off is in the unmerged pull requests 94 to 101, so this benchmark is built on master and has one-goal problems only. Adding two-goal problems needs that stack merged.
- **AI help.** A study with AI help calls a real model for 30 % of its combinations. That costs money, so it was not run. A settings study without AI help calls no model at all, and that is what was measured.
- **Whether made-up problems look like the real cases.** Five problems, built to cover: far from the best, settings that work together, an already-tuned noisy solver, nothing to gain, many settings. The real run folders were not seen and will not be.
- **The cause of the slow start** (Table 5, row 1) is inferred, not measured: the benchmark shows where the search loses, not why.
- Not covered: the screen (six or more cases), several runs per case, failing runs, guardrails, constraints, and Optuna samplers other than its default (TPE).

Run: 750 studies in 23 minutes on 6 cores; $0 spent; no figures (the plotting tool `orplot` is not installed on this computer).

## Evidence

"Short of the best" is the percentage points between the true gain of the combination a method ended on and the most there was to gain. Lower is better; 0 means the known best was found. The most there is to gain is 5.96 % (`far`), 3.43 % (`many`), 2.18 % (`ridge`), 1.38 % (`mature`) and 0 % (`nothing`).

**Table 1 - All five problems together, as a study runs today** (250 studies per row; points short of the best, with 95 % range)

| Budget | Combinations tried | evolvekit | Optuna | Random search | evolvekit minus Optuna | evolvekit minus random |
|---|---|---|---|---|---|---|
| short (4 h) | 31 | 0.60 (0.56 to 0.64) | 0.49 (0.46 to 0.53) | 0.64 (0.61 to 0.67) | +0.10 (0.05 to 0.16) | -0.05 (-0.10 to 0.01) |
| medium (8 h) | 63 | 0.40 (0.36 to 0.43) | 0.39 (0.35 to 0.42) | 0.55 (0.53 to 0.58) | +0.01 (-0.04 to 0.06) | -0.16 (-0.20 to -0.12) |
| long (16 h) | 121 | 0.28 (0.26 to 0.31) | 0.34 (0.31 to 0.38) | 0.52 (0.49 to 0.54) | -0.06 (-0.10 to -0.02) | -0.23 (-0.27 to -0.19) |

*What to see:* the last two columns. Below zero means evolvekit is nearer the best. Optuna is ahead only on the short budget; on the long one evolvekit is ahead. The plan's target ("at least as good as the better of the two") is met at medium and long and missed at short.

**Table 2 - evolvekit minus Optuna, per problem** (50 studies per cell; points, with 95 % range; below zero: evolvekit nearer the best)

| Problem | short | medium | long |
|---|---|---|---|
| `far` | +0.04 (-0.12 to 0.19) | -0.18 (-0.30 to -0.05) | -0.22 (-0.33 to -0.10) |
| `ridge` | +0.36 (0.20 to 0.55) | +0.10 (-0.05 to 0.27) | 0.00 (-0.12 to 0.13) |
| `many` | +0.17 (0.09 to 0.27) | +0.03 (-0.04 to 0.10) | 0.00 (-0.05 to 0.06) |
| `mature` | -0.12 (-0.20 to -0.03) | +0.07 (-0.02 to 0.15) | -0.01 (-0.12 to 0.10) |
| `nothing` | +0.06 (0.02 to 0.11) | +0.03 (-0.03 to 0.08) | -0.09 (-0.14 to -0.04) |

*What to see:* the short column of `ridge` and `many`. That is where evolvekit loses: settings that work together, and many settings, on a small budget. On `ridge` at the short budget evolvekit is also 0.26 points behind random search (range 0.11 to 0.42).

**Table 3 - What ending early costs evolvekit's own search** (evolvekit as shipped against evolvekit with the early stop left out; 50 studies per problem row)

| Budget | Problem | Studies that ended early | Short of the best, as shipped | Without the early stop | Cost of ending early (points) | Runs saved |
|---|---|---|---|---|---|---|
| short | all five | 96 of 250 | 0.60 | 0.57 | 0.03 (0.01 to 0.05) | 14 % |
| medium | all five | 79 of 250 | 0.40 | 0.36 | 0.03 (0.02 to 0.05) | 11 % |
| long | all five | 183 of 250 | 0.28 | 0.21 | 0.07 (0.05 to 0.09) | 25 % |
| long | `mature` | 34 of 50 | 0.69 | 0.43 | 0.25 (0.17 to 0.33) | 26 % |
| long | `nothing` | 50 of 50 | 0.07 | 0.06 | 0.01 (-0.02 to 0.03) | 51 % |

*What to see:* the `mature` row. On the noisy, already-tuned solver the early stop gives away 0.25 of the 1.38 points there are, in two studies of three. Where there is nothing to gain it saves half the runs for free. Without the early stop evolvekit beats Optuna on the long budget by 0.12 points (range 0.09 to 0.17) instead of 0.06.

**Table 4 - What the search claims, against the truth** (evolvekit as shipped, 50 studies per row; gains in percent)

| Budget | Problem | Search claimed | True | Claimed / true | Studies with an overstated claim | Ended worse than today |
|---|---|---|---|---|---|---|
| short | `mature` | 0.52 | 0.28 | 1.89 | 56 % | 8 % |
| medium | `mature` | 0.77 | 0.44 | 1.74 | 54 % | 2 % |
| long | `mature` | 1.12 | 0.69 | 1.62 | 58 % | 0 % |
| short | `nothing` | 0.20 | -0.08 | no gain to claim | 62 % | 36 % |
| medium | `nothing` | 0.29 | -0.10 | no gain to claim | 80 % | 46 % |
| long | `nothing` | 0.35 | -0.07 | no gain to claim | 88 % | 42 % |
| long | `far`, `many`, `ridge` | 6.12, 3.74, 2.21 | 5.79, 3.29, 1.82 | 1.06, 1.14, 1.21 | 0 %, 0 %, 10 % | 0 % |
| long | all five | 2.71 | 2.31 | 1.17 | 31 % | 8 % |

*What to see:* over all problems the claim is 1.17 times the truth, inside the plan's target of 1.5. Where the gain is small it is 1.6 to 1.9 times, and where there is none the search still claims 0.2 to 0.35 % and ends on a slightly worse combination in about four studies of ten. A claim counts as overstated when it is above 1.5 times the truth and more than 0.1 points above it. Optuna's claims are no better (1.51 to 1.85 times on `mature`).

The final check corrects this. Over the 715 studies it checked (in the other 35 the search stayed on today's values), it measured within 0.03 points of the truth on average at every budget (2.19 against 2.18, 2.28 against 2.26, 2.38 against 2.35 %). On `nothing` it said "use" in 1 of 50 studies at each budget, 3 of 150, under the rule's 10 %. Of the real gains it said "use" for 166 of 190 (short), 182 of 195 (medium) and 189 of 200 (long). These numbers are in the "evolvekit's final check" table of `results/summary.md`.

**Table 5 - Where the search is weakest, and what to do about it** (ranked by expected gain; none is implemented)

| # | Weak spot | Measured | Improvement | Expected gain |
|---|---|---|---|---|
| 1 | A slow start on a small budget: behind Optuna on `ridge` and `many` at 31 combinations, and behind random search on `ridge` | Table 2, short column | Spend the first round on a spread over the whole box (the Latin hypercube evolvekit already has) before any local step. Today half of every round, the first included, is local steps around today's values, and only 15 % is the spread. Cause inferred, not measured | Up to 0.10 points over all problems at the short budget (the whole gap to Optuna), up to 0.36 on a problem like `ridge`; none expected at larger budgets |
| 2 | The early stop ends a search that is still gaining slowly under noise | Table 3 | Make "settled" harder to reach when the gain per round is small against the noise: a longer window, or a bar that looks at the trend over several rounds instead of one round against one noise sd | 0.07 points over all problems at the long budget, 0.25 on a solver like `mature`; costs up to 25 % more runs |
| 3 | The search's claimed gain is the luckiest of many noisy looks, and its pick is sometimes a lucky bad one | Table 4 | Before naming the best, run the top few combinations again on the cases to learn from and rank them on both looks; report that second look as the claim | Claims near the truth on small gains (1.6 to 1.9 times today); up to 0.1 points of true gain where little or nothing is to gain; costs a few combinations of the budget |

*What to see:* rows 1 and 2 raise the quality of the final result, which is the first priority; row 3 mostly makes the search's own number honest, which the final check already does for the verdict.

## The long version

> [!note]- The two questions settled before building
> - **Can it run without paid calls?** Yes. A settings study without AI help compiles to the model-free operators only (`param_local` 0.5, `param_tpe` 0.25, `param_lhs` 0.15, `param_cross` 0.1) and has no `models` section. The benchmark ran 750 such studies and called nothing. A study with AI help replaces 30 % of the combinations with a model's rewrite; that needs a real model and was left out. Nothing was spent.
> - **Does it need the unmerged trade-off stack?** No, for one goal. It is built on master (4b7e104). Two-goal problems cannot be built on master, because the search of a trade-off only exists in pull requests 94 to 101. The benchmark's problems, worlds and tables do not assume one goal, so two-goal problems are an addition, not a rewrite.

> [!note]- How a study of the benchmark works
> - A problem is a box of settings (whole numbers, fractions, switches, choices; one on a log scale), today's values, and a formula for the percent a combination is worse than the best possible.
> - A study has 5 cases to learn from and 3 held back, one run per case. A run's noise has an sd of 0.4 to 0.5 % of the cost. Each case prefers slightly other values than the average case (sd 0.5 to 0.6 % over a setting's whole range), so a search can fit its cases.
> - The budgets are the app's automatic plan for 4, 8 and 16 hours at one minute a case, one run at a time: 6 rounds of 6 combinations, 6 rounds of 12, and 13 rounds of 12.
> - Two arms per study. *Shipped*: evolvekit with its early stop, then its final check; random search and Optuna get the runs that search used. *Full*: evolvekit without the early stop; the others get those runs. Tables 1, 2 and 4 are the shipped arm.
> - Random search and Optuna see what evolvekit's search sees (each combination once on every case to learn from, scored as a share of today's cost per case), start from today's values, and end on the best score they saw.
> - Two things differ from a study as the app compiles it: the search's seed is the study's seed (the app always compiles seed 1), and the clock is the benchmark's.

> [!note]- What else the numbers say
> - On `mature` and `nothing`, random search stays on today's values in 99 of 100 studies at every budget: nearly every random combination is worse. That is why random search looks perfect on `nothing` and useless on `mature`.
> - On `nothing`, Optuna gets worse with budget: at 160 combinations it ends on a worse combination than today's in 86 % of studies (evolvekit: 48 %). More looks at pure noise find a luckier one.
> - `param_local` proposed the final combination in about 60 % of evolvekit's studies, `param_tpe` in 18 to 30 %, `param_cross` in 7 to 15 %, `param_lhs` in 3 % or less.
> - The early stop ended 46 to 50 of 50 studies on `nothing` at every budget and saved a third to half of their runs, at a cost of at most 0.03 points.

> [!question]- Open questions (3)
> 1. Optuna as an optional engine: this report recommends no for now. Yes or no?
> 2. Which budget is nearest your real cases: about 30, 60 or 120 combinations? It decides whether row 1 or row 2 of Table 5 comes first.
> 3. The app compiles every study with search seed 1. Is that meant? Two runs of one study then draw the same combinations.

> [!info]- Appendix
> - Code: `benchmarks/search_quality/` (`problems.py`, `study.py`, `baselines.py`, `run.py`, `summary.py`), its `README.md`, and `tests/test_search_quality.py`.
> - Every table in full, both arms: `benchmarks/search_quality/results/summary.md`. Every answer of every study: `results/records.jsonl`.
> - Run it again: `python -m benchmarks.search_quality` (about 25 minutes on 6 cores), or `--summarise` for the tables only.
> - The plan: `C:\projects\evolvekit\docs\20261129-evolvekit-v2-plan.md`, stage 2 and Table 4.

## Next steps

1. Decide the Optuna question and say which budget matters most.
2. Stage 2, next session: build row 1 of Table 5 and measure it with this benchmark; then rows 2 and 3.
3. When pull requests 94 to 101 are merged: add two-goal problems to the benchmark and ask the Optuna question again for them.
