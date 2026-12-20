# The search-quality benchmark

Is evolvekit's search any good? This benchmark runs it, plain random search and [Optuna](https://optuna.org) on made-up settings studies whose best answer is known, gives each the same number of application runs, and scores what each ends on by what it is really worth, not by what the search says.

```
pip install -e ".[dev]"                        # Optuna is in the dev extra
python -m benchmarks.search_quality            # every problem, 50 studies each, three budgets: about 25 minutes on 6 cores
python -m benchmarks.search_quality --seeds 5 --problem far --budget short
python -m benchmarks.search_quality --summarise   # the tables again, from results/records.jsonl
```

It calls no model and needs no network or key: a settings study without AI help searches with the model-free operators only. The tables go to `results/summary.md`, every method's answer in every study to `results/records.jsonl`; both are kept in the repository, and a test checks that the first is what the second says.

## What a study is

A problem (`problems.py`) is a box of settings (whole numbers, fractions, switches, choices), today's values, and a formula for how many percent worse than the best possible each combination is. A study on it has 5 cases to learn from and 3 held back, one run per case, and noise in every run. Each case prefers slightly other values than the average case, so a search can fit the cases it learns from.

| Problem | What it is | Most there is to gain |
|---|---|---|
| `far` | six settings, today's values far from the best, a smooth bowl | 5.96 % |
| `ridge` | the same six, working together: a narrow valley, and a switch that moves another setting's best | 2.18 % |
| `mature` | twelve settings somebody has tuned: most other values harmful, noise as large as the gain | 1.38 % |
| `nothing` | the same solver with nothing left to gain: any claimed gain is false | 0 % |
| `many` | twenty settings of which four matter | 3.43 % |

evolvekit's search is the engine's own (`study.py`): a real study folder, the app's automatic plan for the hours, the compiled run, `Driver` with the study's round hook, and the final check on the held-back cases. Only the application is replaced: its runs are answered in the benchmark's process, and the clock is the benchmark's (a run counts as its time limit). The file's docstring lists what is replaced.

Per study there are two arms. **shipped**: evolvekit as a study runs it, early stop included; the other two get the runs that search used. **full**: evolvekit without the early stop, for the plan's whole search time; the other two get those runs.

## What is measured

- **Short of the best**: percentage points between the true gain of the combination a method ends on and the most there is to gain. Lower is better; 0 is the known best.
- **Claimed**: what the search says its combination gains (its score against today's on the cases it learned from). **Overstated**: the claim is above 1.5 times the truth and more than 0.1 points above it.
- For evolvekit, what its **final check** answered (`use`, `keep`, `worse`) against what was true.

Every range is a 95 % bootstrap interval over the studies (`summary.py`). Methods are compared on the same studies: the same problem, seed and budget, so the same cases.

## What it does not cover

- A point picked by a person, and the second and third picks of a trade-off (the two-goal side below checks only the search's own first pick, the bend).
- AI help (`rewrite`): it needs a real model, and so money.
- The screen (six or more cases to learn from and a time limit of 10 s or more) and several runs per case.
- Failing runs, guardrails and constraints: every combination here runs and is allowed.
- Optuna beyond its default sampler (TPE).

## Two goals

```
python -m benchmarks.search_quality.tradeoff              # both problems, 50 studies each, three budgets: about 2 minutes on 6 cores
python -m benchmarks.search_quality.tradeoff --summarise  # the tables again, from results/tradeoff/records.jsonl
```

`tradeoff.py` is the same benchmark for a study with two measures, where there is no best combination, only a best curve: the combinations no other beats on both measures at once. A problem has a formula per measure, so that curve is known. Two problems: `trade` (today's values are poor on both measures: first a gain on both, then a real trade) and `tuned` (today's values are the best for the cost, so nothing beats them on both).

A method hands in its curve. Its mark is the **share of the best trade-off**: the area its curve covers by its true gains, as a share of the area the best possible curve covers. Also counted: the points it says beat today's values on both measures, and how many of those truly do not.

The methods: evolvekit as a study of two measures runs it (its curve is the run's `tradeoff.json`), the same as its search was before 2026-12-20 (`evolvekit-today`: one mix of the two measures for a whole round, a model step that ranks by the round's score) and before 2026-12-14 (`evolvekit-before`: that, and no spread at the start, the one-goal operator shares), random search, and Optuna with two objectives under two samplers (NSGA-II, which it uses for several objectives when none is named, and its multi-objective TPE). All get the application runs evolvekit's search used.

evolvekit then goes on to its answer, as a study whose `pick` is `bend` does: the search picks the bend of its curve with the roles the app fills in, and the engine's final check reads it on the held-back cases. A pick is **right** when its roles hold for its true gains (each measure that must gain truly gains, each that may lose truly loses no more than it may); "use" is then the right answer. Counted per budget: of the right picks, the share that end in "use"; of the "use" answers, how many were wrong; and what the check measured against the truth, beside what the search claimed. `evolvekit-today` goes on to its pick too; the other methods stop at their curve. `results/tradeoff/variants.jsonl` keeps what the two variants of the 2026-12-20 round and both together scored (the table is `variants.md`); the switches that ran them are gone, so it is kept, not rerun.
