/* evolvekit app: what the Study page's tabs hold (`viewHtml`): Settings, Cases
   and Code here, Overview, Combinations and The run in files of their own; the
   plots' cards, taps and keys (`drawPlots`); and one combination in full in a
   drawer (`comboDrawer`). */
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
    // Once the final check decided, the one it checked carries its word, and no other card a judgement.
    var pct = EK.changeOf(c), row = S.rowOf(c.id) || c, word = S.unread() ? "" : EK.checkedWord(row.checked);
    var head = "Combination " + c.n + " · round " + row.round + (word ? " · " + word : "");
    if (c.excluded) return [head + " · left out", c.excluded, pct == null ? lookWords(c) : searchChange(pct)];
    if (p.cs) {
      var per = (c.cases[S.st.tries.full_stage] || {})[p.cs];
      if (per == null) { var stages = Object.keys(c.cases); for (var i = stages.length - 1; i >= 0; i--) if (c.cases[stages[i]][p.cs] != null) { per = c.cases[stages[i]][p.cs]; break; } }
      return [head, EK.shortCase(p.cs) + ": " + searchChange(per), lookWords(c)];
    }
    if (p.setting) {
      var meta = paramOf(p.setting) || { type: "" };
      return [head, labelOf(p.setting) + ": " + EK.valueText(meta, c.params[p.setting]), "Today: " + EK.valueText(meta, meta.default)];
    }
    var said = c.failed || pct == null ? "Did not finish" : word ? EK.change(pct, (S.goalOf() || {}).direction) + " on the cases it learned from" : searchChange(pct);
    return [head, said, c.diff_stat ? diffWords(c.diff_stat) : lookWords(c)];
  }

  // ------------------------------------------------------------------ the views
  function viewWidth() {
    var panel = document.getElementById("view-panel");
    return Math.max(300, Math.round((panel && panel.clientWidth) || Math.min(1216, window.innerWidth - 64)));
  }
  /** The tabs whose content is designed next: one sentence each. */
  var RESERVED = { tradeoff: "Designed next: the trade-off between your goals.", ai: "Designed next: what the AI proposed, and what came of it." };
  /** The points of the plots on screen: [{el, setting, points}], for `drawPlots`. */
  S.plotPoints = [];
  /** What a tab holds. Its parts are slots (`S.slot`): a poll redraws the ones that changed. */
  function viewHtml(view) {
    S.plotPoints = [];
    if (view === "overview") return S.overview();
    if (view === "combinations") return S.combinationsHtml();
    if (view === "run") return S.theRun();
    return S.slot("view", RESERVED[view] ? EK.reservedPlace(RESERVED[view]) : viewBody(view));
  }
  /** What a plot's place says before there are tries; nothing once there are. */
  function noTries() {
    var t = S.st.tries, s = S.st.status;
    if (t && t.available && t.combinations.length) return "";
    var msg = s.phase === "queued" ? "Waiting for its turn." : s.phase === "starting" || s.phase === "search" ? "The first tries land here soon." : "No tries to show.";
    return html`<div class="plot-empty"><p class="type-body">${msg}</p></div>`;
  }
  /** What is marked in the plots: what is picked, and the combination the final check checked. */
  function marksNow() {
    var row = S.unread() ? null : ((S.st.combos || {}).rows || []).filter(function (r) { return r.checked; })[0];
    return { picks: S.picks(), checked: row ? row.id : null, use: !!row && row.checked === "use" };
  }
  function viewBody(view) {
    var t = S.st.tries, phone = EK.isPhone(), W = viewWidth(), plotPoints = S.plotPoints, marks = marksNow();
    var empty = noTries();
    if (empty) return empty;
    if (view === "cases") {
      var cv = EK.casesView(Object.assign({}, t, caseGroupRows()), { W: W, phone: phone, picks: marks.picks, checked: marks.checked, use: marks.use });
      plotPoints.push({ el: "cases", points: cv.points });
      var weakest = null;
      Object.keys(cv.tallies).forEach(function (cs) { var v = cv.tallies[cs]; if (v[1] >= 6 && (!weakest || v[0] / v[1] < weakest[1])) weakest = [cs, v[0] / v[1], v]; });
      return html`<div class="cases-wrap">${EK.raw(cv.svg)}</div>
        <div class="plot-legend"><span><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3.2" style="fill:var(--ink-1)"/></svg>full look</span>
        <span><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3" style="fill:var(--surface-page);stroke:var(--line-edge)" stroke-width="1.3"/></svg>quick look</span>
        <span>right column: tries ahead of today on that case (not checked)</span></div>
        ${weakest ? html`<p class="type-small ink-2">Hardest case: ${EK.shortCase(weakest[0])}, ahead of today in ${weakest[2][0]} of ${weakest[2][1]} full looks (not checked).</p>` : ""}`;
    }
    if (view === "code") return codeView(t);
    if (!S.st.paramOrder || S.st.paramOrder.length !== (t.parameters || []).length) {
      S.st.paramOrder = (t.parameters || []).slice().sort(function (a, b) { return EK.settingWeight(t, b) - EK.settingWeight(t, a); }).map(function (p) { return p.name; });
    }
    var params = S.st.paramOrder.map(function (n) { return (t.parameters || []).filter(function (p) { return p.name === n; })[0]; }).filter(Boolean);
    var shown = S.st.showAllSettings ? params : params.slice(0, 6);
    var cols = phone ? 1 : W > 1100 ? 3 : 2, pw = Math.floor((W - (cols - 1) * 16) / cols) - 28;
    var panels = shown.map(function (p) {
      var sp = EK.settingsPanel(t, p, { W: pw, H: 236, picks: marks.picks, checked: marks.checked, use: marks.use, label: labelOf(p.name), direction: (S.goalOf() || {}).direction });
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
  /** A code study's Code in place of Settings: what each combination changed in the source, the best first,
      then the newest. No figures here: they stay on Overview, on one base, so two tabs never disagree. */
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

  // ------------------------------------------------------------------ a combination's figure
  /** A combination's one figure (`EK.changeOf`), which for the best is the strip's and the verdict's, in the goal's direction;
      `after` is what stands in place of *not checked* (`afterCheck`). */
  function figureOf(c) {
    var r = S.st.results;
    return { pct: EK.changeOf(c), direction: (S.goalOf() || {}).direction,
      after: afterCheck(S.decisionOf(), r && r.best_id, c, ["done", "stopped", "failed"].indexOf(S.st.status.phase) >= 0) };
  }
  /** Once the final check has decided: on the combination it checked the decision ("final check: keep"); on any other,
      nothing. Null while a search is live: the figure is not checked. A skipped, stopped or missing check, or a run that
      ended without one, says nothing either. */
  function afterCheck(decision, checkedId, c, finished) {
    if (["use", "keep", "worse", "single"].indexOf(decision) < 0) return decision || finished ? "" : null;
    return c && c.id === checkedId ? EK.checkedWord(decision) : "";
  }

  // ------------------------------------------------------------------ hover cards, taps and the keyboard
  function drawPlots(panel) {
    EK.$$("svg[data-plot]", panel).forEach(function (svg) {
      var group = S.plotPoints.filter(function (g) { return g.el === svg.getAttribute("data-plot") && (!g.setting || g.setting === svg.getAttribute("data-setting")); })[0];
      if (!group) return;
      var pts = group.points.slice().sort(function (a, b) { return a.x - b.x || a.y - b.y; });
      var vb = svg.viewBox.baseVal, cursor = -1;
      function scale() { var r = svg.getBoundingClientRect(); return { r: r, s: r.width / vb.width }; }
      function nearest(ev) {
        var m = scale(), x = (ev.clientX - m.r.left) / m.s, y = (ev.clientY - m.r.top) / m.s, best = null, bd = (ev.pointerType === "touch" ? 22 : 14) / m.s;
        pts.forEach(function (p, i) { var dd = Math.hypot(p.x - x, p.y - y); if (dd < bd) { bd = dd; best = i; } });
        return best;
      }
      /** The card of a dot; pinned (a click, a tap, Enter) it stays, with what can be done with the combination. */
      function show(i, pinned) {
        if (i == null || !pts[i]) { hide(); return; }
        var p = pts[i], m = scale(), host = document.getElementById("view-panel"), hr = host.getBoundingClientRect();
        var left = m.r.left - hr.left + p.x * m.s + 16, top = m.r.top - hr.top + p.y * m.s - 100;
        if (left + 260 > hr.width) left = Math.max(0, m.r.left - hr.left + p.x * m.s - 264);
        if (top < 0) top = m.r.top - hr.top + p.y * m.s + 16;
        var old = document.getElementById("hover-card");
        if (old) old.remove();
        var picked = S.picks().indexOf(p.id) >= 0;
        host.insertAdjacentHTML("beforeend", String(EK.hoverCard(cardLines(p), { hint: pinned ? "" : "Click to pick or open it", close: !!pinned })));
        var card = document.getElementById("hover-card");
        card.style.left = left + "px"; card.style.top = top + "px";
        if (pinned) {
          card.classList.add("is-pinned");
          card.insertAdjacentHTML("beforeend", String(html`<span class="actions">${EK.button(picked ? "Unpick" : "Pick it", { kind: "secondary", size: "s", act: picked ? "unpick" : "pick", arg: p.id })}
            ${EK.button("Details", { kind: "quiet", size: "s", act: "details", arg: p.id })}</span>`));
        }
        svg.setAttribute("aria-describedby", "hover-card");
        S.st.hover = { svg: svg, i: i, pinned: !!pinned };
      }
      /** Whether a card is pinned: the pointer passing over other dots, of any plot, leaves it. */
      function pinned() { return !!(S.st.hover && S.st.hover.pinned); }
      function hide() {
        var old = document.getElementById("hover-card");
        if (old) old.remove();
        (S.st.hover || { svg: svg }).svg.removeAttribute("aria-describedby");
        S.st.hover = null;
        S.drawWaiting();
      }
      svg.addEventListener("pointermove", function (ev) { if (ev.pointerType !== "touch" && !pinned()) show(nearest(ev)); });
      svg.addEventListener("pointerleave", function (ev) { if (ev.pointerType !== "touch" && !pinned()) hide(); });
      svg.addEventListener("click", function (ev) {
        var i = nearest(ev);
        if (i == null) hide(); else show(i, true);
      });
      svg.addEventListener("keydown", function (ev) {
        if (!pts.length) return;
        if (ev.key === "ArrowRight" || ev.key === "ArrowDown") { cursor = Math.min(pts.length - 1, cursor + 1); show(cursor); ev.preventDefault(); }
        else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp") { cursor = Math.max(0, cursor < 0 ? 0 : cursor - 1); show(cursor); ev.preventDefault(); }
        else if (ev.key === "Home") { cursor = 0; show(cursor); ev.preventDefault(); }
        else if (ev.key === "End") { cursor = pts.length - 1; show(cursor); ev.preventDefault(); }
        else if ((ev.key === "Enter" || ev.key === " ") && cursor >= 0) {
          ev.preventDefault();
          show(cursor, true);
          var first = EK.$("#hover-card button[data-act='pick'], #hover-card button[data-act='unpick']");
          if (first) first.focus({ preventScroll: true });
        }
      });
      svg.addEventListener("blur", function () { setTimeout(function () { if (!pinned() && (!document.activeElement || !document.activeElement.closest || !document.activeElement.closest("#hover-card"))) hide(); }, 0); });
    });
  }
  function hoverEscape() {
    var card = document.getElementById("hover-card"), of = S.st.hover;
    S.st.hover = null;
    S.drawWaiting();
    if (!card) return false;
    if (of && card.contains(document.activeElement)) of.svg.focus({ preventScroll: true });
    card.remove();
    return true;
  }

  // ------------------------------------------------------------------ one combination in full
  /** One combination in full: what it changed, how it did case by case, and the output of its failed runs. One that was never
      measured is not among the tries: its row of the combinations says its number, its round and why. The last press opens its
      drawer, on the page and the kind of case it was pressed on; what another asked for is dropped. */
  function comboDrawer(id) {
    var st = S.st, group = st.group, shown = ((st.status || {}).group || {}).name, turn = st.drawerTurn = (st.drawerTurn || 0) + 1;
    if (group && shown && group !== shown) return;  // another kind of case is on its way: what was pressed is of the one before
    function over() { return S.st !== st || !EK.isCurrent(st.gen) || st.group !== group || st.drawerTurn !== turn; }
    var row = S.rowOf(id), known = combo(id), c = known || (row && { id: id, n: row.n, round: row.round, cases: {}, diff_stat: row.diff_stat });
    if (!c) return;
    return EK.get(EK.studyPath(S.st.slug, "/tries/" + EK.q(id) + S.runQ())).then(function (d) {
      if (over()) return;
      var params = (d.parameters || []).filter(function (p) { return p.changed; }), kept = (d.parameters || []).filter(function (p) { return !p.changed; });
      var per = c.cases[(S.st.tries || {}).full_stage] || c.cases[Object.keys(c.cases).slice(-1)[0]] || {};
      var failed = (d.evaluations || []).filter(function (e) { return String(e.ok) === "false" || e.ok === false; });
      var parent = d.parent_id && combo(d.parent_id);
      var body = html`<p class="type-body strong">${!known ? row.why || "No result of it is kept." : c.base && !c.failed ? "What every combination is compared with." : c.excluded ? "Left out: " + c.excluded : c.failed || figureOf(c).pct == null ? "Did not finish" : EK.capital(EK.change(figureOf(c).pct, figureOf(c).direction)) + " on the cases it learned from"
          + (figureOf(c).after ? "; the final check’s verdict is the answer" : ", not checked")}</p>
        <p class="type-small ink-2">${known ? lookWords(c) + (parent ? " · " : "") : ""}${parent ? "comes from combination " + (parent.base ? (c.diff_stat ? "0, today’s code" : "0, today’s settings") : parent.n) : ""}</p>
        <div class="sub-section"><h3 class="type-heading">What it changed</h3>
          ${c.diff_stat ? html`<p class="type-small ink-2">${diffWords(c.diff_stat)}</p>` : ""}
          ${d.diff ? diffView(d.diff) : d.diff === "" ? "" : params.length ? html`<div class="cases-wrap"><table class="changed-table"><thead><tr><th>Setting</th><th>Today</th><th>This one</th></tr></thead><tbody>
            ${params.map(function (p) { return html`<tr><td>${labelOf(p.name)}</td><td>${EK.valueText(p, p.default)}</td><td class="new">${EK.valueText(p, p.value)}</td></tr>`; })}</tbody></table></div>`
            : html`<p class="type-small ink-2">${known ? "Nothing: these are today’s settings." : "The run kept no values of it."}</p>`}
          ${!d.diff && kept.length ? html`<h4 class="type-label ink-2">As today</h4><div class="cases-wrap"><table class="changed-table"><tbody>
            ${kept.map(function (p) { return html`<tr><td>${labelOf(p.name)}</td><td>${EK.valueText(p, p.value)}</td></tr>`; })}</tbody></table></div>` : ""}</div>
        ${known && !c.base ? html`<div class="sub-section"><h3 class="type-heading">Case by case</h3><div class="cases-wrap"><table class="changed-table"><tbody>
          ${Object.keys(per).sort().map(function (cs) { return html`<tr><td class="mono">${cs}</td><td>${EK.change(per[cs], figureOf(c).direction)}</td></tr>`; })}</tbody></table></div></div>` : ""}
        ${failed.length ? html`<div class="sub-section"><h3 class="type-heading">${EK.plural(failed.length, "failed run")}</h3>
          ${failed.slice(0, 6).map(function (e) {
            var out = (e.stderr_tail || e.stdout_tail || "").trim();
            return html`<div class="sub-section"><p class="type-small"><span class="mono">${e.instance}</span> · ${e.stage} · ${e.failure || "failed"}${e.duration_s ? " after " + EK.duration(Number(e.duration_s)) : ""}</p>
              ${out ? html`<pre class="code">${out}</pre>` : html`<p class="type-small ink-2">It printed nothing.</p>`}
              ${e.argv ? html`<details class="more-detail"><summary>How it was started</summary><pre class="code">${Array.isArray(e.argv) ? e.argv.join(" ") : e.argv}</pre></details>` : ""}</div>`;
          })}</div>` : ""}`;
      EK.openDrawer({ kind: "combination", title: c.base ? "The starting point" : "Combination " + c.n + ((row || c).round != null ? " · round " + (row || c).round : ""), wide: true, body: body, onClose: function () { S.openIs(null); } });
      S.openIs(c.n);
    }).catch(function (err) { if (!over()) EK.fail(err); });
  }

  Object.assign(S, { combo: combo, labelOf: labelOf, cardLines: cardLines, viewWidth: viewWidth, noTries: noTries, viewHtml: viewHtml,
    drawPlots: drawPlots, hoverEscape: hoverEscape, comboDrawer: comboDrawer });
})();
