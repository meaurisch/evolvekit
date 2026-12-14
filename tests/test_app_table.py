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


def test_the_default_sort_is_the_goal_full_looks_first_ties_by_number_and_failed_and_out_last():
    # 2 and 8 tie on 9.5; 9 has only a value (90); 3 is a quick look; 6 is running and has none; 5 (out) has a percent, 4 and 10 (failed) none
    order = _keys({})
    assert order[:7] == [2, 8, 12, 1, 11, 7, 9], "the full looks; a value with no percent follows the percents"
    assert order[7:9] == [3, 6], "a quick look on few cases never stands above the one that was checked; then what runs"
    assert order[9:] == [5, 4, 10], "failed and left out last, still by the goal among themselves"
    assert _keys({"sort": {"key": "m:cost", "dir": "asc"}}) == [7, 11, 1, 12, 2, 8, 9, 3, 6, 5, 4, 10], "whichever way"
    assert _keys({"sort": {"key": "m:time", "dir": "asc"}}) == list(range(1, 13)), "another column sorts plainly"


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
    assert sorted(_keys({"filters": [{"column": "s:size", "op": "above", "value": 90}]})) == [10], "above, not at least"
    assert sorted(_keys({"filters": [{"column": "s:size", "op": "below", "value": 20}]})) == [1, 12], "below, not at most"
    assert sorted(_keys({"filters": [{"column": "m:cost", "op": "above", "value": 9.5}]})) == [2, 8], "the goal's: at least"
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
    words = _run("var o = {}; T.columns(DOC).forEach(function (c) { o[c.key] = T.ops(c).map(function (x) { return x.words; }); }); console.log(JSON.stringify(o));", data=document())
    assert words["s:size"] == ["above", "below", "equal to"] and words["s:mode"] == ["equal to", "one of"] and words["m:cost"] == ["at least", "at most"]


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
      console.log(JSON.stringify([w("m:cost", "above", 3), w("m:cost", "below", 3), w("m:cost", "above", -2), w("m:time", "below", 1200), w("s:size", "above", 90), w("s:size", "is", 5),
        w("s:keep", "is", false), w("s:mode", "one_of", ["fast", 3]), w("m:cost", "above", 3.446812058137978), w("m:cost", "above", 12.3456), w("m:cost", "above", 0.0345678),
        w("m:cost", "above", -3.446812058137978), w("m:cost", "above", 12.25), w("s:size", "above", 3.446812058137978)]));""", data=document())
    assert out == ["Cost at least 3 % lower", "Cost at most 3 % lower", "Cost at most 2 % higher", "Time below 1,200 s", "Size above 90", "Size equal to 5",
                   "Keep is off", "Mode one of fast, 3",
                   # A goal's that came from a key is short (the filter keeps it whole); one that was typed stands as it was.
                   "Cost at least 3.4 % lower", "Cost at least 12.3 % lower", "Cost at least 0.035 % lower", "Cost at most 3.4 % higher", "Cost at least 12.25 % lower",
                   "Size above 3.44681"]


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
    assert out[5] == ["cost, best first, full looks first", "cost, best last, full looks first", "time, smallest first", "size, largest first", "mode, A to Z", "keep, off first", "state, running first",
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
    # Judge the median of the samples, not the slowest one: a single sample can stall on a busy runner.
    assert max(t["median"] for t in out) < 100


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
        groups = [{"full": 0, "quick": 1, "running": 1}.get(s, 2) for s, _ in pct]
        assert groups == sorted(groups), (state, "full looks first")
        for group in (0, 1):
            seen = [p for s, p in pct if {"full": 0, "quick": 1, "running": 1}.get(s, 2) == group and p is not None]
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
    assert "1 of 1 · sorted by cost<" in _tab(one, "S.st.table.chip = 'full'; process.stdout.write(JSON.stringify(tab()));"), "of one state nothing is first"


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
    assert _plain(out["bar"]) == "2 selected: 2 and 4 Clear Compare the two" and out["same"] and out["ticked"] == 1, "one of them is not in the filter, and is picked all the same"
    assert _plain(out["one"]) == "1 selected: 2 Clear" and out["run"] == ""


def test_a_number_that_is_not_in_the_run_says_so():
    out = _tab(document(), """
      var els = {"find-number": {value: "", attrs: {}, setAttribute: function (k, v) { this.attrs[k] = v; }, removeAttribute: function (k) { delete this.attrs[k]; }}, "find-error": {textContent: ""}}, opened = [];
      document.getElementById = function (id) { return els[id] || null; };
      S.comboDrawer = function (id) { opened.push(id); };
      function find(text) { els["find-number"].value = text; S.combinationActs()["find-number"](); return [els["find-error"].textContent, els["find-number"].attrs["aria-invalid"] || ""]; }
      process.stdout.write(JSON.stringify([find("900"), find("4"), find("ten"), find(" 0 "), find(""), opened]));""")
    assert out[:5] == [["No combination 900 in this run", "true"], ["", ""], ["Type a number.", "true"], ["", ""], ["", ""]]
    assert out[5] == ["g000-c0004", "g000-c0000"], "whatever the page or the filter, the starting point too"


def test_find_a_number_is_empty_again_once_it_has_opened_one_and_what_was_wrong_stays_until_the_next_typing():
    out = _tab(document(), """
      var els = {"find-number": {value: "", attrs: {}, setAttribute: function (k, v) { this.attrs[k] = v; }, removeAttribute: function (k) { delete this.attrs[k]; }}, "find-error": {textContent: ""}};
      document.getElementById = function (id) { return els[id] || null; };
      var opens = true;
      S.comboDrawer = function (id) { if (opens) S.st.drawer = {id: id}; };
      var input = els["find-number"], acts = S.combinationActs();
      function now() { return [input.value, els["find-error"].textContent, input.attrs["aria-invalid"] || ""]; }
      function find(text) { input.value = text; acts["find-number"](); return now(); }
      var opened = find("4"), wrong = find("900"), again = find("900");
      input.value = "90"; acts["find-typed"](input); var typed = now();
      var other = find("0"); opens = false; var held = find("4");
      process.stdout.write(JSON.stringify([opened, wrong, again, typed, other, held, /id="find-number"[^>]*data-input="find-typed"/.test(tab())]));""")
    assert out[0] == ["", "", ""], "opened: empty for the next one"
    assert out[1] == out[2] == ["900", "No combination 900 in this run", "true"], "what is wrong is there to correct"
    assert out[4] == ["", "", ""], "another one opened over the first"
    assert out[5] == ["4", "", ""], "nothing opened (another kind of case is on its way): what was typed stays"
    assert out[3] == ["90", "", ""] and out[6], "the next typing takes the sentence away, and not what is typed"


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
    assert _order(out) == [2, 8, 12, 1, 11, 7, 9, 3, 6, 5, 4, 10], "the goal, full looks first, as the table"
    chips = re.findall(r'class="seg-chip" data-act="chip" data-arg="(\w+)"[^>]*>(.*?)</button>', out, re.S)
    assert [_plain(body) for _, body in chips] == ["All 12", "Running 1", "Full 7", "Quick 1", "Failed 2", "Left out 1"]
    tools = out[:out.index('data-slot="combo-reasons"')]
    said = [tools.index(x) for x in ('id="pop-sort"', 'id="pop-filter"', 'id="only-changes"', 'id="find-number"', "combo-csv")]
    assert said == sorted(said), "Sort and Filter and the switch, then Find a number and the file"
    assert 'aria-label="Sort: cost, best first, full looks first"' in tools and "Sort: Cost ↓" in _plain(tools) and "+ Filter" not in tools


def test_a_card_says_its_number_state_goal_round_measures_changes_and_reason():
    doc = document()
    doc["rows"][1]["measures"]["time"] = 39.9
    doc["rows"][1].update(settings={"size": 1200, "mode": "slow", "keep": True, "cost": 1.5}, differs=["keep", "size", "mode"])
    out = _cards(doc, DRAWN)
    best = _parts(_card(out, 2))
    assert 'href="#/study/t?run=r1&amp;view=combinations&amp;n=2"' in best["top"] and _plain(best["top"]) == "2 Full look"
    assert 'aria-label="Select 2"' in best["top"] and "c-pick" in best["top"]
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
    assert body.index(">Selected<") < body.index("c0007") < body.index("c0003") < body.index("Selected stay on top · then by cost") < body.index("c0002")
    assert "Selected stay on top" not in out["nothing"] and "Selected stay on top" not in out["none"]
    assert "12 combinations shown" in _plain(out["all"]) and "7 combinations shown" in _plain(out["full"]), "the rows the filter leaves"
    tray = re.search(r'<div class="tray".*?</div>', out["all"], re.S)[0]
    assert _plain(tray) == "2 selected · 7, 3 Clear Compare" and 'data-act="unpick-all"' in tray and 'role="region" aria-label="Selected combinations"' in tray
    assert "1 selected · 3 Clear" in _plain(out["one"]) and 'class="tray"' not in out["none"] and "picked-bar" not in out["all"]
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
    assert out == [1, 0, ["g000-c0007"], "7 is selected, on top of the list"]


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
    out = _cards(doc, "var told = tab(); S.st.owed = true; var owed = tab(); S.st.owed = false; DOC.live = true; S.st.status.phase = 'search'; DOC.rows[1].checked = null; process.stdout.write(JSON.stringify([told, owed, tab()]));")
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
      S.st.status.goal.direction = "higher"; seen.push(show(1)); S.st.status.goal.direction = "lower";
      S.comboDrawer(id(1)); answers.pop().yes({parameters: [], evaluations: [], by_case: [{case: "a", outcome: "lower", change_pct: 1.23}, {case: "c<i>", outcome: "failed", change_pct: null}, {case: "d", outcome: null, change_pct: null}, {case: "e", outcome: "same", change_pct: 0.01}]});
      settle().then(function () {
        var fold = button("one-cases"), part = els["fold-one-cases"] = {hidden: false};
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
    assert re.findall(r'<i class="is-([a-z]+)" title', higher)[:2] == ["bad", "good"] and 'aria-label="6 cases: 1 higher, 2 lower, ' in higher, "the words stay, the colours follow the goal"
    assert "4 cases one by one" in filled and "one by one" not in first, "the cases one by one are the detail's"
    cells = re.findall(r'<tr><td class="mono">(.*?)</td><td>(.*?)</td></tr>', filled)
    assert cells == [("a", "1.2 % lower"), ("c&lt;i&gt;", "did not finish"), ("d", "not run"), ("e", "the same")]
    assert 'aria-expanded="true" aria-controls="fold-one-cases"' in filled, "few cases are read without a press (W7, two clicks)"
    assert toggled == ["false", True] and 'aria-expanded="false" aria-controls="fold-one-cases"' in after, "it stays as it was left when its part is drawn again"


def test_many_cases_one_by_one_start_closed():
    doc = document()
    doc["rows"][0]["cases"] = {**CASES, "of": 13}
    out = _drawer(doc, """
      S.comboDrawer(id(1)); answers.pop().yes({parameters: [], evaluations: [], by_case: [{case: "a", outcome: "lower", change_pct: 1.23}]});
      settle().then(function () { process.stdout.write(JSON.stringify([all()])); });""")
    assert 'aria-expanded="false" aria-controls="fold-one-cases"' in out[0]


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
        .then(function () { seen.push(_(all()), /1 case one by one/.test(all()), rest); process.stdout.write(JSON.stringify(seen)); });""")
    assert out[:6] == ["Combination 1 · round 1", True, True, False, ["/api/studies/t/tries/g000-c0001?run=r1"], [1]]
    assert out[6] is True and out[7] == [] and out[8] == 2 and out[9:11] == [False, True]
    assert "The rest could not be read. Try again" in _plain(out[11])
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
        seen.stale = [/Its newest details could not be read[.] <a/.test(all()), /Show the/.test(all())];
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
    assert out["stale"] == [True, False], "what was read before stays, and is said to be of before"
    assert out["gone"] == [True, True, False, 0] and out["group"] == 0 and out["closed"] == [0, None]
    update = STUDY_PAGE[STUDY_PAGE.index("  function update() {"):]
    assert "S.refreshDrawer();" in update[:update.index("\n  }\n")]


def test_a_second_try_that_fails_says_so_and_a_stale_detail_is_read_again():
    """The detail that was read stays; as soon as it is of another row than the one that is shown, the drawer says that the
    newest could not be read, until it is: at *Try again*, or with the next row."""
    out = _drawer(document(), """
      var seen = [], said = [];
      S.sayTable = function (text) { said.push(text); };
      function line() { var m = /<p class="type-small ink-2">([^<]*)<a[^>]*>Try again/.exec(all()); return m ? m[1].trim() : ""; }
      async function land(ok) { var a = answers.shift(); if (ok) a.yes({parameters: [], evaluations: [], by_case: [{case: ok, outcome: "lower", change_pct: 1}]}); else a.no(new Error("no")); await settle(); }
      async function go() {
        S.comboDrawer(id(6)); await land(null); seen.push(line());
        opened.acts.again(); await land(null); seen.push(line(), said.slice());
        opened.acts.again(); await land(null); seen.push(line());
        opened.acts.again(); await land("first"); seen.push(line(), /first/.test(all()));
        row(6).change_pct = 1; S.refreshDrawer(); seen.push(line()); await land(null); seen.push(line(), /first/.test(all()));
        S.refreshDrawer(); seen.push(answers.length);
        opened.acts.again(); await land("second"); seen.push(line(), /second/.test(all()));
        process.stdout.write(JSON.stringify(seen));
      }
      go();""")
    assert out == ["The rest could not be read.", "The rest could not be read: 2 tries.", ["The rest could not be read: 2 tries."], "The rest could not be read: 3 tries.", "", True,
                   "", "Its newest details could not be read.", True, 0, "", True]


KINDS = """
  function kind(name) { S.st.status.group = {name: name, order: ["a", "b"]}; }
"""


def test_a_drawer_is_of_the_kind_of_case_that_was_shown_and_goes_when_another_comes():
    """A run per kind of case opened without `&group=`: the page moves to the next kind by itself, and at the run's end to the
    first. What the drawer asks for and saves is of the kind it was opened on, and no other kind's combination takes its place."""
    out = _drawer(document(), KINDS, """
      var seen = {}; S.drawView = function () {}; S.sayTable = function () {}; S.st.results = {downloads: [{name: "settings_json"}]};
      kind("a b"); seen.file = show(1); seen.asked = asked.slice();
      // Another kind has landed, and the page waits for a press to end before it draws.
      kind("b"); writes = []; els["compare-number"] = button("", "12");
      answers.shift().yes({parameters: [], evaluations: [], by_case: [{case: "x", outcome: "lower", change_pct: 1}]});
      settle().then(function () {
        opened.acts.compare(); opened.acts["compare-go"](); opened.acts.row(button(id(2)));
        seen.held = [writes.slice(), S.st.picks, opened.title, asked.length];
        S.refreshDrawer(); seen.moved = [!opened, numbers[numbers.length - 1], toasts.slice(), S.st.drawer];
        // The run's end, without `&group=`: the first kind again, its decisions with it.
        kind("b"); show(1); toasts = [];
        S.st.status.phase = "done"; kind("a b"); row(1).checked = "use"; S.refreshDrawer(); seen.ended = [!opened, toasts.slice()];
        // The same kind to the end: it stays.
        show(2); row(2).checked = "keep"; S.refreshDrawer(); seen.stays = [!!opened, /Final check: keep/.test(all())];
        // A kind that was asked for and that the run does not have: of the one that is shown.
        S.st.group = "unknown"; asked = []; show(3); seen.unknown = asked.slice();
        process.stdout.write(JSON.stringify(seen));
      });""")
    assert "settings_json?run=r1&amp;group=a%20b&amp;combination=g000-c0001" in out["file"] and out["asked"] == ["/api/studies/t/tries/g000-c0001?run=r1&group=a%20b"]
    assert out["held"] == [[], [], "Combination 1 · round 1", 1], "nothing of the other kind is put in it, picked or opened from it"
    assert out["moved"] == [True, None, ["The page now shows the kind of case b"], None]
    assert out["ended"] == [True, ["The page now shows the kind of case a b"]] and out["stays"] == [True, True]
    assert out["unknown"] == ["/api/studies/t/tries/g000-c0003?run=r1&group=a%20b"]


def test_the_side_by_side_goes_with_its_kind_of_case_too():
    doc = code_document()
    out = _drawer(doc, KINDS, PAIR, """
      S.st.doc.study.vary = {code: {}}; S.sayTable = function () {};
      kind("a"); pair(1, 2); opened.acts.note(button("pair-diff-a")); var seen = {asked: asked.slice()};
      kind("b"); writes = []; answers.shift().yes({diff: "+x"});
      settle().then(function () {
        swap(); seen.held = writes.slice();
        S.refreshDrawer(); seen.moved = [!opened, toasts.slice()];
        process.stdout.write(JSON.stringify(seen));
      });""")
    assert out == {"asked": ["/api/studies/t/tries/g000-c0001?run=r1&group=a"], "held": [], "moved": [True, ["The page now shows the kind of case b"]]}


def test_the_lines_of_a_change_name_the_file_where_the_tries_do():
    doc = code_document()
    doc["rows"][0]["diff_stat"] = {"added": 2, "removed": 1, "files": 1}
    out = _drawer(doc, """
      S.st.doc.study.vary = {code: {}};
      var seen = [show(1)];
      S.st.tries = {parameters: [], combinations: [{id: id(1), n: 1, cases: {}, diff_stat: {added: 2, removed: 1, files: ["app dir/solver.py"]}}]};
      seen.push(show(1));
      process.stdout.write(JSON.stringify(seen.concat([[S.diffWords({added: 1, removed: 0, files: 2}), S.diffWords({added: 0, removed: 0, files: 0})]])));""")
    assert "+2 −1 lines in 1 file" in _plain(out[0]) and "+2 −1 lines in solver.py" in _plain(out[1])
    assert out[2] == ["+1 −0 lines in 2 files", "No change: today’s code"] and "new Array" not in STUDY_PAGE


def test_how_a_run_was_started_stays_open_when_another_fails_before_it():
    out = _drawer(document(), """
      function run(c, seed) { return {ok: false, instance: c, stage: "full", seed: seed, argv: ["solver", c + seed]}; }
      var first = [run("b \\"c", 0), run("b \\"c", 1)];
      S.comboDrawer(id(4)); answers.shift().yes({parameters: [], by_case: [], evaluations: first});
      settle().then(function () {
        var ids = all().match(/data-arg="one-how-[^"]*"/g).map(function (x) { return x.slice(10, -1); }), fold = button(ids[1]);
        opened.acts.note(fold);
        row(4).why = "More."; S.refreshDrawer(); answers.shift().yes({parameters: [], by_case: [], evaluations: [run("a", 0)].concat(first)});
        return settle().then(function () { return ids; });
      }).then(function (ids) { process.stdout.write(JSON.stringify([ids, all()])); });""")
    ids, after = out
    assert len(set(ids)) == 2 and not any(" " in i for i in ids)
    folds = re.findall(r'aria-expanded="(true|false)" aria-controls="fold-(one-how-[^"]*)".*?<pre class="code">(.*?)</pre>', after, re.S)
    assert len({i for _, i, _ in folds}) == 3
    assert [(i, how) for state, i, how in folds if state == "true"] == [(ids[1], "solver b &quot;c1")], "the one that was opened, wherever it stands now"


def test_compare_with_another_asks_for_a_number_and_picks_the_two():
    out = _drawer(document(), """
      var seen = [], shown = [];
      S.drawView = function () { shown.push("drawn"); }; S.sayTable = function (text) { shown.push(text); }; S.pairDrawer = function (a, b) { shown.push([a, b]); return true; };
      S.st.picks = [id(7), id(8)];
      show(1);
      els["compare-number"] = button(); els["compare-ask"] = button();
      seen.push(/Compare with another/.test(all()));
      opened.acts.compare(); seen.push(/data-submit="compare-go"/.test(all()), els["compare-number"].focused);
      ["", "ten", "900", "1", "0"].forEach(function (text) { els["compare-number"].value = text; opened.acts["compare-go"](button()); seen.push(/<[/]svg>([^<]*)<[/]span><[/]div>/.exec(all())[1]); });
      seen.push(S.st.picks.slice());
      els["compare-number"].value = " 12 "; opened.acts["compare-go"](button());
      seen.push(S.st.picks.slice(), shown);
      S.comboDrawer(id(1)); opened.acts.compare(); opened.acts["compare-cancel"](); seen.push(/Compare with another/.test(all()), els["compare-ask"].focused);
      process.stdout.write(JSON.stringify(seen));""")
    assert out[:3] == [True, True, True]
    assert out[3:8] == ["Type a number.", "Type a number.", "No combination 900 in this run", "That is this one. Type another number.", "The starting point cannot be selected."]
    assert out[8] == ["g000-c0007", "g000-c0008"] and out[9] == ["g000-c0001", "g000-c0012"], "the two, and no other"
    assert out[10] == [["g000-c0001", "g000-c0012"], "drawn", "1 and 12 are selected"] and out[11:] == [True, True], "and side by side at once"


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
    assert "Moves" in out[1] and "1 → 2" in _plain(out[1]) and "As today: y far" in _plain(out[1]) and "1 case one by one" in out[1] and "Compare with" not in out[1]
    assert "Left out" in out[2] and "Broke a guardrail" in out[2]


def test_the_drawers_sizes_are_the_artboards_and_on_a_phone_its_targets_are_44_px():
    def rule(selector: str, css: str = CSS) -> str:
        return css[css.index(selector + " {"):].split("}")[0]

    assert "repeat(var(--n), minmax(0, 1fr))" in rule(".case-cells") and "gap: 3px" in rule(".case-cells") and "height: 26px" in rule(".case-cells i")
    assert "160px minmax(0, 1fr) 138px" in rule(".one .chg") and "background: var(--ink-1)" in rule(".one .trk-new, .one .chg-key .is-new")
    assert "var(--good)" in rule(".case-cells .is-good, .case-legend .is-good") and "var(--warning)" in rule(".case-cells .is-failed, .case-legend .is-failed")
    phone = CSS[CSS.index("/* one combination, on a phone */"):]
    assert "min-height: 44px" in phone[:900] and "grid-template-columns: minmax(0, 1fr) auto" in phone[:900]

# ---------------------------------------------------------------------------------------------- two side by side

PAIR = """
  // `pair(a, b)` opens two and is the drawer's markup; `swap()` presses *Compare with today instead* (and back).
  function pair(a, b) { S.pairDrawer(id(a), id(b)); return all(); }
  function swap() { opened.acts["pair-today"](button()); return all(); }
"""


def _pair(doc: dict, *parts: str):
    return _drawer(doc, PAIR, *parts)


def _pair_rows(markup: str) -> dict[str, str]:
    """The rows of the side by side by their name, as markup."""
    rows = re.split('<div class="chg pair-row(?: is-apart)?">', markup)[1:]
    return {_plain(re.search(r'<span class="chg-name">(.*?)</span></span>', r, re.S)[1]): r for r in rows}


def _vals(row: str) -> str:
    """The values at a row's end, in words (the spoken words apart)."""
    return _plain(re.search(r'<span class="chg-vals"[^>]*>(.*?)</span></div>', row, re.S)[1])


def _said(row: str) -> str:
    return _plain(re.search(r'<span class="sr-only">(.*?)</span>', row, re.S)[1])


def _at(row: str) -> dict[str, float]:
    """The markers of a row by their class, and where they are on the axis (percent)."""
    return {cls: float(left) for cls, left in re.findall(r'<i class="(pr-[^"]*)" style="left:([\d.]+)%', row)}


def test_the_picked_bar_and_the_tray_compare_two_and_not_one():
    out = _tab(document(), """
      S.pick("g000-c0002"); var one = [String(S.pickedHtml())]; S.pick("g000-c0007");
      var two = [String(S.pickedHtml())]; phone(true); two.push(String(S.pickedHtml())); S.unpick("g000-c0002"); one.push(String(S.pickedHtml()));
      phone(false); S.st.picks = ["g000-c0007", "gone"]; one.push(String(S.pickedHtml()));
      S.st.picks = ["g000-c0002", "g000-c0007"];
      var asked = []; S.pairDrawer = function (a, b) { asked.push(a, b); return Promise.resolve(); };
      var answer = S.combinationActs()["compare-two"]({});
      process.stdout.write(JSON.stringify([one, two, asked, answer === undefined]));""")
    assert [_plain(x) for x in out[1]] == ["2 selected: 2 and 7 Clear Compare the two", "2 selected · 2, 7 Clear Compare"]
    assert all('data-act="compare-two"' in x and "btn-primary" in x for x in out[1]) and not any("ompare" in x for x in out[0])
    assert out[2] == ["g000-c0002", "g000-c0007"] and out[3] is True, "no promise: its button keeps the focus"


def test_side_by_side_names_the_two_and_how_many_settings_differ():
    doc = document()
    doc["rows"][0]["settings"] = {"size": 10, "mode": "fast", "keep": True}
    doc["rows"][6]["settings"] = {"size": 70, "mode": "fast", "keep": True}
    out = _pair(doc, """
      var seen = [pair(1, 2)]; seen.push([opened.title, opened.kicker, opened.wide, opened.kind]);
      seen.push(pair(1, 7), pair(1, 8)); row(8).settings = row(1).settings; seen.push(pair(1, 8));
      seen.push(pair(1, 11), pair(11, 1)); row(12).settings = {}; seen.push(pair(11, 12), pair(1, 6));
      row(6).settings = {}; seen.push(pair(1, 6));
      DOC.settings = [DOC.settings[0]]; seen.push(pair(1, 7), pair(1, 8));
      S.st.doc.study.vary = {settings: {}, data: {x: {}}}; seen.push(pair(1, 7));
      S.st.doc.study.vary = {settings: {a: 1}}; DOC.settings.push({name: "mode", label: "Mode", type: "choice"}, {name: "keep", label: "Keep", type: "bool"}); row(2).settings.mode = "slow"; seen.push(pair(1, 2));
      process.stdout.write(JSON.stringify(seen));""")
    assert out[1] == ["Side by side", True, True, "pair"]
    heads = [re.sub(r" Compare with today instead.*", "", _plain(re.search(r'<h3 class="one-state">.*', x, re.S)[0])) for x in [out[0], *out[2:]]]
    assert heads[0] == "1 and 2 They differ in 2 of the 3 settings.", "the cost limit has no value in either: it is none of theirs"
    assert heads[1] == "1 and 7 They differ in 1 of the 3 settings." and heads[2].startswith("1 and 8 They differ in 2 of the 3")
    assert heads[3] == "1 and 8 Their 3 settings are the same."
    assert heads[4] == "1 and 11 The run kept no values of 11." and heads[5] == "11 and 1 The run kept no values of 11." and heads[6] == "11 and 12 The run kept no values of 11 and 12."
    assert heads[7] == "1 and 6 They differ in 2 of the 3 settings." and heads[8] == "1 and 6 The values of 6 are not written yet."
    assert heads[9] == "1 and 7 They differ in the one setting." and heads[10] == "1 and 8 Their one setting is the same."
    assert heads[11] == "1 and 7 They differ in the one data change."
    assert "They differ in all 3 settings." in _plain(out[13])
    assert "Settings that differ" in out[0] and "Settings that differ" not in out[4] and "Settings that differ" not in out[5] and "Measures" in out[5], "a pair without values shows measures and cases only"
    assert "Data changes that differ" in out[12]


def test_a_setting_that_differs_has_the_three_on_one_axis_and_the_three_values():
    doc = document()
    doc["settings"][0].update(low=0, high=100)
    doc["rows"][0]["settings"].update(size=20, mode="slow")
    doc["rows"][1]["settings"].update(size=60)
    out = _pair(doc, """
      var seen = [pair(1, 2)];
      S.st.tries = {parameters: [{name: "size", log: true}], combinations: []}; DOC.settings[0].low = 1; seen.push(pair(1, 2));
      S.st.tries = null; row(2).settings.size = 20.2; row(2).settings.mode = undefined; seen.push(pair(1, 2));
      row(2).settings.mode = "fast"; seen.push(pair(2, 12));
      DOC.settings[1].choices = ["a", "b", "c", "d", "e", "f", "fast"]; seen.push(pair(1, 8));
      process.stdout.write(JSON.stringify(seen));""")
    rows = _pair_rows(out[0])
    assert list(rows) == ["Cost", "Size", "Mode", "Keep"] and "Cost limit" not in rows
    assert _at(rows["Size"]) == {"pr-today": 40.0, "pr-b": 60.0, "pr-a": 20.0} and 'class="pr-way" style="left:20.00%;width:40.00%"' in rows["Size"]
    assert _vals(rows["Size"]) == "20 · 60 · 40" and _said(rows["Size"]) == "1 20; 2 60; today 40"
    assert _said(rows["Keep"]) == "1 on; 2 off; today off" and _vals(rows["Keep"]) == "on · off · off"
    assert re.findall(r'<span class="(opt-[a-z -]+)">([^<]*)', rows["Keep"]) == [("opt-b is-today", "off"), ("opt-a", "on")]
    assert re.findall(r'<span class="(opt-[a-z -]+)">([^<]*)', rows["Mode"]) == [("opt-b is-today", "fast"), ("opt-a", "slow"), ("opt-other", "3")], "a choice is its options; today's is where 2 is"
    log = _pair_rows(out[1])
    assert _at(log["Size"]) == {"pr-today": 80.1, "pr-b": 88.91, "pr-a": 65.05}, "on the logarithmic scale it was tried on"
    near = _pair_rows(out[2])
    assert set(_at(near["Size"])) == {"pr-a", "pr-b is-under", "pr-today"}, "two in one place: the ring goes round the dot"
    assert _vals(near["Mode"]) == "1: slow · today fast" and "null" not in near["Mode"] and "undefined" not in near["Mode"], "a missing value is blank, and no dot stands for it"
    assert _vals(_pair_rows(out[3])["Mode"]) == "fast · slower (x2) · fast", "a data change in the document's words"
    many = _pair_rows(out[4])["Mode"]
    assert "opt-" not in many and "chg-track" not in many and _vals(many) == "slow · fast · fast", "more options than a line holds: the words alone"


def test_every_measure_has_its_row_the_goals_in_its_own_words():
    doc = document()
    for r in doc["rows"]:
        if r["measures"]:
            r["measures"]["time"] = 10.0 + r["n"]
    out = _pair(doc, """
      var seen = [pair(1, 2), pair(1, 7)];
      S.st.status.goal.direction = "higher"; seen.push(pair(1, 2)); S.st.status.goal.direction = "lower";
      seen.push(pair(2, 9)); row(9).measures = {}; seen.push(pair(2, 9));
      row(2).measures = {cost: 90.5}; row(1).measures = {cost: 90.5}; row(1).change_pct = row(2).change_pct = 9.5; seen.push(pair(1, 2));
      process.stdout.write(JSON.stringify(seen));""")
    rows = _pair_rows(out[0])
    assert list(rows)[:2] == ["Cost", "Time (s)"], "the goal first"
    assert _vals(rows["Cost"]) == "2.0 · 9.5 % lower" and _said(rows["Cost"]) == "1 2.0 % lower; 2 9.5 % lower; today 100 km"
    where = _at(rows["Cost"])
    assert where["pr-today"] < where["pr-a"] < where["pr-b"], "right where it goes the goal's way"
    assert 'class="is-good"' in rows["Cost"] and _vals(rows["Time (s)"]) == "11 · 12 · 12" and _said(rows["Time (s)"]) == "1 11; 2 12; today 12"
    assert _at(rows["Time (s)"]) == {"pr-today": 95.0, "pr-b": 95.0, "pr-a": 5.0}
    worse = _pair_rows(out[1])["Cost"]
    assert _vals(worse) == "2.0 % lower · 3.0 % higher" and 'class="is-bad"' in worse and _at(worse)["pr-b"] < _at(worse)["pr-today"] < _at(worse)["pr-a"]
    assert _vals(_pair_rows(out[2])["Cost"]) == "2.0 · 9.5 % higher"
    assert _vals(_pair_rows(out[3])["Cost (km)"]) == "90.5 · 90 · 100", "one of them without a percent: the values of both"
    assert _vals(_pair_rows(out[4])["Cost"]) == "2: 9.5 % lower", "one without a value is blank"
    same = _pair_rows(out[5])
    assert list(same)[0] == "Cost" and "Time (s)" not in same and _vals(same["Cost"]) == "9.5 · 9.5 % lower"
    assert "on the cases they learned from" in _plain(out[0]) and "better" not in "".join(out).lower()


def test_two_on_different_cases_have_a_today_each_and_a_line_says_so():
    doc = document()
    cases = {"of": 4, "lower": 0, "higher": 0, "same": 0, "failed": 0}
    for n, names in ((1, "abcd"), (3, "ab"), (2, "ab"), (7, "cd")):
        doc["rows"][n - 1]["cases"] = {**cases, "lower": len(names), "by_case": [{"case": c, "outcome": "lower" if c in names else None} for c in "abcd"]}
    doc["rows"][2].update(measures={"cost": 96.0, "time": 5.0}, on=2, today={"cost": 101.0, "time": 6.0})
    doc["rows"][0]["measures"]["time"] = 11.0
    doc["rows"][1].update(state="quick", measures={"cost": 95.0, "time": 4.0}, on=2, today={"cost": 101.0, "time": 6.0})
    doc["rows"][6].update(state="quick", measures={"cost": 95.0, "time": 4.5}, on=2, today={"cost": 99.0, "time": 7.0})
    out = _pair(doc, """
      var seen = [pair(1, 3), pair(3, 2), pair(3, 7)]; row(7).on = null; seen.push(pair(3, 7));
      pair(3, 1); seen.push(swap()); seen.push(pair(1, 4));
      process.stdout.write(JSON.stringify(seen));""")
    two = _pair_rows(out[0])
    assert "They ran on different cases (1: 4 cases, 3: 2 cases). Today is marked for each, above the line for 1 and below it for 3." in _plain(out[0])
    assert {"pr-today is-a", "pr-today is-b"} <= set(_at(two["Cost"])) and {"pr-today is-a", "pr-today is-b"} <= set(_at(two["Time (s)"]))
    assert _vals(two["Time (s)"]) == "11 (today 12) · 5 (today 6)" and _said(two["Time (s)"]) == "1 11, today 12; 3 5, today 6"
    assert 'class="pr-way"' not in two["Time (s)"], "nothing joins what was measured on different cases"
    assert 'class="is-few">4.0<' in two["Cost"] and 'class="is-good">2.0<' in two["Cost"], "one that is not a full look is muted"
    same = _pair_rows(out[1])
    assert "different cases" not in out[1] and "on the same 2 cases" in _plain(out[1]) and _vals(same["Time (s)"]) == "5 · 4 · 6", "today on those very cases"
    assert "They ran on different cases (3: 2 cases, 7: 2 cases)." in _plain(out[2]) and "different cases" not in out[3]
    alone = _pair_rows(out[4])
    assert "on the 2 cases it ran" in _plain(out[4]) and _vals(alone["Time (s)"]) == "5 · 6" and "different cases" not in out[4]
    assert "different cases" not in out[5], "one that has no measures ran on none to speak of"
    doc["rows"][2].update(change_pct=None, today={})
    doc["rows"][6].update(change_pct=None, on=2)
    one = _pair(doc, "row(7).on = 2; var seen = [pair(3, 7), pair(7, 3)]; row(7).today = {}; seen.push(pair(3, 7)); process.stdout.write(JSON.stringify(seen));")
    assert "Today is marked for 7, below the line." in _plain(one[0]) and "Today is marked for 7, above the line." in _plain(one[1]), "of the one that has one"
    assert "They ran on different cases" in _plain(one[2]) and "Today is marked" not in one[2]


def test_what_is_said_of_the_cases_of_two_is_never_more_than_is_known():
    """A full look, and a row on all of them, is all cases; a number of cases that is not there, or a list that does not name
    them, leaves it open: no word of sameness, nothing joined, a today for each."""
    doc = document()

    def ran(n, names, on, **more):
        doc["rows"][n - 1].update(measures={"cost": 95.0, "time": 4.0 + n}, on=on, today={"cost": 101.0, "time": 6.0 + n}, change_pct=2.0,
                                  cases={"of": 4, "lower": len(names), "higher": 0, "same": 0, "failed": 0, "by_case": [{"case": c, "outcome": "lower" if c in names else None} for c in "abcd"]}, **more)

    ran(1, "abcd", 4)
    ran(5, "abcd", 4)  # left out after all of them
    ran(3, "ab", None)
    ran(7, "ab", None, state="quick")
    ran(2, "", 2, state="quick")
    ran(8, "ab", 2, state="quick")
    ran(12, "abc", 2, state="quick")
    out = _pair(doc, "process.stdout.write(JSON.stringify([pair(1, 5), pair(3, 7), pair(2, 8), pair(8, 12), pair(1, 3), pair(1, 8), pair(8, 1)]));")
    rows = [_pair_rows(x)["Time (s)"] for x in out]
    assert "on the cases they learned from" in _plain(out[0]) and 'class="pr-way"' in rows[0] and "is-few" not in out[0] and "different cases" not in out[0]
    each = "Today is marked for each, above the line for"
    for x, row in zip(out[1:5], rows[1:5]):
        assert "different cases" not in x and "the same" not in _plain(x).replace("settings are the same", "").replace("setting is the same", "") and each in _plain(x)
        assert 'class="pr-way"' not in row and {"pr-today is-a", "pr-today is-b"} <= set(_at(row))
    assert 'class="is-few"' in out[1] and 'class="is-few"' in out[4] and 'class="is-good"' in out[4]
    assert "They ran on different cases (1: 4 cases, 8: 2 cases)." in _plain(out[5]) and "They ran on different cases (8: 2 cases, 1: 4 cases)." in _plain(out[6])


def test_today_is_of_the_first_that_says_it():
    doc = document()
    cases = {"of": 4, "lower": 2, "higher": 0, "same": 0, "failed": 0, "by_case": [{"case": c, "outcome": "lower" if c in "ab" else None} for c in "abcd"]}
    for n, today in ((3, {"cost": 101.0}), (7, {"cost": 101.0, "time": 6.0})):
        doc["rows"][n - 1].update(state="quick", measures={"cost": 96.0, "time": 5.0}, on=2, today=today, cases=cases)
    out = _pair(doc, "process.stdout.write(JSON.stringify(pair(3, 7)));")
    assert _vals(_pair_rows(out)["Time (s)"]) == "5 · 5 · 6" and "on the same 2 cases" in _plain(out)


def test_one_that_is_only_in_the_tries_yet_is_not_said_to_have_kept_nothing():
    """A row the document does not have yet: its figure from the tries, nothing of its values, and nothing that throws."""
    out = _pair(document(), """
      S.st.tries = {parameters: [], combinations: [{id: "new", n: 40, round: 3, full: true, change_pct: 2, cases: {}}]};
      var seen = []; S.pairDrawer("new", id(9)); seen.push(all()); S.pairDrawer("new", id(1)); seen.push(all()); S.pairDrawer("new", id(11)); seen.push(all());
      row(6).settings = {}; seen.push(pair(6, 11));
      S.st.combos = null; S.pairDrawer("new", "new2"); S.st.tries.combinations.push({id: "new2", n: 41, round: 3, full: true, change_pct: 1, cases: {}}); S.pairDrawer("new", "new2"); seen.push(all());
      process.stdout.write(JSON.stringify(seen));""")
    assert "kept no values of 40" not in "".join(map(_plain, out)) and "40 and 9" in _plain(out[0]) and _vals(_pair_rows(out[0])["Cost (km)"]) == "9: 90 · today 100"
    assert _vals(_pair_rows(out[1])["Cost"]) == "2.0 · 2.0 % lower"
    assert "The run kept no values of 11." in _plain(out[2]) and "The values of 6 are not written yet. The run kept no values of 11." in _plain(out[3])
    assert "kept no values" not in _plain(out[4]) and "The run has no combinations" in _plain(out[4])


def test_an_option_is_written_as_every_value_and_shows_that_it_is_todays():
    doc = document()
    doc["settings"][1]["choices"] = [0.1 + 0.2, "fast", 1200000]
    doc["rows"][0]["settings"].update(mode=0.1 + 0.2)
    doc["rows"][0]["differs"] = ["size", "mode"]
    out = _pair(doc, "process.stdout.write(JSON.stringify([pair(1, 2), swap()]));")
    assert re.findall(r'<span class="(opt-[a-z -]+)">([^<]*)', _pair_rows(out[0])["Mode"]) == [("opt-a", "0.3"), ("opt-b is-today", "fast"), ("opt-other", "1,200,000")]
    assert re.findall(r'<span class="(opt-[a-z -]+)">([^<]*)', _pair_rows(out[1])["Mode"]) == [("opt-a", "0.3"), ("opt-today is-today", "fast"), ("opt-other", "1,200,000")]
    assert re.search(r"\.pair-row \.is-today::before \{[^}]*width: 2px", CSS), "today's line, as everywhere in it"


def test_a_diff_that_comes_leaves_the_other_one_alone():
    out = _pair(code_document(), """
      S.st.doc.study.vary = {code: {}};
      pair(1, 2); ["a", "b"].forEach(function (k) { opened.acts.note(button("pair-diff-" + k)); });
      writes = []; answers[0].yes({diff: "+one"});
      settle().then(function () { var first = writes.splice(0); answers[1].yes({diff: "+two"}); return settle().then(function () { process.stdout.write(JSON.stringify([first, writes])); }); });""")
    assert out == [["pair-settings"], ["pair-code-b"]]


def test_another_kind_of_case_never_stands_in_an_open_side_by_side():
    """`status.group` moves under it (`st.group` stays ""): the same ids of another kind, ids that kind does not have, another
    starting point. Nothing of it is drawn, and it goes."""
    out = _drawer(document(), KINDS, PAIR, """
      S.sayTable = function () {}; var seen = [];
      function moves(change) {
        kind("a"); S.st.combos = DOC; pair(1, 2); var was = all(); toasts = []; writes = [];
        S.st.combos = JSON.parse(JSON.stringify(DOC)); change(S.st.combos); kind("b");
        swap(); opened.acts.note(button("pair-cases")); var still = all() === was && !writes.length;
        S.refreshDrawer(); seen.push([still, writes.length, !opened, toasts.slice()]);
      }
      moves(function (d) { d.rows[0].change_pct = 50; d.start.measures.cost = 7; });
      moves(function (d) { d.rows = d.rows.slice(4); });
      moves(function (d) { d.start = {id: null, n: null, measures: {}, settings: {}}; });
      process.stdout.write(JSON.stringify(seen));""")
    assert out == [[True, 0, True, ["The page now shows the kind of case b"]]] * 3


def test_compare_with_another_replaces_what_is_picked_only_when_it_opens():
    out = _pair(document(), """
      S.drawView = function () {}; S.sayTable = function () {}; S.st.picks = [id(7), id(8)];
      els["compare-number"] = button("", "12"); els["compare-number"].value = "12"; els["drawer-title"] = button();
      show(1); opened.acts.compare(); S.st.combos = Object.assign({}, DOC, {rows: DOC.rows.slice(1)}); opened.acts["compare-go"]();
      var gone = [S.st.picks.slice(), opened.title, all()];
      S.st.combos = DOC; S.pairDrawer = function () { return false; }; opened.acts["compare-go"]();
      process.stdout.write(JSON.stringify([gone, S.st.picks, opened.title]));""")
    assert out[0][:2] == [["g000-c0007", "g000-c0008"], "Combination 1 · round 1"] and "It is no longer in this run." in out[0][2] and "compare-go" not in out[0][2]
    assert out[1] == ["g000-c0007", "g000-c0008"] and out[2] == "Combination 1 · round 1"


def test_one_that_is_opened_from_the_side_by_side_gives_the_focus_back_to_the_table():
    out = _pair(document(), """
      var log = [], there = {};
      pair(1, 2); opened.acts.row(button(id(2))); var one = opened;
      EK.$ = function (sel) { return Object.keys(there).indexOf(sel) < 0 ? null : {focus: function () { log.push(sel); }}; };
      function back() { one.back(); }
      there['#combo-rows a[data-arg="' + id(2) + '"]'] = 1; back(); there = {'main [data-act="compare-two"]': 1}; back(); there = {".tab.is-on": 1}; back();
      els["combo-rows"] = {focus: function () { log.push("cards"); }}; back();
      process.stdout.write(JSON.stringify(log));""")
    assert out == ['#combo-rows a[data-arg="g000-c0002"]', 'main [data-act="compare-two"]', ".tab.is-on", "cards"]


def test_with_today_the_second_is_the_starting_point_and_back():
    doc = document()
    doc["rows"][0]["measures"]["time"] = 11.0
    doc["rows"][0]["cases"] = CASES
    out = _pair(doc, """
      S.st.picks = [id(1), id(2)];
      pair(1, 2); swap(); var seen = [swap(), swap(), swap()];
      pair(1, 11); seen.push(swap()); pair(11, 1); seen.push(swap()); pair(8, 1); row(8).differs = []; seen.push(swap());
      DOC.start.id = null; seen.push(pair(1, 2), S.st.picks);
      process.stdout.write(JSON.stringify(seen));""")
    assert re.search(r'data-act="pair-today"[^>]*>Compare with today instead<', out[0]) and "pr-b" in out[0] and re.search(r'data-act="pair-today"[^>]*>Compare with 2 instead<', out[1])
    assert "1 and today 1 differs from today in 1 of the 3 settings. Compare with 2 instead" in _plain(out[1])
    rows = _pair_rows(out[1])
    assert _vals(rows["Cost"]) == "2.0 % lower" and _vals(rows["Time (s)"]) == "11 · 12" and _vals(rows["Size"]) == "10 · 40" and "Mode" not in rows
    assert "pr-b" not in out[1] and "2 settings are as today." in _plain(out[1]) and _said(rows["Size"]) == "1 10; today 40"
    assert out[2] == out[0], "and back"
    assert "1 and today" in _plain(out[3]) and "11 and today The run kept no values of 11." in _plain(out[4])
    assert "8 and today Its 3 settings are today’s." in _plain(out[5])
    assert "pair-today" not in out[6], "before the starting point has run"
    assert out[7] == ["g000-c0001", "g000-c0002"], "what is picked stays"


def test_a_failed_one_says_why_in_the_documents_words_and_has_no_values_made_up():
    doc = document()
    doc["rows"][3].update(why="Runs on <2> cases did not come back.", cases=CASES)
    doc["rows"][2]["why"] = "Stopped after a quick look."
    out = _pair(doc, """
      var seen = [pair(1, 4), pair(4, 10), pair(6, 4)]; pair(4, 1); seen.push(swap());
      process.stdout.write(JSON.stringify(seen));""")
    assert "4: Runs on &lt;2&gt; cases did not come back." in re.sub(r"<[^>]*>", "", out[0]) and ">Failed<" in out[0]
    assert _vals(_pair_rows(out[0])["Cost"]) == "1: 2.0 % lower" and "Neither has a result." in _plain(out[1]) and "Neither has a result." in _plain(out[2])
    assert "4 has no result." in _plain(out[3])


def test_the_same_settings_and_the_cases_of_both_open_in_place_and_stay_open():
    doc = document()
    doc["rows"][0]["cases"] = CASES
    doc["rows"][1]["cases"] = {**CASES, "lower": 1}
    doc["rows"][0]["settings"]["size"] = doc["rows"][1]["settings"]["size"] = 80
    out = _pair(doc, """
      var seen = [pair(1, 2)];
      ["pair-same", "pair-cases"].forEach(function (f) { var b = button(f); els["fold-" + f] = {hidden: true}; opened.acts.note(b); seen.push([b.attrs["aria-expanded"], els["fold-" + f].hidden]); });
      writes = []; S.refreshDrawer(); seen.push(writes.slice());
      row(2).cases = Object.assign({}, row(2).cases, {lower: 4}); S.refreshDrawer(); seen.push(writes.slice(), all());
      row(2).cases = {of: 6, lower: 0, higher: 0, same: 0, failed: 0, by_case: []}; seen.push(pair(1, 2), swap());
      row(1).cases = null; seen.push(pair(1, 2));
      process.stdout.write(JSON.stringify(seen));""")
    first = _plain(out[0])
    assert "2 settings are the same in both." in first and ">Show them</button>" in out[0] and ">Case by case, both</button>" in out[0]
    body = out[0][out[0].index('id="fold-pair-same"'):out[0].index('id="fold-pair-cases"')]
    assert "Size" in _plain(body) and "80 today 40" in _plain(body) and "Mode fast" in _plain(body) and "today fast" not in _plain(body)
    both = out[0][out[0].index('id="fold-pair-cases"'):]
    assert both.count('class="case-cells"') == 2 and [c for _, c in re.findall(r'<i class="is-([a-z]+)" title="([^"]*)"', both)][:6] == ["a: lower", "b: higher", "c&lt;i&gt;: did not finish", "d: not run", "e: the same", "f: lower"]
    assert "2 lower" in _plain(both) and "1 lower" in _plain(both)
    assert out[1] == out[2] == ["true", False] and out[3] == [] and out[4] == ["pair-more"] and out[5].count('aria-expanded="true"') == 2
    assert out[6].count('class="case-cells"') == 1 and "2 did not run on any" in _plain(out[6]), "one that ran on none"
    assert ">Case by case</button>" in out[7] and out[7].count('class="case-cells"') == 1
    assert "Case by case" not in out[8]


def test_two_changes_to_the_code_are_side_by_side_by_their_lines_and_each_shows_its_diff():
    doc = code_document()
    doc["rows"][1]["diff_stat"] = {"added": 0, "removed": 0, "files": 0}
    doc["rows"][4]["diff_stat"] = None
    doc["rows"][5].update(diff_stat=None)
    out = _pair(doc, """
      S.st.doc.study.vary = {code: {}};
      var seen = [pair(1, 3), asked.length], fold = button("pair-diff-a"), again = button("pair-diff-a");
      els["fold-pair-diff-a"] = {hidden: true}; opened.acts.note(fold); seen.push(asked.slice(), all());
      answers.pop().yes({diff: "--- a/x.py\\n+++ b/x.py\\n@@ -1 +1 @@\\n-old <b>\\n+new\\n"});
      settle().then(function () {
        seen.push(all()); opened.acts.note(again); opened.acts.note(again); seen.push(asked.length);
        els["fold-pair-diff-b"] = {hidden: true}; opened.acts.note(button("pair-diff-b")); answers.pop().no(new Error("no")); return settle();
      }).then(function () {
        seen.push(all(), toasts.slice()); opened.acts.again(button("g000-c0003")); seen.push(asked.length);
        seen.push(swap(), pair(5, 6), pair(2, 1));
        process.stdout.write(JSON.stringify(seen));
      });""")
    assert "What they changed" in out[0] and "+1 −1 lines in 1 file" in _plain(out[0]) and "+3 −1 lines in 1 file" in _plain(out[0]) and out[0].count("Show the change") == 2
    assert "settings" not in _plain(out[0]).lower() and out[1] == 0, "a change is read when it is asked for"
    assert out[2] == ["/api/studies/t/tries/g000-c0001?run=r1"] and "Reading it…" in out[3]
    assert '<span class="diff-del">-old &lt;b&gt;</span><span class="diff-add">+new</span>' in out[4] and out[5] == 1, "read once"
    assert "It could not be read." in _plain(out[6]) and out[7] == [] and out[8] == 3
    assert "Today’s code" in out[9] and out[9].count("Show the change") == 1
    assert "The run kept no change of it." in out[10] and "Its change is not written yet." in out[10]
    assert "No change: today’s code" in out[11] and out[11].count("Show the change") == 1


def test_a_poll_and_the_verdict_change_the_parts_of_the_side_by_side_that_are_others_and_nothing_else():
    """What is not other is not drawn; the figures, the state and the verdict's pill come; with today stays with today; one that
    left the run is said and stays; another kind of case and a closed drawer draw nothing."""
    doc = document()
    doc["live"] = True
    out = _pair(doc, """
      S.st.status.phase = "search"; var seen = {};
      pair(6, 2); seen.first = all(); writes = []; S.refreshDrawer(); seen.same = writes.slice();
      Object.assign(row(6), {state: "full", change_pct: 1.5, measures: {cost: 98.5}}); S.refreshDrawer(); seen.full = [writes.slice(), all()];
      swap(); writes = []; S.refreshDrawer(); seen.today = [writes.slice(), /6 <.span>and today<.h3>/.test(all())]; swap(); writes = [];
      DOC.live = false; S.st.status.phase = "done"; row(2).checked = "use"; S.st.results = {final: {decision: "use"}, downloads: []}; S.refreshDrawer();
      seen.verdict = [writes.slice(), all(), opened.title];
      S.st.owed = true; S.refreshDrawer(); seen.owed = /Final check/.test(all()); S.st.owed = false; S.refreshDrawer();
      DOC.rows = DOC.rows.filter(function (r) { return r.n !== 6; }); S.refreshDrawer(); seen.gone = all();
      S.st.combos = null; writes = []; S.refreshDrawer(); seen.none = all();
      S.st.group = "b"; writes = []; S.refreshDrawer(); seen.group = writes.length; S.st.group = "";
      EK.closeDrawer(); S.refreshDrawer(); seen.closed = [writes.length, S.st.drawer, asked.length];
      process.stdout.write(JSON.stringify(seen));""")
    assert "Best so far" in out["first"] and "Running" in _plain(out["first"]) and out["same"] == []
    assert set(out["full"][0]) == {"pair-head", "pair-measures"} and _vals(_pair_rows(out["full"][1])["Cost"]) == "1.5 · 9.5 % lower"
    assert out["today"] == [[], True]
    assert out["verdict"][0] == ["pair-head", "pair-measures", "pair-settings"], "its word, and the accent of its markers"
    assert "Final check: use it" in out["verdict"][1] and "Best so far" not in out["verdict"][1] and out["verdict"][2] == "Side by side" and out["owed"] is False
    assert "6 is no longer in this run. This is what it last said." in _plain(out["gone"]) and "1.5 · 9.5 % lower" in _plain(out["gone"])
    assert "pair-row" in out["none"], "what was there stays"
    assert out["group"] == 0 and out["closed"] == [0, None, 0]


def test_only_what_the_final_check_decided_carries_the_accent():
    doc = document()
    out = _pair(doc, """
      var seen = [];
      ["keep", "worse", "single", "use"].forEach(function (d) { row(2).checked = d; seen.push(pair(2, 1), pair(1, 2)); });
      process.stdout.write(JSON.stringify(seen));""")
    assert [("is-use" in x) for x in out] == [False] * 6 + [True, True], "keep has no accent"
    assert [x.count("Final check:") for x in out] == [1] * 8 and "Full look" in out[0]
    assert "use it" not in "".join(out[:6]) and "better" not in "".join(out).lower()


def test_compare_with_another_opens_the_two_at_once_and_closing_goes_back_to_the_table():
    out = _pair(document(), """
      var drew = 0, views = [], said = {textContent: ""}; S.drawView = function () { drew += 1; }; S.showView = function (v) { views.push(v); };
      S.st.view = "combinations"; S.st.table.chip = "full"; S.st.table.page = 3; S.st.picks = [id(7), id(8)];
      els["table-said"] = said; els["compare-number"] = button(); els["compare-ask"] = button();
      show(1); opened.acts.compare(); els["compare-number"].value = "12"; opened.acts["compare-go"](button());
      var two = [opened.title, /1 and 12/.test(all().replace(/<[^>]*>/g, "")), S.st.picks.slice(), drew, said.textContent, numbers[numbers.length - 1]];
      opened.acts.row(button(id(12))); var one = opened.title;
      pair(1, 12); var kept = JSON.stringify([S.st.table, S.st.picks]);
      EK.closeDrawer();
      process.stdout.write(JSON.stringify([two, one, opened, kept === JSON.stringify([S.st.table, S.st.picks]), S.st.drawer, views]));""")
    assert out[0] == ["Side by side", True, ["g000-c0001", "g000-c0012"], 1, "1 and 12 are selected", None]
    assert out[1] == "Combination 12 · round 3" and out[2] is None and out[3] is True and out[4] is None and out[5] == [], "the tab stays what it was"


def test_side_by_side_of_what_is_not_there_is_not_opened():
    out = _pair(document(), """
      function tries(a, b) { opened = null; S.pairDrawer(a, b); return !!opened; }
      var seen = [tries(id(1), "gone"), tries(id(1), id(1)), tries(id(1), "g000-c0000"), tries(id(1), id(2))];
      S.st.group = "b"; S.st.groupLanded = "a"; seen.push(tries(id(1), id(2)));
      S.st.group = ""; S.st.groupLanded = null; S.st.combos = null; S.st.rowsOwed = true;
      S.st.tries = {parameters: [], combinations: [{id: "c2", n: 2, round: 1, full: true, change_pct: 2, cases: {}}, {id: "c3", n: 3, round: 1, full: true, change_pct: 1, cases: {}}]};
      seen.push(tries("c2", "c3"), all());
      process.stdout.write(JSON.stringify(seen));""")
    assert out[:6] == [False, False, False, True, False, True]
    assert "The combinations could not be read. Asking again." in out[6] and "2 and 3" in _plain(out[6])


def test_the_side_by_sides_names_of_any_length_and_kind_are_escaped():
    doc = document()
    bad = '<b>"x" & ' + "a/very/long/path/" * 12
    doc["rows"][0].update(why=bad, state="quick", on=1, today={}, texts={"size": bad}, cases={"of": 1, "lower": 1, "higher": 0, "same": 0, "failed": 0, "by_case": [{"case": bad, "outcome": "lower"}]})
    doc["settings"][0]["label"] = doc["measures"][1]["label"] = doc["measures"][1]["unit"] = bad
    doc["settings"][1].update(label=bad, choices=[bad, "fast"])
    doc["rows"][1]["settings"]["mode"] = bad
    out = _pair(doc, "process.stdout.write(JSON.stringify(pair(1, 2)));")
    assert "<b>&quot;" not in out and '<b>"x"' not in out and out.count("&lt;b&gt;&quot;x&quot; &amp; a/very") >= 6


def test_twenty_settings_side_by_side_count_those_that_differ():
    doc = _big(4, 20)
    for i, s in enumerate(doc["settings"]):
        doc["rows"][0]["settings"][s["name"]] = 1
        doc["rows"][1]["settings"][s["name"]] = 2 if i in (3, 9, 19) else 1
    out = _tab(doc, DRAWER, PAIR, "S.pairDrawer(DOC.rows[0].id, DOC.rows[1].id); process.stdout.write(JSON.stringify(all()));")
    assert "They differ in 3 of the 20 settings." in _plain(out) and "17 settings are the same in both." in _plain(out)
    names = [s["label"] for i, s in enumerate(doc["settings"]) if i in (3, 9, 19)]
    assert [n for n in _pair_rows(out) if n in {s["label"] for s in doc["settings"]}] == names, "in the study's order"


def test_a_drawer_whose_opener_is_gone_gives_the_focus_where_it_was_told():
    out = _study((STATIC / "js" / "drawer.js").read_text(encoding="utf-8").replace("  var open = null;", "  var open = null; EK.companion = null;", 1), """
      var log = [], let_ = 0, drawer = {setAttribute: function () {}, addEventListener: function () {}, querySelector: function () {}, contains: function () { return false; }, hidden: true};
      document.getElementById = function (id) { return id === "drawer" ? drawer : null; };
      document.body = {classList: {add: function () {}, remove: function () {}, toggle: function () {}}};
      document.contains = function (x) { return x.here; };
      function opener(name, here) { return {here: here, focus: function () { log.push(name); }}; }
      var back = function () { log.push("back"); };
      document.activeElement = opener("button", true); EK.openDrawer({title: "a", body: "", back: back}); EK.closeDrawer();
      document.activeElement = opener("gone", false); EK.openDrawer({title: "a", body: "", back: back}); EK.closeDrawer();
      document.activeElement = opener("gone", false); EK.openDrawer({title: "a", body: ""}); EK.closeDrawer();
      document.activeElement = opener("gone", false); EK.openDrawer({title: "a", body: "", back: back}); EK.closeDrawer({quiet: true});
      EK.alone = function (x) { if (x === null) let_ += 1; }; EK.openDrawer({title: "a", body: ""});
      process.stdout.write(JSON.stringify(log.concat(let_)));""")
    assert out == ["button", "back", 1], "and a drawer over a sheet can be reached"


def test_the_side_by_sides_sizes_are_the_artboards_and_on_a_phone_its_targets_are_44_px():
    def rule(selector: str, css: str = CSS) -> str:
        return css[css.index(selector + " {"):].split("}")[0]

    assert "width: 18px" in rule(".pr-a") and "border: 2.5px solid" in rule(".pr-a") and "width: 16px" in rule(".pr-b") and "border: 3px solid" in rule(".pr-b")
    assert "width: 2px" in rule(".pr-today") and "var(--accent)" in rule(".pr-a.is-use") and "var(--ink-1)" in rule(".pr-a")
    phone = CSS[CSS.index("/* side by side, on a phone */"):]
    assert "min-height: 44px" in phone[:700]
    assert "var(--accent)" in rule(".tray .btn-primary")


# ---------------------------------------------------------------------------------------------- a sheet over the page

INERT = """
  function Node(name, kids, attrs) { this.name = name; this.children = kids || []; this.attrs = attrs || {}; this.children.forEach(function (k) { k.parentElement = this; }, this); }
  Node.prototype.hasAttribute = function (k) { return k in this.attrs; };
  Node.prototype.setAttribute = function (k, v) { this.attrs[k] = v; };
  Node.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
  Node.prototype.matches = function () { return "role" in this.attrs || "aria-live" in this.attrs; };
  var sheet = new Node("sheet"), tools = new Node("tools", [new Node("chips"), sheet]), said = new Node("said", [], {role: "status"}), shut = new Node("shut", [], {inert: ""});
  var main = new Node("main", [said, new Node("head"), tools, shut]), body = new Node("body", [new Node("bar"), main, new Node("toasts", [], {"aria-live": "polite"})]);
  document.body = body;
  function inert(node) { return (node.attrs.inert != null ? [node.name] : []).concat([].concat.apply([], node.children.map(inert))); }
"""


def test_while_a_sheet_is_open_the_rest_of_the_page_is_inert_and_what_is_spoken_is_not():
    out = _study(INERT, """
      var seen = [];
      EK.alone(sheet); seen.push(inert(body)); EK.alone(sheet); EK.alone(null); seen.push(inert(body)); EK.alone(null); seen.push(inert(body));
      process.stdout.write(JSON.stringify(seen));""")
    assert out == [["bar", "head", "chips", "shut"], ["shut"], ["shut"]]
    app = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
    assert "EK.alone(null);" in _page_function(app, "route"), "nor is a page that is left"


def test_a_sheet_opens_alone_and_every_way_it_closes_lets_the_page_go():
    out = _cards(document(), DOM, """
      there = true; var log = [];
      EK.alone = function (x) { log.push(x ? x.id : null); };
      S.drawView = function () {}; S.keepAddress = function () {};
      var acts = S.combinationActs(), panel = el("panel"), body = el("combo-rows");
      body.children = []; body.insertBefore = function () {}; body.getBoundingClientRect = function () { return {top: 0}; };
      function pop(which) { acts.pop({getAttribute: function () { return which; }}); return log.splice(0); }
      var seen = [pop("sort")]; acts["pop-out"]({}); seen.push(log.splice(0)); pop("filter"); acts["pop-close"]({}); seen.push(log.splice(0));
      there = false; S.drawCombinations(panel); there = true; log = [];
      pop("sort"); phone(false); S.drawCombinations(panel); seen.push(log.splice(0)); S.st.table.pop = null;
      seen.push(pop("filter"));
      process.stdout.write(JSON.stringify(seen));""")
    assert out[0][-1] == "combo-pop" and out[1][0] is None and "combo-pop" not in out[1] and out[2][0] is None and "combo-pop" not in out[2]
    assert out[3] and set(out[3]) == {None}, "the sheet went with the phone"
    assert set(out[4]) <= {None}, "a popover is not alone"


def test_past_760_px_with_the_sort_sheet_open_the_focus_keeps_its_place_or_has_the_list():
    out = _cards(document(), DOM, """
      there = true; var log = [], found = false;
      var panel = el("panel"), body = el("combo-rows");
      body.children = []; body.insertBefore = function () {}; body.getBoundingClientRect = function () { return {top: 0}; };
      El.prototype.focus = function () { log.push(this.id); };
      S.placeOf = function () { return function () { return found; }; };
      there = false; S.drawCombinations(panel); there = true;
      function turn(narrow, inside) { phone(!narrow); S.drawCombinations(panel); log = []; panel.contains = function (x) { return x === had; }; var had = {}; document.activeElement = inside ? had : {};
        S.st.table.pop = "sort"; phone(narrow); panel.contains = function (x) { var was = x === had; return was && !gone; }; var gone = false;
        Object.defineProperty(panel, "innerHTML", {configurable: true, get: function () { return ""; }, set: function () { gone = true; }});
        S.drawCombinations(panel); delete panel.innerHTML; return log.slice(); }
      var lost = turn(false, true); found = true; var kept = turn(false, true); found = false; var outside = turn(false, false);
      process.stdout.write(JSON.stringify([lost, kept, outside]));""")
    assert out == [["combo-scroll"], [], []]


def test_the_cards_are_held_under_the_apps_bar_as_high_as_it_is():
    out = _study(HOLD, """
      function move(bar) { document.getElementById = function (id) { return id === "combo-rows" ? body : id === "bar" ? {getBoundingClientRect: function () { return {top: 0, bottom: bar}; }} : null; };
        T0 = -500; Y = {}; scrolled = []; at([["a", -140], ["b", 70]]); S.holdCards(function () { Y = {}; at([["a", -140], ["b", 90]]); }); return scrolled.slice(); }
      process.stdout.write(JSON.stringify([move(56), move(64)]));""")
    assert out == [[], [20]], "a card whose last 4 px are under the bar is not one that is read"


def test_the_file_and_the_links_are_of_the_kind_of_case_that_is_shown():
    """A run per kind of case opened without `&group=`: every kind has a combination of each number, and the page may have
    moved on by the time a link is pressed. The address names the kind only where it was picked, or names a combination."""
    out = _tab(document(), """
      S.st.status.group = {name: "b"};
      var seen = {csv: /download[/]combinations[^"]*/.exec(tab())[0], row: /<a class="link" href="([^"]*)"/.exec(tab())[1], link: S.linkTo({view: "combinations", state: "full"}), q: S.runQ(), report: S.reportHref(), address: S.address()};
      S.st.table.open = 4; seen.open = S.address();
      // Another kind was pressed and is on its way: what is there is still of the one that is shown.
      S.st.group = "a"; S.st.table.open = null; seen.press = [S.linkTo({view: "run"}), S.address(), /download[/]combinations[^"]*/.exec(tab())[0]];
      S.st.group = ""; S.st.status.group = null; seen.none = [S.linkTo({n: 4}), /download[/]combinations[^"]*/.exec(tab())[0]];
      process.stdout.write(JSON.stringify(seen));""")
    assert out["csv"].startswith("download/combinations?run=r1&amp;group=b") and out["row"].endswith("n=2&amp;group=b") and out["link"].endswith("&state=full&group=b")
    assert out["q"] == "?run=r1" and "group=b" in out["report"], "the polls follow the run"
    assert out["address"] == "#/study/t?run=r1&view=combinations" and out["open"] == "#/study/t?run=r1&view=combinations&n=4&group=b"
    assert out["press"][0].endswith("&group=b") and out["press"][1].endswith("&group=a") and "group=b" in out["press"][2]
    assert "group" not in "".join(out["none"])


def test_best_so_far_is_of_a_run_that_goes():
    """`live` of the document may be of the poll before the run's end was read: the row says what the drawer does."""
    doc = {**document(), "live": True}
    out = _tab(doc, "var live = tab(); S.st.status.phase = 'done'; var over = tab(); phone(true); process.stdout.write(JSON.stringify([live, over, tab()]));")
    assert "Best so far" in out[0] and "Best so far" not in out[1] and "Best so far" not in out[2]


def test_a_drawer_over_an_open_sheet_closes_it():
    """On a phone; a popover of a desktop stands beside the drawer, and stays."""
    out = _cards(document(), DOM, (STATIC / "js" / "drawer.js").read_text(encoding="utf-8").replace("  var open = null;", "  var open = null; EK.companion = null;", 1), """
      there = true;
      var find = document.getElementById; document.getElementById = function (id) { return id === "drawer" ? el("the drawer") : find(id); };
      EK.drawer = function () { return ""; }; EK.mount = function () {}; document.body = {classList: {add: function () {}, toggle: function () {}}};
      function pop() { S.combinationActs().pop({getAttribute: function () { return "filter"; }}); el("filter-value").value = "12"; }
      pop(); EK.openDrawer({title: "x"});
      var seen = [S.st.table.pop, el("combo-pop").innerHTML, S.st.table.draft.value];
      phone(false); pop(); EK.openDrawer({title: "x"}); seen.push(S.st.table.pop);
      S.st = null; phone(true); EK.openDrawer({title: "x"}); seen.push("no study");
      process.stdout.write(JSON.stringify(seen));""")
    assert out == [None, "", "12", "filter", "no study"]


def test_full_looks_first_is_said_only_of_rows_of_more_than_one_state():
    """Among the rows that the filter leaves, at both places and in what is spoken; with no full look among them there is none to be first."""
    out = _run("""function words(test) { return T.sortWords(DOC, null, {rows: DOC.rows.filter(test)}); }
      console.log(JSON.stringify([words(function () { return true; }), words(function (r) { return r.state === "full"; }), words(function (r) { return r.state === "quick"; }),
        words(function (r) { return r.state === "quick" || r.state === "failed"; }), words(function (r) { return r.state === "full" || r.state === "out"; }), words(function () { return false; })]));""", data=document())
    assert out == ["cost, best first, full looks first", "cost, best first", "cost, best first", "cost, best first", "cost, best first, full looks first", "cost, best first"]
    page = _tab(document(), """
      S.st.table.filters = [{column: "m:cost", op: "above", value: 9}]; var two = tab();
      phone(true); var sheet = tab(); phone(false);
      S.st.table.filters = []; S.st.table.chip = "quick"; var one = tab();
      process.stdout.write(JSON.stringify([two, one, sheet]));""")
    assert "1 to 2 of 2 · sorted by cost" in _plain(page[0]) and "1 of 1 · sorted by cost" in _plain(page[1])
    assert "full looks first" not in "".join(page) and 'aria-label="Sort: cost, best first"' in page[2]


def test_beside_the_chip_all_an_i_says_what_is_counted():
    """*180* of the table beside *159 combinations tried* of the strip: each count is the document's, and nothing is worked out."""
    out = _tab(document(), DOM, """
      S.st.openNotes = {};
      function said() { var m = tab(); return [/<span data-slot="combo-all">(.*?)<[/]span><[/]button>/.test(m), (/<div data-slot="combo-all-note">(.*?)<[/]div>/.exec(m) || [])[1]]; }
      var shut = said();
      S.st.openNotes["combo-all"] = true; var bare = said()[1];
      S.st.status.ran = {combinations: 1159, line: "x"}; DOC.counts.out = 22; var both = said()[1], chips = /<div class="seg-chips".*?<[/]div>/.exec(tab().replace(/\\n/g, " "))[0];
      S.st.doc.study.vary = {code: {}}; var code = said()[1]; S.st.doc.study.vary = {settings: {a: "tune"}};
      DOC.counts.out = 0; S.st.status.ran = null; S.st.status.phase = "search"; var live = said()[1];
      S.st.status.phase = "done"; S.st.openNotes = {};
      // A press draws its two places and nothing else of the controls.
      var panel = el("panel"); el("combo-rows").children = []; el("combo-rows").insertBefore = function () {};
      S.drawCombinations(panel); there = true; S.drawCombinations(panel); writes = [];
      S.st.openNotes["combo-all"] = true; S.drawCombinations(panel);
      process.stdout.write(JSON.stringify({shut: shut, bare: bare, both: both, chips: chips, code: code, live: live, writes: writes}));""")
    assert out["shut"] == [True, ""]
    assert _plain(out["bare"]) == "Every combination the search drew, the one left out among them."
    assert _plain(out["both"]) == "Every combination the search drew, the 22 left out among them. 1,159 tried counts the ones that were run, today’s settings among them."
    assert _plain(out["code"]).endswith("the ones that were run, today’s code among them.") and _plain(out["live"]) == "Every combination the search drew so far."
    assert re.search(r'data-arg="all".*?</button><span data-slot="combo-all"><button type="button" class="note-btn" aria-label="What All counts" aria-expanded="true" aria-controls="note-combo-all" '
                     r'data-act="note" data-arg="combo-all">', out["chips"]), out["chips"]
    assert "info-note" not in out["chips"] and 'id="note-combo-all"' in out["both"], "the chips are in a box of their own, the words under it"
    assert set(out["writes"]) == {'[data-slot="combo-all"]', '[data-slot="combo-all-note"]'}
    assert re.search(r"\n\.seg-chips \.note-btn \{[^}]*margin: 0", CSS) and ".is-cards .seg-chips .note-btn { width: 44px; height: 44px; }" in CSS


def test_see_them_leaves_the_full_looks_from_the_floor_of_the_near_ones():
    """*See them*: the chip Full look and the goal at least `near.floor_pct`, the key itself. A row on the edge is among them,
    whatever its last bit: the count has it too."""
    doc = document()
    doc["rows"][0]["change_pct"] = 9.5 - 1.1 - 1e-13
    out = _tab(doc, """
      function press(attrs) { S.combinationActs().combinations({getAttribute: function (k) { return k in attrs ? attrs[k] : null; }}); return [S.st.table.chip, S.st.table.filters.slice(), S.table.rows(DOC, S.st.table).map(function (r) { return r.n; })]; }
      S.showView = function () {};
      var floor = 9.5 - 1.1, seen = [press({"data-arg": "full", "data-floor": String(floor)})];
      seen.push(S.st.table.filters[0].value === floor, S.table.filterWords(S.table.columns(DOC).filter(function (c) { return c.goal; })[0], {column: "m:cost", op: "above", value: 2.5}));
      seen.push(press({"data-arg": "failed"}));
      S.st.combos = null; seen.push(press({"data-arg": "full", "data-floor": "1"}));
      process.stdout.write(JSON.stringify(seen));""")
    assert out[0][:2] == ["full", [{"column": "m:cost", "op": "above", "value": 8.4}]] and out[0][2] == [2, 8, 1]
    assert out[1:3] == [True, "Cost at least 2.5 % lower"]
    assert out[3][:2] == ["failed", []] and out[4][1] == [], "no goal to filter on"


def test_after_a_column_is_picked_the_focus_is_in_its_value_or_its_condition():
    """What is typed next lands there, not in the search box the popover opened on; an arrow key in the list stays in the list."""
    out = _tab(document(), DOM, """
      there = true;
      var log = [], acts = S.combinationActs(), select = el("filter-column");
      El.prototype.focus = function () { log.push(this.id); document.activeElement = this; };
      function pick(key) { select.value = key; acts["filter-column"](select); return log.splice(0); }
      acts.pop({getAttribute: function () { return "filter"; }});
      var seen = {opens: log.splice(0)};
      document.activeElement = el("filter-find"); seen.number = pick("s:size");
      document.activeElement = el("filter-find"); seen.list = pick("s:mode");
      document.activeElement = el("filter-find"); seen.onoff = pick("s:keep");
      document.activeElement = select; seen.arrow = pick("s:size");
      acts["filter-take"](select, {target: {tagName: "OPTION"}}); seen.press = log.splice(0);
      acts["filter-take"](select, {target: {tagName: "SELECT"}}); seen.bar = log.splice(0);
      phone(true); document.activeElement = select; seen.phone = [pick("m:time"), pick("s:mode")];
      acts["filter-take"](select, {target: {tagName: "SELECT"}}); seen.opened = log.splice(0);
      process.stdout.write(JSON.stringify(seen));""")
    assert out == {"opens": ["input"], "number": ["filter-value"], "list": ["filter-op"], "onoff": ["filter-value"], "arrow": [], "press": ["filter-value"], "bar": [],
                   "phone": [["filter-value"], ["filter-op"]], "opened": []}
    parts = (STATIC / "js" / "parts.js").read_text(encoding="utf-8")
    assert 'id="filter-column" data-act="filter-take"' in parts
    poll = _page_function(STUDY_PAGE, "patch")
    assert "combo-pop" not in poll and "drawCondition" not in poll and "PANELS" not in poll, "a poll rebuilds nothing of the popover"


def test_a_twins_drawer_names_the_one_it_equals():
    """W1: which settings were used is one press away: the one whose values it has, or today's."""
    doc = document()
    doc["rows"][4].update(settings={}, differs=[], why="The same values as combination 2.", same_as={"id": "g000-c0002", "n": 2})
    doc["rows"][9].update(state="out", settings={}, differs=[], why="The same values as the starting point.", same_as={"id": "g000-c0000", "n": 0})
    doc["rows"][3].update(settings={}, differs=[], same_as={"id": "g000-c0099", "n": 99})
    doc["start"]["settings"] = {"size": 40, "mode": "fast", "keep": False, "cost": 1.5}
    code = code_document()
    code["rows"][4].update(diff_stat=None, same_as={"id": "g000-c0002", "n": 2})
    code["rows"][9].update(diff_stat=None, same_as={"id": "g000-c0000", "n": 0})
    out = _drawer(doc, f"var CODE = {json.dumps(code)};", """
      var seen = [show(5), show(10), show(4), show(11), show(2)];
      DOC = CODE; S.st.combos = DOC; S.st.doc.study.vary = {code: {}}; seen.push(show(5), show(10));
      process.stdout.write(JSON.stringify(seen));""")
    two = re.search(r"The same as <a [^>]*>combination 2</a>\.", out[0])
    assert two and 'data-act="row" data-arg="g000-c0002"' in two[0] and "view=combinations&amp;n=2" in two[0] and "kept no values" not in out[0]
    assert "The same as today’s settings." in out[1] and "Size 40, mode fast, keep off, cost limit 1.5" in _plain(out[1]) and "kept no values" not in out[1]
    assert "The same as combination 99." in _plain(out[2]) and "g000-c0099" not in out[2], "one that is not in the run is no link"
    assert "The run kept no values of it." in out[3] and "The same as" not in out[4]
    assert "The same as combination 2." in _plain(out[5]).replace(" .", ".") and "The same as today’s code." in out[6] and "kept no change" not in out[5] + out[6]
