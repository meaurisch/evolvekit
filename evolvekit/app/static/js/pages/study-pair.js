/* evolvekit app: two combinations of the Study page side by side, in a drawer over the page (`pairDrawer`; full screen on a
   phone): how many of their settings differ, every measure and each setting that differs as three markers on one axis (the one,
   the other, today) with the three values, the settings that are the same and the cases of both on a press; of a code study
   each one's change. *Compare with today instead* puts the starting point in the place of the second, and back.
   It is drawn from the rows of the `combinations` document, and kept up to date with them (`refresh`); only a code study's
   diffs are read besides, when they are asked for (`tries/{id}`).
   Two that ran on different cases have a today each: a full look the starting point's `measures`, any other row its own `today`
   (on its very cases). Nothing is worked out between the two but how many of their settings are unequal. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = EK.study, kit = S.drawerKit;

  // ------------------------------------------------------------------ the two
  function rowsDoc() { return S.st.combos || { rows: [], measures: [], settings: [], start: {} }; }
  /** The starting point, as the second of the two. */
  function todayItem() { return { base: true, id: (rowsDoc().start || {}).id, row: {} }; }
  /** The two as they stand: `[{key ("a", "b"), item, name ("87", "today")}]`. */
  function sides(d) {
    return [d.items[0], d.today ? todayItem() : d.items[1]].map(function (item, i) { return { key: i ? "b" : "a", item: item, name: item.base ? "today" : String(item.n) }; });
  }
  function names(list) { return list.map(function (s) { return s.name; }).join(" and "); }
  function code() { return S.isCode(); }
  /** What its settings are called: of a study of the data alone, data changes. */
  function noun() { return S.whatOf() === "data" ? "data change" : "setting"; }

  // ------------------------------------------------------------------ its values
  /** Its values by the settings' names; of the starting point today's. Null where the run kept none. */
  function valuesOf(side) {
    if (!side.item.base) return Object.keys(side.item.row.settings || {}).length ? side.item.row.settings : null;
    var out = {};
    rowsDoc().settings.forEach(function (s) { if (s.today != null) out[s.name] = s.today; });
    return out;
  }
  /** The settings either has a value of, as `{differ, same}`; `null` where one of the two has none at all (`without`: which).
      Against today it is the row's own `differs`. */
  function settingsOf(d) {
    var two = sides(d), values = two.map(valuesOf), without = two.filter(function (s, i) { return !values[i]; });
    if (without.length) return { without: without };
    var list = rowsDoc().settings.filter(function (s) { return values[0][s.name] != null || values[1][s.name] != null; });
    var unequal = d.today ? d.items[0].row.differs || [] : S.table.differ({ settings: values[0] }, { settings: values[1] }, list);
    return { values: values, differ: list.filter(function (s) { return unequal.indexOf(s.name) >= 0; }),
      same: list.filter(function (s) { return unequal.indexOf(s.name) < 0 && values[0][s.name] != null; }) };
  }
  function todayWords(s) { return s.today == null ? "" : s.today_text || EK.value(s.today); }
  function words(side, s, values) {
    if (side.item.base) return todayWords(s);
    return (side.item.row.texts || {})[s.name] || EK.value(values[s.name]);
  }

  // ------------------------------------------------------------------ the head
  /** How much they differ, in a sentence. */
  function differWords(d) {
    if (code() || !rowsDoc().settings.length) return "";
    var of = settingsOf(d), a = sides(d)[0].name;
    if (of.without) {
      var waits = of.without.every(function (s) { return s.item.row.state === "running"; });
      return waits ? "The values of " + names(of.without) + " are not written yet." : "The run kept no values of " + names(of.without) + ".";
    }
    var n = of.differ.length, all = n + of.same.length, many = EK.plural(all, noun());
    if (!all) return "";
    if (d.today && !n) return all === 1 ? "Its one " + noun() + " is today’s." : "Its " + many + " are today’s.";
    if (!n) return all === 1 ? "Their one " + noun() + " is the same." : "Their " + many + " are the same.";
    return (d.today ? a + " differs from today in " : "They differ in ") + (all === 1 ? "the one " + noun() : n === all ? "all " + many : EK.int(n) + " of the " + many) + ".";
  }
  function marker(side) { return html`<i class="pr-key ${mark(side)}" aria-hidden="true"></i>`; }
  /** A side's marker: a dot, a ring, today's line; the accent on the one the final check says to use, and on no other. */
  function mark(side) { return side.item.base ? "pr-today" : "pr-" + side.key + (kit.checked(side.item.row) === "use" ? " is-use" : ""); }
  function who(side) {
    if (side.item.base) return html`<span>${marker(side)}today</span>`;
    // No glyph beside its marker: they are shapes of the same kind.
    var row = side.item.row, decided = kit.checked(row), best = !!row.best && S.isLive(), number = S.rowOf(side.item.id) ? EK.link(side.name, { href: S.linkTo({ view: "combinations", n: side.item.n }), cls: "in-line", attrs: { "data-act": "row", "data-arg": side.item.id, "aria-label": "Open combination " + side.name } }) : side.name;
    return html`<span>${marker(side)}${number} ${decided || best ? EK.stateMark(row.state, { checked: decided, best: best }) : html`<span class="pill">${EK.stateWord(row.state)}</span>`}</span>`;
  }
  function headSlot(d) {
    var two = sides(d), gone = two.filter(function (s) { return d.gone[s.key] && !s.item.base; }), said = differWords(d);
    var swap = (rowsDoc().start || {}).id || d.today ? EK.link("Compare with " + (d.today ? d.items[1].n : "today") + " instead", { act: "pair-today", cls: "in-line" }) : "";
    var whys = two.filter(function (s) { return s.item.row.why; });
    return html`${gone.length ? EK.notice("info", names(gone) + (gone.length > 1 ? " are" : " is") + " no longer in this run. This is what " + (gone.length > 1 ? "they" : "it") + " last said.") : ""}
      <h3 class="one-state">${EK.figures(names(two))}</h3>
      ${said || String(swap) ? html`<p class="type-small ink-2">${said} ${swap}</p>` : ""}
      <div class="pair-who">${two.concat(d.today || !rowsDoc().start.id ? [] : [{ item: todayItem(), name: "today" }]).map(who)}</div>
      ${whys.map(function (s) { return html`<p class="type-small">${s.name}: ${s.item.row.why}</p>`; })}
      ${S.st.combos ? "" : html`<p class="type-small ink-2">${S.st.rowsOwed ? "The combinations could not be read. Asking again." : "The run has no combinations to compare."}</p>`}`;
  }

  // ------------------------------------------------------------------ measures
  /** The starting point's measures on the cases of a row: a full look's are its own, any other row says them (`today`). */
  function todayOf(row) { return (row.state === "full" ? (rowsDoc().start || {}).measures : row.today) || {}; }
  function measured(side) { return !side.item.base && Object.keys(side.item.row.measures || {}).length > 0; }
  function has(side, m) { return !side.item.base && (side.item.row.measures || {})[m.name] != null; }
  /** Its cases with a result, as one text; and on how many its measures are, in words. */
  function casesOf(row) {
    var list = ((row.cases || {}).by_case || []).filter(function (c) { return c.outcome != null && c.outcome !== "failed"; });
    return list.map(function (c) { return c.case; }).join("\u0001");
  }
  function onHow(row) { return row.on != null ? row.on : row.state === "full" && row.cases ? row.cases.of : null; }
  function different(two) {
    var rows = two.filter(measured).map(function (s) { return s.item.row; });
    if (rows.length < 2 || rows.every(function (r) { return r.state === "full"; })) return false;
    var oneIsFull = rows.some(function (r) { return r.state === "full"; });
    return oneIsFull || rows[0].on !== rows[1].on || casesOf(rows[0]) !== casesOf(rows[1]);
  }
  /** Which cases their figures are of. */
  function onWords(list) {
    var row = list[0].item.row, of = onHow(row), they = list.length > 1;
    if (list.every(function (s) { return s.item.row.state === "full"; })) return "on the cases " + (they ? "they" : "it") + " learned from";
    return they ? "on the same " + (of == null ? "cases" : EK.plural(of, "case")) : of == null ? "on the cases it ran" : of === 1 ? "on the one case it ran" : "on the " + EK.plural(of, "case") + " it ran";
  }
  /** One measure: the goal by its change where each has one, right where it goes the goal's way; else by the values. */
  function measureRow(m, two, apart) {
    var there = two.filter(function (s) { return has(s, m) || m.goal && s.item.row.change_pct != null; }), dir = kit.direction();
    var pct = m.goal && there.every(function (s) { return s.item.row.change_pct != null; }), unit = m.unit ? " " + m.unit : "";
    function today(s) { return todayOf(s.item.row)[m.name]; }
    function point(s) {
      var v = !there.length || there.indexOf(s) < 0 ? null : pct ? s.item.row.change_pct : s.item.row.measures[m.name];
      var text = v == null ? "" : pct ? EK.change(v, dir) : EK.value(v);
      return { key: s.key, name: s.name, value: v, text: text, use: kit.checked(s.item.row) === "use", kind: s.item.row.state !== "full" ? "few" : !pct || text === "the same" ? "" : v > 0 ? "good" : "bad" };
    }
    var ts = there.map(function (s) { return { key: apart ? s.key : "", value: pct ? 0 : today(s), text: today(s) == null ? "" : EK.value(today(s)) + (pct ? unit : "") }; });
    return EK.pairRow({ label: m.label + (pct || !m.unit ? "" : " (" + m.unit + ")"), points: two.filter(function (s) { return !s.item.base; }).map(point), todays: apart ? ts : ts.slice(0, 1), pct: pct, join: !apart });
  }
  function measuresSlot(d) {
    var two = sides(d), doc = rowsDoc(), list = doc.measures.slice().sort(function (a, b) { return (b.goal ? 1 : 0) - (a.goal ? 1 : 0); });
    var goal = S.table.goalOf(doc), with_ = two.filter(function (s) { return measured(s) || s.item.row.change_pct != null; }), apart = different(two);
    if (!S.st.combos) return "";
    if (!with_.length) {
      return kit.section("Measures", "", html`<p class="type-small ink-2">${d.today ? two[0].name + " has no result." : "Neither has a result."}</p>`);
    }
    var rows = list.filter(function (m) { return two.some(function (s) { return has(s, m) || m === goal && s.item.row.change_pct != null; }); }).map(function (m) { return measureRow(Object.assign({}, m, { goal: m === goal }), two, apart); });
    var line = !apart ? "" : html`<p class="type-small ink-2">They ran on different cases (${with_.map(function (s) { var n = onHow(s.item.row); return s.name + ": " + (n == null ? "some" : EK.plural(n, "case")); }).join(", ")}). Today is marked for each, above the line for ${two[0].name} and below it for ${two[1].name}.</p>`;
    return kit.section("Measures", apart ? "" : html`<span class="card-sub">${onWords(with_)}</span>`, html`${line}<div class="chgs">${rows}</div>`);
  }

  // ------------------------------------------------------------------ settings
  function settingsSlot(d) {
    if (code()) return codePart(d);
    var two = sides(d), of = settingsOf(d);
    if (of.without || !of.differ.length) return "";
    var rows = of.differ.map(function (s) {
      var t = { key: "", value: s.today, text: todayWords(s) };
      return EK.pairRow({ label: s.label || s.name, points: two.map(function (side, i) {
        var v = of.values[i][s.name];
        return { key: side.key, name: side.name, value: v == null ? null : v, text: v == null ? "" : words(side, s, of.values[i]), use: !side.item.base && kit.checked(side.item.row) === "use" };
      }).slice(0, d.today ? 1 : 2), todays: t.value == null ? [] : [t], range: true, low: s.low, high: s.high, choices: s.choices, log: !!kit.tuned(s.name).log, join: true });
    });
    return kit.section(EK.capital(noun()) + "s that differ", html`<span class="card-sub" aria-hidden="true">${(d.today ? [two[0].name] : [two[0].name, two[1].name]).concat("today").join(" · ")}</span>`, html`<div class="chgs">${rows}</div>`);
  }
  /** A code study: each one's change, by its lines, and the diff on a press. */
  function codePart(d) {
    return kit.section(d.today ? "What it changed" : "What they changed", "", html`<div class="pair-code">${sides(d).map(function (s) {
      var row = s.item.row, stat = (s.item.known || {}).diff_stat || row.diff_stat, some = stat && (stat.added || stat.removed || (typeof stat.files === "number" ? stat.files : (stat.files || []).length));
      var said = s.item.base ? "Today’s code" : stat ? S.diffWords(stat) : row.state === "running" ? "Its change is not written yet." : "The run kept no change of it.";
      return html`<div><p class="type-small">${marker(s)}<b>${s.name}</b> <span class="ink-2">${said}</span></p>${some ? fold(d, "pair-diff-" + s.key, "Show the change", diffOf(d, s.item.id)) : ""}</div>`;
    })}</div>`);
  }
  function diffOf(d, id) {
    var got = d.diffs[id];
    if (!got) return html`<p class="type-small ink-2">Reading it…</p>`;
    if (got.missing) return html`<p class="type-small ink-2">It could not be read${got.missing > 1 ? ": " + got.missing + " tries." : "."} ${EK.link("Try again", { act: "again", arg: id, cls: "in-line" })}</p>`;
    return got.diff ? S.diffView(got.diff) : html`<p class="type-small ink-2">The run kept no change of it.</p>`;
  }
  /** Ask for a combination's diff, once; one that could not be read is asked for again. */
  function askDiff(d, id) {
    if (d.asking[id] || d.diffs[id] && !d.diffs[id].missing) return;
    d.asking[id] = true;
    function landed(got) {
      d.asking[id] = false;
      if (kit.over(d)) return;
      d.diffs[id] = got;
      S.whenFree(function () { if (!kit.over(d)) kit.put(d); });
    }
    kit.detailOf(d, id).then(function (detail) { landed({ diff: (detail || {}).diff }); }, function () { landed({ missing: ((d.diffs[id] || {}).missing || 0) + 1 }); });
  }

  // ------------------------------------------------------------------ the rest, on a press
  function fold(d, id, label, body) { return EK.fold({ id: id, label: label, open: !!d.folds[id], cls: "is-small" }, body); }
  function sameList(d, of) {
    var two = sides(d);
    return html`<dl class="pair-same">${of.same.map(function (s) {
      var text = words(two[0], s, of.values[0]), today = todayWords(s);
      return html`<dt>${s.label || s.name}</dt><dd>${text}${d.today || !today || today === text ? "" : html` <span class="ink-2">today ${today}</span>`}</dd>`;
    })}</dl>`;
  }
  function casesPart(d) {
    var rows = sides(d).filter(function (s) { return !s.item.base; });
    if (!rows.some(function (s) { return kit.ran(s.item.row.cases); })) return "";
    var o = { direction: kit.direction() };
    return html`<div class="pair-cases">${rows.map(function (s) {
      var cases = s.item.row.cases;
      return html`<div><p class="type-small">${marker(s)}<b>${s.name}</b>${kit.ran(cases) ? "" : html` <span class="ink-2">did not run on any</span>`}</p>${kit.ran(cases) ? html`<div>${EK.caseCells(cases, o)}${EK.caseLegend(cases, o)}</div>` : ""}</div>`;
    })}</div>`;
  }
  function moreSlot(d) {
    var of = code() ? { without: [] } : settingsOf(d), n = (of.same || []).length;
    var same = !n ? "" : html`<p class="type-small ink-2">${EK.plural(n, noun()) + (n === 1 ? " is " : " are ") + (d.today ? "as today." : "the same in both.")}</p>${fold(d, "pair-same", "Show " + (n === 1 ? "it" : "them"), sameList(d, of))}`;
    var cases = fold(d, "pair-cases", d.today ? "Case by case" : "Case by case, both", casesPart(d));
    return String(same) || String(cases) ? html`<div class="pair-more">${same}${cases}</div>` : "";
  }

  // ------------------------------------------------------------------ the drawer
  var SLOTS = { "pair-head": headSlot, "pair-measures": measuresSlot, "pair-settings": settingsSlot, "pair-more": moreSlot };
  /** Where the focus goes when what opened it is gone: what opens it now, else the combinations, else the tab. */
  function back() {
    var to = EK.$('main [data-act="compare-two"]') || document.getElementById("combo-scroll") || document.getElementById("combo-rows") || EK.$(".tab.is-on");
    if (to) to.focus({ preventScroll: true });
  }
  /** Open two combinations, by their ids; of one that is not in the run, or the starting point, nothing. */
  function pairDrawer(a, b) {
    var st = S.st, items = [a, b].map(kit.itemOf);
    if (st.groupLanded != null && st.group !== st.groupLanded) return;  // another kind of case is on its way
    if (a === b || !items[0] || !items[1] || items[0].base || items[1].base) return;
    var d = { st: st, ids: [a, b], group: st.group, kind: S.kindShown(), items: items, gone: {}, today: false, folds: {}, diffs: {}, asking: {}, slots: SLOTS, refresh: refresh };
    EK.openDrawer({ kind: "pair", title: "Side by side", kicker: true, wide: true, acts: pairActs(d), body: kit.body(d), back: back,
      onClose: function () { if (st.drawer === d) st.drawer = null; } });
    st.drawer = d;
  }
  /** Bring it to the rows that came; one that is not there any more stays as it was, and says so. */
  function refresh(d) {
    if (!S.st.combos && d.items.some(function (item) { return item.row.measures; })) return;  // owed: what there was stays
    d.ids.forEach(function (id, i) {
      var item = kit.itemOf(id);
      d.gone[i ? "b" : "a"] = !item;
      if (item) d.items[i] = item;
    });
    kit.put(d);
  }
  var FOLDS = { "pair-same": "pair-more", "pair-cases": "pair-more", "pair-diff-a": "pair-settings", "pair-diff-b": "pair-settings" };
  /** A fold opens in place; a diff's is asked for then. */
  function press(d, el) {
    var id = el.getAttribute("data-arg");
    kit.toggle(d, FOLDS[id], el);
    if (!d.folds[id] || FOLDS[id] !== "pair-settings") return;
    askDiff(d, d.items[id === "pair-diff-b" ? 1 : 0].id);
    kit.put(d);
  }
  function pairActs(d) {
    return kit.whileThere(d, {
      row: function (el) { S.comboDrawer(el.getAttribute("data-arg")); },
      note: press.bind(null, d),
      again: function (el) { askDiff(d, el.getAttribute("data-arg")); },
      "pair-today": function () {
        d.today = !d.today;
        kit.put(d);
        S.sayTable(d.items[0].n + " and " + (d.today ? "today" : d.items[1].n));
      }
    });
  }

  Object.assign(S, { pairDrawer: pairDrawer });
})();
