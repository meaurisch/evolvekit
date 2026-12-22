"""The everyday jobs whose time and memory are measured, on made-up data, offline.

    engine.start         `evolvekit run` on a search that is already complete: it starts, reads it and has nothing to do
    engine.try           a study's search on an application that answers at once, divided by the combinations it tried
    engine.final_check   the final check of that study: its best against the starting point on the held-back cases
    app.start            `evolvekit app`, until it has served its page
    app.home_first       opening Home right after the app started: nothing has been read yet
    app.home             opening Home again
    app.study            opening the page of a finished study not opened before, after Home

The application of the engine's study (`instant/`) is a formula, but everything around it is real: a process per run, the
harness SDK in it, the event log, the cache. So the time of a try is evolvekit's own, its waiting included.

The app's library has `STUDIES` finished studies, copies of one of `tests/made_up_studies.py`. Opening a page is what the
page's script asks the server for (`static/js/pages/home.js`, `study.js`); drawing it in a browser is not measured.

This module runs in a worker (`worker.py`) with the evolvekit that is measured. A job is a function `(work, command)`
that gets ready and returns the job itself: a function that does it once and returns the seconds it took. `work` is the
folder with what `prepare_engine` and `prepare_app` made, `command` how evolvekit's command line is started.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import itertools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator
from unittest import mock

HERE = Path(__file__).resolve().parent
RUN = "measured"
STUDIES = 20
"""Studies in the app's library: many, for one person."""
CHECK_RUNS = 3
"""Runs per held-back case of the final check."""
SEARCH_SEED = 11
WAIT_S = 60.0
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

STUDY_PAGE = ("", "/harness", "/status", "/tries", "/results", "/combinations")
"""What the Study page asks for when it opens, after `/api/studies/<study>`."""

Once = Callable[[], float]


@dataclass(frozen=True)
class Job:
    says: str
    ready: Callable[[Path, list[str]], Once]
    processes: int
    """How the time is taken (pyperf): this many processes, one after another,"""
    values: int
    """each doing the job this many times,"""
    warmups: int = 1
    """after this many that do not count."""
    command: bool = False
    """The job is a command of its own, so the memory is that process's."""
    memory_of: str = ""
    """What its memory is the memory of, when that is not what `says` says."""


# -- what the jobs work on ----------------------------------------------------------


def _clear(work: Path, *names: str) -> None:
    """What an earlier try left half made is made again."""
    for name in names:
        shutil.rmtree(work / name, ignore_errors=True)


def prepare_engine(work: Path) -> None:
    """`work/finished`: a study whose search and final check are done; `work/new`: the same, compiled and not yet run."""
    from evolvekit.harness import compile as compiling, execute
    from evolvekit.harness.library import create_study
    from evolvekit.harness.sdk import SDK_PATH
    from evolvekit.harness.study import Study, save_study

    _clear(work, "instant", "finished", "new")
    harness, study = work / "instant", work / "finished"
    shutil.copytree(HERE / "instant", harness)
    shutil.copy(SDK_PATH, harness / "evk_harness.py")
    create_study(study, harness, "Measured")
    cases = {"training": ["cases/a1.json", "cases/a2.json"], "test": ["cases/b1.json", "cases/b2.json"]}
    for n, case in enumerate(itertools.chain(*cases.values())):
        (study / case).write_text(json.dumps({"size": 100 + 7 * n}), encoding="utf-8")
    save_study(Study.parse({
        "study": 1, "name": "Measured", "harness": {"id": "instant", "version": "1.0.0"},
        "application": {"path": sys.executable, "version": "1.0"}, "cases": cases,
        "vary": {"settings": {"depth": "tune", "rate": "tune", "careful": "tune"}}, "kpis": {"cost": {"from": "harness"}},
        "goal": {"levels": [{"kpi": "cost", "direction": "lower"}]},
        "limits": {"time_per_case_s": 5, "retries": 1, "runs_per_case": 1}, "budget": {"hours": 0.12, "ai": {"enabled": False}},
        "plan": {"auto": False, "rounds": 1, "children": 4, "workers": 1, "pin_cpus": [], "screening": False}, "step": 7,
    }), study)
    with mock.patch.object(compiling, "new_seed", lambda: SEARCH_SEED):  # the same combinations every time
        state = execute.run_study(study, RUN, log=lambda _line: None)
    if not (state.get("final") or {}).get("decision"):
        raise RuntimeError(f"the made-up study ended without a final check: {state.get('error') or state.get('final')}")
    shutil.copytree(study, work / "new")
    run = work / "new" / "runs" / RUN
    for path in run.iterdir():
        if path.is_dir():
            shutil.rmtree(path)
        elif path.name not in ("evolvekit.yaml", "study-run.json", "study.yaml", "plan.json"):
            path.unlink()
    shutil.rmtree(study / "runs" / RUN / "confirm")  # the check keeps the runs it did, and would not do them again


def prepare_app(work: Path) -> None:
    """`work/library`: a library home of `STUDIES` finished studies, the same ones every time: another search has more or
    fewer events, and pages that take up to 8 % longer to open."""
    from evolvekit.harness import compile as compiling

    sys.path.insert(0, str(HERE.parents[1] / "tests"))
    import made_up_studies

    _clear(work, "library")
    library = made_up_studies.Library(work / "library")
    try:
        with mock.patch.object(compiling, "new_seed", lambda: SEARCH_SEED):
            library.write(["use"])
    finally:
        library.close()
    for n in range(1, STUDIES):
        shutil.copytree(library.studies / "use", library.studies / f"use-{n}")


@contextlib.contextmanager
def _fresh(source: Path) -> Iterator[Path]:
    """A copy of a study to run on: every time starts from the same files."""
    with tempfile.TemporaryDirectory(prefix="quality-", ignore_cleanup_errors=True) as folder:
        yield Path(shutil.copytree(source, Path(folder) / "study"))


# -- the search engine --------------------------------------------------------------


def _run_arguments(study: Path) -> list[str]:
    run = study / "runs" / RUN
    return ["run", "--config", str(run / "evolvekit.yaml"), "--run-dir", str(run), "--quiet"]


def engine_start(work: Path, command: list[str]) -> Once:
    def once() -> float:
        with _fresh(work / "finished") as study:
            began = time.perf_counter()
            done = subprocess.run([*command, *_run_arguments(study)], capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=WAIT_S, creationflags=NO_WINDOW)
            took = time.perf_counter() - began
        if done.returncode:
            raise RuntimeError(f"evolvekit run ended with exit code {done.returncode}: {_last(done.stderr)}")
        return took

    return once


def engine_try(work: Path, _command: list[str]) -> Once:
    from evolvekit.cli import main

    def once() -> float:
        with _fresh(work / "new") as study:
            with contextlib.redirect_stdout(io.StringIO()) as said:
                began = time.perf_counter()
                code = main(_run_arguments(study))
                took = time.perf_counter() - began
            if code:
                raise RuntimeError(f"evolvekit run ended with exit code {code}: {_last(said.getvalue())}")
            return took / _combinations(study / "runs" / RUN)

    return once


def _combinations(run: Path) -> int:
    """The combinations that were really run: one rejected as a copy of another costs next to nothing."""
    events = (json.loads(line) for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines())
    return len({event["candidate_id"] for event in events if event["type"] == "eval_finished"})


def engine_final_check(work: Path, _command: list[str]) -> Once:
    from evolvekit.harness import execute

    def once() -> float:
        with _fresh(work / "finished") as study:
            began = time.perf_counter()
            state = execute.final_check(study, RUN, seeds=CHECK_RUNS, log=lambda _line: None)
            took = time.perf_counter() - began
        if not (state.get("final") or {}).get("decision"):
            raise RuntimeError(f"the final check gave no answer: {state.get('error') or state.get('final')}")
        return took

    return once


# -- the app ------------------------------------------------------------------------


def _get(port: int, path: str, token: str, method: str = "GET") -> bytes:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=WAIT_S)
    try:
        connection.request(method, path, headers={"X-Evolvekit-Token": token, "Origin": f"http://127.0.0.1:{port}"})
        answer = connection.getresponse()
        body = answer.read()
    finally:
        connection.close()
    if answer.status != 200:
        raise RuntimeError(f"{method} {path} answered {answer.status}: {body[:200].decode('utf-8', 'replace')}")
    return body


def app_start(work: Path, command: list[str]) -> Once:
    arguments = ["app", "--home", str(work / "library"), "--no-browser"]

    def once() -> float:
        with tempfile.TemporaryFile() as errors:
            began = time.perf_counter()
            app = subprocess.Popen([*command, *arguments], stdout=subprocess.PIPE, stderr=errors, text=True, encoding="utf-8",
                                   creationflags=NO_WINDOW)
            try:
                address = re.search(r"http://127\.0\.0\.1:(\d+)/\?token=(\S+)", app.stdout.readline())
                if address is None:
                    app.kill()
                    app.wait()
                    errors.seek(0)
                    raise RuntimeError(f"the app did not start: {_last(errors.read().decode('utf-8', 'replace'))}")
                port, token = int(address[1]), address[2]
                _get(port, "/", token)
                took = time.perf_counter() - began
                # The app can be gone before its answer is sent. That it ends is what counts, and the next line sees to that.
                with contextlib.suppress(OSError, http.client.HTTPException):
                    _get(port, "/api/shutdown", token, "POST")
                app.communicate(timeout=WAIT_S)
            finally:
                if app.poll() is None:
                    app.kill()
                    app.wait()
                app.stdout.close()
        return took

    return once


def _app(work: Path) -> Callable[[str], bytes]:
    """The app's server on the library, in this process: `get(path)`. It ends with the process."""
    from evolvekit.app.server import AppServer

    server = AppServer(work / "library", port=0)
    server.start()
    return lambda path: _get(server.port, path, server.token)


def _timed(get: Callable[[str], bytes], *paths: str) -> float:
    began = time.perf_counter()
    for path in paths:
        get(path)
    return time.perf_counter() - began


def app_home_first(work: Path, _command: list[str]) -> Once:
    get = _app(work)
    return lambda: _timed(get, "/api/home")


def app_home(work: Path, _command: list[str]) -> Once:
    get = _app(work)
    get("/api/home")
    return lambda: _timed(get, "/api/home")


def app_study(work: Path, _command: list[str]) -> Once:
    get = _app(work)
    get("/api/home")
    others = iter(range(1, STUDIES))  # each time another one: the server remembers a page it made

    def once() -> float:
        study = f"/api/studies/use-{next(others)}"
        return _timed(get, *(study + end for end in STUDY_PAGE))

    return once


def _last(text: str) -> str:
    return (text.strip().splitlines() or ["it said nothing"])[-1]


JOBS: dict[str, Job] = {
    "engine.start": Job("Search engine: starting up", engine_start, 3, 7, command=True),
    "engine.try": Job("Search engine: evolvekit's own time per combination tried", engine_try, 3, 3,
                      memory_of="Search engine: a small search, start to end"),
    "engine.final_check": Job("Search engine: the final check", engine_final_check, 3, 3),
    "app.start": Job("App: starting it", app_start, 3, 7, command=True),
    "app.home_first": Job(f"App: opening Home the first time, {STUDIES} studies", app_home_first, 9, 1, warmups=0),
    "app.home": Job(f"App: opening Home again, {STUDIES} studies", app_home, 4, 5),
    "app.study": Job("App: opening a study page", app_study, 4, 5),
}
