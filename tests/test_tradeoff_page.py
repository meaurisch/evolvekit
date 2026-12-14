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

from test_app_page import STATIC, _study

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
        "notes": ["6 combinations tried (the starting point among them) · 5 measured on every case · 3 of those on the curve",
                  "A combination is left off the curve only when another is at least as good on every measure and clearly "
                  "better, by more than the noise, on one."],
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
    var view = String(S.viewHtml("tradeoff")), group = S.plotPoints.filter(function (g) { return g.el === "tradeoff"; })[0] || {points: []}, acts = {};
    group.points.forEach(function (p) { acts[p.id] = String(group.actions ? group.actions(p) : ""); });
    return {view: view, points: group.points, acts: acts};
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
    assert "6 combinations tried (the starting point among them) · 5 measured on every case · 3 of those on the curve" in words
    # How the curve is drawn is behind an (i), out of the list of notes (word pass, item 8).
    notes = _between(view, '<ul class="tc-notes', "</ul>")
    assert "left off the curve" not in notes and "How the curve is drawn" in words
    assert 'aria-label="How the curve is drawn"' in view and 'data-arg="curve-drawn"' in view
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
    assert "6" in _words(apart) and "tradeoff-sort" not in apart and "Pick this point" not in apart
    assert "a: 9" in _words(apart) and "b: q" in _words(apart), "what differs from the starting point"
    assert "tradeoff-axes" not in view, "two measures: no switch"
    _clean(view, "two")


def test_the_tab_says_the_served_sentence_of_better_points_and_marks_their_rows():
    """The server works out which points beat today's settings beyond the noise; the page says it and calculates nothing."""
    doc = _two()
    doc["points"][2]["beats_start"] = True
    doc["better"] = {"ids": ["g1-c2"], "unknown": [], "says": "1 point is better than today on every measure, beyond the "
                     "noise: combination 3.", "row": "better than today on every measure, beyond the noise"}
    none = copy.deepcopy(_two())
    none["better"] = {"ids": [], "unknown": [], "says": "No point is better than today on every measure beyond the noise: "
                      "each one gives something up.", "row": "better than today on every measure, beyond the noise"}
    old = _two()  # a document written before the key: the tab says what it always did
    out = _render({"some": doc, "none": none, "old": old})
    some = _words(out["some"]["view"])
    assert "1 point is better than today on every measure, beyond the noise: combination 3." in some
    assert some.count("better than today on every measure, beyond the noise") == 2, "the sentence and the one row's note"
    assert "No point is better than today on every measure beyond the noise: each one gives something up." in _words(out["none"]["view"])
    assert "better than today" not in _words(_between(out["none"]["view"], "<tbody", "</tbody>"))
    assert "better than today" not in _words(out["old"]["view"])
    for key in ("some", "none", "old"):
        _clean(out[key]["view"], key)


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


# -- picking a point ------------------------------------------------------------------------------------------------


def _plan(id: str = "g1-c1", **pick: Any) -> dict[str, Any]:
    """A made-up plan document of a pick, as `GET …/pick?run=&id=` answers it (`jobs.pick_plan`)."""
    roles = {"total": {"role": "must_gain", "value": None, "relative": True},
             "picked": {"role": "may_lose", "value": 0.03, "relative": True}}
    return {"id": id, "settings": {"a": 2, "b": "x"}, "goal": "tradeoff.json",
            "cases": [{"name": "cases/h1.json", "digest": "1" * 64}, {"name": "cases/h2.json", "digest": "2" * 64}],
            "measures": [{"kpi": "total", "says": "total cost", "unit": "eur", "direction": "lower"},
                         {"kpi": "picked", "says": "items picked", "unit": "", "direction": "higher"}],
            "roles": roles, "prefilled": copy.deepcopy(roles),
            "words": ["total cost must improve", "items picked may worsen by up to 3 %"],
            "gain_pct": {"total": 4.0, "picked": -2.0}, "noise_pct": {"total": 1.2, "picked": 1.2},
            "notes": ["a made-up note the plan says as it is"], "reread_of": None,
            "pick": {"n": 7, "ordinal": 2, "allowed": 3, "finishes": False, **pick}}


def _offered(markup: str) -> list[str]:
    return re.findall(r'data-act="tradeoff-pick" data-arg="([^"]+)"', markup)


def test_a_point_is_offered_to_pick_only_where_the_server_allows_and_never_the_start():
    pickable = _two()
    pickable["points"][3]["broke"] = "gives up more than 8 % of total cost"  # g2-c3, on the curve, broke a limit
    pickable["points"][2]["gain_pct"]["picked"] = None  # g1-c2: a measure without a gain
    used = _two()
    used["picks"] = {"allowed": 3, "left": 0, "used": [
        {"n": n, "ordinal": n, "run": "r1", "id": i, "decision": "keep", "line": None, "roles": {}, "comparison": None}
        for n, i in ((1, "g1-c1"), (2, "g1-c2"), (3, "g2-c3"))]}
    used["can_pick"], used["why_not"] = False, "the three picks of this study are used, a made-up sentence of the server"
    torn = _two()
    torn["picks"], torn["can_pick"], torn["why_not"] = None, False, "tours/picks.json cannot be read, so no point can be checked"
    out = _render({"pickable": pickable, "off": copy.deepcopy(pickable), "used": used, "torn": torn}, off={"ui": {"off": True}})
    view = out["pickable"]["view"]
    assert _offered(view) == ["g1-c1"], "full-case data, no limit broken, a gain of every measure"
    assert "Pick this point" in _words(_between(view, "<tbody", "</tbody>"))
    assert _offered(out["off"]["view"]) == ["g1-c1", "g2-c4"], "off the curve too; never the starting point"
    assert _offered(out["pickable"]["acts"]["g1-c1"]) == ["g1-c1"] and "Details" in _words(out["pickable"]["acts"]["g1-c1"])
    assert _offered(out["pickable"]["acts"][START]) == [] and _offered(out["pickable"]["acts"]["g2-c3"]) == []
    assert _offered(_between(view, "Without full-case data")) == []
    for name, doc in (("used", used), ("torn", torn)):
        markup = out[name]["view"]
        assert _offered(markup) == [] and all(_offered(a) == [] for a in out[name]["acts"].values()), name
        assert _words(markup).count(doc["why_not"]) == 1, name
        assert markup.index(doc["why_not"]) < markup.index('class="tc-table"'), "above the table"
    for name, o in out.items():
        _clean(o["view"], name)
    phone = _render({"phone": _two()}, phone=True)["phone"]["view"]
    assert _offered(phone) == ["g1-c1", "g1-c2", "g2-c3"], "a card each"


PANEL = """
  var answers = {get: [], post: []}, asked = [], sent = [], toasts = [], reread = 0, rerendered = 0, out = {};
  function answer(list) {
    var a = list.shift();
    return a && a.error ? Promise.reject(new EK.ApiError(a.status, a.error)) : Promise.resolve(a);
  }
  EK.get = function (p) { asked.push(p); return answer(answers.get); };
  EK.post = function (p, body) { sent.push([p, body]); return answer(answers.post); };
  EK.toast = function (kind, text) { toasts.push([kind, text]); };
  EK.rerender = function () { rerendered += 1; };
  S.loadTradeoff = function () { reread += 1; return Promise.resolve(); };
  function el(arg, value) { return {getAttribute: function (k) { return k === "data-arg" ? arg : null; }, value: value}; }
  function tab() { return String(S.viewHtml("tradeoff")); }
  function done() {
    process.stdout.write(JSON.stringify({out: out, asked: asked, sent: sent, toasts: toasts, reread: reread, rerendered: rerendered}));
  }
"""


def _panel(script: str, doc: dict[str, Any] | None = None, **given: Any) -> dict[str, Any]:
    return _study(DRAW, PANEL, f"var doc = {json.dumps(doc or _two())}, given = {json.dumps(given)};", """
      answers.get = given.get || []; answers.post = given.post || [];
      tradeoffStudy(["total", "picked"]);
      if (given.kpis) S.st.h.kpis = given.kpis;
      S.st.tradeoff = doc;
      var A = S.tradeoffActs();
    """, script)


def test_the_panel_says_the_plan_as_the_server_words_it_and_sends_exactly_the_edited_roles():
    plan = _plan()
    got = _panel("""
      A["tradeoff-pick"](el("g1-c1")).then(function () {
        out.panel = tab();
        A["tradeoff-lose"](el("picked", "5 %"));
        return A["tradeoff-check"]();
      }).then(function () {
        out.after = tab();
        return A["tradeoff-pick"](el("g1-c1"));
      }).then(function () {
        A["tradeoff-role"](el("total", "report"));
        A["tradeoff-role"](el("picked", "must_gain"));
        out.switched = tab();
        return A["tradeoff-check"]();
      }).then(function () {
        return A["tradeoff-pick"](el("g1-c1"));
      }).then(function () {
        A["tradeoff-role"](el("picked", "must_gain"));
        A["tradeoff-role"](el("picked", "may_lose"));
        return A["tradeoff-check"]();
      }).then(function () {
        return A["tradeoff-pick"](el("g1-c1"));
      }).then(function () {
        A["tradeoff-pick-close"]();
        out.closed = tab();
        done();
      });""", get=[plan] * 4, post=[{"run": "r1", "pick": 7}] * 3)
    assert got["asked"] == ["/api/studies/t/pick?run=r1&id=g1-c1"] * 4, "the plan of the point, of the run on screen"
    panel = got["out"]["panel"]
    words = _words(_between(panel, 'data-slot="tradeoff-pick"'))
    assert "Pick 2 of 3: combination 2" in words, "its place among the picks as the server counts it"
    assert "a made-up note the plan says as it is" in words
    assert "Check this pick on the held-back cases" in words
    assert re.search(r'<option value="must_gain" selected>must improve</option>', _between(panel, 'data-change="tradeoff-role" data-arg="total"', "</select>"))
    lose = _between(panel, 'data-change="tradeoff-role" data-arg="picked"', "</select>")
    assert re.search(r'<option value="may_lose" selected>may worsen by up to</option>', lose) and "only shown" in lose
    assert re.search(r'data-input="tradeoff-lose" data-arg="picked"[^>]*value="3 %"', panel), "as a person types it"
    assert 'data-input="tradeoff-lose" data-arg="total"' not in panel
    assert "+4.0 %" in words and "−2.0 %" in words, "what the search showed of each measure"
    assert got["sent"][0] == ["/api/studies/t/pick", {"run": "r1", "id": "g1-c1", "gain": [], "may_lose": {"picked": "5 %"}, "report": []}]
    assert got["sent"][1][1] == {"run": "r1", "id": "g1-c1", "gain": ["picked"], "may_lose": {}, "report": ["total"]}
    assert got["sent"][2][1] == {"run": "r1", "id": "g1-c1", "gain": [], "may_lose": {}, "report": []}, \
        "a role put back as it was planned is no change"
    assert 'data-input="tradeoff-lose" data-arg="picked"' not in got["out"]["switched"]
    assert got["toasts"][0] == ["done", "The check of pick 2 of 3 started"] and got["rerendered"] == 3
    assert 'data-slot="tradeoff-pick"' not in got["out"]["after"] and 'data-slot="tradeoff-pick"' not in got["out"]["closed"]
    for name, markup in got["out"].items():
        _clean(markup, name)


def test_a_refused_pick_says_the_server_s_sentence_as_it_is_and_the_tab_is_read_again():
    held = "pick 1 (g1-c2) of run r1 is not finished: finish its check first"
    point = "that point broke a limit of the study"
    got = _panel("""
      A["tradeoff-pick"](el("g1-c1")).then(function () {
        return A["tradeoff-check"]();
      }).then(function () {
        out.posted = tab();
        return A["tradeoff-pick"](el("g1-c2"));
      }).then(function () {
        out.planned = tab();
        done();
      });""", get=[_plan(), {"error": point, "status": 409}], post=[{"error": held, "status": 409}])
    for name, sentence in (("posted", held), ("planned", point)):
        assert sentence in _words(_between(got["out"][name], 'data-slot="tradeoff-pick"')), name
        _clean(got["out"][name], name)
    assert got["reread"] == 2, "a fresh trade-off after each refusal"
    assert got["toasts"] == [] and got["rerendered"] == 0


def test_a_pick_that_finishes_one_keeps_its_roles_and_sends_none():
    got = _panel("""
      A["tradeoff-pick"](el("g1-c1")).then(function () {
        out.panel = tab();
        return A["tradeoff-check"]();
      }).then(done);""", get=[_plan(finishes=True, ordinal=1, n=1)], post=[{"run": "r1", "pick": 1}])
    panel = _between(got["out"]["panel"], 'data-slot="tradeoff-pick"')
    assert "Pick 1 of 3" in _words(panel) and "it goes on with the roles it started with" in _words(panel)
    selects = re.findall(r"<select[^>]*>", panel)
    assert selects and all("disabled" in s for s in selects)
    assert got["sent"][0][1] == {"run": "r1", "id": "g1-c1"}


def test_a_checked_pick_s_row_in_combinations_is_named_by_its_pick():
    doc = _two()
    doc["picks"]["used"] = [
        {"n": 4, "ordinal": 2, "run": "r1", "id": "g1-c2", "decision": "use", "line": None, "roles": {}, "comparison": None},
        {"n": 2, "ordinal": 1, "run": "r1", "id": "g1-c2", "decision": "keep", "line": None, "roles": {}, "comparison": None},
        {"n": 5, "ordinal": 3, "run": "r0", "id": "g2-c3", "decision": "worse", "line": None, "roles": {}, "comparison": None}]
    out = _study(f"var doc = {json.dumps(doc)};", """
      study();
      S.st.tradeoff = doc;
      var row = {id: "g1-c2", n: 3, state: "full", checked: "use", round: 1, measures: {}, settings: {}, differs: []};
      var o = {cols: [{key: "state", label: "State", group: "fixed", frozen: true}], rows: [row], sort: {key: "n", dir: "asc"},
               picks: [], href: function () { return "#"; }, pickOf: S.pickNameOf};
      var said = {name: S.pickNameOf("g1-c2", "use"), other: S.pickNameOf("g1-c2", "worse"), run: S.pickNameOf("g2-c3", "worse"),
        table: String(EK.comboTable(o).markup), card: EK.comboCard(row, o).cells[0], plain: String(EK.stateMark("full", {checked: "keep"}))};
      S.st.tradeoff = null;
      said.none = S.pickNameOf("g1-c2", "use");
      process.stdout.write(JSON.stringify(said));""")
    assert out["name"] == "pick 2" and out["other"] == "" and out["run"] == "" and out["none"] == ""
    assert "Pick 2: use it" in _words(out["table"]) and "Pick 2: use it" in _words(out["card"])
    assert _words(out["plain"]) == "Final check: keep", "a run that trades no measures as before"
    assert "pickOf: S.pickNameOf" in (STATIC / "js" / "pages" / "study-table.js").read_text(encoding="utf-8")


def test_see_the_trade_off_opens_the_tab_of_a_study_of_measures_too():
    out = _study("""
      study();
      S.st.doc.study.goal = {measures: [{kpi: "total"}, {kpi: "picked"}]};
      S.st.status = Object.assign(S.st.status, {phase: "done", final: {candidate: "g1-c1", decision: "keep"}});
      S.st.results = {final: {decision: "keep", candidate: "g1-c1"}, held_back: {}, by_case: {held: []}, changed: [],
        measures: [{label: "Total cost", unit: "eur", direction: "lower", goal: true, start: 10, best: 9, change_pct: 4, outcome: "better"},
                   {label: "Items picked", unit: "", direction: "higher", start: 5, best: 4, change_pct: -2, outcome: "worse"}]};
      process.stdout.write(JSON.stringify(String(S.overview())));""")
    measures = _between(out, 'data-slot="measures"')
    assert "See the trade-off" in _words(measures) and 'data-act="view"' in measures and 'data-arg="tradeoff"' in measures


# -- the goal's words on the page -----------------------------------------------------------------------------------


def test_a_trade_off_s_goal_puts_no_direction_before_all_its_measures():
    """Final review W1: `jobs._goal` gives a trade-off `says` = every measure's words and `direction` = the first
    measure's only, never said with the others. The header says the trade-off without a direction; the search chart's
    caption and the range band's side say the first measure, which they plot; a pick read on another measure, its own.
    A folded goals-in-order run says each goal in its order with its own direction."""
    out = _study(r"""
      var goal = {kpi: "dph", says: "deliveries per hour and cost", label: "Deliveries per hour and cost", first: "deliveries per hour",
                  direction: "higher", tradeoff: true};
      var t = {available: true, base: "s", cases: ["a"], quick_cases: 1, combinations: [{id: "s", base: true, n: 1, end_s: 1, change_pct: 0, full: true, cases: {}}], rounds: [], running: []};
      var final = {state: "unclear", decision: "keep", mean: 1.2, range90: [-0.5, 3.0], line: "Keep."};
      function words(m) { return String(m).replace(/<[^>]*>/g, " ").replace(/\s+/g, " "); }
      function look(g, results) {
        study({tries: t, status: {phase: "done", goal: g, timeline: [], best: {}}, results: Object.assign({best_id: "s", final: final}, results)});
        return {head: words(S.header()), strip: words(S.statusStrip()),
                sub: /class="card-sub">([^<]*)</.exec(String(S.overview()).split('data-slot="chart"')[1])[1]};
      }
      var folded = {kpi: "length", says: "tour length, then longest leg", label: "Tour length, then longest leg", first: "tour length",
                    direction: "lower", tradeoff: true};
      study({status: {goal: folded, best: {levels: [{kpi: "length", direction: "minimize"}, {kpi: "leg", direction: "minimize"}]}},
             results: {kpis: [{name: "length", says: "Tour length"}, {name: "leg", says: "Longest leg"}]}});
      var levels = words(S.header());
      process.stdout.write(JSON.stringify({two: look(goal, {}), cost: look(goal, {measure: {kpi: "cost", label: "Cost", direction: "lower"}}), levels: levels}));""")
    two = out["two"]
    assert "goal: a trade-off of deliveries per hour and cost " in two["head"]
    assert two["sub"] == "% higher deliveries per hour than today · cases it learned from"
    assert "higher deliveries per hour →" in two["strip"]
    for where, said in two.items():
        assert "higher deliveries per hour and cost" not in said, where
    assert "lower cost →" in out["cost"]["strip"] and "and cost" not in out["cost"]["strip"], "a pick read on cost"
    assert "goals: lower tour length, then lower longest leg " in out["levels"]
    assert "then longest leg, then" not in out["levels"]


def test_a_checked_row_of_a_trade_off_the_tab_cannot_name_is_a_pick_never_the_final_check():
    """Final review (Task 3 M1): while the served trade-off cannot name the pick (no document, as during a continuation;
    a sentence; no finished entry of the row in `picks.used`), a trade-off's checked row says "Pick: keep", never
    "Final check: keep"; a study of one measure keeps "Final check: keep"."""
    doc = _two()
    doc["picks"]["used"] = [{"n": 1, "ordinal": 1, "run": "r1", "id": "g1-c2", "decision": "use", "line": None, "roles": {},
                             "comparison": None}]
    out = _study(f"var doc = {json.dumps(doc)};", r"""
      function chip(id, checked) { return String(EK.stateMark("full", {checked: checked, pick: S.pickNameOf(id, checked)})).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim(); }
      study();
      var one = chip("g1-c2", "keep");
      S.st.status.goal = {kpi: "total", says: "total cost and items picked", first: "total cost", direction: "lower", tradeoff: true};
      S.st.tradeoff = null;
      var none = chip("g1-c2", "keep");
      S.st.tradeoff = {error: "The trade-off is drawn when the search ends.", status: 404};
      var error = chip("g1-c2", "keep");
      S.st.tradeoff = doc;
      var other = chip("g2-c3", "keep"), named = chip("g1-c2", "use"), unchecked = S.pickNameOf("g1-c2", null);
      process.stdout.write(JSON.stringify({one: one, none: none, error: error, other: other, named: named, unchecked: unchecked}));""")
    assert out["one"] == "Final check: keep", "one measure: as on master"
    for key in ("none", "error", "other"):
        assert out[key] == "Pick: keep", (key, out[key])
    assert out["named"] == "Pick 1: use it" and out["unchecked"] == ""


def test_the_table_and_the_panel_say_which_measures_are_traded_and_judged_and_which_only_shown():
    """Final review W6: where the points carry a measure the goal does not trade, the table's intro says which the curve
    is on and that the others are shown, not traded; the pick panel says that its check judges only the plan's measures
    and names the others. Neither is said where the points carry only the goal's measures. Made up."""
    kpis = {"wait": {"label": "Waiting time"}}
    out = _render({"kept": _kept(), "two": _two()}, kept={"kpis": kpis})
    traded = "The curve is on total cost and items picked; waiting time is shown, not traded."
    assert traded in _words(out["kept"]["view"])
    assert out["kept"]["view"].index("shown, not traded") < out["kept"]["view"].index('class="tc-table"'), "the table's intro"
    assert "shown, not traded" not in _words(out["two"]["view"])
    small = _render({"small": _kept()}, phone=True, small={"kpis": kpis})
    assert traded in _words(small["small"]["view"]), "on a phone too"
    script = """
      A["tradeoff-pick"](el("g1-c1")).then(function () { out.panel = tab(); done(); });"""
    kept = _panel(script, doc=_kept(), get=[_plan()], kpis=kpis)
    plain = _panel(script, get=[_plan()])
    said = _words(_between(kept["out"]["panel"], 'data-slot="tradeoff-pick"'))
    assert "The check judges only these measures; waiting time is not part of it." in said
    assert "not part of it" not in _words(_between(plain["out"]["panel"], 'data-slot="tradeoff-pick"'))
    for o in (kept, plain):
        _clean(o["out"]["panel"], "panel")
