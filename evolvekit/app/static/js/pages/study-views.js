/* evolvekit app: the Study page's linked views with hover cards, and one chosen
   combination carried across them and shown in full in a drawer. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  // ------------------------------------------------------------------ a combination in words
  function combo(id) { return S.st.tries && S.st.tries.combinations.filter(function (c) { return c.id === id; })[0]; }
  function paramOf(name) { return (S.st.tries.parameters || []).filter(function (p) { return p.name === name; })[0]; }
  function labelOf(name) { var s = (S.st.h.settings || []).filter(function (x) { return x.name === name; })[0]; return s ? s.label || name : name; }
  function lookWords(c) {
    var t = S.st.tries;
    return c.full ? "Full look, " + EK.plural(t.cases.length, "case") : "Quick look, " + EK.plural(t.quick_cases || 0, "case");
  }
  /** What a code study's combination changes, from its `diff_stat`: "+3 −1 lines in solver.py". */
  function diffWords(stat) {
    var files = stat.files || [];
    if (!stat.added && !stat.removed && !files.length) return "No change: today’s code";
    var where = files.length === 1 ? " in " + String(files[0]).split("/").pop() : files.length ? " in " + EK.plural(files.length, "file") : "";
    return "+" + EK.int(stat.added || 0) + " −" + EK.int(stat.removed || 0) + " lines" + where;
  }
  /** A combination's diff as it is: monospace in its own scrolling box, added lines on
      the good tint, removed ones on the critical tint, hunk heads quiet, nothing else
      marked. Lines are read as `tree._lines` reads them: the hunk head's counts say
      where a hunk ends, so a removed "-- x" line is not taken for a file head. */
  function diffView(text) {
    var left = 0, right = 0, inHunk = false, rows = [];
    var lines = String(text).replace(/\r\n?/g, "\n").replace(/\n$/, "").split("\n");
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i], head = /^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@/.exec(line), mark = line.charAt(0), kind = "";
      if (head) {
        left = head[1] == null ? 1 : Number(head[1]); right = head[2] == null ? 1 : Number(head[2]);
        inHunk = true; kind = "diff-hunk";
      } else if ((left > 0 || right > 0) && (mark === "+" || mark === "-" || mark === " " || !line)) {
        if (mark !== "+") left--;
        if (mark !== "-") right--;
        kind = mark === "+" ? "diff-add" : mark === "-" ? "diff-del" : "";
      } else if (inHunk && (mark === "+" || mark === "-") && !/^(---|\+\+\+) /.test(line)) {
        kind = mark === "+" ? "diff-add" : "diff-del";  // past a short count, still the hunk's
      } else if (mark !== "\\") {
        left = right = 0; inHunk = false;
      }
      rows.push(kind ? html`<span class="${kind}">${line}</span>` : html`<span>${line}</span>`);
    }
    return html`<pre class="diff mono" tabindex="0"><span class="diff-body">${rows}</span></pre>`;
  }
  /** A search figure in the goal's own direction word ("4.8 % lower"), never "better": only the final check says that. */
  function searchChange(v) {
    if (v == null || !isFinite(v)) return "did not finish";
    return EK.change(v, (S.goalOf() || {}).direction) + " (not checked)";
  }
  function cardLines(p) {
    var c = combo(p.id);
    if (!c) return ["", ""];
    var head = "Combination " + c.n + " · round " + c.round;
    if (c.excluded) return [head + " · excluded", c.excluded, c.pct == null ? lookWords(c) : searchChange(c.pct)];
    if (p.cs) {
      var per = (c.cases[S.st.tries.full_stage] || {})[p.cs];
      if (per == null) { var stages = Object.keys(c.cases); for (var i = stages.length - 1; i >= 0; i--) if (c.cases[stages[i]][p.cs] != null) { per = c.cases[stages[i]][p.cs]; break; } }
      return [head, EK.shortCase(p.cs) + ": " + searchChange(per), lookWords(c)];
    }
    if (p.setting) {
      var meta = paramOf(p.setting) || { type: "" };
      return [head, labelOf(p.setting) + ": " + EK.valueText(meta, c.params[p.setting]), "Today: " + EK.valueText(meta, meta.default)];
    }
    return [head, c.failed || c.pct == null ? "Did not finish" : searchChange(c.pct), c.diff_stat ? diffWords(c.diff_stat) : lookWords(c)];
  }

  // ------------------------------------------------------------------ the views
  function viewWidth() {
    var panel = document.getElementById("view-panel");
    return Math.max(300, Math.round((panel && panel.clientWidth) || Math.min(1216, window.innerWidth - 64)));
  }
  var plotPoints = [];
  function viewHtml() {
    var t = S.st.tries, phone = EK.isPhone(), W = viewWidth();
    if (!t || !t.available || !t.combinations.length) {
      var s = S.st.status, msg = s.phase === "queued" ? "Waiting for its turn." : s.phase === "starting" || s.phase === "search" ? "The first tries land here soon." : "No tries to show.";
      plotPoints = [];
      return html`<div class="plot-empty"><p class="type-body">${msg}</p></div>`;
    }
    var family = !!S.st.chosen && S.decisionOf() === "use";
    var keepWord = "starting point";
    if (S.st.view === "tries") {
      var say = S.sayLine(t, family);
      var planH = S.isLive() && S.st.status.time && S.st.status.time.hours ? S.st.status.time.hours * 0.85 : 0;
      var p = EK.triesPlot(t, { W: W, H: phone ? 250 : 380, phone: phone, chosen: S.st.chosen, family: family, keepWord: keepWord, planH: planH });
      plotPoints = [{ el: "tries", points: p.points }];
      return html`${say ? html`<p class="type-body view-say">${say}</p>` : ""}${EK.raw(p.svg)}${EK.triesLegend(t, { family: family })}`;
    }
    if (S.st.view === "cases") {
      var cv = EK.casesView(Object.assign({}, t, caseGroupRows()), { W: W, phone: phone, chosen: S.st.chosen });
      plotPoints = [{ el: "cases", points: cv.points }];
      var weakest = null;
      Object.keys(cv.tallies).forEach(function (cs) { var v = cv.tallies[cs]; if (v[1] >= 6 && (!weakest || v[0] / v[1] < weakest[1])) weakest = [cs, v[0] / v[1], v]; });
      return html`<div class="cases-wrap">${EK.raw(cv.svg)}</div>
        <div class="plot-legend"><span><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3.2" style="fill:var(--ink-1)"/></svg>full look</span>
        <span><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3" style="fill:var(--surface-page);stroke:var(--line-edge)" stroke-width="1.3"/></svg>quick look</span>
        <span>right column: tries ahead of today on that case (not checked)</span></div>
        ${weakest ? html`<p class="type-small ink-2">Hardest case: ${EK.shortCase(weakest[0])}, ahead of today in ${weakest[2][0]} of ${weakest[2][1]} full looks (not checked).</p>` : ""}`;
    }
    if (S.st.view === "code") { plotPoints = []; return codeView(t); }
    if (!S.st.paramOrder || S.st.paramOrder.length !== (t.parameters || []).length) {
      S.st.paramOrder = (t.parameters || []).slice().sort(function (a, b) { return EK.settingWeight(t, b) - EK.settingWeight(t, a); }).map(function (p) { return p.name; });
    }
    var params = S.st.paramOrder.map(function (n) { return (t.parameters || []).filter(function (p) { return p.name === n; })[0]; }).filter(Boolean);
    var shown = S.st.showAllSettings ? params : params.slice(0, 6);
    var cols = phone ? 1 : W > 1100 ? 3 : 2, pw = Math.floor((W - (cols - 1) * 16) / cols) - 28;
    plotPoints = [];
    var panels = shown.map(function (p) {
      var sp = EK.settingsPanel(t, p, { W: pw, H: 236, chosen: S.st.chosen, label: labelOf(p.name) });
      plotPoints.push({ el: "setting", setting: p.name, points: sp.points });
      return html`<div class="setting-panel"><h3>${labelOf(p.name)}</h3><span class="type-small ink-2">${sp.good || "Today: " + EK.valueText(p, p.default)}</span>${EK.raw(sp.svg)}</div>`;
    });
    // The band in the goal's own direction word, and not checked: nothing claims "better" before the final check (J6).
    var g = S.goalOf() || {}, band = "values in tries over 1 % " + (g.direction === "higher" ? "higher" : "lower") + (g.says ? " " + g.says : "") + " (not checked)";
    return html`<p class="type-small ink-2">${EK.plural(params.length, "setting")} tuned, the ones that moved the result most first. The band: ${band}.</p>
      <div class="settings-grid">${panels}</div>
      ${params.length > 6 && !S.st.showAllSettings ? html`<p>${EK.link("Show all " + params.length, { act: "all-settings" })}</p>` : ""}`;
  }
  /** What the Cases view's badges read (`EK.casesBadges`): a per-group run's cases with their
      groups as the run grouped them, else the study's case rows (the group of groups.json). */
  function caseGroupRows() {
    var pg = S.perGroup();
    return { by_case: pg ? pg.case_groups || pg.by_case || [] : [], case_rows: (S.st.doc && S.st.doc.cases) || [] };
  }
  /** A code study's third view: what each combination changed in the source, the best first, then
      the newest. No figures here: they stay in Tries, on one base, so two views never disagree. */
  function codeView(t) {
    var r = S.st.results, done = S.decisionOf() && ["use", "keep", "worse", "single"].indexOf(S.decisionOf()) >= 0 && r && r.best_id;
    var bestId = done ? r.best_id : (S.st.status.best || {}).id;
    var all = t.combinations.filter(function (c) { return !c.base && c.diff_stat; })
      .sort(function (a, b) { return (b.id === bestId) - (a.id === bestId) || b.n - a.n; });
    if (!all.length) return html`<div class="plot-empty"><p class="type-body">No change to the code yet.</p></div>`;
    var shown = all.slice(0, 30);
    return html`<p class="type-small ink-2">${EK.plural(all.length, "combination")} tried, each a change to today’s code; its diff is one click away.</p>
      <div class="cases-wrap"><table class="changed-table"><thead><tr><th>Combination</th><th>What it changed</th><th><span class="sr-only">Details</span></th></tr></thead><tbody>
      ${shown.map(function (c) {
        var mark = c.id === bestId ? (done ? " · the one the final check checked" : " · best so far, not checked") : "";
        return html`<tr><td>No. ${c.n} · round ${c.round}${c.failed ? " · did not finish" : ""}${mark ? html`<br><span class="ink-2">${mark.slice(3)}</span>` : ""}</td>
          <td>${diffWords(c.diff_stat)}</td><td>${EK.button("Details", { kind: "quiet", size: "s", act: "details", arg: c.id, label: "Details of combination " + c.n })}</td></tr>`;
      })}</tbody></table></div>
      ${all.length > shown.length ? html`<p class="type-small ink-2">${all.length - shown.length} older not shown.</p>` : ""}`;
  }

  // ------------------------------------------------------------------ the chosen combination
  function chipHtml() {
    var c = chosenCombo();
    return html`${EK.chosenChip(c, chipFigure(c))}${c ? EK.button("Details", { kind: "quiet", size: "s", act: "details", arg: c.id, label: "Details of combination " + c.n }) : ""}`;
  }
  /** The chip's figure: the verdict document's `learned_from` (`learned_pct`) for the best combination,
      the strip's best so far for it while the run searches, else its own. */
  function chipFigure(c) {
    var r = S.st.results, best = c && r && r.best_id === c.id && r.learned_pct != null;
    var now = c && S.st.status && S.isLive() && S.st.status.best && S.st.status.best.id === c.id && S.st.status.best.pct != null;
    return { pct: best ? r.learned_pct : now ? S.st.status.best.pct : null, direction: (S.goalOf() || {}).direction,
      after: c ? chipAfter(S.decisionOf(), r && r.best_id, c, ["done", "stopped", "failed"].indexOf(S.st.status.phase) >= 0) : null };
  }
  /** Once the final check has decided, the chip says no figure (a figure there reads as a live search):
      on the combination it checked, the decision ("final check: keep"); on any other, nothing. Null
      while a search is live, and the chip says the figure, not checked. A skipped, stopped or missing
      check, or a run that ended without one, says no figure either. */
  function chipAfter(decision, checkedId, c, finished) {
    var word = { use: "use it", keep: "keep", worse: "worse", single: "one case" }[decision];
    if (!word) return decision || finished ? "" : null;
    return c && c.id === checkedId ? "final check: " + word : "";
  }
  function chosenCombo() { var c = S.st.chosen && combo(S.st.chosen); return c && !c.base ? c : null; }

  // ------------------------------------------------------------------ hover cards, taps and the keyboard
  function wirePlots(panel) {
    EK.$$("svg[data-plot]", panel).forEach(function (svg) {
      var group = plotPoints.filter(function (g) { return g.el === svg.getAttribute("data-plot") && (!g.setting || g.setting === svg.getAttribute("data-setting")); })[0];
      if (!group) return;
      var pts = group.points.slice().sort(function (a, b) { return a.x - b.x || a.y - b.y; });
      var vb = svg.viewBox.baseVal, cursor = -1;
      function scale() { var r = svg.getBoundingClientRect(); return { r: r, s: r.width / vb.width }; }
      function nearest(ev) {
        var m = scale(), x = (ev.clientX - m.r.left) / m.s, y = (ev.clientY - m.r.top) / m.s, best = null, bd = (ev.pointerType === "touch" ? 22 : 14) / m.s;
        pts.forEach(function (p, i) { var dd = Math.hypot(p.x - x, p.y - y); if (dd < bd) { bd = dd; best = i; } });
        return best;
      }
      function show(i, pinned) {
        if (i == null || !pts[i]) { hide(); return; }
        var p = pts[i], m = scale(), host = document.getElementById("view-panel"), hr = host.getBoundingClientRect();
        var left = m.r.left - hr.left + p.x * m.s + 16, top = m.r.top - hr.top + p.y * m.s - 100;
        if (left + 260 > hr.width) left = Math.max(0, m.r.left - hr.left + p.x * m.s - 264);
        if (top < 0) top = m.r.top - hr.top + p.y * m.s + 16;
        var old = document.getElementById("hover-card");
        if (old) old.remove();
        var c = combo(p.id), chosen = S.st.chosen === p.id;
        host.insertAdjacentHTML("beforeend", String(EK.hoverCard(cardLines(p), { hint: chosen ? "Followed · Enter to stop" : (EK.isPhone() ? "Tap Follow to keep it" : "Click to follow it"), close: !!pinned })));
        var card = document.getElementById("hover-card");
        card.style.left = left + "px"; card.style.top = top + "px";
        if (pinned) {
          card.classList.add("is-pinned");
          card.insertAdjacentHTML("beforeend", String(html`<span class="actions">${EK.button(chosen ? "Stop following" : "Follow it", { kind: "secondary", size: "s", act: chosen ? "unchoose" : "choose", arg: p.id })}
            ${EK.button("Details", { kind: "quiet", size: "s", act: "details", arg: p.id })}</span>`));
        }
        svg.setAttribute("aria-describedby", "hover-card");
        S.st.hover = { svg: svg, i: i };
        void c;
      }
      function hide() {
        var old = document.getElementById("hover-card");
        if (old) old.remove();
        svg.removeAttribute("aria-describedby");
        S.st.hover = null;
      }
      svg.addEventListener("pointermove", function (ev) { if (ev.pointerType !== "touch") show(nearest(ev)); });
      svg.addEventListener("pointerleave", function (ev) { if (ev.pointerType !== "touch") hide(); });
      svg.addEventListener("click", function (ev) {
        var i = nearest(ev);
        if (i == null) { hide(); return; }
        if (EK.isPhone() || ev.pointerType === "touch") { show(i, true); return; }
        choose(pts[i].id);
      });
      svg.addEventListener("keydown", function (ev) {
        if (!pts.length) return;
        if (ev.key === "ArrowRight" || ev.key === "ArrowDown") { cursor = Math.min(pts.length - 1, cursor + 1); show(cursor); ev.preventDefault(); }
        else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp") { cursor = Math.max(0, cursor < 0 ? 0 : cursor - 1); show(cursor); ev.preventDefault(); }
        else if (ev.key === "Home") { cursor = 0; show(cursor); ev.preventDefault(); }
        else if (ev.key === "End") { cursor = pts.length - 1; show(cursor); ev.preventDefault(); }
        else if ((ev.key === "Enter" || ev.key === " ") && cursor >= 0) { ev.preventDefault(); var id = pts[cursor].id; if (S.st.chosen === id) unchoose(); else choose(id); }
      });
      svg.addEventListener("blur", function () { setTimeout(function () { if (!document.activeElement || !document.activeElement.closest || !document.activeElement.closest("#hover-card")) hide(); }, 0); });
    });
  }
  function hoverEscape() {
    var card = document.getElementById("hover-card");
    if (!card) return false;
    card.remove();
    return true;
  }
  function choose(id) {
    S.st.chosen = id; S.st.chosenSet = true;
    S.st.lastPlot = "";
    S.drawView();
  }
  function unchoose() { S.st.chosen = null; S.st.chosenSet = true; S.st.lastPlot = ""; S.drawView(); }

  // ------------------------------------------------------------------ one combination in full
  /** One combination in full: what it changed, how it did case by case, and the output of its failed runs. */
  function comboDrawer(id) {
    var c = combo(id);
    if (!c) return;
    return EK.get(EK.studyPath(S.st.slug, "/tries/" + EK.q(id) + S.runQ())).then(function (d) {
      var params = (d.parameters || []).filter(function (p) { return p.changed; });
      var per = c.cases[S.st.tries.full_stage] || c.cases[Object.keys(c.cases).slice(-1)[0]] || {};
      var failed = (d.evaluations || []).filter(function (e) { return String(e.ok) === "false" || e.ok === false; });
      var parent = d.parent_id && combo(d.parent_id);
      var body = html`<p class="type-body strong">${c.excluded ? "Excluded: " + c.excluded : c.failed || c.pct == null ? "Did not finish" : EK.capital(EK.change(chipFigure(c).pct != null ? chipFigure(c).pct : c.pct, chipFigure(c).direction)) + " on the cases it learned from"
          + (chipFigure(c).after ? "; the final check’s verdict is the answer" : ", not checked")}</p>
        <p class="type-small ink-2">${lookWords(c)}${parent ? " · comes from combination " + (parent.base ? (c.diff_stat ? "0, today’s code" : "0, today’s settings") : parent.n) : ""}</p>
        <div class="sub-section"><h3 class="type-heading">What it changed</h3>
          ${c.diff_stat ? html`<p class="type-small ink-2">${diffWords(c.diff_stat)}</p>` : ""}
          ${d.diff ? diffView(d.diff) : d.diff === "" ? "" : params.length ? html`<div class="cases-wrap"><table class="changed-table"><thead><tr><th>Setting</th><th>Today</th><th>This one</th></tr></thead><tbody>
            ${params.map(function (p) { return html`<tr><td>${labelOf(p.name)}</td><td>${EK.valueText(p, p.default)}</td><td class="new">${EK.valueText(p, p.value)}</td></tr>`; })}</tbody></table></div>`
            : html`<p class="type-small ink-2">Nothing: these are today’s settings.</p>`}</div>
        <div class="sub-section"><h3 class="type-heading">Case by case</h3><div class="cases-wrap"><table class="changed-table"><tbody>
          ${Object.keys(per).sort().map(function (cs) { return html`<tr><td class="mono">${cs}</td><td>${EK.change(per[cs], chipFigure(c).direction)}</td></tr>`; })}</tbody></table></div></div>
        ${failed.length ? html`<div class="sub-section"><h3 class="type-heading">${EK.plural(failed.length, "failed run")}</h3>
          ${failed.slice(0, 6).map(function (e) {
            var out = (e.stderr_tail || e.stdout_tail || "").trim();
            return html`<div class="sub-section"><p class="type-small"><span class="mono">${e.instance}</span> · ${e.stage} · ${e.failure || "failed"}${e.duration_s ? " after " + EK.duration(Number(e.duration_s)) : ""}</p>
              ${out ? html`<pre class="code">${out}</pre>` : html`<p class="type-small ink-2">It printed nothing.</p>`}
              ${e.argv ? html`<details class="more-detail"><summary>How it was started</summary><pre class="code">${Array.isArray(e.argv) ? e.argv.join(" ") : e.argv}</pre></details>` : ""}</div>`;
          })}</div>` : ""}`;
      EK.openDrawer({ title: "Combination " + c.n + " · round " + c.round, wide: true, body: body });
    }).catch(EK.fail);
  }

  Object.assign(S, { combo: combo, labelOf: labelOf, viewHtml: viewHtml, chipHtml: chipHtml, wirePlots: wirePlots,
    hoverEscape: hoverEscape, choose: choose, unchoose: unchoose, comboDrawer: comboDrawer });
})();
