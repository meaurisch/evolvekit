"""Measure a checkout of evolvekit on four goals, print the numbers and save them as one JSON file.

    python tasks.py quality                         this checkout; the file is runs/quality.json
    python tasks.py quality ../older --out old.json   the evolvekit in another folder, with this checkout's measuring code
    python tasks.py quality --seeds 50              a larger part of the search-quality benchmark
    python tasks.py quality --quick                 every job once: does it work? Never compare these numbers

`docs/reference.md`, "The quality of evolvekit's own code", says what is measured and what the file holds.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.quality import complexity, words  # noqa: E402
from benchmarks.quality.jobs import JOBS, NO_WINDOW  # noqa: E402
from benchmarks.search_quality.problems import PROBLEMS  # noqa: E402

FORMAT = "evolvekit-quality/1"
OUT = ROOT / "runs" / "quality.json"
SEEDS = 10
"""Studies per problem of the search-quality benchmark."""
WORKER = Path(__file__).resolve().parent / "worker.py"
STEP_S = 600.0
"""No step of the measuring may take longer: a version that hangs is a job that failed."""

Say = Callable[[str], None]


def environment(code: Path, scratch: Path) -> dict[str, str]:
    """What the measured evolvekit runs with: found in `code`, a library home and compiled files in `scratch` (so nothing
    is written into `code`), and no keys."""
    kept = {name: value for name, value in os.environ.items()
            if not name.upper().endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD")) and name != "PYTHONDONTWRITEBYTECODE"}
    return {**kept, "PYTHONPATH": str(code), "PYTHONPYCACHEPREFIX": str(scratch / "compiled"),
            "EVOLVEKIT_HOME": str(scratch / "home")}


class Failed(Exception):
    """A step of the measuring did not work: one line on why."""


def _why(stderr: str) -> str:
    """The error in what a process said: the last line of a traceback, else the last line. pyperf's own last line only says
    that a process of its own failed, so what that process said comes first."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    errors = [line for line in lines if re.match(r"[\w.]*(Error|Exception|Exit|Interrupt|Expired|Failed)\b.*:", line)]
    told = [line for line in errors if not re.search(r"failed with exit code \d+$", line)]
    return (told or errors or lines or ["it said nothing"])[-1]


class Workers:
    """Starts `worker.py` on the evolvekit in `code`."""

    def __init__(self, code: Path, scratch: Path) -> None:
        self.scratch, self.work = scratch, scratch / "work"
        self.work.mkdir()
        self.env = environment(code, scratch)

    def run(self, what: str, job: str, *more: str, python: tuple[str, ...] = ()) -> None:
        command = [sys.executable, *python, str(WORKER), what, "--job", job, *more]
        try:
            done = subprocess.run(command, cwd=self.scratch, env=self.env, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=STEP_S, creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise Failed(f"it took longer than {STEP_S:.0f} s") from None
        if done.returncode:
            raise Failed(_why(done.stderr))

    def prepare(self, part: str) -> None:
        self.run("prepare", part, "--work", str(self.work))

    def answer(self, what: str, job: str, *more: str, python: tuple[str, ...] = ()) -> Any:
        out = self.scratch / f"{what}-{job}.json"
        self.run(what, job, *more, "--out", str(out), python=python)
        return json.loads(out.read_text(encoding="utf-8"))

    def timed(self, name: str, quick: bool, how: list[str] | None = None) -> dict[str, Any]:
        """One job's part of a pyperf file. `how` it is timed, in pyperf's options, is the job's own when not given."""
        job, out = JOBS[name], self.scratch / f"time-{name}.json"
        out.unlink(missing_ok=True)  # pyperf does not write over a file, and a job may be timed more than once
        how = ["--debug-single-value"] if quick else how or [
            f"--processes={job.processes}", f"--values={job.values}", f"--warmups={job.warmups}"]
        self.run("time", name, "--work", str(self.work), "--copy-env", "--quiet", "-o", str(out), *how)
        return json.loads(out.read_text(encoding="utf-8"))


def pyperf_suite(document: dict[str, Any]) -> Any:
    """The timings of a file of ours as pyperf's own `BenchmarkSuite`, to compare with pyperf."""
    import pyperf

    return pyperf.BenchmarkSuite.loads(json.dumps(document["pyperf"]))


def _suite(parts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """One pyperf file out of one per job."""
    import pyperf

    benchmarks = [b for part in parts for b in pyperf.BenchmarkSuite.loads(json.dumps(part))]
    if not benchmarks:
        return None
    with tempfile.TemporaryDirectory(prefix="quality-") as folder:
        path = Path(folder) / "suite.json"
        pyperf.BenchmarkSuite(benchmarks).dump(str(path))
        return json.loads(path.read_text(encoding="utf-8"))


def _speed(name: str, part: dict[str, Any]) -> dict[str, Any]:
    import pyperf

    (benchmark,) = pyperf.BenchmarkSuite.loads(json.dumps(part))
    values = [float(value) for value in benchmark.get_values()]
    return {"says": JOBS[name].says, "unit": "second", "median": statistics.median(values), "mean": statistics.fmean(values),
            "stdev": statistics.stdev(values) if len(values) > 1 else 0.0, "values": values}


def _code(folder: Path) -> dict[str, Any]:
    """Which code this is. `commit` and `changed` are None for a folder that is not a git checkout itself."""
    def git(*args: str) -> str | None:
        try:
            done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=30,
                                  creationflags=NO_WINDOW)
        except OSError:
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    top, project = git("rev-parse", "--show-toplevel"), folder / "pyproject.toml"
    own = bool(top) and Path(top).resolve() == folder
    return {"folder": str(folder),
            "version": tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"] if project.is_file() else None,
            "commit": git("rev-parse", "HEAD") if own else None,
            "changed": bool(git("status", "--porcelain", "--", "evolvekit")) if own else None}


def attempts(failed: dict[str, str], say: Say) -> Callable[[str, Callable[[], Any]], Any]:
    """`attempt(name, do)`: what `do` answers, or None with the reason in `failed[name]` when it does not work."""
    def attempt(name: str, do: Callable[[], Any]) -> Any:
        try:
            return do()
        except (Failed, ValueError) as exc:
            failed[name] = str(exc)
            say(f"failed: {name}: {exc}")
            return None

    return attempt


def measure(code: Path, *, quick: bool = False, seeds: int = SEEDS, say: Say = lambda _line: None) -> dict[str, Any]:
    """The whole document (`docs/reference.md`) of the evolvekit in the folder `code`. What does not work is in its
    `failed`, by goal and job, and left out of its goal."""
    began, code = time.perf_counter(), code.resolve()
    failed: dict[str, str] = {}
    attempt = attempts(failed, say)
    say("easier to understand: the score of every function")
    scores = attempt("complexity", lambda: complexity.scores(code))
    with tempfile.TemporaryDirectory(prefix="evolvekit-quality-", ignore_cleanup_errors=True) as folder:
        workers = Workers(code, Path(folder).resolve())
        able = prepared(workers, attempt, failed, say)
        timed: dict[str, dict[str, Any]] = {}
        for name in able:  # one at a time, with nothing else running
            say(f"faster: {JOBS[name].says}")
            part = attempt(f"speed.{name}", lambda name=name: workers.timed(name, quick))
            if part is not None:
                timed[name] = part
        say("lighter and better results: every job's memory, and the search on problems with a known best answer")
        memory, problems = side_by_side(workers, able, attempt, seeds)
    return document(code, scores=scores, timed=timed, memory=memory, problems=problems, failed=failed, quick=quick,
                    seeds=seeds, took=time.perf_counter() - began)


def document(code: Path, *, scores: complexity.Scores | None, timed: dict[str, dict[str, Any]], memory: dict[str, Any],
             problems: dict[str, list[float]], failed: dict[str, str], quick: bool, seeds: int, took: float) -> dict[str, Any]:
    """What was found of the evolvekit in `code`, as the file holds it. `timed` is one pyperf file per job."""
    return {
        "format": FORMAT, "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "code": _code(code),
        "machine": {"system": platform.system(), "python": platform.python_version(), "cpus": os.cpu_count(),
                    "complexipy": version("complexipy"), "pyperf": version("pyperf")},
        "settings": {"quick": quick, "seeds": seeds}, "seconds": round(took, 1), "failed": failed,
        "complexity": None if scores is None else {**complexity.summary(scores), "scores": scores},
        "speed": {name: _speed(name, part) for name, part in timed.items()},
        "memory": memory,
        "results": _results(problems),
        "pyperf": _suite(list(timed.values())),
    }


def prepared(workers: Workers, attempt: Callable[..., Any], failed: dict[str, str], say: Say) -> list[str]:
    """The jobs that have what they work on."""
    able = []
    for part in ("engine", "app"):
        say(f"making the {part}'s made-up data")
        attempt(part, lambda part=part: workers.prepare(part))
        names = [name for name in JOBS if name.startswith(f"{part}.")]
        why = failed.pop(part, None)
        if why is None:
            able += names
        else:
            failed.update({f"{goal}.{name}": why for goal in ("speed", "memory") for name in names})
    return able


def side_by_side(workers: Workers, able: list[str], attempt: Callable[..., Any],
                 seeds: int) -> tuple[dict[str, Any], dict[str, list[float]]]:
    """What does not depend on how busy the machine is, a few processes at a time: the memory of every job, and
    evolvekit's search on the search-quality problems. The app's jobs take turns: they share one library, and a library
    home has one app at a time (Windows refuses to replace a file that another one has open)."""
    memory: dict[str, Any] = {}
    problems: dict[str, list[float]] = {}

    def remember(name: str) -> None:
        peak = attempt(f"memory.{name}", lambda: workers.answer(
            "memory", name, "--work", str(workers.work), python=("-X", "tracemalloc")))
        if peak is not None:
            memory[name] = {"says": JOBS[name].memory_of or JOBS[name].says, "unit": "byte", "peak": peak}

    def search(problem: str) -> None:
        found = attempt(f"results.{problem}", lambda: workers.answer("search", problem, "--seeds", str(seeds)))
        if found is not None:
            problems[problem] = found

    def in_turn(names: list[str]) -> None:
        for name in names:
            remember(name)

    apps = [name for name in able if name.startswith("app.")]
    with ThreadPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 1))) as pool:
        waiting = [pool.submit(in_turn, apps)]  # the longest first
        waiting += [pool.submit(remember, name) for name in reversed(able) if name not in apps]
        waiting += [pool.submit(search, problem) for problem in PROBLEMS]
        for one in waiting:
            one.result()
    return {name: memory[name] for name in JOBS if name in memory}, {name: problems[name] for name in PROBLEMS if name in problems}


def _results(problems: dict[str, list[float]]) -> dict[str, Any] | None:
    if not problems:
        return None
    found = {name: {"short_of_best": round(statistics.fmean(studies), 6), "best_gain": round(PROBLEMS[name].best_gain, 6),
                    "studies": studies} for name, studies in problems.items()}
    return {"unit": "percentage point", "short_of_best": round(statistics.fmean(p["short_of_best"] for p in found.values()), 6),
            "problems": found}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tasks.py quality", description=__doc__.splitlines()[0])
    parser.add_argument("folder", nargs="?", type=Path, default=ROOT, help="the checkout to measure (default: this one)")
    parser.add_argument("--out", type=Path, default=OUT, help="the JSON file to write (default: runs/quality.json)")
    parser.add_argument("--seeds", type=int, default=SEEDS, help=f"studies per search-quality problem (default {SEEDS})")
    parser.add_argument("--quick", action="store_true", help="every job once, to see that it works; not for comparing")
    args = parser.parse_args(argv)
    if args.seeds < 1:
        parser.error("--seeds must be at least 1")
    if not (args.folder / "evolvekit" / "__init__.py").is_file():
        print(f"error: {args.folder} is not a checkout of evolvekit: it has no evolvekit/__init__.py", file=sys.stderr)
        return 2
    document = measure(args.folder, quick=args.quick, seeds=1 if args.quick else args.seeds,
                       say=lambda line: print(line, file=sys.stderr, flush=True))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(words.text(document))
    print(f"\nwrote {args.out}")
    return 1 if document["failed"] else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Windows writes to a pipe in the system's code page: not all of what we say is in it
        stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
