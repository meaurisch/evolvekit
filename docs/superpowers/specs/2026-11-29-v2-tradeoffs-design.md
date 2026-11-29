# evolvekit v2, stage 1: studies whose goal is a trade-off — design

Date: 2026-11-29. Status: for the owner's approval. Lane: engine. Branch: `v2/1-tradeoffs`.
Plan this belongs to: the v2 plan of 2026-11-29 (Table 3, stage 1). No code was written in the
design session; one throwaway simulation was run to size a rate (section 9.5).

Words used here: study, case, held-back case, starting point, round, final check, measure, goal,
combination (one set of settings the search tried). Chances are percentages.

## 1. Why

In the owner's real cases the goal is two or three measures that pull against each other, and the
balance between them is not known before the run. evolvekit today needs one number before the
run: one measure, or up to four in order of importance with tolerances fixed upfront
(`goal.levels`), or a weighted sum, plus `guardrails`. There is no view of the trade-off and no
way to choose the balance after seeing results.

After this stage a study can say "these two or three measures, each higher or lower", search
without a balance, show the trade-off, let the owner pick a point, and judge that point by the
rule the product already has.

## 2. What the owner decided in the design session

| Question | Answer |
|---|---|
| How many measures are traded at once | two or three (limits not counted) |
| What can be said before a run | the measures and a direction each; nothing more |
| The picked point against the starting point | sometimes better on every measure, sometimes knowingly worse on one |
| What the search optimises | a rotating balance (approach A, section 4) |
| Picking again after "keep" or "worse" | up to three checked picks per study, declared from the start |
| `goal.levels` | folded into the new model |
| The final check of a levels study | the same check as a trade-off: roles from the order and tolerances, three picks |

## 3. What the code does today (read on master, commit 47363a4)

**A finished study can be re-ranked under a new goal without runs, in part.** Nothing does it yet.

- Free: every combination's row in `runs.jsonl` keeps every measure the study declared
  (`candidate.py`, `kpis`; `cascade.py` merges all reported KPIs), and each run's measures are in
  `events.jsonl` per case and run. A new goal over those measures can re-score the whole pool.
  `compute_score` and `level_score` are called only inside `cascade.py`; no code re-scores stored
  rows.
- Not free, 1: only the study's own measures are computed (`compile.runner_input`), and each
  run's tables live in an in-memory database that is closed afterwards
  (`harness/sdk/evk_harness.py`). A measure thought of later needs new runs.
- Not free, 2: the pool is shaped by the old goal. With a screen, only the top 2 per round by the
  old score reach the full cases (`compile.py`, `promote`); a combination that breaks a limit
  stops (`cascade._gate`).
- Not free, 3: the final check compares the starting point with `best` only
  (`harness/execute.py`). Another pick has no runs on the held-back cases.
- A study's search never runs a held-back case: it compiles `study.training` into the stages and
  `study.test` only into the final check.
- The verdict's functions already do what a several-measure check needs:
  `confirm.verdict_summary` per measure (as `_analyse_levels` does per level), `apply_holm` for a
  family, `runs_can_help` on the deciding row, `analysed` to re-analyse stored runs.

So "re-ranked without running again" (plan, Table 4) holds for the ranking and the curve. A newly
picked point needs its own final check; the search is not repeated.

## 4. Approaches to "what the search optimises"

| | How it works | What it costs |
|---|---|---|
| **A. A rotating balance** (chosen) | Each round draws a balance between the measures and scores every combination by its worst-off measure under that balance. The combinations no other beats on every measure are kept throughout. | The smallest change: within a round there is one score, so Programme A's noise margins, promotion and estimator keep working. Some runs go to balances nobody will pick. |
| B. Rank by "nobody beats it" | A combination's score is how few others beat it on every measure, with a bonus for standing alone. | The score of a combination changes as the pool grows. Patience, the estimator, the noise margins and the cost rules all assume a fixed score; each would be reworked and measured again. |
| C. A grid over the measures (algorithms spec, section 17) | The search still maximises measure 1; the kept set is spread over cells of the other measures. | Cheapest. The search pulls to one end of the curve; the other end is found by accident. |

The owner chose A. Stage 2 measures A against random search and Optuna on the yardstick of
section 12 and may replace it.

## 5. T1: what a study says

### T1.1 `goal.measures`

```yaml
goal:
  measures:
    - {kpi: deliveries_per_hour, direction: higher}
    - {kpi: cost, direction: lower}
    - {kpi: waiting_h, direction: lower, at_worst: "10 %"}   # optional
```

- Two or three entries, each a declared measure with `direction: higher | lower`. That is the
  least a trade-off study must say.
- `at_worst` (optional, a percentage or a number in the measure's units): the largest loss
  against the starting point a combination may show on this measure. `guardrails` are fixed
  bounds checked inside the runner per run, written before the starting point has run, so this
  is a new gate in the engine: after a stage, a combination is out when its gain on the measure
  (T2.2, over the stage's cases) is below `−at_worst` by more than that measure's noise margin.
  Like a broken limit, it stops there and is shown with the reason. At a pick, the measure's
  allowance (section 9.1) cannot exceed `at_worst`. Without it there is no window: the curve may
  contain points that give up a lot.
- `guardrails` are unchanged: limits a combination must not break.
- `goal.measures` and `goal.levels` are not written together (a config error naming the other).
- One measure stays `goal.levels` with one level and behaves exactly as today in every respect:
  the search, one final check of the best at 95 %, no further picks.

### T1.2 `pick` (optional)

```yaml
pick: wait          # default with goal.measures: the study stops after the search and waits
pick: bend          # check the bend of the curve without waiting (section 8.3)
```

A study with `goal.levels` of two or more levels has `pick: levels` implied (section 10), so it
still runs unattended to a verdict.

Files: `harness/study.py` (`Study`, `validate`, the template keys), `docs/reference.md`
(the study keys table), `docs/new-experiment.md`, one example under `examples/` with made-up data.

## 6. T2: what every combination keeps

### T2.1 Every measure the harness declares, for every run
`compile.runner_input` hands the runner every measure the harness declares plus the study's own,
not only the study's. Measures are SQL over tables already in memory, so the cost is small.
`required_kpis` stays the goal's and the limits' measures: a run that lacks another measure does
not fail; the measure is absent on that row and a re-rank on it says how many combinations have
it. Files: `harness/compile.py`, `harness/sdk/evk_harness.py` and its copies in `harnesses/`.

The tables themselves stay discarded (section 13).

### T2.2 Re-ranking a finished study
A new pure module `evaluate/tradeoff.py`:

- `gains(rows, measures, start)`: per combination and measure the gain against the starting
  point, positive when better. The unit is fixed per measure for the whole study, never per
  combination: `s·(log v − log b)` when the harness declares the measure positive
  (`harness.kpis[k].positive`), else `s·(v − b)` in the measure's units, marked
  `unit: absolute`.
- `beats(a, b, noise)`: a beats b when a is at least as good on every measure and better on one
  by more than that measure's margin `2·σ̂_k / √runs`. A2.1's noise estimate is the score's;
  per measure the rows record only `kpi_cv`. σ̂_k is pooled from it the way A2.1 pools the
  score's (0, with one run per case and no estimate, keeps the literal rule).
- `curve(rows, measures, start)`: the combinations with full-case data that break no limit and
  that no other beats.
- `rank(rows, goal, start)`: the pool ordered under a goal: one measure; levels (the
  lexicographic rule, through `levels.level_score` with an anchor built from the starting
  point's row); or a balance (section 7.1).

`evolvekit study rerank <study> --goal <file>` writes a new trade-off document (section 8) beside
the first, named after the goal file; it runs nothing and changes nothing the search wrote. A
changed limit on a kept measure is re-checked per case from `events.jsonl`.

What a re-rank cannot do is stated on the page and in the command's output: it reorders what the
search found under the old goal; combinations that only reached the screen have no full-case data
and cannot be on the curve; a newly picked point needs a final check, which counts against the
study's three picks (section 9.3) because the held-back cases are the same.

## 7. T3: the search

### 7.1 The score of a round
Let `g_k(c)` be combination c's gain on measure k (T2.2). At the start of round r, over the
curve (`front`, section 7.3) plus the starting point, not the whole pool, so that one beaten
outlier cannot stretch the range and squeeze the curve into a corner:

```
lo_k, hi_k = the lowest and highest g_k     (hi_k − lo_k at least the larger of 2·σ̂_k and 1 %:
                                             0.01 in log units, 1 % of |b_k| as a difference, 1 when b_k = 0)
f_k(c)     = (g_k(c) − lo_k) / (hi_k − lo_k)       (may be below 0 or above 1 off the curve)
score_r(c) = min_k( f_k(c) / w_rk )  +  0.05 · Σ_k f_k(c)
```

with the round's balance `w_r` (each `w_rk ≥ 0.05`, summing to 1). The worst-off form reaches
points on a curve that bends inwards, which a weighted sum cannot; the small sum term breaks ties
towards combinations better on every measure. The very ends are reached only nearly
(`w ≥ 0.05`); `front` keeps them once found. In round 1 only the starting point has data: the
floor above makes every range 1 % wide and the score is still an ordering. `lo`, `hi` and `w_r` are fixed for the round and
written to `work/balance.json` per round, so a resumed run scores the same.

Every combination in the pool is re-scored under the round's balance from its stored measures
before the round breeds: within a round, `score` is one fixed number for everything that reads it
(promotion, race margins, parent sampling, the estimator, behaviour twins, the cost rules). The
row in `runs.jsonl` records the score under the balance of the round it was evaluated in and
that round's number.

### 7.2 The sequence of balances
Deterministic from `search.seed`. The first rounds are the ends and the middle (for two
measures `w_1` = 0.95, 0.05, 0.5), then a low-discrepancy sequence over the allowed balances.
All children of a round share its balance.

### 7.3 What is kept, and who reaches the full cases
- The archive is rebuilt at the start of each round from the stored rows under the round's score
  (`Archive.from_records` exists). Beside it the search keeps `front`: the curve of T2.2, never
  evicted by a balance. Parents are drawn from both.
- The screen promotes by the round's score (the adaptive top-k is unchanged), so full-case data
  spreads along the curve instead of collecting at one end. Screen data is never on the curve:
  its time limit and cases differ.
- Settled: the search is settled when `front` has gained no member and lost none for the number
  of rounds A4's rule uses for a flat best score. This replaces "best score flat", which has no
  meaning across balances.
- Progress while running: the number of combinations on the curve, and per measure the best gain
  on it, per round (`progress.tradeoff` in the status document).

Files: `config.py` (`score.measures`), `evaluate/scoring.py` (the round's score),
`evaluate/cascade.py`, `search/archive.py` (`front`, the rebuild), `search/driver.py`,
`harness/compile.py` (`goal.measures` → `score.measures`; `at_worst` → a gate).

## 8. T4: the trade-off, as data and as content

The app's pages are being rebuilt in the app lane. This section fixes the document and what a
person must be able to see; where it sits on the page is agreed with that lane's spec.

### 8.1 `tradeoff.json` (schema 1), written when the search ends and by `study rerank`

```
schema, study, goal: {measures: [{kpi, says, direction, unit, at_worst}]}
start:  {id, values: {kpi: v}}
points: [{id, settings: {name: value}, round,
          values: {kpi: v}, gain_pct: {kpi: p}, noise_pct: {kpi: p},
          full_data: bool, on_curve: bool, beaten_by: id | null, broke: "…" | null}]
suggested: [{id, why: "best deliveries per hour" | "lowest cost" | "the bend"}]
picks: {allowed: 3, used: [{id, roles, decision, comparison: path}]}
notes: ["41 of 96 combinations reached the full cases", …]
```

`gain_pct` is against the starting point, positive when better. Every kept measure is in
`values`, not only the goal's, so the table can show and sort by any of them.

### 8.2 What a person sees
- Two measures: one chart, one dot per combination with full-case data, the starting point
  marked, the curve drawn, each dot's noise range on hover, the suggested points named.
- Three measures: the same chart for the first two with the third as the dots' colour, and a
  switch for which two are the axes.
- Always: a table of the points on the curve with their settings and every measure in percent
  against the starting point, to sort and to select one to pick. Combinations off the curve can
  be shown; those without full-case data are listed apart and cannot be picked.
- A sentence of what the curve is: "Each point is a combination no other beats on every measure.
  Moving along it trades one measure for another."

### 8.3 The suggested points
The best point for each measure, and the bend: the point on the curve farthest from the straight
line between the two ends (for three measures, from the plane through the three ends), in the
`f_k` units of section 7.1. They are suggestions; nothing is picked for the owner unless the
study says `pick: bend`.

Files: `evaluate/tradeoff.py` (the document), `harness/execute.py` (writes it),
`app/verdict.py` and `app/jobs.py` (serve it; `jobs.py` assumes the goal is `study.goal[0]`),
`docs/app.md`, `docs/reference.md`, `evolvekit/skills/shared/evolvekit.md`.

## 9. T5: choosing, and what the final check judges

### 9.1 A pick
A pick is one combination with full-case data and a role per goal measure:

- **must gain**: the check has to show a gain on it; or
- **may lose up to x %**: the check has to rule out a loss larger than x %.

At least one measure is "must gain". The roles are pre-filled from the search's own numbers: a
measure where the pick's gain is above its noise margin is "must gain"; any other is "may lose"
with x = the loss seen in the search plus one noise margin, rounded up to the next half percent,
at least 1 %. The owner can change them until the check starts. They are then written into the
comparison before any held-back case has run, and cannot change; other roles for the same
combination are another pick.

### 9.2 One comparison, by the rule that exists
`confirm._analyse_measures` (beside `_analyse_levels`, sharing its per-measure gains): for each
goal measure the per-case effects `d_i` on the held-back cases, as today (log ratios; a plain
difference when a value is zero or below; a failed pair counted against the side that failed).

```
must gain:           chance_k = P(gain > 0)      from the measure's own summary
may lose up to x %:  chance_k = P(gain > −m)     the same posterior, read at −m
                     m = −stats.margin_log(x, direction): the log gain of a loss of exactly x %,
                     negated (log(1 + x/100) for "lower", −log(1 − x/100) for "higher");
                     x itself when the measure is compared as a difference
the pick, K measures: chance = min_k chance_k     read_on = the measure with the lowest chance
                     use    when chance ≥ the level of 9.3
                     worse  when some chance_k ≤ 5 % / K
                     keep   otherwise
```

Each measure's numbers (mean, range, worst case) come from its unshifted effects through the
functions `_analyse_levels` uses today (`verdict_summary`; `posterior_mean_t` for a measure
compared as a difference); the allowance only moves the point at which the same posterior is
read. No new place computes a chance. "Worse" divides its 5 % over the measures because any one
of them can call it: a pick equal to the starting point on three measures would otherwise read
"worse" in up to 15 % of studies. Its sentence says which kind: "loses on deliveries per hour"
(a "must gain" measure) or "loses more than the 3 % you allowed on cost".

Today `decide` and `apply_holm` hard-code 95 % and 5 %, `apply_holm` does nothing for a family
with one member present, and `Posterior.quantile_low` knows two tails. The build threads the
level through: `decision_of` already reads `holm.passed`, and the picks family sets it
(section 9.3). `decision_of` gains a `measures` branch that reads this result as it reads
`levels`. Unchanged and applied as today: a pick that failed more runs than the starting point is
never "use"; an identical result is "keep"; the answer is read at most twice, the second time
only when it is "keep" and runs can help on `read_on`'s per-case rows (`runs_can_help`).

The verdict is one sentence naming the measure that decided: "Use: deliveries per hour gains at
least 2.1 %, and cost loses no more than the 3 % you allowed (chance 99 %)" or "Keep: a loss of
more than 3 % on cost is not ruled out (chance 91 %)."

### 9.3 Three picks, declared
A trade-off study allows three checked picks, counted when a pick's check starts, across every
goal the study is re-ranked under (the held-back cases are the same). Each pick is judged as one
of three whatever the number used: "use" needs a chance of at least 1 − 0.05/3 = 98.3 %. This is
the first step of the correction the rule already uses (`stats.holm` over a family of three with
the unused picks counted as not passing), fixed so that a pick's answer never changes when a
later pick is checked. The comparison records `holm: {k: 3, what: "picks", own, passed}`.

A study with `pick: levels` or `pick: bend` uses its first pick automatically; the other two
remain. A one-measure study has no picks: it is checked once at 95 %, as today.

- **The starting point's runs** on the held-back cases are run once and reused by later picks.
- **The same combination with other roles** is a pick. It is read once, on the runs already
  stored; it gets no new runs and no second read.
- **Time.** Each pick's check has its own allowance, the study's planned final-check time,
  counted from the start of that check: a study that waited for its pick has no run time left
  otherwise, and the second read would never happen.

### 9.4 Why the false "use" rate stays under 10 %
A false "use" is a "use" for a pick that truly gains nothing on a "must gain" measure, or truly
loses more than its allowance on a "may lose" measure.

1. **Choosing after looking.** The owner looks at search results; the search never ran a
   held-back case (section 3). The roles are fixed before the check. What is looked at and what
   decides are different data.
2. **Several measures.** "Use" needs every measure to pass. If the claim is false on measure k,
   a "use" needs measure k to pass by chance, whatever the other measures do. The rate is at most
   one measure's rate; no correction over measures is needed, and adding one would only lower it.
3. **Three picks.** Each pick's chance of a false "use" at the first read is at most 0.05/3; over
   three picks at most 5 %, in whatever order, as long as the next pick is chosen from the
   search's results.
4. **What cannot be argued, only measured.** Two things. The second read: Programme A measured
   one comparison under its two reads at 8.5 to 9.0 % against a 5 % level, a factor of 1.7 to
   1.8, which applied to three picks at 0.05/3 leaves almost no room under 10 %. And the owner
   sees the first pick's result on the held-back cases, including the starting point's runs the
   next pick will be compared with, before choosing the next pick and its roles: a chooser who
   uses that is not covered by point 3.

### 9.5 A rough sizing, and what the build must prove
A throwaway simulation in the design session (not the product's procedure: one "must gain"
measure, 4 held-back cases, 3 runs per case at the first read and 12 at the second, the second
read when the first is "keep" and `confirm.within_share` is at least 0.25, the starting point's
runs shared, every pick checked until one says "use", a chooser that reads nothing from earlier
checks; 4,000 studies with no true gain per row, so ± 0.9 points):

| No true gain | One pick at 5 % (today) | Three picks at 5 % | Three picks at 0.05/3 | Three at 0.05/3, second read for the first pick only |
|---|--:|--:|--:|--:|
| pure run noise | 8.8 % | 21.4 % | 8.9 % | 5.7 % |
| runs noisier than cases | 8.4 % | 23.2 % | 8.7 % | 6.6 % |
| cases noisier than runs | 4.9 % | 16.2 % | 5.6 % | 5.1 % |

What to see: the first column reproduces Programme A's measured 8.5 to 9.0 %, so the sketch is
close to the product. Three picks without a correction fail badly. Three picks at 0.05/3 land
where one pick lands today: under 10 %, with as little room as today has (rate + 2 SE up to
9.8 % here). Nothing in this table covers a chooser who uses the earlier checks.

Binding for the build: a seeded null simulation of the product's real procedure (three picks
chosen one after another, each stopped at the first "use"; two and three measures with one "must
gain"; `_extend_check` with its real allowance; the starting point's runs shared), with two
choosers: one that reads only the search's results, and one that sees everything the earlier
checks wrote and picks the combination and roles most likely to pass. Fast test plus a slow one
asserting rate + 2 SE < 10 % in the settings of Programme A's table (runs noisier than cases,
pure run noise, cases noisier than runs, no repeated runs). If a setting does not hold, what
gives way, in this order, each a numbered decision in the build log: only the first pick gets a
second read (the cheapest lever in the table above); then the second and third pick get fresh
runs of the starting point; then the level per pick is lowered until it holds. The three picks
stay.

Files: `confirm.py`, `stats.py` (nothing new expected), `harness/execute.py` (the study waits
for a pick; the picks ledger in `job.json`; `_final_check` per pick), `app/verdict.py`,
the CLI (`evolvekit study pick <study> <id> [--gain kpi] [--may-lose kpi=3%]`),
`docs/reference.md`, `docs/app.md`, `evolvekit/skills/shared/evolvekit.md`.

## 10. T6: `goal.levels`, folded

A study that writes `goal.levels` with two or more levels keeps its file. What it means changes:

- The search runs as a trade-off over the levels' measures (section 7); with four levels, over
  the first three, the fourth being kept and used in the ranking. The levels score is no longer
  what a study's search maximises.
- The order and the tolerances become a way to pick: `pick: levels` chooses, among the
  combinations with full-case data, the best by the rule "at the first level where two differ by
  more than its tolerance, the better one" (`levels.level_score`, anchored at the starting point,
  as a ranking). The study runs unattended to a verdict, as today.
- **The check is the trade-off's check** (the owner's decision), with roles taken from the order
  and the search's numbers: the deciding level is the first on which the pick differs from the
  starting point by more than its tolerance in the search; it is "must gain"; every level above
  it is "may lose up to its tolerance"; the levels below are reported and not judged, as today.
  A pick that differs on no level gets no check: the verdict is "keep", and no pick is spent.
  It is the first of the study's three picks, at the level of 9.3.
- What this changes for a levels study, said in the reference: "use" needs 98.3 %, not 95 %;
  which level decides is settled from the search before the check, not found on the held-back
  cases; "equal within the tolerance" on a higher level is now "a loss beyond the tolerance is
  ruled out". `_analyse_levels` stays for reading documents written before this stage and for
  runs without a study.
- Afterwards the order and the tolerances can be changed (`study rerank` with a levels goal, or
  on the page): the pool is re-ranked for free and the new best is a new pick.
- `goal.levels` with one level is a one-measure study and does not change.

The engine's own key `evaluate.score.levels`, for runs configured without a study, is untouched.

## 11. Decisions taken here

Decisions 1 to 6 are the owner's first six answers in section 2; the seventh answer (the levels
check) is section 10. The rest are the designer's calls, for the owner to check. A builder check
read the draft cold; its findings are in the text (the allowance's sign for "lower" measures,
ranges taken over the curve, what "worse" means, the time for a pick's check, `at_worst` as a
new gate, what the next pick may depend on).

7. The trade-off study waits for a pick by default; `pick: bend` and `pick: levels` exist so an
   unattended run still ends in a verdict.
8. The level per pick is fixed at 0.05/3 rather than Holm's step-down over the picks checked so
   far, so an answer already given never changes. It is stricter than Holm, never looser.
9. Roles are pre-filled from the search's numbers and frozen when the check starts.
10. No correction over measures for "use": every measure must pass (section 9.4, point 2).
    "Worse" divides its 5 % over the measures (section 9.2).
11. `at_worst` is the one new way to state a limit: relative to the starting point.
12. Every harness measure is computed for every run; the tables are still discarded.
13. "Settled" reads the curve's membership, not a score.
14. Picks are counted per study, not per goal: the held-back cases are what is being spent.
15. `evaluate.score.levels` for runs without a study stays as it is.
16. Two details of the approved session plan changed while writing: held-back-case measures need
    no new field (a study's search has no hold-out; the final check already stores every measure
    per case and run), and "settled" does not read an area (decision 13).

## 12. For stage 2: the yardstick

Every engine (this search, random search, Optuna) is scored the same way, from its stored rows
alone: **the share of the achievable trade-off area found** at a given number of runs. The area
is the region, in gain against the starting point, that the found curve covers from a reference
corner; "achievable" is the same area for the problem's known best curve. Recommended for stage
2's design: report it twice, with the corner at the starting point (only points better on every
measure count) and with the corner 10 % below it on each measure (points that give something up
count too), since the owner's picks are of both kinds. `evaluate/tradeoff.py` gets the area
function in this stage so that stage 2 starts with it.

## 13. Out of scope

- More than three traded measures.
- Measures thought of after the run: the tables stay discarded. Keeping them is a later option.
- Steering the balance while a study runs.
- Optuna, and any change to the search beyond approach A: stage 2.
- A trade-off goal together with a bake-off, kinds of case (`per_group`), a schedule or a code
  study: a config error that says so. Each is a later decision.
- More than three picks per study; fresh held-back cases for a finished study.
- The place of the trade-off on the Study page: the app lane's spec.
- `evaluate.score.levels` and `weights` for runs without a study.

## 14. Left to the builder

The low-discrepancy sequence of 7.2; how A2's race and promotion margins read the noise of the
round's score (propagate each measure's σ̂ through 7.1 and say how in the plan); how parents are
split between the archive and `front`; the names of new keys beyond those given; how the
harness SDK's copies are kept in step; whether `study rerank` and `study pick` are subcommands
or flags. The plan records each as a decision.

## 15. Testing standards

- Test data is made up; no real program, customer or setting appears anywhere.
- A toy two-measure problem with a known curve (a bend inwards included) and a three-measure one:
  the search finds points on both arms and in the bend; with a weighted sum in place of 7.1's
  worst-off form the bend's test fails (so the test can see the difference).
- Re-rank: a finished toy study re-ranked under each goal form gives the order a fresh
  computation gives, runs nothing (no new event in `events.jsonl`), and reports the combinations
  that lack a measure.
- The verdict: property tests that the pick's decision is monotone in each measure's mean gain
  and in the allowance; the page's headline equals the document's line for every decision (the
  existing test, extended); the null simulations of 9.5.
- A levels study from before this stage, re-run: it ends in a verdict without waiting, and its
  final check document has the shape it had.
- A new key in the status, verdict or comparison document is documented in `docs/app.md`,
  `docs/reference.md` and `evolvekit/skills/shared/evolvekit.md` in the same pull request; a key
  whose meaning changes bumps the schema.
- A statistician review of sections 7 and 9, the changed modules and their tests, repeated until
  a round finds nothing Critical or Important.

## 16. Done when

A made-up two-measure study ends with a curve, a pick and a verdict on it; the same study
re-ranked under another goal shows a new curve without a run; a three-measure study does the
same; a levels study still runs unattended to its verdict; the null simulations hold; the gate
(`python tasks.py check`) is green.
