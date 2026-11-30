"""The library of made-up studies (`made_up_studies.py`): every state gives every document the Study page reads, without
an error, and shows what its name says. The decisions and the sentences are the app's own. The documents are the
session's (`study_documents`), taken once while the running studies ran, so no test races a child."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import pytest

import made_up_studies
from evolvekit.app import combinations, jobs
from evolvekit.ledger import read_jsonl
from evolvekit.lock import pid_alive
from evolvekit.status import build_status

pytestmark = pytest.mark.slow
BUT_BIG = [state for state in made_up_studies.STATES if state != "big"]
NOTES = {"quiet": "quiet", "silent": "silent", "gone": "gone"}
PHASES = {"running": "search", "quiet": "search", "silent": "search", "gone": "failed", "queued": "queued", "check": "check",
          "failed": "failed", "stopped": "stopped", "ai-running": "search", "per-group": "search"}
DECISIONS = {"use": "use", "keep": "keep", "worse": "worse", "single": "single", "big": "keep", "levels": "use", "code": "use",
             "bakeoff": "use"}


def no_errors(state: str, run_dir: Path, given: dict) -> None:
    """What every state's documents and files must be."""
    for folder in {run_dir, run_dir / "confirm" / "final", *(p.parent for p in run_dir.glob("groups/*/events.jsonl"))}:
        if (folder / "events.jsonl").is_file():
            assert build_status(folder)["errors"] == []
    status, table = given["status"], given["combinations"]
    assert status["phase"] == PHASES.get(state, "done") and status["life"]["note"] == NOTES.get(state, "ok")
    assert given["verdict"]["decision"] == DECISIONS.get(state, "pending")
    assert len(table["rows"]) == table["counts"]["all"] == sum(n for s, n in table["counts"].items() if s != "all")
    assert all(row["why_kind"] for row in table["rows"] if row["state"] in ("out", "failed", "quick"))
    if state not in ("queued", "bakeoff"):  # neither has a search
        assert given["tries"]["available"]
        assert sum(r["runs"] for r in status["runs"]["reasons"]) == status["runs"]["failed"]
    if state != "queued":
        assert b"<html" in jobs.download(run_dir.parents[1], run_dir.name, "report", build_status)[0]


@pytest.mark.parametrize("state", BUT_BIG)
def test_every_made_up_study_gives_the_documents_without_errors(made_up_library, state):
    library, found, stderr = made_up_library
    no_errors(state, library.studies / state / "runs" / library.runs[state], found[state])
    assert stderr == "", "no key was left out for a fault (`progress._try`)"


def test_every_state_but_big_has_every_document_and_each_is_json(study_documents):
    assert list(study_documents) == BUT_BIG
    for state, given in study_documents.items():
        assert list(given) == ["study", "harness", "runs", "status", "tries", "results", "combinations", "verdict"]
        assert all(isinstance(document, dict) and json.loads(json.dumps(document, allow_nan=False)) == document
                   for document in given.values())
        assert given["study"]["slug"] == state and given["runs"]["latest"] == given["status"]["run"]
        assert given["combinations"]["run"] == given["verdict"]["run"] == given["results"]["run"] == given["status"]["run"]


def test_a_running_study_is_in_round_six_of_fourteen(study_documents):
    status = study_documents["running"]["status"]
    assert status["rounds"] == {"done": 5, "planned": 14, "current": 6}
    assert len(status["in_flight"]) == 3 and all(r["running_s"] < r["timeout_s"] for r in status["in_flight"])
    assert status["runs"]["failed"] == 4 and status["stage"]["workers"] == 3
    assert 4 * 3600 < status["time"]["left_s"] < 18 * 3600 and status["eta"]["spread_s"]
    assert {r["kind"] for r in status["runs"]["reasons"]} == {"time", "error", "rule", "twin"}


def test_a_silent_study_is_far_past_its_last_report_and_has_no_end(study_documents):
    silent, quiet = study_documents["silent"]["status"], study_documents["quiet"]["status"]
    assert silent["life"]["silent_s"] > 600 and silent["eta"]["at"] is None
    assert quiet["life"]["quiet_s"] > 600 and quiet["eta"]["at"]


def test_a_check_that_runs_has_runs_in_flight_and_no_answer(study_documents):
    status = study_documents["check"]["status"]
    assert status["stage"]["kind"] == "check" and 0 < status["stage"]["runs_done"] < status["stage"]["runs_planned"] == 80
    assert len(status["in_flight"]) == 3 and status["timeline"][-1]["state"] == "running"
    assert status["life"]["last_event_at"] and status["life"]["words"].startswith("last run done ")


@pytest.mark.parametrize("state, found, flat", [("use", 9, 5), ("keep", 10, 4)])
def test_a_finished_study_has_its_best_where_its_search_found_it_and_every_figure_of_the_answer(study_documents, state, found, flat):
    given = study_documents[state]
    verdict, table, reasons = given["verdict"], given["combinations"], given["status"]["runs"]["reasons"]
    assert verdict["found"]["line"] == f"The best was found in round {found} of 14. The last {flat} rounds found nothing better."
    assert verdict["near"]["count"] >= 1
    assert verdict["check"]["line"] == "5 held-back cases, 8 runs each, read once."
    assert verdict["range90_pct"] and verdict["chance"] and len(verdict["measures"]) == 4
    assert verdict["held_back"] == {"cases": 5, "runs_per_case": 8, "better": 4, "worse": 1, "same": 0, "failed": 0}
    assert ("why_not_search" in verdict) == (state == "keep")
    assert 14 * 3600 < verdict["elapsed_s"] < 18 * 3600
    best = next(r for r in table["rows"] if r["best"])
    assert best["round"] == found and best["checked"] == state
    assert any(r["state"] == "quick" and (r["change_pct"] or 0) > best["change_pct"] for r in table["rows"]), "a hollow dot above the line"
    assert {r["kind"] for r in reasons} == {"time", "error", "rule", "twin", "stopped", "retried"}
    assert len({r["words"] for r in reasons if r["kind"] == "error"}) == 2
    assert len(table["settings"]) == 6 and {s["type"] for s in table["settings"]} == {"int", "float", "choice", "bool"}


def test_the_study_to_keep_is_of_another_search_than_the_one_to_use(study_documents):
    """Two studies of the library beside each other never look like one that contradicts itself: another best combination
    with another figure, other counts, other failed runs."""
    use, keep = study_documents["use"], study_documents["keep"]
    def best(d):
        return next(r for r in d["combinations"]["rows"] if r["best"])
    assert best(use)["n"] != best(keep)["n"] and best(use)["settings"] != best(keep)["settings"]
    assert abs(best(use)["change_pct"] - best(keep)["change_pct"]) > 0.3
    assert use["combinations"]["counts"] != keep["combinations"]["counts"]
    assert use["status"]["ran"]["combinations"] != keep["status"]["ran"]["combinations"]
    assert use["status"]["runs"]["failed"] != keep["status"]["runs"]["failed"]
    assert [r["change_pct"] for r in use["tries"]["combinations"]] != [r["change_pct"] for r in keep["tries"]["combinations"]]


def test_the_repeats_of_how_it_ran_are_found_again_in_what_went_wrong(study_documents):
    """10 combinations repeated one already tried, and 13 were the same as another: the 3 more are of the round that the
    planned time cut off, which `how_it_ran` does not count."""
    given = study_documents["use"]
    repeated = int(re.search(r"; (\d+) of the combinations tried repeated one already tried", given["results"]["how_it_ran"])[1])
    twin = next(r for r in given["status"]["runs"]["reasons"] if r["kind"] == "twin")
    assert twin["words"] == f"{repeated} had the values of another combination, 3 more in the round that was cut off."
    assert (repeated, twin["combinations"]) == (10, 13)


def test_the_study_to_keep_has_an_earlier_run_that_says_use(study_documents):
    given = study_documents["keep"]
    runs, earlier = given["runs"]["runs"], given["study"]["state"]["earlier"]
    assert [r["decision"] for r in runs] == ["use", "keep"] and given["runs"]["latest"] == given["status"]["run"] == runs[1]["id"]
    assert given["verdict"]["decision"] == "keep"
    assert earlier["says"].startswith(f"An earlier run ({runs[0]['id']}) says use: Probably better")
    assert all(len(d["runs"]["runs"]) == 1 for state, d in study_documents.items() if state != "keep")


def test_a_study_of_one_held_back_case_and_one_that_settled_say_so(study_documents):
    assert study_documents["single"]["verdict"]["held_back"]["cases"] == 1
    settled = study_documents["worse"]["verdict"]
    assert settled["converged"]["rounds"] == 11 and settled["found"]["of"] == 11 and settled["measures"][0]["outcome"] == "worse"


def test_a_study_that_failed_has_a_long_message_and_one_that_was_stopped_keeps_its_rounds(study_documents):
    failed, stopped, gone = (study_documents[state]["status"] for state in ("failed", "stopped", "gone"))
    assert len(failed["error"]) > 250 and failed["error"].startswith("OSError: ")
    assert failed["rounds"]["done"] == failed["kept"]["rounds"] == 4
    assert stopped["kept"]["rounds"] == 6 and "stopped" in {r["kind"] for r in stopped["runs"]["reasons"]}
    assert gone["kept"]["rounds"] == 5 and gone["life"]["ended"]


def test_a_study_with_a_model_writes_changes_and_has_spent(study_documents):
    given = study_documents["ai-running"]
    assert given["status"]["writing"] == {"done": 4, "planned": 12}
    spent = given["status"]["spent"]
    assert 0 < spent["usd"] < spent["cap_usd"] and spent["tokens"] > 10_000
    assert {r["by"] for r in given["combinations"]["rows"]} == {"search", "ai"}


def test_two_goals_are_decided_on_the_second(study_documents):
    verdict = study_documents["levels"]["verdict"]
    assert verdict["numbers_from"] == {"level": 2, "kpi": "longest_leg", "unit": "percent", "deciding": True}
    assert [level.get("deciding", False) for level in verdict["levels"]] == [False, True] and len(verdict["measures"]) == 4


def test_one_kind_of_case_is_answered_and_another_held_back(study_documents):
    given = study_documents["per-group"]
    said = {name: (doc["decision"], doc["phase"]) for name, doc in given["verdict"]["groups"].items()}
    assert said == {"compact": ("keep", "done"), "scattered": ("pending", "done"), "long-haul": ("pending", "search")}
    status = given["status"]
    assert status["group"]["current"] == "long-haul" and len(status["in_flight"]) == 3
    assert status["phase"] == status["group"]["phase"] == "search" and status["timeline"][3]["state"] == "running"
    assert given["runs"]["runs"][-1]["line"].startswith("running · group 3 of 3 (long-haul)")


def test_a_study_that_changes_code_and_one_that_compares_branches_have_no_settings(study_documents):
    table, bakeoff = study_documents["code"]["combinations"], study_documents["bakeoff"]
    assert table["settings"] == [] and any((r["diff_stat"] or {}).get("added") for r in table["rows"])
    assert [c["decision"] for c in bakeoff["verdict"]["candidates"]] == ["use", "use", "worse"]
    assert bakeoff["combinations"]["rows"] == []


def test_the_big_study_has_five_hundred_combinations_of_twenty_settings(tmp_path):
    library = made_up_studies.Library(tmp_path / "home")
    library.write(["big"])
    given = made_up_studies.documents(library)["big"]
    no_errors("big", library.studies / "big" / "runs" / library.runs["big"], given)
    table = given["combinations"]
    assert table["counts"]["all"] == 500 and len(table["settings"]) == 20 and table["counts"]["running"] == 0
    assert all(table["counts"][state] > 0 for state in ("full", "quick", "failed", "out"))


def test_a_child_goes_on_with_its_run_and_ends_when_the_library_is_closed(tmp_path):
    """Two live studies at a fast pace: each gets finished runs, and still reads as running afterwards."""
    library = made_up_studies.Library(tmp_path / "home", minutes=5, pace_s=0.5)
    try:
        library.write(["running", "check"])
        for state, part in (("running", ""), ("check", "confirm/final")):
            events = library.studies / state / "runs" / library.runs[state] / part / "events.jsonl"
            first, until = len(list(read_jsonl(events))), time.monotonic() + 60
            added: list[dict] = []
            while not any(e["type"] == "eval_finished" for e in added) and time.monotonic() < until:
                time.sleep(0.2)
                added = list(read_jsonl(events))[first:]
            assert any(e["type"] == "eval_finished" and e["ok"] and e["ts"] for e in added)
            assert [e["seq"] for e in added] == list(range(first + 1, first + 1 + len(added)))
        for state, given in made_up_studies.documents(library).items():
            assert given["status"]["phase"] == PHASES[state] and given["status"]["life"]["last_event_at"]
        pids = list(library.children)
        assert pids and all(map(pid_alive, pids))
    finally:
        library.close()
    assert not any(map(pid_alive, pids)) and not (library.home / "stop").exists()


def test_the_stop_file_stays_until_every_child_has_ended(tmp_path, monkeypatch):
    """One that never ends is ended when its process is surely the child; else the file is left and it is said."""
    library, ended = made_up_studies.Library(tmp_path / "home"), []
    living, started = [True], made_up_studies.pid_started_at(os.getpid())
    monkeypatch.setattr(made_up_studies, "pid_alive", lambda pid: living[0])
    monkeypatch.setattr(made_up_studies, "pid_started_at", lambda pid: started)

    def end(pid, _signal):
        assert (library.home / "stop").exists()
        ended.append(pid)
        living[0] = False

    monkeypatch.setattr(made_up_studies.os, "kill", end)
    library.children = {4242: "another process had it before"}
    library.close(wait_s=0)
    assert ended == [], "a process that began at another time is not the child"
    library.children = {4242: started}
    library.close(wait_s=0)
    assert ended == [4242] and not (library.home / "stop").exists()
    living[0] = True
    started = None
    library.children = {4242: None}
    monkeypatch.setattr(made_up_studies.time, "monotonic", iter(range(0, 10_000, 20)).__next__)
    with pytest.raises(RuntimeError, match="4242"):
        library.close(wait_s=0)
    assert ended == [4242] and (library.home / "stop").exists()


def test_a_child_that_fails_is_said_at_once(tmp_path):
    library = made_up_studies.Library(tmp_path / "home")
    (library.home / made_up_studies.KEEPERS).mkdir()
    (library.home / made_up_studies.KEEPERS / "running.json").write_text("{}", encoding="utf-8")
    began = time.monotonic()
    with pytest.raises(SystemExit, match="the child of running did not start"):
        library.write([])
    assert time.monotonic() - began < 60 and "KeyError" in (library.home / made_up_studies.KEEPERS / "running.failed").read_text("utf-8")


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


def test_the_table_of_a_study_is_the_documents_own(made_up_library):
    library, found, _ = made_up_library
    for state in ("use", "stopped"):  # they have ended, so nothing of them moved
        assert json.loads(json.dumps(combinations.document(library.studies / state, library.runs[state]))) == found[state]["combinations"]
