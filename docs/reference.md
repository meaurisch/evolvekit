# evolvekit reference

The complete manual: every command, every `study.yaml` key, the engine's
configuration and what a run writes. For an overview, start with the
[README](../README.md); for the app, [docs/app.md](app.md).

## What & why

This repo is evolvekit: an LLM-driven evolutionary program-search loop with
staged evaluation, a lineage archive, and a hard cost budget. Its design
inverts the obvious way to use a strong model on a hard optimization problem —
one-shotting a whole design a handful of expensive times against a binary
feasibility signal, with no memory of what worked. evolvekit instead takes
hundreds of cheap steps against a dense, never-`None` score, inside an archive
that remembers who improved whom, under a USD cap that stops the run by
itself. The lineage is the same as FunSearch, MAP-Elites and ShinkaEvolve;
the additions are staged (cheap-to-expensive) evaluation, first-class cost
accounting, and a provider layer that runs equally on Azure OpenAI / AI
Foundry, OpenRouter, or a local Claude Code subscription.

## Quickstart

```
python tasks.py run
```

That runs the bin-packing example for six generations against the `fake`
provider — no network, no API keys, about ten seconds — and prints a
leaderboard, an economics table and a spend summary. The seed heuristic (best
fit) scores −5.871; the run improves twice, to −5.620 and then to −5.370,
spreads its candidates across four archive cells, and rejects ten of its
twenty: one no-op, four duplicates, two behavioural twins, one block that tried
to `import os` (stage 0, the only hard reject), one response that came back in
neither of the two formats it was asked for and one that gave back its parent
unchanged. One further child is flagged as a near-duplicate and evaluated
anyway, and two that finished are kept out of the ranking because their
hold-out score fell below the seed's. Along the way the breadth grows from
three children to four on the plateau and shrinks back to three once the search
starts climbing again.

```
python tasks.py test          # the offline tests except the slow ones
python tasks.py lint          # ruff, mistake-only rules (F, E9)
python tasks.py check         # lint, then every test; the CI gate
python tasks.py check fast    # lint and the tests `test` runs: one half of the gate
python tasks.py check fast1   # half the test files of fast, with lint (fast2: the other half; CI's Windows runner)
python tasks.py check slow    # the slow tests: the other half (CI runs both side by side)
python tasks.py stats         # the statistical simulations at full strength (weekly in CI)
python tasks.py dist          # Windows: the app's zip and pyvrp-1.0.0.zip beside it (packaging/README.md)
python tasks.py quality       # evolvekit's own code in numbers: complexity, speed, memory, search quality
python tasks.py quality-gate  # refuses this branch when one of those numbers is clearly worse than on origin/master
python tasks.py quality-report  # the weakest spots of evolvekit's own code, and each number now, a week ago and at the start

python -m evolvekit init my-problem/                     # scaffold a config
python -m evolvekit preflight --config examples/binpacking/evolvekit.yaml
python -m evolvekit run --config examples/binpacking/evolvekit.yaml
python -m evolvekit run --config examples/circlepacking/evolvekit.yaml \
    --run-dir runs/circles                               # the second example
python -m evolvekit status --run-dir runs/demo           # add --json for a script or an agent
python -m evolvekit dashboard --run-dir runs/demo        # the live dashboard, in a browser
python -m evolvekit leaderboard --run-dir runs/demo --html board.html
```

Run `preflight` before any run you are paying for. It puts the seed through
every stage, prints what each one costs and reports, and checks the timeouts
and the budget against those measurements — see
[Before you spend anything](#before-you-spend-anything-preflight).

A run directory holds `runs.jsonl` (one row per candidate, with lineage, cell
and novelty verdict), `reevaluations.jsonl` (with
[`search.reevaluate_best_every`](#stochastic-evaluators-seeds-n): one row per
extra run of the best, pooled into its row by every reader), `usage.jsonl` (one row per LLM call, with tokens and
USD), `archive.json` (the MAP-Elites grid: cells, elites, children counts and
lineage; of [a run that trades measures](#a-run-that-trades-measures) also
`balance_round`), `scratchpad.md` (the running notes), `.lock` (the owning pid) and
`traces/<candidate-id>.json` (the exact messages sent and the response
received; framework calls live under `traces/meta/`). Under `work/` are the
spliced candidates (`candidates/<id>.py`) and, per evaluator run, the KPI file
it wrote plus its **complete** stdout and stderr
(`stage_out/<id>.<stage>.json`, `.stdout.log`, `.stderr.log`) — the prompt only
ever sees the last 2,000 characters; the files are for whoever has to debug
the solver.

### What a run says while it runs

`runs.jsonl` gets a row when a generation's whole cascade has returned — with an
hour-long evaluator, one write every few hours. Two more files in the run
directory say what is happening in between, and they are what every view of a
live run is built from:

* **`events.jsonl`** — append-only, one JSON object per line, never rewritten.
  Every event has `seq` (1, 2, 3 … across the whole directory), `ts` (UTC,
  milliseconds), `session` (one id per process that ran against the directory),
  `pid` and `type`:

  | `type` | When | Carries |
  |---|---|---|
  | `run_started` | once per session, after resume | what the run *is*: objective and direction, the stages with their timeouts and seeds, the caps and stop rules, `first_generation`, `generations_planned`, `resumed`, the config path; of a run that trades measures, and of no other, `measures` (each `kpi`, `direction`, `positive`, `says`, `unit`, `at_worst`; the identity a resumed run is checked against has them without `says` and `unit`). A run directory describes itself; no config file is needed to read it. |
  | `generation_started` / `generation_finished` | around each generation, the seed's included | `children_planned` and `plateau` (whether the generation was planned on a plateau; a resumed run reads it back to space its big steps, and an event from before it was recorded falls back to replaying the stop policy); then `duration_s`, `children`, `rejected`, `best_id`, `best_fitness`, `spent_usd`, and the stop policy after the generation: `flat_generations` (generations without an improvement, what `status`'s `stop.patience` limit shows) and `stop_epsilon` (the epsilon in force); and what a study re-plans from: `round_best` (the best's fitness as the generation measured it, before a re-evaluation pooled it; `best_fitness` is after), `breed_s` (the wall seconds of writing the generation's children, 0 for the seed and for children adopted from `pending.json`), `adopted` (`true` when the generation's children were adopted from `pending.json`, written by an earlier session: `replan` leaves it out of the AI's seconds per child), `noise_sd` (the noise sd the stop policy judged it with), `tpe_ratio` (the largest log density ratio among the generation's TPE proposals, `null` without one; recorded, not read), `big_steps` (its children planned as big steps: what a settled search waits for under `stop.min_big_steps`) and `breadth_at_ceiling` (whether `adaptive_children` ended the generation at its `max`; `null` without it). An event from before these fields reads as a generation with no writing time and no noise, its best `best_fitness`. In [a run that trades measures](#a-run-that-trades-measures) `best_id`, `best_fitness`, `round_best` and `stop_epsilon` are `null`, and it has `balance_round`, `curve_changed` and `curve` |
  | `candidate_bred` | one per child | `operator`, `parent_id`, `attempts`, `ok`, and the `novelty` verdict and `reason` when it was refused |
  | `eval_started` / `eval_finished` | around every evaluator run — one pair per seed, hold-out runs included | `candidate_id`, `stage`, `seed`, `private`, `timeout_s` — and on a [per-instance stage](#one-run-per-instance-instances-workers-retries) `instance` and `attempt`; then `ok`, `duration_s`, `kpis`, `argv`, `host_busy` (how busy the whole machine was meanwhile), `cached`, and the log paths relative to the run directory. A failure adds `failure`, `stderr_tail` and `stdout_tail`. |
  | `stage_started` / `stage_finished` | around each command stage of a generation, hold-out pass included | the `candidates` entering it, `runs_per_candidate` and `workers`, and on a [racing](#one-run-per-instance-instances-workers-retries) stage `race_looks` (the compared-instance counts it reads at); then `failed`, `raced_out` (stopped for being behind, not failed) and `duration_s`. What turns a two-hour stage into "14 of 60 runs, about 50 minutes left". |
  | `raced_out` | when a race stops a candidate | `candidate_id`, `stage`, `private`, `reason` (the sentence, with its margin), `runs_done`, `looks` (the stage's look counts) and `margin_pct` (the margin it was stopped by, percent, to two places) |
  | `noise_checked` | once per run and per command stage with `{seed}`, after the seed has passed that stage and been [run again](#stochastic-evaluators-seeds-n) | `stage`, `instance` (the one the seed ran again on; `null` without instances), `repeatable`, `runs` (the seed's runs compared there) and `cv` (the objective's relative noise the search now reads; 0 on a repeatable stage at `seeds: 1`) |
  | `screening_changed` | when a stage with [`promote.adapt`](#how-it-works) changes after a round (*A screen that checks itself*) | `stage`, `k` (how many it promotes a round from now on), `off` (passed over for the rest of the run), `rho` (the rank correlation read; `null` when the cap alone switched it off before one could be read) and `n` (the candidates it was read over) |
  | `log` | every line the run printed | `message` — stdout is block-buffered when redirected and gone with its terminal; this is not |
  | `run_finished` / `run_interrupted` / `run_crashed` | how the session ended | `stop_reason` and the best candidate (`null`s in a run that trades measures); or the exception. A session with none of the three did not get the chance to write one. |

* **`heartbeat.json`** — rewritten every five seconds while the run is alive:
  `ts`, `pid`, `phase` (`starting`, `breeding`, `evaluating`, then `finished`,
  `interrupted` or `crashed`), `generation`, and the candidate and stage being
  evaluated. A beat older than a few intervals while its pid is alive means the
  process is suspended or the machine slept — which, on a wall-clock-limited
  evaluator, also means the evaluation in flight at the time cannot be trusted.

### Watching a run: `status` and `status --json`

```
python -m evolvekit status --run-dir runs/demo           # for a person
python -m evolvekit status --run-dir runs/demo --json    # for a script or an agent
```

Both print the same thing, because there is only one thing to print:
`evolvekit.status.build_status(run_dir)` reads the run directory and returns one
JSON document, and every view — the text, `--json`, the dashboard — renders it.
It reads only (a mistyped `--run-dir` is an error with exit code 1, and is not
created), needs no config file, and works on a run that is live, finished,
interrupted or dead.

| Section | Answers |
|---|---|
| `health` | `state`: `running`, `stalled` (alive, but the heartbeat went quiet or an evaluation is far past its timeout), `finished`, `interrupted`, `crashed` (a closing `run_crashed`, or a process that vanished without a word), `empty`, `missing`, `unknown` (a directory from before the event log). Then `detail` in a sentence, `stop_reason`, the generation of how many, evaluations `done` / `in_flight` / `failed` / `abandoned`, what is in flight and for how long against which timeout, the `stage` in progress (runs done of planned, candidates out, time left), `elapsed_s` across sessions, an `eta` of the search that names its own basis (`seconds`, `at`, and `spread_s`: by how many seconds the rounds still to come may make it wrong, either way, from how much the finished ones differed in length; `null` until two have finished; the length of one when the time budget ends the run), and how far along every stopping criterion is (`limits`). Also `evaluations.total` (finished plus failed runs; a retried run counts both, a run stopped with the study neither), `longest` (`running_s` and `timeout_s` of the run in flight with the largest share of its own limit, else the longest running; `null` when none is in flight), `over_limit_s` (seconds the worst run in flight is past its limit, `null` when none is; it can be above 0 while `note` is `ok`, for a run only a little past its limit), `over_limit_of_s` (the limit of that run, `null` with it), `quiet_s` (seconds since the live session last finished a run, or since its first event; `null` when the run is not live), `typical_run_s` (the open stage's typical run, else the last stage's that has one, else `null`) and `note`, one of four: `gone` (`crashed`, or `interrupted`, unless a person stopped it), `silent` (`stalled`: the heartbeat went quiet or a run is far past its limit), `quiet` (running, with a typical run length, and nothing finished for more than twice that), else `ok`; while the AI writes a round's changes with nothing in flight the note is `ok`, since nothing can finish. |
| `progress` | The baseline (the seed), the best, and the improvement **in percent of the baseline, in the objective's own units** — with `n`, `sd` and `sem` from the individual evaluator runs, and a `verdict`: `clear`, `worse`, `within noise`, or `unknown`. The verdict is a paired comparison over the runs both candidates made, averaged within each case (instance) first, and judged on the 95 % interval over those per-case mean gains — `clear` when it lies above zero, `worse` below, `within noise` when it includes zero (the search's own reading, not `confirm`'s rule, which is a chance of a gain) — with `ci95`, `mean_gain` and `n`, the number of cases — on a stage that runs once per instance `mean_gain` and `ci95` are in percent of the baseline (from log ratios, the same unit as `confirm`) and the spread is under `log` (`mean_gain`, `sd_gain`, `ci95` on the log scale), so no log spread sits beside a percent mean; `unknown` with fewer than two cases (one instance run on many seeds is one case). It says in words that those are the cases and seeds the search selected on. With [goals in order of importance](#goals-in-order-of-importance-evaluatescorelevels), `levels` gives every level's baseline, best, change and verdict, and names the level that decides. `noise` is the run's [noise estimate](#stochastic-evaluators-seeds-n) at the final `stage` (`work/noise.json`): `repeatable` (`null` until measured), `source` (`replicates`, `calibration`, `paired` or `none`: where `sd` came from), and per measure `sd` (the noise of one run, one side of a comparison, that the search reads), `sd_across` (the across-seed estimate, always), `cv` (relative), with `runs_per_candidate` (the stage's `seeds`); `source: none` with empty maps when nothing was measured. `tradeoff` is the curve of [a run that trades measures](#a-run-that-trades-measures), and what the other keys say there. |
| `best` | The best candidate's code, its unified diff against the seed, its lineage, its KPIs, `replicates` (how many final-stage runs its values are the mean of: the stage's `seeds`, plus one per [re-evaluation](#stochastic-evaluators-seeds-n); 0 for a row written before it), and each declared parameter's value beside its default. |
| `parameters` | For every name on the seed's `# PARAMS:` line: every value tried with its score, a ten-bin coverage of the declared range, and an importance — a pointer to where to look, labelled as such. The importance compares **siblings**, children of one parent in one round: each child's change of the value from its parent's (along the scale the search samples on; the change of slot for a bool or a two-way choice; a child that kept the parent's value counts as a change of 0) against the change of its ranking score from the parent's, with each sibling group's own mean taken out. `importance.value` is the absolute rank correlation of the two, `importance.sign` its direction; for a choice of more than two, the share of the score changes' rank variance within sibling groups that lies between the values taken (square root). `importance.n` counts the children compared: fully evaluated, with at least one sibling, and not drawn anew (`param_lhs`, `param_lhs_typed`, `param_tpe` and `param_cross` children are left out: their change from the parent would carry the parent's own level back in). Raw values cannot be read this way: children of one elite share its value and its quality from the other settings, so a parameter that does nothing went with the score in 40–63 % of lineage-shaped searches (60 % measured, 19 % for a bool). `importance.p` is its permutation p: the share of `importance.shuffles` (999) shuffles of the score changes **within each sibling group** (`random.Random(0)`) whose correlation is at least as strong, as (1 + count) / 1000; `null` under five children compared. Under the null in lineage-shaped searches (10 rounds of 8), p < 0.1 in about 10 % (11.1 % ± 1.0 for a number, 10.1 % ± 1.0 for a bool; 6.9–12.0 % across the statistician's shapes); every run uses the same fixed set of shuffles, so the rate is about 10 %, not at most 10 %. One edge reads higher: a bool in a space of two or three settings searched almost only by local steps can read p < 0.1 in up to about 20 %, because each child there moves one setting, so flipping the switch is compared with moving another setting. Its power is modest: a number whose range moves the score by ten noise sds reads p < 0.1 in 39 % ± 2 of such searches, because a local move covers a tenth of the range; a bool worth one noise sd in 55 % ± 2. |
| `instances` | When the evaluator reports a per-instance list KPI: baseline against best per instance, wins, losses and ties. |
| `failures` | Every failed evaluator run, newest first, with its stage, seed, hold-out flag, exit status, duration, **command line**, stderr tail and the path of the full log; plus responses that could not be applied and candidates the static stage refused. |
| `candidates`, `archive`, `spend`, `log_tail` | One light row per candidate (no code), the grid snapshot, USD / tokens / evaluator seconds, and the run's last console lines. |

`schema` is bumped when a key changes meaning or disappears; adding keys does not
bump it. It is 2 since `progress.improvement` lost `t` and its `n` came to
count cases rather than runs. The document never contains `NaN` or `Infinity`. A view that fails is
listed under `errors` and leaves the other sections intact.

#### A run that trades measures

With `evaluate.score.measures` every round is scored under a balance of its
own, so the scores of two rounds are numbers of two scales. A row of
`runs.jsonl` keeps the score of the round it was evaluated in, with
`balance_round`, that round, and `stage_measures`, its traded measures per
stage; the events carry no score at all (`best_id`, `best_fitness`,
`round_best`, `stop_epsilon`, and `run_finished`'s bests are `null`), and a
round's event says `balance_round`, `curve_changed` (whether the round added
to the trade-off beyond the noise) and `curve` (how many combinations are on
it; `null` while the starting point has no full data).
`work/balance.json` (`schema` 1) holds the `final` stage, the `measures` (`kpi`,
`direction` as `lower` or `higher`, `positive`), `starts`, the starting point's values per stage,
`rounds`, per round the `weights`, the `ranges` and the curve they were read
from (`front`), whether the round added to the curve (`changed`) and the curve a
later round must add to (`reference`), and the **`view`**: equal weights over
the ranges of the curve as of the last closed round, with that curve (`front`);
`null` until the starting point has finished the full cases.

Everything outside the search reads every row under the view, the one scale
all of them share: `status`, the dashboard, `leaderboard`, the economics
table, `export`, a study's status, results, verdict and tries. It is the order
of a list, not a recommendation. No reader compares a score as stored. A
combination the view gives no score has none: a failed one (its stored number
is of no scale), one whose measures have no gain at a stage, one that never
ran. `archive.json` is written with the scores of the round in
`balance_round`, where 0 is before round 1 or, when the run has ended, the
view; what shows it shows the cells' scores under the view.

In the status document of such a run, `progress.baseline` and `best` (the
first at equal weights, which a list is headed with), `series[].best_fitness`
and `improvement.score_abs` are scores under the view;
`improvement.pct`, `objective_abs` and `series[].improvement_pct` are `null`
and `improvement.verdict` is `none` (the goal is a trade-off); `instances` is
`available: false` with that reason, since per case it would say the same of
one combination on one measure; `objective` is the first measure and has
`tradeoff: true`, a key no other run has (the dashboard then calls what stands
first *First at equal weights*, offers no copy of it and shows no gain on the
first measure alone); the two scores
of a `screening` pair are both under the view; `generations[].improved` is
the round's `curve_changed`. And

```
progress.tradeoff: {available, why,
  measures: [{kpi, says, direction, unit, compared}],
  curve, ids, best: {kpi: {id, gain, gain_pct}},
  series: [{generation, curve, changed, best_gain_pct: {kpi: …}}],
  picks: {allowed, used: [{n, id, decision, comparison}]}}
```

* `available` is `false`, with a `why` and nothing else, in any other run,
  before the starting point has finished the full cases (or when the run ended
  before it had), when the starting point breaks a limit of the study, and while
  the balances are not on record or cannot be read;
* `measures`: `compared` is `log` (as a percentage; `unit` is then `%`) or
  `absolute` (as a difference in the measure's own `unit`, as
  `tradeoff.json`'s `goal.measures` words it; empty when the measure has none,
  and in a run started before the run's description carried it), fixed per
  measure by the starting point;
* `curve` and `ids`: the combinations on the curve, the starting point among
  them while it is. They are judged as the search and `tradeoff.json` judge
  them: full data (a twin that ran the final stage counts), no limit and no
  `at_worst` broken, beaten by no other beyond the noise (two sd, as estimated
  now, for every round of `series` alike);
* `best`: per measure the combination of the curve with the most gain on it
  against the starting point, `gain` in `unit`, `gain_pct` in percent
  (`null` at a starting value of 0), both positive when the goal's direction
  is served. It is picked as the largest of many noisy values and so lies
  high: 0.6 to 2.5 sd of one combination above the largest true value of those
  it was picked from. And noise keeps many on the curve: of 30 (100) that all
  equal the starting point, 15 (31) with two measures and 17 (38) with three,
  of 30 (100) spread over a curve of radius 8 sd and down to half of it 11 (21)
  and 16 (34); with a noise of 2 degrees of freedom up to 17 (43) and 18 (44)
  (measured in review on 1000 made-up pools each, standard error below 0.02 sd
  and 0.9 combinations, not re-run by a test);
* `series`: per round the size of the curve, `changed` (`curve_changed`;
  `null` while the round is not closed) and the best gains in percent, as of
  then;
* `picks`: every pick in the study's `picks.json` (two folders up from the
  run), whichever run it was of ([picks of a trade-off](#picks-of-a-trade-off));
  absent while it lists none, `null` when it cannot be read. The engine's
  document reads no held-back case, so it lists also the picks that spent none
  of the held-back cases the study holds now: how many count and how many are
  left is the verdict's `picks` (`used`, `left`), not `allowed` minus this list.

When `work/balance.json` is held open by another program for more than half a
second, what shows a run goes on without its scores and says so (`errors` has
the sentence, and so has `progress.tradeoff.why`; the app builds the document
again at the next look), and what acts on a score stops with a message. A
search that cannot write the file goes on and writes it with the next round. A
file that is lost or damaged leaves the scores unshown until the run is
resumed, which rebuilds it from the run's own record and says so in the log.

### The live dashboard

```
python -m evolvekit run --config ... --run-dir runs/x --dashboard    # while it runs
python -m evolvekit dashboard --run-dir runs/x                       # any run: live, finished, killed
python -m evolvekit dashboard --run-dir runs/x --export report.html  # one file, opens from disk
```

![The dashboard of a finished run](img/dashboard/finished-light.png)

`--dashboard` prints a localhost URL and serves the page for as long as the run
lives; `evolvekit dashboard` is a separate, read-only process that can be
pointed at any run directory at any time — including one whose run was killed
an hour ago, which is when you most want to look. Both draw exactly one thing:
the [status document](#watching-a-run-status-and-status---json), fetched from
`/api/status`. There is no second implementation, so the page and
`status --json` cannot disagree. From top to bottom it answers:

| | |
|---|---|
| **Is the run healthy?** | `RUNNING` / `STALLED` / `FINISHED` / `INTERRUPTED` / `CRASHED` with the reason in a sentence; generation *k of N*; evaluations done, in flight and failed; elapsed and remaining time; one cell per generation showing which ones moved the best and where evaluations failed; what is in flight against its timeout; every stopping criterion against its cap |
| **Is it improving?** | improvement over the baseline in percent of the baseline, with a verdict — *clear of the noise*, *within the noise*, or *noise unknown* — and its reasoning; best-so-far as a step line with a ± 1 standard-error band; every fully evaluated candidate with its seed-to-seed spread; failed and not-promoted candidates counted per generation but never plotted against a scale they were not measured on |
| **What is the best, and how does it differ from the default?** | each declared parameter beside its default, placed within its declared range; the unified diff against the seed; the code; *Copy parameters as JSON* |
| **Which parameters matter?** | importance (rank correlation with the score, with its sample size), and for the selected parameter every value tried against the objective plus a ten-cell strip of where in the range the search has and has not been |
| **Where does it win and lose?** | a bar per instance, better or worse than the baseline, with wins / losses / ties |
| **What went wrong?** | failures counted by reason, then one row each; one click opens the stage, seed, exit status, the **command line to reproduce it** (with a copy button), stderr and stdout tails, links to the full logs, and the configuration that was being evaluated |

Every candidate, every failure and every parameter's view has an address
(`#candidate=g003-c0012`, `#failure=0`, `#parameter=penalty`) that can be pasted
into a ticket. `?theme=dark` forces a theme.

It is built to stay out of the way. The server is `http.server` from the
standard library, bound to `127.0.0.1`, read-only, and can read nothing outside
the run directory — a requested path is judged as text before the filesystem
sees it, so a network path cannot make Windows connect anywhere. Bound to this
machine it answers only to `127.0.0.1`, `localhost` or `[::1]` in `Host` and
refuses cross-site requests, so another web page open in the same browser can
neither read the run nor make the server fetch anything. The page is **one HTML file with its styles and scripts
inline**: no build step, no package manager, no CDN, so it renders on a machine
that is offline. The document is rebuilt at most once a second and only while a
page is open (about 12 ms for a run of 80 candidates and 150 evaluations). On
the worst case for overhead — the five-second offline demo, polled every second
— a run went from 5.35 s to 5.85 s, nearly all of it server start-up; against
an evaluator that takes minutes it is not measurable. Candidate source and
stderr are untrusted text: they reach the page through `textContent` only, and
the exported file escapes every `<` in the data it embeds.

| Killed mid-generation | At phone width, dark |
|---|---|
| ![A run that was killed](img/dashboard/crashed-light.png) | ![Narrow, dark](img/dashboard/narrow-dark.png) |

### How it works

```
seed = the skeleton's EVOLVE-BLOCK
  │
  ├─ generation g       C children; C adapts on stagnation (optional)
  │    sample P parents from the archive's elites
  │                  weight = sigmoid(z(fitness)/τ) × 1/(1 + c)
  │                  τ = search.selection_temperature (default 1)
  │                  c = the parent's evaluated children, halved every generation
  │    draw 1 to `search.inspirations` (default 2) elites from *other* cells
  │                  weight = sigmoid(z(fitness)/τ), without the 1/(1 + c)
  │
  │    operators   diff (SEARCH/REPLACE) · rewrite · crossover → small model
  │                big_step, every K gens or on plateau        → strong model
  │                param_lhs, sweeps the block's # PARAMS      → no LLM call
  │
  ├─ novelty filter   AST-normalised hash, before any evaluation
  │                   = parent → no-op · = any archived block → duplicate
  │                   one re-prompt, then the child is written off
  │                   ≥ threshold similar → near: re-prompted once, then
  │                   evaluated anyway and flagged
  │
  ├─ stage 0  static   AST + import check      ms      the only hard reject
  ├─ stage 1  proxy    small instance subset   seconds top-k promote
  ├─ stage 2  full     everything + hold-out   longer  budget-metered
  │      after each command stage: hash the KPIs it reported
  │      = anything seen at that stage → behavioural duplicate, stop here
  │
  ├─ hold-out below the seed's → does not compete (holdout_veto)
  ├─ insert into the archive: one elite per cell, ranked by
  │     public − holdout_penalty × max(0, public − private)
  │     (holdout_penalty is 0 by default)
  │
  ├─ economics: cumulative USD, best, USD since the last improvement,
  │             USD per unit of gain over a sliding window
  │
  └─ stop on budget.max_usd / max_tokens / max_hours, stop.patience
     (flat: no gain > stop.epsilon), stop.target, stop.max_usd_since_improvement, stop.min_gain_per_usd,
     or a stop request
```

Every score is a finite float. A gate violation is a penalty term; a crash
below stage 0 is `evaluate.failure_score`; only stage 0 and the two novelty
filters reject outright. The structural filter's rejections cost no evaluator
time at all; the behavioural one costs exactly the stage that caught it.
There is one LLM call per child and one attempt at applying its response — the
single exception is the novelty re-prompt, bounded to one extra call, because
v1's nested 3×3 retry was the largest single multiplier on its token bill.

**Promotion past a cheaper stage.** A stage's `promote` rule takes
`top_k_per_generation: k`, `archive_percentile: p`, or both (a candidate needs
to pass one). `top_k_per_generation` promotes the generation's k best at that
stage and, when the stage's noise is known
([Stochastic evaluators](#stochastic-evaluators-seeds-n)), every candidate within a
**noise band** of the k-th score: twice one candidate's score noise at that
stage (`2 · score_sd`, a mean over the stage's `seeds`). The top k and the band
together are capped at `2k`, by score (ties by id). A candidate exactly as
good as the k-th falls below the band in about 8 % of rounds (another rate under
[a balanced score](#a-trade-off-evaluatescoremeasures)), whether the noise is
well measured or rests on the seed's three runs: the band's normal
quantile becomes Student's t at the estimate's degrees of freedom (on a
calibration's two, the band is 1.57 times as wide). With k = 2 of eight
candidates and the noise well measured, one truly one noise sd better than the
other seven is left out about 18 % of the time (about 41 % with the top k
alone). The behaviour-twin
rule compares a child only with earlier rounds
([The novelty filters](#the-novelty-filters--structural-near-and-behavioural)),
so it does not empty the band: a child just below the k-th of its own round is
not that candidate's twin. With no noise
estimate — a stage of one run that is never calibrated, as a study's screen —
the band is 0 and the rule is the top k exactly. `archive_percentile: p`
promotes every candidate whose score at that stage is at least the p-th
percentile of the competing archive members' **own scores at that stage**
(like with like: a proxy score against proxy scores, not against the final
fitness); members recorded without a score there are left out, and with none
the members' fitness is used, as before. Whatever this promotes is promoted
whatever the cap.

**A screen that checks itself: `promote.adapt`.** With
`promote: {top_k_per_generation: 2, adapt: true}` (a config error without
`top_k_per_generation`) on a command stage followed by another command stage,
the run checks after every round whether the cheaper stage still ranks
candidates as the next one does: the Spearman rank correlation ρ between the
two stages' scores, over every candidate that has both (the seed included, not
rejected, not failed), cumulative over the run. With fewer than 8 such
candidates, or no ρ (a side that does not vary), nothing changes. Otherwise:

- ρ < 0 at two checks running: the stage is **switched off** for the rest of
  the run — passed over, its candidates go straight to the next stage, with no
  score of their own at it;
- else ρ < 0.2: `k` grows by one (one more promoted a round), up to the
  round's children; when `k` would reach them — every child promoted, no screen
  left — the stage is switched off instead.

The run log says each change in a sentence (`screening promotes 3 a round from
now on: it agrees with the full stage only weakly (rho = 0.10 over 9
candidates)`, `screening off for the rest of the run: …`), and `events.jsonl`
has `screening_changed` with `stage`, `k`, `off`, `rho` and `n`. The state is
`work/screening.json`, one entry per adapting stage under `stages` (`k`,
`off`, `below_zero` — consecutive checks with ρ < 0 — and `history`, one entry
per check: `generation`, `n`, `rho`, `k`, `off`, `said`), saved after every
check; a resumed run keeps each stage's `k` and off, and a run from before the
file starts from the configured `k`. A run that died between a round's rows and
its check makes that check on resume, over the same candidates.
`promote.adapt` needs a later command stage to compare with: on the final
stage, or with `problem.tree.build` (candidates built one at a time), it is a
config error. ρ is over
promoted candidates only, the best by the screen, so the range is restricted
and ρ reads low: a screen whose scores correlate 0.8 with the next stage's
shows about 0.65. The thresholds allow for that: in a seeded simulation of ten
rounds of six children, an agreeing screen (0.8) is switched off in about 1 %
of runs, and one that does not predict the next stage at all grows `k` in about
91 %. A longer round after `k` grows shows in the next pace line, which is
re-planned from the measured round durations. A study's screen sets `adapt`.

**A finite score is not a comparable score.** A candidate *competes* — is
ranked, archived, sampled as a parent, reported as `best` — only when it got
through the final stage, hold-out included, without a failure. Four kinds of
candidate keep their finite score in `runs.jsonl` (`competes: false`) and are
never ranked: one whose evaluation failed or timed out, one that was not
promoted past a cheaper stage, one whose final stage was skipped by
`budget.max_full_evals_per_day`, and one whose hold-out run failed — a hold-out
run that does not report the measures the score is computed from fails too,
rather than borrowing them from the public run. The reason is arithmetic rather
than taste: a proxy score comes from a different input set, and the default
`failure_score: -1000` *outranks* every healthy candidate whose minimised cost
is above 1000. `run` and `status` report the count as `unfinished`; a number
that keeps climbing is an evaluator problem, not a search problem. A fifth kind
finished: with `evaluate.holdout_veto` on, a candidate whose hold-out score is
below the starting point's is kept out by the veto. It is counted apart, as
`kept out`.

### The archive

`search.archive.descriptors` is a list of axes, each naming a KPI the evaluator
already emits (`kpi:`) or one of `problem.parameters` (`param:`), a bin count,
and for a KPI either an explicit `range: [lo, hi]` or `range: auto` (bins drawn
from the values the run has seen):

```yaml
search:
  archive:
    top_k: 20
    descriptors:
      - kpi: complexity          # free: the static stage emits it
        bins: 4
        range: auto
      - kpi: mean_openness       # behaviour, from your evaluator
        bins: 4
        range: [0.0, 0.25]
```

*Bins.* An explicit `range` is cut into `bins` equal widths; a value outside it
lands in the end bin. A `range: auto` axis is cut at the **quantiles** of its
members' values (`statistics.quantiles(..., method="inclusive")`), so each bin
holds about as many members and one outlier cannot squash every other
candidate into the bottom bin. Each cut sits halfway between two neighbouring
distinct values, so tied values — a count such as `complexity` repeats a lot —
never put two distinct values in one bin while there are no more distinct
values than bins; with fewer distinct values than bins every one has a bin of
its own, and quantiles that tie are replaced by a cut through the fullest bin.
The cut points move only when the member count doubles — at 2, 4, 8, 16 …
members — and every member is then placed again (and when a re-evaluation
changes a member's value, the last cut is made again with it, as a resumed run
makes it); until a re-bin has seen two distinct values, everything is in bin 0.
`archive.json` lists each auto axis's cut points under `edges`, and a cell's
label gives its range. A parameter axis's label is in the parameter's own
values (`0.25..0.5`; the choices in it, `fast/slow`).

*Parameter axes.* With `problem.parameters` declared and no `descriptors`
written, the grid's axes are the **first two declared parameters** (one when
the space has one), 4 bins each — a tuning candidate's `complexity` hardly
changes, so the default axis would put every candidate in one cell. Name
others with `{param: name, bins: 4}`; a name that is not a declared parameter
is a config error that lists them. A parameter's range is known, so its axis
is fixed: `bins` equal parts (quarters at 4) of the parameter's range on its own scale (its unit
scale — logarithmic for `log: true`; a choice by its position in the list),
never quantile-binned and never re-binned. A study (`evolvekit study`) writes
its axes explicitly: two of its tuned values, the harness's recommended
settings first in the harness's order, else the first two the study tunes.

```yaml
search:
  archive:
    descriptors:
      - param: max_iterations    # fixed quarters of its range
        bins: 4
      - kpi: mean_openness       # quantile bins
        bins: 4
```

Each cell keeps one elite — the best candidate that landed in it — and the
archive keeps a global top-k besides. A candidate only ever displaces the elite
of its own cell, which is what stops a run collapsing onto a single lineage.

*The elite rule.* A challenger takes its cell when its fitness beats the
elite's by more than the noise of one finished candidate's score (`Noise.score_sd`
at the final stage — see [Stochastic evaluators](#stochastic-evaluators-seeds-n)),
or on any gain when its score is the mean of more runs than the elite's
(`replicates` on the row; 0, a row written before it, counts as equal). With no
noise estimate — a repeatable evaluator, or `seeds: 1` without `{seed}` — that is
a strict `>`, as it always was. A challenger exactly as good as the elite, both
measured with noise sd σ, takes the cell in about 24 % of trials (50 % without
the margin; another rate under [a balanced score](#a-trade-off-evaluatescoremeasures)), whether σ is well measured or estimated from the seed's three
runs: the margin's normal quantile becomes Student's t at the estimate's
degrees of freedom (1.22 σ̂ on a calibration's two). A re-bin of the auto axes applies the same rule, in id
order; a resumed run rebuilds the grid with the noise as it is when it resumes.

*Parent selection: `search.selection_temperature`.* Each generation's parents
are drawn from the elites with weight `sigmoid(z(fitness)/τ) × 1/(1 + c)`: `z`
is the elite's fitness as a z-score over the elites, `τ` is
`search.selection_temperature` (default `1`; any number > 0 — below 1 the
fitter elites are drawn harder, `0.25` turns the 0.27 : 0.73 of `z = ∓1` into
0.02 : 0.98; above 1 softer), and `c` is the parent's **pressure**: one for each
of its children that was handed to the cascade, halved at the start of every
generation, so a parent that has just been used a lot rests for a while and
then recovers. A child the novelty filter refused before evaluation (no-op,
duplicate) or whose proposal did not apply costs its parent nothing; a child
rejected by the static stage or caught as a behavioural twin was evaluated and
counts. Inspirations are drawn by `sigmoid(z(fitness)/τ)` alone, without the
`1/(1 + c)`. `archive.json`'s `children` (and each cell's) still counts every
attempt, failed applies and duplicates included. A resumed run replays the
pressure from `runs.jsonl` — halved once per generation, then the generation's
evaluated children — so it is what the uninterrupted run had. The weight is
never below 10⁻⁶.

Choose the second axis for *behaviour*, not quality. The bin-packing example
uses `mean_openness`: where the chosen bin sat between the tightest and the
emptiest feasible one, 0 for always-tightest (best fit) and 1 for
always-emptiest. Two rules can score identically and sit at opposite ends of
it. `bins_used` or a mean fill ratio would have been monotone in the objective
and would have made the grid a second copy of the leaderboard.

The grid is persisted to `archive.json` and rebuilt from `runs.jsonl` when a
run resumes — the snapshot is a convenience, the log is the record. `status`
and `leaderboard` print cell occupancy; the HTML dashboard draws the grid.

The `cells=` figure printed each generation is the occupancy *after* that
generation's inserts, and it can go **down**: an axis with `range: auto` moves
its cut points when its members double, which re-bins every member the grid
already holds and can merge two cells into one. A falling count is the grid
rescaling, not candidates being lost.

### Operators

| Operator | Model | What it sees |
|---|---|---|
| `diff` | small | the parent block, its score breakdown, change summaries of 1 to `search.inspirations` (default 2) inspirations, and what was tried on this parent |
| `rewrite` | small | the same, and asks for the whole block back |
| `crossover` | small | the parent **and** one inspiration's block, both with score breakdowns |
| `big_step` | strong | scheduled every `big_step_every` generations, or on plateau — then no plateau big step for `big_step_every` generations unless the search improved |
| `param_lhs` | none | the next row of the run's Latin hypercube over the block's own constants |
| `param_local` | none | a good configuration; moves one to three of its parameters a little |
| `param_cross` | none | two good configurations; each parameter from one of them |
| `param_tpe` | none | every configuration evaluated so far, the failed ones included |

**Big steps on a plateau.** A plateau buys one big step, then waits: the next
plateau big step comes `big_step_every` generations after the last big step
that applied while the plateau held (a scheduled one included), or sooner if
the search improved since. A big step whose reply never applied does not start
the wait. A plateau held open by `stop.min_big_steps` is not made to wait: the
run cannot stop until enough big steps were tried, so it takes them (this never
fires at the default `min_big_steps: 0`). Scheduled big steps keep their
schedule. The big step's prompt names the trigger that fired and, from the
second big step of the run on, the previous big step as a line in the form of
"What was tried on this parent" (it may have had another parent): what it
changed and what came of it. A resumed run
spaces its big steps as the uninterrupted run would; it reads the plateau each
generation was planned with from `events.jsonl` (`generation_started`).

Shares come from `search.operators`. Inspirations are drawn from cells other
than the parent's and are shown as one-line change summaries — a unified-diff
stat against their own parent plus the names of the functions and constants
they changed, computed locally — never the model's own docstring, which can
describe the rule it meant rather than the one it wrote. A function whose
numbers alone changed is marked `(numbers only)`; on a typed space the
constants named are the parameters whose values changed. On a tree problem,
the summary names the files the diff touched. Crossover is the one operator
that also sees an inspiration's code, because it cannot combine two candidates
otherwise. The model-free operators (role `none`) read no inspirations, so
none are drawn for them: on a typed space, adding parameter axes leaves the
run's proposals as they were.

Each inspiration adds a summary and a score line to the prompt, and on a tree
problem its whole diff, so raising `search.inspirations` raises the cost of
every prompt. Crossover is always shown exactly one.

**What was tried on this parent.** Every prompt of an operator that calls a
model also lists the parent's last five children, newest first, one line each:
the child, its operator, its change summary and what came of it — at most 160
characters a line, so the prompt does not grow with the run. What came of it is
one of: a signed score change against the parent as it stands now — the
score its "How it scored" section shows, not the ranking score
`evaluate.holdout_penalty` discounts; a change below a billionth of the
scores reads `+0` (with
"(now the best)" when the child is the run's best, and ", close to …" for a
near-duplicate); "score …" when the parent has no score; "failed: `…`" with
the error's last line (a Python traceback's exception); "same behaviour as …"
— with ", within the noise" on a noisy stage, where the twin is an earlier
candidate that scored at least as well; "broke the gate `…`"; "raced out after
N instances"; "kept out by the hold-out"; "not promoted"; "not ranked (score
…)"; "not evaluated: the daily cap on final evaluations was reached"; "not
applied: `…`" when a reply came back and was refused (it did not apply, it
changed a file outside the open files, or the agent's change was empty or
unreadable); "no reply: …" when there was no reply to apply (a provider error,
a checkout that failed, open files too long to show, no time left, nothing for
`param_lhs` to sweep); and "rejected: …" for a no-op or a duplicate. It replaces
the parent's failure section (a parent always finished its evaluation, so that
section was always empty), and it is rebuilt from `runs.jsonl` on resume.

`param_lhs` costs no tokens. It needs a declaration inside the evolve block:

```python
# PARAMS: {"BONUS": [0.0, 40.0], "WIDTH": [4.0, 400.0]}
BONUS = 20.0
WIDTH = 128.0
```

Blocks without that line are never routed to it, so listing it in
`search.operators` against a skeleton that declares nothing is harmless.

**One hypercube for the run.** The `param_lhs` children of a run take the rows
of one Latin hypercube in turn, so the first K of them cover K strata of every
parameter — however the children fall across generations (with the default
shares a generation has none, one or two). The cube is sized from the run's
expected number of `param_lhs` children (`search.generations ×
children_per_generation × its share / the sum of shares`), at least 4 rows and
at most 64, and a new one is built when it is used up. A row that breaks a
[constraint](#constraints-between-parameters-problemparameter_constraints), or
equals the parent's configuration, is passed over; a child the novelty filter
finds a duplicate is asked once more and takes the next row. A typed
`problem.parameters` space has one cube; a `# PARAMS` block one per declaration
(a parent that declares other ranges gets its own). The cubes and the next row
of each are kept in `work/lhs.json` (`{"cubes": {"typed" | "params:<ranges as
JSON>": {"K", "built", "next", "rows"}}}`, with `prior` beside `rows` when a
parameter has one, and on the `typed` cube `space`: the declaration its rows
were drawn over, as JSON), written as each row is handed out, so a resumed run goes on
from the next row; a run without the file builds a cube at its next `param_lhs`
child. A run that dies while it breeds a round, before the round's
`pending.json` is written, skips the rows that round had taken.
A cube is used up before a new one is built when only the run's size changes
(generations, children, shares), and is built anew when a resumed run declares
the space differently (names, types, ranges, scales, choices or priors).
Building a cube takes one number from the run's random stream; a child takes
none.

**A spread first: `search.spread_rounds`.** With `search.spread_rounds: N`
(default `0`, off) every child of the first N rounds is a `param_lhs` child,
whatever the shares say: the search begins with a spread over the whole box
and takes its first step from the best of it, not from the starting point
alone. The cube is then sized for those children too (N × the children of a
round, plus the other rounds' share). The key does nothing on a space with
nothing to spread over (no `problem.parameters` and no `# PARAMS` line). A
spread round's `generation_finished` event says `"spread": true`. A
[study](#a-settings-study-studyyaml) sets it by itself: the rounds that hold about
12 combinations, at most a third of its rounds, and none in a study of fewer
than three rounds or one with goals in order, where it is not measured yet
(`harness/compile.py`'s `spread_rounds`). A study that trades measures gets
about 24, and with them other shares when it searches without AI: half
`param_tpe`, a quarter `param_local` (`OPERATORS_TRADED`); on
`benchmarks/search_quality/tradeoff.py` the two together cover 0.04 more of
the best possible trade-off at about 36 combinations (0.01 to 0.07). In a study that
trades measures and searches without AI, every child of a round also aims at a mix of the measures of its own, and
`param_tpe` splits good from bad by the best curve of the gains, not by the round's one
weighted score; together they add 0.03 more at about 36 combinations (0.00 to 0.05), see the
[2026-12-20 report](20261220-search-two-goals-own-mixes-and-curve-model.md). A study that trades measures and has AI help is bred as before: one mix a round, and `param_tpe` ranks by that mix's score (not measured). Measured on
`benchmarks/search_quality` (250 studies a budget, against the search without
it): at about 30 combinations the final pick is 0.08 points nearer the best
(0.03 to 0.13), 0.34 where settings work together; at about 60 and 120
combinations 0.04 nearer.

`param_local`, `param_cross` and `param_tpe` work on a declared
[`problem.parameters`](#tuning-a-command-problemparameters) space and are what
makes a model-free run a *search* rather than a sweep. `param_lhs` fills the box
evenly and never looks at a score — the right first move and the wrong tenth
one. `param_local` starts from one of the best four configurations (the best
most often, not always: on a noisy objective the single best is partly luck)
and moves one parameter twice as often as two, two twice as often as three; an
integer moves by at least one, a boolean flips. A number takes a Gaussian step
on its own 0..1 scale, and a step past an end of the range is **reflected**
back inside rather than clamped onto the end (clamping put about 45 % of the
steps from 0.98 on 1.0 exactly, the same configuration again and again); how
large the step is, is below. A step from the starting point first moves each
parameter that has a `prior` to the prior's value, with the prior's weight as
its chance (the record's `prior` names them), and steps from
there. `param_cross` tries gains
together that were found separately. `param_tpe` is a Tree-structured Parzen
Estimator: it models, parameter by parameter, where good configurations are
dense relative to bad ones and proposes where that ratio is highest. The good
set is the best tenth of the observations, rounded up, at least 2 and at most
25 (Optuna's split); a number's density is one Gaussian per observation on the
parameter's own 0..1 scale, each as wide as the larger gap to its neighbours
(the ends of the range count as neighbours), kept between 0.02 and 0.5, cut to
the range and renormalised so no mass is lost at an end, plus the range itself
as one more observation spread evenly. Of the 48 candidates it rates, 24 are
drawn from the good density and 24 evenly from the whole box, so the ratio can
find a region the good set has not reached; the best ratio is proposed. A
parameter's [`prior`](#studies-over-time) is part of both densities: a prior of
weight *w* adds 4*w* observations at its value (a bump 0.1 wide on the unit
scale, for a bool or a choice 4*w* counts on the value) beside the range's
one, so it pulls the proposals towards an earlier winner without ruling out
any value. It reads
**ranks**, not scores, in four tiers, best first: finished candidates by
fitness; candidates screened out by a cheaper stage, by the deepest stage they
reached and that stage's score (on any scale: only the order counts, and they
rank below every finished one); raced-out candidates and those kept out by the
hold-out veto, one shared rank (whatever their screening score); and failed or
gated candidates, one shared rank, the worst — so a region that kills the
solver is not proposed again. Ties share the mean position. A candidate whose
final stage was cut short with nothing wrong (a stop request, the time limit,
the daily cap) is not an observation at all. The siblings
already proposed in the same generation (by any operator) count as bad
observations until they are evaluated (a "constant liar"), so several
`param_tpe` children of one generation spread out instead of proposing the same
neighbourhood. Until there are eight observations it takes a local step
instead, and the record says so.

**The step's size follows the 1/5 rule.** It starts at 0.15 of the range (the
sd of the step) and is adapted after every round that had local steps — those
of `param_local` and the local-step fallbacks of `param_cross` and `param_tpe`
whose parent has a fitness. Children refused before evaluation (a constraint,
the novelty filter) are not counted: they say nothing about the step's size. A
child counts as an improvement when it competes and beats its parent's fitness
by more than the noise margin the [elite rule](#the-archive) uses (0 without a
noise estimate). The rule is applied per trial: of `tried` local steps of which
`improved` improved, the step is multiplied by `1.2 ** (improved − 0.2 × tried)`
and kept between 0.03 and 0.4, so it grows while more than one step in five
improves, shrinks while fewer do, and balances at exactly 20 % however many
local children a round has (one success in five leaves it as it was). A round
without local steps leaves it. The size and one line per round are kept in
`work/perturb.json` (`{"scale": 0.161, "history": [{"generation": 3,
"improved": 1, "tried": 3, "scale": 0.161}]}`), so a resumed run takes the size
up where it was; a round whose rows were recorded but whose line is missing (the
run died between the two) is counted when the run resumes. A run without the
file starts at 0.15.

Which to use depends on how good the defaults already are. Measured at equal
budget, five search seeds each, on two stand-in solvers
(`python benchmarks/operator_mixes.py` reproduces it): with defaults far from
the optimum and 36 evaluations, `param_lhs` alone and the mix `{param_lhs: 0.2,
param_local: 0.4, param_tpe: 0.3, param_cross: 0.1}` end close together (mean
best 1043.3 and 1035.4; defaults 1225, optimum 1000 — five seeds do not tell
them apart), and `param_local` alone is well behind both (1098.0). With a
*mature* solver — 25 parameters, defaults close to good, most random settings
harmful, noisy, 78 evaluations — `param_lhs` alone barely moved from the
defaults (mean true cost of the reported best 102.52, defaults 102.57), while
`param_local` alone reached 100.30 and `{param_lhs: 0.15, param_local: 0.45,
param_tpe: 0.3, param_cross: 0.1}` reached 99.89, of a possible 98.20 (the gap
between those two is within what five seeds can show). For a solver somebody
has already tuned, lead with `param_local`, alone or as the mix's largest share;
keep some `param_lhs` when you do not know which of the two cases you are in.

**A run without any model.** When only model-free operators (`param_*`) have a share,
nothing in the run calls a model, and nothing may: no big steps are planned
(scheduled or on a plateau), the scratchpad is not refreshed, `stop.patience`
does not wait for `stop.min_big_steps`, and the `models` section can be left out
altogether — no provider, no key, no network:

```yaml
search:
  operators: {param_lhs: 1.0}     # in an `extends` child: {diff: 0, rewrite: 0, crossover: 0, param_lhs: 1}
```

`extends` merges `search.operators` key by key, so a child config switches an
inherited operator off by giving it a share of `0`. Independently of that,
`search.big_step_every: 0` switches big steps off in a run that does use a
model.

### Tuning a command: `problem.parameters`

When what you want tuned is the *configuration* of a program — a solver
written in C++, Java, Rust, anything with a command line — there is no code to
evolve and you should not have to write any. Declare the parameters instead of
a skeleton, and say where they go on the command line:

```yaml
problem:
  description: Minimise the mean cost over the test set within the time limit.
  parameters:
    neighbours: {type: int, low: 10, high: 120, default: 50, help: arcs kept per client}
    penalty:    {type: float, low: 1.0e+2, high: 1.0e+6, default: 1.0e+4, log: true}
    exhaustive: {type: bool, default: true}
    init:       {type: choice, choices: [greedy, savings, sweep], default: greedy}

evaluate:
  stages:
    - {id: static, kind: builtin-static}
    - id: full
      kind: command
      command: ./solver --instance data/a.vrp --out {out} --seed {seed} {params}
      timeout: 900
  score: {objective: cost, direction: minimize}

search:
  operators: {param_lhs: 1.0}      # no `models` section: nothing here calls one
```

`1e4` works as well as `1.0e+4`: YAML reads the short form as a string, and a
range or default that is a numeric string is taken as its number.

| Placeholder | What the command receives |
|---|---|
| `{params}` | one `--name value` pair per parameter: `--neighbours 40 --penalty 5000.0 --exhaustive false --init savings`. An underscore in a name becomes a dash; a boolean is `true`/`false`; `flag: "-n"` on a declaration replaces the generated flag. It has to be an argument of its own: `--opts={params}` is refused, because several arguments cannot be pasted into one |
| `{params_json}` | the path of a JSON file with the same values, for a program that would rather read a file |

`{candidate}` is no longer required — there is no module the command would
want — but a command that mentions neither of the two is refused, because it
would never see what it is supposed to be tuned with.

What happens to a declaration:

- **The defaults are the baseline.** The seed candidate *is* the declared
  defaults, so "improvement" always reads "against what the program does out of
  the box".
- **The static stage validates every configuration before it costs anything.**
  An unknown name, a value outside its range, `"yes"` for a boolean: the
  candidate is rejected with a sentence saying which, and the solver is never
  started. A parameter a configuration leaves out takes its default.
- **The configuration is recorded as data.** Each row of `runs.jsonl` carries
  `params`; `status`, `status --json` and the dashboard read that — the best
  configuration beside the defaults, the importance of each parameter, where in
  each range (along a log scale where declared, per value for a boolean or a
  choice) the search has been — and "Copy parameters as JSON" is the file you
  hand to your program.
- **`param_lhs` samples the declared space**: integers stay integers, a
  log-scale range is covered decade by decade, booleans and choices are swept
  rather than frozen.
- **A model can still take part.** Behind the scenes the configuration is a
  generated `configure()` function that returns a dict, so `diff`, `rewrite`
  and `big_step` work on it like on any other block, and the prompt lists every
  parameter with its type, range and `help`. Whatever a model writes, what
  counts is the dict it returns — validated like any other.

`parameters` and `skeleton` are alternatives: a config names one of them.

`python -m evolvekit init my-tuning/ --template tune` writes such a setup, complete —
a stand-in solver, three instances, a commented config — that runs as it is (into a
directory that already holds an `evolvekit.yaml` it writes nothing and exits 1, unless
`--force`);
[`examples/cli-solver/`](../examples/cli-solver/README.md) walks through the whole path:
preflight, run and watch, `confirm` on seeds and instances the search never saw, `export`.

**A solver that reports in its own way.** The result does not have to be
written for evolvekit either. Three ways to read it, per stage:

| The program … | Stage keys | What is read |
|---|---|---|
| writes a JSON file | `{out}` in the command (the default, `kpis_from: file`) | that file |
| prints a JSON object | `kpis_from: stdout` — no `{out}` needed | the **last** line of stdout that is a JSON object, however long it is and wherever it is in the log; progress lines and other output around it are ignored |
| prints text | `kpi_patterns: {cost: 'best cost: ([-+0-9.eE]+)'}` | per KPI, a regular expression with one capturing group; the **last** match counts, because a solver logs its progress before its result. `^` and `$` are the start and end of a *line* (`re.MULTILINE`), so `'^Cost: (\d+)$'` works. The patterns see the last 64 KB of what the program printed. Can be combined with either JSON source |

The JSON object may be the solver's own. With an explicit `"kpis"` key every
value has to be a number or a list of numbers, as before. Without one, the
object is taken for what it is — a result with metadata in it: numbers are
KPIs, booleans are KPIs (`"feasible": true` → `1.0`), lists of numbers are
per-instance KPIs, and names, nested objects and lists with holes in them are
left alone. `NaN`, a result with no number in it, a pattern that matched
nothing, or a missing objective fail the run, with the tail of what the program
did print in the failure report.

| A three-way choice: a slot per value, its mean dashed | A log-scale range, decade by decade |
|---|---|
| ![A choice parameter on the dashboard](img/dashboard/parameters-choice-light.png) | ![A log-scale parameter on the dashboard, dark](img/dashboard/parameters-log-dark.png) |

### Constraints between parameters: `problem.parameter_constraints`

A range says what each value may be on its own. A constraint says what the values must be
together:

```yaml
problem:
  parameters:
    van_km_cost:   {type: float, low: 0.5, high: 2.0, default: 1.0}
    truck_km_cost: {type: float, low: 0.5, high: 2.0, default: 1.2}
    init:          {type: choice, choices: [greedy, savings], default: greedy}
  parameter_constraints:
    - truck_km_cost >= van_km_cost
    - {expr: "init == 'savings' or van_km_cost < 1.5", says: Greedy starts only with cheap vans}
```

Each is an expression over parameter names: numbers, `'text'` for a choice, `+ - * / ** %`,
comparisons (chained as in Python: `0 <= a - b <= 5`), `and or not`, and `abs min max round`. It is
read with Python's `ast` against a whitelist and computed by walking the tree -- never `eval` -- so
nothing can be called, imported or reached through an attribute (`evolvekit/expressions.py`).

- **Checked before anything runs.** An expression that cannot be read, a name that is not a
  parameter, one that is not a condition, and a constraint the *defaults* break are config errors:
  the seed is the defaults, and every candidate is compared with it.
- **Refused before any solving.** The static stage refuses a configuration that breaks a
  constraint -- with its sentence (`says`) and the values -- and the command never starts. One that
  cannot be computed for a configuration (a division by zero) counts as broken.
- **Not proposed in the first place.** `param_local`, `param_cross` and `param_tpe` draw
  again, up to 100 times, rather than propose a configuration that breaks one; after that the last
  draw is left to the static stage. `param_lhs` passes over the rows of the run's hypercube that
  break one; after a whole cube's worth of such rows the last is left to the static stage. A model
  sees the constraints in the prompt, under the parameter list.

Prefer a space in which every value is valid: tune a truck *premium* of 0 or more rather than two
costs that must stay ordered, a scale within ±20 % rather than "no more than 20 % from today". A
constraint that most of the box breaks makes the samplers draw for nothing.

### Gates: conditions every candidate has to meet (`evaluate.gates`)

A penalty makes a violation expensive. A gate makes it disqualifying:

```yaml
evaluate:
  gates:
    - {kpi: missed_required, max: 0}
    - {kpi: on_time_share, min: 0.95}
```

Every gate is checked after every command stage, on the stage's aggregated KPIs (and on the
hold-out). A candidate that breaks one keeps its score in `runs.jsonl`, with the reason in `gated`
(`"missed_required = 2 > 0"`); it is not promoted, never competes and is never the one a race is
run against. It is not a failure either: `status` and the dashboard show it as *broke a gate*, never
among the failures, and the model-free operators count it as the worst observation there is, so the
region is not proposed again.

- A gate's KPI has to be reported by every command-stage run, like the objective: a run that leaves
  it out fails with a sentence naming it. A gate on a KPI nobody reports would pass everything.
- A seed that breaks a gate aborts the run (exit code 4) with the gate and the value, before
  anything is bred, and `preflight` reports it as a failure.
- The gates are part of what a run directory is a run of: changing them on resume is refused.

### Measures that are only recorded (`evaluate.kept_kpis`)

```yaml
evaluate:
  kept_kpis: [vehicles, longest_route_s]
```

A measure named here is recorded on every run (`runs.jsonl`, the events, the final check's runs, the
noise file) and read by nothing that decides: it is never scored, gated, compared or shown to a model.
The behaviour signature, the noise rule's comparison and the repeatability check leave it out, its
per-case values with it (`signature_ignore` is a separate list, and is not changed). Preflight leaves
it out of its noise note. Every compiled study has the list: the measures its harness declares beside
the study's own ([what a run writes](#harnesses-and-studies)).

- A run that does not report it does not fail. It is then absent: a stage's value of a kept measure is
  there only when every run of the stage reported it, and a value of an earlier stage (a screen) never
  stays on a row of a later one.
- The objective, a level, a weight, a penalty's or a gate's KPI cannot be named here, nor a KPI that
  an axis of `search.archive.descriptors` names, nor
  `guardrail_violation`, `solve_s`, `runtime_s`, `complexity`, `static_problems`, or a name that ends
  in `_raw`, `_per_instance` or `_pct_of_baseline`: the config is refused with a sentence.

### Goals in order of importance: `evaluate.score.levels`

"First the most deliveries per hour, two plans within 1 % counting as equal; then the least
waiting; then the lowest cost":

```yaml
evaluate:
  score:
    levels:
      - {kpi: deliveries_per_hour, direction: maximize, tolerance: 0.01, relative: true}
      - {kpi: waiting_h, direction: minimize, tolerance: 0.5}
      - {kpi: cost, direction: minimize}
```

*A is better than B if, at the first level where they differ by more than that level's tolerance, A
is better.* A tolerance is required on every level but the last, which decides whatever the levels
above it leave equal; `relative: true` makes it a fraction of the seed's value (used as an absolute
one when that value is 0). `objective` and `direction` default to level 1's.

The levels compile to one finite score, anchored at the seed, so everything that compares scores --
ranking, the archive, promotion, parent sampling, patience, the estimator -- works unchanged. With
the seed's values `b`, a candidate's `v`, `s` = +1 to maximise and −1 to minimise, and `t` a level's
tolerance in its KPI's units (`evolvekit/evaluate/levels.py`):

```
q_i   = clamp(round(s_i · (v_i − b_i) / t_i), −K, K)       levels 1 … L−1, K = 10 000
x_L   = 0.5 · tanh(s_L · (v_L − b_L) / scale_L)             scale_L = max(10 % of |b_L|, range of the seed's values of that measure over its instances)
score = Σ q_i · (2K + 2)^(L−1−i)  +  x_L
```

The seed scores exactly 0, and its values are kept in `work/levels.json` (per stage, like
`reference.json`), so a resumed run measures from the same anchor. What that means, precisely:

- Values are compared in steps of the tolerance, counted from the seed's value. Two values in the
  same step count as equal -- so two values just either side of a step boundary count as different,
  however close they are.
- The last level's scale is the larger of a tenth of the seed's value and the seed's own range of
  that measure over its instances (a tenth alone with one instance; 1 when both are 0), so a 40 %
  and a 30 % gain are different numbers: a tenth of the value alone saturated near ±30 %.
- A difference of more than K steps saturates; `status` warns when a candidate's does. Widen that
  level's tolerance.
- At most four levels: the integer part then stays exact in double precision, and the last level
  keeps a resolution finer than a thousandth of its range. The weight between levels is 2K + 2
  rather than 2K + 1 because `tanh` of a large difference is exactly 1.0 in floating point.
- Levels do not combine with `weights`, `penalties` (make the penalised KPI a level, or a gate),
  `stop.target`, or `race`; the config error names the level or gate to use instead of a penalty. A per-instance stage compares plain means (`normalize: none`, the
  default with levels): `baseline` would restate level 1 alone as a percentage.

`status` reports each level's baseline, best, change and verdict and names the deciding level
(`progress.levels`); the dashboard's Progress card shows a row per level instead of one
percentage; [`confirm`](#after-the-run-is-the-improvement-real-confirm-and-export) compares level by
level. This key, in a run configured without a study, works as it always did; a study of two levels
or more is, where it can be, searched as a trade-off of its levels instead and its first point in
their order checked as a pick ([who picks first](#who-picks-first)).

#### Levels read zero spread by signs

*Use* means the same with levels as without. When the gains on the level a check is read on are all the
same, to the last bits (every held-back case moved by exactly the same amount), a posterior would be a
point and read a chance of 1 whatever the number of cases. So the level, in percent or in its own
units, is read as the one-measure check reads it: its chance is the exact sign-flip chance of the
signs of its held-back cases, 1 − 2^−n when every one gained (0.75 on two, 0.875 on three; a *use* or
a *worse* needs five cases, 96.9 %). The level's row has `tied: true`, the verdict's sentence for it
ends "read by the signs of its n held-back cases", and the level is *clear* only when that chance
speaks. Its mean stays the cases' own, but no range of zero width is shown or kept: `range90` of the
row is `null`, and the page, the report and `study verdict` say "The same on every held-back case: X
better, read by the signs of its n held-back cases". Which level decides, and every pick, is as
before; only an answer whose gains on the deciding level were all the same can move, from *use* or
*worse* on fewer than five cases to *keep*.

### A trade-off: `evaluate.score.measures`

"More deliveries per hour and a lower cost, and I do not know yet how much of one I would give for
the other":

```yaml
evaluate:
  score:
    measures:                      # two or three
      - {kpi: deliveries_per_hour, direction: maximize, positive: true, says: Deliveries per hour}
      - {kpi: cost, direction: minimize, positive: true, says: Cost}
      - {kpi: waiting_h, direction: minimize, says: Waiting, at_worst: {value: 0.2, relative: true}}
```

The search goes along the whole trade-off and the run ends with its **curve**: the candidates no
other one beats, where beating means at least as good on every measure and ahead on one by more than
the noise. A study writes this with [`goal.measures`](#a-study-from-the-command-line);
[`examples/trade-off/`](../examples/trade-off/README.md) is a small one.

| Key | Says |
|---|---|
| `kpi` | the measure; every command-stage run must report it, like an objective |
| `direction` | `maximize` or `minimize`; there is no default |
| `positive` | default `false`; `true`: its value is above 0 by its nature, and a gain on it is a ratio, `log(value / seed's)`, shown in percent. Otherwise, or when the seed's value on the full cases is 0 or below, a gain is a difference in the measure's units. One unit per measure for the whole run, decided by the seed |
| `says` | the words for people (`status`, the log, the limit's sentence); default: the KPI's name. Changing them on resume is no change of problem |
| `unit` | the measure's own unit, words for people too: a gain in its own units is said in it (`progress.tradeoff.measures[].unit`, `study status`); default: none. A study compiles it from its measure's `unit`. Changing it on resume is no change of problem |
| `at_worst` | default: no limit. `{value, relative}`: the most a candidate may lose on this measure against the seed. With `relative` (default `false`) the `value` is a share of the seed's (0.2 is 20 %); otherwise it is in the measure's units. It must be above 0; a share of 1 or more on a `positive` measure to maximise limits nothing. Changing it on resume is a change of problem |

**A round's score.** Every round has a balance, weights `w` of at least 0.05 that sum to 1, and
scores every candidate of the run, also the earlier ones, from its recorded measures (the seed's
score is 0 before round 1). With `g_k` the gain on measure k (positive when better) and `lo_k`,
`hi_k` the lowest and highest gain over the curve and the seed:

```
f_k   = (g_k − lo_k) / (hi_k − lo_k)          hi_k − lo_k is at least 2 sd of one run, and 1 % (1 when the seed's value is 0)
score = min_k(f_k / w_k  if f_k ≥ 0  else  f_k · w_k)  +  0.05 · Σ_k f_k
```

The measure that is worst off decides, which reaches a curve that bends inwards, and the small sum
breaks ties towards candidates ahead on every measure. The weights and ranges are fixed for a round
and written to `work/balance.json` before it breeds, so a resumed run scores as the one it resumes.
In round 1 only the seed has data, so every range is the least one. The score pulls towards the ends
of the curve and not past them: a candidate beyond one end has `f` below 0 on another measure. An
arm grows by children that land past its end, and they are kept because nothing beats them. A poor
candidate that only a lucky value on one measure keeps unbeaten is on the curve too and can stretch
the range of another measure, which blunts the score there while it stays; a later version is to
read the ranges without it.

**The sequence of balances** is a function of `search.seed` alone and draws nothing from the run's
random stream. Two measures: 0.95, 0.05 and 0.5 on the first in rounds 1 to 3, then a golden-ratio
sequence over 0.05 to 0.95 (ten in a row leave no gap over 0.132). Three: 0.9 on each in turn (0.05
on the others), then equal weights, then the corresponding sequence over the triangle. The log names
each round's balance: `gen 4  balance: 79 % Deliveries per hour, 21 % Cost; 10 combinations on the
curve`.

**What reads the round's score**: promotion, the grid (built again every round), parents, the
proposals of the tuning operators. Promotion sends the round's best to the full cases, and the next
round has another balance, so full data spreads along the curve. The parents are the grid's elites
and the members of the curve that are no elite; the curve is never thinned by a balance. The tuning
operators start from the four best by the round's score, as ever. A candidate can be a behavioural
twin of an earlier one only if it is nowhere ahead of it on a traded measure, and a traded measure is
compared at nine digits at least even when `signature_ignore` names it. With noise a true gain can
still be read as none: where nothing but the traded measures is compared, a candidate 1 sd (2 sd)
ahead on one of two measures is called a twin of one of 20 earlier ones that equal the seed in 57 %
(28 %), where a study of one measure has 78 % (44 %), and one 2 sd ahead on one and 2 sd behind on the
other in 29 % (measured in review, standard error below 0.4 points, not re-run by a test). Every
other number that is compared makes it rarer.

**The noise of the round's score** is read from the per-run scores of the 8 candidates that score
best (candidates with the same runs count once); with no replicates, from the seed's calibration
runs put at the points of the curve (2 degrees of freedom); failing that, from the measures' own
noise to first order. A repeatable stage reads none at one run per candidate. The promotion band and the elite margin
([how it works](#how-it-works), [the archive](#the-archive)) are read from it, and the rates given
there are those of a score that is one number. A balanced score has kinks, and its estimate mostly
lies below the true sd, so they do not hold here. Measured on made-up pools through `Noise.score_sd`
and the two margins by `test_how_often_an_equal_combination_is_left_out_of_the_band_or_takes_a_cell_under_a_balance`
(`tests/test_noise_small_df.py`, slow): 30 candidates of 3 runs each, with 24 losers among them in a
third of the cells, gains of 30 % or 4 % per measure, normal noise of 2 % per run, independent between
the measures or correlated (−0.7; with three measures −0.4), balances from 0.95 and 0.05 (three: 0.9
and 0.05 each) to equal, 54 cells of 60 pools (standard error of a cell up to 0.08 on the ratio, 0.8
points on the band and 1.3 on the cell taken):

| | estimated over true sd | an equal one of the 8 best is left out of the band | a cell is taken by an equal |
|---|--:|--:|--:|
| two measures | 0.73 to 1.14 | 5 to 13 % | 8 to 28 % |
| three measures | 0.62 to 1.04 | 5 to 16 % | 12 to 30 % |

The estimate is lowest where a run's noise is half of all there is to gain and the measures' noise
goes against each other, and, with two, where nearly all weight is on a measure whose gains are
large against its noise while the other's are not. Nothing corrects for it. From a calibration's 2
degrees of freedom and one run per candidate, the same cells have (measured in review, 60 pools a
cell, standard error up to 0.1, 1.6 points and 1.7 points, not re-run by a test) an estimate of 0.90
to 1.53 of the true sd (root mean square over the pools), an equal one left out of the band in 2 to
10 % and a cell taken in 8 to 26 % with two measures, and 0.88 to 1.26, 2 to 6 % and 10 to 23 % with
three. The wider band also lets more poor ones through the screen.

**`at_worst` is judged after every command stage** on that stage's own cases, against the seed's
value there: a candidate that loses more than the limit, by more than the noise margin of that
stage, is gated with `gives up more than 20 % on Waiting` and stops. The screen's cases judge it at
the screen. With the seed's value at 0 a share of it says nothing: the limit is not applied there
(one line in the log), and when that is its value on the full cases the trade-off document notes it
too. The seed's value is measured as well, so a lucky seed gates many: a candidate whose true
value is exactly at the limit is gated in 8 % with one limit at one stage, but in 28 % (39 %) with a
limit on each of two (three) measures, all of them exactly there, at a screen and the full cases,
and in one study of ten in 60 % (70 %) or more of its candidates. One truly 2 sd beyond a single
limit is let through in half, and 3 sd in 24 %; with a calibration's 2 degrees of freedom in 62 and
42 % (measured in review, a known noise but for the last two, standard error at most 0.5 points, not
re-run by a test). The seed never breaks its own `at_worst`; a gate of `evaluate.gates` it can
break, and a run whose seed does ends with `progress.tradeoff.why` saying *the starting point breaks
a limit of the study*.

**A failed candidate.** A candidate fails a stage when its value of a `positive` measure is 0 or below
there while the seed's is above 0 both there and on the full cases (`cost is 0 on the stage's cases,
and the measure is declared positive`). It also fails one where no gain or no finite score can be read
from its values; the failure says which measure it was.

**Settled** means that rounds stopped adding to the curve. A raw run: `stop.patience` such rounds in
a row (`curve_changed` is false) end it. A study: `max(measures + 1, ⌈rounds / 3⌉)` of them (at least
3), and [what that means and how often it is right](#a-study-from-the-command-line).

**What it writes**: [a run that trades measures](#a-run-that-trades-measures) has the row keys, the
events, `work/balance.json`, `archive.json` and the status document; a study ends with
`runs/<id>/tradeoff.json`, and a point of it is checked on the held-back cases, and exported, only
once it is picked ([picks of a trade-off](#picks-of-a-trade-off)).

**What cannot go with it**, each refused with a sentence that names the key:

- `evaluate.score.levels` and `evaluate.score.weights` (one order or one fixed balance), and an
  `objective` or `direction` other than the first measure's;
- `evaluate.penalties`: make the penalised KPI a measure, or a gate (`evaluate.gates`);
- `race` and, on a stage with instances, a `normalize` other than `none` (the default here);
  `private_inputs` and `private_instances`: each is about one objective or one score;
- a traded measure in `kept_kpis`; a KPI named twice; one measure, or four;
- `problem.tree`: a source tree is searched with one measure or with levels;
- `search.reevaluate_best_every`, `stop.target`, `stop.epsilon` (also written as 0),
  `stop.max_usd_since_improvement` and `stop.min_gain_per_usd`: each compares one score across rounds.

A study writes none of these, and cannot have `goal.measures` together with `goal.levels`, a code
study, a schedule, or a run per kind of case. `evolvekit confirm` refuses a run that trades measures
(*this run's goal is a trade-off between several measures; its points cannot be confirmed yet*, exit
1), and `evolvekit export` refuses to pick a best one (no combination has been chosen yet) but exports
one you name with `--candidate`. In a study a point is checked once it is picked: `study pick`
([picks of a trade-off](#picks-of-a-trade-off)).
`study rerank` reorders the finished run under any goal ([re-ranking](#re-ranking-a-finished-study)).

**What the score is good for, on two made-up problems** (`benchmarks/tradeoff_toys.py`: two and
three measures, a curve that bends inwards everywhere and is known, 160 runs; seeds and numbers in
its docstring, a test re-runs part of it). Without noise the score reaches the bend, by
which a mean bend gap of at least −0.03 with two measures and −0.035 with three is meant: how far the
combination that comes closest to the middle of the curve is ahead of it (behind: below 0) on the
measure where it is least so. Its gap is −0.0141 ± 0.0013 and −0.0226 ± 0.0016, and a weighted sum's
in its place −0.0374 ± 0.0030 and −0.0420 ± 0.0025 (three measures over ten seeds). It does not find
more of the trade-off: the weighted sum covers as much area or more, because two good ends cover most of it (two measures 84.3 ± 1.6 % against 75.9 ± 1.3 %;
three, over ten seeds, 51.5 ± 5.1 % against 41.8 ± 3.2 %) and its arms are longer (two: 95.8 and
94.7 % of the best against 86.8 and 85.8 %; three, over ten seeds: 92.7, 86.0 and 81.8 % against 86.2,
74.3 and 64.8 %). With noise (0.03, the sd of one run's log cost, not repeatable), over 30
seeds asked before any of them was run, the score's bend gap is ahead of the weighted sum's, paired by
seed, by +0.0229 ± 0.0035 with two measures (28 of 30), and by +0.0065 ± 0.0032 with three (21 of 30):
2.0 standard errors, weak evidence of a small difference (the first ten seeds, 0 to 9, had shown
neither: +0.0091 ± 0.0095 and +0.0004 ± 0.0042). With three measures the score's gap there,
−0.0340 ± 0.0023, cannot be told from its bound, and the weighted sum's arms are longer there too (by
7.0 ± 1.4, 11.0 ± 3.8 and 11.9 ± 4.1 points). All of it is
said of these two problems, and not of trade-offs in general.

### The problem description, in named sections

`problem.description` is prose and stays prose. Three optional fields beside it
are *structure*, and each becomes its own heading in the cacheable half of the
system prompt:

```yaml
problem:
  description: |
    ...what the problem is, what the fixed part does, how it is scored...
  tools:
    - >
      repair(centers, radii) -> (centers, radii): the referee, callable from
      your block. sum_radii(repair(c, r)) is exactly the score that
      arrangement would earn, so you can score your own moves.
    - >
      deadline(seconds) and expired(when): the stop condition for a
      time-bounded loop. Write `until = deadline(TIME_BUDGET_S)` once and
      `while not expired(until):` around your search.
  constraints:
    - Standard library only, and no numpy.
    - Stop at TIME_BUDGET_S. The stage timeout is a hard kill, not a curve.
  what_counts_as_new: >
    A new candidate ends up with a different arrangement of the 26 circles.
    Re-typing the same grid with different literals produces the same 26 radii
    and is worth nothing.
```

`tools` is what the evolve block may call or rely on — helpers in the fixed
part, time-budget constants, allowed imports. `constraints` is what it must
not do. `what_counts_as_new` is the problem-specific half of a sentence the
framework can only say generically: the behavioural filter below can tell a
model that it re-expressed the same rule, but only the problem's author can say
what a genuinely different rule *looks like* here. Bin packing's answer is
"only a change to which bin wins is a change, because the skeleton takes the
argmax"; circle packing's is "a different arrangement of the 26 circles".

Both accept a YAML list or a `|` block. All three come from the config, so the
prompt's stable prefix stays byte-identical across a run and prefix caching
keeps working. An unset field renders nothing at all — no empty heading, no
"none".

**These exist because of the second circle-packing run.** Fifteen candidates,
every one of them a hand-placed arrangement scoring 1.82–2.48 against a 2.54
seed, including the Sonnet big step, which reproduced the seed's own 5×5 grid.
The skeleton had offered `deadline()`, `expired()` and `TIME_BUDGET_S = 2.0`
from the first commit, and the evolve block's docstring even mentioned them.
Nothing in a place the model would land said *use them*. The example now says
so under its own heading, in as many words, with a five-line sketch of the
perturb / repair / accept loop.

### Evaluator notes: what the KPIs cannot say

A command stage's output JSON may carry a `text_feedback` string beside its
`kpis`:

```json
{
  "kpis": {"excess_pct": 5.871, "priority_errors": 0},
  "text_feedback": "or_like: 5.913% excess over L1 across 12 instance(s)\nweibull: 5.808% across 8\nworst single instance: full-or-8 at 8.571%"
}
```

The framework truncates it to 2,000 characters, keeps it per stage on the
candidate (`feedback`), and puts the parent's **deepest non-empty** note into
the next prompt as an `## Evaluator notes` section directly under the score
breakdown, bounded again to twenty lines. Deepest, because the proxy stage's
note is about five instances and the full stage's is about twenty. Both bounds
are the framework's rather than the evaluator's: the size of a run's prompts
must not depend on how chatty somebody's evaluator is feeling.

Stage artefacts are the single most useful thing a prompt can carry, and
before `text_feedback` existed the loop only had them for stages that
*failed*. A vector of numbers is a poor channel for "you are losing on the
Weibull instances and winning on the uniform ones" and a hopeless one for "you
used 0.02 % of your time budget". Both example evaluators emit something worth
reading:

| Example | What it says |
|---|---|
| bin packing | excess split by distribution, the worst single instance by name, where the rule sat between the tightest and emptiest feasible bin, and any `priority()` incidents |
| circle packing | minimum pairwise gap after repair, how many circles are pressed against a wall, and **what fraction of `TIME_BUDGET_S` the candidate actually spent** — with a sentence naming the fix when that fraction is under 5 % |

### Stochastic evaluators: `seeds: N`

A command stage may declare `seeds: N` (default 1) alongside a `{seed}`
placeholder in its command:

```yaml
- id: full
  kind: command
  command: "{python} evaluate.py --candidate {candidate} --inputs {inputs} --out {out} --seed {seed}"
  inputs: [full]
  timeout: 9000     # per run, not per stage
  seeds: 3
```

The stage then runs three times with `{seed}` as 0, 1, 2 — each under its own
`timeout`, each writing its own output file. Scalar KPIs are averaged, vector
KPIs are averaged element by element, the **first** run's `text_feedback` is
kept (three notes about one program is three times the prompt for one fact),
and the spread of each KPI is recorded as `kpi_cv`, a coefficient of variation,
on the outcome, the result and the candidate row. It is never scored: the
search ranks by the mean, and `kpi_cv` is there so a human can see when the
mean was a coin toss. The first failing run ends the stage and the failure names
the seed it happened on — a mean over whichever runs survived would report a
number the candidate never achieved.

`seeds: N > 1` without a `{seed}` placeholder is a config error, because N
identical runs is N times the bill for one sample.

**The run's noise estimate: `work/noise.json`.** Every command stage's outcome
adds to one estimate the whole run shares, per stage (and per hold-out, as
`<stage>/private`) and per measure: each candidate with two or more runs
contributes its own sample variance over its seeds, and the estimate is their
pool (per element for a per-instance list, in that list's own units; under
`normalize: baseline` the objective's is in percent of the seed, its
`_per_instance` list's raw). A candidate that failed, was raced out or was
abandoned contributes nothing. The file is saved after every generation and read
back on resume; a run written before it starts with no noise. It carries
`"schema": 2` (each candidate's per-seed runs, for the paired estimate below);
a file of another schema is no noise.

*Is the evaluator repeatable?* Once per run and per command stage, after the
seed has passed that stage, and only when the stage's command has a `{seed}`
(a screen as well as the final stage): the seed is run
**once more on seed 0**, with the cache bypassed (a lookup would read the first
run back), on the instance whose seed run took the median time (without
`instances`, on the whole input set). If every measure equals the first run to
`evaluate.signature_digits` (the ones in `evaluate.signature_ignore`, a run
time, left out), the stage is *repeatable*: same program, same seed, same
numbers. Every candidate runs on the same seeds, so on such a stage what matters
is how far two candidates' *difference* on matching seeds moves, not how far
the seeds spread: the noise a comparison reads is the **paired** one — the
two-way (candidate × seed) residual over every candidate that ran the stage's
seeds, the seed's own runs included: each run minus its candidate's mean,
minus that seed's mean over the candidates, plus the grand mean, with
(C − 1)(S − 1) degrees of freedom for C candidates on S seeds. That is the
noise of one side (half the residual variance of a difference); every
candidate's own level and every seed's own effect drop out, so the estimate
sharpens as candidates come in (`work/noise.json` keeps each candidate's
per-seed runs). At `seeds: 1` it is 0: a repeatable evaluator is compared
exactly, as before. On a stage that is not repeatable (a wall-clock solver)
the noise is the across-seed one.

*When nothing replicates* (`seeds: 1`, not repeatable): the same check also
runs the seed on **seed 1**, one more run in all, and the three runs of the
seed on that instance calibrate the noise: their relative spread is taken to
hold on every instance, independently, so one run of the stage has variance
`cv² · Σ seed_mean_i² / M²` over the M instances. Three runs are two degrees of
freedom, so a calibrated noise is quoted to **one significant digit** ("about
2 %"). The first candidate with replicates of its own replaces the calibration;
on a repeatable stage it is measured and reported (`sd_across`) but never read.
The extra runs are not evaluations of the search (no `eval_started` /
`eval_finished`, not cached, not counted against `budget.max_full_evals_per_day`); the run logs one
line per stage (`noise: the seed run again on i2: one run varies by about 2 %
(the search's comparisons allow for it)`, or `… the evaluator gives the same
numbers for the same seed (comparisons are paired by seed)`; for a stage before
the final one, `noise at stage <id>: …`) and the event log one
`noise_checked`. A failed extra run is logged and leaves the stage unmeasured.
Until a stage's repeatability is measured, its behaviour twins are compared by
the exact fingerprint: a screen that is deterministic per seed has an
across-seed spread that is the seeds', not noise.

*No `{seed}`*: with `seeds: 1` nothing is run again and the noise is 0 —
every comparison is made as if the evaluator were exact, which is how every
rule read before this estimate existed. (`seeds > 1` without `{seed}` is a
config error, above.)

*Few degrees of freedom.* The estimate is read as it is from the first
candidates on — two degrees of freedom after a calibration, or from the seed's
own runs at `seeds: 3` — and every rule that reads it allows for how little
that is: its normal quantile becomes Student's t at the same tail probability,
with the estimate's degrees of freedom (across seeds Σ(nᵢ − 1) over the
candidates pooled; paired (C − 1)(S − 1); a calibration 2). Each rate quoted
below then holds whether the noise rests on three runs or three hundred: an
equal candidate is kept out by the veto in about 8 % either way, not 15 %, and
a true twin is caught in about 84 %, not 70 %. It is shown by `status` (`progress.noise`) and
[`preflight`](#before-you-spend-anything-preflight). Each rule that reads the
estimate says so in its own section and is listed here:

- the hold-out veto's margin ([The hold-out penalty](#the-hold-out-penalty));
- behaviour twins on a stage that is not repeatable
  ([The novelty filters](#the-novelty-filters--structural-near-and-behavioural),
  *Behavioural*): within the noise of a candidate of an earlier round that scored at
  least as well, instead of equal to nine digits;
- the race's margin ([One run per instance](#one-run-per-instance-instances-workers-retries),
  `race`): at least twice the objective's relative noise of one run, read at
  fixed looks;
- promotion's noise band beside `top_k_per_generation`
  ([How it works](#how-it-works), *Promotion past a cheaper stage*): every
  candidate within twice one candidate's score noise of the k-th, capped at `2k`;
- the automatic `stop.epsilon` ([Adaptive breadth](#adaptive-breadth),
  *What counts as an improvement*): half one finished candidate's score noise;
- the archive's elite rule ([The archive](#the-archive)): a challenger takes a
  cell when it beats the elite by more than one finished candidate's score noise.

**Re-evaluating the best: `search.reevaluate_best_every`.** The best of a
noisy run is selected *because* it measured high, so part of its lead is luck:
the best of eight equal candidates, one run each, measures about 1.4 run-sd
above the truth. With `search.reevaluate_best_every: N` (default `0`, off),
after every N-th round the archive's best runs **once more at the final
stage**, on the public inputs only (no hold-out run, no race), on a fresh seed:
`2000 + k`, k the run's re-evaluations so far — never one of the final
check's seeds (1001 … 1012) and never one the search runs a candidate on. Its
runs are then pooled: with n the runs its value stood for (the stage's `seeds`
at first), every measure and the score become `(n · old + new) / (n + 1)` (the
score is the mean of the runs' scores, not the score of the pooled measures),
the public score follows, the ranking score is recomputed with
`evaluate.holdout_penalty`, the hold-out veto is applied after, and the row's
`replicates` counts the runs (`n + 1`). After three re-evaluations the lucky
lead above is a quarter of what it was (a seeded simulation: 0.35 run-sd). Every
view reads the pooled value — the archive (every member re-placed by the elite
rule, where `replicates` counts), the run's best, `status`, the leaderboard,
`export`, `confirm --candidates best|top:N`, a study's exports and final check,
and the app. **A re-evaluation is never search progress.** The round it was
made in is judged by what its own candidates measured; then the stop policy's
bar becomes the pooled best, down (a lucky best regressed: a real gain has to
clear the lower bar) or up (an unlucky one), with `stop.patience`'s flat count
and the big-step counts left as they are. The economics series (and so the
stop rules, `status`'s rounds and the dashboard) reads it the same way: from
the round a re-evaluation was made in, the best is the pooled value, not an
improvement either way, and earlier rounds keep the values they had. The hold-out
veto's reference stays the starting point's hold-out score as first written,
even when the starting point is the best that is run again. The Study page's
Overview chart shows a re-evaluated best with its pooled value, where it first
finished; *Cases* draws its own evaluator runs. `runs.jsonl` keeps the row as it was written; each re-evaluation is one
row of `reevaluations.jsonl` beside it (`id`, `generation`, `seed`, `stage`,
`prior_runs` — the n above —, `kpis` and `score` of the new run alone,
normalised against the run's reference like any other, and `at`), read back on
resume. The new run joins the candidate's own runs in the noise estimate when it
has some (`seeds > 1`); at `seeds: 1` it adds nothing there (its first run was
selected as the best, and paired with a fresh one would overstate the noise —
about 1.7 times the variance for the best of eight). A limit: at `seeds > 1` the
merged entry overstates it a little too, since the best's mean was selected
(about 11 % in the variance, 5 % in the sd, for the best of eight at `seeds: 3`).
The noise is saved before the row is written, and `noise.json` names each run
it pooled (`pooled`: `"<id>@<seed>"`), so a run that died between the two makes
the same run again on resume without counting it twice in the noise. When a
run has re-evaluations, every view ranks every row with the run's
`evaluate.holdout_penalty`, the pooled ones and the others alike.

What it costs: one final-stage run per N rounds, counted against
`budget.max_full_evals_per_day`; skipped, with a line in the run log (`the best
… was not run again on seed …: why`), when the cap is reached, the run is
stopping, or less of `budget.max_hours` is left than one run of the seed took.
It needs a final command stage with `{seed}` (a config error otherwise) and is
not available on a source tree (`problem.tree`). `confirm` warns when it is
given one of the seeds a best was re-evaluated on, as for the search's own.

### One run per instance: `instances`, `workers`, `retries`

A classic stage hands the evaluator a whole input set and gets one JSON object
back; what happened on which instance stays inside the evaluator. For a solver
with a test set — and above all for a slow, time-limited one — list the
instances on the stage instead, and let the command solve **one**:

```yaml
- id: full
  kind: command
  command: ./solver --instance {instance} --seed {seed} --time-limit 600 --out {out} {params}
  instances: ["data/*.vrp"]        # a pattern, a list of files, or names the solver resolves itself
  seeds: 1                         # runs per instance
  timeout: 700                     # per run
  workers: 3                       # runs in flight at once
  pin_cpus: [2, 4, 6]              # one logical CPU per worker
  retries: 1                       # run a crashed or timed-out run once more
  normalize: baseline              # the default; `none` for the plain mean
  race: {after: 4, margin_pct: 1}  # optional: stop a candidate that is clearly behind
```

The stage is then run once per instance and seed, each run a process of its
own, and the framework knows what it could not know before:

- **Parallelism that does not distort the objective.** For a time-limited
  solver `workers` is a statement about the *score*: two runs sharing a core
  each get less done in their time limit than one would alone. `pin_cpus` gives
  every worker a logical CPU of its own (on a machine with simultaneous
  multithreading, name one per *physical* core and leave a core to everything
  else); the whole process tree of a run is pinned from its first instruction.
  The CPUs are checked against the machine when the stage is about to run, not
  when the config is read, so a config written for a bigger machine still loads
  and fails only if you run it; a run that cannot be pinned all the same says
  so on stderr instead of silently sharing a core.
  The pool spans the generation, not one candidate — six candidates on ten
  instances are sixty runs for three workers, and no worker idles while another
  finishes a candidate's last instance. `preflight` warns when there are more
  workers than physical cores. Measure, do not guess: run 1, 2, 3 … copies of
  your solver side by side and stay where the per-run throughput is still flat.
  **And leave the machine alone while it runs.** Pinning keeps other work off
  the solver's cores; it does not keep it from slowing them down — on a laptop
  all cores share one power budget, and a test suite pinned to the one *free*
  core cost three pinned solver runs 15–30 % of their iterations. Every
  evaluator run therefore records `host_busy`, the share of all logical CPUs
  that were busy with *anything* while it ran; `status` and the dashboard say
  how many runs shared the machine with something the run's own workers do not
  explain (Windows and Linux; elsewhere nothing is recorded or flagged). Runs
  shorter than 5 s are not judged: over a fraction of a second, starting the
  process says more than the machine does.
- **A failure with an address.** A crash is *this* instance, *this* seed, *this*
  attempt, with log files of its own (`work/stage_out/<id>.<stage>.<instance>.seed0[.try1].*`;
  when two instance names would make the same file name, such as `a b` and `a_b`,
  every instance's position in the list is appended: `a_b-0`, `a_b-1`).
  With `retries: 1` it is run once more before the candidate's stage fails —
  the right setting for a solver that crashes once in a hundred runs — and a
  candidate that has failed for good stops costing anything: its remaining
  runs are never started. `status` and the dashboard list the failure with its
  instance and say when a retry went through.
- **Every instance has the same say.** The plain mean over instances is a mean
  over *scales*: one instance with ten times the cost of the others decides the
  search by itself. With `normalize: baseline` each instance counts as a
  percentage of what the seed candidate — the defaults — reached on it. The seed
  scores exactly 100, a candidate that is 2 % better on every instance scores
  98, and the improvement the dashboard shows is that percentage. The divisor
  is fixed for the whole run (kept in `work/reference.json`, so a resumed run
  uses the same one): it is a weight, not a measurement, and a lucky baseline
  run shifts where 100 lies but never which of two candidates is ahead. The
  plain mean stays available as the KPI `<objective>_raw`.
- **A candidate that is clearly behind stops costing** (`race`, off unless
  configured). Every candidate is measured on the same instances in the same
  order, so after `after` of them a candidate can be compared with the best so
  far *on exactly those*. The race reads at fixed *looks*: after `after`
  instances, then every quarter of them (⌈n/4⌉), never at the last one — with
  `after: 4` of ten, after 4 and after 7 — and each look once per candidate, so
  a later seed's run or a parallel worker landing in between never reads the
  same look twice. Further behind than the margin at a look, and it is raced
  out: its remaining runs are never started, it keeps the score of the stage
  before, and it does not compete — the standing of a candidate that was not
  promoted, not of one that failed. With ten-minute runs, `after: 4` of ten
  instances saves an hour of solver time per losing candidate. The margin is
  the largest of three: `margin_pct`; the run-to-run noise term
  `100 · t_ν(0.9975) · √2 · cv/√m` percent at a look over m cases — the 99.75 %
  quantile of the mean ratio's noise, 0.25 % a look (`cv` the objective's
  relative noise from [the run's estimate](#stochastic-evaluators-seeds-n),
  measured by the run, ν its degrees of freedom; about 2·cv at m = 4 with the
  noise well measured; 0 without an estimate, which leaves `margin_pct`); and twice
  the standard error of the per-case differences seen so far, shrinking to
  nothing as the last cases come in (the factor √(1 − m/n) over the m of n
  instances compared). The race asks whether a candidate is behind *on this
  stage's own cases* — their mean is its score — so those n cases are the whole
  population. At `seeds > 1` a candidate's first cases are its seed-0 runs,
  and they are compared with the incumbent's own values **on the same seeds**
  (`work/incumbent.json` keeps them per seed), so on a repeatable evaluator the
  seed's own effect is the same on both sides and the paired noise is the right
  one; an incumbent file from before that keeps only its means over its S
  seeds, and the race then reads the across-seed noise scaled by
  √((1 + 1/S)/2). With 2 % run noise, a candidate exactly as good as the
  incumbent is raced out in under 1 % of runs against a fresh incumbent (about
  0.5 % with the noise well measured, 0.2 % on a calibration's three runs, and
  none in 4000 on a repeatable evaluator at `seeds: 3`), and in under 3 %
  against the best of eight (about 2.7 %; 0.8 % calibrated), rising to about
  7 % against the best of 50. One that trades cases (per-case differences of
  3 %, no run noise) and is not behind on the mean over the stage's cases is
  raced out in about 3 %; over all such candidates the rate is about 19 %,
  nearly all of them really behind on the stage's cases. A candidate 5 %
  behind is stopped in about 97 % with the noise well measured. At `seeds: 1`,
  where the noise rests on the seed's three runs, the race can only stop large
  deficits: 5 % behind is stopped in about 11 %, 10 % in about 36 %, 20 % in
  about 82 %. The reason names the margin it used, and the `raced_out` event
  the `looks`. The baseline always finishes (it is the yardstick),
  so does the first candidate through a stage, and the best so far is kept in
  `work/incumbent.json` for a resumed run. `confirm` never races. `after` must be
  below the stage's number of instances — a candidate with nothing left to run
  cannot be raced out — and `preflight` and `run` warn when it is not.
- **A per-instance picture without a list KPI.** The dashboard's per-instance
  card, the noise estimate and the paired "is this more than the dice?" verdict
  are built from the runs themselves — paired by instance and seed, in percent,
  so a large instance and a small one count alike.

| A generation in progress: runs done of planned, two retries in flight | Where the best wins and loses; every failure with its instance |
|---|---|
| ![A per-instance stage in progress](img/dashboard/per-instance-live.png) | ![Per-instance comparison and failures, dark](img/dashboard/per-instance-dark.png) |

`private_instances` is the hold-out counterpart (`private_inputs` for a
per-instance stage); its baseline is the seed's own hold-out run. Every other
scalar KPI a run reports is averaged the same way (seeds within an instance,
then instances), and reaches the behaviour signature as `<kpi>_per_instance`.

### The novelty filters — structural, near, and behavioural

Three of them, because a child can repeat itself in three different ways.

**Structural**, before a child is evaluated. Its block is parsed, stripped of
docstrings and comments, the names it binds (arguments, assignment and loop
targets, nested defs) canonicalised to `v0, v1, …`; builtins, the skeleton's
helpers and imports keep their names, so `max` and `min` are different
programs; and the result hashed. A child whose hash matches its parent's is a
**no-op**; one that matches any archived candidate is a **duplicate**. Both are
written to `runs.jsonl` with `rejected: true`, a `reject_reason` naming the
twin and a `twin_id`, and neither enters the archive, the parent pool, or the
evaluator.

With `search.novelty_retry: true` (the default) the model gets exactly one
re-prompt — "that was identical to `<id>`; propose something different" — before
the child is written off.

**Near-duplicate**, between the structural hash and the evaluator. The exact
hash is all-or-nothing, and the second real run kept paying full evaluations
for children that were an earlier candidate with one constant moved — a
different AST dump, a different hash, and nothing new. So a *similarity* gate
sits in front of the cascade:

```yaml
search:
  novelty:
    near:
      method: local       # local | embedding | off   (default: local)
      threshold: 0.97
      # model: text-embedding-3-small   # embedding only; defaults to models.embed.model
```

| Method | How | Cost |
|---|---|---|
| `local` (default) | cosine over the 3-grams the change added and removed (child versus parent, node types of the canonicalised AST). Adding a branch to a long block is not a near twin of that block; making the same change another child already made to the same parent is. A change that moved nothing but constants is near its parent at **1.00**. A change that moved no node type but swapped a name (`max` for `min`) is near nothing. | nothing: no call, no key, no dependency |
| `embedding` | cosine over vectors from `Provider.embed`, for when a semantic judgement beats a syntactic one | one embedding call per new block, billed |
| `off` | — | the Phase B behaviour |

**A near-duplicate is never rejected.** It gets the same single re-prompt a
structural duplicate gets — "closest to `<id>` at similarity 0.98", then
"change the decision rule, not the constants" when the twin is its parent (only
constants moved), or "`<id>` already made this change — try a different one"
when another candidate made the same change — and if the retry is *still* near,
the child is **evaluated anyway** and flagged: `novelty: "near"`,
`near_twin_id`, `similarity`. That asymmetry is deliberate. Run 2 found nothing at all in twelve
novel samples; a filter that can starve a twelve-sample search is worse than one
that occasionally pays for a cousin. The counts appear in the run summary,
`status`, and both leaderboards, separately from the rejections, because a
near-duplicate costs an evaluation rather than wasting one.

`param_lhs` skips the gate entirely: varying constants and nothing else is that
operator's whole job, and calling its output a near-duplicate would be a
category error.

**Behavioural twins become dead ends in every later prompt.** A twin first
leaves a one-off note for its own parent; it also adds a one-line fingerprint
(its last line of code, the parent it came from, the program it matched) to an
"Already tried" section that every subsequent prompt carries, capped at the six
most recent. The second real Phase C bin-packing run is why: nine twins of
best-fit from four different parents — `** 0.9`, `sqrt`, `+ 0.01 * b`, tie-break
epsilons — each a re-scaling that cannot change which bin wins. The list
survives a resume (it is rebuilt from `runs.jsonl`).

The `embedding` method needs a third model slot. `openrouter` and `azure`
implement `embed()` through the OpenAI embeddings API; `fake` returns
deterministic hash-seeded vectors; `claude-cli` has no embeddings endpoint and
says so, and `load_config` rejects that combination before a run starts rather
than three generations in:

```yaml
models:
  embed:
    provider: openrouter
    model: text-embedding-3-small
    price_in_per_mtok: 0.02     # only the input price is ever read
```

Every embedding call lands in `usage.jsonl` as an `operator: "embed"` row with
its tokens and its USD, so the budget guard, the totals and the economics
series all pick the spend up without knowing embeddings exist.

**Behavioural**, after every *command* stage. The stage's KPIs are rounded to
`evaluate.signature_digits` significant digits (default `9`), the KPIs named in
`evaluate.signature_ignore` (default `[runtime_s, complexity, static_problems]`
— anything timing- or size-related) and those in `evaluate.kept_kpis` are
dropped, and what is left is hashed into a **behaviour signature**. If any
candidate in the run, the seed included, has the same signature at the same
stage, the child is a **behavioural duplicate**:
`rejected: true`, a `behaviour_twin_id`, and `reject_reason: "behavioural
duplicate of <id> at stage <stage>"`. Its KPIs and its score stay in
`runs.jsonl` for the record, but it is not promoted to the next stage, it never
enters the archive's elites or the parent pool, and the parent's *next* prompt
carries a one-line artefact saying the previous child re-expressed the same rule
rather than changing it. A list-valued KPI (the example evaluator emits
`bins_per_instance`) is folded into the signature element by element, so the
fingerprint is per-instance rather than per-mean; an evaluator that emits only
scalars is unaffected.

*On a noisy evaluator* a fingerprint is no use — a different random restart, a
solver that stopped a microsecond later, and the eighth digit has moved — and
fewer digits are no answer either: three significant digits call two
candidates 0.3 % apart twins under a 0.1 % noise, and 1.5 % apart novel under a
2 % one. So on a stage whose evaluator was measured **not repeatable** (the
seed run again) and that has a
[noise estimate](#stochastic-evaluators-seeds-n) (`work/noise.json`), a child is
a twin of an earlier candidate when every measure the evaluator reports — per
case on a stage with `instances` (the `<kpi>_per_instance` values, in the
evaluator's own units; nothing derived, no percent of the seed), every scalar
and list otherwise, minus `signature_ignore` and `kept_kpis` — is within
`c · σ̂ · √(2/seeds)` of that candidate's, **and** that candidate scored at
least as well at the stage. It is then a twin *of the best such* (ties: the
first seen). A child within the noise of everything it resembles but ahead of
all of it is evaluated: on a noisy stage that is the only way to find out
whether it is better, so a child is stopped only when it measures no better
than something already paid for. A child is compared only with candidates of
**earlier rounds**: two children of the same round are never each other's
noise twin, so which of them was evaluated first decides nothing (with
parallel workers that order is arbitrary), and promotion's noise band sees
every child of the round the rule kept. A round's children become targets for
the next round's; a resumed run rebuilds the same targets from the rows'
`generation`. Within a round a child is still the twin of one that reported the
same numbers, as measured (nine digits): an exact duplicate behaves alike in
any order.

- `σ̂` is one run's noise of that measure (per case: that case's); where a
  case's is unknown — a calibration measured one case — the relative noise
  times the value. A measure with no noise (a `vehicles` count beside a noisy
  `cost`) must be equal at `signature_digits`; one missing on either side, or
  a list of another length, is never a twin.
- `c` is √2 for one noisy number with a well-measured σ̂ (the margin is then
  `2·σ̂/√seeds`) and grows with their count (about 2.4 for ten), so that a true
  twin is caught at least about **84 %** of the time however many cases the
  stage has; at `2·σ̂` per case, ten cases would catch one 18 % of the time.
  σ̂ is estimated, so `c` is Student's t quantile at the same probability with
  σ̂'s degrees of freedom: one number is then caught in about 84 % on a
  calibration's two degrees of freedom too, and ten cases whose noise is one
  calibrated estimate in about 94 % (measures whose noise is one estimate
  miss together, which is why the catch is *at least* 84 %).
- A real difference of four noise sd (twice the margin) is still called a twin
  about **8 %** of the time when σ̂ is well measured — but only one that
  measured no better than what it resembles: a real *gain* is never a twin
  (the "scored at least as well" guard; none in 10 000 trials of a gain of
  four run-sd on ten cases under a calibrated noise). On few degrees of
  freedom the margin is wider, and where many numbers share one estimate they
  move together: on a calibration's 2 degrees of freedom and ten cases, a child
  that trades cases — four run-sd better on half of them, four worse on the
  rest, at an equal true score — is a twin in about **71 %** of trials, and an
  equal child in about 47 %. More replicates (`seeds: 3`, or more candidates
  with their own runs) narrow the margins.
- Where many earlier candidates sit close together, a child truly one run-sd
  better than all of them is evaluated about 95 % of the time at `seeds: 3`
  (about 84 % at `seeds: 1`), with the noise well measured. When those candidates' own scores are noisy, the
  luckiest of them can measure above a better child, which then counts as its
  twin far more often; that is selection on measured scores, not this rule.

On a **repeatable** evaluator (same program, same seed, same numbers, which the
seed run again establishes) two programs that behave alike give equal numbers
on the same seeds, so the nine-digit fingerprint stays the rule, as it does
with no noise estimate. Every candidate's fingerprint and compared numbers,
with its stage score, are kept (`behaviour_signatures`, `behaviour_values` on
its row), so the seed is a twin target under either rule and a resumed run
compares with what its rows kept; a row written before `behaviour_values` is a
target by its fingerprint only. `evaluate.signature_digits_stochastic`, the
three-digit rounding this replaces, is a config error.

`search.novelty.behavioural`: `on` (default) checks every command stage, `off`
none. `auto` does not check a stage with `seeds > 1` while it says nothing a
twin could be judged by — its noise is still 0 and it is not known to be
repeatable — but keeps what each candidate did there, so the check starts,
seed included, once the seed run again or the runs' spread has said; the noise
rule itself waits for the seed run again to find the stage not repeatable.

That last filter exists because of the 2026-08-22/23 run: five paid children
were monotone re-expressions of best fit — `-(b - item) ** 1.01`, `item - b`
and friends — which the AST filter passes and which score the seed's score to
the last digit. All five were promoted to the full stage and entered the
archive. On this example that costs milliseconds; on the VRP target problem a
full-stage evaluation costs hours.

`status`, the run summary and both leaderboards report the three rejection
counts as `rejected: N (x no-op, y duplicate, z behavioural)` and the flagged
near-duplicates on a line of their own. In the first real run about 40 % of the
paid calls bought nothing; that is the number these are here to drive down.

### The hold-out penalty

The hold-out acts in two ways. By default only the first is on.

**The veto.** `evaluate.holdout_veto` (default `true`): a candidate whose
private score is below the **seed's** private score by more than a noise margin
does not compete. It is not ranked, archived or bred from, and its row carries
`competes: false` and `veto: "holdout below the seed's …"` with the seed's
value (and, when the margin is not 0, `"… by more than its noise margin …"`).
The leaderboard lists these candidates under its table, each with the `!` flag
— the flag and the veto are one condition — and counts them as "kept out by the
hold-out", apart from the candidates that did not finish; `status` and the
dashboard label them the same way. A row written before the veto existed is judged by it when
it is read back, by the resumed run and by every view alike.

The comparison is `private < seed's private − margin`. The margin is twice the
sd of one candidate's hold-out score as the run's noise estimate
(`work/noise.json`) gives it: `2 · σ̂/√seeds`, σ̂ the sd of one run of the
score and `seeds` the final stage's, the seed's own runs included. With
`score.weights` over several measures, σ̂ is the spread of the score's own
per-run values (Σ wₖ·xₖ of each run), so measures that move together, or
against each other, count as they do; where no runs were kept (a file from
before them) it is `√(Σ wₖ² σ̂ₖ²)` on the smallest of the measures' degrees of
freedom. A calibration keeps its three runs in order for every measure, so
there too the score's own three values give its noise (2 degrees of freedom).
When the
hold-out has no estimate of its own (it replicates nothing, e.g. at `seeds: 1`),
the public stage's noise stands in, rescaled by `|seed's private / seed's
public|` — only when both are non-zero and of one sign; otherwise the margin is
0. On a repeatable evaluator (same program and same seed give the same numbers)
the margin uses the paired noise, which is 0 at `seeds: 1`: the literal rule.
It is 0 with `score.levels`. One margin is computed per generation, read after
that generation's own hold-out runs, so early in a run the candidates' own
replicates are part of the estimate they are judged by. Every
row that finished with a hold-out score records the one it was judged with as
`holdout_margin` (`0.0` with no noise estimate; absent on rows from before the
margin, which are judged by the literal rule). The `!` flag follows the same
margin.

With the margin, a candidate exactly as good as the seed is kept out in about
8 % of cases, whether σ̂ is well measured or rests on the seed's three runs
(the margin's normal quantile is Student's t at σ̂'s degrees of freedom: on a
calibration's two, 1.57 times `2 · σ̂/√seeds`; with the normal one it was
15 %); without a noise estimate (σ̂ = 0, an evaluator with neither
`seeds: N` nor `{seed}`) the comparison is literal, and on a hold-out that
varies from run to run about half of them are. The 8 % is an average over runs:
the seed's hold-out score is one draw, so in one run the rate for an equal
candidate can be well above or below it. A candidate truly worse by three times
one run's sd is still kept out in about 99 % of cases at `seeds: 3`. When the
seed's own hold-out run failed there is nothing to compare with, and nobody is
vetoed. A resumed run reads the seed's private (and public) score back from
`runs.jsonl`: the last seed row's, and none when that row has none.

**The penalty.** `evaluate.holdout_penalty` (default `0.0`) defines the score
everything ranks by:

```
ranking = public − penalty × max(0, public − private)
```

The archive, parent sampling, the leaderboard and `summary.best` all use it. At
the default 0 the ranking score is the public score, so all of them order by
the public score. The raw `public_score`, `private_score` and
`generalization_gap` stay in the record untouched — the penalty changes what
wins, never what is reported. A resumed run computes the ranking score of every
row again with the penalty it is run with, so rows written under another value
do not put two scales in one order.

**Why the veto and not the penalty.** The 2026-08-22 failure was a winner that
improved the public set while its hold-out went backwards from where it
started. The veto catches exactly that, and the search learns one bit per
candidate from the hold-out: in or out. At a penalty of 1 the hold-out was a
continuous term of the fitness instead. The search selected on it for
generation after generation, until it was no longer held out, and
`generalization_gap` stopped meaning what its name says. A non-zero penalty is
still available — set it when you want the search to prefer candidates whose
hold-out keeps up with their public score — at that cost: the hold-out then
trains the search, and its score is no longer an independent check.

### Adaptive breadth

How many children a generation gets can be left to the run:

```yaml
search:
  children_per_generation: 3      # the starting point
  adaptive_children:              # absent by default
    min: 3
    max: 6
    grow_after: 2                 # flat generations before adding a child
    shrink_after: 1               # improving generations before giving one back
```

After `grow_after` consecutive generations without an improvement the breadth
grows by one, up to `max`; after `shrink_after` consecutive improving
generations it shrinks by one, down to `min`. The two counters are mutually
exclusive and each resets the other, and every generation logs the decision and
its reason:

```
gen 3  3 child(ren)  best=-5.61986  cells=4  spent=$0.0036
        breadth 3 -> 4 (grow: 2 generation(s) without improvement; ceiling 6)
gen 4  4 child(ren)  best=-5.37031  cells=5  spent=$0.0124
        breadth 4 -> 3 (shrink: 1 improving generation(s); floor 3)
```

This is TurboEvolve's K-adaptation, reduced to the smallest rule that keeps the
property worth having: breadth is worth little while the search is climbing —
one good child per generation is enough and the rest of the budget is spent on
also-rans — and it is the only way out of a plateau. `search.children_per_generation`
is the starting point, clamped into `[min, max]`; without the block, the
breadth is fixed and nothing is logged.

*What counts as an improvement.* An improving generation is one whose best
beats the run's best by more than `stop.epsilon`; every other generation is
flat, for `adaptive_children`, `stop.patience`, the economics series' "USD
since improvement" (and so `stop.max_usd_since_improvement`) and `status`'s
patience count alike. The run's best
moves only on an improvement: a step inside epsilon leaves the bar where it was
(no ratchet), so slow steady progress adds up: with an epsilon of 0.5, a best
of 1.0, then 1.3 (flat), then 1.6 (an improvement over 1.0).

In a run that trades measures (`evaluate.score.measures`) no score compares
across generations, so a generation is flat when it added no combination to
the trade-off beyond the noise (`curve_changed: false` on its event; *a
trade-off study settles*, [below](#a-study-from-the-command-line), says when).
The plateau, `adaptive_children`, the spacing of the big steps,
`stop.min_big_steps` and `stop.patience` read that one count; `stop.epsilon`,
`stop.target` and the economics rules are refused. The patience stop says
`stop.patience reached: no combination added to the trade-off for 5 generation(s)`.

```yaml
stop:
  epsilon: null      # the default (absent means the same): automatic
  # epsilon: 0.001   # an explicit number is used as it is
```

Automatic is `max(1e-6, 1e-9 × |best|, half the noise of one finished
candidate's score)`: with no noise estimate (see
[Stochastic evaluators](#stochastic-evaluators-seeds-n)) it is `1e-6`, the old
default. On a noisy final stage, a generation whose best is exactly as good as
the run's best, both measured once with noise sd σ, reads as an improvement in
about 36 % of generations instead of 50 %, whether σ is well measured or
estimated from the seed's three runs (the half is widened to Student's t at the
estimate's degrees of freedom: 0.58 σ̂ on a calibration's two). The noise is that of the public
score: with `evaluate.holdout_penalty > 0` and a candidate whose hold-out falls
short of its public score, its fitness also carries the hold-out's noise, so
its real noise differs from the one this rule and the elite rule read. On a resumed run the recorded
generations are replayed with the noise as it is when the run resumes, each
against the best it had then (the `1e-9 × |best|` term as in the live round).
`stop.target` is checked against the generation's best itself, not the gated
best: a target reached by a step inside epsilon is reached. The patience stop
says the epsilon it used: `stop.patience reached: no improvement > 0.25 for 5
generation(s)`.

### Economics: USD per unit of improvement

`evolvekit/economics.py` projects `runs.jsonl` and `usage.jsonl` into one point
per generation. It is a pure view — no state, no calls — and it is what answers
the question neither real run could answer while it was running. Run 1 paid
$0.83 for +0.345; run 2 paid $0.83 for nothing. That difference is a ratio, and
a ratio needs a denominator per generation.

Per generation: cumulative USD and calls, the best *ranking* score so far, the
delta, the USD spent since the best last moved, and the gain per USD over a
sliding window `W`. It appears in three places — a compact table under the
markdown leaderboard, a dependency-free inline-SVG chart of best score against
cumulative USD in the HTML dashboard (one dot per generation, improving ones in
the warning colour, generation ticks under the axis), and the tail printed by
`run` and `status`:

```
 gen  calls      cum $         best      d best  $ since imp     $/unit (w3)
----------------------------------------------------------------------------
   0      0     0.0000       -5.871           .       0.0000         no gain
   1      4     0.0011     -5.61986     +0.2511       0.0000    $0.0044/unit
   2      9     0.0024     -5.61986           .       0.0013    $0.0097/unit
   3     13     0.0036     -5.61986           .       0.0025    $0.0145/unit
   4     18     0.0124     -5.37031     +0.2495       0.0000    $0.0452/unit
```

Two stop rules read the last point of that series. Both are off by default:

```yaml
stop:
  max_usd_since_improvement: 0.30    # patience, denominated in money
  min_gain_per_usd:                  # score units per USD over a window
    window: 3
    threshold: 0.5
```

Neither may fire until at least **one big step has applied since the last
improvement** (its reply parsed into a candidate; a reply that never did is not
counted). A plateau's first answer is the strong model, not the exit — a guard
like the one `stop.min_big_steps` puts on `stop.patience`, hard-wired to one
here; `stop.min_big_steps` counts big steps tried, applied or not. In a run
that takes no big steps (`big_step_every: 0`, or no model) the guard does not
apply. `stop.patience` still wins when both would fire, so the reason printed
is always the first one that became true.

`stop.min_gain_per_usd.window` also sets the window the whole series is
computed over; without it the window is three generations, which is
TurboEvolve's stagnation window and the same judgement for the same reason.

### The meta-scratchpad

Every `search.scratchpad_every` generations (default 5, `0` turns it off) the
small model is shown the current elites' change summaries and score lines — never
their source — and asked for at most 40 lines of lessons. The result is cached
in `<run_dir>/scratchpad.md` and pasted into every prompt body until the next
refresh. With the parent's ledger of what was tried on it, it is the only part
of the prompt that carries memory across generations, which is exactly why it
is capped in lines.

### Sharing one config between two runs

A config may declare `extends: <path>` — a sibling YAML it folds itself onto.
Mappings merge key by key; anything else replaces outright, and an explicit
`null` clears an inherited mapping (`options: null` drops the base file's fake
provider options). Relative paths such as `problem.skeleton` always resolve
against the file you *loaded*, so a base and its variant belong in the same
directory.

`examples/binpacking/evolvekit.claude.yaml` is the whole point: it is the same
example run through a real backend, so it declares `models` and `budget` and
inherits `problem`, `evaluate`, `stop` and `search` from `evolvekit.yaml`. The
Phase B evidence run was bought against a *stale copy* of that file — no
hold-out penalty, no crossover, no archive descriptors — and the run silently
searched a Phase A landscape. `extends` makes that impossible, and
`tests/test_config.py` asserts the three shared sections parse identically
either way.

### One run directory, one problem

A run directory remembers what it is a run *of*: the skeleton (or the declared parameters), the
objective and its direction, and every stage's command, seeds, inputs and instances. Starting
`run` against it with any of those changed is refused — before anything is bred or recorded —
with a sentence that names the difference: its candidates were scored under the old definition,
and `runs.jsonl` would otherwise rank scores against each other that do not mean the same thing.
Search settings, the budget, `workers` and the like may change between sessions. Use a new
`--run-dir`, or `--allow-changed-problem` if the change does not affect what a score means.
Each session is compared with the one before it, so a change let through once is the problem
from then on; commands are compared word by word, so spacing alone is no change.

### Exit codes of `run`

`0` the run ended as planned (generations exhausted, a stop rule, the budget — including
`budget.max_full_evals_per_day`, which *stops* the run once no candidate can reach the final stage
any more today; run the same command again tomorrow, or raise the cap — the time limit, or a stop
request). `1` an error.
`2` a config error. `3` the run directory is locked by a live run. `4` **aborted**: the seed
failed its own evaluation (nothing was searched), or the model backend kept failing (the search
stopped wherever it was, possibly mid-run) — a wrapper script, a CI step or an agent must not
take either for a finished search. The reason is in the last lines of the output and in
`status`. Running the same command again after a seed failure evaluates the seed again before
anything is bred — the evaluator may have been fixed in between — and aborts with `4` again if
it still fails, so a wrapper that retries never breeds past a broken harness.

### The run lock

`run` takes `<run_dir>/.lock` and holds it for the duration. A second run
against the same directory refuses, naming the pid that owns it and exiting 3.
A lock whose owner is no longer alive is reclaimed automatically, so a crashed
run never needs manual cleanup.

### A run that died mid-generation

Run the same command again, against the same `--run-dir`. A generation is only
recorded once its whole cascade has returned — hours, for a slow solver — so
two things keep a power cut from costing those hours:

- **Every successful evaluator run is kept** under `work/cache/`, keyed by what
  was run: the candidate's source, the stage and its command, the instance,
  the seed, public or hold-out — and the *contents* of every file among them
  (the instance file, input files and directories, the solver script and
  interpreter named in the command), so a regenerated instance or a fixed
  `solve.py` is a new run, not an old result. Running the same thing again is a
  lookup (`eval_finished` with `cached: true` and no evaluator time; `status`
  counts them). A kept result that took longer than the stage's current
  `timeout` is not reused. Failures are never kept — a crash may have been the
  machine's fault, and a retry has to be a real one. The same configuration
  under a second candidate id is the same run, too. The key cannot see a
  program found on `PATH`, or files the solver opens by itself: swap those
  under a new `--run-dir`, or set `evaluate.cache: false`.
- **A generation's children are written down before they are evaluated**
  (`pending.json`). The resumed run evaluates *those* children, under the same
  ids — so their finished runs are in the cache and the model calls that bred
  them were not wasted — instead of breeding new ones that start from nothing.
  The event log says `generation_adopted`.

What is lost is what was in flight when the run died.

`search.generations` is the plan for the run *directory*, not for the session: a twelve-generation
run that died in generation 9 is resumed to finish the twelve, and a run directory that already
holds them says so and does nothing. `run --generations K` means K *more*, whatever the plan was.

### A time limit, and stopping on request

```yaml
budget:
  max_hours: 2.0        # off unless set
```

`budget.max_hours` is the run's *active* time across sessions: a run resumed the next morning counts
the hours it had already used, not the night in between (per session, from its first event to its
last). It is enforced twice:

- **Before each generation**, one that would not finish in time is not started: "time limit:
  another round would not finish within 2 h". How long one takes is projected from the longest of
  the last two; with only the seed done, from the seed's own stages, as the plan counts a round:
  each stage's waves of runs on its workers, every child on the first stage and at most
  `top_k_per_generation` after a stage that promotes so few, plus the AI's time per child. Then the
  reason says it is a projection: "time limit: its first round would not finish within 0.124 h
  (0.01 h used; its first round would take about 0.12 h)".
- **During a generation**, a watcher looks every second. When the limit is reached, evaluations in
  flight are stopped and counted as *abandoned* -- not failed: nothing went wrong -- and none is
  started. The generation is not recorded (its children stay in `pending.json`), and the run ends
  with "time limit reached". The best so far is the answer.

A file named `stop-request` in the run directory has the same effect, with the reason "stopped on
request":

```
python -m evolvekit stop --run-dir runs/x
```

It is how a program that started the run as a detached process stops it -- on Windows such a
process cannot be sent Ctrl+C reliably -- and the run removes it once it has acted on it. Either
way the exit code is 0, and the run resumes cleanly: run the same command with more
`--generations`, or with a larger `max_hours`, and the cut generation is finished first, its
finished evaluations looked up in the cache. With the same `max_hours` a run that used them up stays
stopped. `status` shows the limit under `health.limits` and counts abandoned evaluations apart from
failed ones.

## Before you spend anything: `preflight`

```
python -m evolvekit preflight --config examples/binpacking/evolvekit.yaml
```

It runs the **seed candidate** through every stage — private hold-out included
— in a temporary directory, with no run lock, no run directory and no LLM
calls, and prints each stage's KPIs, its evaluator note and how long it took.
Then it checks the config against what it just measured:

* a stage whose `timeout` is under **1.5×** the seed's own duration is a
  warning. A child that does more work than the seed is the normal case, and a
  timeout with no headroom starts killing the search's better ideas;
* `budget.max_full_evals_per_day` × the observed full-stage duration over 24 h
  is a warning that names the number which *would* fit. Twenty full evaluations
  a day at 2.5 hours each is fifty hours;
* a run whose `generations` × promoted candidates exceeds the daily cap is told
  how many days of calendar time it spans;
* projected evaluator wall clock for the whole run — a note under a day, a
  warning over it;
* on a `seeds: N` stage, how much the noisiest KPI moved between the runs;
* at the final stage, the run-to-run noise, measured as a run measures it
  ([the seed run again](#stochastic-evaluators-seeds-n): seed 0 once more, and
  seed 1 at `seeds: 1`, on the median-time instance) — one line of four:
  `run-to-run noise at stage full: one run varies by about 2 % (3 runs of the
  seed on i3)` (one significant digit: three runs), the same with `(seeds: 3)`
  when the stage's own runs give it, `stage full: the evaluator gives the same
  numbers for the same seed; comparisons are paired by seed`, or `stage full:
  the command has no {seed}, so the noise cannot be measured; every comparison
  is made as if the evaluator were exact`. An extra run that fails is a warning.

`--provider-check` is the only part that spends anything: one minimal call per
configured model role, `embed` included when a slot exists, with the prompt
`Reply with the single word OK`, reporting tokens, USD and latency. Use it once
against a new key or a new deployment, not before every run.

Exit codes are **0 clean / 1 warnings / 2 failures**, so a wrapper script can
gate on it. Output a console cannot encode (a solver's non-ASCII last words on
a Windows pipe) is written as escapes, never an error that changes the code:

```
stage static               ok      0.2s  (timeout 30s per run)
    kpis    : complexity=427, static_problems=0

stage full                 ok      0.3s  (timeout 300s per run)
    kpis    : bins_used=2144, excess_pct=5.871, instances=20, ... 4 more
    | or_like: 5.913% excess over L1 across 12 instance(s), best 3.922%, worst 8.571%
    | weibull: 5.808% excess over L1 across 8 instance(s), best 4.762%, worst 6.931%
    | worst single instance: full-or-8 at 8.571% excess

note    : stage full: the evaluator gives the same numbers for the same seed; comparisons are paired by seed
note    : projected evaluator wall clock for the whole run: about 19.3s, excluding model latency.

verdict : clean (0 failure(s), 0 warning(s))
```

## After the run: is the improvement real? `confirm`, and `export`

A search selects on noise. Whatever it reports as its best was, among other
things, lucky on the seeds it was evaluated on — so the run's own "improvement"
is optimistic by construction, and `status` says so next to the number.
`confirm` is the measurement that is not:

```
python -m evolvekit confirm --config tuning.yaml --run-dir runs/x --seeds 1001,1002,1003
python -m evolvekit confirm --config tuning.yaml --run-dir runs/x --seeds 1001,1002,1003 \
    --instances "fresh/*.vrp" --label fresh          # instances the search never saw
python -m evolvekit confirm ... --candidates top:3 --seeds 101,102 --label validation
```

It takes the run's baseline (its seed candidate: the defaults) and its best
candidate — or `top:N`, or ids you name — and runs the final stage's command
for each of them on every instance and every seed you give it. Needs a final
stage that [runs once per instance](#one-run-per-instance-instances-workers-retries).

- **Same conditions.** The stage's own `workers`, `pin_cpus`, `timeout` and
  `retries`; and the runs are *interleaved* — the configurations' runs for one
  (instance, seed) are queued next to each other — so whatever the machine does
  over the hours happens to all of them alike.
- **The instance is the unit, and a pair is a log ratio.** Per (instance, seed)
  pair the difference to the baseline is the log of the ratio of the two values,
  averaged over the seeds of an instance, so a large instance and a small one
  count alike and halving and doubling are one step either way. It is shown in
  percent of the baseline's value: `100·(e^d − 1)` when the objective is
  maximised, `100·(1 − e^−d)` when it is minimised (the share of the baseline's
  value that was saved). A pair with a value of 0 or below on either side has
  no log ratio and is left out; it is counted (`nonpositive_pairs`).
- **The rule is one posterior.** Under the reference prior p(μ, σ²) ∝ 1/σ² the
  true mean gain is Student's t with n − 1 degrees of freedom around the mean
  of the instances' gains, with scale s/√n. The `chance` is P(gain > 0). The
  rule: **use when the chance is at least 0.95** ("95 %"), **worse** when it
  is 0.05 or less ("5 %", as strict as use), **keep** between. A
  candidate that failed more runs than the baseline failed (pairs only the
  candidate failed outnumber pairs only the baseline failed) is never *use*:
  it is keep, and its sentence says *it failed N runs the starting point
  finished*. A crash costs at most a lost pair the size of the best finished
  gain, so without this a program that crashes on a third of its runs could
  read *use* at a chance of 0.99996. **No spread is no certainty**: when every
  instance moved by exactly the same amount (to the last bits) the posterior is a
  point and would read 1 or 0, so then `chance` and `chance_margin` are the exact
  sign-flip chance a pick uses ([the level of a pick](#the-level-of-a-pick)):
  1 − 2^−n when every instance gained, 2^−n when every one lost, 0.5 when none
  moved. A *use* on such gains needs five instances (96.9 %); on four it is keep
  (93.75 %). The summary then has `tied: true` and its sentence ends "(read by
  the signs of its 4 cases: every case moved the same)" instead of "(reference
  prior)"; its mean and intervals stay the instances' own, but a person is shown no
  range: it would have zero width. The page, the report and `study verdict` say
  "The same on every held-back case: 20.0 % better, read by the signs of its 4
  held-back cases" instead (the verdict document has `tied` and that sentence as
  `signs`, and `range90_pct` and `ci95_pct` are `null`). Goals in order of
  importance (levels) read zero spread the same way ([below](#levels-read-zero-spread-by-signs)). The chance is printed to two places and
  never on the far side of a threshold: a keep never prints 0.95 or 0.05. `worst` is the posterior's 5 % quantile,
  so a *use* never shows a loss as its worst case; `ci95` is its 95 % interval
  (for engineers), `range90` its 90 % interval (the 5 % and 95 % quantiles,
  whose low end is `worst`: the range a person is shown, named *90 % range*
  in the sentence, on the Study page and in the report, and the verdict
  document's `range90_pct`) and `mean` the mean of the instances' gains, all in
  percent of the baseline.
  The sentence (`verdict`) is built from the same numbers, so it and the
  decision cannot disagree. The frequentist interval and the exact Wilcoxon
  signed-rank test are kept under `frequentist`, labelled as the engineers'
  view, and `chance_margin` (the chance of losing no more than 1 %) is recorded
  and does not decide. `comparison.json` also holds `prior: "reference"`, the
  `log` scale of the summary (`mean`, `sd`, `ci95`, `range90`, `worst`) and `run_noise`
  (the baseline's run-to-run noise as the search measured it: recorded, not a
  prior). One instance has no chance (`single`); none gives `none`. A
  `comparison.json` written before this rule has no `posterior` and keeps the
  rule it was decided by (a chance of 0.9 and a 95 % lower bound within 1 %),
  its words and its decision.
- **Exit code 0 only when the rule says use for every candidate**, so a script
  can gate on it. A candidate that fails the multiplicity step below, or whose
  every run gave exactly the baseline's result, does not say use.
- **The answer is read once, or twice.** The final check of a study reads its
  answer after its first runs. If the answer is keep and more runs could help,
  it adds all the extra runs the seeds and the time allow, at once, and reads
  the answer once more; then it stops. A look at every step would say *use* for
  a change that is no better more often than the rule promises. `looks` in
  `comparison.json` counts the reads of a label (a comparison run again or
  extended under one label reads it again), and `comparison.md` says how many.
  With no true gain, the share of studies that read *use* under these two looks
  was measured in a seeded simulation (6000 studies per setting, 4 held-back
  cases of 3 runs): 8.5 % when runs are noisier than cases, 5.0 % when cases
  are noisier than runs, 4.6 % with no repeated runs, 7.6 % when time stops the
  extension at 4 runs. The worst case is pure run noise (every case's true gain
  exactly 0, only the runs vary; the rule is scale-free): **about 8.9 %** read
  *use* (20 000 studies), the bound to quote. The same null read *worse* in
  about 5 % of studies (4.9 % on 8000, 5.3 % on 4000: a worse read once is
  rechecked, a use is not); at the old 0.10 it was about 11 % with the recheck
  and 17.8 % without. A 3 % true gain on 4 held-back cases reads *use* in about
  96 % of studies. A campaign's recheck and a continued study ask a new
  question (later data, another candidate) and are outside that rate. The app
  offers a second read (*Check with more runs*, twice the runs per case) only after a single read,
  never beside an answer set by the cases, and refuses a third.
- **More runs, or more cases.** At the first read the check splits the spread
  of the instances' gains into the part the runs explain (the pooled
  run-to-run variance times the mean of 1/runs per instance) and the part the
  instances themselves differ by. It adds runs only while the runs explain at
  least a quarter. Otherwise it adds none, its log says *the answer is set by
  the held-back cases, not by the runs: hold back more cases for a firmer
  answer*, and `job.json` has `check.limited_by: "cases"`. With goals in order
  of importance the split is made on the level the answer is read on.
- **Choosing among several pays for it (Holm).** `--candidates top:N` with
  N > 1, and the branches of a bake-off, are a family. Each candidate that is
  *use* by its own chance keeps it only when Holm's step-down over the family
  passes on p = 1 − chance at 0.05 (one leg: the rule's own chance). One that
  fails becomes keep, and `comparison.md` and the verdict say *not proven among
  k candidates (Holm)*. Each member gets `holm: {k, what, own, passed}` in
  `comparison.json`; `own` is its decision before Holm. Candidates every run of
  which gave exactly the baseline's result are not in the family, and with
  fewer than two members nothing changes. In a seeded simulation, 4 branches
  with no true gain read *use* for 3.7 % of studies (18 % without Holm).
- **A point judged on several measures.** A comparison that checks a picked point
  of a trade-off has two more keys in `comparison.json`. `measures` are the measures
  with their roles, as they were declared before its first run
  (`{kpi, says, unit, direction, role, allowed}`, `role` one of `must_gain`,
  `may_lose` and `report`, `allowed` `{value, relative}` of a `may_lose`: a
  fraction when relative, else in the measure's own units). `pick` is
  `{n, ordinal, id, level, by, goal}`, with the `level` every judged measure's
  chance needs. Per candidate, `decision` is the answer and `measures` holds it:
  `measures` (a row per measure: the judged ones in the goal's order, then the
  reported ones), `chance` (the smallest of the judged measures' chances), `read_on`
  (the row it belongs to, counted from 1), `level`, `worse_at` (5 % over the number of judged
  measures), `decision`, `confirmed` and the sentence `verdict`. A row's
  `mean_difference`, `ci95`, `range90`, `worst` and `gain_chance` are those of the
  measure's own gains, and `bound` is the value its mean gain is above with the
  comparison's own level as chance (in percent when it is compared in percent), and
  `range_at_level` the central range from it (`[bound, high]`); both are `null` for a
  measure read `by_signs`.
  **A pick counts only the held-back cases where both sides finished at least one
  shared run** (the same case and seed). A case where the starting point finished
  none of its runs, where the picked point finished none, or where the two never
  finished the same run is left out of every number and chance of the measure; the
  row lists it in `left_out` (`{instance, why}`, `why` one of `start`, `pick`,
  `apart`), the candidate's `measures.left_out` counts the judged measures' cases by
  why, and the sentence ends with how many were left out and why ("1 held-back case
  is left out: the starting point finished none of its runs there"). So the
  starting point's crashes are never a gain of the pick: a point that only crashes
  less often is not *use* on that measure. The runs of a left-out case still count
  as failed: a pick that failed every run of a case is held back from *use* as
  below. Within a counted case a pair only one side finished counts as in the
  one-measure check. The page, the report and the Home page's line say the same; the
  line adds "· 1 held-back case left out".
  Its `chance` is the same posterior read above 0 when the
  measure must improve, and above minus the allowance when it may worsen; a measure
  only shown has none. `quantum` is the step the measure's values are whole numbers of
  (`null` when there is none), `tied` is true when every held-back case with a
  result moved by the same amount, and `by_signs` when its chance is read from the
  signs of its per-case gains rather than from a posterior (`n_by_signs` the cases
  they are read on, each `per_case` entry's `compared` whether it is one): see [values in whole
  steps](#the-level-of-a-pick). `unit` says whether it is compared in `percent` or, where some
  value is 0 or below, as an `absolute` difference; `allowed_in_unit` is the
  allowance as it is compared: a relative one on an absolute difference, and an
  absolute one on a percentage, are read against the mean of the starting point's
  held-back runs, so the line moves a little with those runs. *Use* when every
  judged chance is at least the comparison's own level
  ([the level of a pick](#the-level-of-a-pick)), *worse*
  when one is at most `worse_at`, *keep* otherwise, and always when a judged measure
  has no chance (fewer than two held-back cases have a result). In the sentence of a
  *use*, "gains at least 2.1 %" is that measure's `bound`, at the comparison's own
  level; the chance beside it is the smallest of the judged measures' own chances,
  each of any gain, or of no larger loss than allowed: each passes with at least
  this chance. A point that failed
  more runs than the starting point, as a run or on one judged measure (`failed`),
  is never *use*. `holm` is `{k: 3, what: "picks", own, passed, level}`: `own` is
  what the chances would say as the study's only check, at 95 %. The file is
  written before the first run, with no seeds, no results and `looks: 0`; the
  roles, the pick with its point, and the held-back cases in it are fixed then, and
  a check with others is refused.
  Another read is one with other seeds than the read before.
- **Two searches, one comparison.** `ID@OTHER_RUN_DIR` names a candidate of
  another run of the same problem, and `--against` names what the candidates
  are compared with instead of the seed — a different operator mix, a model
  among the operators, last month's winner:
  `confirm --run-dir runs/b --candidates g011-c0085 --against g012-c0096@runs/a --seeds 2001,2002,2003`.
  The other run's candidate has to be valid under *this* config's
  `problem.parameters`; it is checked before anything runs. It is reported as
  `ID@<its directory's name>`, with parent directories added when two
  directories share a name (`ID@a/run`, `ID@b/run`).
- **A failure is a result.** When only one side of an (instance, seed) pair
  failed or timed out, that side lost the pair: it counts as a log ratio as
  large as the largest one measured on the candidate's own finished pairs —
  a loss when the candidate failed, a win when the baseline did. When those
  pairs barely differ from the baseline and the candidate failed a pair the
  baseline finished, both are sized at least 1 % (the largest of any candidate
  in the comparison, or 1 %): a crash is never a loss of 0 %, and a crash of
  the baseline is a win of the same size, so failures that strike both alike
  (timeouts, a flaky machine) cancel out. When the candidate failed no such
  pair, a win keeps its own size, so a change that does nothing gains nothing
  from the baseline's crashes alone. A
  candidate that failed more runs than the baseline is never *use* (see the
  rule above), so a configuration that
  crashes or hangs often cannot be judged on its lucky runs, and a failure
  never weighs less than a real result. It is said as the loss or win it
  counted as in percent (`failure_counted_as_pct`, `{loss, win}`: twice the
  cost is 100 % more, half of it 50 % less, so the two differ). A pair in which
  both failed, or with a value of 0 or below on either side (a log of it is no
  number), says nothing about either and is left out. Every kind is counted
  per candidate and per instance (`candidate_failed_pairs`,
  `baseline_failed_pairs`, `both_failed_pairs`, `nonpositive_pairs`) in
  `comparison.json` and `comparison.md`, the verdict names them, and
  `finished_only` keeps what the comparison would say if failures cost
  nothing. A
  seed given twice in `--seeds` is refused. Finished runs are cached, so an
  interrupted confirmation — or one extended by more seeds — pays only for
  what is new.
- Everything lands in `<run-dir>/confirm/<label>/`: `comparison.md`,
  `comparison.json`, every run in `results.json`, all logs, and an event log
  and heartbeat of its own, so `status --run-dir <run-dir>/confirm/<label>` and
  the dashboard can watch a five-hour confirmation like any other run.

With [goals in order of importance](#goals-in-order-of-importance-evaluatescorelevels) every
level is compared as well -- paired per (instance, seed), averaged over the seeds of an instance,
with a 95 % interval per level. A level is compared as a log ratio shown in percent of the
baseline, like the objective, unless some value is 0 or below (a count of late tasks, say): then as
a plain difference in the KPI's own units, and it says so (`unit`). A level with a tolerance is
judged on its 95 % interval (two one-sided tests, 1 in 40 per side): *equal* when the interval lies
within the tolerance, *better* or *worse* when it lies wholly beyond it, and *undecided* when it
straddles a tolerance edge, or when there are fewer than two instances. The first level that is
not equal decides, and an undecided level decides keep: "level 1 (deliveries_per_hour) is not yet
decided within 1 %". (Measured, a difference at the tolerance edge was called equal 2.7 % of the
time; the earlier rule, on the point estimate, 49 %.) The last level has no tolerance: its state is
the sign of its mean. A level that decides better or worse is read by the same rule as without
levels, on that level's posterior, so *use* means the same with and without them: "equal on level 1
(deliveries_per_hour within 1 %), better on level 2 (waiting_h): clear". The numbers the verdict
shows are those of that level (`numbers_from` in the verdict names it), and levels join Holm when
several candidates are compared. The exit code is 0 only when every candidate's decision is *use*.

Use seeds the search never saw (it uses `0 … seeds-1`). If you compare several
candidates to *choose* one, spend other seeds on the choice than on the final
claim — choosing is selecting on noise again.

`export` hands the winner to whatever runs next:

```
python -m evolvekit export --run-dir runs/x                          # the best, as JSON
python -m evolvekit export --run-dir runs/x --format yaml --out tuned.yaml
python -m evolvekit export --run-dir runs/x --format flags --config tuning.yaml
    --neighbours 36 --penalty 8761.42 --exhaustive false --init savings
python -m evolvekit export --run-dir runs/x --candidate g004-c0025 --format code
```

## Configuring a provider

Secrets are read from environment variables only. Copy `.env.example` to `.env`
(gitignored) and fill in what you need: every command loads the nearest `.env`
going up from the config file's directory, and the nearest going up from the
working directory — up to the project root (the first directory with `.git` or
`pyproject.toml`) and never into your home directory from below; outside a
project only the directory itself counts. Every evaluator inherits what is
loaded, so a stray `.env` in a parent directory is not read, and a `.env` may
not set variables that decide which program runs or what it loads first
(`PATH`, `PYTHON*`, `LD_*`, `DYLD_*`, `NODE_OPTIONS`, …): those are refused
and named on stderr. A variable that is already set in the environment is never
overridden, an empty value sets nothing, and values are never printed —
`preflight` and `run` name the file and the *variables* it set, which is the
first thing to look at when a key is wrong. `EVOLVEKIT_NO_DOTENV=1` switches the loading off. Each `models.small` / `models.strong`
slot names a backend, a model, and its prices, which is what the ledger uses to
turn tokens into USD.

For `claude-cli` and `copilot-cli`, `model: ""` uses the CLI's default model.
Other backends require a non-empty model name.

| Backend | Environment | Notes |
|---|---|---|
| `azure` | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` (or `AZURE_OPENAI_KEY`; leave empty for keyless Entra ID via `evolvekit[entra]`), `AZURE_OPENAI_API_VERSION` (optional, defaults `2024-10-21`) | `openai.AzureOpenAI`, against classic Azure OpenAI **and** Azure AI Foundry resources — any of the `openai.azure.com` / `cognitiveservices.azure.com` / `services.ai.azure.com` endpoint forms; pasted portal paths are stripped. `models.<role>.model` is the **deployment** name. Sends `max_completion_tokens`, falling back once to `max_tokens` on older API versions. Implements `embed()`. Contract-tested against recorded responses in `tests/test_azure_contract.py`. |
| `openrouter` | `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL` (optional) | `openai.OpenAI` with `base_url=https://openrouter.ai/api/v1`. Implements `embed()`. |
| `claude-cli` | none; `CLAUDE_CLI_PATH` only if the binary is off `PATH` | Runs `claude -p --output-format json` as a subprocess on the local subscription's own auth. **No `embed()`** — the CLI is completions only, and config validation rejects `search.novelty.near.method: embedding` against it. The prompt goes in on stdin, so a long big-step prompt cannot hit the Windows argv limit. Reports real spend via `total_cost_usd`, which the ledger prefers over the price table. Its own system context costs ~13k cached input tokens per call even with `--system-prompt` set. |
| `copilot-cli` | none; `COPILOT_CLI_PATH` only if the binary is off `PATH`; a token in `COPILOT_GITHUB_TOKEN` / `GH_TOKEN` / `GITHUB_TOKEN` instead of signing in | Runs `copilot -p <prompt> -s --no-ask-user --deny-tool=shell --deny-tool=write [--model=<model>]` as a subprocess on the user's own GitHub Copilot sign-in (`copilot`, then `/login`; enterprise accounts too). An empty model is the CLI's default. **No `embed()`**, like `claude-cli`. The CLI has no system-prompt flag, so the system prompt is folded into the prompt, which goes on the command line: on Windows the npm shim `copilot.cmd` is looked behind and the package's script is run with `node` directly (cmd.exe's 8191-character limit and quoting never apply), and a prompt over ~30000 characters is refused. Copilot counts requests, not dollars: `usd` is 0.0 and `Completion.requests` is 1 per call (or the premium requests that `options.output_format: json` reports). Failures carry a `kind`: `missing`, `not_signed_in`, `policy_blocked`, `failed`. |
| `fake` | none | Replays a scripted list of responses from `options.responses` or `options.responses_path`. `embed()` returns deterministic hash-seeded vectors. Used by the tests and by `python tasks.py run`. |

```yaml
models:
  small:
    provider: openrouter
    model: anthropic/claude-haiku-4.5
    price_in_per_mtok: 1.00
    price_out_per_mtok: 5.00
  strong:
    provider: claude-cli
    model: sonnet
    price_in_per_mtok: 3.00     # ignored: the CLI reports actual spend
    price_out_per_mtok: 15.00
```

### When a backend says no

The two OpenAI-shaped backends share one client (`providers/openai_shape.py`)
with a **bounded retry: three attempts, sleeping 2 s then 4 s, on HTTP 429 and
5xx only**. Nothing else is retried — a 401 will still be a 401 in eight
seconds, and a content filter will still be a content filter. A `Retry-After`
from the backend wins over the ladder but is capped at its tail (8 s), so a
server asking for five minutes cannot silently park the run; past that the
error surfaces and `budget.max_consecutive_provider_errors` takes over. The
bound is the design: v1's largest single multiplier on its token bill was a
nested 3×3 retry.

Failures are classified before they are raised, so the message names the cause
rather than the exception class:

| What happened | What the run prints |
|---|---|
| HTTP 429 | `rate limited (HTTP 429) after 3 attempt(s); the backend asked for 30s: …` |
| HTTP 5xx | `the backend returned a server error (HTTP 503) after 3 attempt(s): …` |
| bad key | `authentication failed (HTTP 401) — check the API key and endpoint in the environment: …` |
| content filter | `the request was blocked by the content filter (HTTP 400): …` |
| a filtered 200 | `the response was blocked by the content filter (finish_reason=content_filter)` |
| unknown model | `the request was rejected as invalid (HTTP 404) — check the model or deployment name: …` |

## Running for real

Two patterns, both of them worked examples you can copy.

### 1. Cheapest breadth: `openrouter` for small and embed, `claude-cli` for strong

`examples/binpacking/evolvekit.openrouter.yaml` and
`examples/circlepacking/evolvekit.openrouter.yaml`. Both `extends` the offline
config, so the problem, the evaluator and the search are identical and cannot
drift; only the backends and the money differ. Fill in the two model ids —
they are `<openrouter-model-id>` placeholders on purpose — and the real prices,
because the ledger bills from that table and a wrong price silently breaks
`budget.max_usd`.

```
OPENROUTER_API_KEY=...        # models.small and models.embed
                              # claude-cli needs nothing: it carries the
                              # subscription's own auth
```

Roughly 90 % of a run's calls go to `small`, so that slot's price *is* the
run's price. The strong model is called on a schedule and on plateau, which is
few enough calls that the CLI's overhead does not dominate.

> **Never run two `claude-cli` jobs at once.** The subscription's five-hour
> session window is shared, so a second job does not queue behind the first: it
> eats the same allowance, and both runs hit the cap together, halfway through.
> The first Phase C run met the cap after one call and then bred 22 children
> into a dead backend before `budget.max_consecutive_provider_errors` existed.
> One job, one window.

> **`claude-cli` carries ~13k tokens of CLI context per call**, cached, whatever
> your prompt says and even with `--system-prompt` set. On a 6k-token prompt
> that is two thirds of the input bill. It is why the small slot belongs on a
> key and the strong slot on the subscription, and why `budget.max_tokens` on a
> CLI run needs headroom that a token count of your own prompts would not
> suggest.

### 2. Everything on `azure` (Azure OpenAI / Azure AI Foundry)

The all-Azure form for a machine where Azure is the only route out — a
locked-down corporate laptop with an Azure AI Foundry resource, say. Both
slots are Azure deployments; `models.<role>.model` is the **deployment**
name, not the model name.

```
# the resource root — openai.azure.com, cognitiveservices.azure.com and
# services.ai.azure.com all work, pasted portal paths are stripped
AZURE_OPENAI_ENDPOINT=https://<resource>.cognitiveservices.azure.com
AZURE_OPENAI_API_KEY=...               # or AZURE_OPENAI_KEY; leave empty
                                       # for keyless Entra ID auth
AZURE_OPENAI_API_VERSION=2024-10-21    # optional
```

On a Foundry resource with key auth disabled, set only the endpoint and
`pip install 'evolvekit[entra]'`: the provider authenticates through
`DefaultAzureCredential` (`az login`, managed identity, whatever the machine's
policy provides).

```yaml
extends: evolvekit.yaml

models:
  small:
    provider: azure
    model: <your-cheap-deployment>
    price_in_per_mtok: 0.15
    price_out_per_mtok: 0.60
    max_tokens: 2048
    options: null
  strong:
    provider: azure
    model: <your-strong-deployment>
    price_in_per_mtok: 2.50
    price_out_per_mtok: 10.00
    max_tokens: 4096
    options: null
  embed:                      # only for search.novelty.near.method: embedding
    provider: azure
    model: <your-embedding-deployment>
    price_in_per_mtok: 0.02
    options: null
```

Azure reports no cost, so the price table above is what the ledger bills from.
Run `preflight --config … --provider-check` once after setting the deployments
up: a deployment name that does not exist comes back as `the request was
rejected as invalid (HTTP 404)`, and that is much cheaper to find out now.

### Economics for an hour-long evaluator

The defaults are tuned for an evaluator that costs milliseconds. When one full
evaluation is hours rather than milliseconds, the arithmetic changes: LLM spend
stops being the binding constraint and *calendar time* becomes it. A candidate
that buys nothing has cost a slot in a 24-hour day, not a fraction of a cent.

```yaml
budget:
  max_usd: 20.00
  max_tokens: 5000000
  # The real cap. Set it from what `preflight` measured, not from a guess:
  # this many x one full evaluation must fit inside a day.
  max_full_evals_per_day: 8

stop:
  patience: 8            # NOT the default 5. See below.
  epsilon: 0.001
  min_big_steps: 1       # a plateau's first answer is the strong model
  max_usd_since_improvement: 2.00
  # min_gain_per_usd: {window: 3, threshold: 0.5}   # once you know the units

search:
  children_per_generation: 3
  adaptive_children: {min: 3, max: 8, grow_after: 2, shrink_after: 1}

evaluate:
  stages:
    - id: static
      kind: builtin-static
      timeout: 60
    - id: proxy
      kind: command
      command: "... --seed {seed}"
      timeout: 600          # >= 1.5x what preflight measured
      promote: {top_k_per_generation: 2}
    - id: full
      kind: command
      command: "... --seed {seed}"
      timeout: 12000        # per run
      seeds: 2              # a noisy objective needs a mean, not a sample
      private_inputs: [holdout]
```

**`patience ≥ 8`.** The second real Phase C run gave up on `patience: 4` after
twelve novel samples. Twelve samples is not a search, it is a sighting. An
hour-long evaluator gets fewer samples per unit of wall clock than anything
else this framework has been pointed at, so the patience counter has to be
generous and the *money* caps have to be the real stop.

**`adaptive_children`.** Breadth is worth little while the search is climbing —
one good child per generation is enough — and it is the only way out of a
plateau. Letting the run move it means the plateau gets the extra samples and
the climb does not pay for them.

**`max_usd_since_improvement`.** Patience denominated in money, which is the
unit a plateau actually costs. It refuses to fire until at least one big step
has applied since the last improvement, so it can never end a run on the
generation before the strong model would have been tried. In a run that takes
no big steps (`big_step_every: 0`, or no model) the guard does not apply.

**`max_full_evals_per_day`.** A hard stop, not a warning, and the one number
`preflight` will argue with you about.

**Stage timeouts.** At least 1.5× what `preflight` measured on the seed, and
remember that a `seeds: N` stage's timeout is **per run**: `seeds: 2` with a
`timeout: 12000` is up to six and a half hours of wall clock for one candidate.

## Harnesses and studies

Everything above sets evolvekit up for one problem by hand. A **harness** does
that work once for one application — a solver, a simulator, any program with
settings — so that tuning it becomes a set of choices instead of a config
file; a **study** is one such set of choices, in a folder of its own.
`evolvekit study run` compiles a study into an ordinary run directory, so
everything in this README applies to it. A study that tunes values spreads its
archive over two of them (`search.archive.descriptors`, the harness's
recommended settings first; see [The archive](#the-archive)).

Three harnesses come with evolvekit:

| Harness | Application | Study templates |
|---|---|---|
| [`pyvrp`](../harnesses/pyvrp/README.md) | PyVRP 0.14: the Python that has it installed | Tune solver settings · Route cost sets → deliveries per hour |
| [`demo-tour`](../harnesses/demo-tour/README.md) | `examples/cli-solver/solver.py` | Tune solver settings · Stop weights → a shorter real tour · Shorter tours by changing the solver ([a code study](#code-studies)) |
| [`prompt-tune`](../harnesses/prompt-tune/README.md) | `examples/prompt-pipeline/pipeline.py` | Higher scores by changing the prompt (a code study whose "code" is a prompt file) |

A fourth, [`examples/trade-off/`](../examples/trade-off/README.md), is an example and no built-in
(`--harness examples/trade-off`): a made-up program whose measures pull against each other, for a
study that ends with a curve and checks the point of it you pick.

A harness shows every case, and every solution, as **tables** — for PyVRP
`tasks`, `vehicle_types`, `routes`, `visits` and a few more — and everything a
study says is written against them: a KPI is SQL that returns one number, a
data change selects its rows with an SQL condition (`class = 'van'`), a
constraint is an expression over the tuned values or SQL over the changed
request. The harness declares its settings (plain help for people, a longer
explanation for a model), its **levers** — the data changes a study may make,
scaling, setting or adding to a column — ready KPIs and KPI templates, exports
and study templates. [docs/harness-authoring.md](harness-authoring.md) is
how to write one.

### A study from the command line

The command line and the app are one world: they share the library home
(`EVOLVEKIT_HOME`, else `~/evolvekit`) and the same runner. A study you make
here shows on the app's Home, with its state and its answer; a study made in
the app can be driven from here. It does not matter whether the app is open.

**Start here.** `doctor` says whether this computer is ready, with a fix for
every ✗:

```
python -m evolvekit doctor
```

```
✓ python: 3.13.14 at C:\work\evolvekit\.venv\Scripts\python.exe
✓ evolvekit: 0.3.0
✓ home: C:\Users\you\evolvekit, writable
✓ app: not running (start it with: evolvekit app)
✓ provider: openrouter, key set
✓ harnesses: demo-tour, prompt-tune, pyvrp
✓ git: git 2.50.1.windows.1
```

It never prints a key. The git line is for [code studies](#code-studies)
only: without git it says `not found: only code studies need it` and is
still ✓. `--app PATH` also asks every harness whether that
application is its own; `--json` prints the checks as a list of `{"ok",
"name", "message", "fix"}`. Exit 0 when every line is ✓, else 1.

**Make the study.** On the demo tour, whose application is the example solver
in this repository:

```
python -m evolvekit study new "Depot A" --harness demo-tour --template tune
```

prints the study's short name, `depot-a`, and writes
`~/evolvekit/studies/depot-a/`: `study.yaml`, the harness pinned in
`harness/` (an updated harness never changes a study that already exists),
and empty `cases/` and `inputs/`. Without `--template` the study starts
blank. `--dir PATH` writes a standalone study folder there instead, outside
the library home.

`--warm` starts the study from what the home's finished studies on this
harness learned ([Studies over time](#studies-over-time)).

**Say where the application is.** From the terminal a relative path works
and is recorded as the full path (the app's API still wants the full path).
The harness asks the
program whether it is its application and records its version:

```
python -m evolvekit study application depot-a C:/work/evolvekit/examples/cli-solver/solver.py
python -m evolvekit study application depot-a --detect      # or: list the ones found on this computer
```

(`study new … --app PATH` does the same in one step.)

**Bring the cases**, and hold some back for the final check:

```
python -m evolvekit study cases depot-a --hold-back 1 --add harnesses/demo-tour/samples/north-south-30.json harnesses/demo-tour/samples/town-40.json harnesses/demo-tour/samples/region-60.json harnesses/demo-tour/samples/county-50.json
```

says `4 cases added, 1 held back`. A file the harness cannot read is refused
with the reason, and the others still go in. Without `--hold-back` the app's
suggestion is used. A pattern works too, in any shell (quote it, and
evolvekit expands it): `--add "harnesses/demo-tour/samples/*.json"`.

**Check it.** `study check` names what is still missing, one line each, and
exits 2 while anything is; it says `ready: no problems` and exits 0 when the
study can run, then the plan it will run (from study.yaml as written). Here,
with the application and the cases in:

```
python -m evolvekit study check depot-a
```

```
ready: no problems
plan: automatic (budget 0.1 h)
```

With a manual plan it says the rounds and combinations instead, e.g.
`plan: 2 rounds × 2 combinations, budget 0.05 h`. With fewer than three
held-back cases (but at least one) it adds a note, which leaves the exit code
as it is:

```
note: With 2 held-back cases a 'use' is unlikely: the worst case stays wide. Hold back more cases for a firmer answer.
```

Three is the number [examples/cli-solver](../examples/cli-solver/README.md#4-find-out-whether-it-is-real)
gives: with two, "not proven" is the likely answer even for a real
gain. `study compile` ends its plan line with the same note, and the app
shows it before the start and on the Study page (`notes` in the study's and
the run's status documents).

On a fresh study, before either, it says:

```
application: say where the application is
cases.training: the search needs at least one case to learn from
```

The rest of the study is in its `study.yaml` (in the study's folder; the
template has filled it in). Edit it for the time per case and the hours:

```yaml
limits:
  time_per_case_s: 2.0     # the application's time limit on each case
budget:
  hours: 0.1               # the whole study, final check included
plan: {auto: true}         # or {auto: false, children: 2, generations: 2}: children = combinations per round, generations = rounds
```

A multithreaded application can keep automatic round planning while limiting
concurrent application processes and disabling single-CPU affinity:

```yaml
plan: {auto: true, workers: 1, pin_cpus: []}
```

`workers` and `pin_cpus` apply in automatic and manual plans, before their time
budget is estimated. An empty `pin_cpus` leaves each application free to use
its own threads; a nonempty list gives one logical CPU per worker. Omitting
these keys preserves automatic worker selection and pinning.

A manual plan (`auto: false`) sets the rounds: the search stops when they
are done, and the hours are only the most it may take.

**Go:**

```
python -m evolvekit study preview depot-a           # one solve at the starting values
python -m evolvekit study start depot-a             # the run, as the app's Start does
python -m evolvekit study wait depot-a              # returns when the run has ended, with the verdict
python -m evolvekit study verdict depot-a           # the verdict again, and what to do about it
python -m evolvekit study report depot-a --markdown # the report, for a pull request or a note
python -m evolvekit study open depot-a              # the study in the app (started if none runs)
```

`study start` runs the study in the background, exactly as pressing Start in
the app does, so closing the terminal does not stop it. While another study
runs, it is queued: it says `queued behind <name>`, and the app, `study
wait` or `study watch` starts it when that study finishes. `study watch
depot-a` prints the state line each time it changes; `study status depot-a`
prints it once; `study stop depot-a` asks the run to stop. While a study with
AI help searches, `study status` also says what its AI has spent (`AI: $0.42
of $1.00`), and after the first round, when the time will not buy every
planned round, how many it buys (`At this pace the time buys about 2 of the
11 planned rounds.`). When the latest run does not say use and an earlier run
did, `study status` adds `An earlier run (<id>) says use: <its verdict
line>`, and for a run `study pr` made a branch for, `Branch <name> pushed to
<remote>` (or `made, not pushed`). `study verdict` prints the verdict's own sentence and its
advice, for a warm-started study the line against the harness defaults (see
`--warm` below), then how much of the plan ran when less of it did, and for a study
with AI help what its AI spent (`AI: $0.87 of $1.00`, from the run's
`usage.jsonl`; `AI: 14 requests` for a provider that counts requests); the
report's *How it ran* says the same. Nothing else; `--json` prints the whole
verdict document (see [docs/app.md](app.md#for-developers)).

**Run it in windows.** A study may run only at certain hours, in local
wall-clock time — at night, at weekends: see [Studies over time](#studies-over-time).

The AI spend stays within its cap, give or take one call. Every claude call,
a reply or a coding agent's run, is told what is left (`--max-budget-usd`, when
the installed claude lists it in its `--help`); other providers and embedding
calls get no per-call limit. Before each AI call the run checks that what is
left covers the largest call it has seen so far ($0.05 before the first). When
it does not, the run starts no more AI calls and writes no more AI changes: the
round ends, the run goes to its final check, and its log and *How it ran* say
"the AI budget was used up". A call larger than any before it can still cross
the cap, so the spend can exceed it by at most that one call.

`study preview`, `study compile` and `study run` take a study folder or a
study's name: a value that is a folder on disk is a folder, anything else is
a study in the library home. `study compile` shows the automatic plan and
writes nothing; with `--run-id ID` it keeps the plan in a run folder,
`runs/ID/evolvekit.yaml`, for `evolvekit run` (`study start` does not need
it), so `runs/` holds only runs that were started. `study run` compiles, searches and runs the
final check in the foreground of this terminal, for scripts and for a
standalone `--dir` folder; the other `study` commands take a study in the
library home.

Every command:

| Command | Does |
|---|---|
| `doctor [--app PATH] [--json]` | is this computer ready: Python, evolvekit, the library home, the app, the AI provider, the harnesses |
| `study new NAME --harness ID [--template T] [--app PATH] [--dir DIR] [--warm] [--json]` | a new study in the library home; prints its short name (`--json`: `{"slug", "root"}`); `--dir` writes a standalone folder instead; `--warm`: start from what finished studies on this harness learned: the latest `use` winner's values as the starting point, and a prior around them for the search that halves with every later study that tuned the setting and shrinks when the cases differ |
| `study application SLUG PATH` / `study application SLUG --detect` (`--json`) | where the study's application is, checked by the harness; or the ones found on this computer |
| `study code SLUG [--repo PATH] [--from REF] [--brief TEXT] [--json]` | a code study: where the source is (default: the harness's own folder, while it is there), the commit it starts from (`working`: the files as they are), what to improve; exit 1 when the folder or the ref is not found |
| `study list [--json]` | every study in the library home: its name, harness and the state line its card shows (`draft · step 3 of 7`, `running · round 2 of 6`, …) |
| `study cases SLUG --add FILE... [--hold-back N] [--json]` | copies cases into the study, refuses the files the harness cannot read, and holds `N` back for the final check |
| `study groups SLUG [--k N] [--json]` | groups the cases by their features (or by the tags given in the app's Cases list) and writes `groups.json`; a group needs at least two cases to learn from. `--k` (2 to 5) asks for that many groups; without it, 2 or 3, whichever has the best silhouette, and one group unless that silhouette is at least 0.5 (see *Settings per kind of case*). The first time, each case is solved once at the starting values to read its tables (one line per case on stderr). Exit 1 when a case cannot be solved (as `study preview`) or a run of the study is going; 2 when `--k` is outside 2 to 5 |
| `study check SLUG` | what is still missing; exit 2 while anything is, and when the preview's measured time leaves the automatic plan fewer than 3 rounds (`plan: …`, with the ways out), as `study start` would refuse it. Ready, it names `study start` next, and for a study that waits for a person to pick a point of its trade-off `study pick` after it |
| `study start SLUG [--now] [--more H] [--wait [--timeout S]] [--json]` | starts the run, or queues it behind the study that is running; a study with a `schedule` is scheduled instead (`scheduled: next window Sat 00:00`, `--json` `{"scheduled": true, "next", "edge"}`: `edge` `start`, or `end` while a window is open), and `--now` starts it at once, as a session no window's end stops; after a finished campaign, a new one; for a study that waits for a person to pick a point of its trade-off the next step it names ends with `study pick`. `--more H` (a scheduled study): its finished run gets H hours more search time (`budget.hours` grows by H), spent in its next window, never now: `Scheduled 18 min more for the next window (Sat 00:00)`, `--json` `{"scheduled", "run", "hours", "next", "edge", "words"}` |
| `study bakeoff SLUG --ref REF [--ref REF ...] [--wait [--timeout S]] [--json]` | a code study: each branch against the starting point on the held-back cases, with no search; exit 2 when a branch or the study is refused |
| `study pick SLUG ID [--gain MEASURE]... [--may-lose MEASURE=AMOUNT]... [--report MEASURE]... [--goal FILE] [--run ID] [--show] [--wait [--timeout S]] [--json]` | a study that trades measures: the point `ID` of a finished run's trade-off (default: the latest run), checked on the held-back cases, at most three per study. It prints which pick it is ("pick 1 of 3") and each measure's role in words, pre-filled from the search's numbers and changed by `--gain` (it must gain), `--may-lose` (how much it may lose: `3%` of the starting point's value, or a number in its units) and `--report` (shown, not judged; one measure must still gain, and the level stays the family's); `--goal` judges it under the goal of a YAML file, the study's first pick only. `--show` stops there and records nothing. The same point as the run's pick whose check was not finished, with no other roles, finishes that check. `--json`: the plan with `--show`, else `{"run", "pick", "started", "plan"}`, then with `--wait` this pick's answer, one per line; a refusal `{"ok": false, "error"}`. The plan has `id`, `settings`, `goal` (its trade-off document), `cases`, `measures` (`kpi`, `says`, `unit`, `direction`), `roles` and `prefilled` (`{measure: {"role": "must_gain" | "may_lose" | "report", "value", "relative"}}`), `words` (each role in a sentence, in the measures' order), `gain_pct`, `noise_pct` (what the search showed), `notes` (among them, for a measure that may lose and that the search shows exactly unchanged on every case of the point, how much the held-back cases can then show and that it may be reported), `reread_of` (the pick whose stored runs answer it, else `null`) and `pick`: `{"n", "ordinal", "allowed", "finishes"}` -- the number it is to be declared with in `picks.json`, its place among the picks that count ("pick 1 of 3"), `allowed` (3), and `finishes`, `true` when it finishes the run's pick whose check was not finished (the document is then that pick's as declared: `prefilled` equal to `roles`, no `notes`). With `--wait` it says this pick's own answer, its line as the verdict's `picks.used` has it, and when the run's answer is another pick's, "The run's answer stays pick 1's: <its line>", then the verdict's advice; `--json` prints this pick's entry of `picks.used` with `standing` (the run's standing pick) and `standing_line` (its line when it is another pick, else `null`). With `--wait`, a pick its process refused (another session declared pick n first, or it was finished meanwhile) is said in a sentence, `pick n (ID) was not checked: <why>`, never with another pick's answer. Exit 0 started or shown (with `--wait`, as `study wait`), 1 an unknown study, or refused by the launcher (the study runs, another study's run has the computer, or another session is starting a pick of it), 2 refused by the plan (no such run or point, the starting point, a point without full-case data or that broke a limit, roles already checked, the same settings in another run, a measure outside the study's picks, a fourth pick, a pick not finished) or, with `--wait`, by its process, 4 `--wait` timed out |
| `study stop SLUG [--json]` | asks the running run to stop, or takes a queued one out of the line; on a scheduled study it also pauses the campaign (`study start` resumes it) |
| `study status SLUG [--run ID] [--json]` | the state line; `--json` the document the app's Running screen reads |
| `study watch SLUG [--every S] [--json]` | the status every `S` seconds (default 5) until the run ends; starts a queued run |
| `study wait SLUG [--timeout S] [--json]` | returns when the run has ended: exit 0 with the verdict when it is done, 1 when it stopped or failed, 4 on timeout; starts a queued run. On a scheduled study, when the campaign has its answer: 0 with the verdict, 1 when it paused or ended without a finished run |
| `study verdict SLUG [--run ID] [--json]` | the verdict and what to do about it; `--json` the verdict document |
| `study report SLUG [--run ID] [--markdown \| --json]` | the report: Markdown for people, else the verdict document |
| `study rerank SLUG --goal FILE [--run ID] [--json]` | a finished run's combinations ranked again under the goal in `FILE`, without a run ([below](#re-ranking-a-finished-study)): the curve, its notes and where the document is; `--json` the trade-off document. Exit 2 when the goal file or the run cannot be read, or the run cannot be ranked again |
| `study export SLUG --diff [--run ID] [--json]` | a code study: the best combination's change as `runs/<id>/best.patch`, and its path; exit 2 for a settings study, or when the starting point stayed the best or the search did not run |
| `study pr SLUG [--run ID] [--base BRANCH] [--draft] [--yes] [--json]` | a code study: prints what it will do; with `--yes` makes the branch, pushes it and opens the PR. Exit 0 printed or done, 1 failed while doing it, 2 refused |
| `study open SLUG [--no-browser]` | prints the study's address in the app, starting the app (`app --service`) when none runs, and opens it |
| `app [--home DIR] [--port N] [--no-browser]` | the app in the browser ([The app](#the-app)); a second `app` on the same library opens the first |
| `app --service` | the app with no browser or console: it logs to `<home>/app.log` (rotated at 5 MB, two kept) and keeps campaigns' windows |
| `app stop [--home DIR]` | stops the app of this library cleanly; exit 1 when it did not stop within 10 s |
| `app install-startup` / `app uninstall-startup` | start `app --service` at logon, or no longer. Windows: registers (or removes) the logon task "evolvekit app" and prints what it runs; macOS and Linux: prints the launchd agent or systemd unit to install, and the commands. On Windows this is not yet tried on a real logon |
| `app --clock ISO --clock-speed N` | a rehearsal clock for campaigns, from `ISO` (local when it has no zone) at `N` times real time (1 to 3600): windows follow it, runs keep real time; Home says so |
| `study preview \| compile \| run FOLDER-OR-SLUG` | one solve at the starting values; the plan into `runs/<id>/`; the whole study in the foreground |
| `harness discover (--program PATH \| --python PATH --module NAME) [--json]` | what an application exposes, before a harness exists ([Harness commands](#harness-commands)) |
| `skill list` / `skill install [--dir DIR] [--force]` | the skills that ship with evolvekit ([For coding agents](#for-coding-agents)) |

Every one takes `--home DIR` for another library home, except `skill` and
`harness discover`. Exit codes: 0 success; 1 a problem the message names (a
missing study, a study already running, a refused file); 2 a configuration
or validation error, and `study check` with problems; 4 a timeout. Ctrl+C
stops `wait` and `watch`, never the run.

- **The preview** solves the smallest training case at the starting values,
  and keeps its tables (`preview/tables.sqlite`, with `orig_*` copies of the
  request tables) and its timing.
- **The automatic plan** turns that timing and `budget.hours` into rounds and
  combinations per round, keeping back the time the final check needs. With
  AI help, each round also pays the time the AI takes to write its changes,
  one after another: the plan assumes about 10 s for a reply (`diff`,
  `rewrite`) and 30 s for a change by the coding agent (`agent_patch`), and
  its line says what it assumes per change (`about 3 rounds, about 21
  combinations tried (assumes about 20 s for each AI change), …`). When
  the hours buy fewer than three rounds it says so, with three concrete ways
  out: fewer cases, a shorter time limit, or more hours.
  `plan: {auto: false, children: 4, generations: 6}` overrides it.
- **The screen.** With six or more training cases and a time limit of at
  least 10 s, each round first runs every combination on a few cases at a
  quarter of the time limit, and only the best two go on to every case. After
  each round the study checks that bet: does the short run put the
  combinations in the same order as the full one? When it agrees only weakly,
  one more combination a round goes on to every case; when it disagrees two
  rounds running, or would send every combination on anyway, the screen is
  switched off and every combination runs on every case for the rest of the
  study. The run log says each change in a sentence. The order is compared
  over the combinations that went on only, so the agreement reads low; in a
  simulation of ten rounds, a short run that agrees well was switched off
  about 1 % of the time, and one that says nothing about the full run sent
  more on about 91 % of the time
  ([`promote.adapt`](#how-it-works), *A screen that checks itself*).
- **The search seed** is drawn anew for every run (`new_seed`): two runs of one
  study, "Run it again" and "Duplicate" included, draw different combinations.
  It is no `study.yaml` key. The run records it as `search.seed` in its
  `evolvekit.yaml` and as `seed` in `study-run.json`, and "The run" tab shows
  it as "Seed". A run that is resumed or continued keeps its seed; to
  repeat a run exactly, compile with its recorded seed. The environment
  variable `EVOLVEKIT_SEED=<n>` pins the seed of every new run to `n` (the test
  suite sets it to 1).
- **The run** is an ordinary run directory, `runs/<id>/`, with
  `study-run.json` (what the harness's runner reads: the study's own measures
  under `kpis`, and every other measure the harness declares under
  `kept_kpis`, which the runner reports on every run too; they are computed
  after the study's own, within 2 seconds together (less when the run is
  closer than that to the limit it is stopped at; the runner knows the limit
  from `--time-limit`, else from `time_limit_s`, so a stage `timeout` set by
  hand below either is not seen), and one that cannot be computed is left out and fails nothing; a name
  [`evaluate.kept_kpis`](#measures-that-are-only-recorded-evaluatekept_kpis)
  refuses is not among them), a copy of `study.yaml`
  as it was when the run started (its results and any later final check
  read that copy, so editing the study afterwards changes nothing about the
  run) and `job.json`, which says where the job is: `search`, `check`,
  `done`, `stopped` or `failed`. Its `plan` is the plan the run started
  with; after every round the search re-plans from the rounds measured and
  adds `rounds_done`, `rounds_left` (the rounds the search time left buys:
  `floor((search_s - active seconds) / measured round)`, `null` until the
  first round) and `measured` (`{"round_s", "ai_child_s"}`: the median
  round's evaluation seconds plus `children` times the AI's measured seconds
  per child, adopted and older rounds left out of that ratio; `null` until
  the first round). The planned numbers stay; "At this pace the time
  buys about k of N planned rounds" reads `rounds_done + rounds_left`. The search's own time stop
  starts no round the longest of the last two would not let finish, so after
  a slow round it may run one round fewer than `rounds_left`, which counts the
  median round.
  **A search that has settled ends early** (`harness/plan.py`'s `converged`, read from the
  round events after every round, so a resumed run answers as the
  uninterrupted one would): the bar is the starting point's best; a round
  whose best beats it by more than the noise sd (`max(1e-6, 1e-9·|bar|,
  noise_sd)`) moves the bar there, any other round counts as flat, and a
  re-evaluation of the best moves the bar, never the count. A round that was
  a spread over the whole box (`search.spread_rounds`) and did not move the
  bar is not counted as flat: it took no step from the best, so it cannot
  show that the steps have stopped. After
  `max(3, ⌈rounds / 3⌉)` flat rounds in a row -- `max(3, ⌈rounds / 2⌉)` once
  a round of a one-goal search has moved the bar: a search that found
  something is given longer than one that never did, because a slow gain
  under noise goes on between flat rounds (on `benchmarks/search_quality` at
  about 120 combinations, a solver that is already tuned ends 0.10 points
  nearer the best, range 0.05 to 0.15, for 12 % more runs; a search with
  nothing to gain still saves 30 % of its runs) -- with `stop.min_big_steps`
  big steps tried among them in a run that takes big steps, and no round from
  before these events among them -- the search ends with the stop reason
  *converged: no round gained beyond the noise for k rounds*. One sd, where
  the stop policy's patience uses half a sd: the stop policy keeps a run going
  on any likely step, this rule ends one only when the steps have stopped.
  Rounds or generations set by hand (`plan.adjusted`) are a decision: the run
  re-plans, but never ends early. Measured on seeded simulations (6 planned
  rounds, 8 combinations a round, measured sd 1, 4000 studies each): a flat
  search is called settled within its rounds in 95.4 % ± 0.3; one gaining 1 sd
  a round in 3.6 % ± 0.3; 0.5 sd a round in 50.4 % ± 0.8; and **0.25 sd a round
  in 81.4 % ± 0.6** -- the cost of a one-sd bar: a slow, steady gain is called
  settled in most studies. (These four rates were measured with the
  window of a third for every search; a search that has gained now gets half.) TPE's proposal scores (`tpe_ratio` on each
  `generation_finished` event, the round's largest log density ratio) are
  recorded for engineers and not read: TPE first proposes in round 2, and the
  scores barely tell a settled search from an improving one.

  **A trade-off study settles when its curve stops growing.** The rounds of a
  study that trades measures (`evaluate.score.measures`) have no one best, so
  no bar: a round is flat when its event says `curve_changed: false`, i.e.
  when no new combination on the full cases grew the trade-off. One grows it
  when no single combination of the trade-off reaches it, on every measure,
  within the noise: 1.75 sd of one combination's mean, with the sd as
  estimated. That margin is not widened for an estimate of few degrees of
  freedom, as the curve's and a limit's are: a wide margin there says less of a
  combination, and here it would end more searches that still gain. The
  trade-off it is held against is the one as of the last round that grew it, so
  slow progress adds up. Any other round, also one that does not say, starts
  the count again. The search
  ends after `max(measures + 1, ⌈rounds / 3⌉)` flat rounds in a row (at least
  3 for two measures and 4 for three: the first balances ask for each end and
  for the middle, and fewer flat rounds could mean only that one end was not
  asked for), under the same conditions on big steps and hand-set rounds, with the
  stop reason *converged: no round added to the trade-off for k rounds*. A run
  killed between a round's rows and its event has no record of that round. The
  next round's event says how many rounds in a row added nothing
  (`flat_generations`, where the lost one is counted as `work/balance.json` has
  it), and the count goes on from there; a round after a gap that does not say
  it is not flat. So a lost round makes a study settle at most one round later
  (more only where it held a big step that is waited for), and never earlier.

  Measured through this rule on made-up studies (2000 studies a cell, standard
  error at most 1.1 percentage points; the first flat cell 8000;
  `test_how_often_a_trade_off_study_is_called_settled` re-measures a part):
  how many are called settled within their planned rounds. The model: the
  noise of one combination is normal, independent between measures, 1 sd on
  each, and known; a round adds 8 combinations with full data (in brackets 2,
  as when a screen promotes two), all with that round's true values: r − 1
  times the gain in round r, or in the last two rows a point drawn evenly on
  a quarter circle (three measures: an eighth of a sphere) around the starting
  point, anew for every combination.

  | | two measures, 6 rounds | two, 12 rounds | three, 6 rounds | three, 12 rounds |
  |---|--:|--:|--:|--:|
  | flat: every combination equals the starting point | 97 (96.6) % | 100 (100) % | 76.5 (67.7) % | 100 (99.95) % |
  | a gain of 1 sd a round on every measure | 0.4 (6.7) % | 0 (0.4) % | 0 (0) % | 0 (0.05) % |
  | a gain of 0.5 sd a round on every measure | 33.8 (50.4) % | 16.1 (39.9) % | 0.4 (4.2) % | 1.5 (9.6) % |
  | a gain of 0.25 sd a round on every measure | 78.7 (84.0) % | 91.1 (92.8) % | 21.7 (29.5) % | 62.6 (69.6) % |
  | a gain of 1 sd a round on one measure only | 12.1 (30.6) % | 1.2 (11.1) % | 0.5 (3.3) % | 0.8 (6.1) % |
  | a gain of 2 sd a round on one measure only | 0 (0.7) % | 0 (0.05) % | 0 (0) % | 0 (0) % |
  | random points of an outward curve of radius 3 sd | 91.9 (82.3) % | 99.95 (99.6) % | 52.3 (38.1) % | 99.5 (98.2) % |
  | random points of an outward curve of radius 10 sd | 71.1 (47.4) % | 98.9 (94.4) % | 2.3 (1.2) % | 75.5 (44.9) % |

  The same with the noise estimated: one estimate per measure with 2 degrees
  of freedom, drawn once per study, independent between measures, and kept (8
  combinations a round, in brackets 2; 2000 studies a cell, standard error at
  most 1.1 points; the cell of 4.9 % 21 500, 0.15). **That is the ordinary study of a
  program whose results vary from run to run**: `limits.runs_per_case` is 1
  unless it is set, so nothing is measured twice but the starting point, whose
  three runs (2 degrees of freedom) stay the estimate for the whole search;
  with a screen that promotes two, its column is the one in brackets. With
  `limits.runs_per_case: 2` or more every combination on the full cases adds to
  the estimate, and the study moves towards the table above. Other models of
  the estimate give other numbers:

  | | two measures, 6 rounds | two, 12 rounds | three, 6 rounds | three, 12 rounds |
  |---|--:|--:|--:|--:|
  | flat: every combination equals the starting point | 87.4 (86.7) % | 98.6 (98.7) % | 50.4 (50.2) % | 94.3 (94.6) % |
  | a gain of 1 sd a round on every measure | 1.5 (6.3) % | 0 (1.0) % | 0 (0) % | 0 (0.3) % |
  | a gain of 0.5 sd a round on every measure | 25.3 (39.2) % | 17.2 (29.6) % | 0.9 (3.7) % | 3.4 (8.1) % |
  | a gain of 0.25 sd a round on every measure | 56.6 (66.9) % | 65.8 (73.8) % | 12.7 (20.2) % | 30.5 (44.6) % |
  | a gain of 1 sd a round on one measure only | 11.7 (26.0) % | 4.9 (12.6) % | 1.1 (4.5) % | 2.9 (7.9) % |
  | a gain of 2 sd a round on one measure only | 0.2 (1.5) % | 0 (0.05) % | 0 (0) % | 0 (0) % |
  | random points of an outward curve of radius 3 sd | 77.0 (69.4) % | 97.1 (95.1) % | 32.7 (27.1) % | 86.5 (84.7) % |
  | random points of an outward curve of radius 10 sd | 54.8 (36.5) % | 87.5 (78.3) % | 3.5 (1.3) % | 46.8 (31.3) % |

  What it costs: a slow gain is called settled in most studies of two
  measures, and a gain of 1 sd a round on one measure alone, over 6 rounds, in
  12 % at 8 combinations a round, 31 % at 2, and 12 % and 26 % with the noise
  estimated that poorly. Three measures over 6 rounds settle in 76 % when
  every combination equals the starting point (8 a round; 50 % with the noise
  estimated that poorly); the others run their planned rounds. In the first
  six rows all of a round's combinations have the same true value. A search's
  may not, and it may be called settled too early more often: of 110 made-up
  searches (seeds 500-549 and 700-759 of the two-measure problem of
  `benchmarks/tradeoff_toys.py`, noise 0.1, 8 a round, 6 rounds) 49 % ± 5 would
  have stopped before the last round, for 6 points less of the area (measured in
  review, not re-run by a test). **A deterministic study on a smooth curve
  rarely settles**: without noise every combination that is not reached grows
  the curve, however little, so it runs its planned rounds. It does settle when
  its combinations repeat one another (settings of few choices) or lie on a
  plateau: an equal one adds nothing. Made-up studies of two measures without
  noise, their combinations random points inside a quarter circle (a
  half-normal depth of 20 %): called settled in 0.05 % over 6 rounds and 0.1 %
  over 12 at 8 a round, in 1.1 % and 4.1 % at 2 a round. Spread evenly over
  the whole quarter disc, 0.5 % and 1.6 % (5.9 % and 16 % at 2).

  **A trade-off study ends with its curve.** It has no one answer, so its search
  ends without a final check of a best and without exports until a point of the
  curve is picked and checked: by you (`pick: wait`, `study pick`), or by the
  search itself at the bend (`pick: bend`) or first in the order of its levels
  (`pick: levels`) ([who picks first](#who-picks-first)). While none is, the run
  is `done` with *no point
  of the trade-off has been checked* (the verdict document's `decision` is
  `skipped`), `job.json`'s `search.best_id` is `null`, and `runs/<id>/` has
  `tradeoff.json`, the trade-off document under the study's own goal
  ([app.md](app.md#for-developers)). It is the one `study rerank` writes for the
  same goal, with three more notes: that no point has been checked on the
  held-back cases (only while no pick of the run is finished), how many rounds the
  search ran and how it ended, and how many combinations broke a limit. Once a
  pick of the run is checked ([below](#picks-of-a-trade-off)), `final` is its
  standing pick and the run has that point's exports. The app serves it, as
  written, at `GET /api/studies/<slug>/tradeoff` (`?run=`, and `?goal=` for a
  re-ranked one) whenever it is on disk, with the study's picks now (`picks`,
  as the verdict document has them), each point's and the start's number in the
  Combinations table (`n`), the run's re-ranked documents (`others`), whether a
  point can be picked now and why not (`can_pick`, `why_not`; never from a
  re-ranked one) and `served` (`run`, `goal`, `written`, `searching`: true only
  while a search after the run's search ended is launched, before it begins);
  `picks` is `null` when `picks.json` cannot be read or the run trades no
  measures (a re-rank of a one-measure run).
  **Better than today on every measure, beyond the noise.** The document says
  which points simply beat the starting point: `better.ids`, and `beats_start`
  on each point. A point counts when it has full-case data, breaks no limit and
  its gain on *every measure of the goal* is above that point's own noise
  margin (`noise_pct`, the "±" the page shows beside the gain; two sd of one
  run over the root of its runs). It is the rule the
  [two-goal benchmark](20261214-search-two-goals-improved.md) measured: it keeps
  97 % of the true points where a real gain on both goals exists and leaves
  almost none where there is none. A measure of the goal whose noise was not
  estimated cannot be read this way, so no point is counted while one is
  unknown (`better.unknown` names them). The route adds `better.says`, the
  sentence the tab opens with ("2 points are better than today on every
  measure, beyond the noise: combinations 3 and 7." or "No point is better than
  today on every measure beyond the noise: each one gives something up."), and
  `better.row`, the Note of those points' rows. Documents written before this
  have no `better`; their tab says neither. Without one it answers in one
  sentence why ([app.md](app.md#for-developers)). While a pick is checked the
  file stays; a run that searches again (more time, a resume) removes it when
  that search begins, so the tab says "The trade-off is drawn when the search
  ends." again until it ends. The
  study page's Trade-off tab offers *Pick this point* where `can_pick` is true
  (a point with full-case data, no limit broken, a gain of every measure, not the
  starting point), and says `why_not` above its table otherwise; its panel shows
  the plan of `GET …/pick` and sends the roles a person changed to `POST …/pick`.
  In the Combinations table (`GET …/combinations`) each combination with a
  finished pick of the run has `checked`, the decision of its latest pick (by its
  `n`). `tradeoff.json` is written whenever a search ends, also one that
  was stopped, resumed or given more time, but not when it was aborted, its
  starting point has no full-case results or nothing but the starting point ran;
  a search that goes on first removes the one of its earlier end. A document that
  cannot be written or removed is a line in the log; `study rerank` can make it
  later. The verdict document's `tradeoff` names it (`null` while there is none),
  and has no `rule` until a pick is checked: no point is judged by it. Before the
  run the plan says that the final check's time is kept for checking a point you
  pick and that none is checked yet (with `pick: bend` or `levels`, "a final
  check of the point picked on N held-back cases"). The app's documents have
  `goal.tradeoff: true`, and `goal.first` is the
  words of the first measure, the only one `goal.direction` goes with
  ([app.md](app.md#for-developers)). The starting point's settings stay the ones
  to keep until a pick says *use*. The time a settled search saved is not spent;
  a pick's check has time of its own ([below](#picks-of-a-trade-off)).

  When a search has settled, `job.json`'s `search` has `converged: true`, `flat_rounds`, `window`
  and `used_s` (the active seconds when it ended). **The time saved is the
  final check's allowance for its one extension**: the check's time left
  counts from the run's start, so the hours the search did not use pay for
  more runs per held-back case -- still at most 12 per case, still read at
  most twice, and only while more runs can help (*more runs, or more cases*,
  below). `final.saved` records it: `{"s", "spent", "why"}`, the seconds of
  search left unspent (`search_s − used_s`, never below 0), whether the
  extension spent them, and `why`: `extended`, `cases` (`check.limited_by`),
  `answered` (the first read was not *keep*, or every run alike) or `at_cap`
  (no run could be added: 12 already, no time for one, or a stop). Through
  the real `execute._extend_check` with that allowance, null studies (no true
  gain, 4 held-back cases × 3 runs, extended to 12) read *use* in 8.8 % ± 0.14
  (40 000 studies, runs noisier than cases or pure run noise): under the
  rule's 10 %. The verdict's `converged` key says where the time went.
  `python -m evolvekit study stop depot-a` ends it cleanly.
- **The Overview chart** (*Best so far, over time*) compares each combination with
  this run's starting point, including a warm start, not necessarily the harness
  defaults. Changes are relative percent, not percentage points, and change of
  the plain averages. The line is the status document's `best.steps`, so it ends
  at the status figure: finished full looks that the ranking counts, a point per
  finished round. A combination that breaks a rule is left out: it stays on the
  chart as a cross and does not move the line. Selecting a dot does not check
  it: the chart calls it checked only when it is the one a completed final check
  compared, never when that check was skipped, stopped or missing.
- **The final check** runs the best combination against the starting point
  on the held-back cases, several runs per case (the plan says how many),
  with the paired statistics of
  [`confirm`](#after-the-run-is-the-improvement-real-confirm-and-export), in
  `runs/<id>/confirm/final/`. Its verdict is the study's one answer: `study
  verdict`, the report and the app all show the same sentence.

What `study.yaml` can say:

| Key | Says |
|---|---|
| `vary.settings` | per setting: `tune` (within the harness's range), `{tune: true, low, high, start}`, `{fixed: value}`, or `default` |
| `vary.data` | data changes: `{lever, column, where, mode: scale \| set \| add, low, high, start}` |
| `vary.code` | a change to the application's source: `{repo, from, open, brief}` ([code studies](#code-studies)) |
| `constraints` | `{says, expr}` over the tuned values (`truck_per_km >= van_per_km`), which the search never breaks; `{says, sql}` over the changed request, checked on every case before solving |
| `kpis` | `{from: harness}`, `{template, params}`, `{sql, direction}`, or `{weighted: {kpi: weight}}` |
| `goal.levels` | one KPI; or up to four in order of importance, each but the last with `equal_within` (`"1 %"` or a number), as in [goals in order of importance](#goals-in-order-of-importance-evaluatescorelevels); or one weighted KPI. Two levels or more are, where the study allows it, searched as a trade-off of them and the first point in their order is checked as a pick ([who picks first](#who-picks-first)) |
| `goal.measures` | instead of `levels`: two or three measures of the study, each `{kpi, direction, at_worst}`: the study searches along [the trade-off between them](#a-trade-off-evaluatescoremeasures) and ends with its curve. `direction` is `lower` or `higher` and has to be given; `at_worst` (`"10 %"` of the starting point's value, or a number in the measure's units) is the most a combination may lose on it. Each names an entry of `kpis`; whether it is `positive` comes from the harness, so one written in SQL, a template or a weighted sum is compared as a difference. Not together with `goal.levels`, a code study, a schedule or a run per kind of case; a measure the data changes distort is refused |
| `pick` | who picks the first point of a trade-off to check ([who picks first](#who-picks-first)): `wait` (a person; the default of `goal.measures`), `bend` (the search, at the bend of the curve; with `goal.measures`) or `levels` (the search, the first point in the order of `goal.levels`; the default of two levels or more when the study can be searched as a trade-off of them). Left out, it is decided when the study runs; refused beside a goal of one measure, `levels` beside `goal.measures`, `wait` or `bend` beside `goal.levels`, and `levels` where the levels cannot be traded |
| `guardrails` | `{kpi, max}` or `{kpi, min}`: a candidate that breaks one is out of the running, as a [gate](#gates-conditions-every-candidate-has-to-meet-evaluategates) |
| `inputs` | the extra files a harness asks for, such as PyVRP's `solver_settings` to start from |
| `schedule` | `{windows: [{days, from, to}], until, keep_awake}`: the hours the study may run in, local wall-clock time; `budget.hours` is then the whole campaign's search time; `keep_awake: false`: a scheduled session lets the computer sleep ([campaigns](#studies-over-time)) |
| `warm` | `{from, run, at, ranked}`: written by `study new --warm`: the finished study (and its run, finished `at`) whose winner is the starting point; `ranked`, only when the tuned settings were chosen by importance, the settings in the order they went with the measure |

**The comparability trap.** A data change that alters what the solver *sees*
— costs, weights, penalties — also alters every KPI computed from what it
saw. The harness marks those KPIs (`changes_with_levers`: PyVRP's
`solver_cost`), and a study that varies data must judge success by a KPI of
the untouched request instead (`real_cost`, `deliveries_per_hour`).
`harness check` warns when a study template gets this wrong.

### Re-ranking a finished study

```
python -m evolvekit study rerank depot-a --goal cost-and-vehicles.yaml
```

Every run of a study records every measure its harness declares, so a finished
run can be ranked under another goal without running anything. The goal file:

```yaml
goal:
  measures:                                  # 1 to 3
    - {kpi: cost, direction: lower, at_worst: "2 %"}
    - {kpi: vehicles, direction: lower}
  balance: {cost: 2, vehicles: 1}            # optional: how much each counts
guardrails:                                  # optional
  - {kpi: late_stops, max: 0}
```

| Key | Says |
|---|---|
| `goal.measures` | one to three measures, each `{kpi, direction, at_worst}`. `direction` (`lower` or `higher`) is the goal's own, whatever the harness says. `at_worst` (`"2 %"` of the starting point's value, or a number in the measure's units) is how much may be given up: a combination that gives up more, by more than the noise, breaks a limit |
| `goal.balance` | a weight above 0 per measure of `goal.measures`, each at least 5 % of their sum: the combinations are then ranked by the measure that is worst off under these weights, each read over the range the curve spans. Without it, two or three measures give a curve and no order |
| `goal.levels` | instead of `measures`: one to four measures in order of importance, `{kpi, direction, equal_within}` as in `study.yaml` (`direction` is required here); the first three are the measures of the curve |
| `guardrails` | the limits in force, as in `study.yaml`, in place of the study's (`[]`: none); without the key, the study's, as the search judged them |

Every `kpi` is a measure of the study or of its harness. A measure the harness
marks `changes_with_levers`, or a weighted sum with such a part, cannot be a
goal of a study with data changes. A study says the same
`goal.measures` to [search along a trade-off](#a-trade-off-evaluatescoremeasures), but of two or three
of its own `kpis`, where a re-rank takes one to three, also the harness's other measures; `balance` is a
key of this file alone.
Unknown keys are refused by name.

- **Where the numbers come from.** The run's rows with their re-evaluations
  (`runs.jsonl`, `reevaluations.jsonl`), the starting point as its row was
  written. Full data means: the final stage was finished, and nothing failed,
  was raced out or is missing. A combination that was stopped because it gave
  an earlier one's results has full data when it finished the final stage. One
  that was never run (a repeat, or refused before it ran) is not in the
  document. A measure the search compared case by case, each case counting the
  same, is compared so here; a goal with levels reads each measure in its own
  units.
- **The curve** holds the combinations no other one beats: at least as good on
  every measure and ahead on one by more than the noise. The noise is the
  run's own estimate per measure at the final stage (`work/noise.json`); a run
  without one is read from the spread its rows record. With one run per case,
  where the same combination gave the same numbers again, the study's own
  measures have none; the harness's others were not part of that check, and have
  none when the starting point's extra runs say they repeat too, else what
  those runs spread. A measure nothing was estimated of counts as having none:
  its `noise_pct` is `null`, and a note says so when it is in the goal. A
  combination run again counts the runs of the measure that has the fewest.
- **Changed limits** are judged on every run of every case the run's events
  have: a combination that breaks one says `Late stops = 3 on depot-7 (limit:
  at most 0)`, and one whose runs lack the measure says `Late stops was not
  recorded`. Later runs of the best (`reevaluations.jsonl`) have no events, so
  they are not judged again. Under the study's own limits (no `guardrails` in
  the goal file) a combination the search kept out for a limit stays out. One
  it kept out only for what it lost on a traded measure (the search's
  `at_worst`) is judged by the goal file's own `at_worst` when it has full data:
  the re-rank's own `at_worst` decides, so it may be on the new curve, and a pick
  of it under that goal (`study pick --goal`) is judged so too. Without full data
  it says `gives up more than 8 % on Cost`. The study's own `tradeoff.json`
  keeps the search's gate.
  When a measure of the goal does not count broken
  rules (its `guard` in the harness) and no limit in force is on the measure
  that does, a note names the limit to add.
- **The document** is `runs/<id>/tradeoff.<name>.json`, `<name>` the goal
  file's name without its ending, reduced to letters, digits, `_` and `-`
  (`goal` when nothing is left); the same name writes it again, and two names
  that reduce to the same one (`a b.yaml`, `ab.yaml`) write the same file. Its keys are in
  [app.md](app.md#for-developers) (*The trade-off document*). No other file is
  written.
- **What it cannot do.** It reorders what the search found under its own goal.
  Combinations that only reached the quick look have no full-case results, so
  they cannot be on the curve. A combination picked from it needs a check of its
  own, which counts as one of the study's three picks, because the held-back
  cases are the same: `study pick SLUG ID --goal FILE` for the study's first
  pick, and later picks judge only measures of the first one's goal
  ([picks of a trade-off](#picks-of-a-trade-off)).
- **Refused**, in one sentence (exit 2): a run that has not ended, a bake-off,
  a campaign's run, a run per kind of case, a code study, a run whose starting
  point has no full-case results, and a goal file that cannot be read.

### Who picks first

`pick` in `study.yaml` says who picks the first point of a trade-off, once the
search has ended: a person (`wait`), or the search itself, at the bend of its curve
(`bend`) or first in the order of the goal's levels (`levels`).

**Goals in order are searched as a trade-off of their levels** when a study of two
levels or more is started (`study start`, `study run`, `study compile`, the app's
plan and `study check` decide it the same way, once): unless it changes code, has
a schedule, runs per kind of case, holds back fewer than two cases, or has a level
whose measure its own data changes move. Such a run compiles the first three
levels to `evaluate.score.measures` (no `at_worst`: the order itself says what may
be given up; a fourth level is recorded and ranked by, never traded), its
`tradeoff.json` has `goal.levels` and a `rank` per point, and its copy of
`study.yaml` (`runs/<id>/study.yaml`) ends with the line `pick: levels` (or is
written whole when the line cannot be added). Every other study, and every run
started before, is searched and checked as it always was: a run's copy of goals in
order without `pick` is such a run, and a copy of `goal.measures` without `pick`
waits. A study of one level is not traded either. Goals in order that are not
traded (one level, a study that cannot be, a run started before) are checked once,
as [`confirm`](#after-the-run-is-the-improvement-real-confirm-and-export) checks
goals in order: at 95 %, on the first level that is not equal. A draft's plan (Set
up's, `study compile`'s) says a study of goals in order in those words until its
cases are split: with fewer than two held-back cases it cannot be searched as a
trade-off yet; once two or more are held back, the plan says it is searched as a
trade-off of its levels.

**What this changes for goals in order.** A study whose levels are searched as a
trade-off is checked as a pick, the first of its three:

- *use* needs the chance a pick needs, as its own comparison is declared with
  it ([the level of a pick](#the-level-of-a-pick)), not the 95 % of a study's one
  final check;
- which level decides is settled from the search before the check (the roles
  below), not found on the held-back cases;
- on a level above the deciding one, *equal within the tolerance* is now *a loss
  beyond the tolerance is ruled out*: the check need not show the two equal, only
  that the point loses no more than `equal_within` there; the levels below are
  reported and not judged, as before.

The order and the tolerances can be changed afterwards (`study rerank` with a goal
of levels) to see which point comes first then; it is checked as one of the picks
left (`study pick`, pre-filled by the study's own order and changed with `--gain`
and `--may-lose`).

**The search's own first pick** is made when the search ends by itself (not
aborted, not stopped on request, not before its first round) and the run has no
pick yet; a run continued after a pick picks nothing more. It is checked as a pick
by hand is, with the roles pre-filled, and recorded with `by` `bend` or `levels`.
A pick of the levels' order gets its roles from the order: the first level on which
the point is half a tolerance or more from the starting point (as the ranking
counts steps), else the last level where the point is better, must improve; each level
above it may worsen by up to its `equal_within` (in its units where the starting value is
0), and the levels below are only shown. When the first point in the order is the
starting point the run ends `final: {skipped: "the starting point stayed the best:
there is nothing to check"}`; when it equals it within every tolerance,
`final: {skipped: "the best point equals the starting point within the
tolerances", decision: "keep", candidate}` and the verdict is *keep*. Whatever
would refuse a pick by hand (three picks used, one unfinished, the lock, a
`picks.json` that cannot be read, too few held-back cases or ones that share
content, no bend) ends the run `done` with `final: {skipped: <the sentence>,
tradeoff}`, never failed, and spends no pick. A hand pick of a run of goals in
order is pre-filled the same way.

### Picks of a trade-off

A **pick** is one point of a finished run's trade-off, with full-case results and
no broken limit, checked against the starting point on the held-back cases with a
role per measure of its goal: *must improve* (the check has to show a gain), *may
worsen by up to* an amount (it has to rule out a larger loss), or, for the levels
below the deciding one of goals in order, *only shown* (not judged). At least one
must improve. In `study pick`, the app's request and `picks.json` the roles keep
their names: `--gain` / `must_gain`, `--may-lose` / `may_lose`, `--report` /
`report`. The roles are pre-filled from the search's numbers: a measure whose gain in
the search is beyond its noise must improve; any other may worsen by the loss the search
saw plus one noise margin, rounded up to the next half percent and at least 1 %
(where a percentage says nothing, in its units, rounded up to two digits), never
more than its `at_worst`; when no measure gains beyond its noise, the one nearest
to it must improve and the plan notes *no gain was beyond the noise in the search*.
`study pick` (`--gain`, `--may-lose`) and the app change them until the check
starts; from then on they are fixed.

A study allows **three picks**, counted per study and by its held-back cases, for
ever: every run and every goal of the study counts against the same three,
because a check spends the held-back cases. **A pick cannot be undone**: once its
check has started it counts, whatever it said, also when it was stopped or its run
was later deleted. The picks are recorded in `<study>/picks.json`, one file for all
its runs and goals: `{"schema": 1, "entries": [...]}`, absent before the first. An
entry counts for a study when one of its `cases` (`{"name", "digest"}`) has the
content of one of the study's held-back cases (by name where a content cannot be
read), also after its run was deleted, and no entry is ever removed. The count is
of this folder on this machine: a copy of a study (duplicate, export, another
computer) has its own file and its own three, and re-checks the same held-back
cases with them: a person who acts on either study's *use* reads a false one about
17 % of the time instead of under 10 % ([who the 10 % is
for](#the-level-of-a-pick)). The count is by a held-back case's content: changing
the content of a held-back case file, even by re-saving it differently, starts a
new count for it. A `picks.json` that cannot be read
(torn, edited) refuses every pick, and nothing is written.

A pick needs at least two held-back cases of different content. It is refused
while two or more held-back case files hold the same content, because the check
would count that content once per file: keep only one of each in the study
before a point is picked. Nothing is spent or written.

- **Which measures later picks may judge.** The measures of the study's first pick
  (its `roles`) are the family every later pick's goal must lie in; a pick whose
  goal has another measure is refused, *the picks of this study judge deliveries
  per hour and cost, and waiting is none of them*. The first pick may be judged under
  a goal file (`study pick --goal`, at most three measures; only the first); its
  measures are then the family, so a later pick under the study's own goal is
  refused when that goal has a measure the file did not. A study whose `study.yaml`
  was edited between runs keeps its first pick's family.
- **Comparing picks.** Compare two picks by their per-case results, not only by
  their answers: a measure read by the signs of its held-back cases can read less
  sure than a point that gains less on it and is read by the posterior.
- **The same point with other roles** is another pick: it counts as one of the
  three, and where an earlier pick of that point in the same run finished on the
  same held-back cases, as they are now, with numbers of every measure it judges,
  it is read once on those stored runs and gets no new runs. Its allowance is read
  against the same stored starting runs: on a measure compared as a difference a
  relative allowance is a share of their mean (below). A held-back case changed
  since, or a measure those runs lack, gives it new runs of its own. The same
  point with the same roles, the same settings in another run, or under another
  name is refused.
- **Read once, or twice.** Only the study's first pick may be read a second time,
  with more runs per case, when its first read is open and more runs can help; the
  second and third picks are read once.

- **Fixed before the first held-back case runs**: `n` (of every entry), `ordinal`
  (the pick's place among those that count, "pick 1 of 3"), `run`, `run_started`
  (when that run first started: a run made later under the id of a deleted one is
  another run, and does not take over its unfinished pick), `id`,
  `settings`, `by` (`person`, `bend` or `levels`), `goal` (the file name of the
  trade-off document), `roles` (one per measure of the goal), `judged` (as the
  comparison has them), `level`, `fixed_at`, `label` (`pick-<n>`), `comparison`
  (relative to the study), `reread_of` (the pick whose stored runs answer this one)
  and `cases`.
- **How far its check came**: `state` (`checking`, `stopped`, `done`), `started_at`,
  `finished_at`, `active_s`, `seeds` (its runs per case), `begun` (the runs per case
  of the second read, written before its first run), `reads`, `decision` and
  `limited_by` (`cases` when more runs could not help).
- **The lock** is `<study>/picks.lock` (process, host and start), held by a check
  from its start to its end and by a run that is resumed, continued or checked again
  until `job.json` says so. Another one is refused while its process lives; one of a
  process that is gone is taken over; one of another computer, or that cannot be
  read, has to be deleted by hand. Beside it, `<study>/picks.launching` is there
  for the moment a pick's check is being launched (`study pick`, the app's Pick
  and Final check of a pick), so that two sessions never launch at once; the
  second is refused, and one left by a session that died is taken over after
  two minutes.
- **A process that dies** leaves a pick that checking the run again finishes: the
  same roles and level, the runs that finished are not repeated, a read whose runs
  are all there is read and not run again, and there is never a third read. Until
  then the run is neither resumed nor continued, and no other pick begins.
- **The files** are `confirm/pick-<n>/` in the run's folder (`comparison.json`,
  `results.json`, `comparison.md`, its events); the runs of the starting point are
  shared between the picks of a run (`confirm/picks/cache/`). A traded run is
  checked again only to finish a pick: `--seeds` is refused, a pick's runs per case
  are fixed by the study. The
  second read may take what the plan keeps for the final check, and never less time
  than the first read took.
- **`job.json`** of such a run has `search_finished_at`, while a pick is checked
  `check` with its `label` and `pick`, and as `final` the standing pick -- its latest
  *use*, else its latest finished one -- with `candidate`, `confirmed`, `decision`,
  `seeds`, `comparison`, `pick`, `picks` (the entries of the run's finished ones),
  `tradeoff`, and `unfinished` (a pick's number) while one is. A check that was
  stopped before any was finished: `{"stopped": true, "pick", "tradeoff"}`. The
  exports are the standing pick's. A resume or a continuation of a run whose pick
  is finished that is stopped, aborted or fails keeps that `final`: its pick's
  answer stays the run's on every page and in what evolvekit learned (which
  counts such a run as finished); a torn `picks.json` makes an export say
  so (the ledger's sentence), never "no combination has been chosen yet".
- **Which number says a pick.** Every sentence for people names a pick by its
  place among the study's picks that count (`ordinal`): "pick 1 of 3", "Use the
  settings of pick 1", the card's "(pick 1)", the report's list, "finish pick 1's
  check first". `n`, its number in `picks.json`, is the key everywhere else: its
  folder `confirm/pick-<n>`, `job.json`'s `final.pick` and `unfinished`, the
  verdict's `pick`, `picks.used[].n`, `--finish N`, and the sentences about
  `picks.json` itself. The two differ only once the study's held-back cases
  changed and earlier picks stopped counting.
- **What the documents say** ([app.md](app.md#for-developers) has every key): the
  verdict document of a run that trades measures has `picks` (`{"allowed", "used":
  [{"n", "ordinal", "run", "id", "by", "decision", "line", "roles", "comparison", "seeds",
  "reads", "at"}], "left"}` of the picks that count, `null` when `picks.json` cannot
  be read) and `pick` (its standing pick's `n`, or `null`); once a pick of it is
  finished it is that pick's check, with `measures` (per measure `kpi`, `label`,
  `unit`, `direction`, `role`, `allowed`, `allowed_pct`, `mean_pct`, `ci95_pct`,
  `range90_pct`, `worst_pct`, `bound_pct`, `range_pct`, `range_name`, `tied`,
  `by_signs`, `chance`, `chance_words`, `gain_chance`, `judged`, `read_on`,
  `compared_in`, `difference`), the same `bound_pct`, `range_pct`, `range_name`,
  `tied` and `by_signs` at the top for the measure the answer is read on: a pick's
  range is `range_pct`, between its bounds at its own level, so named (`range_name`,
  "99 % sure of each end" at 99 %: the change is above the low end with that
  chance, its sentence's "at least", and below the high end with it); the page and
  the report say it "Likely between 2.1 % worse and 6.0 % better (99 % sure of each
  end)"; `range90_pct` and `worst_pct` are the posterior's, for engineers,
  and `null` (with `ci95_pct`) for a measure read by its signs, which has no range
  anywhere. It has `rule` at the comparison's own level, and `chance_is` beside it: "The
  chance is how sure the check is, from the held-back cases, that a judged measure
  gains, or loses no more than allowed; the smallest one decides." The report and
  `study verdict` print it after the rule and the advice. In a pick's report a change
  says whether it is better or worse in the goal's sense ("9.8 % lower (better)"), the
  held-back table's column is the pick's ("Pick 1") and its outcome is on the measure
  the answer is read on ("Outcome on cost"), and its card line ends with the picks
  left ("· 2 picks left"). It also has
  `numbers_from` (`{"measure", "kpi", "role", "allowed", "unit"}`, the measure the
  answer is read on, whose figures and held-back rows the document gives; its
  `held_back` counts are those rows', of that measure) and the
  line "Use: …", "Keep: …" or "Worse: …". A document is a pick's check by
  `numbers_from.role` (or `pick`), never by `measures`: every finished document
  lists every measure there, and a pick's lists its judged ones instead. Before a
  pick is checked the run's `status` has no `rule` and no `rule_note`; after, the
  standing pick's rule, and `chance_is` as its `rule_note`. A run that trades
  measures has no `found`, `near` or `why_not_search`, and a pick's `check` is of
  `confirm/pick-<n>/`. While it searches its timeline and end plan no final
  check, unless its search picks its first point itself (`pick: bend` or
  `levels`, in a run with no pick yet), whose check is planned as one. A run's `status` has `picks` and
  `can_pick` (whether a point of it can be picked now), and `can_check` while a pick
  of it is not finished; a finished card has `picks_left` and, once one is checked,
  `pick`. `results`' `final` has `roles`, `pick` and `picks`; a side of `compare`
  whose answer is a pick's check (by `numbers_from.role` or `pick`) also has
  `final.chance_words`, `numbers_from`, `failed_more`, `pick` and `picks`, the
  verdict's. The Study and Compare pages caption a pick's chance with
  `chance_words`, said of the measure the answer is read on ("Least sure measure:
  cost, 98.9 % chance that it loses no more than allowed", or "… that it gains"), never with
  a one-measure check's 95 % words, and Compare heads such a side with the pick's
  place and its decision ("Pick 2 of 3: Use"; "The pick: Use" when `picks` cannot
  say its place), never one measure's figure. The time such a run
  took is its search plus the active seconds of its picks' checks.

#### On the Study page: the Trade-off tab

In the app a person sees the curve and picks on the Study page's **Trade-off**
tab, of a study whose goal trades two or three measures (`goal.measures`) or has
two or more goals in order of importance ([app.md](app.md#trade-off)).
It draws the run's trade-off document as `GET /api/studies/<slug>/tradeoff`
serves it and calculates nothing: on top the curve's sentence, "Each point is a
combination no other beats on every measure. Moving along it trades one measure
for another.", and the document's `notes`; one chart of the points, two
measures across and up (with three, a switch picks the two and the third is the
dots' colour), the starting point among them as "Starting point"; a table of
the points on the curve, each measure in percent against the starting point as
the search found it (not checked), the suggested ones with their `why`, the
points off the curve on request and those without full-case data apart; and,
per point, its picks of this run with their decisions ("pick 2: Use"). A point
is picked from its row, its card on a phone or its dot ("Pick this point"):
only where the served `can_pick` is `true`, never the starting point, a point
without full-case data, one that broke a limit nor one without a gain of every
measure; otherwise the tab says `why_not` as the server
words it. The panel under the table shows what `study pick --show` shows
(`GET …/pick`: "Pick 1 of 3: …", the roles pre-filled, what each measure may
lose; where the points carry measures the goal does not trade, "The check
judges only these measures; … not part of it.") and *Check this pick on the
held-back cases* starts its check (`POST
…/pick`); a refusal, another session's pick among them, is said in the server's
sentence and the tab redraws with the ledger's picks. A re-ranked document
(`study rerank`, `tradeoff.<goal>.json`) can be shown from the tab's *Goal*
list, read-only: "A pick is checked under the study's own goal; to pick under
this one, use evolvekit study pick --goal FILE." While no document is written
(the search runs, or runs again after more time or a resume; the run was
stopped before its search ended; the file is torn; an older run; a run of goals
in order not searched as a trade-off, with the reason) the tab says why in one
sentence; while a pick is checked the curve stays. Where the points carry a
measure the goal does not trade, the table's first line says "The curve is on
…; … shown, not traded.". On Compare, a side whose check
is a pick heads with its place and decision ("Pick 2 of 3: Use"); a pick's range
is of the measure it is read on (`numbers_from.kpi`), so two sides not read on
the same measure are not ranked by their ranges: Compare says each side's answer
and "Each pick is read on its own measure: read each side below."

#### The level of a pick

A study's one final check says *use* at a chance of 95 %. A pick is one of up to
three checks on the same held-back cases, chosen by someone who has seen the
search's results and the earlier checks' answers, so it needs more. Two rules
hold. **Every pick is judged as one of three**, whatever the number used: a study
that only ever checks one pick still needs the chance a pick needs. And **a
pick's answer never changes when a later pick is checked**: nothing a later pick
reads is applied to an earlier one. **The level is the comparison's own**: it is
set once, when the pick is declared, from the size of its family and the number
of held-back cases of different content (`confirm.pick_alpha`), written into the
comparison (`pick.level`) and into `picks.json` (`level`), and every sentence,
document and reader takes it from there. A pick declared at one level keeps it,
whatever the rule says later. How it is set:

- `confirm.PICK_ALPHA` is 0.01: *use* needs a chance of 99 % on every judged
  measure;
- `confirm.PICK_ALPHA_STRICT` is 0.006, 99.4 %, when the family has four measures
  (a goal of four levels), or when the study holds back fewer than
  `confirm.FEW_CASES` (4) cases of different content: three held-back cases are
  read at it, and two (`picks.MIN_CASES`, the fewest a pick is checked on);
- *worse* when a judged measure's chance is at most 5 % divided by the number of
  judged measures, since any of them can call it.

The level is set by the held-back cases declared, also when some give no result;
the comparison then reads fewer cases at that level. The rates below were measured
with every held-back case giving a result: where some give none, each comparison
still holds its own level, but a chooser has a little more room, and the false
*use* of such studies may lie a point or two above them. In the sentence of a
*use*, x in "gains at least x %" is the bound of that measure's own gain at the
pick's own level (the value its gain is above with that chance, rounded to the
nearest tenth), and the chance beside it is the smallest of the judged measures'
own chances (each of a gain, or of no larger loss than allowed): each passes with
at least this chance.

**Values in whole steps of some unit** (a count of late deliveries, of vehicles used,
of stops) break the normal model the posterior of a few cases rests on: per-case
gains then tie, or nearly tie, and a posterior would read four cases that all
improved by one or two steps as 99 %. So a measure of a pick is read **by its
signs** (`by_signs`) when two of its per-case gains are the same to the last bits,
or when its values are whole steps of a quantum (`quantum`: the smallest number of
decimals, at most six, that makes every value of it in the comparison whole, both
sides, every held-back case and run; then the greatest common divisor of their
differences) and its per-case differences in its own units lie within one step of
each other. Money in cents or a time in whole minutes is in whole steps too, but
its per-case changes are usually many steps apart, and then it is read by the
posterior. Values with no decimal step -- a share of counts over different totals,
counts scaled by an odd factor, a measure in whole steps with one value off them
(an averaged fallback, a sentinel) -- have no `quantum`, and are read by the
posterior unless two of their cases tie. Like any rule built on a mean and its
spread, this one is not monotone case by case: a point that gains more on one case
can read less sure (+3 on every case is read by its signs, 94 % on four cases,
while +1, +2, +3, +1 is read by the posterior, over 99 %).

Read by its signs, a measure's chance is the exact sign-flip chance of its per-case
gains about the line (0, or minus the allowance), valid for any null symmetric
around that line, never a posterior's: of the 2^n ways to give the n cases'
distances from the line their signs, the share whose sum stays short of the one
observed when that is beyond the line, the share at or below it when it is short,
and 0.5 on the line. All 2^n are counted, by halves up to 30 held-back cases and
over their distinct sums beyond (exact: values in whole steps have few); only
gains of many unrelated sizes on more than 40 cases take the normal limit. On n
cases the signs can show at most 1 − 2^−n (93.75 % on four, 98.4 % on six, 99.2 %
on seven; n counts the held-back cases where a pair of runs finished on both sides,
`n_by_signs`: a case one side failed every run of is left out of a pick), so a *use* on such a measure needs seven held-back cases at 99 % and
eight at 99.4 %. It has no posterior bound and no range (`bound` and
`range_at_level` `null`); its sentence says what its held-back cases did and that
their signs read it: "gains 2.0 % on every held-back case" when they tie, "gains at
least 25.0 % on every held-back case" (the smallest gain) when every case gained,
else "gains 10.0 % on average over its 4 held-back cases", then "read by the signs
of its 4 held-back cases", and, when the answer is read on it, how much they can
show: "(chance 94 %, the most 4 held-back cases can show by their signs)", or
"(chance 69 %, where 4 held-back cases can show at most 94 % by their signs)". The
page draws no range for it and says the same.

**A may-lose measure left exactly unchanged** on every held-back case (an
unchanged vehicle count, an identical cost) is such a measure: it holds the whole
pick at 1 − 2^−n, so *keep* on four to six held-back cases however well the other
measures do. The plan says so before the check when the search shows the point
unchanged on that measure on every case. The remedy is to name it **only shown**
(`study pick --report MEASURE`, the app's `report`): it is then shown and not
judged; the level stays the one of the pick's family, which counts the goal's
measures, not the judged ones. Or hold back seven cases or more.
A relative allowance on a measure compared as a difference, and an absolute one on
a measure compared in percent, are read against the mean of the starting point's
held-back runs: the line moves a little with those runs, and it is not corrected.

**How the level was set**, by a repeatable simulation of studies in which nothing truly
gains (`tests/picks_null.py`; every number below is in the build log,
`docs/superpowers/reviews/2026-11-29-v2-tradeoffs-build-log.md`, project 3, Task
5). Each study checks up to three picks, through the real `execute._extend_check`
and the rule's own analysis, and stops at its first *use*: one measure must improve,
the others may worsen by anything, the starting point's runs are shared, and only the
first pick may be read twice. Four settings (runs noisier than cases, pure run
noise, cases noisier than runs, no repeated runs) and two choosers:

- *search only*: each pick a combination the search tried, chosen without the
  held-back results, the measures in turn must improve;
- *informed*: before picks 2 and 3 it reads every earlier check's stored results.
  It picks a checked combination again with another measure to gain when that
  measure's stored chance is no more than 0.1 points short of the chance a pick needs (read on
  the stored runs, as such a pick is); else, in one of its two forms, a combination
  like the checked one whose stored chance on some measure is highest, when that is
  90 % or more, to gain on that measure; else a new combination to gain on the
  measure on which the starting point's stored held-back runs, summed over every
  checked combination, look weakest.

A study reads a false *use* when any of its picks says *use*; a level holds when
that rate plus two standard errors is under 10 % in every cell (10 000 studies a
cell). At 98.3 % (0.05 / 3) the informed chooser read *use* in up to 14.29 % ±
0.35, so:

| Picks of | level | worst cell, false *use* |
|---|--:|--:|
| two or three measures, four held-back cases | 99 % | 8.87 % ± 0.28 (three measures, runs noisier than cases) |
| two or three measures, three held-back cases | 99 % | 9.47 % ± 0.29: rate + 2 SE 10.06 %, so these are read at 99.4 % |
| four measures on four or three held-back cases, two or three on three | 99.4 % | 7.59 % ± 0.26 |
| two to four measures, two held-back cases | 99.4 % | 9.11 % ± 0.29 |

**Who the 10 % is for.** It holds for those two choosers, in those settings: one
who picks among the combinations the search tried without the held-back results,
and one who picks by the chances the earlier checks stored, as above, and may
change the roles of a checked point near the chance a pick needs. It is not
claimed for any other strategy. It does not hold for one who fits the held-back
results of earlier checks, case by case, and builds a combination from the fit (one
between or beyond two checked points): where cases differ more than runs, 18 to
34 % of such studies read a false *use*. Nor is it claimed for any strategy that
reads the held-back cases' own numbers, case by case, to choose. Held-back cases
that share content are refused (above): read as different cases they gave 22 to
30 %. Picks of one study made in other runs of it read the starting point's
held-back runs afresh (each run keeps its own); that was measured too, at both
levels and for both choosers, and holds (worst 8.79 % ± 0.28 at 99 %, 8.49 % ±
0.28 at 99.4 %). Measures whose values are whole steps of some unit, read by their
signs as above, hold it for both choosers too: in worlds of whole steps per case
(−1, 0 or +1; −2 to +2; two to four held-back cases exactly, and four to six
simulated, every run of a case the same) and of whole counts from unequal starting
counts compared in percent, 10 000 studies a cell, both choosers, no study of any
cell read a false *use* (the build log, project 3, statistician 2): on six held-back
cases or fewer the signs cannot show 99 %. Read by a posterior those worlds had
reached 14 % with the informed chooser.
A duplicated or exported study, or one copied to another computer, re-checks the
same held-back cases with three picks of its own (above): a person who acts on
either study's *use* reads a false one about 17 % of the time with the informed
chooser and about 8 % with the search-only one (1 − (1 − r)², from the single
study's measured 8.87 % and 3.95 %), so the 10 % holds per set of held-back cases
only while no copy of the study checks them again.

**What three picks cost.** A first pick of two measures, one truly gaining 3 %, the
other allowed any loss, runs noisier than cases, 3 runs per case and 6 at its
second read (2000 studies):

| Held-back cases | level | a true 3 % gain reads *use* |
|--:|--:|--:|
| 4 | 95 % (a study's one check) | 94.4 % ± 0.5 |
| 4 | 99 % | 65.8 % ± 1.1 |
| 6 | 99 % | 95.2 % ± 0.5 |
| 8 | 99 % | 99.4 % ± 0.2 |
| 3 | 99.4 % | 25.9 % ± 1.0 |
| 2 | 99.4 % | 8.2 % ± 0.6 |

So **hold back six cases** for a study that trades measures: a first pick then
finds such a gain about as often as a study's one check does on four. A second or
third pick is read once, so it finds it less often, and a may-lose allowance close
to the loss the point truly has lowers it further. Picks on two or three held-back
cases are allowed and keep their false *use* under 10 %, but they rarely find a
real gain of this size.

A judged measure in whole steps finds a real gain far less often (one pick of two
measures, the other allowed any loss, a count starting at 3 to 8 on each held-back
case, every run of a case the same, 99 %, 10 000 picks a cell, seed 3404; the
statisticians' third review):

| A count's true gain per case | held-back cases | a pick reads *use* |
|---|--:|--:|
| 0, +1 or +2 (a third each) | 4 | 0.00 % ± 0.00 |
| 0, +1 or +2 (a third each) | 6 | 5.26 % ± 0.22 |
| 0, +1 or +2 (a third each) | 8 | 19.76 % ± 0.40 |
| +1, +2 or +3 (a third each) | 4 | 15.22 % ± 0.36 |
| +1, +2 or +3 (a third each) | 6 | 25.46 % ± 0.44 |
| +1, +2 or +3 (a third each) | 8 | 100.00 % ± 0.00 |
| −1 to +3 (a fifth each) | 4 | 2.09 % ± 0.14 |
| −1 to +3 (a fifth each) | 6 | 3.93 % ± 0.19 |
| −1 to +3 (a fifth each) | 8 | 7.65 % ± 0.27 |

So hold back **eight cases or more** when a judged measure is a count; a count that
is only a side effect (vehicles used, say) can be only shown instead (`study pick
--report MEASURE`), shown and not judged.

### Code studies

**What a code study is.** A settings study tries values; a code study tries
changes to the application's source. Each combination is a change on top of
a starting commit: a unified diff, applied in a folder of its own (a git
worktree at `runs/<id>/work/trees/<id>`), committed there, built when the
harness says how, and run from there. The starting point is the starting
commit as it is. The final check and the verdict work as for settings: the
best change against the starting commit on the held-back cases, by the same
fixed rule. "Code" is any text the application reads: the `prompt-tune`
harness changes a prompt file.

**The harness's `code:` section** says what a code study may change, beside
the settings and data the same harness declares (one harness per
application; a study picks what it varies). demo-tour's:

```yaml
code:
  label: The solver's source          # what the app calls it
  repo: ../../examples/cli-solver     # a folder inside a git repository: relative to the harness folder, or absolute
  open: [solver.py]                   # what a study may change: globs relative to repo ("lib/**/*.py")
  app: "{tree}/solver.py"             # a program harness: the program inside a combination's folder
```

A `python` harness gives `build` instead of `app`, such as `build: "{python}
-m pip install -q -e {tree}"`: run in each combination's folder (`{tree}`)
before it is used, it installs that folder into the application's Python
(`{python}`), within `build_timeout_s` (default 600). `repo` is only a
default: a study records its own absolute path, and the copy of the harness
pinned in a study never resolves it. [docs/harness-authoring.md](harness-authoring.md#the-code-section)
has the details.

**The study's `vary.code`** says where the source is on this computer, where
the search starts and what it should improve:

```yaml
vary:
  code:
    repo: C:/work/solver    # absolute: the folder the harness's code.repo names, on this computer
    from: HEAD              # the starting commit: a branch, tag or commit, or `working`
    open: [solver.py]       # optional: some of the harness's open files
    brief: Shorter tours in the same time; change the local search in solver.py so that it finds them.
```

`study code SLUG --repo PATH [--from REF] [--brief TEXT]` writes it and
checks that the folder is in a git repository and that the ref exists.
Without `--repo` it proposes the harness's own `code.repo`, while the folder
the study was made from still has the harness. For a program harness it also
sets the study's application to the program in that folder when none is set.
`from: working` starts from the files as they are, uncommitted changes
included: evolvekit records them as a commit of its own on top of `HEAD`
(untracked files that are not ignored go into it too), kept by a ref under
`refs/evolvekit/` (see *What git must be* below), and writes nothing to
your working tree, index or branches. The open files are
shown to the model whole, at most 2000 lines in all (`study check` refuses
more; narrow `vary.code.open`). A study varies code or tunes settings, not
both yet: `study check` refuses the mix, and settings can stay as fixed
values.

**Running one** takes the steps of
[a study from the command line](#a-study-from-the-command-line), with a code
template and `study code`:

```
python -m evolvekit study new "Shorter tours" --harness demo-tour --template faster
python -m evolvekit study code shorter-tours --repo C:/work/solver --brief "Shorter tours in the same time"
python -m evolvekit study cases shorter-tours --hold-back 2 --add "harnesses/demo-tour/samples/*.json"
python -m evolvekit study check shorter-tours
python -m evolvekit study start shorter-tours
python -m evolvekit study wait shorter-tours
python -m evolvekit study verdict shorter-tours
```

A code study searches with an AI model, so `study check` asks for AI search
help (`budget.ai: a code study searches with an AI model; turn AI search help
on, or compare branches with study bakeoff`). In `study.yaml`:

```yaml
budget:
  hours: 0.167                      # ten minutes, the final check included
  ai: {enabled: true, max_usd: 1.0} # the provider is the library home's (the app's Settings)
```

The model is shown the open files as they are after the parent's change,
with line numbers, and answers with a diff; a diff that does not apply counts
as a failed answer. When the strong model's provider is `claude-cli` (Claude
Code), half of the changes come from `agent_patch` instead: the coding agent
edits a combination's folder itself, from a brief file (the brief, the open
files, the parent's change, the best and worst so far, the last failures, and
the rule to change only the open files and not to run the benchmark), and its
edits are the change. `copilot-cli` (Copilot CLI) is not available for
`agent_patch` yet: its code study searches with the diff prompt alone, and a
hand-written config that names `agent_patch` with it is refused.

What the agent can reach: it runs shell commands under your account, in a
combination's folder, which is a git worktree of your repository, so git
there reaches your branches, refs, stash and remotes. The git commands that
write them (`git push`, `commit`, `checkout`, `branch`, `stash`, `reset`,
`config`, `remote`, `worktree` and the like) are denied, but those rules
match the start of a command and are not airtight (`git -C . push`, or a
script that runs git, gets past them); `GH_TOKEN`, `GITHUB_TOKEN` and the
enterprise tokens are not in its environment. Your repository's own
`.claude` settings and hooks apply to it, as they do when you run Claude
Code there.

Its limits: each call has a time limit, `models.strong.options.act_timeout_s`
(1800 s by default, never past the study's time left), and a spending cap,
`models.strong.options.act_max_usd` ($0.50 by default, never more than what
is left of `budget.ai.max_usd`); a study uses the defaults, and a
hand-written `evolvekit.yaml` can set them. The cap reaches claude only when
the installed claude lists `--max-budget-usd` in its `--help`; otherwise the
run's log says once that this claude has no spending limit per call, and the
study's budget is checked between calls: no call starts when what is left
would not cover the largest call so far. Every call is billed what claude
reports; a call that reports no cost (a timeout, a Stop, a crash) is charged
its cap. The run's token cap (`budget.max_tokens` in `evolvekit.yaml`,
1,000,000 by default) counts uncached input and output; cache reads are not
counted.

Any change that touches a file outside the open files is refused before
it is run, whoever made it (a new file the agent leaves outside them, such as
a cache, is left out of its change instead). With a `build`, combinations are
tried one at a time, and a build that names `{python}` is run once more on
your own folder at the end, so the application's Python points at your
source again (a failure there is a warning in the run's log). `study compile` writes this into the run's
`evolvekit.yaml` as `problem.tree` and, with a build, a `builtin-build` stage
right after the static one; a hand-written `evolvekit.yaml` with
`problem.tree.build` needs that stage too.

**Comparing branches.** Changes you made yourself are checked without a
search:

```
python -m evolvekit study bakeoff shorter-tours --ref nearest-first --ref restart-sooner
```

Each branch's own change (from where it left the starting commit, `git diff
start...branch`) is run against the starting commit on the held-back cases,
paired, by the same rule; no AI is needed. It is refused before anything
runs, exit 2, for a settings study, a study with no held-back case, a ref
that does not exist, a branch that changes files outside the open files
(widen `vary.code.open` or the harness's `code.open`), or one that does not
apply on the starting commit (rebase it onto it). `study verdict --json` then
holds `candidates`: one entry per branch in the order given, `{ref, commit,
decision, line, mean_pct, ci95_pct, range90_pct, worst_pct, chance, by_case}`, each with
its own line and its own figures per held-back case (`by_case`, as the
verdict's own), which the report's *Branches compared* table shows too. The run's own line names the branch with the largest mean among those
whose decision is `use`, as `Of 2 branches, nearest-first: …`, and with two
or more branches that could pass it adds *Chosen among k branches: it passed
the stricter check for choosing among k, but the figures are this branch's own,
and picking the best of k tends to overstate them.* (identical branches are not counted). The
branches are a family: a branch that is *use* by its own chance but fails
Holm's step-down over the branches (see the rule under
[`confirm`](#after-the-run-is-the-improvement-real-confirm-and-export)) is
`keep`, and its line says *Not proven on N held-back cases with k branches
compared*. When none is use,
it says `None of the 2 branches is shown to beat the starting point.`, the
decision is `keep`, and today's code stays. The report says how many were
compared, because the more are compared, the likelier one looks ahead by
chance. In the app, a code study's page offers *Compare branches* whenever no
run is live (and Set up offers it before the study's first run), and the
Compare page shows the branches side by side.

**The result is a change:**

```
python -m evolvekit study export shorter-tours --diff   # writes runs/<id>/best.patch and prints its path
python -m evolvekit study pr shorter-tours              # what it would do; nothing is done
python -m evolvekit study pr shorter-tours --yes        # do it
```

`study pr` first prints the verdict's line (and, when the final check had
fewer than 3 held-back cases, a `note:` line under it: the answer is thin, the
same sentence the body carries under the verdict), then the branch
`evolvekit/<slug>-<run>` and the repository it goes in, the change (`+N −M
lines in solver.py`), where it pushes and the PR, and the body's file, and
ends with `nothing was done: run it again with --yes to do this`. With `--yes`
it makes one fresh commit with the best change on the starting commit, with
your own git identity, hooks and signing (never evolvekit's internal commit),
makes the branch there, pushes it to `origin` (else the repository's first
remote), and opens the PR with `gh` when the remote is on GitHub and `gh` is
installed; otherwise it says where the branch is and where the body is.
`--base BRANCH` is the branch the PR goes into (default: the repository's
default branch), `--draft` opens it as a draft. The body is the run's report,
as `study report --markdown` writes it, under a header that names the change,
without a section that would only say there is nothing (no files, say);
it names no folder of your computer. After `from: working` the branch is made
on `HEAD` with the change only (your uncommitted files are not in it); a
change that does not apply on `HEAD` is refused with the path of
`best.patch`. `study pr` does not refuse a verdict that says to keep today's
code: it prints that line first, so read it before `--yes`. It refuses, exit
2, a settings study (`this study changed settings, not code; the settings
file is at …`), a run whose starting point stayed the best or whose search did not run, and a run that
has not ended; exit 1 is a failure while doing it (the branch exists, a hook
refused the commit, the push or `gh` failed), with what was made so far.

**What git must be.** git on `PATH`, 2.30 or later; `doctor` lists it.
Settings studies need no git. The source folder must be inside a git
repository that has the starting commit; `study code` and `harness check`
say so when it is not. Each combination's folder is a worktree registered in
that repository while it exists (`git worktree list` shows it under
`runs/<id>/work/trees/`). evolvekit removes each as soon as that
combination's evaluation has finished, the final check's when the check
ends, and any left (after a crash) when the run ends, the best's included:
no folder stays. `study export --diff` and `study pr` rebuild the change from
the run's recorded diff. A folder holds its commit's files as committed; a
combination's change is recorded with your repository's own line-ending rules
(`core.autocrlf`, `.gitattributes`), as your git would commit it, and a file a
change rewrites keeps the line endings it had (a coding agent that writes a
whole file with CRLF does not turn two changed lines into a rewrite). evolvekit deletes only its own entries: it never
runs `git worktree prune`, which would also drop yours. A folder another
program still holds open stays, and the run's log (or `study pr`) names it:
remove it, then run `git worktree prune` in your repository. Deleting a study
removes its runs' folders first. evolvekit's own commits are made in those
folders with the author `evolvekit <evolvekit@localhost>`, skip your hooks,
are on no branch and are never pushed. Nothing is pushed without `--yes`.

`from: working` adds one ref, `refs/evolvekit/base-<commit>`, to your
repository: it keeps the starting commit alive, so the final check and later
re-checks start from the same files (the same files on the same `HEAD` reuse
it). `git add -A` makes that commit, so untracked files that are not ignored
are in it. To delete the refs, in Git Bash or a Unix shell:

```
git for-each-ref --format="%(refname)" refs/evolvekit/ | xargs -n1 git update-ref -d
```

and in PowerShell:

```
git for-each-ref --format="%(refname)" refs/evolvekit/ | ForEach-Object { git update-ref -d $_ }
```

### Studies over time

A study need not be one afternoon's work. It can run only at some hours, it
can start from what earlier studies found, and it can learn settings for each
kind of case. Their commands are in the table of
[A study from the command line](#a-study-from-the-command-line).

**Campaigns.** A study may run only at certain hours, in the computer's own
local time — at night, at weekends:

```yaml
schedule:
  windows:
    - {days: [mon, tue, wed, thu, fri], from: "01:00", to: "06:00"}
    - {days: [sat, sun], from: "00:00", to: "23:59"}
  until: 2026-12-31     # optional: the last day a window may start
  keep_awake: true      # the default; false lets the computer sleep
```

The app's Set up offers the common windows under *When it runs* (nights,
weekends, both, and an *Until* date); anything else is written in
`study.yaml`. A window that crosses midnight (`from: "22:00"`, `to: "06:00"`)
belongs to the day it starts, and a window ending at `23:59` joins one that
starts at `00:00`. After a daylight-saving change the windows keep their
clock times. `24:00` is refused: write `23:59`.

`budget.hours` is then the whole campaign's search time, spread over as many
windows as it takes. At a window's start the study's run starts, carries on
where the last window stopped it, or, when it finished its plan with search
time left, gets more time (the smaller of the window and what is left; under
ten minutes is not started). At the window's end the run stops cleanly,
unless it is in its final check, which is never cut off: it finishes, and an
unfinished one is run again in the next window. One study runs at a time in
the whole library: runs somebody queued by hand go first, then campaigns,
the oldest first, and nothing is pre-empted. Three sessions in a row that
fail pause the campaign, and say why. So does a run of which nothing can go
on (its search aborted on the plan's last round, say): *The campaign is
paused: its last run cannot go on (provider failing). Start it again to begin
a new run.*

```
python -m evolvekit study start depot-a
scheduled: next window Sat 00:00 (the app, or evolvekit study wait, starts it then)
```

`study start` arms the campaign and waits for the first window; `--now`
starts at once, as a session no window's end stops. A run already going when
you arm the campaign is yours the same way: no window's end stops it. `study
stop` pauses the
campaign (a person's stop is respected: `study start` resumes it). A start
after the campaign has finished begins a new one (`scheduled: a new campaign
(the last one finished); next window …`): its first window starts a new run,
and the old run stays a past run. When all the search time is spent and the
final check is done, Home says *Campaign finished*. More time for a finished
campaign (the app's *Continue*, or `study start depot-a --more 0.3`) is spent
in the next window, never now: `Scheduled 18 min more for the next window (Sat
00:00)`; raising `budget.hours` does the same. In the app that act reads
*Search 18 min more in the next window (Sat 00:00)*, with *Search now instead*
beside it as a smaller second act for a person who wants it now; neither is
offered while the campaign is armed or a new campaign waits to start a fresh
run. Set up's plan of a scheduled
study says when it would end on its windows (*starts Sat 00:00; about 18 min
of search; done around Sat 00:18*), and when the study's hours are less than a
week of its windows give it offers *Search through the whole window (about
47 h; done around Sun 22:54)*: it sets `budget.hours` to that week's window
hours less the time the plan's final check needs, so the search runs as long as
the windows give and the final check still ends inside them (read inside a
window, the week is the rest of it, never the same window a week on). The campaign keeps when each session ran,
on the clock the windows follow (`sessions` in the study's `campaign.json`),
and says it: *Ran in its windows: Sat 00:04 – Sun 09:27* — on the Study page
beside the campaign's line and under the verdict, and in *Past runs*. `study status` says the
campaign's line (`campaign · next window Sat 00:00`) and when it ran, and `study wait`
waits for the campaign's answer, not for the first window's stop (exit 0
with the verdict; 1 when the campaign paused or ended without a finished
run).

The windows are kept only while the app runs:

```
python -m evolvekit app --service        # no browser, no console; logs to <home>/app.log
python -m evolvekit app install-startup  # start it at every logon
python -m evolvekit app stop             # stop it cleanly
```

`app install-startup` registers the Windows logon task "evolvekit app"
(`app uninstall-startup` removes it). It is one task per user, so one library
starts at logon, the last one installed: installing it for another library
replaces the first one's task, and says so. On macOS and Linux it prints the
launchd agent or systemd unit and the commands to install it. It has not yet
been tried on a real logon. A terminal with `study wait depot-a` also keeps
the windows. If the app was not running at a window's start, the window is
not lost — a run starts late, in what is left of it — but one that passed
with nothing to start it is said on Home and in `study status`: `Campaign ·
the window of Sat 14 Nov was missed: the app was not running · next window
Sun 00:00`. `app.log` is private to you (as private as your user folder, and mode 0600
where the system has modes) and carries no key; a second `evolvekit app` on the same library opens the
first. A scheduled session keeps the computer from sleeping until its window
ends, and through a final check that runs past it; a session you started by
hand does not, and `keep_awake: false` turns it off. [docs/app.md](app.md#the-app-as-a-service)
has the app as a service, and how to [rehearse a
campaign](app.md#rehearsing-a-campaign) in half an hour instead of a
weekend.

**What evolvekit learned.** Every finished study on an application adds to
what evolvekit knows about it. *What we learned* (Home's links row, and
beside each application in *Applications*) is one page per application: its
finished studies, each with its own verdict line, and for every tuned setting
how strongly its values went with the measure in the searches, the values
that won, and whether winners moved it up, down or both ways. It claims no
gain of its own: a winning value comes only from a study whose final check
said *use it*, and a strength rests on at least five fully evaluated
combinations or says *not enough tries to tell*. A study's strength counts
only against chance: it compares combinations bred from the same one in the
same round — how the measure moved when the setting moved, against how it
moved for their siblings — and sets that against 999 shuffles among those
siblings (the status document's `importance.p`),
and a setting's strength is shown only when its studies' p's, combined by
Fisher's rule, are under 0.1 — it is then the mean over all of them; else the
page says the studies *could not tell it from chance*, and `--warm` ranks the
setting after the ones with a strength, in the harness's order. A setting that
does nothing is shown after three studies in about 10 % of cases (10.0 % ± 1.0
over three lineage-shaped studies; 7.8 % ± 0.4 over two runs of 2000 studies of
unrelated combinations); counting only the studies that beat 0.1 on their own
would show it in about 25 % (24.8 % ± 0.7), at a
strength (0.74) as high as a real one's.
The strength runs from 0 (the
setting did not go with the measure in the searches) to 1 (it went with it
every time): it says which settings are worth tuning, not which value wins.
Beside it, *The searches leaned to* gives each setting's median of the
studies' search-best values (for a choice, the value most of them had; none on
a tie), marked *(search, not checked)*: something to try, never a winner. Only studies that tune
settings count; code studies, bake-offs, per-kind studies and studies that
trade measures (of which no one combination is the result) are listed with
their verdicts. A setting the application no longer has, or whose type,
range, scale or choices changed since, is left out of that study's figures
with a note.

```
python -m evolvekit study new "Depot autumn" --harness demo-tour --template tune --warm
warm start from Depot summer (use): neighbours 12, restart_after 13000
```

`--warm` starts the new study from what its predecessors found: each tuned
setting starts from the latest `use` study's winning value (when it lies in
the study's range), and with a `recommended` template and three finished
settings studies the tuned settings are those that went most with the
measure. Each run then draws a share of its combinations around each tuned
setting's winner: a prior of weight one half, which halves again with every
later settings study whose search ran and tuned that setting (a code study, a
bake-off, a study per kind of case, or one that tuned other settings does not
count), and is dropped below 0.05: once four such studies have finished, or
sooner when the cases differ. The
weight also shrinks when the new study's cases are unlike the winner's: it is
multiplied by exp(−d²/2). For each case feature both studies have, z² is the
squared distance between the two studies' average cases in units of the spread
of the cases within each study (counts on a log scale, as for groups), at most
9 (three standard deviations); d² is the mean z² less what chance alone puts
between two studies of n₁ and n₂ cases of the same kind, (1/n₁ + 1/n₂) · N /
(N − 4) with N = n₁ + n₂, and never below 0; with four cases or fewer between
the two studies the weight does not shrink. A feature with no spread inside either study — a fixed fleet size,
say — cannot be measured this way and is left out (`study-run.json` names it).
Measured with three features: two studies of the same kind keep about 90 % of
the weight on average at four cases each, 95 % at eight and 97 % at twelve (not
all of it: a pair that happens to lie apart shrinks, a close one cannot grow);
at eight cases, one standard deviation apart in every feature keeps about 57 %,
three about 2 %, which drops the prior. The features are those `study groups`
keeps for each case (its kept tables); a warm start never solves a case for
them, so when either study has none kept the weight does not shrink. Each run's
`study-run.json` records the priors it applied under `priors`: `{setting:
{value, weight, studies_since, similarity, left_out}}` (`similarity` the factor
above, rounded to three places; `left_out` the features it could not measure);
`"not applied: <why>"` when the other studies could not be read.
It is only a prior — it never stops the search from trying any value in
range, and a bool or a choice is drawn as the winner itself. The prior also
acts on the rest of the search: `param_tpe` counts it as 4 × its weight
observations at the winner's value in both its densities, and a `param_local`
step from the starting point starts from the winner's value, with the prior's
weight as its chance ([Operators](#operators)). That start matters only when
the starting point differs from the prior's value: a warm start already puts
each tuned setting at the winner, so there it changes nothing, while
`param_tpe`'s prior still acts. `study new` says
what it did on stderr, and `study.yaml` records it as `warm: {from, run, at,
ranked}`. The warm start changes the starting point the final check compares
with: the result is judged against the winner's values, not the settings in
use before, so it suits a planner who uses the winner today. Because the
starting point is the previous winner, the verdict also says how the result
stands against the harness defaults when a study that started from them
held back the same cases: the latest finished settings study on the harness
that was not warm-started, set no start by hand and gave no setting itself
(fixed, or from an input settings file), and kept its final check's runs.
The side the verdict names — the new settings on *use*, else the starting
point — is paired run by run with that study's starting-point runs on the
same case content (the case file's sha256, whatever it is called) and the
same run of the final check, at least two cases, and read once by the same rule (no
extension, no Holm): "On the same held-back cases, against the harness
defaults (the new settings): probably better: 5.8 % lower tour length, …".
Otherwise the line says "Against the harness defaults: not measured (…)"
with the reason. The comparison is kept in `confirm/final/against_defaults.json`
and is the verdict's `against_defaults` key. It is information about the
same runs, not a second answer, and never changes what the study recommends:
it reuses the runs the main answer was read on, so it is selected on.
Measured on 10 000 seeded studies with no true difference anywhere (4
held-back cases, runs noisier than cases), it says use in 6.2 % ± 0.24
overall, 14.9 % ± 1.2 after a main *use* and 5.4 % ± 0.24 otherwise. When
the defaults study is in the warm study's own chain (its winner, or the winner
of a study warm-started from it, is the starting point) on the same held-back
cases -- the usual path -- the comparison would reuse the cases that chose
what is compared, so the line says "not measured (Depot summer chose this
study's starting point on these same held-back cases, so they cannot tell)"
and shows no number; `against_defaults.json` keeps `reuses: true`. A study on
the chain that can no longer be read (deleted, in the trash, not finished) may
have come from the defaults study, so the line is not measured then either, and
says that study can no longer be read instead. Measured on
that path (20 000 seeded pairs with no true difference; the 1711 whose
defaults study said use), such a line would say use in 91.9 % ± 0.66: it
would replay the earlier choice. The same holds, and the line is not
measured either (naming the chain's root), when the root started from the
defaults and held back any of the same cases while the line would be read
against a later study from the defaults: a configuration's effect on a case
is the same in every study, so that study's runs carry the case effects the
root chose on. Measured with no true difference, such a line would say use
in 76.5 % when the cases vary more than the runs and 9.9 % the other way
round (86 % and 17 % when a run repeats exactly at its seed). The defaults
study must also have run
at the same time per case and on the same harness version, else the line
says "not measured"; nothing in it can cost the study's answer (any failure
is logged and is "not measured"). The
two sides also ran in different sessions, so for a solver timed by the clock
a change of machine is in the difference too. With no `use`
study it is a plain start, and says so; a template that tunes no setting is
left as it is. `--warm` needs the library home, not `--dir`, and is a
command-line option for now.

**Settings per kind of case.** When the cases are of different kinds —
small depots and large ones, say — one setting for all of them may suit
none. Cases are put in groups by their features (numbers that describe a
case before anything solves it: by default each request table's number of
rows and the mean of each numeric column — never a column the harness marks
`private`), or by tags you give in the app's Cases list (as `cases/<file>.tags`;
tags that name the same folder, `Big` and `big`, are one group, and cases
without a tag are `untagged`):

```
python -m evolvekit study groups depot-a            # one group, or 2 or 3 if the cases separate clearly
python -m evolvekit study groups depot-a --k 3      # or ask for 3 (2 to 5)
```

Only the cases to learn from make the groups: their features, every count
(`rows_*`) on a log scale (`log1p`, so 30 and 60 rows are as far apart as 300
and 600), each feature standardised, then k-means. The cases are one group
unless they separate clearly: the best silhouette (how much nearer each case
is to its own group than to the next, 0 to 1) must be at least **0.5**
(`MIN_SILHOUETTE`, Kaufman and Rousseeuw's "reasonable structure"); the note
then says *the cases do not fall into clear kinds (how well they separate:
0.45 of 1, at least 0.5 needed); all cases are one group*. The four demo-tour
samples (30, 40, 50 and 60 stops) reach 0.455 and are one group, 0.045 below
the line. `--k` keeps the groups asked for however clearly they separate,
and the note gives the silhouette. Then a one-split rule is fitted over the
cases to learn from (one feature and one or two thresholds, in the case's own
units), and the held-back cases are put in groups **by that rule**, so the
final check of each group checks the rule a planner will use. A held-back
case the rule cannot read (its feature missing or not a number) goes to the
group whose centre is nearest, else the first group, and a note says so.

What 0.5 does depends on how many cases and features there are. Measured in
a seeded simulation of the grouping itself (shapeless cases from one
Gaussian, 2000 studies each; two kinds 4 sd apart in the first feature, the
other features unrelated, 1000 each), the share of studies that split:

| Cases to learn from | 6 | 8 | 12 |
|---|--:|--:|--:|
| one kind, 1 feature | 63 % ± 1.1 | 81 % ± 0.9 | 94 % ± 0.5 |
| one kind, 2 features | 16 % ± 0.8 | 19 % ± 0.9 | 16 % ± 0.8 |
| one kind, 3 features | 3.1 % ± 0.4 | 2.1 % ± 0.3 | 0.5 % ± 0.2 |
| two kinds, 1 feature | 95 % ± 0.7 | 99 % ± 0.3 | 100 % |
| two kinds, 2 features | 23 % ± 1.3 | 32 % ± 1.5 | 29 % ± 1.4 |
| two kinds, 3 features | 3.5 % ± 0.6 | 3.4 % ± 0.6 | 0.4 % ± 0.2 |

On one feature, cases of one kind usually split too; on three, two real
kinds that differ in only one of them are seldom found. No single threshold
does both at 6 to 12 cases; when you know the kinds, tag the cases.

A group needs at least two cases to learn from, and a kind of case needs at
least two held-back cases to be checked (`MIN_HELD_BACK`). Before the run, a
kind of case with fewer is merged into the nearest one (the distance between
the groups' centres in standardised features; for tagged groups, the group
with the most held-back cases), and `merged_from` in the run's `groups.json`
lists what joined it; for groups by features the rule is then fitted again
over the merged groups and the held-back cases are placed by it again.
`study groups` writes
`groups.json` (the first time it solves each case once to read its tables;
it refuses while a run of the study is going) at `"format": 2`: beside
`method`, `k`, `silhouette`, `groups` and `features` (a value that is not a
number is `null`), it records `assigned` (how the held-back cases were placed:
`stump`, `nearest`, `tags` or `one`), `stump` (the rule), `accuracy` (the
rule's agreement on the cases to learn from and on the held-back cases) and
`min_silhouette` (0.5); [docs/app.md](app.md) lists every key. A study's
format-1 file grouped by features is out of date and is computed again; one
grouped by tags means the same and is read as it is. Then `per_group: true` in
`study.yaml` learns settings for each group:

```yaml
per_group: true
```

A start groups the cases itself when `groups.json` is missing or no longer
matches them. The run searches once per group, one group after another, each
in a complete run folder of its own, `runs/<id>/groups/<name>/`, under the
study's time and AI cap split by the groups' cases (a group with half of the
cases, those to learn from and the held-back ones, gets half of the hours and
half of the cap); each group has its own final check, on its own held-back
cases. The kinds of case are a choice among several, so once every kind is
checked Holm's step-down runs over them (see the rule under
[`confirm`](#after-the-run-is-the-improvement-real-confirm-and-export)): a
kind's *use* is read only then, and until then its line says *Its answer is
read once every kind of case is checked.* (If the run stops or fails first, it
says *Its answer was not read: the run ended before every kind of case was
checked.*, and while every group that has no answer is one of these, the run's
line is *Per kind of case: not every kind of case is read yet.*) Each kind's own
check is read once and, while its answer is open, extended and read again before
Holm runs, so a chance of a gain after the second read is no longer a single
read's: in a seeded simulation of the real procedure, 3 kinds of case with no
true gain and runs noisier than cases (the worst case) said use for some kind
of case in 8.8 % of studies with 2 held-back cases each and 8.5 % with 4
(40 000 studies each; about 25 % without Holm) — under 10 %, not Holm's 5 %.
A kind that fails Holm becomes keep, with *Not proven on N held-back cases with
k kinds of case compared*, and its `comparison.md` says *Judged with the k kinds
of case together (Holm)*. The verdict's rule: *use* only when every group checked on
two or more held-back cases says use; with no such group, `single`; else
`keep`, naming the first group that does not (`Per kind of case: not every
group is shown to beat today's settings (large: keep).`). `study verdict`
prints each group's own line under it, and the report has a *Per kind of case*
section.
A finished run writes two files into `runs/<id>/downloads/`:
`settings_by_group.json`, each group's cases, decision and settings — those
the search found only where the group's own decision is use, today's
elsewhere — and `rule.md`, which cases get which settings: for groups by
features a one-split rule (`If the number of rows in stops is above 51, use
the settings of group 2; otherwise those of group 1.`) and how often that
rule agrees with the groups, the cases to learn from and the held-back
cases apart (`The rule puts 6 of the 6 cases the search learned from in the
group they were found in, and 2 of the 2 held-back cases in the group they
are nearest to.`; a run written before format 2 keeps its own sentence), for groups by tags
one line per tag (`For cases tagged large, use today's settings (large: not
shown to beat today's).`); a merged tag is named with its group (`For cases
tagged large or small, …`).

A per-group run cannot be continued, resumed or checked again: start the
study again instead. It is not offered for compare (each group's verdict is
on its own page), and `per_group` is refused with a code study, a bake-off
and a `schedule`.

### Harness commands

```
python -m evolvekit harness discover --program examples/cli-solver/solver.py   # before a harness exists
python -m evolvekit harness list                         # the installed and built-in harnesses
python -m evolvekit harness new my-solver --from pyvrp   # a copy of the closest harness
python -m evolvekit harness new my-solver --kind program # or a runnable skeleton to start from
python -m evolvekit harness check my-solver --app PATH   # does it work with this application?
python -m evolvekit harness pack my-solver               # my-solver-<version>.zip, to share
python -m evolvekit harness install pyvrp-1.0.0.zip      # into the library home
```

`check` exits 0 when everything passes, 1 with warnings, 2 with failures;
`--json` prints every check with a `fix`, for an AI coding tool to work
through. The library home is `EVOLVEKIT_HOME`, else `~/evolvekit`; the
harnesses in this repository's `harnesses/` folder are found as built-ins.

`discover` is where writing a harness starts: it lists what an application
exposes, as candidate settings with a type guess, the default when the help
says it, and the help line. For a program (`--program PATH`) it runs only
`PATH --version` and `PATH --help`; for a Python package (`--python PATH
--module NAME`) it only imports the module in that Python. It is a pointer to
where to look, not a harness, and says so in its last line:

```
program examples/cli-solver/solver.py: cli-solver 1.0
  neighbours     int, default 8  -- candidate moves per city (default: 8)
  init           choice random|nearest
  …
note: candidate settings read from --help: a pointer to where to look, not a harness; check each one before a harness relies on it
```

`--json` prints `{"application", "settings", "notes"}` for a script or an AI
coding tool. [docs/harness-authoring.md](harness-authoring.md) goes on
from there.

### For coding agents

```
python -m evolvekit skill list                 # the skills that ship with evolvekit
python -m evolvekit skill install              # write them into this project
```

`skill install` copies each skill into `.agents/skills/<name>/` of the
current folder (`--dir DIR` for another), the generic place coding agents
read skills from. The one exception is `.claude/skills/<name>/SKILL.md`: a
pointer for the tool that does not read the generic place yet, which says to
follow the skill in `.agents/skills/`. Files that exist are left alone
unless `--force`; the command prints what it wrote and what it skipped. Each
skill folder also gets `references/evolvekit.md`: the words, commands and
rules both skills rely on.

Two skills ship.

**`evolvekit-study`** is for an application evolvekit already knows. Tell your
coding agent, in one sentence, what to tune, on which cases, against what and
for how long. It asks only what you did not say. Then it makes the study,
shows you the plan and its time, starts it, and gives you the study's address
in the app. Later it reports the verdict's sentence and nothing more.

**`evolvekit-harness`** is for an application evolvekit does not know yet.
The agent reads what the application exposes, asks only what it cannot read,
writes `harness/`, and runs `harness check` until it exits 0. It never edits
`evk_harness.py`. The way to write one is in
[docs/harness-authoring.md](harness-authoring.md).

Both are Markdown: read them in `.agents/skills/`.

**The agent gate** checks that the skills work. A fresh coding agent gets one
sentence in a fixture folder and must turn it into a running study, then
report only the verdict.

```
.venv/Scripts/python.exe tests/agent_gate.py --tool claude
```

Run it with the project's own Python, as above: the agent must find
`evolvekit` on `PATH`, and the gate puts that Python's folder first there.
It takes about 25 minutes. Never run it beside `python tasks.py check`: both
are timing-sensitive. It needs `claude` on `PATH`; with `--tool copilot` it
records "not installed" when `copilot` is absent. Give a sentence without the
total time and add `--expect-question`, and the gate passes only if the agent
stops and asks for it instead of choosing one. `--help` lists the other
flags. Its transcripts go to `docs/superpowers/reviews/agent-gate/`.

### The app

```
python -m evolvekit app
```

opens a local web app in which someone who is not a programmer does all of
the above: picks the application (it finds the Python that has PyVRP), brings
the cases, says what may change and what counts as better — with an optional
AI assistant that proposes measures and data changes, each checked on a real
solve before it is shown — starts the study, watches it, and reads the result
in plain words, with the settings file and a report to hand on. Studies keep
running when the app is closed. It shows the studies made on the command line
too, and `study open SLUG` takes you to one. [docs/app.md](app.md) is its
manual.

### For planners: the installer

On Windows the app also comes as one zip that needs nothing else installed:
no Python, no command line. Nobody publishes it for you: whoever builds
evolvekit for your team makes it with `python tasks.py dist` and hands it on.

- **Get it:** `evolvekit-app-<version>-win64.zip`, from whoever builds
  evolvekit for your team. Right-click it → *Extract All*, into a folder of
  your own: Downloads, Desktop or Documents are fine. Nothing is ever written
  into the app's folder; running it from a network drive or a read-only
  folder is untried. Never extract it into `C:\Users\<you>\evolvekit`: that
  folder is your library (below), not a place for the app.
- **Start it:** *Extract All* makes a folder named after the zip, and the
  app is one folder further in: the exe is
  `<zip name>\evolvekit-app\evolvekit-app.exe`, for example
  `Downloads\evolvekit-app-0.3.0-win64\evolvekit-app\evolvekit-app.exe`:

  ```text
  evolvekit-app-0.3.0-win64\      the folder Extract All makes
    evolvekit-app\                the app's folder
      evolvekit-app.exe           double-click this
      evolvekit-cli.exe           the command line (below)
      _internal\                  the app's own files
  ```

  Double-click `evolvekit-app.exe` there. The exe is not signed, so Windows SmartScreen may say
  *Windows protected your PC*: choose *More info*, then *Run anyway* — only
  for a zip you got from your team. An antivirus may scan it for a few
  seconds the first time. If Windows or your antivirus blocks it with no
  *Run anyway* (a managed computer's app control, or an antivirus that
  quarantines the exe), ask your IT team.
- **Use it:** the browser opens at the app. The app has no window of its own:
  it runs until you stop it with *Stop the app* at the end of Settings, and
  runs that are going carry on when it stops. Double-clicking the exe again
  opens the app that is running. If no browser opens, open a terminal in a
  folder of yours (in File Explorer, right-click inside Documents → *Open in
  Terminal*) and run the exe by its full path,
  `"<the app's folder>\evolvekit-cli.exe" --no-browser`: it prints the
  address to open. What the app says, errors included, goes to `app.log` in
  your library (no key in it): send that file when the app misbehaves.
- **Your library** is `C:\Users\<you>\evolvekit` (or `EVOLVEKIT_HOME`): your
  studies, harnesses and settings, never the app's folder.
- **PyVRP** comes as its own zip, `pyvrp-1.0.0.zip`, which
  `python tasks.py dist` writes beside the app's zip: whoever gives you the
  app gives you that too. Drop it on Home, or use *Add a harness or zip*
  and paste the path of the zip (or of a harness folder) into its box: the
  app says *PyVRP 1.0.0 installed*. The application is still your own: for
  PyVRP, the Python that has PyVRP installed — Set up lists the ones it
  finds, or paste its path; a Python with another PyVRP is named with its
  version and path, so you know which one not to use. The two
  harnesses built in need no Python at all: demo-tour's solver is in the
  app's folder at `_internal\examples\cli-solver\solver.py`, prompt-tune's
  pipeline at `_internal\examples\prompt-pipeline\pipeline.py`.
- **The command line:** every `evolvekit …` command in this README works as
  `"<the app's folder>\evolvekit-cli.exe" …`. Work from a folder of your own
  and run `evolvekit-cli.exe` by its full path: from the app's own folder, a
  command that would write there (`init`, `run`, `skill install`, …) refuses
  and says so, and so does every command whose library would be inside the
  app's folder. Nothing of yours belongs in it, so an update can replace it
  whole.
- **Updating:** a study that is running holds the app folder's files, so
  never extract over a folder whose files are in use. When Home shows no
  study running, stop the app (Settings → *Stop the app*) and extract the new
  zip over the old folder. While a study runs, extract the new zip into a new
  folder and start the app from there; if you made the desktop shortcut or
  the logon task, make them again with the new folder's exe
  (`"<the new folder>\evolvekit-cli.exe" app --shortcut`, and
  `… app install-startup`), since they still name the old one, before you
  delete the old folder. If Windows says a file is in use, choose *Cancel*, never
  *Skip*: skipping leaves a mix of two versions. Studies, harnesses and
  settings stay in your library either way. **Removing:** delete the folder — first run
  `evolvekit-cli.exe app uninstall-startup` if you made it start at logon.

On macOS and Linux there is no installer: `pipx install evolvekit`, then
`evolvekit app`.

## Adding a problem

1. **Write a skeleton.** A normal Python file with the part you want evolved
   fenced between `# EVOLVE-BLOCK-START` and `# EVOLVE-BLOCK-END`. Everything
   outside the fence is frozen and is shown to the model once, in the cacheable
   system prompt. Design the fence narrow: evolve the scoring rule inside a
   fixed algorithm, not the algorithm.
2. **Make violations countable.** Have the fixed part tolerate a bad block —
   catch, fall back, and increment a counter — rather than raising. That
   counter becomes a penalty KPI, which is what gives the search a gradient in
   the region where most candidates land.
3. **Write an evaluator.** A command accepting these placeholders, in any
   order, and writing a JSON object to `{out}`:

   | Placeholder | What it is | Required |
   |---|---|---|
   | `{candidate}` | path to the spliced candidate module | yes |
   | `{out}` | path the KPI JSON must be written to | yes — unless the stage reads the program's output instead (`kpis_from: stdout`, `kpi_patterns`) |
   | `{inputs}` | the stage's `inputs` (or `private_inputs`), comma-joined | no |
   | `{seed}` | `0`, or `0 … N-1` on a stage with `seeds: N` | only when `seeds > 1` |
   | `{python}` | the interpreter evolvekit itself runs on. **Use it instead of a bare `python`**: that is whatever the operating system finds first, and inside a virtual environment on Windows it is the *base* interpreter beside the launcher — other packages, and silently another version of your solver | no |
   | `{instance}` | one entry of the stage's `instances`: the command is run once for each ([one run per instance](#one-run-per-instance-instances-workers-retries)) | when `instances` is set |
   | `{params}` / `{params_json}` | the configuration, as flags or as a JSON file ([tuning a command](#tuning-a-command-problemparameters)) — then `{candidate}` is optional | with `problem.parameters` |

   The document it writes:

   ```json
   {
     "kpis": {"excess_pct": 5.871, "bins_per_instance": [12, 13, 12]},
     "text_feedback": "optional prose, truncated to 2000 chars by the framework"
   }
   ```

   A KPI is a **finite** number, or a *list* of finite numbers — one entry per
   instance, say. `NaN` and `Infinity` fail the stage, and so does a run that
   does not report the KPI named by `evaluate.score.objective`: a solver that
   found nothing usable should exit non-zero or report a finite penalty KPI,
   because an objective silently read as 0 is the best score a minimising run
   can hold. `preflight` applies the same rule to the seed.
   Lists never reach the score or the archive descriptors, which need scalars;
   they sharpen the behaviour signature, so two candidates that merely agree on
   the mean are still told apart. `text_feedback` sits **beside** `kpis`, not
   inside it, and reaches the next prompt as
   [Evaluator notes](#evaluator-notes-what-the-kpis-cannot-say). Same evaluator,
   different `inputs`, for each stage.

   **The timeout covers the whole process tree.** An evaluator is usually a
   wrapper around something else — a solver binary, a second interpreter — so
   `timeout` is a wall-clock bound on the command *and everything it started*:
   when it expires, all of it is killed, and the run moves on within seconds.
   The same happens when the command returns: whatever it left running is
   killed, because on a time-limited objective a leftover solver shares a core
   with the next candidate and silently becomes that candidate's score. An
   evaluator that needs a long-lived helper should start it outside evolvekit.
   stdin is closed; stdout and stderr go to the log files described under
   [Quickstart](#quickstart), so nothing the evaluator prints can block it.

   That guarantee needs evolvekit to be running. If evolvekit itself is
   hard-killed (a crash, `taskkill /F`, `kill -9`, the terminal or session it
   ran in closing), only the operating system cleans up: on Windows a native
   solver dies with it, but a solver started by a Python evaluator under a
   Microsoft Store Python survives, and on Linux and macOS the whole evaluator
   tree survives. Resuming does not look for such leftovers, so after a hard
   kill check for stray solver processes before resuming — they would share
   cores with the resumed run's evaluations.

   Accept `--seed` even if you ignore it today. It costs one argparse line, and
   it is what lets you turn `seeds: N` on later without touching the evaluator.
   Both examples take one: bin packing re-draws its instance sets from a
   disjoint seed range (seed 0 is the published set, so nothing moves), and
   circle packing seeds the module-level `random` generator before calling the
   candidate.
4. **Split the work into stages.** Stage 0 is always `builtin-static`. Put a
   subset that runs in seconds at stage 1 with a `promote` rule, and the real
   thing at stage 2 with `private_inputs` for a hold-out. The gap between the
   public and private score is recorded as `generalization_gap`, and a
   candidate whose hold-out falls below the seed's does not compete
   (`evaluate.holdout_veto`); the hold-out is never otherwise optimised against.
   If your problem has one instance and no natural subset, say so in the config
   and lean on step 2 instead — `examples/circlepacking/` runs two stages and
   no hold-out for exactly that reason, and its repair function does the
   anti-gaming work a hold-out would otherwise do.
5. **Pick descriptor axes.** One or two KPIs that describe *what a candidate
   does*, not how well it scores. `complexity` comes free; the second one is
   worth emitting from your evaluator specifically for this.
6. **Set a budget.** `budget.max_usd`, `budget.max_tokens` and
   `budget.max_full_evals_per_day` are hard stops, not warnings; the search
   ends before a model call when what is left of `budget.max_usd` would not
   cover the largest call so far ($0.05 before the first). So is
   `budget.max_consecutive_provider_errors` (default 3): a rate limit, a
   subscription session cap or an outage halts the run with the backend's own
   message instead of breeding children into a dead provider. With
   `claude-cli` that message reads like "You've hit your session limit —
   resets 12:30pm"; wait it out and re-run the same directory (the lock and
   the ledger resume cleanly).

   **The caps belong to the run directory, not to the process.** On resume the
   guard is charged with everything `usage.jsonl` already records, today's
   full evaluations are counted from `runs.jsonl`, and the stop policy is
   replayed over the recorded generations — so a run stopped by `max_usd`,
   `max_tokens`, `max_full_evals_per_day` or `stop.patience` stays stopped when
   the same command is run again, and the `spent=` on each generation line is
   the directory's total. To go on, raise the cap or use a new `--run-dir`.

7. **Tell the model what it may use.** Fill in `problem.tools`,
   `problem.constraints` and `problem.what_counts_as_new` — see
   [the problem description](#the-problem-description-in-named-sections). If
   your skeleton offers a helper the block is meant to call, name it in
   `tools`, with its signature. The framework cannot infer it, and a model that
   does not know a tool exists will not use it.
8. **Run `preflight`** before you run anything you are paying for.

`python -m evolvekit init <dir>` writes a commented starter config and a
`.env.example`. `examples/binpacking/` is the worked version of all eight
steps.

### About the bin-packing numbers

The example evolves a `priority(item, bins)` function inside a fixed greedy
online packer, FunSearch-style, and reports mean excess of bins used over the
L1 lower bound, in percent. Instances are generated deterministically from
seeds in two published shapes — uniform "OR-like" (capacity 150, sizes 20–100)
and Weibull (capacity 100, Weibull(45, 3)) — and **nothing is downloaded**.

The best-fit seed scores 5.871% on the 20-instance `full` set, which sits right
next to the ~5.81% usually quoted for best fit on OR-Library OR1, and FunSearch's
5.30% on the same file is the yardstick to beat. Those numbers are comparable in
*spirit* only: these are OR-shaped instances, not OR1 itself. Only a manually
downloaded OR-Library file would make the comparison direct.

### The second example: circle packing, n = 26

`examples/circlepacking/` is the AlphaEvolve / OpenEvolve / ShinkaEvolve
benchmark: place 26 non-overlapping circles inside the unit square so that the
**sum of their radii** is as large as possible. It is here because it is not
bin packing — a continuous geometry problem with one instance, no natural
proxy, and no hold-out — and because it has published reference points.

**Reference points**, as reported by their authors. None of them is a claim
about this repository, and none of them has been attempted here yet:

| System | Sum of radii | Budget as reported |
|---|--:|---|
| AlphaEvolve (2025) | 2.635 | n/r |
| OpenEvolve | ≈ 2.634 | ~800 iterations, two config phases |
| ShinkaEvolve | 2.636 | ~150 evaluations |
| ThetaEvolve | 2.63598 | 205 k programs, 8×A100 |
| LoongFlow | matched | 258 calls |

The seed in `skeleton.py` is a 5×5 grid of radius-0.1 circles — which exactly
fills the square — plus one circle dropped into the first interstice, where
four touching circles leave room for `0.1 × (√2 − 1)`. That sums to
**2.5414214**: deterministic, legal, and about 3.6 % below the published
figures. There is no search in it at all.

The fixed part of the skeleton is the anti-gaming boundary, and it is a
*repair function* rather than a hold-out:

* `repair()` clamps every centre into the square, clamps every radius to its
  distance from the nearest wall, and shrinks overlapping pairs until nothing
  overlaps. Radii only ever go **down**, so a cheating proposal cannot buy
  score — and it is never voided either. The objective, `sum_radii`, is
  measured on the repaired packing.
* `violations()` measures the **raw** proposal and reports `overlap_violation`,
  `bounds_violation` and `count_violation`, all continuous and all zero for a
  legal packing (with a 1e-9 tolerance, so touching circles are not charged for
  arithmetic). They are the penalty terms, so a near-miss ranks just below a
  clean packing instead of scoring nothing.
* `descriptors()` reports `radius_variance` and `boundary_fraction` — behaviour,
  not quality. `radius_variance` is the archive's second axis: it separates
  "26 equal circles" from "a few big ones and a lot of filler", two families
  that can score alike and want different mutations.
* `construct_packing()` — the evolve block — may run a time-bounded local
  search. `TIME_BUDGET_S` (2 s) is the budget it should give itself; the
  stage's 30-second timeout is the hard limit, so a candidate that ignores the
  constant is killed rather than rewarded. Standard library only, no numpy.

**Two stages, and no hold-out — on purpose.** A hold-out catches a candidate
that fitted the instances it could see. Here there is exactly one instance and
it *is* the problem, so there is nothing to hold out and nothing a hold-out
could generalise to. Faking one (a smaller `n`, a rectangle) would be a
different problem, not a proxy for this one. The referee does that job instead.

Offline, against the `fake` provider:

```
python -m evolvekit run --config examples/circlepacking/evolvekit.yaml \
    --run-dir runs/circles --generations 2
```

Two generations, about two seconds: the scripted improvement replaces the
frozen grid with a penalty relaxation that lets the centres move, reaching
2.5794 raw and **2.5702** once its residual overlap is charged.

For real, through a Claude Code subscription or an OpenRouter key:

```
python -m evolvekit run --config examples/circlepacking/evolvekit.claude.yaml \
    --run-dir runs/circles-claude
```

That variant `extends` the offline one, so the problem, the evaluator and the
search are identical; it changes the backend (`claude-cli`, haiku + sonnet), a
$5 cap, 30 generations, and `stop.max_usd_since_improvement: 0.50`.
`evolvekit.openrouter.yaml` beside it is the cheaper mix — an OpenRouter key
for the small slot, the subscription for the big steps; see
[Running for real](#running-for-real). **Expected cost:**
on the Phase B bin-packing evidence — 18 paid calls for $0.83, so roughly
$0.05 per call with the CLI's ~13 k cached-input overhead — 30 generations at
2–6 children is 60–200 calls, or **$3–5**, which is what the cap is set to. The
evaluator itself is free: one packing takes under half a second of local CPU
and there is no solver.

This run has not been bought. When it is, the honest comparison is against the
2.5414 seed and against the published figures above — not a claim of having
matched them.

## The quality of evolvekit's own code

For people who work on evolvekit: is its code easier to follow, faster, lighter
and as good at searching as it was? Everything here runs offline on made-up
data, without keys and without a model. It needs the `dev` extra
(`pip install -e ".[dev]"`: complexipy and pyperf are in it).

### The numbers: `python tasks.py quality`

```
python tasks.py quality                              # this checkout; saved as runs/quality.json
python tasks.py quality ../older --out older.json    # the evolvekit in another folder
python tasks.py quality --seeds 50                   # a larger part of the search-quality benchmark (default 10)
python tasks.py quality --quick                      # every job once, to see that it works; not for comparing
```

It measures four goals; lower is better for every number.

| Goal | What is measured | With |
|---|---|---|
| Easier to understand | how hard every function in `evolvekit/` is to follow (cognitive complexity) | complexipy; its ignore comments are not obeyed |
| Faster | how long seven everyday jobs take | pyperf, in several processes, one job at a time |
| Lighter | the most memory Python had in use during the same jobs | Python's own `tracemalloc`, in a separate process |
| Better results | how far evolvekit's search ends from the known best answer, in percentage points, over the five problems of [benchmarks/search_quality](../benchmarks/search_quality/README.md) (the `short` budget, as a study ships, ten studies each) | the benchmark's own code; its kept records are not touched |

The jobs (`benchmarks/quality/jobs.py`):

| Job | What happens |
|---|---|
| `engine.start` | `evolvekit run` on a search that is already complete: it starts, reads the run and has nothing to do |
| `engine.try` | a small study's search on an application that answers at once, divided by the combinations it ran. Each combination runs on two cases, a process each, so this is evolvekit's own time, its waiting and the harness SDK included. Its memory is that of the whole search |
| `engine.final_check` | the final check of that study: 2 held-back cases, 3 runs each, for the best and the starting point |
| `app.start` | `evolvekit app` on a library of 20 finished studies, until it has served its page |
| `app.home_first` | opening Home right after the app started |
| `app.home` | opening Home again |
| `app.study` | opening the page of a study that was not opened before, after Home |

Opening a page is every request the page makes to the app; drawing it in the
browser is not measured. Memory is what Python allocated in evolvekit's own
process: not the processes it starts, nor what a C library allocates by itself.

**Another version.** With a folder, the evolvekit in that folder is measured
with *this* checkout's measuring code, so two versions are held against the same
ruler (`git worktree add ../older <commit>` makes such a folder). Nothing is
written into it. It runs with this Python and the packages installed for it.
Compare times and memory only between runs on the same machine and the same
Python, close together. A job the other version cannot do is listed under `failed` with the
reason, the rest is measured, and the command exits with 1. Exit code 2 means
that nothing was measured (no evolvekit in the folder, a wrong option).

**The file** is one JSON object:

| Key | What it holds |
|---|---|
| `format` | `evolvekit-quality/1` |
| `made_at`, `seconds` | when, and how long the measuring took |
| `code` | `folder`, `version`, `commit`, `changed` (uncommitted changes in `evolvekit/`); the last two are null when the folder is not a git checkout |
| `machine` | `system`, `python`, `cpus`, and the versions of `complexipy` and `pyperf` |
| `settings` | `quick`, `seeds` |
| `failed` | `{"<goal>.<job>": reason}`: `complexity`, `speed.app.home`, `memory.engine.try`, `results.far`, …; empty when all went well |
| `complexity` | `functions`, `total`, `worst`, `hard` (functions above `hard_above`, 25), and `scores`: `{"evolvekit/cli.py::cmd_run": {"score", "line"}}`, a method as `file::Class::method` |
| `speed` | per job `says`, `unit` (`second`), `median`, `mean`, `stdev`, `values` |
| `memory` | per job `says`, `unit` (`byte`), `peak` |
| `results` | `unit`, `short_of_best` (the mean over the problems), and per problem in `problems`: `short_of_best`, `best_gain`, `studies` (one number per study) |
| `pyperf` | the timings as a pyperf file; `benchmarks.quality.measure.pyperf_suite(document)` gives pyperf's `BenchmarkSuite`, to compare two files with pyperf |

`complexity` and `results` are null when they could not be measured.

**How steady it is.** Three runs on the same code (2026-12-22, Linux, 4 cores)
took 111 s each. Complexity and search quality came out exactly the same,
memory within 1 %. Times moved more: most medians by 1 to 5 %, the start of the
search engine by 11 % and the study page by 20 %, because the machine itself
was faster or slower for seconds at a time. So one pair of runs does not prove a
small change in time.

### The gate: `python tasks.py quality-gate`

```
python tasks.py quality-gate                      # this checkout against the code it would be merged into (origin/master)
python tasks.py quality-gate origin/other         # ... against another branch, from the commit where this one left it
python tasks.py quality-gate ../older             # ... against the checkout in another folder
python tasks.py quality-gate --out both.json      # also save everything that was measured, as {"before", "after"}
```

It compares two versions and refuses the new one when a number is **clearly
worse**. It says which number, by how much and where, and prints every number
before and after. The workflow `quality-gate` runs it on every pull request, on
Linux, beside `test`. There it compares the pull request, merged into its target,
with that target. Both versions are measured on the same machine in the same
run, with the pull request's own measuring code.

| Number | Clearly worse means |
|---|---|
| `complexity.<file>::<function>` | an existing function scores at least 10 points more than it did and ends above 25, or a new function scores above 25 |
| `speed.<job>` | more than 10 % slower, and pyperf finds the difference significant |
| `memory.<job>` | more than 5 % more memory |
| `results.<problem>` | the search ends further from the best answer than before by more than 0.11 percentage points (`far`, `ridge`), 0.085 (`mature`), 0.08 (`many`) or 0.035 (`nothing`) |
| `results.all` | the same for the mean of the five problems: more than 0.04 points |

A number is **clearly better** from the same limits on: a time 10 % faster (pyperf
divides the old mean by the new one) and significant, 5 % less memory, a function
that scored above 25 at least 10 points easier, a search that much closer. The
gate marks such a number, so nobody has to judge what is noise.

A function that moved to another file or class, or got another name, is found
back when at least 60 % of its lines are the same, and is then held against what
it was. A bigger code base alone never counts. When `evolvekit/` is the same in
both, there is nothing to measure and it passes in seconds (`--always` measures
anyway).

**When a number has to be worse,** say so in the pull request's text, one line
for each number:

```
Worse on purpose: speed.engine.start: it now checks every setting before it starts
```

The gate prints this line with the number filled in. Saving the text runs the
check again; it then passes and shows the reason. Put an empty line above the
first such line. A line without a reason, with another number, inside another
paragraph, or in text the page does not show at once (an HTML comment, a tag, a
folded part) does not count.

**What cannot be measured.** A job that works in the old version and fails in the
new one is refused, and a written reason does not help: make it work, or change
`benchmarks/quality/jobs.py` in the same pull request when evolvekit is now
called in another way. A job that fails in the old version or in both is listed
as "not compared" and passes. A job that fails is tried a second time first;
when that works, the answer says what went wrong the first time.

**A weekly fix** ([weekly-fix.md](weekly-fix.md)), a pull request from a branch
that starts with `claude/weekly-fix`, is also refused when its text has a line
"Worse on purpose:", when anything is not compared, or when it changes any file
other than these: `evolvekit/`, `docs/` except `weekly-fix.md`, `README.md`, and
new test files `tests/test_*.py`.

Exit code 0: passed. 1: refused. 2: nothing was compared (no evolvekit in the
folder, a commit git does not know, an event file that cannot be read).

**How the times are taken** (`benchmarks/quality/pair.py`). Six rounds; in each,
every job of the one version runs right beside the same job of the other, in a
process of its own, and the order changes every round. A time that looks clearly
worse or better after that gets six more rounds, and all twelve count.

**How the search is compared.** Both versions first do 50 studies a problem. The
same search gives exactly the same numbers. When any number differs, the search
was changed: both then do 200 studies a problem, and only those count. That
makes the check about 11 minutes long instead of 6 to 9.

**Where the limits come from.** On 2026-12-22 the same code was compared with
itself on ten of GitHub's machines (`ubuntu-latest`, Python 3.12, eight rounds).
Complexity and search quality came out exactly the same and memory within
0.03 %. The two means of a time differed by:

| Job | Typical difference (standard deviation) | Largest of the ten |
|---|---|---|
| `engine.start` | 4.2 % | 12.7 % |
| `engine.try` | 1.2 % | 3.0 % |
| `engine.final_check` | 0.6 % | 1.4 % |
| `app.start` | 0.5 % | 1.2 % |
| `app.home_first` | 1.4 % | 4.0 % |
| `app.home` | 0.8 % | 1.2 % |
| `app.study` | 0.7 % | 1.3 % |

The 12.7 % was one start that took three times as long as the others; pyperf did
not find the difference significant. The rule was then tried on rounds drawn from
these measurements, 2,000 times a job. It refused the same code at most 2 times
in 2,000. It let through at least 92 % of the slowdowns of 8 %, and caught 73 to
93 % of those of 11 % and at least 87 % of those of 13 %. So **a slowdown of up to
about 10 % slips through**. Memory has no noise to speak
of: its 5 % leaves room for what a normal feature adds.

Search quality has luck instead of noise: a change can make the search draw other
random numbers. With other random numbers, on 400 studies a problem, the mean of
200 studies moved by 0.012 points for all problems together (standard deviation)
and by 0.010 to 0.035 for one. The limits are about 3.3 times that. Broken on
purpose, over 200 studies a problem, the search (now 0.52 points short) did this:

| What was broken | All problems | The gate |
|---|---|---|
| the model step and the local step both guess at random | +0.099 | refused |
| the model step guesses at random in the lower half of every range | +0.069 | refused |
| the model step guesses at random | +0.048 | refused |
| the model step is left out | +0.025 | **passes** |

So **a search that ends up to about 0.04 points further from the best answer
slips through**, 8 % of what it is short of now; luck alone can look like that.

**What it does not see.** Up to 9 points a pull request, a function can get
harder bit by bit; the weekly report ranks it once it is above 25. Code outside a function has no
score. Both versions run with the packages installed for the new one, so a
dependency that got slower is not seen. A new function above 25 counts as worse
even when it was taken out of a harder one: split it further. A pull request
brings its own copy of the gate and of the workflow, so look twice at one that
changes `benchmarks/quality/` or `.github/`.

### The report: `python tasks.py quality-report`

```
python tasks.py quality-report                     # writes runs/quality-report.md
python tasks.py quality-report --seeds 20          # fewer studies per search problem (default 100)
python tasks.py quality-report --quick             # every job once, to see that it works; not for comparing
python tasks.py quality-report --publish FILE      # measure nothing: put FILE in the report issue
```

It ranks the weakest spots of evolvekit and shows every number of the four goals
now, a week ago and at the start (`benchmarks/quality/report.py`). No model is
used.

**What it measures.** Three commits, one after another on the same machine, with
the measuring code of this checkout: today's `master` (`origin/master` where
there is one), the last commit of `master` that is at least a week old (on its
first-parent line), and the commit the measuring started from
(`0f7357c`). Two of them that are the same commit are measured once. Nothing is
kept between runs, because times from two machines cannot be compared. It needs
the whole git history: in a shallow clone it says what to fetch and exits with 2.
A job an older version cannot do shows as `cannot run`, with the reason under
"Not measured". Exit code 1 means that nothing of today's code could be measured.

**The ranking.** First come the spots that got clearly worse since a week ago: a
function above 25 whose score rose (or that is new), a time more than 25 %
longer, memory more than 5 % higher, or a search problem more than 0.05 points
further from its best answer. Then the four goals take turns, each giving its
worst spot, then its second worst: the hardest function, the slowest job, the
heaviest job, and the search problem where the largest share of the possible
gain is missed. Which goal goes first changes every week, so that a spot nothing
can be done about does not stay on top. The list has ten spots.

**The issue.** The workflow `.github/workflows/quality-report.yml` runs on Sunday
evening (Amsterdam time), and by hand. It keeps the report in one issue: it opens
it the first time and replaces its text after that, without comments. It only
updates an issue that GitHub's own bot opened and that starts with the report's
marker. The one job may write issues; it uses no secret besides GitHub's own
token.

**The weekly fix** reads this ranking: [weekly-fix.md](weekly-fix.md).

## What's inside

Everything below is implemented and green (548 offline tests, about two
minutes; +30 PyVRP tests in `.venv-pyvrp`), and covers the whole range from
millisecond-fast, deterministic, mocked benchmarks up to hour-long,
stochastic, Azure-backed evaluators.

- **Config** (`evolvekit/config.py`) — the full `problem` / `evaluate` /
  `models` / `budget` / `stop` / `search` schema, validated, with key-path
  error messages and unknown-key rejection. Cross-key validation too: an
  embedding novelty gate without a `models.embed` slot, or with one pointing at
  a backend that has no embeddings API, is refused before the run starts, and
  so is a `seeds: N > 1` stage whose command has no `{seed}` placeholder.
- **The prompt** (`evolvekit/prompts.py`) — a cacheable system half carrying
  the problem's `description`, `tools`, `constraints` and `what_counts_as_new`
  as named sections, and a bounded user half carrying the parent's block, its
  score breakdown, its evaluator's own notes, change summaries of 1 to
  `search.inspirations` inspirations,
  the meta-scratchpad, what was tried on this parent (its last five
  children), the "Already tried" dead-end list, and the operator
  instruction. Nothing in it grows with the number of generations.
- **Providers** (`evolvekit/providers/`) — `azure`, `openrouter`, `claude-cli`
  and `fake` behind one `complete()` Protocol, plus an optional second
  capability, `embed()`, that the two OpenAI-shaped backends and `fake`
  implement and `claude-cli` explicitly refuses. The two OpenAI-shaped backends
  share one client with a bounded retry (three attempts, 2 s / 4 s, on 429 and
  5xx only) and a failure classifier whose `ProviderError` messages name the
  cause. `claude-cli` is smoke-tested against the real CLI; `azure` is
  contract-tested against recorded responses, error shapes included.
- **Evaluation** (`evolvekit/evaluate/`) — the staged cascade,
  `top_k_per_generation` and `archive_percentile` promotion, linear and `log1p`
  penalty scales, a private hold-out that vetoes a candidate below the seed's
  (`evaluate.holdout_veto`), hard reject confined to stage 0, optional
  `text_feedback` prose per stage, multi-seed stages that average their KPIs
  and record a per-KPI coefficient of variation, and a behaviour signature per
  command stage that stops a candidate the moment it reproduces an earlier
  one's KPIs — at nine significant digits on a deterministic stage, three on a
  stochastic one.
- **Accounting** (`evolvekit/ledger.py`, `evolvekit/budget.py`,
  `evolvekit/economics.py`, `evolvekit/lock.py`) — append-only `runs.jsonl` and
  `usage.jsonl` (embedding calls included), per-candidate traces, USD from a
  price table or from provider-reported spend, USD/token/full-eval caps, a
  per-generation economics series, a stop policy over patience, target, USD
  since the last improvement and gain per USD, and one writer per run
  directory.
- **Archive** (`evolvekit/search/archive.py`) — a MAP-Elites grid over
  configurable KPI descriptors, one elite per cell plus a global top-k,
  children counts, lineage, ShinkaEvolve parent sampling, persisted to
  `archive.json` and rebuildable from `runs.jsonl`.
- **Search** (`evolvekit/search/`) — `diff`, `rewrite`, `crossover`, scheduled
  `big_step` and a real `param_lhs`; inspirations drawn from other cells and
  passed as LLM-free change summaries; three novelty filters (exact structural
  hash, a similarity gate that flags rather than rejects, and a behavioural
  signature that stops a monotone re-expression at the first stage that scores
  it and tells the parent why); TurboEvolve-style adaptive breadth; and a
  40-line meta-scratchpad refreshed by the small model.
- **Pre-flight** (`evolvekit/preflight.py`) — `python -m evolvekit preflight`
  runs the seed through every stage including the hold-out, prints each stage's
  KPIs, notes and duration, and checks the timeouts, the daily full-evaluation
  cap and the projected wall clock against those measurements. `0` clean, `1`
  warnings, `2` failures. `--provider-check` adds one minimal call per
  configured model role.
- **Views** (`evolvekit/leaderboard.py`) — markdown and single-file HTML with
  lineage, cell coordinates, no-op/duplicate/behavioural/near counts, a
  hold-out flag, an archive grid drawn as 2-D slices when it has more than two
  axes, and an inline-SVG chart of best score against cumulative USD.
- **Harnesses and studies** (`evolvekit/harness/`, `harnesses/`) — the
  harness format and its loader, the SDK every harness carries
  (`evk_harness.py`: tables in a read-only SQLite database, data changes on
  SQL-selected rows, constraints before solving, KPIs, weighted sums and
  guardrails, exit codes that mean something), studies and their compilation
  into ordinary run directories with an automatic plan and a final check,
  `harness check` with drift detection, the `harness` and `study` commands,
  and two harnesses: PyVRP 0.14 (27 settings, six levers, twelve KPIs, ten
  tagged samples) and the demo tour.
- **Examples** — `examples/binpacking/` is a three-stage cascade that runs
  offline in about ten seconds and improves on its seed twice, exercising every
  operator, all three novelty verdicts, the near-duplicate flag and both
  directions of adaptive breadth on the way. `examples/circlepacking/` is the
  n = 26 benchmark: a two-stage cascade with a fixed repair function instead of
  a hold-out, seeded at 2.5414. Both carry three configs — the offline one and
  two paid variants (`.claude.yaml`, `.openrouter.yaml`) folded onto it via
  `extends` so they cannot drift — both name their tools and constraints in the
  prompt, and both evaluators emit `text_feedback` and accept `--seed`.
  `examples/pyvrp/` (see [its README](../examples/pyvrp/README.md)) is the
  heavyweight third: a synthetic 3,000-order vehicle-routing instance, a
  skeleton whose evolve block is PyVRP's own `SolveParams` under a hard 900 s
  cap, and a 120 s proxy → 900 s × 2 seeds full → 900 s private hold-out
  cascade, with the defaults' baseline recorded for comparison.
  `examples/trade-off/` is a harness with a made-up program, for a study that
  ends with a curve ([a trade-off](#a-trade-off-evaluatescoremeasures)).

Known gaps, all deliberate:

- **The near-duplicate gate is syntactic by default.** The `local` method
  compares AST node types, which catches "the same rule with different
  constants" exactly and catches "the same idea expressed differently" not at
  all. The `embedding` method exists for the second case but has never been run
  against a real embeddings endpoint — only against mocked clients and `fake`.
- **The behaviour signature is exact** on a deterministic stage. Two rules that
  differ only on instances outside the current input set look like twins. That
  is the trade the filter makes on purpose. On a stage that is not repeatable
  the noise rule replaces it, and trades the other way: a real difference
  smaller than the noise margin can be called a twin (about 8 % at four noise
  sd, never a real gain; see [the novelty filters](#the-novelty-filters--structural-near-and-behavioural)).
- **`preflight` measures the seed, once.** Its timeout advice is as good as the
  assumption that the seed's cost is representative, which on a problem whose
  candidates can pick their own effort it is not. The 1.5× headroom is the
  hedge, not a guarantee.
- **The economics stop rules have no defaults**, because there is no defensible
  answer to "how much score is a dollar worth" on a problem the framework has
  never seen. They are off until someone sets them for their problem.
- **`param_lhs` picks one variant per child** rather than sweeping a batch.
- **The two benchmark targets are still unattempted**: ≤ 5.5 % excess on the
  OR-shaped bin-packing set inside a fixed USD cap, and a circle-packing run
  against the published ~2.635. `examples/*/evolvekit.openrouter.yaml` is the
  cheapest way to settle either. The Azure backend has never spoken to a real
  endpoint from this repository — `tests/test_azure_contract.py` is recorded
  responses, not a live call.

