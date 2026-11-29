# evolvekit v2, stage 3, the study page: the build-session prompt

The design session (2026-11-29) agreed the returning user's questions with the owner, chose the
layout, had the page drawn on a Claude Design canvas and wrote the spec. Nothing is built. Paste
everything below the line into a new Claude Code session opened in the evolvekit checkout
(`C:\Users\norri\studio\evolvekit`).

What exists when you start:

| Thing | Where | State |
|---|---|---|
| The spec, with the 40 agreed questions | `docs/superpowers/specs/2026-11-29-v2-study-page-design.md` | approved |
| The design pack (13 artboards, source) | `docs/superpowers/design/2026-11-29-v2-study-page-canvas/` | approved |
| The canvas, to look at | <https://claude.ai/artifact/THREb95WjorwRdpPPrSFPX> (the owner's, private) | approved |
| The design branch | `v2/3-study-page` (spec, pack and this prompt only) | in a pull request, or merged |
| Product code for stage 3 | none | not started |

---

You are building stage 3 of evolvekit v2: the Study page, rebuilt for a person who comes back to
their desk and finds a study running or finished. You run autonomously. The owner has approved the
design and will not be in this session: do not ask them anything; take every decision from the spec,
and where it is silent decide the way a careful colleague would, write the decision down, and go on.
Quality matters more than speed. The test of the work is not that the page looks like the canvas: it
is that a fresh reader answers each of the 40 agreed questions within two clicks.

## What to read first

1. `AGENTS.md`: the repository's rules.
2. `docs/superpowers/specs/2026-11-29-v2-study-page-design.md`, whole. Section 4 is the acceptance
   test, section 8 the rules for every number, section 9 the keys to document, section 12 the
   decisions already made.
3. The design pack: `canvas.json` for the artboards' names, then each `*.dc.html` as you reach its
   part. They are plain HTML and CSS in the app's own tokens: take sizes, spacing and structure
   from them, never their made-up numbers.
4. `docs/app.md`, "The Study page" and "For developers": the page as it is, and every route.
5. `docs/superpowers/design/2026-09-27-app-redesign-handoff.md`, "Design direction", "Words" and
   "Constraints": still binding.
6. `docs/superpowers/design/2026-11-08-algorithms-session-prompt.md`, the sections "The loop" and
   "Rules that are easy to forget on this machine": they hold for you unchanged, except where this
   prompt says otherwise.
7. The code the page stands on: `evolvekit/app/static/js/pages/study.js`, `parts.js`, `plots.js`,
   `words.js`, `css/tokens.css`, `css/app.css`; `evolvekit/app/jobs.py` (`_status_at`,
   `_results_at`), `app/tries.py`, `app/verdict.py`, `app/report.py`, `app/api.py`;
   `evolvekit/status.py`.

## Step 0: a clean start

- Work in a git worktree of your own on a new branch from `master` (another session may be working
  in the checkout): `v2/3a-study-page-data`, then the stack below. If the design's pull request is
  not merged yet, branch from `v2/3-study-page` instead and write the choice and the hash into the
  build log.
- `git status --porcelain` in your worktree must be empty (on this machine `core.autocrlf=true` can
  flag a byte-identical file: compare `git hash-object <file>` with `git rev-parse HEAD:<file>`
  before anything else).
- `git config --local user.email` = `26815119+meaurisch@users.noreply.github.com`, `user.name` =
  `meaurisch`; `git config core.hooksPath .githooks`.
- `python tasks.py check` on the base must be green before you change anything (run it in the
  background with the project's `.venv/Scripts/python.exe`; nothing else may run beside it: no demo
  study, no app). If it is red, stop and report.
- Start the build log: `docs/superpowers/reviews/2026-11-29-v2-study-page-build-log.md`, in the
  format of `2026-11-08-algorithms-build-log.md`.
- **A fixture to look at.** The README's offline demo fails as written on this machine (four
  samples, `--hold-back 3`, 0.1 h: *fewer than 3 rounds*). Do not fix the README here. For a study
  to look at, use two cases to learn from, two held back and 0.25 h, in a library of your own under
  the session's scratchpad, never the owner's library.

## What must be respected

These are binding. Each plan you write carries them into its Global Constraints.

1. **Nothing says *use it* before the final check does.** While a run is live the best so far
   always carries *Not checked yet* and *on the cases it learned from*. Only the checked
   combination's row carries a decision, and only after the verdict has one.
2. **The page calculates nothing** (spec section 8). It chooses rows, orders them and formats a
   number it was given. Every number and every sentence about the run comes from a documented key.
   A reviewer who finds arithmetic on study data in `static/js` has found a blocker.
3. **The verdict is one function.** `build_verdict` and the comparison behind it decide; the strip
   shows `line` and `advice` word for word. The new verdict keys of spec section 9 (`found`, `near`,
   `why_not_search`, `kpis[].outcome`, `check`) are written there and nowhere else, and never change
   `decision`, `line` or `advice`. Legacy documents without them show the page without them.
4. **A new key is documented in the same pull request**: `docs/app.md`, `docs/reference.md` and
   `evolvekit/skills/shared/evolvekit.md`. A key that changes meaning bumps the schema; the spec
   expects none to.
5. **The stall rule lives in `status.py`.** `life.note` is derived there, beside today's rule; the
   page maps its four values one to one and adds no threshold.
6. **`eta.spread_s` is checked, not asserted** (spec section 9): replay recorded runs; the true end
   lies inside `at ± spread_s` at 80 % or more of the round boundaries after the second. Record the
   formula and the measured share as a numbered decision.
7. **Everything today's page can do stays reachable** (spec section 7): runs per kind of case, code
   studies, bake-offs, campaigns, the rehearsal clock, past runs, following a newer run. Before you
   remove anything, write the list of what today's page offers from `study.js` and `docs/app.md`
   into the plan, and tick it off at the end.
8. **The app's rules**: plain HTML, CSS and JavaScript, no build step, nothing from the internet,
   one function per component in `parts.js`, every value escaped, the page uses only the JSON API,
   today's tokens (a new token needs a light and a dark value and an AA contrast check).
9. **Words** (spec section 6.12): study, case, held-back case, starting point, round, final check,
   combination, measure; full look, quick look, left out; chances as percentages, never odds.
10. **The reserved tabs stay empty.** Trade-off and AI get their place and one sentence. Do not
    design them; the engine lane and stage 4 do. If
    `docs/superpowers/specs/2026-11-29-v2-tradeoffs-design.md` exists when you start, read it for
    what it needs from the page and change nothing of its content.
11. **Test data is made up.** Never ask for, open or search for the owner's real run folders.

## The stack

Four pull requests, each leaving the page whole, each on the one before:

| # | Branch | Delivers |
|---|---|---|
| 3a | `v2/3a-study-page-data` | every key of spec section 9 at the server, with tests and docs: `status` (`stage`, `life`, `eta`, `in_flight`, `runs`, `timeline`, `best.found`, `kept`, `spent`), the `combinations` document and its `.csv`, the verdict's new keys. No change to the page |
| 3b | `v2/3b-study-page-strip` | the strip and the run timeline in every state, the quiet states, the tabs' frame, Overview while running and finished, *The run*; Details, the Tries tab and *Settings to use* removed as the spec says |
| 3c | `v2/3c-study-page-table` | Combinations: the table, chips, filter, columns, *Only changes*, paging, the phone's cards, the drawer, side by side, *Save as .csv*; the 20 × 500 measurement |
| 3d | `v2/3d-study-page-check` | the fresh-reader check of all 40 questions and what it makes you fix; the screenshots; `docs/app.md` rewritten for the new page; the reserved tabs |

## The loop

As in the algorithms prompt, with these differences:

- **Plan, then a builder check, then rulings**, per pull request: `superpowers:writing-plans` into
  `docs/superpowers/plans/2026-11-29-v2-3<x>-<name>.md`; the brainstorming skill's
  `builder-check-prompt.md` on the spec's sections and the plan; every ruling recorded in the plan's
  "Decisions"; commit the plan.
- **Build with `superpowers:subagent-driven-development`**, test first for everything at the server.
  Agents one or two at a time; a subagent with background test runs is stopped before the next
  heavy step.
- **Look at it.** After every task that changes the page, run the app on your fixture and look at
  the changed part at 1280 px and 390 px, light and dark, beside its artboard. Use the app's
  preview tooling, not a server started from the shell. A picture that differs from the artboard in
  structure, order or a state is fixed or becomes a numbered decision with its reason.
- **The fresh-reader check of every agreed question** (3d, and a first pass at the end of 3b and 3c
  for the questions those parts answer). For each question of spec section 4, dispatch a fresh
  subagent that has never seen the spec, the code or the canvas. Give it only: the app's address on
  your fixture, the question in the user's words, and "answer it from the page; report the answer,
  the clicks you made in order, and where you hesitated". Use a running fixture for R1 to R11, a
  finished *use* and a finished *keep* for the rest, and a stalled and a dead run for R6 (stop the
  job's process to make them). Batch the questions by moment, two readers at a time at most. A
  question passes when the answer is right and took at most the clicks the spec's table allows.
  Log every question: PASS, or what the reader did and what you changed. Repeat a failed question
  with a new reader after the fix. C5 and C6 pass when their tab exists and says what will be there.
- **The 20 × 500 measurement** (3c): a made-up run of 500 combinations and 20 settings (generate
  the run's files with a script under `tests/` or the scratchpad, never a real search); the size of
  the `combinations` document and the time of a sort, in the build log; under 100 ms a sort.
- **The word budget** (3d): count the words Overview shows before a click, running and finished,
  tables and axis labels apart; at most about 100; the counts in the build log.
- **The intern review**: one persona round on the finished page as the app's earlier gates did (a
  planner who reads only the page), 8 of 10 with no blocker, logged.

## The gate

`python tasks.py check` on each branch, green, with nothing else running on the machine. Paste the
counts into the build log. `docs/app/make_screenshots.py` regenerates the Study page's pictures in
3d; the old pictures of the removed views go.

## Pull requests

Push each branch; `gh pr create --base master` with: the goal in one line, the questions of spec
section 4 it answers, the decisions taken while building, the gate counts, the measurements, the
plan's path, and the attribution line this environment's rules require. Note in the body that it is
stacked on the previous one until that merges. Bind it with the app's PR tools.

## When you are done

`python tasks.py check` once more on the last branch; the final entry of the build log (per pull
request: its link, PASS or what stopped it, the gate count; the table of the 40 questions with PASS
or what is open; the 20 × 500 numbers; the word counts; the persona round); update
`C:\projects\evolvekit\docs\_status.md` with where the lane is; one message to the owner; and stop.
**Do not merge anything.** Stage 4 (AI in the open) starts with its own short design session
afterwards; do not start it.
