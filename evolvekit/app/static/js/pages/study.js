/* evolvekit app: the Study page — searching, then the verdict.
   This file is the controller: the page's state (`EK.study.st`), loading and
   polling, the header, the notices, the tabs, the actions, the study's runs one
   click away, and what more than one part of the page asks about the run
   (`EK.study.isLive`, `decisionOf`, `goalOf`, …). The parts are in files of
   their own, and all of them share the one object `EK.study`:
   study-strip.js     the status strip, the study's one answer right now
   study-overview.js  what is under the strip first
   study-run.js       how the run went
   study-views.js     Settings · Cases · Code, the plots' hover cards and keys,
                      the chosen combination, one combination in full
   Nothing says "use it" before the final check's decision is "use". */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});
  S.st = null;

  function render(main, slug, query, gen) {
    S.st = { slug: slug, gen: gen, run: query.run || "", view: ["tries", "cases", "settings", "code"].indexOf(query.view) >= 0 ? query.view : "tries",
      chosen: null, chosenSet: false, doc: null, h: null, status: null, results: null, tries: null, hover: null, lastStrip: "", lastPlot: "", phase: null,
      showAllSettings: false, openRuns: query.runs === "1", group: query.group || "" };
    // Everything at once: the study, its harness and the run (status, tries, results) in one round.
    return Promise.all([EK.get(EK.studyPath(slug)), EK.get(EK.studyPath(slug, "/harness")), load(true).catch(function () { return "no run"; })]).then(function (r) {
      if (!EK.isCurrent(gen)) return;
      S.st.doc = r[0]; S.st.h = r[1];
      if (r[2] === "no run" || !S.st.doc.runs || !S.st.doc.runs.length) { location.replace(((S.st.doc.study.step || 1) >= 4 ? "#/setup/" : "#/start/") + EK.q(slug)); return; }
      if (viewKeys().indexOf(S.st.view) < 0) S.st.view = S.st.view === "settings" || S.st.view === "code" ? viewKeys()[2] : "tries";
      return Promise.resolve().then(function () {
        if (!EK.isCurrent(gen)) return;
        EK.hoverEscape = S.hoverEscape;
        EK.onStudyChanged = function () { load().then(function () { if (EK.isCurrent(gen)) update(main); }); };
        draw(main);
        if (S.st.openRuns) runsDrawer();
        // A live run's progress every 2.5 s; live or not, the study's runs as often as the runs route
        // says (`poll_s`: 5 s while a run is live, 10 s when none is): a run started elsewhere (a
        // bake-off from the terminal) or a run that ended shows here without a reload.
        S.st.runsAt = Date.now() + runsDelay(null, isLive());
        EK.every(2500, function () {
          if (!S.st.status) return;
          if (isLive()) load().then(function () { if (EK.isCurrent(gen)) update(main); }).catch(function () { /* the next poll tries again */ });
          if (Date.now() + 1250 >= S.st.runsAt) watchRuns();  // the beat nearest the time the route asked for
        });
        window.addEventListener("resize", onResize);
      });
    });
  }
  var resizeTimer = null;
  function onResize() {
    if (!S.st || !EK.isCurrent(S.st.gen)) { window.removeEventListener("resize", onResize); return; }
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { S.st.lastPlot = ""; drawView(); }, 150);
  }
  function isLive() { var p = S.st.status.phase; return p === "queued" || p === "starting" || p === "search" || p === "check"; }
  /** `?run=` of the run shown and, on a per-group run, `&group=` of the group picked (its chips). */
  function runQ() {
    var q = [];
    if (S.st.run) q.push("run=" + EK.q(S.st.run));
    if (S.st.group) q.push("group=" + EK.q(S.st.group));
    return q.length ? "?" + q.join("&") : "";
  }
  /** `&group=` for a link that already says `?run=`: the group picked, on a per-group run. */
  function groupQ() { return S.st.group ? "&group=" + EK.q(S.st.group) : ""; }
  /** A per-group run's own words (the results' `per_group`): the group shown, the run's decision,
      line and advice, and each group's line; null for any other run. */
  function perGroup() { return (S.st.results && S.st.results.per_group) || null; }
  /** The three views: a code study's third is Code (what each combination changed), else Settings. */
  function viewKeys() { return ["tries", "cases", isCode() ? "code" : "settings"]; }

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
      an open runs drawer up to date (a run that ended, a run that started while another was shown). */
  function watchRuns() {
    var gen = S.st.gen, asked = Date.now();
    S.st.runsAt = asked + runsDelay(null, !!S.st.status && isLive());  // asked: not again before the next beat
    return EK.get(EK.studyPath(S.st.slug, "/runs")).then(function (d) {
      if (!EK.isCurrent(gen)) return;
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
      if (to) { follow(to); return; }
      if (campIs !== campWas) {
        var slot = document.getElementById("strip-slot");
        if (slot && S.st.status) { var sh = String(S.statusStrip()); if (sh !== S.st.lastStrip) { slot.innerHTML = sh; S.st.lastStrip = sh; } }
      }
      if (runsKey(old) === runsKey(fresh) && said === says && campIs === campWas) return;
      var head = document.getElementById("study-head");
      if (head) head.innerHTML = String(header());
      var n = document.getElementById("study-notices");
      if (n) { var nh = String(notices()); n.innerHTML = nh; S.st.lastNotices = nh; }
      if (EK.drawerKind() === "runs") EK.refreshDrawer({ body: runsBody() });
    }).catch(function () { /* the next poll tries again */ });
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
  /** The run's status, tries and results, asked for together. While the search runs, the results wait. */
  function load(first) {
    var wantResults = first || !S.st.status || ["done", "stopped", "failed", "check"].indexOf(S.st.status.phase) >= 0;
    return Promise.all([
      EK.get(EK.studyPath(S.st.slug, "/status" + runQ())),
      EK.get(EK.studyPath(S.st.slug, "/tries" + runQ())).catch(function () { return null; }),
      wantResults ? EK.get(EK.studyPath(S.st.slug, "/results" + runQ())).catch(function () { return null; }) : Promise.resolve(S.st.results)
    ]).then(function (r) {
      S.st.status = r[0];
      if (!S.st.run) S.st.run = r[0].run;
      S.st.tries = r[1];
      if (S.st.tries && S.st.tries.cases) EK.caseNames(S.st.tries.cases);
      S.st.results = r[2];
      if (!S.st.chosenSet && S.st.results && S.st.results.best_id && S.st.status.phase !== "search") { S.st.chosen = S.st.results.best_id; }
    });
  }

  // ------------------------------------------------------------------ what more than one part of the page asks
  function decisionOf() {
    var f = (S.st.results && S.st.results.final) || {};
    if (S.st.status.phase !== "done") return null;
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
  function hasExport(name) { return ((S.st.results && S.st.results.downloads) || []).some(function (d) { return d.name === name; }); }

  // ------------------------------------------------------------------ Pepper and the page title
  function companion() {
    var cs = S.cardState(), phase = EK.pepperPhase(cs), x = S.strip();
    var finished = cs.kind === "finished";
    var announce = null;
    var seenKey = "evolvekit.hatched." + S.st.slug + "/" + S.st.run, seen = true;
    try { seen = !!localStorage.getItem(seenKey); if (finished && !seen) localStorage.setItem(seenKey, "1"); } catch (e) { seen = true; }
    if (((S.st.phase && S.st.phase !== phase) || !seen) && finished) announce = phase === "butterfly" ? "I’m out! " + x.head.replace(/\.$/, "") + ", checked on " + EK.plural(((S.st.results || {}).final || {}).n || heldCount(), "case") + "." : "I’m out. " + x.head.replace(/\.$/, "") + ".";
    if (S.st.phase && S.st.phase !== phase && !finished && phase === "cocoon") announce = "Halfway. I’m in my cocoon now.";
    EK.companion.show({ phase: phase, slug: S.st.slug, say: x.head.replace(/\.$/, "") + ". " + (x.sub || ""), announce: announce, finished: finished });
    if (S.st.phase && S.st.phase !== phase && finished) notify(x.head);
    S.st.phase = phase;
    var name = S.st.doc.study.name;
    document.title = (isLive() ? "Running: " : finished ? "Done: " : "") + name + " · evolvekit";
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
    // A code study changes code: its header counts no settings (its fixed ones are not tuned).
    var sub = (tuned && !isCode() ? EK.plural(tuned, "setting") + " · " : "") + EK.plural(cases, "study case") + " · " + heldCount() + " held back";
    var lines = headLines(runs, S.st.run, (S.st.doc.state || {}).earlier || null);
    return html`${EK.titleBlock("Study · " + EK.when(runStartedAt()), S.st.doc.study.name, sub,
      html`<div class="actions">${EK.link("Past runs (" + runs.length + ")", { act: "runs" })}${EK.link("Set up", { href: "#/setup/" + EK.q(S.st.slug) })}</div>`)}${lines.map(function (line) {
        return html`<p class="type-small head-note">${EK.figures(line)}</p>`;
      })}`;
  }
  /** The header's lines under the title: the shown run's branch, when `study pr` made one for it
      ("Branch … pushed to origin"); and on the latest run's page, when it does not say use and an
      earlier run did, "An earlier run (<id>) says use: <its verdict line>" (`earlier`, the server's). */
  function headLines(runs, run, earlier) {
    var out = [], shown = runs.filter(function (r) { return r.id === run; })[0] || runs[runs.length - 1];
    if (shown && shown.branch && shown.branch.line) out.push(shown.branch.line);
    var latest = runs[runs.length - 1];
    if (earlier && earlier.says && shown && latest && shown.id === latest.id) out.push(earlier.says);
    return out;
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
  /** The view tabs' counts, from the tries the plot draws: combinations tried, cases, settings tuned and
      combinations with a change to the code; null before there are tries. */
  function tabCounts(t) {
    if (!t || !t.available) return null;
    var tried = (t.combinations || []).filter(function (c) { return !c.base; });
    return { tries: tried.length, cases: (t.cases || []).length, settings: (t.parameters || []).length,
      code: tried.filter(function (c) { return c.diff_stat; }).length };
  }
  /** Bring the tabs' counts up to the plot (a live run redraws the plot, never the tabs). */
  function syncCounts() {
    var counts = EK.isPhone() ? null : tabCounts(S.st.tries);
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
  function draw(main) {
    var phone = EK.isPhone();
    var counts = tabCounts(S.st.tries);
    EK.mount(main, html`<div class="page"><div class="page-inner"><div id="study-head">${header()}</div><div id="study-notices">${notices()}</div>
      <div id="strip-slot">${S.statusStrip()}</div>${S.groupVerdicts()}
      <div class="sub-section">${groupChips()}<div class="view-head">${EK.viewTabs(S.st.view, phone ? null : counts, viewKeys())}<div id="chip-slot" class="actions" style="padding:6px 0">${S.chipHtml()}</div></div>
        <div class="view-panel" id="view-panel" role="tabpanel" aria-labelledby="tab-${S.st.view}"></div></div>
      ${S.handOver()}${S.nextSteps()}${S.details()}</div></div>`, acts(main));
    S.st.lastStrip = String(S.statusStrip());
    S.st.lastNotices = String(notices());
    S.st.lastPlot = "";
    drawView();
    companion();
  }
  function update(main) {
    var slot = document.getElementById("strip-slot");
    if (!slot) return;
    var strip = String(S.statusStrip());
    if (strip !== S.st.lastStrip) {
      var focusedAct = document.activeElement && slot.contains(document.activeElement) ? document.activeElement.getAttribute("data-act") : null;
      slot.innerHTML = strip;
      S.st.lastStrip = strip;
      if (focusedAct) { var again = EK.$('[data-act="' + focusedAct + '"]', slot); if (again) again.focus(); }
    }
    var n = document.getElementById("study-notices");
    if (n) { var nh = String(notices()); if (nh !== S.st.lastNotices) { n.innerHTML = nh; S.st.lastNotices = nh; } }
    var spentEl = document.getElementById("details-spent"), spent = S.spentNow();
    if (spentEl && spent && spentEl.textContent !== spent.line) spentEl.textContent = spent.line;  // Details stays open
    if (!S.st.hover) drawView();
    companion();
    if (!isLive()) { EK._moveFocus = false; draw(main); watchRuns(); }
  }
  function drawView() {
    var panel = document.getElementById("view-panel");
    if (!panel) return;
    syncCounts();
    var markup = String(S.viewHtml());
    if (markup === S.st.lastPlot) return;
    S.st.lastPlot = markup;
    var had = document.activeElement && document.activeElement.closest && document.activeElement.closest("#view-panel svg");
    var which = had ? had.getAttribute("data-plot") + (had.getAttribute("data-setting") || "") : null;
    panel.innerHTML = markup;
    S.wirePlots(panel);
    if (which) {
      var again = EK.$$("svg[data-plot]", panel).filter(function (s) { return s.getAttribute("data-plot") + (s.getAttribute("data-setting") || "") === which; })[0];
      if (again) again.focus();
    }
    var chip = document.getElementById("chip-slot");
    if (chip) chip.innerHTML = String(S.chipHtml());
  }

  // ------------------------------------------------------------------ actions
  function acts(main) {
    return {
      view: function (el) {
        S.st.view = el.getAttribute("data-arg");
        EK.$$(".tab", main).forEach(function (t) { var on = t.getAttribute("data-arg") === S.st.view; t.classList.toggle("is-on", on); t.setAttribute("aria-selected", on ? "true" : "false"); t.tabIndex = on ? 0 : -1; });
        document.getElementById("view-panel").setAttribute("aria-labelledby", "tab-" + S.st.view);
        S.st.lastPlot = "";
        drawView();
        history.replaceState(null, "", location.pathname + location.search + "#/study/" + EK.q(S.st.slug) + "?run=" + EK.q(S.st.run) + "&view=" + S.st.view + groupQ());
      },
      tabkey: function (el, ev) {
        var order = viewKeys(), i = order.indexOf(S.st.view);
        if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") return;
        ev.preventDefault();
        var next = order[(i + (ev.key === "ArrowRight" ? 1 : 2)) % 3];
        var btn = EK.$('.tab[data-arg="' + next + '"]', main);
        btn.focus(); btn.click();
      },
      group: function (el) {
        // Another kind of case: its tries, cases, settings and own verdict; the run's line stays.
        S.st.group = el.getAttribute("data-arg");
        S.st.chosen = null; S.st.chosenSet = false; S.st.paramOrder = null; S.st.lastPlot = "";
        history.replaceState(null, "", location.pathname + location.search + "#/study/" + EK.q(S.st.slug) + "?run=" + EK.q(S.st.run) + "&view=" + S.st.view + groupQ());
        load(true).then(function () { if (EK.isCurrent(S.st.gen)) { EK._moveFocus = false; draw(main); } }).catch(EK.fail);
      },
      choose: function (el) { S.choose(el.getAttribute("data-arg")); },
      unchoose: function () { S.unchoose(); var t = EK.$(".tab.is-on", main); if (t) t.focus(); },
      "hover-close": function () { S.hoverEscape(); },
      "all-settings": function () { S.st.showAllSettings = true; S.st.lastPlot = ""; drawView(); },
      stop: function () {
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
      check: function () { EK.post(EK.studyPath(S.st.slug, "/final-check" + runQ())).then(function () { EK.toast("done", "The final check started"); EK.rerender(); }).catch(EK.fail); },
      recheck: function () {
        var r = S.st.results.final.recheck;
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
      why: function () {
        EK.openDrawer({ title: "The rule", body: html`<p class="type-body">${(S.st.results && S.st.results.final && S.st.results.final.rule) || "Use when the chance of a gain is at least 95 %."}</p>
          <p class="type-small ink-2">The final check runs the best combination and today’s ${whatOf()} on the held-back cases, which the search never saw.</p>` });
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
      details: function (el) { return S.comboDrawer(el.getAttribute("data-arg")); }
    };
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
  /** Open on what the page knows, then ask for the runs as they are now: the drawer follows. */
  function runsDrawer() {
    EK.openDrawer({ kind: "runs", title: "This study’s runs", sub: "Newest first", body: runsBody() });
    watchRuns();
  }

  Object.assign(S, { isLive: isLive, runQ: runQ, groupQ: groupQ, perGroup: perGroup, decisionOf: decisionOf, whatOf: whatOf,
    isCode: isCode, isBakeoff: isBakeoff, heldCount: heldCount, settingsText: settingsText, goalOf: goalOf, hasExport: hasExport,
    drawView: drawView, continueHours: continueHours, continueActs: continueActs });
  EK.pages.study = { render: render };
})();
