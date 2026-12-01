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
