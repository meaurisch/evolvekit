"""The one end a study says (`progress.end_of`), and how often it is right: made-up runs in the engine's own event
format, replayed at the end of every round (`benchmarks/eta_replay.py` does the same over recorded ones)."""

from __future__ import annotations

import importlib.util
import json
import math
import random
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from evolvekit.app import jobs, progress, scheduler
from evolvekit.harness.plan import converged, round_records
from evolvekit.harness.study import load_study, save_study
from evolvekit.status import build_status
from test_app_combinations import a_study, at, write
from test_app_progress import PLAN, Scene, checking, live, moment
from test_per_group import per_group_run

BENCH = Path(__file__).resolve().parents[1] / "benchmarks" / "eta_replay.py"
START = datetime(2026, 1, 5, 6, 0, tzinfo=timezone.utc)
KEYS = {"at", "words", "spread_s", "at_s", "from_s", "to_s", "basis", "basis_words"}


def _bench():
    spec = importlib.util.spec_from_file_location("eta_replay", BENCH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["eta_replay"] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# what is said of the end
# ---------------------------------------------------------------------------


def searched(scene: Scene, lengths: list[float], *, hours: float = 10.0, generations: int = 16, gains: int | None = None,
             **plan) -> float:
    """A search in the engine's own events: the starting point for a minute, then rounds of these lengths (seconds),
    and the next one begun. The first `gains` rounds (all, unless said) beat the round before. Returns its second now."""
    plan = {"hours": hours, "rounds": generations, "generations": generations, "max_hours": hours, "search_s": hours * 3600.0,
            "round_s": 600.0, "final_check_s": 300.0, "check_seeds": 12, "workers": 1, **plan}
    s = 0.0

    def event(kind: str, **more) -> dict:
        return {"type": kind, "ts": moment(s / 60).isoformat(), **more}

    log = [event("run_started", objective="tour_length", direction="minimize", stages=[], first_generation=1,
                 generations_planned=generations, budget={"max_hours": plan["max_hours"]}),
           event("generation_started", generation=0)]
    for number, length in enumerate([60.0, *lengths]):
        if number:
            log.append(event("generation_started", generation=number, children_planned=4))
        s += length
        best = min(number, len(lengths) if gains is None else gains)
        log.append(event("generation_finished", generation=number, duration_s=length, children=4, round_best=float(best),
                         best_fitness=float(best), noise_sd=0.1))
    log.append(event("generation_started", generation=len(lengths) + 1, children_planned=4))
    write(scene.run_dir / "events.jsonl", log)
    scene.session("s1")
    scene.job(plan=plan)
    scene.beat(s / 60, generation=len(lengths) + 1)
    return s


def eta_at(scene: Scene, seconds: float, **more) -> dict:
    return scene.status(seconds / 60, **more)["eta"]


@pytest.fixture
def scene(tmp_path, monkeypatch):
    return Scene(tmp_path, monkeypatch)


def test_before_the_second_round_there_is_no_band(scene):
    for lengths in ([], [600.0]):
        now = searched(scene, lengths)
        eta = eta_at(scene, now)
        assert set(eta) == KEYS and eta["spread_s"] is None and eta["from_s"] is None and eta["to_s"] is None
        assert eta["basis"] == ("rounds" if lengths else "plan") and eta["at"] and eta["basis_words"], \
            "the starting point's round is none of them"
    eta = eta_at(scene, searched(scene, [600.0, 620.0]))
    assert eta["spread_s"] > 0 and eta["from_s"] < eta["at_s"] < eta["to_s"]


def test_the_end_counts_the_final_check(scene):
    now = searched(scene, [600.0, 600.0], generations=4)
    status = scene.status(now / 60)
    eta, line = status["eta"], status["timeline"]
    assert [s.get("round") for s in line] == [0, 1, 2, 3, 4, None]
    assert line[-2]["end_s"] == 60 + 4 * 600 and eta["at_s"] == line[-1]["end_s"] == 60 + 4 * 600 + 300
    assert eta["at"] == moment((60 + 4 * 600 + 300) / 60).isoformat(timespec="seconds")
    save_study(replace(load_study(scene.root), test=[]), scene.run_dir)
    assert eta_at(scene, now)["at_s"] == 60 + 4 * 600, "no case is held back"


def test_the_planned_rounds_on_the_timeline_are_the_ones_the_end_counts(scene):
    """4 planned; the time lets two more finish: the fourth would end after the search has to."""
    now = searched(scene, [600.0, 600.0], hours=(60 + 3.9 * 600) / 3600, generations=4)
    status = scene.status(now / 60)
    assert [s["round"] for s in status["timeline"] if "round" in s] == [0, 1, 2, 3] and status["rounds"]["planned"] == 4
    assert status["eta"]["at_s"] == status["timeline"][-1]["end_s"] == 60 + 3 * 600 + 300


def test_a_slow_last_round_keeps_another_from_starting():
    rounds = progress.planned_rounds([600.0, 900.0], length=600.0, at=0.0, limit=2000.0, count=9)
    assert rounds == [(0.0, 600.0), (600.0, 1200.0), (1200.0, 1800.0)], "900 s fit at 600 and at 0; then a round is 600 s"
    assert progress.planned_rounds([600.0, 900.0], length=600.0, at=1200.0, limit=2000.0, count=9) == []
    assert len(progress.planned_rounds([], length=600.0, at=0.0, limit=float("inf"), count=3)) == 3


def test_a_search_that_settles_may_end_sooner(scene):
    """9 planned, and the first round gained: 5 rounds in a row without a gain end it (half, not a third: the
    search has found something). Two are without one, so it ends after 3 to 6 more."""
    now = searched(scene, [600.0] * 3, generations=9, rounds=9, gains=1)
    eta = eta_at(scene, now)
    first, last = now + 3 * 600 + 300, now + 6 * 600 + 300
    assert eta["from_s"] <= first and eta["to_s"] >= last and first < eta["at_s"] < last
    by_hand = searched(scene, [600.0] * 3, generations=9, rounds=9, gains=1, adjusted=["rounds"])
    assert eta_at(scene, by_hand)["at_s"] == last, "a person set the rounds: nothing ends them early"


def test_left_and_ends_are_one_calculation(scene):
    now = searched(scene, [600.0, 640.0, 610.0])
    scene.beat(now / 60 + 0.5, generation=4)
    status = scene.status(now / 60 + 0.5)
    ends = datetime.fromisoformat(status["eta"]["at"])
    assert status["time"]["left_s"] == (ends - moment(now / 60 + 0.5)).total_seconds()
    assert status["time"]["finish_at"] == f"{ends.astimezone():%H:%M}" and status["time"]["left"] == jobs._duration(
        status["time"]["left_s"])
    assert status["eta"]["words"] == progress.day_clock(ends), "today's end has its day too"


LISTED = " The timeline shows the rounds expected by then."


def test_the_words_of_the_end_say_that_the_timeline_lists_fewer_rounds_than_planned(scene, monkeypatch):
    """Before a round has finished too; not when it lists them all, or more, nor when no round is to come."""
    fewer = {"hours": (60 + 3.9 * 600) / 3600, "generations": 4}
    for lengths in ([], [600.0], [600.0, 600.0]):
        eta = eta_at(scene, searched(scene, lengths, **fewer))
        assert eta["basis_words"].endswith(LISTED), lengths
        assert "timeline" not in eta_at(scene, searched(scene, lengths, generations=4))["basis_words"], (lengths, "all 4")
    settles = searched(scene, [600.0] * 3, generations=9, rounds=9, gains=1)
    status = scene.status(settles / 60)
    assert max(s.get("round", 0) for s in status["timeline"]) < 9 and status["eta"]["basis_words"].endswith(" ends sooner." + LISTED)
    more = searched(scene, [600.0] * 2, generations=6, rounds=3)
    assert "timeline" not in eta_at(scene, more)["basis_words"], "the engine was given 6, the plan says 3"
    now = searched(scene, [600.0, 600.0])
    monkeypatch.setattr(scheduler, "window_left_s", lambda *a, **k: 120.0)
    assert eta_at(scene, now)["basis_words"].endswith("before the search does." + LISTED)


def test_the_words_of_the_end_say_nothing_of_the_rounds_during_the_check(scene):
    live(scene)
    checking(scene)
    assert "timeline" not in scene.status(29.5)["eta"]["basis_words"]


def test_a_campaigns_window_ends_it_first(scene, monkeypatch):
    now = searched(scene, [600.0, 600.0])
    monkeypatch.setattr(scheduler, "window_left_s", lambda *a, **k: 120.0)
    status = scene.status(now / 60)
    assert status["eta"]["basis"] == "window" and status["eta"]["spread_s"] is None
    assert status["time"]["left_s"] == 120.0 and status["eta"]["at_s"] == now + 120
    line = status["timeline"]
    assert [s["round"] for s in line] == [0, 1, 2, 3], "no round after the one the window cuts, and no check in this session"
    assert (line[-1]["state"], line[-1]["end_s"]) == ("running", now + 120)
    monkeypatch.setattr(scheduler, "window_left_s", lambda *a, **k: 1500.0)
    line = scene.status(now / 60)["timeline"]
    assert [s["end_s"] for s in line[3:]] == [now + 600, now + 1200, now + 1500], "the search begins rounds until it is stopped"
    monkeypatch.setattr(scheduler, "window_left_s", lambda *a, **k: 1e6)
    status = scene.status(now / 60)
    assert status["eta"]["basis"] == "rounds" and status["timeline"][-1]["check"] is True


def test_a_window_the_search_may_still_reach_bounds_the_range(scene, monkeypatch):
    """3 to 6 more rounds, 5 counted on: a window that ends with the fifth ends the late one."""
    now = searched(scene, [600.0] * 3, generations=9, rounds=9, gains=1)
    free = eta_at(scene, now)
    monkeypatch.setattr(scheduler, "window_left_s", lambda *a, **k: 3000.0)
    bound = eta_at(scene, now)
    assert bound["basis"] == "rounds" and bound["at_s"] == free["at_s"] and bound["spread_s"] < free["spread_s"]


def test_a_final_check_launched_again_has_no_rounds_to_come(scene):
    checking(scene)
    scene.job(phase="starting", check=None, resumed_at=at(40))
    (scene.run_dir / "launch.json").write_text(json.dumps({"pid": 1, "started_at": at(40), "argv": ["-m", "x", "--check"]}),
                                               encoding="utf-8")
    status = scene.status(40)
    line = status["timeline"]
    assert status["phase"] == "starting" and status["eta"]["basis"] == "check"
    assert [s.get("round") for s in line] == [0, 1, None] and line[-1]["state"] == "planned"
    assert (line[-1]["start_s"], line[-1]["runs_planned"]) == (29 * 60, None)
    assert line[-1]["end_s"] == status["eta"]["at_s"] >= 29 * 60 + 300


def test_a_plan_without_a_rounds_length_ends_the_search_at_its_time(scene):
    plan = {key: value for key, value in PLAN.items() if key not in ("round_s", "search_s")}
    scene.job(plan={**plan, "check_seeds": 12})
    write(scene.run_dir / "events.jsonl", [{"type": "run_started", "ts": at(0), "objective": "tour_length", "stages": []},
                                           {"type": "generation_started", "ts": at(0), "generation": 0}])
    scene.session("s1")
    scene.beat(2)
    status = scene.status(2)
    check = status["timeline"][-1]
    assert (check["start_s"], check["end_s"]) == (2880, 2880 + 300) and status["eta"]["at_s"] == check["end_s"]


def test_rounds_set_by_hand_end_it_by_the_rounds(scene):
    now = searched(scene, [600.0, 600.0], hours=100.0, generations=5, adjusted=["generations"])
    assert eta_at(scene, now)["at_s"] == 60 + 5 * 600 + 300, "not by the 100 hours"


def test_a_round_set_by_hand_whose_hours_end_first_ends_by_the_hours(scene):
    now = searched(scene, [600.0, 600.0], hours=0.75, generations=50, adjusted=["generations"])
    assert eta_at(scene, now)["at_s"] <= 0.75 * 3600 + 300


def test_a_resumed_run_counts_its_active_time(scene):
    searched(scene, [600.0, 600.0], generations=9, adjusted=["generations"])
    day = 24 * 60
    late = moment(day).isoformat()
    scene.more([{"type": "run_started", "ts": late, "objective": "tour_length", "direction": "minimize", "first_generation": 3,
                 "generations_planned": 7, "budget": {"max_hours": 10.0}},
                {"type": "generation_started", "ts": late, "generation": 3}], "s2")
    scene.job(resumed_at=late)
    scene.beat(day + 1, generation=3)
    status = scene.status(day + 1)
    # 7 rounds left, one minute into the first of them; a day passed, 21 min 1 min of it run.
    assert status["time"]["left_s"] == 7 * 600 - 60 + 300
    assert status["eta"]["at"] == moment(day + 70 + 5).isoformat(timespec="seconds")
    assert status["eta"]["at_s"] == 60 + 2 * 600 + 7 * 600 + 300, "on the timeline no day passed"


def test_before_a_resumed_run_writes_again_its_end_counts_from_now(scene):
    s = searched(scene, [600.0, 600.0], generations=9, adjusted=["generations"])
    scene.job(resumed_at=moment(24 * 60).isoformat())
    scene.beat(24 * 60)
    status = scene.status(24 * 60 + 1)
    assert status["time"]["now_s"] == s and status["time"]["left_s"] == 7 * 600 + 300


def test_a_search_continued_a_moment_ago_ends_by_the_hours_it_was_given(scene):
    s = searched(scene, [600.0, 600.0], hours=0.5, generations=3)
    scene.more([{"type": "run_finished", "ts": moment(s / 60).isoformat()}])
    late = moment(24 * 60).isoformat()
    scene.job(resumed_at=late, continued_at=late, hours_added=1.0)
    scene.beat(24 * 60)
    status = scene.status(24 * 60)
    # Round 3 goes on where it was cut off; the hour pays for it and five more, and then the check comes.
    assert status["time"]["left_s"] == 6 * 600 + 300
    assert [seg["state"] for seg in status["timeline"]][-7:] == ["cut", *["planned"] * 6]


def test_a_search_that_is_over_has_the_check_to_come(scene):
    s = searched(scene, [600.0, 600.0], generations=9, adjusted=["generations"])
    path = scene.run_dir / "events.jsonl"
    write(path, [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()][:-1])
    scene.more([{"type": "run_finished", "ts": moment(s / 60).isoformat()}])
    scene.beat(s / 60)
    assert scene.status(s / 60)["time"]["left_s"] == 300.0


def test_the_end_during_the_check_counts_the_runs_left(scene):
    checking(scene)
    scene.job(plan={**PLAN, "check_seeds": 12}, check={"seeds": 3})
    scene.check(done=4)
    scene.beat(35.5, scene.final)
    status = scene.status(35.5)
    assert status["eta"]["basis"] == "check"
    assert status["time"]["left_s"] == 30.0, "one run half done and one to start, on 3 workers, at 60 s a run"
    assert status["eta"]["spread_s"] is None, "one round had finished"
    assert status["timeline"][-1]["end_s"] == status["eta"]["at_s"]
    scene.monkeypatch.setattr(scheduler, "window_left_s", lambda *a, **k: 1.0)
    assert scene.status(35.5)["eta"] == status["eta"], "no window cuts the check"


def test_an_open_answer_may_add_runs_to_the_check(scene):
    """3 runs per case of at most 12, 100 s per run and case: what the hours left pay for is the late end."""
    checking(scene)
    scene.check(done=4)
    scene.beat(35.5, scene.final)
    until = {1.0: 900.0, 0.65: 100.0, 0.5: 0.0}  # the study's hours, and what they let the check add after minute 36
    for hours, adds in until.items():
        scene.job(plan={**PLAN, "hours": hours})
        assert scene.status(35.5)["time"]["left_s"] == 30.0 + adds / 2
    scene.job(plan=PLAN, check={"seeds": 3, "limited_by": "cases"})
    assert scene.status(35.5)["time"]["left_s"] == 30.0, "more runs would not change the answer"
    scene.job(plan=PLAN, check={"seeds": 5})
    assert scene.status(35.5)["eta"]["at_s"] == scene.status(35.5)["timeline"][-1]["end_s"]


def test_homes_card_says_the_pages_end(scene):
    now = searched(scene, [600.0, 640.0, 610.0])
    scene.beat(now / 60 + 1, generation=4)
    status = scene.status(now / 60 + 1)
    study = load_study(scene.root)
    document_of = lambda folder: build_status(folder, now=moment(now / 60 + 1))  # noqa: E731
    card = jobs.state_line(scene.root, study, document_of)
    assert card["left_s"] == status["time"]["left_s"] and card["finish_at"] == status["time"]["finish_at"]
    assert f"{status['time']['left']} left" in card["line"]
    plain = jobs.state_line(scene.root, study)
    assert plain["left_s"] != card["left_s"], "a list of runs reads no status document: the hours, as before"


@pytest.mark.parametrize("begun", [False, True])
def test_homes_card_of_a_bakeoff_says_the_pages_end(scene, begun):
    """A bake-off has no search, so its folder never has an event log of its own."""
    (scene.run_dir / "events.jsonl").unlink()
    scene.job(phase="check", check={"seeds": 3}, bakeoff=[{"ref": "a", "id": "c1", "commit": "a" * 40},
                                                          {"ref": "b", "id": "c2", "commit": "b" * 40}])
    if begun:
        scene.check(done=5, candidates=("c1", "c2"), begin=0)
        scene.beat(6.5, scene.final)
    status = scene.status(6.5)
    card = jobs.state_line(scene.root, load_study(scene.root), lambda folder: build_status(folder, now=moment(6.5)))
    assert status["time"]["left_s"] and status["eta"]["basis"] == "check"
    assert card["left_s"] == status["time"]["left_s"] and card["finish_at"] == status["time"]["finish_at"]
    assert status["timeline"][-1]["end_s"] == status["eta"]["at_s"]


@pytest.mark.parametrize("phase", ["done", "stopped", "failed"])
def test_a_run_not_live_has_no_end(scene, phase):
    now = searched(scene, [600.0, 600.0])
    scene.job(phase=phase, finished_at=moment(now / 60).isoformat(), error="OSError: boom" if phase == "failed" else None)
    status = scene.status(now / 60)
    assert status["eta"] == {key: None for key in KEYS}
    assert status["time"]["left_s"] is None and status["time"]["finish_at"] is None and status["time"]["left"] == ""


def test_a_silent_or_dead_run_has_no_end(scene):
    now = searched(scene, [600.0, 600.0])
    silent = scene.status(now / 60 + 14)
    assert silent["life"]["note"] == "silent" and silent["eta"] == {key: None for key in KEYS}
    assert [silent["time"][key] for key in ("left_s", "left", "finish_at")] == [None, None, None]
    scene.alive = False
    scene.beat(now / 60)
    scene.monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: False)
    gone = scene.status(now / 60 + 14)
    assert gone["life"]["note"] == "gone" and gone["eta"] == {key: None for key in KEYS}
    assert [gone["time"][key] for key in ("left_s", "left", "finish_at")] == [None, None, None]


def test_a_dead_run_used_the_time_it_ran(scene):
    now = searched(scene, [600.0, 600.0])
    scene.alive = False
    scene.beat(now / 60)
    scene.monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: False)
    status = scene.status(now / 60 + 600)
    assert status["time"]["used_s"] == status["time"]["now_s"] == now
    assert status["ran"]["line"].endswith(status["time"]["used"])


def test_a_run_with_no_plan_has_no_end(scene):
    scene.job(plan={"rounds": 4}, started_at=None)
    for name in ("events.jsonl", "runs.jsonl"):
        (scene.run_dir / name).unlink()
    assert scene.status(1)["eta"] == {key: None for key in KEYS}


def test_a_kind_of_case_ends_with_the_hours_of_the_kinds_to_come(tmp_path, monkeypatch):
    root, run_dir = per_group_run(tmp_path, {"small": ("use", 2), "large": ("use", 2)})
    order = list(json.loads((run_dir / "job.json").read_text(encoding="utf-8"))["per_group"]["order"])
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    plans = {name: {"hours": 0.25, "rounds": 3, "max_hours": 0.2, "search_s": 720.0, "round_s": 200.0, "final_check_s": 100.0,
                    "check_seeds": 12} for name in order}
    job.update(phase="search", per_group={**job["per_group"], "current": order[0]},
               plan={"hours": 0.5, "groups": plans}, started_at=START.isoformat())
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    folder = run_dir / "groups" / order[0]
    (folder / "job.json").write_text(json.dumps({"phase": "search", "pid": 1, "started_at": START.isoformat(),
                                                 "plan": plans[order[0]]}), encoding="utf-8")
    (folder / "events.jsonl").unlink(missing_ok=True)
    (run_dir / "groups" / order[1] / "job.json").unlink()
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)
    monkeypatch.setattr(jobs, "_now", lambda: START)
    alone = 3 * 200.0 + 100.0
    status = jobs.status(root, "r1", lambda f: {}, group=order[0])
    assert status["time"]["left_s"] == alone + 0.25 * 3600 and status["eta"]["spread_s"] is None
    # Fewer rounds fit than planned: while a kind is to come the end is the whole run's, the timeline this kind's.
    (folder / "job.json").write_text(json.dumps({"phase": "search", "pid": 1, "started_at": START.isoformat(),
                                                 "plan": {**plans[order[0]], "max_hours": 0.1, "search_s": 360.0}}), encoding="utf-8")

    def words(kinds):
        (run_dir / "job.json").write_text(json.dumps({**job, "per_group": {**job["per_group"], "order": kinds}}), encoding="utf-8")
        return jobs.status(root, "r1", lambda f: {}, group=order[0])["eta"]["basis_words"]

    assert words(order[:1]).endswith(LISTED), "the last kind of case"
    assert words(order).endswith(" The planned hours of the kinds of case to come are counted.")
    done = {"phase": "done", "finished_at": START.isoformat(), "plan": plans[order[0]]}
    (folder / "job.json").write_text(json.dumps(done), encoding="utf-8")
    assert jobs.status(root, "r1", lambda f: {}, group=order[0])["eta"] == {key: None for key in KEYS}, "another runs"


def test_the_words_of_the_end_make_no_claim(scene):
    words = [eta_at(scene, searched(scene, lengths))["basis_words"] for lengths in ([], [600.0], [600.0, 640.0])]
    words.append(live(scene)["eta"]["basis_words"])
    checking(scene)
    words.append(scene.status(29.5)["eta"]["basis_words"])
    for text in words:
        assert text.endswith(".") and not any(
            word in text.lower() for word in ("better", "use it", "improve", "seed", "generation", "candidate", "instance"))
    assert "final check" in words[2] and "settles" in words[2]


# ---------------------------------------------------------------------------
# how often it is right: the made-up runs, fixed before the formula was tuned
# ---------------------------------------------------------------------------

RUNS = 60
"""Made-up runs, seeds 0 to 59."""
PLANNED = (4, 20)
"""Planned rounds."""
ROUND_S = (60.0, 900.0)
"""A round's true length on average, in seconds."""
VARIES = (0.03, 0.40)
"""The coefficient of variation of its rounds' lengths (lognormal)."""
PLAN_OFF = (0.8, 1.25)
"""The plan's round over the true one."""
GAINS = (0.1, 0.9)
"""A run's chance that a round gains: where it is small the search settles early, by the engine's own rule."""
BY_HAND = 0.2
"""The share of runs whose rounds a person set (they never settle)."""
CHECK = (0.3, 1.5)
"""The check's first read, in planned rounds; its true length varies by 5 %."""
OPEN = 0.5
"""The share of checks whose answer is open after the first read, and that are extended as the time lets them."""
TARGET = 0.80


@dataclass
class Made:
    run_dir: Path
    settled: bool


def make_run(root: Path, seed: int) -> Made:
    """One finished run of `root`, as the engine would have written it."""
    rng = random.Random(seed)

    def between(pair):
        return rng.uniform(*pair)

    def lognormal(mean, cv):
        sigma = math.sqrt(math.log(1 + cv * cv))
        return mean * math.exp(rng.gauss(-sigma * sigma / 2, sigma))

    planned, mean, cv, gain = rng.randint(*PLANNED), between(ROUND_S), between(VARIES), between(GAINS)
    round_s, by_hand = mean * between(PLAN_OFF), rng.random() < BY_HAND
    buys, start_s, seeds = planned + rng.uniform(0.0, 0.95), mean / 10, rng.randint(3, 12)
    search_s, first_s = start_s + round_s * buys, round_s * between(CHECK)
    per_seed = first_s / seeds
    rounds = rng.randint(3, planned) if by_hand and planned > 3 else planned
    generations = rounds + 2 if by_hand else math.ceil(buys) + 2
    hours = (search_s + first_s) / 0.95 / 3600.0
    plan = {"hours": hours, "rounds": rounds, "generations": generations, "max_hours": search_s / 3600.0, "search_s": search_s,
            "round_s": round_s, "final_check_s": first_s, "check_seeds": seeds, "workers": 2, "run_s": per_seed,
            "adjusted": ["rounds"] if by_hand else []}
    events, s = [], 0.0

    def event(kind, **more):
        events.append({"seq": len(events) + 1, "ts": (START + timedelta(seconds=s)).isoformat(timespec="milliseconds"),
                       "session": "s1", "pid": 1, "type": kind, **more})

    event("run_started", objective="tour_length", direction="minimize", first_generation=1, generations_planned=generations,
          stages=[{"id": "full", "kind": "command", "final": True, "instances": ["north-south-30"], "workers": 2}],
          budget={"max_hours": plan["max_hours"]}, stop={"patience": generations})
    lengths, best, settled, number = [], -100.0, False, 0
    while True:
        event("generation_started", generation=number, children_planned=4 if number else 0)
        length = lognormal(mean, cv) if number else start_s
        event("stage_started", stage="full", private=False, candidates=[f"g{number:03d}-c{number:04d}"], runs_per_candidate=1,
              workers=2)
        if s + length > search_s:
            s = search_s  # the watcher stops it in the middle of its round
            break
        s += length
        if number:
            lengths.append(length)
        event("eval_finished", candidate_id=f"g{number:03d}-c{number:04d}", stage="full", instance="north-south-30", seed=0,
              private=False, ok=True, attempt=0, duration_s=length, kpis={"tour_length": 100.0})
        event("stage_finished", stage="full")
        best += 1.0 if number and rng.random() < gain else 0.0
        event("generation_finished", generation=number, duration_s=round(length, 3), children=4 if number else 0, rejected=0,
              best_fitness=best, round_best=best, breed_s=0.0, adopted=False, noise_sd=0.1, big_steps=0)
        if number and not by_hand and converged(round_records(events), planned_rounds=rounds).converged:
            settled = True
            break
        if number >= generations or s + (max(lengths[-2:]) if lengths else round_s) > search_s:
            break
        number += 1
    event("run_finished", stop_reason="time limit")
    s += first_s * lognormal(1.0, 0.05)
    if rng.random() < OPEN:
        s += max(0, min(12 - seeds, int((hours * 3600.0 - s) // per_seed))) * per_seed * lognormal(1.0, 0.05)
    run_dir = root / "runs" / f"made-{seed:03d}"
    run_dir.mkdir(parents=True)
    (run_dir / "study.yaml").write_bytes((root / "study.yaml").read_bytes())
    write(run_dir / "events.jsonl", events)
    (run_dir / "job.json").write_text(json.dumps(
        {"phase": "done", "started_at": START.isoformat(), "plan": plan,
         "finished_at": (START + timedelta(seconds=s)).isoformat(timespec="milliseconds")}), encoding="utf-8")
    return Made(run_dir, settled)


def test_the_band_holds_the_true_end_at_80_percent_of_the_round_boundaries(tmp_path):
    bench, root = _bench(), a_study(tmp_path)
    every, unsettled, settled = [], [], 0
    for seed in range(RUNS):
        made = make_run(root, seed)
        found, skipped = bench.replay(made.run_dir, tmp_path / "scratch" / str(seed))
        assert skipped == 0
        every += found
        settled += made.settled
        unsettled += [] if made.settled else found
    print(f"{settled} of {RUNS} runs settled")
    print(bench.summary("all", every))
    print(bench.summary("did not settle", unsettled))
    assert 10 <= settled <= RUNS - 10, "some settle, some do not"
    assert len(every) > 200 and len(unsettled) > 100
    for boundaries in (every, unsettled):
        assert sum(b.held for b in boundaries) / len(boundaries) >= TARGET


def test_the_replay_of_a_run_folder_prints_its_share(tmp_path, capsys):
    bench, root = _bench(), a_study(tmp_path)
    made = [make_run(root, seed).run_dir for seed in (1, 2)]
    unfinished = make_run(root, 3).run_dir
    job = json.loads((unfinished / "job.json").read_text(encoding="utf-8"))
    (unfinished / "job.json").write_text(json.dumps({**job, "phase": "stopped"}), encoding="utf-8")
    before = [(d / "events.jsonl").read_bytes() for d in made]
    assert bench.main([str(d) for d in (*made, unfinished)]) == 0
    said = capsys.readouterr().out.splitlines()
    assert said[0].split()[:3] == ["run", "rounds", "held"] and said[3].endswith("left out: it did not finish")
    assert said[1].startswith(f"{root.name}/made-001") and said[-1].startswith("all ")
    assert [(d / "events.jsonl").read_bytes() for d in made] == before, "the recorded run is only read"


def test_the_replay_says_which_round_ends_had_no_range(tmp_path, capsys, monkeypatch):
    bench, root = _bench(), a_study(tmp_path)
    made, said = make_run(root, 1).run_dir, progress.end_of
    ends = iter([{**dict.fromkeys(KEYS)}])
    monkeypatch.setattr(progress, "end_of", lambda *a, **k: next(ends, None) or said(*a, **k))
    every = bench.replay(made, tmp_path / "once")
    ends = iter([{**dict.fromkeys(KEYS)}])
    assert every[1] == 1 and bench.main([str(made)]) == 0
    line = capsys.readouterr().out.splitlines()[1]
    assert line.endswith("(1 round end without an end or a range, left out)") and int(line.split()[1]) == len(every[0])
