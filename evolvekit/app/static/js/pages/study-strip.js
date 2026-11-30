/* evolvekit app: the Study page's status strip (a live region). It says the
   study's one answer right now and turns into the verdict once the final check
   decides. Whole on Overview (`statusStrip`), in one row on every other tab
   (`compactStrip`). */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  // ------------------------------------------------------------------ where the run is
  function cardState() {
    var s = S.st.status, d = S.decisionOf(), f = (S.st.results && S.st.results.final) || {};
    var kind = s.phase === "done" ? "finished" : s.phase === "queued" ? "queued" : s.phase === "failed" ? "failed" : s.phase === "stopped" ? "stopped" : "running";
    return { kind: kind, phase: s.phase, decision: d, rounds: s.rounds, continued: /again|on, with more time/.test(s.sentence || ""),
      check_stopped: d === "stopped" || (s.phase === "stopped" && f.state === "stopped"), what: S.whatOf() };
  }
  function branchCount() { return EK.plural(S.st.status.bakeoff_refs.length, "branch", "branches"); }
  function roundWord() {
    var r = S.st.status.rounds || {}, now = Math.min((r.done || 0) + 1, r.planned || 99);
    return r.planned ? "round " + now + " of " + r.planned : "round " + now;
  }
  function timeline() {
    var r = S.st.status.rounds || {}, s = S.st.status, ch = check();
    var o = { rounds: Math.max(1, r.planned || (r.done || 0) + 1), done: Math.min(r.done || 0, r.planned || 999) };
    if (s.phase === "search" || s.phase === "starting") o.running = (r.done || 0) + 1;
    if (s.phase === "queued") o.queued = true;
    if (s.phase === "failed") { o.running = (r.done || 0) + 1; o.failed = true; }
    if (s.phase === "stopped" && !ch) o.stoppedAt = (r.done || 0) + 1;
    if (s.phase === "check" || (ch && ch.pairs)) { o.done = o.rounds; if (ch) o.check = [ch.pairs, ch.planned || ch.pairs]; }
    return o;
  }
  function check() {
    var c = S.st.tries && S.st.tries.check;
    if (!c) return null;
    var planned = c.runs_per_case && S.heldCount() ? c.runs_per_case * S.heldCount() : null;
    return Object.assign({}, c, { planned: planned });
  }
  /** The best so far: one figure, the status document's (`verdict.best_so_far`), the very number
      `study status` prints; positive is better, and nothing is shown until it beats today. */
  function bestPct() {
    var b = (S.st.status.best || {}).pct;
    return b != null && b > 0 ? b : null;
  }
  /** That figure in `study status`'s words ("6.1 % lower tour length", the server's `says`), labelled as the chip labels it. */
  function bestSays() {
    var b = S.st.status.best || {}, goal = S.goalOf() || {};
    var says = b.says || EK.change(b.pct, goal.direction) + (goal.says ? " " + goal.says : "");
    return says + " on the cases it learned from";
  }
  /** What a stopped run per kind of case says under its strip: it starts again (D37). */
  var PER_GROUP_STOPPED = "A run per kind of case cannot carry on yet: start the study again.";
  /** The phases in which no run is live, so "Compare branches" is offered on a code study. */
  var BRANCHES_WHEN = ["done", "stopped", "failed"];
  function strip() {
    var s = S.st.status, d = S.decisionOf(), f = (S.st.results && S.st.results.final) || {}, keep = EK.keepWords({ what: S.whatOf() });
    var x = { tone: "panel", mark: "open", kickerTone: "accent", tag: "", right: "timeline", range: null, caption: "", acts: [], rule: false };
    var ch = check();
    var left = s.time && s.time.left ? s.time.left + " left" : "";
    if (s.phase === "queued") {
      Object.assign(x, { kicker: "Waiting in the queue", head: s.sentence ? s.sentence.replace(/^Waiting for '(.+)' to finish\.$/, "Starts after $1") : "Waits for its turn",
        sub: "It starts by itself. You can close this page.", caption: s.time && s.time.hours ? "About " + EK.hours(s.time.hours) + " once it starts" : "",
        acts: [{ text: "Remove from queue", kind: "secondary", act: "stop" }] });
    } else if (s.phase === "starting") {
      Object.assign(x, { kicker: "Starting", head: "Measuring " + keep.replace(/^Keep /, "").replace("today’s", "today’s"), sub: s.now || "Getting ready.",
        caption: S.isBakeoff() ? "Then " + branchCount() + " against it on the held-back cases, with no search"
          : (s.rounds || {}).planned ? "Then " + EK.plural(s.rounds.planned, "round") + " and the final check" : "Then the search and the final check", acts: [{ text: "Stop", kind: "secondary", act: "stop" }] });
    } else if (s.phase === "search") {
      var b = bestPct();
      Object.assign(x, { kicker: (cardState().continued ? "Searching again · " : "Searching · ") + roundWord(), head: b ? "Best so far: " + bestSays() : "Nothing better yet",
        tag: b ? "Not checked yet" : "", sub: searchSub(s, foundWords()),
        caption: EK.capital(roundWord()) + (s.time && s.time.finish_at ? " · done around " + s.time.finish_at : left ? " · " + left : ""),
        acts: [{ text: "Stop", kind: "secondary", act: "stop" }] });
    } else if (s.phase === "check") {
      Object.assign(x, { kicker: (S.isBakeoff() ? "Comparing branches" : "Final check") + (ch && ch.planned ? " · " + ch.pairs + " of " + ch.planned + " runs" : ""), head: "No answer yet",
        sub: S.isBakeoff() ? "Running the starting point and " + branchCount() + " on " + EK.plural(S.heldCount(), "held-back case") + "."
          : "Adding runs on " + EK.plural(S.heldCount(), "held-back case") + " while time remains.", right: ch && ch.mean != null ? "both" : "timeline",
        range: ch && ch.mean != null ? EK.shownRange(ch) || [ch.mean, null, null] : null, caption: "So far, on held-back cases",
        acts: [{ text: "Stop the check", kind: "quiet", act: "stop" }] });
    } else if (s.phase === "failed") {
      Object.assign(x, { mark: "error", kickerTone: "critical", kicker: "Stopped by an error",
        head: S.isBakeoff() ? "The branches were not compared" : "The study stopped in " + roundWord().replace(/ of \d+$/, ""),
        sub: String(s.error || "No reason recorded.").split("\n")[0].slice(0, 140),
        caption: S.isBakeoff() ? (s.time && s.time.used ? "Stopped at " + s.time.used : "") : EK.capital(roundWord()) + (s.time && s.time.used ? " · stopped at " + s.time.used : ""),
        acts: [s.can_resume ? { text: "Continue where it stopped", act: "resume" } : null, { text: "Start it again", kind: "secondary", act: "restart" }].filter(Boolean) });
    } else if (s.phase === "stopped" && !(f.state === "stopped")) {
      var b2 = bestPct();
      Object.assign(x, { kickerTone: "", kicker: "Stopped by you · " + roundWord().replace(/ of \d+$/, ""), head: b2 ? "Best so far: " + bestSays() : "Stopped before a better one",
        tag: b2 ? "Not checked yet" : "", sub: s.can_check ? "Check it, or carry on searching." : s.can_resume ? "Carry on searching when you like." : "Tries up to the stop are kept.",
        caption: EK.capital(roundWord()) + (s.time && s.time.used ? " · stopped at " + s.time.used : ""), stoppedAt: true,
        acts: [s.can_check ? { text: "Run the final check", act: "check" } : null, s.can_resume ? { text: "Carry on", kind: s.can_check ? "secondary" : "primary", act: "resume" } : null].filter(Boolean) });
    } else if (S.perGroup() && s.phase === "done") {
      // A run per kind of case: the run's own line and advice; each group's verdict is listed below.
      var pg = S.perGroup();
      Object.assign(x, { tone: pg.decision === "use" ? "accent" : "panel", mark: EK.markOf({ kind: "finished", decision: pg.decision }), kickerTone: "",
        kicker: "Per kind of case · " + EK.plural(pg.groups.length, "group"), head: pg.line || "No answer yet", sub: pg.advice || "",
        right: "", rule: true, acts: [{ text: "Copy", kind: "secondary", act: "copy-summary", label: "Copy a summary" }] });
    } else if (d === "use") {
      Object.assign(x, { tone: "accent", mark: "use", kickerTone: "", kicker: "Use it · final check on " + EK.plural(f.n || S.heldCount(), "case"), head: verdictHead(f),
        sub: verdictSub(f), right: "range",
        range: EK.shownRange(f) || [f.mean, null, null],
        // The chance in figures and the 90 % range, whose low end is the sentence's "at least" (decision 15);
        // a run written before A1 keeps its own caption.
        caption: f.range90 ? EK.rangeCaption({ decision: "use", chance: f.chance, range90: f.range90, posterior: f.posterior }) : "Likely range, on the final check", rule: true,
        acts: [S.hasExport("settings_json") ? { text: "Save settings file", act: "save-settings" } : null, { text: "Copy", kind: "secondary", act: "copy-summary", label: "Copy a summary" }].filter(Boolean) });
    } else if (d === "keep") {
      // "No difference in any run" (`state: same`): the verdict's line, and no band, range or chance.
      var same = f.state === "same";
      Object.assign(x, { mark: "keep", kickerTone: "", kicker: "Keep · final check on " + EK.plural(f.n || S.heldCount(), "held-back case"), head: verdictHead(f),
        sub: verdictSub(f), right: "range",
        range: !same ? EK.shownRange(f) : null,
        caption: same ? "" : S.isBakeoff() && !f.ci95 ? "Each branch’s answer is on the page that shows them side by side" : EK.rangeCaption({ decision: "keep", chance: f.chance, ci95: f.ci95, range90: f.range90, posterior: f.posterior, failed_more: f.failed_more }), rule: true,
        acts: [f.recheck ? { text: "Check with more runs", kind: "secondary", act: "recheck" } : null].filter(Boolean) });
    } else if (d === "worse") {
      Object.assign(x, { mark: "worse", kickerTone: "", kicker: "Worse · final check on " + EK.plural(f.n || S.heldCount(), "case"), head: verdictHead(f),
        sub: verdictSub(f), right: "range", range: EK.shownRange(f), caption: EK.rangeCaption({ decision: "worse", chance: f.chance, ci95: f.ci95, range90: f.range90, posterior: f.posterior }), rule: true,
        acts: [{ text: "Start a new study", kind: "secondary", act: "next" }] });
    } else if (d === "single") {
      Object.assign(x, { mark: "none", kickerTone: "", kicker: "Final check done · 1 held-back case", head: verdictHead(f),
        sub: verdictSub(f), right: "range", range: [f.mean, null, null], caption: "One case: a number, no range",
        acts: [{ text: "Hold back more cases", kind: "secondary", act: "next" }] });
    } else if (d === "skipped" && f.not_run) {
      // The search stopped before its first round (persona p5, J1): why, in plain words, and Continue first.
      Object.assign(x, { mark: "none", kickerTone: "warning", kicker: "The search did not run" + (s.time && s.time.used ? " · " + s.time.used : ""),
        head: verdictHead(f), sub: verdictSub(f), caption: "No round ran · no final check", stoppedAt: true,
        acts: S.continueActs("Continue for " + EK.hours(S.continueHours()) + " more").map(function (a, i) { return i === 0 ? Object.assign({}, a, { kind: "primary" }) : a; }) });
    } else if (d === "skipped") {
      Object.assign(x, { mark: "none", kickerTone: "", kicker: "Search done" + (s.time && s.time.used ? " · " + s.time.used : ""),
        head: verdictHead(f), sub: verdictSub(f),
        caption: EK.capital(roundWord()) + " · no final check", stoppedAt: true,
        acts: S.continueActs("Search for longer") });
    } else if (d === "stopped") {
      Object.assign(x, { kickerTone: "", kicker: "Final check stopped" + (ch && ch.planned ? " · " + ch.pairs + " of " + ch.planned + " runs" : ""), head: verdictHead(f),
        sub: verdictSub(f), right: ch && ch.mean != null ? "both" : "timeline",
        range: ch && ch.mean != null ? EK.shownRange(ch) || [ch.mean, null, null] : null, caption: "So far, on the final check",
        acts: [{ text: "Continue the check", act: "check" }] });
    } else {
      Object.assign(x, { mark: "none", kickerTone: "", kicker: "Finished", head: verdictHead(f), sub: verdictSub(f), acts: [] });
    }
    // Why a keep is still keep when every held-back case improved (persona p4, H2): under the line.
    if (s.phase === "done" && f.why_keep) x.why = f.why_keep;
    if (s.group && s.phase === "stopped") {
      // A run per kind of case cannot carry on, nor check again (D37): it starts again.
      x.sub = PER_GROUP_STOPPED;
      x.acts = [{ text: "Start it again", act: "restart" }];
    }
    if (S.isCode() && BRANCHES_WHEN.indexOf(s.phase) >= 0) {
      // A code study with no run live (done, stopped or failed): given branches can be checked
      // against its starting point (`jobs.start` refuses while a run is live, so only this gate moves).
      if (S.isBakeoff() && s.phase === "done") x.acts.push({ text: "See the branches side by side", kind: "secondary", act: "candidates" });
      x.acts.push({ text: "Compare branches", kind: "secondary", act: "branches" });
    }
    return x;
  }
  /** The searching strip's sentence: while the AI writes a round's changes, the status document's `now`
      ("Writing changes: 7 of 12."); else when the best so far was found, or what runs now. */
  function searchSub(s, found) {
    return s.writing ? s.now : found || s.now || s.sentence;
  }
  /** Facts said under a live run's strip, as the status document gives them: the AI's spend of its cap
      while it searches or checks, and while it searches, how many planned rounds its pace buys. They
      claim nothing about the result: that is the verdict's alone. */
  function liveFacts(s) {
    var out = [];
    if ((s.phase === "search" || s.phase === "check") && s.spent && s.spent.line) out.push(s.spent.line);
    if (s.phase === "search" && s.pace && s.pace.line) out.push(s.pace.line);
    return out;
  }
  /** When the shown run ran in its campaign's windows, on the window clock (`history_by_run`, persona
      p4, H3): "Ran in its windows: Sat 00:04 – Sun 09:27"; nothing for a run with no session kept. */
  function runFacts() {
    var line = ((S.st.doc.campaign || {}).history_by_run || {})[S.st.run];
    return line ? [line] : [];
  }
  /** The verdict in the results document's own words (design 3.4): its `line` is the headline and
      its `advice` the sentence under it, verbatim, so the page and the terminal say the same. */
  function verdictHead(f) { return f.line || "No answer yet"; }
  function verdictSub(f) { return f.advice || ""; }
  /** "Found 14 min ago, on the 10 study cases." for the best so far, from the tries. */
  function foundWords() {
    var t = S.st.tries, best = t && (t.best || []).slice(-1)[0];
    if (!best || best.id === t.base) return "";
    var ago = Math.max(0, t.now_h - best.h);
    return "Found " + (ago < 1 ? Math.max(1, Math.round(ago * 60)) + " min" : EK.hours(ago)) + " ago, on the " + EK.plural(t.cases.length, "study case") + ".";
  }

  // ------------------------------------------------------------------ the strip
  function statusStrip() {
    var x = strip(), acc = x.tone === "accent", phone = EK.isPhone();
    var tl = timeline();
    if (x.stoppedAt) tl.stoppedAt = (tl.done || 0) + 1;
    var w = phone ? Math.max(280, window.innerWidth - 64) : 440;
    var vis = x.right === "timeline" ? EK.runTimeline(Object.assign({ width: w }, tl))
      : x.right === "both" ? html`${EK.runTimeline(Object.assign({ width: w }, tl))}<div style="height:8px"></div>${EK.rangeStrip(x.range, { width: w })}`
      : x.range ? EK.rangeStrip(x.range, { width: w, onAccent: acc }) : "";
    var acts = x.acts.map(function (a) { return EK.button(a.text, Object.assign({ kind: "primary", onAccent: acc }, a)); });
    var rule = x.rule ? html`<p class="type-small strip-rule${acc ? "" : " ink-2"}">${S.st.results && S.st.results.final && S.st.results.final.posterior === false ? "The rule: use it at a 90 % chance or better, worst within 1 %." : "The rule: use it at a 95 % chance or better."} ${EK.link("Why", { act: "why", cls: acc ? "on-accent-link" : "" })}</p>` : "";
    var facts = liveFacts(S.st.status).concat(runFacts());
    var factLine = facts.length ? html`<div class="strip-facts${acc ? "" : " ink-2"}">${facts.map(function (f) { return html`<span>${f}</span>`; })}</div>` : "";
    return html`<section class="status-strip${acc ? " is-accent" : ""}" aria-label="Status" aria-live="polite" aria-atomic="true">
      <div class="strip-main">${EK.verdictMark(x.mark, phone ? 36 : 44, acc)}<div class="strip-words">
        <span class="type-label${x.kickerTone === "accent" && !acc ? " accent-ink" : x.kickerTone === "critical" ? " tone-critical" : ""}">${x.kicker}</span>
        <p class="${acc ? "type-display" : "strip-head"}">${EK.figures(x.head)}${x.tag ? html` <span class="strip-tag">${x.tag}</span>` : ""}</p>
        ${x.why ? html`<p class="type-body strip-why">${x.why}</p>` : ""}<p class="type-body${acc ? "" : " ink-2"}">${x.sub || ""}</p>${againstDefaults(acc)}${factLine}${branchLines(acc)}</div></div>
      <div class="strip-side">${vis}${x.caption ? html`<span class="type-small${acc ? "" : " ink-2"}">${x.caption}</span>` : ""}
        ${acts.length ? html`<div class="actions">${acts}</div>` : ""}${rule}</div></section>`;
  }
  /** A warm-started study: the same held-back runs against the harness defaults, the verdict
      document's own line and note under the answer, verbatim (as `study verdict` prints it):
      information about the same runs, never a second answer. */
  function againstDefaults(acc) {
    var a = (S.st.results && S.st.status && S.st.status.phase === "done" && S.st.results.against_defaults) || null;
    if (!a || !a.line) return "";
    return html`<p class="type-small strip-against${acc ? "" : " ink-2"}">${EK.figures(a.line)}${a.note ? " " + a.note : ""}</p>`;
  }
  /** A finished bake-off: each branch's own line under the verdict, verbatim (as `study verdict` prints
      them), so a branch no run told from today's says so here too; its band, if any, is on Compare branches. */
  function branchLines(acc) {
    var c = (S.st.results && S.st.status.phase === "done" && S.st.results.candidates) || [];
    if (!S.isBakeoff() || !c.length) return "";
    return html`<ul class="strip-branches type-small${acc ? "" : " ink-2"}">${c.map(function (b) {
      return html`<li><span class="mono">${b.ref}</span>: ${EK.figures(b.line)}</li>`;
    })}</ul>`;
  }

  // ------------------------------------------------------------------ the compact strip
  /** The strip on every tab but Overview: the state word and the headline of the whole strip, and one button,
      Stop (in the state's own words) or Save settings file. On a phone a decision is its word and the verdict's
      own two figures, with the way to the answer whole. */
  function compactStrip() {
    var x = strip(), s = S.st.status, pg = S.perGroup();
    var decision = s.phase === "done" ? (pg ? pg.decision : S.decisionOf()) : null;
    var short = EK.isPhone() && ["use", "keep", "worse", "single"].indexOf(decision) >= 0;
    return EK.compactStrip({ accent: x.tone === "accent", live: S.isLive() && s.phase !== "queued", mark: x.mark, word: x.kicker, tone: x.kickerTone,
      head: !short ? x.head : pg ? EK.verdictWord(decision) : answerFigures(), tag: short ? "" : x.tag,
      button: short ? null : x.acts.filter(function (a) { return a.act === "stop" || a.act === "save-settings"; })[0],
      link: short ? { text: "The answer", act: "view", arg: "overview" } : null });
  }
  /** The verdict's two figures, "3.1 % lower · about 97 %": its `mean` in the direction of the measure that decided, and
      its `chance_words`. None without a mean, nor when they are those of another level than the goal (`numbers_from`). */
  function answerFigures() {
    var r = S.st.results || {}, f = r.final || {};
    if (f.mean == null || (r.numbers_from && r.numbers_from.level !== 1)) return "";
    return [EK.change(f.mean, (r.measure || S.goalOf() || {}).direction), f.chance_words].filter(Boolean).join(" · ");
  }

  Object.assign(S, { cardState: cardState, strip: strip, statusStrip: statusStrip, compactStrip: compactStrip });
})();
