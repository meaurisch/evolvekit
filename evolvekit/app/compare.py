"""Two studies, or two runs, side by side: each side is one run's results
(`jobs.results`) cut down to what the compare page lines up by label -- the
verdict, the final check's line and interval, the held-back cases, what
changed, and the set-up. A side is named `<slug>` (its latest run) or
`<slug>/<run>`; a side that does not exist is a 404, and a run without a
final check keeps its place with `final.state == "missing"`.
"""

from __future__ import annotations

from typing import Any

from evolvekit.app import AppError, jobs
from evolvekit.app.verdict import is_pick

__all__ = ["PER_GROUP_COMPARE", "compare"]

PER_GROUP_COMPARE = "a run tuned per kind of case is compared group by group on its own page"
"""Why a per-group run is not one side of a compare (409)."""


def compare(home: Any, a: str, b: str, document_of: jobs.DocumentOf | None = None) -> dict[str, Any]:
    """`{"a": side, "b": side, "same_goal": bool}`; `same_goal` says whether
    the two runs chase the same measure in the same direction -- of a trade-off
    the same measures, each the same way, in any order -- so their numbers can
    be read against each other."""
    if document_of is None:
        from evolvekit.status import build_status

        document_of = build_status
    first, second = _side(home, a, document_of), _side(home, b, document_of)
    same = first.pop("_goal_kpi") == second.pop("_goal_kpi") and (
        bool(first["goal"].get("tradeoff")) or first["goal"]["direction"] == second["goal"]["direction"])
    return {"a": first, "b": second, "same_goal": same}


def _side(home: Any, ref: str, document_of: jobs.DocumentOf) -> dict[str, Any]:
    slug, _, run = str(ref or "").strip("/").partition("/")
    if not slug:
        raise AppError("name a study to compare, as <slug> or <slug>/<run>", 404)
    root, _, _ = home.load(slug)  # an unknown study is a 404 here
    run = run or jobs.latest_run(root)
    if not run:
        raise AppError(f"the study {slug!r} has not been run yet: there is nothing to compare", 404)
    if jobs.is_per_group(jobs.run_folder(root, run)):  # an unknown run is a 404 here
        # One group's results under the run's name would claim what only the run's own verdict may.
        raise AppError(PER_GROUP_COMPARE, 409)
    data = jobs.results(root, run, document_of)
    goal, final, context = data["goal"], data["final"], data["context"]
    study = jobs.run_study_of(root, jobs.run_folder(root, run))
    what = jobs._kind_of(study)  # noqa: SLF001 - settings, data, both or code
    return {
        "slug": slug, "name": data["study"], "run": run, "harness": data["harness"], "what": what,
        "goal": {key: goal[key] for key in ("says", "direction", "tradeoff") if key in goal},
        # A trade-off is its measures in any order; goals in order searched as a trade-off, their levels in order.
        "_goal_kpi": (sorted((m.kpi, m.direction) for m in study.measures) if study.measures else
                      [("levels", ""), *((m.kpi, m.direction) for m in study.traded)] if study.trades else
                      goal.get("kpi", "")),
        "headline": data["headline"],
        "final": {**{key: final.get(key) for key in ("state", "decision", "line", "advice", "chance", "ci95", "range90", "mean", "n",
                                                       "worst_pct", "posterior")},
                  # a pick's check: its chance in the verdict's own words, at the comparison's own level, and the
                  # pick and the study's picks, for its head ("Pick 2 of 3: Use")
                  **({key: final.get(key) for key in ("chance_words", "numbers_from", "failed_more", "pick", "picks",
                                                       # its range at its own level, or why it has none (`EK.shownRange`)
                                                       "bound_pct", "range_pct", "range_name", "tied", "by_signs")}
                     if is_pick(final) else {})},
        # a pick's chance is said of the measure it is read on, by its name (`EK.pickChance`)
        **({"measure": {"label": (data.get("measure") or {}).get("label")}} if is_pick(final) else {}),
        "improvement_pct": data.get("improvement_pct"), "phase": data.get("phase"),
        "held": [{key: row.get(key) for key in ("case", "start", "best", "change_pct")} for row in data["by_case"]["held"]],
        "changes": [{key: change.get(key) for key in ("name", "label", "old_text", "new_text", "changed")}
                    for change in data["changed"]],
        "setup": {"time_per_case_s": context["time_per_case_s"], "hours": context["hours"],
                  "combinations": context["tried"]},
    }
