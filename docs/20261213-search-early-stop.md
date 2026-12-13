---
date: 2026-12-13
audience: user
status: needs-decision
type: benchmark
project: evolvekit
read_time: 2 min
decision: Merge the change that gives a search that has already gained something a longer wait before it is ended early?
recommendation: yes
verified: The search-quality benchmark rerun on the same 750 seeded studies, before and after; five variants of the rule compared first on the same studies; no model was called and nothing was spent
not_verified: Studies with more than one goal (their rule is unchanged); budgets between 6 and 13 rounds; any real application
figures: 0
tables: 2
---

# Search quality: the early stop

**Bottom line:** on a long study (about 120 combinations) evolvekit now ends **0.21 points short of the best, down from 0.24** (difference 0.03, range 0.02 to 0.04), and on the already-tuned solver **0.48, down from 0.57** (difference 0.10, range 0.05 to 0.15). It costs 15 % more application runs on a long study. Short and medium studies are unchanged, because their window was already the minimum of three rounds.

## Your call

Merge the pull request (the alternative: keep ending long searches sooner and save 15 % of their runs)? **Recommendation:** merge. The runs go to searches that have found something; a search that never found anything still ends as early as before.

## What changed

A search is ended early when no round gained more than the noise for a number of rounds in a row. That number was a third of the planned rounds. Now it is **half of the planned rounds once any round has gained**, and still a third when nothing ever beat the starting point. Reason: where there is something to find, a slow gain under noise shows up as a few flat rounds between gains, and a third was too short to tell that from a search that is done.

## How sure we are

**Verified:**
- Same 750 studies, same seeds, before and after ("before" is the result of pull request 121). Every range is a 95 % bootstrap interval, paired by study.
- Five variants were compared first on the same studies: a lower bar (half the noise), a longer window for every search, both, and the longer window only after a gain (at half and at two thirds of the rounds). All gained 0.10 to 0.13 points on the tuned solver at the long budget. The chosen one gained 0.10 and kept the most runs saved where nothing is to gain.
- 750 studies in about 25 minutes on 6 cores; $0 spent.

**Not verified:**
- **More than one goal.** A study that trades measures keeps its own rule, unchanged.
- **Medium studies.** With 6 planned rounds half and a third are both three rounds, so nothing changes there; the tuned solver still loses 0.09 points to the early stop at the medium budget (range 0.04 to 0.15).
- The variant was chosen on this benchmark, so its gain is slightly flattered.

## Evidence

**Table 1 - Long budget, as a study runs** (50 studies per problem row; points short of the best)

| Problem | Before | After | Change (95 % range) | Ended early, before | After | Application runs, before | After | Without early stop |
|---|---|---|---|---|---|---|---|---|
| `mature` (already tuned, noisy) | 0.57 | 0.48 | -0.10 (-0.15 to -0.05) | 31 of 50 | 15 of 50 | 666 | 745 | 807 |
| `nothing` (nothing to gain) | 0.08 | 0.08 | 0.00 (-0.02 to 0.00) | 48 of 50 | 42 of 50 | 490 | 562 | 807 |
| `ridge` | 0.22 | 0.20 | -0.02 (-0.03 to 0.00) | 36 of 50 | 21 of 50 | 645 | 734 | 799 |
| `far` | 0.20 | 0.19 | -0.01 (-0.02 to 0.00) | 34 of 50 | 19 of 50 | 651 | 746 | 803 |
| `many` | 0.14 | 0.13 | -0.01 (-0.03 to 0.00) | 43 of 50 | 25 of 50 | 605 | 724 | 796 |
| all five | 0.24 | 0.21 | -0.03 (-0.04 to -0.02) | 192 of 250 | 122 of 250 | 612 | 702 | 802 |

*What to see:* the gain is on `mature`, where the search was still gaining slowly. On `nothing` the search still saves 30 % of its runs (562 against 807). On `far`, `many` and `ridge` the extra runs buy 0.01 to 0.02 points: little, but not nothing.

**Table 2 - What ending early still costs** (evolvekit as a study runs against evolvekit with the early stop left out; points)

| Budget | All five problems | `mature` |
|---|---|---|
| short | 0.01 (0.00 to 0.02) | 0.05 (0.02 to 0.10) |
| medium | 0.03 (0.01 to 0.04) | 0.09 (0.04 to 0.15) |
| long | 0.01 (0.00 to 0.02), was 0.04 | 0.04 (0.01 to 0.08), was 0.14 |

*What to see:* the long budget is fixed. What is left sits at the medium budget on `mature`, where the window cannot be longer than three of six rounds without switching the early stop off.

Against the yardsticks at the long budget: evolvekit is 0.12 points nearer the best than Optuna (range 0.09 to 0.16) and 0.28 nearer than random search.

Sources: `benchmarks/search_quality/results/` (after); the same folder on branch `v2/2b-first-round-spread` (before); earlier reports [20261210-search-quality-benchmark.md](20261210-search-quality-benchmark.md) and [20261213-search-spread-first.md](20261213-search-spread-first.md).
