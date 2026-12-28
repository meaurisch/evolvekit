"""Runs of a study: started as detached processes, stopped with a file, and
read back for the page -- the status in plain words, the results, the
downloads, and `report.html`.

A run is `python -m evolvekit.app.job STUDY RUN` (`job.py`), started so that
it outlives the app: on Windows `CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW`
(a hidden console of its own, `detach`), elsewhere a session of its own. Its output goes to
`runs/<id>/job.log`, the API keys it may need go into its environment
explicitly, and `job.json` says which phase it is in. The app never keeps a
handle on it: everything here is read from the run directory.
"""

from __future__ import annotations

import html
import io
import json
import math
import os
import re
import shutil
import socket
import sqlite3
import tempfile
import threading
import uuid
import zipfile
import contextlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import fmean
from typing import Any, Callable, Iterator

from evolvekit import resources
from evolvekit.config import MODEL_FREE_OPERATORS
from evolvekit.app import AppError, detach
from evolvekit.app.prices import price_of
from evolvekit.app.store import safe_relative
from evolvekit.app import verdict as verdict_doc
from evolvekit.app.verdict import (  # noqa: F401 - the words live in verdict.py; callers read them here too
    NOT_CHECKED, _better_word, _chance_of, _chance_words, _decision_of, _final_words, _pct,
)
from evolvekit.confirm import BASELINE, PICKS_ALLOWED, read_on_row
from evolvekit.evaluate.balance import HELD_OPEN
from evolvekit.evaluate.process import scrubbed_environment
from evolvekit.evaluate.tradeoff import BETTER_ROW, GIVES_UP, better_sentence
from evolvekit.events import HEARTBEAT_INTERVAL_S, read_heartbeat
from evolvekit.harness import HarnessError
from evolvekit.harness.compile import CONFIG, GROUPS, STUDY_RUN
from evolvekit.harness.execute import (
    ALL_FINISHED,
    FIXED_SEEDS,
    NOT_CHOSEN,
    BAKEOFF,
    JOB,
    PER_GROUP_ALONE,
    RULE_MD,
    SETTINGS_BY_GROUP,
    TRADEOFF,
    _run_groups,
    ExportFailed,
    export_path,
    group_dirs,
    is_per_group,
    read_job,
    run_study_of,
    write_exports,
    write_group_exports,
)
from evolvekit.harness.plan import CHECK_SEEDS, DEFAULT_CHECK_SEEDS, plan_notes
from evolvekit.harness.manifest import Harness, load_harness
from evolvekit.harness.study import Study, load_study, resolve_kpi, save_study, study_problems
from evolvekit.ledger import _atomic_write, read_jsonl
from evolvekit.lock import pid_alive, pid_started_at
from evolvekit.stopping import STOP_REQUEST

__all__ = ["active_run", "branch_of", "can_continue", "can_resume", "continue_run", "download", "earlier_use",
           "latest_run", "launch_queued",
           "check_refs", "next_study", "phase", "pick", "pick_plan", "report_html", "results", "resume_final_check",
           "run_alive",
           "run_folder", "run_line",
           "running", "runs",
           "start", "state_line", "status", "stop", "tradeoff"]

PR_RECORD = "pr.json"
"""What `study pr` made for a run, in its folder: `{"branch", "commit", "remote", "pushed", "url"}`."""
LAUNCH = "launch.json"
MODELS = "models.json"
QUEUED = "queued.json"
"""`{"queued_at": iso}` in a run directory that waits for another study's
run to finish; `launch_queued` launches it and removes the file."""
LOG = "job.log"
ACTIVE = ("starting", "search", "check")
"""The phases in which a run has a process: one such run per home at a time."""
HEARTBEAT_MAX_AGE_S = 12 * HEARTBEAT_INTERVAL_S
"""A run on another computer is alive while its last beat is younger than
this: a minute, so a sync client that is a few beats behind does not make
it dead."""
LAUNCH_SLACK_S = 120.0
"""A process that started this long after its launch was written is not the
one launched: the pid was recycled, by a reboot or by chance."""
MAX_CONTINUE_HOURS = 48.0
"""The most a finished run is given at a time when it goes on."""
REPORTS_COST = ("openrouter", "claude-cli", "copilot-cli")
"""The providers that say what every call cost, so the dollar cap of AI search
help holds without a price in the table. `copilot-cli` counts Copilot
requests, not dollars, and reports 0.0: the cap holds trivially."""
_RUN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
DocumentOf = Callable[[Path], Any]
_launch_guard = threading.Lock()
"""Held from the question "is anything active?" to the launch that answers
it, so a start from the page and the server's ticker never launch two."""


def _read(path: Path) -> dict[str, Any] | None:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return loaded if isinstance(loaded, dict) else None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def run_alive(run_dir: Path, pid: Any, launched_at: str | None, host: str | None, *,
              now: datetime | None = None) -> bool:
    """Whether the process a run was launched as is still running -- that
    process, not whoever holds its pid today.

    A pid is recycled quickly on Windows and always across a reboot, so a
    live pid is only the run's when the process started no later than the
    launch (with `LAUNCH_SLACK_S` for clocks and a slow launcher). A run on
    another computer cannot be asked, so its heartbeat answers: alive while
    the last beat is younger than `HEARTBEAT_MAX_AGE_S`. Here, the process
    check wins over the heartbeat: a machine that slept has a live process
    with a stale beat, and that run is still running."""
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if host and host != socket.gethostname():
        beat = _moment((read_heartbeat(run_dir) or {}).get("ts"))
        return beat is not None and ((now or _now()) - _utc(beat)).total_seconds() < HEARTBEAT_MAX_AGE_S
    if not pid_alive(pid):
        return False
    launched, born = _moment(launched_at), pid_started_at(pid)
    if launched is not None and born is not None and _utc(born) > _utc(launched) + timedelta(seconds=LAUNCH_SLACK_S):
        return False
    return True


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def _log_tail(run_dir: Path, lines: int = 3) -> str:
    try:
        text = (run_dir / LOG).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "there is no job.log"
    said = [line for line in text.strip().splitlines() if line.strip()]
    return " / ".join(said[-lines:]) if said else "job.log is empty"


def _run_dirs(root: Path) -> list[Path]:
    folder = root / "runs"
    if not folder.is_dir():
        return []
    # A folder that was never submitted -- no job, no launch, no place in the
    # queue, such as the files `study compile` writes -- is not a run.
    found = [p for p in folder.iterdir() if p.is_dir() and _RUN.match(p.name)
             and any((p / name).is_file() for name in (JOB, LAUNCH, QUEUED))]

    def started(path: Path) -> str:
        launch, job = _read(path / LAUNCH) or {}, read_job(path) or {}
        queued = (_read(path / QUEUED) or {}) if not launch else {}
        return str(launch.get("started_at") or job.get("started_at") or launch.get("at") or queued.get("queued_at") or "")

    return sorted(found, key=lambda p: (started(p), p.name))


def run_folder(root: Path, run: str) -> Path:
    """The folder of the study's run `run`: the one check of a run's name. An
    `AppError` (404) when there is no such run."""
    if not isinstance(run, str) or not _RUN.match(run) or not (root / "runs" / run).is_dir():
        raise AppError(f"there is no run {run!r} in this study", 404)
    return root / "runs" / run


#: Why a run whose process is gone ended: the error of its job (`phase`) begins with it, and `life.why` of the status is it.
PROCESS_GONE = "the run's process ended without finishing: it was ended from outside, or the computer restarted"


def phase(run_dir: Path) -> dict[str, Any]:
    """`job.json`, with the phase corrected for a process that is gone."""
    job = read_job(run_dir)
    launch = _read(run_dir / LAUNCH) or {}
    if not launch and job is None and (run_dir / QUEUED).is_file():
        # Waiting its turn: a launch or a job, once there is one, is the newer
        # word -- a run that started is never queued again.
        return {"phase": "queued", "queued_at": (_read(run_dir / QUEUED) or {}).get("queued_at")}
    if launch.get("pending"):
        # A launch under way (`_mark_pending`), in this process or another:
        # starting while it is young; a launcher that never wrote the real
        # launch within LAUNCH_SLACK_S did not start the run.
        at = _moment(launch.get("at"))
        young = at is not None and (_now() - _utc(at)).total_seconds() < LAUNCH_SLACK_S
        if job is None:
            if young:
                return {"phase": "starting", "started_at": launch.get("at")}
            return {"phase": "failed", "started_at": launch.get("at"),
                    "error": f"the run did not start: {_log_tail(run_dir)}"}
        if young and job.get("phase") in ("done", "stopped", "failed"):
            # Resumed, continued or checked again: the old job is still the last word.
            return {"phase": "starting", "started_at": job.get("started_at"), "plan": job.get("plan")}
        launch = {}  # the job, written after the marker, is the newer word
    if job is None:
        if launch and run_alive(run_dir, launch.get("pid"), launch.get("started_at"), launch.get("host")):
            return {"phase": "starting", "started_at": launch.get("started_at")}
        if launch:
            return {"phase": "failed", "started_at": launch.get("started_at"),
                    "error": f"the run did not start: {_log_tail(run_dir)}"}
        return {"phase": "unknown"}
    # The launch says when this process began; a run without one (started by
    # hand) is dated by its job, from the resume when there was one.
    launched_at = launch.get("started_at") or job.get("resumed_at") or job.get("started_at")
    if (job.get("phase") in ("search", "check")
            and not run_alive(run_dir, job.get("pid"), launched_at, launch.get("host"))):
        return {**job, "phase": "failed",
                "error": f"{PROCESS_GONE}. The last thing it wrote: {_log_tail(run_dir, 1)}"}
    if (job.get("phase") in ("done", "stopped", "failed") and launch.get("pid") and launch.get("pid") != job.get("pid")
            and run_alive(run_dir, launch.get("pid"), launch.get("started_at"), launch.get("host"))):
        # Resumed (the search, or the final check): a younger process than the
        # one that wrote the job is up, and has not written its first word yet.
        return {"phase": "starting", "started_at": job.get("started_at"), "plan": job.get("plan")}
    return job


def going(run_dir: Path, job: dict[str, Any]) -> bool:
    """Whether a process other than this one has the run, as its `job.json` (`job`) says."""
    return job.get("pid") != os.getpid() and phase(run_dir).get("phase") in ("search", "check")


def runs(root: Path) -> list[dict[str, Any]]:
    """Every run of the study, oldest first, each with the card's words for it
    (`run_line`: `kind`, `line`, `tone`)."""
    dirs = _run_dirs(root)
    if not dirs:
        return []
    try:
        study: Study | None = load_study(root)
    except Exception:  # noqa: BLE001 - the list still renders for a damaged study
        study = None
    listed = []
    for run_dir in dirs:
        job = phase(run_dir)
        line = run_line(root, study, run_dir)
        listed.append({"id": run_dir.name, "phase": job.get("phase"), "started_at": job.get("started_at"),
                       "finished_at": job.get("finished_at"), "kind": line["kind"], "line": line["line"],
                       "tone": line.get("tone"), "decision": line.get("decision")})
        if line.get("branch"):
            listed[-1]["branch"] = line["branch"]  # what `study pr` made for it
        if line.get("per_group"):
            listed[-1]["per_group"] = True  # tuned per kind of case: not one run to compare with another
    return listed


def branch_of(run_dir: Path) -> dict[str, Any] | None:
    """What `study pr` made for the run (`PR_RECORD`): `{"name", "remote", "pushed", "line"}`, the line
    "Branch <name> pushed to <remote>" or "Branch <name> made, not pushed"; None when it made nothing."""
    record = _read(run_dir / PR_RECORD)
    if not record or not record.get("branch"):
        return None
    name, remote, pushed = str(record["branch"]), record.get("remote"), bool(record.get("pushed"))
    line = f"Branch {name} pushed to {remote}" if pushed and remote else f"Branch {name} made, not pushed"
    return {"name": name, "remote": remote, "pushed": pushed, "line": line}


_EARLIER_LINES: dict[tuple[Any, ...], str] = {}
"""An earlier run's verdict line, by `_finished_key`: Home asks for every study while a run is live."""


def earlier_use(root: Path, latest: dict[str, Any]) -> dict[str, Any] | None:
    """When the latest run's card (`latest`) does not say use and an earlier run of the study decided
    use, the newest such run: `{"run", "line", "says"}` (`says`: "An earlier run (<id>) says use:
    <its verdict line>"), and its `branch` when `study pr` made one for it. None otherwise: a later
    run must not hide an earlier use (persona round 3, E4)."""
    if latest.get("decision") == "use":
        return None
    for run_dir in reversed(_run_dirs(root)[:-1]):
        job = phase(run_dir)
        if job.get("phase") != "done" or run_line(root, None, run_dir).get("decision") != "use":
            continue
        key = _finished_key(run_dir, job)
        line = _EARLIER_LINES.get(key)
        if line is None:
            try:
                line = str(verdict_doc.build_verdict(root, run_dir.name).get("line") or "")
            except Exception:  # noqa: BLE001 - a card must render even for a damaged run
                line = ""
            if len(_EARLIER_LINES) >= _FINISHED_MAX:
                _EARLIER_LINES.clear()
            _EARLIER_LINES[key] = line
        found: dict[str, Any] = {"run": run_dir.name, "line": line,
                                 "says": f"An earlier run ({run_dir.name}) says use" + (f": {line}" if line else ".")}
        branch = branch_of(run_dir)
        if branch:
            found["branch"] = branch
        return found
    return None


def latest_run(root: Path) -> str | None:
    dirs = _run_dirs(root)
    return dirs[-1].name if dirs else None


def running(root: Path) -> bool:
    """Whether the study has a run with a process, or one waiting its turn:
    either way it is not to be edited or started again."""
    return any(phase(d).get("phase") in (*ACTIVE, "queued") for d in _run_dirs(root))


def _study_roots(studies_dir: Path) -> list[Path]:
    if not studies_dir.is_dir():
        return []
    return sorted(p for p in studies_dir.iterdir() if (p / "study.yaml").is_file())


def _active_runs(studies_dir: Path) -> list[tuple[str, str, str]]:
    """`(started_at, slug, run)` of every run with a process across the home's
    studies, oldest first."""
    found = []
    for root in _study_roots(studies_dir):
        for run_dir in _run_dirs(root):
            job = phase(run_dir)
            if job.get("phase") in ACTIVE:
                found.append((str(job.get("started_at") or ""), root.name, run_dir.name))
    return sorted(found)


def active_run(home: Any) -> tuple[str, str] | None:
    """The study and run that has the computer now -- the oldest of any
    `starting | search | check` run across the home -- or None."""
    found = _active_runs(home.studies_dir)
    return (found[0][1], found[0][2]) if found else None


def _waiting_for(root: Path) -> str:
    """The name of the study a queued run of `root` waits for: the active run's
    study, read from its `study.yaml`; "" when nothing is active."""
    found = _active_runs(root.parent)
    if not found:
        return ""
    try:
        return load_study(root.parent / found[0][1]).name
    except Exception:  # noqa: BLE001 - a damaged study still has a slug
        return found[0][1]


# ---------------------------------------------------------------------------
# starting and stopping
# ---------------------------------------------------------------------------


def ai_models(home: Any) -> dict[str, Any] | None:
    """The engine's `models` section for AI search help, from the app's
    settings; `None` when there is no key for the chosen provider."""
    settings = home.settings()
    provider = settings["provider"]
    keys = home.keys()
    needed = {"openrouter": ["OPENROUTER_API_KEY"], "azure": ["AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT"]}.get(provider, [])
    if any(not keys.get(name) for name in needed):
        return None
    model = settings["models"]["search"]
    price_in, price_out = price_of(model, settings.get("prices")) or (0.0, 0.0)
    slot = {"provider": provider, "model": model, "price_in_per_mtok": price_in, "price_out_per_mtok": price_out,
            "max_tokens": 4096}
    return {"small": dict(slot), "strong": dict(slot)}


def _cap_holds(home: Any, study: Study) -> None:
    """AI search help's dollar cap can hold only when every call's cost is
    known: reported by the provider, or in the price table."""
    settings = home.settings()
    model = settings["models"]["search"]
    if settings["provider"] in REPORTS_COST or price_of(model, settings.get("prices")) is not None:
        return
    raise AppError(f"AI search help is on with a ${study.budget.ai_max_usd:g} cap, but the cost of {model} is not known, "
                   "so the cap cannot hold: add its price under Settings › Models, or turn AI help off", 409)


def _launch(home: Any, root: Path, run_dir: Path, extra: list[str], *, with_keys: bool, claimed: bool = False,
            restore: bool = False) -> int:
    """Start the run so that nothing that ends the app ends the run, through
    `detach.spawn_detached`: nobody's child, with a hidden console of its own, in a
    process group (or session) of its own, outside the app's job object where
    Windows allows that.

    The run's environment is the app's without its secrets (the app carries
    the API keys for its assistant), plus the keys the app keeps when
    `with_keys`: only a run with AI search help on has a use for them.

    `claimed`: the caller already wrote the pending marker (the claim on a
    queued run), so it is not written again -- each truncation of
    `launch.json` is a moment a reader sees nothing.

    `restore`: a launch the process may refuse before it begins (a pick): it is told the `launch.json` it
    replaced and the token of its own (`LAUNCH_TOKEN`, `LAUNCH_PREVIOUS`), and puts that one back when it
    refuses (`put_back_launch`), so a launch that did nothing counts no session and makes no run the latest."""
    env = {**scrubbed_environment(), "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    if with_keys:
        env.update(home.job_environment())
    argv = [*resources.python_module_argv("evolvekit.app.job"), str(root), run_dir.name, *extra]  # never pythonw (D16)
    try:
        previous: str | None = (run_dir / LAUNCH).read_text(encoding="utf-8")
    except OSError:
        previous = None
    token = uuid.uuid4().hex if restore else None
    if token is not None:
        env.update({LAUNCH_TOKEN: token, LAUNCH_PREVIOUS: previous or ""})
    # The pending marker: between here and the real launch below, any process
    # that asks (the app's ticker, `study wait`) sees the run as starting.
    if not claimed:
        _mark_pending(run_dir)
    try:
        pid = _spawn(env, argv, root, run_dir)
    except AppError:
        # The launcher printed no pid: nothing was launched, and the run
        # reads as it did before. Any other failure (a launcher that timed
        # out) may have started the run: the marker stays, and the run's
        # own job.json, or the marker's age, says what became of it.
        if previous is None:
            (run_dir / LAUNCH).unlink(missing_ok=True)
        else:
            (run_dir / LAUNCH).write_text(previous, encoding="utf-8")
        raise
    _record_launch(run_dir, pid, argv, previous, token=token)
    return pid


LAUNCH_TOKEN = "EVOLVEKIT_LAUNCH_TOKEN"
"""The environment's word for a launch that may put back the `launch.json` it replaced (`_launch(restore=True)`)."""
LAUNCH_PREVIOUS = "EVOLVEKIT_LAUNCH_PREVIOUS"
"""The `launch.json` text that launch replaced; empty when there was none."""
PUT_BACK_WAIT_S = 10.0
"""How long a refused process waits for its launcher to record its launch before it puts the earlier one back."""


def put_back_launch(run_dir: Path, *, wait_s: float = PUT_BACK_WAIT_S) -> bool:
    """The `launch.json` this process's launch replaced, put back: by a process that refused before it
    began, launched with `restore` (its environment has `LAUNCH_TOKEN`). It waits up to `wait_s` for the
    launcher to record the launch, and touches only a record of its own token. Whether it put it back."""
    if not launched_here(run_dir, wait_s=wait_s):
        return False
    previous = os.environ.get(LAUNCH_PREVIOUS, "")
    if previous:
        _atomic_write(run_dir / LAUNCH, previous)
    else:
        (run_dir / LAUNCH).unlink(missing_ok=True)
    return True


def launched_here(run_dir: Path, *, wait_s: float = PUT_BACK_WAIT_S) -> bool:
    """Whether the run's `launch.json` is this process's own launch: one launched with `restore` (its environment
    has `LAUNCH_TOKEN`) and recorded with that token. It waits up to `wait_s` while the launcher has not recorded
    it yet (its pending marker, or nothing readable); a launch recorded without the token is another's."""
    import time

    token = os.environ.get(LAUNCH_TOKEN)
    if not token:
        return False
    deadline = time.monotonic() + wait_s
    while True:
        launch = _read(run_dir / LAUNCH) or {}
        if launch.get("token") == token:
            return True
        if (launch and not launch.get("pending")) or time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def _mark_pending(run_dir: Path, *, exclusive: bool = False) -> bool:
    """Write `launch.json` as `{"pending": true, "at": iso}`: a launch is
    under way. With `exclusive`, only when there is no `launch.json` yet --
    the claim on a queued run, which one process wins; False when another
    process holds it."""
    text = json.dumps({"pending": True, "at": _now().isoformat(timespec="seconds")}, indent=2)
    try:
        with open(run_dir / LAUNCH, "x" if exclusive else "w", encoding="utf-8") as out:
            out.write(text)
    except FileExistsError:
        return False
    return True


def _spawn(env: dict[str, str], argv: list[str], root: Path, run_dir: Path) -> int:
    """The launcher, run to its end: the pid of the detached run it started."""
    try:
        return detach.spawn_detached(argv, cwd=root, env=env, log=run_dir / LOG)
    except detach.DetachError as exc:
        raise AppError(f"the run could not be started: {exc}", 500) from None


def _record_launch(run_dir: Path, pid: int, argv: list[str], previous: str | None = None, *,
                   token: str | None = None) -> None:
    """The real launch over the pending marker, in one step (a temp file
    replaced): a reader sees the marker or the launch, never nothing.

    `"launch": n` counts the run's launches -- its sessions: one more than
    the launch `previous` (the `launch.json` text `_launch` kept) records,
    1 for the first (or a claimed queued run, whose previous text is the
    claim's marker)."""
    _atomic_write(run_dir / LAUNCH, json.dumps({"pid": pid, "started_at": _now().isoformat(timespec="seconds"),
                                               "host": socket.gethostname(), "argv": argv[1:],
                                               "launch": _launch_number(previous),
                                               **({"token": token} if token else {})}, indent=2))


def _launch_number(previous: str | None) -> int:
    try:
        doc = json.loads(previous) if previous else None
    except ValueError:
        doc = None
    if not isinstance(doc, dict) or doc.get("pending"):
        return 1
    number = doc.get("launch")
    if isinstance(number, int) and not isinstance(number, bool) and number > 0:
        return number + 1
    # A launch written before launches were counted was the run's first.
    return 2 if doc.get("pid") else 1


def _wants_keys(root: Path, run_dir: Path) -> bool:
    """Whether a run that goes on (resumed, continued, launched from the
    queue) has a use for the API keys: its own study -- the copy it pinned
    when it started, where there is one -- asked for AI search help."""
    try:
        return bool(run_study_of(root, run_dir).budget.ai_enabled)
    except HarnessError:
        return False


def _pick_open(run_dir: Path) -> bool:
    """Whether the run has a pick whose check is not finished (`picks.unfinished`): it is finished first.
    A study without `picks.json` has none; one that cannot be read may have one (fails closed)."""
    from evolvekit.harness import picks

    root = run_dir.parent.parent
    if not (root / picks.PICKS).is_file():
        return False
    try:
        return picks.unfinished(root, run=run_dir.name) is not None
    except picks.LedgerUnreadable:
        return True  # not known: the run may have one, so it neither resumes nor goes on


def can_resume(run_dir: Path, job: dict[str, Any]) -> bool:
    """Whether a run can go on where it stopped: it ended (stopped, or its
    process died) with a search on record that has rounds of its plan left.
    A run that never searched, or searched to the end, starts again instead;
    a check that stopped is `resume_final_check`'s, and so is a pick whose
    check is not finished (`_pick_open`). A per-group run is never
    resumed: it starts again (decision D37)."""
    if is_per_group(run_dir, job) or _pick_open(run_dir):
        return False
    if (job.get("phase") not in ("failed", "stopped") or not (run_dir / "runs.jsonl").is_file()
            or job.get("bakeoff")):  # a bake-off has no search: its check is checked again instead
        return False
    search = job.get("search") or {}
    planned = int(_plan(run_dir, job).get("generations") or 0)
    return not search or int(search.get("generations") or 0) < planned


def can_continue(run_dir: Path, job: dict[str, Any]) -> bool:
    """Whether a run can go on with more time (`continue_run`): it ended --
    done, or stopped -- with a search on record that was not aborted, on a
    directory that still holds the compiled study and the runs. A run that
    failed outside its final check with every round of its plan done (a
    continuation whose process died, say) goes on too: its search is on
    record, and going on keeps the archive and the history one run. A
    per-group run never goes on (decision D37), nor a run with a pick whose
    check is not finished (`_pick_open`): that check is finished first."""
    if job.get("bakeoff") or is_per_group(run_dir, job):  # a bake-off has no search to go on with
        return False
    if _pick_open(run_dir):
        return False
    search = job.get("search") or {}
    if not search or search.get("aborted") or search.get("generations") is None:
        return False
    if job.get("phase") == "failed":
        planned = int(_plan(run_dir, job).get("generations") or 0)
        if "check" in job or planned <= 0 or int(search.get("generations") or 0) < planned:
            return False
    elif job.get("phase") not in ("done", "stopped"):
        return False
    return (run_dir / "runs.jsonl").is_file() and (run_dir / CONFIG).is_file()


def continue_run(home: Any, root: Path, run: str, hours: float | None = None) -> dict[str, Any]:
    """A finished run searched on for `hours` more (the study's hours when not
    said), then checked again (`job.py --continue --hours H`). Launched at
    once, so not while any study's run has the computer."""
    run_dir = run_folder(root, run)
    if running(root):
        raise AppError("the study is already running", 409)
    if is_per_group(run_dir):
        raise AppError(PER_GROUP_ALONE, 409)
    if not can_continue(run_dir, phase(run_dir)):
        raise AppError("this run did not finish its search, so it cannot be given more time", 409)
    if hours is None:
        hours = load_study(root).budget.hours
    if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not 0 < float(hours) <= MAX_CONTINUE_HOURS:
        raise AppError(f"hours: a number of hours, more than 0 and at most {MAX_CONTINUE_HOURS:g}", 400)
    with _launch_guard:
        _one_at_a_time(home)
        (run_dir / STOP_REQUEST).unlink(missing_ok=True)
        _launch(home, root, run_dir, ["--continue", "--hours", f"{float(hours):g}"], with_keys=_wants_keys(root, run_dir))
    return {"run": run, "continued": True}


def check_refs(root: Path, study: Study, harness: Harness, refs: list[str], *,
               base: str | None = None) -> list[dict[str, Any]]:
    """The branches a bake-off compares, checked before anything runs:
    `[{"ref", "commit", "files"}]` in the order given. Each ref's change is its
    own (`tree.diff_between`, from the merge-base with the base), may touch only
    the open files, and must apply on the base. `base` is the commit the run
    pinned; by default the study's `vary.code.from` as it is now (for `working`,
    `HEAD`: the snapshot is taken once, when the run is written). Raises
    `AppError` (409) with the sentence that says what to do."""
    if study.code is None:
        raise AppError("study bakeoff compares branches of a code study; this study tunes settings", 409)
    if not isinstance(refs, list) or not refs or not all(isinstance(r, str) and r.strip() for r in refs):
        raise AppError("refs: name at least one branch", 400)
    problems = study_problems(study, harness, root=root, for_search=False)
    if problems:
        raise AppError(f"the study is not ready yet: {problems[0]}", 409)
    if not study.test:
        raise AppError("cases.test: hold back at least one case; branches are compared on held-back cases", 409)
    twice = next((r for i, r in enumerate(refs) if r in refs[:i]), None)
    if twice is not None:
        raise AppError(f"{twice} is given twice", 409)
    from evolvekit import tree  # only a code study needs git

    open_files = list(study.code.open or (harness.code.open if harness.code else ()))
    try:
        repo = tree.Repo(study.code.repo)
        if base is None:
            base = tree.resolve_commit(repo, "HEAD" if study.code.from_ref == "working" else study.code.from_ref)
        checked = []
        for ref in refs:
            commit = tree.resolve_commit(repo, ref)
            diff = tree.diff_between(repo, base, ref)
            prefix = repo.prefix

            def own(name: str) -> str:  # relative to the source folder, as `open`'s globs are
                return name[len(prefix):] if prefix and name.startswith(prefix) else name

            outside = tree.touches_only(diff, open_files, prefix=prefix)
            if outside:
                raise AppError(f"{ref} changes files outside the open files: {', '.join(own(f) for f in outside)}; "
                               "widen vary.code.open or the harness's code.open", 409)
            if not tree.applies(repo, base, diff):
                raise AppError(f"{ref}: does not apply on the base; rebase {ref} onto it", 409)
            checked.append({"ref": ref, "commit": commit, "files": [own(f) for f in tree.changed_files(diff)]})
    except tree.TreeError as exc:
        raise AppError(str(exc), 409) from None
    return checked


def _start_bakeoff(home: Any, root: Path, refs: list[str]) -> dict[str, Any]:
    study, harness = load_study(root), load_harness(root / "harness")
    check_refs(root, study, harness, refs)  # now, so a bad ref is refused before any run exists
    run_dir = _new_run_dir(root)
    _atomic_write(run_dir / BAKEOFF, json.dumps({"refs": list(refs)}, indent=2) + "\n")
    with _launch_guard:
        if active_run(home) is not None:
            (run_dir / QUEUED).write_text(json.dumps({"queued_at": _now().isoformat(timespec="seconds")}, indent=2),
                                          encoding="utf-8")
            return {"run": run_dir.name, "queued": True}
        _launch(home, root, run_dir, ["--bakeoff"], with_keys=False)
    return {"run": run_dir.name}


def _new_run_dir(root: Path) -> Path:
    """A new run directory, named by the time; `-2`, `-3`, ... for a second start within the second."""
    base = _now().astimezone().strftime("%Y%m%d-%H%M%S")
    run_id, number = base, 2
    while (root / "runs" / run_id).exists():
        run_id, number = f"{base}-{number}", number + 1
    run_dir = root / "runs" / run_id
    run_dir.mkdir(parents=True)  # new, so no stale stop request can be waiting in it
    return run_dir


def bakeoff_refs_of(run_dir: Path, job: dict[str, Any]) -> list[str] | None:
    """The branches a bake-off run compares: its `job.json`'s, or -- a run that
    failed before it recorded them -- `bakeoff.json`'s; None for any other run."""
    if job.get("bakeoff"):
        return [str(entry.get("ref")) for entry in job["bakeoff"]]
    asked = _read(run_dir / BAKEOFF)
    refs = (asked or {}).get("refs")
    return [str(r) for r in refs] if isinstance(refs, list) and refs else None


def in_check(run_dir: Path, state: str | None) -> bool:
    """Whether a run in the phase `state` is in its final check, or launched for one and not yet saying so
    (`--check`, or the check of a pick: `--pick`)."""
    if state == "check":
        return True
    argv = (_read(run_dir / LAUNCH) or {}).get("argv")
    return state == "starting" and isinstance(argv, list) and ("--check" in argv or "--pick" in argv)


def _launch_args(run_dir: Path) -> list[str]:
    """What `job.py` is told for a run launched from the queue: a bake-off compares its branches."""
    return ["--bakeoff"] if (run_dir / BAKEOFF).is_file() else []


def start(home: Any, root: Path, *, resume: str | None = None, bakeoff: list[str] | None = None) -> dict[str, Any]:
    """Start the study: a new run, or with `resume` the run of that name
    again from where it stopped (`job.py --resume`). A stop request left in
    the run directory is removed first: it was answered, and the resume is
    not to answer it again. One study runs at a time: while another study's
    run is active, a new run is queued (`{"run": id, "queued": True}`) and
    launched by the server when that one is done.

    With `bakeoff` (branch names), a run with no search that checks each
    branch against the starting point on the held-back cases: the refs are
    checked first (`check_refs`), then written to `runs/<id>/bakeoff.json`,
    and the run is `job.py --bakeoff`."""
    if running(root):
        raise AppError("the study is already running", 409)
    if bakeoff is not None:
        return _start_bakeoff(home, root, bakeoff)
    if resume is not None:
        run_dir = run_folder(root, resume)
        if not can_resume(run_dir, phase(run_dir)):
            raise AppError("this run cannot be continued: start the study again", 409)
        with _launch_guard:
            _one_at_a_time(home)
            (run_dir / STOP_REQUEST).unlink(missing_ok=True)
            _launch(home, root, run_dir, ["--resume"], with_keys=_wants_keys(root, run_dir))
        return {"run": resume, "resumed": True}
    study, harness = load_study(root), load_harness(root / "harness")
    problems = study_problems(study, harness, root=root)
    if problems:
        raise AppError(f"the study is not ready yet: {problems[0]}", 409)
    models = None
    if study.budget.ai_enabled:
        models = ai_models(home)
        if models is None:
            raise AppError("AI search help is on, and there is no key for it: add one in Settings, or turn AI help off", 409)
        _cap_holds(home, study)
    run_dir = _new_run_dir(root)
    run_id = run_dir.name
    if models:
        (run_dir / MODELS).write_text(json.dumps(models, indent=2), encoding="utf-8")
    with _launch_guard:
        if active_run(home) is not None:
            # Another study has the computer: this run waits, and the
            # server's ticker launches it when that one is done.
            (run_dir / QUEUED).write_text(json.dumps({"queued_at": _now().isoformat(timespec="seconds")}, indent=2),
                                          encoding="utf-8")
            return {"run": run_id, "queued": True}
        _launch(home, root, run_dir, [], with_keys=study.budget.ai_enabled)
    return {"run": run_id}


def _one_at_a_time(home: Any) -> None:
    """A run continued by hand (a resume, a final check again) is launched
    at once, so it may not be while another study's run has the computer."""
    active = active_run(home)
    if active is not None:
        name = _waiting_for(home.studies_dir / active[0]) or active[0]
        raise AppError(f"'{name}' is running: continue this one when it has finished", 409)


def launch_queued(home: Any) -> str | None:
    """Launch the run that has waited longest across the home, when nothing is
    active; `"slug/run"` of what was launched, or None. The server calls
    this every few seconds, and so do `evolvekit study wait` and `watch`.

    Two processes may ask at once (the app's ticker, a terminal that waits):
    `active_run` is asked again just before the launch, and the launch
    claims the run by creating its pending `launch.json` exclusively, so
    the same queued run is never launched twice."""
    with _launch_guard:
        if active_run(home) is not None:
            return None
        waiting = []
        for root in _study_roots(home.studies_dir):
            for run_dir in _run_dirs(root):
                job = phase(run_dir)
                if job.get("phase") == "queued":
                    waiting.append((str(job.get("queued_at") or ""), root.name, run_dir))
        if not waiting:
            return None
        _, slug, run_dir = min(waiting)
        root = run_dir.parent.parent
        if active_run(home) is not None or not _mark_pending(run_dir, exclusive=True):
            return None  # another process launched something meanwhile
        # The claim ends the wait: whoever reads the run from here on sees it starting.
        try:
            waited: str | None = (run_dir / QUEUED).read_text(encoding="utf-8")
        except OSError:
            waited = None
        (run_dir / QUEUED).unlink(missing_ok=True)
        try:
            _launch(home, root, run_dir, _launch_args(run_dir), with_keys=_wants_keys(root, run_dir) and not _launch_args(run_dir),
                    claimed=True)
        except AppError:
            # The launcher started nothing: queued again, as it was, and the
            # next tick tries once more. Any other failure may have started
            # the run, so it is never queued again (`_launch` keeps the marker).
            if waited is not None:
                (run_dir / QUEUED).write_text(waited, encoding="utf-8")
            (run_dir / LAUNCH).unlink(missing_ok=True)
            raise
        return f"{slug}/{run_dir.name}"


def stop(root: Path, run: str) -> dict[str, Any]:
    run_dir = run_folder(root, run)
    state = phase(run_dir).get("phase")
    if state == "queued":
        # It never started: nothing to keep. The dequeue claims the run as a
        # launch does (`launch_queued`), so a launch in another process and
        # this stop cannot both win: the directory goes only when this claim
        # does, and the study is a draft again.
        with _launch_guard:
            if _mark_pending(run_dir, exclusive=True):
                shutil.rmtree(run_dir, ignore_errors=True)
                return {"stopping": False, "dequeued": True}
        state = phase(run_dir).get("phase")  # claimed by a launch meanwhile: it is starting
    if state not in ACTIVE:
        raise AppError("the run is not running", 409)
    (run_dir / STOP_REQUEST).write_text("stop\n", encoding="utf-8")
    # A per-group run (D38): each group's search and check watch their own folder; a group not
    # begun yet never begins, as the run reads the request in its own folder before each group.
    for folder in group_dirs(run_dir).values():
        if folder.is_dir():
            (folder / STOP_REQUEST).write_text("stop\n", encoding="utf-8")
    return {"stopping": True, "run": run}


class RefusedPick(AppError):
    """A pick its plan refuses (`picks.plan_pick`), in its sentence: 404 when the run or the point is not
    there, else 409. `study pick` exits 2 on it, and 1 on a refusal of the launch."""


def _refused(exc: Exception) -> RefusedPick:
    from evolvekit.harness import picks

    return RefusedPick(" ".join(str(exc).split()), 404 if isinstance(exc, picks.PickNotFound) else 409)


def pick_plan(root: Path, run: str, id: str, *, gain: Any = (), may_lose: dict[str, str] | None = None,
              goal: Path | None = None, report: Any = ()) -> dict[str, Any]:
    """What a pick of the point `id` of run `run` would check (`PickPlan.to_json()`), and `pick`: the number
    it is to be declared with in the study's ledger (`n`), its place among the picks that count for its
    held-back cases (`ordinal`, "pick 1 of 3"), `allowed` and `finishes` -- true when it finishes the run's
    pick whose check is not finished (`picks.finishes`), whose plan is then the one it was declared with
    (`picks.entry_plan`). Nothing is recorded; `RefusedPick` says why not."""
    from evolvekit.harness import picks

    try:
        run_folder(root, run)
    except AppError as exc:
        raise RefusedPick(str(exc), 404) from None
    try:
        entry = picks.finishes(root, run, id, gain=list(gain), may_lose=may_lose, goal_file=goal, report=list(report))
        if entry is not None:
            try:
                plan = picks.entry_plan(root, entry)
            except (ValueError, KeyError, TypeError) as exc:
                raise picks.PickRefused(f"pick {entry['n']} cannot be read: {exc}") from None
            return {**plan.to_json(), "pick": {"n": entry["n"], "ordinal": entry.get("ordinal") or entry["n"],
                                               "allowed": PICKS_ALLOWED, "finishes": True}}
        plan = picks.plan_pick(root, run, id, gain=list(gain), may_lose=may_lose, goal_file=goal, report=list(report))
        every = picks.entries(root)
    except picks.PickRefused as exc:
        raise _refused(exc) from None
    return {**plan.to_json(), "pick": {"n": 1 + max((e["n"] for e in every), default=0),
                                       "ordinal": 1 + len(picks.counting(root, plan.cases, read=every)),
                                       "allowed": PICKS_ALLOWED, "finishes": False}}


PICK_CLAIM = "picks.launching"
"""In the study folder while a pick is being launched, from before `running` is asked to the run's pending
`launch.json`: made exclusively, so of two sessions that launch at once the second is refused."""

LAUNCHING = "another check of this study is being started; wait for it (evolvekit study wait {study})"


def _stale_claim_taken(path: Path, text: str) -> bool:
    """Take away the claim at `path` that said `text` and was found stale, as `picks._reclaim` takes a lock: it
    is moved aside and looked at again. False when it is not that one any more: another session took the stale
    one first, and what was moved is its new claim, which is put back (never over a newer one)."""
    aside = path.with_name(f"{PICK_CLAIM}.{uuid.uuid4().hex}")
    try:
        os.rename(path, aside)
    except OSError:
        return False  # taken away meanwhile
    try:
        if aside.read_text(encoding="utf-8") == text:
            return True
        try:
            os.link(aside, path)
        except FileExistsError:
            pass
        except OSError:  # a file system without links
            if not path.exists():
                os.rename(aside, path)
        return False
    except OSError:
        return False
    finally:
        aside.unlink(missing_ok=True)


@contextmanager
def _pick_claim(root: Path) -> Iterator[None]:
    """The study's claim on the launch of a pick (`PICK_CLAIM`); refused (409) while another session holds
    it. One left by a session that died is taken over once it is older than `LAUNCH_SLACK_S`: of two sessions
    that find it so at once, one takes it over and the other is refused (`_stale_claim_taken`)."""
    path = root / PICK_CLAIM
    mine = json.dumps({"pid": os.getpid(), "at": _now().isoformat(timespec="seconds"), "token": uuid.uuid4().hex})
    for _attempt in range(2):
        try:
            with open(path, "x", encoding="utf-8") as out:
                out.write(mine)
            break
        except FileExistsError:
            try:
                found = path.read_text(encoding="utf-8")
                age = _now().timestamp() - path.stat().st_mtime
            except (OSError, ValueError):
                continue  # let go of meanwhile: try once more
            if age < LAUNCH_SLACK_S or not _stale_claim_taken(path, found):
                raise AppError(LAUNCHING.format(study=root.name), 409) from None
    else:
        raise AppError(LAUNCHING.format(study=root.name), 409)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def pick(home: Any, root: Path, run: str, id: str, *, gain: Any = (), may_lose: dict[str, str] | None = None,
         goal: Path | None = None, report: Any = ()) -> dict[str, Any]:
    """Check the point `id` of run `run` on the held-back cases: planned (`pick_plan`, `RefusedPick`), then,
    under the study's claim (`_pick_claim`: a second session is refused here), launched at once:
    `job.py --pick ID [roles]`, or `--pick ID --finish N` for the run's pick whose check is not finished. The
    process plans it again under the study's lock, so whatever changed since is refused there: `job.json` and
    `picks.json` stay as they were, and so does `launch.json` (`_launch(restore=True)`). `{"run", "pick": n}`,
    n the number it is to be declared with (`pick_plan`); `study pick --wait` checks that it was."""
    run_dir = run_folder(root, run)
    planned = pick_plan(root, run, id, gain=gain, may_lose=may_lose, goal=goal, report=report)
    said = planned["pick"]
    extra = ["--pick", id, "--finish", str(said["n"])] if said["finishes"] else [
        "--pick", id, *(f"--gain={kpi}" for kpi in gain), *(f"--may-lose={kpi}={text}" for kpi, text in (may_lose or {}).items()),
        *(f"--report={kpi}" for kpi in report),
        *([f"--goal={Path(goal).resolve()}"] if goal is not None else [])]
    with _pick_claim(root):
        if running(root):
            raise AppError("the study is already running", 409)
        with _launch_guard:
            _one_at_a_time(home)
            # A pick only runs the application: nothing in it has a use for a key.
            _launch(home, root, run_dir, extra, with_keys=False, restore=True)
    return {"run": run, "pick": said["n"]}


def resume_final_check(home: Any, root: Path, run: str, seeds: int | None = None) -> dict[str, Any]:
    """The final check of a run again (`job.py --check`): after a stop or a crash, or with `seeds` runs per
    case. Of a run that trades measures only the check of its pick that is not finished, with the runs per
    case the study fixed (`seeds`: 400); without one, 409: no combination is chosen yet, or every pick of the
    run is finished (`execute.ALL_FINISHED`)."""
    from evolvekit.harness import picks

    run_dir = run_folder(root, run)
    if running(root):
        raise AppError("the study is running", 409)
    if run_study_of(root, run_dir).trades:
        try:
            open_ = picks.unfinished(root, run=run)
        except picks.LedgerUnreadable as exc:
            raise AppError(" ".join(str(exc).split()), 409) from None
        if open_ is None:  # every pick of the run finished, else none made yet
            raise AppError(ALL_FINISHED.format(run=run) if picks.finished(root, run) else NOT_CHOSEN, 409)
        if seeds is not None:
            raise AppError(FIXED_SEEDS, 400)
    job = phase(run_dir)
    if is_per_group(run_dir, job):
        raise AppError(PER_GROUP_ALONE, 409)
    if not job.get("search") or (job.get("search") or {}).get("aborted"):
        raise AppError("the search of this run did not finish, so there is nothing to check", 409)
    if not run_study_of(root, run_dir).test:
        raise AppError("the run held no cases back, so there is no final check", 409)
    if seeds is not None and not 1 <= int(seeds) <= len(CHECK_SEEDS):
        raise AppError(f"the final check takes 1 to {len(CHECK_SEEDS)} runs per case", 400)
    if (job.get("final") or {}).get("decision") and _read_twice(_read(run_dir / "confirm" / "final" / "comparison.json")):
        # An answer read twice (the check, then its extension or a recheck): a third read is outside
        # the false-"use" rate the rule was measured at (decision 13b).
        raise AppError(READ_TWICE, 409)
    # The check of a pick is launched under the study's claim, as `pick` launches one: never two at once.
    with _pick_claim(root) if run_study_of(root, run_dir).trades else contextlib.nullcontext():
        if running(root):
            raise AppError("the study is running", 409)
        with _launch_guard:
            _one_at_a_time(home)
            # A check only runs the application: nothing in it has a use for a key.
            # A pick's `--check` may refuse before it begins (finished meanwhile): it puts back the launch it replaced.
            _launch(home, root, run_dir, ["--check"] + (["--seeds", str(int(seeds))] if seeds is not None else []),
                    with_keys=False, restore=run_study_of(root, run_dir).trades)
    return {"run": run}


# ---------------------------------------------------------------------------
# the trade-off of a run, served
# ---------------------------------------------------------------------------

TRADEOFF_WAITS = "The trade-off is drawn when the search ends."
"""Why a run that trades measures has no trade-off yet: it is written when its first search ends (design 8.1)."""
NO_TRADE = "This run does not trade measures."
"""Of a run that searched no trade-off: before trade-offs, of one measure, or goals in order not folded."""
NO_TRADEOFF = "This run has no trade-off to draw."
"""Of a run that trades measures, has ended and has no document, when its status says no reason."""
TORN_TRADEOFF = "The trade-off of this run cannot be read: {error}."
NO_SUCH_GOAL = "There is no trade-off of this run under {goal}."
RERANKED_NO_PICK = ("A pick is checked under the study's own goal; to pick under this one, use evolvekit study pick "
                    "--goal FILE.")
"""Why no point of a re-ranked document is picked from the page (plan v2-1d, decision 6)."""
_RERANKED = re.compile(r"^tradeoff\.([A-Za-z0-9_-]+)\.json$")
"""A re-ranked document's file name (`rerank.document_name`), its goal's name the group."""


def tradeoff(root: Path, run: str, *, goal: str | None = None, document_of: DocumentOf | None = None) -> dict[str, Any]:
    """The trade-off document of `run` as the page draws it: `runs/<run>/tradeoff.json`, or with `goal` the re-ranked
    `tradeoff.<goal>.json` (`goal` the name in it, or the goal file's: `rerank.document_name`), as written, served
    whenever it is on disk, whatever the run does (plan v2-1d, decision 7), with `picks` the study's picks now
    (`verdict.pick_state`, as the verdict document has them), each point's and the start's `n` (its number in the
    Combinations table, None for an id the table has no row for), `others` (`[{goal, says}]`, the run's re-ranked
    documents), `can_pick` and `why_not` (the server's own pick state; on a re-ranked document False and
    `RERANKED_NO_PICK`) and `served` (`{run, goal, written, searching}`: `searching` while a search after the run's
    search ended is launched, before it begins and drops the file). No document: an `AppError` 404 with the sentence why (`TRADEOFF_WAITS`, `NO_TRADE` and
    the fold's reason, the status's `progress.tradeoff.why`, `NO_TRADEOFF`, `NO_SUCH_GOAL`); one that cannot be read
    a 409 (`TORN_TRADEOFF`). Nothing is written. `document_of` reads a run's status document (`build_status`)."""
    from evolvekit.harness import rerank

    root = Path(root)
    run_dir = run_folder(root, run)
    job = phase(run_dir)
    name = rerank.document_name(Path(goal)) if goal else TRADEOFF
    path = run_dir / name
    if not path.is_file():
        if goal:
            raise AppError(NO_SUCH_GOAL.format(goal=goal), 404)
        raise AppError(_no_tradeoff(root, run_dir, job, document_of), 404)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        written = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    except (OSError, ValueError) as exc:
        raise AppError(TORN_TRADEOFF.format(error=" ".join(str(exc).split()).rstrip(".")), 409) from None
    if (not isinstance(document, dict) or not isinstance(document.get("start"), dict)
            or not isinstance(document.get("points"), list) or not all(isinstance(p, dict) for p in document["points"])):
        raise AppError(TORN_TRADEOFF.format(error="it is not a trade-off document"), 409)
    try:
        study = run_study_of(root, run_dir)
    except (OSError, ValueError, HarnessError) as exc:
        raise AppError(f"run {run}: its study.yaml cannot be read: {' '.join(str(exc).split())}", 409) from None
    picked = verdict_doc.pick_state(root, run_dir, study, job, _what(study))
    numbers = _numbers(root, run_dir, job)
    start = document["start"]
    reranked = name != TRADEOFF
    better = document.get("better")
    if isinstance(better, dict):  # said with the numbers the Combinations table gives
        better = {**better, "says": better_sentence(better, lambda i: str(numbers.get(i) if numbers.get(i) is not None else i)),
                  "row": BETTER_ROW}
    return {
        **document,
        **({"better": better} if isinstance(better, dict) else {}),
        "start": {"id": start.get("id"), "n": numbers.get(str(start.get("id"))), **start},
        "points": [{"id": p.get("id"), "n": numbers.get(str(p.get("id"))), **p} for p in document["points"]],
        "picks": picked["picks"],
        "others": _others(run_dir),
        "can_pick": False if reranked else picked["can_pick"],
        "why_not": RERANKED_NO_PICK if reranked else picked["why"],
        "served": {"run": run, "goal": name[len("tradeoff."):-len(".json")] if reranked else None, "written": written,
                   "searching": job.get("phase") in ("starting", "search") and not in_check(run_dir, job.get("phase"))},
    }


def _numbers(root: Path, run_dir: Path, job: dict[str, Any]) -> dict[str, Any]:
    """Each combination's number in the Combinations table of the run (`combinations.core`), its starting point's
    among them; none when the table cannot be read."""
    from evolvekit.app import combinations

    try:
        table = combinations.core(root, run_dir, job)
    except (OSError, ValueError, HarnessError):
        return {}
    numbers = {str(row["id"]): row.get("n") for row in table.get("rows") or [] if isinstance(row, dict)}
    start = table.get("start") or {}
    if start.get("id") is not None:
        numbers[str(start["id"])] = start.get("n")
    return numbers


def _others(run_dir: Path) -> list[dict[str, Any]]:
    """The run's re-ranked documents, `{goal, says}` by their goal's name: `says` the words of their measures
    ("total and items picked"), None for one that cannot be read."""
    found = []
    for path in sorted(run_dir.glob("tradeoff.*.json")):
        match = _RERANKED.match(path.name)
        if match is None or not path.is_file():
            continue
        measures = ((_read(path) or {}).get("goal") or {}).get("measures")
        says = [str(m.get("says") or m.get("kpi")) for m in (measures if isinstance(measures, list) else [])
                if isinstance(m, dict)]
        listed = says[0] if len(says) == 1 else f"{', '.join(says[:-1])} and {says[-1]}" if says else None
        found.append({"goal": match.group(1), "says": listed})
    return found


def _no_tradeoff(root: Path, run_dir: Path, job: dict[str, Any], document_of: DocumentOf | None) -> str:
    """Why the run in `run_dir`, in the state `job`, has no `tradeoff.json`, in a sentence."""
    from evolvekit.harness.study import fold, fold_problem

    searching = job.get("phase") in ("queued", "starting", "search") and not in_check(run_dir, job.get("phase"))
    try:
        study = run_study_of(root, run_dir)
        harness = load_harness(root / "harness")
    except (OSError, ValueError, HarnessError):
        return NO_TRADEOFF
    if searching and not (run_dir / "study.yaml").is_file():
        study = fold(study, harness)  # not compiled yet: its run decides who picks first as `fold` does now
    if not study.trades:
        reason = None
        if not study.measures and len(study.goal) >= 2:  # goals in order not folded; a copy from before the folding
            reason = fold_problem(study, harness)  # that could be folded today has no reason on record
        return f"{NO_TRADE[:-1]}: {reason}." if reason else NO_TRADE
    if searching:
        return TRADEOFF_WAITS
    try:
        said = (((document_of or _status_document)(run_dir) or {}).get("progress") or {}).get("tradeoff") or {}
    except Exception:  # noqa: BLE001 - the sentence is all that is asked; a status that cannot be built has none
        said = {}
    why = str(said.get("why") or "").strip() if said.get("available") is False else ""
    return f"{why[0].upper()}{why[1:].rstrip('.')}." if why else NO_TRADEOFF


def _status_document(run_dir: Path) -> Any:
    from evolvekit.status import build_status

    return build_status(run_dir)


# ---------------------------------------------------------------------------
# reading a run
# ---------------------------------------------------------------------------


def _duration(seconds: float | None) -> str:
    if seconds is None:
        return ""
    seconds = max(0.0, float(seconds))
    if seconds < 90:
        return f"{round(seconds)} s"
    if seconds < 5400:
        return f"{round(seconds / 60)} min"
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


def _goal(study: Study, harness: Harness) -> dict[str, Any]:
    """The goal a run's numbers are in, and its words. Of a trade-off the first
    measure (`kpi`, `direction`, `first` its words), with `says` and `label`
    the words of all of them, and `tradeoff`: no `direction` goes with those.
    Of goals in order searched as a trade-off (`study.fold`) they are said in
    their order: "deliveries per hour, then cost"."""
    if study.trades:
        words = []
        for measure in study.traded:
            try:
                words.append(_in_sentence(resolve_kpi(study, harness, measure.kpi).get("says") or measure.kpi))
            except KeyError:
                words.append(measure.kpi)
        if study.measures:
            says = ", ".join(words[:-1]) + (" and " if words[:-1] else "") + words[-1]
        else:
            says = ", then ".join(words)
        first = study.traded[0]
        return {"kpi": first.kpi, "says": says, "label": says[:1].upper() + says[1:], "direction": first.direction,
                "first": words[0], "tradeoff": True}
    level = study.goal[0] if study.goal else None
    if level is None:
        return {"kpi": "", "says": "the goal", "direction": "lower"}
    try:
        says = resolve_kpi(study, harness, level.kpi).get("says") or level.kpi
    except KeyError:
        says = level.kpi
    return {"kpi": level.kpi, "says": _in_sentence(says), "label": says, "direction": level.direction}


def _card_goal(goal: dict[str, Any]) -> dict[str, Any]:
    """The goal as a card has it: its words and, unless it is a trade-off
    (`tradeoff`), the way that goes with them."""
    return {"says": goal.get("says"), "label": goal.get("label"), "direction": goal.get("direction"),
            **({"tradeoff": True} if goal.get("tradeoff") else {})}


def _in_sentence(label: str) -> str:
    """A label inside a sentence: "Real cost" -> "real cost"; "PyVRP's objective" and "KPI" stay."""
    first = label.split(" ", 1)[0]
    if first[:1].isupper() and first[1:] == first[1:].lower():
        return label[0].lower() + label[1:]
    return label


def _what(study: Study) -> str:
    if study.code is not None:
        return "code change"
    settings, data = bool(study.tuned_settings()), bool(study.data)
    return "combination of settings and data changes" if settings and data else "data changes" if data else "settings"


def _baseline(study: Study, harness: Harness, seed: dict[str, Any] | None) -> str:
    """What the starting point is, in words: "PyVRP's own defaults", "the
    settings in today.json", "the data as it is", or both; for a code study
    "the code at <ref>"."""
    if study.code is not None:
        ref = study.code.from_ref
        return "the files as they were when the run started" if ref == "working" else f"the code at {ref}"
    parts = []
    settings_input = next((n for n, s in harness.inputs.items() if s.provides == "settings"), None)
    params = (seed or {}).get("params") or {}
    if study.tuned_settings() or not study.data:
        if settings_input and study.inputs.get(settings_input):
            parts.append(f"the settings in {Path(study.inputs[settings_input]).name}")
        elif any(c.mode == "fixed" for c in study.settings.values()) or any(
                name in harness.settings and value != harness.settings[name].parameter.default
                for name, value in params.items()):
            parts.append("your starting settings")
        else:
            parts.append(f"{harness.title}'s own defaults")
    if study.data:
        neutral = all(
            (change.mode == "scale" and params.get(name, change.start) == 1)
            or (change.mode == "add" and params.get(name, change.start) == 0)
            for name, change in study.data.items())
        parts.append("the data as it is" if neutral else "your starting data changes")
    return " and ".join(parts)


def _rows(run_dir: Path) -> list[dict[str, Any]]:
    """`runs.jsonl`, pooled with the best's re-evaluations (`leaderboard.read_rows`):
    the best and its figure are the pooled ones. The veto is left to the readers
    that rank (`rank` applies it), as before. Of a run that trades measures,
    under its view, and without scores while that cannot be read."""
    from evolvekit.leaderboard import read_rows

    return read_rows(run_dir, veto=False, strict=False)


def _plan(run_dir: Path, job: dict[str, Any]) -> dict[str, Any]:
    return job.get("plan") or _read(run_dir / "plan.json") or {}


def _moment(raw: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(raw)) if raw else None
    except ValueError:
        return None


def _started(job: dict[str, Any], run_dir: Path) -> datetime | None:
    raw = job.get("started_at") or (_read(run_dir / LAUNCH) or {}).get("started_at")
    try:
        return datetime.fromisoformat(str(raw)) if raw else None
    except ValueError:
        return None


def _continued(job: dict[str, Any]) -> bool:
    """Whether the run's latest session is a continuation with more time
    (`execute.continue_study`): `continued_at` is the session's own
    `resumed_at`; a resume after it, of a continuation that died, is younger."""
    moment = job.get("continued_at")
    return bool(moment) and str(job.get("resumed_at") or moment) <= str(moment)


def _window(job: dict[str, Any], run_dir: Path, hours: float) -> tuple[datetime | None, float]:
    """When the run's time started and how much there is: the run's start
    and `hours` -- or, continued with more time, the continuation and the
    hours added."""
    if _continued(job) and job.get("hours_added"):
        return _moment(job["continued_at"]), float(job["hours_added"])
    return _started(job, run_dir), hours


def _failures_in_words(reasons: list[dict[str, Any]], limit_s: float) -> list[dict[str, Any]]:
    grouped = []
    stopped_at = limit_s * 1.5 + 30  # the stage timeout of a harness run (compile.py)
    for reason in reasons:
        text, count = str(reason.get("failure") or "failed"), int(reason.get("count") or 0)
        low = text.lower()
        if "timed out" in low or "timeout" in low or "no result after" in low:
            text = (f"Did not come back in time: each case gets {_duration(limit_s)}, and a run still going at "
                    f"{_duration(stopped_at)} is stopped")
            todo = ("Your time limit is applied; the application did not keep to it on these runs. A combination with "
                    "such a run counts as failed and the search moves on, so the best result is not affected. "
                    "If most runs do this, the application itself needs a look.")
        elif "exit code 2" in low or "constraint" in low or "invalid" in low:
            if low.strip(". ") == "exit code 2":
                text = "Broke a rule of the study"
            todo = "These combinations broke a rule of the study before solving; the search simply skips them. Nothing to do."
        elif "exit code 3" in low or "cannot read" in low:
            todo = "A case could not be read. Check the cases in step 3."
        else:
            todo = "Runs failed with an error. Show the output to see the message; if every run fails, run the test run again."
        grouped.append({"count": count, "stage": reason.get("stage"), "message": text, "todo": todo})
    return grouped


def _closest(run_dir: Path, finished: bool = False, rows: list[dict[str, Any]] | None = None) -> str:
    """How close the tries came to the starting point when none beat it.
    `rows` are the run's `runs.jsonl` rows when the caller read them already."""
    rows = [r for r in (_rows(run_dir) if rows is None else rows) if _finite(r.get("score"))]
    seed = next((r for r in rows if r.get("operator") == "human-seed"), None)
    tried = [r for r in rows if r.get("operator") != "human-seed" and not r.get("rejected") and not r.get("gated")]
    if seed is None or not tried or not seed["score"]:
        return ""
    best = max(float(r["score"]) for r in tried)  # a score is higher when better, whichever way the goal points
    gap = (float(seed["score"]) - best) / abs(float(seed["score"])) * 100.0
    so_far = "" if finished else " so far"
    return (f" {len(tried)} tried{so_far}; the closest came within {gap:.1f} % of it." if gap > 0.05
            else f" {len(tried)} tried{so_far}; the closest matched it.")


def _on_the_trade_off(progress: dict[str, Any]) -> int:
    """How many combinations the search found on the curve (the status document's
    `progress.tradeoff`): the starting point is none of them."""
    start = (progress.get("baseline") or {}).get("id")
    return sum(1 for i in (progress.get("tradeoff") or {}).get("ids") or [] if i != start)


def _tradeoff_says(count: int) -> str:
    return f"{count} combination{'s' if count != 1 else ''} on the trade-off"


def _tradeoff_line(progress: dict[str, Any], start_words: str, learned: str, finished: bool, final: dict[str, Any], *,
                   checked: bool = False) -> str:
    """What the search of a run that trades measures found, from the status
    document's `progress`: how many combinations there are on the curve and how
    far each measure goes along it, on the cases learned from. It claims no
    more; that no point has been checked it says until one is (`checked`: a
    pick of the run is finished, and the verdict speaks for it)."""
    tradeoff = progress.get("tradeoff") or {}
    unchecked = "" if checked else " No point has been checked."
    if verdict_doc._not_run(final):
        return f"Nothing on the trade-off: {final.get('skipped') or 'the search did not run'}."
    if not tradeoff.get("available"):
        why = tradeoff.get("why")
        return f"Nothing on the trade-off: {why}." if finished and why else f"Nothing on the trade-off{'' if finished else ' yet'}."
    count = _on_the_trade_off(progress)
    if not count:
        return (f"The search found no combination on the trade-off besides {start_words}.{unchecked}"
                if finished else "Nothing on the trade-off yet.")
    reached, without = [], []
    for m in tradeoff.get("measures") or []:
        end, way = (tradeoff.get("best") or {}).get(m["kpi"]) or {}, _better_word(m["direction"])
        gain, pct, says = end.get("gain"), end.get("gain_pct"), _in_sentence(str(m["says"]))
        if not isinstance(gain, (int, float)) or not gain > 0:
            without.append(f"{way} on {says}")
        elif pct is None:
            size, unit = _number(gain), f" {m['unit']}" if m.get("unit") else ""
            reached.append(f"{says} less than 0.0001{unit} {way}" if "e" in size else f"{says} up to {size}{unit} {way}")
        else:
            reached.append(f"{says} up to {pct:.1f} % {way}" if pct >= 0.05 else f"{says} less than 0.1 % {way}")
    none = f"none is {' or '.join(without)}" if without else ""
    far = f"{', '.join(reached)} than {start_words}, {learned}" if reached else f"{none} than {start_words}, {learned}"
    found = f"{'The search found' if finished else 'So far'} {count} combination{'s' if count != 1 else ''}"
    return (f"{found} no other beats on every measure: {far}" + (f"; {none}" if reached and none else "")
            + f".{unchecked}")


def _gated_line(rows: list[dict[str, Any]]) -> str:
    """The combinations that do not count, in a sentence for those that broke a
    rule (a guardrail) and one for those that gave up more of a traded measure than the
    study allows (`at_worst`)."""
    gated = [str(r["gated"]) for r in rows if r.get("gated")]
    gave = [reason for reason in gated if reason.startswith(GIVES_UP)]
    on = list(dict.fromkeys(_in_sentence(reason.split(" on ", 1)[-1]) for reason in gave))
    said = [(len(gated) - len(gave), "broke a rule"), (len(gave), f"gave up too much on {' or '.join(on)}")]
    return " ".join(f"{n} combination{'s' if n != 1 else ''} {did} and {'do' if n != 1 else 'does'} not count."
                    for n, did in said if n)


def _resumed_search(job: dict[str, Any]) -> bool:
    """A live search session after a resume (not a continuation with its own hours): its time is the
    search time left across the run's sessions, as the engine counts it."""
    return job.get("phase") in ("starting", "search") and bool(job.get("resumed_at")) and not _continued(job)


def _session_left(root: Path, run_dir: Path, job: dict[str, Any], started: datetime | None, hours: float, *,
                  timed: bool = True, now: datetime | None = None) -> tuple[float | None, str | None]:
    """The seconds of the live session's time left, and the clock time (`"%H:%M"`) it ends, as its hours say it: for
    a card without a status document (with one, and on the Study page, the end is `progress.end_of`'s).
    From the session's start and its hours (a continuation: from the continuation and the hours
    added); after a resume, the search time left across the run's sessions
    (`scheduler.search_left_s`, as the engine's clock counts it), never from the run's first start;
    a campaign session's at most its window's end (`scheduler.window_left_s`, real seconds on the
    window clock `now`), and then it ends at the earlier of the two. `timed=False`: the hours do not
    end the session (rounds set by hand), so only a window does."""
    from evolvekit.app import scheduler

    real = _now()
    left: float | None = None
    finish = started + timedelta(hours=hours) if started and hours else None
    if timed and started and hours:
        left = max(0.0, hours * 3600 - (real - started).total_seconds())
    if job.get("phase") in ("starting", "search"):
        if timed and _resumed_search(job):
            left = scheduler.search_left_s(run_dir)
            finish = real + timedelta(seconds=left)
        try:
            cap = scheduler.window_left_s(root, run_dir, now=now)
        except Exception:  # noqa: BLE001 - the time left is words; a damaged campaign never breaks a card
            cap = None
        if cap is not None and (left is None or cap < left):
            left, finish = cap, real + timedelta(seconds=cap)
    return left, finish.astimezone().strftime("%H:%M") if finish is not None else None


def _group_folder(run_dir: Path, job: dict[str, Any], group: str | None) -> tuple[str, Path] | None:
    """A per-group run's group to read, `(name, folder)`: `group` (a 404 when
    the run has none of that name), else -- live, stopped or failed -- the
    current group, else the first. None for any other run, or before any
    group was named."""
    if not is_per_group(run_dir, job):
        return None
    dirs = group_dirs(run_dir)
    if group is not None:
        if group not in dirs:
            raise AppError(f"there is no group {group!r} in this run", 404)
        return group, dirs[group]
    current = (job.get("per_group") or {}).get("current")
    if job.get("phase") != "done" and current in dirs:
        # Live, stopped or failed: the group the run is on, or stopped in -- its folder, once it was made,
        # else the last group that has one.
        if (dirs[current] / JOB).is_file():
            return current, dirs[current]
        began = [name for name in dirs if (dirs[name] / JOB).is_file()]
        if began:
            return began[-1], dirs[began[-1]]
        return current, dirs[current]
    first = next(iter(dirs), None)
    return (first, dirs[first]) if first is not None else None


def _group_words(run_dir: Path, job: dict[str, Any], picked: tuple[str, Path] | None) -> dict[str, Any]:
    """`{"name", "index", "count", "order", "current"}` of the group read from a per-group run."""
    order = list(group_dirs(run_dir))
    name = picked[0] if picked else None
    return {"name": name, "index": order.index(name) + 1 if name in order else None, "count": len(order),
            "order": order, "current": (job.get("per_group") or {}).get("current")}


_PER_GROUP_SENTENCES = {
    "starting": "Starting.",
    "search": "Searching for better settings, one kind of case at a time.",
    "check": "Checking the best of a kind of case on the cases its search never saw.",
    "done": "Finished.",
    "stopped": "Stopped.",
}


def status(root: Path, run: str, document_of: DocumentOf, *, now: datetime | None = None,
           group: str | None = None) -> dict[str, Any]:
    """Where a run is, in the words the Running screen uses. The run's own
    study (the copy it keeps) says what it learns from and holds back.
    `now` is the window clock a campaign session's time left is read on
    (default: the home's, `scheduler.clock_of`). A per-group run is read
    from one group's folder (`group`, else the current one while it runs,
    else the first: `_group_folder`), with the run's own phase, a `group`
    (`_group_words`), and no check again, resume or continuation (D37)."""
    run_dir = run_folder(root, run)
    job = phase(run_dir)
    from evolvekit.app.progress import process_gone

    gone = process_gone(run_dir, job)
    if not is_per_group(run_dir, job):
        return _status_at(root, run, run_dir, job, document_of, gone=gone, now=now)
    picked = _group_folder(run_dir, job, group)
    folder = picked[1] if picked is not None and (picked[1] / JOB).is_file() else run_dir
    own = phase(folder) if folder != run_dir else job
    out = _status_at(root, run, folder, own, document_of, gone=gone, now=now)
    words = _group_words(run_dir, job, picked)
    state = job.get("phase")
    if own.get("phase") != state or folder == run_dir:
        out["sentence"] = (_PER_GROUP_SENTENCES.get(str(state))
                           or ("It failed: " + str(job.get("error") or "no reason recorded") + "." if state == "failed"
                               else out["sentence"]))
    if state in ACTIVE and words["name"] and words["name"] == words["current"]:
        out["sentence"] = f"{out['sentence']} Group {words['index']} of {words['count']} ({words['name']})."
    try:
        pinned = run_study_of(root, folder)
        cases = {"training": len(pinned.training), "test": len(pinned.test)}
    except HarnessError:
        cases = None
    if folder != run_dir:  # the group's own events: its dashboard (server: `runs/<id>/groups/<slug>/dashboard/`)
        out["dashboard"] = f"/studies/{root.name}/runs/{run}/groups/{folder.name}/dashboard/"
    if out["rule"] == verdict_doc.rule_words():
        out["rule"] = verdict_doc.PER_GROUP_RULE  # the run's, as its verdict document says it
    out.update({"phase": state, "error": job.get("error"), "group": {**words, "phase": own.get("phase"), "cases": cases},
                "stopping": _stopping(run_dir, job), "can_check": False, "can_resume": False, "can_continue": False})
    return out


def _stopped_says(reason: str) -> str:
    """A stopped run's sentence: "Stopped on request." when that is how its search ended, else why it did after "Stopped."."""
    said = f"{reason[:1].upper()}{reason[1:]}." if reason else ""
    return said if reason.startswith("stopped") else f"Stopped. {said}".rstrip()


def _stopping(run_dir: Path, job: dict[str, Any]) -> bool:
    """Whether a stop request is out for a run that is live. One left from the session before is none for the one that
    starts: its process removes it when it runs."""
    if job.get("phase") not in ACTIVE:
        return False
    try:
        asked = (run_dir / STOP_REQUEST).stat().st_mtime
    except OSError:
        return False
    if job.get("phase") != "starting":
        return True
    launch = _read(run_dir / LAUNCH) or {}
    launched = _moment(launch.get("at") or launch.get("started_at"))
    return launched is None or asked >= _utc(launched).timestamp()


def _stage_cases(stage: dict[str, Any], study: Study) -> int:
    """On how many cases the open stage of a search (the status document's `health.stage`) runs: a quick look
    runs on a few of the study's."""
    per_combination = int(stage.get("runs_planned") or 0) // max(1, int(stage.get("candidates") or 1))
    return max(1, per_combination // max(1, study.limits.runs_per_case)) if per_combination else len(study.training)


def _status_at(root: Path, run: str, run_dir: Path, job: dict[str, Any], document_of: DocumentOf, *,
               gone: bool = False, now: datetime | None = None) -> dict[str, Any]:
    """`status` of the run read from `run_dir` -- the run's folder, or one
    group's folder of a per-group run -- in the phase `job` says. `gone`: the
    run's process is (`progress.process_gone`). What is happening now, what is
    kept and how it ran are `progress.build`'s."""
    from evolvekit.app import progress as progress_now, tries

    study, harness = run_study_of(root, run_dir), load_harness(root / "harness")
    plan = _plan(run_dir, job)
    document = document_of(run_dir) if (run_dir / "events.jsonl").exists() else {}
    health, progress = document.get("health") or {}, document.get("progress") or {}
    rows = _rows(run_dir)  # read once: the seed, the closest try and the gated count all come from here
    goal = _goal(study, harness)
    started, hours = _window(job, run_dir, float(plan.get("hours") or study.budget.hours))
    finished = job.get("phase") in ("done", "stopped", "failed")
    ended = _moment(job.get("finished_at") or job.get("updated_at")) if finished else None
    used = ((ended or _now()) - started).total_seconds() if started else None
    if _resumed_search(job):
        used = tries.reading_of(run_dir).active_s  # the search time of every session, not a week since the start
    picked = verdict_doc.pick_state(root, run_dir, study, job, _what(study)) if study.trades else None
    if picked is not None and job.get("search_finished_at"):
        # A trade-off: its search and the active seconds of its picks' checks, not the days between (decision 16).
        used = verdict_doc.traded_elapsed(run_dir, job, _started(job, run_dir))
    checking = _checking(job, picked)

    generation = (health.get("generation") or {})
    done_rounds = generation.get("last_finished")
    rounds = {"done": max(0, int(done_rounds)) if isinstance(done_rounds, int) else 0,
              "planned": int(plan.get("rounds") or 0)}
    improvement = (progress.get("improvement") or {})
    verdict = improvement.get("verdict")
    # The best so far is one figure everywhere (`verdict.best_so_far`): on the cases learned from, as
    # the verdict's learned-from figure says it -- not the status document's, which is on another base.
    best_now = verdict_doc.best_so_far(run_dir, goal, rows, job) if document else {"id": None, "pct": None}
    pct = best_now["pct"]
    better = _better_word(goal["direction"])
    seed, _ = _seed_and_best(run_dir, document, rows) if document else (None, None)
    start_words = f"the starting point ({_baseline(study, harness, seed)})"
    runs = study.limits.runs_per_case
    learned = (f"on the {len(study.training)} case{'s' if len(study.training) != 1 else ''} the search "
               f"{'learned' if finished else 'learns'} from ({'one run' if runs == 1 else f'{runs} runs'} each)")
    final_state = job.get("final") or {}
    # The verdict's own test for "there is a final check": the comparison it reads must exist.
    checked = (job.get("phase") == "done" and bool(final_state) and not (final_state.get("skipped") or final_state.get("stopped"))
               and verdict_doc._check_of(run_dir, final_state)[0] is not None)
    # Of a trade-off: whether a pick of the run is checked is `job.json`'s word (`final.pick` and its comparison),
    # whatever picks.json says, so the verdict and these lines never disagree.
    pick_checked = (final_state.get("pick") is not None
                    and verdict_doc._check_of(run_dir, final_state)[0] is not None) if goal.get("tradeoff") else False
    if HELD_OPEN in (document.get("errors") or []):
        best_line = HELD_OPEN[:1].upper() + HELD_OPEN[1:] + "."
    elif goal.get("tradeoff"):
        best_line = _tradeoff_line(progress, start_words, learned, finished, final_state,
                                   checked=pick_checked)
    elif pct is None or verdict in ("none", None) or (pct or 0) <= 0:
        best_line = (f"No combination beat {start_words}." if finished
                     else f"No combination has beaten {start_words} yet.") + _closest(run_dir, finished, rows)
    elif not finished:
        # Only the final check says whether it is better: the search picks
        # what did best on its own cases, which flatters it.
        best_line = (f"So far {_pct(pct)} {better} {goal['says']} than {start_words}, {learned}. "
                     "Whether that holds on cases the search never saw, the final check tells.")
    else:
        # A finished run's best is past: the verdict is the answer, or there was no final check.
        best_line = (f"The search's best was {_pct(pct)} {better} {goal['says']} than {start_words}, {learned}. "
                     + ("The final check's verdict is the answer on the cases the search never saw." if checked
                        else "It was not checked on cases the search never saw."))
    levels = (progress.get("levels") or {})
    # Of a trade-off there is no one figure to draw.
    series = [] if goal.get("tradeoff") else [[s.get("elapsed_s"), s.get("improvement_pct")]
                                              for s in progress.get("series") or [] if s.get("elapsed_s") is not None]

    stage = health.get("stage") or {}
    written = writing(run_dir, job) if not stage else None
    # The round being run is the one after the last finished; round 0 is the
    # starting point alone.
    current = done_rounds + 1 if isinstance(done_rounds, int) else (0 if stage else None)
    if job.get("phase") == "check":
        # While the answer is open after the planned runs, the check adds every run the seeds
        # and the time allow at once and reads it again (`execute._extend_check`); `check.seeds`
        # says how many it is on.
        on = int((job.get("check") or {}).get("seeds") or plan.get("check_seeds") or DEFAULT_CHECK_SEEDS)
        if (job.get("check") or {}).get("limited_by") == "cases":
            now_line = (f"The final check: {_runs_word(on)} per case on the held-back cases; more runs would "
                        "not change the answer: it is set by the held-back cases.")
        else:
            now_line = (f"The final check: {_runs_word(on)} per case so far on the held-back cases; "
                        "it adds runs while time remains and the answer is open.")
    elif stage and isinstance(current, int):
        cases = _stage_cases(stage, study)
        on = f"on {cases} case{'s' if cases != 1 else ''}"
        runs = f"{stage.get('runs_done')} of {stage.get('runs_planned')} runs done"
        count = stage.get("candidates") or 0
        now_line = (f"Measuring the starting point {on}: {runs}." if current == 0
                    else f"Round {current}: {count} combination{'s' if count != 1 else ''} {on}, {runs}.")
    elif written:
        # The round's changes are being written, one after another, before any of them runs.
        now_line = f"Writing changes: {written['done']} of {written['planned']}."
    elif job.get("phase") in ("starting", "search"):
        now_line = "Getting ready: preparing the runs."
    else:
        now_line = ""

    waiting = _waiting_for(root) if job.get("phase") == "queued" else ""
    bakeoff_refs = bakeoff_refs_of(run_dir, job)
    stood = _pick_stands(run_dir, job, picked) if goal.get("tradeoff") else None
    sentences = {
        "queued": f"Waiting for '{waiting}' to finish." if waiting else "Waiting for its turn.",
        "starting": "Starting.",
        "search": ("Searching on, with more time." if _continued(job)
                   else "Searching again, from where it stopped." if job.get("resumed_at")
                   else "Searching along the trade-off." if goal.get("tradeoff")
                   else "Searching for better " + ("code" if study.code is not None else _what(study)) + "."),
        "check": ("Checking each branch against the starting point on the held-back cases." if job.get("bakeoff")
                  else f"Checking pick {checking.get('ordinal') or checking['n']} of {PICKS_ALLOWED} on the held-back cases."
                  if checking is not None else "Checking the best on the cases the search never saw."),
        # Whether a pick of a trade-off is checked is `job.json`'s word (`final.pick`), whatever picks.json says.
        "done": ("Finished." if not goal.get("tradeoff") or pick_checked
                 else "Finished: pick a point to check it on the held-back cases." if picked and picked["can_pick"]
                 else "Finished: no point has been checked."),
        "stopped": ("Stopped before the branches were compared." if bakeoff_refs else
                    f"Stopped while checking pick {stood['unfinished']}: the answer stays pick {stood['standing']}'s."
                    if stood is not None else
                    _stopped_says(str((job.get("search") or {}).get("stop_reason") or ""))),
        "failed": "It failed: " + str(job.get("error") or "no reason recorded") + ".",
    }
    gated = sum(1 for r in rows if r.get("gated"))
    rule = verdict_doc.rule_of(run_dir, job, study)
    now_keys = progress_now.build(root, run_dir, job, study=study, plan=plan, document=document, document_of=document_of,
                                  rounds=rounds, ended=ended, gone=gone, now=now)
    # One end (`progress.end_of`): what is left until it, and its clock time.
    left, finish_at = progress_now.left_of(now_keys["eta"])
    if checking is not None and not finished and _pick_left(checking, plan, job)[0] is not None:
        left, finish_at = _pick_left(checking, plan, job)  # a pick's own time, from its session's start
    traded = picked is not None and bool(job.get("search_finished_at"))  # its time is `traded_elapsed`'s (decision 16)
    if gone and now_keys["now_s"] is not None and not traded:
        used = now_keys["now_s"]  # what it ran, as `ran` says it: not the time until somebody looked
    unknown = now_keys["life"]["note"] in ("silent", "gone")
    host = health.get("host") or {}
    busy = host.get("available") and any(s.get("flagged") or s.get("busier_throughout") for s in host.get("stages") or [])
    # A trade-off's pick whose check is not finished, with no process of the run: its check is finished first.
    open_pick = bool(picked and picked["unfinished"]) and job.get("phase") not in ACTIVE and not going(run_dir, job)
    out = {
        "run": run,
        "phase": job.get("phase"),
        "sentence": sentences.get(str(job.get("phase")), ""),
        "error": job.get("error"),
        "time": {"used_s": used, "left_s": left, "finish_at": finish_at, "used": _duration(used),
                 "left": None if unknown else _duration(left),
                 "hours": hours, **{key: now_keys.pop(key) for key in ("now_s", "started_at", "ended_at", "started", "ended")}},
        "rounds": {**rounds, "current": now_keys.pop("current")},
        "goal": goal,
        # The rule that decides, in its own sentence (`verdict.rule_of`), before there is an answer too.
        "rule": rule,
        # What its chance is of (`verdict.rule_note`).
        "rule_note": verdict_doc.rule_note_of(run_dir, job, study, goal) if rule else None,
        # `says` is the figure in `study status`'s words ("6.1 % lower tour length"), so the page never
        # formats it a second way; `id` is the combination it belongs to.
        "best": {"pct": pct, "id": best_now["id"], "says": _best_says(pct, goal), "verdict": verdict, "line": best_line,
                 "levels": levels.get("levels") if levels.get("available") else None,
                 "levels_verdict": levels.get("verdict") if levels.get("available") else None,
                 **{key: now_keys.pop(key) for key in ("found", "steps")}},
        # `stage`, `life`, `eta`, `in_flight`, `runs`, `timeline`, `kept` and `ran` (`progress.build`).
        **now_keys,
        "series": series,
        # What the run's AI spent so far, of its cap (`verdict.ai_spent`); None for a run without AI.
        "spent": verdict_doc.ai_spent(run_dir, study, job),
        # What to hear before and while the study runs, besides the plan: too few held-back cases for a firm answer.
        "notes": plan_notes(len(study.test), traded=study.trades, pick=study.pick),
        # After the first round: how many of the planned rounds the pace so far buys, when fewer (`pace`).
        "pace": pace(progress.get("series") or [], plan, job),
        "now": now_line,
        # Whether it was asked to stop and has not ended yet.
        "stopping": _stopping(run_dir, job),
        # Whether it was ever given more time (`continue_run`): its plan is then not all it was allowed.
        "continued": bool(job.get("continued_at")),
        # While a round's changes are being written: how many of how many (`writing`); else None.
        "writing": written,
        "failures": _failures_in_words((health.get("evaluations") or {}).get("failure_reasons") or [],
                                       float((_read(run_dir / STUDY_RUN) or {}).get("time_limit_s") or study.limits.time_per_case_s)),
        "gated": gated,
        "gated_line": _gated_line(rows),
        "busy_line": ("Other programs kept this computer busy during the study. A run with a time limit then finds a "
                      "little less than it would alone, so close heavy programs while a study runs." if busy else ""),
        "final": job.get("final"),
        "bakeoff": job.get("bakeoff"),
        "bakeoff_refs": bakeoff_refs,
        # A run stopped before its search began has a `search` but no runs, and nothing to check.
        # Nor has a trade-off, but the check of a pick of it that is not finished.
        "can_check": open_pick or (bool(job.get("search")) and job.get("phase") in ("stopped", "failed") and bool(study.test)
                                   and not study.trades and (run_dir / "runs.jsonl").is_file()),
        "can_resume": not open_pick and can_resume(run_dir, job),
        "can_continue": not open_pick and can_continue(run_dir, job),
        "dashboard": f"/studies/{root.name}/runs/{run}/dashboard/",
    }
    if picked is not None:  # a trade-off: the study's picks, and whether a point of this run can be picked now
        out.update({"picks": picked["picks"], "can_pick": picked["can_pick"]})
    if stood is not None:
        # A later pick's check was stopped: the standing pick still answers, in its own line (`picks.used`).
        line = next((entry.get("line") for entry in (picked or {}).get("picks", {}).get("used") or []
                     if entry.get("run") == run and entry.get("n") == (job.get("final") or {}).get("pick")), None)
        out["pick_stopped"] = {**stood, "line": line}
    return out


def _checking(job: dict[str, Any], picked: dict[str, Any] | None) -> dict[str, Any] | None:
    """The run's pick whose check goes now (`job.check.pick`): its entry of `picks.json`, or only `{"n"}`
    when picks.json cannot be read; else None."""
    n = (job.get("check") or {}).get("pick")
    if job.get("phase") != "check" or isinstance(n, bool) or not isinstance(n, int):
        return None
    entry = (picked or {}).get("unfinished")
    return entry if entry is not None and entry["n"] == n else {"n": n}


def _pick_left(entry: dict[str, Any], plan: dict[str, Any], job: dict[str, Any]) -> tuple[float | None, str | None]:
    """The time left of a pick's check that goes, and the clock time it ends: twice the plan's final check
    (`final_check_s`) from the start of the pick's session -- its start, or the run's latest resume when that
    is later (`traded_elapsed` counts the same session) -- as its two reads may take (decision 15)."""
    moments = [m for m in (_moment(entry.get("started_at")), _moment(job.get("resumed_at"))) if m is not None]
    planned = plan.get("final_check_s")
    if not entry.get("started_at") or not moments or isinstance(planned, bool) or not isinstance(planned, (int, float)):
        return None, None
    try:
        start = max(moments)
    except TypeError:  # a time without its zone beside one with it
        return None, None
    finish = start + timedelta(seconds=2 * float(planned))
    try:
        left = max(0.0, (finish - _now()).total_seconds())
    except TypeError:  # a start without its zone
        return None, None
    return left, finish.astimezone().strftime("%H:%M")


# ---------------------------------------------------------------------------
# results
# ---------------------------------------------------------------------------


def _seed_and_best(run_dir: Path, document: dict[str, Any],
                   rows: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """The starting point's row and the best candidate's; `rows` are the run's
    `runs.jsonl` rows when the caller read them already."""
    rows = _rows(run_dir) if rows is None else rows
    seed = next((r for r in rows if r.get("operator") == "human-seed"), None)
    best_id = ((document.get("progress") or {}).get("best") or {}).get("id")
    best = next((r for r in rows if r.get("id") == best_id), None) if best_id else None
    return seed, best


def _read_list(path: Path) -> list[dict[str, Any]]:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [item for item in loaded if isinstance(item, dict)] if isinstance(loaded, list) else []


def _search_evals(run_dir: Path, ids: set[str]) -> list[dict[str, Any]]:
    """The final stage's runs of the candidates `ids` during the search, in
    the shape of the final check's `results.json`."""
    final_stage, evals = None, []
    for event in read_jsonl(run_dir / "events.jsonl"):
        kind = event.get("type")
        if kind == "run_started" and event.get("stages"):
            final_stage = (event["stages"][-1] or {}).get("id")
        elif kind == "eval_finished" and event.get("candidate_id") in ids and event.get("instance"):
            evals.append(event)
    return [{"configuration": e["candidate_id"], "instance": e["instance"], "seed": e.get("seed"), "ok": bool(e.get("ok")),
             "kpis": e.get("kpis") or {}} for e in evals if final_stage is None or e.get("stage") == final_stage]


def _paired(runs: list[dict[str, Any]], start: str, best: str) -> dict[tuple[Any, Any], tuple[dict[str, Any], dict[str, Any]]]:
    """(case, seed) -> the KPIs of the starting point and of the best, where both finished."""
    sides: dict[tuple[Any, Any], dict[str, dict[str, Any]]] = {}
    for run in runs:
        if run.get("ok") and run.get("configuration") in (start, best):
            sides.setdefault((run.get("instance"), run.get("seed")), {})[str(run["configuration"])] = run.get("kpis") or {}
    return {key: (both[start], both[best]) for key, both in sides.items() if start in both and best in both}


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _means(pairs: dict[Any, tuple[dict[str, Any], dict[str, Any]]]) -> tuple[dict[str, float], dict[str, float]]:
    """Every KPI's mean over the pairs, for the starting point and the best."""
    start: dict[str, list[float]] = {}
    best: dict[str, list[float]] = {}
    for before, after in pairs.values():
        for name, value in before.items():
            if _finite(value) and _finite(after.get(name)):
                start.setdefault(name, []).append(float(value))
                best.setdefault(name, []).append(float(after[name]))
    return {k: fmean(v) for k, v in start.items()}, {k: fmean(v) for k, v in best.items()}


def _improvement(start: float | None, best: float | None, direction: str) -> float | None:
    """By how many percent `best` is better than `start`; negative when worse."""
    if not _finite(start) or not _finite(best) or start == 0:
        return None
    change = (best - start) / abs(start) * 100.0
    return -change if direction == "lower" else change


def _by_case(runs: list[dict[str, Any]], start: str, best: str, kpi: str, direction: str) -> list[dict[str, Any]]:
    """The goal per case: the starting point against the best, over the runs where both finished."""
    per_case: dict[str, list[tuple[float, float]]] = {}
    failed: dict[str, int] = {}
    for (case, _seed), (before, after) in _paired(runs, start, best).items():
        if _finite(before.get(kpi)) and _finite(after.get(kpi)):
            per_case.setdefault(str(case), []).append((float(before[kpi]), float(after[kpi])))
    for run in runs:
        if not run.get("ok") and run.get("configuration") in (start, best):
            failed[str(run.get("instance"))] = failed.get(str(run.get("instance")), 0) + 1
    rows = []
    for case in sorted(set(per_case) | set(failed)):
        pairs = per_case.get(case) or []
        before = fmean(p[0] for p in pairs) if pairs else None
        after = fmean(p[1] for p in pairs) if pairs else None
        rows.append({"case": case, "start": before, "best": after, "runs": len(pairs), "failed": failed.get(case, 0),
                     "change_pct": _improvement(before, after, direction)})
    return rows


def _runs_word(count: int) -> str:
    return f"{count} run{'s' if count != 1 else ''}"


def _recheck(final: dict[str, Any], plan: dict[str, Any], comparison: dict[str, Any] | None,
             used_s: float | None = None, *, limited: bool = False) -> dict[str, Any] | None:
    """A final check with twice the runs per case, where that could still
    settle an open answer. The runs done are kept, so it only adds runs; what
    it adds is said against the study's total time. Offered only while the
    answer was read once: after an extension it has had its two reads
    (decision 13b), and a third would say "use" more often than the rule
    promises (`READ_TWICE` says so on the page). Never to a check `limited` by
    its cases (A1.3): more runs would not change it, and the page says to hold
    back more cases."""
    if limited or comparison is None or final.get("state") not in ("unclear", "worse") or _read_twice(comparison):
        return None
    have = len(comparison.get("seeds") or [])
    want = min(2 * have, len(CHECK_SEEDS))
    if want <= have:
        return None
    runs = 2 * len(comparison.get("instances") or []) * (want - have)
    seconds = math.ceil(runs / max(1, int(plan.get("workers") or 1))) * float(plan.get("run_s") or 60.0)
    budget = float(plan.get("hours") or 0) * 3600
    time = ""
    if used_s is not None and budget:
        after = used_s + seconds
        time = (f"The study then takes about {_duration(after)} of its {_duration(budget)}." if after <= budget
                else f"The study then takes about {_duration(after)}: more than its {_duration(budget)}.")
    return {"seeds": want, "seconds": seconds, "over": bool(time) and used_s + seconds > budget,
            "label": f"Check again with {_runs_word(want)} per case instead of {have} (about {_duration(seconds)})",
            "why": (time + " " if time else "") + "More runs per case make each case's number steadier, and the runs "
                   "already done are kept. The range can still widen: with a few cases, it is mostly how much they differ "
                   "that sets it."}


READ_TWICE = ("This answer has had its two reads: the final check added runs while it was open and read it "
              "again. Checking once more would make a lucky \"use\" likelier; for a firmer answer, bring more "
              "cases and start a new study from this result that holds more of them back.")
"""What the page says where a recheck would be offered, after an extension."""


def _read_twice(comparison: dict[str, Any] | None) -> bool:
    """Whether the comparison's answer was read twice already (`looks`; 1 for one written before it said so)."""
    looks = (comparison or {}).get("looks", 1)
    return isinstance(looks, int) and looks >= 2


def _today(root: Path, harness: Harness, change: Any) -> list[float]:
    """The values a data change starts from: its column in the rows it
    selects, on the preview case (the smallest), untouched."""
    lever = harness.levers.get(change.lever)
    path = root / "preview" / "tables.sqlite"
    if lever is None or not change.column or not path.is_file():
        return []
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        table = f"orig_{lever.table}" if f"orig_{lever.table}" in tables else lever.table
        column = '"' + change.column.replace('"', '""') + '"'
        rows = db.execute(f'SELECT DISTINCT {column} FROM "{table}" WHERE {change.where or "1 = 1"} ORDER BY 1 LIMIT 50').fetchall()
    except sqlite3.Error:
        return []
    finally:
        db.close()
    return [float(r[0]) for r in rows if _finite(r[0])]


def _changed_values(values: list[float], mode: str, value: Any) -> list[float]:
    if not _finite(value):
        return []
    return sorted({v * value if mode == "scale" else v + value if mode == "add" else float(value) for v in values})


def _span_text(values: list[float]) -> str:
    texts = [f"{v:,.4g}" for v in (min(values), max(values))]
    return texts[0] if texts[0] == texts[1] else f"{texts[0]}–{texts[1]}"


def _describe_value(value: Any) -> str:
    """A setting's value as people write it: on/off, 1,248,920, 0.923184."""
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float) and math.isfinite(value):
        if value == int(value) and abs(value) < 1e15:
            return f"{int(value):,}"
        return f"{value:,.6g}" if abs(value) >= 1e-4 else f"{value:.3g}"
    return str(value)


def _number(value: Any) -> str:
    """A number as the page shows it: grouped thousands, a few digits."""
    if not _finite(value):
        return "–"
    value = float(value)
    if value == int(value) and abs(value) < 1e15:
        return f"{int(value):,}"
    if abs(value) >= 1000:
        return f"{value:,.1f}"
    return f"{value:.4g}"


def _kpi_help(study: Study, harness: Harness, name: str) -> str:
    """What a KPI means, in the harness's words; a study's own SQL KPI says it in its name."""
    kpi = study.kpis[name]
    if kpi.kind == "harness" and name in harness.kpis:
        return harness.kpis[name].help
    if kpi.kind == "template" and kpi.template in harness.kpi_templates:
        return harness.kpi_templates[kpi.template].help
    return ""


def _summary_text(data: dict[str, Any]) -> str:
    """The result as plain text to paste into a message. A per-group run's
    (`per_group`) leads with the run's own line and advice and each group's
    own line; what follows is the shown group's, and says so."""
    context, final = data["context"], data["final"]
    learned, held = data["cases"]["training"], data["cases"]["test"]
    lines = [f"{data['study']} ({data['harness']}), run {data['run']}"]
    kinds = data.get("per_group")
    of = ""
    if kinds:
        lines.append(f"Answer: {kinds.get('line') or ''} {kinds.get('advice') or ''}".rstrip())
        lines.append("Per kind of case:")
        lines += [f"- {g['name']}: {g.get('line') or ''}" for g in kinds.get("groups") or []]
        of = f" ({kinds['group']})"
        lines.append(f"The rest is the group {kinds['group']}'s alone:")
    elif final.get("advice"):
        lines.append(f"Answer: {final['advice']}")
    if final.get("rule") and not kinds:
        lines.append(str(final["rule"]))
    lines += [
        f"Set-up: {_number(context['time_per_case_s'])} s per case, {_duration(context['hours'] * 3600)} in total; "
        f"the search learned from {len(learned)} case{'s' if len(learned) != 1 else ''}"
        + ("" if not held else f"; {len(held)} held-back case{'s were' if len(held) != 1 else ' was'} not run"
           if (data.get("goal") or {}).get("tradeoff") and not final.get("roles") else
           f" and was checked on {len(held)} held-back case{'s' if len(held) != 1 else ''}") + "."
        + (f" Compared with {context['compared_with']}." if context.get("compared_with") else ""),
        f"Search{of}: {data['headline']}",
        f"Final check{of}: {final['line']}",
    ]
    if data.get("time_note"):
        lines.append(str(data["time_note"]))
    if final.get("why_keep"):  # why a keep whose held-back cases all improved is still keep (persona p4)
        lines.append(str(final["why_keep"]))
    side = []
    for k in data.get("kpis") or []:
        if k["name"] == data.get("goal", {}).get("kpi"):
            continue
        start, best = k["test"]["start"], k["test"]["best"]
        pct = _improvement(start, best, k["direction"])
        if pct is None:
            continue
        unit = f" {k['unit']}" if k.get("unit") else ""
        way = "the same" if abs(pct) < 0.05 else f"{abs((best - start) / abs(start) * 100):.1f} % {'higher' if best > start else 'lower'}, {'better' if pct > 0 else 'worse'}"
        side.append(f"{k['says']} {_number(start)}{unit} -> {_number(best)}{unit} ({way})")
    if side:
        lines.append("Other measures on the held-back cases: " + "; ".join(side) + ".")
    if data.get("rules"):
        lines.append("Rules a combination had to keep: " + "; ".join(data["rules"]) + ".")
    changed = [c for c in data["changed"] if c["changed"]]
    kept = [c for c in data["changed"] if not c["changed"]]
    if changed:
        lines.append("What changed:")
        lines += [f"- {c['label']} ({c['name']}): {c['old_text']} -> {c['new_text']}" for c in changed]
    if kept:
        lines.append("Tried, and kept as they were: " + ", ".join(c["name"] for c in kept) + ".")
    return "\n".join(lines) + "\n"


PER_GROUP_DOWNLOADS = (
    {"name": "settings_by_group", "label": f"Settings per kind of case ({SETTINGS_BY_GROUP})"},
    {"name": "rule", "label": f"Which cases get which settings ({RULE_MD})"},
)
"""The two files of a finished per-group run, beside its group's own downloads."""


def results(root: Path, run: str, document_of: DocumentOf, group: str | None = None) -> dict[str, Any]:
    """The results of a run, as the study it was started with describes them:
    its goal, cases and choices, not today's edited ones. A per-group run's
    are one group's (`group`, else the current one while it runs, else the
    first: `_group_folder`), with `per_group`: the group shown, the run's
    order, its own decision, line, advice and rule, and each group's name,
    cases, decision and line (the verdict document's)."""
    run_dir = run_folder(root, run)
    job = phase(run_dir)
    if not is_per_group(run_dir, job):
        return _results_at(root, run, run_dir, job, document_of)
    picked = _group_folder(run_dir, job, group)
    if picked is None or not (picked[1] / JOB).is_file():
        raise AppError("no group of this run has begun its search yet", 409)
    data = _results_at(root, run, picked[1], phase(picked[1]), document_of)
    document = verdict_doc.build_verdict(root, run)
    data["phase"] = job.get("phase")
    own = (document.get("groups") or {}).get(picked[0]) or {}
    if own.get("decision") == "pending" and data["final"].get("decision") == "use":
        # Held until every kind of case is read (Holm): the page says the document's words, and no figure.
        verdict_doc.withhold_results(data, own, run_study_of(root, picked[1]), load_harness(root / "harness"))
    data["final"]["recheck"] = None  # a per-group run is not checked again (D37)
    data["can_continue"] = False
    if job.get("phase") == "done":
        data["downloads"] = [*PER_GROUP_DOWNLOADS, *data["downloads"]]
    data["per_group"] = {
        "group": picked[0], "order": list(document.get("groups") or {}), "decision": document.get("decision"),
        "line": document.get("line"), "advice": document.get("advice"), "rule": document.get("rule_lines") or [],
        "groups": [{"name": name, "decision": own.get("decision"), "line": own.get("line"),
                    "cases": {"training": (own.get("learned_from") or {}).get("cases"),
                              "test": (own.get("held_back") or {}).get("cases")}}
                   for name, own in (document.get("groups") or {}).items()],
        "by_case": document.get("by_case") or [],
        # Every case of the run with its group, as the run grouped them: the Cases view's badges.
        "case_groups": [{"name": case, "group": name} for name, part in (_run_groups(root, run_dir).get("groups") or {}).items()
                        for case in [*(part.get("training") or []), *(part.get("test") or [])]],
    }
    data["summary_text"] = _summary_text(data)  # the run's own words first, then the group's, named
    return data


def _set_up(run_dir: Path, study: Study, harness: Harness) -> dict[str, Any]:
    """What the run itself recorded of its set-up, in the copy of `study.yaml` it keeps (`study`): `application`
    (`{name, version}`, None when it recorded none), `harness` (`{title, version}`) and `cases` (`{training, test}`).
    All None for a run from before runs kept that copy: today's study is not what it ran with. The harness's own words
    (its title, what it calls the application) are said while its version is the run's, else the name recorded."""
    if not (run_dir / "study.yaml").is_file():
        return {"application": None, "harness": None, "cases": None}
    own = (harness.id, harness.version) == (study.harness_id, study.harness_version)
    path, version = study.application_path, study.application_version
    name = (own and harness.application.label) or re.split(r"[\\/]", path)[-1]
    return {
        "application": {"name": name or None, "version": version or None} if path or version else None,
        "harness": ({"title": harness.title if own else study.harness_id, "version": study.harness_version or None}
                    if study.harness_id else None),
        "cases": {"training": list(study.training), "test": list(study.test)},
    }


def _results_at(root: Path, run: str, run_dir: Path, job: dict[str, Any], document_of: DocumentOf) -> dict[str, Any]:
    """`results` of the run read from `run_dir` -- the run's folder, or one
    group's folder of a per-group run -- in the phase `job` says."""
    from evolvekit.app import combinations  # it reads runs through this module

    study, harness = run_study_of(root, run_dir), load_harness(root / "harness")
    plan = _plan(run_dir, job)
    document = document_of(run_dir) if (run_dir / "events.jsonl").exists() else {}
    goal = _goal(study, harness)
    seed, best = _seed_and_best(run_dir, document)
    picked = verdict_doc.pick_state(root, run_dir, study, job, _what(study)) if study.trades else None
    # The standing pick is `job.json`'s (`final.pick`, with its comparison), whether or not picks.json can be read.
    picked_id = _standing_pick_id(run_dir, job)
    if goal.get("tradeoff"):
        # The first at equal weights is nobody's answer: of a trade-off the best is its standing pick, else none.
        best = next((r for r in _rows(run_dir) if picked_id and str(r.get("id")) == picked_id), None)
    if best is None and job.get("bakeoff"):  # no search, so no status document: the branch the check chose
        best = verdict_doc._best_of(job, _rows(run_dir))
    # One search figure on every surface: `verdict._learned_pct` (the change of the plain averages on the
    # cases learned from), which `verdict.best_so_far` gives the Study page -- never the status document's
    # `improvement.pct`, the mean of the per-case changes (3.8 % where the page said 1.8 %; persona p5, K1).
    learned_pct = verdict_doc._learned_pct(seed, best, goal)
    pct = learned_pct
    what = _what(study)
    # Not checked: the verdict is the only claim (persona p5, J5), so the search's figure says so.
    learned = "on the cases the search learned from, not checked"
    start_words = f"your starting point ({_baseline(study, harness, seed)})"
    if job.get("bakeoff"):
        count = len(job["bakeoff"])
        headline = (f"{count} branch{'es' if count != 1 else ''} checked against {start_words} "
                    "on the held-back cases, with no search.")
    elif verdict_doc._not_run(job.get("final") or {}):
        # Stopped before its first round (persona p5, J1): no search figure, and no "found nothing better".
        reason = str((job.get("final") or {}).get("skipped") or "the search did not run")
        headline = reason[0].upper() + reason[1:] + "."
    elif goal.get("tradeoff") and best is not None:
        # A pick of it was checked: the search's line is what the curve holds, and the verdict speaks for the pick.
        runs = study.limits.runs_per_case
        headline = _tradeoff_line(document.get("progress") or {}, f"the starting point ({_baseline(study, harness, seed)})",
                                  f"on the {len(study.training)} case{'s' if len(study.training) != 1 else ''} the search "
                                  f"learned from ({'one run' if runs == 1 else f'{runs} runs'} each)", True,
                                  job.get("final") or {}, checked=True)
    elif goal.get("tradeoff"):
        headline = NOT_CHECKED
    elif best is None or seed is None:
        headline = "The search has no finished result yet."
    elif best.get("id") == seed.get("id") or not pct or pct <= 0:
        headline = f"No {what} found beat {start_words} {learned}."
    else:
        headline = (f"The best {what} found give{'s' if what.startswith(('combination', 'code')) else ''} {_pct(pct)} "
                    f"{_better_word(goal['direction'])} {goal['says']} than {start_words} {learned}.")
    final_state = job.get("final") or {}
    comparison, check_runs = verdict_doc._check_of(run_dir, final_state)
    baseline = _baseline(study, harness, seed)
    facts = verdict_doc._run_facts(run_dir, job)
    started, used_s = facts["started"], facts["used_s"]
    final = _final_words(job, comparison, goal, what, baseline, picked=picked)
    if final.get("rule"):
        final["rule_note"] = verdict_doc.rule_note_of(run_dir, job, study, goal)
    # No check of a pick again (decision 19): its second read is inside its check.
    final["recheck"] = (_recheck(final, plan, comparison, used_s,
                                limited=(job.get("check") or {}).get("limited_by") == "cases")
                        if job.get("phase") == "done" and not job.get("bakeoff") and not study.trades else None)
    if (job.get("phase") == "done" and not job.get("bakeoff") and not study.trades
            and final.get("state") in ("unclear", "worse") and _read_twice(comparison)):
        final["read_twice"] = READ_TWICE
    if final.get("state") in ("unclear", "worse", "single"):
        final["next"] = ("For a firmer answer: bring more cases (other days or weeks) and start a new study from "
                         "this result that holds more of them back.")
    if picked is not None:  # a trade-off: the roles of its standing pick, and the study's picks
        # Its roles are its comparison's, what it was judged by: readable also when picks.json is not.
        final.update({"roles": verdict_doc.roles_of(comparison) if best is not None else None, "picks": picked["picks"],
                      "pick": final_state.get("pick") if best is not None else None})
    candidate = str(final_state.get("candidate") or "")
    held_start, held_best = _means(_paired(check_runs, BASELINE, candidate)) if candidate else ({}, {})
    seed_id, best_id = str((seed or {}).get("id") or ""), str((best or {}).get("id") or "")
    by_case = verdict_doc._by_case(run_dir, verdict_doc.read_on_goal(goal, comparison, candidate), seed_id, best_id,
                                   candidate, check_runs)

    kpis = []
    for name in study.kpis:
        try:
            resolved = resolve_kpi(study, harness, name)
        except KeyError:
            continue
        def value(row: dict[str, Any] | None) -> Any:
            # A goal measured per case as a share of the start is kept beside
            # its plain mean (`<name>_raw`): people read the plain one.
            measured = (row or {}).get("kpis") or {}
            return measured.get(f"{name}_raw", measured.get(name))

        kpis.append({
            "name": name, "says": resolved.get("says") or name, "unit": resolved.get("unit") or "",
            "help": _kpi_help(study, harness, name), "direction": resolved.get("direction", "lower"),
            "training": {"start": value(seed), "best": value(best)},
            "test": {"start": held_start.get(name), "best": held_best.get(name)},
        })
    guardrails = [{"kpi": g.kpi, "max": g.max, "min": g.min} for g in study.guardrails]
    rules = [c.says for c in study.constraints] + [combinations.guardrail_text(study, harness, g) for g in study.guardrails]

    # Of a trade-off its standing pick's, else none: the starting point's settings are not what its search found.
    changed = ([] if study.trades and best is None
               else verdict_doc.with_ranges(root, run_dir, study, harness, verdict_doc._changed(root, study, harness, seed, best)))
    kinds = {"settings"} if study.tuned_settings() else set()
    if study.data:
        kinds.add("data")
    if study.trades and best is None:
        kinds = set()  # no combination is the study's answer before a pick of it is checked
    downloads = [{"name": name, "label": export.label} for name, export in harness.exports.items() if export.applies_to in kinds]
    downloads.append({"name": "report", "label": "The report as a file (report.html)"})
    compiled = _read(run_dir / STUDY_RUN) or {}
    context = {
        "time_per_case_s": float(compiled.get("time_limit_s") or study.limits.time_per_case_s),
        "hours": float(plan.get("hours") or study.budget.hours),
        "seed": compiled.get("seed"),
        "runs_per_case": study.limits.runs_per_case,
        "tried": facts["tried"],
        "started_at": started.astimezone().strftime("%Y-%m-%d %H:%M") if started else None,
        "took": _duration(used_s) if used_s is not None else None,
        "compared_with": baseline,
        **_set_up(run_dir, study, harness),
    }
    # The headline, the advice, the decision and its numbers are the verdict
    # document's, so the page and `build_verdict` cannot say two things.
    verdict = verdict_doc._document(root, run_dir, study, harness, job, final, comparison, by_case["held"], changed,
                                    facts, learned_pct, baseline=baseline, check_runs=check_runs, picked=picked)
    final["line"], final["advice"] = verdict["line"], verdict["advice"]
    if verdict.get("why_keep"):  # why a keep whose held-back cases all improved is still keep (persona p4, H2)
        final["why_keep"] = verdict["why_keep"]
    # The held-back table's change is the document's: the paired mean over the final check's runs.
    # So is the outcome, not while a check runs: until it ends, nothing says better.
    said = {row["name"]: row for row in verdict["by_case"]}
    live = job.get("phase") in ACTIVE
    by_case["held"] = [{**row, "change_pct": said.get(row["case"], row)["change_pct"],
                        **({"outcome": said[row["case"]]["outcome"]} if row["case"] in said and not live else {})}
                       for row in by_case["held"]]
    if "decision" in final:
        final["decision"] = verdict["decision"]
    for key, name in (("mean", "mean_pct"), ("ci95", "ci95_pct"), ("range90", "range90_pct"), ("worst_pct", "worst_pct"),
                      ("chance", "chance"),
                      ("chance_words", "chance_words")):
        if key in final and name in verdict:
            final[key] = verdict[name]
        elif key in final and job.get("bakeoff"):
            final.pop(key)  # a bake-off with no branch shown ahead: no unnamed branch's figure on the page
    if job.get("bakeoff") and "mean_pct" not in verdict:
        final.pop("levels", None)
        by_case["held"], changed = [], []
        for row in kpis:
            row["test"] = {"start": row["test"]["start"], "best": None}
    data = {
        "run": run, "phase": job.get("phase"), "study": study.name, "harness": harness.title,
        "headline": headline, "improvement_pct": pct, "learned_pct": learned_pct, "goal": goal, "final": final, "kpis": kpis,
        "guardrails": guardrails, "rules": rules, "changed": changed, "downloads": downloads, "by_case": by_case,
        "context": context, "measure": verdict["measure"],
        "best_id": (best or {}).get("id"), "is_seed": bool(best and seed and best.get("id") == seed.get("id")),
        "cases": {"training": list(study.training), "test": list(study.test)},
        "can_continue": can_continue(run_dir, job),
    }
    # how much of the plan ran, what the AI spent, why keep; a warm-started study's line against the harness defaults
    for key in ("how_it_ran", "time_note", "planned", "spent", "why_keep", "against_defaults"):
        if verdict.get(key):
            data[key] = verdict[key]
    # beside the answer: when the best was found, what came near, the held-back cases and every measure on them,
    # why keep when the search showed a gain, the check, what stayed as it was, and the level the figures are of
    data.update({key: verdict[key] for key in ("found", "near", "held_back", "measures", "why_not_search", "check", "unchanged",
                                               "numbers_from") if key in verdict})
    # A pick's `measures` are judged ones (`kpi`, `role`, ...): no row of `kpis` takes an outcome from them.
    compared = {m["name"]: m for m in verdict.get("measures") or [] if "name" in m}
    for row in kpis:
        if row["name"] in compared:
            row.update({key: compared[row["name"]][key] for key in ("change_pct", "outcome")})
    if (verdict.get("converged") or {}).get("line"):
        data["saved_line"] = verdict["converged"]["line"]  # a settled search: where the time it saved went
    if "candidates" in verdict:  # a bake-off: every branch with its own decision and line
        data["candidates"], data["bakeoff"] = verdict["candidates"], job.get("bakeoff")
    data["summary_text"] = _summary_text(data)
    return data


# ---------------------------------------------------------------------------
# downloads
# ---------------------------------------------------------------------------


def _chosen(study: Study) -> None:
    """Refuses a study that trades measures: no one combination is its answer."""
    if study.trades:
        raise AppError(NOT_CHOSEN, 409)


def _standing_pick_id(run_dir: Path, job: dict[str, Any]) -> str:
    """The combination of the run's standing pick as `job.json` has it (`final.pick`, with its comparison there);
    "" without one. It is what the page shows and offers, whether or not picks.json can be read."""
    final = job.get("final") or {}
    if final.get("pick") is None or not final.get("comparison") or not (run_dir / str(final["comparison"])).is_file():
        return ""
    return str(final.get("candidate") or "")


def _best_values(root: Path, run_dir: Path, document_of: DocumentOf) -> dict[str, Any]:
    from evolvekit.harness import picks

    study = run_study_of(root, run_dir)
    standing = picks.answer(root, run_dir.name) if study.trades else None
    if standing is not None:  # a trade-off: the settings of its standing pick (decision 17)
        return dict(standing["settings"])
    if study.trades:
        # picks.json is missing or cannot be read: the pick `job.json` holds, which the page offers the file of.
        picked_id = _standing_pick_id(run_dir, phase(run_dir))
        row = next((r for r in _rows(run_dir) if picked_id and str(r.get("id")) == picked_id), None)
        if row is not None and isinstance(row.get("params"), dict):
            return dict(row["params"])
    _chosen(study)
    document = document_of(run_dir) if (run_dir / "events.jsonl").exists() else {}
    _, best = _seed_and_best(run_dir, document)
    if best is None:
        raise AppError("the run has no result to download yet", 409)
    return dict(best.get("params") or {})


def _export(root: Path, run_dir: Path, name: str, values: dict[str, Any], case: str | None = None) -> bytes:
    """One export of `values`: the file the final check wrote when it is of
    these values, else written now (`execute.write_exports`)."""
    target = str(safe_relative(root, case)) if case else None
    out = export_path(run_dir, name, target)
    if not (out.is_file() and _read(run_dir / "downloads" / "values.json") == values):
        try:
            write_exports(root, run_dir, values, names=[name], case=target)
        except ExportFailed as exc:
            raise AppError(str(exc), 500) from None
    return out.read_bytes()


def _combination_file(root: Path, run_dir: Path, harness: Harness, cid: str) -> tuple[bytes, str, str]:
    """`download`'s answer for one combination's settings file: the harness's export of its values, in a temporary
    folder, so the run's own exports (the best's, in `downloads/`) are not touched. Any run but one that tunes
    settings has no such file. `run_dir` is the run's folder, or one group's, whose name the file then carries:
    every group has a combination of each number."""
    from evolvekit.app import combinations, tries  # they read runs through this module

    values = combinations.values_of(run_dir, cid)
    if "settings_json" not in harness.exports or not run_study_of(root, run_dir).tuned_settings():
        raise AppError("this run has no settings file", 404)
    number = tries.number_of(cid)
    if not values:
        raise AppError(f"the run kept no values of combination {cid if number is None else number}", 404)
    with tempfile.TemporaryDirectory(prefix="evolvekit-") as folder:
        try:
            (out,) = write_exports(root, run_dir, values, names=["settings_json"], folder=Path(folder))
        except ExportFailed as exc:
            raise AppError(str(exc), 500) from None
        body = out.read_bytes()
    name = re.sub(r"[^A-Za-z0-9_-]", "-", cid) if number is None else number
    return body, "application/json", f"{root.name}{_kind_part(run_dir)}-combination-{name}.json"


def _kind_part(run_dir: Path) -> str:
    """What a file of one group's folder is called besides: every group has one of the same name."""
    return f"-{run_dir.name}" if run_dir.parent.name == GROUPS else ""


def download(root: Path, run: str, export: str, document_of: DocumentOf,
             group: str | None = None, combination: str | None = None) -> tuple[bytes, str, str]:
    """`(bytes, content type, file name)` of a download. A per-group run's
    `settings_by_group` and `rule` are the run's own (written now when they
    are missing); its other downloads are one group's (`group`, as `results`
    reads it). `combinations` is the run's combinations as a file
    (`combinations.to_csv`), of a live run too, and of a per-group run's group,
    whose name the file then carries, as one combination's settings file does.
    `settings_json` is the best's, or the one of `combination`."""
    run_dir = run_folder(root, run)
    slug = root.name
    if export == "combinations":
        from evolvekit.app import combinations  # it reads runs through this module

        job = phase(run_dir)
        picked = _group_folder(run_dir, job, group) if is_per_group(run_dir, job) else None
        body = combinations.to_csv(combinations.document(root, run, picked[0] if picked else group))
        return body, "text/csv; charset=utf-8", f"{slug}{_kind_part(picked[1] if picked else run_dir)}-combinations.csv"
    harness = load_harness(root / "harness")
    job = phase(run_dir)
    per_group = {d["name"] for d in PER_GROUP_DOWNLOADS}
    if is_per_group(run_dir, job):
        if export in per_group:
            if job.get("phase") != "done":
                raise AppError("the run has not finished every group yet", 409)
            name = SETTINGS_BY_GROUP if export == "settings_by_group" else RULE_MD
            path = run_dir / "downloads" / name
            if not path.is_file():
                write_group_exports(root, run_dir, verdict_doc.build_verdict(root, run))
            kind = "application/json" if export == "settings_by_group" else "text/markdown; charset=utf-8"
            return path.read_bytes(), kind, f"{slug}-{name.replace('_', '-')}"
        picked = _group_folder(run_dir, job, group)
        if picked is None:
            raise AppError("the run has no result to download yet", 409)
        run_dir = picked[1]
    elif export in per_group:
        raise AppError(f"{export}: only a run per kind of case has it", 404)
    if export == "settings_json" and combination is not None:
        return _combination_file(root, run_dir, harness, combination)
    if export == "report":
        data = results(root, run, document_of, group)
        # The file the result is used through, in the report: the first
        # export that is one file (not the per-case requests).
        attached = None
        if not data["is_seed"]:
            primary = next((d["name"] for d in data["downloads"]
                            if d["name"] not in ("report", "requests", *per_group)), None)
            if primary:
                try:
                    attached = (harness.exports[primary].label, _export(root, run_dir, primary, _best_values(root, run_dir, document_of)).decode("utf-8", "replace"))
                except AppError:
                    attached = None
        return report_html(data, attached).encode("utf-8"), "text/html; charset=utf-8", f"{slug}-report.html"
    if export not in harness.exports:
        raise AppError(f"the harness offers no download {export!r}", 404)
    values = _best_values(root, run_dir, document_of)
    if export == "requests":
        study = run_study_of(root, run_dir)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for case in study.training + study.test:
                archive.writestr(f"{Path(case).stem}-changed.json", _export(root, run_dir, export, values, case))
        return buffer.getvalue(), "application/zip", f"{slug}-changed-requests.zip"
    body = _export(root, run_dir, export, values)
    if export == "data_changes":
        csv = (run_dir / "downloads" / "data_changes.csv")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("data-changes.json", body)
            if csv.is_file():
                archive.writestr("data-changes.csv", csv.read_bytes())
        return buffer.getvalue(), "application/zip", f"{slug}-data-changes.zip"
    names = {"settings_json": (f"{slug}-settings.json", "application/json"),
             "settings_flags": (f"{slug}-settings-flags.txt", "text/plain; charset=utf-8")}
    filename, content_type = names.get(export, (f"{slug}-{export}.out", "application/octet-stream"))
    return body, content_type, filename


def report_html(data: dict[str, Any], attached: tuple[str, str] | None = None) -> str:
    """The results as one self-contained page, for sharing; `attached` is
    (label, text) of the file the result is used through."""
    esc = html.escape
    goal, final, context = data["goal"], data["final"], data["context"]

    def change(pct: float | None) -> str:
        if pct is None:
            return "–"
        if abs(pct) < 0.05:
            return "the same"
        word = "lower" if (pct > 0) == (goal["direction"] == "lower") else "higher"
        return f"<span class='{'up' if pct > 0 else 'down'}'>{abs(pct):.1f} % {word}</span>"

    def case_table(rows: list[dict[str, Any]]) -> str:
        body = "".join(
            f"<tr><td>{esc(str(c['case']))}"
            + (f"<div class='help'>{c['failed']} run{'s' if c['failed'] != 1 else ''} did not finish</div>" if c["failed"] else "")
            + f"</td><td class='n'>{_number(c['start'])}</td><td class='n'>{_number(c['best'])}</td><td class='n'>{change(c['change_pct'])}</td></tr>"
            for c in rows)
        return ("<div class='card wrap'><table><thead><tr><th>Case</th><th class='n'>Start</th><th class='n'>Best</th>"
                f"<th class='n'>Change</th></tr></thead><tbody>{body}</tbody></table></div>")

    # A trade-off has no one combination that could be listed, or whose changes could be, and no final check --
    # until a pick of it is checked (`final.roles`): then it is reported as the check of that point.
    traded = bool(goal.get("tradeoff")) and not final.get("roles")
    kpi_rows = "".join(
        f"<tr><td>{esc(k['says'])}{' (' + esc(k['unit']) + ')' if k['unit'] else ''}"
        f"<div class='help'>{esc(k.get('help') or '')} {'Lower' if k['direction'] == 'lower' else 'Higher'} is better.</div></td>"
        f"<td class='n'>{_number(k['training']['start'])}</td>"
        + ("" if traded else f"<td class='n'>{_number(k['training']['best'])}</td>"
           f"<td class='n'>{_number(k['test']['start'])}</td><td class='n'>{_number(k['test']['best'])}</td>") + "</tr>"
        for k in data["kpis"]
    )
    kpi_head = (
        '<tr><th rowspan="2">Measure</th><th class="n group">Cases the search learned from</th></tr>\n'
        '<tr><th class="n">Start</th></tr>' if traded else
        '<tr><th rowspan="2">Measure</th><th class="n group" colspan="2">Cases the search learned from</th>'
        '<th class="n group" colspan="2">Held-back cases</th></tr>\n'
        '<tr><th class="n">Start</th><th class="n">Best</th><th class="n">Start</th><th class="n">Best</th></tr>')
    changed_rows = "".join(
        f"<tr><td>{esc(c['label'])} <code>{esc(c['name'])}</code><div class='help'>{esc(c['help'])}</div></td><td>{esc(c['old_text'])}</td>"
        f"<td>{'<b>' if c['changed'] else ''}{esc(c['new_text'])}{'</b>' if c['changed'] else ''}</td></tr>"
        for c in data["changed"]
    )
    by_case = ""
    if data["by_case"]["held"]:
        by_case += "<h3>Held-back cases</h3>" + case_table(data["by_case"]["held"])
    if data["by_case"]["learned"]:
        by_case += "<h3>Cases the search learned from</h3>" + case_table(data["by_case"]["learned"])
    if by_case:
        label = goal.get("label") or goal["says"]
        named = f" ({data['per_group']['group']})" if data.get("per_group") else ""
        by_case = f"<h2>{esc(label[:1].upper() + label[1:])}, case by case{esc(named)}</h2>" + by_case
    facts = [("Time per case", _duration(context["time_per_case_s"])), ("Time for the study", _duration(context["hours"] * 3600))]
    if data.get("how_it_ran"):
        # Fewer rounds ran than planned: its sentence says what ran, and replaces the count, as in the Markdown.
        facts.append(("How it ran", str(data["how_it_ran"])))
        if data.get("time_note"):
            facts.append(("Time limit", str(data["time_note"])))
    else:
        # The starting point is no combination the search tried: "0, plus today's settings" for a search
        # that did not run, as the Markdown counts it (fix round 1, M5).
        facts.append(("Combinations tried", f"{context['tried'] - 1}, plus today's settings" if isinstance(context["tried"], int)
                      and context["tried"] >= 1 else str(context["tried"])))
    if data.get("time_note") and not data.get("how_it_ran"):
        facts.append(("How it ran", str(data["time_note"])))  # a time below the harness's own (persona p5, K2)
    if data.get("saved_line"):
        facts.append(("Time saved", str(data["saved_line"])))  # a settled search: where the time it saved went
    if context.get("took"):
        facts.append(("It took", context["took"]))
    if context.get("started_at"):
        facts.append(("Started", context["started_at"]))
    facts_html = "".join(f"<div><div class='k'>{esc(k)}</div><div class='v'>{esc(v)}</div></div>" for k, v in facts)
    seeds = final.get("seeds")
    rule_note = f"<div class='help' style='margin-top:6px'>{esc(str(final['rule']))}</div>" if final.get("rule") else ""
    against = data.get("against_defaults") or {}
    if against.get("line"):  # a warm-started study: the same runs against the harness defaults, beside the answer
        rule_note = (f"<div style='margin-top:10px'>{esc(str(against['line']))}</div>"
                     + (f"<div class='help'>{esc(str(against['note']))}</div>" if against.get("note") else "") + rule_note)
    check_note = (f"<p class='help'>The best and the starting point, each run {'once' if seeds == 1 else f'{seeds} times'} on every "
                  "held-back case: cases the search never saw.</p>") if seeds else ""
    rules_html = ("<h2>Rules a combination had to keep</h2><div class='card'><ul>"
                  + "".join(f"<li>{esc(rule)}</li>" for rule in data.get("rules") or []) + "</ul></div>") if data.get("rules") else ""
    learned = ", ".join(Path(c).stem for c in data["cases"]["training"])
    held = ", ".join(Path(c).stem for c in data["cases"]["test"]) or "none"
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    kinds = data.get("per_group")
    # The verdict is the only claim (persona p5, J5): its line and advice lead; the search's figure follows,
    # on the cases the search learned from and not checked -- for a run that never searched, not at all.
    headline, advice, state, of = final.get("line") or "", final.get("advice") or "", final.get("state"), ""
    search_html = ("" if final.get("not_run") or data["headline"] == headline
                   else f"<div class='card search'>{esc(data['headline'])}</div>")
    kinds_html = ""
    if kinds:
        # A run per kind of case: the verdict is the run's own; every figure below is one group's, named.
        headline, advice = kinds.get("line") or "", kinds.get("advice") or ""
        state = {"use": "confirmed", "single": "single"}.get(str(kinds.get("decision")), "unclear")
        of = f" of {kinds['group']}"
        rows = "".join(f"<li><b>{esc(str(g['name']))}</b>: {esc(str(g.get('line') or ''))}</li>"
                       for g in kinds.get("groups") or [])
        rule = "".join(f"<li>{esc(line)}</li>" for line in kinds.get("rule") or [])
        kinds_html = (f"<h2>Per kind of case</h2><div class='card'><ul>{rows}</ul></div>"
                      + (f"<h3>Which cases get which settings</h3><div class='card'><ul>{rule}</ul></div>" if rule else "")
                      + f"<h2>The group {esc(kinds['group'])}</h2><p class='help'>Everything below is the group "
                      f"{esc(kinds['group'])}'s alone: its search, its final check and its figures.</p>")
    changed_html = "" if traded else (
        f"<h2>What changed{esc(of)}</h2>\n<div class=\"card wrap\"><table><thead><tr><th>What</th><th>Before</th><th>Now</th></tr>"
        f"</thead><tbody>{changed_rows}</tbody></table></div>")
    # The verdict's line leads the page: the final check's card says it again only for one group of a run per
    # kind of case (whose own line it is), or when there is no account of the runs to give instead.
    final_words = esc(final["line"]) if kinds or not check_note else ""
    check_html = "" if traded else (
        f"<h2>The final check{esc(of)}</h2>\n"
        f"<div class=\"card final\" data-state=\"{esc(str(final.get('state')))}\">{final_words}{check_note}</div>")
    # The file's own name only when the verdict says use it; else what it is (persona p5, J5).
    use_it = (str(kinds.get("decision")) == "use" if kinds
              else final.get("state") == "confirmed" and final.get("decision", "use") == "use")
    if attached and not use_it:
        attached_html = ("<h2>Settings found, not recommended (the verdict says keep today's)</h2>"
                         f"<p class='help'>{esc(attached[0])}, as the search found them.</p>"
                         f"<div class='card'><pre>{esc(attached[1])}</pre></div>")
    else:
        attached_html = (f"<h2>{esc(attached[0])}</h2><div class='card'><pre>{esc(attached[1])}</pre></div>" if attached else "")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(data['study'])}: results</title>
<style>
:root {{ color-scheme: light dark; --ink:#0b0b0b; --ink-2:#52514e; --page:#f6f6f3; --surface:#fff; --hair:rgba(11,11,11,.12); --good:#006300; --bad:#b42525; --warn:#9a6600; }}
@media (prefers-color-scheme: dark) {{ :root {{ --ink:#fff; --ink-2:#c3c2b7; --page:#0d0d0d; --surface:#1a1a19; --hair:rgba(255,255,255,.14); --good:#4fd14f; --bad:#ef6a6a; --warn:#fab219; }} }}
body {{ margin:0; background:var(--page); color:var(--ink); font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
main {{ max-width:880px; margin:0 auto; padding:32px 20px 64px; }}
h1 {{ font-size:24px; margin:0 0 4px; }} h2 {{ font-size:17px; margin:32px 0 8px; }} h3 {{ font-size:15px; margin:18px 0 6px; }}
.meta {{ color:var(--ink-2); font-size:13px; }}
.card {{ background:var(--surface); border:1px solid var(--hair); border-radius:12px; padding:16px 18px; margin-top:12px; }}
.headline {{ font-size:18px; font-weight:600; }}
.advice {{ margin-top:10px; font-weight:600; }}
.advice[data-state=confirmed] {{ color:var(--good); }} .advice[data-state=worse] {{ color:var(--bad); }} .advice[data-state=unclear], .advice[data-state=single] {{ color:var(--warn); }}
.final[data-state=confirmed] {{ border-left:4px solid var(--good); }} .final[data-state=worse] {{ border-left:4px solid var(--bad); }}
.final[data-state=unclear], .final[data-state=single] {{ border-left:4px solid var(--warn); }}
.facts {{ display:grid; gap:12px; grid-template-columns:repeat(auto-fill, minmax(150px, 1fr)); margin-top:14px; }}
.facts .k {{ color:var(--ink-2); font-size:13px; }} .facts .v {{ font-size:18px; font-weight:650; }}
table {{ width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; }}
th, td {{ text-align:left; padding:8px 6px; border-bottom:1px solid var(--hair); vertical-align:top; }}
th {{ font-size:12px; color:var(--ink-2); font-weight:600; }} .n {{ text-align:right; }} th.group {{ text-align:center; border-bottom:0; }}
.help {{ color:var(--ink-2); font-size:12px; }}
.up {{ color:var(--good); font-weight:600; }} .down {{ color:var(--bad); font-weight:600; }}
.wrap {{ overflow-x:auto; }}
pre {{ white-space:pre-wrap; word-break:break-word; margin:0; font:13px/1.5 ui-monospace,Consolas,monospace; }}
</style></head><body><main>
<h1>{esc(data['study'])}</h1>
<div class="meta">{esc(data['harness'])} · run {esc(data['run'])} · report made {generated}</div>
<div class="card"><div class="headline">{esc(headline)}</div>
<div class="advice" data-state="{esc(str(state))}">{esc(advice)}</div>{rule_note}</div>
{kinds_html}
<div class="facts">{facts_html}</div>
{f"<h2>The search{esc(of)}</h2>{search_html}" if search_html else ""}
{check_html}
{by_case}
<h2>Every measure{esc(of)}</h2>
<div class="card wrap"><table><thead>{kpi_head}</thead>
<tbody>{kpi_rows}</tbody></table></div>
{changed_html}
{rules_html}
{attached_html}
<p class="meta">The search learned from: {esc(learned)}. {"Held back, and not run" if traded else "Held back for the final check"}: {esc(held)}.</p>
</main></body></html>
"""


# ---------------------------------------------------------------------------
# the home card, and a study from a result
# ---------------------------------------------------------------------------


def state_line(root: Path, study: Study, document_of: DocumentOf | None = None, *,
               now: datetime | None = None) -> dict[str, Any]:
    """`_state_line`, and a study with a schedule's `campaign` (`scheduler.campaign_state`, on the
    window clock `now`: default the home's, `scheduler.clock_of`). Between windows -- the campaign
    armed and its latest run not active, absent or stopped by a window's end -- the card is a
    `campaign` card: `line` the campaign's words, its first word in lower case (D20)."""
    from evolvekit.app import scheduler

    root = Path(root)
    if study.schedule is not None and now is None:
        now = scheduler.clock_of(root.parent.parent).now()
    card = _state_line(root, study, document_of, now=now)
    campaign = scheduler.campaign_state(root, study, now=now) if study.schedule is not None else None
    if campaign is None:
        return card
    card["campaign"] = campaign
    if campaign["state"] == "armed" and card.get("kind") in ("draft", "stopped"):
        stored = scheduler.read_campaign(root) or {}
        between = card["kind"] == "draft" or (card.get("run") and stored.get("stopped_by_window") == card["run"])
        if between:
            line = campaign["line"][:1].lower() + campaign["line"][1:]
            if card["kind"] == "draft":
                return {"kind": "campaign", "line": line, "first": True, "step": card.get("step"), "what": card.get("what"),
                        "campaign": campaign}
            return {**card, "kind": "campaign", "line": line}
    return card


def _state_line(root: Path, study: Study, document_of: DocumentOf | None = None, *,
                now: datetime | None = None) -> dict[str, Any]:
    """The home card's state in a few words: "draft · step 4 of 7", "running ·
    round 2 of 6 · 1 h 10 min left · 3.2 % lower real cost so far, not checked yet" (the round only with
    `document_of`, and then the time left is the Study page's; without it, the hours', and none when the rounds
    were set by hand), "finished · probably better: 3.1 %
    lower real cost", "finished · not proven on the held-back cases". A draft
    is `study` as it is today; a run is described by the study it was
    started with (the copy the latest run keeps). Besides the words, the
    facts the page draws the card from (`run_line`)."""
    dirs = _run_dirs(root)
    if not dirs:
        return {"kind": "draft", "line": f"draft · step {max(1, min(study.step, 7))} of 7",
                "step": max(1, min(study.step, 7)), "what": _kind_of(study)}
    card = run_line(root, study, dirs[-1], document_of, now=now)
    earlier = earlier_use(root, card)  # a later run must not hide an earlier use
    if earlier is not None:
        card["earlier"] = earlier
    return card


def _kind_of(study: Study | None) -> str:
    """"settings", "data", "both" or "code": what a study changes, for "keep today's settings"."""
    if study is None:
        return "settings"
    if study.code is not None:
        return "code"
    settings, data = bool(study.tuned_settings()), bool(study.data)
    return "both" if settings and data else "data" if data else "settings"


def _check_progress(run_dir: Path, job: dict[str, Any], plan: dict[str, Any], study: Study | None,
                    reading: Any = None) -> dict[str, int] | None:
    """How far the final check is: runs finished of runs planned (the
    starting point and the best, on every held-back case, `seeds` times each),
    counted from the check's own event log since its last stage began
    (`confirm/<label>/`: a pick's check has its own label, `check.label`): one
    run of one combination on one case counts once, however often it was tried,
    and a result kept from an earlier read when the stage takes it again.
    `reading` is that log's (`tries.reading_of`) when the caller has it."""
    from evolvekit.app import tries

    seeds = int((job.get("check") or {}).get("seeds") or plan.get("check_seeds") or 0)
    cases = len(study.test) if study is not None else 0
    if not cases or not seeds:
        return None
    done = (reading or tries.reading_of(run_dir / "confirm" / _check_label(job))).stage_done
    planned = (1 + len(job.get("bakeoff") or [None])) * cases * seeds  # the starting point and each candidate
    return {"done": min(done, planned), "planned": planned}  # never more than the runs it is on now


def _check_label(job: dict[str, Any]) -> str:
    """The folder under `confirm/` of the run's check: `final`, or a pick's own (`pick-<n>`)."""
    label = str((job.get("check") or {}).get("label") or "final")
    return label if _RUN.match(label) else "final"


def _rounds_by_hand(plan: dict[str, Any], study: Study | None) -> bool:
    """Whether the run's rounds were set by hand (`plan: {auto: false, generations: …}`):
    then the rounds stop the search, and the hours are only an upper bound."""
    if "adjusted" in plan:
        return bool({"rounds", "generations"} & set(plan.get("adjusted") or ()))
    chosen = getattr(study, "plan", None) or {}
    return not chosen.get("auto", True) and bool({"rounds", "generations"} & set(chosen))


WRITING_TAIL = 256 * 1024
"""How much of the end of `events.jsonl` `writing` reads: a round's writing phase is a
`generation_started` and one `candidate_bred` per child, a few hundred bytes each."""


def writing(run_dir: Path, job: dict[str, Any]) -> dict[str, int] | None:
    """While a round's changes are being written, before any of them runs:
    `{"done", "planned"}`, the round's `candidate_bred` events since its
    `generation_started` (each child written, or given up on) of its
    `children_planned`. None outside a search, for the starting point's round,
    once the round's runs started (`stage_started`), or when the round began
    before the end of the log `WRITING_TAIL` reads. Read from the end of the
    run's own event log, which every child's writing appends to."""
    if job.get("phase") != "search":
        return None
    plan = job.get("plan") or {}
    if "ai_change_s" in plan and not float(plan.get("ai_change_s") or 0) > 0:
        return None  # a study that writes no AI changes: its children are drawn in an instant (persona p5, J6)
    path = run_dir / "events.jsonl"
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - WRITING_TAIL))
            tail = handle.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None
    done, by_ai = 0, False
    for line in reversed(tail if size <= WRITING_TAIL else tail[1:]):  # the first line may be cut
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get("type") if isinstance(event, dict) else None
        if kind in ("stage_started", "generation_finished", "run_finished"):
            return None
        if kind == "candidate_bred":
            done += 1
            by_ai = by_ai or str(event.get("operator") or "") not in MODEL_FREE_OPERATORS
        elif kind == "generation_started":
            planned = event.get("children_planned")
            if not isinstance(event.get("generation"), int) or event["generation"] < 1 or not isinstance(planned, int):
                return None
            if done and not by_ai:
                return None  # every child so far was drawn without the AI: nothing is being written
            return {"done": min(done, planned), "planned": planned}
    return None


def pace(series: list[dict[str, Any]], plan: dict[str, Any], job: dict[str, Any]) -> dict[str, Any] | None:
    """After the first round of a live search: how many of the planned rounds
    the time will buy at the pace so far, `{"rounds", "planned", "line"}` --
    "At this pace the time buys about 2 of the 11 planned rounds." -- when that is
    fewer than planned; else None. `series` is the status document's
    `progress.series` (each round's `generation` and the active seconds when it
    ended, `elapsed_s`). The search stops on time as `RunStop.before_generation`
    does: no round is started that the longest of the last two would not let
    finish within `plan.max_hours`. None for a run whose rounds were set by hand
    (they, not the hours, stop it), continued or resumed (its plan is not this
    session's), or not searching. It claims nothing about any result.

    A run that re-plans after every round (`plan.replan`, A4) writes
    `plan.rounds_done` and `plan.rounds_left` into `job.json`: then those give
    the rounds (one source for the number); a run from before it keeps the
    reading of the series. The two count differently: `rounds_left` divides
    the search time left by the median round (its evaluation plus the AI's
    measured seconds per child), while the series reading -- like the
    search's own stop, `RunStop.before_generation` -- uses the longest of the
    last two rounds. So `rounds_left` is "about": after a slow round the
    search may start one round fewer than it says."""
    if job.get("phase") != "search" or _continued(job) or job.get("resumed_at") or job.get("bakeoff"):
        return None
    if {"rounds", "generations"} & set(plan.get("adjusted") or ()):
        return None
    planned = plan.get("rounds")
    limit = plan.get("max_hours")
    limit_s = float(limit) * 3600.0 if isinstance(limit, (int, float)) else float(plan.get("search_s") or 0.0)
    if not isinstance(planned, int) or planned <= 0 or limit_s <= 0:
        return None
    left, done_so_far = plan.get("rounds_left"), plan.get("rounds_done")
    if isinstance(left, int) and not isinstance(left, bool):
        rounds = (done_so_far if isinstance(done_so_far, int) else 0) + left
        return _pace_of(rounds, planned)
    ends = {int(s["generation"]): float(s["elapsed_s"]) for s in series
            if isinstance(s.get("generation"), int) and isinstance(s.get("elapsed_s"), (int, float))}
    done = sorted(g for g in ends if g >= 1 and g - 1 in ends)
    if not done:
        return None
    last = done[-1]
    longest = max(ends[g] - ends[g - 1] for g in done[-2:])
    if longest <= 0:
        return None
    return _pace_of(last + max(0, math.floor((limit_s - ends[last]) / longest)), planned)


def _pace_of(rounds: int, planned: int) -> dict[str, Any] | None:
    """`pace`'s answer for `rounds` of the `planned`: None when they buy the plan."""
    if rounds >= planned:
        return None
    return {"rounds": rounds, "planned": planned,
            "line": f"At this pace the time buys about {rounds} of the {planned} planned round{'s' if planned != 1 else ''}."}


def _best_says(pct: float | None, goal: dict[str, Any]) -> str | None:
    """The best so far in `study status`'s words, "6.1 % lower tour length"; None until it beats the
    starting point. Not "better": nothing claims that before the final check does."""
    if not isinstance(pct, (int, float)) or pct <= 0:
        return None
    return f"{_pct(pct)} {_better_word(goal.get('direction') or 'lower')} {goal.get('says') or 'the goal'}"


_FINISHED_CARDS: dict[tuple[Any, ...], dict[str, Any]] = {}
"""Finished runs' cards without a status document (`run_line`), by `_finished_key`: what the runs route
(asked every few seconds by an open Study page) would otherwise read from every paired run each time."""
_FINISHED_LOCK = threading.Lock()
_FINISHED_MAX = 512


def _stamp(path: Path | None) -> tuple[int, int] | None:
    try:
        stat = path.stat() if path is not None else None
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size) if stat is not None else None


def _finished_key(run_dir: Path, job: dict[str, Any]) -> tuple[Any, ...]:
    """What a finished run's card is made of: its job (as `phase` read it), and as file stamps its final
    check's comparison and runs, the copy of the study it kept and the study's `picks.json` (a pick in
    another run changes how many are left). A check run again, or a job rewritten, is a new key."""
    final = job.get("final") or {}
    comparison = run_dir / str(final["comparison"]) if final.get("comparison") else None
    return (str(run_dir), json.dumps(job, sort_keys=True, default=str), _stamp(comparison),
            _stamp(comparison.parent / "results.json") if comparison is not None else None,
            _stamp(run_dir / "study.yaml"), _stamp(run_dir / PR_RECORD), _stamp(run_dir.parent.parent / "picks.json"))


def run_line(root: Path, study: Study | None, run_dir: Path, document_of: DocumentOf | None = None, *,
             now: datetime | None = None) -> dict[str, Any]:
    """`_run_line`; a finished run's card without a status document is read once and then kept while
    the files it is made of stay as they are (`_finished_key`): the runs route asks for it every few seconds."""
    job = phase(run_dir)
    line_of = _per_group_line if is_per_group(run_dir, job) else _run_line
    if document_of is not None or job.get("phase") != "done":
        return line_of(root, study, run_dir, document_of, job, now=now)
    key = _finished_key(run_dir, job)
    with _FINISHED_LOCK:
        kept = _FINISHED_CARDS.get(key)
    if kept is not None:
        return json.loads(json.dumps(kept))  # a copy: no caller changes the kept card
    card = line_of(root, study, run_dir, None, job)
    with _FINISHED_LOCK:
        if len(_FINISHED_CARDS) >= _FINISHED_MAX:
            _FINISHED_CARDS.clear()
        _FINISHED_CARDS[key] = json.loads(json.dumps(card))
    return card


def _run_line(root: Path, study: Study | None, run_dir: Path, document_of: DocumentOf | None,
              job: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """One run's state in the card's few words (`state_line`): `kind`, `run`,
    `line`, and a `tone` where the news is bad or open. The run is described
    by the study it was started with; `study` (today's) is the fallback for a
    run that kept no copy. Without `document_of`, a running run's line says
    how much time is left of its hours but not how far it got: that reads the
    run's status document, which a list of runs need not pay for. With it,
    `left_s` and `finish_at` are the Study page's one end (`progress.end_of`).

    The facts the page draws a card from ride along: `phase`, `rounds`
    (done, planned), `what` (settings, data or both), and by state
    `finish_at`, `left_s`, `hours`, `continued`, `best_pct`, `check`,
    `waiting_for`; for a finished run its `decision` (use, keep, worse,
    single, skipped) with `mean`, `ci95`, `range90` (the range a person is
    shown; None for a comparison written before A1), `chance` and `n` held-back cases,
    and `same` (no figures: "finished · no difference in any run") when every
    run gave exactly the starting point's result -- for a bake-off, every
    branch's; `branch`, what `study pr` made for it (`branch_of`); `check_stopped` for a final check
    stopped before it decided.
    `best_pct` is `verdict.best_so_far`'s figure, `best_says` that figure in words; a run that trades
    measures has neither, and `tradeoff_says` in their place, how many combinations its trade-off has."""
    state = job.get("phase")
    try:
        study = run_study_of(root, run_dir)
        goal = _goal(study, load_harness(root / "harness"))
    except Exception:  # noqa: BLE001 - a card must render even for a damaged study
        goal = {"says": "the goal", "direction": "lower"}
    plan = _plan(run_dir, job) or {}
    # How far a run got is read from its status document, which is not free on a long run: only for a
    # card that shows it (running, stopped, failed), never for a finished one.
    wants = state in ACTIVE or state in ("stopped", "failed")
    document = (document_of(run_dir) or {}) if wants and document_of is not None and (run_dir / "events.jsonl").exists() else {}
    last = ((document.get("health") or {}).get("generation") or {}).get("last_finished")
    facts: dict[str, Any] = {"phase": state, "what": _kind_of(study),
                             "goal": _card_goal(goal),
                             "rounds": {"done": max(0, int(last)) if isinstance(last, int) else 0,
                                        "planned": int(plan.get("rounds") or 0)}}
    # The best so far as `study status`, the status document and the app's strip all say it.
    pct = verdict_doc.best_so_far(run_dir, goal, job=job)["pct"] if document else None
    if isinstance(pct, (int, float)):
        facts["best_pct"] = pct
        if _best_says(pct, goal):
            facts["best_says"] = _best_says(pct, goal)
    on = _on_the_trade_off(document.get("progress") or {}) if goal.get("tradeoff") else 0
    if on:
        facts["tradeoff_says"] = _tradeoff_says(on)
    picked = None
    if goal.get("tradeoff") and study is not None:
        try:
            picked = verdict_doc.pick_state(root, run_dir, study, job, _what(study))
        except Exception:  # noqa: BLE001 - a card must render even for a damaged study
            picked = None
        # The study's picks left, whichever run spent them; None when picks.json cannot be read.
        facts["picks_left"] = ((picked or {}).get("picks") or {}).get("left")
    if state == "queued":
        waiting = _waiting_for(root)
        return {"kind": "queued", "run": run_dir.name, "line": "queued" + (f" · after {waiting}" if waiting else ""),
                **facts, "waiting_for": waiting, "hours": float(plan.get("hours") or (study.budget.hours if study is not None else 0))}
    if state in ACTIVE:
        started, hours = _window(job, run_dir, float(plan.get("hours")
                                                      or (study.budget.hours if study is not None else 0)))
        if document_of is not None and study is not None:
            # The end the Study page says, from the same function -- as there, also before the run's first event
            # and for a bake-off, which has no event log of its own.
            from evolvekit.app import progress as progress_now

            left, finish_at = progress_now.left_of(progress_now.end_of(
                root, run_dir, job, study=study, plan=plan, document=document, document_of=document_of,
                rounds=facts["rounds"], now=now))
        else:
            # The rounds stop a manual plan, not the hours: the hours' "time left" would be wrong (a
            # campaign's window still ends it).
            left, finish_at = _session_left(root, run_dir, job, started, hours, now=now,
                                            timed=not (_rounds_by_hand(plan, study) and not _continued(job)))
        checking = _checking(job, picked)
        if checking is not None and _pick_left(checking, plan, job)[0] is not None:  # a pick's own time
            left, finish_at = _pick_left(checking, plan, job)
        where = _where(run_dir, job, state, checking, last, facts["rounds"]["planned"], document_of)
        line = ("running" + (" · continued" if _continued(job) else "") + where
                + (f" · {_duration(left)} left" if left is not None else ""))
        if document_of is not None and (run_dir / "events.jsonl").exists():
            if pct is not None and pct > 0:
                # Not "better": nothing claims that before the final check does.
                line += f" · {_best_says(pct, goal)} so far, not checked yet"
            elif on:
                line += f" · {_tradeoff_says(on)} so far, not checked yet"
        facts.update({"left_s": left, "hours": hours, "continued": _continued(job) or bool(job.get("resumed_at")),
                      "finish_at": finish_at,
                      # Which: more time asked for ("Continued: 10 min more"), or a restart after a stop or a
                      # crash -- never "after a restart" for a continuation (persona p5, J6).
                      "added_h": float(job["hours_added"]) if _continued(job) and job.get("hours_added") else None,
                      "restarted": bool(job.get("resumed_at")) and not _continued(job)})
        if state == "check":
            facts["check"] = _check_progress(run_dir, job, plan, study)
        ahead = pace(((document.get("progress") or {}).get("series") or []), plan, job)
        if ahead:
            facts["pace"] = ahead
        spent = verdict_doc.ai_spent(run_dir, study, job) if document_of is not None and study is not None else None
        if spent is not None:
            facts["spent"] = spent
        return {"kind": "running", "run": run_dir.name, "line": line, **facts}
    if state == "done":
        final = job.get("final") or {}
        branch = branch_of(run_dir)
        if branch is not None:
            facts["branch"] = branch  # what `study pr` made for this run
        if final.get("skipped"):
            reason = str(final["skipped"]).split(":")[0].split(",")[0]  # "the starting point stayed the best"
            # A trade-off whose first point equals the start (`picks.EQUAL`) has a decision of its own: keep.
            card = {"kind": "finished", "run": run_dir.name, "line": f"finished · {reason}", **facts,
                    "decision": str(final.get("decision") or "skipped")}
            if verdict_doc._not_run(final):
                # "finished · the search did not run": the card offers Continue, never "nothing better" (J1),
                # and Home continues it as the Study page does (`continue_h`: the study's hours; fix round 1, M4).
                card.update({"not_run": True, "tone": "warn", "can_continue": can_continue(run_dir, job),
                             "continue_h": float(study.budget.hours) if study is not None else float(plan.get("hours") or 0),
                             "scheduled": bool(study is not None and study.schedule is not None)})
            return _with_verdict(root, run_dir, document_of, card, job)
        comparison = verdict_doc._check_of(run_dir, final)[0]  # marks a change no run told from today's
        results = (comparison or {}).get("per_candidate") or {}
        own = results.get(final.get("candidate") or "") or {}
        summary = own.get("summary") or {}
        # Every run gave exactly today's result -- for a bake-off, every branch's: no figure, no range.
        same = (bool(results) and all(r.get("identical") for r in results.values()) if job.get("bakeoff")
                else bool(own.get("identical")))
        mean = summary.get("mean")
        decision = _decision_of(final, summary) if summary else ("use" if final.get("confirmed") else "keep")
        facts.update({"decision": decision, "mean": mean if isinstance(mean, (int, float)) else None,
                      "ci95": summary.get("ci95"), "chance": _chance_of(summary) if summary else None,
                      # The range a person is shown (decision 15); None for a comparison written before A1.
                      "range90": verdict_doc.range90_of(summary, str((comparison or {}).get("direction") or "minimize")),
                      "n": int(summary.get("n") or 0)})
        row = (read_on_row(own["levels"]) if isinstance(own.get("levels"), dict) else
               read_on_row(own["measures"]) if isinstance(own.get("measures"), dict) else None)
        if row is not None:
            # Goals in order of importance, and a pick: the figures are the level or the measure the answer is
            # read on, as the verdict document's (`numbers_from`); in a goal's own units there is no percent.
            percent = row.get("unit") == "percent"
            mean = row.get("mean_difference") if percent else None
            facts.update({"mean": mean if isinstance(mean, (int, float)) else None,
                          "ci95": list(row["ci95"]) if percent and row.get("ci95") else None,
                          "range90": list(row["range90"]) if percent and row.get("range90") else None,
                          "chance": row.get("chance"), "n": int(row.get("n") or 0)})
            if row.get("kpi") != goal.get("kpi"):
                mean = None  # "N % lower <the goal>" would name another measure than the one read
        # Every held-back case moved the same: no range of zero width, the signs of the cases say it (`tied_words`).
        of_levels = row if isinstance(own.get("levels"), dict) else None
        tied = bool(of_levels.get("tied")) if of_levels is not None else row is None and bool(summary.get("tied"))
        if tied:
            unit = of_levels.get("unit") if of_levels is not None else "percent"
            size = of_levels.get("mean_difference") if of_levels is not None else summary.get("mean")
            facts.update({"tied": True, "ci95": None, "range90": None,
                          "signs": verdict_doc.tied_words(size, int(facts.get("n") or 0), unit or "percent")})
        if final.get("pick") is not None:
            facts["pick"] = final["pick"]  # a trade-off: its standing pick, whose check this card says
        card = _finished_card(run_dir, final, facts, goal, comparison, decision, mean, same)
        return _with_verdict(root, run_dir, document_of, card, job)
    if state == "stopped":
        stood = _pick_stands(run_dir, job, picked)
        if stood is not None:
            # A later pick's check was stopped: the standing pick's answer is still the run's (`final.pick`).
            return {"kind": "stopped", "run": run_dir.name, **facts, "check_stopped": False, "pick_stopped": stood,
                    "line": (f"stopped · the check of pick {stood['unfinished']} is not finished"
                             f" · pick {stood['standing']} stands: {stood['decision']}")}
        return {"kind": "stopped", "run": run_dir.name, "line": "stopped", **facts,
                "check_stopped": bool((job.get("final") or {}).get("stopped"))}
    return {"kind": "failed", "run": run_dir.name, "line": "failed · " + str(job.get("error") or "see the run")[:80], **facts,
            "error": str(job.get("error") or "")}


def _where(run_dir: Path, job: dict[str, Any], state: Any, checking: dict[str, Any] | None, last: Any,
           planned: int, document_of: DocumentOf | None) -> str:
    """Where a live run is, for its state line: the pick or the final check, or the round; "" when unknown."""
    if checking is not None:
        return f" · checking pick {checking.get('ordinal') or checking['n']} of {PICKS_ALLOWED}"
    elif state == "check":
        return " · comparing branches" if bakeoff_refs_of(run_dir, job) else " · final check"
    elif isinstance(last, int):
        current = max(1, last + 1)
        current = min(current, planned) if planned else current
        return f" · round {current}" + (f" of {planned}" if planned else "")
    elif not _continued(job) and not job.get("resumed_at") and (
            document_of is not None or not (run_dir / "events.jsonl").exists()):
        # Live, and no round has reported yet (known: the status was read, or there are no events).
        return " · starting" + (f" round 1 of {planned}" if planned else "")
    return ""


def _pick_card(run_dir: Path, final: dict[str, Any], facts: dict[str, Any], comparison: dict[str, Any] | None,
               own: dict[str, Any], decision: str) -> dict[str, Any]:
    """The card of a compared run whose answer is a pick from a trade-off."""
    # A pick is judged on several measures: no one figure says it, its line does (`verdict.pick_line`).
    said, tone = {"use": ("probably better on the terms you set", None),
                  "worse": ("worse on the held-back cases", "bad")}.get(
        decision, ("not proven on the held-back cases", "warn"))
    place = ((comparison or {}).get("pick") or {}).get("ordinal") or final["pick"]  # in words: its place (`ordinal`)
    left = facts.get("picks_left")
    more = f" · {left} pick{'s' if left != 1 else ''} left" if isinstance(left, int) and left > 0 else ""
    # Held-back cases one side finished none of the runs of are left out of a pick's check (question A).
    out = verdict_doc._left_out_count(own["measures"]) if isinstance(own.get("measures"), dict) else 0
    if out:
        more = f" · {out} held-back case{'s' if out != 1 else ''} left out{more}"
    return {"kind": "finished", "run": run_dir.name, "line": f"finished · {said} (pick {place}){more}", **facts,
            **({"tone": tone} if tone else {})}


def _finished_card(run_dir: Path, final: dict[str, Any], facts: dict[str, Any], goal: dict[str, Any],
                   comparison: dict[str, Any] | None, decision: str, mean: Any, same: bool) -> dict[str, Any]:
    """A compared run's card: its line and tone, with `facts`, which get the figures a `same` run lacks."""
    own = ((comparison or {}).get("per_candidate") or {}).get(final.get("candidate") or "") or {}
    if same:
        facts.update({"decision": "keep", "mean": None, "ci95": None, "range90": None, "chance": None, "same": True})
        card = {"kind": "finished", "tone": "warn", "run": run_dir.name, "line": "finished · no difference in any run",
                **facts}
    elif final.get("pick") is not None:
        card = _pick_card(run_dir, final, facts, comparison, own, decision)
    elif decision == "use":
        amount = f": {_pct(mean)} {_better_word(goal['direction'])} {goal['says']}" if isinstance(mean, (int, float)) else ""
        card = {"kind": "finished", "run": run_dir.name, "line": "finished · probably better" + amount, **facts}
    elif decision == "worse":
        card = {"kind": "finished", "tone": "bad", "run": run_dir.name, "line": "finished · worse on the held-back cases", **facts}
    else:
        card = {"kind": "finished", "tone": "warn", "run": run_dir.name, "line": "finished · not proven on the held-back cases", **facts}
    return card


_PER_GROUP_CARD = {
    "use": ("finished · probably better, per kind of case", None),
    "keep": ("finished · not every kind of case is shown to beat today's", "warn"),
    "single": ("finished · not proven on the held-back cases", "warn"),
}


def _per_group_line(root: Path, study: Study | None, run_dir: Path, document_of: DocumentOf | None,
                    job: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """`_run_line` of a per-group run: while it runs, the current group's
    card (read from its folder) with `· group 2 of 3 (<name>)` after
    "running"; finished, the run's own decision and words (the verdict
    document's); queued, stopped or failed, the run folder's own card."""
    state = job.get("phase")
    picked = _group_folder(run_dir, job, None)
    words = _group_words(run_dir, job, picked)
    if state in ACTIVE:
        folder = picked[1] if picked is not None and (picked[1] / JOB).is_file() else run_dir
        card = _run_line(root, study, folder, document_of, phase(folder) if folder != run_dir else job, now=now)
        card.update({"kind": "running", "run": run_dir.name, "phase": state, "group": words, "per_group": True})
        if card.get("line", "").startswith("running") and words["name"] == words["current"] and words["index"]:
            card["line"] = card["line"].replace("running", f"running · group {words['index']} of {words['count']} "
                                                           f"({words['name']})", 1)
        return card
    if state != "done":
        return {**_run_line(root, study, run_dir, document_of, job, now=now), "group": words, "per_group": True}
    kept = _kept_verdict(root, run_dir, job)
    decision = str((kept.get("verdict") or {}).get("decision") or "pending")
    line, tone = _PER_GROUP_CARD.get(decision, ("finished · not every kind of case has its answer", "warn"))
    try:
        pinned = run_study_of(root, run_dir)
        goal = _goal(pinned, load_harness(root / "harness"))
    except Exception:  # noqa: BLE001 - a card must render even for a damaged study
        pinned, goal = study, {"says": "the goal", "direction": "lower"}
    card = {"kind": "finished", "run": run_dir.name, "line": line, "phase": state, "what": _kind_of(pinned),
            "goal": _card_goal(goal),
            "rounds": {"done": 0, "planned": 0}, "decision": decision, "mean": None, "ci95": None, "range90": None,
            "chance": None, "n": kept.get("cases") or 0, "group": words, "per_group": True}
    if tone:
        card["tone"] = tone
    return _with_verdict(root, run_dir, document_of, card, job)


_CARD_VERDICTS: dict[tuple[Any, ...], dict[str, Any]] = {}
"""A finished card's `verdict`, by `_card_key`: building one reads the run's whole event log, and Home asks every
few seconds for every study."""


def _card_key(root: Path, run_dir: Path, job: dict[str, Any]) -> tuple[Any, ...]:
    """What a finished card's verdict is made of: `_finished_key`, and the stamps of the search's rows, of what its AI
    spent, of the study's own `study.yaml` (a run from before runs kept a copy reads it), and of what `load_harness`
    reads of the harness that names its measures."""
    harness = root / "harness"
    templates = sorted((harness / "templates").glob("*.yaml"))
    return (*_finished_key(run_dir, job), _stamp(run_dir / "runs.jsonl"), _stamp(run_dir / "usage.jsonl"),
            _stamp(root / "study.yaml"), _stamp(harness / "harness.yaml"), *((path.name, _stamp(path)) for path in templates))


def _kept_verdict(root: Path, run_dir: Path, job: dict[str, Any]) -> dict[str, Any]:
    """What a finished card shows of its verdict document (`_card_verdict`): built once and then kept while the files
    it is made of stay as they are (`_card_key`). Empty when it cannot be read, and then not kept."""
    key = _card_key(root, run_dir, job)
    with _FINISHED_LOCK:
        kept = _CARD_VERDICTS.get(key)
    if kept is None:
        try:
            kept = _card_verdict(verdict_doc.build_verdict(root, run_dir.name))
        except Exception:  # noqa: BLE001 - a card must render even for a damaged run
            return {}
        with _FINISHED_LOCK:
            if len(_CARD_VERDICTS) >= _FINISHED_MAX:
                _CARD_VERDICTS.clear()
            _CARD_VERDICTS[key] = kept
    return json.loads(json.dumps(kept))  # a copy: no caller changes the kept one


def _pick_stands(run_dir: Path, job: dict[str, Any], picked: dict[str, Any] | None) -> dict[str, Any] | None:
    """Of a run that is not live whose answer is a checked pick (`final.pick` and its comparison) while a later
    pick's check is not finished (`final.unfinished`): `{"standing", "unfinished", "decision"}`, the two picks by
    their place among the picks that count (`ordinal`; their numbers when picks.json cannot be read) and the
    standing pick's decision. None for any other run: the stop then left no answer behind."""
    final = job.get("final") or {}
    if job.get("phase") in ACTIVE or final.get("pick") is None or final.get("unfinished") is None:
        return None
    if final.get("skipped") or final.get("stopped") or verdict_doc._check_of(run_dir, final)[0] is None:
        return None
    used = ((picked or {}).get("picks") or {}).get("used") or []
    place = {entry.get("n"): entry.get("ordinal") for entry in used if entry.get("run") == run_dir.name}
    return {"standing": place.get(final["pick"]) or final["pick"],
            "unfinished": place.get(final["unfinished"]) or final["unfinished"],
            "decision": str(final.get("decision") or ("use" if final.get("confirmed") else "keep"))}


def _with_verdict(root: Path, run_dir: Path, document_of: DocumentOf | None, card: dict[str, Any],
                  job: dict[str, Any]) -> dict[str, Any]:
    """A finished card with the verdict's own words beside it (design 3.4): `verdict` holds the
    document's `decision`, `line` and `advice`, and `says`, the decision in the state line's words
    ("not proven on the held-back cases", "probably better"), and when the document has them its
    `how_it_ran`, `why_keep` and, for a bake-off, `candidates` (each branch's `ref` and `line`). Only with `document_of`, as the card
    asks for it: a list of runs need not pay for a verdict per run; a run whose verdict cannot be
    read keeps its card without one. It is the one `_kept_verdict` keeps."""
    kept = _kept_verdict(root, run_dir, job) if document_of is not None else {}
    if not kept:
        return card
    says = str(card["line"]).removeprefix("finished · ").split(":")[0]
    return {**card, "verdict": {**kept["verdict"], "says": says}}


def _card_verdict(document: dict[str, Any]) -> dict[str, Any]:
    """What a finished card keeps of its verdict document: `verdict` (`_with_verdict`) and, for a per-group run's
    card, how many `cases` it held back."""
    verdict = {"decision": document.get("decision"), "line": document.get("line", ""),
               "advice": document.get("advice", "")}
    if document.get("how_it_ran"):
        verdict["how_it_ran"] = document["how_it_ran"]
    if document.get("time_note"):
        verdict["time_note"] = document["time_note"]
    if document.get("why_keep"):
        verdict["why_keep"] = document["why_keep"]
    if document.get("spent"):
        verdict["spent"] = document["spent"]
    if document.get("candidates"):
        # A bake-off: each branch's own line, by its ref.
        verdict["candidates"] = [{"ref": c.get("ref"), "line": c.get("line", "")} for c in document["candidates"]]
    if document.get("groups"):
        # A per-group run: each group's own decision and line, by its name.
        verdict["groups"] = [{"name": name, "decision": own.get("decision"), "line": own.get("line", "")}
                             for name, own in document["groups"].items()]
    return {"verdict": verdict, "cases": int((document.get("held_back") or {}).get("cases") or 0)}


def next_study(home: Any, root: Path, run: str, name: str = "") -> str:
    """A new study that starts where this result ends: the same harness,
    cases and choices, with the best settings as its starting settings: of a
    trade-off, those of its standing pick (decision 17 of plan v2-1c)."""
    import copy

    from evolvekit.harness import picks
    from evolvekit.status import build_status

    run_dir = run_folder(root, run)
    own = run_study_of(root, run_dir)
    standing = None
    if own.trades:
        try:
            standing = picks.answer(root, run, read=picks.entries(root))
        except picks.LedgerUnreadable as exc:  # which pick stands is not known: no settings are guessed
            raise AppError(" ".join(str(exc).split()), 409) from None
    if standing is not None:
        values = dict(standing["settings"])
    else:
        _chosen(own)
        _, best = _seed_and_best(run_dir, build_status(run_dir))
        if best is None:
            raise AppError("the run has no result to start from", 409)
        values = dict(best.get("params") or {})
    study = load_study(root)
    slug = home.create_study(study.harness_id, study.template or None, name or f"{study.name} (next)")
    new_root = home.study_root(slug)
    fresh = copy.deepcopy(study)
    fresh.name = load_study(new_root).name
    fresh.warm = None  # it starts from this result, not from a warm start
    for sub in ("cases", "inputs"):
        source = root / sub
        if source.is_dir():
            for path in source.iterdir():
                if path.is_file():
                    (new_root / sub / path.name).write_bytes(path.read_bytes())
    tuned = {k: v for k, v in values.items() if k in study.tuned_settings()}
    if tuned:
        harness = load_harness(new_root / "harness")
        settings_input = next((n for n, s in harness.inputs.items() if s.provides == "settings"), None)
        if settings_input:
            base: dict[str, Any] = {}
            if study.inputs.get(settings_input):
                try:
                    base = json.loads(safe_relative(root, study.inputs[settings_input]).read_text(encoding="utf-8"))
                except (OSError, ValueError, AppError):  # a path that is not the study's reads as nothing
                    base = {}
            (new_root / "inputs" / "start-settings.json").write_text(json.dumps({**base, **tuned}, indent=2), encoding="utf-8")
            fresh.inputs[settings_input] = "inputs/start-settings.json"
            for key in tuned:  # the tuned settings start from the file, that is from the result
                if key in fresh.settings and fresh.settings[key].mode == "tune":
                    fresh.settings[key].start = None
        else:
            for key, value in tuned.items():
                if key in fresh.settings and fresh.settings[key].mode == "tune":
                    fresh.settings[key].start = value
    for key, change in fresh.data.items():  # a data change starts where the result left it
        value = values.get(key)
        if isinstance(value, (int, float)) and change.low <= value <= change.high:
            change.start = float(value)
    fresh.step = 4
    save_study(fresh, new_root)
    return slug
