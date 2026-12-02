/* evolvekit app: the components of the design (hand-over pack, round 12), one
   function each, named as in the pack. Each returns markup (EK.html); the
   page wires behaviour with data-act attributes (EK.bind). Colours are CSS
   variables only, so every component works in both themes. */
(function () {
  "use strict";
  var EK = window.EK, html = EK.html, raw = EK.raw;

  // ------------------------------------------------------------------ icons
  var FILLED = {
    info: '<circle cx="8" cy="8" r="7" style="fill:var(--surface-page);stroke:var(--ink-2)" stroke-width="1.4"/><path d="M8 7v4.5M8 4.6v.1" style="stroke:var(--ink-2)" stroke-width="1.8" stroke-linecap="round"/>',
    good: '<circle cx="8" cy="8" r="8" style="fill:var(--good-tint)"/><path d="M4.5 8.2l2.3 2.3 4.7-5" fill="none" style="stroke:var(--good)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    warning: '<circle cx="8" cy="8" r="8" style="fill:var(--warning-tint)"/><path d="M8 4v5M8 11.6v.1" style="stroke:var(--warning)" stroke-width="2" stroke-linecap="round"/>',
    critical: '<circle cx="8" cy="8" r="8" style="fill:var(--critical-tint)"/><path d="M5.2 5.2l5.6 5.6M10.8 5.2l-5.6 5.6" style="stroke:var(--critical)" stroke-width="2" stroke-linecap="round"/>'
  };
  /** The four filled state icons (round 11): info, good, warning, critical. */
  EK.icon = function (kind, size) {
    var s = size || 20;
    return raw('<svg class="ic" width="' + s + '" height="' + s + '" viewBox="0 0 16 16" aria-hidden="true" focusable="false">' + (FILLED[kind] || FILLED.info) + "</svg>");
  };
  var STROKE = {
    more: '<circle cx="4" cy="10" r="1.7"/><circle cx="10" cy="10" r="1.7"/><circle cx="16" cy="10" r="1.7"/>',
    close: '<path d="M5 5l10 10M15 5L5 15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    menu: '<path d="M3 5h14M3 10h14M3 15h14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    plus: '<path d="M10 4v12M4 10h12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    folder: '<path d="M2.5 5.5h5l1.5 2h8.5v8h-15z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
    drop: '<path d="M10 3v9M6 8.5l4 4 4-4M3.5 13.5v3h13v-3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    check: '<path d="M4.5 10.5l3.5 3.5 7.5-8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    gear: '<circle cx="10" cy="10" r="2.6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10 2.5v2.2M10 15.3v2.2M2.5 10h2.2M15.3 10h2.2M4.7 4.7l1.6 1.6M13.7 13.7l1.6 1.6M4.7 15.3l1.6-1.6M13.7 6.3l1.6-1.6" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
    chev: '<path d="M7.5 4.5l5.5 5.5-5.5 5.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    back: '<path d="M12.5 4.5L7 10l5.5 5.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    file: '<path d="M5 2.5h6.5l3.5 3.5v11.5H5z M11.5 2.5V6H15" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
    send: '<path d="M3 10h12M10.5 5.5L15 10l-4.5 4.5" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
    undo: '<path d="M6 7.5H12a4 4 0 0 1 0 8H8M6 7.5l3-3M6 7.5l3 3" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
    info: '<circle cx="10" cy="10" r="7.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M10 9v5M10 6.2v.1" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>'
  };
  /** The small stroke icons (round 12), in currentColor. */
  EK.gl = function (kind, size) {
    var s = size || 20;
    return raw('<svg class="ic" width="' + s + '" height="' + s + '" viewBox="0 0 20 20" aria-hidden="true" focusable="false"' +
      (kind === "more" ? ' fill="currentColor"' : "") + ">" + (STROKE[kind] || "") + "</svg>");
  };

  // ------------------------------------------------------------------ attributes
  function attrs(o) {
    if (!o) return "";
    var out = "";
    Object.keys(o).forEach(function (k) {
      var v = o[k];
      if (v == null || v === false) return;
      out += " " + k + (v === true ? "" : '="' + EK.esc(v) + '"');
    });
    return raw(out);
  }
  EK.attrs = attrs;
  function act(o) {
    return { "data-act": o.act, "data-arg": o.arg, "data-arg2": o.arg2 };
  }

  // ------------------------------------------------------------------ controls
  /** Button: primary, secondary, quiet; size m (44 px) or s (36 px, 44 on phones); disabled; on the accent fill; with an
      `href` a link that looks like one. */
  EK.button = function (text, o) {
    o = o || {};
    var cls = "btn btn-" + (o.kind || "primary") + (o.size === "s" ? " btn-s" : "") + (o.onAccent ? " on-accent" : "") + (o.cls ? " " + o.cls : "");
    var a = Object.assign({ type: o.type || "button", class: cls, disabled: !!o.disabled, "aria-describedby": o.describedby,
      "aria-label": o.label, "aria-haspopup": o.haspopup, "aria-expanded": o.expanded, id: o.id, form: o.form }, act(o), o.attrs || {});
    if (o.href) return html`<a${attrs({ href: o.href, target: o.target, rel: o.target ? "noopener" : null, class: cls })}>${o.icon || ""}<span>${text}</span></a>`;
    return html`<button${attrs(a)}>${o.icon || ""}<span>${text}</span></button>`;
  };
  /** A link that looks like the design's quiet text link; `href` or an action. */
  EK.link = function (text, o) {
    o = o || {};
    var a = Object.assign({ href: o.href || "#", class: "link" + (o.cls ? " " + o.cls : ""), target: o.target, rel: o.target ? "noopener" : null,
      download: o.download }, o.href ? {} : act(o), o.attrs || {});
    return html`<a${attrs(a)}>${o.icon || ""}${text}</a>`;
  };
  EK.iconButton = function (kind, label, o) {
    o = o || {};
    var a = Object.assign({ type: "button", class: "icon-btn" + (o.cls ? " " + o.cls : ""), "aria-label": label,
      "aria-haspopup": o.haspopup, "aria-expanded": o.expanded }, act(o), o.attrs || {});
    return html`<button${attrs(a)}>${EK.gl(kind, o.size || 20)}</button>`;
  };

  /** Notice: info, warning, error; one line and an optional action. */
  EK.notice = function (kind, text, action) {
    var k = kind === "error" ? "critical" : kind;
    return html`<div class="notice notice-${kind}" role="${kind === "error" ? "alert" : "status"}">${EK.icon(k, 20)}
      <span class="notice-text">${text}</span>${action ? EK.button(action.text, Object.assign({ kind: "quiet", size: "s" }, action)) : ""}</div>`;
  };

  /** TextInput: label, value, hint or error. */
  EK.textInput = function (o) {
    var id = o.id || ("in-" + Math.random().toString(36).slice(2, 8));
    var msg = o.invalid ? html`<span class="field-msg is-error" id="${id}-msg">${EK.icon("critical", 16)}${o.invalid}</span>`
      : o.hint ? html`<span class="field-msg" id="${id}-msg">${o.hint}</span>` : "";
    var tag = o.multiline ? "textarea" : "input";
    var a = { id: id, name: o.name, type: o.multiline ? null : (o.type || "text"), class: "input" + (o.mono ? " mono" : ""),
      placeholder: o.placeholder, "aria-invalid": o.invalid ? "true" : null, "aria-describedby": msg ? id + "-msg" : null,
      autocomplete: o.autocomplete || "off", spellcheck: o.mono ? "false" : null, inputmode: o.inputmode,
      "data-change": o.change, "data-input": o.input, "data-arg": o.arg, rows: o.rows, required: o.required, maxlength: o.maxlength };
    var control = o.multiline ? html`<textarea${attrs(a)}>${o.value || ""}</textarea>` : html`<input${attrs(Object.assign(a, { value: o.value == null ? "" : o.value }))}>`;
    void tag;
    return html`<div class="field"${attrs({ style: o.width ? "max-width:" + o.width + "px" : null })}>
      <label class="field-label" for="${id}">${o.label}</label>${control}${msg}</div>`;
  };

  /** NumberWithUnit: a number in either decimal mark, its unit beside it. */
  EK.numberUnit = function (o) {
    var id = o.id || ("nu-" + Math.random().toString(36).slice(2, 8));
    var msg = o.invalid ? html`<span class="field-msg is-error" id="${id}-msg">${EK.icon("critical", 16)}${o.invalid}</span>`
      : o.hint ? html`<span class="field-msg" id="${id}-msg">${o.hint}</span>` : "";
    return html`<div class="field number-unit"${attrs({ style: o.width ? "width:" + o.width + "px" : null })}>
      <label class="field-label" for="${id}">${o.label}</label>
      <span class="nu-box${o.invalid ? " is-error" : ""}"><input${attrs({ id: id, type: "text", inputmode: "decimal", value: o.value == null ? "" : o.value,
        "aria-invalid": o.invalid ? "true" : null, "aria-describedby": msg ? id + "-msg" : null, "data-change": o.change, "data-arg": o.arg, name: o.name })}>
      <span class="nu-unit">${o.unit}</span></span>${msg}</div>`;
  };

  EK.label = function (text, cls) { return html`<span class="type-label${cls ? " " + cls : ""}">${text}</span>`; };

  /** The page title block: kicker, the title, an optional line, an optional thing on the right. */
  EK.titleBlock = function (kicker, title, sub, right) {
    return html`<div class="title-block"><div class="title-main">${kicker ? EK.label(kicker) : ""}
      <h1 class="type-display" id="page-title" tabindex="-1">${EK.figures(title)}</h1>${sub ? html`<p class="type-body ink-2">${sub}</p>` : ""}</div>${right || ""}</div>`;
  };

  // ------------------------------------------------------------------ the verdict mark
  /** VerdictMark: one shape per answer, so colour is never the only cue: use, keep, worse, none, open, error; and, of a run
      that is silent or gone, silent (!) and gone (a cross), filled, on their tints. */
  EK.verdictMark = function (kind, size, onAccent) {
    var ink = onAccent ? "var(--on-accent)" : "var(--ink-1)", g;
    if (kind === "use") g = '<circle cx="20" cy="20" r="18" style="fill:' + ink + '"/><path d="M11.5 20.5l5.5 5.5 11.5-12" fill="none" style="stroke:var(--accent)" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>';
    else if (kind === "keep") g = '<circle cx="20" cy="20" r="17" fill="none" style="stroke:' + ink + '" stroke-width="2.6"/><path d="M12 16h16M12 24h16" style="stroke:' + ink + '" stroke-width="2.8" stroke-linecap="round"/>';
    else if (kind === "worse") g = '<circle cx="20" cy="20" r="17" style="fill:var(--surface-page);stroke:' + ink + '" stroke-width="2.6"/><path d="M13 13l14 14M27 13L13 27" style="stroke:' + ink + '" stroke-width="3" stroke-linecap="round"/>';
    else if (kind === "none") g = '<circle cx="20" cy="20" r="17" fill="none" style="stroke:' + ink + '" stroke-width="2.6" stroke-dasharray="4 4"/><circle cx="20" cy="20" r="3.5" style="fill:' + ink + '"/>';
    else if (kind === "error") g = '<circle cx="20" cy="20" r="18" style="fill:var(--critical-tint)"/><path d="M13 13l14 14M27 13L13 27" style="stroke:var(--critical)" stroke-width="3" stroke-linecap="round"/>';
    else if (kind === "silent") g = '<circle cx="20" cy="20" r="19" style="fill:var(--warning)"/><path d="M20 10v12M20 28.5v.2" fill="none" style="stroke:var(--warning-tint)" stroke-width="4" stroke-linecap="round"/>';
    else if (kind === "gone") g = '<circle cx="20" cy="20" r="19" style="fill:var(--critical)"/><path d="M13.5 13.5l13 13M26.5 13.5l-13 13" style="stroke:var(--critical-tint)" stroke-width="3.6" stroke-linecap="round"/>';
    else g = '<circle cx="20" cy="20" r="17" fill="none" style="stroke:' + ink + '" stroke-width="2.6"/><path d="M20 10v10l6 4" fill="none" style="stroke:' + ink + '" stroke-width="2.6" stroke-linecap="round"/>';
    var s = size || 40;
    return raw('<svg class="verdict-mark" width="' + s + '" height="' + s + '" viewBox="0 0 40 40" aria-hidden="true" focusable="false">' + g + "</svg>");
  };

  // ------------------------------------------------------------------ run timeline
  /** RunTimeline: rounds as segments, the final check last, filling while it adds runs.
      o: {rounds, done, running, check: [done, planned], stoppedAt, failed, queued, width} */
  EK.runTimeline = function (o) {
    var w = o.width || 420, rounds = Math.max(1, o.rounds || 1), gap = 3, ckW = w * 0.22;
    var seg = (w - ckW - gap * rounds) / rounds, x = 0, out = [];
    for (var r = 1; r <= rounds; r++) {
      var st;
      if (r <= (o.done || 0)) st = "fill:var(--ink-1)";
      else if (r === o.running) st = "fill:var(--accent);stroke:var(--ink-1);stroke-width:1.5";
      else st = "fill:none;stroke:var(--line-edge);stroke-width:1.2";
      if (o.failed && r === o.running) st = "fill:var(--critical-tint);stroke:var(--critical);stroke-width:1.5";
      if (o.stoppedAt && r > o.stoppedAt) st = "fill:none;stroke:var(--line-rule);stroke-width:1.2";
      out.push('<rect x="' + (x + 0.75).toFixed(1) + '" y="6.75" width="' + Math.max(1, seg - 1.5).toFixed(1) + '" height="10.5" rx="1" style="' + st + '"' +
        (r === o.running && !o.failed ? ' class="breathe"' : "") + "/>");
      x += seg + gap;
    }
    out.push('<rect x="' + (x + 0.75).toFixed(1) + '" y="6.75" width="' + (ckW - 1.5).toFixed(1) + '" height="10.5" rx="1" style="fill:none;stroke:var(--line-edge);stroke-width:1.2"/>');
    if (o.check && o.check[1]) {
      out.push('<rect x="' + (x + 0.75).toFixed(1) + '" y="6.75" width="' + ((ckW - 1.5) * Math.min(1, o.check[0] / o.check[1])).toFixed(1) + '" height="10.5" rx="1" style="fill:var(--ink-1)"/>');
    }
    out.push('<text x="' + x.toFixed(1) + '" y="34" style="fill:var(--ink-2);font:500 12px var(--sans)">final check</text>');
    if (o.queued) out.push('<text x="0" y="34" style="fill:var(--ink-2);font:500 12px var(--sans)">queued</text>');
    var aria = (o.queued ? "Queued; " : "") + (o.done || 0) + " of " + rounds + " rounds done" + (o.running ? ", round " + o.running + " running" : "") +
      (o.check ? ", final check " + o.check[0] + " of " + o.check[1] + " runs" : "");
    return raw('<svg class="run-timeline" width="100%" height="38" viewBox="0 0 ' + w + ' 38" preserveAspectRatio="none" role="img" aria-label="' + EK.esc(aria) + '" style="max-width:' + w + 'px">' + out.join("") + "</svg>");
  };

  // ------------------------------------------------------------------ the likely range
  /** IntervalStrip (RangeStrip): the range as a band through today, the estimate as a dot,
      BOTH ends of the range marked "low end" and "high end" with the same weight. The range is the
      90 % range (`o.name`, one decimal: its low end is the verdict's "at least" / "at worst", decision 15);
      a comparison written before A1 passes its own `{ name: "95 % range", digits: 2 }`.
      Values are improvements in percent: positive is better. */
  EK.intervalStrip = function (mean, lo, hi, o) {
    o = o || {};
    var name = o.name || EK.RANGE_NAME, digits = o.digits == null ? 1 : o.digits;
    var w = o.width || 440, ink = o.onAccent ? "var(--on-accent)" : "var(--ink-1)", sub = o.onAccent ? "var(--on-accent)" : "var(--ink-2)";
    var has = lo != null && hi != null;
    var vals = [mean].concat(has ? [lo, hi] : []);
    var a = Math.floor(Math.min(-2, Math.min.apply(null, vals) - 0.6)), b = Math.ceil(Math.max(3, Math.max.apply(null, vals) + 0.6));
    var l = 14, r = 14, y = 34;
    function X(v) { return l + (v - a) / (b - a) * (w - l - r); }
    var out = ['<line x1="' + l + '" y1="' + y + '" x2="' + (w - r) + '" y2="' + y + '" style="stroke:' + sub + '" stroke-width="1" opacity=".6"/>'];
    var step = b - a <= 8 ? 1 : b - a <= 16 ? 2 : b - a <= 40 ? 5 : 10;
    for (var v = a; v <= b; v++) {
      if (v % step) continue;
      out.push('<line x1="' + X(v).toFixed(1) + '" y1="' + (y - 3) + '" x2="' + X(v).toFixed(1) + '" y2="' + (y + 3) + '" style="stroke:' + sub + '" stroke-width="1"/>');
      if (v !== 0) out.push('<text x="' + X(v).toFixed(1) + '" y="' + (y + 18) + '" text-anchor="middle" style="fill:' + sub + ';font:500 11px var(--mono)">' + (v > 0 ? "+" : "−") + Math.abs(v) + "</text>");
    }
    out.push('<line x1="' + X(0).toFixed(1) + '" y1="' + (y - 16) + '" x2="' + X(0).toFixed(1) + '" y2="' + (y + 8) + '" style="stroke:' + ink + '" stroke-width="2"/>' +
      '<text x="' + X(0).toFixed(1) + '" y="' + (y + 20) + '" text-anchor="middle" style="fill:' + ink + ';font:700 11px var(--sans)">today</text>');
    if (has) {
      out.push('<rect x="' + X(lo).toFixed(1) + '" y="' + (y - 7) + '" width="' + Math.max(1, X(hi) - X(lo)).toFixed(1) + '" height="14" rx="2" style="fill:' + ink + ';fill-opacity:.16;stroke:' + ink + '" stroke-width="1.5"/>');
      var close = X(hi) - X(lo) < 44;
      [[lo, "low end", close ? "end" : "middle"], [hi, "high end", close ? "start" : "middle"]].forEach(function (e) {
        out.push('<path d="M' + X(e[0]).toFixed(1) + " " + (y - 9) + ' l-5 -8 h10 z" style="fill:' + ink + '"/>' +
          '<text x="' + X(e[0]).toFixed(1) + '" y="' + (y - 21) + '" text-anchor="' + e[2] + '" style="fill:' + ink + ';font:700 11px var(--sans)">' + e[1] + "</text>");
      });
    }
    if (mean != null) out.push('<circle cx="' + X(mean).toFixed(1) + '" cy="' + y + '" r="6" style="fill:' + ink + ";stroke:" + (o.onAccent ? "var(--accent)" : "var(--surface-panel)") + '" stroke-width="2"/>');
    var aria = mean == null ? "No estimate yet" : "Estimate " + EK.better(mean, digits) +
      (has ? ", " + name + " from " + EK.better(lo, digits) + " to " + EK.better(hi, digits) : ", no range from one case");
    return html`<div class="interval-strip${o.onAccent ? " on-accent" : ""}"${attrs({ style: "max-width:" + w + "px" })}>
      ${raw('<svg width="100%" height="58" viewBox="0 0 ' + w + ' 58" role="img" aria-label="' + EK.esc(aria) + '" style="display:block;overflow:visible">' + out.join("") + "</svg>")}
      ${o.compact ? "" : html`<div class="strip-caption type-small"><span>← worse</span><span>better →</span></div>`}</div>`;
  };
  /** The range in one sentence, both ends, to one decimal as the verdict's sentence: "90 % range from
      4.5 % better to 8.0 % better", its low end the sentence's "at least" / "at worst" to the digit
      (decision 15). A comparison written before A1 passes its own name and digits ("95 % range", 2). */
  EK.rangeWords = function (lo, hi, name, digits) {
    if (lo == null || hi == null) return "One case: a number, no range.";
    var d = digits == null ? 1 : digits;
    return (name || EK.RANGE_NAME) + " from " + EK.better(lo, d) + " to " + EK.better(hi, d);
  };
  /** What a person is shown of a final check's range: `range90` (A1's 90 % range) as
      `[mean, low, high, name, digits]`; a comparison written before A1, which has only its 95 %
      interval (`ci95`), keeps it in its own words; null without a range. A pick's check (`EK.isPick`)
      shows the server's range at its own level (`range_pct`, named `range_name`, "98 % range"), whose low
      end is its sentence's "at least" (`bound_pct`), and none for a measure that moved the same on every
      held-back case (`tied`). */
  EK.RANGE_NAME = "90 % range";
  EK.shownRange = function (f) {
    if (!f || f.mean == null) return null;
    if (EK.isPick && EK.isPick(f)) return f.range_pct ? [f.mean, f.range_pct[0], f.range_pct[1], f.range_name || "Range", 1] : null;
    if (f.range90) return [f.mean, f.range90[0], f.range90[1], EK.RANGE_NAME, 1];
    if (f.ci95) return [f.mean, f.ci95[0], f.ci95[1], "95 % range", 2];
    return null;
  };
  /** The strip of a `shownRange` array, in its own name and digits. */
  EK.rangeStrip = function (r, o) {
    return EK.intervalStrip(r[0], r[1], r[2], Object.assign({ name: r[3], digits: r[4] }, o || {}));
  };

  // ------------------------------------------------------------------ cards and menus
  /** A menu of buttons (role=menu), opened by a 44 px "more" button. items: [{text, act, arg, danger}] or null (separator). */
  EK.menu = function (label, items, id) {
    var out = items.map(function (it) {
      if (!it) return raw('<div role="separator" class="menu-sep"></div>');
      return html`<button type="button" role="menuitem" class="menu-item${it.danger ? " danger" : ""}"${attrs(act(it))}>${it.text}</button>`;
    });
    return html`<div class="menu" role="menu" aria-label="${label}"${attrs({ id: id })} hidden>${out}</div>`;
  };

  /** StudyCard: name, state and its mark; Pepper shows the phase; the menu holds the study's actions.
      c: {slug, name, kicker, kickerTone, head, sub, mark, pepper, timeline, range, actions, href, menu, archived} */
  EK.studyCard = function (c) {
    var menuId = "menu-" + c.slug;
    var vis = "";
    if (c.timeline) vis = html`<div class="card-vis">${EK.runTimeline(Object.assign({ width: 300 }, c.timeline))}</div>`;
    if (c.range) vis = html`<div class="card-vis">${EK.rangeStrip(c.range, { width: 334, compact: true })}</div>`;
    var actions = (c.actions || []).length ? html`<div class="card-actions">${c.actions.map(function (a) {
      return EK.button(a.text, Object.assign({ kind: a.kind || "secondary", size: "s" }, a));
    })}</div>` : "";
    return html`<article class="study-card${c.archived ? " is-archived" : ""}" data-slug="${c.slug}">
      <div class="card-top">${c.mark ? EK.verdictMark(c.mark, 32) : ""}
        <div class="card-names"><span class="type-label${c.kickerTone ? " tone-" + c.kickerTone : ""}">${c.kicker}</span>
          <h2 class="type-heading"><a class="card-link" href="${c.href}">${c.name}</a></h2></div>
        ${c.menu ? html`<div class="menu-wrap">${EK.iconButton("more", "More for " + c.name, { act: "menu", arg: menuId, haspopup: "menu", expanded: "false", cls: "card-more" })}
          ${EK.menu("Study", c.menu, menuId)}</div>` : ""}</div>
      <div class="card-mid"><div class="card-words"><p class="type-body home-head">${EK.figures(c.head || "")}</p>
        ${c.why ? html`<p class="type-small card-why">${c.why}</p>` : ""}
        ${c.sub ?html`<p class="type-small ink-2">${c.sub}</p>` : ""}
        ${c.note ? html`<p class="type-small home-note">${EK.figures(c.note)}</p>` : ""}</div>
        ${c.pepper ? html`<div class="card-pepper">${EK.pepper(c.pepper, 48)}</div>` : ""}</div>${vis}${actions}</article>`;
  };

  // ------------------------------------------------------------------ Start a study
  /** DropZone: empty, dragging, reading, read, refused. o: {id, title, sub, state, accept, multiple, folder, act} */
  EK.dropZone = function (o) {
    var state = o.state || "empty", inner;
    if (state === "reading") {
      inner = html`<p class="type-body strong">${o.title}</p><div class="progress" aria-hidden="true"><div class="progress-fill breathe" style="width:${Math.round((o.frac || 0.3) * 100)}%"></div></div>`;
    } else if (state === "refused") {
      inner = html`${EK.icon("critical", 24)}<p class="type-body strong">${o.title}</p><p class="type-small ink-2">${o.sub || ""}</p>`;
    } else if (state === "read") {
      inner = html`<span class="tone-good">${EK.gl("check", 24)}</span><p class="type-body strong">${o.title}</p><p class="type-small ink-2">${o.sub || ""}</p>`;
    } else {
      inner = html`<span class="ink-2">${EK.gl("drop", 28)}</span><p class="type-body strong">${o.title}</p><p class="type-small ink-2">${o.sub || ""}</p>`;
    }
    return html`<div class="drop-zone is-${state}" role="group" aria-label="${o.label || o.title}"${attrs({ id: o.id, "data-drop": o.drop })}>${inner}
      <input type="file" class="sr-only" tabindex="-1"${attrs({ accept: o.accept, multiple: !!o.multiple, "data-change": o.change, id: o.id ? o.id + "-file" : null, "aria-hidden": "true" })}></div>`;
  };

  /** CaseStrip: one bar per case, taller for a larger case; held-back cases filled; unreadable ones dashed. */
  EK.caseStrip = function (cases, o) {
    o = o || {};
    var n = cases.length;
    if (!n) return "";
    var w = o.width || 700, phone = !!o.phone, gap = n > 30 ? 2 : phone ? 6 : 10;
    var bw = Math.max(2, (w - gap * (n - 1)) / n);
    var sizes = cases.map(function (c) { return c.size || 0; }), lo = Math.min.apply(null, sizes), hi = Math.max.apply(null, sizes);
    var out = [], held = 0;
    cases.forEach(function (c, i) {
      var h = hi > lo ? 18 + (c.size - lo) / (hi - lo) * 34 : 34, x = i * (bw + gap), st;
      if (c.refused) st = 'style="fill:var(--critical-tint);stroke:var(--critical)" stroke-width="1.5" stroke-dasharray="3 2"';
      else if (c.held) { st = 'style="fill:var(--ink-1)"'; held++; }
      else st = 'style="fill:var(--surface-page);stroke:var(--line-edge)" stroke-width="1.4"';
      out.push('<rect x="' + x.toFixed(1) + '" y="' + (56 - h).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + h.toFixed(1) + '" ' + st + "><title>" + EK.esc(c.name) + "</title></rect>");
      if (n <= 16 && (!phone || c.held || c.refused)) {
        out.push('<text x="' + (x + bw / 2).toFixed(1) + '" y="72" text-anchor="middle" style="fill:var(--ink-2);font:500 ' + (phone ? 10 : 11) + 'px var(--mono)">' + EK.esc(c.short || c.name.slice(0, 3)) + "</text>");
      }
    });
    var aria = n + " cases by size; " + held + " held back for the final check";
    return html`${raw('<svg class="case-strip" width="100%" height="76" viewBox="0 0 ' + w + ' 76" preserveAspectRatio="none" role="img" aria-label="' + EK.esc(aria) + '" style="max-width:' + w + 'px">' + out.join("") + "</svg>")}
      <div class="legend type-small ink-2"><span><svg width="10" height="14" aria-hidden="true"><rect x="1" y="1" width="8" height="12" style="fill:var(--surface-page);stroke:var(--line-edge)" stroke-width="1.4"/></svg>learns from</span>
      <span><svg width="10" height="14" aria-hidden="true"><rect x="0" y="0" width="10" height="14" style="fill:var(--ink-1)"/></svg>held back</span>${o.sized ? html`<span>taller: larger case</span>` : ""}</div>`;
  };

  /** A case's key among the views: its file name without folder or extension (the Tries digest
      names a case `c0-20`, the study's case rows `c0-20.json`, a run `cases/c0-20.json`). */
  function caseKey(n) { return String(n).replace(/\\/g, "/").split("/").pop().replace(/\.[A-Za-z0-9]+$/, ""); }
  EK.caseKey = caseKey;
  /** The group of each case, by `caseKey`: from `d.by_case` (rows with `name` and `group`: a
      per-group run's), else `d.case_rows` (the study's case rows, whose `group` is groups.json's). */
  EK.caseGroups = function (d) {
    var out = {}, base = caseKey;
    ((d && d.by_case) || []).forEach(function (r) { if (r && r.name && r.group) out[base(r.name)] = String(r.group); });
    ((d && d.case_rows) || []).forEach(function (r) { if (r && r.name && r.group && !(base(r.name) in out)) out[base(r.name)] = String(r.group); });
    return out;
  };
  /** CasesBadges: the part of casesView that draws each case's group, a small pill before its row.
      o: {cases (the rows' names, in order), Y (a row's middle), x (the pill's left), w (its width), phone}.
      Without `o`, one pill per case that has a group, stacked: what the badges say. Empty without groups. */
  EK.casesBadges = function (d, o) {
    var groups = EK.caseGroups(d), names = Object.keys(groups);
    if (!names.length) return "";
    o = o || {};
    var cases = o.cases || names, phone = !!o.phone, w = o.w || (phone ? 48 : 78), x = o.x || 4;
    var Y = o.Y || function (i) { return 12 + i * 22; }, most = phone ? 6 : 11, out = [];
    cases.forEach(function (cs, i) {
      var g = groups[caseKey(cs)];
      if (!g) return;
      var text = g.length > most ? g.slice(0, most - 1) + "…" : g, y = Y(i);
      out.push('<g class="case-badge"><rect x="' + x + '" y="' + (y - 9).toFixed(1) + '" width="' + w + '" height="18" rx="9" style="fill:var(--surface-wash);stroke:var(--line-edge)" stroke-width="1"/>' +
        '<text x="' + (x + w / 2) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="middle" style="fill:var(--ink-2);font:600 ' + (phone ? 10 : 11) + 'px var(--sans)">' + EK.esc(text) + "<title>" + EK.esc("Kind of case: " + g) + "</title></text></g>");
    });
    return out.join("");
  };

  /** KindChoice: a radio group drawn as cards. options: [{value, title, sub, disabled}] */
  EK.kindChoice = function (name, legend, options, selected, change, tight) {
    var out = options.map(function (op) {
      var on = op.value === selected;
      return html`<label class="choice-card${on ? " is-on" : ""}${op.disabled ? " is-disabled" : ""}">
        <input type="radio" class="sr-only" name="${name}" value="${op.value}"${attrs({ checked: on, disabled: !!op.disabled, "data-change": change })}>
        <svg class="radio-dot" width="20" height="20" aria-hidden="true"><circle cx="10" cy="10" r="8.5" fill="none" style="stroke:var(--ink-1)" stroke-width="1.8"/>${on ? raw('<circle cx="10" cy="10" r="4.5" style="fill:var(--ink-1)"/>') : ""}</svg>
        <span class="choice-words"><span class="choice-title">${op.title}</span>${op.sub ? html`<span class="type-small ink-2">${op.sub}</span>` : ""}</span></label>`;
    });
    return html`<fieldset class="choice-group${tight ? " is-tight" : ""}"><legend class="sr-only">${legend}</legend>${out}</fieldset>`;
  };

  /** A numbered block of Start a study: number, title, its control. */
  EK.fieldRow = function (num, title, body, aside) {
    return html`<section class="field-row"><span class="field-num" aria-hidden="true">${num}</span>
      <div class="field-row-head"><h2 class="type-heading">${title}</h2>${aside || ""}</div><span></span><div class="field-row-body">${body}</div></section>`;
  };

  // ------------------------------------------------------------------ Set up
  /** SummaryRow: complete, missing or open. o: {kicker, value, sub, state, action, act, arg} */
  EK.summaryRow = function (o) {
    var state = o.state || "complete", mk, btn;
    if (state === "missing") { mk = EK.icon("critical", 20); btn = EK.button(o.action || "Change", { kind: "primary", size: "s", act: o.act, arg: o.arg }); }
    else if (state === "open") { mk = html`<span class="accent-ink">${EK.gl("chev", 20)}</span>`; btn = EK.button(o.action || "Done", { kind: "secondary", size: "s", act: o.act, arg: o.arg }); }
    else if (state === "warning") { mk = EK.icon("warning", 20); btn = EK.button(o.action || "Change", { kind: "secondary", size: "s", act: o.act, arg: o.arg }); }
    else { mk = EK.icon("good", 20); btn = EK.button(o.action || "Change", { kind: "secondary", size: "s", act: o.act, arg: o.arg, label: (o.action || "Change") + " " + o.kicker.toLowerCase() }); }
    return html`<div class="summary-row is-${state}"><div class="summary-mark">${mk}</div>
      <div class="summary-words"><span class="type-label ink-2">${o.kicker}</span><p class="type-body strong">${EK.figures(o.value)}</p>
      ${o.sub ? html`<p class="type-small ink-2">${o.sub}</p>` : ""}</div>${btn}</div>`;
  };

  /** PlanBar: the whole time split into search and final check, rounds ticked off. Fits, thin, impossible.
      o: {state, rounds, searchH, checkH, head, left, right, aria} */
  EK.planBar = function (o) {
    var w = 1000, state = o.state || "fits", svg, overlay = null;
    if (state === "impossible") {
      svg = '<rect x="0.75" y="8.75" width="' + (w - 1.5) + '" height="18.5" rx="2" style="fill:var(--critical-tint);stroke:var(--critical)" stroke-width="1.5" stroke-dasharray="5 3"/>' +
        "";
      overlay = { left: 0, width: 100, text: o.barText || "No room for one full look", critical: true };
    } else {
      var total = Math.max(0.001, (o.searchH || 1) + (o.checkH || 0)), rounds = Math.max(1, o.rounds || 1);
      var sw = (w - 6) * (o.searchH || 1) / total, seg = (sw - 3 * (rounds - 1)) / rounds, parts = [];
      for (var r = 0; r < rounds; r++) {
        parts.push('<rect x="' + (r * (seg + 3) + 0.75).toFixed(1) + '" y="8.75" width="' + Math.max(1, seg - 1.5).toFixed(1) + '" height="18.5" rx="1" style="fill:var(--surface-page);stroke:var(--ink-1)" stroke-width="1.5"/>');
      }
      var cx = sw + 6;
      if (o.checkH) parts.push('<rect x="' + (cx + 0.75).toFixed(1) + '" y="8.75" width="' + Math.max(1, w - cx - 1.5).toFixed(1) + '" height="18.5" rx="1" style="fill:var(--ink-1)"/>');
      svg = parts.join("");
      var overlay = state === "thin" && o.barText ? { left: 0, width: sw / w * 100, text: o.barText } : null;
    }
    var ic = state === "fits" ? "" : EK.icon(state === "thin" ? "warning" : "critical", 20);
    return html`<div class="plan-bar is-${state}"><div class="plan-head">${ic}<span class="plan-title">${EK.figures(o.head || "")}</span></div>
      <div class="plan-track">${raw('<svg width="100%" height="34" viewBox="0 0 ' + w + ' 34" preserveAspectRatio="none" role="img" aria-label="' + EK.esc(o.aria || o.head || "") + '">' + svg + "</svg>")}
        ${overlay ? html`<span class="plan-over${overlay.critical ? " is-critical" : ""}" aria-hidden="true" style="left:${overlay.left}%;width:${overlay.width.toFixed(1)}%"><span>${overlay.text}</span></span>` : ""}</div>
      <div class="plan-caption type-small ink-2"><span>${o.left || ""}</span><span>${o.right || ""}</span></div></div>`;
  };

  /** InfoTip: the setting's plain help from its harness; its technical text behind More detail. */
  EK.infoTip = function (s, id, today, tries) {
    return html`<div class="info-tip" role="note" id="${id}" hidden><span class="info-title">${s.label || s.name}</span>
      ${s.help ? html`<span class="type-small">${s.help}</span>` : ""}
      <span class="type-small ink-2">Today: ${today}${tries ? " · tries " + tries : ""}</span>
      <span class="type-small ink-2">Its own name: <span class="mono">${s.name}</span></span>
      ${s.explain ? html`<details class="more-detail"><summary>More detail</summary><p class="type-small">${s.explain}</p></details>` : ""}</div>`;
  };

  /** SettingRow: name, its (i) right after it, recommended mark, the Tune · Fixed · Default switch, and its detail line. */
  EK.settingRow = function (s, mode, o) {
    o = o || {};
    var tipId = "tip-" + s.name.replace(/[^A-Za-z0-9_-]/g, "-");
    var opts = [["tune", "Tune"], ["fixed", "Fixed"], ["default", "Default"]];
    var seg = opts.map(function (op) {
      var on = op[0] === mode;
      return html`<button type="button" role="radio" class="seg-btn${on ? " is-on" : ""}" aria-checked="${on ? "true" : "false"}"
        data-act="mode" data-arg="${s.name}" data-arg2="${op[0]}" tabindex="${on ? "0" : "-1"}">${op[1]}</button>`;
    });
    var rec = o.recommended ? html`<span class="rec type-small"><svg width="8" height="8" aria-hidden="true"><circle cx="4" cy="4" r="4" style="fill:var(--accent)"/></svg>recommended</span>` : "";
    return html`<div class="setting-row" data-setting="${s.name}"><div class="setting-words">
      <span class="setting-name-line"><span class="setting-name" id="name-${tipId}">${s.label || s.name}</span>
        <span class="info-wrap"><button type="button" class="info-btn" aria-label="What is “${s.label || s.name}”?" aria-expanded="false" aria-controls="${tipId}" data-act="info" data-arg="${tipId}">
          <span class="info-ring">${EK.gl("info", 18)}</span></button>${EK.infoTip(s, tipId, o.today, o.tries)}</span>${rec}</span>
      <span class="type-small ink-2">${o.detail || ""}</span>${o.extra || ""}</div>
      <div class="seg" role="radiogroup" aria-labelledby="name-${tipId}" data-key="segkey">${seg}</div></div>`;
  };

  /** ServiceChoice: the AI services as radio cards. */
  EK.serviceChoice = function (services, selected, change) {
    return EK.kindChoice("service", "Service", services, selected, change, true);
  };

  /** A drawer docked on the right (560 px for Set up, 420 px for Ask Pepper), full screen on a phone with Back; o.kicker: what it holds has
      a headline of its own, so its title is a small label. */
  EK.drawer = function (o) {
    return html`<div class="drawer-head">${EK.iconButton("back", o.backLabel || "Back to the page", { act: "drawer-close", cls: "phone-only" })}
      ${o.figure || ""}<div class="drawer-titles"><h2 class="${o.kicker ? "type-label ink-2" : "type-heading"}" id="drawer-title" tabindex="-1">${o.title}</h2>${o.sub ? html`<span class="type-small ink-2">${o.sub}</span>` : ""}</div>
      ${EK.iconButton("close", o.closeLabel || "Close", { act: "drawer-close", cls: "wide-only" })}</div>
      <div class="drawer-body"${attrs({ "aria-live": o.live ? "polite" : null })}>${o.body}</div>${o.foot ? html`<div class="drawer-foot">${o.foot}</div>` : ""}`;
  };

  // ------------------------------------------------------------------ Study
  /** ViewTabs: the Study page's tabs, `keys` in their order, with a count beside those `counts` has one for. */
  EK.viewTabs = function (current, counts, keys) {
    var out = keys.map(function (k) {
      var on = k === current, word = { overview: "Overview", combinations: "Combinations", settings: "Settings", code: "Code", cases: "Cases",
        run: "The run", tradeoff: "Trade-off", ai: "AI" }[k];
      return html`<button type="button" role="tab" class="tab${on ? " is-on" : ""}" id="tab-${k}" aria-selected="${on ? "true" : "false"}" aria-controls="view-panel"
        tabindex="${on ? "0" : "-1"}" data-act="view" data-arg="${k}" data-key="tabkey">${word}${counts && counts[k] != null ? html`<span class="tab-count">${counts[k]}</span>` : ""}</button>`;
    });
    return html`<div class="tabs" role="tablist" aria-label="Views">${out}</div>`;
  };

<<<<<<< HEAD
  /** ChosenChip: the one chosen combination, carried across the views. */
  /* The figure as the report says it: one decimal, the measure's direction (o.direction) -- and its
     name (o.of), when it is one of several -- and o.pct in place of the combination's own when the
     page has the verdict document's figure. */
  EK.chosenChip = function (c, o) {
    if (!c) return html`<span class="type-small ink-3 chip-hint">Click a dot to follow it</span>`;
    o = o || {};
    var pct = o.pct != null ? o.pct : c.pct;
    var said = c.failed || pct == null ? "did not finish" : EK.change(pct, o.direction) + (o.of ? " " + o.of : "");
    // After the final check's decision (o.after): its word on the checked one, no figure on any.
    var text = c.excluded ? html` · excluded: ${c.excluded}` : o.after != null ? html`${o.after ? " · " + o.after : ""}`
      : html` · ${said}<span class="wide-only"> on the cases it learned from, not checked</span>`;
    return html`<div class="chip"><svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="4.5" style="fill:var(--accent);stroke:var(--ink-1)" stroke-width="1.5"/></svg>
      <span class="chip-text"><span class="wide-only">Combination </span><span class="phone-only">No. </span>${c.n}${text}</span>
      <button type="button" class="chip-close" aria-label="Stop following combination ${c.n}" data-act="unchoose">${EK.gl("close", 14)}</button></div>`;
=======
  /** The sign of a run that goes: a pulse, or, when it is quiet, the calm ring. */
  EK.pulse = function (calm) { return calm ? html`<span class="calm" aria-hidden="true"></span>` : html`<span class="pulse breathe" aria-hidden="true"></span>`; };

  /** CompactStrip: the status strip in one row, on every tab but Overview: a pulse (o.live; o.note "quiet": the calm ring)
      or the mark, the state word (o.word), the headline (o.head, with o.tag), and one button or one link; in the tint of
      its note when that is silent or gone. */
  EK.compactStrip = function (o) {
    var acc = !!o.accent, size = EK.isPhone() ? 28 : 32;
    return html`<section class="compact-strip${acc ? " is-accent" : ""}${o.note === "silent" || o.note === "gone" ? " is-" + o.note : ""}" aria-label="Status">
      ${o.live ? EK.pulse(o.note === "quiet") : EK.verdictMark(o.mark, size, acc)}
      <div class="compact-words"><span class="type-label${o.tone === "accent" && !acc ? " accent-ink" : o.tone === "critical" || o.tone === "warning" ? " tone-" + o.tone : ""}">${o.word}</span>
        ${o.head ? html`<p class="compact-head">${EK.figures(o.head)}${o.tag ? html` <span class="strip-tag">${o.tag}</span>` : ""}</p>` : ""}</div>
      ${o.button ? EK.button(o.button.text, Object.assign({}, o.button, { size: "s", onAccent: acc })) : o.link ? EK.link(o.link.text, Object.assign({ cls: "compact-link" }, o.link)) : ""}</section>`;
  };

  // ------------------------------------------------------------------ the strip's parts
  /** Meter: a bar filled by `part` of `whole`, for the eye only (the figure is beside it); nothing without both.
      o: {accent, mark (a line across it, where that much of `whole` is)}. */
  EK.meter = function (part, whole, o) {
    if (part == null || !(whole > 0)) return "";
    o = o || {};
    return html`<span class="meter" aria-hidden="true"><i class="${o.accent ? "is-accent" : ""}" style="width:${share(part, whole)}%"></i>${o.mark != null ? html`<b style="left:${share(o.mark, whole)}%"></b>` : ""}</span>`;
  };
  /** Where `part` lies on an axis from 0 to `whole`, in percent of the axis; 0 on an axis without a length. */
  function share(part, whole) { return (!(whole > 0) ? 0 : Math.max(0, Math.min(1, part / whole)) * 100).toFixed(2); }

  /** InfoNote: the (i), a 24 px ring in a 44 px target, and its note in place while it is open. Pressing it
      is the page's act "note", with the note's id; `label` is what the button is called. */
  EK.infoNote = function (id, label, text, open) {
    return text ? html`${EK.infoButton(id, label, open)}${open ? EK.infoText(id, text) : ""}` : "";
  };
  /** Its two parts, where they do not stand side by side. */
  EK.infoButton = function (id, label, open) {
    return html`<button type="button" class="note-btn"${attrs({ "aria-label": label, "aria-expanded": open ? "true" : "false", "aria-controls": open ? "note-" + id : null,
      "data-act": "note", "data-arg": id })}><span class="note-ring" aria-hidden="true">i</span></button>`;
  };
  EK.infoText = function (id, text) { return html`<span class="info-note type-small" role="note" id="note-${id}">${text}</span>`; };

  /** Readouts: the strip's two to four figures. list: [{label, pre (a word before the value), value, of (smaller, after
      it), sub, info ({id, label, text, open}), tag, meter ([part, whole, mark]), dim (a value that says it is not known)}]; null
      entries are left out. A value of words that would wrap (a study's name, *No answer yet* as one of four) is set smaller.
      o.cls: "is-hero", "is-pair" or "is-after" on a phone; "is-told" when the first one's sub is a sentence of any length. */
  EK.readouts = function (list, o) {
    var reads = (list || []).filter(Boolean);
    if (!reads.length) return "";
    return html`<dl class="reads n${reads.length} ${(o && o.cls) || ""}">${reads.map(function (r) {
      var note = r.info ? EK.infoNote(r.info.id, r.info.label, r.info.text, r.info.open) : "";
      return html`<div class="read"><dt class="type-label">${r.label}</dt><dd>
        <span class="read-value${r.pre ? " has-pre" : ""}${r.dim ? " is-dim" : ""}${String(r.value).length > (reads.length > 3 ? 12 : 22) ? " is-long" : ""}">${r.pre ? html`<span class="of">${r.pre}</span> ` : ""}${r.value}${r.of ? html` <span class="of">${r.of}</span>` : ""}</span>
        ${r.meter ? EK.meter(r.meter[0], r.meter[1], { accent: true, mark: r.meter[2] }) : ""}${r.sub || note ? html`<span class="read-sub">${r.sub || ""} ${note}</span>` : ""}
        ${r.tag ? html`<span class="strip-tag">${r.tag}</span>` : ""}</dd></div>`;
    })}</dl>`;
  };

  /** The width of a character of the timelines' labels (12 px mono), and where a label as wide as its text stands so
      that its middle is at `x` percent of an axis `width` px wide and no end is off it: {left, right (px), style}. */
  var CHAR = 7.3;
  function labelAt(x, text, width) {
    var w = text.length * CHAR, mid = x / 100 * width, left = Math.max(0, Math.min(width - w, mid - w / 2));
    return { left: left, right: left + w, style: "left:" + x + "%;transform:translateX(-" + ((mid - left) / w * 100).toFixed(1) + "%)" };
  }
  /** Where a label stands that is beside `x` percent of that axis, on its right or (`side` "left") its left: 8 px from
      it, and no end off the axis. */
  function labelBeside(x, text, width, side) {
    var w = text.length * CHAR, px = x / 100 * width, want = side === "left" ? px - 8 - w : px + 8, left = Math.max(0, Math.min(width - w, want));
    return { left: left, right: left + w, style: left < want ? "right:0" : left > want ? "left:0%"
      : "left:" + x + "%;" + (side === "left" ? "margin-left:-8px;transform:translateX(-100%)" : "margin-left:8px") };
  }
  /** "rounds 1 to 5", "round 6", from the segments of one state in their order; the starting point and the final check by name. */
  function segmentWords(segments) {
    var out = [], rounds = segments.filter(function (s) { return !s.check && s.round > 0; });
    if (segments.some(function (s) { return s.round === 0; })) out.push("the starting point");
    if (rounds.length) out.push(rounds.length === 1 ? "round " + rounds[0].round : "rounds " + rounds[0].round + " to " + rounds[rounds.length - 1].round);
    if (segments.some(function (s) { return s.check; })) out.push("the final check");
    return out.join(" and ");
  }
  function inState(segments, state) { return segments.filter(function (s) { return s.state === state; }); }

  /** LiveTimeline: the run to scale in time (the status document's `timeline`): the rounds done filled, the running one
      filled as its stage's runs finish, the planned ones dashed, the final check hatched; *now*, and the end with its band
      as wide as give or take; the best so far per round (`steps`) riding above.
      A run that is `silent` (its `note`) is frozen at its last report (`last_s`): what runs is filled and the best's line
      drawn up to there, the time from there to now is hatched, the rest greyed. One that is `gone` has a cut mark where the
      round it ended in does (else where it was last heard of), and nothing after it.
      o: {segments, now_s, eta, steps, started (the label on the left), words ({now: the label where it stands, best:
      since when the best has stood, last: the label at the last report, cut: the label at the cut mark}), last_s, note
      (`life.note`), width (px, for the labels: one that would overlap another is left out), phone}. What it returns is
      `noted` when `words.best` is on it. On a phone there are no numbers, and the right label says where the check is. */
  EK.liveTimeline = function (o) {
    var segments = o.segments || [], eta = o.eta || {}, words = o.words || {}, width = o.width || 1168, phone = !!o.phone;
    var axis = Math.max.apply(null, segments.map(function (s) { return s.end_s; }).concat([eta.to_s, eta.at_s, o.now_s, 0]).filter(isFinite));
    if (!segments.length || !(axis > 0)) return "";
    function at(s) { return share(s, axis); }
    var silent = o.note === "silent", gone = o.note === "gone", last_s = silent && o.last_s != null ? o.last_s : o.now_s;
    var out = [], noted = false, hasEnd = eta.at_s != null && !!eta.words, give = eta.spread_s != null ? EK.duration(eta.spread_s) : "";
    var check = segments.filter(function (s) { return s.check; })[0];

    // The best so far: a line above the segments, up to now or the last report (while the check runs, up to where the search ended).
    var until = last_s != null && check && check.state !== "planned" ? Math.min(last_s, check.start_s) : last_s;
    var steps = (o.steps || []).filter(function (p) { return p.pct != null && p.s != null; });
    if (steps.length) {
      var pcts = steps.map(function (p) { return p.pct; }), low = Math.min.apply(null, pcts), high = Math.max.apply(null, pcts);
      var top = phone ? 3 : 4, foot = phone ? 24 : 34;
      var y = function (pct) { return high > low ? foot - (pct - low) / (high - low) * (foot - top) : foot; };
      var last = steps[steps.length - 1], to = until != null && until > last.s ? until : last.s, path = "M" + at(steps[0].s) + "," + y(steps[0].pct).toFixed(1);
      steps.slice(1).forEach(function (p) { path += "H" + at(p.s) + "V" + y(p.pct).toFixed(1); });
      out.push(html`<svg class="tl-rider" viewBox="0 0 100 ${phone ? 26 : 36}" preserveAspectRatio="none" aria-hidden="true" focusable="false"><path d="${path + "H" + at(to)}"></path></svg>
        <span class="tl-dot" style="left:${at(to)}%;top:${y(last.pct).toFixed(1)}px"></span>`);
      var said = words.best ? "best so far · " + words.best : "", dot = at(to) / 100 * width + 14;
      noted = !!said && !phone && dot + said.length * CHAR <= width;
      // Beside the dot, and never down in the row of the check's label (a best of several goals can fall).
      if (noted) out.push(html`<span class="tl-note" style="left:calc(${at(to)}% + 14px);top:${Math.min(4, y(last.pct) - 8).toFixed(1)}px">${said}</span>`);
    }

    if (hasEnd && eta.from_s != null && eta.to_s != null) out.push(html`<span class="tl-band" style="left:${at(eta.from_s)}%;width:${share(eta.to_s - eta.from_s, axis)}%"></span>`);
    segments.forEach(function (s) {
      var w = share(s.end_s - s.start_s, axis), px = w / 100 * width, gap = px > 12 ? 3 : 1;
      var number = !s.check && s.round > 0 && !phone && !(silent && s.state === "running") && !((silent || gone) && s.state === "planned") && px - gap - 4 >= String(s.round).length * CHAR ? s.round : "";
      var fill = silent && s.state === "running" && last_s != null ? html`<i style="width:${share(last_s - s.start_s, s.end_s - s.start_s)}%"></i>`
        : (s.state === "running" || s.state === "cut") && s.runs_done != null && s.runs_planned > 0 ? html`<i style="width:${share(s.runs_done, s.runs_planned)}%"></i>` : "";
      out.push(html`<span class="tl-seg is-${s.state}${s.check ? " is-check" : ""}" style="left:${at(s.start_s)}%;width:calc(${w}% - ${gap}px)">${fill}${fill && number ? html`<b>${number}</b>` : number}</span>`);
    });
    var cut = inState(segments, "cut").slice(-1)[0], cut_s = gone ? (cut ? cut.end_s : o.now_s) : null;
    if (silent && last_s != null && o.now_s != null) out.push(html`<span class="tl-gap" style="left:${at(last_s)}%;width:${share(o.now_s - last_s, axis)}%"></span><span class="tl-last" style="left:${at(last_s)}%"></span>`);
    if (cut_s != null) out.push(html`<svg class="tl-cut" style="left:${at(cut_s)}%" viewBox="0 0 14 38" preserveAspectRatio="none" aria-hidden="true" focusable="false"><path d="M7 0 L2 8 L12 16 L2 24 L12 32 L7 38"></path></svg>`);
    if (o.now_s != null && !gone) out.push(html`<span class="tl-now" style="left:${at(o.now_s)}%"></span>`);
    if (hasEnd) out.push(html`<span class="tl-end" style="left:${at(eta.at_s)}%"></span>`);

    // The labels, the most important first: the end, now, the start; silent, now, the last report, the start; gone, the cut.
    var taken = [];
    function label(text, place, cls) {
      if (!text || taken.some(function (t) { return place.left < t.right + CHAR && place.right + CHAR > t.left; })) return;
      taken.push(place);
      out.push(html`<span class="tl-label${cls || ""}" style="${place.style}">${text}</span>`);
    }
    var endWords = phone ? (check ? "check" : "") : hasEnd ? (give ? eta.words + " ± " + give : "about " + eta.words) : "";
    function atRight(text, cls) { label(text, { left: width - text.length * CHAR, right: width, style: "right:0" }, cls); }
    if (!silent && !gone) atRight(endWords, phone ? "" : " is-strong");
    if (cut_s != null && words.cut) label(words.cut, labelAt(at(cut_s), words.cut, width), " is-cut");
    if (o.now_s != null && words.now && !gone) label(words.now, silent ? labelBeside(at(o.now_s), words.now, width) : labelAt(at(o.now_s), words.now, width), " is-strong");
    if (silent && last_s != null && words.last) label(words.last, labelBeside(at(last_s), words.last, width, "left"), " is-last");
    if (o.started) label(o.started, labelAt(0, o.started, width));
    if (silent) atRight("end not known", "");
    if (check && !phone && !((silent || gone) && check.state === "planned")) {
      // Above the check, clear of the now line that reaches up to it.
      var name = "final check", over = labelAt(at(check.end_s == null ? check.start_s : (check.start_s + check.end_s) / 2), name, width), now = o.now_s != null ? at(o.now_s) / 100 * width : -CHAR;
      if (now > over.left - CHAR && now < over.right + CHAR) {
        over = now + CHAR + name.length * CHAR <= width ? { style: "left:" + at(o.now_s) + "%;margin-left:" + CHAR + "px" }
          : { style: "left:" + at(o.now_s) + "%;margin-left:-" + CHAR + "px;transform:translateX(-100%)" };
      }
      out.push(html`<span class="tl-label is-above" style="${over.style}">${name}</span>`);
    }

    var told = [["done", "done"], ["cut", "cut off"], ["running", "running"], gone ? [] : ["planned", "to come"]].map(function (k) {
      var is = inState(segments, k[0]);
      return is.length ? segmentWords(is) + " " + k[1] : "";
    }).filter(Boolean).join(", ");
    var ends = silent ? [[words.last, words.now].filter(Boolean).join(", "), "end not known"] : gone ? [words.cut, "nothing after it"]
      : [hasEnd ? "ends " + (give ? eta.words + " give or take " + give : "about " + eta.words) : ""];
    var aria = "Timeline: " + [told].concat(ends).filter(Boolean).join("; ") + "." + (words.best ? " Best so far: " + words.best + "." : "");
    var line = html`<div class="tl${phone ? " is-phone" : ""}${silent || gone ? " is-" + o.note : ""}" role="img" aria-label="${aria}">${out}</div>`;
    line.noted = noted;
    return line;
  };

  /** RanTimeline: how a run ran, to scale: its rounds, then the final check, with when it started and ended. What is planned
      and never ran is left out; of a live run it is what ran up to now, of a silent one up to its last report (`last_s`).
      o: {segments, started, ended, now_s (a live run's *now*, where its axis ends), last_s, check (how long the final check took, in
      words), width (px: with it the search is named, and of two labels that would overlap the right one stays)}. */
  EK.ranTimeline = function (o) {
    var live = o.now_s != null, until = live && o.last_s != null ? Math.min(o.last_s, o.now_s) : o.now_s;
    var ran = (o.segments || []).filter(function (s) { return s.state !== "planned" && !(live && s.start_s > until); });
    if (!ran.length) return "";
    var axis = live ? o.now_s : ran[ran.length - 1].end_s, width = o.width || 0;
    var ends = [o.check ? "check " + o.check : "", live ? "now" : o.ended].filter(Boolean).join(" · ");
    var told = [["done", "done"], ["cut", "cut off"], ["running", "running"]].map(function (k) { var w = segmentWords(inState(ran, k[0])); return w && w + " " + k[1]; });
    var dates = [o.started, live ? "" : o.ended].filter(Boolean).join(" to ");
    var aria = EK.capital(told.concat([o.check ? "final check of " + o.check : "", dates]).filter(Boolean).join(", ")) + ".";
    var checks = ran.filter(function (s) { return s.check; }), right = width - ends.length * CHAR, begins = o.started ? (o.started.length + 1) * CHAR : 0;
    var search = width && checks.length && ran.length > checks.length ? labelAt(share(checks[0].start_s, axis) / 2, "search", width) : null;
    if (width && begins > right) begins = 0;
    if (search && (search.right + CHAR > right || begins > search.left)) search = null;
    return html`<div class="rtl" role="img" aria-label="${aria}">${ran.map(function (s) {
      var end = live ? Math.min(s.end_s, until) : s.end_s;
      return html`<span class="rtl-seg is-${s.state}${s.check ? " is-check" : ""}" style="left:${share(s.start_s, axis)}%;width:calc(${share(end - s.start_s, axis)}% - 2px)"></span>`;
    })}${begins ? html`<span class="tl-label" style="left:0">${o.started}</span>` : ""}${search ? html`<span class="tl-label" style="${search.style}">search</span>` : ""}${
      ends ? html`<span class="tl-label" style="right:0">${ends}</span>` : ""}</div>`;
  };

  /** The whole percents an axis that holds these values begins and ends at, a little clear of them. */
  function axisOf(vals) { return [Math.floor(Math.min.apply(null, vals) - 0.6), Math.ceil(Math.max.apply(null, vals) + 0.6)]; }
  /** RangeBand: the range of a final check as a band through *today*: the estimate's dot with its figure above, both ends as
      figures under it, in the direction's words, the end on the losing side in the critical ink. `range` is a `shownRange`
      (improvements in percent: positive is a gain, drawn to the right); one case has an estimate and no ends.
      o: {direction, says (the measure), width, onAccent}. */
  EK.rangeBand = function (range, o) {
    if (!range || range[0] == null) return "";
    o = o || {};
    var mean = range[0], lo = range[1], hi = range[2], has = lo != null && hi != null, digits = range[4] == null ? 1 : range[4], width = o.width || 440;
    var axis = axisOf([0, mean].concat(has ? [lo, hi] : [])), a = axis[0], b = axis[1];
    var step = b - a <= 8 ? 1 : b - a <= 16 ? 2 : b - a <= 40 ? 5 : 10, ticks = [], out = [];
    function at(v) { return share(v - a, b - a); }
    function says(v) { return EK.change(v, o.direction, digits); }
    function figure(v, cls, text) { return html`<span class="rb-label ${cls}" style="${labelAt(at(v), text, width).style}">${text}</span>`; }
    for (var v = a; v <= b; v++) if (v % step === 0 && v !== 0) ticks.push(html`<span class="rb-tick" style="left:${at(v)}%"></span>`);
    if (has) {
      out.push(html`<span class="rb-range" style="left:${at(lo)}%;width:${share(hi - lo, b - a)}%"></span>`);
      if (lo < 0) out.push(html`<span class="rb-range is-losing" style="left:${at(lo)}%;width:${share(Math.min(0, hi) - lo, b - a)}%"></span>`);
    }
    out.push(html`<span class="rb-today" style="left:${at(0)}%"></span><span class="rb-dot" style="left:${at(mean)}%"></span>`);
    out.push(figure(0, "is-today", "today"), figure(mean, "is-mean", says(mean)));
    if (has) {
      // Two ends too close for their figures side by side: one label holds both.
      var l = labelAt(at(lo), says(lo), width), r = labelAt(at(hi), says(hi), width), both = labelAt(at((lo + hi) / 2), says(lo) + " to " + says(hi), width);
      var low = html`<span class="${lo < 0 ? "is-losing" : ""}">${says(lo)}</span>`, high = html`<span class="${hi < 0 ? "is-losing" : ""}">${says(hi)}</span>`;
      if (l.right + CHAR > r.left) out.push(html`<span class="rb-label is-end" style="${both.style}">${low} to ${high}</span>`);
      else out.push(html`<span class="rb-label is-end" style="${l.style}">${low}</span><span class="rb-label is-end" style="${r.style}">${high}</span>`);
    }
    var gain = o.direction === "higher" ? "higher" : "lower", loss = gain === "higher" ? "lower" : "higher";
    var aria = "Most likely " + says(mean) + (has ? ", " + (range[3] || EK.RANGE_NAME) + " from " + says(lo) + " to " + says(hi) : ", no range from one case") + "; today at 0.";
    return html`<div class="range-band${o.onAccent ? " on-accent" : ""}"><div class="rb" role="img" aria-label="${aria}"><span class="rb-axis"></span>${ticks}${out}</div>
      <div class="rb-sides type-small"><span>← ${loss}</span><span>${gain}${o.says ? " " + o.says : ""} →</span></div></div>`;
  };

  /** WhyKeep: why the search's figure did not become the answer, in two rows on one axis: what the search showed on the
      cases it learned from as a bar from *today*, and the held-back cases' estimate as a dot with its range. A gain is its
      figure alone, a loss has the direction's word. o: {learned (percent), range (a `shownRange`), direction, note (the
      (i) with the verdict's sentence)}; nothing without both figures. */
  EK.whyKeep = function (o) {
    var r = o.range || [];
    if (o.learned == null || r[0] == null) return "";
    var mean = r[0], lo = r[1], hi = r[2], has = lo != null && hi != null, digits = r[4] == null ? 1 : r[4];
    var axis = axisOf([0, o.learned, mean].concat(has ? [lo, hi] : [])), a = axis[0], b = axis[1];
    function at(v) { return share(v - a, b - a); }
    function says(v, d) { return EK.change(v, o.direction, d); }
    function figure(v, d) { return v > 0 ? says(v, d).replace(/ (lower|higher)$/, "") : says(v, d); }
    var today = html`<span class="wk-today" style="left:${at(0)}%"></span>`, from = Math.min(0, o.learned), to = Math.max(0, o.learned);
    var aria = "Cases it learned from: " + says(o.learned) + ". Held-back cases: " + says(mean, digits) + (has ? ", " + r[3] + " from " + says(lo, digits) + " to " + says(hi, digits) : "") + ".";
    return html`<div class="why-keep"><div class="wk-head"><span class="type-label">Why keep, when the search showed <span>${figure(o.learned)}?</span></span>${o.note || ""}</div>
      <div class="wk" role="img" aria-label="${aria}"><span>Cases it learned from</span><span class="wk-track">${today}<span class="wk-bar" style="left:${at(from)}%;width:${share(to - from, b - a)}%"></span></span><span class="wk-figure">${figure(o.learned)}</span>
        <span>Held-back cases</span><span class="wk-track">${today}${has ? html`<span class="wk-range" style="left:${at(lo)}%;width:${share(hi - lo, b - a)}%"></span>` : ""}<span class="wk-dot" style="left:${at(mean)}%"></span></span><span class="wk-figure">${figure(mean, digits)}</span></div></div>`;
  };

  // ------------------------------------------------------------------ Overview's cards
  /** Card: a part of Overview, or of The run, under its heading. o: {id, title, sub (a line beside the heading), side (a link
      or an (i) there), cls, place (the id of its heading, when a link goes to it)}, and what it holds; nothing when that says
      nothing. */
  EK.card = function (o, body) {
    if (!String(body || "")) return "";
    var id = o.place || "ov-" + o.id;
    return html`<section class="ov-card${o.cls ? " " + o.cls : ""}" aria-labelledby="${id}"><div class="card-head"><h2${attrs({ id: id, tabindex: o.place ? "-1" : null })}>${o.title}</h2>${o.sub ? html`<span class="card-sub">${o.sub}</span>` : ""}${o.side || ""}</div>${body}</section>`;
  };

  /** Fold: what is shown on a press of its words. o: {id, label, open, cls ("is-small" looks like a link)}; pressing it is the
      page's act "note" with that id, as the (i)'s is. Nothing when it holds nothing. */
  EK.fold = function (o, body) {
    if (!String(body || "")) return "";
    return html`<div class="fold${o.cls ? " " + o.cls : ""}"><button type="button" class="fold-btn"${attrs({ "aria-expanded": o.open ? "true" : "false", "aria-controls": "fold-" + o.id,
      "data-act": "note", "data-arg": o.id })}>${o.label}</button><div class="fold-body"${attrs({ hidden: !o.open, id: "fold-" + o.id })}>${body}</div></div>`;
  };

  /** An end of a range as it was declared: "0.9999", "50,000". */
  function endText(v) { return Number(v.toPrecision(4)).toLocaleString("en-GB", { maximumFractionDigits: 8 }); }
  function number(v) { return typeof v === "number" && isFinite(v); }
  /** Where a value lies on a setting's range, in percent of it; on a logarithmic scale when `c.log` and `vals` allow one. */
  function onRange(c, vals) {
    var log = c.log && c.low > 0 && vals.every(function (v) { return v > 0; }), on = function (v) { return log ? Math.log(v) : v; };
    return function (v) { return share(on(v) - on(c.low), on(c.high) - on(c.low)); };
  }
  /** TodayRow: one setting that is tuned: today's value on the range that is tried; of a choice, or a switch, its options with
      today's marked; a value without a range is its words. c: {name, label, old (today's; null when it is not known), old_text,
      low, high, choices, log}; o.width: the range's px, for the value over it. */
  EK.todayRow = function (c, o) {
    var known = c.old != null, body;
    var options = typeof c.old === "boolean" ? [[false, "off"], [true, "on"]] : (c.choices || []).length && c.choices.length <= 6 ? c.choices.map(function (v) { return [v, String(v)]; }) : null;
    if (options) {
      body = html`<div class="chg-options">${options.map(function (v) {
        return known && String(v[0]) === String(c.old) ? html`<span class="opt-today">${v[1]}<span class="sr-only"> (today)</span></span>` : html`<span class="opt-other">${v[1]}</span>`;
      })}</div>`;
    } else if (number(c.low) && number(c.high) && c.high > c.low) {
      var here = number(c.old), at = onRange(c, here ? [c.old] : []);
      body = html`<div class="chg-track" aria-hidden="true"><span class="trk-axis"></span>${here ? html`<span class="trk-value" style="${labelAt(at(c.old), String(c.old_text), (o && o.width) || 300).style}">${c.old_text}</span><span class="trk-today" style="left:${at(c.old)}%"></span>` : ""}
        <span class="trk-low">${endText(c.low)}</span><span class="trk-high">${endText(c.high)}</span></div><span class="sr-only">${known ? "today " + c.old_text + ", " : ""}tried from ${endText(c.low)} to ${endText(c.high)}</span>`;
    } else body = html`<span class="chg-vals">${c.old_text || "–"}</span>`;
    return html`<div class="chg is-set"><span class="chg-name"><span>${c.label || c.name}</span></span><div>${body}</div></div>`;
  };
  /** TrackRow: one setting that changes: its name (with c.note, an (i) with its help), a ring where it is today and a dot
      where it is new on the range that was tried, the stretch between them marked, and *today → new* in the server's words.
      A choice, or a switch, is its options; a value without a range is its words alone.
      c: a row of the results' `changed`, and `log` (the range is on a logarithmic scale). */
  EK.trackRow = function (c) {
    var track = "", options = typeof c.old === "boolean" && typeof c.new === "boolean" ? [[false, c.old ? c.new_text : c.old_text], [true, c.old ? c.old_text : c.new_text]]
      : (c.choices || []).length && c.choices.length <= 6 ? c.choices.map(function (v) { return [v, String(v)]; }) : null;
    function is(a, b) { return String(a) === String(b); }
    if (options) {
      track = html`<div class="chg-options" aria-hidden="true">${options.map(function (v) { return html`<span class="opt-${is(v[0], c.new) ? "new" : is(v[0], c.old) ? "today" : "other"}">${v[1]}</span>`; })}</div>`;
    } else if ([c.old, c.new, c.low, c.high].every(number) && c.high > c.low) {
      var at = onRange(c, [c.old, c.new]), from = Math.min(at(c.old), at(c.new)), to = Math.max(at(c.old), at(c.new));
      track = html`<div class="chg-track" aria-hidden="true"><span class="trk-axis"></span><span class="trk-way" style="left:${from.toFixed(2)}%;width:${(to - from).toFixed(2)}%"></span>
        <span class="trk-today" style="left:${at(c.old)}%"></span><span class="trk-new" style="left:${at(c.new)}%"></span><span class="trk-low">${endText(c.low)}</span><span class="trk-high">${endText(c.high)}</span></div>`;
    }
    return html`<div class="chg"><span class="chg-name"><span>${c.label || c.name}</span>${c.note || ""}</span>${track || html`<span></span>`}<span class="chg-vals"><span>${c.old_text}</span> → <b>${c.new_text}</b></span></div>`;
  };

  /** PairRow: one measure or setting of two combinations side by side: its name, a marker each (a dot, a ring) and today's
      line on one axis, and the values. A choice, or a switch, is its options; a value without a range is its words alone.
      o: {label, points ([{key "a" or "b", name ("87"), value, text, use (the final check says to use it), kind ("good", "bad", or
      "few": not a full look); the second is left out against today}], a missing value null and ""), todays ([{key, value, text}]: one, or with keys
      one per side, above the line and below it), range (there is a declared one: low, high, log; else the axis reaches
      as far as the values), choices, pct (a change from today: today is the 0), join (what is between the two is marked)}. */
  EK.pairRow = function (o) {
    var points = o.points.filter(function (p) { return p.value != null; }), todays = o.todays.filter(function (t) { return t.value != null; });
    var all = points.concat(todays).map(function (p) { return p.value; }), track = "", apart = o.todays.length > 1 || todays.some(function (t) { return t.key; });
    function is(p, v) { return p && String(p.value) === String(v); }
    function todayFor(p) { return todays.filter(function (t) { return t.key === p.key && t.text; })[0]; }
    var a = points.filter(function (p) { return p.key === "a"; })[0], b = points.filter(function (p) { return p.key === "b"; })[0];
    var options = all.some(function (v) { return typeof v === "boolean"; }) ? [[false, "off"], [true, "on"]] : (o.choices || []).length && o.choices.length <= 6 ? o.choices.map(function (v) { return [v, EK.value(v)]; }) : null;
    if (options) {
      track = html`<div class="chg-options" aria-hidden="true">${options.map(function (v) {
        var on = is(a, v[0]) ? a : is(b, v[0]) ? b : null, now = todays.some(function (t) { return is(t, v[0]); });
        return html`<span class="opt-${on ? on.key : now ? "today" : "other"}${on && on.use ? " is-use" : ""}${now ? " is-today" : ""}">${v[1]}</span>`;
      })}</div>`;
    } else if (all.length && all.every(number) && (!o.range || number(o.low) && number(o.high) && o.high > o.low)) {
      var ends = o.range ? o : { low: Math.min.apply(null, all), high: Math.max.apply(null, all) }, on = onRange(ends, all);
      var at = o.range ? function (v) { return Number(on(v)); } : function (v) { return ends.high > ends.low ? 5 + 0.9 * Number(on(v)) : 50; };
      var way = !o.join ? [] : (a && b ? [a, b] : points.concat(todays)).map(function (p) { return at(p.value); });
      var left = Math.min.apply(null, way), under = a && b && Math.abs(at(a.value) - at(b.value)) < 4;
      track = html`<div class="chg-track${o.range ? "" : " is-free"}" aria-hidden="true"><span class="trk-axis"></span>${way.length > 1 ? html`<span class="pr-way" style="left:${left.toFixed(2)}%;width:${(Math.max.apply(null, way) - left).toFixed(2)}%"></span>` : ""}
        ${todays.map(function (t) { return html`<i class="pr-today${t.key ? " is-" + t.key : ""}" style="left:${at(t.value).toFixed(2)}%"></i>`; })}
        ${b ? html`<i class="pr-b${under ? " is-under" : ""}${b.use ? " is-use" : ""}" style="left:${at(b.value).toFixed(2)}%"></i>` : ""}${a ? html`<i class="pr-a${a.use ? " is-use" : ""}" style="left:${at(a.value).toFixed(2)}%"></i>` : ""}
        ${o.range ? html`<span class="trk-low">${endText(o.low)}</span><span class="trk-high">${endText(o.high)}</span>` : ""}</div>`;
    }
    // The values in the order of the names; where one is missing each says whose it is.
    var named = points.length < o.points.length, one = !apart && todays[0] && todays[0].text;
    var tail = !named && points.length > 1 && o.pct ? / % (lower|higher)$/.exec(points[0].text) : null;
    if (tail && points.some(function (p) { return p.text.slice(-tail[0].length) !== tail[0]; })) tail = null;
    function value(p, i) {
      var sep = i < points.length - 1 || one && !o.pct ? " ·" : "", t = apart && !o.pct && todayFor(p), text = tail ? p.text.slice(0, -tail[0].length) : p.text;
      return html`<span class="pr-val">${named ? p.name + ": " : ""}${i ? html`<span${attrs({ class: p.kind ? "is-" + p.kind : null })}>${text}</span>` : html`<b${attrs({ class: p.kind ? "is-" + p.kind : null })}>${text}</b>`}${t ? html` <span class="pr-now">(today ${t.text})</span>` : ""}${sep}</span>`;
    }
    var vals = points.map(value).concat(one && !o.pct ? [html`<span class="pr-val pr-now">${named ? "today " : ""}${one}</span>`] : []);
    var said = points.map(function (p) { var t = apart && todayFor(p); return p.name + " " + p.text + (t ? ", today " + t.text : ""); }).concat(one ? ["today " + one] : []).join("; ");
    return html`<div class="chg pair-row${apart ? " is-apart" : ""}"><span class="chg-name"><span>${o.label}</span></span>${track || html`<span></span>`}<span class="sr-only">${said}</span><span class="chg-vals" aria-hidden="true">${EK.join(vals, " ")}${tail ? tail[0] : ""}</span></div>`;
  };

  /** CaseBars: a held-back case per row as a bar from *today*, right where it is better, the best first, those that failed
      last; the overall figure dashed. rows: the results' `by_case.held`. o: {direction, mean (the overall figure; none
      without), width (px, for the labels under the bars)}. */
  EK.caseBars = function (rows, o) {
    if (!(rows || []).length) return "";
    function has(x) { return x.change_pct != null && x.outcome !== "failed"; }
    var sorted = rows.slice().sort(function (a, b) { return (has(b) - has(a)) || (has(a) ? b.change_pct - a.change_pct : 0); });
    var vals = [0].concat(rows.filter(has).map(function (x) { return x.change_pct; }), o.mean != null ? [o.mean] : []);
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), room = (hi - lo || 1) * 0.07, a = lo - room, b = hi + room;
    function at(v) { return share(v - a, b - a); }
    function says(v) { return EK.change(v, o.direction); }
    var today = html`<span class="case-today" style="left:${at(0)}%"></span>`, avg = o.mean != null ? html`<span class="case-avg" style="left:${at(o.mean)}%"></span>` : "";
    // Under the bars: *today*, and the overall figure where it is; where both do not fit, the figure alone.
    var width = o.width || 300, mean = o.mean != null ? says(o.mean) + " overall" : "", m = mean ? labelAt(at(o.mean), mean, width) : null, t = labelAt(at(0), "today", width);
    var foot = html`${m && m.left < t.right + CHAR && m.right + CHAR > t.left ? "" : html`<span style="${t.style}">today</span>`}${m ? html`<span class="is-mean" style="${m.style}">${mean}</span>` : ""}`;
    return html`<div class="case-bars">${sorted.map(function (x) {
      var known = has(x), v = known ? x.change_pct : 0, kind = known ? x.outcome || "same" : "failed";
      return html`<span class="case-name">${String(x.case).replace(/\.[A-Za-z0-9]+$/, "")}</span>
        <span class="case-track" aria-hidden="true">${today}${avg}${known ? html`<span class="case-bar is-${kind}" style="left:${at(Math.min(0, v))}%;width:${share(Math.abs(v), b - a)}%"></span><span class="case-dot is-${kind}" style="left:${at(v)}%"></span>` : ""}</span>
        <span class="case-figure is-${kind}">${known ? says(v) : x.outcome === "failed" ? "failed" : "–"}</span>`;
    })}<span></span><span class="case-foot" aria-hidden="true">${foot}</span><span></span></div>`;
  };

  /** MeasureBars: every measure on the held-back cases: *today → new*, a bar to the right where it is better by its own
      direction, and the change in that direction's word, after *worse:* where it moved against it. rows: the results' `measures` (a `link` beside one's change). */
  EK.measureBars = function (rows) {
    if (!(rows || []).length) return "";
    var most = Math.max.apply(null, rows.map(function (m) { return Math.abs(m.change_pct || 0); }));
    return html`<div class="meas">${rows.map(function (m) {
      var v = m.change_pct, kind = m.outcome || "same", toward = m.direction === "higher" ? "higher" : "lower", away = toward === "lower" ? "higher" : "lower";
      var bar = v != null && kind !== "same" && most > 0 ? html`<i class="is-${kind}" style="${v > 0 ? "left" : "right"}:50%;width:${share(Math.abs(v) / 2, most)}%"></i>` : "";
      var said = kind === "same" ? "the same" : v != null ? EK.change(v, m.direction) : kind === "better" ? toward : away;
      if (kind === "worse") said = "worse: " + said;
      return html`<div class="meas-one"><span class="type-label">${m.label}${m.goal ? " · the goal" : ""}</span>
        <span class="meas-values">${EK.num(m.start) || "–"} → <b>${EK.num(m.best) || "–"}</b>${m.unit ? " " + m.unit : ""}</span><span class="meas-bar" aria-hidden="true"><span></span>${bar}</span>
        <span class="meas-said">${m.outcome ? html`<span class="pill is-${kind}">${said}</span>` : ""}${m.link ? EK.link(m.link.text, m.link) : ""}</span></div>`;
    })}</div>`;
  };

  function reasonKind(r) { return r.kind === "time" || r.kind === "error" ? r.kind : "other"; }
  /** ReasonRow: one reason that runs failed, or combinations were left out, for: its words, its runs as a bar to the scale of
      `o.most`, its combinations as a link to them in the table (o.href, and the page's act "combinations"; words alone where
      it names none), and what to do about it, folded (o.open).
      r: one of the status document's `runs.reasons`. */
  EK.reasonRow = function (r, o) {
    return html`<li class="wrong"><span class="wrong-words">${r.words || r.label}</span>
      <span class="wrong-runs">${r.runs ? html`<span aria-hidden="true"><i class="is-${reasonKind(r)}" style="width:${share(r.runs, o.most)}%"></i></span>${EK.plural(r.runs, "run")}` : ""}</span>
      <span class="wrong-link">${o.href && (r.ids || []).length ? EK.link(EK.plural(r.combinations, "combination"), { href: o.href, attrs: { "data-act": "combinations", "data-arg": r.state, "data-arg2": r.key } }) : r.combinations ? EK.plural(r.combinations, "combination") : ""}</span>
      ${EK.fold({ id: "todo-" + r.key, label: "What to do about it", open: o.open, cls: "is-small" }, r.todo)}</li>`;
  };

  /** PlanRow: how much of the plan ran: up to 30 rounds (o.ticks) as a tick each, the one that runs (o.now) marked, else a
      bar; the words beside it. o: {label, done, planned, now, ticks, words, note}. */
  EK.planRow = function (o) {
    var most = Math.max(o.planned || 0, o.done || 0, o.now || 0), ticks = [], drawn = "";
    if (o.ticks && most > 0 && most <= 30) {
      for (var i = 1; i <= most; i++) ticks.push(html`<i class="${i <= o.done ? "is-done" : i === o.now ? "is-now" : ""}"></i>`);
      drawn = html`<span class="plan-ticks" aria-hidden="true">${ticks}</span>`;
    } else if (o.planned > 0) drawn = html`<span class="plan-fill" aria-hidden="true"><i style="width:${share(o.done, o.planned)}%"></i></span>`;
    return html`<div class="plan-row"><span>${o.label}</span>${drawn || html`<span></span>`}<span class="plan-words">${o.words}</span>${o.note ? html`<span class="plan-note">${o.note}</span>` : ""}</div>`;
  };

  /** FailBar: how many of the runs failed, as a bar by reason with each reason's name and count (two with one name: their
      words). runs: the status document's `runs`; nothing before there are any. */
  EK.failBar = function (runs) {
    if (!runs || !runs.total) return "";
    if (!runs.failed) return html`<p class="type-small ink-2">None of ${EK.plural(runs.total, "run")}</p>`;
    var reasons = (runs.reasons || []).filter(function (r) { return r.runs; }), names = {}, kind = reasonKind;
    reasons.forEach(function (r) { names[r.label] = (names[r.label] || 0) + 1; });
    function said(r) {
      var low = function (text) { return text.replace(/^[A-Z](?=[a-z ])/, function (c) { return c.toLowerCase(); }); };
      if (!(names[r.label] > 1 && r.words)) return EK.int(r.runs) + " " + low(r.label);
      var words = r.words.replace(/\.$/, "");
      return EK.plural(r.runs, "run") + (/^Runs /.test(words) ? words.slice(4) : ": " + low(words));
    }
    return html`<p class="big-figure"><span>${EK.int(runs.failed)}</span> of ${EK.plural(runs.total, "run")}</p>
      <div class="fail-stack" aria-hidden="true">${reasons.map(function (r) { return html`<i class="is-${kind(r)}" style="flex-grow:${r.runs}"></i>`; })}</div>
      <ul class="fail-reasons">${reasons.map(function (r) { return html`<li><i class="is-${kind(r)}" aria-hidden="true"></i><span>${said(r)}</span></li>`; })}</ul>`;
  };

  /** ReservedPlace: a tab whose content is designed next: one sentence. */
  EK.reservedPlace = function (sentence) {
    return html`<div class="reserved-place"><p class="type-body">${sentence}</p></div>`;
  };

  // ------------------------------------------------------------------ Combinations
  var STATE_WORDS = { running: "Running", full: "Full look", quick: "Quick look only", failed: "Failed", out: "Left out" };
  var CHECKED_WORDS = { use: "use it", keep: "keep", worse: "worse", single: "one case" };
  /** A combination's `state` as its word; with `checked`, the final check's decision on the one it checked ("final check: keep"). */
  EK.stateWord = function (state) { return STATE_WORDS[state] || String(state || ""); };
  EK.checkedWord = function (checked) { return checked ? "final check: " + (CHECKED_WORDS[checked] || checked) : ""; };
  /** StateMark: a combination's state, a glyph and a word. o: {checked (the decision on the one the final check checked:
      a pill in place of the state, the accent on *use it* alone), best (the best so far of a run that goes on: a pill)}. */
  EK.stateMark = function (state, o) {
    o = o || {};
    var pill = o.checked ? EK.capital(EK.checkedWord(o.checked)) : o.best ? "Best so far" : "";
    if (pill) return html`<span class="pill state-pill is-${o.checked === "use" ? "use" : o.checked ? "checked" : "best"}"${attrs({ title: EK.stateWord(state) })}>${pill}</span>`;
    return html`<span class="state"><i class="state-g is-${state}" aria-hidden="true"></i>${EK.stateWord(state)}</span>`;
  };

  /** GoalBar: the goal's change as a bar from *today* in the middle, right where it goes the goal's way, and its figure. o:
      {direction, scale (the percent at either end; more is drawn to the end and says so by its shape), hollow (a quick
      look, or fewer cases than all)}. */
  EK.goalBar = function (pct, o) {
    if (pct == null) return "";
    var words = EK.change(pct, o.direction), kind = words === "the same" ? "same" : pct > 0 ? "good" : "bad", off = Math.abs(pct) > o.scale;
    return html`<span class="goal-bar"><span class="goal-track${o.hollow ? " is-hollow" : ""}" aria-hidden="true">${kind === "same" ? "" : html`<i class="is-${kind}${off ? " is-off" : ""}" style="width:${(share(Math.abs(pct), o.scale) / 2).toFixed(1)}%"></i>`}</span><span class="goal-said is-${kind}">${words}</span></span>`;
  };

  /** What the starting point has in a column, in words: "8", a setting's in the document's own words, the goal's with its unit. */
  function todayOf(col) { return col.today == null ? "" : col.today_text || EK.value(col.today) + (col.goal && col.unit ? " " + col.unit : ""); }
  /** The tooltip of a measure's cell of a row on fewer cases than all: today's value on those very cases. */
  function todayThere(col, row) {
    var v = (row.today || {})[col.name];
    return v == null ? null : "today " + EK.value(v) + (col.unit ? " " + col.unit : "") + (row.on === 1 ? " on this case" : row.on ? " on these " + EK.int(row.on) + " cases" : " on these cases");
  }
  /** Whether a row's measures are on fewer cases than a full look's. */
  function fewer(row) { return row.state === "quick" || (row.on != null && !!row.cases && row.on < row.cases.of); }
  /** ComboTable: the combinations as a table, `{head, rows, markup}`: the head's two rows, each row as `{id, cls, cells}`
      (a poll replaces the cells that changed), and all of it whole. o: {cols (EK.study.table.columns, those on show),
      rows, sort, picks (ids), onlyChanges (a setting as today is a dot), direction (the goal's), scale (goalBar's), live, waits
      (the results are not there yet: no row carries a decision), href (a row's own link)}. */
  EK.comboTable = function (o) {
    var cols = o.cols;
    function th(col) {
      var on = o.sort.key === col.key, today = todayOf(col);
      var cls = "c-" + col.group + (col.frozen ? " is-frozen c-" + col.key : "") + (col.align === "right" ? " is-right" : "") + (col.goal ? " c-goal" : "") + (col.first ? " is-first" : "") + (col.key === "why" ? " c-why" : "") + (on ? " is-sorted" : "");
      return html`<th scope="col"${attrs({ class: cls, "aria-sort": on ? (o.sort.dir === "asc" ? "ascending" : "descending") : null, title: [col.label + (col.unit ? " (" + col.unit + ")" : ""), col.help].filter(Boolean).join(": ") })}>${col.sort ? html`<button type="button" class="c-sort" data-act="sort" data-arg="${col.key}">${col.label}${on ? html`<span aria-hidden="true"> ${o.sort.dir === "asc" ? "↑" : "↓"}</span>` : ""}</button>` : col.label}${today ? html`<span class="c-today">today ${today}</span>` : ""}</th>`;
    }
    // The first column of each group has a line before it, and the group's name over it.
    var runs = [];
    cols.forEach(function (col) {
      var group = col.frozen ? "frozen" : col.group, last = runs[runs.length - 1];
      col.first = !last || last.group !== group;
      if (col.first) runs.push({ group: group, n: 0, code: col.code });
      runs[runs.length - 1].n += 1;
    });
    var NAMES = { measure: html`Measures · on the cases it learned from`,
      setting: o.onlyChanges ? html`Settings · a dot: as today` : html`Settings · <span class="c-tint">tinted</span> differs from today` };
    var head = html`<tr class="c-groups">${runs.map(function (g) {
      return html`<th${attrs({ scope: NAMES[g.group] && !g.code ? "colgroup" : null, colspan: g.n, class: g.group === "frozen" ? "is-frozen" : g.group === "fixed" ? "" : "is-first" })}>${NAMES[g.group] && !g.code ? html`<span>${NAMES[g.group]}</span>` : ""}</th>`;
    })}</tr><tr>${cols.map(th)}</tr>`;

    function cell(col, row, few) {
      var value, cls = col.first ? "is-first" : "", title = null;
      if (col.key === "pick") return html`<td class="is-frozen c-pick"><label><input type="checkbox" class="ck" data-change="tick" data-arg="${row.id}" aria-label="Pick ${row.n}"${attrs({ checked: o.picks.indexOf(row.id) >= 0 })}></label></td>`;
      if (col.key === "n") return html`<th scope="row" class="is-frozen c-n"><a class="link" href="${o.href(row)}" data-act="row" data-arg="${row.id}">${row.n}</a></th>`;
      if (col.key === "state") return html`<td class="is-frozen c-state">${EK.stateMark(row.state, { checked: o.waits ? null : row.checked, best: o.live && row.best })}</td>`;
      if (col.key === "why") return html`<td class="c-why"><span${attrs({ title: row.why || null })}>${row.why || ""}</span></td>`;
      if (col.group === "measure") {
        value = (row.measures || {})[col.name];
        title = few ? todayThere(col, row) : null;
        if (few) cls += " is-few";
        if (col.goal && row.change_pct != null) return html`<td${attrs({ class: cls + " c-goal", title: title })}>${EK.goalBar(row.change_pct, { direction: o.direction, scale: o.scale, hollow: few })}</td>`;
        return html`<td${attrs({ class: (cls + " is-right" + (col.goal ? " c-goal" : "")).trim(), title: title })}>${value == null ? "" : EK.value(value) + (col.goal && col.unit ? " " + col.unit : "")}</td>`;
      }
      if (col.code) {
        value = row.diff_stat;
        return html`<td class="${cls} c-code">${value ? html`<span class="c-added">+${EK.int(value.added || 0)}</span> <span class="c-removed">−${EK.int(value.removed || 0)}</span>` : ""}</td>`;
      }
      if (col.group === "setting") {
        value = (row.settings || {})[col.name];
        var differs = (row.differs || []).indexOf(col.name) >= 0, text = (row.texts || {})[col.name] || EK.value(value), right = col.align === "right" ? " is-right" : "";
        if (value == null && !(row.texts || {})[col.name]) return html`<td${attrs({ class: cls || null })}></td>`;
        if (o.onlyChanges && !differs) return html`<td class="${cls + right} is-dot">·</td>`;
        return html`<td${attrs({ class: cls + right + (differs ? " is-changed" : " is-same"), title: text.length > 18 ? text : null })}>${differs ? html`<span>${text}</span>` : text}</td>`;
      }
      return html`<td class="${cls} c-${col.key}">${col.key === "by" ? (row.by === "ai" ? "AI" : "") : row.round}</td>`;
    }
    var rows = o.rows.map(function (row) {
      var few = fewer(row), cls = "is-" + row.state + (o.picks.indexOf(row.id) >= 0 ? " is-picked" : "");
      return { id: row.id, cls: cls, cells: cols.map(function (col) { return String(cell(col, row, few)); }) };
    });
    return { head: String(head), rows: rows, markup: raw('<table class="combo-table"><thead id="combo-head">' + head + '</thead><tbody id="combo-rows">' + rows.map(EK.comboRow).join("") + "</tbody></table>") };
  };
  /** One row of it, as markup. */
  EK.comboRow = function (r) { return '<tr data-act="row" data-arg="' + EK.esc(r.id) + '" class="' + EK.esc(r.cls) + '">' + r.cells.join("") + "</tr>"; };

  /** ComboCard: a combination on a phone, `{id, cls, label, cells}`, its parts in an order of their own: the tick box, the number
      and the state; the goal's bar and figure; its round and the other measures (not with `onlyChanges`); why it stopped; the
      settings that are not today's, as *today → value* (a code study: the lines). A part that says nothing is there, and empty.
      o: {cols (EK.study.table.columns, all of them), picks, onlyChanges, direction, scale, live, waits, href: as comboTable's}. */
  EK.comboCard = function (row, o) {
    var few = fewer(row), picked = o.picks.indexOf(row.id) >= 0, goal = o.cols.filter(function (c) { return c.goal; })[0];
    function unit(col) { return col.unit ? " " + col.unit : ""; }
    function there(col) { return few ? todayThere(col, row) : null; }
    var value = goal && (row.measures || {})[goal.name], figure = !goal ? "" : row.change_pct != null ? EK.goalBar(row.change_pct, { direction: o.direction, scale: o.scale, hollow: few })
      : value == null ? "" : html`<span class="goal-said">${EK.value(value) + unit(goal)}</span>`;
    var line = [row.round == null ? "" : "Round " + row.round].concat(o.cols.filter(function (c) { return c.group === "measure" && !c.goal && (row.measures || {})[c.name] != null; }).map(function (c) {
      return html`<span${attrs({ title: there(c) })}>${EK.uncapital(c.label)} ${EK.value(row.measures[c.name]) + unit(c)}</span>`;
    }), [few && row.on ? "on " + EK.plural(row.on, "case") : ""]).filter(Boolean);
    function change(col) {
      var text = (row.texts || {})[col.name] || EK.value((row.settings || {})[col.name]), today = todayOf(col);
      return text === "" ? "" : html`<span class="cc-chg">${col.label} ${today ? html`<span class="cc-today">${today}</span> → ` : ""}<b>${text}</b></span>`;
    }
    var changes = o.cols.filter(function (c) { return c.group === "setting" && (c.code || (row.differs || []).indexOf(c.name) >= 0); }).map(function (c) {
      var d = row.diff_stat;
      return !c.code ? change(c) : d ? html`<span class="cc-chg">${c.label} <b class="c-added">+${EK.int(d.added || 0)}</b> <b class="c-removed">−${EK.int(d.removed || 0)}</b></span>` : "";
    });
    return { id: row.id, label: "Combination " + row.n, cls: "combo-card is-" + row.state + (picked ? " is-picked" : "") + (few ? " is-few" : ""), cells: [
      html`<div class="cc-top"><label class="c-pick"><input type="checkbox" class="ck" data-change="tick" data-arg="${row.id}" aria-label="Pick ${row.n}"${attrs({ checked: picked })}></label><a class="link" href="${o.href(row)}" data-act="row" data-arg="${row.id}">${row.n}</a>${EK.stateMark(row.state, { checked: o.waits ? null : row.checked, best: o.live && row.best })}</div>`,
      html`<div class="cc-goal"${attrs({ title: goal ? there(goal) : null })}>${figure}</div>`,
      html`<div class="cc-line">${o.onlyChanges ? "" : EK.join(line, " · ")}</div>`,
      html`<div class="cc-why">${row.why || ""}</div>`,
      html`<div class="cc-changes">${changes}</div>`].map(String) };
  };
  /** ComboCards: the combinations of a phone, as comboTable (`{head, rows, markup}`, each row of `rows` a card, or a line between
      them): those picked on top, under their name, then the others. o: {picked, rest (rows), then (what the others are sorted
      by), and comboCard's}. */
  EK.comboCards = function (o) {
    function line(id, cls, cell) { return { id: id, line: true, cls: cls, cells: [String(cell)] }; }
    function card(row) { return EK.comboCard(row, o); }
    var rows = o.picked.map(card);
    if (rows.length) rows.unshift(line("#picked", "cards-picked", html`<h3 class="type-label">Picked</h3>`));
    if (rows.length && o.rest.length) rows.push(line("#then", "cards-then", html`<p>Picked stay on top · then by ${o.then}</p>`));
    rows = rows.concat(o.rest.map(card));
    return { head: "", rows: rows, markup: raw('<div class="combo-cards" id="combo-rows" tabindex="-1" role="group" aria-label="Combinations">' + rows.map(EK.cardItem).join("") + "</div>") };
  };
  /** One item of it, as markup: a card, or a line. */
  EK.cardItem = function (r) {
    return r.line ? '<div data-arg="' + r.id + '" class="' + r.cls + '">' + r.cells.join("") + "</div>"
      : '<article data-act="row" data-arg="' + EK.esc(r.id) + '" class="' + EK.esc(r.cls) + '" aria-label="' + EK.esc(r.label) + '">' + r.cells.join("") + "</article>";
  };

  /** Chips: one choice of a list, as pressed buttons. list: [{key, words, state (its glyph), count, on, hidden, title}]; o:
      {label (what they choose), act, cls, then (`{key: markup}`, what stands after a chip)}. */
  EK.chips = function (list, o) {
    return html`<div class="seg-chips${o.cls ? " " + o.cls : ""}" role="group" aria-label="${o.label}">${list.map(function (c) {
      return html`<button type="button" class="seg-chip"${attrs({ "data-act": o.act, "data-arg": c.key, "aria-pressed": c.on ? "true" : "false", hidden: !!c.hidden, title: c.title })}>${c.state ? html`<i class="state-g is-${c.state}" aria-hidden="true"></i>` : ""}<span>${c.words}</span> <b>${c.count == null ? "" : EK.int(c.count)}</b></button>${(o.then || {})[c.key] || ""}`;
    })}</div>`;
  };

  /** FilterRow: the conditions in force, each with the press that takes it away, and all of them at once. list: [{words, title}]. */
  EK.filterRow = function (list) {
    if (!list.length) return "";
    return html`<div class="filter-row">${list.map(function (f, i) {
      return html`<span class="filter-on"${attrs({ title: f.title })}><span>${f.words}</span><button type="button" aria-label="Remove the filter ${f.words}" data-act="filter-remove" data-arg="${i}">${EK.gl("close", 14)}</button></span>`;
    })}${EK.link("Clear", { act: "filters-clear" })}</div>`;
  };
  /** A popover is a sheet on a phone (`sheet`): over the page, which a press beside it goes back to. */
  function sheetAttrs(sheet) { return attrs({ "aria-modal": sheet ? "true" : null }); }
  function sheetBack(sheet) { return sheet ? html`<div class="sheet-back" data-act="pop-out"></div>` : ""; }
  /** SortPanel: the sheet that sorts the cards, what a table's heads do: each column, and the way of the one that is on. o:
      {groups ([[name, columns]]), sort, way ("best first")}. */
  EK.sortPanel = function (o) {
    return html`${sheetBack(true)}<div class="combo-pop" role="dialog" aria-label="Sort"${sheetAttrs(true)}><h3 tabindex="-1">Sort</h3>
      <div class="pop-list" id="sort-list">${EK.sortRows(o)}</div><p class="card-note">Press it again to turn it round.</p>
      <div class="actions">${EK.button("Done", { size: "s", act: "pop-close" })}</div></div>`;
  };
  /** Its columns. */
  EK.sortRows = function (o) {
    return o.groups.map(function (g) {
      return g[1].length ? html`<div><h4 class="type-label">${g[0]}</h4>${g[1].map(function (c) {
        var on = c.key === o.sort.key;
        return html`<button type="button" class="sort-row" data-act="sort" data-arg="${c.key}" aria-pressed="${on ? "true" : "false"}"><span>${c.label}</span>${on ? html`<span class="sort-way">${o.way} <span aria-hidden="true">${o.sort.dir === "asc" ? "↑" : "↓"}</span></span>` : ""}</button>`;
      })}</div>` : "";
    });
  };
  /** FilterPanel: the popover that makes one condition: a column to find, the condition, the value. o: {cols, column (the
      chosen one's key), find, condition (filterCondition's markup), sheet}. */
  EK.filterPanel = function (o) {
    return html`${sheetBack(o.sheet)}<form class="combo-pop" role="dialog" aria-label="Filter"${sheetAttrs(o.sheet)} data-submit="filter-add"><h3 tabindex="-1">Filter</h3>
      <input type="text" class="input" id="filter-find" data-input="filter-find" placeholder="Find a setting or measure" aria-label="Find a setting or measure" autocomplete="off" value="${o.find || ""}">
      <select class="input" id="filter-column" data-act="filter-take"${attrs({ size: o.sheet ? null : 6 })} aria-label="Setting or measure" data-change="filter-column">${EK.filterColumns(o)}</select>
      <div id="filter-condition">${o.condition}</div>
      <div class="actions">${EK.button("Cancel", { kind: "quiet", size: "s", act: "pop-close" })}${EK.button("Add filter", { size: "s", type: "submit" })}</div></form>`;
  };
  /** Its columns, those whose name has what was typed. */
  EK.filterColumns = function (o) {
    var find = String(o.find || "").toLowerCase();
    return [["measure", "Measures"], ["setting", "Settings"]].map(function (g) {
      var list = o.cols.filter(function (c) { return c.group === g[0] && c.label.toLowerCase().indexOf(find) >= 0; });
      return list.length ? html`<optgroup label="${g[1]}">${list.map(function (c) { return html`<option value="${c.key}"${attrs({ selected: c.key === o.column })}>${c.label}</option>`; })}</optgroup>` : "";
    });
  };
  /** The condition and the value of the chosen column. o: {col, ops ([{op, words}]), op, value (a text; of "one_of" a list), error}. */
  EK.filterCondition = function (o) {
    var col = o.col, control, msg = o.error ? "filter-error" : null;
    if (!col) return html`<p class="type-small ink-2">No setting or measure of that name.</p>`;
    function options(list) { return list.map(function (v) { return html`<option value="${v}"${attrs({ selected: String(o.value) === String(v) })}>${v}</option>`; }); }
    if (o.op === "one_of") {
      control = html`<div class="filter-values" role="group" aria-label="Values">${col.choices.map(function (v) {
        return html`<label><input type="checkbox" class="ck" name="filter-value" value="${v}"${attrs({ checked: Array.isArray(o.value) && o.value.indexOf(String(v)) >= 0 })}> ${v}</label>`;
      })}</div>`;
    } else if (col.type === "bool" || (col.group === "setting" && (col.choices || []).length)) {
      control = html`<select class="input" id="filter-value" aria-label="Value"${attrs({ "aria-describedby": msg })}><option value="">Choose…</option>${options(col.type === "bool" ? ["on", "off"] : col.choices)}</select>`;
    } else {
      var unit = col.goal ? "% " + (col.direction === "higher" ? "higher" : "lower") : col.unit;
      control = html`<span class="nu-box${o.error ? " is-error" : ""}"><input type="text" id="filter-value" aria-label="Value"${attrs({ inputmode: col.group === "measure" || col.type === "int" || col.type === "float" ? "decimal" : null, value: Array.isArray(o.value) ? "" : o.value || "",
        "aria-invalid": o.error ? "true" : null, "aria-describedby": msg })} autocomplete="off">${unit ? html`<span class="nu-unit">${unit}</span>` : ""}</span>`;
    }
    var choose = o.ops.length > 1 ? html`<select class="input" id="filter-op" aria-label="Condition" data-change="filter-op">${o.ops.map(function (x) { return html`<option value="${x.op}"${attrs({ selected: x.op === o.op })}>${x.words}</option>`; })}</select>`
      : html`<span class="type-small ink-2">is</span>`;
    return html`<div class="filter-line">${choose}${control}</div>${o.error ? html`<p class="field-msg is-error" id="filter-error" role="alert">${o.error}</p>` : ""}${col.goal ? html`<p class="card-note">Combinations without a percent are left out.</p>` : ""}`;
  };

  /** ColumnsPanel: the popover of which columns are on. o: {cols (those that can be off), off (their keys that are), settings (there are some, of which a row may have changed), onlyChanged}. */
  EK.columnsPanel = function (o) {
    var number = 0;
    function part(title, group) {
      var list = o.cols.filter(function (c) { return c.group === group; });
      return list.length ? html`<div data-part="${group}"><h4 class="type-label">${title}</h4>${list.map(function (c) {
        var n = group === "setting" ? ++number : null;
        return html`<label data-name="${c.label.toLowerCase()}">${n ? html`<span class="pop-n" aria-hidden="true">${n}</span>` : ""}<input type="checkbox" class="ck" data-change="column" data-arg="${c.key}"${attrs({ checked: o.off.indexOf(c.key) < 0 })}><span>${c.label}</span></label>`;
      })}</div>` : "";
    }
    return html`<div class="combo-pop" role="dialog" aria-label="Choose columns"><h3>Columns</h3>
      <input type="text" class="input" id="column-find" data-input="column-find" placeholder="Find a setting" aria-label="Find a setting" autocomplete="off">
      ${o.settings ? html`<label><input type="checkbox" class="ck" id="column-changed" data-change="columns-changed"${attrs({ checked: !!o.onlyChanged })}><span>Only settings changed on this page</span></label>` : ""}
      <div class="pop-list">${part("Measures", "measure")}${part("Settings", "setting")}${part("Other", "by")}</div>
      <div class="actions">${EK.button("Show all", { kind: "secondary", size: "s", act: "columns-all" })}${EK.button("Done", { size: "s", act: "pop-close" })}</div></div>`;
  };

  var OUTCOME_WORDS = { lower: "lower", higher: "higher", same: "the same", failed: "did not finish" };
  /** How a case's value went against the starting point's, in a word; "not run" without one. */
  EK.outcomeWord = function (outcome) { return OUTCOME_WORDS[outcome] || "not run"; };
  /** Which way an outcome is, by the goal's direction: "good", "bad", "same", "failed" or "none". */
  function outcomeKind(outcome, direction) {
    if (outcome === "lower" || outcome === "higher") return outcome === (direction === "higher" ? "higher" : "lower") ? "good" : "bad";
    return outcome === "same" || outcome === "failed" ? outcome : "none";
  }
  /** The outcomes a combination has, the goal's way first: [[outcome, its count]]; *not run* without one, as the document has none. */
  function outcomes(cases, direction) {
    var way = direction === "higher" ? ["higher", "lower"] : ["lower", "higher"];
    return way.concat(["same", "failed"]).filter(function (k) { return cases[k] > 0; }).map(function (k) { return [k, cases[k]]; })
      .concat((cases.by_case || []).some(function (c) { return c.outcome == null; }) ? [[null, null]] : []);
  }
  function outcomeSaid(o) { return (o[1] == null ? "" : EK.int(o[1]) + " ") + EK.outcomeWord(o[0]); }
  /** CaseCells: one cell per study case in the study's own order, its colour by the goal's direction, its word on it. cases: a
      row's `cases`; o: {direction}. */
  EK.caseCells = function (cases, o) {
    var list = cases.by_case || [], said = outcomes(cases, o.direction), cut = said.length > 1 && said[said.length - 1][0] == null;
    var words = said.map(function (x) { return cut && x[0] == null ? "the rest not run" : outcomeSaid(x); }).join(", ");
    return html`<div class="case-cells${list.length > 60 ? " is-many" : ""}" role="img" aria-label="${EK.plural(cases.of, "case")}: ${words}" style="--n:${Math.min(list.length, list.length > 60 ? 24 : 12)}">${list.map(function (c) {
      return html`<i class="is-${outcomeKind(c.outcome, o.direction)}" title="${c.case}: ${EK.outcomeWord(c.outcome)}"></i>`;
    })}</div>`;
  };
  /** Its legend: the words, with the document's counts. */
  EK.caseLegend = function (cases, o) {
    return html`<div class="case-legend">${outcomes(cases, o.direction).map(function (x) { return html`<span><i class="is-${outcomeKind(x[0], o.direction)}" aria-hidden="true"></i>${outcomeSaid(x)}</span>`; })}</div>`;
  };

  /** PickedBar: what is picked, its numbers to open, the press that lets it go and, of two, the one that puts them side by side.
      picks: [{id, n}]. */
  EK.pickedBar = function (picks, href) {
    if (!picks.length) return "";
    var numbers = picks.map(function (p) { return html`<a class="link" href="${href(p)}" data-act="row" data-arg="${p.id}" aria-label="Open combination ${p.n}">${p.n}</a>`; });
    return html`<div class="picked-bar"><p><b>${picks.length} picked:</b> ${EK.join(numbers, " and ")}</p><div class="actions">${EK.button("Clear", { kind: "secondary", size: "s", act: "unpick-all" })}${picks.length > 1 ? EK.button("Compare the two", { size: "s", act: "compare-two" }) : ""}</div></div>`;
  };

  /** PickedTray: the picked bar of a phone, at its bottom: how many, their numbers, and the presses on them. picks: [{id, n}]. */
  EK.pickedTray = function (picks) {
    if (!picks.length) return "";
    return html`<div class="tray" role="region" aria-label="Picked combinations"><p>${picks.length} picked · ${picks.map(function (p) { return p.n; }).join(", ")}</p>${EK.button("Clear", { kind: "secondary", act: "unpick-all" })}${picks.length > 1 ? EK.button("Compare", { act: "compare-two" }) : ""}</div>`;
>>>>>>> 4b7e10467d24fd651109ef22d374344954786049
  };

  /** HoverCard: the combination under the pointer (or focus, or tap). */
  EK.hoverCard = function (lines, o) {
    o = o || {};
    return html`<div class="hover-card" role="tooltip" id="hover-card"><span class="hc-head">${lines[0]}</span><span class="type-body">${lines[1] || ""}</span>
      ${lines[2] ? html`<span class="type-small ink-2">${lines[2]}</span>` : ""}
      ${o.hint ? html`<span class="type-small accent-ink">${o.hint}</span>` : ""}${o.close ? EK.button("Close", { kind: "quiet", size: "s", act: "hover-close" }) : ""}</div>`;
  };

  /** RunList: the study's runs with their verdicts, the current one marked. */
  EK.runList = function (runs, current, hrefFor) {
    return html`<ul class="run-list">${runs.map(function (r) {
      var on = r.id === current;
      return html`<li><a class="run-row${on ? " is-on" : ""}" href="${hrefFor(r)}"${attrs({ "aria-current": on ? "true" : null })}>
        ${EK.verdictMark(r.mark || "open", 28)}<span class="run-when">${EK.when(r.started_at) || r.id}</span><span class="type-small ink-2">${r.line || r.phase || ""}${r.history ? html`<span class="run-history">${r.history}</span>` : ""}</span>
        ${on ? html`<span class="type-label accent-ink">this one</span>` : ""}</a></li>`;
    })}</ul>`;
  };

  // ------------------------------------------------------------------ Ask Pepper
  EK.chatBubble = function (text, mine) {
    return html`<p class="bubble type-small${mine ? " is-mine" : ""}">${mine ? html`<span class="sr-only">You: </span>` : html`<span class="sr-only">Pepper: </span>`}${text}</p>`;
  };
  EK.thinkingRow = function () {
    var dots = [0, 1, 2].map(function (i) { return '<circle cx="' + (6 + i * 12) + '" cy="6" r="4" style="fill:var(--ink-2)" class="breathe"/>'; }).join("");
    return html`<div class="thinking" role="status">${raw('<svg width="36" height="12" aria-hidden="true">' + dots + "</svg>")}
      <span class="type-small ink-2">Thinking… up to a minute</span>${EK.button("Cancel", { kind: "quiet", size: "s", act: "ask-cancel" })}</div>`;
  };

  /** ProposalCard: proposed, edited, applied, dismissed, not expressible. */
  EK.proposalCard = function (o) {
    if (o.state === "dismissed") {
      return html`<div class="proposal is-dismissed"><span class="type-small ink-2">Dismissed: ${o.title}</span>
        ${EK.button("Show", { kind: "quiet", size: "s", act: "card-show", arg: o.key })}</div>`;
    }
    var top = o.state === "applied"
      ? html`<span class="proposal-top"><span class="type-label ink-2">${o.kindWord}</span><span class="type-small tone-good strong applied">${EK.icon("good", 18)}Applied</span></span>`
      : html`<span class="type-label ink-2">${o.kindWord}</span>`;
    var check = o.check ? html`<p class="type-small proposal-check">${EK.icon(o.problem ? "warning" : "good", 18)}<span>${o.check}</span></p>` : "";
    var acts;
    if (o.state === "edited") acts = [EK.button("Apply edit", { size: "s", act: "card-apply", arg: o.key }), EK.button("Cancel", { kind: "quiet", size: "s", act: "card-edit", arg: o.key })];
    else if (o.state === "applied") acts = [];
    else if (o.problem) acts = [EK.button("Edit", { kind: "secondary", size: "s", act: "card-edit", arg: o.key }), EK.button("Dismiss", { kind: "quiet", size: "s", act: "card-dismiss", arg: o.key })];
    else acts = [EK.button("Apply", { size: "s", act: "card-apply", arg: o.key }), EK.button("Edit", { kind: "secondary", size: "s", act: "card-edit", arg: o.key }),
      EK.button("Dismiss", { kind: "quiet", size: "s", act: "card-dismiss", arg: o.key })];
    return html`<article class="proposal is-${o.state || "proposed"}" data-card="${o.key}">${top}<p class="type-body strong">${EK.figures(o.title)}</p>
      ${o.state === "edited" ? o.editor : html`<p class="type-small ink-2">${o.detail || ""}</p>`}${check}
      ${acts.length ? html`<div class="proposal-acts">${acts}</div>` : ""}</article>`;
  };

  // ------------------------------------------------------------------ Compare
  /** CompareView row: two columns aligned by a label; on a phone A then B under it. */
  EK.compareView = EK.compareRow = function (label, a, b, note) {
    return html`<section class="compare-row"><h3 class="type-label ink-2">${label}</h3>
      <div class="cmp-side"><span class="cmp-tag phone-only" aria-hidden="true">A</span><div>${a}</div></div>
      <div class="cmp-side"><span class="cmp-tag phone-only" aria-hidden="true">B</span><div>${b}</div></div>${note ? html`<div class="cmp-note">${note}</div>` : ""}</section>`;
  };
  EK.verdictLine = function (kind, head, sub) {
    return html`<div class="verdict-line">${EK.verdictMark(kind, 36)}<div><p class="type-heading">${EK.figures(head)}</p><p class="type-small ink-2">${sub || ""}</p></div></div>`;
  };
  /** CasePair: shared held-back cases, A's dot and B's square on one axis. rows: [[name, a, b]] (improvements in %). */
  EK.casePair = function (rows, o) {
    o = o || {};
    var w = o.width || 1000, l = 64, r = 16, rh = 30;
    var all = []; rows.forEach(function (x) { if (x[1] != null) all.push(x[1]); if (x[2] != null) all.push(x[2]); });
    var A = Math.floor(Math.min(-1, Math.min.apply(null, all.concat([0])) - 0.5)), B = Math.ceil(Math.max(3, Math.max.apply(null, all.concat([0])) + 0.5));
    function X(v) { return l + (v - A) / (B - A) * (w - l - r); }
    var H = rows.length * rh + 30, out = [];
    var step = B - A <= 8 ? 1 : B - A <= 20 ? 2 : 5;
    for (var v = A; v <= B; v++) {
      if (v % step || v === 0) continue;
      out.push('<line x1="' + X(v).toFixed(1) + '" y1="4" x2="' + X(v).toFixed(1) + '" y2="' + (rows.length * rh + 6) + '" style="stroke:var(--line-rule)" stroke-width="1"/>' +
        '<text x="' + X(v).toFixed(1) + '" y="' + (rows.length * rh + 22) + '" text-anchor="middle" style="fill:var(--ink-2);font:500 11px var(--mono)">' + (v > 0 ? "+" : "−") + Math.abs(v) + " %</text>");
    }
    out.push('<line x1="' + X(0).toFixed(1) + '" y1="4" x2="' + X(0).toFixed(1) + '" y2="' + (rows.length * rh + 6) + '" style="stroke:var(--ink-1)" stroke-width="1.5"/>' +
      '<text x="' + X(0).toFixed(1) + '" y="' + (rows.length * rh + 22) + '" text-anchor="middle" style="fill:var(--ink-1);font:700 11px var(--sans)">today</text>');
    rows.forEach(function (x, i) {
      var y = 6 + i * rh + rh / 2;
      out.push('<text x="' + (l - 10) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end" style="fill:var(--ink-1);font:500 12px var(--mono)">' + EK.esc(x[0]) + "</text>");
      if (x[1] != null && x[2] != null) out.push('<line x1="' + X(Math.min(x[1], x[2])).toFixed(1) + '" y1="' + y + '" x2="' + X(Math.max(x[1], x[2])).toFixed(1) + '" y2="' + y + '" style="stroke:var(--line-edge)" stroke-width="2"/>');
      if (x[1] != null) out.push('<circle cx="' + X(x[1]).toFixed(1) + '" cy="' + y + '" r="6" style="fill:var(--ink-1)"/>');
      if (x[2] != null) out.push('<rect x="' + (X(x[2]) - 5.5).toFixed(1) + '" y="' + (y - 5.5).toFixed(1) + '" width="11" height="11" style="fill:var(--surface-page);stroke:var(--ink-1)" stroke-width="2"/>');
    });
    var aria = "Held-back cases joined by name: " + rows.map(function (x) { return x[0] + ": A " + EK.better(x[1]) + ", B " + EK.better(x[2]); }).join("; ");
    return html`${raw('<svg class="case-pair" width="100%" viewBox="0 0 ' + w + " " + H + '" role="img" aria-label="' + EK.esc(aria) + '">' + out.join("") + "</svg>")}
      <div class="legend type-small ink-2"><span><svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="5.5" style="fill:var(--ink-1)"/></svg>A</span>
      <span><svg width="12" height="12" aria-hidden="true"><rect x="1" y="1" width="10" height="10" style="fill:var(--surface-page);stroke:var(--ink-1)" stroke-width="2"/></svg>B</span><span>right: better than today</span></div>`;
  };

  // ------------------------------------------------------------------ the locked page
  EK.lockedPage = function () {
    return html`<div class="locked"><div class="locked-card">${EK.pepper("cocoon-asleep", 96)}
      <h1 class="type-title">Open the app from its own address</h1>
      <p class="type-body">Open the app from the address printed in the window it runs in.</p></div></div>`;
  };
})();
