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
              "above" (the value is at least `value`), "below" (at most), "is" or "one_of" (`value` a list). Made by
              `filterOf`, so a filter that exists has a value its column can have.
              On the goal's column the value is the percent in the goal's own words, so "above 3" is
              "at least 3 % lower" on a goal that is better lower; a row without a percent is left out.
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

  /** Every column of the table in the spec's order: Pick, No., State, Why it stopped, the goal, the other measures,
      the settings in the study's order (a code study: one Change column), Round, and last, off until asked for, Proposed
      by AI (only when some row says `by` is "ai"). `today` is the starting point's value (raw). */
  function columns(doc, opts) {
    var start = (doc.start || {}), measures = start.measures || {}, cols = [];
    var goal = goalOf(doc);
    cols.push(fixed("pick", "pick", "Pick", { align: "center", frozen: true, sort: false }));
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
    if (filter.op === "above") return typeof v === "number" && v >= Number(filter.value);
    if (filter.op === "below") return typeof v === "number" && v <= Number(filter.value);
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
    return list.map(function (op) { return { op: op, words: OPS[op] }; });
  }
  var OPS = { above: "at least", below: "at most", is: "equal to", one_of: "one of" };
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
  function filterWords(col, f) {
    if (col.goal) {
      var back = f.value < 0, least = (f.op === "above") !== back;
      return col.label + " " + OPS[least ? "above" : "below"] + " " + EK.value(Math.abs(f.value)) + " % " + (back ? away(col.direction) : col.direction === "higher" ? "higher" : "lower");
    }
    if (f.op === "one_of") return col.label + " one of " + f.value.map(EK.value).join(", ");
    return col.label + " " + (f.op === "is" && !numeric(col) ? "is" : OPS[f.op]) + " " + EK.value(f.value) + (col.unit ? " " + col.unit : "");
  }

  // ------------------------------------------------------------------ rows
  /** The default sort: the goal, best first. */
  function defaultSort(doc) {
    var goal = goalOf(doc);
    return { key: goal ? "m:" + goal.name : "n", dir: goal ? "desc" : "asc" };
  }

  /** The rows of `doc` that the chip, the reason and the filters leave, in the order of `state.sort`. Missing values
      come last whichever way it goes; on the goal, failed and left-out rows come last too; ties go by number. */
  function rows(doc, state) {
    var s = state || {}, cols = columns(doc), byKey = {};
    cols.forEach(function (c) { byKey[c.key] = c; });
    var chip = s.chip && s.chip !== "all" ? s.chip : null;
    var tests = (s.filters || []).filter(function (f) { return byKey[f.column]; });
    var kept = (doc.rows || []).filter(function (r) {
      if (chip && r.state !== chip) return false;
      if (s.why && r.reason !== s.why) return false;
      return tests.every(function (f) { return matches(byKey[f.column], f, r); });
    });
    var sort = s.sort && byKey[s.sort.key] ? s.sort : defaultSort(doc), col = byKey[sort.key] || byKey.n, sign = sort.dir === "asc" ? 1 : -1;
    var lastly = col.goal;
    var keyed = kept.map(function (r) { return { r: r, k: sortValue(col, r), bad: lastly && (r.state === "failed" || r.state === "out") }; });
    keyed.sort(function (a, b) {
      if (a.bad !== b.bad) return a.bad ? 1 : -1;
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
  function reconcile(state, doc) {
    var s = Object.assign({}, state), lost = null;
    if (s.why) {
      var of = (doc.rows || []).filter(function (r) { return r.reason === s.why; })[0];
      if (!of) delete s.why;
      else if (!(doc.rows || []).some(function (r) { return r.reason === s.why && r.state === s.chip; })) s.chip = of.state;
    }
    if (s.sort && !columns(doc).some(function (c) { return c.key === s.sort.key && c.sort; })) delete s.sort;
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
  function nextSort(doc, sort, key) {
    var now = sort || defaultSort(doc), col = columns(doc).filter(function (c) { return c.key === key; })[0] || {};
    if (now.key === key) return { key: key, dir: now.dir === "asc" ? "desc" : "asc" };
    return { key: key, dir: col.goal || (col.group === "measure" && col.direction === "higher") ? "desc" : "asc" };
  }
  /** A column's name inside a sentence: "tour length", "number". */
  function nameOf(col) { return col.key === "n" ? "number" : String(col.label).replace(/^[A-Z](?=[a-z])/, function (c) { return c.toLowerCase(); }); }
  /** A sort in words: "tour length, best first". */
  function sortWords(doc, sort) {
    var now = sort || defaultSort(doc), col = columns(doc).filter(function (c) { return c.key === now.key; })[0], up = now.dir === "asc", words;
    if (!col) return "";
    if (col.goal) words = up ? "best last" : "best first";
    else if (col.key === "state") words = up ? "running first" : "left out first";
    else if (col.code) words = up ? "least added first" : "most added first";
    else if (col.type === "bool") words = up ? "off first" : "on first";
    else if (numeric(col) || col.key === "n" || col.key === "round") words = up ? "smallest first" : "largest first";
    else words = up ? "A to Z" : "Z to A";
    return nameOf(col) + ", " + words;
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
    ops: ops, filterOf: filterOf, filterWords: filterWords, clamp: clamp, page: page, address: address, fromAddress: fromAddress, reconcile: reconcile,
    rowOfNumber: rowOfNumber, nextSort: nextSort, sortWords: sortWords, changes: changes, differ: differ, goalOf: goalOf } });
})();
