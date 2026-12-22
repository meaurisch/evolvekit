"""Which numbers of a new version are clearly worse than those of the older one, out of the two files of `pair.py`.

A time counts as worse when pyperf finds the difference significant and the mean is more than the job's limit slower. The
limits come from comparing the same code with itself on GitHub's machines: `docs/reference.md`, "The gate".
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from benchmarks.quality import functions, measure, words
from benchmarks.quality.complexity import HARD
from benchmarks.quality.jobs import JOBS
from benchmarks.search_quality.problems import PROBLEMS

SLOWER = dict.fromkeys(JOBS, 10.0)
"""How many percent slower a job may be."""
HEAVIER = 5.0
"""How many percent more memory a job may use."""
FURTHER = {"far": 0.11, "ridge": 0.11, "mature": 0.085, "nothing": 0.035, "many": 0.08}
"""How many percentage points further from the best answer the search may end, by problem, over `pair.MORE_SEEDS` studies: the
numbers differ only when the search changed, and then so many are done."""
FURTHER_ALL = 0.04
"""The same for the mean of the problems."""

WORSE, BETTER, FINE, BROKEN, UNCOMPARED = "worse", "clearly better", "fine", "cannot be measured", "not compared"


@dataclass(frozen=True)
class Number:
    name: str
    """`speed.engine.start`: what a written reason names."""
    says: str
    verdict: str
    before: str = ""
    after: str = ""
    change: str = ""
    why: str = ""
    """What the limit is, or why there is no comparison."""


def _uncompared(name: str, says: str, before: dict[str, Any], after: dict[str, Any]) -> Number:
    """A number that one of the versions does not have. Only what worked before and does not now is held against it."""
    old, new = before["failed"].get(name), after["failed"].get(name)
    if old is None and new is not None:
        return Number(name, says, BROKEN, why=new)
    both = f"it fails in both versions: {new}" if new is not None else f"it fails in the older version: {old}"
    return Number(name, says, UNCOMPARED, why=both)


def compared(job: str, before: Any, after: Any) -> tuple[str, float]:
    """`WORSE` or `BETTER` when pyperf finds that a job (its two `Benchmark`s) got slower or faster by more than its limit,
    else `FINE`; and how many times as long it takes."""
    from pyperf._compare import CompareData, CompareResult  # what `pyperf compare_to --min-speed` uses; pyperf is bounded

    result = CompareResult(CompareData("before", before), CompareData("after", after), SLOWER[job])
    if not result.significant:
        return FINE, result.norm_mean
    return WORSE if result.norm_mean > 1 else BETTER, result.norm_mean


def _held(change: float, limit: float) -> str:
    """The verdict on a number that went up by `change`. A gain has to be as large as a loss to be clear."""
    return WORSE if change > limit else BETTER if change < -limit else FINE


def _speeds(before: dict[str, Any], after: dict[str, Any]) -> list[Number]:
    def timings(document: dict[str, Any]) -> dict[str, Any]:
        return {b.get_name(): b for b in measure.pyperf_suite(document)} if document["pyperf"] else {}

    old, new, found = timings(before), timings(after), []
    for job in JOBS:
        name, says = f"speed.{job}", JOBS[job].says
        if job not in old or job not in new:
            found.append(_uncompared(name, says, before, after))
            continue
        verdict, ratio = compared(job, old[job], new[job])
        found.append(Number(name, says, verdict, words.seconds(old[job].mean()), words.seconds(new[job].mean()),
                            _percent(ratio, "slower", "faster"), f"up to {SLOWER[job]:g} % slower is let through"))
    return found


def _percent(ratio: float, more: str, less: str) -> str:
    percent = (ratio - 1) * 100
    return f"{abs(percent):.1f} % {more if percent > 0 else less}" if abs(percent) >= 0.05 else "the same"


def _memories(before: dict[str, Any], after: dict[str, Any]) -> list[Number]:
    found = []
    for job in JOBS:
        name, says = f"memory.{job}", JOBS[job].memory_of or JOBS[job].says
        if job not in before["memory"] or job not in after["memory"]:
            found.append(_uncompared(name, says, before, after))
            continue
        old, new = before["memory"][job]["peak"], after["memory"][job]["peak"]
        found.append(Number(name, says, _held(100 * (new / old - 1), HEAVIER), words.megabytes(old),
                            words.megabytes(new), _percent(new / old, "more", "less"), f"up to {HEAVIER:g} % more is let through"))
    return found


def _results(before: dict[str, Any], after: dict[str, Any]) -> list[Number]:
    old, new = ((document["results"] or {"problems": {}})["problems"] for document in (before, after))
    found = []

    def held(name: str, says: str, was: float, now: float, limit: float) -> None:
        change = f"{abs(now - was):.3f} points {'worse' if now > was else 'better'}" if now != was else "the same"
        found.append(Number(name, says, _held(now - was, limit), f"{was:.3f}", f"{now:.3f}", change,
                            f"up to {limit:g} points worse is let through"))

    says = "Search quality: percentage points short of the best answer, problem {}"
    for problem in PROBLEMS:
        if problem in old and problem in new:
            held(f"results.{problem}", says.format(problem), old[problem]["short_of_best"], new[problem]["short_of_best"],
                 FURTHER[problem])
        else:
            found.append(_uncompared(f"results.{problem}", says.format(problem), before, after))
    if len(old) == len(new) == len(PROBLEMS):
        held("results.all", "Search quality: percentage points short of the best answer, all problems",
             before["results"]["short_of_best"], after["results"]["short_of_best"], FURTHER_ALL)
    return found


def _complexities(before: dict[str, Any], after: dict[str, Any], base: Path, code: Path) -> list[Number]:
    """The functions that are clearly harder to follow, and the hard ones whose score changed at all: the thousands of others
    are not worth a line."""
    if not before["complexity"] or not after["complexity"]:
        return [_uncompared("complexity", "How hard every function is to follow", before, after)]
    found, old, new = [], before["complexity"]["scores"], after["complexity"]["scores"]
    harder = functions.harder(old, new, base, code)
    for one in harder:
        file = one.name.split("::")[0]
        says = f"How hard this function is to follow ({file}, line {one.line})"
        if one.was is None:
            found.append(Number(f"complexity.{one.name}", says, WORSE, "new", str(one.score), "a new function",
                                f"a new function may score up to {HARD}"))
            continue
        moved = f"; it was {one.was_named}" if one.was_named != one.name else ""
        found.append(Number(f"complexity.{one.name}", says, WORSE, str(one.was), str(one.score),
                            f"{one.score - one.was} points harder",
                            f"above {HARD}, up to {functions.HARDER - 1} points harder is let through{moved}"))
    for name in sorted(old.keys() & new.keys() - {one.name for one in harder}):
        was, score = old[name]["score"], new[name]["score"]
        if was != score and max(was, score) > HARD:
            verdict = BETTER if was - score >= functions.HARDER else FINE
            found.append(Number(f"complexity.{name}", "How hard this function is to follow", verdict, str(was), str(score),
                                f"{abs(score - was)} points {'harder' if score > was else 'easier'}"))
    return found


def judge(before: dict[str, Any], after: dict[str, Any], base: Path, code: Path) -> list[Number]:
    """Every number of the two versions with its verdict; of complexity only functions that changed."""
    parts: tuple[Callable[..., list[Number]], ...] = (_speeds, _memories, _results)
    return _complexities(before, after, base, code) + [number for part in parts for number in part(before, after)]
