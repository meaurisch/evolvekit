/* evolvekit app: the Study page — searching, then the verdict.
   This file is the controller: the page's state (`EK.study.st`), loading and
   polling, the header, the notices, the tabs and their redrawing, the actions,
   the study's runs one click away, and what more than one part of the page asks
   about the run (`EK.study.isLive`, `decisionOf`, `goalOf`, …). The page is the
   header, the notices, the strip, (under it) an earlier run's use, (per kind of case) the group chips, the tabs
   and the tab's body. The parts are in files of their own, and all of them share
   the one object `EK.study`:
   study-strip.js     the status strip, whole on Overview, compact elsewhere
   study-overview.js  Overview
   study-table.js     Combinations, and what is picked
   study-run.js       The run
   study-views.js     Settings · Cases · Code, the plots' hover cards and keys
   study-drawer.js    one combination in full, in a drawer
   study-pair.js      two of them side by side, in a drawer
   Nothing says "use it" before the final check's decision is "use". */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});
  S.st = null;

  function render(main, slug, query, gen) {
    S.st = { slug: slug, gen: gen, run: query.run || "", view: "overview",
      picks: [], table: S.newTable(query), doc: null, h: null, status: null, results: null, tries: null, combos: null, hover: null, lastStrip: "", lastPlot: "", slots: null, phase: null,
      showAllSettings: false, openNotes: {}, openRuns: query.runs === "1", group: query.group || "" };
    S.st.toOpen = S.st.table.open;
    // Everything at once: the study, its harness and the run (status, tries, results, combinations) in one round.
    return Promise.all([EK.get(EK.studyPath(slug)), EK.get(EK.studyPath(slug, "/harness")), load(true).catch(function () { return "no run"; })]).then(function (r) {
      if (!EK.isCurrent(gen)) return;
      S.st.doc = r[0]; S.st.h = r[1];
      if (r[2] === "no run" || !S.st.doc.runs || !S.st.doc.runs.length) { location.replace(((S.st.doc.study.step || 1) >= 4 ? "#/setup/" : "#/start/") + EK.q(slug)); return; }
      S.st.view = viewOf(query.view);
      settleTable(S.st);
      if (tradeoffWanted(S.st, S.st.status)) loadTradeoff();  // the study's goal was not known when the run was asked for
      return Promise.resolve().then(function () {
        if (!EK.isCurrent(gen)) return;
        EK.hoverEscape = escape;
        EK.onStudyChanged = function () { load().then(function () { if (EK.isCurrent(gen)) whenFree(update); }); };
        watchPresses(main);
        draw(main);
        if (S.st.openRuns) runsDrawer();
        S.st.at = location.hash;
        if (query.state || query.why || query.sort || query.n) keepAddress();  // without what the run does not have
        openAsked();
        // A live run's progress every 2.5 s; live or not, the study's runs as often as the runs route
        // says (`poll_s`: 5 s while a run is live, 10 s when none is): a run started elsewhere (a
        // bake-off from the terminal) or a run that ended shows here without a reload.
        S.st.runsAt = performance.now() + runsDelay(null, isLive());
        EK.every(2500, beat);
        window.addEventListener("resize", onResize);
      });
    });
  }
  var resizeTimer = null;
  function onResize() {
    if (!S.st || !EK.isCurrent(S.st.gen)) { window.removeEventListener("resize", onResize); return; }
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { whenFree(function () { S.hoverEscape(); S.st.lastPlot = ""; drawStrip(); drawView(); }); }, 150);
  }
  var POLL_MS = 30000, POLL_MOST = 240000;
  /** One ask at a time of a kind ("poll", "runs"), `{at, signal, over}`; null while the one before is still out. One that has
      not answered for 30 s is given up: what it still asks for is let go, and the next one has twice the time (240 s at most),
      so that a slow server is shown; one that answers within 30 s has 30 s again. `anew` lets the one that is out go at once.
      The times are the page's own, which a clock that is set back does not stop. */
  function askOf(st, kind, anew) {
    var now = performance.now(), all = st.asks || (st.asks = {}), of = all[kind] || (all[kind] = { out: null, limit: POLL_MS });
    if (of.out) {
      if (!anew && now - of.out.at < of.limit) return null;
      of.out.control.abort();
      if (!anew) of.limit = Math.min(of.limit * 2, POLL_MOST);
    }
    var control = new AbortController(), mine = of.out = { at: now, control: control, signal: control.signal };
    mine.over = function () {
      if (of.out !== mine) return;
      of.out = null;
      if (performance.now() - now < POLL_MS) of.limit = POLL_MS;
    };
    return mine;
  }
  /** What is asked for now, if anything: the whole of a run that goes, or whose results are owed; of one that is over the
      combinations alone, when they are owed; what had come of a poll that is given up lands. Whatever a poll does, the runs
      are asked for. */
  function beat() {
    var st = S.st, now = performance.now();
    if (!st.status) return;
    var poll = isLive() || st.owed ? load.bind(null, false) : st.rowsOwed && now >= st.rowsAt ? loadRows : null, mine = poll && askOf(st, "poll");
    if (mine) {
      new Promise(function (answer) { answer(poll({ signal: mine.signal })); })
        .then(function () { mine.over(); if (S.st === st && EK.isCurrent(st.gen)) whenFree(update); }, mine.over)  // the next poll tries again
        .catch(function (err) { console.error(err); });
    }
    if (now + 1250 >= st.runsAt) watchRuns();  // the beat nearest the time the route asked for
  }
  /** The drawer the address asked for (`n=`), once the combinations are there, or that there is no such combination. */
  function openAsked() {
    if (!S.st.combos) return;
    var n = S.st.toOpen, row = n != null ? S.table.rowOfNumber(S.st.combos, n) : null;
    S.st.toOpen = null;
    if (row) S.comboDrawer(row.id);
    if (S.st.lost != null) { EK.toast("error", S.notHere(S.st.lost)); S.st.lost = null; }
  }
  /** Escape: the popover that is open, else a plot's card; whether there was one. */
  function escape() {
    var drawer = document.getElementById("drawer");
    if (!(drawer && drawer.contains(document.activeElement)) && S.closePop()) return true;
    return S.hoverEscape();
  }
  function isLive() { return goes(S.st.status.phase); }
  /** Where on the timeline a silent run last reported: what is drawn of it ends there; null of any other run. */
  function silentAt() { var life = S.st.status.life || {}; return isLive() && life.note === "silent" ? life.last_s : null; }
  /** Whether a run in this phase goes, or waits for its turn. */
  function goes(phase) {
    return phase === "queued" || phase === "starting" || phase === "search" || phase === "check";
  }
  /** `?run=` of the run shown and, on a per-group run, `&group=` of the group picked (its chips), or of `kind`; `of` is the
      page's state that is meant, when another page may be shown by now. */
  function runQ(kind, of) {
    var q = [], st = of || S.st, group = kind || st.group;
    if (st.run) q.push("run=" + EK.q(st.run));
    if (group) q.push("group=" + EK.q(group));
    return q.length ? "?" + q.join("&") : "";
  }
  /** `&group=` for a link that already says `?run=`: the group that is shown, on a per-group run, also when none was picked
      (the run goes on to another meanwhile, and every group has a combination of each number); or `kind`. */
  function groupQ(kind) {
    var group = kind == null ? S.kindShown() || S.st.group : kind;
    return group ? "&group=" + EK.q(group) : "";
  }
  /** A per-group run's own words (the results' `per_group`): the group shown, the run's decision,
      line and advice, and each group's line; null for any other run. */
  function perGroup() { return (!unread() && S.st.results && S.st.results.per_group) || null; }
  /** The run is over and its results have not arrived: those on the page, if any, are of the search, and answer nothing. */
  function unread() { return !!S.st.owed && !isLive(); }
  /** The results of what is shown; empty while they have not arrived, and where there are none. */
  function resultsNow() { return (!unread() && S.st.results) || {}; }
  /** The results' `final`: what the final check found; empty before there is one, and while it is not read. */
  function finalOf() { return resultsNow().final || {}; }
  /** The tabs, in their order: Combinations but on a bake-off, which has no search; a code study has Code (what each
      combination changed) in place of Settings; Trade-off only when the study's goal trades measures (`tradesMeasures`), AI
      only when the study uses AI help (`spent`). */
  function viewKeys() {
    return ["overview"].concat(isBakeoff() ? [] : ["combinations"], [isCode() ? "code" : "settings", "cases", "run"], tradesMeasures() ? ["tradeoff"] : [], S.st.status.spent ? ["ai"] : []);
  }
  /** Whether the study's goal trades measures, so that it has the Trade-off tab: two or three `measures`, or two or more
      goals in order (`levels`), whose run says on the tab whether it was searched as a trade-off. */
  function tradesMeasures() {
    var goal = S.st.doc.study.goal || {}, measures = (goal.measures || []).length;
    return (goal.levels || []).length >= 2 || (measures >= 2 && measures <= 3);
  }
  /** The tab an address asks for (`?view=`): Settings and Code are one place, and any other unknown one (the old `tries`) is Overview. */
  function viewOf(asked) {
    var keys = viewKeys();
    if (asked === "settings" || asked === "code") return isCode() ? "code" : "settings";
    return keys.indexOf(asked) >= 0 ? asked : "overview";
  }
  /** The page's own address with these keys besides the run and the group (`groupQ`'s), the empty ones left out. */
  function linkTo(keys, kind) {
    return "#/study/" + EK.q(S.st.slug) + "?run=" + EK.q(S.st.run) + Object.keys(keys).filter(function (k) { return keys[k] != null && keys[k] !== ""; })
      .map(function (k) { return "&" + k + "=" + EK.q(keys[k]); }).join("") + groupQ(kind);
  }
  /** The address of what is on screen: the run, the tab, the table's own keys (`state`, `why`, `sort`, `n`) and the group that
      was picked; without one it follows the run, but where it names a combination, which is the shown group's. */
  function address() {
    var keys = S.tableKeys();
    return linkTo(Object.assign({ view: S.st.view }, keys), keys.n == null ? S.st.group : S.st.group || null);
  }
  function keepAddress() {
    history.replaceState(null, "", location.pathname + location.search + address());
    S.st.at = location.hash;
  }
  /** The drawer of a combination is open (its number), or closed (null): the address says so, unless the page is being left. */
  function openIs(n) {
    var here = location.hash === S.st.at;
    S.st.table.open = S.st.drawerOf = n;
    S.st.toOpen = null;
    if (here) keepAddress();
  }

  // ------------------------------------------------------------------ the study's runs, while the page is open
  /** The run to move to: the newest, when it is new and the page showed the newest before it. */
  function newerRun(old, fresh, shown) {
    var was = (old[old.length - 1] || {}).id, now = (fresh[fresh.length - 1] || {}).id;
    return now && was && now !== was && shown === was ? now : null;
  }
  /** What the header, the notices and the runs drawer show of the runs: when it changes, they follow. */
  function runsKey(runs) {
    return runs.map(function (r) { return r.id + "\u0001" + r.kind + "\u0001" + r.line + "\u0001" + ((r.branch || {}).line || ""); }).join("\u0002");
  }
  /** Ask for the study's runs as they are now; follow a new run, or bring the header, the notices and
      an open runs drawer up to date (a run that ended, a run that started while another was shown). One request at a time
      (`askOf`); `anew`: the one that is out may be of before, and goes. */
  function watchRuns(anew) {
    var st = S.st, gen = st.gen, mine = askOf(st, "runs", anew === true);
    if (!mine) return Promise.resolve();
    var asked = mine.at;
    st.runsAt = asked + runsDelay(null, !!st.status && isLive());  // asked: not again before the next beat
    return new Promise(function (answer) { answer(EK.get(EK.studyPath(st.slug, "/runs"), { signal: mine.signal })); }).then(function (d) {
      mine.over();
      if (S.st !== st || !EK.isCurrent(gen)) return;
      S.st.runsAt = asked + runsDelay(d, !!S.st.status && isLive());
      var old = S.st.doc.runs || [], fresh = d.runs || [];
      var to = newerRun(old, fresh, S.st.run);
      var said = JSON.stringify((S.st.doc.state || {}).earlier || null), says = JSON.stringify(d.earlier || null);
      // The campaign as it is now (its line, when its runs ran): a campaign that finishes while the
      // page is open says so without a reload (fix round 1).
      var campWas = JSON.stringify(S.st.doc.campaign || null), campIs = "campaign" in d ? JSON.stringify(d.campaign || null) : campWas;
      S.st.doc.runs = fresh;
      if ("earlier" in d) S.st.doc.state = Object.assign({}, S.st.doc.state, { earlier: d.earlier || null });
      if ("campaign" in d) {
        S.st.doc.campaign = d.campaign || null;
        S.st.doc.state = Object.assign({}, S.st.doc.state, { campaign: d.campaign || null });
      }
      if (!to && runsKey(old) === runsKey(fresh) && said === says && campIs === campWas) return;
      whenFree(function () {
        if (to) { follow(to); return; }
        if (campIs !== campWas) drawStrip();
        drawHead();
        drawNotices();
        drawEarlier();
        if (EK.drawerKind() === "runs") EK.refreshDrawer({ body: runsBody() });
      });
    }).catch(function () { mine.over(); /* the next poll tries again */ });
  }
  /** How long until the runs route is asked again, in ms: its own `poll_s` (5 while a run of the study
      is live, 10 when none is); before its first answer, the page's guess from the run it shows. */
  function runsDelay(d, live) {
    var s = d && Number(d.poll_s);
    return (s > 0 ? s : live ? 5 : 10) * 1000;
  }
  /** Show a run that started while the page was open, in place of the one that was the newest. */
  function follow(run) {
    EK._moveFocus = false;
    EK.toast("done", "A new run of this study started: showing it");
    location.replace(location.pathname + location.search + EK.studyHref(S.st.slug, run));
  }

  // ------------------------------------------------------------------ loading
  /** The run's status, tries, results and combinations, all of one kind of case: asked for together where the kind is known
      (none, or the one that was picked); else (none was picked, or one that the server does not know) the status says which is
      shown, and the others are asked for of that one: the run may go on to the next in between. The results at first (and for
      another group) with the others, then after the status that wants them (`wantsResults`); the combinations again after the
      status that says the run ended (those asked for beside it may be from before), and all four are put on the page at once. Results
      that could not be read are owed (`st.owed`): the ones on the page stay, unless they are another group's, and
      the next load asks again; combinations the same (`st.rowsOwed`). A 409 is an answer: there are none (no kind of case has begun), until the status wants
      them anew. An answer that comes after a later one's is dropped; of a load that is given up (`o.signal`) what had come
      lands, when the status is among it: the rest is owed, and the tries stay. */
  function load(first, o) {
    var st = S.st, path = EK.studyPath(st.slug), group = st.group, before = st.status, asked = st.asked = (st.asked || 0) + 1, kind = group;
    function results() { var q = runQ(kind, st); return EK.get(path + "/results" + q, o).then(function (d) { return { doc: d }; }, function (err) { return err && err.status === 409 ? { doc: null } : { owed: true }; }); }
    function rows() { return readRows(path, runQ(kind, st), before, o); }
    function others() {
      return [EK.get(path + "/tries" + runQ(kind, st), o).catch(function () { return o && o.signal && o.signal.aborted ? undefined : null; }), first ? results() : null, rows()];
    }
    var known = group ? groupOf(before) === group || st.groupLanded !== group : !groupOf(before);
    var status = EK.get(path + "/status" + runQ(), o), together = known ? others() : null;
    return status.then(function (s) {
      var shown = groupOf(s), same = together && (!shown || shown === group);
      kind = shown || group;
      return Promise.all([s].concat(same ? together : others()));
    }).then(function (r) {
      var ended = before && goes(before.phase) && !goes(r[0].phase);
      return Promise.all([r[0], r[1], first || !(st.owed || wantsResults(before, r[0])) ? r[2] : results(), ended ? rows() : r[3],
        S.tradeoffOwed ? S.tradeoffOwed(st, r[0], o) : null]);
    }).then(function (r) {
      if (asked < st.landed) return;
      st.landed = asked;
      if (r[4]) S.landTradeoff(st, r[4]);
      st.groupLanded = group;  // the kind that was asked for: what came may be another's, where the server knows none of that name
      if (r[2]) {
        st.owed = !!r[2].owed;
        st.results = !r[2].owed ? r[2].doc : groupOf(st.status) === groupOf(r[0]) ? st.results : null;
      }
      var same = groupOf(st.status) === groupOf(r[0]);
      // Another kind of case than the one that was shown: what was picked of that one is let go.
      if (st.status && !same) {
        st.picks = [];
        st.paramOrder = null;
        st.moved = true;
        if (st.table) st.table.page = 1;
      }
      st.status = r[0];
      if (st.waiting && st.waiting !== (r[0].life || {}).note) st.waiting = null;
      if (!st.run) st.run = r[0].run;
      if (r[1] !== undefined || !same) st.tries = r[1] || null;
      if (st.tries && st.tries.cases) EK.caseNames(st.tries.cases);
      st.rowsTries = 0;
      landRows(st, r[3], same);
    });
  }
  function groupOf(s) { return ((s || {}).group || {}).name || ""; }
  /** What the trade-off on the page was read at: the run, the goal it is drawn under, and of the status the phase, the
      end and the final check (a pick's check among them), which move when its file or its picks do. */
  function tradeoffKey(st, status) {
    return JSON.stringify([status.run || st.run, st.tradeoffGoal || "", status.phase, (status.time || {}).ended || null, status.final || null]);
  }
  /** Whether the trade-off is asked for with the status that came: the tab is there (the study is known), and the
      run, its phase, its end or its final check moved since it was read; not on every poll. */
  function tradeoffWanted(st, status) {
    return !!(st.doc && status) && tradesMeasures() && tradeoffKey(st, status) !== st.tradeoffKey;
  }
  /** What `load` asks for of the trade-off with the status that came: its read (`readTradeoff`) when it is wanted, else null. */
  function tradeoffOwed(st, status, o) { return tradeoffWanted(st, status) ? readTradeoff(st, status, o) : null; }
  /** The trade-off document of the run (`?goal=` the one chosen on the tab): `{doc, key, goal}`; a 404 or a 409 is an
      answer, `{error, status}`, its sentence what the tab says; another failure is `{failed}`, and asked for again. */
  function readTradeoff(st, status, o) {
    var goal = st.tradeoffGoal || "", key = tradeoffKey(st, status);
    var q = "?run=" + EK.q(status.run || st.run) + (goal ? "&goal=" + EK.q(goal) : "");
    return EK.get(EK.studyPath(st.slug, "/tradeoff" + q), o).then(function (d) { return { doc: d, key: key, goal: goal }; }, function (err) {
      if (err && (err.status === 404 || err.status === 409)) return { doc: { error: err.message, status: err.status }, key: key, goal: goal };
      return { failed: { error: "The trade-off of this run could not be read just now.", status: (err && err.status) || 0 }, goal: goal };
    });
  }
  /** Put what was read on the page, unless another goal was chosen since; what failed shows only where nothing was read. */
  function landTradeoff(st, found) {
    if (found.goal !== (st.tradeoffGoal || "")) return;
    if (found.failed) { if (!st.tradeoff) st.tradeoff = found.failed; return; }
    st.tradeoff = found.doc;
    st.tradeoffKey = found.key;
    if (!found.doc.error) st.tradeoffOthers = found.doc.others || [];  // the tab offers them also where a re-rank cannot be read
  }
  /** Read the trade-off now (the page's first, or another goal), and draw the tab with it. */
  function loadTradeoff() {
    var st = S.st;
    if (!st.status) return Promise.resolve();
    st.tradeoffKey = null;
    return readTradeoff(st, st.status).then(function (found) {
      if (S.st !== st || !EK.isCurrent(st.gen)) return;
      landTradeoff(st, found);
      st.lastPlot = "";
      whenFree(drawView);
    });
  }
  /** The combinations' document: `{doc}` (none on a bake-off, and where the answer is a 409), or `{owed}`. */
  function readRows(path, q, status, o) {
    if (status && (status.bakeoff_refs || []).length) return Promise.resolve({ doc: null });
    return EK.get(path + "/combinations" + q, o).then(function (d) { return { doc: d }; }, function (err) { return err && err.status === 409 ? { doc: null } : { owed: true }; });
  }
  /** Put what came of it on the page: one that is owed leaves the one there (of the `same` group), and is asked for again
      ever later. What the address asked for is held against the first that came, and against another group's; where there
      are none, the drawer it asked for is let go. */
  var RETRY_MS = [2500, 5000, 10000, 30000];
  function landRows(st, found, same) {
    st.rowsOwed = !!found.owed;
    st.combos = !found.owed ? found.doc : same ? st.combos : null;
    st.rowsTries = found.owed ? (st.rowsTries || 0) + 1 : 0;
    st.rowsAt = performance.now() + RETRY_MS[Math.max(0, Math.min(st.rowsTries, RETRY_MS.length) - 1)];
    if (!st.combos && !st.rowsOwed && st.drawerOf == null) {
      st.toOpen = null;
      if (st.table) st.table.open = null;
    }
    settleTable(st);
  }
  /** Hold what the address asked for against the document (the study, which says what its columns are, is there too). */
  function settleTable(st) {
    if (!st.doc || !st.combos || st.tableOf === groupOf(st.status)) return;
    st.tableOf = groupOf(st.status);
    S.reconcileTable();
  }
  /** The combinations alone, of a run that is over; what another load asked for meanwhile is newer. */
  function loadRows(o) {
    var st = S.st, group = st.group, asked = st.asked = (st.asked || 0) + 1;
    return readRows(EK.studyPath(st.slug), runQ(groupOf(st.status)), st.status, o).then(function (found) {
      if (S.st === st && EK.isCurrent(st.gen) && st.group === group && st.asked === asked) landRows(st, found, true);
    });
  }
  /** Whether the results are fetched again, from the status before and the new one: always while the final check
      runs and once the run has ended; while it searches when the phase, the round, the group shown or the group that is searched changed. */
  function wantsResults(before, after) {
    if (!before || ["done", "stopped", "failed", "check"].indexOf(after.phase) >= 0) return true;
    function where(s) { var r = s.rounds || {}, g = s.group || {}; return JSON.stringify([s.phase, r.done, r.current, g.name, g.current]); }
    return where(before) !== where(after);
  }

  // ------------------------------------------------------------------ what more than one part of the page asks
  function decisionOf() {
    var f = finalOf();
    if (S.st.status.phase !== "done" || unread() || !S.st.results) return null;
    if (f.state === "skipped") return "skipped";
    if (f.state === "stopped") return "stopped";
    if (f.state === "missing") return "missing";
    return f.decision || (f.state === "confirmed" ? "use" : f.state === "worse" ? "worse" : f.state === "single" ? "single" : "keep");
  }
  function whatOf() {
    if (isCode()) return "code";
    return Object.keys((S.st.doc.study.vary || {}).data || {}).length && !Object.keys((S.st.doc.study.vary || {}).settings || {}).length ? "data" : "settings";
  }
  /** A code study (vary.code): its runs can compare branches; a bake-off run has its branches side by side. */
  function isCode() { return !!(S.st.doc.study.vary || {}).code; }
  function isBakeoff() { return !!(S.st.status && S.st.status.bakeoff_refs && S.st.status.bakeoff_refs.length); }
  function heldCount() {
    var g = S.st.status && S.st.status.group;  // a per-group run: the group shown holds back its own cases
    if (g && g.cases) return g.cases.test;
    return ((S.st.doc.study.cases || {}).test || []).length;
  }
  function settingsText() {
    return fetch(EK.studyPath(S.st.slug, "/download/settings_json?run=" + EK.q(S.st.run) + groupQ()), { headers: { "X-Evolvekit-Token": EK._token } })
      .then(function (r) { if (!r.ok) throw new Error("The settings file could not be read"); return r.text(); });
  }
  function goalOf() { return (S.st.results && S.st.results.goal) || (S.st.status && S.st.status.goal) || null; }
  /** The goals in order of importance, `{label, higher}`: as the run compares them (`best.levels`), before its first round as
      the study has them (a run that goes on has rounds done: the study may be another by now); none where there is one goal, or the run does not say (its study may have been changed since). */
  function goalsOf() {
    var fresh = ["queued", "starting"].indexOf(S.st.status.phase) >= 0 && !(S.st.status.rounds || {}).done;
    var own = fresh ? (S.st.doc.study.goal || {}).levels : null;
    var levels = (S.st.status.best || {}).levels || own || [], kpis = (S.st.results || {}).kpis || [];
    return levels.length < 2 ? [] : levels.map(function (l) {
      var k = kpis.filter(function (x) { return x.name === l.kpi; })[0] || {}, h = ((S.st.h || {}).kpis || {})[l.kpi] || {};
      return { label: k.says || h.label || l.kpi, higher: /^(higher|maximi[sz]e)$/.test(l.direction) };
    });
  }
  /** "goal: lower tour length"; with two or more "goals: lower tour length, then lower longest leg". A measure's name inside
      the sentence: "Longest leg" is "longest leg", "CO2 share" stays (the first is the server's, `goal.says`; of a trade-off
      `goal.first`, as `says` has every measure's words). A trade-off has no one direction: "goal: a trade-off of
      deliveries per hour and cost". */
  function goalLine() {
    var goal = goalOf(), goals = goalsOf();
    function words(higher, says) { return (higher ? "higher " : "lower ") + says; }
    if (!goal || !(goal.says || goal.label)) return "";
    if (!goals.length) return "goal: " + (goal.tradeoff ? "a trade-off of " + (goal.says || goal.label) : words(goal.direction === "higher", goal.says || goal.label));
    return "goals: " + goals.map(function (g, i) {
      return words(g.higher, i ? g.label.replace(/^[A-Z][^A-Z\s]*(?=\s|$)/, function (w) { return w.toLowerCase(); }) : (goal.tradeoff && goal.first) || goal.says || goal.label);
    }).join(", then ");
  }
  function hasExport(name) { return ((S.st.results && S.st.results.downloads) || []).some(function (d) { return d.name === name; }); }
  /** Where the run's report opens in the browser. */
  function reportHref() { return EK.withToken(EK.studyPath(S.st.slug, "/download/report?run=" + EK.q(S.st.run) + groupQ() + "&view=1")); }

  // ------------------------------------------------------------------ Pepper and the page title
  function companion() {
    document.title = (isLive() ? "Running: " : S.st.status.phase === "done" ? "Done: " : "") + S.st.doc.study.name + " · evolvekit";
    if (unread()) return;  // nothing to announce before the answer is read
    var cs = S.cardState(), phase = EK.pepperPhase(cs), x = S.strip();
    var finished = cs.kind === "finished";
    var announce = null;
    var seenKey = "evolvekit.hatched." + S.st.slug + "/" + S.st.run, seen = true;
    try { seen = !!localStorage.getItem(seenKey); if (finished && !seen) localStorage.setItem(seenKey, "1"); } catch (e) { seen = true; }
    if (((S.st.phase && S.st.phase !== phase) || !seen) && finished) announce = phase === "butterfly" ? "I’m out! " + x.head.replace(/\.$/, "") + ", checked on " + EK.plural(finalOf().n || heldCount(), "case") + "." : "I’m out. " + x.head.replace(/\.$/, "") + ".";
    if (S.st.phase && S.st.phase !== phase && !finished && phase === "cocoon") announce = "Halfway. I’m in my cocoon now.";
    EK.companion.show({ phase: phase, slug: S.st.slug, say: [x.head.replace(/\.$/, ""), x.tag, x.sub].filter(Boolean).join(". "), announce: announce, finished: finished });
    if (S.st.phase && S.st.phase !== phase && finished) notify(x.head);
    S.st.phase = phase;
  }
  function notify(text) {
    try {
      if ("Notification" in window && Notification.permission === "granted") new Notification(S.st.doc.study.name, { body: text });
    } catch (e) { /* no notifications here */ }
  }

  // ------------------------------------------------------------------ the page
  function header() {
    var t = S.st.tries, tuned = ((t && t.parameters) || []).length, cases = ((S.st.doc.study.cases || {}).training || []).length;
    var runs = S.st.doc.runs || [];
    var goal = goalLine();
    // A code study changes code: its header counts no settings (its fixed ones are not tuned).
    var sub = (tuned && !isCode() ? EK.plural(tuned, "setting") + " · " : "") + EK.plural(cases, "study case") + " · " + heldCount() + " held back"
      + (goal ? " · " + goal : "");
    // The shown run's branch, when `study pr` made one for it ("Branch … pushed to origin").
    var branch = ((shownRun() || {}).branch || {}).line;
    return html`${EK.titleBlock(dates(), S.st.doc.study.name, sub,
      html`<div class="actions">${EK.link("Past runs (" + runs.length + ")", { act: "runs" })}${EK.link("Set up", { href: "#/setup/" + EK.q(S.st.slug) })}</div>`)}${branch ? html`<p class="type-small head-note">${EK.figures(branch)}</p>` : ""}`;
  }
  /** When the run on screen started and ended, in the status document's words; its start as the runs list has it
      when they are not there, and of a run per kind of case, whose document has the times of the group shown. */
  function dates() {
    if (S.st.status.group) return "Study" + (runStartedAt() ? " · started " + EK.when(runStartedAt()) : "");
    var t = S.st.status.time || {}, started = t.started || EK.when(runStartedAt());
    var when = t.started && t.ended ? t.started + " to " + t.ended : t.started && isLive() ? "started " + t.started : started;
    return "Study" + (when ? " · " + when : "");
  }
  /** The run that is shown, as the runs list has it; the latest where the list does not have it. */
  function shownRun() {
    var runs = S.st.doc.runs || [];
    return runs.filter(function (r) { return r.id === S.st.run; })[0] || runs[runs.length - 1];
  }
  /** Under the strip, muted, so that this run's own answer is read first: on the latest run's page, when it does not say
      use and an earlier run did, "An earlier run (<id>) says use: <its verdict line>" (`earlier`, the server's). */
  function earlierHtml() {
    var earlier = (S.st.doc.state || {}).earlier, shown = shownRun();
    if (!earlier || !earlier.says || !shown || shown !== (S.st.doc.runs || []).slice(-1)[0]) return "";
    return html`<p class="type-small ink-3 earlier-note">${EK.figures(earlier.says)}</p>`;
  }
  function runStartedAt() { var r = (S.st.doc.runs || []).filter(function (x) { return x.id === S.st.run; })[0]; return r ? r.started_at : ""; }
  function notices() {
    var s = S.st.status, out = [];
    // A rehearsal clock: which times follow it, as on Home (the header's "today 19:41" is the real
    // time; persona p4 round 2, I5).
    if (S.st.doc.clock && S.st.doc.clock.line) out.push(EK.notice("warning", EK.rehearsalWords(S.st.doc.clock)));
    // A study with a schedule: its campaign's line under the header (the next window, a pause, a missed window).
    var camp = (S.st.doc.state || {}).campaign;
    // A paused campaign is resumed from here: Start arms it again (D4: a person's stop pauses it).
    // When its runs ran, on the window clock (persona p4, H3): "Campaign finished · Ran in its windows: …".
    if (camp && camp.line) out.push(EK.notice(camp.tone === "warn" ? "warning" : "info", camp.line + (camp.history_line ? " · " + camp.history_line : ""),
      camp.state === "paused" ? { text: "Resume the campaign", act: "resume-campaign" } : null));
    if (s.phase === "search" && /again/.test(s.sentence || "")) out.push(EK.notice("info", "Continued where it stopped, after a restart."));
    if (s.busy_line && isLive()) out.push(EK.notice("warning", "Your computer is busy. Tries may run slower.", { text: "Is it still fair?", act: "busy" }));
    // Before and while the run: what to hear besides the plan (too few held-back cases for a firm answer).
    if (isLive()) (s.notes || []).forEach(function (note) { out.push(EK.notice("info", note)); });
    var latest = (S.st.doc.runs || []).slice(-1)[0];
    if (latest && latest.id !== S.st.run) out.push(EK.notice("info", "An older run of this study.", { text: "See the latest", act: "latest" }));
    return EK.join(out);
  }
  /** The tabs' counts: from the tries the plots draw the cases, the settings tuned and the combinations with a change to
      the code, and the table's own count (`counts.all`); null before there is either. */
  function tabCounts(t, d) {
    var rows = d && d.counts ? { combinations: d.counts.all } : null;
    if (!t || !t.available) return rows;
    var tried = (t.combinations || []).filter(function (c) { return !c.base; });
    return Object.assign({ cases: (t.cases || []).length, settings: (t.parameters || []).length,
      code: tried.filter(function (c) { return c.diff_stat; }).length }, rows);
  }
  function tabsHtml() { return EK.viewTabs(S.st.view, EK.isPhone() ? null : tabCounts(S.st.tries, S.st.combos), viewKeys()); }
  /** Bring the tabs up to the run: their counts, and the tabs themselves only when there is another one (AI help that
      begins to cost); the one that is on is in sight where they scroll. */
  function syncTabs() {
    var keys = viewKeys().join(" "), slot = document.getElementById("tabs-slot");
    if (slot && keys !== S.st.tabs) { redraw(slot, String(tabsHtml())); S.st.tabs = keys; S.st.tabSeen = null; }
    var on = EK.$(".tab.is-on", slot || document), bar = on && on.parentNode;
    if (on && S.st.tabSeen !== S.st.view) {
      S.st.tabSeen = S.st.view;
      if (on.offsetLeft < bar.scrollLeft || on.offsetLeft + on.offsetWidth > bar.scrollLeft + bar.clientWidth) bar.scrollLeft = on.offsetLeft - 16;
    }
    var counts = EK.isPhone() ? null : tabCounts(S.st.tries, S.st.combos);
    if (!counts) return;
    EK.$$(".view-head .tab[data-arg]").forEach(function (tab) {
      var n = counts[tab.getAttribute("data-arg")];
      if (n == null) return;
      var el = tab.querySelector(".tab-count");
      if (!el) { el = document.createElement("span"); el.className = "tab-count"; tab.appendChild(el); }
      if (el.textContent !== String(n)) el.textContent = String(n);
    });
  }
  /** A per-group run: one chip per group, to show that group's tries, cases and settings (`?group=`). */
  function groupChips() {
    var g = S.st.status && S.st.status.group;
    if (!g || !(g.order || []).length) return "";
    var shown = S.st.group || g.name;
    return html`<div class="actions group-chips" role="group" aria-label="Kind of case">${g.order.map(function (name) {
      var on = name === shown;
      return EK.button(name + (name === g.current && isLive() ? " · running" : ""), { kind: on ? "primary" : "secondary", size: "s", act: "group", arg: name,
        label: "Show the kind of case " + name + (on ? " (shown)" : "") });
    })}</div>`;
  }
  /** Draw the page, once: what a poll brings is drawn by parts (`update`). The strip's spoken line, and the table's, are
      beside them: a live region is spoken when its words change, not when it is new. */
  function draw(main) {
    if (!S.st.mounted) {
      EK.mount(main, html`<p class="sr-only" id="strip-said" role="status">${S.said()}</p><p class="sr-only" id="table-said" role="status"></p><div id="study-page"></div>`, Object.assign(acts(main), S.combinationActs(), S.tradeoffActs()));
      S.st.mounted = true;
    }
    EK.mount(document.getElementById("study-page"), html`<div class="page"><div class="page-inner"><div id="study-head">${header()}</div><div id="study-notices">${notices()}</div>
      <div id="strip-slot">${EK.raw(stripNow())}</div><div id="earlier-slot">${earlierHtml()}</div>
      <div class="sub-section"><div id="group-slot">${groupChips()}</div><div class="view-head"><div id="tabs-slot">${tabsHtml()}</div></div><div id="picked-slot"></div>
        <div class="view-panel" id="view-panel" role="tabpanel" aria-labelledby="tab-${S.st.view}"></div></div></div></div>`);
    S.st.lastHead = String(header());
    S.st.lastNotices = String(notices());
    S.st.lastStrip = stripNow();
    S.st.lastEarlier = String(earlierHtml());
    S.st.lastGroups = String(groupChips());
    drawSaid();
    S.st.tabs = viewKeys().join(" ");
    S.st.tabSeen = null;
    S.st.lastPlot = "";
    S.st.slots = null;
    S.st.over = !isLive();
    drawView();
    companion();
  }
  /** Bring the page to what came, part by part, also when the run ends and its verdict lands: what did not change stays,
      with what is typed, open, picked, focused and scrolled in it. */
  function update() {
    if (!document.getElementById("strip-slot")) return;
    var ended = !isLive() && !(unread() && S.st.over);  // its end, a change of the study, the results it was waiting for
    S.st.over = !isLive();
    var moved = S.st.moved;
    S.st.moved = false;
    if (moved) S.hoverEscape();  // a card of the kind of case that was shown
    function drawAll() {
      drawHead();
      drawNotices();
      drawStrip();
      drawEarlier();
      drawGroups();
      drawView();
    }
    if (moved) drawAll(); else S.holdCards(drawAll);
    S.refreshDrawer();
    companion();
    openAsked();
    if (ended) watchRuns(true);
  }

  // ------------------------------------------------------------------ a press is never redrawn away
  // A control that is replaced between its press and its release gets no click. So while a pointer is down on the page or its
  // drawer, or Enter or Space on one of their controls, what would be drawn by itself waits, 2 s at most; what a press asks for does not.
  // What is down is by its own name: another finger, or another key, that is lifted ends nothing of it.
  var HOLD_MS = 2000, held = null, waiting = [], down = {};
  function press(by) { down[by] = true; clearTimeout(held); held = setTimeout(free, HOLD_MS); }
  /** The last of the pointers and keys that are down is up: its click comes first, then what has waited. */
  function release(by) {
    if (held == null || !down[by]) return;
    delete down[by];
    if (Object.keys(down).length) return;
    clearTimeout(held);
    held = setTimeout(free, 0);
  }
  function free() {
    var draws = waiting;
    held = null;
    waiting = [];
    down = {};
    draws.forEach(function (w) {
      try { if (S.st === w.st && EK.isCurrent(w.st.gen)) w.draw(); } catch (err) { console.error(err); }  // the others are drawn all the same
    });
  }
  /** Draw now, or, while a press is held, right after it. */
  function whenFree(draw) {
    if (held == null) draw();
    else waiting.push({ st: S.st, draw: draw });
  }
  function watchPresses(main) {
    if (main._presses) return;
    main._presses = true;
    function pressing(ev) { return ev.key === "Enter" || ev.key === " "; }
    function pointer(ev) { return "pointer " + ev.pointerId; }
    function key(ev) { return "key " + ev.key; }
    function lifted(ev) { release(pointer(ev)); }
    [main, document.getElementById("drawer")].forEach(function (el) {
      if (!el) return;
      el.addEventListener("pointerdown", function (ev) { press(pointer(ev)); }, true);
      el.addEventListener("keydown", function (ev) { if (pressing(ev) && !ev.repeat) press(key(ev)); }, true);
    });
    // A press elsewhere lets a pinned card go.
    main.addEventListener("click", function (ev) {
      if (S.st && S.st.hover && S.st.hover.pinned && !ev.target.closest("#hover-card, svg[data-plot]")) S.hoverEscape();
    }, true);
    document.addEventListener("pointerup", lifted, true);
    document.addEventListener("pointercancel", lifted, true);
    document.addEventListener("keyup", function (ev) { if (pressing(ev)) release(key(ev)); }, true);
  }

  // ------------------------------------------------------------------ redrawing: what changed, and nothing else
  /** What has the focus in `el` (a plot, a button, a link, a tick box, the title): the answer gives it back to the same one
      of the same part, drawn again, and says whether it was there. */
  function placeOf(el) {
    var had = document.activeElement;
    if (!had || !el.contains || !el.contains(had)) return function () { return false; };
    function key(x) {
      var part = x.closest("[data-slot], #strip-slot, #study-head, #study-notices, #tabs-slot, #group-slot, #picked-slot");
      return [part ? part.getAttribute("data-slot") || part.getAttribute("id") : ""].concat(["id", "data-plot", "data-setting", "data-act", "data-arg", "href"]
        .map(function (k) { return x.getAttribute(k) || ""; })).join("\u0001");
    }
    var was = key(had);
    return function () {
      var again = EK.$$("a, button, input, select, summary, [tabindex]", el).filter(function (x) { return key(x) === was; })[0];
      if (again) again.focus({ preventScroll: true });
      return !!again;
    };
  }
  function redraw(el, markup) {
    var place = placeOf(el);
    el.innerHTML = markup;
    place();
  }
  /** The strip of the tab on screen: whole on Overview, compact on every other. */
  function stripNow() { return String(S.st.view === "overview" ? S.statusStrip() : S.compactStrip()); }
  /** The strip's spoken line, which stays on the page while the strip is redrawn: its words change when the state or the
      headline does, and never with the figures. */
  function drawSaid() {
    var el = document.getElementById("strip-said"), said = S.said();
    if (el && el.textContent !== said) el.textContent = said;
  }
  function drawStrip() {
    if (S.st.status) drawSaid();
    var slot = document.getElementById("strip-slot"), strip = slot && S.st.status ? stripNow() : S.st.lastStrip;
    if (strip === S.st.lastStrip) return;
    redraw(slot, strip);
    S.st.lastStrip = strip;
  }
  function drawHead() {
    var el = document.getElementById("study-head"), head = el && String(header());
    if (!el || head === S.st.lastHead) return;
    redraw(el, head);
    S.st.lastHead = head;
  }
  function drawNotices() {
    var el = document.getElementById("study-notices"), said = el && String(notices());
    if (!el || said === S.st.lastNotices) return;
    redraw(el, said);
    S.st.lastNotices = said;
  }
  function drawEarlier() {
    var el = document.getElementById("earlier-slot"), said = el && String(earlierHtml());
    if (!el || said === S.st.lastEarlier) return;
    redraw(el, said);
    S.st.lastEarlier = said;
  }
  function drawGroups() {
    var el = document.getElementById("group-slot"), said = el && String(groupChips());
    if (!el || said === S.st.lastGroups) return;
    redraw(el, said);
    S.st.lastGroups = said;
  }
  /** The picked bar over a tab; Combinations has its own, over its table. */
  function drawPicked() {
    var el = document.getElementById("picked-slot"), said = el && S.st.view !== "combinations" ? String(S.pickedHtml()) : "";
    if (!el || said === (S.st.lastPicked || "")) return;
    redraw(el, said);
    S.st.lastPicked = said;
  }
  /** A part of a tab that is redrawn by itself; nothing for a part that says nothing. */
  function slot(name, content) { return String(content || "") ? html`<div data-slot="${name}">${content}</div>` : ""; }
  /** The names of the slots whose markup changed since `was` (`{key, made}`); null when the tab or its parts are others
      (`key`) or nothing was drawn before: the whole tab. */
  function changedSlots(was, key, made) {
    if (!was || was.key !== key) return null;
    return Object.keys(made).filter(function (name) { return made[name] !== was.made[name]; });
  }
  /** Put a tab's markup on the page: whole when the tab or its parts are others, else only the slots that changed. The slot
      of a plot whose card is open waits until the card goes (`drawWaiting`): the card names a place in it. */
  function drawSlots(panel, markup) {
    var next = document.createElement("div"), made = {};
    next.innerHTML = markup;
    var names = EK.$$("[data-slot]", next).map(function (el) { made[el.getAttribute("data-slot")] = el.innerHTML; return el.getAttribute("data-slot"); });
    var key = S.st.view + ":" + names.join(" ");
    var changed = changedSlots(S.st.slots, key, made), held = changed && S.st.hover && S.st.hover.svg.closest("[data-slot]"), waits = held && held.getAttribute("data-slot");
    S.st.waits = !!waits && changed.indexOf(waits) >= 0;
    if (S.st.waits) {
      changed = changed.filter(function (name) { return name !== waits; });
      made[waits] = S.st.slots.made[waits];
      S.st.lastPlot = "";
    }
    S.st.slots = { key: key, made: made };
    var parts = !changed ? [panel] : EK.$$("[data-slot]", panel).filter(function (el) { return changed.indexOf(el.getAttribute("data-slot")) >= 0; });
    if (parts.length && !waits) S.hoverEscape();
    parts.forEach(function (el) {
      redraw(el, el === panel ? markup : made[el.getAttribute("data-slot")]);
      S.drawPlots(el);
    });
  }
  /** A card went: what waited for it is drawn. */
  function drawWaiting() {
    var st = S.st;
    if (!st.waits) return;
    st.waits = false;
    setTimeout(function () { if (S.st === st && EK.isCurrent(st.gen)) whenFree(drawView); }, 0);
  }
  function drawView() {
    var panel = document.getElementById("view-panel");
    if (!panel) return;
    syncTabs();
    drawPicked();
    if (S.st.view === "combinations") { S.st.lastPlot = ""; S.drawCombinations(panel); return; }
    var markup = String(S.viewHtml(S.st.view));
    if (markup === S.st.lastPlot) return;
    S.st.lastPlot = markup;
    drawSlots(panel, markup);
  }
  /** Show a tab: `place` is the id of a place of it to go to, `el` what was pressed (when it is gone with what it stood in,
      the tab has the focus). */
  function showView(name, place, el) {
    S.st.view = name;
    EK.$$(".tab").forEach(function (t) { var on = t.getAttribute("data-arg") === S.st.view; t.classList.toggle("is-on", on); t.setAttribute("aria-selected", on ? "true" : "false"); t.tabIndex = on ? 0 : -1; });
    document.getElementById("view-panel").setAttribute("aria-labelledby", "tab-" + S.st.view);
    S.st.lastPlot = "";
    drawStrip();
    drawView();
    keepAddress();
    var to = (place && document.getElementById(place)) || (el && el.isConnected ? null : document.getElementById("tab-" + S.st.view));
    if (to) { to.focus({ preventScroll: to.id === place }); if (to.id === place) to.scrollIntoView({ block: "start" }); }
  }

  // ------------------------------------------------------------------ actions
  /** Another kind of case: its tries, cases, settings and own verdict; the run's line stays. One that cannot be read leaves
      the one that is shown, and says so. Its load is given up as a poll is, and takes the place of the one that is out. */
  function showKind(name) {
    var st = S.st, mine = askOf(st, "poll", true), press = st.kindPress = (st.kindPress || 0) + 1;
    st.group = name;
    if (st.drawer) EK.closeDrawer();
    st.lastPlot = "";
    keepAddress();
    load(true, { signal: mine.signal }).then(function () { mine.over(); if (S.st === st && EK.isCurrent(st.gen)) whenFree(update); }, function () {
      mine.over();
      if (S.st !== st || !EK.isCurrent(st.gen) || st.kindPress !== press || st.groupLanded === name) return;  // one was pressed since, the same or another, or a poll read it
      st.group = st.groupLanded || "";
      askOf(st, "poll", true).over();  // a poll that began as this was given up asks for the kind that is let go: none of it lands
      st.landed = st.asked = st.asked + 1;
      keepAddress();
      whenFree(drawGroups);
      EK.toast("error", "The kind of case " + name + " could not be read");
    }).catch(EK.fail);
  }
  function acts(main) {
    return {
      view: function (el) { showView(el.getAttribute("data-arg"), el.getAttribute("data-arg2"), el); },
      tabkey: function (el, ev) {
        var order = viewKeys(), i = order.indexOf(S.st.view);
        if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") return;
        ev.preventDefault();
        var next = order[(i + (ev.key === "ArrowRight" ? 1 : order.length - 1)) % order.length];
        var btn = EK.$('.tab[data-arg="' + next + '"]', main);
        btn.focus(); btn.click();
      },
      group: function (el) { showKind(el.getAttribute("data-arg")); },
      note: function (el) {
        var id = el.getAttribute("data-arg");
        S.st.openNotes[id] = !S.st.openNotes[id];
        drawStrip();
        drawView();
      },
      "hover-close": function () { S.hoverEscape(); },
      "all-settings": function () { S.st.showAllSettings = true; S.st.lastPlot = ""; drawView(); },
      stop: function () {
        if (S.st.status.stopping) return;  // asked already
        var queued = S.st.status.phase === "queued";
        EK.confirm(queued ? "Take it out of the queue?" : S.st.status.phase === "check" ? "Stop the final check?" : "Stop the study?",
          queued ? "It will not start. Its set-up is kept." : "Everything so far is kept. You can carry on later.", queued ? "Remove from queue" : "Stop").then(function (yes) {
          if (!yes) return;
          EK.post(EK.studyPath(S.st.slug, "/stop" + runQ())).then(function (res) {
            if (res.dequeued) { EK.toast("done", "Taken out of the queue"); EK.go("#/setup/" + EK.q(S.st.slug)); return; }
            EK.toast("done", "Stopping…");
          }).catch(EK.fail);
        });
      },
      "stop-continue": function () { stopAndContinue(); },  // no promise: the act wrapper would disable the button, which would lose the focus
      // Keep waiting, and Show: the warning of a run that is silent is folded until its note changes (`load`).
      waiting: function () { S.st.waiting = S.st.waiting ? null : (S.st.status.life || {}).note; drawStrip(); },
      check: function () { EK.post(EK.studyPath(S.st.slug, "/final-check" + runQ())).then(function () { EK.toast("done", "The final check started"); EK.rerender(); }).catch(EK.fail); },
      recheck: function () {
        var r = finalOf().recheck;
        if (!r) return;
        EK.post(EK.studyPath(S.st.slug, "/final-check" + runQ()), { seeds: r.seeds }).then(function () { EK.toast("done", "Checking again with more runs"); EK.go(EK.studyHref(S.st.slug)); }).catch(EK.fail);
      },
      "resume-campaign": function () {
        EK.post(EK.studyPath(S.st.slug, "/start"), {}).then(function (res) {
          EK.toast("done", res.scheduled ? EK.scheduledWords(res) : "Started");
          EK.rerender();
        }).catch(EK.fail);
      },
      resume: function () { EK.post(EK.studyPath(S.st.slug, "/start"), { resume: S.st.run }).then(function () { EK.toast("done", "Carrying on"); EK.rerender(); }).catch(EK.fail); },
      restart: function () {
        // A bake-off starts again as itself: the same branches, never a search.
        var again = isBakeoff() ? EK.post(EK.studyPath(S.st.slug, "/bakeoff"), { refs: S.st.status.bakeoff_refs }) : EK.post(EK.studyPath(S.st.slug, "/start"));
        again.then(function (res) {
          // A study with a schedule is scheduled, not started: its next window starts it (D3).
          if (res.scheduled) { EK.toast("done", EK.scheduledWords(res)); EK.go("#/"); return; }
          EK.go(EK.studyHref(S.st.slug, res.run));
        }).catch(EK.fail);
      },
      "continue": function () { continueRun(false); },  // no promise: the act wrapper never enables it again
      "continue-now": function () { continueRun(true); },
      next: function () {
        EK.post(EK.studyPath(S.st.slug, "/next" + runQ()), { name: S.st.doc.study.name + " (next)" }).then(function (doc) { EK.go("#/setup/" + EK.q(doc.slug)); }).catch(EK.fail);
      },
      "save-settings": function () { location.href = EK.withToken(EK.studyPath(S.st.slug, "/download/settings_json?run=" + EK.q(S.st.run) + groupQ())); EK.toast("done", "Settings file saved"); },
      "copy-summary": function () {
        var text = (S.st.results && S.st.results.summary_text) || "";
        EK.copy(text).then(function (ok) { EK.toast(ok ? "done" : "error", ok ? "Summary copied" : "Could not copy"); });
      },
      "show-today": function () {
        return settingsText().then(function (text) {
          var today = text;
          try {
            var parsed = JSON.parse(text);
            ((S.st.results && S.st.results.changed) || []).forEach(function (c) { if (c.changed && c.name in parsed && c.old !== undefined) parsed[c.name] = c.old; });
            today = JSON.stringify(parsed, null, 2);
          } catch (e) { /* not JSON: shown as it is */ }
          EK.openDrawer({ title: "Today’s settings", sub: ((S.st.results || {}).context || {}).compared_with || "What the application runs with now", wide: true,
            body: html`<p class="type-small ink-2">The verdict says keep these. Send this file.</p><pre class="code">${today}</pre><div class="actions">${EK.button("Copy", { act: "copy" })}</div>`,
            acts: { copy: function () { EK.copy(today).then(function (ok) { EK.toast(ok ? "done" : "error", ok ? "Copied" : "Could not copy"); }); } } });
        }).catch(EK.fail);
      },
      "show-settings": function () {
        var keepIt = decisionOf() !== "use";
        return settingsText().then(function (text) {
          EK.openDrawer({ title: keepIt ? "Settings the search found" : "The settings file", sub: keepIt ? "Not recommended: not proven on held-back cases" : "Use these in the application", wide: true,
            body: html`<pre class="code">${text}</pre><div class="actions">${EK.button("Copy", { kind: "secondary", act: "copy" })}${EK.button("Save it", { act: "save" })}</div>`,
            acts: { copy: function () { EK.copy(text).then(function (ok) { EK.toast(ok ? "done" : "error", ok ? "Copied" : "Could not copy"); }); },
              save: function () { location.href = EK.withToken(EK.studyPath(S.st.slug, "/download/settings_json?run=" + EK.q(S.st.run) + groupQ())); } } });
        }).catch(EK.fail);
      },
      busy: function () {
        EK.openDrawer({ title: "Your computer is busy", body: html`<p class="type-body">Other programs used this computer while the study ran.</p>
          <p class="type-body">Tries then take longer and may find a little less. The answer stays fair: the final check runs today’s ${whatOf() === "both" ? "settings and data" : whatOf()} and the change side by side, under the same load.</p>
          <p class="type-small ink-2">You need not stop the study. For the best result, close heavy programs while it runs.</p>` });
      },
      latest: function () { EK.go(EK.studyHref(S.st.slug)); },
      runs: runsDrawer,
      branches: branchesDrawer,
      candidates: function () { EK.go("#/compare?run=" + EK.q(S.st.slug + "/" + S.st.run)); },
      details: function (el) { S.comboDrawer(el.getAttribute("data-arg")); },
      "case-list": function () { S.caseDrawer(); }
    };
  }

  // ------------------------------------------------------------------ stop it and continue
  /** The run's status when it is live no more, asked for every 2.5 s; after `seconds` the one it has then, null when
      it cannot be read. */
  function whenStopped(path, q, seconds) {
    var until = Date.now() + seconds * 1000;
    return new Promise(function (resolve) {
      (function ask() {
        EK.get(path + "/status" + q).catch(function () { return null; }).then(function (s) {
          if (s && !goes(s.phase) || Date.now() >= until) resolve(s);
          else setTimeout(ask, 2500);  // the page may be left meanwhile: what was promised is still done
        });
      })();
    });
  }
  /** Stop a run that is silent and, once its status says that it stopped, ask for what *Continue where it stopped* asks:
      the search from there, or the final check. One that does not stop in a minute, ends with an error of its own (which
      going on would remove) or has nothing to go on from is not asked for anything more. */
  function stopAndContinue() {
    var st = S.st, path = EK.studyPath(st.slug), q = runQ(), checking = st.status.phase === "check";
    if (st.status.stopping || st.carrying) return;  // asked already
    EK.confirm(checking ? "Stop the final check?" : "Stop the study?",
      "Everything so far is kept. When it has stopped it goes on by itself, where it stopped. Keep the app open until then.", "Stop").then(function (yes) {
      if (!yes) return;
      st.carrying = true;
      if (S.st === st) drawStrip();
      return EK.post(path + "/stop" + q).then(function () {
        EK.toast("done", "Stopping…");
        return whenStopped(path, q, 60);
      }).then(function (s) {
        if (!s) { EK.toast("error", "Its state could not be read. When it has stopped, continue it here."); return; }
        if (goes(s.phase)) { EK.toast("error", "It has not stopped after 60 s. When it has, continue it here."); return; }
        if (s.phase === "done") return;  // it finished instead
        if (s.phase !== "stopped" && (s.life || {}).note !== "gone") { EK.toast("error", "It ended with an error, so it was not continued."); return; }
        var check = s.can_check && (checking || !!(s.final && s.final.stopped) || !s.can_resume);
        if (!check && !s.can_resume) { EK.toast("error", "It stopped, and cannot go on from there: start it again."); return; }
        EK.toast("done", "Stopped. Continuing where it stopped…");
        return (check ? EK.post(path + "/final-check" + q) : EK.post(path + "/start", { resume: st.run })).then(function () {
          EK.toast("done", check ? "The final check started" : "Carrying on");
          if (EK.isCurrent(st.gen)) EK.rerender();
        });
      });
    }).catch(EK.fail).then(function () {
      if (!st.carrying) return;
      st.carrying = false;
      if (S.st === st) whenFree(drawStrip);
    });
  }

  // ------------------------------------------------------------------ more search time
  function continueHours() { return (S.st.doc.study.budget || {}).hours || 1; }
  /** The scheduled Continue's words (persona p4, H5), from the study's next window (`next_window`):
      "Search 18 min more in the next window (Sat 00:00)", or inside an open window "… in this window
      (open until Sun 23:59)". */
  function continueWords(hours, w) {
    var more = "Search " + EK.hours(hours) + " more";
    if (!w) return more + " in the next window";
    return w.edge === "end" ? more + " in this window (open until " + w.words + ")" : more + " in the next window (" + w.words + ")";
  }
  /** The acts that give a run more search time: `plain` on a study without a schedule; on one with a
      schedule, the next window's, and "Search now instead" as a second, smaller act (never the
      default). None while a renewed campaign waits to start a fresh run after the latest run (its
      `after`: `new_run_waits`), nor while the campaign is armed (it goes on in its next window); drawn
      disabled while a request is out (`S.st.continuing`). */
  function continueActs(plain) {
    var s = S.st.status, latest = (S.st.doc.runs || []).slice(-1)[0];
    if (!s.can_continue) return [];
    if (!S.st.doc.study.schedule) return [{ text: plain, kind: "secondary", act: "continue", disabled: !!S.st.continuing }];
    if (S.st.doc.new_run_waits && latest && latest.id === S.st.run) return [];
    if (latest && latest.id !== S.st.run) return [];  // only the latest run of a campaign goes on (409 otherwise)
    // An armed campaign goes on by itself in its next window: more time is asked for once, not again.
    if ((S.st.doc.campaign || {}).state === "armed") return [];
    return [{ text: continueWords(continueHours(), S.st.doc.next_window), kind: "secondary", act: "continue", disabled: !!S.st.continuing },
      { text: "Search now instead", kind: "quiet", act: "continue-now", disabled: !!S.st.continuing }];
  }
  /** More search time for the run: on a study with a schedule the engine keeps it for the next window
      (its answer's `words` are the toast) unless `now`; once at a time, its buttons disabled until the
      answer, so a double click never adds the hours twice. On a scheduled answer they stay disabled
      (`S.st.continuing` stays true) through the refetch: the redraw builds a fresh page state. Only an
      error enables them again (the acts return no promise, so nothing else does). */
  function continueRun(now) {
    if (S.st.continuing) return;
    var hours = continueHours(), body = { run: S.st.run, hours: hours };
    if (now) body.now = true;
    S.st.continuing = true;
    EK.$$('[data-act="continue"], [data-act="continue-now"]').forEach(function (b) { b.disabled = true; b.setAttribute("aria-busy", "true"); });
    return EK.post(EK.studyPath(S.st.slug, "/continue"), body).then(function (res) {
      if (res.scheduled) { EK.toast("done", res.words); EK.rerender(); return; }
      S.st.continuing = false;
      EK.toast("done", "Searching on for " + EK.hours(hours));
      EK.go(EK.studyHref(S.st.slug, res.run));
    }, function (err) {
      S.st.continuing = false;
      EK.$$('[data-act="continue"], [data-act="continue-now"]').forEach(function (b) { b.disabled = false; b.removeAttribute("aria-busy"); });
      EK.fail(err);
    });
  }

  // ------------------------------------------------------------------ the runs, the branches
  /** "Compare branches": the shared drawer (`EK.branchesDrawer`, drawer.js). */
  function branchesDrawer() { EK.branchesDrawer(S.st.slug, heldCount()); }
  /** The runs drawer's body: every run as the page last heard of it, newest first. */
  function runsBody() {
    var hist = (S.st.doc.campaign || {}).history_by_run || {};
    var runs = (S.st.doc.runs || []).slice().reverse().map(function (r) {
      var mark = r.kind === "finished" ? EK.markOf({ kind: "finished", decision: r.decision, tone: r.tone }) : r.kind === "failed" ? "error" : "open";
      // When a campaign's run ran, on the window clock (persona p4, H3).
      return Object.assign({}, r, { mark: mark, history: hist[r.id] || "" });
    });
    // The newest two runs that can be compared: a run per kind of case is not one side of a compare.
    var pair = runs.filter(function (r) { return !r.per_group; });
    return html`${EK.runList(runs, S.st.run, function (r) { return EK.studyHref(S.st.slug, r.id); })}
      ${pair.length > 1 ? html`<p>${EK.link("Compare two runs", { href: "#/compare?a=" + EK.q(S.st.slug + "/" + pair[0].id) + "&b=" + EK.q(S.st.slug + "/" + pair[1].id) })}</p>` : ""}`;
  }
  /** Open on what the page knows, then ask for the runs as they are now, whatever was asked before: the drawer follows. */
  function runsDrawer() {
    EK.openDrawer({ kind: "runs", title: "This study’s runs", sub: "Newest first", body: runsBody() });
    watchRuns(true);
  }

  Object.assign(S, { isLive: isLive, silentAt: silentAt, runQ: runQ, groupQ: groupQ, perGroup: perGroup, unread: unread, resultsNow: resultsNow, finalOf: finalOf, viewKeys: viewKeys, viewOf: viewOf, tradesMeasures: tradesMeasures,
    load: load, loadTradeoff: loadTradeoff, tradeoffOwed: tradeoffOwed, landTradeoff: landTradeoff, wantsResults: wantsResults, decisionOf: decisionOf, whatOf: whatOf, isCode: isCode, isBakeoff: isBakeoff,
    heldCount: heldCount, settingsText: settingsText, goalOf: goalOf, goalsOf: goalsOf, hasExport: hasExport, reportHref: reportHref, header: header, earlierHtml: earlierHtml, tabsHtml: tabsHtml,
    slot: slot, drawView: drawView, drawWaiting: drawWaiting, whenFree: whenFree, beat: beat, watchRuns: watchRuns, showKind: showKind, address: address, settleTable: settleTable, openAsked: openAsked, showView: showView, redraw: redraw, placeOf: placeOf, linkTo: linkTo, keepAddress: keepAddress, openIs: openIs, continueHours: continueHours, continueActs: continueActs });
  EK.pages.study = { render: render };
})();
