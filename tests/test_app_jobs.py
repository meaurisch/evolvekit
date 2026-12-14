"""The app's background work and runs (`evolvekit/app/work.py`, `jobs.py`,
`job.py`), through HTTP with the demo harness -- the design's end-to-end test:
create, application, cases, split, preview, a KPI tried out, the plan, the
test run, start, status, results, every download, a study from the result."""

from __future__ import annotations

import html
import http.client
import json
import os
import re
import shutil
import socket
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from evolvekit.app import detach, jobs
from evolvekit.app.server import AppServer
from evolvekit.events import utc_now
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.study import GoalMeasure, Study
from harness_toy import write_toy_harness
from test_app_server import call
from test_study import _with

ROOT = Path(__file__).resolve().parents[1]
SOLVER = ROOT / "examples" / "cli-solver" / "solver.py"


@pytest.fixture
def app(tmp_path):
    server = AppServer(tmp_path / "home", port=0)
    server.start()
    yield server
    server.stop()


def _until(app: AppServer, path: str, done, timeout: float = 180.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        status, body = call(app, "GET", path)
        assert status == 200, body
        if done(body):
            return body
        assert time.monotonic() < deadline, f"{path} did not get there: {body}"
        time.sleep(0.3)


def _disposition(app: AppServer, path: str) -> str:
    connection = http.client.HTTPConnection("127.0.0.1", app.port, timeout=120)
    connection.request("GET", path, headers={"Host": f"127.0.0.1:{app.port}", "X-Evolvekit-Token": app.token})
    response = connection.getresponse()
    response.read()
    connection.close()
    return response.getheader("Content-Disposition") or ""


def _ready_study(app: AppServer, name: str = "Tours") -> str:
    _, document = call(app, "POST", "/api/studies", {"harness": "demo-tour", "template": "tune", "name": name})
    slug = document["slug"]
    call(app, "POST", f"/api/studies/{slug}/application", {"path": str(SOLVER)})
    call(app, "POST", f"/api/studies/{slug}/samples")
    call(app, "POST", f"/api/studies/{slug}/split", {"test": 1})
    status, document = call(app, "PATCH", f"/api/studies/{slug}", {
        "limits": {"time_per_case_s": 0.5, "retries": 1, "runs_per_case": 1},
        "budget": {"hours": 0.05, "ai": {"enabled": False, "max_usd": 2.0}},
        "plan": {"auto": False, "children": 2, "generations": 2},
    })
    assert status == 200 and document["problems"] == [], document["problems"]
    return slug


def test_the_preview_the_kpi_box_and_the_test_run(app):
    slug = _ready_study(app)
    status, state = call(app, "POST", f"/api/studies/{slug}/preview")
    assert status == 200 and state["state"] == "running"
    preview = _until(app, f"/api/studies/{slug}/preview", lambda b: b["state"] != "running")
    assert preview["state"] == "done", preview
    assert preview["result"]["case"] == "cases/north-south-30.json" and preview["result"]["kpis"]["tour_length"] > 0

    status, tried = call(app, "POST", f"/api/studies/{slug}/kpis/try",
                         {"sql": "SELECT COUNT(*) FROM stops WHERE tag = 'north'", "rows_sql": "SELECT stop_id, x, y FROM stops WHERE tag = 'north'"})
    assert status == 200 and tried["value"] > 0 and tried["rows"]["columns"] == ["stop_id", "x", "y"]
    assert len(tried["rows"]["rows"]) == tried["value"]
    status, body = call(app, "POST", f"/api/studies/{slug}/kpis/try", {"sql": "DELETE FROM stops"})
    assert status == 400 and "may only read" in body["error"]
    status, body = call(app, "POST", f"/api/studies/{slug}/kpis/try", {"sql": "SELECT 'many'"})
    assert status == 400 and "not a number" in body["error"]

    status, plan = call(app, "GET", f"/api/studies/{slug}/plan")
    assert plan["estimated"] is False and plan["generations"] == 2 and plan["children"] == 2

    call(app, "POST", f"/api/studies/{slug}/test-run")
    test_run = _until(app, f"/api/studies/{slug}/test-run", lambda b: b["state"] != "running")
    assert test_run["state"] == "done", test_run
    assert test_run["result"]["kpis"]["tour_length"] > 0 and test_run["result"]["guardrails_hold"] is True


@pytest.mark.slow
def test_a_run_from_start_to_results_and_downloads(app, tmp_path):
    slug = _ready_study(app)
    status, started = call(app, "POST", f"/api/studies/{slug}/start")
    assert status == 200, started
    run = started["run"]
    status, body = call(app, "POST", f"/api/studies/{slug}/start")
    assert status == 409 and "already running" in body["error"]
    status, body = call(app, "PATCH", f"/api/studies/{slug}", {"step": 3})
    assert status == 409, "a running study does not change"

    checking: list[str] = []

    def ended(body: dict) -> bool:
        if body["phase"] == "check":
            checking.append(body["now"])
        return body["phase"] in ("done", "failed", "stopped")

    final = _until(app, f"/api/studies/{slug}/status", ended)
    assert final["phase"] == "done", final
    # While the check runs, the page says how many runs per case it is on and that it may add more.
    assert all(re.fullmatch(r"The final check: \d+ runs? per case so far on the held-back cases; "
                            r"it adds runs while time remains and the answer is open\.", now) for now in checking), checking
    assert final["sentence"] == "Finished." and final["goal"]["kpi"] == "tour_length"
    assert final["dashboard"] == f"/studies/{slug}/runs/{run}/dashboard/"
    status, page = call(app, "GET", final["dashboard"])
    assert status == 200 and b"<html" in page
    status, document = call(app, "GET", final["dashboard"] + "api/status")
    assert status == 200 and document["health"]["state"] == "finished"

    status, results = call(app, "GET", f"/api/studies/{slug}/results")
    assert status == 200, results
    assert results["headline"].startswith(("The best settings found give", "No settings found beat"))
    assert results["final"]["state"] in ("single", "confirmed", "unclear", "worse", "skipped")
    if results["final"]["state"] != "skipped":
        assert results["final"]["decision"] in ("use", "keep", "worse", "single")
    assert {k["name"] for k in results["kpis"]} == {"tour_length", "longest_leg"}
    assert [c["name"] for c in results["changed"]] == ["neighbours", "restart_after", "accept_worse", "init"]
    assert [d["name"] for d in results["downloads"]] == ["settings_json", "settings_flags", "report"]

    status, settings = call(app, "GET", f"/api/studies/{slug}/download/settings_json")
    assert status == 200 and set(settings) == {"neighbours", "restart_after", "accept_worse", "init", "or_opt"}
    status, flags = call(app, "GET", f"/api/studies/{slug}/download/settings_flags")
    assert status == 200 and b"--neighbours" in flags
    status, report = call(app, "GET", f"/api/studies/{slug}/download/report")
    assert status == 200 and html.escape(results["headline"]).encode() in report and b"</html>" in report
    assert _disposition(app, f"/api/studies/{slug}/download/report").startswith("attachment;")
    assert _disposition(app, f"/api/studies/{slug}/download/report?view=1") == "", "?view=1 opens it in the browser"
    assert results["summary_text"].startswith("Tours (") and results["headline"] in results["summary_text"]
    assert results["context"]["time_per_case_s"] == 0.5 and results["context"]["tried"] >= 1
    if results["final"]["state"] == "single":  # the check ran: its one case, side by side
        assert [c["case"] for c in results["by_case"]["held"]] == ["county-50"]
        tour = next(k for k in results["kpis"] if k["name"] == "tour_length")
        assert tour["test"]["start"] is not None and tour["test"]["best"] is not None
    status, body = call(app, "GET", f"/api/studies/{slug}/download/requests")
    assert status == 404 or status == 200

    status, home = call(app, "GET", "/api/home")
    assert home["studies"][0]["kind"] == "finished"

    status, document = call(app, "POST", f"/api/studies/{slug}/next", {"name": "Tours again"})
    assert status == 200 and document["slug"] == "tours-again"
    assert document["study"]["cases"] == {"training": ["cases/north-south-30.json", "cases/town-40.json", "cases/region-60.json"],
                                          "test": ["cases/county-50.json"]}
    assert document["problems"] == [], document["problems"]

    # The run reads the study it was started with: a split changed afterwards
    # does not change what the results say was held back.
    status, body = call(app, "PATCH", f"/api/studies/{slug}", {
        "cases": {"training": ["cases/north-south-30.json", "cases/town-40.json", "cases/county-50.json"],
                  "test": ["cases/region-60.json"]}})
    assert status == 200, body
    status, after = call(app, "GET", f"/api/studies/{slug}/results")
    assert status == 200 and after["cases"] == results["cases"] == {
        "training": ["cases/north-south-30.json", "cases/town-40.json", "cases/region-60.json"],
        "test": ["cases/county-50.json"]}
    assert after["by_case"]["held"] == results["by_case"]["held"]
    if results["final"]["state"] != "skipped":
        assert [c["case"] for c in after["by_case"]["held"]] == ["county-50"]


@pytest.mark.slow
def test_a_stopped_run_says_so(app):
    slug = _ready_study(app, "Stop me")
    call(app, "PATCH", f"/api/studies/{slug}", {"plan": {"auto": False, "children": 4, "generations": 40},
                                                  "budget": {"hours": 0.2, "ai": {"enabled": False, "max_usd": 2.0}}})
    status, started = call(app, "POST", f"/api/studies/{slug}/start")
    assert status == 200
    _until(app, f"/api/studies/{slug}/status", lambda b: b["phase"] == "search" and b["rounds"]["done"] >= 1, timeout=120)
    status, stopping = call(app, "POST", f"/api/studies/{slug}/stop")
    assert status == 200 and stopping["stopping"] is True
    final = _until(app, f"/api/studies/{slug}/status", lambda b: b["phase"] in ("done", "failed", "stopped"), timeout=120)
    assert final["phase"] == "stopped", final
    assert final["can_check"] is True
    status, body = call(app, "POST", f"/api/studies/{slug}/stop")
    assert status == 409


def test_a_run_that_cannot_start_says_what_is_missing(app):
    call(app, "POST", "/api/studies", {"harness": "demo-tour", "template": "tune", "name": "Empty"})
    status, body = call(app, "POST", "/api/studies/empty/start")
    assert status == 409 and body["error"].startswith("the study is not ready yet: application:")


def test_a_run_whose_process_died_without_a_word_is_reported_from_its_log(app, tmp_path):
    slug = _ready_study(app, "Dead")
    run_dir = app.home.study_root(slug) / "runs" / "20260101-000000"
    run_dir.mkdir(parents=True)
    (run_dir / "launch.json").write_text(json.dumps({"pid": 2 ** 22 + 7, "started_at": "2026-01-01T00:00:00+00:00"}))
    (run_dir / "job.log").write_text("Traceback ...\nModuleNotFoundError: No module named 'yaml'\n")
    status, answer = call(app, "GET", f"/api/studies/{slug}/status")
    assert answer["phase"] == "failed" and "No module named 'yaml'" in answer["error"]


# -- a run is alive when its process is, and that process is the one we started


def test_a_recycled_pid_is_not_a_running_run(tmp_path):
    long_ago = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    assert jobs.run_alive(tmp_path, os.getpid(), long_ago, socket.gethostname()) is False, "this process is younger than the launch"
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    assert jobs.run_alive(tmp_path, os.getpid(), now, socket.gethostname()) is True
    assert jobs.run_alive(tmp_path, None, now, None) is False


def test_a_run_from_another_computer_is_judged_by_its_heartbeat(tmp_path):
    (tmp_path / "heartbeat.json").write_text(json.dumps({"ts": utc_now()}), encoding="utf-8")
    assert jobs.run_alive(tmp_path, 1, utc_now(), "elsewhere") is True
    old = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(timespec="milliseconds")
    (tmp_path / "heartbeat.json").write_text(json.dumps({"ts": old}), encoding="utf-8")
    assert jobs.run_alive(tmp_path, 1, utc_now(), "elsewhere") is False
    (tmp_path / "heartbeat.json").unlink()
    assert jobs.run_alive(tmp_path, 1, utc_now(), "elsewhere") is False, "no beat at all is not alive"


def test_a_dead_run_reads_as_failed_with_the_last_thing_it_wrote(tmp_path):
    run_dir = tmp_path / "runs" / "r"; run_dir.mkdir(parents=True)
    (run_dir / "launch.json").write_text(json.dumps({"pid": os.getpid(), "started_at": "2020-01-01T00:00:00+00:00",
                                                      "host": socket.gethostname()}), encoding="utf-8")
    (run_dir / "job.json").write_text(json.dumps({"phase": "search", "pid": os.getpid(), "started_at": "2020-01-01T00:00:00+00:00"}), encoding="utf-8")
    assert jobs.phase(run_dir)["phase"] == "failed"


def test_a_run_stopped_before_it_began_offers_no_final_check(app):
    slug = _ready_study(app, "Early stop")
    run_dir = app.home.study_root(slug) / "runs" / "20260101-000000"
    run_dir.mkdir(parents=True)
    (run_dir / "job.json").write_text(json.dumps({
        "phase": "stopped", "pid": 2 ** 22 + 7, "started_at": "2026-01-01T00:00:00+00:00", "finished_at": "2026-01-01T00:00:01+00:00",
        "search": {"stop_reason": "stopped on request before the search began", "generations": 0, "aborted": False}}), encoding="utf-8")
    status, answer = call(app, "GET", f"/api/studies/{slug}/status")
    assert status == 200 and answer["phase"] == "stopped" and answer["can_check"] is False, answer
    assert answer["sentence"] == "Stopped on request before the search began."
    assert answer["can_resume"] is False, "nothing was searched: there is nothing to continue from"


# -- a run that died resumes where it was


@pytest.mark.slow
def test_the_app_offers_to_continue_a_run_that_died(app):
    slug = _ready_study(app, "Continue me")
    call(app, "PATCH", f"/api/studies/{slug}", {"plan": {"auto": False, "children": 2, "generations": 4}})
    status, started = call(app, "POST", f"/api/studies/{slug}/start")
    assert status == 200 and "resumed" not in started
    _until(app, f"/api/studies/{slug}/status", lambda b: b["phase"] == "search" and b["rounds"]["done"] >= 1, timeout=120)
    call(app, "POST", f"/api/studies/{slug}/stop")
    s = _until(app, f"/api/studies/{slug}/status", lambda b: b["phase"] in ("done", "failed", "stopped"), timeout=120)
    assert s["phase"] == "stopped" and s["can_resume"] is True, s
    status, body = call(app, "POST", f"/api/studies/{slug}/start", {"resume": s["run"]})
    assert status == 200 and body == {"run": s["run"], "resumed": True}
    status, again = call(app, "POST", f"/api/studies/{slug}/start", {"resume": s["run"]})
    assert status == 409, "it is running again: not twice"
    final = _until(app, f"/api/studies/{slug}/status", lambda b: b["phase"] in ("done", "failed"), timeout=180)
    assert final["phase"] == "done" and final["can_resume"] is False, final
    assert final["rounds"]["done"] == 4 and final["time"]["used_s"] > 0
    listed = call(app, "GET", f"/api/studies/{slug}")[1]["runs"]
    assert [r["id"] for r in listed] == [s["run"]], "the same run, continued: not a second one"


# -- a finished run goes on with more time


@pytest.mark.slow
def test_a_finished_run_goes_on_with_more_time(app):
    slug, other = _ready_study(app, "More time"), _ready_study(app, "Other")
    status, started = call(app, "POST", f"/api/studies/{slug}/start")
    assert status == 200, started
    final = _until(app, f"/api/studies/{slug}/status", lambda b: b["phase"] in ("done", "failed", "stopped"), timeout=180)
    assert final["phase"] == "done" and final["can_continue"] is True, final
    rounds = final["rounds"]["done"]
    assert call(app, "GET", f"/api/studies/{slug}/results")[1]["can_continue"] is True
    # Not while another study has the computer, and not with hours that make no sense.
    fake = _fake_active_run(app, other)
    status, body = call(app, "POST", f"/api/studies/{slug}/continue", {"run": final["run"], "hours": 0.01})
    assert status == 409 and "'Other' is running" in body["error"], body
    shutil.rmtree(fake)
    for hours in (0, -1, 49, "two"):
        assert call(app, "POST", f"/api/studies/{slug}/continue", {"run": final["run"], "hours": hours})[0] == 400, hours
    status, body = call(app, "POST", f"/api/studies/{slug}/continue", {"run": final["run"], "hours": 0.01})
    assert status == 200 and body == {"run": final["run"], "continued": True}, body
    assert call(app, "GET", f"/api/studies/{slug}/status")[1]["phase"] in ("starting", "search", "check", "done")
    status, again = call(app, "POST", f"/api/studies/{slug}/continue", {"run": final["run"]})
    assert status == 409, "it is running again: not twice"
    more = _until(app, f"/api/studies/{slug}/status", lambda b: b["phase"] in ("done", "failed", "stopped"), timeout=180)
    assert more["phase"] == "done" and more["rounds"]["done"] > rounds, more
    assert more["can_continue"] is True and more["can_resume"] is False
    listed = call(app, "GET", f"/api/studies/{slug}")[1]["runs"]
    assert [r["id"] for r in listed] == [final["run"]], "the same run, continued: not a second one"


def test_a_continued_run_says_so_on_the_card(tmp_path):
    run_dir = tmp_path / "runs" / "r"; run_dir.mkdir(parents=True)
    now = utc_now()
    (run_dir / "job.json").write_text(json.dumps({
        "phase": "search", "pid": os.getpid(), "started_at": "2026-01-01T00:00:00+00:00", "resumed_at": now, "continued_at": now,
        "hours_added": 0.5, "plan": {"hours": 2.0, "generations": 3}, "search": {"generations": 3, "aborted": False}}), encoding="utf-8")
    (run_dir / "launch.json").write_text(json.dumps({"pid": os.getpid(), "started_at": now, "host": socket.gethostname()}), encoding="utf-8")
    line = jobs.run_line(tmp_path, None, run_dir)
    assert line["kind"] == "running" and re.fullmatch(r"running · continued · (30|29) min left", line["line"]), line
    assert jobs.can_continue(run_dir, jobs.phase(run_dir)) is False, "it is running"
    (run_dir / "runs.jsonl").write_text("{}\n", encoding="utf-8")
    (run_dir / "evolvekit.yaml").write_text("x: 1\n", encoding="utf-8")
    done = {"phase": "done", "search": {"generations": 3, "aborted": False}}
    assert jobs.can_continue(run_dir, done) is True
    assert jobs.can_continue(run_dir, {**done, "phase": "failed"}) is False
    assert jobs.can_continue(run_dir, {**done, "search": {"generations": 3, "aborted": True}}) is False
    assert jobs.can_continue(run_dir, {**done, "search": {"stop_reason": "stopped on request before the search began"}}) is False


def test_a_resumed_run_is_starting_while_its_job_is_still_the_old_one(tmp_path):
    # Between the launch of the resume and the first word of the new process,
    # job.json still says the old run ended; the live, younger launch says it
    # is starting again -- so nothing launches it twice meanwhile.
    run_dir = tmp_path / "runs" / "r"; run_dir.mkdir(parents=True)
    now = utc_now()
    (run_dir / "job.json").write_text(json.dumps({"phase": "stopped", "pid": 2 ** 22 + 7, "started_at": "2026-01-01T00:00:00+00:00",
                                                   "finished_at": "2026-01-01T00:10:00+00:00", "search": {"generations": 1}}), encoding="utf-8")
    (run_dir / "launch.json").write_text(json.dumps({"pid": os.getpid(), "started_at": now, "host": socket.gethostname()}), encoding="utf-8")
    seen = jobs.phase(run_dir)
    assert seen["phase"] == "starting" and seen["started_at"] == "2026-01-01T00:00:00+00:00", seen
    assert jobs.running(tmp_path) is True
    # The launch that wrote the old job is the old process itself: not a resume.
    (run_dir / "launch.json").write_text(json.dumps({"pid": 2 ** 22 + 7, "started_at": now, "host": socket.gethostname()}), encoding="utf-8")
    assert jobs.phase(run_dir)["phase"] == "stopped"


# -- one study at a time, and unique run names


def _fake_active_run(app: AppServer, slug: str, run: str = "20260101-000000") -> Path:
    """A run of `slug` that reads as starting: a launch by this very process,
    which is alive, has written no job yet -- and nothing is really launched."""
    run_dir = app.home.study_root(slug) / "runs" / run
    run_dir.mkdir(parents=True)
    (run_dir / "launch.json").write_text(json.dumps({"pid": os.getpid(), "started_at": utc_now(), "host": socket.gethostname()}),
                                         encoding="utf-8")
    return run_dir


@pytest.mark.slow
def test_a_second_study_waits_its_turn(app):
    first, second = _ready_study(app, "First"), _ready_study(app, "Second")
    status, started = call(app, "POST", f"/api/studies/{first}/start")
    assert status == 200 and "queued" not in started
    status, body = call(app, "POST", f"/api/studies/{second}/start")
    assert status == 200 and body["queued"] is True, body
    s = call(app, "GET", f"/api/studies/{second}/status")[1]
    assert s["phase"] == "queued" and s["sentence"] == "Waiting for 'First' to finish.", s
    assert s["time"]["left_s"] is None and s["can_resume"] is False and s["can_check"] is False
    lines = {st["slug"]: st for st in call(app, "GET", "/api/home")[1]["studies"]}
    assert lines[second]["kind"] == "queued" and lines[second]["line"] == "queued · after First"
    assert call(app, "POST", f"/api/studies/{second}/start")[0] == 409, "queued is running, as far as a second start goes"
    assert call(app, "PATCH", f"/api/studies/{second}", {"plan": {"auto": True}})[0] == 409, "a queued study is not edited"
    _until(app, f"/api/studies/{first}/status", lambda b: b["phase"] == "done", timeout=180)
    s = _until(app, f"/api/studies/{second}/status", lambda b: b["phase"] != "queued", timeout=30)  # the ticker launched it
    assert s["phase"] in ("starting", "search", "check", "done"), s
    assert not (app.home.study_root(second) / "runs" / body["run"] / "queued.json").exists()
    # Launched is all this test asks of the second: it is stopped, not run to its end, and waited for, so no
    # process of it outlives the app.
    call(app, "POST", f"/api/studies/{second}/stop")
    _until(app, f"/api/studies/{second}/status", lambda b: b["phase"] in ("done", "failed", "stopped"), timeout=180)


def test_a_queued_run_can_be_taken_back(app):
    first, second = _ready_study(app, "First"), _ready_study(app, "Second")
    _fake_active_run(app, first)
    assert app.home.active_run() == (first, "20260101-000000")
    status, body = call(app, "POST", f"/api/studies/{second}/start")
    assert status == 200 and body["queued"] is True, body
    run_dir = app.home.study_root(second) / "runs" / body["run"]
    assert (run_dir / "queued.json").is_file() and jobs.phase(run_dir)["phase"] == "queued"
    assert jobs.launch_queued(app.home) is None, "the first study is active: nothing is launched"
    assert (run_dir / "queued.json").is_file()
    assert call(app, "PATCH", f"/api/studies/{second}", {"plan": {"auto": True}})[0] == 409
    status, body = call(app, "POST", f"/api/studies/{second}/stop")
    assert status == 200 and body == {"stopping": False, "dequeued": True}, body
    assert not run_dir.exists()
    document = call(app, "GET", f"/api/studies/{second}")[1]
    assert document["runs"] == [] and document["state"]["kind"] == "draft"
    assert call(app, "PATCH", f"/api/studies/{second}", {"plan": {"auto": True}})[0] == 200, "editable again"


def test_two_starts_in_one_second_get_two_visible_run_ids(app, monkeypatch):
    fixed = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(jobs, "_now", lambda: fixed)

    def launched_and_done(home, root, run_dir, extra, *, with_keys, **kwargs):  # a run that finished within the second
        (run_dir / "job.json").write_text(json.dumps({"phase": "done", "pid": 2 ** 22 + 7, "started_at": fixed.isoformat(),
                                                       "finished_at": fixed.isoformat()}), encoding="utf-8")
        return 2 ** 22 + 7

    monkeypatch.setattr(jobs, "_launch", launched_and_done)
    slug, other = _ready_study(app, "Twice"), _ready_study(app, "Other")
    status, one = call(app, "POST", f"/api/studies/{slug}/start")
    assert status == 200 and one == {"run": fixed.astimezone().strftime("%Y%m%d-%H%M%S")}
    _fake_active_run(app, other)  # so the second start waits, in a directory of its own
    status, two = call(app, "POST", f"/api/studies/{slug}/start")
    assert status == 200 and two == {"run": one["run"] + "-2", "queued": True}, two
    listed = call(app, "GET", f"/api/studies/{slug}")[1]["runs"]
    assert [r["id"] for r in listed] == [one["run"], two["run"]] and [r["phase"] for r in listed] == ["done", "queued"]
    assert all(jobs._RUN.match(r["id"]) and "~" not in r["id"] for r in listed)  # noqa: SLF001
    assert jobs.latest_run(app.home.study_root(slug)) == two["run"]


# -- the running page costs nothing while it waits


def test_the_status_reads_the_runs_file_once(app, monkeypatch):
    slug = _ready_study(app, "Once")
    root = app.home.study_root(slug)
    run_dir = root / "runs" / "20260101-000000"
    run_dir.mkdir(parents=True)
    (run_dir / "job.json").write_text(json.dumps({
        "phase": "stopped", "pid": 2 ** 22 + 7, "started_at": "2026-01-01T00:00:00+00:00", "finished_at": "2026-01-01T00:10:00+00:00",
        "plan": {"generations": 2, "rounds": 2, "hours": 0.05},
        "search": {"stop_reason": "stopped on request", "generations": 1, "aborted": False}}), encoding="utf-8")
    (run_dir / "events.jsonl").write_text("{}\n", encoding="utf-8")
    (run_dir / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"id": "seed", "operator": "human-seed", "score": 100.0},
        {"id": "c1", "operator": "mutate", "score": 90.0},
        {"id": "c2", "operator": "mutate", "score": 120.0, "gated": True},
    ]) + "\n", encoding="utf-8")
    reads = []
    read_rows = jobs._rows  # noqa: SLF001
    monkeypatch.setattr(jobs, "_rows", lambda run_dir: reads.append(run_dir) or read_rows(run_dir))
    # No improvement on record: the sentence about the closest try, the seed and the gated count all need the rows.
    answer = jobs.status(root, "20260101-000000", lambda _run_dir: {"progress": {"improvement": {"pct": None}}})
    assert reads == [run_dir], "runs.jsonl is read once per status"
    assert answer["gated"] == 1 and "1 tried; the closest came within 10.0 % of it." in answer["best"]["line"]
    assert answer["phase"] == "stopped" and answer["can_resume"] is True


def test_ai_search_help_refuses_a_cap_it_cannot_hold(app, monkeypatch):
    for name in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)
    slug = _ready_study(app)
    status, _ = call(app, "PATCH", f"/api/studies/{slug}", {"budget": {"hours": 0.05, "ai": {"enabled": True, "max_usd": 2.0}}})
    assert status == 200
    status, _ = call(app, "PUT", "/api/settings", {"provider": "azure", "models": {"assistant": "dep", "search": "dep"},
                                                   "keys": {"AZURE_OPENAI_API_KEY": "k", "AZURE_OPENAI_ENDPOINT": "https://x.openai.azure.com"}})
    assert status == 200
    status, body = call(app, "POST", f"/api/studies/{slug}/start")
    assert status == 409, body
    assert body["error"] == ("AI search help is on with a $2 cap, but the cost of dep is not known, so the cap cannot hold: "
                             "add its price under Settings › Models, or turn AI help off")
    assert not (app.home.study_root(slug) / "runs").exists(), "nothing was started"
    call(app, "PUT", "/api/settings", {"prices": {"dep": [1.5, 6]}})
    assert jobs.ai_models(app.home)["strong"]["price_in_per_mtok"] == 1.5


def test_a_running_or_queued_study_cannot_be_deleted_renamed_or_archived(app):
    first, second = _ready_study(app, "First"), _ready_study(app, "Second")
    status, started = call(app, "POST", f"/api/studies/{first}/start")
    assert status == 200, started
    status, queued = call(app, "POST", f"/api/studies/{second}/start")
    assert status == 200 and queued["queued"] is True, queued
    try:
        for slug in (first, second):
            status, body = call(app, "DELETE", f"/api/studies/{slug}")
            assert status == 409 and "running" in body["error"], (slug, body)
            assert call(app, "PATCH", f"/api/studies/{slug}", {"archived": True})[0] == 409
            assert call(app, "PATCH", f"/api/studies/{slug}", {"name": "Renamed"})[0] == 409
        status, home = call(app, "GET", "/api/home")
        assert sorted(s["slug"] for s in home["studies"]) == [first, second] and home["trash"] == []
    finally:
        call(app, "POST", f"/api/studies/{second}/stop")
        call(app, "POST", f"/api/studies/{first}/stop")
        _until(app, f"/api/studies/{first}/status", lambda b: b["phase"] in ("done", "failed", "stopped"), timeout=120)
    status, gone = call(app, "DELETE", f"/api/studies/{second}")
    assert status == 200 and gone["trashed"].startswith(f"{second}~")


def test_a_run_gets_the_api_keys_only_when_ai_help_is_on(tmp_path, monkeypatch):
    """The keys go to the run through its environment, and only when the
    study asked for AI search help; the app's own environment, which carries
    them for the assistant, is scrubbed of them first."""
    from evolvekit.app.store import Home

    home = Home(tmp_path / "home")
    home.set_keys({"OPENROUTER_API_KEY": "sk-or-test"})  # also exported into os.environ
    monkeypatch.setenv("OTHER_SECRET", "s")
    run_dir = tmp_path / "home" / "studies" / "x" / "runs" / "r1"
    run_dir.mkdir(parents=True)
    seen: list[dict] = []

    def fake_run(argv, **kwargs):
        seen.append(kwargs["env"])
        return type("Done", (), {"stdout": "4242\n", "stderr": ""})()

    monkeypatch.setattr(detach.subprocess, "run", fake_run)  # the launcher runs in detach.spawn_detached
    jobs._launch(home, run_dir.parent.parent, run_dir, [], with_keys=False)
    jobs._launch(home, run_dir.parent.parent, run_dir, [], with_keys=True)
    assert "OPENROUTER_API_KEY" not in seen[0] and "OTHER_SECRET" not in seen[0]
    assert seen[1]["OPENROUTER_API_KEY"] == "sk-or-test" and "OTHER_SECRET" not in seen[1]
    assert seen[0]["PYTHONIOENCODING"] == "utf-8" and "PATH" in seen[0]


# ---------------------------------------------------------------------------
# campaigns: the home card between windows, the time left of a resumed session
# ---------------------------------------------------------------------------


def test_home_reads_a_finished_runs_event_log_once_however_often_it_asks(tmp_path, monkeypatch):
    from evolvekit.app import tries
    from evolvekit.harness.study import load_study
    from evolvekit.status import build_status
    from test_per_group import _with_more, per_group_run
    from test_verdict import _searched

    kinds, run_dir = per_group_run(tmp_path / "kinds", {"small": ("use", 2), "large": ("keep", 2)})
    for name in ("small", "large"):
        _with_more(run_dir / "groups" / name)
    studies = [kinds, *(_searched(tmp_path / str(n))[0] for n in range(4))]
    read: list[str] = []
    lines = tries._lines
    monkeypatch.setattr(tries, "_lines", lambda path: read.append(str(path)) or lines(path))

    def home() -> list[dict]:
        return [jobs.state_line(root, load_study(root), build_status) for root in studies]

    first = home()
    assert home() == first and all(card["verdict"]["decision"] == "keep" for card in first)
    logs = [path for path in read if path.endswith("events.jsonl")]
    assert len(logs) == len(set(logs))


def test_a_finished_cards_verdict_follows_its_run(tmp_path):
    from evolvekit.harness.study import load_study
    from evolvekit.status import build_status
    from test_verdict import _edit, _searched

    root, run = _searched(tmp_path)
    run_dir = root / "runs" / run

    def verdict() -> dict:
        return jobs.state_line(root, load_study(root), build_status)["verdict"]

    assert "how_it_ran" not in verdict()
    _edit(run_dir / "job.json", lambda job: job["search"].update(generations=2, stop_reason="stopped on request"))
    how = verdict()["how_it_ran"]
    assert how.startswith("Ran 2 of the 3 planned rounds (")
    rows = (run_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
    (run_dir / "runs.jsonl").write_text("".join(rows[:-1]), encoding="utf-8")
    assert verdict()["how_it_ran"] != how, "one combination fewer"


def test_a_finished_cards_verdict_is_made_again_when_what_names_its_measures_changes(tmp_path):
    """A run from before runs kept their own study reads the study's, and the harness reads its templates too."""
    from test_verdict import _searched

    root, run = _searched(tmp_path)
    run_dir = root / "runs" / run
    key = jobs._card_key(root, run_dir, jobs.phase(run_dir))
    for path in (root / "study.yaml", root / "harness" / "harness.yaml", root / "harness" / "templates" / "more.yaml"):
        path.parent.mkdir(exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write("# more\n")
        before, key = key, jobs._card_key(root, run_dir, jobs.phase(run_dir))
        assert key != before, path.name


def test_home_card_campaign_line(tmp_path):
    from campaign_helpers import campaign_study, local, write_run

    from evolvekit.app import scheduler
    from evolvekit.harness.study import load_study

    home, root = campaign_study(tmp_path)
    state = jobs.state_line(root, load_study(root), now=local("2026-11-13 18:00"))
    assert state["kind"] == "campaign" and state["line"] == "campaign · next window Sat 00:00"
    assert state["campaign"]["next"] == local("2026-11-14 00:00").isoformat()
    write_run(root, "r1", "stopped", generations=2, planned=6)
    scheduler.arm(root, now=local("2026-11-13 18:00"))
    campaign = json.loads((root / scheduler.CAMPAIGN).read_text(encoding="utf-8"))
    campaign["stopped_by_window"] = "r1"
    (root / scheduler.CAMPAIGN).write_text(json.dumps(campaign), encoding="utf-8")
    assert jobs.state_line(root, load_study(root), now=local("2026-11-16 08:00"))["kind"] == "campaign", \
        "a window's stop is not 'stopped' on Home"


def test_a_campaign_card_keeps_other_kinds_with_its_line(tmp_path):
    from campaign_helpers import campaign_study, local, write_run

    from evolvekit.app import scheduler
    from evolvekit.harness.study import load_study

    home, root = campaign_study(tmp_path)
    write_run(root, "r1", "stopped", generations=2, planned=6)
    state = jobs.state_line(root, load_study(root), now=local("2026-11-13 18:00"))
    assert state["kind"] == "stopped", "not stopped by a window: the card says stopped"
    assert state["campaign"]["line"] == "Campaign · next window Sat 00:00"
    (root / scheduler.CAMPAIGN).unlink()
    shutil.rmtree(root / "runs")
    state = jobs.state_line(root, load_study(root), now=local("2026-11-13 18:00"))
    assert state["kind"] == "draft" and state["campaign"]["state"] == "draft", "a schedule alone starts nothing"


def test_a_resumed_campaign_session_says_its_own_time_left(tmp_path):
    from campaign_helpers import campaign_study, local, write_run

    from evolvekit.harness.study import load_study

    home, root = campaign_study(tmp_path, windows=({"days": ["sat"], "from": "00:00", "to": "06:00"},))
    run_dir = write_run(root, "r1", "search", alive=True, max_hours=1.0, used_s=1800)
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    job.update(started_at="2026-11-07T00:00:00+01:00", resumed_at=local("2026-11-14 05:50").isoformat())
    job["plan"]["final_check_s"] = 120.0
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    status = jobs.status(root, "r1", lambda d: {}, now=local("2026-11-14 05:50"))
    assert status["time"]["left_s"] == pytest.approx(600, abs=5), "the window's 10 min, not 0 from a week-old start"
    card = jobs.state_line(root, load_study(root), now=local("2026-11-14 05:50"))
    assert card["kind"] == "running" and card["left_s"] == pytest.approx(600, abs=5) and "10 min left" in card["line"]
    outside = jobs.status(root, "r1", lambda d: {}, now=local("2026-11-14 08:00"))
    assert outside["time"]["left_s"] == pytest.approx(1800 + 120, abs=5), \
        "outside a window: the search time left and, since the page has one end, the final check"


def test_the_goal_of_a_trade_off_is_its_first_measure_and_says_both(tmp_path):
    harness = load_harness(write_toy_harness(tmp_path / "toy"))
    study = Study.parse(_with(goal={"measures": [{"kpi": "picked_count", "direction": "higher"},
                                                 {"kpi": "total", "direction": "lower"}]}))
    assert jobs._goal(study, harness) == {
        "kpi": "picked_count", "direction": "higher", "first": "items picked", "tradeoff": True,
        "says": "items picked and total", "label": "Items picked and total"}
    study.measures.append(GoalMeasure("heavy", "lower"))
    assert jobs._goal(study, harness)["says"] == "items picked, total and weight of the heavy items"
    study.measures[2] = GoalMeasure("gone", "lower")
    assert jobs._goal(study, harness)["says"] == "items picked, total and gone", "a measure that went says its name"
    one = Study.parse(_with(goal={"levels": [{"kpi": "total", "direction": "lower"}]}))
    assert jobs._goal(one, harness) == {"kpi": "total", "says": "total", "label": "Total", "direction": "lower"}


def _progress(ids, **best):
    """`progress` of a status document with a trade-off between cost and deliveries per hour (lateness: 0 at the start)."""
    measures = {"cost": ("Cost", "lower", "%"), "speed": ("deliveries per hour", "higher", "%"), "late": ("lateness", "lower", "h")}
    return {"baseline": {"id": "s"}, "tradeoff": {
        "available": True, "why": "", "curve": len(ids), "ids": ids,
        "measures": [{"kpi": kpi, "says": measures[kpi][0], "direction": measures[kpi][1], "unit": measures[kpi][2]} for kpi in best],
        "best": {kpi: {"id": "a", "gain": gain, "gain_pct": pct} for kpi, (gain, pct) in best.items()}}}


SAID = ("the starting point (Toy's own defaults)", "on the 2 cases the search learns from (one run each)")


@pytest.mark.parametrize("progress, finished, line", [
    (_progress(["s", "a", "b"], cost=(2.0, 2.0), speed=(4.06, 4.06)), False,
     "So far 2 combinations no other beats on every measure: cost up to 2.0 % lower, deliveries per hour up to 4.1 % higher than "
     f"{SAID[0]}, {SAID[1]}. No point has been checked."),
    (_progress(["a"], cost=(2.0, 2.0), speed=(0.0, 0.0)), True,
     f"The search found 1 combination no other beats on every measure: cost up to 2.0 % lower than {SAID[0]}, {SAID[1]}; "
     "none is higher on deliveries per hour. No point has been checked."),
    (_progress(["a"], cost=(-1.0, -1.0), speed=(-3.0, -3.0)), True,
     "The search found 1 combination no other beats on every measure: none is lower on cost or higher on deliveries per hour "
     f"than {SAID[0]}, {SAID[1]}. No point has been checked."),
    (_progress(["a"], late=(0.25, None), cost=(0.03, 0.03)), True,
     "The search found 1 combination no other beats on every measure: lateness up to 0.25 h lower, cost less than 0.1 % lower than "
     f"{SAID[0]}, {SAID[1]}. No point has been checked."),
    (_progress(["s"], cost=(0.0, 0.0)), False, "Nothing on the trade-off yet."),
    (_progress(["s"], cost=(0.0, 0.0)), True,
     f"The search found no combination on the trade-off besides {SAID[0]}. No point has been checked."),
    (_progress(["a"], late=(1234.5, None), cost=(2.0, 2.0)), False,
     "So far 1 combination no other beats on every measure: lateness up to 1,234.5 h lower, cost up to 2.0 % lower than "
     f"{SAID[0]}, {SAID[1]}. No point has been checked."),
    (_progress(["a"], late=(2e-7, None)), False,
     "So far 1 combination no other beats on every measure: lateness less than 0.0001 h lower than "
     f"{SAID[0]}, {SAID[1]}. No point has been checked."),
    ({}, False, "Nothing on the trade-off yet."),
    ({}, True, "Nothing on the trade-off."),
    ({"tradeoff": {"available": False, "why": "the run ended before the starting point had finished the full cases"}}, True,
     "Nothing on the trade-off: the run ended before the starting point had finished the full cases."),
])
def test_what_is_on_a_trade_off_in_words(progress, finished, line):
    assert jobs._tradeoff_line(progress, *SAID, finished, {}) == line
    assert not {"better", "use", "best"} & set(line.replace(",", "").split())


def test_a_combination_that_gave_up_too_much_broke_no_guardrail():
    broke, gave = {"gated": "guardrail_violation 1 > 0"}, {"gated": "gives up more than 8 % on Waiting on site"}
    assert jobs._gated_line([{"gated": None}]) == ""
    assert jobs._gated_line([broke]) == "1 combination broke a rule and does not count."
    assert jobs._gated_line([broke, broke, gave]) == ("2 combinations broke a rule and do not count. "
                                                      "1 combination gave up too much on waiting on site and does not count.")
    assert jobs._gated_line([gave, {"gated": "gives up more than 3 on Cost"}, gave]) == (
        "3 combinations gave up too much on waiting on site or cost and do not count.")


# -- a pick of a trade-off, through the API and the app's process (task 8 of plan v2-1c) -------------------------

from evolvekit.app import job as job_process  # noqa: E402
from evolvekit.harness import picks  # noqa: E402
from evolvekit.status import build_status  # noqa: E402
from test_picks import ran, snapshot  # noqa: E402,F401  (a fixture)
from test_picks_run import USE, a_root, points, set_to, world  # noqa: E402,F401  (a fixture)

TOY = "toy-depot"
BODY = {"gain": ["total"], "may_lose": {"picked_count": "3 %"}}


@pytest.fixture
def toy(ran, tmp_path):  # noqa: F811 - `ran` is the imported fixture
    """The study `toy-depot` of a home, finished, with a run of two measures and three held-back cases."""
    return a_root(ran, tmp_path)


@pytest.fixture
def toy_app(toy):
    """The app on the home of a finished study of two measures with three held-back cases."""
    server = AppServer(toy.parents[1], port=0)
    server.start()
    yield server
    server.stop()


def launched_here(monkeypatch) -> list[list[str]]:
    """`jobs._launch` as the process it starts, run in this one (`job.py` with its arguments); what it was told."""
    launched: list[list[str]] = []

    def launch(home, toy, run_dir, extra, **_how):
        launched.append(extra)
        job_process.main([str(toy), run_dir.name, *extra])
        return 4242

    monkeypatch.setattr(jobs, "_launch", launch)
    return launched


def home_of(toy: Path):
    from evolvekit.app.store import Home

    return Home(toy.parents[1])


def ledger_and_job(toy: Path) -> tuple[bytes | None, bytes]:
    ledger = toy / "picks.json"
    return ledger.read_bytes() if ledger.exists() else None, (toy / "runs" / "r1" / "job.json").read_bytes()


def test_the_plan_of_a_pick_is_asked_for_and_spends_nothing(toy_app, toy):
    point = points(toy)[0]
    before = snapshot(toy)
    status, plan = call(toy_app, "GET", f"/api/studies/{TOY}/pick?run=r1&id={point}")
    assert status == 200, plan
    assert plan == json.loads(json.dumps(jobs.pick_plan(toy, "r1", point)))
    assert plan["id"] == point and plan["pick"] == {"n": 1, "ordinal": 1, "allowed": 3, "finishes": False}
    assert call(toy_app, "GET", f"/api/studies/{TOY}/pick?id={point}")[1] == plan, "the latest run by default"
    start = json.loads((toy / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))["start"]["id"]
    assert call(toy_app, "GET", f"/api/studies/{TOY}/pick?run=r1&id=c-none") == (
        404, {"error": "this run has no point c-none"})
    assert call(toy_app, "GET", f"/api/studies/{TOY}/pick?run=r9&id={point}")[0] == 404
    assert call(toy_app, "GET", f"/api/studies/{TOY}/pick?run=r1&id={start}") == (409, {"error": "that is the starting point"})
    assert call(toy_app, "GET", f"/api/studies/{TOY}/pick?run=r1")[0] == 400
    assert call(toy_app, "GET", f"/api/studies/nobody/pick?id={point}")[0] == 404
    assert snapshot(toy) == before


def test_a_pick_is_launched_and_checked_by_the_app_s_process(toy_app, toy, world, monkeypatch):  # noqa: F811
    set_to(world, USE)
    launched = launched_here(monkeypatch)
    point = points(toy)[0]
    status, answer = call(toy_app, "POST", f"/api/studies/{TOY}/pick", {"run": "r1", "id": point, **BODY})
    assert (status, answer) == (200, {"run": "r1", "pick": 1})
    assert launched == [["--pick", point, "--gain=total", "--may-lose=picked_count=3 %"]]
    entry, = picks.entries(toy)
    assert (entry["n"], entry["id"], entry["state"], entry["decision"]) == (1, point, "done", "use")
    assert entry["roles"] == {"total": {"role": "must_gain", "value": None, "relative": True},
                              "picked_count": {"role": "may_lose", "value": 0.03, "relative": True}}
    before = snapshot(toy)
    status, said = call(toy_app, "POST", f"/api/studies/{TOY}/pick", {"id": point, **BODY})
    assert (status, said) == (409, {"error": "pick 1 checked that point with these roles"}) and snapshot(toy) == before


def test_a_pick_of_the_api_may_report_a_measure(toy_app, toy, world, monkeypatch):  # noqa: F811
    set_to(world, USE)
    launched = launched_here(monkeypatch)
    point = points(toy)[0]
    status, answer = call(toy_app, "POST", f"/api/studies/{TOY}/pick", {"run": "r1", "id": point, "gain": ["total"],
                                                                        "report": ["picked_count"]})
    assert (status, answer) == (200, {"run": "r1", "pick": 1})
    assert launched == [["--pick", point, "--gain=total", "--report=picked_count"]]
    assert picks.entries(toy)[0]["roles"]["picked_count"]["role"] == "report"
    assert call(toy_app, "POST", f"/api/studies/{TOY}/pick", {"id": point, "report": "picked_count"})[0] == 400


@pytest.mark.parametrize("body, status", [
    ({}, 400), ({"id": 3}, 400), ({"id": "P", "gain": "total"}, 400), ({"id": "P", "may_lose": ["picked_count"]}, 400),
    ({"id": "P", "may_lose": {"picked_count": True}}, 400), ({"id": "P", "goal": 2}, 400),
    ({"id": "P", "goal": "../elsewhere.yaml"}, 404), ({"id": "P", "goal": "no-such-goal.yaml"}, 409),
    ({"id": "P", "run": "r9"}, 404), ({"id": "c-none"}, 404),
])
def test_a_pick_the_api_refuses_spends_nothing(toy_app, toy, monkeypatch, body, status):
    monkeypatch.setattr(jobs, "_launch", lambda *a, **k: pytest.fail("nothing is launched"))
    body = {k: points(toy)[0] if v == "P" else v for k, v in body.items()}
    before = snapshot(toy)
    answer = call(toy_app, "POST", f"/api/studies/{TOY}/pick", body)
    assert answer[0] == status and "\n" not in answer[1]["error"], answer
    said = {"r9": "there is no run 'r9' in this study", "c-none": "this run has no point c-none",
            "../elsewhere.yaml": "not a file of this study"}
    asked = body.get("run") or body.get("goal") or body.get("id")
    assert answer[1]["error"] == said.get(asked, answer[1]["error"])
    assert snapshot(toy) == before


def test_a_pick_waits_for_no_other_study(toy_app, toy, monkeypatch):
    monkeypatch.setattr(jobs, "_launch", lambda *a, **k: pytest.fail("nothing is launched"))
    monkeypatch.setattr(jobs, "active_run", lambda home: ("other", "20260101-000000"))
    before = snapshot(toy)
    status, said = call(toy_app, "POST", f"/api/studies/{TOY}/pick", {"id": points(toy)[0], **BODY})
    assert (status, said) == (409, {"error": "'other' is running: continue this one when it has finished"})
    assert snapshot(toy) == before


def test_a_launch_that_raced_is_refused_by_the_process_and_leaves_job_json_as_it_was(toy, world, monkeypatch):  # noqa: F811
    set_to(world, USE)
    point, other = points(toy)[:2]
    found = []

    def raced(home, toy, run_dir, extra, **_how):
        with picks.study_lock(toy):  # another session declared a pick between the plan and the process
            picks.declare(toy, run_dir, picks.plan_pick(toy, "r1", other, **{"gain": ["total"],
                                                                                  "may_lose": {"picked_count": "3 %"}}),
                          by="person")
        before = ledger_and_job(toy)
        found.append((job_process.main([str(toy), run_dir.name, *extra]), ledger_and_job(toy) == before))
        return 4242

    monkeypatch.setattr(jobs, "_launch", raced)
    assert jobs.pick(home_of(toy), toy, "r1", point, gain=["total"], may_lose={"picked_count": "3 %"}) == {
        "run": "r1", "pick": 1}
    assert found == [(1, True)]
    assert [e["id"] for e in picks.entries(toy)] == [other] and not (toy / "picks.lock").exists()


def test_a_pick_whose_check_was_not_finished_is_the_final_check_s(toy, world, monkeypatch):  # noqa: F811
    set_to(world, USE)
    point = points(toy)[0]
    with picks.study_lock(toy):
        picks.declare(toy, toy / "runs" / "r1", picks.plan_pick(toy, "r1", point, gain=["total"],
                                                                  may_lose={"picked_count": "3 %"}), by="person")
    assert jobs.status(toy, "r1", build_status)["can_check"] is True
    launched = launched_here(monkeypatch)
    with pytest.raises(jobs.AppError) as said:
        jobs.resume_final_check(home_of(toy), toy, "r1", seeds=6)
    assert (said.value.status, str(said.value)) == (400, "a pick's runs per case are fixed by the study") and not launched
    assert jobs.resume_final_check(home_of(toy), toy, "r1") == {"run": "r1"} and launched == [["--check"]]
    entry, = picks.entries(toy)
    assert (entry["state"], entry["decision"]) == ("done", "use")
    assert jobs.status(toy, "r1", build_status)["can_check"] is False
    with pytest.raises(jobs.AppError, match="every pick of run r1 is finished, so no check of it is waiting") as said:
        jobs.resume_final_check(home_of(toy), toy, "r1")
    assert said.value.status == 409


def test_a_torn_ledger_finishes_no_check(toy, monkeypatch):
    monkeypatch.setattr(jobs, "_launch", lambda *a, **k: pytest.fail("nothing is launched"))
    (toy / "picks.json").write_text("{", encoding="utf-8")
    with pytest.raises(jobs.AppError, match="picks.json cannot be read") as said:
        jobs.resume_final_check(home_of(toy), toy, "r1")
    assert said.value.status == 409
    with pytest.raises(jobs.RefusedPick, match="picks.json cannot be read") as said:
        jobs.pick(home_of(toy), toy, "r1", points(toy)[0])
    assert said.value.status == 409


def test_the_next_study_starts_from_the_standing_pick(toy, world, monkeypatch):  # noqa: F811
    from evolvekit.app.store import Home
    from evolvekit.harness.study import load_study

    set_to(world, USE)
    launched_here(monkeypatch)
    home = Home(toy.parents[1])
    with pytest.raises(jobs.AppError, match="no combination has been chosen yet"):
        jobs.next_study(home, toy, "r1")
    point = points(toy)[0]
    jobs.pick(home, toy, "r1", point, gain=["total"], may_lose={"picked_count": "3 %"})
    settings = picks.answer(toy, "r1")["settings"]
    own = home.create_study  # the toy harness is the study's own, not one of the library's
    monkeypatch.setattr(home, "create_study", lambda harness, template, name: own(harness, template, name,
                                                                                  folder=toy / "harness"))
    slug = jobs.next_study(home, toy, "r1", "Toy depot, next")
    tuned = {k: v for k, v in settings.items() if k in load_study(toy).tuned_settings()}
    started = json.loads((home.study_root(slug) / "inputs" / "start-settings.json").read_text(encoding="utf-8"))
    assert tuned and {k: started[k] for k in tuned} == tuned, "the toy harness takes its starting settings as a file"


@pytest.mark.parametrize("ledger", [None, "{"], ids=["missing", "torn"])
def test_the_settings_file_of_the_standing_pick_is_there_without_the_ledger(toy, world, monkeypatch, ledger):  # noqa: F811
    """The page offers the standing pick's settings file from `job.json` (`final.pick`), whether or not picks.json
    can be read: the download takes that pick's settings too, and is the same file (issue 110)."""
    set_to(world, USE)
    launched_here(monkeypatch)
    jobs.pick(home_of(toy), toy, "r1", points(toy)[0], gain=["total"], may_lose={"picked_count": "3 %"})
    offered = [d["name"] for d in jobs.results(toy, "r1", build_status)["downloads"]]
    assert "settings_json" in offered
    with_ledger = jobs.download(toy, "r1", "settings_json", build_status)
    assert json.loads(with_ledger[0]) and picks.answer(toy, "r1") is not None
    if ledger is None:
        (toy / "picks.json").unlink()
    else:
        (toy / "picks.json").write_text(ledger, encoding="utf-8")
    assert picks.answer(toy, "r1") is None
    assert "settings_json" in [d["name"] for d in jobs.results(toy, "r1", build_status)["downloads"]], "still offered"
    assert jobs.download(toy, "r1", "settings_json", build_status) == with_ledger


def test_a_trade_off_without_a_checked_pick_has_no_settings_file(toy):
    with pytest.raises(jobs.AppError, match="no combination has been chosen yet") as said:
        jobs.download(toy, "r1", "settings_json", build_status)
    assert said.value.status == 409


# -- fix round 1 ---------------------------------------------------------------------------------------------------

ASKED = {"gain": ["total"], "may_lose": {"picked_count": "3 %"}}


def declared(toy: Path, point: str) -> dict:
    """A pick of `point` recorded and not checked, as a process that died before its first run leaves it."""
    with picks.study_lock(toy):
        return picks.declare(toy, toy / "runs" / "r1", picks.plan_pick(toy, "r1", point, **ASKED), by="person")


def test_of_two_sessions_that_launch_a_pick_at_once_the_second_is_refused(toy, monkeypatch):
    point, other = points(toy)[:2]
    launched, second = [], []
    own = jobs.running

    def running(root):  # the first session is between its question and its launch
        if not second:
            with pytest.raises(jobs.AppError) as said:
                jobs.pick(home_of(toy), toy, "r1", other, **ASKED)
            second.append((said.value.status, str(said.value)))
        return own(root)

    monkeypatch.setattr(jobs, "running", running)
    monkeypatch.setattr(jobs, "_launch", lambda home, root, run_dir, extra, **how: launched.append(extra) or 4242)
    assert jobs.pick(home_of(toy), toy, "r1", point, **ASKED) == {"run": "r1", "pick": 1}
    assert second == [(409, "another check of this study is being started; wait for it (evolvekit study wait toy-depot)")]
    assert [extra[1] for extra in launched] == [point] and not (toy / jobs.PICK_CLAIM).exists()


def test_a_claim_left_by_a_session_that_died_is_taken_over(toy, monkeypatch):
    import os

    monkeypatch.setattr(jobs, "_launch", lambda *a, **k: 4242)
    claim = toy / jobs.PICK_CLAIM
    claim.write_text("{}", encoding="utf-8")
    with pytest.raises(jobs.AppError, match="another check of this study is being started"):
        jobs.pick(home_of(toy), toy, "r1", points(toy)[0], **ASKED)
    old = claim.stat().st_mtime - 2 * jobs.LAUNCH_SLACK_S
    os.utime(claim, (old, old))
    assert jobs.pick(home_of(toy), toy, "r1", points(toy)[0], **ASKED)["pick"] == 1 and not claim.exists()


def test_two_takeovers_of_a_stale_claim_at_once_leave_one_holder(tmp_path, monkeypatch):
    """Two sessions both find the claim of a session that died. The second one to take it away does so only after
    the first holds its new claim: it must put that one back and be refused, not hold a claim too (issue 112)."""
    import os
    import threading

    claim = tmp_path / jobs.PICK_CLAIM
    claim.write_text("{}", encoding="utf-8")
    old = claim.stat().st_mtime - 2 * jobs.LAUNCH_SLACK_S
    os.utime(claim, (old, old))
    judged, entered, release, guard = threading.Barrier(2), threading.Event(), threading.Event(), threading.Lock()
    seen, takers, inside, holders, refused = set(), [], set(), [], []
    stat, unlink, rename = Path.stat, Path.unlink, os.rename

    def both_judge(self, *args, **kwargs):  # each session's first look at the claim's age: of the stale one, together
        found, me = stat(self, *args, **kwargs), threading.get_ident()
        if self == claim and me not in seen:
            seen.add(me)
            try:
                judged.wait(5)
            except threading.BrokenBarrierError:
                pass
        return found

    def second_waits() -> None:  # who takes the claim away second does so once the first holds its new one
        me = threading.get_ident()
        with guard:
            takers.append(me)
            waits = takers[0] != me and me not in inside
        if waits:
            entered.wait(5)

    def session() -> None:
        try:
            with jobs._pick_claim(tmp_path):
                with guard:
                    inside.add(threading.get_ident())
                    holders.append(claim.read_text(encoding="utf-8"))
                entered.set()
                release.wait(10)
        except jobs.AppError as exc:
            refused.append(exc.status)

    monkeypatch.setattr(Path, "stat", both_judge)
    monkeypatch.setattr(Path, "unlink", lambda self, *a, **k: (second_waits() if self == claim else None, unlink(self, *a, **k))[1])
    monkeypatch.setattr(os, "rename", lambda src, *a, **k: (second_waits() if Path(src) == claim else None, rename(src, *a, **k))[1])
    sessions = [threading.Thread(target=session) for _ in range(2)]
    for each in sessions:
        each.start()
    deadline = time.monotonic() + 20
    while len(holders) + len(refused) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        assert (len(holders), refused) == (1, [409]), "one session launches, the other is told to wait"
        assert claim.read_text(encoding="utf-8") == holders[0], "the claim is the holder's own"
    finally:
        release.set()
        for each in sessions:
            each.join(10)
    assert not claim.exists() and not [p.name for p in tmp_path.iterdir()], "nothing is left behind"


def test_a_refused_process_puts_back_the_launch_it_replaced(toy, monkeypatch):
    """The real `_launch`, with a process that runs in this one, refused before it began: `launch.json`, the latest run
    and the run's sessions are as they were."""
    import threading

    from evolvekit.app import scheduler

    point, other = points(toy)[:2]
    run_dir = toy / "runs" / "r1"
    (run_dir / "launch.json").write_text(json.dumps({"pid": 7, "started_at": "2026-01-01T00:00:00+00:00", "launch": 1}),
                                         encoding="utf-8")
    before = (run_dir / "launch.json").read_bytes()
    threads, racing = [], picks.plan_pick(toy, "r1", other, **ASKED)

    def spawn(env, argv, root, run_dir):
        with picks.study_lock(toy):  # the race: another pick is declared before the process plans this one
            picks.declare(toy, run_dir, racing, by="person")
        for key in (jobs.LAUNCH_TOKEN, jobs.LAUNCH_PREVIOUS):
            monkeypatch.setenv(key, env[key])
        thread = threading.Thread(target=lambda: job_process.main(argv[-6:]))  # STUDY RUN --pick ID and the roles
        thread.start()
        threads.append(thread)
        return 4242

    monkeypatch.setattr(jobs, "_spawn", spawn)
    jobs.pick(home_of(toy), toy, "r1", point, **ASKED)
    threads[0].join(30)
    assert (run_dir / "launch.json").read_bytes() == before and scheduler.session_of(run_dir) == 1
    assert [e["id"] for e in picks.entries(toy)] == [other]


def test_a_pick_finished_meanwhile_is_not_finished_again(toy, world, monkeypatch):  # noqa: F811
    from evolvekit.harness.execute import final_check

    set_to(world, USE)
    point = points(toy)[0]
    declared(toy, point)
    found = []

    def launch(home, root, run_dir, extra, **_how):
        final_check(root, "r1", log=lambda _m: None)  # the app's final check finished it first
        before = ledger_and_job(root)
        found.append((extra, job_process.main([str(root), run_dir.name, *extra]), ledger_and_job(root) == before))
        return 4242

    monkeypatch.setattr(jobs, "_launch", launch)
    jobs.pick(home_of(toy), toy, "r1", point)
    assert found == [(["--pick", point, "--finish", "1"], 1, True)]


def test_a_torn_ledger_says_so_to_the_next_study(toy):
    (toy / "picks.json").write_text("{", encoding="utf-8")
    with pytest.raises(jobs.AppError, match="toy-depot/picks.json cannot be read") as said:
        jobs.next_study(home_of(toy), toy, "r1")
    assert said.value.status == 409


def test_the_plan_of_a_pick_to_finish_is_the_plan_it_was_declared_with(toy):
    point = points(toy)[0]
    plan = picks.plan_pick(toy, "r1", point, **ASKED)
    declared(toy, point)
    again = jobs.pick_plan(toy, "r1", point)
    expected = json.loads(json.dumps(plan.to_json()))
    assert again["pick"] == {"n": 1, "ordinal": 1, "allowed": 3, "finishes": True}
    assert {k: v for k, v in again.items() if k not in ("pick", "prefilled", "notes")} == {
        k: v for k, v in expected.items() if k not in ("prefilled", "notes")}
    assert again["prefilled"] == again["roles"] and again["notes"] == [], "its roles are no longer changed"


# -- fix round 2 ---------------------------------------------------------------------------------------------------


def test_the_final_check_of_a_pick_is_launched_under_the_study_s_claim(toy, monkeypatch):
    monkeypatch.setattr(jobs, "_launch", lambda *a, **k: pytest.fail("nothing is launched"))
    declared(toy, points(toy)[0])
    (toy / jobs.PICK_CLAIM).write_text("{}", encoding="utf-8")  # another session is launching a pick
    with pytest.raises(jobs.AppError) as said:
        jobs.resume_final_check(home_of(toy), toy, "r1")
    assert (said.value.status, str(said.value)) == (409, jobs.LAUNCHING.format(study=TOY))
    (toy / jobs.PICK_CLAIM).unlink()
    monkeypatch.setattr(jobs, "_launch", lambda *a, **k: 4242)
    assert jobs.resume_final_check(home_of(toy), toy, "r1") == {"run": "r1"} and not (toy / jobs.PICK_CLAIM).exists()


def test_a_launch_that_cannot_be_put_back_leaves_the_refusal_said(toy, monkeypatch, capsys):
    point, other = points(toy)[:2]
    declared(toy, other)

    def held(_run_dir):
        raise PermissionError(13, "The process cannot access the file because it is being used by another process")

    monkeypatch.setattr(jobs, "put_back_launch", held)
    before = ledger_and_job(toy)
    assert job_process.main([str(toy), "r1", "--pick", point, "--gain=total"]) == 1
    err = capsys.readouterr().err
    assert err.splitlines()[0] == f"error: pick 1 ({other}) is not finished: finish its check first"
    assert "Traceback" not in err and "r1/launch.json could not be put back" in err
    assert ledger_and_job(toy) == before


# -- the final review ----------------------------------------------------------------------------------------------


def test_the_final_check_of_a_run_whose_picks_are_finished_says_so(toy, world, monkeypatch):  # noqa: F811
    """M2: "no combination has been chosen yet" is said before any pick; once every pick of the run is finished, the
    sentence that says so."""
    from evolvekit.harness.execute import ALL_FINISHED, NOT_CHOSEN, final_check

    monkeypatch.setattr(jobs, "_launch", lambda *a, **k: pytest.fail("nothing is launched"))
    with pytest.raises(jobs.AppError) as said:
        jobs.resume_final_check(home_of(toy), toy, "r1")
    assert (said.value.status, str(said.value)) == (409, NOT_CHOSEN)
    set_to(world, USE)
    declared(toy, points(toy)[0])
    final_check(toy, "r1", log=lambda _m: None)  # the pick is finished
    with pytest.raises(jobs.AppError) as said:
        jobs.resume_final_check(home_of(toy), toy, "r1")
    assert (said.value.status, str(said.value)) == (409, ALL_FINISHED.format(run="r1"))


def test_the_final_check_of_a_pick_is_launched_to_put_back_its_launch_when_refused(toy, monkeypatch):
    """M3b: a `--check` child that refuses before it begins (the pick was finished meanwhile) leaves `launch.json` as
    it was, as a pick's own launch does."""
    found = []
    monkeypatch.setattr(jobs, "_launch", lambda *a, **how: found.append(how) or 4242)
    declared(toy, points(toy)[0])
    jobs.resume_final_check(home_of(toy), toy, "r1")
    assert found == [{"with_keys": False, "restore": True}]


def test_a_refusal_once_the_check_has_begun_leaves_its_launch_recorded(toy, monkeypatch, capsys):
    """M5: `launch.json` is put back only for a refusal before anything ran; one after the check began (its job
    written) leaves the launch, a session of the run, recorded."""
    from evolvekit.harness.execute import Job, read_job

    put_back = []
    monkeypatch.setattr(jobs, "put_back_launch", lambda run_dir: put_back.append(run_dir) or True)

    def began_then_refused(root, run, plan, **how):
        run_dir = root / "runs" / run
        Job.resume(run_dir, read_job(run_dir), "check").finish("failed", error="PickRefused: the lock was taken away")
        raise picks.PickRefused("the lock of this study was taken away")

    monkeypatch.setattr(job_process, "check_pick", began_then_refused)
    assert job_process.main([str(toy), "r1", "--pick", points(toy)[0], "--gain=total"]) == 1
    assert put_back == [] and capsys.readouterr().err.startswith("error: the lock of this study was taken away")
    monkeypatch.setattr(job_process, "check_pick", lambda *a, **k: (_ for _ in ()).throw(picks.PickRefused("refused")))
    assert job_process.main([str(toy), "r1", "--pick", points(toy)[0], "--gain=total"]) == 1
    assert put_back == [toy / "runs" / "r1"], "refused before anything ran: put back"


# ---------------------------------------------------------------------------
# the settings file of one combination
# ---------------------------------------------------------------------------


def _exportable(root: Path, run_dir: Path) -> None:
    """What the harness's export reads of a run: its compiled study. The final check wrote the best's files."""
    from evolvekit.harness.compile import STUDY_RUN
    from evolvekit.harness.execute import write_exports
    from evolvekit.harness.study import load_study, save_study

    study = load_study(root)
    study.application_path = str(SOLVER)
    save_study(study, root)
    tuned = ["neighbours", "restart_after", "accept_worse", "init"]
    (run_dir / STUDY_RUN).write_text(json.dumps({"settings": {"base": {"or_opt": True}, "tuned": tuned}}), encoding="utf-8")
    write_exports(root, run_dir, {"neighbours": 11, "restart_after": 2000, "accept_worse": 0.0, "init": "nearest"})


def _files(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.rglob("*")) if p.is_file()}


def test_the_download_of_one_combinations_settings_leaves_the_runs_downloads_as_they_are(tmp_path):
    """`download/settings_json?combination=`: the file of that combination's values, by the harness's own export, and the
    exports the final check wrote are the same bytes and the same files after it. Without the parameter it is the best's."""
    from test_app_combinations import RUN, a_run, a_study, cid_of

    root = a_study(tmp_path)
    run_dir = a_run(root)
    _exportable(root, run_dir)
    before = _files(run_dir)
    assert (run_dir / "downloads" / "settings_json.json").is_file() and (run_dir / "downloads" / "values.json").is_file()
    server = AppServer(tmp_path / "home", port=0)
    server.start()
    try:
        base = f"/api/studies/{root.name}/download"
        status, body = call(server, "GET", f"{base}/settings_json?run={RUN}&combination={cid_of(5)}")
        assert status == 200 and body == {"neighbours": 8, "restart_after": 3000, "accept_worse": 0.0, "init": "random", "or_opt": True}
        assert _files(run_dir) == before, "nothing of the run was written, removed or touched"
        status, second = call(server, "GET", f"{base}/settings_json?run={RUN}&combination={cid_of(2)}")
        assert status == 200 and second["neighbours"] == 12 and _files(run_dir) == before
        assert _disposition(server, f"{base}/settings_json?run={RUN}&combination={cid_of(5)}") == f'attachment; filename="{root.name}-combination-5.json"'
        status, csv = call(server, "GET", f"{base}/combinations?run={RUN}")
        assert call(server, "GET", f"{base}/combinations?run={RUN}&combination={cid_of(5)}") == (status, csv), "the file of them all is of them all"
        status, flags = call(server, "GET", f"{base}/settings_flags?run={RUN}")
        assert status == 200 and call(server, "GET", f"{base}/settings_flags?run={RUN}&combination={cid_of(5)}") == (200, flags)
        status, best = call(server, "GET", f"{base}/settings_json?run={RUN}")
        assert status == 200 and _disposition(server, f"{base}/settings_json?run={RUN}") == f'attachment; filename="{root.name}-settings.json"'
        assert best == json.loads((run_dir / "downloads" / "settings_json.json").read_text(encoding="utf-8"))
    finally:
        server.stop()


def test_the_download_of_one_combinations_settings_says_what_it_does_not_have(tmp_path):
    """404 with a sentence: an id that is not in the run, one whose values were not kept (a repeat), a path in place of an
    id, a run without a settings file (a study of data changes alone, a code study)."""
    from dataclasses import replace

    from test_app_code import RUN as CODE_RUN
    from test_app_code import finished_code_run
    from test_app_combinations import RUN, a_run, a_study, cid_of

    from evolvekit.app import AppError
    from evolvekit.harness.study import DataChange, load_study_file, save_study

    root = a_study(tmp_path)
    run_dir = a_run(root)
    _exportable(root, run_dir)
    before = _files(run_dir)

    def said(study_root: Path, run: str, cid: str) -> str:
        with pytest.raises(AppError) as refused:
            jobs.download(study_root, run, "settings_json", lambda _d: {}, combination=cid)
        assert refused.value.status == 404
        return str(refused.value)

    assert said(root, RUN, "g009-c0099") == "there is no combination 'g009-c0099' in this run"
    assert said(root, RUN, "") == "there is no combination '' in this run"
    assert "there is no combination" in said(root, RUN, "../../study")
    assert said(root, RUN, cid_of(6)) == "the run kept no values of combination 6"
    study = load_study_file(run_dir / "study.yaml")
    save_study(replace(study, settings={}, data={"more": DataChange(lever="weights", mode="scale", low=0.9, high=1.1, start=1.0)}), run_dir)
    assert said(root, RUN, cid_of(5)) == "this run has no settings file"
    _, _, code_dir = finished_code_run(tmp_path / "code")
    save_study(replace(study, settings={}), code_dir)
    assert said(code_dir.parents[1], CODE_RUN, "c1") == "this run has no settings file"
    assert {k: v for k, v in _files(run_dir).items() if k != "study.yaml"} == {k: v for k, v in before.items() if k != "study.yaml"}


def test_the_download_of_one_combinations_settings_names_its_kind_of_case(tmp_path):
    """A run per kind of case has a combination of each number in every kind."""
    from test_per_group import per_group_run

    root, run_dir = per_group_run(tmp_path, {"small": ("use", 2), "large haul": ("keep", 2)})
    for folder in (run_dir / "groups").iterdir():
        _exportable(root, folder)
    names = {}
    for group in ("small", "large haul"):
        body, _, names[group] = jobs.download(root, "r1", "settings_json", lambda _d: {}, group, combination="c1")
        assert json.loads(body)["restart_after"] == 13000
    assert names == {"small": f"{root.name}-small-combination-1.json", "large haul": f"{root.name}-large-haul-combination-1.json"}


def test_the_download_of_a_running_combinations_settings_is_of_what_its_runs_were_given(tmp_path, monkeypatch):
    """One of the round in progress, or cut off with it, has no row yet; its evaluation wrote its values."""
    from test_app_combinations import RUN, a_run, a_second_round, a_study, cid_of

    root = a_study(tmp_path)
    run_dir = a_run(root, phase="search", more_events=a_second_round(), monkeypatch=monkeypatch)
    _exportable(root, run_dir)
    written = run_dir / "work" / "candidates" / f"{cid_of(15, 2)}.params.json"
    written.parent.mkdir(parents=True)
    written.write_text(json.dumps({"neighbours": 9, "restart_after": 2000, "accept_worse": 0.0, "init": "sweep"}), encoding="utf-8")
    body, kind, name = jobs.download(root, RUN, "settings_json", lambda _d: {}, combination=cid_of(15, 2))
    assert json.loads(body)["init"] == "sweep" and kind == "application/json" and name == f"{root.name}-combination-15.json"
    with pytest.raises(jobs.AppError, match="kept no values of combination 18"):
        jobs.download(root, RUN, "settings_json", lambda _d: {}, combination=cid_of(18, 2))


# -- a pick launched for real --------------------------------------------------------------------------------------


def test_a_launched_pick_is_not_refused_by_its_own_launch(toy, monkeypatch):
    """The real `_launch`: `job.py --pick` as a detached process of its own. While it plans, its own launch is the
    run's only sign of life (`launch.json`, pending or recorded), and that is not a run that has not ended."""
    from evolvekit.lock import pid_alive

    here = str(Path(__file__).resolve().parents[1])  # the launched process starts in the study folder
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [here, os.environ.get("PYTHONPATH")])))
    run_dir = toy / "runs" / "r1"
    point = points(toy)[0]
    assert jobs.pick(home_of(toy), toy, "r1", point, **ASKED) == {"run": "r1", "pick": 1}
    pid = json.loads((run_dir / "launch.json").read_text(encoding="utf-8"))["pid"]
    # The wait ends when the process does (a few seconds on a quiet machine, a minute with every core busy);
    # the deadline is only for a process that never ends, so it is far from both.
    deadline = time.monotonic() + 600
    while pid_alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    log = (run_dir / "job.log").read_text(encoding="utf-8", errors="replace")
    assert not pid_alive(pid), log
    entries = picks.entries(toy)
    assert [(e["n"], e["id"], e["state"]) for e in entries] == [(1, point, "done")], log
    assert entries[0]["decision"], log
    assert jobs.phase(run_dir)["phase"] == "done", log
