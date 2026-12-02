# Study page: the check (v2 stage 3, pull request 3d) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a fresh reader answers each of the 40 agreed questions within its clicks; the manual and its pictures show the page as it is.

**Architecture:** no new part of the page. Readers read it on made-up studies; what they miss is fixed where it stands; the manual's chapter is rewritten from the page; the screenshot script makes the pictures from the made-up library.

**Tech Stack:** as 3b and 3c.

**Spec:** [docs/superpowers/specs/2026-11-29-v2-study-page-design.md](../specs/2026-11-29-v2-study-page-design.md), section 4 (the questions, their places and clicks), 6.9, 6.12, 8.

## Global Constraints

- All constraints of plans 3b and 3c hold (nothing says *use it* or *better* as a judgement before the final check; the page calculates nothing; the verdict's `line` and `advice` word for word; word list; phone, dark, keyboard, reduced motion; every value escaped; only the JSON API; only today's tokens).
- The reserved tabs stay empty: their place and one sentence (*Designed next: …*).
- Test data is made up. Readers get only the app's address on the made-up library and the question in the user's words; never spec, code, canvas or documents.
- A fix that changes a sentence is made where the sentence is made (the server's, once), with its tests and documents.
- The README stays short; a command or key is documented in `docs/reference.md` / `docs/app.md`.
- Test first; `python tasks.py` is the only entry point; never `git stash`; commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A picture or a sentence of the manual that the page no longer shows (Tasks 2, 3).
2. A fix for one question that breaks another's answer (Task 1: every fixed question and its neighbours are asked again).
3. Words over the budget after a fix (Task 1: counted again at the end).
4. A screenshot script that needs a person's library (Task 3: it makes its own).
5. C5, C6: a tab that is drawn for a study that needs neither, or not drawn for one that does (Task 1).

---

### Task 1: The readers, and what they miss

Run by the controller; each fix is one dispatch.

- [ ] **Step 1: known points first** (from the first passes): *All settings of 98* → *All settings of combination 98*; a measure that moved against its direction says *worse* beside its figure (*1.5 % lower, worse*), after the check only; *10 of the combinations tried repeated one already tried* beside *13 combinations: the same values or result*: the second names both kinds in its words; *Close to it* → a label that says what it counts (*As good within one run's noise* is too long: *Close to it* stays, its line reads *9 others within 0.5 %, what one run varies*); *What next* on *use* leads with the hand-over (the strip's *Save settings file* first) so that F12 needs no guess.
- [ ] **Step 2: the readers.** Batches by moment, two readers at a time at most, each with `scratchpad/readers/common.md` and a fresh made-up library (slow children, `pace_s` 45): running (R1 to R11, with `ai-running` for R11 and `silent`, `gone`, `quiet` for R6), finished *use* (F1 to F12, W2, W8 to W10, C1 to C4), finished *keep* (F2, F13, F12), the table (W1, W4 to W7, W11, F11, W3) on *use* and `big`, levels and AI (C5, C6, F8). A question passes with the right answer within its clicks (spec section 4); a failed one is fixed and asked again of a new reader, with its neighbours. Every question gets its line in the build log: PASS, or what the reader did and what was changed.
- [ ] **Step 3: the persona round.** One planner who reads only the page (a finished *use* they did not run): what came out, is it safe to use, what would you tell your manager, what is missing; 8 of 10 with no blocker, logged.
- [ ] **Step 4: the word budget** counted again, running and finished, in the log.

### Task 2: The manual's chapter

**Files:** Modify `docs/app.md` (*The Study page* whole; *For developers* checked against the keys as built), `docs/reference.md` (what still names the old page), `evolvekit/skills/shared/evolvekit.md` (checked)

- [ ] **Step 1:** rewrite *The Study page* from the page: the strip live (readouts, the timeline, give or take, the three quiet states, queued, starting, stopping, stopped, failed), the strip with an answer (use, keep and why, worse, one case, the others in one line each), the tabs in order (Overview running and finished, Combinations with states, filter, columns, the file, one combination, two side by side, Settings, Cases, Code, The run, the reserved places), past runs and following a newer run, per kind of case, code studies, bake-offs, campaigns, the rehearsal clock; what the words mean (spec 6.12's table). Keep the rule's and the statistics' paragraphs of today word for word where the page still does what they say. Shorter than today's chapter if it can be.
- [ ] **Step 2:** every sentence checked against the page or its code by the implementer, with the list of checked claims in the report.
- [ ] **Step 3: commit** `The manual's Study page, as it is`.

### Task 3: The pictures

**Files:** Modify `docs/app/make_screenshots.py`; replace the Study page pictures under `docs/app/`; `docs/app.md`'s and the README's references

- [ ] **Step 1:** the script makes its own library (`tests/made_up_studies.py`, slow children) when no `--home` is given, and takes: Overview running (light, dark, phone dark), finished use (light, phone light), finished keep (dark), Combinations (light; 20 × 500 dark; phone light), one combination, two side by side, The run, the quiet states (silent, gone); the old `study-cases`, `study-settings`, `study-phone`, `running` shots are replaced or kept where a view still exists; names in a table at the top.
- [ ] **Step 2:** run it; look at every picture beside its artboard; old pictures of removed views are deleted; no dead link in the docs (a test that every picture the docs name exists and every picture under `docs/app/` is named).
- [ ] **Step 3: commit** `The Study page's pictures`.

## Decisions

1. Readers get the made-up library's studies: the same fixture as the tests, with live children for running; no person's data.

Rulings on the builder check (2026-11-30). Where one differs from a task's text above, the ruling wins.

2. 3d stands on the finished 3c branch; every fix is a decision in the build log; a departure from the spec's letter is allowed only where a reader failed without it, and says so.
3. **W9** is in the finished batch. `tests/made_up_studies.py` gives the study `keep` an earlier finished run that says *use* (so *Past runs (2)* and *An earlier run says use* show); Task 1 adds it first, with its test.
4. **C5, C6** pass when the tab stands on `ai-running` (AI) and `levels` (Trade-off), says its sentence, and stands on no study that needs neither (spec 6.1).
5. **Pictures nobody names** (`home-dark`, `home-phone-light`, `settings-light`, `study-cases-light`, `study-settings-dark`) are deleted and leave the script; every new picture is named by `docs/app.md`.
6. **The README** keeps its three places: finished *use* light and dark, and its phone dark; the manual shows the rest.
7. **The script's library** writes only the states its shots need: `use` for Set up, `use` and `keep` for Compare, Home over those and `running`; `pace_s` 45, 60 minutes, closed at the end, also when a shot fails. Its old flags stay (`--home`, `--study`, …) for a person's own library.
8. **Side by side** has no address and no picture: the script only loads addresses. One combination is `n=`.
9. **Words** are counted by the function in `tests/test_study_page.py` (tables, axis labels and closed notes apart); over the budget a sentence goes behind an (i).
10. *worse* beside a measure is the key `measures[].outcome` in words, so it can stand only after the check. *Close to it* reads `near.within_pct`, the key it has. F12 is 0 clicks.
11. **Persona:** ten fixed questions (what was studied; what came out; may we use it; how sure; how much at least; did anything get worse; what does it cost to trust it, the runs and hours; which settings change; what would you send your manager; what would you do next), answered from the page in one reading; a blocker is a wrong answer or none; 8 of 10 and no blocker.
12. The manual's checked claims: one line each with the file that shows it; *unchanged* where it stands as it was.
