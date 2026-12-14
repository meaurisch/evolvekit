/* evolvekit app: the Study page's status strip. It says the study's one answer
   right now and turns into the verdict once the final check decides. Whole on
   Overview (`statusStrip`), in one row on every other tab (`compactStrip`).
   What it says is `strip()`. While nothing has an answer (queued, starting,
   searching, the final check, stopped by you, stopped by an error) it has a
   state word, and is drawn as a state row with the buttons, readouts, the run's
   timeline and the facts (`liveStrip`). With an answer it is the verdict's own
   words with the buttons and the rule, and beside them the held-back cases'
   range, why keep, and how it ran (`answerStrip`): the accent is for a *use*
   and nothing else. When nothing has moved it is one of three: quiet, silent or
   gone, which the status document's `life.note` says and nothing on the page.
   Every figure is a key of the status or the results document (docs/app.md). No
   part of it is a live region: what is spoken is `said`, the state and the
   headline alone. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  // ------------------------------------------------------------------ where the run is
  function cardState() {
    var s = S.st.status, d = S.decisionOf(), f = S.finalOf();
    var kind = s.phase === "done" ? "finished" : s.phase === "queued" ? "queued" : s.phase === "failed" ? "failed" : s.phase === "stopped" ? "stopped" : "running";
    return { kind: kind, phase: s.phase, decision: d, rounds: s.rounds, continued: /again|on, with more time/.test(s.sentence || ""),
      check_stopped: d === "stopped" || (s.phase === "stopped" && f.state === "stopped"), what: S.whatOf() };
  }
  function branchCount() { return EK.plural(S.st.status.bakeoff_refs.length, "branch", "branches"); }
  /** The results of a run that is over; empty while they have not arrived. */
  function resultsOf() { return (S.st.status.phase === "done" && !S.unread() && S.st.results) || {}; }
  /** The final check's range so far, from the tries. */
  function check() { return (S.st.tries && S.st.tries.check) || null; }
  /** The final check's runs: `{runs_done, runs_planned}` of its stage while it runs, else of its place on the timeline;
      null before it has any. */
  function checkRuns() {
    var s = S.st.status, seg = (s.timeline || []).filter(function (t) { return t.check; })[0];
    if (s.stage && s.stage.kind === "check") return s.stage;
    return seg && seg.runs_done != null ? seg : null;
  }
  /** The best so far: one figure, the status document's (`verdict.best_so_far`), the very number
      `study status` prints; positive is better, and nothing is shown until it beats today. */
  function bestPct() {
    var b = (S.st.status.best || {}).pct;
    return b != null && b > 0 ? b : null;
  }
  /** That figure in `study status`'s words ("6.1 % lower tour length", the server's `says`), and on which cases it is. */
  function bestSays() {
    var b = S.st.status.best || {}, goal = S.goalOf() || {};
    var says = b.says || EK.change(b.pct, goal.direction) + (goal.says ? " " + goal.says : "");
    return says + ", on cases it learned from";
  }
  /** A study that trades measures has no best: its head names the trade-off, and its line (`best.line`) says what is on it. */
  function trades() { return !!(S.goalOf() || {}).tradeoff; }
  function tradeHead() { return "A trade-off between " + ((S.goalOf() || {}).says || "its measures"); }
  /** What the strip says under the range of a final check: a pick's own caption (`EK.pickCaption`), else the range's. */
  function toldOf(f, o) { return EK.isPick(f) ? EK.pickCaption(f, (S.st.results || {}).measure) : f.tied && f.signs ? EK.tiedCaption(f) : o ? EK.rangeCaption(o) : ""; }
  /** What a stopped run per kind of case says under its strip: it starts again (D37). */
  var PER_GROUP_STOPPED = "A run per kind of case cannot carry on yet: start the study again.";
  /** The phases in which a code study's strip offers "Compare branches": no run is live (of a finished one, What next offers it). */
  var BRANCHES_WHEN = ["stopped", "failed"];
  function strip() {
    var s = S.st.status, d = S.decisionOf(), f = S.finalOf(), keep = EK.keepWords({ what: S.whatOf() });
    // A `word` makes it a live strip: {word, place (beside the word in the compact strip), life, title, reads, error,
    // found (since when the best has stood), idle (no pulse), blank (no timeline), note ("quiet", "silent" or "gone": its
    // tint, its sign and its timeline), stop (the compact strip's button, where the whole one has another), folded}.
    // Without one it is an answer: {tone, mark, kicker, head, why, sub, range, label (over the range, in place of its
    // name), under (the sentence under it), keptWhy (`EK.whyKeep`'s figures), ran (the words in place of how it ran's
    // line), rule (the rule's line and its (i)), told (the note's last sentence)}.
    var x = { tone: "panel", mark: "open", kickerTone: "accent", tag: "", range: null, caption: "", acts: [], rule: false };
    var report = s.phase === "done" && !S.unread() && S.hasExport("report") ? { text: "Open the report", kind: "secondary", href: S.reportHref(), target: "_blank" } : null;
    var copy = { text: "Copy a summary", kind: "secondary", act: "copy-summary" };
    var ch = check(), t = s.time || {}, b = bestPct();
    // Goals in order of importance: a best that does not gain on the first goal has no figure, and is not nothing.
    var best = b ? "Best so far: " + bestSays() : (s.best || {}).found ? "Not checked yet" : "Best so far: nothing yet", tag = b ? "Not checked yet" : "";
    var stop = s.phase === "check" ? { text: "Stop the check", kind: "quiet", act: "stop" } : { text: "Stop", kind: "secondary", act: "stop" };
    var note = (s.life || {}).note;
    if (note === "gone" && s.phase !== "done") {
      Object.assign(x, goneStrip(stop));
    } else if (s.phase === "queued") {
      var after = /^Waiting for '(.+)' to finish\.$/.exec(s.sentence || ""), itself = "It starts by itself. You can close this page.";
      Object.assign(x, { word: "Queued", head: after ? "Starts after " + after[1] : "Waits for its turn", sub: itself,
        reads: [{ label: "Starts", value: after ? "after " + after[1] : "when its turn comes", sub: itself, at: "hero" }, takesRead("once it starts")],
        acts: [{ text: "Remove from queue", kind: "secondary", act: "stop" }] });
    } else if (s.phase === "starting") {
      var again = (s.rounds || {}).done, what = again ? "Getting ready" : "Measuring " + keep.replace(/^Keep /, "");
      Object.assign(x, { word: "Starting", life: lifeWords() || s.now, head: what, sub: s.now || "Getting ready.",
        reads: [{ label: "Now", value: what, sub: again ? "Goes on after round " + again : S.isBakeoff() ? "Then " + branchCount() + " against it on the held-back cases, with no search"
          : trades() ? "Then the search" + (plannedRounds() ? ", " + EK.plural(plannedRounds(), "round") + (checkPlanned() ? "," : "") : "") + (checkPlanned() ? " and the final check" : "")
          : plannedRounds() ? "Then " + EK.plural(plannedRounds(), "round") + " and the final check" : "Then the search and the final check" },
          endsRead() || takesRead()], acts: [stop] });
    } else if ((s.phase === "search" || s.phase === "check") && groupOver()) {
      // A run per kind of case, live on another kind: the kind shown is over, or has not begun.
      Object.assign(x, { word: "Done", head: "This kind of case is done", sub: s.sentence, idle: true,
        reads: [{ label: "Now", value: "Done", sub: "this kind of case" + (t.ended ? ", " + t.ended : "") + "; the run goes on" }, leftRead()], acts: [stop] });
    } else if ((s.phase === "search" || s.phase === "check") && groupWaits()) {
      Object.assign(x, { word: "Waits for its turn", head: "This kind of case has not begun", sub: s.sentence, idle: true, blank: true,
        life: s.group.current ? "the run is on " + s.group.current : "", acts: [stop] });
    } else if (note === "silent" && S.isLive()) {
      Object.assign(x, silentStrip(stop));
      if (s.phase === "check") Object.assign(x, { range: rangeSoFar(ch), caption: soFarWords("So far, on held-back cases", ch) });
    } else if (s.phase === "search") {
      var round = roundRead();
      Object.assign(x, { word: searchWord(), place: lower(round.value) + (round.of ? " " + round.of : ""), life: lifeWords(), head: trades() ? tradeHead() : best, tag: tag, sub: s.now, found: foundWords(),
        reads: [nowRead(), leftRead(), endsRead(), bestRead()], acts: [stop] });
    } else if (s.phase === "check") {
      Object.assign(x, { word: S.isBakeoff() ? "Comparing branches" : "Final check", life: lifeWords(), head: "No answer yet", sub: EK.capital(checkSub()) + ".", found: foundWords(),
        reads: [checkRead(), leftRead(), endsRead(), { label: "Answer", value: "No answer yet", at: "after" }],
        range: rangeSoFar(ch), caption: soFarWords("So far, on held-back cases", ch), acts: [stop] });
    } else if (s.phase === "failed") {
      var error = String(s.error || "No reason recorded."), failed = S.isBakeoff() ? "The branches were not compared" : "The study stopped" + endedWords();
      Object.assign(x, { word: "Stopped by an error", mark: "error", kickerTone: "critical", life: ranFor(), head: failed, title: failed, error: error, found: foundWords(),
        sub: error.split("\n")[0].slice(0, 140),
        acts: [s.can_resume ? { text: "Continue where it stopped", act: "resume" } : null, { text: "Start it again", kind: "secondary", act: "restart" }].filter(Boolean) });
    } else if (s.phase === "stopped" && f.state !== "stopped") {
      var ended = endedRead(), notCompared = S.isBakeoff() ? "The branches were not compared" : "";
      // A later pick's check was stopped: the standing pick still answers, and the check is finished from here.
      var ps = s.pick_stopped;
      x.sub = ps ? "Pick " + ps.standing + " stands. " + (ps.line || EK.capital(ps.decision) + ".") : trades() && (s.best || {}).line ? s.best.line : s.can_check ? "Check it, or carry on searching." : s.can_resume ? "Carry on searching when you like." : "Tries up to the stop are kept.";
      Object.assign(x, { word: ps ? "Check of pick " + ps.unfinished + " stopped" : "Stopped by you", kickerTone: "", place: ended ? lower(ended.value) : "", life: [x.sub, notCompared && ranFor()].filter(Boolean).join(" · "), head: notCompared || (trades() ? tradeHead() : best), title: notCompared,
        tag: notCompared ? "" : tag, found: foundWords(), reads: notCompared ? [] : [ended, keptRead(), bestRead()],
        acts: [s.can_check ? { text: ps ? "Finish the check of pick " + ps.unfinished : "Run the final check", act: "check" } : null, s.can_resume ? { text: "Carry on", kind: s.can_check ? "secondary" : "primary", act: "resume" } : null].filter(Boolean) });
    } else if (S.perGroup() && s.phase === "done") {
      // A run per kind of case: the run's own line and advice; each group's verdict is listed below.
      var pg = S.perGroup();
      Object.assign(x, { tone: pg.decision === "use" ? "accent" : "panel", mark: EK.markOf({ kind: "finished", decision: pg.decision }), kickerTone: "",
        kicker: "Per kind of case · " + EK.plural(pg.groups.length, "group"), head: pg.line || "No answer yet", sub: pg.advice || "",
        rule: true, acts: [report, copy] });
    } else if (d === "use") {
      Object.assign(x, { tone: "accent", mark: "use", kickerTone: "", kicker: "Use it · final check on " + EK.plural(f.n || S.heldCount(), "case"), head: verdictHead(f),
        sub: verdictSub(f), range: EK.shownRange(f) || (f.mean != null ? [f.mean, null, null] : null), rule: true,  // a pick read in its own units has no percent
        // The chance in figures and the 90 % range, whose low end is the sentence's "at least" (decision 15); a run
        // written before A1 has no such sentence.
        told: toldOf(f, f.range90 || f.tied ? { decision: "use", chance: f.chance, range90: f.range90, posterior: f.posterior } : null),
        acts: [S.hasExport("settings_json") ? { text: "Save settings file", act: "save-settings" } : null, report, copy] });
    } else if (d === "keep") {
      // "No difference in any run" (`state: same`): the verdict's line, and no band, range or chance.
      var same = f.state === "same", kept = same ? null : EK.shownRange(f);
      Object.assign(x, { mark: "keep", kickerTone: "", kicker: "Keep · final check on " + EK.plural(f.n || S.heldCount(), "held-back case"), head: verdictHead(f),
        sub: verdictSub(f), range: kept, rule: true,
        under: f.failed_more ? EK.failedMoreWords(f.failed_more) : S.isBakeoff() && !same && !f.ci95 ? "Each branch’s answer is on the page that shows them side by side" : "",
        told: same ? "" : toldOf(f, kept || f.tied ? { decision: "keep", chance: f.failed_more ? null : f.chance, ci95: f.ci95, range90: f.range90, posterior: f.posterior } : null),
        keptWhy: resultsOf().why_not_search && kept ? { learned: resultsOf().learned_pct, range: kept, text: resultsOf().why_not_search } : null,
        acts: [f.recheck ? { text: "Check with more runs", act: "recheck" } : null, report] });
    } else if (d === "worse") {
      Object.assign(x, { mark: "worse", kickerTone: "", kicker: "Worse · final check on " + EK.plural(f.n || S.heldCount(), "case"), head: verdictHead(f),
        sub: verdictSub(f), range: EK.shownRange(f), rule: true,
        told: toldOf(f, EK.shownRange(f) || f.tied ? { decision: "worse", chance: f.chance, ci95: f.ci95, range90: f.range90, posterior: f.posterior } : null),
        acts: [{ text: "Start a new study", kind: "secondary", act: "next" }, report] });
    } else if (d === "single") {
      Object.assign(x, { mark: "none", kickerTone: "", kicker: "Final check done · 1 held-back case", head: verdictHead(f),
        sub: verdictSub(f), range: [f.mean, null, null], label: "Held-back case", under: "One case: a number, no range",
        acts: [{ text: "Hold back more cases", kind: "secondary", act: "next" }, report] });
    } else if (d === "skipped" && f.not_run) {
      // The search stopped before its first round (persona p5, J1): why, in plain words, and Continue first.
      Object.assign(x, { mark: "none", kickerTone: "warning", kicker: ["The search did not run", ranUsed()].filter(Boolean).join(" · "),
        head: verdictHead(f), sub: verdictSub(f), ran: "No round ran · no final check",
        acts: S.continueActs("Search " + EK.hours(S.continueHours()) + " more").map(function (a, i) { return i === 0 ? Object.assign({}, a, { kind: "primary" }) : a; }).concat(report) });
    } else if (d === "skipped") {
      Object.assign(x, { mark: "none", kickerTone: "", kicker: ["Search done", ranUsed()].filter(Boolean).join(" · "),
        head: verdictHead(f), sub: verdictSub(f), ran: [(s.ran || {}).line || roundsRan(), "no final check"].filter(Boolean).join(" · "),
        acts: S.continueActs("Search for longer").concat(report) });
    } else if (d === "stopped" || s.phase === "stopped") {
      // The final check was stopped (the run's phase is `stopped`, and so is its check's state): what it has so far.
      var runs = checkRuns();
      Object.assign(x, { kickerTone: "", kicker: "Final check stopped" + (runs ? " · " + EK.int(runs.runs_done) + (runs.runs_planned ? " of " + EK.int(runs.runs_planned) : "") + " runs" : ""),
        head: verdictHead(f), sub: verdictSub(f), range: rangeSoFar(ch), label: soFarWords("So far, on the final check", ch),
        acts: s.can_check ? [{ text: "Continue the check", act: "check" }] : [] });
    } else {
      Object.assign(x, { mark: "none", kickerTone: "", kicker: "Finished", head: verdictHead(f), sub: verdictSub(f), acts: [report] });
    }
    x.acts = x.acts.filter(Boolean);
    if (note === "quiet" && !x.idle && (s.phase === "search" || s.phase === "check")) {
      Object.assign(x, { note: note, word: x.word + " · quiet, and that is fine", place: "", life: s.phase === "check" ? x.head : "", reads: quietReads(x.reads[0]) });
    }
    // Why a keep is still keep when every held-back case improved (persona p4, H2): under the line.
    if (s.phase === "done" && f.why_keep && !pg) x.why = f.why_keep;  // not one kind of case's, under the run's line
    if (s.group && s.phase === "stopped") {
      // A run per kind of case cannot carry on, nor check again (D37): it starts again.
      x.sub = x.life = PER_GROUP_STOPPED;
      x.acts = [{ text: "Start it again", act: "restart" }];
    }
    if (s.phase === "stopped" && !x.acts.length) x.acts = [{ text: "Start it again", act: "restart" }];  // nothing to go on with
    if (S.isBakeoff() && s.phase === "done") x.acts.push({ text: "See the branches side by side", kind: "secondary", act: "candidates" });
    if (S.isCode() && BRANCHES_WHEN.indexOf(s.phase) >= 0) {
      // Given branches can be checked against its starting point (`jobs.start` refuses while a run is live, so only this gate moves).
      x.acts.push({ text: "Compare branches", kind: "secondary", act: "branches" });
    }
    if (S.st.carrying && (s.phase === "stopped" || x.note === "gone")) {
      // Stopped so as to go on: the page asks for that now (`stopAndContinue`).
      Object.assign(x, { word: "Continuing…", place: "", life: "", acts: [] });
    }
    if ((s.stopping || S.st.carrying) && S.isLive()) {
      // Asked to stop, and not stopped yet: it is not asked again. The button keeps the focus it was pressed with.
      x.word = "Stopping";
      if (x.note === "silent") x.life = lifeWords();
      var asked = function (a) { return a.act === "stop" || a.act === "stop-continue" ? Object.assign({}, a, { attrs: { "aria-disabled": "true" } }) : a; };
      x.acts = x.acts.map(asked);
      if (x.stop) x.stop = asked(x.stop);
    }
    if (x.word) x.kicker = x.word + (x.place ? " · " + x.place : "");
    return x;
  }
  // ------------------------------------------------------------------ when nothing has moved
  /** Silent: how long nothing was heard of it, one run past its limit, and what is kept; to stop it and go on, or to wait.
      A run that cannot go on from where it stopped (per kind of case, a bake-off), and a campaign's, which goes on in its
      own windows, is only stopped. */
  function silentStrip(stop) {
    var s = S.st.status, life = s.life, words = lifeWords(), title = "It may be stuck" + stuckWords(), kept = keptRead(), waiting = S.st.waiting === "silent";
    var alone = !!s.group || S.isBakeoff() || (S.st.doc.campaign || {}).state === "armed";
    return { note: "silent", mark: "silent", kickerTone: "warning", word: "No sign of life" + (words ? " · " + words : ""), title: title, head: title, sub: EK.capital(words),
      folded: waiting, stop: stop,
      reads: [life.silent_s != null ? { label: "Silent for", value: EK.duration(life.silent_s), sub: life.heartbeat_interval_s ? "it reports every " + EK.duration(life.heartbeat_interval_s) : "" } : null,
        life.over_limit_s != null ? { label: "One run", value: EK.duration(life.over_limit_s), sub: "past its " + (life.over_limit_of_s != null ? EK.duration(life.over_limit_of_s) + " " : "") + "limit" } : null,
        { label: "Ends", value: "Not known", dim: true }, kept ? Object.assign(kept, { label: "Kept so far" }) : null],
      acts: waiting ? [{ text: "Show", kind: "secondary", act: "waiting", expanded: "false" }]
        : [alone ? stop : { text: "Stop it and continue where it stopped", act: "stop-continue" }, { text: "Keep waiting", kind: "secondary", act: "waiting" }] };
  }
  /** Where it may be stuck: " in round 6", " in the final check"; nothing when it is not known. */
  function stuckWords() {
    var s = S.st.status, r = s.rounds || {};
    if (s.phase === "check") return S.isBakeoff() ? " in the comparison" : " in the final check";
    return r.current > 0 ? " in round " + r.current : r.current === 0 ? " at the starting point" : r.done ? " after round " + r.done : "";
  }
  /** Gone: where it ended and why, what is kept, the best so far; to go on where it stopped (a search), to check what
      there is, to start again. Of a run per kind of case, a kind it did not end in has none of its own end. */
  function goneStrip(stop) {
    var s = S.st.status, life = s.life, g = s.group, elsewhere = !!g && g.name !== g.current, cut = cutSegment(), inCheck = !!cut && !!cut.check, kept = keptRead(), why = life.why || s.error || "";
    var title = (elsewhere ? "It" : S.isBakeoff() ? "The comparison" : inCheck ? "The final check" : "The search") + " is no longer running";
    var ended = elsewhere ? (g.current ? { label: "Ended in", value: g.current } : { label: "Ended", value: "Not known", dim: true }) : endedRead() || { label: "Ended", value: "At the start" };
    if (kept && kept.value !== "0") Object.assign(kept, { label: "Nothing lost", of: kept.of + " kept" });
    var acts = [s.can_resume && !inCheck ? { text: "Continue where it stopped", act: "resume" } : null, s.can_check && !S.isBakeoff() ? { text: "Run the final check now", act: "check" } : null,
      { text: "Start it again", kind: "secondary", act: "restart" }].filter(Boolean).map(function (a, i) { return i ? Object.assign(a, { kind: "secondary" }) : a; });
    return { note: "gone", mark: "gone", kickerTone: "critical", word: "Stopped without finishing" + (life.ended && !elsewhere ? " · " + life.ended : ""), title: title, head: title,
      life: elsewhere ? "" : ranFor(), idle: true, frozen: elsewhere, found: elsewhere ? "" : foundWords(), sub: String(why).split("\n")[0].slice(0, 140),
      reads: [Object.assign(ended, { sub: why, at: "hero" }), kept, elsewhere || S.isBakeoff() ? null : bestRead()], acts: S.isLive() ? [stop] : acts };
  }
  /** Quiet: what it does now, for how long nothing has finished, how far its longest run is of its limit, and when it ends. */
  function quietReads(now) {
    var s = S.st.status, life = s.life, longest = life.longest, going = (s.in_flight || []).length, limit = longest && longest.timeout_s, usual = limit ? life.typical_run_s : null;
    var ends = endsRead();
    return [now, life.quiet_s != null ? { label: "Quiet for", value: EK.duration(life.quiet_s), sub: life.typical_run_s != null ? "a run usually takes " + EK.duration(life.typical_run_s) : "" } : null,
      longest ? { label: "Longest run", value: EK.clock(longest.running_s), of: limit ? "of " + EK.clock(limit) : "", meter: limit ? [longest.running_s, limit, usual] : null,
        sub: [going ? EK.plural(going, "run") + " going" : "", usual != null ? "line: usual length" : ""].filter(Boolean).join(" · ") } : null,
      ends ? Object.assign(ends, { at: "pair" }) : null];
  }

  /** The final check's range so far as `EK.rangeBand` takes it; null before there is an estimate. */
  function rangeSoFar(ch) { return EK.shownRange(ch) || (ch && ch.mean != null ? [ch.mean, null, null] : null); }
  /** What stands over that range: where it was measured, and which range it is ("90 % range"). */
  function soFarWords(where, ch) { return [where, (rangeSoFar(ch) || [])[3]].filter(Boolean).join(" · "); }
  /** Facts said under a live run's strip, as the status document gives them: the AI's spend of its cap while it
      searches or checks. They claim nothing about the result: that is the verdict's alone. */
  function liveFacts(s) { return (s.phase === "search" || s.phase === "check") && s.spent && s.spent.line ? [s.spent.line] : []; }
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

  // ------------------------------------------------------------------ the readouts
  // Each is an entry of EK.readouts, from the status document; null when it has nothing to say. `at` is its place on a
  // phone: "hero", the largest, on top; "after", under the timeline; else in pairs between them.
  function lower(text) { return text.charAt(0).toLowerCase() + text.slice(1); }
  /** The life line: "last run done 40 s ago". */
  function lifeWords() { return (S.st.status.life || {}).words || ""; }
  /** The state word while it searches; while the AI writes a round's changes, the status document's own line. */
  function searchWord() {
    var s = S.st.status;
    return s.writing && s.now ? s.now.replace(/\.$/, "") : cardState().continued ? "Searching again" : "Searching";
  }
  /** Whether the kind of case shown has ended while the run goes on with another. */
  function groupOver() { var g = S.st.status.group; return !!g && g.phase === "done" && g.name !== g.current; }
  /** Whether it has not begun: the run is on another kind, and no round of this one is on the timeline. */
  function groupWaits() {
    var s = S.st.status, g = s.group;
    return !!g && g.name !== g.current && g.phase !== "done" && !(s.rounds || {}).done && !(s.timeline || []).some(function (t) { return !t.check; });
  }
  /** Whether the server plans a check after the search (`timeline`'s planned check): of a trade-off only the search's
      own first pick's (`pick: bend` or `levels`, `progress._Now.plans_check`), none while it waits for a person's pick. */
  function checkPlanned() { return (S.st.status.timeline || []).some(function (t) { return t.check && t.state === "planned"; }); }
  /** The rounds of the plan; null when the timeline has rounds to come beyond them (the time buys more). */
  function plannedRounds() {
    var s = S.st.status, planned = (s.rounds || {}).planned;
    return planned && !(s.timeline || []).some(function (t) { return !t.check && t.round > planned && (t.state === "planned" || t.state === "running"); }) ? planned : null;
  }
  /** "Round 6 of 14", or the starting point; without a round in progress, after which one. */
  function roundRead() {
    var r = S.st.status.rounds || {}, planned = plannedRounds();
    if (r.current > 0) return { value: "Round " + r.current, of: planned && r.current <= planned ? "of " + planned : "" };
    return { value: r.current === 0 ? "Starting point" : r.done ? "After round " + r.done : "Getting ready" };
  }
  /** Now: the round, and the runs of its open stage on as many cases; without one, what happens instead. */
  function nowRead() {
    var s = S.st.status, st = s.stage || {};
    var runs = st.runs_planned ? EK.int(st.runs_done) + " of " + EK.int(st.runs_planned) + " runs done" + (st.cases ? " · on " + EK.plural(st.cases, "case") : "") : "";
    var round = roundRead(), now = String(s.now || "").replace(/\.$/, "");
    if (round.value === "Getting ready") now = now.replace(/^Getting ready(: )?/, "");
    return Object.assign({ label: "Now", sub: runs || (s.writing ? "" : now) }, round);
  }
  function checkSub() {
    var cases = EK.plural((S.st.status.stage || {}).cases || S.heldCount(), "held-back case");
    return S.isBakeoff() ? "Running the starting point and " + branchCount() + " on " + cases : "adding runs on " + cases;
  }
  /** Now, in the final check: its runs, of those planned so far. */
  function checkRead() {
    var runs = checkRuns();
    return runs && runs.runs_planned ? { label: "Now", value: EK.int(runs.runs_done), of: "of " + EK.int(runs.runs_planned) + " runs", sub: checkSub() }
      : { label: "Now", value: S.isBakeoff() ? "Comparison" : "Final check", sub: checkSub() };
  }
  /** Left, with the time used, and while it searches that the check is counted; the time used alone when nothing says when it ends. */
  function leftRead() {
    var s = S.st.status, t = s.time || {}, check = s.phase === "search" && (s.timeline || []).some(function (x) { return x.check; });
    if (!t.left) return t.used ? { label: "Used", value: t.used } : null;
    return { label: "Left", value: t.left, sub: [t.used ? t.used + " used" : "", check ? "check included" : ""].filter(Boolean).join(" · ") };
  }
  /** Ends: the day and time, and how sure: give or take, or *about* before there is a range; in its note what it is based
      on, after how many rounds the pace buys when they are fewer than planned: what it is based on says of the timeline last. */
  function endsRead() {
    var s = S.st.status, eta = s.eta || {}, words = eta.words || (s.time || {}).finish_at;
    if (!words) return null;
    var give = eta.spread_s != null ? "give or take " + EK.duration(eta.spread_s) : "", based = [(s.pace || {}).line, eta.basis_words].filter(Boolean).join(" ");
    return { label: "Ends", pre: give ? "" : "about", value: words, sub: give, at: "hero",
      info: based ? { id: "eta", label: "How the end is estimated", text: based, open: !!(S.st.openNotes || {}).eta } : null };
  }
  /** Takes: the study's hours, before it has an end. */
  function takesRead(from) {
    var hours = (S.st.status.time || {}).hours;
    return hours ? { label: "Takes", value: "About " + EK.hours(hours), of: from, at: "after" } : null;
  }
  /** Best so far: the figure, its direction's word and its measure as `study status` says them (`best.says`, the compact
      strip's words), its cases, and never without *Not checked yet*. Null for a best without a figure (goals in order of
      importance: no gain on the first). */
  function bestRead() {
    var best = S.st.status.best || {}, b = bestPct(), goal = S.goalOf() || {};
    if (trades()) return null;  // no one best of a trade-off: its head and `best.line` say what is on it
    if (b == null) return best.found ? null : { label: "Best so far", value: "Nothing yet", at: "after" };
    var said = best.says || EK.change(b, goal.direction) + (goal.says ? " " + goal.says : "");
    var words = /^(\S+ %) (lower|higher) ?(.*)$/.exec(said) || [said, said, "", ""];
    return { label: "Best so far", value: words[1], of: words[2], at: "after", tag: "Not checked yet",
      sub: (words[3] ? words[3] + ", " : "") + "on cases it learned from", found: foundWords() };
  }
  /** Since when the best has stood: "flat since round 4 (1 h 12 min)". */
  function foundWords() { var best = S.st.status.best || {}; return bestPct() != null && best.found ? best.found.words : ""; }
  /** The round, or the check, that a run that is over ended in; null when it ended between two. */
  function cutSegment() { return (S.st.status.timeline || []).filter(function (x) { return x.state === "cut"; }).slice(-1)[0] || null; }
  /** Where a run that is over ended: the round (or the check) that was cut off, else after the last finished round. */
  function endedRead() {
    var s = S.st.status, cut = cutSegment(), done = (s.rounds || {}).done;
    if (!cut && !done) return null;
    return { label: cut ? "Ended in" : "Ended", value: !cut ? "After round " + done : cut.check ? "The final check" : cut.round ? "Round " + cut.round : "The starting point", sub: ranFor() };
  }
  /** " in round 5", " in the final check", " after round 4"; nothing when it is not known. */
  function endedWords() { var e = endedRead(); return !e ? "" : (e.label === "Ended in" ? " in " : " ") + lower(e.value); }
  /** What a run that is over ran (`ran.used`). */
  function ranUsed() { var s = S.st.status; return (s.ran || {}).used || (s.time || {}).used || ""; }
  /** "stopped at 5 h 17 min". */
  function ranFor() { return ranUsed() ? "stopped at " + ranUsed() : ""; }
  /** "14 of 14 rounds", where the document has no line of how it ran. */
  function roundsRan() {
    var r = S.st.status.rounds || {};
    return r.done == null ? "" : r.planned ? EK.int(r.done) + " of " + EK.plural(r.planned, "round") : EK.plural(r.done, "round");
  }
  /** Kept: the finished rounds and the combinations of a run that is over. */
  function keptRead() {
    var k = S.st.status.kept;
    return k ? { label: "Kept", value: EK.int(k.rounds), of: k.rounds === 1 ? "round" : "rounds", sub: EK.plural(k.combinations, "combination") } : null;
  }

  // ------------------------------------------------------------------ the strip
  /** The strip while nothing has an answer: the state row (a pulse or the mark, the state word, the life line, a title, the
      buttons), the error or the readouts, the timeline, the final check's range so far, the facts. */
  function liveStrip(x, facts) {
    var s = S.st.status, t = s.time || {}, phone = EK.isPhone(), width = phone ? Math.max(260, window.innerWidth - 64) : Math.min(1280, window.innerWidth) - 112;
    var life = s.life || {}, still = x.note === "silent" || x.note === "gone";
    var line = x.blank || x.folded ? "" : EK.liveTimeline({ segments: s.timeline, now_s: t.now_s, eta: s.eta, steps: (s.best || {}).steps, started: t.started, last_s: life.last_s,
      note: x.frozen ? "" : x.note, width: width, phone: phone, words: { best: still ? "" : x.found, last: life.words, cut: "stopped" + (life.ended ? " " + life.ended : ""),
        now: t.ended || (!S.isLive() ? "" : x.note === "silent" && life.silent_s != null ? "now · " + EK.duration(life.silent_s) + " silent" : "now") } });
    if (x.folded) x = Object.assign({}, x, { reads: [], title: "", range: null });
    // Since when the best has stood is said on the timeline, or under the figure when there is no room for it there.
    var reads = (x.reads || []).filter(Boolean).map(function (r) { return r.found && !line.noted ? Object.assign({}, r, { sub: r.sub + " · " + r.found }) : r; });
    function at(place) { return EK.readouts(reads.filter(function (r) { return (r.at || "pair") === place; }), { cls: "is-" + place }); }
    var acts = x.acts.map(function (a) { return EK.button(a.text, Object.assign({ kind: "primary" }, a)); }), measure = measureOf();
    return html`<section class="study-strip${still ? " is-" + x.note : ""}" aria-label="Status"><div class="strip-row">
      ${moves(x) ? EK.pulse(x.note === "quiet") : EK.verdictMark(x.mark, 28)}
      <div class="strip-state"><span class="type-label${x.kickerTone === "critical" || x.kickerTone === "warning" ? " tone-" + x.kickerTone : ""}">${x.word}</span>
        ${x.life ? html`<span class="strip-life">${x.life}</span>` : ""}${x.title ? html`<p class="strip-title">${EK.figures(x.title)}</p>` : ""}</div>
      ${acts.length ? html`<div class="actions">${acts}</div>` : ""}</div>
      ${x.error ? html`<pre class="strip-error">${x.error}</pre>` : phone ? html`${at("hero")}${at("pair")}` : EK.readouts(reads, { cls: x.note === "gone" ? "is-told" : "" })}
      ${line}${phone && !x.error ? at("after") : ""}
      ${x.range ? html`<div class="strip-range"><span class="type-label">${x.caption}</span>${EK.rangeBand(x.range, { direction: measure.direction, says: measure.says, width: phone ? width : 440 })}</div>` : ""}${x.folded ? "" : facts}</section>`;
  }
  /** Whether the strip's sign is the one of a run that goes (a pulse, or the calm ring), and not a mark. */
  function moves(x) { return S.isLive() && S.st.status.phase !== "queued" && !x.idle && x.note !== "silent"; }
  function statusStrip() {
    var x = strip(), facts = liveFacts(S.st.status).concat(runFacts());
    var factLine = facts.length ? html`<div class="strip-facts${x.tone === "accent" ? "" : " ink-2"}">${facts.map(function (f) { return html`<span>${f}</span>`; })}</div>` : "";
    return x.word ? liveStrip(x, factLine) : answerStrip(x, factLine);
  }
  /** The strip with an answer: the mark and the state word, the verdict's words whole, the buttons and the rule; beside
      them (below 1100 px under them) the range, why keep, how it ran. On a phone the range is above the buttons. */
  function answerStrip(x, facts) {
    var acc = x.tone === "accent", phone = EK.isPhone(), dim = acc ? "" : " ink-2";
    var acts = x.acts.map(function (a) { return EK.button(a.text, Object.assign({ kind: "primary", onAccent: acc }, a)); });
    var words = html`<div class="strip-said"><div class="strip-row">${EK.verdictMark(x.mark, phone ? 34 : 40, acc)}<span class="type-label${x.kickerTone === "warning" ? " tone-warning" : ""}">${x.kicker}</span></div>
      <h2 class="strip-verdict">${EK.figures(x.head)}</h2>${x.why ? html`<p class="type-body strip-why">${x.why}</p>` : ""}${x.sub ? html`<p class="type-body${dim}">${x.sub}</p>` : ""}${againstDefaults(acc)}${facts}${branchLines(acc)}</div>`;
    var does = html`${acts.length ? html`<div class="strip-acts">${acts}</div>` : ""}${x.rule ? ruleLine(x, dim) : ""}`;
    var measured = html`${rangePart(x, acc, phone)}${x.keptWhy ? EK.whyKeep(Object.assign({ direction: measureOf().direction,
      note: openNote("why-not-search", "Read why the search’s gain did not become the answer", x.keptWhy.text) }, x.keptWhy)) : ""}`;
    var ran = howItRan(x), alone = !String(measured) && !String(ran);
    return html`<section class="study-strip is-answer${acc ? " is-accent" : ""}${alone ? " is-alone" : ""}" aria-label="Status">${phone ? html`${words}${measured}${does}${ran}`
      : html`<div class="strip-main">${words}${does}</div>${alone ? "" : html`<div class="strip-side">${measured}${ran}</div>`}`}</section>`;
  }
  function openNote(id, label, text) { return EK.infoNote(id, label, text, !!(S.st.openNotes || {})[id]); }
  /** What the final check runs, and on which cases. */
  function checkWords() {
    var what = EK.isPick(S.finalOf()) ? "The check of a pick runs the picked point" : "The final check runs the best combination";
    return what + " and today’s " + S.whatOf() + " on the held-back cases, which the search never saw.";
  }
  /** The rule in one line; behind its (i) the rule's own sentence, what its chance is of, what the final check runs, and the
      range's caption. */
  function ruleLine(x, dim) {
    var f = S.finalOf();
    // A pick's line is its own rule already: behind the (i) what its chance is, and what its check runs.
    var note = [EK.isPick(f) && f.rule ? "" : f.rule || "Use when the chance of a gain is at least 95 %.", f.rule_note || S.st.status.rule_note, checkWords(), x.told ? x.told + "." : ""].filter(Boolean).join(" ");
    return html`<p class="type-small strip-rule${dim}"><span>${f.posterior === false ? "The rule: use it at a 90 % chance or better, worst within 1 %." : EK.isPick(f) && f.rule ? f.rule : "The rule: use it at a 95 % chance or better."}</span> ${openNote("rule", "Why this rule", note)}</p>`;
  }
  /** The final check's range as a band through today, under the name of the range it is; the sentence under it. */
  function rangePart(x, acc, phone) {
    var measure = measureOf(), width = phone ? Math.max(260, window.innerWidth - 64) : window.innerWidth < 1100 ? 440 : Math.min(440, (Math.min(1280, window.innerWidth) - 164) / 2.45);
    var band = EK.rangeBand(x.range, { direction: measure.direction, says: measure.says, width: width, onAccent: acc }), name = (x.range || [])[3];
    if (!band && !x.under) return "";
    // A pick's range is named by how sure each end is: "Likely range, held-back cases (99 % sure of each end)".
    var sure = / sure of each end$/.test(name || "");
    var label = x.label || (sure ? "Likely range" + (phone ? "" : ", held-back cases") + " (" + name + ")"
      : name ? name + (phone ? "" : ", held-back cases") : "Held-back cases");
    return html`<div class="strip-range">${band ? html`<span class="type-label">${label}</span>${band}` : ""}${x.under ? html`<span class="type-small">${x.under}</span>` : ""}</div>`;
  }
  /** How a run that is over ran: its timeline, finished, and one line of facts (`ran.line`). Not of a run per kind of
      case: the times the document has are one kind's. */
  function howItRan(x) {
    var s = S.st.status, t = s.time || {}, line = x.ran || (s.ran || {}).line || "", drawn = EK.ranTimeline({ segments: s.timeline, started: t.started, ended: t.ended });
    if (s.group || (!drawn && !line)) return "";
    return html`<div class="strip-ran"><span class="type-label">How it ran</span>${drawn}${line ? html`<span class="type-small">${line}</span>` : ""}</div>`;
  }
  /** What is spoken when it changes: the state word and the headline, never the figures of every second. */
  function said() {
    var x = strip(), word = x.word && S.st.status.writing ? x.word.split(":")[0] : x.word || x.kicker;
    return [String(word || "").replace(/…$/, ""), String(x.head || "").replace(/\.$/, ""), x.tag].filter(Boolean).join(". ");
  }
  /** A warm-started study: the same held-back runs against the harness defaults, the verdict
      document's own line and note under the answer, verbatim (as `study verdict` prints it):
      information about the same runs, never a second answer. */
  function againstDefaults(acc) {
    var a = resultsOf().against_defaults;
    if (!a || !a.line) return "";
    return html`<p class="type-small strip-against${acc ? "" : " ink-2"}">${EK.figures(a.line)}${a.note ? " " + a.note : ""}</p>`;
  }
  /** A finished bake-off: each branch's own line under the verdict, verbatim (as `study verdict` prints
      them), so a branch no run told from today's says so here too; its band, if any, is on Compare branches. */
  function branchLines(acc) {
    var c = resultsOf().candidates || [];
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
    return EK.compactStrip({ accent: x.tone === "accent", live: moves(x), note: x.note, mark: x.mark, word: short ? EK.verdictWord(decision) : x.kicker, tone: x.kickerTone,
      head: !short ? x.head : pg ? "" : answerFigures(), tag: short ? "" : x.tag,
      button: short ? null : x.acts.filter(function (a) { return a.act === "stop" || a.act === "save-settings"; })[0] || x.stop,
      link: short ? { text: "The answer", act: "view", arg: "overview" } : null });
  }
  /** The measure that decided, or will: the results document's, else the goal; `says` is what a sentence calls it: the
      goal's words (of a trade-off its first measure's, `goal.first`, whose direction it has), else the measure's label,
      which is no sentence's beginning ("longest leg"). */
  function measureOf() {
    var goal = S.goalOf() || {}, read = (S.st.results || {}).measure, measure = read || goal;
    var own = goal.tradeoff ? goal.first : goal.says;
    return { direction: measure.direction, says: (read && read.says) || (!measure.kpi || measure.kpi === goal.kpi ? own : "") || String(measure.label || "").replace(/^[A-Z](?=[a-z ])/, lower) };
  }
  /** The verdict's two figures, "3.1 % lower · about 97 %": its `mean` in the direction of the measure that decided, and
      its `chance_words`. None without a mean, nor when they are those of another level than the goal (`numbers_from`). */
  function answerFigures() {
    var r = S.st.results || {}, f = S.finalOf();
    if (f.mean == null || (r.numbers_from && r.numbers_from.level !== 1)) return "";
    return [EK.change(f.mean, measureOf().direction), f.chance_words].filter(Boolean).join(" · ");
  }

  Object.assign(S, { openNote: openNote, checkWords: checkWords, runFacts: runFacts, plannedRounds: plannedRounds, cardState: cardState, strip: strip, statusStrip: statusStrip, compactStrip: compactStrip, said: said });
})();
