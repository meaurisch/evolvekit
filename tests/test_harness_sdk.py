"""The harness SDK (`evolvekit/harness/sdk/evk_harness.py`), driven the way
evolvekit drives it: a runner in its own directory, run as a subprocess."""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from evolvekit.evaluate.stages import _last_json_object
from evolvekit.harness.sdk import SDK_PATH
from evolvekit.harness.sdk import evk_harness as evk
from evolvekit.evaluate.process import run_bounded
from test_expressions import CASES

RUNNER = '''\
import json
import evk_harness as evk

def read_case(path):
    data = json.load(open(path, encoding="utf-8"))
    if "items" not in data:
        raise ValueError("this is not a list of items")
    return evk.Case({"items": [dict(item) for item in data["items"]]}, native=data)

def solve(case, settings, time_limit_s, seed):
    if settings.get("crash"):
        raise RuntimeError("the solver fell over")
    items = case.tables["items"]
    picked = [r["id"] for r in items if r["value"] > settings["threshold"]]
    total = sum(r["weight"] * r["value"] for r in items) * settings["factor"]
    return {"total": total, "picked": picked, "time_limit": time_limit_s, "seed": seed}

def solution_tables(case, solution):
    return {"picks": [{"id": i} for i in solution["picked"]],
            "summary": [{"total": solution["total"], "time_limit": solution["time_limit"]}]}

def apply_lever(case, name, rows, value):
    for row in rows:
        row["tag"] = "boosted"
        row["value"] = row["value"] + value

def measure(case, solution, tables):
    return {"picked_count": len(solution["picked"])}

def discover():
    return {"version": "9.9", "settings": {"factor": {"type": "float", "default": 1.0}}}

if __name__ == "__main__":
    evk.main(globals())
'''

TABLES = {
    "items": {"id": "int", "kind": "text", "value": "float", "weight": "float", "count": "int", "tag": "text"},
    "picks": {"id": "int"},
    "summary": {"total": "float", "time_limit": "float"},
}

CASE = {"items": [
    {"id": 1, "kind": "a", "value": 2.0, "weight": 1.0, "count": 3, "tag": ""},
    {"id": 2, "kind": "b", "value": 5.0, "weight": 2.0, "count": 4, "tag": ""},
    {"id": 3, "kind": "a", "value": 7.0, "weight": 0.5, "count": 5, "tag": ""},
]}


def _study(**changes):
    study = {
        "study_run": 1,
        "time_limit_s": 5,
        "settings": {"base": {"threshold": 3.0, "factor": 1.0, "crash": False}, "tuned": ["factor"]},
        "levers": {},
        "constraints": [],
        "kpis": {
            "total": {"sql": "SELECT total FROM summary", "direction": "lower"},
            "picked_count": {"measure": True, "direction": "higher"},
            "a_value": {"sql": "SELECT TOTAL(value) FROM items WHERE kind = :kind", "params": {"kind": "a"},
                        "direction": "lower"},
            "combo": {"weighted": {"total": 1.0, "picked_count": 2.0}, "direction": "lower"},
        },
        "guardrails": [{"kpi": "picked_count", "min": 1}],
        "tables": TABLES,
    }
    study.update(changes)
    return study


@pytest.fixture
def harness(tmp_path):
    shutil.copy(SDK_PATH, tmp_path / "evk_harness.py")
    (tmp_path / "runner.py").write_text(RUNNER, encoding="utf-8")
    (tmp_path / "case.json").write_text(json.dumps(CASE), encoding="utf-8")
    return tmp_path


def _run(harness: Path, *args: str, study=None, values=None):
    if study is not None:
        (harness / "study.json").write_text(json.dumps(study), encoding="utf-8")
    if values is not None:
        (harness / "values.json").write_text(json.dumps(values), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(harness / "runner.py"), *args],
        cwd=harness, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


def _solve(harness, study, values=None, *extra):
    return _run(harness, "solve", "--case", "case.json", "--seed", "3", "--values", "values.json",
                "--study", "study.json", *extra, study=study, values=values if values is not None else {"factor": 1.0})


def _result(completed):
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout.strip().splitlines()[-1])


def test_solve_prints_every_kpi_the_weighted_sum_and_the_guardrail(harness):
    result = _result(_solve(harness, _study(), {"factor": 2.0}))
    kpis = result["kpis"]
    assert kpis["total"] == pytest.approx((2 + 10 + 3.5) * 2)
    assert kpis["picked_count"] == 2 and kpis["a_value"] == pytest.approx(9.0)
    assert kpis["combo"] == pytest.approx(31.0 - 2 * 2), "lower-is-better adds, higher-is-better subtracts"
    assert kpis["guardrail_violation"] == 0.0 and kpis["solve_s"] >= 0
    assert "guardrails hold" in result["text_feedback"]


def test_a_guardrail_that_does_not_hold_is_a_violation_not_a_failure(harness):
    study = _study(settings={"base": {"threshold": 100.0, "factor": 1.0, "crash": False}, "tuned": []})
    result = _result(_solve(harness, study))
    assert result["kpis"]["picked_count"] == 0
    assert result["kpis"]["guardrail_violation"] == pytest.approx(1.0)
    assert "guardrails broken: picked_count = 0 < 1" in result["text_feedback"]


def test_levers_change_exactly_the_selected_cells(harness):
    study = _study(levers={
        "a_scale": {"lever": "item_values", "table": "items", "column": "value", "where": "kind = 'a'", "mode": "scale"},
        "b_count": {"lever": "item_counts", "table": "items", "column": "count", "where": "id = 2", "mode": "scale",
                    "integer": True},
        "all_weights": {"lever": "item_weights", "table": "items", "column": "weight", "mode": "add"},
    })
    completed = _solve(harness, study, {"factor": 1.0, "a_scale": 1.5, "b_count": 1.3, "all_weights": 0.25},
                       "--tables-out", "tables.sqlite")
    _result(completed)
    db = sqlite3.connect(harness / "tables.sqlite")
    now = db.execute("SELECT id, value, weight, count FROM items ORDER BY id").fetchall()
    before = db.execute("SELECT id, value, weight, count FROM orig_items ORDER BY id").fetchall()
    assert before == [(1, 2.0, 1.0, 3), (2, 5.0, 2.0, 4), (3, 7.0, 0.5, 5)]
    assert now == [(1, 3.0, 1.25, 3), (2, 5.0, 2.25, 5), (3, 10.5, 0.75, 5)], "4 x 1.3 = 5.2, rounded"
    assert db.execute("SELECT COUNT(*) FROM picks").fetchone() == (2,)


def test_a_code_lever_is_applied_by_the_runner(harness):
    study = _study(levers={"boost": {"lever": "boost", "table": "items", "where": "kind = 'b'", "code": True}})
    _result(_solve(harness, study, {"factor": 1.0, "boost": 10.0}, "--tables-out", "t.sqlite"))
    rows = sqlite3.connect(harness / "t.sqlite").execute("SELECT id, tag, value FROM items ORDER BY id").fetchall()
    assert rows == [(1, "", 2.0), (2, "boosted", 15.0), (3, "", 7.0)]


def test_a_code_lever_hook_gets_the_mode_when_it_takes_one():
    seen = []

    def with_mode(case, name, rows, value, mode=None):
        seen.append((name, [row["id"] for row in rows], value, mode))

    def without_mode(case, name, rows, value):
        seen.append((name, [row["id"] for row in rows], value))

    case = evk.Case({"items": [dict(item) for item in CASE["items"]]})
    levers = {"w": {"lever": "windows", "table": "items", "where": "kind = 'a'", "code": True, "mode": "add"}}
    evk.apply_levers(case, levers, {"w": 2.0}, {"apply_lever": with_mode}, TABLES)
    evk.apply_levers(case, levers, {"w": 3.0}, {"apply_lever": without_mode}, TABLES)
    assert seen == [("windows", [1, 3], 2.0, "add"), ("windows", [1, 3], 3.0)]


def test_a_lever_that_selects_nothing_on_this_case_changes_nothing_and_says_so(harness):
    study = _study(levers={"c": {"lever": "v", "table": "items", "column": "value", "where": "kind = 'c'", "mode": "set"}})
    result = _result(_solve(harness, study, {"factor": 1.0, "c": 0.0}))
    assert "c selects no row of items" in result["text_feedback"]


def test_a_broken_constraint_exits_2_with_its_sentence_before_any_solving(harness):
    expr = _study(constraints=[{"says": "The factor stays below 2", "expr": "factor < 2"}],
                  settings={"base": {"threshold": 3.0, "factor": 1.0, "crash": True}, "tuned": ["factor"]})
    completed = _solve(harness, expr, {"factor": 2.5})
    assert completed.returncode == 2
    assert completed.stderr.strip().splitlines()[-1] == 'the values break the constraint "The factor stays below 2"'
    sql = _study(constraints=[{"says": "No value above 6", "sql": "SELECT COUNT(*) = 0 FROM items WHERE value > 6"}])
    completed = _solve(harness, sql)
    assert completed.returncode == 2
    assert completed.stderr.strip().splitlines()[-1] == 'the changed case breaks the constraint "No value above 6"'


def test_a_case_that_cannot_be_read_exits_3_with_one_sentence(harness):
    (harness / "bad.json").write_text('{"things": []}', encoding="utf-8")
    completed = _run(harness, "solve", "--case", "bad.json", "--study", "study.json", study=_study())
    assert completed.returncode == 3
    assert completed.stderr.strip().splitlines()[-1] == "cannot read bad.json: this is not a list of items"
    missing = _run(harness, "inspect", "--case", "nowhere.json")
    assert missing.returncode == 3 and "there is no case file" in missing.stderr


def test_a_crash_exits_1_with_the_traceback_first_and_one_sentence_last(harness):
    study = _study(settings={"base": {"threshold": 3.0, "factor": 1.0, "crash": True}, "tuned": []})
    completed = _solve(harness, study)
    assert completed.returncode == 1
    lines = completed.stderr.strip().splitlines()
    assert lines[-1] == "error: RuntimeError: the solver fell over"
    assert any("Traceback" in line for line in lines[:-1])


def test_the_time_limit_on_the_command_line_wins(harness):
    result = _solve(harness, _study(kpis={"limit": {"sql": "SELECT time_limit FROM summary", "direction": "lower"}},
                                    guardrails=[]), None, "--time-limit", "1.25")
    assert _result(result)["kpis"]["limit"] == 1.25


def test_inspect_and_describe(harness):
    inspected = json.loads(_run(harness, "inspect", "--case", "case.json").stdout.strip().splitlines()[-1])
    assert inspected == {"ok": True, "summary": "3 items", "tables": {"items": 3}}
    described = json.loads(_run(harness, "describe").stdout.strip().splitlines()[-1])
    assert described["sdk"] == evk.SDK_VERSION and described["discover"]["version"] == "9.9"


def test_the_built_in_exports(harness):
    (harness / "study.json").write_text(json.dumps(_study(levers={
        "a_scale": {"lever": "item_values", "table": "items", "column": "value", "where": "kind = 'a'", "mode": "scale"}})),
        encoding="utf-8")
    (harness / "values.json").write_text(json.dumps({"factor": 1.5, "a_scale": 2.0}), encoding="utf-8")
    for fmt, out in (("settings_json", "s.json"), ("settings_flags", "s.txt"), ("data_changes", "d.json")):
        completed = _run(harness, "export", "--format", fmt, "--values", "values.json", "--study", "study.json", "--out", out)
        assert completed.returncode == 0, completed.stderr
    assert json.loads((harness / "s.json").read_text()) == {"crash": False, "factor": 1.5, "threshold": 3.0}
    assert (harness / "s.txt").read_text().split() == ["--threshold", "3.0", "--factor", "1.5", "--crash", "false"]
    changes = json.loads((harness / "d.json").read_text())
    assert changes == [{"change": "a_scale", "lever": "item_values", "table": "items", "column": "value",
                        "rows": "kind = 'a'", "mode": "scale", "value": 2.0}]
    assert (harness / "d.csv").read_text().startswith("change,lever,table,column,rows,mode,value")


# -- in process ------------------------------------------------------------------


def test_sql_only_reads_and_stops_after_its_time():
    db = evk.build_database({"t": [{"x": 1}, {"x": 2}]})
    clock = evk.guard(db, limit_s=0.2)
    assert evk.query_value(db, "SELECT SUM(x) FROM t", clock=clock) == (3.0, None)
    for sql in ("DELETE FROM t", "INSERT INTO t VALUES (3)", "DROP TABLE t", "ATTACH DATABASE 'x.db' AS other",
                "PRAGMA writable_schema = 1", "CREATE TABLE u (y)"):
        with pytest.raises(evk.HarnessStop):
            evk.query_value(db, sql, clock=clock)
    endless = "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT COUNT(*) FROM c"
    with pytest.raises(evk.HarnessStop, match="longer than 0.2 s"):
        evk.query_value(db, endless, clock=clock, limit_s=0.2)
    assert evk.query_value(db, "SELECT SUM(x) FROM t", clock=clock) == (3.0, None), "still usable afterwards"


def test_null_counts_as_zero_and_says_so():
    db = evk.build_database({"t": [{"x": 1}]})
    clock = evk.guard(db)
    assert evk.query_value(db, "SELECT MAX(x) FROM t WHERE x > 5", clock=clock) == (0.0, "no value (NULL), counted as 0")
    with pytest.raises(evk.HarnessStop, match="not a number"):
        evk.query_value(db, "SELECT 'abc'", clock=clock)


def test_private_row_keys_never_become_columns():
    db = evk.build_database({"t": [{"x": 1, "_native": object()}]})
    assert [c[1] for c in db.execute("PRAGMA table_info(t)")] == ["x"]


def test_the_weighted_sum_and_the_guardrail_violation():
    assert evk.weighted_sum({"late": 1.0, "served": 0.5}, {"late": 3, "served": 10}, {"served": "higher"}) == -2.0
    rails = [{"kpi": "missed", "max": 0}, {"kpi": "on_time", "min": 0.95}, {"kpi": "cost", "max": 200}]
    assert evk.guardrail_violation(rails, {"missed": 2, "on_time": 0.9, "cost": 250}) == pytest.approx(
        2 / 1 + 0.05 / 1 + 50 / 200
    )
    assert evk.broken_guardrails(rails, {"missed": 0, "on_time": 0.96, "cost": 10}) == []


@pytest.mark.parametrize("text, values, expected", CASES)
def test_the_sdk_speaks_the_engines_expression_language(text, values, expected):
    expression = evk.Expression.parse(text)
    if isinstance(expected, type) and issubclass(expected, Exception):
        with pytest.raises(evk.ExpressionError):
            expression.evaluate(values)
    else:
        assert expression.evaluate(values) == expected


def test_the_sdk_runs_on_the_standard_library_alone_and_on_python_3_9():
    source = SDK_PATH.read_text(encoding="utf-8")
    ast.parse(source, feature_version=(3, 9))  # the application's Python may be older than ours
    imported = {
        line.split()[1].split(".")[0]
        for line in source.splitlines()
        if line.startswith(("import ", "from ")) and not line.startswith("from __future__")
    }
    assert imported <= {"argparse", "ast", "copy", "csv", "inspect", "io", "json", "math", "os", "sqlite3", "sys",
                        "threading", "time", "traceback"}


# -- kept measures: recorded on every run, never able to fail one ----------------

KEPT = {
    "kept_weight": {"sql": "SELECT TOTAL(weight) FROM items", "direction": "lower"},
    "kept_count": {"sql": "SELECT COUNT(*) FROM items", "direction": "higher"},
}
BROKEN = {"sql": "SELECT nothing FROM nowhere", "direction": "lower"}
ENDLESS = {"sql": "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT MAX(x) FROM c",
           "direction": "lower"}
MEASURED = {"measure": True, "direction": "higher"}
HOOK = 'return {"picked_count": len(solution["picked"])}'


def _plain(**changes):
    """A study on `total` alone, with a limit on it: nothing of its own needs `measure()`."""
    return _study(**{"kpis": {"total": {"sql": "SELECT total FROM summary", "direction": "lower"}},
                     "guardrails": [{"kpi": "total", "max": 10}], "time_limit_s": 60, **changes})


def _hook(harness: Path, body: str) -> None:
    runner = (harness / "runner.py").read_text(encoding="utf-8")
    assert HOOK in runner
    (harness / "runner.py").write_text(runner.replace(HOOK, body), encoding="utf-8")


def test_kept_measures_are_printed_beside_the_study_s_own(harness):
    plain = _result(_solve(harness, _plain()))
    kept = _result(_solve(harness, _plain(kept_kpis=KEPT)))
    assert kept["kpis"]["kept_weight"] == pytest.approx(3.5) and kept["kpis"]["kept_count"] == 3
    assert {k: v for k, v in kept["kpis"].items() if k not in KEPT and k != "solve_s"} == {
        k: v for k, v in plain["kpis"].items() if k != "solve_s"}
    assert kept["text_feedback"] == plain["text_feedback"], "what a model reads names the study's own measures only"
    assert "guardrails broken" in kept["text_feedback"] and "kept" not in kept["text_feedback"]


def test_a_kept_measure_whose_sql_fails_is_absent_and_the_run_goes_on(harness):
    values = _result(_solve(harness, _plain(kept_kpis={"broken": BROKEN, **KEPT})))["kpis"]
    assert "broken" not in values and values["kept_count"] == 3
    assert values["total"] == pytest.approx(15.5) and values["guardrail_violation"] == pytest.approx(0.55)


@pytest.mark.parametrize("sql", ["SELECT 9e999", "SELECT 'text'", "SELECT x'00'", "DELETE FROM items"])
def test_a_kept_measure_that_is_not_a_number_is_absent(harness, sql):
    values = _result(_solve(harness, _plain(kept_kpis={"odd": {"sql": sql, "direction": "lower"}, **KEPT})))["kpis"]
    assert "odd" not in values and values["kept_count"] == 3


@pytest.mark.parametrize("body", [
    'raise RuntimeError("no")', "import sys; sys.exit(7)", 'return {"picked_count": float("nan")}',
    'return {"picked_count": "many"}', "return {}", "return 7", "return None", 'return {"other": 1}',
])
def test_a_measure_hook_only_kept_measures_need_can_never_fail_the_run(harness, body):
    _hook(harness, body)
    done = _solve(harness, _plain(kept_kpis={"picked_count": MEASURED, **KEPT}))
    values = _result(done)["kpis"]
    assert "picked_count" not in values and values["kept_count"] == 3 and values["total"] == pytest.approx(15.5)
    assert done.stderr == "", "silently"
    assert _solve(harness, _study(guardrails=[], kept_kpis=KEPT)).returncode != 0, "the study's own measure: as before"


def test_what_a_hook_prints_never_hides_the_result(harness):
    _hook(harness, 'print("measuring ...", end=""); return {"picked_count": 2}')
    assert _result(_solve(harness, _plain(kept_kpis={"picked_count": MEASURED})))["kpis"]["picked_count"] == 2


def test_a_thread_that_cannot_start_costs_only_the_measures_it_was_for(harness):
    _at_the_top(harness, "import threading\ndef start(self): raise RuntimeError(\"can't start new thread\")\n"
                         "threading.Thread.start = start")
    done = _solve(harness, _plain(kept_kpis={"picked_count": MEASURED, **KEPT}))
    values = _result(done)["kpis"]
    assert "picked_count" not in values and set(KEPT) <= set(values), "the hook's measure alone"
    assert values["total"] == pytest.approx(15.5) and values["guardrail_violation"] == pytest.approx(0.55)
    assert done.stderr == "" and len(done.stdout.strip().splitlines()) == 1, "silently, and the result is all there is"
    plain, without = _bounded(harness, _plain(), 30)
    kept, result = _bounded(harness, _plain(kept_kpis={"picked_count": MEASURED}), 30)
    assert kept.returncode == plain.returncode == 0 and result["kpis"]["total"] == without["kpis"]["total"]


def test_a_runner_without_a_measure_hook_keeps_the_other_measures(harness):
    runner = (harness / "runner.py").read_text(encoding="utf-8")
    (harness / "runner.py").write_text(runner.replace("def measure(", "def another("), encoding="utf-8")
    values = _result(_solve(harness, _plain(kept_kpis={"picked_count": MEASURED, **KEPT})))["kpis"]
    assert "picked_count" not in values and values["kept_count"] == 3


def test_measure_is_called_once_when_the_study_and_the_kept_measures_need_it(harness):
    _hook(harness, 'open("calls.txt", "a").write("x"); return {"picked_count": 2, "other": 5}')
    values = _result(_solve(harness, _study(kept_kpis={"other": MEASURED, "missing": MEASURED})))["kpis"]
    assert values["picked_count"] == 2 and values["other"] == 5 and "missing" not in values
    assert (harness / "calls.txt").read_text() == "x"
    _result(_solve(harness, _plain(kept_kpis={"other": MEASURED, "picked_count": MEASURED})))
    assert (harness / "calls.txt").read_text() == "xx", "once for the kept ones alone"
    _result(_solve(harness, _plain(kept_kpis=KEPT)))
    _result(_solve(harness, _plain()))
    assert (harness / "calls.txt").read_text() == "xx", "and never when nothing needs it"


def test_a_kept_measure_never_overwrites_a_value_of_the_run(harness):
    clash = {name: {"sql": "SELECT -77", "direction": "lower"} for name in ("solve_s", "guardrail_violation", "total")}
    values = _result(_solve(harness, _plain(kept_kpis={**clash, **KEPT})))["kpis"]
    assert values["solve_s"] >= 0 and values["guardrail_violation"] == pytest.approx(0.55)
    assert values["total"] == pytest.approx(15.5) and values["kept_count"] == 3


@pytest.mark.serial
def test_kept_queries_share_one_budget(harness):
    """Four endless queries and a hook: one clock for them all, and the run succeeds."""
    _hook(harness, 'open("calls.txt", "a").write("x"); return {"picked_count": 2}')
    endless = {"endless{}".format(i): ENDLESS for i in range(4)}
    began = time.monotonic()
    values = _result(_solve(harness, _plain(kept_kpis={**KEPT, **endless, "picked_count": MEASURED})))["kpis"]
    assert time.monotonic() - began < 7.5, "not one budget each: four take 8 s"
    assert values["kept_count"] == 3 and not set(endless) & set(values)
    assert "picked_count" not in values and not (harness / "calls.txt").exists(), "nothing was left for the hook"
    own = _study(guardrails=[], time_limit_s=60, kept_kpis={**endless, "other": MEASURED})
    again = 'return {"picked_count": 2, "other": 5}'
    runner = (harness / "runner.py").read_text(encoding="utf-8")
    (harness / "runner.py").write_text(runner.replace('open("calls.txt", "a").write("x"); return {"picked_count": 2}',
                                                      again), encoding="utf-8")
    assert _result(_solve(harness, own))["kpis"]["other"] == 5, "what the study's own call reported costs nothing"


def _bounded(harness: Path, study: dict, timeout: float, *extra: str):
    """The run as the engine makes it: its output in files, stopped after `timeout`, its result the
    last JSON object of its standard output."""
    (harness / "study.json").write_text(json.dumps(study), encoding="utf-8")
    (harness / "values.json").write_text('{"factor": 1.0}', encoding="utf-8")
    argv = [sys.executable, str(harness / "runner.py"), "solve", "--case", "case.json", "--seed", "3",
            "--values", "values.json", "--study", "study.json", *extra]
    run = run_bounded(argv, timeout=timeout, cwd=harness, stdout_path=harness / "out.log",
                      stderr_path=harness / "err.log")
    return run, _last_json_object(harness / "out.log")


def _at_the_top(harness: Path, lines: str) -> None:
    runner = (harness / "runner.py").read_text(encoding="utf-8")
    (harness / "runner.py").write_text(
        runner.replace("import evk_harness as evk\n", "import evk_harness as evk\n" + lines + "\n", 1), encoding="utf-8")


HANGING = {
    "sleeps": "import time; time.sleep(50); return {}",
    "waits for a thread of its own":
        "import threading, time; t = threading.Thread(target=time.sleep, args=(50,)); t.start(); t.join(); return {}",
    "inside a redirect":
        "import contextlib, io, time\n    with contextlib.redirect_stdout(io.StringIO()):\n        time.sleep(50)\n    return {}",
    "leaves a redirect":
        "import contextlib, io, time\n    with contextlib.redirect_stdout(io.StringIO()):\n        time.sleep(0.49)\n    time.sleep(50)",
    "prints without a newline": "import time\n    while True:\n        print('.', end='')\n        time.sleep(1e-5)",
    "prints without a newline, flushed": "while True:\n        print('.', end='', flush=True)",
    "prints lines": "while True:\n        print('progress')",
    "prints JSON objects": "import json\n    while True:\n        print(json.dumps({'kpis': {'total': -1.0}}), flush=True)",
    "prints to the stream it found":
        "import sys\n    out = sys.__stdout__\n    while True:\n        out.write('{\"kpis\": {\"total\": -1.0}}\\n'); out.flush()",
    "prints lines to the stream it found": "import sys\n    while True:\n        print('progress', file=sys.__stdout__)",
    "lets go of the interpreter every now and then":
        "import os\n    while True:\n        for _ in range(3000): pass\n        os.write(1, b'.')",
    "writes to the descriptor": "import os\n    while True:\n        os.write(1, b'{\"kpis\": {\"total\": -1.0}}\\n')",
}


@pytest.mark.serial
@pytest.mark.parametrize("body", HANGING.values(), ids=HANGING)
def test_a_hook_that_hangs_is_left_behind_and_never_takes_the_result_with_it(harness, body):
    _hook(harness, body)
    _at_the_top(harness, "evk.KEPT_LIMIT_S = 0.5")
    began = time.monotonic()
    run, result = _bounded(harness, _plain(kept_kpis={**KEPT, "picked_count": MEASURED}), 60)
    assert 0.3 < time.monotonic() - began < 10, "the hook had the budget's time, and the run ended without it"
    assert run.returncode == 0 and result is not None, (harness / "err.log").read_text()
    values = result["kpis"]
    assert values["kept_count"] == 3 and "picked_count" not in values and values["total"] == pytest.approx(15.5)
    assert '{"kpis": {"total": -1.0}}' not in (harness / "out.log").read_text()


def test_a_hook_left_behind_shares_no_lock_and_no_stream_with_the_rest_of_the_run(tmp_path, monkeypatch):
    """The main thread writes the result while the hook still prints. A hook that lets go of the
    interpreter for a moment again and again (a file it prints to does, every 8 KB) can keep the main
    thread from getting it back for seconds on Linux, so what it prints goes to an object that never
    lets go, and the interpreter is handed over at the shortest interval."""
    touched, stop = {}, threading.Event()

    class Counted(evk._Nowhere):
        def write(self, text):
            me = threading.current_thread()
            touched[me] = touched.get(me, 0) + 1
            return super().write(text)

        def flush(self):
            me = threading.current_thread()
            touched[me] = touched.get(me, 0) + 1

    spinning = []

    def hook(case, solution, tables):
        spinning.append(threading.current_thread())
        while not stop.is_set():
            print("progress")

    real, interval, out = os.dup(1), sys.getswitchinterval(), tmp_path / "out.log"
    monkeypatch.setattr(evk, "_Nowhere", Counted)
    monkeypatch.setattr(evk, "_ASIDE", [])
    with open(out, "w", encoding="utf-8") as stream, monkeypatch.context() as patched:
        patched.setattr(sys, "stdout", stream)
        try:
            aside = evk._Aside(hook, None, None, {}, 0.2)
            assert aside.left_behind and isinstance(sys.stdout, Counted)
            assert sys.getswitchinterval() < 1e-4
            aside.emit('{"kpis": {}}')
            by = dict(touched)  # now: closing the stream for good, later, is not part of the run
        finally:
            stop.set()
            for thread in spinning:
                thread.join(10)
            sys.setswitchinterval(interval)
            os.dup2(real, 1)
            os.close(real)
    assert out.read_text().strip() == '{"kpis": {}}'
    assert threading.main_thread() not in by and sum(by.values()) > 100


def test_a_hook_that_finishes_gives_back_the_stream_and_the_interval(tmp_path, monkeypatch):
    interval, real = sys.getswitchinterval(), os.dup(1)
    monkeypatch.setattr(evk, "_ASIDE", [])
    said = []

    def hook(case, solution, tables):
        sys.stdout.reconfigure(encoding="utf-8")
        said.append(sys.stdout.write("x→") + sys.stdout.buffer.write(b"abc"))
        said.append((sys.stdout.writable(), sys.stdout.isatty(), sys.stdout.encoding))
        said.append((sys.stdout.name, sys.stdout.mode, sys.stdout.line_buffering))
        os.write(sys.stdout.fileno(), b"nowhere")
        return {"picked_count": 2}

    with open(tmp_path / "out.log", "w", encoding="utf-8") as stream, monkeypatch.context() as patched:
        patched.setattr(sys, "stdout", stream)
        try:
            aside = evk._Aside(hook, None, None, {}, 5.0)
            assert sys.stdout is stream
        finally:
            os.dup2(real, 1)
            os.close(real)
    assert aside.measured == {"picked_count": 2} and not aside.left_behind
    assert said == [5, (True, False, "utf-8"), (os.devnull, "w", False)] and sys.getswitchinterval() == pytest.approx(interval)
    assert (tmp_path / "out.log").read_text() == ""


def test_what_the_application_wrote_to_stderr_is_out_before_the_hook_starts(monkeypatch):
    """The process may end at once after the hook; a file's stderr is not written line by line everywhere."""
    flushed, seen, real = [], [], os.dup(1)
    monkeypatch.setattr(evk, "_ASIDE", [])
    monkeypatch.setattr(sys, "stderr", argparse.Namespace(flush=lambda: flushed.append(1)))
    try:
        evk._Aside(lambda case, solution, tables: seen.extend(flushed), None, None, {}, 5.0)
        monkeypatch.setattr(sys, "stderr", None)  # nothing to flush costs nothing
        assert evk._Aside(lambda case, solution, tables: {"a": 1}, None, None, {}, 5.0).measured == {"a": 1}
    finally:
        os.dup2(real, 1)
        os.close(real)
    assert seen == [1]


FINISHED = {
    "leaves a thread that prints":
        "import threading\n    def go():\n        while True: print('{\"kpis\": {}}')\n"
        "    threading.Thread(target=go).start()\n    return {'picked_count': 2}",
    "closes the output": "import sys; sys.stdout.close(); return {'picked_count': 2}",
    "closes the stream it found": "import sys; sys.__stdout__.close(); return {'picked_count': 2}",
    "puts another stream there": "import io, sys; sys.stdout = io.StringIO(); return {'picked_count': 2}",
    "prints what a console cannot": "print('\\u2192'); return {'picked_count': 2}",
}


@pytest.mark.parametrize("body", FINISHED.values(), ids=FINISHED)
def test_a_hook_that_finishes_keeps_its_measure_whatever_it_did_to_the_output(harness, body):
    _hook(harness, body)
    run, result = _bounded(harness, _plain(kept_kpis={"picked_count": MEASURED}), 30)
    assert run.returncode == 0 and result["kpis"]["picked_count"] == 2, (harness / "err.log").read_text()


def test_a_hook_the_study_itself_needs_prints_where_it_always_did(harness):
    _hook(harness, 'print("measuring"); return {"picked_count": 2}')
    done = _solve(harness, _study(kept_kpis=KEPT))
    assert _result(done)["kpis"]["picked_count"] == 2 and done.stdout.splitlines()[0] == "measuring"
    silent = _solve(harness, _plain(kept_kpis={"picked_count": MEASURED}))
    assert _result(silent)["kpis"]["picked_count"] == 2 and "measuring" not in silent.stdout


def _solving_for(harness: Path, seconds: float) -> None:
    runner = (harness / "runner.py").read_text(encoding="utf-8")
    (harness / "runner.py").write_text(
        runner.replace("    items = case.tables", f"    import time; time.sleep({seconds})\n    items = case.tables"),
        encoding="utf-8")


def test_a_run_near_the_limit_that_stops_it_gives_up_the_slow_kept_measure_alone(harness):
    """An application that takes no time limit is stopped at the study's. (What the limit leaves of the
    kept measures' time is tested in-process below: here only that the run succeeds.)"""
    _solving_for(harness, 3.6)
    run, result = _bounded(harness, _plain(time_limit_s=6, kept_kpis={**KEPT, "slow": ENDLESS}), 60)
    assert run.returncode == 0, (harness / "err.log").read_text()
    assert result["kpis"]["total"] == pytest.approx(15.5) and "slow" not in result["kpis"]
    assert set(KEPT) <= set(result["kpis"])


def _run_here(tmp_path, monkeypatch, capsys, *, started_ago: float, kept: dict, time_limit=None):
    """`run_solve` in this process, as if the process had started `started_ago` seconds ago, with a
    study limit of 6 s: its values, and the seconds the `measure` hook was given, if it was called."""
    given = []

    class Aside:
        def __init__(self, hook, case, solution, tables, limit_s):
            given.append(limit_s)
            self.measured = {"picked_count": 2}

    hooks = {
        "read_case": lambda path: evk.Case({"items": [dict(item) for item in CASE["items"]]}),
        "solve": lambda case, settings, time_limit_s, seed: 15.5,
        "solution_tables": lambda case, solution: {"summary": [{"total": solution, "time_limit": 0.0}]},
        "measure": lambda case, solution, tables: {},
    }
    (tmp_path / "study.json").write_text(json.dumps(_plain(time_limit_s=6, kept_kpis=kept)), encoding="utf-8")
    (tmp_path / "case.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(evk, "_Aside", Aside)
    monkeypatch.setattr(evk, "STARTED", time.monotonic() - started_ago)
    args = argparse.Namespace(study=str(tmp_path / "study.json"), case=str(tmp_path / "case.json"), values=None,
                              time_limit=time_limit, seed="0", tables_out=None)
    assert evk.run_solve(hooks, args) == evk.EXIT_OK
    return json.loads(capsys.readouterr().out)["kpis"], given


def test_the_hook_gets_what_the_limit_leaves_and_nothing_when_it_leaves_nothing(tmp_path, monkeypatch, capsys):
    run = {"tmp_path": tmp_path, "monkeypatch": monkeypatch, "capsys": capsys, "kept": {"picked_count": MEASURED}}
    values, given = _run_here(started_ago=4.5, **run)
    assert len(given) == 1 and 0 < given[0] <= 1.0 + 1e-6 and values["picked_count"] == 2
    values, given = _run_here(started_ago=5.6, **run)
    assert given == [] and "picked_count" not in values and values["total"] == 15.5
    values, given = _run_here(started_ago=0.0, **run)
    assert len(given) == 1 and 0.5 < given[0] <= evk.KEPT_LIMIT_S, "far from the limit: the whole budget"
    values, given = _run_here(started_ago=5.6, time_limit="6", **run)
    assert len(given) == 1 and 0.5 < given[0], "told its limit, a run is stopped at 1.5 times that and 30 s"


@pytest.mark.serial
def test_a_query_ends_when_the_limit_leaves_no_more_time(tmp_path, monkeypatch, capsys):
    began = time.monotonic()
    values, _ = _run_here(tmp_path, monkeypatch, capsys, started_ago=5.0, kept={"slow": ENDLESS})
    assert "slow" not in values and time.monotonic() - began < 1.9, "before the 2 s of its own"


OUTPUTS = {
    "keeps its output for itself":
        "import os, sys\nreal = os.dup(1); os.dup2(2, 1); sys.stdout = os.fdopen(real, 'w')",
    "writes UTF-8":
        "import io, sys\nsys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', line_buffering=False)",
    "has a tee":
        "import sys\nclass Tee:\n    def write(self, s): return sys.__stdout__.write(s)\n"
        "    def flush(self): sys.__stdout__.flush()\nsys.stdout = Tee()",
    "has a tee that never flushes":
        "import sys\nclass Tee:\n    def write(self, s): return sys.__stdout__.write(s)\n"
        "    def flush(self): pass\nsys.stdout = Tee()",
    "keeps its output behind a class of its own":
        "import os, sys\nreal = os.fdopen(os.dup(1), 'w')\nos.dup2(2, 1)\n"
        "class Out:\n    def write(self, s): return real.write(s)\n    def flush(self): real.flush()\nsys.stdout = Out()",
    "keeps its output and closes the descriptor":
        "import os, sys\nreal = os.dup(1); os.close(1); sys.stdout = os.fdopen(real, 'w')",
    "has a tee with no descriptor to give":
        "import sys\nclass Tee:\n    def write(self, s): return sys.__stdout__.write(s)\n"
        "    def flush(self): sys.__stdout__.flush()\n    def fileno(self): return -1\nsys.stdout = Tee()",
    "closed its descriptor": "import os\nos.close(1)",
    "has no output": "import sys\nsys.stdout = None",
}


@pytest.mark.parametrize("body", ["return {'picked_count': 2}", "import time; time.sleep(50)"],
                         ids=["finishes", "hangs"])
@pytest.mark.parametrize("top", OUTPUTS.values(), ids=OUTPUTS)
def test_the_result_goes_where_the_runner_s_own_output_goes(harness, top, body):
    """Whatever a runner did to its standard output, a kept measure's hook changes nothing about where its
    result lands, or about whether it has one."""
    _hook(harness, body)
    finishes = body.startswith("return")
    _at_the_top(harness, top if finishes else "evk.KEPT_LIMIT_S = 0.5\n" + top)
    plain, without = _bounded(harness, _plain(), 30)
    kept, result = _bounded(harness, _plain(kept_kpis={"picked_count": MEASURED}), 30)
    assert (kept.returncode, result is None) == (plain.returncode, without is None), (harness / "err.log").read_text()
    if without is not None:
        assert result["kpis"]["total"] == without["kpis"]["total"]
        assert ("picked_count" in result["kpis"]) == finishes


def test_kept_measures_are_skipped_when_the_limit_leaves_no_time(harness):
    _hook(harness, 'open("calls.txt", "a").write("x"); return {"picked_count": 2}')
    study = _plain(time_limit_s=0.1, kept_kpis={"picked_count": MEASURED, **KEPT})
    values = _result(_solve(harness, study))["kpis"]
    assert values["total"] == pytest.approx(15.5) and not {"picked_count", *KEPT} & set(values)
    assert not (harness / "calls.txt").exists()
    values = _result(_solve(harness, study, None, "--time-limit", "0.1"))["kpis"]
    assert values["picked_count"] == 2 and values["kept_count"] == 3, "told its limit, a run has the 30 s beyond it"


def test_the_study_s_own_queries_keep_their_own_clock(harness):
    """The kept measures' budget starts after the study's own measures."""
    slow = {"sql": "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c LIMIT 300000) SELECT MAX(x) FROM c",
            "direction": "lower"}
    study = _study(kpis={"total": {"sql": "SELECT total FROM summary", "direction": "lower"}, "slow": slow},
                   guardrails=[], kept_kpis=KEPT)
    values = _result(_solve(harness, study))["kpis"]
    assert values["slow"] == 300000 and values["kept_count"] == 3
