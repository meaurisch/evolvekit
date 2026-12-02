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

## 3b — the strip, the tabs, Overview, The run (`v2/3b-study-page-strip`)

Plan: [2026-11-29-v2-3b-study-page-strip.md](../plans/2026-11-29-v2-3b-study-page-strip.md), seven tasks; its
Decisions 1 to 32 hold the rulings, 7 to 32 from the builder check. What a reader of the pull request
should know:

| # | Decision | Why |
|---|---|---|
| M1 | The running segment fills by its open stage (quick look, then full look), so it starts again within a round; its line says on how many cases | the engine plans runs per stage, not per round |
| M2 | *of 14* is left out when the timeline lists rounds beyond the plan | the engine is given two or three rounds more than the plan shows |
| M3 | The pace line (*At this pace the time buys about 13 of the 14 planned rounds.*) moved behind the Ends (i) | beside a timeline that ends halfway between *if it settles* and *if it does not* it was a third count of the rounds to come; a fresh reader named it the third most confusing thing |
| M4 | `life.why` (new key): the gone strip's plain sentence; the job's error, which quotes an engine log line, stays in *What went wrong* | words made plain (spec 6.2) |
| M5 | A final check that died offers *Run the final check now*, not *Continue where it stopped* | the latter would start the search session again |
| M6 | *Stop it and continue where it stopped* goes on only when the run says it stopped (or is gone); a run that ended with its own error is left as it is | the server's resume drops the error |
| M7 | `status.rule` (new key): The run says what will decide in every state (*Decides*) | a fresh reader of a running study found the rule nowhere |
| M8 | `status.continued` (new key): *As planned* and *of 18 h* are never said of a continued run | `job.json` keeps only the last continuation's hours |
| M9 | *found in round 6, the last one finished* while the best is of the last round (live only) | the reader could not tell *still getting better* from silence |
| M10 | While a pointer or a key is down on the page nothing is redrawn (2 s at most) | a poll between press and release swallowed the press: the reader pressed twice |
| M11 | The chart's and the bars' marks use the accent only on *use*; the axis reaches at most 1.25 times what must be seen, every dot beyond is an arrow | one far try flattened the best-so-far line |
| M12 | A run per kind of case shows its own start and no end in the header, no *How it ran* and no range of one kind as the run's | a kind's facts were said as the run's |
| M13 | The branches' lines of a bake-off stand in the strip only; *Compare branches* once per screen; the paragraph under *Nothing to change* is behind an (i) | word budget |

**Looked at** (the app on the made-up library, in the preview; 1280 px light and dark, 390 px light and
dark): running, quiet, silent, gone, queued, check, use, keep, stopped, failed, per kind of case, The run,
beside artboards 1 to 7 and 12; the implementers rendered every other state with headless Edge. No
difference of structure, order or state is left but: *gone* has three readouts (the error's sentence needs
the width); Files stands under the set-up; the label at the last report is *last report 02:56*.

**Words on Overview before a click** (tables and axis labels apart; desktop / phone): running 48 / 40, AI
43 / 35, final check 72 / 64, use 93 / 76, keep 103 / 86, worse 105 / 88, levels 81 / 64, code 88 / 71;
per kind of case 98 to 146 (each kind's own line).

**Fresh readers, first pass.** Running: R1 to R6, R9 to R11 and C3 PASS within the clicks; R7 right but
hesitant (M9); C2 not on a running page (M7). Finished (use, keep): F1 to F13, W2, W8, W10, C1 to C4 PASS
within the clicks; W9 not reached. The full check is 3d's.

**Reviews.** Seven tasks, seven reviewers; each found at least one real fault, fixed in one round. The
whole-branch review: three important (a false *Nothing went wrong* beside *No sign of life*, the reference
manual, M3), twelve minor; fixed in one wave with the reader's three.

**Gate:** `python tasks.py check` on edd5651: **4026 passed, 5 skipped, 1 failed in 1 h 05 min 57 s**. The
one is `test_the_permutation_p_on_300_rows_and_8_settings_takes_under_a_second`, which 3b does not touch
(`status.py` is unchanged since 3a): 1.37 s of a 1 s limit on a machine that had been at work all night.
Run alone right after, the base f68cbe8 took 1.03 to 1.09 s and failed it too, 3a's green commit 1.08 to
1.11 s, this one 1.14 s, then 0.89 and 0.96 s (passed): the machine's speed, not the branch.

## 3c — Combinations (`v2/3c-study-page-table`)

Plan: [2026-11-29-v2-3c-study-page-table.md](../plans/2026-11-29-v2-3c-study-page-table.md), six tasks; its
Decisions 4 to 17 are rulings on the builder check.

| # | Decision | Why |
|---|---|---|
| T1 | **The default order puts full looks first**, then quick looks and running rows, then failed and left-out ones, each in the goal's order (departs from the letter of spec 6.5: *best first, failed and left-out rows last*) | a quick look on 4 of 12 cases stood above the checked combination; a fresh reader took it for the best |
| T2 | The chart, the cards and the Cases and Settings dots are drawn by the row's `state`, not by the digest's `full` | a combination cut off at the full look was a filled dot above the best line while its row said *Quick look only* (found by the whole-branch review) |
| T3 | *159 combinations tried* in the strip; beside the chip *All 180* an (i) says which count is which | the reader's first confusion |
| T4 | *See them* (close to the best) opens the full looks filtered by `near.floor_pct` itself | it opened all 55 full looks |
| T5 | A row on fewer cases shows its other measures muted with the starting point's on the same cases in the tooltip; the side by side never joins figures of different cases and says when nobody knows | figures of 4 cases beside a *today* of 12 |
| T6 | One combination's settings file is written to a temporary folder; `runs/<id>/downloads/` is never touched; the .csv and the settings file carry the kind of case shown | the export's folder is the delivered answer's |
| T7 | The drawers belong to the kind of case shown when they opened, and close when another comes | ids are the same in every kind: the drawer turned into another kind's combination |
| T8 | One poll at a time; one that has not answered is given up after 30 s, then 60, 120, 240 s, its requests aborted; `/runs` likewise | a hung server held every connection of the browser |
| T9 | *above* and *below* are strict, as the spec's words; the goal filters in its direction's words (*at least 3 % lower*) | |
| T10 | A repeat names the combination it equals (`same_as`, new key) | *The run kept no values of it* left W1 a press short |
| T11 | The side by side has no key in the address; closing a drawer returns to the table as it was | decision 10's list |
| T12 | In the side by side the accent stands only on the one the final check says *use* | artboard 11's orange dot would recommend on a keep |

**20 settings × 500 combinations** (made-up study *big*, in the app's browser pane on this laptop): the
`combinations` document is **916 kB** as served (637 kB compact), fetched in 100 to 120 ms and parsed in 2 to
3 ms; built at the server cold in 73 ms (230 ms with its event log), cached 2 to 3 ms; **a sort takes 25 ms**
(median of 56 over all 28 heads, worst 47 ms, layout included; target 100 ms); the markup of one page is 59 kB.

**Looked at** beside artboards 8 to 11: the table (use light, big dark), the drawer, the side by side, the
phone's cards (by the implementers' headless pictures). Differences kept: *Why it stopped* is not frozen;
pages on a desktop, *Show 25 more* on a phone (spec over artboard).

**Fresh reader, first pass** (table, finished *use* and *big*): W1 to W7, W11, F11, W2 PASS within the clicks;
five confusions, all changed (T1, T3, T4, T9, T10).

**Reviews.** Every task had a reviewer; the faults that mattered: a plot never redrawn after the verdict, a
.csv of another kind of case, a drawer that opened for the wrong press, *Save its settings file* of another
kind. Whole-branch review: two important (T2, T8's `/runs`), ten minor; one wave.

**Gate:** `python tasks.py check` on 76de23e: **4206 passed, 5 skipped, 1 failed in 1 h 04 min 42 s**: the same
one-second timing test as 3b's (1.20 s). Run alone right after, in turns: the base f68cbe8 0.69 to 0.71 s, this
commit 0.66 to 0.72 s, all passed. 3c does not touch `status.py` (nor did 3b).

## 3d — the check (`v2/3d-study-page-check`)

Plan: [2026-11-29-v2-3d-study-page-check.md](../plans/2026-11-29-v2-3d-study-page-check.md), three tasks; its
Decisions 2 to 12 are rulings on the builder check.

| # | Decision | Why |
|---|---|---|
| E1 | A measure that moved against its direction reads *worse: 1.5 % lower*, after the check only | a persona reader quoted *1.5 % lower · worse* as 1.5 % higher |
| E2 | What the chance is of (`rule_note`, new key) and *Decides* stand on a running page too | C2 was half answered there |
| E3 | *10 had the values of another combination, 3 more in the round that was cut off* | *10 repeated* stood beside *13 the same* |
| E4 | *What next* on *use* begins with *Save settings file*; on *keep* with *A firmer answer*, its sentence behind an (i) | F12 without a guess; the (i) departs from the spec for the word budget |
| E5 | *What it cost* says the final check is included | a persona reader could not tell |
| E6 | The header names every goal of a study with goals in order | it named one |
| E7 | The made-up `keep` is another search than `use`, and has an earlier finished run that says *use* | both pages showed one search and so contradicted each other (the fixture's fault); W9 needs the earlier run |
| E8 | The server's connection queue is 128 instead of 5 | a page that asks for all its scripts at once could lose one |
| E9 | *An earlier run (…) says use* keeps its words (spec section 7; Home and the command line say the same) and moved from above the verdict to under the strip, muted | two persona readers called it a risk; the last reader still found *says use* under a keep confusing, and read it right |
| E10 | *The run*, *Files*: on an answer that is not *use* the harness's files stand behind *Found, not recommended:* | **a fault of 3b**: the old page's sentence about them had gone, so the files of the settings found stood under *Settings to keep*. Found by persona round 3. A run per kind of case's own two files stand apart (its answer is in them; found in review) |
| E11 | One combination's cases one by one are open where there are at most 12, labelled *12 cases one by one* | **W7 took both table readers three clicks** (*Show the 12 cases* was the third); departs from spec 6.6's closed fold |
| E12 | *Hardest case* has its whole name | it said *city* for *city-centre-am* |
| E13 | Side by side has no picture; phone pictures are 500 px wide; Pepper covers cells in the pictures of the table | it has no address; headless Edge's narrowest; cosmetic |

**The 40 questions**, asked of fresh readers (nothing but the app's address and the question), on made-up studies.
The clicks are the readers' own count; a typed number with Enter counts as one with its box.

| Question | Study | Clicks | Allowed | Result |
|---|---|---|---|---|
| R1, R2, R3, R4, R7 | running | 0 | 0 | PASS |
| R5 | running | 1 | 0 to 1 | PASS |
| R6 | quiet, silent, gone | 0 | 0 | PASS, each told apart |
| R9 | running | 0 for how many and why | 0 to 1 | PASS |
| R10 | running | 1 | 0 to 1 | PASS |
| R11 | AI running | 0 | 0 | PASS |
| F1, F2, F3, F4, F5, F7, F8 | use (F2 also keep and levels, F8 also levels) | 0 | 0 | PASS |
| F6 | use | 1, named and not pressed | 1 | PASS |
| F9, F10, F11 | use | 1 | 1, 1, 1 to 2 | PASS |
| F12 | use, keep | 0 | 0 | PASS |
| F13 | keep | 1 | 0 to 1 | PASS |
| W1 | use, big | 2 | 2 | PASS |
| W2 | use | 1 | 0 to 1 | PASS |
| W3 | use | 1 | 1 | PASS |
| W4 | use | tab, then tick, tick, compare | 2 after the tab, the three being one act | PASS by the spec's count |
| W5 | use | 2 | 1 to 2 | PASS |
| W6 | use | 2, named and not pressed | 2 | PASS; one reader was unsure whether the file is the filtered rows (its tooltip says every combination) |
| W7 | use | 3 of both readers, then 2 of a new one | 2 | PASS after E11 |
| W8 | use | 1 | 1 | PASS |
| W9 | keep | 0 | 0 to 1 | PASS |
| W10 | use | 0 | 0 | PASS |
| W11 | use, big | 2 to sort, 2 to filter by state; **tab and 4 more to filter by a setting's value; 3 to one failure reason** | 1 to 2 | PASS for *can I*; a filter by value cannot be made in two |
| C1, C3 | use, running | 0 | 0 | PASS |
| C2 | use; running | 1; 2 | 0 to 1 | PASS on an answer; 2 on a running page (*The run*, (i)) |
| C4 | use | 1 | 1 | PASS |
| C5, C6 | AI running; levels | 1 | 1 | the place and its sentence stand, as this stage promises; the readers looked for the answer and did not find it |

What the readers stumbled over and that stays: 180 in the tab beside *159 combinations tried* (the (i) beside *All 180*
says which is which; three readers did not press it); the number box needs Enter; *Why it stopped* is empty for full
looks; *others of its round were ahead there* was hard to read once.

**The persona round.** Ten fixed questions (the plan's ruling 11) about *use*, one reading, then a look at *keep*. The bar
is 8 of 10 and no blocker. A new reader (sonnet) each time.

| Round | Right, checked against the page | Sure, by the reader's own word | Blocker | |
|---|---|---|---|---|
| 1 | about 8 | not of 7 and 10 | *use* and *keep* looked like one study that contradicts itself (E7) | not passed |
| 2 | 10 | 7 (not of 7, 8, 10) | none | see below |
| 3 | 10 | 7 (not of 4, 6, 10) | none | see below |

Rounds 2 and 3 pass when right answers are counted and miss by one when only the answers the reader was sure of are.
The ruling does not say which it meant, and round 1 was judged by the second, so **neither round is claimed as a pass**.
No fourth round was run until one came out better. What was left unsure in round 3: how the 98 % is calculated and how
far five cases carry (4), that no case broke the 8 km rule (6: the page shows the mean per measure only), and which
of the next steps is advised, and how the file gets into the planner (10). Round 3's real finds are E10 and E12.

**Words on Overview before a click** (the function in `tests/test_study_page.py`, limit 105): use 105, keep 104, running 48,
levels 85, per kind of case 98 and more (each kind's own line). A setting that stays as today adds a line: 108 to 110.

**The manual and the pictures.** The chapter was rewritten from the page; the whole-branch reviewer checked about 75 of
its statements and found six wrong or too wide (changed). 19 pictures, 3.00 MB, made by `docs/app/make_screenshots.py`
from its own made-up library; a picture that is not whole never replaces the committed one.

**Reviews.** The whole-branch review of 67ab5fa..22a6b9d (the first three commits had their own): two important (the
*Ends* note's order; the picture script overwrote a good picture with a bad one), nine minor, six sentences of the
manual; one wave, re-reviewed clean. The fix of E10 had a review of its own, which found one real fault (E10's last
sentence). E11, E12 and the label had tests and no second reviewer.

**Gate:** `python tasks.py check` on 47757be: **4255 passed, 5 skipped, 2 failed in 1 h 03 min 36 s**; lint clean.
Neither failure is in this stage's code or tests, and neither of 3d's two runs was green:

- `test_the_permutation_p_on_300_rows_and_8_settings_takes_under_a_second` took 1.996 s under the gate. It is the test that failed
  in 3b and 3c; this stage does not touch what it times. Alone, right after the gate, the machine still hot: 1.222 (failed),
  0.960, 0.941 s; then five times in turns on a quiet machine: 0.60 to 0.81 s on master f68cbe8, 0.59 to 0.80 s here.
- `test_tree.py::test_materialise_applies_and_commits` asserts that `bad` is not in what `git worktree list` prints, and the
  commit's random hash was `7a4bad8`. A coincidence of the hash; this stage does not touch `tree.py` or its test. Alone it
  passed three times of three. Left as it is (another lane's file); the assertion wants the folder's name.

The first run, on f501038, was 4255 passed, 5 skipped, 2 failed in 1 h 22 min 53 s: the same timing test (1.476 s), and
`test_a_quiet_strip_says_for_how_long_and_what_the_longest_run_has_left`, **a fault of 3b's test**: it wanted 15 minutes and some
seconds, and making the study had taken over a minute. With the making slowed by 70 s on purpose, that test and one more
failed and 298 passed; both now compare with the document's own figures (47757be), and pass either way.

## The end (2026-12-01)

| Pull request | Stacked on | State | Gate |
|---|---|---|---|
| [3a, the data: #95](https://github.com/meaurisch/evolvekit/pull/95) | master f68cbe8 | PASS | 3787 passed, 5 skipped (49:29), green |
| [3b, the strip: #96](https://github.com/meaurisch/evolvekit/pull/96) | #95 | built; has fault E10 until 3d is merged | 4026 passed, 5 skipped, 1 failed (timing) |
| [3c, the table: #97](https://github.com/meaurisch/evolvekit/pull/97) | #96 | built; has fault E10 until 3d is merged | 4206 passed, 5 skipped, 1 failed (timing) |
| [3d, the check: #99](https://github.com/meaurisch/evolvekit/pull/99) | #97 | PASS but for the persona round, which is not claimed | 4255 passed, 5 skipped, 2 failed (timing; a hash that spelled *bad*) |

Nothing is merged. **#96 and #97 are to be merged only together with 3d** (E10): on a keep they show the files of the settings
found under *Settings to keep*.

- **The 40 questions:** the table is in 3d above. All asked of fresh readers; 38 pass; C5 and C6 are places only (their
  answers are stage 4's and the engine lane's). W11 by a setting's value takes the tab and four more; C2 takes two on a running page;
  W4 counts three presses as one act, as the spec does.
- **20 settings × 500 combinations:** `combinations` is 916 kB as served (637 kB compact), fetched in 100 to 120 ms; a sort takes
  25 ms in the median and 47 ms at worst (target 100).
- **Words on Overview before a click** (limit 105): use 105, keep 104, running 48, levels 85, per kind of case 98 and more;
  108 to 110 where a setting stays as today.
- **The persona round** (8 of 10, no blocker): round 1 not passed; rounds 2 and 3 had 10 right, 7 sure, no blocker. Not claimed.
- **The engine lane:** `git merge-tree` of this branch with `v2/1b-search` (#98) conflicts in five files:
  `evolvekit/skills/shared/evolvekit.md`, `evolvekit/status.py`, `tests/test_app_jobs.py`, `tests/test_app_page.py` and
  `tests/test_verdict.py`. GitHub calls each mergeable against master; whichever lane lands second resolves them. Not tried here.
