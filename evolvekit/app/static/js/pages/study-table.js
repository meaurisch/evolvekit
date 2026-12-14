/* evolvekit app: the Combinations table of the Study page, its logic first (`EK.study.table`, pure: no page, no
   timers). It reads the `combinations` document (docs/app.md, "For developers") and answers: which columns, in
   which order (`columns`, `shownColumns`); which rows, filtered and sorted (`rows`); which page of them (`page`);
   what the address says of it (`address`, `fromAddress`, and `reconcile` with the document); which conditions a column
   offers and what one says (`ops`, `filterOf`, `filterWords`); what changed in the rows of a page (`changes`); and
   which settings two rows do not share (`differ`).

   A column's `key` is its place in the table and is never a bare name, so a setting called like a measure is
   two columns: "m:cost" (a measure), "s:cost" (a setting), and the fixed ones "pick", "n", "state", "why",
   "round", "by" and, in a code study, "change".

   The table's state (`rows`, `address`): `{chip, why, filters, sort, open}`.
     chip     "all", "running", "full", "quick", "failed" or "out": the rows of that `state`.
     why      the `key` of a reason of `runs.reasons`: the rows whose `reason` it is.
     filters  `[{column, op, value}]`, joined by and; `column` is the key of a measure's or a setting's column, `op` is
              "above", "below" (neither has the value itself), "is" or "one_of" (`value` a list). Made by
              `filterOf`, so a filter that exists has a value its column can have.
              On the goal's column the value is the percent in the goal's own words, so "above" of 3 is
              "at least 3 % lower" on a goal that is better lower ("below": at most), the 3 % itself among them; a row
              without a percent is left out.
     sort     `{key, dir}`, `dir` "asc" or "desc"; absent: the goal, best first.
     open     a combination's number to open its drawer (the address's `n=`).
   Nothing here counts or judges the study: the percent, the measures and the sentences are the document's. */
(function () {
  "use strict";
  var EK = window.EK;
  var S = (EK.study = EK.study || {});

  var CHIPS = ["all", "running", "full", "quick", "failed", "out"];
  var STATE_ORDER = { running: 0, full: 1, quick: 2, failed: 3, out: 4 };

  // ------------------------------------------------------------------ columns
  function goalOf(doc) {
    var measures = doc.measures || [];
    return measures.filter(function (m) { return m.goal; })[0] || measures[0] || null;
  }
  function isCode(doc) {
    return !(doc.settings || []).length && (doc.rows || []).some(function (r) { return r.diff_stat; });
  }
  function fixed(key, name, label, extra) {
    return Object.assign({ key: key, group: "fixed", name: name, label: label, today: null, unit: "", align: "left", help: "", frozen: false, hide: false, sort: true }, extra);
  }

  /** Every column of the table in the spec's order: Compare (key `pick`), No., State, Why it stopped, the goal, the other measures,
      the settings in the study's order (a code study: one Change column), Round, and last, off until asked for, Proposed
      by AI (only when some row says `by` is "ai"). `opts.code`: it is a code study, though no row has its change yet. `today` is the starting point's value (raw). */
  function columns(doc, opts) {
    var start = (doc.start || {}), measures = start.measures || {}, cols = [];
    var goal = goalOf(doc);
    cols.push(fixed("pick", "pick", "Compare", { align: "center", frozen: true, sort: false }));
    cols.push(fixed("n", "n", "No.", { align: "right", frozen: true }));
    cols.push(fixed("state", "state", "State", { frozen: true }));
    cols.push(fixed("why", "why", "Why it stopped"));
    var ms = (doc.measures || []).slice().sort(function (a, b) { return (b === goal) - (a === goal); });
    ms.forEach(function (m) {
      cols.push({ key: "m:" + m.name, group: "measure", name: m.name, label: m.label || m.name, today: measures[m.name] == null ? null : measures[m.name],
        unit: m.unit || "", align: "right", help: m.help || "", goal: m === goal, direction: m.direction || "lower", hide: true, sort: true });
    });
    if (isCode(doc) || (opts && opts.code)) {
      cols.push({ key: "change", group: "setting", name: "change", label: "Change", today: null, unit: "", align: "left", help: "", code: true, hide: true, sort: true });
    } else {
      (doc.settings || []).forEach(function (s) {
        var number = s.type === "int" || s.type === "float";
        cols.push({ key: "s:" + s.name, group: "setting", name: s.name, label: s.label || s.name, today: s.today == null ? null : s.today, today_text: s.today_text || "", unit: "",
          align: number ? "right" : "left", help: s.help || "", type: s.type || null, low: s.low, high: s.high, choices: s.choices, hide: true, sort: true });
      });
    }
    cols.push(fixed("round", "round", "Round", { group: "round", align: "right", hide: true }));
    if ((doc.rows || []).some(function (r) { return r.by === "ai"; })) {
      cols.push(fixed("by", "by", "Proposed by AI", { group: "by", hide: true, off: true }));
    }
    return cols;
  }

  /** The columns on show: `choice` is `{hidden: [keys], shown: [keys of columns that are off until asked for],
      onlyChanged}`; with `onlyChanged` a setting column stays only where one of `pageRows` differs from today. */
  function shownColumns(cols, choice, pageRows) {
    var c = choice || {}, hidden = c.hidden || [], shown = c.shown || [];
    return cols.filter(function (col) {
      if (!col.hide) return true;
      if (hidden.indexOf(col.key) >= 0) return false;
      if (col.off && shown.indexOf(col.key) < 0) return false;
      if (c.onlyChanged && col.group === "setting") {
        return (pageRows || []).some(function (r) { return col.code ? true : (r.differs || []).indexOf(col.name) >= 0; });
      }
      return true;
    });
  }

  // ------------------------------------------------------------------ the values the table reads
  function present(v) { return v != null && !(typeof v === "number" && !isFinite(v)); }

  /** A row's raw value in a column (`undefined` where it has none): of a code study's Change, its `diff_stat`, never a sum of it. */
  function cell(col, row) {
    switch (col.group === "fixed" || col.group === "round" || col.group === "by" ? col.key : col.group) {
      case "n": return row.n;
      case "state": return row.state;
      case "why": return row.why || undefined;
      case "round": return row.round;
      case "by": return row.by;
      case "measure": return col.goal && row.change_pct != null ? row.change_pct : (row.measures || {})[col.name];
      case "setting": return col.code ? row.diff_stat || undefined : (row.settings || {})[col.name];
      default: return undefined;
    }
  }

  /** What a sort compares: `{tier, v, then}` or null where the row has none. The goal goes by its percent;
      where the percent is missing but the goal has a value, by that value in the goal's own direction, after those with a percent.
      A change to the code goes by the lines added, then by those removed. */
  function sortValue(col, row) {
    if (col.goal) {
      if (present(row.change_pct)) return { tier: 0, v: row.change_pct };
      var value = (row.measures || {})[col.name];
      return present(value) ? { tier: 1, v: col.direction === "higher" ? value : -value } : null;
    }
    if (col.key === "state") return { tier: 0, v: STATE_ORDER[row.state] == null ? 9 : STATE_ORDER[row.state] };
    var v = cell(col, row);
    if (!present(v) || v === "") return null;
    if (col.code) return { tier: 0, v: v.added || 0, then: v.removed || 0 };
    var rank = typeof v === "number" ? 0 : typeof v === "boolean" ? 1 : 2;
    return { tier: rank, v: typeof v === "string" ? v.toLowerCase() : Number(v) };
  }

  function same(value, wanted) {
    if (typeof value === "number") return Number(wanted) === value && String(wanted).trim() !== "";
    if (typeof value === "boolean") return value === (wanted === true || /^(on|true|yes)$/i.test(String(wanted)));
    return String(value) === String(wanted);
  }
  function matches(col, filter, row) {
    var v = col.goal ? row.change_pct : cell(col, row);
    if (!present(v)) return false;
    var wanted = Number(filter.value), off = col.goal ? 1e-9 : 0;  // the edge of the goal's is inside, whatever its last bit, as `near` counts
    if (filter.op === "above") return typeof v === "number" && (col.goal ? v >= wanted - off : v > wanted);
    if (filter.op === "below") return typeof v === "number" && (col.goal ? v <= wanted + off : v < wanted);
    if (filter.op === "one_of") {
      return (filter.value || []).some(function (w) { return same(v, w); });
    }
    return same(v, filter.value);
  }

  // ------------------------------------------------------------------ filters
  function numeric(col) { return col.group === "measure" || col.type === "int" || col.type === "float"; }
  /** The conditions a column offers, `[{op, words}]`: none but on a measure and on a setting. The goal's are on its percent. */
  function ops(col) {
    var list;
    if (col.group !== "measure" && col.group !== "setting" || col.code) list = [];
    else if (col.goal) list = ["above", "below"];
    else if (numeric(col)) list = ["above", "below", "is"];
    else list = col.type === "bool" || !(col.choices || []).length ? ["is"] : ["is", "one_of"];
    return list.map(function (op) { return { op: op, words: (col.goal ? GOAL_OPS : OPS)[op] }; });
  }
  var OPS = { above: "above", below: "below", is: "equal to", one_of: "one of" }, GOAL_OPS = { above: "at least", below: "at most" };
  /** A filter of what was typed or chosen: `{filter}`, or `{error}`, the sentence that says what is missing. `raw` is a
      text, and of "one_of" a list of them; a choice's value is the choice itself. */
  function filterOf(col, op, raw) {
    function made(value) { return { filter: { column: col.key, op: op, value: value } }; }
    function choice(text) { return (col.choices || []).filter(function (c) { return String(c) === String(text); })[0]; }
    if (!ops(col).some(function (x) { return x.op === op; })) return { error: "Choose a condition." };
    if (numeric(col)) {
      var v = EK.readNumber(raw);
      return v == null ? { error: "Type a number." } : made(v);
    }
    if (col.type === "bool") return /^(on|off)$/.test(String(raw)) ? made(raw === "on") : { error: "Choose a value." };
    if (op === "one_of") {
      var list = Array.isArray(raw) ? raw.map(choice).filter(function (c) { return c !== undefined; }) : [];
      return list.length ? made(list) : { error: "Choose at least one value." };
    }
    if ((col.choices || []).length) return choice(raw) === undefined ? { error: "Choose a value." } : made(choice(raw));
    return String(raw == null ? "" : raw).trim() ? made(String(raw).trim()) : { error: "Type a value." };
  }
  /** The other word of a goal's direction: "higher" of one that is better lower. */
  function away(direction) { return direction === "higher" ? "lower" : "higher"; }
  /** A goal filter's percent in words: as it was typed, up to two decimals; one with more is a key's (*See them*), said to two
      digits, and from 10 on to one decimal, as every change is written. */
  function percentWords(v) { return EK.value(Number(v.toFixed(2)) === v ? v : Number(v >= 10 ? v.toFixed(1) : v.toPrecision(2))); }
  function filterWords(col, f) {
    if (col.goal) {
      var back = f.value < 0, least = (f.op === "above") !== back;
      return col.label + " " + GOAL_OPS[least ? "above" : "below"] + " " + percentWords(Math.abs(f.value)) + " % " + (back ? away(col.direction) : col.direction === "higher" ? "higher" : "lower");
    }
    if (f.op === "one_of") return col.label + " one of " + f.value.map(EK.value).join(", ");
    return col.label + " " + (f.op === "is" && !numeric(col) ? "is" : OPS[f.op]) + " " + EK.value(f.value) + (col.unit ? " " + col.unit : "");
  }

  // ------------------------------------------------------------------ rows
  /** The default sort: the goal, best first (full looks before the others: `GOAL_ORDER`). */
  function defaultSort(doc) {
    var goal = goalOf(doc);
    return { key: goal ? "m:" + goal.name : "n", dir: goal ? "desc" : "asc" };
  }

  /** By the goal full looks come first, whichever way it goes, then quick looks and what runs, then what failed or was left out:
      a figure on a few cases never stands above one on all of them. */
  var GOAL_ORDER = { full: 0, quick: 1, running: 1, failed: 2, out: 2 };
  /** The rows of `doc` (`opts`: as `columns`') that the chip, the reason and the filters leave, in the order of `state.sort`. Missing values
      come last whichever way it goes; on the goal, each group of `GOAL_ORDER` in the goal's order; ties go by number. */
  function rows(doc, state, opts) {
    var s = state || {}, cols = columns(doc, opts), byKey = {};
    cols.forEach(function (c) { byKey[c.key] = c; });
    var chip = s.chip && s.chip !== "all" ? s.chip : null;
    var tests = (s.filters || []).filter(function (f) { return byKey[f.column]; });
    var kept = (doc.rows || []).filter(function (r) {
      if (chip && r.state !== chip) return false;
      if (s.why && r.reason !== s.why) return false;
      return tests.every(function (f) { return matches(byKey[f.column], f, r); });
    });
    var sort = s.sort && byKey[s.sort.key] ? s.sort : defaultSort(doc), col = byKey[sort.key] || byKey.n, sign = sort.dir === "asc" ? 1 : -1;
    var keyed = kept.map(function (r) { return { r: r, k: sortValue(col, r), group: col.goal ? GOAL_ORDER[r.state] : 0 }; });
    keyed.sort(function (a, b) {
      if (a.group !== b.group) return a.group - b.group;
      if ((a.k == null) !== (b.k == null)) return a.k == null ? 1 : -1;
      if (a.k && b.k) {
        if (a.k.tier !== b.k.tier) return (a.k.tier - b.k.tier) * (col.goal ? 1 : sign);
        if (a.k.v !== b.k.v) return (a.k.v < b.k.v ? -1 : 1) * sign;
        if (a.k.then !== b.k.then) return (a.k.then < b.k.then ? -1 : 1) * sign;
      }
      return (a.r.n || 0) - (b.r.n || 0);
    });
    return keyed.map(function (x) { return x.r; });
  }

  // ------------------------------------------------------------------ pages
  /** A page number kept to 1..pages: a filter may leave fewer than there were. */
  function clamp(n, total, size) {
    var pages = Math.max(1, Math.ceil(total / (size || 25)));
    n = Math.floor(Number(n)) || 1;
    return Math.min(Math.max(n, 1), pages);
  }
  /** `{rows, from, to, of, page, pages}`: page `n` (from 1) of `list`; `from` and `to` count from 1 (0 and 0 where there is none). */
  function page(list, n, size) {
    size = size || 25;
    var p = clamp(n, list.length, size), at = (p - 1) * size, shown = list.slice(at, at + size);
    return { rows: shown, from: shown.length ? at + 1 : 0, to: at + shown.length, of: list.length, page: p, pages: Math.max(1, Math.ceil(list.length / size)) };
  }

  /** A phone's pages, one after the other: the first `n` (from 1) of `list`, `{rows, page, more}`; `more` is how many the next press adds. */
  function upTo(list, n, size) {
    var p = clamp(n, list.length, size), shown = list.slice(0, p * size);
    return { rows: shown, page: p, more: Math.min(size, list.length - shown.length) };
  }

  // ------------------------------------------------------------------ the address
  /** The keys of the address this table owns, `{state, why, sort, n}`; a key at its default is left out (of the sort, with
      the document that has the goal). */
  function address(state, doc) {
    var s = state || {}, out = {};
    if (s.chip && s.chip !== "all" && CHIPS.indexOf(s.chip) >= 0) out.state = s.chip;
    if (s.why) out.why = String(s.why);
    var best = doc && defaultSort(doc);
    if (s.sort && s.sort.key && s.sort.dir && !(best && best.key === s.sort.key && best.dir === s.sort.dir)) out.sort = s.sort.key + ":" + (s.sort.dir === "asc" ? "asc" : "desc");
    if (s.open != null && Number(s.open) >= 0 && Math.floor(Number(s.open)) === Number(s.open)) out.n = String(s.open);
    return out;
  }
  /** The table's state from an address: `query` is its keys as an object, or a query string; what is not a known value is left out. */
  function fromAddress(query) {
    var q = query || {}, out = {};
    if (typeof q === "string") {
      var found = {};
      new URLSearchParams(q.replace(/^\?/, "")).forEach(function (v, k) { found[k] = v; });
      q = found;
    }
    if (CHIPS.indexOf(q.state) >= 0 && q.state !== "all") out.chip = q.state;
    if (q.why) out.why = String(q.why);
    var at = String(q.sort || "").lastIndexOf(":");
    if (at > 0 && /^(asc|desc)$/.test(q.sort.slice(at + 1))) out.sort = { key: q.sort.slice(0, at), dir: q.sort.slice(at + 1) };
    if (/^\d+$/.test(String(q.n == null ? "" : q.n))) out.open = Number(q.n);
    return out;
  }

  /** `state` as this document can show it, `{state, lost}`: a reason no row has, a column that is not there and a number
      that is not in the run are left out (`lost` is that number); the chip is the one a reason's rows are under. */
  function reconcile(state, doc, opts) {
    var s = Object.assign({}, state), lost = null;
    if (s.why) {
      var of = (doc.rows || []).filter(function (r) { return r.reason === s.why; })[0];
      if (!of) delete s.why;
      else if (!(doc.rows || []).some(function (r) { return r.reason === s.why && r.state === s.chip; })) s.chip = of.state;
    }
    if (s.sort && !columns(doc, opts).some(function (c) { return c.key === s.sort.key && c.sort; })) delete s.sort;
    if (s.open != null && !rowOfNumber(doc, s.open)) { lost = s.open; delete s.open; }
    return { state: s, lost: lost };
  }
  /** The row of a combination's number, or the starting point of its own; null where the run has none. */
  function rowOfNumber(doc, n) {
    var start = doc.start || {};
    return (doc.rows || []).filter(function (r) { return r.n === n; })[0] || (start.id && start.n === n ? start : null);
  }

  // ------------------------------------------------------------------ sorting by a head
  /** The sort after a click on the head `key`: its best side first (the goal and a measure that is better higher from the
      top), and the other way on the one it is sorted by. */
  function nextSort(doc, sort, key, opts) {
    var now = sort || defaultSort(doc), col = columns(doc, opts).filter(function (c) { return c.key === key; })[0] || {};
    if (now.key === key) return { key: key, dir: now.dir === "asc" ? "desc" : "asc" };
    return { key: key, dir: col.goal || (col.group === "measure" && col.direction === "higher") ? "desc" : "asc" };
  }
  /** A column's name inside a sentence: "tour length", "number". */
  function nameOf(col) { return col.key === "n" ? "number" : EK.uncapital(col.label); }
  /** Which way a column is sorted, in words: "best first". */
  function wayWords(col, dir) {
    var up = dir === "asc";
    if (col.goal) return up ? "best last" : "best first";
    if (col.key === "state") return up ? "running first" : "left out first";
    if (col.code) return up ? "least added first" : "most added first";
    if (col.type === "bool") return up ? "off first" : "on first";
    if (numeric(col) || col.key === "n" || col.key === "round") return up ? "smallest first" : "largest first";
    return up ? "A to Z" : "Z to A";
  }
  /** A sort in words: "tour length, best first, full looks first"; the last only where `opts.rows` (those that are shown; every
      row without) has full looks and others. */
  function sortWords(doc, sort, opts) {
    var now = sort || defaultSort(doc), col = columns(doc, opts).filter(function (c) { return c.key === now.key; })[0];
    var list = (opts && opts.rows) || doc.rows || [], full = list.filter(function (r) { return r.state === "full"; }).length;
    return col ? nameOf(col) + ", " + wayWords(col, now.dir) + (col.goal && full && full < list.length ? ", full looks first" : "") : "";
  }

  // ------------------------------------------------------------------ what a poll changed
  /** What changed from the rows `was` to the rows `next`, each `{id, cls, cells: [markup]}`: `gone` (ids whose row is
      taken away) and, per row of `next` in its order, `{id, fresh (a new row), cells (the places that changed), cls}`.
      A row with another number of cells is a new one. */
  function changes(was, next) {
    var before = {}, now = {};
    was.forEach(function (r) { before[r.id] = r; });
    next.forEach(function (r) { if (before[r.id] && before[r.id].cells.length === r.cells.length) now[r.id] = true; });
    return { gone: was.filter(function (r) { return !now[r.id]; }).map(function (r) { return r.id; }),
      rows: next.map(function (r) {
        var old = now[r.id] ? before[r.id] : null, cells = [];
        if (old) r.cells.forEach(function (c, i) { if (c !== old.cells[i]) cells.push(i); });
        return { id: r.id, fresh: !old, cells: cells, cls: !!old && old.cls !== r.cls };
      }) };
  }

  // ------------------------------------------------------------------ side by side
  /** The names (of `settings`: names, or the document's setting objects) whose values the two rows do not share. */
  function differ(a, b, settings) {
    var one = (a && a.settings) || {}, two = (b && b.settings) || {};
    return (settings || []).map(function (s) { return typeof s === "string" ? s : s.name; }).filter(function (name) {
      return !sameValue(one[name], two[name]);
    });
  }
  function sameValue(x, y) { return x === y || (x == null && y == null); }

  Object.assign(S, { table: { CHIPS: CHIPS, columns: columns, shownColumns: shownColumns, cell: cell, defaultSort: defaultSort, rows: rows,
    ops: ops, filterOf: filterOf, filterWords: filterWords, clamp: clamp, page: page, upTo: upTo, address: address, fromAddress: fromAddress, reconcile: reconcile,
    rowOfNumber: rowOfNumber, nextSort: nextSort, sortWords: sortWords, wayWords: wayWords, changes: changes, differ: differ, goalOf: goalOf } });
})();

/* The table on the page: the tab Combinations (`EK.study.combinationsHtml`, whole; `drawCombinations`, what changed),
   what is picked, and what is pressed there (`combinationActs`). The controls (chips, filters, popovers, Find a number,
   Columns, the switch) are drawn once, with the tab; a poll changes the counts in the chips, the conditions in force,
   the head, the cells that are others, and the line under the table, each by itself, so that nothing that is typed,
   open, pressed or scrolled is lost. What the reader chose is `EK.study.st.table`, in no document. On a phone the same
   rows are cards (`EK.comboCards`), the popovers are sheets (`Sort` among them) and the pages follow one another; a page
   number is then how many of them are shown, so that a phone that is turned shows the same. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = EK.study, T = S.table, PAGE = 25, NONE = { rows: [], measures: [], settings: [], counts: {}, start: {} };

  // ------------------------------------------------------------------ what the reader chose
  /** The table's state from an address: what the pure part reads, and `page`, `hidden` and `shown` (columns), `onlyChanged`
      (settings columns), `onlyChanges` (cells), `pop` (the popover that is open) and `draft` (its filter). */
  function newTable(query) {
    return Object.assign({ chip: "all", why: null, filters: [], sort: null, open: null, page: 1, hidden: [], shown: [], onlyChanged: false, onlyChanges: false, pop: null, draft: {}, left: 0 },
      T.fromAddress(query));
  }
  function own() { return S.st.table || (S.st.table = newTable({})); }
  function rowsDoc() { return S.st.combos || NONE; }
  function study() { return { code: S.isCode() }; }
  /** What the sort is said of: the rows that the chip, the reason and the filters leave. */
  function shown() { return Object.assign(study(), { rows: T.rows(rowsDoc(), own(), study()) }); }
  /** The row of a combination, by its id; undefined where the table has none. */
  function rowOf(id) { return rowsDoc().rows.filter(function (r) { return r.id === id; })[0]; }
  /** Bring what an address asked for to the document that came: what is not there is dropped. */
  function reconcileTable() {
    var t = own(), shown = S.st.drawerOf != null ? S.st.drawerOf : null, got = T.reconcile(Object.assign({}, t, { open: shown != null ? null : t.open }), rowsDoc(), study());
    S.st.lost = got.lost;
    if (got.lost != null) S.st.toOpen = null;
    Object.assign(t, { chip: "all", why: null, sort: null, open: null }, got.state);
    t.open = shown != null ? shown : t.open;  // a drawer that is open stays so, in the address too
  }
  /** The table's own keys of the page's address. */
  function tableKeys() { return T.address(own(), S.st.combos); }

  // ------------------------------------------------------------------ what is picked
  function picks() { return S.st.picks || []; }
  /** Pick a combination; of three the one picked first goes, and is the answer (else null). The starting point cannot be picked. */
  function pick(id) {
    if ((S.combo(id) || {}).base || picks().indexOf(id) >= 0) return null;
    var list = picks().concat([id]), gone = list.length > 2 ? list.shift() : null;
    S.st.picks = list;
    return gone;
  }
  function unpick(id) { S.st.picks = picks().filter(function (p) { return p !== id; }); }
  /** A combination's number: the table's, or the tries'. */
  function numberOf(id) { return (rowOf(id) || S.combo(id) || {}).n; }
  function rowHref(row) { return S.linkTo({ view: "combinations", n: row.n }); }
  /** The picked bar; empty on a tab that shows no combination. */
  function pickedHtml() {
    if (["overview", "combinations", "settings", "code", "cases"].indexOf(S.st.view) < 0) return "";
    var list = picks().map(function (id) { return { id: id, n: numberOf(id) }; }).filter(function (p) { return p.n != null; });
    return EK.isPhone() ? EK.pickedTray(list) : EK.pickedBar(list, rowHref);
  }

  // ------------------------------------------------------------------ the parts
  /** The percent at either end of the goal's bars: room about the furthest gain (a change the other way may be much
      further: it is drawn to the end), in steps, so that it seldom moves. */
  function barScale(rows) {
    var all = rows.map(function (r) { return r.change_pct; }).filter(function (v) { return v != null && isFinite(v); });
    var most = Math.max.apply(null, [0].concat(all));
    if (!(most > 0)) most = Math.max.apply(null, [0].concat(all.map(Math.abs)));
    return [0.5, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100].filter(function (v) { return v >= most * 1.05; })[0] || most || 1;
  }
  /** The reasons under the chip: `[{key, label, count}]`, `count` the rows it leaves; the one that is on stays, with none. */
  function reasons() {
    var t = own();
    if (t.chip !== "failed" && t.chip !== "out") return [];
    var list = ((S.st.status.runs || {}).reasons || []), names = {};
    list.forEach(function (r) { names[r.label] = (names[r.label] || 0) + 1; });
    return list.map(function (r) {
      return { key: r.key, words: names[r.label] > 1 && r.words ? r.words.replace(/\.$/, "") : r.label, title: r.words || null, on: t.why === r.key,
        count: rowsDoc().rows.filter(function (x) { return x.reason === r.key && x.state === t.chip; }).length };
    }).filter(function (r) { return r.count || r.on; });
  }
  function reasonWords(key) { return ((((S.st.status.runs || {}).reasons || []).filter(function (r) { return r.key === key; })[0]) || { label: key }).label; }
  var SHORT = { full: "Full", quick: "Quick" };  // a chip's word, of a phone
  /** The chips of the states, with the document's counts; *Running* while something can be. */
  function chips() {
    var t = own(), counts = rowsDoc().counts || {}, phone = EK.isPhone();
    return T.CHIPS.map(function (key) {
      return { key: key, words: key === "all" ? "All" : (phone && SHORT[key]) || EK.stateWord(key), state: key === "all" ? null : key, count: counts[key] || 0, on: t.chip === key,
        hidden: key === "running" && !rowsDoc().live && !counts.running && t.chip !== key };
    });
  }
  var NOTE = "combo-all";
  function noteOpen() { return !!(S.st.openNotes || {})[NOTE]; }
  /** What the chip All counts, and what the strip's *tried* does; every number is a key. */
  function allWords() {
    var out = (rowsDoc().counts || {}).out, ran = S.st.status.ran;
    return html`Every combination the search drew${S.isLive() ? " so far" : ""}${out ? ", the " + (out === 1 ? "one" : EK.int(out)) + " left out among them" : ""}.${ran && ran.combinations != null
      ? html` <em>${EK.int(ran.combinations)} tried</em> counts the ones that were run, ${S.todays()} among them.` : ""}`;
  }
  /** The columns that can be off: every measure but the goal, every setting, and who proposed. */
  function choosable(cols) { return cols.filter(function (c) { return (c.group === "measure" && !c.goal) || c.group === "setting" || c.group === "by"; }); }
  function offKeys(cols) { var t = own(); return choosable(cols).filter(function (c) { return c.off ? t.shown.indexOf(c.key) < 0 : t.hidden.indexOf(c.key) >= 0; }).map(function (c) { return c.key; }); }
  function columnsWords(cols) { var all = choosable(cols).length; return "Columns · " + (all - offKeys(cols).length) + " of " + all; }
  function columnOf(key) { return allColumns().filter(function (c) { return c.key === key; })[0]; }
  function allColumns() { return T.columns(rowsDoc(), study()); }
  /** The conditions in force, in words: the chip, the reason, the filters. */
  function inForce() {
    var t = own();
    return [t.chip !== "all" ? EK.stateWord(t.chip) : "", t.why ? reasonWords(t.why) : ""].concat(filterWords().map(function (f) { return f.words; })).filter(Boolean);
  }
  function filterWords() {
    return own().filters.map(function (f) {
      var col = columnOf(f.column);
      return { words: col ? T.filterWords(col, f) : f.column, title: col && col.goal ? "Combinations without a percent are left out." : null };
    });
  }
  /** What the tab says in place of its table: nothing while it has rows. */
  function noRows() {
    var s = S.st.status, d = S.st.combos;
    if (!d) return S.st.rowsOwed ? "The combinations could not be read. Asking again." : "No combinations to show.";
    if (d.rows.length) return "";
    return s.phase === "queued" ? "Waiting for its turn." : s.phase === "starting" || s.phase === "search" ? "The first combinations land here soon." : "No combination was tried.";
  }
  /** What the rows are sorted by. */
  function sorted() { var t = own(); return t.sort && columnOf(t.sort.key) ? t.sort : T.defaultSort(rowsDoc()); }
  /** The *Sort* button of a phone: `{words, way (the arrow), label}`. */
  function sortButton() {
    var sort = sorted(), col = columnOf(sort.key);
    return { words: "Sort: " + (col ? col.label : ""), way: sort.dir === "asc" ? "↑" : "↓", label: "Sort: " + T.sortWords(rowsDoc(), sort, shown()) };
  }
  /** Every part of the tab that a poll may change. */
  function parts() {
    var t = own(), d = rowsDoc(), phone = EK.isPhone(), list = T.rows(d, t, study()), all = allColumns(), sort = sorted(), goal = T.goalOf(d) || {}, none = noRows();
    var words = T.sortWords(d, sort, { code: S.isCode(), rows: list }).replace(/, best first(?=,|$)/, ""), drawn = { picks: picks(), onlyChanges: t.onlyChanges, direction: goal.direction, scale: barScale(d.rows), live: !!d.live && S.isLive(), waits: S.unread(), href: rowHref, pickOf: S.pickNameOf };
    var of = phone ? cards(list, all, words, drawn) : table(list, all, sort, words, drawn), why = reasons();
    return { phone: phone, none: none, table: of.table, columns: columnsWords(all), sort: sortButton(),
      slots: { "combo-all": String(EK.infoButton(NOTE, "What All counts", noteOpen())), "combo-all-note": noteOpen() ? String(EK.infoText(NOTE, allWords())) : "",
        "combo-reasons": String(why.length ? EK.chips(why, { label: "Show by reason", act: "reason-chip", cls: "is-reasons" }) : ""), "combo-filters": String(EK.filterRow(filterWords())),
        "combo-picked": String(pickedHtml()), "combo-foot": String(of.foot),
        "combo-empty": String(none ? html`<div class="plot-empty"><p class="type-body">${none}</p></div>` : list.length ? "" : html`<div class="combo-nothing"><p class="type-body">Nothing matches: ${inForce().join(" · ")}.</p>${EK.button("Clear", { kind: "secondary", size: "s", act: "table-clear" })}</div>`) } };
  }
  /** The table of a desktop, a page of `list`, and the line under it. */
  function table(list, all, sort, words, drawn) {
    var t = own(), pg = T.page(list, t.page, PAGE);
    var foot = pg.of ? html`<span>${pg.from === pg.to ? EK.int(pg.from) : EK.int(pg.from) + " to " + EK.int(pg.to)} of ${EK.int(pg.of)} · sorted by ${words}</span>${pg.pages > 1 ? html`<span class="actions">${turn("Previous", pg.page - 1, pg.page > 1)}${turn("Next", pg.page + 1, pg.page < pg.pages)}</span>` : ""}` : "";
    return { foot: foot, table: EK.comboTable(Object.assign({ cols: T.shownColumns(all, t, pg.rows), rows: pg.rows, sort: sort }, drawn)) };
  }
  /** The cards of a phone: those picked, whatever the filter, then the first of `list`; and the press that shows more of it. */
  function cards(list, all, words, drawn) {
    var top = picks().map(rowOf).filter(Boolean), rest = list.filter(function (r) { return picks().indexOf(r.id) < 0; }), up = T.upTo(rest, own().page, PAGE);
    var shown = list.length - rest.length + up.rows.length;  // of those the filter leaves
    var foot = up.more ? EK.button("Show " + EK.int(up.more) + " more · " + EK.int(shown) + " of " + EK.int(list.length), { kind: "secondary", act: "more", attrs: { "data-to": up.page + 1, "data-from": top.length + up.rows.length } })
      : list.length ? html`<span>${EK.plural(list.length, "combination")} shown</span>` : "";
    return { foot: foot, table: EK.comboCards(Object.assign({ cols: all, picked: top, rest: up.rows, then: words }, drawn)) };
  }
  function turn(word, to, can) { return EK.button(word, { kind: "secondary", size: "s", act: "page", arg: word, cls: "pill-btn", label: word + " page", attrs: { "data-to": to, "aria-disabled": can ? null : "true" } }); }

  // ------------------------------------------------------------------ the tab
  /** Where the file of the combinations is: of the kind of case that is shown. */
  function csvHref() { return EK.withToken(EK.studyPath(S.st.slug, "/download/combinations" + S.runQ(kindShown()))); }
  function kindShown() { return ((S.st.status || {}).group || {}).name || ""; }
  function tools(p) {
    function opens(which, words, o) { return EK.button(words, Object.assign({ kind: "secondary", size: "s", act: "pop", arg: which, cls: "pill-btn", haspopup: "dialog", expanded: "false", id: "pop-" + which }, o)); }
    var find = html`<form class="combo-find" data-submit="find-number"><input type="text" class="input" id="find-number" inputmode="numeric" data-input="find-typed" placeholder="Find a number" aria-label="Find a combination by its number" autocomplete="off"><span class="field-msg is-error" id="find-error" role="alert"></span></form>`;
    var only = S.isCode() ? "" : html`<button type="button" class="combo-switch" role="switch" id="only-changes" aria-checked="${own().onlyChanges ? "true" : "false"}" data-act="only-changes"><i aria-hidden="true"></i><span>Only changes</span></button>`;
    var csv = EK.link("Save as .csv", { href: csvHref(), download: true, cls: "pill-btn combo-csv", attrs: { title: "Every combination, whatever the filter shows" } });
    var controls = p.phone ? html`<div class="combo-controls">${opens("sort", html`<span class="sort-words">${p.sort.words}</span><span class="sort-way" aria-hidden="true">${p.sort.way}</span>`, { label: p.sort.label, cls: "pill-btn combo-sort" })}${opens("filter", "Filter")}${only}</div>
        <div class="combo-controls">${find}${csv}</div><div id="combo-pop"></div>`
      : html`<div class="combo-controls">${find}${opens("filter", "+ Filter")}${opens("columns", p.columns)}${only}${csv}<div id="combo-pop"></div></div>`;
    return html`<div class="combo-tools"><div id="combo-chips">${EK.chips(chips(), { label: "Show by state", act: "chip", then: { all: html`<span data-slot="combo-all">${EK.raw(p.slots["combo-all"])}</span>` } })}</div>${controls}</div>`;
  }
  /** The tab, whole. */
  function combinationsHtml(p) {
    p = p || parts();
    function slotOf(name) { return html`<div data-slot="${name}">${EK.raw(p.slots[name])}</div>`; }
    return html`<div class="combos${p.phone ? " is-cards" : ""}${p.none ? " is-none" : ""}" id="combos">${tools(p)}${slotOf("combo-all-note")}${slotOf("combo-reasons")}${slotOf("combo-filters")}${slotOf("combo-picked")}
      ${p.phone ? p.table.markup : html`<div class="combo-box" id="combo-box"><div class="combo-scroll" id="combo-scroll" tabindex="0" role="region" aria-label="Combinations">${p.table.markup}</div><p class="combo-more" id="combo-more" hidden></p></div>`}
      ${slotOf("combo-empty")}${slotOf("combo-foot")}</div>`;
  }
  var drawn = null, drawnOf = "";
  /** Put the tab on the page, or bring it up to the run: the parts that are others, and nothing else. */
  function drawCombinations(panel) {
    var p = parts(), box = document.getElementById("combos");
    S.st.slots = null;
    if (!box || drawn.phone !== p.phone) drawWhole(panel, p, box);
    else patch();
    drawn = p;
    drawnOf = kindShown();
    moreRight();
    function patch() {
      box.classList.toggle("is-none", !!p.none);
      syncChips(document.getElementById("combo-chips"), chips());
      syncText(EK.$("#pop-columns span"), p.columns);
      if (kindShown() !== drawnOf) leaveKind();
      if (p.phone) drawSortButton(p.sort, drawn.sort);
      var csv = EK.$(".combo-csv"), only = document.getElementById("only-changes");
      if (csv && csv.getAttribute("href") !== csvHref()) csv.setAttribute("href", csvHref());
      if (only) only.setAttribute("aria-checked", own().onlyChanges ? "true" : "false");
      Object.keys(p.slots).forEach(function (name) {
        if (p.slots[name] !== drawn.slots[name]) S.redraw(EK.$('[data-slot="' + name + '"]', box), p.slots[name]);
      });
      if (p.table.head !== drawn.table.head) S.redraw(document.getElementById("combo-head"), p.table.head);
      patchRows(document.getElementById("combo-rows"), drawn.table.rows, p.table.rows, p.phone);
    }
  }
  /** The tab, whole: when it is shown, and when the page became a phone's or a desktop's (`was` is the tab of before: what is
      typed, open and focused in it goes over). */
  function drawWhole(panel, p, was) {
    var t = own(), inside = was && panel.contains(document.activeElement), place = was && S.placeOf(panel), number = was ? document.getElementById("find-number").value : "", open = was && t.pop === "filter";
    if (open) t.draft.value = typed();
    S.hoverEscape();
    t.pop = null;
    EK.alone(null);  // the sheet of before, if one was open
    panel.innerHTML = String(combinationsHtml(p));
    var scroll = document.getElementById("combo-scroll");
    if (scroll && !p.phone) {
      scroll.scrollLeft = t.left;
      scroll.addEventListener("scroll", function () { t.left = scroll.scrollLeft; moreRight(); });
    }
    if (number) document.getElementById("find-number").value = number;
    if (open) openPop("filter");
    if (place && !place() && inside && !panel.contains(document.activeElement)) listEl().focus({ preventScroll: true });
  }
  function drawSortButton(now, was) {
    if (now.label === was.label && now.words === was.words && now.way === was.way) return;
    var button = document.getElementById("pop-sort");
    button.setAttribute("aria-label", now.label);
    syncText(EK.$(".sort-words", button), now.words);
    syncText(EK.$(".sort-way", button), now.way);
  }
  /** Where the app's bar ends, which stays over the top of the page. */
  function barEnd() { var bar = document.getElementById("bar"); return bar ? bar.getBoundingClientRect().bottom : 0; }
  /** Draw, and leave the cards that are read where they are on the screen: of those in sight before and still there, the one that
      moved least says by how much the page goes along. While the list's head is in sight nothing does; nor is there anything
      to hold but the cards of a phone. */
  function holdCards(draw) {
    function list() { return EK.isPhone() && S.st.view === "combinations" ? document.getElementById("combo-rows") : null; }
    var tops = {}, least = null, body = list(), end = body ? barEnd() : 0;
    if (body && body.getBoundingClientRect().top < end) EK.$$("article", body).forEach(function (el) {
      var at = el.getBoundingClientRect();
      if (at.bottom > end && at.top < window.innerHeight) tops[el.getAttribute("data-arg")] = at.top;
    });
    draw();
    body = list();
    if (body) EK.$$("article", body).forEach(function (el) {
      var top = tops[el.getAttribute("data-arg")], by = top == null ? null : el.getBoundingClientRect().top - top;
      if (by != null && (least == null || Math.abs(by) < Math.abs(least))) least = by;
    });
    if (least) window.scrollBy(0, least);
  }
  /** Another kind of case is shown: what the controls say of the one before goes (an open popover, a number that was not there). */
  function leaveKind() {
    var t = own(), input = document.getElementById("find-number");
    t.pop = null;
    t.draft = {};
    EK.alone(null);
    document.getElementById("combo-pop").innerHTML = "";
    expanded(null);
    syncText(document.getElementById("find-error"), "");
    input.removeAttribute("aria-invalid");
  }
  function syncText(el, text) { if (el && el.textContent !== text) el.textContent = text; }
  /** Bring the chips to their counts, and to the one that is on, in place: they are never drawn again. */
  function syncChips(el, list) {
    EK.$$(".seg-chip", el).forEach(function (b) {
      var c = list.filter(function (x) { return x.key === b.getAttribute("data-arg"); })[0], count = b.querySelector("b");
      b.setAttribute("aria-pressed", c.on ? "true" : "false");
      b.hidden = c.hidden;
      syncText(count, EK.int(c.count));
    });
  }
  /** What has the focus when what had it is gone: the rows, or the tab. */
  function listEl() { return document.getElementById("combo-scroll") || document.getElementById("combo-rows"); }
  /** Bring the rows on the page (the `cards` of a phone) from `was` to `next`: the cells that changed, the rows that came and
      went, their order. What has the focus keeps it; when its row went, the table has it. */
  function patchRows(body, was, next, cards) {
    var had = document.activeElement, inside = had && body.contains(had), place = inside ? S.placeOf(body) : null, at = {}, tag = cards ? "article" : "tr";
    (cards ? [].slice.call(body.children) : EK.$$("tr", body)).forEach(function (el) { at[el.getAttribute("data-arg")] = el; });
    var change = T.changes(was, next);
    function made(markup) { var t = document.createElement(cards ? "div" : "tbody"); t.innerHTML = markup; return t.firstChild; }
    change.gone.forEach(function (id) { if (at[id]) at[id].remove(); });
    change.rows.forEach(function (c, i) {
      var r = next[i], el = !c.fresh ? at[c.id] : made((cards ? EK.cardItem : EK.comboRow)(r));
      if (c.cls) el.className = r.cls;
      if (c.cells.length) {
        var fresh = [].slice.call(made("<" + tag + ">" + r.cells.join("") + "</" + tag + ">").children);
        c.cells.forEach(function (k) { el.replaceChild(fresh[k], el.children[k]); });
      }
      if (body.children[i] !== el) body.insertBefore(el, body.children[i] || null);
    });
    if (!inside || document.activeElement === had) return;
    if (had.isConnected) had.focus({ preventScroll: true });
    else if (!place()) listEl().focus({ preventScroll: true });
  }
  /** The line under the table: how many settings' columns are past its right edge. */
  function moreRight() {
    var box = document.getElementById("combo-scroll"), line = document.getElementById("combo-more"), n = 0;
    if (!box || !line) return;
    var edge = box.scrollLeft + box.clientWidth + 1;
    EK.$$("tr:last-child th.c-setting", document.getElementById("combo-head")).forEach(function (th) { if (th.offsetLeft + th.offsetWidth > edge) n += 1; });
    syncText(line, moreWords(n));
    line.hidden = !n;
    document.getElementById("combo-box").classList.toggle("has-more", n > 0);
  }
  function moreWords(n) { return n ? EK.plural(n, "more setting") + " →" : ""; }
  /** Say something once, in the page's live region. */
  function sayTable(text) { var el = document.getElementById("table-said"); if (el) el.textContent = text; }

  // ------------------------------------------------------------------ the popovers; on a phone, sheets
  var PANELS = { sort: sortPanel, filter: filterPanel, columns: columnsPanel };
  function expanded(which) { Object.keys(PANELS).forEach(function (k) { var b = document.getElementById("pop-" + k); if (b) b.setAttribute("aria-expanded", which === k ? "true" : "false"); }); }
  function openPop(which) {
    var t = own(), host = document.getElementById("combo-pop"), was = t.pop;
    if (was === "filter") own().draft.value = typed();
    t.pop = was === which ? null : which;
    expanded(t.pop);
    EK.alone(null);
    host.innerHTML = t.pop ? String(PANELS[t.pop]()) : "";
    // A sheet begins at its name, or where it is sorted: a field that has the focus would bring the keyboard over it.
    var first = t.pop && EK.$(t.pop === "sort" ? '[aria-pressed="true"]' : EK.isPhone() ? "h3" : "input", host), opener = document.getElementById("pop-" + (t.pop || was));
    if (first) first.focus(); else if (opener) opener.focus();
    if (t.pop && EK.isPhone()) EK.alone(host);  // a sheet is modal
  }
  /** Close the popover that is open; whether there was one. */
  function closePop() {
    if (S.st.view !== "combinations" || !own().pop || !document.getElementById("combo-pop")) return false;
    openPop(own().pop);
    return true;
  }
  /** The filter being made: the columns there are to choose from, its own of those whose name has what was typed, its
      condition, its value, and what is wrong with it. */
  function draft() {
    var d = own().draft, find = String(d.find || "").toLowerCase(), cols = allColumns().filter(function (c) { return T.ops(c).length; });
    var found = cols.filter(function (c) { return c.label.toLowerCase().indexOf(find) >= 0; });
    var col = found.filter(function (c) { return c.key === d.column; })[0] || found[0], offered = col ? T.ops(col) : [];
    var op = offered.some(function (x) { return x.op === d.op; }) ? d.op : (offered[0] || {}).op;
    return { cols: cols, column: col ? col.key : null, col: col, ops: offered, op: op, value: d.value, error: d.error, find: d.find };
  }
  function filterPanel() { var d = draft(); return EK.filterPanel(Object.assign(d, { condition: EK.filterCondition(d), sheet: EK.isPhone() })); }
  /** What *Sort* offers: the measures, the settings and the rest of what a card shows. */
  function sortOf() {
    var all = allColumns().filter(function (c) { return c.sort; }), sort = sorted(), col = columnOf(sort.key);
    function of(groups) { return all.filter(function (c) { return groups.indexOf(c.group) >= 0; }); }
    return { groups: [["Measures", of(["measure"])], [S.isCode() ? "Code" : "Settings", of(["setting"])], ["Other", of(["fixed", "round"])]], sort: sort, way: col ? T.wayWords(col, sort.dir) : "" };
  }
  function sortPanel() { return EK.sortPanel(sortOf()); }
  function columnsPanel() { var all = allColumns(); return EK.columnsPanel({ cols: choosable(all), off: offKeys(all), settings: !S.isCode(), onlyChanged: own().onlyChanged }); }
  /** The value as it stands in the popover. */
  function typed() {
    var many = EK.$$('[name="filter-value"]'), one = document.getElementById("filter-value");
    return many.length ? many.filter(function (b) { return b.checked; }).map(function (b) { return b.value; }) : one ? one.value : "";
  }
  /** Where what is typed next belongs: the value of the column that was picked, or, where it has a list of them, the condition. */
  function toValue() {
    var col = draft().col, to = (col && (col.choices || []).length && document.getElementById("filter-op")) || document.getElementById("filter-value");
    if (to) to.focus();
  }
  function drawCondition() { document.getElementById("filter-condition").innerHTML = String(EK.filterCondition(draft())); }

  // ------------------------------------------------------------------ what is pressed
  /** Bring the tab to a new choice: from the first page, and into the address. */
  function choose(change) {
    Object.assign(own(), { page: 1 }, change);
    S.drawView();
    S.keepAddress();
  }
  function clearAll() { return { chip: "all", why: null, filters: [] }; }
  /** Redraw after `el` was pressed, with what now stands in its place where it was on the screen: a bar that comes above the
      table moves nothing under the pointer. On a phone it went to the top of the cards: the others stay (`holdCards`). */
  function inPlace(el, selector) {
    if (EK.isPhone()) { holdCards(S.drawView); return; }
    var y = el.getBoundingClientRect().top;
    S.drawView();
    var now = EK.$(selector);
    if (now) window.scrollBy(0, now.getBoundingClientRect().top - y);
  }
  function arg(el) { return el.getAttribute("data-arg"); }
  function combinationActs() {
    return {
      chip: function (el) { choose({ chip: arg(el), why: null }); },
      "reason-chip": function (el) { choose({ why: own().why === arg(el) ? null : arg(el) }); },
      "table-clear": function () { choose(clearAll()); listEl().focus({ preventScroll: true }); },
      sort: function (el) {
        var d = rowsDoc();
        choose({ sort: T.nextSort(d, own().sort, arg(el), study()) });
        if (own().pop === "sort") S.redraw(document.getElementById("sort-list"), String(EK.join(EK.sortRows(sortOf()))));
        sayTable("Sorted by " + T.sortWords(d, own().sort, shown()));
      },
      page: function (el) { own().page = Number(el.getAttribute("data-to")); S.drawView(); },
      /** A phone's next page, under the one before: the first card of it has the focus. */
      more: function (el) {
        own().page = Number(el.getAttribute("data-to"));
        S.drawView();
        var card = EK.$$("#combo-rows article")[Number(el.getAttribute("data-from"))], link = card && EK.$("a", card);
        if (link) link.focus({ preventScroll: true });
      },
      "only-changes": function () { own().onlyChanges = !own().onlyChanges; S.drawView(); },
      /** A row, its number, a picked number: the combination's drawer. A tick box and text that is being selected are not it. */
      row: function (el, ev) {
        if (ev && ev.target && ev.target.closest && ev.target.closest(".c-pick")) return;
        if (el.tagName !== "A") {
          if (window.getSelection && String(window.getSelection())) return;
          var link = el.querySelector("a");
          if (link) link.focus({ preventScroll: true });  // what has the focus again when the drawer closes
        }
        S.comboDrawer(arg(el));
      },
      tick: function (el) {
        var id = arg(el), gone = null;
        if (el.checked) gone = pick(id); else unpick(id);
        if (gone) EK.toast("done", "Two at most: " + numberOf(gone) + " is not selected any more");
        if (EK.isPhone()) sayTable(numberOf(id) + (el.checked ? " is selected, on top of the list" : " is not selected any more"));
        inPlace(el, '#combo-rows input[data-arg="' + id + '"]');
      },
      /** No promise: its button keeps the focus, which the drawer gives back. */
      "compare-two": function () { S.pairDrawer(picks()[0], picks()[1]); },
      pick: function (el) { fromCard(); pick(arg(el)); S.drawView(); },
      unpick: function (el) { fromCard(); unpick(arg(el)); S.drawView(); },
      "unpick-all": function () {
        S.st.picks = [];
        holdCards(S.drawView);
        var to = listEl() || EK.$(".tab.is-on");
        if (to) to.focus({ preventScroll: true });
      },
      "find-number": function () {
        var input = document.getElementById("find-number"), text = input.value.trim(), row = /^\d+$/.test(text) ? T.rowOfNumber(rowsDoc(), Number(text)) : null;
        var said = !text ? "" : row ? "" : /^\d+$/.test(text) ? notHere(text) : "Type a number.";
        syncText(document.getElementById("find-error"), said);
        if (said) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid");
        if (!row) return;
        var was = S.st.drawer;
        S.comboDrawer(row.id);
        if (S.st.drawer === was) return;  // none opened: what was typed stays
        input = document.getElementById("find-number");  // the list may have been drawn again
        if (input) input.value = "";  // the next number is typed into an empty field
      },
      /** What was wrong with a number is said until the next typing. */
      "find-typed": function (input) {
        syncText(document.getElementById("find-error"), "");
        input.removeAttribute("aria-invalid");
      },
      pop: function (el) { openPop(arg(el)); },
      /** Cancel, or Done: a filter that was not added is let go (Escape keeps what was typed). */
      /** A press beside a sheet: as Escape. */
      "pop-out": function () { closePop(); },
      "pop-close": function () { var filter = own().pop === "filter"; closePop(); if (filter) own().draft = {}; },
      "filter-find": function (el) {
        var d = own().draft, was = draft().column;
        d.find = el.value;
        document.getElementById("filter-column").innerHTML = String(EK.join(EK.filterColumns(draft())));
        if (draft().column === was) return;
        Object.assign(d, { column: draft().column, value: "", error: "" });
        drawCondition();
      },
      /** An arrow key in the list of columns stays there; a picker, and anything else that chose for it, goes on to the value. */
      "filter-column": function (el) {
        Object.assign(own().draft, { column: el.value, value: "", error: "" });
        drawCondition();
        if (EK.isPhone() || document.activeElement !== el) toValue();
      },
      /** A press on one of them, also on the one that is chosen. */
      "filter-take": function (el, ev) { if (!EK.isPhone() && ev.target.tagName === "OPTION") toValue(); },
      "filter-op": function (el) {
        Object.assign(own().draft, { value: typed(), op: el.value, error: "" });
        drawCondition();
        var again = document.getElementById("filter-op");
        if (again) again.focus();
      },
      "filter-add": function () {
        var d = draft(), made = d.col ? T.filterOf(d.col, d.op, typed()) : { error: "Choose a setting or measure." };
        if (made.error) { Object.assign(own().draft, { value: typed(), error: made.error }); drawCondition(); var v = document.getElementById("filter-value"); if (v) v.focus(); return; }
        openPop("filter");
        own().draft = {};
        choose({ filters: own().filters.concat([made.filter]) });
      },
      "filter-remove": function (el) {
        var at = Number(arg(el));
        choose({ filters: own().filters.filter(function (f, i) { return i !== at; }) });
        document.getElementById("pop-filter").focus();
      },
      "filters-clear": function () { choose({ filters: [] }); document.getElementById("pop-filter").focus(); },
      "column-find": function (el) {
        var find = el.value.toLowerCase();
        EK.$$("#combo-pop [data-name]").forEach(function (label) { label.hidden = label.getAttribute("data-name").indexOf(find) < 0; });
        EK.$$("#combo-pop [data-part]").forEach(function (part) { part.hidden = !EK.$$("[data-name]", part).some(function (label) { return !label.hidden; }); });
      },
      column: function (el) {
        var t = own(), key = arg(el), col = columnOf(key), list = col && col.off ? "shown" : "hidden", in_ = col && col.off ? el.checked : !el.checked;
        t[list] = t[list].filter(function (k) { return k !== key; }).concat(in_ ? [key] : []);
        S.drawView();
      },
      "columns-changed": function (el) { own().onlyChanged = el.checked; S.drawView(); },
      "columns-all": function () {
        Object.assign(own(), { hidden: [], shown: choosable(allColumns()).filter(function (c) { return c.off; }).map(function (c) { return c.key; }), onlyChanged: false });
        EK.$$("#combo-pop input.ck").forEach(function (b) { b.checked = b.id !== "column-changed"; });
        S.drawView();
      },
      /** A link to the table with a chip on (`data-arg`), and a reason (`data-arg2`) or the goal at least so much (`data-floor`). */
      combinations: function (el) {
        var floor = el.getAttribute("data-floor"), goal = T.goalOf(rowsDoc());
        Object.assign(own(), clearAll(), { chip: arg(el) || "all", why: el.getAttribute("data-arg2") || null, sort: null, page: 1,
          filters: floor != null && goal ? [{ column: "m:" + goal.name, op: "above", value: Number(floor) }] : [] });
        S.showView("combinations", null, el);
      }
    };
  }
  function notHere(n) { return "No combination " + n + " in this run"; }
  /** A press on the card of a plot: the card goes, and the plot has the focus. */
  function fromCard() {
    var h = S.st.hover;
    if (!h) return;
    h.svg.focus({ preventScroll: true });
    S.hoverEscape();
  }

  Object.assign(S, { newTable: newTable, rowOf: rowOf, reconcileTable: reconcileTable, tableKeys: tableKeys, picks: picks, pick: pick, unpick: unpick, pickedHtml: pickedHtml,
    combinationsHtml: combinationsHtml, drawCombinations: drawCombinations, combinationActs: combinationActs, closePop: closePop, holdCards: holdCards, notHere: notHere, kindShown: kindShown, sayTable: sayTable, barScale: barScale });
})();
