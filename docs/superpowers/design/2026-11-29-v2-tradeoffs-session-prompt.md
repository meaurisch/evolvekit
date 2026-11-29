# evolvekit v2, stage 1 (trade-offs): the session prompt

The design session of 2026-11-29 ended with an approved spec and no code. This prompt starts the
build. Paste everything below the line into a new Claude Code session opened in the worktree of
the branch `v2/1-tradeoffs` (`C:\Users\norri\studio\evolvekit\.claude\worktrees\v2-1-tradeoffs`).
Another session, the app lane, works in the main checkout and in the worktree `v2-3-study-page`:
never change files there.

What exists when you start:

| Thing | Where | State |
|---|---|---|
| The design | `docs/superpowers/specs/2026-11-29-v2-tradeoffs-design.md` | approved by the owner |
| The branch | `v2/1-tradeoffs`, from `master` at 47363a4 | spec and this prompt only |
| The spec's pull request | see `C:\projects\evolvekit\docs\_status.md` | open; the build continues on the same branch or stacks on it (Step 0) |

---

You are building stage 1 of evolvekit v2: studies whose goal is a trade-off between two or three
measures. It ends in pull requests you do not merge. You run autonomously. The owner has approved
the design and will not be in this session: do not ask them anything; take every decision from
the design, and where it is silent decide the way a careful colleague would, write the decision
down, and go on. Quality matters more than speed. Correctness of the statistics matters more than
anything: when a formula in the design and a test disagree, re-derive the formula before touching
the test, and measure by simulation before you assert a rate.

The owner's real run folders hold company secrets. Never ask for them; never name a real program,
customer or setting. All test data is made up.

## What to read first

1. `AGENTS.md`: the repository's rules.
2. `docs/superpowers/specs/2026-11-29-v2-tradeoffs-design.md`: the design, whole. Sections 5 to
   10 are what you build (T1 to T6); section 11 holds the decisions; 13 what is out of scope; 14
   what is left to you; 15 the testing standards; 16 "done when".
3. `docs/superpowers/design/2026-11-08-algorithms-session-prompt.md`: the first autonomous
   programme's prompt. **Its loop, its "Rules that are easy to forget on this machine" and its
   "When you are done" hold for you unchanged**, except where this prompt says otherwise.
4. `docs/superpowers/design/2026-11-09-algorithms-a2-a4-session-prompt.md`: "What A0 and A1
   changed that A2–A4 must respect" and "The loop (… with what the first session learned)".
5. `docs/superpowers/reviews/2026-11-08-algorithms-build-log.md`: the measured false-"use" rates
   and the decisions measurement forced (11 to 17). Keep its log format in a new file,
   `docs/superpowers/reviews/2026-11-29-v2-tradeoffs-build-log.md`.
6. `docs/reference.md`: "Goals in order of importance", "Gates", "After the run", the study keys
   table (`goal.levels`, `guardrails`); `docs/app.md` "The Study page".
7. The app lane's spec, if it is on `master` or on `v2/3-study-page` by then
   (`docs/superpowers/specs/2026-11-29-*study-page*`): where the trade-off sits on the page is
   agreed there. If it is not written yet, build the document and its API (design section 8.1)
   and a plain card that shows section 8.2's content, and say so in the pull request.

## Step 0: a clean start

- You are in the worktree, on `v2/1-tradeoffs`. `git status --porcelain` must be empty (if a
  tracked file shows modified, compare `git hash-object <file>` with `git rev-parse HEAD:<file>`
  first: `core.autocrlf=true` can flag a byte-identical file; refresh it with `git add <file>`
  only if the hashes are equal; otherwise stop and report).
- **Base.** If the spec's pull request is merged, branch `v2/1a-…` from `master`. Otherwise stay
  on `v2/1-tradeoffs` for the first project and stack the next ones on it. Write the choice and
  the hash into the build log.
- Git identity: `26815119+meaurisch@users.noreply.github.com` / `meaurisch`. `git config` inside
  a worktree writes the shared repository config: check the values, and if they differ pass them
  per command (`git -c user.name=… -c user.email=… commit`) instead of changing the config.
- `python tasks.py check` on the base must be green before you change anything (about 48 minutes;
  run it in the background with the main checkout's `.venv/Scripts/python.exe`; nothing else on
  the machine may run beside it, and the app lane's session may be running its own gate: if the
  gate fails only in timing-sensitive tests, run it once more before concluding anything). If it
  is red, stop and report.

## The projects, in order, one pull request each

| # | Branch | Design | What it delivers |
|---|---|---|---|
| 1 | `v2/1-tradeoffs` (or `v2/1a-keep`) | T2, section 12's area function | every harness measure kept per run; `evaluate/tradeoff.py` (gains, beats, curve, rank, area); `study rerank` |
| 2 | `v2/1b-search` | T1, T3 | `goal.measures`, `at_worst`, the rotating balance, `front`, promotion by the round's score, "settled" |
| 3 | `v2/1c-pick` | T5, T6 | picks and roles, `_analyse_measures`, the three-pick level, `pick: wait | bend | levels`, `goal.levels` folded |
| 4 | `v2/1d-view` | T4 | `tradeoff.json` served, the trade-off's content on the page, docs |

Project 1 is useful alone (a finished study can be re-ranked) and is what stage 2's benchmark
needs first.

## What Programme A fixed that this build must respect

These are binding. Each plan carries them into its Global Constraints or Decisions.

1. **The verdict is one function.** `confirm.verdict_summary` / `decide` / `decision_of` decide;
   every page, command and report renders from the comparison and verdict documents. Never
   compute a chance, an interval or a decision anywhere else. The design adds ways to reach a
   comparison (a per-measure analysis beside `_analyse_levels`, an allowance that shifts the
   effects handed to `verdict_summary`, a family of three picks), never a second rule.
2. **The rule**: the posterior is the reference prior, μ | d ~ t(n − 1, mean, sd/√n) over per-case
   log-ratio effects; "use" when the chance of a gain is at least 95 %, "worse" at 5 % or less,
   else "keep"; a candidate that failed more runs than the starting point is never "use"; Holm
   (one leg, p = 1 − chance, 0.05) wherever a choice is made among branches, candidates, kinds of
   case or levels. Chances are said as percentages, never as odds. Do not reintroduce a prior
   scale, a 90 % threshold or a 1 % margin leg.
3. **A comparison is read at most twice** (first read; if "keep" and runs can help, all extra
   runs at once and one more read; a third read is refused). Each pick is one comparison with
   its own two reads.
4. **False "use" under 10 %, measured through the real procedure.** Design section 9.5 names the
   simulation. In Programme A every statistician round found a test that simulated a simpler
   procedure than the product runs: simulate `_extend_check` itself, three picks chosen one after
   another, the starting point's runs shared, with both choosers the design names (one that
   reads only the search's results; one that sees everything the earlier checks wrote). The
   design's own sizing (section 9.5's table) lands at 8.7 to 8.9 % with a chooser that reads
   nothing: there is almost no room, so expect to use the fallbacks of section 9.5, in its
   order, and record each as a numbered decision.
5. **Programme A2's noise estimate** (`σ̂` per run, margins of `2·σ̂/√runs`) is what "better by
   more than noise" means; the design's `beats` and the round's score use it per measure. The
   hold-out veto, the near gate and behaviour twins keep their own rules.
6. **Status schema 2, verdict schema 2**, `comparison.json` with `prior: "reference"`, `looks`,
   `posterior`, `holm`, `limited_by`, `numbers_from`. A new key is documented in `docs/app.md`,
   `docs/reference.md` and `evolvekit/skills/shared/evolvekit.md` in the same pull request; a
   key that changes meaning bumps the schema.
7. **Older documents keep their answer**: a comparison written before this stage has no
   `measures` and no picks family, and is read by the rule it was decided by.
8. **Words for people**: study, case, held-back case, starting point, round, final check,
   measure, goal; the engine's key names only in `--json`.

## The loop

As the original prompt's, with what the earlier sessions learned:

- **Plan, then a builder check, then rulings.** One plan per project at
  `docs/superpowers/plans/2026-11-29-v2-1<letter>-<name>.md` with `superpowers:writing-plans`;
  the builder check (`builder-check-prompt.md` of `superpowers:brainstorming`) on the design's
  sections and the plan, asked to re-derive every formula (design 7.1, 9.2, 9.3) and to estimate
  any rate a test asserts. Record each ruling in the plan's "Decisions"; commit the plan.
- **Build with `superpowers:subagent-driven-development`**, one task at a time; the most capable
  model for the statistics and the search core (design sections 7 and 9); a fresh reviewer per
  task. The implementer and reviewer contracts are at
  `docs/superpowers/design/2026-11-09-algorithms-agent-contracts.md`. Reuse them.
- **Agents one or two at a time.** A finished subagent that still has background test runs is
  stopped before the next heavy step.
- **Statistician review** after projects 2 and 3: a fresh subagent given design sections 7 and 9,
  the plan's Decisions, the changed modules and their tests; asked where the decision, the
  sentence and the numbers can disagree, where a formula is misused, and to simulate the
  product's real procedure. Repeat until a round finds nothing Critical or Important; log every
  round.
- **Project 2's benchmark.** `python benchmarks/operator_mixes.py --seeds 5` before and after:
  a one-measure study must search exactly as before (the "mature" regime's mean true cost of the
  reported best must not rise); both tables in the build log and the pull request. On the toy
  trade-off problems of design section 15, report the share of the known area found per number
  of runs, for the rotating balance and for a weighted sum in its place. It takes long: run it
  in the background, never beside the gate.
- **Project 4's acceptance**: a fresh reader given only the page of a finished made-up
  two-measure study says what the curve is, which point they would pick and what the verdict on
  it means; logged as the intern log does.
- **The gate**: `python tasks.py check`, green, on each project's branch, with nothing else
  running on the machine. Paste the counts into the build log.
- **Pull requests**: push the branch, `gh pr create --base master` with the goal, the design
  sections built, the decisions, the gate counts, the benchmark tables, the statistician rounds,
  the plan's path, and the attribution line. Note that it is stacked on the previous one until
  that merges. Then bind it with the app's PR tools.

## What is not this session's

Stage 2 (the benchmark with seeds, random search, Optuna), stage 3 and 4 (the app lane), and
everything in the design's section 13. Do not start them and do not let them widen a task.

## When you are done

Run `python tasks.py check` once more on the last branch; write the final entry of the build log
(per project: pull request, PASS or what stopped it, gate count, benchmark tables, review
rounds); update `C:\projects\evolvekit\docs\_status.md` with where the lane is; say it in one
message, and stop. Do not merge anything.
