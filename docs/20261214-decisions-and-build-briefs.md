# evolvekit: decisions of 14 Dec 2026 and briefs for the builds

From the discussion session of 14 Dec 2026 on the open follow-ups from the trade-off stack and the search
benchmark. Nothing here is built. Each brief is one PR against `master` of
`meaurisch/evolvekit` (never push to master; `python tasks.py check` is the gate; new keys and words go in
`docs/reference.md`). Public repo: nothing private in it.

## Decided

1. Word pass (E): all eight recommended rewrites, one words-only PR.
2. Optuna stays out (one goal and two goals). evolvekit's own trade-off search is improved instead, by a
   Fable session, judged by the benchmark. If the gap at about 37 combinations stays, Optuna's TPE for
   trade-off studies returns to the owner as a question.
3. Search seed: a new seed per run, recorded in the run, shown on "The run" tab. No `study.yaml` key.
4. Levels get the one-measure check's zero-spread rule; the zero-width range is dropped. One PR.
5. Trade-off tab: a sentence for "better than today on every measure, beyond the noise", plus a note on
   those rows. Two-goal benchmark: add the automatic pick and its final check, before the search change.

## Briefs (suggested order)

### 1. A new search seed per run
- Goal: two runs of one study draw different combinations; any one run can still be repeated exactly.
- Today: `evolvekit/harness/compile.py:433` writes `"seed": 1` for every study. `search/driver.py:93`
  (`_random_stream`) seeds a fresh run with it; a continued run already folds in what the folder holds.
  `evaluate/balance.py:74` draws a trade-off's weights from the same seed.
- Files: `evolvekit/harness/compile.py` (take the seed as an argument), the place a run is launched
  (`evolvekit/app/jobs.py`, `evolvekit/harness/execute.py`) to draw one seed per new run and write it into
  the run's own record; the status document and `evolvekit/app/static/js/pages/study-run.js` to show it;
  `docs/reference.md`. `benchmarks/search_quality/study.py:234` already sets its own seed: update the
  sentence in its docstring and README that says the app compiles seed 1.
- Done means: "Run it again" and "Duplicate" give a run with another seed; a continued or resumed run keeps
  its run's seed; the seed is in the run folder and on "The run" tab; compiling with a given seed is
  byte-identical to today's output for seed 1, so golden files do not move.
- Verify: a test that two new runs of one study get different seeds and different first-round combinations,
  and that one run compiled twice with its recorded seed gives the same combinations; `python tasks.py check`.

### 2. Levels read zero spread by signs; no zero-width range
- Goal: "use" means the same in every kind of study, and no range of zero width is shown.
- Today: `evolvekit/confirm.py:1887` (`_level_summary`) calls `verdict_summary(..., ties_by_signs=False)`
  for a level in percent, and uses `posterior_mean_t` directly for a level in its own units. Measured on
  master: two held-back cases each exactly 1 unit better give "use", chance 1.0; three each 5 % better give
  "use", chance 1.0. The one-measure check (#128) gives keep at 0.75 / 0.875. Its page still says
  "between 20.0 % and 20.0 % better" (`evolvekit/app/verdict.py:256`, `range90_of`).
- Files: `evolvekit/confirm.py` (`_level_summary`, both branches; `_analyse_levels` and its sentences),
  `evolvekit/app/verdict.py` (no range when `tied`; the pick's sentence, see `EK.pickCaption` in
  `evolvekit/app/static/js/words.js:105`), `words.js` / `parts.js` (`EK.rangeCaption`, `EK.shownRange`),
  `evolvekit/app/report.py`, `docs/reference.md`, `tests/golden/levels_unfolded.json` and
  `tests/golden/verdicts.json` where they move.
- Done means: tied gains on a level are read by `sign_flip_chance` (use or worse needs five cases); the
  level's sentence says so; a tied one-measure or level answer shows "The same on every held-back case:
  X better, read by the signs of its N held-back cases" and no range, on the page, in the report and in
  `study verdict`. Picks unchanged. The PR lists every old answer that changes.
- Verify: tests written first for the three measured cases above; the golden diff explained line by line;
  `python tasks.py check`.

### 3. Trade-off tab: "better than today on every measure, beyond the noise"
- Goal: the tab says at once whether any point simply beats today's settings.
- Today: the tab opens with a fixed sentence and the server's notes
  (`evolvekit/app/static/js/pages/study-tradeoff.js:15`, `head()`; notes from
  `evolvekit/evaluate/tradeoff.py:1066`, `_notes`). Each point is served with `gain_pct` and `noise_pct`.
- Files: `evolvekit/evaluate/tradeoff.py` (work it out and serve it: a note, and a flag per point),
  `study-tradeoff.js` (`head`, `noteOf`: show, never calculate), `docs/reference.md` (the new key),
  `docs/app.md` if it describes the tab.
- Done means: either "N points are better than today on every measure, beyond the noise: combinations a
  and b." or "No point is better than today on every measure beyond the noise: each one gives something
  up."; those rows' Note says it too; "beyond the noise" is the same rule the benchmark measured in
  `docs/20261214-search-two-goals-improved.md` (state it in the manual); a measure whose noise is unknown
  is said as such, not counted as beyond it.
- Verify: unit tests on the document for both sentences and for unknown noise; look at a made-up two-measure
  study in the app (page test or a screenshot in the PR); `python tasks.py check`.

### 4. The word pass (words only)
- Goal: the eight wordings a fresh reader stumbled on read plainly. No number or rule changes.
- The eight, as accepted:
  1. `confirm.py:2085` `pick_range_name` ("99 % bounds") and `parts.js` `EK.rangeWords`: "Likely between
     2.1 % worse and 6.0 % better (99 % sure of each end)".
  2. `study-overview.js:236`, `study-strip.js:156`, `words.js:198`: button "Search 4 h more"; on a keep,
     under it: "Searching longer can find a better combination. It does not make this answer firmer; for
     that, hold back more cases."
  3. `study-overview.js:150-158`: title "Keep today's settings", subhead "The point you picked (not proven,
     so not recommended)" (and the matching "found" / code variants).
  4. `words.js:98` `EK.pickChance`, `report.py:198`, the Home card line: "Least sure measure: <name>, 13 %
     chance that it gains" (or "that it loses no more than allowed"). The verdict already has `read_on`.
  5. `study-tradeoff.js:265` `ROLES`, `report.py:132`: "must improve" / "may worsen by up to" / "only
     shown". Leave `--gain`, `must_gain`, `may_lose` and every key as they are.
  6. `study-table.js:50` and `parts.js:1017-1157`: column "Compare", "2 selected", "Selected stay on top".
     "Pick" then means only the checked pick.
  7. `tradeoff.py:1072` and the page's other count: one line "37 combinations tried · 36 measured on every
     case · 12 of those on the curve". Open the example study first and find where the third count (34)
     comes from; add it to the line with its reason or make the counts agree. Not traced from code alone.
  8. `tradeoff.py:1077`: behind an (i) "How the curve is drawn": "A combination is left off the curve only
     when another is at least as good on every measure and clearly better, by more than the noise, on one."
- Files also: `docs/reference.md`, `docs/app.md`, the README where they quote these words; the tests and
  golden files that pin them.
- Done means: each of the eight reads as above on the page, in the report and in `study verdict` where it
  appears; no key renamed; the manual uses the same words.
- Verify: text tests updated; a fresh reader (a subagent given only the page) reads the example study and
  is not stopped by any of the eight; `python tasks.py check`.

### 5. Two-goal benchmark: the automatic pick and its final check
- Goal: measure the whole path of a trade-off study to its answer, as the one-goal benchmark does.
- Today: `benchmarks/search_quality/tradeoff.py` (300 studies, #126) stops at the curve.
- Files: `benchmarks/search_quality/tradeoff.py`, `summary.py`, `results/`, the README there,
  `tests/test_search_quality.py`; a short dated report in `docs/` in the house format.
- Done means: per budget, for the studies where a truly better point exists, the share that end in "use";
  the share of "use" answers that are wrong; what the check measured against the truth. No model called,
  $0. Baseline numbers recorded for today's search, before brief 6.
- Verify: the kept tables are what the kept records say (the existing test pattern); `python tasks.py check`.

### 6. The trade-off search: several weightings of the goals per round
- Goal: close the gap to Optuna's multi-goal TPE at about 37 combinations (63 % against 69 % of the best
  trade-off after #129) without Optuna.
- Today: every round searches under one weighting (`evaluate/balance.py:74` `balance_weights`,
  `BalanceBook`), and a study of 36 combinations has six rounds.
- Files: `evolvekit/evaluate/balance.py`, `evolvekit/evaluate/cascade.py`, `evolvekit/search/driver.py`,
  `docs/reference.md`; the benchmark's results and a dated report.
- Done means: on the two-goal benchmark with brief 5 in it, a gain at about 37 combinations whose range
  excludes zero, nothing worse at about 73 and 154, false "use" still under 10 %, one-goal studies
  byte-identical (`tests/test_search_unchanged.py`). If the gap to TPE stays above about 2 points, the
  report says so and puts "Optuna's TPE as an optional engine for trade-off studies" to the owner again.
- Verify: `python -m benchmarks.search_quality` before and after on the same seeds; `python tasks.py check`.
  Needs brief 5 first; brief 1 touches the same seed that `balance_weights` reads, so build 1 before 6.

## Not discussed

Questions C (a duplicated study shares its original's three picks) and D from the one-page comment on PR 101.
