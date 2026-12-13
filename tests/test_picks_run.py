"""The check of a pick, from its start to its end (`execute.check_pick`): what it reads, what it leaves, a process that
dies anywhere in it, and two sessions at once. All data is made up: one toy study searches once, and the held-back runs of
the tests are made in this process (`World`), through everything else that a run goes through."""

from __future__ import annotations

import json
import math
import os
import random
import shutil
import socket
import subprocess
import sys
import threading
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from evolvekit import confirm as confirming
from evolvekit.app import job as job_process
from evolvekit.evaluate.process import BoundedRun
from evolvekit.events import read_events
from evolvekit.harness import execute, picks, rerank
from evolvekit.harness.execute import check_pick, continue_study, final_check, read_job, resume_study, run_study, study_harness
from evolvekit.harness.picks import PickRefused, plan_pick
from evolvekit.harness.plan import CHECK_SEEDS
from evolvekit.harness.study import load_study, save_study
from evolvekit.lock import pid_started_at
from evolvekit.stopping import STOP_REQUEST
from test_picks import ran  # noqa: F401  (a fixture)
from test_picks import goal_file, held_back, rewrite, snapshot, some_point
from test_tradeoff_study import CAPPED, LOWER_TOTAL, MORE_PICKED, a_home, a_study

QUIET = {"log": lambda _m: None}
CASES, FIRST, MORE = 3, 3, 6
"""The held-back cases, the runs per case of a first read, and of a second one with the time `root` gives it."""


class World:
    """The application. The starting point gives 100 of each measure, a combination `gains` of it (log gains), each run
    noisy by `sd`; `on_run` is told of every run before it is made. A run in `fails` fails as often as it says."""

    def __init__(self) -> None:
        self.gains: dict = {"total": 0.0, "picked_count": 0.0}
        self.sd = 0.0
        self.fails: dict[tuple, int] = {}
        self.runs: list[tuple[str, str, int]] = []
        self.on_run = lambda world: None

    def __call__(self, argv, *, stdout_path: Path, stderr_path: Path, cwd, **_how) -> BoundedRun:
        given = dict(zip(argv, argv[1:]))
        settings = json.loads(Path(cwd, given["--values"]).read_text(encoding="utf-8"))
        side = "start" if settings["threshold"] == 3.0 and settings["factor"] == 1.0 else "point"
        run = (side, Path(given["--case"]).stem, int(given["--seed"]))
        self.runs.append(run)
        self.on_run(self)
        stderr_path.write_text("", encoding="utf-8")
        if self.fails.get(run, 0) > 0:
            self.fails[run] -= 1
            stdout_path.write_text("", encoding="utf-8")
            return BoundedRun(7, False, 0.0)
        kpis = {"guardrail_violation": 0.0, "solve_s": 0.0, "value_moved": 0.0}
        for kpi, sign in (("total", -1.0), ("picked_count", 1.0)):
            noise = random.Random(f"{run}/{sorted(settings.items())}/{kpi}").gauss(0.0, self.sd)
            gain = self.gains[kpi] if side == "point" else 0.0
            gain = gain[run[1]] if isinstance(gain, dict) else gain  # by case
            kpis[kpi] = 100.0 * math.exp(sign * (gain + noise))
        stdout_path.write_text(json.dumps({"kpis": kpis}) + "\n", encoding="utf-8")
        return BoundedRun(0, False, 0.0)

    def of(self, side: str) -> list[tuple[str, str, int]]:
        return [run for run in self.runs if run[0] == side]


USE = {"gains": {"total": 0.06, "picked_count": 0.001}, "sd": 0.002}
KEEP = {"gains": {"total": 0.0, "picked_count": 0.0}, "sd": 0.002}
OPEN = {"gains": {"total": 0.012, "picked_count": 0.0}, "sd": 0.03}
CASES_DIFFER = {"gains": {"total": {"s2": 0.10, "s3": -0.08, "s4": 0.01}, "picked_count": 0.0}, "sd": 0.001}
"""Worlds whose check says use at its first read, keep at its first, is open at its first read and read again, and is
open at its first read where only more held-back cases could tell."""


@pytest.fixture
def world(monkeypatch):
    found = World()
    monkeypatch.setattr("evolvekit.evaluate.stages.run_bounded", found)
    monkeypatch.setattr(execute, "_write_exports", lambda run_dir, log, up="../..": None)
    return found


def set_to(world: World, kind: dict) -> None:
    world.gains, world.sd = kind["gains"], kind["sd"]


@pytest.fixture
def root(ran, tmp_path):  # noqa: F811
    """The study, whose run checks on three runs per case, one at a time, and has time for three more."""
    return a_root(ran, tmp_path)


def a_root(finished: Path, tmp_path: Path) -> Path:
    """`root` made from the home of a finished study (`ran`) in `tmp_path`, for modules that call it otherwise."""
    shutil.copytree(finished, tmp_path / "home")
    folder = tmp_path / "home" / "studies" / "toy-depot"
    run = folder / "runs" / "r1"
    config = yaml.safe_load((run / "evolvekit.yaml").read_text(encoding="utf-8"))
    for stage in config["evaluate"]["stages"]:
        if stage["kind"] == "command":
            stage["workers"] = 1
            stage.pop("pin_cpus", None)
    (run / "evolvekit.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    planned(folder)
    return folder


def planned(root: Path, **more) -> None:
    """The run's plan: a run of a case costs a second, so a run per case of both sides six."""
    path = root / "runs" / "r1" / "job.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["plan"] = {**state["plan"], "workers": 1, "check_seeds": FIRST, "run_s": 1.0, "final_check_s": 18.0, **more}
    path.write_text(json.dumps(state), encoding="utf-8")


def points(root: Path) -> list[str]:
    """Points that can be picked, each of other settings."""
    document = json.loads((root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))
    return [p["id"] for p in document["points"] if p["full_data"] and not p["broke"] and p["id"] != document["start"]["id"]]


def a_plan(root: Path, point: str | None = None, *, allowed: str = "3 %", **how):
    return plan_pick(root, how.pop("run", "r1"), point or some_point(root), gain=["total"], may_lose={"picked_count": allowed},
                     **how)


def pick(root: Path, point: str | None = None, **how) -> dict:
    return check_pick(root, "r1", a_plan(root, point, **how), **QUIET)


def stored(root: Path, n: int = 1, name: str = "comparison.json"):
    return json.loads((root / "runs" / "r1" / "confirm" / f"pick-{n}" / name).read_text(encoding="utf-8"))


def files(root: Path) -> tuple[bytes, bytes | None]:
    """What a refused launch may not change."""
    ledger = root / "picks.json"
    return (root / "runs" / "r1" / "job.json").read_bytes(), ledger.read_bytes() if ledger.exists() else None


def refused(call) -> str:
    with pytest.raises(PickRefused) as said:
        call()
    assert "\n" not in str(said.value)
    return str(said.value)


def started(world: World, kind: dict) -> None:
    set_to(world, kind)
    world.runs.clear()


# -- whole picks ------------------------------------------------------------------------------------


def test_a_pick_from_its_start_to_its_end(root, world):
    started(world, USE)
    plan = a_plan(root)
    seen = []
    world.on_run = lambda w: seen.append((stored(root), read_job(root / "runs" / "r1"), picks.entries(root)[0]))
    job = check_pick(root, "r1", plan, by="person", **QUIET)
    declared, going, entry = seen[0]
    assert (declared["looks"], declared["seeds"], declared["measures"]) == (0, [], plan.judged())
    assert declared["pick"] == {"n": 1, "ordinal": 1, "id": plan.id, "level": 1 - confirming.pick_alpha(2, 3), "by": "person",
                                "goal": "tradeoff.json"}
    assert all(s[0] == declared for s in seen), "nothing of it changes before it is read"
    assert (going["phase"], going["pid"], going["check"]) == ("check", os.getpid(), {"seeds": 3, "label": "pick-1", "pick": 1})
    assert entry["state"] == "checking" and len(world.runs) == 2 * CASES * FIRST

    entry, = picks.entries(root)
    assert (entry["state"], entry["decision"], entry["reads"], entry["seeds"], entry["begun"], entry["limited_by"]) == (
        "done", "use", 1, 3, None, None)
    assert entry["finished_at"] and entry["active_s"] >= 0.0 and entry["cases"] == held_back(root)
    found = stored(root)
    assert found["per_candidate"][plan.id]["decision"] == "use" and found["looks"] == 1
    assert found["instances"] == ["s2", "s3", "s4"] and found["pick"] == declared["pick"]
    assert job == read_job(root / "runs" / "r1") and job["phase"] == "done" and "check" in job
    assert job["final"] == {"candidate": plan.id, "confirmed": True, "decision": "use", "seeds": 3,
                            "comparison": "confirm/pick-1/comparison.json", "pick": 1, "picks": [entry],
                            "tradeoff": "tradeoff.json"}
    document = json.loads((root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))
    assert document["picks"] == {"allowed": 3, "left": 2, "used": [
        {k: entry[k] for k in ("n", "run", "id", "roles", "decision", "comparison")}]}
    assert "no point has been checked on the held-back cases" not in document["notes"]
    assert not (root / "picks.lock").exists()
    for name in ("comparison.json", "results.json"):
        assert b"\r" not in (root / "runs" / "r1" / "confirm" / "pick-1" / name).read_bytes()


def test_the_exports_hold_the_standing_pick_s_values(root, monkeypatch):
    """Through the toy's own runner, as a finished run's are."""
    world = World()
    set_to(world, USE)
    monkeypatch.setattr("evolvekit.evaluate.stages.run_bounded", world)
    one, two = points(root)[:2]
    with pytest.raises(execute.HarnessError, match="no combination has been chosen yet"):
        execute._best_values(root / "runs" / "r1")
    pick(root, one)
    def exported():
        return json.loads((root / "runs" / "r1" / "downloads" / "values.json").read_text(encoding="utf-8"))

    values = picks.entries(root)[0]["settings"]
    assert exported() == values and execute.export_path(root / "runs" / "r1", "settings_json").is_file()
    set_to(world, KEEP)
    pick(root, two)
    assert exported() == values, "a later keep never hides an earlier use"
    assert read_job(root / "runs" / "r1")["final"]["pick"] == 1
    (root / "picks.json").write_text("{", encoding="utf-8")
    with pytest.raises(execute.HarnessError) as said:  # the ledger's sentence, as the next study's
        execute._best_values(root / "runs" / "r1")
    assert str(said.value).startswith("runs/r1: toy-depot/picks.json cannot be read, so no point can be checked: ")


def test_the_starting_point_runs_once_for_all_picks(root, world):
    started(world, USE)
    one, two = points(root)[:2]
    pick(root, one)
    world.runs.clear()
    pick(root, two)
    assert len(world.runs) == CASES * FIRST and not world.of("start")
    start = [r for r in stored(root, 2, "results.json") if r["configuration"] == "baseline"]
    assert len(start) == CASES * FIRST and all(r["cached"] for r in start)
    assert not any(r["cached"] for r in stored(root, 2, "results.json") if r["configuration"] == two)
    first, second = picks.entries(root)
    assert (first["n"], first["ordinal"], second["n"], second["ordinal"]) == (1, 1, 2, 2)


def test_other_roles_of_a_point_are_read_from_its_stored_runs(root, world):
    started(world, OPEN)
    pick(root)
    assert stored(root)["looks"] == 2
    world.runs.clear()
    events = read_events(root / "runs" / "r1" / "confirm" / "pick-1")
    job = pick(root, allowed="1 %")
    assert not world.runs and read_events(root / "runs" / "r1" / "confirm" / "pick-1") == events
    assert not (root / "runs" / "r1" / "confirm" / "pick-2" / "events.jsonl").exists()
    entry = picks.entries(root)[1]
    assert (entry["reread_of"], entry["reads"], entry["seeds"], entry["state"], entry["active_s"]) == (1, 1, MORE, "done", 0.0)
    again = stored(root, 2)
    assert (again["looks"], again["seeds"]) == (1, stored(root)["seeds"]) and again["pick"]["n"] == 2
    assert again["measures"][1]["allowed"] == {"value": 0.01, "relative": True}
    assert stored(root, 2, "results.json") == stored(root, 1, "results.json")
    assert (root / "runs" / "r1" / "confirm" / "pick-2" / "comparison.md").is_file()
    assert [e["n"] for e in job["final"]["picks"]] == [1, 2]


def test_a_fourth_pick_is_refused_also_of_another_run_of_the_study(root, world):
    started(world, KEEP)
    all_ = points(root)
    shutil.copytree(root / "runs" / "r1", root / "runs" / "r2")
    fourth, elsewhere = a_plan(root, all_[3]), a_plan(root, all_[3], run="r2")
    for point in all_[:3]:
        pick(root, point)
    before, other = files(root), (root / "runs" / "r2" / "job.json").read_bytes()
    said = "the three picks of this study are used; a new study that holds back other cases can check more"
    assert refused(lambda: check_pick(root, "r1", fourth, **QUIET)) == said
    assert refused(lambda: check_pick(root, "r2", elsewhere, **QUIET)) == said
    assert refused(lambda: a_plan(root, all_[3], run="r2")) == said
    assert files(root) == before and (root / "runs" / "r2" / "job.json").read_bytes() == other
    assert not (root / "runs" / "r2" / "confirm").exists()


def test_the_standing_pick_is_the_run_s_answer(root, world):
    one, two = points(root)[:2]
    started(world, USE)
    pick(root, one)
    set_to(world, KEEP)
    job = pick(root, two)
    final = job["final"]
    assert (final["pick"], final["candidate"], final["decision"], final["confirmed"]) == (1, one, "use", True)
    assert [(e["n"], e["decision"]) for e in final["picks"]] == [(1, "use"), (2, "keep")]
    assert "unfinished" not in final
    before, curve = files(root), (root / "runs" / "r1" / "tradeoff.json").read_bytes()
    assert refused(lambda: final_check(root, "r1", **QUIET)) == "every pick of run r1 is finished, so no check of it is waiting", "nothing is left to check, and nothing runs"
    assert files(root) == before and (root / "runs" / "r1" / "tradeoff.json").read_bytes() == curve
    assert read_job(root / "runs" / "r1")["final"] == final
    assert refused(lambda: final_check(root, "r1", seeds=6, **QUIET)) == "a pick's runs per case are fixed by the study"
    assert files(root) == before


def test_the_second_read_has_the_time_the_plan_keeps_and_says_its_runs_first(root, world):
    started(world, OPEN)
    begun = []
    world.on_run = lambda w: begun.append(picks.entries(root)[0]["begun"])
    job = pick(root)
    assert begun == [None] * (2 * CASES * FIRST) + [MORE] * (2 * CASES * (MORE - FIRST))
    entry, = picks.entries(root)
    assert (entry["reads"], entry["seeds"], entry["begun"]) == (2, MORE, MORE) and stored(root)["looks"] == 2
    assert job["check"] == {"seeds": MORE, "label": "pick-1", "pick": 1} and job["final"]["seeds"] == MORE


def test_only_the_picks_that_may_are_read_twice(root, world, monkeypatch):
    monkeypatch.setattr(picks, "SECOND_READ", (1,))
    started(world, OPEN)
    one, two = points(root)[:2]
    pick(root, one)
    pick(root, two)
    assert [e["reads"] for e in picks.entries(root)] == [2, 1]


def test_the_time_of_a_second_read(root, world):
    """Decision 15: what the plan keeps for the check, and never less than the first read took."""
    run, entry = root / "runs" / "r1", {"label": "pick-1"}
    plan = execute._check_plan({"check_seeds": 3, "workers": 4, "run_s": 2.0}, load_study(root))
    assert execute._second_read_s(run, {"final_check_s": 18.0}, plan, 3, entry) == 18.0
    assert execute._second_read_s(run, {}, plan, 3, entry) == math.ceil(2 * 3 * 3 / 4) * 2.0
    assert execute._second_read_s(run, {"final_check_s": None}, plan, 3, entry) == 10.0
    (run / "confirm" / "pick-1").mkdir(parents=True)
    (run / "confirm" / "pick-1" / "events.jsonl").write_text("".join(
        json.dumps({"session": session, "ts": f"2026-11-30T10:{at}+00:00"}) + "\n"
        for session, at in (("a", "00:00"), ("a", "00:40"), ("b", "10:00"), ("b", "10:02.5"))), encoding="utf-8")
    assert execute._second_read_s(run, {"final_check_s": 18.0}, plan, 3, entry) == 42.5, "all the sessions it took"
    assert execute._second_read_s(run, {"final_check_s": 60.0}, plan, 3, entry) == 60.0


def test_a_study_that_waited_for_its_pick_has_its_second_read(root, world):
    """The study's own hours are long over."""
    path = root / "runs" / "r1" / "job.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "started_at": "2020-01-01T00:00:00+00:00"}),
                    encoding="utf-8")
    started(world, OPEN)
    pick(root)
    assert picks.entries(root)[0]["reads"] == 2


@pytest.mark.serial
def test_a_continuation_between_two_picks_keeps_the_count_and_the_answer(root, world, monkeypatch):
    one, two = points(root)[:2]
    started(world, USE)
    job = pick(root, one)
    ended = job["search_finished_at"]
    monkeypatch.undo()  # the search runs the toy itself
    job = continue_study(root, "r1", hours=0.001, **QUIET)
    assert job["phase"] == "done" and job["search"]["generations"] > 3 and job["search_finished_at"] >= ended
    assert (job["final"]["pick"], job["final"]["candidate"], job["final"]["decision"]) == (1, one, "use")
    document = json.loads((root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))
    assert document["picks"]["left"] == 2 and "no point has been checked on the held-back cases" not in document["notes"]
    again = World()
    set_to(again, KEEP)
    monkeypatch.setattr("evolvekit.evaluate.stages.run_bounded", again)
    pick(root, two)
    assert [(e["n"], e["ordinal"], e["decision"]) for e in picks.entries(root)] == [(1, 1, "use"), (2, 2, "keep")]


def test_a_stopped_pick_is_finished_by_the_final_check(root, world):
    started(world, USE)

    def stop(w: World) -> None:
        if len(w.runs) == 1:  # a session of this check before this one, which ran for 5 s
            events = root / "runs" / "r1" / "confirm" / "pick-1" / "events.jsonl"
            with events.open("a", encoding="utf-8") as handle:
                for at in ("10:00:00", "10:00:05"):
                    handle.write(json.dumps({"type": "x", "session": "before", "ts": f"2026-11-30T{at}+00:00"}) + "\n")
        if len(w.runs) == 5:
            execute_stop(root)

    world.on_run = stop
    job = pick(root)
    assert job["phase"] == "stopped" and job["final"] == {"stopped": True, "pick": 1, "tradeoff": "tradeoff.json"}
    entry, = picks.entries(root)
    assert (entry["state"], entry["reads"], entry["decision"]) == ("stopped", 0, None) and not (root / "picks.lock").exists()
    assert entry["active_s"] >= 5.0, "the seconds it ran, all its sessions"
    assert json.loads((root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))["picks"]["left"] == 2, "it counts"
    said = f"pick 1 ({entry['id']}) is not finished: finish its check first"
    assert refused(lambda: a_plan(root, points(root)[1])) == said
    before = files(root)
    for call in (lambda: continue_study(root, "r1", hours=0.001, **QUIET), lambda: resume_study(root, "r1", **QUIET)):
        assert refused(call) == "finish pick 1's check first"
    assert refused(lambda: final_check(root, "r1", seeds=6, **QUIET)) == "a pick's runs per case are fixed by the study"
    assert files(root) == before
    done = len(world.runs)
    (root / "runs" / "r1" / STOP_REQUEST).write_text("stop", encoding="utf-8")  # asked for once more, after it had stopped
    states = []
    world.on_run = lambda w: [s.poll() for s in STOPS] and states.append(picks.entries(root)[0]["state"])
    job = final_check(root, "r1", **QUIET)
    assert set(states) == {"checking"}, "while it is finished it is being checked"
    assert job["phase"] == "done" and job["final"]["decision"] == "use" and len(picks.entries(root)) == 1
    assert len(world.runs) <= done + 2 * CASES * FIRST - 4, "what was finished is not run again"
    assert picks.entries(root)[0]["state"] == "done"


def execute_stop(root: Path) -> None:
    """A stop as a person asks for it, seen at once."""
    (root / "runs" / "r1" / STOP_REQUEST).write_text("stop", encoding="utf-8")
    for thread_stop in STOPS:
        thread_stop.poll()


STOPS: list = []


@pytest.fixture(autouse=True)
def stops(monkeypatch):
    """The stop watchers of the checks, so that a test needs not wait for their clock."""
    STOPS.clear()
    own = execute.RunStop

    class Noted(own):
        def __init__(self, *args, **how):
            super().__init__(*args, **how)
            STOPS.append(self)

    monkeypatch.setattr(execute, "RunStop", Noted)


def test_a_stopped_pick_beside_a_finished_one_says_both(root, world):
    one, two = points(root)[:2]
    started(world, USE)
    pick(root, one)
    world.runs.clear()
    world.on_run = lambda w: execute_stop(root) if len(w.runs) == 2 else None
    job = pick(root, two)
    assert job["phase"] == "stopped" and (job["final"]["pick"], job["final"]["unfinished"]) == (1, 2)
    assert [e["n"] for e in job["final"]["picks"]] == [1]


def test_an_error_leaves_a_pick_to_be_finished(root, world):
    started(world, USE)

    def fail(w: World) -> None:
        if len(w.runs) == 4:
            raise OSError("the disk is full")

    world.on_run = fail
    with pytest.raises(OSError):
        pick(root)
    job = read_job(root / "runs" / "r1")
    assert (job["phase"], job["error"]) == ("failed", "OSError: the disk is full")
    assert picks.entries(root)[0]["state"] == "checking" and not (root / "picks.lock").exists()
    world.on_run = lambda w: None
    job = final_check(root, "r1", **QUIET)
    assert job["phase"] == "done" and "error" not in job and picks.entries(root)[0]["state"] == "done"


def test_the_search_s_own_pick_is_checked_in_its_job(root, world):
    """By the process of the search, whose phase is its own."""
    started(world, USE)
    plan = a_plan(root)
    run = root / "runs" / "r1"
    job = execute.Job.resume(run, read_job(run), "search")
    assert check_pick(root, "r1", plan, by="bend", job=job, **QUIET) is job.state
    assert job.state["phase"] == "done" and job.state["final"]["pick"] == 1 and picks.entries(root)[0]["by"] == "bend"
    assert stored(root)["pick"]["by"] == "bend"


def test_a_stop_asked_for_before_the_search_s_own_pick_holds(root, world):
    started(world, USE)
    plan = a_plan(root)
    run = root / "runs" / "r1"
    job = execute.Job.resume(run, read_job(run), "search")
    world.on_run = lambda w: [s.poll() for s in STOPS]
    (run / STOP_REQUEST).write_text("stop", encoding="utf-8")
    assert check_pick(root, "r1", plan, by="bend", job=job, **QUIET)["phase"] == "stopped"


def test_a_pick_of_a_search_stopped_in_its_first_round(root, world):
    """No round is on record, and there are points all the same."""
    path = root / "runs" / "r1" / "job.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state.update(phase="stopped", search={**state["search"], "generations": 0, "stop_reason": "stopped on request"})
    path.write_text(json.dumps(state), encoding="utf-8")
    started(world, USE)
    assert pick(root)["final"]["decision"] == "use"


def test_a_one_measure_run_has_no_ledger_and_no_lock(tmp_path, world, monkeypatch):
    started(world, USE)
    root = a_home(tmp_path, {"levels": [LOWER_TOTAL]}, generations=1) / "studies" / "toy-depot"
    monkeypatch.setattr(picks, "study_lock", lambda root: pytest.fail("a one-measure run takes no lock"))
    job = run_study(root, "r1", **QUIET)
    assert job["phase"] == "done" and "search_finished_at" not in job and "pick" not in json.dumps(job)
    assert final_check(root, "r1", **QUIET)["final"] == job["final"]
    assert continue_study(root, "r1", hours=0.001, **QUIET)["phase"] == "done"
    assert not (root / "picks.json").exists() and not (root / "picks.lock").exists()
    monkeypatch.undo()
    before = snapshot(root)
    plan = picks.PickPlan("g001-c0002", {}, "tradeoff.json", [], (), {}, {}, {}, {})
    assert refused(lambda: check_pick(root, "r1", plan, **QUIET)) == "this run has one goal, so its final check is the check"
    assert snapshot(root) == before


def test_when_the_search_of_a_trade_off_ended_is_on_record(tmp_path):
    root = a_study(tmp_path, [LOWER_TOTAL, MORE_PICKED], generations=1)
    job = run_study(root, "r1", **QUIET)
    assert job["search_finished_at"] and job["final"]["skipped"]
    assert resume_study(root, "r1", **QUIET)["search_finished_at"] >= job["search_finished_at"]


def test_a_pick_under_a_goal_file_is_the_first(root, world):
    started(world, USE)
    plan = plan_pick(root, "r1", some_point(root), goal_file=goal_file(root, {"measures": CAPPED}),
                     gain=["total"], may_lose={"picked_count": "3 %"})
    check_pick(root, "r1", plan, **QUIET)
    assert picks.entries(root)[0]["goal"] == "tradeoff.mygoal.json" == stored(root)["pick"]["goal"]


# -- what a document says ---------------------------------------------------------------------------


def test_the_documents_say_the_study_s_picks_and_null_when_they_cannot_be_read(root, world, tmp_path):
    goal = goal_file(root, {"measures": [LOWER_TOTAL]})
    assert rerank.rerank(root, "r1", goal)[1]["picks"] == {"allowed": 3, "used": [], "left": 3}
    started(world, USE)
    pick(root)
    document = rerank.rerank(root, "r1", goal)[1]
    assert document["picks"]["left"] == 2 and document["picks"] == picks.used(root, load_study(root))
    (root / "picks.json").write_text("{", encoding="utf-8")
    assert rerank.rerank(root, "r1", goal)[1]["picks"] is None
    path = execute.write_tradeoff(root, root / "runs" / "r1", load_study(root), study_harness(root))
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["picks"] is None
    assert "no point has been checked on the held-back cases" not in document["notes"], "that is not known"


def test_a_torn_ledger_is_never_the_end_of_a_search(tmp_path):
    root = a_study(tmp_path, [LOWER_TOTAL, MORE_PICKED], generations=1)
    (root / "picks.json").write_text("{", encoding="utf-8")
    job = run_study(root, "r1", **QUIET)
    assert job["phase"] == "done" and job["final"] == {"skipped": execute.NOT_CHECKED, "tradeoff": "tradeoff.json"}
    before = files(root)
    for call in (lambda: final_check(root, "r1", **QUIET), lambda: resume_study(root, "r1", **QUIET),
                 lambda: continue_study(root, "r1", hours=0.001, **QUIET)):
        assert "toy-depot/picks.json cannot be read" in refused(call)
    assert files(root) == before


# -- a process that dies ---------------------------------------------------------------------------------


class Killed(KeyboardInterrupt):
    """The process is gone: nothing that handles errors sees it."""


def kill(*_args, **_how):
    raise Killed


def kill_at_write(monkeypatch, name: str, nth: int) -> None:
    """Dies before the `nth` writing of `confirm/pick-1/<name>` by a read (its declaration is another)."""
    own, count = confirming._atomic_write, [0]

    def write(path: Path, text: str) -> None:
        if path.name == name and path.parent.name == "pick-1" and not (name == "comparison.json" and '"looks": 0' in text):
            count[0] += 1
            if count[0] == nth:
                raise Killed
        own(path, text)

    monkeypatch.setattr(confirming, "_atomic_write", write)


def kill_when_done(monkeypatch) -> None:
    own = picks.update

    def update(root, n, **fields):
        if fields.get("state") == "done":
            raise Killed
        own(root, n, **fields)

    monkeypatch.setattr(picks, "update", update)


def at_run(world: World, nth: int):
    def on_run(w: World) -> None:
        if len(w.runs) == nth:
            raise Killed
    world.on_run = on_run


ONE_READ = 2 * CASES * FIRST


def job_of_the_dead(root: Path) -> None:
    path = root / "runs" / "r1" / "job.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "pid": 0}), encoding="utf-8")


KILLS = {
    "1 the entry is written": lambda mp, w: mp.setattr(execute.Job, "resume", kill),
    "2 the comparison is declared": lambda mp, w: mp.setattr(execute, "_extend_check", kill),
    "3 between runs": lambda mp, w: at_run(w, 8),
    "4 the first read is written": lambda mp, w: mp.setattr(execute, "runs_can_help", kill),
    "4b and how many runs are added is": lambda mp, w: at_run(w, ONE_READ + 1),
    "5 during the second read's runs": lambda mp, w: at_run(w, ONE_READ + 7),
    "6a between the files of the first read": lambda mp, w: kill_at_write(mp, "comparison.json", 1),
    "6b between the files of the second read": lambda mp, w: kill_at_write(mp, "comparison.json", 2),
    "6c before the files of the second read": lambda mp, w: kill_at_write(mp, "results.json", 2),
    "7 the second read is written": lambda mp, w: kill_when_done(mp),
    "8 the ledger says so": lambda mp, w: mp.setattr(execute, "_final_check", kill),
}


def the_answer(root: Path) -> tuple:
    entry, = picks.entries(root)
    moving = ("fixed_at", "started_at", "finished_at", "active_s")
    runs = sorted(json.dumps({k: v for k, v in run.items() if k != "cached"}, sort_keys=True) for run in stored(root, 1, "results.json"))
    final = read_job(root / "runs" / "r1")["final"]
    return (stored(root), runs, {k: v for k, v in entry.items() if k not in moving},
            (root / "runs" / "r1" / "confirm" / "pick-1" / "comparison.md").read_text(encoding="utf-8"),
            {k: v for k, v in final.items() if k != "picks"}, [p["n"] for p in final["picks"]])


@pytest.fixture(scope="module")
def uninterrupted():
    """The answer of the check no process died in, kept for the module."""
    return {}


@pytest.mark.parametrize("point", list(KILLS))
def test_whenever_the_process_dies_the_same_pick_is_finished(root, world, monkeypatch, uninterrupted, point, tmp_path):
    if not uninterrupted:
        other = tmp_path / "whole" / "studies" / "toy-depot"
        shutil.copytree(root, other)
        started(world, OPEN)
        pick(other)
        uninterrupted["answer"], uninterrupted["runs"] = the_answer(other), sorted(world.runs)
        assert uninterrupted["answer"][0]["looks"] == 2
    started(world, OPEN)
    before = read_job(root / "runs" / "r1")
    plan = a_plan(root)
    with monkeypatch.context() as patched:
        KILLS[point](patched, world)
        with pytest.raises(Killed):
            check_pick(root, "r1", plan, **QUIET)
    world.on_run = lambda w: None
    entry, = picks.entries(root)
    job = read_job(root / "runs" / "r1")
    job_of_the_dead(root)
    if point.startswith("1"):
        assert job == before and not (root / "runs" / "r1" / "confirm").exists()
    else:
        assert job["phase"] == "check"
        assert stored(root)["measures"] == entry["judged"] and stored(root)["pick"]["level"] == entry["level"]
    if not point.startswith("8"):
        assert entry["state"] == "checking" and picks.used(root, load_study(root))["left"] == 2
        assert refused(lambda: a_plan(root, points(root)[1])).startswith("pick 1 (")
    planned(root, final_check_s=10 * 18.0 if entry["begun"] else 18.0)  # decided before: not asked again

    job = final_check(root, "r1", **QUIET)
    assert job["phase"] == "done"
    assert the_answer(root) == uninterrupted["answer"]
    died_in = 1 if "runs" in point else 0  # the run it died in had not finished
    assert len(world.runs) == len(uninterrupted["runs"]) + died_in and sorted(set(world.runs)) == uninterrupted["runs"]
    before = files(root)
    assert refused(lambda: final_check(root, "r1", **QUIET)) == "every pick of run r1 is finished, so no check of it is waiting"
    assert files(root) == before and stored(root)["looks"] == 2, "never a third read"


@pytest.mark.parametrize("point", ["4 the first read is written", "6a between the files of the first read"])
def test_a_run_that_failed_is_not_tried_again_after_the_fact(root, world, monkeypatch, point, tmp_path):
    """Two attempts fail, a third would not: the read was made when its runs were all there."""
    broken = ("point", "s3", CHECK_SEEDS[1])
    planned(root, final_check_s=0.0, run_s=1e6)  # no time for a second read, whose runs may be tried again
    answers = []
    for dies in (False, True):
        here = tmp_path / str(dies) / "studies" / "toy-depot"
        shutil.copytree(root, here)
        started(world, USE)
        world.fails = {broken: 2}
        with monkeypatch.context() as patched:
            if dies:
                KILLS[point](patched, world)
                with pytest.raises(Killed):
                    pick(here)
            else:
                pick(here)
        if dies:
            world.runs.clear()
            final_check(here, "r1", **QUIET)
            assert not world.runs
        answers.append(the_answer(here))
    assert answers[0] == answers[1]
    failed = [(r["instance"], r["seed"]) for r in stored(here, 1, "results.json") if not r["ok"]]
    assert failed == [broken[1:]] * 2 and answers[0][0]["looks"] == 1


@pytest.mark.parametrize("point, reads", [("4 the first read is written", 1), ("7 the second read is written", 2)])
def test_a_read_that_is_written_down_is_never_made_again(root, world, monkeypatch, point, reads):
    """Also when its runs are gone: the stored comparison is the read."""
    started(world, OPEN)
    with monkeypatch.context() as patched:
        KILLS[point](patched, world)
        with pytest.raises(Killed):
            pick(root)
    folder = root / "runs" / "r1" / "confirm"
    (folder / "pick-1" / "results.json").unlink()
    shutil.rmtree(folder / "picks")
    read = stored(root)
    world.runs.clear()
    planned(root, final_check_s=0.0, run_s=1e6)  # no time for another read
    final_check(root, "r1", **QUIET)
    assert not world.runs and stored(root) == read and picks.entries(root)[0]["reads"] == reads
    if reads == 1:
        assert read_job(root / "runs" / "r1")["check"] == {"seeds": FIRST, "label": "pick-1", "pick": 1}


def test_a_page_the_process_did_not_come_to_is_written(root, world, monkeypatch):
    started(world, OPEN)
    own = confirming.render_markdown
    with monkeypatch.context() as patched:
        patched.setattr(confirming, "render_markdown", lambda c: kill() if c.looks == 2 else own(c))
        with pytest.raises(Killed):
            pick(root)
    page = root / "runs" / "r1" / "confirm" / "pick-1" / "comparison.md"
    assert "The answer was read 1 time(s)" in page.read_text(encoding="utf-8")
    final_check(root, "r1", **QUIET)
    assert "The answer was read 2 time(s)" in page.read_text(encoding="utf-8")


def test_a_re_read_that_died_is_read_again_and_runs_nothing(root, world, monkeypatch):
    started(world, OPEN)
    pick(root)
    world.runs.clear()
    with monkeypatch.context() as patched:
        patched.setattr(execute, "store", kill)
        with pytest.raises(Killed):
            pick(root, allowed="1 %")
    assert stored(root, 2)["looks"] == 0
    final_check(root, "r1", **QUIET)
    assert not world.runs and stored(root, 2)["looks"] == 1
    assert [(e["reads"], e["state"]) for e in picks.entries(root)] == [(2, "done"), (1, "done")]


def test_a_pick_is_finished_with_the_roles_it_started_with_whatever_the_goal_says_now(root, world, monkeypatch):
    started(world, USE)
    plan = a_plan(root)
    with monkeypatch.context() as patched:
        patched.setattr(execute, "_extend_check", kill)
        with pytest.raises(Killed):
            check_pick(root, "r1", plan, **QUIET)
    entry, = picks.entries(root)
    monkeypatch.setattr(picks, "pick_alpha", lambda *a: 0.2)
    monkeypatch.setattr(confirming, "PICK_ALPHA", 0.2)
    study = load_study(root)
    save_study(study, root)
    (root / "study.yaml").write_text((root / "study.yaml").read_text(encoding="utf-8").replace("8 %", "1 %"), encoding="utf-8")
    final_check(root, "r1", **QUIET)
    done, = picks.entries(root)
    fixed = set(entry) - picks.MOVING
    assert {k: done[k] for k in fixed} == {k: entry[k] for k in fixed}
    assert stored(root)["measures"] == entry["judged"] and stored(root)["pick"]["level"] == entry["level"]


def test_a_held_back_case_that_changed_meanwhile_is_put_back_first(root, world, monkeypatch):
    started(world, USE)
    with monkeypatch.context() as patched:
        patched.setattr(execute, "runs_can_help", kill)
        world.gains = OPEN["gains"]
        world.sd = OPEN["sd"]
        with pytest.raises(Killed):
            pick(root)
    case = root / "cases" / "s3.json"
    whole, before = case.read_bytes(), files(root)
    case.write_bytes(whole + b" ")
    assert refused(lambda: final_check(root, "r1", **QUIET)) == (
        "held-back case cases/s3.json is not what it was; put it back to finish the check of pick 1")
    assert files(root) == before
    case.write_bytes(whole)
    assert final_check(root, "r1", **QUIET)["final"]["decision"]


def test_an_answer_that_was_read_for_good_needs_no_case(root, world, monkeypatch):
    started(world, OPEN)
    with monkeypatch.context() as patched:
        kill_when_done(patched)
        with pytest.raises(Killed):
            pick(root)
    (root / "cases" / "s3.json").unlink()
    runs = len(world.runs)
    assert final_check(root, "r1", **QUIET)["phase"] == "done" and len(world.runs) == runs


def test_a_run_made_anew_under_the_name_of_a_deleted_one_does_not_finish_its_pick(root, world, monkeypatch):
    started(world, USE)
    with monkeypatch.context() as patched:
        patched.setattr(execute.Job, "resume", kill)
        with pytest.raises(Killed):
            pick(root)
    entry, = picks.entries(root)
    rewrite(root, entry["id"], params={"threshold": 1.0, "factor": 1.0})
    before = files(root)
    assert refused(lambda: final_check(root, "r1", **QUIET)) == (
        f"run r1 has no point {entry['id']} with the settings pick 1 started with, so its check cannot be finished; "
        "it ends when the folder of run r1 is deleted")
    assert files(root) == before and not world.runs
    shutil.rmtree(root / "runs" / "r1")
    assert picks.unfinished(root) is None and len(picks.entries(root)) == 1


# -- nothing is spent by what cannot be checked ---------------------------------------------------------


def test_a_check_that_cannot_be_made_spends_no_pick(root, world, monkeypatch):
    plan = a_plan(root)
    run = root / "runs" / "r1"
    config = (run / "evolvekit.yaml").read_bytes()
    before = files(root)
    (run / "evolvekit.yaml").write_bytes(b"evaluate: [")
    said = refused(lambda: check_pick(root, "r1", plan, **QUIET))
    assert said and files(root) == before
    (run / "evolvekit.yaml").write_bytes(config)
    monkeypatch.setattr(confirming, "_with_instances", lambda *a: (_ for _ in ()).throw(ValueError("no such\ncase")))
    assert refused(lambda: check_pick(root, "r1", plan, **QUIET)) == "no such case"
    assert files(root) == before and not (root / "picks.json").exists() and not (run / "confirm").exists()
    (run / "job.json").write_text("{", encoding="utf-8")
    assert refused(lambda: check_pick(root, "r1", plan, **QUIET)) == (
        "run r1 has no readable job.json, so no point of it can be checked")
    assert refused(lambda: check_pick(root, "r9", plan, **QUIET)).startswith("run r9 has no readable job.json")
    assert not (root / "runs" / "r9").exists()


def test_nothing_to_finish_is_said(root, world):
    assert refused(lambda: check_pick(root, "r1", None, **QUIET)) == "no check of run r1 is waiting to be finished"


def test_a_search_that_has_not_ended_is_refused_also_when_it_ended_when_planned(root, world):
    plan = a_plan(root)
    path = root / "runs" / "r1" / "job.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**state, "phase": "search", "pid": 0}), encoding="utf-8")
    before = files(root)
    assert refused(lambda: check_pick(root, "r1", plan, **QUIET)).startswith("the search of run r1 has not ended")
    path.write_text(json.dumps({**state, "search": {**state["search"], "aborted": True, "stop_reason": "x"}}), encoding="utf-8")
    assert refused(lambda: check_pick(root, "r1", plan, **QUIET)) == "the search of run r1 was aborted: x"
    assert files(root)[1] == before[1]


# -- two at once -------------------------------------------------------------------------------------------


@pytest.fixture
def held(root, world):
    """A pick whose check stands in its first run; released at the end of the test, and then finished."""
    started(world, USE)
    inside, go = threading.Event(), threading.Event()

    def wait(_world) -> None:
        inside.set()
        assert go.wait(60)

    world.on_run = wait
    plan, ended = a_plan(root), []
    thread = threading.Thread(target=lambda: ended.append(check_pick(root, "r1", plan, **QUIET)))
    thread.start()
    assert inside.wait(60)
    yield root
    go.set()
    thread.join(60)
    assert ended and ended[0]["phase"] == "done" and len(picks.entries(root)) == 1


GOING = "another check of this study is going"


@pytest.mark.parametrize("what", ["pick", "pick of another run", "final check", "resume", "continue"])
def test_while_a_pick_is_checked_nothing_else_of_the_study_s_picks_begins(held, what):
    root = held
    if what == "pick of another run":
        shutil.copytree(root / "runs" / "r1", root / "runs" / "r2", ignore=shutil.ignore_patterns("confirm"))
    before = files(root)
    call = {
        "pick": lambda: check_pick(root, "r1", None, **QUIET),
        "pick of another run": lambda: check_pick(root, "r2", None, **QUIET),
        "final check": lambda: final_check(root, "r1", **QUIET),
        "resume": lambda: resume_study(root, "r1", **QUIET),
        "continue": lambda: continue_study(root, "r1", hours=0.001, **QUIET),
    }[what]
    assert refused(call) == GOING and files(root) == before


@pytest.mark.parametrize("argv", [["--check"], ["--resume"], ["--continue", "--hours", "0.001"]])
def test_a_refused_process_leaves_the_run_as_it_is(held, argv, capsys):
    """The process the app starts (`app/job.py`): what it writes over nothing."""
    root = held
    before = files(root)
    assert job_process.main([str(root), "r1", *argv]) == 1
    assert files(root) == before and capsys.readouterr().err.strip() == f"error: {GOING}"


def test_a_pick_while_a_continuation_holds_the_lock(root, world, monkeypatch):
    plan = a_plan(root)
    found, own = [], execute.Job.resume.__func__

    def resume(cls, run_dir, state, phase):
        before = files(root)
        found.append((refused(lambda: check_pick(root, "r1", plan, **QUIET)), files(root) == before))
        return own(cls, run_dir, state, phase)

    monkeypatch.setattr(execute.Job, "resume", classmethod(resume))
    monkeypatch.setattr("evolvekit.search.driver.Driver.run", kill)
    for call in (lambda: continue_study(root, "r1", hours=0.001, **QUIET), lambda: resume_study(root, "r1", **QUIET),
                 lambda: final_check(root, "r1", **QUIET)):
        found.clear()
        try:
            call()
        except Killed:
            pass
        assert found == [(GOING, True)] and not (root / "picks.lock").exists()


@pytest.fixture
def another_process():
    process = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    yield process
    process.communicate()


@pytest.mark.parametrize("phase", ["search", "check"])
def test_a_pick_while_another_process_has_the_run(root, world, another_process, phase, capsys):
    plan = a_plan(root)
    path = root / "runs" / "r1" / "job.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**state, "phase": phase, "pid": another_process.pid, "resumed_at": execute._now()}),
                    encoding="utf-8")
    before = files(root)
    said = "run r1 has not ended yet; wait for it (evolvekit study wait toy-depot)"
    assert refused(lambda: check_pick(root, "r1", plan, **QUIET)) == said and files(root) == before
    assert not (root / "picks.lock").exists()
    # What the app's process writes when it fails: nothing over a run that another process has.
    assert job_process.main([str(root), "r1", "--continue", "--hours", "-1"]) == 1
    assert files(root) == before


def test_the_engine_s_own_lock_of_the_run_is_looked_at_too(root, world, another_process):
    plan = a_plan(root)
    (root / "runs" / "r1" / ".lock").write_text(json.dumps({"pid": another_process.pid, "started": execute._now()}),
                                                encoding="utf-8")
    before = files(root)
    assert "has not ended yet" in refused(lambda: check_pick(root, "r1", plan, **QUIET)) and files(root) == before


@pytest.mark.skipif(pid_started_at(os.getpid()) is None, reason="a process's start cannot be read here")
def test_the_app_s_process_says_failed_over_its_own_and_over_a_dead_one(root, capsys):
    path = root / "runs" / "r1" / "job.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    for pid in (os.getpid(), 0):
        path.write_text(json.dumps({**state, "phase": "search", "pid": pid}), encoding="utf-8")
        assert job_process.main([str(root), "r1", "--continue", "--hours", "-1"]) == 1
        assert read_job(root / "runs" / "r1")["phase"] == "failed"


def test_a_lock_left_by_a_process_that_is_gone_is_no_check(root, world):
    started(world, USE)
    (root / "picks.lock").write_text(json.dumps({"pid": 0, "host": socket.gethostname(),
                                                 "started": "2026-01-01T00:00:00+00:00"}), encoding="utf-8")
    assert pick(root)["phase"] == "done" and not (root / "picks.lock").exists()


def test_two_runs_of_a_study_count_together(root, world):
    started(world, KEEP)
    one, two = points(root)[:2]
    shutil.copytree(root / "runs" / "r1", root / "runs" / "r2")
    pick(root, one)
    check_pick(root, "r2", a_plan(root, two, run="r2"), **QUIET)
    assert [(e["n"], e["ordinal"], e["run"]) for e in picks.entries(root)] == [(1, 1, "r1"), (2, 2, "r2")]
    assert [e["n"] for e in read_job(root / "runs" / "r2")["final"]["picks"]] == [2], "a run's own"
    assert stored(root)["pick"]["n"] == 1 and (root / "runs" / "r2" / "confirm" / "pick-2" / "comparison.json").is_file()


# -- found in review ------------------------------------------------------------------------------------


def test_only_more_held_back_cases_could_tell_and_that_stays_the_pick_s(root, world):
    """M2: `limited_by` is the pick's; the next one says it anew."""
    started(world, CASES_DIFFER)
    one, two = points(root)[:2]
    job = pick(root, one)
    entry = picks.entries(root)[0]
    assert (entry["limited_by"], entry["reads"]) == ("cases", 1)
    assert job["check"] == {"seeds": FIRST, "label": "pick-1", "pick": 1, "limited_by": "cases"}
    started(world, USE)
    job = pick(root, two)
    assert picks.entries(root)[1]["limited_by"] is None and "limited_by" not in job["check"]


def automatic(root: Path, plan, **how) -> execute.Job:
    """The search's own pick, in its process: its job is still in phase search."""
    run = root / "runs" / "r1"
    job = execute.Job.resume(run, read_job(run), "search")
    check_pick(root, "r1", plan, by="bend", job=job, **{**QUIET, **how})
    return job


def test_the_search_s_own_pick_over_held_back_cases_that_share_content_is_refused(root, world):
    """The same `PickRefused` as any other refusal, in the search's own process: nothing runs or is written,
    and the run's job is as it was (what an automatic pick then records is Task 6's, R6)."""
    started(world, USE)
    plan = a_plan(root)
    shutil.copy(root / "cases" / "s2.json", root / "cases" / "s4.json")
    plan = replace(plan, cases=picks._cases(root, load_study(root)))  # noqa: SLF001  (plan_pick refuses to make it)
    run = root / "runs" / "r1"
    job = execute.Job.resume(run, read_job(run), "search")
    before, state = snapshot(root), dict(job.state)
    said = refused(lambda: check_pick(root, "r1", plan, by="bend", job=job, **QUIET))
    assert said == ("held-back cases cases/s2.json and cases/s4.json have the same content; keep only one of each in the "
                    "study before a point is picked")
    assert snapshot(root) == before and job.state == state and not world.runs and not picks.entries(root)


def phase_check_killed(monkeypatch):
    own = execute.Job.update

    def update(self, **fields):
        if fields.get("phase") == "check":
            raise Killed
        own(self, **fields)

    monkeypatch.setattr(execute.Job, "update", update)


@pytest.mark.parametrize("point", ["the phase is check", "between runs", "the first read is written"])
def test_the_search_s_own_pick_that_dies_is_finished_by_the_final_check(root, world, monkeypatch, point, tmp_path):
    """Its entry is written while `job.json` still says search: the search had ended, or there would be no entry."""
    other = tmp_path / "whole" / "studies" / "toy-depot"
    shutil.copytree(root, other)
    started(world, OPEN)
    phases = []
    world.on_run = lambda w: phases.append(read_job(other / "runs" / "r1")["phase"])
    automatic(other, a_plan(other))
    assert set(phases) == {"check"}, "its phase is the check's while it runs"
    whole = the_answer(other)
    started(world, OPEN)
    with monkeypatch.context() as patched:
        {"the phase is check": lambda: phase_check_killed(patched), "between runs": lambda: at_run(world, 8),
         "the first read is written": lambda: patched.setattr(execute, "runs_can_help", kill)}[point]()
        with pytest.raises(Killed):
            automatic(root, a_plan(root))
    world.on_run = lambda w: None
    job_of_the_dead(root)
    assert picks.entries(root)[0]["state"] == "checking"
    assert refused(lambda: resume_study(root, "r1", **QUIET)) == "finish pick 1's check first"
    job = final_check(root, "r1", **QUIET)
    assert job["phase"] == "done" and the_answer(root) == whole


@pytest.mark.parametrize("call", ["final check", "resume", "continue"])
def test_what_job_json_says_is_read_again_under_the_lock(root, world, monkeypatch, call):
    """M6, M41: whatever happened between the first look and the lock, the run goes on from what is written then. The
    final check from a pick whose check was stopped, so that it goes on (M10 of the final review); a resume and a
    continuation from a finished one, as they are refused while one is not."""
    started(world, USE)
    if call == "final check":
        world.on_run = lambda w: execute_stop(root) if len(w.runs) == 3 else None
    pick(root)
    world.on_run = lambda w: None
    assert (picks.entries(root)[0]["state"] == "stopped") == (call == "final check")
    own, path = picks.study_lock, root / "runs" / "r1" / "job.json"

    def lock(at):
        state = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**state, "said_meanwhile": True}), encoding="utf-8")
        return own(at)

    monkeypatch.setattr(picks, "study_lock", lock)
    monkeypatch.setattr("evolvekit.search.driver.Driver.run", kill)
    if call == "final check":
        job = final_check(root, "r1", **QUIET)
        assert job["phase"] == "done" and job["final"]["pick"] == 1 and picks.entries(root)[0]["state"] == "done"
    else:
        with pytest.raises(Killed):
            {"resume": lambda: resume_study(root, "r1", **QUIET),
             "continue": lambda: continue_study(root, "r1", hours=0.001, **QUIET)}[call]()
    assert read_job(root / "runs" / "r1")["said_meanwhile"] is True


def test_a_traded_run_is_checked_on_the_runs_per_case_the_study_fixed(root, world):
    """Also before any pick: a later pick's first read takes the plan's."""
    before = files(root)
    assert refused(lambda: final_check(root, "r1", seeds=6, **QUIET)) == "a pick's runs per case are fixed by the study"
    assert files(root) == before


def test_the_starting_point_s_run_noise_stays_whenever_the_process_died(root, world, monkeypatch, tmp_path):
    """5: the read made again from the runs keeps what the declaration knew of the starting point."""
    path = root / "runs" / "r1" / "runs.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for row in rows:
        if row.get("operator") == "human-seed":
            row["kpi_cv"] = {"total": 0.05, "picked_count": 0.04}
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    planned(root, final_check_s=0.0, run_s=1e6)
    other = tmp_path / "whole" / "studies" / "toy-depot"
    shutil.copytree(root, other)
    started(world, USE)
    pick(other)
    started(world, USE)
    with monkeypatch.context() as patched:
        kill_at_write(patched, "comparison.json", 1)
        with pytest.raises(Killed):
            pick(root)
    final_check(root, "r1", **QUIET)
    assert stored(root)["run_noise"] == stored(other)["run_noise"] == 0.05


# -- found by the review of the stack (2026-12-10) ---------------------------------------------------------------

def test_a_run_stopped_while_a_later_pick_is_checked_keeps_its_standing_pick_on_the_card_and_in_the_status(root, world):
    """Pick 1 says use, the check of pick 2 is stopped: the card and the status said "stopped" and "not checked yet",
    as if nothing had been proven. They keep the standing pick's answer and name the check that is not finished."""
    from evolvekit.app import jobs
    from evolvekit.status import build_status

    one, two = points(root)[:2]
    started(world, USE)
    pick(root, one)
    world.runs.clear()
    world.on_run = lambda w: execute_stop(root) if len(w.runs) == 2 else None
    assert pick(root, two)["phase"] == "stopped"
    card = jobs.run_line(root, None, root / "runs" / "r1", build_status)
    assert card["kind"] == "stopped" and card["check_stopped"] is False
    assert card["pick_stopped"] == {"standing": 1, "unfinished": 2, "decision": "use"}
    assert card["line"] == "stopped · the check of pick 2 is not finished · pick 1 stands: use"
    status = jobs.status(root, "r1", build_status)
    assert status["sentence"] == "Stopped while checking pick 2: the answer stays pick 1's."
    assert status["can_check"] is True and status["pick_stopped"]["line"].startswith("Use: ")
    assert {k: v for k, v in status["pick_stopped"].items() if k != "line"} == card["pick_stopped"]


def test_a_run_whose_first_pick_s_check_was_stopped_has_no_standing_pick(root, world):
    from evolvekit.app import jobs
    from evolvekit.status import build_status

    started(world, USE)
    world.on_run = lambda w: execute_stop(root) if len(w.runs) == 2 else None
    assert pick(root)["phase"] == "stopped"
    card = jobs.run_line(root, None, root / "runs" / "r1", build_status)
    assert card["check_stopped"] is True and "pick_stopped" not in card and card["line"] == "stopped"
    assert "pick_stopped" not in jobs.status(root, "r1", build_status)


def test_a_side_of_compare_that_is_a_pick_has_the_pick_s_own_range(root, world):
    """Compare got a pick's figure without its range and said "One case: a number, no range." of a pick checked on
    several held-back cases."""
    from evolvekit.app import compare
    from evolvekit.app.store import Home
    from evolvekit.app.verdict import build_verdict
    from evolvekit.status import build_status

    started(world, USE)
    pick(root)
    side = compare.compare(Home(root.parents[1]), root.name, root.name, build_status)["a"]["final"]
    verdict = build_verdict(root, "r1")
    assert verdict["range_pct"] is not None and side["range_pct"] == verdict["range_pct"]
    assert (side["range_name"], side["bound_pct"]) == (verdict["range_name"], verdict["bound_pct"])
    assert (side["tied"], side["by_signs"]) == (False, False)


def test_a_held_back_case_that_could_not_be_read_once_is_read_again(root, monkeypatch):
    """A failed read was remembered under the file's stamp, so the page refused every pick until the app restarted."""
    from evolvekit.app import verdict
    from evolvekit.harness import memory

    study = load_study(root)
    real, failed = memory.case_digest, []

    def once(path):
        if not failed:
            failed.append(path)
            return None
        return real(path)

    monkeypatch.setattr(memory, "case_digest", once)
    monkeypatch.setattr(verdict, "_DIGESTS", {})
    assert [c["digest"] for c in verdict._held_cases(root, study)].count(None) == 1
    assert None not in [c["digest"] for c in verdict._held_cases(root, study)]


def test_the_status_of_a_run_named_by_a_relative_path_has_its_picks(root, world, monkeypatch):
    """`build_status("r1")` from the study's `runs` folder looked for picks.json two folders above "r1": in `.`."""
    from evolvekit.status import build_status

    started(world, USE)
    pick(root)
    monkeypatch.chdir(root / "runs")
    absolute = build_status(root / "runs" / "r1")["progress"]["tradeoff"]["picks"]
    assert len(absolute["used"]) == 1 and build_status("r1")["progress"]["tradeoff"]["picks"] == absolute
