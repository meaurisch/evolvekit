"""The app's page (`evolvekit/app/static/`): the design's tokens, the word
rules, and that every file the page loads exists and ships with the package."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "evolvekit" / "app" / "static"

# The approved token list (hand-over pack, round 12): name -> (light, dark).
COLOURS = {
    "surface-page": ("#FDFBFC", "#1A1219"), "surface-panel": ("#F5EEF2", "#261B24"),
    "surface-raised": ("#FFFFFF", "#2E212B"), "surface-wash": ("#FBE4EE", "#45263A"),
    "ink-1": ("#1A1218", "#F7EEF3"), "ink-2": ("#5E525A", "#BFAEB9"), "ink-3": ("#73666E", "#A8969F"),
    "line-rule": ("#E2D7DD", "#3F2F3B"), "line-edge": ("#8C7F87", "#86737F"),
    "accent": ("#FF8A3D", "#FF8A3D"), "accent-ink": ("#A84400", "#FF8A3D"), "accent-line": ("#C65300", "#FF8A3D"),
    "on-accent": ("#1A1218", "#1A1219"), "accent-band": ("#FFE8D9", "#4A2B22"),
    "good": ("#1D6B40", "#7CD39C"), "good-tint": ("#E1F1E6", "#1D3326"),
    "warning": ("#7A5400", "#F1C55A"), "warning-tint": ("#FDF0CF", "#3A2D14"),
    "critical": ("#B02A2A", "#FF8F80"), "critical-tint": ("#FBE6DF", "#4A1F1C"),
    "focus": ("#A84400", "#FF8A3D"), "pepper-rim": ("transparent", "#EADBE3"),
}
OTHER = ["type-display", "type-title", "type-heading", "type-body", "type-small", "type-label", "type-data",
         *(f"space-{i}" for i in range(1, 9)), "radius-0", "radius-1", "radius-2", "radius-full", "elev-1", "elev-2",
         "dur-fast", "dur-base", "dur-slow", "dur-ambient", "ease-standard", "ease-enter", "ease-exit"]


def _blocks(css: str) -> dict[str, dict[str, str]]:
    """selector -> {variable: value} for every rule that sets variables."""
    out: dict[str, dict[str, str]] = {}
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        found = dict(re.findall(r"--([a-z0-9-]+)\s*:\s*([^;]+);", body))
        if found:
            out.setdefault(selector.strip(), {}).update({k: v.strip() for k, v in found.items()})
    return out


def test_every_token_is_a_css_variable_in_both_themes():
    blocks = _blocks((STATIC / "css" / "tokens.css").read_text(encoding="utf-8"))
    light, dark, follows = blocks[":root"], blocks[':root[data-theme="dark"]'], blocks[':root:not([data-theme="light"])']
    for name, (lv, dv) in COLOURS.items():
        assert light[name].upper() == lv.upper(), name
        assert dark[name].upper() == dv.upper(), name
        assert follows[name].upper() == dv.upper(), f"{name}: the dark theme the computer asks for differs from ?theme=dark"
    for name in OTHER:
        assert name in light, name
    assert {"elev-1", "elev-2"} <= set(dark)


def test_reduced_motion_stops_everything_ambient():
    css = (STATIC / "css" / "tokens.css").read_text(encoding="utf-8")
    reduced = css[css.index("prefers-reduced-motion"):]
    block = _blocks(reduced)[":root"]
    assert block["dur-ambient"] == "0ms" and block["dur-base"] == "0ms" and block["dur-slow"] == "120ms"


@pytest.mark.parametrize("font", ["YoungSerif-Regular.woff2", "Overpass-Variable.woff2", "OverpassMono-Variable.woff2"])
def test_the_fonts_ship_with_their_licences(font):
    path = STATIC / "fonts" / font
    assert path.read_bytes()[:4] == b"wOF2"
    licence = STATIC / "fonts" / ("OFL-" + font.split("-")[0] + ".txt")
    assert "SIL OPEN FONT LICENSE" in licence.read_text(encoding="utf-8").upper()


# ---------------------------------------------------------------------------
# the page's scripts
# ---------------------------------------------------------------------------

SCRIPTS = sorted((STATIC / "js").rglob("*.js"))
SOURCE = "\n".join(p.read_text(encoding="utf-8") for p in SCRIPTS)

COMPONENTS = [
    "appBar", "button", "notice", "toast", "undoBar", "studyCard", "dropZone", "kindChoice", "caseStrip", "summaryRow",
    "planBar", "tuneDrawer", "settingRow", "infoTip", "goalPicker", "serviceChoice", "numberUnit", "statusStrip",
    "runTimeline", "intervalStrip", "verdictMark", "bestChart", "chartLegend", "casesView", "settingsPanel", "hoverCard",
    "companion", "assistantDrawer", "proposalCard", "chatBubble", "compareView", "casePair", "runList", "lockedPage",
    "viewTabs", "textInput", "pepper", "mark", "compactStrip", "reservedPlace", "readouts", "meter", "infoNote", "liveTimeline",
    "ranTimeline", "rangeBand", "whyKeep", "trackRow", "caseBars", "measureBars", "failBar",
    "card", "fold", "todayRow", "planRow", "reasonRow",
    "stateMark", "goalBar", "comboTable", "chips", "filterRow", "filterPanel", "filterCondition", "columnsPanel", "pickedBar",
]


@pytest.mark.parametrize("name", COMPONENTS)
def test_every_component_of_the_design_is_one_function_with_its_name(name):
    assert re.search(rf"(EK\.{name}\s*=|function {name}\s*\()", SOURCE), f"{name}: no function of that name in static/js"


def test_the_page_loads_only_files_that_exist_and_ship():
    import tomllib

    page = (STATIC / "app.html").read_text(encoding="utf-8")
    loaded = re.findall(r'(?:src|href)="(static/[^"]+)"', page)
    assert loaded, "the page loads its scripts and styles"
    globs = tomllib.loads((STATIC.parents[2] / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]["evolvekit"]
    for rel in loaded:
        path = STATIC / rel[len("static/"):]
        assert path.is_file(), rel
        inside = path.relative_to(STATIC.parents[1]).as_posix()
        assert any(Path(inside).match(g) for g in globs), f"{rel} is not in pyproject's package-data"
    for script in SCRIPTS:
        assert f"static/js/{script.relative_to(STATIC / 'js').as_posix()}" in loaded, f"{script.name} is never loaded"
    assert "http://" not in page and "https://" not in page, "nothing loads from the internet"
    for css in (STATIC / "css").glob("*.css"):
        assert not re.search(r"url\(\s*['\"]?https?:", css.read_text(encoding="utf-8")), css.name


def test_every_script_parses():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not on PATH")
    for script in SCRIPTS:
        done = subprocess.run([node, "--check", str(script)], capture_output=True, text=True)
        assert done.returncode == 0, f"{script.name}: {done.stderr}"


BANNED = ["KPI", "seed", "generation", "instance", "config", "baseline", "confidence interval", "p-value"]
"""Words never on screen (the design's word rules); SQL only inside the expert box."""


def _without_code(text: str) -> str:
    """A template literal with its ${...} parts (code, braces nested) taken out."""
    out, depth, i = [], 0, 0
    while i < len(text):
        if depth == 0 and text.startswith("${", i):
            depth, i = 1, i + 2
            continue
        if depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
            if depth == 0:
                out.append(" ")
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _visible_strings(source: str) -> list[str]:
    """The string literals of the page's scripts that hold words: what can reach the screen."""
    found = re.findall(r'"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`|' + r"'((?:[^'\\\n]|\\.)*)'", source)
    out = []
    for a, b, c in found:
        text = _without_code(a or b or c)
        text = re.sub(r"<[^>]*>", " ", text)
        if re.search(r"[A-Za-z]{3,} [A-Za-z]{2,}", text):
            out.append(text)
    return out


@pytest.mark.parametrize("word", BANNED)
def test_no_banned_word_reaches_the_screen(word):
    strings = _visible_strings(SOURCE) + _visible_strings((STATIC / "app.html").read_text(encoding="utf-8"))
    hits = [s for s in strings if re.search(rf"\b{re.escape(word)}s?\b", s, re.I)]
    assert not hits, f"{word!r} on screen: {hits[:3]}"


def test_sql_shows_only_in_the_expert_box():
    hits = [s for s in _visible_strings(SOURCE) if re.search(r"\bSQL\b", s)]
    allowed = ("for experts", "SQL returning", "(SQL", "the SQL")
    assert hits and all(any(a in s for a in allowed) for s in hits), hits


def test_every_route_the_old_page_used_is_still_reachable():
    """Everything the app could do stays reachable: each API route has a caller in the page."""
    from evolvekit.app import api

    unused = {
        "/api/harnesses/{}",  # read by tests and tools, never by the page (as before the redesign)
    }
    for method, pattern, _ in api.ROUTES:
        literal = re.sub(r"\(\?P<\w+>\[\^/\]\+\)", "{}", pattern.pattern)
        if literal in unused:
            continue
        words = [part for part in literal.split("/") if part and part != "{}" and part not in ("api", "studies")]
        if not words:  # /api/studies/{slug}: the study itself, read and changed through EK.studyPath(slug)
            assert "EK.studyPath(" in SOURCE
            continue
        last = words[-1]
        assert re.search(rf"[\"'/]{re.escape(last)}[\"'/?]", SOURCE), f"{method} {literal}: nothing in the page calls it"


# ---------------------------------------------------------------------------
# the verdict: rendered from the results document, never composed on the page
# ---------------------------------------------------------------------------

STUDY_PAGE = "".join(p.read_text(encoding="utf-8") for p in sorted((STATIC / "js" / "pages").glob("study*.js")))
"""The Study page is one page in seven files (`study.js` and `study-*.js`)."""


def _strip_branches(source: str) -> str:
    """The body of the status strip's `strip()`: where the headline is chosen."""
    return _page_function(source, "strip")


def test_the_study_page_headline_is_the_verdict_line_and_advice():
    """Design 3.4: the page's headline and the sentence under it are the
    results document's `final.line` and `final.advice`, verbatim."""
    body = _strip_branches(STUDY_PAGE)
    finished = body[body.index('d === "use"'):]
    heads, subs = re.findall(r"head: ([^,]+),", finished), re.findall(r"sub: ([^,]+),", finished)
    assert len(heads) >= 7 and set(heads) == {"verdictHead(f)"}, heads
    assert len(subs) == len(heads) and set(subs) == {"verdictSub(f)"}, subs
    assert "function verdictHead" in STUDY_PAGE and "f.line" in STUDY_PAGE[STUDY_PAGE.index("function verdictHead"):]
    assert "f.advice" in STUDY_PAGE[STUDY_PAGE.index("function verdictSub"):]
    for old in ("EK.better(f.mean)", "on one case", "One case gives no range, so no answer.", "but not sure enough"):
        assert old not in finished, f"the page composes its own verdict again: {old!r}"


def test_the_home_card_speaks_the_verdicts_words():
    """One world: a finished card's lines are the verdict's `line` and `advice`
    (the home document's `verdict`), its label the state line's words; the card
    composes no verdict of its own."""
    words = (STATIC / "js" / "words.js").read_text(encoding="utf-8")
    card = words[words.index("EK.cardOf = function"):]
    finished = card[card.index('s.kind === "finished"'):card.index('s.kind === "stopped"')]
    assert "v.line" in finished and "v.advice" in finished and "v.says" in finished, finished
    assert "s.verdict" in finished
    for old in ("EK.answerWords", "EK.verdictWord", "EK.better", "on one case", "No answer"):
        assert old not in finished, f"the card composes its own verdict again: {old!r}"


def test_no_figure_on_the_study_page_says_better():
    """The same number, one way: one decimal, "lower"/"higher" by the measure's
    direction, in the combinations' table and the held-back table; "better" only inside the line."""
    parts = (STATIC / "js" / "parts.js").read_text(encoding="utf-8")
    table = parts[parts.index("EK.goalBar = function"):parts.index("EK.chips = function")]
    assert "EK.better" not in table and "EK.change(pct, o.direction)" in table and "on the cases it learned from" in table
    assert "EK.change(x.change_pct" in STUDY_PAGE, "the held-back table: one decimal, the measure's direction"
    assert "mean of the paired runs" in STUDY_PAGE, "the table's column says what its figure is"
    drawer = (STATIC / "js" / "pages" / "study-drawer.js").read_text(encoding="utf-8")
    assert "EK.better" not in drawer and "EK.change(row.change_pct, direction())" in drawer, "the combination drawer: one decimal and the direction, in every row"
    assert "Details shows" not in STUDY_PAGE and "${r.final.line}" not in STUDY_PAGE, "the line is the headline, once"


def test_the_change_words_round_like_the_report():
    """`EK.change` in core.js, run under node: the report's `_change` words."""
    import json
    import shutil
    import subprocess

    from evolvekit.app.report import _change

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not on PATH")
    core = (STATIC / "js" / "core.js").read_text(encoding="utf-8")
    cases = [(4.78, "lower"), (-7.43, "lower"), (7.46, "higher"), (0.01, "lower"), (None, "lower")]
    script = ("var window = {}, document = {addEventListener: function () {}}, navigator = {}, location = {href: 'http://127.0.0.1/', hash: '', search: ''};\n"
              + core + "\nconsole.log(JSON.stringify(" + json.dumps(cases) + ".map(function (c) { return window.EK.change(c[0], c[1]); })));")
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [_change(v, d) for v, d in cases]


def test_the_verdict_words_are_escaped_once():
    """`EK.figures` (the headline's path), run under node: an apostrophe is one
    `&#39;`, never an entity whose digits were wrapped as a figure, and markup in
    the words stays text."""
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not on PATH")
    core = (STATIC / "js" / "core.js").read_text(encoding="utf-8")
    lines = ["at worst 0.3 % worse than your starting point (Demo tour's own defaults).", "<b>&</b> 12"]
    script = ("var window = {}, document = {addEventListener: function () {}}, navigator = {}, location = {href: 'http://127.0.0.1/', hash: '', search: ''};\n"
              + core + "\nconsole.log(JSON.stringify(" + json.dumps(lines)
              + ".map(function (t) { var E = window.EK; return String(E.html`<p>${E.figures(t)}</p>`); })));")
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    tour, markup = json.loads(done.stdout)
    assert tour == ('<p>at worst <span class="fig">0.3 %</span> worse than your starting point'
                    " (Demo tour&#39;s own defaults).</p>"), tour
    assert markup == '<p>&lt;b&gt;&amp;&lt;/b&gt; <span class="fig">12</span></p>', markup


# ---------------------------------------------------------------------------
# persona round 1 (code studies): a run that starts or ends while the page is
# open, one best so far, a code study's words, no figure where no run differed,
# nothing pushed off the right edge
# ---------------------------------------------------------------------------

COMPARE_PAGE = (STATIC / "js" / "pages" / "compare.js").read_text(encoding="utf-8")
NODE_GLOBALS = ("var window = {}, document = {addEventListener: function () {}}, navigator = {}, "
                "location = {href: 'http://127.0.0.1/', hash: '', search: ''};")


def _page_function(js: str, name: str) -> str:
    """The source of one of a page's two-space-indented functions."""
    start = js.index(f"  function {name}(")
    return js[start:js.index("\n  }\n", start) + 4]


def _node(*parts: str):
    """Run the page's own scripts and `parts` under node; the last part prints JSON."""
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not on PATH")
    scripts = [(STATIC / "js" / name).read_text(encoding="utf-8") for name in ("core.js", "parts.js", "words.js")]
    script = "\n".join([NODE_GLOBALS, *scripts, "var EK = window.EK, html = EK.html, S = (EK.study = {});", *parts])
    done = subprocess.run([node, "-"], input=script, capture_output=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_study_page_notices_a_new_run_and_a_runs_end():
    """Persona round 1, F4: after a bake-off started from the terminal the Study page kept the first
    run's verdict and "Past runs (1)", and its runs drawer said "running · 10 min left" of a finished
    run. The page asks the runs route while it is open, live run or not; it moves to a new run when it
    showed the newest one; the header, the notices and an open runs drawer follow every change."""
    assert 'EK.studyPath(st.slug, "/runs")' in STUDY_PAGE
    assert "if (!S.st.status || !isLive()) return;" not in STUDY_PAGE, "the poll no longer stops once no run is live"
    watch = _page_function(STUDY_PAGE, "watchRuns")
    assert "newerRun(" in watch and "follow(" in watch and 'EK.drawerKind() === "runs"' in watch
    assert "drawHead()" in watch and "drawNotices()" in watch
    assert "study-head" in _page_function(STUDY_PAGE, "drawHead") and "notices()" in _page_function(STUDY_PAGE, "drawNotices")
    drawer = _page_function(STUDY_PAGE, "runsDrawer")
    assert 'kind: "runs"' in drawer and "watchRuns(true)" in drawer, "the drawer opens on what is known, then on a fresh list, whatever is out"
    out = _node(_page_function(STUDY_PAGE, "newerRun"), _page_function(STUDY_PAGE, "runsKey"), """
      var a = {id: "a", kind: "finished", line: "finished · not proven"}, b = {id: "b", kind: "running", line: "running · 1 min left"};
      process.stdout.write(JSON.stringify({
        follows: newerRun([a], [a, b], "a"), same: newerRun([a, b], [a, b], "b"),
        older: newerRun([{id: "0"}, a], [{id: "0"}, a, b], "0"), first: newerRun([], [a], ""),
        ended: runsKey([a, b]) !== runsKey([a, Object.assign({}, b, {kind: "finished", line: "finished · probably better"})]),
        still: runsKey([a, b]) === runsKey([a, Object.assign({}, b)])}));""")
    assert out == {"follows": "b", "same": None, "older": None, "first": None, "ended": True, "still": True}, out


def test_the_strip_shows_the_one_best_so_far_in_study_status_words():
    """Persona round 1, F3: the strip said "Best so far: 8.99 % better" (the Tries digest's figure) while
    `study status` said "0.4 % lower". The strip reads the status document's `best` -- `pct` to decide,
    `says` to say it -- and says on which cases it is; the chart's line is that very figure over time (`best.steps`)."""
    best = _page_function(STUDY_PAGE, "bestPct")
    assert "S.st.status.best" in best and "S.st.tries" not in best and "t.best" not in best
    body = _strip_branches(STUDY_PAGE)
    assert "bestSays()" in body and ", on cases it learned from" in _page_function(STUDY_PAGE, "bestSays")
    read = _page_function(STUDY_PAGE, "bestRead")
    assert "bestPct()" in read and "EK.better" not in read and "Not checked yet" in read
    assert "EK.better(b)" not in body and "EK.better(b2)" not in body
    words = (STATIC / "js" / "words.js").read_text(encoding="utf-8")
    card = words[words.index("EK.cardOf = function"):]
    assert "s.best_says" in card and "EK.better(s.best_pct)" not in card, "the Home card: the same words"
    assert "S.st.status.best" in _page_function(STUDY_PAGE, "chartCard") and ".steps" in _page_function(STUDY_PAGE, "chartCard")


def test_a_code_study_speaks_of_code_not_settings():
    """Persona round 1, F5: a code study showed "Settings 0", "TODAY'S SETTINGS" and a
    "SETTING / TODAY / NEW" table. Its third view is Code (what each combination changed), the Tries
    plot's line is today's code, and the hand-over shows the change against today's code."""
    out = _node("""process.stdout.write(JSON.stringify({
      code: String(EK.viewTabs("code", {cases: 5, code: 2}, ["overview", "code", "cases", "run"])),
      plain: String(EK.viewTabs("overview", null, ["overview", "settings", "cases", "run"]))}));""")
    assert ">Code<" in out["code"] and "Settings" not in out["code"] and 'data-arg="code"' in out["code"]
    assert ">Settings<" in out["plain"] and ">Code<" not in out["plain"], "a settings study keeps its Settings"
    assert "EK.viewTabs(S.st.view, " in STUDY_PAGE and "viewKeys())" in _page_function(STUDY_PAGE, "tabsHtml")
    view = _page_function(STUDY_PAGE, "codeView")
    assert "diffWords(c.diff_stat)" in view and 'act: "details"' in view and "EK.better" not in view and ".pct" not in view, \
        "the Code view lists the changes; the figures stay on Overview, on one base"
    hand = _page_function(STUDY_PAGE, "codeChange")
    assert "Today’s code" in hand and "The change" in hand and "<th>Setting</th>" not in hand
    assert "codeChange(" in _page_function(STUDY_PAGE, "changedRows")
    busy = STUDY_PAGE[STUDY_PAGE.index("busy: function"):STUDY_PAGE.index("latest: function")]
    assert "today’s settings and the new ones" not in busy
    assert 'what: "settings"' not in COMPARE_PAGE and "s.what" in COMPARE_PAGE, "two runs compared: each in its own words"
    ran = _page_function(STUDY_PAGE, "howItRan")
    assert "r.how_it_ran" in ran, "how much of the plan ran, where the page says how the run went"
    assert ran.index("r.how_it_ran") < ran.index("r.saved_line"), "a settled search: where its saved time went, right after how it ran"
    assert "tried -" not in ran and 'whatOf() === "code" ? "today’s code"' in ran and "today’s settings" in ran and "among them" in ran, \
        "the count is the document's, which has the starting point among them"


def test_the_line_against_the_defaults_is_the_documents_own_under_the_answer():
    """A4.3c: a warm-started study's line against the harness defaults, rendered from the verdict
    document only (its `line` and `note`), right under the answer's advice in the status strip."""
    shown = _page_function(STUDY_PAGE, "againstDefaults")
    assert "resultsOf().against_defaults" in shown and "a.line" in shown and "a.note" in shown
    assert "chance" not in shown and "decision" not in shown, "nothing computed on the page"
    strip = _page_function(STUDY_PAGE, "answerStrip")
    assert strip.index("x.sub") < strip.index("againstDefaults(acc)")


def test_no_difference_in_any_run_shows_its_line_and_no_band():
    """Persona round 1, B2: a change whose every run equals today's shows the verdict's line and no
    band or range -- the strip, Compare branches and two runs compared."""
    body = _strip_branches(STUDY_PAGE)
    keep = body[body.index('d === "keep"'):body.index('d === "worse"')]
    assert 'f.state === "same"' in keep
    lines = _page_function(STUDY_PAGE, "branchLines")
    assert "b.line" in lines and "intervalStrip" not in lines and "branchLines(acc)" in _page_function(STUDY_PAGE, "answerStrip"), \
        "a finished bake-off's strip says each branch's own line, with no band"
    out = _node(_page_function(COMPARE_PAGE, "caseName"), _page_function(COMPARE_PAGE, "caseFigures"),
                _page_function(COMPARE_PAGE, "candidatesView"), """
      var line = "No difference in any run: every run of this change gave exactly today's result.";
      var d = {held_back: {cases: 2, runs_per_case: 12}, candidates: [
        {ref: "nearest-first", commit: "95dc9c5aa", decision: "keep", same: true, line: line},
        {ref: "restart-sooner", commit: "1234567aa", decision: "keep", line: "Not proven", mean_pct: 0.4, ci95_pct: [-1, 2]}]};
      var cols = String(candidatesView(d, 260)).split('<section class="cand-col">');
      process.stdout.write(JSON.stringify({same: cols[2], other: cols[3]}));""")
    assert "No difference in any run" in out["same"] and "interval-strip" not in out["same"]
    assert "interval-strip" in out["other"]
    answer = _page_function(COMPARE_PAGE, "answer")
    assert 'f.state === "same"' in answer and "f.line" in answer
    assert 'f.state === "same"' in _page_function(COMPARE_PAGE, "rangeOf")


def test_the_strip_and_the_drawer_never_push_the_page_sideways():
    """Persona round 1, F8: the verdict strip and its drawer were cut off at the right in a narrower
    window. The strip's columns and words may shrink and wrap; the drawer's entrance never places it
    past the right edge (an entrance that does not run leaves it where it ends)."""
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    start = css.index("@keyframes slide-in")
    slide = css[start:css.index("\n", start)]
    assert "translate" not in slide, slide
    assert ".study-strip > *" in css and "min-width: 0" in css[css.index(".study-strip > *"):][:80]
    words = css[css.index(".strip-verdict {"):][:160]
    assert "overflow-wrap: anywhere" in words


# ---------------------------------------------------------------------------
# persona round 2 (code studies): the AI's spend and pace while it searches, the
# AI's writing, counts that follow the plot, a chip and Details that end with the
# verdict, each branch case by case, the thin-check note, the runs poll's pace
# ---------------------------------------------------------------------------

SETUP_PAGE = (STATIC / "js" / "pages" / "setup.js").read_text(encoding="utf-8")


def test_the_strip_says_the_ai_spend_and_the_pace_while_a_run_searches():
    """Persona round 2, D3 and D1: the AI's spend against its cap was shown nowhere, and the plan's 11
    rounds became 2 with no word until the end. While a run searches the strip says the status
    document's `spent.line` under the timeline, and its `pace.line` behind the (i) of *Ends*, as they are (facts: no gain
    claimed; the timeline has another count of rounds, so the two are not side by side). The run carries the spend."""
    out = _node(_page_function(STUDY_PAGE, "liveFacts"), """
      var spent = {usd: 0.42, cap_usd: 1, line: "AI: $0.42 of $1.00"};
      var pace = {rounds: 2, planned: 11, line: "At this pace the time buys about 2 of the 11 planned rounds."};
      process.stdout.write(JSON.stringify({
        search: liveFacts({phase: "search", spent: spent, pace: pace}),
        check: liveFacts({phase: "check", spent: spent, pace: null}),
        noai: liveFacts({phase: "search", spent: null, pace: null}),
        done: liveFacts({phase: "done", spent: spent, pace: pace})}));""")
    assert out == {"search": ["AI: $0.42 of $1.00"], "check": ["AI: $0.42 of $1.00"], "noai": [], "done": []}, out
    ends = _study("""
      function note(o) { study({status: Object.assign({eta: {words: "Tue 13:50", basis_words: "From the plan. The timeline shows the rounds expected by then."}, pace: {line: "At this pace 2 of 11."}}, o)});
        return S.strip().reads.filter(function (r) { return r && r.label === "Ends"; }).map(function (r) { return r.info && r.info.text; }); }
      process.stdout.write(JSON.stringify({both: note(), none: note({pace: null}), before: note({eta: {words: "Tue 13:50"}}), neither: note({eta: {words: "Tue 13:50"}, pace: null}),
        silent: note({life: {note: "silent"}}), check: note({phase: "check", pace: null})}));""")
    listed = "From the plan. The timeline shows the rounds expected by then."
    assert ends == {"both": ["At this pace 2 of 11. " + listed], "none": [listed], "before": ["At this pace 2 of 11."], "neither": [None],
                    "silent": [None], "check": [listed]}, ends
    strip = _page_function(STUDY_PAGE, "statusStrip")
    assert "liveFacts(S.st.status)" in strip and "strip-facts" in strip
    spent = _page_function(STUDY_PAGE, "spentNow")
    assert "S.isLive() ? s.spent : S.resultsNow().spent" in spent, "the live spend while it goes, the verdict's after"
    assert "spentNow()" in _page_function(STUDY_PAGE, "whatItCost") and "S.spentNow()" in _page_function(STUDY_PAGE, "aiCard")
    assert "drawView()" in _page_function(STUDY_PAGE, "update"), "The run follows the live spend, as every tab"
    for word in ("better", "gain"):
        assert word not in _page_function(STUDY_PAGE, "liveFacts")


def test_while_the_ai_writes_a_rounds_changes_the_strip_says_so():
    """Persona round 2, D4: for 3.5 minutes the strip said "Getting ready: preparing the runs" while the AI
    wrote 12 changes. While `writing` is set the strip's state word is the status document's `now`
    ("Writing changes: 7 of 12"), even when a best so far was found in an earlier round."""
    out = _study("""
      var best = {pct: 3.8, says: "3.8 % lower tour length", found: {words: "found in round 1"}};
      function word(o) { study({status: Object.assign({best: best, sentence: "Searching for better code."}, o)}); return S.strip().word; }
      process.stdout.write(JSON.stringify({writing: word({writing: {done: 7, planned: 12}, now: "Writing changes: 7 of 12."}),
        runs: word({writing: null, now: "Round 2: 12 combinations on 5 cases, 3 of 60 runs done."})}));""")
    assert out == {"writing": "Writing changes: 7 of 12", "runs": "Searching"}, out


def test_the_tab_counts_follow_the_documents_and_the_figure_ends_with_the_verdict():
    """Persona round 2, D5: the Tries (now Overview, without a count) and Code tabs said "0" while dots and a best so far were on the plot;
    after the verdict the one it checked still read "7.4 % lower on the cases it learned from, not checked" (its drawer:
    `test_app_table.py`). The counts are redrawn with the plot."""
    out = _node(_page_function(STUDY_PAGE, "tabCounts"), """
      var t = {available: true, cases: ["a", "b"], parameters: [], combinations: [
        {id: "seed", base: true}, {id: "c1", diff_stat: {added: 1}}, {id: "c2", diff_stat: {added: 2}}, {id: "c3"}]};
      process.stdout.write(JSON.stringify({
        counts: tabCounts(t, {counts: {all: 9}}), none: tabCounts({available: false}), rows: tabCounts(null, {counts: {all: 9}}),
        empty: tabCounts({available: true, cases: [], combinations: [{id: "s", base: true}]}, null)}));""")
    assert out["counts"] == {"cases": 2, "settings": 0, "code": 2, "combinations": 9}, out["counts"]
    assert out["none"] is None and out["rows"] == {"combinations": 9} and out["empty"] == {"cases": 0, "settings": 0, "code": 0}
    draw_view = _page_function(STUDY_PAGE, "drawView")
    assert "syncTabs()" in draw_view, "the counts are redrawn with the plot"
    assert "tabCounts(" in _page_function(STUDY_PAGE, "syncTabs") and "tabCounts(" in _page_function(STUDY_PAGE, "tabsHtml")


def test_compare_branches_shows_each_branchs_held_back_cases():
    """Persona round 2, D6: Compare branches gave each branch's line and band, not its figures on
    b-60 and e-150. Under each branch's line: each held-back case's change (`by_case`), in the goal's
    direction as the report says it; a branch at the starting commit has none."""
    out = _node(_page_function(COMPARE_PAGE, "caseName"), _page_function(COMPARE_PAGE, "caseFigures"),
                _page_function(COMPARE_PAGE, "candidatesView"), """
      var d = {held_back: {cases: 2, runs_per_case: 12}, measure: {direction: "lower"}, candidates: [
        {ref: "nearest-first", commit: "46a98f6aa", decision: "keep", line: "Not proven", mean_pct: 4.5, ci95_pct: [-2.6, 12.1],
         by_case: [{name: "cases/b-60.json", change_pct: 4.1, outcome: "better"}, {name: "cases/e-150.json", change_pct: 5.3, outcome: "better"}]},
        {ref: "restart-sooner", commit: "61782a1aa", decision: "keep", same: true, line: "No difference in any run",
         by_case: [{name: "cases/b-60.json", change_pct: 0, outcome: "same"}, {name: "cases/e-150.json", change_pct: 0, outcome: "same"}]},
        {ref: "main", commit: "0629c1faa", decision: "keep", today: true, line: "main is today's commit"}]};
      var cols = String(candidatesView(d, 260)).split('<section class="cand-col">');
      process.stdout.write(JSON.stringify({near: cols[2], same: cols[3], today: cols[4]}));""")
    near, same, today = out["near"], out["same"], out["today"]
    assert "b-60" in near and "4.1 % lower" in near and "e-150" in near and "5.3 % lower" in near, near
    assert near.index("Not proven") < near.index("b-60"), "under its line"
    assert "cases/" not in near and ".json" not in near
    assert same.count("the same") == 2, same
    assert "b-60" not in today, today
    table = near[near.index("cand-cases"):near.index("</table>")]
    assert "better" not in table, "a figure says lower or higher, never better"


def test_the_thin_check_note_shows_before_and_during_the_run():
    """Persona round 2, D2: nobody said that 2 held-back cases can hardly reach "use" until the money was
    spent. The plan's `notes` show on Review and start, with the AI's assumed time; the status
    document's `notes` show on the Study page while the run waits, starts, searches or checks."""
    plan = _page_function(SETUP_PAGE, "planBlock")
    assert "p.notes" in plan and 'EK.notice("info"' in plan[plan.index("p.notes") - 200:], plan
    assert "p.ai_change_s" in plan, "the plan says what it assumes of the AI"
    notes = _page_function(STUDY_PAGE, "notices")
    assert "s.notes" in notes and "isLive()" in notes[notes.index("s.notes") - 80:notes.index("s.notes") + 80], notes


def test_the_runs_poll_asks_as_often_as_the_route_says():
    """Persona round 2, I1: the runs route is asked every `poll_s` seconds it answers with (5 while a run
    is live, 10 when none is), and at the page's own guess of that before its first answer."""
    out = _node(_page_function(STUDY_PAGE, "runsDelay"), """
      process.stdout.write(JSON.stringify([runsDelay({poll_s: 5}, false), runsDelay({poll_s: 10}, true),
        runsDelay(null, true), runsDelay(null, false), runsDelay({}, false)]));""")
    assert out == [5000, 10000, 5000, 10000, 10000], out
    watch = _page_function(STUDY_PAGE, "watchRuns")
    assert "d.poll_s" in watch or "runsDelay(d" in watch, watch
    assert "tick % 2" not in STUDY_PAGE, "no fixed 5 s beat any more"


def test_a_code_studys_header_counts_no_settings():
    """Persona round 2, M1: a code study's header said "N settings"."""
    head = _page_function(STUDY_PAGE, "header")
    assert "isCode()" in head and 'EK.plural(tuned, "setting")' in head, head


def test_the_charts_caption_says_what_is_marked_and_what_is_picked():
    """The checked combination is marked by its own rule, its family on *use*; what is picked is ringed, and nothing is picked by itself."""
    out = _node(*(_page_function(STUDY_PAGE, n) for n in ("sayLine", "picks")), """
      S.st = {picks: []}; S.picks = picks;
      var out = {none: sayLine(null, false), checked: sayLine({id: "c1"}, false), family: sayLine({id: "c1"}, true, true), told: sayLine({id: "c1"}, false, true)};
      S.st.picks = ["c2"]; out.one = sayLine(null, false);
      S.st.picks = ["c2", "c3"]; out.two = sayLine({id: "c1"}, false);
      process.stdout.write(JSON.stringify(out));""")
    assert out == {"none": "", "told": "", "checked": "The checked combination is marked.", "family": "The checked combination and its family, back to the starting point.",
                   "one": "The picked combination is ringed.", "two": "The checked combination is marked. The picked combinations are ringed."}
    chart = _page_function(STUDY_PAGE, "chartCard")
    assert "checked = d && S.combo(r.best_id)" in chart and "d = answer()" in chart, "checked only with a final check's answer"


def test_the_cases_view_never_says_better_over_search_figures():
    """Persona round 3, E5: the Cases view and the try cards said "better" over points no final check had seen."""
    plots = (STATIC / "js" / "plots.js").read_text(encoding="utf-8")
    cases = plots[plots.index("EK.casesView = function"):plots.index("function valueText")]
    assert "better" not in cases.lower(), "the Cases plot's labels and aria text"
    study = STUDY_PAGE
    assert "ahead of today in ${weakest[2][0]} of ${weakest[2][1]} full looks (not checked)" in study
    assert "right column: tries ahead of today on that case (not checked)" in study
    card = _page_function(STUDY_PAGE, "cardLines")
    assert "better" not in card and "searchChange(" in card, card


APP_JS = (STATIC / "js" / "app.js").read_text(encoding="utf-8")


def test_a_compare_picker_that_was_left_does_not_draw_over_the_next_page():
    """Persona round 4, F3: the Compare picker asks twice (the home, then the study) and checked
    that its page was still the one on screen after the first answer only. Leaving it by the hash link
    between the two answers drew the picker over the page that had been routed to."""
    out = _node(_page_function(COMPARE_PAGE, "picker"), """
      var pending = {}, current = 1, mounted = 0;
      EK.get = function (path) { return new Promise(function (resolve) { pending[path.split("?")[0]] = resolve; }); };
      EK.isCurrent = function (gen) { return gen === current; };
      EK.mount = function () { mounted++; };
      EK.companion = {show: function () {}};
      var done = picker({}, "depot/run-1", 1);
      pending["/api/home"]({studies: []});
      Promise.resolve().then(function () { return Promise.resolve(); }).then(function () {
        current = 2;  // the hash link moved on while the study was still being read
        pending["/api/studies/depot"]({runs: [], study: {name: "Depot"}});
        return done;
      }).then(function () { process.stdout.write(JSON.stringify({mounted: mounted})); });""")
    assert out == {"mounted": 0}


def test_every_page_starts_with_the_plain_title():
    """Persona round 4, F3: the Study page names the tab ("Done: ... · evolvekit"); the title stayed
    on the Compare page and Home after the hash link. The router resets it before each page draws."""
    route = _page_function(APP_JS, "route")
    assert 'document.title = "evolvekit"' in route
    assert route.index('document.title = "evolvekit"') < route.index("handler.render("), route


# ---------------------------------------------------------------------------
# campaigns: Home between windows, When it runs in Set up, the Study page's notice
# ---------------------------------------------------------------------------

HOME_PAGE = (STATIC / "js" / "pages" / "home.js").read_text(encoding="utf-8")


def test_home_polls_while_a_campaign_is_armed():
    poll = _page_function(HOME_PAGE, "poll")
    assert 's.kind === "campaign"' in poll and "30000" in poll


def test_a_finished_campaign_card_keeps_the_verdict():
    out = _node("""process.stdout.write(JSON.stringify(EK.cardOf({slug: "t", name: "T", kind: "finished", decision: "use",
        line: "finished · probably better: 3.1 % lower tour length", campaign: {line: "Campaign · next window Sat 00:00"}})));""")
    assert out["sub"].endswith("Campaign · next window Sat 00:00") and "Campaign" not in out["head"]


def test_the_campaign_card_speaks_the_campaigns_words():
    out = _node("""process.stdout.write(JSON.stringify(EK.cardOf({slug: "t", name: "T", kind: "campaign",
        line: "campaign · next window Sat 00:00", campaign: {line: "Campaign · next window Sat 00:00"}, rounds: {done: 2, planned: 6}})));""")
    assert out["kicker"] == "Campaign · next window Sat 00:00" and out["head"] == "Between windows"
    assert out["sub"] == "2 of 6 rounds done · not checked yet"


def test_a_campaign_before_its_first_window_waits_for_it():
    out = _node("""process.stdout.write(JSON.stringify(EK.cardOf({slug: "t", name: "T", kind: "campaign", first: true,
        line: "campaign · the window of Sat 00:00 was missed: the app was not running · next window Mon 01:00",
        campaign: {line: "Campaign · the window of Sat 00:00 was missed: the app was not running · next window Mon 01:00", tone: "warn"}})));""")
    assert out["head"] == "Waits for its first window" and out["kickerTone"] == "warning" and out["pepper"] == "egg"


def test_setup_offers_when_it_runs():
    drawer = _page_function(SETUP_PAGE, "whenDrawer")
    assert "schedule_presets" in drawer and '{ schedule: null }' in drawer
    assert "Schedule it" in _page_function(SETUP_PAGE, "draw")


def test_setup_says_when_it_runs():
    summary = "\n".join(_page_function(SETUP_PAGE, name) for name in ("presetOf", "untilWords", "whenSummary"))
    out = _node(summary, """
      var st = {doc: {study: {}, schedule_presets: {weekends: {label: "Weekends, all day",
        schedule: {windows: [{days: ["sat", "sun"], from: "00:00", to: "23:59"}]}}}}};
      function study() { return st.doc.study; }
      var none = whenSummary();
      st.doc.study.schedule = {windows: [{days: ["sat", "sun"], from: "00:00", to: "23:59"}], until: "2026-12-31"};
      process.stdout.write(JSON.stringify({none: none, weekends: whenSummary()}));""")
    assert out["none"]["value"] == "As soon as you start it"
    assert out["weekends"]["value"] == "Weekends, all day, until 31 Dec"
    assert "only while the app is running then" in out["weekends"]["sub"]


def test_when_it_runs_keeps_a_hand_written_keep_awake():
    """Saving the drawer (a new Until, say) keeps `keep_awake: false` from study.yaml."""
    assert "scheduleOf(s, windows, until)" in _page_function(SETUP_PAGE, "whenDrawer")
    out = _node(_page_function(SETUP_PAGE, "scheduleOf"), """
      var w = [{days: ["sat"], from: "00:00", to: "06:00"}];
      process.stdout.write(JSON.stringify([
        scheduleOf({windows: w, until: "2026-12-31", keep_awake: false}, w, "2027-01-31"),
        scheduleOf({windows: w, until: "2026-12-31", keep_awake: false}, w, ""),
        scheduleOf(null, w, "")]));""")
    w = [{"days": ["sat"], "from": "00:00", "to": "06:00"}]
    assert out == [{"windows": w, "until": "2027-01-31", "keep_awake": False}, {"windows": w, "keep_awake": False},
                   {"windows": w}]


def test_the_study_page_says_the_campaign():
    notices = _page_function(STUDY_PAGE, "notices")
    assert "campaign" in notices and "camp.line" in notices
    assert '"Resume the campaign"' in notices and 'camp.state === "paused"' in notices
    assert '"resume-campaign": function' in STUDY_PAGE


def test_a_scheduled_start_says_when_in_the_servers_words():
    out = _node("""process.stdout.write(JSON.stringify([
      EK.scheduledWords({scheduled: true, words: "next window Sat 00:00", renewed: null}),
      EK.scheduledWords({scheduled: true, words: "its window is open now, until Sun 23:59"}),
      EK.scheduledWords({scheduled: true, words: "next window Sat 00:00", renewed: "finished"})]));""")
    assert out == ["Scheduled: next window Sat 00:00", "Scheduled: its window is open now, until Sun 23:59",
                   "Scheduled a new campaign: the last one finished · next window Sat 00:00"]
    for page in (SETUP_PAGE, STUDY_PAGE):
        assert "EK.scheduledWords(res)" in page and "Campaign · " not in page


def test_home_chooses_its_poll_again_after_every_answer():
    poll = _page_function(HOME_PAGE, "poll")
    assert "EK.later(live ? 10000 : 30000" in poll and "poll(main, query, gen)" in poll.split("EK.later", 1)[1]


def test_home_shows_the_rehearsal_clock():
    draw = _page_function(HOME_PAGE, "draw")
    assert "data.clock" in draw and 'EK.notice("warning", EK.rehearsalWords(data.clock))' in draw
    assert draw.index("data.clock") < draw.index("cards(active)"), "above the cards"


# ---------------------------------------------------------------------------
# persona p4 round 1 (wave H-app): a weekend study's plan, its Monday answer, more time for it
# ---------------------------------------------------------------------------

REHEARSAL_TIMES = "Times of the windows follow this clock; other dates are the real time."


def test_the_rehearsal_notice_says_which_times_follow_it():
    """H3: Home's runs said "today 17:19" (the real clock) beside a rehearsal dated 16 Nov."""
    draw = _page_function(HOME_PAGE, "draw")
    assert "EK.rehearsalWords(data.clock)" in draw
    out = _node("""process.stdout.write(JSON.stringify(EK.rehearsalWords({line: "rehearsal clock: Mon 16 Nov 08:39, 120 × real time"})));""")
    assert out == "Rehearsal clock: Mon 16 Nov 08:39, 120 × real time. " + REHEARSAL_TIMES


def test_the_study_page_shows_the_rehearsal_notice_too():
    """Persona p4 round 2, I5: under a rehearsal clock only Home said which times follow it; the Study
    page's header said "today 19:41" beside a Monday rehearsal. Its notices begin with the same line."""
    out = _node(_page_function(STUDY_PAGE, "isLive"), _page_function(STUDY_PAGE, "notices"), """
      S.st = {status: {phase: "done"}, run: "r1", doc: {runs: [{id: "r1"}], state: {},
        clock: {line: "rehearsal clock: Mon 16 Nov 08:39, 120 × real time", speed: 120}}};
      var shown = String(notices());
      S.st.doc.clock = undefined;
      process.stdout.write(JSON.stringify({shown: shown, plain: String(notices())}));""")
    assert "Rehearsal clock: Mon 16 Nov 08:39, 120 × real time. " + REHEARSAL_TIMES in out["shown"], out
    assert "Rehearsal clock" not in out["plain"]


def test_a_draft_card_names_what_is_missing():
    """H6: "Set up not finished" did not say what; the first missing row's name does, and a draft with
    nothing missing is ready, only not started."""
    out = _node("""function card(m, step) { return EK.cardOf({slug: "d", name: "D", kind: "draft", step: step || 7, missing: m}).head; }
      process.stdout.write(JSON.stringify([card(null), card({step: 5, key: "goal.levels"}), card({step: 6, key: "budget.hours"}),
        card({step: 4, key: "vary.settings"}), card({step: 4, key: "vary.code.brief"}), card({step: 4, key: "vary.data"}),
        card({step: 7, key: "per_group", text: "a campaign runs one search; leave out schedule, or per_group, for now"}),
        card({step: 3, key: "cases"}, 2)]));""")
    assert out == ["Ready to start: not started yet", "Set up not finished: Goal", "Set up not finished: Time",
                   "Set up not finished: What to tune", "Set up not finished: What may change: code",
                   "Set up not finished: Data changes", "Set up not finished: When it runs", "Cases still to add"]


WHY_KEEP = "Every held-back case was lower (3.1 % and 8.2 %), but with only 2 cases the range is too wide to rule out a loss."


def test_a_keep_card_says_why_under_its_line():
    """H2: under a keep whose held-back cases all improved, the card says why it is still keep, right
    under the verdict's line and before the advice."""
    out = _node(f"""var c = EK.cardOf({{slug: "w", name: "W", kind: "finished", decision: "keep",
        verdict: {{says: "keep", line: "Not proven on 2 held-back cases", advice: "Keep today's settings for now.", why_keep: {json.dumps(WHY_KEEP)}}}}});
      c.pepper = null;
      process.stdout.write(JSON.stringify({{why: c.why, card: String(EK.studyCard(c))}}));""")
    card = out["card"]
    assert out["why"] == WHY_KEEP
    assert card.index("Not proven") < card.index("Every held-back case") < card.index("Keep today")
    plain = _node("""process.stdout.write(JSON.stringify(EK.cardOf({slug: "w", name: "W", kind: "finished", decision: "keep",
        verdict: {says: "keep", line: "Not proven", advice: "Keep."}}).why || null));""")
    assert plain is None


def test_the_study_strip_says_why_under_the_line():
    strip = _page_function(STUDY_PAGE, "strip")
    assert "why_keep" in strip
    shown = _page_function(STUDY_PAGE, "answerStrip")
    assert "x.why" in shown and shown.index("x.head") < shown.index("x.why") < shown.index("x.sub"), shown


def test_the_study_page_says_when_a_campaigns_run_ran():
    """H3: on Monday the page did not say when in the weekend the run ran; `history_line` (the
    campaign's) follows its notice, the run's own (`history_by_run`) is among the strip's facts and in
    Past runs."""
    notices = _page_function(STUDY_PAGE, "notices")
    assert "camp.history_line" in notices
    assert "history_by_run" in _page_function(STUDY_PAGE, "runFacts")
    assert "runFacts()" in _page_function(STUDY_PAGE, "statusStrip")
    assert "history_by_run" in _page_function(STUDY_PAGE, "runsBody")
    out = _node("""process.stdout.write(JSON.stringify(String(EK.runList([{id: "r1", started_at: "2026-11-08T17:19:00",
        line: "finished · not proven", history: "Ran in its windows: Sat 00:04 – Sun 09:27"}], "r1", function () { return "#"; }))));""")
    assert "Ran in its windows: Sat 00:04 – Sun 09:27" in out


def test_more_time_for_a_scheduled_study_says_when():
    """H5: "Continue for 18 min more" (now "Search 18 min more") did not say whether it would run now or next weekend. On a study
    with a schedule it says the next window and asks the engine to wait for it; "Search now instead"
    is a second, smaller act. Neither is offered while a renewed campaign waits to start a fresh run,
    and both are disabled from the first click until the answer."""
    words = _node(_page_function(STUDY_PAGE, "continueWords"), """
      process.stdout.write(JSON.stringify([continueWords(0.3, {at: "2026-11-21T00:00:00+01:00", edge: "start", words: "Sat 00:00"}),
        continueWords(0.5, {at: "2026-11-15T23:59:00+01:00", edge: "end", words: "Sun 23:59"}), continueWords(0.3, null)]));""")
    assert words == ["Search 18 min more in the next window (Sat 00:00)",
                     "Search 30 min more in this window (open until Sun 23:59)",
                     "Search 18 min more in the next window"]
    acts = _page_function(STUDY_PAGE, "continueActs")
    out = _node(*(_page_function(STUDY_PAGE, n) for n in ("continueHours", "continueWords", "continueActs")), """
      S.st = {run: "r1", status: {can_continue: true}, doc: {runs: [{id: "r1"}], study: {budget: {hours: 0.3}, schedule: {windows: []}},
        next_window: {at: "2026-11-21T00:00:00+01:00", edge: "start", words: "Sat 00:00"}, campaign: {state: "complete"}}};
      function texts() { return continueActs("Search 18 min more").map(function (a) { return a.text + (a.disabled ? " [off]" : ""); }); }
      var out = {done: texts()};
      S.st.continuing = true; out.busy = texts(); S.st.continuing = false;
      S.st.doc.new_run_waits = true; out.waits = texts(); S.st.doc.new_run_waits = false;
      S.st.doc.campaign.state = "armed"; out.armed = texts(); S.st.doc.campaign.state = "complete";
      S.st.status.can_continue = false; out.cannot = texts(); S.st.status.can_continue = true;
      S.st.doc.runs.push({id: "r2"}); out.older = texts(); S.st.doc.runs.pop();
      delete S.st.doc.study.schedule; out.plain = texts();
      process.stdout.write(JSON.stringify(out));""")
    assert out == {"done": ["Search 18 min more in the next window (Sat 00:00)", "Search now instead"],
                   "busy": ["Search 18 min more in the next window (Sat 00:00) [off]", "Search now instead [off]"],
                   "waits": [], "armed": [], "cannot": [], "older": [], "plain": ["Search 18 min more"]}, out
    assert '"Search now instead"' in acts and 'kind: "quiet"' in acts and "new_run_waits" in acts
    assert "S.st.continuing" in acts, "drawn disabled while a request is out"
    run = _page_function(STUDY_PAGE, "continueRun")
    assert "body.now = true" in run and "res.scheduled" in run and "EK.toast(\"done\", res.words)" in run
    assert "S.st.continuing = true" in run and run.index("if (S.st.continuing) return") < run.index("EK.post(")
    assert '"continue-now": function' in STUDY_PAGE
    assert "continueActs(" in _page_function(STUDY_PAGE, "nextSteps") and "continueActs(" in _page_function(STUDY_PAGE, "strip")


def test_setup_makes_room_for_its_drawer_and_shows_a_click_at_once():
    """H8: at 800 px the When it runs drawer covered the plan's right edge (the Final check label, the
    note), and a first click on Schedule it seemed lost. Set up's page moves aside for a drawer on a
    wide screen (a wide drawer overlays below 1100 px, where too little would be left); a save draws the
    page once, not twice; Start says it is at work and stays disabled until the answer."""
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    room = css[css.index("body.drawer-open .page.beside-drawer"):]
    assert "420px" in room.split("}")[0] and "@media (min-width: 760px)" in css[:css.index("body.drawer-open .page.beside-drawer")][-200:]
    assert "body.drawer-open.drawer-wide .page.beside-drawer" in css
    assert "beside-drawer" in _page_function(SETUP_PAGE, "draw")
    drawer = (STATIC / "js" / "drawer.js").read_text(encoding="utf-8")
    assert 'classList.toggle("drawer-wide", !!o.wide)' in drawer and '"drawer-open", "drawer-dims", "drawer-wide"' in drawer
    save = _page_function(SETUP_PAGE, "save")
    assert save.count("draw(main)") == 1, save
    start = SETUP_PAGE[SETUP_PAGE.index("      start: function (el) {"):SETUP_PAGE.index("      later: function")]
    assert '"Scheduling…"' in start and "return EK.post(" in start, start


def _plan_block(doc: dict, plan: dict, *, phone: bool = False, aria: bool = False) -> str:
    """The plan bar's words, or (`aria`) what a screen reader is told of it."""
    out = _node(_page_function(SETUP_PAGE, "wholeWindow"), _page_function(SETUP_PAGE, "planBlock"), f"""
      EK.isPhone = function () {{ return {json.dumps(phone)}; }};
      var st = {{doc: {json.dumps(doc)}, plan: {json.dumps(plan)}}};
      function study() {{ return st.doc.study; }}
      process.stdout.write(JSON.stringify(String(planBlock())));""")
    if aria:
        return re.search(r'aria-label="([^"]*)"', out)[1]
    out = re.sub(r'<span class="fig">([^<]*)</span>', r"\1", out)  # the figures of a heading, as read
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", out))


PLAN = {"hours": 0.3, "search_s": 1000, "final_check_s": 80, "rounds": 17, "combinations": 204, "tunables": 4,
        "test_cases": 2, "window": {"line": "starts Sat 00:00; about 18 min of search; done around Sun 12:00",
                                    "starts": "2026-11-14T00:00:00+01:00", "done": "2026-11-15T12:00:00+01:00"}}
WEEKENDS = {"windows": [{"days": ["sat", "sun"], "from": "00:00", "to": "23:59"}]}


def test_a_scheduled_plan_says_its_windows_and_offers_the_whole_window():
    """H1: after choosing weekends the plan bar still said "18 min in total · done around 17:34"; and
    nothing offered the 48 h the weekend gives. The bar says the engine's window line; the offer sets
    the study's hours to a week of its windows (in real hours: on a rehearsal, both clocks).
    Round 2, I1: the offer is the plan's `whole_window` -- the week's hours less the final check, so it
    ends inside the windows -- and it says when it would be done."""
    rehearsal_plan = {**PLAN, "whole_window": {"hours": 0.3909, "done": "2026-11-15T22:54:29+01:00", "done_words": "Sun 22:54"}}
    rehearsal = _plan_block({"study": {"schedule": WEEKENDS, "budget": {"hours": 0.3}}, "schedule_hours": 0.3999,
                             "clock": {"speed": 120.0, "line": "rehearsal clock: Fri 13 Nov 17:38, 120 × real time"}},
                            rehearsal_plan)
    assert "Starts Sat 00:00; about 18 min of search; done around Sun 12:00" in rehearsal
    assert "done around 1" not in rehearsal.replace("done around Sun 12:00", ""), rehearsal
    assert ("Search through the whole window (about 47 h on the rehearsal clock, 23 min of real time; "
            "done around Sun 22:54)") in rehearsal, rehearsal
    assert ("It searches for as long as the windows give in one week, less the time its final check needs, "
            "so the final check runs at the end, inside the windows.") in rehearsal
    real_plan = {**PLAN, "whole_window": {"hours": 46.5, "done": "2026-11-15T22:30:00+01:00", "done_words": "Sun 22:30"}}
    real = _plan_block({"study": {"schedule": WEEKENDS, "budget": {"hours": 0.3}}, "schedule_hours": 47.9833}, real_plan)
    assert "Search through the whole window (about 47 h; done around Sun 22:30)" in real, real
    whole = _plan_block({"study": {"schedule": WEEKENDS, "budget": {"hours": 46.5}}, "schedule_hours": 47.9833}, PLAN)
    assert "whole window" not in whole, "already the whole window: the plan offers none"
    unscheduled = {k: v for k, v in PLAN.items() if k != "window"}
    now = _plan_block({"study": {"budget": {"hours": 0.3}}}, unscheduled)
    assert "18 min in total · done around" in now and "whole window" not in now
    setup = _page_function(SETUP_PAGE, "acts")
    assert '"whole-window": function' in setup and "st.plan.whole_window" in setup
    assert "schedule_hours" not in setup[setup.index('"whole-window"'):setup.index("test: function")], \
        "the offer's hours, never the whole week's"
    assert "st.plan.window" in _page_function(SETUP_PAGE, "timeSummary"), "the Time row never says done around 17:34 either"


def test_saving_when_it_runs_confirms_at_once_and_only_once():
    """Persona p4 round 2, I2: after Save in When it runs the summary still said "As soon as you start
    it" for seconds and nothing confirmed it, so the planner clicked Save twice. On the answer the
    drawer closes, the page is drawn with the new windows and a toast names them (the preset's label,
    or "your own windows"); the plan follows. Save is disabled while saving: two clicks, one save."""
    out = _node(*(_page_function(SETUP_PAGE, name) for name in ("presetOf", "untilWords", "scheduleOf", "whenSaved", "whenDrawer")), """
      var weekends = {windows: [{days: ["sat", "sun"], from: "00:00", to: "23:59"}]};
      var st = {slug: "weekend-depot", doc: {study: {schedule: null}, schedule_presets: {weekends: {label: "Weekends, all day", schedule: weekends}}}};
      function study() { return st.doc.study; }
      var log = [], patches = 0, answer = null, planned = null, drawer = null, picked = "weekends";
      function draw() { log.push("draw:" + (study().schedule ? "scheduled" : "now") + (st.planPending ? ":plan-pending" : "")); }
      function loadPlan() { return new Promise(function (r) { planned = r; }); }
      var redrawDrawer = null;
      EK.openDrawer = function (o) { drawer = o; };
      EK.closeDrawer = function () { log.push("close"); };
      EK.toast = function (kind, text) { log.push("toast:" + text); };
      EK.fail = function (err) { log.push("fail:" + err.message); };
      EK.patch = function (path, change) { patches += 1; return new Promise(function (r) { answer = function () { r({study: {schedule: change.schedule}, schedule_presets: st.doc.schedule_presets}); }; }); };
      document.querySelector = function () { return {value: picked}; };
      document.getElementById = function () { return {value: ""}; };
      var button = {disabled: false, attrs: {}, setAttribute: function (k, v) { this.attrs[k] = v; }, removeAttribute: function (k) { delete this.attrs[k]; }};
      var form = {querySelector: function () { return button; }};
      whenDrawer(null);
      drawer.acts["save-when"](form); drawer.acts["save-when"](form);
      var busy = {patches: patches, disabled: button.disabled, busy: button.attrs["aria-busy"]};
      answer();
      setTimeout(function () {
        var before = log.slice();
        planned();
        setTimeout(function () {
          var own = whenSaved({windows: [{days: ["mon"], from: "02:00", to: "04:00"}]});
          var until = whenSaved({windows: weekends.windows, until: "2026-12-31"});
          process.stdout.write(JSON.stringify({busy: busy, before: before, after: log, own: own, until: until, saving: !!st.savingWhen}));
        }, 0);
      }, 0);""")
    assert out["busy"] == {"patches": 1, "disabled": True, "busy": "true"}, out
    assert out["before"] == ["draw:scheduled:plan-pending", "close", "toast:Saved: Weekends, all day"], out["before"]
    assert out["after"][-1] == "draw:scheduled", "drawn again with its plan"
    assert out["own"] == "your own windows" and out["until"] == "Weekends, all day, until 31 Dec"
    assert out["saving"] is False
    plan = _page_function(SETUP_PAGE, "planBlock")
    assert "st.planPending" in plan and "st.planPending" in _page_function(SETUP_PAGE, "draw"), \
        "no stale plan and no Start while the plan is worked out"


def test_when_it_runs_fits_beside_its_page_and_each_row_is_a_target():
    """Persona p4 round 2, I3/I4: at 1024 px the long whole-window button ran under the drawer and
    widened the page; a click on Weekends picked the row below, a squeezed radio in a tight list.
    A long button wraps (and every button of Set up beside its drawer may); each choice is a row whose
    label wraps its radio, fills the row and stands apart; the radio never shrinks."""
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert ".btn.btn-wraps { white-space: normal; max-width: 100%;" in css
    assert "body.drawer-open .page.beside-drawer .btn { white-space: normal; max-width: 100%; }" in css
    assert ".check-line input { flex: none;" in css
    assert ".choice-lines { display: flex; flex-direction: column; gap: 8px; }" in css and ".choice-line { width: 100%;" in css
    assert 'cls: "btn-wraps"' in _page_function(SETUP_PAGE, "wholeWindow")
    when = _page_function(SETUP_PAGE, "whenDrawer")
    assert '<div class="choice-lines">' in when and '<label class="check-line choice-line"><input type="radio"' in when


START_PAGE = (STATIC / "js" / "pages" / "start.js").read_text(encoding="utf-8")


def test_the_cases_drawer_edits_a_tag():
    drawer = _page_function(START_PAGE, "casesDrawer")
    assert "<th>Kind</th>" in drawer and 'act: "tag"' in drawer
    assert 'EK.put(EK.studyPath(st.slug, "/cases/" + EK.q(name) + "/tag")' in drawer
    assert "c.group" in drawer and "c.tag" in drawer, "the tag in its field, the group of groups.json beside it"
    failed = drawer[drawer.index(".catch(function (err)"):]
    assert "el.value = kept && kept.tag" in failed and "EK.fail(err)" in failed, "a refused tag puts the old one back"


def test_cases_view_badges():
    out = _node("""var t = {by_case: [{name: "a.json", group: "small"}, {name: "b.json", group: "large"}]};
      process.stdout.write(JSON.stringify(String(EK.casesBadges(t))));""")   # the part of casesView that draws them
    assert "small" in out and "large" in out


def test_study_page_lists_each_groups_verdict():
    view = _page_function(STUDY_PAGE, "groupVerdicts")
    assert "Per kind of case" in view and "EK.markOf" in view and ".line" in view


def test_study_page_picks_a_group():
    chips = _page_function(STUDY_PAGE, "groupChips")
    assert 'act: "group"' in chips
    assert "group=" in _page_function(STUDY_PAGE, "runQ"), "status, tries and results of the group picked"
    assert "EK.casesBadges" in (STATIC / "js" / "plots.js").read_text(encoding="utf-8")


def test_a_per_group_run_is_offered_no_compare_and_starts_again_when_stopped():
    """Fix round 1 of task 9: a run per kind of case is never one side of a compare (the Study page's
    Compare with... and Compare two runs, Home's menu and its compare drawer), and stopped, it says it
    cannot carry on and offers Start it again."""
    steps = _page_function(STUDY_PAGE, "nextSteps")
    assert 'if (!s.group) out.push(EK.link("Compare with' in steps
    body = _page_function(STUDY_PAGE, "runsBody")
    assert "!r.per_group" in body and "pair[0].id" in body and "runs[0].id" not in body
    menu = _page_function(HOME_PAGE, "studyMenu")
    assert "!s.per_group" in menu.split("Compare with")[0]
    assert "!s.per_group" in _page_function(HOME_PAGE, "compareDrawer")
    strip = _page_function(STUDY_PAGE, "strip")
    assert 'if (s.group && s.phase === "stopped")' in strip and 'act: "restart"' in strip.split('if (s.group && s.phase === "stopped")')[1]
    assert 'var PER_GROUP_STOPPED = "A run per kind of case cannot carry on yet: start the study again.";' in STUDY_PAGE


def test_the_study_page_follows_its_campaign_on_each_runs_poll():
    """Fix round 1: a campaign that finished while the Study page was open said so only after a
    reload. Each runs poll brings the campaign (its line, when its runs ran); the notice and the
    strip are drawn again when it changed, even with the runs the same."""
    out = _node(*(_page_function(STUDY_PAGE, n) for n in ("newerRun", "runsKey", "runsDelay", "askOf", "watchRuns", "stripNow", "drawSaid", "drawStrip",
                                                          "drawHead", "drawNotices", "drawEarlier", "placeOf", "redraw", "whenFree")), """
      var held = null, POLL_MS = 30000, POLL_MOST = 240000;
      var drawn = {notices: 0, strip: 0}, els = {"study-notices": {innerHTML: ""}, "strip-slot": {innerHTML: ""}, "earlier-slot": {innerHTML: ""}};
      function earlierHtml() { return (S.st.doc.state.earlier || {}).says || ""; }
      document.getElementById = function (id) { return els[id] || null; };
      function isLive() { return false; }
      function header() { return "head"; }
      function notices() { drawn.notices += 1; return "notice:" + (S.st.doc.state.campaign || {}).line; }
      S.said = function () { return "said"; };
      S.statusStrip = function () { drawn.strip += 1; return "strip:" + ((S.st.doc.campaign || {}).history_by_run || {}).r1; };
      function runsBody() { return ""; }
      function follow() {}
      var runs = [{id: "r1", kind: "finished", line: "finished · not proven"}];
      var answer = {runs: runs, poll_s: 10, earlier: {says: "An earlier run says use"}, campaign: {state: "complete", line: "Campaign finished",
        history_line: "Ran in its windows: Sat 00:04 – Sun 09:27", history_by_run: {r1: "Ran in its windows: Sat 00:04 – Sun 09:27"}}};
      EK.get = function () { return Promise.resolve(answer); };
      EK.isCurrent = function () { return true; };
      S.st = {gen: 1, slug: "w", run: "r1", view: "overview", status: {phase: "done"},
        doc: {runs: runs, state: {campaign: {state: "armed", line: "Campaign · next window Sat 00:00"}},
              campaign: {state: "armed", line: "Campaign · next window Sat 00:00"}}};
      watchRuns().then(function () {
        var first = {notice: els["study-notices"].innerHTML, earlier: els["earlier-slot"].innerHTML, strip: els["strip-slot"].innerHTML, drawn: Object.assign({}, drawn)};
        return watchRuns().then(function () {
          process.stdout.write(JSON.stringify({first: first, again: drawn, campaign: S.st.doc.campaign.state}));
        });
      });""")
    assert out["first"]["notice"] == "notice:Campaign finished", out
    assert out["first"]["strip"] == "strip:Ran in its windows: Sat 00:04 – Sun 09:27", out
    assert out["first"]["earlier"] == "An earlier run says use", "the line under the strip follows the runs too"
    assert out["campaign"] == "complete"
    assert out["again"] == out["first"]["drawn"], "the same campaign again: nothing drawn again"


def test_a_scheduled_continue_never_enables_its_button_again_before_the_redraw():
    """Fix round 1 (app review, Minor 1): on a scheduled answer the old Continue button stayed live
    during the refetch, so a second click could add the hours twice."""
    out = _node(_page_function(STUDY_PAGE, "continueRun"), """
      var buttons = [{disabled: false, attrs: {}}, {disabled: false, attrs: {}}];
      buttons.forEach(function (b) { b.setAttribute = function (k, v) { b.attrs[k] = v; }; b.removeAttribute = function (k) { delete b.attrs[k]; }; });
      EK.$$ = function () { return buttons; };
      var posted = 0, rerendered = 0, toasts = [];
      EK.post = function () { posted += 1; return Promise.resolve({scheduled: true, words: "Scheduled 18 min more for the next window (Sat 00:00)"}); };
      EK.rerender = function () { rerendered += 1; };
      EK.toast = function (kind, words) { toasts.push(words); };
      EK.studyPath = function (slug, path) { return path; };
      function continueHours() { return 0.3; }
      S.st = {slug: "w", run: "r1"};
      var first = continueRun(false);
      continueRun(false);  // a second click while the first is out: nothing
      first.then(function () {
        continueRun(false);  // and none after the answer, before the redraw
        process.stdout.write(JSON.stringify({posted: posted, rerendered: rerendered, toasts: toasts, continuing: S.st.continuing,
          disabled: buttons.map(function (b) { return b.disabled; })}));
      });""")
    assert out == {"posted": 1, "rerendered": 1, "toasts": ["Scheduled 18 min more for the next window (Sat 00:00)"],
                   "continuing": True, "disabled": [True, True]}, out
    acts = STUDY_PAGE[STUDY_PAGE.index('"continue": function'):]
    assert acts.startswith('"continue": function () { continueRun(false); }'), "no promise: the act wrapper never enables it"
    assert '"continue-now": function () { continueRun(true); }' in STUDY_PAGE

SETTINGS = (STATIC / "js" / "pages" / "settings.js").read_text(encoding="utf-8")


def test_settings_offers_stop_the_app():
    assert '"Stop the app"' in SETTINGS and "/api/shutdown" in SETTINGS
    assert "Studies that are running carry on." in SETTINGS
    assert "stoppedWords(st.saved.frozen)" in SETTINGS


def test_the_stop_notice_speaks_of_how_the_app_was_started():
    """The final review, minor 6 and Important 2: an installer user has no `evolvekit` command, a pip
    user no evolvekit-app.exe; and extracting over a folder whose files a running study holds fails."""
    out = _node(_page_function(SETTINGS, "stoppedWords"),
                "process.stdout.write(JSON.stringify([stoppedWords(true), stoppedWords(false)]));")
    assert out == ["The app has stopped. Studies that are running carry on. To open it again, double-click "
                   "evolvekit-app.exe. To update the app, extract the new version over its folder only when no "
                   "study is running (Home shows them); while one runs, extract it into a new folder and start "
                   "it from there.",
                   "The app has stopped. Studies that are running carry on. To open it again, run evolvekit app."]


# -- persona p5, round 1 (J1, J2, J3, J4, J6, J7) ------------------------------------

SETUP_PAGE = (STATIC / "js" / "pages" / "setup.js").read_text(encoding="utf-8")
START_PAGE = (STATIC / "js" / "pages" / "start.js").read_text(encoding="utf-8")


def test_a_search_that_did_not_run_says_so_on_home_and_offers_continue():
    out = _node("""process.stdout.write(JSON.stringify(EK.cardOf({slug: "t", name: "T", kind: "finished", decision: "skipped",
        not_run: true, can_continue: true, continue_h: 0.167, line: "finished · the search did not run",
        verdict: {says: "the search did not run", decision: "skipped",
                  line: "The search did not run: there was not enough time left for its first round.",
                  advice: "Keep today's settings for now: nothing was searched yet. Continue the run to give the search its time."}})));""")
    assert out["kicker"] == "The search did not run" and out["head"].startswith("The search did not run: ")
    assert out["actions"] == [{"text": "Search 10 min more", "act": "continue-run", "arg": "t", "kind": "primary"}]
    act = HOME_PAGE[HOME_PAGE.index('"continue-run": function'):]
    assert 'EK.post(EK.studyPath(s.slug, "/continue"), { run: s.run })' in act[:800], "the Study page's request (M4)"
    words = _node("""process.stdout.write(JSON.stringify([EK.answerWords({decision: "skipped", not_run: true}).head,
        EK.answerWords({decision: "skipped"}).head]));""")
    assert words == ["The search did not run", "Nothing beat the starting point"]
    strip = _strip_branches(STUDY_PAGE)
    assert 'd === "skipped" && f.not_run' in strip and '"The search did not run"' in strip
    table = _page_function(STUDY_PAGE, "changedRows")
    assert '"Nothing: the search did not run."' in table, "never 'the starting point stayed the best' for it"
    code = _page_function(STUDY_PAGE, "codeChange")
    assert code.index("S.finalOf().not_run") < code.index("today’s code stayed the best"), "a code study too (I1)"


def test_a_continuation_says_how_much_more_and_a_restart_says_restart():
    out = _node("""function head(s) { return EK.cardOf(Object.assign({slug: "t", name: "T", kind: "running", phase: "search",
        continued: true, rounds: {done: 0, planned: 4}}, s)).head; }
      process.stdout.write(JSON.stringify([head({added_h: 0.167}), head({restarted: true}), head({})]));""")
    assert out == ["Continued: 10 min more", "Continued after a restart", "Continued"]


def test_the_install_confirms_by_name_and_the_box_takes_a_zip():
    assert 'named + " installed"' in HOME_PAGE and '"Or a harness folder or zip on this computer"' in HOME_PAGE


def test_home_says_loading_not_no_studies_until_its_first_answer():
    render = _page_function(HOME_PAGE, "render")
    assert "Loading…" in render and "(remembered.studies || []).length" in render


def test_a_blocked_plans_fixes_are_buttons_and_its_reason_is_said_once():
    block = _page_function(SETUP_PAGE, "planBlock")
    assert '"way-fix"' in block and "p.blocked_reason" in block and "barText: p.blocked" not in block
    assert '"way-fix": function' in SETUP_PAGE and "time_per_case_s: f.seconds" in SETUP_PAGE


def test_the_finder_names_another_version_and_never_says_not_found_for_it():
    block = _page_function(START_PAGE, "appBlock")
    assert '"Another version of " + title + " found"' in block and '"Point to the Python that has it."' in block


def test_the_settings_legend_says_the_goals_direction_and_not_checked():
    assert "The band: values in tries over 1 % better" not in STUDY_PAGE
    assert '"values in tries over 1 % " + (g.direction === "higher" ? "higher" : "lower")' in STUDY_PAGE
    assert '" (not checked)"' in STUDY_PAGE


def test_the_pages_chance_words_never_read_like_worse_on_a_keep():
    """Decision 14b in the page's own words: worse is at 5 %, so 0.052 says "over 5 %"."""
    out = _node("""process.stdout.write(JSON.stringify([EK.chanceWords(0.052), EK.chanceWords(0.05),
        EK.chanceWords(0.04), EK.chanceWords(0.052, false), EK.chanceWords(0.947), EK.chanceWords(0.003)]));""")
    assert out == ["chance over 5 %", "chance about 5 %", "chance about 4 %", "chance about 5 %", "chance under 95 %",
                   "chance less than 1 %"]


def test_a_keep_that_failed_more_runs_never_captions_its_chance_as_almost_certain():
    """R6: a keep demoted for failing more runs than the starting point, with a chance of 0.95 or
    more, says the chance does not decide because it failed runs, not "Almost certain"."""
    out = _node("""process.stdout.write(JSON.stringify([
        EK.rangeCaption({ decision: "keep", chance: 0.99, ci95: [1, 3], posterior: true, failed_more: 4 }),
        EK.rangeCaption({ decision: "keep", chance: 0.99, ci95: [1, 3], posterior: true, failed_more: 1 }),
        EK.rangeCaption({ decision: "keep", chance: 0.5, ci95: [-1, 3], posterior: true })]));""")
    assert out[0].startswith("The chance does not decide: it failed 4 runs the starting point finished · ")
    assert out[1].startswith("The chance does not decide: it failed 1 run the starting point finished · ")
    assert "Almost certain" not in out[0] + out[1]
    assert out[2].startswith("Chance under 95 % · ")
    assert "EK.failedMoreWords(f.failed_more)" in STUDY_PAGE, "its sentence stays visible under the band"


def test_the_pages_range_is_the_90_range_and_its_low_end_is_the_sentences_at_least():
    """Decision 15 (persona round 1): the sentence's "at least" and the bar's low end are one number,
    to one decimal, and the bar is captioned "90 % range" -- on the use, keep and worse strips, in the
    strip's aria text and on the Home card. A use's caption gives its chance in figures."""
    from evolvekit.app.jobs import _final_words
    from evolvekit.confirm import verdict_summary

    summary = verdict_summary([0.05, 0.08, 0.06, 0.045, 0.07], direction="minimize")
    comparison = {"seeds": [1, 2, 3], "instances": list("abcde"), "per_candidate": {"c1": {"summary": summary}}}
    line = _final_words({"final": {"candidate": "c1"}}, comparison, {"says": "cost", "direction": "lower"}, "settings")["line"]
    at_least = re.search(r"at least (\d+\.\d) % better", line).group(1)
    shown = json.dumps(summary["range90"])
    out = _node(f"""var r = {shown};
      var f = {{ decision: "use", chance: 0.98, mean: 6.0, range90: r, ci95: [3.0, 9.0], posterior: true }};
      process.stdout.write(JSON.stringify({{
        use: EK.rangeCaption(f), sure: EK.rangeCaption(Object.assign({{}}, f, {{ chance: 0.999 }})),
        keep: EK.rangeCaption({{ decision: "keep", chance: 0.5, range90: [-8.04, 11.5], ci95: [-10.8, 13.1], posterior: true }}),
        aria: String(EK.rangeStrip(EK.shownRange(f))),
        card: EK.cardOf({{ kind: "finished", slug: "s", decision: "use", mean: 6.0, range90: r, ci95: [3.0, 9.0],
                           verdict: {{ says: "use", line: "", advice: "" }} }}).range }}));""")
    assert f"90 % range from {at_least} % better to " in out["use"], (line, out["use"])
    assert out["use"].startswith("Chance about 98 % · ")
    assert out["sure"].startswith("Almost certain: a chance over 99 % · 90 % range from ")
    assert out["keep"] == "Chance under 95 % · 90 % range from 8.0 % worse to 11.5 % better", "one decimal, as the sentence"
    assert f"90 % range from {at_least} % better" in out["aria"] and "95 %" not in out["aria"]
    assert out["card"] == [6.0, *summary["range90"], "90 % range", 1], "the card draws the 90 % range, not ci95"
    assert "range90: f.range90" in STUDY_PAGE and "EK.shownRange(f)" in STUDY_PAGE


def test_a_pick_s_held_back_cases_are_of_the_measure_its_answer_is_read_on_in_its_direction():
    """A pick's held-back rows and their counts are of the measure its answer is read on (`results.measure`), which
    need not be the trade-off's first: the Overview's card names it, and says a case's change in its direction. A
    one-measure study's card keeps its title and the goal's direction."""
    overview = (STATIC / "js" / "pages" / "study-overview.js").read_text(encoding="utf-8")
    out = _node(_page_function(overview, "heldCard"), _page_function(overview, "heldMeasure"), """
      var r = {held_back: {cases: 3, better: 1, worse: 0, same: 2, failed: 0}, check: {runs_per_case: 3},
               by_case: {held: [{case: "s3", change_pct: 0.42, outcome: "better"}]},
               measure: {kpi: "picked_count", label: "Items picked", direction: "higher"}};
      var f = {decision: "use", numbers_from: {measure: 2, kpi: "picked_count", role: "may_lose"}};
      function results() { return r; }
      function goalDirection() { return "lower"; }
      function checkedMean() { return null; }
      function wide() { return true; }
      S.viewWidth = function () { return 900; }; EK.isPhone = function () { return false; };
      S.finalOf = function () { return f; };
      var pick = String(heldCard());
      f = {decision: "use"}; r.measure = {kpi: "length", label: "Tour length", direction: "lower"};
      r.by_case.held[0].change_pct = 4.2;
      process.stdout.write(JSON.stringify({pick: pick, one: String(heldCard())}));""")
    assert "Held-back cases, on items picked" in out["pick"] and "0.4 % higher" in out["pick"], out["pick"]
    assert "0.4 % lower" not in out["pick"]
    assert ">Held-back cases<" in out["one"] and "on tour length" not in out["one"] and "4.2 % lower" in out["one"]


def test_a_pick_s_rule_note_says_what_its_chance_is_and_what_its_check_runs_once():
    """The strip's rule line of a pick shows the pick's own rule; behind its (i) stand what a pick's chance is and what
    its check runs (the picked point, never "the best combination"), not the rule a second time. A one-measure
    study's note keeps its words."""
    strip = (STATIC / "js" / "pages" / "study-strip.js").read_text(encoding="utf-8")
    out = _node(_page_function(strip, "openNote"), _page_function(strip, "checkWords"), _page_function(strip, "ruleLine"), """
      var f = {decision: "use", rule: "Use when every judged measure passes: at least 99 %.", rule_note: "The chance is how sure.",
               numbers_from: {measure: 1, kpi: "total", role: "must_gain"}};
      S.st = {status: {rule_note: "The status's note."}, openNotes: {rule: true}};
      S.finalOf = function () { return f; };
      S.whatOf = function () { return "settings"; };
      function words(m) { return String(m).replace(/<[^>]*>/g, " ").replace(/\\s+/g, " ").trim(); }
      var pick = words(ruleLine({told: ""}, ""));
      f = {decision: "use", rule: "Use when the chance of a gain is at least 95 %.", rule_note: "The chance of a gain is how likely."};
      process.stdout.write(JSON.stringify({pick: pick, one: words(ruleLine({told: ""}, ""))}));""")
    assert out["pick"].count("Use when every judged measure passes") == 1, out["pick"]
    assert "The chance is how sure." in out["pick"] and "the picked point and today’s settings" in out["pick"]
    assert "best combination" not in out["pick"]
    assert out["one"] == ("The rule: use it at a 95 % chance or better. i Use when the chance of a gain is at least 95 %. "
                          "The chance of a gain is how likely. The final check runs the best combination and today’s "
                          "settings on the held-back cases, which the search never saw."), out["one"]


def test_after_a_pick_the_hand_over_names_the_picked_point_not_what_the_search_found():
    """After a checked pick the changes are the standing pick's (`changed`, `next`): the card lists them and What next
    offers a new study from them, as of any answer; on a keep its words name the picked point, not a search's find. A
    one-measure keep keeps its words."""
    overview = (STATIC / "js" / "pages" / "study-overview.js").read_text(encoding="utf-8")
    out = _node(_page_function(overview, "whatChanges"), """
      var f = {decision: "keep", numbers_from: {measure: 1, kpi: "total", role: "must_gain"}};
      var r = {changed: [{name: "a", changed: true}], unchanged: [], context: {}};
      function results() { return r; }
      function answer() { return "keep"; }
      function unpicked() { return false; }
      function changedRows() { return {markup: "rows", tracks: false}; }
      S.st = {results: r, openNotes: {keep: true}};
      S.isCode = function () { return false; }; S.unread = function () { return false; }; S.combo = function () { return null; };
      S.finalOf = function () { return f; }; S.whatOf = function () { return "settings"; }; S.perGroup = function () { return null; };
      S.openNote = function (id, label, text) { return EK.infoNote(id, label, text, true); };
      function words(m) { return String(m).replace(/<[^>]*>/g, " ").replace(/\\s+/g, " ").trim(); }
      var pick = words(whatChanges());
      f = {decision: "keep"};
      process.stdout.write(JSON.stringify({pick: pick, one: words(whatChanges())}));""")
    assert "Keep today’s settings" in out["pick"] and "The point you picked (not proven, so not recommended)" in out["pick"]
    assert "Below them is the picked point: not proven" in out["pick"]
    assert "the search found" not in out["pick"] and "Settings found" not in out["pick"], out["pick"]
    assert "Keep today’s settings" in out["one"] and "What the search found (not proven, so not recommended)" in out["one"]
    assert "Below them is what the search found: not proven" in out["one"]
    assert "!s.group && !unpicked()" in _page_function(STUDY_PAGE, "nextSteps"), "a checked pick may start a new study"


def test_a_pick_s_chance_is_captioned_in_the_server_s_own_words():
    """I2 of the final review: a pick's chance is the smallest of its judged measures' chances at its comparison's
    own level (99 % or 99.4 %). The Study strip and a side of Compare say the server's `chance_words`, never the
    one-measure rule's "chance under 95 %" or a rounding made on the page; a one-measure check keeps its words."""
    from evolvekit.confirm import chance_pct

    said = chance_pct(0.989, level=0.99, worse=0.05)
    pick = json.dumps({"decision": "keep", "chance": 0.989, "chance_words": said, "range90": [-0.5, 4.2],
                       "range_pct": [-0.9, 4.6], "range_name": "98 % range", "bound_pct": -0.9,
                       "posterior": True, "n": 4, "mean": 1.8,
                       "numbers_from": {"measure": 1, "kpi": "total", "role": "must_gain", "allowed": None,
                                        "unit": "percent"}})
    out = _node(_page_function(COMPARE_PAGE, "sideKind"), _page_function(COMPARE_PAGE, "checked"),
                _page_function(COMPARE_PAGE, "answer"), f"""
      var f = {pick};
      var low = Object.assign({{}}, f, {{ chance: 0.93, chance_words: "93 %" }});
      var levels = Object.assign({{}}, f, {{ numbers_from: {{ level: 1, kpi: "total", unit: "percent", deciding: true }} }});
      process.stdout.write(JSON.stringify({{
        strip: EK.pickCaption(f), low: EK.pickCaption(low),
        failed: EK.pickCaption(Object.assign({{}}, f, {{ failed_more: 2 }})),
        none: EK.pickCaption(Object.assign({{}}, f, {{ range_pct: null }})),
        compare: answer({{ final: f, what: "settings", goal: {{ tradeoff: true }} }})[2],
        levels: EK.isPick(levels), one: answer({{ final: levels, what: "settings", goal: {{}} }})[2] }}));""")
    assert said == "98.9 %"
    assert out["strip"] == "Least sure measure: total, 98.9 % chance that it gains · 98 % range from 0.9 % worse to 4.6 % better"
    assert out["low"].startswith("Least sure measure: total, 93 % chance that it gains · ") and "95 %" not in out["low"]
    assert out["failed"].startswith("The chance does not decide: it failed 2 runs the starting point finished · ")
    assert out["none"] == "Least sure measure: total, 98.9 % chance that it gains", "a measure in its own units has no range"
    assert out["compare"] == "Least sure measure: total, 98.9 % chance that it gains · 4 held-back cases"
    assert out["levels"] is False and out["one"] == "Chance about 99 % · 4 held-back cases", "goals in order keep their words"
    body = _strip_branches(STUDY_PAGE)
    assert body.count("told: toldOf(f, ") == 2 and body.count('told: same ? "" : toldOf(f, ') == 1, "the use, keep and worse strips"
    assert "return EK.isPick(f) ? EK.pickCaption(f, (S.st.results || {}).measure) : " in _page_function(STUDY_PAGE, "toldOf")


def test_a_pick_s_range_starts_at_its_sentence_s_at_least():
    """Statistician 2, J2: the low end a pick's strip and caption draw is the bound its sentence says "gains at
    least" of, at the comparison's own level (`bound_pct`, the 98 % range of a 99 % pick), never the one-measure
    90 % range's; a measure that moved the same on every held-back case shows no range, and says so. The Study
    strip and a side of Compare both draw `EK.shownRange`."""
    import math
    import re

    from test_confirm_measures import _at_least, measure
    from test_verdict import _pick_words

    # Read on the measure that must gain, at 98.33 %: its range is between its bounds, each end 98.33 % sure.
    words, _ = _pick_words([measure("rate")], {"rate": _at_least(2.1, "maximize")})
    tied, _ = _pick_words([measure("rate")], {"rate": [math.log(1.02)] * 4}, level=0.99)
    assert words["decision"] == "use" and words["range_name"] == "98.33 % sure of each end"
    assert words["range_pct"][0] == words["bound_pct"] != words["range90"][0]
    out = _node(f"""var f = {json.dumps(words)}, t = {json.dumps(tied)};
      process.stdout.write(JSON.stringify({{ caption: EK.pickCaption(f), shown: EK.shownRange(f),
        tied: EK.pickCaption(t), tiedShown: EK.shownRange(t),
        one: EK.shownRange({{ mean: 2, range90: [1, 3] }}) }}));""")
    at_least = re.search(r"gains at least (\d+\.\d) %", words["line"]).group(1)
    assert f"Likely between {at_least} % better and " in out["caption"], (words["line"], out["caption"])
    assert out["caption"].endswith(" (98.33 % sure of each end)"), out["caption"]
    assert out["shown"][1:4] == [*words["range_pct"], "98.33 % sure of each end"]
    assert tied["tied"] is True and tied["range_pct"] is None and out["tiedShown"] is None
    assert out["tied"] == ("Least sure measure: rate, 94 % chance that it gains · The same on every held-back case: 2.0 % "
                           "better, read by the signs of its 4 held-back cases")
    assert out["one"] == [2, 1, 3, "90 % range", 1], "a one-measure check keeps its 90 % range"
    assert "var r = EK.shownRange(f) || [f.mean, null, null];" in COMPARE_PAGE


def test_a_pick_read_by_its_signs_draws_no_range_and_says_so_as_its_line_does():
    """Statistician 3, L2: a measure read by the signs of its held-back cases has no posterior bound or range
    (`bound_pct`, `range_pct` and `range_name` null, `by_signs` true); the page draws none and its caption says
    what the line says: read by the signs of its 8 held-back cases."""
    from test_confirm_measures import measure
    from test_verdict import _pick_words

    words, _ = _pick_words([measure("rate")], given={"rate": [(4.0, 5.0)] * 7 + [(4.0, 13.0)]}, level=0.99)
    assert words["decision"] == "use" and words["by_signs"] is True and words["tied"] is False
    assert (words["bound_pct"], words["range_pct"], words["range_name"]) == (None, None, None)
    out = _node(f"""var f = {json.dumps(words)};
      process.stdout.write(JSON.stringify({{ caption: EK.pickCaption(f), shown: EK.shownRange(f) }}));""")
    assert out["shown"] is None and "range" not in out["caption"].replace("no range", "")
    assert out["caption"] == "Least sure measure: rate, over 99 % chance that it gains · Read by the signs of its 8 held-back cases: no range"
    assert "read by the signs of its 8 held-back cases" in words["line"]


def test_a_range_written_before_a1_keeps_its_own_name_and_digits():
    """Decision 15: a comparison written before A1 has only `ci95`: its 95 % range, in its own two decimals."""
    out = _node("""process.stdout.write(JSON.stringify({
        keep: EK.rangeCaption({ decision: "keep", chance: 0.5, ci95: [-1.234, 3.456], posterior: false }),
        shown: EK.shownRange({ mean: 1, ci95: [-1.234, 3.456] }), none: EK.shownRange({ mean: 1 })}));""")
    assert out["keep"] == "Chance under 90 % · 95 % range from 1.23 % worse to 3.46 % better"
    assert out["shown"] == [1, -1.234, 3.456, "95 % range", 2] and out["none"] is None


# ---------------------------------------------------------------------------
# v2 stage 3b: one strip, tabs under it
# ---------------------------------------------------------------------------

STUDY_SCRIPTS = ["plots.js", *(f"pages/{p.name}" for p in sorted((STATIC / "js" / "pages").glob("study*.js")))]


def _study(*parts: str):
    """`parts` under node with the whole Study page loaded: `S` is the page's `EK.study`, `study(o)` gives it a run
    (a study of one goal, searching, without AI help, unless `o` says otherwise), `phone(true)` a narrow window."""
    scripts = [(STATIC / "js" / name).read_text(encoding="utf-8") for name in STUDY_SCRIPTS]
    return _node(*scripts, """
      S = EK.study;
      var narrow = false;
      function phone(on) { narrow = on; }
      window.matchMedia = function () { return {matches: narrow}; };
      window.innerWidth = 1280;
      document.getElementById = function () { return null; };
      EK.isCurrent = function () { return true; };
      function study(o) {
        o = o || {};
        S.st = {slug: "t", run: "r1", group: "", view: "overview", picks: [], h: {settings: []},
          doc: {study: {name: "Tours", goal: {levels: o.levels || [{kpi: "length", direction: "lower"}]}, vary: o.code ? {code: {}} : {settings: {a: "tune"}},
                        cases: {training: ["a.json", "b.json"], test: ["c.json"]}, budget: {hours: 1}},
                runs: [{id: "r1", started_at: "2026-11-08T17:19:00"}], state: {}},
          status: Object.assign({phase: "search", rounds: {done: 2, planned: 4}, time: {}, best: {}, spent: null,
                                 goal: {kpi: "length", says: "tour length", label: "Tour length", direction: "lower"}}, o.status),
          tries: o.tries || null, results: o.results || null, combos: o.combos || null};
      }
      """, *parts)


def test_the_study_page_opens_on_overview_and_reads_old_addresses():
    """`?view=` as it was written down before (`tries`), as the table's links write it (`combinations`), as a code study's and a
    settings study's links say it, and anything else: the tab it opens."""
    out = _study("""
      study();
      var plain = {};
      [undefined, "", "tries", "combinations", "nonsense", "overview", "settings", "code", "cases", "run", "tradeoff", "ai"]
        .forEach(function (v) { plain[String(v)] = S.viewOf(v); });
      study({code: true, levels: [{kpi: "a"}, {kpi: "b"}], status: {spent: {line: "AI: $0.50"}}});
      var code = ["settings", "code", "tradeoff", "ai", "combinations"].map(S.viewOf);
      study({code: true, status: {bakeoff_refs: ["x"]}});
      process.stdout.write(JSON.stringify({plain: plain, code: code, bakeoff: S.viewOf("combinations")}));""")
    assert out["bakeoff"] == "overview", "a bake-off has no search"
    assert out["plain"] == {"undefined": "overview", "": "overview", "tries": "overview", "combinations": "combinations",
                            "nonsense": "overview", "overview": "overview", "settings": "settings", "code": "settings",
                            "cases": "cases", "run": "run", "tradeoff": "overview", "ai": "overview"}
    assert out["code"] == ["code", "code", "tradeoff", "ai", "combinations"]
    assert "viewOf(query.view)" in _page_function(STUDY_PAGE, "render")


def test_the_tabs_of_a_study_with_one_goal_and_no_ai_show_no_reserved_tab():
    out = _study("""
      var both = [{kpi: "a"}, {kpi: "b"}], ai = {spent: {line: "AI: $0.00 of $1.50"}};
      function keys(o) { study(o); return S.viewKeys().join(" "); }
      study();
      process.stdout.write(JSON.stringify({plain: keys(), goals: keys({levels: both}), ai: keys({status: ai}),
        all: keys({levels: both, status: ai, code: true}),
        words: (String(EK.viewTabs("run", {cases: 2}, ["overview", "combinations", "settings", "code", "cases", "run", "tradeoff", "ai"]))
          .match(/<button[^>]*>[^<]*/g) || []).map(function (b) { return b.split(">")[1]; })}));""")
    assert out["plain"] == "overview combinations settings cases run"
    assert out["goals"] == "overview combinations settings cases run tradeoff" and out["ai"] == "overview combinations settings cases run ai"
    assert out["all"] == "overview combinations code cases run tradeoff ai"
    assert out["words"] == ["Overview", "Combinations", "Settings", "Code", "Cases", "The run", "Trade-off", "AI"]


def test_a_reserved_tab_says_one_sentence_and_nothing_else():
    out = _study("""
      study({levels: [{kpi: "a"}, {kpi: "b"}], status: {spent: {line: "AI: $0.00 of $1.50"}}});
      function words(view) { S.st.view = view; return String(S.viewHtml(view)).replace(/<[^>]*>/g, "").trim(); }
      S.st.picks = ["c1"];
      process.stdout.write(JSON.stringify({tradeoff: words("tradeoff"), ai: words("ai"), bar: String(S.pickedHtml())}));""")
    assert out["tradeoff"] == "Reading the trade-off of this run.", "the Trade-off tab draws its document (test_tradeoff_page)"
    assert out["ai"] == "Designed next: what the AI proposed, and what came of it."
    assert out["bar"] == "", "nor what is picked"


def test_results_are_fetched_again_when_the_phase_or_the_round_changes():
    """While it searches the results waited for the end, so The run's facts stood still. `wantsResults(before, after)`
    reads two status documents; `load` asks it."""
    out = _study("""
      function s(phase, done, current, group) { return {phase: phase, rounds: {done: done, current: current, planned: 4}, group: group && {name: group}}; }
      process.stdout.write(JSON.stringify({
        first: S.wantsResults(null, s("search", 0, 1)), same: S.wantsResults(s("search", 2, 3), s("search", 2, 3)),
        queued: S.wantsResults({phase: "queued"}, {phase: "queued"}),
        phase: S.wantsResults(s("starting", 0, 0), s("search", 0, 1)), round: S.wantsResults(s("search", 2, 3), s("search", 3, 4)),
        current: S.wantsResults(s("search", 2, null), s("search", 2, 3)), kind: S.wantsResults(s("search", 2, 3, "a"), s("search", 2, 3, "b")),
        going: S.wantsResults({phase: "search", group: {name: "a", current: "a"}}, {phase: "search", group: {name: "a", current: "b"}}),
        check: S.wantsResults(s("check", 4), s("check", 4)), done: S.wantsResults(s("check", 4), s("done", 4)), ended: S.wantsResults(s("done", 4), s("done", 4))}));""")
    assert out == {"first": True, "same": False, "queued": False, "phase": True, "round": True, "current": True, "kind": True, "going": True,
                   "check": True, "done": True, "ended": True}
    load = _page_function(STUDY_PAGE, "load")
    assert "wantsResults(before, " in load and '"/results"' in load


def test_results_that_could_not_be_read_are_kept_and_asked_for_again():
    """A round changed and its results failed: the ones on the page stay, and the next load asks again though nothing
    changed since; another kind of case's are never kept for this one."""
    out = _study("""
      study({status: {rounds: {done: 2, planned: 4}}, results: {n: 2}});
      var fails = true, asked = 0, group = null, said = [];
      EK.get = function (path) {
        if (/results/.test(path)) { asked += 1; return fails ? Promise.reject(new Error("no")) : Promise.resolve({n: 3}); }
        return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {done: 3, planned: 4}, group: group} : null);
      };
      function note() { said.push([asked, S.st.results && S.st.results.n, !!S.st.owed]); }
      S.load().then(note).then(function () { return S.load(); }).then(note)
        .then(function () { fails = false; return S.load(); }).then(note)
        .then(function () { return S.load(); }).then(note)
        .then(function () { fails = true; group = {name: "b"}; return S.load(); }).then(note)
        .then(function () { process.stdout.write(JSON.stringify(said)); });""")
    assert out == [[1, 2, True], [2, 2, True], [3, 3, False], [3, 3, False], [4, None, True]], out


def test_a_run_whose_results_have_not_arrived_claims_nothing_and_is_asked_again():
    """The poll that lands `done` and fails to read the results: no decision, no *Settings found, not recommended*, nothing announced, and
    the poll goes on until they arrive; then the page is drawn as ever. Nothing was read at first: the same."""
    out = _study("""
      var keep = {decision: "keep", state: "unclear", line: "Not proven.", advice: "Keep today's settings."};
      function look(o, owed) {
        study(o); S.st.owed = owed;
        return {decision: S.decisionOf(), strip: String(S.statusStrip()).replace(/<[^>]*>/g, " "), hand: String(S.overview()).indexOf("not recommended") >= 0,
                compact: String(S.compactStrip()), kinds: S.perGroup()};
      }
      var done = {phase: "done"}, stale = {final: {state: "missing", line: "There is no final check for this run."}, per_group: {line: "Not all.", groups: []}};
      process.stdout.write(JSON.stringify({stale: look({status: done, results: stale}, true), none: look({status: done}, true),
        read: look({status: done, results: {final: keep}}, false)}));""")
    for key in ("stale", "none"):
        seen = out[key]
        assert seen["decision"] is None and seen["hand"] is False and seen["kinds"] is None, (key, seen)
        assert "No answer yet" in seen["strip"] and "no final check" not in seen["strip"] and "Keep" not in seen["strip"], (key, seen)
    assert out["read"]["decision"] == "keep" and out["read"]["hand"] is True
    companion = _page_function(STUDY_PAGE, "companion")
    assert "unread()" in companion.split("strip()")[0], "Pepper waits for the answer"
    assert companion.index("document.title = ") < companion.index("unread()"), "the window's title does not: it says that the run ended"
    render, update = _page_function(STUDY_PAGE, "render"), _page_function(STUDY_PAGE, "update")
    assert "EK.every(2500, beat)" in render and "isLive() || st.owed ? load" in _page_function(STUDY_PAGE, "beat")
    assert "unread()" in update and "S.st.over" in update, "the study's runs are asked for when it ended and when they arrive"


def test_pepper_says_not_checked_yet_and_the_title_that_the_run_ended():
    """Her sentence has the strip's tag, live and stopped by you; the window's title is the run's while its results are owed."""
    out = _node(_page_function(STUDY_PAGE, "companion"), """
      var live = true, owed = false, kind = "running", x = {}, said = [];
      function unread() { return owed; } function isLive() { return live; } function finalOf() { return {}; } function heldCount() { return 1; } function notify() {}
      EK.pepperPhase = function () { return "egg"; }; EK.companion = {show: function (o) { said.push(o.say); }};
      S.cardState = function () { return {kind: kind}; }; S.strip = function () { return x; };
      S.st = {slug: "t", run: "r1", status: {phase: "search"}, doc: {study: {name: "Tours"}}};
      x = {head: "Best so far: 1.9 % lower cost, on cases it learned from", tag: "Not checked yet", sub: "Round 2."};
      companion();
      x = {head: "No answer yet", tag: "", sub: "adding runs."}; companion();
      var titles = [document.title];
      live = false; owed = true; S.st.status.phase = "done"; kind = "finished"; companion(); titles.push(document.title);
      S.st.status.phase = "stopped"; kind = "stopped"; companion(); titles.push(document.title);
      process.stdout.write(JSON.stringify({said: said, titles: titles}));""")
    assert out["said"] == ["Best so far: 1.9 % lower cost, on cases it learned from. Not checked yet. Round 2.", "No answer yet. adding runs."]
    assert out["titles"] == ["Running: Tours · evolvekit", "Done: Tours · evolvekit", "Tours · evolvekit"]
    stopped = _study("""study({status: {phase: "stopped", can_resume: true, best: {pct: 3.8, says: "3.8 % lower tour length"}}});
      process.stdout.write(JSON.stringify(S.strip().tag));""")
    assert stopped == "Not checked yet"


def test_a_run_that_ends_is_drawn_by_parts_as_any_poll():
    """Decision 14: what is typed, open, picked, focused and scrolled in a part that did not change survives the moment the
    verdict lands: the page is drawn once, and every poll after it part by part."""
    out = _node(_page_function(STUDY_PAGE, "update"), _page_function(STUDY_PAGE, "unread"), """
      var did = [], live = true;
      document.getElementById = function () { return {}; };
      function isLive() { return live; }
      function draw() { did.push("whole"); } function openAsked() {}
      function watchRuns() { did.push("runs"); } function drawHead() { did.push("head"); } function drawNotices() {} function companion() {}
      function drawStrip() { did.push("strip"); } function drawEarlier() { did.push("earlier"); } function drawGroups() { did.push("groups"); } function drawView() { did.push("view"); }
      S.st = {over: false, owed: false}; S.holdCards = function (draw) { draw(); }; S.refreshDrawer = function () { did.push("drawer"); };
      update(); did.push("|");
      live = false; S.st.owed = true; update(); did.push("|"); update(); did.push("|");
      S.st.owed = false; update();
      process.stdout.write(JSON.stringify(did.join(" ")));""")
    parts = "head strip earlier groups view drawer"
    assert out == f"{parts} | {parts} runs | {parts} | {parts} runs", "the study's runs when it ended, and when its results came"
    assert "drawAgain" not in STUDY_PAGE and len(re.findall(r"(?<!function )\bdraw\(main\)", STUDY_PAGE)) == 1, "the page is drawn whole once"


def test_load_takes_the_results_after_the_status_that_wants_them():
    """A round that ended: the new status and the results of that round are put on the page together."""
    out = _study("""
      study({status: {rounds: {done: 2, planned: 4}}, results: {n: 2}});
      var asked = [], round = 2;
      EK.get = function (path) { asked.push(path.replace(/.*[/]/, "").replace(/[?].*/, ""));
        return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {done: round, planned: 4}} : /results/.test(path) ? {n: round} : null); };
      S.load().then(function () {
        var still = asked.slice();
        round = 3; asked = [];
        return S.load().then(function () { process.stdout.write(JSON.stringify({still: still, moved: asked, n: S.st.results.n, done: S.st.status.rounds.done})); });
      });""")
    assert out == {"still": ["status", "tries", "combinations"], "moved": ["status", "tries", "combinations", "results"], "n": 3, "done": 3}


def test_the_combinations_come_with_every_poll_and_once_more_when_the_run_ends():
    """Decision 11. Those asked for beside the status that says it ended may be from before the end; ones that could not be
    read are kept and asked for again, but never another kind of case's; a bake-off has none."""
    out = _study("""
      study({status: {rounds: {done: 2, planned: 4}}});
      var phase = "search", group = null, n = 0, fails = false, said = [];
      EK.get = function (path) {
        if (/combinations/.test(path)) { n += 1; return fails ? Promise.reject(new Error("no")) : Promise.resolve({n: n, rows: [], measures: [], settings: [], counts: {all: 0}}); }
        return Promise.resolve(/status/.test(path) ? {run: "r1", phase: phase, rounds: {done: 2, planned: 4}, group: group} : null);
      };
      function note() { said.push([n, S.st.combos && S.st.combos.n, !!S.st.rowsOwed]); }
      S.load().then(note).then(function () { phase = "done"; return S.load(); }).then(note)
        .then(function () { fails = true; return S.load(); }).then(note)
        .then(function () { group = {name: "b"}; return S.load(); }).then(note)
        .then(function () { study({status: {phase: "check", bakeoff_refs: ["x"]}}); return S.load(); }).then(note)
        .then(function () { process.stdout.write(JSON.stringify(said)); });""")
    assert out == [[1, 1, False], [3, 3, False], [4, 3, True], [6, None, True], [6, None, False]], (out, "of the kind that turned up they are asked for again")


def test_a_load_asks_for_one_kind_of_case():
    """Without a kind in the address the status says which is shown, and the others are asked for of that one: the run may go
    on to the next in between. Of a run with no kinds, and of a kind that was picked, all are asked for together."""
    out = _study("""
      study({status: {rounds: {done: 2, planned: 4}}});
      var kind = "a", asked = [];
      EK.get = function (path) {
        var what = path.replace(/.*[/]/, "").replace(/[?].*/, ""), of = (/group=([^&]*)/.exec(path) || ["", ""])[1], shown = of || kind;
        asked.push(what + ":" + of);
        if (what === "status") { kind = kind && "b"; return Promise.resolve({run: "r1", phase: "search", rounds: {done: 2, planned: 4}, group: shown && {name: shown}}); }
        return Promise.resolve(what === "combinations" ? {of: shown, rows: [], counts: {}, measures: [], settings: [], start: {}} : what === "tries" ? {of: shown} : null);
      };
      function took() { return [asked.splice(0).join(" "), ((S.st.status || {}).group || {}).name || "", (S.st.tries || {}).of, (S.st.combos || {}).of]; }
      var seen = {};
      async function go() {
        await S.load(); seen.known = took();
        kind = "a"; await S.load(); seen.poll = took();
        S.st.group = "c"; var p = S.load(); seen.together = asked.length; await p; seen.picked = took();
        S.st.group = ""; S.st.status = null; kind = "a"; await S.load(true); seen.first = took();
        kind = ""; S.st.status = {rounds: {}}; p = S.load(); seen.plain = asked.length; await p; asked = [];
        S.st.group = "gone"; kind = "b"; EK.get = (function (get) { return function (path) { return get(path.replace("group=gone", "x=1")); }; })(EK.get);
        await S.load(); seen.gone = took();
        await S.load(); seen.still = took();
        S.st.group = ""; S.st.status.group = {name: "b"}; asked = []; S.beat && (S.st.status.phase = "done", S.st.owed = false, S.st.rowsOwed = true, S.st.rowsAt = 0, S.st.runsAt = 1e15, S.beat());
        seen.alone = asked.splice(0).join(" ");
        process.stdout.write(JSON.stringify(seen));
      }
      go();""")
    assert out["known"][1:] == ["a", "a", "a"], "it turned out to be per kind of case: asked for again, of that one"
    assert out["poll"] == ["status: tries:a combinations:a", "a", "a", "a"], "the status first; the run went on to b meanwhile"
    assert out["together"] == 3 and out["picked"][1:] == ["c", "c", "c"] and out["picked"][0].startswith("status:c tries:c combinations:c")
    assert out["first"][1:] == ["a", "a", "a"] and "results:a" in out["first"][0] and out["plain"] == 3
    assert out["gone"][1:] == ["b", "b", "b"], "a kind the server does not know is the one it answered with"
    assert out["still"] == ["status: tries:b combinations:b", "b", "b", "b"], "from then on the status comes first"
    assert out["alone"] == "combinations:b", "those that were owed, of the kind that is shown"


def test_an_answer_that_comes_after_a_later_one_is_dropped():
    out = _study("""
      study();
      var waiting = [];
      EK.get = function (path) { return new Promise(function (answer) { waiting.push([path, answer]); }); };
      function answer(from, phase) { waiting.slice(from, from + 3).forEach(function (w) { w[1](/status/.test(w[0]) ? {run: "r1", phase: phase, rounds: {done: 2, planned: 4}} : null); }); }
      var slow = S.load(), fast = S.load();
      answer(3, "search");
      fast.then(function () {
        S.st.status.newer = true;
        answer(0, "search");
        return slow;
      }).then(function () { process.stdout.write(JSON.stringify(S.st.status.newer === true)); });""")
    assert out is True


def test_the_tabs_scroll_sideways_on_a_phone_and_show_no_counts():
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    rules = "".join(re.findall(r"@media \(max-width: 759\.98px\) \{((?:[^{}]*\{[^{}]*\})*)\s*\}", css))
    tabs = re.search(r"\.tabs \{([^}]*)\}", rules).group(1)
    assert "overflow-x: auto" in tabs and "flex-wrap: nowrap" in tabs
    assert re.search(r"\.tab-count \{[^}]*display: none", rules), "a window made narrow hides the counts too"
    tab = re.search(r"\.tab \{([^}]*)\}", css).group(1)
    assert "min-height: 44px" in tab and "white-space: nowrap" in tab and "flex: none" in tab
    assert ".tab:focus-visible { outline-offset: -2px; }" in css, "the box that scrolls would cut the focus ring"
    out = _study("""
      study({tries: {available: true, cases: ["a", "b"], parameters: [{name: "a"}], combinations: []}});
      var wide = String(S.tabsHtml());
      phone(true);
      process.stdout.write(JSON.stringify({wide: wide, phone: String(S.tabsHtml())}));""")
    assert out["wide"].count("tab-count") == 2 and "tab-count" not in out["phone"], "Settings 1, Cases 2"


def test_the_compact_strip_has_the_state_the_headline_and_one_button():
    """On every tab but Overview: a mark or a pulse, the state word, the same headline, and one button: Stop, or Save
    settings file on use. On a phone, with a decision, the decision's word and the verdict's own two figures, with a
    link to Overview; the figures only when they are the goal's."""
    out = _study("""
      var final = {state: "confirmed", decision: "use", line: "Probably better: 3.1 % lower tour length.", advice: "Use the new settings.",
                   mean: 3.1, chance: 0.97, chance_words: "about 97 %", range90: [0.9, 5.3], n: 5};
      function r(f, more) { return Object.assign({final: Object.assign({}, final, f), downloads: [{name: "settings_json"}],
        measure: {direction: "lower"}, best_id: "c1"}, more); }
      function strip(o, small) { phone(!!small); study(o); S.st.status.rounds.current = 3; S.st.view = "cases"; var h = String(S.compactStrip()); phone(false); return h; }
      var done = {phase: "done"};
      process.stdout.write(JSON.stringify({
        live: strip({status: {best: {pct: 3.8, says: "3.8 % lower tour length"}}}),
        none: strip(), livePhone: strip({status: {best: {pct: 3.8, says: "3.8 % lower tour length"}}}, true),
        queued: strip({status: {phase: "queued", sentence: "Waiting for 'Other' to finish."}}),
        check: strip({status: {phase: "check"}}),
        use: strip({status: done, results: r()}), keep: strip({status: done, results: r({decision: "keep", state: "unclear", recheck: {label: "Again"}})}),
        failed: strip({status: {phase: "failed", error: "no such file", can_resume: true}}),
        usePhone: strip({status: done, results: r()}, true),
        higher: strip({status: done, results: r({}, {measure: {direction: "higher"}})}, true),
        second: strip({status: done, results: r({}, {numbers_from: {level: 2, kpi: "legs"}})}, true),
        nomean: strip({status: done, results: r({decision: "keep", state: "same", mean: null, chance_words: ""})}, true),
        unread: strip({status: done}, true),
        kinds: strip({status: done, results: r({}, {per_group: {decision: "keep", line: "Per kind of case: not every group.", groups: [{}, {}]}})}, true),
        skipped: strip({status: done, results: r({state: "skipped", decision: null, line: "Nothing beat the starting point."})}, true)}));""")
    said = {k: re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", v)).strip() for k, v in out.items()}
    assert said["live"] == "Searching · round 3 of 4 Best so far: 3.8 % lower tour length, on cases it learned from Not checked yet Stop"
    assert "pulse" in out["live"] and "verdict-mark" not in out["live"]
    for key, markup in out.items():
        assert "aria-live" not in markup and "role=" not in markup, f"{key}: #strip-said announces, not the strip"
    assert said["none"] == "Searching · round 3 of 4 Best so far: nothing yet Stop"
    assert said["livePhone"] == said["live"], "only a decision is shortened on a phone"
    assert said["queued"] == "Queued Starts after Other Remove from queue" and "pulse" not in out["queued"]
    assert said["check"].startswith("Final check") and said["check"].endswith("No answer yet Stop the check")
    assert said["use"] == "Use it · final check on 5 cases Probably better: 3.1 % lower tour length. Save settings file"
    assert "is-accent" in out["use"] and 'data-act="save-settings"' in out["use"] and "copy-summary" not in out["use"]
    assert said["keep"] == "Keep · final check on 5 held-back cases Probably better: 3.1 % lower tour length.", "no button: nothing else"
    assert "is-accent" not in out["keep"] and "data-act" not in out["keep"]
    assert said["failed"].startswith("Stopped by an error") and "data-act" not in out["failed"] and "no such file" not in said["failed"]
    assert said["usePhone"] == "Use it 3.1 % lower · about 97 % The answer"
    assert 'data-act="view" data-arg="overview"' in out["usePhone"] and "save-settings" not in out["usePhone"]
    assert "3.1 % higher · about 97 %" in said["higher"], "the direction of the measure that decided"
    assert said["second"] == "Use it The answer", "another level's figures: the word alone"
    assert said["nomean"] == "Keep The answer"
    assert said["unread"] == "Finished No answer yet", "a finished run without results: no decision, no figure"
    assert said["kinds"] == "Keep The answer", "the run's decision, no figure of one group"
    assert said["skipped"].endswith("Nothing beat the starting point."), "no decision: the line whole, on a phone too"
    for key, words in said.items():
        assert "undefined" not in words and "NaN" not in words, key
    update = _page_function(STUDY_PAGE, "drawStrip")
    assert "stripNow()" in update and "lastStrip" in update, "redrawn only when its markup changed"


def test_the_header_says_when_the_run_started_and_ended_and_the_goal():
    """Ruling 20: from `time.started` and `time.ended`; a document without them says the start as it did."""
    out = _study("""
      function head(o) { study(o); return String(S.header()).replace(/<[^>]*>/g, " ").replace(/\\s+/g, " "); }
      process.stdout.write(JSON.stringify({live: head({status: {time: {started: "Mon 20:00", ended: null}}}),
        over: head({status: {phase: "done", time: {started: "Mon 20:00", ended: "Tue 13:42"}}}), old: head({status: {phase: "done"}}),
        kinds: head({status: {group: {name: "a", cases: {test: 2}}, time: {started: "Sun 15:07", ended: "Sun 20:16"}}}),
        kindsOver: head({status: {phase: "done", group: {name: "a", cases: {test: 2}}, time: {started: "Sun 15:07", ended: "Sun 20:16"}}}),
        higher: head({status: {goal: {says: "share on time", direction: "higher"}}}), none: head({status: {goal: null}})}));""")
    for key in ("kinds", "kindsOver"):
        assert "Study · started 8 Nov 17:19 " in out[key] and "Sun" not in out[key], "the run's own start, never the picked group's times"
    assert "Study · started Mon 20:00 " in out["live"] and "2 study cases · 1 held back · goal: lower tour length" in out["live"]
    assert "Study · Mon 20:00 to Tue 13:42 " in out["over"]
    assert "Study · 8 Nov 17:19 " in out["old"] and "undefined" not in out["old"]
    assert "goal: higher share on time" in out["higher"] and "goal" not in out["none"]


def test_the_header_says_every_goal_in_the_order_the_run_compares_them():
    """Two or more goals: the run's own (`best.levels`), in the words of one goal; before a run has begun, the study's."""
    out = _study("""
      function head(o) { study(o); return String(S.header()).replace(/<[^>]*>/g, " ").replace(/\\s+/g, " "); }
      var two = [{kpi: "length", direction: "minimize"}, {kpi: "leg", direction: "minimize"}], kpis = [{name: "length", says: "Tour length"}, {name: "leg", says: "Longest leg"}, {name: "share", says: "CO2 share"}];
      var own = [{kpi: "length", direction: "lower"}, {kpi: "leg", direction: "lower"}];
      process.stdout.write(JSON.stringify({
        two: head({levels: own, status: {best: {levels: two}}, results: {kpis: kpis}}),
        three: head({status: {best: {levels: two.concat([{kpi: "share", direction: "maximize"}])}}, results: {kpis: kpis}}),
        early: head({status: {best: {levels: two}}}),
        queued: head({levels: own, status: {phase: "queued", rounds: {done: 0, planned: 4}}}),
        starting: head({levels: own, status: {phase: "starting", rounds: null}}),
        resumed: head({levels: own, status: {phase: "starting", rounds: {done: 2, planned: 4}}}),
        again: head({levels: own, status: {phase: "queued", rounds: {done: 2, planned: 4}}}),
        resumedTwo: head({levels: own, status: {phase: "starting", best: {levels: two}}, results: {kpis: kpis}}),
        edited: head({levels: own, status: {phase: "done"}}),
        one: head({status: {best: {levels: null}}, results: {kpis: kpis}}),
        none: head({levels: own, status: {goal: null}})}));""")
    assert "1 held back · goals: lower tour length, then lower longest leg " in out["two"]
    assert "goals: lower tour length, then lower longest leg, then higher CO2 share " in out["three"]
    assert "goals: lower tour length, then lower leg " in out["early"], "before the results are read, the measure's own name"
    for fresh in ("queued", "starting"):
        assert "goals: lower tour length, then lower leg " in out[fresh]
    for going in ("resumed", "again"):
        assert "goal: lower tour length " in out[going] and "leg" not in out[going], "a run that goes on is not today's study"
    assert "goals: lower tour length, then lower longest leg " in out["resumedTwo"], "it says its own goals"
    assert "goal: lower tour length " in out["edited"] and "leg" not in out["edited"], "the study may have been changed since that run"
    assert "goal: lower tour length " in out["one"] and "goal" not in out["none"]
    assert "overflow-wrap: anywhere" in _css(".title-main h1, .title-main p"), "wrapped, never cut"


def test_every_place_says_a_combinations_one_figure():
    """Ruling 18: the hover card, the drawer and the Settings panels show `change_pct`, the strip's figure (the
    change of the plain averages), where the mean of the cases' changes (`pct`) could differ by tenths."""
    out = _study("""
      var c = {id: "c1", n: 7, round: 2, full: true, pct: 3.6, change_pct: 3.8, cases: {full: {"a.json": 1.2}}, params: {a: 2}};
      var base = {id: "s", base: true, n: 0, pct: 0, change_pct: 0, cases: {}, params: {a: 1}};
      study({tries: {available: true, cases: ["a.json"], full_stage: "full", base: "s", parameters: [{name: "a", type: "int", low: 1, high: 9, default: 1}], combinations: [base, c]}});
      var card = S.cardLines({id: "c1"}), cas = S.cardLines({id: "c1", cs: "a.json"});
      var top = EK.settingsPanel(S.st.tries, S.st.tries.parameters[0], {W: 300}).points[0].y;
      c.pct = -2;
      var moved = EK.settingsPanel(S.st.tries, S.st.tries.parameters[0], {W: 300}).points[0].y;
      process.stdout.write(JSON.stringify({card: card[1], cas: cas[1], same: top === moved,
        none: EK.changeOf({pct: 3, change_pct: null}), before: EK.changeOf({pct: 3})}));""")
    assert out["card"] == "3.8 % lower (not checked)"
    assert out["cas"] == "a: 1.2 % lower (not checked)", "a case's own figure stays"
    assert out["same"] is True and out["none"] is None and out["before"] == 3
    assert "EK.change(row.change_pct" in _page_function(STUDY_PAGE, "figure") and "change_pct: EK.changeOf(c)" in _page_function(STUDY_PAGE, "fromTry")


def test_the_overview_holds_what_was_under_the_views_and_the_run_the_details():
    """Nothing of the page goes missing in the new frame: the chart with its legend, the groups' verdicts, what changes and
    What next are Overview's; what Details said and the files are The run's, a card each."""
    overview = _page_function(STUDY_PAGE, "overview")
    for part in ("groupVerdicts()", "chartCard(", "whatChanges(", "nextSteps()"):
        assert part in overview
    chart = _page_function(STUDY_PAGE, "chartCard")
    assert "EK.bestChart(" in chart and "EK.chartLegend(" in chart and "sayLine(" in chart
    run = _page_function(STUDY_PAGE, "theRun")
    for name, part in (("setup", "setUp()"), ("files", "files()"), ("ran", "howItRan()"), ("wrong", "whatWentWrong()"), ("cost", "whatItCost()"), ("figures", "figures()")):
        assert f'S.slot("{name}", {part})' in run, part
    assert "handOver" not in STUDY_PAGE and "function details(" not in STUDY_PAGE and "section-fold" not in STUDY_PAGE
    draw = _page_function(STUDY_PAGE, "draw")
    order = [draw.index(x) for x in ("header()", "notices()", "strip-slot", "earlierHtml()", "groupChips()", "tabs-slot", "view-panel")]
    assert order == sorted(order), "header, notices, strip, an earlier run's use, group chips, tabs, tab body"


def test_a_poll_redraws_only_the_part_that_changed_and_keeps_the_focus():
    """Ruling 25: a tab's parts are slots of their own; a slot is redrawn when its markup changed, and what had the
    focus in it (the same plot, button or link) has it again, without moving the scroll."""
    slots = _page_function(STUDY_PAGE, "drawSlots")
    assert "data-slot" in slots and "redraw(" in slots and "S.drawPlots(" in slots
    out = _node(_page_function(STUDY_PAGE, "placeOf"), _page_function(STUDY_PAGE, "redraw"), """
      function el(attrs, place) { return {attrs: attrs, focused: null, getAttribute: function (k) { return attrs[k] == null ? null : attrs[k]; },
        closest: function () { return place ? el({"data-slot": place}) : null; }, focus: function (o) { this.focused = o; }}; }
      var old = el({"data-act": "copy"}, "hand"), fresh = [el({"data-act": "copy"}, "strip"), el({"data-act": "copy"}, "hand")];
      var box = {innerHTML: "", contains: function (x) { return x === old; }};
      EK.$$ = function () { return fresh; };
      document.activeElement = old;
      redraw(box, "new");
      var first = fresh.map(function (f) { return f.focused; });
      fresh.forEach(function (f) { f.focused = null; });
      document.activeElement = el({});
      redraw(box, "newer");
      process.stdout.write(JSON.stringify({first: first, html: box.innerHTML, then: fresh.map(function (f) { return f.focused; })}));""")
    assert out == {"first": [None, {"preventScroll": True}], "html": "newer", "then": [None, None]}, \
        "the button of its own slot, not the same one in the strip above"


def test_which_slots_changed():
    out = _node(_page_function(STUDY_PAGE, "changedSlots"), """
      var was = {key: "run:a b", made: {a: "1", b: "2"}};
      process.stdout.write(JSON.stringify({one: changedSlots(was, "run:a b", {a: "1", b: "3"}), same: changedSlots(was, "run:a b", {a: "1", b: "2"}),
        other: changedSlots(was, "run:a c", {a: "1", c: "2"}), tab: changedSlots(was, "cases:a b", {a: "1", b: "2"}), first: changedSlots(null, "run:a b", {a: "1", b: "2"})}));""")
    assert out == {"one": ["b"], "same": [], "other": None, "tab": None, "first": None}, "None: the whole tab"
    assert "changedSlots(" in _page_function(STUDY_PAGE, "drawSlots")
    assert "S.st.tabSeen = null" in _page_function(STUDY_PAGE, "syncTabs"), "other tabs: the one that is on is brought in sight again"
    assert "S.st.hover = null" in _page_function(STUDY_PAGE, "hoverEscape"), "Escape closes the card and the plot is redrawn again"


# ---------------------------------------------------------------------------
# the live strip's components (the strip itself: `test_study_page.py`)
# ---------------------------------------------------------------------------

def _timeline(rounds: int, done: int, *, check: bool = True, round_s: float = 100.0) -> str:
    """The segments of `rounds` rounds and the starting point, `done` of them done, as the status document has them (JSON)."""
    segments = [{"round": n, "start_s": n * round_s, "end_s": (n + 1) * round_s,
                 "state": "done" if n <= done else "running" if n == done + 1 else "planned",
                 "runs_done": 9 if n <= done + 1 else None, "runs_planned": 9 if n <= done else 12 if n == done + 1 else None}
                for n in range(rounds + 1)]
    end = (rounds + 1) * round_s
    if check:
        segments.append({"check": True, "start_s": end, "end_s": end + 4 * round_s, "state": "planned", "runs_done": None, "runs_planned": None})
    return json.dumps(segments)


def _labels(markup: str, width: float) -> list[tuple[float, float, str]]:
    """`(left, right, text)` of the timeline's labels in pixels, at the width of a character it was drawn for."""
    out = []
    for style, text in re.findall(r'<span class="tl-label[^"]*" style="([^"]*)">([^<]*)</span>', markup):
        w = len(text) * 7.3
        if "right:0" in style:
            out.append((width - w, width, text))
            continue
        left = float(re.search(r"left:([\d.]+)%", style)[1]) / 100 * width
        shift = float((re.search(r"translateX\(-([\d.]+)%\)", style) or [0, 0])[1]) / 100
        out.append((left - shift * w, left - shift * w + w, text))
    return sorted(out)


@pytest.mark.parametrize("width", [1168, 326])
@pytest.mark.parametrize("rounds,done", [(0, -1), (1, 0), (1, 1), (14, 5), (60, 3), (60, 58)])
def test_timelines_of_0_1_and_60_rounds_draw(rounds, done, width):
    """Every segment is there and wide enough to be seen, a number only where it fits, and no two labels of a row overlap."""
    phone = width < 760
    now = (done + 1.4) * 100
    end = (rounds + 5) * 100
    out = _node(f"""process.stdout.write(JSON.stringify(String(EK.liveTimeline({{segments: {_timeline(rounds, done)}, now_s: {now},
      eta: {{at_s: {end}, from_s: {end - 80}, to_s: {end + 80}, spread_s: 80, words: "Tue 13:50"}}, steps: [{{s: 100, pct: 0}}, {{s: 150, pct: 2}}],
      started: "Mon 20:00", words: {{now: "now", best: "flat since round 4 (1 h 12 min)"}}, width: {width}, phone: {json.dumps(phone)}}}))));""")
    assert out.count('class="tl-seg') == rounds + 2 and "NaN" not in out and "undefined" not in out
    assert 'role="img"' in out and "min-width" in _css(".tl-seg")
    for seg, text in re.findall(r'class="tl-seg[^"]*" style="[^"]*width:calc\(([\d.]+)%[^"]*">(\d*)</span>', out):
        assert not text or float(seg) / 100 * width >= len(text) * 7, (seg, text)
    if rounds == 60:
        assert not re.search(r'class="tl-seg[^>]*>\d\d</span>', out), "no number in a segment too narrow for it"
    rows: dict[str, list] = {}
    for style, text in re.findall(r'<span class="tl-label([^"]*)"[^>]*>([^<]*)</span>', out):
        rows.setdefault("above" if "is-above" in style else "below", []).append(text)
    below = [x for x in _labels(out, width) if x[2] in rows["below"]]
    for a, b in zip(below, below[1:]):
        assert a[1] <= b[0] + 0.01, (a, b)
    for left, right, text in _labels(out, width):
        assert left >= -0.01 and right <= width + 0.01, (text, left, right)


def test_a_timeline_without_segments_or_without_an_end_draws_nothing_wrong():
    out = _node(f"""
      function line(o) {{ return String(EK.liveTimeline(Object.assign({{started: "Mon 20:00", words: {{}}}}, o))); }}
      process.stdout.write(JSON.stringify({{none: line({{segments: []}}), missing: line({{}}),
        noend: line({{segments: {_timeline(3, 1)}, now_s: 250, eta: {{at_s: null}}, steps: []}}),
        one: line({{segments: {_timeline(3, 1)}, now_s: 250, steps: [{{s: 100, pct: 1}}, {{s: 200, pct: null}}]}}),
        flat: line({{segments: {_timeline(3, 1)}, now_s: 250, steps: [{{s: 100, pct: 0}}, {{s: 200, pct: 0}}]}}),
        noend_check: line({{segments: {_timeline(3, 1)}.map(function (s) {{ return s.check ? Object.assign(s, {{end_s: null}}) : s; }}), now_s: 250}}),
        falling: line({{segments: {_timeline(14, 13)}, now_s: 1000, eta: {{at_s: 1900, words: "Tue 13:50"}}, steps: [{{s: 100, pct: 2}}, {{s: 900, pct: -1}}],
          words: {{best: "flat since round 4 (1 h 12 min) after a while"}}}}),
        cut: line({{segments: [{{round: 1, start_s: 0, end_s: 50, state: "cut", runs_done: 3, runs_planned: null}},
          {{check: true, start_s: 50, end_s: 90, state: "cut", runs_done: 3, runs_planned: 6}}], now_s: 90}}),
        last: line({{segments: {_timeline(3, 2)}, now_s: 350, eta: {{at_s: 900, words: "Tue 13:50"}}, words: {{now: "now"}}}})}}));""")
    assert out["none"] == out["missing"] == ""
    assert "tl-end" not in out["noend"] and "tl-band" not in out["noend"] and "tl-rider" not in out["noend"]
    assert "tl-rider" in out["one"] and "tl-rider" in out["flat"]
    for key, markup in out.items():
        assert "NaN" not in markup and "undefined" not in markup and "Infinity" not in markup, key
    assert "about Tue 13:50" in out["last"], "no give or take: about"
    left, shift = re.search(r'is-above" style="left:([\d.]+)%;transform:translateX\(-([\d.]+)%', out["noend_check"]).groups()
    assert float(left) == 100 and float(shift) == 100, "a check whose end is not known: its label where it starts"
    note = re.search(r'class="tl-note" style="[^"]*top:(-?[\d.]+)px', out["falling"])
    assert float(note[1]) + 16 <= 20 and "top: 20px" in _css(".tl-label.is-above"), "the note is never in the row of the check's label"
    assert out["cut"].count("<i style") == 1 and "width:50.00%" in out["cut"], "filled only where a number was planned"
    noted = _node(f"""var o = {{segments: {_timeline(14, 5)}, now_s: 640, steps: [{{s: 100, pct: 1}}], words: {{best: "found in round 1"}}}};
      process.stdout.write(JSON.stringify([EK.liveTimeline(o).noted, EK.liveTimeline(Object.assign({{phone: true}}, o)).noted]));""")
    assert noted == [True, False]


def test_the_timeline_is_said_in_a_sentence_of_the_same_words():
    out = _node(f"""process.stdout.write(JSON.stringify(String(EK.liveTimeline({{segments: {_timeline(14, 5)}, now_s: 640,
      eta: {{at_s: 1900, from_s: 1800, to_s: 2000, spread_s: 3000, words: "Tue 13:50"}}, steps: [], started: "Mon 20:00",
      words: {{now: "now", best: "flat since round 4 (1 h 12 min)"}}}}))));""")
    aria = re.search(r'aria-label="([^"]*)"', out)[1]
    assert aria == ("Timeline: the starting point and rounds 1 to 5 done, round 6 running, rounds 7 to 14 and the final check to come; "
                    "ends Tue 13:50 give or take 50 min. Best so far: flat since round 4 (1 h 12 min).")


def test_a_finished_timeline_says_its_rounds_and_dates():
    segments = json.loads(_timeline(3, 3))
    segments[-1]["state"] = "done"
    out = _node(f"""process.stdout.write(JSON.stringify([String(EK.ranTimeline({{segments: {json.dumps(segments)}, started: "Mon 20:00", ended: "Tue 13:42"}})),
      String(EK.ranTimeline({{segments: []}})), String(EK.ranTimeline({{segments: {json.dumps(segments[:2])}}}))]));""")
    assert 'aria-label="The starting point and rounds 1 to 3 and the final check done, Mon 20:00 to Tue 13:42."' in out[0]
    assert out[0].count('class="rtl-seg') == 5 and "is-check" in out[0] and "Mon 20:00" in out[0] and "Tue 13:42" in out[0]
    assert out[1] == "" and "undefined" not in out[2]


def test_the_readouts_the_meter_and_the_note():
    out = _node("""process.stdout.write(JSON.stringify({
      reads: String(EK.readouts([{label: "Now", value: "Round 6", of: "of 14", sub: "58 of <b> runs done"}, {label: "Ends", pre: "about", value: "Tue 13:50",
        info: {id: "eta", label: "How the end is estimated", text: "From the plan."}}, null, {label: "Best so far", value: "3.8 %", of: "lower", tag: "Not checked yet"}])),
      long: String(EK.readouts([{label: "Starts", value: "after " + "a study with a long name ".repeat(4)}, {label: "Longest run", value: "4:50", meter: [290, 300]}])),
      meter: [[43, 100], [9, 3], [-1, 3], [1, 0], [null, 3]].map(function (m) { return String(EK.meter(m[0], m[1])); }),
      shut: String(EK.infoNote("eta", "How the end is estimated", "From <the> plan.")), open: String(EK.infoNote("eta", "How", "From <the> plan.", true)),
      none: String(EK.infoNote("eta", "How", ""))}));""")
    assert out["reads"].count('class="read"') == 3 and "n3" in out["reads"] and "58 of &lt;b&gt; runs done" in out["reads"]
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", out["reads"]))
    assert "Round 6 of 14" in text and "about Tue 13:50" in text and "3.8 % lower Not checked yet" in text
    assert "is-long" in out["long"] and 'width:96.67%' in out["long"] and "is-long" not in out["reads"]
    assert [re.search(r"width:([\d.]+)%", m)[1] if m else "" for m in out["meter"]] == ["43.00", "100.00", "0.00", "", ""]
    assert all('aria-hidden="true"' in m for m in out["meter"] if m), "the figure is beside it"
    assert 'aria-expanded="false"' in out["shut"] and "From" not in out["shut"] and 'data-act="note"' in out["shut"]
    assert 'aria-controls="note-eta"' in out["open"] and 'id="note-eta"' in out["open"] and "From &lt;the&gt; plan." in out["open"] and out["none"] == ""
    css = _css(".note-btn")
    assert "width: 44px" in css and "height: 44px" in css and "24px" in _css(".note-ring")


def test_the_range_band_prints_both_ends_in_the_directions_words():
    out = _node("""function band(r, o) { return String(EK.rangeBand(r, Object.assign({direction: "lower", says: "tour length"}, o))); }
      process.stdout.write(JSON.stringify({use: band([3.1, 0.9, 5.3, "90 % range", 1]), keep: band([1.2, -0.6, 3.0, "90 % range", 1]),
        higher: band([1.2, -0.6, 3.0, "90 % range", 1], {direction: "higher"}), old: band([1.234, 0.456, 2.001, "95 % range", 2]), one: band([1.2, null, null]),
        none: String(EK.rangeBand(null, {}))}));""")
    said = {k: re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", v)) for k, v in out.items()}
    assert "0.9 % lower" in said["use"] and "5.3 % lower" in said["use"] and "3.1 % lower" in said["use"] and "is-losing" not in out["use"]
    assert "lower tour length →" in said["use"] and "better" not in said["use"]
    assert "0.6 % higher" in said["keep"] and "is-losing" in out["keep"] and "0.6 % lower" in said["higher"] and "3.0 % higher" in said["higher"]
    assert "0.46 % lower" in said["old"] and "2.00 % lower" in said["old"] and "95 % range from" in out["old"]
    assert "rb-range" not in out["one"] and "1.2 % lower" in said["one"] and out["none"] == ""
    assert "today" in said["use"]


def test_the_spoken_line_of_the_strip_is_outside_what_a_poll_redraws():
    """A live region that is replaced is not spoken: it stays, and its words change when the state or the headline does."""
    out = _node(_page_function(STUDY_PAGE, "drawSaid"), """
      var sets = 0, text = "Searching", el = {get textContent() { return text; }, set textContent(v) { sets += 1; text = v; }};
      document.getElementById = function (id) { return id === "strip-said" ? el : null; };
      S.st = {status: {}}; S.said = function () { return "Searching"; };
      drawSaid();
      S.said = function () { return "Final check. No answer yet"; };
      drawSaid(); drawSaid();
      process.stdout.write(JSON.stringify([sets, text]));""")
    assert out == [1, "Final check. No answer yet"]
    assert "aria-live" not in STUDY_PAGE, "no part that is redrawn is a live region"


def test_the_spoken_lines_are_outside_what_is_redrawn_when_a_run_ends():
    """They are mounted once, beside the page: the strip's changes its words, the table's says a sort."""
    draw = _page_function(STUDY_PAGE, "draw")
    mounted = draw[draw.index("EK.mount(main"):draw.index("S.st.mounted = true")]
    assert 'id="strip-said" role="status"' in mounted and 'id="table-said" role="status"' in mounted and "strip-slot" not in mounted
    assert "drawSaid()" in _page_function(STUDY_PAGE, "drawStrip") and "drawStrip()" in _page_function(STUDY_PAGE, "update")
    assert 'getElementById("table-said")' in _page_function(STUDY_PAGE, "sayTable")


def test_stop_is_not_asked_twice():
    """The button of a run that is stopping is `aria-disabled` (it keeps the focus), looks disabled, and asks nothing."""
    out = _node(_page_function(STUDY_PAGE, "acts"), """
      function runsDrawer() {} function branchesDrawer() {}
      var asked = 0;
      EK.confirm = function () { asked += 1; return Promise.resolve(false); };
      S.st = {status: {phase: "search", stopping: true}};
      acts({}).stop();
      S.st.status.stopping = false;
      acts({}).stop();
      process.stdout.write(JSON.stringify(asked));""")
    assert out == 1
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert '.btn:disabled, .btn[aria-disabled="true"], .btn[aria-disabled="true"]:hover {' in css


def test_an_open_note_stays_open_when_a_poll_redraws():
    acts = STUDY_PAGE[STUDY_PAGE.index("note: function (el)"):][:300]
    assert "S.st.openNotes[" in acts and "drawStrip()" in acts
    assert "openNotes: {}" in _page_function(STUDY_PAGE, "render")


def test_the_live_strip_fits_every_width():
    """Two by two below 1100 px, one column of words and buttons that wrap, and errors, names and figures that break."""
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert "overflow-wrap: anywhere" in _css(".strip-error") and "pre-wrap" in _css(".strip-error")
    assert "overflow-wrap: anywhere" in _css(".read-value") and "min-width: 0" in _css(".read")
    assert "@media (max-width: 759.98px)" in css and "grid-template-columns: repeat(2, minmax(0, 1fr))" in css[css.index(".reads"):]


def _css(selector: str) -> str:
    """The declarations of `selector`'s first rule in app.css."""
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    found = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert found, selector
    return found[1]


# ---------------------------------------------------------------------------
# v2 stage 3b: when nothing has moved
# ---------------------------------------------------------------------------

def test_the_page_holds_no_threshold():
    """Quiet, silent and gone are `life.note`'s alone: no script compares the figures they are made of."""
    for path in sorted((STATIC / "js").rglob("*.js")):
        source = path.read_text(encoding="utf-8")
        for key in ("quiet_s", "silent_s", "over_limit_s", "typical_run_s"):
            for line in source.splitlines():
                code = re.sub(r"=>|</?[a-z]+|/>", " ", line)
                assert not re.search(rf"{key}\b[^,;:?]*[<>]|[<>]=?[^,;:?<>]*\b{key}\b", code), (path.name, line.strip())
    assert 'life.note' in STUDY_PAGE


def test_a_clock_of_seconds():
    out = _node("""process.stdout.write(JSON.stringify([0, 9.4, 59.7, 290, 300, 938.28, 4080, null, "x"].map(function (s) { return EK.clock(s); })));""")
    assert out == ["0:00", "0:09", "1:00", "4:50", "5:00", "15:38", "1:08:00", "", ""]


def test_the_meter_marks_the_usual_length():
    out = _node("""process.stdout.write(JSON.stringify([String(EK.meter(290, 300, {accent: true, mark: 180})), String(EK.meter(290, 300)), String(EK.meter(1, null, {mark: 3}))]));""")
    assert 'left:60.00%' in out[0] and "<b" not in out[1] and out[2] == ""


def _still(note: str, segments: str, **o) -> str:
    """The timeline of a run that is silent or gone."""
    options = {"now_s": 640, "last_s": 620, "note": note, "steps": [{"s": 100, "pct": 0}, {"s": 150, "pct": 2}], "started": "Mon 20:00",
               "words": {"now": "now · 14 min silent", "last": "last report 02:56", "cut": "stopped Tue 02:56", "best": ""}, "width": 1168, "phone": False, **o}
    return _node(f"process.stdout.write(JSON.stringify(String(EK.liveTimeline(Object.assign({json.dumps(options)}, {{segments: {segments}}})))));")


def _cut(rounds: int, done: int) -> str:
    """The segments of a run whose process died in the round after the last one done."""
    segments = json.loads(_timeline(rounds, done))
    for s in segments:
        if s["state"] == "running":
            s.update(state="cut", end_s=s["start_s"] + 40, runs_planned=None)
    return json.dumps(segments)


@pytest.mark.parametrize("width", [1168, 326])
@pytest.mark.parametrize("rounds,done", [(0, -1), (1, 0), (14, 5), (60, 3), (60, 58)])
@pytest.mark.parametrize("note", ["silent", "gone"])
def test_the_timelines_of_a_still_run_draw(note, rounds, done, width):
    """Any length and place: every label on the axis, none on another, and nothing that is not a number."""
    last = (done + 1.4) * 100
    segments = _timeline(rounds, done) if note == "silent" else _cut(rounds, done)
    out = _still(note, segments, now_s=last + (30 if note == "silent" else 0), last_s=last, width=width, phone=width < 760)
    for wrong in ("NaN", "undefined", "null", "Infinity"):
        assert wrong not in out, wrong
    labels = [x for x in _labels(out, width) if x[2] != "final check"]
    assert labels and all(left >= -0.1 and right <= width + 0.1 for left, right, _ in labels), labels
    for a, b in zip(labels, labels[1:]):
        assert a[1] <= b[0] + 0.01, (a, b)
    assert any(x[2].startswith("now · " if note == "silent" else "stopped ") for x in labels), labels
    assert out.count('class="tl-seg') == rounds + 2


def test_a_silent_timeline_says_what_is_known():
    out = _still("silent", _timeline(14, 5))
    empty = _still("silent", json.dumps([{"round": 0, "start_s": 0, "end_s": 600, "state": "done"}, {"round": 1, "start_s": 620, "end_s": 620, "state": "running"}]))
    assert "NaN" not in empty and "tl-gap" in empty, "a round that has only begun"
    aria = re.search(r'aria-label="([^"]*)"', out)[1]
    assert aria == ("Timeline: the starting point and rounds 1 to 5 done, round 6 running, rounds 7 to 14 and the final check to come; "
                    "last report 02:56, now · 14 min silent; end not known.")
    assert "tl-last" in out and "tl-now" in out and "is-silent" in out and ">8<" not in out, "what is greyed has no numbers"


def test_a_gone_timeline_has_a_cut_and_nothing_after_it():
    out = _still("gone", _cut(14, 5), now_s=640, last_s=640)
    aria = re.search(r'aria-label="([^"]*)"', out)[1]
    assert aria == "Timeline: the starting point and rounds 1 to 5 done, round 6 cut off; stopped Tue 02:56; nothing after it."
    assert out.count('class="tl-cut"') == 1 and "tl-now" not in out and "tl-gap" not in out and "end not known" not in out
    assert 'H' in re.search(r'<path d="([^"]*)"', out)[1]
    without = _still("gone", json.dumps([s for s in json.loads(_timeline(3, 1)) if s["state"] == "done"]), now_s=200, last_s=200)
    assert out.count('class="tl-cut"') == without.count('class="tl-cut"') == 1, "between two rounds: where it was last heard of"


STOP_AND_CONTINUE = """
  var says = [], posts = [], asked = [], drawn = 0, clock = 0, answers = [], yes = true;
  function runQ() { return "?run=r1"; } function drawStrip() { strips.push(S.st.carrying); }
  var strips = [];
  Date.now = function () { return clock; };
  setTimeout = function (f, ms) { clock += ms; Promise.resolve().then(f); };
  EK.toast = function (kind, text) { says.push(kind + ": " + text); };
  EK.fail = function (err) { says.push("failed: " + err.message); };
  EK.confirm = function (title, sentence, button) { asked.push([title, sentence, button]); return Promise.resolve(yes); };
  EK.post = function (path, body) { posts.push([path.replace("/api/studies/t", ""), body || null]); return refuse && path.indexOf("/" + refuse) > 0 ? Promise.reject(new Error("no")) : Promise.resolve({}); };
  EK.get = function () { var a = answers.length > 1 ? answers.shift() : answers[0]; return a ? Promise.resolve(a) : Promise.reject(new Error("offline")); };
  EK.rerender = function () { drawn += 1; };
  var current = true, refuse = "";
  EK.isCurrent = function () { return current; };
  function go(phase, list, o) {
    says = []; posts = []; strips = []; asked = []; drawn = 0; clock = 0; answers = list; yes = !(o || {}).no; current = !(o || {}).left; refuse = (o || {}).refuse || "";
    S.st = {slug: "t", run: "r1", gen: 1, status: {phase: phase, stopping: !!(o || {}).stopping}};
    stopAndContinue();
    return new Promise(function (done) { var n = 0; (function wait() { n += 1; if (n > 400) done({says: says, posts: posts, asked: asked, drawn: drawn, clock: clock, strips: strips}); else Promise.resolve().then(wait); })(); });
  }
"""


def _stopped_and_continued(**cases):
    """What each `case` (the arguments of `go`) said and asked for."""
    chain = "".join(f".then(function () {{ return go({args}); }}).then(function (r) {{ out[{json.dumps(name)}] = r; }})" for name, args in cases.items())
    return _node(_page_function(STUDY_PAGE, "goes"), _page_function(STUDY_PAGE, "whenStopped"), _page_function(STUDY_PAGE, "stopAndContinue"), _page_function(STUDY_PAGE, "whenFree"), "var held = null;", STOP_AND_CONTINUE,
                 f"var out = {{}}; Promise.resolve(){chain}.then(function () {{ process.stdout.write(JSON.stringify(out)); }});")


def test_stop_and_continue_asks_to_continue_only_after_it_stopped():
    live, stopped = '{phase: "search"}', '{phase: "stopped", can_resume: true, can_check: true}'
    got = _stopped_and_continued(
        search=f'"search", [{live}, {live}, {stopped}]', check=f'"check", [{{phase: "check"}}, {stopped}]',
        never=f'"search", [{live}]', offline='"search", [null]', no=f'"search", [{stopped}], {{no: true}}',
        done=f'"search", [{live}, {{phase: "done"}}]', stopping=f'"search", [{stopped}], {{stopping: true}}',
        left=f'"search", [{live}, {stopped}], {{left: true}}',
        error=f'"search", [{live}, {{phase: "failed", can_resume: true, life: {{note: "ok"}}}}]', old='"search", [{phase: "failed", can_resume: true}]',
        gone=f'"search", [{live}, {{phase: "failed", can_resume: true, life: {{note: "gone"}}}}]',
        neither='"search", [{phase: "stopped", can_resume: false, can_check: false}]', went_off=f'"search", [{live}, {live}, null]',
        into_check='"search", [{phase: "stopped", can_resume: true, can_check: true, final: {stopped: true}}]',
        unchecked='"check", [{phase: "stopped", can_resume: true, can_check: false}]', last_round='"search", [{phase: "stopped", can_resume: false, can_check: true}]',
        refused=f'"search", [{stopped}], {{refuse: "stop"}}', refused_start=f'"search", [{stopped}], {{refuse: "start"}}')
    stop, resume, check = ["/stop?run=r1", None], ["/start", {"resume": "r1"}], ["/final-check?run=r1", None]
    assert got["search"]["posts"] == [stop, resume] and got["search"]["drawn"] == 1
    assert got["search"]["says"] == ["done: Stopping…", "done: Stopped. Continuing where it stopped…", "done: Carrying on"]
    assert got["check"]["posts"] == [stop, check] and got["check"]["says"][-1] == "done: The final check started"
    assert got["never"]["posts"] == [stop] and got["never"]["drawn"] == 0 and 60000 <= got["never"]["clock"] <= 65000
    assert got["never"]["says"] == ["done: Stopping…", "error: It has not stopped after 60 s. When it has, continue it here."]
    for key in ("offline", "went_off"):
        assert got[key]["posts"] == [stop] and got[key]["says"][-1] == "error: Its state could not be read. When it has stopped, continue it here.", key
    for key in ("error", "old"):
        assert got[key]["posts"] == [stop] and got[key]["says"] == ["done: Stopping…", "error: It ended with an error, so it was not continued."], key
    assert got["gone"]["posts"] == [stop, resume], "a process that died has said nothing that would be lost"
    assert got["neither"]["posts"] == [stop] and got["neither"]["says"] == ["done: Stopping…", "error: It stopped, and cannot go on from there: start it again."]
    assert got["into_check"]["posts"] == [stop, check], "it was stopped in its check, whatever it did when it was asked"
    assert got["unchecked"]["posts"] == [stop, resume]
    assert got["search"]["strips"] == [True, False] == got["neither"]["strips"] and got["no"]["strips"] == [], "drawn as it begins and as it ends"
    assert got["no"]["posts"] == [] and got["no"]["says"] == []
    assert got["done"]["posts"] == [stop] and got["done"]["says"] == ["done: Stopping…"], "it finished instead: there is nothing to continue"
    assert got["stopping"]["asked"] == [] and got["stopping"]["posts"] == []
    assert got["left"]["posts"] == [stop, resume] and got["left"]["drawn"] == 0, "another page is on screen: it still goes on, and is not redrawn"
    assert got["last_round"]["posts"] == [stop, check], "the search had ended: its check is what there is to go on with"
    assert got["refused"]["posts"] == [stop] and got["refused"]["says"] == ["failed: no"]
    assert got["refused_start"]["posts"] == [stop, resume] and got["refused_start"]["says"][-1] == "failed: no"
    title, sentence, button = got["search"]["asked"][0]
    assert title == "Stop the study?" and "goes on by itself" in sentence and button == "Stop" and got["check"]["asked"][0][0] == "Stop the final check?"


def test_keep_waiting_folds_until_the_state_changes():
    """`waiting` is the note it was pressed in; a status with another note ends it."""
    out = _node(_page_function(STUDY_PAGE, "acts"), _page_function(STUDY_PAGE, "load"), """
      function runsDrawer() {} function branchesDrawer() {} function runQ() { return ""; } function wantsResults() { return false; } function goes() { return true; }
      S.reconcileTable = function () {}; function readRows() { return Promise.resolve({doc: null}); } function landRows() {} function groupOf() { return ""; }
      var drawn = 0, note = "silent"; function drawStrip() { drawn += 1; }
      EK.get = function (p) { return Promise.resolve(/status/.test(p) ? {run: "r1", phase: "search", life: {note: note}} : null); };
      S.st = {slug: "t", run: "r1", status: {phase: "search", life: {note: "silent"}}, waiting: null};
      var a = acts({}), seen = [];
      a.waiting(); seen.push(S.st.waiting); a.waiting(); seen.push(S.st.waiting); a.waiting();
      load().then(function () { seen.push(S.st.waiting); note = "ok"; return load(); }).then(function () { seen.push(S.st.waiting); note = "silent"; return load(); })
        .then(function () { seen.push(S.st.waiting); process.stdout.write(JSON.stringify([seen, drawn])); });""")
    assert out == [["silent", None, "silent", None, None], 3]


def test_keep_waiting_and_show_keep_the_focus():
    """The two buttons are one act, so the focus goes from the one to the other when the strip is redrawn (`placeOf`)."""
    strip = (STATIC / "js" / "pages" / "study-strip.js").read_text(encoding="utf-8")
    assert strip.count('act: "waiting"') == 2 and '"Keep waiting"' in strip and '"Show"' in strip


def _contrast(a: str, b: str) -> float:
    def light(colour: str) -> float:
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_the_tints_of_a_still_strip_are_readable_in_both_themes():
    """Every ink the tinted strips use on their tint passes WCAG AA for text."""
    tokens = (STATIC / "css" / "tokens.css").read_text(encoding="utf-8")
    themes = [tokens[tokens.index(":root {"):tokens.index("/* colour: dark */")], tokens[tokens.index(':root[data-theme="dark"]'):tokens.index("@media (prefers-color-scheme")]]
    assert "var(--warning-tint)" in _css(".study-strip.is-silent") and "var(--critical-tint)" in _css(".study-strip.is-gone")
    assert "var(--warning)" in _css(".compact-words .tone-warning") and "var(--critical)" in _css(".compact-words .tone-critical")
    for theme in themes:
        colour = dict(re.findall(r"--([a-z0-9-]+): (#[0-9A-F]{6})", theme))
        for ground, inks in (("warning-tint", ("ink-1", "ink-2", "warning")), ("critical-tint", ("ink-1", "ink-2", "critical", "accent-ink"))):
            for ink in inks:
                assert _contrast(colour[ink], colour[ground]) >= 4.5, (ink, ground, _contrast(colour[ink], colour[ground]))


# ---------------------------------------------------------------------------
# v2 stage 3b: the strip with an answer
# ---------------------------------------------------------------------------

def test_why_keep_draws_two_rows_on_one_axis():
    """The search's figure as a bar from today, the held-back cases' as a dot with its range, on the same axis."""
    out = _node("""function why(learned, range, direction) { return String(EK.whyKeep({learned: learned, range: range, direction: direction || "lower", note: EK.raw("<i>i</i>")})); }
      process.stdout.write(JSON.stringify({keep: why(3.8, [1.2, -0.6, 3.0, "90 % range", 1]), loss: why(3.8, [-0.4, -2.0, 1.2, "90 % range", 1]),
        higher: why(3.8, [-0.4, -2.0, 1.2, "90 % range", 1], "higher"), dot: why(3.8, [1.2, null, null]), none: why(null, [1.2, null, null]) + why(3.8, null)}));""")
    said = {k: re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", v)).strip() for k, v in out.items()}
    assert said["keep"] == "Why keep, when the search showed 3.8 %? i Cases it learned from 3.8 % Held-back cases 1.2 %"
    assert said["loss"].endswith("Held-back cases 0.4 % higher") and said["higher"].endswith("Held-back cases 0.4 % lower")
    assert 'aria-label="Cases it learned from: 3.8 % lower. Held-back cases: 1.2 % lower, 90 % range from 0.6 % higher to 3.0 % lower."' in out["keep"]
    today = re.findall(r'class="wk-today" style="left:([\d.]+)%"', out["keep"])
    assert len(today) == 2 and today[0] == today[1], "one axis"
    bar, dot = (float(re.search(p, out["keep"])[1]) for p in (r'wk-bar" style="left:[\d.]+%;width:([\d.]+)%', r'wk-dot" style="left:([\d.]+)%'))
    assert float(today[0]) + bar > dot > float(today[0])
    assert "wk-range" in out["keep"] and "wk-range" not in out["dot"] and "range" not in re.search(r'aria-label="([^"]*)"', out["dot"])[1]
    assert out["none"] == "", "nothing without both figures"


def test_a_button_can_be_a_link():
    out = _node("""process.stdout.write(JSON.stringify([String(EK.button("Open <it>", {href: "/x?a=1&b=2", target: "_blank", kind: "secondary", onAccent: true})),
      String(EK.button("Go", {act: "go"}))]));""")
    assert out[0] == '<a href="/x?a=1&amp;b=2" target="_blank" rel="noopener" class="btn btn-secondary on-accent"><span>Open &lt;it&gt;</span></a>'
    assert out[1].startswith("<button") and "href" not in out[1]


def test_the_band_on_the_accent_uses_the_accents_own_ink():
    """The critical ink does not read on the accent: there a losing stretch is hollow, and its figure says the direction."""
    out = _node("""process.stdout.write(JSON.stringify(String(EK.rangeBand([3, -0.4, 5.7, "95 % range", 2], {direction: "lower", onAccent: true}))));""")
    assert 'class="range-band on-accent"' in out and "0.40 % higher" in out
    tokens = (STATIC / "css" / "tokens.css").read_text(encoding="utf-8")
    for selector in (".on-accent .rb-label, .on-accent .rb-label .is-losing, .on-accent .rb-sides", ".study-strip.is-accent"):
        assert "color: var(--on-accent)" in _css(selector), selector
    assert "var(--critical)" not in _css(".range-band.on-accent .rb-range.is-losing")
    # The primary button: the pair at rest, and the same under the pointer (dark's ink is light, and read 2.06:1 there).
    rest, over = _css(".btn.on-accent.btn-primary"), _css(".btn.on-accent.btn-primary:hover")
    assert "background: var(--on-accent); color: var(--accent);" in rest and "background: var(--on-accent);" in over and "color" not in over.replace("background-color", "")
    for theme in (tokens[tokens.index(":root {"):tokens.index("/* colour: dark */")], tokens[tokens.index(':root[data-theme="dark"]'):tokens.index("@media (prefers-color-scheme")]):
        colour = dict(re.findall(r"--([a-z0-9-]+): (#[0-9A-F]{6})", theme))
        assert _contrast(colour["on-accent"], colour["accent"]) >= 4.5
        for ground in ("surface-panel", "surface-raised"):
            assert _contrast(colour["critical"], colour[ground]) >= 4.5 and _contrast(colour["ink-2"], colour[ground]) >= 4.5


def test_the_strip_with_an_answer_reads_the_final_check_through_one_place():
    """Results that have not arrived answer nothing (`finalOf`): no part of the strip reads `results.final` itself, and the
    round arithmetic of the old strip is gone."""
    strip = (STATIC / "js" / "pages" / "study-strip.js").read_text(encoding="utf-8")
    assert "results.final" not in strip and ".final ||" not in strip and "status-strip" not in strip and "intervalStrip" not in strip
    assert "done || 0) + 1" not in strip and "roundWord" not in strip
    recheck = STUDY_PAGE[STUDY_PAGE.index("recheck: function ()"):][:300]
    assert "finalOf().recheck" in recheck
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert ".status-strip" not in css, "nothing uses it"


def test_results_that_have_not_arrived_offer_no_report_and_say_nothing_of_the_run_before():
    """The results on the page are the search's: no report, no line against the defaults, no branch's line, no rule."""
    out = _study("""
      study({status: {phase: "done", ran: {line: "All 4 rounds"}}, results: {final: {decision: "use", line: "Old."}, downloads: [{name: "report"}, {name: "settings_json"}],
        against_defaults: {line: "Against the defaults"}, why_not_search: "Why"}});
      S.st.owed = true;
      process.stdout.write(JSON.stringify(String(S.statusStrip())));""")
    for said in ("Open the report", "Against the defaults", "Old.", "The rule", "Why keep"):
        assert said not in out, said
    assert "No answer yet" in out and "All 4 rounds" in out


def test_the_answers_strip_fits_every_width():
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert "minmax(0, 1.45fr) minmax(0, 1fr)" in _css(".study-strip.is-answer")
    assert "overflow-wrap: anywhere" in _css(".strip-verdict") and "min-width: 0" in _css(".study-strip > *")
    narrow = css[css.index("@media (max-width: 1099.98px) {"):]
    assert ".study-strip.is-answer { grid-template-columns: minmax(0, 1fr)" in narrow[:narrow.index("\n}\n")]


# ---------------------------------------------------------------------------
# Overview: the chart and the cards (in every state: `test_study_page.py`)
# ---------------------------------------------------------------------------

def _chart(options: str = "{}", more: str = "{}") -> dict:
    """`{svg, at, ids, legend}` of `EK.bestChart` on a made-up run of two rounds and a check, 1000 s: full looks 2 (+1 %),
    3 (+3 %), 5 (-40 %), quick look 4 (+6 %), 6 left out (+2 %), 7 that did not finish. `options` are the chart's, `more` the digest's."""
    return _study("""
      function combo(n, s, pct, o) { return Object.assign({id: "c" + n, n: n, round: n < 4 ? 1 : 2, end_s: s, end_h: 100 - n, pct: 99, change_pct: pct, full: true, cases: {}}, o); }
      var d = Object.assign({base: "c1", cases: ["a", "b"], quick_cases: 1, full_stage: "full", now_h: 50, end_h: 100, done: false,
        rounds: [{round: 0, start_s: 0, start_h: 0}, {round: 1, start_s: 100, start_h: 1}, {round: 2, start_s: 400, start_h: 2}], restarts: [7], restarts_s: [450],
        best: [{h: 90, pct: 77, id: "c9"}], best_line: [{s: 100, round: 0, change_pct: 0}, {s: 400, round: 1, change_pct: 1}, {s: 700, round: 2, change_pct: 3}],
        running: [{id: "c8", done: 1, need: 2}],
        combinations: [combo(1, 90, 0, {base: true}), combo(2, 300, 1), combo(3, 600, 3, {parent: "c2"}), combo(4, 500, 6, {full: false}), combo(5, 550, -40),
          combo(6, 620, 2, {excluded: "Broke a rule"}), combo(7, 640, null, {failed: true})]}, """ + more + """);
      var seg = [{round: 0, start_s: 0, end_s: 100, state: "done"}, {round: 1, start_s: 100, end_s: 400, state: "done"}, {round: 2, start_s: 400, end_s: 800, state: "done"},
        {check: true, start_s: 800, end_s: 1000, state: "done"}];
      var o = Object.assign({W: 800, H: 300, segments: seg, now_s: 1000, steps: [{s: 100, pct: 0}, {s: 400, pct: 1}, {s: 700, pct: 3}], direction: "lower", says: "tour length"}, """ + options + """);
      var c = EK.bestChart(d, o), at = {};
      c.points.forEach(function (p) { at[p.id] = [p.x, p.y]; });
      process.stdout.write(JSON.stringify({svg: c.svg, at: at, ids: c.points.map(function (p) { return p.id; }), legend: String(EK.chartLegend(d, o))}));""")


def test_the_charts_best_line_is_best_line_not_the_digests_best():
    """The orange line is `best.steps` (the digest's `best_line` on the timeline's seconds), in the dots' own figure: it
    goes through the dots that set it. The digest's `best` (the mean of each case's change) is read nowhere."""
    got = _chart()
    line = re.search(r'class="bc-best" d="([^"]+)"', got["svg"])[1]
    ys = [float(y) for y in re.findall(r"[MV](?:[\d.]+,)?([\d.]+)", line)]
    assert len(ys) == 3 and abs(ys[1] - got["at"]["c2"][1]) < 0.11 and abs(ys[2] - got["at"]["c3"][1]) < 0.11
    assert _chart(more="{best: []}")["svg"] == got["svg"]
    plots = (STATIC / "js" / "plots.js").read_text(encoding="utf-8")
    chart = plots[plots.index("EK.bestChart = function"):plots.index("EK.chartLegend = function")]
    assert "d.best)" not in chart and "d.best." not in chart and "c.pct" not in chart and "EK.changeOf(" in chart
    assert "bc-best" not in _chart("{steps: []}", "{best_line: []}")["svg"]
    assert re.search(r'class="bc-best" d="([^"]+)"', _chart("{steps: null}")["svg"])[1] == line, "without `best.steps` the digest's `best_line`"


def test_the_chart_is_drawn_to_the_timelines_seconds():
    """Ruling 7: dots, rounds, restarts, now and the check on one axis of active seconds, never on wall hours."""
    got = _chart()
    at = got["at"]
    scale = (at["c3"][0] - at["c2"][0]) / 300
    assert at["c4"][0] - at["c2"][0] == pytest.approx(200 * scale, abs=0.2), "no end_h in it"
    x = [float(v) for v in re.findall(r'class="bc-round[^"]*" x="([\d.]+)"', got["svg"])]
    assert x and x[0] == pytest.approx(at["c2"][0] - 200 * scale, abs=0.2), "round 1 begins at 100 s"
    check = float(re.search(r'class="bc-check" x="([\d.]+)"', _chart("{check: {mean: 2, range: null, words: 'check'}}")["svg"])[1])
    assert check == pytest.approx(at["c2"][0] + 500 * scale, abs=0.2)
    restart = float(re.search(r'class="bc-restart" x1="([\d.]+)"', got["svg"])[1])
    assert restart == pytest.approx(at["c2"][0] + 150 * scale, abs=0.2)
    live = _chart("{live: true, now_s: 640, eta: {at_s: 1000, from_s: 900, to_s: 1100, spread_s: 100, words: 'Tue 13:50'}}")
    now = float(re.search(r'class="bc-now" x1="([\d.]+)"', live["svg"])[1])
    assert now == pytest.approx(live["at"]["c3"][0] + 40 * (live["at"]["c3"][0] - live["at"]["c2"][0]) / 300, abs=0.2)
    assert "bc-end" in live["svg"] and "ends Tue 13:50 ± 2 min" in live["svg"] and "bc-hatch" in live["svg"]


def test_a_hollow_dot_above_the_line_is_explained():
    """A quick look higher than the line stays where it is, hollow; the question under the chart says why in its note."""
    got = _chart()
    assert got["at"]["c4"][1] < got["at"]["c3"][1]
    assert 'class="bc-quick" cx="%s" cy="%s"' % tuple(re.sub(r"\.0$", "", f"{v:.1f}") for v in got["at"]["c4"]) in got["svg"]
    assert "Quick look, 1 case<" in got["legend"] and "Full look, 2 cases<" in got["legend"]
    out = _study("""
      function page(full) {
        study({tries: {available: true, base: "s", cases: ["a"], quick_cases: 1, combinations: [{id: "s", base: true, n: 1, end_s: 1, change_pct: 0, full: true, cases: {}},
          {id: "c2", n: 2, round: 1, end_s: 5, change_pct: 2, full: full, cases: {}}], rounds: [], running: []}});
        S.st.openNotes = {"higher-dot": true};
        return String(S.overview());
      }
      process.stdout.write(JSON.stringify({quick: page(false), full: page(true)}));""")
    said = re.sub(r"<[^>]*>", "", out["quick"])
    assert "Why is a higher dot not the best?" in said
    assert "Hollow dots are quick looks on a few cases. Only a full look, on every study case, can become the best so far." in said
    assert "Why is a higher dot" not in out["full"], "no hollow dot, no question"


def test_the_axis_names_the_direction_and_says_not_checked():
    """Persona round 3, E5: never "better" over points no final check had seen: the line over the chart says the goal's
    direction, on which cases, and, until the final check has decided, that nothing is checked."""
    out = _study("""
      var t = {available: true, base: "s", cases: ["a"], quick_cases: 1, combinations: [{id: "s", base: true, n: 1, end_s: 1, change_pct: 0, full: true, cases: {}}], rounds: [], running: []};
      function head(o) { study(Object.assign({tries: t}, o)); return /class="card-sub">([^<]*)</.exec(String(S.overview()).split('data-slot="chart"')[1])[1]; }
      var done = {phase: "done", timeline: [], best: {}}, decided = {best_id: "s", final: {state: "confirmed", decision: "use", mean: 3, range90: [1, 5]}};
      process.stdout.write(JSON.stringify({live: head({}), up: head({status: {goal: {kpi: "s", says: "share on time", direction: "higher"}}}),
        stopped: head({status: {phase: "stopped"}}), done: head({status: done, results: decided})}));""")
    assert out["live"] == "% lower tour length than today · cases it learned from · not checked"
    assert out["up"] == "% higher share on time than today · cases it learned from · not checked"
    assert out["stopped"].endswith("not checked") and out["done"] == "% lower tour length than today · cases it learned from"
    svg = _chart("{live: true}")["svg"]
    assert "better" not in svg.lower() and "against the starting point" in svg and "not checked" in svg


def test_the_chart_marks_what_was_left_out_and_what_is_far_below():
    got = _chart()
    assert got["ids"] == ["c2", "c3", "c4", "c5", "c6", "c7"], "every one can be pointed at; the starting point has no dot"
    assert got["svg"].count('class="bc-cross"') == 2 and got["svg"].count('class="bc-far"') == 1
    assert got["at"]["c5"][1] > got["at"]["c6"][1] and got["at"]["c7"][1] > 250, "did not finish: at the foot"
    assert "did not finish, or left out" in got["legend"].lower()
    out = _chart(more="{combinations: [combo(2, 300, 1), combo(3, 600, 3), combo(6, 620, -70, {excluded: 'Broke a rule'}), combo(8, 630, 90, {excluded: 'Broke a rule'})]}")
    assert out["svg"].count('class="bc-cross"') == 2 and "bc-far" not in out["svg"], "left out is a cross, however far off"
    none = _chart(more="{combinations: [combo(2, 300, 1), combo(3, 600, 3)]}")
    assert out["at"]["c3"] == none["at"]["c3"], "and it does not stretch the axis"
    live = _chart("{live: true, now_s: 700}")
    assert "bc-tip" in live["svg"] and "bc-mark" not in live["svg"], "the line's end is no checked combination's mark"
    assert "bc-ring" in live["svg"] and "Running" in live["legend"] and "bc-ring" not in got["svg"], "rings only while it runs"
    family = _chart('{checked: {id: "c3", n: 3}, family: true}')
    assert "bc-family" in family["svg"] and "Its family" in family["legend"]
    assert "bc-family" not in _chart('{picks: ["c3"], checked: {id: "c3", n: 3}}')["svg"], "the family follows the checked one, and only where it is asked for"


def test_what_is_left_out_is_called_left_out():
    """The hover card says the chart's word (the drawer's state: `test_app_table.py`)."""
    out = _study("""
      study({tries: {available: true, cases: ["a"], quick_cases: 1, full_stage: "full", base: "s", combinations: [{id: "c1", n: 7, round: 2, full: true, pct: 1, excluded: "Broke a rule", cases: {}}]}});
      process.stdout.write(JSON.stringify(S.cardLines({id: "c1"})));""")
    assert out[:2] == ["Combination 7 · round 2 · left out", "Broke a rule"]
    assert "xcluded:" not in SOURCE and "· excluded" not in SOURCE


ROWS = r"""
  function c(n, o) { return Object.assign({id: "c" + n, n: n, round: 2, end_s: n, full: true, pct: 9, change_pct: 2, params: {a: n}, cases: {quick: {"a.json": 1}, full: {"a.json": 2, "b.json": 3}}}, o); }
  function row(n, state, o) { return Object.assign({id: "c" + n, n: n, round: 2, state: state, why: "", change_pct: 2, on: 2}, o); }
  var P = {name: "a", type: "int", low: 1, high: 9, default: 1};
  study({tries: {available: true, base: "s", cases: ["a.json", "b.json"], full_stage: "full", quick_cases: 1, rounds: [], running: [], parameters: [P],
    combinations: [{id: "s", base: true, n: 0, end_s: 0, full: true, change_pct: 0, cases: {}, params: {a: 1}}, c(2), c(3), c(4), c(5), c(6)]},
    combos: {measures: [], settings: [], counts: {}, start: {}, rows: [row(2, "full"), row(3, "quick", {on: 1}), row(4, "running", {change_pct: null, on: null}),
      row(5, "failed", {change_pct: null, on: null}), row(6, "out", {why: "Broke a rule: at most 8 km."})]}});
  function drawnOf(n) {
    var t = S.triesNow(), one = Object.assign({}, t, {combinations: t.combinations.filter(function (x) { return x.base || x.n === n; })});
    return [EK.bestChart(one, {W: 800, H: 300, segments: [], now_s: 9}).svg, EK.settingsPanel(one, P, {W: 300}).svg, EK.casesView(one, {W: 800}).svg].map(function (svg) {
      return (/class="bc-full"|opacity=".85"/.test(svg) ? "full" : "") + (/class="bc-quick"|<circle[^>]*stroke-width="1.3"/.test(svg) ? "hollow" : "") + (/bc-cross/.test(svg) ? "cross" : "");
    });
  }
"""


def test_the_plots_and_their_cards_say_the_state_of_the_row():
    """The tries say `full` of any result at the last stage; a row's `state` is the truth, and where there is no row the tries are."""
    out = _study(ROWS, """
      var seen = {}, cards = {};
      [2, 3, 4, 5, 6].forEach(function (n) { seen[n] = drawnOf(n); cards[n] = [S.cardLines({id: "c" + n}).slice(1), S.cardLines({id: "c" + n, cs: "b.json"}).slice(1)]; });
      var legend = String(EK.chartLegend(S.triesNow(), {W: 800})), cases = String(S.viewHtml("cases"));
      S.st.combos.rows[4].change_pct = null; var none = [drawnOf(6)[0], S.cardLines({id: "c6"})];
      S.st.combos = null; var bare = [drawnOf(4)[0], S.cardLines({id: "c4"})];
      process.stdout.write(JSON.stringify({seen: seen, cards: cards, legend: legend, cases: cases, none: none, bare: bare}));""")
    assert out["seen"] == {"2": ["full", "full", "full"], "3": ["hollow", "hollow", "hollow"], "4": ["", "", "hollow"], "5": ["cross", "", "hollow"], "6": ["cross", "cross", "cross"]}
    cards = out["cards"]
    assert cards["2"] == [["2.0 % lower (not checked)", "Full look, 2 cases"], ["b: 3.0 % lower (not checked)", "Full look, 2 cases"]]
    assert cards["3"] == [["2.0 % lower (not checked)", "Quick look, 1 case"], ["b: 3.0 % lower (not checked)", "Quick look, 1 case"]], "on as many as its row says"
    assert cards["4"] == [["Running", ""], ["Running", ""]], "no figure, as its row"
    assert cards["5"] == [["Did not finish", ""], ["b: 3.0 % lower (not checked)", "Did not finish"]]
    assert cards["6"] == [["Broke a rule: at most 8 km.", "2.0 % lower (not checked)"]] * 2, "the row's own sentence"
    assert all(word in out["legend"] for word in ("Full look", "Quick look", "left out"))
    assert "quick look, or still running" in out["cases"] and "left out" in out["cases"] and ">1 of 1<" in out["cases"], "a tally is of full looks"
    assert out["none"] == ["cross", ["Combination 6 · round 2 · left out", "Broke a rule: at most 8 km.", ""]]
    assert out["bare"] == ["full", ["Combination 4 · round 2", "2.0 % lower (not checked)", "Full look, 2 cases"]]
    assert "S.triesNow()" in _page_function(STUDY_PAGE, "chartCard") and "t = triesNow()" in _page_function(STUDY_PAGE, "viewBody")


def test_the_code_tab_marks_the_picked_rows():
    out = _study("""
      study({code: true, status: {phase: "done"}, tries: {available: true, base: "s", cases: ["a"], parameters: [], combinations: [{id: "s", base: true, n: 0},
        {id: "c2", n: 2, round: 1, full: true, cases: {}, diff_stat: {added: 1, removed: 0, files: ["a.py"]}}, {id: "c3", n: 3, round: 1, full: true, cases: {}, diff_stat: {added: 2, removed: 0, files: ["a.py"]}}]}});
      S.st.picks = ["c3"];
      process.stdout.write(JSON.stringify(String(S.viewHtml("code"))));""")
    rows = re.findall(r"<tr.*?</tr>", out, re.S)[1:]
    assert 'class="is-picked"' in rows[0] and "picked" in re.sub(r"<[^>]*>", "", rows[0]) and "is-picked" not in rows[1] and "picked" not in re.sub(r"<[^>]*>", "", rows[1])
    assert ".changed-table tr.is-picked" in (STATIC / "css" / "app.css").read_text(encoding="utf-8")


def test_a_settings_panel_says_the_goals_direction_and_not_checked():
    out = _study("""
      var t = {combinations: [], parameters: []}, p = {name: "a", type: "int", low: 1, high: 9, default: 1};
      function aria(direction) { return /aria-label="([^"]*)"/.exec(EK.settingsPanel(t, p, {W: 300, label: "Moves", direction: direction}).svg)[1]; }
      process.stdout.write(JSON.stringify([aria("lower"), aria("higher"), aria()]));""")
    assert out[0] == "Moves: each dot is a try, across the value it used, up by how much lower, not checked; dashed is today’s value"
    assert "up by how much higher, not checked" in out[1] and "better" not in " ".join(out)
    assert "direction: " in _page_function(STUDY_PAGE, "viewBody").split("EK.settingsPanel(")[1][:160]


def test_both_picks_are_ringed_and_the_checked_one_marked_in_every_plot():
    """Decision 9: the checked combination by its own mark (the accent on *use* alone), the picks by a ring, and a pick that is the checked one by both."""
    got = _chart('{picks: ["c2", "c3"]}')
    assert got["svg"].count('class="pick-ring"') == 2
    out = _study("""
      function c(n, v) { return {id: "c" + n, n: n, round: 1, full: true, change_pct: v, cases: {full: {"a.json": v, "b.json": v}}, params: {a: n}}; }
      var t = {available: true, base: "s", cases: ["a.json", "b.json"], full_stage: "full", quick_cases: 1, parameters: [], combinations: [{id: "s", base: true, n: 0, cases: {}, params: {a: 1}}, c(2, 1), c(3, 2), c(4, 3)]};
      var p = {name: "a", type: "int", low: 1, high: 9, default: 1};
      function both(o) { return [EK.settingsPanel(t, p, Object.assign({W: 300}, o)).svg, EK.casesView(t, Object.assign({W: 800}, o)).svg]; }
      process.stdout.write(JSON.stringify({two: both({picks: ["c2", "c3"]}), use: both({picks: [], checked: "c4", use: true}), keep: both({picks: ["c4"], checked: "c4"}), none: both({})}));""")
    for i, rings in ((0, 1), (1, 2)):
        assert out["two"][i].count('class="pick-ring"') == 2 * rings and "bc-mark" not in out["two"][i]
        assert out["use"][i].count("bc-mark is-use") == rings and "pick-ring" not in out["use"][i]
        assert out["keep"][i].count("bc-mark") == rings and "is-use" not in out["keep"][i] and out["keep"][i].count('class="pick-ring"') == rings
        assert "pick-" not in out["none"][i] and "bc-mark" not in out["none"][i]
    assert out["two"][1].count('class="pick-line') == 2 and "is-second" in out["two"][1], "the two are told apart"
    views = _page_function(STUDY_PAGE, "viewBody")
    assert views.count("picks: marks.picks, checked: marks.checked, use: marks.use") == 2


def test_a_click_on_a_dot_pins_its_card_with_the_mouse_too():
    """Decision 9: *Select it* / *Deselect* (once *Pick it* / *Unpick*) and *Details* on the card, which stays while the pointer passes over other dots; a click elsewhere lets it go."""
    draw = _page_function(STUDY_PAGE, "drawPlots")
    assert "show(i, true)" in draw and '"Select it"' in draw and '"Deselect"' in draw and 'act: "details"' in draw and "Follow" not in draw
    assert draw.count("!pinned()") == 3, "the pointer that moves and the one that leaves, over any plot, and the focus that goes to nothing (a press on the card's text)"
    assert "S.st.hover.pinned" in _page_function(STUDY_PAGE, "watchPresses")
    out = _study("""
      study({status: {phase: "done"}, tries: {available: true, cases: ["a"], quick_cases: 1, full_stage: "full", base: "s", combinations: [{id: "c1", n: 7, round: 2, full: true, change_pct: 3.8, cases: {}}, {id: "c2", n: 8, round: 2, full: true, change_pct: 1, cases: {}}]},
        combos: {rows: [{id: "c1", n: 7, round: 2, state: "full", change_pct: 3.8, checked: "keep"}, {id: "c2", n: 8, round: 2, state: "full", change_pct: 1, checked: null}], measures: [], settings: [], counts: {}}});
      var checked = S.cardLines({id: "c1"}), other = S.cardLines({id: "c2"});
      S.st.owed = true;
      process.stdout.write(JSON.stringify([checked, other, S.cardLines({id: "c1"})]));""")
    assert out[0][:2] == ["Combination 7 · round 2 · final check: keep", "3.8 % lower on the cases it learned from"]
    assert out[1][:2] == ["Combination 8 · round 2", "1.0 % lower (not checked)"], "no other carries a judgement"
    assert out[2][0] == "Combination 7 · round 2", "nothing before the answer is read"


def test_the_chart_of_a_silent_run_ends_at_its_last_report():
    """As the strip: the best line and the running round end there, nothing runs on, and no round has a number after it."""
    seg = ("segments: [{round: 1, start_s: 100, end_s: 400, state: 'done'}, {round: 2, start_s: 400, end_s: 800, state: 'running'}, "
           "{round: 3, start_s: 800, end_s: 1000, state: 'planned'}, {check: true, start_s: 1000, end_s: 1200, state: 'planned'}], "
           "steps: [{s: 100, pct: 0}, {s: 400, pct: 1}]")
    plain, silent = (_chart("{live: true, now_s: 700, %s%s}" % (seg, more)) for more in ("", ", last_s: 500"))
    x = {s: silent["at"]["c2"][0] + (s - 300) * (silent["at"]["c3"][0] - silent["at"]["c2"][0]) / 300 for s in (400, 500, 700)}

    def best(got):
        return float(re.findall(r"H([\d.]+)", re.search(r'class="bc-best" d="([^"]+)"', got["svg"])[1])[-1])

    def bands(got):
        return [(float(a), float(a) + float(w)) for a, w in re.findall(r'class="bc-round[^"]*" x="([\d.]+)" y="[\d.]+" width="([\d.]+)"', got["svg"])]

    def numbers(got):
        return re.findall(r'class="bc-number"[^>]*>(\d+)<', got["svg"])

    assert best(plain) == pytest.approx(x[700], abs=0.3) and best(silent) == pytest.approx(x[500], abs=0.3)
    assert bands(plain)[-1][1] > x[700] and bands(silent)[-1] == pytest.approx((x[400], x[500]), abs=0.3)
    assert numbers(plain) == ["1", "2", "3"] and numbers(silent) == ["1"]
    assert "bc-ring" in plain["svg"] and "bc-ring" not in silent["svg"] and "Running" in plain["legend"] and "Running" not in silent["legend"]
    assert "rings are" in plain["svg"] and "rings are" not in silent["svg"] and "the time to come" not in silent["svg"], "nothing it does not draw"
    assert "bc-now" in silent["svg"] and ">final check<" in plain["svg"] and ">final check<" not in silent["svg"]
    check = _chart("{live: true, now_s: 1100, last_s: 1050, segments: [{round: 1, start_s: 100, end_s: 1000, state: 'done'}, {check: true, start_s: 1000, end_s: 1200, state: 'running'}]}")
    width = float(re.search(r'class="bc-check" x="[\d.]+" y="[\d.]+" width="([\d.]+)"', check["svg"])[1])
    assert width == pytest.approx(50 * (check["at"]["c3"][0] - check["at"]["c2"][0]) / 300, abs=0.5)
    assert "last_s: " in _page_function(STUDY_PAGE, "chartCard") and "last_s: " in _page_function(STUDY_PAGE, "howItRan")


def test_how_it_ran_of_a_silent_run_ends_at_its_last_report():
    out = _node("""
      var o = {segments: [{round: 1, start_s: 0, end_s: 400, state: "done"}, {round: 2, start_s: 400, end_s: 800, state: "running"}], now_s: 1000};
      process.stdout.write(JSON.stringify([String(EK.ranTimeline(o)), String(EK.ranTimeline(Object.assign({last_s: 500}, o))), String(EK.ranTimeline(Object.assign({last_s: 300}, o)))]));""")
    assert "left:40.00%;width:calc(40.00% - 2px)" in out[0] and "left:40.00%;width:calc(10.00% - 2px)" in out[1]
    assert "is-running" not in out[2] and "round 2" not in out[2], "what had not begun by then"


def test_a_chart_without_seconds_is_drawn_to_the_digests_hours():
    """A run whose events do not say when, or documents from before the timeline had seconds."""
    got = _chart("{segments: [], steps: null, now_s: null}",
                 "{best_line: null, restarts_s: null, combinations: [{id: 'c2', n: 2, end_h: 1, pct: 2, full: true}, {id: 'c3', n: 3, end_h: 2, pct: 3, full: true}]}")
    assert got["ids"] == ["c2", "c3"] and got["at"]["c3"][0] > got["at"]["c2"][0] and "NaN" not in got["svg"] and "undefined" not in got["svg"]


def _height(got: dict) -> float:
    """The way from today to the best, as a share of the plot's height."""
    ys = [float(y) for y in re.findall(r"[MV](?:[\d.]+,)?([\d.]+)", re.search(r'class="bc-best" d="([^"]+)"', got["svg"])[1])]
    return (ys[0] - ys[-1]) / 248


def test_the_best_line_stays_readable_whatever_the_dots_are():
    """The axis reaches as far as what must be seen asks for: far dots are arrows, be they a fifth of all or one of the first four."""
    few = _chart(more="{combinations: [combo(2, 300, 1), combo(3, 600, 3), combo(4, 500, 2), combo(5, 550, -300)]}")
    assert _height(few) >= 0.2 and few["svg"].count('class="bc-far"') == 1 and len(few["ids"]) == 4
    many = ", ".join(f"combo({n}, {100 + 15 * n}, {-300 - n if n % 5 == 0 else 250 if n == 7 else n % 3})" for n in range(2, 42))
    got = _chart(more="{combinations: [" + many + "]}")
    assert _height(got) >= 0.2 and got["svg"].count('class="bc-far"') == 9 and len(got["ids"]) == 40
    nothing = _chart("{steps: [{s: 100, pct: 0}]}", "{combinations: [combo(2, 300, -1), combo(3, 600, -1.5)]}")
    assert "bc-far" not in nothing["svg"], "nothing better yet: the dots about today are seen"


def test_a_combination_without_its_second_stays_on_the_chart():
    got = _chart(more="{combinations: [combo(2, 300, 1), combo(3, 600, 3), combo(4, null, 2), combo(9, null, 1, {round: 7, end_h: 50})]}")
    assert set(got["ids"]) == {"c2", "c3", "c4", "c9"} and "NaN" not in got["svg"]
    scale = (got["at"]["c3"][0] - got["at"]["c2"][0]) / 300
    assert got["at"]["c4"][0] == pytest.approx(got["at"]["c2"][0] + 300 * scale, abs=0.2), "the middle of round 2"
    assert got["at"]["c9"][0] == pytest.approx(got["at"]["c2"][0] + 200 * scale, abs=0.2), "half way, as its hours are"


def test_the_zero_line_is_today():
    svg = _chart()["svg"]
    assert re.search(r'class="bc-axis is-today"[^>]*>today<', svg) and ">0 %<" not in svg and svg.count(">today<") == 1


def test_the_finished_chart_marks_the_checked_one_and_the_checks_range():
    got = _chart('{checked: {id: "c3", n: 3}, use: true, found: "best found, round 2", near: {floor: 1, words: "within 0.5 % of the best"}, '
                 'check: {mean: 2, range: [0.5, 3.5], words: "check 2.0 % lower"}}')
    for part in ("bc-mark is-use", "bc-near", "bc-whisker", ">3<", "best found, round 2", "within 0.5 %", "check 2.0 % lower"):
        assert part in got["svg"], part
    assert "Final check, held-back cases" in got["legend"]
    assert "is-use" not in _chart('{checked: {id: "c3", n: 3}}')["svg"], "the accent is for a use"
    one = _chart('{check: {mean: 2, range: null, words: "check"}}')["svg"]
    assert "bc-whisker" not in one and "bc-mark" in one, "one case has no range"


def test_a_settings_track_goes_from_today_to_the_new_value():
    out = _study("""
      function row(c) { return String(EK.trackRow(Object.assign({label: "A", old_text: "o", new_text: "n"}, c))); }
      process.stdout.write(JSON.stringify({num: row({old: 8, new: 2, low: 0, high: 10}), log: row({old: 1, new: 100, low: 1, high: 10000, log: true}),
        choice: row({old: "x", new: "y", choices: ["x", "y", "z"]}), bool: row({old: false, new: true, old_text: "off", new_text: "on"}), none: row({old: 3, new: 4}),
        esc: row({label: "<b>", old_text: "<i>", old: 3, new: 4})}));""")
    num = out["num"]
    assert "left:80.00%" in num and "left:20.00%;width:60.00%" in num and ">0<" in num and ">10<" in num
    assert "left:50.00%" in out["log"], "on the scale it was drawn on"
    assert re.findall(r'class="opt-([a-z]*)"[^>]*>([^<]*)<', out["choice"]) == [("today", "x"), ("new", "y"), ("other", "z")]
    assert re.findall(r'class="opt-([a-z]*)"[^>]*>([^<]*)<', out["bool"]) == [("today", "off"), ("new", "on")]
    assert "trk-" not in out["none"] and "opt-" not in out["none"] and "&lt;b&gt;" in out["esc"] and "&lt;i&gt;" in out["esc"]


def test_the_bar_of_a_measure_goes_right_where_right_is_better():
    """`change_pct` is positive where the measure is better by its own direction: a higher-is-better measure's gain too."""
    out = _study("""
      process.stdout.write(JSON.stringify(String(EK.measureBars([
        {label: "Tour length", unit: "km", direction: "lower", goal: true, start: 10, best: 9, change_pct: 4, outcome: "better"},
        {label: "On time", unit: "%", direction: "higher", start: 1, best: 0.9, change_pct: -2, outcome: "worse", link: {text: "See the trade-off", act: "view", arg: "tradeoff"}},
        {label: "Moves", unit: "", direction: "higher", start: 5, best: 6, change_pct: 1, outcome: "better"},
        {label: "Late", unit: "", direction: "lower", start: 2, best: 2, change_pct: 0.01, outcome: "same"},
        {label: "No change", unit: "", direction: "lower", start: 0, best: 2, change_pct: null, outcome: "worse"}]))));""")
    parts = out.split('class="meas-one"')[1:]
    words = [re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", "<a " + p)).strip() for p in parts]
    assert "left:50%;width:50.00%" in parts[0] and "Tour length · the goal" in words[0] and "10.00 → 9.00 km" in words[0] and "4.0 % lower" in words[0]
    assert "right:50%;width:25.00%" in parts[1] and "worse: 2.0 % lower" in words[1] and 'data-arg="tradeoff"' in parts[1] and "is-worse" in parts[1]
    assert "left:50%;width:12.50%" in parts[2] and "1.0 % higher" in words[2]
    assert "the same" in words[3] and "width" not in parts[3] and "is-same" in parts[3]
    assert "width" not in parts[4] and words[4].endswith(" worse: higher") and "%" not in words[4].split("2.00")[1], "no figure, no bar: the word"


def test_the_words_of_a_study_on_home_are_lines_of_text():
    """Its classes are its own: those of the Study page's cards (a heading with its link at the far end, and small print)
    would pull a sentence with figures in it apart."""
    out = _study("""
      process.stdout.write(String(JSON.stringify(String(EK.studyCard({slug: "t", name: "Tours", kicker: "Keep", href: "#", head: "Not proven on 5 cases: 1.3 % lower",
        note: "An earlier run says use"})))));""")
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert '<p class="type-body home-head">Not proven on <span class="fig">5' in out and '<p class="type-small home-note">' in out
    assert "card-head" not in out and "card-note" not in out
    for name in ("home-head", "home-note"):
        rules = re.findall(rf"[^{{}}]*\.{name}\b[^{{}}]*\{{([^}}]*)\}}", css)
        assert rules and not [r for r in rules if "display" in r or "font:" in r or "color" in r], name
        assert re.search(rf"\.{name} \.fig\b[^{{}}]*\{{[^}}]*white-space: nowrap", css), f"{name}: a figure and its % stay on one line"


def test_the_two_figures_with_an_arrow_stand_each_over_its_own_label():
    """The list is label, figure, label, figure: the rows alone would set the first figure over the second label (a grid
    that flows by columns goes on to the next one for an item further up)."""
    assert "grid-row: 1" in _css(".fact-pair dd") and "grid-row: 2" in _css(".fact-pair dt")
    assert "grid-column: 1" in _css(".fact-pair > :nth-child(-n+2)") and "grid-column: 2" in _css(".fact-pair > :nth-child(n+3)")


def test_the_runs_that_failed_are_counted_by_reason():
    out = _study("""
      function bar(r) { return String(EK.failBar(r)); }
      process.stdout.write(JSON.stringify({some: bar({total: 730, failed: 9, reasons: [{key: "twin", label: "Same as another", kind: "twin", runs: 0, words: "x"},
          {key: "e1", label: "Ended with error", kind: "error", runs: 5, words: "Runs ended with an error: exit code 1."}, {key: "e2", label: "Ended with error", kind: "error", runs: 1, words: "Runs ended with an error: <b>."},
          {key: "time", label: "Out of time", kind: "time", runs: 3, words: "Runs did not come back in time."}]}),
        none: bar({total: 730, failed: 0, reasons: []}), not: bar({total: null, failed: null, reasons: []}), old: bar(undefined)}));""")
    said = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", out["some"]))
    assert "9 of 730 runs" in said and "3 out of time" in said and "Same as another" not in said
    assert "5 runs ended with an error: exit code 1" in said and "1 run ended with an error: " in said and "×" not in said and "&lt;b&gt;" in out["some"], "two errors with one name: each in its words"
    assert re.findall(r"flex-grow:(\d+)", out["some"]) == ["5", "1", "3"]
    assert re.sub(r"<[^>]*>", "", out["none"]).strip() == "None of 730 runs" and out["not"] == "" and out["old"] == ""


def test_the_held_back_cases_are_bars_from_today():
    out = _study("""
      process.stdout.write(JSON.stringify({some: String(EK.caseBars([{case: "x.json", change_pct: -1, outcome: "worse"}, {case: "y", change_pct: 4, outcome: "better"}, {case: "z", change_pct: null, outcome: "failed"}],
        {direction: "lower", mean: 2, width: 300})), none: String(EK.caseBars([], {}))}));""")
    words = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", out["some"]))
    assert re.search(r"y 4\.0 % lower .*x 1\.0 % higher .*z failed", words), "the best first, what failed last"
    assert "2.0 % lower overall" in words and "case-avg" in out["some"] and out["none"] == ""
    plain = _study("""process.stdout.write(JSON.stringify(String(EK.caseBars([{case: "x", change_pct: -1}, {case: "y", change_pct: 4}, {case: "z", change_pct: null}], {}))));""")
    assert "is-better" not in plain and "is-worse" not in plain and "failed" not in re.sub(r"<[^>]*>", " ", plain), "without an outcome nothing is judged"


def test_right_now_shows_at_most_six_runs():
    out = _study("""
      function now(n, status) {
        var runs = [];
        for (var i = 0; i < n; i++) runs.push({combination: "c" + i, n: i ? 60 + i : null, case: "case-" + i + ".json", running_s: 130, timeout_s: 300});
        study({status: Object.assign({in_flight: runs, stage: {workers: 3}}, status)});
        return String(S.overview());
      }
      process.stdout.write(JSON.stringify({ten: now(10), one: now(1), none: now(0), writing: now(0, {writing: {done: 1, planned: 4}})}));""")
    said = {k: re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", v)) for k, v in out.items()}
    assert out["ten"].count('class="now-run"') == 6 and "and 4 more" in said["ten"] and "3 at a time" in said["ten"]
    assert "2:10 of 5:00" in said["ten"] and "61 · case-1" in said["ten"] and "starting point · case-0" in said["ten"]
    assert "more" not in said["one"].split("Right now")[1] and "Nothing running" in said["none"] and "Writing changes" in said["writing"]
    assert "Nothing running" not in said["writing"]


def test_one_combinations_drawer_lists_the_settings_as_today_too():
    """Ruling 21: *All settings of combination 87*: what changed, and under it what is as today."""
    out = _study("""
      study({combos: {rows: [{id: "c2", n: 2, round: 1, state: "full", why: "", change_pct: 2, measures: {}, settings: {x: 2, y: "far"}, differs: ["x"]}], measures: [], counts: {}, start: {},
        settings: [{name: "x", label: "Moves", type: "int", today: 1, today_text: "1"}, {name: "y", label: "Start", type: "choice", today: "far"}]}});
      var body;
      S.openIs = function () {}; EK.get = function () { return new Promise(function () {}); };
      EK.openDrawer = function (o) { body = String(o.body); };
      S.comboDrawer("c2"); process.stdout.write(JSON.stringify(body));""")
    said = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", out))
    assert re.search(r"Moves 1 → 2 As today: start far", said)


def test_which_goes_to_what_went_wrong_on_the_run():
    view = STUDY_PAGE[STUDY_PAGE.index("      view: function (el) {"):STUDY_PAGE.index("      tabkey: function")]
    shown = _page_function(STUDY_PAGE, "showView")
    assert 'el.getAttribute("data-arg2")' in view and "scrollIntoView" in shown and "focus(" in shown
    assert 'arg2: "went-wrong"' in _page_function(STUDY_PAGE, "failedCard") and 'place: "went-wrong"' in _page_function(STUDY_PAGE, "whatWentWrong")


# ---------------------------------------------------------------------------
# The run (its cards from documents: `test_study_page.py`)
# ---------------------------------------------------------------------------

def test_a_409_of_the_results_is_not_asked_again_until_the_status_wants_them():
    """A run per kind of case before any kind has begun answers 409: there are none. The poll does not ask for them every
    2.5 s; a kind that begins, or a round, does. Any other failure is still owed."""
    out = _study("""
      study({status: {phase: "search", rounds: {done: 0, planned: 4}}});
      var asked = 0, code = 409, group = null, said = [];
      EK.get = function (path) {
        if (/results/.test(path)) { asked += 1; return code ? Promise.reject(new EK.ApiError(code, "no group of this run has begun its search yet")) : Promise.resolve({n: 1}); }
        return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {done: 0, planned: 4}, group: group} : null);
      };
      function note() { said.push([asked, S.st.results && S.st.results.n, !!S.st.owed]); }
      S.load(true).then(note).then(function () { return S.load(); }).then(note).then(function () { return S.load(); }).then(note)
        .then(function () { code = 0; group = {name: "a", current: "a"}; return S.load(); }).then(note)
        .then(function () { code = 500; group = {name: "b", current: "b"}; return S.load(); }).then(note)
        .then(function () { return S.load(); }).then(note)
        .then(function () { process.stdout.write(JSON.stringify(said)); });""")
    assert out == [[1, None, False], [1, None, False], [1, None, False], [2, 1, False], [3, None, True], [4, None, True]], out


def test_a_run_without_results_has_no_decision():
    """Results that are not there (a 409) decide nothing: a finished run without them is never a *keep*."""
    out = _study("""
      study({status: {phase: "done"}});
      var none = [S.decisionOf(), String(S.statusStrip()).replace(/<[^>]*>/g, " ")];
      process.stdout.write(JSON.stringify(none.concat([String(S.viewHtml("run")).replace(/<[^>]*>/g, " ")])));""")
    assert out[0] is None and "No answer yet" in out[1] and "Keep" not in out[1] and "Files" not in out[2]


def test_the_run_reads_the_final_check_through_one_place():
    run = (STATIC / "js" / "pages" / "study-run.js").read_text(encoding="utf-8")
    assert ".final" not in run.replace("S.finalOf()", "") and "S.finalOf()" in run
    study = (STATIC / "js" / "pages" / "study.js").read_text(encoding="utf-8")
    assert study.count(".final") == study.count("resultsNow().final") + study.count("s.final"), "the results' final check is read in one place (the status' own apart)"
    for word in ("study.cases", "application_version", "study.limits", "doc.study.cases"):
        assert word not in run, "the set-up is the run's own, never today's study's"


def test_a_settings_row_of_today_is_drawn_on_its_range():
    out = _node("""
      function row(c, o) { return String(EK.todayRow(c, o || {width: 300})); }
      process.stdout.write(JSON.stringify({
        mid: row({label: "Moves", old: 8, old_text: "8", low: 2, high: 30, choices: []}),
        log: row({label: "Restart", old: 100, old_text: "100", low: 1, high: 10000, log: true}),
        end: row({label: "Restart", old: 10000, old_text: "10,000 moves", low: 1, high: 10000}),
        choice: row({label: "Start", old: "far", old_text: "far", choices: ["far", "<near>"]}),
        on: row({label: "Swap", old: true, old_text: "on"}), many: row({label: "M", old: "m3", old_text: "m3", choices: "abcdefgh".split("")}),
        none: row({name: "x", old: null, old_text: "", low: 2, high: 30}), words: row({label: "Data", old: "2.82", old_text: "2.82 (×1)"}), bare: row({name: "x"})}));""")
    assert 'class="trk-today" style="left:21.43%"' in out["mid"] and "today 8, tried from 2 to 30" in out["mid"] and ">2<" in out["mid"] and ">30<" in out["mid"]
    assert 'class="trk-today" style="left:50.00%"' in out["log"]
    assert 'style="left:100.00%;transform:translateX(-100.0%)"' in out["end"], "the value over it stays on the range"
    assert 'class="opt-today">far' in out["choice"] and "&lt;near&gt;" in out["choice"] and out["choice"].count("opt-today") == 1
    assert 'class="opt-today">on' in out["on"] and 'class="opt-other">off' in out["on"] and "m3" in out["many"] and "opt-" not in out["many"]
    assert "trk-today" not in out["none"] and "tried from 2 to 30" in out["none"] and "today" not in re.sub(r"<[^>]*>", "", out["none"])
    assert "2.82 (×1)" in out["words"] and "undefined" not in "".join(out.values())


def test_how_much_of_the_plan_ran_is_ticks_up_to_thirty_rounds_else_a_bar():
    out = _node("""
      function row(o) { return String(EK.planRow(Object.assign({label: "Rounds", ticks: true, words: "w"}, o))); }
      process.stdout.write(JSON.stringify({some: row({done: 5, planned: 14, now: 6}), all: row({done: 14, planned: 14}), more: row({done: 16, planned: 14}),
        many: row({done: 31, planned: 60}), thirty: row({done: 3, planned: 30}), none: row({done: 0, planned: 0}), bar: row({ticks: false, done: 163, planned: 168})}));""")
    count = lambda k: (out[k].count('<i class="is-done"'), out[k].count('<i class="is-now"'), out[k].count('<i class=""'))  # noqa: E731
    assert count("some") == (5, 1, 8) and count("all") == (14, 0, 0) and count("more") == (16, 0, 0) and count("thirty") == (3, 0, 27)
    assert "plan-ticks" not in out["many"] and "width:51.67%" in out["many"] and "width:97.02%" in out["bar"] and "plan-fill" not in out["none"]


def test_a_live_runs_timeline_ends_now_and_a_finished_one_says_the_checks_length():
    segments = json.loads(_timeline(14, 5))
    ended = [{**s, "state": "done"} for s in segments]
    out = _node(f"""
      var live = {json.dumps(segments)}, ended = {json.dumps(ended)};
      process.stdout.write(JSON.stringify({{live: String(EK.ranTimeline({{segments: live, started: "Mon 20:00", ended: null, now_s: 650, width: 500}})),
        ended: String(EK.ranTimeline({{segments: ended, started: "Mon 20:00", ended: "Tue 13:42", check: "52 min", width: 500}})),
        tight: String(EK.ranTimeline({{segments: ended, started: "Mon 24 Nov 20:00", ended: "Tue 25 Nov 13:42", check: "1 h 45 min", width: 300}})),
        early: String(EK.ranTimeline({{segments: live, now_s: 0}})), strip: String(EK.ranTimeline({{segments: ended, started: "Mon 20:00", ended: "Tue 13:42"}}))}}));""")
    assert out["live"].count("rtl-seg") == 7 and "is-running" in out["live"] and "is-planned" not in out["live"] and ">now<" in out["live"]
    assert "left:92.31%;width:calc(7.69% - 2px)" in out["live"], "what runs, up to now"
    assert "round 6 running" in out["live"] and "final check" not in out["live"]
    assert ">check 52 min · Tue 13:42<" in out["ended"] and ">search<" in out["ended"] and "final check of 52 min" in out["ended"]
    assert "Mon 24 Nov" not in re.sub(r"<[^>]*>", "", out["tight"]) and ">search<" not in out["tight"], "two labels that would overlap: the right one stays"
    assert "NaN" not in out["early"] and ">search<" not in out["strip"] and "Mon 20:00" in out["strip"]


def test_a_fold_is_a_button_that_says_whether_it_is_open():
    out = _node("""process.stdout.write(JSON.stringify([String(EK.fold({id: "a", label: "All <6>"}, "x")), String(EK.fold({id: "a", label: "L", open: true}, "x")), String(EK.fold({id: "a", label: "L"}, ""))]));""")
    assert 'aria-expanded="false"' in out[0] and 'aria-controls="fold-a"' in out[0] and 'data-act="note" data-arg="a"' in out[0] and "&lt;6&gt;" in out[0] and "hidden" in out[0]
    assert 'aria-expanded="true"' in out[1] and "hidden" not in out[1] and out[2] == ""
    assert "display: none" in _css(".fold-body[hidden]")


def test_a_folds_focus_and_its_state_outlive_a_poll():
    """What is open is the page's (`openNotes`), and the fold's button is found again by its act and its id."""
    out = _study("""
      study({results: {context: {}, kpis: [{name: "a", says: "A", unit: "", training: {start: 1, best: 2}, test: null}]}});
      S.st.openNotes = {"figures-measures": true};
      var one = String(S.viewHtml("run"));
      S.st.status = Object.assign({}, S.st.status, {runs: {total: 5, failed: 1, reasons: []}});
      process.stdout.write(JSON.stringify([one, String(S.viewHtml("run"))]));""")
    for page in out:
        assert 'data-arg="figures-measures"' in page and 'aria-expanded="true"' in page and "hidden" not in page.split("fold-body")[1][:40]


# ---------------------------------------------------------------------------
# the look: gaps, motion, focus
# ---------------------------------------------------------------------------

def test_no_gap_stands_where_there_is_no_notice():
    assert "display: none" in _css("#study-notices:empty") and "display: none" in _css("#earlier-slot:empty")
    assert '<div id="study-notices">${notices()}</div>' in _page_function(STUDY_PAGE, "draw"), "nothing stands in it without a notice"
    assert '<div id="earlier-slot">${earlierHtml()}</div>' in _page_function(STUDY_PAGE, "draw")


def test_with_reduced_motion_nothing_of_the_study_page_moves():
    """Every animation and transition of app.css lasts a token that is 0 ms then, or is switched off by name."""
    css, tokens = ((STATIC / "css" / name).read_text(encoding="utf-8") for name in ("app.css", "tokens.css"))
    still = tokens[tokens.index("@media (prefers-reduced-motion: reduce)"):]
    zero = set(re.findall(r"--(dur-[a-z]+): 0ms", still))
    off = " ".join(re.findall(r"@media \(prefers-reduced-motion: reduce\) \{(.*?\}) \}", css))
    for selector, kind, value in re.findall(r"([^{}]+)\{[^{}]*?\b(animation|transition): ([^;}]+)", css):
        name = selector.strip().splitlines()[-1].strip()
        if value.strip() == "none" or name == ".undo-line":  # the seconds left to undo, which are no decoration
            continue
        durations = re.findall(r"var\(--(dur-[a-z]+)\)", value)
        assert (durations and set(durations) <= zero) or name.split(":")[0] in off or name in off, (name, value)
    assert ".breathe" in off and ".fold-btn::before" in off
    assert 'class="pulse breathe"' in SOURCE, "the pulse is that animation"


def test_the_manuals_words_for_the_strips_colours_are_the_themes():
    """*Yellow* (no sign of life), *red* (gone) and *orange* (use it) of docs/app.md are what the strip's rules come to, light and dark."""
    import colorsys

    manual, css, tokens = (STATIC.parents[2] / "docs" / "app.md").read_text(encoding="utf-8"), *((STATIC / "css" / name).read_text(encoding="utf-8") for name in ("app.css", "tokens.css"))
    assert "*No sign of life* (yellow)" in manual and "*Stopped without finishing* (red)" in manual and "the strip turns orange, only then" in manual
    themes = (tokens[tokens.index(":root {"):tokens.index("/* colour: dark */")], tokens[tokens.index(':root[data-theme="dark"]'):tokens.index("@media (prefers-color-scheme")])
    for rule, token, low, high in ((".study-strip.is-silent {", "warning-tint", 36, 70), (".study-strip.is-gone {", "critical-tint", 0, 20), (".study-strip.is-accent {", "accent", 20, 36)):
        assert f"background: var(--{token})" in css[css.index(rule):][:120], rule
        for theme in themes:
            colour = re.search(rf"--{token}: #([0-9A-F]{{6}})", theme)[1]
            hue = 360 * colorsys.rgb_to_hsv(*(int(colour[i:i + 2], 16) / 255 for i in (0, 2, 4)))[0]
            assert low <= hue < high, (token, colour, hue)


def test_every_control_has_a_visible_focus_in_both_themes():
    """One ring for everything (`:focus-visible`); where a control takes its own away, what stands in its place has one; and
    the ring reads on every ground a control of the page stands on."""
    css, tokens = ((STATIC / "css" / name).read_text(encoding="utf-8") for name in ("app.css", "tokens.css"))
    assert "outline: 2px solid var(--focus)" in _css("\n:focus-visible")
    taken = [sel.strip() for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if re.search(r"outline: (none|0)\b", body)]
    for name in ("tab", "fold-btn", "link", "btn", "compact-link", "note-btn", "chip-close", "plot", "best-chart"):
        for sel in taken:
            for one in sel.split(","):
                if re.search(rf"\.{name}(?![\w-])", one.split(" ")[-1] if " " in one else one):
                    assert name == "note-btn", one
    assert "outline: 2px solid var(--focus)" in _css(".note-btn:focus-visible .note-ring")
    assert "var(--focus)" in _css(".plot .dot:focus-visible .dot-ring")
    for theme in (tokens[tokens.index(":root {"):tokens.index("/* colour: dark */")], tokens[tokens.index(':root[data-theme="dark"]'):tokens.index("@media (prefers-color-scheme")]):
        colour = dict(re.findall(r"--([a-z0-9-]+): (#[0-9A-F]{6})", theme))
        for ground in ("surface-page", "surface-panel", "surface-raised", "warning-tint", "critical-tint"):
            assert _contrast(colour["focus"], colour[ground]) >= 3, (ground, _contrast(colour["focus"], colour[ground]))
        assert _contrast(colour["on-accent"], colour["accent"]) >= 3
    for strip in (".study-strip.is-accent :focus-visible", ".compact-strip.is-accent :focus-visible"):
        assert "outline-color: var(--on-accent)" in _css(strip)


def test_the_figures_tables_wrap_on_a_phone():
    css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
    assert "overflow-wrap: anywhere" in _css(".is-figures td:first-child") and "overflow-wrap: normal" in _css(".is-figures")
    assert ".changed-table.is-figures td, .changed-table.is-figures th { padding-right: 6px; }" in css


# ---------------------------------------------------------------------------
# a press is never redrawn away
# ---------------------------------------------------------------------------

PRESS = """
  var now = 0, timers = [], poll = null, at = {}, els = {}, round = 1;
  setTimeout = function (f, ms) { var t = {at: now + (ms || 0), f: f}; timers.push(t); return t; };
  clearTimeout = function (t) { timers = timers.filter(function (x) { return x !== t; }); };
  function pass(ms) { now += ms; var due = timers.filter(function (t) { return t.at <= now; }); timers = timers.filter(function (t) { return t.at > now; }); due.forEach(function (t) { t.f(); }); }
  function listens(where) { return function (type, f) { (at[where + type] = at[where + type] || []).push(f); }; }
  function El(id) { this.id = id; this.innerHTML = ""; this.textContent = ""; this.slots = {}; this.addEventListener = listens(id); }
  El.prototype = {contains: function () { return true; }, getAttribute: function () { return null; }, setAttribute: function () {}, querySelector: function () { return null; },
    querySelectorAll: function (sel) {
      var me = this, found = sel === "[data-slot]" && /data-slot="now">([^<]*)</.exec(this.innerHTML);
      if (!found) return [];
      if (!me.slots.now) { me.slots.now = new El("now"); me.slots.now.innerHTML = found[1]; me.slots.now.getAttribute = function () { return "now"; }; }
      return [me.slots.now];
    }};
  document.addEventListener = listens("document"); window.addEventListener = listens("window");
  document.createElement = function () { return new El("made"); };
  document.querySelector = function () { return null; }; document.querySelectorAll = function () { return []; };
  document.getElementById = function (id) { return id === "hover-card" ? null : els[id] || (els[id] = new El(id)); };
  var main = document.getElementById("main"), target = Object.assign(new El("target"), {closest: function () { return target; }});
  EK.isCurrent = function () { return true; }; EK.every = function (ms, f) { poll = f; };
  EK.companion = {show: function () {}}; EK.toast = function () {};
  EK.get = function (path) {
    return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {done: round, planned: 4}, time: {}, best: {}, life: {words: "beat " + round},
        goal: {kpi: "a", direction: "lower"}, notes: ["note " + round]}
      : /runs$/.test(path) ? {runs: [{id: "r1", line: "line " + round}], poll_s: 5} : /tries/.test(path) ? null
      : /results/.test(path) ? {goal: {kpi: "a", direction: "lower", says: "goal " + round}} : /harness/.test(path) ? {settings: []}
      : {study: {name: "T", goal: {levels: [{kpi: "a"}]}, vary: {settings: {}}, cases: {training: [], test: []}, budget: {hours: 1}}, runs: [{id: "r1"}], state: {}});
  };
  S.viewHtml = function () { return '<div data-slot="now">slot ' + round + "</div>"; }; S.drawPlots = function () {};
  function settle() { return new Promise(function (done) { var n = 0; (function wait() { n += 1; if (n > 60) done(); else Promise.resolve().then(wait); })(); }); }
  function fire(where, type, ev) { (at[where + type] || []).forEach(function (f) { f(Object.assign({target: target, preventDefault: function () {}}, ev)); }); }
  /** The round that the header, the notices, the strip and the tab's slot are of. */
  function seen() {
    return [[els["study-head"], /goal (.)/], [els["study-notices"], /note (.)/], [els["strip-slot"], /beat (.)/], [els["view-panel"].slots.now, /slot (.)/]]
      .map(function (x) { var m = x[0] && x[1].exec(x[0].innerHTML); return m ? Number(m[1]) : null; });
  }
  function beat(n) { round = n; poll(); return settle(); }
  function open() { return EK.pages.study.render(main, "t", {run: "r1"}, 1).then(settle).then(function () { return beat(2); }); }
"""


def test_a_press_that_begins_before_a_poll_is_not_redrawn_away():
    """A control that is replaced between its mousedown and its mouseup gets no click (the first reader's presses on (i),
    *Which* and *What to do about it*): until the pointer is up nothing is redrawn, and right after it, once the click has
    been given, everything is; after 2 s in any case."""
    out = _study(PRESS, """
      var said = {};
      open().then(function () { said.free = seen(); fire("main", "pointerdown"); return beat(3); })
        .then(function () { said.down = seen(); fire("document", "pointerup"); said.up = seen(); pass(0); said.after = seen(); return beat(4); })
        .then(function () { said.next = seen(); fire("main", "pointerdown"); pass(1900); return beat(5); })
        .then(function () { said.long = seen(); pass(150); said.longer = seen(); fire("main", "pointerdown"); return beat(6); })
        .then(function () { fire("document", "pointercancel"); pass(0); said.cancelled = seen(); return beat(7); })
        .then(function () { said.last = seen(); process.stdout.write(JSON.stringify(said)); });""")
    assert out["free"] == [2] * 4 and out["down"] == [2] * 4, out
    assert out["up"] == [2] * 4, "not in the pointerup itself: its click comes after it"
    assert out["after"] == [3] * 4 and out["next"] == [4] * 4, out
    assert out["long"] == [4] * 4 and out["longer"] == [5] * 4, "at most 2 s"
    assert out["cancelled"] == [6] * 4 and out["last"] == [7] * 4, out


def test_a_key_that_is_held_on_a_control_is_not_redrawn_away():
    out = _study(PRESS, """
      var said = {};
      open().then(function () { fire("main", "keydown", {key: " "}); fire("main", "keydown", {key: " ", repeat: true}); return beat(3); })
        .then(function () { said.down = seen(); fire("document", "keyup", {key: " "}); pass(0); said.up = seen(); fire("main", "keydown", {key: "Enter"}); return beat(4); })
        .then(function () { said.enter = seen(); fire("document", "keyup", {key: "Enter"}); pass(0); said.after = seen(); fire("main", "keydown", {key: "Tab"}); return beat(5); })
        .then(function () { said.tab = seen(); fire("main", "keydown", {key: "Enter"}); fire("document", "keyup", {key: "Tab"}); return beat(6); })
        .then(function () { pass(0); said.other = seen(); process.stdout.write(JSON.stringify(said)); });""")
    assert out == {"down": [2] * 4, "up": [3] * 4, "enter": [3] * 4, "after": [4] * 4, "tab": [5] * 4, "other": [5] * 4}, out


def test_a_press_in_a_drawer_is_held_as_one_on_the_page():
    """The runs drawer too: a poll of the runs draws its list after the press."""
    out = _study(PRESS, """
      var lists = [], said = {};
      EK.openDrawer = function () {}; EK.drawerKind = function () { return "runs"; };
      EK.refreshDrawer = function (o) { lists.push(/line (.)/.exec(String(o.body))[1]); };
      function runs(of) { round = of; S.watchRuns(true); return settle(); }
      open().then(function () { lists = []; fire("drawer", "pointerdown", {pointerId: 1}); return runs(5); })
        .then(function () { said.down = lists.slice(); fire("document", "pointerup", {pointerId: 1}); pass(0); said.up = lists.slice(); fire("drawer", "keydown", {key: "Enter"}); return runs(6); })
        .then(function () { said.key = lists.slice(); fire("document", "keyup", {key: "Enter"}); pass(0); said.after = lists.slice(); process.stdout.write(JSON.stringify(said)); });""")
    assert out == {"down": [], "up": ["5"], "key": ["5"], "after": ["5", "6"]}, out


def test_a_second_finger_does_not_end_the_hold_of_the_first_press():
    """The finger that is lifted ends its own press: one beside the page, or the second of two, leaves the other held, 2 s at most."""
    out = _study(PRESS, """
      var said = {};
      function down(id) { fire("main", "pointerdown", {pointerId: id}); }
      function up(id) { fire("document", "pointerup", {pointerId: id}); pass(0); }
      open().then(function () { down(1); return beat(3); })
        .then(function () { up(2); said.beside = seen(); down(3); up(3); said.second = seen(); up(1); said.first = seen(); down(1); return beat(4); })
        .then(function () { pass(2001); said.long = seen(); down(5); return beat(5); })
        .then(function () { up(1); said.old = seen(); up(5); said.last = seen(); process.stdout.write(JSON.stringify(said)); });""")
    assert out == {"beside": [2] * 4, "second": [2] * 4, "first": [3] * 4, "long": [4] * 4, "old": [4] * 4, "last": [5] * 4}, out


def test_a_draw_that_throws_after_a_press_does_not_lose_the_ones_after_it():
    out = _study(PRESS, """
      var said = [], errors = 0;
      console.error = function () { errors += 1; };
      open().then(function () {
        fire("main", "pointerdown", {pointerId: 1});
        S.whenFree(function () { said.push("one"); }); S.whenFree(function () { throw new Error("while it draws"); }); S.whenFree(function () { said.push("three"); });
        fire("document", "pointerup", {pointerId: 1}); pass(0);
        process.stdout.write(JSON.stringify([said, errors]));
      });""")
    assert out == [["one", "three"], 1]


def test_what_draws_by_itself_waits_for_the_press():
    """Every redraw that no press asked for goes through `whenFree`: the polls', the runs', a new width's, and what comes back from the app."""
    for name in ("render", "watchRuns", "onResize", "stopAndContinue"):
        assert "whenFree(" in _page_function(STUDY_PAGE, name), name
    assert "update(main)" not in re.sub(r"whenFree\(function \(\) \{[^}]*\}\)", "", _page_function(STUDY_PAGE, "render"))


def test_a_part_that_waited_for_an_open_card_is_drawn_when_the_card_goes():
    """A run ends while a card is open: no poll comes after it, so what waited is drawn as the card goes, however it goes."""
    out = _node(*(_page_function(STUDY_PAGE, n) for n in ("drawSlots", "changedSlots", "drawWaiting")), """
      var slot = {innerHTML: "", getAttribute: function () { return "view"; }}, panel = {}, put = [], views = 0;
      document.createElement = function () { return {innerHTML: ""}; };
      EK.$$ = function () { return [{getAttribute: function () { return "view"; }, innerHTML: made}]; };
      var made = "first";
      function redraw(el, markup) { put.push(el === panel ? "panel" : markup); }
      function whenFree(draw) { draw(); } function drawView() { views += 1; }
      setTimeout = function (f) { f(); };
      S.drawPlots = function () {}; S.hoverEscape = function () { S.st.hover = null; };
      S.st = {view: "cases", slots: null, hover: null, gen: 1}; EK.isCurrent = function () { return true; };
      drawSlots(panel, "x");
      S.st.hover = {svg: {closest: function () { return slot; }}}; made = "with the checked mark";
      drawSlots(panel, "y");
      var held = [put.slice(), S.st.waits];
      S.st.hover = null; drawWaiting();
      var asked = views; drawWaiting();
      drawSlots(panel, "y");
      process.stdout.write(JSON.stringify({held: held, asked: asked, again: views, put: put}));""")
    assert out == {"held": [["panel"], True], "asked": 1, "again": 1, "put": ["panel", "with the checked mark"]}
    for gone in (_page_function(STUDY_PAGE, "hoverEscape"), _page_function(STUDY_PAGE, "drawPlots")):
        assert "S.drawWaiting()" in gone


def test_only_the_last_press_opens_its_drawer_and_only_on_the_page_and_kind_of_case_it_was_pressed_on():
    """A press opens its drawer at once; the detail lands in the drawer it was asked for, while that is the one that is open,
    on the page and the kind of case of the press."""
    out = _study("""
      var answers = [], opened = [], failed = 0, here = true, drawn = 0;
      function start() {
        study({tries: {available: true, cases: [], full_stage: "full", combinations: [1, 2, 3].map(function (n) { return {id: "c" + n, n: n, round: 1, cases: {}}; })}});
        S.st.gen = 1; S.st.table = S.newTable({}); answers = []; opened = []; here = true; drawn = 0;
      }
      EK.isCurrent = function () { return here; };
      EK.get = function () { return new Promise(function (yes, no) { answers.push([yes, no]); }); };
      EK.$ = function () { return {}; }; S.redraw = function () { drawn += 1; };
      EK.openDrawer = function (o) { if (S.st.drawer) o.was = S.st.drawer; opened.push(o.title); };
      EK.fail = function () { failed += 1; };
      S.openIs = function () {};
      var d = {parameters: [], evaluations: [{ok: false, instance: "a", stage: "full"}]}, seen = {};
      function settle() { return new Promise(function (r) { setImmediate(r); }); }
      function land() { return [S.st.drawer.id, !!S.st.drawer.detail, drawn > 0]; }
      async function go() {
        start(); S.comboDrawer("c1"); S.comboDrawer("c2"); answers[0][0](d); await settle(); seen.older = land(); answers[1][0](d); await settle(); seen.newer = land(); seen.opened = opened.slice();
        start(); S.comboDrawer("c1"); S.comboDrawer("c2"); answers[0][1](new Error("no")); await settle(); seen.error = [land(), failed];
        start(); S.comboDrawer("c1"); here = false; answers[0][0](d); await settle(); seen.left = land();
        start(); S.comboDrawer("c1"); S.st.group = "b"; answers[0][0](d); await settle(); seen.group = land();
        start(); S.comboDrawer("c1"); var was = answers[0]; start(); was[0](d); await settle(); seen.page = [drawn, opened.length];
        start(); S.st.group = "b"; S.st.groupLanded = "a"; S.comboDrawer("c1"); seen.notThere = [answers.length, opened.length];
        start(); S.comboDrawer("gone"); seen.unknown = [answers.length, opened.length];
      }
      go().then(function () { process.stdout.write(JSON.stringify(seen)); });""")
    assert out["older"] == ["c2", False, False] and out["newer"] == ["c2", True, True] and out["opened"] == ["Combination 1 · round 1", "Combination 2 · round 1"]
    assert out["error"] == [["c2", False, False], 0] and out["left"] == ["c1", False, False] and out["group"] == ["c1", False, False]
    assert out["page"] == [0, 0] and out["notThere"] == [0, 0] and out["unknown"] == [0, 0]


def test_combinations_owed_by_a_run_that_is_over_are_asked_for_alone_and_ever_later():
    """2.5, 5, 10, then every 30 s; no poll starts while the one before is out; a live run's polls ask for everything."""
    out = _study("""
      study({status: {phase: "done"}});
      var now = 0, asked = [], fails = true;
      globalThis.performance = {now: function () { return now; }};
      EK.get = function (path) { asked.push([now, path.replace(/.*[/]/, "").replace(/[?].*/, "")]); return fails ? Promise.reject(new Error("no")) : Promise.resolve({rows: [], counts: {}, measures: [], settings: []}); };
      S.st.runsAt = 1e12; S.st.rowsOwed = true; S.st.rowsAt = 2500; S.st.rowsTries = 1;
      function settle() { return new Promise(function (r) { setTimeout(r, 2); }); }
      async function go() {
        for (now = 0; now <= 110000; now += 2500) { S.beat(); await settle(); }
        var times = asked.slice();
        fails = false; now = 110000 + 30000; S.beat(); await settle();
        var came = [!!S.st.combos, S.st.rowsOwed], n = asked.length;
        now += 60000; S.beat(); await settle();
        var none = asked.length === n;
        S.st.status.phase = "search"; asked = [];
        EK.get = function (path) { asked.push(path); return new Promise(function () {}); };
        S.beat(); var first = asked.length; now += 2500; S.beat(); await settle();
        process.stdout.write(JSON.stringify({times: times, came: came, none: none, first: first, then: asked.length}));
      }
      go();""")
    assert [t for t, _ in out["times"]] == [2500, 7500, 17500, 47500, 77500, 107500] and {what for _, what in out["times"]} == {"combinations"}
    assert out["came"] == [True, False] and out["none"] is True
    assert out["first"] >= 2 and out["then"] == out["first"], "not while the one before is out"


def test_another_kind_of_case_clears_what_was_picked_when_it_lands():
    out = _study("""
      study({status: {group: {name: "a"}}});
      var name = "a";
      EK.get = function (path) { return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {}, group: {name: name}} : /combinations/.test(path) ? {rows: [], counts: {}, measures: [], settings: [], start: {}} : null); };
      S.st.table = S.newTable({});
      function note() { return [S.st.picks.length, S.st.table.page, !!S.st.paramOrder]; }
      S.load().then(function () {
        S.st.picks = ["c1"]; S.st.table.page = 3; S.st.paramOrder = ["x"];
        return S.load();
      }).then(function () { var kept = note(); name = "b"; return S.load().then(function () { process.stdout.write(JSON.stringify([kept, note()])); }); });""")
    assert out == [[1, 3, True], [0, 1, False]]
    assert "picks" not in _page_function(STUDY_PAGE, "showKind"), "not at the press: the table still shows the other kind"


def test_a_document_that_comes_late_opens_what_the_address_asked_for_but_never_again():
    out = _study("""
      study(); S.st.gen = 1;
      var opened = [], said = [];
      S.comboDrawer = function (id) { opened.push(id); }; EK.toast = function (k, text) { said.push(text); };
      history = {replaceState: function () {}};
      var doc = {rows: [{id: "c4", n: 4}], counts: {}, measures: [], settings: [], start: {}};
      function fresh(n) { S.st.table = S.newTable({n: n}); S.st.toOpen = S.st.table.open; S.st.combos = null; S.st.drawerOf = null; }
      fresh("4"); S.openAsked(); var early = opened.slice();
      S.st.combos = doc; S.reconcileTable(); S.openAsked(); S.openAsked(); var late = opened.slice();
      opened = []; fresh("4"); S.openIs(4); S.st.combos = doc; S.reconcileTable(); S.openAsked(); var open = [opened.slice(), S.st.table.open];
      fresh("900"); S.st.combos = doc; S.reconcileTable(); S.openAsked(); S.openAsked();
      process.stdout.write(JSON.stringify({early: early, late: late, open: open, said: said}));""")
    assert out == {"early": [], "late": ["c4"], "open": [[], 4], "said": ["No combination 900 in this run"]}


def test_an_address_is_held_against_the_documents_once_the_study_is_there():
    """At first the run's documents come with the study's, or before it: the sort by a code study's Change is kept, though no
    row has its change yet, and nothing is asked of a study that has not come."""
    out = _study("""
      study({code: true});
      var kept = S.st.doc, doc = {rows: [{id: "c4", n: 4, reason: null}], counts: {}, measures: [], settings: [], start: {}};
      S.st.doc = null; S.st.table = S.newTable({sort: "change:asc", why: "gone"});
      EK.get = function (path) { return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {}} : /combinations/.test(path) ? doc : null); };
      S.load(true).then(function () {
        var before = S.st.table.why;
        S.st.doc = kept; S.settleTable(S.st);
        process.stdout.write(JSON.stringify([before, S.st.table.why, S.st.table.sort]));
      });""")
    assert out == ["gone", None, {"key": "change", "dir": "asc"}]
    assert _page_function(STUDY_PAGE, "render").index("S.st.doc = r[0]") < _page_function(STUDY_PAGE, "render").index("settleTable(S.st)")


BEAT = """
  study({status: {phase: "search"}});
  var now = 1000, hangs = false, asked = 0, runs = 0, updates = 0, out = [], S0 = S.st;
  S.st.runsAt = 0;
  var signals = [];
  globalThis.performance = {now: function () { return now; }};
  EK.get = function (path, o) {
    if (/runs$/.test(path)) { runs += 1; return Promise.reject(new Error("no")); }
    signals.push(o && o.signal);
    if (/status/.test(path)) asked += 1;
    if (/status/.test(path) && hangs) return new Promise(function (yes) { out.push(yes); });
    return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {}, n: asked} : /combinations/.test(path) ? {rows: [], counts: {}, measures: [], settings: [], start: {}} : null);
  };
  function settle() { return new Promise(function (r) { setTimeout(r, 2); }); }
  async function beat(ms) { now += ms; S.st.runsAt = 0; S.beat(); await settle(); }
"""


def test_a_poll_that_never_answers_stops_the_page_for_30_s_and_no_longer():
    """One poll at a time; after 30 s without an answer the next one goes out, and the one that hung, should it answer all the
    same, lets no third out beside it."""
    out = _study(BEAT, """
      async function go() {
        var seen = [];
        hangs = true; await beat(2500); seen.push(asked);
        await beat(2500); await beat(27400); seen.push(asked);
        await beat(100); seen.push(asked);
        await beat(2500); seen.push(asked);
        out[0]({run: "r1", phase: "search", rounds: {}, n: "old"}); await settle(); seen.push(S.st.status.n);
        await beat(2500); seen.push(asked);
        out[1]({run: "r1", phase: "search", rounds: {}, n: "new"}); await settle(); seen.push(S.st.status.n);
        hangs = false; await beat(2500); seen.push(asked);
        process.stdout.write(JSON.stringify(seen));
      }
      go();""")
    assert out == [1, 1, 2, 2, "old", 2, "new", 3], "what hung answers first: it is the newest there is, and the one that is out still holds the next"


def test_a_poll_that_is_given_up_lets_its_requests_go_and_what_had_come_of_it_lands():
    """The status and the tries that had come; tries that had not leave those there; without a status nothing lands."""
    out = _study(BEAT, """
      async function go() {
        var held = [];
        EK.get = function (path, o) {
          if (/runs$/.test(path)) { runs += 1; return new Promise(function () {}); }
          signals.push(o && o.signal);
          if (hangs && /combinations/.test(path)) return new Promise(function (yes, no) { o.signal.addEventListener("abort", function () { held.push("let go"); no(new Error("aborted")); }); });
          if (/status/.test(path)) asked += 1;
          return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {}, n: asked} : /combinations/.test(path) ? {rows: [], counts: {}, measures: [], settings: [], start: {}} : null);
        };
        await beat(2500); var seen = [S.st.status.n, !!S.st.combos, signals.filter(Boolean).length];
        hangs = true; await beat(2500); seen.push(S.st.status.n); hangs = false; signals = [];
        await beat(30000); await settle(); seen.push(held.slice(), S.st.status.n, S.st.rowsOwed, signals.filter(Boolean).every(function (s) { return !s.aborted; }));
        S.st.status.phase = "done"; S.st.owed = false; S.st.rowsOwed = true; S.st.rowsAt = 0; hangs = true; await beat(2500); hangs = false;
        await beat(30000); seen.push(held.length, S.st.rowsOwed);
        // One whose tries hang, and one whose status does.
        S.st.asks = null; S.st.status.phase = "search"; S.st.tries = {kept: true, cases: []};
        var get = EK.get, which = /tries/;
        EK.get = function (path, o) { return which && which.test(path) && !/runs$/.test(path) ? new Promise(function (yes, no) { o.signal.addEventListener("abort", function () { no(new Error("aborted")); }); }) : get(path, o); };
        await beat(2500); var was = S.st.status.n; which = /status/; await beat(30000); seen.push(S.st.status.n > was, (S.st.tries || {}).kept);
        was = S.st.status.n; which = null; EK.get = function () { return new Promise(function () {}); }; await beat(60000); seen.push(S.st.status.n === was);
        process.stdout.write(JSON.stringify(seen));
      }
      go();""")
    assert out == [1, True, 4, 1, ["let go"], 3, False, True, 2, False, True, True, True], "a poll's status, tries, combinations and results carry its signal"


def test_a_server_that_takes_35_s_is_shown_and_one_that_hangs_is_waited_for_ever_longer():
    out = _study(BEAT, """
      async function go() {
        // Every answer takes 35 s: at each beat what is due is answered.
        var due = [], landed = [], began = [];
        EK.get = function (path, o) {
          if (/runs$/.test(path)) return new Promise(function () {});
          if (/status/.test(path)) { asked += 1; began.push(now); }
          var n = asked;
          return new Promise(function (yes, no) {
            due.push({at: now + 35000, go: function () { yes(/status/.test(path) ? {run: "r1", phase: "search", rounds: {}, n: n} : /combinations/.test(path) ? {rows: [], counts: {}, measures: [], settings: [], start: {}} : null); }});
            o.signal.addEventListener("abort", function () { no(new Error("aborted")); });
          });
        };
        for (var i = 0; i < 100; i++) {
          due.filter(function (d) { return d.at <= now + 2500; }).forEach(function (d) { d.go(); }); due = due.filter(function (d) { return d.at > now + 2500; });
          await settle(); if (S.st.status.n !== landed[landed.length - 1]) landed.push(S.st.status.n);
          await beat(2500);
        }
        var slow = landed.length; began = []; S.st.asks = null;
        EK.get = function (path) { if (/status/.test(path)) began.push(now); return new Promise(function () {}); };
        var start = now; for (i = 0; i < 400; i++) await beat(2500);
        var waits = began.slice(1).map(function (t, k) { return (t - began[k]) / 1000; });
        EK.get = function (path) { return Promise.resolve(/status/.test(path) ? {run: "r1", phase: "search", rounds: {}, n: 1} : null); };
        await beat(240000); await beat(2500); began = [];
        EK.get = function (path) { if (/status/.test(path)) began.push(now); return new Promise(function () {}); };
        await beat(2500); await beat(27500); await beat(2500);
        process.stdout.write(JSON.stringify([slow, waits, began.length]));
      }
      go();""")
    assert out[0] >= 4, "in 250 s, after the first that was given up; with the results it takes 70 s"
    assert out[1][:5] == [30, 60, 120, 240, 240], "and never longer"
    assert out[2] == 2, "one that answers soon: 30 s again"


def test_a_clock_that_is_set_back_stops_neither_the_polls_nor_the_runs():
    out = _study(BEAT, """
      var clock = 1e12; Date.now = function () { return clock; };
      async function go() {
        var seen = [];
        await beat(2500); seen.push(asked); clock -= 3600e3; await beat(2500); await beat(2500); seen.push(asked);
        S.st.status.phase = "done"; S.st.rowsOwed = true; S.st.rowsAt = now + 1e6; await beat(2500); seen.push(S.st.rowsOwed);
        process.stdout.write(JSON.stringify(seen));
      }
      go();""")
    assert out == [1, 3, True]
    assert "Date.now" not in STUDY_PAGE.replace(_page_function(STUDY_PAGE, "whenStopped"), ""), "every time of the polls is the page's own"


def test_a_poll_or_a_drawing_that_throws_never_stops_the_polls_nor_the_runs():
    out = _study(BEAT, """
      console.error = function () {};
      async function go() {
        var seen = [];
        EK.studyPath = (function (path) { return function (slug, rest) { if (throws && !rest) throw new Error("at once"); return path(slug, rest); }; })(EK.studyPath);
        var throws = true;
        S.beat(); await settle(); seen.push(asked, runs);
        throws = false;
        document.getElementById = function (id) { if (id === "strip-slot") { updates += 1; throw new Error("while it draws"); } return null; };
        await beat(2500); seen.push(asked, runs, updates);
        await beat(2500); seen.push(asked, runs, updates);
        process.stdout.write(JSON.stringify(seen));
      }
      go();""")
    assert out == [0, 1, 1, 2, 1, 2, 3, 2]


def test_combinations_asked_for_alone_land_only_on_the_page_that_asked():
    out = _study("""
      var answers = [], here = true, doc = {rows: [], counts: {}, measures: [], settings: [], start: {}};
      EK.isCurrent = function () { return here; };
      EK.get = function () { return new Promise(function (yes) { answers.push(yes); }); };
      function settle() { return new Promise(function (r) { setTimeout(r, 2); }); }
      function start() { study({status: {phase: "done"}}); Object.assign(S.st, {gen: 1, rowsOwed: true, rowsAt: 0, runsAt: 1e15, table: S.newTable({})}); S.beat(); return S.st; }
      async function go() {
        var seen = [], st = start(); answers.pop()(doc); await settle(); seen.push(!!st.combos);
        st = start(); here = false; answers.pop()(doc); await settle(); seen.push(!!st.combos); here = true;
        st = start(); study({status: {phase: "done"}}); answers.pop()(doc); await settle(); seen.push(!!st.combos, !!S.st.combos);
        process.stdout.write(JSON.stringify(seen));
      }
      go();""")
    assert out == [True, False, False, False]


def test_a_kind_of_case_the_server_does_not_know_still_opens_its_drawers():
    """`?group=` of another run: the documents are the kind's that the server shows instead. A drawer waits only for the kind
    that was pressed and is on its way."""
    out = _study("""
      var asked = [], doc = {rows: [{id: "c4", n: 4}], counts: {}, measures: [], settings: [], start: {}};
      study(); S.st.gen = 1; S.st.group = "unknown"; S.st.table = S.newTable({});
      EK.get = function (path) { asked.push(path); return /status/.test(path) ? Promise.resolve({run: "r1", phase: "search", rounds: {}, group: {name: "a"}}) : /combinations/.test(path) ? Promise.resolve(doc) : /tries[/]/.test(path) ? new Promise(function () {}) : Promise.resolve(null); };
      function details() { return asked.filter(function (p) { return /tries[/]/.test(p); }).length; }
      EK.openDrawer = function () {}; S.openIs = function () {};
      S.load(true).then(function () {
        S.comboDrawer("c4"); var opens = details();
        S.st.group = "b"; S.comboDrawer("c4");
        process.stdout.write(JSON.stringify([opens, details()]));
      });""")
    assert out == [1, 1]


def test_a_number_asked_for_of_a_run_without_combinations_is_let_go():
    out = _study("""
      study(); S.st.table = S.newTable({n: "4"}); S.st.toOpen = 4;
      var said = [], owed = true;
      EK.toast = function (k, text) { said.push(text); };
      EK.get = function (path) { return /status/.test(path) ? Promise.resolve({run: "r1", phase: "queued", rounds: {}}) : /combinations/.test(path) ? Promise.reject({status: owed ? 500 : 409}) : Promise.resolve(null); };
      S.load().then(function () { var kept = [S.st.toOpen, S.st.table.open]; owed = false; return S.load().then(function () { process.stdout.write(JSON.stringify([kept, S.st.toOpen, S.st.table.open, S.tableKeys(), said])); }); });""")
    assert out == [[4, 4], None, None, {}, []]


def test_the_runs_are_asked_for_one_at_a_time_and_given_up_as_a_poll_is():
    """With everything hung at most one request of the runs is out (a browser has six connections per host), given up after the
    poll's own times; once the server is back the polls land, and the runs. The end of a run lets the one that is out go."""
    out = _study(BEAT, """
      async function go() {
        var open = [], most = 0, began = [], list = [], hung = true, get = EK.get;
        EK.get = function (path, o) {
          if (!/runs$/.test(path)) return hung ? new Promise(function (yes, no) { o.signal.addEventListener("abort", function () { no(new Error("aborted")); }); }) : get(path, o);
          if (hung) open.push(o.signal);
          began.push(now);
          most = Math.max(most, open.filter(function (s) { return !s.aborted; }).length);
          return hung ? new Promise(function (yes, no) { o.signal.addEventListener("abort", function () { no(new Error("aborted")); }); }) : Promise.resolve({runs: list});
        };
        for (var i = 0; i < 200; i++) await beat(2500);
        var waits = began.slice(1).map(function (t, k) { return (t - began[k]) / 1000; });
        hung = false; list = [{id: "r1", line: "back"}];
        for (i = 0; i < 200; i++) await beat(2500);
        var back = [S.st.status.n > 1, S.st.doc.runs[0].line];
        // It answers at once again: every beat that is due asks, and none is out.
        began = []; await beat(2500); await beat(2500); var soon = began.length;
        hung = true; await beat(2500); began = [];
        S.st.status.phase = "done"; await beat(2500); var held = began.length;
        S.watchRuns(true); await settle();
        process.stdout.write(JSON.stringify({most: most, waits: waits.slice(0, 4), back: back, soon: soon, held: held, anew: [began.length, open.filter(function (s) { return !s.aborted; }).length]}));
      }
      go();""")
    assert out["most"] == 1 and out["waits"] == [30, 60, 120, 240], out
    assert out["back"] == [True, "back"] and out["soon"] == 2 and out["held"] == 0 and out["anew"] == [1, 1], out
    assert "watchRuns(true)" in _page_function(STUDY_PAGE, "update"), "the list of before the end is no answer"
    assert "Date.now" not in _page_function(STUDY_PAGE, "askOf")


def test_a_kind_of_case_that_could_not_be_read_goes_back_to_the_one_that_is_shown():
    out = _study("""
      study({status: {group: {name: "a", order: ["a", "b", "c"]}}});
      var said = [], answers = [], chips = {innerHTML: "", contains: function () { return false; }};
      history = {replaceState: function (a, b, url) { said.push(/group=([^&]*)/.exec(url) ? /group=([^&]*)/.exec(url)[1] : ""); }};
      EK.toast = function (kind, text) { said.push(kind + ": " + text); };
      document.getElementById = function (id) { return id === "group-slot" ? chips : null; };
      S.st.table = S.newTable({}); S.st.groupLanded = ""; S.st.group = "";
      EK.get = function (path) { return /status/.test(path) ? new Promise(function (yes, no) { answers.push({yes: yes, no: no}); }) : Promise.resolve(null); };
      function settle() { return new Promise(function (r) { setTimeout(r, 2); }); }
      function press(name) { S.showKind(name); }
      async function go() {
        press("b"); answers.shift().no(new Error("no")); await settle();
        var back = [S.st.group, /class="btn btn-primary[^>]*data-arg="a"/.test(chips.innerHTML), said.splice(0)];
        // Two presses: the first that fails leaves the second.
        press("b"); press("c"); answers.shift().no(new Error("no")); await settle(); var two = [S.st.group, said.splice(0).filter(function (t) { return /error/.test(t); })];
        answers.shift().no(new Error("no")); await settle(); two.push(S.st.group); said = [];
        // Two quick ones on one kind: the load of the first is given up, which says nothing of the second.
        press("b"); press("b"); answers.shift().no(new Error("aborted")); await settle(); var same = [S.st.group, said.splice(0).filter(function (t) { return /error/.test(t); })];
        answers.shift().no(new Error("no")); await settle(); same.push(S.st.group, said.filter(function (t) { return /error/.test(t); }).length);
        process.stdout.write(JSON.stringify({back: back, two: two, same: same}));
      }
      go();""")
    assert out["back"] == ["", True, ["b", "", "error: The kind of case b could not be read"]], out
    assert out["two"] == ["c", [], ""], out
    assert out["same"] == ["b", [], "", 1], out


def test_a_press_on_a_kind_of_case_is_given_up_as_a_poll_is():
    """Its load takes the place of the poll that is out, a second press that of the first, the polls wait for it, and what
    has not answered in 30 s lets its requests go and is said."""
    out = _study(BEAT, """
      study({status: {phase: "search", group: {name: "a", order: ["a", "b", "c"]}}});
      S.st.table = S.newTable({}); S.st.groupLanded = ""; S.st.group = "";
      var said = [], open = [];
      history = {replaceState: function () {}}; EK.toast = function (kind, text) { said.push(text); };
      EK.get = function (path, o) {
        open.push({path: path, signal: o && o.signal});
        return new Promise(function (yes, no) { if (o && o.signal) o.signal.addEventListener("abort", function () { no(new Error("aborted")); }); });
      };
      function live(of) { return open.filter(function (x) { return x.path.indexOf(of) >= 0 && x.signal && !x.signal.aborted; }).length; }
      async function go() {
        S.st.runsAt = 1e15; now += 2500; S.beat(); await settle();
        var poll = open.slice(), seen = {};
        S.showKind("b"); seen.b = live("group=b"); seen.poll = poll.length && poll.every(function (x) { return x.signal.aborted; });
        S.showKind("c"); await settle(); seen.two = [live("group=b"), live("group=c")];
        var n = open.length; now += 2500; S.beat(); await settle(); seen.waits = open.length === n;
        now += 30000; S.beat(); await settle(); seen.over = [live("group=c"), S.st.group, said];
        process.stdout.write(JSON.stringify(seen));
      }
      go();""")
    assert out == {"b": 4, "poll": True, "two": [0, 4], "waits": True, "over": [0, "", ["The kind of case c could not be read"]]}, out
    assert "showKind(el.getAttribute" in STUDY_PAGE


def test_the_plan_bar_of_a_trade_off_promises_no_final_check():
    """As `Plan.summary`: the check's time is kept for checking a point, and no point is checked yet."""
    plan = {key: value for key, value in PLAN.items() if key != "window"}
    traded = {"study": {"goal": {"measures": [{"kpi": "a"}, {"kpi": "b"}]}}}
    one = {"study": {"goal": {"levels": [{"kpi": "a"}]}}}
    said = [_plan_block(traded, plan), _plan_block(traded, plan, phone=True), _plan_block(traded, plan, aria=True),
            _plan_block(traded, {**plan, "final_check_s": 0, "test_cases": 0}),
            _plan_block(traded, {**plan, "final_check_s": 0, "test_cases": 0}, aria=True)]
    assert "Kept for a check · 2 held back · 1 min (no point is checked yet)" in said[0], said[0]
    assert "Kept for a check (no point is checked yet)" in said[1], said[1]
    assert "of search, 17 min, then 1 min kept for a check (no point is checked yet); done around " in said[2], said[2]
    assert "No point can be checked" in said[3] and "No point can be checked" not in said[0]
    assert "of search, 17 min, and no point can be checked; done around " in said[4], said[4]
    assert "inal check" not in " ".join(said)
    assert "Final check · 2 held back · 1 min" in _plan_block(one, plan)
    assert "of search, 17 min, then the final check, 1 min; done around " in _plan_block(one, plan, aria=True)
    assert "No final check" in _plan_block(one, {**plan, "final_check_s": 0})


def test_setup_says_a_trade_off_goal_in_words():
    parts = "\n".join(_page_function(SETUP_PAGE, name) for name in ("kpiLabel", "kpiDirection", "levels", "goalSummary"))
    out = _node(parts, """
      var st = {h: {kpis: {dph: {label: "Deliveries per hour"}, cost: {label: "PyVRP's cost"}, wait: {label: "Waiting"}}}};
      var doc = {cases: {training: ["a", "b"], test: ["c"]}, kpis: {}, goal: {}};
      function study() { return doc; }
      var none = goalSummary();
      doc.goal = {measures: [{kpi: "dph"}, {kpi: "wait"}], levels: []};
      var two = goalSummary();
      doc.goal = {measures: [{kpi: "dph"}, {kpi: "cost"}, {kpi: "wait"}]};
      process.stdout.write(JSON.stringify({none: none, two: two, three: goalSummary()}));""")
    assert out["none"]["value"] == "No goal yet"
    assert out["two"] == {"kicker": "Goal", "act": "goal", "value": "A trade-off between deliveries per hour and waiting",
                          "sub": "On the 2 study cases; 1 more held back, and not run."}
    assert out["three"]["value"] == "A trade-off between deliveries per hour, PyVRP's cost and waiting"


def test_a_card_of_a_trade_off_names_no_one_way_and_no_best():
    """The measures of a trade-off have ways of their own: "on cost and speed (lower)" would be of neither."""
    goal = '{says: "cost and speed", label: "Cost and speed", direction: "lower", tradeoff: true}'
    out = _node("var goal = " + goal + """, run = {slug: "t", name: "T", kind: "running", phase: "search", rounds: {done: 1, planned: 4}, goal: goal};
      var live = EK.cardOf(run), found = EK.cardOf(Object.assign({}, run, {tradeoff_says: "5 combinations on the trade-off"}));
      var stopped = EK.cardOf({slug: "t", name: "T", kind: "stopped", phase: "stopped", rounds: {done: 2, planned: 4}, goal: goal,
                               tradeoff_says: "1 combination on the trade-off"});
      var one = EK.cardOf(Object.assign({}, run, {goal: {says: "cost", direction: "lower"}}));
      process.stdout.write(JSON.stringify({on: EK.goalWords(goal), answer: EK.answerWords({decision: "skipped", goal: goal, what: "settings"}),
        live: live.head, found: found.head, sub: found.sub, stopped: stopped.head, one: one.head}));""")
    assert out == {"on": " on cost and speed", "live": "Nothing on the trade-off yet",
                   "found": "5 combinations on the trade-off so far", "sub": "Not checked yet",
                   "stopped": "1 combination on the trade-off", "one": "Nothing better yet",
                   "answer": {"head": "No point of the trade-off has been checked", "sub": "Keep today’s settings for now."}}


def test_the_study_page_of_a_trade_off_names_the_measure_of_a_figure_and_no_best():
    views = (STATIC / "js" / "pages" / "study-views.js").read_text(encoding="utf-8")
    out = _node(*(_page_function(views, name) for name in ("trades", "searchFigure", "searchChange")), """
      var goal = {says: "cost and speed", first: "cost", direction: "lower", tradeoff: true};
      S.goalOf = function () { return goal; };
      var said = [trades(), searchChange(4.8)];
      goal = {says: "cost", direction: "lower"};
      process.stdout.write(JSON.stringify(said.concat([trades(), searchChange(4.8)])));""")
    assert out == [True, "4.8 % lower cost (not checked)", False, "4.8 % lower (not checked)"]
    head = _node(_page_function(STUDY_PAGE, "trades"), _page_function(STUDY_PAGE, "tradeHead"), """
      S.goalOf = function () { return {says: "cost and speed", first: "cost", direction: "lower", tradeoff: true}; };
      process.stdout.write(JSON.stringify(tradeHead()));""")
    assert head == "A trade-off between cost and speed"
    strip = _strip_branches(STUDY_PAGE)
    assert strip.count("head: trades() ? tradeHead() : best") == 1 and "head: notCompared || (trades() ? tradeHead() : best)" in strip, \
        "searching and stopped"
    assert "trades() && (s.best || {}).line ? s.best.line : " in strip, "a stopped trade-off says what is on it"
    assert "if (trades()) return null;" in _page_function(STUDY_PAGE, "bestRead"), "no one best of a trade-off"
    assert "!s.group && !unpicked()" in _page_function(STUDY_PAGE, "nextSteps"), "no result to start a study from"
    rows = _page_function(STUDY_PAGE, "changedRows")
    assert rows.index('if (!ch.length && unpicked()) return { markup: "" };') < rows.index("No changes."), \
        "nothing changed is a claim about a result"
    plots = (STATIC / "js" / "plots.js").read_text(encoding="utf-8")
    assert '(o.of ? "up by its change in " + o.of : "up by how much "' in plots
    assert STUDY_PAGE.count("of: (S.goalOf() || {}).first") == 1, "a setting's panel"


def test_a_side_of_compare_that_is_a_pick_heads_with_the_pick_s_own_words():
    """Task 4 of plan v2-1d: a side whose check is a pick (known by `numbers_from.role`, or by `pick`; never by
    `measures`) heads with its place among the picks and its decision, "Pick 2 of 3: Use", never the one-measure
    headline ("4.20 % better on total"), whose measure is not what a pick is judged on. A one-measure side keeps its words.
    Made up: pick 2 of the run, its place 2 of 3."""
    pick = json.dumps({"state": "confirmed", "decision": "use", "chance": 0.996, "chance_words": "99.6 %", "n": 4,
                       "mean": 4.2, "line": "Use: total gains at least 1.1 %, items picked loses at most 0.4 %.",
                       "numbers_from": {"measure": 1, "kpi": "total", "role": "must_gain", "allowed": None,
                                        "unit": "percent"},
                       "pick": 2, "picks": {"allowed": 3, "left": 1, "used": [{"n": 1, "ordinal": 1, "decision": "keep"},
                                                                              {"n": 2, "ordinal": 2, "decision": "use"}]}})
    out = _node(_page_function(COMPARE_PAGE, "sideKind"), _page_function(COMPARE_PAGE, "checked"),
                _page_function(COMPARE_PAGE, "answer"), f"""
      var f = {pick}, goal = {{ says: "total and items picked", direction: "lower", tradeoff: true }};
      var side = function (g) {{ return {{ final: Object.assign({{}}, f, g), what: "settings", goal: goal }}; }};
      var byPick = Object.assign({{}}, f, {{ numbers_from: {{ measure: 1, kpi: "total", unit: "percent" }} }});
      var torn = Object.assign({{}}, f, {{ picks: null }});
      process.stdout.write(JSON.stringify({{
        use: answer(side({{}})), keep: answer(side({{ decision: "keep", state: "unclear" }})),
        worse: answer(side({{ decision: "worse", state: "worse" }})),
        same: answer(side({{ decision: "keep", state: "same", chance: null, chance_words: "", mean: null,
                            line: "No run told the new settings from today’s." }})),
        by_pick: answer({{ final: byPick, what: "settings", goal: goal }})[1],
        torn: answer({{ final: torn, what: "settings", goal: goal }})[1],
        one: answer({{ final: {{ state: "confirmed", decision: "use", mean: 4.2, chance: 0.99, n: 4, posterior: true }},
                      what: "settings", goal: {{ says: "tour length", direction: "lower" }} }})[1] }}));""")
    assert out["use"] == ["use", "Pick 2 of 3: Use", "Least sure measure: total, 99.6 % chance that it gains · 4 held-back cases"]
    assert out["keep"][:2] == ["keep", "Pick 2 of 3: Keep"] and out["worse"][:2] == ["worse", "Pick 2 of 3: Worse"]
    assert out["same"] == ["keep", "Pick 2 of 3: Keep", "No run told the new settings from today’s."]
    assert out["by_pick"] == "Pick 2 of 3: Use", "known by `pick` too"
    assert out["torn"] == "The pick: Use", "picks.json torn: no place said, no number made up"
    assert "%" not in "".join(out["use"][:2]) and "lower" not in out["use"][1]
    assert out["one"] == "4.20 % better on tour length (lower)", "a one-measure side keeps master's headline"


def test_compare_never_says_better_of_two_picks_read_on_different_measures():
    """Final review I3: each pick's range is of its own read-on measure (`numbers_from.kpi`); two picks read on
    different measures (or one whose measure is unknown) are not ranked by their ranges: each side's answer, and read
    each below. Two picks on the same measure, and two one-measure sides, as before. Made up."""
    out = _node(*(_page_function(COMPARE_PAGE, name) for name in ("sideKind", "checked", "answer", "overlap", "verdictHead")), """
      var goal = {says: "total and items picked", direction: "lower", tradeoff: true};
      function pick(kpi, decision, range) {
        return {goal: goal, what: "settings", final: {state: "confirmed", decision: decision, mean: (range[0] + range[1]) / 2, range_pct: range,
          range_name: "99 % range", pick: 1, numbers_from: Object.assign({measure: 1, role: "must_gain"}, kpi ? {kpi: kpi} : {})}};
      }
      function one(decision, range) {
        return {goal: {says: "total", direction: "lower"}, what: "settings", final: {state: "confirmed", decision: decision, mean: (range[0] + range[1]) / 2, range90: range}};
      }
      function head(a, b) { return verdictHead({same_goal: true, a: a, b: b}); }
      process.stdout.write(JSON.stringify({
        apart: head(pick("total", "use", [5, 8]), pick("picked", "use", [1, 2])),
        overlapping: head(pick("total", "use", [1, 4]), pick("picked", "use", [2, 5])),
        unknown: head(pick("total", "use", [5, 8]), pick(null, "keep", [1, 2])),
        same: head(pick("total", "use", [5, 8]), pick("total", "use", [1, 2])),
        ones: head(one("use", [5, 8]), one("use", [1, 2]))}));""")
    for key in ("apart", "overlapping", "unknown"):
        said = " ".join(out[key])
        assert "did better" not in said and "About the same" not in said and "overlap" not in said, (key, said)
        assert out[key][2] == "Each pick is read on its own measure: read each side below.", key
    assert out["apart"][1] == "A says use it, B says use it" and out["unknown"][1] == "A says use it, B says keep"
    assert out["same"][1] == "A did better" and out["ones"][1] == "A did better", "one measure each: as before"


def test_a_starting_trade_off_that_checks_its_own_first_pick_says_the_final_check():
    """Task 4 of plan v2-1d: a study with `pick: bend` or `pick: levels` plans its first pick's check as a final check
    (`progress._Now.plans_check`: a planned check on the timeline). Its starting line says it as a one-measure study's
    says its final check; one that waits for a pick (`pick: wait`, the default) plans none and says none."""
    out = _study("""
      var goal = {says: "cost and speed", first: "cost", direction: "lower", tradeoff: true};
      var round0 = {round: 0, start_s: 0, end_s: 600, state: "running", runs_done: null, runs_planned: null};
      var check = {check: true, start_s: 3000, end_s: 3600, state: "planned", runs_done: null, runs_planned: null};
      function then(o) {
        study({status: Object.assign({phase: "starting", goal: goal, rounds: {done: 0, planned: 4}, now: "Getting ready."}, o)});
        return S.strip().reads[0].sub;
      }
      process.stdout.write(JSON.stringify({
        bend: then({timeline: [round0, check]}), wait: then({timeline: [round0]}),
        unplanned: then({timeline: [round0, check], rounds: {done: 0}}), none: then({timeline: []}),
        one: then({goal: {kpi: "length", says: "tour length", direction: "lower"}, timeline: [round0, check]}) }));""")
    assert out["bend"] == "Then the search, 4 rounds, and the final check"
    assert out["wait"] == "Then the search, 4 rounds" and out["none"] == "Then the search, 4 rounds"
    assert out["unplanned"] == "Then the search and the final check"
    assert out["one"] == "Then 4 rounds and the final check", "a one-measure study's line as on master"


def test_compare_says_that_a_trade_off_has_no_checked_point():
    out = _node(*(_page_function(COMPARE_PAGE, name) for name in ("sideKind", "checked", "answer", "overlap", "goalText",
                                                                  "verdictHead")), """
      var t = {goal: {says: "cost and speed", direction: "lower", tradeoff: true}, final: {state: "skipped"}, what: "settings"};
      var one = {goal: {says: "cost", direction: "lower"}, final: {state: "missing"}, improvement_pct: null};
      process.stdout.write(JSON.stringify([answer(t), goalText(t.goal), goalText(one.goal),
        verdictHead({same_goal: true, a: t, b: t})[2], verdictHead({same_goal: true, a: t, b: one})[2],
        verdictHead({same_goal: true, a: one, b: one})[2]]));""")
    assert out == [["none", "No point of the trade-off has been checked", "Keep today’s settings for now."],
                   "Cost and speed: a trade-off", "Cost, lower", "No point of either trade-off has been checked.",
                   "The other number is on its own cases.", "Both numbers are on their own cases."]


# -- found by the review of the stack (2026-12-10) ---------------------------------------------------------------

def test_a_stopped_check_of_a_later_pick_keeps_the_standing_pick_on_the_card_and_the_strip():
    """Pick 1 says use and the check of pick 2 was stopped: Home's card said "Not checked yet" and the strip "Run the
    final check". Both keep the standing pick (`pick_stopped`, `jobs._pick_stands`) and name the check to finish."""
    card = _node("""process.stdout.write(JSON.stringify(EK.cardOf({slug: "t", name: "T", kind: "stopped", check_stopped: false,
      rounds: {done: 3, planned: 3}, tradeoff_says: "5 combinations on the trade-off",
      pick_stopped: {standing: 1, unfinished: 2, decision: "use"}})));""")
    assert (card["kicker"], card["head"], card["sub"]) == ("Check of pick 2 stopped", "Pick 1 stands: Use", "The runs so far are kept.")
    plain = _node("""process.stdout.write(JSON.stringify(EK.cardOf({slug: "t", name: "T", kind: "stopped", check_stopped: false,
      rounds: {done: 3, planned: 3}, tradeoff_says: "5 combinations on the trade-off"})));""")
    assert (plain["head"], plain["sub"]) == ("5 combinations on the trade-off", "Not checked yet"), "a stop of the search: as before"
    out = _study("""
      var goal = {says: "cost and speed", first: "cost", direction: "lower", tradeoff: true};
      function strip(o) {
        study({status: Object.assign({phase: "stopped", goal: goal, can_check: true, best: {line: "The search found 5 combinations."}}, o)});
        var x = S.strip();
        return [x.word, x.sub, x.acts.map(function (a) { return a.text; })];
      }
      process.stdout.write(JSON.stringify({
        stood: strip({pick_stopped: {standing: 1, unfinished: 2, decision: "use", line: "Use: cost gains at least 5.8 %."}}),
        torn: strip({pick_stopped: {standing: 1, unfinished: 2, decision: "keep", line: null}}),
        plain: strip({}) }));""")
    assert out["stood"] == ["Check of pick 2 stopped", "Pick 1 stands. Use: cost gains at least 5.8 %.", ["Finish the check of pick 2"]]
    assert out["torn"][1] == "Pick 1 stands. Keep."
    assert out["plain"] == ["Stopped by you", "The search found 5 combinations.", ["Run the final check"]], "as before"


def test_compare_draws_a_pick_s_own_range_and_never_calls_it_one_case():
    """A pick checked on several held-back cases was said to be "One case: a number, no range." because its side came
    without `range_pct`. With it the range is drawn under its own name; a pick without one says why."""
    out = _node(_page_function(COMPARE_PAGE, "sideKind"), _page_function(COMPARE_PAGE, "checked"),
                _page_function(COMPARE_PAGE, "rangeOf"), """
      var f = {state: "confirmed", decision: "use", mean: 0.2, n: 3, range90: [-0.2, 0.5],
               numbers_from: {measure: 2, kpi: "picked", role: "may_lose", unit: "percent"}};
      function said(g) { return String(rangeOf({final: Object.assign({}, f, g), what: "settings", goal: {tradeoff: true}}, 200)); }
      process.stdout.write(JSON.stringify({
        ranged: said({range_pct: [-1.1, 1.4], range_name: "99.4 % sure of each end"}), signs: said({by_signs: true}),
        tied: said({by_signs: true, tied: true}), units: said({mean: 0.2}),
        one: String(rangeOf({final: {state: "single", decision: "single", mean: 1.2, n: 1}, what: "settings", goal: {}}, 200)) }));""")
    assert "Likely between 1.1 % worse and 1.4 % better (99.4 % sure of each end)" in out["ranged"]
    assert "No range: read by the signs of its held-back cases." in out["signs"]
    assert "No range: the same on every held-back case, read by the signs." in out["tied"]
    assert "No range: this measure is compared in its own units." in out["units"]
    for key in ("ranged", "signs", "tied", "units"):
        assert "One case" not in out[key], key
    assert "One case: a number, no range." in out["one"], "one held-back case of a one-measure study: as before"
