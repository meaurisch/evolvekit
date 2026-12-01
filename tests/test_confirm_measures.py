"""A comparison judged on several measures: the check of a pick (`confirm._analyse_measures`)."""

from __future__ import annotations

import json
import math
import random
import statistics

import pytest

from evolvekit.confirm import (
    BASELINE, BEFORE_HOLM, OBJECTIVE_ALONE, USE_CHANCE, Comparison, _analyse, comparison_of, decision_of, level_pct,
    read_on_row, render_markdown, runs_can_help, verdict_summary)
from evolvekit.stats import margin_log, pct_from_log, posterior_mean_t

LEVEL = 1 - 0.05 / 3
"""A level for these tests, whatever the picks' own is."""

GAINS = (0.02, 0.03, 0.025, 0.035)
LOSSES = (-0.01, -0.02, 0.0, -0.01)

DIRECTIONS = {"cost": "minimize", "rate": "maximize", "late": "minimize", "wait": "minimize"}
SAYS = {"cost": "cost", "rate": "deliveries per hour", "late": "lateness", "wait": "waiting time"}


def measure(kpi: str, role: str = "must_gain", allowed=None, *, unit: str = "", direction: str | None = None) -> dict:
    if isinstance(allowed, str):
        allowed = {"value": float(allowed.rstrip("% ")) / 100, "relative": True}
    elif allowed is not None:
        allowed = {"value": float(allowed), "relative": False}
    return {"kpi": kpi, "says": SAYS[kpi], "unit": unit, "direction": direction or DIRECTIONS[kpi], "role": role,
            "allowed": allowed}


def pick(level: float = LEVEL, cid: str = "c") -> dict:
    return {"n": 1, "ordinal": 1, "id": cid, "level": level, "by": "person", "goal": "tradeoff.json"}


def values(d, direction: str) -> list[tuple[float, float]]:
    """Per case the starting point's value and the one whose log gain is `d`."""
    sign = -1.0 if direction == "minimize" else 1.0
    return [(100.0, 100.0 * math.exp(sign * x)) for x in d]


def compared(measures, given: dict, *, level: float = LEVEL, seeds=(0,)) -> Comparison:
    """Analysed; `given[kpi]` has per case one (start, mine) -- the same in every run -- or one per run. A run in
    which no measure has a value (None) failed; one in which some have is finished and lacks the others."""
    cases = len(next(iter(given.values())))
    first = next(m for m in measures if m["role"] != "report")
    comparison = Comparison(label="pick-1", objective=first["kpi"], direction=first["direction"], stage="full",
                            seeds=list(seeds), instances=[f"i{i}" for i in range(cases)], baseline_id="g000-c0001",
                            candidates=["c"], measures=list(measures), pick=pick(level))
    for i in range(cases):
        for s, seed in enumerate(seeds):
            for side, who in enumerate((BASELINE, "c")):
                kpis = {}
                for kpi, per_case in given.items():
                    entry = per_case[i][s] if isinstance(per_case[i], list) else per_case[i]
                    if entry[side] is not None:
                        kpis[kpi] = entry[side]
                comparison.runs.append({"configuration": who, "instance": f"i{i}", "seed": seed, "ok": bool(kpis),
                                        "cached": False, "kpis": kpis, "failure": None if kpis else "exit code 7"})
    _analyse(comparison)
    return comparison


def judged(measures, given, **kwargs) -> dict:
    return compared(measures, given, **kwargs).per_candidate["c"]["measures"]


def of_gains(measures, gains: dict, **kwargs) -> dict:
    by = {m["kpi"]: m["direction"] for m in measures}
    return judged(measures, {kpi: values(d, by[kpi]) for kpi, d in gains.items()}, **kwargs)


def gains_with(chance: float, *, at: float = 0.0, spread: float = 0.01) -> list[float]:
    """Four gains whose mean is above `at` with that chance."""
    shape = [-spread, -spread / 2, spread / 2, spread]
    low, high = at - 1.0, at + 1.0
    for _ in range(80):
        middle = (low + high) / 2
        low, high = (middle, high) if posterior_mean_t([middle + x for x in shape]).p_above(at) < chance else (low, middle)
    return [low + x for x in shape]


# -- by hand -----------------------------------------------------------------

M = math.log(1.03)  # what "may lose 3 %" of a measure to lower is on the log scale


def test_a_measure_that_must_gain_is_read_at_0_and_one_that_may_lose_at_minus_its_allowance():
    cost = of_gains([measure("cost")], {"cost": GAINS})
    assert cost["chance"] == pytest.approx(0.99830, abs=5e-5)
    row = of_gains([measure("cost", "may_lose", "3 %")], {"cost": LOSSES})["measures"][0]
    assert row["chance"] == pytest.approx(0.99135, abs=5e-5) and row["gain_chance"] == pytest.approx(0.0459, abs=5e-5)
    assert M == pytest.approx(0.029559, abs=5e-7) and row["allowed_in_unit"] == pytest.approx(3.0)
    assert row["chance"] == pytest.approx(posterior_mean_t(LOSSES).p_above(-M), abs=1e-12)


def test_two_measures_are_use_when_both_pass_at_the_level():
    measures = [measure("cost"), measure("late", "may_lose", "3 %")]
    gains = {"cost": GAINS, "late": LOSSES}
    got = of_gains(measures, gains, level=0.98333)
    assert got["decision"] == "use" and got["confirmed"] is True and got["level"] == 0.98333
    assert got["read_on"] == 2 and got["chance"] == pytest.approx(0.99135, abs=5e-5) and got["worse_at"] == 0.025
    got = of_gains(measures, gains, level=0.995)
    assert got["decision"] == "keep" and got["confirmed"] is False
    got = of_gains([measure("cost"), measure("late")], gains)
    assert got["decision"] == "keep", "0.0459 is above 5 % / 2"
    assert got["read_on"] == 2 and got["chance"] == pytest.approx(0.0459, abs=5e-5)


def test_where_higher_is_better_a_loss_of_3_percent_is_the_log_of_0_97():
    m = -math.log(0.97)
    row = of_gains([measure("rate", "may_lose", "3 %")], {"rate": LOSSES})["measures"][0]
    assert row["chance"] == pytest.approx(posterior_mean_t(LOSSES).p_above(-m), abs=1e-12)
    assert row["chance"] > 0.99135 and row["gain_chance"] == pytest.approx(0.0459, abs=5e-5)
    assert of_gains([measure("rate")], {"rate": GAINS})["chance"] == pytest.approx(0.99830, abs=5e-5)


@pytest.mark.parametrize("cases", [4, 1])
def test_where_higher_is_better_nothing_is_left_to_lose_at_100_percent(cases):
    for allowed in ("100 %", "250 %", 100.0):
        row = of_gains([measure("rate", "may_lose", allowed)], {"rate": [-2.0, -3.0, -1.0, 0.1][:cases]})["measures"][0]
        assert row["chance"] == (1.0 if cases == 4 else None), allowed
    row = of_gains([measure("cost", "may_lose", "100 %")], {"cost": [-2.0, -3.0, -1.0, 0.1]})["measures"][0]
    assert row["chance"] < 0.5, "a cost can more than double"


def test_an_absolute_allowance_on_a_measure_in_percent_is_that_percent_of_the_start():
    given = {"cost": [(100.0, 101.0), (300.0, 302.0), (200.0, 203.0), (200.0, 200.5)]}
    row = judged([measure("cost", "may_lose", 4.0)], given)["measures"][0]
    assert row["unit"] == "percent" and row["baseline_mean"] == 200.0 and row["allowed_in_unit"] == pytest.approx(2.0)
    same = judged([measure("cost", "may_lose", "2 %")], given)["measures"][0]
    assert row["chance"] == pytest.approx(same["chance"], abs=1e-12) and row["allowed"] != same["allowed"]


def test_a_measure_at_0_is_compared_as_a_difference_and_its_allowance_read_in_its_units():
    given = {"late": [(0.0, 0.2), (8.0, 8.5), (12.0, 12.1), (20.0, 20.4)]}
    d = [-0.2, -0.5, -0.1, -0.4]
    post = posterior_mean_t(d)
    by_half = judged([measure("late", "may_lose", 0.5)], given)["measures"][0]
    assert by_half["unit"] == "absolute" and by_half["allowed_in_unit"] == 0.5
    assert by_half["chance"] == pytest.approx(post.p_above(-0.5), abs=1e-12)
    by_five = judged([measure("late", "may_lose", "5 %")], given)["measures"][0]
    assert by_five["allowed_in_unit"] == pytest.approx(0.5), "5 % of a mean of 10"
    assert by_five["chance"] == pytest.approx(post.p_above(-0.5), abs=1e-12)
    must = judged([measure("late")], given)["measures"][0]
    assert must["chance"] == pytest.approx(post.p_above(0.0), abs=1e-12) == must["gain_chance"]
    assert must["mean_difference"] == pytest.approx(post.mu) and must["worst"] == pytest.approx(post.quantile_low(0.05))
    all_zero = judged([measure("late", "may_lose", "5 %")], {"late": [(0.0, 0.0)] * 4})["measures"][0]
    assert all_zero["baseline_mean"] == 0.0 and all_zero["chance"] == 0.5, "5 % of 0 is 0: not divided by"


def test_a_row_says_the_gains_themselves_and_only_its_chance_is_shifted():
    row = of_gains([measure("cost", "may_lose", "3 %", unit="EUR")], {"cost": LOSSES})["measures"][0]
    summary = verdict_summary(LOSSES, direction="minimize")
    assert set(row) == {
        "kpi", "says", "direction", "unit", "role", "allowed", "allowed_in_unit", "baseline_mean", "mean_difference",
        "ci95", "range90", "worst", "n", "wins", "losses", "gain_chance", "chance", "per_case", "failed"}
    assert row["mean_difference"] == pytest.approx(summary["mean"]) and row["worst"] == pytest.approx(summary["worst"])
    assert row["ci95"] == pytest.approx(summary["ci95"]) and row["range90"] == pytest.approx(summary["range90"])
    assert row["gain_chance"] == pytest.approx(summary["chance"])
    assert (row["n"], row["wins"], row["losses"]) == (4, 0, 3) and row["allowed"] == {"value": 0.03, "relative": True}
    assert [c["gain"] for c in row["per_case"]] == pytest.approx(LOSSES) and row["baseline_mean"] == 100.0
    assert row["failed"] == {"candidate_failed_pairs": 0, "baseline_failed_pairs": 0}


# -- properties ----------------------------------------------------------------


def _some(rng: random.Random, cases: int = 4) -> list[float]:
    centre, spread = rng.uniform(-0.03, 0.05), rng.choice((0.005, 0.02))
    return [rng.gauss(centre, spread) for _ in range(cases)]


ORDER = {"worse": 0, "keep": 1, "use": 2}


def test_the_decision_rises_with_each_measures_mean_gain_and_with_the_allowance():
    rng, moved = random.Random(1), 0
    for _ in range(300):
        gains = {kpi: _some(rng) for kpi in ("rate", "cost", "late")}
        base = rng.uniform(0.0, 0.05)
        measures = [measure("rate"), measure("cost", "may_lose", f"{100 * base} %"), measure("late")]
        level = rng.choice((0.95, LEVEL, 0.99))
        before = of_gains(measures, gains, level=level)
        for kpi in gains:
            better = {**gains, kpi: [x + 0.03 for x in gains[kpi]]}
            after = of_gains(measures, better, level=level)
            assert ORDER[after["decision"]] >= ORDER[before["decision"]]
            moved += after["decision"] != before["decision"]
        wider = [measures[0], measure("cost", "may_lose", f"{100 * base + 4} %"), measures[2]]
        after = of_gains(wider, gains, level=level)
        assert ORDER[after["decision"]] >= ORDER[before["decision"]]
        assert after["measures"][1]["chance"] >= before["measures"][1]["chance"]
        moved += after["decision"] != before["decision"]
    assert moved > 50, "the property moved decisions at all"


def test_a_loss_allowed_is_a_gain_of_that_much_more():
    rng = random.Random(2)
    for _ in range(300):
        kpi = rng.choice(("rate", "cost"))
        d, x = _some(rng), rng.uniform(0.0, 0.2)
        m = -margin_log(100 * x, DIRECTIONS[kpi])
        lose = of_gains([measure(kpi, "may_lose", f"{100 * x!r} %")], {kpi: d})
        gain = of_gains([measure(kpi)], {kpi: [g + m for g in d]})
        assert lose["chance"] == pytest.approx(gain["chance"], abs=1e-12)
        assert lose["decision"] == gain["decision"]


def test_one_measure_that_must_gain_at_the_rules_own_chance_is_the_rule():
    rng, seen = random.Random(3), set()
    for _ in range(300):
        kpi, d = rng.choice(("rate", "cost")), _some(rng)
        comparison = compared([measure(kpi)], {kpi: values(d, DIRECTIONS[kpi])}, level=USE_CHANCE)
        result = comparison.per_candidate["c"]
        summary, row = result["summary"], result["measures"]["measures"][0]
        assert result["measures"]["decision"] == summary["decision"] == result["decision"] == decision_of(result)
        assert (row["chance"], row["mean_difference"], row["worst"]) == (summary["chance"], summary["mean"], summary["worst"])
        seen.add(summary["decision"])
    assert seen == set(ORDER)


def test_the_order_of_the_measures_changes_only_a_tie():
    rng = random.Random(4)
    for _ in range(300):
        gains = {kpi: _some(rng) for kpi in ("rate", "cost", "late")}
        measures = [measure("rate"), measure("cost", "may_lose", "2 %"), measure("late", "may_lose", "1 %")]
        one = of_gains(measures, gains)
        mixed = rng.sample(measures, 3)
        other = of_gains(mixed, gains)
        assert (one["decision"], one["chance"]) == (other["decision"], other["chance"])
        assert read_on_row(one)["kpi"] == read_on_row(other)["kpi"]
        assert sorted(one["measures"], key=lambda r: r["kpi"]) == sorted(other["measures"], key=lambda r: r["kpi"])
    tie = {"rate": GAINS, "late": GAINS}
    given = {kpi: [(100.0, 103.0 if kpi == "rate" else 100 * 100 / 103)] * 4 for kpi in tie}
    for measures in ([measure("rate"), measure("late")], [measure("late"), measure("rate")]):
        got = judged(measures, given)
        assert got["measures"][0]["chance"] == got["measures"][1]["chance"] == 1.0 and got["read_on"] == 1


def test_a_reported_measure_changes_nothing_but_the_rows():
    rng = random.Random(5)
    for _ in range(300):
        gains = {kpi: _some(rng) for kpi in ("rate", "cost", "late")}
        measures = [measure("rate"), measure("cost", "may_lose", "2 %")]
        without = of_gains(measures, {kpi: gains[kpi] for kpi in ("rate", "cost")})
        place = rng.randrange(3)
        with_it = of_gains([*measures[:place], measure("late", "report"), *measures[place:]], gains)
        assert [r["kpi"] for r in with_it["measures"]] == ["rate", "cost", "late"], "the reported one is last"
        assert {**with_it, "measures": with_it["measures"][:2]} == without
        row = with_it["measures"][2]
        assert row["chance"] is None and row["allowed"] is None and row["allowed_in_unit"] is None
        assert row["gain_chance"] == verdict_summary([c["gain"] for c in row["per_case"]], direction="minimize")["chance"]


# -- failed runs, identical runs, missing chances ----------------------------

USE_TWO = {"rate": values([0.030, 0.028, 0.031, 0.029], "maximize"), "cost": values([0.001, 0.0, -0.001, 0.0], "minimize")}
TWO = [measure("rate"), measure("cost", "may_lose", "3 %")]


def _per_run(per_case, runs: int = 3) -> list[list]:
    return [[entry] * runs for entry in per_case]


def test_a_pick_that_failed_more_runs_than_the_starting_point_is_never_use():
    """The record of its level passes: the runs it failed turn it, not the level."""
    given = {kpi: _per_run(v) for kpi, v in USE_TWO.items()}
    finished = compared(TWO, given, seeds=(0, 1, 2)).per_candidate["c"]
    assert finished["decision"] == "use"
    for kpi in given:
        # The size of a lost pair is the largest gain: one of twelve leaves the chance at the level, or this tests nothing.
        given[kpi][0] = [given[kpi][0][0], given[kpi][0][1], (given[kpi][0][2][0], None)]
    result = compared(TWO, given, seeds=(0, 1, 2), level=0.97).per_candidate["c"]
    measures = result["measures"]
    assert all(row["chance"] >= 0.97 for row in measures["measures"])
    assert result["candidate_failed_pairs"] == 1 and result["baseline_failed_pairs"] == 0
    assert (measures["decision"], measures["confirmed"], result["decision"]) == ("keep", False, "keep")
    assert measures["verdict"] == "passes on the results, but it failed 1 run the starting point finished"
    assert result["holm"] == {"k": 3, "what": "picks", "own": "use", "passed": True, "level": 0.97}


def test_a_measure_the_picks_own_runs_lack_counts_as_failed_too():
    """`runs` whose finished runs lack one judged measure: the objective's own pairs are all there."""
    given = {kpi: _per_run(v) for kpi, v in USE_TWO.items()}
    for case in (0, 1):
        given["cost"][case] = [*given["cost"][case][:2], (100.0, None)]
    result = compared(TWO, given, seeds=(0, 1, 2)).per_candidate["c"]
    measures = result["measures"]
    assert result["candidate_failed_pairs"] == 0, "no run failed"
    assert measures["measures"][1]["failed"] == {"candidate_failed_pairs": 2, "baseline_failed_pairs": 0}
    assert all(row["chance"] >= LEVEL for row in measures["measures"])
    assert result["decision"] == measures["decision"] == "keep" and result["holm"]["passed"] is True
    assert measures["verdict"] == "passes on the results, but it failed 2 runs the starting point finished"
    other = compared([TWO[0], measure("cost", "report")], given, seeds=(0, 1, 2)).per_candidate["c"]
    assert other["decision"] == "use", "a reported measure is no matter of the answer"


def test_the_starting_points_own_failed_runs_hold_nothing_back():
    given = {kpi: _per_run(v) for kpi, v in USE_TWO.items()}
    for kpi in given:
        given[kpi][0] = [*given[kpi][0][:2], (None, given[kpi][0][2][1])]
    result = compared(TWO, given, seeds=(0, 1, 2), level=0.97).per_candidate["c"]
    assert result["baseline_failed_pairs"] == 1 and result["decision"] == "use"


def test_failed_runs_change_no_other_answer():
    gains = {"rate": [-0.03, -0.031, -0.029, -0.032], "cost": [0.001, 0.0, -0.001, 0.0]}
    given = {kpi: _per_run(values(d, DIRECTIONS[kpi])) for kpi, d in gains.items()}
    for kpi in given:
        given[kpi][0] = [*given[kpi][0][:2], (100.0, None)]
    result = compared(TWO, given, seeds=(0, 1, 2)).per_candidate["c"]
    assert result["candidate_failed_pairs"] == 1 and result["decision"] == "worse"
    assert result["measures"]["verdict"].startswith("loses on deliveries per hour")


def test_a_pick_whose_every_run_gave_the_starting_points_result_is_keep():
    """The pick's record is made all the same; `decision_of` says keep before it looks at the measures."""
    comparison = compared([measure("rate"), measure("cost", "may_lose", "3 %")], {"rate": [(5.0, 5.0)] * 4,
                                                                                "cost": [(7.0, 7.0)] * 4})
    result = comparison.per_candidate["c"]
    assert result["identical"] is True and result["decision"] == "keep"
    assert result["holm"] == {"k": 3, "what": "picks", "own": "keep", "passed": True, "level": LEVEL}
    allowed = compared([measure("cost", "may_lose", "3 %")], {"cost": [(7.0, 7.0)] * 4}).per_candidate["c"]
    assert allowed["measures"]["decision"] == "use" and allowed["holm"]["own"] == "use"
    assert decision_of(allowed) == allowed["decision"] == "keep", "identical comes first"
    assert "**Keep: every run gave exactly the starting point's result.**" in render_markdown(comparison)


@pytest.mark.parametrize("role", ["may_lose", "report"])
def test_a_pick_is_identical_only_when_every_measure_is(role):
    measures = [measure("rate"), measure("cost", role, "3 %" if role == "may_lose" else None)]
    given = {"rate": [(5.0, 5.0)] * 4, "cost": [(7.0, 7.0)] * 3 + [(7.0, 6.9)]}
    assert compared(measures, given).per_candidate["c"]["identical"] is False


def test_a_measure_without_a_chance_is_keep_and_is_the_one_read():
    one_case = {"rate": values([0.03], "maximize"), "cost": values([0.01], "minimize")}
    got = judged(TWO, one_case)
    assert got["decision"] == "keep" and got["chance"] is None and got["read_on"] == 1
    gone = {"rate": values([-0.03, -0.031, -0.029, -0.032], "maximize"),
            "cost": [(100.0, 99.0), (None, None), (None, None), (None, None)]}
    got = judged(TWO, gone)
    assert got["measures"][0]["chance"] < 0.025, "it would say worse"
    assert got["decision"] == "keep" and got["read_on"] == 2 and got["chance"] is None
    assert got["verdict"] == "cost could not be compared: fewer than two held-back cases have a result"
    nothing = judged(TWO, {**gone, "cost": [(None, None)] * 4})
    row = nothing["measures"][1]
    assert (row["n"], row["chance"], row["baseline_mean"], row["mean_difference"]) == (0, None, None, None)
    assert nothing["decision"] == "keep"


def test_no_held_back_case_has_a_result_at_all():
    comparison = compared(TWO, {"rate": [(None, None)] * 3, "cost": [(None, None)] * 3})
    result = comparison.per_candidate["c"]
    assert result["decision"] == "keep" and result["holm"]["passed"] is True
    assert "**Keep: deliveries per hour could not be compared" in render_markdown(comparison)


def test_worse_is_said_at_5_percent_over_the_number_of_judged_measures():
    just_under, just_over = gains_with(0.0249), gains_with(0.0251)
    fine = gains_with(0.6)
    two = [measure("rate"), measure("cost")]
    assert of_gains(two, {"rate": just_under, "cost": fine})["decision"] == "worse"
    assert of_gains(two, {"rate": just_over, "cost": fine})["decision"] == "keep"
    assert of_gains(two[:1], {"rate": just_over})["decision"] == "worse", "alone it has the whole 5 %"
    reported = of_gains([two[0], measure("cost", "report")], {"rate": just_over, "cost": fine})
    assert reported["decision"] == "worse" and reported["worse_at"] == 0.05
    lost = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")],
                    {"rate": fine, "cost": gains_with(0.02, at=-M)})
    assert lost["decision"] == "worse" and lost["read_on"] == 2


def test_the_level_decides_and_is_recorded():
    gains = {"rate": gains_with(0.97), "cost": gains_with(0.999)}
    result = compared([measure("rate"), measure("cost")], {k: values(d, DIRECTIONS[k]) for k, d in gains.items()}
                      ).per_candidate["c"]
    assert result["decision"] == "keep"
    assert result["holm"] == {"k": 3, "what": "picks", "own": "use", "passed": False, "level": LEVEL}
    at = compared([measure("rate"), measure("cost")], {k: values(d, DIRECTIONS[k]) for k, d in gains.items()}, level=0.96)
    assert at.per_candidate["c"]["decision"] == "use" and at.per_candidate["c"]["holm"]["passed"] is True


def test_whether_more_runs_can_help_is_asked_of_the_measure_the_answer_is_read_on():
    rng = random.Random(6)

    def runs(case_sd: float, run_sd: float, mean: float) -> list[list]:
        out = []
        for _ in range(4):
            true = rng.gauss(mean, case_sd)
            out.append([(100.0, 100.0 * math.exp(true + rng.gauss(0, run_sd))) for _ in range(3)])
        return out

    noisy, spread = runs(0.0, 0.02, 0.1), runs(0.05, 0.0005, 0.01)
    result = compared([measure("rate"), measure("cost", "may_lose", "1 %")],
                      {"rate": noisy, "cost": spread}, seeds=(0, 1, 2)).per_candidate["c"]
    assert result["measures"]["read_on"] == 2 and read_on_row(result["measures"])["kpi"] == "cost"
    assert runs_can_help(result) is False, "the cases' own spread on cost, not the runs' noise on the rate"
    assert runs_can_help({**result, "measures": {**result["measures"], "read_on": 1}}) is True


# -- what it says --------------------------------------------------------------


def _at_least(worst_pct: float, direction: str, spread: float = 0.002) -> list[float]:
    """Four gains whose 5 % quantile is that percentage."""
    shape = [-spread, -spread / 2, spread / 2, spread]
    goal = -math.log(1 - worst_pct / 100) if direction == "minimize" else math.log(1 + worst_pct / 100)
    assert pct_from_log(goal, direction) == pytest.approx(worst_pct)
    return [goal - posterior_mean_t(shape).quantile_low(0.05) + x for x in shape]


def test_the_sentence_of_a_use():
    good = _at_least(2.1, "maximize")
    cost = gains_with(0.99, at=-M)
    got = of_gains([measure("cost", "may_lose", "3 %"), measure("rate")], {"rate": good, "cost": cost})
    assert got["decision"] == "use"
    assert got["verdict"] == ("deliveries per hour gains at least 2.1 %, and cost loses no more than the 3 % you allowed "
                              "(chance 99 %)"), "the measure that must gain first"
    got = of_gains([measure("rate")], {"rate": good})
    assert got["verdict"] == "deliveries per hour gains at least 2.1 % (chance over 99 %)"
    got = of_gains([measure("rate"), measure("cost", "may_lose", "2.5 %"), measure("late")],
                   {"rate": good, "cost": GAINS, "late": _at_least(0.6, "minimize")})
    assert got["verdict"] == ("deliveries per hour gains at least 2.1 %, lateness gains at least 0.6 %, and cost loses no "
                              "more than the 2.5 % you allowed (chance over 99 %)")


@pytest.mark.parametrize("worst, words", [
    (0.04, "gains (by its 95 % bound less than 0.1 %)"), (0.06, "gains at least 0.1 %"),
    (0.14, "gains at least 0.1 %"), (12.0, "gains at least 12.0 %")])
def test_a_bound_never_reads_at_least_0(worst, words):
    got = of_gains([measure("rate")], {"rate": _at_least(worst, "maximize", 1e-5)})
    assert got["verdict"] == f"deliveries per hour {words} (chance over 99 %)"


@pytest.mark.parametrize("worst, unit, words", [(0.4, "h", "0.4 h"), (0.4321, "h", "0.43 h"), (1234.0, "min", "1200 min"),
                                                (0.00321, "", "0.0032")])
def test_a_bound_in_the_measures_own_units_has_two_significant_digits(worst, unit, words):
    shape = [-0.01, -0.005, 0.005, 0.01]
    d = [worst - posterior_mean_t(shape).quantile_low(0.05) + x for x in shape]
    if worst < 0.01:
        d = [worst] * 4
    given = {"late": [(0.0, -d[0])] + [(50.0, 50.0 - x) for x in d[1:]]}
    got = judged([measure("late", unit=unit)], given)
    assert got["measures"][0]["unit"] == "absolute"
    assert got["verdict"] == f"lateness gains at least {words} (chance over 99 %)"


def test_the_sentence_of_a_keep_names_the_measure_it_is_read_on():
    got = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")],
                   {"rate": GAINS, "cost": gains_with(0.91, at=-M)})
    assert got["decision"] == "keep" and got["verdict"] == "a loss of more than 3 % on cost is not ruled out (chance 91 %)"
    got = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")], {"rate": gains_with(0.91), "cost": GAINS})
    assert got["verdict"] == "a gain on deliveries per hour is not shown (chance 91 %)"
    near = of_gains([measure("rate")], {"rate": gains_with(0.98331)})
    assert near["decision"] == "keep" and near["verdict"].endswith("is not shown (chance 98 %)"), "on its own side of the level"
    half = judged([measure("late", "may_lose", 0.5, unit="h")],
                  {"late": [(0.0, 0.2), (8.0, 8.9), (12.0, 12.0), (20.0, 20.4)]})
    assert half["verdict"].startswith("a loss of more than 0.5 h on lateness is not ruled out (chance ")


def test_the_sentence_of_a_worse_says_which_kind():
    got = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")], {"rate": gains_with(0.01), "cost": GAINS})
    assert got["decision"] == "worse" and got["verdict"] == "loses on deliveries per hour (chance of a gain 1 %)"
    got = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")], {"rate": GAINS, "cost": gains_with(0.01, at=-M)})
    assert got["decision"] == "worse"
    assert got["verdict"] == "loses more than the 3 % you allowed on cost (chance that it loses no more: 1 %)"
    got = of_gains([measure("rate")], {"rate": gains_with(0.001)})
    assert got["verdict"] == "loses on deliveries per hour (chance of a gain less than 1 %)"


# -- the file and the page -------------------------------------------------------


def test_the_comparison_reads_back_as_it_was_written():
    comparison = compared(TWO, USE_TWO)
    document = comparison.to_json()
    assert document["measures"] == TWO and document["pick"] == pick()
    assert json.loads(json.dumps(document, allow_nan=False)) == document
    back = comparison_of(json.loads(json.dumps(document)))
    assert back.to_json() == document and render_markdown(back) == render_markdown(comparison)


def test_a_comparison_of_one_measure_has_no_key_of_it():
    comparison = Comparison(label="final", objective="cost", direction="minimize", stage="full", seeds=[0],
                            instances=["i0", "i1"], baseline_id="g000-c0001", candidates=["c"])
    for instance, (start, mine) in zip(comparison.instances, values(GAINS[:2], "minimize")):
        for who, cost in ((BASELINE, start), ("c", mine)):
            comparison.runs.append({"configuration": who, "instance": instance, "seed": 0, "ok": True, "kpis": {"cost": cost}})
    _analyse(comparison)
    document, result = comparison.to_json(), comparison.per_candidate["c"]
    assert not {"measures", "pick"} & set(document) and not {"measures", "holm", "decision"} & set(result)


def test_the_objectives_own_summary_is_for_engineers():
    result = compared(TWO, USE_TWO).per_candidate["c"]
    assert result["summary"]["decision_label"] == OBJECTIVE_ALONE != BEFORE_HOLM


def test_the_page_says_the_answer_the_measures_and_the_level():
    comparison = compared([*TWO, measure("late", "report", unit="h")],
                          {**USE_TWO, "late": [(0.0, 0.2), (8.0, 8.5), (12.0, 12.1), (20.0, 20.4)]}, level=0.99)
    page = render_markdown(comparison)
    verdict = comparison.per_candidate["c"]["measures"]["verdict"]
    assert f"**Use: {verdict}.**" in page and "### Measure by measure" in page
    assert "a chance of at least 99 % that it gains" in page.split("##")[0], "the level in the head line"
    assert "Use when the chance of a gain is at least 95 %" not in page
    assert "| measure | role | baseline mean | mean difference | 90 % range | chance | judged |" in page
    rows = [line for line in page.splitlines() if line.startswith("| ") and "imize) |" in line]
    assert rows[0].startswith("| deliveries per hour (maximize) | must gain | 100 | +") and rows[0].endswith("% | yes |")
    assert rows[1].startswith("| cost (minimize) | may lose up to 3 % | 100 | ") and rows[1].endswith("| yes |")
    assert rows[2].startswith("| lateness (minimize) | reported | 10 h | -0.3 h | [") and rows[2].endswith("| – | no |")
    assert page.count("**") == 2, "one bold answer"
    assert f"{OBJECTIVE_ALONE[:1].upper()}{OBJECTIVE_ALONE[1:]}: mean improvement" in page
    assert "Probably better" not in page and "probably better" not in page


def test_the_page_of_a_pick_its_level_holds_back_says_so_and_compares_no_picks():
    gains = {"rate": gains_with(0.97), "cost": gains_with(0.999)}
    comparison = compared([measure("rate"), measure("cost")], {k: values(d, DIRECTIONS[k]) for k, d in gains.items()})
    page = render_markdown(comparison)
    assert "**Keep: a gain on deliveries per hour is not shown (chance 97 %).**" in page
    assert ("As the only check of the study, at 95 %, its chances would pass; as one of the 3 points that may be "
            "checked they do not.") in page
    assert "Holm" not in page and "Chosen among" not in page and "picks" not in page
    answer = page[page.index("### Measure by measure"):page.index("The objective alone")]
    assert "better" not in answer.replace("positive is better", "") and "Use" not in answer
    worse = compared([measure("rate")], {"rate": values(gains_with(0.01), "maximize")})
    assert "**Worse: loses on deliveries per hour (chance of a gain 1 %).**" in render_markdown(worse)
    assert "As the only check" not in render_markdown(worse)


def test_the_page_has_its_answer_also_where_the_objective_has_no_number():
    """Every value of the first measure is 0: no log ratio, so its own summary is empty, and the measures still answer."""
    given = {"late": [(0.0, 0.0), (0.0, 0.0), (0.0, -1.0), (0.0, 0.0)], "rate": USE_TWO["rate"]}
    comparison = compared([measure("late", "may_lose", 1.0), measure("rate")], given)
    result = comparison.per_candidate["c"]
    assert result["summary"]["n"] == 0 and result["decision"] == "use" == decision_of(result)
    page = render_markdown(comparison)
    assert "**Use: deliveries per hour gains at least" in page and "No pair of runs finished" not in page
    held = {**result, "candidate_failed_pairs": 1}
    assert decision_of(held) == "keep", "a pick is never a comparison written before A1"


def test_a_level_is_never_a_number_of_the_page_s_own():
    for level in (0.95, 0.99, 0.995):
        page = render_markdown(compared(TWO, USE_TWO, level=level))
        assert f"a chance of at least {level_pct(level)} that it gains" in page


def test_no_spread_is_no_division():
    got = judged([measure("rate"), measure("cost", "may_lose", "3 %")],
                 {"rate": [(100.0, 103.0)] * 4, "cost": [(100.0, 100.0)] * 4})
    assert got["decision"] == "use" and got["chance"] == 1.0 and "(chance over 99 %)" in got["verdict"]
    assert statistics.stdev([c["gain"] for c in got["measures"][0]["per_case"]]) == 0.0
