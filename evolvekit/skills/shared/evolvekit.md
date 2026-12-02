# evolvekit reference

Both skills, `evolvekit-study` and `evolvekit-harness`, read this file: the words, where things live, the commands, the verdict document and the rules.

## Words

| Say | Meaning | Not |
|---|---|---|
| study | one question put to evolvekit: an application, what may change, the cases, the goal | config |
| case | one problem the application solves; the study's material | instance |
| held-back case | a case kept out of the search and used only in the final check | test instance |
| starting point | today's settings and data (in a code study, today's code: the starting commit), what the result is compared with | baseline |
| measure | a number the application reports about a solution, with a direction (lower or higher is better) | KPI |
| goal | the measures in order of importance (`goal.levels`), or two or three that pull against each other (`goal.measures`, a trade-off), and which way each should go | |
| rule | a limit a solution must keep, or the fixed rule the final check decides by | |
| combination | one set of values to try for the settings and data that may change; in a code study, one change to the open files | candidate |
| round | one pass of the search over a group of combinations | generation |
| final check | the best combination against the starting point on the held-back cases, paired | confirm |
| point | a combination on a trade-off's curve | |
| pick | a point of a trade-off chosen to be checked on the held-back cases, with a role per measure: must gain, or may lose up to an amount; at most three per study, and one cannot be undone | |
| runs per case | how many times each held-back case is solved in the final check | seed |

`--json` documents and `study.yaml` keep the engine's key names (`kpis`, `seeds`, ...); sentences for people never do.

## Where things live

The library home is `EVOLVEKIT_HOME`, else `~/evolvekit`. It holds `studies/<slug>/`, `harnesses/` (installed ones), `settings.yaml`, `.env` (keys, never printed) and `app.json` (the running app's address).

A study folder `studies/<slug>/` holds `study.yaml`, `harness/` (the study's pinned copy of its harness), `cases/`, `inputs/`, `preview/` and `runs/<id>/`.

A run folder `runs/<id>/` holds `job.json` (the phase, and its `plan`: the planned numbers, plus after every round `rounds_done`, `rounds_left` and `measured` `{round_s, ai_child_s}`, the re-plan from the rounds measured that "At this pace about k of N rounds" reads; a search that settled ends early with `search.converged: true`, and `final.saved` `{s, spent, why}` says whether the final check spent the time it saved: `why` is `extended`, `cases`, `answered` or `at_cap`), `job.log` (what a failed run said), `queued.json`, `launch.json`, `confirm/final/` (the final check; on a warm-started study also `against_defaults.json`, the comparison behind the verdict's `against_defaults`) and `downloads/` (the exports). A run of a study that trades measures has `search_finished_at` in `job.json`, its picks' checks in `confirm/pick-<n>/` and the starting point's runs they share in `confirm/picks/cache/`; while a pick is checked `check` has `label` and `pick`, and once one is finished `final` is the run's standing pick (its latest use, else its latest finished one): `candidate`, `confirmed`, `decision`, `seeds`, `comparison`, `pick` (its number), `picks` (the run's finished ones), `tradeoff`, and `unfinished` (a number) while one is not finished, kept when a resume or a continuation of the run is stopped, aborted or fails; a check stopped before any was finished leaves `{stopped: true, pick, tradeoff}`. The study folder keeps them all in `picks.json` (`{schema: 1, entries}`: per pick `n`, `ordinal`, `run`, `id`, `settings`, `by`, `goal`, `roles`, `judged`, `level`, `label`, `comparison`, `reread_of`, `cases`, `state`, `seeds`, `begun`, `reads`, `decision`, `limited_by` and times; never edit it) and `picks.lock` while one is checked (another one is refused; delete it only when no check of the study goes), and `picks.launching` for the moment a pick's check is being launched (a second launch is refused; it is taken over after two minutes). The run's dashboard draws the engine's status document, for engineers; its `progress.noise` says how much one run of a combination varies at the last stage of the search (`stage`, `repeatable`, `source`, per measure `sd`, `sd_across`, `cv`, and `runs_per_candidate`), and its `best.replicates` how many runs at the last stage the best's values are the mean of; each of its `parameters.items` has an `importance` that compares siblings (children of one parent in one round): `value` (|ρ| of each child's change of the setting from the parent against its score's change, the siblings' mean taken out), `n` (the children compared; one drawn anew by `param_lhs`, `param_tpe` or `param_cross` is left out), and `p`, the share of `shuffles` (999) shuffles among siblings that go with the setting as strongly (`null` under five children); none of these is a claim about the result: only the verdict's `line` is. A code study's run also holds `work/trees/` (each combination's folder, a git worktree of the source, removed as soon as its evaluation has finished; none stays when the run ends, the best's included: `study export --diff` and `study pr` rebuild the change from the run's recorded diff), `best.patch` (`study export --diff`) and `pr.md` (the body `study pr` writes), and `pr.json` (the branch it made, and whether it was pushed). A code study's `study.yaml` says where the source is in `vary.code` (`repo`, `from`, `open`, `brief`).

A harness in an application's repository is `harness/` (or `harness/<id>/` when the repository holds several): `harness.yaml`, `runner.py`, `evk_harness.py` (the SDK), `AGENTS.md`, `templates/`, `samples/`. Templates come from the harness folder: `harness/<id>/templates/*.yaml` in a repository, or the study's pinned copy `<study>/harness/templates/` once `study new` has made the study. The skills live in `.agents/skills/<name>/`, with this file as `references/evolvekit.md`.

## Commands

Every command starts with `evolvekit`; `python -m evolvekit` is the same when `evolvekit` is not on PATH. Every `study` command takes `--home DIR`.

| Command | Does | Exit |
|---|---|---|
| `evolvekit doctor [--app PATH] [--json]` | is this machine ready; with `--app`, asks every harness whether the application is its own; a provider ✗ on a fresh home is no fault unless AI help is on | 0 when every line is ✓, else 1 |
| `evolvekit harness list` | the harnesses evolvekit can offer | |
| `evolvekit harness discover (--program PATH \| --python PATH --module NAME) [--json]` | what an application exposes, before a harness exists: a first list of candidate settings | |
| `evolvekit harness new DIR --from ID` | a new harness as a copy of the closest one | |
| `evolvekit harness new DIR --kind program` | a runnable skeleton; the kinds are `program` and `python` (default) | |
| `evolvekit harness pack DIR [--out OUT]` | zip a harness to share it; the zip goes next to the harness, or into OUT | |
| `evolvekit harness install ARCHIVE [--home DIR]` | install a packed harness into the library home | |
| `evolvekit harness check DIR --app PATH --json` | does the harness work with this application; prints `{"ok", "checks"}` | 0 all pass, 1 warnings only, 2 failures |
| `evolvekit study new NAME --harness ID [--template T] [--app PATH] [--warm] [--json]` | a new study folder in the library home from a harness (`--harness` takes ID, or a harness folder) and a template; `--dir PATH` writes a standalone study folder outside the home instead; `--warm` starts from the latest `use` winner of the finished studies on this harness, with a prior around it that halves with every later study that tuned the setting and shrinks when the cases differ | 2 `--warm` with `--dir` |
| `evolvekit study application SLUG PATH` | say where the study's application is | |
| `evolvekit study application SLUG --detect` | list the applications found on this computer | |
| `evolvekit study code SLUG [--repo PATH] [--from REF] [--brief TEXT] [--json]` | a code study: where the source is (default: the harness's own folder), the base it starts from (`HEAD`, a branch, or `working`), and what to improve | 0 set; 1 a relative path, no proposal, no `code:` in the harness, not a git folder, no such ref |
| `evolvekit study list [--json]` | the studies in the library home | |
| `evolvekit study cases SLUG --add FILE... [--hold-back N] [--json]` | add cases and hold some back for the final check | |
| `evolvekit study groups SLUG [--k N] [--json]` | group the cases by their features (or by the tags given in the app's Cases list) into `groups.json` (`"format": 2`); a group needs at least two cases to learn from; by features the cases are one group unless they separate clearly (best silhouette at least 0.5, `min_silhouette`), the groups are made from the cases to learn from only, and the held-back cases are placed by the one-split rule (`assigned`, `stump`, `accuracy`) | 1 a case cannot be solved or a run is going, 2 `--k` outside 2 to 5 |
| `evolvekit study check SLUG` | name what is still missing before the study can run | 0 ready, 2 problems |
| `evolvekit study preview SLUG` | solve the smallest training case at the starting values | |
| `evolvekit study compile SLUG` | prints the plan: rounds, combinations (with AI help, the seconds it assumes for each AI change), the final check, "done around HH:MM" (a study with a `schedule`: "starts Sat 00:00; about 18 min of search; done around Sat 00:18", on its windows) and a note when too few cases are held back for a firm answer, or the thin plan with its three ways out; writes no run folder unless `--run-id ID` is given | 0 a plan; 2 a thin plan or a problem |
| `evolvekit study run SLUG` | compile, search and run the final check in the foreground | |
| `evolvekit study start SLUG [--now] [--more H] [--wait [--timeout S]] [--json]` | start the study as the app's Start does (queued while another study runs). A study with a `schedule` is armed and waits for its first window (`scheduled: next window Sat 00:00`; only a running app keeps the windows); `--now` starts it at once, as a session no window's end stops; after a finished campaign it begins a new one; `--more H` gives its finished run H hours more search time, spent in its next window, never now ("Scheduled 18 min more for the next window (Sat 00:00)") | 1 `--more` on a study with no schedule, a run that cannot go on, or under 10 minutes in all |
| `evolvekit study bakeoff SLUG --ref REF [--ref REF] [--wait [--timeout S]] [--json]` | a code study: check given branches against the starting point on the held-back cases, with no search; the verdict's `candidates` hold each branch's own line; needs no AI help | 0 started or queued (with `--wait`, as `study wait`); 2 a settings study, a study not ready, no held-back case, no such ref, a branch outside the open files or one that does not apply on the starting commit |
| `evolvekit study pick SLUG ID [--gain MEASURE]... [--may-lose MEASURE=AMOUNT]... [--goal FILE] [--run ID] [--show] [--wait [--timeout S]] [--json]` | a study that trades measures: check the point `ID` of a finished run's trade-off on the held-back cases (at most three per study); prints which pick it is ("pick 1 of 3") and each measure's role in words -- must gain, may lose up to an amount (`3%`, or a number in its units), reported -- before it starts; `--show` prints them and records nothing, so show them to the engineer first. The same point as a pick whose check was not finished finishes it. `--json`: `{"run", "pick", "started", "plan"}` (with `--show` the plan), a refusal `{"ok": false, "error"}`. The plan has `id`, `settings`, `goal` (its trade-off document), `cases`, `measures` (`kpi`, `says`, `unit`, `direction`), `roles` and `prefilled` (`{measure: {"role": "must_gain" | "may_lose" | "report", "value", "relative"}}`), `words` (each role in a sentence, in the measures' order), `gain_pct`, `noise_pct` (what the search showed), `notes`, `reread_of` (the pick whose stored runs answer it, else `null`) and `pick`: `{"n", "ordinal", "allowed", "finishes"}` -- the number it is to be declared with in `picks.json`, its place among the picks that count ("pick 1 of 3"), `allowed` (3), and `finishes`, `true` when it finishes the run's pick whose check was not finished (the document is then that pick's as declared: `prefilled` equal to `roles`, no `notes`). Say the pick by `pick.ordinal`. With `--wait` it says this pick's own answer, its line as the verdict's `picks.used` has it, and when the run's answer is another pick's, "The run's answer stays pick 1's: <its line>", then the verdict's advice; `--json` prints this pick's entry of `picks.used` with `standing` (the run's standing pick) and `standing_line` (its line when it is another pick, else `null`). | 0 started or shown (with `--wait`, as `study wait`); 1 an unknown study, the study runs, another study's run has the computer, or another session is starting a pick of it; 2 no such run or point, the starting point, a point without full-case data or that broke a limit, roles already checked, the same settings in another run, a measure outside the study's picks, a fourth pick, a pick not finished, or (with `--wait`) a pick its process refused, `pick n (ID) was not checked: <why>`; 4 `--wait` timed out |
| `evolvekit study stop SLUG [--json]` | stop the running run, or take back a queued one; on a scheduled study it also pauses the campaign (`study start` resumes it) | |
| `evolvekit study status SLUG [--run ID] [--json]` | where the run is: the state line, or the app's status document | |
| `evolvekit study watch SLUG [--every S] [--json]` | the status every few seconds until the run ends; starts a queued run | |
| `evolvekit study wait SLUG [--timeout S] [--json]` | wait until the run has ended; on a scheduled study, until the campaign has its answer | 0 done, 1 stopped or failed (a campaign: paused, or ended without a finished run), 4 timeout |
| `evolvekit study verdict SLUG [--run ID] [--json]` | the final check's answer: the verdict and what to do about it | |
| `evolvekit study report SLUG [--run ID] [--markdown \| --json]` | the report of a run: the verdict document, or `--markdown` for people | |
| `evolvekit study rerank SLUG --goal FILE [--run ID] [--json]` | rank a finished run's combinations again under the goal in a YAML file (`goal` with `measures` and an optional `balance`, or with `levels`; `guardrails` when the limits change); runs nothing; writes `runs/<id>/tradeoff.<name>.json`, `--json` prints it | 0 written; 2 a goal file or run that cannot be read, a run that has not ended, a bake-off, a campaign, a run per kind of case, a code study |
| `evolvekit study export SLUG --diff [--run ID] [--json]` | a code study: the best combination's change as `runs/<id>/best.patch`; prints its path | 0 written; 2 no `--diff`, a settings study, a run that has not ended, or the starting point stayed the best or the search did not run |
| `evolvekit study pr SLUG [--run ID] [--base BRANCH] [--draft] [--yes] [--json]` | a code study: prints the verdict's line (after a final check on fewer than 3 held-back cases, a `note:` line under it, which `pr.md` carries too) and what it will do -- the branch `evolvekit/<slug>-<run>` with the best's change, the push, the PR with `gh` (the report as its body) -- and does it only with `--yes`; ask the engineer first. The commit is the engineer's own (their git identity and hooks); `--base` is the branch the PR goes into (default: the repository's default) | 0 printed or done; 1 the branch exists, a hook of the repository refused the commit, or the push or `gh` failed (with `--json`, `{"ok": false, "error", "state"}`); 2 a settings study, a run that has not ended, the starting point stayed the best or the search did not run, or the change does not apply on `HEAD` |
| `evolvekit study open SLUG [--no-browser]` | print the study's address in the app (starting the app if none runs) and open it | |
| `evolvekit app --service [--home DIR]` | the app with no browser or console, logging to `<home>/app.log` (private, no key in it); it keeps the windows of scheduled studies. A second app on the same home opens the first | |
| `evolvekit app stop [--home DIR]` | stop the app of this home cleanly | 0 stopped, 1 not stopped within 10 s |
| `evolvekit app install-startup` | start `app --service` at logon: on Windows registers the task "evolvekit app" (untried on a real logon); elsewhere prints the launchd or systemd unit and its commands | 1 refused |
| `evolvekit app uninstall-startup` | undo it | 1 refused |
| `evolvekit app --service --clock ISO --clock-speed N` | a rehearsal clock for campaigns (speed 1 to 3600): windows follow it, runs keep real time; ends with `app stop` | 2 a bad clock or speed |
| `evolvekit skill list` | the skills that ship with evolvekit | |
| `evolvekit skill install [--dir DIR] [--force]` | write the skills into a project (`.agents/skills`, with a pointer for a tool that reads only its own skills folder) | |

Exit codes: 0 success; 1 a problem the message names; 2 a configuration or validation error, and `study check` with problems; 4 a timeout. `harness check` and `doctor` have their own, in the table. A command that runs a study exits 3 when another run holds the run lock.

## The verdict document

`study verdict --json` prints it; `study wait --json` and `study report --json` print the same document.

| Key | Holds |
|---|---|
| `schema` | 2 (1 before the verdict read a chance of a gain); bumped when a key changes meaning |
| `study`, `run` | the study's slug and the run's id |
| `phase` | `queued`, `starting`, `search`, `check`, `done`, `stopped` or `failed` |
| `decision` | the answer, one of the values below |
| `reason` | with `skipped` and `none`: the sentence the run recorded |
| `not_run` | `true` with `skipped` when the search stopped before its first round ("The search did not run: there was not enough time left for its first round."): nothing was searched or compared, so say that, never that nothing better was found; the app's *Continue* gives the search its time on the same run, or `study start` makes a new run |
| `line` | the one sentence the app shows as the verdict |
| `advice` | the one sentence after it, what to do |
| `measure` | the deciding measure: its label, unit and direction |
| `held_back` | `cases`, `runs_per_case`: how many held-back cases, and the runs per case |
| `mean_pct`, `ci95_pct`, `range90_pct`, `worst_pct` | the paired change in percent of the starting point, its 95 % range (for engineers), its 90 % range (the range the page and the report show, named "90 % range"; `null` for a check written before A1), and the 5 % bound the rule reads, the 90 % range's low end (at least this on average over the held-back cases, with a 95 % chance): not the worst that can happen; quote the 90 % range, not `ci95_pct`; with several goals, those of the level the answer is read on |
| `chance`, `chance_words` | how likely the gain is real, and in words |
| `levels` | with several goals: one entry per goal (with its own `chance`), `deciding: true` on the one that decided, `read_on: true` on the one the answer is read on |
| `numbers_from` | with several goals: `level`, `kpi`, `unit`, `deciding`: which level the figures above are; of a pick's check `measure` (its place among `measures`), `kpi`, `role`, `allowed`, `unit` (`percent` or `absolute`): the measure the answer is read on, whose figures (in percent only when it is compared in percent) and held-back rows these are, and `chance` is the smallest of the judged measures' chances; a side of the app's `GET /api/compare` whose answer is a pick has the same `chance_words`, `numbers_from` and `failed_more` in its `final`: quote `chance_words`, never a level or a rounding of your own |
| `measures` | only on the check of a pick: per measure of its goal `kpi`, `label`, `unit`, `direction`, `role` (`must_gain`, `may_lose`, `report`), `allowed`, `allowed_pct`, `mean_pct`, `ci95_pct`, `range90_pct`, `worst_pct`, `chance` (that it gains, or loses no more than allowed), `chance_words`, `gain_chance`, `judged`, `read_on`, `compared_in`, `difference` |
| `limited_by` | `"cases"` when only more held-back cases could firm the answer up: the check added no runs, and more runs will not help; hold back more cases |
| `converged` | only when the search ended early because it settled (no round gained beyond the noise for several rounds in a row; in a study that trades measures, no round added to the trade-off beyond it): `rounds`, `planned`, `saved_s` (the search seconds it left), `spent` (whether the final check spent them on more runs per held-back case), `line` (where that time went); a fact about the search, never about the result |
| `against_defaults` | only on a warm-started study whose final check answered: the same held-back runs (the new settings on use, else the starting point) against those of the latest study that started from the harness defaults, on the same case content and the same runs, read once by the same rule: `measured`, `decision`, `chance`, `range90_pct`, `mean_pct`, `line`, `side`, `note`, `from` (`study`, `name`, `run`, `cases`, `seeds`); or `measured: false` with `why` and the line "Against the harness defaults: not measured (…)". Information about the same runs, never another answer: quote the verdict's `line`, not this one, for what to do; it says use for no true difference in about 6 % (15 % after a main use), and it is not measured when the defaults study chose this study's starting point on the same held-back cases (such a line would say use in about 92 %), or when the root of its warm-start chain started from the defaults and held back any of the same cases (a later defaults study carries the case effects it chose on: up to about 77 %) |
| `learned_from` | `cases`, `pct`: the training cases and their gain, labelled as such |
| `rule` | the fixed rule in words; of a pick's check, its own at the level its comparison was declared with; not on a study that trades measures before a point of it is checked |
| `by_case` | one row per held-back case, with `name`, `start`, `best`, `change_pct`, `outcome` |
| `changed` | the settings and data changes of the best combination: from, to |
| `candidates` | only on a `study bakeoff` run: one entry per branch in the order given (`ref`, `commit`, `decision`, `line`, and with an answer `mean_pct`, `ci95_pct`, `range90_pct`, `worst_pct`, `chance`, or `same: true` and no figures when every run of the branch gave exactly today's result; `by_case`, the branch's held-back rows as in `by_case` above); the run's own `line` names the chosen branch as one of N, or says none is shown to beat the starting point, or -- when no run of any branch differed -- says so; a branch at the starting commit says it is today's code |
| `files` | the exports that exist in `runs/<id>/downloads/` |
| `tradeoff` | only on a study that trades measures: its trade-off document, `runs/<id>/tradeoff.json`, also of a run that was stopped (`null` while there is none); until a pick of the run is checked `decision` is `skipped` once it is done, `line` "No point of the trade-off has been checked." (or why the search's own pick was refused), `advice` says to pick a point (`study pick`) when one can be, `measure` is the first of its measures, and there are no exports: say that, and name no point of it as the one to take. Once a pick is checked the document is its standing pick's check (`line` "Use: …", "Keep: …" or "Worse: …") |
| `picks` | only on a study that trades measures: `allowed` (3), `used` (the study's picks that count: `n`, `ordinal`, `run`, `id`, `by`, `decision`, `line`, `roles`, `comparison`, `seeds`, `reads`, `at`), `left`; `null` when `picks.json` cannot be read. Say a pick by its `ordinal` (its place among the picks that count, "pick 1 of 3"); `n` is its number in `picks.json` and its folder `confirm/pick-<n>`, a key |
| `pick` | only on a study that trades measures: the `n` of the run's standing pick, whose check the document is (say it by its `ordinal` in `picks.used`); `null` without one |
| `started_at`, `finished_at`, `elapsed_s` | when and how long |
| `rounds`, `combinations` | how much the search tried |
| `planned` | `rounds`, `combinations`: what the plan said the search would try (not on a bake-off) |
| `how_it_ran` | only when fewer rounds ran than planned (or all of them, but some combinations repeated one already tried): the sentence that says how much of the plan ran, and why |
| `why_keep` | only on a `keep` whose held-back cases all moved the goal's way while the range still allows a loss: one sentence that says why it is still keep ("Every held-back case was lower (3.1 % and 8.2 %), but with only 2 cases the range is too wide to rule out a loss: hold back more cases for a firmer answer.") |
| `spent` | only on a run with AI help: what its AI spent, `usd`, `cap_usd` and `line` ("AI: $0.87 of $1.00"), or `requests` and `line` for a provider that counts requests |

The `decision` values:

| Value | Means |
|---|---|
| `use` | the new settings (or the change to the code) pass the rule: use them |
| `keep` | the final check did not show a gain: keep today's settings (or code); also when the change failed more runs than today's did (its `line` says "it failed N runs the starting point finished"); with no figures and a `line` that starts "No difference in any run" when every run gave exactly today's result, so the study may not exercise the change |
| `worse` | the best combination is worse than the starting point: a chance of a gain of 5 % or less (of a pick, a judged measure's chance of 5 % or less divided by the number of judged measures) |
| `none` | nothing beat the starting point, so it stayed the best |
| `single` | only one held-back case, too few to decide |
| `pending` | no final check yet |
| `stopped` | the final check was stopped |
| `skipped` | the final check was skipped (such as no held-back cases, a search that did not run: `not_run`, or a study that trades measures no point of which is checked yet: `tradeoff`); see `reason` |

`line` and `advice` are the only sentences an agent repeats. `how_it_ran`, when there is one, claims nothing:
pass it on when the plan's rounds did not all run. `why_keep` claims no gain either: it says why there is none, and
goes right after `line` when there is one. `spent`'s `line` claims nothing either: it may be quoted beside them.

## The trade-off document

A study that trades measures says so in its `study.yaml`, with two or three entries under `goal.measures` in place of `goal.levels`: each `kpi` (an entry of `kpis`), `direction` (`lower` or `higher`, no default) and, for a limit, `at_worst` (`"10 %"` of the starting point's value or a number in the measure's units: the most a combination may lose on it). Write it only when the engineer names measures that pull against each other and wants the whole trade-off; it ends with a curve, and a point of it is checked on the held-back cases only once it is picked (at most three picks a study). It goes with no code study, no schedule and no run per kind of case. `pick` says who picks the first point to check: `wait` (a person, the default), `bend` (the search, at the bend of its curve). Goals in order of two levels or more (`goal.levels`) are searched as a trade-off of their levels and their first point in that order is checked by itself (`pick: levels`, decided when the study runs), unless the study changes code, has a schedule, runs per kind of case, holds back fewer than two cases or a level's measure moves with its data changes; such a study is checked as before. A pick of goals in order needs the chance a pick needs, not 95 %: which level decides is settled from the search, and a level above it may lose up to its tolerance. When the search's own pick cannot be checked the run ends done, with the sentence why in `final.skipped`.

A study that trades measures writes it as `runs/<id>/tradeoff.json` when its search ends, also when it was stopped, with notes that say no point was checked, how the search ended and how many combinations broke a limit; `study rerank --json` prints it for any goal. It is no verdict: no point of it was checked on the held-back cases.

| Key | Holds |
|---|---|
| `schema`, `study` | 1, and the study's slug |
| `goal` | `measures` (`kpi`, `says`, `direction`, `unit`, `compared`: `log` or `absolute`, `at_worst`), with `levels` or `balance` when the goal has them |
| `start` | `id`, `values` of the starting point |
| `points` | one per combination that was run: `id`, `settings`, `round`, `values`, `gain_pct` (against the starting point, positive in the goal's direction), `noise_pct`, `full_data`, `on_curve`, `beaten_by`, `broke` (the limit it breaks, in words), `rank` |
| `suggested` | points of the curve worth a look: `id`, `why` |
| `picks` | `allowed`, `used` (the study's picks: `n`, `run`, `id`, `roles`, `decision`, `comparison`), `left`; `null` when they cannot be read |
| `notes` | what a reader must know, in sentences; quote them as they are |

A re-rank reorders what the search found under its own goal; a combination that only reached the quick look cannot be on the curve. Under a goal file the file's own `at_worst` decides what may be given up.

A pick is checked against the starting point on the held-back cases by the same rule as a final check, but a *use* needs more: the level its own comparison was declared with, which the verdict's `rule` says. Never quote a level of your own. Picks are counted per study and by its held-back cases, for ever, across all its runs and goals, also of a deleted run; a copy of the study folder, or another computer, counts its own. The first pick's measures are the ones every later pick may judge, and only the first may be under a goal file (`--goal`). The same point with other roles is another pick, read on its stored runs where they were made on the same held-back cases, as they are now, and hold every measure it judges. A `picks.json` that cannot be read refuses every pick. Six held-back cases are advised for a study that trades measures: with four, a pick finds a real gain far less often, and with two or three rarely. The 10 % bound on a false *use* was measured for two ways of choosing: among the points the search tried without the held-back results, and by the chances the earlier checks stored (also a checked point again with other roles). It is not claimed for a point built from earlier checks' held-back results, nor for any choice made from the held-back cases' own numbers, case by case. How the level is set and what it costs: evolvekit's `docs/reference.md`, "The level of a pick".

The status document of a study that trades measures has the curve while it runs, `progress.tradeoff`: `available` (`false` with a `why` for any other study), `measures`, `curve` (how many combinations), `ids`, `best` (per measure `id`, `gain` in its `unit`, `gain_pct`) and `series` (per round `generation`, `curve`, `changed`, `best_gain_pct`), and `picks` (`allowed`, `used`: `n`, `id`, `decision`, `comparison`) once the study's `picks.json` lists one (`null` when it cannot be read): every pick in it, also those that spent none of the held-back cases the study holds now, so the picks left are the verdict's `picks.left`, never `allowed` minus this list. Its scores are all under one fixed balance, for the order of a list only: they say nothing of which combination to take, and `improvement.pct` is `null`. While `errors` says that the scores are not shown for now, ask again. In `study status --json` of such a study `goal` has `tradeoff: true` (`says` names all the measures, `first` the first, and `direction` is the first one's alone: never say it with the others), `best.pct` is `null` and `best.line` says what is on the trade-off so far; it has `picks` (as the verdict's) and `can_pick` (whether a point of the run can be picked now), `can_check` is true only while a pick of the run is not finished (then it is finished first: no resume, no continuation), and `sentence` says "Finished: pick a point to check it on the held-back cases." while one can be and none is checked, "Checking pick 1 of 3 on the held-back cases." while one is checked. A finished card has `picks_left` and, once a pick is checked, `pick`. Its `run_started` event has the `measures` with their words; its other events carry no score.

## Rules

1. Report only the verdict's line and its advice, word for word, and add no sentence that claims more. The gain on the training cases is named only as "on the cases it learned from" (`learned_from`), and only when asked.
2. Until the verdict exists, write no "better", "improved", "faster" or "cheaper", and no percentage.
3. The plan before the start: `study compile`'s line is shown before `study start`. A request complete as first sent then starts without a further question, one completed by the engineer's answers waits for a yes after the plan line, and a thin plan never starts.
4. Measures come from the harness by name (`{from: harness}`) or from its templates; never SQL in a study.
5. Never edit `evk_harness.py`: it is evolvekit's SDK, copied in by `harness new`; fix a failing check in `runner.py` or `harness.yaml`.
6. The comparability trap: a data change that alters what the application sees (costs, weights) alters every measure computed from it. Such measures are `changes_with_levers: true`, and a data study is judged by a measure of the untouched request.
7. Every value in range is valid: the search tries anything in a setting's range. Keep ranges that cannot break by construction; otherwise add a `{says, expr}` constraint; otherwise an SQL constraint.
8. Nothing is pushed and no pull request is opened without the engineer's yes: `study pr` without `--yes` first, its lines shown as they are.
9. No pick is checked without the engineer's yes: `study pick SLUG ID --show` first, its lines shown as they are. A pick spends one of the study's three and cannot be undone, and no point of a trade-off is named as the one to take before its pick says use.
