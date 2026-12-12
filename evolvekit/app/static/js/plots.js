/* evolvekit app: the Study page's plots, drawn from GET …/tries.
   bestChart   every combination by when it finished and its % change vs the starting point, on the
               timeline's seconds; the best-so-far line (full looks only); rings for what runs now;
               the final check's place and, once it decided, what it found, its family; those that are picked.
   chartLegend what the signs on it are.
   casesView   a row per study case, a dot per try, the tally of wins.
   settingsPanel  one panel per tuned setting: the value tried across, the
               result up; the band of good values; today's value dashed.
   tradeoffChart  the Trade-off tab's chart, from GET …/tradeoff: two measures' served gains, the curve, the
               starting point, the suggested points and the picks; a third measure as the dots' colour.
   Each returns {svg, points}: points are the dots, in the SVG's own
   coordinates, for hover cards, taps and the keyboard. */
(function () {
  "use strict";
  var EK = window.EK;
  function f(x) { return (Math.round(x * 10) / 10).toString(); }
  function esc(s) { return EK.esc(s); }

  var sharedPrefix = "";
  /** Tell the short names which cases they are among: a prefix all of them share is left out. */
  EK.caseNames = function (names) {
    var list = (names || []).map(function (n) { return String(n).replace(/\.[A-Za-z0-9]+$/, ""); });
    sharedPrefix = "";
    if (list.length < 2) return;
    var p = list[0];
    list.forEach(function (n) { while (p && n.indexOf(p) !== 0) p = p.slice(0, -1); });
    var cut = Math.max(p.lastIndexOf("-"), p.lastIndexOf("_"), p.lastIndexOf("."), p.lastIndexOf(" "));
    sharedPrefix = cut >= 0 ? p.slice(0, cut + 1) : "";
  };
  /** A case's short name (t01, 03): its first word, or what is left after the shared prefix. */
  EK.shortCase = function (name) {
    var n = String(name).replace(/\.[A-Za-z0-9]+$/, "");
    if (sharedPrefix && n.indexOf(sharedPrefix) === 0 && n.length > sharedPrefix.length) n = n.slice(sharedPrefix.length);
    var first = n.split(/[-_.\s]/)[0];
    return first.length >= 1 && first.length <= 6 ? first : n.slice(0, 6);
  };
  EK.caseLabel = function (name, phone) { return phone ? EK.shortCase(name) : String(name).length > 22 ? String(name).slice(0, 21) + "…" : String(name); };

  function lineage(byId, id, base) {
    var out = [], seen = {};
    while (id && byId[id] && !seen[id]) { out.push(byId[id]); seen[id] = 1; id = byId[id].parent; }
    if (base && byId[base] && !seen[base]) out.push(byId[base]);
    return out;
  }

  /** The values the chart's axis reaches from and to: all that must be seen (`must`), and the dots about it, so that the
      way from today to the best stays readable: a dot further off is an arrow at the edge. */
  function reachOf(must, values) {
    var low = Math.min.apply(null, must), high = Math.max.apply(null, must), room = high > low ? Math.max(0.5, (high - low) * 1.25) : 2;
    return [Math.max(low - room, Math.min.apply(null, values.concat(low))), Math.min(high + room, Math.max.apply(null, values.concat(high)))];
  }
  /** The step between the lines of an axis that long, for at most `lines` of them. */
  function stepOf(length, lines) {
    var steps = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000];
    return steps.filter(function (s) { return length / s <= lines; })[0] || length;
  }
  function label(x, y, text, cls, anchor) { return '<text class="' + cls + '" x="' + f(x) + '" y="' + f(y) + '"' + (anchor ? ' text-anchor="' + anchor + '"' : "") + ">" + esc(text) + "</text>"; }
  /** The ring about a combination that is picked, the same in every plot. */
  function ringed(x, y) { return '<circle class="pick-dot" cx="' + f(x) + '" cy="' + f(y) + '" r="4.5"/><circle class="pick-ring" cx="' + f(x) + '" cy="' + f(y) + '" r="10"/>'; }
  /** The mark of the combination the final check checked, in Settings and Cases as in the chart; the accent on *use* alone. */
  function checkedMark(x, y, use) { return '<circle class="bc-mark' + (use ? " is-use" : "") + '" cx="' + f(x) + '" cy="' + f(y) + '" r="5.5"/>'; }
  function cross(x, y) { return '<path class="bc-cross" d="M' + f(x - 3.5) + " " + f(y - 3.5) + 'l7 7m0-7l-7 7"/>'; }

  /** BestChart: every combination by when its last run finished (the timeline's active seconds) and by its one figure
      (`EK.changeOf`: the change against the starting point on the cases it learned from), with the best so far as a line.
      d is the digest (GET …/tries), each combination as its row says (`EK.study.triesNow`). o: {W, H, phone, segments (the status document's `timeline`), now_s, eta, steps
      (`best.steps`; the digest's `best_line` without them), live, last_s, started, ended (the labels at the axis' ends), bestWords
      (at the end of the line), picks (the ids of those that are ringed), family (draw the checked one's), checked ({id, n}: the combination the final check checked), use (the
      verdict says use: the accent), found (the label under the checked one), near ({floor, words}: the band of the close
      ones), check ({mean, range: [low, high], words}: what the final check found), decided (it has)}.
      Live it has a *now* edge, the time to come hatched, the check's place and the end's band. A run that is silent
      (`last_s`: its last report) is frozen there, as on the timeline: the line and what runs end there, no rings, the time
      from there to now hatched, no number and no name on what has not run. */
  EK.bestChart = function (d, o) {
    var W = o.W, H = o.H, phone = !!o.phone, live = !!o.live, eta = o.eta || {}, l = phone ? 40 : 48, r = phone ? 8 : 16, top = phone ? 20 : 22, base = H - 30;
    var combos = (d.combinations || []).filter(function (c) { return !c.base; }), byId = {};
    (d.combinations || []).forEach(function (c) { byId[c.id] = c; });
    // A run whose events do not say the seconds is drawn to the digest's hours, without a timeline.
    var sec = !combos.length || combos.some(function (c) { return c.end_s != null; }), silent = live && sec && o.last_s != null;
    var segments = sec ? (o.segments || []).filter(function (s) { return live || s.state !== "planned"; }) : [];
    var rounds = segments.filter(function (s) { return !s.check; }), check = segments.filter(function (s) { return s.check; })[0];
    var now = live ? (sec ? o.now_s : d.now_h) : null, steps = sec ? o.steps || (d.best_line || []).map(function (p) { return { s: p.s, pct: p.change_pct }; }) : [];
    steps = steps.filter(function (p) { return p.s != null && p.pct != null; });
    function said(c) { return sec ? c.end_s : c.end_h; }
    var end = Math.max.apply(null, segments.map(function (s) { return s.end_s; }).concat(sec ? [eta.to_s, eta.at_s] : [], [now], combos.map(said)).filter(function (v) { return v > 0; }).concat(1e-9));
    function X(t) { return l + t / end * (W - l - r); }
    var starts = rounds.length ? rounds : (d.rounds || []).map(function (rd, i, all) {
      var key = sec ? "start_s" : "start_h", next = all[i + 1];
      return { round: rd.round, start_s: rd[key], end_s: next ? next[key] : end, state: "done" };
    });
    /** When a combination finished; one whose events do not say, in the middle of its round, else as far along as its hours are. */
    function time(c) {
      var own = said(c), s = own == null ? starts.filter(function (x) { return x.round === c.round && x.start_s != null && x.end_s != null; })[0] : null;
      return own != null ? own : s ? (s.start_s + s.end_s) / 2 : c.end_h != null && d.end_h > 0 ? Math.min(1, c.end_h / d.end_h) * end : null;
    }
    // One that is still being tried has no figure: what runs is a ring.
    var placed = combos.filter(function (c) { return !c.running && time(c) != null; });

    var chk = o.check && check ? o.check : null, marked = o.checked && byId[o.checked.id];
    var must = [0].concat(steps.map(function (p) { return p.pct; }), chk ? [chk.mean].concat(chk.range || []) : [], o.near ? [o.near.floor] : [],
      marked && EK.changeOf(marked) != null ? [EK.changeOf(marked)] : []);
    function shows(c) { return !c.failed && EK.changeOf(c) != null; }
    var reach = reachOf(must, placed.filter(function (c) { return shows(c) && !c.excluded; }).map(EK.changeOf)), room = Math.max(0.5, reach[1] - reach[0]) * 0.07, lo = reach[0] - room, hi = reach[1] + room;
    function Y(v) { return top + (hi - v) / (hi - lo) * (base - top); }

    var out = [], points = [];
    function rect(cls, x0, x1) { return '<rect class="' + cls + '" x="' + f(x0) + '" y="' + top + '" width="' + f(Math.max(0, x1 - x0)) + '" height="' + f(base - top) + '"/>'; }
    // What no label may stand on: boxes [left, top, right, bottom], and the dots.
    var boxes = [], dots = [];
    function free(b) {
      return b[0] >= l && b[2] <= W - r && b[1] >= top && b[3] <= base && !(b[1] < Y(0) + 2 && b[3] > Y(0) - 2)
        && !dots.some(function (q) { return q.x > b[0] - 5 && q.x < b[2] + 5 && q.y > b[1] - 5 && q.y < b[3] + 5; })
        && !boxes.some(function (x) { return x[0] < b[2] && x[2] > b[0] && x[1] < b[3] && x[3] > b[1]; });
    }
    function wide(text, cls) { return text.length * (cls === "bc-small" ? 6.8 : 7.4) + 8; }
    /** The first of `texts` at the first of its `spots(width)` ([left, y of the letters' foot]) that stands on nothing; "" where none does. */
    function placeLabel(texts, cls, spots) {
      for (var i = 0; i < texts.length; i++) {
        var w = wide(texts[i], cls), all = spots(w);
        for (var k = 0; k < all.length; k++) {
          var b = [all[k][0], all[k][1] - 13, all[k][0] + w, all[k][1] + 5];
          if (!free(b)) continue;
          boxes.push(b);
          return '<rect class="bc-ground" x="' + f(b[0]) + '" y="' + f(b[1]) + '" width="' + f(w) + '" height="18" rx="3"/>' + label(b[0] + 4, all[k][1], texts[i], cls);
        }
      }
      return "";
    }
    /** Those spots, and the same ones further up and down. */
    function around(spots) {
      var out = spots.slice();
      [15, 30, 45, 60].forEach(function (by) { spots.forEach(function (s) { out.push([s[0], s[1] - by], [s[0], s[1] + by]); }); });
      return out;
    }
    // The rounds as bands, their numbers on top where they fit.
    var last = -1;
    starts.forEach(function (s) {
      if (!(s.round > 0) || s.start_s == null || s.end_s == null) return;
      var x0 = X(s.start_s), x1 = X(silent && s.state === "running" ? Math.max(s.start_s, Math.min(s.end_s, o.last_s)) : s.end_s), mid = (x0 + x1) / 2, half = String(s.round).length * 3.2;
      if (s.state !== "planned") out.push(rect("bc-round" + (s.round % 2 ? " is-odd" : ""), x0, x1));
      if (silent && s.state !== "done") return;
      if (x1 - x0 >= 5 && mid - half > last + 4) { out.push(label(mid, top - 5, s.round, "bc-number", "middle")); last = mid + half; }
    });
    var step = stepOf(hi - lo, phone ? 5 : 6), digits = step < 0.1 ? 2 : step < 1 ? 1 : 0;
    for (var g = Math.ceil(lo / step); g * step <= hi; g++) {
      var v = g * step;
      out.push('<line class="bc-grid' + (g ? "" : " is-start") + '" x1="' + l + '" y1="' + f(Y(v)) + '" x2="' + (W - r) + '" y2="' + f(Y(v)) + '"/>' +
        label(l - 6, Y(v) + 4, g ? (g > 0 ? "+" : "−") + Math.abs(v).toFixed(digits) + " %" : "today", "bc-axis" + (g ? "" : " is-today"), "end"));
    }
    var ranTo = check && check.state !== "planned" ? check.start_s : live ? now : end;
    if (silent) ranTo = Math.min(ranTo, o.last_s);
    if (o.near && marked && EK.changeOf(marked) != null) {
      var from = steps.filter(function (p) { return p.pct >= o.near.floor; })[0], x0 = X(from ? from.s : 0);
      [EK.changeOf(marked), o.near.floor].forEach(function (p) {
        boxes.push([x0, Y(p) - 1, X(ranTo), Y(p) + 1]);
        out.push('<line class="bc-near" x1="' + f(x0) + '" y1="' + f(Y(p)) + '" x2="' + f(X(ranTo)) + '" y2="' + f(Y(p)) + '"/>');
      });
    }
    // Its place and, when it has a figure, its column; a check without one (stopped, held back, read on another goal) has none.
    if (check && (live || chk) && !(silent && check.state === "planned")) {
      var cx0 = X(check.start_s), cx1 = Math.max(X(silent ? Math.min(check.end_s, o.last_s) : check.end_s), cx0 + 10);
      out.push(rect("bc-check", cx0, cx1));
      if (live && check.state === "planned" && !phone && cx1 - cx0 >= 14) {
        boxes.push([(cx0 + cx1) / 2 - 9, (top + base) / 2 - 44, (cx0 + cx1) / 2 + 9, (top + base) / 2 + 44]);
        out.push('<text class="bc-small" transform="translate(' + f((cx0 + cx1) / 2 + 4) + "," + f((top + base) / 2) + ') rotate(-90)" text-anchor="middle">final check</text>');
      }
    }
    var ahead = live ? (check && check.state === "planned" ? check.start_s : Math.max(check ? check.end_s : 0, sec && eta.at_s || 0)) : null;
    if (silent ? now > o.last_s : live && ahead > now) {
      out.push('<defs><pattern id="bc-lines" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line class="bc-stripe" x1="0" y1="0" x2="0" y2="8"/></pattern></defs>' +
        rect("bc-hatch", X(silent ? o.last_s : now), X(silent ? now : ahead)).replace("/>", ' fill="url(#bc-lines)"/>'));
    }
    ((sec ? d.restarts_s : d.restarts) || []).forEach(function (t) {
      out.push('<line class="bc-restart" x1="' + f(X(t)) + '" y1="' + (base - 16) + '" x2="' + f(X(t)) + '" y2="' + base + '"/>' + (phone ? "" : label(X(t) + 4, base - 6, "restarted", "bc-small")));
    });

    var family = {};
    if (o.family && marked) {
      var members = lineage(byId, marked.id, d.base).filter(function (c) { return time(c) != null && (c.base || EK.changeOf(c) != null); });
      members.forEach(function (c) { if (!c.base && c.id !== marked.id) family[c.id] = 1; });
      out.push('<polyline class="bc-family" points="' + members.map(function (c) { return f(X(time(c))) + "," + f(Math.max(top, Math.min(base, Y(c.base ? 0 : EK.changeOf(c))))); }).join(" ") + '"/>');
    }
    var tip = null;
    if (steps.length) {
      var lastStep = steps[steps.length - 1], to = Math.max(ranTo, lastStep.s), path = "M" + f(X(steps[0].s)) + "," + f(Y(steps[0].pct));
      steps.slice(1).forEach(function (p, i) {
        path += "H" + f(X(p.s)) + "V" + f(Y(p.pct));
        boxes.push([X(steps[i].s), Y(steps[i].pct) - 2, X(p.s), Y(steps[i].pct) + 2], [X(p.s) - 2, Math.min(Y(p.pct), Y(steps[i].pct)), X(p.s) + 2, Math.max(Y(p.pct), Y(steps[i].pct))]);
      });
      boxes.push([X(lastStep.s), Y(lastStep.pct) - 2, X(to), Y(lastStep.pct) + 2]);
      out.push('<path class="bc-best" d="' + path + "H" + f(X(to)) + '"/>');
      tip = [X(to), Y(lastStep.pct)];
    }
    var small = phone ? 2.6 : 3.4;
    placed.forEach(function (c) {
      var x = X(time(c)), v = EK.changeOf(c), y;
      if (!shows(c)) { y = base - 6; out.push(cross(x, y)); }
      else if (c.excluded && (v < lo || v > hi)) { y = v < lo ? base - 6 : top + 6; out.push(cross(x, y)); }
      else if (v < lo) { y = base - 7; out.push('<path class="bc-far" d="M' + f(x - 4) + " " + f(base - 10) + 'h8l-4 7z"/>'); }
      else if (v > hi) { y = top + 7; out.push('<path class="bc-far" d="M' + f(x - 4) + " " + f(top + 10) + 'h8l-4 -7z"/>'); }
      else if (c.excluded) { y = Y(v); out.push(cross(x, y)); }
      else { y = Y(v); out.push('<circle class="' + (c.full ? "bc-full" : "bc-quick") + '" cx="' + f(x) + '" cy="' + f(y) + '" r="' + (c.full ? small : small - 0.2) + '"/>'); }
      points.push({ id: c.id, x: x, y: y });
    });
    var placeOf = {};
    points.forEach(function (p) { placeOf[p.id] = p; dots.push(p); });
    Object.keys(family).forEach(function (id) { if (placeOf[id]) out.push('<circle class="bc-relative" cx="' + f(placeOf[id].x) + '" cy="' + f(placeOf[id].y) + '" r="4.6"/>'); });
    (o.picks || []).map(function (id) { return placeOf[id]; }).filter(Boolean).forEach(function (p) {
      out.push(ringed(p.x, p.y));
      boxes.push([p.x - 11, p.y - 11, p.x + 11, p.y + 11]);
    });

    // What the final check found, at its own place in time, with the range.
    var mark = "bc-mark" + (o.use ? " is-use" : ""), big = phone ? 5 : 7;
    if (chk) {
      var cx = (cx0 + cx1) / 2, range = chk.range;
      if (range) {
        out.push('<path class="bc-whisker" d="M' + f(cx) + " " + f(Y(range[0])) + "V" + f(Y(range[1])) + "M" + f(cx - big) + " " + f(Y(range[0])) + "h" + 2 * big + "M" + f(cx - big) + " " + f(Y(range[1])) + "h" + 2 * big + '"/>');
      }
      out.push('<circle class="' + mark + '" cx="' + f(cx) + '" cy="' + f(Y(chk.mean)) + '" r="' + big + '"/>');
      boxes.push([cx - big - 2, Math.min(Y(chk.mean) - big, Y(range ? range[1] : chk.mean)), cx + big + 2, Math.max(Y(chk.mean) + big, Y(range ? range[0] : chk.mean))]);
      // Above what it names, else beside its dot, else under it.
      if (chk.words && !phone) out.push(placeLabel([chk.words, chk.words.replace(/^check /, "")], "bc-strong", function (w) {
        var mid = Math.min(W - r - w, cx - w / 2), y = Y(chk.mean) + 4;
        return [[mid, Y(range ? range[1] : chk.mean) - 8 - (range ? 0 : big)]].concat(around([[cx - big - 4 - w, y], [cx + big + 4, y]]), [[mid, Y(range ? range[0] : chk.mean) + 18 + (range ? 0 : big)]]);
      }));
    }
    var dot = o.checked && placeOf[o.checked.id];
    if (dot) {
      out.push('<circle class="' + mark + '" cx="' + f(dot.x) + '" cy="' + f(dot.y) + '" r="' + big + '"/>');
      var number = String(o.checked.n);
      dots = dots.filter(function (p) { return p !== dot; });  // beside its own dot, nearer than to another's
      boxes.push([dot.x - big, dot.y - big, dot.x + big, dot.y + big]);
      out.push(placeLabel([number], "bc-strong", function (w) {
        return around([[dot.x - w / 2, dot.y - big - 6], [dot.x - w / 2, dot.y + big + 15], [dot.x + big + 2, dot.y - big - 2], [dot.x - big - 2 - w, dot.y - big - 2]]);
      }) || label(dot.x, dot.y - big - 4, number, "bc-strong", "middle"));
      dots.push(dot);
    }
    if (o.near && o.near.words && !phone && x0 != null) {
      // Along its band, where no dots are.
      out.push(placeLabel([o.near.words, o.near.words.replace(/ of the best$/, "")], "bc-small", function (w) {
        var spots = [];
        [Y(o.near.floor) + 17, Y(EK.changeOf(marked)) - 8].forEach(function (y) { for (var x = x0 + 6; x + w <= X(ranTo); x += 8) spots.push([x, y]); });
        return spots;
      }));
    }

    if (live) {
      var nx = X(now);
      if (sec && eta.from_s != null && eta.to_s != null) out.push('<rect class="bc-end" x="' + f(X(eta.from_s)) + '" y="' + base + '" width="' + f(X(eta.to_s) - X(eta.from_s)) + '" height="6" rx="3"/>');
      out.push('<line class="bc-now" x1="' + f(nx) + '" y1="' + top + '" x2="' + f(nx) + '" y2="' + (base + 6) + '"/>');
      boxes.push([nx - 2, top, nx + 2, base]);
      // The combinations that run now, as rings that fill: in the time to come, from the foot up.
      var R = phone ? 5.5 : 7, stack = phone ? 15 : 20, circ = 2 * Math.PI * R;
      (o.last_s != null ? [] : d.running || []).slice(0, Math.max(0, Math.floor((base - top - 40) / stack))).forEach(function (it, i) {
        var rx = Math.min(W - r - R, nx + (phone ? 13 : 18)), ry = base - 14 - i * stack, part = Math.min(1, it.done / Math.max(1, it.need));
        boxes.push([rx - R, ry - R, rx + R, ry + R]);
        out.push('<circle class="bc-ring" cx="' + f(rx) + '" cy="' + f(ry) + '" r="' + R + '"/>' +
          '<circle class="bc-ring is-done breathe" cx="' + f(rx) + '" cy="' + f(ry) + '" r="' + R + '" stroke-dasharray="' + f(part * circ) + " " + f(circ) + '" transform="rotate(-90 ' + f(rx) + " " + f(ry) + ')"/>');
      });
      if (tip) {
        out.push('<circle class="bc-tip" cx="' + f(tip[0]) + '" cy="' + f(tip[1]) + '" r="' + (phone ? 4.5 : 5.5) + '"/>');
        boxes.push([tip[0] - 6, tip[1] - 6, tip[0] + 6, tip[1] + 6]);
        // Beside the line's end, else over or under the line.
        if (o.bestWords) out.push(placeLabel([o.bestWords], "bc-strong", function (w) {
          var spots = around([[tip[0] + 10, tip[1] + 4]]);
          for (var by = 8; by <= 320; by += 12) spots = spots.concat(around([[tip[0] - by - w, tip[1] - 12]]));  // the nearest on its left
          return spots;
        }));
      }
    }

    // The labels under the axis, the most important first: one that would overlap another is left out.
    var taken = [];
    function under(x, text, cls, anchor) {
      if (!text) return;
      var w = text.length * (cls === "bc-strong" ? 7.3 : 6.7), left = anchor === "end" ? x - w : anchor === "middle" ? Math.max(l, Math.min(W - r - w, x - w / 2)) : x;
      if (taken.some(function (t) { return left < t[1] + 8 && left + w > t[0] - 8; })) return;
      taken.push([left, left + w]);
      out.push(label(left, H - 7, text, cls));
    }
    var give = eta.spread_s != null ? " ± " + EK.duration(eta.spread_s) : "";
    under(W - r, live ? (eta.words ? (phone ? eta.words : "ends " + (give ? "" : "about ") + eta.words + give) : "") : phone && chk ? "check" : o.ended, "bc-small", "end");
    if (live) under(X(now), "now", "bc-strong", "middle");
    if (dot) under(dot.x, phone ? "" : o.found, "bc-strong", "middle");
    under(l, o.started, "bc-small", "start");

    var aria = "Every combination by when it finished and by its change against the starting point on the cases it learned from" + (o.decided ? "" : " (not checked)") +
      "; the line is the best so far, on full looks only" + (silent ? "; hatched is the time since the last report" : live ? "; hatched is the time to come; rings are combinations still running" : "") +
      (chk && chk.words ? "; final check on held-back cases: " + chk.words.replace(/^check /, "") : "") + ". Use the arrow keys to go from one to the next, Enter to follow one.";
    return { svg: '<svg class="plot best-chart" viewBox="0 0 ' + W + " " + H + '" width="100%" role="img" tabindex="0" aria-label="' + esc(aria) + '" data-plot="tries">' + out.join("") + "</svg>", points: points };
  };

  /** What the chart's signs are: those that are on it. `o` is the chart's. */
  EK.chartLegend = function (d, o) {
    var combos = (d.combinations || []).filter(function (c) { return !c.base && !c.running; }), n = (d.cases || []).length, quick = d.quick_cases, it = [];
    function any(test) { return combos.some(test); }
    function cases(k) { return k ? ", " + EK.int(k) + (k === 1 ? " case" : " cases") : ""; }
    it.push(["full", "Full look" + (o.phone ? "" : cases(n))]);
    if (any(function (c) { return !c.full && !c.failed && !c.excluded; })) it.push(["quick", "Quick look" + (o.phone ? "" : cases(quick))]);
    if ((o.steps || d.best_line || []).length) it.push(["line", "Best so far"]);
    if (any(function (c) { return c.failed || c.excluded || EK.changeOf(c) == null; })) it.push(["cross", o.phone ? "Did not count" : "Did not finish, or left out"]);
    if (o.live && o.last_s == null && (d.running || []).length) it.push(["ring", "Running"]);
    if (o.family) it.push(["fam", "Its family"]);
    if (o.live && !o.phone) it.push(["now", "Now"]);
    if (o.check && (o.segments || []).some(function (s) { return s.check; })) it.push(["mark", "Final check, held-back cases"]);
    var g = {
      line: '<svg width="20" height="8" aria-hidden="true"><path class="bc-best" d="M0 4h20"/></svg>',
      full: '<svg width="10" height="10" aria-hidden="true"><circle class="bc-full" cx="5" cy="5" r="4"/></svg>',
      quick: '<svg width="10" height="10" aria-hidden="true"><circle class="bc-quick" cx="5" cy="5" r="4"/></svg>',
      cross: '<svg width="10" height="10" aria-hidden="true">' + cross(5, 5) + "</svg>",
      ring: '<svg width="16" height="16" aria-hidden="true"><circle class="bc-ring" cx="8" cy="8" r="6"/><path class="bc-ring is-done" d="M8 2a6 6 0 0 1 6 6"/></svg>',
      fam: '<svg width="30" height="10" aria-hidden="true"><path class="bc-family" d="M0 5h30"/><circle class="bc-relative" cx="15" cy="5" r="4"/></svg>',
      now: '<svg width="4" height="14" aria-hidden="true"><path class="bc-now" d="M2 0v14"/></svg>',
      mark: '<svg width="16" height="16" aria-hidden="true"><circle class="bc-mark' + (o.use ? " is-use" : "") + '" cx="8" cy="8" r="6"/></svg>'
    };
    return EK.raw('<div class="plot-legend">' + it.map(function (x) { return "<span>" + g[x[0]] + esc(x[1]) + "</span>"; }).join("") + "</div>");
  };

  /** The latest result per (try, case): the last stage's replaces another's, and is `full` where the try is a full look. */
  EK.caseResults = function (d) {
    var out = {}, full = d.full_stage;
    d.combinations.forEach(function (c) {
      if (c.base) return;
      Object.keys(c.cases || {}).forEach(function (stage) {
        var per = c.cases[stage];
        Object.keys(per).forEach(function (cs) {
          var v = per[cs];
          if (v == null) return;
          var k = c.id + "|" + cs;
          if (out[k] && out[k].last && stage !== full) return;
          out[k] = { c: c, cs: cs, pct: v, last: stage === full, full: stage === full && !!c.full };
        });
      });
    });
    return out;
  };

  EK.casesView = function (d, o) {
    var W = o.W, phone = !!o.phone, rowH = phone ? 30 : 34, l = phone ? 64 : 200, r = phone ? 54 : 120, top = 34;
    var cases = d.cases, n = cases.length, H = top + n * rowH + 26;
    // Each case's group, a pill before its name (`EK.casesBadges`): the rows move right to make room.
    // On a phone the plot has no width to spare: no badges when every row is of one group (a per-group
    // run shows one group's cases, and its chips say which).
    var badgeW = phone ? 48 : 78, kinds = EK.caseGroups(d), shownKinds = {};
    cases.forEach(function (cs) { var g = kinds[EK.caseKey(cs)]; if (g) shownKinds[g] = 1; });
    var badged = Object.keys(shownKinds).length > (phone ? 1 : 0);
    if (badged) l += badgeW + 8;
    var res = EK.caseResults(d), A = -6, B = 6;
    // As drawn: worse than -6 % is pinned to the left edge; the ahead side grows with the best result, up to +20 %.
    Object.keys(res).forEach(function (k) { if (res[k].full) B = Math.max(B, Math.min(20, Math.ceil(res[k].pct))); });
    function X(v) { return l + (Math.max(A, Math.min(B, v)) - A) / (B - A) * (W - l - r); }
    function Y(i) { return top + i * rowH + rowH / 2; }
    var out = [], points = [];
    out.push('<line x1="' + f(X(0)) + '" y1="' + (top - 6) + '" x2="' + f(X(0)) + '" y2="' + (top + n * rowH) + '" style="stroke:var(--ink-1)" stroke-width="1.5"/>' +
      '<text x="' + f(X(0)) + '" y="' + (top - 12) + '" text-anchor="middle" style="fill:var(--ink-1);font:700 10px var(--sans);letter-spacing:.12em">TODAY</text>' +
      '<text x="' + l + '" y="' + (top - 12) + '" style="fill:var(--ink-2);font:700 10px var(--sans);letter-spacing:.12em">← BEHIND</text>' +
      '<text x="' + (W - r) + '" y="' + (top - 12) + '" text-anchor="end" style="fill:var(--ink-2);font:700 10px var(--sans);letter-spacing:.12em">AHEAD →</text>' +
      (phone ? "" : '<text x="' + (W - r + 16) + '" y="' + (top - 12) + '" style="fill:var(--ink-2);font:700 10px var(--sans);letter-spacing:.12em">AHEAD IN</text>'));
    var step = B - A > 24 ? 5 : 2;
    for (var v = Math.ceil(A / step) * step; v <= B; v += step) {
      if (v === 0) continue;
      out.push('<line x1="' + f(X(v)) + '" y1="' + top + '" x2="' + f(X(v)) + '" y2="' + (top + n * rowH) + '" style="stroke:var(--line-rule)" stroke-width="1"/>' +
        '<text x="' + f(X(v)) + '" y="' + (H - 6) + '" text-anchor="middle" style="fill:var(--ink-2);font:500 11px var(--mono)">' + (v > 0 ? "+" : "−") + Math.abs(v) + " %</text>");
    }
    var tallies = {};
    cases.forEach(function (cs, i) {
      out.push('<line x1="' + l + '" y1="' + f(top + (i + 1) * rowH) + '" x2="' + (W - r) + '" y2="' + f(top + (i + 1) * rowH) + '" style="stroke:var(--line-rule)" stroke-width="1"/>' +
        '<text x="' + (l - 12) + '" y="' + f(Y(i) + 4) + '" text-anchor="end" style="fill:var(--ink-1);font:500 12px var(--mono)">' + esc(EK.caseLabel(cs, phone)) + "<title>" + esc(cs) + "</title></text>");
      var full = Object.keys(res).map(function (k) { return res[k]; }).filter(function (p) { return p.cs === cs && p.full; });
      var k2 = full.filter(function (p) { return p.pct > 0; }).length;
      tallies[cs] = [k2, full.length];
      out.push('<text x="' + (W - r + 16) + '" y="' + f(Y(i) + 4) + '" style="fill:var(--ink-1);font:600 12px var(--mono)">' + (full.length ? k2 + " of " + full.length : "–") + "</text>");
    });
    if (badged) out.push(EK.casesBadges(d, { cases: cases, Y: Y, x: 4, w: badgeW, phone: phone }));
    Object.keys(res).forEach(function (k) {
      var p = res[k], i = cases.indexOf(p.cs);
      if (i < 0) return;
      var jit = ((p.c.n * 37) % 13 - 6) * (rowH / 34) * 1.3, x = X(p.pct), y = Y(i) + jit;
      out.push(p.c.excluded ? cross(x, y) : p.full ? '<circle cx="' + f(x) + '" cy="' + f(y) + '" r="3.2" style="fill:var(--ink-1)" opacity=".85"/>'
        : '<circle cx="' + f(x) + '" cy="' + f(y) + '" r="3" style="fill:var(--surface-page);stroke:var(--line-edge)" stroke-width="1.3"/>');
      points.push({ id: p.c.id, x: x, y: y, cs: p.cs });
    });
    /** One combination through its cases: a line, and a mark on each. */
    function through(id, cls, mark) {
      var pts = Object.keys(res).map(function (k) { return res[k]; }).filter(function (p) { return p.c.id === id && cases.indexOf(p.cs) >= 0; })
        .map(function (p) { return [X(p.pct), Y(cases.indexOf(p.cs))]; }).sort(function (a, b) { return a[1] - b[1]; });
      if (pts.length) out.push('<polyline class="' + cls + '" points="' + pts.map(function (q) { return f(q[0]) + "," + f(q[1]); }).join(" ") + '"/>');
      pts.forEach(function (q) { out.push(mark(q[0], q[1])); });
    }
    if (o.checked) through(o.checked, "checked-line" + (o.use ? " is-use" : ""), function (x, y) { return checkedMark(x, y, o.use); });
    (o.picks || []).forEach(function (id, i) { through(id, "pick-line" + (i ? " is-second" : ""), ringed); });
    var aria = "One row per study case; each dot is one try on that case, left behind today, right ahead of it (not checked). Use the arrow keys to go from try to try.";
    return { svg: '<svg class="plot" viewBox="0 0 ' + W + " " + H + '" width="100%" role="img" tabindex="0" aria-label="' + esc(aria) + '" data-plot="cases">' + out.join("") + "</svg>", points: points, tallies: tallies };
  };

  function valueText(p, v) {
    if (v == null) return "";
    if (p.type === "bool") return v ? "on" : "off";
    if (typeof v === "number" && !Number.isInteger(v)) return Math.abs(v) >= 1000 ? EK.int(v) : EK.num(v, 2);
    if (typeof v === "number") return EK.int(v);
    return String(v);
  }
  EK.valueText = valueText;
  /** A combination's one figure on the page: `change_pct`, the change of the plain averages that the strip shows
      (a document from before it had that key: `pct`, the mean of each case's change). */
  EK.changeOf = function (c) { return c.change_pct === undefined ? c.pct : c.change_pct; };
  /** How much a setting moved the result: the spread of the mean result across its values (full looks). */
  EK.settingWeight = function (d, p) {
    var tried = d.combinations.filter(function (c) { return !c.base && c.full && EK.changeOf(c) != null && c.params && c.params[p.name] != null; });
    if (tried.length < 3) return 0;
    if (p.type === "bool" || p.type === "choice") {
      var groups = {};
      tried.forEach(function (c) { var k = String(c.params[p.name]); (groups[k] = groups[k] || []).push(EK.changeOf(c)); });
      var means = Object.keys(groups).filter(function (k) { return groups[k].length >= 2; }).map(function (k) { return groups[k].reduce(function (a, b) { return a + b; }, 0) / groups[k].length; });
      return means.length > 1 ? Math.max.apply(null, means) - Math.min.apply(null, means) : 0;
    }
    var xs = tried.map(function (c) { var v = c.params[p.name]; return p.log && v > 0 ? Math.log(v) : v; }), ys = tried.map(EK.changeOf);
    var mx = xs.reduce(function (a, b) { return a + b; }, 0) / xs.length, my = ys.reduce(function (a, b) { return a + b; }, 0) / ys.length;
    var sxy = 0, sxx = 0, syy = 0;
    xs.forEach(function (x, i) { sxy += (x - mx) * (ys[i] - my); sxx += (x - mx) * (x - mx); syy += (ys[i] - my) * (ys[i] - my); });
    return sxx && syy ? Math.abs(sxy / Math.sqrt(sxx * syy)) * Math.sqrt(syy / ys.length) : 0;
  };

  EK.settingsPanel = function (d, p, o) {
    var W = o.W, H = o.H || 236, l = 40, r = 12, top = 12, b = 28;
    var hi = 4, lo = -6;
    d.combinations.forEach(function (c) { var v = EK.changeOf(c); if (v != null && c.full) hi = Math.max(hi, Math.min(40, Math.ceil(v + 1))); });
    function PY(v) { return top + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * (H - top - b); }
    var choices = p.type === "choice" ? (p.choices || []).map(String) : null;
    var PX;
    if (p.type === "bool") PX = function (v) { return l + (W - l - r) * (v ? 0.72 : 0.28); };
    else if (choices) PX = function (v) { var i = choices.indexOf(String(v)); return l + (W - l - r) * ((i + 0.5) / Math.max(1, choices.length)); };
    else if (p.log && p.low > 0) PX = function (v) { return l + (Math.log10(Math.max(v, 1e-12)) - Math.log10(p.low)) / (Math.log10(p.high) - Math.log10(p.low)) * (W - l - r); };
    else PX = function (v) { return l + (v - p.low) / ((p.high - p.low) || 1) * (W - l - r); };
    var out = [], points = [], g0 = null, g1 = null, pts = [];
    for (var v = hi; v >= lo; v -= 2) {
      out.push('<line x1="' + l + '" y1="' + f(PY(v)) + '" x2="' + (W - r) + '" y2="' + f(PY(v)) + '" style="stroke:' + (v === 0 ? "var(--ink-1)" : "var(--line-rule)") + '" stroke-width="' + (v === 0 ? 1.2 : 1) + '"/>' +
        '<text x="' + (l - 6) + '" y="' + f(PY(v) + 4) + '" text-anchor="end" style="fill:var(--ink-2);font:500 11px var(--mono)">' + (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v) + "</text>");
    }
    d.combinations.forEach(function (c) {
      var pct = EK.changeOf(c);
      if (c.base || pct == null || !c.params || c.params[p.name] == null) return;
      var val = c.params[p.name];
      if (p.type !== "bool" && !choices && c.full && pct > 1) { g0 = g0 == null ? val : Math.min(g0, val); g1 = g1 == null ? val : Math.max(g1, val); }
      var jit = p.type === "bool" || choices ? ((c.n * 53) % 21 - 10) * 3.2 : 0;
      pts.push([PX(val) + jit, PY(pct), c]);
    });
    if (g0 != null) out.unshift('<rect x="' + f(PX(g0) - 3) + '" y="' + top + '" width="' + f(Math.max(6, PX(g1) - PX(g0) + 6)) + '" height="' + f(H - top - b) + '" style="fill:var(--accent-band)"/>');
    if (p.default != null) out.push('<line x1="' + f(PX(p.default)) + '" y1="' + top + '" x2="' + f(PX(p.default)) + '" y2="' + (H - b) + '" style="stroke:var(--ink-1)" stroke-width="1.4" stroke-dasharray="3 3"/>');
    var ticks;
    if (p.type === "bool") ticks = [[PX(false), "off"], [PX(true), "on"]];
    else if (choices) ticks = choices.map(function (c) { return [PX(c), c]; });
    else {
      ticks = [];
      if (p.log && p.low > 0) {
        for (var e = Math.ceil(Math.log10(p.low)); e <= Math.floor(Math.log10(p.high)); e++) ticks.push([PX(Math.pow(10, e)), valueText(p, Math.pow(10, e))]);
        if (ticks.length < 2) ticks = [[PX(p.low), valueText(p, p.low)], [PX(p.high), valueText(p, p.high)]];
      } else {
        for (var k = 0; k <= 4; k++) { var tv = p.low + (p.high - p.low) * k / 4; ticks.push([PX(tv), valueText(p, p.type === "int" ? Math.round(tv) : tv)]); }
      }
    }
    ticks.forEach(function (t) {
      out.push('<line x1="' + f(t[0]) + '" y1="' + (H - b) + '" x2="' + f(t[0]) + '" y2="' + (H - b + 4) + '" style="stroke:var(--ink-2)" stroke-width="1"/>' +
        '<text x="' + f(t[0]) + '" y="' + (H - b + 17) + '" text-anchor="middle" style="fill:var(--ink-2);font:500 11px var(--mono)">' + esc(t[1]) + "</text>");
    });
    var picks = o.picks || [];
    function rank(q) { return picks.indexOf(q[2].id) >= 0 ? 2 : q[2].id === o.checked ? 1 : 0; }
    pts.sort(function (a, b) { return rank(a) - rank(b); }).forEach(function (q) {
      out.push(q[2].excluded ? cross(q[0], q[1]) : q[2].full ? '<circle cx="' + f(q[0]) + '" cy="' + f(q[1]) + '" r="3.4" style="fill:var(--ink-1)" opacity=".85"/>'
        : '<circle cx="' + f(q[0]) + '" cy="' + f(q[1]) + '" r="3" style="fill:var(--surface-page);stroke:var(--line-edge)" stroke-width="1.3"/>');
      if (q[2].id === o.checked) out.push(checkedMark(q[0], q[1], o.use));
      if (picks.indexOf(q[2].id) >= 0) out.push(ringed(q[0], q[1]));
      points.push({ id: q[2].id, x: q[0], y: q[1], setting: p.name });
    });
    var label = o.label || p.name;
    // Of a study that trades measures (o.of, the first measure's words): its change in that one, never "better".
    var aria = label + ": each dot is a try, across the value it used, " + (o.of ? "up by its change in " + o.of : "up by how much " + (o.direction === "higher" ? "higher" : "lower")) + ", not checked; dashed is today’s value";
    var good = g0 != null ? "Good: " + valueText(p, g0) + " to " + valueText(p, g1) : "";
    return { svg: '<svg class="plot" viewBox="0 0 ' + W + " " + H + '" width="100%" role="img" tabindex="0" aria-label="' + esc(aria) + '" data-plot="setting" data-setting="' + esc(p.name) + '">' + out.join("") + "</svg>", points: points, good: good };
  };

  /** A served gain against the starting point, in percent, positive when better: "+3.1 %", "−0.4 %", "0.0 %"; "–"
      without one. */
  EK.gainWords = function (v) {
    if (typeof v !== "number" || !isFinite(v)) return "–";
    var t = Math.abs(v).toFixed(1);
    return (t === "0.0" ? "" : v > 0 ? "+" : "−") + t + " %";
  };

  /** TradeoffChart: the served trade-off document (GET …/tradeoff) as one chart of two of its measures. One dot per
      point with full-case data and both measures' `gain_pct`, across by `o.x`'s and up by `o.y`'s, as served; the
      starting point at (0, 0), marked and named; the points `on_curve` joined in order of x; those off it lighter; each
      `suggested` point ringed and named by its `why`; each pick of the run (`picks.used`) marked with its words ("pick 2:
      Use" once it has a decision). With `o.colour` (a third measure) the dots' colour is its `gain_pct`, in five steps
      from the lowest to the highest that is drawn. It computes nothing: it places the served numbers. o: {W, phone, x,
      y, colour (a kpi or null), marked (an id, ringed, or null)}. Returns {svg, points, legend}: points ({id, x, y}) are
      the dots and the start in the SVG's own coordinates, for hover cards, taps and the keyboard. */
  EK.tradeoffChart = function (doc, o) {
    var W = o.W, phone = !!o.phone, H = phone ? 300 : 380, l = phone ? 46 : 58, r = phone ? 10 : 20, top = 30, base = H - 46;
    var said = {}, start = (doc.start || {}).id, all = doc.points || [];
    (((doc.goal || {}).measures) || []).forEach(function (m) { if (m && m.kpi) said[m.kpi] = m.says || m.kpi; });
    function gain(p, k) { var v = k ? (p.gain_pct || {})[k] : null; return typeof v === "number" && isFinite(v) ? v : null; }
    var dots = all.filter(function (p) { return p.id !== start && p.full_data && gain(p, o.x) != null && gain(p, o.y) != null; });
    var own = all.filter(function (p) { return p.id === start; })[0] || { id: start, on_curve: false };
    function span(values) {
      var lo = Math.min.apply(null, values), hi = Math.max.apply(null, values), pad = Math.max(0.5, (hi - lo) * 0.08);
      return [lo - pad, hi + pad];
    }
    var sx = span([0].concat(dots.map(function (p) { return gain(p, o.x); }))), sy = span([0].concat(dots.map(function (p) { return gain(p, o.y); })));
    function X(v) { return l + (v - sx[0]) / (sx[1] - sx[0]) * (W - l - r); }
    function Y(v) { return top + (sy[1] - v) / (sy[1] - sy[0]) * (base - top); }
    function at(p) { return p.id === start ? [X(0), Y(0)] : [X(gain(p, o.x)), Y(gain(p, o.y))]; }
    var out = [], points = [], boxes = [], marks = [];

    function tick(v, step) { return Math.abs(v) < step / 2 ? "0" : (v > 0 ? "+" : "−") + Math.abs(v).toFixed(step < 0.1 ? 2 : step < 1 ? 1 : 0) + " %"; }
    var stepX = stepOf(sx[1] - sx[0], phone ? 4 : 7), stepY = stepOf(sy[1] - sy[0], phone ? 5 : 6), g;
    for (g = Math.ceil(sx[0] / stepX); g * stepX <= sx[1]; g++) {
      out.push('<line class="bc-grid' + (g ? "" : " is-start") + '" x1="' + f(X(g * stepX)) + '" y1="' + top + '" x2="' + f(X(g * stepX)) + '" y2="' + base + '"/>' +
        label(X(g * stepX), base + 16, tick(g * stepX, stepX), "bc-axis", "middle"));
    }
    for (g = Math.ceil(sy[0] / stepY); g * stepY <= sy[1]; g++) {
      out.push('<line class="bc-grid' + (g ? "" : " is-start") + '" x1="' + l + '" y1="' + f(Y(g * stepY)) + '" x2="' + (W - r) + '" y2="' + f(Y(g * stepY)) + '"/>' +
        label(l - 6, Y(g * stepY) + 4, tick(g * stepY, stepY), "bc-axis", "end"));
    }
    var against = phone ? " %, better" : ", % against the starting point, better";
    out.push(label(W - r, H - 8, said[o.x] + against + " →", "bc-small", "end"), label(l, top - 12, said[o.y] + against + " ↑", "bc-small"));

    // The curve, through its points in order of x; the starting point among them when it is on it.
    var curve = dots.filter(function (p) { return p.on_curve; }).concat(own.on_curve ? [own] : []).map(at)
      .sort(function (a, b) { return a[0] - b[0] || b[1] - a[1]; });
    if (curve.length > 1) out.push('<polyline class="tc-curve" points="' + curve.map(function (q) { return f(q[0]) + "," + f(q[1]); }).join(" ") + '"/>');

    // Its colour: where the third measure's gain falls between the lowest and the highest drawn.
    var shades = o.colour ? dots.map(function (p) { return gain(p, o.colour); }).filter(function (v) { return v != null; }) : [];
    var c0 = Math.min.apply(null, [0].concat(shades)), c1 = Math.max.apply(null, [0].concat(shades));
    function tone(p) {
      if (!o.colour) return "";
      var v = gain(p, o.colour);
      return v == null ? " tc-c0" : " tc-c" + (c1 > c0 ? Math.min(5, 1 + Math.floor((v - c0) / (c1 - c0) * 5)) : 3);
    }
    var used = {}, run = (doc.served || {}).run;
    (((doc.picks || {}).used) || []).forEach(function (u) {
      if (!u || (run && u.run !== run)) return;
      (used[u.id] = used[u.id] || []).push(u);
    });
    var small = phone ? 4 : 5;
    dots.slice().sort(function (a, b) { return (a.on_curve ? 1 : 0) - (b.on_curve ? 1 : 0); }).forEach(function (p) {
      var q = at(p);
      if (used[p.id]) used[p.id].forEach(function (u) { out.push('<circle class="bc-mark' + (u.decision === "use" ? " is-use" : "") + '" cx="' + f(q[0]) + '" cy="' + f(q[1]) + '" r="' + (small + 3) + '"/>'); });
      out.push('<circle class="tc-dot' + (p.on_curve ? "" : " is-off") + tone(p) + '" cx="' + f(q[0]) + '" cy="' + f(q[1]) + '" r="' + small + '"/>');
      points.push({ id: p.id, x: q[0], y: q[1] });
      marks.push(q);
    });
    var s0 = at(own);
    out.push('<rect class="tc-start" x="' + f(s0[0] - 5) + '" y="' + f(s0[1] - 5) + '" width="10" height="10"/>');
    points.push({ id: start, x: s0[0], y: s0[1] });
    marks.push(s0);
    var placeOf = {};
    points.forEach(function (p) { placeOf[p.id] = [p.x, p.y]; });
    (doc.suggested || []).forEach(function (s) {
      var q = placeOf[s.id];
      if (q) out.push('<circle class="tc-ring" cx="' + f(q[0]) + '" cy="' + f(q[1]) + '" r="' + (small + 5) + '"/>');
    });
    if (o.marked && placeOf[o.marked]) out.push(ringed(placeOf[o.marked][0], placeOf[o.marked][1]));

    // The names: beside the point, where they stand on nothing else, else beside it all the same.
    function free(b) {
      return b[0] >= 0 && b[2] <= W && b[1] >= 0 && b[3] <= base + 2 && !boxes.some(function (x) { return x[0] < b[2] && x[2] > b[0] && x[1] < b[3] && x[3] > b[1]; })
        && !marks.some(function (q) { return q[0] > b[0] - 4 && q[0] < b[2] + 4 && q[1] > b[1] - 4 && q[1] < b[3] + 4; });
    }
    function name(q, text, cls) {
      var w = text.length * (cls === "bc-strong" ? 7.3 : 6.8) + 8, gap = small + 7;
      var spots = [[q[0] + gap, q[1] + 4], [q[0] - gap - w, q[1] + 4], [q[0] - w / 2, q[1] - gap - 2], [q[0] - w / 2, q[1] + gap + 12],
        [q[0] + gap, q[1] - 12], [q[0] + gap, q[1] + 20], [q[0] - gap - w, q[1] - 12], [q[0] - gap - w, q[1] + 20]];
      var spot = spots.filter(function (s) { return free([s[0], s[1] - 13, s[0] + w, s[1] + 5]); })[0];
      if (!spot) spot = [Math.max(0, Math.min(W - w, q[0] + gap)), q[1] + 4];
      boxes.push([spot[0], spot[1] - 13, spot[0] + w, spot[1] + 5]);
      return '<rect class="bc-ground" x="' + f(spot[0]) + '" y="' + f(spot[1] - 13) + '" width="' + f(w) + '" height="18" rx="3"/>' + label(spot[0] + 4, spot[1], text, cls);
    }
    var named = [[start, ["Starting point"]]];
    (doc.suggested || []).forEach(function (s) {
      var had = named.filter(function (n) { return n[0] === s.id; })[0];
      if (had) had[1].push(s.why); else named.push([s.id, [s.why]]);
    });
    Object.keys(used).forEach(function (id) {
      var words = used[id].map(function (u) { return "pick " + (u.ordinal || u.n) + (u.decision ? ": " + EK.capital(u.decision) : ""); });
      var had = named.filter(function (n) { return n[0] === id; })[0];
      if (had) had[1] = had[1].concat(words); else named.push([id, words]);
    });
    named.forEach(function (n) {
      var q = placeOf[n[0]], text = n[1].filter(Boolean).join(" · ");
      if (q && text) out.push(name(q, text, /pick \d/.test(text) ? "bc-strong" : "bc-small"));
    });

    var legend = '<div class="plot-legend tc-marks"><span><svg width="12" height="12" aria-hidden="true"><circle class="tc-dot" cx="6" cy="6" r="4"/></svg>on the curve</span>' +
      '<span><svg width="12" height="12" aria-hidden="true"><circle class="tc-dot is-off" cx="6" cy="6" r="4"/></svg>off the curve</span>' +
      '<span><svg width="12" height="12" aria-hidden="true"><rect class="tc-start" x="1.5" y="1.5" width="9" height="9"/></svg>starting point</span>' +
      ((doc.suggested || []).length ? '<span><svg width="20" height="20" aria-hidden="true"><circle class="tc-ring" cx="10" cy="10" r="8"/></svg>suggested</span>' : "") + "</div>";
    if (o.colour) {
      var swatches = [1, 2, 3, 4, 5].map(function (k) { return '<rect class="tc-dot tc-c' + k + '" x="' + ((k - 1) * 14) + '" y="1" width="12" height="10" rx="2"/>'; }).join("");
      legend += '<div class="plot-legend tc-colour"><span>Colour: ' + esc(said[o.colour]) + ", % against the starting point</span><span>" + esc(EK.gainWords(c0)) +
        '<svg width="70" height="12" aria-hidden="true">' + swatches + "</svg>" + esc(EK.gainWords(c1)) + ", better</span></div>";
    }
    var aria = "Each dot is a combination with full-case data, across by its change in " + said[o.x] + " and up by its change in " + said[o.y] +
      " against the starting point, as the search found it (not checked)" + (o.colour ? "; its colour is its change in " + said[o.colour] : "") +
      "; the line joins the points on the curve; ringed are the suggested points. Use the arrow keys to go from one to the next.";
    return { svg: '<svg class="plot tradeoff-chart" viewBox="0 0 ' + W + " " + H + '" width="100%" role="img" tabindex="0" aria-label="' + esc(aria) + '" data-plot="tradeoff">' + out.join("") + "</svg>",
      points: points, legend: legend };
  };
})();
