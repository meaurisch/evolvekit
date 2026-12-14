/* evolvekit app: Compare — which did better? Two studies or two runs side by
   side, aligned by label: the answer, the range, the held-back cases
   joined by name, what changed, the set-up. #/compare?a=<slug>[/<run>]&b=… */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;

  function sideKind(s) {
    var f = s.final || {};
    if (f.state === "missing" || f.state === "skipped" || f.state === "stopped") return "none";
    return { use: "use", keep: "keep", worse: "worse", single: "none" }[f.decision] || (f.state === "confirmed" ? "use" : "keep");
  }
  function checked(s) { var f = s.final || {}; return !(f.state === "missing" || f.state === "skipped" || f.state === "stopped"); }
  function answer(s) {
    var f = s.final || {}, kind = sideKind(s);
    if (!checked(s) && (s.goal || {}).tradeoff) return [kind, "No point of the trade-off has been checked", EK.keepWords({ what: s.what }) + " for now."];
    if (!checked(s)) {
      return [kind, (s.improvement_pct != null ? EK.capital(EK.better(s.improvement_pct)) : "A number") + ", not checked", "On its own study cases"];
    }
    // A pick's check, as `verdict.is_pick` knows it: by `numbers_from.role` or by the pick it checks, never by `measures`.
    var pick = EK.isPick(f) || f.pick != null;
    // No run told the change from today's: the verdict's own line, and no figure.
    if (f.state === "same") return pick ? [kind, EK.pickHead(f), f.line] : [kind, f.line, EK.keepWords({ what: s.what }) + "."];
    // A pick is judged on several measures: its head is its own words, never one measure's figure.
    var head = pick ? EK.pickHead(f)
      : EK.answerWords({ decision: f.decision, mean: f.mean, ci95: f.ci95, chance: f.chance, what: s.what, goal: s.goal }).head;
    // A pick's chance in the server's own words (`chance_words`, at its comparison's own level), never the 95 % rule's.
    var chance = pick ? EK.pickChance(f, s.measure) : EK.capital(EK.chanceWords(f.chance, f.posterior)) || "";
    var sub = chance + (f.n ? (chance ? " · " : "") + EK.plural(f.n, "held-back case") : "");
    return [kind, head, sub];
  }
  function overlap(a, b) { return a && b && a[0] <= b[1] && b[0] <= a[1]; }
  /** A side's range -- the 90 % range, or a run written before A1's own 95 % range -- the band and its
      words, or why there is none. */
  function rangeOf(s, w) {
    var f = s.final || {};
    if (f.state === "same") return html`<p class="type-small ink-2">No range: every run gave today’s result.</p>`;
    if (!checked(s) || f.mean == null) return html`<p class="type-small ink-2">No range: no final check.</p>`;
    // A pick has the range of its own level, or none (read by signs, or compared in its own units): never "one case".
    if ((EK.isPick(f) || f.tied) && !EK.shownRange(f)) {
      return html`<p class="type-small ink-2">${f.tied ? (f.signs ? "No range. " + f.signs + "." : "No range: the same on every held-back case, read by the signs.")
        : f.by_signs ? "No range: read by the signs of its held-back cases." : "No range: this measure is compared in its own units."}</p>`;
    }
    var r = EK.shownRange(f) || [f.mean, null, null];
    return html`${EK.rangeStrip(r, { width: w })}<p class="type-small ink-2">${EK.rangeWords(r[1], r[2], r[3], r[4])}</p>`;
  }

  /** The range row's label: "90 % range", or "Range" beside a run written before A1, whose own words name its 95 % range. */
  function rangeLabel(A, B) {
    var legacy = [A, B].some(function (s) { var r = EK.shownRange(s.final); return r && r[3] !== EK.RANGE_NAME; });
    return legacy ? "Range" : EK.RANGE_NAME;
  }

  function verdictHead(d) {
    var A = d.a, B = d.b, ka = sideKind(A), kb = sideKind(B);
    if (!d.same_goal) return ["Compare · different goals", "Different goals: no winner", "Each gain is against its own starting point."];
    if (checked(A) && !checked(B)) return ["Compare · one side unchecked", "Only A has a final check", (B.goal || {}).tradeoff ? "No point of B’s trade-off has been checked." : "B’s number may not hold on new cases."];
    if (!checked(A) && checked(B)) return ["Compare · one side unchecked", "Only B has a final check", (A.goal || {}).tradeoff ? "No point of A’s trade-off has been checked." : "A’s number may not hold on new cases."];
    if (!checked(A) && !checked(B)) return ["Compare · not checked", "Neither has a final check", (A.goal || {}).tradeoff && (B.goal || {}).tradeoff ? "No point of either trade-off has been checked."
      : (A.goal || {}).tradeoff || (B.goal || {}).tradeoff ? "The other number is on its own cases." : "Both numbers are on their own cases."];
    var says = "A says " + (ka === "use" ? "use it" : ka) + ", B says " + (kb === "use" ? "use it" : kb);
    // A pick's range is of the measure it is read on (`numbers_from.kpi`): two ranges on different measures (or on one
    // not said) are not put against each other.
    var fA = A.final || {}, fB = B.final || {}, kpiA = (fA.numbers_from || {}).kpi, kpiB = (fB.numbers_from || {}).kpi;
    if ((EK.isPick(fA) || fA.pick != null || EK.isPick(fB) || fB.pick != null) && (!kpiA || !kpiB || kpiA !== kpiB))
      return ["Compare · same goal", says, "Each pick is read on its own measure: read each side below."];
    var both = ka === kb ? (ka === "use" ? "both say use it" : ka === "keep" ? "both say keep" : "both say the same") : null;
    var ra = EK.shownRange(A.final), rb = EK.shownRange(B.final), fa = ra && ra.slice(1, 3), fb = rb && rb.slice(1, 3);
    if (both && overlap(fa, fb)) return ["Compare · same goal", "About the same: " + both, "Their ranges overlap."];
    if (fa && fb && !overlap(fa, fb)) return ["Compare · same goal", (fa[0] > fb[1] ? "A" : "B") + " did better", "Their ranges do not overlap."];
    return ["Compare · same goal", says, "Read each range below."];
  }

  /** The goal and its way; a trade-off's measures each have their own. */
  function goalText(g) { return EK.capital(g.says) + (g.tradeoff ? ": a trade-off" : ", " + g.direction); }

  function changes(s) {
    var ch = (s.changes || []).filter(function (c) { return c.changed; });
    if (!ch.length) return html`<p class="type-small ink-2">Nothing changed.</p>`;
    return html`<ul class="row-list">${ch.slice(0, 12).map(function (c) {
      return html`<li><span class="type-small"><span class="strong">${c.label || c.name}</span>: ${c.old_text} → <strong>${c.new_text}</strong></span></li>`;
    })}</ul>${ch.length > 12 ? html`<p class="type-small ink-2">${ch.length - 12} more</p>` : ""}`;
  }

  function picker(main, a, gen) {
    return EK.get("/api/home").then(function (home) {
      if (!EK.isCurrent(gen)) return;
      var slug = a.split("/")[0];
      var others = home.studies.filter(function (s) { return s.slug !== slug && (s.kind === "finished" || s.kind === "stopped" || s.kind === "failed" || s.kind === "running"); });
      return EK.get(EK.studyPath(slug)).then(function (doc) {
        if (!EK.isCurrent(gen)) return;  // left by the hash link while the study was being read
        var runs = (doc.runs || []).filter(function (r) { return r.kind !== "queued" && a !== slug + "/" + r.id; });
        var options = runs.map(function (r) { return html`<option value="${slug + "/" + r.id}">${doc.study.name} · run of ${EK.when(r.started_at)}</option>`; })
          .concat(others.map(function (s) { return html`<option value="${s.slug}">${s.name}</option>`; }));
        EK.mount(main, html`<div class="page"><div class="page-inner narrow">${EK.titleBlock("Compare", "Compare with what?", doc.study.name)}
          ${options.length ? html`<form class="sub-section" data-submit="go"><div class="field"><label class="field-label" for="cmp-b">B</label><select class="input" id="cmp-b">${options}</select></div>
            <div>${EK.button("Compare", { type: "submit" })}</div></form>` : EK.notice("info", "Nothing else has run yet.")}</div></div>`,
          { go: function () { EK.go("#/compare?a=" + EK.q(a) + "&b=" + EK.q(document.getElementById("cmp-b").value)); } });
        EK.companion.show({ phase: "egg", say: "Pick what to compare with." });
      });
    });
  }

  /** A case's name as the tables say it: its file name without folder or extension ("b-60"). */
  function caseName(name) { return String(name || "").split("/").pop().replace(/\.[A-Za-z0-9]+$/, ""); }
  /** A branch's held-back cases, each with its change (the paired mean of the final check's runs,
      `by_case`), in the goal's direction as the report says it; none for a branch at the starting commit. */
  function caseFigures(c, direction) {
    var rows = c.by_case || [];
    if (!rows.length) return "";
    return html`<table class="changed-table cand-cases type-small"><thead><tr><th>Held-back case</th><th>Change (mean of the paired runs)</th></tr></thead><tbody>
      ${rows.map(function (r) {
        return html`<tr><td class="mono">${caseName(r.name)}</td><td>${r.outcome === "failed" ? "no runs finished" : EK.change(r.change_pct, direction)}</td></tr>`;
      })}</tbody></table>`;
  }
  /** A bake-off's branches side by side (design 5.5): the starting point's column, then one column per
      branch with its mark, its own verdict line verbatim and its 90 % range. Nothing here composes a verdict. */
  function candidatesView(d, w) {
    var cols = [], c, mark = { use: "use", keep: "keep", worse: "worse" };
    var direction = ["higher", "maximize"].indexOf((d.measure || {}).direction) >= 0 ? "higher" : "lower";
    var held = (d.held_back || {}).cases || 0, runs = (d.held_back || {}).runs_per_case;
    cols.push(html`<section class="cand-col"><span class="type-label ink-2">Starting point</span><p class="type-heading">Today’s code</p>
      ${EK.verdictMark("open", 36)}<p class="type-body">What every branch is measured against, on ${EK.plural(held, "held-back case")}${runs ? ", " + EK.plural(runs, "run") + " each" : ""}.</p></section>`);
    for (var i = 0; i < (d.candidates || []).length; i++) {
      c = d.candidates[i];
      cols.push(html`<section class="cand-col"><span class="type-label ink-2">Branch</span><p class="type-heading mono">${c.ref}</p>
        <p class="type-small ink-2 mono">${String(c.commit || "").slice(0, 7)}</p>
        ${EK.verdictMark(mark[c.decision] || "none", 36)}<p class="type-body">${EK.figures(c.line)}</p>
        ${caseFigures(c, direction)}
        ${c.mean_pct != null ? EK.rangeStrip(EK.shownRange({ mean: c.mean_pct, range90: c.range90_pct, ci95: c.ci95_pct }) || [c.mean_pct, null, null], { width: w }) : ""}</section>`);
    }
    return html`<div class="cand-grid" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(${Math.min(w, 240)}px,1fr));gap:24px">${cols}</div>`;
  }

  function renderCandidates(main, run, gen) {
    var slug = run.split("/")[0], id = run.split("/").slice(1).join("/");
    return EK.get(EK.studyPath(slug, "/verdict?run=" + EK.q(id))).then(function (d) {
      if (!EK.isCurrent(gen)) return;
      var back = EK.link("Back to the run", { href: EK.studyHref(slug, id) });
      if (!d.candidates) {
        EK.mount(main, html`<div class="page"><div class="page-inner narrow">${EK.titleBlock("Compare branches", "No branches in this run")}
          ${EK.notice("info", "This run searched; it compared no branches.")}<p>${back}</p></div></div>`);
        return;
      }
      var w = EK.isPhone() ? 300 : 260;
      EK.mount(main, html`<div class="page"><div class="page-inner">${EK.titleBlock("Compare branches · " + EK.plural(d.candidates.length, "branch", "branches"), d.line, d.advice)}
        ${candidatesView(d, w)}
        <p class="type-small ink-2">${d.rule ? "The rule, for each branch: " + d.rule : ""}</p>
        <div class="actions">${back}${EK.link("Home", { href: "#/" })}</div></div></div>`);
      EK.companion.show({ phase: d.decision === "use" ? "butterfly" : "butterfly-dull", say: d.line });
    }, function (err) {
      if (!EK.isCurrent(gen)) return;
      EK.mount(main, html`<div class="page"><div class="page-inner narrow">${EK.titleBlock("Compare branches", "Nothing to compare")}${EK.notice("error", err.message)}<p>${EK.link("Home", { href: "#/" })}</p></div></div>`);
    });
  }

  function render(main, slug, query, gen) {
    if (query.run) return renderCandidates(main, query.run, gen);
    if (!query.a) {
      EK.mount(main, html`<div class="page"><div class="page-inner narrow">${EK.titleBlock("Compare", "Which did better?")}
        ${EK.notice("info", "Pick two studies on Home, under Compare two studies.")}<p>${EK.link("Home", { href: "#/" })}</p></div></div>`);
      return;
    }
    if (!query.b) return picker(main, query.a, gen);
    return EK.get("/api/compare?a=" + EK.q(query.a) + "&b=" + EK.q(query.b)).then(function (d) {
      if (!EK.isCurrent(gen)) return;
      var head = verdictHead(d), phone = EK.isPhone(), w = phone ? 300 : 440;
      var A = d.a, B = d.b, aa = answer(A), ab = answer(B);
      var link = function (s) { return EK.studyHref(s.slug, s.run); };
      var title = function (s, tag) {
        return html`<div><span class="type-label ink-2">${tag}</span><p class="type-heading"><a class="card-link" href="${link(s)}">${s.name}</a></p>
          <p class="type-small ink-2">${s.harness} · ${EK.hours(s.setup.hours)}</p></div>`;
      };
      var range = function (s) { return rangeOf(s, w); };
      var shared = {}, rows = [];
      (A.held || []).forEach(function (h) { shared[h.case] = [h.change_pct, null]; });
      (B.held || []).forEach(function (h) { if (shared[h.case]) shared[h.case][1] = h.change_pct; });
      Object.keys(shared).forEach(function (k) { if (shared[k][1] != null) rows.push([EK.shortCase(k), shared[k][0], shared[k][1]]); });
      var cases = d.same_goal && rows.length ? html`<section class="compare-row" style="grid-template-columns:${phone ? "1fr" : "160px minmax(0,1fr)"}"><h3 class="type-label ink-2">Held-back cases</h3>
        <div>${EK.casePair(rows, { width: phone ? 358 : 1000 })}<p class="type-small ink-2">Same ${EK.plural(rows.length, "held-back case")} on both sides.</p></div></section>`
        : html`${EK.compareRow("Held-back cases", html`<p class="type-small">${EK.plural((A.held || []).length, "case")}</p>`, html`<p class="type-small">${EK.plural((B.held || []).length, "case")}</p>`,
            d.same_goal ? html`<p class="type-small ink-2">No held-back case in common.</p>` : "")}`;
      var setup = function (s) {
        return html`<p class="type-small">${EK.duration(s.setup.time_per_case_s)} a case · ${EK.hours(s.setup.hours)} · ${s.setup.combinations != null ? EK.int(s.setup.combinations) + " combinations" : ""}</p>`;
      };
      EK.mount(main, html`<div class="page"><div class="page-inner">${EK.titleBlock(head[0], head[1], head[2])}
        <div class="compare-head wide-only"><span></span>${title(A, "A")}${title(B, "B")}</div>
        <div class="phone-only">${title(A, "A")}${title(B, "B")}</div>
        ${EK.compareRow("Goal", html`<p class="type-small">${goalText(A.goal)}</p>`, html`<p class="type-small">${goalText(B.goal)}</p>`,
          !d.same_goal ? EK.notice("warning", "Different goals: the numbers do not compare.") : "")}
        ${EK.compareRow("Answer", EK.verdictLine(aa[0], aa[1], aa[2]), EK.verdictLine(ab[0], ab[1], ab[2]))}
        ${EK.compareRow(rangeLabel(A, B), range(A), range(B))}
        ${cases}
        ${EK.compareRow("What changed", changes(A), changes(B))}
        ${EK.compareRow("Set-up", setup(A), setup(B))}
        <div class="actions">${EK.link("Swap A and B", { href: "#/compare?a=" + EK.q(query.b) + "&b=" + EK.q(query.a) })}${EK.link("Home", { href: "#/" })}</div></div></div>`);
      EK.companion.show({ phase: sideKind(A) === "use" || sideKind(B) === "use" ? "butterfly" : "butterfly-dull", say: head[1] + ". " + head[2] });
    }, function (err) {
      if (!EK.isCurrent(gen)) return;
      EK.mount(main, html`<div class="page"><div class="page-inner narrow">${EK.titleBlock("Compare", "Nothing to compare")}${EK.notice("error", err.message)}<p>${EK.link("Home", { href: "#/" })}</p></div></div>`);
    });
  }

  EK.pages.compare = { render: render };
})();
