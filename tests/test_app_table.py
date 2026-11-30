"""The Combinations table's logic (`static/js/pages/study-table.js`, pure) and the page's value formatter
(`EK.value`), under node. The fast tests use a document written by hand (every state, a code study, a data
change, rows without settings); the ones on the made-up studies' documents are `slow`."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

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
