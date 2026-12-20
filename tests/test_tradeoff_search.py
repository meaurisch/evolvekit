"""A search that trades measures: the round's balance, one score per round, the curve's
parents, what the run records of it, and a resume at every point it can be killed.

A program of four settings with two measures that pull against each other, evaluated in
process (seconds, not minutes). All data is made up.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import random
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from evolvekit.budget import StopPolicy
from evolvekit.candidate import SEED_OPERATOR
from evolvekit.config import StopConfig, build_config
from evolvekit.evaluate import balance as balance_module
from evolvekit.evaluate import stages
from evolvekit.evaluate.balance import BALANCE_FILE, Balance, BalanceBook, balance_weights
from evolvekit.evaluate.process import BoundedRun
from evolvekit.events import read_events
from evolvekit.harness.execute import Job, _min_rounds, _round_hook, _trades
from evolvekit.harness.plan import Plan, converged, round_records
from evolvekit.providers.base import Completion
from evolvekit.search import driver as driver_module
from evolvekit.search.archive import Archive
from evolvekit.search.driver import Driver, _competes
from evolvekit.search.scratchpad import build_scratchpad_messages

COST = {"kpi": "cost", "direction": "minimize", "positive": True, "says": "costs",
        "at_worst": {"value": 0.12, "relative": True}}
SPEED = {"kpi": "speed", "direction": "maximize", "positive": True, "says": "deliveries per hour"}


class World:
    def __init__(self):
        self.calls: list[str] = []
        self.fail: set[str] = set()
        """The stages that crash."""
        self.offset = 0.0
        """Added to the cost of every run."""

    def solve(self, stage, seed, p):
        x, y, n = float(p["x"]), float(p["y"]), int(p["n"])
        cost = 10.0 + 4.0 * x * x + (0.0 if stage == "screen" else 2.0 * (y - 0.6) ** 2) + 0.05 * abs(n - 7)
        speed = 5.0 + 3.0 * math.sqrt(x) + (0.4 if p["mode"] == "b" else 0.0) - (y - 0.3) ** 2
        shake = 0.06 if seed else -0.06
        return {"cost": cost + shake * (1.0 + x * y) + self.offset, "speed": speed + shake * (1.0 + y - x), "trucks": n + x}

    def run(self, argv, *, stdout_path: Path, stderr_path: Path, **_):
        stage, seed, *flags = argv[1:]
        self.calls.append(stage)
        settings = {flag[2:]: value for flag, value in zip(flags[::2], flags[1::2])}
        crashed = stage in self.fail
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
        stdout_path.write_text("" if crashed else json.dumps(self.solve(stage, int(seed), settings)), encoding="utf-8")
        stderr_path.write_text("", encoding="utf-8")
        return BoundedRun(3 if crashed else 0, False, 0.0)

    @staticmethod
    def configured(candidate_path: Path, timeout: float):
        module: dict = {}
        exec(compile(candidate_path.read_text(encoding="utf-8"), "candidate", "exec"), module)
        return module["configure"](), None

    def install(self, patch):
        patch.setattr(stages, "run_bounded", self.run)
        patch.setattr(stages, "_resolve_parameters", World.configured)
        return self


@pytest.fixture
def world(monkeypatch):
    return World().install(monkeypatch)


def a_config(folder: Path, *, generations=4, score=None, evaluate=None, search=None, stop=None, **raw):
    def stage(name, **extra):
        return {"id": name, "kind": "command", "kpis_from": "stdout", "timeout": 60, "seeds": 2, **extra,
                "command": f"solver {name} {{seed}} {{params}}"}

    return build_config({
        "problem": {"description": "Tune four settings.", "parameters": {
            "x": {"type": "float", "low": 0.0, "high": 1.0, "default": 0.3},
            "y": {"type": "float", "low": 0.0, "high": 1.0, "default": 0.2},
            "n": {"type": "int", "low": 1, "high": 20, "default": 4},
            "mode": {"type": "choice", "choices": ["a", "b", "c"], "default": "a"},
        }},
        "evaluate": {
            "stages": [{"id": "static", "kind": "builtin-static"},
                       stage("screen", promote={"top_k_per_generation": 3, "adapt": True}), stage("full")],
            "score": score or {"measures": [COST, SPEED]}, **(evaluate or {}),
        },
        "search": {
            "operators": {"param_lhs": 0.25, "param_local": 0.5, "param_tpe": 0.25},
            "children_per_generation": 6, "generations": generations, "seed": 4, **(search or {}),
        },
        "budget": {"max_full_evals_per_day": 200}, "stop": {"patience": 20, **(stop or {})}, **raw,
    }, base_dir=folder)


class Killed(Exception):
    """The search ends here, as a process that dies does."""


class Filmed(Driver):
    """A driver that says what it stands at when a round is about to breed, can be copied at any
    point, and can be killed there."""

    def __init__(self, *args, film=None, kill_at_breed=None, **kw):
        self.film = film if film is not None else {}
        self.kill_at_breed = kill_at_breed
        self.stands: dict[int, dict] = {}
        self.judged: dict[int, tuple] = {}
        self.checks: list[int] = []
        self.lines: list[str] = []
        super().__init__(*args, log=self.lines.append, **kw)
        real, seen = self.cascade.on_event, {"n": 0}

        def counting(type, **fields):
            real(type, **fields)
            if type == "eval_finished" and self._generation_now == 2:
                seen["n"] += 1
                if seen["n"] == 7:
                    self.shot("mid-round")

        self.cascade.on_event = counting

    def shot(self, name):
        if name in self.film:
            shutil.copytree(self.ledger.run_dir, self.film[name], ignore=shutil.ignore_patterns(".lock"))

    def _close_round(self, generation):
        self.shot(f"{generation} stepped")
        found = super()._close_round(generation)
        self.shot(f"{generation} closed")
        return found

    def _check_screens(self, generation, only=None):
        self.shot(f"{generation} recorded")
        self.checks.append(generation)
        super()._check_screens(generation, only)

    def _adapt_step(self, generation, children):
        self.shot(f"{generation} screened")
        self.judged[generation] = (self.grid.margin, self.book.points("full"), self.book.current,
                                   {c.id: c.fitness for c in children if c.stage_measures}, dict(self.book.view.weights))
        super()._adapt_step(generation, children)

    def _generation_finished(self, generation, *args, **kw):
        super()._generation_finished(generation, *args, **kw)
        self.shot(f"{generation} finished")

    def _breed(self, generation, *, plateau):
        self.shot(f"{generation} opened")
        self.stands[generation] = copy.deepcopy(stand(self))
        if generation == self.kill_at_breed:
            raise Killed
        return super()._breed(generation, plateau=plateau)

    def _write_pending(self, generation, children):
        super()._write_pending(generation, children)
        self.shot(f"{generation} bred")


def on_disk(run_dir):
    return json.loads((Path(run_dir) / "work" / BALANCE_FILE).read_text(encoding="utf-8"))


def stand(driver):
    """All a round is bred from."""
    said = on_disk(driver.ledger.run_dir)
    return {
        "starts": said["starts"], "view": said["view"], "rounds": said["rounds"],
        "scores": {c.id: (c.score, c.public_score, c.fitness, dict(c.stage_scores), c.gated, c.competes, c.rejected,
                          c.balance_round, dict(c.stage_measures)) for c in driver.archive
                   if c.stage_measures},  # a child refused before it ran has no score of a balance
        "cells": {coord: (cell.elite_id, cell.fitness, cell.occupants) for coord, cell in driver.grid.cells.items()},
        "edges": [(a.lo, a.hi, a.edges) for a in driver.grid.axes], "front": list(driver.grid.front),
        "parents": [c.id for c in driver.grid.parents()], "pressure": dict(driver.grid.pressure),
        "noise": (driver.grid.noise_sd, driver.grid.noise_df, driver.stop_policy.noise_sd),
        "step": (driver.step_scale, driver._step_history),
        "screens": {i: (c.k, c.off, c.history) for i, c in driver.screens.items()},
        "flat": driver.stop_policy.stagnant, "tuning": [c.id for c in driver._tuning_elites()],
        "observed": [(o.values, o.fitness) for o in driver._observations()],
    }


def a_run(tmp_path, world=None, cls=Driver, config=None, run="run", **kw):
    config = config or a_config(tmp_path)
    driver = cls(config, run_dir=tmp_path / run, **kw)
    return driver, driver.run()


@pytest.fixture
def one_mix_a_round(monkeypatch):
    """These tests are of what a round records (flat rounds, resume, the readers of a curve). Their toy world needs a
    round that adds nothing to the curve, and the search that gives one is the one mix a round: a mix for every
    combination (the default) keeps finding something. The default is tested in `test_tradeoff_mixes.py`.
    Opt in by name, only for a test that needs a round that adds nothing."""
    monkeypatch.setattr(Driver, "_breed_mixed", lambda self, generation, plan: self._breed_shared(generation, plan))


def the_rows(run_dir):
    return [json.loads(line) for line in (Path(run_dir) / "runs.jsonl").read_text(encoding="utf-8").splitlines()]


def finished(run_dir):
    return {e["generation"]: e for e in read_events(run_dir) if e["type"] == "generation_finished"}


# -- a round ------------------------------------------------------------------


class Watched(Driver):
    """Checks, at the moments a round's scores are read, that they are all of its balance."""

    def check(self, generation):
        book = self.cascade.book
        assert book.current == book.round(generation) and book.current.round == generation
        for c in self.archive:
            if c.last_failure or not c.stage_measures:
                continue
            assert c.stage_scores == {s: book.score(s, v) for s, v in c.stage_measures.items()}
            deepest = [s for s in c.stages_reached if s in c.stage_measures][-1]
            assert c.score == c.public_score == c.ranking_score == c.stage_scores[deepest]
            result = self.results[c.id]
            assert (result.score, result.public_score, result.ranking_score) == (c.score,) * 3
            assert result.stage_scores == c.stage_scores
        assert {i for i in self.grid.members} == {c.id for c in self.archive if _competes(c)}
        for cell in self.grid.cells.values():
            assert cell.fitness == self.by_id[cell.elite_id].fitness
        self.checked = getattr(self, "checked", 0) + 1

    def _breed(self, generation, *, plateau):
        self.check(generation)
        self.fronts = {**getattr(self, "fronts", {}), generation: list(self.grid.front)}
        assert self.grid.front == [i for i in self.cascade.book.current.front if _competes(self.by_id[i])]
        return super()._breed(generation, plateau=plateau)

    def _adapt_step(self, generation, children):
        self.check(generation)
        super()._adapt_step(generation, children)


def test_in_a_round_every_score_in_memory_is_the_book_s_under_that_round(world, tmp_path):
    driver, summary = a_run(tmp_path, cls=Watched)
    assert driver.checked == 8 and summary.generations == 4
    assert len(driver.fronts[4]) >= 3, "a curve to search along"


def test_a_row_keeps_the_score_of_its_own_round_and_says_which(world, tmp_path):
    driver, _ = a_run(tmp_path)
    book = BalanceBook.load(tmp_path / "run" / "work" / BALANCE_FILE, driver.cascade.book.measures, 4, "full")
    rows = the_rows(tmp_path / "run")
    assert rows[0]["balance_round"] == 0 and rows[0]["score"] == 0.0
    assert rows[0]["stage_measures"] == book.starts == {**book.starts}
    evaluated = [r for r in rows[1:] if r.get("stage_measures")]
    assert len(evaluated) >= 15
    for row in evaluated:
        assert row["balance_round"] == row["generation"]
        if not row["last_failure"]:
            expected = {s: book.score(s, v, book.round(row["generation"])) for s, v in row["stage_measures"].items()}
            assert row["stage_scores"] == pytest.approx(expected)
            assert row["score"] == pytest.approx(expected[[s for s in row["stages_reached"] if s in expected][-1]])
    for row in rows:
        if not row.get("stage_measures"):  # refused before anything was run
            assert "stage_measures" not in row
    assert any(r["gated"] for r in rows) and any("full" not in r["stage_measures"] for r in evaluated)


def test_the_events_carry_no_score_and_say_the_round_the_curve_and_whether_it_grew(world, tmp_path):
    driver, summary = a_run(tmp_path)
    said, events = on_disk(tmp_path / "run"), finished(tmp_path / "run")
    assert sorted(events) == [0, 1, 2, 3, 4]
    for number, event in events.items():
        assert event["balance_round"] == number
        for key in ("best_id", "best_fitness", "round_best", "stop_epsilon"):
            assert event[key] is None, key
        assert event["curve_changed"] is said["rounds"][str(number)]["changed"]
        assert isinstance(event["curve"], int) and event["curve"] >= 1 and event["noise_sd"] >= 0
    assert events[1]["noise_sd"] > 0
    ended = next(e for e in read_events(tmp_path / "run") if e["type"] == "run_finished")
    assert [ended[k] for k in ("best_id", "best_score", "best_fitness", "seed_score")] == [None] * 4
    changes = [said["rounds"][str(n)]["changed"] for n in range(5)]
    assert changes[0] is True and changes[1] is True
    flat = 0
    for number, changed in enumerate(changes):
        flat = 0 if changed else flat + 1
        assert events[number]["flat_generations"] == (flat if number else 0)
    lines = [e["message"] for e in read_events(tmp_path / "run") if e["type"] == "log"]
    weight = balance_weights(4, 2, ("cost", "speed"))
    assert (f"gen 2  balance: {100 * weight['cost']:.0f} % costs, {100 * weight['speed']:.0f} % deliveries per hour; "
            f"{len(said['rounds']['2']['front'])} combinations on the curve") in lines
    assert not [line for line in lines if "best=" in line], "a best of one balance beside one of another"


def test_the_summary_is_on_the_view_s_scale(world, tmp_path):
    driver, summary = a_run(tmp_path)
    book = driver.cascade.book
    seed = next(c for c in driver.archive if c.operator == SEED_OPERATOR)
    assert summary.seed_score == book.score("full", seed.stage_measures["full"], book.view)
    full = [c for c in driver.archive if _competes(c)]
    assert summary.best.id == max(full, key=lambda c: book.score("full", c.stage_measures["full"], book.view)).id
    assert summary.improvement == pytest.approx(
        book.score("full", summary.best.stage_measures["full"], book.view) - summary.seed_score)
    archive = json.loads((tmp_path / "run" / "archive.json").read_text(encoding="utf-8"))
    assert archive["balance_round"] == 0  # the view
    assert archive["elites"][0]["score"] == pytest.approx(summary.best.score)
    assert all(cell["fitness"] == pytest.approx(cell["score"]) for cell in archive["cells"])
    assert summary.economics[-1].best == pytest.approx(summary.best.score)
    assert [p.best for p in summary.economics] == sorted(p.best for p in summary.economics)


def test_the_margin_at_the_end_is_read_where_the_curve_is(world, tmp_path):
    """The view has its front: the elite rule of the last `archive.json` reads the noise near the top, as a round's."""
    driver, _ = a_run(tmp_path)
    book = driver.book
    front = [c for c in driver.archive if c.id in book.view.front and c.operator != SEED_OPERATOR]
    assert book.current is book.view and len(front) >= 3 and len(book.points("full")) == 1 + len(front)
    idle = Driver(a_config(tmp_path, generations=4), run_dir=tmp_path / "run")
    idle.run()
    assert idle.book.points("full") == book.points("full") and idle.grid.noise_sd == driver.grid.noise_sd


def test_the_archive_s_file_says_the_round_while_the_search_runs(world, tmp_path):
    seen = []

    class Reads(Driver):
        def _snapshot_archive(self):
            super()._snapshot_archive()
            seen.append(json.loads((tmp_path / "run" / "archive.json").read_text(encoding="utf-8"))["balance_round"])

    a_run(tmp_path, cls=Reads, config=a_config(tmp_path, generations=2))
    assert seen == [0, 1, 2, 0]


def test_a_search_of_one_measure_gets_none_of_it(world, tmp_path):
    driver, summary = a_run(tmp_path, config=a_config(
        tmp_path, generations=1, score={"objective": "cost", "direction": "minimize"}))
    assert not (tmp_path / "run" / "work" / BALANCE_FILE).exists() and driver.grid.front == []
    assert "balance_round" not in json.loads((tmp_path / "run" / "archive.json").read_text(encoding="utf-8"))
    for event in finished(tmp_path / "run").values():
        assert not {"balance_round", "curve", "curve_changed"} & set(event) and event["best_fitness"] is not None
    assert not [r for r in the_rows(tmp_path / "run") if "balance_round" in r or "stage_measures" in r]
    assert driver._compose_hint(driver.best) is None
    before = driver.rng.getstate()
    assert driver._open_round(2) is None and driver._close_round(2) is None and driver._rescore(None) is None
    assert driver.rng.getstate() == before


def test_the_grid_is_built_again_with_the_noise_of_the_new_balance(world, tmp_path, monkeypatch):
    real, seen, opening = Archive.rebuild, [], []

    class Judged(Driver):
        def _open_round(self, generation):
            opening.append(True)
            super()._open_round(generation)
            opening.pop()
            sd = self.cascade.noise.score_sd("full", self.config.evaluate.score, 2)
            assert seen[-1] == sd == self.grid.noise_sd

    # Only the rebuilds that opening a round does: a round bred with a mix for every combination builds the grid
    # again for each combination too (`_breed_mixed`), under the round's own noise.
    monkeypatch.setattr(Archive, "rebuild", lambda grid, pool: (seen.append(grid.noise_sd) if opening else None) or real(grid, pool))
    a_run(tmp_path, cls=Judged)
    assert len(seen) == 4 and len(set(seen[1:4])) == 3, "every round's own"


def test_the_balance_draws_nothing_from_the_run_s_stream(world, tmp_path):
    class Drawn(Driver):
        def _open_round(self, generation):
            before = self.rng.getstate()
            super()._open_round(generation)
            assert self.rng.getstate() == before

        def _close_round(self, generation):
            before = self.rng.getstate()
            found = super()._close_round(generation)
            assert self.rng.getstate() == before
            return found

    a_run(tmp_path, cls=Drawn, config=a_config(tmp_path, generations=2))


def test_the_front_member_beaten_in_its_cell_is_drawn_as_a_parent(world, tmp_path):
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, search={
        "archive": {"descriptors": [{"kpi": "trucks", "bins": 1, "range": [0.0, 30.0]}]}}))
    driver._open_round(5)
    (elite,) = driver.grid.elites()
    assert len(driver.grid.front) >= 3
    assert {c.id for c in driver.grid.parents()} == {elite.id, *driver.grid.front}
    drawn = {c.id for c in driver.grid.sample_parents(600, random.Random(1))}
    assert drawn == {elite.id, *driver.grid.front}


def test_a_prompt_s_parent_score_and_best_score_are_of_one_balance(world, tmp_path, monkeypatch):
    driver, _ = a_run(tmp_path)
    driver._open_round(5)
    book, seen = driver.cascade.book, {}

    def operator(name, **kw):
        seen.update(kw)
        raise Killed

    monkeypatch.setattr(driver_module, "run_operator", operator)
    monkeypatch.setattr(driver, "_calling", lambda role: None)
    parent = next(c for c in driver.grid.parents() if c.generation == 1)
    with pytest.raises(Killed):
        driver._invoke("rewrite", parent, [], "small", None, "x")
    now = {c.id: book.score("full", c.stage_measures["full"]) for c in driver.grid.members.values()}
    assert seen["parent_result"].score == now[parent.id]
    assert seen["best_score"] == max(now.values())
    assert driver.grid.members[parent.id].score == now[parent.id]


def test_the_hint_and_the_notes_name_the_round_s_balance(world, tmp_path):
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, generations=1))
    driver._open_round(2)
    said = "This round's balance: 5 % costs, 95 % deliveries per hour."
    assert driver.book.view.front and driver.book.current.round == 2
    assert said in driver._compose_hint(driver.best)
    driver._dead_ends.append("`x` (child of a) == b")
    hint = driver._compose_hint(driver.best)
    assert said in hint and "Already tried" in hint
    plain = build_scratchpad_messages(driver.config, ["a"])
    noted = build_scratchpad_messages(driver.config, ["a"], said)
    assert noted[1]["content"] == plain[1]["content"].replace("\n\n## Elites", f"\n\n{said}\n\n## Elites")


def test_the_round_is_opened_before_the_notes_are_written(world, tmp_path):
    order = []

    class Ordered(Driver):
        def _open_round(self, generation):
            order.append("open")
            super()._open_round(generation)

        def _maybe_refresh_scratchpad(self, generation):
            order.append("notes")
            super()._maybe_refresh_scratchpad(generation)

        def _generation_started(self, generation, **kw):
            order.append("started" if generation else "seed")
            return super()._generation_started(generation, **kw)

    a_run(tmp_path, cls=Ordered, config=a_config(tmp_path, generations=2))
    assert order == ["seed", "open", "notes", "started", "open", "notes", "started"]


def test_the_screening_check_reads_the_view_s_scores(world, tmp_path, monkeypatch):
    """Under one arm's balance a screen may rank badly and still be a good screen."""
    seen = []
    real = driver_module.screen_pairs

    class Screened(Driver):
        def _check_screens(self, generation, only=None):
            view = self.cascade.book.view
            super()._check_screens(generation, only)
            if generation < 1:
                return
            book, stage, control = self.cascade.book, "screen", self.screens["screen"]
            assert view is not None and view == book.view  # as of the last round that was closed
            want = [(book.score(stage, c.stage_measures[stage], view), book.score("full", c.stage_measures["full"], view))
                    for c in self.archive if not c.rejected and not c.last_failure
                    and {"screen", "full"} <= set(c.stage_measures)]
            seen.append(want)
            last = [h for h in control.history if h["generation"] == generation]
            if last:
                assert last[0]["n"] == len(want)
            assert pairs[-1] == want

    pairs = []
    monkeypatch.setattr(driver_module, "screen_pairs",
                        lambda *a, **kw: pairs.append(real(*a, **kw)) or pairs[-1])
    a_run(tmp_path, cls=Screened)
    assert len(seen) == 4 and len(seen[-1]) > 8


# -- what a round cannot score -------------------------------------------------


def test_what_a_round_cannot_score_is_in_no_comparison_of_it_and_comes_back(world, tmp_path):
    """The numbers of an earlier round's balance stay out of this round's: no cell, no parent, no observation, no
    percentile, no trial of the local step."""
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, generations=1, score={"measures": [
        {**COST, "positive": False, "at_worst": None}, {**SPEED, "positive": False}]}))
    book = driver.cascade.book
    far = next(c for c in driver.grid.parents() if c.operator != SEED_OPERATOR)
    for values in far.stage_measures.values():
        values["speed"] = 1e300
    wide = {"cost": (-1.0, 1.0), "speed": (0.0, 1e300)}
    tight = {"cost": (-1.0, 1.0), "speed": (0.0, 1e-10)}
    weights = {"cost": 0.5, "speed": 0.5}
    book._opened[2] = Balance(2, weights, wide, (far.id,))
    book._opened[3] = Balance(3, weights, tight, (far.id, driver.archive[0].id))
    book._opened[4] = Balance(4, weights, wide, (far.id,))
    child = next(c for c in driver.archive if c is not far and c.operator != SEED_OPERATOR and _competes(c))
    child.operator, child.parent_id = "param_local", far.id

    def there():
        return {
            "grid": far.id in driver.grid.members or any(c.elite_id == far.id for c in driver.grid.cells.values()),
            "cell": far.cell is not None,
            "parent": far.id in {c.id for c in driver.grid.parents()}, "top": far in driver.top_k(99),
            "tuning": far in driver._tuning_elites(), "front": far.id in driver.grid.front,
            "observed": far.params in [o.values for o in driver._observations()],
            "percentile": len(driver._archive_stage_scores()["full"]) == sum(1 for c in driver.archive if c.competes),
            "fitness": len(driver._archive_scores()) == sum(1 for c in driver.archive if c.competes),
            "trial": bool(driver._local_trials([child])),
        }

    driver._open_round(2)
    assert all(there().values()), there()
    assert far.score == far.fitness == book.score("full", far.stage_measures["full"])
    driver._open_round(3)
    assert not any(there().values()), there()
    assert far.score is None and far.fitness is None and far.stage_scores == {} and driver.results[far.id].score is None
    assert far.competes, "its evaluation has not changed"
    assert driver.grid.front == [driver.archive[0].id]
    driver._open_round(4)
    assert all(there().values()), there()
    assert far.score == book.score("full", far.stage_measures["full"]) == driver.results[far.id].score


def test_a_failed_combination_keeps_its_failure_score_and_is_in_no_comparison(world, tmp_path):
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, generations=1))
    child = next(c for c in driver.grid.parents() if c.operator != SEED_OPERATOR)
    child.last_failure, child.score, child.ranking_score, child.competes = "stage full: crashed", -1e9, -1e9, False
    driver._open_round(2)
    assert child.score == child.fitness == -1e9
    assert child.id not in driver.grid.members and child not in driver._tuning_elites()
    assert all(a != -1e9 and b != -1e9 for a, b in driver_module.screen_pairs(driver.archive, "screen", "full"))


def test_a_screened_out_combination_the_round_cannot_score_is_no_observation(world, tmp_path):
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, generations=1, score={"measures": [
        {**COST, "positive": False, "at_worst": None}, {**SPEED, "positive": False}]}))
    out = next(c for c in driver.archive if list(c.stage_measures) == ["screen"] and not c.rejected)
    out.stage_measures["screen"]["speed"] = 1e300
    before = len(driver._observations())
    driver.cascade.book._opened[2] = Balance(
        2, {"cost": 0.5, "speed": 0.5}, {"cost": (-1.0, 1.0), "speed": (0.0, 1e-10)})
    driver._open_round(2)
    assert out.stage_scores == {} and len(driver._observations()) == before - 1


# -- the starting point --------------------------------------------------------


def test_the_starting_point_s_0_is_never_read_as_the_failure_score(world, tmp_path):
    driver, summary = a_run(tmp_path, config=a_config(tmp_path, generations=1, evaluate={"failure_score": 0.0}))
    assert not summary.aborted and summary.generations == 1


def test_a_starting_point_that_fails_is_not_closed_and_says_nothing_about_a_best(world, tmp_path):
    world.fail = {"full"}
    driver, summary = a_run(tmp_path, config=a_config(tmp_path, generations=1))
    assert summary.aborted and summary.best is None and summary.seed_score is None and summary.improvement is None
    said = on_disk(tmp_path / "run")
    assert said["rounds"] == {} and said["view"] is None and set(said["starts"]) == {"screen"}
    event = finished(tmp_path / "run")[0]
    assert event["curve_changed"] is None and event["curve"] is None and event["best_id"] is None


def test_a_second_start_that_fails_after_the_screen_leaves_no_old_full_value_beside_its_new_screen_s(world, tmp_path):
    """The first one broke a limit, so its full values were known; the second never reaches the full cases."""
    _, summary = a_run(tmp_path, config=a_config(tmp_path, generations=1, evaluate={
        "gates": [{"kpi": "cost", "max": 10.6}], "cache": False}))
    assert summary.aborted and "breaks a gate" in summary.stop_reason
    assert set(on_disk(tmp_path / "run")["starts"]) == {"screen", "full"} and on_disk(tmp_path / "run")["rounds"] == {}
    world.fail, world.offset = {"full"}, 5.0
    again = a_config(tmp_path, generations=1, evaluate={"cache": False})
    driver, summary = a_run(tmp_path, config=again, allow_changed_problem=True)
    assert summary.aborted
    starts = on_disk(tmp_path / "run")["starts"]
    assert set(starts) == {"screen"} and starts["screen"]["cost"] > 15.0
    world.fail = set()
    driver, summary = a_run(tmp_path, config=again, allow_changed_problem=True)
    assert not summary.aborted and summary.generations == 1
    assert set(on_disk(tmp_path / "run")["starts"]) == {"screen", "full"}


def test_a_book_left_by_another_search_is_not_the_run_s(world, tmp_path):
    a_run(tmp_path, config=a_config(tmp_path, generations=2))
    (tmp_path / "run" / "runs.jsonl").unlink()
    world.offset = 5.0
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, generations=1, evaluate={"cache": False}))
    said = on_disk(tmp_path / "run")
    assert said["starts"]["full"]["cost"] > 15.0 and set(said["rounds"]) == {"0", "1"}


# -- stopping ------------------------------------------------------------------


def test_patience_counts_rounds_that_add_nothing_to_the_trade_off():
    policy = StopPolicy(StopConfig(patience=2))
    assert not policy.update_curve(True).stop and policy.stagnant == 0
    policy.note_big_step()
    assert not policy.update_curve(False).stop and policy.stagnant == 1 and policy.big_steps_in_window == 1
    assert not policy.update_curve(True).stop and policy.stagnant == 0 and policy.big_steps_in_window == 0
    policy.update_curve(False)
    policy.note_big_step()
    decision = policy.update_curve(False)
    assert decision.stop and decision.reason == (
        "stop.patience reached: no combination added to the trade-off for 2 generation(s)")


# -- with a model ----------------------------------------------------------------


class Model:
    """Answers a prompt by its digest: the same prompt, the same change."""

    name = "stub"

    def __init__(self):
        self.prompts: list[str] = []

    def complete(self, messages, *, model, max_tokens, temperature, **_):
        prompt = "\n".join(m["content"] for m in messages)
        self.prompts.append(prompt)
        if "## Elites" in prompt:
            text = "Costs fall with x."
        else:
            share = [byte / 255 for byte in hashlib.sha256(prompt.encode("utf-8")).digest()[:3]]
            text = (f"```python\ndef configure():\n    return {{'x': {share[0]:.3f}, 'y': {share[1]:.3f}, "
                    f"'n': {1 + int(19 * share[2])}, 'mode': 'a'}}\n```")
        return Completion(text=text, input_tokens=100, output_tokens=50, model=model, provider=self.name)

    def notes(self):
        return [p for p in self.prompts if "## Elites" in p]


def a_model_run(tmp_path, run_dir, generations=3, **kw):
    role = {"provider": "fake", "model": "stub", "options": {"responses": ["-"]}}
    config = a_config(tmp_path, generations=generations, models={"small": role, "strong": role}, search={
        "seed": 16, "operators": {"rewrite": 0.5, "param_local": 0.5}, "scratchpad_every": 1})
    model = Model()
    return Filmed(config, run_dir=run_dir, providers={"small": model, "strong": model}, **kw), model


def test_a_search_with_a_model_killed_after_a_bill_goes_on_as_the_uninterrupted_one(world, tmp_path):
    film = {"mid-round": tmp_path / "killed", "2 bred": tmp_path / "bred"}
    live, model = a_model_run(tmp_path, tmp_path / "run", film=film)
    live.run()
    assert "rewrite" in {r["operator"] for r in the_rows(tmp_path / "run") if r["generation"] == 2}
    for killed in film.values():
        bills = [json.loads(line) for line in (killed / "usage.jsonl").read_text(encoding="utf-8").splitlines()]
        assert any(bill["generation"] == 2 and bill["operator"] != "scratchpad" for bill in bills)
        assert not [r for r in the_rows(killed) if r["generation"] == 2]
        driver, again = a_model_run(tmp_path, killed, kill_at_breed=3)
        with pytest.raises(Killed):
            driver.run()
        for key, want in live.stands[3].items():
            assert driver.stands[3][key] == want, key
        assert again.notes()[-1] == model.notes()[-1], "the notes of round 3 are asked for with the same scores"
    written = [p for p in model.prompts if "## Elites" not in p]
    assert written and all("This round's balance: " in p for p in written)


def test_the_notes_are_asked_for_with_the_round_s_scores_and_kept_with_its_balance(world, tmp_path):
    driver, model = a_model_run(tmp_path, tmp_path / "run")
    asked, kept = [], []

    def refresh(generation, real=driver._maybe_refresh_scratchpad):
        real(generation)
        asked.append({c.id: c.fitness for c in driver.grid.elites()[:8]})
        kept.append(driver.scratchpad.text.splitlines())
        assert driver.book.current.round == generation

    driver._maybe_refresh_scratchpad = refresh
    driver.run()
    assert len(asked) == len(model.notes()) == 3
    for number, (scores, prompt) in enumerate(zip(asked, model.notes()), start=1):
        weights = balance_weights(16, number, ("cost", "speed"))
        words = f"{100 * weights['cost']:.0f} % costs, {100 * weights['speed']:.0f} % deliveries per hour"
        assert f"This round's balance: {words}." in prompt
        for name, score in scores.items():
            assert f"- {name} (gen" in prompt and f"score {score:.6g}" in prompt
        assert kept[number - 1] == [
            f"Written in round {number}, balance {words}; scores of other rounds do not compare", "Costs fall with x."]
    last = [p for p in model.prompts if "## Elites" not in p][-1]
    assert kept[-1][0] in last


# -- killed and resumed ----------------------------------------------------------

POINTS = {
    # where the run dies: the round whose breeding the resumed run is compared at
    "0 stepped": 1, "0 closed": 1, "0 finished": 1, "1 opened": 1,
    "2 opened": 2, "2 bred": 3, "mid-round": 3, "2 recorded": 3, "2 screened": 3, "2 stepped": 3, "2 closed": 3,
    "2 finished": 3, "3 opened": 3, "4 stepped": 5, "4 finished": 5,
}


FILM = {"generations": 5, "search": {"seed": 16, "children_per_generation": 8}}
"""A search with a round that adds nothing, gated and twin combinations, and a screening check by round 3."""


@pytest.fixture(scope="module")
def filmed(tmp_path_factory):
    folder = tmp_path_factory.mktemp("filmed")
    with pytest.MonkeyPatch.context() as patch:
        World().install(patch)
        patch.setattr(Driver, "_breed_mixed", lambda self, generation, plan: self._breed_shared(generation, plan))
        config = a_config(folder, **FILM)
        driver = Filmed(config, run_dir=folder / "run", film={name: folder / name for name in POINTS})
        driver.run()
    return folder, driver


def resumed(folder, name, tmp_path, at, before=None):
    """The run killed at `name`, resumed until round `at` is about to breed."""
    run = tmp_path / "run"
    shutil.copytree(folder / name, run)
    if before is not None:
        before(run)
    driver = Filmed(a_config(folder, **FILM), run_dir=run, kill_at_breed=at)
    with pytest.raises(Killed):
        driver.run()
    return driver


def test_the_filmed_run_shows_what_a_resume_has_to_get_right(filmed):
    folder, driver = filmed
    said = on_disk(folder / "run")["rounds"]
    changed = [said[str(n)]["changed"] for n in range(6)]
    assert changed == [True, True, False, True, True, False]
    assert [driver.stands[n]["flat"] for n in (1, 2, 3, 4, 5)] == [0, 0, 1, 0, 0]
    rows = the_rows(folder / "run")
    assert any(r["gated"] for r in rows if r["generation"] == 2) and any(r["behaviour_twin_id"] for r in rows)
    assert driver.stands[3]["screens"]["screen"][2], "the screening check has read something by round 3"
    assert driver.stands[3]["step"][1], "and the local step has moved"
    assert sorted(driver.stands) == [1, 2, 3, 4, 5]
    assert all((folder / name).is_dir() for name in POINTS)


@pytest.mark.parametrize("point", POINTS)
def test_a_run_killed_anywhere_goes_on_as_the_uninterrupted_one(point, filmed, world, tmp_path):
    folder, uninterrupted = filmed
    at = POINTS[point]
    driver = resumed(folder, point, tmp_path, at)
    want, got = uninterrupted.stands[at], driver.stands[at]
    assert list(want) == list(got)
    for key in want:
        assert got[key] == want[key], key
    assert len([r for r in the_rows(driver.ledger.run_dir) if r["generation"] == 0]) == 1
    assert not [line for line in driver.lines if "was not on record" in line]


@pytest.mark.parametrize("point", ["2 recorded", "2 screened"])
def test_a_missed_step_is_judged_with_the_round_s_scores_and_noise(point, filmed, world, tmp_path):
    folder, uninterrupted = filmed
    driver = resumed(folder, point, tmp_path, 3)
    assert uninterrupted.judged[2][0] > 0 and len(uninterrupted.judged[2][1]) >= 3
    assert driver.judged[2] == uninterrupted.judged[2]
    assert driver.checks == ([2] if point == "2 recorded" else [])


def test_a_round_that_was_closed_has_its_screening_check_behind_it(filmed, world, tmp_path):
    """A check that read nothing left no record. Made again after the round was closed, it would read the next view."""
    folder, _ = filmed
    assert resumed(folder, "0 finished", tmp_path, 1).checks == []


def test_a_bill_of_the_open_round_neither_ends_the_flat_count_nor_the_big_steps_counted(filmed, world, tmp_path):
    """Killed while round 3 was bred, after a paid call: the bill is on record, the round is not."""
    folder, uninterrupted = filmed

    def billed(run):
        with (run / "usage.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"candidate_id": "g003-c0001", "generation": 3, "usd": 0.01, "input_tokens": 10,
                                     "output_tokens": 10}) + "\n")

    driver = resumed(folder, "3 opened", tmp_path, 3, billed)
    assert uninterrupted.stands[3]["flat"] == 1
    for key, want in uninterrupted.stands[3].items():
        assert driver.stands[3][key] == want, key

    counted = Driver(a_config(folder, **FILM), run_dir=driver.ledger.run_dir)
    counted.resume()
    counted.archive[-1].operator, counted.archive[-1].block = "big_step/rewrite", "# another change"
    counted.stop_policy.big_steps_in_window = 0
    counted._restore_stop_policy()
    assert (counted.stop_policy.stagnant, counted.stop_policy.big_steps_in_window,
            counted.stop_policy.big_steps_applied_in_window) == (1, 1, 1)


@pytest.mark.parametrize("lost", ["deleted", "unreadable"])
@pytest.mark.parametrize("point", ["0 stepped", "0 finished", "2 bred", "mid-round", "2 stepped", "2 finished", "4 finished"])
def test_a_run_whose_balance_file_is_lost_goes_on_and_says_so(point, lost, filmed, world, tmp_path):
    """The starting point is not run again, the recorded flags stand, and the round's balance is drawn again from the
    rows before it, before anything is bred."""
    folder, uninterrupted = filmed

    def lose(run):
        path = run / "work" / BALANCE_FILE
        if lost == "deleted":
            path.unlink()
        else:
            path.write_text("{\"schema\": 1", encoding="utf-8")

    at = POINTS[point]
    before = world.calls.count("full")
    driver = resumed(folder, point, tmp_path, at, lose)
    said = [line for line in driver.lines if "was not on record" in line]
    read = "the starting point's values and which rounds added to the curve were read back from the run's record"
    last = max(r["generation"] for r in the_rows(folder / point))
    expected = [f"gen {last}  work/balance.json was not on record: {read}"
                + (", and the round's balance was drawn again" if last else "")]
    if point in ("2 bred", "mid-round"):  # the children wait in pending.json, and round 2's balance was lost with the file
        expected.append("gen 2  the round's balance was not on record and was drawn again")
    assert said == expected
    run = driver.ledger.run_dir
    assert len([r for r in the_rows(run) if r["generation"] == 0]) == 1
    if point in ("0 stepped", "0 finished", "2 finished", "4 finished"):
        assert world.calls.count("full") == before, "nothing is run again"
    want, got = uninterrupted.stands[at], driver.stands[at]
    assert got["starts"] == want["starts"] and got["flat"] == want["flat"]
    assert ({n: r.get("changed") for n, r in got["rounds"].items() if "changed" in r}
            == {n: r.get("changed") for n, r in want["rounds"].items() if "changed" in r})
    recorded = {n: e["curve_changed"] for n, e in finished(run).items() if n < at}
    assert {int(n): r["changed"] for n, r in got["rounds"].items() if "changed" in r} == {**recorded, **{
        n: want["rounds"][str(n)]["changed"] for n in range(at) if n not in recorded}}
    for number in (str(at - 1), str(at)):
        if number != "0":
            assert got["rounds"][number]["weights"] == want["rounds"][number]["weights"]
    assert got["rounds"][str(at)]["front"] == want["rounds"][str(at)]["front"]
    assert got["step"] == want["step"] and got["screens"].keys() == want["screens"].keys()
    book = driver.cascade.book
    for c in driver.archive:
        if c.stage_measures and not c.last_failure:
            assert c.stage_scores == {s: book.score(s, v, book.round(at)) for s, v in c.stage_measures.items()}


def test_a_first_round_whose_balance_is_lost_with_its_children_bred_says_so(world, tmp_path):
    film = {"1 bred": tmp_path / "killed"}
    Filmed(a_config(tmp_path, generations=1), run_dir=tmp_path / "run", film=film).run()
    (tmp_path / "killed" / "work" / BALANCE_FILE).unlink()
    driver = Filmed(a_config(tmp_path, generations=1), run_dir=tmp_path / "killed")
    assert driver.run().generations == 1
    assert [line for line in driver.lines if "was not on record" in line] == [
        "gen 0  work/balance.json was not on record: the starting point's values and which rounds added to the curve "
        "were read back from the run's record",
        "gen 1  the round's balance was not on record and was drawn again",
    ]


def test_a_round_whose_balance_was_never_written_is_drawn_again_for_its_waiting_children(world, tmp_path, monkeypatch):
    """The file was held open while round 2 opened, and the run died after `pending.json`."""
    real, film = balance_module._atomic_write, {"2 bred": tmp_path / "killed"}
    live = Filmed(a_config(tmp_path, generations=3), run_dir=tmp_path / "run", film=film)

    def write(path, text):
        if live._generation_now is not None and live.book.round(2) is not None and live.book.round(3) is None:
            raise PermissionError(13, "in use")
        real(path, text)

    with monkeypatch.context() as patch:
        patch.setattr(balance_module, "_atomic_write", write)
        live.run()
    assert "2" not in on_disk(tmp_path / "killed")["rounds"] and (tmp_path / "killed" / "pending.json").exists()
    driver = Filmed(a_config(tmp_path, generations=3), run_dir=tmp_path / "killed", kill_at_breed=3)
    with pytest.raises(Killed):
        driver.run()
    assert [line for line in driver.lines if "drawn again" in line] == [
        "gen 2  the round's balance was not on record and was drawn again"]
    for key, want in live.stands[3].items():
        assert driver.stands[3][key] == want, key


def test_a_file_that_is_only_behind_is_not_said_to_be_lost(world, tmp_path, monkeypatch):
    real = balance_module._atomic_write
    live = Filmed(a_config(tmp_path, generations=3), run_dir=tmp_path / "run")

    def write(path, text):
        if live.book.round(2) is not None:
            raise PermissionError(13, "in use")
        real(path, text)

    with monkeypatch.context() as patch:
        patch.setattr(balance_module, "_atomic_write", write)
        live.run()
    assert set(on_disk(tmp_path / "run")["rounds"]) == {"0", "1"}
    driver = Filmed(a_config(tmp_path, generations=4), run_dir=tmp_path / "run")
    assert driver.run().generations == 1
    assert [line for line in driver.lines if "balance.json" in line] == [
        "gen 3  work/balance.json ends before this round: the round's balance was drawn again, and which rounds added to "
        "the curve was read back from the run's record"]
    events = finished(tmp_path / "run")
    assert [driver.book.changed(n) for n in range(4)] == [events[n]["curve_changed"] for n in range(4)]


def test_a_lost_file_and_a_lost_event_log_close_the_rounds_anew(filmed, world, tmp_path):
    folder, uninterrupted = filmed

    def lose(run):
        (run / "work" / BALANCE_FILE).unlink()
        (run / "events.jsonl").unlink()

    driver = resumed(folder, "4 finished", tmp_path, 5, lose)
    got = [driver.cascade.book.changed(n) for n in range(5)]
    assert got == [uninterrupted.cascade.book.changed(n) for n in range(5)]


def test_a_resumed_run_reads_its_stored_balance_although_the_noise_has_moved(filmed, world, tmp_path):
    folder, uninterrupted = filmed

    def quieter(run):
        path = run / "work" / "noise.json"
        path.unlink()

    driver = resumed(folder, "2 bred", tmp_path, 3, quieter)
    assert driver.stands[3]["rounds"]["2"]["ranges"] == uninterrupted.stands[3]["rounds"]["2"]["ranges"]


def test_a_finished_run_resumed_for_more_rounds_goes_on(world, tmp_path):
    a_run(tmp_path, config=a_config(tmp_path, generations=2))
    driver = Filmed(a_config(tmp_path, generations=2), run_dir=tmp_path / "run")
    summary = driver.run(generations=1)
    assert summary.generations == 1 and sorted(driver.stands) == [3]
    idle = Driver(a_config(tmp_path, generations=3), run_dir=tmp_path / "run")
    summary = idle.run()
    assert summary.generations == 0 and summary.best is not None
    assert summary.best.score == idle.cascade.book.score("full", summary.best.stage_measures["full"], idle.cascade.book.view)
    assert on_disk(tmp_path / "run")["rounds"].keys() == {"0", "1", "2", "3"}


# -- a file held open ------------------------------------------------------------


def test_a_balance_file_held_open_does_not_end_a_running_search(world, tmp_path, monkeypatch):
    real, held = balance_module._atomic_write, {"on": False}

    def write(path, text):
        if held["on"]:
            raise PermissionError(13, "in use")
        real(path, text)

    monkeypatch.setattr(balance_module, "_atomic_write", write)
    states = []

    class Held(Driver):
        def _open_round(self, generation):
            held["on"] = generation == 1
            super()._open_round(generation)
            states.append(self.cascade.book.unsaved)

    driver, summary = a_run(tmp_path, cls=Held, config=a_config(tmp_path, generations=2))
    assert summary.generations == 2 and states == [True, False]
    assert set(on_disk(tmp_path / "run")["rounds"]) == {"0", "1", "2"}
    lines = [e["message"] for e in read_events(tmp_path / "run") if e["type"] == "log"]
    assert len([line for line in lines if "balance.json is held open by another program" in line]) == 1


def test_a_search_that_ends_with_the_file_held_open_resumes(world, tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        def write(path, text):
            raise PermissionError(13, "in use")

        patch.setattr(balance_module, "_atomic_write", write)
        _, summary = a_run(tmp_path, config=a_config(tmp_path, generations=2))
        assert summary.generations == 2 and not (tmp_path / "run" / "work" / BALANCE_FILE).exists()
    driver, summary = a_run(tmp_path, config=a_config(tmp_path, generations=3))
    assert summary.generations == 1 and set(on_disk(tmp_path / "run")["rounds"]) >= {"0", "1", "2", "3"}


# -- settled: the curve has stopped growing --------------------------------------


def flat_counts(run_dir):
    """Per round on record: whether it added to the curve, the flat count of the stop rules and that of the study's rule."""
    records = round_records(read_events(run_dir))
    events = finished(run_dir)
    return {r.generation: (r.curve_changed, events[r.generation]["flat_generations"],
                           converged([s for s in records if s.generation <= r.generation], planned_rounds=9).flat_rounds)
            for r in records if r.generation >= 1}


def test_a_live_run_s_two_flat_counts_are_the_rounds_that_added_nothing(filmed):
    folder, _ = filmed
    assert flat_counts(folder / "run") == {
        1: (True, 0, 0), 2: (False, 1, 1), 3: (True, 0, 0), 4: (True, 0, 0), 5: (False, 1, 1)}


@pytest.mark.parametrize("point", ["1 opened", "2 bred", "mid-round", "2 recorded", "2 closed", "2 finished", "4 stepped"])
def test_a_resumed_run_counts_flat_rounds_as_the_uninterrupted_one(point, filmed, world, tmp_path):
    """Round 2 added nothing. A round whose rows were written and whose `generation_finished` was not has no record; the
    next round's says the count of the stop rules, which have every closed round's flag from the book."""
    folder, _ = filmed
    run = tmp_path / "run"
    shutil.copytree(folder / point, run)
    Driver(a_config(folder, **FILM), run_dir=run, log=lambda _line: None).run()
    want, got = flat_counts(folder / "run"), flat_counts(run)
    unsaid = {"2 recorded": 2, "2 closed": 2, "4 stepped": 4}.get(point)
    assert sorted(got) == [n for n in (1, 2, 3, 4, 5) if n != unsaid]
    for number in range(1, POINTS[point]):  # bred before the kill: the same children
        assert on_disk(run)["rounds"][str(number)]["changed"] is want[number][0]
        assert number == unsaid or got[number] == want[number], number
    flat = 0
    for number in range(1, 6):
        grew = on_disk(run)["rounds"][str(number)]["changed"]
        flat = 0 if grew else flat + 1
        assert number == unsaid or got[number] == (grew, flat, flat), number


@pytest.mark.parametrize("grew", [True, False])
def test_a_round_lost_between_flat_ones_is_counted_as_it_was(grew, monkeypatch, tmp_path):
    """Nothing is found but, if `grew`, in round 3; the run is killed between round 3's closing and its event."""
    Level().install(monkeypatch)
    real = BalanceBook.close_round

    def close_round(self, number, rows, *, noise):
        rows = list(rows)
        if number not in self._closed and number == 3 and grew:
            monkeypatch.setattr(balance_module.tradeoff, "grows", lambda *args: True)
            try:
                return real(self, number, rows, noise=noise)
            finally:
                monkeypatch.setattr(balance_module.tradeoff, "grows", grows)
        return real(self, number, rows, noise=noise)

    grows = balance_module.tradeoff.grows
    monkeypatch.setattr(BalanceBook, "close_round", close_round)

    class Dies(Driver):
        def _generation_finished(self, generation, *args, **kw):
            if generation == 3:
                raise Killed
            super()._generation_finished(generation, *args, **kw)

    with pytest.raises(Killed):
        Dies(a_config(tmp_path, generations=6), run_dir=tmp_path / "run", log=lambda _m: None).run()
    Driver(a_config(tmp_path, generations=6), run_dir=tmp_path / "run", log=lambda _m: None).run()
    counts = flat_counts(tmp_path / "run")
    assert sorted(counts) == [1, 2, 4, 5, 6]
    assert [counts[n][2] for n in (1, 2, 4, 5, 6)] == ([1, 2, 1, 2, 3] if grew else [1, 2, 4, 5, 6])


@pytest.mark.parametrize("point", ["2 closed", "2 finished"])
def test_a_flat_round_on_record_stops_the_resumed_run_at_its_patience(point, filmed, world, tmp_path):
    folder, _ = filmed
    run = tmp_path / "run"
    shutil.copytree(folder / point, run)
    assert on_disk(run)["rounds"]["2"]["changed"] is False
    summary = Driver(a_config(folder, **FILM, stop={"patience": 1}), run_dir=run).run()
    assert summary.generations == 0
    assert summary.stop_reason == "stop.patience reached: no combination added to the trade-off for 1 generation(s)"


class Level(World):
    """Every combination is exactly the starting point."""

    def solve(self, stage, seed, p):
        shake = 0.06 if seed else -0.06
        return {"cost": 10.0 + shake, "speed": 5.0 + shake, "trucks": 3.0}


def test_a_study_s_search_ends_when_the_curve_has_stopped_growing_and_not_before(monkeypatch, tmp_path):
    Level().install(monkeypatch)
    plan = replace(Plan.fixed(children=6, generations=8), search_s=3600.0)

    def hooked(name, config, run=None):
        run = run or tmp_path / name
        job = Job(tmp_path, run_id="r", study="s", plan={})
        hook = _round_hook(run, job, plan, min_rounds=_min_rounds(config), traded=_trades(config), log=lambda _m: None)
        return Driver(config, run_dir=run, on_round=hook, log=lambda _m: None).run(), job

    config = a_config(tmp_path, generations=6)
    assert _min_rounds(config) == 3
    summary, job = hooked("level", config)
    assert summary.converged and summary.generations == 3
    assert summary.stop_reason == "converged: no round added to the trade-off for 3 rounds"
    assert (job.state["search"]["flat_rounds"], job.state["search"]["window"]) == (3, 3)
    assert [c[0] for c in flat_counts(tmp_path / "level").values()] == [False] * 3
    # Killed after the third round's event and before the hook was asked: the resumed run ends where it stood.
    again, _ = hooked("level", config)
    assert again.converged and again.generations == 0 and again.stop_reason == summary.stop_reason

    World().install(monkeypatch)
    grown, job = hooked("grown", a_config(tmp_path, **FILM))
    assert grown.generations == 5 and not grown.converged and "search" not in job.state


def test_three_measures_ask_for_a_flat_round_more(tmp_path):
    three = a_config(tmp_path, score={"measures": [COST, SPEED, {"kpi": "trucks", "direction": "minimize", "says": "trucks"}]})
    assert _min_rounds(three) == 4 and _trades(three)
    one = a_config(tmp_path, score={"objective": "cost"})
    assert _min_rounds(one) == 3 and not _trades(one)


def test_the_plateau_and_the_breadth_follow_the_curve(world, one_mix_a_round, tmp_path):
    """`stop.patience: 2`, so one flat round is the plateau; `grow_after: 1`, so each flat round is one more child."""
    config = a_config(tmp_path, generations=5, stop={"patience": 2}, search={
        "seed": 16, "children_per_generation": 8,
        "adaptive_children": {"min": 8, "max": 12, "grow_after": 1, "shrink_after": 9}})
    driver, _ = a_run(tmp_path, config=config)
    events = read_events(tmp_path / "run")
    began = {e["generation"]: e for e in events if e["type"] == "generation_started"}
    flags = [e["curve_changed"] for _, e in sorted(finished(tmp_path / "run").items())]
    assert False in flags[1:-1] and True in flags[2:]
    children, flat = 8, 0
    for number, grew in enumerate(flags):
        if number >= 1:
            assert (began[number]["plateau"], began[number]["children_planned"]) == (flat >= 1, children), number
            flat = 0 if grew else flat + 1
            children += 0 if grew else 1


def test_big_steps_are_spaced_and_held_by_the_rounds_that_add_nothing():
    policy = StopPolicy(StopConfig(patience=4, min_big_steps=1))
    for grew in (True, False):
        policy.update_curve(grew)
    assert not policy.plateau
    policy.update_curve(False)
    assert policy.plateau, "half the patience"
    policy.update_curve(False)
    held = policy.update_curve(False)
    assert not held.stop and held.plateau and held.reason == "plateau held: 0 of 1 required big step(s) tried"
    policy.note_big_step()
    policy.note_big_step_applied()
    policy.update_curve(True)
    assert (policy.stagnant, policy.big_steps_in_window, policy.big_steps_applied_in_window, policy.best) == (0, 0, 0, None)


def test_a_plateau_s_next_big_step_waits_unless_the_curve_has_grown_since(world, tmp_path):
    driver = Driver(a_config(tmp_path, search={"big_step_every": 4}, stop={"patience": 6, "min_big_steps": 1}),
                    run_dir=tmp_path / "run")
    policy = driver.stop_policy
    driver._plateau_step_at = 3
    policy.big_steps_in_window = 1
    for grew in (True, True, False, False):  # rounds 1 to 4; a big step applied in round 3
        policy.update_curve(grew)
    policy.big_steps_in_window = 1
    assert not driver._plateau_step_allowed(5), "two flat rounds, and the last big step two rounds ago"
    assert driver._plateau_step_allowed(7), "four rounds later"
    policy.update_curve(True)
    assert driver._plateau_step_allowed(6), "round 5 added to the curve"
    while policy.stagnant < 6:
        policy.update_curve(False)
    driver._plateau_step_at = 11
    assert driver._plateau_step_allowed(12), "held open: the run may not stop before a big step was tried"
    policy.note_big_step()
    assert not driver._plateau_step_allowed(12)
