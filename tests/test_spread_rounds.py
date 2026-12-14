"""`search.spread_rounds`: the first rounds of a search are a spread over the whole box."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from evolvekit.config import ConfigError, build_config
from evolvekit.harness.compile import spread_rounds
from evolvekit.harness.plan import Plan, RoundRecord, converged
from evolvekit.search.driver import Driver
from tests.test_sweep import _driver

PARAMETERS = {
    "neighbours": {"type": "int", "low": 2, "high": 30, "default": 8},
    "accept_worse": {"type": "float", "low": 0.0, "high": 0.05, "default": 0.0},
    "init": {"type": "choice", "choices": ["random", "nearest"], "default": "random"},
    "or_opt": {"type": "bool", "default": False},
}
MIX = {"param_local": 0.5, "param_tpe": 0.25, "param_lhs": 0.15, "param_cross": 0.1}


def _raw(**search):
    return {
        "problem": {"parameters": PARAMETERS},
        "evaluate": {
            "stages": [{"id": "static", "kind": "builtin-static"},
                       {"id": "full", "kind": "command", "kpis_from": "stdout", "command": "solver {params}"}],
            "score": {"objective": "cost", "direction": "minimize"},
        },
        "search": {"operators": dict(MIX), "children_per_generation": 12, "generations": 9, "seed": 3, **search},
    }


def _typed(tmp_path, name="run", **search):
    return Driver(build_config(_raw(**search), base_dir=tmp_path), run_dir=tmp_path / name, log=lambda _line: None)


def test_the_spread_rounds_are_all_rows_of_the_cube_and_the_rest_is_the_mix(tmp_path):
    driver = _typed(tmp_path, spread_rounds=2)
    assert driver._plan_operators(1, plateau=False) == ["param_lhs"] * 12
    assert driver._plan_operators(2, plateau=True) == ["param_lhs"] * 12
    later = [name for generation in range(3, 9) for name in driver._plan_operators(generation, plateau=False)]
    assert set(later) == set(MIX) and later.count("param_lhs") < later.count("param_local")


def test_without_the_key_a_run_plans_as_it_always_did(tmp_path):
    assert build_config(_raw(), base_dir=tmp_path).search.spread_rounds == 0
    plain, zero = _typed(tmp_path, "plain"), _typed(tmp_path, "zero", spread_rounds=0)
    plans = [plain._plan_operators(generation, plateau=False) for generation in range(1, 6)]
    assert plans == [zero._plan_operators(generation, plateau=False) for generation in range(1, 6)]
    assert plans[0] != ["param_lhs"] * 12


def test_the_cube_has_a_row_for_every_child_of_the_spread(tmp_path):
    # 9 generations x 12 children at a share of 0.15: 17 rows. One spread round is 12 rows, and the
    # other 8 generations' share is 15 more: the spread's rows are strata of one cube with the rest.
    assert _typed(tmp_path, "plain")._lhs_size() == 17
    assert _typed(tmp_path, "one", spread_rounds=1)._lhs_size() == 12 + 15
    assert _typed(tmp_path, "all", spread_rounds=50)._lhs_size() == 64  # never more rounds than the run, or rows than the cap


def test_a_spread_round_takes_distinct_rows_of_one_cube(tmp_path):
    driver = _typed(tmp_path, spread_rounds=1)
    start = SimpleNamespace(params=None, block="")  # the starting point: the space's own defaults
    rows = [driver._next_lhs_row(start) for _ in range(12)]
    assert len({tuple(sorted(row.items())) for row in rows}) == 12
    cube = driver._lhs["typed"]
    assert (cube["K"], cube["next"], cube["built"]) == (27, 12, 1)
    strata = sorted(int((row["accept_worse"] / 0.05) * 27) for row in rows)
    assert len(set(strata)) == 12, "each row of a Latin hypercube has its own stratum of every number"


def test_a_space_with_nothing_to_spread_over_is_left_alone(tmp_path):
    driver, _provider = _driver(tmp_path, spread_rounds=1)  # the bin-packing example: no parameters
    assert "param_lhs" not in driver._plan_operators(1, plateau=False)


def test_a_negative_number_of_spread_rounds_is_refused(tmp_path):
    with pytest.raises(ConfigError, match="spread_rounds"):
        build_config(_raw(spread_rounds=-1), base_dir=tmp_path)


# -- a study's own spread, and the search that has settled ------------------------


def test_a_study_spreads_about_twelve_combinations_within_a_third_of_its_rounds():
    assert spread_rounds(Plan.fixed(children=6, generations=8)) == 2    # 6 rounds of 6: two rounds are 12
    assert spread_rounds(Plan.fixed(children=12, generations=8)) == 1   # one round of 12
    assert spread_rounds(Plan.fixed(children=4, generations=8)) == 2    # three would be half of its 6 rounds
    assert spread_rounds(Plan.fixed(children=4, generations=5)) == 1    # 3 rounds: one
    assert spread_rounds(Plan.fixed(children=6, generations=3)) == 0    # under three rounds the search is left as it was


def test_a_study_that_trades_measures_spreads_twice_as_many():
    assert spread_rounds(Plan.fixed(children=6, generations=8), traded=True) == 2    # a third of its 6 rounds, not 4
    assert spread_rounds(Plan.fixed(children=12, generations=8), traded=True) == 2   # two rounds of 12
    assert spread_rounds(Plan.fixed(children=12, generations=15), traded=True) == 2
    assert spread_rounds(Plan.fixed(children=6, generations=3), traded=True) == 0


def test_a_study_that_trades_measures_searches_more_by_the_model_of_what_was_tried():
    from evolvekit.harness.compile import OPERATORS, OPERATORS_TRADED

    assert sum(OPERATORS_TRADED.values()) == pytest.approx(1.0) and set(OPERATORS_TRADED) == set(OPERATORS)
    assert OPERATORS_TRADED["param_tpe"] == OPERATORS["param_local"] and OPERATORS_TRADED["param_local"] == OPERATORS["param_tpe"]


def _round(generation, best, **more):
    return RoundRecord(generation=generation, duration_s=1.0, breed_s=0.0, children=6, best=best, rebased=None,
                       noise_sd=0.1, tpe_ratio=None, breadth_at_ceiling=None, legacy=False, **more)


def test_a_spread_round_that_found_nothing_does_not_count_towards_settled():
    start = _round(0, -100.0)
    flat = [_round(n, -100.5) for n in (1, 2, 3)]
    assert converged([start, *flat], planned_rounds=6).converged
    spread = [_round(1, -103.0, spread=True), _round(2, -104.0, spread=True), _round(3, -100.5)]
    said = converged([start, *spread], planned_rounds=6)
    assert not said.converged and said.flat_rounds == 1, "two spread rounds and one flat step: one flat round"
    assert converged([start, *spread, _round(4, -100.2), _round(5, -100.3)], planned_rounds=6).converged
    # A spread round that did find something moves the bar like any other round.
    found = [_round(1, -98.0, spread=True), _round(2, -98.5), _round(3, -98.2), _round(4, -97.95)]
    said = converged([start, *found], planned_rounds=6)
    assert said.converged and said.flat_rounds == 3, "-97.95 is within the noise of -98"


def test_a_search_that_gained_is_given_half_its_rounds_before_it_is_settled():
    start = _round(0, -100.0)
    never = [_round(n, -100.5) for n in range(1, 5)]
    said = converged([start, *never], planned_rounds=12)
    assert said.converged and (said.window, said.flat_rounds) == (4, 4), "nothing ever beat the start: a third"
    gained = [_round(1, -98.0), *(_round(n, -98.5) for n in range(2, 6))]
    said = converged([start, *gained], planned_rounds=12)
    assert not said.converged and (said.window, said.flat_rounds) == (6, 4)
    said = converged([start, *gained, _round(6, -98.2), _round(7, -98.1)], planned_rounds=12)
    assert said.converged and said.flat_rounds == 6
    # In a plan of six rounds half and a third are both the three rounds it always takes.
    assert converged([start, *gained[:4]], planned_rounds=6).converged


def test_a_study_that_trades_measures_keeps_its_window():
    flat = [_round(1, None, curve_changed=True), *(_round(n, None, curve_changed=False) for n in range(2, 6))]
    said = converged([_round(0, None), *flat], planned_rounds=12, traded=True)
    assert said.converged and said.window == 4
