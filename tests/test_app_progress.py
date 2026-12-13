"""`evolvekit/app/progress.py`: what the status route says is happening now, what was kept and how it ran."""

from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from evolvekit.app import combinations, jobs, progress, tries
from evolvekit.app.verdict import PER_GROUP_RULE, build_verdict
from evolvekit.confirm import RULE_WORDS
from evolvekit.harness.study import load_study, save_study
from evolvekit.status import build_status
from test_app_combinations import (
    A, B, RUN, a_run, a_study, add, at, bred, cid_of, row, run_of, stage_started, start_events, write,
)
from test_per_group import per_group_run

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
DEAD = 2 ** 22 + 7
PLAN = {"hours": 1.0, "rounds": 4, "max_hours": 0.8, "search_s": 2880.0, "round_s": 600.0, "final_check_s": 300.0,
        "check_seeds": 3, "workers": 2}
KEYS = {"stage", "life", "eta", "in_flight", "runs", "timeline", "kept", "ran"}


def moment(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


def clock_of(minutes: float) -> str:
    return moment(minutes).astimezone().strftime("%H:%M")


class Scene:
    """A run of `a_study` as it is at `now` (minutes after its first event), read through the real status document."""

    def __init__(self, tmp_path: Path, monkeypatch, *, phase: str = "search", alive: bool = True) -> None:
        self.root, self.monkeypatch = a_study(tmp_path), monkeypatch
        self.run_dir = a_run(self.root, phase="search", monkeypatch=monkeypatch)
        self.final = self.run_dir / "confirm" / "final"
        self.job(phase=phase, plan=PLAN, started_at=at(0))
        monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: alive)
        self.alive = alive
        self.session("s1")

    def job(self, **fields) -> None:
        path = self.run_dir / "job.json"
        state = {**json.loads(path.read_text(encoding="utf-8")), **fields}
        path.write_text(json.dumps({k: v for k, v in state.items() if v is not None}), encoding="utf-8")

    def session(self, name: str, folder: Path | None = None, pid: int = 1) -> None:
        """Every event without a session gets `name`, its process and a sequence number and, on a finished run, 60 s."""
        path = (folder or self.run_dir) / "events.jsonl"
        events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        for seq, event in enumerate(events):
            event.setdefault("session", name), event.setdefault("pid", pid)
            event["seq"] = seq
            if event["type"] == "eval_finished":
                event.setdefault("duration_s", 60.0)
        write(path, events)

    def more(self, events, session: str = "s1") -> None:
        add(self.run_dir / "events.jsonl", list(events))
        self.session(session)

    def round_2(self) -> None:
        """Round 2 from minute 22: four combinations on the quick look, 3 of 8 runs done, 2 in flight."""
        ids = [cid_of(n, 2) for n in (15, 16, 17, 18)]
        log = [{"type": "generation_started", "ts": at(22), "generation": 2, "children_planned": 4}]
        log += [bred(n, 2) for n in (15, 16, 17, 18)]
        log.append({**stage_started("screen", ids, 22), "runs_per_candidate": 2, "workers": 2})
        for k, (number, case) in enumerate([(15, A), (15, B), (16, A)]):
            log += run_of(cid_of(number, 2), "screen", case, 99, 24 + k)
        log += [{**run_of(cid_of(16, 2), "screen", B, 0, 27)[0], "timeout_s": 300.0},
                {**run_of(cid_of(17, 2), "screen", A, 0, 28)[0], "timeout_s": 300.0}]
        self.more(log)

    def beat(self, minutes: float, folder: Path | None = None, pid: int | None = None, **state) -> None:
        folder = folder or self.run_dir
        owner = pid or (os.getpid() if self.alive else DEAD)
        (folder / ".lock").write_text(json.dumps({"pid": owner}), encoding="utf-8")
        (folder / "heartbeat.json").write_text(json.dumps(
            {"ts": moment(minutes).isoformat(), "pid": owner, "interval_s": 5.0, "phase": "evaluating", **state}), encoding="utf-8")

    def check(self, *, done: int = 4, candidates=(cid_of(3),), session: str = "c1", begin: float = 30.0, cached: int = 0,
              pid: int = 1, ends: str | None = None) -> None:
        """The final check from minute `begin`: one held-back case, 3 runs each, `done` finished one a minute; a
        session that `ends` says so a minute after its last run."""
        self.final.mkdir(parents=True, exist_ok=True)
        units = [(who, run) for run in (1001, 1002, 1003) for who in ("baseline", *candidates)]
        log = [{"type": "run_started", "ts": at(begin), "kind": "confirm", "objective": "tour_length", "direction": "minimize",
                "stages": [{"id": "full", "final": True, "instances": ["county-50"], "workers": 3}]},
               {**stage_started("full", ["baseline", *candidates], begin), "runs_per_candidate": 3, "workers": 3}]
        for k, (who, run) in enumerate(units[:done]):
            started, ended = run_of(who, "full", "county-50", 90, begin + 1 + k, seed=run)
            log += [started, {**ended, "cached": True} if k < cached else ended]
        if done < len(units):
            who, run = units[done]
            log.append(run_of(who, "full", "county-50", 0, begin + 2 + done, seed=run)[0])
        if ends:
            log.append({"type": ends, "ts": at(begin + 1 + done)})
        add(self.final / "events.jsonl", log)
        self.session(session, self.final, pid)

    def status(self, now: float, **more) -> dict:
        self.monkeypatch.setattr(jobs, "_now", lambda: moment(now))
        return jobs.status(self.root, RUN, lambda folder: build_status(folder, now=moment(now)), **more)


@pytest.fixture
def scene(tmp_path, monkeypatch):
    return Scene(tmp_path, monkeypatch)


def live(scene: Scene) -> dict:
    scene.round_2()
    scene.beat(27.5, generation=2)
    return scene.status(27.5)


def strings(value, path: str = ""):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(item, f"{path}.{key}")
    elif isinstance(value, list):
        for item in value:
            yield from strings(item, path)


# ---------------------------------------------------------------------------
# while it searches
# ---------------------------------------------------------------------------


def test_the_round_in_progress_is_said_while_searching(scene):
    assert live(scene)["rounds"] == {"done": 1, "planned": 4, "current": 2}
    scene.job(phase="done", finished_at=at(60))
    assert scene.status(61)["rounds"]["current"] is None


def test_the_stage_says_its_runs_its_combinations_and_its_cases(scene):
    status = live(scene)
    assert status["stage"] == {"kind": "round", "runs_done": 3, "runs_planned": 8, "combinations": 4, "cases": 2,
                               "typical_run_s": 60.0, "workers": 2}
    assert status["now"] == "Round 2: 4 combinations on 2 cases, 3 of 8 runs done.", "one function says the cases"


def test_in_flight_lists_the_runs_going_the_longest_first(scene):
    assert live(scene)["in_flight"] == [
        {"combination": cid_of(16, 2), "n": 16, "case": B, "running_s": 90.0, "timeout_s": 300.0},
        {"combination": cid_of(17, 2), "n": 17, "case": A, "running_s": 30.0, "timeout_s": 300.0}]


def test_in_flight_is_in_the_order_of_how_long_they_run_however_they_are_listed(scene, monkeypatch):
    def listed_backwards(folder):
        document = build_status(folder, now=moment(27.5))
        document["health"]["in_flight"].sort(key=lambda run: run["running_s"])
        return document

    scene.round_2()
    scene.beat(27.5, generation=2)
    monkeypatch.setattr(jobs, "_now", lambda: moment(27.5))
    assert [r["n"] for r in jobs.status(scene.root, RUN, listed_backwards)["in_flight"]] == [16, 17]


def test_the_runs_count_what_finished_and_the_reasons_add_up_to_what_failed(scene):
    runs = live(scene)["runs"]
    said = build_status(scene.run_dir, now=moment(27.5))["health"]["evaluations"]
    assert (runs["total"], runs["finished"], runs["failed"]) == (said["total"], said["done"], said["failed"])
    assert runs["total"] == runs["finished"] + runs["failed"] and runs["failed"] == 5
    assert sum(r["runs"] for r in runs["reasons"]) == said["failed"]
    assert {r["kind"] for r in runs["reasons"]} >= {"time", "error", "rule", "retried", "twin"}


def test_what_is_kept_counts_the_finished_rounds_and_the_rows_with_a_result(scene):
    status = live(scene)
    table = combinations.core(scene.root, scene.run_dir, jobs.phase(scene.run_dir))["counts"]
    assert status["kept"] == {"rounds": 1, "combinations": table["full"] + table["quick"]}


def test_life_says_how_long_ago_a_run_was_done(scene):
    life = live(scene)["life"]
    assert life["note"] == "ok" and life["state"] == "running" and life["words"] == "last run done 2 min ago"
    assert life["quiet_s"] == 90.0 and life["typical_run_s"] == 60.0 and life["heartbeat_interval_s"] == 5.0
    assert life["last_event_at"] == at(27) and life["longest"] == {"running_s": 90.0, "timeout_s": 300.0}
    assert life["over_limit_s"] is None and life["silent_s"] is None and life["ended"] is None
    assert life["last_s"] == 27.5 * 60


def test_before_the_first_run_of_a_session_the_life_line_is_empty(scene):
    write(scene.run_dir / "events.jsonl", start_events()[:3])
    (scene.run_dir / "runs.jsonl").unlink()
    scene.session("s1")
    scene.beat(0.5, generation=0)
    status = scene.status(0.5)
    assert status["life"]["words"] == "" and status["life"]["note"] == "ok"
    assert [s["round"] for s in status["timeline"] if "round" in s][0] == 0 and status["timeline"][0]["state"] == "running"
    assert status["rounds"] == {"done": 0, "planned": 4, "current": 0} and status["kept"] == {"rounds": 0, "combinations": 0}
    assert status["best"]["found"] is None and status["best"]["steps"] == []


def test_a_quiet_run_says_for_how_long(scene):
    scene.round_2()
    scene.beat(32, generation=2)
    life = scene.status(32)["life"]
    assert life["note"] == "quiet" and life["words"] == "quiet for 6 min"


def test_a_silent_run_says_when_it_last_reported_and_where_that_is(scene):
    scene.round_2()
    scene.beat(28, generation=2)
    status = scene.status(42)
    life = status["life"]
    assert life["note"] == "silent" and life["words"] == f"last report {clock_of(28)}"
    assert life["silent_s"] == 14 * 60 and life["last_s"] == 28 * 60 and life["ended"] is None and life["why"] is None
    assert status["time"]["now_s"] == 42 * 60, "now goes on, the report does not"
    assert status["rounds"]["current"] == 2 and [s["state"] for s in status["timeline"]][:3] == ["done", "done", "running"]


def test_a_run_far_past_its_limit_last_reported_with_its_last_event(scene):
    scene.round_2()
    scene.beat(35.9, generation=2)  # 4 min past its 5 min limit; the process itself still beats
    life = scene.status(36)["life"]
    assert life["note"] == "silent" and life["over_limit_s"] == 300.0 and life["over_limit_of_s"] == 300.0
    assert life["words"] == f"last report {clock_of(27)}" and life["silent_s"] == 9 * 60


def test_a_clock_of_another_day_carries_its_weekday():
    monday = datetime(2026, 1, 5, 2, 56).astimezone()
    assert progress.clock(monday, monday + timedelta(hours=1)) == "02:56"
    assert progress.clock(monday, monday + timedelta(days=1)) == "Mon 02:56"
    assert progress.day_clock(monday) == "Mon 02:56", "English, whatever the machine's language"


# ---------------------------------------------------------------------------
# the timeline
# ---------------------------------------------------------------------------


def test_the_timeline_has_a_segment_per_round_then_the_check(scene):
    status = live(scene)
    line = status["timeline"]
    assert [s.get("round") for s in line] == [0, 1, 2, 3, None] and line[-1]["check"] is True
    assert [s["state"] for s in line] == ["done", "done", "running", "planned", "planned"]
    assert (line[0]["start_s"], line[0]["end_s"]) == (0, 480) and (line[1]["start_s"], line[1]["end_s"]) == (600, 1260)
    assert (line[2]["runs_done"], line[2]["runs_planned"]) == (3, 8), "the stage's"
    assert line[1]["runs_done"] == line[1]["runs_planned"] > 0
    assert all(s["runs_done"] is None and s["runs_planned"] is None for s in line[3:])
    assert line[2]["start_s"] == 1320 and line[2]["end_s"] == 1320 + 660, "as long as the rounds before"
    assert line[3]["start_s"] == 1980 and line[3]["end_s"] == 2640
    assert line[4]["start_s"] == 2640, "of the 4 planned rounds one more would not end in the search's 2880 s"
    # The hours end at 3600 s: after the check's 300 s they pay for 6 runs per case more, at 100 s. Half of that.
    assert line[4]["end_s"] == 2640 + 300 + 600 / 2 == status["eta"]["at_s"]
    assert status["time"]["now_s"] == 27.5 * 60


def test_before_a_round_has_finished_the_plan_says_how_long_one_is(scene):
    write(scene.run_dir / "events.jsonl", start_events() + [
        {"type": "stage_finished", "ts": at(8), "stage": "full"}, {"type": "generation_started", "ts": at(8), "generation": 1}])
    scene.session("s1")
    scene.beat(9, generation=1)
    line = scene.status(9)["timeline"]
    assert (line[1]["state"], line[1]["start_s"], line[1]["end_s"]) == ("running", 480, 1080)
    assert line[1]["runs_done"] is None and line[1]["runs_planned"] is None, "no stage is open"
    assert line[2]["end_s"] - line[2]["start_s"] == 600
    scene.job(plan={**PLAN, "round_s": None, "search_s": 2400.0})  # a run from before the plan said it
    assert (lambda s: s["end_s"] - s["start_s"])(scene.status(9)["timeline"][2]) == 600
    scene.job(plan={"rounds": 4})
    assert [s["state"] for s in scene.status(9)["timeline"] if "round" in s] == ["done", "running"], "nothing to guess from"


def test_a_segment_for_the_check_needs_a_case_held_back(scene):
    study = load_study(scene.root)
    save_study(replace(study, test=[], training=study.training), scene.run_dir)
    assert not [s for s in live(scene)["timeline"] if "check" in s]


def trading(scene: Scene, pick: str) -> None:
    """The scene's run trades two measures; `pick` says who picks its first point."""
    from evolvekit.harness.study import GoalMeasure

    study = load_study(scene.root)
    save_study(replace(study, measures=[GoalMeasure("tour_length", "lower"), GoalMeasure("longest_leg", "lower")],
                       pick=pick), scene.run_dir)


@pytest.mark.parametrize("pick", ["", "wait"])
def test_a_trade_off_that_waits_for_a_pick_plans_no_final_check_while_it_searches(scene, pick):
    """A study that trades measures ends after its search: its check is of a point someone picks later. Its timeline
    plans no check, its end is the search's, and nothing says a final check is counted."""
    trading(scene, pick)
    status = live(scene)
    line = status["timeline"]
    assert not [s for s in line if s.get("check")]
    assert status["eta"]["at_s"] == line[-1]["end_s"] == 2640, "the end of the search: no check, no runs it may add"
    assert "final check" not in status["eta"]["basis_words"]


@pytest.mark.parametrize("pick", ["bend", "levels"])
def test_a_trade_off_whose_search_picks_its_first_point_plans_that_check_as_its_final_check(scene, monkeypatch, pick):
    """`pick: bend` and `pick: levels` check the search's own first pick in its job (`execute._first_pick`): that check is
    planned as a one-measure study's final check is; not of a run that has a pick already, which picks nothing itself."""
    trading(scene, pick)
    status = live(scene)
    assert status["timeline"][-1]["check"] is True and status["timeline"][-1]["state"] == "planned"
    assert status["eta"]["at_s"] == 2640 + 300 + 600 / 2 and "final check" in status["eta"]["basis_words"]
    monkeypatch.setattr(progress, "picks_of_study", lambda root: [{"run": RUN, "n": 1}])  # the study's ledger
    status = scene.status(27.5)
    assert not [s for s in status["timeline"] if s.get("check")] and status["eta"]["at_s"] == 2640


@pytest.mark.parametrize("pick, planned", [("bend", True), ("levels", True), ("wait", False), ("", False)])
def test_a_starting_trade_off_s_timeline_plans_the_check_its_strip_says(scene, pick, planned):
    """Task 4 of plan v2-1d: the Study strip's starting line ("Then the search, 4 rounds, and the final check") reads the
    timeline's planned check. A starting run whose search picks its first point itself has it before it wrote anything;
    one that waits for a pick has none."""
    trading(scene, pick)
    for name in ("events.jsonl", "runs.jsonl"):
        (scene.run_dir / name).unlink()
    scene.job(phase="starting")
    checks = [s for s in scene.status(1)["timeline"] if s.get("check")]
    assert [s["state"] for s in checks] == (["planned"] if planned else [])


def test_a_resumed_runs_timeline_is_in_active_seconds(scene):
    """Continued a day later: no second between the sessions counts."""
    scene.round_2()
    day = 24 * 60

    def late(minutes):
        return moment(day + minutes).isoformat()

    again = [{"type": "run_started", "ts": late(0), "objective": "tour_length", "direction": "minimize"},
             {"type": "generation_started", "ts": late(1), "generation": 2},
             {**stage_started("screen", [cid_of(15, 2)], 0), "ts": late(1), "runs_per_candidate": 2, "workers": 2}]
    add(scene.run_dir / "events.jsonl", again)
    scene.session("s2")
    scene.job(resumed_at=late(0))
    scene.beat(day + 1.5, generation=2)
    status = scene.status(day + 1.5)
    line = {s.get("round"): s for s in status["timeline"]}
    assert status["time"]["now_s"] == 28.5 * 60
    assert line[2]["start_s"] == 1320 and line[2]["state"] == "running" and line[2]["end_s"] == 1320 + 660
    assert status["life"]["last_s"] == 28.5 * 60 and status["best"]["found"]["elapsed_s"] < 27 * 60
    assert status["life"]["words"] == "", "no run of this session is done yet"
    assert status["time"]["used_s"] == pytest.approx(28 * 60)
    assert status["time"]["started_at"] == at(0) and status["time"]["ended_at"] is None


def test_a_run_resumed_a_moment_ago_is_not_gone(scene):
    """The status document is still the dead session's until the new one writes its first event."""
    scene.round_2()
    scene.beat(28, pid=DEAD)
    scene.job(resumed_at=at(60))
    status = scene.status(60.1)
    assert status["life"]["note"] == "ok" and status["life"]["words"] == ""
    assert status["stage"] is None and status["in_flight"] == [] and status["rounds"]["current"] is None


def test_a_resumed_run_does_not_count_the_time_between_before_its_first_event(scene):
    """The new process holds the lock while the events are still the dead session's: that session is not a day longer."""
    scene.round_2()
    day = 24 * 60
    scene.job(resumed_at=moment(day).isoformat())
    scene.beat(day + 0.05)  # this process's own pid in the lock
    status = scene.status(day + 0.1)
    assert status["time"]["now_s"] == status["life"]["last_s"] == status["time"]["used_s"] == 27 * 60
    assert status["life"]["note"] == "ok" and status["life"]["quiet_s"] is None and status["life"]["longest"] is None
    line = status["timeline"]
    assert [s["state"] for s in line] == ["done", "done", "cut", "planned", "planned"]
    assert (line[2]["end_s"], line[3]["start_s"]) == (27 * 60, 1320 + 660) and line[-1]["start_s"] <= 2880
    assert status["best"]["found"]["words"] == "found in round 1, the last one finished"


# ---------------------------------------------------------------------------
# the best so far
# ---------------------------------------------------------------------------


def test_the_best_says_the_round_it_was_found_in(scene):
    best = live(scene)["best"]
    assert best["steps"] == [{"s": 480, "pct": 0.0}, {"s": 1260, "pct": best["pct"]}]
    assert best["found"] == {"elapsed_s": 1260, "round": 1, "rounds_since": 0, "words": "found in round 1, the last one finished"}


def test_the_best_of_a_run_that_is_over_was_found_in_a_round_and_no_more(scene):
    """Only while the run goes does it say whether the best is still getting better."""
    scene.round_2()
    scene.more([{"type": "run_interrupted", "ts": at(28)}])
    scene.job(phase="stopped", finished_at=at(28), search={"stop_reason": "stopped on request", "generations": 1})
    found = scene.status(60)["best"]["found"]
    assert (found["rounds_since"], found["words"]) == (0, "found in round 1")


def test_rounds_without_a_better_one_are_said_as_flat(scene):
    scene.more([{"type": "generation_started", "ts": at(22), "generation": 2}, bred(15, 2)]
               + run_of(cid_of(15, 2), "screen", A, 101, 24) + [{"type": "generation_finished", "ts": at(30), "generation": 2}])
    add(scene.run_dir / "runs.jsonl", [row(15, (101, 202), round_=2, reached=("static", "screen"))])
    scene.beat(93, generation=2)
    found = scene.status(93)["best"]["found"]
    assert found == {"elapsed_s": 1260, "round": 1, "rounds_since": 1, "words": "flat since round 1 (1 h 12 min)"}
    assert [s["s"] for s in scene.status(93)["best"]["steps"]] == [480, 1260, 1800]


def test_before_the_first_round_there_is_no_flat_line(scene):
    write(scene.run_dir / "events.jsonl", start_events())
    write(scene.run_dir / "runs.jsonl", [row(1, (100, 200, 300), round_=0, operator="human-seed", parent_id=None)])
    scene.session("s1")
    scene.beat(9, generation=0)
    best = scene.status(9)["best"]
    assert best["found"] is None and best["steps"] == [{"s": 480, "pct": 0.0}]


# ---------------------------------------------------------------------------
# the final check
# ---------------------------------------------------------------------------


def checking(scene: Scene) -> None:
    scene.more([{"type": "run_finished", "ts": at(29)}])
    scene.job(phase="check", check={"seeds": 3})


def test_the_final_check_says_its_own_progress(scene):
    checking(scene)
    scene.check(done=4)
    scene.beat(35.5, scene.final)
    status = scene.status(35.5)
    assert status["stage"] == {"kind": "check", "runs_done": 4, "runs_planned": 6, "combinations": 1, "cases": 1,
                               "typical_run_s": 60.0, "workers": 3}
    assert status["in_flight"] == [{"combination": None, "n": None, "case": "county-50", "running_s": 30.0, "timeout_s": 33.0}]
    assert status["life"]["state"] == "running" and status["life"]["note"] == "ok" and status["life"]["last_event_at"] == at(35)
    assert status["life"]["words"] == "last run done 2 min ago"
    assert status["rounds"]["current"] is None
    check = status["timeline"][-1]
    assert check == {"check": True, "start_s": 29 * 60, "end_s": 29 * 60 + 330 + 30 + 900 / 2, "state": "running",
                     "runs_done": 4, "runs_planned": 6}, "now, what its runs still need, and half of what it may add"
    assert status["time"]["now_s"] == 29 * 60 + 5.5 * 60, "active seconds: the check's after the search's"
    assert [s["state"] for s in status["timeline"]] == ["done", "done", "running"], "no round is planned any more"
    assert status["best"]["found"]["words"] == "found in round 1, the last one finished"


def test_a_run_of_the_check_read_again_counts_once(scene):
    checking(scene)
    scene.check(done=6)
    scene.check(done=2, session="c2", begin=40, cached=2)
    scene.beat(43, scene.final)
    stage = scene.status(43)["stage"]
    assert (stage["runs_done"], stage["runs_planned"]) == (2, 6), "since the check's last stage began"
    job = jobs.phase(scene.run_dir)
    study = load_study(scene.run_dir)
    assert jobs._check_progress(scene.run_dir, job, PLAN, study) == {"done": 2, "planned": 6}
    add(scene.final / "events.jsonl", run_of("baseline", "full", "county-50", 90, 43, seed=1001, attempt=1))
    assert jobs._check_progress(scene.run_dir, job, PLAN, study)["done"] == 2, "a second try is the same run"


def test_a_check_resumed_goes_on_from_what_it_had(scene):
    checking(scene)
    scene.check(done=4, ends="run_interrupted")  # 30 to 35
    scene.job(resumed_at=at(95))
    scene.beat(95.1, scene.final)
    status = scene.status(95.2)
    assert status["time"]["now_s"] == status["life"]["last_s"] == 29 * 60 + 5 * 60, "not an hour more"
    assert (status["stage"]["runs_done"], status["timeline"][-1]["runs_done"]) == (0, 0) and status["in_flight"] == []
    assert status["timeline"][-1]["end_s"] == 34 * 60 + 300, "now, and the plan's time for the runs left"
    scene.check(done=4, session="c2", begin=96, cached=4, pid=2)
    scene.beat(101.5, scene.final)
    status = scene.status(101.5)
    assert status["time"]["now_s"] == (29 + 5 + 5.5) * 60 and status["timeline"][-1]["runs_done"] == 4
    assert status["timeline"][-1]["end_s"] > status["time"]["now_s"]


@pytest.mark.parametrize("more_search", [False, True])
def test_a_second_check_counts_its_own_seconds(scene, more_search):
    """Checked again, or continued and then checked: the first check's seconds are not the second's."""
    checking(scene)
    scene.check(done=6, ends="run_finished")  # 30 to 37, an answer
    first = scene.status(38)
    assert first["time"]["now_s"] == (29 + 7) * 60
    searched = 29.0
    scene.job(resumed_at=at(60))
    if more_search:
        scene.more([{"type": "run_started", "ts": at(60), "objective": "tour_length", "direction": "minimize"},
                    {"type": "run_finished", "ts": at(65)}], "s2")
        searched = 29.0 + 5
    scene.beat(66, scene.final)
    status = scene.status(66.1)  # the new process is in its check, and has written nothing of it yet
    assert status["time"]["now_s"] == searched * 60 and status["stage"]["runs_done"] == 0
    check = status["timeline"][-1]
    assert (check["start_s"], check["end_s"], check["runs_done"]) == (searched * 60, searched * 60 + 300, 0)
    add(scene.final / "events.jsonl", [{"type": "run_started", "ts": at(67), "stages": [{"workers": 3}]}])
    scene.session("c2", scene.final, 2)
    assert scene.status(67.1)["stage"]["runs_done"] == 0, "its runs are not taken again before its stage begins"
    scene.check(done=2, session="c3", begin=67.5, pid=2)
    scene.beat(70, scene.final)
    status = scene.status(70)
    assert status["time"]["now_s"] < (searched + 4) * 60
    check = status["timeline"][-1]
    assert check["state"] == "running" and check["end_s"] > status["time"]["now_s"] >= check["start_s"] == searched * 60
    assert check["runs_done"] == 2


def test_a_second_read_of_the_same_check_goes_on_in_its_segment(scene):
    checking(scene)
    scene.check(done=6, ends="run_finished")  # 30 to 37
    scene.job(check={"seeds": 6})
    scene.check(done=2, session="c2", begin=37, cached=2)
    scene.beat(40, scene.final)
    assert scene.status(40)["time"]["now_s"] == (29 + 7 + 3) * 60, "one process, one check, read twice"


def picked(scene: Scene, n: int, begin: float, **check) -> None:
    """The check of the run's pick `n` from minute `begin`, in its own folder (`confirm/pick-<n>/`)."""
    scene.final = scene.run_dir / "confirm" / f"pick-{n}"
    scene.job(check={"seeds": 3, "label": f"pick-{n}", "pick": n})
    scene.check(begin=begin, session=f"p{n}", pid=n, **check)


def test_the_checks_of_two_picks_are_all_on_the_strip_and_the_timeline(scene):
    """A run that trades measures takes its search and the checks of all its picks (decision 16, as the report's
    `verdict.traded_elapsed`): the second pick's check does not take the first one's seconds away (issue 109)."""
    trading(scene, "wait")
    scene.more([{"type": "run_finished", "ts": at(29)}])
    picked(scene, 1, 30, done=6, ends="run_finished")  # 30 to 37
    scene.job(phase="done", finished_at=at(37), search={"generations": 1})
    one = scene.status(38)
    assert one["time"]["now_s"] == one["timeline"][-1]["end_s"] == (29 + 7) * 60
    scene.job(phase="check")
    picked(scene, 2, 50, done=4)  # from 50, at work
    scene.beat(55.5, scene.final)
    going = scene.status(55.5)
    assert going["time"]["now_s"] == (29 + 7 + 5.5) * 60, "the first pick's check stays counted while the second runs"
    check = going["timeline"][-1]
    assert check["state"] == "running" and check["start_s"] == 29 * 60 and check["end_s"] > going["time"]["now_s"]
    assert (check["runs_done"], check["runs_planned"]) == (4, 6), "the runs are those of the check at work"
    add(scene.final / "events.jsonl", [*run_of("baseline", "full", "county-50", 90, 56, seed=1003),
                                       *run_of(cid_of(3), "full", "county-50", 90, 57, seed=1003),
                                       {"type": "run_finished", "ts": at(58)}])
    scene.session("p2", scene.final, 2)
    scene.job(phase="done", finished_at=at(58))
    both = scene.status(60)
    assert both["time"]["now_s"] == (29 + 7 + 8) * 60, "the search, then both checks"
    assert both["timeline"][-1]["end_s"] == both["ran"]["used_s"] == both["time"]["now_s"]
    assert both["timeline"][-1]["state"] == "done" and both["ran"]["used"] == "44 min"


def test_a_check_a_person_stops_is_not_gone_before_its_job_says_so(scene):
    """The check says that it was interrupted, then puts its trees back; the job still says `check`."""
    checking(scene)
    scene.check(done=2, ends="run_interrupted")
    (scene.run_dir / "stop-request").write_text("stop\n", encoding="utf-8")
    assert scene.status(34)["life"]["note"] == "ok"
    (scene.run_dir / "stop-request").unlink()
    assert scene.status(34)["life"]["note"] == "gone", "and no person asked"
    scene.job(phase="stopped", final={"stopped": True}, finished_at=at(34))
    status = scene.status(60)
    assert status["life"]["note"] == "ok" and status["life"]["state"] == "interrupted"
    assert status["timeline"][-1]["state"] == "cut"


def test_the_checks_log_is_read_once_per_poll(scene, monkeypatch):
    checking(scene)
    scene.check(done=4)
    scene.beat(35.5, scene.final)
    scene.status(35.5)  # the digest reads the check's own summary apart: kept on its own stamp
    document = {folder: build_status(folder, now=moment(35.5)) for folder in (scene.run_dir, scene.final)}
    reads, opened = [], Path.open
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: (reads.append(self), opened(self, *a, **k))[1])
    scene.monkeypatch.setattr(jobs, "_now", lambda: moment(35.5))
    tries._readings.clear()
    jobs.status(scene.root, RUN, lambda folder: document[folder])
    assert reads.count(scene.final / "events.jsonl") == 1


def test_a_check_not_yet_begun_has_no_sign_of_trouble(scene):
    checking(scene)
    status = scene.status(29.5)
    assert status["life"]["note"] == "ok" and status["life"]["words"] == "" and status["in_flight"] == []
    assert status["stage"]["runs_done"] == 0 and status["stage"]["typical_run_s"] is None
    assert status["timeline"][-1]["state"] == "running" and status["timeline"][-1]["start_s"] == 29 * 60


def test_a_check_that_died_is_gone_and_cut(scene):
    checking(scene)
    scene.check(done=2)
    scene.alive = False
    scene.beat(34, scene.final)
    scene.monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: False)
    status = scene.status(120)
    assert status["life"]["note"] == "gone" and status["life"]["ended"] == progress.day_clock(moment(34))
    assert status["timeline"][-1]["state"] == "cut" and status["timeline"][-1]["end_s"] == status["time"]["now_s"]
    assert status["kept"]["rounds"] == 1 and status["stage"] is None


def test_a_bakeoff_has_its_check_and_nothing_else(scene):
    (scene.run_dir / "events.jsonl").unlink()
    scene.job(phase="check", check={"seeds": 3}, bakeoff=[{"ref": "a", "id": "c1", "commit": "a" * 40},
                                                          {"ref": "b", "id": "c2", "commit": "b" * 40}])
    scene.check(done=5, candidates=("c1", "c2"), begin=0)
    scene.beat(6.5, scene.final)
    status = scene.status(6.5)
    assert status["stage"]["kind"] == "check" and status["stage"]["combinations"] == 2 and status["stage"]["runs_planned"] == 9
    assert [s["state"] for s in status["timeline"]] == ["running"] and status["timeline"][0]["start_s"] == 0
    assert status["in_flight"][0]["combination"] == "c2" and status["life"]["note"] == "ok"
    assert status["best"]["found"] is None and status["best"]["steps"] == [] and status["kept"] is None and status["ran"] is None


# ---------------------------------------------------------------------------
# how a run ends
# ---------------------------------------------------------------------------


def test_a_dead_process_is_gone_and_keeps_its_rounds(scene):
    scene.round_2()
    scene.alive = False
    scene.beat(28)
    scene.monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: False)
    status = scene.status(60)
    life = status["life"]
    assert status["phase"] == "failed" and life["note"] == "gone" and life["state"] == "crashed"
    assert life["words"] == f"last report {clock_of(28)}" and life["ended"] == progress.day_clock(moment(28))
    assert life["why"] == "The run's process ended without finishing: it was ended from outside, or the computer restarted."
    assert status["error"].startswith("the run's process ended without finishing: it was ended from outside, or the computer "
                                      "restarted. The last thing it wrote: "), "the long text stays as it was"
    shown = combinations.core(scene.root, scene.run_dir, jobs.phase(scene.run_dir))["rows"]
    assert [r["n"] for r in shown if r["state"] in ("full", "quick")] == [2, 3, 5, 10, 15, 16]
    assert status["kept"] == {"rounds": 1, "combinations": 4}, "15 and 16 were cut off: no row keeps them"
    cut = status["timeline"][2]
    assert (cut["round"], cut["state"], cut["end_s"]) == (2, "cut", 27 * 60) and cut["runs_done"] == 3
    assert status["time"]["now_s"] == 27 * 60 == life["last_s"] and status["stage"] is None and status["in_flight"] == []
    assert status["timeline"][-1]["check"] is True
    for before, after in zip(status["timeline"][2:], status["timeline"][3:]):
        assert after["start_s"] == before["end_s"], "what would run on begins where the cut round ended"
    assert [s["state"] for s in status["timeline"][3:]] == ["planned"] * 2, "what a continuation would run"
    assert status["time"]["ended_at"] == moment(28).isoformat(), "the last it said, not the job's last write"
    scene.job(check={"seeds": 3})  # a search resumed after its check: `job.json` keeps that key until a round is done
    assert [s["state"] for s in scene.status(60)["timeline"]] == [s["state"] for s in status["timeline"]]


def test_a_run_a_person_stopped_is_not_gone(scene):
    scene.round_2()
    scene.more([{"type": "run_interrupted", "ts": at(28)}])
    scene.job(phase="stopped", finished_at=at(28), search={"stop_reason": "stopped on request", "generations": 1})
    status = scene.status(60)
    assert status["life"]["state"] == "interrupted" and status["life"]["note"] == "ok"
    assert [s["state"] for s in status["timeline"] if "round" in s] == ["done", "done", "cut"]
    assert status["sentence"] == "Stopped on request."
    cut, check = status["timeline"][-2:]
    assert check == {"check": True, "start_s": cut["end_s"], "end_s": cut["end_s"] + 300, "state": "planned",
                     "runs_done": None, "runs_planned": None}, "right after what ran: nothing more of the search does"
    assert cut["end_s"] == status["time"]["now_s"]
    assert status["time"]["ended_at"] == at(28) and status["life"]["ended"] is None
    # Interrupted and no person stopped it: the process was ended from outside.
    scene.job(phase="search", finished_at=None)
    assert scene.status(60)["life"]["note"] == "gone"


def test_a_run_that_failed_with_a_message_keeps_its_own_strip(scene):
    scene.round_2()
    scene.more([{"type": "run_crashed", "ts": at(28), "error": "boom"}])
    scene.job(phase="failed", error="OSError: boom", finished_at=at(28))
    status = scene.status(60)
    assert status["life"]["note"] == "ok" and status["life"]["state"] == "crashed" and status["life"]["ended"] is None
    assert status["timeline"][2]["state"] == "cut" and status["sentence"] == "It failed: OSError: boom."
    assert status["timeline"][3]["check"] is True and status["timeline"][3]["start_s"] == status["timeline"][2]["end_s"]


def test_a_finished_run_says_how_it_ran_in_one_line(scene):
    scene.more([{"type": "run_finished", "ts": at(29)}])
    scene.check(done=6)
    scene.job(phase="done", finished_at=at(37), search={"generations": 1},
              final={"candidate": cid_of(3), "comparison": "confirm/final/comparison.json"})
    status = scene.status(60)
    count = sum(1 for r in tries.reading_of(scene.run_dir).rows if not r["rejected"])
    assert status["ran"] == {"line": f"1 of 4 rounds · {count} combinations tried · 35 min", "rounds_done": 1, "rounds_planned": 4,
                             "combinations": count, "used_s": 35 * 60, "used": "35 min"}
    assert count == combinations.core(scene.root, scene.run_dir, jobs.phase(scene.run_dir))["counts"]["all"] + 1 - 4, \
        "measured, the starting point among them; the table also has the four that were refused"
    assert [s["state"] for s in status["timeline"]] == ["done", "done", "done"], "two rounds and the check"
    assert status["timeline"][-1]["end_s"] == status["time"]["now_s"] == 35 * 60
    assert status["life"]["note"] == "ok" and status["life"]["words"] == "" and status["time"]["ended_at"] == at(37)
    scene.job(plan={**PLAN, "rounds": 1})
    assert scene.status(60)["ran"]["line"].startswith("1 of 1 round · ")
    scene.more([{"type": "generation_started", "ts": at(29), "generation": 2},
                {"type": "generation_finished", "ts": at(30), "generation": 2}])
    scene.job(plan={**PLAN, "rounds": 2})
    assert scene.status(60)["ran"]["line"].startswith("All 2 rounds · ")


def test_a_finished_run_with_nothing_to_check_has_no_check_on_its_timeline(scene):
    scene.more([{"type": "run_finished", "ts": at(29)}])
    scene.job(phase="done", finished_at=at(29), final={"skipped": "the starting point stayed the best"})
    assert [s["state"] for s in scene.status(60)["timeline"]] == ["done", "done"]


def test_a_live_run_has_not_run_yet(scene):
    assert live(scene)["ran"] is None


# ---------------------------------------------------------------------------
# every run
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("phase", ["starting", "search", "check", "stopped", "failed", "done"])
def test_a_run_with_no_files_yet_has_every_key(scene, phase):
    for name in ("events.jsonl", "runs.jsonl"):
        (scene.run_dir / name).unlink()
    scene.job(phase=phase, error="OSError: boom" if phase == "failed" else None)
    status = scene.status(1)
    assert KEYS <= set(status) and status["life"]["note"] == "ok" and status["in_flight"] == []
    assert set(status["life"]) == {"note", "state", "last_event_at", "quiet_s", "heartbeat_interval_s", "typical_run_s", "longest",
                                   "over_limit_s", "over_limit_of_s", "words", "last_s", "silent_s", "ended", "why"}
    assert status["life"]["why"] is None, "only of a process that is gone"
    assert status["runs"] == {"total": None, "finished": None, "failed": None, "reasons": []}
    assert {"now_s", "started_at", "ended_at"} <= set(status["time"]) and {"found", "steps"} <= set(status["best"])
    assert status["rounds"]["current"] is None and status["ran"] is None
    if phase not in jobs.ACTIVE:
        assert status["timeline"] == [], "it ended before it wrote anything"


def test_a_queued_run_has_an_empty_timeline(scene):
    for name in ("events.jsonl", "runs.jsonl", "job.json"):
        (scene.run_dir / name).unlink()
    (scene.run_dir / "queued.json").write_text(json.dumps({"queued_at": at(0)}), encoding="utf-8")
    status = scene.status(1)
    assert status["phase"] == "queued" and status["timeline"] == [] and KEYS <= set(status)


def test_a_mistake_in_the_program_is_said_and_a_file_that_cannot_be_read_is_not(scene, monkeypatch, capsys):
    def wrong(*args, **kwargs):
        raise NameError("no such name")

    monkeypatch.setattr(combinations, "core", wrong)
    assert live(scene)["kept"] is None
    said = capsys.readouterr().err
    assert "NameError: no such name" in said and "Traceback" in said
    scene.status(27.5)
    assert capsys.readouterr().err == "", "once, not at every poll"

    def unreadable(*args, **kwargs):
        raise PermissionError("held by another program")

    monkeypatch.setattr(combinations, "core", unreadable)
    assert scene.status(27.5)["kept"] is None and capsys.readouterr().err == ""


def test_a_bad_file_takes_no_key_but_its_own(scene, monkeypatch):
    scene.round_2()
    scene.beat(27.5, generation=2)

    def broken(*args, **kwargs):
        raise OSError("the file is being replaced")

    monkeypatch.setattr(combinations, "core", broken)
    status = scene.status(27.5)
    assert status["runs"]["reasons"] == [] and status["runs"]["failed"] == 5 and status["kept"] is None
    monkeypatch.setattr(tries, "reading_of", broken)
    status = scene.status(27.5)
    assert status["phase"] == "search" and status["stage"]["runs_done"] == 3 and status["best"]["steps"] == []


def test_a_kind_of_case_whose_search_ended_is_gone_with_its_run(tmp_path, monkeypatch):
    """A run per kind of case: the strip of every group says that the run's process is gone."""
    root, run_dir = per_group_run(tmp_path, {"small": ("use", 2), "large": ("use", 2)})
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    (run_dir / "job.json").write_text(json.dumps({**job, "phase": "search"}), encoding="utf-8")
    status = jobs.status(root, "r1", lambda folder: {}, group="small")
    assert status["phase"] == "failed" and status["life"]["note"] == "gone" and KEYS <= set(status)
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)
    assert jobs.status(root, "r1", lambda folder: {}, group="small")["life"]["note"] == "ok"


def test_the_status_says_the_rule_that_decides_before_there_is_an_answer(scene, tmp_path):
    """`rule` is the verdict's own sentence; `null` where no case is held back: nothing decides."""
    assert live(scene)["rule"] == RULE_WORDS == build_verdict(scene.root, RUN)["rule"]
    scene.job(phase="queued")
    assert scene.status(27.5)["rule"] == RULE_WORDS
    assert scene.status(27.5)["rule_note"] == ("The chance of a gain is how likely the final check's runs make it that the new settings "
                                               "have lower tour length than today's.")
    for root in (scene.root, scene.run_dir):
        if (root / "study.yaml").is_file():
            save_study(replace(load_study(root), test=[]), root)
    assert scene.status(27.5)["rule"] is scene.status(27.5)["rule_note"] is None


def test_the_rule_of_a_run_per_kind_of_case_is_the_runs(tmp_path):
    root, run_dir = per_group_run(tmp_path, {"small": ("use", 2), "large": ("use", 2)})
    for group in ("small", "large"):
        folder = run_dir / "groups" / group
        (folder / "job.json").write_text(json.dumps({**json.loads((folder / "job.json").read_text(encoding="utf-8")), "phase": "search"}),
                                         encoding="utf-8")
        assert jobs.status(root, "r1", lambda folder: {}, group=group)["rule"] == PER_GROUP_RULE == build_verdict(root, "r1")["rule"]


def test_the_event_log_is_read_once_per_poll_beside_the_status_document(scene, monkeypatch):
    scene.round_2()
    scene.beat(27.5, generation=2)
    document = build_status(scene.run_dir, now=moment(27.5))
    reads, lines = [], tries._lines
    monkeypatch.setattr(tries, "_lines", lambda path: reads.append(path) or lines(path))
    monkeypatch.setattr(jobs, "_now", lambda: moment(27.5))
    scene.more([])  # written again: a new stamp
    jobs.status(scene.root, RUN, lambda folder: document)
    assert reads.count(scene.run_dir / "events.jsonl") == 1
    jobs.status(scene.root, RUN, lambda folder: document)
    assert reads.count(scene.run_dir / "events.jsonl") == 1, "and not again while the files stay as they are"


def test_nothing_in_the_status_says_use_or_better_while_it_runs(scene):
    status = live(scene)
    # Keys of before, no judgement: what the search looks for, and the engine's own word the page chooses its line by.
    assert status["sentence"].startswith("Searching for better ")
    status["best"].pop("verdict"), status["best"].pop("levels_verdict")
    for path, text in strings({key: value for key, value in status.items() if key != "sentence"}):
        assert not re.search(r"\buse it\b|\bbetter\b|\bimprove", text, re.I), (path, text)
    assert re.match(r"So far [\d.]+ % lower tour length than ", status["best"]["line"]), "the direction's word"


# ---------------------------------------------------------------------------
# what the page's plan found missing
# ---------------------------------------------------------------------------


def test_the_line_of_a_run_and_how_it_ran_count_the_same_combinations(scene):
    scene.more([{"type": "run_finished", "ts": at(29)}])
    scene.job(phase="done", finished_at=at(29), search={"generations": 1, "stop_reason": "time limit reached: 0.8 h"},
              final={"skipped": "the starting point stayed the best"})
    ran = scene.status(60)["ran"]
    said = jobs.results(scene.root, RUN, lambda folder: build_status(folder, now=moment(60)))
    assert said["how_it_ran"] == f"Ran 1 of the 4 planned rounds ({ran['combinations']} combinations): the search time was used."
    assert said["context"]["tried"] == ran["combinations"] and f" · {ran['combinations']} combinations tried · " in ran["line"]


def test_a_run_that_is_over_says_what_it_used_not_the_time_since(scene):
    """Continued a day later and stopped: the day between is not in it."""
    day = 24 * 60
    first = tries.reading_of(scene.run_dir).active_s
    add(scene.run_dir / "events.jsonl", [{"type": "run_started", "ts": moment(day).isoformat(), "objective": "tour_length"},
                                         {"type": "run_interrupted", "ts": moment(day + 10).isoformat()}])
    scene.session("s2")
    scene.job(phase="stopped", finished_at=moment(day + 10).isoformat())
    status = scene.status(day + 60)
    assert status["ran"]["used_s"] == status["time"]["now_s"] == first + 10 * 60
    assert status["ran"]["used"] == jobs._duration(first + 10 * 60) and status["ran"]["line"].endswith(" · " + status["ran"]["used"])


def test_the_clocks_of_start_and_end_are_in_words(scene):
    monday = datetime(2025, 11, 24, 20, 0).astimezone()
    scene.job(phase="done", started_at=monday.isoformat(), finished_at=(monday + timedelta(hours=17, minutes=42)).isoformat())

    def said(later: timedelta) -> tuple:
        scene.monkeypatch.setattr(jobs, "_now", lambda: monday + later)
        time = jobs.status(scene.root, RUN, lambda folder: build_status(folder))["time"]
        return time["started"], time["ended"]

    assert said(timedelta(days=1)) == ("Mon 20:00", "Tue 13:42")
    assert said(timedelta(days=6)) == ("Mon 20:00", "Tue 13:42"), "six days ago is no other Monday"
    assert said(timedelta(days=6, hours=1)) == ("Mon 24 Nov 20:00", "Tue 13:42")
    assert said(timedelta(days=300)) == ("Mon 24 Nov 20:00", "Tue 25 Nov 13:42"), "English, whatever the machine's language"
    early = datetime(2026, 3, 3, 9, 5).astimezone()
    assert progress.dated_clock(early, early + timedelta(days=30)) == "Tue 3 Mar 09:05"


def test_a_live_run_has_no_end_in_words(scene):
    time = live(scene)["time"]
    assert time["ended"] is None and time["started"] == progress.dated_clock(START, moment(27.5))
    scene.job(started_at=None)
    assert scene.status(27.5)["time"]["started"] is None


def test_the_limit_of_the_run_past_it_is_null_when_none_is(scene):
    life = live(scene)["life"]
    assert life["over_limit_s"] is None and life["over_limit_of_s"] is None


def test_the_run_past_its_limit_by_the_most_is_the_one_whose_limit_is_said(scene):
    scene.round_2()
    scene.more([{**run_of(cid_of(18, 2), "screen", A, 0, 28)[0], "timeout_s": 20.0}])
    scene.beat(35.9, generation=2)
    life = scene.status(36)["life"]
    assert (life["over_limit_s"], life["over_limit_of_s"]) == (520.0, 20.0), "not the one 300 s past its 300 s"


@pytest.mark.parametrize("phase", ["search", "check"])
def test_a_stop_request_out_for_a_live_run_is_said(scene, phase):
    scene.job(phase=phase)
    assert scene.status(27)["stopping"] is False
    (scene.run_dir / "stop-request").write_text("stop\n", encoding="utf-8")
    assert scene.status(27)["stopping"] is True


def test_a_run_given_more_time_is_continued_whatever_came_after(scene):
    """`continued`: its job has `continued_at`, while that session goes, after a resume of it, and once it is over."""
    scene.round_2()
    assert scene.status(27)["continued"] is False
    scene.job(phase="search", resumed_at=at(26), continued_at=at(26), hours_added=0.5)
    assert scene.status(27)["continued"] is True
    scene.job(phase="search", resumed_at=at(26.5), continued_at=at(26), hours_added=0.5)
    assert scene.status(27)["continued"] is True
    scene.job(phase="done", resumed_at=at(26), continued_at=at(26), hours_added=0.5, finished_at=at(27))
    assert scene.status(40)["continued"] is True


@pytest.mark.parametrize("phase", ["done", "stopped", "failed"])
def test_a_run_that_ended_is_not_stopping(scene, phase):
    (scene.run_dir / "stop-request").write_text("stop\n", encoding="utf-8")
    scene.job(phase=phase)
    assert scene.status(27)["stopping"] is False


def test_a_run_whose_process_is_gone_is_not_stopping(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch, alive=False)
    (scene.run_dir / "stop-request").write_text("stop\n", encoding="utf-8")
    status = scene.status(27)
    assert status["phase"] == "failed" and status["stopping"] is False


def test_the_stop_request_of_the_session_before_is_none_for_the_check_that_starts(scene):
    """A final check started again after a stop: its process takes the old request away, once it runs."""
    request, launched = scene.run_dir / "stop-request", datetime.now(timezone.utc)
    request.write_text("stop\n", encoding="utf-8")
    scene.job(phase="stopped")
    (scene.run_dir / "launch.json").write_text(json.dumps({"pending": True, "at": launched.isoformat()}), encoding="utf-8")
    scene.monkeypatch.setattr(jobs, "_now", lambda: launched)

    def asked(seconds: float) -> dict:
        when = (launched + timedelta(seconds=seconds)).timestamp()
        os.utime(request, (when, when))
        return jobs.status(scene.root, RUN, lambda folder: build_status(folder))

    before = asked(-300)
    assert before["phase"] == "starting" and before["stopping"] is False
    assert asked(1)["stopping"] is True, "asked for while it starts"


def test_every_kind_of_case_of_a_run_that_is_stopping_says_so(tmp_path, monkeypatch):
    root, run_dir = per_group_run(tmp_path, {"small": ("use", 2), "large": ("use", 2)})
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    (run_dir / "job.json").write_text(json.dumps({**job, "phase": "search"}), encoding="utf-8")
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)
    assert jobs.status(root, "r1", lambda folder: {}, group="small")["stopping"] is False
    jobs.stop(root, "r1")
    for group in ("small", "large"):
        assert jobs.status(root, "r1", lambda folder: {}, group=group)["stopping"] is True, "also one that has ended"
