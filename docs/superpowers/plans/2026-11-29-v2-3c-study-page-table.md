# Study page: Combinations (v2 stage 3, pull request 3c) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** one table of every combination: settings, every measure, state, why it stopped; sort, filter, columns, paging, two side by side, one combination in full, and the table as a file.

**Architecture:** the table's logic (filter, sort, page, columns) is pure functions over the served `combinations` document in `js/pages/study-table.js`; the markup is components in `parts.js`; the drawer and the side by side are `js/pages/study-drawer.js`. One selection (`S.st.picked`, at most two numbers) is shared by the table, the chart, Settings and Cases.

**Tech Stack:** HTML, CSS, JavaScript (ES2015), pytest with node; one small server change (a combination's own settings file).

**Spec:** [docs/superpowers/specs/2026-11-29-v2-study-page-design.md](../specs/2026-11-29-v2-study-page-design.md), sections 6.5, 6.6, 6.7, 6.9 (the AI column), 6.10 (the chip), 6.11, 8.

## Global Constraints

- Nothing says *use it*, or *better* as a judgement, before the final check has decided. After it, only the checked combination's row carries a decision (`checked`), and no other row any judgement. While live the best's row says *Best so far*.
- The page calculates nothing about the study. Three counts are its own: the rows a filter leaves, the length of a list it shows, and, side by side, how many of the two rows' settings are unequal. Every other number is a key (`counts`, `change_pct`, `measures`, `cases`…). Sorting, filtering and placing on an axis are the page's.
- Every sentence (`why`, the reasons) is the document's, word for word.
- `state` words: Running, Full look, Quick look only, Failed, Left out.
- The table follows a live run without losing the sort, the filter, the page, the ticks, the open drawer, the focus or the scroll position. A sort of 500 rows × 20 settings answers within 100 ms.
- It is a real `<table>` with header cells and `aria-sort`; sorting is announced; every column head, chip, row and box is reachable by keyboard with a visible focus. Below 760 px it is cards; drawers are full screen; tap targets 44 px; nothing scrolls sideways on a phone.
- Plain HTML, CSS, JavaScript; nothing from the internet; one function per component in `parts.js`; every value escaped; only today's colour tokens; the page uses only the JSON API. Sizes, spacing and structure from artboards 8 to 11 (`combos-6-light`, `combos-20x500-dark`, `combos-phone-light`, `one-and-two`), never their numbers.
- Words as in 3b's plan; chances as percentages. Never KPI, seed, generation, instance, config, baseline, candidate.
- Test first; `python tasks.py` is the only entry point; never `git stash`; commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Values that sort badly: missing ones (`null`, absent), numbers with strings in a choice, booleans, very small and very large numbers; missing is always last, whichever way (Task 1).
2. A poll while the reader types in a filter, has the columns open, or has ticked two: nothing is lost, nothing jumps (Task 2).
3. Names as long as a path, `<` and quotes in case names, settings and `why`; a setting called like a measure (Tasks 1, 2, 4).
4. A code study, a data-only study, a run with no rows, one row, a run per kind of case (the group's table), a bake-off (no tab) (Tasks 2, 4).
5. A number not in the run typed into *Find a number*; two ticks then a third; a ticked combination that leaves the filter (Tasks 2, 5).

---

### Task 1: The table's logic

**Files:** Create `evolvekit/app/static/js/pages/study-table.js` (pure part first), `tests/test_app_table.py`; Modify `app.html`

**Interfaces** (on `EK.study.table`, pure, no DOM):
- `columns(doc, opts) -> [{key, group: "fixed"|"measure"|"setting"|"round"|"by", name, label, today, unit, align, help}]` in the spec's order: Pick, No., State, Why it stopped, the goal, every other measure, the settings in the harness's order (a code study: one *Change* column instead), Round; *Proposed by AI* last, off by default, present only when some row's `by` is not null.
- `shownColumns(cols, choice)` with `choice` = names hidden plus `onlyChanged` (*Only settings changed on this page*: needs the page's rows).
- `rows(doc, state) -> [row]` filtered then sorted: `state = {chip, why, filters: [{column, op, value}], sort: {key, dir}}`; `op` is `above`, `below`, `is`, `one_of`. Default sort: the goal, best first (`change_pct` descending), `failed` and `out` last whatever the direction, missing last, ties by number.
- `page(rows, n, size=25) -> {rows, from, to, of, page, pages}`; `clamp` when a filter leaves fewer pages.
- `address(state)` / `fromAddress(query)`: `state=` (the chip), `why=` (the reason), `sort=`, `n=` (a combination's number to open).
- `differ(a, b, settings) -> [name]` for the side by side.

- [ ] **Step 1: failing tests** (node, on `tests/made_up_studies.py`'s `use`, `big`, `code`): the order of columns; the default sort; `failed`/`out` last both ways; missing last both ways; a number, a choice and an on/off setting sort and filter; filters joined by *and*; chips' rows equal the document's `counts`; a page beyond the end clamps; the address round-trips; `test_a_sort_of_500_by_20_takes_under_100_ms` (node's clock, the median of 20 sorts over every column, printed).
- [ ] **Step 2–4.** fail, implement, pass. **Step 5: commit** `The table's logic: columns, filter, sort, pages`.

### Task 2: The table on the page

**Files:** Modify `study-table.js`, `study.js` (the tab, the fetch with the other documents each poll, only while the tab or a drawer needs it or a live run's counts changed), `parts.js` (`EK.stateMark(state)`, `EK.goalBar(pct, o)`, `EK.comboTable(o)`, `EK.chips(list)`, `EK.filterRow(o)`, `EK.columnsPanel(o)`), `app.css`, `tests/test_app_page.py` (remove the route from `unused`)

- The tab *Combinations n* after Overview (not on a bake-off). Chips with the document's counts; *Failed* and *Left out* open a second row of chips, one per reason (`why_kind`, with the number of rows it leaves). *Find a number*. *+ Filter* (a popover: column, condition, value; the conditions in force shown as removable chips). *Columns · 9 of 22*. *Only changes* (a switch; equal cells show a middle dot). *Save as .csv* (a link to `download/combinations`; its tooltip: *Every combination, whatever the filter shows*).
- The table: frozen first three columns with a shadow at the edge, the group heads, today's values under the heads, tinted and underlined cells where they differ (`differs`), the goal's bar around *today* (hollow for a quick look), `why`, the state glyph and word or *Best so far* / *Final check: use it*. A line under it: *13 more settings* when columns are hidden to the right, *1 to 25 of 500 · sorted by tour length*, *Previous*, *Next*.
- A click on a row (not its tick box) opens the drawer; the number is its link. A click on a head sorts, a second reverses; `aria-live` says *Sorted by tour length, best first*.
- Two ticks at most (a third replaces the older one and a toast says so); the bar *2 picked: 87 and 19 · Clear · Compare the two*.
- Redraw per poll: only the rows of the page whose markup changed; scroll, focus, popovers and inputs untouched.
- The links that waited in 3b: *Which* (failed runs) → chip Failed; The run's rows → `state=`/`why=`; *See them* (near) → the table sorted by the goal, chip Full look; *All settings of 87* → its drawer.
- The chip of 3b (`EK.chosenChip`) goes: a click on a dot ticks and opens as today's card did (*Follow it* → *Pick it*), and the picked combination is marked in the chart, Settings and Cases.

- [ ] **Step 1: tests:** the words of every state; only the checked row carries a decision, over every decision; *Best so far* only while live; the second chips; the frozen head; `test_the_table_keeps_sort_filter_page_ticks_and_focus_through_a_poll` (node with a tiny DOM stub is not enough: assert the pure state survives a new document, and that `update` never replaces the controls' markup); a number not found says *No combination 900 in this run*.
- [ ] **Step 2–4.** fail, implement, pass. **Step 5: commit** `Combinations: one table, its chips, filters, columns and pages`.

### Task 3: Cards on a phone

**Files:** Modify `study-table.js`, `parts.js` (`EK.comboCard`), `app.css`; tests

Artboard 10: chips (*All, Full, Quick, Failed, Left out* with counts), *Sort* and *Filter* as two controls (a sheet each), *Only changes*; a card per combination (tick, number, state, the goal's bar and figure, *Round 9 · longest leg 39.9 km · …*, only the settings that differ as *today → value*, the reason in a box), ticked cards first under *Picked*, *Show 25 more*, the tray *2 picked · 87, 19 · Clear · Compare*.

- [ ] Tests, implement, commit `Combinations on a phone: cards and a tray`.

### Task 4: One combination

**Files:** Create `study-drawer.js`; Modify `parts.js` (`EK.caseCells`), `study-views.js` (the old drawer goes), `evolvekit/app/jobs.py` and `docs/app.md` (one combination's settings file), tests

- Server: `GET …/download/settings_json?combination=<id>` gives the file of that combination's values through the same harness export, named `<slug>-combination-<n>.json`; an unknown id or a combination without values is a 404 with a sentence; without the parameter nothing changes.
- The drawer (artboard 11, left): number and round; the state as a headline with `why` under it (for a full look the goal's change and *on the cases it learned from*, *not checked*, or the decision on the checked one); *Came from combination 87* (a link; *from today's settings* for a child of the starting point); *Proposed by AI* when `by` is `ai`; *Case by case* as one cell per study case in the document's order (lower, higher, same, did not finish, not run) with the counts, *Show the 12 cases* for today's table; *What it changed* (`EK.trackRow`; *As today: …*; a code study's diff as today); *What the failed runs printed* (today's output, how it was started) when it has failed runs; *Compare with another* (asks for a number), *Save its settings file* (not on a code study: its patch as today).

- [ ] Tests (server first): the file of one combination; the drawer's headline per state; the cells' counts are the document's; an id that left the run. Implement; commit `One combination: why, case by case, what it changed, its settings file`.

### Task 5: Two side by side

**Files:** Modify `study-drawer.js`, `parts.js` (`EK.pairRow`), `app.css`; tests

Artboard 11, right: *They differ in 3 of the 6 settings.* Each measure and each setting that differs: three markers on one axis (a choice as its options), the three values; *3 settings are the same in both · Show them*; *Case by case, both* as two rows of cells; *Compare with today instead* swaps the second for the starting point. A drawer over the table; closing it returns to the table as it was (Escape, Back, the cross). A code study shows the two diffs' stats and each *Show the change*.

- [ ] Tests, implement, commit `Two combinations side by side, and today`.

### Task 6: 20 × 500, and the look

- [ ] `tests/made_up_studies.py big`: the size of the `combinations` document, the time the server takes to build it cold and cached, the time of a sort and of a redraw in the browser (the pane's `performance.now()` around the sort handler, median of 10), written into the build log by the controller; under 100 ms per sort or the table's redraw is changed until it is.
- [ ] The controller looks at every state beside artboards 8 to 11 (1280 and 390 px, light and dark), and dispatches the differences as one fix. Commit `Combinations at 390 px, in the dark and at 500 rows`.

## Decisions

1. *Filter: a setting or measure* (artboard 8's search box) and *+ Filter* (artboard 9's button) are one control: the button with a popover whose first field finds a column (spec 11 leaves it to the builder).
2. *Show 25 more* (artboard 8) and *Previous / Next* (artboard 9) differ; the spec's text says pages, so pages on a desktop and *Show 25 more* on a phone.
3. *Why it stopped* is not frozen (the spec: the first three columns stay), though artboard 9 freezes five.

Rulings on the builder check (2026-11-30). Where one differs from a task's text above, the ruling wins.

4. **Values in words.** A data change shows `texts[name]`. Every other value goes through one page formatter with the server's `_describe_value` rule (on/off, thousands, six significant digits), used in the table, the cards, the drawer and the side by side, and pinned by a node test against the Python function. `EK.valueText` stays for the Settings panels.
5. **Reasons.** The second chips and `why=` in the address use `reasons[].key` and `label`; a row belongs to the chip of its `reason`. A reason with no `ids` is not a link. *Which* opens the chip Failed when `counts.failed` is above 0, else The run at *What went wrong*.
6. **Rows on fewer cases.** Their measures' cells are muted and hollow, with *today … on these 3 cases* (from `today`, `on`) in the tooltip; sorting and filtering are as ever. The side by side draws one today marker per side when the two are on different cases, with a line saying so.
7. **The drawer** is drawn from the row first; the detail (`tries/{id}`) fills in what it has, a failure of it is not an error toast. *Show the 12 cases* is the detail's `by_case`. A quick look's headline keeps *x % lower on the cases it ran, not checked*. The cells' colours follow the goal's direction; the words lower and higher always stand beside them. Values that were not kept (a repeat, a refused answer): the drawer says so; a missing value is blank, never a middle dot; a pair without values shows measures and cases only.
8. **One combination's file** is written to a temporary folder outside `runs/<id>/downloads/`, from the row's full `params`; a test proves `downloads/` is byte-equal afterwards. The button shows only when `settings_json` is among the run's downloads.
9. **Picks.** They start empty and are never set by the run's end; a group switch clears them; the starting point cannot be picked. The checked combination is marked by its own rule, and the family line follows it on *use*. Both picks are ringed in the chart, Settings and Cases. A click on a dot pins its card with *Pick it* / *Unpick* and *Details*, with the mouse too; a pick beyond two replaces the older one without a toast there. The picked bar shows from one pick, on Overview, Settings, Cases and Combinations; after the verdict the word (*final check: keep*) stands on the card.
10. **Address.** Every change is `replaceState` through one `S.address()` that keeps the other keys (`run`, `group`, `view`, `state`, `why`, `sort`, `n`); in-page links are acts with an `href` for copying. *Back* on a phone is the drawer's own button.
11. **Fetching.** The combinations document is fetched at load, at every poll while live, and once when the phase ends (spec 6.5); the tab's count is `counts.all`.
12. **Columns.** All are on by default; the button counts the ticked ones; the line under the table counts the setting columns past the right edge, updated on scroll. The order is the document's (the study's); no *harness order* caption.
13. **The goal as a filter** works on the percent in the direction's words (*at least 3 % lower*). Where `change_pct` is null but the goal has a value, the cell shows the value and the sort goes by it in the goal's direction.
14. **The end of a run** draws slot by slot: the table's controls, popovers, typed text, scroll, focus and an open drawer survive the moment the verdict lands.
15. **Phone.** *Find a number* and *Save as .csv* under the controls, the reason chips as on a desktop, sorted by the goal; no columns chooser.
16. ***Proposed by AI*** is offered when some row's `by` is `"ai"`.
17. The node tests use a hand-written code document where the made-up studies have none.
