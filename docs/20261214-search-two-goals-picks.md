---
date: 2026-12-14
audience: user
status: final
type: benchmark
project: evolvekit
read_time: 3 min
verified: 300 seeded studies on the 2 made-up two-goal problems, 3 budgets, 50 studies each; evolvekit's real study runner went on to the search's own pick (the bend) and the engine's final check on 3 held-back cases; the search's curves are the same as without the pick, record for record; no model was called and nothing was spent
not_verified: A point picked by a person; second and third picks; more than 3 held-back cases; goals in order; three goals; studies with AI help; any real application
figures: 0
tables: 2
---

# Two goals: the pick and its final check

> **Since this report** (2026-12-20): the search changed again ([20261220-search-two-goals-own-mixes-and-curve-model.md](20261220-search-two-goals-own-mixes-and-curve-model.md)). The search measured here is `evolvekit-today` in the kept records, with its pick tables in `results/tradeoff/summary.md`.

**Bottom line:** the two-goal benchmark now runs a trade-off study all the way to its answer, as the one-goal benchmark does. With today's search, **no "use" answer was wrong** (0 of 137). When the pick was truly better by its roles, the check said "use" **about half the time** (48 %): 72 % on the problem where the pick gains on both goals, 23 % where it buys one goal with the other. This is the baseline before the trade-off search changes (brief 6).

## What was measured

Each study's search picks the bend of its curve by itself, with the roles the app fills in, as a study with `pick: bend` does. The engine's final check then reads that pick on the 3 held-back cases. What is true of the pick is known exactly.

- A pick is **right** when its roles hold for its true gains: each goal that must gain truly gains, and each that may lose truly loses no more than allowed. "use" is then the right answer, and "keep" is a miss.
- A **wrong "use"** is a "use" for a pick whose roles do not truly hold.

Only evolvekit as it is today is checked. The other methods stop at their curve, as before.

## How sure we are

**Verified:**
- Same 300 studies as [the search report](20261214-search-two-goals-improved.md). The search's curves, runs and shares are the same with the pick as without it, record for record. A test checks this on one study too.
- Ranges are 95 % bootstrap intervals over the studies. The numbers come from `benchmarks/search_quality/results/tradeoff/records.jsonl`, and a test checks the kept tables against the kept records.
- $0 spent.

**Not verified:**
- **Only 3 held-back cases, as in the one-goal benchmark.** A check reads on cases, not on runs, so more cases would likely find more of the right picks. That was not measured here.
- **Why the trade problem gets "use" more often** is a guess: there both goals must gain by about 3 %. On the tuned problem one goal must stay within an allowance that is only a little above what it truly loses.
- Optuna's multi-goal TPE did not reproduce on this machine with the same Optuna 5.1.0: all 300 of its records came out different. Its records are kept from the last run. Every other method came out the same, field for field.

## Evidence

**Table 1 - The pick and its check, both problems together** (100 studies per row)

| Budget | Combinations | Checked | Pick truly right | Of those, "use" | "use" wrong | Check runs |
|---|---|---|---|---|---|---|
| short (4 h) | 37 | 96 | 95 | 0.49 (0.41 to 0.59) | 0 of 47 | 47 |
| medium (8 h) | 73 | 99 | 92 | 0.48 (0.39 to 0.57) | 0 of 44 | 78 |
| long (16 h) | 154 | 99 | 98 | 0.47 (0.39 to 0.55) | 0 of 46 | 71 |

*What to see:* the check never said "use" wrongly. It finds about half the right picks, and a longer search does not change that.

**Table 2 - By problem, all budgets together** (150 studies per row)

| Problem | Pick truly right | Of those, "use" | Picks not right, and the check's answer |
|---|---|---|---|
| trade (gain on both goals possible) | 144 | 72 % (104) | 0 |
| tuned (one goal can only be bought with the other) | 141 | 23 % (33) | 9, all "keep" or "worse" |

*What to see:* the 9 picks that were not right were all on the tuned problem. In each, the cost truly lost a little more than its allowance (at most 0.3 points more). The check said "keep" or "worse" every time.

Not in the tables: 6 studies of 300 ended with no pick, because their curve had no bend. On average the check measured each goal within 0.1 points of the truth. The search claimed 0.1 to 0.3 points more than the truth. Per budget and problem, see `benchmarks/search_quality/results/tradeoff/summary.md`.

## How to run it

```
python -m benchmarks.search_quality.tradeoff --workers 4    # about 3 minutes on 4 cores
python -m benchmarks.search_quality.tradeoff --summarise    # the tables again, from the kept records
```
