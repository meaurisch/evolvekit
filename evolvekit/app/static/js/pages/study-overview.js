/* evolvekit app: the Study page's Overview: the verdict per kind of case, every
   try by time, what to hand over and what to do next. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  function overview() {
    return html`${S.slot("kinds", groupVerdicts())}${S.slot("tries", triesView())}${S.slot("hand", handOver())}${S.slot("next", nextSteps())}`;
  }
  /** Every try by when it finished, with the best so far: the Tries plot and its legend. */
  function triesView() {
    var empty = S.noTries();
    if (empty) return empty;
    var t = S.st.tries, phone = EK.isPhone();
    var family = !!S.st.chosen && S.decisionOf() === "use", say = sayLine(t, family);
    var planH = S.isLive() && S.st.status.time && S.st.status.time.hours ? S.st.status.time.hours * 0.85 : 0;
    var p = EK.triesPlot(t, { W: S.viewWidth(), H: phone ? 250 : 380, phone: phone, chosen: S.st.chosen, family: family, keepWord: "starting point", planH: planH });
    S.plotPoints.push({ el: "tries", points: p.points });
    return html`${say ? html`<p class="type-body view-say">${say}</p>` : ""}${EK.raw(p.svg)}${EK.triesLegend(t, { family: family })}`;
  }
  /** One sentence over the Tries plot: what is new, or what is marked. */
  function sayLine(t, family) {
    if (family) return "The chosen combination and its family, back to the starting point.";
    if (S.st.chosen) {
      var r = S.st.results, final = (r && r.final) || {};
      var checked = S.st.status.phase === "done" && ["confirmed", "unclear", "worse", "single"].indexOf(final.state) >= 0 && S.st.chosen === r.best_id;
      return checked ? "The checked combination is marked." : "The selected combination is marked.";
    }
    var best = (t.best || []).slice(-1)[0], running = (t.running || []).length;
    if (!S.isLive() || !best) return "";
    var ago = Math.max(0, t.now_h - best.h);
    var when = best.id === t.base ? "" : ago < 1 ? "A new best " + Math.max(1, Math.round(ago * 60)) + " min ago." : "Nothing better for " + EK.hours(ago) + ".";
    return (when + (running ? " " + EK.plural(running, "try", "tries") + " running now." : "")).trim();
  }
  /** A per-group run's verdict, group by group: each group's mark, name, cases and its own line,
      verbatim (the verdict document's); the run's own line is the strip's. */
  function groupVerdicts() {
    var pg = S.perGroup();
    if (!pg || !(pg.groups || []).length) return "";
    return html`<section class="section" aria-labelledby="kinds-title"><h2 id="kinds-title">Per kind of case</h2>
      <ul class="group-verdicts">${pg.groups.map(function (g) {
        var mark = EK.markOf({ kind: g.decision === "pending" || g.decision === "stopped" ? "running" : "finished", decision: g.decision });
        var cases = g.cases || {};
        return html`<li>${EK.verdictMark(mark, 28)}<div><p class="type-body"><strong>${g.name}</strong>
          <span class="ink-2"> · ${EK.plural(cases.training || 0, "case")} to learn from, ${cases.test || 0} held back</span></p>
          <p class="type-small">${EK.figures(g.line || "")}</p></div></li>`;
      })}</ul>
      ${(pg.rule || []).length && S.st.status.phase === "done" ? html`<div class="sub-section"><h3>Which cases get which settings</h3>${pg.rule.map(function (line) { return html`<p class="type-small">${line}</p>`; })}</div>` : ""}</section>`;
  }
  function changedTable() {
    var ch = ((S.st.results || {}).changed || []).filter(function (c) { return c.changed; });
    if (S.isCode()) return codeChange(ch);
    // A search that did not run found nothing and kept nothing as best (persona p5, J1).
    var notRun = !!((S.st.results || {}).final || {}).not_run;
    if (!ch.length) return html`<p class="type-body ink-2">${notRun ? "Nothing: the search did not run." : (S.st.results || {}).is_seed ? "Nothing: the starting point stayed the best." : "No changes."}</p>`;
    return html`<div class="cases-wrap"><table class="changed-table"><thead><tr><th>Setting</th><th>Today</th><th>New</th></tr></thead><tbody>
      ${ch.map(function (c) { return html`<tr><td>${c.label || c.name}${c.help ? html`<br><span class="ink-2">${c.help}</span>` : ""}</td><td>${c.old_text}</td><td class="new">${c.new_text}</td></tr>`; })}</tbody></table></div>`;
  }
  /** A code study's hand-over: the change against today's code (its diff in lines, and Details for the
      diff itself); a bake-off's branches are on the page that shows them side by side. */
  function codeChange(ch) {
    var r = S.st.results || {};
    if (S.isBakeoff()) return html`<p class="type-body ink-2">Each branch’s own answer is on the page that shows them side by side.</p>`;
    // A code study's search that did not run: nothing found, nothing stayed best (persona p5 fix round 1, I1).
    if (!ch.length) return html`<p class="type-body ink-2">${(r.final || {}).not_run ? "Nothing: the search did not run." : r.is_seed ? "Nothing: today’s code stayed the best." : "No change to the code."}</p>`;
    var c = ch[0];
    return html`<div class="cases-wrap"><table class="changed-table"><thead><tr><th>Source</th><th>Today’s code</th><th>The change</th></tr></thead><tbody>
      <tr><td>${c.label || "The source"}</td><td class="mono">${c.old_text}</td><td class="new">${c.new_text}</td></tr></tbody></table></div>
      ${r.best_id && S.combo(r.best_id) ? html`<div class="actions">${EK.button("Show the change", { kind: "secondary", act: "details", arg: r.best_id })}</div>` : ""}`;
  }
  function handOver() {
    var r = S.st.results;
    if (!r || S.st.status.phase !== "done" || S.unread()) return "";
    var d = S.decisionOf();
    var dl = (r.downloads || []).map(function (x) {
      return EK.link(x.label, { href: EK.withToken(EK.studyPath(S.st.slug, "/download/" + EK.q(x.name) + "?run=" + EK.q(S.st.run) + S.groupQ())), download: true, icon: EK.gl("file", 18) });
    });
    var keepIt = d !== "use", code = S.isCode(), notRun = !!(r.final || {}).not_run;
    var title = code ? (keepIt ? "Code to keep" : "The code change to use") : (keepIt ? "Settings to keep" : "Settings to use");
    if (S.perGroup()) title += " · " + S.perGroup().group;  // a per-group run: the group shown, by its own verdict
    return html`<section class="section" aria-labelledby="hand-title"><h2 id="hand-title">${title}</h2>
      ${keepIt ? html`<p class="type-body strong">Nothing to change: ${EK.keepWords({ what: S.whatOf() }).replace(/^Keep /, "keep ")}${(r.context || {}).compared_with ? " (" + r.context.compared_with + ")" : ""}.</p>
        <p class="type-small ink-2">${notRun ? "The search did not run, so there is nothing it found to show."
          : code && S.isBakeoff() ? "Keep today’s code: no branch is shown to beat it."
          : code ? "Keep today’s code. Below it is the change that came closest: not proven on held-back cases, so not recommended."
          : "Hand over today’s settings. Below them is what the search found: not proven on held-back cases, so not recommended."}</p>` : ""}
      ${changedTable()}
      <div class="actions">${keepIt && S.hasExport("settings_json") ? EK.button("Show today’s settings", { act: "show-today" }) : ""}
        ${S.hasExport("settings_json") && !notRun ? EK.button(keepIt ? "Settings found, not recommended" : "Show the settings file", { kind: "secondary", act: "show-settings" }) : ""}
        ${EK.button("Copy a summary", { kind: "secondary", act: "copy-summary" })}
        ${EK.link("Open the report", { href: EK.withToken(EK.studyPath(S.st.slug, "/download/report?run=" + EK.q(S.st.run) + S.groupQ() + "&view=1")), target: "_blank" })}</div>
      <div class="link-row">${dl}${EK.link("Save the study as zip", { href: EK.withToken(EK.studyPath(S.st.slug, "/download/study")), download: true })}</div></section>`;
  }
  function nextSteps() {
    var s = S.st.status, out = [];
    S.continueActs("Continue for " + EK.hours(S.continueHours()) + " more").forEach(function (a) { out.push(EK.button(a.text, a)); });
    // A per-group run has one result per group, so no one result to start from (`s.group`).
    if ((s.phase === "done" || s.phase === "stopped") && !s.group) out.push(EK.button("Start a new study from this", { kind: "secondary", act: "next" }));
    // A run per kind of case is compared group by group on its own page, never as one side of a compare.
    if (!s.group) out.push(EK.link("Compare with…", { href: "#/compare?a=" + EK.q(S.st.slug + "/" + S.st.run) }));
    return html`<section class="section" aria-labelledby="next-title"><h2 id="next-title">What next</h2><div class="actions">${out}</div></section>`;
  }

  Object.assign(S, { overview: overview });
})();
