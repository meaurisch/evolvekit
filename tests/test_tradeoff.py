"""The trade-off arithmetic: gains, margins, the curve, the balance score, the area,
rankings, the suggested points and the document.

Numbers are derived by hand where a hand can; the rates are derived in closed
form and measured by a seeded simulation (every band is 4 SE of the simulation).
All data is made up.
"""

from __future__ import annotations

import ast
import itertools
import json
import math
import random
from statistics import NormalDist, fmean, stdev
from types import SimpleNamespace

import pytest
from _speed import cpu_s, unit_s

from evolvekit.evaluate import tradeoff
from evolvekit.config import GateConfig, LevelConfig
from evolvekit.evaluate.cascade import Cascade
from evolvekit.evaluate.levels import level_score, make_anchor
from evolvekit.evaluate.stages import _cv
from evolvekit.evaluate.tradeoff import (
    CURVE_NOTE,
    Goal,
    Level,
    Measure,
    MeasureNoise,
    Row,
    Start,
    area,
    better_sentence,
    area_share,
    balance_score,
    beats,
    breaks_limit,
    over_limit,
    corner,
    curve,
    document,
    gain_from,
    gain_of,
    gains,
    grows,
    has_full_data,
    loses_too_much,
    margin_of,
    measure_noise,
    noise_from_rows,
    rank,
    ranges,
    suggested,
    unit_of,
)
from evolvekit.stats import t_scale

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


def test_the_module_imports_only_the_standard_library_s_arithmetic_stats_and_the_levels_rule():
    with open(tradeoff.__file__, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    named = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            named |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            named.add(node.module)
    assert named <= {
        "__future__", "math", "dataclasses", "typing", "statistics",
        "evolvekit.config", "evolvekit.evaluate.levels", "evolvekit.stats",
    }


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
        same = gain_of(measure, START, START.values[measure.kpi])
        assert same == 0.0 and math.copysign(1, same) == 1.0  # never -0.0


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


NEGATIVE = Measure("drift", "higher", positive=True)  # declared positive, but the start's is below 0


@pytest.mark.parametrize("measure, base, value, gain", [
    (COST, 80.0, 40.0, math.log(2.0)),  # log, the stage's own start above 0
    (SPEED, 10.0, 40.0, math.log(4.0)),
    (COST, 0.0, 5.0, -0.05),  # log, the stage's own start at or below 0: in shares of the start's 100
    (COST, -20.0, -30.0, 0.1),
    (COST, 0.0, 0.0, 0.0),
    (SPEED, 0.0, -5.0, -0.1),
    (DRIFT, 5.0, 8.0, 3.0),  # absolute
    (DRIFT, -5.0, -8.0, -3.0),
    (NEGATIVE, 5.0, 8.0, 3.0),
    (LATE, 0.0, 4.0, -4.0),
])
def test_gain_from_a_stage_s_own_start_by_hand(measure, base, value, gain):
    assert gain_from(measure, START, base, value) == pytest.approx(gain, abs=1e-15)
    zero = gain_from(measure, START, base, base)
    assert zero == 0.0 and math.copysign(1.0, zero) == 1.0


def test_gain_from_the_start_s_own_value_is_gain_of_to_the_digit():
    rng = random.Random(3)
    for m in (COST, SPEED, DRIFT, LATE, NEGATIVE):
        for value in [0.0, -1.0, None, math.nan, "3", *(rng.uniform(-200, 200) for _ in range(50))]:
            assert gain_from(m, START, START.values[m.kpi], value) == gain_of(m, START, value)
    assert gain_from(COST, START, 80.0, 0.0) is None and gain_from(COST, START, 80.0, -1.0) is None
    assert gain_from(Measure("absent", "lower"), START, 1.0, 2.0) is None  # no unit: the start has no value
    assert gain_from(COST, START, math.nan, 2.0) is None
    assert gain_from(DRIFT, START, -1e308, 1e308) is None


def test_the_first_order_gain_is_the_log_gain_s_slope_at_the_start_s_size():
    step = 1e-6
    slope = (gain_of(COST, START, 100.0 + step) - gain_of(COST, START, 100.0)) / step
    assert gain_from(COST, START, 0.0, 1.0) - gain_from(COST, START, 0.0, 0.0) == pytest.approx(slope, rel=1e-6)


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


@pytest.mark.parametrize("runs, df", [(0, math.inf), (1, math.inf), (3, math.inf), (1, 2), (3, 2), (2, 11), (5, 1.5)])
def test_margin_at_the_default_z_is_the_two_sd_margin_to_the_digit(runs, df):
    noise = MeasureNoise(0.37, df)
    assert margin_of(noise, runs) == margin_of(noise, runs, 2.0)
    assert margin_of(noise, runs) == 2.0 * 0.37 / math.sqrt(max(1, runs)) * t_scale(math.sqrt(2.0), df)


def test_margin_at_another_z_is_that_many_sd_and_is_crossed_as_often_at_any_df():
    z = tradeoff.SETTLED_Z
    assert z == 1.75
    assert margin_of(MeasureNoise(0.3), 9, z) == pytest.approx(1.75 * 0.1)
    assert margin_of(MeasureNoise(), 9, z) == 0.0
    # t_2 at the normal tail of z / sqrt 2, in closed form
    quantile = t2_quantile(NormalDist().cdf(z / math.sqrt(2.0)))
    assert margin_of(MeasureNoise(0.3, 2), 1, z) == pytest.approx(0.3 * math.sqrt(2.0) * quantile)


def test_measure_noise_is_the_sd_in_the_gain_s_unit():
    sd = {"cost": 4.0, "speed": 0.0, "drift": 4.0, "late": 2.0}
    noise = measure_noise([COST, SPEED, DRIFT, LATE], START, sd=sd.__getitem__, df=lambda kpi: 5.0)
    assert noise["cost"] == MeasureNoise(0.04, 5.0)  # log: relative to 100
    assert noise["speed"].sigma == 0.0
    assert noise["drift"] == MeasureNoise(4.0, 5.0)  # absolute: as it is, whatever the start's sign
    assert noise["late"] == MeasureNoise(2.0, 5.0)
    assert measure_noise([COST], START, sd=lambda kpi: math.nan, df=lambda kpi: 5.0)["cost"].sigma == 0.0
    assert measure_noise([COST], START, sd=lambda kpi: -4.0, df=lambda kpi: 5.0)["cost"].sigma == 0.0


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


def test_one_of_two_equal_combinations_beats_the_other_7_9_7_2_and_5_0_pct_of_the_time_on_1_2_and_3_measures_also_at_2_df():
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


def test_the_curve_of_3000_combinations_with_900_members_is_quick():
    rng = random.Random(5)
    pool = {}
    for n in range(3000):
        angle = rng.random() * math.pi / 2
        radius = 1.0 if n % 10 < 3 else rng.uniform(0.2, 0.99)
        pool[str(n)] = {"a": radius * math.cos(angle), "b": radius * math.sin(angle)}
    found = []
    unit = unit_s()
    took = cpu_s(lambda: found.append(curve(pool, flat(a=0.0, b=0.0), runs={})))
    on, beaten = found[-1]
    print(f"the curve of 3000: {took:.3f} s, {took / unit:.1f} units")
    # Judged against this machine's own speed (`_speed`), where the bound was 3 s: every status document of a
    # study that trades measures pays for this curve.
    assert took < 12 * unit
    assert len(on) >= 900 and len(on) + len(beaten) == 3000


# -- what makes a curve grow -----------------------------------------------


def test_grows_by_hand():
    reference = [{"a": 0.0, "b": 0.0}, {"a": 1.0, "b": -1.0}]
    none, some = {"a": 0.0, "b": 0.0}, {"a": 0.5, "b": 0.2}
    assert not grows([{"a": 0.0, "b": 0.0}, {"a": 0.9, "b": -1.0}], reference, none)  # equal to one, below another
    assert grows([{"a": 0.1, "b": 0.0}], reference, none)
    assert not grows([{"a": 0.5, "b": 0.2}], reference, some)  # at the margin on both: covered
    assert grows([{"a": 0.4, "b": 0.21}], reference, some)  # past the margin of the first on b, and of the second
    assert grows([{"a": 1.1, "b": -0.7}], reference, some)  # each measure within some member's margin, not both of one
    assert grows([{"a": -9.0, "b": -9.0}], [], some)  # nothing covers anything
    assert not grows([], reference, none) and not grows([], [], none)


def test_grows_reads_no_combination_that_lacks_a_measure():
    zero = {"a": 0.0, "b": 0.0}
    assert not grows([{"a": 9.0}], [{"a": 0.0, "b": 0.0}], zero)
    assert grows([{"a": 0.0, "b": 0.0}], [{"a": 9.0}], zero)


@pytest.mark.parametrize("kpis", [("a", "b"), ("a", "b", "c")])
def test_at_margin_0_grows_says_whether_the_curve_gained_a_member_that_is_no_duplicate_in_300_random_pools(kpis):
    rng, seen = random.Random(17), {True: 0, False: 0}
    zero = dict.fromkeys(kpis, 0.0)
    for _ in range(300):
        points = {str(n): {k: float(rng.randint(0, 5)) for k in kpis} for n in range(rng.randint(1, 14))}
        old = dict(itertools.islice(points.items(), rng.randint(0, len(points))))
        new = {i: gain for i, gain in points.items() if i not in old}
        before = [old[i] for i in curve(old, flat(**zero), runs={})[0]]
        after = [points[i] for i in curve(points, flat(**zero), runs={})[0] if i in new]
        gained = any(gain not in before for gain in after)
        assert grows(list(new.values()), before, zero) is gained
        seen[gained] += 1
    assert min(seen.values()) > 30


def a_full_row(**changes):
    return {"id": "a", "stages_reached": ["static", "screen", "full"], "kpis": {"a": 1.0}, "rejected": False,
            "behaviour_twin_id": None, "last_failure": None, "raced_out": None, **changes}


@pytest.mark.parametrize("changes, full", [
    ({}, True),
    ({"rejected": True, "behaviour_twin_id": "b"}, True),  # stopped as a repeat after its full cases ran
    ({"rejected": True}, False),
    ({"stages_reached": ["static", "screen"]}, False),
    ({"stages_reached": ["static", "screen"], "rejected": True, "behaviour_twin_id": "b"}, False),
    ({"stages_reached": None}, False),
    ({"last_failure": "crashed"}, False),
    ({"raced_out": "behind"}, False),
    ({"gated": "missed = 2 > 0"}, True),  # it ran every case; the caller leaves it out for its limit
    ({"competes": False}, True),
    ({"kpis": {}}, False),
    ({"kpis": {"a": math.nan}}, False),
    ({"kpis": {"a": None}}, False),
])
def test_full_data_is_every_case_run_to_the_end(changes, full):
    assert has_full_data(a_full_row(**changes), "full") is full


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


@pytest.mark.parametrize("weight", [0.0, -0.2, math.nan, math.inf, None, "0.5"])
@pytest.mark.parametrize("gain", [-0.5, 0.0, 0.5])
def test_balance_score_refuses_a_weight_that_is_no_number_above_0(weight, gain):
    unit = {"x": (0.0, 1.0), "y": (0.0, 1.0)}
    with pytest.raises(ValueError, match="y: the weight of a measure must be above 0"):
        balance_score({"x": 0.5, "y": gain}, unit, {"x": 0.8, "y": weight}, PAIR)
    with pytest.raises(ValueError, match="y: the weight of a measure must be above 0"):
        balance_score({"x": 0.5, "y": gain}, unit, {"x": 0.8}, PAIR)


def test_balance_score_refuses_a_missing_gain():
    unit, even = {"x": (0.0, 1.0), "y": (0.0, 1.0)}, {"x": 0.5, "y": 0.5}
    for part in ({"x": 0.5}, {"x": 0.5, "y": None}, {"x": 0.5, "y": math.nan}):
        with pytest.raises(ValueError, match="y: no gain"):
            balance_score(part, unit, even, PAIR)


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


# -- ranking ---------------------------------------------------------------


def a_row(name, *, full=True, broke=None, runs=1, number=1, shown=None, settings=None, **kpis):
    return Row(
        id=name, round=number, settings=settings or {}, kpis=kpis, shown=kpis if shown is None else {**kpis, **shown},
        full_data=full, broke=broke, runs=runs,
    )


def twelve():
    """Nine combinations to compare beside the start, one only the screen saw
    and one that breaks a limit: either of the last two would lead everything."""
    rng = random.Random(12)
    rows = [a_row("s0", number=0, cost=100.0, speed=50.0, drift=-20.0, late=0.0)]
    for i in range(9):
        rows.append(a_row(
            f"c{i}", cost=round(rng.uniform(80, 120), 2), speed=round(rng.uniform(40, 60), 2),
            drift=round(rng.uniform(-30, -10), 2), late=float(rng.randint(0, 3)),
        ))
    rows.append(a_row("screen", full=False, cost=1.0, speed=900.0, drift=90.0, late=0.0))
    rows.append(a_row("over", broke="breaks a limit", cost=1.0, speed=900.0, drift=90.0, late=0.0))
    return rows


def ordered(scores):
    """The ids, highest score first, ties in the order given."""
    return [name for name, _ in sorted(scores, key=lambda pair: -pair[1])]


def test_rank_of_one_measure_is_the_order_by_gain():
    rows = twelve()
    for measure, key in ((COST, lambda r: -r.kpis["cost"]), (DRIFT, lambda r: r.kpis["drift"])):
        found = rank(rows, Goal((measure,)), START, noise={})
        assert [i for i, _ in found] == ordered([(r.id, key(r)) for r in rows[:10]])
        assert dict(found)["s0"] == 0.0
        one_level = Goal((measure,), levels=(Level(measure.kpi, measure.direction),))
        assert rank(rows, one_level, START, noise={}) == found
    assert dict(rank(rows, Goal((COST,)), START, noise={}))["c3"] == pytest.approx(math.log(100 / rows[4].kpis["cost"]))


def test_rank_ties_keep_the_rows_order():
    rows = [a_row("s0", cost=100.0), a_row("b", cost=90.0), a_row("a", cost=90.0), a_row("z", cost=100.0)]
    assert [i for i, _ in rank(rows, Goal((COST,)), START, noise={})] == ["b", "a", "s0", "z"]


def test_rank_of_levels_is_the_levels_score_anchored_at_the_start():
    rows = twelve()
    levels = (
        Level("late", "lower", (1.0, False)), Level("speed", "higher", (0.05, True)),
        Level("drift", "higher", (0.2, True)), Level("cost", "lower"),
    )
    configs = [
        LevelConfig("late", "minimize", 1.0, False), LevelConfig("speed", "maximize", 0.05, True),
        LevelConfig("drift", "maximize", 0.2, True), LevelConfig("cost", "minimize"),
    ]
    of = {"late": LATE, "speed": SPEED, "drift": DRIFT, "cost": COST}
    per_case = {"cost": [40.0, 160.0]}
    for count in (2, 3, 4):  # the last levels of the four: "cost" decides last
        chosen = levels[-count:]
        goal = Goal(tuple(of[level.kpi] for level in chosen[:3]), levels=chosen)
        for spread in (None, per_case):
            anchor = make_anchor(configs[-count:], START.values, spread)
            assert anchor.scale == (10.0 if spread is None else 120.0)
            scores = [(r.id, level_score(configs[-count:], anchor, r.kpis)) for r in rows[:10]]
            found = rank(rows, goal, START, noise={}, per_case=spread)
            assert [i for i, _ in found] == ordered(scores)
            assert dict(found) == dict(scores) and dict(found)["s0"] == 0.0


@pytest.mark.parametrize("base, value, within", [
    (-1.7e308, 1.7e308, (1.0, False)),  # an infinite difference
    (0.0, 1.7e308, (1e-300, False)),  # infinitely many steps
    (5e-324, 1.0, (0.01, True)),  # a hundredth of the smallest number is 0
])
def test_values_too_extreme_for_the_levels_are_refused_in_a_sentence(base, value, within):
    goal = Goal((DRIFT, COST), levels=(Level("drift", "higher", within), Level("cost", "lower")))
    rows = [a_row("s0", cost=100.0, drift=base), a_row("far", cost=100.0, drift=value)]
    start = Start("s0", {"cost": 100.0, "drift": base})
    with pytest.raises(ValueError, match="its values lie too far from the starting point's to be ranked"):
        rank(rows, goal, start, noise={})


def test_values_too_extreme_for_the_last_level_are_refused_in_a_sentence():
    goal = Goal((COST, DRIFT), levels=(Level("cost", "lower", (1.0, False)), Level("drift", "higher")))
    rows = [a_row("s0", cost=100.0, drift=-1.7e308), a_row("far", cost=100.0, drift=1.7e308)]
    start = Start("s0", {"cost": 100.0, "drift": -1.7e308})
    with pytest.raises(ValueError, match="far: its values lie too far"):
        rank(rows, goal, start, noise={}, per_case={"drift": [-1.7e308, 1.7e308]})  # an infinite scale: no number


def test_values_too_extreme_for_a_balance_are_refused_in_a_sentence():
    goal = Goal(PAIR, balance={"x": 1, "y": 1})
    rows = [a_row("s0", x=0.0, y=0.0), a_row("a", x=-1.7e308, y=1.7e308), a_row("b", x=1.7e308, y=-1.7e308)]
    with pytest.raises(ValueError, match="too far from the starting point's to be ranked"):
        rank(rows, goal, AT_0, noise={})


def test_rank_of_levels_reads_a_row_that_has_every_level_even_where_the_log_unit_has_no_gain():
    goal = Goal((COST, SPEED), levels=(Level("cost", "lower", (0.01, True)), Level("speed", "higher")))
    rows = [a_row("s0", cost=100.0, speed=50.0), a_row("free", cost=0.0, speed=50.0), a_row("part", cost=90.0)]
    assert [i for i, _ in rank(rows, goal, START, noise={})] == ["free", "s0"]
    assert rank(rows[1:], goal, START, noise={}) == []  # no row of the starting point: nothing to measure from
    assert rank([a_row("s0", cost=100.0), *rows[1:]], goal, START, noise={}) == []  # nor one that lacks a level


def test_levels_are_counted_in_a_normalised_measure_s_own_units():
    """As a study with these levels would count them afresh: in EUR of the
    total, not in points of the percentage the measure was searched in."""
    start = Start("s0", {"cost": 100.0, "speed": 50.0})
    goal = Goal((COST, SPEED), levels=(Level("cost", "lower", (50.0, False)), Level("speed", "higher")))
    rows = [
        a_row("s0", cost=100.0, speed=50.0, shown={"cost": 4000.0}),
        a_row("a", cost=90.0, speed=50.0, shown={"cost": 3600.0}),  # 8 steps of 50
        a_row("b", cost=89.6, speed=51.0, shown={"cost": 3620.0}),  # 7.6: the same step, so speed decides
        a_row("c", cost=80.0, speed=90.0, shown={"cost": 3700.0}),  # 6 steps, though far ahead case by case
    ]
    configs = [LevelConfig("cost", "minimize", 50.0, False), LevelConfig("speed", "maximize")]
    for per_case in (None, {"speed": [20.0, 80.0]}):
        anchor = make_anchor(configs, {"cost": 4000.0, "speed": 50.0}, per_case)
        fresh = [(r.id, level_score(configs, anchor, r.shown)) for r in rows]
        found = rank(rows, goal, start, noise={}, per_case=per_case)
        assert dict(found) == dict(fresh) and [i for i, _ in found] == ["b", "a", "c", "s0"]
        assert dict(found)["a"] == 8.0  # steps of the first of two levels
    doc = document(study="s", goal=goal, start=start, rows=rows, noise={}, rules={})
    assert [p["rank"] for p in doc["points"]] == [4, 2, 1, 3]
    # the last level's scale is in its own units too
    last = Goal((SPEED, COST), levels=(Level("speed", "higher", (100.0, False)), Level("cost", "lower")))
    found = rank(rows, last, start, noise={}, per_case={"cost": [3000.0, 5000.0]})
    assert dict(found)["a"] == pytest.approx(0.5 * math.tanh(400 / 2000))


def test_rank_under_a_balance_is_the_balance_score_over_the_curve_s_ranges():
    rows = twelve()
    noise = {"cost": MeasureNoise(0.004, 6.0), "drift": MeasureNoise(0.5)}
    sign = {"cost": -1, "speed": 1}
    for measures, raw in (
        ((COST, DRIFT), {"cost": 3, "drift": 1}),
        ((COST, SPEED, DRIFT), {"cost": 0.2, "drift": 0.3, "speed": 0.5}),
    ):
        fresh = {}
        for r in rows[:10]:
            fresh[r.id] = {k: sign[k] * math.log(r.kpis[k] / START.values[k]) for k in raw if k != "drift"}
            fresh[r.id]["drift"] = r.kpis["drift"] + 20.0
        margin = {k: margin_of(noise[k], 1) if k in noise else 0.0 for k in raw}
        front = [
            a for a in fresh
            if not any(
                all(fresh[b][k] >= fresh[a][k] for k in raw) and any(fresh[b][k] > fresh[a][k] + margin[k] for k in raw)
                for b in fresh if b != a
            )
        ]
        assert 2 <= len(front) < 10
        span = {k: (min([0.0] + [fresh[i][k] for i in front]), max([0.0] + [fresh[i][k] for i in front])) for k in raw}
        total = sum(raw.values())

        def score(gain, span=span, raw=raw, total=total):
            f = {k: (gain[k] - span[k][0]) / (span[k][1] - span[k][0]) for k in raw}
            w = {k: raw[k] / total for k in raw}
            return min(f[k] / w[k] if f[k] >= 0 else f[k] * w[k] for k in raw) + 0.05 * sum(f.values())

        found = rank(rows, Goal(measures, balance=raw), START, noise=noise)
        fresh_scores = {i: score(gain) for i, gain in fresh.items()}
        assert [i for i, _ in found] == ordered(fresh_scores.items())
        assert dict(found) == pytest.approx(fresh_scores)


def test_measures_without_a_balance_have_no_ranking():
    assert rank(twelve(), Goal((COST, SPEED)), START, noise={}) == []


def test_rank_leaves_out_a_row_that_lacks_a_measure():
    rows = [a_row("s0", cost=100.0, speed=50.0), a_row("a", cost=90.0), a_row("b", cost=95.0, speed=math.nan)]
    even = Goal((COST, SPEED), balance={"cost": 1, "speed": 1})
    assert [i for i, _ in rank(rows, even, START, noise={})] == ["s0"]
    assert [i for i, _ in rank(rows, Goal((COST,)), START, noise={})] == ["a", "b", "s0"]
    assert rank([], even, START, noise={}) == []
    assert rank(rows, Goal((Measure("absent", "lower"),)), START, noise={}) == []


@pytest.mark.parametrize("balance, says", [
    ({"cost": 0.96, "speed": 0.04}, "speed: its share of the balance is 4 %"),
    ({"cost": 1.0}, "balance: give each measure of the goal one weight"),
    ({"cost": 1.0, "speed": 1.0, "drift": 1.0}, "balance: give each measure of the goal one weight"),
    ({"cost": 1.0, "speed": 0.0}, "speed: the weight of a measure must be above 0"),
    ({"cost": 1.0, "speed": -1.0}, "speed: the weight of a measure must be above 0"),
    ({"cost": math.nan, "speed": 1.0}, "cost: the weight of a measure must be above 0"),
])
def test_a_balance_that_cannot_be_read_is_refused_in_a_sentence(balance, says):
    with pytest.raises(ValueError, match=says):
        rank(twelve(), Goal((COST, SPEED), balance=balance), START, noise={})


def test_a_balance_of_exactly_5_pct_is_allowed():
    assert len(rank(twelve(), Goal((COST, SPEED), balance={"cost": 19, "speed": 1}), START, noise={})) == 10
    assert len(rank(twelve(), Goal((COST, SPEED), balance={"cost": 0.95, "speed": 0.05}), START, noise={})) == 10


@pytest.mark.parametrize("goal, says", [
    (Goal(()), "1 to 3 measures"),
    (Goal((COST, SPEED, DRIFT, LATE)), "1 to 3 measures"),
    (Goal((COST, COST)), "cost: named twice"),
    (Goal((COST, SPEED), levels=(Level("cost", "lower", (1.0, False)), Level("speed", "higher")),
          balance={"cost": 1, "speed": 1}), "balance: .* levels"),
    (Goal((COST,), levels=tuple(Level(k, "lower", (1.0, False)) for k in "abcde")), "1 to 4 levels"),
    (Goal((COST, SPEED), levels=(Level("cost", "lower"), Level("speed", "higher"))),
     "cost: say when two results count as equal"),
    (Goal((COST, SPEED), levels=(Level("speed", "higher", (1.0, False)), Level("cost", "lower"))), "first three levels"),
    (Goal((COST,), levels=(Level("cost", "higher"),)), "first three levels"),
    *((Goal((Measure("cost", "lower", at_worst=(bad, rel)),)), "cost: at_worst must be a finite number above 0")
      for bad in (math.inf, math.nan, -0.1, 0.0) for rel in (True, False)),
    *((Goal((COST, SPEED), levels=(Level("cost", "lower", (bad, rel)), Level("speed", "higher"))),
       "cost: equal_within must be a finite number above 0")
      for bad in (math.inf, math.nan, -0.1, 0.0) for rel in (True, False)),
    (Goal((COST, SPEED), levels=(Level("cost", "lower", (1.0, False)), Level("speed", "higher", (math.inf, False)))),
     "speed: equal_within must be a finite number above 0"),
    (Goal((COST, SPEED), balance={"cost": 1.7e308, "speed": 1.7e308}), "balance: the weights are too large"),
    (Goal((COST, SPEED, DRIFT), levels=tuple(Level(m.kpi, m.direction, (1.0, False)) for m in (COST, SPEED, DRIFT))
          + (Level("late", "minimize"),)), "late: direction"),
])
def test_a_goal_that_cannot_be_ranked_is_refused_in_a_sentence(goal, says):
    with pytest.raises(ValueError, match=says):
        rank(twelve(), goal, START, noise={})


# -- the suggested points --------------------------------------------------

TRIO = (*PAIR, Measure("z", "lower"))
SAYS = {"x": "deliveries", "y": "speed", "z": "cost"}


def whys(points, measures, spans=None):
    """`suggested` on points in `f` units (the ranges are 0 to 1)."""
    pool = {i: dict(zip("xyz", p)) for i, p in points.items()}
    spans = spans or {m.kpi: (0.0, 1.0) for m in measures}
    return [(s["id"], s["why"]) for s in suggested(list(pool), pool, Goal(measures), spans, SAYS)]


def test_the_bend_of_two_measures_lies_farthest_on_the_better_side_of_the_line():
    outward = {"a": (0.0, 1.0), "b": (0.6, 0.6), "c": (0.8, 0.5), "d": (1.0, 0.0)}
    assert whys(outward, PAIR) == [("d", "best deliveries"), ("a", "best speed"), ("c", "the bend")]
    inward = {"a": (0.0, 1.0), "b": (0.3, 0.3), "d": (1.0, 0.0)}  # nothing on the better side
    assert whys(inward, PAIR) == [("d", "best deliveries"), ("a", "best speed")]
    both = {**inward, "e": (0.45, 0.56)}  # one inward and farther, one outward
    assert whys(both, PAIR)[2:] == [("e", "the bend")]


def test_the_bend_is_measured_in_units_of_the_ranges():
    points = {"a": (0.0, 1.0), "b": (0.5, 0.8), "c": (0.9, 0.3), "d": (1.0, 0.0)}
    assert whys(points, PAIR)[-1] == ("b", "the bend")  # 0.3 over the line against 0.2
    wide = {i: (100 * x, y - 7) for i, (x, y) in points.items()}
    assert whys(wide, PAIR, {"x": (0.0, 100.0), "y": (-7.0, -6.0)})[-1] == ("b", "the bend")
    # a line of another slope: a straight curve has no bend
    assert len(whys({"a": (0.0, 1.0), "m": (0.5, 0.75), "d": (1.0, 0.5)}, PAIR)) == 2
    # where one gain is worth more of its range, another point is the farthest
    pool = {"a": (0.0, 1.0), "b": (0.4, 0.9), "c": (0.9, 0.5), "d": (1.0, 0.0)}
    assert whys(pool, PAIR)[-1] == ("c", "the bend")


def test_the_bend_of_three_measures_lies_farthest_on_the_better_side_of_the_plane():
    ends = {"a": (1.0, 0.0, 0.0), "b": (0.0, 1.0, 0.0), "c": (0.0, 0.0, 1.0)}
    best = [("a", "best deliveries"), ("b", "best speed"), ("c", "lowest cost")]
    assert whys({**ends, "o": (0.5, 0.5, 0.5), "p": (0.8, 0.3, 0.3)}, TRIO) == [*best, ("o", "the bend")]
    assert whys({**ends, "i": (0.2, 0.2, 0.2)}, TRIO) == best
    assert whys({**ends, "i": (0.01, 0.01, 0.01), "o": (0.4, 0.4, 0.3)}, TRIO) == [*best, ("o", "the bend")]
    assert whys({**ends, "flat": (0.25, 0.25, 0.5)}, TRIO) == best
    swapped = {"c": ends["c"], "b": ends["b"], "a": ends["a"], "o": (0.5, 0.5, 0.5)}  # whatever the order
    assert whys(swapped, TRIO) == [*best, ("o", "the bend")]


def test_no_bend_when_the_ends_coincide():
    assert whys({"a": (1.0, 1.0), "b": (0.9, 0.2)}, PAIR) == [("a", "best deliveries"), ("a", "best speed")]
    one = {"a": (1.0, 1.0, 1.0), "b": (0.2, 0.3, 0.4)}
    assert whys(one, TRIO) == [("a", "best deliveries"), ("a", "best speed"), ("a", "lowest cost")]
    two = {"a": (1.0, 1.0, 0.0), "c": (0.0, 0.0, 1.0), "o": (0.9, 0.9, 0.9)}
    assert whys(two, TRIO) == [("a", "best deliveries"), ("a", "best speed"), ("c", "lowest cost")]
    assert whys({}, PAIR) == []


def test_no_bend_when_the_plane_s_normal_does_not_point_up_on_every_measure():
    """The plane through these three ends has the normal (0.54, 0.14, -0.10):
    farther along it can mean less on the third measure."""
    ends = {"a": (1.0, 0.2, 0.7), "b": (0.7, 1.0, 0.2), "c": (0.9, 0.8, 1.0)}
    point = (0.98, 0.95, 0.9)
    assert sum(n * (p - a) for n, p, a in zip((0.54, 0.14, -0.10), point, ends["a"])) > 0.05  # it does lie beyond it
    assert "the bend" not in [w for _, w in whys({**ends, "o": point}, TRIO)]
    # parallel to one axis: a component of exactly 0
    flat = {"a": (1.0, 0.0, 0.0), "b": (0.0, 1.0, 0.0), "c": (0.5, 0.5, 1.0), "o": (0.8, 0.8, 0.2)}
    assert "the bend" not in [w for _, w in whys(flat, TRIO)]


def test_ties_for_the_best_go_to_the_better_on_the_next_measure_then_the_first():
    assert whys({"a": (1.0, 0.2), "b": (1.0, 0.5), "c": (0.0, 0.5)}, PAIR) == [
        ("b", "best deliveries"), ("b", "best speed")]
    assert whys({"b": (1.0, 0.5), "a": (1.0, 0.5)}, PAIR) == [("b", "best deliveries"), ("b", "best speed")]
    # the measure after the last is the first
    assert whys({"a": (0.1, 0.5, 1.0), "b": (0.2, 0.4, 1.0)}, TRIO)[2] == ("b", "lowest cost")


def test_one_measure_has_a_best_and_no_bend_and_a_why_is_said_once():
    assert whys({"a": (0.1,), "b": (0.4,)}, PAIR[:1]) == [("b", "best deliveries")]
    spans = {"x": (0.0, 1.0), "y": (0.0, 1.0)}
    same = suggested(["a"], {"a": {"x": 1.0, "y": 1.0}}, Goal(PAIR), spans, {"x": "good", "y": "good"})
    assert same == [{"id": "a", "why": "best good"}]


def test_the_bend_of_random_curves_is_the_farthest_point_by_brute_force():
    rng = random.Random(9)
    bends = 0
    for size, measures in ((2, PAIR), (3, TRIO)):
        for _ in range(40):
            points = {f"e{i}": tuple(1.0 if k == i else 0.0 for k in range(size)) for i in range(size)}
            for i in range(4):
                raw = [abs(rng.gauss(0, 1)) for _ in range(size)]
                length = rng.uniform(0.4, 0.9) / math.hypot(*raw)
                points[f"p{i}"] = tuple(v * length for v in raw)
            over = {i: sum(p) for i, p in points.items()}  # the distance from the plane is (sum - 1) / root n
            top = max(over, key=over.get)
            found = [i for i, w in whys(points, measures) if w == "the bend"]
            assert found == ([top] if over[top] > 1 + 1e-6 else [])
            bends += len(found)
    assert 20 < bends < 80


# -- the document ----------------------------------------------------------

RULES = {
    "cost": COST, "speed": SPEED, "drift": DRIFT, "late": LATE,
    "picked": Measure("picked", "higher", says="orders picked", unit="orders", positive=True),
}


def strict(doc):
    """The document as JSON and back, with no number JSON does not have."""
    return json.loads(json.dumps(doc, allow_nan=False))


def test_the_document_by_hand():
    cost = Measure("cost", "lower", says="cost", unit="EUR", positive=True, at_worst=(0.1, True))
    start = Start("s0", {"cost": 100.0, "drift": -20.0, "picked": 8.0, "score_extra": 1.0})
    rows = [
        a_row("s0", number=0, settings={"n": 1}, cost=100.0, drift=-20.0, picked=8.0, score_extra=1.0),
        a_row("a", settings={"n": 2}, runs=4, cost=80.0, drift=-20.0, picked=10.0, score_extra=2.0),
        a_row("b", settings={"n": 3}, cost=105.0, drift=-10.0),
        a_row("c", settings={"n": 4}, number=2, cost=101.0, drift=-21.0, picked=8.0),
        a_row("d", settings={"n": 5}, number=2, cost=130.0, drift=0.0, picked=8.0),
        a_row("e", settings={"n": 6}, number=2, full=False, cost=1.0, drift=9.0, picked=8.0),
        a_row("f", settings={"n": 7}, number=2, broke="late stops = 4 on case-1 (limit: at most 3)",
              cost=1.0, drift=9.0, picked=8.0),
    ]
    noise = {"cost": MeasureNoise(0.01), "drift": MeasureNoise(0.2)}
    rules = {name: RULES[name] for name in ("cost", "drift", "picked")}
    doc = document(study="study-1", goal=Goal((cost, DRIFT)), start=start, rows=rows, noise=noise, rules=rules,
                   notes=["it ran nothing"])
    assert list(doc) == ["schema", "study", "goal", "start", "points", "better", "suggested", "picks", "notes"]
    assert strict(doc) == doc
    assert doc["better"] == {"ids": [], "unknown": []}
    assert doc["schema"] == 1 and doc["study"] == "study-1"
    assert doc["goal"] == {"measures": [
        {"kpi": "cost", "says": "cost", "direction": "lower", "unit": "%", "compared": "log",
         "at_worst": {"value": 0.1, "relative": True}},
        {"kpi": "drift", "says": "drift", "direction": "higher", "unit": "", "compared": "absolute", "at_worst": None},
    ]}
    assert doc["start"] == {"id": "s0", "values": {"cost": 100.0, "drift": -20.0, "picked": 8.0}}
    assert [p["id"] for p in doc["points"]] == ["s0", "a", "b", "c", "d", "e", "f"]
    points = {p["id"]: p for p in doc["points"]}
    assert points["a"] == {
        "id": "a", "settings": {"n": 2}, "round": 1, "values": {"cost": 80.0, "drift": -20.0, "picked": 10.0},
        "gain_pct": {"cost": pytest.approx(20.0), "drift": 0.0, "picked": pytest.approx(25.0)},
        # two sd of one run over root 4 runs: 0.01 and 0.2
        "noise_pct": {"cost": pytest.approx(100 * (1 - math.exp(-0.01))), "drift": pytest.approx(1.0), "picked": None},
        "beats_start": False, "full_data": True, "on_curve": True, "beaten_by": None, "broke": None, "rank": None,
    }
    assert points["b"]["values"] == {"cost": 105.0, "drift": -10.0}
    assert points["b"]["gain_pct"] == {"cost": pytest.approx(-5.0), "drift": 50.0, "picked": None}
    assert points["b"]["noise_pct"] == {
        "cost": pytest.approx(100 * (1 - math.exp(-0.02))), "drift": pytest.approx(2.0), "picked": None}
    assert points["s0"]["gain_pct"] == {"cost": 0.0, "drift": 0.0, "picked": 0.0}
    assert {i for i, p in points.items() if p["on_curve"]} == {"a", "b"}
    assert {i: p["beaten_by"] for i, p in points.items() if p["beaten_by"]} == {"s0": "a", "c": "a"}
    assert points["d"]["broke"] == "gives up more than 10 % on cost"
    assert points["d"]["values"] == {"cost": 130.0, "drift": 0.0, "picked": 8.0}
    assert points["f"]["broke"] == "late stops = 4 on case-1 (limit: at most 3)"
    assert points["e"] == {
        "id": "e", "settings": {"n": 6}, "round": 2, "values": {}, "gain_pct": {}, "noise_pct": {},
        "beats_start": False, "full_data": False, "on_curve": False, "beaten_by": None, "broke": None, "rank": None}
    assert doc["suggested"] == [{"id": "a", "why": "lowest cost"}, {"id": "b", "why": "best drift"}]
    assert doc["picks"] == {"allowed": 3, "used": []}
    assert doc["notes"] == [
        "7 combinations tried (the starting point among them) · 6 measured on every case · 2 of those on the curve",
        "A combination is left off the curve only when another is at least as good on every measure and clearly "
        "better, by more than the noise, on one.",
        "measures outside the goal that some combinations lack: orders picked (in 5 of 6)",
        "it ran nothing",
    ]


def _beyond(noise, **rows):
    base = [a_row("s0", cost=100.0, speed=50.0)]
    made = [a_row(i, runs=1, cost=v[0], speed=v[1]) for i, v in rows.items()]
    return document(study="s", goal=Goal((COST, SPEED)), start=START, rows=base + made, noise=noise, rules={})


def test_the_document_says_which_points_beat_the_start_on_every_measure_beyond_the_noise():
    noise = {"cost": MeasureNoise(0.01), "speed": MeasureNoise(0.01)}
    doc = _beyond(noise, win=(80.0, 60.0), costly=(80.0, 50.2), slow=(120.0, 80.0), same=(100.0, 50.0))
    flags = {p["id"]: p["beats_start"] for p in doc["points"]}
    # `win` is far beyond 2 sd on both; `costly` gains on speed by less than the margin; the start never beats itself
    assert flags == {"s0": False, "win": True, "costly": False, "slow": False, "same": False}
    assert doc["better"] == {"ids": ["win"], "unknown": []}


def test_a_measure_without_known_noise_counts_no_point_as_beyond_it():
    doc = _beyond({"cost": MeasureNoise(0.01)}, win=(80.0, 60.0))
    assert doc["better"] == {"ids": [], "unknown": ["deliveries per hour"]}
    assert not any(p["beats_start"] for p in doc["points"])


def test_the_sentence_of_better_points():
    name = {"a": "3", "b": "7", "c": "9"}.get
    assert better_sentence({"ids": ["a", "b"], "unknown": []}, name) == (
        "2 points are better than today on every measure, beyond the noise: combinations 3 and 7.")
    assert better_sentence({"ids": ["a"], "unknown": []}, name) == (
        "1 point is better than today on every measure, beyond the noise: combination 3.")
    assert better_sentence({"ids": ["a", "b", "c"], "unknown": []}, name).endswith("combinations 3, 7 and 9.")
    assert better_sentence({"ids": [], "unknown": []}, name) == (
        "No point is better than today on every measure beyond the noise: each one gives something up.")
    unknown = better_sentence({"ids": [], "unknown": ["deliveries per hour"]}, name)
    assert "the noise of deliveries per hour is not known" in unknown and "each one gives something up" not in unknown


def test_noise_pct_in_the_log_unit_is_on_the_scale_of_gain_pct_in_both_directions():
    """A gain of exactly the margin reads as `noise_pct`."""
    noise = {"cost": MeasureNoise(0.05, 4.0), "speed": MeasureNoise(0.05, 4.0)}
    margin = margin_of(noise["cost"], 3)
    rows = [a_row("s0", cost=100.0, speed=50.0),
            a_row("a", runs=3, cost=100.0 * math.exp(-margin), speed=50.0 * math.exp(margin))]
    point = document(study="s", goal=Goal((COST, SPEED)), start=START, rows=rows, noise=noise, rules={})["points"][1]
    assert point["noise_pct"] == pytest.approx(point["gain_pct"])
    assert point["noise_pct"]["cost"] < 100 * margin < point["noise_pct"]["speed"]


def test_the_document_says_the_ranking_and_the_goal_s_balance_or_levels():
    rows = twelve()
    goal = Goal((COST, SPEED), balance={"cost": 3.0, "speed": 1.0})
    doc = strict(document(study="s", goal=goal, start=START, rows=rows, noise={}, rules=RULES))
    assert doc["goal"]["balance"] == {"cost": 0.75, "speed": 0.25} and "levels" not in doc["goal"]
    ranked = {p["id"]: p["rank"] for p in doc["points"]}
    assert [i for i, _ in rank(rows, goal, START, noise={})] == sorted((i for i in ranked if ranked[i]), key=ranked.get)
    assert sorted(v for v in ranked.values() if v) == list(range(1, 11))
    assert ranked["screen"] is None and ranked["over"] is None
    levels = (Level("cost", "lower", (0.01, True)), Level("speed", "higher", (2.0, False)),
              Level("drift", "lower", (1.0, False)), Level("late", "higher"))
    goal = Goal((COST, SPEED, Measure("drift", "lower", says="drift")), levels=levels)
    per_case = {"late": [0.0, 5.0]}
    doc = strict(document(study="s", goal=goal, start=START, rows=rows, noise={}, rules=RULES, per_case=per_case,
                          picks={"allowed": 3, "used": [{"id": "c1"}]}))
    assert doc["goal"]["levels"] == [
        {"kpi": "cost", "says": "cost", "direction": "lower", "equal_within": {"value": 0.01, "relative": True}},
        {"kpi": "speed", "says": "deliveries per hour", "direction": "higher",
         "equal_within": {"value": 2.0, "relative": False}},
        {"kpi": "drift", "says": "drift", "direction": "lower", "equal_within": {"value": 1.0, "relative": False}},
        {"kpi": "late", "says": "late stops", "direction": "higher", "equal_within": None}]
    assert "balance" not in doc["goal"] and doc["picks"] == {"allowed": 3, "used": [{"id": "c1"}]}
    ranked = {p["id"]: p["rank"] for p in doc["points"]}
    found = rank(rows, goal, START, noise={}, per_case=per_case)
    assert [i for i, _ in found] == sorted((i for i in ranked if ranked[i]), key=ranked.get)
    # the goal's direction holds, whatever the harness says
    one = next(p for p in doc["points"] if p["id"] == "c0")
    assert one["gain_pct"]["drift"] == pytest.approx(100 * (-20.0 - rows[1].kpis["drift"]) / 20.0)
    assert {p["id"] for p in doc["points"] if p["on_curve"]}.isdisjoint({"screen", "over"})
    assert {s["id"] for s in doc["suggested"]}.isdisjoint({"screen", "over"})


def test_the_document_ranks_the_fourth_level_in_the_goal_s_direction_and_on_the_start_s_spread():
    levels = (Level("late", "lower", (1.0, False)), Level("speed", "higher", (0.05, True)),
              Level("drift", "higher", (0.2, True)), Level("cost", "higher"))
    goal = Goal((LATE, SPEED, DRIFT), levels=levels)
    rows = [a_row("s0", **START.values), a_row("a", **{**START.values, "cost": 1000.0}),
            a_row("b", **{**START.values, "cost": 2000.0})]
    ranks = []
    for per_case in (None, {"cost": [0.0, 5000.0]}):  # on a tenth of the start's value both are past counting
        doc = document(study="s", goal=goal, start=START, rows=rows, noise={}, rules=RULES, per_case=per_case)
        ranks.append([p["rank"] for p in doc["points"]])
        assert doc["points"][1]["gain_pct"]["cost"] == pytest.approx(900.0)  # higher is the goal's way here
    assert ranks == [[3, 1, 2], [3, 2, 1]]


def test_a_screen_row_is_never_on_the_curve_ranked_or_suggested_under_any_goal():
    rows = twelve()
    for goal in (
        Goal((COST,)), Goal((COST, SPEED)), Goal((COST, SPEED, DRIFT)),
        Goal((COST, SPEED), balance={"cost": 1, "speed": 1}),
        Goal((COST, SPEED), levels=(Level("cost", "lower", (0.01, True)), Level("speed", "higher"))),
    ):
        doc = document(study="s", goal=goal, start=START, rows=rows, noise={}, rules=RULES)
        for point in doc["points"]:
            if point["id"] in ("screen", "over"):
                assert not point["on_curve"] and point["rank"] is None
            assert point["beaten_by"] not in ("screen", "over")
        assert {s["id"] for s in doc["suggested"]}.isdisjoint({"screen", "over"})
        assert any(p["on_curve"] for p in doc["points"]) and doc["suggested"]
        assert [p["settings"] for p in doc["points"]] == [{}] * 12


def test_the_document_says_the_curve_s_size_and_nothing_of_noise_when_there_is_none():
    doc = document(study="s", goal=Goal((COST, SPEED)), start=START, rows=twelve(), noise={"cost": EXACT}, rules=RULES)
    on = sum(p["on_curve"] for p in doc["points"])
    assert doc["notes"] == [
        f"12 combinations tried (the starting point among them) · 11 measured on every case · {on} of those on the curve",
        "the noise of deliveries per hour is not known, so any difference in it counts",
        "measures outside the goal that some combinations lack: orders picked (in 0 of 11)",
    ]


def test_a_goal_measure_s_unknown_noise_is_said_and_a_known_one_or_another_measure_s_is_not():
    said = "the noise of {} is not known, so any difference in it counts"

    def notes(noise, goal=Goal((COST, SPEED))):
        found = document(study="s", goal=goal, start=START, rows=twelve(), noise=noise, rules=RULES)["notes"]
        return [note for note in found if "is not known" in note]

    assert notes({}) == [said.format("cost"), said.format("deliveries per hour")]
    assert notes({"speed": MeasureNoise(0.01)}) == [said.format("cost")]
    assert notes({"cost": EXACT, "speed": EXACT}) == []
    assert notes({"cost": EXACT}, Goal((COST,))) == []
    assert notes({"cost": EXACT}, Goal((COST, RULES["picked"]))) == [], "no combination has it: its own note says so"


def test_the_measures_outside_the_goal_that_some_lack_are_one_note_and_the_goal_s_one_each():
    rows = [a_row("s0", cost=100.0, speed=50.0, drift=-20.0), a_row("a", cost=90.0, drift=-20.0), a_row("b", cost=80.0)]
    rules = {**RULES, "more": Measure("more", "lower", says="more")}
    doc = document(study="s", goal=Goal((COST, SPEED)), start=START, rows=rows, noise={}, rules=rules)
    assert [note for note in doc["notes"] if " has " in note or " have " in note or " lack" in note] == [
        "1 of 3 combinations has deliveries per hour",
        "measures outside the goal that some combinations lack: drift (in 2 of 3); late stops, orders picked, more "
        "(each in 0 of 3)"]
    doc = document(study="s", goal=Goal((COST, DRIFT)), start=START, rows=rows, noise={}, rules={"speed": SPEED, "cost": COST})
    assert "measures outside the goal that some combinations lack: deliveries per hour (in 1 of 3)" in doc["notes"]
    doc = document(study="s", goal=Goal((COST,)), start=START, rows=rows, noise={}, rules={"cost": COST})
    assert not any("outside the goal" in note for note in doc["notes"])
    levels = (Level("cost", "lower", (1.0, False)), Level("speed", "higher", (1.0, False)),
              Level("drift", "higher", (1.0, False)), Level("late", "lower"))
    doc = document(study="s", goal=Goal((COST, SPEED, DRIFT), levels), start=START, rows=rows, noise={}, rules=RULES)
    assert "0 of 3 combinations have late stops" in doc["notes"], "the fourth level is in the goal"


def test_a_note_about_one_combination_is_in_the_singular():
    rows = [a_row("s0", cost=100.0, drift=-20.0), a_row("free", cost=0.0, drift=-30.0)]
    doc = document(study="s", goal=Goal((COST, DRIFT)), start=START, rows=rows, noise={}, rules=RULES)
    for said in ("2 combinations tried (the starting point among them) · 2 measured on every case · 1 of those on the curve",
                 "1 combination has a value of cost at or below 0, which cannot be compared as a percentage"):
        assert said in doc["notes"], doc["notes"]
    late = a_row("s0", cost=100.0, late=1.0)
    doc = document(study="s", goal=Goal((COST,)), start=START, rows=[late, rows[1]], noise={}, rules={"late": LATE})
    assert "measures outside the goal that some combinations lack: late stops (in 1 of 2)" in doc["notes"]
    doc = document(study="s", goal=Goal((COST, LATE)), start=START, rows=[late, rows[1]], noise={}, rules=RULES)
    assert "1 of 2 combinations has late stops" in doc["notes"]
    doc = document(study="s", goal=Goal((COST,)), start=START, rows=rows[:1], noise={}, rules=RULES)
    assert doc["notes"][0] == "1 combination tried (the starting point among them) · 1 measured on every case · 1 of those on the curve"


def test_a_positive_measure_s_value_at_or_below_0_is_counted_in_a_note():
    rows = [*twelve(), a_row("free", cost=0.0, speed=50.0, drift=-20.0, late=0.0),
            a_row("less", cost=-1.0, speed=50.0, drift=-20.0, late=0.0), a_row("seen", full=False, cost=0.0)]
    doc = document(study="s", goal=Goal((COST, SPEED)), start=START, rows=rows, noise={}, rules=RULES)
    said = "2 combinations have a value of cost at or below 0, which cannot be compared as a percentage"
    assert [note for note in doc["notes"] if "at or below 0" in note] == [said]  # drift and late are differences
    free = doc["points"][12]
    assert free["gain_pct"]["cost"] is None and not free["on_curve"] and free["broke"] is None
    plain = document(study="s", goal=Goal((COST, SPEED)), start=START, rows=twelve(), noise={}, rules=RULES)
    assert not any("at or below 0" in note for note in plain["notes"])


def test_without_a_row_of_the_starting_point_its_values_are_not_shown():
    """`Start.values` are what is compared: percent, for a normalised measure."""
    start = Start("s0", {"cost": 100.0})
    for rows in ([a_row("a", cost=90.0, shown={"cost": 3600.0})], [a_row("s0", full=False, cost=1.0)], []):
        doc = document(study="s", goal=Goal((COST,)), start=start, rows=rows, noise={}, rules={})
        assert doc["start"] == {"id": "s0", "values": {}}


def test_settings_and_picks_hold_no_number_json_does_not_have_and_are_deep_copies():
    nan, inf = math.nan, math.inf
    settings = {"a": nan, "b": [1.5, inf, {"c": -inf, "d": (nan, 2)}], "e": "nan", "f": True, "g": None}
    picks = {"allowed": 3, "used": [{"id": "s0", "gain": nan, "roles": {"cost": inf}}]}
    rows = [a_row("s0", settings=settings, cost=100.0), a_row("x", full=False, settings=settings)]
    doc = document(study="s", goal=Goal((COST,)), start=START, rows=rows, noise={}, rules={}, picks=picks)
    assert strict(doc) == doc
    for point in doc["points"]:
        assert point["settings"] == {
            "a": None, "b": [1.5, None, {"c": None, "d": [None, 2]}], "e": "nan", "f": True, "g": None}
    assert doc["picks"] == {"allowed": 3, "used": [{"id": "s0", "gain": None, "roles": {"cost": None}}]}
    doc["points"][0]["settings"]["b"][2]["c"] = doc["picks"]["used"][0]["roles"]["cost"] = 1
    assert settings["b"][2]["c"] == -inf and picks["used"][0]["roles"]["cost"] == inf
    assert doc["points"][1]["settings"]["b"][2]["c"] is None


def test_a_limit_no_number_can_say_never_reaches_the_document():
    for bad in (math.inf, math.nan):
        with pytest.raises(ValueError, match="cost: at_worst"):
            document(study="s", goal=Goal((limited(COST, (bad, False)),)), start=START, rows=twelve(), noise={}, rules=RULES)


def test_the_document_holds_copies():
    rows = twelve()
    picks = {"allowed": 3, "used": []}
    doc = document(study="s", goal=Goal((COST,)), start=START, rows=rows, noise={}, rules=RULES, picks=picks)
    doc["points"][0]["values"]["cost"] = doc["points"][0]["settings"]["n"] = -1.0
    doc["start"]["values"]["cost"] = doc["picks"]["allowed"] = -1.0
    assert rows[0].kpis["cost"] == START.values["cost"] == 100.0 and rows[0].settings == {} and picks["allowed"] == 3


def test_an_incomplete_row_with_the_id_of_a_full_one_takes_nothing_from_it():
    rows = [a_row("s0", cost=100.0), a_row("a", cost=90.0), a_row("a", full=False, cost=1.0, number=2),
            a_row("s0", full=False, cost=7.0)]
    doc = document(study="s", goal=Goal((COST,)), start=START, rows=rows, noise={}, rules=RULES)
    assert [(p["on_curve"], p["rank"], p["beaten_by"]) for p in doc["points"]] == [
        (False, 2, "a"), (True, 1, None), (False, None, None), (False, None, None)]
    assert rank(rows, Goal((COST,)), START, noise={}) == [("a", pytest.approx(math.log(100 / 90))), ("s0", 0.0)]


def test_a_normalised_measure_is_compared_in_percent_and_shown_as_it_is():
    start = Start("s0", {"cost": 100.0, "speed": 50.0})
    rows = [a_row("s0", cost=100.0, speed=50.0, shown={"cost": 4000.0}),
            a_row("a", cost=95.0, speed=50.0, shown={"cost": 4100.0})]  # more in total, less case by case
    rules = {"cost": COST, "speed": SPEED}
    doc = document(study="s", goal=Goal((COST,)), start=start, rows=rows, noise={}, rules=rules)
    assert doc["start"]["values"] == {"cost": 4000.0, "speed": 50.0}
    a = doc["points"][1]
    assert a["values"]["cost"] == 4100.0 and a["gain_pct"]["cost"] == pytest.approx(5.0) and a["rank"] == 1
    assert "cost is compared per case, each case counting the same" in doc["notes"]
    assert not any("deliveries per hour" in note for note in doc["notes"])


def test_an_absolute_at_worst_on_a_normalised_measure_is_read_at_the_start_s_shown_value():
    cost = Measure("cost", "lower", says="cost", positive=True, at_worst=(200.0, False))  # 5 % of 4000
    start = Start("s0", {"cost": 100.0})
    rows = [a_row("s0", cost=100.0, shown={"cost": 4000.0}),
            a_row("in", cost=104.9, shown={"cost": 4196.0}), a_row("out", cost=105.1, shown={"cost": 4204.0})]
    doc = document(study="s", goal=Goal((cost,)), start=start, rows=rows, noise={}, rules={})
    assert [p["broke"] for p in doc["points"]] == [None, None, "gives up more than 200 on cost"]


def test_a_starting_value_of_0_gives_no_percentages():
    start = Start("s0", {"cost": 100.0, "late": 0.0})
    rows = [a_row("s0", cost=100.0, late=0.0), a_row("a", cost=120.0, late=-3.0), a_row("b", cost=99.0, late=2.0)]
    late = Measure("late", "lower", says="late stops", unit="stops", positive=True, at_worst=(0.1, True))
    noise = {"late": MeasureNoise(0.5)}
    doc = strict(document(study="s", goal=Goal((COST, late)), start=start, rows=rows, noise=noise, rules=RULES))
    for point in doc["points"]:
        assert point["gain_pct"]["late"] is None and point["noise_pct"]["late"] is None
        assert point["broke"] is None  # a share of 0 is no limit
    assert doc["goal"]["measures"][1]["unit"] == "stops" and doc["goal"]["measures"][1]["compared"] == "absolute"
    assert {p["id"] for p in doc["points"] if p["on_curve"]} == {"s0", "a", "b"}
    note = "the limit on late stops could not be read because the starting point has the value 0"
    assert note in doc["notes"]
    plain = Measure("late", "lower", says="late stops", at_worst=(1.0, False))  # a number can be read
    doc = document(study="s", goal=Goal((COST, plain)), start=start, rows=rows, noise={}, rules=RULES)
    assert [p["broke"] for p in doc["points"]] == [None, None, "gives up more than 1 on late stops"]
    assert note not in doc["notes"]


def test_a_measure_no_combination_has_gives_an_empty_curve_and_says_so():
    picked = RULES["picked"]
    rows = twelve()
    even = Goal((COST, picked), balance={"cost": 1, "picked": 1})
    start = Start("s0", {**START.values, "picked": 8.0})
    doc = strict(document(study="s", goal=even, start=start, rows=rows, noise={}, rules=RULES))
    assert "0 of 11 combinations have orders picked" in doc["notes"]
    assert "12 combinations tried (the starting point among them) · 11 measured on every case · 0 of those on the curve" in doc["notes"]
    assert doc["suggested"] == [] and not any(p["on_curve"] or p["rank"] or p["beaten_by"] for p in doc["points"])
    doc = strict(document(study="s", goal=Goal((COST, picked)), start=START, rows=rows, noise={}, rules=RULES))
    assert "the starting point has no orders picked, so nothing can be compared with it on that" in doc["notes"]
    doc = strict(document(study="s", goal=Goal((picked,)), start=Start("s0", {}), rows=[], noise={}, rules={}))
    assert doc["points"] == [] and doc["notes"][0] == "0 combinations tried · 0 measured on every case · 0 of those on the curve"


def test_the_document_has_no_number_json_does_not_have():
    start = Start("s0", {"cost": 5e-324, "drift": -5e-324, "speed": math.nan})
    rows = [a_row("s0", cost=5e-324, drift=-5e-324, speed=math.nan),
            a_row("a", cost=1.7e308, drift=1.7e308, speed=math.inf),
            a_row("b", cost=-1.0, drift=math.nan, speed=1.0)]
    noise = {"cost": MeasureNoise(1e4), "drift": MeasureNoise(1.0)}
    for direction in ("higher", "lower"):
        goal = Goal((Measure("cost", direction, positive=True), Measure("drift", direction)))
        doc = document(study="s", goal=goal, start=start, rows=rows, noise=noise, rules={"speed": SPEED})
        assert strict(doc) == doc
        assert doc["start"]["values"] == {"cost": 5e-324, "drift": -5e-324}
        assert doc["points"][1]["values"] == {"cost": 1.7e308, "drift": 1.7e308}
        assert doc["points"][1]["gain_pct"]["drift"] is None  # infinitely many percent
        assert doc["points"][2]["gain_pct"]["cost"] is None


# -- what may be given up --------------------------------------------------

AT_WORST = [
    # measure, at_worst, a value just inside, one just outside, the sentence
    (COST, (0.1, True), 109.99, 110.01, "gives up more than 10 % on cost"),
    (SPEED, (0.1, True), 45.01, 44.99, "gives up more than 10 % on deliveries per hour"),
    (DRIFT, (0.07, True), -21.39, -21.41, "gives up more than 7 % on drift"),
    (LATE, (2.5, False), 2.49, 2.51, "gives up more than 2.5 on late stops"),
    (DRIFT, (3.0, False), -22.99, -23.01, "gives up more than 3 on drift"),
    (COST, (25.0, False), 124.99, 125.01, "gives up more than 25 on cost"),
    (SPEED, (20.0, False), 30.01, 29.99, "gives up more than 20 on deliveries per hour"),
]


def limited(measure, at_worst):
    return Measure(measure.kpi, measure.direction, measure.says, measure.unit, measure.positive, at_worst)


@pytest.mark.parametrize("measure, at_worst, inside, outside, says", AT_WORST)
def test_at_worst_in_both_units_and_both_forms(measure, at_worst, inside, outside, says):
    rows = [a_row("s0", **START.values)]
    for name, value in (("in", inside), ("out", outside)):
        rows.append(a_row(name, **{**START.values, measure.kpi: value}))
    goal = Goal((limited(measure, at_worst),))
    doc = document(study="s", goal=goal, start=START, rows=rows, noise={}, rules=RULES)
    assert [p["broke"] for p in doc["points"]] == [None, None, says]
    assert doc["points"][2]["beaten_by"] is None and doc["points"][2]["rank"] is None
    assert [i for i, _ in rank(rows, goal, START, noise={})] == ["s0", "in"]
    # a loss beyond it by less than the noise margin breaks nothing
    noise = {measure.kpi: MeasureNoise(0.02 * abs(gain_of(measure, START, outside)))}
    doc = document(study="s", goal=goal, start=START, rows=rows, noise=noise, rules=RULES)
    assert [p["broke"] for p in doc["points"]] == [None, None, None]


def test_at_worst_reads_the_margin_of_the_smaller_run_count_of_the_combination_and_the_start():
    goal = Goal((limited(COST, (0.1, True)),))
    noise = {"cost": MeasureNoise(0.02)}  # a margin of 4 % at one run, 2 % at four
    value = 100.0 * math.exp(math.log(1.1) + 0.03)
    for mine, theirs, broke in ((1, 1, False), (4, 4, True), (4, 1, False), (1, 4, False)):
        rows = [a_row("s0", runs=theirs, cost=100.0), a_row("a", runs=mine, cost=value)]
        doc = document(study="s", goal=goal, start=START, rows=rows, noise=noise, rules={})
        assert bool(doc["points"][1]["broke"]) is broke, (mine, theirs)


@pytest.mark.parametrize("at_worst", [(1.0, True), (3.0, True), (50.0, False), (80.0, False)])
def test_allowing_to_give_up_everything_never_breaks_at_worst_on_a_positive_measure(at_worst):
    rows = [a_row("s0", speed=50.0), a_row("a", speed=1e-9)]
    doc = document(study="s", goal=Goal((limited(SPEED, at_worst),)), start=START, rows=rows, noise={}, rules={})
    assert [p["broke"] for p in doc["points"]] == [None, None]


def test_the_start_never_breaks_at_worst_and_what_breaks_it_beats_nobody():
    goal = Goal((limited(COST, (0.1, True)), SPEED))
    rows = [a_row("s0", cost=150.0, speed=50.0),  # its row may read differently from its values (a pooled one)
            a_row("a", cost=140.0, speed=70.0), a_row("b", cost=109.0, speed=60.0)]
    doc = document(study="s", goal=goal, start=START, rows=rows, noise={}, rules={})
    points = {p["id"]: p for p in doc["points"]}
    assert points["s0"]["broke"] is None and points["s0"]["beaten_by"] == "b"
    assert points["a"]["broke"] and not points["a"]["on_curve"]
    assert points["b"]["on_curve"]
    # a limit the start breaks is another thing
    rows[0] = a_row("s0", broke="breaks a limit", cost=100.0, speed=50.0)
    doc = document(study="s", goal=goal, start=START, rows=rows, noise={}, rules={})
    assert doc["points"][0]["broke"] == "breaks a limit" and not doc["points"][0]["on_curve"]


def test_what_breaks_at_worst_does_not_stretch_the_balance_s_ranges():
    rows = [a_row("s0", cost=100.0, speed=50.0), a_row("a", cost=90.0, speed=49.0), a_row("b", cost=95.0, speed=51.0)]
    goal = Goal((COST, limited(SPEED, (0.1, True))), balance={"cost": 1, "speed": 1})
    wild = [*rows, a_row("out", cost=1.0, speed=2.0)]
    assert rank(wild, goal, START, noise={}) == rank(rows, goal, START, noise={})
    assert len(rank(rows, goal, START, noise={})) == 3


def test_a_row_breaks_a_limit_by_its_gate_a_violation_it_was_stopped_before_or_what_it_gives_up():
    measures, bases = (limited(COST, (0.1, True)), SPEED), {"cost": 100.0, "speed": 50.0}
    twin = {"rejected": True, "behaviour_twin_id": "b"}
    over, fine = {"a": 1.0, "guardrail_violation": 0.5}, {"a": 1.0, "guardrail_violation": 0.0}
    lost, kept = {"cost": -math.log(1.2), "speed": 1.0}, {"cost": -math.log(1.05), "speed": -5.0}

    def breaks(gain=kept, margin=0.0, **changes):
        return breaks_limit(a_full_row(**changes), "full", measures, START, bases, gain, {"cost": margin, "speed": 0.0})

    assert not breaks()
    assert breaks(gated="missed = 2 > 0") and breaks(gated="missed = 2 > 0", stages_reached=["screen"])
    assert not breaks(**twin, kpis=fine)  # judged by its own numbers, whatever the one it repeats broke
    assert breaks(**twin, kpis=over)
    assert not breaks(kpis=over)  # no repeat: its limits were judged by the search
    assert not breaks(**twin, kpis=over, stages_reached=["screen"])  # not of every case
    assert breaks(gain=lost) and breaks(gain=lost, **twin)
    assert not breaks(gain=lost, margin=0.1)
    assert not breaks(gain=lost, id="s0")  # the start never gives up too much of itself
    assert breaks(id="s0", gated="missed = 2 > 0")


def test_a_twin_breaks_a_limit_by_a_gate_of_the_config_its_own_numbers_break():
    """A twin is stopped before `evaluate.gates` is judged (issue 108): its own numbers are judged here."""
    gates = (GateConfig("missed", max=0), GateConfig("served", min=3))
    twin = {"rejected": True, "behaviour_twin_id": "b"}

    def breaks(**changes):
        gain, bases = {"cost": 0.1, "speed": 1.0}, {"cost": 100.0, "speed": 50.0}
        return breaks_limit(a_full_row(**changes), "full", (COST, SPEED), START, bases, gain, {"cost": 0.0, "speed": 0.0},
                            gates=gates)

    assert breaks(**twin, kpis={"a": 1.0, "missed": 2.0}) and breaks(**twin, kpis={"a": 1.0, "served": 2.0})
    assert not breaks(**twin, kpis={"a": 1.0, "missed": 0.0, "served": 3.0})
    assert not breaks(**twin, kpis={"a": 1.0})  # a measure that is not there is not judged, as in the search
    assert not breaks(kpis={"a": 1.0, "missed": 2.0})  # no repeat: the search judged its gates
    assert not breaks(**twin, kpis={"a": 1.0, "missed": 2.0}, stages_reached=["screen"])  # not of every case
    assert over_limit(a_full_row(**twin, kpis={"a": 1.0, "missed": 2.0}), "full", gates)
    assert not over_limit(a_full_row(**twin, kpis={"a": 1.0, "missed": 2.0}), "full")


@pytest.mark.parametrize("measure, at_worst, inside, outside, says", AT_WORST)
def test_loses_too_much_is_the_document_s_rule_at_the_start_s_own_value(measure, at_worst, inside, outside, says):
    m, base = limited(measure, at_worst), START.values[measure.kpi]
    for value, loses in ((inside, False), (outside, True)):
        assert loses_too_much(m, START, base, gain_of(m, START, value), 0.0) is loses
    out = gain_of(m, START, outside)
    assert not loses_too_much(m, START, base, out, 0.02 * abs(out))  # beyond it, but within the noise margin
    assert not loses_too_much(measure, START, base, -1e9, 0.0)  # no limit


@pytest.mark.parametrize("measure, at_worst, base, inside, outside", [
    # the log unit, a stage's own start above 0: a share of it, or so many units of it
    (COST, (0.1, True), 10.0, 10.99, 11.01),
    (SPEED, (0.1, True), 10.0, 9.01, 8.99),
    (COST, (25.0, False), 10.0, 34.9, 35.1),
    (SPEED, (4.0, False), 10.0, 6.01, 5.99),
    (SPEED, (10.0, False), 10.0, 1e-9, None),  # all of it may be given up
    # ... at 0 (a share of it is no number) and below 0: differences
    (COST, (0.1, True), 0.0, 1e9, None),
    (COST, (2.5, False), 0.0, 2.49, 2.51),
    (SPEED, (2.5, False), 0.0, -2.49, -2.51),
    (COST, (0.1, True), -5.0, -4.51, -4.49),
    (SPEED, (30.0, False), -5.0, -34.9, -35.1),
    # the absolute unit
    (DRIFT, (0.07, True), -10.0, -10.69, -10.71),
    (DRIFT, (0.07, True), 10.0, 9.31, 9.29),
    (DRIFT, (0.07, True), 0.0, -1e9, None),
    (DRIFT, (3.0, False), -10.0, -12.99, -13.01),
])
def test_loses_too_much_at_a_stage_s_own_start_is_a_loss_against_that(measure, at_worst, base, inside, outside):
    m = limited(measure, at_worst)
    assert not loses_too_much(m, START, base, gain_from(m, START, base, inside), 0.0)
    assert not loses_too_much(m, START, base, 0.0, 0.0)
    if outside is not None:
        gain = gain_from(m, START, base, outside)
        assert loses_too_much(m, START, base, gain, 0.0)
        assert not loses_too_much(m, START, base, gain, abs(gain))


def test_nothing_in_the_document_says_better_or_use():
    goal = Goal((limited(COST, (0.1, True)), SPEED, limited(LATE, (0.1, True))), balance={"cost": 1, "speed": 1, "late": 1})
    rows = [*twelve(), a_row("x", cost=300.0, speed=1.0), a_row("y", cost=90.0, shown={"cost": 5.0})]
    doc = document(study="s", goal=goal, start=START, rows=rows, noise={"cost": MeasureNoise(0.01)}, rules=RULES)
    said = [*(n for n in doc["notes"] if n != CURVE_NOTE), *(s["why"] for s in doc["suggested"]), *(p["broke"] or "" for p in doc["points"])]
    assert len(doc["notes"]) >= 5 and any("gives up" in line for line in said)
    words = " ".join(said).lower().replace(",", " ").split()
    for word in ("better", "use", "kpi", "seed", "generation", "instance", "baseline", "config", "candidate"):
        assert word not in words
