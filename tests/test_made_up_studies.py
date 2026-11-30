"""The library of made-up studies (`made_up_studies.py`): every state gives every document the Study page reads, without
an error, and shows what its name says. The decisions and the sentences are the app's own."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

import made_up_studies
from evolvekit.app import combinations, jobs, tries
from evolvekit.app.verdict import build_verdict
from evolvekit.ledger import read_jsonl
from evolvekit.status import build_status

NOTES = {"quiet": "quiet", "silent": "silent", "gone": "gone"}
PHASES = {"running": "search", "quiet": "search", "silent": "search", "gone": "failed", "queued": "queued", "check": "check",
          "failed": "failed", "stopped": "stopped", "ai-running": "search", "per-group": "search"}
DECISIONS = {"use": "use", "keep": "keep", "worse": "worse", "single": "single", "big": "keep", "levels": "use", "code": "use",
             "bakeoff": "use"}


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    made = made_up_studies.Library(tmp_path_factory.mktemp("made up") / "home", minutes=10)
    try:
        made.write(list(made_up_studies.STATES))
        yield made
    finally:
        made.close()


def run_of(library, state: str) -> tuple[Path, str, Path]:
    root, run = library.studies / state, library.runs[state]
    return root, run, root / "runs" / run


def status_of(library, state: str) -> dict:
    root, run, _ = run_of(library, state)
    return jobs.status(root, run, build_status)


def rows_of(library, state: str) -> dict:
    root, run, _ = run_of(library, state)
    return combinations.document(root, run)


def verdict_of(library, state: str) -> dict:
    root, run, _ = run_of(library, state)
    return build_verdict(root, run)


@pytest.mark.parametrize("state", made_up_studies.STATES)
def test_every_made_up_study_gives_the_documents_without_errors(library, state, capfd):
    root, run, run_dir = run_of(library, state)
    for folder in {run_dir, run_dir / "confirm" / "final", *(p.parent for p in run_dir.glob("groups/*/events.jsonl"))}:
        if (folder / "events.jsonl").is_file():
            assert build_status(folder)["errors"] == []
    status, table, verdict = status_of(library, state), rows_of(library, state), verdict_of(library, state)
    assert status["phase"] == PHASES.get(state, "done") and status["life"]["note"] == NOTES.get(state, "ok")
    assert verdict["decision"] == DECISIONS.get(state, "pending")
    assert len(table["rows"]) == table["counts"]["all"] == sum(n for s, n in table["counts"].items() if s != "all")
    assert all(row["why_kind"] for row in table["rows"] if row["state"] in ("out", "failed", "quick"))
    folder = jobs._group_folder(run_dir, jobs.phase(run_dir), None)[1] if state == "per-group" else run_dir
    if state not in ("queued", "bakeoff"):  # neither has a search
        assert tries.digest(folder)["available"]
        assert sum(r["runs"] for r in status["runs"]["reasons"]) == status["runs"]["failed"]
    if state != "queued":
        assert jobs.results(root, run, build_status)["run"] == run
        assert b"<html" in jobs.download(root, run, "report", build_status)[0]
    assert "Traceback" not in capfd.readouterr().err, "no key was left out for a fault (`progress._try`)"


def test_a_running_study_is_in_round_six_of_fourteen_and_goes_on(library):
    status = status_of(library, "running")
    assert status["rounds"] == {"done": 5, "planned": 14, "current": 6}
    assert len(status["in_flight"]) == 3 and all(r["running_s"] < r["timeout_s"] for r in status["in_flight"])
    assert status["runs"]["failed"] == 4 and status["stage"]["workers"] == 3
    assert 4 * 3600 < status["time"]["left_s"] < 18 * 3600 and status["eta"]["spread_s"]
    assert {r["kind"] for r in status["runs"]["reasons"]} == {"time", "error", "rule", "twin"}
    added, before = goes_on(run_of(library, "running")[2] / "events.jsonl")
    assert [e["seq"] for e in added] == list(range(before + 1, before + 1 + len(added)))


def goes_on(events: Path) -> tuple[list[dict], int]:
    """What the child of a running study adds to its events, and how many there were: a finished run every few seconds."""
    before, until = len(list(read_jsonl(events))), time.monotonic() + 20
    while time.monotonic() < until:
        added = list(read_jsonl(events))[before:]
        if any(e["type"] == "eval_finished" and e["ok"] for e in added):
            assert all(e["ts"] and e["session"] for e in added)
            return added, before
        time.sleep(0.5)
    raise AssertionError("no run finished in 20 s")


def test_a_silent_study_is_far_past_its_last_report_and_has_no_end(library):
    status = status_of(library, "silent")
    assert status["life"]["silent_s"] > 600 and status["eta"]["at"] is None
    assert status_of(library, "quiet")["life"]["quiet_s"] > 600 and status_of(library, "quiet")["eta"]["at"]


def test_a_check_that_runs_has_runs_in_flight_and_no_answer(library):
    status = status_of(library, "check")
    assert status["stage"]["kind"] == "check" and 0 < status["stage"]["runs_done"] < status["stage"]["runs_planned"] == 80
    assert len(status["in_flight"]) == 3 and status["timeline"][-1]["state"] == "running"
    goes_on(run_of(library, "check")[2] / "confirm" / "final" / "events.jsonl")
    life = status_of(library, "check")["life"]
    assert life["last_event_at"] and life["words"].startswith("last run done ") and life["quiet_s"] < 60


@pytest.mark.parametrize("state", ["use", "keep"])
def test_a_finished_study_has_its_best_in_round_nine_and_every_figure_of_the_answer(library, state):
    verdict, table = verdict_of(library, state), rows_of(library, state)
    assert verdict["found"]["line"] == "The best was found in round 9 of 14. The last 5 rounds found nothing better."
    assert verdict["near"]["count"] >= 1
    assert verdict["check"]["line"] == "5 held-back cases, 8 runs each, read once."
    assert verdict["range90_pct"] and verdict["chance"] and len(verdict["measures"]) == 4
    assert verdict["held_back"] == {"cases": 5, "runs_per_case": 8, "better": 4, "worse": 1, "same": 0, "failed": 0}
    assert ("why_not_search" in verdict) == (state == "keep")
    assert 14 * 3600 < verdict["elapsed_s"] < 18 * 3600
    best = next(r for r in table["rows"] if r["best"])
    assert best["round"] == 9 and best["checked"] == state
    assert any(r["state"] == "quick" and (r["change_pct"] or 0) > best["change_pct"] for r in table["rows"]), "a hollow dot above the line"
    reasons = status_of(library, state)["runs"]["reasons"]
    assert {r["kind"] for r in reasons} == {"time", "error", "rule", "twin", "stopped", "retried"}
    assert len({r["words"] for r in reasons if r["kind"] == "error"}) == 2
    assert len(table["settings"]) == 6 and {s["type"] for s in table["settings"]} == {"int", "float", "choice", "bool"}


def test_a_study_of_one_held_back_case_and_one_that_settled_say_so(library):
    assert verdict_of(library, "single")["held_back"]["cases"] == 1
    settled = verdict_of(library, "worse")
    assert settled["converged"]["rounds"] == 11 and settled["found"]["of"] == 11 and settled["measures"][0]["outcome"] == "worse"


def test_a_study_that_failed_has_a_long_message_and_one_that_was_stopped_keeps_its_rounds(library):
    failed, stopped, gone = (status_of(library, state) for state in ("failed", "stopped", "gone"))
    assert len(failed["error"]) > 250 and failed["error"].startswith("OSError: ")
    assert failed["rounds"]["done"] == failed["kept"]["rounds"] == 4
    assert stopped["kept"]["rounds"] == 6 and "stopped" in {r["kind"] for r in stopped["runs"]["reasons"]}
    assert gone["kept"]["rounds"] == 5 and gone["life"]["ended"]


def test_a_study_with_a_model_writes_changes_and_has_spent(library):
    status = status_of(library, "ai-running")
    assert status["writing"]["planned"] == 12 and 4 <= status["writing"]["done"] <= 12
    assert 0 < status["spent"]["usd"] < status["spent"]["cap_usd"] and status["spent"]["tokens"] > 10_000
    assert {r["by"] for r in rows_of(library, "ai-running")["rows"]} == {"search", "ai"}


def test_the_big_study_has_five_hundred_combinations_of_twenty_settings(library):
    table = rows_of(library, "big")
    assert table["counts"]["all"] == 500 and len(table["settings"]) == 20 and table["counts"]["running"] == 0
    assert all(table["counts"][state] > 0 for state in ("full", "quick", "failed", "out"))


def test_two_goals_are_decided_on_the_second(library):
    verdict = verdict_of(library, "levels")
    assert verdict["numbers_from"] == {"level": 2, "kpi": "longest_leg", "unit": "percent", "deciding": True}
    assert [level.get("deciding", False) for level in verdict["levels"]] == [False, True] and len(verdict["measures"]) == 4


def test_one_kind_of_case_is_answered_and_another_held_back(library):
    said = {name: (doc["decision"], doc["phase"]) for name, doc in verdict_of(library, "per-group")["groups"].items()}
    assert said == {"compact": ("keep", "done"), "scattered": ("pending", "done"), "long-haul": ("pending", "search")}
    status = status_of(library, "per-group")
    assert status["group"]["current"] == "long-haul" and len(status["in_flight"]) == 3
    assert status["phase"] == status["group"]["phase"] == "search" and status["timeline"][3]["state"] == "running"
    root, _, run_dir = run_of(library, "per-group")
    assert jobs.run_line(root, None, run_dir, build_status)["line"].startswith("running · group 3 of 3 (long-haul) · round 3 of 4")


def test_a_study_that_changes_code_and_one_that_compares_branches_have_no_settings(library):
    table, verdict = rows_of(library, "code"), verdict_of(library, "bakeoff")
    assert table["settings"] == [] and any((r["diff_stat"] or {}).get("added") for r in table["rows"])
    assert [c["decision"] for c in verdict["candidates"]] == ["use", "use", "worse"] and rows_of(library, "bakeoff")["rows"] == []


def test_the_same_search_is_made_every_time(tmp_path):
    searches = []
    for name in ("one", "two"):
        tape = made_up_studies.Library(tmp_path / name).tape("levels")
        searches.append(([(round(t, 3), e["type"], e.get("candidate_id"), e.get("kpis")) for t, e in tape.events],
                         [{k: v for k, v in r.items() if k != "created_at"} for r in tape.rows]))
    assert searches[0] == searches[1]


def test_one_state_is_written_on_its_own_and_only_into_an_empty_folder(tmp_path):
    home = tmp_path / "home"
    assert made_up_studies.main([str(home), "--only", "queued"]) == 0
    assert [p.name for p in (home / "studies").iterdir()] == ["queued"]
    with pytest.raises(SystemExit, match="must be new or empty"):
        made_up_studies.main([str(home), "--only", "queued"])
