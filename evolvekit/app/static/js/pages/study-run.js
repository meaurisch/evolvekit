/* evolvekit app: the Study page's The run, a card per question: the set-up, how
   it ran, what went wrong, what it cost, its files, and every figure in tables
   (folded). While the run goes the same cards say what ran so far. Each card is
   a slot: a poll redraws the ones that changed. Every figure and sentence is a
   key of the status, the results or the tries document (docs/app.md); the set-up
   is what the run itself recorded (`results.context`); of a run that recorded
   none, what only today's study would say is left out. Of a run per kind of case the documents are one kind's, so every card names it. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  /** What the AI spent of its cap: the status document's while the run goes, the verdict's after; null for a run without AI. A fact, not a claim. */
  function spentNow() {
    var s = S.st.status, spent = S.isLive() ? s.spent : S.resultsNow().spent || s.spent;
    return spent && (spent.line || spent.usd != null || spent.requests != null) ? spent : null;
  }
  /** A card's title, with the kind of case its figures are of. */
  function ofKind(title) { var g = S.st.status.group; return title + (g && g.name ? " · " + g.name : ""); }
  /** The notes that are open: the folds of this tab are among them, so a redraw leaves them as they are. */
  function isOpen(id) { return !!(S.st.openNotes || {})[id]; }
  /** How wide a card of two columns is inside. */
  function cardWidth() {
    var panel = S.viewWidth();
    return EK.isPhone() ? panel - 34 : window.innerWidth >= 1100 ? Math.round((panel - 20) / 2) - 42 : panel - 42;
  }

  function theRun() {
    var left = [S.slot("setup", setUp()), S.slot("files", files())].filter(String);
    var right = [S.slot("ran", howItRan()), S.slot("wrong", whatWentWrong()), S.slot("cost", whatItCost())].filter(String);
    return html`<div class="run-two${left.length && right.length ? "" : " is-alone"}">${left.length ? html`<div class="run-col">${left}</div>` : ""}${
      right.length ? html`<div class="run-col">${right}</div>` : ""}</div>${S.slot("figures", figures())}`;
  }

  // ------------------------------------------------------------------ the set-up
  function setUp() {
    var r = S.st.results || {}, c = r.context || {}, cases = c.cases, time = [], app = c.application, harness = c.harness, rows = [];
    function row(label, value) { if (String(value || "")) rows.push(html`<dt>${label}</dt><dd>${value}</dd>`); }
    function named(x, name) { return x ? [name, x.version].filter(Boolean).join(" ") : ""; }
    row("Starting point", c.compared_with);
    row("Goal", goalWords());
    // The rule that decides, before there is an answer too.
    var rule = S.st.status.rule;
    if (rule) row("Decides", html`${rule} ${S.openNote("decides", "What decides", S.checkWords())}`);
    // Of a run that kept no copy of its study the rules and the runs per case are today's study's, unless it has yet to begin.
    var own = !!cases || ["queued", "starting"].indexOf(S.st.status.phase) >= 0;
    if (own) row((r.rules || []).length === 1 ? "Rule" : "Rules", (r.rules || []).join(" · "));
    if (cases) row("Cases", html`${EK.int((cases.training || []).length)} to learn from · ${(cases.test || []).length ? EK.int(cases.test.length) : "none"} held back · ${EK.link("which", { act: "case-list", cls: "in-line" })}`);
    if (c.time_per_case_s != null) time.push(EK.duration(c.time_per_case_s) + " a case");
    var hours = c.hours != null ? c.hours : (S.st.status.time || {}).hours;
    if (hours != null) time.push(EK.hours(hours) + (S.st.status.continued ? " planned" : " in total"));
    if (own && c.runs_per_case != null) time.push(EK.plural(c.runs_per_case, "run") + " a case");
    row("Time", time.join(" · "));
    row("Application", named(app, app && app.name));
    row("Harness", named(harness, harness && harness.title));
    return EK.card({ id: "setup", title: ofKind("The set-up"), side: EK.link("Open Set up", { href: "#/setup/" + EK.q(S.st.slug) }) },
      html`${rows.length ? html`<dl class="kv">${rows}</dl>` : ""}${settingsTuned()}`);
  }
  /** The goal and its direction; goals in order of importance, as the run compared them, one after the other. */
  function goalWords() {
    var goal = S.goalOf(), levels = (S.st.status.best || {}).levels || [], kpis = (S.st.results || {}).kpis || [];
    function words(label, direction) { return label + ", " + (/^(higher|maximi[sz]e)$/.test(direction) ? "higher" : "lower") + " is better"; }
    if (levels.length > 1) return levels.map(function (l) { return words((kpis.filter(function (k) { return k.name === l.kpi; })[0] || {}).says || l.kpi, l.direction); }).join(", then ");
    return goal && goal.kpi ? words(goal.label || goal.says || goal.kpi, goal.direction) : "";
  }
  /** Every setting that is tuned with today's value: the results' (the run's own), else the tries'. */
  function tunedSettings() {
    var t = S.st.tries, params = (t && t.parameters) || [], rows = S.isCode() ? [] : (S.st.results || {}).changed || [];
    function param(name) { return params.filter(function (p) { return p.name === name; })[0] || {}; }
    if (S.isCode()) return [];
    if (rows.some(function (c) { return c.old != null; }) || !params.length) {
      return rows.map(function (c) { return { name: c.name, label: c.label, old: c.old, old_text: c.old == null ? "" : c.old_text, low: c.low, high: c.high, choices: c.choices, log: !!param(c.name).log }; });
    }
    return params.map(function (p) { return { name: p.name, label: S.labelOf(p.name), old: p.default, old_text: p.default == null ? "" : EK.valueText(p, p.default), low: p.low, high: p.high, choices: p.choices, log: !!p.log }; });
  }
  function settingsTuned() {
    var rows = tunedSettings(), width = EK.isPhone() ? cardWidth() - 18 : cardWidth() - 234;
    if (!rows.length) return "";
    function drawn(list) { return html`<div class="chgs">${list.map(function (c) { return EK.todayRow(c, { width: width }); })}</div>`; }
    var key = rows.some(function (c) { return c.old != null; }) ? html`<span class="card-sub chg-key" aria-hidden="true"><i class="is-today"></i>today, in the range tried</span>` : "";
    var data = Object.keys((S.st.doc.study.vary || {}).data || {}).length, only = S.whatOf() === "data";
    var title = only ? "Data tuned" : data ? "Settings and data tuned" : "Settings tuned", all = "All " + rows.length + (only ? " changes" : data ? "" : " settings");
    return html`<div class="card-head is-sub"><h3>${title}</h3>${key}</div>${drawn(rows.slice(0, 3))}${rows.length > 3
      ? EK.fold({ id: "settings", label: all, open: isOpen("settings"), cls: "is-small" }, drawn(rows.slice(3))) : ""}`;
  }
  /** The cases the run learned from and those it held back, by name. */
  function caseDrawer() {
    var cases = ((S.st.results || {}).context || {}).cases || {};
    function list(title, names) {
      return (names || []).length ? html`<div class="sub-section"><h3 class="type-heading">${title}</h3><ul class="plain-list mono">${names.map(function (n) { return html`<li>${EK.caseKey(n)}</li>`; })}</ul></div>` : "";
    }
    EK.openDrawer({ title: ofKind("The cases"), body: html`${list("To learn from", cases.training)}${list("Held back for the final check", cases.test)}` });
  }

  // ------------------------------------------------------------------ how it ran
  /** Whether it ran as planned: it is done and was not continued, it ran exactly the rounds of its plan, its final check
      answered, and the document has neither how it ran nor where a saved time went. */
  function asPlanned(r) {
    var s = S.st.status, rounds = s.rounds || {};
    return s.phase === "done" && !s.continued && ["use", "keep", "worse", "single"].indexOf(S.decisionOf()) >= 0 && rounds.planned > 0 && rounds.done === rounds.planned && !r.how_it_ran && !r.saved_line;
  }
  function howItRan() {
    var s = S.st.status, r = S.resultsNow(), f = S.finalOf(), t = s.time || {}, rounds = s.rounds || {}, best = s.best || {}, out = [], check = r.check || {};
    function line(text, strong) { if (text) out.push(html`<p class="type-small${strong ? "" : " ink-2"}">${text}</p>`); }
    if (asPlanned(r)) out.push(html`<p class="as-planned">${EK.icon("good", 28)}As planned</p>`);
    // How much of the plan ran, when less did, and of a search that settled where the time it saved went: the verdict's own sentences.
    line(r.how_it_ran, true);
    line(r.saved_line, true);
    var planned = S.plannedRounds();
    if (rounds.planned || rounds.done) {
      out.push(EK.planRow({ label: "Rounds", ticks: true, done: rounds.done || 0, planned: planned, now: rounds.current,
        words: EK.int(rounds.done || 0) + (planned && !(rounds.done > planned) ? " of " + EK.int(planned) : "") }));
    }
    var tried = (s.ran || {}).combinations != null ? s.ran.combinations : (r.context || {}).tried, about = planned ? (r.planned || {}).combinations : null;
    if (tried && !S.isBakeoff()) {
      out.push(EK.planRow({ label: "Combinations", done: tried, planned: about, words: EK.int(tried) + (about ? " of about " + EK.int(about) : ""),
        note: (S.whatOf() === "code" ? "today’s code" : S.whatOf() === "data" ? "the data as it is" : "today’s settings") + " among them" }));
    }
    out.push(EK.ranTimeline({ segments: s.timeline, started: t.started, ended: t.ended, now_s: S.isLive() && !t.ended ? t.now_s : null, last_s: S.silentAt(),
      check: check.elapsed_s != null ? EK.duration(check.elapsed_s) : "", width: cardWidth() }));
    line(check.line && "Final check: " + check.line);
    line(f.read_twice);
    line(r.time_note);
    // With goals in order of importance it can say that nothing was found beside where the best was found: then it is left out. A bake-off searched nothing.
    if (!S.isLive() && !S.isBakeoff() && !(best.found && S.viewKeys().indexOf("tradeoff") >= 0)) line(best.line);
    S.runFacts().forEach(function (fact) { line(fact); });
    line(f.next);
    if (f.recheck) out.push(html`<div class="actions">${EK.button(f.recheck.label, { kind: f.recheck.over ? "quiet" : "secondary", act: "recheck", cls: "btn-wraps" })}</div><p class="type-small ink-2">${f.recheck.why}</p>`);
    out = out.filter(String);
    return EK.card({ id: "ran", title: ofKind("How it ran") }, out.length ? html`${out}` : "");
  }

  // ------------------------------------------------------------------ what went wrong
  /** Every reason runs failed or combinations were left out for; the held-back cases' failed runs, the starting point's.
      A document without reasons (a bake-off's): its failures, and the combinations with failed runs. */
  function whatWentWrong() {
    var s = S.st.status, runs = s.runs || {}, reasons = runs.reasons || [], failures = reasons.length ? [] : s.failures || [], out = [];
    // A run whose process is gone: its strip says why in a sentence (`life.why`), here is the whole text.
    var lost = (s.life || {}).why && s.error;
    if (lost) out.push(html`<pre class="strip-error">${s.error}</pre>`);
    var rows = reasons.concat(failures.map(function (f, i) { return { key: "failure-" + i, words: f.message, todo: f.todo, runs: f.count }; }));
    var most = Math.max.apply(null, rows.map(function (x) { return x.runs || 0; }).concat(1));
    if (rows.length) out.push(html`<ul class="wrongs">${rows.map(function (x) { return EK.reasonRow(x, { most: most, open: isOpen("todo-" + x.key) }); })}</ul>`);
    var held = ((S.resultsNow().by_case || {}).held || []).filter(function (x) { return x.failed; });
    if (held.length) out.push(html`<p class="type-small">Runs of the final check failed<br><span class="ink-2">${held.map(function (x) { return x.case + ": " + EK.plural(x.failed, "run"); }).join(" · ")}</span></p>`);
    var tries = (S.st.tries || {}).combinations || [], base = tries.filter(function (c) { return c.base && c.failed_runs; })[0];
    if (base) out.push(html`<p class="type-small ink-2">The starting point has failed runs: their output.</p><div class="actions">${EK.button("The starting point’s runs", { kind: "secondary", size: "s", act: "details", arg: base.id })}</div>`);
    var failing = failures.length ? tries.filter(function (c) { return c.failed_runs && !c.base; }).slice(-12).reverse() : [];
    if (failing.length) out.push(html`<p class="type-small ink-2">Show the output of a combination with failed runs:</p><div class="actions">${failing.map(function (c) { return combinationButton(c); })}</div>`);
    // What broke a rule is a reason's row: the line says it where no reason does.
    if (s.gated_line && !reasons.some(function (x) { return x.kind === "rule"; })) out.push(html`<p class="type-small ink-2">${s.gated_line}</p>`);
    var checkStopped = S.finalOf().state === "stopped" || (s.timeline || []).some(function (x) { return x.check && x.state === "cut"; });
    // While the check runs its failed runs are in no document, and of a run that is not heard of nothing is known.
    if (!out.length && runs.total && runs.failed === 0 && s.phase !== "failed" && s.phase !== "check" && (s.life || {}).note !== "silent" && !checkStopped) out.push(html`<p class="type-small">Nothing went wrong${S.isLive() ? " so far" : ""}</p>`);
    return EK.card({ id: "wrong", place: "went-wrong", title: ofKind("What went wrong") }, out.length ? html`${out}` : "");
  }
  function combinationButton(c) { return EK.button("No. " + c.n, { kind: "secondary", size: "s", act: "details", arg: c.id, label: "Show combination " + c.n }); }
  /** A reason's combinations, each with the sentence of its own why, and one press from its drawer. */
  function reasonDrawer(key) {
    var reason = ((S.st.status.runs || {}).reasons || []).filter(function (x) { return x.key === key; })[0];
    if (!reason) return Promise.resolve();
    var st = S.st, group = st.group;
    return EK.get(EK.studyPath(S.st.slug, "/combinations" + S.runQ())).catch(function () { return {}; }).then(function (d) {
      if (!EK.isCurrent(st.gen) || S.st !== st || st.group !== group) return;  // the page, or the kind of case, was left
      var rows = {};
      (d.rows || []).forEach(function (row) { rows[row.id] = row; });
      function rowOf(id) { return rows[id] || (reason.ids || []).filter(function (i) { return i.id === id; })[0]; }
      EK.openDrawer({ title: reason.label, sub: EK.plural(reason.combinations, "combination"), wide: true,
        body: html`<p class="type-body">${reason.words}</p>${reason.todo ? html`<p class="type-small ink-2">${reason.todo}</p>` : ""}
          <ul class="reason-list">${(reason.ids || []).map(function (i) {
            return html`<li>${combinationButton(i)} <span class="type-small">${[(rows[i.id] || {}).round != null ? "round " + rows[i.id].round : "", (rows[i.id] || {}).why].filter(Boolean).join(" · ")}</span></li>`;
          })}</ul>`,
        acts: { details: function (el) { var id = el.getAttribute("data-arg"); return S.comboDrawer(id, rowOf(id)); } } });
    });
  }

  // ------------------------------------------------------------------ what it cost
  function whatItCost() {
    var s = S.st.status, t = s.time || {}, ran = s.ran, runs = s.runs || {}, spent = spentNow(), rows = [];
    function row(label, value, more) { rows.push(html`<dt>${label}</dt><dd><span class="cost-value">${value}</span>${more || ""}</dd>`); }
    // Of a run given more time the hours are one session's, and so is a live one's time used: what all of it ran, of no known whole.
    var used = (ran || {}).used || (s.continued && t.now_s != null ? EK.duration(t.now_s) : t.used), used_s = (ran || {}).used_s != null ? ran.used_s : t.used_s;
    var hours = s.continued ? null : t.hours;
    if (used) row("Time", used + (hours ? " of " + EK.hours(hours) : ""), EK.meter(used_s, hours ? hours * 3600 : 0));
    if (spent) {
      var money = spent.usd != null;
      row("AI", String(spent.line || "").replace(/^AI: /, ""), html`${money ? EK.meter(spent.usd, spent.cap_usd) : ""}<span class="card-note">${
        [money && spent.requests != null ? EK.plural(spent.requests, "request") : "", spent.tokens ? EK.plural(spent.tokens, "token") : ""].filter(Boolean).join(" · ")}</span>`);
    }
    if (runs.total) row("Runs", EK.int(runs.total) + " in the search · " + (runs.failed ? EK.int(runs.failed) : "none") + " failed");
    return EK.card({ id: "cost", title: ofKind("What it cost") }, rows.length ? html`<dl class="cost">${rows}</dl>` : "");
  }

  // ------------------------------------------------------------------ the figures
  /** Today's tables: each held-back case, each case it learned from, every measure on both. */
  function figures() {
    var r = S.resultsNow(), dir = (S.goalOf() || {}).direction, measure = (S.goalOf() || {}).label || "the measure";
    function value(v) { return EK.num(v) || "–"; }
    function fold(id, title, table) { return EK.fold({ id: "figures-" + id, label: title, open: isOpen("figures-" + id) }, table); }
    function cases(id, title, rows, change) {
      return fold(id, title, (rows || []).length ? html`<div class="cases-wrap"><table class="changed-table is-figures"><thead><tr><th>Case</th><th>Runs</th><th>Start</th><th>Best</th><th>${change}</th></tr></thead><tbody>
        ${rows.map(function (x) { return html`<tr><td class="mono">${x.case}</td><td>${x.runs}${x.failed ? " · " + x.failed + " failed" : ""}</td><td>${value(x.start)}</td><td>${value(x.best)}</td><td>${EK.change(x.change_pct, dir)}</td></tr>`; })}</tbody></table></div>` : "");
    }
    var parts = [cases("held", "Held-back cases", (r.by_case || {}).held, "Change in " + measure + " (mean of the paired runs)"),
      cases("learned", "Cases it learned from", (r.by_case || {}).learned, "Change in " + measure + " (of the means)"),
      fold("measures", "Every measure", (r.kpis || []).some(function (k) { return k.training.start != null || (k.test || {}).start != null; }) ? html`<div class="cases-wrap"><table class="changed-table is-figures"><thead><tr><th>Measure</th><th>Study cases</th><th>Held-back cases</th></tr></thead><tbody>
        ${r.kpis.map(function (k) { return html`<tr><td>${k.says}${k.unit ? " (" + k.unit + ")" : ""}</td><td>${value(k.training.start)} → ${value(k.training.best)}</td><td>${k.test ? value(k.test.start) + " → " + value(k.test.best) : "–"}</td></tr>`; })}</tbody></table></div>` : "")].filter(String);
    return EK.card({ id: "figures", title: ofKind("Figures"), sub: "start → best" }, parts.length ? html`<div class="folds">${parts}</div>` : "");
  }

  // ------------------------------------------------------------------ the files
  /** The files of a run that is over: its settings, summary, report and downloads. */
  function files() {
    var r = S.resultsNow();
    if (!S.st.results || S.st.status.phase !== "done" || S.unread()) return "";
    var dl = (r.downloads || []).map(function (x) {
      return EK.link(x.label, { href: EK.withToken(EK.studyPath(S.st.slug, "/download/" + EK.q(x.name) + "?run=" + EK.q(S.st.run) + S.groupQ())), download: true, icon: EK.gl("file", 18) });
    });
    var keepIt = S.decisionOf() !== "use", code = S.isCode(), notRun = !!S.finalOf().not_run;
    var title = code ? (keepIt ? "Code to keep" : "The code change to use") : (keepIt ? "Settings to keep" : "Settings to use");
    if (S.perGroup()) title += " · " + S.perGroup().group;  // a per-group run: the group shown, by its own verdict
    return EK.card({ id: "files", title: "Files", sub: title }, html`<div class="actions">${keepIt && S.hasExport("settings_json") ? EK.button("Show today’s settings", { act: "show-today" }) : ""}
        ${S.hasExport("settings_json") && !notRun ? EK.button(keepIt ? "Settings found, not recommended" : "Show the settings file", { kind: "secondary", act: "show-settings", cls: "btn-wraps" }) : ""}
        ${code && !S.isBakeoff() && r.best_id && S.combo(r.best_id) ? EK.button("Show the change", { kind: "secondary", act: "details", arg: r.best_id }) : ""}
        ${EK.button("Copy a summary", { kind: "secondary", act: "copy-summary" })}
        ${EK.link("Open the report", { href: S.reportHref(), target: "_blank" })}</div>
      <div class="link-row">${dl}${EK.link("Save the study as zip", { href: EK.withToken(EK.studyPath(S.st.slug, "/download/study")), download: true })}</div>`);
  }

  Object.assign(S, { theRun: theRun, spentNow: spentNow, reasonDrawer: reasonDrawer, caseDrawer: caseDrawer });
})();
