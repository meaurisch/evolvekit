"""The model step of a study that trades measures, ranking what was tried by the trade-off itself
(`tuning.TRADEOFF_MODEL`): the good set is the best curve, its spread decides a tie, and a study of
one goal, or the switch off, proposes exactly what it did before. All data is made up.
"""

from __future__ import annotations

import random

import pytest

from evolvekit.search import tuning
from evolvekit.search.tuning import Observation, n_good, propose_tpe_scored, tradeoff_ranked
from evolvekit.space import ParameterSpace
from tests.test_tradeoff_search import World, a_config, a_run


def a_space() -> ParameterSpace:
    return ParameterSpace.parse({
        "x": {"type": "float", "low": 0.0, "high": 1.0, "default": 0.5},
        "mode": {"type": "choice", "choices": ["a", "b"], "default": "a"},
    })


def tried(seed: int = 3, n: int = 30) -> list[Observation]:
    """`n` combinations with a rank score and two gains that pull apart, so many lie off the curve."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        x = rng.random()
        mode = rng.choice(["a", "b"])
        lag = 0.4 * rng.random()  # how far behind the curve it is
        goals = (x - lag, 1.0 - x * x - lag + (0.1 if mode == "b" else 0.0))
        out.append(Observation({"x": x, "mode": mode}, -float(i + 1), goals))
    return out


@pytest.fixture
def switched_on(monkeypatch):
    monkeypatch.setattr(tuning, "TRADEOFF_MODEL", True)


def test_the_switch_is_off_by_default():
    assert tuning.TRADEOFF_MODEL is False


def dominated(a, b) -> bool:
    """`a` is beaten by `b`: no worse on any goal, better on one (higher is better)."""
    return all(y >= x for x, y in zip(a, b)) and any(y > x for x, y in zip(a, b))


def test_the_good_set_is_on_the_curve_whatever_the_rank_score_says():
    # The rank score puts a combination far behind the curve first: it is not good.
    observations = [
        Observation({"x": 0.5}, -1.0, (0.0, 0.0)),   # first by the score, beaten by the three below
        Observation({"x": 0.1}, -2.0, (1.0, 5.0)),
        Observation({"x": 0.2}, -3.0, (3.0, 3.0)),
        Observation({"x": 0.3}, -4.0, (5.0, 1.0)),
    ] + [Observation({"x": 0.9}, -float(5 + i), (-1.0 - i, -1.0 - i)) for i in range(8)]
    ranked = tradeoff_ranked(observations)
    good = ranked[:n_good(len(ranked))]
    assert len(good) == 2
    assert all(o.goals != (0.0, 0.0) for o in good)
    front = [o.goals for o in observations if not any(dominated(o.goals, p.goals) for p in observations)]
    assert all(o.goals in front for o in good)


def test_the_curve_comes_first_then_the_next_curve():
    observations = tried()
    ranked = tradeoff_ranked(observations)
    assert sorted(map(id, ranked)) == sorted(map(id, observations))
    # No combination is ranked above one that beats it.
    for i, o in enumerate(ranked):
        assert not any(dominated(o.goals, later.goals) for later in ranked[i + 1:])


def test_a_tie_on_the_curve_keeps_the_curve_spread():
    # Five on the curve, three of them crowded together: two good places go to points far apart, not to the crowd.
    curve = [(0.0, 10.0), (4.9, 5.1), (5.0, 5.0), (5.1, 4.9), (10.0, 0.0)]
    observations = [Observation({"x": i / 10}, -float(i), goals) for i, goals in enumerate(curve)]
    observations += [Observation({"x": 0.9}, -float(10 + i), (-5.0 - i, -5.0 - i)) for i in range(7)]
    good = tradeoff_ranked(observations)[:n_good(len(observations))]
    crowd = {(4.9, 5.1), (5.0, 5.0), (5.1, 4.9)}
    assert sum(o.goals in crowd for o in good) <= 1


def test_those_without_both_goals_come_after_by_their_rank_score():
    observations = tried(n=12) + [Observation({"x": 0.5, "mode": "a"}, -100.0 - i) for i in range(4)]
    ranked = tradeoff_ranked(observations)
    assert [o.fitness for o in ranked[-4:]] == [-100.0, -101.0, -102.0, -103.0]


def test_switched_on_the_proposal_follows_the_curve_not_the_score(switched_on):
    # The rank score favours x near 0.1, the curve lies at x near 0.9: the good density sits on the curve.
    observations = [Observation({"x": 0.05 + 0.01 * i, "mode": "a"}, -float(i + 1), (-5.0 - i, -5.0 - i))
                    for i in range(10)]
    observations += [Observation({"x": 0.85 + 0.01 * i, "mode": "a"}, -float(20 + i), (float(i), float(9 - i)))
                     for i in range(10)]
    proposal, _ = propose_tpe_scored(a_space(), observations, random.Random(1))
    assert proposal["x"] > 0.5
    without = [Observation(o.values, o.fitness) for o in observations]
    proposal, _ = propose_tpe_scored(a_space(), without, random.Random(1))
    assert proposal["x"] < 0.5


def test_switched_off_the_goals_change_nothing():
    observations = tried()
    without = [Observation(o.values, o.fitness) for o in observations]
    for seed in range(5):
        assert (propose_tpe_scored(a_space(), observations, random.Random(seed))
                == propose_tpe_scored(a_space(), without, random.Random(seed)))


def test_switched_on_a_study_of_one_goal_proposes_what_it_did(monkeypatch):
    # One goal: observations carry no goals (or one), and the switch changes no draw.
    one = [Observation(o.values, o.fitness) for o in tried()]
    single = [Observation(o.values, o.fitness, (o.fitness,)) for o in tried()]
    before = [propose_tpe_scored(a_space(), one, random.Random(seed)) for seed in range(5)]
    monkeypatch.setattr(tuning, "TRADEOFF_MODEL", True)
    assert [propose_tpe_scored(a_space(), one, random.Random(seed)) for seed in range(5)] == before
    assert [propose_tpe_scored(a_space(), single, random.Random(seed)) for seed in range(5)] == before


# -- the driver hands the model step both gains ---------------------------------------------


@pytest.fixture
def world(monkeypatch):
    return World().install(monkeypatch)


def test_switched_off_the_driver_hands_the_model_step_what_it_did(tmp_path, world):
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, generations=3))
    observations = driver._observations()
    assert observations and all(o.goals is None for o in observations)


def test_switched_on_each_finished_combination_carries_its_gains(tmp_path, world, monkeypatch):
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, generations=3))
    off = driver._observations()
    monkeypatch.setattr(tuning, "TRADEOFF_MODEL", True)
    on = driver._observations()
    assert [(o.values, o.fitness) for o in on] == [(o.values, o.fitness) for o in off]
    final = driver.config.final_stage.id
    finished = {id(c.params): c for c in driver.archive if c.competes and c.fitness is not None and c.params}
    carried = [o for o in on if o.goals is not None]
    assert carried
    for o in carried:
        gains = driver.book.gains(final, finished[id(o.values)].stage_measures[final])
        assert o.goals == tuple(gains[m.kpi] for m in driver.book.measures)


def test_a_one_goal_run_switched_on_is_the_same_run(tmp_path, world, monkeypatch):
    score = {"objective": "cost", "direction": "minimize"}
    _, before = a_run(tmp_path, config=a_config(tmp_path, generations=4, score=score), run="before")
    observed_before = a_run(tmp_path, config=a_config(tmp_path, generations=4, score=score), run="again")[0]
    monkeypatch.setattr(tuning, "TRADEOFF_MODEL", True)
    driver, after = a_run(tmp_path, config=a_config(tmp_path, generations=4, score=score), run="after")
    assert [(c.params, c.fitness) for c in driver.archive] == [(c.params, c.fitness) for c in observed_before.archive]
    assert after.generations == before.generations


def test_a_trade_off_run_switched_on_runs_and_uses_the_model(tmp_path, world, monkeypatch):
    monkeypatch.setattr(tuning, "TRADEOFF_MODEL", True)
    driver, summary = a_run(tmp_path, config=a_config(tmp_path, generations=6))
    assert not summary.aborted
    assert any(c.operator == "param_tpe" for c in driver.archive)
