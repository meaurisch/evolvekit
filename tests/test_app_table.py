"""The Combinations table's logic (`static/js/pages/study-table.js`, pure) and the page's value formatter
(`EK.value`), under node. The fast tests use a document written by hand (every state, a code study, a data
change, rows without settings); the ones on the made-up studies' documents are `slow`."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_app_page import STUDY_PAGE, _contrast, _page_function, _study

STATIC = Path(__file__).resolve().parents[1] / "evolvekit" / "app" / "static"
NODE_GLOBALS = ("var window = {}, document = {addEventListener: function () {}}, navigator = {}, "
                "location = {href: 'http://127.0.0.1/', hash: '', search: ''};")


def _run(*parts: str, data: object = None):
    """Run core.js and the table's script under node; the last part prints JSON. `DOC` is `data`."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not on PATH")
    scripts = [(STATIC / "js" / name).read_text(encoding="utf-8") for name in ("core.js", "pages/study-table.js")]
    script = "\n".join([NODE_GLOBALS, *scripts, "var EK = window.EK, T = EK.study.table;", f"var DOC = {json.dumps(data)};", *parts])
    done = subprocess.run([node, "-"], input=script, capture_output=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _row(n, state="full", pct=None, **more):
    row = {"id": f"g000-c{n:04d}", "n": n, "round": 1 + n // 5, "state": state, "why": "", "reason": None, "by": "search", "change_pct": pct,
           "measures": {"cost": 100 - (pct or 0)} if pct is not None else {}, "settings": {"size": n * 10, "mode": "fast", "keep": bool(n % 2)},
           "differs": ["size"], "checked": None, "best": False}
    return {**row, **more}


def document() -> dict:
    """Every state; two measures; a number, a choice and an on/off setting; a data change; one row with no settings."""
    rows = [
        _row(1, pct=2.0), _row(2, pct=9.5, best=True), _row(3, "quick", 4.0, measures={"cost": 96.0}, on=3, today={"cost": 101.0}),
        _row(4, "failed", None, why="Ran out of time.", reason="time"), _row(5, "out", 7.0, why="Same as 2.", reason="twin"),
        _row(6, "running"), _row(7, pct=-3.0), _row(8, pct=9.5), _row(9, pct=None, measures={"cost": 90.0}),
        _row(10, "failed", None, why="Broke a rule.", reason="rule"), _row(11, pct=1.0, settings={}, differs=[]),
        _row(12, pct=5.0, settings={"size": 5, "mode": "slow"}, texts={"mode": "slower (x2)"}, by="ai"),
    ]
    rows[8]["settings"]["mode"] = 3  # a choice that holds a number among its words
    return {
        "run": "r", "live": False, "bakeoff": False,
        "measures": [{"name": "time", "label": "Time", "unit": "s", "direction": "lower", "goal": False, "help": ""},
                     {"name": "cost", "label": "Cost", "unit": "km", "direction": "lower", "goal": True, "help": "Distance"}],
        "settings": [{"name": "size", "label": "Size", "type": "int", "today": 40, "low": 1, "high": 99, "choices": None, "help": "", "today_text": "40"},
                     {"name": "mode", "label": "Mode", "type": "choice", "today": "fast", "choices": ["fast", "slow", 3], "help": ""},
                     {"name": "keep", "label": "Keep", "type": "bool", "today": False, "help": ""},
                     {"name": "cost", "label": "Cost limit", "type": "float", "today": 1.5, "help": ""}],
        "start": {"id": "g000-c0000", "n": 0, "measures": {"cost": 100.0, "time": 12.0}, "settings": {}},
        "counts": {"all": 12, "running": 1, "full": 7, "quick": 1, "failed": 2, "out": 1},
        "rows": rows,
    }


def code_document() -> dict:
    doc = document()
    doc["settings"] = []
    for r in doc["rows"]:
        r["settings"], r["differs"] = {}, []
        r["diff_stat"] = {"added": r["n"], "removed": 1, "files": 1}
    return doc


def test_the_columns_come_in_the_specs_order_goal_first_a_setting_called_like_a_measure_apart():
    cols = _run("console.log(JSON.stringify(T.columns(DOC).map(function (c) { return [c.key, c.group]; })));", data=document())
    assert cols == [["pick", "fixed"], ["n", "fixed"], ["state", "fixed"], ["why", "fixed"], ["m:cost", "measure"], ["m:time", "measure"],
                    ["s:size", "setting"], ["s:mode", "setting"], ["s:keep", "setting"], ["s:cost", "setting"], ["round", "round"], ["by", "by"]]


def test_the_columns_carry_today_the_unit_and_the_alignment():
    cols = _run("console.log(JSON.stringify(T.columns(DOC)));", data=document())
    by = {c["key"]: c for c in cols}
    assert by["m:cost"]["today"] == 100.0 and by["m:cost"]["unit"] == "km" and by["m:cost"]["align"] == "right" and by["m:cost"]["goal"]
    assert by["s:mode"]["today"] == "fast" and by["s:mode"]["align"] == "left" and by["s:size"]["align"] == "right"
    assert [c["key"] for c in cols if c["group"] == "fixed" and c.get("frozen")] == ["pick", "n", "state"]
    assert by["m:cost"]["help"] == "Distance"


def test_a_code_study_has_one_change_column_instead_of_settings():
    cols = _run("console.log(JSON.stringify(T.columns(DOC).map(function (c) { return c.key; })));", data=code_document())
    assert cols == ["pick", "n", "state", "why", "m:cost", "m:time", "change", "round", "by"]


def test_rows_without_settings_and_a_study_without_any_have_no_setting_columns():
    doc = document()
    doc["settings"] = []
    cols = _run("console.log(JSON.stringify(T.columns(DOC).map(function (c) { return c.key; })));", data=doc)
    assert cols == ["pick", "n", "state", "why", "m:cost", "m:time", "round", "by"]


def test_proposed_by_ai_is_offered_only_when_a_row_says_ai_and_stays_off_until_asked():
    doc = document()
    for r in doc["rows"]:
        r["by"] = "search" if r["by"] == "ai" else r["by"]
    assert "by" not in _run("console.log(JSON.stringify(T.columns(DOC).map(function (c) { return c.key; })));", data=doc)
    shown = _run("var c = T.columns(DOC); console.log(JSON.stringify([T.shownColumns(c, {}).map(function (x) { return x.key; }),"
                 " T.shownColumns(c, {shown: ['by']}).map(function (x) { return x.key; })]));", data=document())
    assert "by" not in shown[0] and shown[1][-1] == "by"


def test_hidden_columns_go_but_the_fixed_ones_stay_and_only_changed_keeps_the_settings_that_differ():
    shown = _run("var c = T.columns(DOC), rows = DOC.rows.slice(0, 3);"
                 "console.log(JSON.stringify([T.shownColumns(c, {hidden: ['m:time', 's:mode', 'n']}).map(function (x) { return x.key; }),"
                 " T.shownColumns(c, {onlyChanged: true}, rows).map(function (x) { return x.key; })]));", data=document())
    assert "m:time" not in shown[0] and "s:mode" not in shown[0] and "n" in shown[0], "a fixed column cannot be hidden"
    assert [k for k in shown[1] if k.startswith("s:")] == ["s:size"]


def _keys(state: dict, doc: dict | None = None) -> list[int]:
    return _run(f"console.log(JSON.stringify(T.rows(DOC, {json.dumps(state)}).map(function (r) {{ return r.n; }})));", data=doc or document())


def test_the_default_sort_is_the_goal_best_first_ties_by_number_and_failed_and_out_last():
    # 2 and 8 tie on 9.5; 9 has only a value (90); 6 is running and has none; 5 (out) has a percent, 4 and 10 (failed) none
    order = _keys({})
    assert order[:7] == [2, 8, 12, 3, 1, 11, 7]
    assert order[7:9] == [9, 6], "a value with no percent follows the percents, then a row with nothing"
    assert order[9:] == [5, 4, 10], "failed and left out last, still by the goal among themselves"


@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_failed_and_out_rows_are_last_on_the_goal_whichever_way(direction):
    order = _keys({"sort": {"key": "m:cost", "dir": direction}})
    assert sorted(order[-3:]) == [4, 5, 10]
    assert order[0] == (7 if direction == "asc" else 2)


@pytest.mark.parametrize("key", ["m:time", "s:size", "s:mode", "s:keep", "round", "m:cost", "why", "by"])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_missing_values_are_last_whichever_way_and_every_row_is_kept(key, direction):
    doc = document()
    order = _keys({"sort": {"key": key, "dir": direction}}, doc)
    assert sorted(order) == list(range(1, 13))
    col = {"m:time": lambda r: r["measures"].get("time"), "s:size": lambda r: r["settings"].get("size"), "s:mode": lambda r: r["settings"].get("mode"),
           "s:keep": lambda r: r["settings"].get("keep"), "round": lambda r: r["round"], "m:cost": lambda r: r["measures"].get("cost"),
           "why": lambda r: r["why"] or None, "by": lambda r: r["by"]}[key]
    by_n = {r["n"]: r for r in doc["rows"]}
    flags = [col(by_n[n]) is None for n in order]
    if key != "m:cost":  # the goal also puts failed and out last; the others only the missing
        assert flags == sorted(flags), "missing values come last"


def test_a_number_a_choice_and_an_on_off_setting_sort():
    assert _keys({"sort": {"key": "s:size", "dir": "asc"}})[:4] == [12, 1, 2, 3]  # 5, 10, 20, 30; row 11 has none: last
    assert _keys({"sort": {"key": "s:size", "dir": "asc"}})[-1] == 11
    mode = _keys({"sort": {"key": "s:mode", "dir": "asc"}})
    assert mode[0] == 9, "a number in a choice sorts before the words"
    keep = _keys({"sort": {"key": "s:keep", "dir": "asc"}})
    assert keep[:5] == [2, 4, 6, 8, 10] and keep[5:10] == [1, 3, 5, 7, 9], "off before on, ties by number"
    assert _keys({"sort": {"key": "s:size", "dir": "desc"}})[:2] == [10, 9]


def test_a_number_a_choice_and_an_on_off_setting_filter():
    assert _keys({"filters": [{"column": "s:size", "op": "above", "value": 101}]}) == []
    assert sorted(_keys({"filters": [{"column": "s:size", "op": "above", "value": 90}]})) == [9, 10]
    assert sorted(_keys({"filters": [{"column": "s:size", "op": "below", "value": 20}]})) == [1, 2, 12], "at most"
    assert sorted(_keys({"filters": [{"column": "s:mode", "op": "is", "value": "slow"}]})) == [12]
    assert sorted(_keys({"filters": [{"column": "s:mode", "op": "one_of", "value": ["slow", 3]}]})) == [9, 12]
    assert sorted(_keys({"filters": [{"column": "s:keep", "op": "is", "value": "on"}]})) == [1, 3, 5, 7, 9]
    assert sorted(_keys({"filters": [{"column": "s:size", "op": "is", "value": "30"}]})) == [3]


def test_a_filter_on_the_goal_is_the_percent_in_the_goals_words_and_a_row_without_one_never_matches():
    assert sorted(_keys({"filters": [{"column": "m:cost", "op": "above", "value": 5}]})) == [2, 5, 8, 12]
    assert sorted(_keys({"filters": [{"column": "m:cost", "op": "below", "value": 0}]})) == [7]
    assert 9 not in _keys({"filters": [{"column": "m:cost", "op": "above", "value": -100}]})


def test_filters_are_joined_by_and_with_the_chip_and_the_reason():
    f = [{"column": "m:cost", "op": "above", "value": 4}, {"column": "s:size", "op": "below", "value": 60}]
    assert sorted(_keys({"filters": f})) == [2, 3, 5, 12]
    assert _keys({"chip": "out", "filters": f}) == [5]
    assert _keys({"chip": "failed", "why": "time"}) == [4]
    assert _keys({"why": "rule"}) == [10]
    assert _keys({"filters": [{"column": "nope", "op": "is", "value": 1}]}) == _keys({}), "an unknown column is ignored"


def test_the_chips_rows_are_the_documents_counts():
    """Each chip leaves the rows of its state and no other, as many as the document counts (written down here, not taken
    from the rows)."""
    out = _run("var out = {};"
               "T.CHIPS.forEach(function (c) { out[c] = T.rows(DOC, {chip: c}).map(function (r) { return r.n; }).sort(function (a, b) { return a - b; }); });"
               "console.log(JSON.stringify(out));", data=document())
    assert out == {"all": list(range(1, 13)), "running": [6], "full": [1, 2, 7, 8, 9, 11, 12], "quick": [3], "failed": [4, 10], "out": [5]}
    counts = {"all": 12, "running": 1, "full": 7, "quick": 1, "failed": 2, "out": 1}
    assert {chip: len(ns) for chip, ns in out.items()} == counts == document()["counts"]


def test_a_value_only_goal_row_sorts_by_the_value_in_the_goals_direction():
    doc = document()
    doc["rows"] = [_row(1, pct=None, measures={"cost": 90.0}), _row(2, pct=None, measures={"cost": 80.0}), _row(3, pct=1.0), _row(4)]
    doc["counts"] = {"all": 4, "running": 0, "full": 4, "quick": 0, "failed": 0, "out": 0}
    assert _keys({}, doc) == [3, 2, 1, 4], "a lower goal: 80 beats 90, after the one with a percent, a row with nothing last"
    assert _keys({"sort": {"key": "m:cost", "dir": "asc"}}, doc) == [3, 1, 2, 4], "the percent first, then the values, the worst first; nothing last"


def test_a_page_beyond_the_end_clamps_and_pages_say_from_to_of():
    out = _run("var l = []; for (var i = 1; i <= 60; i++) l.push({n: i});"
               "var p = function (n) { var r = T.page(l, n); return [r.from, r.to, r.of, r.page, r.pages, r.rows.length]; };"
               "console.log(JSON.stringify([p(1), p(3), p(9), p(0), p(-2), p('2'), T.page([], 4), T.page(l.slice(0, 26), 2).rows.length, T.clamp(5, 10, 25)]));",
               data=None)
    assert out[:6] == [[1, 25, 60, 1, 3, 25], [51, 60, 60, 3, 3, 10], [51, 60, 60, 3, 3, 10], [1, 25, 60, 1, 3, 25], [1, 25, 60, 1, 3, 25], [26, 50, 60, 2, 3, 25]]
    assert out[6] == {"rows": [], "from": 0, "to": 0, "of": 0, "page": 1, "pages": 1}
    assert out[7] == 1 and out[8] == 1


def test_the_address_round_trips_and_leaves_out_what_is_the_default():
    state = {"chip": "failed", "why": "error-ab12", "sort": {"key": "m:cost", "dir": "asc"}, "open": 14}
    out = _run(f"var s = {json.dumps(state)}, a = T.address(s);"
               "console.log(JSON.stringify([a, T.fromAddress(a), T.address(T.fromAddress(a)), T.address({chip: 'all'}),"
               " T.fromAddress(new URLSearchParams(a).toString()), T.fromAddress({state: 'bogus', n: 'x', sort: 'nope', why: ''}),"
               " T.fromAddress({sort: 's:a:b:desc'}), T.address({open: 0})]));")
    a = {"state": "failed", "why": "error-ab12", "sort": "m:cost:asc", "n": "14"}
    assert out[0] == a and out[1] == state and out[2] == a and out[3] == {}
    assert out[4] == state
    assert out[5] == {}
    assert out[6] == {"sort": {"key": "s:a:b", "dir": "desc"}}
    assert out[7] == {"n": "0"}
    best = _run("console.log(JSON.stringify([T.address({sort: {key: 'm:cost', dir: 'desc'}}, DOC), T.address({sort: {key: 'm:cost', dir: 'asc'}}, DOC)]));", data=document())
    assert best == [{}, {"sort": "m:cost:asc"}], "the default sort is left out"


def test_differ_names_the_settings_two_rows_do_not_share():
    out = _run("var a = DOC.rows[0], b = DOC.rows[11], c = DOC.rows[10];"
               "console.log(JSON.stringify([T.differ(a, b, DOC.settings), T.differ(a, a, DOC.settings), T.differ(a, c, ['size', 'mode']), T.differ(c, c, DOC.settings)]));",
               data=document())
    assert out == [["size", "mode", "keep"], [], ["size", "mode"], []]


def test_a_code_study_sorts_its_change_column_by_the_lines_added_then_those_removed():
    """Never by a sum: +3 and -9 is after +4 and -1, and nothing of it is one number."""
    doc = code_document()
    for n, added, removed in ((1, 4, 1), (2, 3, 9), (3, 4, 2), (4, 0, 30)):
        doc["rows"][n - 1]["diff_stat"] = {"added": added, "removed": removed, "files": 1}
    doc["rows"][4]["diff_stat"] = None
    assert [n for n in _keys({"sort": {"key": "change", "dir": "desc"}}, doc) if n < 6] == [3, 1, 2, 4, 5]
    assert [n for n in _keys({"sort": {"key": "change", "dir": "asc"}}, doc) if n < 6] == [4, 2, 1, 3, 5], "without one last, whichever way"
    assert _run("var c = T.columns(DOC).filter(function (c) { return c.code; })[0];"
                "console.log(JSON.stringify([T.cell(c, DOC.rows[2]), T.ops(c).length, T.cell(c, DOC.rows[4]) === undefined]));", data=doc) == [
                    {"added": 4, "removed": 2, "files": 1}, 0, True]


def test_a_code_study_without_a_change_yet_is_a_code_study_to_every_question():
    """None of its rows has a `diff_stat` yet: the page says so (`opts`), and the Change column is there to sort by."""
    doc = code_document()
    for row in doc["rows"]:
        row["diff_stat"] = None
    out = _run("""var code = {code: true}, by = {key: "change", dir: "desc"};
      console.log(JSON.stringify([T.rows(DOC, {sort: by}, code).map(function (r) { return r.n; }), T.sortWords(DOC, by, code), T.nextSort(DOC, by, "change", code), T.nextSort(DOC, null, "change", code),
        T.reconcile({sort: by}, DOC, code).state, T.reconcile({sort: by}, DOC).state]));""", data=doc)
    assert out[0] == list(range(1, 13)), "by number: none has a change"
    assert out[1] == "change, most added first" and out[2] == {"key": "change", "dir": "asc"} == out[3] and out[4] == {"sort": {"key": "change", "dir": "desc"}} and out[5] == {}


def test_the_conditions_a_column_offers():
    out = _run("var o = {}; T.columns(DOC).forEach(function (c) { o[c.key] = T.ops(c).map(function (x) { return x.op; }); }); console.log(JSON.stringify(o));",
               data=document())
    assert out["s:size"] == out["s:cost"] == out["m:time"] == ["above", "below", "is"] and out["m:cost"] == ["above", "below"], "a percent is never just so"
    assert out["s:mode"] == ["is", "one_of"] and out["s:keep"] == ["is"], "no above or below on a choice or a switch"
    assert out["pick"] == out["why"] == out["round"] == out["n"] == []


def test_a_filter_exists_only_once_its_value_is_one():
    out = _run("""var by = {}; T.columns(DOC).forEach(function (c) { by[c.key] = c; });
      function f(key, op, raw) { return T.filterOf(by[key], op, raw); }
      console.log(JSON.stringify([f("s:size", "above", " 12,5 "), f("s:size", "above", "lots"), f("s:size", "above", ""), f("s:size", "one_of", ["1"]),
        f("s:keep", "is", "on"), f("s:keep", "is", "maybe"), f("s:mode", "is", "slow"), f("s:mode", "is", "3"), f("s:mode", "is", "warp"),
        f("s:mode", "one_of", ["fast", "3"]), f("s:mode", "one_of", []), f("s:mode", "one_of", "fast, slow"), f("s:mode", "above", "1"), f("m:cost", "below", "-2")]));""",
               data=document())
    assert out[0] == {"filter": {"column": "s:size", "op": "above", "value": 12.5}}
    assert [o["error"] for o in out[1:4]] == ["Type a number.", "Type a number.", "Choose a condition."]
    assert out[4] == {"filter": {"column": "s:keep", "op": "is", "value": True}} and out[5] == {"error": "Choose a value."}
    assert out[6] == {"filter": {"column": "s:mode", "op": "is", "value": "slow"}} and out[7] == {"filter": {"column": "s:mode", "op": "is", "value": 3}}
    assert out[8] == {"error": "Choose a value."} and out[9] == {"filter": {"column": "s:mode", "op": "one_of", "value": ["fast", 3]}}
    assert out[10] == out[11] == {"error": "Choose at least one value."} and out[12] == {"error": "Choose a condition."}
    assert out[13] == {"filter": {"column": "m:cost", "op": "below", "value": -2}}
    doc = document()
    doc["rows"][0]["settings"]["mode"] = "a, b"
    assert _keys({"filters": [{"column": "s:mode", "op": "one_of", "value": ["a, b"]}]}, doc) == [1], "a value with a comma is one value"


def test_a_filter_in_words():
    out = _run("""var by = {}; T.columns(DOC).forEach(function (c) { by[c.key] = c; });
      function w(key, op, v) { return T.filterWords(by[key], {column: key, op: op, value: v}); }
      console.log(JSON.stringify([w("m:cost", "above", 3), w("m:cost", "below", 3), w("m:cost", "above", -2), w("m:time", "below", 1200), w("s:size", "is", 5),
        w("s:keep", "is", false), w("s:mode", "one_of", ["fast", 3])]));""", data=document())
    assert out == ["Cost at least 3 % lower", "Cost at most 3 % lower", "Cost at most 2 % higher", "Time at most 1,200 s", "Size equal to 5",
                   "Keep is off", "Mode one of fast, 3"]


def test_what_an_address_asks_for_and_the_document_does_not_have_is_dropped():
    out = _run("""function r(s) { return T.reconcile(s, DOC); }
      console.log(JSON.stringify([r({chip: "failed", why: "time", sort: {key: "s:size", dir: "asc"}, open: 12, page: 2}), r({why: "nope", sort: {key: "s:gone", dir: "asc"}, open: 900}),
        r({why: "rule"}), r({chip: "full", why: "rule"}), r({sort: {key: "pick", dir: "asc"}}), r({open: 0}), r({})]));""", data=document())
    assert out[0] == {"state": {"chip": "failed", "why": "time", "sort": {"key": "s:size", "dir": "asc"}, "open": 12, "page": 2}, "lost": None}
    assert out[1] == {"state": {}, "lost": 900}
    assert out[2]["state"] == out[3]["state"] == {"chip": "failed", "why": "rule"}, "the chip is the one its rows are under"
    assert out[4]["state"] == {} and out[5] == {"state": {"open": 0}, "lost": None} and out[6] == {"state": {}, "lost": None}


def test_a_head_sorts_its_best_side_first_and_a_second_click_reverses():
    out = _run("""function next(key, now) { return T.nextSort(DOC, now, key); }
      console.log(JSON.stringify([next("m:cost", null), next("m:cost", {key: "m:cost", dir: "asc"}), next("m:time", null), next("s:size", null), next("s:size", {key: "s:size", dir: "asc"}),
        ["m:cost:desc", "m:cost:asc", "m:time:asc", "s:size:desc", "s:mode:asc", "s:keep:asc", "state:asc", "n:asc", "why:desc"].map(function (k) {
          var at = k.lastIndexOf(":"); return T.sortWords(DOC, {key: k.slice(0, at), dir: k.slice(at + 1)}); })]));""", data=document())
    assert out[0] == {"key": "m:cost", "dir": "asc"}, "it opens sorted by the goal, best first: a click on it is the second"
    assert out[1] == {"key": "m:cost", "dir": "desc"} and out[2] == {"key": "m:time", "dir": "asc"} and out[3]["dir"] == "asc" and out[4]["dir"] == "desc"
    assert out[5] == ["cost, best first", "cost, best last", "time, smallest first", "size, largest first", "mode, A to Z", "keep, off first", "state, running first",
                      "number, smallest first", "why it stopped, Z to A"]


def test_what_changed_in_the_rows_of_a_page():
    out = _run("""var was = [{id: "a", cls: "", cells: ["1", "2"]}, {id: "b", cls: "", cells: ["3", "4"]}, {id: "c", cls: "", cells: ["5", "6"]}];
      function after(list) { return T.changes(was, list); }
      console.log(JSON.stringify([after(was), after([was[0], {id: "b", cls: "is-picked", cells: ["3", "9"]}, was[2]]), after([was[2], was[0], {id: "d", cls: "", cells: ["7", "8"]}]),
        after([{id: "a", cls: "", cells: ["1"]}])]));""")
    assert out[0] == {"gone": [], "rows": [{"id": i, "fresh": False, "cells": [], "cls": False} for i in "abc"]}
    assert out[1]["rows"][1] == {"id": "b", "fresh": False, "cells": [1], "cls": True}
    assert out[2]["gone"] == ["b"] and [r["fresh"] for r in out[2]["rows"]] == [False, False, True]
    assert out[3] == {"gone": ["a", "b", "c"], "rows": [{"id": "a", "fresh": True, "cells": [], "cls": False}]}, "other columns: the row is new"


# ---------------------------------------------------------------------------------------------- EK.value

VALUES = [True, False, "text", "", "on", 0, 7, -7, 1000, 1248920, -1234567, 999999, 1e14, 12345678901234, 0.5, 0.923184, 0.9231844, 123.456789,
          1234.5678, 1234567.5, 100000.5, 999999.7, 99999.95, 0.0001, 0.00012345, 0.00009, 0.000099996, 1e-5, 1.5e-7, 5e-10, 1e20, 1.5e20, 1e15, 3e15,
          -0.25, -0.000123456, 2.5, 0.1 + 0.2, 1 / 3, 2 / 3 * 1000, 12.0, 1e6 + 0.5, 123456.5, 123455.5, 0.00015]


def test_the_page_formats_a_value_as_the_servers_describe_value_does():
    from evolvekit.app.jobs import _describe_value

    out = _run(f"console.log(JSON.stringify({json.dumps(VALUES)}.map(EK.value)));")
    for value, got in zip(VALUES, out, strict=True):
        if isinstance(value, float) and value == int(value) and abs(value) >= 1e15:
            continue  # JSON cannot tell 1e15 the integer from 1e15 the float; a whole number there reads as the float
        assert got == _describe_value(value), (value, got, _describe_value(value))


def test_a_missing_value_is_blank_and_not_a_word():
    assert _run("console.log(JSON.stringify([EK.value(null), EK.value(undefined)]));") == ["", ""]


# ---------------------------------------------------------------------------------------------- the speed


def _big(rows: int = 500, settings: int = 20) -> dict:
    import random

    rng = random.Random(7)
    names = [f"s{i}" for i in range(settings)]
    kinds = [("int", lambda: rng.randint(1, 5000)), ("float", lambda: rng.random() * 3), ("bool", lambda: rng.random() < 0.5),
             ("choice", lambda: rng.choice(["a", "b", "c", 4]))]
    spec = [(name, kinds[i % 4]) for i, name in enumerate(names)]
    out = []
    for n in range(1, rows + 1):
        pct = None if rng.random() < 0.1 else rng.uniform(-5, 12)
        out.append({"id": f"c{n}", "n": n, "round": n // 12, "state": rng.choice(["full", "full", "quick", "failed", "out"]), "why": "", "reason": None,
                    "by": "search", "change_pct": pct, "measures": {"m0": rng.random(), "m1": rng.random() * 9, "m2": rng.random()},
                    "settings": {name: kind[1]() for name, kind in spec}, "differs": names[:3]})
    return {"measures": [{"name": f"m{i}", "label": f"M{i}", "unit": "", "direction": "lower", "goal": i == 0} for i in range(3)],
            "settings": [{"name": name, "label": name, "type": kind[0], "today": None} for name, kind in spec], "start": {"measures": {}},
            "counts": {}, "rows": out}


def test_a_sort_of_500_by_20_takes_under_100_ms():
    out = _run("var cols = T.columns(DOC).filter(function (c) { return c.sort; }), times = [];"
               "cols.forEach(function (c) { ['asc', 'desc'].forEach(function (d) {"
               " var all = [];"
               " for (var i = 0; i < 20; i++) { var t = performance.now(); T.rows(DOC, {sort: {key: c.key, dir: d}}); all.push(performance.now() - t); }"
               " all.sort(function (a, b) { return a - b; });"
               " times.push({key: c.key, dir: d, median: all[10], worst: all[19]}); }); });"
               "console.log(JSON.stringify(times));", data=_big())
    median = sorted(t["median"] for t in out)[len(out) // 2]
    worst = max(t["worst"] for t in out)
    print(f"\nsort of 500 x 20: median {median:.2f} ms, worst {worst:.2f} ms over {len(out)} column/direction pairs")
    assert max(t["median"] for t in out) < 100 and worst < 100


# ---------------------------------------------------------------------------------------------- the made-up studies' documents


@pytest.mark.slow
def test_the_chips_and_the_default_sort_hold_on_every_made_up_study(study_documents):
    checked = 0
    for state, docs in study_documents.items():
        doc = docs["combinations"]
        out = _run("var o = {}; ['all', 'running', 'full', 'quick', 'failed', 'out'].forEach(function (c) { o[c] = T.rows(DOC, {chip: c}).length; });"
                   "var all = T.rows(DOC, {}), pct = all.map(function (r) { return [r.state, r.change_pct]; });"
                   "console.log(JSON.stringify([o, pct, T.columns(DOC).map(function (c) { return c.key; })]));", data=doc)
        counts, pct, keys = out
        assert counts == {k: doc["counts"][k] for k in counts}, state
        assert len(pct) == doc["counts"]["all"], state
        last = [i for i, (s, p) in enumerate(pct) if s in ("failed", "out")]
        assert last == list(range(len(pct) - len(last), len(pct))), (state, "failed and out come last")
        seen = [p for s, p in pct if s not in ("failed", "out") and p is not None]
        assert seen == sorted(seen, reverse=True), state
        assert keys[:4] == ["pick", "n", "state", "why"] and keys.count("round") == 1, state
        if doc["rows"]:
            checked += 1
    assert checked >= 4


@pytest.mark.slow
def test_a_code_study_of_the_made_up_ones_has_the_change_column(study_documents):
    doc = study_documents["code"]["combinations"]
    keys = _run("console.log(JSON.stringify(T.columns(DOC).map(function (c) { return c.key; })));", data=doc)
    assert "change" in keys and not [k for k in keys if k.startswith("s:")]


# ---------------------------------------------------------------------------------------------- the table on the page

PAGE = """
  function open(doc, o) {
    study(Object.assign({combos: doc, status: {phase: doc.live ? "search" : "done", runs: {reasons: [
      {key: "time", label: "Out of time", words: "Ran out of time.", state: "failed", ids: [{id: "g000-c0004", n: 4}]},
      {key: "rule", label: "Broke a rule", words: "Broke a rule.", state: "failed", ids: []}, {key: "twin", label: "Same as another", state: "out", ids: []}]}}}, o));
    S.st.view = "combinations";
    S.st.table = S.newTable({});
  }
  function tab() { return String(S.viewHtml("combinations")); }
"""


def _tab(doc: dict, *parts: str):
    """The tab under node, over `doc` (by hand): `tab()` is its markup, `S.st.table` its state, `S.combinationActs()` what is pressed."""
    return _study(PAGE, f"var DOC = {json.dumps(doc)}; open(DOC);", *parts)


def _cells(markup: str, n: int) -> dict[str, str]:
    """A row's cells by the head's columns, as markup."""
    keys = re.findall(r'data-act="sort" data-arg="([^"]+)"', markup[:markup.index("</thead>")])
    row = re.search(rf'<tr data-act="row" data-arg="g000-c{n:04d}".*?</tr>', markup, re.S)[0]
    cells = re.findall(r"<t[dh].*?</t[dh]>", row, re.S)
    return dict(zip(["pick", *keys], cells))


def _plain(markup: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", markup)).strip()


def test_it_is_a_real_table_with_header_cells_and_its_sort_said():
    out = _tab(document(), "process.stdout.write(JSON.stringify(tab()));")
    head = out[out.index("<thead"):out.index("</thead>")]
    assert len(re.findall(r'<th scope="col"', head)) == 11 and 'scope="colgroup"' in head, "pick, No., State, Why, 2 measures, 4 settings, round"
    assert head.count("aria-sort") == 1 and re.search(r'aria-sort="descending"[^>]*><button[^>]*data-arg="m:cost"', head)
    assert len(re.findall(r'class="[^"]*is-frozen c-(?:pick|n|state)', head)) == 3, "the first three columns stay"
    assert 'class="combo-scroll" id="combo-scroll" tabindex="0" role="region"' in out, "scrolled with the keyboard too"
    assert _plain(_cells(out, 2)["n"]) == "2" and '<th scope="row"' in _cells(out, 2)["n"] and 'href="#/study/t?run=r1&amp;view=combinations&amp;n=2"' in _cells(out, 2)["n"]
    assert "today 100 km" in _plain(head) and "today fast" in _plain(head) and "today off" in _plain(head)
    assert 'title="Every combination, whatever the filter shows"' in out and "/api/studies/t/download/combinations?run=r1" in out
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.combo-table \.is-frozen \{[^}]*position: sticky", css) and ".combo-table .c-state::after" in css, "a shadow at the edge"
    for part in (".seg-chip:focus-visible", ".combo-scroll:focus-visible"):
        assert part in css


def test_a_cell_says_its_value_in_the_one_formatter_tinted_where_it_differs():
    doc = document()
    doc["rows"][0]["settings"]["size"] = 12345.678
    out = _tab(doc, "process.stdout.write(JSON.stringify(tab()));")
    one, words, none = _cells(out, 1), _cells(out, 12), _cells(out, 11)
    assert 'is-changed"><span>12,345.7</span>' in one["s:size"] and _plain(one["s:mode"]) == "fast" and "is-same" in one["s:mode"] and _plain(one["s:keep"]) == "on"
    assert _plain(words["s:mode"]) == "slower (x2)", "a data change's own words"
    assert _plain(none["s:size"]) == "" == _plain(none["s:keep"]) and "·" not in none["s:size"], "values that were not kept are blank"
    assert _plain(one["s:cost"]) == "", "nor is a missing one a dot"
    only = _tab(doc, "S.st.table.onlyChanges = true; process.stdout.write(JSON.stringify(tab()));")
    assert _plain(_cells(only, 1)["s:mode"]) == "·" and _plain(_cells(only, 1)["s:size"]) == "12,345.7" and _plain(_cells(only, 11)["s:size"]) == ""


def test_the_goals_cell_is_a_bar_from_today_and_the_percent_or_the_value_alone():
    out = _tab(document(), "process.stdout.write(JSON.stringify(tab()));")
    assert "9.5 % lower" in _cells(out, 2)["m:cost"] and "is-good" in _cells(out, 2)["m:cost"] and "is-hollow" not in _cells(out, 2)["m:cost"]
    assert "3.0 % higher" in _cells(out, 7)["m:cost"] and "is-bad" in _cells(out, 7)["m:cost"], "the colour follows the goal's direction, the word is beside it"
    quick = _cells(out, 3)["m:cost"]
    assert "is-hollow" in quick and 'title="today 101 km on these 3 cases"' in quick
    assert _plain(_cells(out, 9)["m:cost"]) == "90 km" and "goal-bar" not in _cells(out, 9)["m:cost"], "no percent, but a value"
    assert _plain(_cells(out, 6)["m:cost"]) == "" and "better" not in _plain(out)


def test_names_of_any_length_and_kind_are_escaped():
    """A tag nothing else of the page has, in every place a name, a value or a sentence of the document can stand."""
    doc = document()
    doc["settings"][0].update(label="<em>label" + "/long" * 40, help='"><em>help')
    doc["settings"][1]["today_text"] = "<em>today"
    doc["measures"][1].update(label="<em>goal", unit="<em>unit")
    doc["rows"][0].update(why='<em>why"', id='"><em>id', texts={"keep": "<em>text"})
    doc["rows"][0]["settings"]["mode"] = "<em>value"
    out = _tab(doc, """S.st.table.filters = [{column: "s:mode", op: "is", value: "<em>value"}]; S.st.picks = [DOC.rows[0].id];
      process.stdout.write(JSON.stringify(tab() + EK.columnsPanel({cols: S.table.columns(DOC), off: []}) + EK.filterPanel({cols: S.table.columns(DOC), condition: ""})));""")
    assert "<em" not in out
    for said in ("&lt;em&gt;label", "&quot;&gt;&lt;em&gt;help", "&lt;em&gt;today", "&lt;em&gt;goal", "&lt;em&gt;unit", "&lt;em&gt;why&quot;", "&quot;&gt;&lt;em&gt;id", "&lt;em&gt;text", "&lt;em&gt;value"):
        assert said in out, said


def test_a_code_study_shows_the_lines_of_a_change_and_a_table_without_settings_stands():
    code = code_document()
    code["rows"][3]["diff_stat"] = None
    out = _study(PAGE, f"var DOC = {json.dumps(code)}; open(DOC, {{code: true}}); process.stdout.write(JSON.stringify(tab()));")
    assert _plain(_cells(out, 2)["change"]) == "+2 −1" and _plain(_cells(out, 4)["change"]) == ""
    assert "only-changes" not in out and "Settings ·" not in _plain(out)
    none = {**document(), "settings": []}
    assert "Columns · 1 of 2" in _plain(_tab(none, "process.stdout.write(JSON.stringify(tab()));")), "the other measure, and who proposed"
    one = {**document(), "rows": document()["rows"][:1]}
    assert "1 of 1 · sorted by cost" in _plain(_tab(one, "process.stdout.write(JSON.stringify(tab()));"))


def test_no_document_and_no_rows_say_a_sentence_and_the_controls_wait():
    empty = {**document(), "rows": [], "counts": {}}
    out = _tab(empty, """
      var done = tab();
      S.st.status.phase = "search"; var live = tab();
      S.st.combos = null; var none = tab(); S.st.rowsOwed = true;
      process.stdout.write(JSON.stringify([done, live, none, tab()]));""")
    for markup, said in zip(out, ("No combination was tried.", "The first combinations land here soon.", "No combinations to show.", "The combinations could not be read. Asking again.")):
        assert said in _plain(markup) and 'class="combos is-none"' in markup and 'id="find-number"' in markup


def test_the_columns_that_are_on_are_counted_and_kept():
    out = _tab(document(), """
      S.drawView = function () {};
      function box(key, on) { S.combinationActs().column({checked: on, getAttribute: function () { return key; }}); }
      function words() { return /Columns · [0-9]+ of [0-9]+/.exec(tab())[0]; }
      function has(key) { return tab().indexOf('data-act="sort" data-arg="' + key + '"') > 0; }
      var seen = [words(), has("by")];
      box("s:size", false); box("m:time", false); box("by", true);
      seen.push(words(), has("s:size"), has("m:time"), has("by"), has("m:cost"));
      box("s:size", true); seen.push(words(), has("s:size"));
      process.stdout.write(JSON.stringify(seen));""")
    assert out == ["Columns · 5 of 6", False, "Columns · 4 of 6", False, False, True, True, "Columns · 5 of 6", True]


def test_only_settings_changed_on_this_page_leaves_those_columns():
    out = _tab(document(), "S.st.table.onlyChanged = true; process.stdout.write(JSON.stringify(tab()));")
    assert [k for k in re.findall(r'data-act="sort" data-arg="(s:[^"]+)"', out)] == ["s:size"] and "Columns · 5 of 6" in _plain(out), "the button counts the ticked ones"


def test_picks_are_two_at_most_never_the_starting_point_and_survive_the_filter():
    out = _tab(document(), """
      S.st.tries = {combinations: [{id: "s", base: true, n: 0}]};
      var gone = [S.pick("s"), S.pick("g000-c0001"), S.pick("g000-c0001"), S.pick("g000-c0002"), S.pick("g000-c0004")];
      var both = S.picks().slice(), bar = String(S.pickedHtml());
      S.st.table.chip = "full";
      var filtered = String(S.pickedHtml()), rows = tab();
      S.unpick("g000-c0004"); var one = String(S.pickedHtml());
      S.st.view = "run"; var run = String(S.pickedHtml());
      process.stdout.write(JSON.stringify({gone: gone, both: both, bar: bar, same: filtered === bar, ticked: (rows.match(/is-picked/g) || []).length, one: one, run: run}));""")
    assert out["gone"] == [None, None, None, None, "g000-c0001"] and out["both"] == ["g000-c0002", "g000-c0004"], "the older one goes"
    assert _plain(out["bar"]) == "2 picked: 2 and 4 Clear" and out["same"] and out["ticked"] == 1, "one of them is not in the filter, and is picked all the same"
    assert _plain(out["one"]) == "1 picked: 2 Clear" and out["run"] == ""
    assert "Compare the two" not in STUDY_PAGE, "side by side comes with its own step"


def test_a_number_that_is_not_in_the_run_says_so():
    out = _tab(document(), """
      var els = {"find-number": {value: "", attrs: {}, setAttribute: function (k, v) { this.attrs[k] = v; }, removeAttribute: function (k) { delete this.attrs[k]; }}, "find-error": {textContent: ""}}, opened = [];
      document.getElementById = function (id) { return els[id] || null; };
      S.comboDrawer = function (id) { opened.push(id); };
      function find(text) { els["find-number"].value = text; S.combinationActs()["find-number"](); return [els["find-error"].textContent, els["find-number"].attrs["aria-invalid"] || ""]; }
      process.stdout.write(JSON.stringify([find("900"), find("4"), find("ten"), find(" 0 "), find(""), opened]));""")
    assert out[:5] == [["No combination 900 in this run", "true"], ["", ""], ["Type a number.", "true"], ["", ""], ["", ""]]
    assert out[5] == ["g000-c0004", "g000-c0000"], "whatever the page or the filter, the starting point too"


def test_the_links_of_the_page_keep_its_other_keys():
    out = _tab(document(), """
      S.st.group = "long haul";
      S.st.table.sort = {key: "s:size", dir: "asc"}; S.st.table.chip = "failed"; S.st.table.why = "time";
      process.stdout.write(JSON.stringify([S.linkTo({view: "combinations", n: 4, why: ""}), S.tableKeys()]));""")
    assert out == ["#/study/t?run=r1&view=combinations&n=4&group=long%20haul", {"state": "failed", "why": "time", "sort": "s:size:asc"}]
    assert "replaceState" in _page_function(STUDY_PAGE, "keepAddress") and "pushState" not in STUDY_PAGE
    assert "S.tableKeys()" in STUDY_PAGE[STUDY_PAGE.index("  function address() {"):][:120]


def test_what_the_address_asked_for_is_reconciled_once_with_the_document_that_comes():
    out = _study(PAGE, f"var DOC = {json.dumps(document())};", """
      study(); S.st.combos = null;
      S.st.table = S.newTable({state: "full", why: "rule", sort: "s:gone:asc", n: "900"});
      EK.get = function (path) { return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {}} : /combinations/.test(path) ? DOC : null); };
      S.load().then(function () {
        var first = [S.st.table.chip, S.st.table.why, S.st.table.sort, S.st.lost, S.tableKeys()];
        S.st.table.why = "gone since"; S.st.lost = null;
        return S.load().then(function () { process.stdout.write(JSON.stringify([first, S.st.table.why, S.st.lost])); });
      });""")
    assert out[0] == ["failed", "rule", None, 900, {"state": "failed", "why": "rule"}] and out[1:] == ["gone since", None], "a poll takes no filter away"


DOM = """
  // Elements that write down what is put in them: enough of a page to see which of its parts a poll replaces.
  var writes = [], byId = {};
  function El(id) { this.id = id; this.kids = []; this.attrs = {}; this.classList = {toggle: function () {}}; this.hidden = false; this.scrollLeft = 120; this.clientWidth = 900; this.style = {}; }
  Object.defineProperty(El.prototype, "innerHTML", {get: function () { return this._html || ""; }, set: function (v) { writes.push(this.id); this._html = v; }});
  Object.defineProperty(El.prototype, "textContent", {get: function () { return this._text || ""; }, set: function (v) { writes.push(this.id + " text"); this._text = v; }});
  El.prototype.setAttribute = function (k, v) { this.attrs[k] = v; };
  El.prototype.getAttribute = function (k) { return this.attrs[k] == null ? null : this.attrs[k]; };
  El.prototype.addEventListener = El.prototype.replaceChild = El.prototype.remove = El.prototype.focus = function () {};
  El.prototype.contains = function () { return false; };
  El.prototype.querySelector = function () { return el(this.id + " part"); };
  function el(id) { return byId[id] || (byId[id] = new El(id)); }
  var there = false;
  document.getElementById = function (id) { return id === "hover-card" || id === "drawer" || (id === "combos" && !there) ? null : el(id); };
  EK.$ = function (sel) { return el(sel); };
  EK.$$ = function (sel) { return sel === ".seg-chip" ? T.CHIPS.map(function (c) { var b = el("chip " + c); b.attrs["data-arg"] = c; return b; }) : []; };
  var T = S.table;
"""


def test_the_table_keeps_sort_filter_page_ticks_and_focus_through_a_poll():
    """A poll with the same rows writes nothing; one with a new row and other counts writes the counts, the rows and the line
    under them, and never the controls (chips, popover, Find a number, columns, switch), whatever was typed or opened; the
    moment a run ends is a poll like any other."""
    doc = document()
    doc["live"] = True
    out = _tab(doc, DOM, """
      var t = S.st.table, rowWrites = [];
      Object.assign(t, {chip: "full", filters: [{column: "s:size", op: "above", value: 5}], sort: {key: "s:size", dir: "desc"}, page: 1, onlyChanges: true, pop: "filter"});
      t.draft = {column: "s:mode", op: "is", value: "half"};
      S.st.picks = ["g000-c0002"];
      function rowTr(id) { var tr = el("tr " + id); tr.attrs["data-arg"] = id; tr.children = []; tr.remove = function () { rowWrites.push("gone " + id); }; return tr; }
      var body = el("combo-rows"), had = null;
      body.children = []; body.insertBefore = function (x) { rowWrites.push("row"); };
      document.createElement = function () { var x = new El("made"); x.firstChild = x; x.children = []; Object.defineProperty(x, "innerHTML", {set: function (v) { rowWrites.push(/data-arg="([^"]*)"/.test(v) && /^<tr data-act/.test(v) ? "new " + /data-arg="([^"]*)"/.exec(v)[1] : "cells"); }}); return x; };
      var panel = el("panel");
      S.drawCombinations(panel);
      var first = writes.slice(); there = true; t.pop = "filter";
      S.drawCombinations(panel); writes = [];
      var kept = JSON.stringify([t, S.st.picks]);
      S.drawCombinations(panel);
      var same = writes.slice(); writes = [];
      S.st.combos = JSON.parse(JSON.stringify(DOC));
      S.st.combos.rows.push(Object.assign({}, DOC.rows[0], {id: "g000-c0013", n: 13}));
      S.st.combos.counts.all = 13; S.st.combos.counts.full = 8;
      EK.$$ = function (sel) { return sel === ".seg-chip" ? T.CHIPS.map(function (c) { return el("chip " + c); }) : sel === "tr" ? [1, 2, 7, 8, 9].map(function (n) { return rowTr("g000-c000" + n); }) : []; };
      rowWrites = [];
      S.drawCombinations(panel);
      var more = writes.slice(), rows = rowWrites.slice(); writes = []; rowWrites = [];
      S.st.combos = JSON.parse(JSON.stringify(S.st.combos));
      S.st.combos.live = false; S.st.status.phase = "done"; S.st.combos.rows[1].checked = "keep";
      S.drawCombinations(panel);
      process.stdout.write(JSON.stringify({first: first, same: same, more: more, rows: rows, ended: writes, cells: rowWrites, kept: JSON.stringify([t, S.st.picks]) === kept, left: el("combo-scroll").scrollLeft}));""")
    assert out["first"][0] == "panel" and out["first"].count("panel") == 1
    assert out["same"] == [], out["same"]
    controls = {"panel", "combo-pop", "combo-chips", "find-number", "find-error", "pop-columns", "filter-condition", "combo-scroll", '[data-slot="combo-filters"]', '[data-slot="combo-reasons"]', "combo-head"}
    assert not controls & set(out["more"]) and not controls & set(out["ended"]), (out["more"], out["ended"])
    assert set(out["more"]) == {"chip all part text", "chip full part text", '[data-slot="combo-foot"]'}, "the counts' words, and the line under the table"
    assert [r for r in out["rows"] if r.startswith("new")] == ["new g000-c0013"] and not any(r.startswith("gone") for r in out["rows"])
    assert out["ended"] == [] and out["cells"].count("cells") == 1 and not any(c.startswith("new") for c in out["cells"]), "the verdict's word in its one cell"
    assert out["kept"] is True and out["left"] == 0, "what the reader chose is untouched"
    draw = _page_function(STUDY_PAGE, "drawView")
    assert "S.drawCombinations(panel)" in draw and "drawSlots" in draw[draw.index("S.drawCombinations"):]
    patch = _page_function(STUDY_PAGE, "patchRows")
    assert "had.focus({ preventScroll: true })" in patch and "place()" in patch, "the focus is given back"


def test_escape_closes_the_popover_first_and_keeps_what_was_typed():
    out = _tab(document(), DOM, """
      there = true;
      var t = S.st.table;
      t.pop = "filter"; el("filter-value").value = "12";
      document.activeElement = {};
      var closed = S.closePop(), again = S.closePop();
      process.stdout.write(JSON.stringify([closed, again, t.pop, t.draft.value, el("combo-pop").innerHTML, el("pop-filter").attrs["aria-expanded"]]));""")
    assert out == [True, False, None, "12", "", "false"]
    assert "EK.hoverEscape = escape;" in STUDY_PAGE and STUDY_PAGE.index("S.closePop()") < STUDY_PAGE.index("return S.hoverEscape();")


def test_the_bars_reach_to_the_furthest_gain_and_a_change_far_the_other_way_does_not_shrink_them():
    out = _tab(document(), """
      function scale(list) { return S.barScale(list.map(function (v) { return {change_pct: v}; })); }
      process.stdout.write(JSON.stringify([scale([3.8, 1, -70]), scale([3.9, 1, -70]), scale([-2, -1]), scale([]), scale([null, 250])]));""")
    assert out == [4, 5, 3, 0.5, 250]


def test_another_kind_of_case_has_its_own_file_and_no_popover_of_the_other():
    doc = {**document(), "rows": []}
    out = _tab(doc, DOM, """
      function kind(name) { S.st.group = name; S.st.status.group = {name: name}; }
      kind("a");
      var panel = el("panel"), seen = [];
      el("combo-rows").children = []; el("combo-rows").insertBefore = function () {};
      S.drawCombinations(panel); there = true;
      var first = /download[/]combinations[^"]*/.exec(el("panel").innerHTML)[0];
      S.drawCombinations(panel);
      S.st.table.pop = "filter"; el("filter-value").value = "12"; el("find-error").textContent = "No combination 900 in this run"; el("find-number").attrs["aria-invalid"] = "true";
      el("find-number").removeAttribute = function (k) { delete this.attrs[k]; };
      S.drawCombinations(panel);
      seen.push([S.st.table.pop, el("find-error").textContent]);
      kind("b");
      S.drawCombinations(panel);
      process.stdout.write(JSON.stringify({first: first, kept: seen[0], href: el(".combo-csv").attrs.href, pop: S.st.table.pop, html: el("combo-pop").innerHTML, error: el("find-error").textContent, invalid: el("find-number").attrs["aria-invalid"] || ""}));""")
    assert out["first"].startswith("download/combinations?run=r1&amp;group=a") and out["kept"] == ["filter", "No combination 900 in this run"]
    assert "download/combinations?run=r1&group=b&token=" in out["href"]
    assert (out["pop"], out["html"], out["error"], out["invalid"]) == (None, "", "", "")


def test_while_the_results_are_owed_no_row_carries_a_decision():
    """As the strip: a run that is over and whose results have not arrived claims nothing."""
    doc = document()
    doc["rows"][1]["checked"] = "keep"
    out = _tab(doc, "var told = tab(); S.st.owed = true; process.stdout.write(JSON.stringify([told, tab()]));")
    assert "Final check: keep" in out[0] and "Final check" not in out[1] and _plain(_cells(out[1], 2)["state"]) == "Full look"


def test_the_frozen_block_has_one_edge_at_its_right():
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    edge = re.search(r"\.combo-table \.c-state, \.combo-table \.c-groups \.is-frozen \{([^}]*)\}", css)[1]
    assert "border-right" in edge and "clip-path" not in css[css.index(".combo-table .is-frozen"):css.index(".combo-table tbody tr {")]
    assert ".combo-table .c-why.is-first { border-left: 0; }" in css, "no second line beside it"
    assert "var(--row)" in re.search(r"\.is-frozen\.c-state::before \{([^}]*)\}", css)[1], "no seam between the frozen cells"



# ---------------------------------------------------------------------------------------------- cards on a phone

CSS = (STATIC / "css" / "app.css").read_text(encoding="utf-8")


def _cards(doc: dict, *parts: str):
    """The tab as `_tab`, on a phone."""
    return _tab(doc, "phone(true);", *parts)


def _card(markup: str, n: int) -> str:
    return re.search(rf'<article data-act="row" data-arg="g000-c{n:04d}".*?</article>', markup, re.S)[0]


def _order(markup: str) -> list[int]:
    return [int(n) for n in re.findall(r'<article data-act="row" data-arg="g000-c(\d+)"', markup)]


def _parts(card: str) -> dict[str, str]:
    """A card's parts by their class."""
    return dict(re.findall(r'<div class="cc-(\w+)"[^>]*>(.*?)</div>(?=<div class="cc-|</article>)', card, re.S))


def _changes(card: str) -> list[str]:
    return [_plain(x) for x in _parts(card)["changes"].split('<span class="cc-chg">')[1:]]


def _many(n: int = 60) -> dict:
    return {**document(), "rows": [_row(i, pct=n - i) for i in range(1, n + 1)], "counts": {"all": n, "running": 0, "full": n, "quick": 0, "failed": 0, "out": 0}}


DRAWN = "process.stdout.write(JSON.stringify(tab()));"


def test_a_phone_has_a_card_per_combination_in_place_of_the_table():
    out = _cards(document(), DRAWN)
    assert "<table" not in out and "combo-scroll" not in out and "pop-columns" not in out, "cards, no squeezed table, no columns chooser"
    assert _order(out) == [2, 8, 12, 3, 1, 11, 7, 9, 6, 5, 4, 10], "the goal, best first, as the table"
    chips = re.findall(r'class="seg-chip" data-act="chip" data-arg="(\w+)"[^>]*>(.*?)</button>', out, re.S)
    assert [_plain(body) for _, body in chips] == ["All 12", "Running 1", "Full 7", "Quick 1", "Failed 2", "Left out 1"]
    tools = out[:out.index('data-slot="combo-reasons"')]
    said = [tools.index(x) for x in ('id="pop-sort"', 'id="pop-filter"', 'id="only-changes"', 'id="find-number"', "combo-csv")]
    assert said == sorted(said), "Sort and Filter and the switch, then Find a number and the file"
    assert 'aria-label="Sort: cost, best first"' in tools and "Sort: Cost ↓" in _plain(tools) and "+ Filter" not in tools


def test_a_card_says_its_number_state_goal_round_measures_changes_and_reason():
    doc = document()
    doc["rows"][1]["measures"]["time"] = 39.9
    doc["rows"][1].update(settings={"size": 1200, "mode": "slow", "keep": True, "cost": 1.5}, differs=["keep", "size", "mode"])
    out = _cards(doc, DRAWN)
    best = _parts(_card(out, 2))
    assert 'href="#/study/t?run=r1&amp;view=combinations&amp;n=2"' in best["top"] and _plain(best["top"]) == "2 Full look"
    assert 'aria-label="Pick 2"' in best["top"] and "c-pick" in best["top"]
    assert "goal-bar" in best["goal"] and _plain(best["goal"]) == "9.5 % lower"
    assert _plain(best["line"]) == "Round 1 · time 39.9 s"
    assert _changes(_card(out, 2)) == ["Size 40 → 1,200", "Mode fast → slow", "Keep off → on"], "in the study's order, today's value first"
    assert _plain(best["why"]) == ""
    failed, quick, value, none = (_parts(_card(out, n)) for n in (4, 3, 9, 11))
    assert _plain(failed["why"]) == "Ran out of time." and _plain(failed["goal"]) == "" and "is-failed" in _card(out, 4)
    assert "is-hollow" in quick["goal"] and "is-few" in _card(out, 3) and "today 101 km on these 3 cases" in _card(out, 3)
    assert "on 3 cases" in _plain(quick["line"]), "a phone has no tooltip"
    assert _plain(value["goal"]) == "90 km", "no percent, but a value"
    assert _plain(none["changes"]) == "", "values that were not kept are blank"
    assert _changes(_card(out, 12)) == ["Size 40 → 5"]


def test_only_changes_leaves_out_the_line_of_measures_and_keeps_the_reason():
    out = _cards(document(), "S.st.table.onlyChanges = true; " + DRAWN)
    assert 'aria-checked="true"' in out and _plain(_parts(_card(out, 2))["line"]) == ""
    assert "9.5 % lower" in _card(out, 2) and _changes(_card(out, 2)) == ["Size 40 → 20"] and "Ran out of time." in _card(out, 4)


def test_a_column_hidden_on_a_desktop_is_not_missing_from_the_cards():
    out = _cards(document(), 'S.st.table.hidden = ["s:size"]; S.st.table.onlyChanged = true; ' + DRAWN)
    assert _changes(_card(out, 2)) == ["Size 40 → 20"], "a phone has nothing to show it again with"


def test_a_cards_names_of_any_length_and_kind_are_escaped():
    doc = document()
    doc["settings"][0].update(label="<em>label" + "/long" * 40, today_text="<em>today")
    doc["measures"][1].update(label="<em>goal", unit="<em>unit")
    doc["measures"][0].update(label="<em>time", unit="<em>s")
    doc["rows"][0].update(why='<em>why"', id='"><em>id', texts={"size": "<em>text"}, measures={"cost": 98, "time": 3}, change_pct=None)
    out = _cards(doc, """S.st.table.filters = [{column: "s:mode", op: "is", value: "<em>value"}]; S.st.picks = [DOC.rows[0].id, "g000-c0002"];
      var other = tab(); S.st.table.filters = [];
      process.stdout.write(JSON.stringify(other + tab() + EK.sortPanel({groups: [["<em>group", S.table.columns(DOC)]], sort: {key: "s:size", dir: "asc"}, way: "<em>way"})));""")
    assert "<em" not in out
    for said in ("&lt;em&gt;label", "&lt;em&gt;today", "&lt;em&gt;goal", "&lt;em&gt;time", "&lt;em&gt;s", "&lt;em&gt;unit", "&lt;em&gt;why&quot;", "&quot;&gt;&lt;em&gt;id", "&lt;em&gt;text", "&lt;em&gt;value", "&lt;em&gt;way"):
        assert said in out, said
    assert "overflow-wrap: anywhere" in re.search(r"\n\.combo-card \{([^}]*)\}", CSS)[1], "nor does one push the page sideways"


def test_a_code_study_one_card_and_none():
    code = code_document()
    code["rows"][3]["diff_stat"] = None
    out = _study(PAGE, f"var DOC = {json.dumps(code)}; open(DOC, {{code: true}}); phone(true); {DRAWN}")
    assert _changes(_card(out, 2)) == ["Change +2 −1"] and _changes(_card(out, 4)) == [] and "only-changes" not in out
    one = {**document(), "rows": document()["rows"][:1]}
    out = _cards(one, DRAWN)
    assert _order(out) == [1] and 'data-act="more"' not in out and "1 combination shown" in _plain(out)
    out = _cards({**document(), "rows": [], "counts": {}}, DRAWN)
    assert 'class="combos is-cards is-none"' in out and "No combination was tried." in out and not _order(out)
    assert 'class="combos is-none"' in _tab({**document(), "rows": []}, DRAWN)


def test_picked_cards_are_on_top_whatever_the_filter_and_the_tray_names_them():
    out = _cards(document(), """
      S.pick("g000-c0007"); S.pick("g000-c0003");
      var all = tab(); S.st.table.chip = "full"; var full = tab(); S.st.table.chip = "failed"; S.st.table.why = "rule"; var failed = tab();
      S.st.table.filters = [{column: "s:size", op: "above", value: 900}]; var nothing = tab();
      S.unpick("g000-c0007"); var one = tab();
      S.unpick("g000-c0003");
      process.stdout.write(JSON.stringify({all: all, full: full, failed: failed, nothing: nothing, one: one, none: tab()}));""")
    assert _order(out["all"]) == [7, 3, 2, 8, 12, 1, 11, 9, 6, 5, 4, 10], "in the order they were picked, and not twice"
    assert _order(out["full"]) == [7, 3, 2, 8, 12, 1, 11, 9], "one is not a full look, and stays on top all the same"
    assert _order(out["failed"]) == [7, 3, 10] and _order(out["nothing"]) == [7, 3] and "Nothing matches" in out["nothing"]
    body = out["all"][out["all"].index('id="combo-rows"'):]
    assert body.index(">Picked<") < body.index("c0007") < body.index("c0003") < body.index("Picked stay on top · then by cost") < body.index("c0002")
    assert "Picked stay on top" not in out["nothing"] and "Picked stay on top" not in out["none"]
    assert "12 combinations shown" in _plain(out["all"]) and "7 combinations shown" in _plain(out["full"]), "the rows the filter leaves"
    tray = re.search(r'<div class="tray".*?</div>', out["all"], re.S)[0]
    assert _plain(tray) == "2 picked · 7, 3 Clear" and 'data-act="unpick-all"' in tray and 'role="region" aria-label="Picked combinations"' in tray
    assert "1 picked · 3 Clear" in _plain(out["one"]) and 'class="tray"' not in out["none"] and "picked-bar" not in out["all"]
    assert _card(out["all"], 7).count("is-picked") == 1 and " checked" in _card(out["all"], 7) and " checked" not in _card(out["all"], 2)
    on_cases = _cards(document(), "S.pick('g000-c0002'); S.st.view = 'cases'; process.stdout.write(JSON.stringify(String(S.pickedHtml())));")
    assert 'class="tray"' in on_cases, "on the other tabs too"


def test_the_first_cards_and_25_more():
    got = _run("""var list = []; for (var i = 1; i <= 60; i++) list.push(i);
      console.log(JSON.stringify([[1, 60], [2, 60], [3, 60], [9, 60], [1, 12], [1, 0], [0, 60], ["x", 60]].map(function (a) { var u = T.upTo(list.slice(0, a[1]), a[0], 25); return [u.rows.length, u.page, u.more]; })));""", data=document())
    assert got == [[25, 1, 25], [50, 2, 10], [60, 3, 0], [60, 3, 0], [12, 1, 0], [0, 1, 0], [25, 1, 25], [25, 1, 25]]
    out = _cards(_many(), """
      var first = tab(); S.st.table.page = 2; var second = tab(); S.pick("g000-c0060"); var picked = tab(); S.st.table.page = 3;
      process.stdout.write(JSON.stringify([first, second, picked, tab()]));""")
    assert [len(_order(x)) for x in out] == [25, 50, 51, 60]
    assert "Show 25 more · 25 of 60" in _plain(out[0]) and "Show 10 more · 50 of 60" in _plain(out[1]) and "Show 9 more · 51 of 60" in _plain(out[2])
    assert 'data-act="more"' not in out[3] and "60 combinations shown" in _plain(out[3])
    assert "Previous" not in _plain(out[1]) and "Next" not in _plain(out[1])


def test_sort_is_a_sheet_that_stays_open_and_says_which_way():
    out = _cards(document(), DOM, """
      there = true; S.drawView = function () {}; S.keepAddress = function () {};
      var acts = S.combinationActs(), t = S.st.table;
      function pressed(arg) { return {getAttribute: function (k) { return k === "data-arg" ? arg : null; }, closest: function () { return null; }}; }
      acts.pop(pressed("sort"));
      var opened = el("combo-pop").innerHTML;
      acts.sort(pressed("s:size")); var once = el("sort-list").innerHTML, said = el("table-said").textContent;
      acts.sort(pressed("s:size")); var twice = el("sort-list").innerHTML;
      acts["pop-out"](pressed(null));
      process.stdout.write(JSON.stringify({opened: opened, once: once, twice: twice, said: said, sort: t.sort, pop: t.pop, shut: el("combo-pop").innerHTML, expanded: el("pop-sort").attrs["aria-expanded"]}));""")
    assert 'role="dialog" aria-label="Sort" aria-modal="true"' in out["opened"] and "sheet-back" in out["opened"]
    offered = re.findall(r'data-act="sort" data-arg="([^"]+)"', out["opened"])
    assert offered == ["m:cost", "m:time", "s:size", "s:mode", "s:keep", "s:cost", "n", "state", "why", "round"], "the measures, the settings, and the rest of what a card shows"
    on = re.findall(r'data-arg="([^"]+)" aria-pressed="true"[^>]*>(.*?)</button>', out["opened"], re.S)
    assert [(k, _plain(v)) for k, v in on] == [("m:cost", "Cost best first ↓")]
    assert "Size smallest first ↑" in _plain(out["once"]) and "Size largest first ↓" in _plain(out["twice"]) and out["said"] == "Sorted by size, smallest first"
    assert out["sort"] == {"key": "s:size", "dir": "desc"} and out["pop"] is None and out["shut"] == "" and out["expanded"] == "false"


def test_the_filter_is_a_sheet_on_a_phone_and_keeps_what_was_typed():
    out = _cards(document(), DOM, """
      there = true;
      var acts = S.combinationActs(), t = S.st.table;
      function filter() { acts.pop({getAttribute: function () { return "filter"; }}); }
      filter();
      var sheet = el("combo-pop").innerHTML;
      el("filter-value").value = "12";
      acts["pop-out"]({});
      var left = [t.pop, t.draft.value];
      phone(false); filter();
      process.stdout.write(JSON.stringify([sheet, left, el("combo-pop").innerHTML]));""")
    assert 'aria-modal="true"' in out[0] and "sheet-back" in out[0] and 'size="6"' not in out[0], "a picker, not a list of small lines"
    assert out[1] == [None, "12"], "a press beside the sheet, as Escape, keeps it"
    assert "aria-modal" not in out[2] and "sheet-back" not in out[2] and 'size="6"' in out[2]


def test_the_cards_keep_everything_through_a_poll_and_the_runs_end():
    doc = _many(30)
    doc["live"] = True
    out = _cards(doc, DOM, """
      var t = S.st.table, log = [], made = {};
      Object.assign(t, {chip: "full", sort: {key: "s:size", dir: "desc"}, page: 2, pop: null});
      S.st.picks = ["g000-c0002"];
      function item(id) {
        if (made[id]) return made[id];
        var x = made[id] = new El("item " + id);
        x.attrs["data-arg"] = id; x.children = []; x.remove = function () { log.push("gone " + id); }; x.replaceChild = function () { log.push("part " + id); };
        x.getBoundingClientRect = function () { return {top: 0, bottom: 10}; };
        return x;
      }
      var body = el("combo-rows");
      body.children = ["#picked", "g000-c0002", "#then"].concat(DOC.rows.map(function (r) { return r.id; }).filter(function (id) { return id !== "g000-c0002"; }).reverse()).map(item);
      body.insertBefore = function () { log.push("put"); };
      body.getBoundingClientRect = function () { return {top: 400}; };
      EK.$$ = function (sel, of) { return sel === ".seg-chip" ? T.CHIPS.map(function (c) { var b = el("chip " + c); b.attrs["data-arg"] = c; return b; }) : of === body ? body.children : []; };
      document.createElement = function () { var x = new El("made"); x.firstChild = x; x.children = []; Object.defineProperty(x, "innerHTML", {set: function (v) { log.push(/^<article data-act/.test(v) ? "new " + /data-arg="([^"]*)"/.exec(v)[1] : "parts"); }}); return x; };
      var panel = el("panel");
      S.drawCombinations(panel); there = true;
      S.combinationActs().pop({getAttribute: function () { return "sort"; }});
      S.drawCombinations(panel); writes = []; log = [];
      var kept = JSON.stringify([t, S.st.picks]);
      S.drawCombinations(panel);
      var same = [writes.slice(), log.slice()]; writes = []; log = [];
      S.st.combos = JSON.parse(JSON.stringify(DOC));
      S.st.combos.rows.push(Object.assign({}, DOC.rows[0], {id: "g000-c0031", n: 31, settings: {size: 0}}));
      S.st.combos.counts.all = 31; S.st.combos.counts.full = 31;
      S.drawCombinations(panel);
      var more = [writes.slice(), log.slice()]; writes = []; log = [];
      body.children = body.children.concat([item("g000-c0031")]);
      S.st.combos = JSON.parse(JSON.stringify(S.st.combos));
      S.st.combos.live = false; S.st.status.phase = "done"; S.st.combos.rows[4].checked = "keep";
      S.drawCombinations(panel);
      process.stdout.write(JSON.stringify({same: same, more: more, ended: [writes, log], kept: JSON.stringify([t, S.st.picks]) === kept, pop: t.pop}));""")
    assert out["same"] == [[], []]
    assert set(out["more"][0]) == {"chip all part text", "chip full part text", '[data-slot="combo-foot"]'}, "the counts' words and the line under the cards"
    assert out["more"][1] == ["new g000-c0031", "put"]
    assert out["ended"] == [[], ["parts", "part g000-c0005"]], "the verdict's word on its one card; the sheet, the controls and the tray are not touched"
    assert out["kept"] is True and out["pop"] == "sort"


HOLD = """
  var Y = {}, scrolled = [], T0 = 0;
  function at(list) { list.forEach(function (x) { Y[x[0]] = x[1]; }); }
  var body = {getBoundingClientRect: function () { return {top: T0}; }};
  study(); S.st.view = "combinations"; phone(true);
  document.getElementById = function (id) { return id === "combo-rows" ? body : null; };
  EK.$$ = function () { return Object.keys(Y).map(function (id) { return {getAttribute: function () { return id; }, getBoundingClientRect: function () { return {top: Y[id], bottom: Y[id] + 200}; }}; }); };
  window.innerHeight = 800;
  window.scrollBy = function (x, y) { scrolled.push(y); };
"""


def test_what_is_read_stays_where_it_is_when_cards_come_go_or_move_above_it():
    out = _study(HOLD, """
      function move(top, from, to) { T0 = top; Y = {}; scrolled = []; at(from); S.holdCards(function () { Y = {}; at(to); }); return scrolled.slice(); }
      phone(false);
      var none = move(-500, [["a", 60]], [["a", 90]]);  // the rows of a table: its box scrolls, not the page
      phone(true);
      process.stdout.write(JSON.stringify([
        move(-500, [["a", -300], ["b", 100], ["c", 310]], [["new", -300], ["a", -90], ["b", 310], ["c", 520]]),
        move(-500, [["a", 60], ["b", 270], ["c", 480]], [["b", -440], ["a", 270], ["c", 480]]),
        move(-500, [["a", 60], ["b", 270]], [["a", 60], ["b", 270], ["c", 480]]),
        move(90, [["a", 100], ["b", 310]], [["new", 100], ["a", 310], ["b", 520]]),
        move(-500, [["a", 60]], [["z", 60]]), none]));""")
    assert out == [[210], [], [], [], [], []], "one above: along; one that went to the top, or came below, or the list's head in sight: nothing"
    update = _page_function(STUDY_PAGE, "update")
    assert "S.holdCards(drawAll)" in update and "if (moved)" in update, "a poll that redraws the strip over them too, but not another kind of case"
    assert "holdCards(S.drawView)" in _page_function(STUDY_PAGE, "inPlace")


def test_a_tick_on_a_phone_takes_no_one_to_the_top():
    out = _cards(document(), """
      var drew = 0, followed = 0, said = {textContent: ""};
      S.drawView = function () { drew += 1; };
      document.getElementById = function (id) { return id === "table-said" ? said : null; };
      window.scrollBy = function () { followed += 1; };
      S.combinationActs().tick({checked: true, getAttribute: function () { return "g000-c0007"; }, getBoundingClientRect: function () { followed += 1; return {top: 0}; }});
      process.stdout.write(JSON.stringify([drew, followed, S.picks(), said.textContent]));""")
    assert out == [1, 0, ["g000-c0007"], "7 is picked, on top of the list"]


def test_turning_the_phone_keeps_what_was_chosen_typed_and_open():
    """Below 760 px cards, above it the table: the tab is drawn anew at that width, from the same choice."""
    out = _cards(document(), DOM, """
      var t = S.st.table, panel = el("panel"), body = el("combo-rows");
      body.children = []; body.insertBefore = function () {}; body.getBoundingClientRect = function () { return {top: 0}; };
      Object.assign(t, {chip: "full", page: 2, sort: {key: "s:size", dir: "asc"}});
      S.st.picks = ["g000-c0002"];
      S.drawCombinations(panel); there = true;
      var cards = panel.innerHTML;
      S.combinationActs().pop({getAttribute: function () { return "filter"; }});
      t.draft.column = "s:mode"; el("filter-value").value = "slow"; el("find-number").value = "12";
      writes = []; S.drawCombinations(panel);
      var same = writes.indexOf("panel");
      phone(false); S.drawCombinations(panel);
      var wide = [/<table/.test(panel.innerHTML), t.pop, t.draft.value, el("find-number").value, t.chip, t.page, t.sort.key, S.picks().length, el("pop-filter").attrs["aria-expanded"]];
      phone(true); t.pop = "columns"; S.drawCombinations(panel);
      process.stdout.write(JSON.stringify([/<article/.test(cards), same, wide, /<article/.test(panel.innerHTML), t.pop]));""")
    assert out == [True, -1, [True, "filter", "slow", "12", "full", 2, "s:size", 1, "true"], True, None], "a popover the other width does not have is let go"


def test_while_the_results_are_owed_no_card_carries_a_decision_and_best_so_far_is_the_live_ones():
    doc = document()
    doc["rows"][1]["checked"] = "keep"
    out = _cards(doc, "var told = tab(); S.st.owed = true; var owed = tab(); S.st.owed = false; DOC.live = true; DOC.rows[1].checked = null; process.stdout.write(JSON.stringify([told, owed, tab()]));")
    assert [_plain(_parts(_card(x, 2))["top"]) for x in out] == ["2 Final check: keep", "2 Full look", "2 Best so far"]
    assert sum("Final check" in x for x in re.findall(r"<article.*?</article>", out[0], re.S)) == 1 and "better" not in _plain("".join(out))


def test_the_cards_sizes_are_a_phones():
    phone = CSS[CSS.index("@media (max-width: 759.98px) {\n  .combos.is-cards"):]
    phone = phone[:phone.index("\n}\n")]
    for selector in (".seg-chip", ".pill-btn.btn", ".combo-csv.link", ".combo-find .input", ".combo-switch", ".filter-on button", ".filter-row .link", ".combo-pop label", ".combo-pop .input"):
        assert re.search(re.escape(selector) + r"[^{}]*\{[^}]*min-height: 44px", phone), selector
    card = re.search(r"\n\.cc-top \.c-pick \{([^}]*)\}", CSS)[1]
    assert "min-height: 44px" in card and "width: 44px" in card
    assert "position: fixed" in re.search(r"\n\.tray \{([^}]*)\}", CSS)[1] and ".companion-host" in phone, "the tray is at the bottom, and Pepper over it"
    assert re.search(r"\.combo-pop \{[^}]*position: fixed", phone) and "overflow-y: auto" in phone, "a popover is a sheet"
    assert re.search(r"\.seg-chips[^{}]*\{[^}]*flex-wrap: wrap", CSS) and "overflow-x" not in phone, "nothing of it scrolls sideways"


def test_the_cards_inks_are_readable_in_both_themes():
    tokens = (STATIC / "css" / "tokens.css").read_text(encoding="utf-8")
    for theme in (tokens[tokens.index(":root {"):tokens.index("/* colour: dark */")], tokens[tokens.index(':root[data-theme="dark"]'):tokens.index("@media (prefers-color-scheme")]):
        colour = dict(re.findall(r"--([a-z0-9-]+): (#[0-9A-F]{6})", theme))
        for ground, inks in (("accent-band", ("ink-1", "ink-2", "good", "critical")), ("critical-tint", ("critical",)), ("warning-tint", ("warning",)), ("surface-panel", ("ink-2",)),
                             ("surface-page", ("ink-3", "good", "critical", "warning")), ("ink-1", ("surface-page",)), ("surface-raised", ("accent-ink", "ink-1", "ink-2"))):
            for ink in inks:
                assert _contrast(colour[ink], colour[ground]) >= 4.5, (ink, ground, _contrast(colour[ink], colour[ground]))


# ---------------------------------------------------------------------------------------------- one combination

DRAWER = """
  // The drawer as it was opened, and its parts as elements, so that a poll's redrawing can be read.
  var opened = null, asked = [], answers = [], slots = {}, writes = [], numbers = [], toasts = [], els = {};
  S.openIs = function (n) { numbers.push(n); };
  EK.toast = function (kind, text) { toasts.push(text); };
  EK.fail = function (err) { toasts.push(String(err)); };
  EK.withToken = function (url) { return url; };
  EK.openDrawer = function (o) {
    if (opened && opened.onClose) opened.onClose();
    opened = o; slots = {};
    String(o.body).split('<div data-slot="').slice(1).forEach(function (part) { var name = part.slice(0, part.indexOf('"')); slots[name] = {name: name, innerHTML: part.slice(part.indexOf(">") + 1)}; });
  };
  EK.closeDrawer = function () { var was = opened; opened = null; if (was) was.onClose(); };
  EK.drawerKind = function () { return opened ? opened.kind : ""; };
  S.redraw = function (el, markup) { writes.push(el.name); el.innerHTML = markup; };
  EK.$ = function (sel) { return slots[/data-slot="([^"]*)"/.exec(sel)[1]]; };
  document.getElementById = function (id) { return els[id] || null; };
  EK.get = function (path) { asked.push(path); return new Promise(function (yes, no) { answers.push({yes: yes, no: no}); }); };
  function settle() { return new Promise(function (r) { setImmediate(r); }); }
  function all() { return Object.keys(slots).map(function (k) { return slots[k].innerHTML; }).join(""); }
  function id(n) { return "g000-c" + ("000" + n).slice(-4); }
  function row(n) { return DOC.rows.filter(function (r) { return r.n === n; })[0]; }
  function show(n, detail) { S.comboDrawer(id(n)); if (detail) answers.pop().yes(Object.assign({parameters: [], evaluations: [], by_case: [], diff: null}, detail)); return all(); }
  function button(arg, value) { return {value: value || "", attrs: {}, getAttribute: function (k) { return k === "data-arg" ? arg : this.attrs[k]; }, setAttribute: function (k, v) { this.attrs[k] = v; }, focus: function () { this.focused = true; }, isConnected: true}; }
"""
CASES = {"of": 6, "lower": 2, "higher": 1, "same": 1, "failed": 1, "by_case": [
    {"case": "a", "outcome": "lower"}, {"case": "b", "outcome": "higher"}, {"case": "c<i>", "outcome": "failed"}, {"case": "d", "outcome": None},
    {"case": "e", "outcome": "same"}, {"case": "f", "outcome": "lower"}]}


def _drawer(doc: dict, *parts: str):
    """`show(n, detail)` opens combination n under node, over `doc`, and is its parts' markup; `opened` is what was asked of the drawer."""
    return _tab(doc, DRAWER, *parts)


def _headline(markup: str) -> str:
    return _plain(re.search(r'<h3 class="one-state">.*?</h3>', markup, re.S)[0])


def test_the_drawers_headline_is_the_state_with_its_figure_or_its_reason_and_why_is_the_documents():
    doc = document()
    doc["rows"][2]["why"] = "Stopped after a quick look on 3 of 12 cases: others of its round were ahead there."
    doc["rows"][9]["why"] = "Runs on 2 cases did not come back in time (5 min)."
    out = _drawer(doc, "process.stdout.write(JSON.stringify([1, 3, 4, 5, 6, 7, 9, 10].map(function (n) { var m = show(n); return [opened.title, m]; })));")
    said = {title.split(" ")[1]: _headline(m) for title, m in out}
    assert said == {"1": "Full look: 2.0 % lower on the cases it learned from, not checked", "3": "Quick look only: 4.0 % lower on the cases it ran, not checked",
                    "4": "Failed: out of time", "5": "Left out: same as another", "6": "Running",
                    "7": "Full look: 3.0 % higher on the cases it learned from, not checked", "9": "Full look: 90 km on the cases it learned from, not checked",
                    "10": "Failed: broke a rule"}
    assert [t for t, _ in out][:2] == ["Combination 1 · round 1", "Combination 3 · round 1"]
    for (_, m), r in zip(out, [doc["rows"][n - 1] for n in (1, 3, 4, 5, 6, 7, 9, 10)]):
        assert f'state-g is-{r["state"]}' in m and (not r["why"] or f'<p class="type-small">{r["why"]}</p>' in m)
        assert "better" not in m.lower() and "use it" not in m.lower()
    assert "7.0 % lower on the cases it ran, not checked" in _plain(out[3][1]), "one that was measured and not counted says what it had"
    assert "lower on" not in _plain(out[2][1]), "a failed one has no figure"


def test_only_the_checked_combinations_drawer_carries_the_decision():
    doc = document()
    doc["rows"][1]["checked"] = "keep"
    out = _drawer(doc, """
      S.st.results = {final: {decision: "keep"}, downloads: []};
      var seen = {keep: show(2), other: show(1)};
      row(2).checked = "use"; seen.use = show(2);
      S.st.owed = true; seen.owed = show(2); S.st.owed = false;
      row(2).checked = null; DOC.live = true; S.st.status.phase = "search"; seen.live = show(2); seen.liveOther = show(1);
      process.stdout.write(JSON.stringify(seen));""")
    assert _headline(out["keep"]) == _headline(out["use"]) == "Full look: 9.5 % lower on the cases it learned from"
    assert '<span class="pill state-pill is-checked" title="Full look">Final check: keep</span>' in out["keep"] and "Final check: use it" in out["use"]
    assert "Final check" not in out["other"] and _headline(out["other"]).endswith(", not checked")
    assert "Final check" not in out["owed"] and "not checked" not in out["owed"], "until the answer is read, neither"
    assert "Best so far" in out["live"] and "not checked" in out["live"] and "Best so far" not in out["liveOther"] and "Best so far" not in out["keep"]


def test_the_drawer_says_where_it_came_from_and_whether_an_ai_proposed_it():
    doc = document()
    doc["rows"][0].update(came_from={"id": "g000-c0007", "n": 7}, by="ai")
    doc["rows"][1].update(came_from=None, came_from_start=True)
    doc["rows"][2].update(came_from={"id": "g000-c0099", "n": 99})
    out = _drawer(doc, """
      var seen = [show(1), show(2), show(3)];
      S.st.doc.study.vary = {settings: {}, data: {x: {}}}; seen.push(show(2));
      S.st.doc.study.vary = {code: {}}; seen.push(show(2));
      opened.acts.row(button("g000-c0007")); seen.push(opened.title);
      process.stdout.write(JSON.stringify(seen));""")
    assert '<a href="#/study/t?run=r1&amp;view=combinations&amp;n=7" class="link in-line" data-act="row" data-arg="g000-c0007">combination 7</a>' in out[0]
    assert "Came from combination 7 · Proposed by AI" in _plain(out[0]) and "Proposed by AI" not in out[1]
    assert "Came from today’s settings" in _plain(out[1]) and "Came from today’s data" in _plain(out[3]) and "Came from today’s code" in _plain(out[4])
    assert "Came from combination 99" in _plain(out[2]) and 'data-arg="g000-c0099"' not in out[2], "no link to one the run does not have"
    assert out[5] == "Combination 7 · round 2"


def test_the_cells_are_the_study_cases_in_the_documents_order_and_their_counts_the_documents():
    doc = document()
    doc["rows"][0]["cases"] = CASES
    doc["rows"][3]["cases"] = {"of": 6, "lower": 0, "higher": 0, "same": 0, "failed": 0, "by_case": [{"case": c["case"], "outcome": None} for c in CASES["by_case"]]}
    out = _drawer(doc, """
      var seen = [show(1), show(4)];
      S.st.status.goal.direction = "higher"; seen.push(show(1));
      S.comboDrawer(id(1)); answers.pop().yes({parameters: [], evaluations: [], by_case: [{case: "a", outcome: "lower", change_pct: 1.23}, {case: "c<i>", outcome: "failed", change_pct: null}, {case: "d", outcome: null, change_pct: null}, {case: "e", outcome: "same", change_pct: 0.01}]});
      settle().then(function () {
        var fold = button("one-cases"), part = els["fold-one-cases"] = {hidden: true};
        seen.push(all());
        opened.acts.note(fold); seen.push([fold.attrs["aria-expanded"], part.hidden]);
        row(1).cases = Object.assign({}, row(1).cases, {lower: 3}); S.refreshDrawer(); seen.push(all());
        process.stdout.write(JSON.stringify(seen));
      });""")
    first, none, higher, filled, toggled, after = out
    assert re.findall(r'<i class="is-([a-z]+)" title="([^"]*)"', first) == [("good", "a: lower"), ("bad", "b: higher"), ("failed", "c&lt;i&gt;: did not finish"),
                                                                             ("none", "d: not run"), ("same", "e: the same"), ("good", "f: lower")]
    assert 'aria-label="6 cases: 2 lower, 1 higher, 1 the same, 1 did not finish, the rest not run"' in first and "6 study cases" in _plain(first)
    legend = re.search(r'<div class="case-legend">.*?</div>', first, re.S)[0]
    assert re.findall(r"</i>([^<]*)</span>", legend) == ["2 lower", "1 higher", "1 the same", "1 did not finish", "not run"], "the document has no count of those not run"
    assert "Case by case" not in none, "one that ran on no case has none"
    assert re.findall(r'<i class="is-([a-z]+)" title', higher)[:2] == ["bad", "good"] and "1 higher, 2 lower" in higher.replace("2 lower, 1 higher", ""), "the words stay, the colours follow the goal"
    assert "Show the 4 cases" in filled and "Show the" not in first, "the cases one by one are the detail's"
    cells = re.findall(r'<tr><td class="mono">(.*?)</td><td>(.*?)</td></tr>', filled)
    assert cells == [("a", "1.2 % lower"), ("c&lt;i&gt;", "did not finish"), ("d", "not run"), ("e", "the same")] or cells[0] == ("a", "1.2 % higher")
    assert toggled == ["true", False] and 'aria-expanded="true" aria-controls="fold-one-cases"' in after, "it stays open when its part is drawn again"


def test_what_it_changed_is_today_and_this_one_on_the_range_and_the_rest_in_a_line():
    doc = document()
    doc["settings"][0].update(low=1, high=99)
    out = _drawer(doc, """
      S.st.tries = {parameters: [{name: "size", log: true}], combinations: []};
      var seen = [show(1), show(12), show(11)];
      row(8).differs = []; seen.push(show(8));
      row(6).settings = {}; row(6).differs = []; seen.push(show(6));
      S.st.doc.study.vary = {settings: {}, data: {x: {}}}; seen.push(show(8));
      row(7).settings = {mode: null, size: 5}; row(7).differs = ["size"]; seen.push(show(7));
      process.stdout.write(JSON.stringify(seen));""")
    one, texts, none, same, running, data, missing = out
    assert 'class="chg-track"' in one and "Size 1 99 40 → 10" in _plain(one).replace(" today this one · in the range tried", "")
    assert "As today: mode fast, keep on" in _plain(one), "every value in the one formatter"
    assert "cost limit" not in one.lower() and "null" not in one and "·</" not in one, "a setting without a value is not there"
    assert "Size 1 99 40 → 5" in _plain(texts) and "As today: mode slower (x2)" in _plain(texts), "a data change in the document's words"
    assert "The run kept no values of it." in none and "As today" not in none
    assert "Nothing: these are today’s settings." in same and "As today: size 80, mode fast, keep off" in _plain(same)
    assert "Its values are not written yet." in running and "Nothing: this is today’s data." in data
    assert "mode" not in _plain(missing).split("As today")[-1], "a missing value is blank"
    assert "chg-key" in one and "chg-key" not in same


def test_a_code_studys_drawer_is_the_diff_and_has_no_settings_file():
    doc = code_document()
    doc["rows"][4]["diff_stat"] = doc["rows"][5]["diff_stat"] = None
    doc["rows"][1]["diff_stat"] = {"added": 2, "removed": 1, "files": 3}
    out = _drawer(doc, """
      S.st.doc.study.vary = {code: {}}; S.st.results = {downloads: [{name: "settings_json"}]};
      var seen = [show(2), show(5), show(6)];
      S.comboDrawer(id(2)); answers.pop().yes({parameters: [], evaluations: [], by_case: [], diff: "--- a/x.py\\n+++ b/x.py\\n@@ -1 +1 @@\\n-old <b>\\n+new\\n"});
      settle().then(function () { seen.push(all()); process.stdout.write(JSON.stringify(seen)); });""")
    assert "+2 −1 lines in 3 files" in _plain(out[0]) and "The run kept no change of it." in out[1] and "Its change is not written yet." in out[2]
    assert '<span class="diff-del">-old &lt;b&gt;</span><span class="diff-add">+new</span>' in out[3] and "Save its settings file" not in "".join(out) and "As today" not in "".join(out)


def test_what_the_failed_runs_printed_and_how_each_was_started():
    run = {"ok": False, "instance": "a<b", "stage": "full", "failure": "exit code 1", "stderr_tail": "no <licence>\n", "duration_s": 12, "argv": ["solver", "--x"]}
    out = _drawer(document(), f"""
      var run = {json.dumps(run)}, seen = [];
      S.comboDrawer(id(4)); seen.push(all());
      answers.pop().yes({{parameters: [], by_case: [], evaluations: [run, {{ok: true}}, Object.assign({{}}, run, {{stderr_tail: "", argv: null}})]}});
      settle().then(function () {{
        seen.push(all());
        S.comboDrawer(id(10)); answers.pop().yes({{parameters: [], by_case: [], evaluations: [1, 2, 3, 4, 5, 6, 7, 8, 9].map(function () {{ return run; }})}});
        return settle();
      }}).then(function () {{
        seen.push(all());
        S.st.tries = {{parameters: [], combinations: [{{id: "g000-c0000", base: true, n: 0, cases: {{}}}}]}};
        DOC.start.settings = {{size: 40, mode: "fast"}};
        S.comboDrawer("g000-c0000"); seen.push(opened.title, all()); answers.pop().yes({{parameters: [], by_case: [], evaluations: [run]}});
        return settle();
      }}).then(function () {{ seen.push(all()); process.stdout.write(JSON.stringify(seen)); }});""")
    assert "What the failed runs printed" not in out[0]
    assert "What the failed runs printed" in out[1] and "no &lt;licence&gt;" in out[1] and "a&lt;b" in out[1] and "exit code 1 after 12 s" in out[1] and "It printed nothing." in out[1]
    assert out[1].count("How it was started") == 1 and "solver --x" in out[1] and 'aria-expanded="false"' in out[1]
    assert "The first 6 of 9." in _plain(out[2]) and out[2].count('class="sub-section"') == 6
    assert "Today’s settings" in out[4] and "As today" not in out[4]
    assert out[3] == "The starting point" and "What every combination is compared with." in out[4] and "Compare with another" not in out[4]
    assert 'aria-expanded="true" aria-controls="fold-one-failed"' in out[5], "what a person came for: the starting point's failed runs"


def test_the_drawer_is_drawn_from_the_row_first_and_a_detail_that_cannot_be_read_is_no_toast():
    out = _drawer(document(), """
      S.comboDrawer(id(1));
      var seen = [opened.title, opened.kicker, opened.wide, _(all()), asked.slice(), numbers.slice()];
      function _(m) { return /Try again/.test(m); }
      answers.pop().no(new Error("no")); var rest;
      settle().then(function () { rest = all(); seen.push(_(rest), toasts.slice()); opened.acts.again(); seen.push(asked.length); answers.pop().yes({parameters: [], evaluations: [], by_case: [{case: "a", outcome: "lower", change_pct: 2}]}); return settle(); })
        .then(function () { seen.push(_(all()), /Show the 1 case/.test(all()), rest); process.stdout.write(JSON.stringify(seen)); });""")
    assert out[:6] == ["Combination 1 · round 1", True, True, False, ["/api/studies/t/tries/g000-c0001?run=r1"], [1]]
    assert out[6] is True and out[7] == [] and out[8] == 2 and out[9:11] == [False, True]
    assert "Full look: 2.0 % lower" in _plain(out[11]), "and its row is shown all the same"


def test_a_poll_and_the_verdict_change_the_parts_of_the_drawer_that_are_others_and_nothing_else():
    """A poll with the same row writes nothing and asks for nothing. One that brings another row draws the parts it changed and
    asks for the detail anew, once at a time; what is typed in the compare form stays; the verdict's pill comes; a combination
    that left the run says so and stays."""
    doc = document()
    doc["rows"][5]["cases"] = CASES
    out = _drawer(doc, """
      var seen = {};
      S.comboDrawer(id(6)); answers.shift().yes({parameters: [], evaluations: [], by_case: []});
      settle().then(function () {
        writes = []; asked = []; S.refreshDrawer(); seen.same = [writes.slice(), asked.length];
        els["compare-number"] = button("", ""); opened.acts.compare(); els["compare-number"].value = "12"; writes = [];
        Object.assign(row(6), {state: "full", change_pct: 1.5}); S.refreshDrawer(); seen.full = [writes.slice(), asked.length, /1.5 %<.span> lower/.test(all()), els["compare-number"].value];
        row(6).cases = Object.assign({}, row(6).cases, {lower: 3}); writes = []; S.refreshDrawer(); seen.busy = [writes.slice(), asked.length];
        answers.shift().yes({parameters: [], evaluations: [], by_case: [{case: "a", outcome: "lower", change_pct: 2}]}); return settle();
      }).then(function () {
        seen.again = asked.length; answers.shift().yes({parameters: [], evaluations: [], by_case: []}); return settle();
      }).then(function () {
        writes = []; row(6).checked = "use"; S.st.results = {final: {}, downloads: [{name: "settings_json"}]}; S.refreshDrawer();
        seen.verdict = [writes.slice(), /Final check: use it/.test(all()), opened.title];
        answers.shift().no(new Error("no")); return settle();
      }).then(function () {
        seen.kept = /Try again/.test(all());
        DOC.rows = DOC.rows.filter(function (r) { return r.n !== 6; }); asked = []; S.refreshDrawer();
        seen.gone = [/no longer in this run/.test(all()), /Final check: use it/.test(all()), /Compare/.test(all()), asked.length];
        S.st.group = "b"; writes = []; DOC.rows = []; S.refreshDrawer(); seen.group = writes.length; S.st.group = "";
        EK.closeDrawer(); S.refreshDrawer(); seen.closed = [writes.length, numbers[numbers.length - 1]];
        process.stdout.write(JSON.stringify(seen));
      });""")
    assert out["same"] == [[], 0]
    assert out["full"][0] == ["one-state"] and out["full"][1:] == [1, True, "12"]
    assert out["busy"] == [["one-cases"], 1], "one detail at a time"
    assert out["again"] == 2, "and again, when the row changed meanwhile"
    assert "one-state" in out["verdict"][0] and "one-cases" not in out["verdict"][0] and out["verdict"][1:] == [True, "Combination 6 · round 2"]
    assert out["kept"] is False, "what was read before stays"
    assert out["gone"] == [True, True, False, 0] and out["group"] == 0 and out["closed"] == [0, None]
    update = STUDY_PAGE[STUDY_PAGE.index("  function update() {"):]
    assert "S.refreshDrawer();" in update[:update.index("\n  }\n")]


def test_compare_with_another_asks_for_a_number_and_picks_the_two():
    out = _drawer(document(), """
      var seen = [], shown = [];
      S.showView = function (name) { shown.push(name); }; S.sayTable = function (text) { shown.push(text); };
      S.st.picks = [id(7), id(8)];
      show(1);
      els["compare-number"] = button(); els["compare-ask"] = button();
      seen.push(/Compare with another/.test(all()));
      opened.acts.compare(); seen.push(/data-submit="compare-go"/.test(all()), els["compare-number"].focused);
      ["", "ten", "900", "1", "0"].forEach(function (text) { els["compare-number"].value = text; opened.acts["compare-go"](button()); seen.push(/<[/]svg>([^<]*)<[/]span><[/]div>/.exec(all())[1]); });
      seen.push(S.st.picks.slice());
      els["compare-number"].value = " 12 "; opened.acts["compare-go"](button());
      seen.push(S.st.picks.slice(), opened, shown);
      S.comboDrawer(id(1)); opened.acts.compare(); opened.acts["compare-cancel"](); seen.push(/Compare with another/.test(all()), els["compare-ask"].focused);
      process.stdout.write(JSON.stringify(seen));""")
    assert out[:3] == [True, True, True]
    assert out[3:8] == ["Type a number.", "Type a number.", "No combination 900 in this run", "That is this one. Type another number.", "The starting point cannot be picked."]
    assert out[8] == ["g000-c0007", "g000-c0008"] and out[9] == ["g000-c0001", "g000-c0012"], "the two, and no other"
    assert out[10] is None and out[11] == ["combinations", "1 and 12 are picked"] and out[12:] == [True, True]


def test_its_settings_file_is_offered_where_the_run_has_one_and_it_has_values():
    out = _drawer(document(), """
      S.st.group = "long haul"; S.st.results = {downloads: [{name: "settings_json"}]};
      var seen = [show(1), show(11)];
      S.st.results = {downloads: [{name: "data_changes"}]}; seen.push(show(1)); S.st.results = null; seen.push(show(1));
      process.stdout.write(JSON.stringify(seen));""")
    assert re.search(r'<a href="/api/studies/t/download/settings_json\?run=r1&amp;group=long%20haul&amp;combination=g000-c0001" class="link btn btn-secondary" download>Save its settings file</a>', out[0])
    assert not any("Save its settings file" in m for m in out[1:])


def test_a_drawers_names_of_any_length_and_kind_are_escaped():
    doc = document()
    bad = '<b>"x" & ' + "a/very/long/path/" * 12
    doc["rows"][0].update(why=bad, cases={"of": 1, "lower": 1, "higher": 0, "same": 0, "failed": 0, "by_case": [{"case": bad, "outcome": "lower"}]}, texts={"size": bad})
    doc["settings"][0]["label"] = bad
    doc["settings"][1].update(label=bad, choices=[bad, "fast"])
    out = _drawer(doc, """
      S.comboDrawer(id(1)); answers.pop().yes({parameters: [], by_case: [{case: DOC.rows[0].cases.by_case[0].case, outcome: "lower", change_pct: 1}], evaluations: [{ok: false, instance: DOC.rows[0].why, stage: DOC.rows[0].why, failure: DOC.rows[0].why, argv: [DOC.rows[0].why]}]});
      settle().then(function () { process.stdout.write(JSON.stringify(all())); });""")
    assert "<b>&quot;" not in out and '<b>"x"' not in out and out.count("&lt;b&gt;&quot;x&quot; &amp; a/very") >= 8


def test_the_drawer_without_the_combinations_document_is_drawn_from_the_tries():
    out = _drawer(document(), """
      S.st.combos = null; S.st.h = {settings: [{name: "x", label: "Moves"}]};
      S.st.tries = {parameters: [], combinations: [{id: "s", base: true, n: 1, cases: {}}, {id: "c2", n: 2, round: 1, full: true, change_pct: 2, parent: "s", cases: {}, params: {x: 2}},
        {id: "c3", n: 3, round: 1, excluded: "Broke a guardrail", cases: {}}]};
      S.comboDrawer("c2"); var first = all();
      answers.pop().yes({parameters: [{name: "x", type: "int", changed: true, default: 1, value: 2, low: 0, high: 4, choices: []}, {name: "y", type: "choice", changed: false, default: "far", value: "far"}], evaluations: [], by_case: [{case: "a", outcome: "lower", change_pct: 2}]});
      settle().then(function () { var d = all(); S.comboDrawer("c3"); process.stdout.write(JSON.stringify([first, d, all()])); });""")
    assert "Full look: 2.0 % lower on the cases it learned from, not checked" in _plain(out[0]) and "Came from today’s settings" in out[0]
    assert "Moves" in out[1] and "1 → 2" in _plain(out[1]) and "As today: y far" in _plain(out[1]) and "Show the 1 case" in out[1] and "Compare with" not in out[1]
    assert "Left out" in out[2] and "Broke a guardrail" in out[2]


def test_the_drawers_sizes_are_the_artboards_and_on_a_phone_its_targets_are_44_px():
    def rule(selector: str, css: str = CSS) -> str:
        return css[css.index(selector + " {"):].split("}")[0]

    assert "repeat(var(--n), minmax(0, 1fr))" in rule(".case-cells") and "gap: 3px" in rule(".case-cells") and "height: 26px" in rule(".case-cells i")
    assert "160px minmax(0, 1fr) 138px" in rule(".one .chg") and "background: var(--ink-1)" in rule(".one .trk-new, .one .chg-key .is-new")
    assert "var(--good)" in rule(".case-cells .is-good, .case-legend .is-good") and "var(--warning)" in rule(".case-cells .is-failed, .case-legend .is-failed")
    phone = CSS[CSS.index("/* one combination, on a phone */"):]
    assert "min-height: 44px" in phone[:900] and "grid-template-columns: minmax(0, 1fr) auto" in phone[:900]
