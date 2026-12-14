/* evolvekit app: the Study page's Trade-off tab (`tradeoffHtml`), of a study whose goal trades two or three measures.
   It draws the served trade-off document (GET …/tradeoff, `S.st.tradeoff`; while the route answers 404 or 409
   `{error, status}`, whose sentence is all the tab says): the curve's sentence and the document's notes, one chart
   (`EK.tradeoffChart`), the table of the points on the curve, those off it on request, and the points without
   full-case data apart. It computes no gain, curve, suggestion or decision (the sentence of the points better than today is the server's): it scales the served numbers, sorts the
   rows and says the served percentages. A point is picked from its row, its card or its dot ("Pick this point", only
   where the server's `can_pick` is true): a panel under the table says the pick's plan (GET …/pick, its words as the
   server says them), takes a role per measure, and launches the check (POST …/pick); a refusal is said in the server's
   sentence. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html;
  var S = (EK.study = EK.study || {});

  var SENTENCE = "Each point is a combination no other beats on every measure. Moving along it trades one measure for another.";
  var SEARCHING = "The search is running again; this is the trade-off as its last search ended.";
  var READING = "Reading the trade-off of this run.";
  var APART = 20;

  /** What the person chose on the tab: `axes` ([x, y] of three measures), `sort` ({kpi, best}), `off` (the points
      off the curve shown), `partial` (every point without full-case data shown). */
  function ui() { return S.st.tradeoffUi || (S.st.tradeoffUi = {}); }
  function measures(d) { return ((d.goal || {}).measures || []).filter(function (m) { return m && m.kpi; }); }
  function saysOf(m) { return m.says || m.kpi; }
  /** Every measure the points carry a gain of, `{kpi, says}`: the goal's first, in its order, then each other the study
      keeps (design 8.1: the table shows and sorts by any of them), named as the harness labels it (`S.st.h.kpis`), else as
      the document's levels say it; its key only where neither names it. */
  function columns(d) {
    var out = measures(d).slice(), seen = {}, levels = {}, labels = (S.st.h || {}).kpis || {};
    out.forEach(function (m) { seen[m.kpi] = true; });
    (((d.goal || {}).levels) || []).forEach(function (v) { if (v && v.kpi && v.says) levels[v.kpi] = v.says; });
    (d.points || []).forEach(function (p) {
      Object.keys((p && p.gain_pct) || {}).forEach(function (k) {
        if (seen[k]) return;
        seen[k] = true;
        out.push({ kpi: k, says: (labels[k] || {}).label || levels[k] || k });
      });
    });
    return out;
  }
  /** The measures the points carry that the goal does not trade (`columns` less `measures`): shown, not traded. */
  function shownOnly(d) {
    var traded = measures(d).map(function (m) { return m.kpi; });
    return columns(d).filter(function (m) { return traded.indexOf(m.kpi) < 0; });
  }
  /** Measures' names inside a sentence ("Waiting time" is "waiting time", "CO2 share" stays): "a", "a and b", "a, b and c". */
  function listed(list) {
    var names = list.map(function (m) { return saysOf(m).replace(/^[A-Z][^A-Z\s]*(?=\s|$)/, function (w) { return w.toLowerCase(); }); });
    return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  }
  function gainOf(p, kpi) { var v = (p.gain_pct || {})[kpi]; return typeof v === "number" && isFinite(v) ? v : null; }
  function startOf(d) { return (d.start || {}).id; }
  function pointOf(d, id) { return (d.points || []).filter(function (p) { return p.id === id; })[0]; }

  /** The two measures on the axes and the one that is the dots' colour: the switch's pair, else the first two. */
  function axesOf(d) {
    var keys = measures(d).map(function (m) { return m.kpi; }), pair = ui().axes;
    if (!pair || pair.length !== 2 || pair[0] === pair[1] || keys.indexOf(pair[0]) < 0 || keys.indexOf(pair[1]) < 0) pair = keys.slice(0, 2);
    return { x: pair[0], y: pair[1], colour: keys.filter(function (k) { return pair.indexOf(k) < 0; })[0] || null };
  }
  /** The picks of this run, by the id of their point, in the server's words: "pick 2: Use", "pick 3" before its check. */
  function picksOf(d) {
    var out = {}, run = (d.served || {}).run;
    (((d.picks || {}).used) || []).forEach(function (u) {
      if (!u || (run && u.run !== run)) return;
      (out[u.id] = out[u.id] || []).push("pick " + (u.ordinal || u.n) + (u.decision ? ": " + EK.capital(u.decision) : ""));
    });
    return out;
  }
  /** How a combination's row names its checked pick (`checked`, the decision the combinations document gives it): "pick
      2", the place the server gives the latest finished pick of this run of it (`picks.used`, by `n`), when that pick's
      decision is the row's; "pick" where the served trade-off cannot name it (none is served, as while the run searches
      again; a sentence; no such entry) and the goal trades measures, whose checks are picks; "" otherwise ("final
      check"), and on a study that trades no measures. */
  function pickNameOf(id, checked) {
    var d = S.st && S.st.tradeoff, best = null;
    if (!checked) return "";
    var unnamed = (S.goalOf() || {}).tradeoff ? "pick" : "";
    if (!d || d.error) return unnamed;
    var run = (d.served || {}).run || S.st.run;
    (((d.picks || {}).used) || []).forEach(function (u) {
      if (u && u.id === id && u.run === run && u.decision && (!best || u.n > best.n)) best = u;
    });
    return best && best.decision === checked ? "pick " + (best.ordinal || best.n) : unnamed;
  }
  /** Whether a point is offered to pick: the server says a point of this run can be picked now (`can_pick`), and this one
      has full-case data, broke no limit, has a gain of every measure and is not the starting point. Off the curve too:
      the server takes it. */
  function pickable(d, p) {
    return d.can_pick === true && !!p && p.full_data === true && !p.broke && p.id !== startOf(d) &&
      measures(d).every(function (m) { return gainOf(p, m.kpi) != null; });
  }
  function pickButton(d, p) {
    return pickable(d, p) ? EK.button("Pick this point", { kind: "secondary", size: "s", act: "tradeoff-pick", arg: p.id,
      label: "Pick this point, combination " + nameOf(d, p) }) : "";
  }
  function suggestedOf(d) {
    var out = {};
    (d.suggested || []).forEach(function (s) { if (s && s.why) (out[s.id] = out[s.id] || []).push(s.why); });
    return out;
  }
  /** "Starting point", or the combination's number in the table (its id where the table has none). */
  function nameOf(d, p) { return p.id === startOf(d) ? "Starting point" : p.n != null ? String(p.n) : String(p.id); }
  /** The settings in which a point differs from the starting point: "Depth: 3 · Mode: y"; "–" where none does. */
  function differs(d, p) {
    var start = pointOf(d, startOf(d)), base = start && start.settings, own = p.settings || {};
    if (p.id === startOf(d)) return "–";
    var keys = Object.keys(own).filter(function (k) { return !base || JSON.stringify(own[k]) !== JSON.stringify(base[k]); });
    return keys.length ? keys.map(function (k) { return S.labelOf(k) + ": " + EK.value(own[k]); }).join(" · ") : "–";
  }
  /** What else is said of a point: why it is suggested; off the curve, the limit it breaks or what beats it. */
  function noteOf(d, p, suggested) {
    var said = (suggested[p.id] || []).slice();
    if (p.beats_start && (d.better || {}).row) said.push(d.better.row);
    if (p.full_data && !p.on_curve) {
      var by = p.beaten_by != null ? pointOf(d, p.beaten_by) || { id: p.beaten_by } : null;
      said.push(p.broke ? String(p.broke) : by ? "beaten by " + (by.id === startOf(d) ? "the starting point" : "combination " + nameOf(d, by)) : "off the curve");
    }
    return said.join(" · ");
  }

  // ------------------------------------------------------------------ the tab
  function tradeoffHtml() {
    var d = S.st.tradeoff;
    if (!d) return S.slot("view", html`${goalChoice(null)}${empty(READING)}`);
    if (d.error) return S.slot("view", html`${goalChoice(null)}${empty(d.error)}`);
    return html`${S.slot("tradeoff-head", head(d))}${S.slot("tradeoff-chart", chart(d))}${S.slot("tradeoff-table", table(d))}${S.slot("tradeoff-pick", pickPanel(d))}`;
  }
  function empty(sentence) { return html`<div class="plot-empty"><p class="type-body">${sentence}</p></div>`; }
  /** The goal the curve is drawn under: the study's own, or a re-rank of the run (`others`); none without re-ranks. */
  function goalChoice(d) {
    var others = (d ? d.others : S.st.tradeoffOthers) || [], chosen = d ? (d.served || {}).goal || "" : S.st.tradeoffGoal || "";
    if (!others.length && !chosen) return "";
    var options = [{ goal: "", says: "the study’s own" }].concat(others);
    return html`<label class="tc-goal type-small"><span>Goal</span><select class="input" data-change="tradeoff-goal">${options.map(function (o) {
      return html`<option${EK.attrs({ value: o.goal, selected: o.goal === chosen })}>${o.says || o.goal}</option>`;
    })}</select></label>`;
  }
  /** The document's note on how the curve is drawn (`tradeoff.CURVE_NOTE`): behind an (i), not in the list. */
  var CURVE_NOTE = /^A combination is left off the curve only when /;
  function head(d) {
    var all = (d.notes || []).filter(Boolean), notes = all.filter(function (n) { return !CURVE_NOTE.test(n); });
    var curve = all.filter(function (n) { return CURVE_NOTE.test(n); })[0];
    return html`<p class="type-body tc-sentence">${SENTENCE}</p>
      ${(d.better || {}).says ? html`<p class="type-body tc-better">${d.better.says}</p>` : ""}
      ${notes.length ? html`<ul class="tc-notes type-small ink-2">${notes.map(function (n) { return html`<li>${n}</li>`; })}</ul>` : ""}
      ${curve ? html`<p class="type-small ink-2 tc-how">How the curve is drawn ${S.openNote("curve-drawn", "How the curve is drawn", curve)}</p>` : ""}
      ${(d.served || {}).searching ? EK.notice("info", SEARCHING) : ""}
      ${goalChoice(d)}
      ${(d.served || {}).goal && d.why_not ? html`<p class="type-small ink-2 tc-why">${d.why_not}</p>` : ""}`;
  }
  /** The switch of three measures (the three pairs on the axes), the chart and what its signs are. */
  function chart(d) {
    var keys = measures(d);
    if (keys.length < 2) return "";
    var a = axesOf(d), drawn = EK.tradeoffChart(d, { W: S.viewWidth(), phone: EK.isPhone(), x: a.x, y: a.y, colour: a.colour, marked: null });
    S.plotPoints.push({ el: "tradeoff", points: drawn.points, card: dotCard, actions: dotActs, hint: "Click to keep it open" });
    var pairs = keys.length < 3 ? [] : [[0, 1], [0, 2], [1, 2]].map(function (ij) { return [keys[ij[0]], keys[ij[1]]]; });
    var axes = pairs.length ? html`<div class="actions tc-axes" role="group" aria-label="The measures across and up">${pairs.map(function (p) {
      var on = p[0].kpi === a.x && p[1].kpi === a.y;
      return EK.button(saysOf(p[0]) + " and " + saysOf(p[1]), { kind: on ? "primary" : "secondary", size: "s", act: "tradeoff-axes", arg: p[0].kpi, arg2: p[1].kpi,
        attrs: { "aria-pressed": on ? "true" : "false" } });
    })}</div>` : "";
    return html`${axes}<div class="tc-chart">${EK.raw(drawn.svg)}</div>${EK.raw(drawn.legend)}`;
  }
  /** A dot's card: its name and round; each measure's value, its gain against the starting point and its noise; what
      else is said of it. */
  function dotCard(dot) {
    var d = S.st.tradeoff || {}, p = pointOf(d, dot.id) || { id: dot.id }, start = p.id === startOf(d);
    var values = start && d.start && d.start.values ? d.start.values : p.values || {};
    var head = start ? "Starting point" : "Combination " + nameOf(d, p) + (p.round != null ? " · round " + p.round : "");
    var said = columns(d).map(function (m) {
      var v = values[m.kpi], noise = (p.noise_pct || {})[m.kpi], unit = m.compared === "absolute" && m.unit && m.unit !== "%" ? " " + m.unit : "";
      var range = typeof noise === "number" && isFinite(noise) ? " ± " + Math.abs(noise).toFixed(1) + " %" : "";
      return EK.capital(saysOf(m)) + " " + (v == null ? "–" : EK.value(v) + unit) + " (" + EK.gainWords(gainOf(p, m.kpi)) + range + ")";
    }).join(" · ");
    var more = [noteOf(d, p, suggestedOf(d))].concat(picksOf(d)[p.id] || []).filter(Boolean).join(" · ");
    return [head, said, more];
  }
  /** On a card that stays: its combination in full, where the table has it. */
  function dotActs(dot) {
    var d = S.st.tradeoff || {}, p = pointOf(d, dot.id) || {}, pick = pickButton(d, p);
    var details = p.n != null ? EK.button("Details", { kind: "quiet", size: "s", act: "details", arg: dot.id }) : "";
    return pick || details ? html`<span class="actions">${pick}${details}</span>` : "";
  }

  // ------------------------------------------------------------------ the table
  function sortOf(d) {
    var keys = columns(d).map(function (m) { return m.kpi; }), s = ui().sort;
    return s && keys.indexOf(s.kpi) >= 0 ? s : { kpi: axesOf(d).x || keys[0], best: true };
  }
  /** The rows by the measure sorted on, the best first (or last); a point without its figure after the others. */
  function sorted(list, s) {
    return list.map(function (p, i) { return [p, i]; }).sort(function (a, b) {
      var x = gainOf(a[0], s.kpi), y = gainOf(b[0], s.kpi);
      if (x == null || y == null) return (x == null ? 1 : 0) - (y == null ? 1 : 0) || a[1] - b[1];
      return (s.best ? y - x : x - y) || a[1] - b[1];
    }).map(function (pi) { return pi[0]; });
  }
  function numberCell(d, p) {
    var name = nameOf(d, p);
    if (p.n == null) return name;
    return EK.link(name, { href: S.linkTo({ view: "combinations", n: p.n }), cls: "in-line",
      attrs: { "data-act": "tradeoff-row", "data-arg": p.id, "aria-label": "Open " + (p.id === startOf(d) ? "the starting point" : "combination " + p.n) + " in Combinations" } });
  }
  /** The table of the points, or on a phone a card each (app spec 6.11: nothing there scrolls sideways). */
  function table(d) {
    var all = (d.points || []).filter(function (p) { return p && p.id != null; }), s = sortOf(d), keys = columns(d), phone = EK.isPhone();
    var on = all.filter(function (p) { return p.full_data && p.on_curve; }), off = all.filter(function (p) { return p.full_data && !p.on_curve; });
    var rows = sorted(on, s).concat(ui().off ? sorted(off, s) : []), suggested = suggestedOf(d), picked = picksOf(d);
    var toggle = off.length ? EK.button(ui().off ? "Hide the points off the curve" : "Show the points off the curve (" + off.length + ")", { kind: "secondary", size: "s", act: "tradeoff-off",
      attrs: { "aria-expanded": ui().off ? "true" : "false" } }) : "";
    // Why no point can be picked, once, above the table (of a re-ranked document it stands above the chart).
    var why = d.can_pick !== true && d.why_not && !(d.served || {}).goal ? html`<p class="type-small ink-2 tc-why">${d.why_not}</p>` : "";
    // Which measures the curve trades, where the points carry others too (design 8.1: shown, sortable, not traded).
    var others = shownOnly(d), traded = others.length ? " The curve is on " + listed(measures(d)) + "; " + listed(others) + (others.length > 1 ? " are" : " is") + " shown, not traded." : "";
    var intro = html`${why}<p class="type-small ink-2">Each measure in % against the starting point, + when better, as the search found it (not checked).${traded}</p>`;
    function arrow(m) { return s.kpi === m.kpi ? (s.best ? " ↓" : " ↑") : ""; }
    if (phone) {
      var sorts = html`<div class="actions tc-sort" role="group" aria-label="Sort by">${keys.map(function (m) {
        return EK.button(EK.capital(saysOf(m)) + arrow(m), { kind: s.kpi === m.kpi ? "primary" : "secondary", size: "s", act: "tradeoff-sort", arg: m.kpi,
          attrs: { "aria-pressed": s.kpi === m.kpi ? "true" : "false" } });
      })}</div>`;
      var cards = rows.map(function (p) {
        var top = [html`<b>${numberCell(d, p)}</b>`, p.round != null ? "round " + p.round : "", (picked[p.id] || []).join(" · ")].filter(function (x) { return String(x); });
        var note = noteOf(d, p, suggested), pick = pickButton(d, p);
        return html`<li${EK.attrs({ class: "tc-card" + (p.on_curve ? "" : " is-off") })}><p class="tc-card-top">${EK.join(top, " · ")}</p>
          <ul class="tc-gains">${keys.map(function (m) { return html`<li>${EK.capital(saysOf(m))} <span class="num">${EK.gainWords(gainOf(p, m.kpi))}</span></li>`; })}</ul>
          <p class="type-small ink-2">${differs(d, p)}</p>${note ? html`<p class="type-small">${note}</p>` : ""}${pick ? html`<div class="actions">${pick}</div>` : ""}</li>`;
      });
      return html`${intro}${sorts}<ul class="tc-cards">${cards.length ? cards : html`<li class="type-small">No point is on the curve.</li>`}</ul>
        ${toggle ? html`<div class="actions">${toggle}</div>` : ""}${apart(d, all, true)}`;
    }
    var heads = keys.map(function (m) {
      var it = s.kpi === m.kpi, way = it ? (s.best ? "descending" : "ascending") : null;
      return html`<th scope="col"${EK.attrs({ "aria-sort": way })}><button type="button" class="th-sort" data-act="tradeoff-sort" data-arg="${m.kpi}">${EK.capital(saysOf(m))}${arrow(m)}</button></th>`;
    });
    var body = rows.map(function (p) {
      return html`<tr${EK.attrs({ class: p.on_curve ? null : "is-off" })}><th scope="row">${numberCell(d, p)}</th><td>${p.round != null ? p.round : "–"}</td>
        <td class="tc-settings">${differs(d, p)}</td>${keys.map(function (m) { return html`<td class="num">${EK.gainWords(gainOf(p, m.kpi))}</td>`; })}
        <td>${noteOf(d, p, suggested) || "–"}</td><td>${pickedCell(d, p, picked)}</td></tr>`;
    });
    return html`${intro}
      <div class="tc-scroll"><table class="tc-table"><thead><tr><th scope="col">No.</th><th scope="col">Round</th><th scope="col">Differs from the starting point</th>${heads}<th scope="col">Note</th><th scope="col">Picked</th></tr></thead>
      <tbody>${body.length ? body : html`<tr><td colspan="${keys.length + 5}">No point is on the curve.</td></tr>`}</tbody></table></div>
      ${toggle ? html`<div class="actions">${toggle}</div>` : ""}${apart(d, all, false)}`;
  }
  /** A row's Picked cell: this run's picks of it, in the server's words, and "Pick this point" where it can be picked. */
  function pickedCell(d, p, picked) {
    var said = (picked[p.id] || []).join(" · "), pick = pickButton(d, p);
    return pick ? html`${said ? html`<span class="tc-picked">${said}</span>` : ""}${pick}` : said || "–";
  }
  /** The points without full-case data, apart: their cases or time limit were others, so they are not compared; on a
      phone a card each. */
  function apart(d, all, phone) {
    var rest = all.filter(function (p) { return !p.full_data; });
    if (!rest.length) return "";
    var shown = ui().partial ? rest : rest.slice(0, APART);
    var list = phone ? html`<ul class="tc-cards">${shown.map(function (p) {
      return html`<li class="tc-card"><p class="tc-card-top"><b>${numberCell(d, p)}</b>${p.round != null ? " · round " + p.round : ""}</p><p class="type-small ink-2">${differs(d, p)}</p></li>`;
    })}</ul>` : html`<div class="tc-scroll"><table class="tc-apart"><thead><tr><th scope="col">No.</th><th scope="col">Round</th><th scope="col">Differs from the starting point</th></tr></thead>
      <tbody>${shown.map(function (p) { return html`<tr><th scope="row">${numberCell(d, p)}</th><td>${p.round != null ? p.round : "–"}</td><td class="tc-settings">${differs(d, p)}</td></tr>`; })}</tbody></table></div>`;
    return html`<h3 class="type-heading tc-apart-head">Without full-case data</h3>
      <p class="type-small ink-2">${EK.plural(rest.length, "combination")} ran on other cases or with another time limit, so ${rest.length === 1 ? "it is" : "they are"} not compared.</p>
      ${list}
      ${rest.length > shown.length ? html`<p>${EK.link("Show all " + rest.length, { act: "tradeoff-partial" })}</p>` : ""}`;
  }

  // ------------------------------------------------------------------ picking a point
  /** The roles a person gives a measure, as the plan's `roles` name them. */
  var ROLES = [["must_gain", "must improve"], ["may_lose", "may worsen by up to"], ["report", "only shown"]];
  /** The pick being asked for on the tab: `{id, run, plan, roles: {kpi: {role, text}}, error}`; null when none is. */
  function asking() { return S.st.tradeoffPick || null; }
  /** What a role of the plan may lose, as a person types it: "3 %" of the starting point's value, else a number in the
      measure's own units; "" for any other role. */
  function loseText(role) {
    if (!role || role.role !== "may_lose" || typeof role.value !== "number" || !isFinite(role.value)) return "";
    return role.relative ? +(100 * role.value).toPrecision(10) + " %" : String(+role.value.toPrecision(10));
  }
  /** The roles as the person changed them from the plan's, as `POST …/pick` takes them: a role as it was planned is no
      change, and is left to the server. */
  function edits(plan, roles) {
    var out = { gain: [], may_lose: {}, report: [] };
    (plan.measures || []).forEach(function (m) {
      var planned = (plan.roles || {})[m.kpi] || {}, now = roles[m.kpi] || {};
      if (now.role === planned.role && (now.role !== "may_lose" || now.text === loseText(planned))) return;
      if (now.role === "must_gain") out.gain.push(m.kpi);
      else if (now.role === "may_lose") out.may_lose[m.kpi] = now.text;
      else if (now.role === "report") out.report.push(m.kpi);
    });
    return out;
  }
  /** A refusal in the server's sentence, as it is; what never reached it in a sentence of the page's. */
  function sentenceOf(err) {
    return err instanceof EK.ApiError && err.message ? String(err.message) : "The app could not be reached just now; try again.";
  }
  /** The panel under the table: the pick's place among the study's picks and the point, the plan's notes as the server
      words them, a role per measure (the plan's, to change), and the check. While the plan is read, one sentence; a
      refusal, its sentence. */
  function pickPanel(d) {
    var at = asking();
    if (!at || at.run !== ((d.served || {}).run || S.st.run)) return "";
    var p = pointOf(d, at.id) || { id: at.id }, name = "combination " + nameOf(d, p), plan = at.plan;
    var error = at.error ? EK.notice("error", at.error) : "";
    var close = EK.button(plan ? "Cancel" : "Close", { kind: "secondary", act: "tradeoff-pick-close" });
    if (!plan) {
      return html`<section class="tc-pick" aria-labelledby="tc-pick-head"><h3 class="type-heading" id="tc-pick-head" tabindex="-1">Pick ${name}</h3>
        ${error || html`<p class="type-small ink-2">Reading what a pick of ${name} would check.</p>`}<div class="actions">${close}</div></section>`;
    }
    var said = plan.pick || {}, fixed = !!said.finishes;
    var place = said.ordinal != null && said.allowed != null ? "Pick " + said.ordinal + " of " + said.allowed + ": " + name : "Pick " + name;
    var lines = (plan.measures || []).map(function (m) {
      var r = at.roles[m.kpi] || {}, says = m.says || m.kpi;
      var choose = html`<select class="input"${EK.attrs({ id: "tc-role-" + m.kpi, "data-change": "tradeoff-role", "data-arg": m.kpi, disabled: fixed,
        "aria-label": "What the check asks of " + says })}>${ROLES.map(function (o) {
        return html`<option${EK.attrs({ value: o[0], selected: r.role === o[0] })}>${o[1]}</option>`;
      })}</select>`;
      var lose = r.role === "may_lose" ? html`<input type="text" class="input tc-lose"${EK.attrs({ id: "tc-lose-" + m.kpi, "data-input": "tradeoff-lose", "data-arg": m.kpi,
        value: r.text || "", placeholder: "3 %", disabled: fixed, autocomplete: "off", "aria-label": "How much " + says + " may worsen by" })}>${
        m.unit && m.unit !== "%" ? html`<span class="type-small ink-2">% or ${m.unit}</span>` : ""}` : "";
      return html`<li class="tc-role"><span class="tc-role-name">${EK.capital(says)} <span class="type-small ink-2"><span class="num">${EK.gainWords(gainOf(plan, m.kpi))}</span> in the search</span></span>
        <span class="tc-role-ask">${choose}${lose}</span></li>`;
    });
    // The measures the points carry that the plan does not list: no part of the check.
    var judged = (plan.measures || []).map(function (m) { return m.kpi; });
    var outside = columns(d).filter(function (m) { return judged.indexOf(m.kpi) < 0; });
    var only = outside.length ? "The check judges only these measures; " + listed(outside) + (outside.length > 1 ? " are" : " is") + " not part of it." : "";
    var notes = (plan.notes || []).filter(Boolean).concat(plan.reread_of != null && !fixed ? ["its answer is read from the runs of pick " + plan.reread_of + "; nothing new is run"] : []);
    var check = d.can_pick === true || fixed ? EK.button("Check this pick on the held-back cases", { act: "tradeoff-check" }) : "";
    return html`<section class="tc-pick" aria-labelledby="tc-pick-head"><h3 class="type-heading" id="tc-pick-head" tabindex="-1">${place}</h3>
      ${fixed ? html`<p class="type-small">Its check was not finished: it goes on with the roles it started with.</p>` : ""}
      <ul class="tc-roles">${lines}</ul>
      ${only ? html`<p class="type-small ink-2">${only}</p>` : ""}
      ${fixed ? "" : html`<p class="type-small ink-2">A measure may worsen by a share of the starting point’s value (“3 %”) or an amount in its own units (“0.5”).</p>`}
      ${notes.length ? html`<ul class="tc-notes type-small ink-2">${notes.map(function (n) { return html`<li>${n}</li>`; })}</ul>` : ""}
      ${error}<div class="actions">${check}${close}</div></section>`;
  }
  /** Ask the server what a pick of the point would check (`GET …/pick`), in the panel; a refusal is said in its sentence,
      and the trade-off is read again, which is what changed. */
  function openPick(id) {
    var st = S.st, d = st.tradeoff || {}, run = (d.served || {}).run || st.run;
    var at = st.tradeoffPick = { id: id, run: run, plan: null, roles: null, error: null };
    again();
    toPanel();
    return EK.get(EK.studyPath(st.slug, "/pick?run=" + EK.q(run) + "&id=" + EK.q(id))).then(function (plan) {
      if (S.st !== st || st.tradeoffPick !== at) return;
      at.plan = plan || {};
      at.roles = {};
      (at.plan.measures || []).forEach(function (m) {
        var r = (at.plan.roles || {})[m.kpi] || {};
        at.roles[m.kpi] = { role: r.role || "", text: loseText(r) };
      });
      again();
    }, function (err) {
      if (S.st !== st || st.tradeoffPick !== at) return;
      at.error = sentenceOf(err);
      again();
      return S.loadTradeoff();
    });
  }
  /** Launch the check of the pick (`POST …/pick`: the roles changed from the plan's, none for a pick that finishes one),
      then the page goes on as after a final check is launched; a refusal stays in the panel, the trade-off read again. */
  function sendPick() {
    var st = S.st, at = asking();
    if (!at || !at.plan || at.sending) return;
    var said = at.plan.pick || {}, body = { run: at.run, id: at.id };
    if (!said.finishes) Object.assign(body, edits(at.plan, at.roles || {}));
    at.sending = true;
    return EK.post(EK.studyPath(st.slug, "/pick"), body).then(function () {
      at.sending = false;
      if (S.st !== st) return;
      st.tradeoffPick = null;
      EK.toast("done", said.ordinal != null && said.allowed != null ? "The check of pick " + said.ordinal + " of " + said.allowed + " started" : "The check of the pick started");
      EK.rerender();
    }, function (err) {
      at.sending = false;
      if (S.st !== st || st.tradeoffPick !== at) return;
      at.error = sentenceOf(err);
      again();
      return S.loadTradeoff();
    });
  }
  /** The panel's heading takes the focus, so that what was opened is read. */
  function toPanel() {
    var head = document.getElementById("tc-pick-head");
    if (head) { head.focus({ preventScroll: true }); head.scrollIntoView({ block: "nearest" }); }
  }

  // ------------------------------------------------------------------ what is pressed
  function again() { S.st.lastPlot = ""; S.drawView(); }
  function tradeoffActs() {
    return {
      "tradeoff-goal": function (el) { S.st.tradeoffGoal = el.value || ""; S.loadTradeoff(); },
      "tradeoff-axes": function (el) { ui().axes = [el.getAttribute("data-arg"), el.getAttribute("data-arg2")]; again(); },
      "tradeoff-sort": function (el) {
        var d = S.st.tradeoff || {}, kpi = el.getAttribute("data-arg"), s = sortOf(d);
        ui().sort = { kpi: kpi, best: s.kpi === kpi ? !s.best : true };
        again();
        var m = columns(d).filter(function (x) { return x.kpi === kpi; })[0];
        S.sayTable("Sorted by " + (m ? saysOf(m) : kpi) + (ui().sort.best ? ", the best first" : ", the best last"));
      },
      "tradeoff-off": function () { ui().off = !ui().off; again(); },
      "tradeoff-partial": function () { ui().partial = true; again(); },
      "tradeoff-row": function (el) { var id = el.getAttribute("data-arg"); S.showView("combinations", null, el); S.comboDrawer(id); },
      "tradeoff-pick": function (el) { return openPick(el.getAttribute("data-arg")); },
      "tradeoff-role": function (el) {
        var at = asking(), kpi = el.getAttribute("data-arg");
        if (!at || !at.roles || !at.roles[kpi]) return;
        at.roles[kpi].role = el.value;  // what it may lose stays, should it be asked again
        again();
      },
      "tradeoff-lose": function (el) {  // as it is typed: no redraw, which would take the focus away
        var at = asking(), kpi = el.getAttribute("data-arg");
        if (at && at.roles && at.roles[kpi]) at.roles[kpi].text = el.value;
      },
      "tradeoff-check": function () { return sendPick(); },
      "tradeoff-pick-close": function () { S.st.tradeoffPick = null; again(); }
    };
  }

  Object.assign(S, { tradeoffHtml: tradeoffHtml, tradeoffActs: tradeoffActs, pickNameOf: pickNameOf });
})();
