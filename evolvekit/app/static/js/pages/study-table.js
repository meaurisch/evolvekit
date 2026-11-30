/* evolvekit app: the Combinations table of the Study page, its logic first (`EK.study.table`, pure: no page, no
   timers). It reads the `combinations` document (docs/app.md, "For developers") and answers: which columns, in
   which order (`columns`, `shownColumns`); which rows, filtered and sorted (`rows`); which page of them (`page`);
   what the address says of it (`address`, `fromAddress`); and which settings two rows do not share (`differ`).

   A column's `key` is its place in the table and is never a bare name, so a setting called like a measure is
   two columns: "m:cost" (a measure), "s:cost" (a setting), and the fixed ones "pick", "n", "state", "why",
   "round", "by" and, in a code study, "change".

   The table's state (`rows`, `address`): `{chip, why, filters, sort, open}`.
     chip     "all", "running", "full", "quick", "failed" or "out": the rows of that `state`.
     why      the `key` of a reason of `runs.reasons`: the rows whose `reason` it is.
     filters  `[{column, op, value}]`, joined by and; `column` is a column's key, `op` is
              "above" (the value is at least `value`), "below" (at most), "is" or "one_of" (`value` a list).
              On the goal's column the value is the percent in the goal's own words, so "above 3" is
              "at least 3 % lower" on a goal that is better lower.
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
        cols.push({ key: "s:" + s.name, group: "setting", name: s.name, label: s.label || s.name, today: s.today == null ? null : s.today, unit: "",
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

  /** A row's raw value in a column (`undefined` where it has none). */
  function cell(col, row) {
    switch (col.group === "fixed" || col.group === "round" || col.group === "by" ? col.key : col.group) {
      case "n": return row.n;
      case "state": return row.state;
      case "why": return row.why || undefined;
      case "round": return row.round;
      case "by": return row.by;
      case "measure": return col.goal && row.change_pct != null ? row.change_pct : (row.measures || {})[col.name];
      case "setting": return col.code ? (row.diff_stat ? (row.diff_stat.added || 0) + (row.diff_stat.removed || 0) : undefined) : (row.settings || {})[col.name];
      default: return undefined;
    }
  }

  /** What a sort or filter compares: `{tier, v}` or null where the row has none. The goal goes by its percent;
      where the percent is missing but the goal has a value, by that value in the goal's own direction, after those with a percent. */
  function sortValue(col, row) {
    if (col.goal) {
      if (present(row.change_pct)) return { tier: 0, v: row.change_pct };
      var value = (row.measures || {})[col.name];
      return present(value) ? { tier: 1, v: col.direction === "higher" ? value : -value } : null;
    }
    if (col.key === "state") return { tier: 0, v: STATE_ORDER[row.state] == null ? 9 : STATE_ORDER[row.state] };
    var v = cell(col, row);
    if (!present(v) || v === "") return null;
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
      var list = Array.isArray(filter.value) ? filter.value : String(filter.value).split(",").map(function (s) { return s.trim(); });
      return list.some(function (w) { return same(v, w); });
    }
    return same(v, filter.value);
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
  /** The keys of the address this table owns, `{state, why, sort, n}`; a key at its default is left out. */
  function address(state) {
    var s = state || {}, out = {};
    if (s.chip && s.chip !== "all" && CHIPS.indexOf(s.chip) >= 0) out.state = s.chip;
    if (s.why) out.why = String(s.why);
    if (s.sort && s.sort.key && s.sort.dir) out.sort = s.sort.key + ":" + (s.sort.dir === "asc" ? "asc" : "desc");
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
    clamp: clamp, page: page, address: address, fromAddress: fromAddress, differ: differ, goalOf: goalOf } });
})();
