"""The Trade-off tab of the Study page, drawn under node from made-up served trade-off documents (the shape
`GET /api/studies/{slug}/tradeoff` answers, `jobs.tradeoff`): the curve's sentence, the chart, the table, the points
without full-case data, the switch of axes of three measures, and the one sentence of a run without a curve. All data
is made up."""

from __future__ import annotations

import copy
import html
import json
import re
from typing import Any

from test_app_page import _study

SENTENCE = "Each point is a combination no other beats on every measure. Moving along it trades one measure for another."
START = "g0-c0"


def _point(id: str, n: int | None, round: int, settings: dict, gain: dict, *, on: bool = False, full: bool = True,
           beaten: str | None = None, broke: str | None = None) -> dict[str, Any]:
    values = {kpi: 100 + 10 * v for kpi, v in gain.items() if v is not None} if full else {}
    return {"id": id, "n": n, "settings": settings, "round": round, "values": values,
            "gain_pct": gain if full else {}, "noise_pct": {kpi: 1.2 for kpi in gain} if full else {},
            "full_data": full, "on_curve": on, "beaten_by": beaten, "broke": broke, "rank": None}


def _two() -> dict[str, Any]:
    """A served document of two measures: the start, three points on the curve, one off it, one without full-case data."""
    return {
        "schema": 1, "study": "tours",
        "goal": {"measures": [
            {"kpi": "total", "says": "total cost", "direction": "lower", "unit": "%", "compared": "log", "at_worst": None},
            {"kpi": "picked", "says": "items picked", "direction": "higher", "unit": "%", "compared": "log", "at_worst": None}]},
        "start": {"id": START, "n": 1, "values": {"total": 100, "picked": 100}},
        "points": [
            _point(START, 1, 0, {"a": 1, "b": "x"}, {"total": 0.0, "picked": 0.0}, beaten="g1-c2"),
            _point("g1-c1", 2, 1, {"a": 2, "b": "x"}, {"total": 4.0, "picked": -2.0}, on=True),
            _point("g1-c2", 3, 1, {"a": 3, "b": "y"}, {"total": 1.5, "picked": 1.0}, on=True),
            _point("g2-c3", 4, 2, {"a": 1, "b": "z"}, {"total": -1.0, "picked": 5.0}, on=True),
            _point("g2-c4", 5, 2, {"a": 4, "b": "x"}, {"total": 0.5, "picked": 0.5}, beaten="g1-c2"),
            _point("g2-c5", 6, 2, {"a": 9, "b": "q"}, {"total": None, "picked": None}, full=False),
        ],
        "suggested": [{"id": "g1-c1", "why": "lowest total cost"}, {"id": "g2-c3", "why": "best items picked"}],
        "picks": {"allowed": 3, "used": [], "left": 3},
        "notes": ["5 of 6 combinations reached the full cases", "3 of 5 combinations with full-case results are on the curve"],
        "others": [], "can_pick": True, "why_not": None,
        "served": {"run": "r1", "goal": None, "written": "2026-11-30T10:00:00+00:00", "searching": False},
    }


def _three() -> dict[str, Any]:
    doc = _two()
    doc["goal"]["measures"].append({"kpi": "wait", "says": "waiting", "direction": "lower", "unit": "%", "compared": "log",
                                    "at_worst": None})
    for i, p in enumerate(doc["points"]):
        if p["full_data"]:
            p["gain_pct"]["wait"] = [0.0, -3.0, 2.0, 0.5, 1.0][i]
            p["noise_pct"]["wait"] = 0.8
            p["values"]["wait"] = 50 + i
    return doc


DRAW = """
  function tradeoffStudy(measures) {
    study();
    S.st.doc.study.goal = {measures: measures.map(function (k) { return {kpi: k}; })};
    S.st.view = "tradeoff";
  }
  function drawn(doc, o) {
    tradeoffStudy(o && o.three ? ["total", "picked", "wait"] : ["total", "picked"]);
    S.st.tradeoff = doc;
    if (o && o.ui) S.st.tradeoffUi = o.ui;
    if (o && o.kpis) S.st.h.kpis = o.kpis;
    var view = String(S.viewHtml("tradeoff"));
    return {view: view, points: (S.plotPoints.filter(function (g) { return g.el === "tradeoff"; })[0] || {points: []}).points};
  }
"""


def _words(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", markup))).strip()


def _render(docs: dict[str, Any], phone: bool = False, **extra: Any) -> dict[str, Any]:
    return _study(DRAW, f"var docs = {json.dumps(docs)}, extra = {json.dumps(extra)};", f"phone({json.dumps(phone)});", """
      var out = {};
      Object.keys(docs).forEach(function (k) { out[k] = drawn(docs[k], extra[k]); });
      process.stdout.write(JSON.stringify(out));""")


def _between(markup: str, start: str, end: str | None = None) -> str:
    at = markup.index(start)
    return markup[at:markup.index(end, at) if end else len(markup)]


def _clean(markup: str, where: str) -> None:
    for wrong in ("undefined", "NaN", "[object", ">null<", "null"):
        assert wrong not in _words(markup), (where, wrong, _words(markup))
    for wrong in ("undefined", "NaN", "[object"):
        assert wrong not in markup, (where, wrong)


def test_two_measures_draw_the_sentence_the_curve_the_suggested_points_and_the_table():
    out = _render({"two": _two()})["two"]
    view, words = out["view"], _words(out["view"])
    assert SENTENCE in words
    assert "5 of 6 combinations reached the full cases" in words and "3 of 5 combinations with full-case results are on the curve" in words
    svg = _between(view, "<svg class=\"plot tradeoff-chart\"", "</svg>")
    assert svg.count('class="tc-dot') == 4, "four points with full-case data and both measures; the start apart"
    assert svg.count('class="tc-start"') == 1 and "Starting point" in _words(svg)
    curve = re.findall(r'<polyline class="tc-curve" points="([^"]+)"', svg)
    assert len(curve) == 1
    xs = [float(p.split(",")[0]) for p in curve[0].split()]
    assert len(xs) == 3 and xs == sorted(xs), "the three points on the curve, joined in order of x"
    placed = {p["id"]: p for p in out["points"]}
    assert [round(x, 1) for x in xs] == [round(placed[i]["x"], 1) for i in ("g2-c3", "g1-c2", "g1-c1")]
    assert "lowest total cost" in _words(svg) and "best items picked" in _words(svg)
    assert "g2-c5" not in placed, "no dot without full-case data"
    assert START in placed, "the start can be gone to with the keys"

    table = _between(view, 'class="tc-table"', "</table>")
    body = _between(table, "<tbody", "</tbody>")
    assert body.count("<tr") == 3, "the points on the curve"
    after = view[view.index("</table>"):]
    assert "Show the points off the curve" in _words(after)
    assert "view=combinations&amp;n=3" in body, "a row's number opens Combinations at that row"
    assert "+4.0 %" in _words(body) and "−2.0 %" in _words(body), "every measure against the starting point"
    assert "lowest total cost" in _words(body)
    assert 'data-act="tradeoff-sort"' in _between(table, "<thead", "</thead>")

    apart = _between(view, "Without full-case data")
    assert "6" in _words(apart) and "tradeoff-sort" not in apart and "Pick this point" not in view
    assert "a: 9" in _words(apart) and "b: q" in _words(apart), "what differs from the starting point"
    assert "tradeoff-axes" not in view, "two measures: no switch"
    _clean(view, "two")


def test_the_points_off_the_curve_are_added_and_rows_sort_by_any_measure():
    docs = {"off": _two(), "sorted": _two()}
    out = _render(docs, off={"ui": {"off": True}}, sorted={"ui": {"sort": {"kpi": "picked", "best": True}}})
    body = _between(_between(out["off"]["view"], 'class="tc-table"', "</table>"), "<tbody", "</tbody>")
    assert body.count("<tr") == 5, "the curve first, then the start and the one beaten"
    assert body.index("Starting point") > body.index("view=combinations&amp;n=2")
    assert "Hide the points off the curve" in _words(out["off"]["view"])
    rows = _between(_between(out["sorted"]["view"], 'class="tc-table"', "</table>"), "<tbody", "</tbody>")
    numbers = re.findall(r"n=(\d+)", rows)
    assert numbers == ["4", "3", "2"], "the most items picked first"


def test_three_measures_have_a_switch_of_three_pairs_and_a_colour_legend():
    docs = {"three": _three(), "swapped": _three()}
    out = _render(docs, three={"three": True}, swapped={"three": True, "ui": {"axes": ["total", "wait"]}})
    view = out["three"]["view"]
    assert view.count('data-act="tradeoff-axes"') == 3
    assert "total cost and items picked" in _words(view) and "total cost and waiting" in _words(view) \
        and "items picked and waiting" in _words(view)
    legend = _between(view, 'class="plot-legend tc-colour', "</div>")
    assert "waiting" in _words(legend), "the third measure is the dots' colour"
    assert re.search(r'class="tc-dot[^"]* tc-c\d', view), "the dots coloured"
    swapped = _between(out["swapped"]["view"], 'class="plot-legend tc-colour', "</div>")
    assert "items picked" in _words(swapped)
    table = _between(view, 'class="tc-table"', "</table>")
    assert all(says in _words(table) for says in ("Total cost", "Items picked", "Waiting")), "the table shows all three"
    for name, o in out.items():
        _clean(o["view"], name)


def test_a_run_without_a_curve_says_its_sentence_and_nothing_else():
    said = {"waits": {"error": "The trade-off is drawn when the search ends.", "status": 404},
            "torn": {"error": "The trade-off of this run cannot be read: it is not a trade-off document.", "status": 409}}
    out = _render(said)
    for name, doc in said.items():
        assert _words(out[name]["view"]) == doc["error"], name
        assert "<svg" not in out[name]["view"] and "<table" not in out[name]["view"]
    unread = _render({"none": None})["none"]["view"]
    assert _words(unread) and "<svg" not in unread, "before the document is read: one sentence"
    _clean(unread, "none")


def test_the_starting_point_on_the_curve_and_suggested_joins_the_line_and_the_table_without_a_pick():
    doc = _two()
    doc["points"][0]["on_curve"] = True
    doc["points"][0]["beaten_by"] = None
    doc["suggested"].append({"id": START, "why": "the bend"})
    doc["points"][3]["gain_pct"]["picked"] = None  # a measure no run reported: no dot, no NaN
    view = _render({"start": doc})["start"]["view"]
    svg = _between(view, "<svg class=\"plot tradeoff-chart\"", "</svg>")
    curve = re.findall(r'<polyline class="tc-curve" points="([^"]+)"', svg)[0].split()
    assert len(curve) == 3, "the start and the two curve points with both measures"
    assert svg.count('class="tc-dot') == 3
    body = _between(_between(view, 'class="tc-table"', "</table>"), "<tbody", "</tbody>")
    assert "Starting point" in _words(body) and "the bend" in _words(body) and body.count("<tr") == 4
    assert "–" in _words(body), "a measure without a figure"
    _clean(view, "start")


def test_picks_searching_again_and_a_re_ranked_document():
    picked = _two()
    picked["picks"]["used"] = [{"n": 5, "ordinal": 2, "run": "r1", "id": "g1-c2", "decision": "use", "line": None,
                                "roles": {}, "comparison": None},
                               {"n": 6, "ordinal": 3, "run": "r1", "id": "g2-c3", "decision": None, "line": None,
                                "roles": {}, "comparison": None},
                               {"n": 2, "ordinal": 1, "run": "r0", "id": "g1-c1", "decision": "keep", "line": None,
                                "roles": {}, "comparison": None}]
    again = _two()
    again["served"]["searching"] = True
    other = _two()
    other["others"] = [{"goal": "morepicked", "says": "items picked and total cost"}, {"goal": "broken", "says": None}]
    other["served"]["goal"] = "morepicked"
    other["can_pick"], other["why_not"] = False, ("A pick is checked under the study's own goal; to pick under this one, "
                                                  "use evolvekit study pick --goal FILE.")
    out = _render({"picked": picked, "again": again, "other": other})
    svg = _words(_between(out["picked"]["view"], "<svg class=\"plot tradeoff-chart\"", "</svg>"))
    assert "pick 2: Use" in svg and "pick 3" in svg and "pick 1" not in svg, "this run's picks, with a decision once judged"
    body = _words(_between(out["picked"]["view"], "<tbody", "</tbody>"))
    assert "pick 2: Use" in body
    assert "The search is running again; this is the trade-off as its last search ended." in _words(out["again"]["view"])
    view = out["other"]["view"]
    assert 'data-change="tradeoff-goal"' in view and "the study’s own" in _words(view)
    assert "items picked and total cost" in _words(view) and "broken" in _words(view)
    assert re.search(r'<option value="morepicked" selected', view)
    assert other["why_not"] in _words(view)
    assert _words(view).index(other["why_not"]) < _words(view).index("Starting point")
    for name, o in out.items():
        _clean(o["view"], name)


def test_on_a_phone_every_document_draws():
    docs = {"two": _two(), "three": _three(), "none": {"error": "This run does not trade measures.", "status": 404}}
    out = _render(docs, phone=True, three={"three": True})
    for name, o in out.items():
        _clean(o["view"], name)
    assert 'viewBox="0 0 ' in out["two"]["view"]


def test_the_tab_is_there_when_the_study_trades_measures():
    out = _study("""
      function keys(set) { study(); set(); return S.viewKeys().join(" "); }
      process.stdout.write(JSON.stringify({
        one: keys(function () {}),
        code: keys(function () { S.st.doc.study.vary = {code: {}}; }),
        bakeoff: keys(function () { S.st.doc.study.vary = {code: {}}; S.st.status.bakeoff_refs = ["x"]; }),
        levels: keys(function () { S.st.doc.study.goal = {levels: [{kpi: "a"}, {kpi: "b"}]}; }),
        two: keys(function () { S.st.doc.study.goal = {measures: [{kpi: "a"}, {kpi: "b"}]}; }),
        three: keys(function () { S.st.doc.study.goal = {measures: [{kpi: "a"}, {kpi: "b"}, {kpi: "c"}], levels: []}; }),
        single: keys(function () { S.st.doc.study.goal = {measures: [{kpi: "a"}]}; })}));""")
    assert out["one"] == "overview combinations settings cases run" == out["single"]
    assert out["code"] == "overview combinations code cases run" and out["bakeoff"] == "overview code cases run"
    assert out["levels"] == out["two"] == out["three"] == "overview combinations settings cases run tradeoff"


def test_a_three_measure_chart_scales_only_served_numbers():
    """`EK.tradeoffChart` takes the served gains as they are: its points are where those numbers fall, nothing else."""
    out = _study(f"var doc = {json.dumps(_three())};", """
      var a = EK.tradeoffChart(doc, {W: 600, phone: false, x: "total", y: "picked", colour: "wait", marked: null});
      var b = EK.tradeoffChart(doc, {W: 600, phone: false, x: "picked", y: "wait", colour: "total", marked: "g1-c2"});
      process.stdout.write(JSON.stringify({a: a.points, b: b.points, marked: b.svg}));""")
    xs = {p["id"]: p["x"] for p in out["a"]}
    assert xs["g2-c3"] < xs[START] < xs["g2-c4"] < xs["g1-c2"] < xs["g1-c1"]
    ys = {p["id"]: p["y"] for p in out["a"]}
    assert ys["g2-c3"] < ys["g1-c2"] < ys[START] < ys["g1-c1"], "up is better"
    assert {p["id"] for p in out["b"]} == {START, "g1-c1", "g1-c2", "g2-c3", "g2-c4"}
    assert "pick-ring" in out["marked"]


def test_the_page_loads_the_trade_off_only_where_the_tab_is():
    from test_app_page import STUDY_PAGE, _page_function

    load = _page_function(STUDY_PAGE, "load")
    assert "S.tradeoffOwed(st, r[0], o)" in load and "S.landTradeoff(" in load
    assert "tradeoffWanted(st, status) ? readTradeoff(st, status, o)" in _page_function(STUDY_PAGE, "tradeoffOwed")
    keyed = _page_function(STUDY_PAGE, "tradeoffWanted")
    assert "tradesMeasures()" in keyed and "tradeoffKey(st, status) !== st.tradeoffKey" in keyed, "not on every poll"
    read = _page_function(STUDY_PAGE, "readTradeoff")
    assert '"/tradeoff"' in read and "goal=" in read and "404" in read and "409" in read
    assert "S.tradeoffActs()" in _page_function(STUDY_PAGE, "draw")


def test_the_trade_off_is_read_again_when_the_run_moves_not_on_every_poll():
    out = _study("""
      var asked = [];
      EK.get = function (p) {
        asked.push(p);
        return /goal=gone/.test(p) ? Promise.reject(new EK.ApiError(404, "There is no trade-off of this run under gone."))
          : /goal=down/.test(p) ? Promise.reject(new EK.ApiError(500, "boom"))
          : Promise.resolve({start: {id: "s"}, points: [], others: [{goal: "gone", says: "a and b"}]});
      };
      study();
      var one = S.tradeoffOwed(S.st, S.st.status);
      S.st.doc.study.goal = {measures: [{kpi: "a"}, {kpi: "b"}]};
      var status = {run: "r1", phase: "done", time: {ended: "today 10:00"}, final: null}, seen = {};
      S.tradeoffOwed(S.st, status).then(function (found) {
        S.landTradeoff(S.st, found);
        seen.read = !!S.st.tradeoff.points && S.st.tradeoffOthers.length;
        seen.same = S.tradeoffOwed(S.st, Object.assign({}, status, {rounds: {done: 9}}));
        var checking = S.tradeoffOwed(S.st, Object.assign({}, status, {phase: "check"}));
        seen.moved = !!checking;
        S.st.tradeoffGoal = "gone";
        return S.tradeoffOwed(S.st, status);
      }).then(function (found) {
        S.landTradeoff(S.st, found);
        seen.gone = S.st.tradeoff;
        S.st.tradeoffGoal = "down";
        return S.tradeoffOwed(S.st, status);
      }).then(function (found) {
        S.landTradeoff(S.st, found);
        seen.down = S.st.tradeoff;
        seen.downKey = S.st.tradeoffKey;
        var late = {goal: "", doc: {start: {}, points: []}, key: "x"};
        S.landTradeoff(S.st, late);
        seen.late = S.st.tradeoff === seen.down;
        process.stdout.write(JSON.stringify({one: one, seen: seen, asked: asked}));
      });""")
    assert out["one"] is None, "a study that trades no measures asks for nothing"
    seen = out["seen"]
    assert seen["read"] == 1 and seen["same"] is None and seen["moved"] is True
    assert seen["gone"] == {"error": "There is no trade-off of this run under gone.", "status": 404}
    assert seen["down"] == seen["gone"], "a failure that is not an answer keeps what the tab shows"
    assert seen["downKey"] is not None and seen["late"] is True, "a read of another goal than the chosen one is let go"
    assert out["asked"][0] == "/api/studies/t/tradeoff?run=r1" and out["asked"][-1] == "/api/studies/t/tradeoff?run=r1&goal=down"


def test_a_document_without_points_on_the_curve_draws_no_line():
    doc = copy.deepcopy(_two())
    doc["points"] = [p for p in doc["points"] if not p["on_curve"]]
    out = _render({"flat": doc})["flat"]["view"]
    assert "tc-curve" not in out and SENTENCE in _words(out)
    _clean(out, "flat")


def _kept() -> dict[str, Any]:
    """Two measures in the goal, and a third the study keeps outside it ("wait"): every point with full-case data
    carries its gain too."""
    doc = _two()
    for i, p in enumerate(doc["points"]):
        if p["full_data"]:
            p["gain_pct"]["wait"] = [0.0, -3.0, 2.0, 0.5, 1.0][i]
            p["noise_pct"]["wait"] = 0.8
            p["values"]["wait"] = 50 + i
    return doc


def test_a_measure_outside_the_goal_has_its_column_named_by_the_harness_and_sorts():
    kpis = {"wait": {"label": "Waiting time"}}
    out = _render({"kept": _kept(), "sorted": _kept()}, kept={"kpis": kpis},
                  sorted={"kpis": kpis, "ui": {"sort": {"kpi": "wait", "best": True}}})
    view = out["kept"]["view"]
    head = _between(_between(view, 'class="tc-table"', "</table>"), "<thead", "</thead>")
    assert 'data-arg="wait"' in head and "Waiting time" in _words(head), "its column, sortable, in the harness's words"
    assert "wait" not in _words(head), "never the key"
    assert "Total cost" in _words(head) and _words(head).index("Total cost") < _words(head).index("Waiting time"), \
        "the goal's measures first"
    body = _between(_between(view, 'class="tc-table"', "</table>"), "<tbody", "</tbody>")
    assert "+2.0 %" in _words(body) and "−3.0 %" in _words(body)
    assert "tradeoff-axes" not in view and "tc-colour" not in view, "the chart's axes stay the goal's"
    rows = _between(_between(out["sorted"]["view"], 'class="tc-table"', "</table>"), "<tbody", "</tbody>")
    assert re.findall(r"n=(\d+)", rows) == ["3", "4", "2"], "by waiting time, the best first"
    _clean(view, "kept")


def test_on_a_phone_the_points_are_cards_and_nothing_scrolls_sideways():
    kpis = {"wait": {"label": "Waiting time"}}
    out = _render({"kept": _kept(), "off": _kept()}, phone=True, kept={"kpis": kpis}, off={"kpis": kpis, "ui": {"off": True}})
    view = out["kept"]["view"]
    assert "<table" not in view and "tc-scroll" not in view, "cards in place of the table (app spec 6.11)"
    assert view.count('<li class="tc-card') == 3 + 1, "the three on the curve, and the one without full-case data apart"
    first = view.split('<li class="tc-card')[1]
    assert "view=combinations&amp;n=2" in first and "round 1" in _words(first)
    assert all(w in _words(first) for w in ("Total cost +4.0 %", "Items picked −2.0 %", "Waiting time −3.0 %", "a: 2",
                                             "lowest total cost"))
    assert "Show the points off the curve" in _words(view)
    sorts = re.findall(r'data-act="tradeoff-sort" data-arg="(\w+)"', view)
    assert sorts == ["total", "picked", "wait"], "sorted by any measure from buttons that wrap"
    apart = _between(view, "Without full-case data")
    assert "tc-card" in apart and "a: 9" in _words(apart) and "tradeoff-sort" not in apart
    assert out["off"]["view"].count('<li class="tc-card') == 5 + 1
    for name, o in out.items():
        _clean(o["view"], name)
