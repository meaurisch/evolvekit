"""A trade-off searched with a mix of its own for every combination of a round,
instead of one mix for the whole round.

The program, the world and the config are `test_tradeoff_search`'s. All data is made up.
"""

from __future__ import annotations

import shutil

import pytest

from evolvekit.evaluate.balance import balance_weights, own_weights
from evolvekit.search.driver import Driver, _competes

from test_tradeoff_search import FILM, Filmed, Killed, World, a_config, a_model_run, a_run, finished, the_rows


@pytest.fixture
def world(monkeypatch):
    return World().install(monkeypatch)


# -- the mixes ------------------------------------------------------------------


@pytest.mark.parametrize("kpis", [("a", "b"), ("a", "b", "c")])
@pytest.mark.parametrize("seed", [0, 4, 91])
def test_every_own_mix_gives_each_measure_5_pct_and_sums_to_1(kpis, seed):
    for round in range(1, 9):
        for slots in (1, 6, 12):
            for slot in range(slots):
                weights = own_weights(seed, round, slot, slots, kpis)
                assert list(weights) == list(kpis)
                assert sum(weights.values()) == pytest.approx(1.0)
                assert min(weights.values()) >= 0.05 - 1e-12


@pytest.mark.parametrize("seed", [0, 4, 91])
@pytest.mark.parametrize("slots", [3, 6, 12])
def test_a_round_of_two_measures_puts_one_mix_in_every_stretch_of_the_trade_off(seed, slots):
    """One round already looks along the whole trade-off: of the first measure's
    weights, one in each of `slots` equal stretches of 0.05 to 0.95."""
    for round in range(1, 7):
        firsts = [own_weights(seed, round, slot, slots, ("a", "b"))["a"] for slot in range(slots)]
        stretches = sorted(int((first - 0.05) / 0.9 * slots) for first in firsts)
        assert stretches == list(range(slots)), (round, firsts)


def test_the_mixes_move_from_round_to_round_and_are_the_same_on_every_call():
    one = [own_weights(4, 1, slot, 6, ("a", "b")) for slot in range(6)]
    assert one == [own_weights(4, 1, slot, 6, ("a", "b")) for slot in range(6)]
    two = [own_weights(4, 2, slot, 6, ("a", "b")) for slot in range(6)]
    assert {w["a"] for w in one}.isdisjoint({w["a"] for w in two})


def test_three_measures_mixes_of_a_round_spread_over_the_triangle():
    mixes = [own_weights(4, 3, slot, 12, ("a", "b", "c")) for slot in range(12)]
    for kpi in "abc":
        assert max(m[kpi] for m in mixes) > 0.5 and min(m[kpi] for m in mixes) < 0.2


# -- the search -----------------------------------------------------------------


class Mixed(Driver):
    """Says, for every child as it is bred, the mix it was bred under, and checks
    that every score it could read was of that mix."""

    def _breed_one(self, generation, operator, parent):
        book = self.cascade.book
        current = book.current
        assert current.round == generation and current.front == book.round(generation).front
        assert current.ranges == book.round(generation).ranges
        for c in self.archive:
            if c.last_failure or not c.stage_measures:
                continue
            assert c.stage_scores == {s: book.score(s, v, current) for s, v in c.stage_measures.items()}
        for cell in self.grid.cells.values():
            assert cell.fitness == self.by_id[cell.elite_id].fitness
        hint = self._compose_hint(parent)
        assert hint is not None and self._balance_words(current) in hint
        child = super()._breed_one(generation, operator, parent)
        self.mixes = {**getattr(self, "mixes", {}), child.id: dict(current.weights)}
        return child

    def _adapt_step(self, generation, children):
        book = self.cascade.book
        assert book.current is book.round(generation), "the round's own balance is back once it is bred"
        for c in self.archive:
            if c.last_failure or not c.stage_measures:
                continue
            assert c.stage_scores == {s: book.score(s, v) for s, v in c.stage_measures.items()}
        assert {i for i in self.grid.members} == {c.id for c in self.archive if _competes(c)}
        super()._adapt_step(generation, children)


def test_every_child_of_a_round_is_bred_under_a_mix_of_its_own(world, tmp_path):
    driver, summary = a_run(tmp_path, cls=Mixed)
    assert summary.generations == 4
    for generation in range(1, 5):
        mixes = [w for i, w in driver.mixes.items() if driver.by_id[i].generation == generation]
        assert len(mixes) == 6
        assert mixes == [own_weights(4, generation, slot, 6, ("cost", "speed")) for slot in range(6)]
        assert len({w["cost"] for w in mixes}) == 6


def test_the_rows_and_the_rounds_are_still_of_the_round_s_balance(world, tmp_path):
    a_run(tmp_path)
    for row in the_rows(tmp_path / "run")[1:]:
        if row.get("stage_measures"):
            assert row["balance_round"] == row["generation"]
    assert set(finished(tmp_path / "run")) == {0, 1, 2, 3, 4}


def test_a_trade_off_is_bred_under_a_mix_for_every_child_unless_the_benchmark_swaps_the_step(world, tmp_path, monkeypatch):
    """The benchmark reruns the search as it was before this round by swapping `_breed_mixed` for the one-mix step."""
    monkeypatch.setattr(Driver, "_breed_mixed", lambda self, generation, plan: self._breed_shared(generation, plan))
    driver, _ = a_run(tmp_path, cls=Mixed, run="one")
    for i, weights in driver.mixes.items():
        assert weights == balance_weights(4, driver.by_id[i].generation, ("cost", "speed"))
    monkeypatch.undo()
    a_run(tmp_path, run="own")
    settings = [[r.get("params") for r in the_rows(tmp_path / run)] for run in ("one", "own")]
    assert settings[0][0] == settings[1][0] and settings[0] != settings[1]


@pytest.mark.parametrize("point", ["1 opened", "2 bred", "mid-round", "2 finished"])
def test_a_run_with_own_mixes_killed_anywhere_goes_on_as_the_uninterrupted_one(point, world, tmp_path):
    film = {point: tmp_path / "killed"}
    live = Filmed(a_config(tmp_path, **FILM), run_dir=tmp_path / "run", film=film)
    live.run()
    at = {"1 opened": 1, "2 bred": 3, "mid-round": 3, "2 finished": 3}[point]
    shutil.copytree(tmp_path / "killed", tmp_path / "again")
    driver = Filmed(a_config(tmp_path, **FILM), run_dir=tmp_path / "again", kill_at_breed=at)
    with pytest.raises(Killed):
        driver.run()
    for key, want in live.stands[at].items():
        assert driver.stands[at][key] == want, key


# -- a study with AI help is as it was ------------------------------------------


def test_a_trade_off_with_ai_help_is_bred_under_one_mix_a_round_as_before(world, tmp_path):
    """Studies with AI help are not part of this change (their own mixes are not measured): every child of a
    round is bred under the round's one mix, and the model step ranks by the round's weighted score."""
    driver, model = a_model_run(tmp_path, tmp_path / "ai", generations=4)
    driver.mixes = {}
    seen = []
    real = driver._observations
    driver._observations = lambda: seen.extend(real()) or real()
    bred = driver._breed_one

    def note(generation, operator, parent):
        child = bred(generation, operator, parent)
        driver.mixes[child.id] = dict(driver.cascade.book.current.weights)
        return child

    driver._breed_one = note
    driver.run()
    assert driver.config.search.uses_llm and model.prompts
    for i, weights in driver.mixes.items():
        assert weights == balance_weights(16, driver.by_id[i].generation, ("cost", "speed")), i
    assert seen and all(o.goals is None for o in seen)
