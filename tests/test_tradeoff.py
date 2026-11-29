"""The trade-off arithmetic: gains, margins, the curve, the balance score, the area.

Numbers are derived by hand where a hand can; the rates are derived in closed
form and measured by a seeded simulation (every band is 4 SE of the simulation).
All data is made up.
"""

from __future__ import annotations

import ast
import itertools
import math
import random
from statistics import NormalDist, fmean, stdev
from types import SimpleNamespace

import pytest

from evolvekit.evaluate import tradeoff
from evolvekit.evaluate.cascade import Cascade
from evolvekit.evaluate.stages import _cv
from evolvekit.evaluate.tradeoff import (
    Measure,
    MeasureNoise,
    Start,
    area,
    area_share,
    balance_score,
    beats,
    corner,
    curve,
    gain_of,
    gains,
    margin_of,
    measure_noise,
    noise_from_rows,
    ranges,
    unit_of,
)

COST = Measure("cost", "lower", says="cost", unit="EUR", positive=True)
SPEED = Measure("speed", "higher", says="deliveries per hour", positive=True)
DRIFT = Measure("drift", "higher", says="drift")  # may be 0 or below
LATE = Measure("late", "lower", says="late stops")
START = Start("s0", {"cost": 100.0, "speed": 50.0, "drift": -20.0, "late": 0.0})
EXACT = MeasureNoise()


def flat(**margins):
    """Margins that do not depend on the run count."""
    return lambda runs: dict(margins)


# -- the module ------------------------------------------------------------


def test_the_module_imports_only_the_standard_library_s_arithmetic_and_stats():
    with open(tradeoff.__file__, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    named = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            named |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            named.add(node.module)
    assert named <= {"__future__", "math", "dataclasses", "typing", "statistics", "evolvekit.stats"}


# -- gains -----------------------------------------------------------------


def test_unit_is_log_only_for_a_positive_measure_with_a_positive_start():
    assert unit_of(COST, START) == "log"
    assert unit_of(DRIFT, START) == "absolute"  # not declared positive
    assert unit_of(Measure("drift", "higher", positive=True), START) == "absolute"  # start below 0
    assert unit_of(Measure("late", "lower", positive=True), START) == "absolute"  # start 0
    assert unit_of(Measure("absent", "lower", positive=True), START) == "absolute"
    assert unit_of(Measure("cost", "lower"), START) == "absolute"


def test_gain_by_hand_in_both_units_and_both_directions():
    assert gain_of(COST, START, 90.0) == pytest.approx(math.log(100 / 90))
    assert gain_of(COST, START, 125.0) == pytest.approx(-math.log(1.25))
    assert gain_of(SPEED, START, 60.0) == pytest.approx(math.log(1.2))
    assert gain_of(SPEED, START, 40.0) == pytest.approx(math.log(0.8))
    assert gain_of(DRIFT, START, -15.0) == 5.0
    assert gain_of(DRIFT, START, -22.5) == -2.5
    assert gain_of(LATE, START, 3.0) == -3.0
    assert gain_of(Measure("cost", "lower"), START, 90.0) == 10.0
    for measure in (COST, SPEED, DRIFT, LATE):
        assert gain_of(measure, START, START.values[measure.kpi]) == 0.0


@pytest.mark.parametrize("value", [None, math.nan, math.inf, -math.inf, "12", True])
def test_no_gain_from_a_value_that_is_no_finite_number(value):
    assert gain_of(COST, START, value) is None
    assert gain_of(DRIFT, START, value) is None


def test_no_gain_from_a_value_at_or_below_0_in_the_log_unit_only():
    assert gain_of(COST, START, 0.0) is None
    assert gain_of(COST, START, -1.0) is None
    assert gain_of(Measure("cost", "lower"), START, -1.0) == 101.0


def test_no_gain_without_a_usable_starting_value():
    assert gain_of(Measure("absent", "lower", positive=True), START, 1.0) is None
    for bad in (math.nan, math.inf, None):
        assert gain_of(COST, Start("s", {"cost": bad}), 1.0) is None


def test_no_gain_when_the_difference_overflows():
    assert gain_of(DRIFT, Start("s", {"drift": -1.7e308}), 1.7e308) is None


def test_an_unknown_direction_is_an_error_not_a_guess():
    with pytest.raises(ValueError, match="direction"):
        gain_of(Measure("cost", "minimize", positive=True), START, 1.0)


def test_gains_read_rows_as_mappings_or_objects_and_keep_the_absent_as_none():
    rows = [
        {"id": "a", "kpis": {"cost": 90.0, "drift": 0.0}},
        SimpleNamespace(id="b", kpis={"cost": -5.0, "drift": -20.0}),
        {"id": "c", "kpis": None},
    ]
    found = gains(rows, [COST, DRIFT], START)
    assert found == {
        "a": {"cost": pytest.approx(math.log(100 / 90)), "drift": 20.0},
        "b": {"cost": None, "drift": 0.0},
        "c": {"cost": None, "drift": None},
    }


def test_the_unit_never_depends_on_a_combination():
    """A combination at or below 0 has no gain in the log unit; it does not
    switch the measure, for itself or for another, to differences."""
    alone = gains([{"id": "a", "kpis": {"cost": 90.0}}], [COST], START)["a"]
    with_bad = gains([{"id": "z", "kpis": {"cost": 0.0}}, {"id": "a", "kpis": {"cost": 90.0}}], [COST], START)
    assert with_bad["a"] == alone and with_bad["z"] == {"cost": None}


# -- noise and margins -----------------------------------------------------


def t2_quantile(p: float) -> float:
    """The quantile of Student's t with 2 degrees of freedom, in closed form."""
    return (2 * p - 1) / math.sqrt(2 * p * (1 - p))


def test_margin_is_two_sd_over_root_runs():
    assert margin_of(MeasureNoise(0.3), 1) == pytest.approx(0.6)
    assert margin_of(MeasureNoise(0.3), 9) == pytest.approx(0.2)
    assert margin_of(MeasureNoise(0.3), 0) == pytest.approx(0.6)  # never a division by 0
    assert margin_of(EXACT, 1) == 0.0
    assert margin_of(MeasureNoise(0.0, 2.0), 3) == 0.0


def test_margin_at_2_df_is_the_closed_form_and_the_cascade_s():
    root2 = math.sqrt(2)
    wider = t2_quantile(NormalDist().cdf(root2)) / root2
    assert wider == pytest.approx(1.5652464, abs=1e-6)
    assert margin_of(MeasureNoise(0.5, 2.0), 1) == pytest.approx(wider, abs=1e-9)
    for runs in (1, 3):
        score_sd = 0.5 / math.sqrt(runs)
        stub = SimpleNamespace(
            config=SimpleNamespace(evaluate=SimpleNamespace(score=None)),
            noise=SimpleNamespace(score_sd=lambda key, score, seeds: score_sd, score_df=lambda key, score: 2.0),
        )
        assert margin_of(MeasureNoise(0.5, 2.0), runs) == pytest.approx(Cascade._noise_margin(stub, "full", runs))


def test_measure_noise_is_the_sd_in_the_gain_s_unit():
    sd = {"cost": 4.0, "speed": 0.0, "drift": 4.0, "late": 2.0}
    noise = measure_noise([COST, SPEED, DRIFT, LATE], START, sd=sd.__getitem__, df=lambda kpi: 5.0)
    assert noise["cost"] == MeasureNoise(0.04, 5.0)  # log: relative to 100
    assert noise["speed"].sigma == 0.0
    assert noise["drift"] == MeasureNoise(4.0, 5.0)  # absolute: as it is, whatever the start's sign
    assert noise["late"] == MeasureNoise(2.0, 5.0)
    assert measure_noise([COST], START, sd=lambda kpi: math.nan, df=lambda kpi: 5.0)["cost"].sigma == 0.0


def test_noise_from_rows_by_hand():
    rows = [{"kpi_cv": {"cost": 0.03, "drift": 0.03}}, SimpleNamespace(kpi_cv={"cost": 0.04, "drift": None}), {}]
    noise = noise_from_rows(rows, [COST, DRIFT, SPEED, LATE], START, cases=4, seeds=3)
    # 3 runs: c4² = pi / 4, so the mean of 4 cases' sds has the mean square pi/4 + (1 - pi/4)/4
    divisor = math.sqrt((1 + 3 * math.pi / 4) / 4)
    assert noise["cost"].sigma == pytest.approx(math.sqrt((0.03**2 + 0.04**2) / 2) / divisor / 2)
    assert noise["cost"].df == 2 * 2 * 4
    assert noise["drift"].sigma == pytest.approx(0.03 / divisor / 2 * 20.0)  # absolute: times |b|
    assert noise["drift"].df == 2 * 1 * 4
    assert noise["speed"] == EXACT  # no row has it


def test_noise_from_rows_says_nothing_it_cannot_know():
    rows = [{"kpi_cv": {"cost": 0.0, "late": 0.2}}]
    assert noise_from_rows(rows, [COST], START, cases=4, seeds=1)["cost"] == EXACT  # one run has no spread
    assert noise_from_rows(rows, [COST], START, cases=0, seeds=3)["cost"] == EXACT
    assert noise_from_rows(rows, [LATE], START, cases=4, seeds=3)["late"] == EXACT  # start 0: no scale
    assert noise_from_rows([], [COST], START, cases=4, seeds=3)["cost"] == EXACT
    assert noise_from_rows([{"kpi_cv": {"cost": math.nan}}], [COST], START, cases=4, seeds=3)["cost"] == EXACT
    assert noise_from_rows(rows, [COST], START, cases=4, seeds=3)["cost"].sigma == 0.0


@pytest.mark.parametrize("cases, seeds", [(1, 2), (1, 3), (3, 2), (10, 3), (10, 2), (40, 2)])
def test_noise_from_rows_gives_the_variance_of_one_run_of_the_mean(cases, seeds):
    """Cases of one size, a relative noise of 2 % on each run: the variance of
    one run of the mean is 0.02² / cases, and the estimate's mean is that,
    within 4 SE of the simulation. The two forms that are not exact are seen
    to miss: the mean cv squared as it is (36 % too low at many cases of 2
    runs), and it over c4² (57 % too high at one case of 2 runs)."""
    rng = random.Random(f"cv/{cases}/{seeds}")
    cv, found = 0.02, []
    for _ in range(max(300, 12000 // cases)):
        row = [_cv([100.0 * (1 + cv * rng.gauss(0, 1)) for _ in range(seeds)]) for _ in range(cases)]
        noise = noise_from_rows([{"kpi_cv": {"cost": fmean(row)}}], [COST], START, cases=cases, seeds=seeds)
        found.append(noise["cost"].sigma ** 2 / (cv**2 / cases))
    se = stdev(found) / math.sqrt(len(found))
    assert abs(fmean(found) - 1) < 4 * se
    c4 = math.sqrt(2 / math.pi) if seeds == 2 else math.sqrt(math.pi) / 2
    divisor = c4**2 + (1 - c4**2) / cases
    if cases > 1:  # at one case the mean is one sd, whose square needs no divisor
        assert fmean(found) * divisor < 1 - 4 * se
    if cases <= 3:
        assert fmean(found) * divisor / c4**2 > 1 + 4 * se


# -- beats and the curve ---------------------------------------------------


def test_beats_is_literal_without_noise():
    none = {"x": 0.0, "y": 0.0}
    assert beats({"x": 1.0, "y": 1.0}, {"x": 1.0, "y": 0.5}, none)  # a tie on one, better on the other
    assert not beats({"x": 1.0, "y": 1.0}, {"x": 1.0, "y": 1.0}, none)  # equal beats nothing
    assert not beats({"x": 2.0, "y": 0.4}, {"x": 1.0, "y": 0.5}, none)
    assert not beats({"x": 1.0, "y": 0.5}, {"x": 1.0, "y": 1.0}, none)


def test_beats_needs_more_than_the_margin_on_one_measure_and_no_loss_on_any():
    margins = {"x": 0.5, "y": 0.1}
    base = {"x": 0.0, "y": 0.0}
    assert not beats({"x": 0.5, "y": 0.1}, base, margins)  # exactly the margin is not more
    assert beats({"x": 0.51, "y": 0.0}, base, margins)
    assert beats({"x": 0.0, "y": 0.11}, base, margins)
    assert not beats({"x": 9.0, "y": -0.001}, base, margins)  # a loss inside the margin is still a loss


def test_beats_is_false_when_either_lacks_a_measure():
    none = {"x": 0.0, "y": 0.0}
    whole = {"x": 1.0, "y": 1.0}
    for part in ({"x": 0.0}, {"x": 0.0, "y": None}, {"x": 0.0, "y": math.nan}):
        assert not beats(whole, part, none)
        assert not beats({**part, "x": 9.0}, whole, none)
    assert beats({**whole, "z": None}, {"x": 0.0, "y": 0.0, "z": 5.0}, none)  # z is not traded


def test_two_equal_combinations_beat_each_other_at_the_derived_rates_whether_the_noise_is_known_or_estimated_at_2_df():
    """Two equal combinations, K measures with independent noise: one given
    one beats the other when every difference is at least 0 and not all lie in
    [0, margin], so with q = 1 - Phi(sqrt 2) = 7.86 % the chance is
    0.5^K - (0.5 - q)^K: 7.9 %, 7.2 % and 5.0 % for K = 1, 2, 3. The t-widened
    margin keeps it with the sd estimated from 2 degrees of freedom."""
    q = 1 - NormalDist().cdf(math.sqrt(2))
    rng = random.Random(16)
    n = 12000
    for count, stated in ((1, 0.079), (2, 0.072), (3, 0.050)):
        derived = 0.5**count - (0.5 - q) ** count
        assert derived == pytest.approx(stated, abs=0.0006)
        names = [f"k{i}" for i in range(count)]
        for df in (math.inf, 2.0):
            hits = 0
            for _ in range(n):
                sigma = {}
                for name in names:
                    chi2 = rng.gauss(0, 1) ** 2 + rng.gauss(0, 1) ** 2
                    sigma[name] = 1.0 if math.isinf(df) else math.sqrt(chi2 / 2)
                margins = {name: margin_of(MeasureNoise(sigma[name], df), 1) for name in names}
                a, b = ({name: rng.gauss(0, 1) for name in names} for _ in range(2))
                hits += beats(a, b, margins)
            se = math.sqrt(derived * (1 - derived) / n)
            assert abs(hits / n - derived) < 4 * se, (count, df, hits / n)


def test_curve_by_hand_keeps_the_order_and_names_a_member_that_beats_each_beaten_one():
    pool = {
        "a": {"x": 0.0, "y": 1.0},
        "b": {"x": 0.3, "y": 0.2},  # d beats it
        "c": {"x": 1.0, "y": 0.0},
        "d": {"x": 0.4, "y": 0.4},
        "e": {"x": 9.0, "y": None},  # no gain on y: neither on the curve nor beaten
        "f": {"x": 0.1, "y": 0.1},  # b beats it too, but b is not on the curve
    }
    found = curve(pool, flat(x=0.0, y=0.0), runs=dict.fromkeys(pool, 1))
    assert found == (["a", "c", "d"], {"b": "d", "f": "d"})


def test_equal_combinations_both_stay_on_the_curve():
    pool = {"a": {"x": 1.0, "y": 1.0}, "b": {"x": 1.0, "y": 1.0}}
    assert curve(pool, flat(x=0.0, y=0.0), runs={"a": 1, "b": 1}) == (["a", "b"], {})


def test_curve_of_nothing_and_of_a_measure_nobody_has_is_empty():
    assert curve({}, flat(x=0.0), runs={}) == ([], {})
    assert curve({"a": {"x": None}, "b": {}}, flat(x=0.0), runs={"a": 1, "b": 1}) == ([], {})


def test_curve_reads_the_margin_of_the_pair_s_smaller_run_count():
    asked = set()

    def margins(runs):
        asked.add(runs)
        return {"x": 1.0 / math.sqrt(runs), "y": 0.0}

    pool = {"a": {"x": 0.7, "y": 0.0}, "b": {"x": 0.0, "y": 0.0}}
    assert curve(pool, margins, runs={"a": 4, "b": 9})[1] == {"b": "a"}  # 0.7 > 1/2
    assert curve(pool, margins, runs={"a": 4, "b": 1})[1] == {}  # 0.7 < 1
    assert asked <= {1, 4, 9} and 1 in asked
    assert curve(pool, margins, runs={"a": 4})[1] == {}  # not stated: one run, the widest margin


def random_pool(rng, *, equal_runs: bool):
    names = ["x", "y", "z"][: rng.choice([1, 2, 2, 3])]
    noise = {
        name: MeasureNoise(rng.choice([0.0, 0.1, 0.5, 1.0]), rng.choice([math.inf, 2.0, 12.0])) for name in names
    }
    pool, runs = {}, {}
    common = rng.choice([1, 3, 5])
    for i in range(rng.randint(2, 30)):
        digits = rng.choice([0, 1, 6])  # rounded ones tie
        pool[f"c{i}"] = {name: round(rng.gauss(0, 1), digits) for name in names}
        if rng.random() < 0.05:
            pool[f"c{i}"][names[-1]] = None
        runs[f"c{i}"] = common if equal_runs else rng.choice([1, 2, 3, 5, 10])
    return pool, runs, noise


@pytest.mark.parametrize("equal_runs", [True, False])
def test_beats_is_transitive_and_a_curve_member_beats_every_beaten_one_in_300_random_pools(equal_runs):
    rng = random.Random(f"pools/{equal_runs}")
    chains = beaten_total = 0
    for _ in range(300):
        pool, runs, noise = random_pool(rng, equal_runs=equal_runs)

        def margins(n, noise=noise):
            return {name: margin_of(one, n) for name, one in noise.items()}

        pair = {
            (a, b): beats(pool[a], pool[b], margins(min(runs[a], runs[b])))
            for a, b in itertools.permutations(pool, 2)
        }
        below = {a: {b for b in pool if b != a and pair[a, b]} for a in pool}
        for a in pool:
            for b in below[a]:
                assert a not in below[b]  # never both ways
                assert below[b] <= below[a], (a, b)  # transitive
                chains += len(below[b])
        on, beaten = curve(pool, margins, runs=runs)
        whole = [i for i in pool if None not in pool[i].values()]
        assert on == [i for i in whole if not any(i in below[a] for a in pool)]
        assert bool(on) == bool(whole)
        assert set(beaten) == set(whole) - set(on)
        for loser, winner in beaten.items():
            assert winner in on and pair[winner, loser]
        beaten_total += len(beaten)
    assert chains > 1000 and beaten_total > 1000  # the pools do exercise the rule


# -- ranges and the balance score ------------------------------------------

PAIR = (Measure("x", "higher"), Measure("y", "higher"))
AT_0 = Start("s", {"x": 0.0, "y": 0.0})


def test_ranges_span_the_given_gains_and_the_start():
    found = ranges([{"x": 2.0, "y": -3.0}, {"x": 5.0, "y": -1.0}], {}, PAIR, AT_0)
    assert found == {"x": (0.0, 5.0), "y": (-3.0, 0.0)}


def test_one_beaten_outlier_off_the_curve_does_not_change_the_ranges():
    pool = {"a": {"x": 0.0, "y": 4.0}, "b": {"x": 4.0, "y": 0.0}}
    worse = {**pool, "out": {"x": -100.0, "y": -50.0}}
    sides = []
    for each in (pool, worse):
        on, _ = curve(each, flat(x=0.0, y=0.0), runs=dict.fromkeys(each, 1))
        sides.append(ranges([each[i] for i in on], {}, PAIR, AT_0))
    assert sides[0] == sides[1] == {"x": (0.0, 4.0), "y": (0.0, 4.0)}


def test_a_range_is_never_narrower_than_1_pct_or_two_sd():
    measures = (COST, DRIFT, LATE)
    assert ranges([], {}, measures, START) == {"cost": (0.0, 0.01), "drift": (0.0, 0.2), "late": (0.0, 1.0)}
    noise = {"cost": MeasureNoise(0.03), "drift": MeasureNoise(0.05), "late": MeasureNoise(2.0)}
    assert ranges([], noise, measures, START) == {"cost": (0.0, 0.06), "drift": (0.0, 0.2), "late": (0.0, 4.0)}
    low = ranges([{"cost": -0.004, "drift": None, "late": -9.0}], {}, measures, START)
    assert low["cost"] == (-0.004, pytest.approx(0.006))  # raised at the top, the low end stays
    assert low["drift"] == (0.0, 0.2)  # an absent gain says nothing
    assert low["late"] == (-9.0, 0.0)


def test_a_range_is_never_empty_even_for_the_smallest_start():
    low, high = ranges([], {}, [Measure("x", "higher")], Start("s", {"x": 5e-324}))["x"]
    assert high > low


def test_balance_score_by_hand():
    spans = {"x": (-1.0, 3.0), "y": (0.0, 2.0)}
    got = balance_score({"x": 1.0, "y": 0.5}, spans, {"x": 0.8, "y": 0.2}, PAIR)
    # f = 0.5, 0.25; f / w = 0.625, 1.25
    assert got == pytest.approx(0.625 + 0.05 * 0.75)
    above = balance_score({"x": 5.0, "y": 4.0}, spans, {"x": 0.8, "y": 0.2}, PAIR)
    assert above == pytest.approx(1.5 / 0.8 + 0.05 * 3.5)  # above 1 off the curve


def test_balance_score_below_0_weighs_an_important_measure_s_loss_more():
    unit = {"x": (0.0, 1.0), "y": (0.0, 1.0)}
    weights = {"x": 0.95, "y": 0.05}
    lose_x = balance_score({"x": -0.5, "y": 0.0}, unit, weights, PAIR)
    lose_y = balance_score({"x": 0.0, "y": -0.5}, unit, weights, PAIR)
    assert lose_x == pytest.approx(-0.5 * 0.95 - 0.025)
    assert lose_y == pytest.approx(-0.5 * 0.05 - 0.025)
    assert lose_x < lose_y < balance_score({"x": 0.0, "y": 0.0}, unit, weights, PAIR) == 0.0


def test_balance_score_is_continuous_at_0_and_increases_with_every_gain():
    unit = {"x": (0.0, 1.0), "y": (0.0, 1.0)}
    for w in (0.05, 0.5, 0.95):
        weights = {"x": w, "y": 1 - w}
        just = [balance_score({"x": e, "y": e}, unit, weights, PAIR) for e in (-1e-9, 0.0, 1e-9)]
        assert just[0] < just[1] < just[2] and just[2] - just[0] < 1e-7
        for y in (-0.7, 0.0, 0.4, 1.3):
            line = [balance_score({"x": i / 10, "y": y}, unit, weights, PAIR) for i in range(-20, 21)]
            assert all(b > a for a, b in zip(line, line[1:]))


def test_balance_score_reaches_an_inward_bend_that_no_weighted_sum_ranks_first():
    pool = {"left": {"x": 0.0, "y": 1.0}, "bend": {"x": 0.4, "y": 0.4}, "right": {"x": 1.0, "y": 0.0}}
    spans = ranges(pool.values(), {}, PAIR, AT_0)
    assert spans == {"x": (0.0, 1.0), "y": (0.0, 1.0)}

    def first(score):
        return max(pool, key=lambda i: score(pool[i]))

    even = {"x": 0.5, "y": 0.5}
    assert first(lambda g: balance_score(g, spans, even, PAIR)) == "bend"
    assert balance_score(pool["bend"], spans, even, PAIR) == pytest.approx(0.8 + 0.04)
    assert balance_score(pool["left"], spans, even, PAIR) == pytest.approx(0.05)
    for i in range(101):
        w = i / 100
        assert first(lambda g: w * g["x"] + (1 - w) * g["y"]) != "bend"
    # an end at the bottom of a range is the worst off there; one just above it is reached
    assert first(lambda g: balance_score(g, spans, {"x": 0.95, "y": 0.05}, PAIR)) == "bend"
    assert first(lambda g: balance_score(g, {"x": (-0.1, 1.0), "y": (-0.1, 1.0)}, {"x": 0.95, "y": 0.05}, PAIR)) == "right"


def test_the_sum_term_breaks_a_tie_of_the_worst_off_measure():
    unit = {"x": (0.0, 1.0), "y": (0.0, 1.0)}
    even = {"x": 0.5, "y": 0.5}
    plain = balance_score({"x": 0.3, "y": 0.3}, unit, even, PAIR)
    more = balance_score({"x": 0.3, "y": 0.9}, unit, even, PAIR)
    assert more - plain == pytest.approx(0.05 * 0.6)


# -- the area --------------------------------------------------------------


def union_volume(points, ref):
    """The volume of the union by inclusion-exclusion: exact, exponential."""
    boxes = [p for p in points if all(a > b for a, b in zip(p, ref))]
    total = 0.0
    for size in range(1, len(boxes) + 1):
        for chosen in itertools.combinations(boxes, size):
            volume = 1.0
            for k, low in enumerate(ref):
                volume *= min(p[k] for p in chosen) - low
            total += volume if size % 2 else -volume
    return total


def test_area_by_hand():
    assert area([], (0.0, 0.0)) == 0.0
    assert area([(3.0,), (5.0,), (-1.0,)], (1.0,)) == 4.0
    assert area([(2.0, 3.0)], (0.0, 0.0)) == 6.0
    assert area([(2.0, 3.0)], (1.0, 1.0)) == 2.0
    assert area([(2.0, 1.0), (1.0, 2.0)], (0.0, 0.0)) == 3.0
    assert area([(2.0, 1.0), (1.0, 2.0), (2.0, 1.0)], (0.0, 0.0)) == 3.0  # a repeat adds nothing
    assert area([(5.0, 0.0), (0.0, 5.0), (-1.0, 9.0)], (0.0, 0.0)) == 0.0  # none is past the corner on both
    assert area([(2.0, 1.0, 1.0), (1.0, 2.0, 3.0)], (0.0, 0.0, 0.0)) == 2 + 6 - 1
    assert area([(2.0, 1.0, 1.0), (1.0, 2.0, 1.0), (1.0, 1.0, 2.0)], (0.0, 0.0, 0.0)) == 4.0  # 3 arms, one cube
    assert area([(1.0, 1.0)], (-0.5, -1.0)) == 3.0


def test_a_dominated_point_adds_exactly_0():
    rng = random.Random(3)
    for size in (1, 2, 3):
        for _ in range(20):
            points = [tuple(rng.random() for _ in range(size)) for _ in range(6)]
            worse = tuple(rng.choice([0.5, 1.0]) * v for v in points[2])
            ref = (0.0,) * size
            assert area([worse, *points], ref) == area(points, ref) == area([*points, worse], ref)


def test_area_matches_inclusion_exclusion_in_1_2_and_3_measures():
    rng = random.Random(4)
    for size in (1, 2, 3):
        for _ in range(60):
            points = [tuple(rng.choice([round(rng.uniform(-0.3, 1), 1), rng.random()]) for _ in range(size))
                      for _ in range(rng.randint(0, 7))]
            ref = tuple(rng.choice([0.0, -0.1, 0.2]) for _ in range(size))
            assert area(points, ref) == pytest.approx(union_volume(points, ref), abs=1e-12)


def test_area_matches_a_monte_carlo_estimate_within_4_se_for_20_random_sets_of_three_measures():
    rng = random.Random(12)
    n = 5000
    for _ in range(20):
        points = [tuple(rng.uniform(-0.2, 1) for _ in range(3)) for _ in range(rng.randint(1, 12))]
        share = area(points, (0.0, 0.0, 0.0))  # inside the unit cube
        inside = 0
        for _ in range(n):
            u, v, w = rng.random(), rng.random(), rng.random()
            inside += any(u <= p[0] and v <= p[1] and w <= p[2] for p in points)
        se = math.sqrt(share * (1 - share) / n)
        assert abs(inside / n - share) <= 4 * se


def test_adding_a_point_never_lowers_the_area():
    rng = random.Random(7)
    for size in (1, 2, 3):
        points, last = [], 0.0
        for _ in range(60):
            points.append(tuple(rng.uniform(-0.5, 1) for _ in range(size)))
            now = area(points, (0.0,) * size)
            assert now >= last - 1e-12
            last = now
        assert last > 0


def test_area_refuses_what_it_is_not_for():
    with pytest.raises(ValueError, match="1 to 3"):
        area([(1.0,) * 4], (0.0,) * 4)
    with pytest.raises(ValueError, match="1 to 3"):
        area([], ())
    with pytest.raises(ValueError, match="2 measures"):
        area([(1.0, 1.0), (1.0,)], (0.0, 0.0))


def test_area_share_is_1_for_the_known_curve_and_not_clipped():
    known = [(2.0, 1.0), (1.0, 2.0)]
    assert area_share(known, known, (0.0, 0.0)) == 1.0
    assert area_share([(1.0, 1.0)], known, (0.0, 0.0)) == pytest.approx(1 / 3)
    assert area_share([], known, (0.0, 0.0)) == 0.0
    assert area_share([(3.0, 3.0)], known, (0.0, 0.0)) == 3.0  # found more than was known: said as it is
    assert area_share(known, [], (0.0, 0.0)) == 0.0
    assert area_share(known, [(-1.0, 1.0)], (0.0, 0.0)) == 0.0


def test_corner_is_the_gain_of_losing_that_share_of_the_start_on_each_measure():
    assert corner([COST, SPEED, DRIFT], START, 0) == (0.0, 0.0, 0.0)
    assert not any(math.copysign(1, v) < 0 for v in corner([COST, SPEED, DRIFT, LATE], START, 0))
    cost, speed, drift, late = corner([COST, SPEED, DRIFT, LATE], START, 10)
    assert cost == pytest.approx(gain_of(COST, START, 110.0)) == pytest.approx(-math.log(1.1))
    assert speed == pytest.approx(gain_of(SPEED, START, 45.0)) == pytest.approx(math.log(0.9))
    assert drift == pytest.approx(gain_of(DRIFT, START, -22.0)) == pytest.approx(-2.0)
    assert late == 0.0  # a share of 0 is 0
    for bad in (-1, 100, math.nan):
        with pytest.raises(ValueError, match="corner"):
            corner([COST], START, bad)


def test_the_two_corners_of_the_yardstick_count_what_they_should():
    """A point that gives something up counts from the corner 10 % below the
    start only."""
    up = [{"id": "up", "kpis": {"cost": 95.0, "speed": 55.0}}, {"id": "swap", "kpis": {"cost": 60.0, "speed": 48.0}}]
    found = gains(up, [COST, SPEED], START)
    points = {i: tuple(g[m.kpi] for m in (COST, SPEED)) for i, g in found.items()}
    at_start, below = corner([COST, SPEED], START, 0), corner([COST, SPEED], START, 10)
    assert area([points["swap"]], at_start) == 0.0 < area([points["swap"]], below)
    assert area(points.values(), at_start) == area([points["up"]], at_start) > 0
