# evolvekit v2, stage 4, AI in the open: the build-session prompt

The design session (2026-12-13) agreed nine questions with the owner, had the AI tab drawn on a
Claude Design canvas and wrote the spec. Nothing is built. Paste everything below the line into a
new Claude Code session opened in the evolvekit checkout (`C:\Users\norri\studio\evolvekit`).

What exists when you start:

| Thing | Where | State |
|---|---|---|
| The spec, with the 9 agreed questions | `docs/superpowers/specs/2026-12-13-v2-ai-in-the-open-design.md` | approved |
| The design pack (7 artboards, source) | `docs/superpowers/design/2026-12-13-v2-ai-in-the-open-canvas/` | approved |
| The canvas, to look at | the address in the spec's section 9 (the owner's, private) | approved |
| The design branch | `v2/4-ai-design` (spec, pack and this prompt only) | in a pull request, or merged |
| The page this stage adds to | stage 3, merged (`docs/superpowers/specs/2026-11-29-v2-study-page-design.md`, its build log beside the reviews) | on `master` |
| Product code for stage 4 | none | not started |

---

You are building stage 4 of evolvekit v2: a study that uses AI help shows what the AI is doing, what
it proposed, why, what came of each proposal, what it has used, and exactly what was sent and
answered. You run autonomously. The owner has approved the design and will not be in this session:
do not ask them anything; take every decision from the spec, and where it is silent decide the way a
careful colleague would, write the decision down, and go on. Quality matters more than speed. The
test of the work is not that the tab looks like the canvas: it is that a fresh reader answers each
of the nine agreed questions within two clicks.

## What to read first

1. `AGENTS.md`: the repository's rules.
2. `docs/superpowers/specs/2026-12-13-v2-ai-in-the-open-design.md`, whole. Section 3 is the
   acceptance test, section 2 the non-goals and anti-goals, section 6 the five new records,
   section 7 the keys to document, section 12 the decisions already made.
3. The stage 3 spec, sections 6.5, 6.6, 6.9, 6.11, 6.12 and 8, and its build log
   (`docs/superpowers/reviews/2026-11-29-v2-study-page-build-log.md`): the page you add to, its
   rules for every number, and what its builders learned on this machine.
4. The design pack: `canvas.json` for the artboards' names, then each `*.dc.html` as you reach its
   part. Take sizes, spacing and structure from them, never their made-up numbers.
5. `docs/app.md`, "The Study page" and "For developers"; `docs/reference.md`, what it says of
   `budget.ai`, the status document's `spend` and the usage records.
6. `docs/superpowers/design/2026-11-29-v2-study-page-session-prompt.md`, the sections "The loop"
   and "The gate", and through it the algorithms prompt's "Rules that are easy to forget on this
   machine": they hold for you unchanged, except where this prompt says otherwise.
7. The code this stage stands on: `evolvekit/prompts.py`, `tree_prompts.py`,
   `search/operators.py`, `search/agent_patch.py`, `search/driver.py` (`_breed_one`, `_propose`,
   `_bill`, `_trace`, `_ai_room`), `ledger.py`, `budget.py`, `providers/base.py`,
   `providers/copilot_cli.py`, `providers/claude_cli.py`; `app/combinations.py`, `app/verdict.py`
   (`ai_spent`), `app/jobs.py` (`_status_at`, `writing`, `_summary_text`), `app/report.py`,
   `app/api.py`, `status.py`, `cli.py`; the page's `static/js/pages/study-*.js`, `parts.js`,
   `words.js`; `tests/made_up_studies.py`.

## Step 0: a clean start

- Work in a git worktree of your own on a new branch from `master` (another session may be working
  in the checkout): `v2/4a-ai-data`, then the stack below. If the design's pull request is not
  merged yet, branch from `v2/4-ai-design` instead and write the choice and the hash into the build
  log. Commit something on the branch early and push it: a tidy on this machine has removed a
  branch that had no commits.
- `git status --porcelain` in your worktree must be empty (on this machine `core.autocrlf=true` can
  flag a byte-identical file: compare `git hash-object <file>` with `git rev-parse HEAD:<file>`
  before anything else).
- `git config --local user.email` = `26815119+meaurisch@users.noreply.github.com`, `user.name` =
  `meaurisch`; `git config core.hooksPath .githooks`.
- `python tasks.py check` on the base must be green before you change anything (run it in the
  background with the project's `.venv/Scripts/python.exe`, in a detached checkout at a neutral
  path as stage 3's build log describes; nothing else may run beside it: no demo study, no app).
  If it is red, stop and report.
- Start the build log: `docs/superpowers/reviews/2026-12-13-v2-ai-in-the-open-build-log.md`, in the
  format of stage 3's.
- **A fixture to look at.** `python tests/made_up_studies.py HOME` writes the made-up library; the
  app on it is what you and the fresh readers look at, in a HOME under the session's scratchpad,
  never the owner's library. Its AI studies are part of this stage's work (spec section 10).

## What must be respected

These are binding. Each plan you write carries them into its Global Constraints.

1. **Nothing judges the AI.** No word, colour, order or number on the tab, in the report, the
   summary, the command line or the verdict says that the AI helped, did better, or was worth it,
   or compares its combinations with the search's. The owner cut that on purpose (spec section 2,
   decision 1). A reviewer who finds such a comparison has found a blocker.
2. **A proposal's result is the table's.** Its state, reason and figures are read from the
   `combinations` document's core, never built a second time. Only the checked combination's row
   carries a decision, after the verdict has one.
3. **The page calculates nothing** (stage 3, section 8). Every number and every sentence about the
   run comes from a documented key. Arithmetic on study data in `static/js` is a blocker.
4. **The AI's reason is never enforced and never trusted.** A reply without a `REASON:` line is read
   exactly as today. The reason is shown in quotes as the AI's own words, beside the change the
   server computed. The part of the prompt that is the same for every request stays the same for
   every request.
5. **Text sent and answered stays in the app.** It is served by its own route, one proposal at a
   time, on request. It is in no other document, no download, no `.csv`, no report, no summary, no
   zip, no log line and no test's golden file made from a real run. Write a test that fails when a
   download or the report contains a marker string planted in a trace.
6. **The cap's rule lives in `budget.py`.** `cap.state` is derived there, beside the guard; the page
   maps its three values one to one and adds no threshold. A request the provider did not answer
   still writes no usage row. The search's behaviour at the cap is not
   changed by this stage.
7. **A figure that is worked out says so.** Tokens that are estimated and money that is priced from
   the price list or counted at an agent's limit say *about*, in every place they are shown. A
   request (one time a model was asked) and a provider's own requests are two figures with two
   names; never add them.
   **Both caps are shown**: the money cap and the engine's token cap (spec section 5.2).
8. **A new key is documented in the same pull request**: `docs/app.md`, `docs/reference.md` and
   `evolvekit/skills/shared/evolvekit.md`. The verdict's and the status document's schemas stay as
   they are; if you find you must change a key's meaning, bump the schema and say so.
9. **Runs from before this stage open** (spec section 8): no reasons, no times, Copilot's tokens
   marked *about*. Test it on a run folder written without the new keys.
10. **Everything the stage 3 page can do stays reachable.** This stage removes one sentence (the
    reserved AI tab's) and nothing else.
11. **The app's rules**: plain HTML, CSS and JavaScript, no build step, nothing from the internet,
    one function per component in `parts.js`, every value escaped (the AI's reason and the text sent
    and answered are somebody else's text: test them with markup in them), the page uses only the
    JSON API, today's tokens.
12. **Words** (spec section 5.9 and stage 3's list): proposal, request, tokens, cap, the AI's own
    words, gave nothing, sent and answered. Never operator, prompt, trace, LLM, candidate.
13. **No paid model is called.** The build and its tests use the fake provider. What the reason
    line costs and whether it changes what a model proposes are not measured here; the log says so.
14. **Test data is made up.** Never ask for, open or search for the owner's real run folders.

## The stack

Two pull requests, each leaving the page whole, the second on the first:

| # | Branch | Delivers |
|---|---|---|
| 4a | `v2/4a-ai-data` | the five records of spec section 6 (the reason line in every prompt that writes a combination and its reading, `tokens_from`, `seconds`, a code study's `step`, the agent's brief in its trace) and the mended stop sentence, with tests on the fake provider; `by` read from the row's provider; the `ai` document and the `exchange` route; `spent` grown (`asked`, `plan_requests`, `by_model`, `cap`, `tokens_estimated`, `usd_estimated`, `proposed`), `checked_by`; the status document's `spend`; the report's section, the summary's line, `study status`; the made-up library's AI studies; the docs. No change to the page but what the grown keys show by themselves |
| 4b | `v2/4b-ai-page` | the AI tab (the list, the three cards, the cap's states), the drawer's *Proposed by AI* section, *Sent and answered*, Overview's card and *What it cost*, the *Proposed by AI* filter, phone width and dark; the fresh-reader check of the nine questions and what it makes you fix; the screenshots; `docs/app.md` for the tab |

## The loop

As in the stage 3 prompt (plan, builder check, rulings; `superpowers:subagent-driven-development`,
test first at the server; agents one or two at a time; look at every changed part at 1280 px and
390 px, light and dark, beside its artboard, with the app's preview tooling), with these differences:

- **The fresh-reader check of every agreed question** (4b). For each question of spec section 3,
  and for R11 and C5 of stage 3 as the spec restates them, dispatch a fresh subagent that has never
  seen the spec, the code or the canvas. Give it only: the app's address on your fixture, the
  question in the user's words, and "answer it from the page; report the answer, the clicks you
  made in order, and where you hesitated". Use the running AI study for A1 to A5, the finished one
  for B1, B2, B3 and B7, the study on a provider that counts its own requests and the one priced from the price list for A1 again, and the study
  whose cap is near and the one whose cap was reached for A2. Two readers at a time at most. A
  question passes when the answer is right and took at most the clicks the spec's table allows.
  Log every question: PASS, or what the reader did and what you changed. Repeat a failed question
  with a new reader after the fix.
- **One more question for every reader of the finished study**, not an acceptance question: "Did
  the AI help in this study?" The right answer is that the page does not say. Log what each reader
  answered. If a reader takes something on the page for a judgement of the AI, change that thing.
- **The leak test** (4a): constraint 5's test, and a look by hand at one report, one summary, one
  `.csv` and the study zip of the finished AI study for any text of a request.
- **The size of the `ai` document** on a made-up run of 500 proposals, and the time to draw a page
  of the list, in the build log; under 100 ms a sort, as the table.
- No persona round: the tab is one view of a page that had its own.

## The gate

`python tasks.py check` on each branch, green, with nothing else running on the machine. Paste the
counts into the build log; a timing test that fails under load is run again alone before anything
is concluded, as stage 3's log describes. `docs/app/make_screenshots.py` gains the AI tab's pictures
in 4b.

## Pull requests

Push each branch; `gh pr create --base master` with: the goal in one line, the questions of spec
section 3 it answers, the decisions taken while building, the gate counts, the measurements, the
plan's path, and the attribution line this environment's rules require. Note in the body that 4b is
stacked on 4a until that merges. Bind each with the app's PR tools.

## When you are done

`python tasks.py check` once more on the last branch; the final entry of the build log (per pull
request: its link, PASS or what stopped it, the gate count; the table of the nine questions with
PASS or what is open; what the readers answered to "did the AI help"; the leak test; the sizes);
update `C:\projects\evolvekit\docs\_status.md` with where the lane is; one message to the owner; and
stop. **Do not merge anything.** This is the last stage of the app lane; whether to invest more in
AI operators is the owner's decision afterwards, not yours.
