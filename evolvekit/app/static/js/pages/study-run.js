/* evolvekit app: the Study page's The run: its set-up, its figures on every
   case, how it went, what went wrong, and its files. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  /** What the AI spent of its cap: the verdict's figure (`r.spent`) once there is one, the live one
      (`s.spent`) before it; null for a run without AI. A fact, not a claim. */
  function spentNow() {
    var r = S.st.results, s = S.st.status;
    return (r && r.spent) || (s.spent && s.spent.line ? s.spent : null);
  }
  function theRun() {
    var parts = details().concat(handOver()).filter(function (part) { return String(part); });
    if (!parts.length) return S.slot("run", html`<div class="plot-empty"><p class="type-body">Nothing to show yet.</p></div>`);
    return html`${parts.map(function (part, i) { return S.slot("run-" + i, part); })}`;
  }
  /** The run in parts, each a slot of the tab. */
  function details() {
    var r = S.st.results, s = S.st.status;
    var parts = [];
    var spent = spentNow();
    if (!r && spent) parts.push(html`<p class="type-small">${spent.line}</p>`);
    if (r) {
      var c = r.context || {};
      parts.push(html`<div class="facts-grid">
        <div class="fact"><span class="type-label">Time per case</span><span>${EK.duration(c.time_per_case_s)}</span></div>
        <div class="fact"><span class="type-label">Time in total</span><span>${EK.hours(c.hours)}${c.took ? " · took " + c.took : ""}</span></div>
        <div class="fact"><span class="type-label">Combinations</span><span>${c.tried != null ? EK.int(Math.max(0, c.tried - 1)) + " tried, plus " + (S.whatOf() === "code" ? "today’s code" : S.whatOf() === "data" ? "the data as it is" : "today’s settings") : ""}</span></div>
        <div class="fact"><span class="type-label">Starting point</span><span>${c.compared_with || ""}</span></div>
        ${spent ? html`<div class="fact"><span class="type-label">AI spend</span><span>${spent.line}</span></div>` : ""}</div>`);
      // How much of the plan ran, when less did: the verdict document's own sentence.
      if (r.how_it_ran) parts.push(html`<p class="type-small">${r.how_it_ran}</p>`);
      // A search that settled: where the time it saved went, in the verdict's own words.
      if (r.saved_line) parts.push(html`<p class="type-small">${r.saved_line}</p>`);
      if (r.final && r.final.next) parts.push(html`<p class="type-small ink-2">${r.final.next}</p>`);
      if (r.final && r.final.read_twice) parts.push(html`<p class="type-small ink-2">${r.final.read_twice}</p>`);
      if (r.final && r.final.recheck) parts.push(html`<div class="actions">${EK.button(r.final.recheck.label, { kind: r.final.recheck.over ? "quiet" : "secondary", act: "recheck" })}</div><p class="type-small ink-2">${r.final.recheck.why}</p>`);
      var dir = (S.goalOf() || {}).direction, measure = (S.goalOf() || {}).label || "the measure";
      var table = function (title, rows, change) {
        if (!rows || !rows.length) return "";
        return html`<div class="sub-section"><h3>${title}</h3><div class="cases-wrap"><table class="changed-table"><thead><tr><th>Case</th><th>Runs</th><th>Start</th><th>Best</th><th>${change}</th></tr></thead><tbody>
          ${rows.map(function (x) { return html`<tr><td class="mono">${x.case}</td><td>${x.runs}${x.failed ? " · " + x.failed + " failed" : ""}</td><td>${EK.num(x.start)}</td><td>${EK.num(x.best)}</td><td>${EK.change(x.change_pct, dir)}</td></tr>`; })}</tbody></table></div></div>`;
      };
      parts.push(table("Held-back cases", (r.by_case || {}).held, "Change in " + measure + " (mean of the paired runs)"),
        table("Cases it learned from", (r.by_case || {}).learned, "Change in " + measure + " (of the means)"));
      if ((r.kpis || []).length) {
        parts.push(html`<div class="sub-section"><h3>Every measure</h3><div class="cases-wrap"><table class="changed-table"><thead><tr><th>Measure</th><th>Study cases</th><th>Held-back cases</th></tr></thead><tbody>
          ${r.kpis.map(function (k) { return html`<tr><td>${k.says}${k.unit ? " (" + k.unit + ")" : ""}</td><td>${EK.num(k.training.start)} → ${EK.num(k.training.best)}</td><td>${k.test ? EK.num(k.test.start) + " → " + EK.num(k.test.best) : "–"}</td></tr>`; })}</tbody></table></div>
          ${(r.rules || []).length ? html`<p class="type-small ink-2">Rules: ${r.rules.join(" · ")}</p>` : ""}</div>`);
      }
    }
    // A run whose process is gone: its strip says why in a sentence (`life.why`), here is the whole text.
    var lost = (s.life || {}).why && s.error;
    if ((s.failures || []).length || lost) {
      var failing = S.st.tries && (s.failures || []).length ? S.st.tries.combinations.filter(function (c) { return c.failed_runs; }).slice(-12).reverse() : [];
      parts.push(html`<div class="sub-section"><h3 id="went-wrong" tabindex="-1">What went wrong</h3>${lost ? html`<pre class="strip-error">${s.error}</pre>` : ""}
        ${(s.failures || []).map(function (fl) { return EK.notice("warning", fl.count + " × " + fl.message + (fl.todo ? " " + fl.todo : "")); })}
        ${failing.length ? html`<p class="type-small ink-2">Show the output of a combination with failed runs:</p><div class="actions">${failing.map(function (c) {
          return EK.button("No. " + c.n, { kind: "secondary", size: "s", act: "details", arg: c.id, label: "Show combination " + c.n + " and its failed runs" });
        })}</div>` : ""}</div>`);
    }
    if (s.gated_line) parts.push(html`<p class="type-small ink-2">${s.gated_line}</p>`);
    // With goals in order of importance it can say that nothing was found beside where the best was found: then it is left out.
    if (s.best && s.best.line && !S.isLive() && !(s.best.found && S.viewKeys().indexOf("tradeoff") >= 0)) parts.push(html`<p class="type-small ink-2">${s.best.line}</p>`);
    return parts;
  }

  /** The files of a run that is over: its settings, summary, report and downloads. */
  function handOver() {
    var r = S.st.results;
    if (!r || S.st.status.phase !== "done" || S.unread()) return "";
    var dl = (r.downloads || []).map(function (x) {
      return EK.link(x.label, { href: EK.withToken(EK.studyPath(S.st.slug, "/download/" + EK.q(x.name) + "?run=" + EK.q(S.st.run) + S.groupQ())), download: true, icon: EK.gl("file", 18) });
    });
    var keepIt = S.decisionOf() !== "use", code = S.isCode(), notRun = !!(r.final || {}).not_run;
    var title = code ? (keepIt ? "Code to keep" : "The code change to use") : (keepIt ? "Settings to keep" : "Settings to use");
    if (S.perGroup()) title += " · " + S.perGroup().group;  // a per-group run: the group shown, by its own verdict
    return html`<section class="section" aria-labelledby="hand-title"><h2 id="hand-title">${title}</h2>
      <div class="actions">${keepIt && S.hasExport("settings_json") ? EK.button("Show today’s settings", { act: "show-today" }) : ""}
        ${S.hasExport("settings_json") && !notRun ? EK.button(keepIt ? "Settings found, not recommended" : "Show the settings file", { kind: "secondary", act: "show-settings" }) : ""}
        ${code && !S.isBakeoff() && r.best_id && S.combo(r.best_id) ? EK.button("Show the change", { kind: "secondary", act: "details", arg: r.best_id }) : ""}
        ${EK.button("Copy a summary", { kind: "secondary", act: "copy-summary" })}
        ${EK.link("Open the report", { href: S.reportHref(), target: "_blank" })}</div>
      <div class="link-row">${dl}${EK.link("Save the study as zip", { href: EK.withToken(EK.studyPath(S.st.slug, "/download/study")), download: true })}</div></section>`;
  }

  Object.assign(S, { theRun: theRun });
})();
