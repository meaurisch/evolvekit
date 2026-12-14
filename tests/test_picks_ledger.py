"""The study's ledger of picks, written: what an entry fixes, what it counts by, and the one lock of the study
(`evolvekit/harness/picks.py`; how the ledger is read is in `test_picks.py`). All data is made up."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

from evolvekit import confirm
from evolvekit.harness import memory, picks
from evolvekit.harness.picks import PickRefused, declare, plan_pick, study_lock, update
from evolvekit.lock import pid_started_at
from test_picks import (
    CASE_A, GAIN, LOSE, TRADED, another, entry_of, held_back, rewrite, snapshot, some_point, stored_runs, write_ledger)
from test_picks import ran  # noqa: F401  (a fixture)


pytestmark = pytest.mark.usefixtures("search_as_recorded")  # the trade-offs here are counted in


@pytest.fixture
def root(ran, tmp_path):  # noqa: F811
    shutil.copytree(ran, tmp_path / "home")
    return tmp_path / "home" / "studies" / "toy-depot"


def declared(root: Path, plan, by: str = "person", run: str = "r1") -> dict:
    with study_lock(root):
        return declare(root, root / "runs" / run, plan, by=by)


def not_declared(root: Path, plan) -> str:
    """The sentence `declare` refuses the plan with, having written nothing."""
    before = snapshot(root)
    with pytest.raises(PickRefused) as said:
        declared(root, plan)
    assert snapshot(root) == before and "\n" not in str(said.value)
    return str(said.value)


def other_points(root: Path) -> list[str]:
    """Points that can be picked, each of other settings."""
    points = json.loads((root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))
    start = points["start"]["id"]
    return [p["id"] for p in points["points"] if p["full_data"] and not p["broke"] and p["id"] != start]


# -- what an entry says -------------------------------------------------------------------------


def test_an_entry_fixes_the_pick_before_anything_runs(root):
    plan = plan_pick(root, "r1", some_point(root))
    entry = declared(root, plan, by="bend")
    assert entry == picks.entries(root)[0] and not (root / "picks.lock").exists()
    assert json.loads((root / "picks.json").read_bytes()) == {"schema": 1, "entries": [entry]}
    assert b"\r" not in (root / "picks.json").read_bytes()
    assert list(entry) == ["n", "ordinal", "run", "run_started", "id", "settings", "by", "goal", "roles", "judged", "level", "fixed_at", "label",
                           "comparison", "reread_of", "cases", "state", "started_at", "finished_at", "active_s", "seeds",
                           "begun", "reads", "decision", "limited_by"]
    assert (entry["n"], entry["ordinal"], entry["run"], entry["id"], entry["by"]) == (1, 1, "r1", plan.id, "bend")
    assert entry["run_started"] == json.loads((root / "runs" / "r1" / "job.json").read_text(encoding="utf-8"))["started_at"]
    assert entry["settings"] == plan.settings and entry["goal"] == "tradeoff.json" and entry["judged"] == plan.judged()
    assert list(entry["roles"]) == ["total", "picked_count"], "in the goal's order: the family of the study's picks"
    assert entry["roles"] == {k: r.to_json() for k, r in plan.roles.items()}
    assert entry["cases"] == held_back(root) and entry["level"] == 1 - confirm.pick_alpha(2, 3)
    assert (entry["label"], entry["comparison"]) == ("pick-1", "runs/r1/confirm/pick-1/comparison.json")
    assert entry["fixed_at"] == entry["started_at"] and entry["state"] == "checking"
    assert [entry[k] for k in ("finished_at", "seeds", "begun", "decision", "limited_by", "reread_of")] == [None] * 6
    assert entry["reads"] == 0 and entry["active_s"] == 0.0


def test_the_level_is_asked_once_by_the_family_and_the_held_back_cases(root, monkeypatch):
    """Held-back cases that share content are refused before a level is asked (`test_picks`)."""
    asked = []
    monkeypatch.setattr(picks, "pick_alpha", lambda measures, cases: asked.append((measures, cases)) or 0.02)
    plan = plan_pick(root, "r1", some_point(root))
    assert declared(root, plan)["level"] == 0.98
    assert asked == [(2, 3)]
    wider = {**TRADED, "value_moved": LOSE(0.1).to_json()}
    write_ledger(root, {**another(root, 1), "roles": wider})
    asked.clear()
    declared(root, plan_pick(root, "r1", some_point(root)))
    assert asked == [(3, 3)], "the measures the picks of this study may range over, not this pick's"


def test_the_number_is_of_every_pick_and_the_place_of_those_that_count(root):
    write_ledger(root, another(root, 1), another(root, 2, run="gone"), another(root, 4, cases=[CASE_A]))
    entry = declared(root, plan_pick(root, "r1", some_point(root)))
    assert (entry["n"], entry["ordinal"], entry["label"]) == (5, 3, "pick-5")
    assert [e["n"] for e in picks.entries(root)] == [1, 2, 4, 5], "nothing is ever removed"


def test_an_unfinished_pick_of_a_deleted_run_counts_and_blocks_nothing(root):
    write_ledger(root, another(root, 1, run="gone", state="checking"))
    assert declared(root, plan_pick(root, "r1", some_point(root)))["ordinal"] == 2


def test_a_run_made_anew_under_a_deleted_one_s_id_does_not_revive_its_unfinished_pick(root, tmp_path):
    """A pick is of the run it was declared in, not of whatever run has that id later (issue 111)."""
    run_dir, points = root / "runs" / "r1", other_points(root)
    first = declared(root, plan_pick(root, "r1", points[0]))
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    assert first["run_started"] == job["started_at"]
    assert picks.unfinished(root)["n"] == picks.unfinished(root, run="r1")["n"] == 1
    with pytest.raises(PickRefused, match="pick 1 .* is not finished"):  # of the same run: it is finished first
        plan_pick(root, "r1", points[1])
    shutil.copytree(run_dir, tmp_path / "kept")
    shutil.rmtree(run_dir)
    assert picks.unfinished(root) is None
    shutil.copytree(tmp_path / "kept", run_dir)  # a new run of the same id: the same points, started later
    (run_dir / "job.json").write_text(json.dumps({**job, "started_at": "2031-01-01T00:00:00+00:00"}), encoding="utf-8")
    assert picks.unfinished(root) is None and picks.unfinished(root, run="r1") is None
    assert picks.finishes(root, "r1", points[0]) is None
    second = declared(root, plan_pick(root, "r1", points[1]))
    assert (second["n"], second["ordinal"]) == (2, 2), "the old pick still counts, and blocks nothing"
    assert picks.unfinished(root)["n"] == 2


def test_an_unfinished_pick_from_before_picks_said_their_run_s_start_is_of_the_run_of_its_id(root):
    entry = {k: v for k, v in declared(root, plan_pick(root, "r1", some_point(root))).items() if k != "run_started"}
    write_ledger(root, entry)
    assert picks.unfinished(root)["n"] == 1


def test_a_run_s_standing_pick_is_its_latest_use_else_its_latest(root):
    def ledger(*decisions) -> None:
        shutil.rmtree(root / "runs" / "r1" / "confirm", ignore_errors=True)
        found = []
        for n, decision in enumerate(decisions, start=1):
            found.append(another(root, n, decision=decision, state="done" if decision else "stopped"))
            stored_runs(root, n)
            (root / "runs" / "r1" / "confirm" / f"pick-{n}" / "comparison.json").write_text("{}", encoding="utf-8")
        write_ledger(root, *found)

    def standing(run="r1"):
        return (picks.answer(root, run) or {}).get("n")

    for decisions, n in ((("use", "keep"), 1), (("use", "use", "worse"), 2), (("worse", "keep"), 2), (("keep", None), 1)):
        ledger(*decisions)
        assert standing() == n, decisions
    ledger(None)
    assert standing() is None and picks.finished(root, "r1") == []
    ledger("use", "keep")
    assert standing("r2") is None, "a run's own"
    shutil.rmtree(root / "runs" / "r1" / "confirm" / "pick-1")
    assert standing() == 2, "a pick whose comparison is gone is of a run that was deleted"
    (root / "picks.json").write_text("{", encoding="utf-8")
    assert picks.answer(root, "r1") is None, "a torn ledger breaks no page"
    (root / "picks.json").unlink()
    assert picks.answer(root, "r1") is None


# -- asked again when it is written -----------------------------------------------------------------


def test_a_pick_made_meanwhile_is_seen_when_this_one_is_declared(root):
    one, two = other_points(root)[:2]
    first, second, twin = plan_pick(root, "r1", one), plan_pick(root, "r1", two), plan_pick(root, "r1", one)
    entry = declared(root, first)
    assert not_declared(root, second) == f"pick 1 ({one}) is not finished: finish its check first"
    write_ledger(root, {**entry, "state": "done"})
    assert not_declared(root, twin) == "pick 1 checked that point with these roles"
    write_ledger(root, {**entry, "state": "done", "run": "20260101-000000"})
    assert not_declared(root, twin) == "pick 1 checked these settings in run 20260101-000000"
    write_ledger(root, *(another(root, n) for n in (1, 2, 3)))
    assert not_declared(root, second).startswith("the three picks of this study are used")
    write_ledger(root, {**another(root, 1), "roles": {"total": GAIN.to_json()}})
    assert not_declared(root, second) == "the picks of this study judge Total, and Items picked is none of them"
    (root / "picks.json").write_text('{"schema": 1', encoding="utf-8")
    assert not_declared(root, second).startswith("toy-depot/picks.json cannot be read, so no point can be checked: ")


def test_a_goal_file_is_the_first_pick_s_also_when_it_is_declared(root):
    from dataclasses import replace

    plan = replace(plan_pick(root, "r1", some_point(root)), goal="tradeoff.mine.json")
    write_ledger(root, another(root, 1))
    assert not_declared(root, plan).startswith("only the first pick can be under a goal file; the picks of this study judge ")
    (root / "picks.json").unlink()
    assert declared(root, plan)["goal"] == "tradeoff.mine.json"


def test_a_point_or_a_case_that_changed_since_the_plan_is_refused(root):
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    case, whole = root / "cases" / "s3.json", (root / "cases" / "s3.json").read_bytes()
    case.write_bytes(whole + b" ")
    assert not_declared(root, plan) == "held-back case cases/s3.json is not what it was; plan this pick again"
    case.unlink()
    assert not_declared(root, plan) == "held-back case cases/s3.json is not what it was; plan this pick again"
    case.write_bytes(whole)
    rewrite(root, point, params={"threshold": 1.0, "factor": 1.0})
    assert not_declared(root, plan) == f"run r1 has no point {point} with these settings any more"
    rewrite(root, point, params=plan.settings)
    pinned = root / "runs" / "r1" / "study.yaml"
    said = yaml.safe_load(pinned.read_text(encoding="utf-8"))
    said["cases"]["test"].pop()
    pinned.write_text(yaml.safe_dump(said, sort_keys=False), encoding="utf-8")
    assert not_declared(root, plan) == "the held-back cases are not those of this pick; plan it again"


def test_stored_runs_that_went_since_the_plan_make_it_another_pick(root):
    """A pick that was to be answered by stored runs never runs the held-back cases unsaid."""
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    kpi = next(k for k, r in plan.roles.items() if r.role == "may_lose")
    write_ledger(root, entry_of(root, plan))
    stored_runs(root, 1)
    again = plan_pick(root, "r1", point, may_lose={kpi: "7 %"})
    assert again.reread_of == 1
    shutil.rmtree(root / "runs" / "r1" / "confirm")
    assert "plan it again" in not_declared(root, again)


def test_a_check_the_ledger_does_not_know_is_never_written_over(root):
    """The ledger was deleted: how many picks are used is not known."""
    folder = root / "runs" / "r1" / "confirm" / "pick-1"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{}", encoding="utf-8")
    assert not_declared(root, plan_pick(root, "r1", some_point(root))) == (
        "run r1 has a check of pick 1 that picks.json does not list, so how many picks are used is not known")


# -- what changes of an entry ----------------------------------------------------------------------


def test_only_how_far_a_check_came_changes_of_an_entry(root):
    entry = declared(root, plan_pick(root, "r1", some_point(root)))
    write_ledger(root, another(root, 9, cases=[CASE_A]), entry)
    with study_lock(root):
        update(root, 1, state="done", decision="use", reads=2, seeds=6, begun=6, active_s=1.5, finished_at="x", limited_by=None)
        for key in ("judged", "level", "roles", "settings", "id", "run", "ordinal", "label", "cases", "fixed_at", "new"):
            with pytest.raises(ValueError, match=f"a pick's {key} is fixed when it is declared"):
                update(root, 1, **{key: entry.get(key)})
        with pytest.raises(ValueError, match="there is no pick 2"):
            update(root, 2, state="done")
    nine, one = picks.entries(root)
    assert nine == another(root, 9, cases=[CASE_A])
    assert one == {**entry, "state": "done", "decision": "use", "reads": 2, "seeds": 6, "begun": 6, "active_s": 1.5,
                   "finished_at": "x"}


def test_nothing_is_written_without_the_lock_or_after_it_was_lost(root):
    plan = plan_pick(root, "r1", some_point(root))
    before = snapshot(root)
    said = "toy-depot/picks.lock is not this check's any more, so nothing was recorded"
    with pytest.raises(PickRefused, match=said):
        declare(root, root / "runs" / "r1", plan, by="person")
    assert snapshot(root) == before
    with study_lock(root):
        mine = (root / "picks.lock").read_bytes()
        declare(root, root / "runs" / "r1", plan, by="person")
        ledger = (root / "picks.json").read_bytes()
        for other in (b"{}", None):  # another's, or deleted by hand
            (root / "picks.lock").unlink()
            if other is not None:
                (root / "picks.lock").write_bytes(other)
            with pytest.raises(PickRefused, match=said):
                update(root, 1, state="done")
            assert (root / "picks.json").read_bytes() == ledger
            (root / "picks.lock").write_bytes(mine)
        (root / "picks.lock").write_bytes(b"{}")
    assert (root / "picks.lock").read_bytes() == b"{}", "a lock that is not its own is left alone"


def test_a_torn_ledger_is_never_written_over(root):
    declared(root, plan_pick(root, "r1", some_point(root)))
    (root / "picks.json").write_text('{"schema": 1', encoding="utf-8")
    with study_lock(root):
        with pytest.raises(picks.LedgerUnreadable):
            update(root, 1, state="done")
    assert (root / "picks.json").read_text(encoding="utf-8") == '{"schema": 1'


# -- the lock ------------------------------------------------------------------------------------------

GOING = "another check of this study is going"


def a_lock(root: Path, **says) -> bytes:
    text = json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "started": "2001-01-01T00:00:00+00:00", **says})
    root.mkdir(exist_ok=True)
    (root / "picks.lock").write_text(text, encoding="utf-8")
    return text.encode()


def locked_out(root: Path) -> str:
    with pytest.raises(PickRefused) as said:
        with study_lock(root):
            pytest.fail("two have the lock")
    return str(said.value)


def wait_for(path: Path, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 60
    while not path.exists():
        assert process.poll() is None and time.monotonic() < deadline
        time.sleep(0.01)


def test_the_lock_says_who_holds_it_and_is_gone_afterwards(tmp_path):
    with study_lock(tmp_path):
        said = json.loads((tmp_path / "picks.lock").read_text(encoding="utf-8"))
        assert (said["pid"], said["host"]) == (os.getpid(), socket.gethostname()) and said["started"]
        assert locked_out(tmp_path) == GOING, "this process itself"
        assert json.loads((tmp_path / "picks.lock").read_text(encoding="utf-8")) == said
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(KeyError):
        with study_lock(tmp_path):
            raise KeyError
    assert list(tmp_path.iterdir()) == []


def test_a_lock_that_could_not_be_deleted_does_not_shut_its_own_process_out(tmp_path, monkeypatch):
    """On Windows another program (a virus scanner) can hold the lock while it is let go of. The file stays, with
    this process in it: this process takes it again as its own, and removes it when it can (issue 113)."""
    lock, unlink = tmp_path / "picks.lock", Path.unlink
    held = {"by_another": True}

    def scanned(self, *args, **kwargs):
        if self == lock and held["by_another"]:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", scanned)
    monkeypatch.setattr(picks, "REPLACE_PAUSE_S", 0.0)
    with study_lock(tmp_path):
        left = lock.read_text(encoding="utf-8")
    assert lock.read_text(encoding="utf-8") == left, "it could not be deleted"
    with study_lock(tmp_path):  # the same process, later: its own leftover, taken again
        assert locked_out(tmp_path) == GOING, "held, as any lock of this process"
        picks._write(tmp_path, [])  # and it writes under it
    assert lock.read_text(encoding="utf-8") == left, "still held open by the other program"
    held["by_another"] = False
    with study_lock(tmp_path):
        pass
    assert [p.name for p in tmp_path.iterdir()] == ["picks.json"], "gone once it can be deleted"
    with study_lock(tmp_path):
        assert lock.read_text(encoding="utf-8") != left, "a lock of its own again"
    assert not lock.exists()


def test_a_leftover_lock_that_is_another_s_by_now_is_not_taken(tmp_path, monkeypatch):
    lock, unlink = tmp_path / "picks.lock", Path.unlink
    monkeypatch.setattr(Path, "unlink", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError(13, "in use"))
                        if self == lock else unlink(self, *a, **k))
    monkeypatch.setattr(picks, "REPLACE_PAUSE_S", 0.0)
    with study_lock(tmp_path):
        pass
    monkeypatch.undo()
    lock.unlink()
    theirs = a_lock(tmp_path, pid=0)  # deleted by hand since, and made by somebody else that is alive
    monkeypatch.setattr(picks, "lock_owner_alive", lambda owner: True)
    assert locked_out(tmp_path) == GOING and lock.read_bytes() == theirs


def test_this_process_is_refused_its_own_lock_whatever_its_clock_says(tmp_path, monkeypatch):
    """A clock set back makes this process look younger than its lock: it holds it all the same."""
    import datetime as dt

    monkeypatch.setattr("evolvekit.lock.pid_started_at", lambda pid: dt.datetime(2100, 1, 1, tzinfo=dt.timezone.utc))
    with study_lock(tmp_path):
        mine = (tmp_path / "picks.lock").read_bytes()
        assert locked_out(tmp_path) == GOING and (tmp_path / "picks.lock").read_bytes() == mine


def test_a_lock_that_is_being_written_is_held(tmp_path):
    """Made, and its content not written yet: a few seconds old, it is somebody's."""
    root = tmp_path / "toy-depot"
    root.mkdir()
    (root / "picks.lock").write_text("", encoding="utf-8")
    assert locked_out(root) == GOING
    old = time.time() - 60
    os.utime(root / "picks.lock", (old, old))
    assert locked_out(root) == "toy-depot/picks.lock cannot be read; if no check of this study is going, delete it"


def test_of_three_the_newest_lock_stays(tmp_path, monkeypatch):
    """One moved a dead lock aside after a second had taken it over, and a third made its own meanwhile: the third's
    stays, nothing is left beside it, and the one that moved it aside is refused."""
    a_lock(tmp_path, pid=0)
    winner = study_lock(tmp_path)
    looked, moved, third = [], [], json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "started": "x", "token": "third"})
    own_rename = os.rename

    def alive(owner):
        looked.append(owner)
        if len(looked) == 1:
            winner.__enter__()
        return False

    def rename(src, dst):
        own_rename(src, dst)
        moved.append(Path(src).name)
        if moved.count("picks.lock") == 2:  # the second's take-over was the first
            Path(src).write_text(third, encoding="utf-8")  # the third one, between the move and the look

    monkeypatch.setattr(picks, "lock_owner_alive", alive)
    monkeypatch.setattr(picks.os, "rename", rename)
    assert locked_out(tmp_path) == GOING
    assert (tmp_path / "picks.lock").read_text(encoding="utf-8") == third
    assert [p.name for p in tmp_path.iterdir()] == ["picks.lock"]
    monkeypatch.undo()
    winner.__exit__(None, None, None)
    assert (tmp_path / "picks.lock").read_text(encoding="utf-8") == third, "not the winner's any more: left alone"


def test_of_two_threads_one_has_the_lock(tmp_path):
    found: list[str] = []
    with study_lock(tmp_path):
        thread = threading.Thread(target=lambda: found.append(locked_out(tmp_path)))
        thread.start()
        thread.join(60)
    assert found == [GOING]


HOLDER = """
import sys, time
from pathlib import Path
from evolvekit.harness.picks import study_lock
root = Path(sys.argv[1])
with study_lock(root):
    (root / "held").write_text("")
    while not (root / "go").exists():
        time.sleep(0.01)
"""


@pytest.mark.parametrize("killed", [False, True])
def test_another_process_holds_it_until_it_ends_or_dies(tmp_path, killed):
    holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(tmp_path)], cwd=Path(__file__).parents[1],
                              env={**os.environ, "PYTHONPATH": str(Path(__file__).parents[1])})
    try:
        wait_for(tmp_path / "held", holder)
        before = (tmp_path / "picks.lock").read_bytes()
        assert locked_out(tmp_path) == GOING and (tmp_path / "picks.lock").read_bytes() == before
        if not killed:
            (tmp_path / "go").write_text("")
    finally:
        if killed or sys.exc_info()[0] is not None:
            holder.kill()
        holder.wait(60)
    assert (tmp_path / "picks.lock").exists() is killed
    with study_lock(tmp_path):
        assert json.loads((tmp_path / "picks.lock").read_text(encoding="utf-8"))["pid"] == os.getpid()
    assert not [p.name for p in tmp_path.iterdir() if p.name.startswith("picks.lock")]


@pytest.mark.skipif(pid_started_at(os.getpid()) is None, reason="a process's start cannot be read here")
def test_a_lock_of_a_dead_process_whose_number_is_this_one_s_is_taken_over(tmp_path):
    a_lock(tmp_path)  # written long before this process began
    with study_lock(tmp_path):
        assert json.loads((tmp_path / "picks.lock").read_text(encoding="utf-8"))["started"] > "2001"


def test_a_lock_of_another_computer_is_never_taken_over(tmp_path):
    root = tmp_path / "toy-depot"
    before = a_lock(root, host="elsewhere", pid=1)
    assert locked_out(root) == ("another check of this study is going on elsewhere; if it is not, delete toy-depot/picks.lock")
    assert (root / "picks.lock").read_bytes() == before


@pytest.mark.parametrize("text", ["", "{", "[1]", '{"pid": "x", "host": "h"}', '{"pid": 1}'])
def test_a_lock_that_cannot_be_read_may_be_held(tmp_path, text):
    root = tmp_path / "toy-depot"
    root.mkdir()
    (root / "picks.lock").write_text(text, encoding="utf-8")
    old = time.time() - 60
    os.utime(root / "picks.lock", (old, old))
    assert locked_out(root) == "toy-depot/picks.lock cannot be read; if no check of this study is going, delete it"
    assert (root / "picks.lock").read_text(encoding="utf-8") == text


def test_of_two_that_find_a_dead_lock_one_wins(root, monkeypatch):
    """The second one looked before the first took it over, and moves after."""
    a_lock(root, pid=0)
    plan = plan_pick(root, "r1", some_point(root))
    winner = study_lock(root)
    looked = []

    def alive(owner):
        looked.append(owner)
        if len(looked) == 1:  # the other one, all at once, between this one's look and its move
            winner.__enter__()
        return False

    monkeypatch.setattr(picks, "lock_owner_alive", alive)
    assert locked_out(root) == GOING and len(looked) == 2
    assert [p.name for p in root.iterdir() if p.name.startswith("picks.lock")] == ["picks.lock"]
    declare(root, root / "runs" / "r1", plan, by="person")  # the winner's lock is its own still
    winner.__exit__(None, None, None)
    assert not (root / "picks.lock").exists() and len(picks.entries(root)) == 1


def test_a_lock_let_go_of_while_it_was_looked_at_is_no_check_that_goes_on(tmp_path, monkeypatch):
    """The owner of a live lock is asked by its process alone: whoever finds it gone asks again later."""
    a_lock(tmp_path, pid=0)
    monkeypatch.setattr(picks, "lock_owner_alive", lambda owner: (tmp_path / "picks.lock").unlink())
    assert locked_out(tmp_path) == GOING and list(tmp_path.iterdir()) == []


def test_the_ledger_says_the_content_of_the_cases_as_they_are(root):
    entry = declared(root, plan_pick(root, "r1", some_point(root)))
    assert entry["cases"] == [{"name": c["name"], "digest": memory.case_digest(root / c["name"])} for c in held_back(root)]
    assert picks.counting(root, [{"name": "elsewhere.json", "digest": entry["cases"][1]["digest"]}]) == [entry]
