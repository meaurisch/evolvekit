/* evolvekit app: what a study's state says, in the design's words.
   One place decides the verdict mark, Pepper's phase and the card's lines, so
   Home, the Study page and the companion never disagree. The rule itself is
   the server's: the page says "use it" only when the final check's decision
   is "use" (`decision` from the run). */
(function () {
  "use strict";
  var EK = window.EK;

  /** The verdict mark for a decision: use, keep, worse, none (one case, nothing to check), open (no answer yet), error. */
  EK.markOf = function (s) {
    if (!s) return "open";
    if (s.kind === "failed" || s.kind === "broken") return "error";
    if (s.kind !== "finished") return "open";
    return { use: "use", keep: "keep", worse: "worse", single: "none", none: "none", skipped: "none" }[s.decision] || (s.tone === "bad" ? "worse" : s.tone === "warn" ? "keep" : "none");
  };

  /** Pepper's phase. Every finished study hatches: bright on use it, dull on every other answer.
      A final check that was stopped stays in the cocoon, asleep. */
  EK.pepperPhase = function (s) {
    if (!s) return "egg";
    if (s.kind === "draft" || s.kind === "queued" || s.kind === "broken") return "egg";
    if (s.kind === "finished") return s.decision === "use" ? "butterfly" : "butterfly-dull";
    if (s.check_stopped) return "cocoon-asleep";
    if (s.phase === "check") return "cocoon-late";
    if (s.phase === "starting") return "egg";
    var r = s.rounds || {};
    if (s.kind === "running") {
      if (s.continued || !r.planned) return "caterpillar";
      return (r.done || 0) >= r.planned / 2 ? "cocoon" : "caterpillar";
    }
    return "caterpillar"; // stopped or failed in the search
  };

  /** "Keep today's settings", "Keep today's data" or "Keep today's code", by what the study changes. */
  EK.keepWords = function (s) {
    return s && s.what === "data" ? "Keep today’s data" : s && s.what === "code" ? "Keep today’s code" : "Keep today’s settings";
  };

  /** "on cost as PyVRP counts it (lower)": the goal's measure and which way is better; a trade-off's
      measures each have their own way, so it says none. */
  EK.goalWords = function (goal) {
    if (!goal || !(goal.says || goal.label)) return "";
    if (goal.tradeoff) return " on " + (goal.says || goal.label);
    return " on " + (goal.says || goal.label) + " (" + (goal.direction === "higher" ? "higher" : "lower") + ")";
  };
  /** The verdict in a word or two, for a kicker: the headline itself is the number. */
  EK.verdictWord = function (d) {
    return { use: "Use it", keep: "Keep", worse: "Worse", single: "No answer", skipped: "Nothing better" }[d] || "Finished";
  };
  /** The answer's headline and its second line, from the decision and the numbers. */
  EK.answerWords = function (s) {
    var d = s.decision, mean = s.mean, on = EK.goalWords(s.goal);
    if (d === "use") return { head: EK.better(mean) + on, sub: "" };
    if (d === "keep") return { head: EK.keepWords(s), sub: (mean != null ? EK.better(mean) + on + ", but not sure enough" : "Not proven on new cases") };
    if (d === "worse") return { head: EK.better(mean) + on, sub: EK.keepWords(s) + "." };
    if (d === "single") return { head: (mean != null ? EK.better(mean) : "A number") + on + " on one case", sub: "One case gives no range, so no answer." };
    if (d === "skipped" && s.not_run) return { head: "The search did not run", sub: (s.verdict && s.verdict.line) || "Continue it to give the search its time." };
    // A trade-off no point of which was checked: the verdict's own words, which say why (a pick refused) and what to do.
    if (d === "skipped" && (s.goal || {}).tradeoff) return { head: ((s.verdict && s.verdict.line) || "No point of the trade-off has been checked").replace(/\.$/, ""), sub: (s.verdict && s.verdict.advice) || EK.keepWords(s) + " for now." };
    if (d === "skipped") return { head: "Nothing beat the starting point", sub: EK.keepWords(s) + "." };
    return { head: "No answer", sub: s.line || "" };
  };

  /** Why the chance of a keep that failed more runs than the starting point (`failed_more`) is not its answer. */
  EK.failedMoreWords = function (n) { return "The chance does not decide: it failed " + EK.plural(n, "run") + " the starting point finished"; };

  /** The caption of a range: the chance and the range's ends, or why there is no range. The range is
      the 90 % range (`range90`), named so, its low end the sentence's "at least" / "at worst" to the digit
      (decision 15); a use states its chance in figures even when almost certain. A comparison written
      before A1 (`posterior: false`, only `ci95`) keeps its own range and words for the chance. A keep that
      failed more runs than the starting point (`failed_more`, decision 14a) says its chance does not decide. */
  EK.rangeCaption = function (s) {
    var r = EK.shownRange({ mean: 0, range90: s.range90, ci95: s.ci95 });
    if (!r) return "One case: a number, no range";
    var range = EK.rangeWords(r[1], r[2], r[3], r[4]), legacy = s.posterior === false, rule = legacy ? 0.9 : 0.95;
    if (s.decision === "use" && !legacy && s.chance != null && s.chance >= 0.995) return "Almost certain: a chance over 99 % · " + range;
    if (s.decision === "keep" && s.failed_more) return EK.failedMoreWords(s.failed_more) + " · " + range;
    if (s.decision === "keep" && s.chance != null && s.chance < rule) return (legacy ? "Chance under 90 % · " : "Chance under 95 % · ") + range;
    return s.chance != null ? EK.capital(EK.chanceWords(s.chance, s.posterior)) + " · " + range : range;
  };

  /** The caption of an answer in which every held-back case moved the same (`tied`, one measure or levels): the
      chance, and the server's `signs` ("The same on every held-back case: 20.0 % better, read by the signs of its
      3 held-back cases") in place of a range of zero width. */
  EK.tiedCaption = function (f) {
    var said = f.decision === "keep" && f.failed_more ? EK.failedMoreWords(f.failed_more)
      : f.chance != null ? EK.capital(EK.chanceWords(f.chance, f.posterior)) : "";
    return [said, f.signs].filter(Boolean).join(" · ");
  };

  /** Whether a `final` is a pick's check: its `numbers_from` names the role of the measure the answer is
      read on (goals in order name a level instead). */
  EK.isPick = function (f) { return !!(f && f.numbers_from && "role" in f.numbers_from); };

  /** A pick's head: its place among the picks that count (`ordinal` of its entry in `picks.used`, whose `n` is
      `pick`) and its decision, "Pick 2 of 3: Use"; "The pick: Use" when the ledger (`picks`) does not say its place. */
  EK.pickHead = function (f) {
    var picks = f.picks || {}, own = (picks.used || []).filter(function (u) { return u.n === f.pick; })[0];
    var place = own && picks.allowed ? "Pick " + (own.ordinal || own.n) + " of " + picks.allowed : "The pick";
    return place + ": " + ({ use: "Use", worse: "Worse" }[f.decision] || "Keep");
  };

  /** A pick's chance (`EK.isPick`): the smallest of its judged measures' chances in the server's own words
      (`chance_words`, at the comparison's own level), never a level or a rounding made here, said of the
      measure it is read on and of what it is a chance of by that measure's role: "Least sure measure: cost,
      13 % chance that it loses no more than allowed". `measure` is the results' `measure` (its `label`), else
      the measure's key (`numbers_from.kpi`) names it. "" without a chance. */
  EK.pickChance = function (f, measure) {
    if (!f || !f.chance_words) return "";
    var from = f.numbers_from || {}, name = (measure && measure.label) || from.kpi;
    var of = from.role === "may_lose" ? "that it loses no more than allowed" : "that it gains";
    return "Least sure measure: " + (name ? name + ", " : "") + f.chance_words + " chance " + of;
  };

  /** The caption under a pick's range: `pickChance`, or, on a keep that failed more runs than the
      starting point, that the chance does not decide; then the range at the pick's own level when it has
      one (`EK.shownRange`: a measure compared in percent), whose low end is the sentence's "at least"; for
      a measure read by the signs of its held-back cases (`by_signs`), that, and no range: the amount when
      every case moved the same (`tied`). */
  EK.pickCaption = function (f, measure) {
    var r = EK.shownRange(Object.assign({}, f, { mean: f.mean != null ? f.mean : 0 }));
    var said = f.decision === "keep" && f.failed_more ? "The chance does not decide: it failed " + f.failed_more + " run" + (f.failed_more === 1 ? "" : "s") + " the starting point finished" : EK.pickChance(f, measure);
    var cases = f.n ? " of its " + EK.plural(f.n, "held-back case") : "";
    var signs = f.tied && f.mean != null ? "The same on every held-back case: " + EK.better(f.mean, 1) + ", read by the signs" + cases
      : f.by_signs ? "Read by the signs" + cases + ": no range" : "";
    return [said, r ? EK.rangeWords(r[1], r[2], r[3], r[4]) : signs].filter(Boolean).join(" · ");
  };

  /** What a start of a scheduled study says (POST /start's `scheduled` answer): "Scheduled: next window
      Sat 00:00", "Scheduled: its window is open now, until Sun 23:59", or after a finished campaign
      "Scheduled a new campaign: the last one finished · next window Sat 00:00". */
  EK.scheduledWords = function (res) {
    var words = (res && res.words) || "";
    return res && res.renewed ? "Scheduled a new campaign: the last one " + res.renewed + " · " + words : "Scheduled: " + words;
  };

  /** The rehearsal notice (`evolvekit app --clock`), on Home and on the Study page (persona p4, H3;
      round 2, I5): "Rehearsal clock: Mon 16 Nov 08:39, 120 × real time. Times of the windows follow
      this clock; other dates are the real time." `clock` is the API's `{line}`. */
  EK.rehearsalWords = function (clock) {
    return EK.capital(clock.line) + ". Times of the windows follow this clock; other dates are the real time.";
  };

  /** The name of the Set up row a study's first problem belongs to (`missing`: its step and key):
      "What to tune", "What may change: code", "Data changes", "Goal", "Time", "When it runs"; "Cases"
      before Set up; "the plan" for anything else. */
  EK.missingWords = function (m) {
    var key = String((m && m.key) || ""), step = (m && m.step) || 7;
    if (/^schedule\b/.test(key) || /\bschedule\b/.test(String((m && m.text) || ""))) return "When it runs";
    if (step < 4) return "Cases";
    if (step === 4) return key.indexOf("vary.code") === 0 ? "What may change: code" : key.indexOf("vary.data") === 0 ? "Data changes" : "What to tune";
    if (step === 5) return "Goal";
    if (step === 6) return "Time";
    return "the plan";
  };

  /** A Home card from one study of GET /api/home. */
  EK.cardOf = function (s) {
    var phase = EK.pepperPhase(s), r = s.rounds || {};
    var c = { slug: s.slug, name: s.name, mark: EK.markOf(s), pepper: phase, archived: !!s.archived };
    var round = r.planned ? "round " + Math.min((r.done || 0) + 1, r.planned) + " of " + r.planned : (r.done ? "round " + (r.done + 1) : "");
    if (s.kind === "draft") {
      c.kicker = "Draft";
      // What is missing, by its Set up row's name (persona p4, H6): "Set up not finished: Goal";
      // a draft with nothing missing is ready, only not started.
      c.head = s.step >= 4 ? (s.missing ? "Set up not finished: " + EK.missingWords(s.missing) : "Ready to start: not started yet") : "Cases still to add";
      c.sub = s.harness || "";
      c.pepper = "egg";
      c.href = (s.step >= 4 ? "#/setup/" : "#/start/") + EK.q(s.slug);
    } else if (s.kind === "queued") {
      c.kicker = "Queued";
      c.head = s.waiting_for ? "Starts after " + s.waiting_for : "Waits for its turn";
      c.sub = "Starts by itself" + (s.hours ? " · about " + EK.hours(s.hours) : "");
      c.timeline = { rounds: r.planned || 1, done: 0, queued: true };
    } else if (s.kind === "running") {
      c.kickerTone = "accent";
      if (s.phase === "check") {
        c.kicker = "Final check" + (s.check && s.check.planned ? " · " + s.check.done + " of " + s.check.planned + " runs" : "");
        c.head = "No answer yet";
        c.sub = "Checking on held-back cases" + (s.finish_at ? " · done around " + s.finish_at : "");
      } else if (s.continued) {
        c.kicker = "Searching again" + (round ? " · " + round : "");
        // More time asked for, or a restart after a stop or a crash: never one said for the other (persona p5, J6).
        var more = s.added_h ? "Continued: " + EK.hours(s.added_h) + " more" : null;
        c.head = more || (s.restarted ? "Continued after a restart" : "Continued");
        c.sub = (more ? "The search goes on from where it was" : "Nothing lost") + (s.finish_at ? " · done around " + s.finish_at : "");
      } else {
        c.kicker = s.phase === "starting" ? "Starting" : "Running" + (round ? " · " + round : "");
        // The best so far in `study status`'s words (the server's `best_says`), on the cases it learned from.
        c.head = (s.goal || {}).tradeoff ? (s.tradeoff_says ? EK.capital(s.tradeoff_says) + " so far" : "Nothing on the trade-off yet")
          : s.best_says ? "Best so far: " + s.best_says : "Nothing better yet";
        c.sub = (s.best_says ? "On the cases it learned from, not checked yet" : "Not checked yet") + (s.finish_at ? " · done around " + s.finish_at : "");
      }
      c.timeline = { rounds: r.planned || Math.max(1, (r.done || 0) + 1), done: r.done || 0, running: s.phase === "check" ? null : (r.done || 0) + 1,
        check: s.phase === "check" && s.check ? [s.check.done, s.check.planned] : null };
    } else if (s.kind === "finished") {
      // One world (design 3.4): the verdict's own line and advice, the label in the state line's words.
      var v = s.verdict || { says: String(s.line || "finished").replace(/^finished · /, "").split(":")[0], line: "", advice: "" };
      c.kicker = EK.capital(v.says);
      c.head = v.line || EK.capital(v.says);
      // Why a keep is still keep when every held-back case improved (persona p4, H2): under the line.
      if (v.why_keep) c.why = v.why_keep;
      c.sub = v.advice || "";
      c.range = EK.shownRange(s); // the 90 % range, or a run written before A1's own 95 % range
      // Stopped before its first round (persona p5, J1): the way on is Continue, from the card itself, as the
      // Study page's (fix round 1, M4); a study with a schedule keeps the time for its next window.
      if (s.not_run) {
        c.kickerTone = "warning";
        if (s.can_continue) {
          var more = EK.hours(s.continue_h || 1);
          c.actions = [{ text: s.scheduled ? "Search " + more + " more in the next window" : "Search " + more + " more",
            act: "continue-run", arg: s.slug, kind: "primary" }];
        }
      }
    } else if (s.kind === "campaign") {
      // Between windows (D20): the campaign's own words; no claim, the run is not checked yet.
      var camp = s.campaign || {};
      c.kicker = camp.line || "Campaign";
      if (camp.tone === "warn") c.kickerTone = "warning";
      c.head = s.first ? "Waits for its first window" : "Between windows";
      c.sub = r.planned ? (r.done || 0) + " of " + r.planned + " rounds done · not checked yet" : "";
      if (s.first) {
        c.pepper = "egg";
        c.href = "#/setup/" + EK.q(s.slug);
      } else if (r.planned) {
        c.timeline = { rounds: r.planned, done: r.done || 0, stoppedAt: (r.done || 0) + 1 };
      }
    } else if (s.kind === "stopped" && s.pick_stopped) {
      // A later pick's check was stopped: the standing pick still answers (`jobs._pick_stands`).
      var ps = s.pick_stopped;
      c.kicker = "Check of pick " + ps.unfinished + " stopped";
      c.head = "Pick " + ps.standing + " stands: " + EK.capital(ps.decision);
      c.sub = "The runs so far are kept.";
      c.timeline = { rounds: r.planned || Math.max(1, r.done || 1), done: r.done || 0, stoppedAt: (r.done || 0) + 1 };
    } else if (s.kind === "stopped") {
      c.kicker = s.check_stopped ? "Final check stopped" : "Stopped" + (r.done ? " · round " + (r.done + 1) : "");
      c.head = s.check_stopped ? "No answer yet" : s.tradeoff_says ? EK.capital(s.tradeoff_says) : s.best_says ? "Best so far: " + s.best_says : "Stopped by you";
      c.sub = s.check_stopped ? "The runs so far are kept." : s.best_says ? "On the cases it learned from, not checked yet" : "Not checked yet";
      c.timeline = { rounds: r.planned || Math.max(1, r.done || 1), done: r.done || 0, stoppedAt: (r.done || 0) + 1 };
    } else if (s.kind === "failed") {
      c.kicker = "Stopped by an error";
      c.kickerTone = "critical";
      c.head = r.done != null ? "The study stopped in round " + ((r.done || 0) + 1) : "The study stopped";
      c.sub = s.error ? String(s.error).split("\n")[0].slice(0, 90) : "Tries up to the stop are kept.";
      c.timeline = { rounds: r.planned || Math.max(1, (r.done || 0) + 1), done: r.done || 0, running: (r.done || 0) + 1, failed: true };
    } else {
      c.kicker = "Cannot be read";
      c.kickerTone = "critical";
      c.head = "This study cannot be opened";
      c.sub = s.line || "";
      c.pepper = null;
    }
    // A study with a schedule: its campaign's line ends the sub-line ("… · Campaign · next window Sat 00:00"),
    // beside the card's own words -- a finished run's verdict stays the head (D49).
    if (s.campaign && s.campaign.line && s.kind !== "campaign") c.sub = (c.sub ? c.sub + " · " : "") + s.campaign.line;
    // A later run must not hide an earlier use: "An earlier run (<id>) says use: <its verdict line>".
    if (s.earlier && s.earlier.says) c.note = s.earlier.says;
    if (s.archived) c.kicker = "Archived · " + c.kicker.charAt(0).toLowerCase() + c.kicker.slice(1);
    if (!c.href) c.href = s.kind === "broken" ? "#/" : EK.studyHref(s.slug, null);
    return c;
  };
})();
