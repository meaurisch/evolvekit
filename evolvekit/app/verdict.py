"""The verdict of a run as one document: what the final check found, in the
words the Study page shows, with the numbers behind them.

`build_verdict(root, run)` is the one place the verdict is computed. It reads
the study folder, the run's `job.json` and its `confirm/final/` files -- it
needs no server and starts no process -- and returns a document with the keys
`schema`, `study`, `run`, `phase`, `decision`, `line`, `advice`, `measure`,
`held_back`, the statistics (`mean_pct`, `ci95_pct`, `range90_pct`, `worst_pct`,
`chance`, `chance_words`; absent while there is no answer: `pending`, `stopped`,
`skipped`), `levels` (goals in order of importance), `learned_from`, `rule`,
`by_case`, `changed`, `files` and how it ran. The statistics are the final
check's `confirm.verdict_summary`, the one place that decides: `chance` is
the posterior probability of a gain, P(gain > 0); `mean_pct` the posterior
mean; `ci95_pct` a 95 % credible interval, for engineers; `range90_pct` the
90 % range a person is shown (the 5 % and 95 % quantiles; None for a
comparison written before A1, which shows its 95 % interval); and `worst_pct`
the 5 % quantile, the one-sided bound the rule reads and the 90 % range's low
end, the same number -- so "use" holds exactly when the chance
of a gain is at least 95 % (and then the worst case shown is no loss). A
comparison written before A1 keeps the rule, the words and the `rule`
sentence it was decided by (`posterior: false`). In `by_case`,
`start` and `best` are a held-back case's means over the final check's runs
and `change_pct` is the case's measured gain (its log gain over the runs, in
percent), so the two need not agree with each other. `combinations` counts every combination the
search measured, the starting point among them: a plan of 2 combinations a
round for 2 rounds gives 5. `planned` holds the plan's `rounds` and
`combinations`; `time_note`, only when the time per case is below the harness's own (the settings may not hold
at a longer limit); `how_it_ran`, only when fewer rounds ran than planned (or all
of them, but some combinations repeated one already tried) or its AI budget
was used up, says so in a sentence (`how_it_ran`). `why_keep`, only on a
`keep` whose held-back cases all moved the goal's way while its range still
allows a loss, says in one sentence why it is still keep (`why_keep`; when the check found
that only more held-back cases could firm the answer, `limited_by: "cases"` and that sentence is
its fallback). `converged`, only on a run whose search ended early
because it settled, says where the time it saved went (`converged_of`). `against_defaults`,
only on a warm-started study whose final check answered, sets the same held-back runs against
those of the latest study that started from the harness defaults (`against_defaults_of`):
information about the same runs, by the same rule, never another answer. `spent`, on a run
with AI, is what its AI spent (`ai_spent`): `{usd, cap_usd, line}`, or
`{requests, line}` for a provider that counts requests; both with `requests`,
`tokens_in`, `tokens_out` and `tokens`, the two together.

`tradeoff`, only on a run that trades measures, is its trade-off document in
the study folder (None while it has none). Such a run also has `picks`, the
study's (`pick_state`), and `pick`, the number of its standing pick (None
without one). Until a pick of it is finished its decision is `skipped`,
`measure` is the first of its measures, there is no `rule`, and nothing here
speaks for any point; after, the document is its standing pick's check
(`picks.answer`): its decision and line (`pick_line`), `measures` (each measure
judged and reported, `_pick_measures`), `rule` at the level the comparison was
declared with, `measure` and the numbers of the measure the answer is read on
(`numbers_from`), its held-back rows and what its settings changed.

What a finished run's page shows beside its answer is here too, all of it
absent while the run is live and where its files do not say it: `found`
(`found_of`), when the search found its best; `near` (`near_of`), how many
combinations came about as close; `measures` (`measures_of`), every measure on
the held-back cases -- of a pick's check its own `measures` above stand in its
place; `held_back`'s counts of `by_case[].outcome`; `check`
(`check_of`), how much the final check ran; and `why_not_search`, on a `keep`,
why the search's own figure is not the answer. `changed` has the range the
study declared for each setting (`with_ranges`), and `unchanged` the labels of
the settings that stayed. None of them has a say in `decision`, `line` or
`advice`, and a kind of case whose answer the run still holds back has none
that says anything of it (`withhold`). The page
(`jobs.results`), the command line and the report all render from it, so they
cannot disagree.

A change every paired run of which gave exactly the starting point's result
(`confirm.identical_runs`) is `keep` with `no_difference_line` and no figures
at all: no range or chance can say anything about a change no run exercised.

A bake-off's document (a run of `study bakeoff`) also holds `candidates`:
`[{"ref", "commit", "decision", "line", "mean_pct", "ci95_pct", "range90_pct", "worst_pct",
"chance", "by_case"}]`, one per branch in the order given, each against the
starting point by the same rule (numbers absent while there is no answer, and
for a branch that changed no run, which has `same: true` instead); `by_case`
is that branch's held-back rows, in the keys of the run's own `by_case`. Its own
`decision` and `line` are the chosen branch's -- the largest mean among those
whose decision is `use` -- said as one of N (with N of 2 or more it adds that
the branch was chosen among N: it passed the stricter check for choosing among N, but its figures are its own, and picking the best of N tends to overstate them;
a branch whose own chance passes the rule but not Holm's over the branches is
`keep`, its line says so), or `keep` with "None of the N
branches is shown to beat the starting point." and then no figures, held-back
rows or changes of its own: no unnamed branch speaks for the run. The key
exists only on bake-off runs.

The words themselves -- the chance in whole percent, the decision of a run made
before runs decided, and the sentences of the final check -- live here too.
"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path
from typing import Any

from evolvekit.confirm import (BASELINE, LEGACY_RULE_WORDS, LIMITED_BY_CASES, PICK_CHANCE_IS, PICKS_ALLOWED, RULE_WORDS,
                               USE_CHANCE, WORSE_CHANCE, chance_pct, decide, decision_of, failed_more, failed_words,
                               identical_runs, is_posterior, level_pct, pick_range_name, pick_rule_words, read_on_row,
                               t_cdf)
from evolvekit.stats import Posterior, pct_from_log

__all__ = ["DECISIONS", "RANGE_NAME", "SCHEMA", "ai_spent", "best_so_far", "build_verdict", "check_of", "converged_of", "found_of", "how_it_ran", "is_pick",
           "measures_of", "near_of", "time_note", "no_difference_line", "number_text", "pick_line", "pick_state", "range90_of",
           "read_on_goal", "rule_note", "rule_note_of", "rule_of", "rule_words", "traded_elapsed", "tried_of", "why_keep",
           "why_not_search", "with_ranges", "withhold", "withhold_results"]

SCHEMA = 2
"""Bumped when a key of the document changes meaning."""
DECISIONS = ("use", "keep", "worse", "none", "single", "pending", "stopped", "skipped")
"""What a run's final check came to: `use`, `keep`, `worse` by the rule;
`none` when nothing beat the starting point; `single` with one held-back
case; `pending` before there is a final check; `stopped` when the check was
stopped; `skipped` for every other skip (no cases held back)."""
NUMBERS = ("mean_pct", "ci95_pct", "range90_pct", "worst_pct", "chance", "chance_words")
"""The statistics of the document: absent while there is no answer."""
_NO_ANSWER = ("pending", "stopped", "skipped")
_STAYED_BEST = "starting point stayed the best"
"""What `execute._final_check` records when no combination beat the start."""
NOT_CHECKED = "No point of the trade-off has been checked."
"""What a run that trades measures says of its final check (`execute.NOT_CHECKED`)."""
_UNCHECKED = "no point of the trade-off has been checked"
"""`execute.NOT_CHECKED`, the skip of a run that trades measures and waits for a pick: any other skip of such
a run says why no point was checked, and is its line."""
_NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four"}
LEVELS_PICK = " The order and the tolerances of the goal say which."
"""What the rule of a pick the search made in the order of the goal's levels adds (`pick: levels`)."""
_NOT_RUN = "the search did not run"
"""What `execute._final_check` records when the search stopped before its first round (`execute.NOT_RUN`)."""
OUTCOMES = ("better", "worse", "same", "failed")
"""What a held-back case came to (`_outcome`), and `held_back`'s counts of them."""
SAME_PCT = 0.05
"""A case or a measure that moved by less than this many percent counts as `same`."""
DOWNLOADS = "downloads"
VALUES = "values.json"
"""The values the exports in `downloads/` were written from: an input, not an export."""


def _not_run(final: dict[str, Any]) -> bool:
    """Whether the run's search stopped before its first round (`execute.NOT_RUN`)."""
    return bool(final.get("not_run")) or str(final.get("skipped") or "").startswith(_NOT_RUN)


def _pct(value: float | None, digits: int = 1) -> str:
    return "" if value is None else f"{abs(value):.{digits}f} %"


def _better_word(direction: str) -> str:
    return "lower" if direction == "lower" else "higher"


def number_text(value: float, digits: int = 1) -> str:
    """`value` to `digits` places, never "-0.0": a value that rounds to zero
    has no sign."""
    text = f"{value:.{digits}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


SIGNS_WORDS = "The same on every held-back case"
"""What a tied answer says in place of a range (`EK.tiedWords` in words.js says the same)."""


def tied_words(mean: float | None, n: int, unit: str = "percent") -> str:
    """"The same on every held-back case: 20.0 % better, read by the signs of its 3 held-back cases": what an
    answer in which every case moved by the same amount says in place of a range of zero width."""
    size = "" if mean is None else f"{abs(mean):.1f} %" if unit == "percent" else f"{abs(mean):.4g}"
    way = "better" if (mean or 0) >= 0 else "worse"
    return f"{SIGNS_WORDS}: {size + ' ' if size else ''}{way}, read by the signs of its {n} held-back case{'s' if n != 1 else ''}"


def _tied_words(base: dict[str, Any], decision: str, mean: float, chance: float | None, posterior: bool,
                goal: dict[str, Any], better: str, worse: str, cases: str, keep: str, new: str, use_advice: str,
                result: dict[str, Any]) -> dict[str, Any]:
    """The line of a one-measure answer in which every held-back case moved the same: its chance is the signs',
    and no range is given (it would have zero width)."""
    said = tied_words(mean, int(base["n"]))
    words = _chance_words(chance, posterior)
    of_gain = "" if not words else f"a chance of {words} of a gain"
    lead = f"{_pct(mean)} {better if mean >= 0 else worse} {goal['says']}"
    if decision == "use":
        return {**base, "state": "confirmed", "line": f"Probably better: {lead}, {of_gain}; {said[0].lower() + said[1:]}.",
                "advice": use_advice}
    if decision == "worse":
        return {**base, "state": "worse", "line": f"Worse on {cases}: {lead}, {of_gain}; {said[0].lower() + said[1:]}.",
                "advice": f"{keep}: {new} did worse on cases the search never saw."}
    held = result.get("holm") or {}
    if held.get("passed") is False and held.get("own") == "use":
        return {**base, "state": "unclear",
                "line": f"Not proven on {cases} with {held['k']} {held['what']} compared: {lead}, {of_gain}.",
                "advice": f"{keep} for now: the gain is not proven among {held['k']} {held['what']} compared."}
    more = failed_more(result)
    parts = [failed_words(more)] if more is not None else []
    return {**base, "state": "unclear",
            "line": f"Not proven on {cases}: {'; '.join([*parts, lead + ', ' + of_gain if of_gain else lead, said[0].lower() + said[1:]])}.",
            "advice": f"{keep} for now: the gain is not proven."}


def _span(low: float, high: float) -> str:
    """A 95 % interval of an improvement in percent, in words."""
    if low > 0:
        return f"likely between {number_text(low)} % and {number_text(high)} % better"
    if high < 0:
        return f"likely between {number_text(-high)} % and {number_text(-low)} % worse"
    # An end that rounds to 0.0 is "about the same", as the bar's text says, never "0.0 % worse".
    low_text = "about the same" if number_text(-low) in ("0.0", "0") else f"{number_text(-low)} % worse"
    high_text = "about the same" if number_text(high) in ("0.0", "0") else f"{number_text(high)} % better"
    if low_text == high_text:
        return "about the same"
    return f"somewhere between {low_text} and {high_text}"


_LEGACY_USE_CHANCE = 0.9
"""The threshold the chance words of a comparison written before A1 guard."""


def _chance_words(p: float | None, posterior: bool = True) -> str:
    """A chance of a gain in whole percent: "about 96 %", "almost certain"
    from 0.995 and "less than 1 %" under 0.005; nothing for no chance. A
    chance just under the rule's 95 % says so ("under 95 %"), never rounding
    up to read like a pass, and one just over worse's 5 % says so ("over 5 %").
    A comparison written before A1 (`posterior=False`) guards its own 90 %
    ("under 90 %")."""
    if p is None:
        return ""
    if p >= 0.995:
        return "almost certain"
    pct, rule = round(p * 100), USE_CHANCE if posterior else _LEGACY_USE_CHANCE
    if p < rule and pct >= round(rule * 100):
        # 0.947 would round to "about 95 %", which reads like the rule's 95 % when the rule said no.
        return f"under {round(rule * 100)} %"
    if posterior and p > WORSE_CHANCE and pct <= round(WORSE_CHANCE * 100):
        # 0.052 would round to "about 5 %", which reads like worse's 5 % when the rule said keep.
        return f"over {round(WORSE_CHANCE * 100)} %"
    if pct < 1:
        return "less than 1 %"
    return f"about {pct} %"


def _chance_of(summary: dict[str, Any]) -> float | None:
    """The chance of a gain as the comparison says it (`verdict_summary`'s
    posterior) -- or, for a comparison written before it said so, from its
    mean and spread as `paired_summary` found it then. None without two
    cases, or without a spread to go by."""
    if summary.get("chance") is not None:
        return float(summary["chance"])
    n, mean, sd = int(summary.get("n") or 0), summary.get("mean"), summary.get("sd")
    if n < 2 or mean is None or sd is None:
        return None
    if sd > 0:
        return t_cdf(mean / (sd / math.sqrt(n)), n - 1)
    return 1.0 if mean > 0 else 0.0 if mean < 0 else 0.5


_NOT_REACHED = {
    # A code change: a setting the study fixes can override it, and so can code the cases never run
    # (persona round 2: a restart to the best tour when the current tour always is the best).
    "code change": "a fixed setting, or a code path these cases never reach, can leave a change without effect",
    "settings": "the setting may not reach the program",
    "data changes": "the data change may not reach the program",
}


TODAYS_CODE_LINE = "This branch is today's code (the same commit as the starting point): there is nothing to compare."


def no_difference_line(what: str) -> str:
    """The line of a change every paired run of which gave exactly today's
    result: no chance or range, and why the study may not exercise it --
    for a code study, for settings, for data changes (`jobs._what`)."""
    why = _NOT_REACHED.get(what, "the change may not reach the program")
    return ("No difference in any run: every run of this change gave exactly today's result, "
            f"so the study may not exercise it: {why}.")


def _identical(comparison: dict[str, Any], runs: list[dict[str, Any]]) -> None:
    """Mark each candidate of a comparison written before `confirm` said so
    (`identical`), from the check's own runs (`results.json`)."""
    kpis = [str(comparison.get("objective") or "")] + [str(level.get("kpi")) for level in comparison.get("levels") or []
                                                         if isinstance(level, dict)]
    kpis = [k for k in dict.fromkeys(kpis) if k]
    for cid, result in (comparison.get("per_candidate") or {}).items():
        if isinstance(result, dict) and "identical" not in result:
            result["identical"] = identical_runs(runs, cid, kpis, list(comparison.get("instances") or []),
                                                 list(comparison.get("seeds") or []))


RANGE_NAME = "90 % range"
"""What the page, the report and the assistant call the range a person is
shown: the posterior's 5 % and 95 % quantiles, whose low end is "at least" /
"at worst" (decision 15). A comparison written before A1 keeps its 95 % range."""


def range90_of(summary: dict[str, Any], direction: str = "minimize") -> list[float] | None:
    """The 90 % range of a summary that carries A1's posterior, in percent:
    `verdict_summary`'s `range90`, or from its `posterior` (location, scale,
    degrees of freedom) when it was written before the key; its low end is the
    summary's `worst`. None for a comparison written before A1 and without two
    cases."""
    if summary.get("range90"):
        return [float(v) for v in summary["range90"]]
    post = summary.get("posterior")
    if not isinstance(post, dict) or int(summary.get("n") or 0) < 2:
        return None
    try:
        low, high = Posterior(int(summary["n"]), float(post["mu"]), float(post["scale"]), int(post["df"])).interval90()
    except (KeyError, TypeError, ValueError):
        return None
    return [pct_from_log(low, direction), pct_from_log(high, direction)]


def rule_words(summary: dict[str, Any] | None = None) -> str:
    """The rule in its own sentence: the one `summary` was decided by, the app's own before there is one."""
    return LEGACY_RULE_WORDS if summary and not is_posterior(summary) else RULE_WORDS


def _pick_rule(result: dict[str, Any], comparison: dict[str, Any]) -> str:
    """The rule of a pick's check (`result` its comparison's candidate): at the level its comparison was declared
    with; of the search's own pick in the order of the goal's levels, saying that the order decides."""
    return (pick_rule_words(float(result["measures"]["level"]))
            + (LEVELS_PICK if (comparison.get("pick") or {}).get("by") == "levels" else ""))


def rule_of(run_dir: Path, job: dict[str, Any], study: Any) -> str | None:
    """The rule that decides the run at `run_dir`, before its final check and after it (the status route's
    `rule`); None when no case is held back and nothing was compared: then nothing decides. A study that trades
    measures has no rule until a pick of it is checked; then it is the standing pick's, the results' `final.rule`."""
    final = job.get("final") or {}
    if getattr(study, "trades", False):
        comparison = None if final.get("skipped") or final.get("stopped") else _check_of(run_dir, final)[0]
        candidate = final.get("candidate") or next(iter((comparison or {}).get("per_candidate") or {}), None)
        result = ((comparison or {}).get("per_candidate") or {}).get(candidate) or {}
        return _pick_rule(result, comparison or {}) if isinstance(result.get("measures"), dict) else None
    comparison = None if final.get("skipped") or final.get("stopped") or job.get("phase") != "done" else _check_of(run_dir, final)[0]
    if comparison is None:
        return rule_words() if study.test else None
    candidate = final.get("candidate") or next(iter(comparison.get("per_candidate") or {}), None)
    return rule_words(((comparison.get("per_candidate") or {}).get(candidate) or {}).get("summary"))


def rule_note(goal: dict[str, Any], what: str, *, several: bool = False) -> str:
    """What the rule's chance of a gain is of, in one sentence: what counts as a gain in the goal's own words (`goal` is
    `jobs._goal`'s, `what` `jobs._what`'s), or, of a run with `several` goals or branches, the rule's own measure."""
    lead = "The chance of a gain is how likely the final check's runs make "
    if several or not goal["kpi"]:
        return lead + "a gain by the rule's measure."
    new, today = {"code change": ("the change has", "today's code"), "data changes": ("the changed data has", "today's"),
                  "settings": ("the new settings have", "today's")}.get(what, ("the new settings and data have", "today's"))
    return f"{lead}it that {new} {_better_word(goal['direction'])} {goal['says']} than {today}."


def rule_note_of(run_dir: Path, job: dict[str, Any], study: Any, goal: dict[str, Any]) -> str:
    """`rule_note` of the run at `run_dir`; of a study that trades measures, what a pick's chance is
    (`PICK_CHANCE_IS`): a pick's rule is the only one it has."""
    from evolvekit.app import jobs

    if getattr(study, "trades", False):
        return PICK_CHANCE_IS
    return rule_note(goal, jobs._what(study), several=len(study.goal) > 1 or jobs.bakeoff_refs_of(run_dir, job) is not None)


def _decision_of(final: dict[str, Any], summary: dict[str, Any]) -> str:
    """The run's decision; a run made before runs decided gets it from the
    comparison by the same rule, or from the interval when the comparison
    gives no chance to apply the rule to."""
    if final.get("decision"):
        return str(final["decision"])
    n, ci, chance = int(summary.get("n") or 0), summary.get("ci95"), _chance_of(summary)
    if n >= 2 and chance is not None and ci:
        return decide({**summary, "chance": chance, "worst": summary.get("worst", ci[0])})
    if n == 0 or summary.get("mean") is None:
        return "none"
    if n == 1 or not ci:
        return "single"
    return "use" if ci[0] > 0 else "worse" if ci[1] < 0 else "keep"


def _pick_advice(keep: str, picked: dict[str, Any] | None, *, why: bool = True) -> str:
    """What to do about a trade-off no point of which has been checked: pick one, when a pick is possible
    (`pick_state`), else keep today's settings, and why not when `why`."""
    picked = picked or {}
    if picked.get("can_pick"):
        return (f"Pick a point of the trade-off to check it on the held-back cases (evolvekit study pick "
                f"{picked.get('study') or '<study>'} <id>), or {keep[:1].lower() + keep[1:]}.")
    reason = str(picked.get("why") or "") if why else ""
    return f"{keep}: {reason}." if reason else f"{keep} for now."


def _left_words(picked: dict[str, Any] | None) -> str:
    """How many picks the study has left, as a sentence after the advice of a keep: "" when not known."""
    left = ((picked or {}).get("picks") or {}).get("left")
    if not isinstance(left, int) or isinstance(left, bool):
        return ""
    if left <= 0:
        return (f" The {_NUMBER_WORDS.get(PICKS_ALLOWED, str(PICKS_ALLOWED))} picks are used; a new study that holds "
                "back other cases can check more.")
    have = f" You have {left} pick{'s' if left != 1 else ''} left"
    why = str((picked or {}).get("why") or "")
    if not (picked or {}).get("can_pick") and why:  # left, but none can be picked now: why not
        return f"{have}, but no point can be picked now: {why}."
    return f"{have}."


def _failed_of(result: dict[str, Any]) -> int | None:
    """The runs a pick failed that the starting point finished, as a run or on one judged measure, when more
    than the other way round (`confirm._analyse`'s own count); else None."""
    rows = [row.get("failed") or {} for row in (result.get("measures") or {}).get("measures") or []
            if row.get("role") != "report"]
    return max((n for n in map(failed_more, [result, *rows]) if n is not None), default=None)


def pick_line(result: dict[str, Any], what: str) -> str:
    """The line of a pick's check, from its comparison's result (`_analyse_measures`): "Use: <sentence>.",
    "Keep: <sentence>.", "Worse: <sentence>." by `decision_of`; `no_difference_line` when every run gave the
    starting point's result; and a pick whose chances would pass as the study's only check, but not at the
    level its comparison was declared with, says so with that level."""
    if result.get("identical"):
        return no_difference_line(what)
    said = str((result.get("measures") or {}).get("verdict") or "")
    decision = decision_of(result)
    held = result.get("holm") or {}
    if decision != "use" and held.get("passed") is False and held.get("own") == "use":
        more = _failed_of(result)
        if more is not None:  # it would not pass as the only check either: its failed runs say why
            return f"Keep: {said}; {failed_words(more)}."
        level = held.get("level") or (result.get("measures") or {}).get("level")
        return f"Keep: as the only check it would pass, but a pick needs {level_pct(float(level))}: {said}."
    word = {"use": "Use", "worse": "Worse"}.get(decision, "Keep")
    return f"{word}: {said}."


def _pick_words(base: dict[str, Any], result: dict[str, Any], comparison: dict[str, Any], what: str, keep: str,
                new: str, picked: dict[str, Any] | None) -> dict[str, Any]:
    """`_final_words` of a pick's check: its decision (`decision_of`), its line (`pick_line`) and the
    numbers of the measure the answer is read on (`numbers_from`); `chance` is the smallest of the judged
    measures' chances, in words at the comparison's own level (`chance_pct`)."""
    measures = result["measures"]
    decision = decision_of(result)
    level, worse_at = float(measures["level"]), float(measures["worse_at"])
    row = read_on_row(measures) or {}
    percent = row.get("unit") == "percent"
    chance = _number(measures.get("chance"))
    pick = comparison.get("pick") or {}
    posterior = percent and not row.get("by_signs")  # read by its signs, no posterior figure is its range
    base.update({
        "decision": decision, "n": int(row.get("n_by_signs") or row.get("n") or 0),
        "mean": _number(row.get("mean_difference")) if percent else None,
        "ci95": list(row["ci95"]) if posterior and row.get("ci95") else None,
        "range90": list(row["range90"]) if posterior and row.get("range90") else None,
        "worst_pct": _number(row.get("worst")) if posterior else None,
        # The range a pick's page draws: at its own level, its low end the sentence's "at least" (statistician 2,
        # J2); none for a measure read by its signs, whose sentence says what its held-back cases did.
        "bound_pct": _number(row.get("bound")) if percent else None,
        "range_pct": list(row["range_at_level"]) if percent and row.get("range_at_level") else None,
        # A measure read by the signs of its held-back cases has no posterior bound and no range (L2).
        "range_name": None if row.get("by_signs") else pick_range_name(level),
        "tied": bool(row.get("tied")), "by_signs": bool(row.get("by_signs")),
        "chance": chance, "chance_words": chance_pct(chance, level=level, worse=worse_at) if chance is not None else "",
        "rule": _pick_rule(result, comparison),
        "numbers_from": {"measure": measures.get("read_on"), "kpi": row.get("kpi"), "role": row.get("role"),
                         "allowed": row.get("allowed"), "unit": row.get("unit")},
        "failed_more": _failed_of(result),
        # The held-back cases left out because one side finished none of their runs, by why (question A).
        "left_out": _left_out_count(measures),
    })
    line, left = pick_line(result, what), _left_words(picked)
    if result.get("identical"):
        return {**base, "mean": None, "ci95": None, "range90": None, "chance": None, "chance_words": "", "worst_pct": None,
                "bound_pct": None, "range_pct": None, "decision": "keep", "state": "same", "line": line,
                "advice": f"{keep} for now: nothing in these runs tells the change from today's.{left}"}
    if decision == "use":
        return {**base, "state": "confirmed", "line": line,
                "advice": f"Use the settings of pick {pick.get('ordinal') or pick.get('n')}: they are probably better on cases the search never "
                          "saw, on the terms you set."}
    if decision == "worse":
        return {**base, "state": "worse", "line": line, "advice": f"{keep}: {new} did worse on cases the search never saw.{left}"}
    return {**base, "state": "unclear", "line": line, "advice": f"{keep} for now: the gain is not proven.{left}"}


def _final_words(job: dict[str, Any], comparison: dict[str, Any] | None, goal: dict[str, Any], what: str,
                 baseline: str = "", *, against: str = "", picked: dict[str, Any] | None = None) -> dict[str, Any]:
    """The final check in a sentence, what to do about it in another, and the
    rule that decided in a third: the app says "use it" only by `decide`.
    `against` names what the comparison's baseline is when it is not the
    starting point (the harness defaults, `against_defaults_of`). `picked` is
    a trade-off's `pick_state`: whether a point can be picked, and how many
    picks are left, for the advice."""
    final = job.get("final") or {}
    new = f"the new {what}"
    they = "it is" if what.startswith(("combination", "code")) else "they are"
    # Anything but "use" says the action outright, as the page does: keep today's settings, then why.
    keep = {"settings": "Keep today's settings", "data changes": "Keep today's data",
            "code change": "Keep today's code"}.get(what, "Keep today's settings and data")
    unchecked = goal.get("tradeoff") and comparison is None
    if unchecked and final.get("skipped") and final.get("decision") == "keep":
        # The search's own pick found its first point equal to the start within every tolerance (`picks.EQUAL`).
        reason = str(final["skipped"])
        advice = f"{keep}: the point first in the goal's order differs from today's on no level by more than its tolerance."
        if (picked or {}).get("can_pick"):
            advice += " " + _pick_advice(keep, picked)
        return {"state": "same", "line": reason[0].upper() + reason[1:] + ".", "advice": advice}
    if unchecked and final.get("skipped") and not _not_run(final) and str(final["skipped"]) != _UNCHECKED:
        # The search's own pick was refused (three used, too few held-back cases, ...): why is the line.
        reason = str(final["skipped"])
        return {"state": "skipped", "line": reason[0].upper() + reason[1:] + ".",
                "advice": _pick_advice(keep, picked, why=False)}
    if unchecked and not (final.get("skipped") and _not_run(final)) and not (final.get("stopped") and final.get("pick")):
        return {"state": "skipped" if final.get("skipped") else "missing", "line": NOT_CHECKED,
                "advice": _pick_advice(keep, picked)}
    if baseline and what not in ("data changes", "code change"):
        keep += f" ({baseline})"
    if final.get("skipped") and _not_run(final):
        # Stopped before its first round (persona p5, J1): nothing was searched, so nothing is said about
        # what a search would find -- only why it did not run, and that Continue gives it its time.
        reason = str(final["skipped"])
        return {"state": "skipped", "not_run": True, "line": reason[0].upper() + reason[1:] + ".",
                "advice": f"{keep} for now: nothing was searched yet. Continue the run to give the search its time."}
    if final.get("skipped"):
        reason = str(final["skipped"])
        advice = (f"{keep}: the search found nothing better." if "starting point stayed the best" in reason else
                  f"{keep}: nothing was held back to check {new} on; a study that holds back a few cases can tell.")
        return {"state": "skipped", "line": reason[0].upper() + reason[1:] + ".", "advice": advice}
    if final.get("stopped"):
        return {"state": "stopped", "line": "The final check was stopped before it finished.",
                "advice": f"{keep}: the final check was stopped before it could tell; run it again for an answer "
                          "(the runs it already did are kept)."}
    if comparison is None:
        return {"state": "missing", "line": "There is no final check for this run.",
                "advice": f"{keep}: there is no final check yet to tell."}
    candidate = final.get("candidate") or next(iter(comparison.get("per_candidate") or {}), None)
    result = (comparison.get("per_candidate") or {}).get(candidate) or {}
    summary = result.get("summary") or {}
    n, mean, ci = summary.get("n") or 0, summary.get("mean"), summary.get("ci95")
    seeds = len(comparison.get("seeds") or [])
    chance = _chance_of(summary)
    worst = summary.get("worst") if summary.get("worst") is not None else (ci[0] if ci else None)
    decision = _decision_of(final, summary)
    better = _better_word(goal["direction"])
    worse = "higher" if better == "lower" else "lower"
    cases = f"{n} held-back case{'s' if n != 1 else ''}"
    posterior = is_posterior(summary)
    # The range a person is shown (decision 15): A1's 90 % range, whose low end is `worst`; a comparison
    # written before A1 has only its 95 % interval, and keeps it.
    shown = range90_of(summary, str(comparison.get("direction") or "minimize")) if posterior else None
    # Every held-back case moved the same (`tied`): the signs of its cases read it, and a range of zero width is no range.
    tied = bool(summary.get("tied")) and "levels" not in result and "measures" not in result
    if tied:
        shown = None
    base = {"n": n, "seeds": seeds, "mean": mean, "ci95": ci, "range90": shown, "decision": decision, "chance": chance,
            "tied": tied,
            "chance_words": _chance_words(chance, posterior), "worst_pct": worst,
            "rule": rule_words(summary),
            "posterior": posterior,
            # The runs it failed that the starting point finished, when more than the other way round
            # (decision 14a, A1's rule only): the page's caption says its chance does not decide (R6).
            "failed_more": failed_more(result) if posterior else None}
    use_advice = f"Use {new}: {they} probably better on cases the search never saw."
    if "measures" in result:  # a pick's check: judged on several measures, before anything of one measure or of levels
        return _pick_words(base, result, comparison, what, keep, new, picked)
    if result.get("identical"):
        # Every paired run gave exactly today's result: no range or chance can say anything about a
        # change that was never exercised, so the line gives none.
        return {**base, "mean": None, "ci95": None, "range90": None, "chance": None, "chance_words": "", "worst_pct": None,
                "decision": "keep", "state": "same", "line": no_difference_line(what),
                "advice": f"{keep} for now: nothing in these runs tells the change from today's."}
    if "levels" in result:
        levels = result["levels"]
        decision = final.get("decision") or decision_of(result)
        base["decision"] = decision
        row = read_on_row(levels)
        if row is not None:
            # The numbers are those of the level the descent stopped on -- the one the decision is
            # read on -- never the first level's when another decided; `numbers_from` says which.
            percent = row.get("unit") == "percent"
            row_chance = row.get("chance")
            base.update({
                "n": int(row.get("n") or 0), "tied": bool(row.get("tied")),
                "mean": _number(row.get("mean_difference")) if percent else None,
                "ci95": list(row["ci95"]) if percent and row.get("ci95") else None,
                "range90": list(row["range90"]) if percent and row.get("range90") else None,
                "worst_pct": _number(row.get("worst")) if percent else None,
                "chance": row_chance, "chance_words": _chance_words(row_chance, True),
                "numbers_from": {"level": row.get("level"), "kpi": row.get("kpi"), "unit": row.get("unit"),
                                 "deciding": levels.get("deciding") == row.get("level")},
            })
        held = result.get("holm") or {}
        if held.get("passed") is False and held.get("own") == "use":
            return {**base, "state": "unclear", "levels": levels.get("levels"),
                    "line": f"Not proven on {cases} with {held['k']} {held['what']} compared: {levels.get('verdict')}.",
                    "advice": f"{keep} for now: the gain is not proven among {held['k']} {held['what']} compared."}
        if decision == "use":
            return {**base, "state": "confirmed", "levels": levels.get("levels"),
                    "line": f"Probably better on {cases}: {levels.get('verdict')}.", "advice": use_advice}
        if decision == "worse":
            return {**base, "state": "worse", "levels": levels.get("levels"),
                    "line": f"Worse on {cases}: {levels.get('verdict')}.",
                    "advice": f"{keep}: {new} did worse on cases the search never saw."}
        return {**base, "state": "unclear", "levels": levels.get("levels"),
                "line": f"Not proven on {cases}: {levels.get('verdict')}.",
                "advice": f"{keep} for now: the gain is not proven."}
    if mean is None:
        return {**base, "state": "unclear", "line": "The final check has no comparable results.",
                "advice": f"{keep} for now: the gain is not proven."}
    word = better if mean >= 0 else worse
    if ci is None or decision == "single":
        # The decision first, as every other line leads with its word; the runs were all on that one case.
        on_it = f" (the {seeds} runs were all on it)" if seeds > 1 else ""
        return {**base, "state": "single",
                "line": f"Not proven, one held-back case: {_pct(mean)} {word} {goal['says']}.",
                "advice": f"{keep}: one held-back case is too few cases to tell{on_it}; "
                          "a study that holds back three or more can."}
    if tied:
        return _tied_words(base, decision, mean, chance, posterior, goal, better, worse, cases, keep, new, use_advice, result)
    low, high = ci
    if shown:
        # A1's words read the 90 % range, whose low end is "at least" / "at worst" to the digit (decision 15).
        low, high = shown
    words = _chance_words(chance, posterior)
    sure = words == "almost certain"
    of_gain = "" if not words else "a gain almost certain" if sure else f"a chance of {words} of a gain"
    if decision == "use":
        start = against or "your starting point" + (f" ({baseline})" if baseline and what != "data changes" else "")
        edge = (f"at least {_pct(worst)} better than {start}" if worst is not None and worst >= 0.05
                else f"at worst about the same as {start}" if worst is not None and worst > -0.05
                else f"at worst {_pct(worst)} worse than {start}")
        if not shown:  # a comparison written before A1: its words as they were
            how_sure = "" if not words else ", almost certain" if sure else f", a chance of {words}"
            return {**base, "state": "confirmed",
                    "line": f"Probably better: {_pct(mean)} {better} {goal['says']} on {cases}{how_sure}; {edge}.",
                    "advice": use_advice}
        # The chance in figures even when almost certain; "at least" is the average over the held-back
        # cases, so one case below it is no broken promise; the range's low end is the same number.
        how_sure = "" if not words else (", a chance of over 99 % (almost certain)" if sure
                                         else f", a chance of {words}")
        return {**base, "state": "confirmed",
                "line": f"Probably better: {_pct(mean)} {better} {goal['says']}{how_sure}; "
                        f"{edge} on average over {cases}; its {RANGE_NAME} is {_span(low, high)}.",
                "advice": use_advice}
    named = f"its {RANGE_NAME} is " if shown else ""
    # The keep line gives the middle figure the use line gives, in the same words (A1's lines only).
    middle = f"{_pct(mean)} {word} {goal['says']}" if shown else ""
    lead = ", ".join(x for x in (middle, of_gain) if x)
    if decision == "worse":
        return {**base, "state": "worse",
                "line": f"Worse on {cases}: {_pct(mean)} {worse} {goal['says']}{', ' + of_gain if of_gain else ''} "
                        f"({named}{_span(low, high)}).",
                "advice": f"{keep}: {new} did worse on cases the search never saw."}
    held = result.get("holm") or {}
    if held.get("passed") is False and held.get("own") == "use":
        # Its own chance passes the rule, but chosen among its rivals it does not (Holm): the line says why.
        parts = ([lead] if lead else []) + [f"{named or 'its 95 % range is '}{_span(low, high)}"]
        return {**base, "state": "unclear",
                "line": f"Not proven on {cases} with {held['k']} {held['what']} compared: {'; '.join(parts)}.",
                "advice": f"{keep} for now: the gain is not proven among {held['k']} {held['what']} compared."}
    if posterior:
        # "At worst" is the 5 % quantile the rule reads, and the 90 % range's low end: the same number.
        edge = (f"at worst {_pct(worst)} worse" if worst < -0.05 else "at worst about the same"
                if worst <= 0.05 else f"at least {_pct(worst)} better")
        parts = ([lead] if lead else []) + [f"{edge}; {named or 'its 95 % range is '}{_span(low, high)}"]
    else:  # a comparison written before A1, whose worst case was the range's low end: its words as they were
        parts = ([of_gain] if of_gain else []) + [f"at worst {_pct(worst)} worse ({_span(low, high)})"]
    more = failed_more(result)
    if more is not None:  # never "use" when it failed more runs than the starting point (decision 14a): say so first
        parts = [failed_words(more), *parts]
    return {**base, "state": "unclear", "line": f"Not proven on {cases}: {'; '.join(parts)}.",
            "advice": f"{keep} for now: the gain is not proven."}


# ---------------------------------------------------------------------------
# the pieces the page and the document share
# ---------------------------------------------------------------------------


def _check_of(run_dir: Path, final: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """The final check's comparison and its runs (`confirm/final/`), as the job names them."""
    from evolvekit.app import jobs

    if not final.get("comparison"):
        return None, []
    path = run_dir / final["comparison"]
    comparison, runs = jobs._read(path), jobs._read_list(path.parent / "results.json")
    if isinstance(comparison, dict):
        _identical(comparison, runs)
    return comparison, runs


def _run_facts(run_dir: Path, job: dict[str, Any]) -> dict[str, Any]:
    """How the run ran: when it started (a datetime), when it finished, the
    seconds in between (of a trade-off its search and its checks' active
    seconds, `traded_elapsed`), and how many combinations it tried."""
    from evolvekit.app import jobs

    started, finished = jobs._started(job, run_dir), job.get("finished_at")
    used_s = None
    if started and finished:
        try:
            used_s = (datetime.fromisoformat(finished) - started).total_seconds()
        except (TypeError, ValueError):
            used_s = None
    if job.get("search_finished_at"):  # a trade-off: its search and its checks, not the days between them
        used_s = traded_elapsed(run_dir, job, started)
    return {"started": started, "finished_at": finished, "used_s": used_s,
            "tried": tried_of(jobs._rows(run_dir))}


def tried_of(rows: list[dict[str, Any]]) -> int:
    """How many combinations a search measured, the starting point among them, from its rows (`jobs._rows`):
    the count of `how_it_ran` and of the status route's `ran`."""
    return sum(1 for r in rows if not r.get("rejected"))


def _by_case(run_dir: Path, goal: dict[str, Any], seed_id: str, best_id: str, candidate: str,
             check_runs: list[dict[str, Any]], *, learned: bool = True) -> dict[str, list[dict[str, Any]]]:
    """The goal case by case: on the cases the search learned from (the
    starting point against the best, from the search's own runs) and on the
    held-back cases (the final check's)."""
    from evolvekit.app import jobs

    by_case: dict[str, list[dict[str, Any]]] = {"learned": [], "held": []}
    if learned and goal["kpi"] and seed_id and best_id and seed_id != best_id:
        by_case["learned"] = jobs._by_case(jobs._search_evals(run_dir, {seed_id, best_id}), seed_id, best_id,
                                           goal["kpi"], goal["direction"])
    if goal["kpi"] and candidate:
        by_case["held"] = jobs._by_case(check_runs, BASELINE, candidate, goal["kpi"], goal["direction"])
    return by_case


def _changed(root: Path, study: Any, harness: Any, seed: dict[str, Any] | None,
             best: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Every setting and data change the study tuned: the starting value, the
    best's, both as people write them, and whether it changed. A code study's
    one row is the change to its source: from the base, to the best's diff in lines."""
    from evolvekit.app import jobs

    if getattr(study, "code", None) is not None:
        return [_code_row(study, harness, seed, best)]
    changed = []
    starting = (seed or {}).get("params") or {}
    found = (best or {}).get("params") or {}
    for name in study.tunables():
        old, new = starting.get(name), found.get(name, starting.get(name))
        if name in harness.settings:
            setting = harness.settings[name]
            label, help_text = setting.label, setting.help
        else:
            change = study.data[name]
            lever = harness.levers.get(change.lever)
            column = (lever.columns.get(change.column) if lever and change.column else None) or change.column or "in code"
            label = change.says or f"{lever.label if lever else change.lever}: {column} where {change.where or 'all rows'}"
            help_text = lever.help if lever else ""
            today = jobs._today(root, harness, change)
            if today and jobs._finite(new):
                # The values it makes, not the factor: "3 → 2.82 (×0.939)".
                changed.append({"name": name, "label": label, "old": old, "new": new, "changed": old != new,
                                "help": f"{help_text} Today's value on the smallest case, and what the change makes of it.".strip(),
                                "old_text": jobs._span_text(today),
                                "new_text": data_text(today, change.mode, new)})
                continue
        changed.append({"name": name, "label": label, "help": help_text, "old": old, "new": new,
                        "old_text": jobs._describe_value(old), "new_text": jobs._describe_value(new),
                        "changed": old != new})
    return changed


def data_text(today: list[float], mode: str, value: Any) -> str:
    """The value of a data change in words: the values it makes of `today`'s (`jobs._today`), "2.82 (×0.939)"; the
    value itself where those are not known."""
    from evolvekit.app import jobs

    if not today or not jobs._finite(value):
        return jobs._describe_value(value)
    factor = {"scale": "×", "add": "+"}.get(mode, "=")
    return f"{jobs._span_text(jobs._changed_values(today, mode, value))} ({factor}{float(value):,.3g})"


def _code_row(study: Any, harness: Any, seed: dict[str, Any] | None, best: dict[str, Any] | None) -> dict[str, Any]:
    """`{"name": "code", "label", "from": "<ref> (<base[:7]>)", "to": "+N −M lines in <file or N files>"}`,
    in the keys `_changed`'s rows have."""
    from evolvekit import tree  # only a code study's verdict reads a diff

    base = str((seed or {}).get("commit") or "")
    old = study.code.from_ref + (f" ({base[:7]})" if base else "")
    block = str((best or {}).get("block") or "")
    stat = tree.diff_stat(block)
    files = stat["files"]
    where = files[0] if len(files) == 1 else f"{len(files)} files"
    new = f"+{stat['added']} −{stat['removed']} lines in {where}" if files else "no change"
    label = harness.code.label if getattr(harness, "code", None) is not None else "The source"
    return {"name": "code", "label": label, "help": "", "old": base or None, "new": (best or {}).get("commit"),
            "old_text": old, "new_text": new, "changed": bool(block.strip())}


# ---------------------------------------------------------------------------
# the document
# ---------------------------------------------------------------------------


def _decision_word(words: dict[str, Any], final: dict[str, Any]) -> str:
    """`_final_words`'s state as one of `DECISIONS`; of a run that trades measures the job's own decision
    when it has one: its standing pick's, or "keep" of a first point equal to the start (`picks.EQUAL`)."""
    state = words.get("state")
    if final.get("decision") and (final.get("pick") is not None or final.get("skipped")) and state not in (
            "missing", "stopped"):
        return str(final["decision"])
    if state == "confirmed":
        return str(words.get("decision") or "use")
    if state == "skipped":
        return "none" if _STAYED_BEST in str(final.get("skipped") or "") else "skipped"
    return {"unclear": "keep", "same": "keep", "missing": "pending", "stopped": "stopped", "single": "single",
            "worse": "worse"}.get(str(state), "pending")


def _clean(value: Any) -> Any:
    """`value` with no NaN or infinity in it (None in their place), ready for strict JSON."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _measure_of(study: Any, harness: Any, kpi: str, direction: str) -> dict[str, Any]:
    from evolvekit.harness.study import resolve_kpi

    try:
        resolved = resolve_kpi(study, harness, kpi) if kpi else {}
    except KeyError:
        resolved = {}
    return {"kpi": kpi, "label": resolved.get("says") or kpi or "the goal", "unit": resolved.get("unit") or "",
            "direction": direction}


def _level_direction(row: dict[str, Any]) -> str:
    return "higher" if row.get("direction") in ("maximize", "higher") else "lower"


def _levels(study: Any, harness: Any, levels: dict[str, Any]) -> list[dict[str, Any]]:
    """One entry per goal level, in order of importance, `deciding` on the one that decided and
    `read_on` on the one the descent stopped on (the deciding one, else where it could go no
    further): the page's figures are that level's."""
    deciding = levels.get("deciding")
    entries = []
    for index, row in enumerate(levels.get("levels") or [], start=1):
        percent = row.get("unit") == "percent"
        ci = row.get("ci95") if percent and not row.get("tied") else None
        shown = row.get("range90") if percent else None
        entries.append({
            **_measure_of(study, harness, str(row.get("kpi") or ""), _level_direction(row)),
            "mean_pct": _number(row.get("mean_difference")) if percent else None,
            "ci95_pct": list(ci) if ci else None, "range90_pct": list(shown) if shown else None,
            "worst_pct": _number(row.get("worst")) if percent else None,
            "chance": row.get("chance"), "chance_words": _chance_words(row.get("chance"), True),
            "tied": bool(row.get("tied")), "state": row.get("state"), "compared_in": row.get("unit"), "difference": _number(row.get("mean_difference")),
            "deciding": deciding == row.get("level", index),
            "read_on": levels.get("read_on", deciding) == row.get("level", index),
        })
    return entries


def _pick_measures(study: Any, harness: Any, measures: dict[str, Any]) -> list[dict[str, Any]]:
    """One entry per measure of a pick's check (`_analyse_measures`), the judged ones first in the goal's
    order: its role and allowance, its numbers in percent when it is compared in percent (`compared_in`),
    its mean `difference` in the unit it is compared in, the chance the answer reads (`chance`: that it
    gains, or loses no more than allowed; None for a measure only reported) and the chance of a gain
    (`gain_chance`), and `read_on` on the one whose chance is the smallest."""
    level, worse_at = float(measures.get("level") or 0.0), float(measures.get("worse_at") or 0.0)
    entries = []
    for index, row in enumerate(measures.get("measures") or [], start=1):
        percent = row.get("unit") == "percent"
        signs = bool(row.get("by_signs"))  # read by the signs of its held-back cases: no posterior range (L2, N1)
        chance = _number(row.get("chance"))
        entries.append({
            **_measure_of(study, harness, str(row.get("kpi") or ""), _level_direction(row)),
            "role": row.get("role"), "allowed": row.get("allowed"),
            "allowed_pct": _number(row.get("allowed_in_unit")) if percent and row.get("role") == "may_lose" else None,
            "mean_pct": _number(row.get("mean_difference")) if percent else None,
            "ci95_pct": list(row["ci95"]) if percent and row.get("ci95") else None,
            "range90_pct": list(row["range90"]) if percent and row.get("range90") and not signs else None,
            "worst_pct": _number(row.get("worst")) if percent and not signs else None,
            "bound_pct": _number(row.get("bound")) if percent else None, "tied": bool(row.get("tied")),
            "by_signs": signs,
            "range_pct": list(row["range_at_level"]) if percent and row.get("range_at_level") else None,
            "range_name": None if signs or not percent else pick_range_name(level),
            "chance": chance,
            "chance_words": chance_pct(chance, level=level, worse=worse_at) if chance is not None else "",
            "gain_chance": _number(row.get("gain_chance")), "judged": row.get("role") != "report",
            "read_on": measures.get("read_on") == index,
            "compared_in": row.get("unit"), "difference": _number(row.get("mean_difference")),
        })
    return entries


def _left_out_count(measures: dict[str, Any]) -> int:
    """How many held-back cases a pick's check left out because one side finished none of their runs (`confirm`'s
    `left_out`, question A); 0 of a check written before it, which counted every case."""
    return sum(int(n or 0) for n in (measures.get("left_out") or {}).values())


def read_on_goal(goal: dict[str, Any], comparison: dict[str, Any] | None, candidate: str) -> dict[str, Any]:
    """`goal` (`jobs._goal`), of a pick's check with the measure its answer is read on as its `kpi` and
    `direction`: the held-back rows are that measure's."""
    result = ((comparison or {}).get("per_candidate") or {}).get(candidate) or {}
    row = read_on_row(result["measures"]) if isinstance(result.get("measures"), dict) else None
    if not row or not row.get("kpi"):
        return goal
    return {**goal, "kpi": str(row["kpi"]), "direction": _level_direction(row)}


_DIGESTS: dict[tuple[str, int, int], str | None] = {}
"""The digests of held-back cases by path and stamp: the status of a trade-off is asked every few seconds."""


def _held_cases(root: Path, study: Any) -> list[dict[str, Any]]:
    """The study's held-back cases as an entry of `picks.json` holds them, `{"name", "digest"}`
    (`picks._cases`), each file read only when it changed."""
    from evolvekit.harness import memory

    cases = []
    for name in study.test:
        path = Path(root) / name
        try:
            stat = path.stat()
        except OSError:
            cases.append({"name": name, "digest": None})
            continue
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        if key not in _DIGESTS:
            if len(_DIGESTS) > 1024:
                _DIGESTS.clear()
            digest = memory.case_digest(path)
            if digest is None:  # a read that failed once (a file held by another program) is asked again
                cases.append({"name": name, "digest": None})
                continue
            _DIGESTS[key] = digest
        cases.append({"name": name, "digest": _DIGESTS[key]})
    return cases


_LINES: dict[tuple[Any, ...], str | None] = {}
"""The lines of finished picks by their comparison's path, stamp and pick: a comparison is read once."""


def _line_of(root: Path, entry: dict[str, Any], what: str) -> str | None:
    """The line of a finished pick's check (`pick_line`), None when its comparison cannot be read."""
    from evolvekit.app import jobs

    if not isinstance(entry.get("comparison"), str):
        return None
    path = root / entry["comparison"]
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_mtime_ns, stat.st_size, entry["id"], what)
    if key not in _LINES:
        comparison = jobs._read(path) or {}
        result = (comparison.get("per_candidate") or {}).get(entry["id"])
        if len(_LINES) > 256:
            _LINES.clear()
        _LINES[key] = (pick_line(result, what) if isinstance(result, dict) and isinstance(result.get("measures"), dict)
                       else None)
    return _LINES[key]


def roles_of(comparison: dict[str, Any] | None) -> dict[str, Any] | None:
    """The roles of the pick a comparison checks, as `picks.json` holds them (`{kpi: {"role", "value",
    "relative"}}`), from the comparison itself (`measures`): what it was judged by, whatever the ledger says."""
    measures = (comparison or {}).get("measures")
    if not isinstance(measures, list) or not measures:
        return None
    return {str(m["kpi"]): {"role": m.get("role"), "value": (m.get("allowed") or {}).get("value"),
                            "relative": (m.get("allowed") or {}).get("relative", True)}
            for m in measures if isinstance(m, dict) and m.get("kpi")}


def _used(root: Path, entry: dict[str, Any], what: str) -> dict[str, Any]:
    """A pick of the study as the documents list it: its `line` is its check's (`pick_line`), None while
    it is not finished or its comparison cannot be read; `at` is when it finished, else when it started."""
    line = _line_of(Path(root), entry, what) if entry.get("state") == "done" else None
    return {"n": entry["n"], "ordinal": entry.get("ordinal") or entry["n"], "run": entry["run"], "id": entry["id"], "by": entry.get("by"),
            "decision": entry.get("decision"), "line": line, "roles": entry["roles"], "comparison": entry.get("comparison"),
            "seeds": entry.get("seeds"), "reads": entry.get("reads"),
            "at": entry.get("finished_at") or entry.get("started_at")}


def is_pick(document: dict[str, Any] | None) -> bool:
    """Whether a verdict document (or the page's `final`) is a pick's check: by the pick's own marks, its
    `numbers_from` naming the role of the measure the answer is read on, or the pick it checks (`pick`),
    as `EK.isPick` reads them on the page. Never by `measures`, which every finished document lists."""
    document = document or {}
    return "role" in (document.get("numbers_from") or {}) or document.get("pick") is not None


def pick_state(root: Path, run_dir: Path, study: Any, job: dict[str, Any], what: str = "settings") -> dict[str, Any]:
    """The study's picks as a run of it sees them: `picks` (`{"allowed", "used", "left"}` of the picks that
    spent one of its held-back cases, `picks.counting`; None when `picks.json` cannot be read), `standing`
    (the run's standing pick, `picks.answer`), `unfinished` (the run's pick whose check is not finished),
    `can_pick` and, when no point of the run can be picked, `why` in a sentence -- the one `plan_pick`
    would refuse it with wherever that is the same. `study` is the run's own; of a study that trades no
    measures nothing is read."""
    from evolvekit.app import jobs
    from evolvekit.harness import picks
    from evolvekit.harness.execute import tradeoff_of

    root, run = Path(root), run_dir.name
    out: dict[str, Any] = {"study": root.name, "picks": None, "standing": None, "unfinished": None, "can_pick": False,
                           "why": None}
    if not getattr(study, "trades", False):
        return out
    cases = _held_cases(root, study)
    try:
        every = picks.entries(root)  # read once: every reader below is handed what was read
    except picks.LedgerUnreadable as exc:
        out["why"] = str(exc)
        return out
    found = picks.counting(root, cases, read=every)
    out["unfinished"] = picks.unfinished(root, run=run, read=every)
    out["standing"] = picks.answer(root, run, read=every)
    out["picks"] = {"allowed": PICKS_ALLOWED, "used": [_used(root, entry, what) for entry in found],
                    "left": max(0, PICKS_ALLOWED - len(found))}
    try:
        if job.get("phase") not in ("done", "stopped", "failed") or jobs.going(run_dir, job):
            raise picks.PickRefused(f"run {run} has not ended yet")
        picks.searched(run, job)
        if tradeoff_of(run_dir, job) is None:
            raise picks.PickRefused(f"run {run} has no trade-off to pick a point from")
        different = len({case["digest"] or case["name"] for case in cases})
        if different < picks.MIN_CASES:
            raise picks.PickRefused(
                f"a point is checked on at least {_NUMBER_WORDS.get(picks.MIN_CASES)} held-back cases, and this study "
                f"holds back {_NUMBER_WORDS.get(different, str(different)) if different else 'none'}")
        for case in cases:
            if case["digest"] is None:
                raise picks.PickRefused(f"held-back case {case['name']} cannot be read, so no point can be checked")
        picks._one_of_each(cases)  # noqa: SLF001 - its own sentence
        picks._room(root, run, found)  # noqa: SLF001 - its own sentence
    except picks.PickRefused as exc:
        out["why"] = " ".join(str(exc).split())
    out["can_pick"] = out["why"] is None
    return out


def _search_seconds(run_dir: Path, started: datetime, ended: datetime) -> float:
    """The seconds a trade-off's search ran: from its start to `search_finished_at` when it ran in one
    session; of a search that was resumed or continued (after picks, say), its sessions' own active seconds
    (`active_seconds` of the run's events, as a resumed search's status counts them), so that neither the
    days between nor the picks' checks in between are counted. A pick's check writes no event there."""
    from evolvekit.events import read_events
    from evolvekit.stopping import active_seconds

    events = read_events(run_dir)
    if len({str(e.get("session")) for e in events if e.get("ts")}) > 1:
        return active_seconds(events)
    return (ended - started).total_seconds()


def traded_elapsed(run_dir: Path, job: dict[str, Any], started: datetime | None, *,
                   now: datetime | None = None) -> float | None:
    """The seconds a run that trades measures has taken (decision 16): its search (`_search_seconds`: from
    `started` to `search_finished_at`, or its sessions' own seconds when it was resumed or continued), and
    the active seconds of the checks of its picks (`active_s`, each once), with the session of a check that
    goes counted to `now`. None for any other run, or without the times."""
    from evolvekit.app import jobs
    from evolvekit.harness import picks

    ended = jobs._moment(job.get("search_finished_at"))
    if started is None or ended is None:
        return None
    try:
        mine = [entry for entry in picks.entries(run_dir.parent.parent) if entry["run"] == run_dir.name]
    except picks.LedgerUnreadable:
        mine = []
    try:
        used = _search_seconds(run_dir, started, ended) + sum(float(_number(e.get("active_s")) or 0.0) for e in mine)
        check = job.get("check") or {}
        live = next((e for e in mine if e["n"] == check.get("pick") and e["state"] == "checking"), None)
        moments = [m for m in (jobs._moment((live or {}).get("started_at")), jobs._moment(job.get("resumed_at"))) if m]
        if job.get("phase") == "check" and live is not None and moments:
            since = max(moments)  # this session's start: the active seconds of the earlier ones are recorded
            used += max(0.0, ((now or datetime.now(since.tzinfo)) - since).total_seconds())
    except (TypeError, ValueError):  # a time without its zone beside one with it: no figure
        return None
    return used


def _outcome(row: dict[str, Any]) -> str:
    """A held-back case's row of `_by_case` in one word."""
    if not row.get("runs"):
        return "failed"
    change = row.get("change_pct")
    if change is None or abs(change) < SAME_PCT:
        return "same"
    return "better" if change > 0 else "worse"


def _files(root: Path, run_dir: Path) -> list[str]:
    """The exports in `runs/<id>/downloads/`, relative to the study folder."""
    folder = run_dir / DOWNLOADS
    if not folder.is_dir():
        return []
    return sorted(p.relative_to(root).as_posix() for p in folder.iterdir() if p.is_file() and p.name != VALUES)


def _document(root: Path, run_dir: Path, study: Any, harness: Any, job: dict[str, Any], words: dict[str, Any],
              comparison: dict[str, Any] | None, held: list[dict[str, Any]], changed: list[dict[str, Any]],
              facts: dict[str, Any], learned_pct: float | None, *, baseline: str = "",
              check_runs: list[dict[str, Any]] | None = None, picked: dict[str, Any] | None = None) -> dict[str, Any]:
    """The verdict document of a run from what the page computes too:
    `words` (`_final_words`), the held-back rows of `_by_case`, `_changed`
    and `_run_facts`. A bake-off's document also lists its `candidates`
    (`baseline` is the starting point in words, for their sentences; each
    branch's held-back rows come from `check_runs`, the final check's runs).
    A run that trades measures has the study's `picks` (`pick_state`), its
    standing `pick`, and of that pick's check its `measures` and `rule`."""
    from evolvekit.app import jobs

    from evolvekit.harness.execute import tradeoff_of

    final = job.get("final") or {}
    goal = jobs._goal(study, harness)
    decision = _decision_word(words, final)
    document: dict[str, Any] = {"schema": SCHEMA, "study": root.name, "run": run_dir.name, "phase": job.get("phase"),
                                "decision": decision}
    if decision in ("skipped", "none"):
        document["reason"] = str(final.get("skipped") or "")
    if words.get("not_run"):
        document["not_run"] = True  # the search stopped before its first round: Continue gives it its time
    document["line"], document["advice"] = words.get("line", ""), words.get("advice", "")
    rows = jobs._rows(run_dir)
    seed_row, best_row = jobs._seed_and_best(run_dir, {}, rows)[0], _best_of(job, rows)
    candidates = (_candidates(job, comparison, goal, jobs._what(study), baseline, str((seed_row or {}).get("commit") or ""),
                              check_runs or [])
                  if job.get("bakeoff") else None)
    named = True
    if candidates:
        decision, named = _bakeoff_headline(document, job, candidates, jobs._what(study), comparison)
    candidate = final.get("candidate") or next(iter((comparison or {}).get("per_candidate") or {}), None)
    result = ((comparison or {}).get("per_candidate") or {}).get(candidate) or {}
    levels = _levels(study, harness, result["levels"]) if isinstance(result.get("levels"), dict) else []
    judged = _pick_measures(study, harness, result["measures"]) if isinstance(result.get("measures"), dict) else []
    deciding = next((level for level in levels if level["deciding"]),
                    next((level for level in levels if level["read_on"]), levels[0] if levels else None))
    if judged:  # a pick: the measure the answer is read on, whose numbers the document gives
        deciding = next((m for m in judged if m["read_on"]), judged[0])
    document["measure"] = ({k: deciding[k] for k in ("kpi", "label", "unit", "direction")} if deciding else
                           _measure_of(study, harness, goal["kpi"], goal["direction"]))
    seeds = len((comparison or {}).get("seeds") or []) or final.get("seeds") or None
    document["held_back"] = {"cases": len(study.test), "runs_per_case": seeds}
    # A change every run of which gave exactly today's result has no figures: no range, no chance.
    same = words.get("state") == "same"
    if decision not in _NO_ANSWER and named and not same:
        if words.get("tied") and not judged:  # one measure or levels: no range; the server says what the signs read
            row = next((level for level in levels if level["read_on"]), None)
            unit = (row or {}).get("compared_in") or "percent"
            document.update(tied=True, signs=tied_words(words.get("mean") if unit == "percent" else (row or {}).get("difference"),
                                                        int(words.get("n") or 0), unit))
        document.update({"mean_pct": words.get("mean"), "ci95_pct": words.get("ci95"), "range90_pct": words.get("range90"),
                         "worst_pct": words.get("worst_pct"), "chance": words.get("chance"),
                         "chance_words": words.get("chance_words", "")})
        if document.get("tied") and not judged:
            document.update(ci95_pct=None, range90_pct=None)  # a range of zero width is no range
        if judged:
            # A pick's range is at its own level, its low end the sentence's "at least"; read by the signs of its
            # held-back cases it has none, and no posterior figure stands in for one (statistician 4, N1).
            document.update({key: words.get(key) for key in ("bound_pct", "range_pct", "range_name")})
            document.update(by_signs=bool(words.get("by_signs")), tied=bool(words.get("tied")),
                            left_out=words.get("left_out") or 0)
            if words.get("by_signs"):
                document.update(range90_pct=None, worst_pct=None, ci95_pct=None)
        if words.get("numbers_from"):
            # With levels the figures are those of the level the descent stopped on: which one, said here.
            document["numbers_from"] = words["numbers_from"]
    if levels and named and not same:
        document["levels"] = levels
    if judged and not same:  # every run gave the start's result: no figures of any measure either
        document["measures"] = judged
    # A bake-off with no branch shown ahead names no branch: no figure of an unnamed one here either.
    # A search that did not run learned nothing: no figure, not even "the same" (persona p5, J1).
    document["learned_from"] = {"cases": len(study.training),
                                "pct": learned_pct if named and not words.get("not_run") else None}
    if not goal.get("tradeoff"):  # whose rule decides nothing: no point of it is checked
        document["rule"] = words.get("rule") or RULE_WORDS
    elif judged:  # the rule of a pick, at the level its comparison was declared with, and what its chance is
        document["rule"] = words.get("rule") or ""
        document["chance_is"] = PICK_CHANCE_IS
    document["by_case"] = _held_rows(result, held)
    live = job.get("phase") in jobs.ACTIVE
    if named and not live:
        document["held_back"].update(_counts(document["by_case"]))
    # Not with goals in order of importance, nor of a pick: the range is the level the answer is read on, but
    # the held-back rows can be another measure's, so "every case improved" would not be the one read.
    why = (why_keep(document["decision"], words, document["by_case"], goal["direction"])
           if named and not candidates and not levels and "levels" not in result and "measures" not in result else "")
    if (job.get("check") or {}).get("limited_by") == "cases":
        # The check found that only more held-back cases could firm the answer (A1.3).
        document["limited_by"] = "cases"
        if not why and decision == "keep":
            why = LIMITED_BY_CASES[0].upper() + LIMITED_BY_CASES[1:] + "."
    if why:
        document["why_keep"] = why
    document["changed"] = [{"name": c["name"], "label": c["label"], "from": c["old_text"], "to": c["new_text"],
                            **{key: c[key] for key in RANGE_KEYS if key in c}} for c in changed if c["changed"]]
    if named and seed_row is not None and best_row is not None and getattr(study, "code", None) is None:
        document["unchanged"] = [c["label"] for c in changed if not c["changed"]]
    if not live:
        # A trade-off has no best the search found, nor one others came close to: no point of it is the
        # search's answer, and a pick is read on several measures, its own `measures` (`_pick_measures`).
        traded = bool(goal.get("tradeoff"))
        more = {"found": None if traded else found_of(run_dir, job, seed_row, best_row, decision),
                "near": None if traded else near_of(root, run_dir, study, job, goal, decision),
                "measures": [] if judged else measures_of(study, harness, goal, document, candidate, check_runs or []),
                "why_not_search": "" if job.get("bakeoff") or traded else why_not_search(document, goal),
                "check": check_of(run_dir, comparison, document["decision"],
                                  folder=(run_dir / final["comparison"]).parent if final.get("comparison") else None)}
        document.update({key: value for key, value in more.items() if value})
    if not named:
        # A bake-off with no branch shown ahead: no unnamed branch speaks for the run. Each branch's
        # figures are in `candidates`, with its ref.
        document["by_case"], document["changed"] = [], []
    document["files"] = _files(root, run_dir)
    if goal.get("tradeoff"):
        name = tradeoff_of(run_dir, job)
        document["tradeoff"] = (run_dir / name).relative_to(root).as_posix() if name else None
        document["picks"] = (picked or {}).get("picks")
        document["pick"] = final.get("pick") if judged else None
    document.update({"started_at": job.get("started_at") or (facts["started"].isoformat() if facts["started"] else None),
                     "finished_at": facts["finished_at"], "elapsed_s": facts["used_s"],
                     "rounds": (job.get("search") or {}).get("generations"), "combinations": facts["tried"]})
    plan = jobs._plan(run_dir, job)
    if not job.get("bakeoff"):
        document["planned"] = {"rounds": plan.get("rounds"), "combinations": plan.get("combinations")}
    ran = how_it_ran(job, plan, facts["tried"], bool(study.budget.ai_enabled), repeated=_repeated(run_dir),
                     what=jobs._what(study))
    if ran:
        document["how_it_ran"] = ran
    settled = converged_of(job, plan)
    if settled is not None:
        document["converged"] = settled
    against = against_defaults_of(run_dir, study, goal, final)
    if against is not None:
        document["against_defaults"] = against
    if time_note(study.limits.time_per_case_s, harness):
        document["time_note"] = time_note(study.limits.time_per_case_s, harness)
    spent = ai_spent(run_dir, study, job)
    if spent is not None:
        document["spent"] = spent
    if candidates is not None:
        document["candidates"] = candidates
    return _clean(document)


def _held_rows(result: dict[str, Any], held: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The document's `by_case` rows from `_by_case`'s held-back rows of one
    candidate, whose comparison result is `result`. A case's change is the
    comparison's own: the paired mean over the final check's runs, the
    statistic the line is made of -- not the change of the means, which can
    differ by a few tenths."""
    paired = {} if "levels" in result or "measures" in result else {
        str(r.get("instance")): r["improvement_pct"] for r in result.get("per_instance") or []
        if isinstance(r, dict) and _number(r.get("improvement_pct")) is not None}
    rows = [{**row, "change_pct": paired.get(row["case"], row["change_pct"])} for row in held]
    return [{"name": row["case"], "start": row["start"], "best": row["best"], "change_pct": row["change_pct"],
             "outcome": _outcome(row)} for row in rows]


def why_keep(decision: str, words: dict[str, Any], rows: list[dict[str, Any]], direction: str) -> str:
    """Persona p4 (H2): a `keep` whose held-back cases ALL moved the goal's way, while its range still
    allows a loss, says why in one plain sentence: "Every held-back case was lower (3.1 % and 8.2 %),
    but with only 2 cases the range is too wide to rule out a loss: hold back more cases for a firmer
    answer." -- up to three cases' figures, else "Every one of the N held-back cases". Never on use,
    worse or same, nor with goals in order of importance (`levels`), and never a gain: it says why there
    is none. Empty otherwise."""
    ci = words.get("range90") or words.get("ci95")  # the range the page shows (decision 15)
    if decision != "keep" or words.get("state") != "unclear" or not ci or not ci[0] < 0 or words.get("levels"):
        return ""
    if len(rows) < 2 or any(row.get("outcome") != "better" for row in rows):
        return ""
    word, n = _better_word(direction), len(rows)
    if n <= 3:
        figures = [_pct(row.get("change_pct")) for row in rows]
        listed = figures[0] if n == 1 else ", ".join(figures[:-1]) + " and " + figures[-1]
        said = f"Every held-back case was {word} ({listed})"
    else:
        said = f"Every one of the {n} held-back cases was {word}"
    return (f"{said}, but with only {n} cases the range is too wide to rule out a loss: "
            "hold back more cases for a firmer answer.")


RANGE_KEYS = ("low", "high", "choices")
WITHHELD = (*NUMBERS, "levels", "numbers_from", "near", "measures", "why_not_search", "check")
"""The keys a kind of case has not while the run holds its answer back (`withhold`)."""
HELD_FIGURES = ("mean", "ci95", "range90", "worst_pct", "chance", "chance_words", "chance_margin", "why_keep", "levels",
                "numbers_from", "failed_more", "read_twice", "next")
"""What its results' `final` drops then (`withhold_results`): its figures and their words, the goal that decided, and
whose runs failed more."""


def _counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    """How many of a document's `by_case` rows came to each outcome; nothing without rows."""
    outcomes = [row["outcome"] for row in rows]
    return {name: outcomes.count(name) for name in OUTCOMES} if rows else {}


def why_not_search(document: dict[str, Any], goal: dict[str, Any]) -> str:
    """On a `keep` whose search showed more than the held-back cases did, one sentence that says which of the two
    figures is the answer, in the document's own (`learned_from.pct` and `mean_pct`): "The search showed 3.8 % on
    the cases it learned from, and it picked the best of many tries there; the held-back cases, which it never saw,
    are the answer: 1.2 %." A loss has the goal's word ("0.4 % higher"). Empty on every other decision, without a
    figure, when the search showed no gain, when the two read the same or the held-back figure is the larger, and
    with goals in order of importance read on another level than the first, whose figure is not the search's."""
    learned, mean = document["learned_from"]["pct"], document.get("mean_pct")
    if document["decision"] != "keep" or mean is None or learned is None or not round(learned, 1) > max(0.0, round(mean, 1)):
        return ""
    if document.get("levels") and (document.get("numbers_from") or {}).get("level") != 1:
        return ""
    worse = "higher" if _better_word(goal["direction"]) == "lower" else "lower"
    said = _pct(mean) + (f" {worse}" if round(mean, 1) < 0 else "")
    return (f"The search showed {_pct(learned)} on the cases it learned from, and it picked the best of many tries there; "
            f"the held-back cases, which it never saw, are the answer: {said}.")


def found_of(run_dir: Path, job: dict[str, Any], seed: dict[str, Any] | None, best: dict[str, Any] | None,
             decision: str) -> dict[str, Any] | None:
    """When the search found its best, `{"round", "of", "rounds_since", "line"}`: the round the best is of, `of` the
    rounds that ran (`job.json`'s, or the finished ones in the events of a run that died before it said so). None
    when the starting point stayed the best, on a bake-off, and for a run whose rows say no round. It says when,
    nothing about the answer."""
    from evolvekit.app import tries
    from evolvekit.app.progress import _try

    number = tries.round_of(best or {})
    if job.get("bakeoff") or decision == "none" or number < 1 or (best or {}).get("id") == (seed or {}).get("id"):
        return None
    ran = (job.get("search") or {}).get("generations")
    ended = _try(lambda: max(tries.reading_of(run_dir).round_end_s, default=0), 0)
    of = max(ran if isinstance(ran, int) else 0, ended, number)
    since = of - number
    line = f"The best was found in round {number} of {of}."
    if since:
        line += f" The last {'round' if since == 1 else f'{since} rounds'} found nothing better."
    return {"round": number, "of": of, "rounds_since": since, "line": line}


def near_of(root: Path, run_dir: Path, study: Any, job: dict[str, Any], goal: dict[str, Any],
            decision: str) -> dict[str, Any] | None:
    """How many other combinations came about as close as the best, on the cases the search learned from:
    `{"count", "within_pct", "floor_pct", "line"}`. `within_pct` is how much one run of a combination varies, the
    goal's `cv` in the status document's `progress.noise`, in percent to one decimal and at least 0.1; counted are
    the full looks that count (`combinations`' state `full`) whose `change_pct` is at most `within_pct` from the
    best's, on either side: the search ranks by each case's change, so the best need not have the largest. `floor_pct`
    is the lower end. None when the starting point is the best, on a bake-off, with goals in order of importance
    (no one figure orders them), and when the noise of the goal was not measured: no source, or no degree of
    freedom behind the 0.0 it then says."""
    from evolvekit.app.progress import _try

    if job.get("bakeoff") or decision == "none" or len(study.goal) != 1:
        return None
    return _try(lambda: _near(root, run_dir, job, goal["kpi"]))


def _near(root: Path, run_dir: Path, job: dict[str, Any], kpi: str) -> dict[str, Any] | None:
    from evolvekit.app import combinations, tries
    from evolvekit.evaluate.noise import run_noise

    stage = tries.reading_of(run_dir).final_stage
    noise, said = run_noise(run_dir, stage)
    cv = _number(said["cv"].get(kpi))
    if said["source"] == "none" or cv is None or not math.isfinite(noise.cv_df(stage, kpi)):
        return None
    rows = combinations.core(root, run_dir, job)["rows"]
    best = next((r for r in rows if r["best"]), None)
    if best is None or best["change_pct"] is None:
        return None
    within = max(0.1, round(100.0 * cv, 1))
    floor = best["change_pct"] - within
    count = sum(1 for r in rows if r is not best and r["state"] == "full" and r["change_pct"] is not None
                and abs(r["change_pct"] - best["change_pct"]) <= within + 1e-9)  # on the edge is inside, whatever its last bit
    others = "No other combination" if not count else f"{count} other combination{'s' if count != 1 else ''}"
    return {"count": count, "within_pct": within, "floor_pct": floor, "line": f"{others} came within {within:.1f} % of it."}


def measures_of(study: Any, harness: Any, goal: dict[str, Any], document: dict[str, Any], candidate: str | None,
                check_runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every measure of the study on the held-back cases, the goal first: `{"name", "label", "unit", "direction",
    "goal", "start", "best", "change_pct", "outcome"}`, `start` and `best` the averages over the final check's runs
    both sides finished, `change_pct` by how many percent it is better by its `direction` (negative when worse), and
    `outcome` `better`, `worse` or `same` (less than `SAME_PCT` apart), which follows it. A goal's `change_pct` is the
    decision's own figure, the document's `mean_pct` -- with goals in order of importance, its level's, None when that
    was compared in the measure's own units -- which the plain averages need not give; another measure's is the change
    of the averages, None when the starting point's is 0, and then the sign says the outcome. Both are None without
    both averages. `direction` is the one the study gives a goal, every one of them, else the measure's own. Empty without
    figures: the document has none (no answer, a change no run told from today's, a bake-off with no branch named),
    or the check's runs are gone."""
    from evolvekit.app import jobs
    from evolvekit.harness.study import resolve_kpi

    figures = any(document.get(key) is not None for key in ("mean_pct", "chance", "numbers_from"))
    start, best = jobs._means(jobs._paired(check_runs, BASELINE, str(candidate))) if figures and candidate else ({}, {})
    if not start:
        return []
    chosen = {level.kpi: level.direction for level in reversed(study.goal)}
    levels = document.get("levels")
    decided = ({row["kpi"]: row["mean_pct"] for row in reversed(levels)} if levels else {goal["kpi"]: document.get("mean_pct")})
    out = []
    for name in study.kpis:
        try:
            resolved = resolve_kpi(study, harness, name)
        except KeyError:
            continue
        direction = chosen.get(name) or resolved.get("direction", "lower")
        old, new = start.get(name), best.get(name)
        change = None
        if old is not None and new is not None:
            change = _number(decided[name] if name in decided else jobs._improvement(old, new, direction))
        out.append({"name": name, "label": resolved.get("says") or name, "unit": resolved.get("unit") or "",
                    "direction": direction, "goal": name == goal["kpi"], "start": old, "best": new,
                    "change_pct": None if change is None else change + 0.0,  # never -0.0
                    "outcome": _measure_outcome(old, new, direction, change)})
    return sorted(out, key=lambda m: not m["goal"])


def _measure_outcome(start: float | None, best: float | None, direction: str, change: float | None) -> str | None:
    """The outcome `change` says; of the two averages without one (a start of 0, a goal in its own units)."""
    if start is None or best is None:
        return None
    if change is None:
        gain = best - start if direction == "higher" else start - best
        change = gain / abs(start) * 100.0 if start else gain * math.inf if gain else 0.0
    return "same" if abs(change) < SAME_PCT else "better" if change > 0 else "worse"


def check_of(run_dir: Path, comparison: dict[str, Any] | None, decision: str,
             folder: Path | None = None) -> dict[str, Any] | None:
    """How much the final check ran, `{"elapsed_s", "runs_per_case", "reads", "line"}`: the seconds of the check
    that gave this answer (`progress.last_check`; None when its events are gone), its runs per held-back case and
    how often its answer was read (`comparison.json`'s `looks`). None without an answer, and for a check written
    before it counted its reads. `folder` is the check's: `confirm/final/`, or a pick's `confirm/pick-<n>/`."""
    from evolvekit.app import progress, tries

    looks, cases = (comparison or {}).get("looks"), len((comparison or {}).get("instances") or [])
    runs = len((comparison or {}).get("seeds") or [])
    if decision in _NO_ANSWER or not isinstance(looks, int) or looks < 1 or not cases or not runs:
        return None
    spans = progress._try(lambda: progress.last_check(tries.reading_of(run_dir),
                                                      tries.reading_of(folder or run_dir / "confirm" / "final")), [])
    return {"elapsed_s": sum(span.seconds for span in spans) if spans else None, "runs_per_case": runs, "reads": looks,
            "line": _check_line(cases, runs, looks)}


def _check_line(cases: int, runs: int, reads: int) -> str:
    """As in *5 held-back cases, 6 runs each, read once.*"""
    often = {1: "once", 2: "twice"}.get(reads, f"{reads} times")
    return (f"{cases} held-back case{'s' if cases != 1 else ''}, {runs} run{'s' if runs != 1 else ''}"
            f"{' each' if cases != 1 else ''}, read {often}.")


def with_ranges(root: Path, run_dir: Path, study: Any, harness: Any, changed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`_changed`'s rows with the range the study declared (`RANGE_KEYS`, as the combinations document's `settings`
    have them); none on a code study's row, and on a setting or data change without one."""
    from evolvekit.app import combinations, tries
    from evolvekit.app.progress import _try

    if getattr(study, "code", None) is not None:
        return changed
    specs = _try(lambda: combinations.declared(root, study, harness, tries.reading_of(run_dir)), {})

    def range_of(name: str) -> dict[str, Any]:
        spec = specs.get(name) or {}
        own = {"low": spec.get("low"), "high": spec.get("high"), "choices": list(spec.get("choices") or [])}
        return own if any(own[key] not in (None, []) for key in RANGE_KEYS) else {}

    return [{**row, **range_of(row["name"])} for row in changed]


def withhold(document: dict[str, Any], first: dict[str, Any], held: list[dict[str, Any]]) -> None:
    """Takes from `document` (a kind of case's) what says anything of an answer that the run still holds back: the keys
    of `WITHHELD`, `held_back`'s counts, and of its held-back rows (`held`) the `outcome` and, then None, `best` and
    `change_pct`. `measure` is the first goal's (`first`), not the one that decided. When the best was found says
    nothing of it."""
    for key in WITHHELD:
        document.pop(key, None)
    for key in OUTCOMES:
        (document.get("held_back") or {}).pop(key, None)
    for row in held:
        row.pop("outcome", None)
        row["best"] = row["change_pct"] = None
    document["measure"] = first


def withhold_results(data: dict[str, Any], own: dict[str, Any], study: Any, harness: Any) -> None:
    """Takes from a kind of case's results (`jobs.results`) what says anything of an answer that the run still holds
    back, whose document is `own`: what `withhold` does, and of each measure (`kpis`) the `outcome`, the `change_pct`
    and, None then, the best's average on the held-back cases. `final` has the document's words and no figure."""
    withhold(data, _measure_of(study, harness, data["goal"]["kpi"], data["goal"]["direction"]), data["by_case"]["held"])
    for row in data["kpis"]:
        row.pop("outcome", None)
        row.pop("change_pct", None)
        row["test"] = {**row["test"], "best": None}
    data["final"] = {**{k: v for k, v in data["final"].items() if k not in HELD_FIGURES}, "decision": "pending",
                     "state": "missing", "confirmed": False, "line": own.get("line") or "", "advice": own.get("advice") or ""}


def _repeated(run_dir: Path) -> int:
    """How many of the search's combinations repeated one already tried (its parent or another), so were not measured:
    those of a finished round, which `combinations.reasons` counts as having the values of another."""
    from evolvekit.app import jobs

    return sum(1 for r in jobs._rows(run_dir)
               if r.get("rejected") and str(r.get("reject_reason") or "").startswith(("duplicate", "no-op")))


AI_BUDGET_STOPS = ("the AI budget was used up", "budget.max_usd reached")
"""How a search's stop reason starts when its AI budget ended it (`budget.AI_USED_UP`, `BudgetGuard.check`)."""


_MEASURED = {"settings": "only today's settings were measured", "code change": "only today's code was measured",
             "data changes": "only the data as it is was measured",
             "combination of settings and data changes": "only today's settings and data were measured"}
"""What a search that did not run measured, by what the study changes (`jobs._what`)."""


def time_note(time_per_case_s: Any, harness: Any) -> str | None:
    """Said where the time per case is chosen (Set up) and in the report's How it ran (persona p5, K2):
    a time per case below the harness's own default is a time limit the application is not used at, so
    "Tuned at 5 s a case; PyVRP's own time is 1 min: settings found here may not hold at a longer time
    limit." None when the harness takes no time limit, or the study's time is the default or above."""
    from evolvekit.app import jobs

    limit = getattr(harness, "time_limit", None)
    default = getattr(limit, "default_s", None)
    seconds = _number(time_per_case_s)
    if not getattr(limit, "accepts", False) or default is None or seconds is None or not 0 < seconds < float(default):
        return None
    def said(value: float) -> str:  # a second or less keeps its fraction ("0.5 s"); the rest as the page counts a time
        return f"{jobs._number(value)} s" if value < 90 else jobs._duration(value)

    return (f"Tuned at {said(seconds)} a case; {harness.title}'s own time is {said(float(default))}: "
            "settings found here may not hold at a longer time limit.")


def how_it_ran(job: dict[str, Any], plan: dict[str, Any], tried: int | None, ai: bool, *, repeated: int = 0,
               what: str = "settings") -> str:
    """Whenever fewer rounds ran than the plan said (persona p4, H7), the
    sentence that says so, with the reason from the stop: "Ran 2 of the 11
    planned rounds (25 combinations, about 132 planned): the time ran out; the
    AI's replies took longer than the plan assumed." -- or "…: the search time
    was used.", "…: stopped.", "…: the search stopped early (<its reason>)."
    When its AI budget ended it: "Ran 2 of the 3 planned rounds (…): the AI
    budget was used up.", or "The AI budget was used up in round 4 (…)." when no
    planned round was left out. Every round ran, but `repeated` combinations
    repeated one already tried: "Ran all 17 planned rounds (176 combinations,
    about 204 planned); 29 of the combinations tried repeated one already tried
    and were not measured again." -- what it knows, not a claim that it is the
    whole shortfall. Empty when the plan happened, for a bake-off (no
    search), and for a run continued with more time (its plan is the
    continuation's)."""
    search = job.get("search") or {}
    done, planned = search.get("generations"), plan.get("rounds")
    if job.get("bakeoff") or job.get("continued_at") or not isinstance(done, int) or not isinstance(planned, int):
        return ""
    reason = str(search.get("stop_reason") or "")
    combinations = []
    if isinstance(tried, int):
        combinations.append(f"{tried} combination{'s' if tried != 1 else ''}")
    if isinstance(plan.get("combinations"), int):
        combinations.append(f"about {plan['combinations']} planned")
    counts = f" ({', '.join(combinations)})" if combinations else ""
    rounds = f"Ran {done} of the {planned} planned round{'s' if planned != 1 else ''}"
    if done == 0 and planned > 0:
        # The search did not run (persona p5, J1): the line says why; this says only what was measured, by
        # what the study changes, or nothing when the starting point itself was cut short (fix round 1, M2)
        # -- never that "the rounds took longer than the plan assumed", which no round did.
        measured = _MEASURED.get(what, _MEASURED["settings"]) if tried else "nothing was measured"
        return f"None of the {planned} planned round{'s' if planned != 1 else ''} ran: {measured}."
    if reason.startswith(AI_BUDGET_STOPS):
        if done < planned:
            return f"{rounds}{counts}: the AI budget was used up."
        return f"The AI budget was used up in round {done}{counts}."
    if done >= planned:
        if repeated > 0 and isinstance(tried, int) and isinstance(plan.get("combinations"), int) \
                and tried < plan["combinations"]:
            return (f"Ran all {planned} planned round{'s' if planned != 1 else ''}{counts}; {repeated} of the "
                    f"combinations tried repeated one already tried and {'were' if repeated != 1 else 'was'} "
                    "not measured again.")
        return ""
    if reason.startswith("converged"):
        # The flat rounds, not the window: a plateau waiting for its big steps runs past the window.
        flat = search.get("flat_rounds")
        flat = flat if isinstance(flat, int) and not isinstance(flat, bool) else search.get("window")
        span = f" for {flat} rounds in a row" if isinstance(flat, int) and not isinstance(flat, bool) else ""
        gained = "added to the trade-off" if "trade-off" in reason else "gained"
        return f"{rounds}{counts}: the search settled (no round {gained} beyond the noise{span}), so it ended early."
    if reason.startswith("time limit reached"):
        return f"{rounds}{counts}: the search time was used."
    if reason.startswith("time limit"):
        why = "the AI's replies took longer than the plan assumed" if ai else "the rounds took longer than the plan assumed"
        return f"{rounds}{counts}: the time ran out; {why}."
    if not reason or reason.startswith("stopped"):
        return f"{rounds}{counts}: stopped."
    return f"{rounds}{counts}: the search stopped early ({reason.rstrip('.')})."


SAVED_LINES = {
    "extended": "The time the search saved went to the final check: more runs per held-back case, read once more.",
    "cases": "The time the search saved (about {m}) was not spent: only more held-back cases could firm up this "
             "answer, not more runs.",
    "answered": "The time the search saved (about {m}) was not spent: the final check's first read already gave "
                "the answer.",
    "at_cap": "The time the search saved (about {m}) was not spent: no more runs could be added to the final check.",
}
"""`converged.line` by `final.saved.why` (`execute._saved`); `{m}` is the time saved (`plan._minutes`)."""


def converged_of(job: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any] | None:
    """The verdict's `converged`, only for a search that ended early because it
    settled (`search.converged`, A4.1): `{"rounds", "planned", "saved_s",
    "spent", "line"}` -- the rounds it ran of the planned, the seconds of
    search it left unspent and whether the final check's one extension spent
    them (`final.saved`), and the sentence that says where that time went
    (`SAVED_LINES`). "Settled" is a fact about the search, never about the
    result. While the final check has said nothing of the time (it was
    stopped, or skipped) `saved_s` is None and the line empty; with nothing
    saved (`saved_s` 0) the line is empty too."""
    from evolvekit.harness.plan import _minutes

    search = job.get("search") or {}
    if search.get("converged") is not True:
        return None
    saved = (job.get("final") or {}).get("saved") or {}
    seconds = saved.get("s") if isinstance(saved.get("s"), (int, float)) else None
    # Nothing saved is nothing to say: never "about 0 min", never time that "went to the final check".
    line = SAVED_LINES.get(saved.get("why"), "") if seconds is not None and seconds > 0 else ""
    return {"rounds": search.get("generations"), "planned": plan.get("rounds"), "saved_s": seconds,
            "spent": saved.get("spent") is True, "line": line.replace("{m}", _minutes(float(seconds or 0)))}


DEFAULTS_WORDS = "the harness defaults"
AGAINST_DEFAULTS_LEAD = "On the same held-back cases, against the harness defaults ({whose}): "
"""The line of `against_defaults` (decision 6): information about the same runs, never a second answer."""


def against_defaults_of(run_dir: Path, study: Any, goal: dict[str, Any], final: dict[str, Any]) -> dict[str, Any] | None:
    """The verdict's `against_defaults`, only for a warm-started study whose final check answered
    and wrote `confirm/final/against_defaults.json` (`execute._against_defaults`): the same
    held-back runs of the side the verdict names (`side`: the new settings on use, else the
    starting point) set against the runs of the latest study that started from the harness
    defaults, in `_final_words`' words on that comparison and by `decision_of` -- `{"measured":
    true, "decision", "chance", "range90_pct", "mean_pct", "line", "side", "note", "from"}` -- or
    `{"measured": false, "why", "line"}` when it could not be measured (also when the defaults
    study chose this study's starting point on the same cases, `execute.defaults_line`: no
    number is shown there, decision 15c). Information about the
    same runs: it never changes the study's `decision`, `line` or `advice`."""
    from evolvekit.app import jobs

    if getattr(study, "warm", None) is None or not final.get("decision"):
        return None
    data = jobs._read(run_dir / "confirm" / "final" / "against_defaults.json")
    if not isinstance(data, dict):
        return None

    def not_measured(why: str) -> dict[str, Any]:
        return {"measured": False, "why": why, "line": f"Against {DEFAULTS_WORDS}: not measured ({why})."}

    if not data.get("measured") or data.get("reuses") is True:
        return not_measured(str(data.get("why") or "its comparison could not be read"))
    try:
        side = str(data["candidates"][0])
        result = data["per_candidate"][side]
        numbers = dict(data["numbers_from"])
        decision = decision_of(result)
    except (LookupError, TypeError, ValueError):
        return not_measured("its comparison could not be read")
    what = jobs._what(study)
    whose = f"the new {what}" if data.get("side") == "candidate" else "the starting point"
    name = str(numbers.get("name") or numbers.get("study") or "a study")
    if result.get("identical"):
        line = f"No difference in any run: every paired run gave exactly {DEFAULTS_WORDS}' result."
        words: dict[str, Any] = {"mean": None, "range90": None, "chance": None}
    else:
        words = _final_words({"final": {"candidate": side, "decision": decision}}, data, goal, what,
                             against=DEFAULTS_WORDS)
        line = str(words.get("line") or "")
    return {"measured": True, "decision": decision, "chance": words.get("chance"), "range90_pct": words.get("range90"),
            "mean_pct": words.get("mean"), "line": AGAINST_DEFAULTS_LEAD.format(whose=whose) + line[:1].lower() + line[1:],
            "side": whose,
            "note": (f"{whose[0].upper() + whose[1:]} set against the runs of {name}, a study that "
                     f"started from {DEFAULTS_WORDS}, on the same held-back cases and runs: information about the "
                     "same runs, read once; it does not change what this study recommends."),
            "from": numbers}


COUNTS_REQUESTS = ("copilot-cli",)
"""The providers whose AI counts requests against a plan, not dollars."""


def ai_spent(run_dir: Path, study: Any, job: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """What the run's AI spent, from its own usage records (`usage.jsonl`):
    `{"usd", "cap_usd", "line"}` with the line "AI: $0.87 of $1.00" (the cap is
    the one the run was compiled with, `compile.ai_cap_usd`); for a provider
    that counts requests, `{"requests", "line"}`, "AI: 14 requests" (a record
    from before records said so counts one). Both also say `requests` (for a
    provider that counts dollars, the number of records), `tokens_in`,
    `tokens_out` and `tokens`, their sum; only the first kind has `usd`. None for a run without AI (a
    study without AI help, a bake-off). A fact, not a claim about any result."""
    from evolvekit.harness.compile import ai_cap_usd
    from evolvekit.ledger import read_jsonl

    if not getattr(study.budget, "ai_enabled", False) or (job or {}).get("bakeoff"):
        return None
    rows = list(read_jsonl(run_dir / "usage.jsonl"))
    tokens = {key: sum(int(_number(r.get(name)) or 0) for r in rows)
              for key, name in (("tokens_in", "input_tokens"), ("tokens_out", "output_tokens"))}
    tokens["tokens"] = tokens["tokens_in"] + tokens["tokens_out"]
    if any(str(r.get("provider")) in COUNTS_REQUESTS for r in rows):
        requests = sum(float(r["requests"]) if _number(r.get("requests")) is not None else 1.0
                       for r in rows if str(r.get("provider")) in COUNTS_REQUESTS)
        return {"requests": requests, "line": f"AI: {requests:g} request{'s' if requests != 1 else ''}", **tokens}
    usd = sum(_number(r.get("usd")) or 0.0 for r in rows)
    cap = ai_cap_usd(study)
    return {"usd": usd, "cap_usd": cap, "line": f"AI: ${usd:.2f} of ${cap:.2f}", "requests": len(rows), **tokens}


def _candidates(job: dict[str, Any], comparison: dict[str, Any] | None, goal: dict[str, Any], what: str,
                baseline: str, base_commit: str = "", check_runs: list[dict[str, Any]] | None = None
                ) -> list[dict[str, Any]]:
    """A bake-off's branches in the order they were given, each with its own
    decision and line against the starting point: `_final_words` as if the
    final check had checked that one alone; and its `by_case`, each held-back
    case's figures as the search verdict's `by_case` gives them (`_held_rows`),
    from the final check's runs (`check_runs`). A branch that is the starting
    point itself has no rows: there is nothing to compare."""
    from evolvekit.app import jobs

    final = job.get("final") or {}
    decisions = final.get("decisions") or {}
    out = []
    for entry in job.get("bakeoff") or []:
        cid = str(entry.get("id") or "")
        own = {**final, "candidate": cid}
        own.pop("decision", None)
        if cid in decisions:
            own["decision"] = decisions[cid]
        words = _final_words({**job, "final": own}, comparison, goal, what, baseline)
        decision = _decision_word(words, own)
        row: dict[str, Any] = {"ref": entry.get("ref"), "commit": entry.get("commit"), "decision": decision,
                               "line": words.get("line", "")}
        if base_commit and entry.get("commit") == base_commit:
            # The branch is the starting point itself (e.g. `main` when the study starts from HEAD = main).
            row.update({"decision": "keep", "same": True, "today": True, "line": TODAYS_CODE_LINE})
        elif words.get("state") == "same":
            row["same"] = True  # every run gave exactly today's result: no figures
        elif decision not in _NO_ANSWER:
            row.update({"mean_pct": words.get("mean"), "ci95_pct": words.get("ci95"), "range90_pct": words.get("range90"),
                        "worst_pct": words.get("worst_pct"), "chance": words.get("chance")})
        if not row.get("today") and goal.get("kpi") and cid:
            result = ((comparison or {}).get("per_candidate") or {}).get(cid) or {}
            row["by_case"] = _held_rows(result, jobs._by_case(check_runs or [], BASELINE, cid, goal["kpi"],
                                                              goal["direction"]))
        out.append(row)
    return out


def _bakeoff_headline(document: dict[str, Any], job: dict[str, Any],
                      candidates: list[dict[str, Any]], what: str = "code change",
                      comparison: dict[str, Any] | None = None) -> tuple[str, bool]:
    """Decision 32: a bake-off's own decision and line are those of the branch
    it chose (the largest mean among those whose own decision is `use`), said
    as one of N ("Of 2 branches, <ref>: ..."; "<ref>: ..." for one branch);
    with one held-back case the chosen branch's own `single` line, named the
    same way. When no branch is `use` the starting point stays (`keep`, "None of
    the N branches is shown to beat the starting point.") and no branch's
    figures speak for the run. A check with no answer yet (stopped, pending)
    keeps its own words. Returns the decision and whether the run's own figures
    are those of a branch the line names."""
    count = len(candidates)
    branches = f"{count} branch{'es' if count != 1 else ''}"
    chosen_id = str((job.get("final") or {}).get("candidate") or "")
    chosen = next((c for e, c in zip(job.get("bakeoff") or [], candidates) if str(e.get("id")) == chosen_id), None)

    def named(c: dict[str, Any]) -> str:
        line = str(c["line"])
        return (f"{c['ref']}: " if count == 1 else f"Of {branches}, {c['ref']}: ") + line[:1].lower() + line[1:]

    if chosen is not None and chosen["decision"] in ("use", "single"):
        document["decision"], document["line"] = chosen["decision"], named(chosen)
        # The family Holm paid for (identical branches and the starting point are not in it), not the count.
        own = ((comparison or {}).get("per_candidate") or {}).get(chosen_id) or {}
        paid = {} if "measures" in own else own.get("holm") or {}  # a pick's `holm` is of the picks, not the branches
        if chosen["decision"] == "use" and int(paid.get("k") or 0) >= 2:
            document["line"] += (f" Chosen among {paid['k']} branches: it passed the stricter check for choosing among "
                                 f"{paid['k']}, but the figures are this branch's own, and picking the best of "
                                 f"{paid['k']} tends to overstate them.")
        if chosen["decision"] == "use":
            document["advice"] = f"Use the code of {chosen['ref']}: it is probably better on cases no branch was made for."
        return str(document["decision"]), True
    if any(c["decision"] in ("keep", "worse") for c in candidates):
        document["decision"] = "keep"
        document["line"] = (f"None of the {branches} is shown to beat the starting point." if count != 1
                            else f"{candidates[0]['ref']} is not shown to beat the starting point.")
        if all(c.get("same") for c in candidates) and (count == 1 or not any(c.get("today") for c in candidates)):
            # No run of any branch differed from today's: the headline says that, not "not shown to beat".
            document["line"] = (candidates[0]["line"] if count == 1 else
                                f"No difference in any run: every run of each of the {count} branches gave exactly today's "
                                "result, so the study may not exercise their changes: "
                                f"{_NOT_REACHED.get(what, 'the changes may not reach the program')}.")
        if chosen is not None and chosen.get("same") and not all(c.get("same") for c in candidates):
            # The chosen branch changed nothing in any run, the others did: its advice is not the run's.
            document["advice"] = "Keep today's code for now: the gain is not proven."
        return "keep", False
    return str(document["decision"]), True


def _best_of(job: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The run's best combination without the status document: the one the
    final check checked, else the search's best, else the best ranked. The
    search's best is of the session that recorded it: once a row is of a later
    round (a run continued or resumed whose process then died), it is the best
    ranked, which the final check would check."""
    from evolvekit.app import tries
    from evolvekit.leaderboard import rank

    final, search = job.get("final") or {}, job.get("search") or {}
    best_id, ran = final.get("candidate"), search.get("generations")
    if not best_id and not (isinstance(ran, int) and any(tries.round_of(row) > ran for row in rows)):
        best_id = search.get("best_id")
    if not best_id:
        ranked = rank(rows, 1)
        best_id = ranked[0].get("id") if ranked else None
    return next((r for r in rows if r.get("id") == best_id), None) if best_id else None


def best_so_far(run_dir: Path, goal: dict[str, Any], rows: list[dict[str, Any]] | None = None,
                job: dict[str, Any] | None = None) -> dict[str, Any]:
    """The search's best so far as one figure, `{"id", "pct"}`: by how many
    percent the best beats the starting point on the cases the search learns
    from, in the base and the sign of the verdict's `learned_from.pct` -- which
    is this figure once the run is done. `study status`, the status document
    (`jobs.status`'s `best.pct`) and the app's status strip all take it from
    here. While the run is live the best is the search's ranking's first (the
    one the final check will check), else the one the run checked. The figure
    comes from the best's own row in `runs.jsonl`, written once its
    evaluation finished on every case, pooled with its re-evaluations
    (`search.reevaluate_best_every`, `jobs._rows`): it moves while the best
    stays the same only when the best is run again. `pct` is None before there is a starting point and a best to
    compare; 0.0 while the starting point is the best. Both are None of a run that trades measures. `goal` is `jobs._goal`'s;
    `rows` and `job` are the run's when the caller read them already."""
    from evolvekit.app import jobs
    from evolvekit.leaderboard import rank

    if goal.get("tradeoff"):  # the first at equal weights is nobody's best
        return {"id": None, "pct": None}
    rows = jobs._rows(run_dir) if rows is None else rows
    job = jobs.phase(run_dir) if job is None else job
    seed = next((r for r in rows if r.get("operator") == "human-seed"), None)
    if job.get("phase") in jobs.ACTIVE:
        ranked = rank(rows, 1)
        best = ranked[0] if ranked else None
    else:
        best = _best_of(job, rows)
    return {"id": (best or {}).get("id"), "pct": _learned_pct(seed, best, goal)}


def _learned_pct(seed: dict[str, Any] | None, best: dict[str, Any] | None, goal: dict[str, Any]) -> float | None:
    """By how many percent the best beat the starting point on the cases the search learned from."""
    from evolvekit.app import jobs

    def value(row: dict[str, Any] | None) -> Any:
        measured = (row or {}).get("kpis") or {}
        return measured.get(f"{goal['kpi']}_raw", measured.get(goal["kpi"]))

    if goal.get("tradeoff"):
        return None  # of several measures, one figure is none of the answer
    if seed is None or best is None or not goal.get("kpi"):
        return None
    return jobs._improvement(value(seed), value(best), goal.get("direction") or "lower")


def build_verdict(root: Path, run: str | None = None) -> dict[str, Any]:
    """The verdict document of `run` (the latest run when None): see the
    module's docstring for its keys. Reads files only."""
    from evolvekit.app import AppError, jobs
    from evolvekit.harness.execute import run_study_of
    from evolvekit.harness.manifest import load_harness

    from evolvekit.harness.execute import is_per_group

    root = Path(root)
    run = run or jobs.latest_run(root)
    if run is None:
        raise AppError("the study has no run yet", 404)
    run_dir = jobs.run_folder(root, run)
    study, harness = run_study_of(root, run_dir), load_harness(root / "harness")
    job = jobs.phase(run_dir)
    if is_per_group(run_dir, job):
        return _per_group_verdict(root, run_dir, study, harness, job)
    return _verdict_at(root, run_dir, study, harness, job)


def _verdict_at(root: Path, run_dir: Path, study: Any, harness: Any, job: dict[str, Any]) -> dict[str, Any]:
    """The verdict document of the run in `run_dir` -- a run folder, or one
    group's folder of a per-group run -- with its pinned `study` and `job`."""
    from evolvekit.app import jobs

    goal = jobs._goal(study, harness)
    rows = jobs._rows(run_dir)
    seed = jobs._seed_and_best(run_dir, {}, rows)[0]
    final = job.get("final") or {}
    # Nobody chose the first at equal weights: of a trade-off the best is its standing pick, else none.
    best = _best_of(job, rows) if not goal.get("tradeoff") or final.get("pick") is not None else None
    comparison, check_runs = _check_of(run_dir, final)
    baseline = jobs._baseline(study, harness, seed)
    what = jobs._what(study)
    picked = pick_state(root, run_dir, study, job, what) if goal.get("tradeoff") else None
    words = _final_words(job, comparison, goal, what, baseline, picked=picked)
    candidate = str(final.get("candidate") or "")
    held = _by_case(run_dir, read_on_goal(goal, comparison, candidate), "", "", candidate, check_runs, learned=False)["held"]
    return _document(root, run_dir, study, harness, job, words, comparison, held,
                     with_ranges(root, run_dir, study, harness, _changed(root, study, harness, seed, best)),
                     _run_facts(run_dir, job), _learned_pct(seed, best, goal),
                     baseline=baseline, check_runs=check_runs, picked=picked)


# ---------------------------------------------------------------------------
# a run per kind of case
# ---------------------------------------------------------------------------

PER_GROUP_RULE = (RULE_WORDS + " Per kind of case, each group's settings are used only when its own answer says use; with several "
                  "groups, each needs the stricter chances that comparing several asks for.")
"""The top-level rule of a per-group run (design §6.4), after each group's own."""
GROUP_USE_WAITS = "Its answer is read once every kind of case is checked."
GROUP_USE_UNREAD = "Its answer was not read: the run ended before every kind of case was checked."
"""A held group's line once its run stopped or failed: it waits for nothing any more."""
PER_GROUP_ALL_HELD = "Per kind of case: not every kind of case is read yet."
"""The run's line when every group without an answer is held (`per_group_decision`'s `held`): none is unfinished."""
PER_GROUP_WORDS = {
    "use": ("Per kind of case: each group checked on two or more held-back cases is probably better.",
            "Use each group's settings: settings_by_group.json has them, rule.md says which cases get which."),
    "single": ("Per kind of case: no group has two or more held-back cases, so none is proven.",
               "Keep today's settings: a group needs two or more held-back cases to tell; a study that holds back "
               "more cases of each kind can."),
    "keep": ("Per kind of case: not every group is shown to beat today's settings ({name}: {decision}).",
             "Keep today's settings, or use only the groups whose own line says use."),
    "pending": ("Per kind of case: the final check of {name} has not finished.",
                "Keep today's settings for now: not every group has its answer yet."),
    "stopped": ("Per kind of case: the final check of {name} has not finished.",
                "Keep today's settings for now: the run stopped before every group had its answer."),
}
PER_GROUP_NONE_BEGUN = {
    "stopped": ("Per kind of case: the run stopped before any group began.",
                "Keep today's settings: no group has an answer."),
    "pending": ("Per kind of case: no group has begun yet.",
                "Keep today's settings for now: no group has its answer yet."),
}
"""A per-group run with no group of its own yet (stopped before it began, or still starting)."""


def _group_held(doc: dict[str, Any]) -> int:
    return int((doc.get("held_back") or {}).get("cases") or 0)


def per_group_decision(order: list[str], docs: dict[str, dict[str, Any]], phase: Any = None,
                       held: Any = ()) -> tuple[str, str, str]:
    """`(decision, line, advice)` of a per-group run from its groups' own
    documents (`docs`, in the run's `order`): a group with no answer yet
    (`pending`, `stopped`) says the run has none, naming the first such group
    that is not `held` (when every one is held, none is unfinished:
    `PER_GROUP_ALL_HELD`); else `use` only when every
    group checked on two or more held-back cases says `use` (and there is
    one); `single` when no group has two; else `keep`, naming the first group
    that does not say `use`. The verdict is the only claim: these words say
    only what the groups' own verdicts say."""
    if not order:  # no group began: the run has no answer, whatever groups.json says
        decision = "stopped" if phase in ("stopped", "failed") else "pending"
        return (decision, *PER_GROUP_NONE_BEGUN[decision])
    waits = [name for name in order if docs[name].get("decision") in ("pending", "stopped")]
    waiting = next((name for name in waits if name not in held), waits[0] if waits else None)  # `held`: read later
    if waiting is not None:
        decision = "stopped" if phase == "stopped" else str(docs[waiting]["decision"])
        if all(name in held for name in waits):  # every one waits for the others: none is unfinished
            return decision, PER_GROUP_ALL_HELD, PER_GROUP_WORDS[decision][1]
        name, said = waiting, decision
    else:
        checked = [name for name in order if _group_held(docs[name]) >= 2]
        against = next((name for name in checked if docs[name].get("decision") != "use"), None)
        decision = "single" if not checked else "keep" if against is not None else "use"
        name, said = against or "", str(docs[against]["decision"]) if against else ""
    line, advice = PER_GROUP_WORDS[decision]
    return decision, line.format(name=name, decision=said), advice


def _not_begun(root: Path, run_dir: Path, name: str, part: dict[str, Any], measure: dict[str, Any]) -> dict[str, Any]:
    """The document of a group whose search has not begun: no answer yet."""
    return {"schema": SCHEMA, "study": root.name, "run": run_dir.name, "group": name, "phase": None, "decision": "pending",
            "line": "Its search has not begun.", "advice": "", "measure": measure,
            "held_back": {"cases": len(part.get("test") or []), "runs_per_case": None},
            "learned_from": {"cases": len(part.get("training") or []), "pct": None}, "rule": RULE_WORDS,
            "by_case": [], "changed": [], "files": []}


def _per_group_verdict(root: Path, run_dir: Path, study: Any, harness: Any, job: dict[str, Any]) -> dict[str, Any]:
    """The verdict document of a per-group run: each group's own document
    (`_verdict_at` on its folder and pinned study) under `groups`, and the
    run's decision and words from them (`per_group_decision`), its held-back
    cases (all of them), every group's held-back rows (`by_case`, each with
    its `group`), the rule's sentences (`rule_lines`, as `rule.md` says them),
    the run's files and times and, with AI, what every group spent together.
    No figures of its own: each group's are its own."""
    from evolvekit.app import jobs
    from evolvekit.harness.compile import ai_cap_usd
    from evolvekit.harness.execute import _run_groups, group_dirs, run_study_of
    from evolvekit.harness.groups import rule_lines

    run = run_dir.name
    grouped = _run_groups(root, run_dir)
    dirs = group_dirs(run_dir)
    # The run's own groups (`job.json`'s); `groups.json` names them only for a run made before it said so.
    order = list(dirs) if job.get("per_group") is not None else list(grouped.get("groups") or {})
    goal = jobs._goal(study, harness)
    measure = _measure_of(study, harness, goal["kpi"], goal["direction"])
    docs: dict[str, dict[str, Any]] = {}
    for name in order:
        folder = dirs.get(name)
        part = (grouped.get("groups") or {}).get(name) or {}
        if folder is None or not (folder / "job.json").is_file():
            docs[name] = _not_begun(root, run_dir, name, part, measure)
            continue
        state = jobs.phase(folder)
        own = _verdict_at(root, folder, run_study_of(root, folder), harness, state)
        own["run"], own["group"] = run, name
        if state.get("phase") in jobs.ACTIVE:  # no answer yet: the group's line says what it is doing
            own["line"] = "Its final check is going." if state.get("phase") == "check" else "Its search is going."
            own["advice"] = ""
        docs[name] = own
    held = set()
    if job.get("phase") != "done" and len(order) > 1:
        # With several kinds of case every "use" is read together, once all are checked (Holm): until then no
        # group says better, the verdict is the only claim.
        for name, d in docs.items():
            if d.get("decision") == "use":
                held.add(name)
                ended = job.get("phase") in ("stopped", "failed")
                d["decision"], d["line"], d["advice"] = "pending", GROUP_USE_UNREAD if ended else GROUP_USE_WAITS, ""
                withhold(d, measure, d["by_case"])
    decision, line, advice = per_group_decision(order, docs, job.get("phase"), held)
    runs_per_case = {(d.get("held_back") or {}).get("runs_per_case") for d in docs.values()} - {None}
    document: dict[str, Any] = {
        "schema": SCHEMA, "study": root.name, "run": run, "phase": job.get("phase"), "decision": decision,
        "line": line, "advice": advice,
        "measure": next((d["measure"] for d in docs.values() if d.get("measure")), measure),
        "held_back": {"cases": len(study.test), "runs_per_case": runs_per_case.pop() if len(runs_per_case) == 1 else None},
        "rule": PER_GROUP_RULE, "groups": docs,
        # Said once the run is done: no rule before every group has its answer (and the split is cached then).
        "rule_lines": (rule_lines(grouped, {name: str(d.get("decision") or "") for name, d in docs.items()})
                       if grouped and order and job.get("phase") == "done" else []),
        "by_case": [{**row, "group": name} for name, d in docs.items() for row in d.get("by_case") or []],
        "files": _files(root, run_dir),
        "started_at": job.get("started_at"), "finished_at": job.get("finished_at"),
    }
    if not held and job.get("phase") not in jobs.ACTIVE:
        document["held_back"].update(_counts(document["by_case"]))
    if getattr(study.budget, "ai_enabled", False):
        spent = [d["spent"] for d in docs.values() if d.get("spent")]
        counts = {key: sum(s.get(key) or 0 for s in spent) for key in ("requests", "tokens_in", "tokens_out", "tokens")}
        if any("usd" not in s for s in spent):  # a provider that counts requests
            requests = float(counts["requests"])
            document["spent"] = {**counts, "requests": requests,
                                 "line": f"AI: {requests:g} request{'s' if requests != 1 else ''}"}
        else:
            usd, cap = sum(float(s.get("usd") or 0.0) for s in spent), ai_cap_usd(study)
            document["spent"] = {"usd": usd, "cap_usd": cap, "line": f"AI: ${usd:.2f} of ${cap:.2f}", **counts}
    return _clean(document)
