"""A comparison judged on several measures: the check of a pick (`confirm._analyse_measures`)."""

from __future__ import annotations

import json
import math
import random
import shutil
import statistics
from pathlib import Path

import pytest
import yaml

from evolvekit.config import Config, load_config
from evolvekit.confirm import (
    BASELINE, BEFORE_HOLM, OBJECTIVE_ALONE, USE_CHANCE, Comparison, _analyse, comparison_of, complete_runs, confirm,
    decision_of, declare, level_pct, read_again, read_on_row, render_markdown, runs_can_help, verdict_summary)
from evolvekit.stats import margin_log, pct_from_log, posterior_mean_t, t_quantile

LEVEL = 1 - 0.05 / 3
"""A level for these tests, whatever the picks' own is."""

GAINS = (0.02, 0.03, 0.025, 0.035)
LOSSES = (-0.01, -0.02, 0.0, -0.012)
"""No two alike: gains that tie in part are read by their signs (J1), these by the posterior."""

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
    assert row["chance"] == pytest.approx(0.99053, abs=5e-5) and row["gain_chance"] == pytest.approx(0.0419, abs=5e-5)
    assert M == pytest.approx(0.029559, abs=5e-7) and row["allowed_in_unit"] == pytest.approx(3.0)
    assert row["chance"] == pytest.approx(posterior_mean_t(LOSSES).p_above(-M), abs=1e-12)


def test_two_measures_are_use_when_both_pass_at_the_level():
    measures = [measure("cost"), measure("late", "may_lose", "3 %")]
    gains = {"cost": GAINS, "late": LOSSES}
    got = of_gains(measures, gains, level=0.98333)
    assert got["decision"] == "use" and got["confirmed"] is True and got["level"] == 0.98333
    assert got["read_on"] == 2 and got["chance"] == pytest.approx(0.99053, abs=5e-5) and got["worse_at"] == 0.025
    got = of_gains(measures, gains, level=0.995)
    assert got["decision"] == "keep" and got["confirmed"] is False
    got = of_gains([measure("cost"), measure("late")], gains)
    assert got["decision"] == "keep", "0.0419 is above 5 % / 2"
    assert got["read_on"] == 2 and got["chance"] == pytest.approx(0.0419, abs=5e-5)


def test_where_higher_is_better_a_loss_of_3_percent_is_the_log_of_0_97():
    m = -math.log(0.97)
    row = of_gains([measure("rate", "may_lose", "3 %")], {"rate": LOSSES})["measures"][0]
    assert row["chance"] == pytest.approx(posterior_mean_t(LOSSES).p_above(-m), abs=1e-12)
    assert row["chance"] > 0.99053 and row["gain_chance"] == pytest.approx(0.0419, abs=5e-5)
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
    assert must["bound"] == pytest.approx(post.mu - t_quantile(LEVEL, 3) * post.scale), "in its own units, at the level"
    all_zero = judged([measure("late", "may_lose", "5 %")], {"late": [(0.0, 0.0)] * 4})["measures"][0]
    assert all_zero["baseline_mean"] == 0.0 and all_zero["chance"] == 0.5, "5 % of 0 is 0: not divided by"


def test_a_row_says_the_gains_themselves_and_only_its_chance_is_shifted():
    row = of_gains([measure("cost", "may_lose", "3 %", unit="EUR")], {"cost": LOSSES})["measures"][0]
    summary = verdict_summary(LOSSES, direction="minimize")
    assert set(row) == {
        "kpi", "says", "direction", "unit", "role", "allowed", "allowed_in_unit", "baseline_mean", "mean_difference",
        "ci95", "range90", "worst", "bound", "n", "wins", "losses", "gain_chance", "chance", "range_at_level", "tied",
        "by_signs", "quantum", "n_by_signs", "in_units", "per_case", "failed", "left_out"}
    assert row["mean_difference"] == pytest.approx(summary["mean"]) and row["worst"] == pytest.approx(summary["worst"])
    assert row["ci95"] == pytest.approx(summary["ci95"]) and row["range90"] == pytest.approx(summary["range90"])
    assert row["gain_chance"] == pytest.approx(summary["chance"])
    assert (row["n"], row["wins"], row["losses"]) == (4, 0, 3) and row["allowed"] == {"value": 0.03, "relative": True}
    assert [c["gain"] for c in row["per_case"]] == pytest.approx(LOSSES) and row["baseline_mean"] == 100.0
    assert row["failed"] == {"candidate_failed_pairs": 0, "baseline_failed_pairs": 0} and row["left_out"] == []
    post = posterior_mean_t(LOSSES)
    assert row["bound"] == pytest.approx(pct_from_log(post.mu - t_quantile(LEVEL, 3) * post.scale, "minimize"))
    assert row["tied"] is False and row["by_signs"] is False and row["quantum"] is None
    assert row["range_at_level"][0] == row["bound"] < row["range_at_level"][1]


# -- gains that tie (statistician 1, C1) -----------------------------------------
#
# All n per-case gains equal, d, and a line c (0 to gain, minus the allowance to lose no more). Under the null
# the gains are symmetric around c and independent, so each sign of d_i - c is + or - with chance 1/2 whatever
# their sizes: of the 2^n sign patterns only all + reaches a mean this far above c. The chance beyond c is
# then 1 - 2^-n (the p-value of "use" is 2^-n), and with all short of it 2^-n, the p-value of "worse";
# on the line, 0.5. Spread 0 says nothing more: the t posterior's "certain" is the prior's edge.


@pytest.mark.parametrize("n", [2, 3, 4, 7, 8])
def test_gains_that_tie_get_the_sign_flip_bound_never_certainty(n):
    beyond = of_gains([measure("rate")], {"rate": [0.01] * n})["measures"][0]
    assert beyond["tied"] is True and beyond["chance"] == 1.0 - 0.5 ** n == beyond["gain_chance"]
    short = of_gains([measure("cost")], {"cost": [-0.01] * n})["measures"][0]
    assert short["tied"] is True and short["chance"] == 0.5 ** n
    on = of_gains([measure("rate")], {"rate": [0.0] * n})["measures"][0]
    assert on["chance"] == 0.5
    assert beyond["bound"] is None and beyond["range_at_level"] is None, "read by its signs: no posterior bound"


@pytest.mark.parametrize("n, level, decision", [(4, 0.99, "keep"), (6, 0.99, "keep"), (7, 0.99, "use"),
                                                (7, 0.994, "keep"), (8, 0.994, "use")])
def test_how_many_held_back_cases_that_tie_a_use_needs(n, level, decision):
    assert of_gains([measure("rate")], {"rate": [0.01] * n}, level=level)["decision"] == decision


def test_gains_that_tie_short_of_the_line_say_worse_from_five_cases():
    assert of_gains([measure("rate")], {"rate": [-0.01] * 4})["decision"] == "keep", "1/16 is above 5 %"
    assert of_gains([measure("rate")], {"rate": [-0.01] * 5})["decision"] == "worse", "1/32"


@pytest.mark.parametrize("allowed", ["3 %", 3.0])
def test_a_measure_that_may_lose_ties_against_minus_its_allowance(allowed):
    """In percent, a relative allowance and an absolute one on a start of 100 on every case are both 3 %."""
    def cost(mine: float) -> dict:
        return judged([measure("cost", "may_lose", allowed)], {"cost": [(100.0, mine)] * 4})["measures"][0]

    assert cost(102.0)["chance"] == 1 - 1 / 16, "a loss of 2 % on every case: beyond minus 3 %"
    assert cost(104.0)["chance"] == 1 / 16, "a loss of 4 % on every case: short of it"
    assert cost(103.0)["chance"] == 0.5, "exactly 3 %: on the line"
    assert cost(99.0)["chance"] == 1 - 1 / 16, "a gain ties too"


def test_a_measure_compared_as_a_difference_ties_in_its_own_units():
    """One more late delivery on every case, from a start of 0, 2, 4 and 6 (mean 3): compared as a difference."""
    given = {"late": [(0.0, 1.0), (2.0, 3.0), (4.0, 5.0), (6.0, 7.0)]}

    def late(*args) -> dict:
        return judged([measure("late", *args)], given)["measures"][0]

    assert late()["unit"] == "absolute" and late()["chance"] == 1 / 16
    assert late("may_lose", 2.0)["chance"] == 1 - 1 / 16 and late("may_lose", 1.0)["chance"] == 0.5
    assert late("may_lose", "50 %")["chance"] == 1 - 1 / 16, "50 % of a mean of 3 is 1.5"
    assert late("may_lose", "20 %")["chance"] == 1 / 16, "0.6"


def test_ties_hold_across_the_runs_of_each_case():
    """A deterministic program repeats each case's result on every run: more runs leave the n cases tied."""
    got = judged([measure("rate")], {"rate": [(100.0, 103.0)] * 4}, seeds=(0, 1, 2))
    assert got["measures"][0]["chance"] == 1 - 1 / 16 and got["measures"][0]["tied"] is True


def test_gains_that_tie_in_part_are_read_by_their_signs():
    """J1 (a): two equal per-case gains are enough. All four beyond 0: only 1 of 16 sign patterns sums as high."""
    got = of_gains([measure("rate")], {"rate": [0.01, 0.01, 0.01, 0.0101]})["measures"][0]
    assert got["tied"] is False and got["by_signs"] is True and got["chance"] == 1 - 1 / 16
    alone = of_gains([measure("rate")], {"rate": [0.01, 0.011, 0.012, 0.0101]})["measures"][0]
    assert alone["by_signs"] is False and alone["quantum"] is None and alone["chance"] > 0.999, "continuous: the posterior"


@pytest.mark.parametrize("values, step", [
    ([4.0, 5.0, 6.0, 7.0], 1.0), ([1.5, 2.0, 3.5], 0.5), ([0.25, 0.75, 1.25], 0.5), ([10.0, 20.0, 40.0], 10.0),
    ([123.45, 117.28, 100.0], 0.01), ([7.0, 7.0, 7.0], None), ([1e-7, 2e-7], None),
    ([100 * math.exp(0.013), 100 * math.exp(-0.02)], None), ([-3.0, 0.0, 6.0], 3.0)])
def test_the_quantum_of_a_measure_is_the_step_its_values_are_whole_numbers_of(values, step):
    from evolvekit.confirm import quantum

    assert quantum(values) == (None if step is None else pytest.approx(step))


@pytest.mark.parametrize("gains, line, chance", [
    ([2, 1, 1, 1], 0, 1 - 1 / 16), ([2, 2, 1, 1], 0, 1 - 1 / 16), ([1, 1, 1, 0], 0, 1 - 2 / 16),
    ([3, 1, 1, -1], 0, 1 - 4 / 16), ([-1, -1, -1, -1], 0, 1 / 16), ([1, -1, 1, -1], 0, 0.5),
    ([2, 1, 1, 1], 1, 1 - 8 / 16), ([1, 1, 1, 1, 1, 1, 1], 0, 1 - 1 / 128), ([0.5, 0.5, 2.5], 1, 1 - 4 / 8)])
def test_the_sign_flip_chance_counts_the_sign_patterns_by_hand(gains, line, chance):
    """x = gain - line; of the 2^n sign patterns of |x|, the share below the observed sum when that is beyond
    the line, the share at or below it when it is short. [3, 1, 1, -1]: |x| 3, 1, 1, 1, sum 4; the patterns
    summing to 4 or more are +3 with at least two of the three 1s: 4 of 16. [1, 1, 1, 0]: the 0 takes either
    sign, so 2 of 16 reach 3. [2, 1, 1, 1] about 1: x = 1, 0, 0, 0, sum 1, reached by every pattern with +1:
    8 of 16. [0.5, 0.5, 2.5] about 1: |x| 0.5, 0.5, 1.5, sum 0.5: +1.5 with any signs of the two 0.5s sums to
    0.5 or more (0.5, 1.5, 1.5, 2.5), and -1.5 never does: 4 of 8."""
    from evolvekit.confirm import sign_flip_chance

    assert sign_flip_chance([float(g) for g in gains], float(line), 1.0) == pytest.approx(chance, abs=1e-12)


def test_the_sign_flip_chance_counts_by_halves_what_it_would_count_pattern_by_pattern():
    from itertools import product

    from evolvekit.confirm import sign_flip_chance

    rng = random.Random(8)
    for n in (2, 3, 5, 8, 11):
        x = [rng.choice((-3, -2, -1, 1, 2, 3)) * 0.25 for _ in range(n)]
        observed = sum(x)
        total = [sum(e * abs(v) for e, v in zip(signs, x)) for signs in product((1, -1), repeat=n)]
        if abs(observed) < 1e-9:
            continue
        want = (1 - sum(t >= observed - 1e-9 for t in total) / 2 ** n if observed > 0
                else sum(t <= observed + 1e-9 for t in total) / 2 ** n)
        assert sign_flip_chance(x, 0.0, 1.0) == pytest.approx(want, abs=1e-12), x
    many = sign_flip_chance([0.01] * 31, 0.0, 1.0)
    assert 0.9999 < many < 1.0, "beyond 30 cases the normal limit of the same counts"


def test_whole_counts_from_unequal_starts_are_read_by_their_signs():
    """J1 (b): one more on every case from starts of 4, 5, 6 and 7 is a gain of 25, 20, 16.7 and 14.3 %: no tie
    in percent, and the posterior would read 99.85 %. The values are whole numbers (quantum 1) and the
    per-case differences all 1, so the signs decide: 1 - 1/16."""
    given = {"rate": [(4.0, 5.0), (5.0, 6.0), (6.0, 7.0), (7.0, 8.0)]}
    row = judged([measure("rate")], given)["measures"][0]
    assert row["unit"] == "percent" and row["tied"] is False and row["quantum"] == 1.0 and row["by_signs"] is True
    assert row["chance"] == 1 - 1 / 16 == row["gain_chance"]
    assert posterior_mean_t([c["gain"] for c in row["per_case"]]).p_above(0.0) > 0.99, "what t would have said"
    two = judged([measure("rate")], {"rate": [(4.0, 6.0), (5.0, 6.0), (6.0, 8.0), (7.0, 8.0)]})["measures"][0]
    assert two["by_signs"] is True and two["chance"] == 1 - 1 / 16, "differences 2, 1, 2, 1: one step apart"
    wide = judged([measure("rate")], {"rate": [(4.0, 4.0), (5.0, 6.0), (6.0, 8.0), (7.0, 10.0)]})["measures"][0]
    assert wide["by_signs"] is False, "differences 0 to 3 span three steps, and no two gains tie: the posterior"


def test_a_measure_read_by_its_signs_has_no_posterior_bound_or_range():
    """Statistician 3, L2: eight cases from a count of 4, +1 on seven and +9 on one. Every gain is beyond 0, so
    the signs give 1 - 1/256: use. A posterior's bound (pulled below 0 by the one large case) and its range do
    not belong beside it: none is given, and the sentence says what the cases did, the smallest gain 25 %."""
    got = judged([measure("rate", unit="orders")], {"rate": [(4.0, 5.0)] * 7 + [(4.0, 13.0)]}, level=0.99)
    row = got["measures"][0]
    assert row["by_signs"] is True and row["tied"] is False and row["chance"] == 1 - 1 / 256
    assert got["decision"] == "use" and row["bound"] is None and row["range_at_level"] is None
    assert got["verdict"] == ("deliveries per hour gains at least 25.0 % on every held-back case, read by the signs of "
                              "its 8 held-back cases (least sure measure: deliveries per hour, over 99 % chance that it gains, the most 8 "
                              "held-back cases can show by their signs)")


def test_a_keep_read_by_its_signs_says_how_much_its_cases_can_show():
    """K1: +1, +1, +1 and -1 from a count of 4 (two gains tie): x = 0.223 three times and -0.288; 5 of the 16
    sign patterns sum to the observed 0.382 or more (all +, one 0.223 flipped, the 0.288 flipped), so 11/16.
    Its mean log gain 0.0954 is a gain of 10.0 %."""
    got = judged([measure("rate")], {"rate": [(4.0, 5.0)] * 3 + [(4.0, 3.0)]}, level=0.99)
    assert got["measures"][0]["chance"] == 11 / 16 and got["decision"] == "keep"
    assert got["verdict"] == ("a gain on deliveries per hour is not shown: it gains 10.0 % on average over its 4 "
                              "held-back cases, read by their signs (69 % chance that it gains, where 4 held-back cases can show at "
                              "most 94 % by their signs)")


def test_an_absolute_allowance_is_said_in_its_units_and_a_ceiling_in_its_digits():
    """Statistician 4, N3 and N2. Seven late deliveries on every case, one more on one of eight, may lose 1:
    compared in percent, but said in the allowance's own units, 0.125 on average. The one case is exactly on the
    line (a loss of 1), the seven are beyond it: 2 of the 256 sign patterns reach the observed sum, 254/256,
    short of what eight cases can show by their signs, 255/256 = 99.609 %, said "99.6 %", not "over 99 %"."""
    got = judged([measure("rate"), measure("late", "may_lose", 1.0, unit="deliveries")],
                 {"rate": GAINS_8, "late": [(7.0, 7.0)] * 7 + [(7.0, 8.0)]}, level=0.99)
    row = got["measures"][1]
    assert row["unit"] == "percent" and row["by_signs"] is True and row["chance"] == 254 / 256
    assert row["in_units"] == [0.0] * 7 + [-1.0]
    assert got["decision"] == "use" and got["read_on"] == 2
    assert got["verdict"].endswith(", and lateness loses no more than the 1 deliveries you allowed (it loses 0.125 "
                                   "deliveries on average over its 8 held-back cases, read by their signs) (least sure measure: lateness, 99 % chance that it loses no more than allowed, "
                                   "where 8 held-back cases can show at most 99.6 % by their signs)")
    every = judged([measure("rate"), measure("late", "may_lose", 3.0, unit="deliveries")],
                   {"rate": GAINS_8[:4], "late": [(7.0, 9.0)] * 4}, level=0.99)
    assert "it loses 2 deliveries on every held-back case, read by the signs of its 4 held-back cases" in every["verdict"]


def test_a_case_without_a_pair_both_sides_finished_is_not_read_by_the_signs():
    """Statistician 5, P1 and P2: eight cases, the starting point failed every run of the eighth. That case is left
    out of every measure (question A; before it, its gain was imputed, a win as large as the largest, which says
    nothing of a sign): both measures are read on the 7 cases compared, 1 - 1/128 = 99.2 %, not 1 - 1/256 = 99.6 %.
    That is a use at 99 % and a keep at 99.4 %."""
    def given(failed_candidate: bool = False) -> dict:
        rate = [[(100.0, 110.0 + i)] * 3 for i in range(7)] + [[(None, 117.0)] * 3]
        late = [[(7.0, 7.0)] * 3 for _ in range(7)] + [[(None, 7.0)] * 3]
        if failed_candidate:  # the start finishes every run, the point fails one: it failed more, never use
            rate[7], late[7] = [(100.0, 117.0)] * 3, [(7.0, 7.0)] * 3
            rate[0][1], late[0][1] = (100.0, None), (7.0, None)
        return {"rate": rate, "late": late}

    measures = [measure("rate"), measure("late", "may_lose", 1.0, unit="vehicles")]
    at_99 = compared(measures, given(), level=0.99, seeds=(0, 1, 2)).per_candidate["c"]
    rate, late = at_99["measures"]["measures"]
    # Q2: deliveries per hour gains 10 to 16 % on the seven compared cases, none alike: the imputed eighth (as large
    # as the largest, 16 %) would tie with the seventh, but a tie is looked for on the compared cases only.
    assert (rate["n"], rate["n_by_signs"], late["n"], late["n_by_signs"]) == (7, None, 7, 7)
    assert not rate["by_signs"] and late["by_signs"] and late["tied"] and late["in_units"] == [0.0] * 7
    assert rate["chance"] > late["chance"] == 1 - 1 / 128 and at_99["decision"] == "use"
    assert at_99["measures"]["verdict"].endswith(
        "lateness loses no more than the 1 vehicles you allowed (it is unchanged on every held-back case, read by the "
        "signs of its 7 held-back cases) (least sure measure: lateness, 99 % chance that it loses no more than allowed, the most 7 "
        "held-back cases can show by their signs); 1 "
        "held-back case is left out: the starting point finished none of its runs there")
    strict = compared(measures, given(), level=0.994, seeds=(0, 1, 2)).per_candidate["c"]
    assert strict["decision"] == "keep" and strict["holm"]["own"] == "use", "1 - 1/256 would have read use"
    failed = compared(measures, given(failed_candidate=True), level=0.99, seeds=(0, 1, 2)).per_candidate["c"]
    assert failed["candidate_failed_pairs"] == 1 and failed["measures"]["measures"][1]["n_by_signs"] == 8
    assert failed["decision"] == "keep" and failed["holm"]["own"] == "use"
    assert failed["measures"]["verdict"] == "passes on the results, but it failed 1 run the starting point finished"
    continuous = of_gains([measure("rate")], {"rate": GAINS})["measures"][0]
    assert continuous["n_by_signs"] is None and "compared" not in continuous["per_case"][0], "the posterior's as before"


def test_the_mean_of_a_measure_read_by_its_signs_is_of_its_compared_cases():
    """Statistician 5, Q1: counts of 10 that gain 1 on six cases and lose 1 on one; the starting point failed every
    run of an eighth, which is left out (question A). Over the seven compared cases the mean log gain is
    (6 log 1.1 + log 0.9) / 7 = 0.06664, a gain of 6.9 %; with the eighth's imputed win it would be 7.4 %."""
    given = {"rate": [[(10.0, 11.0)] * 3] * 6 + [[(10.0, 9.0)] * 3] + [[(None, 11.0)] * 3]}
    got = compared([measure("rate")], given, level=0.99, seeds=(0, 1, 2)).per_candidate["c"]["measures"]
    row = got["measures"][0]
    assert row["by_signs"] and row["n_by_signs"] == 7 and row["n"] == 7
    assert pct_from_log((6 * math.log(1.1) + math.log(0.9)) / 7, "maximize") == pytest.approx(6.89, abs=0.01)
    assert "it gains 6.9 % on average over its 7 held-back cases, read by their signs" in got["verdict"]


def test_above_thirty_cases_the_signs_are_counted_exactly():
    """K2 (statistician 3's 31 cases): gains 2 six times, 1 twelve, 0 six, -1 seven; sum 17. Counted pattern
    by pattern over the distinct sums the chance is 0.99368, a keep at 99.4 %; the normal limit said 0.99524."""
    from evolvekit.confirm import sign_flip_chance

    x = [2.0] * 6 + [1.0] * 12 + [0.0] * 6 + [-1.0] * 7
    sums = {0: 1}
    for v in x:
        moved: dict = {}
        for t, k in sums.items():
            for step in (abs(v), -abs(v)):
                moved[t + step] = moved.get(t + step, 0) + k
        sums = moved
    exact = 1 - sum(k for t, k in sums.items() if t >= sum(x)) / 2 ** len(x)
    assert exact == pytest.approx(0.99368, abs=5e-6)
    assert sign_flip_chance(x, 0.0, 1.0) == pytest.approx(exact, abs=1e-12) and exact < 0.994
    for pattern, want in (([1.0] * 22 + [0.0] * 5 + [-1.0] * 4, 0.99973), ([1.0] * 20 + [0.0] * 6 + [-1.0] * 5, 0.99796),
                          ([1.0] * 19 + [-1.0] * 9 + [0.0] * 3, 0.95642)):
        assert sign_flip_chance(pattern, 0.0, 1.0) == pytest.approx(want, abs=5e-6)


def test_the_sentence_of_gains_that_tie_says_what_every_case_did():
    keep = of_gains([measure("rate")], {"rate": [math.log(1.02)] * 4}, level=0.99)
    assert keep["verdict"] == ("a gain on deliveries per hour is not shown: it gains 2.0 % on every held-back case, read "
                               "by the signs of its 4 held-back cases (94 % chance that it gains, the most 4 held-back cases can show "
                               "by their signs)")
    use = of_gains([measure("rate")], {"rate": [math.log(1.02)] * 7}, level=0.99)
    assert use["verdict"] == ("deliveries per hour gains 2.0 % on every held-back case, read by the signs of its 7 "
                              "held-back cases (least sure measure: deliveries per hour, 99 % chance that it gains, the most 7 held-back cases "
                              "can show by their signs)")
    worse = judged([measure("cost", "may_lose", "3 %")], {"cost": [(100.0, 104.0)] * 5})
    assert worse["decision"] == "worse"
    assert worse["verdict"] == ("loses more than the 3 % you allowed on cost: it loses 4.0 % on every held-back case, "
                                "read by the signs of its 5 held-back cases (3 % chance that it loses no more than allowed, the "
                                "least 5 held-back cases can show by their signs)")
    same = judged([measure("rate"), measure("cost", "may_lose", "3 %")],
                  {"rate": [(100.0, 103.0)] * 4, "cost": [(100.0, 100.0)] * 4}, level=0.99)
    assert same["verdict"].startswith("a gain on deliveries per hour is not shown: it gains 3.0 % on every held-back "
                                      "case"), "the first of equal chances"
    unchanged = judged([measure("rate"), measure("cost", "may_lose", "3 %")],
                       {"rate": GAINS_8, "cost": [(100.0, 100.0)] * 8}, level=0.99)
    assert unchanged["decision"] == "use" and unchanged["verdict"].startswith("deliveries per hour gains at least ")
    assert (", and cost loses no more than the 3 % you allowed (it is unchanged on every held-back case, read by the "
            "signs of its 8 held-back cases) (least sure measure: cost, over 99 % chance that it loses no more than allowed") in unchanged["verdict"]
    late = judged([measure("late", unit="h")], {"late": [(0.0, -1.0), (2.0, 1.0), (4.0, 3.0), (6.0, 5.0)]})
    assert late["verdict"] == ("a gain on lateness is not shown: it gains 1 h on every held-back case, read by the signs "
                               "of its 4 held-back cases (94 % chance that it gains, the most 4 held-back cases can show by their "
                               "signs)")
    spread = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")],
                      {"rate": gains_with(0.9), "cost": [0.0] * 4}, level=0.99)
    assert spread["read_on"] == 1 and spread["verdict"] == "a gain on deliveries per hour is not shown (90 % chance that it gains)"
    gone = of_gains([measure("rate", "may_lose", "100 %")], {"rate": [0.01] * 4})
    assert gone["decision"] == "use" and gone["chance"] == 1.0, "nothing left to lose: no bound of the cases"
    assert gone["verdict"] == ("deliveries per hour loses no more than the 100 % you allowed (it gains 1.0 % on every "
                               "held-back case, read by the signs of its 4 held-back cases) (least sure measure: deliveries per hour, over 99 % chance that it loses no more than allowed)")


GAINS_8 = values([0.02, 0.03, 0.025, 0.035, 0.028, 0.022, 0.031, 0.027], "maximize")
"""Eight cases of a clear gain on a measure to raise, none alike."""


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
        assert got["measures"][0]["chance"] == got["measures"][1]["chance"] == 1 - 1 / 16 and got["read_on"] == 1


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

USE_TWO = {"rate": values([0.030, 0.028, 0.031, 0.029], "maximize"), "cost": values([0.001, 0.0, -0.001, 0.0005], "minimize")}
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


CRASHED_START = {"rate": [[(100.0, 104.3)] * 3, [(100.0, 106.1)] * 3, [(None, 107.0)] * 3]}
"""Two cases where both sides finished, and a third where the starting point failed every run (question A)."""


def test_a_case_the_starting_point_never_finished_is_left_out_of_a_pick():
    """Question A of the stage 1 review: a case where the starting point failed every run used to count as a win as
    large as the largest, and turned two cases that read keep into a use. Only cases where both sides finished at
    least one shared run are counted, so the pick reads what the two cases alone read."""
    two = compared([measure("rate")], {"rate": CRASHED_START["rate"][:2]}, level=0.994, seeds=(0, 1, 2))
    three = compared([measure("rate")], CRASHED_START, level=0.994, seeds=(0, 1, 2))
    alone, crashed = two.per_candidate["c"], three.per_candidate["c"]
    assert alone["decision"] == "keep"
    assert crashed["decision"] == "keep", "the starting point's crashes are no gain of the pick"
    row = crashed["measures"]["measures"][0]
    assert row["n"] == 2 and row["chance"] == alone["measures"]["measures"][0]["chance"]
    assert row["left_out"] == [{"instance": "i2", "why": "start"}]
    assert row["failed"] == {"candidate_failed_pairs": 0, "baseline_failed_pairs": 3}, "the failures are still counted"
    assert crashed["measures"]["left_out"] == {"start": 1, "pick": 0, "apart": 0}
    assert crashed["measures"]["verdict"] == (
        "a gain on deliveries per hour is not shown (95 % chance that it gains); 1 held-back case is left out: the starting point "
        "finished none of its runs there")


def test_a_case_the_pick_never_finished_is_left_out_and_still_holds_it_back():
    """The other side: a case where the pick failed every run is left out of the chance too, and its failed runs
    still keep it from "use" (decision 14a)."""
    given = {"rate": [[(100.0, 104.3)] * 3, [(100.0, 106.1)] * 3, [(100.0, 105.0)] * 3, [(100.0, None)] * 3]}
    result = compared([measure("rate")], given, level=0.99, seeds=(0, 1, 2)).per_candidate["c"]
    row = result["measures"]["measures"][0]
    assert row["n"] == 3 and row["left_out"] == [{"instance": "i3", "why": "pick"}]
    assert result["decision"] == "keep"
    assert result["measures"]["verdict"] == (
        "passes on the results, but it failed 3 runs the starting point finished; 1 held-back case is left out: "
        "it finished none of its runs there")


def test_cases_left_out_for_different_reasons_are_said_by_reason():
    given = {"rate": [[(100.0, 104.3)] * 2, [(100.0, 106.1)] * 2, [(100.0, 105.2)] * 2, [(None, 107.0)] * 2,
                      [(None, 107.0)] * 2, [(100.0, None), (None, 107.0)]]}
    measures = compared([measure("rate")], given, level=0.99, seeds=(0, 1)).per_candidate["c"]["measures"]
    assert measures["left_out"] == {"start": 2, "pick": 0, "apart": 1}
    assert measures["verdict"].endswith(
        "; 3 held-back cases are left out: on 2 the starting point finished none of its runs, on 1 the two never "
        "finished the same run")


def test_a_case_both_sides_finished_one_shared_run_of_still_counts():
    """Only a case with no shared run is left out: a pair one side failed in a case both finished counts as before."""
    given = {"rate": [[(100.0, 104.3), (None, 104.3)], [(100.0, 106.1)] * 2, [(100.0, 105.2)] * 2]}
    measures = compared([measure("rate")], given, level=0.99, seeds=(0, 1)).per_candidate["c"]["measures"]
    row = measures["measures"][0]
    assert row["n"] == 3 and row["left_out"] == [] and row["failed"]["baseline_failed_pairs"] == 1
    assert measures["left_out"] == {"start": 0, "pick": 0, "apart": 0} and "left out" not in measures["verdict"]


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
    # Eight cases that tie at no loss: 1 - 1/256 of losing no more than 3 %, above the level (C1).
    allowed = compared([measure("cost", "may_lose", "3 %")], {"cost": [(7.0, 7.0)] * 8}).per_candidate["c"]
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


def _at_least(worst_pct: float, direction: str, spread: float = 0.002, level: float = LEVEL) -> list[float]:
    """Four gains whose bound at `level` -- the 1 - level quantile of the posterior of their mean, Student's t
    with 3 df around their mean, scale sd / 2 -- is that percentage: the mean is the bound plus t_3(level) scales."""
    shape = [-spread, -spread / 2, spread / 2, spread]
    goal = -math.log(1 - worst_pct / 100) if direction == "minimize" else math.log(1 + worst_pct / 100)
    assert pct_from_log(goal, direction) == pytest.approx(worst_pct)
    return [goal + t_quantile(level, 3) * statistics.stdev(shape) / 2 + x for x in shape]


def test_the_sentence_of_a_use():
    good = _at_least(2.1, "maximize")
    cost = gains_with(0.99, at=-M)
    got = of_gains([measure("cost", "may_lose", "3 %"), measure("rate")], {"rate": good, "cost": cost})
    assert got["decision"] == "use"
    assert got["verdict"] == ("deliveries per hour gains at least 2.1 %, and cost loses no more than the 3 % you allowed "
                              "(least sure measure: cost, 99 % chance that it loses no more than allowed)"), "the measure that must gain first"
    got = of_gains([measure("rate")], {"rate": good})
    assert got["verdict"] == "deliveries per hour gains at least 2.1 % (least sure measure: deliveries per hour, over 99 % chance that it gains)"
    got = of_gains([measure("rate"), measure("cost", "may_lose", "2.5 %"), measure("late")],
                   {"rate": good, "cost": GAINS, "late": _at_least(0.6, "minimize")})
    assert got["verdict"] == ("deliveries per hour gains at least 2.1 %, lateness gains at least 0.6 %, and cost loses no "
                              "more than the 2.5 % you allowed (least sure measure: lateness, over 99 % chance that it gains)")


@pytest.mark.parametrize("worst, words", [
    (0.04, "gains (by its 98.33 % bound less than 0.1 %)"), (0.06, "gains at least 0.1 %"),
    (0.14, "gains at least 0.1 %"), (12.0, "gains at least 12.0 %")])
def test_a_bound_never_reads_at_least_0(worst, words):
    got = of_gains([measure("rate")], {"rate": _at_least(worst, "maximize", 1e-5)})
    assert got["verdict"] == f"deliveries per hour {words} (least sure measure: deliveries per hour, over 99 % chance that it gains)"


def test_the_bound_beside_a_pick_s_chance_is_at_its_own_level():
    """Statistician 1, I1. Per-case gains of 2, 3.5, 3 and 2.5 % on a measure to raise: log gains with mean
    0.027114 and sd 0.0062824, so scale 0.0031412 on 3 df. At 99 % the bound is the mean less t_3(0.99) =
    4.5407 scales, 0.012851, a gain of 1.29 %; the 95 % bound (t_3(0.95) = 2.3534) would be 0.019721, 1.99 %.
    The chance of a gain is far above both levels."""
    d = [math.log(1 + p / 100) for p in (2.0, 3.5, 3.0, 2.5)]
    post = posterior_mean_t(d)
    assert post.mu == pytest.approx(0.027114, abs=1e-6) and post.scale == pytest.approx(0.0031412, abs=1e-7)
    assert pct_from_log(post.mu - 4.5407 * post.scale, "maximize") == pytest.approx(1.2934, abs=1e-3)
    at_99 = of_gains([measure("rate")], {"rate": d}, level=0.99)
    assert at_99["measures"][0]["bound"] == pytest.approx(1.2934, abs=1e-3)
    assert at_99["verdict"] == "deliveries per hour gains at least 1.3 % (least sure measure: deliveries per hour, over 99 % chance that it gains)"
    assert at_99["measures"][0]["worst"] == pytest.approx(1.9917, abs=1e-3), "the 90 % range's low end stays"
    at_95 = of_gains([measure("rate")], {"rate": d}, level=0.95)
    assert at_95["verdict"] == "deliveries per hour gains at least 2.0 % (least sure measure: deliveries per hour, over 99 % chance that it gains)"


@pytest.mark.parametrize("worst, unit, words", [(0.4, "h", "0.4 h"), (0.4321, "h", "0.43 h"), (1234.0, "min", "1200 min"),
                                                (0.00321, "", "0.0032")])
def test_a_bound_in_the_measures_own_units_has_two_significant_digits(worst, unit, words):
    shape = [x * (1.0 if worst >= 0.01 else 1e-4) for x in (-0.01, -0.005, 0.005, 0.01)]
    d = [worst + t_quantile(LEVEL, 3) * statistics.stdev(shape) / 2 + x for x in shape]
    given = {"late": [(0.0, -d[0])] + [(50.0, 50.0 - x) for x in d[1:]]}
    got = judged([measure("late", unit=unit)], given)
    assert got["measures"][0]["unit"] == "absolute"
    assert got["verdict"] == f"lateness gains at least {words} (least sure measure: lateness, over 99 % chance that it gains)"


def test_the_sentence_of_a_keep_names_the_measure_it_is_read_on():
    got = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")],
                   {"rate": GAINS, "cost": gains_with(0.91, at=-M)})
    assert got["decision"] == "keep"
    assert got["verdict"] == "a loss of more than 3 % on cost is not ruled out (91 % chance that it loses no more than allowed)"
    got = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")], {"rate": gains_with(0.91), "cost": GAINS})
    assert got["verdict"] == "a gain on deliveries per hour is not shown (91 % chance that it gains)"
    near = of_gains([measure("rate")], {"rate": gains_with(0.98331)})
    assert near["decision"] == "keep" and near["verdict"].endswith("is not shown (98 % chance that it gains)"), "on its own side of the level"
    half = judged([measure("late", "may_lose", 0.5, unit="h")],
                  {"late": [(0.0, 0.2), (8.0, 8.9), (12.0, 12.0), (20.0, 20.4)]})
    assert half["verdict"].startswith("a loss of more than 0.5 h on lateness is not ruled out (")


def test_the_sentence_of_a_worse_says_which_kind():
    got = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")], {"rate": gains_with(0.01), "cost": GAINS})
    assert got["decision"] == "worse" and got["verdict"] == "loses on deliveries per hour (1 % chance that it gains)"
    got = of_gains([measure("rate"), measure("cost", "may_lose", "3 %")], {"rate": GAINS, "cost": gains_with(0.01, at=-M)})
    assert got["decision"] == "worse"
    assert got["verdict"] == "loses more than the 3 % you allowed on cost (1 % chance that it loses no more than allowed)"
    got = of_gains([measure("rate")], {"rate": gains_with(0.001)})
    assert got["verdict"] == "loses on deliveries per hour (less than 1 % chance that it gains)"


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
    assert rows[0].startswith("| deliveries per hour (maximize) | must improve | 100 | +") and rows[0].endswith("% | yes |")
    assert rows[1].startswith("| cost (minimize) | may worsen by up to 3 % | 100 | ") and rows[1].endswith("| yes |")
    assert rows[2].startswith("| lateness (minimize) | only shown | 10 h | -0.3 h | [") and rows[2].endswith("| – | no |")
    assert page.count("**") == 2, "one bold answer"
    assert f"{OBJECTIVE_ALONE[:1].upper()}{OBJECTIVE_ALONE[1:]}: mean improvement" in page
    assert "Probably better" not in page and "probably better" not in page


def test_the_page_of_a_pick_its_level_holds_back_says_so_and_compares_no_picks():
    gains = {"rate": gains_with(0.97), "cost": gains_with(0.999)}
    comparison = compared([measure("rate"), measure("cost")], {k: values(d, DIRECTIONS[k]) for k, d in gains.items()})
    page = render_markdown(comparison)
    assert "**Keep: a gain on deliveries per hour is not shown (97 % chance that it gains).**" in page
    assert ("As the only check of the study, at 95 %, its chances would pass; as one of the 3 points that may be "
            "checked they do not.") in page
    assert "Holm" not in page and "Chosen among" not in page and "picks" not in page
    answer = page[page.index("### Measure by measure"):page.index("The objective alone")]
    assert "better" not in answer.replace("positive is better", "") and "Use" not in answer
    worse = compared([measure("rate")], {"rate": values(gains_with(0.01), "maximize")})
    assert "**Worse: loses on deliveries per hour (1 % chance that it gains).**" in render_markdown(worse)
    assert "As the only check" not in render_markdown(worse)


def test_the_page_has_its_answer_also_where_the_objective_has_no_number():
    """Every value of the first measure is 0: no log ratio, so its own summary is empty, and the measures still answer."""
    given = {"late": [(0.0, 0.1), (0.0, -0.2), (0.0, -1.0), (0.0, 0.05)], "rate": USE_TWO["rate"]}
    comparison = compared([measure("late", "may_lose", 2.0), measure("rate")], given)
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
    """And no certainty either (C1): eight cases that tie read 1 - 1/256 on both measures."""
    got = judged([measure("rate"), measure("cost", "may_lose", "3 %")],
                 {"rate": [(100.0, 103.0)] * 8, "cost": [(100.0, 100.0)] * 8})
    assert got["decision"] == "use" and got["chance"] == 1 - 1 / 256
    assert "over 99 % chance that it gains, the most 8 held-back cases can show" in got["verdict"]
    assert statistics.stdev([c["gain"] for c in got["measures"][0]["per_case"]]) == 0.0


# -- declared before it runs, its start runs shared --------------------------------

# Each run keeps a copy of the check's file as it found it (`label.txt` names the check).
SOLVER = """
import argparse, json, pathlib, random, sys
p = argparse.ArgumentParser()
p.add_argument("--instance"); p.add_argument("--seed", type=int); p.add_argument("--x", type=float)
p.add_argument("--mode", default="std")
a = p.parse_args()
label = pathlib.Path("label.txt")
if label.exists():
    found = pathlib.Path("run", "confirm", label.read_text(), "comparison.json")
    name = "%s-%d-%s.json" % (a.instance, a.seed, a.x)
    pathlib.Path("seen", name).write_text(found.read_text() if found.exists() else "null")
if a.mode == "crash" and a.instance == "medium" and a.seed == 1002:
    sys.exit(7)
noise = random.Random("%s/%d/%s" % (a.instance, a.seed, a.x)).gauss(0, 0.001)
scale = {"small": 100.0, "medium": 1000.0, "large": 10000.0}[a.instance]
print(json.dumps({"cost": scale * (1 + a.x) * (1 + noise), "rate": scale / (1 + a.x) * (1 + noise)}))
"""
PICKED, OTHER = "g003-c0012", "g004-c0020"


def _study(tmp_path: Path, *, mode: str = "std", score: dict | None = None) -> tuple[Config, Path]:
    """A run directory by hand, its goal a trade-off: the seed and two points, one 5 % and one 3 % off."""
    (tmp_path / "solver.py").write_text(SOLVER, encoding="utf-8")
    (tmp_path / "seen").mkdir()
    goal = [{"kpi": "cost", "direction": "minimize"}, {"kpi": "rate", "direction": "maximize"}]
    raw = {
        "problem": {"parameters": {
            "x": {"type": "float", "low": -0.5, "high": 0.5, "default": 0.0},
            "mode": {"type": "choice", "choices": ["std", "crash"], "default": "std", "flag": "--mode"}}},
        "evaluate": {
            "stages": [{"id": "static", "kind": "builtin-static"},
                       {"id": "full", "kind": "command", "kpis_from": "stdout", "timeout": 60,
                        "instances": ["small", "medium", "large"], "workers": 2,
                        "command": "{python} solver.py --instance {instance} --seed {seed} {params}"}],
            "score": score or {"measures": goal}},
        "search": {"operators": {"param_lhs": 1.0}},
    }
    path = tmp_path / "evolvekit.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    config = load_config(path)
    space, run_dir = config.problem.parameters, tmp_path / "run"
    run_dir.mkdir()
    with (run_dir / "runs.jsonl").open("w", encoding="utf-8") as handle:
        for generation, (cid, operator, changed) in enumerate([
                ("g000-c0001", "human-seed", {}), (PICKED, "param_local", {"x": -0.05, "mode": mode}),
                (OTHER, "param_local", {"x": -0.03})]):
            params = {**space.defaults(), **changed}
            handle.write(json.dumps({"id": cid, "generation": generation, "operator": operator, "score": float(generation),
                                     "params": params, "block": space.render_block(params), "rejected": False,
                                     "competes": True, "stages_reached": ["static", "full"]}) + "\n")
    return config, run_dir


ROLES = [measure("cost"), measure("rate", "may_lose", "3 %")]
FIXED = "^this check's roles were fixed when it started$"


def _declared(config: Config, run_dir: Path, label: str, picked: dict | None = None) -> Path:
    stage = config.final_stage
    return declare(run_dir, Comparison(
        label=label, objective="cost", direction="minimize", stage=stage.id, seeds=[1001],
        instances=list(stage.instance_names()), baseline_id="g000-c0001", candidates=[PICKED], measures=ROLES,
        pick=picked or pick(cid=PICKED), per_candidate={PICKED: {"summary": {}}}))


def _check(config: Config, run_dir: Path, label: str, seeds, cid: str = PICKED, roles=ROLES, **kwargs) -> Comparison:
    return confirm(config, run_dir, seeds=list(seeds), candidates=cid, label=label, measures=roles,
                   cache_dir=run_dir / "confirm" / "picks" / "cache", log=lambda m: None,
                   **{"pick": pick(cid=cid), **kwargs})


def _path(run_dir: Path, label: str) -> Path:
    return run_dir / "confirm" / label / "comparison.json"


def _document(comparison: Comparison) -> dict:
    return json.loads(json.dumps(comparison.to_json()))


def test_the_roles_are_in_the_file_before_the_first_held_back_run(tmp_path):
    config, run_dir = _study(tmp_path)
    (tmp_path / "label.txt").write_text("pick-1", encoding="utf-8")
    assert _declared(config, run_dir, "pick-1") == _path(run_dir, "pick-1")
    written = json.loads(_path(run_dir, "pick-1").read_text(encoding="utf-8"))
    assert (written["seeds"], written["looks"], written["per_candidate"]) == ([], 0, {})
    assert written["measures"] == ROLES and written["pick"] == pick(cid=PICKED)
    comparison = _check(config, run_dir, "pick-1", [1001, 1003])
    seen = [json.loads(f.read_text(encoding="utf-8")) for f in (tmp_path / "seen").iterdir()]
    assert len(seen) == 2 * 3 * 2 and all(s == written for s in seen), "every run found the file as it was declared"
    assert (comparison.looks, comparison.objective, comparison.direction, comparison.levels) == (1, "cost", "minimize", [])
    result = comparison.per_candidate[PICKED]
    assert result["decision"] == "use" and [r["kpi"] for r in result["measures"]["measures"]] == ["cost", "rate"]
    assert json.loads(_path(run_dir, "pick-1").read_text(encoding="utf-8")) == _document(comparison)
    page = (run_dir / "confirm" / "pick-1" / "comparison.md").read_text(encoding="utf-8")
    assert "**Use: cost gains at least" in page


def test_a_check_goes_by_its_first_judged_measure_not_by_the_configs(tmp_path):
    config, run_dir = _study(tmp_path)
    comparison = _check(config, run_dir, "pick-1", [1001], roles=[measure("cost", "report"), measure("rate")])
    assert (comparison.objective, comparison.direction) == ("rate", "maximize")
    assert [r["kpi"] for r in comparison.per_candidate[PICKED]["measures"]["measures"]] == ["rate", "cost"]


def test_a_check_with_roles_has_no_levels(tmp_path):
    """One of them decides: the roles."""
    config, run_dir = _study(tmp_path, score={"levels": [
        {"kpi": "cost", "direction": "minimize", "tolerance": 0.01, "relative": True},
        {"kpi": "rate", "direction": "maximize"}]})
    comparison = _check(config, run_dir, "pick-1", [1001])
    assert config.evaluate.score.levels and comparison.levels == []
    assert "levels" not in comparison.per_candidate[PICKED] and comparison.per_candidate[PICKED]["decision"] == "use"


def test_a_read_of_a_pick_is_another_one_exactly_with_other_seeds(tmp_path):
    config, run_dir = _study(tmp_path)
    _declared(config, run_dir, "pick-1")
    assert _check(config, run_dir, "pick-1", [1001, 1003]).looks == 1
    same = _check(config, run_dir, "pick-1", [1003, 1001])
    assert same.looks == 1 and all(r["cached"] for r in same.runs)
    more = _check(config, run_dir, "pick-1", [1001, 1003, 1004])
    assert more.looks == 2 == json.loads(_path(run_dir, "pick-1").read_text(encoding="utf-8"))["looks"]
    assert _check(config, run_dir, "pick-1", [1001, 1003, 1004]).looks == 2
    # All of its runs may be in the cache the picks share: other seeds are another read all the same.
    _declared(config, run_dir, "pick-2")
    assert _check(config, run_dir, "pick-2", [1001]).looks == 1
    again = _check(config, run_dir, "pick-2", [1001, 1003])
    assert all(r["cached"] for r in again.runs) and again.looks == 2


def test_a_failed_run_that_ran_again_is_no_other_read(tmp_path):
    config, run_dir = _study(tmp_path, mode="crash")
    first = _check(config, run_dir, "pick-1", [1001, 1002])
    again = _check(config, run_dir, "pick-1", [1001, 1002])
    assert not all(r["cached"] for r in again.runs), "the cache keeps finished runs only"
    assert first.looks == again.looks == 1


def test_the_reads_of_a_pick_go_on_when_the_starting_point_has_another_id(tmp_path):
    """The check is the same as long as its roles and its pick are: its reads never start again."""
    config, run_dir = _study(tmp_path)
    _check(config, run_dir, "pick-1", [1001])
    stored = json.loads(_path(run_dir, "pick-1").read_text(encoding="utf-8"))
    _path(run_dir, "pick-1").write_text(json.dumps({**stored, "baseline_id": "g000-c0000"}), encoding="utf-8")
    assert _check(config, run_dir, "pick-1", [1001, 1003]).looks == 2


def test_other_roles_are_refused(tmp_path):
    config, run_dir = _study(tmp_path)
    (tmp_path / "label.txt").write_text("pick-1", encoding="utf-8")
    _declared(config, run_dir, "pick-1")
    before = _path(run_dir, "pick-1").read_bytes()
    others = [{"roles": [ROLES[0], measure("rate", "may_lose", "3.5 %")]}, {"roles": ROLES[:1]}, {"roles": ROLES[::-1]},
              {"pick": pick(0.99, PICKED)}, {"pick": {**pick(cid=PICKED), "n": 2}}]
    for other in others:
        with pytest.raises(ValueError, match=FIXED):
            _check(config, run_dir, "pick-1", [1001], **other)
    with pytest.raises(ValueError, match=FIXED):
        _declared(config, run_dir, "pick-1", pick(0.95, PICKED))
    assert not list((tmp_path / "seen").iterdir()) and _path(run_dir, "pick-1").read_bytes() == before
    assert [f.name for f in _path(run_dir, "pick-1").parent.iterdir()] == ["comparison.json"], "nothing else is written"
    _check(config, run_dir, "pick-1", [1001])
    for other in others:
        with pytest.raises(ValueError, match=FIXED):
            _check(config, run_dir, "pick-1", [1001, 1003], **other)


def test_a_check_is_not_declared_over_one_that_was_read(tmp_path):
    config, run_dir = _study(tmp_path)
    _declared(config, run_dir, "pick-1")
    _declared(config, run_dir, "pick-1")  # nothing was read yet
    _check(config, run_dir, "pick-1", [1001])
    before = _path(run_dir, "pick-1").read_bytes()
    with pytest.raises(ValueError, match="was read already"):
        _declared(config, run_dir, "pick-1")
    assert _path(run_dir, "pick-1").read_bytes() == before


def test_a_check_whose_file_cannot_be_read_is_refused(tmp_path):
    config, run_dir = _study(tmp_path)
    _declared(config, run_dir, "pick-1").write_text('{"measures": [', encoding="utf-8")
    for call in (lambda: _check(config, run_dir, "pick-1", [1001]), lambda: _declared(config, run_dir, "pick-1")):
        with pytest.raises(ValueError, match="cannot be read, so the roles"):
            call()
    assert _path(run_dir, "pick-1").read_text(encoding="utf-8") == '{"measures": ['


def test_a_comparison_of_one_measure_and_a_picks_do_not_write_over_each_other(tmp_path):
    config, run_dir = _study(tmp_path, score={"objective": "cost", "direction": "minimize"})
    _declared(config, run_dir, "pick-1")
    with pytest.raises(ValueError, match=FIXED):
        confirm(config, run_dir, seeds=[1001], candidates=PICKED, label="pick-1", log=lambda m: None)
    confirm(config, run_dir, seeds=[1001], candidates=PICKED, label="final", log=lambda m: None)
    assert len(list((run_dir / "confirm" / "final" / "work" / "cache").glob("*.json"))) == 2 * 3, "a cache of its own"
    with pytest.raises(ValueError, match=FIXED):
        _check(config, run_dir, "final", [1001])


def test_what_is_no_check_of_one_point_with_roles_is_refused(tmp_path):
    config, run_dir = _study(tmp_path)
    given = {"seeds": [1001], "label": "pick-1", "log": lambda m: None}
    roles = {"measures": ROLES, "pick": pick(cid=PICKED)}
    with pytest.raises(ValueError, match="this run's goal is a trade-off"):
        confirm(config, run_dir, candidates=PICKED, **given)
    for candidates in (f"{PICKED},{OTHER}", "best", "top:1"):
        with pytest.raises(ValueError, match="one point, by its id"):
            confirm(config, run_dir, candidates=candidates, **roles, **given)
    with pytest.raises(ValueError, match="one point, by its id"):
        confirm(config, run_dir, candidates=PICKED, family=True, **roles, **given)
    with pytest.raises(ValueError, match="both the measures and the pick"):
        confirm(config, run_dir, candidates=PICKED, measures=ROLES, **given)
    with pytest.raises(ValueError, match="this run's goal is a trade-off"):
        confirm(config, run_dir, candidates=PICKED, pick=pick(cid=PICKED), **given)
    with pytest.raises(ValueError, match="at least one judged measure must gain"):
        confirm(config, run_dir, candidates=PICKED, **{**roles, "measures": [ROLES[1], measure("cost", "report")]}, **given)
    assert not (run_dir / "confirm").exists()


def test_the_starting_points_runs_are_shared_between_two_picks(tmp_path):
    config, run_dir = _study(tmp_path)
    first = _check(config, run_dir, "pick-1", [1001, 1003])
    assert not any(r["cached"] for r in first.runs)
    second = _check(config, run_dir, "pick-2", [1001, 1003], cid=OTHER)
    start = [r for r in second.runs if r["configuration"] == BASELINE]
    assert len(start) == 3 * 2 and all(r["cached"] for r in start) and second.looks == 1
    assert not any(r["cached"] for r in second.runs if r["configuration"] == OTHER)
    assert not (run_dir / "confirm" / "pick-1" / "work" / "cache").exists()


def test_runs_are_complete_when_each_planned_one_is_there_finished_or_failed():
    runs = [{"configuration": who, "instance": i, "seed": s, "ok": who == "c" or s == 1, "kpis": {}}
            for who in (BASELINE, "c") for i in ("a", "b") for s in (1, 2)]
    planned = {"configurations": [BASELINE, "c"], "instances": ["a", "b"], "seeds": [1, 2]}
    assert complete_runs(runs, **planned) is True
    assert not any(complete_runs(runs[:k] + runs[k + 1:], **planned) for k in range(len(runs)))
    assert complete_runs(runs, **{**planned, "seeds": [1]}) is True
    assert complete_runs(runs, **{**planned, "seeds": [1, 2, 3]}) is False
    assert complete_runs(runs, **{**planned, "seeds": []}) is False and complete_runs([], **planned) is False


def test_a_read_of_stored_runs_is_the_read_they_were_made_for(tmp_path):
    """No process and no cache: a run that failed stays failed, though it would run now."""
    config, run_dir = _study(tmp_path, mode="crash")
    first = _check(config, run_dir, "pick-1", [1001, 1002, 1003])
    assert first.per_candidate[PICKED]["candidate_failed_pairs"] == 1 and first.per_candidate[PICKED]["decision"] == "keep"
    shutil.rmtree(run_dir / "confirm" / "picks")
    (tmp_path / "solver.py").unlink()
    folder = _path(run_dir, "pick-1").parent
    before = {f: f.read_bytes() for f in folder.iterdir() if f.is_file()}
    again = read_again(_path(run_dir, "pick-1"), label="pick-1", measures=ROLES, pick=pick(cid=PICKED))
    assert again.per_candidate[PICKED]["candidate_failed_pairs"] == 1
    assert _document(again) == json.loads(_path(run_dir, "pick-1").read_text(encoding="utf-8"))
    assert {f: f.read_bytes() for f in folder.iterdir() if f.is_file()} == before, "nothing is written"


def test_stored_runs_are_read_under_other_roles(tmp_path):
    config, run_dir = _study(tmp_path)
    first = _check(config, run_dir, "pick-1", [1001, 1003])
    other = read_again(_path(run_dir, "pick-1"), label="pick-2", pick={**pick(0.99, PICKED), "n": 2, "ordinal": 2},
                       measures=[measure("rate"), measure("cost", "may_lose", "1 %")])
    assert (other.label, other.looks, other.seeds) == ("pick-2", 1, [1001, 1003])
    assert (other.objective, other.direction) == ("rate", "maximize")
    assert (other.stage, other.instances, other.baseline_id, other.candidates) == (
        first.stage, first.instances, first.baseline_id, first.candidates)
    result = other.per_candidate[PICKED]
    assert result["measures"]["level"] == 0.99 == result["holm"]["level"] and result["decision"] == "use"
    assert result["measures"]["verdict"].startswith("deliveries per hour gains at least")


def test_stored_runs_of_a_second_read_are_read_at_the_seeds_wanted(tmp_path):
    """A kill between `results.json` and `comparison.json`: the runs are read 2's, the file read 1's."""
    config, run_dir = _study(tmp_path, mode="crash")
    _check(config, run_dir, "pick-1", [1001, 1003])
    stored = _path(run_dir, "pick-1")
    read_one = stored.read_bytes()
    second = _check(config, run_dir, "pick-1", [1001, 1003, 1002])
    stored.write_bytes(read_one)
    given = {"label": "pick-1", "measures": ROLES, "pick": pick(cid=PICKED)}
    one = read_again(stored, seeds=[1001, 1003], **given)
    assert _document(one) == json.loads(read_one)
    assert one.per_candidate[PICKED]["failed_runs"] == 0, "the failed run is of a seed that is not read"
    two = read_again(stored, seeds=[1001, 1003, 1002], looks=2, **given)
    assert _document(two) == _document(second) and two.looks == 2
    assert two.per_candidate[PICKED]["failed_runs"] == 1
    assert read_again(stored, **given).seeds == [1001, 1003, 1002], "without seeds: those of the stored runs"
    with pytest.raises(ValueError, match="does not hold every run"):
        read_again(stored, seeds=[1001, 1003, 1004], **given)


# -- a pick's check is of its point, on its cases ------------------------------------


def _files(run_dir: Path) -> dict:
    return {f.relative_to(run_dir).as_posix(): f.read_bytes() for f in run_dir.rglob("*") if f.is_file()}


def test_a_check_is_of_the_point_of_its_pick(tmp_path):
    config, run_dir = _study(tmp_path)
    _declared(config, run_dir, "pick-1")
    before = _files(run_dir)
    for candidates in (OTHER, "", " "):
        with pytest.raises(ValueError, match="one point, by its id"):
            _check(config, run_dir, "pick-1", [1001], cid=candidates, pick=pick(cid=PICKED))
    with pytest.raises(ValueError, match="one point, by its id"):
        _declared(config, run_dir, "pick-2", pick(cid=OTHER))
    with pytest.raises(ValueError, match=FIXED):
        _check(config, run_dir, "pick-1", [1001], cid=OTHER)
    assert _files(run_dir) == before


def test_a_check_declared_for_another_point_is_refused(tmp_path):
    """The stored file's own candidates, whatever its pick says."""
    config, run_dir = _study(tmp_path)
    path = _declared(config, run_dir, "pick-1")
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "candidates": [OTHER]}), encoding="utf-8")
    before = _files(run_dir)
    for call in (lambda: _check(config, run_dir, "pick-1", [1001]), lambda: _declared(config, run_dir, "pick-1")):
        with pytest.raises(ValueError, match="^this check was declared for another point$"):
            call()
    assert _files(run_dir) == before


def test_a_check_is_on_the_held_back_cases_it_was_declared_for(tmp_path):
    """At the same seeds other cases would be another answer that counts as no other read."""
    config, run_dir = _study(tmp_path)
    said = "^this check was declared for other held-back cases$"
    path = _declared(config, run_dir, "pick-1")
    declared = comparison_of(json.loads(path.read_text(encoding="utf-8")))
    declared.instances = declared.instances[:2]
    with pytest.raises(ValueError, match=said):
        declare(run_dir, declared)
    with pytest.raises(ValueError, match=said):
        _check(config, run_dir, "pick-1", [1001, 1003], instances=["small", "medium"])
    assert _check(config, run_dir, "pick-1", [1001, 1003]).looks == 1
    before = _files(run_dir)
    for cases in (["small", "medium"], ["small", "medium", "other"]):
        for seeds in ([1001, 1003], [1001, 1003, 1004]):
            with pytest.raises(ValueError, match=said):
                _check(config, run_dir, "pick-1", seeds, instances=cases)
    assert _files(run_dir) == before and json.loads(path.read_text(encoding="utf-8"))["looks"] == 1
    assert _check(config, run_dir, "pick-1", [1001, 1003], instances=["large", "small", "medium"]).looks == 1, "in any order"


def test_a_case_given_twice_is_not_the_check_that_was_declared(tmp_path):
    """Counted twice, one case would weigh double in the answer."""
    config, run_dir = _study(tmp_path)
    path = _declared(config, run_dir, "pick-1")
    before = _files(run_dir)
    for cases in (["small", "medium", "large", "large"], ["small", "medium", "medium"]):
        with pytest.raises(ValueError, match="^this check was declared for other held-back cases$"):
            _check(config, run_dir, "pick-1", [1001], instances=cases)
    assert _files(run_dir) == before
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")),
                                "instances": ["small", "medium", "large", "large"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="^this check was declared for other held-back cases$"):
        _check(config, run_dir, "pick-1", [1001])


def _without(entry: dict, key: str) -> dict:
    return {k: v for k, v in entry.items() if k != key}


LOSE = measure("rate", "may_lose", "3 %")
BAD_ROLES = {
    "a role of another name": ([measure("cost"), {**LOSE, "role": "may lose"}], pick(cid=PICKED), "role"),
    "no role": ([_without(measure("cost"), "role")], pick(cid=PICKED), "role"),
    "a direction of another name": ([{**measure("cost"), "direction": "lower"}], pick(cid=PICKED), "direction"),
    "no direction": ([_without(measure("cost"), "direction")], pick(cid=PICKED), "direction"),
    "no measure": ([_without(measure("cost"), "kpi")], pick(cid=PICKED), "kpi"),
    "nothing allowed": ([measure("cost"), {**LOSE, "allowed": None}], pick(cid=PICKED), "allowed"),
    "allowed a number": ([measure("cost"), {**LOSE, "allowed": 0.03}], pick(cid=PICKED), "allowed"),
    "below 0": ([measure("cost"), {**LOSE, "allowed": {"value": -0.01, "relative": True}}], pick(cid=PICKED), "allowed"),
    "no number": ([measure("cost"), {**LOSE, "allowed": {"value": math.nan, "relative": True}}], pick(cid=PICKED), "allowed"),
    "without end": ([measure("cost"), {**LOSE, "allowed": {"value": math.inf, "relative": True}}], pick(cid=PICKED), "allowed"),
    "words": ([measure("cost"), {**LOSE, "allowed": {"value": "3 %", "relative": True}}], pick(cid=PICKED), "allowed"),
    "a truth": ([measure("cost"), {**LOSE, "allowed": {"value": True, "relative": True}}], pick(cid=PICKED), "allowed"),
    "neither share nor units": ([measure("cost"), {**LOSE, "allowed": {"value": 0.03}}], pick(cid=PICKED), "allowed"),
    "all reported": ([measure("cost", "report")], pick(cid=PICKED), "must gain"),
    "none must gain": ([LOSE], pick(cid=PICKED), "must gain"),
    "no level": ([measure("cost")], _without(pick(cid=PICKED), "level"), "level"),
    "a level of no number": ([measure("cost")], pick(math.nan, PICKED), "level"),
    "a level in percent": ([measure("cost")], pick(98.3, PICKED), "level"),
    "a level of 1": ([measure("cost")], pick(1.0, PICKED), "level"),
    "a level of 0.5": ([measure("cost")], pick(0.5, PICKED), "level"),
    "no point": ([measure("cost")], _without(pick(cid=PICKED), "id"), "by its id"),
}


@pytest.mark.parametrize("name", BAD_ROLES)
def test_roles_that_say_nothing_are_refused_before_any_file(tmp_path, name):
    roles, picked, said = BAD_ROLES[name]
    config, run_dir = _study(tmp_path)
    before = _files(run_dir)
    with pytest.raises(ValueError, match=said):
        confirm(config, run_dir, seeds=[1001], candidates=PICKED, label="pick-1", measures=roles, pick=picked,
                log=lambda m: None)
    with pytest.raises(ValueError, match=said):
        declare(run_dir, Comparison(
            label="pick-1", objective="cost", direction="minimize", stage="full", seeds=[], instances=["small"],
            baseline_id="g000-c0001", candidates=[PICKED], measures=roles, pick=picked))
    assert _files(run_dir) == before


def test_stored_runs_are_read_for_roles_that_say_something_only(tmp_path):
    config, run_dir = _study(tmp_path)
    _check(config, run_dir, "pick-1", [1001, 1003])
    stored, given = _path(run_dir, "pick-1"), {"label": "pick-2", "measures": ROLES, "pick": pick(cid=PICKED)}
    for roles, picked, said in BAD_ROLES.values():
        with pytest.raises(ValueError, match=said):
            read_again(stored, **{**given, "measures": roles, "pick": picked})
    with pytest.raises(ValueError, match="one point, by its id"):
        read_again(stored, **{**given, "pick": pick(cid=OTHER)})
    with pytest.raises(ValueError, match="twice"):
        read_again(stored, seeds=[1001, 1001, 1003], **given)
    assert read_again(stored, **given).looks == 1


def test_a_loss_of_exactly_what_is_allowed_is_a_tie():
    """The bits of a logarithm are no evidence: with no spread at all and the mean on the line, neither side of it."""
    starts = (100.0, 200.0, 300.0, 70.0, 12345.678)
    for pct in (0.3, 1.0, 2.5, 3.0, 7.0):
        for kpi, sign in (("cost", 1), ("rate", -1)):
            given = {kpi: [(s, s * (1 + sign * pct / 100)) for s in starts]}
            row = judged([measure(kpi, "may_lose", f"{pct} %")], given)["measures"][0]
            assert row["chance"] == 0.5, (kpi, pct)
            for other, chance in ((pct + 0.01, 1 - 1 / 32), (pct - 0.01, 1 / 32)):  # five cases that tie (C1)
                beside = judged([measure(kpi, "may_lose", f"{other} %")], given)["measures"][0]
                assert beside["chance"] == pytest.approx(chance, abs=1e-12), (kpi, pct, other)
    level = judged([measure("late", "may_lose", 0.3)], {"late": [(0.0, 0.3), (0.1, 0.4), (1e5, 1e5 + 0.3), (7.0, 7.3)]})
    assert level["measures"][0]["chance"] == 0.5, "a plain difference"
    small = judged([measure("late", "may_lose", 1e-14)], {"late": [(0.0, 2e-14), (0.0, 2e-14)]})["measures"][0]
    assert small["chance"] == 1 / 4, "small numbers are numbers: two cases that tie short of the line"
    spread = [(100.0, 103.0), (100.0, 103.0), (100.0, 103.0 + 1e-6)]
    near = judged([measure("cost", "may_lose", "3 %")], {"cost": spread})["measures"][0]
    # Two of the three gains are the same (J1): read by their signs. x = 0, 0 and a hair short of the line: every
    # pattern with that one short reaches the observed sum, 4 of 8.
    assert near["by_signs"] is True and near["chance"] == 0.5


def test_the_points_that_may_be_checked_are_counted_once(monkeypatch):
    from evolvekit import confirm as module

    assert "(this study may check three points)" in module.pick_rule_words(0.99)
    monkeypatch.setattr(module, "PICKS_ALLOWED", 2)
    assert "(this study may check two points)" in module.pick_rule_words(0.99)
