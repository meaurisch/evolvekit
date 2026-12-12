"""`evolvekit/app/combinations.py`: one row per combination of a run, and the file of them."""

from __future__ import annotations

import csv
import io
import json
import os
import re
from dataclasses import replace
from pathlib import Path

import pytest

from evolvekit.app import AppError, combinations, jobs, tries
from evolvekit.app.verdict import best_so_far
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.study import CodeVary, Constraint, Guardrail, load_study, save_study
from test_app_results import study_with_runs
from test_per_group import _run_phase, per_group_run

RUN = "20260101-000000"
T0 = "2026-01-01T00:00:00+00:00"
A, B, C = "north-south-30", "town-40", "region-60"  # the study's own order
TODAY = {"neighbours": 8, "restart_after": 2000, "accept_worse": 0.0, "init": "random"}
STAGES = [{"id": "static", "kind": "builtin-static", "final": False, "instances": []},
          {"id": "screen", "kind": "command", "final": False, "instances": [A, B]},
          {"id": "full", "kind": "command", "final": True, "instances": [A, B, C]}]
ENGINE_WORDS = re.compile(r"\b(candidate|stage|seed|gated|instance|generation|baseline|KPI)s?\b", re.I)


def at(minutes: float) -> str:
    seconds = round(minutes * 60)
    return f"2026-01-01T{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}+00:00"


def write(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(i) + "\n" for i in items), encoding="utf-8")


def add(path: Path, items: list[dict]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.writelines(json.dumps(i) + "\n" for i in items)


def run_of(cid, stage, case, value, minute, *, seed=0, attempt=0, failure=None, leg=4.0, abandoned=False):
    labels = {"candidate_id": cid, "stage": stage, "instance": case, "seed": seed, "attempt": attempt, "private": False}
    end = {"ok": True, "kpis": {"tour_length": value, "longest_leg": leg}} if failure is None else {
        "ok": False, "kpis": {}, "failure": failure, **({"abandoned": True} if abandoned else {})}
    return [{"type": "eval_started", "ts": at(minute - 1), "timeout_s": 33.0, **labels},
            {"type": "eval_finished", "ts": at(minute), **labels, **end}]


def stage_started(stage, ids, minute):
    return {"type": "stage_started", "ts": at(minute), "stage": stage, "private": False, "candidates": ids}


def bred(number, round_=1, operator="param_local", parent="g000-c0001", **more):
    return {"type": "candidate_bred", "ts": at(10), "candidate_id": cid_of(number, round_), "generation": round_,
            "operator": operator, "parent_id": parent, "ok": True, "novelty": None, "reason": None, **more}


def cid_of(number, round_=1):
    return f"g{round_:03d}-c{number:04d}"


def row(number, values=None, *, round_=1, params=None, reached=("static", "screen", "full"), **more):
    """A row as the engine writes it: `values` are the goal's on A, B, C."""
    kpis: dict = {}
    if values:
        kpis = {"tour_length": sum(100 * v / s for v, s in zip(values, (100, 200, 300))) / len(values),
                "tour_length_raw": sum(values) / len(values), "longest_leg": more.pop("leg", 4.0)}
    out = {"id": cid_of(number, round_), "generation": round_, "operator": "param_local", "parent_id": "g000-c0001",
           "params": {**TODAY, **(params or {})}, "kpis": kpis, "score": -kpis["tour_length"] if kpis else -1000.0,
           "stages_reached": list(reached), "rejected": False, "reject_reason": None, "last_failure": None,
           "competes": "full" in reached}
    return {**out, **more}


def a_study(tmp_path: Path) -> Path:
    root, _ = study_with_runs(tmp_path)
    study = load_study(root)
    save_study(replace(study, guardrails=[Guardrail("longest_leg", max=5.0)],
                       constraints=[Constraint(says="neighbours at most 20", expr="neighbours <= 20")]), root)
    return root


def start_events() -> list[dict]:
    parameters = [p.parameter.describe() for p in load_harness(Path("harnesses/demo-tour")).settings.values()
                  if p.name in TODAY]
    out = [{"type": "run_started", "ts": T0, "objective": "tour_length", "direction": "minimize",
            "parameters": parameters, "stages": STAGES},
           {"type": "generation_started", "ts": T0, "generation": 0}, stage_started("screen", ["g000-c0001"], 0)]
    out += run_of("g000-c0001", "screen", A, 100, 2) + run_of("g000-c0001", "screen", B, 200, 3, leg=3.0)
    out.append(stage_started("full", ["g000-c0001"], 3))
    for minute, (case, value) in enumerate([(A, 100), (B, 200), (C, 300)], start=5):
        out += run_of("g000-c0001", "full", case, value, minute)
    return [*out, {"type": "generation_finished", "ts": at(8), "generation": 0}]


def a_run(root: Path, *, phase: str = "done", run: str = RUN, more_events=(), more_rows=(), events=None,
          rows=None, final=None, monkeypatch=None) -> Path:
    """A run of `a_study` with one round: a combination of every state."""
    run_dir = root / "runs" / run
    run_dir.mkdir(parents=True)
    (run_dir / "study.yaml").write_bytes((root / "study.yaml").read_bytes())
    job = {"phase": phase, "pid": os.getpid(), "started_at": jobs._now().isoformat(), "plan": {"hours": 1.0, "rounds": 3}}
    if final:
        job["final"] = final
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    if monkeypatch is not None:
        monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: phase in jobs.ACTIVE)
    ids = [cid_of(n) for n in (2, 3, 4, 5, 7, 8, 9, 10, 11, 13)]
    log = start_events() + [{"type": "generation_started", "ts": at(10), "generation": 1}]
    log += [bred(n) for n in range(2, 15)] + [stage_started("screen", ids, 10)]
    for number, (a, b) in {2: (80, 160), 3: (99, 196), 7: (90, 180), 9: (99, 196), 10: (101, 203), 11: (95, 190),
                           13: (50, 100)}.items():
        log += run_of(cid_of(number), "screen", A, a, 11 + number / 10)
        log += run_of(cid_of(number), "screen", B, b, 12 + number / 10, leg=6.0 if number == 7 else 3.0)
    log += run_of(cid_of(4), "screen", A, 0, 13, failure="timeout after 33s")
    log += run_of(cid_of(4), "screen", A, 0, 14, attempt=1, failure="timeout after 33s")
    log += run_of(cid_of(5), "screen", A, 0, 13, failure="exit code 1")  # worked on its retry
    log += run_of(cid_of(5), "screen", A, 101, 14, attempt=1) + run_of(cid_of(5), "screen", B, 202, 14)
    log += run_of(cid_of(8), "screen", A, 0, 13, failure="exit code 2")
    log.append(stage_started("full", [cid_of(n) for n in (3, 5, 10, 11, 13)], 15))
    for number, values in {3: (99, 196, 291), 5: (101, 202, 303), 13: (50, 100, 150)}.items():
        for k, (case, value) in enumerate(zip((A, B, C), values)):
            log += run_of(cid_of(number), "full", case, value, 16 + k + number / 10)
    log += run_of(cid_of(10), "full", A, 103, 17) + run_of(cid_of(10), "full", B, 206, 18)
    log.append({"type": "raced_out", "ts": at(18), "candidate_id": cid_of(10), "stage": "full"})
    log += run_of(cid_of(11), "full", A, 95, 17) + run_of(cid_of(11), "full", C, 0, 19, failure="exit code 1")
    log.append({"type": "generation_finished", "ts": at(21), "generation": 1})
    log += list(more_events)
    if phase not in jobs.ACTIVE:
        log.append({"type": "run_finished", "ts": at(50)})
    screen = {"reached": ("static", "screen")}
    recorded = [
        row(1, (100, 200, 300), round_=0, operator="human-seed", parent_id=None),
        row(2, (80, 160), params={"neighbours": 12}, leg=3.0, **screen),
        row(3, (99, 196, 291), params={"neighbours": 11, "init": "nearest"}, leg=4.5, operator="big_step/rewrite"),
        row(4, reached=("static",), last_failure=f"stage screen: timeout after 33s (instance {A})\nTraceback"),
        row(5, (101, 202, 303), params={"restart_after": 3000}, parent_id=cid_of(3)),
        row(6, reached=(), params=None, rejected=True, novelty="duplicate", twin_id=cid_of(3),
            reject_reason=f"duplicate: structurally identical to {cid_of(3)}"),
        row(7, (90, 180), gated="guardrail_violation = 0.1 > 0", leg=4.5, competes=False, **screen),
        row(8, reached=("static",), last_failure=f"stage screen: exit code 2 (instance {A})\n"
                                                 'the changed case breaks the constraint "no long legs"'),
        row(9, (99, 196), rejected=True, novelty=None, behaviour_twin_id=cid_of(3),
            reject_reason=f"behavioural duplicate of {cid_of(3)} at stage screen", **screen),
        row(10, (101, 203), raced_out="raced out after 2 of 3 instances: 3.00 % behind the best candidate so far", **screen),
        row(11, (95, 190), last_failure=f"stage full: exit code 1 (instance {C})\nboom", **screen),
        row(12, reached=(), rejected=True, reject_reason="could not apply response: no code\nin the candidate",
            last_failure="could not apply response: no code\nin the candidate", operator="rewrite"),
        row(13, (50, 100, 150), competes=False, veto="holdout below the seed's -1"),
        row(14, reached=(), rejected=True, last_failure="stage static: the configuration breaks",
            reject_reason='the configuration breaks the constraint "neighbours at most 20" (`neighbours <= 20`: neighbours=25)'),
    ]
    for r in recorded:
        if r["id"] in (cid_of(6), cid_of(12), cid_of(14)):
            r["params"], r["kpis"] = None, {}
    write(run_dir / "events.jsonl", log if events is None else events)
    if rows is None or rows:
        write(run_dir / "runs.jsonl", recorded + list(more_rows) if rows is None else rows)
    return run_dir


def by_number(document: dict) -> dict[int, dict]:
    return {r["n"]: r for r in document["rows"]}


# ---------------------------------------------------------------------------
# the states and the reasons
# ---------------------------------------------------------------------------


def test_every_row_has_one_state_and_one_plain_reason(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    rows = by_number(combinations.document(root, RUN))
    said = {n: (r["state"], r["why_kind"], r["why"]) for n, r in rows.items()}
    assert said == {
        2: ("quick", "quick", "Stopped after a quick look on 2 of 3 cases: others of its round were ahead there."),
        3: ("full", None, ""),
        4: ("failed", "time", f"A run on {A} did not come back in time (2 s)."),
        5: ("full", None, ""),
        6: ("out", "twin", "The same values as combination 3."),
        7: ("out", "rule", "Broke a rule: Longest leg at most 5 km."),
        8: ("out", "rule", "Broke a rule: no long legs."),
        9: ("out", "twin", "The same result as combination 3 on every run so far."),
        10: ("quick", "quick", "Stopped after 2 of 3 cases: it was clearly behind."),
        11: ("failed", "error", f"A run on {C} ended with an error: exit code 1."),
        12: ("out", "error", "Could not be tried: could not apply response: no code."),
        13: ("out", "rule", "Kept out: worse than the starting point on the cases held out of the search."),
        14: ("out", "rule", "Broke a rule: neighbours at most 20."),
    }
    assert not [r["why"] for r in rows.values() if ENGINE_WORDS.search(r["why"])], "plain words only"


def test_the_counts_add_up_to_all(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    live = [{"type": "generation_started", "ts": at(30), "generation": 2}, bred(15, 2), bred(16, 2)]
    a_run(root, phase="search", more_events=live, monkeypatch=monkeypatch)
    document = combinations.document(root, RUN)
    counts = document["counts"]
    assert counts == {"all": 15, "running": 2, "full": 2, "quick": 2, "failed": 2, "out": 7}
    assert counts["all"] == sum(v for k, v in counts.items() if k != "all") == len(document["rows"])


def test_a_failed_run_that_worked_on_its_retry_is_not_failed(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    worked = by_number(combinations.document(root, RUN))[5]
    assert worked["state"] == "full" and worked["why"] == "" and worked["change_pct"] == pytest.approx(-1.0)
    assert worked["cases"]["failed"] == 0


def test_a_failed_row_shows_no_figure_of_an_earlier_look(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    failed = by_number(combinations.document(root, RUN))[11]
    assert failed["change_pct"] is None and failed["measures"] == {}, "what its row keeps is the quick look's"
    assert failed["cases"]["by_case"] == [{"case": A, "outcome": "lower"}, {"case": B, "outcome": None},
                                          {"case": C, "outcome": "failed"}]


def test_several_cases_that_did_not_come_back_are_counted(tmp_path):
    root = a_study(tmp_path)
    lost = row(15, reached=("static",), last_failure=f"stage screen: timeout after 33s (instance {A}, seed 0)")
    broken = row(16, reached=("static",), last_failure=f"stage screen: exit code 1 (instance {A}, seed 0)")
    events = [e for case in (A, B) for e in run_of(cid_of(15), "screen", case, 0, 14, failure="timeout after 33s")]
    events += [e for case in (A, B) for e in run_of(cid_of(16), "screen", case, 0, 14, failure="exit code 1")]
    a_run(root, more_events=events, more_rows=[lost, broken])
    rows = by_number(combinations.document(root, RUN))
    assert rows[15]["why"] == "Runs on 2 cases did not come back in time (2 s)."
    assert rows[16]["why"] == "Runs on 2 cases ended with an error: exit code 1."


def test_a_quick_look_that_timed_out_names_its_own_limit(tmp_path):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    job["plan"]["screen_time_limit_s"] = 0.5
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    assert by_number(combinations.document(root, RUN))[4]["why"] == f"A run on {A} did not come back in time (0.5 s)."


def test_the_guardrail_that_broke_is_named_among_several(tmp_path):
    root = a_study(tmp_path)
    study = load_study(root)
    rails = [Guardrail("tour_length", min=10.0), *study.guardrails]
    save_study(replace(study, guardrails=rails), root)
    a_run(root)
    assert by_number(combinations.document(root, RUN))[7]["why"] == "Broke a rule: Longest leg at most 5 km."


@pytest.mark.parametrize("text", [
    "cannot open config.json", r"no such file D:\seed\stage\instance-7.json", "stage 2: bad seed (instance 4)",
    "unexpected keyword argument 'seed'", "Baseline not found"])
def test_a_text_the_engine_did_not_write_is_shown_as_it_is(tmp_path, text):
    root = a_study(tmp_path)
    refused = row(15, reached=(), rejected=True, reject_reason=text)
    ran = row(16, reached=("static",), last_failure=f"stage screen: could not run 'x': {text} (instance {A}, seed 0)")
    a_run(root, more_rows=[refused, ran])
    rows = by_number(combinations.document(root, RUN))
    assert rows[15]["why"] == f"Could not be tried: {text}."
    assert rows[16]["why"] == f"A run on {A} ended with an error: could not run 'x': {text}."


@pytest.mark.parametrize("rule", ["Baseline load at most 5", 'at most "two" trucks', 'seed "a" (b) and "c"'])
def test_a_rule_is_shown_in_its_own_words(tmp_path, rule):
    root = a_study(tmp_path)
    static = row(15, reached=(), rejected=True,
                 reject_reason=f'the configuration breaks the constraint "{rule}" (`load <= 5`: load=7)')
    values = row(16, reached=("static",), last_failure=f"stage screen: exit code 2 (instance {A})\nTraceback\r\n"
                                                       f'the values break the constraint "{rule}"\r\n')
    unsure = row(17, reached=("static",), last_failure=f"stage screen: exit code 2 (instance {A})\n"
                                                       f'cannot check the constraint "{rule}": no such name "x"')
    plain = row(18, reached=(), rejected=True, reject_reason="the configuration breaks the constraint `seed <= 5` (seed=7)")
    a_run(root, more_rows=[static, values, unsure, plain])
    rows = by_number(combinations.document(root, RUN))
    assert [rows[n]["why"] for n in (15, 16, 17)] == [f"Broke a rule: {rule}."] * 3
    assert rows[18]["why"] == "Broke a rule: seed <= 5."


def test_a_cases_name_says_nothing_of_the_kind_of_failure(tmp_path):
    root = a_study(tmp_path)
    a_run(root, more_rows=[row(15, reached=("static",), last_failure="stage screen: exit code 1 (instance timeout exit code 2)")])
    assert by_number(combinations.document(root, RUN))[15]["why"] == "A run on timeout exit code 2 ended with an error: exit code 1."


def test_a_case_with_brackets_in_its_name_is_named_whole(tmp_path):
    root = a_study(tmp_path)
    a_run(root, more_rows=[
        row(15, reached=("static",), last_failure="stage screen: exit code 1 (instance case (1), seed 0)"),
        row(16, reached=("static",), last_failure="stage screen: timeout after 33s (instance case (1))")])
    rows = by_number(combinations.document(root, RUN))
    assert rows[15]["why"] == "A run on case (1) ended with an error: exit code 1."
    assert rows[16]["why"] == "A run on case (1) did not come back in time (2 s)."


@pytest.mark.parametrize("failure, said", [
    ("daily full-evaluation cap reached", "the day's limit on full looks was reached"),
    ("KPI 'tour_length' was nan; a KPI must be a finite number. Report a run that produced no usable value",
     "'tour_length' was nan, not a finite number"),
    ("evaluator reported no 'tour_length', which the score or a gate is computed from (evaluate.score, evaluate.gates); "
     "it reported: solve_s", "the run did not report 'tour_length'"),
    ("seed 1 reported no `x`, seed 0 reported 3", "the runs of a case reported different numbers of x")])
def test_the_engines_own_sentences_are_in_the_pages_words(tmp_path, failure, said):
    root = a_study(tmp_path)
    run_dir = a_run(root, more_rows=[row(15, reached=("static",), last_failure=f"stage full: {failure}")],
                    more_events=run_of("g000-c0001", "full", A, 0, 30, seed=9, failure=failure))
    assert by_number(combinations.document(root, RUN))[15]["why"] == f"Could not be tried: {said}."
    reason = next(r for r in combinations.reasons(combinations.core(root, run_dir, jobs.phase(run_dir)),
                                                  combinations.failed_runs(run_dir)) if said in r["words"])
    assert (reason["runs"], reason["combinations"]) == (1, 1), "one message in the runs and in the table"


def test_a_case_with_a_value_is_not_failed_because_another_run_of_it_was(tmp_path):
    root = a_study(tmp_path)
    a_run(root, more_events=run_of(cid_of(3), "full", B, 0, 30, seed=1, failure="exit code 1"))
    cases = by_number(combinations.document(root, RUN))[3]["cases"]
    assert [c["outcome"] for c in cases["by_case"]] == ["lower"] * 3 and cases["failed"] == 0


def test_an_operator_the_engine_does_not_know_names_nobody(tmp_path):
    root = a_study(tmp_path)
    names = ["mutate", "agent", "big_step/big_step", "crossover", "big_step/param_lhs"]
    a_run(root, more_rows=[row(15 + k, (98, 196, 294), operator=name) for k, name in enumerate(names)])
    rows = by_number(combinations.document(root, RUN))
    assert [rows[15 + k]["by"] for k in range(len(names))] == [None, "ai", "ai", "ai", "search"]


def test_a_twin_without_a_name_and_one_of_the_starting_point_are_said_so(tmp_path):
    root = a_study(tmp_path)
    nameless = row(15, reached=(), rejected=True, novelty="duplicate", reject_reason="duplicate")
    of_start = row(16, reached=(), rejected=True, novelty="no_op", twin_id="g000-c0001", reject_reason="no-op")
    a_run(root, more_rows=[nameless, of_start])
    rows = by_number(combinations.document(root, RUN))
    assert rows[15]["why"] == "The same values as another combination."
    assert rows[16]["why"] == "The same values as the starting point."
    assert rows[15]["same_as"] is None and rows[16]["same_as"] == {"id": "g000-c0001", "n": 1}


def test_the_row_of_the_same_values_says_whose_they_are(tmp_path):
    """`same_as`: the one whose values (or change) a repeat has; a same result is not the same values, and no other row has one."""
    root = a_study(tmp_path)
    a_run(root)
    document = combinations.document(root, RUN)
    assert {r["n"]: r["same_as"] for r in document["rows"] if r["same_as"]} == {6: {"id": cid_of(3), "n": 3}}
    assert all("same_as" in r for r in document["rows"]) and document["rows"][7]["why_kind"] == "twin"
    assert combinations.to_csv(document) == combinations.to_csv({**document, "rows": [{k: v for k, v in r.items() if k != "same_as"} for r in document["rows"]]})


def test_an_error_is_cut_to_120_characters_and_one_line(tmp_path):
    root = a_study(tmp_path)
    long = row(15, reached=(), rejected=True, reject_reason="x" * 300 + "\nmore")
    a_run(root, more_rows=[long])
    why = by_number(combinations.document(root, RUN))[15]["why"]
    assert why.startswith("Could not be tried: xxx") and len(why) == len("Could not be tried: .") + 120


# ---------------------------------------------------------------------------
# a run that goes, and one that was cut off
# ---------------------------------------------------------------------------


def a_second_round() -> list[dict]:
    """Round 2 in progress: 15 and 17 went on to the full look, 16 did not; 18 is still to start; 19 repeats 3."""
    out = [{"type": "generation_started", "ts": at(30), "generation": 2}]
    out += [bred(n, 2) for n in (15, 16, 17, 18)]
    out.append(bred(19, 2, ok=False, novelty="duplicate", reason=f"duplicate: structurally identical to {cid_of(3)}"))
    out.append(stage_started("screen", [cid_of(n, 2) for n in (15, 16, 17)], 30))
    for n in (15, 16, 17):
        out += run_of(cid_of(n, 2), "screen", A, 90, 31) + run_of(cid_of(n, 2), "screen", B, 180, 32)
    out.append(stage_started("full", [cid_of(n, 2) for n in (15, 17)], 33))
    out += run_of(cid_of(15, 2), "full", A, 90, 35)
    out += run_of(cid_of(17, 2), "full", A, 90, 36)[:1]  # started, not back
    return out


def test_a_live_rounds_combinations_are_running_until_their_round_is_written(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    run_dir = a_run(root, phase="search", more_events=a_second_round(), monkeypatch=monkeypatch)
    params = run_dir / "work" / "candidates" / f"{cid_of(15, 2)}.params.json"
    params.parent.mkdir(parents=True)
    params.write_text(json.dumps({**TODAY, "neighbours": 14}), encoding="utf-8")
    document = combinations.document(root, RUN)
    rows = by_number(document)
    assert document["live"] is True
    assert [rows[n]["state"] for n in (15, 16, 17, 18, 19)] == ["running", "quick", "running", "running", "out"]
    running = rows[15]
    assert running["why"] == "" and running["why_kind"] is None and running["finished_s"] is None
    assert running["change_pct"] is None and running["measures"] == {}
    assert running["round"] == 2 and running["by"] == "search" and running["came_from_start"] is True
    assert running["settings"] == {**TODAY, "neighbours": 14} and running["differs"] == ["neighbours"]
    assert rows[17]["settings"] == {} and rows[17]["differs"] == [], "no file of its settings yet"
    assert rows[16]["why"] == "Stopped after a quick look on 2 of 3 cases.", "why is not recorded yet"
    assert rows[16]["change_pct"] == pytest.approx(10.0)
    assert rows[19]["why"] == "The same values as combination 3.", "refused when it was drawn: it is not being tried"


def test_a_combination_of_a_live_round_that_failed_its_quick_look_is_failed(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    events = a_second_round()
    at_ = next(i for i, e in enumerate(events) if e["type"] == "stage_started" and e["stage"] == "full")
    events = [e for e in events if not (e.get("candidate_id") == cid_of(16, 2) and e["type"].startswith("eval"))]
    events[at_ - 4:at_ - 4] = run_of(cid_of(16, 2), "screen", A, 0, 31, failure="timeout after 33s")
    a_run(root, phase="search", more_events=events, monkeypatch=monkeypatch)
    lost = by_number(combinations.document(root, RUN))[16]
    assert (lost["state"], lost["why"]) == ("failed", f"A run on {A} did not come back in time (2 s).")


def test_a_live_rows_broken_guardrail_is_said_at_once(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    events = a_second_round()
    for e in events:
        if e.get("candidate_id") == cid_of(16, 2) and e["type"] == "eval_finished":
            e["kpis"]["longest_leg"] = 9.0
    run_dir = a_run(root, phase="search", more_events=events, monkeypatch=monkeypatch)
    for phase in ("search", "stopped"):
        job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
        (run_dir / "job.json").write_text(json.dumps({**job, "phase": phase}), encoding="utf-8")
        broke = by_number(combinations.document(root, RUN))[16]
        assert (broke["state"], broke["why_kind"], broke["why"]) == ("out", "rule", "Broke a rule: Longest leg at most 5 km.")


def test_a_combination_cut_off_by_a_stop_is_quick_or_out_never_failed(tmp_path):
    root = a_study(tmp_path)
    cut = run_of(cid_of(17, 2), "full", A, 0, 36, failure="called off: the run was stopped while this ran", abandoned=True)[1:]
    a_run(root, phase="stopped", more_events=a_second_round() + cut)
    document = combinations.document(root, RUN)
    rows = by_number(document)
    assert document["live"] is False and document["counts"]["running"] == 0
    assert [rows[n]["state"] for n in (15, 16, 17, 18)] == ["quick", "quick", "quick", "out"]
    assert rows[15]["why"] == "The run stopped after 1 of 3 cases." and rows[15]["why_kind"] == "quick"
    assert rows[16]["why"] == "Stopped after a quick look on 2 of 3 cases.", "it had been left behind before the stop"
    assert rows[18]["why"] == "The run stopped before it was measured." and rows[18]["why_kind"] == "stopped"
    assert all(r["state"] != "failed" for n, r in rows.items() if n > 14)


def test_during_the_final_check_nothing_is_running(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    run_dir = a_run(root, phase="check", more_events=a_second_round(), monkeypatch=monkeypatch)
    add(run_dir / "events.jsonl", [{"type": "run_finished", "ts": at(40)}])
    document = combinations.document(root, RUN)
    assert document["live"] is True and document["counts"]["running"] == 0


def test_a_run_whose_process_died_is_read_again_without_a_new_file(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    a_run(root, phase="search", more_events=a_second_round(), monkeypatch=monkeypatch)
    assert combinations.document(root, RUN)["counts"]["running"] == 3
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: False)
    document = combinations.document(root, RUN)
    assert document["live"] is False and document["counts"]["running"] == 0


def test_a_run_whose_process_died_in_its_check_is_read_again_without_a_new_file(tmp_path, monkeypatch):
    """Nothing of the search was running, so only `live` tells the two apart."""
    root = a_study(tmp_path)
    a_run(root, phase="check", monkeypatch=monkeypatch)
    before = combinations.document(root, RUN)
    assert before["live"] is True and before["counts"]["running"] == 0
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: False)
    assert combinations.document(root, RUN)["live"] is False


def test_a_check_launched_on_a_dead_search_has_nothing_running(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    run_dir = a_run(root, phase="starting", more_events=a_second_round(), monkeypatch=monkeypatch)
    for option, running in (("--check", 0), ("--resume", 3)):
        (run_dir / jobs.LAUNCH).write_text(json.dumps({"argv": ["-m", "evolvekit.app.job", option]}), encoding="utf-8")
        document = combinations.document(root, RUN)
        assert document["live"] is True and document["counts"]["running"] == running


def test_the_rows_are_in_the_order_of_their_numbers_however_they_were_written(tmp_path):
    root = a_study(tmp_path)
    run_dir = a_run(root, phase="stopped", more_events=a_second_round())
    rows = (run_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
    (run_dir / "runs.jsonl").write_text("".join(reversed(rows)), encoding="utf-8")
    assert [r["n"] for r in combinations.document(root, RUN)["rows"]] == list(range(2, 20))


def test_a_run_without_events_has_no_rows(tmp_path):
    root = a_study(tmp_path)
    a_run(root, phase="stopped", events=[], rows=[])
    document = combinations.document(root, RUN)
    assert document["rows"] == [] and set(document["counts"].values()) == {0}
    assert {s["name"]: s["today"] for s in document["settings"]} == TODAY
    assert document["start"]["settings"] == TODAY and document["start"]["measures"] == {} and document["start"]["id"] is None


def test_while_the_starting_point_runs_it_is_not_a_row(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    a_run(root, phase="search", events=start_events()[:5], rows=[], monkeypatch=monkeypatch)
    document = combinations.document(root, RUN)
    assert document["rows"] == [] and document["start"]["id"] == "g000-c0001" and document["start"]["n"] == 1


def test_a_bake_off_has_no_rows(tmp_path):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    (run_dir / "job.json").write_text(json.dumps({**job, "bakeoff": [{"ref": "b1"}]}), encoding="utf-8")
    document = combinations.document(root, RUN)
    assert document["bakeoff"] is True and document["rows"] == [] and document["counts"]["all"] == 0


# ---------------------------------------------------------------------------
# the figures
# ---------------------------------------------------------------------------


def test_the_best_rows_change_is_the_strips_figure(tmp_path):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    document = combinations.document(root, RUN)
    best = [r for r in document["rows"] if r["best"]]
    strip = best_so_far(run_dir, jobs._goal(load_study(root), load_harness(root / "harness")))
    assert [r["id"] for r in best] == [strip["id"]] == [cid_of(3)]
    assert best[0]["change_pct"] == strip["pct"] == pytest.approx((600 - 586) / 600 * 100)


def test_a_quick_looks_change_is_on_the_cases_it_was_run_on(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    rows = by_number(combinations.document(root, RUN))
    assert rows[2]["change_pct"] == pytest.approx(20.0), "240 against the starting point's 300 on the two cases"
    assert rows[10]["change_pct"] == pytest.approx(-3.0), "stopped on the full look: its two cases there"
    assert rows[12]["change_pct"] is None
    digest = {c["id"]: c for c in tries.digest(root / "runs" / RUN)["combinations"]}
    for r in rows.values():
        assert r["id"] not in digest or digest[r["id"]]["change_pct"] == r["change_pct"], "one figure in table and chart"


def test_a_goal_to_raise_counts_up_as_better(tmp_path):
    root = a_study(tmp_path)
    study = load_study(root)
    save_study(replace(study, goal=[replace(study.goal[0], direction="higher")]), root)
    run_dir = a_run(root)
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    events[0]["direction"] = "maximize"
    write(run_dir / "events.jsonl", events)
    rows = by_number(combinations.document(root, RUN))
    assert rows[2]["change_pct"] == pytest.approx(-20.0)
    assert rows[2]["cases"]["lower"] == 2, "lower and higher are the goal's value, not better and worse"


def test_every_measure_the_row_has_is_there_and_none_is_estimated(tmp_path):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    lines = [json.loads(line) for line in (run_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    del lines[4]["kpis"]["longest_leg"]
    write(run_dir / "runs.jsonl", lines)
    document = combinations.document(root, RUN)
    rows = by_number(document)
    assert document["measures"] == [
        {"name": "tour_length", "label": "Tour length", "unit": "km", "direction": "lower", "goal": True,
         "help": "The plain length of the tour."},
        {"name": "longest_leg", "label": "Longest leg", "unit": "km", "direction": "lower", "goal": False,
         "help": "The longest single leg of the tour."}]
    assert rows[3]["measures"] == {"tour_length": pytest.approx(586 / 3), "longest_leg": 4.5}, "the plain value, not the share"
    assert rows[5]["measures"] == {"tour_length": pytest.approx(202.0)}
    assert rows[2]["measures"] == {"tour_length": pytest.approx(120.0), "longest_leg": pytest.approx(3.5)}
    assert rows[10]["measures"]["tour_length"] == pytest.approx(154.5), "the same cases as its figure"
    assert rows[12]["measures"] == {}
    start = document["start"]
    assert start["measures"] == {"tour_length": pytest.approx(200.0), "longest_leg": 4.0}
    assert start["quick_measures"] == {"tour_length": pytest.approx(150.0), "longest_leg": pytest.approx(3.5)}
    assert (start["id"], start["n"]) == ("g000-c0001", 1)


def test_the_settings_are_the_harness_s_order_with_todays_values(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    document = combinations.document(root, RUN)
    assert [s["name"] for s in document["settings"]] == ["neighbours", "restart_after", "accept_worse", "init"]
    assert document["settings"][1] == {
        "name": "restart_after", "label": "Stalled moves before a restart", "type": "int", "today": 2000,
        "today_text": "2,000", "low": 100, "high": 50000, "choices": [],
        "help": "After this many moves without improvement, the solver goes back to its best tour."}
    assert document["settings"][3]["choices"] == ["random", "nearest"]
    rows = by_number(document)
    assert rows[3]["settings"] == {**TODAY, "neighbours": 11, "init": "nearest"}
    assert rows[3]["differs"] == ["neighbours", "init"] and rows[4]["differs"] == []
    assert rows[6]["settings"] == {} and rows[6]["differs"] == []
    assert all("diff_stat" not in r for r in rows.values())


def test_the_cases_are_every_study_case_in_its_own_order(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    document = combinations.document(root, RUN)
    rows = by_number(document)
    assert rows[3]["cases"] == {"of": 3, "lower": 3, "higher": 0, "same": 0, "failed": 0, "by_case": [
        {"case": A, "outcome": "lower"}, {"case": B, "outcome": "lower"}, {"case": C, "outcome": "lower"}]}
    assert [c["outcome"] for c in rows[2]["cases"]["by_case"]] == ["lower", "lower", None]
    assert [c["outcome"] for c in rows[10]["cases"]["by_case"]] == ["higher", "higher", None]
    assert rows[4]["cases"]["failed"] == 1 and rows[6]["cases"]["by_case"][0]["outcome"] is None
    assert document["start"]["cases"]["same"] == 3
    for r in rows.values():
        outcomes = [c["outcome"] for c in r["cases"]["by_case"]]
        assert all(r["cases"][k] == outcomes.count(k) for k in ("lower", "higher", "same", "failed"))


def test_where_a_row_came_from_and_who_drew_it(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    rows = by_number(combinations.document(root, RUN))
    assert rows[3]["came_from"] is None and rows[3]["came_from_start"] is True and rows[3]["by"] == "ai"
    assert rows[5]["came_from"] == {"id": cid_of(3), "n": 3} and rows[5]["came_from_start"] is False
    assert rows[5]["by"] == "search" and rows[12]["by"] == "ai"


def test_a_row_ends_when_its_last_run_did_in_active_seconds(tmp_path):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    rows = by_number(combinations.document(root, RUN))
    assert rows[4]["finished_s"] == pytest.approx(14 * 60) and rows[6]["finished_s"] is None, "never run"
    # A second session, days later: the days between are not counted.
    late = [{**e, "ts": e["ts"].replace("2026-01-01", "2026-01-09"), "session": "two"} for e in
            [{"type": "run_started", "ts": at(0), "stages": STAGES}, *run_of(cid_of(15, 2), "screen", A, 90, 5)]]
    add(run_dir / "events.jsonl", late)
    assert by_number(combinations.document(root, RUN))[15]["finished_s"] == pytest.approx((50 + 5) * 60)


def test_a_code_study_has_its_change_in_place_of_settings(tmp_path):
    from test_app_code import RUN as CODE_RUN, finished_code_run

    home, slug, _ = finished_code_run(tmp_path)
    root = home / "studies" / slug
    save_study(replace(load_study(root), settings={}, code=CodeVary(repo="r", brief="b")), root)
    document = combinations.document(root, CODE_RUN)
    rows = {r["id"]: r for r in document["rows"]}
    assert document["settings"] == [] and document["start"]["settings"] == {}
    assert rows["c2"]["diff_stat"] == {"added": 3, "removed": 1, "files": 2}
    assert rows["c2"]["settings"] == {} and rows["c2"]["differs"] == []


# ---------------------------------------------------------------------------
# the verdict is the only claim
# ---------------------------------------------------------------------------


def check_files(run_dir: Path, candidate: str) -> None:
    folder = run_dir / "confirm" / "final"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({
        "seeds": [1001, 1002, 1003], "instances": ["county-50", "x"],
        "per_candidate": {candidate: {"summary": {"n": 2, "mean": 4.2, "ci95": [3.0, 5.4], "chance": 0.97, "worst": 3.0}}},
    }), encoding="utf-8")
    write(folder / "results.json", [])
    (folder / "results.json").write_text(json.dumps([
        {"configuration": who, "instance": "county-50", "seed": s, "ok": True, "kpis": {"tour_length": v}}
        for who, v in (("baseline", 50.0), (candidate, 47.9)) for s in (1001, 1002, 1003)]), encoding="utf-8")


def test_no_row_is_checked_before_the_verdict_decides(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    final = {"candidate": cid_of(3), "confirmed": True, "decision": "use", "seeds": 3,
             "comparison": "confirm/final/comparison.json"}
    run_dir = a_run(root, phase="check", final=final, monkeypatch=monkeypatch)
    check_files(run_dir, cid_of(3))
    assert all(r["checked"] is None for r in combinations.document(root, RUN)["rows"]), "the check runs"
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    for phase, said in (("done", "use"), ("stopped", None)):
        state = {**job, "phase": phase, "final": final if phase == "done" else {"candidate": cid_of(3), "stopped": True}}
        (run_dir / "job.json").write_text(json.dumps(state), encoding="utf-8")
        monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: False)
        checked = {r["n"]: r["checked"] for r in combinations.document(root, RUN)["rows"]}
        assert checked.pop(3) == said and set(checked.values()) == {None}
    assert "checked" not in json.dumps(combinations.core(root, run_dir, jobs.phase(run_dir))), "the core claims nothing"


def test_a_groups_held_back_use_is_on_no_row(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "run_alive", lambda *args, **kwargs: True)  # the run's process lives
    root, run_dir = per_group_run(tmp_path, {"small": ("use", 2), "large": ("keep", 2)})
    _run_phase(run_dir, "check")

    def checked(group):
        return {r["id"]: r["checked"] for r in combinations.document(root, "r1", group)["rows"]}

    assert checked("small") == {"c1": None}, "held until every kind of case is read"
    assert checked("large") == {"c1": "keep"}
    _run_phase(run_dir, "done")
    assert checked("small") == {"c1": "use"}
    with pytest.raises(AppError) as none:
        combinations.document(root, "r1", "nope")
    assert none.value.status == 404


GOLDEN = Path(__file__).parent / "golden" / "one_measure_combinations.json"
"""The combinations document of `a_run` with its final check's answer, made on the commit before a pick's row said its
answer (2bed1f6): a run that trades no measures serves the very same bytes."""


def test_a_run_of_one_measure_serves_its_table_as_before_the_picks(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    final = {"candidate": cid_of(3), "confirmed": True, "decision": "use", "seeds": 3, "comparison": "confirm/final/comparison.json"}
    run_dir = a_run(root, final=final, monkeypatch=monkeypatch)
    check_files(run_dir, cid_of(3))
    expected = GOLDEN.read_text(encoding="utf-8")
    assert json.dumps(combinations.document(root, RUN), indent=1, allow_nan=False, ensure_ascii=False) + "\n" == expected
    # A ledger of picks in its folder is none of its business: its one row is the final check's.
    (root / "picks.json").write_text(json.dumps({"schema": 1, "entries": [
        {"n": 1, "ordinal": 1, "run": RUN, "id": cid_of(5), "settings": {}, "state": "done", "decision": "worse",
         "comparison": f"runs/{RUN}/confirm/final/comparison.json", "roles": {"tour_length": {"role": "must_gain"}}}]}),
        encoding="utf-8")
    assert json.dumps(combinations.document(root, RUN), indent=1, allow_nan=False, ensure_ascii=False) + "\n" == expected


def test_the_document_says_no_judgement_while_a_run_is_live(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    a_run(root, phase="search", more_events=a_second_round(), monkeypatch=monkeypatch)
    document = combinations.document(root, RUN)
    ahead = "others of its round were ahead there."
    assert [r["n"] for r in document["rows"] if r["why"].endswith(ahead)] == [2], "recorded, not of the round in progress"
    said = [r["why"] for r in document["rows"]]
    run_dir = root / "runs" / RUN
    said += [r["words"] for r in combinations.reasons(combinations.core(root, run_dir, jobs.phase(run_dir)), [])]
    assert any(said) and not [w for w in said if re.search(r"\b(better|use|improved)\b", w, re.I)]
    assert [r["checked"] for r in document["rows"]] == [None] * len(document["rows"])
    final = {"candidate": cid_of(3), "confirmed": True, "decision": "use", "seeds": 3, "comparison": "confirm/final/comparison.json"}
    check_files(run_dir, cid_of(3))  # an earlier answer's files, while the run goes again
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    (run_dir / "job.json").write_text(json.dumps({**job, "final": final}), encoding="utf-8")
    live = combinations.document(root, RUN)
    assert live["live"] is True and {r["checked"] for r in live["rows"]} == {None}


# ---------------------------------------------------------------------------
# the reasons
# ---------------------------------------------------------------------------


def test_the_reasons_count_what_the_table_shows(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    run_dir = a_run(root, phase="stopped", more_events=a_second_round())
    document = combinations.document(root, RUN)
    failures = combinations.failed_runs(run_dir)
    said = combinations.reasons(combinations.core(root, run_dir, jobs.phase(run_dir)), failures)
    shown: dict[str, int] = {}
    for r in document["rows"]:
        if r["why_kind"] not in (None, "quick"):
            shown[r["why_kind"]] = shown.get(r["why_kind"], 0) + 1
    counted: dict[str, int] = {}
    for reason in said:
        if reason["state"] is not None:
            counted[reason["kind"]] = counted.get(reason["kind"], 0) + reason["combinations"]
    assert counted == shown
    assert sum(r["runs"] for r in said) == len(failures) == 5, "every failed run is in one reason"
    assert [r["combinations"] for r in said] == sorted((r["combinations"] for r in said), reverse=True)
    by = {(r["kind"], r["state"]): r for r in said}
    assert by["time", "failed"]["runs"] == 2 and by["time", "failed"]["combinations"] == 1
    assert by["rule", "out"]["runs"] == 1 and by["rule", "out"]["combinations"] == 4
    assert by["twin", "out"]["runs"] == 0 and by["twin", "out"]["combinations"] == 3
    assert by["stopped", "out"]["combinations"] == 1
    assert by["error", "failed"]["runs"] == 1 and by["error", "failed"]["words"] == "Runs ended with an error: exit code 1."
    assert by["error", "out"] == {"kind": "error", "state": "out", "runs": 0, "combinations": 1,
                                  "todo": "Nothing to do: the search went on without it.",
                                  "words": "Could not be tried: could not apply response: no code.",
                                  "key": by["error", "out"]["key"], "label": "Could not try", "ids": [{"id": cid_of(12), "n": 12}]}
    assert by["retried", None] == {"kind": "retried", "state": None, "runs": 1, "combinations": 0, "todo": "",
                                   "words": "Failed, then worked on a second try.", "key": "retried", "label": "Worked on retry",
                                   "ids": []}
    assert by["time", "failed"]["todo"].startswith("Your time limit is applied")
    assert by["error", "failed"]["todo"].startswith("Runs failed with an error. Show the output")
    assert not [r for r in said if ENGINE_WORDS.search(r["words"])]
    assert not [r for r in document["rows"] if any(key.startswith("_") for key in r)], "the failure as data is not served"
    served = combinations.reasons(document, failures)
    assert sum(r["combinations"] for r in served) == sum(r["combinations"] for r in said)
    assert sum(r["runs"] for r in served) == 5, "the served document's reasons add up too"
    assert {r["key"]: r["todo"] for r in served} == {r["key"]: r["todo"] for r in said}


def _twins(root, run_dir):
    document = combinations.core(root, run_dir, jobs.phase(run_dir))
    reason = next(r for r in combinations.reasons(document, []) if r["kind"] == "twin")
    assert reason["combinations"] == sum(r["why_kind"] == "twin" for r in document["rows"])
    return reason["words"]


def test_the_twins_are_counted_by_what_they_share(tmp_path, monkeypatch):
    """The count of `how_it_ran` (the repeats in finished rounds) is found again beside all of them: the values of another,
    those of the round that was cut off apart, and the same results. Only what occurs is said, and one kind alone has no count."""
    root, code = a_study(tmp_path / "a"), "The same change as combination 3."
    run_dir = a_run(root, phase="stopped", more_events=a_second_round())
    assert _twins(root, run_dir) == ("1 had the values of another combination, 1 more in the round that was cut off, "
                                     "1 gave the same result on every run.")
    both = a_run(root, run="20261107-100001")
    assert _twins(root, both) == "1 had the values of another combination, 1 gave the same result on every run."
    live = a_run(root, run="20261107-100002", phase="search", more_events=a_second_round(), monkeypatch=monkeypatch)
    assert _twins(root, live) == "2 had the values of another combination, 1 gave the same result on every run.", "nothing is cut off"
    rows = combinations.core(root, both, jobs.phase(both))["rows"]

    def words(*numbers, **more):
        found = combinations.reasons({"rows": [{**r, **more} for r in rows if r["n"] in numbers]}, [])
        return [r["words"] for r in found]

    assert words(6) == ["The same values as another combination."]
    assert words(9) == ["The same result as another combination on every run."]
    assert words(6, why=code) == ["The same change as another combination."]
    cut = [{**r, combinations.CUT: True} for r in rows if r["n"] == 6]
    assert combinations.reasons({"rows": cut}, [])[0]["words"] == "The same values as another combination."
    assert combinations.reasons({"rows": [*cut, *({**r, "why": code} for r in rows if r["n"] == 6)]}, [])[0]["words"] == (
        "1 had the change of another combination, 1 more in the round that was cut off.")


def test_failures_of_the_starting_point_and_of_the_round_in_progress_are_in_no_combination(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    more = run_of("g000-c0001", "full", A, 0, 8, seed=7, failure="exit code 9") + [
        {"type": "generation_started", "ts": at(30), "generation": 2}, bred(15, 2)]
    more += run_of(cid_of(15, 2), "screen", A, 0, 31, failure="exit code 9")
    run_dir = a_run(root, phase="search", more_events=more, monkeypatch=monkeypatch)
    said = combinations.reasons(combinations.core(root, run_dir, jobs.phase(run_dir)), combinations.failed_runs(run_dir))
    nine = next(r for r in said if "exit code 9" in r["words"])
    assert nine["runs"] == 2 and nine["combinations"] == 0


# ---------------------------------------------------------------------------
# the file and the route
# ---------------------------------------------------------------------------


def lines_of(body: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(body.decode("utf-8-sig"), newline="")))


def test_the_file_opens_in_excel(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    document = combinations.document(root, RUN)
    body = combinations.to_csv(document)
    assert body[:3] == b"\xef\xbb\xbf" and body.endswith(b"\r\n")
    assert body.count(b"\n") == body.count(b"\r\n")
    first = body[3:].split(b"\r\n")[0].decode("utf-8")
    assert first == ("number,state,why,round,came_from,tour_length (km),longest_leg (km),change_pct,"
                     "neighbours,restart_after,accept_worse,init")
    rows = lines_of(body)
    assert rows[1] == ["1", "starting point", "", "0", "", "200.0", "4.0", "0.0", "8", "2000", "0.0", "random"]
    assert len(rows) == 2 + len(document["rows"]), "every row, whatever the page's filter shows"
    by = {r[0]: r for r in rows[2:]}
    assert by["3"][1] == "full" and by["3"][4] == "1", "a child of the starting point"
    assert by["5"][4] == "3" and by["6"][5:] == [""] * 7, "nothing is filled in"
    assert float(by["3"][7]) == document["rows"][1]["change_pct"]
    some = lines_of(combinations.to_csv(document, document["rows"][:2]))
    assert len(some) == 4


def test_a_text_cell_never_becomes_a_formula():
    document = {"measures": [{"name": "m", "unit": ""}], "settings": [{"name": "s"}, {"name": "flag"}],
                "start": {"n": 1, "measures": {"m": -5.5}, "settings": {"s": "=1+1", "flag": True}},
                "rows": [{"n": n, "state": "full", "why": why, "round": 1, "came_from": None, "came_from_start": False,
                          "measures": {"m": -1e-7}, "change_pct": -2.0, "settings": {"s": why, "flag": False}}
                         for n, why in enumerate(["=cmd()", "+1", "-1", "@x", "a, \"b\"", "ok"], start=2)]}
    rows = lines_of(combinations.to_csv(document))
    assert rows[0] == ["number", "state", "why", "round", "came_from", "m", "change_pct", "s", "flag"]
    assert rows[1][5] == "-5.5" and rows[1][7:] == ["'=1+1", "on"], "a number keeps its sign"
    assert [r[2] for r in rows[2:]] == ["'=cmd()", "'+1", "'-1", "'@x", "a, \"b\"", "ok"]
    assert rows[2][6] == "-2.0" and rows[2][8] == "off"


def test_the_file_of_a_live_run_is_served_and_the_route_gives_the_document(tmp_path, monkeypatch):
    import http.client

    from evolvekit.app.server import AppServer

    root = a_study(tmp_path)
    a_run(root, phase="search", more_events=a_second_round(), monkeypatch=monkeypatch)
    server = AppServer(tmp_path / "home", port=0)
    server.start()
    try:
        def get(path):
            connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=60)
            connection.request("GET", path, headers={"Host": f"127.0.0.1:{server.port}", "X-Evolvekit-Token": server.token})
            response = connection.getresponse()
            body, headers = response.read(), dict(response.getheaders())
            connection.close()
            return response.status, headers, body

        status, _, body = get(f"/api/studies/{root.name}/combinations?run={RUN}")
        document = json.loads(body)
        assert status == 200 and document["run"] == RUN and document["live"] is True
        assert document == json.loads(json.dumps(combinations.document(root, RUN)))
        status, headers, body = get(f"/api/studies/{root.name}/download/combinations?run={RUN}")
        assert status == 200 and headers["Content-Type"] == "text/csv; charset=utf-8"
        assert f"{root.name}-combinations.csv" in headers["Content-Disposition"]
        assert body == combinations.to_csv(document)
    finally:
        server.stop()


def test_a_groups_file_is_the_groups(tmp_path):
    root, _ = per_group_run(tmp_path, {"small": ("use", 2), "large": ("keep", 2)})
    body, kind, name = jobs.download(root, "r1", "combinations", lambda _d: {}, "large")
    assert body == combinations.to_csv(combinations.document(root, "r1", "large"))
    assert kind == "text/csv; charset=utf-8" and name == f"{root.name}-large-combinations.csv", "every group has one"
    shown = combinations.document(root, "r1")
    body, _, name = jobs.download(root, "r1", "combinations", lambda _d: {})
    assert body == combinations.to_csv(shown) and name == f"{root.name}-large-combinations.csv", "a finished run's first"


# ---------------------------------------------------------------------------
# reading
# ---------------------------------------------------------------------------


def test_the_run_is_read_once_until_a_file_changes(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    reads = []
    lines = tries._lines
    monkeypatch.setattr(tries, "_lines", lambda path: reads.append(path.name) or lines(path))
    first = combinations.document(root, RUN)
    tries.digest(run_dir)
    assert combinations.document(root, RUN) == first
    assert reads.count("events.jsonl") == 2, "the run's own log once, the final check's once"
    assert reads.count("runs.jsonl") == 1
    add(run_dir / "runs.jsonl", [row(20, (98, 196, 294))])
    assert by_number(combinations.document(root, RUN))[20]["state"] == "full"
    again = {"id": cid_of(20), "score": -97.0, "kpis": {"tour_length": 97.0, "tour_length_raw": 194.0}, "prior_runs": 1}
    add(run_dir / "reevaluations.jsonl", [again])
    assert by_number(combinations.document(root, RUN))[20]["change_pct"] == pytest.approx(2.5), "pooled: 195 of 200"


def test_the_sixteen_runs_read_last_are_kept(tmp_path, monkeypatch):
    built = []
    monkeypatch.setattr(combinations, "_cache", {})
    monkeypatch.setattr(combinations, "_build", lambda root, run_dir, *rest: built.append(run_dir.name) or {"rows": []})
    dirs = [tmp_path / f"r{n}" for n in range(17)]
    for run_dir in dirs[:16]:
        combinations.core(tmp_path, run_dir, {"phase": "done"})
    combinations.core(tmp_path, dirs[0], {"phase": "done"})  # read again: no longer the one read longest ago
    combinations.core(tmp_path, dirs[16], {"phase": "done"})
    combinations.core(tmp_path, dirs[0], {"phase": "done"})
    assert built == [f"r{n}" for n in range(17)]
    combinations.core(tmp_path, dirs[1], {"phase": "done"})
    assert built[-1] == "r1", "dropped for the seventeenth"


def test_settings_are_never_read_per_row_from_the_disk(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    folder = run_dir / "work" / "candidates"
    folder.mkdir(parents=True)
    for n in range(2, 15):
        (folder / f"{cid_of(n)}.params.json").write_text("{}", encoding="utf-8")
    opened = []
    read = jobs._read
    monkeypatch.setattr(jobs, "_read", lambda path: opened.append(path.name) or read(path))
    combinations.document(root, RUN)
    assert not [name for name in opened if name.endswith(".params.json")], "the rows carry them"


# ---------------------------------------------------------------------------
# what the page's table asks of a row
# ---------------------------------------------------------------------------


def test_a_row_and_its_reason_agree(tmp_path):
    root = a_study(tmp_path)
    other = row(15, reached=("static",), last_failure=f"stage screen: exit code 7 (instance {A})")
    run_dir = a_run(root, phase="stopped", more_events=a_second_round(), more_rows=[other])
    document = combinations.document(root, RUN)
    said = combinations.reasons(combinations.core(root, run_dir, jobs.phase(run_dir)), combinations.failed_runs(run_dir))
    assert len({r["key"] for r in said}) == len(said), "a key each"
    for reason in said:
        assert reason["ids"] == [{"id": r["id"], "n": r["n"]} for r in document["rows"] if r["reason"] == reason["key"]]
        assert len(reason["ids"]) == reason["combinations"]
        assert re.fullmatch(r"[a-z]+(-[0-9a-z]+)?", reason["key"]), "usable in an address"
        assert 1 <= len(reason["label"].split()) <= 3
    labels = {r["key"]: r["label"] for r in said if r["kind"] != "error"}
    assert labels == {"time": "Out of time", "rule": "Broke a rule", "twin": "Same as another", "stopped": "Run stopped",
                      "retried": "Worked on retry"}
    errors = {r["words"]: r["key"] for r in said if r["kind"] == "error"}
    assert len(errors) == len(set(errors.values())) == 3, "two errors with different messages differ"
    assert {(r["state"], r["label"]) for r in said if r["kind"] == "error"} == {("failed", "Ended with error"), ("out", "Could not try")}
    assert {r["reason"] for r in document["rows"]} == ({r["key"] for r in said} | {None}) - {"retried"}
    assert all((r["reason"] is None) == (r["state"] in ("full", "running", "quick")) for r in document["rows"]), \
        "a quick look is no reason"


def test_an_errors_key_stays_while_the_run_goes_on(tmp_path):
    """Whatever comes before it in the table later: it is in the address of a page somebody kept open."""
    root = a_study(tmp_path)
    run_dir = a_run(root)
    before = by_number(combinations.document(root, RUN))[11]["reason"]
    earlier = row(0, reached=("static",), last_failure=f"stage screen: exit code 5 (instance {A})")
    write(run_dir / "runs.jsonl", [earlier, *(
        json.loads(line) for line in (run_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines())])
    after = by_number(combinations.document(root, RUN))
    assert after[11]["reason"] == before != after[0]["reason"]


def test_a_running_row_and_a_quick_look_have_no_reason(tmp_path, monkeypatch):
    root = a_study(tmp_path)
    a_run(root, phase="search", more_events=a_second_round(), monkeypatch=monkeypatch)
    rows = by_number(combinations.document(root, RUN))
    assert [rows[n]["reason"] for n in (15, 16, 19)] == [None, None, "twin"]
    assert rows[15]["on"] is None and rows[15]["today"] == {} and rows[15]["texts"] == {}


def test_a_row_says_on_how_many_cases_its_measures_are_and_todays_on_the_same(tmp_path):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    document = combinations.document(root, RUN)
    rows = by_number(document)
    assert rows[3]["on"] == 3 and "today" not in rows[3], "a full look is read against the starting point's own"
    assert rows[2]["on"] == 2 and rows[2]["today"] == {"tour_length": pytest.approx(150.0), "longest_leg": pytest.approx(3.5)}
    assert rows[2]["today"] == document["start"]["quick_measures"]
    assert rows[10]["on"] == 2 and rows[10]["today"] == {"tour_length": pytest.approx(150.0), "longest_leg": pytest.approx(4.0)}, \
        "raced out on the full look: the starting point's on those two cases there"
    for n in (4, 6, 11, 12):
        assert rows[n]["measures"] == {} and rows[n]["on"] is None and rows[n]["today"] == {}, n
    assert rows[13]["state"] == "out" and rows[13]["on"] == 3 and rows[13]["today"] == document["start"]["measures"], \
        "kept out after a full look: its figures are over every case"
    for r in rows.values():
        assert ("today" in r) is (r["state"] != "full") and set(r.get("today", {})) <= set(r["measures"])
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    for e in events:
        if e.get("candidate_id") == "g000-c0001" and e.get("stage") == "screen" and e.get("instance") == B and e.get("ok"):
            del e["kpis"]["longest_leg"]
    write(run_dir / "events.jsonl", events)
    assert by_number(combinations.document(root, RUN))[2]["today"] == {"tour_length": pytest.approx(150.0)}, \
        "not measured on one of the cases: left out, never estimated"


@pytest.mark.parametrize("number, stage", [(2, "screen"), (3, "full")])
def test_a_row_whose_measures_are_over_different_cases_says_no_number_of_them(tmp_path, number, stage):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    for e in events:
        if e.get("candidate_id") == cid_of(number) and e.get("stage") == stage and e.get("instance") == B and e.get("ok"):
            del e["kpis"]["longest_leg"]
    write(run_dir / "events.jsonl", events)
    rows = by_number(combinations.document(root, RUN))
    assert len(rows[number]["measures"]) == 2 and rows[number]["on"] is None
    assert rows[5]["on"] == 3 and rows[10]["on"] == 2, "the others are as they were"


def test_a_row_without_events_says_only_what_its_row_does(tmp_path):
    root = a_study(tmp_path)
    a_run(root, events=[])
    rows = by_number(combinations.document(root, RUN))
    assert rows[3]["state"] == "full" and rows[3]["on"] == 3 and rows[3]["measures"]
    assert rows[2]["measures"] and rows[2]["on"] is None and rows[2]["today"] == {}, "on which cases is not known"


def data_study(root: Path) -> None:
    """Two data changes beside the settings: one with values on the smallest case, one without."""
    import sqlite3

    import yaml

    study = yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))
    change = {"lever": "stop_weights", "column": "weight", "mode": "scale", "low": 0.5, "high": 2.0, "start": 1.0}
    study["vary"]["data"] = {name: {**change, "where": f"tag = '{name}'"} for name in ("north", "south")}
    (root / "study.yaml").write_text(yaml.safe_dump(study, sort_keys=False), encoding="utf-8")
    (root / "preview").mkdir(exist_ok=True)
    with sqlite3.connect(root / "preview" / "tables.sqlite") as db:
        db.execute("CREATE TABLE orig_stops (tag TEXT, weight REAL)")
        db.executemany("INSERT INTO orig_stops VALUES (?, ?)", [("north", 2.0), ("north", 3.0)])
    db.close()


def test_a_data_change_is_in_words_as_the_results_write_it(tmp_path):
    from evolvekit.app import verdict

    root = a_study(tmp_path)
    data_study(root)
    neutral, chosen = {"north": 1.0, "south": 1.0}, {"north": 1.5, "south": 0.75}
    a_run(root, rows=[row(1, (100, 200, 300), round_=0, operator="human-seed", parent_id=None, params=neutral),
                      row(3, (99, 196, 291), params={**chosen, "neighbours": 1200}),
                      row(6, reached=(), rejected=True, novelty="duplicate", reject_reason="duplicate") | {"params": None}])
    rows = by_number(combinations.document(root, RUN))
    assert rows[3]["texts"] == {"north": "3–4.5 (×1.5)", "south": "0.75"}, "data changes only"
    assert rows[6]["texts"] == {}, "no values were kept"
    study, harness = load_study(root), load_harness(root / "harness")
    written = verdict._changed(root, study, harness, {"params": {**TODAY, **neutral}}, {"params": rows[3]["settings"]})
    assert {c["name"]: c["new_text"] for c in written if c["name"] in chosen} == rows[3]["texts"], "one function"


def test_a_study_without_data_changes_writes_no_texts(tmp_path):
    root = a_study(tmp_path)
    a_run(root)
    assert {json.dumps(r["texts"]) for r in combinations.document(root, RUN)["rows"]} == {"{}"}


def test_the_served_document_gives_the_same_reasons(tmp_path):
    root = a_study(tmp_path)
    run_dir = a_run(root)
    failures = combinations.failed_runs(run_dir)
    served = combinations.reasons(combinations.document(root, RUN), failures)
    core = combinations.reasons(combinations.core(root, run_dir, jobs.phase(run_dir)), failures)
    assert {r["key"]: (r["runs"], r["ids"]) for r in served} == {r["key"]: (r["runs"], r["ids"]) for r in core}
