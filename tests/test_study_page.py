"""The Study page drawn under node from the documents the app gives of the made-up studies (`study_documents`), in every
state: what it says, and that it draws. What the page's source says is in `test_app_page.py`."""

from __future__ import annotations

import copy
import html
import json
import re
from typing import Any

import pytest

from test_app_page import _study

pytestmark = pytest.mark.slow

LIVE = ("running", "quiet", "silent", "queued", "check", "ai-running", "per-group")
DRAW = """
  /** A study's documents on the page, as `render` and `load` put them there. */
  function open(d, view) {
    S.st = {slug: "t", run: d.status.run, group: "", view: view || "overview", chosen: null, doc: d.study, h: d.harness, status: d.status,
            tries: d.tries, results: d.results};
    if (d.tries && d.tries.cases) EK.caseNames(d.tries.cases);
    if (d.results && d.results.best_id && d.status.phase !== "search") S.st.chosen = d.results.best_id;
  }
"""


def _words(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", markup))).strip()


def _drawn(documents: dict[str, Any]) -> dict[str, Any]:
    """`{state: {"wide" | "phone": {"head", "strip", "compact", "keys", "views": {tab: markup}}}}`."""
    return _study(DRAW, f"var docs = {json.dumps(documents)};", """
      var out = {};
      Object.keys(docs).forEach(function (state) {
        out[state] = {};
        [["wide", false], ["phone", true]].forEach(function (w) {
          phone(w[1]);
          open(docs[state]);
          var views = {};
          S.viewKeys().forEach(function (k) { S.st.view = k; views[k] = String(S.viewHtml(k)) + String(S.chipHtml()); });
          out[state][w[0]] = {head: String(S.header()), strip: String(S.statusStrip()), compact: String(S.compactStrip()),
                              tabs: String(S.tabsHtml()), keys: S.viewKeys(), views: views};
        });
      });
      process.stdout.write(JSON.stringify(out));""")


@pytest.fixture(scope="module")
def drawn(study_documents):
    return _drawn(study_documents)


def _all(page: dict[str, Any]) -> dict[str, str]:
    return {"head": page["head"], "strip": page["strip"], "compact": page["compact"], "tabs": page["tabs"], **page["views"]}


def _before_3a(documents: dict[str, Any]) -> dict[str, Any]:
    """The documents as they were before stage 3a: none of its keys."""
    old = copy.deepcopy(documents)
    for d in old.values():
        status, results, tries = d["status"], d["results"], d["tries"]
        for key in ("stage", "life", "eta", "in_flight", "runs", "timeline", "kept", "ran", "stopping"):
            status.pop(key, None)
        for key in ("started", "ended", "now_s", "started_at", "ended_at", "left_s", "used_s"):
            (status.get("time") or {}).pop(key, None)
        (status.get("rounds") or {}).pop("current", None)
        for key in ("found", "steps"):
            (status.get("best") or {}).pop(key, None)
        for key in ("measure", "numbers_from", "found", "near", "measures", "check", "why_not_search", "unchanged"):
            (results or {}).pop(key, None)
        for c in (tries or {}).get("combinations") or []:
            c.pop("change_pct", None)
            c.pop("end_s", None)
        (tries or {}).pop("best_line", None)
    return old


def test_every_tab_of_every_study_draws(drawn):
    """Every state, every tab, on a desktop and a phone: nothing on it is a value that was not there."""
    for state, sizes in drawn.items():
        for size, page in sizes.items():
            for part, markup in _all(page).items():
                for wrong in ("undefined", "NaN", "[object", ">null<"):
                    assert wrong not in markup, (state, size, part, markup[max(0, markup.index(wrong) - 200):][:300])
            assert all(_words(v) for k, v in page["views"].items()), (state, size, "an empty tab")


def test_documents_without_the_new_keys_draw(study_documents):
    for state, sizes in _drawn(_before_3a(study_documents)).items():
        for size, page in sizes.items():
            for part, markup in _all(page).items():
                for wrong in ("undefined", "NaN", "[object", ">null<"):
                    assert wrong not in markup, (state, size, part, markup[max(0, markup.index(wrong) - 200):][:300])


def test_the_tabs_of_every_study(drawn):
    keys = {state: " ".join(sizes["wide"]["keys"]) for state, sizes in drawn.items()}
    assert keys["levels"] == "overview settings cases run tradeoff" and keys["ai-running"] == "overview settings cases run ai"
    assert keys["code"] == "overview code cases run ai" and keys["bakeoff"] == "overview code cases run"
    for state in set(keys) - {"levels", "ai-running", "code", "bakeoff"}:
        assert keys[state] == "overview settings cases run", state


def test_the_compact_strip_says_the_whole_strips_headline(drawn, study_documents):
    """The state word and the headline of the whole strip: the verdict's line whole on a desktop; live, best so far with
    Not checked yet (the whole strip's readout, in the same words), and never *use* or *better*."""
    for state, sizes in drawn.items():
        compact, whole = _words(sizes["wide"]["compact"]), _words(sizes["wide"]["strip"])
        line = (study_documents[state]["results"] or {}).get("final", {}).get("line")
        if study_documents[state]["status"]["phase"] == "done":
            assert line and re.sub(r"\s", "", line) in re.sub(r"\s", "", compact), state
        word, head = (_words(re.search(p, sizes["wide"]["compact"], re.S)[1]) for p in (r'<span class="type-label[^>]*>(.*?)</span>', r'<p class="compact-head">(.*?)</p>'))
        assert word.split(" · ")[0] in whole and head.replace("so far:", "so far").lower() in whole.lower(), (state, word, head, whole)
        acts = re.findall(r'data-act="([^"]+)"', sizes["wide"]["compact"])
        assert acts == (["stop"] if state in LIVE else ["save-settings"] if state in ("use", "levels") else []), (state, acts)
        if state in LIVE:
            for size in ("wide", "phone"):
                said = _words(sizes[size]["compact"]).lower()
                assert "better" not in said and "use it" not in said, (state, said)
    assert "Not checked yet" in drawn["running"]["wide"]["compact"] and "pulse" in drawn["running"]["wide"]["compact"]


def test_on_a_phone_a_decision_is_its_word_and_the_verdicts_two_figures(drawn, study_documents):
    for state, figures in {"use": "3.4 % lower · about 98 %", "keep": "1.3 % lower · about 91 %", "worse": "1.9 % higher · about 1 %",
                           "single": "4.7 % lower", "levels": "", "code": "3.1 % lower · almost certain"}.items():
        said = _words(drawn[state]["phone"]["compact"])
        final = study_documents[state]["results"]["final"]
        assert said.endswith("The answer") and final["line"][:20] not in said, (state, said)
        assert figures in said if figures else "%" not in said, (state, said)
        word = {"use": "Use it", "keep": "Keep", "worse": "Worse", "single": "No answer"}[study_documents[state]["results"]["final"]["decision"] or state]
        assert said.startswith(word + " ") and "final check" not in said, (state, said)
    for state in ("running", "failed", "stopped", "gone"):
        assert "The answer" not in drawn[state]["phone"]["compact"], state


def test_overview_and_the_run_hold_what_the_page_had(drawn):
    """Nothing of the page goes missing: the plot, the hand-over and What next on Overview, Details on The run."""
    for state in ("use", "keep", "worse", "single", "levels"):
        views = {k: _words(v) for k, v in drawn[state]["wide"]["views"].items()}
        assert 'data-plot="tries"' in drawn[state]["wide"]["views"]["overview"]
        for said in ("eligible best so far", "Copy a summary", "Open the report", "Save the study as zip", "What next", "Compare with…"):
            assert said in views["overview"], (state, said)
        for said in ("Time per case", "Held-back cases", "Cases it learned from", "Every measure"):
            assert said in views["run"], (state, said)
    assert "Settings to use" in drawn["use"]["wide"]["views"]["overview"]
    assert "Settings to keep" in drawn["keep"]["wide"]["views"]["overview"]
    assert "Nothing to change: keep" in drawn["keep"]["wide"]["views"]["overview"]
    assert "What went wrong" in drawn["running"]["wide"]["views"]["run"]
    assert "Per kind of case" in drawn["per-group"]["wide"]["views"]["overview"]
    assert "The code change to use" in drawn["code"]["wide"]["views"]["overview"]


def test_the_header_says_the_dates_and_the_goal_of_every_study(drawn, study_documents):
    for state, sizes in drawn.items():
        said, time = _words(sizes["wide"]["head"]), study_documents[state]["status"]["time"]
        if study_documents[state]["status"].get("group"):
            assert re.match(r"Study · started \S", said) and " to " not in said.split("Tours")[0], (state, said)
        elif time["ended"]:
            assert f"Study · {time['started']} to {time['ended']} " in said, (state, said)
        elif time["started"]:
            assert f"Study · started {time['started']} " in said, (state, said)
        assert "goal: lower tour length" in said, (state, said)


# ---------------------------------------------------------------------------
# the live strip
# ---------------------------------------------------------------------------

def _strips(documents: dict[str, Any], *, phone: bool = False, open_notes: str = "") -> dict[str, dict[str, Any]]:
    """`{state: {"strip", "compact", "said", "x"}}`: each document's whole strip, compact strip, spoken line and parts."""
    return _study(DRAW, f"var docs = {json.dumps(documents)}, notes = {json.dumps({open_notes: True} if open_notes else {})};",
                  f"phone({json.dumps(phone)}); window.innerWidth = {390 if phone else 1280};", """
      var out = {};
      Object.keys(docs).forEach(function (k) {
        open(docs[k]);
        S.st.openNotes = notes;
        out[k] = {strip: String(S.statusStrip()), compact: String(S.compactStrip()), said: S.said(), x: S.strip()};
      });
      process.stdout.write(JSON.stringify(out));""")


def _changed(document: dict[str, Any], **status: Any) -> dict[str, Any]:
    """A copy of a study's documents with other values in its status document."""
    d = copy.deepcopy(document)
    for key, value in status.items():
        was = d["status"].get(key)
        d["status"][key] = {**was, **value} if isinstance(value, dict) and isinstance(was, dict) else value
    return d


def _reads(strip: str) -> dict[str, str]:
    """`{label: what it says}` of a strip's readouts, in their order."""
    out = {}
    for block in strip.split('<div class="read">')[1:]:
        label = re.search(r"<dt[^>]*>(.*?)</dt>", block)
        out[_words(label[1])] = _words(block[label.end():block.index("</dd>")])
    return out


def _acts(strip: str) -> list[str]:
    return [a for a in re.findall(r'data-act="([^"]+)"', strip) if a != "note"]


def test_a_queued_strip_says_after_what_it_starts_and_how_long_it_takes(study_documents):
    got = _strips({"queued": study_documents["queued"], "turn": _changed(study_documents["queued"], sentence="Waiting.")})
    strip = got["queued"]["strip"]
    reads = _reads(strip)
    assert _words(strip).startswith("Queued ") and list(reads) == ["Starts", "Takes"]
    assert reads["Starts"] == "after Tours of the northern depots It starts by itself. You can close this page."
    assert reads["Takes"] == "About 18 h once it starts"
    assert "Remove from queue" in strip and _acts(strip) == ["stop"] and 'class="tl' not in strip
    assert _reads(got["turn"]["strip"])["Starts"].startswith("when its turn comes ")


def test_a_starting_strip_says_what_it_measures_and_what_comes_then(study_documents):
    running = study_documents["running"]
    first = [{"round": 0, "start_s": 0.1, "end_s": 1800.0, "state": "running", "runs_done": None, "runs_planned": None},
             {"check": True, "start_s": 1800.0, "end_s": 9000.0, "state": "planned", "runs_done": None, "runs_planned": None}]
    eta = {"spread_s": None, "from_s": None, "to_s": None, "basis": "plan", "basis_words": "From the plan: no round has finished yet."}
    starting = _changed(running, phase="starting", rounds={"done": 0, "current": None}, timeline=first, stage=None, eta=eta,
                        now="Getting ready: preparing the runs.")
    got = _strips({"starting": starting, "at_start": _changed(running, rounds={"done": 0, "current": 0}, timeline=first, eta=eta)})
    reads = _reads(got["starting"]["strip"])
    assert _words(got["starting"]["strip"]).startswith("Starting ") and _acts(got["starting"]["strip"]) == ["stop"]
    assert reads["Now"] == "Measuring today’s settings Then 14 rounds and the final check"
    assert reads["Ends"].startswith("about " + running["status"]["eta"]["words"])
    unknown = _changed(starting, eta={k: None for k in eta}, time={"left": "", "finish_at": None})
    unknown["status"]["eta"]["words"] = None
    assert _reads(_strips({"u": unknown})["u"]["strip"])["Takes"] == "About 18 h", "no end yet: the study's hours"
    stage = running["status"]["stage"]
    assert _reads(got["at_start"]["strip"])["Now"] == f"Starting point {stage['runs_done']} of {stage['runs_planned']} runs done · on 12 cases", \
        "measured within the search: never round 0 of 14"


def test_a_searching_strip_says_now_left_ends_and_best_so_far(study_documents):
    d = study_documents["running"]["status"]
    strip = _strips({"r": study_documents["running"]})["r"]["strip"]
    reads = _reads(strip)
    assert _words(strip).startswith(f"Searching {d['life']['words']} Stop ") and _acts(strip) == ["stop"]
    assert list(reads) == ["Now", "Left", "Ends", "Best so far"]
    assert reads["Now"] == f"Round 6 of 14 {d['stage']['runs_done']} of 48 runs done · on 12 cases"
    assert reads["Left"] == f"{d['time']['left']} {d['time']['used']} used · check included"
    assert reads["Ends"].startswith(f"{d['eta']['words']} give or take 3 h 41 min")
    assert reads["Best so far"] == "2.5 % lower tour length, on cases it learned from Not checked yet"
    assert "best so far · " + d["best"]["found"]["words"] in strip, "on the timeline, where there is room right of now"
    assert d["pace"]["line"] in _words(strip[strip.index('class="tl'):]), "the facts under the timeline"
    assert "pulse" in strip and "aria-live" not in strip


def test_searching_again_and_the_ais_writing_are_the_state_word(study_documents):
    ai = study_documents["ai-running"]["status"]
    got = _strips({"ai": study_documents["ai-running"], "again": _changed(study_documents["running"], sentence="Searching again, after a restart."),
                   "ready": _changed(study_documents["running"], stage=None, now="Getting ready: preparing the runs.")})
    assert ai["now"].startswith("Writing changes: ") and _words(got["ai"]["strip"]).startswith(ai["now"].rstrip(".") + " ")
    assert _reads(got["ai"]["strip"])["Now"] == "Round 5 of 14" and ai["spent"]["line"] in _words(got["ai"]["strip"])
    assert got["ai"]["said"].startswith("Writing changes. "), "not every change is spoken"
    assert _words(got["again"]["strip"]).startswith("Searching again ")
    assert _reads(got["ready"]["strip"])["Now"] == "Round 6 of 14 Getting ready: preparing the runs"


def test_a_round_beyond_the_planned_ones_is_not_of_them(study_documents):
    got = _strips({"late": _changed(study_documents["running"], rounds={"current": 15, "done": 14}),
                   "none": _changed(study_documents["running"], rounds={"current": None, "done": 5}, stage=None, now="")})
    assert _reads(got["late"]["strip"])["Now"].startswith("Round 15 ") and "of 14" not in got["late"]["strip"]
    assert _reads(got["none"]["strip"])["Now"] == "After round 5"


def test_before_there_is_a_best_it_says_nothing_yet(study_documents):
    none = _changed(study_documents["running"], best={"pct": None, "id": None, "says": None, "found": None, "steps": []})
    got = _strips({"none": none})["none"]
    assert _reads(got["strip"])["Best so far"] == "Nothing yet" and "Not checked yet" not in got["strip"]
    assert "Best so far: nothing yet" in _words(got["compact"]) and "tl-rider" not in got["strip"]


def test_a_final_check_says_its_runs_and_its_range_so_far(study_documents):
    d, so_far = study_documents["check"]["status"], study_documents["check"]["tries"]["check"]
    strip = _strips({"c": study_documents["check"]})["c"]["strip"]
    words, reads = _words(strip), _reads(strip)
    assert words.startswith(f"Final check {d['life']['words']} Stop the check ") and _acts(strip) == ["stop"]
    assert list(reads) == ["Now", "Left", "Ends", "Answer"] and reads["Answer"] == "No answer yet"
    assert reads["Now"] == f"{d['stage']['runs_done']} of {d['stage']['runs_planned']} runs adding runs on 5 held-back cases"
    band = _words(strip[strip.index("range-band"):])
    for end in (*so_far["range90"], so_far["mean"]):
        assert f"{end:.1f} % lower" in band, end
    assert "today" in band and "So far, on held-back cases" in words and "interval-strip" not in strip
    assert strip.index('class="tl') < strip.index("range-band")


def test_the_range_so_far_is_in_the_direction_of_the_measure_that_decides(study_documents):
    d = copy.deepcopy(study_documents["check"])
    d["results"]["measure"] = {**d["results"]["measure"], "direction": "higher", "says": "share on time"}
    d["tries"]["check"].update(mean=0.5, range90=[-0.4, 1.4])
    strip = _strips({"c": d})["c"]["strip"]
    band = strip[strip.index("range-band"):]
    assert "0.4 % lower" in _words(band) and "1.4 % higher" in _words(band) and "higher share on time" in _words(band)
    assert re.search(r'is-losing"[^>]*>0.4 % lower', band), "the end on the losing side is marked"
    assert "is-losing" not in _strips({"c": study_documents["check"]})["c"]["strip"], "a range that does not cross today has none"


def test_a_strip_stopped_by_you_says_where_it_ended_and_what_is_kept(study_documents):
    d = study_documents["stopped"]
    in_check = copy.deepcopy(d["status"]["timeline"])
    in_check[-1]["state"] = "cut"
    got = _strips({"stopped": d, "check": _changed(d, timeline=in_check),
                   "between": _changed(d, timeline=[s for s in d["status"]["timeline"] if s["state"] == "done"])})
    strip, reads = got["stopped"]["strip"], _reads(got["stopped"]["strip"])
    assert _words(strip).startswith("Stopped by you ") and _acts(strip) == ["check", "resume"]
    assert reads["Ended in"] == f"Round 7 stopped at {d['status']['ran']['used']}", "what it ran, not the time until someone looked"
    assert reads["Kept"] == "6 rounds 64 combinations"
    assert reads["Best so far"] == "3.2 % lower tour length, on cases it learned from Not checked yet"
    assert "best so far · found in round 6" in strip
    assert _reads(got["check"]["strip"])["Ended in"].startswith("The final check ")
    assert _reads(got["between"]["strip"])["Ended"].startswith("After round 6 ")


def test_a_stopped_final_check_keeps_its_range_and_its_button(study_documents):
    """Its run is `stopped` (not `done`) with the check's own state: the strip had lost its range and its button."""
    d = _changed(study_documents["check"], phase="stopped", stage=None, can_check=True)
    d["status"]["timeline"][-1]["state"] = "cut"
    d["results"]["final"] = {"state": "stopped", "line": "The final check was stopped before it finished.", "advice": "Continue it."}
    runs, planned = (d["status"]["timeline"][-1][k] for k in ("runs_done", "runs_planned"))
    unplanned = copy.deepcopy(d)
    unplanned["status"]["timeline"][-1]["runs_planned"] = None
    got = _strips({"s": d, "cannot": _changed(d, can_check=False), "unplanned": unplanned})
    words = _words(got["s"]["strip"])
    assert words.startswith(f"Final check stopped · {runs} of {planned} runs The final check was stopped before it finished. Continue it.")
    assert "range-band" in got["s"]["strip"] and "So far, on the final check · 90 % range" in words and _acts(got["s"]["strip"]) == ["check"]
    assert _acts(got["cannot"]["strip"]) == []
    assert f"final check {runs} of {planned} runs" in got["s"]["strip"] and _words(got["unplanned"]["strip"]).startswith(f"Final check stopped · {runs} runs ")
    assert ", final check" not in got["unplanned"]["strip"], "no fill without a planned number"


def test_an_error_of_thirty_lines_is_shown_whole(study_documents):
    failed = study_documents["failed"]
    error = "\n".join(f"line {i} of the trace: C:/runs/{'x' * 60}/{i}.py" for i in range(1, 31))
    got = _strips({"f": failed, "long": _changed(failed, error=error)})
    assert html.unescape(failed["status"]["error"]) in html.unescape(got["f"]["strip"])
    block = re.search(r'<pre class="strip-error">(.*?)</pre>', got["long"]["strip"], re.S)
    assert html.unescape(block[1]) == error and "<dl" not in got["long"]["strip"], "whole, in place of the readouts"
    said = _words(got["f"]["strip"])
    assert said.startswith(f"Stopped by an error stopped at {failed['status']['ran']['used']} The study stopped in round 5 ")
    assert _acts(got["f"]["strip"]) == ["resume", "restart"] and error.split("\n")[0] not in got["long"]["compact"]


def test_before_the_second_round_the_end_says_about_and_draws_no_band(study_documents):
    d = study_documents["running"]
    got = _strips({"first": _changed(d, eta={"spread_s": None, "from_s": None, "to_s": None}), "later": d})
    ends = _reads(got["first"]["strip"])["Ends"]
    assert ends.startswith("about " + d["status"]["eta"]["words"]) and "give or take" not in got["first"]["strip"]
    assert "tl-band" not in got["first"]["strip"] and "±" not in got["first"]["strip"] and "tl-end" in got["first"]["strip"]
    assert "about" not in _reads(got["later"]["strip"])["Ends"] and "tl-band" in got["later"]["strip"]


def test_the_progress_line_never_gives_way_to_when_it_was_found(study_documents):
    for state in ("running", "quiet", "ai-running"):
        d = study_documents[state]
        for phone in (False, True):
            got = _strips({state: d}, phone=phone)[state]
            assert _reads(got["strip"])["Now"].startswith(f"Round {d['status']['rounds']['current']} of 14")
            assert d["status"]["best"]["found"]["words"] in _words(got["strip"]), (state, phone)
            assert got["x"]["sub"] == d["status"]["now"], "the companion too"


def test_the_band_is_as_wide_as_give_or_take(study_documents):
    d = study_documents["running"]["status"]
    strip = _strips({"r": study_documents["running"]})["r"]["strip"]
    end = d["eta"]["to_s"]
    left, width = (float(x) for x in re.search(r'class="tl-band" style="left:([\d.]+)%;width:([\d.]+)%', strip).groups())
    assert left == pytest.approx(100 * d["eta"]["from_s"] / end, abs=0.02)
    assert width == pytest.approx(100 * 2 * d["eta"]["spread_s"] / end, abs=0.02)
    now = float(re.search(r'class="tl-now" style="left:([\d.]+)%', strip)[1])
    assert now == pytest.approx(100 * d["time"]["now_s"] / end, abs=0.02)
    fill = float(re.search(r'is-running"[^>]*><i style="width:([\d.]+)%', strip)[1])
    assert fill == pytest.approx(100 * d["stage"]["runs_done"] / d["stage"]["runs_planned"], abs=0.02)


def test_a_strip_without_the_new_keys_has_no_undefined_on_it(study_documents):
    old = _before_3a(study_documents)
    for phone in (False, True):
        for state, got in _strips(old, phone=phone).items():
            for part in ("strip", "compact", "said"):
                for wrong in ("undefined", "NaN", "[object", "null"):
                    assert wrong not in got[part], (state, part, wrong)
    reads = _reads(_strips({"r": old["running"]})["r"]["strip"])
    assert reads["Now"].startswith("After round 5 Round 6: 4 combinations on 12 cases"), reads
    assert reads["Ends"] == "about " + old["running"]["status"]["time"]["finish_at"]


def test_nothing_on_a_live_strip_says_use_or_better(study_documents):
    for phone in (False, True):
        for state, got in _strips({s: study_documents[s] for s in LIVE}, phone=phone, open_notes="eta").items():
            for part in ("strip", "compact", "said"):
                words = _words(got[part]).lower()
                assert not re.search(r"\b(use|better|worse)\b", words), (state, part, words)
            if state in ("running", "quiet", "ai-running", "per-group"):
                assert "Not checked yet" in got["strip"] and "on cases it learned from" in _words(got["strip"])


def test_on_a_phone_ends_is_the_largest_and_best_so_far_is_under_the_timeline(study_documents):
    strip = _strips({"r": study_documents["running"]}, phone=True)["r"]["strip"]
    assert list(_reads(strip)) == ["Ends", "Now", "Left", "Best so far"]
    hero = strip[strip.index("is-hero"):strip.index("is-pair")]
    assert "Ends" in hero and "Now" not in hero
    line = strip[strip.index('class="tl'):strip.index("Best so far</dt>")]
    assert strip.index("is-pair") < strip.index('class="tl') and not re.search(r'class="tl-seg[^>]*>\d', line), "no numbers in the segments"
    assert "flat since round 4" in _reads(strip)["Best so far"]


def test_the_note_of_the_end_opens_where_it_is(study_documents):
    d = study_documents["running"]
    shut, opened = (html.unescape(_strips({"r": d}, open_notes=n)["r"]["strip"]) for n in ("", "eta"))
    words = d["status"]["eta"]["basis_words"]
    assert words not in shut and words in opened and 'data-act="note" data-arg="eta"' in shut
    assert 'aria-expanded="false"' in shut and 'aria-expanded="true"' in opened


def test_stopping_is_the_state_word_and_stop_cannot_be_pressed_again(study_documents):
    for state, got in _strips({s: _changed(study_documents[s], stopping=True) for s in ("running", "check", "ai-running")}).items():
        assert _words(got["strip"]).startswith("Stopping ") and got["said"].startswith("Stopping. "), state
        for part in ("strip", "compact"):
            button = re.search(r'<button[^>]*data-act="stop"[^>]*>', got[part])[0]
            assert 'aria-disabled="true"' in button and " disabled" not in button, (state, part, "a disabled button loses the focus")


def test_the_spoken_line_changes_with_the_state_and_the_headline_only(study_documents):
    d = study_documents["running"]
    later = _changed(d, time={"left": "1 min", "used": "9 h"}, life={"words": "last run done 2 s ago"}, stage={"runs_done": 40},
                     now="Round 6: 4 combinations on 12 cases, 40 of 48 runs done.")
    got = _strips({"a": d, "b": later, "best": _changed(d, best={"pct": 4.0, "says": "4.0 % lower tour length"})})
    assert got["a"]["said"] == got["b"]["said"] == "Searching. Best so far: 2.5 % lower tour length, on cases it learned from. Not checked yet"
    assert got["best"]["said"] != got["a"]["said"] and got["a"]["strip"] != got["b"]["strip"]


def test_a_kind_of_case_that_has_ended_says_so_while_the_run_goes_on(study_documents):
    d = study_documents["per-group"]
    ended = _changed(d, rounds={"done": 4, "planned": 4, "current": None}, stage=None, now="", eta={k: None for k in d["status"]["eta"]},
                     time={"left": "", "left_s": None, "ended": "Sun 20:20"}, group={"name": "compact", "phase": "done"})
    got = _strips({"g": ended, "live": d})
    reads = _reads(got["g"]["strip"])
    assert reads["Now"] == "Done this kind of case, Sun 20:20; the run goes on"
    assert "best so far" not in got["g"]["strip"].lower() and "Not checked yet" not in got["g"]["strip"], "it was checked: its answer is in the list"
    assert _reads(got["live"]["strip"])["Now"].startswith("Round 3 of 4 ")


def test_the_strip_of_a_bakeoff_keeps_its_words(study_documents):
    d = study_documents["bakeoff"]
    check = _changed(study_documents["check"], bakeoff_refs=["a", "b", "c"], rounds={"done": 0, "planned": 0, "current": None},
                     timeline=[{"check": True, "start_s": 0.0, "end_s": 9000.0, "state": "running", "runs_done": 33, "runs_planned": 160}])
    ended = {p: _changed(d, phase=p, error="no such branch", can_resume=False) for p in ("failed", "stopped")}
    for x in ended.values():
        x["results"] = None
    got = _strips({"check": check, **ended})
    assert _words(got["check"]["strip"]).startswith("Comparing branches ")
    assert "Running the starting point and 3 branches on 5 held-back cases" in _words(got["check"]["strip"])
    for state in ended:
        assert "The branches were not compared" in _words(got[state]["strip"]) and "branches" in _acts(got[state]["strip"]), state
        assert f"stopped at {d['status']['time']['used']}" in got[state]["strip"], state


def test_while_one_kind_of_case_is_checked_the_others_say_their_own_state(study_documents):
    """The run's phase is `check`: a kind that has its answer, or has not begun, is not the final check that runs."""
    d, so_far = study_documents["per-group"], study_documents["check"]["tries"]["check"]
    done = {"round": 4, "start_s": 100.0, "end_s": 900.0, "state": "done", "runs_done": 33, "runs_planned": 33}
    check = {"check": True, "start_s": 900.0, "end_s": 1000.0, "state": "done", "runs_done": 30, "runs_planned": 30}
    common = dict(phase="check", stage=None, eta={k: None for k in d["status"]["eta"]}, sentence="Checking the best of a kind of case.")
    over = _changed(d, **common, rounds={"done": 4, "planned": 4, "current": None}, timeline=[done, check], time={"left": "", "ended": "Sun 20:20"},
                    group={"name": "compact", "phase": "done", "current": "long-haul"})
    over["tries"] = {**over["tries"], "check": so_far}
    # A kind that has not begun has the run's own phase, and the check of no search (`jobs.status`).
    waits = _changed(d, **common, rounds={"done": 0, "planned": 0, "current": None}, life={"words": ""}, time={"left": "0 s", "used": "12 h 42 min"},
                     best={"pct": None, "found": None, "steps": []}, timeline=[{**check, "start_s": 0.0, "end_s": 0.0, "state": "running", "runs_done": None, "runs_planned": None}],
                     group={"name": "scattered", "phase": "check", "current": "long-haul"})
    planned = [{"check": True, "start_s": 0.0, "end_s": None, "state": "planned", "runs_done": None, "runs_planned": None}]
    searching = _changed(waits, phase="search", timeline=planned, group={"phase": "search"}, now="Getting ready: preparing the runs.")
    got = _strips({"over": over, "waits": waits, "searching": searching, "current": _changed(waits, group={"name": "long-haul"})})
    words = _words(got["over"]["strip"])
    assert words.startswith("Done Stop the check Now Done this kind of case, Sun 20:20; the run goes on") and "pulse" not in got["over"]["strip"]
    for wrong in ("No answer yet", "adding runs", "range-band", "30 of", "check included"):
        assert wrong not in got["over"]["strip"], wrong
    for key in ("waits", "searching"):
        strip = got[key]["strip"]
        assert _words(strip).startswith("Waits for its turn the run is on long-haul Stop"), key
        assert "<dl" not in strip and 'class="tl' not in strip and "pulse" not in strip and "No answer" not in strip, key
        assert got[key]["said"] == "Waits for its turn. This kind of case has not begun" and "has not begun" in got[key]["compact"], key
    assert _acts(got["waits"]["strip"]) == ["stop"] and _words(got["current"]["strip"]).startswith("Final check ")


def test_a_run_that_starts_again_does_not_measure_the_starting_point(study_documents):
    d = _changed(study_documents["running"], phase="starting", rounds={"current": None}, stage=None, now="Getting ready: preparing the runs.")
    got = _strips({"d": d, "fresh": _changed(study_documents["running"], rounds={"done": 0, "current": None}, stage=None, now="Getting ready: preparing the runs.")})
    assert _reads(got["d"]["strip"])["Now"] == "Getting ready Goes on after round 5" and "Measuring" not in got["d"]["strip"] + got["d"]["compact"]
    assert _reads(got["fresh"]["strip"])["Now"] == "Getting ready preparing the runs", "said once"


def test_the_best_so_far_is_the_status_documents_words_everywhere(study_documents):
    d = study_documents["running"]
    got = _strips({"says": _changed(d, best={"pct": 2.55, "says": "2.6 % lower tour length"}), "old": _changed(d, best={"pct": 2.5392, "says": None}),
                   "levels": _changed(d, best={"pct": -0.2, "says": None})})
    assert _reads(got["says"]["strip"])["Best so far"].startswith("2.6 % lower tour length, on cases it learned from")
    assert "Best so far: 2.6 % lower tour length" in _words(got["says"]["compact"])
    assert _reads(got["old"]["strip"])["Best so far"].startswith("2.5 % lower tour length, on cases")
    assert "Best so far" not in _reads(got["levels"]["strip"]) and "nothing yet" not in (got["levels"]["strip"] + got["levels"]["compact"]).lower(), \
        "goals in order of importance: there is a best, and no figure of it on the first goal"


def test_the_final_check_is_said_to_pepper_in_a_sentence_and_left_counts_no_check(study_documents):
    got = _strips({"c": study_documents["check"]})["c"]
    assert got["x"]["sub"] == "Adding runs on 5 held-back cases." and "check included" not in got["strip"]
