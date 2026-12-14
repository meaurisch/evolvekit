/* evolvekit app: one combination of the Study page, in full, in a drawer (`comboDrawer`; full screen on a phone): its state
   and why, where it came from, case by case, what it changed, what its failed runs printed, and what can be done with it.
   It is drawn at once from its row of the `combinations` document (of the starting point, the document's `start`; where that
   document is not there, from the tries), and the detail (`tries/{id}`) fills in what only it has: the cases one by one, the
   failed runs' output, a code study's diff. It stays open through a poll and the run's end: `refreshDrawer` draws the parts
   that are others again, and asks for the detail anew when the row changed. It is of the kind of case that was shown when it was
   opened, in what it asks for and saves; when the page shows another, it goes.
   Nothing here counts or judges: the sentences and the counts are the documents', and only the combination the final check
   checked carries its decision. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = EK.study, CASES_OPEN = 12;  // as many cases one by one as a drawer shows without a press

  // ------------------------------------------------------------------ what it is
  /** A combination as the page knows it, `{id, n, round, base, row, known}`: `row` the document's (or made of the tries'),
      `known` the tries', `base` the starting point; null where the run has none of that id. */
  function itemOf(id) {
    var start = (S.st.combos || {}).start || {}, known = S.combo(id), row = S.rowOf(id), base = known ? !!known.base : !!start.id && start.id === id;
    if (!row && !known && !base) return null;
    if (base) return { id: id, n: known ? known.n : start.n, base: true, known: known, row: { settings: start.id ? start.settings : null, differs: [] } };
    return { id: id, n: (row || known).n, round: (row || known).round, base: false, known: known, row: row || fromTry(known) };
  }
  /** What the tries say of it, in a row's keys; its values and its cases are the detail's. */
  function fromTry(c) {
    var parent = c.parent && S.combo(c.parent);
    return { n: c.n, round: c.round, state: c.excluded ? "out" : c.failed ? "failed" : c.full ? "full" : "quick", why: c.excluded || "", change_pct: EK.changeOf(c),
      diff_stat: c.diff_stat, came_from: parent && !parent.base ? { id: parent.id, n: parent.n } : null, came_from_start: !!parent && !!parent.base, settings: null };
  }
  function titleOf(item) { return item.base ? "The starting point" : "Combination " + item.n + (item.round != null ? " · round " + item.round : ""); }
  function direction() { return (S.goalOf() || {}).direction; }
  /** What "today" is of a study: "today’s settings", "today’s data" or "today’s code". */
  function todays() { return EK.keepWords({ what: S.whatOf() }).replace(/^Keep /, ""); }

  // ------------------------------------------------------------------ the state, and why
  /** Its one figure in the goal's direction word -- of a study that trades measures its first measure's, which it
      names; where no percent can be said, the goal's value. */
  function figure(row) {
    var g = S.goalOf() || {};
    if (row.change_pct != null) return EK.change(row.change_pct, direction()) + (g.tradeoff && g.first ? " " + g.first : "");
    var goal = S.table.goalOf(S.st.combos || {}), value = goal && (row.measures || {})[goal.name];
    return value == null ? "" : EK.value(value) + (goal.unit ? " " + goal.unit : "");
  }
  /** The final check's decision on it; none while the results are owed. */
  function checked(row) { return S.unread() ? null : row.checked; }
  /** Whether its figure says that it is not checked: not of the one that was, nor while nobody knows which that is. */
  function unchecked(row) { return row.checked || S.unread() ? "" : ", not checked"; }
  function headline(item) {
    var row = item.row, word = EK.stateWord(row.state), said = figure(row);
    if (item.base) return item.known && item.known.failed ? "Did not finish" : "What every combination is compared with.";
    if (row.state === "full") return word + (said ? ": " + said + " on the cases it learned from" + unchecked(row) : "");
    if (row.state === "quick") return word + (said ? ": " + said + " on the cases it ran" + unchecked(row) : "");
    var reason = ((S.st.status.runs || {}).reasons || []).filter(function (r) { return r.key === row.reason; })[0];
    return word + (reason && row.reason ? ": " + EK.uncapital(reason.label) : "");
  }
  function cameFrom(row) {
    var from = row.came_from;
    if (row.came_from_start) return "Came from " + todays();
    if (!from || from.n == null) return "";
    var name = "combination " + from.n;
    return html`Came from ${S.rowOf(from.id) || S.combo(from.id) ? linked(from, name) : name}`;
  }
  function headSlot(d) {
    var item = d.item, row = item.row, decided = checked(row), best = !!row.best && S.isLive();
    var measured = row.state === "out" ? figure(row) : "", origin = item.base ? [] : [cameFrom(row), row.by === "ai" ? "Proposed by AI" : ""].filter(Boolean);
    return html`${d.gone ? EK.notice("info", "It is no longer in this run. This is what it last said.") : ""}
      <h3 class="one-state">${item.base ? "" : html`<i class="state-g is-${row.state}" aria-hidden="true"></i>`}<span>${EK.figures(headline(item))}</span></h3>
      ${decided || best ? html`<p>${EK.stateMark(row.state, { checked: decided, pick: S.pickNameOf(item.id, decided), best: best })}</p>` : ""}
      ${row.why ? html`<p class="type-small">${row.why}</p>` : ""}
      ${measured ? html`<p class="type-small ink-2">${EK.capital(measured)} on the cases it ran${unchecked(row)}</p>` : ""}
      ${origin.length ? html`<p class="type-small ink-2">${EK.join(origin, " · ")}</p>` : ""}
      ${missing(d) ? html`<p class="type-small ink-2">${missing(d)} ${EK.link("Try again", { act: "again", cls: "in-line" })}</p>` : ""}`;
  }

  // ------------------------------------------------------------------ case by case
  function section(title, sub, body) {
    return html`<section class="one-sec" aria-label="${title}"><div class="one-head"><h3>${title}</h3>${sub || ""}</div>${body}</section>`;
  }
  function fold(d, id, label, body) { return EK.fold({ id: "one-" + id, label: label, open: !!d.folds["one-" + id], cls: "is-small" }, body); }
  function ran(cases) { return !!cases && cases.lower + cases.higher + cases.same + cases.failed > 0; }
  function caseTable(list) {
    var dir = direction();
    return html`<div class="cases-wrap"><table class="changed-table"><thead><tr><th scope="col">Case</th><th scope="col">Against today</th></tr></thead><tbody>${list.map(function (c) {
      return html`<tr><td class="mono">${c.case}</td><td>${c.change_pct == null ? EK.outcomeWord(c.outcome) : EK.change(c.change_pct, dir)}</td></tr>`;
    })}</tbody></table></div>`;
  }
  function failedRuns(d) {
    return ((d.detail || {}).evaluations || []).filter(function (e) { return String(e.ok) === "false"; });
  }
  function printed(d, list) {
    var shown = list.slice(0, 6), had = {};
    /** A run's own name, whatever fails before it: its case, stage and repeat. */
    function keyOf(e) {
      var key = [e.stage, e.seed, e.attempt, e.instance].map(function (x) { return EK.q(x == null ? "" : x); }).join("-");
      had[key] = (had[key] || 0) + 1;
      return had[key] > 1 ? key + "-" + had[key] : key;
    }
    return html`${shown.map(function (e) {
      var out = (e.stderr_tail || e.stdout_tail || "").trim();
      return html`<div class="sub-section"><p class="type-small"><span class="mono">${e.instance}</span> · ${e.stage} · ${e.failure || "failed"}${e.duration_s ? " after " + EK.duration(Number(e.duration_s)) : ""}</p>
        ${out ? html`<pre class="code">${out}</pre>` : html`<p class="type-small ink-2">It printed nothing.</p>`}
        ${e.argv ? fold(d, "how-" + keyOf(e), "How it was started", html`<pre class="code">${Array.isArray(e.argv) ? e.argv.join(" ") : e.argv}</pre>`) : ""}</div>`;
    })}${list.length > shown.length ? html`<p class="type-small ink-2">The first ${shown.length} of ${list.length}.</p>` : ""}`;
  }
  function casesSlot(d) {
    var item = d.item, cases = item.row.cases, list = item.base ? [] : ((d.detail || {}).by_case || []).filter(function (c) { return c.outcome != null || ran(cases); }), failed = failedRuns(d);
    var cells = item.base || !ran(cases) ? "" : html`${EK.caseCells(cases, { direction: direction() })}`, legend = !String(cells) ? "" : EK.caseLegend(cases, { direction: direction() });
    var all = list.length ? fold(d, "cases", EK.capital(EK.plural(list.length, "case")) + " one by one", caseTable(list)) : "";
    var out = failed.length ? fold(d, "failed", "What the failed runs printed", printed(d, failed)) : "";
    if (!String(cells) && !String(all)) return out ? html`<section class="one-sec" aria-label="Failed runs">${out}</section>` : "";
    return section("Case by case", cases ? html`<span class="card-sub">${EK.plural(cases.of, "study case")}</span>` : "", html`${cells}<div class="case-under">${legend}${all}</div>${out}`);
  }

  // ------------------------------------------------------------------ what it changed
  /** The settings and its values of them, `{settings, values, differs}`: the document's, else the detail's; null before either says. */
  function valuesOf(d) {
    var row = d.item.row, listed = (S.st.combos || {}).settings || [], params = (d.detail || {}).parameters || [];
    if (row.settings && listed.length) return { settings: listed, values: row.settings, differs: row.differs || [] };
    if (!params.length) return null;
    var values = {}, differs = [];
    params.forEach(function (p) { if (p.value != null) values[p.name] = p.value; if (p.changed) differs.push(p.name); });
    return { values: values, differs: differs, settings: params.map(function (p) {
      return { name: p.name, label: S.labelOf(p.name), type: p.type, today: p.default, today_text: "", low: p.low, high: p.high, choices: p.choices };
    }) };
  }
  function tuned(name) {
    return ((S.st.tries || {}).parameters || []).filter(function (p) { return p.name === name; })[0] || {};
  }
  /** Of a repeat, whose values (or change) it has, as a sentence, and today's where they are today's; empty of any other. */
  function sameAs(item) {
    var same = item.row.same_as, start = (S.st.combos || {}).start || {}, name = same && "combination " + same.n;
    if (!same) return "";
    if (same.id === start.id) {
      var today = S.isCode() ? [] : ((S.st.combos || {}).settings || []).filter(function (s) { return s.today != null; });
      return html`<p class="type-small ink-2">The same as ${todays()}.</p>${today.length ? html`<p class="type-small ink-2">${EK.capital(today.map(function (s) { return EK.uncapital(s.label || s.name) + " " + (s.today_text || EK.value(s.today)); }).join(", "))}</p>` : ""}`;
    }
    return html`<p class="type-small ink-2">The same as ${S.rowOf(same.id) ? linked(same, name) : name}.</p>`;
  }
  function linked(to, name) { return EK.link(name, { href: S.linkTo({ view: "combinations", n: to.n }), cls: "in-line", attrs: { "data-act": "row", "data-arg": to.id } }); }
  function diffOf(d) {
    var stat = (d.item.known || {}).diff_stat || d.item.row.diff_stat, diff = (d.detail || {}).diff;
    if (!stat && !diff) return sameAs(d.item) || html`<p class="type-small ink-2">${d.item.base ? "Nothing: this is today’s code." : d.item.row.state === "running" ? "Its change is not written yet." : "The run kept no change of it."}</p>`;
    return html`${stat ? html`<p class="type-small ink-2">${S.diffWords(stat)}</p>` : ""}${diff ? S.diffView(diff) : ""}`;
  }
  function changedSlot(d) {
    if (S.isCode()) return section("What it changed", "", diffOf(d));
    var of = valuesOf(d), row = d.item.row, texts = row.texts || {};
    function words(s) { return d.item.base && s.today_text || texts[s.name] || EK.value(of.values[s.name]); }
    if (!of && !d.detail && !row.settings) return "";  // the detail's to say
    var kept = !of ? [] : of.settings.filter(function (s) { return of.values[s.name] != null; });
    if (!kept.length) return d.item.base ? "" : section("What it changed", "", sameAs(d.item) || html`<p class="type-small ink-2">${row.state === "running" ? "Its values are not written yet." : "The run kept no values of it."}</p>`);
    function listed(list) { return list.map(function (s) { return EK.uncapital(s.label || s.name) + " " + words(s); }).join(", "); }
    if (d.item.base) return section(EK.capital(todays()), "", html`<p class="type-small ink-2">${EK.capital(listed(kept))}</p>`);
    var changed = kept.filter(function (s) { return of.differs.indexOf(s.name) >= 0; }), same = kept.filter(function (s) { return of.differs.indexOf(s.name) < 0; });
    var key = changed.length ? html`<span class="card-sub chg-key" aria-hidden="true"><i class="is-today"></i>today <i class="is-new"></i>this one <span class="wide-only">· in the range tried</span></span>` : "";
    return section("What it changed", key, html`${changed.length ? html`<div class="chgs">${changed.map(function (s) {
      return EK.trackRow({ name: s.name, label: s.label, old: s.today, new: of.values[s.name], old_text: s.today_text || EK.value(s.today), new_text: words(s),
        low: s.low, high: s.high, choices: s.choices, log: !!tuned(s.name).log });
    })}</div>` : html`<p class="type-small ink-2">Nothing: ${S.whatOf() === "data" ? "this is" : "these are"} ${todays()}.</p>`}
      ${same.length ? html`<p class="type-small ink-2">As today: ${listed(same)}</p>` : ""}`);
  }

  // ------------------------------------------------------------------ what can be done with it
  /** Where its settings file is; none of a code study, of one without values, and where the run has no such file. */
  function fileHref(d) {
    var values = d.item.row.settings || {};
    if (d.item.base || d.gone || S.isCode() || !Object.keys(values).length || !S.hasExport("settings_json")) return "";
    var q = S.runQ(d.kind);
    return EK.withToken(EK.studyPath(S.st.slug, "/download/settings_json" + q + (q ? "&" : "?") + "combination=" + EK.q(d.id)));
  }
  function actsSlot(d) {
    var file = fileHref(d), compare = !d.item.base && !d.gone && S.rowOf(d.id);
    var save = file ? EK.link("Save its settings file", { href: file, download: true, cls: "btn btn-secondary" }) : "";
    if (compare && d.asks) {
      return html`<form class="one-compare" data-submit="compare-go">${EK.textInput({ id: "compare-number", label: "Compare with combination", hint: "Its number", invalid: d.wrong || null })}
        <div class="actions">${EK.button("Compare", { type: "submit" })}${EK.button("Cancel", { kind: "quiet", act: "compare-cancel" })}</div></form>`;
    }
    return compare || file ? html`<div class="actions one-acts">${compare ? EK.button("Compare with another", { kind: "secondary", act: "compare", id: "compare-ask" }) : ""}${save}</div>` : "";
  }

  // ------------------------------------------------------------------ the drawer
  var SLOTS = { "one-state": headSlot, "one-cases": casesSlot, "one-changed": changedSlot, "one-acts": actsSlot };
  function made(d) {
    var out = {};
    Object.keys(d.slots).forEach(function (name) { out[name] = String(d.slots[name](d)); });
    return out;
  }
  /** Its body, whole: each part in a slot of its own. */
  function bodyOf(d) {
    d.made = made(d);
    return html`<div class="one">${Object.keys(d.made).map(function (name) { return html`<div data-slot="${name}">${EK.raw(d.made[name])}</div>`; })}</div>`;
  }
  /** Whether what it was opened on is not there any more: the page, the drawer, the kind of case. */
  function over(d) { return S.st !== d.st || !EK.isCurrent(d.st.gen) || d.st.group !== d.group || d.st.drawer !== d || S.kindShown() !== d.kind; }
  /** What was pressed in it, while it is of what the page shows. */
  function whileThere(d, acts) {
    var out = {};
    Object.keys(acts).forEach(function (name) { out[name] = function (el, ev) { if (!over(d)) return acts[name](el, ev); }; });
    return out;
  }
  /** One combination's detail, of the drawer's kind of case. */
  function detailOf(d, id) { return EK.get(EK.studyPath(S.st.slug, "/tries/" + EK.q(id) + S.runQ(d.kind))); }
  /** What the detail is asked for anew on: another row, or another failed run of it. */
  function stampOf(item) { return JSON.stringify([item.row, (item.known || {}).failed_runs]); }
  /** Ask for the detail; one that cannot be read is said in the drawer, which shows the row, and the detail that was read before. */
  function ask(d, pressed) {
    if (d.asking) return Promise.resolve();
    d.asking = true;
    var asked = d.asked = stampOf(d.item);
    function landed(detail) {
      d.asking = false;
      if (over(d)) return;
      if (detail) Object.assign(d, { detail: detail, of: asked, tries: 0 });
      else {
        d.tries += 1;
        if (pressed) S.sayTable(missing(d));
      }
      S.whenFree(refreshDrawer);
    }
    return detailOf(d, d.id).then(landed, function () { landed(null); });
  }
  /** What could not be read, in a sentence: the detail, or the one of the row as it is now; empty when there is nothing to say. */
  function missing(d) {
    if (!d.tries || d.detail && d.of === stampOf(d.item)) return "";
    return (d.detail ? "Its newest details could not be read" : "The rest could not be read") + (d.tries > 1 ? ": " + d.tries + " tries." : ".");
  }
  /** Open a combination, by its id; the last press is the one that is shown, on the page and the kind of case it was pressed on. */
  function comboDrawer(id) {
    var st = S.st, item = itemOf(id);
    if (st.groupLanded != null && st.group !== st.groupLanded) return Promise.resolve();  // another kind of case is on its way: what was pressed is of the one before
    if (!item) return Promise.resolve();
    var d = { st: st, id: id, group: st.group, kind: S.kindShown(), item: item, detail: null, tries: 0, folds: {}, asks: false, wrong: "", slots: SLOTS, refresh: follow };
    if (item.base) d.folds["one-failed"] = true;
    if (item.row.cases && item.row.cases.of <= CASES_OPEN) d.folds["one-cases"] = true;  // few are read without a press
    EK.openDrawer({ kind: "combination", title: titleOf(item), kicker: true, wide: true, acts: drawerActs(d),
      body: bodyOf(d), back: function () { back(id); },
      onClose: function () {
        if (st.drawer === d) st.drawer = null;
        if (S.st === st) S.openIs(null);
      } });
    st.drawer = d;
    S.openIs(item.n);
    return ask(d);
  }
  /** Where the focus goes when what opened the drawer is gone: the row of the combination, what opens two, the combinations, the tab. */
  function back(id) {
    var to = id && EK.$('#combo-rows a[data-arg="' + id + '"]') || EK.$('main [data-act="compare-two"]') || document.getElementById("combo-scroll") || document.getElementById("combo-rows") || EK.$(".tab.is-on");
    if (to) to.focus({ preventScroll: true });
  }
  /** Bring the drawer that is open, of one combination or of two, to what came: the parts that are others, with what is
      open, focused and scrolled in it. */
  function refreshDrawer() {
    var d = S.st.drawer;
    if (!d) return;
    if (!over(d)) d.refresh(d);
    else if (S.st === d.st && EK.isCurrent(d.st.gen) && S.kindShown() !== d.kind) {  // the run went on to another kind of case
      EK.closeDrawer();
      EK.toast("done", "The page now shows the kind of case " + S.kindShown());
    }
  }
  function follow(d) {
    var item = itemOf(d.id);
    d.gone = !item;
    if (item) d.item = item;
    put(d);
    if (item && d.asked !== stampOf(item)) ask(d);
  }
  function put(d) {
    var next = made(d), typed = document.getElementById("compare-number"), text = typed ? typed.value : "", drawer = document.getElementById("drawer"), inside = !!drawer && drawer.contains(document.activeElement);
    Object.keys(next).forEach(function (name) {
      var el = next[name] !== d.made[name] && EK.$('#drawer [data-slot="' + name + '"]');
      if (el) S.redraw(el, next[name]);
    });
    d.made = next;
    typed = document.getElementById("compare-number");
    if (typed && typed.value !== text) typed.value = text;
    if (inside && !drawer.contains(document.activeElement)) document.getElementById("drawer-title").focus({ preventScroll: true });
  }
  /** A part that folds (`EK.fold`): opened and closed in place, and so it is the next time its slot is drawn. */
  function toggle(d, slot, el) {
    var id = el.getAttribute("data-arg"), body = document.getElementById("fold-" + id), was = String(d.slots[slot](d));
    d.folds[id] = !d.folds[id];
    el.setAttribute("aria-expanded", d.folds[id] ? "true" : "false");
    if (body) body.hidden = !d.folds[id];
    d.made[slot] = was === d.made[slot] ? String(d.slots[slot](d)) : null;  // what came since the last drawing is still to be drawn
  }
  /** What was typed to compare with: `{row}`, or `{wrong}`, the sentence that says what it is not. */
  function compareWith(d, text) {
    var n = /^\d+$/.test(text) ? Number(text) : null, row = n == null ? null : S.table.rowOfNumber(S.st.combos || {}, n);
    if (n == null) return { wrong: "Type a number." };
    if (!row) return { wrong: S.notHere(text) };
    if (row.id === d.id) return { wrong: "That is this one. Type another number." };
    return S.rowOf(row.id) ? { row: row } : { wrong: "The starting point cannot be selected." };
  }
  function drawerActs(d) {
    return whileThere(d, {
      row: function (el) { comboDrawer(el.getAttribute("data-arg")); },
      again: function () { ask(d, true); },
      note: toggle.bind(null, d, "one-cases"),
      compare: function () { d.asks = true; put(d); document.getElementById("compare-number").focus(); },
      "compare-cancel": function () { d.asks = false; d.wrong = ""; put(d); document.getElementById("compare-ask").focus(); },
      /** The two are side by side, over the tab it was opened on, and picked. */
      "compare-go": function () {
        if (!S.rowOf(d.id)) { refreshDrawer(); return; }  // it left the run since it was drawn, which is said
        var found = compareWith(d, document.getElementById("compare-number").value.trim());
        if (!found.row) { d.wrong = found.wrong; put(d); document.getElementById("compare-number").focus(); return; }
        if (!S.pairDrawer(d.id, found.row.id)) return;
        S.st.picks = [d.id, found.row.id];
        S.holdCards(S.drawView);
        S.sayTable(d.item.n + " and " + found.row.n + " are selected");
      }
    });
  }

  /** What the side by side (study-pair.js) has of it. */
  var kit = { itemOf: itemOf, checked: checked, direction: direction, section: section, ran: ran, tuned: tuned, over: over, whileThere: whileThere, detailOf: detailOf, body: bodyOf, put: put, toggle: toggle, back: back };
  Object.assign(S, { comboDrawer: comboDrawer, refreshDrawer: refreshDrawer, drawerKit: kit, todays: todays });
})();
