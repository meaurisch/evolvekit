"""The two-goal side of the search-quality benchmark (`benchmarks/search_quality/tradeoff.py`)."""

from __future__ import annotations

import pytest

from benchmarks.search_quality import tradeoff as T
from benchmarks.search_quality.run import read_records


def test_the_front_keeps_what_nothing_beats_on_both():
    assert T.front([(1, 1), (2, 0.5), (0.5, 2), (1, 0.9), (2, 0.5)]) == [(2, 0.5), (1, 1), (0.5, 2)]


def test_the_area_counts_from_the_corner_and_only_what_beats_it_on_both():
    assert T.area([(2, 1), (1, 2)], (0, 0)) == pytest.approx(3.0)
    assert T.area([(2, 1), (1, 2), (-1, 5), (5, -1)], (0, 0)) == pytest.approx(3.0)
    assert T.area([], (0, 0)) == 0.0


@pytest.mark.parametrize("name", sorted(T.PROBLEMS))
def test_the_best_possible_curve_is_a_curve_and_nothing_tried_beats_it(name):
    import random

    problem = T.PROBLEMS[name]
    best, corner, whole = T.truth_of(problem)
    assert len(best) > 50 and whole > 0
    assert all(a1 > a2 and b1 < b2 for (a1, b1), (a2, b2) in zip(best, best[1:])), "a trade all along"
    rng = random.Random(1)
    drawn = [problem.true_gains(T.draw(problem, rng)) for _ in range(3000)]
    # A drawn combination adds next to nothing to the area the best curve covers.
    assert T.area([*best, *drawn], corner) <= whole * 1.01


def test_one_problem_has_gains_on_both_and_the_other_has_none():
    trade, tuned = T.PROBLEMS["trade"], T.PROBLEMS["tuned"]
    assert max(min(point) for point in T.truth_of(trade)[0]) > 3.0
    assert max(min(point) for point in T.truth_of(tuned)[0]) <= 1e-9, "today's values are the best for the cost"
    assert trade.true_gains(trade.defaults()) == (0.0, 0.0)


def test_the_marks_count_only_what_is_true():
    problem = T.PROBLEMS["tuned"]
    today = problem.defaults()
    marks = T.marks(problem, [{"settings": today, "claimed": (0.5, 0.5)}])
    assert marks["said_both"] == 1 and marks["false_both"] == 1 and marks["true_both"] == 0
    assert marks["share"] < marks["claimed_share"], "the area a method only claims counts for nothing"


def test_one_study_gives_every_method_the_same_runs_and_a_curve():
    records = {r["method"]: r for r in T.one_study("trade", 3, "short")}
    assert set(records) == set(T.METHODS)
    ours = records["evolvekit"]
    assert ours["rounds"] >= 3 and 0.0 < ours["share"] <= 1.0 and ours["points"] >= 2
    for method in ("optuna-nsga2", "optuna-tpe", "random"):
        assert records[method]["combinations"] == ours["runs"] // 5
        assert 0.0 <= records[method]["share"] <= 1.0
    assert T.one_study("trade", 3, "short", methods=("evolvekit",))[0]["share"] == pytest.approx(ours["share"])


def test_the_kept_tables_are_what_the_kept_records_say():
    records = read_records(T.RESULTS / "records.jsonl")
    assert len(records) == 2 * 3 * 50 * len(T.METHODS)
    assert (T.RESULTS / "summary.md").read_text(encoding="utf-8") == T.text(records) + "\n"
