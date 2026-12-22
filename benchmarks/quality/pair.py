"""Two versions of evolvekit measured on one machine in one run, with this checkout's measuring code.

A machine gets faster and slower for seconds at a time, so the timings are taken in turns: `ROUNDS` rounds, and in every
round every job of the one version right beside the same job of the other, each in a process of its own, the first of the
two changing from round to round. A time that looks clearly worse or better after that gets as many rounds again, and all of
them count: one slow moment of the machine is a small part of so many.

Complexity and search quality are exact: the same code gives the same numbers. When a search-quality number differs at all, the
search was changed, and luck plays a part: then both versions do many more studies, which count instead of the first ones.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from benchmarks.quality import complexity, judge, measure
from benchmarks.quality.jobs import JOBS
from benchmarks.search_quality.problems import PROBLEMS

ROUNDS = 6
SEEDS = 50
"""Studies per problem of the search-quality benchmark, to see whether the search changed."""
MORE_SEEDS = 200
"""Studies per problem when it did: luck moves the mean of so many less."""
VALUES = {"engine.start": (1, 3), "engine.try": (1, 2), "engine.final_check": (1, 2), "app.start": (1, 3),
          "app.home_first": (0, 1), "app.home": (1, 4), "app.study": (1, 4)}
"""What one process does of a job in one round: how often without counting it, and how often counted."""


@dataclass
class Side:
    """One of the two versions, while it is measured."""

    code: Path
    workers: measure.Workers
    say: measure.Say
    failed: dict[str, str] = field(default_factory=dict)
    retried: dict[str, str] = field(default_factory=dict)
    """What went wrong the first time only."""
    timed: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    memory: dict[str, Any] = field(default_factory=dict)
    problems: dict[str, list[float]] = field(default_factory=dict)
    seeds: int = SEEDS
    scores: complexity.Scores | None = None
    able: list[str] = field(default_factory=list)

    def attempt(self, name: str, do: Callable[[], Any]) -> Any:
        """What `do` answers. It gets a second chance: one hiccup of the machine is no reason to refuse a pull request."""
        first: dict[str, str] = {}
        found = measure.attempts(first, self.say)(name, do)
        if first:
            found = measure.attempts(self.failed, self.say)(name, do)
            if name not in self.failed:
                self.retried.update(first)
        return found

    def time(self, name: str) -> None:
        """One round of one job. A job that failed is not tried again, and what it had is not a measurement."""
        number, (warmups, values) = f"speed.{name}", VALUES[name]
        if name not in self.able or number in self.failed:
            return
        how = ["--processes=1", f"--warmups={warmups}", f"--values={values}"]
        part = self.attempt(number, lambda: self.workers.timed(name, False, how))
        if part is None:
            self.timed.pop(name, None)
        else:
            self.timed.setdefault(name, []).append(part)

    def document(self, took: float) -> dict[str, Any]:
        timed = {name: _joined(self.timed[name]) for name in JOBS if name in self.timed}
        found = measure.document(self.code, scores=self.scores, timed=timed, memory=self.memory, problems=self.problems,
                                 failed=self.failed, quick=False, seeds=self.seeds, took=took)
        return {**found, "retried": self.retried}


def _joined(parts: list[dict[str, Any]]) -> dict[str, Any]:
    """The rounds of one job as one pyperf file."""
    import pyperf

    first, *rest = [pyperf.BenchmarkSuite.loads(json.dumps(part)) for part in parts]
    for suite in rest:
        first.add_runs(suite)
    with tempfile.TemporaryDirectory(prefix="quality-") as folder:
        path = Path(folder) / "suite.json"
        first.dump(str(path))
        return json.loads(path.read_text(encoding="utf-8"))


def measure_both(base: Path, code: Path, say: measure.Say = lambda _line: None) -> tuple[dict[str, Any], dict[str, Any]]:
    """The documents (`measure.py`) of the evolvekit in `base` and of the one in `code`, measured side by side."""
    began = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="evolvekit-quality-", ignore_cleanup_errors=True) as folder:
        sides = []
        for name, where in (("before", base), ("after", code)):
            scratch = Path(folder).resolve() / f"{name:_<6}"  # as long as the other: paths are in what is read
            scratch.mkdir()
            sides.append(Side(where.resolve(), measure.Workers(where.resolve(), scratch),
                              lambda line, name=name: say(f"{name}: {line}")))
        for side in sides:
            side.scores = side.attempt("complexity", lambda side=side: complexity.scores(side.code))
            side.able = measure.prepared(side.workers, side.attempt, side.failed, side.say)
        time_in_turns(sides, list(JOBS), ROUNDS, say)
        again = look_different(*sides)
        if again:
            say(f"looks slower or faster, so timed again: {', '.join(again)}")
            time_in_turns(sides, again, ROUNDS, say)
        for side in sides:
            side.say("every job's memory, and the search on problems with a known best answer")
            side.memory, side.problems = measure.side_by_side(side.workers, side.able, side.attempt, SEEDS)
        if sides[0].problems != sides[1].problems:
            say(f"the search changed, so again with {MORE_SEEDS} studies a problem")
            search_more(sides)
        took = time.perf_counter() - began
        before, after = (side.document(took) for side in sides)
    return before, after


def search_more(sides: list[Side]) -> None:
    """Both versions' search on many more studies, in place of what was measured of it."""
    def search(side: Side, problem: str) -> None:
        found = side.attempt(f"results.{problem}", lambda: side.workers.answer("search", problem, "--seeds", str(MORE_SEEDS)))
        if found is None:
            side.problems.pop(problem, None)
        else:
            side.problems[problem] = found

    with ThreadPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 1))) as pool:
        waiting = [pool.submit(search, side, problem) for problem in PROBLEMS for side in sides if problem in side.problems]
        for one in waiting:
            one.result()
    for side in sides:
        side.seeds = MORE_SEEDS


def look_different(before: Side, after: Side) -> list[str]:
    """The jobs whose times are clearly worse or better as they are now."""
    def timings(side: Side, job: str) -> Any:
        return measure.pyperf_suite({"pyperf": _joined(side.timed[job])}).get_benchmark(job)

    return [job for job in JOBS if job in before.timed and job in after.timed
            and judge.compared(job, timings(before, job), timings(after, job))[0] != judge.FINE]


def time_in_turns(sides: list[Side], names: list[str], rounds: int, say: measure.Say) -> None:
    for turn in range(rounds):  # one process at a time, with nothing else running
        say(f"timing, round {turn + 1} of {rounds}")
        for name in names:
            for side in sides if turn % 2 == 0 else reversed(sides):
                side.time(name)
