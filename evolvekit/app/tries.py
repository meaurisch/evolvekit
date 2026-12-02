"""Every try of a run, digested for the Study page's three views.

The Tries view plots each combination by when it finished and by how much
better than the starting point it did; the Cases view shows each study case
with a dot per try; the Settings view shows each tuned setting's values
against the result. All three come from one digest of the run's own files
(`events.jsonl`, `runs.jsonl`, and the final check's `confirm/final/`, or
the folder of the pick being checked, `confirm/pick-<n>/`),
built the same way for any harness:

* a try's result on a case is its goal measure against the starting point's
  on the same case and stage, in percent, positive when better (the run's
  `direction` says which way better is), averaged over the runs of the case;
* a try's own number is the mean over the cases of the furthest stage it
  reached: a *full look* when that is the run's last stage (every study
  case), a *quick look* otherwise;
* the best-so-far line counts eligible finished full looks only, so a gated
  try, a lucky quick look, or a full look half done never sets it; the status strip's
  one figure is `verdict.best_so_far`, not this line. A run that trades measures
  has none: `best` is empty and no try is flagged, and a try's number is the one
  on the first measure. Nothing here reads a stored score;
* the final check's numbers, as far as it got, come from its own event log
  with `confirm.verdict_summary` over the cases' log gains, the one summary
  the verdict decides by;
* a try also carries `change_pct`, the one figure the table, the file and the
  strip show for it (`change_of`): on a full look the change of the plain
  averages, the strip's own (`verdict._learned_pct`); on a quick look the
  change of the plain averages over the cases it was run on, against the
  starting point's runs of the same cases and stage; positive when better,
  `None` without a result. `pct`, the mean of each case's change, stays for
  older readers;
* `best_line` is the best so far in that figure, one `{h, s, id, n, round,
  change_pct}` per finished round: the first of `leaderboard.rank` over the
  rows up to that round, pooled as of now, so its last point is
  `verdict.best_so_far`'s combination and figure. A round still running adds
  no point. It can fall where a later best is better by the search's own
  ranking but not on the plain averages;
* beside the wall hours (`*_h`, `restarts`) the same moments are in the
  timeline's active seconds, the time between sessions left out: `end_s` of a
  combination (`combinations`' `finished_s`), `start_s` of a round (the
  timeline's) and of a running try, `restarts_s` and `best_line`'s `s`; `None`
  where the events do not say when;
* in a code study (a run whose `evolvekit.yaml` has `problem.tree`) each
  combination carries `diff_stat`, the lines its diff adds and removes and
  the files it touches; `None` in any other run.

The digest is cached on the size and time of the files it reads. The run's
event log and rows are read once, into a `Reading` that `combinations.core`
is built from too, and that is kept the same way.
"""

from __future__ import annotations

import json
import math
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean
from typing import Any

import yaml

<<<<<<< HEAD
from evolvekit.evaluate.tradeoff import GIVES_UP
from evolvekit.leaderboard import competes, replay_veto
=======
from evolvekit.candidate import SEED_OPERATOR
from evolvekit.events import TERMINAL_EVENTS
from evolvekit.harness.plan import RoundRecord, round_records
from evolvekit.leaderboard import competes, rank, read_reevaluations, replay_veto, run_holdout_penalty, view_rows
>>>>>>> 4b7e10467d24fd651109ef22d374344954786049
from evolvekit.stats import log_gain, pct_from_log

__all__ = ["Reading", "change_of", "digest", "number_of", "reading_of", "round_of", "tree_run"]

_cache: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
_readings: dict[str, tuple[tuple[Any, ...], "Reading"]] = {}
_guard = threading.Lock()
MAX_CACHED = 16
MAX_READINGS = 3
"""How many readings are kept: the run on screen, its final check's, and one run more; a reading is as large as its run."""
READ_FILES = ("events.jsonl", "runs.jsonl", "reevaluations.jsonl")
"""What a `Reading` is read from."""
CONFIG = "evolvekit.yaml"  # the run's compiled config (`harness.compile.CONFIG`)


def tree_run(run_dir: Path) -> bool:
    """Whether the run searched a source tree: its compiled config has `problem.tree`."""
    try:
        config = yaml.safe_load((run_dir / CONFIG).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return False
    problem = config.get("problem") if isinstance(config, dict) else None
    return isinstance(problem, dict) and problem.get("tree") is not None


<<<<<<< HEAD
def _label(run_dir: Path) -> str:
    """The folder under `confirm/` of the run's check (`job.json`'s `check.label`): `final`, or a pick's own."""
    try:
        check = json.loads((run_dir / "job.json").read_text(encoding="utf-8")).get("check") or {}
    except (OSError, ValueError, AttributeError):
        return "final"
    label = check.get("label") if isinstance(check, dict) else None
    return label if isinstance(label, str) and label and "/" not in label and "\\" not in label and ".." not in label else "final"


def _stamp(run_dir: Path) -> tuple[Any, ...]:
    """The size and time of every file the digest reads: its check's events by the label `job.json` names
    (the label too), and the study's `picks.json`, two folders up."""
    out: list[Any] = [_label(run_dir)]
    for path in (*(run_dir / name for name in ("events.jsonl", "runs.jsonl", f"confirm/{out[0]}/events.jsonl", "job.json",
                                               CONFIG)), run_dir.parent.parent / "picks.json"):
=======
def _stamp(run_dir: Path, names: tuple[str, ...] = (*READ_FILES, "confirm/final/events.jsonl", "job.json", CONFIG)
           ) -> tuple[Any, ...]:
    out = []
    for name in names:
        path = run_dir / name
>>>>>>> 4b7e10467d24fd651109ef22d374344954786049
        try:
            st = path.stat()
            out.append((st.st_size, st.st_mtime_ns))
        except OSError:
            out.append(None)
    return tuple(out)


def _lines(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue  # a line being written right now
            if isinstance(item, dict):
                out.append(item)
    return out


def _moment(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _gain(start: float, value: float, minimize: bool) -> float | None:
    """Percent better than `start`, positive when `value` is better: the log
    ratio the final check averages, in percent of `start` (`pct_from_log`).
    None when either is 0 or below: their ratio is no number."""
    if not isinstance(start, (int, float)) or not isinstance(value, (int, float)):
        return None
    direction = "minimize" if minimize else "maximize"
    gain = log_gain(float(start), float(value), direction)
    return None if gain is None else pct_from_log(gain, direction)


def _broke(gated: str) -> str:
    """Why a gated try does not count: the limit it broke, or the sentence of what it gives up."""
    return gated[:1].upper() + gated[1:] if gated.startswith(GIVES_UP) else f"Broke a guardrail: {gated}"


def digest(run_dir: Path) -> dict[str, Any]:
    """The run's tries, cases, settings and final check, for the page (cached)."""
    key = str(run_dir.resolve())
    stamp = _stamp(run_dir)
    with _guard:
        hit = _cache.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
    built = _build(run_dir)
    with _guard:
        if len(_cache) >= MAX_CACHED:
            _cache.pop(next(iter(_cache)))
        _cache[key] = (stamp, built)
    return built


@dataclass
class Span:
    """One session of an event log: when it began and last spoke, its process, and whether it ran to its end."""

    first: datetime
    last: datetime
    pid: Any = None
    finished: bool = False

    @property
    def seconds(self) -> float:
        return max(0.0, (self.last - self.first).total_seconds())


@dataclass
class Reading:
    """One pass over a run's `events.jsonl` and its rows: what the digest and
    the combinations document are both built from. Times (`*_h`) are hours
    since the run's first event, except the `*_s`, which are active seconds: the
    seconds the run's sessions had been running, all added up, as
    `stopping.active_seconds` counts them."""

    raw: list[dict[str, Any]] = field(default_factory=list)
    """`runs.jsonl` as written."""
    rows: list[dict[str, Any]] = field(default_factory=list)
    """The rows pooled with the best's re-evaluations, as `jobs._rows` gives them."""
    started: list[dict[str, Any]] = field(default_factory=list)
    """The `run_started` events, one per session."""
    t0: datetime | None = None
    last: dict[str, Any] | None = None
    """The last event."""
    closed: bool = False
    """Whether the last session said how it ended."""
    ended: bool = False
    """Whether any session wrote `run_finished`."""
    restarts_h: list[float] = field(default_factory=list)
    restarts_s: list[float] = field(default_factory=list)
    """When each later session began, in active seconds: where the one before it ended."""
    stage_order: list[str] = field(default_factory=list)
    stage_cases: dict[str, set[str]] = field(default_factory=dict)
    begun_h: dict[str, float] = field(default_factory=dict)
    finished_h: dict[str, float] = field(default_factory=dict)
    ended_s: dict[str, float] = field(default_factory=dict)
    """Per combination: when its last run finished, in active seconds."""
    begun_s: dict[str, float] = field(default_factory=dict)
    """Per combination: when its first run started, in active seconds."""
    pending: dict[tuple[str, str, str, Any], float] = field(default_factory=dict)
    results: dict[str, dict[tuple[str, str], list[float]]] = field(default_factory=dict)
    """combination -> (stage, case) -> the goal's values."""
    failed_evals: dict[str, int] = field(default_factory=dict)
    round_start_h: dict[int, float] = field(default_factory=dict)
    round_end_h: dict[int, float] = field(default_factory=dict)
    round_start_s: dict[int, float] = field(default_factory=dict)
    """Per round: when it first started, in active seconds."""
    round_end_s: dict[int, float] = field(default_factory=dict)
    """Per round: when its `generation_finished` was written, in active seconds."""
    round_s: dict[int, float] = field(default_factory=dict)
    """Per finished round, the starting point's left out: how long it took -- as the run measured it, which the
    search's own time rule reads, else from its start to its end in active seconds."""
    records: list[RoundRecord] = field(default_factory=list)
    """One record per finished round, the starting point's too: what says whether the search has settled (`plan.converged`)."""
    round_runs: dict[int, int] = field(default_factory=dict)
    """Per round: how many of its runs finished, each counted once (a retry or a cached repeat after a resume is
    the same run); none called off with the run."""
    round_now: int | None = None
    """The round that started last."""
    active_s: float = 0.0
    """The active seconds at the last event."""
    session_ran: bool = False
    """Whether a run finished in the last session."""
    spans: list[Span] = field(default_factory=list)
    """The sessions, in order."""
    stage_done: int = 0
    """The runs finished since the last stage began, each counted once; 0 in a session before its first stage."""
    runs: dict[str, dict[str, dict[str, dict[Any, dict[str, float]]]]] = field(default_factory=dict)
    """combination -> stage -> case -> run -> its measures, for the runs that finished."""
    units: dict[str, dict[tuple[str, str, Any], dict[str, Any]]] = field(default_factory=dict)
    """combination -> (stage, case, run) -> `{ok, failure}` of its last try; none for a run called off with the run."""
    failures: list[dict[str, Any]] = field(default_factory=list)
    """Every failed run, `{id, stage, case, failure, retried}`; `retried`: the same run worked on a later try."""
    bred: dict[str, dict[str, Any]] = field(default_factory=dict)
    """combination -> its `candidate_bred` event."""
    stages_started: list[tuple[int | None, str, frozenset[str]]] = field(default_factory=list)
    """(round, stage, the combinations that went into it), in order."""

    @property
    def seed_row(self) -> dict[str, Any] | None:
        """The starting point's row, as `jobs._seed_and_best` picks it."""
        return next((r for r in self.rows if r.get("operator") == SEED_OPERATOR), None)

    @property
    def start_id(self) -> str | None:
        """The starting point: its row's id, else the first combination that ran."""
        row = self.seed_row
        return str(row["id"]) if row and row.get("id") else next(iter(self.begun_h or self.finished_h), None)

    @property
    def final_stage(self) -> str:
        """The stage with every study case: as the run described it, else the one that ran the most cases."""
        described = (self.started[-1].get("stages") if self.started else None) or []
        stages = [item for item in described if isinstance(item, dict)]
        if stages:
            return str(next((item for item in stages if item.get("final")), stages[-1]).get("id") or "")
        return self.fullest

    @property
    def fullest(self) -> str:
        """The stage that ran the most cases, the later one of equals; `""` before any ran."""
        order = self.stage_order
        return max(order, key=lambda s: (len(self.stage_cases.get(s, ())), order.index(s))) if order else ""

    def furthest(self, cid: str) -> str | None:
        """The last stage `cid` has a result on; `None` without one."""
        own = self.runs.get(cid) or {}
        return next((stage for stage in reversed(self.stage_order) if own.get(stage)), None)

    def case_values(self, cid: str, stage: str, name: str) -> dict[str, float]:
        """Per case `cid` finished at `stage`: the average of the measure `name` over its runs."""
        out = {}
        for case, by_run in ((self.runs.get(cid) or {}).get(stage) or {}).items():
            values = [kpis[name] for kpis in by_run.values() if name in kpis]
            if values:
                out[case] = fmean(values)
        return out

    def full_look(self, cid: str, row: dict[str, Any]) -> bool:
        """Whether a recorded combination finished every study case (a stand-in, `unrecorded`, never did)."""
        if row.get("unrecorded") or row.get("raced_out") or row.get("last_failure"):
            return False
        reached = row.get("stages_reached")
        if reached and self.final_stage:
            return self.final_stage in reached
        furthest = self.furthest(cid)
        return furthest == self.final_stage if furthest else bool(row.get("competes", True))


def number_of(cid: Any) -> int | None:
    """The number people see: the digits after `-c`; `None` for an id without them."""
    found = re.search(r"(?:^|-)c(\d+)$", str(cid or ""))
    return int(found.group(1)) if found else None


def round_of(row: dict[str, Any]) -> int:
    """The round a row is of; 0 for a row that does not say."""
    generation = row.get("generation")
    return int(generation) if isinstance(generation, int) else 0


def change_of(reading: Reading, cid: str, row: dict[str, Any] | None, goal: dict[str, Any]) -> float | None:
    """By how many percent `cid` is better than the starting point, positive
    when better: on a full look the change of the plain averages the strip and
    the verdict show; else the change of the plain averages over the cases of
    the furthest stage it reached, against the starting point's runs of the
    same cases and stage. `None` without a result, and when its runs failed
    (what its row keeps is an earlier stage's). `goal` is `jobs._goal`'s, or
    its `kpi` and `direction`."""
    from evolvekit.app import jobs, verdict

    if row and row.get("last_failure"):
        return None
    if row and reading.full_look(cid, row):
        pct = verdict._learned_pct(reading.seed_row, row, goal)
    else:
        stage, start = reading.furthest(cid), reading.start_id
        if stage is None or start is None:
            return None
        own, base = reading.case_values(cid, stage, goal["kpi"]), reading.case_values(start, stage, goal["kpi"])
        both = [case for case in own if case in base]
        if not both:
            return None
        pct = jobs._improvement(fmean(base[c] for c in both), fmean(own[c] for c in both), goal["direction"])
    return None if pct is None else pct + 0.0  # never -0.0


def reading_of(run_dir: Path) -> Reading:
    """The run's event log and rows, read once (cached on their stamps)."""
    key, stamp = str(run_dir.resolve()), _stamp(run_dir, READ_FILES)
    with _guard:
        hit = _readings.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
    built = _read(run_dir)
    with _guard:
        _readings.pop(key, None)
        while len(_readings) >= MAX_READINGS:
            _readings.pop(next(iter(_readings)))
        _readings[key] = (stamp, built)
    return built


def _read(run_dir: Path) -> Reading:
    raw, extra = _lines(run_dir / "runs.jsonl"), read_reevaluations(run_dir)
    penalty = run_holdout_penalty(run_dir) if extra else 0.0
    out = Reading(raw=raw, rows=view_rows(raw, extra, holdout_penalty=penalty, veto=False))
    events = _lines(run_dir / "events.jsonl")
    out.started = [e for e in events if e.get("type") == "run_started"]
    t0 = _moment(out.started[0].get("ts")) if out.started else None
    if t0 is None:
        return out
    out.t0, out.last = t0, events[-1]
    objective = str(out.started[0].get("objective") or "objective")

    def hours(e: dict[str, Any]) -> float:
        moment = _moment(e.get("ts"))
        return max(0.0, (moment - t0).total_seconds() / 3600.0) if moment else 0.0

    sessions: dict[str, tuple[float, Span]] = {}  # session -> (active seconds before it, its span)

    def active(e: dict[str, Any]) -> float | None:
        moment, session = _moment(e.get("ts")), str(e.get("session"))
        if moment is None:
            return None
        if session not in sessions:
            before = sum(span.seconds for _, span in sessions.values())
            sessions[session] = (before, Span(moment, moment, e.get("pid")))
        before, span = sessions[session]
        span.last = moment
        span.finished = e.get("type") == "run_finished"
        return before + span.seconds

    ran: dict[int, set[tuple[Any, ...]]] = {}
    over: list[dict[str, Any]] = []  # the rounds' ends
    stage_runs: set[tuple[Any, ...]] = set()
    out.restarts_h = [round(hours(e), 4) for e in out.started[1:]]
    for e in events:
        kind, now_s = e.get("type"), active(e)
        if now_s is not None:
            out.active_s = now_s
        if kind == "run_started":
            if e is not out.started[0] and now_s is not None:
                out.restarts_s.append(now_s)
            out.closed = out.session_ran = False
            stage_runs.clear()
        elif kind in TERMINAL_EVENTS:
            out.closed, out.ended = True, out.ended or kind == "run_finished"
        elif kind == "generation_started" and isinstance(e.get("generation"), int):
            out.round_now = int(e["generation"])
            out.round_start_h.setdefault(out.round_now, hours(e))
            if now_s is not None:
                out.round_start_s.setdefault(out.round_now, now_s)
        elif kind == "generation_finished" and isinstance(e.get("generation"), int):
            out.round_end_h[int(e["generation"])] = hours(e)
            if now_s is not None:
                out.round_end_s[int(e["generation"])] = now_s
            over.append(e)
        elif kind == "candidate_bred":
            out.bred[str(e.get("candidate_id") or "")] = e
        elif kind == "stage_started":
            stage = str(e.get("stage") or "")
            stage_runs.clear()
            if stage and stage not in out.stage_order:
                out.stage_order.append(stage)
            if not e.get("private") and isinstance(e.get("candidates"), list):
                out.stages_started.append((out.round_now, stage, frozenset(map(str, e["candidates"]))))
        elif kind == "eval_started":
            cid = str(e.get("candidate_id") or "")
            out.begun_h.setdefault(cid, hours(e))
            if now_s is not None:
                out.begun_s.setdefault(cid, now_s)
            out.pending[(cid, str(e.get("stage")), str(e.get("instance")), e.get("seed"))] = hours(e)
        elif kind == "eval_finished":
            cid, stage, case = str(e.get("candidate_id") or ""), str(e.get("stage") or ""), str(e.get("instance") or "")
            out.pending.pop((cid, stage, case, e.get("seed")), None)
            if stage and stage not in out.stage_order:
                out.stage_order.append(stage)
            out.stage_cases.setdefault(stage, set()).add(case)
            out.finished_h[cid] = max(out.finished_h.get(cid, 0.0), hours(e))
            if now_s is not None:
                out.ended_s[cid] = max(out.ended_s.get(cid, 0.0), now_s)
            value = (e.get("kpis") or {}).get(objective) if e.get("ok") else None
            if isinstance(value, (int, float)):
                out.results.setdefault(cid, {}).setdefault((stage, case), []).append(float(value))
            else:
                out.failed_evals[cid] = out.failed_evals.get(cid, 0) + 1
            if not e.get("abandoned"):
                out.session_ran = True
                stage_runs.add((cid, stage, case, e.get("seed"), bool(e.get("private"))))
                if out.round_now is not None:
                    ran.setdefault(out.round_now, set()).add((cid, stage, case, e.get("seed"), bool(e.get("private"))))
                _note_run(out, cid, stage, case, e)
    out.round_runs = {number: len(runs) for number, runs in ran.items()}
    out.records = round_records(over)
    measured = {r.generation: r.duration_s for r in out.records}  # 0 where the event does not say
    for number, end in sorted(out.round_end_s.items()):
        length = measured.get(number) or end - out.round_start_s.get(number, end)
        if number >= 1 and length > 0:
            out.round_s[number] = length
    out.spans, out.stage_done = [span for _, span in sessions.values()], len(stage_runs)
    for failure in out.failures:
        unit = out.units[failure["id"]][(failure["stage"], failure["case"], failure.pop("run"))]
        failure["retried"] = unit["ok"]
    return out


def _note_run(out: Reading, cid: str, stage: str, case: str, e: dict[str, Any]) -> None:
    """One finished run, in `runs`, `units` and `failures`; a hold-out run's measures are not the study cases'."""
    ok, run = bool(e.get("ok")), (e.get("seed"), bool(e.get("private")))
    out.units.setdefault(cid, {})[(stage, case, run)] = {"ok": ok, "failure": str(e.get("failure") or "failed")}
    if not ok:
        out.failures.append({"id": cid, "stage": stage, "case": case, "failure": str(e.get("failure") or "failed"), "run": run})
    elif not e.get("private"):
        out.runs.setdefault(cid, {}).setdefault(stage, {}).setdefault(case, {})[run] = {
            str(k): float(v) for k, v in (e.get("kpis") or {}).items()
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)}


def _best_line(reading: Reading, goal: dict[str, Any]) -> list[dict[str, Any]]:
    """`best_line`. A round's rows are written once all of its runs are back, so a round with rows has
    finished; it ends at its `generation_finished`, else when its last run did."""
    from evolvekit.app import verdict

    out, h, s = [], 0.0, 0.0
    for number in sorted({round_of(r) for r in reading.rows}):
        ids = [str(r.get("id")) for r in reading.rows if round_of(r) == number]
        h = reading.round_end_h.get(number, max((reading.finished_h[c] for c in ids if c in reading.finished_h), default=h))
        s = reading.round_end_s.get(number, max((reading.ended_s[c] for c in ids if c in reading.ended_s), default=s))
        ranked = rank([r for r in reading.rows if round_of(r) <= number], 1)
        pct = verdict._learned_pct(reading.seed_row, ranked[0], goal) if ranked else None
        if pct is not None:
            out.append({"h": round(h, 4), "s": s, "id": ranked[0].get("id"), "n": number_of(ranked[0].get("id")), "round": number,
                        "change_pct": pct + 0.0})
    return out


def _build(run_dir: Path) -> dict[str, Any]:
    reading = reading_of(run_dir)
    rows = {str(r.get("id")): r for r in replay_veto(reading.raw) if r.get("id")}
    pooled = {str(r.get("id")): r for r in reading.rows if r.get("id")}
    started, t0 = reading.started, reading.t0
    empty: dict[str, Any] = {"available": False, "combinations": [], "cases": [], "rounds": [], "best": [], "best_line": [],
                             "running": [], "parameters": [], "now_h": 0.0, "end_h": 0.0, "done": False, "restarts": [],
                             "restarts_s": [], "check": None}
    if t0 is None:
        return empty
    last = [reading.last] if reading.last else []
    objective = str(started[0].get("objective") or "objective")
    minimize = str(started[0].get("direction") or "minimize").lower().startswith("min")
    goal = {"kpi": objective, "direction": "lower" if minimize else "higher"}
    parameters = [p for p in (started[-1].get("parameters") or []) if isinstance(p, dict) and p.get("name")]
    stage_order, stage_cases, results = reading.stage_order, reading.stage_cases, reading.results
    begun, finished_at, pending = reading.begun_h, reading.finished_h, reading.pending
    if not finished_at:
        return {**empty, "available": True, "now_h": _now_h(t0, last), "parameters": parameters}

    full_stage = reading.fullest
    cases = sorted(stage_cases.get(full_stage, set()))
    seed_row = next((r for r in rows.values() if r.get("operator") == "human-seed"), None)
    base = str(seed_row["id"]) if seed_row else next(iter(finished_at))
    base_value = {key: fmean(v) for key, v in (results.get(base) or {}).items()}

    count = None
    if tree_run(run_dir):
        from evolvekit import tree  # only a code study needs the tree's tools

        count = tree.diff_stat

    combos = []
    for cid, end in finished_at.items():
        row = rows.get(cid, {})
        per: dict[str, dict[str, float | None]] = {}
        for (stage, case), values in (results.get(cid) or {}).items():
            gain = _gain(base_value.get((stage, case)), fmean(values), minimize)  # type: ignore[arg-type]
            per.setdefault(stage, {})[case] = None if gain is None else round(gain, 4)
        reached = [s for s in stage_order if s in per]
        furthest = reached[-1] if reached else ""
        full = bool(full_stage) and furthest == full_stage
        gains = [g for g in per.get(furthest, {}).values() if g is not None]
        failed = bool(row.get("rejected")) or not gains
        excluded = None
        if row and not competes(row) and (full or row.get("gated") or row.get("veto") or row.get("rejected")):
            excluded = (_broke(str(row["gated"])) if row.get("gated") else
                        row.get("veto") or row.get("reject_reason") or "Not eligible for the best so far")
        number = cid.rsplit("-c", 1)[-1]
        combos.append({
            "id": cid, "n": int(number) if number.isdigit() else len(combos) + 1,
            "round": int(row.get("generation") or 0) if isinstance(row.get("generation"), int) else 0,
            "parent": row.get("parent_id"), "start_h": round(begun.get(cid, end), 4), "end_h": round(end, 4),
            "end_s": _second(reading.ended_s.get(cid)),
            "pct": None if failed else round(fmean(gains), 4), "change_pct": change_of(reading, cid, pooled.get(cid), goal),
            "full": full, "failed": failed, "excluded": excluded,
            "cases": {stage: per[stage] for stage in reached}, "params": row.get("params") or {},
            "failed_runs": reading.failed_evals.get(cid, 0),
            "base": cid == base,
            # a try not yet in runs.jsonl has no change to count yet
            "diff_stat": count(row["block"]) if count and isinstance(row.get("block"), str) else None,
        })
    combos.sort(key=lambda c: c["end_h"])

    best, top = [], 0.0
    base_combo = next((c for c in combos if c["base"]), None)
    traded = bool(started[-1].get("measures"))
    if base_combo and not traded:
        best.append({"h": base_combo["end_h"], "pct": 0.0, "id": base})
    for c in combos:
        # Only a full look that finished every case (its row is in runs.jsonl): a look half done is the
        # mean of the cases it has, which falls as the others come in, and the line must never fall.
        if traded or c["base"] or c["excluded"] or not c["full"] or c["id"] not in rows or c["pct"] is None or c["pct"] <= top:
            continue
        top = c["pct"]
        best.append({"h": c["end_h"], "pct": c["pct"], "id": c["id"]})
    best_ids = {b["id"] for b in best}
    for c in combos:
        c["best"] = c["id"] in best_ids and not c["base"]

    done = reading.ended and not pending
    now = _now_h(t0, last) if not done else max(c["end_h"] for c in combos)
    stages_need = {s: len(stage_cases.get(s, ())) for s in stage_order}
    running: dict[str, dict[str, Any]] = {}
    for (cid, stage, case, _seed), at in pending.items():
        running.setdefault(cid, {"id": cid, "stage": stage, "since_h": round(begun.get(cid, at), 4),
                                 "start_s": _second(reading.begun_s.get(cid)), "done": 0,
                                 "need": max(1, stages_need.get(stage, 1))})
    for cid, item in running.items():
        item["done"] = len({case for (stage, case) in results.get(cid) or {} if stage == item["stage"]})
        item["full"] = item["stage"] == full_stage
    rounds = sorted({c["round"] for c in combos})
    starts = {r: reading.round_start_h.get(r, min(c["start_h"] for c in combos if c["round"] == r)) for r in rounds}
    starts_s = {r: reading.round_start_s.get(r, min((reading.begun_s[c["id"]] for c in combos if c["round"] == r and
                                                     c["id"] in reading.begun_s), default=None)) for r in rounds}
    return {
        "available": True, "objective": objective, "minimize": minimize, "base": base,
        "full_stage": full_stage, "quick_cases": len(stage_cases.get(stage_order[0], ())) if stage_order else 0,
        "cases": cases, "combinations": combos, "best": best, "best_line": _best_line(reading, goal),
        "rounds": [{"round": r, "start_h": round(starts[r], 4), "start_s": starts_s[r]} for r in rounds],
        "running": sorted(running.values(), key=lambda r: r["since_h"]), "restarts": reading.restarts_h,
        "restarts_s": reading.restarts_s,
        "parameters": parameters, "now_h": round(now, 4), "end_h": round(max(now, max(c["end_h"] for c in combos)), 4),
        "done": done, "check": _check(run_dir, objective, minimize),
    }


def _second(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def _now_h(t0: datetime, events: list[dict[str, Any]]) -> float:
    now = datetime.now(timezone.utc)
    last = _moment(events[-1].get("ts")) if events else None
    if last and (now - last).total_seconds() > 6 * 3600:
        now = last  # a run that stopped long ago: "now" is when it last spoke
    return round(max(0.0, (now - t0).total_seconds() / 3600.0), 4)


def _check(run_dir: Path, objective: str, minimize: bool) -> dict[str, Any] | None:
    """The final check as far as it got: pairs done, per-case gains, and the
    summary -- the verdict's own (`confirm.verdict_summary`) over the cases'
    log gains, so the numbers are the quantity the verdict reads. Read from
    the check `job.json` names (`check.label`, default `final`); of a pick's
    check no summary: it is judged on several measures, and a chance of the
    objective alone is none of its answer."""
    from evolvekit.confirm import verdict_summary

    label = _label(run_dir)
    events = _lines(run_dir / "confirm" / label / "events.jsonl")
    if not events:
        return None
    planned = next((e.get("runs_per_candidate") for e in events if e.get("runs_per_candidate")), None)
    direction = "minimize" if minimize else "maximize"
    pairs: dict[tuple[str, Any], dict[str, float]] = {}
    for e in events:
        if e.get("type") != "eval_finished" or not e.get("ok"):
            continue
        value = (e.get("kpis") or {}).get(objective)
        if not isinstance(value, (int, float)):
            continue
        who = "base" if e.get("candidate_id") == "baseline" else "new"
        pairs.setdefault((str(e.get("instance")), e.get("seed")), {})[who] = float(value)
    per: dict[str, list[float]] = {}
    for (case, _seed), both in pairs.items():
        if "base" in both and "new" in both:
            gain = log_gain(both["base"], both["new"], direction)
            if gain is not None:
                per.setdefault(case, []).append(gain)
    gains = {case: fmean(v) for case, v in per.items()}
    summary = verdict_summary(list(gains.values()), direction=direction) if gains and label == "final" else {}
    return {"pairs": sum(len(v) for v in per.values()), "runs_per_case": planned, "cases": len(gains),
            "per_case": {k: round(pct_from_log(v, direction), 4) for k, v in gains.items()},
            "mean": summary.get("mean"), "ci95": summary.get("ci95"), "range90": summary.get("range90"),
            "chance": summary.get("chance"), "worst": summary.get("worst")}

