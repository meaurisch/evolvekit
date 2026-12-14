---
date: 2026-12-13
audience: user
status: needs-decision
type: benchmark
project: evolvekit
read_time: 2 min
decision: Leave the search's own claimed gain as it is, and treat the final check's number as the only gain a study reports?
recommendation: yes
verified: Running the best combination again after every round, and after every second round, on the same 750 seeded studies of the search-quality benchmark, against the search as it is after pull request 125; no model was called and nothing was spent
not_verified: Other ways to correct the claim (a shrinkage formula, a second look at the top few at the end only); several runs per case; any real application
figures: 0
tables: 1
---

# Search quality: the claimed gain

**Bottom line:** the planned fix does not work well enough to ship. Running the best combination again after every round brings the claim on the already-tuned solver from **1.40 times the truth to 1.30 times** at the long budget, not near 1, and on a short study it **costs 0.03 points of real quality** (range 0.00 to 0.05) because it uses 4 of the 35 combinations. Nothing was changed in the engine.

## Your call

Leave the search's claim as it is and rely on the final check for the number a study reports (the alternative: one more session on a different correction, with no measured promise)? **Recommendation:** leave it. The final check already measures within 0.03 points of the truth, and the study page already shows both numbers side by side ("cases it learned from 2.8 % lower, held-back cases 1.9 % higher").

## Why it does not work

The claim is too high for two reasons, and running the best again only touches the first.

1. **Luck of the draw.** The best of many noisy measurements measured high partly by luck. A second run on a fresh seed removes some of that. This is what the engine's `search.reevaluate_best_every` does.
2. **Fit to the cases.** The search learns from five cases, and each case prefers slightly other values than the average case. The best combination fits those five. Running it again on the same five cases measures the same fit. Only cases the search has not seen remove it, and those are the held-back cases of the final check.

On the benchmark the second reason is the larger one where gains are small, so the claim stays above the truth.

## How sure we are

**Verified:**
- Same 750 studies and seeds, with `search.reevaluate_best_every` at 0 (now), 1 and 2. Every range is a 95 % bootstrap interval, paired by study.
- 1,500 extra studies in about 15 minutes on 6 cores; $0 spent.

**Not verified:**
- That fit to the cases is the larger reason is inferred from what the second run fails to remove; it was not measured separately.
- Other corrections were not tried.

## Evidence

**Table 1 - The claim with the best run again after every round** (evolvekit as a study runs; gains in percent; "overstated" is a claim above 1.5 times the truth and more than 0.1 points above it)

| Budget | Problem | Claimed, now | True, now | Claimed, run again | True, run again | Overstated, now | Run again | Real quality lost (points, 95 % range) |
|---|---|---|---|---|---|---|---|---|
| short | `mature` | 0.38 | 0.24 | 0.28 | 0.23 | 32 % | 24 % | 0.01 (-0.02 to 0.05) |
| long | `mature` | 1.26 | 0.90 | 1.14 | 0.88 | 38 % | 26 % | 0.02 (-0.06 to 0.08) |
| short | `nothing` | 0.13 | -0.05 | 0.07 | -0.02 | 46 % | 34 % | -0.03 (-0.05 to -0.01) |
| long | `nothing` | 0.35 | -0.08 | 0.22 | -0.06 | 80 % | 88 % | -0.02 (-0.05 to 0.01) |
| short | all five | 2.28 | 2.08 | 2.15 | 2.05 | 17 % | 12 % | 0.03 (0.00 to 0.05) |
| medium | all five | 2.52 | 2.24 | 2.41 | 2.22 | 22 % | 22 % | 0.02 (-0.01 to 0.04) |
| long | all five | 2.78 | 2.37 | 2.64 | 2.38 | 24 % | 23 % | -0.01 (-0.03 to 0.01) |

*What to see:* the claims drop by about 0.1 points everywhere, but the share of overstated claims barely moves at the medium and long budgets, and the short budget pays for it in real quality. Where nothing is to gain the search still claims 0.2 %. Running the best again every second round did less on both counts.

One thing did improve slightly: where nothing is to gain, the search ended on a combination worse than today's in 10 of 50 short studies, down from 16.

Sources: `benchmarks/search_quality/` at pull request 125; the engine key is described in `docs/reference.md` under "Re-evaluating the best".
