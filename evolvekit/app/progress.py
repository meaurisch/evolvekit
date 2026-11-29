"""What is happening now in a run, what it kept and how it ran: the keys that
`GET .../status` (`jobs.status`) has beside its sentences, so that the Study
page calculates nothing. `docs/app.md` ("For developers") lists them.

Every key is read from what the run already says: its status document
(`evolvekit/status.py`), the cached reading of its event log (`tries.reading_of`,
one pass, shared with the digest and the combinations), the combinations
document (`combinations.core`) and, during the final check, the check's own
folder `confirm/final/`, which has its own lock, heartbeat and events. The
check's status document and reading are the same functions over that folder.

**Seconds** (`timeline`, `time.now_s`, `life.last_s`, `best.found`,
`best.steps`) are *active* seconds since the run's first event: what its
sessions had been running, all added up (`stopping.active_seconds`), so a run
continued after days shows no week; the final check's seconds follow the
search's. A run whose process died is counted up to its last event.

**`life.note`** is `status.life_note`'s word for the status document in hand, and
only read while there is a process to read it of: a job that ended in order
(done, stopped, or failed with a message of its own) is `ok`, a job whose
process is gone is `gone` whatever its files say, and a session resumed a
moment ago is `ok` while the files are still the dead one's.

*The last report* is the later of the last event and the last heartbeat -- but
for a run that is silent because one of its runs is far past its limit while
the process itself still beats, it is the last event.

What cannot be read is `null` (a list: empty), and a file that cannot be read
takes no other key with it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any, Callable

from evolvekit.app import combinations, jobs, tries, verdict
from evolvekit.confirm import BASELINE
from evolvekit.harness.execute import read_job
from evolvekit.status import heartbeat_stale, life_note

__all__ = ["build", "clock", "day_clock", "planned_rounds", "process_gone"]

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
"""English whatever the machine's language, which `strftime("%a")` follows."""


def clock(moment: datetime, now: datetime) -> str:
    """The local clock time of `moment`, `"02:56"`, with its day when it is not `now`'s: `"Tue 02:56"`."""
    local = moment.astimezone()
    return f"{local:%H:%M}" if local.date() == now.astimezone().date() else day_clock(moment)


def day_clock(moment: datetime) -> str:
    """The local weekday and time of `moment`, `"Tue 02:56"`."""
    local = moment.astimezone()
    return f"{WEEKDAYS[local.weekday()]} {local:%H:%M}"


def process_gone(run_dir: Path, job: dict[str, Any]) -> bool:
    """Whether `job` (`jobs.phase`) failed because its process is gone: `job.json` itself still says that it runs."""
    return job.get("phase") == "failed" and (read_job(run_dir) or {}).get("phase") in ("search", "check")


def planned_rounds(planned: int, done: int, in_progress: bool) -> int:
    """How many rounds are still expected to run, the one in progress among them (round 0, the starting point,
    is none of them)."""
    return max(planned - done, 1 if in_progress else 0)


def _try(build: Callable[[], Any], default: Any = None) -> Any:
    """What `build` gives, or `default` when a file of the run cannot be read or means nothing."""
    try:
        return build()
    except Exception:  # noqa: BLE001 - one key that cannot be filled must not blank the others
        return default


def _num(value: Any) -> float | None:
    return float(value) if jobs._finite(value) else None


def build(root: Path, run_dir: Path, job: dict[str, Any], *, study: Any, plan: dict[str, Any], document: dict[str, Any],
          document_of: Callable[[Path], Any], rounds: dict[str, int], ended: datetime | None, gone: bool) -> dict[str, Any]:
    """The keys of the run read from `run_dir` (a run's folder, or one group's of a per-group run) in the phase
    `job` says: `document` is its status document, `rounds` the route's `{done, planned}`, `ended` when the job
    ended, `gone` whether the run's process is (`process_gone`). `current`, `now_s`, `started_at`, `ended_at`,
    `found` and `steps` belong in the route's `rounds`, `time` and `best`."""
    return verdict._clean(_Now(root, run_dir, job, study, plan, document, document_of, rounds, ended, gone).keys())


class _Now:
    def __init__(self, root: Path, run_dir: Path, job: dict[str, Any], study: Any, plan: dict[str, Any], document: dict[str, Any],
                 document_of: Callable[[Path], Any], rounds: dict[str, int], ended: datetime | None, gone: bool) -> None:
        self.run_dir, self.job, self.study, self.plan = run_dir, job, study, plan
        self.rounds, self.ended, self.gone = rounds, ended, gone
        self.phase = job.get("phase")
        self.live, self.searching = self.phase in jobs.ACTIVE, self.phase in ("starting", "search")
        self.bakeoff = jobs.bakeoff_refs_of(run_dir, job) is not None
        final = run_dir / "confirm" / "final"
        has_check = (final / "events.jsonl").is_file()
        # The check is what runs now, or what the process that is gone was in.
        self.in_check = self.phase == "check" or (gone and (read_job(run_dir) or {}).get("phase") == "check")
        self.reading: tries.Reading = _try(lambda: tries.reading_of(run_dir)) or tries.Reading()
        self.check: tries.Reading = (_try(lambda: tries.reading_of(final)) if has_check else None) or tries.Reading()
        self.search = document.get("health") or {}
        shown = document
        if self.in_check:
            shown = (_try(lambda: document_of(final)) if has_check else None) or {}
        self.health = shown.get("health") or {}  # of what runs now: the search, or the check
        self.moment = jobs._moment(shown.get("generated_at"))
        self.stale = self.phase == "starting" or self._of_an_earlier_session()
        self.table = _try(lambda: combinations.core(root, run_dir, job))
        self.checked = self.in_check or self._ended_in_check() or (self.phase == "done" and has_check and not (
            job.get("final") or {}).get("skipped"))
        elapsed = _num(self.search.get("elapsed_s"))
        self.search_s = 0.0 if self.bakeoff else self.reading.active_s if elapsed is None else elapsed
        elapsed = _num(self.health.get("elapsed_s")) if self.in_check else None
        self.check_s = self.check.active_s if elapsed is None else elapsed
        self.now_s = self.search_s + (self.check_s if self.checked else 0.0)
        self.note = self._note()

    def _of_an_earlier_session(self) -> bool:
        """Whether the files are still those of the session before the one that was resumed."""
        resumed, last = jobs._moment(self.job.get("resumed_at")), jobs._moment(self.health.get("last_event_at"))
        return self.live and resumed is not None and last is not None and jobs._utc(last) < jobs._utc(resumed)

    def _ended_in_check(self) -> bool:
        """Whether a run that stopped or failed did so in its final check."""
        return self.phase in ("stopped", "failed") and bool((self.job.get("final") or {}).get("stopped") or self.job.get("check"))

    # -- is it alive ---------------------------------------------------------

    def _note(self) -> str:
        if self.gone:
            return "gone"
        return life_note(self.health) if self.live and not self.stale else "ok"

    def _reported(self) -> datetime | None:
        """When it last said anything (module docstring)."""
        event = jobs._moment(self.health.get("last_event_at"))
        event = jobs._utc(event) if event else None
        age, interval = _num(self.health.get("heartbeat_age_s")), _num(self.health.get("heartbeat_interval_s"))
        if self.moment is None or age is None or (event and self.note == "silent" and not heartbeat_stale(age, interval)):
            return event
        beat = jobs._utc(self.moment) - timedelta(seconds=age)
        return max(event, beat) if event else beat

    def life(self) -> dict[str, Any]:
        h, reported = self.health, self._reported()
        quiet = _num(h.get("quiet_s"))
        lost = self.note in ("silent", "gone")
        words = ""
        if lost:
            words = f"last report {clock(reported, jobs._now())}" if reported else ""
        elif self.note == "quiet":
            words = f"quiet for {jobs._duration(quiet)}"
        elif self.live and not self.stale and quiet is not None and (self.check if self.in_check else self.reading).session_ran:
            words = f"last run done {jobs._duration(quiet)} ago"
        return {
            "note": self.note, "state": h.get("state"), "last_event_at": h.get("last_event_at"), "quiet_s": quiet,
            "heartbeat_interval_s": h.get("heartbeat_interval_s"), "typical_run_s": h.get("typical_run_s"),
            "longest": h.get("longest"), "over_limit_s": h.get("over_limit_s"), "words": words, "last_s": self._last_s(),
            "silent_s": self._since(reported) if self.note == "silent" else None,
            "ended": day_clock(reported) if self.note == "gone" and reported else None,
        }

    def _since(self, reported: datetime | None) -> float | None:
        if reported is None or self.moment is None:
            return None
        return max(0.0, (jobs._utc(self.moment) - reported).total_seconds())

    def _last_s(self) -> float | None:
        """The last report on the timeline's seconds; a session that is not live is counted to its last event."""
        if not self.health:
            return None
        since = self._since(self._reported()) if self.health.get("state") in ("running", "stalled") else 0.0
        return max(0.0, self.now_s - (since or 0.0))

    # -- what runs -----------------------------------------------------------

    def stage(self) -> dict[str, Any] | None:
        if self.phase == "check":
            progress = self._check_runs()
            if progress is None:
                return None
            stages = (self.check.started[-1].get("stages") if self.check.started else None) or [{}]
            return {"kind": "check", "runs_done": progress["done"], "runs_planned": progress["planned"],
                    "combinations": len(self.job.get("bakeoff") or [None]), "cases": len(self.study.test),
                    "typical_run_s": self.health.get("typical_run_s"), "workers": stages[-1].get("workers")}
        open_ = self._open_stage()
        if open_ is None:
            return None
        return {"kind": "round", "runs_done": open_.get("runs_done"), "runs_planned": open_.get("runs_planned"),
                "combinations": open_.get("candidates"), "cases": jobs._stage_cases(open_, self.study),
                "typical_run_s": open_.get("typical_run_s"), "workers": open_.get("workers")}

    def _open_stage(self) -> dict[str, Any] | None:
        return (self.search.get("stage") or None) if self.searching and not self.stale else None

    def _check_runs(self) -> dict[str, int] | None:
        return jobs._check_progress(self.run_dir, self.job, self.plan, self.study)

    def in_flight(self) -> list[dict[str, Any]]:
        if not self.live or self.stale:
            return []
        start = BASELINE if self.in_check else self.reading.start_id
        out = []
        for run in self.health.get("in_flight") or []:
            cid = run.get("candidate_id")
            cid = None if cid == start else cid  # the starting point is no combination
            out.append({"combination": cid, "n": tries.number_of(cid), "case": run.get("instance"),
                        "running_s": run.get("running_s"), "timeout_s": run.get("timeout_s")})
        return sorted(out, key=lambda r: -(r["running_s"] or 0.0))

    def runs(self) -> dict[str, Any]:
        said = self.search.get("evaluations") or {}
        return {"total": said.get("total"), "finished": said.get("done"), "failed": said.get("failed"), "reasons": []}

    def reasons(self) -> list[dict[str, Any]]:
        return combinations.reasons(self.table, combinations.failed_runs(self.run_dir)) if self.table else []

    def kept(self) -> dict[str, int] | None:
        if self.bakeoff or self.table is None:
            return None
        return {"rounds": self.rounds["done"], "combinations": self.table["counts"]["full"] + self.table["counts"]["quick"]}

    # -- the timeline --------------------------------------------------------

    def _round_length(self) -> float | None:
        """How long a round takes: the median of the finished ones, else the plan's."""
        ends = self.reading.round_end_s
        finished = [ends[n] - s for n, s in self.reading.round_start_s.items() if n >= 1 and n in ends]
        if finished:
            return median(finished)
        planned, search_s = _num(self.plan.get("round_s")), _num(self.plan.get("search_s"))
        if planned is None and search_s is not None and self.rounds["planned"]:
            planned = search_s / self.rounds["planned"]
        return planned

    def _search_limit_s(self) -> float | None:
        """The active seconds the search has in all: the last session's `budget.max_hours`, else the plan's."""
        described = self.reading.started[-1] if self.reading.started else {}
        hours = _num((described.get("budget") or {}).get("max_hours"))
        hours = _num(self.plan.get("max_hours")) if hours is None else hours
        return _num(self.plan.get("search_s")) if hours is None else hours * 3600.0

    def timeline(self) -> list[dict[str, Any]]:
        rounds, search_end = ([], 0.0) if self.bakeoff else self._round_segments()
        check = self._check_segment(search_end)
        return rounds + ([check] if check else [])

    def _round_segments(self) -> tuple[list[dict[str, Any]], float]:
        """The rounds, and the second at which the search is done or planned to be."""
        starts, ends, length = self.reading.round_start_s, self.reading.round_end_s, self._round_length()
        limit = max(self._search_limit_s() or float("inf"), self.search_s)
        numbers, out, at = sorted(starts), [], self.search_s
        going = False  # a round in progress, or the one the run was cut off in
        for number, following in zip(numbers, [*numbers[1:], None]):
            end, count = ends.get(number), self.reading.round_runs.get(number, 0)
            if end is None and following is not None:
                end = starts[following]
            if end is not None:
                out.append(_segment(number, starts[number], end, "done", count, count))
            elif self.searching and not self.stale and not self.reading.closed:
                stage = self._open_stage() or {}
                end = max(self.search_s + (_num(stage.get("remaining_s")) or 0.0),
                          starts[number] + (length or 0.0) if number else 0.0)
                at, going = min(end, limit), number > 0
                out.append(_segment(number, starts[number], at, "running", stage.get("runs_done"), stage.get("runs_planned")))
            else:
                out.append(_segment(number, starts[number], self.reading.active_s, "cut", count, None))
                at, going = min(max(at, starts[number] + (length or 0.0)), limit), number > 0
        if self.checked or self.phase == "done" or not (self.searching or numbers):
            return out, self.search_s
        if length and (self.searching or self.gone):  # what is still to run; nothing more does on a stopped run
            left = planned_rounds(self.rounds["planned"], self.rounds["done"], going) - (1 if going else 0)
            first = max([number for number in numbers if number > 0] or [0]) + 1
            for number in range(first, first + left):
                if at >= limit:
                    break
                out.append(_segment(number, at, min(at + length, limit), "planned", None, None))
                at = out[-1]["end_s"]
        return out, at

    def _check_segment(self, search_end: float) -> dict[str, Any] | None:
        if not self.study.test or (self.phase == "done" and not self.checked):
            return None
        length = _num(self.plan.get("final_check_s"))
        if not self.checked:
            return {"check": True, "start_s": search_end, "end_s": None if length is None else search_end + length,
                    "state": "planned", "runs_done": None, "runs_planned": None}
        state = "running" if self.phase == "check" else "done" if self.phase == "done" else "cut"
        end = max(self.now_s, self.search_s + (length or 0.0)) if state == "running" else self.now_s
        runs = self._check_runs() or {}
        return {"check": True, "start_s": self.search_s, "end_s": end, "state": state,
                "runs_done": runs.get("done"), "runs_planned": runs.get("done" if state == "done" else "planned")}

    # -- the best so far -----------------------------------------------------

    def steps(self) -> list[dict[str, Any]]:
        return [{"s": s, "pct": point["change_pct"]} for s, point in self._best_line()]

    def _best_line(self) -> list[tuple[float, dict[str, Any]]]:
        """The digest's `best_line`, each point with the active second its round ended: at its
        `generation_finished`, else when the last of its runs did."""
        if self.bakeoff or self.reading.t0 is None:
            return []
        out, s = [], 0.0
        for point in tries.digest(self.run_dir)["best_line"]:
            ids = [str(r.get("id")) for r in self.reading.rows if tries.round_of(r) == point["round"]]
            own = [self.reading.ended_s[cid] for cid in ids if cid in self.reading.ended_s]
            s = self.reading.round_end_s.get(point["round"], max(own, default=s))
            out.append((s, point))
        return out

    def found(self) -> dict[str, Any] | None:
        """When the best was found; None while the starting point is the best."""
        line = self._best_line()
        if not line or line[-1][1]["id"] == self.reading.start_id:
            return None
        s, point = next((s, p) for s, p in line if p["id"] == line[-1][1]["id"])
        since = max(0, self.rounds["done"] - point["round"])
        until = self._last_s() if self.note == "silent" and not self.in_check else self.search_s
        flat = f"flat since round {point['round']} ({jobs._duration(max(0.0, (until or 0.0) - s))})"
        return {"elapsed_s": s, "round": point["round"], "rounds_since": since,
                "words": flat if since else f"found in round {point['round']}"}

    # -- how it ran ----------------------------------------------------------

    def ran(self) -> dict[str, Any] | None:
        if self.phase not in ("done", "stopped", "failed") or self.bakeoff or not self.reading.round_start_s or not self.table:
            return None
        done, planned, count = self.rounds["done"], self.rounds["planned"], self.table["counts"]["all"]
        if planned and done >= planned and done > 1:
            rounds = f"All {done} rounds"
        else:
            rounds = f"{done} of {planned} round{'s' if planned != 1 else ''}" if planned else f"{done} round{'s' if done != 1 else ''}"
        return {"line": f"{rounds} · {count} combination{'s' if count != 1 else ''} · {jobs._duration(self.now_s)}",
                "rounds_done": done, "rounds_planned": planned, "combinations": count}

    def _current(self) -> int | None:
        current = (self.search.get("generation") or {}).get("current")
        return current if self.searching and not self.stale and isinstance(current, int) else None

    def _ended_at(self) -> str | None:
        ended = self._reported() or self.ended if self.gone else self.ended
        return ended.isoformat() if ended and not self.live else None

    def keys(self) -> dict[str, Any]:
        started = jobs._started(self.job, self.run_dir)
        return {
            "stage": _try(self.stage), "life": self.life(), "in_flight": _try(self.in_flight, []),
            "runs": {**self.runs(), "reasons": _try(self.reasons, [])}, "timeline": _try(self.timeline, []),
            "kept": _try(self.kept), "ran": _try(self.ran), "current": self._current(),
            "now_s": self.now_s if self.reading.t0 or self.check.t0 else None,
            "started_at": started.isoformat() if started else None, "ended_at": self._ended_at(),
            "found": _try(self.found), "steps": _try(self.steps, []),
        }


def _segment(number: int, start: float, end: float, state: str, done: Any, planned: Any) -> dict[str, Any]:
    return {"round": number, "start_s": start, "end_s": end, "state": state, "runs_done": done, "runs_planned": planned}
