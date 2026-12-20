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


def test_the_search_of_before_the_round_is_swapped_in_and_put_back():
    from evolvekit.search import tuning
    from evolvekit.search.driver import Driver

    mixed, ranked = Driver._breed_mixed, tuning.tradeoff_ranked
    with T.search_of_2026_12_14():
        assert Driver._breed_mixed is not mixed and tuning.tradeoff_ranked is not ranked
    assert Driver._breed_mixed is mixed and tuning.tradeoff_ranked is ranked
    shares = {r["method"]: r["share"] for r in T.one_study("trade", 3, "short", methods=("evolvekit-today",))}
    assert shares["evolvekit"] != shares["evolvekit-today"]


def test_the_kept_tables_are_what_the_kept_records_say():
    records = read_records(T.RESULTS / "records.jsonl")
    assert len(records) == 2 * 3 * 50 * len(T.METHODS)
    assert (T.RESULTS / "summary.md").read_text(encoding="utf-8") == T.text(records) + "\n"
    variants = read_records(T.VARIANTS)
    assert len(variants) == 2 * 3 * 50 * 3 and {r["method"] for r in variants} == {
        "evolvekit-weightings", "evolvekit-model", "evolvekit-both"}
    assert (T.RESULTS / "variants.md").read_text(encoding="utf-8") == T.variants_text(records, variants) + "\n"
    # The search kept is the one of the variants that did best, study for study.
    both = {(r["budget"], r["problem"], r["seed"]): r["share"] for r in variants if r["method"] == "evolvekit-both"}
    assert both == {(r["budget"], r["problem"], r["seed"]): r["share"] for r in records if r["method"] == "evolvekit"}
    # Only evolvekit as it is today goes on to its pick and final check, and every one of its studies says how.
    assert all(("pick_decision" in r) == (r["method"] in ("evolvekit", "evolvekit-today")) for r in records)
    assert all("pick_right" in r or r["pick_skipped"] for r in records if r["method"] in ("evolvekit", "evolvekit-today"))


# -- the pick and its final check -------------------------------------------------


def test_a_pick_is_right_when_its_roles_hold_for_its_true_gains():
    problem = T.PROBLEMS["tuned"]
    today = problem.defaults()
    assert not T.right(problem, today, {"cost": ("must_gain", None), "late": ("may_lose", 0.05)}), "today gains nothing"
    late_only = {**today, "or_opt": True}  # pays cost for the second measure
    cost, late = problem.true_gains(late_only)
    assert cost < 0 < late
    allowed = -cost / 100.0
    assert T.right(problem, late_only, {"cost": ("may_lose", allowed * 1.01), "late": ("must_gain", None)})
    assert not T.right(problem, late_only, {"cost": ("may_lose", allowed * 0.99), "late": ("must_gain", None)})
    assert not T.right(problem, late_only, {"cost": ("must_gain", None), "late": ("must_gain", None)})


def test_the_study_picks_its_bend_checks_it_and_searches_as_without_a_pick(tmp_path):
    problem = T.PROBLEMS["trade"]
    with_pick = T.evolvekit_curve(T.World(problem, 2), T.BUDGETS["short"], tmp_path / "pick", pick=True)
    without = T.evolvekit_curve(T.World(problem, 2), T.BUDGETS["short"], tmp_path / "none")
    assert with_pick["curve"] == without["curve"] and with_pick["runs"] == without["runs"], "the pick changes no search"
    assert "pick" not in without
    pick = with_pick["pick"]
    assert problem.true_gains(pick["settings"]) == with_pick["bend"], "the search picks the bend"
    assert pick["decision"] in ("use", "keep", "worse") and pick["check_runs"] >= 2 * 3 * 3
    assert set(pick["roles"]) == set(pick["claimed"]) == set(pick["checked"]) == set(problem.measures)
    marks = T.pick_marks(problem, pick)
    assert marks["pick_right"] == T.right(problem, pick["settings"], pick["roles"])
    assert marks["pick_cost"] == pytest.approx(with_pick["bend"][0])


def _picked(problem, seed, decision, right, *, budget="short"):
    return {"budget": budget, "problem": problem, "method": "evolvekit", "seed": seed, "pick_decision": decision,
            "pick_right": right, "check_runs": 30, "pick_cost": 2.0, "pick_late": 1.0, "check_cost": 2.5,
            "check_late": 1.0, "claim_cost": 3.0, "claim_late": 0.5}


def test_the_pick_table_counts_use_among_right_picks_and_wrong_use_among_use():
    rows = [_picked("trade", 1, "use", True), _picked("trade", 2, "keep", True), _picked("tuned", 3, "use", False),
            _picked("tuned", 4, "worse", False),
            {"budget": "short", "problem": "trade", "method": "evolvekit", "seed": 5, "pick_decision": None,
             "pick_skipped": "the trade-off has no bend", "check_runs": 0}]
    lines = T.pick_table(rows, ["trade", "tuned"])
    cells = {line.split(" | ")[0].strip("| "): line.split(" | ") for line in lines[2:]}
    # Studies, checked, truly right, of those "use", "use", of "use" wrong, "keep", "worse", check and claim off
    assert cells["trade"][1:9] == ["3", "2", "2", "0.50 (0.00 to 1.00)", "1", "0 of 1", "1", "0"]
    assert cells["tuned"][1:9] == ["2", "2", "0", "n/a", "1", "1 of 1", "0", "1"]
    assert cells["both"][1:7] == ["5", "4", "2", "0.50 (0.00 to 1.00)", "2", "1 of 2"]
    assert cells["both"][9:11] == ["+0.50 / +0.00", "+1.00 / -0.50"]
    assert T.pick_table([], ["trade"]) == [], "no table for records without a pick"


def test_the_report_of_2026_12_20_holds_the_kept_tables():
    from pathlib import Path

    records, variants = read_records(T.RESULTS / "records.jsonl"), read_records(T.VARIANTS)
    report = (Path(__file__).parent.parent / "docs" / "20261220-search-two-goals-own-mixes-and-curve-model.md").read_text(encoding="utf-8")
    assert T.before_after_text(records) in report
    assert T.variants_text(records, variants) in report
    assert (T.RESULTS / "before-after.md").read_text(encoding="utf-8") == T.before_after_text(records) + "\n"
