# v2 stage 1, trade-offs — build log

The running log of the session that builds stage 1 of v2 from
[the trade-offs design](../specs/2026-11-29-v2-tradeoffs-design.md), started from
[its session prompt](../design/2026-11-29-v2-tradeoffs-session-prompt.md): one entry per project with
the decisions taken, the gate counts, the benchmark tables, the statistician review's rounds and the
PR link. Format as in [the algorithms build log](2026-11-08-algorithms-build-log.md).

## Step 0 — a clean start (2026-11-29)

- Worktree `.claude/worktrees/v2-1-tradeoffs`, `git status --porcelain` empty. The spec's pull request
  (#91) is merged, so the base is **`master` at ddb4ef7** ("Merge pull request #91"); `v2/1a-keep` is
  cut from it.
- `user.email` and `user.name` as required; the pre-push hook path is set.
- Python is the main checkout's `.venv/Scripts/python.exe` with `PYTHONPATH` set to the worktree and
  `EVOLVEKIT_PYVRP_PYTHON` set to the main checkout's `.venv-pyvrp`; the git-ignored
  `benchmarks/pyvrp_hard/instances/` was copied in.
- The app lane's spec (`2026-11-29-v2-study-page-design.md`) exists on `v2/3-study-page`: the
  trade-off gets a tab of its own on the Study page, drawn only when the study has two or more goals;
  its content is left to this lane.
- The base gate, run twice. First run (baabe9e, the machine loaded by something else: 2 h 45 min):
  6 failed, 3440 passed, 5 skipped; five of the six are wall-clock tests. Second run, as the session
  prompt says (b1b340f, nothing else running, 1 h 01 min): **1 failed, 3445 passed, 5 skipped**. The
  one is `test_check_a_sample_that_fails_names_the_engineer_s_program`, which asserts that a sentence
  does not contain "trees" while this worktree's path is `…\.claude\worktrees\…`; at the same commit
  in a clone outside such a path it passes (run, 1 passed). Every gate here carries that one failure.

## Project 1 — every measure kept, the trade-off module, re-ranking (2026-11-30)

Branch `v2/1a-keep`, plan `docs/superpowers/plans/2026-11-29-v2-1a-keep.md` (decisions 1 to 24 from
the plan and its builder check, 25 to 32 from building it). Sections built: T2 (6), the formula of
7.1, 8.1, 8.3, the areas of 12.

- **Built**: every harness measure on every run (`evaluate.kept_kpis`; SDK `_kept_kpis` and `_Aside`),
  `evaluate/tradeoff.py` (gains, noise margins, curve, ranges, balance score, areas, ranking,
  suggested points, the document), `evolvekit study rerank`.
- **Reviews**: task 1 needed four rounds (a kept measure that only a `measure()` hook gives could
  swallow the result of a run; a limit could be reached; both reproduced, both fixed), task 2 one
  (formula of the fallback noise re-derived: an exact divisor, decision 25), task 3 two, task 4 two
  (damaged rows, runs behind a partly re-evaluated measure), the whole branch one review and one fix
  wave (three Important findings: "repeatable" read as a fact about kept measures, unknown noise
  unsaid, a harness measure's guard ignored), then a clean re-review.
- **Gate** (`python tasks.py check`, head 30a80b7, nothing else running, 47 min 18 s): **1 failed,
  3807 passed, 5 skipped**. The one failure is the worktree's path (Step 0); the same file passes
  in a clone at the same head.
- **What a reviewer should look at first**: the SDK's `_Aside` (about 100 lines for one rare case),
  decisions 27, 28 and 30.

## Project 2 — a study that searches a trade-off (2026-12-01)

Branch `v2/1b-search`, cut from `v2/1a-keep` (with its Linux fix merged), plan
`docs/superpowers/plans/2026-11-29-v2-1b-search.md` (decisions 1 to 44 from the plan and its builder
check, 45 and 46 from building and the statistician). Sections built: T1 (5, without `pick`),
T3 (7), T4's `progress.tradeoff` and `tradeoff.json` at a run's end (8), the toys of 12.

- **Built**: `goal.measures` in a study, `score.measures` in the config, `evaluate/balance.py` (the
  rotating balance and `work/balance.json`), one balance per round in the driver (re-scored and
  re-gridded in memory), the settled rule on the curve's growth, one fixed view balance for every
  reader, `progress.tradeoff`, the app's and the report's words, `benchmarks/tradeoff_toys.py`.
- **Reviews**: every task by a fresh reviewer, most with two rounds. Important findings, all fixed: a
  round with usage records only reset the flat count; a gap in the records settled the search early;
  memory pooled scores of two balances; the app promised a final check that does not exist yet; the
  console named the starting point as the result. Resume: 270 fuzzed kills, no difference. The whole
  branch one review, one fix wave, one clean re-review.
- **Statistician**, round 1: one Important finding (the settled margin was widened by the t factor
  in the wrong direction: at 2 degrees of freedom, with one of two measures 1 sd better, it called
  the search settled in 48 % of cases); decision 46, not widened. Round 2: clean.
- **`python benchmarks/operator_mixes.py --seeds 5`**, before and after: identical to the digit.

  | problem | lhs only | local only | mix |
  |---|--:|--:|--:|
  | far | 1043.33 | 1098.02 | 1035.44 |
  | mature | 102.52 | 100.30 | 99.89 |

- **The toys**, about 160 runs per search, seeds 0–9 (mean ± SE; areas and arms in %; `area 0` is
  the share of the true curve's area found, the bend gap is 0 on the true curve):

  | toy, noise | score | area 0 | bend gap | arms |
  |---|---|--:|--:|---|
  | two, 0 | worst-off | 74.4 ± 2.5 | −0.0141 ± 0.0012 | 85.9 / 84.2 |
  | two, 0 | weighted sum | 83.8 ± 3.5 | −0.0333 ± 0.0049 | 94.6 / 94.1 |
  | two, 0.03 | worst-off | 64.1 ± 3.1 | −0.0347 ± 0.0065 | 83.5 / 81.6 |
  | two, 0.03 | weighted sum | 72.0 ± 3.3 | −0.0438 ± 0.0069 | 92.5 / 89.8 |
  | three, 0 | worst-off | 41.8 ± 3.2 | −0.0243 ± 0.0030 | 86.2 / 74.3 / 64.8 |
  | three, 0 | weighted sum | 51.5 ± 5.1 | −0.0420 ± 0.0025 | 92.7 / 86.0 / 81.8 |
  | three, 0.03 | worst-off | 30.1 ± 6.7 | −0.0397 ± 0.0035 | 87.4 / 69.4 / 53.5 |
  | three, 0.03 | weighted sum | 38.6 ± 4.2 | −0.0401 ± 0.0028 | 93.7 / 75.3 / 73.2 |

  Decided on seeds fixed beforehand. No noise, seeds 30–37: the worst-off score is nearer the bend
  by 0.0255 ± 0.0075 (7 of 8 pairs, two measures). Noise 0.03, seeds 100–129: by 0.0229 ± 0.0035
  (28 of 30, two measures) and 0.0065 ± 0.0032 (21 of 30, three: 2.0 SE, not settled).
- **What the toys do not show**: the weighted sum finds at least as much area, and its arms are
  longer. What the design's choice buys is the bend, and that is what the test asserts (paired). The
  design's absolute bound on the weighted sum (gap below −0.03) did not hold and was dropped.
- **Gate** (`python tasks.py check`, head 2f785a9), run twice as the session prompt says. Run 1
  (1 h 09 min 54 s): **2 failed, 4431 passed, 5 skipped**. Run 2 (1 h 24 min 46 s): **2 failed, 4431
  passed, 5 skipped**, the same two: the worktree's path (Step 0) and
  `test_the_permutation_p_on_300_rows_and_8_settings_takes_under_a_second`, a wall-clock bound of 1.0 s
  (1.011 s and 1.261 s). That function is untouched by this branch. Right after run 2, alternating
  three times on the same machine, `master`'s code (ddb4ef7) took 1.20–1.78 s and this branch's
  1.32–1.89 s (another session's gate started on the machine during that comparison; alone and
  before run 2 the test took 0.66–0.88 s). So load explains it, the branch does not; still, not a
  green gate. The last gate of the stack runs with nothing else on the machine.
- **Left, on purpose**: the leaderboard's and the economics' "best" columns; the final-check words in
  `start.js` and `store.py` before a goal exists; the setup page's goal drawer, which replaces a
  trade-off without a word (the app lane's); `progress.tradeoff`'s `unit` is empty for an absolute
  measure (project 4); ranges of an outlier (stage 2).

## Project 3 — picks of a trade-off (2026-12-02)

Branch `v2/1c-pick`, cut from `v2/1b-search`, plan `docs/superpowers/plans/2026-11-29-v2-1c-pick.md`
(decisions 1 to 43; 22 filled by Task 5). Sections built: 5 (T1.2, `pick`), 8.1 and 8.3 (`picks`),
9 (picks, roles, the verdict, the level), 10 (goals in order as a trade-off), 14 and 15.

- **Built**: roles per measure and `decide_measures` at a level that travels with the comparison; the
  study's ledger `picks.json` (with `picks.lock` and `picks.launching`); `execute.check_pick` through
  the same `_extend_check` as every final check; `pick: wait | bend | levels` and `goal.levels`
  folded; the search's own first pick; memory of a traded study; the words of a pick in the verdict,
  the status, the cards, the report and the CLI; `evolvekit study pick` and
  `GET`/`POST /api/studies/{slug}/pick`; the docs, the skills and the example, picked and checked end
  to end (11–14 s).
- **The level** (Task 5, below): a "use" needs 99 %, and 99.4 % with four measures or fewer than four
  different held-back cases; only the first pick is read twice. Worst measured false "use", rate + 2
  SE: 9.36 % (statistician 1's four-level pick); every binding cell holds, also for picks made in other
  runs of the study (below).
- **Reviews**: every task by a fresh reviewer (two or three rounds each). Important findings fixed on
  the way include: held-back cases of the same content counted once for the level but analysed twice
  (22–30 % false "use"; now refused); a pick's answer lost after a stopped continuation; a launch that
  lost a race told as started; `study pick --wait` printing another pick's answer; the page's caption
  of a pick by the one-measure 95 % rule. The whole branch: one review (3 Important), one fix wave, one
  clean re-review.
- **Statistician**, five rounds and two checks, until nothing Critical or Important: tied per-case
  gains no longer read as certainty (exact 29.8 % false "use" on two held-back cases before; sign-flip
  chance now); measures in whole steps read by the signs of their cases (up to 14 % for the informed
  chooser before, 0.00 % after, 40 cells); the "at least" of a pick at its own level; one range on the
  page, in the report and in the document; `--report` for a measure only shown. Tables below.
- **A fresh reader**, twice, on the example picked on four held-back cases: the second read got the
  answer, what decided it, the rule and what may be done next; the pick's words were changed after the
  first read.
- **`python benchmarks/operator_mixes.py --seeds 5`**, before and after: identical to the digit.

  | problem | lhs only | local only | mix |
  |---|--:|--:|--:|
  | far | 1043.33 | 1098.02 | 1035.44 |
  | mature | 102.52 | 100.30 | 99.89 |

- **Gate**: (`python tasks.py check`, head fd02e46, 1 h 1 min): 3 failed, **5065 passed**, 5 skipped. One is the known `test_check_a_sample_that_fails_names_the_engineer_s_program` (the worktree's path contains "trees"; passes in a clone). The other two, both in `tests/test_picks_null.py`, never ran: Windows refused to start their worker processes (`OSError: [WinError 193]` launching the Store Python behind the venv), an environment failure, not a result. Run again alone at once: **17 passed** in 16 min (the binding cells 931 s). Beside the gate: another lane's app on port 8787 and a made-up study of it, about 1 % of one core.
- **Left, on purpose**: the one-measure check reads zero spread as certainty too (master, unchanged
  here; for the owner); picks are counted per study, so a duplicated study checks its held-back cases
  again (about 17 % for the informed chooser; documented, for the owner); a point that gains more on
  one case can read less sure (as with any rule on a mean and its spread; documented); Compare's
  headline words for a pick side (project 4); one-measure words a fresh reader stumbled on ("own
  defaults", "Rounds", "found, not recommended").

### Task 5 — the levels of a pick, measured (2026-12-02)

The null simulation is `tests/picks_null.py`. Every pick goes through the real `execute._extend_check`;
its `confirm` builds a `Comparison` with `measures` and `pick` and calls the real `_analyse`, and
`decision_of` answers. A pick of a checked combination under other roles goes through the real
`read_again` on that combination's stored runs, and reads nothing new. The world is the plan's: K
measures to maximise, positive values, per-case true gains N(0, case sd), run noise N(0, run sd), the
starting point's runs shared, one "must gain" measure, the others "may lose" 100 % (chance 1.0). A
study is "use" when any of its up to three picks says "use". The informed chooser ranks by what the
stored checks say of each measure (`gain_chance`), and asks `read_again` for every measure no more
than 0.001 short of the level (or above it): (a) is that pick, and the simulation asserts that its chance is the stored one
(to 1e-9). Stored checks are read from memory: on this machine opening a file just written costs about
3 ms, 70 % of a study's time. The studies of a cell run in blocks of 250, block b on
`Random(f"{seed}/{cell}/{b}")` (`picks_null.stream`, whose string a test pins: it holds `Cell`'s
repr). Pick 1 is shared by the choosers, and each chooser draws from its own stream after it, so two
levels on one seed meet the same worlds. The pool has 4 processes.

**Re-running.** From the worktree, with `PYTHONPATH` on it and on `tests/`, each command prints the
rows the tables below are made of (one JSON line per cell and chooser) and a `#` line per measurement:

- `python tests/picks_null.py --order 0` for (0);
- `python tests/picks_null.py --one-pick` for the check against the product's own null test;
- `python tests/picks_null.py --order 1` for (1), stopping at the first configuration that holds;
- `python tests/picks_null.py --order 2` for three held-back cases at `PICK_ALPHA` and the strict
  grid of (2);
- `python tests/picks_null.py` for (3);
- `python tests/picks_null.py --power` for the power table.

They call `order_0`, `one_pick`, `order_1`, `order_2(PICK_ALPHA)`, `_non_binding` and `power_table`
in `tests/picks_null.py`, the same calls of `rates` and `power` that made the tables, on four processes.

- **(0) ms per real `_analyse`** (four held-back cases, 400 comparisons each): K = 2: 1.03 (3 runs)
  and 1.39 (12 runs); K = 3: 1.29 and 1.74; K = 4: 1.53 and 2.21. The builder check expected about
  3.3. A study (search only and both informed choosers) takes 9 ms at K = 2 and 12 ms at K = 3.
- **The simulation against the product's own null test**: one pick, one measure, at 95 %, 20 000
  studies, seed 7: runs noisier than cases 8.71 ± 0.20 %, pure run noise 8.91 ± 0.20 %.
  `_settled_null_rate` measured 8.3 to 9.1 %, and the builder check 8.78 and 8.83 %.

**(1) The normal level.** Seed 1, 10 000 studies a cell. The cells are four settings × K = 2, 3 ×
(search only, informed), all on four held-back cases. "Informed" is the higher of with (b) and without
(b). A configuration holds when every cell's rate + 2 SE is under 10 %. The worst cell of each:

| configuration | worst search only | worst informed | holds |
|---|---|---|---|
| C0: 0.05/3, every pick read twice | 9.37 ± 0.29 (runs noisier, K = 3) | 18.06 ± 0.38 (runs noisier, K = 3) | no |
| C1: 0.05/3, the first pick read twice | 6.48 ± 0.25 (runs noisier, K = 2) | 14.29 ± 0.35 (runs noisier, K = 3) | no |
| C2: C1 with fresh start runs for picks 2 and 3 | 6.50 ± 0.25 (runs noisier, K = 3) | 13.84 ± 0.35 (cases noisier, K = 3) | no |
| C1 at 0.015 | 5.90 ± 0.24 (runs noisier, K = 3) | 12.94 ± 0.34 (runs noisier, K = 3) | no |
| C1 at 0.0125 | 4.93 ± 0.22 (runs noisier, K = 2) | 10.90 ± 0.31 (runs noisier, K = 3) | no |
| **C1 at 0.01** | 3.95 ± 0.19 (runs noisier, K = 2) | **8.87 ± 0.28** (runs noisier, K = 3) | **yes** |

C2 is dropped. Against C1, cell by cell, fresh start runs move the informed rate by −1.08 to +1.31
points. They lower it in four cells: runs noisier than cases K = 3 (−1.08), pure run noise K = 2 and
3 (−0.69, −0.63) and no repeated runs K = 3 (−0.35). They raise it in the other four: runs noisier
than cases K = 2 (+0.24), no repeated runs K = 2 (+0.10) and cases noisier than runs (+1.31 at K = 2,
+0.77 at K = 3). In no configuration do they decide whether it holds (Decision 2).
**Set: `SECOND_READ = (1,)`, `PICK_ALPHA = 0.01`.** That is the builder check's expectation (C1 at
0.01: 8.79 ± 0.20).

**m = 3 binds (Decision 42).** K = 2, 3 on three held-back cases at 0.01, seed 1, 10 000 studies:
the worst cell, cases noisier than runs, K = 3, informed with (b), is 9.47 ± 0.29, so rate + 2 SE
is **10.06 %: it does not hold**. **Set: `FEW_CASES = 4`.** Three held-back cases are read at the
strict level, and K = 2, 3, 4 on three cases joined the strict grid.

**(2) The strict level.** C1, seed 1, 10 000 studies a cell. The cells are K = 4 on four cases,
K = 2, 3, 4 on three, and K = 2, 3, 4 on two, in four settings, both choosers:

| level | K = 4, m = 4 and m = 3: worst | m = 2: worst | holds |
|---|---|---|---|
| 0.0075 | 9.08 ± 0.29 (cases noisier, K = 4, m = 3) | 11.01 ± 0.31 (cases noisier, K = 4, informed with (b)) | no |
| **0.006** | 7.59 ± 0.26 (cases noisier, K = 4, m = 3) | **9.11 ± 0.29** (cases noisier, K = 4, informed with (b)) | **yes** |

**Set: `PICK_ALPHA_STRICT = 0.006`.** Two held-back cases hold there, so `MIN_CASES` stays 2.
`pick_alpha(K, m)` is 0.006 for K ≥ 4 or m < 4 and 0.01 otherwise: 99 % and 99.4 %.

**(3) Printed, not binding** (`python tests/picks_null.py`, seed 1, 10 000 studies a cell, at the
normal level, C1). The extrapolating chooser (d) is well above 10 % wherever the cases' own spread
dominates: 17.75 to 34.24 %. That is open point 2 and Decision 38, and the reference has to limit
the 10 % to choosers who use the stored numbers of the checked points. K = 4 at the normal level
does not hold (11.32 ± 0.32 at worst), which is why K = 4 is strict. Eight held-back cases, a
first read of 2 runs, and the product's own second read of 3 → 6 runs all stay under the bound
(worst 8.42, 8.72 and 8.66).

**Power** (Step 4). One pick, K = 2, one true gain of 3 % (log 1.03) on the measure that must gain,
runs noisier than cases, 2000 studies, seed 4, in % ± SE:

| held-back cases | level | 3 → 6 runs | 3 → 12 runs |
|--:|--:|--:|--:|
| 4 | 95 % | 94.4 ± 0.5 | 96.4 ± 0.4 |
| 4 | 98.33 % | 77.7 ± 0.9 | 89.2 ± 0.7 |
| 4 | **99 %** (normal) | 65.8 ± 1.1 | 81.5 ± 0.9 |
| 4 | 99.4 % | 52.8 ± 1.1 | 70.5 ± 1.0 |
| 6 | 95 % | 99.5 ± 0.2 | 99.4 ± 0.2 |
| 6 | **99 %** (normal) | 95.2 ± 0.5 | 97.5 ± 0.3 |
| 8 | 99 % | 99.4 ± 0.2 | 99.5 ± 0.2 |
| 3 | 99 % | 37.9 ± 1.1 | 47.2 ± 1.1 |
| 3 | **99.4 %** (strict) | 25.9 ± 1.0 | 33.1 ± 1.1 |
| 2 | **99.4 %** (strict) | 8.2 ± 0.6 | 10.1 ± 0.7 |

The builder check measured 95, 80 and 69 % on four cases, and 95 % on six. Six held-back cases at
99 % find a 3 % gain 95 % of the time, and four cases 66 %. On three cases it is 26 % and on two
8 %: picks on fewer than four held-back cases are allowed and their false "use" stays under 10 %,
but they rarely find a real gain of this size. The reference's advice of six held-back cases
(Task 9) is measured here.

**Tests.** The fast tests in `tests/test_picks_null.py` (seed 3, 600 studies, informed without (b),
`PICK_ALPHA`, `SECOND_READ`) measured runs noisier than cases K = 2 7.17 ± 1.05, K = 3
6.50 ± 1.01, and pure run noise K = 3 7.00 ± 1.04. One pick at 95 % on 2000 studies:
8.90 ± 0.64. The fast file takes 30 s, 11 s of it in the three cells. The slow test (`test_every_binding_cell_..._two_standard_errors_clear`: 36 binding cells, 8 at 99 % and 28 at 99.4 %, 4000 studies, seed 2, four processes) passed in **613 s**, over the 8 minutes the plan allows. All of its cells but one held on 4000 studies (worst: 99 %, runs noisier than cases, K = 3, informed, 9.05 ± 0.45). The one, 99.4 %, cases noisier than runs, K = 4, m = 2, informed, held on its 20 000 at 8.76 ± 0.20. 92 % of the time is the real `_analyse`. The binding set grew by twelve strict cells when `FEW_CASES` became 4. The one lever left, sharing the two informed choosers' common picks, changes the random streams the tables above were measured on, so it is not taken: reported instead.

**Held-back cases that share content are refused** (Task 5's review, I1). The level counts each
content once, and the check would count each file. The reviewer's probe on the real path (three files of
two contents, read at 99.4 %, seed 11, 2000 studies) gave 22 to 30 % false "use" for the informed
chooser. So `plan_pick` and `declare` refuse such a pick, after the refusal of too few held-back cases,
and no such cell is simulated.

**The full tables** (rate ± SE in %; ✗: rate + 2 SE ≥ 10 %). Every row is one cell; "informed" is
the higher of its two columns.

*(1) The normal level; seed 1.*
**C0@0.01667** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 9.17 ± 0.29 | 13.60 ± 0.34 ✗ | 13.01 ± 0.34 ✗ | 13.60 ± 0.34 ✗ |
| runs noisier than cases | 3 | 4 | 9.37 ± 0.29 | 18.06 ± 0.38 ✗ | 16.58 ± 0.37 ✗ | 18.06 ± 0.38 ✗ |
| pure run noise | 2 | 4 | 8.84 ± 0.28 | 12.83 ± 0.33 ✗ | 12.81 ± 0.33 ✗ | 12.83 ± 0.33 ✗ |
| pure run noise | 3 | 4 | 9.34 ± 0.29 | 16.35 ± 0.37 ✗ | 16.83 ± 0.37 ✗ | 16.83 ± 0.37 ✗ |
| cases noisier than runs | 2 | 4 | 5.34 ± 0.22 | 10.06 ± 0.30 ✗ | 8.56 ± 0.28 | 10.06 ± 0.30 ✗ |
| cases noisier than runs | 3 | 4 | 5.11 ± 0.22 | 13.72 ± 0.34 ✗ | 12.01 ± 0.33 ✗ | 13.72 ± 0.34 ✗ |
| no repeated runs | 2 | 4 | 5.37 ± 0.23 | 7.43 ± 0.26 | 8.14 ± 0.27 | 8.14 ± 0.27 |
| no repeated runs | 3 | 4 | 5.18 ± 0.22 | 9.60 ± 0.29 ✗ | 11.33 ± 0.32 ✗ | 11.33 ± 0.32 ✗ |

**C1@0.01667** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 6.48 ± 0.25 | 9.74 ± 0.30 ✗ | 9.68 ± 0.30 ✗ | 9.74 ± 0.30 ✗ |
| runs noisier than cases | 3 | 4 | 6.44 ± 0.25 | 14.29 ± 0.35 ✗ | 13.97 ± 0.35 ✗ | 14.29 ± 0.35 ✗ |
| pure run noise | 2 | 4 | 6.11 ± 0.24 | 9.96 ± 0.30 ✗ | 9.46 ± 0.29 ✗ | 9.96 ± 0.30 ✗ |
| pure run noise | 3 | 4 | 6.44 ± 0.25 | 12.54 ± 0.33 ✗ | 13.08 ± 0.34 ✗ | 13.08 ± 0.34 ✗ |
| cases noisier than runs | 2 | 4 | 4.96 ± 0.22 | 9.53 ± 0.29 ✗ | 8.23 ± 0.27 | 9.53 ± 0.29 ✗ |
| cases noisier than runs | 3 | 4 | 4.70 ± 0.21 | 13.07 ± 0.34 ✗ | 11.72 ± 0.32 ✗ | 13.07 ± 0.34 ✗ |
| no repeated runs | 2 | 4 | 5.37 ± 0.23 | 7.43 ± 0.26 | 8.14 ± 0.27 | 8.14 ± 0.27 |
| no repeated runs | 3 | 4 | 5.18 ± 0.22 | 9.60 ± 0.29 ✗ | 11.33 ± 0.32 ✗ | 11.33 ± 0.32 ✗ |

**C2@0.01667** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 6.42 ± 0.25 | 9.98 ± 0.30 ✗ | 9.71 ± 0.30 ✗ | 9.98 ± 0.30 ✗ |
| runs noisier than cases | 3 | 4 | 6.50 ± 0.25 | 13.21 ± 0.34 ✗ | 11.98 ± 0.32 ✗ | 13.21 ± 0.34 ✗ |
| pure run noise | 2 | 4 | 6.08 ± 0.24 | 8.85 ± 0.28 | 9.27 ± 0.29 | 9.27 ± 0.29 |
| pure run noise | 3 | 4 | 6.39 ± 0.24 | 12.45 ± 0.33 ✗ | 12.23 ± 0.33 ✗ | 12.45 ± 0.33 ✗ |
| cases noisier than runs | 2 | 4 | 5.10 ± 0.22 | 10.84 ± 0.31 ✗ | 8.31 ± 0.28 | 10.84 ± 0.31 ✗ |
| cases noisier than runs | 3 | 4 | 5.14 ± 0.22 | 13.84 ± 0.35 ✗ | 11.40 ± 0.32 ✗ | 13.84 ± 0.35 ✗ |
| no repeated runs | 2 | 4 | 5.08 ± 0.22 | 7.32 ± 0.26 | 8.24 ± 0.27 | 8.24 ± 0.27 |
| no repeated runs | 3 | 4 | 4.95 ± 0.22 | 9.28 ± 0.29 | 10.98 ± 0.31 ✗ | 10.98 ± 0.31 ✗ |

**C1@0.01500** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 5.76 ± 0.23 | 8.81 ± 0.28 | 8.74 ± 0.28 | 8.81 ± 0.28 |
| runs noisier than cases | 3 | 4 | 5.90 ± 0.24 | 12.94 ± 0.34 ✗ | 12.90 ± 0.34 ✗ | 12.94 ± 0.34 ✗ |
| pure run noise | 2 | 4 | 5.43 ± 0.23 | 9.06 ± 0.29 | 8.59 ± 0.28 | 9.06 ± 0.29 |
| pure run noise | 3 | 4 | 5.73 ± 0.23 | 11.28 ± 0.32 ✗ | 11.85 ± 0.32 ✗ | 11.85 ± 0.32 ✗ |
| cases noisier than runs | 2 | 4 | 4.47 ± 0.21 | 8.64 ± 0.28 | 7.44 ± 0.26 | 8.64 ± 0.28 |
| cases noisier than runs | 3 | 4 | 4.23 ± 0.20 | 11.67 ± 0.32 ✗ | 10.66 ± 0.31 ✗ | 11.67 ± 0.32 ✗ |
| no repeated runs | 2 | 4 | 4.91 ± 0.22 | 6.60 ± 0.25 | 7.39 ± 0.26 | 7.39 ± 0.26 |
| no repeated runs | 3 | 4 | 4.60 ± 0.21 | 8.67 ± 0.28 | 10.18 ± 0.30 ✗ | 10.18 ± 0.30 ✗ |

**C1@0.01250** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 4.93 ± 0.22 | 7.62 ± 0.27 | 7.50 ± 0.26 | 7.62 ± 0.27 |
| runs noisier than cases | 3 | 4 | 4.91 ± 0.22 | 10.90 ± 0.31 ✗ | 10.90 ± 0.31 ✗ | 10.90 ± 0.31 ✗ |
| pure run noise | 2 | 4 | 4.55 ± 0.21 | 7.56 ± 0.26 | 7.27 ± 0.26 | 7.56 ± 0.26 |
| pure run noise | 3 | 4 | 4.85 ± 0.21 | 9.71 ± 0.30 ✗ | 10.09 ± 0.30 ✗ | 10.09 ± 0.30 ✗ |
| cases noisier than runs | 2 | 4 | 3.93 ± 0.19 | 7.47 ± 0.26 | 6.38 ± 0.24 | 7.47 ± 0.26 |
| cases noisier than runs | 3 | 4 | 3.49 ± 0.18 | 10.05 ± 0.30 ✗ | 8.99 ± 0.29 | 10.05 ± 0.30 ✗ |
| no repeated runs | 2 | 4 | 4.17 ± 0.20 | 5.50 ± 0.23 | 6.29 ± 0.24 | 6.29 ± 0.24 |
| no repeated runs | 3 | 4 | 3.92 ± 0.19 | 7.37 ± 0.26 | 8.76 ± 0.28 | 8.76 ± 0.28 |

**C1@0.01000** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 3.95 ± 0.19 | 6.17 ± 0.24 | 6.08 ± 0.24 | 6.17 ± 0.24 |
| runs noisier than cases | 3 | 4 | 3.89 ± 0.19 | 8.87 ± 0.28 | 8.69 ± 0.28 | 8.87 ± 0.28 |
| pure run noise | 2 | 4 | 3.58 ± 0.19 | 6.00 ± 0.24 | 5.79 ± 0.23 | 6.00 ± 0.24 |
| pure run noise | 3 | 4 | 3.87 ± 0.19 | 7.96 ± 0.27 | 8.16 ± 0.27 | 8.16 ± 0.27 |
| cases noisier than runs | 2 | 4 | 3.25 ± 0.18 | 6.10 ± 0.24 | 5.27 ± 0.22 | 6.10 ± 0.24 |
| cases noisier than runs | 3 | 4 | 2.97 ± 0.17 | 8.28 ± 0.28 | 7.08 ± 0.26 | 8.28 ± 0.28 |
| no repeated runs | 2 | 4 | 3.41 ± 0.18 | 4.42 ± 0.21 | 4.97 ± 0.22 | 4.97 ± 0.22 |
| no repeated runs | 3 | 4 | 3.08 ± 0.17 | 5.84 ± 0.23 | 7.23 ± 0.26 | 7.23 ± 0.26 |

*m = 3 at the normal level, and (2) the strict level; seed 1.*
**m=3 @0.01** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 3 | 3.76 ± 0.19 | 6.02 ± 0.24 | 6.00 ± 0.24 | 6.02 ± 0.24 |
| runs noisier than cases | 3 | 3 | 3.98 ± 0.20 | 8.47 ± 0.28 | 8.01 ± 0.27 | 8.47 ± 0.28 |
| pure run noise | 2 | 3 | 3.68 ± 0.19 | 6.16 ± 0.24 | 6.17 ± 0.24 | 6.17 ± 0.24 |
| pure run noise | 3 | 3 | 3.95 ± 0.19 | 9.06 ± 0.29 | 8.83 ± 0.28 | 9.06 ± 0.29 |
| cases noisier than runs | 2 | 3 | 3.17 ± 0.18 | 6.98 ± 0.25 | 5.21 ± 0.22 | 6.98 ± 0.25 |
| cases noisier than runs | 3 | 3 | 3.20 ± 0.18 | 9.47 ± 0.29 ✗ | 7.10 ± 0.26 | 9.47 ± 0.29 ✗ |
| no repeated runs | 2 | 3 | 2.96 ± 0.17 | 4.49 ± 0.21 | 5.02 ± 0.22 | 5.02 ± 0.22 |
| no repeated runs | 3 | 3 | 3.00 ± 0.17 | 5.52 ± 0.23 | 6.39 ± 0.24 | 6.39 ± 0.24 |

**strict @0.0075 K4m4+m3** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 4 | 4 | 2.95 ± 0.17 | 8.52 ± 0.28 | 8.19 ± 0.27 | 8.52 ± 0.28 |
| pure run noise | 4 | 4 | 2.68 ± 0.16 | 7.90 ± 0.27 | 7.68 ± 0.27 | 7.90 ± 0.27 |
| cases noisier than runs | 4 | 4 | 2.63 ± 0.16 | 8.23 ± 0.27 | 6.79 ± 0.25 | 8.23 ± 0.27 |
| no repeated runs | 4 | 4 | 2.13 ± 0.14 | 5.01 ± 0.22 | 6.42 ± 0.25 | 6.42 ± 0.25 |
| runs noisier than cases | 2 | 3 | 2.77 ± 0.16 | 4.45 ± 0.21 | 4.68 ± 0.21 | 4.68 ± 0.21 |
| runs noisier than cases | 3 | 3 | 2.97 ± 0.17 | 6.28 ± 0.24 | 5.88 ± 0.24 | 6.28 ± 0.24 |
| runs noisier than cases | 4 | 3 | 3.14 ± 0.17 | 8.11 ± 0.27 | 8.12 ± 0.27 | 8.12 ± 0.27 |
| pure run noise | 2 | 3 | 2.93 ± 0.17 | 4.61 ± 0.21 | 4.78 ± 0.21 | 4.78 ± 0.21 |
| pure run noise | 3 | 3 | 2.93 ± 0.17 | 6.80 ± 0.25 | 6.81 ± 0.25 | 6.81 ± 0.25 |
| pure run noise | 4 | 3 | 3.13 ± 0.17 | 7.65 ± 0.27 | 7.79 ± 0.27 | 7.79 ± 0.27 |
| cases noisier than runs | 2 | 3 | 2.42 ± 0.15 | 5.36 ± 0.23 | 3.91 ± 0.19 | 5.36 ± 0.23 |
| cases noisier than runs | 3 | 3 | 2.54 ± 0.16 | 7.56 ± 0.26 | 5.32 ± 0.22 | 7.56 ± 0.26 |
| cases noisier than runs | 4 | 3 | 2.57 ± 0.16 | 9.08 ± 0.29 | 6.84 ± 0.25 | 9.08 ± 0.29 |
| no repeated runs | 2 | 3 | 2.26 ± 0.15 | 3.37 ± 0.18 | 3.67 ± 0.19 | 3.67 ± 0.19 |
| no repeated runs | 3 | 3 | 2.36 ± 0.15 | 4.16 ± 0.20 | 4.75 ± 0.21 | 4.75 ± 0.21 |
| no repeated runs | 4 | 3 | 2.16 ± 0.15 | 5.27 ± 0.22 | 6.54 ± 0.25 | 6.54 ± 0.25 |

**strict @0.0075 m2** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 2 | 2.82 ± 0.17 | 5.01 ± 0.22 | 4.79 ± 0.21 | 5.01 ± 0.22 |
| runs noisier than cases | 3 | 2 | 3.05 ± 0.17 | 6.41 ± 0.24 | 6.71 ± 0.25 | 6.71 ± 0.25 |
| runs noisier than cases | 4 | 2 | 3.10 ± 0.17 | 7.50 ± 0.26 | 7.65 ± 0.27 | 7.65 ± 0.27 |
| pure run noise | 2 | 2 | 2.53 ± 0.16 | 4.36 ± 0.20 | 4.21 ± 0.20 | 4.36 ± 0.20 |
| pure run noise | 3 | 2 | 2.72 ± 0.16 | 5.78 ± 0.23 | 5.97 ± 0.24 | 5.97 ± 0.24 |
| pure run noise | 4 | 2 | 2.78 ± 0.16 | 7.84 ± 0.27 | 7.73 ± 0.27 | 7.84 ± 0.27 |
| cases noisier than runs | 2 | 2 | 2.68 ± 0.16 | 6.40 ± 0.24 | 4.28 ± 0.20 | 6.40 ± 0.24 |
| cases noisier than runs | 3 | 2 | 3.14 ± 0.17 | 9.25 ± 0.29 | 5.89 ± 0.24 | 9.25 ± 0.29 |
| cases noisier than runs | 4 | 2 | 2.89 ± 0.17 | 11.01 ± 0.31 ✗ | 7.27 ± 0.26 | 11.01 ± 0.31 ✗ |
| no repeated runs | 2 | 2 | 2.16 ± 0.15 | 3.08 ± 0.17 | 3.55 ± 0.19 | 3.55 ± 0.19 |
| no repeated runs | 3 | 2 | 2.21 ± 0.15 | 3.99 ± 0.20 | 4.97 ± 0.22 | 4.97 ± 0.22 |
| no repeated runs | 4 | 2 | 2.27 ± 0.15 | 4.98 ± 0.22 | 6.50 ± 0.25 | 6.50 ± 0.25 |

**strict @0.006 K4m4+m3** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 4 | 4 | 2.44 ± 0.15 | 7.06 ± 0.26 | 6.68 ± 0.25 | 7.06 ± 0.26 |
| pure run noise | 4 | 4 | 2.14 ± 0.14 | 6.31 ± 0.24 | 6.31 ± 0.24 | 6.31 ± 0.24 |
| cases noisier than runs | 4 | 4 | 2.13 ± 0.14 | 6.96 ± 0.25 | 5.62 ± 0.23 | 6.96 ± 0.25 |
| no repeated runs | 4 | 4 | 1.63 ± 0.13 | 4.01 ± 0.20 | 5.09 ± 0.22 | 5.09 ± 0.22 |
| runs noisier than cases | 2 | 3 | 2.23 ± 0.15 | 3.50 ± 0.18 | 3.69 ± 0.19 | 3.69 ± 0.19 |
| runs noisier than cases | 3 | 3 | 2.51 ± 0.16 | 5.19 ± 0.22 | 4.73 ± 0.21 | 5.19 ± 0.22 |
| runs noisier than cases | 4 | 3 | 2.46 ± 0.15 | 6.38 ± 0.24 | 6.58 ± 0.25 | 6.58 ± 0.25 |
| pure run noise | 2 | 3 | 2.34 ± 0.15 | 3.67 ± 0.19 | 3.83 ± 0.19 | 3.83 ± 0.19 |
| pure run noise | 3 | 3 | 2.38 ± 0.15 | 5.36 ± 0.23 | 5.47 ± 0.23 | 5.47 ± 0.23 |
| pure run noise | 4 | 3 | 2.49 ± 0.16 | 6.25 ± 0.24 | 6.42 ± 0.25 | 6.42 ± 0.25 |
| cases noisier than runs | 2 | 3 | 1.92 ± 0.14 | 4.38 ± 0.20 | 3.00 ± 0.17 | 4.38 ± 0.20 |
| cases noisier than runs | 3 | 3 | 2.17 ± 0.15 | 6.41 ± 0.24 | 4.40 ± 0.21 | 6.41 ± 0.24 |
| cases noisier than runs | 4 | 3 | 2.02 ± 0.14 | 7.59 ± 0.26 | 5.57 ± 0.23 | 7.59 ± 0.26 |
| no repeated runs | 2 | 3 | 1.77 ± 0.13 | 2.74 ± 0.16 | 2.95 ± 0.17 | 2.95 ± 0.17 |
| no repeated runs | 3 | 3 | 1.88 ± 0.14 | 3.38 ± 0.18 | 3.74 ± 0.19 | 3.74 ± 0.19 |
| no repeated runs | 4 | 3 | 1.76 ± 0.13 | 4.30 ± 0.20 | 5.38 ± 0.23 | 5.38 ± 0.23 |

**strict @0.006 m2** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 2 | 2.29 ± 0.15 | 4.13 ± 0.20 | 3.79 ± 0.19 | 4.13 ± 0.20 |
| runs noisier than cases | 3 | 2 | 2.49 ± 0.16 | 5.25 ± 0.22 | 5.49 ± 0.23 | 5.49 ± 0.23 |
| runs noisier than cases | 4 | 2 | 2.32 ± 0.15 | 5.89 ± 0.24 | 6.02 ± 0.24 | 6.02 ± 0.24 |
| pure run noise | 2 | 2 | 2.05 ± 0.14 | 3.63 ± 0.19 | 3.46 ± 0.18 | 3.63 ± 0.19 |
| pure run noise | 3 | 2 | 2.17 ± 0.15 | 4.71 ± 0.21 | 4.87 ± 0.22 | 4.87 ± 0.22 |
| pure run noise | 4 | 2 | 2.13 ± 0.14 | 6.26 ± 0.24 | 6.19 ± 0.24 | 6.26 ± 0.24 |
| cases noisier than runs | 2 | 2 | 2.14 ± 0.14 | 5.27 ± 0.22 | 3.55 ± 0.19 | 5.27 ± 0.22 |
| cases noisier than runs | 3 | 2 | 2.52 ± 0.16 | 7.63 ± 0.27 | 4.81 ± 0.21 | 7.63 ± 0.27 |
| cases noisier than runs | 4 | 2 | 2.31 ± 0.15 | 9.11 ± 0.29 | 5.87 ± 0.24 | 9.11 ± 0.29 |
| no repeated runs | 2 | 2 | 1.73 ± 0.13 | 2.50 ± 0.16 | 2.74 ± 0.16 | 2.74 ± 0.16 |
| no repeated runs | 3 | 2 | 1.75 ± 0.13 | 3.35 ± 0.18 | 3.95 ± 0.19 | 3.95 ± 0.19 |
| no repeated runs | 4 | 2 | 1.85 ± 0.13 | 4.02 ± 0.20 | 5.18 ± 0.22 | 5.18 ± 0.22 |

*(3) Printed, not binding (`python tests/picks_null.py`); seed 1, at 99 %.*
**(d) extrapolating, m = 4** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | extrapolating |
|---|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 4.21 ± 0.20 |
| runs noisier than cases | 3 | 4 | 4.07 ± 0.20 |
| pure run noise | 2 | 4 | 3.58 ± 0.19 |
| pure run noise | 3 | 4 | 3.97 ± 0.20 |
| cases noisier than runs | 2 | 4 | 17.75 ± 0.38 ✗ |
| cases noisier than runs | 3 | 4 | 23.76 ± 0.43 ✗ |
| no repeated runs | 2 | 4 | 24.03 ± 0.43 ✗ |
| no repeated runs | 3 | 4 | 34.24 ± 0.47 ✗ |

**K = 4 at the normal level** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 4 | 4 | 3.87 ± 0.19 | 11.32 ± 0.32 ✗ | 10.72 ± 0.31 ✗ | 11.32 ± 0.32 ✗ |
| pure run noise | 4 | 4 | 3.79 ± 0.19 | 10.34 ± 0.30 ✗ | 10.50 ± 0.31 ✗ | 10.50 ± 0.31 ✗ |
| cases noisier than runs | 4 | 4 | 3.42 ± 0.18 | 10.48 ± 0.31 ✗ | 9.04 ± 0.29 | 10.48 ± 0.31 ✗ |
| no repeated runs | 4 | 4 | 2.77 ± 0.16 | 6.79 ± 0.25 | 8.68 ± 0.28 | 8.68 ± 0.28 |

**m = 8** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 8 | 3.91 ± 0.19 | 7.20 ± 0.26 | 6.49 ± 0.25 | 7.20 ± 0.26 |
| runs noisier than cases | 3 | 8 | 4.06 ± 0.20 | 8.24 ± 0.27 | 8.42 ± 0.28 | 8.42 ± 0.28 |
| pure run noise | 2 | 8 | 3.63 ± 0.19 | 5.98 ± 0.24 | 5.87 ± 0.24 | 5.98 ± 0.24 |
| pure run noise | 3 | 8 | 3.95 ± 0.19 | 8.08 ± 0.27 | 8.42 ± 0.28 | 8.42 ± 0.28 |
| cases noisier than runs | 2 | 8 | 3.15 ± 0.17 | 6.13 ± 0.24 | 5.26 ± 0.22 | 6.13 ± 0.24 |
| cases noisier than runs | 3 | 8 | 2.92 ± 0.17 | 7.56 ± 0.26 | 6.79 ± 0.25 | 7.56 ± 0.26 |
| no repeated runs | 2 | 8 | 2.81 ± 0.17 | 3.93 ± 0.19 | 4.60 ± 0.21 | 4.60 ± 0.21 |
| no repeated runs | 3 | 8 | 2.92 ± 0.17 | 5.95 ± 0.24 | 6.81 ± 0.25 | 6.81 ± 0.25 |

**first read of 2 runs** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 3.78 ± 0.19 | 6.59 ± 0.25 | 6.77 ± 0.25 | 6.77 ± 0.25 |
| runs noisier than cases | 3 | 4 | 3.91 ± 0.19 | 8.70 ± 0.28 | 8.19 ± 0.27 | 8.70 ± 0.28 |
| pure run noise | 2 | 4 | 3.75 ± 0.19 | 5.89 ± 0.24 | 5.81 ± 0.23 | 5.89 ± 0.24 |
| pure run noise | 3 | 4 | 3.68 ± 0.19 | 8.13 ± 0.27 | 7.89 ± 0.27 | 8.13 ± 0.27 |
| cases noisier than runs | 2 | 4 | 3.16 ± 0.17 | 6.58 ± 0.25 | 4.93 ± 0.22 | 6.58 ± 0.25 |
| cases noisier than runs | 3 | 4 | 3.04 ± 0.17 | 8.72 ± 0.28 | 6.91 ± 0.25 | 8.72 ± 0.28 |
| no repeated runs | 2 | 4 | 3.04 ± 0.17 | 4.20 ± 0.20 | 4.81 ± 0.21 | 4.81 ± 0.21 |
| no repeated runs | 3 | 4 | 3.06 ± 0.17 | 5.76 ± 0.23 | 7.61 ± 0.27 | 7.61 ± 0.27 |

**second read of 6 runs (the product's allowance)** (10000 studies a cell, seed 1; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 3.32 ± 0.18 | 6.27 ± 0.24 | 5.48 ± 0.23 | 6.27 ± 0.24 |
| runs noisier than cases | 3 | 4 | 3.99 ± 0.20 | 8.48 ± 0.28 | 8.41 ± 0.28 | 8.48 ± 0.28 |
| pure run noise | 2 | 4 | 3.46 ± 0.18 | 6.06 ± 0.24 | 6.03 ± 0.24 | 6.06 ± 0.24 |
| pure run noise | 3 | 4 | 3.76 ± 0.19 | 7.38 ± 0.26 | 7.52 ± 0.26 | 7.52 ± 0.26 |
| cases noisier than runs | 2 | 4 | 2.88 ± 0.17 | 5.61 ± 0.23 | 5.07 ± 0.22 | 5.61 ± 0.23 |
| cases noisier than runs | 3 | 4 | 3.17 ± 0.18 | 8.66 ± 0.28 | 7.15 ± 0.26 | 8.66 ± 0.28 |
| no repeated runs | 2 | 4 | 3.04 ± 0.17 | 4.55 ± 0.21 | 5.09 ± 0.22 | 5.09 ± 0.22 |
| no repeated runs | 3 | 4 | 3.05 ± 0.17 | 5.63 ± 0.23 | 6.88 ± 0.25 | 6.88 ± 0.25 |

### Project 3 / whole-branch: picks across runs (2026-12-02)

The starting point's held-back runs are cached per run (`runs/<id>/confirm/picks/cache/`), while the
count, the family and the level of the picks are per study: picks of one study made in different runs
read fresh starting runs. That is configuration C2 of (1), which Task 5 measured only at 0.05/3. It is
measured here at the levels the product uses, on every binding cell (`picks_null.binding_cells`, the
slow test's 36 cells), at the level a pick on it is read at: 99 % (`PICK_ALPHA`) for two and three
measures on four held-back cases, 99.4 % (`PICK_ALPHA_STRICT`) for the rest; C1's second read
(`SECOND_READ = (1,)`), fresh starting runs for every pick (`Rule(alpha, SECOND_READ,
fresh_start=True)`), both choosers, 10 000 studies a cell. **Seed 1202**, fixed and written in the run's
log before any result was seen, for every cell; four processes, nothing else heavy beside it.
Re-running: `python tests/picks_null.py --across-runs` (`across_runs`). It took 292 s at 99 % and
1139 s at 99.4 %.

| level | worst search only | worst informed | holds |
|---|---|---|---|
| 99 % (8 cells) | 4.03 ± 0.20 (pure run noise, K = 3, m = 4) | **8.79 ± 0.28** (cases noisier than runs, K = 3, m = 4): rate + 2 SE 9.36 % | **yes** |
| 99.4 % (28 cells) | 2.66 ± 0.16 (runs noisier than cases, K = 4, m = 3) | **8.49 ± 0.28** (cases noisier than runs, K = 4, m = 2): rate + 2 SE 9.05 % | **yes** |

Every cell's rate + 2 SE is under 10 %; no pick was read more than twice, and no study made more than
three picks. The tightest cells are those of the shared starting runs (C1: 8.87 ± 0.28 at 99 %, 9.11 ±
0.29 at 99.4 %, seed 1), on another seed, so the two are not paired cell by cell. Nothing in the product
changed; the reference's "Who the 10 % is for" says that picks made in other runs of a study were
measured too.

**C2 across runs @0.01** (10000 studies a cell, seed 1202; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 2 | 4 | 3.92 ± 0.19 | 5.87 ± 0.24 | 5.72 ± 0.23 | 5.87 ± 0.24 |
| pure run noise | 2 | 4 | 3.87 ± 0.19 | 5.60 ± 0.23 | 5.63 ± 0.23 | 5.63 ± 0.23 |
| cases noisier than runs | 2 | 4 | 2.71 ± 0.16 | 6.02 ± 0.24 | 4.80 ± 0.21 | 6.02 ± 0.24 |
| no repeated runs | 2 | 4 | 3.02 ± 0.17 | 4.24 ± 0.20 | 5.11 ± 0.22 | 5.11 ± 0.22 |
| runs noisier than cases | 3 | 4 | 4.00 ± 0.20 | 8.11 ± 0.27 | 7.94 ± 0.27 | 8.11 ± 0.27 |
| pure run noise | 3 | 4 | 4.03 ± 0.20 | 8.15 ± 0.27 | 7.73 ± 0.27 | 8.15 ± 0.27 |
| cases noisier than runs | 3 | 4 | 3.26 ± 0.18 | 8.79 ± 0.28 | 6.89 ± 0.25 | 8.79 ± 0.28 |
| no repeated runs | 3 | 4 | 2.99 ± 0.17 | 5.68 ± 0.23 | 6.96 ± 0.25 | 6.96 ± 0.25 |

**C2 across runs @0.006** (10000 studies a cell, seed 1202; rate ± SE in %, ✗: rate + 2 SE ≥ 10 %)

| setting | K | m | search only | informed with (b) | informed without (b) | informed |
|---|--:|--:|--:|--:|--:|--:|
| runs noisier than cases | 4 | 4 | 2.30 ± 0.15 | 5.95 ± 0.24 | 5.56 ± 0.23 | 5.95 ± 0.24 |
| pure run noise | 4 | 4 | 2.25 ± 0.15 | 5.30 ± 0.22 | 5.41 ± 0.23 | 5.41 ± 0.23 |
| cases noisier than runs | 4 | 4 | 1.69 ± 0.13 | 7.02 ± 0.26 | 5.10 ± 0.22 | 7.02 ± 0.26 |
| no repeated runs | 4 | 4 | 1.65 ± 0.13 | 4.25 ± 0.20 | 5.17 ± 0.22 | 5.17 ± 0.22 |
| runs noisier than cases | 2 | 3 | 2.50 ± 0.16 | 3.86 ± 0.19 | 3.85 ± 0.19 | 3.86 ± 0.19 |
| pure run noise | 2 | 3 | 2.06 ± 0.14 | 3.13 ± 0.17 | 3.16 ± 0.17 | 3.16 ± 0.17 |
| cases noisier than runs | 2 | 3 | 2.23 ± 0.15 | 4.70 ± 0.21 | 3.55 ± 0.19 | 4.70 ± 0.21 |
| no repeated runs | 2 | 3 | 1.84 ± 0.13 | 2.35 ± 0.15 | 3.13 ± 0.17 | 3.13 ± 0.17 |
| runs noisier than cases | 3 | 3 | 2.54 ± 0.16 | 4.78 ± 0.21 | 4.77 ± 0.21 | 4.78 ± 0.21 |
| pure run noise | 3 | 3 | 2.23 ± 0.15 | 4.95 ± 0.22 | 4.91 ± 0.22 | 4.95 ± 0.22 |
| cases noisier than runs | 3 | 3 | 1.99 ± 0.14 | 6.45 ± 0.25 | 4.41 ± 0.21 | 6.45 ± 0.25 |
| no repeated runs | 3 | 3 | 1.94 ± 0.14 | 3.32 ± 0.18 | 4.18 ± 0.20 | 4.18 ± 0.20 |
| runs noisier than cases | 4 | 3 | 2.66 ± 0.16 | 5.80 ± 0.23 | 5.84 ± 0.23 | 5.84 ± 0.23 |
| pure run noise | 4 | 3 | 2.39 ± 0.15 | 6.14 ± 0.24 | 5.95 ± 0.24 | 6.14 ± 0.24 |
| cases noisier than runs | 4 | 3 | 2.04 ± 0.14 | 7.65 ± 0.27 | 5.20 ± 0.22 | 7.65 ± 0.27 |
| no repeated runs | 4 | 3 | 2.07 ± 0.14 | 4.34 ± 0.20 | 5.41 ± 0.23 | 5.41 ± 0.23 |
| runs noisier than cases | 2 | 2 | 2.30 ± 0.15 | 3.41 ± 0.18 | 3.61 ± 0.19 | 3.61 ± 0.19 |
| pure run noise | 2 | 2 | 2.38 ± 0.15 | 3.46 ± 0.18 | 3.74 ± 0.19 | 3.74 ± 0.19 |
| cases noisier than runs | 2 | 2 | 2.35 ± 0.15 | 5.17 ± 0.22 | 3.68 ± 0.19 | 5.17 ± 0.22 |
| no repeated runs | 2 | 2 | 1.90 ± 0.14 | 2.70 ± 0.16 | 2.98 ± 0.17 | 2.98 ± 0.17 |
| runs noisier than cases | 3 | 2 | 2.41 ± 0.15 | 4.71 ± 0.21 | 4.84 ± 0.21 | 4.84 ± 0.21 |
| pure run noise | 3 | 2 | 2.36 ± 0.15 | 4.59 ± 0.21 | 4.41 ± 0.21 | 4.59 ± 0.21 |
| cases noisier than runs | 3 | 2 | 2.29 ± 0.15 | 7.10 ± 0.26 | 4.60 ± 0.21 | 7.10 ± 0.26 |
| no repeated runs | 3 | 2 | 1.83 ± 0.13 | 3.63 ± 0.19 | 4.47 ± 0.21 | 4.47 ± 0.21 |
| runs noisier than cases | 4 | 2 | 2.39 ± 0.15 | 6.15 ± 0.24 | 5.78 ± 0.23 | 6.15 ± 0.24 |
| pure run noise | 4 | 2 | 2.11 ± 0.14 | 5.57 ± 0.23 | 5.88 ± 0.24 | 5.88 ± 0.24 |
| cases noisier than runs | 4 | 2 | 2.11 ± 0.14 | 8.49 ± 0.28 | 5.86 ± 0.23 | 8.49 ± 0.28 |
| no repeated runs | 4 | 2 | 1.64 ± 0.13 | 4.07 ± 0.20 | 5.13 ± 0.22 | 5.13 ± 0.22 |

### Project 3 / statistician 1: measures whose per-case gains tie (2026-12-02)

The statistician's C1: a measure whose held-back cases all moved by the same amount (a count, a program
that repeats each case) had a spread of 0, and the posterior read that as certainty, a chance of 100 %
from two cases. Now, for a pick only, such gains get no t chance but the sign-flip bound of n cases with
a result: 1 − 2^−n beyond the line (0 to gain, minus the allowance to lose no more), 2^−n short of it,
0.5 on it. Under a null symmetric around the line each case's gain falls on either side of it with
chance 1/2 whatever its size, and only all n on one side are this far from it: 2^−n is the exact p-value.
A use on gains that tie needs seven held-back cases at 99 % and eight at 99.4 %.

The worlds (`picks_null.LATTICES`, `python tests/picks_null.py --lattice`): two measures, every run of a
case the same (the starting point's too), a combination's true per-case gain a whole number of steps of
log 1.25 drawn from the shares below, symmetric around 0; the other measure may lose 100 %, which it
always passes. Exact: every pattern of the must-gain measure's steps through the real `check`
(`_extend_check`, `_analyse`, `decision_of`), three search-only picks 1 − (1 − q)³. Simulated: 2000
studies a cell, **seed 1303**, fixed in the code before any run; the worst cell after the fix again on
10 000 studies.

**Exact, three search-only picks** (q one pick; rate of studies with a false *use*, %)

| world | cases held back | level | before | after |
|---|--:|--:|--:|--:|
| −1, 0, +1 (1/3 each) | 2 | 99.4 % | 29.77 (q 11.11) | 0.00 |
| −1, 0, +1 (1/3 each) | 3 | 99.4 % | 10.70 (q 3.70) | 0.00 |
| −1, 0, +1 (1/3 each) | 4 | 99 % | 3.66 (q 1.23) | 0.00 |
| 0 (60 %), −1, +1 (20 % each) | 2 | 99.4 % | 11.53 (q 4.00) | 0.00 |
| 0 (60 %), −1, +1 (20 % each) | 3 | 99.4 % | 2.38 (q 0.80) | 0.00 |
| 0 (60 %), −1, +1 (20 % each) | 4 | 99 % | 0.48 (q 0.16) | 0.00 |
| −2 to +2 (1/5 each) | 2 | 99.4 % | 22.13 (q 8.00) | 0.00 |
| −2 to +2 (1/5 each) | 3 | 99.4 % | 4.72 (q 1.60) | 0.00 |
| −2 to +2 (1/5 each) | 4 | 99 % | 7.49 (q 2.56) | 6.57 (q 2.24) |

The "before" column is the statistician's `discrete.py`, reproduced to the digit. What is left after the
fix comes from no pattern that ties: 2, 2, 2, 1 (t chance 99.70 %), 2, 2, 1, 1 (99.31 %) and 2, 1, 1, 1
(99.23 %) in any order, 14 of the 625 patterns.

**Simulated, both choosers** (2000 studies a cell, seed 1303; rate ± SE in %)

| world | cases held back | before: search only / with (b) / without (b) | after: search only / with (b) / without (b) |
|---|--:|---|---|
| −1, 0, +1 | 2 | 31.00 ± 1.03 / 44.20 ± 1.11 / 45.85 ± 1.11 | 0 / 0 / 0 |
| −1, 0, +1 | 3 | 10.65 ± 0.69 / 14.90 ± 0.80 / 16.45 ± 0.83 | 0 / 0 / 0 |
| −1, 0, +1 | 4 | 3.65 ± 0.42 / 4.45 ± 0.46 / 4.80 ± 0.48 | 0 / 0 / 0 |
| 0 (60 %), ±1 | 2 | 11.75 ± 0.72 / 19.30 ± 0.88 / 17.90 ± 0.86 | 0 / 0 / 0 |
| 0 (60 %), ±1 | 3 | 2.25 ± 0.33 / 3.10 ± 0.39 / 3.70 ± 0.42 | 0 / 0 / 0 |
| 0 (60 %), ±1 | 4 | 0.25 ± 0.11 / 0.55 ± 0.17 / 0.65 ± 0.18 | 0 / 0 / 0 |
| −2 to +2 | 2 | 22.50 ± 0.93 / 33.15 ± 1.05 / 31.85 ± 1.04 | 0 / 0 / 0 |
| −2 to +2 | 3 | 4.60 ± 0.47 / 6.25 ± 0.54 / 7.95 ± 0.60 | 0 / 0 / 0 |
| −2 to +2 | 4 | 8.45 ± 0.62 / 11.00 ± 0.70 / 13.05 ± 0.75 | 7.10 ± 0.57 / 9.65 ± 0.66 / 11.05 ± 0.70 |

The last cell after the fix on 10 000 studies (seed 1303): search only 6.33 ± 0.24, informed with (b)
9.18 ± 0.29, **informed without (b) 10.59 ± 0.31** (rate + 2 SE 11.21 %). The search-only chooser holds
in every lattice world; the informed one does not in this one, where the t chance of four whole-step
gains that nearly tie (2, 1, 1, 1) passes 99 % and the informed chooser looks at both measures of every
checked pick. The reference's "Who the 10 % is for" says so: for measures whose gains can tie the 10 %
is claimed for the search-only chooser alone. A fast test of `tests/test_picks_null.py` asserts the
exact column.

Also in this round: a pick's "gains at least x %" is the bound at its comparison's own level (I1: 1.3 %
where the 95 % bound said 2.0 %, for per-case gains of 2, 3.5, 3 and 2.5 % at 99 %); the keep sentence
of a may-lose measure names whose chance it is (I2); a pick that would pass alone says the level it
needs (M4); the reference says what a copied study and a changed held-back case file do to the count
(I3, M2). The one-measure check, goals in order, bake-offs and kinds of case are unchanged, and
`tests/golden/verdicts.json` is byte-identical.

### Project 3 / statistician 2: measures in whole steps read by their signs (2026-12-02)

The statistician's J1: after round 1 the informed chooser still read a false *use* in up to 14.12 ± 0.35 %
of studies on measures whose values are whole steps (three measures, four held-back cases, steps −2 to +2;
13.56 % on five cases; 11.51 % on whole counts from unequal starts compared in percent), from near-ties
such as 2, 1, 1, 1 that a posterior on four cases reads as 99.2 %. Now a pick's measure is read by its
signs (`confirm._by_signs`) when two per-case gains are the same to the last bits, or when its values
have a quantum (`confirm.quantum`: the fewest decimals, at most six, that make every value of it in the
comparison whole; then the gcd of their differences) and its per-case differences in its own units lie
within one quantum of each other. Its chance is then the exact sign-flip chance
(`confirm.sign_flip_chance`): of the 2^n sign patterns of the per-case distances from the line, the share
whose sum stays short of the observed one when that is beyond the line, the share at or below it when it
is short, 0.5 on the line; counted by halves up to 30 cases, the normal limit of the same sum beyond.
Its "gains at least" is no higher than its smallest per-case gain.

**Re-measured through the real path** (`python tests/picks_null.py --whole-steps --studies 10000
--processes 3`): `WHOLE_STEP_CELLS`, each at the level a pick on it is read at, the second read for
`SECOND_READ`, both choosers, 10 000 studies a cell, **seed 2606**, fixed in the code and written down
before any result. The count worlds (`picks_null.COUNTS`): a starting count of 3 to 8 per study, measure
and held-back case, repeated on every run, plus a step of the setting's shares, compared in percent.
About 9 minutes on three processes.

| world | measures | held-back cases | level | search only | informed with (b) | informed without (b) |
|---|--:|--:|--:|--:|--:|--:|
| steps −2 to +2 | 3 | 4 | 99 % | 0.00 | 0.00 | 0.00 |
| steps −2 to +2 | 2 | 4 | 99 % | 0.00 | 0.00 | 0.00 |
| steps −1, 0, +1 | 3 | 5 | 99 % | 0.00 | 0.00 | 0.00 |
| steps −2 to +2 | 3 | 5 | 99 % | 0.00 | 0.00 | 0.00 |
| steps −1, 0, +1 | 3 | 6 | 99 % | 0.00 | 0.00 | 0.00 |
| steps −2 to +2 | 3 | 6 | 99 % | 0.00 | 0.00 | 0.00 |
| counts 3 to 8, −1, 0, +1 | 2 | 4 | 99 % | 0.00 | 0.00 | 0.00 |
| counts 3 to 8, −1, 0, +1 | 3 | 4 | 99 % | 0.00 | 0.00 | 0.00 |
| counts 3 to 8, −2 to +2 | 2 | 4 | 99 % | 0.00 | 0.00 | 0.00 |
| counts 3 to 8, −2 to +2 | 3 | 4 | 99 % | 0.00 | 0.00 | 0.00 |

Not one false *use* in 100 000 studies, by any chooser: on six held-back cases or fewer the signs cannot show 99 %
(1 − 2^−6 = 98.4 %), and in these worlds every measure is read by its signs. The exact lattice table of
statistician 1 (`--lattice`) is now 0.00 in every row. The reference's "Who the 10 % is for" claims the
10 % for both choosers again.

**The Gaussian worlds do not trigger it.** Counted with a wrapper of `_analyse_measures` through
`picks_null.rates` (one process, 2000 studies a cell, seed 2707): "no repeated runs", three measures, four
cases, 41 325 measure reads, 0 by signs; "cases noisier than runs", two measures, two cases, 28 618, 0;
"runs noisier than cases", three measures, four cases, 46 233, 0. Values of the form 100·e^x have no
quantum within six decimals, and two equal per-case gains have probability 0, so the Gaussian tables
above stand as they are.

Also in this round: a pick's page draws its range at the comparison's own level (`bound_pct`,
`range_pct`, `range_name`), whose low end is its sentence's "at least", and no range for a measure that
moved the same on every held-back case (J2); `study pick --report MEASURE` and the API's `report` show a
measure without judging it, and the plan notes a may-lose measure the search shows exactly unchanged
(J3); a measure whose gains tie is said by what it did on every held-back case (K2); the reference and
the skill name the class "values in whole steps of some unit" (K3).

### Project 3 / statistician 3: what a measure read by its signs shows, and the power of counts (2026-12-02)

The statistician's round 3 (`.superpowers`, not tracked; scripts in the session's scratchpad `stat3/`):
null rates stay inside the claim (share worlds with no decimal step, seed 3303, at most 4.77 ± 0.21 %,
rate + 2 SE 5.20 %), and three findings, ruled as follows.

- **L1, documented, not changed.** The signs gate is not monotone case by case (+3 on every case reads
  keep, 94 %; +1, +2, +3, +1 reads use) and depends on how the values are written (shares or scaled
  counts have no decimal step). The reference says which measures are read by signs, that values with no
  decimal step are read by the posterior unless two cases tie, and that a point that gains more on one
  case can read less sure.
- **L2.** A measure read by its signs has no posterior bound and no range: `bound` and `range_at_level`
  are null in `comparison.json`, `bound_pct`, `range_pct` and `range_name` null in the verdict, with
  `by_signs` true. Its sentence says what its cases did ("gains at least x on every held-back case", the
  smallest gain, or "gains x on average over its n held-back cases") and "read by the signs of its n
  held-back cases"; the page's caption says the same and draws no range. K1: a keep read by signs says
  how much its n cases can show by their signs.
- **K2.** Above 30 held-back cases the sign-flip chance is counted exactly over the distinct sums
  (statistician 3's 31 cases, sum 17: 0.99368, a keep at 99.4 %, where the normal limit said 0.99524).
- **L3, the power of a count measure,** copied from the statistician's run (seed 3404, fixed before it
  ran, 10 000 picks a cell, code at e02ff8f: one pick of two measures, the other allowed any loss, a count
  starting at 3 to 8 on each held-back case plus a true gain drawn per case, every run the same, 99 %).
  The decisions it measures are those of this commit too: L2 and K2 change words, bounds and the count
  above 30 cases, not a chance on eight cases or fewer.

**Power of a count measure**

| A count's true gain per case | held-back cases | a pick reads *use* |
|---|--:|--:|
| 0, +1 or +2 (a third each) | 4 | 0.00 % ± 0.00 |
| 0, +1 or +2 (a third each) | 6 | 5.26 % ± 0.22 |
| 0, +1 or +2 (a third each) | 8 | 19.76 % ± 0.40 |
| +1, +2 or +3 (a third each) | 4 | 15.22 % ± 0.36 |
| +1, +2 or +3 (a third each) | 6 | 25.46 % ± 0.44 |
| +1, +2 or +3 (a third each) | 8 | 100.00 % ± 0.00 |
| −1 to +3 (a fifth each) | 4 | 2.09 % ± 0.14 |
| −1 to +3 (a fifth each) | 6 | 3.93 % ± 0.19 |
| −1 to +3 (a fifth each) | 8 | 7.65 % ± 0.27 |

For comparison, the same picks with the whole-steps gate off (b0783f8's rule, exact ties still by signs),
a rule whose false *use* on such measures reached 14 %:

| A count's true gain per case | held-back cases | rate with the whole-steps gate off |
|---|--:|--:|
| 0, +1 or +2 (a third each) | 4 | 13.05 ± 0.34 |
| 0, +1 or +2 (a third each) | 6 | 29.46 ± 0.46 |
| 0, +1 or +2 (a third each) | 8 | 58.44 ± 0.49 |
| +1, +2 or +3 (a third each) | 4 | 53.60 ± 0.50 |
| +1, +2 or +3 (a third each) | 6 | 98.40 ± 0.13 |
| +1, +2 or +3 (a third each) | 8 | 100.00 |
| −1 to +3 (a fifth each) | 4 | 6.78 ± 0.25 |
| −1 to +3 (a fifth each) | 6 | 10.79 ± 0.31 |
| −1 to +3 (a fifth each) | 8 | 16.14 ± 0.37 |

The reference copies the first table into "What three picks cost" and advises eight or more held-back
cases when a judged measure is a count, or `--report` for a count that is only a side effect.

## Project 4 — the trade-off on the study page (2026-12-02)

Branch `v2/1d-view`, cut from `v2/1c-pick`, plan `docs/superpowers/plans/2026-11-29-v2-1d-view.md`
(decisions 1 to 13; 7's half about a continued search withdrawn). Sections built: 8 (T4) and 16 of the
design; the app lane's reserved place (6.9) and *See the trade-off* (6.4).

- **Master first.** The Trade-off tab exists only on the study page the app lane merged on 2026-12-02
  (stage 3), so the branch begins by merging master (4b7e104) into the stack: 16 files in conflict,
  resolved in one merge commit (ebda0d1), reviewed (1 Critical: a one-measure report took master's new
  `measures` for a pick's; 4 Important), fixed in one round and re-reviewed clean. The pull requests
  #94, #98 and #100 were left as they were.
- **Built**: `GET /api/studies/{slug}/tradeoff` (the run's `tradeoff.json` as written, with the study's
  picks now, the table's numbers, the re-ranked documents and whether a pick can be made, served and
  never written); the Trade-off tab (the curve's sentence, one chart with the starting point, the curve,
  each point's noise on hover, the suggested points and the picks; three measures as colour with a switch
  of axes; a table of the points with every measure kept, cards on a phone; points off the curve and
  without full-case data apart); a point picked from the tab (the server's pre-filled roles, its refusals
  shown as they are); each checked pick's answer on its row, in the tab and in Combinations; Compare's
  words for a pick; `progress.tradeoff`'s unit; the strip's starting line names the automatic pick's
  check; the docs.
- **Reviews**: every task by a fresh reviewer (Task 2: one fix round, the table's every measure and its
  phone cards); the whole branch: 3 Important (the goal's words, the docs of a continued search, Compare
  across picks), one fix wave of 6 items, a clean re-review. Deferred Minors: 33, each triaged (kept, with
  its reason, in the review).
- **Found by running it by hand**, both fixed with tests that fail without them:
  - every pick *launched* (`study pick`, the page's pick) was refused, "run … has not ended yet": the
    launched process plans the pick again and read its own launch as another one starting. Project 3's
    tests checked picks in-process. Fixed on `v2/1c-pick` (ec67ef5, pushed to #100) and here (81fe7c2);
    the test launches a real pick.
  - project 3's gate failed two simulation tests "in the environment": the cause was test order. A test
    that runs the frozen entry while an empty `pythonw.exe` stands in for `sys.executable` imported
    `multiprocessing.spawn` first, and every later process pool started that file. `tests/conftest.py`
    imports it first (95115f2).
- **Outside this session**: an automatic repair sweep merged master into `v2/1b-search` (#98) and
  `v2/1c-pick` (#100) at 15:32 and committed the conflict markers (137 collection errors). Both repaired
  forward, without a force or a revert: #100 with this branch's reviewed resolution of the same merge
  (642f524), #98 with a resolution made from it without project 3 (e349fca, its review's fix f0f50d1, re-reviewed clean).
- **Acceptance**: a made-up two-measure study (the example's five days and four more, four held back),
  searched (12 of 37 combinations on the curve), its bend picked through the real launch (Keep, chance
  13 %), served from this branch and read in a browser: the tab draws, no console errors, the pick panel
  opens and closes, a phone does not scroll sideways. A fresh reader, given the page only, said what the
  curve is, picked combination 36 (the bend) for gaining on all four measures, and read its Keep as
  "do not change the settings; not sure; hold back more cases for a firmer answer". The words that
  stopped them and were this project's were changed (the goal's words, which measures are judged); the
  rest is in "Left".
- **`python benchmarks/operator_mixes.py --seeds 5`**: identical to the digit (far: lhs only 1043.33, local only 1098.02, mix 1035.44; mature: 102.52, 100.30, 99.89)
- **Gate**: (`python tasks.py check`, head ae20ac3, 1 h 17 min): lint clean; 1 failed, **5940 passed**, 5 skipped. The one failure is the known `test_check_a_sample_that_fails_names_the_engineer_s_program` (the worktree's path contains "trees"; passes in a clone). Nothing of this session ran beside it; the app lane's own app processes did.
- **Left, on purpose**: the words the fresh reader stumbled on that are not this project's (the bounds
  row, "Continue for … more" beside "hold back more cases", "Settings picked, not recommended" with
  "Nothing to change", 37 / 36 / 34 combinations, the curve's third note, "chance 13 %" of what); the
  Combinations table's compare column is also called "Pick"; on a phone the chart's labels can collide;
  a pick from a re-ranked curve is made with the CLI; the panel says "judges only these measures" also of
  one set to only shown.
