"""The null simulation of a study's picks and the levels it sets (plan v2-1c, Task 5; design 9.4 and 9.5).

The simulation is `tests/picks_null.py`: every pick goes through the real `execute._extend_check`, judged by
the real `confirm._analyse` and `decision_of`, a pick under other roles through the real `read_again`.
Every rate asserted here was measured first (the build log, project 3, Task 5)."""

from __future__ import annotations

import json
import random
import shutil
import time
from pathlib import Path

import pytest
import yaml

import picks_null as sim
from _strength import full_only, reps
from evolvekit import confirm
from evolvekit.confirm import FEW_CASES, PICK_ALPHA, PICK_ALPHA_STRICT, pick_alpha
from evolvekit.harness import picks
from evolvekit.harness.picks import MIN_CASES, SECOND_READ
from evolvekit.harness.plan import CHECK_SEEDS
from picks_null import BLOCK, SETTINGS, Cell, Rule, rates
from test_picks import ran  # noqa: F401  (a fixture)
from test_picks import some_point


def _printed(capsys, what: str, rate: sim.Rate) -> None:
    with capsys.disabled():
        print(f"\n{what}: 'use' in {100 * rate.rate:.2f} % +- {100 * rate.se:.2f} of {rate.studies} null studies, "
              f"rate + 2 SE {100 * (rate.rate + 2 * rate.se):.2f} %")


# -- the simulation itself ----------------------------------------------------------------------


def test_one_pick_on_one_measure_at_95_percent_says_use_as_often_as_the_settled_final_check(capsys):
    """K = 1, one pick, level 95 %: `test_study_run._settled_null_rate` measured 8.3 to 9.1 % on this
    world (40 000 studies of the builder check: 8.78 and 8.83 %). 2000 studies here, seed 3."""
    found = rates([Cell("runs noisier than cases", 1)], Rule(0.05, (1,)), 2000, 3, choosers=("one pick",))
    rate = found[(Cell("runs noisier than cases", 1), "one pick")]
    _printed(capsys, "one pick, one measure, 95 %", rate)
    assert 0.083 - 2 * rate.se < rate.rate < 0.091 + 2 * rate.se
    assert rate.most_reads == 2 and rate.picks == 1, "never a third read, never a second pick"


def _a_pick_that_passes_elsewhere(seed: int = 5):
    """A world of two measures whose first pick must gain on measure 1, which truly gains nothing, while it
    gains about 20 % on measure 0 on every case: its stored chance there is far above any level."""
    cell, rule = Cell("runs noisier than cases", 2), Rule(PICK_ALPHA, (1,))
    rng = random.Random(seed)
    world = sim._World(rng, cell)
    first = world.combination(rng, 1, gains=[[0.2] * cell.cases, [0.0] * cell.cases])
    said = sim.check(world, first, 1, rule)
    assert said != "use" and sim.stored_chance(first, 0) > 1 - rule.alpha
    return world, first, rule, rng


def test_a_checked_combination_that_passes_on_another_measure_is_a_use_of_the_informed_chooser():
    """(a): the informed chooser picks it again with the other measure to gain, and that pick says "use";
    the search-only chooser never looks back."""
    world, first, rule, rng = _a_pick_that_passes_elsewhere()
    trace: list = []
    assert sim._branch(world, first, "informed without (b)", rule, random.Random(1), trace) == (1, first.reads, 2)
    assert trace == [("again", "informed without (b)", 2, "use")]
    assert first.again == {0: "use"}
    trace.clear()
    use, _reads, made = sim._branch(world, first, "search only", rule, random.Random(1), trace)
    assert [t[0] for t in trace] == ["check"] * (made - 1) and all(t[2] != 1 for t in trace)


def test_a_pick_under_other_roles_adds_no_read(monkeypatch):
    world, first, rule, _rng = _a_pick_that_passes_elsewhere()
    checks = []
    real = sim._extend_check
    monkeypatch.setattr(sim, "_extend_check", lambda *a, **kw: checks.append(kw["label"]) or real(*a, **kw))
    assert sim._branch(world, first, "informed with (b)", rule, random.Random(1), None)[0] == 1
    assert checks == [], "read again from its stored runs: nothing run, nothing read"
    assert first.reads <= 2


def test_the_numbers_do_not_depend_on_the_number_of_processes():
    cells, rule = [Cell("pure run noise", 2), Cell("cases noisier than runs", 3, cases=2)], Rule(PICK_ALPHA, SECOND_READ)
    one = rates(cells, rule, 48, 9, choosers=("search only", "informed", "extrapolating"), processes=1, block=12)
    four = rates(cells, rule, 48, 9, choosers=("search only", "informed", "extrapolating"), processes=4, block=12)
    assert one == four and len(one) == 2 * 5
    assert BLOCK == 250, "the blocks of seeds of every measured rate"


def test_the_extrapolated_combination_has_weights_within_one_and_the_highest_t():
    """(d): of the two checked combinations' observed per-case gains, the weights (each in [-1, 1], one of
    them +-1) of the highest t on the measure where it is highest: no weight on a fine grid does better."""
    rule = Rule(PICK_ALPHA, (1,))
    for seed in range(12):
        rng = random.Random(seed)
        cell = Cell(["runs noisier than cases", "cases noisier than runs", "no repeated runs"][seed % 3], 2 + seed % 2)
        world = sim._World(rng, cell)
        one, two = world.combination(rng, 0), world.combination(rng, 1 % cell.measures)
        sim.check(world, one, 1, rule)
        sim.check(world, two, 2, rule)
        j, w, t = sim.extrapolated(world, one, two)
        assert all(abs(x) <= 1 for x in w) and max(abs(x) for x in w) == pytest.approx(1.0)
        grid = [i / 20 for i in range(-20, 21)]
        for k in range(cell.measures):
            D = [[row["gain"] for row in sim._row(c.result, k)["per_case"]] for c in (one, two)]
            best = max(sim._t([a * D[0][i] + b * D[1][i] for i in range(cell.cases)])
                       for a in grid for b in grid if (a, b) != (0, 0))
            assert best <= t + 1e-9 * abs(t), (seed, k)
        assert 0 <= j < cell.measures


# -- the levels, as measured --------------------------------------------------------------------


@pytest.mark.stats
@pytest.mark.parametrize("setting, measures", [
    ("runs noisier than cases", 2), ("runs noisier than cases", 3), ("pure run noise", 3)])
def test_the_informed_chooser_says_use_in_under_10_percent_of_null_studies(setting, measures, capsys):
    """Three picks at `PICK_ALPHA`, the second read for `SECOND_READ`, four held-back cases, the informed
    chooser without (b): 600 studies, seed 3 (measured first; see the build log). K = 3 asserts
    rate < 10 % + 2 SE, K = 2 rate < 10 %; the slow test below holds the bound itself. The 600 run under
    EVOLVEKIT_TEST_STRENGTH=full; quickly 300 (K = 3's SE is of the count run; K = 2's rate, 6.1 % on
    10 000 studies of seed 1, sits 2.8 SE under 10 % at 300)."""
    cell = Cell(setting, measures)
    rate = rates([cell], Rule(PICK_ALPHA, SECOND_READ), reps(600, 300), 3, choosers=("informed without (b)",))[
        (cell, "informed without (b)")]
    _printed(capsys, f"informed without (b), {setting}, K = {measures}", rate)
    assert rate.most_reads <= 2 and rate.picks <= 3
    assert rate.rate < (0.10 + 2 * rate.se if measures == 3 else 0.10)


# -- gains that tie (statistician 1, C1) ---------------------------------------------------------


LATTICE_BEFORE = {"lattice -1, 0, +1": (29.77, 10.70, 3.66), "lattice 0 (60 %), -1, +1 (20 % each)": (11.53, 2.38, 0.48),
                  "lattice -2 to +2": (22.13, 4.72, 7.49)}
"""Three search-only picks' false "use" in % on 2, 3 and 4 held-back cases, exactly, before gains that tie were
read by their signs (statistician 1). After round 1's tie rule only -2 to +2 on four cases kept one: 6.57 %,
from near-ties (2, 2, 1, 1 and 2, 1, 1, 1 in any order, and 2, 2, 2, 1), which J1 of statistician 2 reads by
their signs too. Now every one is 0: on six cases or fewer the signs cannot show 99 % (the build log, project 3,
statisticians 1 and 2)."""


@pytest.mark.parametrize("setting", list(sim.LATTICES))
def test_picks_of_gains_that_tie_say_a_false_use_in_under_10_percent_exactly(setting, capsys):
    """Every pattern of the must-gain measure's per-case steps, through the real check, at the level a pick on
    those held-back cases is read at: a pick never reads certainty from cases that moved alike."""
    for m in sim.LATTICE_CASES:
        one, three = sim.lattice_exact(Cell(setting, 2, cases=m), pick_alpha(2, m))
        with capsys.disabled():
            print(f"\n{setting}, m = {m}: one pick {100 * one:.2f} %, three search-only picks {100 * three:.2f} %")
        assert three == 0.0 and LATTICE_BEFORE[setting][m - 2] > 0


def test_both_choosers_run_in_a_lattice_world():
    """The informed chooser reads a checked pick again under other roles (`again`), whose chance must be the
    stored one: with gains that tie too. 40 studies, seed 4; and nothing is drawn for a run."""
    cell = Cell("lattice -1, 0, +1", 2, cases=4)
    found = rates([cell], Rule(PICK_ALPHA, SECOND_READ), 40, 4, choosers=("search only", "informed"), block=20)
    assert {chooser for _cell, chooser in found} >= {"search only", "informed with (b)", "informed without (b)"}
    assert all(rate.rate == 0.0 for rate in found.values()), "no pattern on four cases passes at 99 %"
    world = sim._World(random.Random(1), cell)
    assert world.start == world.runs(random.Random(2)) and {x for c in world.start for i in c for x in i} == {0.0}


def test_a_world_of_whole_counts_from_unequal_starts_is_read_by_its_signs():
    """J1 (b): whole counts of 3 to 8 a case, compared in percent: one step on every case is no tie in percent,
    yet the values are whole, so the signs decide. 40 studies, seed 4."""
    cell = Cell("counts 3 to 8, -2 to +2", 3, cases=4)
    world = sim._World(random.Random(1), cell)
    assert all(3 <= n <= 8 for row in world.counts for n in row)
    runs = sim._runs_of(world, world.combination(random.Random(2), 0), ["a", "b", "c", "d"], [CHECK_SEEDS[0]])
    assert all(float(v).is_integer() and v > 0 for run in runs for v in run["kpis"].values())
    found = rates([cell], Rule(PICK_ALPHA, SECOND_READ), 40, 4, choosers=("search only", "informed"), block=20)
    assert all(rate.rate == 0.0 for rate in found.values())


def _declared_on(ran, home: Path, cases: int) -> float:  # noqa: F811
    """The level `declare` writes for a pick of two measures on `cases` held-back cases of other content."""
    shutil.copytree(ran, home)
    root = home / "studies" / "toy-depot"
    pinned = root / "runs" / "r1" / "study.yaml"  # the run's own copy of the study says which cases are held back
    run = yaml.safe_load(pinned.read_text(encoding="utf-8"))
    test = list(run["cases"]["test"])
    for n in range(len(test) + 2, cases + 2):  # s5, ...: of other content than s2 to s4
        items = json.loads((root / "cases" / "s2.json").read_text(encoding="utf-8"))["items"]
        (root / "cases" / f"s{n}.json").write_text(json.dumps({"items": [{**i, "value": i["value"] + n} for i in items]}),
                                                   encoding="utf-8")
        test.append(f"cases/s{n}.json")
    pinned.write_text(yaml.safe_dump({**run, "cases": {**run["cases"], "test": test[:cases]}}), encoding="utf-8")
    with picks.study_lock(root):
        entry = picks.declare(root, root / "runs" / "r1", picks.plan_pick(root, "r1", some_point(root)), by="person")
    assert len(entry["cases"]) == cases
    return entry["level"]


def test_a_pick_is_declared_at_one_minus_the_level_of_its_family_and_cases(ran, tmp_path):  # noqa: F811
    """The level `declare` writes is 1 - `pick_alpha(family size, held-back cases)` of the measured constants:
    two measures on four held-back cases at the normal level, on three at the strict one (`FEW_CASES` 4).
    A `declare` that always wrote one of the two constants fails one of the two."""
    assert _declared_on(ran, tmp_path / "four", 4) == 1 - pick_alpha(2, 4) == 1 - PICK_ALPHA
    assert _declared_on(ran, tmp_path / "three", 3) == 1 - pick_alpha(2, 3) == 1 - PICK_ALPHA_STRICT
    assert PICK_ALPHA_STRICT < PICK_ALPHA and FEW_CASES == 4
    assert pick_alpha(4, 4) == pick_alpha(2, 2) == PICK_ALPHA_STRICT
    assert confirm.PICKS_ALLOWED == 3 and MIN_CASES in (2, 3)


def test_the_stream_of_a_cell_is_pinned():
    """M3 of Task 5's review: every measured table's numbers depend on this string. A changed field of `Cell`
    (added, renamed, reordered, another default) changes them all, and fails here first."""
    assert sim.stream(1, Cell("runs noisier than cases", 3), 0) == (
        "1/Cell(setting='runs noisier than cases', measures=3, cases=4, first=3, most=12, gain=0.0)/0")
    assert sim.stream(2, Cell("cases noisier than runs", 4, cases=2), 15) == (
        "2/Cell(setting='cases noisier than runs', measures=4, cases=2, first=3, most=12, gain=0.0)/15")


# -- the binding cells (slow) -------------------------------------------------------------------


def binding() -> dict[float, list[Cell]]:
    """The cells that bind the levels, by the alpha they are read at (Task 5, Decisions 36, 37, 42): two and
    three measures on four held-back cases at `PICK_ALPHA`; three held-back cases at `PICK_ALPHA` when
    `FEW_CASES` is 3, else three measures 2 to 4 at the strict level; four measures on four held-back cases
    and, when picks are allowed on two, 2 to 4 measures on two at `PICK_ALPHA_STRICT`."""
    found: dict[float, list[Cell]] = {}
    wanted = [(K, 4) for K in (2, 3, 4)] + [(K, 3) for K in ((2, 3) if FEW_CASES == 3 else (2, 3, 4))]
    wanted += [(K, 2) for K in (2, 3, 4)] if MIN_CASES == 2 else []
    for K, m in wanted:
        for setting in SETTINGS:
            found.setdefault(pick_alpha(K, m), []).append(Cell(setting, K, cases=m))
    return found


@pytest.mark.slow
@pytest.mark.stats
@full_only
def test_every_binding_cell_says_use_in_under_10_percent_of_null_studies_two_standard_errors_clear(capsys):
    """Rate + 2 SE < 10 % in every binding cell, search-only and informed choosers (the higher of with and
    without (b)), 4000 studies, seed 2 (fixed beforehand), on four processes. A cell that misses it on 4000
    may miss by chance: it is run on 20 000 studies (seed 2) and that rate decides.

    Full strength only (EVOLVEKIT_TEST_STRENGTH=full; about 30 min): the worst cells read about 8.8 %, so
    "two standard errors clear" needs well over 2000 studies a cell, and fewer would only send more cells
    to the 20 000. The quick gate's guard is the informed-chooser test above."""
    began, missed, decided = time.time(), [], {}
    for alpha, cells in binding().items():
        rule = Rule(alpha, SECOND_READ)
        found = rates(cells, rule, 4000, 2, choosers=("search only", "informed"), processes=4)
        for (cell, chooser), rate in found.items():
            if chooser not in ("search only", "informed"):
                continue
            if rate.rate + 2 * rate.se >= 0.10:
                rate = rates([cell], rule, 20_000, 2, choosers=(chooser,), processes=4)[(cell, chooser)]
            decided[(alpha, cell, chooser)] = rate
            if rate.rate + 2 * rate.se >= 0.10:
                missed.append((alpha, cell, chooser, rate))
    with capsys.disabled():
        for (alpha, cell, chooser), rate in decided.items():
            print(f"\n{100 * (1 - alpha):.4g} % {cell.setting}, K = {cell.measures}, m = {cell.cases}, {chooser}: "
                  f"{rate.text()} % of {rate.studies}", end="")
        print(f"\nevery binding cell: {time.time() - began:.0f} s")
    assert not missed
    assert all(rate.most_reads <= 2 and rate.picks <= 3 for rate in decided.values())


def test_the_binding_cells_are_the_plans():
    cells = binding()
    assert sim.binding_cells() == cells, "`picks_null.py --across-runs` measures these cells"
    assert sum(map(len, cells.values())) == 4 * (3 + (2 if FEW_CASES == 3 else 3) + (3 if MIN_CASES == 2 else 0))
    assert set(cells) <= {PICK_ALPHA, PICK_ALPHA_STRICT}
    if PICK_ALPHA != PICK_ALPHA_STRICT:
        assert {(c.measures, c.cases) for c in cells[PICK_ALPHA]} == {(2, 4), (3, 4), *(((2, 3), (3, 3)) if FEW_CASES == 3 else ())}
