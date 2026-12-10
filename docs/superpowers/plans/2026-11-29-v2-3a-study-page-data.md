# Study page data (v2 stage 3, pull request 3a) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** every key of spec section 9 exists at the server, tested and documented, with no change to the page.

**Architecture:** the stall rule and the end-time formula live in `evolvekit/status.py`; one new module
`evolvekit/app/combinations.py` builds the `combinations` document (one row per combination) from the
run's own files, beside `app/tries.py`; `app/jobs.py` carries what the page needs into `GET …/status`
and `…/results`; the verdict's new keys are written in `app/verdict.py` and nowhere else.

**Tech Stack:** Python 3.11+, standard library only (the repository's own dependencies), pytest.

**Spec:** [docs/superpowers/specs/2026-11-29-v2-study-page-design.md](../specs/2026-11-29-v2-study-page-design.md), sections 6.2, 6.4, 6.5, 6.8, 8 and 9.

## Global Constraints

- Nothing says *use it* before the final check does: while a run is live no key's words say *better*, *use* or *improved* as a judgement; a figure names its direction (*3.8 % lower tour length*) and its cases.
- The page calculates nothing: every difference, share, sum, average, time and sentence about the run is a key here. Where drawing needs a number (an end of the band, a place on the timeline), it is a key too.
- The new verdict keys are written in `evolvekit/app/verdict.py` and nowhere else, and never change `decision`, `line` or `advice`. A run from before this pull request (no new files, no new events) still gives a document; a key it cannot fill is absent or `null`, never guessed.
- A new key is documented in this pull request: `docs/app.md` (the route), `docs/reference.md` (the status document), `evolvekit/skills/shared/evolvekit.md` (the verdict document). The verdict schema stays 2 and the status schema stays 2: no existing key changes meaning, is renamed or disappears. If one must, bump the schema and say so.
- The stall rule lives in `status.py`: `life.note` is derived there, beside today's rule, and nowhere else.
- `eta.spread_s` is checked by replay: the true end lies inside `at ± spread_s` at 80 % or more of the round boundaries after the second.
- Words: study, case, held-back case, starting point, round, final check, combination, measure; *full look*, *quick look*, *left out*. Never on a page: KPI, seed, generation, instance, config, baseline, candidate. Chances as percentages, never odds.
- Test data is made up. Windows first: paths with spaces, CRLF; open text files with `encoding="utf-8"`. Edit source with the Edit and Write tools, never PowerShell `Get-Content`/`Set-Content`.
- `python tasks.py` is the only entry point; while developing run single test files with pytest. Never `git stash`. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Follow the style of the file you edit: long module docstrings say what a key means; one sentence per test name.

## Review Focus

1. A run whose process dies writes nothing more: the app's status cache is keyed on file times, so the page must still turn to `gone` (Task 1).
2. A run continued or resumed after days: elapsed and timeline seconds are active seconds, never a week (Tasks 3 and 4).
3. A run with no round finished yet, and a run stopped before its first round: no division, no `None` in a sentence (Tasks 3, 4, 5).
4. A combination with a failed run that worked on its retry, and one cut off by a stop: neither is *Failed* (Task 2).
5. A run per kind of case: every new key reads the group's folder and nothing leaks a *use* that the run still holds back (Tasks 2 and 5).

---

### Task 1: The quiet states in the status document

**Files:**
- Modify: `evolvekit/status.py` (`_Run.health`, beside `STALL_AFTER_BEATS`), `evolvekit/app/server.py` (`status_document`)
- Modify: `docs/reference.md` ("Watching a run"), `docs/app.md`
- Test: `tests/test_status.py`, `tests/test_app_server.py`

**Interfaces:**
- Produces, in `health`: `longest` (`{"running_s", "timeout_s"}` of the run in flight with the largest share of its own limit, or the longest running when none has a limit; `null` when none is in flight), `over_limit_s` (seconds the worst in-flight run is past its own limit, `null` when none is past it), `quiet_s` (seconds since the last `eval_finished` of the live session, or since its first event when none has finished; `null` when the run is not live), `typical_run_s` (the open stage's, else that of the last stage that has one, else `null`), `note` (`life_note(health)`; Decision 14 for a run whose changes are being written), and `evaluations.total` (= `done` + `failed`).
- Produces: `life_note(health: Mapping[str, Any], *, stopped_by_person: bool = False) -> str` in `status.py`, exported: `gone` when `state` is `crashed`, or `interrupted` and not `stopped_by_person`; `silent` when `stalled`; `quiet` when `running`, `typical_run_s` is a number and `quiet_s > QUIET_AFTER_RUNS * typical_run_s` (`QUIET_AFTER_RUNS = 2.0`, with a docstring); else `ok`.
- Produces: `AppServer.status_document` rebuilds the document of a run whose last built `health.state` is `running` or `stalled` at most `STATUS_FRESH_S = 2.0` seconds after it was built, whether or not a file changed.

- [ ] **Step 1: failing tests** in `tests/test_status.py` (use the file's own builders for events, lock and heartbeat; freeze `now`):
  - `test_a_run_whose_runs_finish_on_time_is_ok`
  - `test_nothing_finished_for_twice_a_typical_run_is_quiet` (typical 10 s; 19 s is `ok`, 21 s is `quiet`)
  - `test_without_a_typical_run_length_nothing_is_quiet`
  - `test_an_old_heartbeat_of_a_live_process_is_silent` and `test_a_run_a_minute_past_its_limit_is_silent` (assert `over_limit_s`)
  - `test_a_process_that_is_gone_is_gone`; `test_a_run_a_person_interrupted_is_not_gone` (`life_note(health, stopped_by_person=True) == "ok"`, without it `"gone"`); `test_a_finished_run_is_ok`
  - `test_the_longest_run_in_flight_is_said_with_its_limit`
  - `test_the_total_of_runs_is_the_finished_and_the_failed` (a retried run counts both events, an abandoned one neither)
- [ ] **Step 2:** run them, see them fail. **Step 3:** implement. **Step 4:** they pass, and the whole of `tests/test_status.py` and `tests/test_dashboard.py` still pass.
- [ ] **Step 5: failing test** in `tests/test_app_server.py`: `test_a_dead_runs_status_is_built_again_though_no_file_changed` (build once with a live lock, make the owner's pid dead by monkeypatching `lock_owner_alive`, move the clock past `STATUS_FRESH_S`: the second document says `crashed`, `note: gone`; a finished run is still built once). Implement; pass.
- [ ] **Step 6: docs**: the `health` row of `docs/reference.md` gains the keys and the four notes with their rule; `docs/app.md` only where it describes the cache, if it does.
- [ ] **Step 7: commit** `The status document says whether a quiet run is quiet, silent or gone`.

### Task 2: The combinations document and its file

**Files:**
- Create: `evolvekit/app/combinations.py`, `tests/test_app_combinations.py`
- Modify: `evolvekit/app/tries.py` (add `change_pct` and the `best_line`), `evolvekit/app/api.py` (route), `evolvekit/app/jobs.py` (`download`), `docs/app.md`
- Test: also `tests/test_app_tries.py`, `tests/test_app_server.py`

**Interfaces:**
- Consumes: `tries.digest(run_dir)`, `tries.tree_run`, `jobs._rows`, `jobs._seed_and_best`, `jobs._goal`, `jobs._improvement`, `jobs.phase`, `verdict.best_so_far`, `harness.study.resolve_kpi`, `jobs.run_study_of`, `evolvekit.search` model-free operator names as `jobs.writing` uses them (`MODEL_FREE_OPERATORS`).
- Produces: `combinations.document(root: Path, run: str, group: str | None = None) -> dict` (over `combinations.core(root, run_dir, job)`, Decision 10) with exactly the spec's shape (section 9), plus, per row and for `start`: `n` (the number people see: the digits after `-c`), and per setting `help` and `today_text`, `values_text` is not added. `rows` leave the starting point out; `start` is `{id, n, measures, settings, cases}`. `measures[]` also has `help`. Cached on the same stamp as the digest plus `runs.jsonl`, `reevaluations.jsonl` and `study.yaml`; `live` and `checked` follow `job` and are applied after the cache.
- Produces: `combinations.reasons(document) -> list[dict]`: `[{kind, state, words, todo, runs, combinations}]`, most combinations first, for `kind` in `time`, `error`, `rule`, `twin`, `stopped` (never `quick`): `words` one plain sentence per kind (and per distinct failure message within `error`), `runs` the failed runs behind it (0 for `twin`), `combinations` the number of rows with that `why_kind` (so it equals what the table shows filtered), `todo` today's *What to do about it* from `jobs._failures_in_words`.
- Produces: `combinations.to_csv(document, rows=None) -> bytes`.
- Produces in the digest: `change_pct` on every combination and `best_line: [{h, id, n, round, change_pct}]`; `pct`, `best` and everything else there stay as they are.

Rules (each is a test):

- **`state`**, first that holds: `running` (a run of it is in flight, live runs only); `out` (a row that was never measured: refused as a repeat, refused by the static stage, an answer that could not be applied; or that does not count: `gated`, `veto`, exit code 2 *broke a rule of the study*, a behavioural twin); `failed` (Decision 2); `quick` (its furthest stage is not the full one, or it was raced out); else `full`. A live run's ids without a row: Decision 1. An id of a run that is not live with events but no row (cut off by a stop): `quick` when it has a result on some case, else `out` with `why_kind: "stopped"`. The counts add up to `all`.
- **`why`** is one plain sentence, empty for `full` and `running`; **`why_kind`** is `time`, `error`, `rule`, `twin`, `quick`, `stopped` or `null`. Exact sentences:
  - `quick`: `"Stopped after a quick look on 2 of 5 cases: others of its round did better there."`; raced out: `"Stopped after 3 of 5 cases: it was clearly behind."`
  - `twin`: `"The same values as combination 19."`; behavioural: `"The same result as combination 19 on every run so far."`; no twin named: `"The same values as another combination."`
  - `rule`: `"Broke a rule: <the guardrail's or rule's own text>."`; a hold-out veto: `"Kept out: worse than the starting point on the cases held out of the search."`
  - `time`: `"A run on 2026-03-05 did not come back in time (5 min)."`; more than one case: `"Runs on 3 cases did not come back in time (5 min)."`
  - `error`: `"A run on 2026-03-05 ended with an error: <first line, at most 120 characters>."`; not measured: `"Could not be tried: <first line>."`
  - `stopped`: `"The run stopped before it was measured."`
  Use the engine's records (`reject_reason`, `gated`, `veto`, `novelty`, `near_twin_id`, `raced_out`, `last_failure`, `eval_finished.failure`), never invent one; the words *candidate*, *stage*, *seed*, *gated* never appear.
- **`change_pct`**, positive when better: on a full look the change of the plain averages (`verdict._learned_pct`: the figure of the strip, so the best row shows the strip's number); on a quick look the change of the plain averages over the cases it was run on, against the starting point's runs of the same cases and stage; `null` without a result.
- **`measures`**: every study measure, `{name}_raw` before `{name}` as `_results_at` does; a missing one is absent from the row's dict, never estimated. `settings`: every tuned setting and data change in `study.tunables()` order (the harness's order); `differs`: the names whose value is not the starting point's (a code study: `settings: []`, `diff_stat: {added, removed, files}` with `files` a count).
- **`cases`**: `of` = the study cases; `by_case` one `{case, outcome}` per study case in the study's own order, `outcome` `lower`, `higher`, `same` (|change| < 0.05 %), `failed` or `null` (not run); from the furthest stage it reached; the four counts count them. `lower` and `higher` are the goal's value, not better and worse.
- **`came_from`**: `{id, n}` of the parent or `null` for a child of the starting point (then `came_from_start: true`). **`by`**: `"search"` for a model-free operator, `"ai"` for any other, `null` for the starting point or an unknown operator.
- **`finished_s`**: active seconds into the run when its last run finished, `null` while running. **`best`**: on the row `verdict.best_so_far` names. **`checked`**: on the row `final.candidate` names, the verdict document's `decision` (`use`, `keep`, `worse`, `single`) and on no other row; `null` while the check runs, when it stopped, and on a group whose answer the run still holds back (take it from `verdict.build_verdict`'s document, never from `job["final"]`).
- A bake-off's document has `rows: []` and `bakeoff: true`. A run that has no events yet gives empty `rows`, zero counts, and the settings with today's values.
- **The file**: spec section 6.5 *The file*, exactly; the starting point first with `state` `starting point`; `came_from` is the number; `.csv` quoting by the `csv` module, `\r\n`, BOM, points, no thousands mark, `true`/`false` as `on`/`off`. A cell that begins with `=`, `+`, `-`, `@` and is text gets a leading `'` (a spreadsheet must not run it); a number never does.
- **The route**: `GET /api/studies/{slug}/combinations?run=&group=` as `tries`; `download/combinations` as `<slug>-combinations.csv`, `text/csv; charset=utf-8`, for a live run too (it is not an export of the harness); a per-group run's is the group's.

- [ ] **Step 1:** failing tests, one per rule above, on runs written by a helper like `tests/test_app_tries.py`'s `a_run` (with a real study folder where the document needs one: `tests/test_app_results.py::study_with_runs`). Include `test_the_counts_add_up_to_all`, `test_a_failed_run_that_worked_on_its_retry_is_not_failed`, `test_the_best_rows_change_is_the_strips_figure`, `test_no_row_is_checked_before_the_verdict_decides`, `test_a_groups_held_back_use_is_on_no_row`, `test_the_reasons_count_what_the_table_shows`, `test_the_file_opens_in_excel` (first bytes `EF BB BF`, `\r\n`, header row exact), `test_a_text_cell_never_becomes_a_formula`, `test_the_best_line_ends_at_the_strips_figure` (digest), `test_a_run_without_events_has_no_rows`.
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass; `tests/test_app_tries.py` passes unchanged except for its new tests.
- [ ] **Step 5:** also build the document of one real run: run the offline demo harness for a short study in `tmp`, as an existing end-to-end test does (find one that runs a study through `study run`), or extend that test with three assertions (rows = the run's rows less the starting point; counts add up; the best row equals the strip).
- [ ] **Step 6:** docs: `docs/app.md` "For developers" (the route, the document's keys, the file, `change_pct` and `best_line` of the digest).
- [ ] **Step 7: commit** `The combinations document: one row per combination, and its file`.

### Task 3: What is happening now, in `GET …/status`

**Files:**
- Modify: `evolvekit/app/jobs.py` (`_status_at`; put the new builders in a new module `evolvekit/app/progress.py` so `jobs.py` does not grow), `evolvekit/app/verdict.py` (`ai_spent`), `docs/app.md`, `evolvekit/skills/shared/evolvekit.md` (the `spent` row)
- Test: create `tests/test_app_progress.py`

**Interfaces:**
- Consumes: Task 1's `health` keys and `life_note`; Task 2's `combinations.document`, `combinations.reasons`.
- Produces, in the status route (names are the page's):
  - `rounds.current`: `health.generation.current` while searching, else `null`.
  - `stage`: `{kind, runs_done, runs_planned, combinations, cases, typical_run_s, workers}` or `null`; `kind` `round` or `check`; `cases` as today's sentence derives it (one function for both); during the check from `confirm/final/events.jsonl` (`_check_progress` gives done and planned; `combinations` is the number compared, the starting point not counted; `cases` the held-back cases; `typical_run_s` the median of the check's finished runs; `workers` the check's `run_started` stage).
  - `life`: `{note, state, last_event_at, quiet_s, heartbeat_interval_s, typical_run_s, longest, over_limit_s, words}`. While searching from the run's status document; during the check from `document_of(run_dir / "confirm" / "final")` (it has its own lock, heartbeat and events). `stopped_by_person` is true when the job's `phase` is `stopped`. A job whose phase is `failed` because its process is gone gives `gone`; a job that failed with a message of its own (`job.json`'s own `error`) keeps `state` and gives `note: "ok"`: it keeps its own strip. `words` is the life line: `"last run done 40 s ago"`, `"quiet for 6 min"`, `"last report 02:56"` (with the day when not today: `"last report Tue 02:56"`), `""` before the first run.
  - `in_flight`: `[{combination, n, case, running_s, timeout_s}]`, longest running first; the check's own during the check (`combination` `null` for the starting point).
  - `runs`: `{total, finished, failed, reasons}`; `reasons` from Task 2.
  - `timeline`: `[{round, start_s, end_s, state, runs_done, runs_planned}]` then `{check: true, start_s, end_s, state, runs_done, runs_planned}` (absent when no case is held back). `state` is `done`, `running`, `planned`, or `cut` (the round a dead, stopped or failed run ended in). Seconds are active seconds since the run's first event. Round 0 (the starting point) is a segment with `round: 0`. Planned rounds carry the planned times: the median of the finished rounds once there is one, else the plan's `round_s`; the last planned segment never ends after the planned check begins. `time.now_s` is where *now* is on it. `runs_done`/`runs_planned` are `null` on a planned round and the stage's on the running one (`runs_planned` of a round in progress is the stage's).
  - `best.found`: `{elapsed_s, round, rounds_since, words}` or `null` while the starting point is the best; `elapsed_s` is when it was found (active seconds), `rounds_since` the finished rounds since; `words`: `"found in round 6"` while `rounds_since` is 0, else `"flat since round 4 (1 h 12 min)"` (the duration from when it was found to now). `best.steps`: `[{s, pct}]` for the line above the timeline (Decision 3).
  - `kept`: `{rounds, combinations}`: the finished rounds and the rows of the table that are `full` or `quick`.
  - `spent` gains `tokens_in`, `tokens_out`, `requests` on both kinds (requests: `ai_spent`'s own count for a provider that counts requests, else the number of records of `usage.jsonl`); `line` and the rest unchanged.
- Every key is present on every run with a job; the ones that cannot be filled are `null` (lists empty). A bake-off has `stage`, `life`, `in_flight` of its check and an empty `timeline` but for the check.

- [ ] **Step 1:** failing tests, one per key and per branch above, `test_a_resumed_runs_timeline_is_in_active_seconds`, `test_the_final_check_says_its_own_progress`, `test_a_run_a_person_stopped_is_not_gone`, `test_a_run_that_failed_with_a_message_keeps_its_own_strip`, `test_a_dead_process_is_gone_and_keeps_its_rounds`, `test_before_the_first_round_there_is_no_flat_line`, `test_nothing_in_the_status_says_use_or_better_while_it_runs` (walk every string of the document of a live run: no *use it*, no *better*; today's `best.line` uses `_better_word`, which is the direction's word: check what it says and leave it).
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass, with `tests/test_app_results.py`, `tests/test_app_jobs.py`, `tests/test_per_group.py` still passing.
- [ ] **Step 5:** docs (`docs/app.md`: one table of the status route's keys). **Step 6: commit** `The status route says what is happening now, what was kept and what it cost`.

### Task 4: One end time, and how sure it is

**Files:**
- Modify: `evolvekit/status.py` (`_eta`), `evolvekit/app/progress.py`, `evolvekit/app/jobs.py` (`_status_at`, `_run_line`), `docs/app.md`, `docs/reference.md`
- Create: `tests/test_eta_replay.py`; `benchmarks/eta_replay.py` (replays recorded run folders given on the command line and prints the share; no default path)

**Interfaces:**
- Produces, in `health.eta`: `spread_s` (number or `null`) and, where needed, the inputs the formula uses; `seconds`, `at`, `basis` keep their meaning.
- Produces `progress.end_of(...) -> dict`: the page's `eta`: `{at, words, spread_s, at_s, from_s, to_s, basis, basis_words}`; `at_s`, `from_s`, `to_s` are the same on the timeline's seconds (for drawing the band), `null` without a band. `at` counts the final check; `time.left_s` is `at` less now, `time.finish_at` is `at` as `HH:MM` local, `time.left` its words: one calculation. `basis` is `plan` (no round finished: the plan's end), `rounds` (measured rounds), `check` (during the check: its runs left at its typical run), or `window` (a campaign's window ends it first; `spread_s` `null`). `words` is the weekday and time, `"Tue 13:50"`, in English whatever the locale; today's end is also given with its day. `null` values when the run is not live.
- `_run_line`'s `left_s` and `finish_at` come from the same function whenever the card has a status document, so Home and the page say one end; without a document they stay as today.

The estimate. At a moment during the search, with `d_1..d_k` the finished rounds' lengths (active seconds, in this session's order), `m` their median, `L` the longest of the last two, `H` the search time left (`budget.max_hours` less active seconds used), `R` the planned rounds left: rounds that will run `r` are simulated as `RunStop.before_generation` does (no round is started that `L` would not let finish in what is left), each `m` long, the round in progress at least what its stage still needs; the search ends then. The check's first read takes `plan.final_check_s` (its measured runs once it runs); it may be extended while the answer is open, up to 12 runs per case, inside `plan.hours`. The end is therefore expected between `early` = search end + first read and `late` = `early` + what the extension could still add. Start from `at` = the middle of `early` and `late`, and `spread_s` = half their distance plus `z · s · sqrt(r)` (`s` the spread of the `d_i`, never less than 5 % of `m`) plus half a round when the time, not the planned rounds, ends the search; then tune by the replay: the formula, its constants and the measured share are recorded as a numbered decision in the build log and in the docstring. A search that settles ends sooner: if without counting it the replay stays under 80 %, count the rounds the settling rule still needs into `early`. `spread_s` is `null` until two rounds (round 0 not counted) have finished.

- [ ] **Step 1:** failing unit tests: `test_before_the_second_round_there_is_no_band`, `test_the_end_counts_the_final_check`, `test_left_and_ends_are_one_calculation` (`left_s` = `at` − now to the second; `finish_at` is `at`), `test_a_campaigns_window_ends_it_first`, `test_rounds_set_by_hand_end_it_by_the_rounds`, `test_a_resumed_run_counts_its_active_time`, `test_the_end_during_the_check_counts_the_runs_left`, `test_homes_card_says_the_pages_end`, `test_a_run_not_live_has_no_end`.
- [ ] **Step 2:** implement the formula. **Step 3:** `tests/test_eta_replay.py::test_the_band_holds_the_true_end_at_80_percent_of_the_round_boundaries`: a seeded simulator writes made-up event logs in the engine's own format (rounds of lognormal length, coefficient of variation 3 % to 40 %, 4 to 20 rounds, the engine's own time rule, half the checks extended, some searches settling early), replays `build_status(now=…)` and `end_of` at every boundary after the second, and asserts the share at 80 % or more, overall and, separately, over the runs that did not settle.
- [ ] **Step 4:** `benchmarks/eta_replay.py RUN_DIR…` does the same over recorded runs: truncate the events at each boundary into a temporary folder, read the plan from the run's own `job.json`/`plan.json`, print per run and in total the boundaries, the hits, and the median band as a share of the time left. Run it over the recorded demo runs the controller names; report the table.
- [ ] **Step 5:** docs. **Step 6: commit** `One end time with how sure it is, checked by replay`.

### Task 5: The verdict's new keys, and `results`

**Files:**
- Modify: `evolvekit/app/verdict.py`, `evolvekit/app/jobs.py` (`_results_at`), `docs/app.md` (the verdict document's table), `evolvekit/skills/shared/evolvekit.md`
- Test: `tests/test_verdict.py`, `tests/test_app_results.py`

**Interfaces:**
- Consumes: `combinations.document` (for `near`), the status document's `progress.noise` (for `cv`: read `work/noise.json` as `_noise` does, through one shared function; the verdict reads files only).
- Produces in the document, and the same in `results`:
  - `found`: `{round, of, rounds_since, line}`: `"The best was found in round 9 of 14. The last 5 rounds found nothing better."`; `rounds_since` 0: only the first sentence; 1: *The last round found nothing better.* `of` is the rounds that ran. Absent when the starting point stayed the best, on a bake-off, and with no round run.
  - `near`: `{count, within_pct, floor_pct, line}`: full looks that count (`state` `full`, not the best itself) whose `change_pct` is at least `floor_pct` = best − `within_pct`, `within_pct` = `100 · cv` of the goal measure, rounded to one decimal before it is used, at least 0.1; `line`: `"12 other combinations came within 1.0 % of it."`, *1 other combination came …*, *No other combination came within 1.0 % of it.* Absent when the noise has no source or no `cv` for the goal, with goals in order of importance, on a bake-off, and when the starting point is the best.
  - `held_back.better/worse/same/failed`: the counts of `by_case[].outcome` (absent on a bake-off with no branch named, as `by_case` is empty there).
  - `changed[]`: `low`, `high`, `choices` of the range the study declared (absent on code and on a data change without one) and `unchanged: [label]` on the document: the tuned settings that stayed as they were.
  - `why_not_search`: only on a `keep` with a figure whose `learned_from.pct` is above 0: `"The search showed 3.8 % on the cases it learned from, and it picked the best of many tries there; the held-back cases, which it never saw, are the answer: 1.2 %."` — the figures `learned_from.pct` and `mean_pct` as `line` writes them (a `mean_pct` below 0 reads *0.4 % higher* in the goal's own word); never on any other decision, never with goals in order of importance read on another level than the first, never with no figures.
  - `kpis[].outcome` (in `results`) and `measures` in the document: `[{name, label, unit, direction, goal, start, best, outcome}]` over the held-back cases, `outcome` `better`, `worse`, `same` (|change| < 0.05 %) by the measure's own direction, `null` without both values; the goal first. Only when the decision has figures; on a bake-off with no branch named absent.
  - `check`: `{elapsed_s, runs_per_case, reads, line}`; `reads` the comparison's `looks`; `line` `"5 held-back cases, 6 runs each, read once."` / *read twice*. Absent without a finished check.
  - `spent`: Task 3's keys (already there through `ai_spent`).
- `decision`, `line`, `advice` are unchanged on every existing test; a run written before these keys gives the document without them.

- [ ] **Step 1:** failing tests, one per key and per *absent* rule; `test_the_new_keys_never_change_the_decision_the_line_or_the_advice` (parametrised over the fixtures of every decision: the document with and without the new sources is equal on the three); `test_a_legacy_run_has_none_of_the_new_keys_and_still_a_document`; `test_why_not_search_is_never_on_a_use`; `test_near_counts_full_looks_only_and_not_the_best_itself`; `test_a_held_groups_document_gives_no_new_figure` (per kind of case, pending).
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass, with `tests/test_verdict.py`, `tests/test_report.py`, `tests/test_cli_study.py`, `tests/test_per_group.py`, `tests/test_skills_content.py`.
- [ ] **Step 5:** docs: `docs/app.md`'s table and `evolvekit/skills/shared/evolvekit.md`'s. **Step 6: commit** `The verdict says when the best was found, how many came near and why keep`.

### Task 6: Made-up studies to look at

**Files:**
- Create: `tests/made_up_studies.py` (a script and a module), `tests/test_made_up_studies.py`

**Interfaces:**
- Produces: `python tests/made_up_studies.py HOME` writes a library home at `HOME` (a folder that must not exist or be empty) with studies on the offline demo harness, each in one state: `running`, `quiet`, `silent`, `gone`, `queued`, `check` (final check running), `use`, `keep`, `worse`, `single`, `failed` (with a long message), `stopped`, `ai-running` (with `usage.jsonl`), `big` (500 combinations, 20 settings, finished keep), `levels`, `per-group`, `code` and `bakeoff` when they can be written without a repository (else named in the docstring as left out). Files are written in the engine's own formats (event names, row keys and folder names copied from a real run), times relative to now; *running* states hold a live lock by a child process of the script that writes the heartbeat and an `eval_finished` every few seconds (`--keep-alive` keeps those children until Ctrl+C; without it the running states are written as of now).
- Every study's status, combinations and verdict documents build without `errors`.

- [ ] **Step 1:** failing test `test_every_made_up_study_gives_the_documents_without_errors` (parametrised by state; asserts `life.note` for quiet, silent and gone; the decision for use, keep, worse and single; the counts for big). **Step 2:** implement. **Step 3:** pass. **Step 4: commit** `Made-up studies in every state, to look at and to test on`.

### Task 7: The keys the page's plan found missing (built before Task 6)

**Files:**
- Modify: `evolvekit/app/tries.py`, `combinations.py`, `progress.py`, `jobs.py`, `verdict.py`, `evolvekit/status.py`, `docs/app.md`, `docs/reference.md`, `evolvekit/skills/shared/evolvekit.md`
- Test: `tests/test_app_tries.py`, `test_app_combinations.py`, `test_app_progress.py`, `test_app_results.py`, `test_verdict.py`, `test_status.py`

**Interfaces.** Each key below is new and only added; nothing existing changes meaning.

- Digest (`GET …/tries`), on the timeline's active seconds beside the wall hours of today: `end_s` on every combination, `start_s` on every entry of `running`, `restarts_s`, `rounds[].start_s`, `best_line[].s`.
- `results.measures` (and the document's) and `results.kpis[]`: `change_pct`, positive when better by the measure's own direction, over the held-back cases; on the goal's row it is the decision's `mean_pct` (the strip's number) and on no row a figure the decision holds back (a group's pending answer).
- `results` gains the verdict's `measure` (the measure the answer is read on, with its `direction`, `label`, `unit`) and `numbers_from` as the document has them; `by_case.held[]` gains `outcome` (the document's `by_case[].outcome`, absent while a group's answer is held back).
- `spent` gains `tokens` (`tokens_in` + `tokens_out`), per group summed as the others.
- `runs.reasons[]` gains `ids: [{id, n}]`, the combinations it counts, in the table's order; `len(ids) == combinations`.
- `results.rules` gains one sentence per guardrail in the words the table's `why` uses (*Late stops at most 5.*); `results.context` gains `application` (`{name, version}`) and `harness` (`{title, version}`) as the run itself recorded them (its own `study.yaml` copy or `job.json`; `null` where it recorded none, never today's study), and `cases: {training: [...], test: [...]}`.
- `ran` gains `used_s` and `used` (its words), and its `combinations` is counted as `how_it_ran` counts them (one function), so the two sentences agree.
- `time` gains `started` and `ended`, the clocks' words (`"Mon 20:00"`, with the date when it is more than six days ago: `"Mon 24 Nov 20:00"`), by Decision 17.
- `life` gains `over_limit_of_s`, the time limit of the run `over_limit_s` speaks of (`health.over_limit_of_s`), `null` with it.
- The status route gains `stopping`: true while a stop request is out for a live run.
- The combinations document (from plan 3c's check): `rows[].texts` `{name: text}` for data changes only, the value in words as `new_text` writes it (one function); `rows[].reason`, the `key` of its reason (`null` for `full` and `running`); `rows[].on`, the number of cases its measures are over, and on every row that is not a full look `rows[].today` `{name: value}`, the starting point's measures on the same cases (absent measures left out, never estimated).
- `reasons[]` gains `key` (stable and usable in an address, e.g. `time`, `twin`, `error-1`: two errors with different messages differ) and `label` of up to three words (*Out of time*, *Broke a rule*, *Same as another*, *Run stopped*, *Quick look*; an error *Ended with error*); rows and reasons agree: the rows with `reason == key` are the reason's `ids`.
- `GET …/tries/{id}`: answers an id that has events but no row from the events (`evaluations`, no parameters) instead of 404; and gains `by_case: [{case, outcome, change_pct}]` from the function that makes the row's cells, in the study's order (`null`s where it did not run).
- The goal row of `measures`: `outcome` follows its `change_pct` (= `mean_pct`), so the pill and the sentence agree.

- [ ] **Step 1:** failing tests, one per key and per *absent/null* rule; `test_the_digests_seconds_are_the_timelines` on a run with two sessions days apart; `test_a_held_groups_results_give_no_new_figure`.
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass, with the files' other tests. **Step 5:** docs. **Step 6: commit** `The keys the Study page's plan found missing`.

## Decisions

Rulings on the builder check (2026-11-29). Where one differs from a task's text above, the ruling wins.

1. **Rows of the round in progress (Task 2).** The search writes a row only when its whole round has finished, so on a live run an id of the current round without a row is `running`, unless the events show that the quick look ended and it was not taken further (a later stage of its round started without it): then `quick`. The cut-off rule (`stopped`) applies only when the run is not live. Parent and operator come from `candidate_bred` (or `pending.json`), settings from the `<id>.params.json` the evaluation wrote, else `settings` and `differs` are empty.
2. **`failed` (Task 2)** is a row that is not `rejected`, carries `last_failure`, and did not fail by exit code 2 (that is `out`, `rule`). It shows no `change_pct` and no measures: the kept `kpis` are those of an earlier stage.
3. **`best.steps` and `best.found` (Task 3)** are in the strip's own figure: `best.steps` is `[{s, pct}]` from the digest's `best_line` (`change_pct`), and times are `generation_finished` (or the row's own end) in active seconds since the first event, the timeline's axis; not `progress.series`, which is on another base and leaves gaps out.
4. **`best_line` (Task 2)** is one point per finished round: the first of `leaderboard.rank` over the rows up to that round (pooled as of now), so its last point is `verdict.best_so_far`'s id and figure. It may fall where a later best is better by the search's own ranking but not on the plain averages. While a round runs, no new point.
5. **The check's progress (Tasks 3 and 4)**: distinct (configuration, case, run) finished since the last `stage_started` of `confirm/final/events.jsonl`; a cached run counts once. `jobs._check_progress` is corrected so, for Home too.
6. **`runs.reasons` adds up.** `runs` counts every failed run event of its kind and message; the sum over the `time`, `error` and `rule` (exit code 2) reasons, and the reason `retried` (`"Failed, then worked on a second try."`, `state: null`, 0 combinations), equals `runs.failed`. Failures of the starting point and of the round in progress count in `runs`, in no combination. The page shows `combinations` from the table's rows.
7. **Which end.** The end is the whole run's. Per kind of case: this group's end plus the planned hours of the groups not begun; `null` on a group that has ended while another runs. After a resume `left_s` counts the final check too (spec section 9, one end time): `tests/test_app_jobs.py`'s pinned expectation changes, and says so. The check's extension counts wall time from the job's start (`execute._time_left`), and `late` does the same.
8. **`timeline`** lists only the planned rounds the end-time simulation runs (at least the one in progress); `rounds.planned` still says how many were planned.
9. **The silent strip.** `life` gains `last_s`, the last report on the timeline's seconds. When `note` is `silent` or `gone`, every value of `eta` is `null` and so are `time.left_s`, `time.left` and `time.finish_at`.
10. **No recursion.** `combinations.core(root, run_dir, job)` is verdict-free (no `checked`); `near` reads it; the public `combinations.document(root, run, group=None)` adds `checked` from the verdict document with the run and the group. Task 2's interface is this.
11. **`near`** is absent when the noise's degrees of freedom are infinite (one run per case repeats itself) as well as when there is no source: 0.0 there means *not measured*.
12. **Quick looks beside the starting point.** `start.quick_measures` holds the starting point's measures on the quick look's cases, so a quick row is read against the same cases.
13. **Per kind of case**, `verdict._per_group_verdict` sums the new `spent` keys over the groups.
14. **`quiet` while the AI writes (departs from spec section 9's letter).** While the heartbeat's phase is `breeding` and no run is in flight, `note` is `ok`: nothing can have finished, and the strip says *Writing changes: 7 of 12*. Cost if wrong: one calm state for another calm state.
15. **One figure (mine).** The table, the drawer, the file, the chart's dots and the best-so-far line all show `change_pct`, the change of the plain averages that the strip and the verdict's `learned_from` show; the digest's `pct` (the mean of each case's change) stays for older readers. Two figures for one combination was a persona's finding (K1).
16. **What artboard 4 needs besides section 9 (Task 3).** `life` also has `silent_s` (seconds since the heartbeat, `null` unless `note` is `silent`), `reported_s` (= `heartbeat_interval_s`, for *it reports every 10 s*) is not added: the page formats `heartbeat_interval_s`. `life.words` while `silent` is `"last report 02:56"` and `life.ended` is `"Tue 02:56"` (the weekday and time of the last report) while `gone`, else `null`. Where the job's own error sentence says what likely happened (*a restart or sleep*), the page shows that sentence; it writes none.
17. **Clocks.** Every clock the server writes for the page is local time with an English weekday written from a fixed list (never `strftime("%a")`, which follows the machine's language).
18. **What the finished strip and the header need (Task 3).** The status route also gives `time.started_at` and `time.ended_at` (ISO; `ended_at` `null` while live) and `ran`: `{line, rounds_done, rounds_planned, combinations}` on a run that is not live and did search, else `null`; `line` is the one line of facts of *How it ran*: `"All 14 rounds · 163 combinations · 17 h 42 min"`, or `"6 of 14 rounds · 61 combinations · 7 h 10 min"` when it did not run them all. Combinations are the table's rows (`counts.all`).
19. **Task 7** comes from the builder check on plan 3b (2026-11-30), which found keys the page needs and 3a did not plan: it is built after Task 5 and before Task 6. `ran.combinations` follows `how_it_ran`'s count (the table also counts combinations that were never run, and says so in its chips).
