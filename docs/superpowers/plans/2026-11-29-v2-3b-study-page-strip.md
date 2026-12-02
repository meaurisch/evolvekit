# Study page: strip, tabs, Overview, The run (v2 stage 3, pull request 3b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the Study page says on one strip what is happening now, how much is left and when it ends, shows the answer when there is one, and holds everything else in tabs.

**Architecture:** plain scripts, no build step. The page's one file becomes five that share one object `EK.study` (`S`): the controller, the strip, Overview, The run, and today's Settings/Cases/Code views. Components are one function each in `parts.js` (the chart in `plots.js`); every number and sentence comes from the keys pull request 3a added.

**Tech Stack:** HTML, CSS, JavaScript (ES2015, no dependency), pytest with the page's functions run under node (`tests/test_app_page.py`).

**Spec:** [docs/superpowers/specs/2026-11-29-v2-study-page-design.md](../specs/2026-11-29-v2-study-page-design.md), sections 6.0 to 6.4, 6.8 to 6.12, 7, 8.

## Global Constraints

- Nothing on the page says *use it*, or *better* as a judgement, before the final check has decided. The live best is always *Not checked yet* and *on cases it learned from*.
- The page calculates nothing about the study: no difference, share, sum, average or time; every number and sentence comes from a documented key. It chooses rows, orders them, formats a number it was given, and places a number on an axis. Arithmetic on study data in `static/js` is a blocker.
- The verdict's `line` and `advice` are shown word for word, whole, in the strip.
- `life.note`'s four values map one to one to the strip (`ok`, `quiet`, `silent`, `gone`); the page holds no threshold.
- Everything today's page can do stays reachable (the list at the end); nothing on it may go missing in any commit of this branch.
- Plain HTML, CSS, JavaScript; nothing from the internet; one function per component in `parts.js`; every value escaped (`EK.html`); the page uses only the JSON API; only today's colour tokens.
- Words: study, case, held-back case, starting point, round, final check, combination, measure; full look, quick look, left out; give or take; quiet, no sign of life, gone. Chances as percentages. Never KPI, seed, generation, instance, config, baseline, candidate. Labels of up to 3 words; help behind an (i); Overview about 100 words at most before a click, tables and axis labels apart.
- Below 760 px: readouts stack two by two, the timeline keeps its full width, the tabs scroll sideways and show no counts, tap targets are at least 44 px, nothing else scrolls sideways. Dark uses today's tokens. Reduced motion: nothing animates. Every tab, button, dot and (i) is reachable by keyboard with a visible focus.
- Sizes, spacing and structure come from the artboards in `docs/superpowers/design/2026-11-29-v2-study-page-canvas/*.dc.html` (their `--page`, `--ink1`, … are the app's `--surface-page`, `--ink-1`, …); never their numbers or names.
- Test first where the behaviour is words or state (node tests in `tests/test_app_page.py`); `python tasks.py` is the only entry point; never `git stash`; commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A document without the new keys (a run from before 3a): every part of the page still draws, each missing thing absent, no `undefined` or `NaN` on screen (Tasks 1 to 6).
2. Text of any length from outside (an error of 30 lines, a study name of 80 characters, a path): wrapped whole, never pushing the page sideways (Tasks 2, 3, 6).
3. A poll that redraws must not take focus, close an open (i), or move the scroll (Tasks 1, 2).
4. A run per kind of case, a code study, a bake-off and a campaign in every phase (Tasks 1 to 6).
5. 0, 1 and 60 planned rounds in the timeline: labels do not overlap, segments stay visible (Task 2).

---

### Task 1: Five files, the tabs' frame, the compact strip

**Files:**
- Modify: `evolvekit/app/static/js/pages/study.js` (controller only), `evolvekit/app/static/app.html`, `evolvekit/app/static/css/app.css`, `evolvekit/app/static/js/parts.js` (`EK.viewTabs`), `tests/test_app_page.py`, `tests/test_app_code.py`, `tests/test_bakeoff.py`
- Create: `evolvekit/app/static/js/pages/study-strip.js`, `study-overview.js`, `study-run.js`, `study-views.js` (Settings, Cases, Code, the combination drawer and hover cards as today)

**Interfaces:**
- Produces `EK.study` (`S`): `S.st` (the page's state, as today's `st`); `S.statusStrip()`, `S.compactStrip()` (study-strip.js); `S.overview()` (study-overview.js); `S.theRun()` (study-run.js); `S.viewHtml(view)`, `S.comboDrawer(id)`, `S.drawPlots(panel)` (study-views.js); helpers used by more than one file stay on `S` with today's names (`S.isLive`, `S.decisionOf`, `S.goalOf`, `S.perGroup`, `S.isCode`, `S.isBakeoff`, `S.heldCount`, `S.hasExport`, `S.combo`, `S.labelOf`, `S.continueActs`, …).
- Produces `S.viewKeys()`: `["overview", "settings" | "code", "cases", "run"]` in this order, then `"tradeoff"` when the study has two or more goals, then `"ai"` when it uses AI help (the status document's `spent` is not null). (3c inserts `"combinations"` after `"overview"`.) `?view=tries` and any unknown view open Overview; `?view=combinations` opens Overview until 3c.
- Produces `EK.viewTabs(current, counts, keys)` with the words Overview, Combinations, Settings, Code, Cases, The run, Trade-off, AI.
- Tests read the page as the concatenation of `pages/study*.js`.

- [ ] **Step 1: tests** (change today's where they pin the old order; keep what each protects): `test_the_study_page_opens_on_overview_and_reads_old_addresses` (tries → overview), `test_the_tabs_of_a_study_with_one_goal_and_no_ai_show_no_reserved_tab`, `test_a_reserved_tab_says_one_sentence_and_nothing_else` (*Designed next: the trade-off between your goals.*; *Designed next: what the AI proposed, and what came of it.*), `test_results_are_fetched_again_when_the_phase_or_the_round_changes` (a pure function `wantsResults(before, after)`), `test_the_tabs_scroll_sideways_on_a_phone_and_show_no_counts`, `test_the_compact_strip_has_the_state_the_headline_and_one_button`.
- [ ] **Step 2:** fail. **Step 3:** implement: the page's order is header, notices, strip slot, (per kind of case) group chips, tabs, tab body. Overview holds, until Tasks 4 and 5 replace them, today's Tries plot with its legend, the group verdicts, *Settings to use/keep*, *What next*; The run holds today's Details open. On every other tab the strip slot holds the compact strip: a mark or pulse, the state word, the same headline (the verdict's `line` whole on a desktop; live, *Best so far* as today says it with *Not checked yet*), one button (*Stop*, or *Save settings file* on *use*; nothing else). On a phone, with a decision, it shows the decision's word and the verdict's two figures (`EK.change(mean, direction)` · `final.chance_words`) and the link *The answer* that opens Overview (spec 6.3).
- [ ] **Step 4:** tests pass: `tests/test_app_page.py`, `tests/test_app_code.py`, `tests/test_bakeoff.py`.
- [ ] **Step 5: commit** `The Study page: tabs under one strip`.

### Task 2: The live strip

**Files:** Modify `study-strip.js`, `parts.js`, `app.css`, `core.js` (only if a formatter is missing); Test `tests/test_app_page.py`

**Interfaces:**
- Consumes: the status route's `stage`, `life`, `eta`, `time.{left,used,started_at,now_s}`, `timeline`, `best.{says,pct,found,steps}`, `rounds`, `writing`, `spent.line`, `pace.line`.
- Produces in `parts.js`: `EK.readouts(list)` (`[{label, value, of, sub, info, tag, meter}]`, two to four of them), `EK.meter(part, whole, o)` (a bar; `aria-hidden`, the figure is beside it), `EK.infoNote(id, label, text)` (the (i): a 24 px ring in a 44 px target that toggles its note; `data-act="note"`), `EK.liveTimeline(o)` and `EK.ranTimeline(o)`.
- `EK.liveTimeline({segments, now_s, eta, steps, last_s, note, started, words})`: HTML with percentage positions as artboard 1 (`.tl`): one segment per entry of `timeline`, to scale from 0 to the end of the axis (the largest of the last `end_s` and `eta.to_s`); done filled, the running one filled to `runs_done / runs_planned`, planned dashed, the check hatched, its label above it; `now` line; the end line and the band `eta.from_s` to `eta.to_s`; the best-so-far step line above (`steps`, scaled between its lowest and highest `pct`); the round's number in a segment wide enough for it; labels left (start), *now*, right (`eta.words`, `± <give or take>`), a label hidden when it would overlap. `role="img"` with a sentence in `aria-label` made of the same words.

Strip by state (the element is artboard 1's: state row, readouts, timeline, then facts):

| State | State word, life line | Readouts | Buttons |
|---|---|---|---|
| queued | *Queued* | Starts (*after <study>* as today), Takes (*About <hours> once it starts*) | Remove from queue |
| starting | *Starting*, `life.words` | Now (*Measuring <the starting point's words of today>*; *Then 14 rounds and the final check*), Ends (*about <eta.words>*) | Stop |
| searching | *Searching* / *Searching again* / *Writing changes: 7 of 12* (from `status.now` while `writing`), `life.words` | Now (*Round 6* *of 14*; *58 of 144 runs done*), Left (`time.left`; *<time.used> used · check included*), Ends (`eta.words`; *give or take <spread>* with the (i): `eta.basis_words`; before a band *about <eta.words>*), Best so far (`best` figure in the direction's word; the measure, *on cases it learned from*; tag *Not checked yet*; before one, *Nothing yet*) | Stop |
| final check | *Final check*, `life.words` | Now (*18 of 30 runs*; *adding runs on 5 held-back cases*), Left, Ends, Answer (*No answer yet*; the check's range so far under the timeline as today) | Stop the check |
| stopped by you | *Stopped by you* | Now → *Ended in* (*Round 6*), Kept (`kept.rounds` rounds, `kept.combinations` combinations), Best so far | as today |
| failed with a message | *Stopped by an error* | the error whole, wrapped, in place of the readouts; the round and *stopped at <time.used>* | as today |

- Under the timeline the facts of today (`spent.line`, `pace.line`, the campaign's *Ran in its windows: …*). A bake-off, a run per kind of case and a code study keep their words of today in this element.
- On a phone: Ends first as the largest readout, then Now and Left side by side, the timeline without numbers in its segments, Best so far under it (artboard 3).
- The strip is redrawn only when its markup changed, keeps the focused button, and an open (i) stays open (its id in `S.st.openNotes`). `aria-live` announces only the state word and the headline (a visually hidden line that changes when those change), not every second's figures.

- [ ] **Step 1: tests** (node, with documents as 3a's `tests/made_up_studies.py` writes them, built once in a fixture): one per row of the table; `test_before_the_second_round_the_end_says_about_and_draws_no_band`; `test_the_progress_line_never_gives_way_to_when_it_was_found`; `test_the_band_is_as_wide_as_give_or_take`; `test_an_error_of_thirty_lines_is_shown_whole`; `test_a_strip_without_the_new_keys_has_no_undefined_on_it`; `test_timelines_of_0_1_and_60_rounds_draw`; `test_nothing_on_a_live_strip_says_use_or_better`.
- [ ] **Step 2–4.** fail, implement, pass. Remove the old kicker and caption code that nothing uses; Home's cards keep `EK.runTimeline`.
- [ ] **Step 5: commit** `The strip says what it is doing, what is left, when it ends and how sure`.

### Task 3: When nothing has moved

**Files:** Modify `study-strip.js`, `app.css`; Test `tests/test_app_page.py`

**Interfaces:** Consumes `life`, `kept`, `eta`, `timeline`, `best`. Produces the three variants of artboard 4, chosen by `life.note` alone.

- `quiet`: calm ring in place of the pulse; *Searching · quiet, and that is fine*; readouts Now, *Quiet for* (`life.quiet_s`; *a run usually takes <typical_run_s>*), *Longest run* (`4:50` *of 5:00*, a meter; *3 runs going*), Ends. Stop.
- `silent`: warning tint; *No sign of life · <life.words>*; *It may be stuck in round 6* (during the check *in the final check*); readouts *Silent for* (`life.silent_s`; *it reports every 10 s*), *One run* (`over_limit_s` *past its 5 min limit*; absent when no run is over), Ends *Not known*, *Kept so far* (*5 rounds*; *60 combinations*). The timeline is frozen at `life.last_s`, the gap to now hatched, the rest greyed. *Stop it and continue where it stopped* (stop, then, when the status says it stopped, the same request today's *Continue where it stopped* makes; a toast says each step; when it does not stop within 60 s the toast says so and nothing more is asked), *Keep waiting* (folds the warning to one line: the state word and *Show*; `S.st.waiting` until `life.note` changes).
- `gone`: critical tint; *Stopped without finishing · <life.ended>*; *The search is no longer running* (*The final check is no longer running* when it was checking); readouts *Ended in* (*Round 6*; the job's own error sentence, wrapped), *Nothing lost* (*5 rounds kept*; *60 combinations*), *Best so far* with its tag. A cut mark in the round it ended in, nothing after it. *Continue where it stopped* (`can_resume`), *Run the final check now* (`can_check`); per kind of case and bake-off: today's buttons.

- [ ] **Step 1: tests:** one per state and button, `test_the_page_holds_no_threshold` (no comparison with `quiet_s`, `silent_s`, `over_limit_s`, `typical_run_s` in `static/js`), `test_keep_waiting_folds_until_the_state_changes`, `test_stop_and_continue_asks_to_continue_only_after_it_stopped`.
- [ ] **Step 2–5.** fail, implement, pass, commit `Slow, silent and gone are three strips`.

### Task 4: The strip with an answer

**Files:** Modify `study-strip.js`, `parts.js`, `app.css`; Test `tests/test_app_page.py`

**Interfaces:**
- Consumes `results.final` (as today), `why_not_search`, `learned_pct`, `final.mean`, `final.range90`, the status route's `ran` and `timeline`.
- Produces in `parts.js`: `EK.rangeBand(range, o)` (artboard 5's `.iv`: the 90 % range as a band through *today*, the estimate's dot with its figure above, both ends as figures under it, in the goal's direction word; a range crossing today marks the losing end in the critical ink) used by the strip (`EK.intervalStrip` stays for Home and Compare), `EK.whyKeep(o)` (artboard 7's two rows).
- The strip: the mark and state word (*Use it · final check on 5 cases*, …, today's words); the verdict's `line` as the headline; `why_keep` and `advice`; `against_defaults`; buttons of today in the artboard's order (*Save settings file*, *Open the report*, *Copy a summary* on use; *Check with more runs*, *Open the report* on keep; the others as today, *Open the report* added where a report exists); *The rule: …* with its (i) (the rule's sentence and today's second sentence in the note); right: *90 % range, held-back cases* and the band (*95 % range* for a legacy run, with its own digits), *Why keep, when the search showed 3.8 %?* only when `why_not_search` is there (its sentence behind the (i); the two figures are `learned_pct` and `final.mean`), *How it ran* (`EK.ranTimeline` and `ran.line`).
- Use: the accent strip, only on `decision === "use"`. A run per kind of case, a bake-off, *no difference in any run*, one case, search did not run, skipped, stopped check, missing: today's words and buttons in this element.

- [ ] **Step 1: tests:** update `test_the_study_page_headline_is_the_verdict_line_and_advice` to the new file; `test_the_use_colour_is_only_on_a_use_verdict` (over every decision of the fixtures); `test_why_keep_is_shown_only_with_the_verdicts_sentence`; `test_the_ranges_ends_are_figures_and_its_low_end_is_the_sentences_at_least`; `test_a_legacy_range_keeps_its_name`; `test_every_finished_state_keeps_its_buttons` (a table of state → buttons from today's `strip()`).
- [ ] **Step 2–5.** fail, implement, pass, commit `The answer's strip: the range with its ends, why keep, how it ran`.

### Task 5: Overview

**Files:** Modify `study-overview.js`, `plots.js`, `parts.js`, `app.css`; Test `tests/test_app_page.py`

**Interfaces:**
- Consumes `GET …/tries` (`combinations[].change_pct`, `best_line`, `running`, `rounds`, `restarts`, `quick_cases`, `full_stage`), the status route's `timeline`, `time.now_s`, `eta`, `in_flight`, `stage.workers`, `runs`, `spent`; `results` (`found`, `near`, `changed`, `unchanged`, `held_back` counts, `by_case.held`, `kpis[].outcome`, `final`, `check.runs_per_case`).
- Produces `EK.bestChart(d, o) -> {svg, points}` in `plots.js` (replaces `EK.triesPlot`; `data-plot="tries"`, points as today), `EK.chartLegend`, and in `parts.js` `EK.trackRow(c)` (a setting on the range tried: today's ring, the new dot, the stretch between; a choice as its options; a value alone when there is no range), `EK.caseBars(rows, o)`, `EK.measureBars(rows)`, `EK.failBar(runs)`.

The chart: x seconds since the start with the rounds as bands and their numbers on top; y `change_pct` with the direction named in the line over it (*% lower tour length than today · cases it learned from*, *not checked* while live); dots filled (full look), hollow (quick look), rings (running), a cross (did not finish or left out); the step line from `best_line`; live: a *now* edge, the time to come hatched, the check's place and the end's band; finished: the checked combination marked with its number, *best found, round 9*, with `near` a dashed band from the best down to `near.floor_pct` (*within 1.0 % of the best*), the final check's column with the estimate and its 90 % range. The range of y follows the data; a dot far below is an arrow at the edge as today. Hover, focus, tap and key behaviour, *Follow it* and *Details* as today; the chip stays until 3c. Under it the legend and *Why is a higher dot not the best?* with the (i): *Hollow dots are quick looks on a few cases. Only a full look, on every study case, can become the best so far.*

Live, right column (under the chart below 1100 px): *Right now* (*3 at a time*; per run in flight *63 · Wed-11*, *2:10 of 5:00* and a meter; at most 6, then *and 4 more*; *Writing changes* while the AI writes; *Nothing running* else), *Runs that failed* (`runs.failed` *of* `runs.total` *runs*, a bar by reason, each reason's words and count; *Which* opens The run at *What went wrong*; at 0 only *None of 730 runs*), with AI help *AI so far* (`spent` figure of cap with a meter when there is a cap, *212,400 tokens · 38 requests*, the link *What it proposed* to the AI tab).

Finished: *What changes* (heading *Settings found, not recommended* unless `decision === "use"`; per changed setting its label with its help behind the (i), `EK.trackRow`, *today → new* in the server's `old_text`, `new_text`; *As today: …* from `unchanged`; *All settings of 87* opens the combination drawer; a code study shows today's *change against today's code*, *Show the change*; a search that did not run, and one whose starting point stayed best, today's sentences), *Held-back cases* (the count line from the keys: *4 of 5 better, 1 worse*, failed and same named when not 0; a bar per case from *today*; the overall figure's dashed mark; *mean of 6 paired runs each* from `check.runs_per_case`), *Every measure, on the held-back cases* (goal first; *today → new unit*; the bar to the right where right is better; the pill by `outcome`: the change in the direction word, or *the same*; with two or more goals a measure that moved against its direction links *See the trade-off*), *How the search got there* (the chart complete; beside it *Best found*: `found.round`, `found.of` and the second sentence of `found.line`; *Close to it*: `near.count`, `near.line`'s meaning behind the (i); *Learned vs held back*: the two figures, no sentence), *What next* (today's buttons and rules). A run per kind of case: *Per kind of case* on top of Overview, then the group shown. The order on a phone: What changes, Held-back cases, Every measure, the chart, What next.

- [ ] **Step 1: tests:** `test_the_charts_best_line_is_best_line_not_the_digests_best`, `test_the_chart_is_drawn_to_the_timelines_seconds`, `test_a_hollow_dot_above_the_line_is_explained`, `test_the_bar_of_a_measure_goes_right_where_right_is_better`, `test_what_changes_is_not_recommended_unless_the_verdict_says_use` (every decision), `test_the_held_back_counts_are_the_documents`, `test_near_and_found_are_absent_when_the_document_has_none`, `test_right_now_shows_at_most_six_runs`, `test_overview_of_a_run_from_before_the_keys_draws`, plus today's axis, legend and *not checked* tests moved to the new chart.
- [ ] **Step 2–4.** fail, implement, pass; then a word count of Overview, running and finished, in the report (tables and axis labels apart; budget 100).
- [ ] **Step 5: commit** `Overview: best so far over time, what runs now, what changes, the held-back cases`.

### Task 6: The run

**Files:** Modify `study-run.js`, `parts.js`, `app.css`, `study.js` (remove `details`, `handOver`); `docs/app.md`; Test `tests/test_app_page.py`

Cards, in artboard 12's two columns:
- **The set-up:** starting point (`context.compared_with`, with today's words), goal, rules, cases (*12 to learn from · 5 held back ·* *which* opens a drawer with both lists), time (*5 min a case · 18 h in total · 1 run a case*), application and version (`study.application_version`), harness and version; *Settings tuned*: the first three with today's value on the range tried, *All 6 settings* shows the rest; *Open Set up*.
- **How it ran:** `how_it_ran` and `saved_line` when the document has them, else *As planned* (only on a run that is done and has a final check); rounds and combinations against the plan (ticks as artboard 12 up to 30 rounds, else a bar); the finished timeline with the check's length; `check.line`; `time_note`; `final.read_twice`; `final.next`; the recheck button with its why; the campaign's windows; live: the same with what ran so far.
- **What went wrong:** one row per reason of `runs.reasons` (words, runs, combinations, *What to do about it*); a reason's combinations open a drawer listing them, each opening its own drawer (3c turns them into the filtered table); `gated_line`; *Nothing went wrong* when there is none.
- **What it cost:** time used of the time allowed; the AI's `spent.line`, requests, tokens; runs, of which failed.
- **Figures:** today's *Held-back cases* and *Cases it learned from* tables and *Every measure* on study cases and held-back cases, folded.
- **Files:** today's whole download list, *Show the settings file* / *Settings found, not recommended*, *Show today's settings*, *Copy a summary*, *Open the report*, *Save the study as zip*; a code study's *Show the change*.

- [ ] **Step 1: tests:** `test_everything_details_said_is_on_the_run`, `test_the_settings_files_are_reachable_after_use_and_after_keep`, `test_as_planned_only_when_the_document_says_nothing_else`, `test_the_failed_combinations_open_from_their_reason`, `test_the_run_tab_of_a_live_run_counts_as_it_goes`.
- [ ] **Step 2–4.** fail, implement, pass. **Step 5:** `docs/app.md`: the page's order and The run, in a few lines (3d rewrites the chapter). **Step 6: commit** `The run: the set-up, how it ran, what went wrong, what it cost, the files`.

### Task 7: Phone, dark, keyboard, and the look

The controller looks at every state beside its artboard at 1280 px and 390 px in light and dark, writes the differences of structure, order and state into this task, and dispatches them as one fix; then ticks the list below.

- [ ] **Step 1:** the fixes. **Step 2:** `tests/test_app_page.py` whole. **Step 3: commit** `The Study page at 390 px and in the dark`.

## Decisions

1. The Combinations tab appears in 3c. Until then *Which* (failed runs) opens The run at *What went wrong*, and *All settings of 87* opens today's combination drawer. The address `view=combinations` opens Overview.
2. The chosen-combination chip stays through 3b (the spec replaces it with the table's ticks, which 3c builds).
3. Today's case tables and *Every measure* on both kinds of cases are kept, folded, in The run's *Figures*: section 6.8 does not name them, and section 7 lets nothing go missing.
4. *Learned vs held back* shows the two figures without artboard 5's sentence (*Smaller on cases it never saw*): no key says it.
5. The page's scripts are split by place (`study-strip`, `study-overview`, `study-run`, `study-views`); the components stay one function each in `parts.js`, the charts in `plots.js`.
6. A live strip announces its state and headline to a screen reader, not its figures: they change every 2.5 s.

Rulings on the builder check (2026-11-30). Where one differs from a task's text above, the ruling wins.

7. **Seconds (Task 5).** The chart uses only the timeline's active seconds: the digest's `end_s`, `start_s`, `restarts_s`, `best_line[].s`; the line is `best.steps`, the one the timeline shows.
8. **Every measure (Task 5).** The pill and the bar are `change_pct`; the goal's is the strip's number.
9. **The answer's measure (Tasks 1, 4, 5).** The strip's band, figures and the phone's two figures use `results.measure.direction` (else the goal's). When `numbers_from` names another level than the goal, or `final.mean` is null, the chart's final-check column, the overall mark and *Learned vs held back* are absent, and the phone's strip shows the decision word alone.
10. **Reasons (Task 6).** A reason's combinations are `reasons[].ids`.
11. **Set-up (Task 6).** Rules from `results.rules`, application and harness from `results.context`, cases from `results.context.cases`, *Settings tuned* from `results.changed` (`tries.parameters` before there are results), never today's study for an older run.
12. **Where it ended (Tasks 2, 3).** *Ended in round N* is the `cut` segment's round (or *the final check*); with no cut segment *After round N* from `rounds.done`. *of 14* is left out when the round in progress is beyond the planned ones.
13. **How long (Tasks 4, 6).** A run that is over shows `ran.used`, a live one `time.used`; `how_it_ran` is shown word for word and `ran.line` not repeated beside it.
14. **Stop and continue (Task 3).** It keeps today's stop question, whose text says it goes on by itself. Search: `start {resume}`; final check: `final-check`; per kind of case, a bake-off and an armed campaign: only *Stop* and *Keep waiting*.
15. **Gone (Task 3)** keeps *Start it again* as its last button.
16. **The check's range so far (Task 2)** is `EK.rangeBand` in the direction's words, live and on a stopped check; `EK.intervalStrip` stays for Home and Compare.
17. **Overview in every state (Task 5).** The finished cards show only when the shown group's `final.decision` is use, keep, worse or single. A pending group, a stopped, skipped or missing check, a run stopped by you, failed or gone: the chart, *Runs that failed*, *AI so far*, *What next*, and on a done run without figures *What changes* headed as not recommended. Queued and starting: the chart's empty state and *Right now*. A bake-off: its one sentence, the branches' lines, *What next* (with *Compare branches*).
18. **One figure (Tasks 1, 5).** Hover card, chip, drawer and the Settings panels show `change_pct`; per-case figures stay.
19. **Kept words.** The range's caption (`EK.rangeCaption`) goes into the rule's note, except `failed_more`'s sentence, which stays visible under the band; *Nothing to change: keep …* and its paragraph head *What changes* when not use; `status.best.line` goes into *How it ran*; the chart keeps the family line and the marking sentences and drops *A new best … ago*. Task 5 moves the files of `handOver` to The run, where Task 6 gives them their card.
20. **Header (Task 1).** *Study · started Mon 20:00* / *Study · Mon 20:00 to Tue 13:42* from `time.started`, `time.ended`; the sub line gains *goal: lower tour length* from the goal's words of today. The timelines' end labels are the same words.
21. **All settings (Task 5).** The combination drawer also lists the settings that are as today, under the table.
22. **The running segment (Task 2)** fills by its open stage, unfilled while there is none; its line says the stage's cases (*58 of 144 runs done · on 5 cases*). It may start again within a round when the full look begins: the words say which look it is.
23. **Arithmetic.** The blocker is for new code. Today's Cases tallies, *Hardest case* and the Settings band stay as they are; `check().planned` is replaced by `stage` or the check segment's numbers.
24. **AI figures** are the status route's while live and `results.spent` after.
25. **Redraw (Tasks 5, 6).** One slot per card; a card is redrawn only when its markup changed; focus, open notes, open folds and the scroll stay.
26. **Compact strip of quiet, silent, gone (Task 3):** the state word, the title line, *Stop* (gone: *The answer* has no place; no button). During the check the quiet word is *Final check · quiet, and that is fine*.
27. **One run past its limit (Task 3)** uses `over_limit_s` with `over_limit_of_s`.
28. **Stopping (Task 2).** While `stopping` is true the state word is *Stopping* and the Stop button is disabled.

29. **Documents for the tests.** The session fixture `study_documents` (tests/conftest.py, from 3a) gives every made-up study's eight documents (`study`, `harness`, `runs`, `status`, `tries`, `results`, `combinations`, `verdict`) as the page receives them. Tests that use it are in a new `tests/test_study_page.py`, marked `slow` (the fixture takes about 35 s once); they put the documents into `EK.study.st` under node and read the markup. Source-level tests of today stay in `tests/test_app_page.py`.
30. **Goals in order of importance.** `status.best.line` (*No combination beat the starting point*) and `best.found` can stand against each other there: the page shows `best.line` only where `best.found` is null.
31. **Looking.** `tests/made_up_studies.py HOME --keep-alive` writes the library the page is looked at on; its address is opened through the app's preview (`.claude/launch.json`, git-ignored, name `study-page`: `evolvekit app --home HOME --no-browser --port 8781`).
32. `runs.reasons[]` as built: `key`, `label`, `words`, `todo`, `state`, `kind`, `runs`, `combinations`, `ids`; a quick look is no reason. `rounds.current` may be beyond `rounds.planned`.

## What today's page offers (to tick off at the end)

From `study.js` and `docs/app.md` as they are at 4759e8c. Each line stays reachable after 3b and 3c.

**Header and notices**
- [ ] 1 the run's start date, the study's name, settings · study cases · held back (a code study counts no settings)
- [ ] 2 *Past runs (n)* (the drawer, its marks, its campaign history lines, *Compare two runs*; `?runs=1` opens it) and *Set up*
- [ ] 3 the branch line of a run `study pr` made; *An earlier run (…) says use: …* on the latest run only
- [ ] 4 notices: rehearsal clock; campaign line with its history and *Resume the campaign*; *Continued where it stopped, after a restart*; busy computer with *Is it still fair?*; plan notes before and while it runs; *An older run of this study* with *See the latest*

**Strip**
- [ ] 5 queued (*Starts after …*, *About … once it starts*, *Remove from queue*); starting (what it measures, what comes then)
- [ ] 6 searching: best so far in `study status`'s words with *Not checked yet*; *Nothing better yet*; *Writing changes: 7 of 12.*; *Searching again* after a resume; AI spend; pace line; Stop
- [ ] 7 final check: runs of planned, *No answer yet*, its range so far on the held-back cases, *Stop the check*; a bake-off's words
- [ ] 8 failed (error, *Continue where it stopped*, *Start it again*); stopped by you (*Run the final check*, *Carry on*); check stopped (its range so far, *Continue the check*)
- [ ] 9 use, keep, worse, one case, nothing beat the start, search did not run, per kind of case, missing: line, advice, `why_keep`, `against_defaults` (line and note), the rule and its drawer, the range (90 %, or a legacy 95 %), captions, buttons (*Save settings file*, *Copy*, *Check with more runs*, *Start a new study*, *Hold back more cases*, *Continue …*)
- [ ] 10 *No difference in any run*: the line and no band; a bake-off's branch lines under the verdict, *See the branches side by side*, *Compare branches* when no run is live
- [ ] 11 *Ran in its windows: …* under the strip; a run per kind of case that stopped (*Start it again*)

**Views**
- [ ] 12 Tries: every dot by time, best line, quick looks, rings, excluded marks, restarts, the family of the checked combination on *use*, the empty states; hover, focus, tap cards; arrows, Home, End, Enter; *Follow it*
- [ ] 13 Cases: a dot per try, badges of the group, *ahead of today*, *Hardest case*
- [ ] 14 Settings: the six that moved the result most, *Show all*, today's value, the band
- [ ] 15 Code (a code study): every change, best first, *Details*
- [ ] 16 tab counts that follow a live run; arrow keys on the tabs; the tab, run and group in the address
- [ ] 17 the chosen combination marked in all views; its figure's words before and after the verdict
- [ ] 18 one combination: what it changed (or the diff), case by case, *comes from*, the failed runs' output and how each was started

**Per kind of case**
- [ ] 19 each group's mark, name, cases and line; *Which cases get which settings*; the group chips, the running one marked

**Below**
- [ ] 20 *Settings to use / to keep* and the code's: what changed with each setting's help; *Nothing to change: keep …*; *Show today's settings*; *Show the settings file* / *Settings found, not recommended*; *Copy a summary*; *Open the report*; every download; *Save the study as zip*; *Show the change*
- [ ] 21 What next: *Continue …* (campaign and *Search now instead*, disabled while a request is out), *Start a new study from this*, *Compare with…*
- [ ] 22 Details: time per case, in total, took; combinations; starting point; AI spend; `how_it_ran`; `saved_line`; `final.next`; `read_twice`; the recheck button with its why; held-back cases and cases it learned from (runs, failed, start, best, change); every measure on study cases and on held-back cases; rules; *What went wrong* with what to do and the failing combinations; `gated_line`; the search's best as past; `time_note`

**While open**
- [ ] 23 polls 2.5 s while live, the runs route by `poll_s`; follows a newer run; keeps focus in the strip; brings header, notices and runs drawer up to date; the campaign's line
- [ ] 24 Pepper, its announcement, the notification, the tab's title; `results` again when the run ends
