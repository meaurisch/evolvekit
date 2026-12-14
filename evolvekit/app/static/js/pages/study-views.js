/* evolvekit app: what the Study page's tabs hold (`viewHtml`): Settings, Cases
   and Code here, Overview, Combinations and The run in files of their own; the
   plots' cards, taps and keys (`drawPlots`); and a combination in words, its
   change to the code among them (`diffWords`, `diffView`). */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  // ------------------------------------------------------------------ a combination in words
  function combo(id) { return S.st.tries && S.st.tries.combinations.filter(function (c) { return c.id === id; })[0]; }
  function paramOf(name) { return (S.st.tries.parameters || []).filter(function (p) { return p.name === name; })[0]; }
  function labelOf(name) { var s = (S.st.h.settings || []).filter(function (x) { return x.name === name; })[0]; return s ? s.label || name : name; }
  /** A combination of the tries as its row of the table says it is: `full`, `failed`, `running` and `excluded` by the row's
      `state` (the tries call `full` whatever has a result at the last stage), its figure, and on how many cases (`on`). Where
      there is no row, and the starting point: as the tries say. */
  function laid(c, row) {
    if (!c || c.base || !row) return c;
    var now = Object.assign({}, c, { full: row.state === "full", failed: row.state === "failed", running: row.state === "running", change_pct: row.change_pct, on: row.on });
    now.excluded = row.state === "out" ? row.why || EK.stateWord("out") : null;
    return now;
  }
  /** The tries with each combination as its row says: what every plot and card reads. */
  function triesNow() {
    var t = S.st.tries, rows = {};
    if (!t || !S.st.combos) return t;
    S.st.combos.rows.forEach(function (r) { rows[r.id] = r; });
    return Object.assign({}, t, { combinations: (t.combinations || []).map(function (c) { return laid(c, rows[c.id]); }) });
  }
  function lookWords(c) {
    var t = S.st.tries;
    if (c.failed) return "Did not finish";
    return c.full ? "Full look, " + EK.plural(t.cases.length, "case") : "Quick look, " + EK.plural(c.on || t.quick_cases || 0, "case");
  }
  /** What a code study's combination changes, from its `diff_stat`: "+3 −1 lines in solver.py"; of a row of the
      combinations, whose `files` is a count, "+3 −1 lines in 2 files". */
  function diffWords(stat) {
    var files = stat.files || [], count = typeof files === "number" ? files : files.length;
    if (!stat.added && !stat.removed && !count) return "No change: today’s code";
    var where = count === 1 && files[0] ? " in " + String(files[0]).split("/").pop() : count ? " in " + EK.plural(count, "file") : "";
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
  /** A study that trades measures: its figures are those of its first measure, which they name. */
  function trades() { return !!(S.goalOf() || {}).tradeoff; }
  /** A combination's figure from the search; of a trade-off the first measure's, which it names. */
  function searchFigure(v) {
    var g = S.goalOf() || {};
    return EK.change(v, g.direction) + (g.tradeoff ? " " + g.first : "");
  }
  /** A search figure in the goal's own direction word ("4.8 % lower"), never "better": only the final check says that. */
  function searchChange(v) {
    if (v == null || !isFinite(v)) return "did not finish";
    return searchFigure(v) + " (not checked)";
  }
  function cardLines(p) {
    var row = S.rowOf(p.id), c = laid(combo(p.id), row);
    if (!c) return ["", ""];
    // Once the final check decided, the one it checked carries its word, and no other card a judgement.
    row = row || c;
    var pct = EK.changeOf(c), word = S.unread() ? "" : EK.checkedWord(row.checked, S.pickNameOf(p.id, row.checked)), change = c.diff_stat ? diffWords(c.diff_stat) : "";
    var head = "Combination " + c.n + " · round " + row.round + (word ? " · " + word : "");
    if (c.running) return [head, EK.stateWord("running"), change];
    if (c.excluded) return [head + " · left out", c.excluded, pct == null ? "" : searchChange(pct)];
    if (p.cs) {
      var per = (c.cases[S.st.tries.full_stage] || {})[p.cs];
      if (per == null) { var stages = Object.keys(c.cases); for (var i = stages.length - 1; i >= 0; i--) if (c.cases[stages[i]][p.cs] != null) { per = c.cases[stages[i]][p.cs]; break; } }
      return [head, EK.shortCase(p.cs) + ": " + searchChange(per), lookWords(c)];
    }
    if (p.setting) {
      var meta = paramOf(p.setting) || { type: "" };
      return [head, labelOf(p.setting) + ": " + EK.valueText(meta, c.params[p.setting]), "Today: " + EK.valueText(meta, meta.default)];
    }
    var lost = c.failed || pct == null, said = lost ? "Did not finish" : word ? searchFigure(pct) + " on the cases it learned from" : searchChange(pct);
    return [head, said, change || (lost ? "" : lookWords(c))];
  }

  // ------------------------------------------------------------------ the views
  function viewWidth() {
    var panel = document.getElementById("view-panel");
    return Math.max(300, Math.round((panel && panel.clientWidth) || Math.min(1216, window.innerWidth - 64)));
  }
  /** The tabs whose content is designed next: one sentence each. */
  var RESERVED = { ai: "Designed next: what the AI proposed, and what came of it." };
  /** The points of the plots on screen: [{el, setting, points}], for `drawPlots`; a plot with cards of its own says
      them (`card(point)`: the card's lines; `actions(point)`: what a card that stays holds; `hint`). */
  S.plotPoints = [];
  /** What a tab holds. Its parts are slots (`S.slot`): a poll redraws the ones that changed. */
  function viewHtml(view) {
    S.plotPoints = [];
    if (view === "overview") return S.overview();
    if (view === "combinations") return S.combinationsHtml();
    if (view === "run") return S.theRun();
    if (view === "tradeoff") return S.tradeoffHtml();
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
    var t = triesNow(), phone = EK.isPhone(), W = viewWidth(), plotPoints = S.plotPoints, marks = marksNow();
    var empty = noTries();
    if (empty) return empty;
    var onFirst = trades() ? ", on " + S.goalOf().first : "";
    if (view === "cases") {
      var cv = EK.casesView(Object.assign({}, t, caseGroupRows()), { W: W, phone: phone, picks: marks.picks, checked: marks.checked, use: marks.use });
      plotPoints.push({ el: "cases", points: cv.points });
      var weakest = null;
      Object.keys(cv.tallies).forEach(function (cs) { var v = cv.tallies[cs]; if (v[1] >= 6 && (!weakest || v[0] / v[1] < weakest[1])) weakest = [cs, v[0] / v[1], v]; });
      function some(test) { return t.combinations.some(function (c) { return !c.base && test(c); }); }
      return html`<div class="cases-wrap">${EK.raw(cv.svg)}</div>
        <div class="plot-legend"><span><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3.2" style="fill:var(--ink-1)"/></svg>full look</span>
        <span><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3" style="fill:var(--surface-page);stroke:var(--line-edge)" stroke-width="1.3"/></svg>quick look${some(function (c) { return c.running; }) ? ", or still running" : ""}</span>
        ${some(function (c) { return c.excluded; }) ? html`<span><svg width="10" height="10" aria-hidden="true"><path class="bc-cross" d="M1.5 1.5l7 7m0-7l-7 7"/></svg>left out</span>` : ""}
        <span>right column: tries ahead of today on that case (not checked)${onFirst}</span></div>
        ${weakest ? html`<p class="type-small ink-2">Hardest case: ${String(weakest[0]).replace(/\.[A-Za-z0-9]+$/, "")}, ahead of today in ${weakest[2][0]} of ${weakest[2][1]} full looks (not checked)${onFirst}.</p>` : ""}`;
    }
    if (view === "code") return codeView(t);
    if (!S.st.paramOrder || S.st.paramOrder.length !== (t.parameters || []).length) {
      S.st.paramOrder = (t.parameters || []).slice().sort(function (a, b) { return EK.settingWeight(t, b) - EK.settingWeight(t, a); }).map(function (p) { return p.name; });
    }
    var params = S.st.paramOrder.map(function (n) { return (t.parameters || []).filter(function (p) { return p.name === n; })[0]; }).filter(Boolean);
    var shown = S.st.showAllSettings ? params : params.slice(0, 6);
    var cols = phone ? 1 : W > 1100 ? 3 : 2, pw = Math.floor((W - (cols - 1) * 16) / cols) - 28;
    var panels = shown.map(function (p) {
      var sp = EK.settingsPanel(t, p, { W: pw, H: 236, picks: marks.picks, checked: marks.checked, use: marks.use, label: labelOf(p.name), direction: (S.goalOf() || {}).direction, of: (S.goalOf() || {}).first });
      plotPoints.push({ el: "setting", setting: p.name, points: sp.points });
      return html`<div class="setting-panel"><h3>${labelOf(p.name)}</h3><span class="type-small ink-2">${(!trades() && sp.good) || "Today: " + EK.valueText(p, p.default)}</span>${EK.raw(sp.svg)}</div>`;
    });
    // The band in the goal's own direction word, and not checked: nothing claims "better" before the final check (J6).
    var g = S.goalOf() || {}, band = "values in tries over 1 % " + (g.direction === "higher" ? "higher" : "lower") + (g.says ? " " + (g.first || g.says) : "") + " (not checked)";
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
        var picked = S.picks().indexOf(c.id) >= 0, state = c.failed ? " · did not finish" : c.excluded ? " · left out" : c.running ? " · running" : "";
        var mark = [c.id === bestId ? (done ? "the one the final check checked" : "best so far, not checked") : "", picked ? "selected" : ""].filter(Boolean).join(" · ");
        return html`<tr${EK.raw(picked ? ' class="is-picked"' : "")}><td>No. ${c.n} · round ${c.round}${state}${mark ? html`<br><span class="ink-2">${mark}</span>` : ""}</td>
          <td>${diffWords(c.diff_stat)}</td><td>${EK.button("Details", { kind: "quiet", size: "s", act: "details", arg: c.id, label: "Details of combination " + c.n })}</td></tr>`;
      })}</tbody></table></div>
      ${all.length > shown.length ? html`<p class="type-small ink-2">${all.length - shown.length} older not shown.</p>` : ""}`;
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
        var picked = S.picks().indexOf(p.id) >= 0, own = !!group.card;
        host.insertAdjacentHTML("beforeend", String(EK.hoverCard(own ? group.card(p) : cardLines(p), { hint: pinned ? "" : own ? group.hint || "" : "Click to select or open it", close: !!pinned })));
        var card = document.getElementById("hover-card");
        card.style.left = left + "px"; card.style.top = top + "px";
        if (pinned) {
          card.classList.add("is-pinned");
          card.insertAdjacentHTML("beforeend", String(own ? group.actions ? group.actions(p) : "" : html`<span class="actions">${EK.button(picked ? "Deselect" : "Select it", { kind: "secondary", size: "s", act: picked ? "unpick" : "pick", arg: p.id })}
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
          var first = EK.$("#hover-card button[data-act='tradeoff-pick'], #hover-card button[data-act='pick'], #hover-card button[data-act='unpick'], #hover-card button[data-act='details']");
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

  Object.assign(S, { combo: combo, triesNow: triesNow, labelOf: labelOf, cardLines: cardLines, viewWidth: viewWidth, noTries: noTries, viewHtml: viewHtml,
    drawPlots: drawPlots, hoverEscape: hoverEscape, diffWords: diffWords, diffView: diffView });
})();
