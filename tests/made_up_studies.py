"""A library of made-up studies in every state, to look at the app with and to test on.

    python tests/made_up_studies.py HOME                    write the whole library into the folder HOME
    python tests/made_up_studies.py HOME --only running     only these states (give --only again for more)
    python tests/made_up_studies.py HOME --minutes 120      the running studies live for two hours (30 minutes)
    python tests/made_up_studies.py HOME --keep-alive       ... until Ctrl+C
    python -m evolvekit app --home HOME                     look at it

HOME must not exist or be empty. The whole library takes under a minute (45 s on a busy laptop), and is the same every
time but for the moment it was made: every time in it is relative to now.

**The studies** are named by their state (`STATES`). Every one is a study of a made-up tour planner (a copy of the
demo harness with more settings, in HOME's own `harnesses/`): 12 cases to learn from and 5 held back, 6 tuned settings
(two whole numbers, two fractions, a choice and a switch, of the harness's 20), 4 measures and a guardrail, 18 hours,
3 runs at a time, 5 minutes a case.

    running      in round 6 of 14, three runs in flight, four failed runs
    quiet        nothing has finished for longer than usual (its runs may take 45 minutes, so that it stays quiet)
    silent       its process lives and has not reported for 14 minutes
    gone         its process died in round 6, five hours ago
    queued       waits for another study
    check        its final check is running
    use, keep    finished: 14 of 14 rounds, the time ran out in a round 15; the best of round 9 (`use`) or, in a search
                 of its own, of round 10 (`keep`), flat since; `keep` has an earlier run of the same study, finished,
                 that says use
    worse        finished: the search settled in round 11
    single       finished with one held-back case
    failed       ended with a long message of its own in round 5
    stopped      stopped by a person in round 7
    ai-running   with AI help, the changes of round 5 being written
    big          finished: 500 combinations of 20 settings
    levels       finished, with two goals in order of importance
    per-group    per kind of case: one kind answered (keep), one whose answer is held back (use), one searching
    code         finished, a study that changes code
    bakeoff      finished, three branches compared with no search

`code` and `bakeoff` are written without a repository: what needs one (a new run, a branch) does not work in them. A
kind of case is checked on two held-back cases, so `per-group` has 11 cases to learn from and 6 held back. Left out are
only files the app does not read: a run's `traces/`, its result cache, the candidates of finished rounds in `work/`, and
the output of the runs that worked.

**What is real in them**: the search is the engine's own (`Driver`) and the final check too (`execute._final_check`),
with the application's runs made up in this process instead of started (`engine`, `World`), so every file is in the
engine's own format and every decision is the app's own. Then the events are laid out on a clock as three workers
would have run them (`laid_out`), and a state is that run cut at a moment (`Run.write`). Added by hand: what a cut adds
(a stop, a crash), the AI's part, a diff instead of settings, and the bake-off's `job.json`.

`engine` replaces these parts of the engine while a run is made, so a change of them is a change here:
`evaluate.stages._execute_once` (the application), `_resolve_parameters` and `static_checks` (the settings of a
combination), `HostLoad` and `shlex.split` there, `evaluate.cache.EvalCache` (`key`, `load`, `store`),
`evaluate.fanout.ThreadPoolExecutor`, `events.EventLog.emit` and `ledger.Ledger.write_trace`. The check is made by
`harness.execute._final_check`, the bake-off's by `confirm`.

**The running states** read as running because a process holds their lock: one small child of this script per study
(`keep`), which beats, and goes on with the recorded run, a finished run every few seconds (`pace_s`), faster than its
own clock. It ends by itself after `--minutes`, or a moment after a file `stop` appears in HOME; with `--keep-alive` at
Ctrl+C. After that the study reads as `gone`: make the library again. Delete a library only when its children have ended.

**For tests**: `Library(home).write(states)` makes the library and `close()` ends its children; `documents(library)` are
the app's documents of every state in it, and the fixture `study_documents` (`conftest.py`) has them once per session.

A study of the library that is started (the app starts `queued` when nothing else runs) fails at once: the made-up
application only says its version.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import functools
import hashlib
import heapq
import json
import math
import os
import random
import shlex
import shutil
import signal
import socket
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from evolvekit.app import api, detach  # noqa: E402
from evolvekit.app.server import AppServer, Request  # noqa: E402
from evolvekit.candidate import Candidate  # noqa: E402
from evolvekit.config import load_config  # noqa: E402
from evolvekit.evaluate import cache as eval_cache, fanout, stages as eval_stages  # noqa: E402
from evolvekit.evaluate.types import StageOutcome  # noqa: E402
from evolvekit.events import HEARTBEAT_INTERVAL_S, EventLog, Heartbeat, _jsonable  # noqa: E402
from evolvekit.harness import execute, groups as kinds  # noqa: E402
from evolvekit.harness.compile import CONFIG, GROUP_UP, UP  # noqa: E402
from evolvekit.harness.compile import write_run as _write_run  # noqa: E402
from evolvekit.harness.library import copy_harness, create_study  # noqa: E402
from evolvekit.harness.manifest import load_harness  # noqa: E402
from evolvekit.harness.plan import Measured, Plan, converged, make_plan, replan, round_records  # noqa: E402
from evolvekit.harness.study import Study, save_study  # noqa: E402
from evolvekit.ledger import Ledger, _atomic_write, read_jsonl  # noqa: E402
from evolvekit.lock import RunLock, pid_alive, pid_started_at  # noqa: E402
from evolvekit.search.driver import Driver  # noqa: E402

STATES = ("running", "quiet", "silent", "gone", "queued", "check", "use", "keep", "worse", "single", "failed", "stopped",
          "ai-running", "big", "levels", "per-group", "code", "bakeoff")
LIVE = ("running", "quiet", "silent", "check", "ai-running", "per-group")
"""The states a child process keeps alive."""

KEEPERS = ".made-up"
"""HOME's folder of what the children go on with."""
DEAD_PID = 2 ** 22 + 7
"""No process has it: Windows counts its pids in fours."""
HOST = "PLANNING-07"
START = "g000-c0001"

TRAINING = ("depot-north-mon", "depot-north-fri", "city-centre-am", "city-centre-pm", "suburbs", "valley-farms",
            "harbour-and-islands-ferry-days", "ring-road-east", "ring-road-west-night-shift", "spa-towns", "x-mas-peak",
            "hospital-supplies-weekly")
HELD_BACK = ("depot-south-mon", "airport", "old-town-market-days", "coast-road-summer-timetable", "mountain-villages")
STOPS = dict(zip((*TRAINING, *HELD_BACK), (84, 92, 61, 66, 120, 48, 137, 73, 70, 35, 160, 58, 88, 52, 41, 110, 64)))
WORKERS = 3

TUNED = ("neighbours", "restart_after", "accept_worse", "init", "or_opt", "cooling")
MORE_SETTINGS: dict[str, dict[str, Any]] = {
    "cooling": {"type": "float", "low": 0.8, "high": 0.9999, "default": 0.99, "label": "Cooling per step"},
    "kick_strength": {"type": "int", "low": 1, "high": 12, "default": 3, "label": "Legs changed by a kick"},
    "kick_every": {"type": "int", "low": 50, "high": 5000, "default": 400, "log": True, "label": "Steps between kicks"},
    "pool_size": {"type": "int", "low": 2, "high": 64, "default": 12, "label": "Tours kept in the pool"},
    "elite_share": {"type": "float", "low": 0.05, "high": 0.6, "default": 0.2, "label": "Share of the pool kept as it is"},
    "tabu_length": {"type": "int", "low": 0, "high": 80, "default": 10, "label": "How long a move stays forbidden"},
    "segment_length": {"type": "int", "low": 2, "high": 9, "default": 3, "label": "Longest segment moved at once"},
    "distance_weight": {"type": "float", "low": 0.0, "high": 2.0, "default": 1.0, "label": "Weight of distance in the candidate list"},
    "angle_weight": {"type": "float", "low": 0.0, "high": 2.0, "default": 0.3, "label": "Weight of the angle at a stop"},
    "penalty_growth": {"type": "float", "low": 1.0, "high": 1.5, "default": 1.1, "label": "Growth of the penalty"},
    "penalty_decay": {"type": "float", "low": 0.5, "high": 1.0, "default": 0.9, "label": "Decay of the penalty"},
    "ruin_share": {"type": "float", "low": 0.01, "high": 0.5, "default": 0.1, "label": "Share of stops taken out and put back"},
    "repair": {"type": "choice", "choices": ["greedy", "regret", "random"], "default": "greedy", "label": "How stops are put back"},
    "merge": {"type": "bool", "default": True, "label": "Merge tours of the pool"},
    "two_level_list": {"type": "bool", "default": False, "label": "Two-level list"},
}


# ---------------------------------------------------------------------------
# the made-up application
# ---------------------------------------------------------------------------


def draw(*key: Any) -> random.Random:
    """A generator that is the same whenever it is asked about the same thing."""
    return random.Random("|".join(map(str, key)))


@dataclass
class World:
    """What the made-up application answers. The search is steered, so that its story is known: in the rounds of
    `steps` one combination (the round's first) is better than today by that many percent, and no other comes nearer
    than `behind` to the best so far; the rest is what its settings give, and noise. `faults` is what happens to the
    others, by round and place in it, and in the rounds of `lucky` many a quick look flatters."""

    name: str
    steps: dict[int, float]
    faults: dict[tuple[int, int], str] = field(default_factory=dict)
    lucky: tuple[int, ...] = ()
    held_back: tuple[float, ...] = ()
    """The best's gain on each held-back case, in percent, in the study's order."""
    by_case: dict[str, float] = field(default_factory=dict)
    """The same by the case's name, filled from `held_back` (`final_check`)."""
    leg: float = 0.0
    """How many percent shorter the best's longest leg is than its other gain says: a second goal's."""
    by_branch: dict[str, float] = field(default_factory=dict)
    """How much of `held_back` a branch of a bake-off gets."""
    full_s: float = 240.0
    behind: float = 0.35
    noise: float = 0.006
    seen: dict[int, list[str]] = field(default_factory=dict)

    def place(self, cid: str) -> tuple[int, int]:
        """The round and the place in it (of those that ran)."""
        number = int(cid[1:4])
        order = self.seen.setdefault(number, [])
        if cid not in order:
            order.append(cid)
        return number, order.index(cid)

    def cap(self, number: int) -> float:
        return max((pct for at, pct in self.steps.items() if at <= number), default=0.0)

    def worth(self, params: dict[str, Any]) -> float:
        """What the settings are worth, in percent: 0 for today's, a little more where they suit these tours."""
        x = (math.log(max(1.0, float(params.get("restart_after", 2000)))) - math.log(2000)) / 3.0
        y = (float(params.get("neighbours", 8)) - 8) / 10.0
        z = float(params.get("accept_worse", 0.0)) / 0.05
        return (2.4 * x - 1.6 * x * x + 2.4 * y - 1.9 * y * y + 3.4 * z - 4.0 * z * z
                + (1.2 if params.get("init") == "nearest" else 0.0) + (0.6 if params.get("or_opt") else 0.0))

    def gain(self, cid: str, stage: str, case: str, seed: int, params: dict[str, Any]) -> float:
        if cid == "baseline" or cid == START:
            return 0.0
        if seed >= 1000:  # the final check
            return self.by_case[case] * self.by_branch.get(cid, 1.0)
        number, place = self.place(cid)
        if place == 0 and number in self.steps:
            return self.steps[number] + (0.0 if stage == "full" else 0.8)  # it goes further
        if stage == "screen" and number in self.lucky and 1 <= place <= 6:
            return self.cap(number) + 1.1 + 0.1 * place
        return min(self.worth(params), self.cap(number) - self.behind - 0.1 * (place % 4))

    def run(self, cid: str, stage: Any, case: str, seed: int, attempt: int, params: dict[str, Any]) -> StageOutcome:
        chance = draw(self.name, cid, stage.id, case, seed)
        full = stage.id == "full"
        took = (self.full_s if full else 75.0) * chance.uniform(0.82, 1.15 if full else 0.99)
        fault = "" if cid == "baseline" or cid == START or seed >= 1000 else self.faults.get(self.place(cid), "")
        outcome = StageOutcome(stage_id=stage.id, ok=True, duration_s=round(took, 3))
        if fault == "retried" and not full and case == self._first(stage) and attempt == 0:
            fault = "error"
        if fault in ("time", "error", "memory"):
            outcome.ok = False
            outcome.failure = {"time": f"timeout after {stage.timeout:g}s", "error": "exit code 1",
                               "memory": "evaluator output contained no scalar KPI"}[fault]
            outcome.duration_s = stage.timeout if fault == "time" else round(took / 9, 3)
            outcome.stderr = {"time": "", "error": "Traceback (most recent call last):\n  File \"planner.py\", line 412, in relink\n"
                              "IndexError: list index out of range\n", "memory": "planner: out of memory in the pool of tours\n"}[fault]
            return outcome
        km = 9.5 * math.sqrt(STOPS.get(case, 60)) * (1.0 if full or seed >= 1000 else 1.03) * (
            1.0 + 0.1 * draw(case).random())
        gain = self.gain(cid, stage.id, case, seed, params)
        noise = self.noise
        if full and seed < 1000 and cid[0] == "g" and self.place(cid)[1] == 0 and int(cid[1:4]) in self.steps:
            noise /= 4  # a round's step is the step the story says
        length = km * (1.0 - gain / 100.0) * (1.0 + chance.gauss(0.0, noise))
        longest = (9.4 if fault == "rule" else 6.1) * (1.0 - (gain / 2 + (self.leg if gain else 0.0)) / 100.0) * (
            1.0 + chance.gauss(0.0, 0.01))
        outcome.kpis = {"tour_length": round(length, 4), "longest_leg": round(longest, 4),
                        "solver_length": round(length * 1.02, 4), "iterations": float(round(took * chance.uniform(900, 1100))),
                        "guardrail_violation": round(max(0.0, longest - 8.0), 4), "solve_s": round(took - 0.4, 3)}
        outcome.text_feedback = f"tour_length {length:.6g}; longest_leg {longest:.6g}"
        return outcome

    @staticmethod
    def _first(stage: Any) -> str:
        return str(stage.instance_names()[0])


def write_run(*args: Any, **kwargs: Any) -> Path:
    """The app's `write_run`, without the spread at the start of the search (`search.spread_rounds`).

    The studies made here are what the pages' tests count in: rounds, combinations, hours. They keep the
    search they were written with; the spread has its own tests (`test_spread_rounds`) and the benchmark."""
    run_dir = _write_run(*args, **kwargs)
    config = yaml.safe_load((run_dir / CONFIG).read_text(encoding="utf-8"))
    if config["search"].pop("spread_rounds", None) is not None:
        (run_dir / CONFIG).write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return run_dir


@contextlib.contextmanager
def engine(world: World) -> Iterator[None]:
    """The engine with `world` for its application: no run, no interpreter and no result cache is started or written,
    and no file is opened twice (the event log for each of a thousand events, the settings for each run), which is most
    of a search's time here."""
    logs: dict[Path, Any] = {}
    resolved: dict[str, dict[str, Any]] = {}
    sources: list[str] = []
    check_source = eval_stages.static_checks

    def emit(self: EventLog, type: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            self._seq = (self._seq or 0) + 1
            event = {"seq": self._seq, "ts": "", "session": self.session, "pid": os.getpid(), "type": type, **_jsonable(fields)}
            if self.path not in logs:
                self.run_dir.mkdir(parents=True, exist_ok=True)
                logs[self.path] = self.path.open("a", encoding="utf-8", newline="\n")
            logs[self.path].write(json_line(event))
            logs[self.path].flush()
            return event

    def execute_once(candidate_path: Path, stage: Any, *, seed: int, unit: Any = None, out_path: Path, **_: Any) -> StageOutcome:
        cid = candidate_path.name.split(".")[0]
        if "noise-check" in out_path.parts:  # the starting point again: the same runs would say it repeats itself
            seed += 500
        return world.run(cid, stage, unit.name, seed, unit.attempt, resolved[cid])

    def checks(source: str, problem: Any) -> Any:
        sources.append(source)
        return check_source(source, problem)

    def resolve(candidate_path: Path, timeout: float) -> tuple[Any, str | None]:
        module: dict[str, Any] = {}
        exec(compile(sources[-1], str(candidate_path), "exec"), module)  # noqa: S102 - the source just checked
        resolved[candidate_path.name.split(".")[0]] = module["configure"]()
        return dict(resolved[candidate_path.name.split(".")[0]]), None

    split = functools.lru_cache(maxsize=None)(shlex.split)
    load = mock.Mock()
    load.return_value.start.return_value.stop.return_value = 0.31
    load.return_value.stop.return_value = 0.31
    with (mock.patch.object(eval_stages, "_execute_once", execute_once),
          mock.patch.object(eval_stages, "static_checks", checks),
          mock.patch.object(eval_stages, "_resolve_parameters", resolve),
          mock.patch.object(eval_stages, "HostLoad", load),
          mock.patch.object(eval_stages.shlex, "split", lambda command, **more: list(split(command, **more))),
          mock.patch.object(EventLog, "emit", emit),
          mock.patch.object(Ledger, "write_trace", lambda self, *_, **__: None),
          mock.patch.object(eval_cache.EvalCache, "key", lambda self, **_: "none"),
          mock.patch.object(eval_cache.EvalCache, "load", lambda self, *_, **__: None),
          mock.patch.object(eval_cache.EvalCache, "store", lambda self, *_: None),
          # One run after another, in the order the engine hands them out: what `laid_out` reads.
          mock.patch.object(fanout, "ThreadPoolExecutor", lambda max_workers, **more: ThreadPoolExecutor(1, **more))):
        try:
            yield
        finally:
            for log in logs.values():
                log.close()


# ---------------------------------------------------------------------------
# a run on a clock
# ---------------------------------------------------------------------------


def _eval_key(event: dict[str, Any]) -> tuple[Any, ...]:
    return event.get("candidate_id"), event.get("stage"), event.get("instance"), event.get("seed")


def laid_out(events: list[dict[str, Any]], *, scale: float = 1.0, written_s: float = 0.02, noise_s: float = 0.0,
             workers: int = WORKERS) -> list[tuple[float, dict[str, Any]]]:
    """The events of one session (a search or a check, recorded one run after another) with the seconds they happen at
    when `workers` runs go at a time, in order. Each stage's runs are handed out as the engine does, a retry on the
    worker of the run it repeats; a run takes `scale` times what it says, writing a change `written_s`."""
    out: list[tuple[float, dict[str, Any]]] = []
    clock, began, bred_s = 0.0, 0.0, 0.0
    stage: dict[str, Any] | None = None
    free: list[tuple[float, int]] = []
    at = began_stage = 0.0
    held: dict[tuple[Any, ...], tuple[float, int]] = {}
    for event in events:
        event, kind = dict(event), event["type"]
        if kind == "stage_started":
            clock += 0.05
            stage, free, began_stage, held = event, [(clock, n) for n in range(workers)], clock, {}
            at = clock
        elif kind == "eval_started" and stage is not None:
            key = _eval_key(event)
            if event.get("attempt") and key in held:
                at, worker = held[key]
                free.remove((at, worker))
                heapq.heapify(free)
            else:
                at, worker = heapq.heappop(free)
                at += 0.1
            held[key] = (at, worker)
        elif kind == "eval_finished" and stage is not None:
            key = _eval_key(event)
            began_s, worker = held[key]
            event["duration_s"] = round(float(event["duration_s"]) * (scale if event["ok"] else 1.0), 3)
            at = began_s + event["duration_s"]
            held[key] = (at, worker)
            heapq.heappush(free, (at, worker))
        elif kind == "stage_finished":
            clock = max(when for when, _ in free) + 0.05
            if event.get("duration_s") is not None:
                event["duration_s"] = round(clock - began_stage, 3)
            stage = None
        elif kind == "generation_started":
            clock += 0.1
            began, bred_s = clock, 0.0
        elif kind == "candidate_bred":
            clock += written_s
            bred_s += written_s
        elif kind == "noise_checked":
            clock += noise_s
        elif kind == "generation_finished":
            clock += 0.1
            event["duration_s"] = round(clock - began, 3)
            if event["generation"] >= 1:
                event["breed_s"] = round(bred_s, 3)
        out.append((at if stage is not None else clock, event))
    return [pair for _, pair in sorted(enumerate(out), key=lambda item: (item[1][0], item[0]))]


@dataclass
class Tape:
    """One whole search, as the engine wrote it, and when."""

    plan: Plan
    folder: str
    """The folder it ran in, named in its events."""
    raw: list[dict[str, Any]]
    rows: list[dict[str, Any]]
    archives: dict[int, str]
    work: dict[str, bytes]
    events: list[tuple[float, dict[str, Any]]] = field(default_factory=list)

    def on_clock(self, **how: Any) -> "Tape":
        """The same search on another clock (`laid_out`)."""
        return replace(self, events=laid_out(self.raw, **how))

    def ends(self, number: int) -> float:
        """When round `number` ended."""
        return next(t for t, e in self.events if e["type"] == "generation_finished" and e["generation"] == number)

    def starts(self, number: int) -> float:
        return next(t for t, e in self.events if e["type"] == "generation_started" and e["generation"] == number)

    def stage(self, number: int, name: str) -> tuple[float, float]:
        """When the stage `name` of round `number` started and ended."""
        began = next(t for t, e in self.events if e["type"] == "stage_started" and e["stage"] == name and t >= self.starts(number))
        return began, next(t for t, e in self.events if e["type"] == "stage_finished" and t > began)

    def moment(self, number: int, name: str, share: float, after_s: float) -> float:
        """A moment `after_s` seconds after a run finished, about `share` of the way through a round's stage."""
        began, ended = self.stage(number, name)
        near = began + share * (ended - began)
        done = [t for t, e in self.events if e["type"] == "eval_finished" and began < t < ended]
        gaps = [(abs(t - near), t) for t, after in zip(done, done[1:]) if after - t > after_s + 5]
        return min(gaps)[1] + after_s

    def finished(self, until: float) -> int:
        """The last round that had ended by `until`."""
        return max((e["generation"] for t, e in self.events if t <= until and e["type"] == "generation_finished"), default=0)

    def plan_at(self, until: float, plan: Plan | None = None) -> dict[str, Any]:
        """The plan as `job.json` keeps it: planned again after the last finished round."""
        plan = plan or self.plan
        done = [(t, e) for t, e in self.events if t <= until and e["type"] == "generation_finished"]
        if not done:
            return plan.to_json()
        records = tuple(round_records([e for _, e in done]))
        return replan(plan, Measured(records, used_s=done[-1][0])).to_json()


def cut_rounds(world: World, study: Study, plan: Plan, root: Path, rounds: int, plain: bool = False) -> Tape:
    """The engine's own search of `study` in the scratch study folder `root`, `rounds` rounds of it; a `plain` one
    leaves out what takes the search itself long with many combinations and settings."""
    save_study(study, root)
    run_dir = write_run(study, load_harness(root / "harness"), plan, root, "tape")
    if plain:
        config = yaml.safe_load((run_dir / CONFIG).read_text(encoding="utf-8"))
        config["search"]["operators"].pop("param_tpe")
        config["search"]["novelty"]["near"] = {"method": "off"}
        (run_dir / CONFIG).write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return _searched(world, plan, run_dir, rounds)


def _searched(world: World, plan: Plan, run_dir: Path, rounds: int) -> Tape:
    archives: dict[int, str] = {}

    def on_round(number: int) -> str | None:
        archives[number] = (run_dir / "archive.json").read_text(encoding="utf-8")
        return "enough" if number >= rounds else None

    with engine(world):
        Driver(load_config(run_dir / CONFIG), run_dir=run_dir, log=lambda _line: None, on_round=on_round).run()
    events, rows = list(read_jsonl(run_dir / "events.jsonl")), list(read_jsonl(run_dir / "runs.jsonl"))
    while events[-1]["type"] in ("run_finished", "log"):
        events.pop()  # how it ended is the state's own
    started = next(e for e in events if e["type"] == "run_started")
    started.update(host=HOST, cpus=8)
    work = run_dir / "work"
    tape = Tape(plan, str(run_dir), events, rows, archives,
                {p.name: p.read_bytes() for p in work.glob("*.json")})
    return tape.on_clock(noise_s=2 * world.full_s)


def json_line(value: Any) -> str:
    return json.dumps(value) + "\n"


def unstamped(event: dict[str, Any]) -> dict[str, Any]:
    """What an event says, without what its session and its moment put on it."""
    return {k: v for k, v in event.items() if k not in ("seq", "ts", "session", "pid")}


def iso(moment: datetime, timespec: str = "seconds") -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec=timespec)


def session_of(*key: Any) -> str:
    return hashlib.sha1("|".join(map(str, key)).encode("utf-8")).hexdigest()[:8]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8", newline="\n")


class Run:
    """One run of a study being written: its folder, when it began, and its events so far."""

    def __init__(self, run_dir: Path, began: datetime, *, tape: Tape | None = None, pid: int = DEAD_PID) -> None:
        self.run_dir, self.began, self.tape, self.pid = run_dir, began, tape, pid
        self.session = session_of(run_dir.parents[1].name, "search")
        self.check_session = session_of(run_dir.parents[1].name, run_dir.name if run_dir.parent.name == "groups" else "", "check")
        self.said: list[str] = []

    def at(self, seconds: float) -> datetime:
        return self.began + timedelta(seconds=seconds)

    def moved(self, text: str) -> str:
        """A line that names the scratch folder, naming this run's."""
        if self.tape is None:
            return text
        return text.replace(json.dumps(self.tape.folder)[1:-1], json.dumps(str(self.run_dir))[1:-1])

    def lines(self, events: list[tuple[float, dict[str, Any]]], session: str, first: int = 1) -> list[str]:
        out = []
        for seq, (seconds, event) in enumerate(events, start=first):
            out.append(self.moved(json_line({"seq": seq, "ts": iso(self.at(seconds), "milliseconds"), "session": session,
                                             "pid": self.pid, **unstamped(event)})))
            if event["type"] == "log":
                self.said.append(str(event["message"]))
        return out

    def row(self, row: dict[str, Any], bred: dict[str, float]) -> str:
        return self.moved(json_line({**row, "created_at": iso(self.at(bred.get(row["id"], 0.0)))}))

    def write(self, until: float, ending: list[tuple[float, dict[str, Any]]] = ()) -> None:
        """The search up to `until` seconds, as the engine's files stand then, and `ending`: what it says last."""
        tape, run_dir = self.tape, self.run_dir
        assert tape is not None
        (run_dir / "work" / "candidates").mkdir(parents=True, exist_ok=True)
        (run_dir / "work" / "stage_out").mkdir(parents=True, exist_ok=True)
        events = [pair for pair in tape.events if pair[0] <= until]
        self.said = []
        (run_dir / "events.jsonl").write_text("".join(self.lines([*events, *ending], self.session)), encoding="utf-8", newline="\n")
        bred = {e["candidate_id"]: t for t, e in events if e["type"] == "candidate_bred"}
        last = tape.finished(until)
        closed = any(e["type"] == "generation_finished" for _, e in events)
        rows = [r for r in tape.rows if closed and r["generation"] <= last]
        (run_dir / "runs.jsonl").write_text("".join(self.row(r, bred) for r in rows), encoding="utf-8", newline="\n")
        (run_dir / "archive.json").write_text(tape.archives.get(max(1, last), "{}"), encoding="utf-8", newline="\n")
        for name, body in tape.work.items():
            (run_dir / "work" / name).write_bytes(body)
        begun = {e["candidate_id"] for _, e in events if e["type"] == "eval_started"}
        for row in tape.rows[len(rows):]:  # of the round in progress: no row says yet what they set
            if row["id"] in begun and row["params"]:
                write_json(run_dir / "work" / "candidates" / f"{row['id']}.params.json", row["params"])
        for _, event in events:
            if event["type"] == "eval_finished" and not event["ok"]:
                for key, said in (("stdout_log", event.get("stdout_tail")), ("stderr_log", event.get("stderr_tail"))):
                    path = run_dir / str(event[key])
                    path.write_text(said or "", encoding="utf-8", newline="\n")
        started = [e["generation"] for _, e in events if e["type"] == "generation_started"]
        bred_now = [cid for cid in bred if started and int(cid[1:4]) == started[-1]]
        if started and started[-1] > last and len(bred_now) == sum(1 for r in tape.rows if r["generation"] == started[-1]):
            self._pending(started[-1], bred)
        (run_dir / "job.log").write_text("".join(f"{line}\n" for line in self.said), encoding="utf-8", newline="\n")

    def _pending(self, number: int, bred: dict[str, float]) -> None:
        """The children of the round in progress, as the engine keeps them until the round is recorded."""
        assert self.tape is not None
        keys = ("id", "generation", "block", "operator", "model", "provider", "parent_id", "role", "rejected",
                "reject_reason", "novelty", "twin_id")
        children = [Candidate(source="", created_at=iso(self.at(bred[r["id"]])), **{k: r[k] for k in keys}).to_record()
                    for r in self.tape.rows if r["generation"] == number]
        write_json(self.run_dir / "pending.json", {"generation": number, "children": children})

    def launch(self, *extra: str) -> None:
        root = self.run_dir.parents[1 if self.run_dir.parent.name == "runs" else 3]
        write_json(self.run_dir / "launch.json", {
            "pid": self.pid, "started_at": iso(self.began), "host": socket.gethostname(),
            "argv": ["-m", "evolvekit.app.job", str(root), self.run_dir.name, *extra], "launch": 1})

    def job(self, phase: str, study: Study, plan: dict[str, Any], *, at: float, **more: Any) -> None:
        ended = {"finished_at": iso(self.at(at))} if phase in ("done", "stopped", "failed") else {}
        write_json(self.run_dir / "job.json", {
            "phase": phase, "pid": self.pid, "started_at": iso(self.began), "run_id": self.run_dir.name, "study": study.name,
            "plan": plan, "updated_at": iso(self.at(at)), **more, **ended})

    def beat(self, seconds: float, *, folder: Path | None = None, session: str | None = None, **state: Any) -> None:
        write_json((folder or self.run_dir) / "heartbeat.json", {
            "ts": iso(self.at(seconds), "milliseconds"), "pid": self.pid, "session": session or self.session,
            "interval_s": HEARTBEAT_INTERVAL_S, "beats": int(seconds / HEARTBEAT_INTERVAL_S) + 1, **state})

    def lock(self, folder: Path | None = None) -> None:
        """A lock nobody holds any more."""
        write_json((folder or self.run_dir) / ".lock", {"pid": self.pid, "host": socket.gethostname(), "started": iso(self.began)})

    def in_flight(self, until: float) -> list[tuple[float, dict[str, Any]]]:
        """The runs going at `until`, as their `eval_started` says."""
        assert self.tape is not None
        going: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
        for t, event in self.tape.events:
            if t <= until and event["type"] == "eval_started":
                going[_eval_key(event)] = (t, event)
            elif t <= until and event["type"] == "eval_finished":
                going.pop(_eval_key(event), None)
        return list(going.values())

    def called_off(self, until: float) -> list[tuple[float, dict[str, Any]]]:
        """What the engine writes of the runs it stops with the run, and of the round they were in."""
        out, number = [], self.tape.finished(until) + 1
        for began, event in self.in_flight(until):
            out.append((until + 1.2, {**event, "type": "eval_finished", "ok": False, "duration_s": round(until + 1.2 - began, 3),
                                      "kpis": {}, "vector_kpis": {}, "argv": [], "stdout_log": "", "stderr_log": "",
                                      "cached": False, "host_busy": 0.3, "abandoned": True, "stderr_tail": "", "stdout_tail": "",
                                      "failure": "called off: the run was stopped while this ran"}))
        stage = next(e for t, e in reversed(self.tape.events) if t <= until and e["type"] == "stage_started")
        out.append((until + 1.3, {"type": "stage_finished", "stage": stage["stage"], "private": False,
                                  "candidates": len(stage["candidates"]), "failed": 0, "raced_out": 0,
                                  "abandoned": len(stage["candidates"]), "duration_s": None}))
        return [*out, (until + 1.4, {"type": "log", "message": f"gen {number:<2} cut short. Its children stay in pending.json: "
                                     "the resumed run finishes this generation first"})]

    def run_finished(self, seconds: float, reason: str) -> tuple[float, dict[str, Any]]:
        last = self.tape.finished(seconds)
        done = next(e for t, e in reversed(self.tape.events) if e["type"] == "generation_finished" and e["generation"] <= last)
        rows = [r for r in self.tape.rows if r["generation"] <= last]
        return seconds, {"type": "run_finished", "stop_reason": reason, "generations": last, "candidates": len(rows),
                         "seed_score": rows[0]["score"], "best_id": done["best_id"], "best_score": done["best_fitness"],
                         "best_fitness": done["best_fitness"]}


# ---------------------------------------------------------------------------
# the library
# ---------------------------------------------------------------------------


class Library:
    """The library being written into `home`: its harness, its tapes (each made once), and a writer per state."""

    def __init__(self, home: Path, *, now: datetime | None = None, minutes: float | None = 30.0, pace_s: float = 4.0) -> None:
        self.home, self.minutes, self.pace_s = Path(home).resolve(), minutes, pace_s
        if self.home.exists() and any(self.home.iterdir()):
            raise SystemExit(f"{self.home}: the folder must be new or empty")
        self.now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
        self.studies = self.home / "studies"
        self.scratch = self.home / KEEPERS / "scratch"
        self.studies.mkdir(parents=True)
        self.harness = self._harness()
        self.app = self.home / "application" / "planner.py"
        self.app.parent.mkdir()
        self.app.write_text("import sys\nif '--version' in sys.argv:\n    print('cli-solver 1.0')\nelse:\n"
                            "    sys.exit('the planner of the made-up studies solves nothing')\n", encoding="utf-8", newline="\n")
        self._tapes: dict[str, Tape] = {}
        self.runs: dict[str, str] = {}
        """state -> the run the state is about."""
        self.children: dict[int, datetime | None] = {}
        """The pid of every process of the children, and when it started: what says later that it is still that one."""

    def write(self, states: list[str]) -> None:
        for state in states:
            getattr(self, "_" + state.replace("-", "_"))()
        shutil.rmtree(self.scratch, ignore_errors=True)
        try:
            self._keep_alive()
        except BaseException:
            self.close()
            raise

    # -- what every study has ------------------------------------------------

    def _harness(self) -> Path:
        """The demo harness with more settings, installed in the library: what the made-up studies are studies on."""
        target = self.home / "harnesses" / "tour-planner"
        target.parent.mkdir()
        copy_harness(ROOT / "harnesses" / "demo-tour", target)
        raw = yaml.safe_load((target / "harness.yaml").read_text(encoding="utf-8"))
        raw.update(id="tour-planner", version="2.3.0", title="Tour planner (made up)",
                   summary="A made-up tour planner, for studies to look at. Nothing is ever solved.",
                   time_limit={"accepts": True, "default_s": 300, "min_s": 0.5})
        raw["application"].update(label="The made-up planner (planner.py)", help="It comes with the made-up studies.")
        raw["code"].update(label="The planner's source", repo=str(self.home / "application"), open=["planner.py"],
                           app="{tree}/planner.py")
        for name, spec in MORE_SETTINGS.items():
            raw["settings"][name] = {"group": "More", "help": f"{spec['label']}.", "explain": f"{spec['label']}.", **spec}
        raw["defaults"].update(time_per_case_s=300, budget_hours=18)
        (target / "harness.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
        return target

    def a_study(self, folder: Path, name: str, *, test: tuple[str, ...] = HELD_BACK, training: tuple[str, ...] = TRAINING,
                tuned: tuple[str, ...] = TUNED, time_s: float = 300, hours: float = 18, plan: dict[str, Any] | None = None,
                goals: tuple[dict[str, Any], ...] = ({"kpi": "tour_length", "direction": "lower"},), ai: bool = False,
                guardrail: bool = True, per_group: bool = False, code: dict[str, Any] | None = None) -> Study:
        """A study folder of the library, with its cases, its preview and its study.yaml."""
        create_study(folder, self.harness, name, "tune")
        for case in (*training, *test):
            spec = {"name": case, "seed": 1000 + STOPS[case], "cities": STOPS[case]}
            (folder / "cases" / f"{case}.json").write_text(json.dumps(spec), encoding="utf-8")
        inspected = {}
        for path in sorted((folder / "cases").glob("*.json")):
            stat, stops = path.stat(), STOPS[path.stem]
            inspected[path.name] = {"stamp": [stat.st_size, stat.st_mtime_ns, str(self.app)],
                                    "result": {"ok": True, "summary": f"{stops} stops", "tables": {"stops": stops}}}
        write_json(folder / "cases" / ".inspected.json", inspected)
        vary = {"code": code} if code else {"settings": dict.fromkeys(tuned, "tune")}
        document = {
            "study": 1, "name": name, "harness": {"id": "tour-planner", "version": "2.3.0"}, "template": "tune",
            "application": {"path": str(self.app), "version": "1.0"},
            "cases": {"training": [f"cases/{c}.json" for c in training], "test": [f"cases/{c}.json" for c in test]},
            "vary": vary, "kpis": {k: {"from": "harness"} for k in ("tour_length", "longest_leg", "solver_length", "iterations")},
            "goal": {"levels": list(goals)}, "guardrails": [{"kpi": "longest_leg", "max": 8.0}] if guardrail else [],
            "limits": {"time_per_case_s": time_s, "retries": 1, "runs_per_case": 1},
            "budget": {"hours": hours, "ai": {"enabled": ai, "max_usd": 1.5}},
            "plan": plan or {"auto": True, "workers": WORKERS}, "step": 7}
        if per_group:
            document["per_group"] = True
        study = Study.parse(document)
        save_study(study, folder)
        write_json(folder / "preview" / "preview.json", {
            "case": study.training[0], "time_limit_s": time_s, "wall_s": time_s + 0.4, "exit_code": 0, "ok": True, "error": None,
            "values": {}, "kpis": {"tour_length": 90.1, "longest_leg": 6.1}, "overhead_s": 0.4, "finished_at": iso(self.now)})
        return study

    @staticmethod
    def a_plan(study: Study, *, hours: float | None = None, time_s: float | None = None) -> Plan:
        """The plan the app makes for the study, three runs at a time, whatever this computer has."""
        overrides = {k: v for k, v in study.plan.items() if k != "auto"}
        time_s = float(time_s or study.limits.time_per_case_s)
        return make_plan(training=len(study.training), test=len(study.test), runs_per_case=1, time_limit_s=time_s,
                         hours=float(hours or study.budget.hours), overhead_s=0.4, measured_s=time_s + 0.4,
                         overrides={**overrides, "workers": WORKERS, "pin_cpus": []})

    def tape(self, name: str) -> Tape:
        if name not in self._tapes:
            self._tapes[name] = getattr(self, f"_tape_{name}")()
        return self._tapes[name]

    FAULTS = {(2, 5): "time", (3, 6): "error", (4, 7): "rule", (5, 4): "rule", (7, 5): "retried", (8, 3): "error",
              (9, 6): "memory", (10, 4): "time", (11, 5): "rule", (12, 7): "memory", (13, 3): "error"}
    STEPS = {1: 0.9, 2: 1.6, 4: 2.4, 6: 3.1, 9: 3.8}

    def _tape_main(self) -> Tape:
        """The search most states are cut from: fourteen rounds and a fifteenth, the best in the ninth."""
        root = self.scratch / "main"
        study = self.a_study(root, "main", plan={"auto": False, "rounds": 14, "workers": WORKERS})
        world = World("main", self.STEPS, self.FAULTS, lucky=(5, 12))
        tape = cut_rounds(world, study, self.a_plan(study), root, 15)
        return self._in_time(tape, world)

    def _tape_keep(self) -> Tape:
        """Another search of as many rounds, that `keep` is cut from: another best, in the tenth round, and other faults."""
        root = self.scratch / "keep"
        study = self.a_study(root, "keep", plan={"auto": False, "rounds": 14, "workers": WORKERS})
        world = World("keep", {1: 0.6, 3: 1.3, 5: 1.9, 7: 2.5, 10: 3.2},
                      {(1, 4): "error", (2, 6): "rule", (3, 3): "time", (4, 5): "memory", (6, 4): "time", (7, 6): "rule", (8, 5): "retried",
                       (9, 3): "error", (10, 7): "time", (11, 4): "rule", (12, 3): "time", (13, 6): "error", (14, 5): "memory"},
                      lucky=(6, 13), behind=0.5)
        return self._in_time(cut_rounds(world, study, self.a_plan(study), root, 15), world)

    @staticmethod
    def _in_time(tape: Tape, world: World) -> Tape:
        """The search at the speed at which the planned time ends it 90 seconds into its fifteenth round."""
        scale = 1.0
        for _ in range(3):  # not every length is scaled (a run out of time, the starting point again): nearer each time
            scale *= (tape.plan.search_s - 90.0) / tape.stage(15, "screen")[0]
            tape = tape.on_clock(noise_s=2 * world.full_s, scale=scale)
        return tape

    def _tape_settled(self) -> Tape:
        root = self.scratch / "settled"
        study = self.a_study(root, "settled")
        world = World("settled", {1: 0.8, 3: 1.7, 6: 2.6}, {(2, 4): "time", (5, 6): "error", (6, 5): "rule", (9, 3): "time"}, lucky=(8,))
        tape = cut_rounds(world, study, self.a_plan(study), root, 11)
        return tape.on_clock(noise_s=2 * world.full_s, scale=0.76)

    def _tape_big(self) -> Tape:
        root = self.scratch / "big"
        study = self._big_study(root)
        world = World("big", {1: 0.6, 2: 1.0, 5: 1.6, 9: 2.2, 14: 2.8, 20: 3.4, 31: 4.0},
                      {(n, 3 + n % 5): kind for n, kind in zip(range(2, 50, 2), ("time", "error", "rule", "memory", "retried") * 5)},
                      lucky=(7, 18, 26, 40))
        return cut_rounds(world, study, self.a_plan(study), root, 50, plain=True)

    def _tape_levels(self) -> Tape:
        root = self.scratch / "levels"
        study = self._levels_study(root)
        world = World("levels", {1: 0.1, 3: 0.2, 5: 0.3}, {(2, 4): "time", (4, 3): "error"}, leg=4.0, behind=0.05)
        return cut_rounds(world, study, self.a_plan(study), root, 8)

    # -- a run of a study ------------------------------------------------------

    def begin(self, state: str, study: Study, plan: Plan, began: datetime, tape: Tape | None,
              models: dict[str, Any] | None = None) -> Run:
        """The run's folder with what the app compiles into it."""
        root = self.studies / state
        run_id = began.astimezone().strftime("%Y%m%d-%H%M%S")
        run_dir = write_run(study, load_harness(root / "harness"), plan, root, run_id, models=models)
        self.runs[state] = run_id
        return Run(run_dir, began, tape=tape)

    def final_check(self, run: Run, study: Study, plan: Plan, held_back: tuple[float, ...], *, at: float, search: dict[str, Any],
                    up: str = UP, name: str = "", **world: Any) -> tuple[dict[str, Any], list[tuple[float, dict[str, Any]]]]:
        """The engine's own final check of the search in `run`'s folder, from `at` seconds on: `job.json` as it leaves
        it, and its events, laid out. The time of the study is over, so it reads its answer once."""
        application = World(name or run.run_dir.parents[1].name, {}, held_back=held_back, **world)
        application.by_case = {Path(case).stem: pct for case, pct in zip(study.test, held_back)}
        job = execute.Job(run.run_dir, run_id=run.run_dir.name, study=study.name, plan=plan.to_json())
        job.state.update(search=search, started_at=iso(self.now - timedelta(hours=study.budget.hours + 24)))
        with engine(application):
            execute._final_check(study, plan, load_config(run.run_dir / CONFIG), run.run_dir, job, run.said.append, up=up)
        check = run.run_dir / "confirm" / "final"
        laid = [(at + t, e) for t, e in laid_out(list(read_jsonl(check / "events.jsonl")), workers=plan.workers)]
        laid = [*laid[:-1], (laid[-1][0] + 0.3, laid[-1][1])]  # the end, once every run is in
        self._write_check(run, laid)
        shutil.rmtree(check / "work" / "cache", ignore_errors=True)
        return job.state, laid

    @staticmethod
    def _write_check(run: Run, events: list[tuple[float, dict[str, Any]]]) -> None:
        check, session = run.run_dir / "confirm" / "final", run.check_session
        (check / "events.jsonl").write_text("".join(run.lines(events, session)), encoding="utf-8", newline="\n")
        run.beat(events[-1][0], folder=check, session=session, phase="finished")

    @staticmethod
    def search_of(run: Run, until: float, reason: str, **more: Any) -> dict[str, Any]:
        ended = run.run_finished(until, reason)[1]
        return {"stop_reason": reason, "generations": ended["generations"], "best_id": ended["best_id"], "aborted": False, **more}

    def finished(self, state: str, study: Study, plan: Plan, tape: Tape, held_back: tuple[float, ...], *, hours_ago: float,
                 rounds: int = 14, cut_s: float | None = None, reason: str = "", search: dict[str, Any] | None = None,
                 **world: Any) -> Run:
        """A run whose search ended -- after `rounds`, or cut by its time at `cut_s` -- and whose final check answered."""
        until = cut_s if cut_s is not None else tape.ends(rounds) + 0.05
        took = until + 2 + plan.final_check_s * 0.9
        run = self.begin(state, study, plan, self.now - timedelta(hours=hours_ago, seconds=took), tape)
        ending = run.called_off(until) if cut_s is not None else []
        ended = until + (1.6 if cut_s is not None else 0.2)
        run.write(until, [*ending, run.run_finished(ended, reason)])
        run.beat(ended, phase="finished", generation=tape.finished(until), candidate_id=None, stage="full")
        said = self.search_of(run, until, reason, **(search or {}))
        job, events = self.final_check(run, study, plan, held_back, at=ended + 0.3, search=said, **world)
        run.launch()
        more = {k: job[k] for k in ("search", "check", "final") if k in job}
        run.job("done", study, tape.plan_at(until, plan), at=events[-1][0], **more)
        run.said.append("job.json: done")
        (run.run_dir / "job.log").write_text("".join(f"{line}\n" for line in run.said), encoding="utf-8", newline="\n")
        return run

    @staticmethod
    def out_of_time(plan: Plan) -> str:
        return f"time limit reached: {plan.search_s / 3600:.2f} h of active run time, evaluate.budget.max_hours {plan.max_hours:.4f}"

    # -- the states --------------------------------------------------------------

    def _main_study(self, state: str, name: str, **how: Any) -> tuple[Study, Plan]:
        study = self.a_study(self.studies / state, name, **how)
        return study, self.a_plan(study)

    def _live(self, state: str, name: str, until: float, tape: Tape, *, plan: Plan | None = None, silent_s: float = 0.0,
              study: Study | None = None, beat: dict[str, Any] | None = None, models: dict[str, Any] | None = None) -> Run:
        """A search that is going, `until` seconds after it began (and `silent_s` later than anybody heard of it)."""
        if study is None:
            study, made = self._main_study(state, name)
            plan = plan or made
        assert plan is not None
        run = self.begin(state, study, plan, self.now - timedelta(seconds=until + silent_s), tape, models)
        run.write(until)
        run.launch()
        run.job("search", study, tape.plan_at(until, plan), at=tape.ends(tape.finished(until)))
        run.beat(until, **(beat or {"phase": "evaluating", "generation": tape.finished(until) + 1, "candidate_id": None, "stage": "full"}))
        return run

    def _running(self) -> None:
        tape = self.tape("main")
        until = tape.moment(6, "full", 0.55, 40.0)
        run = self._live("running", "Delivery tours, spring timetable", until, tape)
        self._goes_on("running", run, self._rest(run, until))

    def _quiet(self) -> None:
        tape = self.tape("main")
        until = tape.moment(6, "full", 0.5, 20.0)
        study = self.a_study(self.studies / "quiet", "Night tours", time_s=2700)
        plan = self.a_plan(study, time_s=300)
        slow = replace(tape, events=[(t, {**e, "timeout_s": 2700 * 1.5 + 30} if "timeout_s" in e else e) for t, e in tape.events])
        run = self._live("quiet", "", until, slow, study=study, plan=plan, silent_s=14 * 60.0)
        self._goes_on("quiet", run, [])

    def _silent(self) -> None:
        tape = self.tape("main")
        run = self._live("silent", "Parcel rounds", tape.moment(6, "full", 0.4, 30.0), tape, silent_s=14 * 60.0)
        self._goes_on("silent", run, [], beats=False)

    def _gone(self) -> None:
        tape = self.tape("main")
        run = self._live("gone", "Weekend service", tape.moment(6, "full", 0.3, 30.0), tape, silent_s=5 * 3600.0)
        run.lock()

    def _queued(self) -> None:
        self.a_study(self.studies / "queued", "Autumn tours with two depots")
        self.runs["queued"] = (self.now - timedelta(minutes=12)).astimezone().strftime("%Y%m%d-%H%M%S")
        write_json(self.studies / "queued" / "runs" / self.runs["queued"] / "queued.json",
                   {"queued_at": iso(self.now - timedelta(minutes=12))})

    def _check(self) -> None:
        """Cut 40 % of the way through the final check: no answer is written yet."""
        tape = self.tape("main")
        study, plan = self._main_study("check", "Tours of the northern depots", plan={"auto": False, "rounds": 14, "workers": WORKERS})
        until, reason = plan.search_s, self.out_of_time(plan)
        run = self.begin("check", study, plan, self.now, tape)  # when it began is known once the check is laid out
        run.write(until, [*run.called_off(until), run.run_finished(until + 1.6, reason)])
        search = self.search_of(run, until, reason)
        _, events = self.final_check(run, study, plan, (4.0, 3.2, 2.1, 4.4, 0.6), at=until + 1.9, search=search)
        runs = [t for t, e in events if e["type"] == "eval_finished"]
        cut = runs[int(0.4 * len(runs))] + 25.0
        self._begin_again(run, "check", cut)
        run.write(until, [*run.called_off(until), run.run_finished(until + 1.6, reason)])
        run.beat(until + 1.6, phase="finished", generation=14, candidate_id=None, stage="full")
        check = run.run_dir / "confirm" / "final"
        for name in ("results.json", "comparison.json", "comparison.md"):
            (check / name).unlink()
        shutil.rmtree(run.run_dir / "downloads", ignore_errors=True)
        self._write_check(run, [pair for pair in events if pair[0] <= cut])
        run.beat(cut, folder=check, session=run.check_session, phase="evaluating")
        run.launch()
        run.job("check", study, tape.plan_at(until, plan), at=until + 2, search=search, check={"seeds": plan.check_seeds})
        rest = [{"event": unstamped(e)} for t, e in events if t > cut and e["type"] in ("eval_started", "eval_finished")]
        self._goes_on("check", run, rest[:-4], folder=check, session=run.check_session)

    def _begin_again(self, run: Run, state: str, seconds: float) -> None:
        """The run began so many seconds before now: its folder has another name."""
        run.began = self.now - timedelta(seconds=seconds)
        folder = run.run_dir.with_name(run.began.astimezone().strftime("%Y%m%d-%H%M%S"))
        run.run_dir.rename(folder)
        run.run_dir, self.runs[state] = folder, folder.name

    def _use(self) -> None:
        tape = self.tape("main")
        study, plan = self._main_study("use", "Delivery tours, winter timetable",
                                       plan={"auto": False, "rounds": 14, "workers": WORKERS})
        self.finished("use", study, plan, tape, (6.1, 4.2, 3.3, 5.0, -0.6), hours_ago=2, cut_s=plan.search_s,
                      reason=self.out_of_time(plan))

    def _keep(self) -> None:
        tape = self.tape("keep")
        study, plan = self._main_study("keep", "Collection rounds", plan={"auto": False, "rounds": 14, "workers": WORKERS})
        self.finished("keep", study, plan, tape, (5.2, 3.6, 4.4, 2.9, -0.4), hours_ago=64, cut_s=plan.search_s,
                      reason=self.out_of_time(plan))
        self.finished("keep", study, plan, tape, (3.0, 2.2, 1.6, -1.9, 1.1), hours_ago=20, cut_s=plan.search_s,
                      reason=self.out_of_time(plan))

    def _worse(self) -> None:
        tape = self.tape("settled")
        study, plan = self._main_study("worse", "Tours after the bridge closed")
        records = round_records([e for _, e in tape.events if e["type"] == "generation_finished"])
        settled = converged(records, planned_rounds=plan.rounds)
        self.finished("worse", study, plan, tape, (-2.1, -3.0, -1.2, -2.6, -0.4), hours_ago=74, rounds=11, reason=settled.reason,
                      search={"converged": settled.converged, "flat_rounds": settled.flat_rounds, "window": settled.window,
                              "used_s": round(tape.ends(11), 3)})

    def _single(self) -> None:
        tape = self.tape("main")
        study, plan = self._main_study("single", "One held-back case", test=HELD_BACK[:1],
                                       plan={"auto": False, "rounds": 14, "workers": WORKERS})
        self.finished("single", study, plan, tape, (4.8,), hours_ago=30, reason="generations exhausted")

    def _failed(self) -> None:
        tape = self.tape("main")
        study, plan = self._main_study("failed", "Tours from the new map")
        until = tape.moment(5, "full", 0.5, 12.0)
        run = self.begin("failed", study, plan, self.now - timedelta(hours=26, seconds=until), tape)
        lost = run.in_flight(until)[0][1]
        log = run.run_dir / "work" / "stage_out" / f"{lost['candidate_id']}.full.{lost['instance']}.seed0.stdout.log"
        error = (f"OSError: [Errno 28] No space left on device: '{log}' (while the result of "
                 f"combination {int(lost['candidate_id'][-4:])} on {lost['instance']} was being written. The finished rounds are "
                 "kept: free some space on the drive that holds the studies, then continue this one where it stopped)")
        run.write(until, [(until + 0.4, {"type": "run_crashed", "error": error})])
        run.launch()
        run.job("failed", study, tape.plan_at(until, plan), at=until + 0.5, error=error)
        run.beat(until + 0.4, phase="crashed", generation=5, candidate_id=None, stage="full")

    def _stopped(self) -> None:
        tape = self.tape("main")
        study, plan = self._main_study("stopped", "Tours with fewer vans")
        until = tape.moment(7, "screen", 0.15, 6.0)
        run = self.begin("stopped", study, plan, self.now - timedelta(hours=3, seconds=until), tape)
        run.write(until, [*run.called_off(until), run.run_finished(until + 1.6, "stopped on request")])
        run.launch()
        run.job("stopped", study, tape.plan_at(until, plan), at=until + 1.8, search=self.search_of(run, until, "stopped on request"))
        run.beat(until + 1.6, phase="finished", generation=7, candidate_id=None, stage="screen")

    AI_MODEL = {"provider": "openrouter", "model": "anthropic/claude-sonnet-5", "price_in_per_mtok": 3.0,
                "price_out_per_mtok": 15.0, "max_tokens": 4096}

    def _ai_running(self) -> None:
        """The main search with every third combination written by a model, 34 seconds a change; four of round 5's
        twelve changes are written."""
        base = self.tape("main")
        written = {r["id"] for r in base.rows if r["generation"] and not r["rejected"] and int(r["id"][-4:]) % 3 == 0}
        rows = [{**r, "operator": "rewrite", "model": self.AI_MODEL["model"], "provider": "openrouter", "role": "small",
                 "tokens_in": 2300 + 7 * int(r["id"][-4:]), "tokens_out": 410 + int(r["id"][-4:]), "usd": self._usd(r["id"])}
                if r["id"] in written else r for r in base.rows]
        raw = [{**e, "operator": "rewrite"} if e["type"] == "candidate_bred" and e["candidate_id"] in written else e for e in base.raw]
        tape = replace(base, rows=rows, raw=raw).on_clock(noise_s=480.0, written_s=12.0)
        study = self.a_study(self.studies / "ai-running", "Tours with help from a model", ai=True)
        plan = replace(self.a_plan(study), ai_change_s=20.0)
        models = {"small": dict(self.AI_MODEL), "strong": dict(self.AI_MODEL)}
        bred = [t for t, e in tape.events if e["type"] == "candidate_bred" and e["generation"] == 5]
        until = bred[3] + 4.0
        run = self._live("ai-running", "", until, tape, study=study, plan=plan, models=models,
                         beat={"phase": "breeding", "generation": 5, "candidate_id": None, "stage": None})
        write_json(run.run_dir / "models.json", models)
        times = {e["candidate_id"]: t for t, e in tape.events if e["type"] == "candidate_bred"}
        usage = [{"ts": iso(run.at(times[r["id"]])), "candidate_id": r["id"], "generation": r["generation"], "operator": "rewrite",
                  "role": "small", "provider": "openrouter", "model": r["model"], "input_tokens": r["tokens_in"],
                  "output_tokens": r["tokens_out"], "usd": r["usd"], "priced_from": "provider"}
                 for r in rows if r["id"] in written and times[r["id"]] <= until]
        (run.run_dir / "usage.jsonl").write_text("".join(map(json_line, usage)), encoding="utf-8", newline="\n")
        self._goes_on("ai-running", run, self._rest(run, until), writes=True)

    @staticmethod
    def _usd(cid: str) -> float:
        return round(draw("usd", cid).uniform(0.006, 0.05), 6)

    def _big_study(self, folder: Path) -> Study:
        tuned = tuple(yaml.safe_load((self.harness / "harness.yaml").read_text(encoding="utf-8"))["settings"])
        return self.a_study(folder, "All twenty settings of the planner", tuned=tuned, hours=72,
                            plan={"auto": False, "rounds": 50, "children": 10, "workers": WORKERS})

    def _big(self) -> None:
        tape, study = self.tape("big"), self._big_study(self.studies / "big")
        self.finished("big", study, self.a_plan(study), tape, (2.4, 3.1, -1.2, 0.8, -0.3), hours_ago=9, rounds=50,
                      reason="generations exhausted")

    def _levels_study(self, folder: Path) -> Study:
        return self.a_study(folder, "Short tours, then short legs", hours=10, guardrail=False,
                            goals=({"kpi": "tour_length", "direction": "lower", "equal_within": "1 %"},
                                   {"kpi": "longest_leg", "direction": "lower"}),
                            plan={"auto": False, "rounds": 8, "children": 8, "workers": WORKERS})

    def _levels(self) -> None:
        tape, study = self.tape("levels"), self._levels_study(self.studies / "levels")
        self.finished("levels", study, self.a_plan(study), tape, (0.4, 0.1, 0.5, 0.3, 0.2), hours_ago=50, rounds=8,
                      reason="generations exhausted", leg=4.0)

    KINDS = {"compact": (("depot-north-mon", "city-centre-am", "city-centre-pm", "spa-towns"),
                         ("depot-south-mon", "old-town-market-days")),
             "scattered": (("depot-north-fri", "valley-farms", "ring-road-east", "hospital-supplies-weekly"),
                           ("airport", "coast-road-summer-timetable")),
             "long-haul": (("suburbs", "harbour-and-islands-ferry-days", "x-mas-peak"),
                           ("mountain-villages", "ring-road-west-night-shift"))}
    """Each kind's cases to learn from and held back: a kind is checked on two, so one case changes sides."""

    def _per_group(self) -> None:
        """Three kinds of case in one run: `compact` has its answer (keep), `scattered` one the run holds back until
        every kind is checked (use), `long-haul` is being searched."""
        root = self.studies / "per-group"
        training, test = (tuple(case for part in self.KINDS.values() for case in part[side]) for side in (0, 1))
        study = self.a_study(root, "Tours per kind of case", training=training, test=test, hours=30, per_group=True)
        for name, (learn, check) in self.KINDS.items():
            for case in (*learn, *check):
                kinds.write_tag(root, f"cases/{case}.json", name)
        document = kinds.compute(root, features=False)
        order, harness = list(self.KINDS), load_harness(root / "harness")
        document["groups"] = {name: document["groups"][name] for name in order}
        split = execute.split_budget(study, document["groups"])
        plans, studies = {}, {}
        for name in order:
            studies[name] = execute.group_study(study, document["groups"][name], *split[name])
            plans[name] = replace(self.a_plan(studies[name], hours=split[name][0]), rounds=4, adjusted=("rounds",))
        story = {"compact": (World("compact", {1: 1.0, 3: 2.2}, {(2, 2): "time"}), (1.4, -0.9)),
                 "scattered": (World("scattered", {1: 1.2, 3: 3.4}, {(3, 2): "error"}), (4.1, 4.3)),
                 "long-haul": (World("long-haul", {1: 0.7, 2: 1.5}, {(1, 3): "time"}), ())}
        scratch = self.scratch / "per-group"
        self.a_study(scratch, study.name, training=training, test=test, hours=30)
        tapes = {}
        for name in order:
            folder = write_run(studies[name], harness, plans[name], scratch, "tape", group=name)
            tapes[name] = _searched(story[name][0], plans[name], folder, 4)
        lengths = {name: tapes[name].ends(4) + 0.4 + plans[name].final_check_s for name in order[:-1]}
        last = tapes[order[-1]]
        until = last.moment(3, "full", 0.5, 30.0)
        began = self.now - timedelta(seconds=sum(lengths.values()) + until)
        run_id = began.astimezone().strftime("%Y%m%d-%H%M%S")
        self.runs["per-group"], run_dir = run_id, root / "runs" / run_id
        run_dir.mkdir(parents=True)
        shutil.copyfile(root / "study.yaml", run_dir / "study.yaml")
        write_json(run_dir / kinds.GROUPS, document)
        dirs, at = {name: f"groups/{kinds.slug_of(name)}" for name in order}, began
        for name in order:
            folder = write_run(studies[name], harness, plans[name], root, run_id, group=name)
            run = Run(folder, at, tape=tapes[name])
            run.session = session_of("per-group", name)
            if name != order[-1]:
                end = tapes[name].ends(4) + 0.05
                run.write(end, [run.run_finished(end + 0.1, "generations exhausted")])
                run.beat(end, phase="finished", generation=4, candidate_id=None, stage="full")
                search = self.search_of(run, end, "generations exhausted")
                job, events = self.final_check(run, studies[name], plans[name], story[name][1], at=end + 0.3, search=search,
                                               up=GROUP_UP, name=name)
                run.job("done", study, tapes[name].plan_at(end), at=events[-1][0], group=name,
                        **{k: job[k] for k in ("search", "check", "final")})
                at += timedelta(seconds=lengths[name])
            else:
                run.write(until)
                run.job("search", study, tapes[name].plan_at(until), at=last.ends(last.finished(until)), group=name)
                run.launch()  # the engine writes none here: the child that keeps it alive is younger than the search
                run.beat(until, phase="evaluating", generation=last.finished(until) + 1, candidate_id=None, stage="full")
        whole = Run(run_dir, began)
        whole.launch()
        whole.job("search", study, {"hours": study.budget.hours, "groups": {n: plans[n].to_json() for n in order}}, at=(
            self.now - began).total_seconds(), per_group={"order": order, "current": order[-1], "dirs": dirs})
        self._goes_on("per-group", run, self._rest(run, until), also=[run_dir])

    SOURCE = "".join(f"{line}\n" for line in (
        "def improve(tour, moves):", "    best = tour", "    for move in moves:", "        tour = apply(tour, move)",
        "        if length(tour) < length(best):", "            best = tour", "    return best", "",
        "def restart(best, stalled):", "    return best if stalled < 2000 else shuffle(best)"))
    EDITS = (("stalled < 2000", "stalled < {a}00"), ("length(tour) < length(best)", "length(tour) < length(best) - 1e-{b}"),
             ("    for move in moves:", "    for move in sorted(moves, key=gain)[:{a}]:"), ("    best = tour\n", "    best = two_opt(tour, {b})\n"))

    def _diff(self, cid: str) -> str:
        """A made-up change of the planner's source, as a unified diff of one file."""
        chance = draw("diff", cid)
        new = self.SOURCE
        for old, text in chance.sample(self.EDITS, chance.choice((1, 1, 2, 3))):
            new = new.replace(old, text.format(a=chance.randint(5, 60), b=chance.randint(2, 9)), 1)
        lines = difflib.unified_diff(self.SOURCE.splitlines(keepends=True), new.splitlines(keepends=True),
                                     fromfile="a/planner.py", tofile="b/planner.py")
        return "diff --git a/planner.py b/planner.py\n" + "".join(lines)

    def _as_code(self, run: Run, study: Study, plan: Plan) -> None:
        """The run's files made those of a study that changes code: a diff and a commit where a row had settings."""
        save_study(study, self.studies / run.run_dir.parents[1].name)
        save_study(study, run.run_dir)
        base = hashlib.sha1(b"base").hexdigest()
        config = yaml.safe_load((run.run_dir / CONFIG).read_text(encoding="utf-8"))
        problem = config["problem"]
        config["problem"] = {"description": problem["description"], "tree": {
            "repo": study.code.repo, "base": base, "open": ["planner.py"], "app": "{tree}/planner.py"}}
        config["search"].pop("archive", None)
        config["search"]["operators"] = {"diff": 1.0}
        (run.run_dir / CONFIG).write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
        rows = list(read_jsonl(run.run_dir / "runs.jsonl"))
        for row in rows:
            start = row["operator"] == "human-seed"
            row.update(params=None if not start else {}, cell=None,
                       block="" if start else self._diff(row["twin_id"] or row["id"]),
                       commit=None if row["rejected"] else base if start else hashlib.sha1(row["id"].encode()).hexdigest())
            if not start:
                row.update(operator="diff", model=self.AI_MODEL["model"], provider="openrouter", role="small")
        (run.run_dir / "runs.jsonl").write_text("".join(map(json_line, rows)), encoding="utf-8", newline="\n")
        events = list(read_jsonl(run.run_dir / "events.jsonl"))
        for event in events:
            if event["type"] == "run_started":
                event["parameters"] = []
                event["problem"] = {**event["problem"], "parameters": []}
            elif event["type"] == "candidate_bred":
                event["operator"] = "diff"
        (run.run_dir / "events.jsonl").write_text("".join(map(json_line, events)), encoding="utf-8", newline="\n")
        for name in ("pending.json", "downloads"):
            path = run.run_dir / name
            shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)

    def _code_study(self, state: str, name: str) -> tuple[Study, Study, Plan]:
        """The study that changes code, and the settings study its files are made from."""
        study, plan = self._main_study(state, name)
        code = Study.parse({**study.to_yaml(), "vary": {"code": {
            "repo": str(self.home / "application"), "from": "main", "brief": "Make the tours shorter in the same time."}},
            "budget": {"hours": 18, "ai": {"enabled": True, "max_usd": 4.0}}})
        return study, code, plan

    def _code(self) -> None:
        study, code, plan = self._code_study("code", "A shorter improvement loop")
        run = self.finished("code", study, plan, self.tape("settled"), (3.8, 2.9, 4.6, 3.1, 1.9), hours_ago=12, rounds=11,
                            reason="time limit: another round would not finish within the time")
        self._as_code(run, code, plan)
        rows = [r for r in read_jsonl(run.run_dir / "runs.jsonl") if r["generation"]]
        usage = [{"ts": r["created_at"], "candidate_id": r["id"], "generation": r["generation"], "operator": "diff", "role": "small",
                  "provider": "openrouter", "model": r["model"], "input_tokens": 5200, "output_tokens": 900,
                  "usd": self._usd(r["id"]), "priced_from": "provider"} for r in rows]
        (run.run_dir / "usage.jsonl").write_text("".join(map(json_line, usage)), encoding="utf-8", newline="\n")

    def _bakeoff(self) -> None:
        """Three branches against the starting point: the first rounds' steps, taken for the branches' commits."""
        study, code, plan = self._code_study("bakeoff", "Three branches of the planner")
        tape = self.tape("settled")
        refs = ("bugfix/two-opt", "feature/longer-restart", "experiment/sorted-moves-in-the-inner-loop")
        chosen = [r["id"] for r in tape.rows if r["generation"] == 1 and "full" in r["stages_reached"]]
        chosen = [*chosen, *(r["id"] for r in tape.rows if r["generation"] == 2 and "full" in r["stages_reached"])][:3]
        plan = replace(plan, generations=1, rounds=0, children=3, adjusted=())
        run = self.begin("bakeoff", study, plan, self.now - timedelta(hours=6), tape)
        run.write(tape.ends(2))
        application = World("bakeoff", {}, by_branch=dict(zip(chosen, (1.0, 0.25, -0.6))))
        application.by_case = dict(zip(HELD_BACK, (4.2, 3.1, 3.9, 2.8, 4.4)))
        with engine(application):
            comparison = execute.confirm(load_config(run.run_dir / CONFIG), run.run_dir, seeds=list(execute.CHECK_SEEDS[:plan.check_seeds]),
                                         candidates=",".join(chosen), instances=[f"{UP}/{c}" for c in study.test], label="final",
                                         family=True, log=run.said.append)
        decisions = {cid: execute._decision(result) for cid, result in comparison.per_candidate.items()}
        check = run.run_dir / "confirm" / "final"
        events = laid_out(list(read_jsonl(check / "events.jsonl")))
        events = [*events[:-1], (events[-1][0] + 0.3, events[-1][1])]
        self._as_code(run, code, plan)
        rows = [r for r in read_jsonl(run.run_dir / "runs.jsonl") if r["id"] in (START, *chosen)]
        ids = {cid: f"g000-c{number:04d}" for number, cid in enumerate(chosen, start=2)}
        kept = []
        for row in rows:
            keep = {k: row[k] for k in ("block", "commit")}
            if row["id"] == START:
                kept.append(Candidate(id=START, generation=0, source="", operator="human-seed", model="human", provider="human",
                                      role="human", created_at=iso(run.began), **keep).to_record())
            else:
                kept.append(Candidate(id=ids[row["id"]], generation=0, source="", operator="given", role="none", parent_id=START,
                                      created_at=iso(run.began), **keep).to_record())
        (run.run_dir / "runs.jsonl").write_text("".join(map(json_line, kept)), encoding="utf-8", newline="\n")
        self._write_check(run, events)
        for name in ("events.jsonl", "results.json", "comparison.json", "comparison.md"):
            text = (check / name).read_text(encoding="utf-8")
            for old, new in ids.items():
                text = text.replace(old, new)
            (check / name).write_text(text, encoding="utf-8", newline="\n")
        for name in ("events.jsonl", "heartbeat.json", "archive.json"):
            (run.run_dir / name).unlink(missing_ok=True)
        shutil.rmtree(run.run_dir / "work")
        best = max(chosen, key=lambda cid: comparison.per_candidate[cid]["summary"]["mean"])
        commits = {r["id"]: r["commit"] for r in kept}
        write_json(run.run_dir / "bakeoff.json", {"refs": list(refs)})
        run.launch("--bakeoff")
        run.job("done", code, plan.to_json(), at=events[-1][0], check={"seeds": plan.check_seeds},
                bakeoff=[{"ref": ref, "id": ids[cid], "commit": commits[ids[cid]]} for ref, cid in zip(refs, chosen)],
                search=execute._no_search(ids[best]),
                final={"candidate": ids[best], "confirmed": decisions[best] == "use", "decision": decisions[best],
                       "decisions": {ids[cid]: said for cid, said in decisions.items()}, "seeds": plan.check_seeds,
                       "comparison": "confirm/final/comparison.json"})

    # -- the children that keep the running states alive ---------------------------

    def _rest(self, run: Run, until: float) -> list[dict[str, Any]]:
        """What the run has still to write: its events in order, each round's rows and plan when it ends."""
        tape, out = run.tape, []
        assert tape is not None
        for seconds, event in tape.events:
            if seconds <= until:
                continue
            body = json.loads(run.moved(json_line(unstamped(event))))
            if event["type"] == "generation_finished":
                out += [{"row": json.loads(run.moved(json_line(r)))} for r in tape.rows if r["generation"] == event["generation"]]
            out.append({"event": body})
            if event["type"] == "generation_finished":
                done = tape.plan_at(seconds)
                out.append({"plan": {k: done[k] for k in ("rounds_done", "rounds_left", "measured")},
                            "archive": tape.archives.get(event["generation"])})
        return out

    def _goes_on(self, state: str, run: Run, rest: list[dict[str, Any]], *, beats: bool = True, folder: Path | None = None,
                 session: str | None = None, also: list[Path] = (), writes: bool = False) -> None:
        """What the child of `state` does: hold the lock of `folder` (the run's, or its check's), beat, and write `rest`:
        a finished run every `pace_s`, and with `writes` a change of the AI's every fourth of those."""
        write_json(self.home / KEEPERS / f"{state}.json", {
            "folder": str(folder or run.run_dir), "runs": [str(run.run_dir), *map(str, also)], "session": session or run.session,
            "beats": beats, "pace_s": self.pace_s, "bred_s": 4 * self.pace_s if writes else 0.0, "rest": rest})

    def _keep_alive(self) -> None:
        """Starts the children, and waits until each holds its lock."""
        states = sorted(p.stem for p in (self.home / KEEPERS).glob("*.json"))
        for state in states:
            argv = [detach.python_for_runs(), str(Path(__file__).resolve()), str(self.home), "--child", state]
            if self.minutes is not None:
                argv += ["--minutes", str(self.minutes)]
            self._started(detach.spawn_detached(argv, cwd=ROOT, log=self.home / KEEPERS / f"{state}.log"))
        until = time.monotonic() + 90
        waiting = list(states)
        while waiting:
            failed = [state for state in waiting if (self.home / KEEPERS / f"{state}.failed").exists()]
            if failed or time.monotonic() > until:
                raise SystemExit(f"the child of {(failed or waiting)[0]} did not start: see {self.home / KEEPERS}")
            for state in [state for state in waiting if (self.home / KEEPERS / f"{state}.ready").exists()]:
                waiting.remove(state)
                self._started(int((self.home / KEEPERS / f"{state}.ready").read_text(encoding="utf-8")))
            time.sleep(0.05)

    def _started(self, pid: int) -> None:
        self.children[pid] = pid_started_at(pid)

    def _living(self) -> list[int]:
        """The children's processes that still run: a pid that another process has by now is none of them."""
        return [pid for pid, started in self.children.items() if pid_alive(pid) and pid_started_at(pid) == started]

    def close(self, *, wait_s: float = 60.0) -> None:
        """Ends the children, by the `stop` file, and waits until they have; one that has not after `wait_s` is ended."""
        stop = self.home / "stop"
        stop.write_text("stop\n", encoding="utf-8")
        until = time.monotonic() + wait_s
        while self._living() and time.monotonic() < until:
            time.sleep(0.05)
        for pid in self._living():
            if self.children[pid] is not None:  # surely the one that was started
                with contextlib.suppress(OSError):
                    os.kill(pid, signal.SIGTERM)
        until = time.monotonic() + 10
        while self._living() and time.monotonic() < until:
            time.sleep(0.05)
        if self._living():
            raise RuntimeError(f"still running: {self._living()}; {stop} is left in place to end them")
        stop.unlink()
        self.children.clear()


DOCUMENTS = {"study": "", "harness": "/harness", "runs": "/runs", "status": "/status", "tries": "/tries", "results": "/results",
             "combinations": "/combinations", "verdict": "/verdict"}
"""The documents of a study, and the end of the address the page asks for each."""


def documents(library: Library) -> dict[str, dict[str, Any]]:
    """`{state: {"study", "harness", "runs", "status", "tries", "results", "combinations", "verdict"}}`: what the page
    gets of every state in `library` now, from the JSON API's own handlers, through JSON as it is sent. The server
    object never serves (its ticker would start `queued`)."""
    server = AppServer(library.home, port=0)
    try:
        return {state: {name: _asked(server, f"/api/studies/{state}{end}", {} if name in ("study", "harness", "runs") else {"run": run})
                        for name, end in DOCUMENTS.items()} for state, run in library.runs.items()}
    finally:
        server.stop()


def _asked(server: AppServer, path: str, query: dict[str, str]) -> Any:
    """What `GET path` answers, as `AppServer` would serve it."""
    for method, pattern, handle in api.ROUTES:
        match = pattern.fullmatch(path)
        if method == "GET" and match:
            answer = handle(Request(method="GET", path=path, params=match.groupdict(), query=query, headers={}, body=b"",
                                    home=server.home, server=server))
            return json.loads(json.dumps(answer, allow_nan=False))
    raise LookupError(path)


def keep(home: Path, state: str, minutes: float | None) -> None:
    """The child of one running state (module docstring). One that fails says so in `<state>.failed`."""
    try:
        _keep(home, state, minutes)
    except BaseException:
        (home / KEEPERS / f"{state}.failed").write_text(traceback.format_exc(), encoding="utf-8")
        raise


def _keep(home: Path, state: str, minutes: float | None) -> None:
    known = json.loads((home / KEEPERS / f"{state}.json").read_text(encoding="utf-8"))
    folder, runs = Path(known["folder"]), [Path(p) for p in known["runs"]]
    began = datetime.now(timezone.utc)
    with RunLock(folder):
        for run_dir in runs:  # this process is the run's: younger than the run, so launched now
            for name, changes in (("job.json", {"pid": os.getpid()}), ("launch.json", {"pid": os.getpid(), "started_at": iso(began)})):
                _changed(run_dir / name, **changes)
        beat = json.loads((folder / "heartbeat.json").read_text(encoding="utf-8"))
        heart = Heartbeat(folder, session=known["session"])
        if known["beats"]:
            heart._beats = int(beat["beats"])
            heart.start(**{k: beat[k] for k in ("phase", "generation", "candidate_id", "stage") if k in beat})
        _atomic_write(home / KEEPERS / f"{state}.ready", f"{os.getpid()}\n")

        def over() -> bool:
            late = minutes is not None and datetime.now(timezone.utc) - began > timedelta(minutes=minutes)
            return late or (home / "stop").exists()

        def wait(seconds: float) -> bool:
            until = time.monotonic() + seconds
            while time.monotonic() < until:
                if over():
                    return False
                time.sleep(0.2)
            return not over()

        seq = sum(1 for _ in read_jsonl(folder / "events.jsonl"))
        for item in known["rest"]:
            event = item.get("event")
            if event and not wait({"eval_finished": known["pace_s"], "candidate_bred": known["bred_s"]}.get(event["type"], 0.0)):
                break
            if event:
                seq += 1
                _append(folder / "events.jsonl", {"seq": seq, "ts": iso(datetime.now(timezone.utc), "milliseconds"),
                                                  "session": known["session"], "pid": os.getpid(), **event})
                heart.update(**_phase(event))
            elif "row" in item:
                _append(folder / "runs.jsonl", item["row"])
            else:
                job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
                _changed(folder / "job.json", plan={**job["plan"], **item["plan"]}, updated_at=iso(datetime.now(timezone.utc)))
                if item["archive"]:
                    _atomic_write(folder / "archive.json", item["archive"])
                (folder / "pending.json").unlink(missing_ok=True)
        while wait(1.0):
            pass
        heart._stop.set()


def _phase(event: dict[str, Any]) -> dict[str, Any]:
    if event["type"] == "generation_started":
        return {"phase": "breeding", "generation": event["generation"]}
    return {"phase": "evaluating", "stage": event["stage"]} if event["type"] == "stage_started" else {}


def _append(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json_line(record))


def _changed(path: Path, **changes: Any) -> None:
    """One JSON file with some keys changed; a file the app reads at the moment is tried again."""
    if not path.is_file():
        return
    document = {**json.loads(path.read_text(encoding="utf-8")), **changes}
    for tries_left in reversed(range(100)):
        try:
            return _atomic_write(path, json.dumps(document, indent=2) + "\n")
        except OSError:
            if not tries_left:
                raise
            time.sleep(0.05)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tests/made_up_studies.py", description="Made-up studies in every state.")
    parser.add_argument("home", type=Path, help="a folder that does not exist or is empty")
    parser.add_argument("--only", action="append", choices=STATES, help="only this state (again for more)")
    parser.add_argument("--minutes", type=float, default=None, help="how long the running states live (30)")
    parser.add_argument("--keep-alive", action="store_true", help="keep the running states alive until Ctrl+C")
    parser.add_argument("--child", choices=LIVE, help=argparse.SUPPRESS)
    given = parser.parse_args(argv)
    if given.child:
        keep(given.home.resolve(), given.child, given.minutes)
        return 0
    began = time.monotonic()
    library = Library(given.home, minutes=None if given.keep_alive else given.minutes or 30.0)
    library.write(list(given.only or STATES))
    for state, run in library.runs.items():
        print(f"{state:<11} {library.studies / state} (run {run})")
    print(f"Made in {time.monotonic() - began:.0f} s. Look at them: python -m evolvekit app --home \"{library.home}\"")
    if given.keep_alive:
        print("The running ones stay alive until Ctrl+C.")
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            library.close()
    elif library.children:
        print(f"The running ones live for {given.minutes or 30.0:g} minutes, or until a file named stop appears in {library.home}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
