/* evolvekit app: the Study page's Overview, a card per question.
   While it runs: the best so far over time, what runs right now, the runs that
   failed, the AI so far. With an answer: what changes, the held-back cases,
   every measure on them, how the search got there. Then what next; on a run per
   kind of case, every kind's own verdict first. Each card is a slot: a poll
   redraws the ones that changed. Every figure and sentence is a key of the
   status, the results or the tries document (docs/app.md). */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  /** Whether what is shown is over: the run, or, of a run per kind of case, the kind (the run may go on with another). */
  function shownOver() { var g = S.st.status.group; return g ? g.phase === "done" : S.st.status.phase === "done"; }
  /** Whether what is shown goes on now. */
  function goesOn() { return S.isLive() && !shownOver(); }
  /** The decision of the final check shown, when it has one: use, keep, worse or single; else null. A bake-off's is its branches'. */
  function answer() {
    var f = S.finalOf(), d = f.decision || { confirmed: "use", unclear: "keep", same: "keep", worse: "worse", single: "single" }[f.state];
    return shownOver() && !S.isBakeoff() && ["use", "keep", "worse", "single"].indexOf(d) >= 0 ? d : null;
  }
  function results() { return S.resultsNow(); }
  /** A study that trades measures, of which no point has been checked: no one combination is its result. */
  function unpicked() { return !!(S.goalOf() || {}).tradeoff && !EK.isPick(S.finalOf()); }
  function goalDirection() { return (S.goalOf() || {}).direction; }
  /** The final check's figure, when it is the goal's own: null without one, and when it is another level's. */
  function checkedMean() {
    var f = S.finalOf(), from = results().numbers_from;
    return answer() && f.mean != null && !(from && from.level !== 1) ? f.mean : null;
  }
  function wide() { return window.innerWidth >= 1100; }

  function overview() {
    var kinds = S.slot("kinds", groupVerdicts()), next = S.slot("next", nextSteps());
    if (S.isBakeoff()) return html`${bakeoff()}${next}`;
    if (answer()) {
      var held = S.slot("held", heldCard()), measures = S.slot("measures", measuresCard());
      // A long list of changes has the measures beside it too, under the held-back cases.
      var long = String(held) && (results().changed || []).filter(function (c) { return c.changed; }).length > 8;
      return html`${kinds}<div class="ov-two${String(held) ? long ? " is-long" : "" : " is-alone"}">${S.slot("changes", whatChanges())}${long ? html`<div class="ov-side">${held}${measures}</div>` : held}</div>${long ? "" : measures}${S.slot("chart", chartCard())}${next}`;
    }
    var side = [S.slot("now", rightNow()), S.slot("failed", failedCard()), S.slot("ai", aiCard())].filter(String);
    var changes = S.st.status.phase === "done" ? S.slot("changes", whatChanges()) : "";
    return html`${kinds}<div class="ov-live${side.length ? "" : " is-alone"}">${S.slot("chart", chartCard(side.length))}${side.length ? html`<div class="ov-side">${side}</div>` : ""}</div>${changes}${next}`;
  }

  // ------------------------------------------------------------------ the chart
  /** How wide the chart is drawn: its card, less what stands beside it. */
  function chartWidth(beside, facts) {
    var panel = S.viewWidth();
    if (EK.isPhone()) return Math.max(260, panel - 34);
    if (!wide()) return panel - 42;
    return Math.round(facts ? panel - 42 - 268 : beside ? (panel - 20) * 2.1 / 3.1 - 42 : panel - 42);
  }
  /** Every combination over time with the best so far; once the final check decided, what it checked and found. */
  function chartCard(beside) {
    var title = shownOver() ? "How the search got there" : "Best so far, over time", empty = S.noTries();
    if (empty) return EK.card({ id: "chart", title: title }, empty);
    var s = S.st.status, t = S.triesNow(), r = results(), f = S.finalOf(), time = s.time || {}, phone = EK.isPhone(), d = answer(), live = goesOn(), goal = S.goalOf() || {};
    // Of a run per kind of case the end is the whole run's: the axis ends with the kind's own last segment, and says the end only where they are one.
    var eta = s.eta || {}, lastEnd = ((s.timeline || []).slice(-1)[0] || {}).end_s;
    if (s.group) eta = eta.at_s != null && eta.at_s <= lastEnd ? { words: eta.words, spread_s: eta.spread_s } : {};
    var mean = checkedMean(), range = EK.shownRange(f), checked = d && S.combo(r.best_id), near = d && r.near, use = d === "use", family = use && !!checked && !checked.base;
    var facts = d ? searchFacts(mean) : [], best = S.st.status.best || {};
    var o = { W: chartWidth(beside, facts.length), H: phone ? 226 : 300, phone: phone, live: live, decided: !!d, use: use, segments: s.timeline, now_s: time.now_s, last_s: live ? S.silentAt() : null, eta: eta,
      steps: best.steps, started: time.started, ended: time.ended, picks: S.picks(), family: family,
      bestWords: live && best.pct > 0 ? EK.change(best.pct, goal.direction).replace(/ (lower|higher)$/, "") + (phone ? "" : " · not checked yet") : "",
      checked: checked && !checked.base ? { id: checked.id, n: checked.n } : null, found: d && r.found ? "best found, round " + r.found.round : "",
      near: near ? { floor: near.floor_pct, words: "within " + near.within_pct.toFixed(1) + " % of the best" } : null,
      check: mean != null ? { mean: mean, range: range && range[1] != null ? [range[1], range[2]] : null, words: "check " + EK.change(mean, goal.direction) } : null };
    var p = EK.bestChart(t, o), say = sayLine(o.checked, family, !!o.check);
    S.plotPoints.push({ el: "tries", points: p.points });
    // A quick look higher than the line is no mistake: the question stands under the chart, on a phone beside its heading.
    var hollow = t.combinations.some(function (c) { return !c.base && !c.full && !c.failed && !c.excluded && !c.running; });
    var why = hollow ? html`<span class="chart-why">${phone ? "" : html`<span>Why is a higher dot not the best?</span> `}${S.openNote("higher-dot", "Why is a higher dot not the best?",
      "Hollow dots are quick looks on a few cases. Only a full look, on every study case, can become the best so far.")}</span>` : "";
    // Of a trade-off the chart plots the first measure, whose direction `goal.direction` is (`goal.says` is every measure's words).
    var says = goal.tradeoff && goal.first ? goal.first : goal.says;
    var sub = "% " + (goal.direction === "higher" ? "higher" : "lower") + (says ? " " + says : "") + " than today · cases it learned from" + (d ? "" : " · not checked");
    var drawn = html`<div class="chart-main">${say ? html`<p class="type-small ink-2">${say}</p>` : ""}${EK.raw(p.svg)}<div class="chart-foot">${EK.chartLegend(t, o)}${phone ? "" : why}</div></div>`;
    return EK.card({ id: "chart", title: title, sub: sub, side: phone ? why : "" }, facts.length ? html`<div class="chart-beside">${drawn}<dl class="chart-facts">${facts}</dl></div>` : drawn);
  }
  /** Beside the finished chart: when the best was found, how many came close, and the search's figure against the check's. */
  function searchFacts(mean) {
    var r = results(), dir = goalDirection(), out = [];
    function fact(label, value, of, sub) {
      out.push(html`<div class="chart-fact"><dt class="type-label">${label}</dt><dd><span class="fact-value">${value}${of ? html` <span class="of">${of}</span>` : ""}</span>${sub ? html`<span class="fact-sub">${sub}</span>` : ""}</dd></div>`);
    }
    if (r.found) fact("Best found", "Round " + r.found.round, "of " + r.found.of, String(r.found.line || "").replace(/^[^.]*\.\s*/, ""));
    if (r.near) {
      fact("Close to it", EK.int(r.near.count), r.near.count === 1 ? "other" : "others", html`within ${r.near.within_pct.toFixed(1)} %${r.near.within_pct > 0.1 ? ", what one run varies" : ""} ${r.near.count ? toTable("See them", "full", r.near.floor_pct) : ""} ${S.openNote("near", "What close to it means",
        r.near.line + (r.near.within_pct > 0.1 ? " " + r.near.within_pct.toFixed(1) + " % is what one run of a combination varies." : ""))}`);
    }
    if (mean != null && r.learned_pct != null) {
      var both = r.learned_pct > 0 && mean > 0 && EK.change(mean, dir) !== "the same";
      var figure = function (pct) { var words = EK.change(pct, dir); return both ? words.replace(/ (lower|higher)$/, "") : words; };
      out.push(html`<div class="chart-fact fact-pair"><dt>cases it learned from</dt><dd><span class="fact-value">${figure(r.learned_pct)} →</span></dd><dt>held-back cases</dt><dd><span class="fact-value">${figure(mean)}</span></dd></div>`);
    }
    return out;
  }
  /** What is marked on the chart, over it: the combination the final check checked (where the legend does not say it, `told`),
      and what is picked. */
  function sayLine(checked, family, told) {
    var picked = S.picks().length;
    return [!checked || (told && !family) ? "" : family ? "The checked combination and its family, back to the starting point." : "The checked combination is marked.",
      picked ? (picked > 1 ? "The picked combinations are ringed." : "The picked combination is ringed.") : ""].filter(Boolean).join(" ");
  }

  // ------------------------------------------------------------------ while it runs
  /** The runs going now, the longest first: which combination on which case, and how long of its time limit. */
  function rightNow() {
    var s = S.st.status, g = s.group, runs = s.in_flight || [], workers = (s.stage || {}).workers;
    if (!S.isLive() || (g && g.name !== g.current) || shownOver()) return "";
    var shown = runs.slice(0, 6);
    var body = shown.length ? html`<ul class="now-runs">${shown.map(function (x) {
      return html`<li class="now-run"><span>${x.n == null ? "starting point" : x.n} · ${String(x.case).replace(/\.[A-Za-z0-9]+$/, "")}</span><span class="now-time">${EK.clock(x.running_s)}${x.timeout_s ? " of " + EK.clock(x.timeout_s) : ""}</span>${EK.meter(x.running_s, x.timeout_s, { accent: true })}</li>`;
    })}</ul>${runs.length > shown.length ? html`<p class="type-small ink-2">and ${runs.length - shown.length} more</p>` : ""}<p class="card-note wide-only">Combination · case · minutes of the time limit</p>`
      : html`<p class="type-small ink-2">${s.writing ? "Writing changes" : "Nothing running"}</p>`;
    return EK.card({ id: "now", title: "Right now", sub: workers && shown.length ? EK.int(workers) + " at a time" : "" }, body);
  }
  /** A link to the combinations of a state, sorted by the goal; with `floor` to those whose goal's change is at least that. */
  function toTable(words, state, floor) { return EK.link(words, { href: S.linkTo({ view: "combinations", state: state }), attrs: { "data-act": "combinations", "data-arg": state, "data-floor": floor == null ? null : floor } }); }
  /** The search's failed runs by reason; *Which* goes to their combinations, and where none failed (each worked on its retry,
      or was left out) to The run. */
  function failedCard() {
    var runs = S.st.status.runs, rows = ((S.st.combos || {}).counts || {}).failed;
    return EK.card({ id: "failed", title: "Runs that failed", side: !runs || !runs.failed ? "" : rows ? toTable("Which", "failed") : EK.link("Which", { act: "view", arg: "run", arg2: "went-wrong" }) }, EK.failBar(runs));
  }
  /** What the AI spent so far, of its cap; a run without AI has none. */
  function aiCard() {
    var spent = S.spentNow();
    if (!spent) return "";
    var money = spent.usd != null, requests = spent.requests != null ? EK.plural(spent.requests, "request") : "", tokens = spent.tokens ? EK.plural(spent.tokens, "token") : "";
    return EK.card({ id: "ai", title: "AI so far", side: S.viewKeys().indexOf("ai") >= 0 ? EK.link("What it proposed", { act: "view", arg: "ai" }) : "" }, html`<p class="big-figure">${money ? html`<span>$${spent.usd.toFixed(2)}</span>${spent.cap_usd ? " of $" + spent.cap_usd.toFixed(2) : ""}`
      : html`<span>${EK.int(spent.requests)}</span> ${spent.requests === 1 ? "request" : "requests"}`}</p>${money ? EK.meter(spent.usd, spent.cap_usd) : ""}
      <p class="type-small ink-2">${[tokens, money ? requests : ""].filter(Boolean).join(" · ")}</p>`);
  }

  // ------------------------------------------------------------------ with an answer
  /** What changes: each changed setting on the range that was tried, the ones as today in a line. Nothing is recommended
      unless the verdict says use: otherwise the card is called what to keep ("Keep today’s settings") and its subhead
      says what the rows below are ("The point you picked (not proven, so not recommended)"). */
  function whatChanges() {
    var r = results(), use = answer() === "use", code = S.isCode(), notRun = !!S.finalOf().not_run;
    var picked = EK.isPick(S.finalOf());  // the changes are the standing pick's: a point a person picked, not a search's find
    if (!S.st.results || S.unread()) return "";
    var combo = r.best_id && !r.is_seed && S.combo(r.best_id), same = r.unchanged || [];
    var rows = changedRows(), listed = same.length > 6 ? same.slice(0, 5).join(", ") + " and " + (same.length - 5) + " more" : same.join(", ");
    var found = (r.changed || []).some(function (c) { return c.changed; });
    var today = (r.context || {}).compared_with ? " (" + r.context.compared_with + ")" : "";  // the strip's advice names it too
    var below = !found ? "Nothing to change" : (code ? "The change that came closest" : picked ? "The point you picked" : "What the search found") + " (not proven, so not recommended)";
    var keep = use ? "" : html`<div class="chg-keep"><p class="type-body strong">${below}</p>
      ${S.openNote("keep", "What to hand over", notRun ? "The search did not run, so there is nothing it found to show."
        : unpicked() ? "No point of the trade-off has been checked, so there is none to hand over."
        : (code ? "Keep today’s code" : "Hand over today’s settings") + today + "." + (!found ? "" : code ? " Below it is the change that came closest: not proven on held-back cases, so not recommended."
        : " Below them is " + (picked ? "the picked point" : "what the search found") + ": not proven on held-back cases, so not recommended."))}</div>`;
    var all = combo && !code ? EK.link("All settings of combination " + combo.n, { act: "details", arg: combo.id }) : "";
    var foot = listed && !code && !notRun || all ? html`<p class="chg-foot"><span>${listed && !code ? "As today: " + listed : ""}</span>${all}</p>` : "";
    var tracks = rows.tracks ? html`<span class="card-sub chg-key" aria-hidden="true"><i class="is-today"></i>today <i class="is-new"></i>new <span class="wide-only">· in its range tried</span></span>` : "";
    return EK.card({ id: "changes", cls: use ? "" : "is-found", title: (use ? "What changes" : EK.keepWords({ what: S.whatOf() })) + (S.perGroup() ? " · " + S.perGroup().group : ""), side: tracks },
      html`${keep}${rows.markup}${foot}`);
  }
  /** The changed settings as rows, `{markup, tracks (a range is drawn)}`; a sentence where nothing changed. */
  function changedRows() {
    var r = results(), ch = (r.changed || []).filter(function (c) { return c.changed; });
    if (S.isCode()) return { markup: codeChange(ch) };
    // A search that did not run found nothing and kept nothing as best (persona p5, J1).
    var notRun = !!S.finalOf().not_run;
    if (!ch.length && unpicked()) return { markup: "" };  // no one combination whose changes could be listed
    if (!ch.length) return { markup: html`<p class="type-body ink-2">${notRun ? "Nothing: the search did not run." : r.is_seed ? "Nothing: the starting point stayed the best." : "No changes."}</p>` };
    var tuned = (S.st.tries || {}).parameters || [];
    return { tracks: true, markup: html`<div class="chgs">${ch.map(function (c) {
      var p = tuned.filter(function (x) { return x.name === c.name; })[0] || {};
      return EK.trackRow(Object.assign({}, c, { log: !!p.log, note: S.openNote("set-" + c.name, "What is “" + (c.label || c.name) + "”?", c.help) }));
    })}</div>` };
  }
  /** A code study's: the change against today's code (its diff in lines, and Details for the diff itself). */
  function codeChange(ch) {
    var r = results();
    // A code study's search that did not run: nothing found, nothing stayed best (persona p5 fix round 1, I1).
    if (!ch.length) return html`<p class="type-body ink-2">${S.finalOf().not_run ? "Nothing: the search did not run." : r.is_seed ? "Nothing: today’s code stayed the best." : "No change to the code."}</p>`;
    var c = ch[0];
    return html`<div class="cases-wrap"><table class="changed-table"><thead><tr><th>Source</th><th>Today’s code</th><th>The change</th></tr></thead><tbody>
      <tr><td>${c.label || "The source"}</td><td class="mono">${c.old_text}</td><td class="new">${c.new_text}</td></tr></tbody></table></div>
      ${r.best_id && S.combo(r.best_id) ? html`<div class="actions">${EK.button("Show the change", { kind: "secondary", act: "details", arg: r.best_id })}</div>` : ""}`;
  }
  /** The measure the held-back rows are of: of a pick's check the one its answer is read on (`results().measure`), named,
      which need not be the trade-off's first; else the goal's, unnamed. */
  function heldMeasure() {
    var m = results().measure || {};
    return EK.isPick(S.finalOf()) && m.direction ? { direction: m.direction, label: m.label } : { direction: goalDirection() };
  }
  /** The held-back cases: the document's counts, and a bar per case from today. */
  function heldCard() {
    var r = results(), counts = r.held_back || {}, runs = (r.check || {}).runs_per_case, rows = (r.by_case || {}).held || [], panel = S.viewWidth();
    var of = heldMeasure();
    var line = counts.better == null ? "" : html`<p class="held-counts">${EK.int(counts.better)} of ${EK.int(counts.cases)} better${counts.worse ? html`, <span class="is-worse">${EK.int(counts.worse)} worse</span>` : ""}${
      counts.same ? ", " + EK.int(counts.same) + " the same" : ""}${counts.failed ? html`, <span class="is-worse">${EK.int(counts.failed)} failed</span>` : ""}</p>`;
    var bars = EK.caseBars(rows, { direction: of.direction, mean: checkedMean(), width: EK.isPhone() ? panel - 250 : wide() ? (panel - 20) * 5 / 12 - 290 : panel - 290 });
    return EK.card({ id: "held", title: "Held-back cases" + (of.label ? ", on " + EK.uncapital(of.label) : ""), sub: runs ? "mean of " + EK.plural(runs, "paired run") + " each" : "" }, String(line) || String(bars) ? html`${line}${bars}` : "");
  }
  /** Every measure on the held-back cases, the goal first; with goals to trade, one that moved against its direction says so. */
  function measuresCard() {
    // A pick's check has its own `measures` (each judged, with its role): the Trade-off tab shows them (project 4).
    if (EK.isPick(S.finalOf())) return "";
    var trade = S.viewKeys().indexOf("tradeoff") >= 0, phone = EK.isPhone();  // a phone has no room for the bars
    return EK.card({ id: "measures", title: phone ? "Every measure" : "Every measure, on the held-back cases", sub: phone ? "held-back cases" : "bar to the right: better than today" }, EK.measureBars((results().measures || []).map(function (m) {
      return trade && m.outcome === "worse" ? Object.assign({}, m, { link: { text: "See the trade-off", act: "view", arg: "tradeoff" } }) : m;
    })));
  }

  // ------------------------------------------------------------------ per kind of case, a bake-off, what next
  /** A per-group run's verdict, group by group: each group's mark, name, cases and its own line,
      verbatim (the verdict document's); the run's own line is the strip's. */
  function groupVerdicts() {
    var pg = S.perGroup();
    if (!pg || !(pg.groups || []).length) return "";
    return EK.card({ id: "kinds", title: "Per kind of case" }, html`<ul class="group-verdicts">${pg.groups.map(function (g) {
      var mark = EK.markOf({ kind: g.decision === "pending" || g.decision === "stopped" ? "running" : "finished", decision: g.decision });
      var cases = g.cases || {};
      return html`<li>${EK.verdictMark(mark, 28)}<div><p class="type-body"><strong>${g.name}</strong>
        <span class="ink-2"> · ${EK.plural(cases.training || 0, "case")} to learn from, ${cases.test || 0} held back</span></p>
        <p class="type-small">${EK.figures(g.line || "")}</p></div></li>`;
    })}</ul>
      ${(pg.rule || []).length && S.st.status.phase === "done" ? html`<div class="sub-section"><h3>Which cases get which settings</h3>${pg.rule.map(function (line) { return html`<p class="type-small">${line}</p>`; })}</div>` : ""}`);
  }
  /** A bake-off has no search: while it runs, what runs now; then that each branch has its own answer (the strip says each one's line). */
  function bakeoff() {
    var now = S.slot("now", rightNow()), done = S.st.status.phase === "done";
    var said = done ? html`<p class="type-body">Each branch’s own answer is on the page that shows them side by side.</p>` : String(now) ? "" : S.noTries();
    return html`${now}${S.slot("branches", EK.card({ id: "branches", title: "Branches" }, said))}`;
  }
  /** Under "Search … more" on a keep: what more search can do, and what it cannot. */
  var LONGER = "Searching longer can find a better combination. It does not make this answer firmer; for that, hold back more cases.";
  /** What next: first the hand-over where the strip has it (there the primary button), and on a keep the verdict's own advice
      (`final.next`), word for word, behind an (i): it is as long as all the rest. Then what else there is to do. */
  function nextSteps() {
    var s = S.st.status, out = [], advice = answer() === "keep" && S.finalOf().next;
    S.strip().acts.filter(function (a) { return a.act === "save-settings"; }).forEach(function (a) { out.push(EK.button(a.text, Object.assign({}, a, { kind: "secondary" }))); });
    var more = S.continueActs("Search " + EK.hours(S.continueHours()) + " more");
    more.forEach(function (a) { out.push(EK.button(a.text, a)); });
    // A per-group run has one result per group, so no one result to start from (`s.group`).
    // Nor has a trade-off, of which no point has been chosen.
    if ((s.phase === "done" || s.phase === "stopped") && !s.group && !unpicked()) out.push(EK.button("Start a new study from this", { kind: "secondary", act: "next" }));
    // Once on the screen: a run that stopped or failed has it in its strip (study-strip.js), a finished one here.
    if (S.isCode() && s.phase === "done") out.push(EK.button("Compare branches", { kind: "secondary", act: "branches" }));
    // A run per kind of case is compared group by group on its own page, never as one side of a compare.
    if (!s.group) out.push(EK.link("Compare with…", { href: "#/compare?a=" + EK.q(S.st.slug + "/" + S.st.run) }));
    if (!out.length || s.phase === "queued" || s.phase === "starting") return "";
    return html`<section class="next-row" aria-labelledby="next-title"><h2 id="next-title">What next</h2>${advice ? html`<p class="type-small">A firmer answer ${S.openNote("firmer", "How to get a firmer answer", advice)}</p>` : ""}<div class="actions">${out}</div>${more.length && answer() === "keep" ? html`<p class="type-small ink-2">${LONGER}</p>` : ""}</section>`;
  }

  Object.assign(S, { overview: overview });
})();
