"""The toy trade-offs of `benchmarks/tradeoff_toys.py`: the known curves, and (slow) whole
searches on them. All data is made up."""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from statistics import fmean

import pytest

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
if str(BENCHMARKS) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS))

import tradeoff_toys  # noqa: E402
from tradeoff_toys import PROBLEMS, bend_gap, figures, in_process, mean_se, weighted_sum  # noqa: E402

from evolvekit.evaluate import cascade, noise, stages, tradeoff  # noqa: E402
from evolvekit.evaluate.tradeoff import area_share, corner  # noqa: E402

TWO, THREE = PROBLEMS["two"], PROBLEMS["three"]
SEEDS = range(30, 38)
"""Of the whole runs: chosen before any of them was run on these problems."""


# -- the problems ------------------------------------------------------------


def test_the_gains_of_two_measures_by_hand():
    costs = TWO.costs({"t": 0.5, "x1": 0.7, "x2": 0.6})
    assert costs == pytest.approx({"cost1": math.exp(-0.08), "cost2": math.exp(-0.08)})  # 0.4 * 0.25 - 0.4 * 0.05
    start = (0.4 * 0.15**2 - 0.12, 0.4 * 0.85**2 - 0.12)
    assert TWO.gains(costs) == pytest.approx([0.08 - g for g in start])
    assert TWO.gains(TWO.costs(TWO.start)) == (0.0, 0.0)
    assert TWO.middle == pytest.approx([0.1 - g for g in start])
    assert TWO.best == pytest.approx([0.4 - g for g in start])


def test_the_gains_of_three_measures_by_hand():
    costs = THREE.costs({"t": 0.2, "u": 0.25, "x1": 0.7, "x2": 0.7})
    assert costs == pytest.approx({f"cost{k + 1}": math.exp(-0.4 * s**2) for k, s in enumerate((0.2, 0.2, 0.6))})
    start = [0.4 * s**2 - 0.12 for s in (0.15, 0.85 * 0.15, 0.85 * 0.85)]
    assert THREE.gains(THREE.costs(THREE.start)) == (0.0, 0.0, 0.0)
    assert THREE.middle == pytest.approx([0.4 / 9 - g for g in start])
    assert THREE.best == pytest.approx([0.4 - g for g in start])


@pytest.mark.parametrize("problem", PROBLEMS.values(), ids=PROBLEMS)
def test_the_known_curve_is_the_best_there_is(problem):
    assert len(problem.known) == {"two": 401, "three": 861}[problem.name]
    for pct in (0.0, 10.0):
        at = corner(problem.measures, problem.started, pct)
        assert area_share(problem.known, problem.known, at) == 1.0
    draw = random.Random(1)
    for _ in range(300):
        values = {name: draw.random() for name in problem.start}
        best = problem.gains_at(problem.shares(values))  # the same shares with d = 0
        assert all(g <= k for g, k in zip(problem.gains(problem.costs(values)), best))
    curve, beaten = tradeoff.curve(
        {str(i): dict(zip(problem.kpis, gains)) for i, gains in enumerate(problem.known)},
        lambda runs: dict.fromkeys(problem.kpis, 0.0), runs={})
    assert len(curve) == len(problem.known) and not beaten


@pytest.mark.parametrize("problem", PROBLEMS.values(), ids=PROBLEMS)
def test_the_middle_lies_on_the_worse_side_of_the_chord(problem):
    """The curve bends inwards: the average of its ends is better on every measure
    than its middle, so every weighted sum ranks one of the ends before it."""
    size = len(problem.kpis)
    ends = [problem.gains_at([float(k == end) for k in range(size)]) for end in range(size)]
    assert all(m < fmean(column) for m, column in zip(problem.middle, zip(*ends)))
    draw = random.Random(2)
    for _ in range(100):
        weights = [draw.random() for _ in range(size)]
        of = lambda gains: sum(w * g for w, g in zip(weights, gains))  # noqa: E731
        assert of(problem.middle) < max(map(of, ends))


@pytest.mark.parametrize("problem", PROBLEMS.values(), ids=PROBLEMS)
def test_the_figures_of_the_known_curve_and_of_the_start(problem):
    known = figures(problem, problem.known)
    assert known["area 0"] == known["area 10"] == 1.0
    assert [known[f"arm {k + 1}"] for k in range(len(problem.kpis))] == [1.0] * len(problem.kpis)
    assert known["bend gap"] == pytest.approx(0.0, abs=0.01)  # (1/3, 1/3, 1/3) is no point of the 40-step grid
    start = figures(problem, [problem.gains(problem.costs(problem.start))])
    assert start["area 0"] == 0.0 < start["area 10"] < 1.0
    assert start["bend gap"] == pytest.approx(min(-m for m in problem.middle))


def test_the_bend_gap_is_the_best_combination_s_worst_measure():
    m = TWO.middle
    assert bend_gap(TWO, [m]) == 0.0
    assert bend_gap(TWO, [(m[0] - 0.02, m[1] + 1.0), (m[0] + 1.0, m[1] - 0.05)]) == pytest.approx(-0.02)
    assert bend_gap(TWO, [(m[0] + 0.01, m[1] + 0.03)]) == pytest.approx(0.01)


def test_the_standard_error_is_the_sd_over_the_root_of_the_number():
    assert mean_se([1.0, 3.0]) == pytest.approx((2.0, 1.0))
    assert tradeoff_toys._cell("bend gap", [-0.5]) == "-0.5000 ± –"
    assert tradeoff_toys._cell("arm 1", [0.5, 0.7]) == "60.0 ± 10.0"


def test_the_figures_by_round_are_of_what_was_found_by_then(monkeypatch):
    first, second = (0.2 * TWO.best[0], 0.1), (TWO.best[0], 0.0)
    monkeypatch.setattr(tradeoff_toys, "search", lambda *args, **kw: [(0, (0.0, 0.0)), (1, first), (2, second)])
    early, late = tradeoff_toys.by_round(TWO, 0, rounds=(1, 2))
    assert (early["runs"], late["runs"]) == (1.0, 2.0)
    assert early["arm 1"] == pytest.approx(0.2) and late["arm 1"] == 1.0


def test_the_script_needs_a_run_at_least_and_says_so(capsys, monkeypatch):
    with pytest.raises(SystemExit) as stopped:
        tradeoff_toys.main(["--seeds", "0"])
    assert stopped.value.code == 2
    assert "--seeds: at least 1 run of the search is needed, got 0" in capsys.readouterr().err
    monkeypatch.setattr(tradeoff_toys, "search", lambda *args, **kw: [(0, (0.0, 0.0)), (1, TWO.middle)])
    assert tradeoff_toys.main(["--seeds", "1", "--problem", "two"]) == 0
    said = capsys.readouterr().out
    assert "weighted sum" in said and "± –" in said and "nan" not in said


# -- a run in this process -----------------------------------------------------


def test_the_weighted_sum_stands_in_for_the_score_and_goes_again():
    spans, weights = {"cost1": (0.0, 1.0), "cost2": (-1.0, 1.0)}, {"cost1": 0.75, "cost2": 0.25}
    before = tradeoff.balance_score
    gain = {"cost1": 0.5, "cost2": 0.0}  # f = 0.5 and 0.5
    with weighted_sum():
        assert tradeoff.balance_score is noise.balance_score is not before
        assert tradeoff.balance_score(gain, spans, weights, TWO.measures) == pytest.approx(0.5 + 0.05)
        assert tradeoff.balance_score({"cost1": 1.0, "cost2": -1.0}, spans, weights, TWO.measures) == pytest.approx(0.8)
    assert tradeoff.balance_score is noise.balance_score is before
    assert before(gain, spans, weights, TWO.measures) == pytest.approx(0.5 / 0.75 + 0.05)


def test_an_evaluation_in_process_replaces_the_command_and_the_module(tmp_path):
    from evolvekit.evaluate.stages import Configuration

    class Stage:
        id, seeds = "full", 1

    settings = tmp_path / "c.params.json"
    settings.write_text('{"t": 0.25}', encoding="utf-8")
    module = tmp_path / "c.py"
    module.write_text("def configure():\n    return {'t': 0.25}\n", encoding="utf-8")
    before = cascade.run_command_stage, stages._resolve_parameters
    with in_process(lambda values, seed: {"cost1": values["t"] + seed}):
        one = cascade.run_command_stage(module, Stage, configuration=Configuration(json_path=settings), cache=None)
        three = cascade.run_command_stage(module, Stage, configuration=Configuration(json_path=settings), seeds=(0, 1, 2))
        assert stages._resolve_parameters(module, 1.0) == ({"t": 0.25}, None)
    assert (cascade.run_command_stage, stages._resolve_parameters) == before
    assert (one.ok, one.kpis, one.seed_runs, one.seed_list) == (True, {"cost1": 0.25}, {"cost1": [0.25]}, (0,))
    assert (three.kpis, three.seed_runs, three.seed_list) == ({"cost1": 1.25}, {"cost1": [0.25, 1.25, 2.25]}, (0, 1, 2))


def test_a_search_is_seeded_and_says_the_true_gains():
    """Three rounds, with noise (from the second on it decides what is bred): the same run twice."""
    once, again = (tradeoff_toys.search(TWO, 3, noise=0.03, rounds=3) for _ in range(2))
    assert once == again and {number for number, _ in once} == {0, 1, 2, 3} and 15 <= len(once) <= 25
    assert once[0] == (0, (0.0, 0.0))  # its noisy costs are not what is reported
    assert tradeoff_toys.search(TWO, 4, noise=0.03, rounds=3) != once


# -- whole runs ----------------------------------------------------------------


def _ends(problem) -> list[dict[str, float]]:
    """The figures after 160 runs, per seed."""
    return [tradeoff_toys.by_round(problem, seed, rounds=(tradeoff_toys.ROUNDS,))[0] for seed in SEEDS]


def _means(runs) -> dict[str, float]:
    said = {name: mean_se([run[name] for run in runs]) for name in runs[0]}
    print({name: f"{mean:.4f} (SE {se:.4f})" for name, (mean, se) in said.items()})
    return {name: mean for name, (mean, _) in said.items()}


@pytest.fixture(scope="module")
def two_found():
    return _ends(TWO)


@pytest.mark.slow
def test_a_search_of_two_measures_finds_the_bend_and_the_arms(two_found):
    said = _means(two_found)
    assert said["bend gap"] >= -0.03
    assert min(said["arm 1"], said["arm 2"]) >= 0.65


@pytest.mark.slow
def test_a_weighted_sum_stays_further_from_the_bend(two_found):
    """Without noise, on this problem: the same searches with a weighted sum as the score."""
    with weighted_sum():
        summed = _ends(TWO)
    _means(summed)
    ahead = [mine["bend gap"] - other["bend gap"] for mine, other in zip(two_found, summed)]
    mean, se = mean_se(ahead)
    print(f"the bend gap, the score's less the weighted sum's: {mean:+.4f} (SE {se:.4f})")
    assert mean > 0.0


@pytest.mark.slow
def test_a_search_of_three_measures_finds_the_bend_and_the_arms():
    said = _means(_ends(THREE))
    assert said["bend gap"] >= -0.035
    assert min(said["arm 1"], said["arm 2"], said["arm 3"]) >= 0.4
