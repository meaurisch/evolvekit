"""The report of a run, written by code from the verdict document.

Only the verdict's own sentences claim anything: the report quotes `line` and
`advice` and states the other numbers in the direction of the goal ("1.3 %
lower"), never as signed percentages and never with a word of its own about
improvement. It generates no sentence of interpretation."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from evolvekit.app.verdict import RANGE_NAME, is_pick, number_text


def _number(value: Any) -> str:
    """A measure value as people write it: 1,248,920 and 12.35, never 1.2e+06."""
    if value is None:
        return "-"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(number) >= 1000 or number == int(number):
        return f"{number:,.0f}"
    text = f"{number:.4g}"
    return f"{number:.6f}".rstrip("0") if "e" in text else text


def _lower(direction: str) -> tuple[str, str]:
    """The words for a change that moves with the goal, and against it."""
    return ("lower", "higher") if direction == "lower" else ("higher", "lower")


def _change(pct: Any, direction: str) -> str:
    """A change in percent of the starting point, in the words of the goal's direction."""
    if pct is None:
        return "-"
    if abs(pct) < 0.05:
        return "the same"
    toward, away = _lower(direction)
    return f"{abs(pct):.1f} % {toward if pct > 0 else away}"


def _sensed(pct: Any, direction: str) -> str:
    """`_change`, with whether it is better or worse in the goal's sense: "9.8 % lower (better)". A pick's
    words, where "must improve" may sit beside "lower"."""
    said = _change(pct, direction)
    return said if pct is None or abs(pct) < 0.05 else f"{said} ({'better' if pct > 0 else 'worse'})"


def _between(low: float, high: float, direction: str) -> str:
    """A range in the words of the goal's direction; a bound that rounds to zero has no sign."""
    toward, away = _lower(direction)
    if low > 0:
        return f"between {number_text(low)} % and {number_text(high)} % {toward}"
    if high < 0:
        return f"between {number_text(-high)} % and {number_text(-low)} % {away}"
    return f"between {number_text(-low)} % {away} and {number_text(high)} % {toward}"


def _duration(seconds: Any) -> str:
    if seconds is None:
        return ""
    seconds = max(0.0, float(seconds))
    if seconds < 90:
        return f"{round(seconds)} s"
    if seconds < 5400:
        return f"{round(seconds / 60)} min"
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


def _when(stamp: Any) -> str:
    try:
        return datetime.fromisoformat(str(stamp)).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ""


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(head: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
    return lines


_OUTCOME = {"better": "toward the goal", "worse": "away from the goal", "same": "the same", "failed": "did not finish"}


_NOTHING = ("No cases were checked.", "Nothing changed.", "No files yet.")
"""What a section says when it has nothing to say: a PR's body leaves such a section out."""


def _without_empty(lines: list[str]) -> list[str]:
    """`lines` without the `## ` sections whose only text is one of `_NOTHING`."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("## "):
            end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
            body = [line for line in lines[i + 1:end] if line.strip()]
            if len(body) == 1 and body[0] in _NOTHING:
                while out and not out[-1].strip():
                    out.pop()  # the blank line before the section goes with it
                i = end
                continue
        out.append(lines[i])
        i += 1
    return out


def _measures_judged(measures: list[dict[str, Any]]) -> list[str]:
    """The judged measures of a pick's check (the verdict's `measures`), one row each: its role, its change
    on the held-back cases in the words of its direction (in its own units where it is compared so), its
    range at the pick's own level (`range_pct`, named `range_name`; "read by its signs" for a measure read by
    the signs of its held-back cases, which has none) and the chance the answer reads. A document written
    before a pick's range had one keeps its 90 % range. No rows, no section."""
    from evolvekit.confirm import _allowed_words

    own = any("range_name" in m for m in measures)
    name = next((m["range_name"] for m in measures if m.get("range_name")), "Range") if own else RANGE_NAME
    if name.endswith(" sure of each end"):  # a pick's range: "Likely range (99 % sure of each end)"
        name = f"Likely range ({name})"
    rows = []
    for m in measures:
        if not m.get("judged"):
            continue
        direction, unit = m.get("direction") or "lower", str(m.get("unit") or "")
        role = ("must improve" if m.get("role") == "must_gain" else
                f"may worsen by up to {_allowed_words(m['allowed'], unit)}" if m.get("allowed") else str(m.get("role") or ""))
        if m.get("compared_in") == "percent":
            change = _sensed(m.get("mean_pct"), direction)
            shown = m.get("range_pct") if own else m.get("range90_pct")
            span = (_between(*shown, direction) if shown else "read by its signs" if m.get("by_signs") else "-")
        else:
            difference, (toward, away) = m.get("difference"), _lower(direction)
            change = ("-" if difference is None else "the same" if difference == 0 else
                      f"{_number(abs(difference))}{' ' + unit if unit else ''} {toward if difference > 0 else away} "
                      f"({'better' if difference > 0 else 'worse'})")
            span = "read by its signs" if m.get("by_signs") else "-"
        rows.append([m.get("label") or m.get("kpi") or "", role, change, span, m.get("chance_words") or "-"])
    if not rows:
        return []
    return ["", "## Measures judged", ""] + _table(
        ["Measure", "Role", "Change on the held-back cases", name, "Chance"], rows)


def render_report(verdict: dict[str, Any], results: dict[str, Any] | None = None,
                  root: Path | str | None = None, *, notes: list[str] | tuple[str, ...] = (),
                  drop_empty: bool = False) -> str:
    """The report as Markdown: the verdict, the held-back cases, what changed,
    how it ran, the rule and the files; of a pick's check also its judged
    measures (`_measures_judged`) and a line per pick of the study, each its
    own check's line. `results` (the page's document) adds
    the study's name and the application; `root`, the study folder, says
    where the files' paths start. `notes` follow the verdict's own sentences,
    each "Note: …" (a PR's body: a thin final check, `plan.check_notes`);
    `drop_empty` leaves out a section that would only say there is nothing
    (a PR's body)."""
    results = results or {}
    measure = verdict.get("measure") or {}
    direction = measure.get("direction") or "lower"
    name, application = results.get("study") or verdict.get("study"), results.get("harness")
    out = [f"# {name}" + (f" - {application}" if application else ""), "", "## Verdict", "", verdict.get("line", "")]
    if verdict.get("why_keep"):
        out += ["", verdict["why_keep"]]  # why a keep whose held-back cases all improved is still keep
    if verdict.get("advice"):
        out += ["", verdict["advice"]]
    against = verdict.get("against_defaults") or {}
    if against.get("line"):
        # A warm-started study: the same runs against the harness defaults, information beside the answer.
        out += ["", against["line"] + (f" {against['note']}" if against.get("note") else "")]
    for note in notes:
        out += ["", f"Note: {note}"]
    facts = []
    # The range a person is shown: the 90 % range, whose low end is the verdict's "at least" / "at worst"
    # (decision 15); a comparison written before A1 has only its 95 % interval, and keeps it.
    shown, range_name = ((verdict["range90_pct"], RANGE_NAME) if verdict.get("range90_pct") else
                         (verdict.get("ci95_pct"), "95 % interval"))
    # A pick by its own marks (`is_pick`), never by `measures`, which every finished document lists.
    pick, ranged = is_pick(verdict), "range_name" in verdict
    if ranged:  # a pick: its range at its own level, whose low end is its sentence's "at least"
        shown, range_name = verdict.get("range_pct"), verdict.get("range_name") or "range"
        if not shown and verdict.get("by_signs") and verdict.get("mean_pct") is not None:
            facts.append(f"Change in {measure.get('label') or 'the measure'} on the held-back cases: "
                         f"{_sensed(verdict.get('mean_pct'), direction)}, read by the signs of its held-back cases: "
                         "no range.")
    if verdict.get("tied") and verdict.get("signs") and not pick:  # one measure or levels: no range of zero width
        facts.append(f"Change in {measure.get('label') or 'the measure'} on the held-back cases: {verdict['signs']}.")
    if shown:
        low, high = shown
        change = _sensed(verdict.get("mean_pct"), direction) if ranged else _change(verdict.get("mean_pct"), direction)
        facts.append(f"Change in {measure.get('label') or 'the measure'} on the held-back cases: "
                     f"{change}, {'likely ' if ranged else ''}{_between(low, high, direction)} ({range_name}).")
    if verdict.get("chance_words") and pick:
        # A pick reads the smallest of its judged measures' chances: that each gains, or loses no more than allowed;
        # said of the measure it is read on (the document's `measure`), by that measure's role.
        role = (verdict.get("numbers_from") or {}).get("role")
        of = "that it loses no more than allowed" if role == "may_lose" else "that it gains"
        facts.append(f"Least sure measure: {measure.get('label') or 'the measure'}, {verdict['chance_words']} chance {of}.")
    elif verdict.get("chance_words"):
        facts.append(f"Chance of a gain: {verdict['chance_words']}.")
    reason = verdict.get("reason") or ""
    if reason and reason.lower() not in verdict.get("line", "").lower():
        facts.append(reason[0].upper() + reason[1:] + ".")
    if facts:
        out += [""] + [f"- {fact}" for fact in facts]
    if verdict.get("rule"):
        out += ["", f"The rule: {verdict['rule']}"] + (["", verdict["chance_is"]] if verdict.get("chance_is") else [])
    out += _measures_judged(verdict.get("measures") or []) if pick else []
    used = (verdict.get("picks") or {}).get("used") or []
    if used:
        # Every pick of the study that counts, whichever run it was of, each in its own check's line.
        out += ["", "## Picks of this study", ""] + [
            f"- Pick {u.get('ordinal') or u.get('n')} ({u.get('id')}, run {u.get('run')}): "
            + str(u.get("line") or ("its check is not finished" if not u.get("decision") else "its check cannot be read"))
            for u in used]

    kinds = verdict.get("groups") or {}
    if kinds:
        # A run per kind of case: each group's own verdict line, then which cases get which settings.
        out += ["", "## Per kind of case", ""]
        for name, own in kinds.items():
            held = (own.get("held_back") or {}).get("cases")
            count = f" ({held} held-back case{'s' if held != 1 else ''})" if isinstance(held, int) else ""
            out.append(f"- {name}{count}: {own.get('line') or ''}")
        if verdict.get("rule_lines"):
            out += ["", "Which cases get which settings:", ""] + [f"- {line}" for line in verdict["rule_lines"]]

    candidates = verdict.get("candidates")
    if candidates:
        # A bake-off: each branch against the starting point, in its own verdict's words.
        out += ["", "## Branches compared", ""]
        # Each held-back case's change for each branch: the paired mean of its runs, as the verdict gives it.
        cases = list(dict.fromkeys(r.get("name") for c in candidates for r in c.get("by_case") or [] if r.get("name")))

        def per_case(c: dict[str, Any]) -> list[str]:
            rows = {r.get("name"): r for r in c.get("by_case") or []}
            return [_change(rows[case].get("change_pct"), direction) if case in rows else "-" for case in cases]

        out += _table(["Branch", "Commit", "Verdict", *cases],
                      [[c.get("ref") or "", str(c.get("commit") or "")[:7], c.get("line") or "", *per_case(c)]
                       for c in candidates])

    out += ["", "## Held-back cases", ""]
    rows = verdict.get("by_case") or []
    if rows:
        # Start and best are means over the final check's runs; the change is the paired mean of the
        # runs' changes -- the verdict's own figure -- so it need not be the change of the two means.
        runs = (verdict.get("held_back") or {}).get("runs_per_case")
        of = f" (mean of {runs} run{'s' if runs != 1 else ''})" if runs else " (mean)"
        kind = ["Kind of case"] if kinds else []  # a per-group run: each row against its own group's best
        # A pick's column is the picked point, by its place; its outcome is on the measure the answer is read on.
        used = (verdict.get("picks") or {}).get("used") or []
        place = next((u.get("ordinal") or u.get("n") for u in used if u.get("n") == verdict.get("pick")), verdict.get("pick"))
        best = f"Pick {place}" if pick and place else "Best"
        outcome = f"Outcome on {measure.get('label') or 'the measure'}" if pick else "Outcome"
        out += _table([*kind, "Case", f"Start{of}", f"{best}{of}",
                       f"Change in {measure.get('label') or 'the measure'} (mean of the paired runs)", outcome],
                      [[*([r.get("group") or ""] if kinds else []), r["name"], _number(r.get("start")),
                        _number(r.get("best")), _change(r.get("change_pct"), direction),
                        _OUTCOME.get(r.get("outcome"), r.get("outcome") or "")] for r in rows])
    elif candidates and (verdict.get("held_back") or {}).get("runs_per_case"):
        # A bake-off with no branch shown ahead: each branch's figures are its own row above.
        out.append("No branch speaks for the run: each branch's result is under Branches compared.")
    else:
        out.append("No cases were checked.")

    changed = verdict.get("changed") or []
    if changed:
        kind = "Code change" if any(c.get("name") == "code" for c in changed) else "Setting or data change"
        found = _table([kind, "From", "To"], [[c["label"], c["from"], c["to"]] for c in changed])
    elif candidates and verdict.get("decision") == "keep":
        found = ["Today's code stays; each branch's change is its own commit, named above."]
    elif kinds:
        found = ["Each kind of case has its own: settings_by_group.json holds each group's settings, today's where "
                 "the group's own line does not say use."]
    else:
        found = ["Nothing changed."]
    # A trade-off has no one combination whose changes could be listed, until a pick of it is its answer.
    if "tradeoff" not in verdict or verdict.get("pick") is not None:
        out += ["", "## What changed (recommended)" if verdict.get("decision") == "use"
                else "## What changed (found, not recommended)", "", *found]

    learned, held = verdict.get("learned_from") or {}, verdict.get("held_back") or {}
    ran = [f"Cases learned from: {learned['cases']}" + (f" ({_change(learned['pct'], direction)} on the cases the search learned from, not checked)"
                                                         if learned.get("pct") is not None else "")
           ] if learned.get("cases") is not None else []
    tried = verdict.get("combinations")
    if isinstance(tried, int) and tried >= 1:
        # `combinations` counts the starting point too: say the plan's number, and the start beside it.
        tried = f"{tried - 1}, plus today's settings"
    rounds = verdict.get("rounds")
    if verdict.get("how_it_ran"):
        # Fewer rounds ran than the plan said: the sentence says how many of how many, and why.
        ran.append(verdict["how_it_ran"].rstrip("."))
        rounds = tried = None
    if (verdict.get("converged") or {}).get("line"):
        ran.append(str(verdict["converged"]["line"]).rstrip("."))  # a settled search: where the time it saved went
    if candidates:
        # No search, so nothing was learned from: the branches are the candidates, and the more there are, the
        # likelier one looks ahead by chance.
        count = len(candidates)
        ran = [f"{count} branch{'es were' if count != 1 else ' was'} compared; the more are compared, "
               "the likelier one looks ahead by chance."]
        rounds = tried = None
    if verdict.get("time_note"):
        ran.append(str(verdict["time_note"]).rstrip("."))  # a time below the harness's own (persona p5, K2)
    if (verdict.get("spent") or {}).get("line"):
        ran.append(verdict["spent"]["line"])  # what the AI spent: a fact, in the verdict's own words
    for label, value in (("Rounds", rounds), ("Combinations tried", tried),
                         ("Time", _duration(verdict.get("elapsed_s"))), ("Started", _when(verdict.get("started_at"))),
                         ("Held-back cases", held.get("cases")),
                         ("Runs per case in the final check", held.get("runs_per_case"))):
        if value not in (None, ""):
            ran.append(f"{label}: {value}")
    out += ["", "## How it ran", ""] + [f"- {line}" for line in ran]

    # The paths stay relative to the study folder; the section's first line says which folder that is.
    out += ["", "## Files" + (f", in the study folder {Path(root).resolve()}" if root is not None else ""), ""]
    files = [*(verdict.get("files") or []), *([verdict["tradeoff"]] if verdict.get("tradeoff") else [])]
    out += [f"- {path}" for path in files] if files else ["No files yet."]
    if drop_empty:
        out = _without_empty(out)
    return "\n".join(out) + "\n"
