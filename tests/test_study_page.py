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
    S.st = {slug: "t", run: d.status.run, group: "", view: view || "overview", picks: [], doc: d.study, h: d.harness, status: d.status,
            tries: d.tries, results: d.results, combos: d.combinations, owed: !!d.owed};
    if (d.tries && d.tries.cases) EK.caseNames(d.tries.cases);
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
          S.viewKeys().forEach(function (k) { S.st.view = k; views[k] = String(S.viewHtml(k)); });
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
    assert keys["levels"] == "overview combinations settings cases run tradeoff" and keys["ai-running"] == "overview combinations settings cases run ai"
    assert keys["code"] == "overview combinations code cases run ai" and keys["bakeoff"] == "overview code cases run"
    for state in set(keys) - {"levels", "ai-running", "code", "bakeoff"}:
        assert keys[state] == "overview combinations settings cases run", state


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
    for state, figures in {"use": "3.4 % lower · about 98 %", "keep": "1.3 % lower · about 89 %", "worse": "1.9 % higher · about 1 %",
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
    """Nothing of the page goes missing: the chart, what changes and What next on Overview; the set-up, how it ran, the figures and the files on The run."""
    for state in ("use", "keep", "worse", "single", "levels"):
        views = {k: _words(v) for k, v in drawn[state]["wide"]["views"].items()}
        assert 'data-plot="tries"' in drawn[state]["wide"]["views"]["overview"]
        for said in ("Best so far", "What next", "Compare with…", "All settings of", "Held-back cases"):
            assert said in views["overview"], (state, said)
        for said in ("Copy a summary", "Open the report", "Save the study as zip", "5 min a case", "How it ran", "What it cost", "Held-back cases", "Cases it learned from", "Every measure"):
            assert said in views["run"], (state, said)
    assert "Settings to use" in drawn["use"]["wide"]["views"]["run"]
    assert "Settings to keep" in drawn["keep"]["wide"]["views"]["run"]
    assert "Keep today’s settings" in drawn["keep"]["wide"]["views"]["overview"]
    assert "What went wrong" in drawn["running"]["wide"]["views"]["run"]
    assert "Per kind of case" in drawn["per-group"]["wide"]["views"]["overview"]
    assert "The code change to use" in drawn["code"]["wide"]["views"]["run"] and "What changes" in drawn["code"]["wide"]["views"]["overview"]


def test_the_header_says_the_dates_and_the_goal_of_every_study(drawn, study_documents):
    for state, sizes in drawn.items():
        said, time = _words(sizes["wide"]["head"]), study_documents[state]["status"]["time"]
        if study_documents[state]["status"].get("group"):
            assert re.match(r"Study · started \S", said) and " to " not in said.split("Tours")[0], (state, said)
        elif time["ended"]:
            assert f"Study · {time['started']} to {time['ended']} " in said, (state, said)
        elif time["started"]:
            assert f"Study · started {time['started']} " in said, (state, said)
        assert ("goals: lower tour length, then lower longest leg" if state == "levels" else "goal: lower tour length") in said, (state, said)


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
    assert reads["Ends"].startswith(f"{d['eta']['words']} give or take 2 h 38 min")
    assert reads["Best so far"] == "2.5 % lower tour length, on cases it learned from Not checked yet"
    assert "best so far · " + d["best"]["found"]["words"] in strip, "on the timeline, where there is room right of now"
    assert d["pace"]["line"] not in _words(strip), "behind the (i) of Ends: the timeline has its own count of the rounds to come"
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


def test_the_planned_rounds_are_not_said_beside_a_timeline_of_more(study_documents):
    """The time buys more rounds than the plan had: *Round 4* alone beside planned rounds 5 to 9; on The run too. A round
    that a finished run began beyond its plan, and that was cut off, changes nothing."""
    d = study_documents["running"]
    more = _changed(d, rounds={"done": 3, "planned": 4, "current": 4})
    shown = _strips({"more": more, "fits": d})
    assert _reads(shown["more"]["strip"])["Now"].startswith("Round 4 ") and "of 4 " not in _words(shown["more"]["strip"]) and "of 4 " not in _words(shown["more"]["compact"])
    assert "Round 6 of 14" in _words(shown["fits"]["strip"])
    runs = _runs({"more": more, "fits": d, "cut": study_documents["use"]})
    assert "3 of 4" not in _words(runs["more"]["slots"]["ran"]) and "5 of 14" in _words(runs["fits"]["slots"]["ran"]) and "14 of 14" in _words(runs["cut"]["slots"]["ran"])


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
    assert _words(got["unplanned"]["strip"]).startswith(f"Final check stopped · {runs} runs ")
    assert "the final check cut off" in got["s"]["strip"], "the finished timeline says where it ended"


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
    assert reads["Ends"].startswith("about " + old["running"]["status"]["time"]["finish_at"])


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
    assert words not in shut and f'{d["status"]["pace"]["line"]} {words}' in opened and 'data-act="note" data-arg="eta"' in shut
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
    assert _reads(got["live"]["strip"])["Now"].startswith("Round 3 15 of 33 runs"), "its timeline has rounds beyond the 4 planned"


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


def _minutes(seconds: float) -> str:
    """A duration under an hour as the page says it: the made-up run is as silent as it took to make it."""
    return f"{int(int(seconds + 0.5) / 60 + 0.5)} min"


def _clock(seconds: float) -> str:
    """A clock under an hour as the page says it."""
    return "{}:{:02d}".format(*divmod(int(seconds + 0.5), 60))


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
    assert d["life"]["quiet_s"] > 840 and d["life"]["longest"]["running_s"] > 840, "about 15 min, and as long again as it took to make it"
    assert reads["Quiet for"] == f"{_minutes(d['life']['quiet_s'])} a run usually takes 3 min"
    assert reads["Longest run"] == f"{_clock(d['life']['longest']['running_s'])} of 1:08:00 3 runs going · line: usual length"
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
    assert list(none) == ["Now", "Quiet for", "Ends"] and none["Quiet for"] == _minutes(d["status"]["life"]["quiet_s"])
    assert nolimit["Longest run"] == "4:50 3 runs going" and 'class="meter"' not in got["nolimit"]["strip"]


def test_a_silent_strip_says_what_may_be_stuck_and_what_is_kept(study_documents):
    d = study_documents["silent"]["status"]
    got = _strips({"s": study_documents["silent"]})["s"]
    strip, reads = got["strip"], _reads(got["strip"])
    assert _words(strip).startswith(f"No sign of life · {d['life']['words']} It may be stuck in round 6 ")
    assert list(reads) == ["Silent for", "One run", "Ends", "Kept so far"]
    assert reads["Silent for"] == f"{_minutes(d['life']['silent_s'])} it reports every 5 s"
    assert reads["One run"] == f"{_minutes(d['life']['over_limit_s'])} past its 8 min limit"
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
    assert set(labels) == {d["life"]["words"], f"now · {_minutes(d['life']['silent_s'])} silent", d["time"]["started"], "end not known"}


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


# ---------------------------------------------------------------------------
# v2 stage 3b: the strip with an answer
# ---------------------------------------------------------------------------

def _final(document: dict[str, Any], final: dict[str, Any] | None = None, results: dict[str, Any] | None = None, **status: Any) -> dict[str, Any]:
    """A copy of a finished study's documents with other values in its results' `final`, its results and its status."""
    d = _changed(document, **status)
    d["results"]["final"] = {**d["results"]["final"], **(final or {})}
    d["results"].update(results or {})
    return d


def _kinds(document: dict[str, Any], decision: str, line: str) -> dict[str, Any]:
    """The run per kind of case, over: its own decision and line; the kind shown says *use* by itself."""
    d = _changed(document, phase="done", group={"phase": "done", "current": None})
    d["results"]["per_group"].update(decision=decision, line=line, advice="The advice of the run.")
    d["results"]["final"] = {"state": "confirmed", "decision": "use", "line": "The line of one kind.", "advice": "", "n": 2, "mean": 3.0, "range90": [1.0, 5.0], "why_keep": "Why one kind keeps.",
                             "chance": 0.98, "posterior": True}
    d["results"]["downloads"] = [{"name": "settings_by_group"}, {"name": "settings_json"}, {"name": "report"}]
    return d


def _answers(docs: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every state a strip with an answer can be in: the made-up library's, and those it has no study of (`owed`: the
    results on the page are those of the search, for the run's own have not arrived)."""
    use, keep = docs["use"], docs["keep"]
    old = {"posterior": False, "range90": None}
    none = {k: None for k in ("mean", "ci95", "range90", "chance", "chance_words", "worst_pct", "why_keep")}
    skipped = {**none, "state": "skipped", "decision": None, "line": "Nothing beat the starting point: keep it.", "advice": "Search for longer."}
    stopped = _changed(docs["check"], phase="stopped", stage=None, can_check=True)
    stopped["status"]["timeline"][-1]["state"] = "cut"
    stopped["results"]["final"] = {"state": "stopped", "line": "The final check was stopped before it finished.", "advice": "Continue it."}
    kinds_stopped = _changed(docs["per-group"], phase="stopped", stage=None, group={"phase": "stopped"}, timeline=stopped["status"]["timeline"])
    kinds_stopped["results"]["final"] = {**stopped["results"]["final"]}
    no_why, searched = {"why_not_search": None}, [s for s in keep["status"]["timeline"] if not s.get("check")]
    not_run = _final(keep, {**skipped, "not_run": True, "line": "The search did not run: there was no time for its first round."},
                     {"why_not_search": None, "learned_pct": None}, can_continue=True, rounds={"done": 0}, timeline=keep["status"]["timeline"][:1])
    return {
        **{state: docs[state] for state in ("use", "keep", "worse", "single", "levels", "code", "bakeoff")},
        "recheck": _final(keep, {"recheck": {"seeds": 12, "label": "Check again", "why": "Steadier."}}),
        "same": _final(keep, {**none, "state": "same", "line": "No difference in any run: every run gave exactly today's result."}, no_why),
        "failed-more": _final(keep, {"failed_more": 4, "chance": 0.99}, no_why),
        "old-use": _final(use, {**old, "ci95": [1.234, 5.678], "rule": "The old rule."}),
        "old-use-crossing": _final(use, {**old, "ci95": [-0.432, 5.678]}),
        "old-keep": _final(keep, {**old, "ci95": [-1.234, 3.456]}, no_why),
        "skipped": _final(keep, skipped, no_why, can_continue=True, timeline=searched),
        "skipped-over": _final(keep, skipped, no_why, can_continue=False, timeline=searched),
        "not-run": not_run,
        "stopped": stopped,
        "missing": _final(keep, {**none, "state": "missing", "decision": None, "line": "There is no final check for this run.", "advice": ""}, no_why, timeline=searched),
        "kinds-use": _kinds(docs["per-group"], "use", "Per kind of case: use the new settings for every group."),
        "kinds-keep": _kinds(docs["per-group"], "keep", "Per kind of case: not every group is shown to beat today's settings."),
        "kinds-waiting": _kinds(docs["per-group"], "pending", "Per kind of case: the final check of long-haul has not finished."),
        "kinds-stopped": kinds_stopped,
        "kinds-owed": {**_kinds(docs["per-group"], "use", "Per kind of case: not read yet."), "owed": True},
        "bakeoff-keep": _final(docs["bakeoff"], {**none, "state": "unclear", "decision": "keep", "line": "No branch is shown to beat today's code.", "advice": "Keep it."}),
        "warm": _final(use, None, {"against_defaults": {"line": "On the same held-back cases, against the harness defaults: 5.8 % lower.", "note": "The same runs."}}),
    }


def _offered(strip: str) -> list[str]:
    """What the strip's buttons say, in their order, links drawn as buttons among them."""
    return [_words(text) for _, text in re.findall(r'<(a|button) [^>]*class="btn [^>]*>(.*?)</\1>', strip, re.S)]


def _plain(markup: str) -> str:
    """The text of the markup as it is, its whitespace too."""
    return html.unescape(re.sub(r"<[^>]*>", "", markup))


def _told(document: dict[str, Any]) -> list[str]:
    """What a strip with an answer says in the documents' words: the headline, then (as paragraphs) why, and the advice."""
    final, kinds = document["results"]["final"], document["results"].get("per_group")
    if document.get("owed"):
        return ["No answer yet"]
    if kinds and document["status"]["phase"] == "stopped":
        return [final["line"], "A run per kind of case cannot carry on yet: start the study again."]
    said = kinds or final
    return [said["line"], *(x for x in ("" if kinds else final.get("why_keep"), said.get("advice")) if x)]


def _note(strip: str) -> str:
    return _words(re.search(r'<span class="info-note[^>]*>(.*?)</span>', strip, re.S)[1])


@pytest.fixture(scope="module")
def answers(study_documents):
    """`(documents, strips, strips on a phone)` of every state with an answer."""
    documents = _answers(study_documents)
    return documents, _strips(documents), _strips(documents, phone=True)


def test_an_answers_strip_is_the_verdicts_line_why_and_advice_word_for_word(answers):
    """The headline is the verdict's `line`, then `why_keep`, then `advice`, each whole; on a desktop and on a phone."""
    documents, *sizes = answers
    for strips in sizes:
        for state, got in strips.items():
            line, *told = _told(documents[state])
            assert _plain(re.search(r'<h2 class="strip-verdict">(.*?)</h2>', got["strip"], re.S)[1]) == line, state
            paragraphs = [_plain(p) for p in re.findall(r"<p(?: [^>]*)?>(.*?)</p>", got["strip"], re.S)]
            assert paragraphs[:len(told)] == told, (state, paragraphs)
            assert got["strip"].count("<section") == 1 and "study-strip" in got["strip"], state
            for wrong in ("undefined", "NaN", "[object", ">null<", "status-strip", "interval-strip", "run-timeline"):
                assert wrong not in got["strip"], (state, wrong)


def test_the_use_colour_is_only_on_a_use_verdict(answers):
    """Every decision: the accent on the strip, its buttons and its band only where the run's own decision is *use*."""
    _, wide, phone = answers
    use = {"use", "levels", "code", "bakeoff", "old-use", "old-use-crossing", "warm", "kinds-use"}
    for strips in (wide, phone):
        for state, got in strips.items():
            for part in ("strip", "compact"):
                assert ("is-accent" in got[part]) == (state in use), (state, part)
            assert ("on-accent" in got["strip"]) == (state in use), state
            assert (got["x"]["mark"] == "use") == (state in use), state
            assert "The line of one kind" not in got["strip"] and "Why one kind keeps" not in got["strip"], state


def test_why_keep_is_shown_only_with_the_verdicts_sentence(answers, study_documents):
    documents, wide, phone = answers
    for strips in (wide, phone):
        for state, got in strips.items():
            assert ("Why keep, when the search showed" in _words(got["strip"])) == bool(documents[state]["results"].get("why_not_search")), state
    strip, keep = wide["keep"]["strip"], study_documents["keep"]["results"]
    words = _words(strip)
    assert "Why keep, when the search showed 3.0 %?" in words and "Cases it learned from 3.0 % Held-back cases 1.3 %" in words, words
    assert "Cases it learned from: 3.0 % lower. Held-back cases: 1.3 % lower, 90 % range from 0.6 % higher to 3.1 % lower." in html.unescape(strip)
    assert keep["why_not_search"] not in html.unescape(strip) and 'data-arg="why-not-search"' in strip
    assert keep["why_not_search"] in html.unescape(_strips({"k": study_documents["keep"]}, open_notes="why-not-search")["k"]["strip"])
    loss = _final(study_documents["keep"], {"mean": -0.4, "range90": [-2.0, 1.2]}, {"learned_pct": 3.8})
    assert "Cases it learned from 3.8 % Held-back cases 0.4 % higher" in _words(_strips({"k": loss})["k"]["strip"]), "a loss in the direction's word"
    without = [_final(study_documents["keep"], None, {"learned_pct": None}), _final(study_documents["keep"], {"mean": None})]
    for got in _strips({str(i): d for i, d in enumerate(without)}).values():
        assert "Why keep, when" not in _words(got["strip"]), "never without both figures"
    use = _final(study_documents["use"], None, {"why_not_search": "A sentence that does not belong here."})
    assert "Why keep, when" not in _words(_strips({"u": use})["u"]["strip"])


def test_the_ranges_ends_are_figures_and_its_low_end_is_the_sentences_at_least(answers):
    documents, wide, phone = answers
    for strips in (wide, phone):
        for state in ("use", "levels", "code", "bakeoff", "warm"):
            final = documents[state]["results"]["final"]
            said = re.search(r"at least (\d+\.\d %) better", final["line"])
            least = said[1] if said else f"{final['range90'][0]:.1f} %"
            assert said or state == "levels"
            ends = _words(" ".join(re.findall(r'<span class="rb-label is-end".*?</span></span>', strips[state]["strip"], re.S)))
            assert ends.replace(" to ", " ") == f"{least} lower {final['range90'][1]:.1f} % lower", (state, ends)
            assert "is-losing" not in strips[state]["strip"], state
        ends = re.findall(r'<span class="rb-label is-end".*?</span></span>', strips["keep"]["strip"], re.S)
        assert [_words(e) for e in ends] == ["0.6 % higher", "3.1 % lower"] and "at worst 0.6 % worse" in documents["keep"]["results"]["final"]["line"]
        assert "is-losing" in ends[0] and "is-losing" not in ends[1], "the losing end is in the critical ink"
    assert "90 % range, held-back cases" in _words(wide["use"]["strip"]) and "90 % range, held-back cases" in _words(wide["keep"]["strip"])
    assert "lower longest leg →" in _words(wide["levels"]["strip"]), "the measure that decided, not the goal"
    one = _words(wide["single"]["strip"].split("strip-range")[1])
    assert "4.7 % lower" in one and "One case: a number, no range" in one and "rb-range" not in wide["single"]["strip"] and "90 % range" not in one
    for state in ("same", "skipped", "not-run", "missing", "kinds-use", "kinds-keep", "bakeoff-keep"):
        assert "range-band" not in wide[state]["strip"], state
    assert "Each branch’s answer is on the page that shows them side by side" in _words(wide["bakeoff-keep"]["strip"])
    assert "So far, on the final check · 90 % range" in _words(wide["stopped"]["strip"]) and "range-band" in wide["stopped"]["strip"]


def test_a_legacy_range_keeps_its_name(answers):
    """A run written before A1 has its 95 % range, in its own two decimals, and the rule it was decided by."""
    _, wide, _ = answers
    for state, ends in {"old-use": ("1.23 % lower", "5.68 % lower"), "old-keep": ("1.23 % higher", "3.46 % lower"), "old-use-crossing": ("0.43 % higher", "5.68 % lower")}.items():
        said = _words(wide[state]["strip"].split("strip-range")[1])
        assert said.count("95 % range, held-back cases") == 1 and "90 % range" not in said, (state, said)
        assert all(end in said for end in ends), (state, said)
        assert "The rule: use it at a 90 % chance or better, worst within 1 %." in _words(wide[state]["strip"]), state


def test_every_finished_state_keeps_its_buttons(answers):
    """Today's buttons of every state, in artboard 5's order, *Open the report* among them where a report exists."""
    _, wide, phone = answers
    report = "Open the report"
    table = {
        "use": ["Save settings file", report, "Copy a summary"], "levels": ["Save settings file", report, "Copy a summary"],
        "old-use": ["Save settings file", report, "Copy a summary"], "old-use-crossing": ["Save settings file", report, "Copy a summary"],
        "warm": ["Save settings file", report, "Copy a summary"], "code": [report, "Copy a summary"],
        "bakeoff": [report, "Copy a summary", "See the branches side by side"],
        "bakeoff-keep": [report, "See the branches side by side"],
        "keep": [report], "same": [report], "failed-more": [report], "old-keep": [report], "recheck": ["Check with more runs", report],
        "worse": ["Start a new study", report], "single": ["Hold back more cases", report],
        "skipped": ["Search for longer", report], "skipped-over": [report], "not-run": ["Search 18 h more", report], "missing": [report],
        "stopped": ["Continue the check"],
        "kinds-use": [report, "Copy a summary"], "kinds-keep": [report, "Copy a summary"], "kinds-waiting": [report, "Copy a summary"],
        "kinds-stopped": ["Start it again"], "kinds-owed": [],
    }
    for strips in (wide, phone):
        assert {state: _offered(got["strip"]) for state, got in strips.items()} == table
    acts = {s: _acts(wide[s]["strip"]) for s in ("use", "recheck", "worse", "single", "skipped", "not-run", "stopped", "bakeoff")}
    assert acts == {"use": ["save-settings", "copy-summary"], "recheck": ["recheck"], "worse": ["next"], "single": ["next"], "skipped": ["continue"],
                    "not-run": ["continue"], "stopped": ["check"], "bakeoff": ["copy-summary", "candidates"]}
    link = re.search(r'<a [^>]*class="btn [^>]*>', wide["keep"]["strip"])[0]
    assert "/download/report?run=" in link and "view=1" in link and 'target="_blank"' in link and 'rel="noopener"' in link
    first = {s: re.search(r'class="btn btn-(\w+)', wide[s]["strip"])[1] for s in ("use", "recheck", "not-run", "stopped", "worse", "keep", "skipped")}
    assert first == {"use": "primary", "recheck": "primary", "not-run": "primary", "stopped": "primary", "worse": "secondary", "keep": "secondary", "skipped": "secondary"}


def test_a_strip_offers_no_report_where_there_is_none(study_documents):
    assert _offered(_strips({"k": _final(study_documents["keep"], None, {"downloads": []})})["k"]["strip"]) == []


def test_the_rule_and_the_ranges_caption_are_behind_one_i(answers):
    documents, wide, _ = answers
    ruled = {"use", "levels", "code", "bakeoff", "warm", "old-use", "old-use-crossing", "keep", "recheck", "same", "failed-more", "old-keep", "worse", "bakeoff-keep",
             "kinds-use", "kinds-keep", "kinds-waiting"}
    opened = _strips(documents, open_notes="rule")
    for state in documents:
        assert ("The rule: use it at a " in _words(wide[state]["strip"])) == (state in ruled) == ('data-arg="rule"' in wide[state]["strip"]), state
        assert "which the search never saw." not in wide[state]["strip"] and 'data-act="why"' not in wide[state]["strip"], state
    assert _note(opened["use"]["strip"]) == (
        "Use when the chance of a gain is at least 95 %. The chance of a gain is how likely the final check's runs make it that the "
        "new settings have lower tour length than today's. The final check runs the best combination and today’s settings on the "
        "held-back cases, which the search never saw. Chance about 98 % · 90 % range from 0.8 % better to 5.9 % better.")
    assert _note(opened["keep"]["strip"]).endswith("Chance under 95 % · 90 % range from 0.6 % worse to 3.1 % better.")
    assert _note(opened["same"]["strip"]).endswith("which the search never saw.")
    assert _note(opened["old-use"]["strip"]).startswith("The old rule. ") and _note(opened["old-use"]["strip"]).endswith("saw.")
    assert _note(opened["kinds-use"]["strip"]).endswith("which the search never saw."), "no figure of one kind of case"
    for state, says in {"code": "it that the change has lower ", "levels": "a gain by the rule's measure.", "bakeoff": "a gain by the rule's measure.",
                        "kinds-waiting": "it that the new settings have lower "}.items():
        assert f"The chance of a gain is how likely the final check's runs make {says}" in _note(opened[state]["strip"]), state
    before = _final(documents["use"], {"rule_note": None}, rule_note=None)
    assert _note(_strips({"b": before}, open_notes="rule")["b"]["strip"]).startswith(
        "Use when the chance of a gain is at least 95 %. The final check runs "), "a document from before"
    assert "The chance does not decide: it failed 4 runs the starting point finished" in _words(wide["failed-more"]["strip"]), "its sentence stays under the band"
    assert _note(opened["failed-more"]["strip"]).endswith("saw. 90 % range from 0.6 % worse to 3.1 % better.")


def test_how_it_ran_is_the_finished_timeline_and_one_line(answers):
    documents, wide, phone = answers
    for strips in (wide, phone):
        for state in ("use", "keep", "worse", "single", "levels", "code", "missing", "same"):
            status, words = documents[state]["status"], _words(strips[state]["strip"])
            assert words.count("How it ran") == 1 and words.count(status["ran"]["line"]) == 1, state
            assert 'class="rtl"' in strips[state]["strip"] and f"{status['time']['started']} to {status['time']['ended']}." in strips[state]["strip"], state
    assert "13 of 14 rounds · 145 combinations tried · 15 h 36 min" in _words(wide["worse"]["strip"])
    assert documents["keep"]["status"]["ran"]["line"] + " · no final check" in _words(wide["skipped"]["strip"])
    said, ran = _words(wide["not-run"]["strip"]), documents["not-run"]["status"]["ran"]
    assert "No round ran · no final check" in said and ran["line"] not in said
    assert f"The search did not run · {ran['used']}" in said, "what it ran, not the time until someone looked"
    for state in ("kinds-use", "kinds-keep", "kinds-waiting", "kinds-stopped", "kinds-owed"):
        assert documents[state]["status"]["timeline"], "there is one to mistake for the run's"
        assert "How it ran" not in _words(wide[state]["strip"]) and 'class="rtl"' not in wide[state]["strip"], "the times there are one kind's"
    assert 'class="rtl"' in wide["bakeoff"]["strip"] and "rtl-seg is-cut is-check" in wide["stopped"]["strip"]


def test_against_the_defaults_the_branches_and_the_windows_are_said_under_the_answer(answers, study_documents):
    documents, wide, phone = answers
    for strips in (wide, phone):
        said = _words(strips["warm"]["strip"])
        assert "against the harness defaults: 5.8 % lower. The same runs." in said and said.index("Use the new settings") < said.index("On the same held-back")
        for b in documents["bakeoff"]["results"]["candidates"]:
            assert f"{b['ref']}:{b['line']}".replace(" ", "") in _words(strips["bakeoff"]["strip"]).replace(" ", ""), b["ref"]
    d = copy.deepcopy(study_documents["use"])
    d["study"]["campaign"] = {"history_by_run": {d["status"]["run"]: "Ran in its windows: Sat 00:04 – Sun 09:27"}}
    assert "Ran in its windows: Sat 00:04 – Sun 09:27" in _words(_strips({"u": d})["u"]["strip"])


def test_an_answer_without_the_new_keys_draws(study_documents):
    """A run from before 3a: no *How it ran*, no *Why keep*; its line, range and buttons."""
    before = _before_3a(_answers(study_documents))
    for phone in (False, True):
        for state, got in _strips(before, phone=phone).items():
            for wrong in ("undefined", "NaN", "[object", ">null<", 'class="rtl"', "Why keep, when"):
                assert wrong not in got["strip"], (state, wrong)
            assert _told(before[state])[0] in _plain(got["strip"]), state
    got = _strips(before)
    assert "range-band" in got["use"]["strip"] and _offered(got["use"]["strip"])[0] == "Save settings file"
    assert "14 of 14 rounds · no final check" in _words(got["skipped"]["strip"]), "the status document's own figures, nothing added"


def test_a_phone_has_the_answer_then_the_range_then_the_buttons(answers):
    """Artboard 6's order: the words, the range, (why keep), the buttons, the rule, how it ran."""
    _, _, phone = answers
    for state, parts in {"use": ["strip-verdict", "strip-range", "strip-acts", "strip-rule", 'strip-ran"'],
                         "keep": ["strip-verdict", "strip-range", "why-keep", "strip-acts", "strip-rule", 'strip-ran"']}.items():
        at = [phone[state]["strip"].index(f'class="{p}') if p != "strip-rule" else phone[state]["strip"].index(p) for p in parts]
        assert at == sorted(at), (state, at)
    assert "90 % range, held" not in _words(phone["use"]["strip"]) and "90 % range " in _words(phone["use"]["strip"]).split("Use the new settings")[1]


# ---------------------------------------------------------------------------
# v2 stage 3b: Overview
# ---------------------------------------------------------------------------

def _overviews(documents: dict[str, Any], *, phone: bool = False, notes: tuple[str, ...] = ()) -> dict[str, dict[str, Any]]:
    """`{state: {"markup", "run", "slots": {name: its markup}, "points"}}`: each document's Overview, and its The run."""
    return _study(DRAW, f"var docs = {json.dumps(documents)}, notes = {json.dumps({n: True for n in notes})};",
                  f"phone({json.dumps(phone)}); window.innerWidth = {390 if phone else 1280};", """
      var out = {}, slot = S.slot;
      Object.keys(docs).forEach(function (k) {
        var slots = {};
        S.slot = function (name, content) { if (String(content || "")) slots[name] = String(content); return slot(name, content); };
        open(docs[k]);
        S.st.openNotes = notes;
        var markup = String(S.viewHtml("overview")), points = S.plotPoints.map(function (g) { return [g.el, g.points.length]; });
        out[k] = {markup: markup, points: points, slots: slots, run: String(S.viewHtml("run"))};
      });
      process.stdout.write(JSON.stringify(out));""")


def _with(document: dict[str, Any], **results: Any) -> dict[str, Any]:
    """A copy of a study's documents with other values in its results."""
    d = copy.deepcopy(document)
    d["results"].update(results)
    return d


@pytest.fixture(scope="module")
def kinds(made_up_library, study_documents):
    """Every kind of case of the run per kind of case, as the page gets each (`?group=`) while the run goes on (the library's
    children have ended, so what says that it goes on is put back)."""
    import made_up_studies
    from evolvekit.app.server import AppServer

    library, out = made_up_library[0], {}
    server = AppServer(library.home, port=0)
    try:
        for name in study_documents["per-group"]["status"]["group"]["order"]:
            out[name] = copy.deepcopy(study_documents["per-group"])
            for key in ("status", "tries", "results"):
                if name != study_documents["per-group"]["status"]["group"]["name"]:
                    out[name][key] = made_up_studies._asked(server, f"/api/studies/per-group/{key}", {"run": library.runs["per-group"], "group": name})
    finally:
        server.stop()
    return {name: d if name == "long-haul" else _changed(d, phase="search", life={"note": "ok"}, group={"current": "long-haul"}) for name, d in out.items()}


@pytest.fixture(scope="module")
def overviews(answers):
    """`(documents, overviews, overviews on a phone)` of every state with an answer."""
    documents = answers[0]
    return documents, _overviews(documents), _overviews(documents, phone=True)


DECIDED = {"use": "use", "keep": "keep", "worse": "worse", "single": "single", "levels": "use", "code": "use", "recheck": "keep", "same": "keep",
           "failed-more": "keep", "old-use": "use", "old-use-crossing": "use", "old-keep": "keep", "warm": "use"}
KINDS_OVER = ("kinds-use", "kinds-keep", "kinds-waiting")
"""Of these the kind that is shown has an answer of its own."""


def test_the_files_of_a_keep_are_not_taken_for_the_settings_to_keep(drawn):
    """The harness's files hold what the search found: on every answer but use they stand behind their own words, and the report
    and the zip do not (persona round 3)."""
    for state in ("use", "keep", "worse", "single"):
        card = re.search(r'aria-labelledby="ov-files".*?</section>', drawn[state]["wide"]["views"]["run"], re.S)[0]
        label = "Found, not recommended:"
        if state == "use":
            assert label not in card
            continue
        assert card.count(label) == 1, state
        found, rest = card.split(label)[1].split("report.html", 1)
        assert "/download/settings_json" in found and "/download/study" not in found, state
        assert "/download/settings_json" not in card.split(label)[0] and "/download/study" in rest, state


def test_the_files_of_a_run_per_kind_of_case_are_not_called_found(study_documents):
    """The kind shown keeps, another says use: the run's own two files hold the answer, so the words stand before the
    kind's own files only."""
    d = _kinds(study_documents["per-group"], "use", "The line of the run.")
    d["results"]["final"] = {**d["results"]["final"], "state": "not-confirmed", "decision": "keep"}
    d["results"]["changed"] = study_documents["keep"]["results"]["changed"]
    d["results"]["downloads"] = [{"name": n, "label": n} for n in ("settings_by_group", "rule", "settings_json", "report")]
    card = re.search(r'aria-labelledby="ov-files".*?</section>', _drawn({"kinds": d})["kinds"]["wide"]["views"]["run"], re.S)[0]
    found, rest = re.search(r"Found, not recommended:(.*?)</div>(.*)", card, re.S).groups()
    assert "/download/settings_json" in found and "settings_by_group" not in found and "/download/rule" not in found
    assert all(f"/download/{n}" in rest for n in ("settings_by_group", "rule", "report", "study"))


def test_the_hardest_case_is_said_with_its_whole_name(drawn, study_documents):
    words = _words(drawn["use"]["wide"]["views"]["cases"])
    said = re.search(r"Hardest case: (.+?), ahead of today", words)
    assert said and said[1] in {name.split("/")[-1].rsplit(".", 1)[0] for name in study_documents["use"]["results"]["context"]["cases"]["training"]}, said


def test_the_finished_cards_show_only_with_a_decision(overviews, study_documents):
    """Ruling 17: What changes, Held-back cases and Every measure only when the shown final check decided; else the chart,
    the runs that failed, and, on a done run, what changes headed as not recommended."""
    documents, got, _ = overviews
    for state, page in got.items():
        slots = set(page["slots"]) - {"kinds"}
        if state in DECIDED:
            assert {"changes", "held", "chart", "next"} <= slots and not slots & {"now", "failed"}, (state, slots)
        elif state in KINDS_OVER:
            assert {"changes", "chart"} <= slots and not slots & {"now", "failed"}, (state, slots)
        elif state.startswith("bakeoff"):
            assert not slots & {"held", "changes", "chart"} and "next" in slots, (state, slots)
        else:
            assert not slots & {"held", "measures", "now"} and {"chart", "failed"} <= slots, (state, slots)
            assert ("next" in slots) == (not state.startswith("kinds")), state
    for state in ("skipped", "skipped-over", "not-run", "missing"):
        assert "not recommended" in got[state]["slots"]["changes"], state
    assert "changes" not in got["stopped"]["slots"]
    live = _overviews({k: study_documents[k] for k in ("running", "quiet", "silent", "check", "ai-running", "per-group", "queued", "stopped", "failed", "gone")})
    for state, page in live.items():
        assert not {"changes", "held"} & set(page["slots"]), state
        assert ("now" in page["slots"]) == (state in LIVE), state
        assert ("ai" in page["slots"]) == (state == "ai-running"), state
    assert "Waiting for its turn" in live["queued"]["slots"]["chart"] and "failed" not in live["queued"]["slots"]


def test_what_changes_is_not_recommended_unless_the_verdict_says_use(overviews):
    """Every decision: the heading, and over a result that is none to use the words that say to keep today's."""
    _, got, _ = overviews
    for state, decision in DECIDED.items():
        card = got[state]["slots"]["changes"]
        head = _words(re.search(r"<h2[^>]*>(.*?)</h2>", card, re.S)[1])
        if decision == "use":
            assert head == "What changes" and "not recommended" not in card and "Nothing to change" not in card, (state, head)
        else:
            assert head == "Keep today’s settings" and "(not proven, so not recommended)" in card, (state, head)
            assert "Hand over" not in card and 'data-arg="keep"' in card, (state, "behind its (i)")
            assert "own defaults" not in card, (state, "what today's are is the strip's advice, and behind the (i)")
    opened = _overviews({k: overviews[0][k] for k in ("keep", "worse", "single", "not-run")}, notes=("keep",))
    for state in ("keep", "worse", "single"):
        today = overviews[0][state]["results"]["context"]["compared_with"]
        assert today and f"Hand over today’s settings ({today}). Below them is what the search found: not proven on held-back cases, so not recommended." in _words(opened[state]["slots"]["changes"]), state
    assert "there is nothing it found to show" in _words(opened["not-run"]["slots"]["changes"])


def test_what_changes_draws_each_changed_setting_on_its_range(overviews):
    documents, got, _ = overviews
    for state in ("use", "levels", "keep"):
        card, results, tries = got[state]["slots"]["changes"], documents[state]["results"], documents[state]["tries"]
        changed = [c for c in results["changed"] if c["changed"]]
        assert card.count('class="chg"') == len(changed)
        for c in changed:
            assert c["label"] in _words(card) and c["help"] not in _words(card), "its help is behind the (i)"
            assert f"{c['old_text']} → {c['new_text']}" in _words(card)
        assert f"All settings of combination {[x['n'] for x in tries['combinations'] if x['id'] == results['best_id']][0]}" in card
        assert ("As today: " + ", ".join(results["unchanged"]) in _words(card)) == bool(results["unchanged"])
    opened = _overviews({"use": documents["use"]}, notes=("set-neighbours",))["use"]["slots"]["changes"]
    assert documents["use"]["results"]["changed"][0]["help"] in _words(opened)
    code = got["code"]["slots"]["changes"]
    assert "The change" in code and "Show the change" in code and 'class="chg"' not in code
    start = documents["skipped"]["tries"]["base"]
    none = _overviews({"seed": _with(documents["skipped"], changed=[], is_seed=True, best_id=start), "not-run": _with(documents["not-run"], changed=[]),
                       "no-code": _with(documents["code"], changed=[], is_seed=True), "kept": _with(documents["keep"], changed=[], is_seed=True, best_id=start)}, notes=("keep",))
    for state in ("seed", "kept"):
        assert "Below them" not in none[state]["markup"] and "Hand over today’s settings (" in _words(none[state]["markup"]), state
        assert "combination is marked" not in none[state]["markup"], state
    assert "Nothing: the starting point stayed the best." in _words(none["seed"]["slots"]["changes"])
    assert "Nothing: the search did not run." in _words(none["not-run"]["slots"]["changes"])
    assert "Nothing: today’s code stayed the best." in _words(none["no-code"]["slots"]["changes"])


def test_the_held_back_counts_are_the_documents(overviews):
    """*4 of 5 better, 1 worse*: the document's counts, never counted from the rows; the bars are the rows."""
    documents, got, _ = overviews
    for state in ("use", "keep", "worse", "single"):
        counts, card = documents[state]["results"]["held_back"], _words(got[state]["slots"]["held"])
        assert f"{counts['better']} of {counts['cases']} better" in card, (state, card)
        assert (f", {counts['worse']} worse" in card) == bool(counts["worse"]), state
        for row in documents[state]["results"]["by_case"]["held"]:
            assert row["case"] in card, (state, row)
        assert f"mean of {documents[state]['results']['check']['runs_per_case']} paired runs each" in card
    odd = copy.deepcopy(documents["use"])
    odd["results"]["held_back"].update(better=1, worse=1, same=2, failed=1)
    none = copy.deepcopy(documents["use"])
    none["results"]["held_back"] = {"cases": 5, "runs_per_case": None}
    changed = _overviews({"odd": odd, "none": none})
    assert "1 of 5 better , 1 worse , 2 the same , 1 failed" in _words(changed["odd"]["slots"]["held"]).replace("better,", "better ,").replace("worse,", "worse ,").replace("same,", "same ,")
    assert "of 5 better" not in _words(changed["none"]["slots"]["held"])


def test_the_overall_mark_is_the_goals_own_figure_or_absent(overviews):
    """Ruling 9: goals in order of importance read on another level, and no figure: no overall mark, no column of the
    check in the chart, no pair of figures, learned from and held back."""
    documents, got, _ = overviews
    for state in ("use", "keep", "worse"):
        assert "case-avg" in got[state]["slots"]["held"] and "bc-whisker" in got[state]["slots"]["chart"], state
        assert "fact-pair" in got[state]["slots"]["chart"], state
    for state in ("levels", "same"):
        assert "bc-check" not in got[state]["slots"]["chart"], state
        assert "case-avg" not in got[state]["slots"]["held"] and "bc-whisker" not in got[state]["slots"]["chart"], state
        assert "fact-pair" not in got[state]["slots"]["chart"], state
    assert "cases it learned from 3.9 % → held-back cases 3.4 %" in _words(got["use"]["slots"]["chart"])
    assert "cases it learned from 2.8 % lower → held-back cases 1.9 % higher" in _words(got["worse"]["slots"]["chart"])


def test_near_and_found_are_absent_when_the_document_has_none(overviews):
    documents, got, _ = overviews
    chart, near = _words(got["use"]["slots"]["chart"]), documents["use"]["results"]["near"]
    assert "Round 9 of 14 The last 5 rounds found nothing better." in chart and f"{near['count']} others" in chart and "best found, round 9" in chart
    assert near["line"] not in chart, "behind its (i)"
    bare = _overviews({"b": _with(documents["use"], near=None, found=None)})["b"]["slots"]["chart"]
    floor = _with(documents["use"], near={**near, "within_pct": 0.1})
    opened = {k: _words(v["slots"]["chart"]) for k, v in _overviews({"u": documents["use"], "floor": floor}, notes=("near",)).items()}
    said = f"within {near['within_pct']:.1f} %, what one run varies See them"
    assert said in chart and "within 0.1 % See them" in opened["floor"]
    assert near["line"] + f" {near['within_pct']:.1f} % is what one run of a combination varies." in opened["u"]
    assert near["line"] in opened["floor"] and " varies" not in opened["floor"], "the least it can be says nothing of the runs"
    for gone in ("Best found", "best found", "Close to it", "within 0.5", "bc-near"):
        assert gone not in bare, gone
    assert "bc-near" not in got["levels"]["slots"]["chart"] and "Close to it" not in got["levels"]["slots"]["chart"]


def test_every_measure_is_the_verdicts_rows_and_flags_a_trade_off_only_with_two_goals(overviews):
    documents, got, _ = overviews
    for state in ("use", "levels"):
        card, rows = _words(got[state]["slots"]["measures"]), documents[state]["results"]["measures"]
        places = [card.index(m["label"]) for m in rows]
        assert places == sorted(places) and rows[0]["label"] + " · the goal" in card
    # One that moved against its direction says so beside its figure, at both widths; a better one says nothing more.
    for pages in overviews[1:]:
        for state in ("use", "keep", "worse", "levels"):
            card = _words(pages[state]["slots"]["measures"])
            assert card.count(" worse: ") == sum(m["outcome"] == "worse" for m in documents[state]["results"]["measures"]), state
            assert "better:" not in card
    assert "worse: 1.5 % lower" in _words(got["use"]["slots"]["measures"]) and "3.4 % lower Longest" in _words(got["use"]["slots"]["measures"])
    worse = copy.deepcopy(documents["levels"])
    worse["results"]["measures"][0].update(outcome="worse", change_pct=-1.0)
    flagged = _overviews({"w": worse})["w"]["slots"]["measures"]
    assert "See the trade-off" in flagged and 'data-arg="tradeoff"' in flagged
    assert "is-worse" in got["use"]["slots"]["measures"] and "See the trade-off" not in got["use"]["slots"]["measures"], "one goal: nothing to trade"


def test_a_live_chart_is_not_checked_and_has_the_time_to_come(study_documents):
    got = _overviews({k: study_documents[k] for k in ("running", "check", "silent", "gone", "stopped")})
    run = got["running"]["slots"]["chart"]
    for part in ("Best so far, over time", "not checked yet", "bc-tip", "bc-now", "bc-hatch", "bc-check", "bc-end", "ends " + study_documents["running"]["status"]["eta"]["words"], "bc-ring"):
        assert part in run, part
    said = _words(re.sub(r'<span class="chart-why">.*?</span>', "", run, flags=re.S)).lower()
    assert "better" not in said and got["running"]["points"] == [["tries", 64]], "the four that are still tried are rings"
    assert "bc-end" not in got["silent"]["slots"]["chart"] and "bc-now" in got["silent"]["slots"]["chart"]
    for state in ("gone", "stopped"):
        chart = got[state]["slots"]["chart"]
        assert not [p for p in ("bc-now", "bc-ring", "bc-hatch", "bc-check", "not checked yet") if p in chart], state
        assert "· not checked" in _words(chart), state
    assert "not checked yet" in got["check"]["slots"]["chart"]
    assert got["check"]["slots"]["chart"].count("bc-check") == 1 and "How the search got there" not in got["check"]["slots"]["chart"]


def test_the_failed_runs_and_the_ai_say_the_documents_figures(study_documents, overviews):
    counted = _changed(study_documents["ai-running"])
    counted["status"]["spent"] = {"requests": 14, "line": "AI: 14 requests", "tokens": 900, "tokens_in": 800, "tokens_out": 100}
    stopped = _changed(overviews[0]["code"], phase="stopped", spent=None)
    stopped["results"]["final"] = {"state": "stopped", "line": "Stopped.", "advice": ""}
    got = _overviews({**{k: study_documents[k] for k in ("running", "ai-running")}, "counted": counted, "stopped": stopped})
    failed, runs = got["running"]["slots"]["failed"], study_documents["running"]["status"]["runs"]
    assert f"{runs['failed']} of {runs['total']} runs" in _words(failed)
    run = study_documents["running"]["status"]["run"]
    assert f'href="#/study/t?run={run}&amp;view=combinations&amp;state=failed" class="link" data-act="combinations" data-arg="failed">Which<' in failed
    none = copy.deepcopy(study_documents["running"])
    none["combinations"]["counts"]["failed"] = 0
    none = _overviews({"x": none})["x"]
    assert 'data-act="view" data-arg="run" data-arg2="went-wrong"' in none["slots"]["failed"] and 'id="went-wrong"' in none["run"], "no combination failed: The run says what did"
    ai, spent = got["ai-running"]["slots"]["ai"], study_documents["ai-running"]["status"]["spent"]
    assert f"${spent['usd']:.2f} of $1.50 {spent['tokens']:,} tokens · {spent['requests']} requests" in _words(ai) and 'data-arg="ai"' in ai and "meter" in ai
    said = _words(got["counted"]["slots"]["ai"])
    assert "14 requests" in said and "900 tokens" in said and "$" not in said and "meter" not in got["counted"]["slots"]["ai"]
    assert "$3.65 of $4.00" in _words(got["stopped"]["slots"]["ai"]), "after the run the results' own (ruling 24)"


def test_each_kind_of_case_has_its_own_overview(kinds):
    """Ruling 17: a kind that has its answer shows its cards while the run goes on with another; one whose answer is held
    back shows the chart and no figure of it; the one that is searched is live."""
    got = _overviews(kinds)
    compact, scattered, longhaul = (got[k] for k in ("compact", "scattered", "long-haul"))
    for page in got.values():
        assert "Per kind of case" in page["slots"]["kinds"] and page["markup"].index("Per kind of case") < page["markup"].index('data-slot="chart"')
        assert "Compare with" not in page["markup"]
    assert {"changes", "held", "measures"} <= set(compact["slots"]) and "now" not in compact["slots"] and "bc-now" not in compact["slots"]["chart"]
    assert "What the search found (not proven, so not recommended)" in compact["slots"]["changes"] and "bc-whisker" in compact["slots"]["chart"]
    assert not {"changes", "held", "measures", "now"} & set(scattered["slots"]) and "bc-whisker" not in scattered["markup"] and "bc-check" not in scattered["markup"]
    assert "· not checked" in _words(scattered["slots"]["chart"]) and "bc-mark" not in scattered["slots"]["chart"]
    assert "now" in longhaul["slots"] and "bc-now" in longhaul["slots"]["chart"]
    earlier = copy.deepcopy(kinds["long-haul"])
    earlier["status"]["eta"].update(at_s=earlier["status"]["timeline"][-1]["end_s"] * 3, from_s=None, to_s=None)
    chart = _overviews({"e": earlier})["e"]["slots"]["chart"]
    assert "ends " not in _words(chart) and "bc-end" not in chart, "the end is the whole run's: not on this kind's axis"
    check = re.search(r'class="bc-check" x="([\d.]+)" y="[\d.]+" width="([\d.]+)"', chart)
    grid = re.search(r'class="bc-grid[^"]*" x1="[\d.]+" y1="[\d.]+" x2="([\d.]+)"', chart)[1]
    assert float(check[1]) + float(check[2]) == pytest.approx(float(grid), abs=0.3), "the axis ends with its last segment"


def test_a_bakeoff_has_its_sentence_its_branches_and_what_next(overviews):
    documents, got, _ = overviews
    page = got["bakeoff"]
    said = _words(page["markup"])
    assert "Each branch’s own answer is on the page that shows them side by side." in said
    for c in documents["bakeoff"]["results"]["candidates"]:
        assert c["ref"] not in said, "its line is the strip's"
    assert "Compare branches" in page["slots"]["next"] and "data-plot" not in page["markup"]


def test_what_next_keeps_todays_buttons_and_rules(overviews, study_documents):
    documents, got, _ = overviews
    for said in ("Search 18 h more", "Start a new study from this", "Compare with…"):
        assert said in got["use"]["slots"]["next"], said
    # A use begins with the hand-over, secondary (the strip's is the primary); where the strip has none there is none.
    def offered(words):
        return {state for state, page in got.items() if words in page["slots"].get("next", "")}

    strips = _strips(documents)
    for state, page in got.items():
        offers = 'data-act="save-settings"' in strips[state]["strip"]
        assert ("Save settings file" in page["slots"].get("next", "")) == offers, state
        assert not offers or re.search(r'class="actions"><button [^>]*class="btn btn-secondary[^>]*data-act="save-settings"', page["slots"]["next"]), state
    assert offered("Save settings file") >= {"use", "levels"}
    # A keep begins with the verdict's own advice, word for word behind its (i) (the word budget), where it has one.
    advice = documents["keep"]["results"]["final"]["next"]
    assert _words(got["keep"]["slots"]["next"]).startswith("What next A firmer answer i Search ") and advice not in _words(got["keep"]["slots"]["next"])
    assert advice in _words(_overviews({"k": documents["keep"]}, notes=("firmer",))["k"]["slots"]["next"])
    none = _overviews({"k": _final(documents["keep"], {"next": None})})["k"]["slots"]["next"]
    assert "A firmer answer" not in none and offered("A firmer answer") == {s for s, d in DECIDED.items() if d == "keep" and documents[s]["results"]["final"].get("next")}
    assert "Compare branches" in got["code"]["slots"]["next"] and "Compare branches" not in got["use"]["slots"]["next"]
    over = {"stopped": _changed(overviews[0]["code"], phase="stopped"), "failed": _changed(overviews[0]["code"], phase="failed")}
    for state, page in _strips({**over, "code": overviews[0]["code"], "bakeoff": overviews[0]["bakeoff"]}).items():
        offered = page["strip"].count('data-act="branches"') + _overviews({"x": {**over, **overviews[0]}[state]})["x"]["markup"].count('data-act="branches"')
        assert offered == 1, (state, "once on one screen")
    live = _overviews({k: study_documents[k] for k in ("running", "queued")})
    assert _words(live["running"]["slots"]["next"]) == "What next Compare with…" and "next" not in live["queued"]["slots"]


def test_the_files_are_on_the_run(overviews):
    """Ruling 19: what today's hand-over had besides what changes."""
    documents, got, _ = overviews
    for state in ("use", "keep"):
        for said in ("Copy a summary", "Open the report", "Save the study as zip", *(d["label"] for d in documents[state]["results"]["downloads"])):
            assert said in _words(got[state]["run"]), (state, said)
            assert said not in _words(got[state]["markup"]), (state, said)
    assert "Show the settings file" in got["use"]["run"] and "Show today’s settings" in got["keep"]["run"] and "Settings found, not recommended" in got["keep"]["run"]
    assert "Copy a summary" not in got["kinds-owed"]["run"], "the results have not arrived"


def test_goals_in_order_do_not_say_that_nothing_was_found_beside_what_was(study_documents):
    """Ruling 30: with several goals *No combination beat the starting point* and where the best was found can stand
    against each other: the first is said only when nothing was found."""
    levels = study_documents["levels"]
    nothing = _changed(levels)
    nothing["status"]["best"]["found"] = None
    got = _overviews({"levels": levels, "nothing": nothing, "use": study_documents["use"]})
    line = levels["status"]["best"]["line"]
    assert levels["status"]["best"]["found"] and line not in _words(got["levels"]["run"]) and line in _words(got["nothing"]["run"])
    assert study_documents["use"]["status"]["best"]["line"] in _words(got["use"]["run"])


def test_on_a_phone_what_changes_comes_first(overviews):
    _, _, phone = overviews
    for state in ("use", "keep", "worse"):
        order = [phone[state]["markup"].index(f'data-slot="{name}"') for name in ("changes", "held", "measures", "chart", "next")]
        assert order == sorted(order), state


def test_overview_of_a_run_from_before_the_keys_draws(overviews):
    """None of 3a's keys: the chart, what changes, the held-back cases and what next still draw, what is missing is absent."""
    old = _before_3a(overviews[0])
    for phone in (False, True):
        for state, page in _overviews(old, phone=phone).items():
            for wrong in ("undefined", "NaN", "[object", ">null<"):
                assert wrong not in page["markup"] and wrong not in page["run"], (state, wrong)
            if not state.startswith("bakeoff"):
                assert "data-plot" in page["slots"]["chart"], state
    use = _overviews({"u": old["use"]})["u"]
    assert {"changes", "held", "chart", "next"} <= set(use["slots"]) and "measures" not in use["slots"]
    assert "bc-best" not in use["slots"]["chart"] and "Best found" not in use["slots"]["chart"]


def test_results_that_have_not_arrived_answer_nothing_on_overview(overviews):
    owed = _overviews({"o": {**overviews[0]["use"], "owed": True}})["o"]
    assert not {"changes", "held", "measures"} & set(owed["slots"]) and "chart" in owed["slots"] and "bc-mark" not in owed["markup"]


def test_overview_says_few_words_before_a_click(overviews, study_documents):
    """The budget: about 100 words, the chart's labels, the tables and the help behind an (i) apart."""
    pages = {**{k: overviews[1][k] for k in ("use", "keep", "worse", "single", "levels", "code", "bakeoff")}, **_overviews({k: study_documents[k] for k in ("running", "ai-running")})}
    counts = {state: _count(page["markup"]) for state, page in pages.items()}
    assert max(counts.values()) <= 125, counts  # a keep with more search to offer says what it cannot do (LONGER)


def test_no_label_of_the_chart_stands_on_a_dot_or_on_the_zero_line(overviews, study_documents, kinds):
    """Every label with a ground of its own (the check's figure, the checked one's number, the band's, the best so far's),
    on a desktop and a phone, in every state."""
    documents = {**study_documents, **overviews[0], **kinds}
    labels = 0
    for phone in (False, True):
        for state, page in _overviews(documents, phone=phone).items():
            svg = re.search(r'<svg class="plot best-chart".*?</svg>', page["markup"], re.S)
            if not svg:
                continue
            svg = svg[0]
            dots = [(float(x), float(y)) for x, y in re.findall(r'<circle class="bc-(?:full|quick)" cx="([\d.]+)" cy="([\d.]+)"', svg)]
            dots += [(float(x) + 3.5, float(y) + 3.5) for x, y in re.findall(r'<path class="bc-cross" d="M([\d.]+) ([\d.]+)', svg)]
            zero = float(re.search(r'class="bc-grid is-start" x1="[\d.]+" y1="([\d.]+)"', svg)[1])
            for box in re.findall(r'<rect class="bc-ground" x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg):
                x, y, w, h = map(float, box)
                labels += 1
                assert not y <= zero <= y + h, (state, phone, "the zero line")
                on = [p for p in dots if x - 3 < p[0] < x + w + 3 and y - 3 < p[1] < y + h + 3]
                marked = re.search(r'<circle class="bc-mark[^"]*" cx="([\d.]+)" cy="([\d.]+)"', svg)
                assert not on, (state, phone, box, on, marked and marked.groups())
    assert labels > 40
    for state in ("use", "keep", "worse"):
        assert "check " in _words(overviews[1][state]["slots"]["chart"]) or f"{abs(documents[state]['results']['final']['mean']):.1f} %" in overviews[1][state]["slots"]["chart"], state


def test_no_plot_and_no_card_says_a_full_look_of_a_row_that_is_not_one(study_documents):
    """The dots and their cards on Overview, Settings and Cases, against the state of each row of the table."""
    documents = {k: v for k, v in study_documents.items() if v["combinations"]["rows"]}
    got = _study(DRAW, f"var docs = {json.dumps(documents)};", r"""
      var out = {};
      Object.keys(docs).forEach(function (state) {
        var d = docs[state], seen = out[state] = {};
        open(d);
        var t = S.triesNow();
        d.combinations.rows.forEach(function (r) {
          if (!t.combinations.some(function (c) { return c.id === r.id; })) return;
          var one = Object.assign({}, t, {combinations: t.combinations.filter(function (c) { return c.base || c.id === r.id; })});
          var svgs = EK.bestChart(one, {W: 800, H: 300, segments: d.status.timeline, now_s: d.status.time.now_s}).svg + EK.casesView(one, {W: 800}).svg
            + d.tries.parameters.map(function (p) { return EK.settingsPanel(one, p, {W: 300}).svg; }).join("");
          seen[r.id] = {n: r.n, state: r.state, filled: /class="bc-full"|opacity=".85"/.test(svgs), hollow: /class="bc-quick"|<circle[^>]*stroke-width="1.3"/.test(svgs), cross: /bc-cross/.test(svgs), cards: []};
        });
        ["overview", S.isCode() ? "code" : "settings", "cases"].forEach(function (view) {
          S.viewHtml(view);
          S.plotPoints.forEach(function (g) { g.points.forEach(function (p) { seen[p.id].cards.push(S.cardLines(p).join(" / ")); }); });
        });
      });
      process.stdout.write(JSON.stringify(out));""")
    states = set()
    for state, rows in got.items():
        for x in rows.values():
            said = " | ".join(x["cards"]).lower()
            states.add(x["state"])
            assert x["filled"] == (x["state"] == "full"), (state, x)
            assert x["state"] == "full" or "full look" not in said, (state, x)
            if x["state"] == "out":
                assert x["cross"] and not x["hollow"] and "left out" in said and "look" not in said, (state, x)
            elif x["state"] == "running":
                assert not x["cross"] and "look" not in said and "%" not in said and (not x["cards"] or "running" in said), (state, x)
            elif x["state"] == "failed":
                assert "look" not in said and "did not finish" in said, (state, x)
    assert states == {"full", "quick", "running", "failed", "out"}


def _count(markup: str) -> int:
    """The words of an Overview, what is drawn apart: the chart with its axis' title and its signs, the bars, the settings' rows."""
    for cls in ("chg", "case-bars", "meas", "plot-legend"):
        markup = _without(markup, cls)
    markup = re.sub(r'<span class="card-sub">% .*?</span>', " ", markup)
    markup = re.sub(r"<svg.*?</svg>|<table.*?</table>", " ", markup, flags=re.S)
    return len(re.findall(r"[^\W\d_][\w’'-]*", _words(markup)))


def _without(markup: str, cls: str) -> str:
    """The markup less every `<div class="{cls}">…</div>`, whatever it holds."""
    while True:
        start = re.search(rf'<div class="{cls}[ "]', markup)
        if not start:
            return markup
        depth, at = 0, start.start()
        for tag in re.finditer(r"<(/?)div\b", markup[at:]):
            depth += -1 if tag[1] else 1
            if not depth:
                markup = markup[:at] + " " + markup[at + tag.end() + 1:]
                break


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

def _runs(documents: dict[str, Any], *, phone: bool = False, notes: tuple[str, ...] = ()) -> dict[str, dict[str, Any]]:
    """`{state: {"markup", "slots": {name: its markup}}}`: each document's The run."""
    return _study(DRAW, f"var docs = {json.dumps(documents)}, notes = {json.dumps({n: True for n in notes})};",
                  f"phone({json.dumps(phone)}); window.innerWidth = {390 if phone else 1280};", """
      var out = {}, slot = S.slot;
      Object.keys(docs).forEach(function (k) {
        var slots = {};
        S.slot = function (name, content) { if (String(content || "")) slots[name] = String(content); return slot(name, content); };
        open(docs[k], "run");
        S.st.openNotes = notes;
        out[k] = {markup: String(S.viewHtml("run")), slots: slots};
      });
      process.stdout.write(JSON.stringify(out));""")


@pytest.fixture(scope="module")
def run_tabs(answers, study_documents):
    """`(documents, The run of each)`, of every state."""
    documents = {**study_documents, **answers[0]}
    return documents, _runs(documents)


def test_everything_details_said_is_on_the_run(run_tabs):
    """Every figure and sentence of today's Details (and of the run's facts), word for word, in every state that has it."""
    documents, got = run_tabs
    for state, d in documents.items():
        said, r, s = _words(got[state]["markup"]), d["results"] or {}, d["status"]
        if d.get("owed"):
            r = {"context": r.get("context")}
        c, f = r.get("context") or {}, r.get("final") or {}
        lines = [c.get("compared_with"), r.get("how_it_ran"), r.get("saved_line"), f.get("next"), f.get("read_twice"), r.get("time_note"),
                 (f.get("recheck") or {}).get("label"), (f.get("recheck") or {}).get("why"), (r.get("check") or {}).get("line"),
                 *(x["says"] for x in r.get("kpis") or [] if x["training"]["start"] is not None), *(r.get("rules") or []), (s.get("ran") or {}).get("used")]
        for line in filter(None, lines):
            assert line in said, (state, line)
        for held, rows in (r.get("by_case") or {}).items():
            for x in rows:
                assert x["case"] in said and (not x["failed"] or f"{x['failed']} failed" in said), (state, held, x["case"])
        for x in (s.get("runs") or {}).get("reasons") or []:
            assert x["words"] in said and x["todo"] in said, (state, x["key"])
            assert not x["runs"] or f"{x['runs']:,} run{'s' if x['runs'] > 1 else ''}" in said, (state, x["key"])
        spent = r.get("spent") if s["phase"] == "done" else s.get("spent")
        if spent:
            assert spent["line"].removeprefix("AI: ") in said and f"{spent['tokens']:,} tokens" in said and f"{spent['requests']} requests" in said, state
        if c.get("cases"):
            assert f"{len(c['cases']['training'])} to learn from · {len(c['cases']['test'])} held back" in said, state
        if c.get("application"):
            assert f"{c['application']['name']} {c['application']['version']}" in said and f"{c['harness']['title']} {c['harness']['version']}" in said, state
        assert "guardrail" not in said and not (s.get("gated_line") and s["gated_line"] in said), (state, "the reason's row says it")
    use, keep = _words(got["use"]["markup"]), _words(got["keep"]["markup"])
    assert "5 min a case · 18 h in total · 1 run a case" in use and "Tour length, lower is better" in use
    assert "16 h 36 min of 18 h" in use and "1,298 in the search · 15 failed" in use and "159 of about 168" in use and "14 of 14" in use
    assert "today’s settings among them" in use and "today’s code among them" in _words(got["code"]["markup"])
    assert "check 1 h 45 min · " in use and "Final check: 5 held-back cases, 8 runs each, read once." in use
    assert documents["use"]["status"]["best"]["line"] in use and documents["keep"]["status"]["best"]["line"] in keep
    assert documents["bakeoff"]["status"]["best"]["line"] not in _words(got["bakeoff"]["markup"]), "no combination beat it: beside a branch that did"
    for said in ("Held-back cases", "Cases it learned from", "Every measure", "Change in Tour length (mean of the paired runs)", "Change in Tour length (of the means)"):
        assert said in use, said
    assert "#/setup/" in got["use"]["slots"]["setup"] and 'data-act="case-list"' in got["use"]["slots"]["setup"]
    assert "Tour length, lower is better, then Longest leg, lower is better" in _words(got["levels"]["slots"]["setup"])
    assert ", then" not in _words(got["use"]["slots"]["setup"])


def test_the_set_up_is_what_the_run_recorded_never_todays_study(run_tabs):
    """Ruling 11: the cases, the application and the harness of the run's own record; absent when it recorded none; the
    settings tuned of its results, of its tries before there are any."""
    documents, got = run_tabs
    older = copy.deepcopy(documents["use"])
    older["study"]["study"]["cases"]["training"] = ["only-one.json"]
    older["study"]["study"]["application_version"] = "99.9"
    older["results"]["context"].update(application=None, harness=None, cases=None)
    early = {**copy.deepcopy(documents["running"]), "results": None}
    none = _with(documents["running"], changed=[{**c, "old": None, "old_text": "None"} for c in documents["running"]["results"]["changed"]])
    none["tries"] = documents["queued"]["tries"]
    page = _runs({"older": older, "early": early, "none": none, "queued": documents["queued"], "use": documents["use"], "code": documents["code"]})
    said = {k: _words(v["slots"]["setup"]) for k, v in page.items()}
    for gone in ("to learn from", "99.9", "Application", "Harness", "Rule", "Longest leg", "1 run a case"):
        assert gone not in said["older"], gone
    assert "5 min a case · 18 h in total" in said["older"] and "Rule" in said["queued"], "one that has not begun runs today's study"
    assert "Candidate moves per stop" in said["early"] and "today 8" in said["early"] and "5 min" not in said["early"]
    assert "Starting point" in said["queued"] and "Candidate moves per stop" in said["queued"]
    for state in ("none", "queued"):
        assert "None" not in said[state] and 'class="trk-today"' not in page[state]["slots"]["setup"], (state, "no value of today yet: the range alone")
    use = page["use"]["slots"]["setup"]
    assert use.count('class="chg is-set"') == 6 and "All 6 settings" in said["use"], "three, and the rest behind a press"
    shown, rest = use.split('class="fold-body"')
    assert shown.count('class="chg is-set"') == 3 and "hidden" in rest[:60]
    opened = _runs({"use": documents["use"]}, notes=("settings",))["use"]["slots"]["setup"]
    assert "hidden" not in opened.split('class="fold-body"')[1][:60] and 'aria-expanded="true"' in opened
    assert "today 8, tried from 2 to 30" in said["use"] and "opt-today" in use and "trk-new" not in use and "17" not in said["use"], "today's value on the range; nothing found"
    assert "Settings tuned" not in said["code"], "a code study tunes none"
    assert got["code"]["slots"]["setup"] == page["code"]["slots"]["setup"]


def test_as_planned_only_when_the_document_says_nothing_else(run_tabs):
    """Only on a run that is done, was not continued, ran exactly the rounds of its plan, had a final check, and whose
    document has neither `how_it_ran` nor `saved_line`."""
    documents, got = run_tabs
    assert not [k for k, v in got.items() if "As planned" in _words(v["markup"]) and (documents[k]["results"] or {}).get("how_it_ran")]
    bare = {}
    for state, d in documents.items():
        bare[state] = copy.deepcopy(d)
        for key in ("how_it_ran", "saved_line"):
            (bare[state]["results"] or {}).pop(key, None)
    planned = {k for k, v in _runs(bare).items() if "As planned" in _words(v["markup"])}
    missing = {"use", "keep", "single", "levels", "same"} - planned
    assert not missing, missing
    for state in ("running", "quiet", "silent", "check", "queued", "stopped", "failed", "gone", "ai-running", "per-group", "skipped", "not-run", "missing", "kinds-owed", "kinds-stopped", "bakeoff", "worse", "code"):
        assert state not in planned, state  # the last two ran 11 of 14 rounds
    use = bare["use"]
    others = {"saved": _with(use, saved_line="The time the search saved went to the final check."), "continued": _changed(use, continued=True),
              "more": _changed(use, rounds={"done": 18}), "fewer": _changed(use, rounds={"done": 13}), "no plan": _changed(use, rounds={"done": 0, "planned": 0})}
    assert not [k for k, v in _runs(others).items() if "As planned" in _words(v["markup"])]


def test_a_continued_run_has_no_hours_it_was_allowed(study_documents):
    """No key says the hours of every continuation: neither *of 18 h* nor a meter, and the set-up's hours are the plan's."""
    d = _changed(study_documents["use"], continued=True)
    live = _changed(study_documents["running"], continued=True, time={"used": "7 min", "now_s": 23109.8})
    got = _runs({"over": d, "live": live, "plain": study_documents["use"]})
    for key in ("over", "live"):
        cost = got[key]["slots"]["cost"]
        assert " of " not in _words(cost) and "meter" not in cost, key
        assert "18 h planned" in _words(got[key]["slots"]["setup"]) and "in total" not in _words(got[key]["slots"]["setup"]), key
    assert "16 h 36 min" in _words(got["over"]["slots"]["cost"]) and "6 h 25 min" in _words(got["live"]["slots"]["cost"]), "all its sessions, not this one's 7 min"
    assert "16 h 36 min of 18 h, final check included" in _words(got["plain"]["slots"]["cost"])


def test_the_time_says_that_it_holds_the_final_check_only_when_the_check_was_run(study_documents):
    """The timeline's check segment, `done`: not planned, running or cut off, and nothing is added up for it."""
    d = study_documents["use"]
    others = {state: _changed(d, timeline=[{**x, "state": state} if x.get("check") else x for x in d["status"]["timeline"]]) for state in ("planned", "running", "cut")}
    others["none"] = _changed(d, timeline=[x for x in d["status"]["timeline"] if not x.get("check")])
    for key, page in _runs({**study_documents, **others, "continued": _changed(d, continued=True)}).items():
        status = {**study_documents, "continued": study_documents["use"]}[key]["status"] if key not in others else {}
        ran = any(x.get("check") and x["state"] == "done" for x in status.get("timeline") or [])
        assert ("final check included" in _words(page["slots"].get("cost", ""))) == ran, key
        if key in ("use", "keep", "worse", "single", "continued"):
            assert ran, key


def test_the_held_back_runs_that_failed_are_a_row_of_their_own(study_documents):
    d = _changed(study_documents["use"], runs={"total": 10, "failed": 0, "reasons": []}, failures=[], gated_line="")
    d["results"]["by_case"]["held"][0]["failed"] = 2
    d["results"]["by_case"]["held"][2]["failed"] = 1
    a, b = (d["results"]["by_case"]["held"][i]["case"] for i in (0, 2))
    said = _words(_runs({"u": d})["u"]["slots"]["wrong"])
    assert f"Runs of the final check failed {a}: 2 runs · {b}: 1 run" in said and "Nothing went wrong" not in said
    clean = _changed(study_documents["use"], runs={"total": 10, "failed": 0, "reasons": []}, failures=[], gated_line="")
    odd = _changed(clean, runs={"failed": 3})
    stopped = _final(clean, {"state": "stopped"})
    got = _runs({"clean": clean, "odd": odd, "stopped": stopped})
    assert "Nothing went wrong" in got["clean"]["markup"] and "Nothing went wrong" not in got["odd"]["markup"] and "Nothing went wrong" not in got["stopped"]["markup"]


def test_the_starting_points_failed_runs_are_reachable(study_documents):
    d = copy.deepcopy(study_documents["use"])
    base = next(c for c in d["tries"]["combinations"] if c["base"])
    base["failed_runs"] = 3
    got = _runs({"with": d, "without": study_documents["use"]})
    assert f'data-act="details" data-arg="{base["id"]}"' in got["with"]["slots"]["wrong"] and "The starting point’s runs" in got["with"]["slots"]["wrong"]
    assert "The starting point’s runs" not in got["without"]["slots"]["wrong"]
    out = _study(DRAW, f"open({json.dumps(d)}, 'run');", f"""
      EK.get = function () {{ return Promise.resolve({{parameters: [], evaluations: [{{ok: false, instance: "x", stage: "screen", failure: "exit code 1", stderr_tail: "no licence"}}]}}); }};
      S.openIs = function () {{}};
      var body = "";
      EK.$ = function (sel) {{ return {{name: sel}}; }}; S.redraw = function (el, markup) {{ body += markup; }};
      EK.openDrawer = function (o) {{ body = String(o.body); S.title = o.title; }};
      S.comboDrawer({json.dumps(base["id"])}).then(function () {{ process.stdout.write(JSON.stringify([S.title, body])); }});""")
    assert out[0] == "The starting point" and "no licence" in out[1] and "the same" not in out[1].lower()


def test_what_is_tuned_is_named(study_documents):
    data = copy.deepcopy(study_documents["use"])
    data["study"]["study"]["vary"] = {"settings": {}, "data": {"truck_km": {}}}
    both = copy.deepcopy(study_documents["use"])
    both["study"]["study"]["vary"]["data"] = {"truck_km": {}}
    said = {k: _words(v["slots"]["setup"]) for k, v in _runs({"data": data, "both": both, "settings": study_documents["use"]}).items()}
    assert "Data tuned" in said["data"] and "settings" not in said["data"].lower().replace("settings tuned", "") and "Settings and data tuned" in said["both"] and "Settings tuned" in said["settings"]


def test_the_settings_files_are_reachable_after_use_and_after_keep(run_tabs):
    documents, got = run_tabs
    for state in ("use", "keep", "worse", "single", "levels", "code", "bakeoff", "skipped", "missing"):
        files = got[state]["slots"]["files"]
        for said in ("Copy a summary", "Open the report", "Save the study as zip", *(d["label"] for d in documents[state]["results"]["downloads"])):
            assert said in _words(files), (state, said)
        for d in documents[state]["results"]["downloads"]:
            assert f"/download/{d['name']}?run=" in files, (state, d["name"])
        assert "view=1" in files and "/download/study" in files
    assert "Settings to use" in _words(got["use"]["slots"]["files"]) and "Show the settings file" in got["use"]["slots"]["files"]
    assert "Show today’s settings" not in got["use"]["slots"]["files"]
    for state in ("keep", "worse", "single"):
        files = _words(got[state]["slots"]["files"])
        assert "Settings to keep" in files and "Show today’s settings" in files and "Settings found, not recommended" in files, state
    assert "Settings found" not in got["not-run"]["slots"]["files"], "nothing was found"
    code = got["code"]["slots"]["files"]
    assert "The code change to use" in _words(code) and f'data-act="details" data-arg="{documents["code"]["results"]["best_id"]}"' in code
    assert "long-haul" in _words(got["kinds-use"]["slots"]["files"])
    for state in ("running", "stopped", "failed", "gone", "queued", "kinds-owed"):
        assert "files" not in got[state]["slots"], state


def test_the_failed_combinations_open_from_their_reason(run_tabs):
    """*3 combinations* goes to them in the table, with their state's chip and their reason's on (a link that can be copied too);
    a reason that names none is no link. One that was never measured opens, with its own sentence."""
    documents, got = run_tabs
    wrong, run = got["use"]["slots"]["wrong"], documents["use"]["status"]["run"]
    assert 'id="went-wrong" tabindex="-1"' in wrong
    links = re.findall(r'<a href="([^"]*)" class="link" data-act="combinations" data-arg="([^"]*)" data-arg2="([^"]*)">([^<]*)</a>', wrong)
    reasons = [x for x in documents["use"]["status"]["runs"]["reasons"] if x["ids"]]
    assert [(html.unescape(h), s, k, w) for h, s, k, w in links] == [
        (f"#/study/t?run={run}&view=combinations&state={x['state']}&why={x['key']}", x["state"], x["key"], f"{x['combinations']} combination{'s' if x['combinations'] > 1 else ''}")
        for x in reasons]
    assert any(not x["ids"] for x in documents["use"]["status"]["runs"]["reasons"]), "the retried runs' is among them, without a link"
    out = _study(DRAW, f"var d = {json.dumps(documents['use'])}; open(d, 'run');", """
      var shown = [], drawers = [], asked = [];
      S.showView = function (name) { shown.push([name, S.st.table.chip, S.st.table.why, S.st.table.filters.length, S.st.table.page]); };
      S.openIs = function (n) { drawers.push(n); };
      S.st.table = S.newTable({}); S.st.table.filters = [{column: "x", op: "is", value: 1}]; S.st.table.page = 3;
      S.combinationActs().combinations({getAttribute: function (k) { return {"data-arg": "out", "data-arg2": "twin"}[k] || null; }});
      var twin = d.status.runs.reasons.filter(function (r) { return r.key === "twin"; })[0].ids[0].id;
      EK.openDrawer = function (o) { drawers.push([o.title, String(o.body)]); };
      EK.fail = function (e) { throw e; };
      EK.get = function (path) { asked.push(path); return Promise.resolve({parent_id: "g009-c0098", parameters: [], evaluations: [], by_case: [], diff: null}); };
      S.comboDrawer(twin).then(function () { process.stdout.write(JSON.stringify({shown: shown, drawers: drawers, asked: asked, id: twin})); });""")
    assert out["shown"] == [["combinations", "out", "twin", 0, 1]], "the chip, the reason, and nothing else in force"
    row = next(r for r in documents["use"]["combinations"]["rows"] if r["id"] == out["id"])
    title, body = out["drawers"][0]
    assert title == f"Combination {row['n']} · round {row['round']}" and row["why"] in _words(body) and out["drawers"][1] == row["n"]
    assert "Came from " in _words(body) and "Case by case" not in body and "Nothing: these are" not in body, "it says nothing of what it does not have"
    assert out["asked"] == [f"/api/studies/t/tries/{out['id']}?run={run}"]


def test_every_combination_of_every_made_up_study_opens_with_the_documents_words_and_counts(study_documents):
    """Its state and its figure or reason, its own sentence word for word, the cells in the cases' order with the document's
    counts, its changed settings; *better* and *use it* nowhere but as the final check's word on the one it checked."""
    out = _study(DRAW, f"var docs = {json.dumps(study_documents)};", """
      var body;
      S.openIs = function () {}; EK.get = function () { return new Promise(function () {}); };
      EK.openDrawer = function (o) { body = [o.title, String(o.body)]; };
      var out = {};
      Object.keys(docs).forEach(function (state) {
        open(docs[state], "combinations"); S.st.gen = 1; out[state] = {};
        ((docs[state].combinations || {}).rows || []).forEach(function (r) { S.comboDrawer(r.id); out[state][r.id] = body; });
      });
      process.stdout.write(JSON.stringify(out));""")
    seen = set()
    for state, documents in study_documents.items():
        d = documents["combinations"] or {}
        for r in d.get("rows", []):
            title, body = out[state][r["id"]]
            said, where = _words(body), (state, r["n"])
            seen.add(r["state"])
            assert title == f"Combination {r['n']} · round {r['round']}" and " ".join(r["why"].split()) in said, where
            assert said.startswith({"running": "Running", "full": "Full look", "quick": "Quick look only", "failed": "Failed", "out": "Left out"}[r["state"]]), where
            if r["state"] in ("full", "quick") and r["change_pct"] is not None:
                assert (" not checked" in said) is (not r["checked"]), where
            assert ("Final check:" in said) is bool(r["checked"]) and not re.search(r"better", said.replace(r["why"], "")), where
            cells = re.findall(r'<i class="is-[a-z]+" title="(.*?): (lower|higher|the same|did not finish|not run)"', body)
            if any(r["cases"][k] for k in ("lower", "higher", "same", "failed")):
                word = {"same": "the same", "failed": "did not finish", None: "not run"}
                assert [(html.unescape(c), w) for c, w in cells] == [(c["case"], word.get(c["outcome"], c["outcome"])) for c in r["cases"]["by_case"]], where
                legend = re.search(r'<div class="case-legend">(.*?)</div>', body, re.S)[1]
                assert {w: n for n, w in re.findall(r"</i>(\d+) ([a-z ]+)</span>", legend)} == {
                    word.get(k, k): str(r["cases"][k]) for k in ("lower", "higher", "same", "failed") if r["cases"][k]}, where
            else:
                assert not cells, where
            if r["settings"]:
                assert body.count('class="chg"') == len(r["differs"]), where
    assert seen == {"running", "full", "quick", "failed", "out"}


def test_any_two_combinations_of_the_made_up_studies_stand_side_by_side(study_documents):
    """Of each study, its best row against one of every state, and back: how many settings differ counted again here, a row per
    measure either has, *use it* only with the one the final check said it of, nothing judged, the reasons word for word."""
    out = _study(DRAW, f"var docs = {json.dumps(study_documents)};", """
      var body;
      S.openIs = function () {}; EK.get = function () { return new Promise(function () {}); };
      EK.openDrawer = function (o) { body = String(o.body); };
      var out = {};
      Object.keys(docs).forEach(function (state) {
        open(docs[state], "combinations"); S.st.gen = 1; out[state] = [];
        var rows = (docs[state].combinations || {}).rows || [], first = rows.filter(function (r) { return r.best || r.checked; })[0] || rows[0], seen = {};
        rows.forEach(function (r) {
          if (r === first || seen[r.state] > 1) return;
          seen[r.state] = (seen[r.state] || 0) + 1;
          [[first, r], [r, first]].forEach(function (two) { body = ""; S.pairDrawer(two[0].id, two[1].id); out[state].push([two[0].id, two[1].id, body]); });
        });
      });
      process.stdout.write(JSON.stringify(out));""")
    states, sentences = set(), 0
    for state, documents in study_documents.items():
        d = documents["combinations"] or {}
        rows = {r["id"]: r for r in d.get("rows", [])}
        for one, two, body in out[state]:
            a, b, said, where = rows[one], rows[two], _words(body), (state, one, two)
            states |= {a["state"], b["state"]}
            assert f"{a['n']} and {b['n']}" in said, where
            if d["settings"] and a["settings"] and b["settings"]:
                names = [s["name"] for s in d["settings"] if a["settings"].get(s["name"]) is not None or b["settings"].get(s["name"]) is not None]
                n = sum(a["settings"].get(x) != b["settings"].get(x) for x in names)
                words = "settings are the same." if not n else f"They differ in all {len(names)} settings." if n == len(names) else f"They differ in {n} of the {len(names)} settings."
                assert words in said, where
                sentences += 1
            else:
                assert "differ in" not in said and "Settings that differ" not in said, where
            goal = next((m["name"] for m in d["measures"] if m["goal"]), None)
            shown = [m for m in d["measures"] if any(m["name"] in r["measures"] or (m["name"] == goal and r["change_pct"] is not None) for r in (a, b))]
            assert body.count('<div class="chg pair-row') >= len(shown) and ("Neither has a result." in said) is (not shown), where
            assert all(m["label"] in said for m in shown), where
            assert all(" ".join(r["why"].split()) in said for r in (a, b)), where
            assert ("use it" in said) is ("use" in (a["checked"], b["checked"])) and ("is-use" in body) is ("use" in (a["checked"], b["checked"])), where
            assert "better" not in said.replace(a["why"], "").replace(b["why"], "") and "undefined" not in body and "NaN" not in body, where
    assert states == {"running", "full", "quick", "failed", "out"} and sentences > 40


def test_the_run_tab_of_a_live_run_counts_as_it_goes(run_tabs):
    """What a poll brings is on the tab, in the cards it changed and no other: the rounds, the runs, the time, the AI's spend."""
    documents, got = run_tabs
    for state, values in {"running": ("5 of 14", "58 of about 168", "551 in the search · 4 failed"), "ai-running": ("4 of 14", "384 in the search · 4 failed", "$0.50 of $1.50")}.items():
        for said in (*values, f"{documents[state]['status']['time']['used']} of 18 h"):
            assert said in _words(got[state]["markup"]), (state, said)
    d = documents["running"]
    later = _changed(d, rounds={"done": 6, "current": 7}, runs={"total": 600, "failed": 5}, time={"used": "7 h 1 min"})
    then = _runs({"x": later, "over": _changed(d, rounds={"done": 15, "current": 16}), "sixty": _changed(d, rounds={"done": 31, "planned": 60, "current": 32})})
    assert "6 of 14" in _words(then["x"]["markup"]) and "600 in the search · 5 failed" in _words(then["x"]["markup"]) and "7 h 1 min of 18 h" in _words(then["x"]["markup"])
    changed = {k for k in then["x"]["slots"] if then["x"]["slots"][k] != got["running"]["slots"][k]}
    assert changed == {"ran", "cost"}, changed
    ran = got["running"]["slots"]["ran"]
    assert ran.count('<i class="is-done"') == 5 and ran.count('<i class="is-now"') == 1 and len(re.findall(r'<i class="(?:is-done|is-now|)"', ran)) == 14, "a tick per planned round"
    assert "rtl-seg is-running" in ran and "is-planned" not in ran and ">now<" in ran, "to where it is now, and nothing to come"
    assert "15 of 14" not in _words(then["over"]["markup"]) and then["over"]["slots"]["ran"].count('<i class="is-done"') == 15
    assert "31 of 60" in _words(then["sixty"]["markup"]) and '<i class="is-done"' not in then["sixty"]["slots"]["ran"], "more than 30: a bar"
    assert "As planned" not in _words(got["running"]["markup"]) and "use it" not in _words(got["running"]["markup"]).lower()
    none = _changed(d, runs={"total": 10, "failed": 0, "reasons": []}, failures=[], gated_line="")
    assert _words(_runs({"x": none})["x"]["slots"]["wrong"]) == "What went wrong Nothing went wrong so far"


def test_what_went_wrong_says_nothing_only_when_nothing_did(run_tabs):
    documents, got = run_tabs
    clean = _changed(documents["use"], runs={"total": 10, "failed": 0, "reasons": []}, failures=[], gated_line="")
    gated = _changed(clean, gated_line="2 combinations broke a rule and do not count.")
    failed = _changed(documents["failed"], runs={"reasons": [], "failed": 0}, failures=[], gated_line="")
    before = copy.deepcopy(documents["use"])
    before["status"].pop("runs")
    none = {"runs": {"total": 10, "failed": 0, "reasons": []}, "failures": [], "gated_line": ""}
    page = _runs({"clean": clean, "gated": gated, "failed": failed, "before": before, "check": _changed(documents["check"], **none),
                  "silent": _changed(documents["silent"], **none), "quiet": _changed(documents["quiet"], **none)})
    assert "wrong" not in page["check"]["slots"], "the final check's failed runs are not in the documents yet"
    assert "wrong" not in page["silent"]["slots"], "its strip says No sign of life"
    assert _words(page["quiet"]["slots"]["wrong"]).endswith("Nothing went wrong so far")
    assert _words(page["clean"]["slots"]["wrong"]) == "What went wrong Nothing went wrong"
    assert "2 combinations broke a rule" in page["gated"]["slots"]["wrong"] and "Nothing" not in page["gated"]["slots"]["wrong"], "no reason says it: the line does"
    assert "wrong" not in page["failed"]["slots"], "its strip says what went wrong: the card does not say that nothing did"
    for f in documents["use"]["status"]["failures"]:
        assert f["message"] in _words(page["before"]["slots"]["wrong"]) and f["todo"] in _words(page["before"]["slots"]["wrong"])
    assert 'data-act="details"' in page["before"]["slots"]["wrong"], "a document without reasons: its failures, and the combinations with failed runs"
    assert "wrong" not in got["queued"]["slots"] and "wrong" not in got["bakeoff"]["slots"]


def test_the_set_up_says_what_decides_in_every_state(run_tabs):
    """The rule's own sentence from the status route, before the final check too; what it is of behind its (i)."""
    documents, got = run_tabs
    opened = _runs(documents, notes=("decides",))
    for state, d in documents.items():
        rule, setup = d["status"]["rule"], got[state]["slots"]["setup"]
        said = _words(setup)
        assert (f"Decides {rule} i" in said) if rule else "Decides" not in said, state
        assert "which the search never saw." not in setup and "how likely" not in setup, state
        if rule:
            assert d["status"]["rule_note"] + " The final check runs the best combination " in _words(opened[state]["slots"]["setup"]), state
            assert re.search(r"The final check runs the best combination and today’s (settings|code|data) on the held-back cases, which the search never saw\.",
                             _words(opened[state]["slots"]["setup"])), state
    assert documents["running"]["status"]["rule"] == "Use when the chance of a gain is at least 95 %."
    assert documents["use"]["status"]["rule"] == documents["use"]["results"]["final"]["rule"]
    assert "Decides" not in _runs({"x": _changed(documents["use"], rule=None)})["x"]["slots"]["setup"], "a document from before"


def test_about_so_many_stands_only_beside_rounds_that_are_planned(run_tabs):
    """A timeline that goes on beyond the planned rounds: no *of 14* and no *of about 168*, and a start says no number."""
    documents = run_tabs[0]
    d = _with(documents["running"], planned={"combinations": 168})
    beyond = _changed(d, rounds={"planned": 5})
    got = {k: _words(v["slots"]["ran"]) for k, v in _runs({"in": d, "beyond": beyond}).items()}
    assert "of about 168" in got["in"] and "of 14" in got["in"]
    assert "about 168" not in got["beyond"] and "Combinations" in got["beyond"]
    starting = {"phase": "starting", "life": {"note": "ok"}}
    heads = _strips({"in": _changed(documents["running"], **starting, rounds={"done": 0, "current": None}),
                     "beyond": _changed(documents["running"], **starting, rounds={"done": 0, "current": None, "planned": 5})})
    assert "Then 14 rounds and the final check" in _words(heads["in"]["strip"])
    assert "Then the search and the final check" in _words(heads["beyond"]["strip"]) and "5 rounds" not in _words(heads["beyond"]["strip"])


def test_the_chart_and_the_run_of_a_silent_run_end_where_the_strip_does(study_documents):
    d = study_documents["silent"]
    ok = _changed(d, life={"note": "ok"})
    got = _overviews({"silent": d, "ok": ok})
    chart = {k: v["slots"]["chart"] for k, v in got.items()}
    end = {k: float(re.findall(r"H([\d.]+)", re.search(r'class="bc-best" d="([^"]+)"', c)[1])[-1]) for k, c in chart.items()}
    assert end["silent"] < end["ok"] and "bc-ring" in chart["ok"] and "bc-ring" not in chart["silent"]
    ran = {k: float(re.search(r'class="rtl-seg is-running"[^>]*calc\(([\d.]+)%', v["run"])[1]) for k, v in got.items()}
    assert ran["silent"] < ran["ok"]
    assert len(re.findall(r'class="bc-number"', chart["silent"])) < len(re.findall(r'class="bc-number"', chart["ok"]))


def test_a_kind_of_cases_cards_name_the_kind(kinds):
    """The run's own times are not a kind's: every card with a kind's figures names it."""
    got = _runs(kinds)
    for name, page in got.items():
        for slot in ("setup", "ran", "wrong", "cost"):
            assert name in _words(page["slots"][slot])[:60], (name, slot)
        assert "As planned" not in page["markup"], "its run goes on"
        assert (">now<" in page["slots"]["ran"]) == (name == "long-haul"), (name, "a kind that has ended has its end, though the run goes on")


def test_the_run_reads_the_final_check_only_when_it_has_arrived(run_tabs):
    owed = {**run_tabs[0]["recheck"], "owed": True}
    got = _runs({"read": run_tabs[0]["recheck"], "owed": owed})
    assert "Check again" in got["read"]["markup"] and 'data-act="recheck"' in got["read"]["markup"]
    for said in ("Check again", "For a firmer answer", "Held-back cases", "As planned", "Ran all"):
        assert said not in got["owed"]["markup"], said
    assert {"setup", "ran", "wrong", "cost"} == set(got["owed"]["slots"])


def test_a_campaigns_windows_are_under_how_it_ran(study_documents):
    d = copy.deepcopy(study_documents["keep"])
    d["study"]["campaign"] = {"history_by_run": {d["status"]["run"]: "Ran in its windows: Sat 00:04 – Sun 09:27"}}
    assert "Ran in its windows: Sat 00:04 – Sun 09:27" in _words(_runs({"k": d})["k"]["slots"]["ran"])


def test_words_of_any_length_stay_whole_on_the_run(study_documents):
    long = ("An error that says very much. " * 30).strip()
    d = _changed(study_documents["use"])
    d["status"]["runs"]["reasons"][0].update(words=long, todo=long)
    d["results"]["context"].update(compared_with=long, application={"name": "x" * 200, "version": None}, harness=None)
    page = _runs({"u": d}, phone=True)["u"]["markup"]
    assert _words(page).count(long) == 3 and "x" * 200 in page and "undefined" not in page


# ---------------------------------------------------------------------------
# Combinations (what the table does with documents written by hand: `test_app_table.py`)
# ---------------------------------------------------------------------------

def _tables(documents: dict[str, Any], script: str = "") -> dict[str, str]:
    """`{state: markup}`: the tab of every state, whole; `script` runs on the open page first (`S.st.table` is the table's state)."""
    return _study(DRAW, f"var docs = {json.dumps(documents)};", """
      var out = {};
      Object.keys(docs).forEach(function (state) {
        open(docs[state], "combinations");
        S.st.table = S.newTable({});
        """ + script + """
        out[state] = String(S.viewHtml("combinations"));
      });
      process.stdout.write(JSON.stringify(out));""")


def _rows_of(markup: str) -> list[str]:
    body = markup[markup.index('<tbody id="combo-rows">'):markup.index("</tbody>")]
    return re.findall(r"<tr .*?</tr>", body, re.S)


def test_the_table_of_every_study_says_its_own_counts_and_rows(study_documents):
    for state, markup in _tables(study_documents).items():
        if state == "bakeoff":
            continue
        doc = study_documents[state]["combinations"]
        shown = {k: int(n.replace(",", "")) for k, n in re.findall(r'class="seg-chip" data-act="chip" data-arg="(\w+)"[^>]*>.*?<b>([\d,]*)</b>', markup)}
        assert shown == doc["counts"], state
        hidden = re.search(r'data-arg="running"[^>]*>', markup)[0]
        assert (" hidden" in hidden) == (not doc["live"]), (state, "Running only while it runs")
        rows = _rows_of(markup)
        assert len(rows) == min(25, doc["counts"]["all"]), state
        for row in rows:
            one = next(r for r in doc["rows"] if f'data-arg="{r["id"]}"' in row)
            said = _words(row)
            assert said.startswith(f"{one['n']} "), (state, said)
            assert html.escape(one["why"], quote=False) in row.replace("&#39;", "'") if one["why"] else "c-why" in row, (state, said)
        if doc["counts"]["all"]:
            assert f"1 to {len(rows)} of {doc['counts']['all']} · sorted by tour length, full looks first" in _words(markup)


def test_only_the_checked_row_carries_a_decision_and_best_so_far_only_while_live(study_documents):
    """Over every decision, on every row of the run (all pages): no other row has a judgement, and before the check decided none has."""
    word = {"use": "Final check: use it", "keep": "Final check: keep", "worse": "Final check: worse", "single": "Final check: one case"}
    big = {k: copy.deepcopy(v) for k, v in study_documents.items() if v["combinations"]["rows"]}
    seen = set()
    all_rows = _study(DRAW, f"var docs = {json.dumps(big)};", """
      var out = {};
      Object.keys(docs).forEach(function (state) {
        open(docs[state], "combinations");
        var d = docs[state].combinations;
        out[state] = EK.comboTable({cols: S.table.columns(d), rows: d.rows, sort: {}, picks: [], direction: "lower", scale: 5, live: d.live, href: function () { return "#"; }}).rows
          .map(function (r) { return r.cells[2]; });
      });
      process.stdout.write(JSON.stringify(out));""")
    for state, cells in all_rows.items():
        doc = big[state]["combinations"]
        for row, cell in zip(doc["rows"], cells):
            said = _words(cell)
            if row["checked"]:
                seen.add(row["checked"])
                assert said == word[row["checked"]] and ("is-use" in cell) == (row["checked"] == "use"), (state, said)
            elif doc["live"] and row["best"]:
                seen.add("best")
                assert said == "Best so far", state
            else:
                assert said == {"running": "Running", "full": "Full look", "quick": "Quick look only", "failed": "Failed", "out": "Left out"}[row["state"]], (state, said)
        judged = [c for c in cells if "Final check" in c or "Best so far" in c]
        assert len(judged) == sum(1 for r in doc["rows"] if r["checked"] or (doc["live"] and r["best"])) <= 1, state
    assert seen == {"use", "keep", "worse", "single", "best"}


def test_a_row_on_fewer_cases_is_hollow_and_says_todays_value_on_those(study_documents):
    markup = _tables({"use": study_documents["use"]}, 'S.st.table.chip = "quick";')["use"]
    doc = study_documents["use"]["combinations"]
    for tr in _rows_of(markup):
        row = next(r for r in doc["rows"] if f'data-arg="{r["id"]}"' in tr)
        assert tr.count("is-few") == len(row["measures"]) and "is-hollow" in tr
        there = "this case" if row["on"] == 1 else f"these {row['on']} cases"
        assert len(re.findall(rf'title="today [^"]* on {there}"', tr)) == len(row["today"])
    full = _rows_of(_tables({"use": study_documents["use"]}, 'S.st.table.chip = "full";')["use"])
    assert len(full) == 25 and not any("is-few" in tr or "is-hollow" in tr for tr in full)


def test_the_reasons_are_the_second_chips_of_failed_and_left_out(study_documents):
    d = study_documents["use"]
    out = _tables({"use": d}, 'S.st.table.chip = "failed"; S.st.table.why = "time";')["use"]
    second = re.search(r'<div class="seg-chips is-reasons".*?</div>', out, re.S)[0]
    said = re.findall(r'data-arg="([^"]*)" aria-pressed="(\w+)"[^>]*><span>([^<]*)</span> <b>(\d+)</b>', second)
    failed = [x for x in d["status"]["runs"]["reasons"] if x["state"] == "failed"]
    assert [(k, int(n)) for k, _, _, n in said] == [(x["key"], x["combinations"]) for x in failed]
    assert len({words for _, _, words, _ in said}) == len(said), "two reasons of one name are told apart by their words"
    assert [k for k, on, _, _ in said if on == "true"] == ["time"]
    assert len(_rows_of(out)) == next(x["combinations"] for x in failed if x["key"] == "time")
    assert "is-reasons" not in _tables({"use": d})["use"] and "is-reasons" not in _tables({"use": d}, 'S.st.table.chip = "full";')["use"]
    retried = [x for x in d["status"]["runs"]["reasons"] if not x["ids"]]
    assert retried and not any(x["key"] in second for x in retried), "a reason without combinations is no chip"


def test_see_them_goes_to_the_near_ones_and_the_best_sorted_by_the_goal(overviews):
    documents, got, _ = overviews
    chart = got["use"]["slots"]["chart"]
    run, near = documents["use"]["status"]["run"], documents["use"]["results"]["near"]
    link = re.search(rf'href="#/study/t\?run={run}&amp;view=combinations&amp;state=full" class="link" data-act="combinations" data-arg="full" data-floor="([^"]*)">See them<', chart)
    assert near["count"] and float(link[1]) == near["floor_pct"], "the key itself"
    seen = 0
    for state in ("use", "keep", "worse", "single", "code"):
        near = documents[state]["results"].get("near")
        if not near:
            continue
        seen += 1
        shown = _study(DRAW, f"var d = {json.dumps(documents[state])};", f"""
          open(d, "combinations"); S.st.table = S.newTable({{}}); S.showView = function () {{}};
          S.combinationActs().combinations({{getAttribute: function (k) {{ return {{"data-arg": "full", "data-floor": "{near["floor_pct"]!r}"}}[k] || null; }}}});
          process.stdout.write(JSON.stringify(S.table.rows(d.combinations, S.st.table)));""")
        assert len(shown) == near["count"] + 1 and sum(r["best"] for r in shown) == 1 and all(r["state"] == "full" for r in shown), state
    assert seen >= 2


def test_a_study_without_combinations_yet_says_so_and_a_filter_that_leaves_none_says_which(study_documents):
    assert "Waiting for its turn." in _words(_tables({"queued": study_documents["queued"]})["queued"])
    out = _tables({"use": study_documents["use"]}, """S.st.table.chip = "failed"; S.st.table.why = "time"; S.st.table.filters = [{column: "m:tour_length", op: "above", value: 90}];""")["use"]
    said = _words(out)
    assert "Nothing matches: Failed · Out of time · Tour length at least 90 % lower." in said and 'data-act="table-clear"' in out and "sorted by" not in said
    assert 'title="Combinations without a percent are left out."' in out


def test_the_table_of_a_kind_of_case_is_its_own(kinds):
    for name, markup in _tables(kinds).items():
        doc = kinds[name]["combinations"]
        assert len(_rows_of(markup)) == min(25, doc["counts"]["all"]), name


def test_the_cards_of_every_study_say_what_its_rows_do(study_documents):
    """Every combination of every state as a card: the document's counts, its number, its reason word for word, the settings
    that are not today's and none else, and a decision only on the one the final check checked."""
    word = {"use": "Final check: use it", "keep": "Final check: keep", "worse": "Final check: worse", "single": "Final check: one case"}
    states = {"running": "Running", "full": "Full look", "quick": "Quick look only", "failed": "Failed", "out": "Left out"}
    for state, markup in _tables(study_documents, "phone(true); S.st.table.page = 99;").items():
        doc = study_documents[state]["combinations"]
        if state == "bakeoff" or not doc["rows"]:
            continue
        shown = {k: int(n.replace(",", "")) for k, n in re.findall(r'class="seg-chip" data-act="chip" data-arg="(\w+)"[^>]*>.*?<b>([\d,]*)</b>', markup)}
        assert shown == doc["counts"], state
        assert "<table" not in markup and "undefined" not in markup and "NaN" not in markup, state
        cards = {re.search(r'data-arg="([^"]*)"', c)[1]: c for c in re.findall(r"<article .*?</article>", markup, re.S)}
        rows = {r["id"]: r for r in doc["rows"]}
        assert set(cards) == set(rows), state
        assert f"{doc['counts']['all']} combinations shown" in _words(markup), state
        for key, card in cards.items():
            row, said = rows[key], _words(card)
            expected = word[row["checked"]] if row["checked"] else "Best so far" if doc["live"] and row["best"] else states[row["state"]]
            assert said.startswith(f"{row['n']} {expected}"), (state, said)
            assert not row["why"] or row["why"] in said, (state, said)
            assert card.count("cc-chg") == (len(row["differs"]) if row["settings"] else 1 if row.get("diff_stat") else 0), (state, said)
        assert sum("Final check" in c or "Best so far" in c for c in cards.values()) == sum(1 for r in doc["rows"] if r["checked"] or (doc["live"] and r["best"])), state
