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
        assert word.split(" · ")[0] in whole, (state, word, whole)
        if state != "quiet":  # its headline stays the running one's; the whole strip says how long it is quiet in that place
            assert head.replace("so far:", "so far").lower() in whole.lower(), (state, head, whole)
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
    assert _acts(got["cannot"]["strip"]) == ["restart"]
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
            if not (state == "quiet" and phone):  # no best among its readouts, and no room for it on the timeline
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
            if state in ("running", "ai-running", "per-group"):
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


# ---------------------------------------------------------------------------
# when nothing has moved: `life.note`
# ---------------------------------------------------------------------------

NOTES = ("quiet", "silent", "gone")


def _buttons(strip: str) -> list[str]:
    """What the strip's buttons say, in their order, its notes apart."""
    return [_words(b) for b in re.findall(r'<button[^>]*data-act="(?!note)[^>]*>.*?</button>', strip, re.S)]


def _in_check(document: dict[str, Any], note: str, **life: Any) -> dict[str, Any]:
    """The study whose final check runs, with another note."""
    return _changed(document, life={"note": note, **life})


def _gone_in_check(document: dict[str, Any], **status: Any) -> dict[str, Any]:
    d = _changed(document, **{"phase": "failed", "stage": None, "error": "the run's process ended without finishing", "can_check": True,
                              "can_resume": False, "life": {"note": "gone", "ended": "Mon 04:12", "words": "last report 04:12"},
                              "eta": {k: None for k in document["status"]["eta"]}, **status})
    d["status"]["timeline"][-1]["state"] = "cut"
    return d


def test_the_strip_is_chosen_by_the_note_alone(study_documents):
    """The same document with another note is another strip; its other figures may say what they like."""
    d = study_documents["running"]
    life = {"quiet_s": 99999.0, "typical_run_s": 1.0, "over_limit_s": 9999.0, "over_limit_of_s": 300.0, "silent_s": 99999.0}
    got = _strips({note: _changed(d, life={**life, "note": note}) for note in ("ok", *NOTES)})
    assert _words(got["ok"]["strip"]).startswith("Searching last run done") and "pulse" in got["ok"]["strip"]
    assert _words(got["quiet"]["strip"]).startswith("Searching · quiet, and that is fine ")
    assert _words(got["silent"]["strip"]).startswith("No sign of life · ") and _words(got["gone"]["strip"]).startswith("Stopped without finishing ")
    tints = [[c for c in ("is-silent", "is-gone") if c in got[n]["strip"]] for n in ("ok", *NOTES)]
    assert tints == [[], [], ["is-silent"], ["is-gone"]]


def test_a_quiet_strip_says_for_how_long_and_what_the_longest_run_has_left(study_documents):
    d = study_documents["quiet"]["status"]
    got = _strips({"q": study_documents["quiet"]})["q"]
    strip, reads = got["strip"], _reads(got["strip"])
    assert _words(strip).startswith("Searching · quiet, and that is fine Stop ") and _acts(strip) == ["stop"]
    assert list(reads) == ["Now", "Quiet for", "Longest run", "Ends"]
    assert reads["Now"].startswith("Round 6 of 14 ") and reads["Ends"].startswith(d["eta"]["words"] + " give or take")
    assert reads["Quiet for"] == "15 min a run usually takes 3 min"
    assert re.fullmatch(r"15:\d\d of 1:08:00 3 runs going · line: usual length", reads["Longest run"])
    fill, usual = (float(x) for x in re.search(r'class="meter".*?width:([\d.]+)%.*?left:([\d.]+)%', strip, re.S).groups())
    longest = d["life"]["longest"]
    assert fill == pytest.approx(100 * longest["running_s"] / longest["timeout_s"], abs=0.01)
    assert usual == pytest.approx(100 * d["life"]["typical_run_s"] / longest["timeout_s"], abs=0.01)
    assert "pulse" not in strip and 'class="calm"' in strip and "tl-gap" not in strip and "tl-cut" not in strip
    assert got["said"].startswith("Searching · quiet, and that is fine. Best so far: 2.5 % lower")


def test_a_quiet_final_check_says_so_and_has_no_answer(study_documents):
    d = study_documents["check"]
    got = _strips({"c": _in_check(d, "quiet"), "b": _changed(_in_check(d, "quiet"), bakeoff_refs=["a", "b"])})
    words = _words(got["c"]["strip"])
    assert words.startswith("Final check · quiet, and that is fine No answer yet Stop the check ")
    assert list(_reads(got["c"]["strip"])) == ["Now", "Quiet for", "Longest run", "Ends"] and _reads(got["c"]["strip"])["Now"].startswith("33 of 80 runs")
    assert "range-band" in got["c"]["strip"], "its range so far, as while it runs"
    assert _words(got["b"]["strip"]).startswith("Comparing branches · quiet, and that is fine ")


def test_a_quiet_strip_leaves_out_what_is_not_known(study_documents):
    d = study_documents["quiet"]
    got = _strips({"none": _changed(d, in_flight=[], life={"typical_run_s": None, "longest": None}),
                   "nolimit": _changed(d, life={"typical_run_s": None, "longest": {"running_s": 290.0, "timeout_s": None}})})
    none, nolimit = _reads(got["none"]["strip"]), _reads(got["nolimit"]["strip"])
    assert list(none) == ["Now", "Quiet for", "Ends"] and none["Quiet for"] == "15 min"
    assert nolimit["Longest run"] == "4:50 3 runs going" and 'class="meter"' not in got["nolimit"]["strip"]


def test_a_silent_strip_says_what_may_be_stuck_and_what_is_kept(study_documents):
    d = study_documents["silent"]["status"]
    got = _strips({"s": study_documents["silent"]})["s"]
    strip, reads = got["strip"], _reads(got["strip"])
    assert _words(strip).startswith(f"No sign of life · {d['life']['words']} It may be stuck in round 6 ")
    assert list(reads) == ["Silent for", "One run", "Ends", "Kept so far"]
    assert reads["Silent for"] == "14 min it reports every 5 s" and reads["One run"] == "7 min past its 8 min limit"
    assert reads["Ends"] == "Not known" and reads["Kept so far"] == "5 rounds 53 combinations"
    assert _buttons(strip) == ["Stop it and continue where it stopped", "Keep waiting"] and _acts(strip) == ["stop-continue", "waiting"]
    assert "pulse" not in strip and "is-silent" in strip and "tone-warning" in strip
    assert got["said"] == f"No sign of life · {d['life']['words']}. It may be stuck in round 6"
    assert "tl-end" not in strip and "tl-band" not in strip and "end not known" in strip
    assert d["pace"]["line"] not in strip, "no pace while nothing is heard of it"


def test_a_silent_strip_says_where_it_may_be_stuck(study_documents):
    d, check = study_documents["silent"], study_documents["check"]
    got = _strips({"check": _in_check(check, "silent", words="last report 04:12"),
                   "branches": _changed(_in_check(check, "silent"), bakeoff_refs=["a"], kept=None),
                   "start": _changed(d, rounds={"current": 0, "done": 0}), "between": _changed(d, rounds={"current": None, "done": 5}),
                   "nowhere": _changed(d, rounds={"current": None, "done": 0}),
                   "nothing": _changed(d, life={"words": "", "silent_s": None, "over_limit_s": None, "heartbeat_interval_s": None}, kept=None)})
    titles = {k: _words(re.search(r'<p class="strip-title">(.*?)</p>', v["strip"], re.S)[1]) for k, v in got.items()}
    assert titles == {"check": "It may be stuck in the final check", "branches": "It may be stuck in the comparison",
                      "start": "It may be stuck at the starting point", "between": "It may be stuck after round 5",
                      "nowhere": "It may be stuck", "nothing": "It may be stuck in round 6"}
    assert _words(got["nothing"]["strip"]).startswith("No sign of life It may") and list(_reads(got["nothing"]["strip"])) == ["Ends"]
    assert "range-band" in got["check"]["strip"] and "Kept so far" not in got["branches"]["strip"]


def test_one_run_is_said_only_when_one_is_past_its_limit(study_documents):
    got = _strips({"none": _changed(study_documents["silent"], life={"over_limit_s": None, "over_limit_of_s": None})})
    assert list(_reads(got["none"]["strip"])) == ["Silent for", "Ends", "Kept so far"]


def test_a_silent_run_that_cannot_go_on_by_itself_is_only_stopped(study_documents):
    """Per kind of case, a bake-off, an armed campaign: nothing is asked to continue (decision 14)."""
    d = study_documents["silent"]
    armed, paused = copy.deepcopy(d), copy.deepcopy(d)
    armed["study"]["campaign"], paused["study"]["campaign"] = {"state": "armed"}, {"state": "paused"}
    group = _changed(study_documents["per-group"], life={"note": "silent", "words": "last report 04:12"})
    got = _strips({"armed": armed, "paused": paused, "group": group,
                   "branches": _changed(_in_check(study_documents["check"], "silent"), bakeoff_refs=["a"])})
    assert _acts(got["armed"]["strip"]) == _acts(got["group"]["strip"]) == _acts(got["branches"]["strip"]) == ["stop", "waiting"]
    assert _buttons(got["armed"]["strip"]) == ["Stop", "Keep waiting"] and _buttons(got["branches"]["strip"])[0] == "Stop the check"
    assert _acts(got["paused"]["strip"]) == ["stop-continue", "waiting"]


def test_keep_waiting_folds_the_warning_to_one_line(study_documents):
    out = _study(DRAW, f"var d = {json.dumps(study_documents['silent'])};", """
      open(d);
      function seen() { return String(S.statusStrip()); }
      var got = {whole: seen()};
      S.st.waiting = "silent"; got.folded = seen(); got.compact = String(S.compactStrip());
      S.st.status.stopping = true; got.stopping = seen(); S.st.status.stopping = false;
      S.st.waiting = null; got.shown = seen();
      process.stdout.write(JSON.stringify(got));""")
    words = study_documents["silent"]["status"]["life"]["words"]
    assert _words(out["folded"]) == f"No sign of life · {words} Show" and _acts(out["folded"]) == ["waiting"]
    assert 'aria-expanded="false"' in out["folded"] and "is-silent" in out["folded"] and "<dl" not in out["folded"] and 'class="tl' not in out["folded"]
    assert out["shown"] == out["whole"], "Show brings it back"
    assert _acts(out["compact"]) == ["stop"] and "It may be stuck in round 6" in _words(out["compact"]), "the other tabs' strip stays as it is"
    assert _words(out["stopping"]) == f"Stopping {words} Show"


def test_the_silent_timeline_is_frozen_at_the_last_report(study_documents):
    d = study_documents["silent"]["status"]
    strip = _strips({"s": study_documents["silent"]})["s"]["strip"]
    end = max(t["end_s"] for t in d["timeline"])
    last, now = d["life"]["last_s"], d["time"]["now_s"]
    left, width = (float(x) for x in re.search(r'class="tl-gap" style="left:([\d.]+)%;width:([\d.]+)%', strip).groups())
    assert left == pytest.approx(100 * last / end, abs=0.02) and width == pytest.approx(100 * (now - last) / end, abs=0.02)
    running = next(t for t in d["timeline"] if t["state"] == "running")
    fill = float(re.search(r'is-running"[^>]*><i style="width:([\d.]+)%', strip)[1])
    assert fill == pytest.approx(100 * (last - running["start_s"]) / (running["end_s"] - running["start_s"]), abs=0.02), "filled up to the last report"
    dot = float(re.search(r'class="tl-dot" style="left:([\d.]+)%', strip)[1])
    assert dot == pytest.approx(100 * last / end, abs=0.02), "the best's line ends there too"
    assert ">6<" not in strip[strip.index('class="tl'):], "a number does not read on the hatch"
    labels = re.findall(r'<span class="tl-label[^>]*>([^<]*)</span>', strip)
    assert set(labels) == {d["life"]["words"], "now · 14 min silent", d["time"]["started"], "end not known"}


def test_a_gone_strip_says_where_it_ended_why_and_that_nothing_is_lost(study_documents):
    d = study_documents["gone"]["status"]
    got = _strips({"g": study_documents["gone"]})["g"]
    strip, reads = got["strip"], _reads(got["strip"])
    assert _words(strip).startswith(f"Stopped without finishing · {d['life']['ended']} ") and "The search is no longer running" in _words(strip)
    assert list(reads) == ["Ended in", "Nothing lost", "Best so far"]
    assert reads["Ended in"] == "Round 6 The run's process ended without finishing: it was ended from outside, or the computer restarted."
    assert "The last thing it wrote" not in strip and d["life"]["why"] in html.unescape(strip)
    assert reads["Nothing lost"] == "5 rounds kept 53 combinations"
    assert reads["Best so far"] == f"2.5 % lower tour length, on cases it learned from · {d['best']['found']['words']} Not checked yet"
    assert _buttons(strip) == ["Continue where it stopped", "Start it again"] and _acts(strip) == ["resume", "restart"]
    assert "is-gone" in strip and "tone-critical" in strip and "pulse" not in strip and "It failed" not in strip
    assert got["said"] == f"Stopped without finishing · {d['life']['ended']}. The search is no longer running"
    cut = next(t for t in d["timeline"] if t["state"] == "cut")
    at = float(re.search(r'class="tl-cut" style="left:([\d.]+)%', strip)[1])
    assert at == pytest.approx(100 * cut["end_s"] / max(t["end_s"] for t in d["timeline"]), abs=0.02)
    assert "tl-now" not in strip and "tl-end" not in strip and f"stopped {d['life']['ended']}" in strip and "to come" not in strip


def test_a_gone_final_check_offers_the_check_again(study_documents):
    d = _gone_in_check(study_documents["check"])
    got = _strips({"c": d, "settled": _changed(d, can_resume=True), "both": _changed(study_documents["gone"], can_check=True)})
    assert "The final check is no longer running" in _words(got["c"]["strip"]) and _reads(got["c"]["strip"])["Ended in"].startswith("The final check the run")
    assert _buttons(got["c"]["strip"]) == ["Run the final check now", "Start it again"] and _acts(got["c"]["strip"]) == ["check", "restart"]
    assert _buttons(got["settled"]["strip"]) == ["Run the final check now", "Start it again"], "a check that died is checked, though the search has rounds left"
    assert _buttons(got["both"]["strip"]) == ["Continue where it stopped", "Run the final check now", "Start it again"]
    for key, first in (("settled", "Run the final check now"), ("both", "Continue where it stopped")):
        assert [_words(b) for b in re.findall(r'<button[^>]*btn-primary[^>]*>.*?</button>', got[key]["strip"], re.S)] == [first]


def test_a_gone_run_without_a_cut_round_ended_after_one(study_documents):
    d = study_documents["gone"]
    whole = _changed(d, timeline=[t for t in d["status"]["timeline"] if t["state"] == "done"])
    first = _changed(d, timeline=[], rounds={"done": 0}, kept={"rounds": 0, "combinations": 0}, best={"pct": None, "found": None, "steps": []})
    got = _strips({"whole": whole, "first": first})
    assert _reads(got["whole"]["strip"])["Ended"].startswith("After round 5 The run") and "tl-cut" in got["whole"]["strip"]
    reads = _reads(got["first"]["strip"])
    assert reads["Ended"].startswith("At the start The run")
    assert reads["Kept"] == "0 rounds 0 combinations", "no round is kept, so nothing says that nothing is lost"


def test_a_gone_run_per_kind_of_case_and_a_gone_bakeoff_keep_todays_buttons(study_documents):
    lost = dict(phase="failed", error="the run's process ended without finishing", stage=None, can_resume=False, can_check=False)
    group = _changed(study_documents["per-group"], **lost, life={"note": "gone", "ended": "Mon 04:12"}, group={"phase": "failed"})
    over = _changed(group, group={"name": "compact", "phase": "done"}, life={"ended": "Sun 20:20"}, time={"ended": "Sun 20:20"},
                    timeline=[{"round": 4, "start_s": 0.0, "end_s": 900.0, "state": "done", "runs_done": 33, "runs_planned": 33}])
    waits = _changed(over, group={"name": "scattered", "phase": "failed"}, timeline=[], rounds={"done": 0, "planned": 0}, kept=None)
    branches = _gone_in_check(study_documents["check"], bakeoff_refs=["a", "b"], kept=None, best={"pct": None, "found": None})
    got = _strips({"group": group, "over": over, "waits": waits, "branches": branches, "unnamed": _changed(over, group={"current": None})})
    assert _reads(got["unnamed"]["strip"])["Ended"].startswith("Not known the run") and "kind of case" not in _words(got["unnamed"]["strip"])
    assert _acts(got["group"]["strip"]) == ["restart"] and _acts(got["branches"]["strip"]) == ["restart"]
    assert "The comparison is no longer running" in _words(got["branches"]["strip"]) and list(_reads(got["branches"]["strip"])) == ["Ended in"]
    for key in ("over", "waits"):
        strip = got[key]["strip"]
        assert _words(strip).startswith("Stopped without finishing ") and "Sun 20:20" not in _words(re.sub(r"<div class=\"tl.*", "", strip, flags=re.S)), key
        assert "tl-cut" not in strip and _reads(strip)["Ended in"].startswith("long-haul the run"), key
        assert "Not checked yet" not in strip and "best so far" not in strip.lower(), key


def test_what_went_wrong_keeps_the_long_text_of_a_run_that_is_gone(drawn, study_documents):
    page, d = drawn["gone"]["wide"]["views"]["run"], study_documents["gone"]["status"]
    assert html.unescape(d["error"]) in html.unescape(page[page.index("What went wrong"):])
    assert html.unescape(study_documents["failed"]["status"]["error"]) not in html.unescape(drawn["failed"]["wide"]["views"]["run"]), "its strip has it whole"


def test_a_stopped_strip_with_nothing_to_go_on_with_starts_again(study_documents):
    d = _changed(study_documents["stopped"], can_check=False, can_resume=False)
    got = _strips({"s": d, "b": _changed(d, bakeoff_refs=["a", "b"])})
    assert _buttons(got["s"]["strip"]) == ["Start it again"] and _acts(got["b"]["strip"])[0] == "restart"


def test_while_it_is_continued_the_strip_says_so_and_offers_nothing(study_documents):
    check = _changed(study_documents["check"], phase="stopped", stage=None, can_check=True)
    check["results"]["final"] = {"state": "stopped", "line": "The final check was stopped before it finished.", "advice": "Continue it."}
    docs = {"stopped": study_documents["stopped"], "check": check, "gone": study_documents["gone"], "silent": study_documents["silent"], "failed": study_documents["failed"]}
    got = _study(DRAW, f"var docs = {json.dumps(docs)};", """
      var out = {};
      Object.keys(docs).forEach(function (k) { open(docs[k]); S.st.carrying = true; out[k] = [String(S.statusStrip()), S.said(), String(S.compactStrip())]; });
      process.stdout.write(JSON.stringify(out));""")
    for key in ("stopped", "check", "gone"):
        assert _words(got[key][0]).startswith("Continuing… ") and _acts(got[key][0]) == [] == _acts(got[key][2]), key
        assert got[key][1].startswith("Continuing. "), key
    assert _words(got["silent"][0]).startswith("Stopping ") and 'aria-disabled="true"' in got["silent"][0], "it has not stopped yet"
    assert _words(got["failed"][0]).startswith("Stopped by an error ") and _acts(got["failed"][0]) == ["resume", "restart"]


def test_a_failure_with_a_message_of_its_own_keeps_its_strip(study_documents):
    got = _strips({"f": study_documents["failed"]})["f"]["strip"]
    assert _words(got).startswith("Stopped by an error ") and "is-gone" not in got and "strip-error" in got


def test_an_error_of_thirty_lines_on_a_gone_strip_is_whole(study_documents):
    error = "\n".join(f"line {i} of the trace: C:/runs/{'x' * 60}/{i}.py" for i in range(1, 31))
    for phone in (False, True):
        strip = _strips({"g": _changed(study_documents["gone"], error=error, life={"why": None})}, phone=phone)["g"]["strip"]
        assert error in html.unescape(strip)


def test_the_compact_strip_of_a_still_run_has_its_word_its_title_and_stop(study_documents):
    docs = {k: study_documents[k] for k in NOTES}
    got = _strips({**docs, "check": _in_check(study_documents["check"], "quiet")})
    said = {k: _words(v["compact"]) for k, v in got.items()}
    assert said["quiet"] == "Searching · quiet, and that is fine Best so far: 2.5 % lower tour length, on cases it learned from Not checked yet Stop"
    assert said["check"] == "Final check · quiet, and that is fine No answer yet Stop the check"
    assert said["silent"] == f"No sign of life · {docs['silent']['status']['life']['words']} It may be stuck in round 6 Stop"
    assert said["gone"] == f"Stopped without finishing · {docs['gone']['status']['life']['ended']} The search is no longer running"
    assert "tone-warning" in got["silent"]["compact"] and "tone-critical" in got["gone"]["compact"]
    assert "pulse" not in "".join(got[k]["compact"] for k in NOTES) and 'class="calm"' in got["quiet"]["compact"]


def test_a_still_run_that_is_stopping_is_not_asked_again(study_documents):
    for note in ("quiet", "silent"):
        got = _strips({"s": _changed(study_documents[note], stopping=True)})["s"]
        assert _words(got["strip"]).startswith("Stopping "), note
        for part in ("strip", "compact"):
            assert 'aria-disabled="true"' in re.search(r'<button[^>]*data-act="stop[^>]*>', got[part])[0], (note, part)


def test_on_a_phone_a_still_runs_readouts_stack_two_by_two(study_documents):
    for note in ("quiet", "silent"):
        strip = _strips({"s": study_documents[note]}, phone=True)["s"]["strip"]
        assert "is-hero" not in strip and "is-after" not in strip and len(_reads(strip)) == 4, note
    strip = _strips({"s": study_documents["gone"]}, phone=True)["s"]["strip"]
    assert list(_reads(strip)) == ["Ended in", "Nothing lost", "Best so far"] and "is-hero" in strip, "the sentence has the whole width"
    assert strip.index('class="tl') < strip.index("Best so far</dt>")


def test_a_still_strip_without_the_new_keys_is_todays(study_documents):
    old = _strips(_before_3a({k: study_documents[k] for k in NOTES}))
    assert _words(old["quiet"]["strip"]).startswith("Searching ") and _words(old["silent"]["strip"]).startswith("Searching ")
    assert _words(old["gone"]["strip"]).startswith("Stopped by an error ") and _acts(old["gone"]["strip"]) == ["resume", "restart"]
