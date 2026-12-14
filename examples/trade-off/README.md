# A trade-off study

A harness for a made-up planner of a day's deliveries (`kit/planner.py`, part
of the harness: there is nothing to install). More vehicles finish the day
sooner and cost more; fuller trips save kilometres and let people wait. No
settings are ahead on everything, so a study on it has no one answer: it ends
with a curve, the combinations no other one beats on every measure. Every
number in it is invented. One run takes milliseconds, plus the start of Python.

**The application** is any Python, for example the one that runs evolvekit.

**Cases** are days of deliveries: a JSON file with the orders, their place in
kilometres from the depot, their size and the minute they are ready.
`samples/` holds five, of 24 to 40 orders; `samples/make_samples.py` writes
them again.

**What may change:** `vehicles` (2 to 20), `batch` (how much one trip takes, 1
to 10), `detour` (how far an order may lie off its trip's direction, 0 to 1)
and `buffer_min` (how long a van is loaded, 0 to 30 minutes).

**Measures:** `deliveries_per_hour` (higher), `cost` (lower), `waiting_h` (the
hours orders wait beyond one hour each, lower) and `km`. The traffic differs a
little from run to run; the same run number has the same traffic whatever the
settings are, so one run per case repeats exactly.

## Run it

From the evolvekit folder:

```
python -m evolvekit study new Deliveries --harness examples/trade-off --template trade-off --app PATH_TO_PYTHON
python -m evolvekit study cases deliveries --add examples/trade-off/samples/monday-24.json examples/trade-off/samples/tuesday-28.json examples/trade-off/samples/wednesday-32.json examples/trade-off/samples/thursday-36.json examples/trade-off/samples/friday-40.json --hold-back 2
python -m evolvekit study check deliveries
python -m evolvekit study start deliveries --wait
```

The template says what is traded:

```yaml
kpis:
  deliveries_per_hour: {from: harness}
  cost: {from: harness}
  waiting_h: {from: harness}
goal:
  measures:
    - {kpi: deliveries_per_hour, direction: higher}
    - {kpi: cost, direction: lower}
```

The study has 0.1 hours in total, and so many short runs fit in that the search
may go on for up to six minutes. For a look in about ten seconds, set the plan
in the study's `study.yaml` before the start: `plan: {auto: false, children: 4,
generations: 4}` is four rounds of four combinations.

## What it ends with

`runs/<id>/tradeoff.json`, the trade-off document: every combination that was
run, with its settings, its value of every measure and its gain on each against
the starting point, and which are on the curve. `python -m evolvekit status
--run-dir <the run>` shows the same curve while the search goes
(`progress.tradeoff` with `--json`). The numbers are of the cases the search
learned from, and `suggested` names a few points worth a look: the best on each
measure, and the bend.

## Pick a point and check it

The run ends waiting for you: nothing on the curve has been checked on the
held-back cases yet, and the starting point's settings stay the ones to keep.
Pick a point by its `id` (ID below; the bend is a fair first look), see what its
check would judge, then check it:

```
python -m evolvekit study pick deliveries ID --show
python -m evolvekit study pick deliveries ID --wait
```

`--show` prints which pick it is ("pick 1 of 3") and each measure's role,
pre-filled from the search's numbers: at least one must improve, and any other may
worsen by up to an amount. `--gain` and `--may-lose cost=3%` change them before the check starts;
after that they are fixed. The check runs the point against the starting point
on the held-back cases, and `--wait` says its answer: *Use*, *Keep* or *Worse*,
at the level its own comparison was declared with. A study checks at most three
points, and a pick cannot be taken back.

With two held-back cases, as here, that level is the stricter one and a real
gain is rarely shown: the example is for seeing the way through, not for an
answer (a study that trades measures wants six held-back cases;
[the level of a pick](../../docs/reference.md#the-level-of-a-pick)). To let the
search pick its bend by itself when it ends, uncomment `pick: bend` in
`templates/trade-off.yaml` before `study new`, or write it into the study's
`study.yaml`.

## Three measures, and a limit on one

A third measure takes part when it is written into the goal, and `at_worst`
says how much of it may be given up against the starting point: a combination
that waits more than a fifth longer, by more than the noise, is out.

```yaml
goal:
  measures:
    - {kpi: deliveries_per_hour, direction: higher}
    - {kpi: cost, direction: lower}
    - {kpi: waiting_h, direction: lower, at_worst: "20 %"}
```

`waiting_h` may be 0, so it is not declared `positive` and its gains are
differences in hours, while the other two are percentages. Every key, and what
cannot go with `goal.measures`, is in
[docs/reference.md](../../docs/reference.md#a-trade-off-evaluatescoremeasures).
