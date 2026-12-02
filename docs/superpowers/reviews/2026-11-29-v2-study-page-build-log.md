# Study page (v2 stage 3) — build log

The running log of the session that builds
[the study page design](../specs/2026-11-29-v2-study-page-design.md): one entry per pull request
with the decisions taken, the gate counts, the measurements and the link. The session prompt is
[docs/superpowers/design/2026-11-29-v2-study-page-session-prompt.md](../design/2026-11-29-v2-study-page-session-prompt.md).

## Step 0 — a clean start (2026-11-29)

- The design's pull request #92 and the engine lane's #91 were merged when the session began, so the
  base is **`master` at f68cbe8** ("Merge pull request #92"), and the first branch is
  `v2/3a-study-page-data`, in a worktree of its own (`.claude/worktrees/v2-3-build`).
- `git status --porcelain` was empty. `user.email`, `user.name` and `core.hooksPath` as required;
  `gitleaks` on `PATH`.
- "python" is the project's `.venv/Scripts/python.exe` with `PYTHONPATH` set to the worktree and
  `EVOLVEKIT_PYVRP_PYTHON` to the main checkout's `.venv-pyvrp`; the git-ignored
  `benchmarks/pyvrp_hard/instances/` copied from the main checkout.
- Other sessions shared this machine all day (the engine lane's build, another project's benchmarks
  on three cores). Gates were started when the processor was below 35 % for 40 s, or after an hour
  of waiting; a timing test that fails under load is run again alone before anything is concluded.
- **Base gate: green, 3446 passed, 5 skipped in 43 min 32 s** (quiet machine, nothing beside it).
  An earlier attempt under full load (2 h 07 min, three other programs) failed 3 of 3446: a locked
  temporary file, a one-second limit on `--help`, and
  `test_check_a_sample_that_fails_names_the_engineer_s_program`, which asserts that `trees` is not in
  a path and so fails in any checkout below a folder named `worktrees`. Gates therefore run in a
  detached checkout at a neutral path, which also leaves the working copy free while they run.

## 3a — the data (`v2/3a-study-page-data`)

Plan: [2026-11-29-v2-3a-study-page-data.md](../plans/2026-11-29-v2-3a-study-page-data.md), seven
tasks, each with a fresh reviewer and a scoped re-review of its fixes. The plan's Decisions 1 to 19
hold the rulings; the ones a reader of the pull request should know:

| # | Decision | Why |
|---|---|---|
| L1 | **`eta.spread_s`.** At a moment in the search: `m` is the median finished round, rounds are simulated under the engine's own time rule (no round is started that the longest of the last two would not let finish). `least` is the fewest rounds the settling rule still needs, `most` the most the time allows. `early` = search end after `least` + the check's first read; `late` = after `most` + the first read + what the check's extension could add; `at` = after ⌈(`least` + `most`)/2⌉ + the first read + half the extension. `spread_s` = the larger distance from `at` to `early` and `late`, plus 1.28 · s · √`most` (s the rounds' spread, at least 5 % of `m`), plus 10 % of the check, plus half a round when the time ends the search. `null` until two rounds have finished | chosen before tuning; nothing was widened |
| L2 | **Checked by replay.** Nine recorded offline demo runs (4 to 9 rounds, every one settled early): the true end lies inside `at ± spread_s` at 43 of 45 round ends after the second, **96 %** (median half width 64 % of the time left, `at` off by 53 %). Seeded simulator (60 runs, 17 settle): 466 of 490, **95 %**, half width 46 %; not settled 390 of 414, **94 %**; seeds not in the test 93 %. Rounds set by hand (cannot settle): 84 % at a half width of 20 % | the band is wide where a search may settle: the end is in two places (now, or the planned time). The (i) says so |
| L3 | `life` is quiet only with no word from the AI: while the AI writes changes (`breeding`, nothing in flight) the note is `ok` | departs from the letter of spec section 9; nothing can have finished then |
| L4 | `silent` because one run is far past its limit while the process still beats: the silence counts from the last event | *No sign of life* would otherwise say *3 s* |
| L5 | One figure for a combination: `change_pct`, the change of the plain averages that the strip and the verdict's `learned_from` show. The digest's `pct` stays for older readers | two figures for one combination was a persona's finding |
| L6 | The end is the whole run's: per kind of case the planned hours of the kinds not begun are added. After a resume `left_s` counts the final check too: one pinned expectation changed (`tests/test_app_jobs.py`, 1800 s to 1800 + 120 s) | spec section 9, one end time |
| L7 | `why_not_search` also needs the held-back figure to be below the search's, as printed | the sentence explains a smaller figure; a larger one needs none |
| L8 | A measure's `outcome` follows the study's direction on every goal level, else the harness's; on the goal's row it follows `change_pct`, the strip's number | one document must not call a change a gain and a loss |
| L9 | `near` is absent when the noise has infinite degrees of freedom (a run that repeats itself) | 0.0 there means *not measured* |
| L10 | The builder checks of plans 3b and 3c were run while 3a was open and found fourteen keys the page needs that section 9 does not list (Task 7): the digest's active seconds, a measure's `change_pct`, the answer's `measure`, a reason's key, label and combinations, a row's reason and the starting point on the same cases, the run's own versions and cases, the clocks' words, … | the page may calculate nothing |
| L11 | A quick look is no reason a combination went wrong: its row's `reason` is null, *What went wrong* never lists it | it is the search's ordinary way |
| L12 | `STATUS_FRESH_S` is 5 s, the heartbeat's own interval: a dead run turns to `gone` within 5 s though no file changes, and a 2.5 s poll does not rebuild an unchanged document | `build_status` costs about 1 s on a 6.7 MB log |
| L13 | A continued or resumed search whose process died names its own best, not the earlier session's (found by the whole-branch review) | strip, table and verdict contradicted each other |
| L14 | A held kind of case's documents carry none of the answer's figures, old keys included (`mean_pct`, `chance`, `levels`, `numbers_from`, each case's `best`) | they said *absent with pending* and were not |
| L15 | Home keeps a finished card's verdict while its files stay as they are | with the new keys each poll re-read every finished log: 8 studies 1.5 s, now 0.1 s (before this branch 0.5 s) |

**Measured on a made-up 500 combinations × 20 settings** (busy machine): the `combinations` document
637 kB, built cold in 73 ms (230 ms with its event log read), cached 2 to 3 ms; the digest 364 kB;
the status route 30 to 37 ms, 8.6 kB. The sort is measured in 3c.

**Reviews.** Seven tasks, seven reviewers: spec faults found in six of them and fixed in one round
each; the whole-branch review found two important faults (L13, L15), fixed in one wave with nine
minor ones. Left on purpose: the recorded band is a fifth wider than 80 % needs; `progress.py` could
be split; `reasons` classes raw failure text by the rule today's page has.

**Gate:** `python tasks.py check` on e630156: green, **3787 passed, 5 skipped in 49 min 29 s**, nothing
beside it (the base: 3446 passed).
