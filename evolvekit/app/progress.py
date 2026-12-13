"""What is happening now in a run, what it kept and how it ran: the keys that
`GET .../status` (`jobs.status`) has beside its sentences, so that the Study
page calculates nothing. `docs/app.md` ("For developers") lists them.

Every key is read from what the run already says: its status document
(`evolvekit/status.py`), the cached reading of its event log (`tries.reading_of`,
one pass, shared with the digest and the combinations), the combinations
document (`combinations.core`) and, during the final check, the check's own
folder `confirm/final/` (of a pick of a trade-off its own, `confirm/pick-<n>/`:
`job.json`'s `check.label`), which has its own lock, heartbeat and events. The
check's status document and reading are the same functions over that folder.

**Seconds** (`timeline`, `time.now_s`, `life.last_s`, `best.found`,
`best.steps`) are *active* seconds since the run's first event: what its
sessions had been running, all added up (`stopping.active_seconds`), so a run
continued after days shows no week. The final check's seconds follow the
search's: those of *this* check, every session since it began -- a stopped or
dead one that was resumed, and the second read of the same process -- and none
of an earlier check that had its answer or that more search followed
(`last_check`). The check of a pick has its own folder: a run that trades
measures counts the checks of its other picks before this one, each whole
(decision 16, as the report's `verdict.traded_elapsed`), so the strip, the
timeline's one check segment and the report say the same time. A run whose
process died, or that was resumed and has not written an event yet, is counted
up to its last event.

**`eta`** is the run's one end time (`end_of`), the final check counted, and how sure it is (a study that trades
measures plans no check after its search but the search's own first pick's: `_Now.plans_check`). `time.left_s`,
`time.left` and `time.finish_at` of the status route and of Home's card are that same end. `_Now._ahead` simulates
the search from here: the round in progress, at least as long as its stage still needs, then rounds as long as the
median of the finished ones (`m`; before the first, the plan's), none of which the search's own time rule would not
start (`planned_rounds`), at most the rounds the engine was given: `most` of them. A search whose rounds are the
plan's own may settle (`plan.converged`) and end sooner: `least` is the flat rounds that still needs, never more than
`most`. After `n` rounds the search ends at `S(n)`; then comes the check's first read, `C` long (`plan.final_check_s`;
while it runs, what it still needs), and then what an answer that stays open can add, `X(n)`: as many runs per case,
of the 12, as the study's hours, which count from its start, still pay for (`execute._extend_check`).

    early  = S(least) + C
    late   = S(most) + C + X(most)
    at     = S(n) + C + X(n) / 2                      n = ceil((least + most) / 2): the timeline's planned rounds
    spread = max(at - early, late - at)
             + ROUNDS_Z * s * sqrt(most) + m / 2 + CHECK_OFF * C

`s` is the standard deviation of the finished rounds, at least `ROUNDS_VARY_MIN` of `m` (`status.round_spread_s`);
the half round is there when the time, not the number of rounds, ends the search. During the check `at` is its
middle likewise, without the rounds.

How often the true end lay inside `at` give or take `spread`, at the round ends from the second to the last
(`benchmarks/eta_replay.py`, 2026-11-30; the target is 80 %), and the median half width as a share of the time left:

    nine recorded runs of the demo harness, every one settled early    43 of 45     96 %    half width 64 %
    made-up runs (`tests/test_eta_replay.py`, seeds 0 to 59)          466 of 490    95 %    half width 46 %
    of them, the runs that did not settle                             390 of 414    94 %    half width 43 %

The band is wide while a search may settle: it ends soon or runs on, and nothing yet says which. Made-up runs whose
rounds were set by hand had 84 % at a half width of 20 %.

The end is the whole run's. On a run per kind of case the planned hours of the kinds not begun are added, and no band
is given while one is to come: nothing of them was measured. A campaign's window that ends before `S(n)` ends the
session first, at `at` without a band: the timeline's rounds run until it cuts one, and no check follows. One that
ends later bounds `S(most)`. A window never cuts the check.

**`life.note`** is `status.life_note`'s word for the status document in hand:
the final check's while it runs and when the run ended in it. A job whose
process is gone is `gone` whatever its files say, a job that is done, or failed
with a message of its own, is `ok`, and so is a run resumed a moment ago while
the files are still the dead session's.

*The last report* is the later of the last event and the last heartbeat -- but
for a run that is silent because one of its runs is far past its limit while
the process itself still beats, it is the last event.

What cannot be read is `null` (a list: empty), and a file that cannot be read
takes no other key with it.
"""

from __future__ import annotations

import math
import sys
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path
from statistics import median
from typing import Any, Callable

from evolvekit.app import combinations, jobs, scheduler, tries, verdict
from evolvekit.confirm import BASELINE
from evolvekit.harness import HarnessError
from evolvekit.harness.execute import GROUPS, hours_end, read_job
from evolvekit.harness.picks import LedgerUnreadable
from evolvekit.harness.picks import entries as picks_of_study
from evolvekit.harness.plan import CHECK_SEEDS, converged
from evolvekit.status import heartbeat_stale, life_note, round_spread_s
from evolvekit.stopping import STOP_REQUEST

__all__ = ["build", "clock", "dated_clock", "day_clock", "end_of", "last_check", "left_of", "planned_rounds", "process_gone"]

CHECK_OFF = 0.10
"""By how much of its length the final check's first read may be off what the plan says."""
MANY_ROUNDS = 1000
"""More rounds than a continuation is simulated for, before it says how many it was given."""
ETA_KEYS = ("at", "words", "spread_s", "at_s", "from_s", "to_s", "basis", "basis_words")

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
"""English whatever the machine's language, which `strftime("%a")` follows."""
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAY_SAYS = timedelta(days=6)
"""For how long a weekday alone names a moment: after it, the same weekday comes round again."""


def clock(moment: datetime, now: datetime) -> str:
    """The local clock time of `moment`, `"02:56"`, with its day when it is not `now`'s: `"Tue 02:56"`."""
    local = moment.astimezone()
    return f"{local:%H:%M}" if local.date() == now.astimezone().date() else day_clock(moment)


def day_clock(moment: datetime) -> str:
    """The local weekday and time of `moment`, `"Tue 02:56"`."""
    local = moment.astimezone()
    return f"{WEEKDAYS[local.weekday()]} {local:%H:%M}"


def dated_clock(moment: datetime, now: datetime) -> str:
    """`day_clock`, with the date when `moment` is more than six days before `now`: `"Mon 24 Nov 20:00"`."""
    moment = jobs._utc(moment)
    if jobs._utc(now) - moment <= WEEKDAY_SAYS:
        return day_clock(moment)
    local = moment.astimezone()
    return f"{WEEKDAYS[local.weekday()]} {local.day} {MONTHS[local.month - 1]} {local:%H:%M}"


def process_gone(run_dir: Path, job: dict[str, Any]) -> bool:
    """Whether `job` (`jobs.phase`) failed because its process is gone: `job.json` itself still says that it runs."""
    return job.get("phase") == "failed" and (read_job(run_dir) or {}).get("phase") in ("search", "check")


def last_check(search: tries.Reading, check: tries.Reading, *, stale: bool = False) -> list[tries.Span]:
    """The sessions of the check that runs or ran last, from the search's and the check's own events. A session
    before them is an earlier check's when the search went on after it, or when it had its answer and another
    process began the next: one that was stopped or died is gone on with, and the second read of an answer still
    open is the same process's. `stale`: the last session is of before a resume that has not written an event yet."""
    searched = max((span.last for span in search.spans), default=None)
    out: list[tries.Span] = []
    for span in reversed(check.spans):
        if searched is not None and span.first < searched:
            break
        if span.finished and (stale if not out else span.pid != out[0].pid):
            break
        out.insert(0, span)
    return out


def planned_rounds(lengths: list[float], *, length: float, at: float, limit: float, count: int) -> list[tuple[float, float]]:
    """The rounds that will start from `at` on, each `length` long, as `(start, end)`: at most `count`, and, as
    `RunStop.before_generation` has it, none that a round as long as the longest of the last two (`lengths` are the
    finished ones') would not let end by `limit`."""
    last, out = list(lengths[-2:]), []
    while len(out) < count and at + max(last, default=length) <= limit:
        out.append((at, at + length))
        at, last = at + length, [*last, length][-2:]
    return out


@dataclass(frozen=True)
class _Ahead:
    """What the search still runs, simulated (the module docstring)."""

    begin: float
    """Where it goes on, in active seconds: now, the end of the starting point's round in progress, or where a run
    that is not live ended."""
    rounds: list[tuple[float, float]]
    """Every round it may run, the one in progress first."""
    going: bool
    """Whether the first of them is in progress."""
    least: int
    """The fewest of them it may run: it may settle."""
    kept: int
    """How many the timeline lists and the end counts on."""
    over: float | None
    """Where the search is done after those; None when the plan says no time."""
    timed: bool
    """Whether the time ends it, not the number of rounds."""
    cut: bool
    """Whether a campaign's window ends the session first, at `over`: no check follows in it."""

    def end(self, count: int) -> float:
        return self.rounds[count - 1][1] if count else self.begin


_said: set[tuple[str, str]] = set()
"""The faults `_try` has printed: the route is asked every few seconds."""


def _try(build: Callable[[], Any], default: Any = None) -> Any:
    """What `build` gives, or `default` when a file of the run cannot be read. Any other fault -- a file that
    means nothing, or a mistake in the program -- takes that key only, and is printed to the server's log with
    its traceback, once per process, so that it never passes for an empty run."""
    try:
        return build()
    except (OSError, HarnessError):
        return default
    except Exception as exc:  # noqa: BLE001 - one key that cannot be filled must not blank the others
        at = traceback.extract_tb(exc.__traceback__)[-1]
        fault = (f"{at.filename}:{at.lineno}", type(exc).__name__)
        if fault not in _said:
            _said.add(fault)
            traceback.print_exc(file=sys.stderr)
        return default


def _span(seconds: float) -> str:
    """A length of time in words, in hours from an hour on: `"1 h 12 min"`."""
    minutes = round(seconds / 60)
    if minutes < 60:
        return jobs._duration(seconds)
    return f"{minutes // 60} h {minutes % 60} min" if minutes % 60 else f"{minutes // 60} h"


def _num(value: Any) -> float | None:
    return float(value) if jobs._finite(value) else None


def build(root: Path, run_dir: Path, job: dict[str, Any], *, study: Any, plan: dict[str, Any], document: dict[str, Any],
          document_of: Callable[[Path], Any], rounds: dict[str, int], ended: datetime | None, gone: bool,
          now: datetime | None = None) -> dict[str, Any]:
    """The keys of the run read from `run_dir` (a run's folder, or one group's of a per-group run) in the phase
    `job` says: `document` is its status document, `rounds` the route's `{done, planned}`, `ended` when the job
    ended, `gone` whether the run's process is (`process_gone`). `current`, `now_s`, `started_at`, `ended_at`,
    `started`, `ended`, `found` and `steps` belong in the route's `rounds`, `time` and `best`. `now` is the window clock (`jobs.status`)."""
    return verdict._clean(_Now(root, run_dir, job, study, plan, document, document_of, rounds, ended, gone, now).keys())


def end_of(root: Path, run_dir: Path, job: dict[str, Any], *, study: Any, plan: dict[str, Any], document: dict[str, Any],
           document_of: Callable[[Path], Any], rounds: dict[str, int], gone: bool = False,
           now: datetime | None = None) -> dict[str, Any]:
    """The run's one end (the module docstring), the page's `eta`: `at` and `words` (the weekday and time, *Tue
    13:50*); `spread_s`, give or take, None before two rounds have finished; `at_s`, `from_s` and `to_s`, the end and
    its band on the timeline's seconds (the band never begins before now); `basis`, what the time is based on: `plan`
    (no round finished), `rounds`, `check`, or `window` (a campaign's window ends it first), and that in words. Every
    value is None on a run that is not live, or that gives no sign of life. The arguments are `build`'s."""
    return _try(lambda: _Now(root, run_dir, job, study, plan, document, document_of, rounds, None, gone, now).eta(),
                dict.fromkeys(ETA_KEYS))


def left_of(eta: dict[str, Any]) -> tuple[float | None, str | None]:
    """The time left until the end `eta` says, in seconds, and its clock time (`"13:50"`)."""
    ends = jobs._moment(eta.get("at"))
    if ends is None:
        return None, None
    return max(0.0, (ends - jobs._now()).total_seconds()), f"{ends.astimezone():%H:%M}"


def _eta(ends: datetime, now_s: float, at_s: float | None, spread: float | None, basis: str, words: str) -> dict[str, Any]:
    ends = (ends + timedelta(milliseconds=500)).replace(microsecond=0)
    band = spread is not None and at_s is not None
    return {"at": ends.astimezone(timezone.utc).isoformat(timespec="seconds"), "words": day_clock(ends),
            "spread_s": spread if band else None, "at_s": at_s, "from_s": max(now_s, at_s - spread) if band else None,
            "to_s": at_s + spread if band else None, "basis": basis, "basis_words": words}


class _Now:
    def __init__(self, root: Path, run_dir: Path, job: dict[str, Any], study: Any, plan: dict[str, Any], document: dict[str, Any],
                 document_of: Callable[[Path], Any], rounds: dict[str, int], ended: datetime | None, gone: bool,
                 window_now: datetime | None = None) -> None:
        self.root, self.run_dir, self.job, self.study, self.plan = root, run_dir, job, study, plan
        self.rounds, self.ended, self.gone, self.window_now = rounds, ended, gone, window_now
        self.phase = job.get("phase")
        self.live = self.phase in jobs.ACTIVE
        self.bakeoff = jobs.bakeoff_refs_of(run_dir, job) is not None
        checking = self.live and (self.bakeoff or jobs.in_check(run_dir, self.phase))
        self.searching = self.live and not checking
        final = run_dir / "confirm" / jobs._check_label(job)  # noqa: SLF001 - a pick's check has its own folder
        has_check = (final / "events.jsonl").is_file()
        # The check is what runs now (or is launched: a bake-off, a check run again), or what the run was in when it ended short of its answer.
        self.in_check = checking or self._ended_in_check()
        self.reading: tries.Reading = _try(lambda: tries.reading_of(run_dir)) or tries.Reading()
        self.check: tries.Reading = (_try(lambda: tries.reading_of(final)) if has_check else None) or tries.Reading()
        self.search = document.get("health") or {}
        shown = document
        if self.in_check:
            shown = (_try(lambda: document_of(final)) if has_check else None) or {}
        self.health = shown.get("health") or {}  # of what runs now: the search, or the check
        self.moment = jobs._moment(shown.get("generated_at"))
        self.stale = self.phase == "starting" or self._of_an_earlier_session()
        self.checked = self.in_check or (self.phase == "done" and has_check and not (job.get("final") or {}).get("skipped"))
        # The status document counts to now as long as the lock is held; the events of a session before that are over.
        elapsed = _num(self.search.get("elapsed_s")) if self.searching and not self.stale else None
        self.search_s = 0.0 if self.bakeoff else self.reading.active_s if elapsed is None else elapsed
        self.now_s = self.search_s + (self._other_picks_s(final) + self._check_s() if self.checked else 0.0)
        self.note = self._note()

    @cached_property
    def plans_check(self) -> bool:
        """Whether a final check is planned after the search: of a study with held-back cases. A study that trades
        measures ends after its search, its check being of a point someone picks; only the search's own first pick
        (`pick` bend or levels, `execute._first_pick`) is checked in its job, as a final check is, and only by a
        run with no pick of its own yet: one continued after picks picks nothing itself."""
        if not self.study.test:
            return False
        if not getattr(self.study, "trades", False):
            return True
        if getattr(self.study, "pick", "") not in ("bend", "levels"):
            return False
        try:
            return not any(entry.get("run") == self.run_dir.name for entry in picks_of_study(self.root))
        except (LedgerUnreadable, OSError):
            return False  # the engine's pick is refused, and nothing is checked

    @cached_property
    def table(self) -> dict[str, Any] | None:
        return _try(lambda: combinations.core(self.root, self.run_dir, self.job))

    def _of_an_earlier_session(self) -> bool:
        """Whether the files are still those of the session before the one that was resumed."""
        resumed, last = jobs._moment(self.job.get("resumed_at")), jobs._moment(self.health.get("last_event_at"))
        return self.live and resumed is not None and last is not None and jobs._utc(last) < jobs._utc(resumed)

    def _ended_in_check(self) -> bool:
        """Whether a run that stopped or failed did so in its final check. Of a process that is gone `job.json`'s
        phase says it: a search that was resumed keeps the check of before in it until its first round is done."""
        if self.gone:
            return (read_job(self.run_dir) or {}).get("phase") == "check"
        return self.phase in ("stopped", "failed") and bool((self.job.get("final") or {}).get("stopped") or self.job.get("check"))

    def _this_check(self) -> list[tries.Span]:
        return last_check(self.reading, self.check, stale=self.stale)

    def _other_picks_s(self, this: Path) -> float:
        """The active seconds of the checks of the run's other picks, when `this` is a pick's check: each has its
        own folder (`confirm/pick-<n>/`), and all of them are the run's time (decision 16)."""
        if not this.name.startswith("pick-"):
            return 0.0
        others = [folder for folder in sorted(this.parent.glob("pick-*"))
                  if folder != this and (folder / "events.jsonl").is_file()]
        return sum((_try(lambda: tries.reading_of(folder)) or tries.Reading()).active_s for folder in others)

    def _check_s(self) -> float:
        spans = self._this_check()
        seconds = sum(span.seconds for span in spans)
        if spans and self._reporting():  # of the session that runs: up to now
            seconds += max(0.0, (jobs._utc(self.moment) - spans[-1].last).total_seconds()) if self.moment else 0.0
        return seconds

    # -- is it alive ---------------------------------------------------------

    def _note(self) -> str:
        if self.gone:
            return "gone"
        if self.phase == "stopped":
            return life_note(self.health, stopped_by_person=True)
        if not self.live or self.stale:
            # Done, or failed with a message of its own: the job says how it ended, and the last session of its
            # files need not be the one that ended it. Queued, or resumed a moment ago: the files are an old session's.
            return "ok"
        # A process that still lives and was asked to stop is ending: it says so in its files before its job does.
        return life_note(self.health, stopped_by_person=(self.run_dir / STOP_REQUEST).exists())

    def _reporting(self) -> bool:
        """Whether the status document is of a session that runs now."""
        return self.live and not self.stale and self.health.get("state") in ("running", "stalled")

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
        if self.stale:  # the lock is the new process's, the runs and the silence the dead session's
            h = {**h, "quiet_s": None, "longest": None, "over_limit_s": None, "over_limit_of_s": None}
        quiet = _num(h.get("quiet_s"))
        lost = self.note in ("silent", "gone")
        words = ""
        if lost:
            words = f"last report {clock(reported, jobs._now())}" if reported else ""
        elif self.note == "quiet":
            words = f"quiet for {jobs._duration(quiet)}"
        elif self.live and quiet is not None and (self.check if self.in_check else self.reading).session_ran:
            words = f"last run done {jobs._duration(quiet)} ago"
        return {
            "note": self.note, "state": h.get("state"), "last_event_at": h.get("last_event_at"), "quiet_s": quiet,
            "heartbeat_interval_s": h.get("heartbeat_interval_s"), "typical_run_s": h.get("typical_run_s"),
            "longest": h.get("longest"), "over_limit_s": h.get("over_limit_s"), "over_limit_of_s": h.get("over_limit_of_s"),
            "words": words, "last_s": self._last_s(),
            "silent_s": self._since(reported) if self.note == "silent" else None,
            "ended": day_clock(reported) if self.note == "gone" and reported else None,
            "why": f"{jobs.PROCESS_GONE[0].upper()}{jobs.PROCESS_GONE[1:]}." if self.gone else None,
        }

    def _since(self, reported: datetime | None) -> float | None:
        if reported is None or self.moment is None:
            return None
        return max(0.0, (jobs._utc(self.moment) - reported).total_seconds())

    def _last_s(self) -> float | None:
        """The last report on the timeline's seconds; a session that is not live is counted to its last event."""
        if not self.health:
            return None
        since = self._since(self._reported()) if self._reporting() else 0.0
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
        """The check's `{done, planned}`; none is done before the session that runs has begun its stage."""
        runs = jobs._check_progress(self.run_dir, self.job, self.plan, self.study, self.check)
        return {**runs, "done": 0} if runs and self.stale else runs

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
        recorded = {str(row.get("id")) for row in self.reading.rows}  # a round that was cut off has no rows: it is run again
        return {"rounds": self.rounds["done"],
                "combinations": sum(1 for r in self.table["rows"] if r["state"] in ("full", "quick") and r["id"] in recorded)}

    # -- the timeline --------------------------------------------------------

    def _round_length(self) -> float | None:
        """How long a round takes: the median of the finished ones, else the plan's."""
        if self.reading.round_s:
            return median(self.reading.round_s.values())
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
        if not self.live and self.reading.t0 is None and self.check.t0 is None:
            return []  # queued, or it ended before it wrote anything
        rounds, search_end = ([], 0.0) if self.bakeoff else self._round_segments()
        check = self._check_segment(search_end)
        return rounds + ([check] if check else [])

    def _rounds_cap(self) -> int:
        """The last round the engine was given, in the session that runs; before it says so, the plan's."""
        described = self.reading.started[-1] if self.reading.started else {}
        first, planned = described.get("first_generation"), described.get("generations_planned")
        if isinstance(first, int) and isinstance(planned, int):
            return first + planned - 1
        generations = self.plan.get("generations")
        return generations if isinstance(generations, int) and generations > 0 else self.rounds["planned"]

    @property
    def _by_hand(self) -> bool:
        """Whether the rounds end the search, and its hours are no more than a bound."""
        return jobs._rounds_by_hand(self.plan, self.study) and not jobs._continued(self.job)

    @cached_property
    def _settles_in(self) -> int | None:
        """How many more rounds without a gain the search takes to settle (`execute._round_hook`); None for one that
        does not: its rounds were set by hand, or it is a continuation."""
        planned = self.rounds["planned"]
        if not planned or self._by_hand or jobs._continued(self.job):
            return None
        state = converged(self.reading.records, planned_rounds=planned)
        return max(0, state.window - state.flat_rounds)

    @cached_property
    def _ahead(self) -> _Ahead:
        """What the search still runs (the module docstring): of a run that is live, or would if it went on."""
        lengths = [self.reading.round_s[number] for number in sorted(self.reading.round_s)]
        length, limit = self._round_length(), max(self._search_limit_s() or math.inf, self.search_s)
        cap, done = self._rounds_cap(), max(self.reading.round_end_s, default=0)
        if self.live and self.stale and jobs._continued(self.job) and _num(self.job.get("hours_added")):
            # Searched on, and not a word from it yet: the files still say the time and the rounds of before.
            cap, limit = done + MANY_ROUNDS, self.search_s + float(self.job["hours_added"]) * 3600.0
        starts, begin, going = self.reading.round_start_s, self.search_s, None
        number = max(starts, default=None)
        unfinished = number is not None and number not in self.reading.round_end_s  # in progress, or cut off
        if unfinished and self.live:  # of a run that is not, what would go on begins where it was cut off
            begin += _num((self._open_stage() or {}).get("remaining_s")) or 0.0
            if number:
                begin = max(begin, starts[number] + (length or 0.0))
                going = (starts[number], min(begin, limit))
                lengths.append(going[1] - going[0])
            begin = min(begin, limit)
        count = max(0, cap - done - (1 if unfinished and number else 0))
        if self.searching and not self.stale and self.reading.closed:
            count = 0  # the search is over, and the check has not said that it began
        later = planned_rounds(lengths, length=length, at=begin, limit=limit, count=count) if length else []
        rounds = ([going] if going else []) + later
        least = len(rounds)
        if self.reading.round_s and self._settles_in is not None:
            least = max(1 if going else 0, min(least, self._settles_in))
        kept = math.ceil((least + len(rounds)) / 2)
        over: float | None = rounds[kept - 1][1] if kept else begin
        if not length:  # nothing says how long a round is: the search takes its time, if that is what ends it
            over = begin if not self.live else limit if limit < math.inf and not self._by_hand else None
        timed, window = len(later) < count, self._window_s()
        cut = window is not None and (over is None or over > window)
        if window is not None:  # the search begins rounds until the window's end stops it, and no check follows then
            rounds = [(start, min(end, window)) for start, end in rounds if start < window or (start, end) == going]
            begin = min(begin, window)
        if cut:
            least = kept = len(rounds)
            over = window
        return _Ahead(begin, rounds, going is not None, least, kept, over, timed, cut)

    def _round_segments(self) -> tuple[list[dict[str, Any]], float]:
        """The rounds, and the second at which the search is done or expected to be."""
        starts, ends, ahead = self.reading.round_start_s, self.reading.round_end_s, self._ahead
        numbers, out = sorted(starts), []
        for number, following in zip(numbers, [*numbers[1:], None]):
            end, count = ends.get(number), self.reading.round_runs.get(number, 0)
            if end is None and following is not None:
                end = starts[following]
            if end is not None:
                out.append(_segment(number, starts[number], end, "done", count, count))
            elif self.searching and not self.stale and not self.reading.closed:
                stage = self._open_stage() or {}
                end = ahead.end(1) if ahead.going else ahead.begin
                out.append(_segment(number, starts[number], end, "running", stage.get("runs_done"), stage.get("runs_planned")))
            else:
                out.append(_segment(number, starts[number], self.reading.active_s, "cut", count, None))
        if self.checked or self.phase == "done" or not (self.searching or numbers):
            return out, self.search_s
        if not (self.searching or self.gone):
            return out, self.search_s  # stopped, or failed: nothing more runs, and the check is planned right after
        first = max([number for number in numbers if number > 0] or [0]) + 1
        for number, (start, end) in enumerate(ahead.rounds[1 if ahead.going else 0:ahead.kept], start=first):
            out.append(_segment(number, start, end, "planned", None, None))
        return out, ahead.end(ahead.kept) if ahead.over is None else ahead.over

    def _check_segment(self, search_end: float) -> dict[str, Any] | None:
        if not self.study.test or (self.phase == "done" and not self.checked) or (self.searching and self._ahead.cut):
            return None
        length = _num(self.plan.get("final_check_s"))
        if not self.checked:
            if not self.plans_check:  # a trade-off that waits for a pick: no check follows its search
                return None
            end = None if length is None else search_end + length + self._added_s(search_end + length) / 2
            return {"check": True, "start_s": search_end, "end_s": end, "state": "planned", "runs_done": None,
                    "runs_planned": None}
        state = {"check": "running", "starting": "planned", "done": "done"}.get(str(self.phase), "cut")
        runs = (self._check_runs() if state != "planned" else None) or {}
        end = self.now_s
        if self.live:
            end += self._check_left_s()
            end += self._added_s(end) / 2
        return {"check": True, "start_s": self.search_s, "end_s": end, "state": state,
                "runs_done": runs.get("done"), "runs_planned": runs.get("done" if state == "done" else "planned")}

    def _check_left_s(self) -> float:
        """What the read of the check that runs still needs: its open stage, as the status document counts it; before
        a run was timed, the plan's share."""
        left, length = None, _num(self.plan.get("final_check_s"))
        if self._reporting():
            left = _num((self.health.get("stage") or {}).get("remaining_s"))
        if left is None and length is not None:
            runs = self._check_runs() or {}
            left = length * (1.0 - runs["done"] / runs["planned"]) if runs else length
        return left or 0.0

    def _added_s(self, read_s: float) -> float:
        """What the check may still add when its first read ends at `read_s` (on the timeline) and leaves the answer
        open, as `execute._extend_check` would: the runs per case it has not taken, as far as the study's hours pay."""
        plan, check = self.plan, self.job.get("check") or {} if self.phase == "check" else {}
        first, per_look = plan.get("check_seeds"), _num(plan.get("final_check_s"))
        if not self.live or self.bakeoff or not isinstance(first, int) or first < 1 or per_look is None:
            return 0.0
        if check.get("limited_by") or int(check.get("seeds") or first) != first:
            return 0.0  # more runs would not change the answer, or they were added
        run_s, workers = _num(plan.get("run_s")), int(plan.get("workers") or 1)
        each = per_look / first if run_s is None else math.ceil(2 * len(self.study.test) / max(1, workers)) * run_s
        until = hours_end(self.job, _num(plan.get("hours")) or 0.0)
        if until is None or each <= 0:
            return 0.0
        left = (until - self._at(read_s)).total_seconds()
        return each * max(0, min(len(CHECK_SEEDS) - first, int(left // each)))

    # -- the end ---------------------------------------------------------------

    def _at(self, s: float) -> datetime:
        """The moment at `s` seconds on the timeline, when nothing stops in between."""
        read = jobs._utc(self.moment) if self.moment is not None and not self.stale else jobs._now()
        return read + timedelta(seconds=s - self.now_s)

    def _outer(self) -> tuple[Path, list[str]]:
        """The run's own folder and, of a group's of a run per kind of case, the kinds of case after it."""
        if self.run_dir.parent.name != GROUPS:
            return self.run_dir, []
        outer = self.run_dir.parent.parent
        named = (read_job(outer) or {}).get("per_group") or {}
        order, dirs = list(named.get("order") or []), named.get("dirs") or {}
        own = next((name for name in order if str(dirs.get(name)).split("/")[-1] == self.run_dir.name), None)
        return outer, order[order.index(own) + 1:] if own is not None else []

    def _window_s(self) -> float | None:
        """Where on the timeline a campaign's window ends the search, when one does."""
        if not self.searching:
            return None
        try:
            left = scheduler.window_left_s(self.root, self._outer()[0], now=self.window_now)
        except Exception:  # noqa: BLE001 - a damaged campaign never takes the end
            return None
        if left is None:
            return None
        return self.now_s + (jobs._now() + timedelta(seconds=left) - self._at(self.now_s)).total_seconds()

    def eta(self) -> dict[str, Any]:
        nothing = dict.fromkeys(ETA_KEYS)
        if not self.live or self.note in ("silent", "gone"):
            return nothing
        outer, to_come = self._outer()
        measured = [self.reading.round_s[number] for number in sorted(self.reading.round_s)]
        spread: float | None = None
        if self.in_check:
            read = self.now_s + self._check_left_s()
            added = self._added_s(read)
            at_s, basis = read + added / 2, "check"
            words = "From the runs of the final check still to do, at the time a run took."
            words += " While the answer is open it may add runs." if added else ""
            spread = added / 2 + CHECK_OFF * (read - self.now_s)
        else:
            ahead = self._ahead
            check_s = (_num(self.plan.get("final_check_s")) or 0.0) if self.plans_check else 0.0
            search_s = ahead.over
            if ahead.cut:
                ends = self._at(search_s)
                return _eta(ends, self.now_s, search_s, None, "window",
                            f"The window ends at {clock(ends, jobs._now())}, before the search does." + self._listed_words())
            added = 0.0 if search_s is None else self._added_s(search_s + check_s) if check_s else 0.0
            at_s = None if search_s is None else search_s + check_s + added / 2
            basis = "rounds" if measured else "plan"
            words = self._search_words(measured, check_s)
            if at_s is not None and len(measured) > 1:
                early, late = ahead.end(ahead.least) + check_s, ahead.end(len(ahead.rounds)) + check_s
                late += self._added_s(late) if check_s else 0.0
                spread = max(at_s - early, late - at_s) + CHECK_OFF * check_s
                spread += round_spread_s(measured, len(ahead.rounds)) or 0.0
                spread += median(measured) / 2 if ahead.timed else 0.0
        if at_s is None:  # a plan that says no more than its hours
            hours = None if self._by_hand else _num(self.plan.get("hours"))
            ends = hours_end(self.job, hours) if hours else None
            return nothing if ends is None else _eta(max(ends, jobs._now()), self.now_s, None, None, basis, words)
        if to_come:
            plans = ((read_job(outer) or {}).get("plan") or {}).get("groups") or {}
            at_s += sum(_num((plans.get(name) or {}).get("hours")) or 0.0 for name in to_come) * 3600.0
            words += " The planned hours of the kinds of case to come are counted."  # the whole run's end, not this timeline's
        else:
            words += self._listed_words()
        return _eta(self._at(at_s), self.now_s, at_s, None if to_come or len(measured) < 2 else spread, basis, words)

    def _search_words(self, measured: list[float], check_s: float) -> str:
        if not measured:
            return "From the plan: no round has finished yet." + (" The final check is counted." if check_s else "")
        count = f"{len(measured)} finished rounds" if len(measured) > 1 else "one finished round"
        words = f"From the {count}, about {jobs._duration(median(measured))} each" + (
            ", and the plan's time for the final check." if check_s else ".")
        return words + (" A search that settles ends sooner." if self._settles_in is not None else "")

    def _listed_words(self) -> str:
        """Of a search that goes on: that the timeline, which lists fewer rounds than planned, ends where it does."""
        if not self.searching or not self._ahead.kept:
            return ""
        last = max((segment["round"] for segment in self._round_segments()[0]), default=0)
        return " The timeline shows the rounds expected by then." if last < self.rounds["planned"] else ""

    # -- the best so far -----------------------------------------------------

    def steps(self) -> list[dict[str, Any]]:
        return [{"s": point["s"], "pct": point["change_pct"]} for point in self._best_line()]

    def _best_line(self) -> list[dict[str, Any]]:
        """The digest's `best_line`."""
        return [] if self.bakeoff or self.reading.t0 is None else tries.digest(self.run_dir)["best_line"]

    def found(self) -> dict[str, Any] | None:
        """When the best was found; None while the starting point is the best. Only of a live run it says that the round is the last one finished."""
        line = self._best_line()
        if not line or line[-1]["id"] == self.reading.start_id:
            return None
        point = next(p for p in line if p["id"] == line[-1]["id"])
        s = point["s"]
        since = max(0, self.rounds["done"] - point["round"])
        until = self._last_s() if self.note == "silent" and not self.in_check else self.search_s
        flat = f"flat since round {point['round']} ({_span(max(0.0, (until or 0.0) - s))})"
        last = ", the last one finished" if self.live else ""
        return {"elapsed_s": s, "round": point["round"], "rounds_since": since,
                "words": flat if since else f"found in round {point['round']}{last}"}

    # -- how it ran ----------------------------------------------------------

    def ran(self) -> dict[str, Any] | None:
        if self.phase not in ("done", "stopped", "failed") or self.bakeoff or not self.reading.round_start_s:
            return None
        # Counted as `how_it_ran`'s sentence counts them, so that the two agree.
        done, planned, count = self.rounds["done"], self.rounds["planned"], verdict.tried_of(self.reading.rows)
        used = jobs._duration(self.now_s)
        if planned and done >= planned and done > 1:
            rounds = f"All {done} rounds"
        else:
            rounds = f"{done} of {planned} round{'s' if planned != 1 else ''}" if planned else f"{done} round{'s' if done != 1 else ''}"
        return {"line": f"{rounds} · {count} combination{'s' if count != 1 else ''} tried · {used}",
                "rounds_done": done, "rounds_planned": planned, "combinations": count, "used_s": self.now_s, "used": used}

    def _current(self) -> int | None:
        current = (self.search.get("generation") or {}).get("current")
        return current if self.searching and not self.stale and isinstance(current, int) else None

    def _ended_at(self) -> datetime | None:
        if self.live:
            return None
        return (self._reported() or self.ended) if self.gone else self.ended

    def keys(self) -> dict[str, Any]:
        started, ended, now = jobs._started(self.job, self.run_dir), self._ended_at(), jobs._now()
        return {
            "stage": _try(self.stage), "life": self.life(), "eta": _try(self.eta, dict.fromkeys(ETA_KEYS)), "in_flight": _try(self.in_flight, []),
            "runs": {**self.runs(), "reasons": _try(self.reasons, [])}, "timeline": _try(self.timeline, []),
            "kept": _try(self.kept), "ran": _try(self.ran), "current": self._current(),
            "now_s": self.now_s if self.reading.t0 or self.check.t0 else None,
            "started_at": started.isoformat() if started else None, "ended_at": ended.isoformat() if ended else None,
            "started": dated_clock(started, now) if started else None, "ended": dated_clock(ended, now) if ended else None,
            "found": _try(self.found), "steps": _try(self.steps, []),
        }


def _segment(number: int, start: float, end: float, state: str, done: Any, planned: Any) -> dict[str, Any]:
    return {"round": number, "start_s": start, "end_s": end, "state": state, "runs_done": done, "runs_planned": planned}
