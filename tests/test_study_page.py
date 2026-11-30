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
    """The verdict's line whole on a desktop; live, best so far with Not checked yet, and never *use* or *better*."""
    for state, sizes in drawn.items():
        compact, whole = _words(sizes["wide"]["compact"]), _words(sizes["wide"]["strip"])
        line = (study_documents[state]["results"] or {}).get("final", {}).get("line")
        if study_documents[state]["status"]["phase"] == "done":
            assert line and re.sub(r"\s", "", line) in re.sub(r"\s", "", compact), state
        head = compact.split(" Stop")[0].split(" Save settings")[0].split(" Remove")[0]
        assert head in whole, (state, head, whole)
        acts = re.findall(r'data-act="([^"]+)"', sizes["wide"]["compact"])
        assert acts == (["stop"] if state in LIVE else ["save-settings"] if state in ("use", "levels") else []), (state, acts)
        if state in LIVE:
            for size in ("wide", "phone"):
                said = _words(sizes[size]["compact"]).lower()
                assert "better" not in said.replace("nothing better yet", "") and "use it" not in said, (state, said)
    assert "Not checked yet" in drawn["running"]["wide"]["compact"] and "pulse" in drawn["running"]["wide"]["compact"]


def test_on_a_phone_a_decision_is_its_word_and_the_verdicts_two_figures(drawn, study_documents):
    for state, figures in {"use": "3.4 % lower · about 98 %", "keep": "1.3 % lower · about 91 %", "worse": "1.9 % higher · about 1 %",
                           "single": "4.7 % lower", "levels": "", "code": "3.1 % lower · almost certain"}.items():
        said = _words(drawn[state]["phone"]["compact"])
        final = study_documents[state]["results"]["final"]
        assert said.endswith("The answer") and final["line"][:20] not in said, (state, said)
        assert figures in said if figures else "%" not in said, (state, said)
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
        if time["ended"]:
            assert f"Study · {time['started']} to {time['ended']} " in said, (state, said)
        elif time["started"]:
            assert f"Study · started {time['started']} " in said, (state, said)
        assert "goal: lower tour length" in said, (state, said)
