"""The search-quality benchmark (`benchmarks/search_quality`): its problems know their best answer, every method
gets the same runs, a study is the engine's own, and the tables in the report are the tables of the kept records."""

from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.search_quality import baselines, run, summary  # noqa: E402
from benchmarks.search_quality.problems import PROBLEMS, World, unit  # noqa: E402
from benchmarks.search_quality.study import plan_of, run_study  # noqa: E402
from evolvekit.harness.compile import OPERATORS  # noqa: E402

RESULTS = ROOT / "benchmarks" / "search_quality" / "results"


# -- the problems -----------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(PROBLEMS))
def test_a_problem_knows_its_best_answer(name):
    problem = PROBLEMS[name]
    assert problem.loss_of(problem.best) == pytest.approx(0.0, abs=1e-9)
    assert problem.true_gain(problem.defaults()) == pytest.approx(0.0, abs=1e-12)
    for setting, value in problem.best.items():  # the best is a combination the box allows
        spec = problem.settings[setting]
        if spec["type"] in ("int", "float"):
            assert spec["low"] <= value <= spec["high"]
            assert spec["type"] != "int" or isinstance(value, int)
        elif spec["type"] == "choice":
            assert value in spec["choices"]
    rng = random.Random(7)
    drawn = [baselines.draw(problem, rng) for _ in range(400)]
    assert all(problem.true_gain(settings) <= problem.best_gain + 1e-9 for settings in drawn)
    assert all(0.0 <= unit(problem.settings[k], v) <= 1.0 for settings in drawn for k, v in settings.items())


def test_the_problems_are_the_kinds_the_report_names():
    assert PROBLEMS["nothing"].best_gain == pytest.approx(0.0, abs=1e-12)  # today's values are the best
    assert PROBLEMS["nothing"].best == PROBLEMS["nothing"].defaults()
    assert 1.0 < PROBLEMS["mature"].best_gain < 2.0 < PROBLEMS["far"].best_gain
    assert len(PROBLEMS["many"].settings) == 20
    kinds = {spec["type"] for problem in PROBLEMS.values() for spec in problem.settings.values()}
    assert kinds == {"int", "float", "bool", "choice"}


def test_a_world_is_its_seed_and_a_run_asked_again_is_another_run():
    problem = PROBLEMS["far"]
    one, same, other = World(problem, 3), World(problem, 3), World(problem, 4)
    assert one.size == same.size and one.leans == same.leans and one.size != other.size
    assert len(one.training) == problem.training and len(one.test) == problem.held_back
    assert not set(one.training) & set(one.test)
    today = problem.defaults()
    first, again = one.run(today, "case-01", 0), one.run(today, "case-01", 0)
    assert first != again and first == same.run(today, "case-01", 0)
    assert one.runs == {"search": 2}
    # A case leans nowhere at today's values, so today's cost is the case's size; and over many cases the leans
    # cancel, so what a combination gains on unseen cases is the problem's formula alone.
    assert one.expected(today, "case-01") == pytest.approx(one.size["case-01"] * (1 + problem.loss_of(today) / 100))
    gains = []
    for seed in range(300):
        world = World(problem, seed)
        gains.append(world.gain_on(problem.best, world.cases))
    assert sum(gains) / len(gains) == pytest.approx(problem.best_gain, abs=0.1)


# -- the other searches -----------------------------------------------------------


def test_random_search_tries_todays_values_first_and_uses_exactly_its_runs():
    problem = PROBLEMS["far"]
    world = World(problem, 5)
    answer = baselines.random_search(world, 12)
    assert world.runs == {"search": 12 * problem.training} and answer["combinations"] == 12
    assert answer == baselines.random_search(World(problem, 5), 12)
    assert answer["moved"] and answer["claimed"] > 0 and problem.true_gain(answer["settings"]) > 0
    alone = baselines.random_search(World(problem, 5), 1)
    assert alone == {"settings": problem.defaults(), "moved": False, "claimed": 0.0, "combinations": 1}


def test_optuna_gets_the_same_runs_and_is_the_same_for_a_seed():
    pytest.importorskip("optuna")
    problem = PROBLEMS["ridge"]
    world = World(problem, 2)
    answer = baselines.optuna_search(world, 15)
    assert world.runs == {"search": 15 * problem.training} and answer["combinations"] == 15
    assert answer == baselines.optuna_search(World(problem, 2), 15)
    for name, value in answer["settings"].items():
        spec = problem.settings[name]
        assert spec["type"] not in ("int", "float") or spec["low"] <= value <= spec["high"]


# -- evolvekit's own search ---------------------------------------------------------


@pytest.mark.slow
def test_a_study_of_the_benchmark_is_a_study_as_the_app_compiles_it(tmp_path):
    problem = PROBLEMS["far"]
    plan = plan_of(problem, run.BUDGETS["short"])
    assert not plan.blocked and not plan.screening and "rounds" not in plan.adjusted  # automatic: it may end early
    world = World(problem, 1)
    answer = run_study(world, run.BUDGETS["short"], tmp_path / "study")
    run_dir = tmp_path / "study" / "runs" / "bench"
    compiled = yaml.safe_load((run_dir / "evolvekit.yaml").read_text(encoding="utf-8"))
    assert compiled["search"]["operators"] == OPERATORS and "models" not in compiled  # the shipped mix, no model
    assert compiled["search"]["seed"] == 1 and set(compiled["problem"]["parameters"]) == set(problem.settings)
    assert len(compiled["evaluate"]["stages"][-1]["instances"]) == problem.training
    # Its runs are counted where the application is asked: the search's within its time, the check's apart.
    assert answer["runs"] == world.runs["search"] and answer["check_runs"] == world.runs["check"]
    assert answer["runs"] * plan.run_s <= plan.search_s
    assert answer["runs"] >= (answer["combinations"] - 2) * problem.training  # a duplicate is refused, not run
    assert answer["moved"] and answer["decision"] in ("use", "keep", "worse")
    assert answer["check_runs"] % (2 * problem.held_back) == 0  # the pick and today's, on every held-back case
    assert problem.true_gain(answer["settings"]) > 2.0 and answer["claimed"] > 2.0
    assert answer["checked"] == pytest.approx(world.gain_on(answer["settings"], world.test), abs=1.0)
    # The same study again is the same study.
    again = run_study(World(problem, 1), run.BUDGETS["short"], tmp_path / "again")
    assert again == answer


@pytest.mark.slow
def test_one_study_gives_every_method_the_runs_evolvekit_used():
    pytest.importorskip("optuna")
    records = run.one_study("nothing", 2, "short")
    assert [(r["arm"], r["method"]) for r in records] == [(arm, method) for arm in run.ARMS for method in run.METHODS]
    training = PROBLEMS["nothing"].training
    for arm in run.ARMS:
        ours, *others = [r for r in records if r["arm"] == arm]
        for other in others:
            assert ours["runs"] - training < other["runs"] <= ours["runs"]
    for record in records:
        assert record["regret"] == pytest.approx(-record["true"]) and record["true"] <= 0.0  # nothing to gain
        assert record["moved"] or (record["claimed"] == 0.0 and record["true"] == 0.0)
    shipped, full = (r for r in records if r["method"] == "evolvekit")
    assert full["decision"] is None and full["rounds"] >= shipped["rounds"]


# -- the tables -----------------------------------------------------------------


def _record(method, seed, true, claimed, **more):
    return {"problem": "p", "seed": seed, "budget": "short", "arm": "shipped", "method": method, "true": true,
            "regret": 2.0 - true, "claimed": claimed, "held_back": true, "moved": True, "runs": 50, "combinations": 10,
            **more}


def test_a_claim_is_overstated_past_one_and_a_half_times_the_truth():
    assert not summary.overstated(_record("m", 1, 1.0, 1.4))
    assert summary.overstated(_record("m", 1, 1.0, 1.6))
    assert not summary.overstated(_record("m", 1, 0.02, 0.1))  # within the slack: not a claim to speak of
    assert summary.overstated(_record("m", 1, -0.3, 0.2)) and not summary.overstated(_record("m", 1, 0.0, 0.0))


def test_the_tables_compare_the_methods_on_the_same_studies():
    records = []
    for seed in range(1, 11):
        records.append(_record("evolvekit", seed, 1.5, 1.6, rounds=4, stop="converged", best_operator="param_local",
                               best_round=2, decision="use", checked=1.4, check_runs=18))
        records.append(_record("optuna", seed, 1.0 + 0.01 * seed, 2.0))
    said = summary.summarise(records)
    ours, theirs = (row for row in said["methods"] if row["problem"] == "p")
    assert ours["method"] == "evolvekit" and ours["regret"] == pytest.approx((0.5, 0.5, 0.5))
    assert ours["overstated"] == 0.0 and theirs["overstated"] == 1.0 and theirs["claimed_over_true"] == pytest.approx(2 / 1.055)
    low, high = theirs["regret"][1:]
    assert low < theirs["regret"][0] < high
    paired = next(row for row in said["paired"] if row["problem"] == "p")
    assert paired["against"] == "optuna" and paired["difference"][0] == pytest.approx(-0.445)
    assert paired["difference"][2] < 0 and (paired["nearer"], paired["further"]) == (10, 0)
    check = next(row for row in said["check"] if row["problem"] == "p")
    assert (check["use"], check["use_without_gain"], check["real_gains_use"], check["early_stops"]) == (10, 0, 10, 10)
    assert "| p | evolvekit | 10 | 0.50 (0.50 to 0.50) |" in summary.text(said)


def test_a_range_does_not_depend_on_how_the_python_version_adds_floats(monkeypatch):
    """Python 3.12 made the built-in `sum` add floats more exactly than 3.11 does. A range must not notice: the kept
    tables are compared with what any supported Python makes of the kept records, to the last printed digit."""
    groups = [[0.1] * 10]  # ten times 0.1 is 0.9999999999999999 added one by one, and 1.0 added exactly
    assert summary.interval(groups) == (0.1, 0.1, 0.1)

    def as_python_311_adds(values):
        total = 0
        for value in values:
            total += value
        return total

    monkeypatch.setattr(summary, "sum", as_python_311_adds, raising=False)
    assert summary.interval(groups) == (0.1, 0.1, 0.1)


def test_the_kept_tables_are_the_tables_of_the_kept_records():
    """`results/summary.md` is what the report quotes: it must be what the records say."""
    records = run.read_records(RESULTS / "records.jsonl")
    assert summary.text(summary.summarise(records)) == (RESULTS / "summary.md").read_text(encoding="utf-8")
    studies = {(r["problem"], r["seed"], r["budget"]) for r in records}
    assert len(records) == len(studies) * len(run.ARMS) * len(run.METHODS)
    assert {r["problem"] for r in records} == set(PROBLEMS) and {r["budget"] for r in records} == set(run.BUDGETS)
