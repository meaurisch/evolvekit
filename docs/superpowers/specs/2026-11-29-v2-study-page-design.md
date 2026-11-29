# evolvekit v2, stage 3: the study page, for someone coming back

29 November 2026 · app lane · design approved by the owner on the canvas (see *The design pack*)

The Study page is rebuilt around the questions of a person who comes back to their desk and finds a
study running or finished. This document is the agreed question list, the design that answers it, and
what the build may and may not change. No product code was written in the design session.

## 1. Why

From the owner's real cases (v2 plan, Table 1, obstacles 2 and 3):

- A returning user has questions the page does not answer easily, such as which settings were used
  for which run, and other questions of analysis.
- Runs take very long, and it is not always clear what the progress is.

Stage 4 (AI in the open) and the engine lane's trade-off view follow. Each gets a place on this page
now and its own design later.

## 2. Goals, non-goals, anti-goals

**Goals**

1. Each of the 40 agreed questions (section 4) is answered within two clicks of opening the page.
2. One table of every combination: settings, every measure, state, why it stopped; sort, filter,
   compare two, save as a file.
3. One strip that says what is happening now, how much is done and left, when it ends and how sure
   that time is; and what is true when nothing has moved.
4. A reserved place for the trade-off view and for stage 4.

**Non-goals:** the search, the final check, the verdict's rule and words, Home, Set up, Compare
(studies), the report's content, the expert dashboard, the content of the Trade-off and AI tabs.

**Anti-goals** (a build that does any of these has failed, even if every question is answered):

- Anything on the page says *use it*, or *better* as a judgement, before the final check has decided.
- A number is calculated in the page. Every number comes from a documented key (section 9).
- The verdict's `line` and `advice` are reworded, shortened or composed by the page.
- Something a user can do on today's page can no longer be done.

## 3. What was found on today's page

Looked at on the offline demo (running and finished) and read in `study.js`, `tries.py`,
`verdict.py`, `jobs.py` and `status.py`:

- The page never reads the full status document. `GET …/status` is a projection built by
  `jobs._status_at`; the stall state, the last sign of life, the expected end with its basis, the
  runs in flight, the failure reasons and the token counts exist in `status.py` and reach only the
  expert dashboard.
- The progress sentence (*Round 1: 8 combinations on 2 cases, 2 of 16 runs done*) is shown only
  until the first better result; then *Found 1 min ago* replaces it.
- One combination's settings sit behind a dot of 7 px in a chart. There is no table of all
  combinations, no side by side of two, and no file of them.
- Dots above the best-so-far line (quick looks) are explained only by a legend line.
- While a run is live, Details says *0 tried* while the tab says 16: `results` is fetched once.
- A failed run's error is cut off in the strip (*… for the fina*).

## 4. The agreed questions (the acceptance test)

The owner ticked 41 questions on 29 November 2026: 35 Want, 6 Maybe, none skipped, none added. Five
Maybes stay in (marked M). One is out: *Is the time that is left worth it, or could I stop now?*
needs the smallest gain a plan can show, which the v2 plan places after v2; the page says when the
best was last improved and stops there.

**The test.** A fresh reader, given a study and one question, finds the answer within two clicks,
starting from the page as it opens (Overview). A click is a tab, a row, a button, a link or an (i);
scrolling and hovering are not clicks. *Where* names the place; *Clicks* is the most allowed.

**While it runs**

| # | Question | Where | Clicks |
|---|---|---|---|
| R1 | Is it still running, or has it stopped? | strip: state word and life line | 0 |
| R2 | What is it doing right now? | strip: *Now*; Overview: *Right now* | 0 |
| R3 | How much is done, and how much is left? | strip: *Now*, *Left*, the run timeline | 0 |
| R4 | When will it finish? | strip: *Ends* | 0 |
| R5 (M) | How sure is that finishing time? | strip: *give or take*, the end band; (i) for the basis | 0 to 1 |
| R6 | Nothing has changed for a while: is it stuck, or just slow? | strip: the quiet states (section 6.2) | 0 |
| R7 | What is the best so far, when was it found, is it still getting better? | strip: *Best so far* and its line above the timeline | 0 |
| R9 | Are runs failing, and why? | Overview: *Runs that failed*; *Which* opens Combinations, filtered | 0 to 1 |
| R10 | Why is a combination with a bigger gain not the best so far? | Overview chart: hollow dots and the (i) under it | 0 to 1 |
| R11 | How much has the AI used so far: tokens, requests, money? | Overview: *AI so far* | 0 |

**When it has just finished**

| # | Question | Where | Clicks |
|---|---|---|---|
| F1 | Is it done, and did it end normally? | strip: state word, *How it ran* | 0 |
| F2 | What is the answer: use the new settings, or keep today's? | strip: the verdict's line and advice | 0 |
| F3 | Can I trust it? How sure is it? | strip: the chance in the line, the 90 % range | 0 |
| F4 | How much better is it: at least, and most likely? | strip: the line and the range's ends | 0 |
| F5 | Which settings gave the best result, and how do they differ from today's? | Overview: *What changes* | 0 |
| F6 (M) | How do I take the new settings away as a file? | strip: *Save settings file* | 1 |
| F7 | Did every held-back case get better, or did some get worse? | Overview: *Held-back cases* | 0 |
| F8 | What happened to the other measures? | Overview: *Every measure* | 0 |
| F9 | What did it cost: hours, combinations tried, AI? | strip: *How it ran*; The run: *What it cost* | 0 to 1 |
| F10 | Did it run as planned, or stop early, and why? | The run: *How it ran* | 1 |
| F11 | Which combinations failed or were left out, and why? | The run: *What went wrong*, each row opens Combinations filtered | 1 to 2 |
| F12 (M) | What do I do next? | strip buttons; Overview: *What next* | 0 |
| F13 | The search showed a gain. Why does the answer still say keep? | strip on keep: the two-row picture and its (i) | 0 to 1 |

**A week later**

| # | Question | Where | Clicks |
|---|---|---|---|
| W1 | What did combination 14 use? | Combinations: *Find a number* opens its drawer | 2 |
| W2 | Is the best a lone lucky one, or one of many good combinations? | Overview chart: the *within* band and its count; link to Combinations | 0 to 1 |
| W3 | Which settings mattered, and which values did well or badly? | Settings tab | 1 |
| W4 | What is the difference between these two combinations? | Combinations: tick two, *Compare the two* | 2 after the tab |
| W5 | Why did this combination stop, fail or get left out? | Combinations: *Why it stopped* in its row; the drawer's headline | 1 to 2 |
| W6 | Every combination with settings and measures as a file, for Excel? | Combinations: *Save as .csv* | 2 |
| W7 | How did one combination do case by case? | Combinations: row, drawer: *Case by case* | 2 |
| W8 | What exactly was the set-up? | The run: *The set-up* | 1 |
| W9 (M) | Which run am I looking at, and what did earlier runs say? | header: the run's dates; *Past runs* | 0 to 1 |
| W10 | Was the best found early or late? | Overview chart: *Best found: round 9 of 14* | 0 |
| W11 | Can I sort and filter the combinations? | Combinations: column heads, chips, *Filter* | 1 to 2 |

W4 counts its clicks from the Combinations tab: tick, tick, compare is one act of choosing two; the
owner accepted it on the canvas.

**When showing a colleague**

| # | Question | Where | Clicks |
|---|---|---|---|
| C1 (M) | What was studied and what came out, in one sentence? | header line and the verdict's line | 0 |
| C2 | What rule decided, and what does the 95 % mean? | strip: *The rule* and its (i) | 0 to 1 |
| C3 | Is this number from cases it learned from, or cases it never saw? | every figure's own label | 0 |
| C4 | Can I send it: a report they can read without the app? | strip: *Open the report* | 1 |
| C5 | What did the AI propose, and did it help? | AI tab (stage 4) | 1 |
| C6 | What is the trade-off, and which point did we choose? | Trade-off tab (engine lane) | 1 |

C5 and C6 are answered by the two later designs; this stage is done when their tabs exist as places.

## 5. Approaches

Three ways to order the page were laid out; the owner chose B.

| | Approach | Gives | Gives up |
|---|---|---|---|
| A | One long page: answer, table, charts, set-up | nothing hidden; reads top to bottom | 500 combinations push everything else far down; undoes *one screen, one question* |
| **B** | **The answer on top, the rest in tabs** | every question is one or two clicks by construction; the table gets the full width; the two later designs get a tab each | a colleague sees one tab at a time (the report stays the thing to send) |
| C | Two pages: progress while running, results when finished | each tuned to its moment | the page changes shape when the run ends; the table is built twice |

## 6. The design

### 6.0 The design pack

The approved pictures are a Claude Design canvas, *evolvekit study page v2*,
<https://claude.ai/artifact/THREb95WjorwRdpPPrSFPX> (private to the owner). Its source is in the
repository at `docs/superpowers/design/2026-11-29-v2-study-page-canvas/`: `canvas.json` (the
artboards' names and sizes) and one `*.dc.html` per artboard, plain HTML and CSS in the app's own
tokens. **The canvas decides how things look; this document decides what they say and where their
numbers come from.** Where they disagree, this document wins and the build log notes it.

| Artboard | File |
|---|---|
| 1 Running: Overview, light | `Main.dc.html` |
| 2 Running: Overview, dark | `running-dark.dc.html` |
| 3 Running: Overview, phone 390, dark | `running-phone-dark.dc.html` |
| 4 Quiet states of the strip | `quiet-states.dc.html` |
| 5 Finished, use it: Overview, light | `finished-use-light.dc.html` |
| 6 Finished, use it: Overview, phone 390, light | `finished-use-phone-light.dc.html` |
| 7 Finished, keep: strip and top of Overview, dark | `finished-keep-dark.dc.html` |
| 8 Combinations: the table, 6 settings, light | `combos-6-light.dc.html` |
| 9 Combinations: 20 settings, 500 combinations, dark | `combos-20x500-dark.dc.html` |
| 10 Combinations on a phone 390, light | `combos-phone-light.dc.html` |
| 11 One combination and two side by side | `one-and-two.dc.html` |
| 12 The run tab | `run-tab.dc.html` |
| 13 Reserved places: Trade-off and AI | `reserved.dc.html` |

The study on the canvas is made up (*Delivery tours, spring cases*). Its numbers are examples, not
test data, and two of them disagree between artboards (the failed and left-out counts on the run tab
and in the table); the build's own fixture decides.

### 6.1 The page's order

```
header        Study · dates · name · settings, cases, held back, goal · Past runs · Set up
notices       as today (rehearsal clock, campaign, busy computer, plan notes, older run)
strip         what is happening now  |  the verdict           always visible
tabs          Overview | Combinations n | Settings n | Cases n | The run | Trade-off | AI
tab body
```

- The strip is the same element in every tab. On Overview it is full; on the other tabs it is the
  compact strip: the state word, the same headline, one button (*Stop*, or *Save settings file*).
- **Running, top of Overview:** *Best so far, over time* (left, wide), then *Right now*, *Runs that
  failed*, and with AI help *AI so far* (right).
- **Finished, top of Overview:** *What changes* beside *Held-back cases*; then *Every measure*; then
  *How the search got there* (the same chart, complete) with *Best found*; then *What next*.
- Trade-off shows only when the study has two or more goals; AI only when the study uses AI help.
  Neither tab is drawn for a study that needs neither.
- The tab is in the address (`view=`), as today. `view=tries` opens Overview.

### 6.2 The strip while a run is live

Four readouts over one run timeline (artboards 1 to 3):

| Readout | Says | Example |
|---|---|---|
| Now | the round, of how many, and the runs done of this round | *Round 6 of 14 · 58 of 144 runs done* |
| Left | the time left, with the time used and that the final check is counted | *10 h 40 min · 7 h 10 min used · check included* |
| Ends | the expected end with its day, and how sure | *Tue 13:50 · give or take 50 min* |
| Best so far | the figure, its measure and direction, on which cases, and always *Not checked yet* | *3.8 % lower tour length, on cases it learned from* |

- The state word (*Searching*, *Final check*, *Starting*, *Queued*, *Writing changes: 7 of 12*) and
  the life line (*last run done 40 s ago*) sit above the readouts. The progress line never gives way
  to *Found … ago*; that is now part of *Best so far* (*flat since round 4 (1 h 12 min)*).
- **The run timeline:** one segment per round, to scale in time; done rounds filled, the current
  round filled as its runs finish, planned rounds dashed; the final check last; a line at *now*; the
  end drawn as a band as wide as *give or take*. The best-so-far line rides above the segments.
- **How sure the end is.** Before the second round has finished there is no band and the readout says
  *about Tue 13:50*. After it, the band is `eta.spread_s` (section 9). The (i) says what the time is
  based on (`eta.basis`, in words) and that a search which settles ends sooner.
- During the final check, *Now* says the check's own progress (*Final check · 18 of 30 runs*), and
  there is no verdict and no *use it*: the strip says *No answer yet*, as today.
- Queued, starting, stopping, stopped by you, stopped by an error: the strips of today, in the new
  element. An error is shown whole, wrapped, never cut.

**When nothing has moved** (artboard 4). Three states of the same strip, chosen by one documented
key, `life.note` (section 9); the page adds no rule of its own.

| `life.note` | Strip | Says | Offers |
|---|---|---|---|
| `quiet` | calm, as running | *Searching · quiet, and that is fine* · *Quiet for 6 min* · *Longest run 4:50 of 5:00* | Stop |
| `silent` | warning tint; the timeline frozen at the last report, the gap hatched | *No sign of life · last report 02:56* · *It may be stuck in round 6* · *Ends: not known* · *Kept so far: 5 rounds* | *Stop it and continue where it stopped*, *Keep waiting* |
| `gone` | critical tint; a cut mark in the round it ended in | *Stopped without finishing · Tue 02:56* · *The search is no longer running* · *Nothing lost: 5 rounds kept* | *Continue where it stopped*, *Run the final check now* |

*Keep waiting* dismisses nothing on the server: it folds the warning to one line until the state
changes. *gone* is today's *stopped by an error* strip for a run whose process died, with its words
made plain; *It failed* with a message keeps its own strip.

### 6.3 The strip when the run has an answer

As today, in the new element (artboards 5 to 7): the state word and the held-back cases; the
verdict's `line` as the headline and `advice` under it, word for word; `why_keep` and
`against_defaults` where the verdict has them; the buttons; *The rule* with its (i); the 90 % range
as a band through *today* with both ends printed as figures; *How it ran* as the finished timeline with one line of facts.

- **Use it:** the strip turns orange, only then.
- **Keep:** a new two-row picture answers F13: *Cases it learned from 3.8 %* over *Held-back cases
  1.2 %*, headed *Why keep, when the search showed 3.8 %?*, the sentence behind its (i). The sentence
  is the verdict's (`why_not_search`, section 9); it is shown only when the verdict has it.
- Every other decision (worse, one held-back case, nothing beat the starting point, the search did
  not run, a stopped check, per kind of case, a bake-off) keeps today's words and buttons.
- **Compact strip, phone.** On a phone, tabs other than Overview show the decision and the verdict's
  own two figures (*3.1 % lower · about 97 %*) with a link *The answer* that opens Overview. This is
  the one place the line is not shown whole; the figures are the verdict's `mean_pct` and
  `chance_words`, never composed into a sentence. (My call; the owner saw it on artboard 10.)

### 6.4 Overview

**The chart** (*Best so far, over time* while running; *How the search got there* when finished) is
one component:

- x: time since the start, with the rounds as bands; y: percent change against the starting point on
  the cases it learned from, the goal's direction named in the axis title.
- Filled dots: full looks on every study case. Hollow dots: quick looks. Rings: running. A cross: did
  not finish. The orange step line: the best so far, on full looks only.
- Running: a *now* edge, the time to come hatched, the final check's place marked.
- Finished: the checked combination marked with its number; a dashed band *within 1.0 % of the best*
  with its count, which is the link *See them* to Combinations (absent when the verdict has no
  `near`; the table sorted by the goal then answers W2); a final-check column at the right with the held-back estimate and its 90 % range,
  so the step from the learned figure to the checked one is seen.
- A dot's card, click and keyboard behaviour are today's. A click also selects that combination's
  row in Combinations.
- Under it: *Why is a higher dot not the best?* with an (i): quick looks are on a few cases; only a
  full look can become the best so far.

**Running, the right column.** *Right now*: the runs in flight, each *combination · case · minutes
of the time limit*, and how many run at a time. *Runs that failed*: the count of all runs so far,
by reason in plain words, *Which* opens Combinations with the Failed chip on. *AI so far*: money or
requests, tokens, requests, one link to the AI tab.

**Finished.**

- *What changes*: each changed setting as *today → new*, drawn on the range that was tried (a choice
  as its options); the unchanged ones named in one line; *All settings of 87* opens the drawer. On
  keep it is headed *Settings found, not recommended*, as the report says.
- *Held-back cases*: one row per case, a bar from *today*, the count line (*4 of 5 better, 1 worse*),
  the overall figure marked.
- *Every measure, on the held-back cases*: today → new, a bar where right is better, the goal first.
  A measure that moved against its own direction is flagged; with two or more goals the flag is the
  link *See the trade-off*.
- *Best found*: *Round 9 of 14. The last 5 rounds found nothing better.*
- *What next*: today's buttons (*Continue for …*, *Start a new study from this*, *Compare with…*,
  *Compare branches* on a code study), with today's rules for when each is offered.

### 6.5 Combinations: the one table

One row per combination of the run on screen (artboards 8 to 10).

**Columns**, in this order; the first three stay in place when the table scrolls sideways:

| Group | Column | Shows |
|---|---|---|
| (frozen) | Pick | a tick box, at most two ticked |
| (frozen) | No. | the combination's number; opens the drawer |
| (frozen) | State | a glyph and a word (below) |
| | Why it stopped | one plain sentence, empty for a full look |
| Measures · on the cases it learned from | the goal | a small bar around *today* and the figure (*3.8 % lower*); a quick look's bar is hollow |
| | every other measure | its value; the starting point's value under the column head |
| Settings · tinted differs from today | one per tuned setting, in the harness's order | the value; tinted and underlined when it differs from today's; today's value under the column head |
| | Round | the round it was tried in |

**States.** One word each, from the document's `state`:

| `state` | Word | Meaning |
|---|---|---|
| `running` | Running | being tried now |
| `full` | Full look | finished on every study case |
| `quick` | Quick look only | stopped after a few cases |
| `failed` | Failed | at least one run did not finish |
| `out` | Left out | broke a rule, or the same values as another |

The row of the best so far carries *Best so far* while the run is live; after the final check the
checked combination carries the decision (*Final check: use it*, *Final check: keep*) and no other
row carries a judgement. On a bake-off run there is no Combinations tab (it has no search).

**Above the table.** Chips with counts: *All*, *Full look*, *Quick look only*, *Failed*, *Left out*
(and *Running* while live). *Filter*: one condition on one column (a setting or a measure: above,
below, equal to, one of), several joined by *and*. *Columns · 9 of 22*: a chooser in the harness's
order, measures and settings, with *Only settings changed on this page*. *Only changes*: cells equal
to today's value show a middle dot. *Save as .csv*. When two are ticked, a bar: *2 picked: 87 and 19
· Clear · Compare the two*.

*Find a number*: a small box that takes a combination's number and opens its drawer, whatever the
page, sort or filter; this is how *combination 14* is reached among 500. The Failed and Left out
chips open a second row of chips, one per reason (`why_kind`) with its count; *The run* links to
the table with one of them on (`state=` and `why=` in the address).

**Opening a row.** A click anywhere on a row except its tick box opens the drawer; the number is
the row's link for the keyboard.

**Sorting.** A click on a column head sorts by it, a second click reverses. It opens sorted by the
goal, best first, failed and left-out rows last.

**20 settings and 500 combinations** (artboard 9):

- The frozen block has a shadow at its edge; a line under the table says how many settings are to
  the right (*13 more settings*).
- 25 rows a page, *Previous* and *Next*, *1 to 25 of 500*. Sorting and filtering apply to all rows,
  not to the page.
- The whole document is fetched once per poll; rows are drawn for the page shown only. The build
  measures the document's size and the draw time at 500 × 20 and writes both into the build log;
  the target is a table that responds to a sort within 100 ms on the owner's laptop.
- While a run is live the table follows it without losing the sort, the filter, the page, the ticks
  or the scroll position.

**On a phone** (artboard 10): cards, not a squeezed table. Each card: number, state, the goal's
figure, one line *Round · other measures*, and only the settings that differ, as *today → value*
chips; a failed or left-out card has its reason in a box. *Sort* and *Filter* are two controls above
the cards; ticked cards stay on top and a tray at the bottom offers *Compare the two*.

**The file.** `combinations.csv`: one row per combination, the starting point first. Columns:
`number, state, why, round, came_from`, then one per measure (`<name> (<unit>)`, the value on the
cases it learned from), `change_pct` of the goal, then one per setting, by name. UTF-8 with a byte
order mark and a comma, so Excel opens it with a double-click; numbers with a point and no thousands
mark. It holds every row whatever the filter shows, and says so in the tooltip.

### 6.6 One combination, and two side by side

A row opens the **drawer** (full screen on a phone; artboard 11): the number and round; the state as
a headline with the reason in one or two sentences; *Came from combination 87*; *Case by case* as one
cell per study case in the cases' own order (lower, higher, did not finish), with *Show the 12
cases* for the table of today; *What it changed* as *today → this one* on the range tried, the
unchanged named in one line; for a failed run *What the failed runs printed* (today's output, how it
was started); *Compare with another*, *Save its settings file*. In a code study *What it changed* is
the diff, as today.

**Side by side:** two combinations and today. *They differ in 3 of the 6 settings.* For each measure
and each setting that differs, the three values as markers on one axis (a choice as its options);
*3 settings are the same in both · Show them*; *Case by case, both* as two rows of cells; *Compare
with today instead* swaps the second for the starting point. It is a drawer over the table; closing
it returns to the table as it was.

### 6.7 Settings and Cases

Both tabs keep today's views (one panel per tuned setting; a row per case with a dot per try and
the group badges). A combination selected in the chart, the table or either tab is the same
selection everywhere, as the chip does today.

### 6.8 The run

One tab for what today is spread over Details and Set up (artboard 12):

- **The set-up:** starting point, goal, rules, cases (to learn from, held back, *which*), time (per
  case, in total, runs per case), application and harness versions; *Settings tuned* with today's
  value on the range tried, *All 6 settings*; *Open Set up*.
- **How it ran:** the verdict's `how_it_ran` and `saved_line` when it has them, else *As planned*;
  rounds and combinations against the plan; the finished timeline with the final check's length;
  the final check in one line (*5 held-back cases, 6 runs each, read once*); `time_note`; a
  campaign's windows.
- **What went wrong:** one row per reason in plain words with its runs and combinations
  (`runs.reasons`), the reasons a combination was left out among them; each row opens Combinations
  with that reason's chip on. Today's *What to do about it* stays in the row.
- **What it cost:** time used of the time allowed; runs, of which failed; with AI help money or
  requests, and tokens.
- **Files:** the harness's exports, the report as a file, the study as a zip (today's download list).

### 6.9 Reserved places

- **Trade-off** (engine lane, `docs/superpowers/specs/2026-11-29-v2-tradeoffs-design.md` when it
  exists): the full width of its tab, under the same strip. It uses the same combination numbers as
  the table: a point picked there is a row here, and the other way round. The strip names a chosen
  point only after the final check has judged it. From Overview, *See the trade-off* on a measure
  that got worse. That design (pull request 91, branch `v2/1-tradeoffs`) allows up to three checked
  picks in one study: each checked pick's row in the table then carries its own decision, and the
  strip follows what that design says about which one it names.
- **AI** (stage 4): its own tab. This stage already gives it: *AI so far* on Overview while running,
  the totals in *What it cost*, and a column *Proposed by AI* in the table, off by default, present
  only when the document says who proposed a combination.

Until those designs land, a study that would show the tab shows it with one sentence
(*Designed next: the trade-off between your goals.*) and nothing else.

### 6.10 What is removed from today's page, and why

| Removed | Becomes | Why |
|---|---|---|
| The **Tries** tab | the chart on Overview | it was the page's main picture hidden behind the default tab's name; its job (best so far over time) is now the top of Overview |
| **Details** (the fold) | The run | a fold at the bottom of a long page is where F9 to F11 and W8 went unanswered |
| **Settings to use / to keep** as a section | *What changes* on Overview; the files in the strip and in The run | the answer to F5 belongs above the fold |
| The chosen-combination **chip** | the table's ticks and its picked bar; the drawer | one way to hold a combination, with its number in a row |
| *Found 1 min ago* as the strip's sentence | *Best so far · flat since round 4* | it replaced the progress line |
| *Click a dot to follow it* as the only way to one combination | the table row | a 7 px dot is not a way to find combination 14 |
| *Hardest case*, *What next*, notices, Past runs, the report | unchanged | not removed; listed so nobody removes them |

### 6.11 Phone width and dark theme

- Below 760 px: the readouts stack two by two; the timeline keeps its full width; the tabs scroll
  sideways and show no counts; cards in place of the table; drawers are full screen; tap targets
  are at least 44 px. Nothing scrolls sideways except the tabs and, on a desktop, the table.
- Dark is drawn for itself (artboards 2, 3, 7, 9), in today's tokens. No new colour token is added
  without a light and a dark value and an AA contrast check; the canvas uses only today's.
- Reduced motion: the timeline and the chart do not animate.
- Keyboard: every tab, row, column head, chip and chart dot is reachable and has a visible focus;
  the table is a real `<table>` with header cells; sorting is announced.

### 6.12 Words

Today's word list holds: study, case, held-back case, starting point, round, final check,
combination, measure; chances as percentages. New words, each with one meaning:

| Word | Means |
|---|---|
| full look | a combination tried on every study case |
| quick look | a combination tried on a few cases and then stopped |
| left out | not tried, or not counted, and why |
| give or take | the half-width of the range the end is expected in |
| quiet · no sign of life · gone | the three states of 6.2 |

Word budget, as in the last redesign: at most about 100 words on Overview before a click, tables and
axis labels apart; labels of up to 3 words; help behind an (i).

## 7. What must keep working

Everything today's page does that this document does not name stays reachable and says what it says
today. In particular: a run per kind of case (the group chips sit above the tabs and choose the
group every tab shows; *Per kind of case* sits at the top of Overview); a code study (*Code* in
place of *Settings*; *What changes* is the change against today's code; the table's setting columns
are replaced by *Change*: the lines added and removed); a bake-off's strip and *Compare branches*;
a campaign's lines and buttons; the rehearsal clock's notice; *An earlier run says use*; *Past runs*
and following a newer run; the tab title that says when a study is done.

The build draws these from the canvas's patterns; none of them has an artboard.

## 8. Rules for every number

1. Nothing says *use it* before the verdict does.
2. The page computes nothing about the study: no difference, share, sum, average or time. It
   chooses rows, orders them, and formats a number it was given (a count of seconds as *40 s ago*
   is formatting). Three counts are the page's own, because they describe what it is showing and
   not the study: the rows a filter leaves, the length of a list it shows (the tabs' counts), and,
   side by side, how many of the two rows' settings are unequal. Every other count comes from a key.
3. A new number is a new documented key: written in `docs/app.md` (the route), `docs/reference.md`
   (the status document) and `evolvekit/skills/shared/evolvekit.md` in the same pull request.
4. A sentence the page shows about the run (*why*, *how it ran*, a failure's reason) is written by
   the server, once, so the command line and the report can say the same.

## 9. Keys to document

Most of this exists in the status document and only needs a documented way to the page. *New* means
the number or sentence does not exist anywhere today.

**`GET …/status`** gains the keys below. Each is built at the server, in `jobs._status_at`, from the
status document (`status.py`) or, during the final check, from the check's own events; *Source* names
what exists today. The names here are the page's; the engine's names stay in the status document.

| Key | Holds | Source today |
|---|---|---|
| `rounds.current` | the round in progress | `health.generation.current` |
| `stage` | `{kind, runs_done, runs_planned, combinations, cases, typical_run_s, workers}`; `kind` is `round` or `check` | `health.stage` (`candidates`, `runs_*`, `workers`, `typical_run_s`); `cases` as `_status_at` derives it for today's sentence; during the check, the check's events as `tries._check` reads them |
| `life` | `{note, state, last_event_at, quiet_s, heartbeat_interval_s, typical_run_s, longest: {running_s, timeout_s}, over_limit_s}`; `note` is `ok`, `quiet`, `silent` or `gone` | `health.state`, `last_event_at`, `heartbeat_interval_s`; `longest` and `over_limit_s` are today locals of the stall rule and become keys of `health`; `note` and `quiet_s` are new; `typical_run_s` is the last stage's when none is open |
| `eta` | `{at, words, spread_s, basis, basis_words}`; `words` with the day (*Tue 13:50*) | `health.eta` (`at`, `basis`); before the first round has finished, the plan's end with `basis: "plan"`; `spread_s` and the words are new |
| `in_flight` | `[{combination, case, running_s, timeout_s}]` | `health.in_flight` (`candidate_id`, `instance`) |
| `runs` | `{total, finished, failed, reasons: [{kind, words, runs, combinations}]}` | `health.evaluations` (`done` counts finished runs, `failed` the others; `total` is new) and today's `failures` in words; `kind` and `combinations` are new |
| `timeline` | `[{round, start_s, end_s, state, runs_done, runs_planned}]`, then the final check's `{start_s, end_s, state}`; planned rounds carry the planned times | new shape, from `progress.generations` and `job.json`'s plan |
| `best.found` | `{elapsed_s, round, rounds_since, words}` (*flat since round 4 (1 h 12 min)*) | new, from `progress.series` |
| `kept` | `{rounds, combinations}` a stopped, silent or dead run keeps | new shape |
| `spent` | gains `tokens_in`, `tokens_out`, `requests` | `spend` (`tokens_in`, `tokens_out`, `calls`) and `usage.jsonl`; today's `spent` has money or requests only |

- **One end time.** `eta.at` is the page's only end time, and `time.left_s` is given from the same
  calculation, so *Left* and *Ends* cannot disagree. `time.finish_at` stays for older readers of the
  route and equals `eta.at`. With `basis: "plan"` the page says *about*; there is no band until
  `spread_s` is a number.
- **`life.note`.** `gone`: the status document's `health.state` is `crashed`, or `interrupted` while
  the job's own phase does not say a person stopped it (a run stopped by you keeps today's strip).
  `silent`: it is `stalled` (its own rule: the heartbeat older than the larger of 20 s and four
  intervals while the process lives, or a run more than 60 s past its limit). `quiet`: it is
  `running`, a typical run length is known, and nothing has finished for longer than twice that.
  Else `ok`. The rule lives in `status.py`, beside the stall rule, and nowhere else.
- **`eta.spread_s`.** The half-width of the range the end is expected in, from how much the measured
  rounds differed in length; `null` until two rounds have finished. The builder chooses the formula,
  records it as a decision, and checks it by replaying recorded runs: at every round boundary after
  the second, the true end lies inside `at ± spread_s` in at least 80 % of the boundaries over the
  replayed runs. If no formula reaches that, the band is widened until it does, and the log says so.

**`GET …/combinations?run=&group=`** (new; built beside `app/tries.py`, which keeps serving the
chart) and `download/combinations` (the same as `.csv`):

```
{run, live,
 measures: [{name, label, unit, direction, goal}],
 settings: [{name, label, type, today, low, high, choices}],     # the harness's order
 start:    {measures: {name: value}},                            # the starting point's row
 counts:   {all, running, full, quick, failed, out},
 rows: [{id, round, state, why, came_from, by,                    # by: "ai" | "search" | null
         why_kind, finished_s, best, checked,                     # checked: the final check's decision, on its row
         diff_stat,                                               # a code study only: {added, removed, files}
         change_pct, measures: {name: value}, settings: {name: value}, differs: [name],
         cases: {of, lower, higher, same, failed, by_case: [{case, outcome}]}}]}
```

`why` is one plain sentence from what exists today (`reject_reason`, the guardrail's text, the
failure reasons, the twin a combination repeated); `why_kind` is its kind (`time`, `error`, `rule`,
`twin`, `quick`), the same kinds as `runs.reasons`, so *The run* can open the table on one reason.

A row has exactly one `state`, so the counts add up to `all`. In this order: `running` while any of
its runs is going; `out` when it was not measured or does not count (it broke a rule, or repeats
another); `failed` when it has no result because runs did not finish (a run that failed and then
succeeded on a retry does not make a row failed); `quick` when it stopped after a quick look; else
`full`. Measures are on the cases the search learned
from. Every measure the study has is in `measures`. Today the store keeps each combination's
measures (`tries/{id}` returns its `kpis`) while `tries.py` digests only the goal; the document
reads them from the store. The engine lane's stage 1 (*every combination keeps every measure*)
fills what the store does not keep; until it lands such a cell is empty, never estimated, and the
table ships with what there is.

**The verdict document and `results`** gain:

| Key | Holds |
|---|---|
| `found` | `{round, of, rounds_since, line}`: *The best was found in round 9 of 14. The last 5 rounds found nothing better.* |
| `near` | `{count, within_pct, floor_pct, line}`: how many other full looks came within `within_pct` of the best on the cases it learned from; `within_pct` is how much one run of a combination varies, the goal measure's `cv` in the status document's `progress.noise`, in percent; `floor_pct` is where the band's lower edge is drawn; absent when the noise has no source |
| `held_back` | gains `better`, `worse`, `same`, `failed`: the counts of `by_case[].outcome` |
| `changed[]` | gains `low`, `high`, `choices`: the range the study declared for the setting |
| `why_not_search` | on a `keep` whose `learned_from.pct` is a gain: one sentence saying the search's figure is from the cases it learned from and the held-back figure is the answer; never on `use` |
| `kpis[].outcome` | per measure on the held-back cases: `better`, `worse`, `same` by the measure's own direction |
| `check` | `{elapsed_s, runs_per_case, reads, line}` of the final check; `line` is *5 held-back cases, 6 runs each, read once.* |
| `spent` | gains `tokens_in`, `tokens_out`, `requests` |

A key added to the verdict document does not change a key's meaning, so the schema stays 2; the
status document's schema stays as it is for the same reason. If the build finds it must change a
meaning, it bumps the schema and says so.

## 10. Constraints

- The app's rules stand: plain HTML, CSS and JavaScript with no build step; nothing from the
  internet; one function per component in `parts.js`; every value escaped; the page uses only the
  JSON API.
- `python tasks.py check` is the gate. New keys have tests at the server; the page's behaviour has
  the screenshot script's pictures (`docs/app/make_screenshots.py`) in light, dark and phone width.
- Polling stays as it is (2.5 s while live; `runs` at its own `poll_s`). `results` is fetched again
  whenever the phase or the round changes, so *The run* never shows a stale count.
- Test data is made up. No session asks for the owner's run folders, or for the name of a program,
  a customer or a setting.

## 11. Left to the builder

- The exact formula of `eta.spread_s`, within the check of section 9.
- Whether `combinations` is one route or the `tries` route grown; one document either way.
- The filter's control (a popover or a row of fields) and the columns chooser's details.
- The strips of the states the canvas does not draw (section 7), in the canvas's patterns.
- The order of work, as long as each pull request leaves the page whole.

## 12. Decisions made in the design session

| # | Decision | By |
|---|---|---|
| 1 | The 40 questions of section 4 are the acceptance test; *is the time left worth it* is out | owner's ticks; the cut is my proposal, not objected to |
| 2 | Layout B: the answer on top, the rest in tabs | owner |
| 3 | The canvas *evolvekit study page v2* is the look | owner (*canvas looks good*) |
| 4 | Tries stops being a tab; its chart is the top of Overview | mine, shown on the canvas |
| 5 | The phone's compact strip shows the verdict's two figures with a link, not the whole line | mine, shown on artboard 10 |
| 6 | W4 (compare two) counts its clicks from the Combinations tab | mine |
| 7 | The canvas source is committed as the design pack | mine |
| 8 | A fresh reader checked this document as a builder would; its questions were settled in the text: one end time, the check's own progress, one state per row, reasons as a filter, *Find a number*, the three counts the page may make, and the sources of section 9 named as they are in the code | mine |
| 9 | The README's offline demo fails as written on the four samples with `--hold-back 3` and 0.1 h; not this lane's to fix, reported to the owner | found |
