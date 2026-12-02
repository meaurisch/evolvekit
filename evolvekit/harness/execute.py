"""Running a study: the preview, the test run, and the study run itself.

- **The preview** solves the smallest training case once, at the starting
  values, and keeps what it saw in `preview/`: the tables
  (`tables.sqlite`, which the assistant summarises and the SQL box queries),
  every KPI the harness offers, and how long the run took -- the plan's
  measured time. It needs only the cases and the application, not a finished
  study.
- **The test run** is the engine's `preflight` on the compiled study,
  restricted to the smallest training case: every KPI, the guardrails, the
  duration, and whether the starting point already breaks a guardrail --
  before anything is spent.
- **A study run** compiles the study into `runs/<id>/`, runs the search, and
  then the final check: the best against the starting point on the held-back
  test cases, on seeds the search never used. `job.json` says which phase it
  is in (`search`, `check`, `done`, `stopped`, `failed`), so whoever started
  it can go away and come back; a `stop-request` file stops either phase.

Everything reads and writes inside the study folder.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
<<<<<<< HEAD
from datetime import datetime, timezone
from functools import partial
=======
from datetime import datetime, timedelta, timezone
>>>>>>> 4b7e10467d24fd651109ef22d374344954786049
from pathlib import Path
from typing import Any, Callable, Iterator

import yaml

from evolvekit import resources
from evolvekit.config import load_config
from evolvekit.app.detach import no_window_flags
from evolvekit.confirm import (BASELINE, LIMITED_BY_CASES, Comparison, ConfirmStopped, complete_runs, confirm, decision_of,
                               read_again, render_markdown, runs_can_help, store, stored_check)
from evolvekit.confirm import declare as declare_check
from evolvekit.evaluate.process import read_tail, run_bounded
from evolvekit.harness import HarnessError, picks
from evolvekit.harness.compile import (
    CONFIG,
    GROUP_UP,
    GROUPS,
    STUDY_RUN,
    UP,
    base_settings,
    compile_study,
    runner_input,
    runner_kpi,
    runner_settings,
    study_operators,
    write_run,
)
from evolvekit.harness.manifest import Harness, load_harness
from evolvekit.harness.plan import (CHECK_SEEDS, CONVERGE_MIN_ROUNDS, DEFAULT_CHECK_SEEDS, Measured, Plan, converged,
                                    make_plan, replan, round_records)
from evolvekit.harness.sql import schema_database, sql_problem
from evolvekit.harness.study import Study, fold, load_study, load_study_file, require_valid, resolve_kpi
from evolvekit.candidate import SEED_OPERATOR
from evolvekit.evaluate.balance import trades
from evolvekit.leaderboard import rank, read_rows
from evolvekit.ledger import _atomic_write, read_jsonl
from evolvekit.stopping import STOP_REQUEST, RunStop

__all__ = [
    "JOB",
    "PREVIEW",
    "PREVIEW_TIME_LIMIT_S",
    "preview_time_limit",
    "Job",
    "check_pick",
    "continue_study",
    "final_check",
    "group_dirs",
    "group_study",
    "is_per_group",
    "run_per_group",
    "split_budget",
    "write_group_exports",
    "plan_for",
    "preview",
    "read_job",
    "read_preview",
    "resume_study",
    "run_study",
    "run_bakeoff",
    "run_study_of",
    "runner_command",
    "smallest_case",
    "study_harness",
    "run_test",
    "write_exports",
    "write_tradeoff",
    "ExportFailed",
]

PREVIEW = "preview"
PREVIEW_TIME_LIMIT_S = 10.0
"""The preview's time limit, at most: it shows what the application reports
and measures its overhead, and neither needs the study's full time per case."""
JOB = "job.json"
DOWNLOADS = "downloads"
"""`runs/<id>/downloads/`: the exports of a run's best, written by the final check."""
EXPORT_SUFFIX = {"settings_json": ".json", "settings_flags": ".txt", "data_changes": ".json", "requests": ".json"}
EXPORT_TIMEOUT_S = 300


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def study_harness(root: Path) -> Harness:
    """The harness pinned in the study (`<study>/harness/`)."""
    return load_harness(Path(root) / "harness")


def smallest_case(root: Path, study: Study) -> str:
    if not study.training:
        raise HarnessError("cases.training: add at least one case first")
    return min(study.training, key=lambda c: ((Path(root) / c).stat().st_size if (Path(root) / c).is_file() else 0, c))


def runner_command(study: Study, harness: Harness, runner: str) -> list[str]:
    """How to start the harness's runner: under the application's Python, or
    (a program harness) under evolvekit's, told where the program is."""
    if not study.application_path:
        raise HarnessError("application: say where the application is first")
    if harness.application.kind == "python":
        return [study.application_path, runner]
    return [*resources.python_script_argv(runner), "--app", study.application_path]


def _starting_values(study: Study, base: dict[str, Any]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for name in study.tuned_settings():
        start = study.settings[name].start
        values[name] = base[name] if start is None else start
    for name, change in study.data.items():
        values[name] = change.start
    return values


def _preview_kpis(study: Study, harness: Harness) -> dict[str, dict[str, Any]]:
    """Every ready-made KPI of the harness, and each of the study's own that
    runs: the app shows a KPI's value before anybody picks it."""
    kpis = {name: runner_kpi({"sql": k.sql, "measure": k.measure, "direction": k.direction}) for name, k in harness.kpis.items()}
    db = schema_database(harness.declared(), harness.request_tables)
    try:
        for name, kpi in study.kpis.items():
            if name in kpis:
                continue
            try:
                resolved = resolve_kpi(study, harness, name)
            except KeyError:
                continue
            if resolved.get("sql") and sql_problem(db, resolved["sql"], resolved.get("params") or ()):
                continue
            if resolved.get("weighted") and not all(part in kpis or part in study.kpis for part in resolved["weighted"]):
                continue
            kpis[name] = runner_kpi(resolved)
    finally:
        db.close()
    # A weighted sum needs its parts measured first; keep sums last.
    return dict(sorted(kpis.items(), key=lambda item: "weighted" in item[1]))


def _solve_once(
    root: Path, study: Study, harness: Harness, folder: Path, *, case: str, values: dict[str, Any],
    study_run: dict[str, Any], time_limit: float, tables_out: bool, up: str,
) -> dict[str, Any]:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / STUDY_RUN).write_text(json.dumps(study_run, indent=2), encoding="utf-8")
    (folder / "values.json").write_text(json.dumps(values, indent=2), encoding="utf-8")
    argv = runner_command(study, harness, f"{up}/harness/runner.py") + [
        "solve", "--case", f"{up}/{case}", "--seed", "0", "--values", "values.json", "--study", STUDY_RUN,
    ]
    if harness.time_limit.accepts:
        argv += ["--time-limit", f"{time_limit:g}"]
    if tables_out:
        (folder / "tables.sqlite").unlink(missing_ok=True)
        argv += ["--tables-out", "tables.sqlite"]
    timeout = time_limit * 1.5 + 30 if harness.time_limit.accepts else time_limit
    started = time.perf_counter()
    run = run_bounded(argv, timeout=timeout, cwd=folder, stdout_path=folder / "stdout.log", stderr_path=folder / "stderr.log")
    wall = time.perf_counter() - started
    result: dict[str, Any] = {
        "case": case, "time_limit_s": time_limit, "wall_s": round(wall, 3), "exit_code": run.returncode,
        "values": values, "finished_at": _now(),
    }
    if run.error is not None:
        return {**result, "ok": False, "error": f"could not start the application: {run.error}"}
    if run.timed_out:
        return {**result, "ok": False, "error": f"no result after {timeout:g} s: the run was stopped"}
    if run.returncode != 0:
        said = read_tail(folder / "stderr.log", 2000).strip().splitlines()
        return {**result, "ok": False, "error": said[-1] if said else f"exit code {run.returncode}"}
    lines = [line for line in (folder / "stdout.log").read_text(encoding="utf-8", errors="replace").splitlines() if line.startswith("{")]
    if not lines:
        return {**result, "ok": False, "error": "the harness printed no result"}
    printed = json.loads(lines[-1])
    return {**result, "ok": True, "error": None, "kpis": printed.get("kpis") or {},
            "text_feedback": printed.get("text_feedback") or ""}


def preview_time_limit(study: Study, harness: Harness) -> float:
    """The preview's time limit: the study's, at most PREVIEW_TIME_LIMIT_S
    when the application takes a time limit at all."""
    limit = float(study.limits.time_per_case_s)
    return min(limit, PREVIEW_TIME_LIMIT_S) if harness.time_limit.accepts else limit


def preview(root: str | Path) -> dict[str, Any]:
    """Solve the smallest training case at the starting values, within
    `preview_time_limit`; keep the tables and the timing in `preview/`.
    Returns what `preview/preview.json` holds."""
    root = Path(root)
    study = load_study(root)
    harness = study_harness(root)
    case = smallest_case(root, study)
    base = base_settings(study, harness, root)
    kept = replace(study, constraints=[])  # the preview measures; it does not judge
    study_run = runner_input(kept, harness, runner_settings(study, harness, root), kpis=_preview_kpis(study, harness),
                             guardrails=False, up="..")
    result = _solve_once(
        root, study, harness, root / PREVIEW, case=case, values=_starting_values(study, base),
        study_run=study_run, time_limit=preview_time_limit(study, harness), tables_out=True, up="..",
    )
    if result["ok"] and harness.time_limit.accepts:
        result["overhead_s"] = round(max(0.0, result["wall_s"] - result["time_limit_s"]), 3)
    _atomic_write(root / PREVIEW / "preview.json", json.dumps(result, indent=2) + "\n")
    return result


def read_preview(root: str | Path) -> dict[str, Any] | None:
    try:
        payload = json.loads((Path(root) / PREVIEW / "preview.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def plan_for(study: Study, harness: Harness, measured: dict[str, Any], *, hours: float | None = None,
             models: dict[str, Any] | None = None, operators: dict[str, float] | None = None,
             bakeoff: bool = False) -> Plan:
    """The automatic plan, from the preview's measured time; for the study's
    hours, or for `hours` (a run continued with more time). Each round pays
    the AI's time of the search's operators (`operators`, else
    `compile.study_operators` with `models`, the ones the run is compiled
    with); a bake-off searches nothing."""
    allowed = {"workers", "pin_cpus"} if study.plan.get("auto", True) else set(study.plan) - {"auto"}
    overrides = {k: v for k, v in study.plan.items() if k in allowed}
    if operators is None:
        operators = study_operators(study, models, bakeoff=bakeoff)
    return make_plan(
        training=len(study.training), test=len(study.test), runs_per_case=study.limits.runs_per_case,
        time_limit_s=float(study.limits.time_per_case_s), hours=float(study.budget.hours if hours is None else hours),
        overhead_s=float(measured.get("overhead_s") or 0.0), measured_s=float(measured.get("wall_s") or study.limits.time_per_case_s),
        accepts_time_limit=harness.time_limit.accepts, overrides=overrides, operators=operators,
        traded=study.trades, pick=study.pick,
    )


def measured(root: Path) -> dict[str, Any]:
    measured = read_preview(root)
    if measured is None or not measured.get("ok"):
        measured = preview(root)
    if not measured.get("ok"):
        raise HarnessError(f"the preview run failed, so nothing can be planned: {measured.get('error')}")
    return measured


def run_test(root: str | Path, *, models: dict[str, Any] | None = None) -> dict[str, Any]:
    """`preflight` on the compiled study, restricted to the smallest training
    case: does everything work together, and does the starting point already
    break a guardrail? Nothing is kept but `preview/test-run/`."""
    from evolvekit.preflight import preflight

    root = Path(root)
    study = load_study(root)
    harness = study_harness(root)
    require_valid(study, harness, root=root)
    single = replace(study, training=[smallest_case(root, study)], test=[])
    folder = root / PREVIEW / "test-run"  # two levels down, like a run: the compiled paths hold
    config, study_run = compile_study(single, harness, Plan.fixed(children=1, generations=1), root=root, models=models)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / CONFIG).write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    (folder / STUDY_RUN).write_text(json.dumps(study_run, indent=2), encoding="utf-8")
    loaded = load_config(folder / CONFIG)
    started = time.perf_counter()
    report = preflight(loaded, work_dir=folder / "work")
    stages = [s for s in report.stages if s.kind == "command"]
    # The study's own measures: a kept one is for the record, not for this screen's first few.
    kpis = {k: v for k, v in stages[-1].kpis.items() if k not in loaded.evaluate.kept_kpis} if stages else {}
    return {
        "ok": not report.failures,
        "case": single.training[0],
        "duration_s": round(time.perf_counter() - started, 3),
        "failures": list(report.failures),
        "warnings": list(report.warnings),
        "kpis": kpis,
        "guardrails_hold": kpis.get("guardrail_violation", 0.0) == 0.0,
    }


# ---------------------------------------------------------------------------
# a study run
# ---------------------------------------------------------------------------


class Job:
    """`runs/<id>/job.json`: the phase a study run is in, rewritten atomically."""

    def __init__(self, run_dir: Path, **fields: Any) -> None:
        self.path = Path(run_dir) / JOB
        self.state: dict[str, Any] = {"phase": "search", "pid": os.getpid(), "started_at": _now(), **fields}
        self._write()

    @classmethod
    def resume(cls, run_dir: Path, state: dict[str, Any], phase: str) -> "Job":
        """The job of `run_dir` again, in `phase`: a stopped final check resumed."""
        job = cls.__new__(cls)
        job.path = Path(run_dir) / JOB
        job.state = {**state, "phase": phase, "pid": os.getpid(), "resumed_at": _now()}
        job.state.pop("finished_at", None)
        job._write()
        return job

    def update(self, **fields: Any) -> None:
        self.state.update(fields)
        self._write()

    def finish(self, phase: str, **fields: Any) -> None:
        self.update(phase=phase, finished_at=_now(), **fields)

    def _write(self) -> None:
        self.state["updated_at"] = _now()
        _atomic_write(self.path, json.dumps(self.state, indent=2) + "\n")


def read_job(run_dir: str | Path) -> dict[str, Any] | None:
    try:
        payload = json.loads((Path(run_dir) / JOB).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def run_study(
    root: str | Path,
    run_id: str | None = None,
    *,
    models: dict[str, Any] | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Compile the study, search, and check the best on the held-back cases.
    Returns the final `job.json`."""
    from evolvekit.search.driver import Driver

    root = Path(root)
    study = load_study(root)
    run_id = run_id or datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = root / "runs" / run_id
    if (run_dir / STOP_REQUEST).is_file() and not study.per_group:
        # Stopped while starting: before the preview, the compile and the seed.
        # The file stays: it is the run's record, and whoever starts a run on
        # this directory again removes it first.
        job = Job(run_dir, run_id=run_id, study=study.name, plan={})
        job.finish("stopped", search={"stop_reason": "stopped on request before the search began",
                                      "generations": 0, "aborted": False})
        return job.state
    if study.per_group:  # one search per kind of case (design §6.4)
        return run_per_group(root, run_id, models=models, log=log)
    harness = study_harness(root)
    study = fold(study, harness)  # who picks first, decided once: the run's own copy says it from here on
    require_valid(study, harness, root=root)
    plan = plan_for(study, harness, measured(root), models=models)
    write_run(study, harness, plan, root, run_id, models=models, log=log)  # compiles into `run_dir`
    job = Job(run_dir, run_id=run_id, study=study.name, plan=plan.to_json())
    try:
        config = load_config(run_dir / CONFIG)
        summary = Driver(config, run_dir=run_dir, log=log,
                         on_round=_round_hook(run_dir, job, plan, min_big_steps=_min_big_steps(config),
                                              min_rounds=_min_rounds(config), traded=_trades(config),
                                              log=log)).run()
        job.update(search=_searched(job, summary, summary.generations, traded=_trades(config)), **_search_end(config))
        if summary.aborted:
            job.finish("failed", error=summary.stop_reason)
            return job.state
        written = _write_tradeoff(root, run_dir, study, log)
        if summary.stop_reason == "stopped on request":
            job.finish("stopped")
            return job.state
        _final_check(study, plan, config, run_dir, job, log, tradeoff=written)
    except Exception as exc:  # noqa: BLE001 - job.json must say how the job ended
        job.finish("failed", error=f"{type(exc).__name__}: {exc}")
        raise
    return job.state


# ---------------------------------------------------------------------------
# settings per kind of case (design §6.4)
# ---------------------------------------------------------------------------

PER_GROUP_ALONE = ("a run per kind of case cannot be resumed, continued or checked again yet "
                   "(each group would need its own rules); start the study again")
"""Decision D37: what `resume_study`, `continue_study` and `final_check` say of a per-group run."""
_GROUP_DIR = re.compile(r"^groups/[A-Za-z0-9][A-Za-z0-9._-]*$")


def _floor4(value: float) -> float:
    """`value` floored to four decimals (a hair of float noise is not taken for a step down)."""
    return round(math.floor(value * 10000 + 1e-9) / 10000, 4)


def split_budget(study: Study, groups: dict[str, dict]) -> dict[str, tuple[float, float]]:
    """`(hours, usd)` of each group (decision D39): the study's `budget.hours`
    and its AI cap in proportion to the group's cases, the cases to learn from
    and the held-back ones, each floored to four decimals so that the sums
    never exceed the study's. The AI cap is the one a run of the whole study
    would have (`compile.ai_cap_usd`) when AI helps, else `budget.ai.max_usd`."""
    from evolvekit.harness.compile import ai_cap_usd

    sizes = {name: len(part.get("training") or []) + len(part.get("test") or []) for name, part in groups.items()}
    total = sum(sizes.values())
    hours = float(study.budget.hours)
    usd = ai_cap_usd(study) if study.budget.ai_enabled else max(0.0, float(study.budget.ai_max_usd))
    if not total:
        return {name: (0.0, 0.0) for name in groups}
    return {name: (_floor4(hours * size / total), _floor4(usd * size / total)) for name, size in sizes.items()}


def group_dirs(run_dir: str | Path) -> dict[str, Path]:
    """Every group folder of a per-group run, by group name in the run's
    order, whether its search has begun or not: `job.json`'s
    `per_group.dirs`, else the folders under `groups/`. Empty for any other run."""
    run_dir = Path(run_dir)
    named = ((read_job(run_dir) or {}).get("per_group") or {})
    dirs = named.get("dirs") if isinstance(named.get("dirs"), dict) else None
    if dirs is not None:
        order = [n for n in named.get("order") or [] if n in dirs] + [n for n in dirs if n not in (named.get("order") or [])]
        return {str(name): run_dir.joinpath(*str(dirs[name]).split("/")) for name in order
                if isinstance(dirs[name], str) and _GROUP_DIR.match(dirs[name])}
    folder = run_dir / GROUPS
    if not folder.is_dir():
        return {}
    return {p.name: p for p in sorted(folder.iterdir()) if p.is_dir()}


def group_study(study: Study, part: dict[str, Any], hours: float, usd: float) -> Study:
    """The study one group of a per-group run searches: that group's cases,
    its share of the hours and of the AI cap (`split_budget`), and no
    `per_group` of its own. A share of the AI cap that floors to $0 is no AI
    at all: compiled with a cap of 0, a run would get the $1 default
    (`compile.ai_cap_usd`) and the groups together could pass the study's cap."""
    ai = bool(study.budget.ai_enabled) and usd > 0
    return replace(study, training=list(part.get("training") or []), test=list(part.get("test") or []), per_group=False,
                   budget=replace(study.budget, hours=hours, ai_max_usd=usd, ai_enabled=ai))


def is_per_group(run_dir: str | Path, job: dict[str, Any] | None = None) -> bool:
    """Whether the run is a per-group run: its `job.json` says `per_group`, or it has group folders."""
    job = read_job(run_dir) if job is None else job
    return bool((job or {}).get("per_group")) or (Path(run_dir) / GROUPS).is_dir()


def _refuse_per_group(run_dir: Path, run_id: str, state: dict[str, Any] | None) -> None:
    if is_per_group(run_dir, state or {}):
        raise HarnessError(f"runs/{run_id}: {PER_GROUP_ALONE}")


class _GroupJob(Job):
    """A group folder's `job.json` in a per-group run: its phase `search` or
    `check` is the run's phase too, so whoever reads the run folder sees
    which part of the current group is going."""

    def __init__(self, run_dir: Path, parent: Job, **fields: Any) -> None:
        self.parent = parent
        super().__init__(run_dir, **fields)

    def update(self, **fields: Any) -> None:
        super().update(**fields)
        phase = fields.get("phase")
        if phase in ("search", "check") and self.parent.state.get("phase") != phase:
            self.parent.update(phase=phase)


def run_per_group(root: str | Path, run_id: str, *, models: dict[str, Any] | None = None,
                  log: Callable[[str], None] = print) -> dict[str, Any]:
    """A study with `per_group: true` (`run_study` hands over): the groups of
    `groups.json` while it is current, else computed now (`groups.compute`);
    one preview's timing; then each group in turn, in the order of
    `groups.json`: its plan for its share of the hours (`split_budget`, and its
    share of the AI cap), its own complete run folder `runs/<id>/groups/<slug>/`
    (`write_run(group=)`) with its own `job.json`, the search, and the final
    check on its own held-back cases. The run folder's `job.json` names the
    order, the current group and each folder (`per_group`) and every group's
    plan; its phase is the current group's (`search`, `check`), `done` when
    every group is done (then `settings_by_group.json` and `rule.md`,
    `write_group_exports`), `stopped` when one stopped -- the groups after it do
    not run -- else `failed`. Returns the run folder's final `job.json`."""
    from evolvekit.harness import groups as kinds
    from evolvekit.search.driver import Driver

    root = Path(root)
    study = load_study(root)
    run_dir = root / "runs" / run_id
    if (run_dir / STOP_REQUEST).is_file():  # stopped while starting, as `run_study` says it
        job = Job(run_dir, run_id=run_id, study=study.name, plan={}, per_group={"order": [], "current": None, "dirs": {}})
        job.finish("stopped", search={"stop_reason": "stopped on request before the search began",
                                      "generations": 0, "aborted": False})
        return job.state
    harness = study_harness(root)
    require_valid(study, harness, root=root)
    doc = kinds.read_groups(root, study)
    if doc is None:
        cases = list(study.training) + list(study.test)
        tagged = any(kinds.read_tag(root, case) for case in cases)
        if tagged:  # the tags decide the groups: no case is solved for its features
            log("per kind of case: groups.json is missing or out of date, so the cases are grouped now, by their tags")
        else:
            log(f"per kind of case: groups.json is missing or out of date, so the cases are grouped now: "
                f"solving {len(cases)} case(s) for their features")
        doc = kinds.compute(root, features=not tagged)
    doc = kinds.merge_small_groups(doc)  # a group needs two held-back cases to be checked; the study's own file stays as computed
    order = list(doc["groups"])
    log(f"per kind of case: {len(order)} group{'s' if len(order) != 1 else ''} by {doc.get('method')}: "
        + ", ".join(order))
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / "study.yaml", run_dir / "study.yaml")  # the run's own study: the whole of it
    _atomic_write(run_dir / kinds.GROUPS, json.dumps(doc, indent=2) + "\n")  # the groups as the run used them
    timing = measured(root)
    split = split_budget(study, doc["groups"])
    studies: dict[str, Study] = {}
    plans: dict[str, Plan] = {}
    for name in order:
        hours, usd = split[name]
        own = group_study(study, doc["groups"][name], hours, usd)
        if study.budget.ai_enabled and not own.budget.ai_enabled:
            log(f"per kind of case: {name}: its share of the AI cap rounds to $0, so it searches without AI")
        plans[name] = plan_for(own, harness, timing, hours=hours, models=models)
        if plans[name].blocked:
            raise HarnessError(f"per kind of case: {name}: its share of the time ({hours:g} h) is too little: "
                               f"{plans[name].blocked}")
        studies[name] = own
    dirs = {name: f"{GROUPS}/{kinds.slug_of(name)}" for name in order}
    job = Job(run_dir, run_id=run_id, study=study.name,
              per_group={"order": order, "current": order[0] if order else None, "dirs": dirs},
              plan={"hours": study.budget.hours, "groups": {name: plans[name].to_json() for name in order}})
    group_job: Job | None = None
    try:
        for index, name in enumerate(order, start=1):
            if (run_dir / STOP_REQUEST).is_file():
                job.finish("stopped")
                return job.state
            job.update(phase="search", per_group={**job.state["per_group"], "current": name})
            log(f"per kind of case: group {index} of {len(order)} ({name}): {len(studies[name].training)} case(s) "
                f"to learn from, {len(studies[name].test)} held back, {split[name][0]:g} h")
            folder = write_run(studies[name], harness, plans[name], root, run_id, models=models, log=log, group=name)
            if (run_dir / STOP_REQUEST).is_file():  # a stop written while the folder was made
                (folder / STOP_REQUEST).write_text("stop\n", encoding="utf-8")
            group_job = _GroupJob(folder, job, run_id=run_id, study=study.name, group=name,
                                  plan=plans[name].to_json())
            config = load_config(folder / CONFIG)
            summary = Driver(config, run_dir=folder, log=log,
                             on_round=_round_hook(folder, group_job, plans[name],
                                                  min_big_steps=_min_big_steps(config), log=log)).run()
            group_job.update(search=_searched(group_job, summary, summary.generations))
            if summary.aborted:
                group_job.finish("failed", error=summary.stop_reason)
                job.finish("failed", error=f"{name}: {summary.stop_reason}")
                return job.state
            if summary.stop_reason == "stopped on request":
                group_job.finish("stopped")
                job.finish("stopped")
                return job.state
            _final_check(studies[name], plans[name], config, folder, group_job, log, up=GROUP_UP)
            ended = group_job.state.get("phase")
            group_job = None
            if ended == "stopped":  # the check was stopped: the groups after it do not run
                job.finish("stopped")
                return job.state
            if ended != "done":
                job.finish("failed", error=f"{name}: the final check did not finish")
                return job.state
    except Exception as exc:  # noqa: BLE001 - job.json must say how the job ended
        if group_job is not None:
            group_job.finish("failed", error=f"{type(exc).__name__}: {exc}")
        job.finish("failed", error=f"{type(exc).__name__}: {exc}")
        raise
    try:
        apply_group_holm(run_dir)  # the answers are final only after this: if it fails, the run did not finish
    except Exception as exc:  # noqa: BLE001 - job.json must say how the job ended
        job.finish("failed", error=f"{type(exc).__name__}: {exc}")
        raise
    try:
        from evolvekit.app.verdict import build_verdict

        kinds.cache_stump(run_dir / kinds.GROUPS)  # the rule's split, once: every verdict reads it from here
        write_group_exports(root, run_dir, build_verdict(root, run_id))
    except Exception as exc:  # noqa: BLE001 - the files are a convenience, the verdict is the result
        log(f"per kind of case: settings_by_group.json and rule.md could not be written: {exc}")
    job.finish("done")
    return job.state


def apply_group_holm(run_dir: str | Path) -> None:
    """The groups of a per-group run are a choice among several kinds of case:
    once every group is `done`, each group's final comparison pays for the
    others (`confirm.apply_holm`, "kinds of case"; one group changes nothing).
    Each group's `confirm/final/comparison.json` is written back with its
    `holm`, and its `job.json` `final.decision` / `final.confirmed` follow
    `decision_of`. A group with no final comparison is not in the family; a
    run with a group not yet done is left as it is."""
    from evolvekit.confirm import apply_holm, comparison_of, render_markdown

    folders = group_dirs(run_dir)
    jobs = {name: read_job(folder) or {} for name, folder in folders.items()}
    if not folders or any(job.get("phase") != "done" for job in jobs.values()):
        return
    comparisons: dict[str, dict[str, Any]] = {}
    results: dict[str, dict[str, Any]] = {}
    for name, folder in folders.items():
        final = jobs[name].get("final") or {}
        cid = final.get("candidate")
        if not cid or not final.get("comparison"):
            continue
        try:
            loaded = json.loads((folder / "confirm" / "final" / "comparison.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        result = ((loaded.get("per_candidate") or {}).get(cid)) if isinstance(loaded, dict) else None
        if isinstance(result, dict):
            comparisons[name], results[name] = loaded, result
    apply_holm(results, what="kinds of case")
    for name, loaded in comparisons.items():
        folder = folders[name]
        _atomic_write(folder / "confirm" / "final" / "comparison.json", json.dumps(loaded, indent=2) + "\n")
        markdown = folder / "confirm" / "final" / "comparison.md"
        if markdown.is_file():  # the engineers' page says what the Holm step did, as the json does
            _atomic_write(markdown, render_markdown(comparison_of(loaded)))
        decision = decision_of(results[name])
        final = {**jobs[name]["final"], "decision": decision, "confirmed": decision == "use"}
        _atomic_write(folder / JOB, json.dumps({**jobs[name], "final": final}, indent=2) + "\n")


SETTINGS_BY_GROUP = "settings_by_group.json"
RULE_MD = "rule.md"


def _run_groups(root: Path, run_dir: Path) -> dict[str, Any]:
    """The groups a per-group run used: its own copy of `groups.json`, else the study's."""
    from evolvekit.harness.groups import GROUPS as GROUPS_JSON

    for path in (run_dir / GROUPS_JSON, root / GROUPS_JSON):
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict):
            return loaded
    return {}


def write_group_exports(root: str | Path, run_dir: str | Path, document: dict[str, Any]) -> list[Path]:
    """A per-group run's two files in `runs/<id>/downloads/`, from its verdict
    `document`: `settings_by_group.json` -- `{"method", "groups": {name:
    {"cases", "decision", "settings", "from"}}}`, a group's settings the best's
    (`"from": "found"`) only when that group's own decision is `use`, else
    today's (`"today"`, `compile.base_settings`) -- and `rule.md`, which cases
    get which (`groups.rule_lines`). Returns the files written."""
    from evolvekit.app.verdict import _best_of
    from evolvekit.harness import groups as kinds

    root, run_dir = Path(root), Path(run_dir)
    study, harness = run_study_of(root, run_dir), study_harness(root)
    today = base_settings(study, harness, root)
    doc = _run_groups(root, run_dir)
    dirs = group_dirs(run_dir)
    decisions = {name: str(own.get("decision") or "") for name, own in (document.get("groups") or {}).items()}
    out: dict[str, Any] = {"method": doc.get("method"), "groups": {}}
    for name, decision in decisions.items():
        part = (doc.get("groups") or {}).get(name) or {}
        cases = list(part.get("training") or []) + list(part.get("test") or [])
        settings, source = dict(today), "today"
        folder = dirs.get(name)
        if decision == "use" and folder is not None:
            best = _best_of(read_job(folder) or {}, read_rows(folder))
            if best is not None:
                settings, source = {**today, **(best.get("params") or {})}, "found"
        out["groups"][name] = {"cases": cases, "decision": decision, "settings": settings, "from": source}
    lines = document.get("rule_lines") or kinds.rule_lines(doc, decisions)
    folder = run_dir / DOWNLOADS
    folder.mkdir(parents=True, exist_ok=True)
    settings_path, rule_path = folder / SETTINGS_BY_GROUP, folder / RULE_MD
    _atomic_write(settings_path, json.dumps(out, indent=2) + "\n")
    _atomic_write(rule_path, "# Which cases get which settings\n\n" + "\n\n".join(lines)
                  + f"\n\nEach group's settings are in {SETTINGS_BY_GROUP}.\n")
    return [settings_path, rule_path]


BAKEOFF = "bakeoff.json"
"""`{"refs": [...]}` in a bake-off's run directory, written by whoever starts it (`jobs.start`)."""
NO_SEARCH = "branches compared: no search"
NOT_RUN = "the search did not run"
"""How a final check that a search stopped before its first round skips starts (`not_run_words` follows)."""


def not_run_words(stop_reason: Any) -> str:
    """Why a search stopped before its first round, in plain words: what
    follows "The search did not run: ". The engine's own reason for anything
    it has no plain words for."""
    reason = str(stop_reason or "").strip()
    if reason.startswith("time limit reached"):
        return "the time ran out before its first round"  # the limit itself, reached on the starting point
    if reason.startswith("time limit"):
        return "there was not enough time left for its first round"
    if reason.startswith(("budget.max_usd", "budget.max_tokens", "the AI budget was used up")):
        return "the AI budget was used up before its first round"
    if reason.startswith("budget.max_full_evals_per_day"):
        return "today's limit on full runs was reached before its first round"
    if reason == "stopped on request":
        return "it was stopped before its first round"
    return reason or "it stopped before its first round"


def run_bakeoff(root: str | Path, run_id: str, *, seeds: int | None = None,
                log: Callable[[str], None] = print) -> dict[str, Any]:
    """The bake-off (design §5.5): a run with no search whose candidates are
    the branches in `runs/<id>/bakeoff.json`, each checked against the
    starting point (the pinned base) on the held-back cases by the final
    check's paired statistics. `runs.jsonl` holds the starting point and one
    row per branch (its own change, `tree.diff_between`, and its commit).
    `job.final.candidate` is the branch with the largest mean among those whose
    own decision is `use`, else the largest mean (decision 32); `final.decisions`
    holds every branch's. The branches are a choice among several, so with two
    or more each keeps `use` only when Holm over the branches passes too
    (`confirm.apply_holm`). A run whose check was stopped is checked again on the
    same rows (the runs already done are kept); `seeds` asks for that many runs
    per case. Returns the final `job.json`."""
    from evolvekit import tree
    from evolvekit.app import AppError, jobs
    from evolvekit.candidate import SEED_OPERATOR, Candidate
    from evolvekit.ledger import Ledger

    root = Path(root)
    run_dir = root / "runs" / run_id
    state = read_job(run_dir) or {}
    again = bool(state.get("bakeoff")) and (run_dir / CONFIG).is_file() and (run_dir / "runs.jsonl").is_file()
    if again:
        study = run_study_of(root, run_dir)
        stored = state.get("plan") or _read_plan(run_dir)
        checks = max(1, min(int(seeds or stored.get("check_seeds") or DEFAULT_CHECK_SEEDS), len(CHECK_SEEDS)))
        (run_dir / STOP_REQUEST).unlink(missing_ok=True)
        job = Job.resume(run_dir, {**state, "plan": {**stored, "check_seeds": checks}}, "check")
        job.state.pop("final", None)
        entries = list(state["bakeoff"])
    else:
        study = load_study(root)
        if (run_dir / STOP_REQUEST).is_file():  # stopped while starting, as `run_study` says it
            job = Job(run_dir, run_id=run_id, study=study.name, plan={})
            job.finish("stopped", search={"stop_reason": "stopped on request before the check began",
                                          "generations": 0, "aborted": False})
            return job.state
        harness = study_harness(root)
        try:
            refs = json.loads((run_dir / BAKEOFF).read_text(encoding="utf-8"))["refs"]
        except (OSError, ValueError, KeyError, TypeError):
            raise HarnessError(f"runs/{run_id}/{BAKEOFF}: name the branches to compare as {{\"refs\": [...]}}") from None
        try:
            jobs.check_refs(root, study, harness, refs)  # again: a branch may have moved since the start
        except AppError as exc:
            raise HarnessError(str(exc)) from None
        # No rounds: the compiled config keeps the one generation it must have to load, and no driver runs it
        # (a blocked plan is not blocked here: it is the search's time that does not fit).
        plan = replace(plan_for(study, harness, measured(root), bakeoff=True), generations=1, rounds=0, children=len(refs),
                       blocked="", ways_out=())
        write_run(study, harness, plan, root, run_id, bakeoff=True)  # pins the base to a commit
        config = load_config(run_dir / CONFIG)
        base = config.problem.tree.base
        repo = tree.Repo(config.problem.tree.repo)
        try:
            checked = jobs.check_refs(root, study, harness, refs, base=base)  # against the pinned base
        except AppError as exc:
            raise HarnessError(str(exc)) from None
        ledger = Ledger(run_dir)
        seed = Candidate(id="g000-c0001", generation=0, block="", source="", operator=SEED_OPERATOR, model="human",
                         provider="human", role="human", commit=base)
        ledger.record_run(seed.to_record())
        entries = []
        for i, ref in enumerate(checked):
            cid = f"g000-c{i + 2:04d}"
            ledger.record_run(Candidate(id=cid, generation=0, block=tree.diff_between(repo, base, ref["commit"]), source="",
                                        operator="given", role="none", parent_id=seed.id, commit=ref["commit"]).to_record())
            entries.append({"ref": ref["ref"], "id": cid, "commit": ref["commit"]})
        checks = max(1, min(int(plan.check_seeds), len(CHECK_SEEDS)))
        job = Job(run_dir, run_id=run_id, study=study.name, plan=plan.to_json(), phase="check", bakeoff=entries)
    try:
        config = load_config(run_dir / CONFIG)
        ids = [e["id"] for e in entries]
        log(f"bake-off: {len(ids)} branch(es) against the starting point on {len(study.test)} held-back case(s), "
            f"{checks} run(s) per case")
        job.update(check={"seeds": checks})
        stop = RunStop(run_dir)
        stop.start(0.0)
        try:
            comparison = confirm(config, run_dir, seeds=list(CHECK_SEEDS[:checks]),
                                 candidates=",".join(ids), instances=[f"{UP}/{case}" for case in study.test],
                                 label="final", family=True, log=log, stop=stop.event)
        except ConfirmStopped:
            job.finish("stopped", search=_no_search(None), final={"stopped": True})
            return job.state
        finally:
            stop.close()
        decisions = {cid: _decision(result) for cid, result in comparison.per_candidate.items()}

        def mean(cid: str) -> float:
            value = (comparison.per_candidate[cid].get("summary") or {}).get("mean")
            return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else -math.inf

        using = [cid for cid in ids if decisions.get(cid) == "use"]
        chosen = max(using or ids, key=mean)  # `max` keeps the first of equals: the order the refs were given
        own = decisions.get(chosen, "keep")
        decision = "use" if own == "use" else "keep" if own in ("keep", "worse") else own
        _write_exports(run_dir, log)
        job.finish("done", search=_no_search(chosen),
                   final={"candidate": chosen, "confirmed": decision == "use", "decision": decision,
                          "decisions": decisions, "seeds": checks, "comparison": "confirm/final/comparison.json"})
    except Exception as exc:  # noqa: BLE001 - job.json must say how the job ended
        job.finish("failed", error=f"{type(exc).__name__}: {exc}")
        raise
    return job.state


def _no_search(best_id: str | None) -> dict[str, Any]:
    return {"stop_reason": NO_SEARCH, "generations": 0, "best_id": best_id, "aborted": False}


def run_study_of(root: str | Path, run_dir: str | Path) -> Study:
    """The study a run was started with: the copy of `study.yaml` the run
    keeps, so its cases, goal and choices stay the run's own when the study
    is edited afterwards. Runs made before runs kept that copy read the study
    folder's, as they always did."""
    pinned = Path(run_dir) / "study.yaml"
    return load_study_file(pinned) if pinned.is_file() else load_study(root)


def final_check(root: str | Path, run_id: str, *, seeds: int | None = None,
                log: Callable[[str], None] = print) -> dict[str, Any]:
    """The final check of a search that has finished, run again: after a stop
    during the check, or a crash in it, or with more `seeds` (runs per case)
    for a firmer answer. `confirm` keeps what it measured, so the runs
    already done are not repeated. Of a run that trades measures it finishes
    the pick whose check was not finished (`check_pick`); without one nothing
    runs. Returns the final `job.json`."""
    root = Path(root)
    run_dir = root / "runs" / run_id
    state = read_job(run_dir)
    _refuse_per_group(run_dir, run_id, state)
    if state and state.get("bakeoff"):  # a bake-off checks every branch again, not the search's best
        return run_bakeoff(root, run_id, seeds=seeds, log=log)
    if not state or not state.get("search"):
        raise HarnessError(f"runs/{run_id}: the search has not finished, so there is nothing to check yet")
    if (state.get("search") or {}).get("aborted"):
        raise HarnessError(f"runs/{run_id}: the search was aborted: {state['search'].get('stop_reason')}")
    study = run_study_of(root, run_dir)
    with _among_picks(root, study):
        if study.trades:
            if seeds is not None:
                raise picks.PickRefused(FIXED_SEEDS)
            if picks.unfinished(root, run=run_id) is not None:
                return _check_pick(root, run_id, None, log=log)
            state = read_job(run_dir) or state  # a check may have ended since
            own = {entry["n"] for entry in picks.entries(root) if entry["run"] == run_id}
            said = {p.get("n") for p in (state.get("final") or {}).get("picks") or [] if isinstance(p, dict)}
            if own and state.get("phase") == "done" and own <= said:
                # Every pick of the run is finished, and job.json says so: nothing is left to check. Without a
                # pick of its own it is its search's own pick; one that died before job.json said so is said now.
                raise picks.PickRefused(ALL_FINISHED.format(run=run_id))
        stored = state.get("plan") or {}
        checks = int(seeds or stored.get("check_seeds") or DEFAULT_CHECK_SEEDS)
        if not 1 <= checks <= len(CHECK_SEEDS):
            raise HarnessError(f"the final check takes 1 to {len(CHECK_SEEDS)} runs per case, not {checks}")
        state = {**state, "plan": {**stored, "check_seeds": checks}}
        (run_dir / STOP_REQUEST).unlink(missing_ok=True)
        job = Job.resume(run_dir, state, "check")
    # The run's own numbers, so a resumed check adds runs by the same measure
    # the run did; with explicit `seeds` the check does exactly that many.
    plan = _check_plan(stored, study, check_seeds=checks)
    try:
        config = load_config(run_dir / CONFIG)
        written = _write_tradeoff(root, run_dir, study, log)
        _final_check(study, plan, config, run_dir, job, log, extend=seeds is None, tradeoff=written)
    except Exception as exc:  # noqa: BLE001 - job.json must say how the job ended
        job.finish("failed", error=f"{type(exc).__name__}: {exc}")
        raise
    return job.state


CONVERGED_KEYS = ("converged", "flat_rounds", "window", "used_s")
"""What `_round_hook` writes into `job.json`'s `search` when the search has settled."""


def _min_big_steps(config: Any) -> int:
    """The big steps a plateau waits for (`stop.min_big_steps`), as the driver's
    `StopPolicy` reads it: 0 for a run that takes none (a study compiles with
    `big_step_every: 0`) or a config without a stop section."""
    search, stop = getattr(config, "search", None), getattr(config, "stop", None)
    if not getattr(search, "takes_big_steps", False):
        return 0
    return int(getattr(stop, "min_big_steps", 0) or 0)


def _trades(config: Any) -> bool:
    """Whether the run trades measures (`evaluate.score.measures`)."""
    return bool(getattr(getattr(getattr(config, "evaluate", None), "score", None), "measures", None))


def _search_end(config: Any) -> dict[str, str]:
    """When the search of a run that trades measures ended, for `job.json`:
    its points are checked whenever a person picks one."""
    return {"search_finished_at": _now()} if _trades(config) else {}


def _min_rounds(config: Any) -> int:
    """The fewest flat rounds that can call a search settled: one more than its
    measures when it trades several (`evaluate.score.measures`: the first
    balances ask for each end and the middle, and with fewer rounds the one
    end may not have been asked for); else `CONVERGE_MIN_ROUNDS`."""
    score = getattr(getattr(config, "evaluate", None), "score", None)
    return max(CONVERGE_MIN_ROUNDS, len(getattr(score, "measures", None) or ()) + 1)


def _best_id(summary: Any, traded: bool) -> str | None:
    """The search's best, for `job.json`; None of a run that trades measures
    (`traded`): its driver's best is the first under the last round's balance,
    and no combination is such a study's answer."""
    return summary.best.id if summary.best and not traded else None


def _searched(job: Job, summary: Any, generations: int, *, traded: bool = False) -> dict[str, Any]:
    """`job.json`'s `search` once the driver has returned: how it stopped, and,
    when the round hook ended it because it settled (`summary.converged`),
    what the hook wrote of that (`CONVERGED_KEYS`) -- kept, not overwritten,
    and `converged: true` even when the hook's write failed. A resumed session
    that ran no round (the settled search had no round left) keeps what the
    session before it wrote, its stop reason included: the search it continues
    is the one that settled. A search that ran rounds this session and did not
    settle keeps none of them."""
    earlier = job.state.get("search") or {}
    reason = summary.stop_reason
    if getattr(summary, "converged", False):
        kept = {**{k: earlier[k] for k in CONVERGED_KEYS if k in earlier}, "converged": True}
    elif not getattr(summary, "generations", 0) and earlier.get("converged") is True:
        kept = {k: earlier[k] for k in CONVERGED_KEYS if k in earlier}
        reason = earlier.get("stop_reason") or reason
    else:
        kept = {}
    return {"stop_reason": reason, "generations": generations,
            "best_id": _best_id(summary, traded), "aborted": summary.aborted, **kept}


def _round_hook(run_dir: Path, job: Job, plan: Plan, *, min_big_steps: int = 0,
                min_rounds: int = CONVERGE_MIN_ROUNDS, traded: bool = False,
                log: Callable[[str], None] = print) -> Callable[[int], str | None]:
    """The driver's `on_round` for a study's search: after every round, the
    plan re-estimated from the rounds measured (`plan.replan`) goes into
    `job.json`'s plan -- `rounds_done`, `rounds_left`, `measured`, beside the
    planned numbers, which stay -- and the answer is whether to end the search
    (None: go on): `plan.converged`'s reason when the search has settled and
    its rounds are the plan's own (rounds or generations set by hand are a
    decision: re-estimated, never ended early). Then `job.json`'s `search`
    says `converged`, the flat rounds, the window and the active seconds used
    (`used_s`: what the final check counts the saved time from). It is read
    from the events every time, so a resumed run answers as the uninterrupted
    one would. `min_big_steps`: the big steps a plateau waits for
    (`_min_big_steps`); `min_rounds`: the fewest flat rounds it takes
    (`_min_rounds`); `traded`: the run trades measures (`_trades`), and says
    nothing while the round asked about is not on record: it may have added
    to the trade-off. A file that cannot be read or written is logged and
    skipped: the answer never depends on the write."""

    from evolvekit.events import read_events
    from evolvekit.stopping import active_seconds

    def on_round(generation: int) -> str | None:
        try:
            events = read_events(run_dir)
        except OSError as exc:
            log(f"gen {generation:<2} the plan was not re-estimated: events.jsonl could not be read ({exc})")
            return None
        records, used_s = tuple(round_records(events)), active_seconds(events)
        replanned = replan(plan, Measured(records, used_s=used_s))
        try:
            job.update(plan={**(job.state.get("plan") or {}), **replanned.measured_json()})
        except OSError as exc:
            log(f"gen {generation:<2} job.json could not be rewritten with the re-estimated plan ({exc})")
        if {"rounds", "generations"} & set(plan.adjusted):
            return None
        if traded and (not records or records[-1].generation < generation):
            return None
        settled = converged(records, planned_rounds=plan.rounds, min_big_steps=min_big_steps, min_rounds=min_rounds,
                            traded=traded)
        if not settled.converged:
            return None
        try:
            job.update(search={**(job.state.get("search") or {}), "converged": True,
                               "flat_rounds": settled.flat_rounds, "window": settled.window, "used_s": used_s})
        except OSError as exc:
            log(f"gen {generation:<2} job.json could not be rewritten with the settled search ({exc})")
        return settled.reason

    return on_round


LAST_SESSION = ("error", "final", "check", "search_finished_at")
"""How `job.json` says the last session of a run ended; one that searches on says it anew."""


@contextmanager
def _among_picks(root: Path, study: Study, *, unfinished_of: str | None = None) -> Iterator[None]:
    """The study's picks held still (`picks.study_lock`) while a run that
    trades measures is taken up again, until its `job.json` says that it
    goes; refused while the check of a pick goes, and while one of the run
    `unfinished_of` is not finished. Nothing for any other run."""
    if not study.trades:
        yield
        return
    with picks.study_lock(root):
        open_ = picks.unfinished(root, run=unfinished_of) if unfinished_of is not None else None
        if open_ is not None:
            raise picks.PickRefused(f"finish pick {picks.place(open_)}'s check first")
        yield


def _stored_plan(stored: dict[str, Any], config: Any) -> Plan:
    """The plan a resumed run re-estimates from, as far as `replan` and
    `converged` read it: its children per round, its seconds of search, its
    planned rounds and what was set by hand (`job.json`'s plan, else the
    compiled run's own numbers: the rounds are its generations but the two of
    headroom)."""
    children = stored.get("children")
    search_s = stored.get("search_s")
    if not isinstance(search_s, (int, float)):
        search_s = (config.budget.max_hours or 0.0) * 3600.0
    rounds = stored.get("rounds")
    if not isinstance(rounds, int) or isinstance(rounds, bool):
        generations = getattr(config.search, "generations", None)
        rounds = max(0, generations - 2) if isinstance(generations, int) else 0
    adjusted = stored.get("adjusted")
    return replace(Plan.fixed(children=int(children) if isinstance(children, int) and children > 0
                              else config.search.children_per_generation), search_s=float(search_s),
                   rounds=rounds, adjusted=tuple(str(a) for a in adjusted) if isinstance(adjusted, list) else ())


def _check_plan(stored: dict[str, Any], study: Study, *, check_seeds: int | None = None) -> Plan:
    """The plan a run was started with, as far as the final check reads it
    (`plan.json`, or the copy in `job.json`): its runs per case, workers,
    time per run and hours. The rest of the plan is the search's, and the
    compiled `evolvekit.yaml` already holds that."""
    seeds = int(check_seeds or stored.get("check_seeds") or DEFAULT_CHECK_SEEDS)
    return replace(
        Plan.fixed(), check_seeds=seeds, workers=max(1, int(stored.get("workers") or 1)),
        run_s=float(stored.get("run_s") or 1.0), hours=float(stored.get("hours") or 0.0), test_cases=len(study.test),
    )


def resume_study(
    root: str | Path,
    run_id: str,
    *,
    models: dict[str, Any] | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """A run that stopped or died during its search, continued on the same
    directory: the engine rebuilds its archive from `runs.jsonl`, charges
    what the run already spent, and finishes the generations the plan holds
    -- the ones it did are not done again; then the final check, exactly as
    `run_study` does it. `job.json` keeps the run's first `started_at` (the
    study's hours count from there) and gains `resumed_at`.

    `models` is accepted as `run_study` takes it, and is not needed: the run
    was compiled with the models it was started with, and the compiled
    `evolvekit.yaml` in the run directory is what resumes. Returns the final
    `job.json`."""
    from evolvekit.search.driver import Driver

    root = Path(root)
    run_dir = root / "runs" / run_id
    _refuse_per_group(run_dir, run_id, read_job(run_dir))
    # Not the phase in `job.json`: a run that died still says `search` there;
    # whether its process lives is for whoever starts the resume to judge.
    if not (run_dir / CONFIG).is_file() or not (run_dir / "runs.jsonl").is_file():
        raise HarnessError(f"runs/{run_id}: the search never began, so there is nothing to continue; start the study again")
    study = run_study_of(root, run_dir)
    with _among_picks(root, study, unfinished_of=run_id):
        state = read_job(run_dir) or {}  # a check may have ended since
        stored = state.get("plan") or _read_plan(run_dir)
        # The generations on record: the engine reports the ones *this* session
        # finishes, and the run's count is the plan's in all.
        before = max((int(r.get("generation") or 0) for r in read_jsonl(run_dir / "runs.jsonl")), default=0)
        (run_dir / STOP_REQUEST).unlink(missing_ok=True)
        job = Job.resume(run_dir, {**state, "plan": stored, "run_id": run_id, "study": study.name}, "search")
    earlier, written = job.state.get("final"), None
    for old in LAST_SESSION:
        job.state.pop(old, None)
    _drop_tradeoff(run_dir, study, log)
    try:
        config = load_config(run_dir / CONFIG)
        hook = _round_hook(run_dir, job, _stored_plan(stored, config), min_big_steps=_min_big_steps(config),
                           min_rounds=_min_rounds(config), traded=_trades(config), log=log)
        summary = Driver(config, run_dir=run_dir, log=log, on_round=hook).run()
        job.update(search=_searched(job, summary, before + summary.generations, traded=_trades(config)),
                   **_search_end(config))
        if summary.aborted:
            job.finish("failed", error=summary.stop_reason, **_kept_pick(root, run_id, study, earlier))
            return job.state
        written = _write_tradeoff(root, run_dir, study, log)
        if summary.stop_reason == "stopped on request":
            job.finish("stopped", **_kept_pick(root, run_id, study, earlier, written))
            return job.state
        _final_check(study, _check_plan(stored, study), config, run_dir, job, log, tradeoff=written)
    except Exception as exc:  # noqa: BLE001 - job.json must say how the job ended
        job.finish("failed", error=f"{type(exc).__name__}: {exc}", **_kept_pick(root, run_id, study, earlier, written))
        raise
    return job.state


def continue_study(
    root: str | Path,
    run_id: str,
    *,
    hours: float,
    models: dict[str, Any] | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """A run that finished -- `done`, or `stopped` with its search on record,
    or a session of it whose process died with the plan's search on record
    (`failed`, or still `search` in `job.json`; `jobs.can_continue` says which)
    -- searched on for `hours` more on the same directory, then checked
    again. The extra time buys as many rounds as the plan would give a
    study of `hours` with this run's measured numbers (at least one), and the
    engine runs exactly those, bounded by the time: `budget.max_hours` is
    rewritten for this session to what the run has used plus `hours`, so
    the clock the engine keeps across sessions ends `hours` from now, and its
    patience grows by the rounds so a plateau the first session reached does
    not end this one at once. The final check runs again in the same
    `confirm/final/` directory: a candidate it has measured already costs
    nothing more. `job.json` keeps the run's first `started_at` and gains
    `continued_at` and `hours_added`.

    `models` is accepted as `run_study` takes it, and is not needed: the
    compiled `evolvekit.yaml` in the run directory holds the models the run
    was started with. Returns the final `job.json`."""
    from evolvekit.events import read_events
    from evolvekit.search.driver import Driver
    from evolvekit.stopping import active_seconds

    root = Path(root)
    run_dir = root / "runs" / run_id
    _refuse_per_group(run_dir, run_id, read_job(run_dir))
    study = run_study_of(root, run_dir)
    with _among_picks(root, study, unfinished_of=run_id):
        state = read_job(run_dir) or {}
        search = state.get("search") or {}
        # `failed` or `search`: a session (a continuation, say) whose process died after the search
        # of its plan was on record -- the app launches one only when no process has the run.
        if (state.get("phase") not in ("done", "stopped", "failed", "search") or not search or search.get("aborted")
                or not (run_dir / CONFIG).is_file() or not (run_dir / "runs.jsonl").is_file()):
            raise HarnessError(f"runs/{run_id}: the search has not finished, so there is nothing to continue from")
        hours = float(hours)
        if not hours > 0:
            raise HarnessError("hours: more than 0")
        harness = study_harness(root)
        stored = state.get("plan") or _read_plan(run_dir)
        rounds = max(1, _more_plan(study, harness, stored, hours, _run_operators(run_dir)).rounds)
        before = max((int(r.get("generation") or 0) for r in read_jsonl(run_dir / "runs.jsonl")), default=0)
        (run_dir / STOP_REQUEST).unlink(missing_ok=True)
        job = Job.resume(run_dir, {**state, "plan": stored, "run_id": run_id, "study": study.name}, "search")
    earlier, written = job.state.get("final"), None
    for old in LAST_SESSION:
        job.state.pop(old, None)
    _drop_tradeoff(run_dir, study, log)
    # The same moment as `resumed_at`: a resume after this one is younger.
    job.update(continued_at=job.state["resumed_at"], hours_added=hours)
    log(f"continuing runs/{run_id} for {hours:g} h more: {rounds} round(s), then "
        f"{'the trade-off' if study.trades else 'the final check'} again")
    try:
        config = load_config(run_dir / CONFIG)
        used_h = active_seconds(read_events(run_dir)) / 3600.0
        config = replace(
            config,
            budget=replace(config.budget, max_hours=used_h + hours,
                           max_full_evals_per_day=config.budget.max_full_evals_per_day
                           + rounds * config.search.children_per_generation),
            stop=replace(config.stop, patience=config.stop.patience + rounds),
        )
        summary = Driver(config, run_dir=run_dir, log=log).run(generations=rounds)
        job.update(search={
            "stop_reason": summary.stop_reason, "generations": before + summary.generations,
            "best_id": _best_id(summary, _trades(config)), "aborted": summary.aborted,
        }, **_search_end(config))
        if summary.aborted:
            job.finish("failed", error=summary.stop_reason, **_kept_pick(root, run_id, study, earlier))
            return job.state
        written = _write_tradeoff(root, run_dir, study, log)
        if summary.stop_reason == "stopped on request":
            job.finish("stopped", **_kept_pick(root, run_id, study, earlier, written))
            return job.state
        _final_check(study, _check_plan(stored, study), config, run_dir, job, log, tradeoff=written)
    except Exception as exc:  # noqa: BLE001 - job.json must say how the job ended
        job.finish("failed", error=f"{type(exc).__name__}: {exc}", **_kept_pick(root, run_id, study, earlier, written))
        raise
    return job.state


def _more_plan(study: Study, harness: Harness, stored: dict[str, Any], hours: float,
               operators: dict[str, float] | None = None) -> Plan:
    """The plan `hours` would buy this run: `plan_for` on the run's own
    measured numbers (`run_s` from `plan.json`, which is the time limit plus
    the overhead the preview measured, or the whole measured run when the
    application does not stop itself), not today's preview, and on the run's
    own operators (`_run_operators`)."""
    limit = float(study.limits.time_per_case_s)
    run_s = float(stored.get("run_s") or limit)
    numbers = {"overhead_s": max(0.0, run_s - limit) if harness.time_limit.accepts else 0.0, "wall_s": run_s}
    return plan_for(study, harness, numbers, hours=hours, operators=operators)


def _run_operators(run_dir: Path) -> dict[str, float] | None:
    """The operator shares a run was compiled with (`search.operators` of its
    `evolvekit.yaml`); None when it cannot be read."""
    try:
        loaded = yaml.safe_load((run_dir / CONFIG).read_text(encoding="utf-8"))
        operators = loaded["search"]["operators"]
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        return None
    return {str(k): float(v) for k, v in operators.items()} if isinstance(operators, dict) else None


def _read_plan(run_dir: Path) -> dict[str, Any]:
    try:
        loaded = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


_decision = decision_of
"""What one candidate's comparison says (`confirm.decision_of`); the name stays for its importers."""


def _extend_check(
    study: Study, plan: Plan, config: Any, run_dir: Path, job: Job, log: Callable[[str], None], *,
    stop: threading.Event, time_left_s: Callable[[], float], confirm: Callable[..., Any] = confirm, up: str = UP,
    extend: bool = True, label: str = "final", first: Any = None, begun: int | None = None,
    on_second: Callable[[int], None] | None = None,
) -> tuple[Any, int]:
    """The final check with `plan.check_seeds` runs per case, its answer read
    once (look 1); while that answer is still open (`keep`), seeds remain,
    the time left pays for at least one more run per case and nothing asked
    for a stop, and more runs could still help (`confirm.runs_can_help`: the
    runs' own noise is a real share of what keeps it open; else the log says
    the cases set the answer and `check.limited_by` is "cases"), every run
    the seeds and the time allow is added at once and
    the answer is read once more (look 2) -- the answer, whatever it says.
    Never a look in between: stopping the moment an answer looks good would
    say "use" for a change that is no better far more often than the rule
    promises (decision 12). `confirm` keeps the runs it did, so the second
    call names the whole seed list and only the new seeds are run. Returns
    the last comparison and its runs per case; `job.json` says how many it is
    on (`check.seeds`). `up` is the way from the run's folder to the study's
    (`GROUP_UP` for a group's folder). `extend=False` (a check of an explicit
    number of runs) is never extended.

    A pick's check (`check_pick`) has its own `label` and may go on where it
    was: `first` is its first read, when that was written, and is not made
    again. `on_second` is told the runs per case of the second read before its
    first run; a check that had `begun` it makes exactly that one."""
    m = len(study.test)
    seed_cost_s = math.ceil(2 * m / max(1, plan.workers)) * float(plan.run_s)
    instances = [f"{up}/{case}" for case in study.test]
    seeds = max(1, min(int(plan.check_seeds), len(CHECK_SEEDS)))
    which = {} if label == "final" else {"label": label, "pick": int(label.rpartition("-")[2])}

    def look(count: int) -> tuple[Any, dict[str, Any]]:
        job.update(check={"seeds": count, **which})
        comparison = confirm(config, run_dir, seeds=list(CHECK_SEEDS[:count]), instances=instances, label=label,
                             log=log, stop=stop)
        (_cid, result), = comparison.per_candidate.items()
        return comparison, result

    if first is None:
        comparison, result = look(seeds)
    else:
        comparison, seeds = first, len(first.seeds)
        (_cid, result), = first.per_candidate.items()
        job.update(check={"seeds": seeds, **which})
    if begun is not None:
        extend = False  # decided before it was interrupted: how many runs is not asked again
    if extend and _decision(result) == "keep" and not result.get("identical") and not runs_can_help(result):
        # The runs' noise is a small part of what keeps the answer open (A1.3): only more
        # held-back cases could firm it up, so no run is added.
        log("final check: " + LIMITED_BY_CASES)
        job.update(check={"seeds": seeds, "limited_by": "cases", **which})
        extend = False
    added = _runs_to_add(result, seeds, seed_cost_s, time_left_s, stop) if extend else 0
    if begun is not None:
        added = max(0, begun - seeds)
    if added:
        seeds += added
        if on_second is not None:
            on_second(seeds)
        log(f"final check: added {added} run{'s' if added != 1 else ''} per held-back case and read the answer again")
        comparison, result = look(seeds)
    looks = getattr(comparison, "looks", None)
    if isinstance(looks, int):
        log(f"final check: the answer was read {looks} time{'s' if looks != 1 else ''}")
    return comparison, seeds


def _runs_to_add(result: dict[str, Any], seeds: int, seed_cost_s: float, time_left_s: Callable[[], float],
                 stop: threading.Event) -> int:
    """How many runs per case the extension adds after look 1: 0 unless the
    answer is still open (`keep`) and nothing asked for a stop; else as many
    as the seeds left and the time left pay for. A change every run of which
    gave exactly today's result is never extended: more runs cannot open it.
    (Whether the runs can help at all is `_extend_check`'s, before this.)"""
    if _decision(result) != "keep" or result.get("identical") or stop.is_set():
        return 0
    left = len(CHECK_SEEDS) - seeds
    if left <= 0:
        return 0
    if seed_cost_s <= 0:
        return left
    return max(0, min(left, int(time_left_s() // seed_cost_s)))


def _time_left(job: Job, plan: Plan) -> Callable[[], float]:
    """Seconds of the study's hours left, counted from the run's start: the
    extension of the check stays inside the time the study was given. A run
    continued with more time counts the hours added from the continuation."""
    end = hours_end(job.state, plan.hours)
    return (lambda: 0.0) if end is None else (lambda: (end - datetime.now(timezone.utc)).total_seconds())


def hours_end(state: dict[str, Any], hours: float) -> datetime | None:
    """When the study's `hours` are over, as `_time_left` counts them: `state` is the run's `job.json`.
    None when it does not say when the run started."""
    moment = state.get("started_at")
    if state.get("continued_at") and state.get("hours_added"):
        moment, hours = state["continued_at"], state["hours_added"]
    try:
        started = datetime.fromisoformat(str(moment))
    except (ValueError, TypeError):
        return None
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return started + timedelta(hours=float(hours))


TRADEOFF = "tradeoff.json"
"""`runs/<id>/tradeoff.json`: the trade-off document of a run that trades measures (`write_tradeoff`)."""
NOT_CHECKED = "no point of the trade-off has been checked"
"""What is recorded in place of such a run's final check: which point to check is a person's choice."""


def _ended_words(search: dict[str, Any]) -> str:
    """How many rounds a search ran and how it ended, in plain words, for the
    trade-off document; the engine's own reason for anything there are none for."""
    rounds, reason = search.get("generations"), str(search.get("stop_reason") or "").strip().rstrip(".")
    if not isinstance(rounds, int) or isinstance(rounds, bool):
        return ""
    ran = f"the search ran {rounds} round{'s' if rounds != 1 else ''}"
    why = ""
    if reason.startswith(("generations exhausted", "the run directory already holds its")):
        why = "the planned rounds were done"
    elif reason.startswith(("converged", "stop.patience reached: no combination added")):
        why = "it settled: no round added to the trade-off beyond the noise"
    elif reason.startswith("time limit"):
        why = "its time was used"
    elif reason.startswith(("budget.max_usd", "budget.max_tokens", "the AI budget was used up")):
        why = "the AI budget was used up"
    elif reason.startswith("budget.max_full_evals_per_day"):
        why = "the day's limit on full runs was reached"
    elif reason.startswith("stopped on request"):
        why = "it was stopped"
    return f"{ran} and ended because {why}" if why else f"{ran} and ended ({reason})" if reason else ran


def write_tradeoff(root: Path, run_dir: Path, study: Study, harness: Harness) -> Path | None:
    """The run's trade-off document under the study's own goal, as
    `runs/<id>/tradeoff.json`: what `study rerank` makes of the same goal, and
    in its notes that nothing was checked while nothing was, how the search
    ended (`job.json`) and how many combinations broke a limit. Its path; None when the study
    trades no measures, its starting point has no full-case results, or
    nothing but the starting point was run."""
    from evolvekit.harness import rerank  # it reads runs through this module

    if not study.trades:
        return None
    goal = rerank.study_goal(study, harness)
    try:
        found = rerank.pool(run_dir, limits=None)
    except rerank.NoStart:
        return None
    if all(row.id == found.start.id for row in found.rows):
        return None
    ended = _ended_words((read_job(run_dir) or {}).get("search") or {})
    used = picks.used(root, study)
    unchecked = used is not None and not picks.finished(root, run_dir.name)
    document = rerank.document_of(found, goal, study=root.name, picks=used, notes=[
        *(["no point has been checked on the held-back cases"] if unchecked else []), *([ended] if ended else [])])
    broke = sum(1 for point in document["points"] if point["broke"] and point["id"] != found.start.id)
    if broke:
        document["notes"].append(f"{broke} combination{'s' if broke != 1 else ''} broke a limit you set")
    return rerank.write(run_dir / TRADEOFF, document)


def _write_tradeoff(root: Path, run_dir: Path, study: Study, log: Callable[[str], None]) -> Path | None:
    """`write_tradeoff` once a search has ended, stopped on request included,
    and once a pick's check has: the run ends as it would have without the document, which `study rerank`
    can make again. When none is written, one of an earlier end of the search
    does not stay in its place (`_drop_tradeoff`)."""
    if not study.trades:
        return None
    written = None
    try:
        written = write_tradeoff(root, run_dir, study, study_harness(root))
    except Exception as exc:  # noqa: BLE001 - the search is done; a document is never worth failing it
        log(f"the trade-off could not be written: {exc}")
    if written is None:
        _drop_tradeoff(run_dir, study, log)
    return written


def _drop_tradeoff(run_dir: Path, study: Study, log: Callable[[str], None]) -> None:
    """Removes the trade-off document of an earlier end of the run's search."""
    if not study.trades:
        return
    try:
        (run_dir / TRADEOFF).unlink(missing_ok=True)
    except OSError as exc:
        log(f"an earlier {TRADEOFF} could not be removed: {exc}")


def tradeoff_of(run_dir: Path, job: dict[str, Any]) -> str | None:
    """The file name of the trade-off document of a run in the state `job`:
    of one that is done the one it ended with, of one that stopped or failed
    the one that is there; None while it goes."""
    if job.get("phase") == "done":
        return (job.get("final") or {}).get("tradeoff")
    return TRADEOFF if job.get("phase") in ("stopped", "failed") and (run_dir / TRADEOFF).is_file() else None


NOT_CHOSEN = "no combination has been chosen yet"
"""Why nothing is exported of a run that trades measures before a point of it was checked."""
ALL_FINISHED = "every pick of run {run} is finished, so no check of it is waiting"
"""Why the final check of a run that trades measures, all of whose picks are finished, runs nothing."""
FIXED_SEEDS = "a pick's runs per case are fixed by the study"
"""Why the final check of a run that trades measures takes no runs per case of its own."""


class ExportFailed(HarnessError):
    """The harness's runner did not write an export."""


def export_path(run_dir: str | Path, name: str, case: str | None = None) -> Path:
    """Where the export `name` of a run is written: `downloads/<name>.<suffix>`,
    or `downloads/<name>-<case>.<suffix>` for a per-case export."""
    return Path(run_dir) / DOWNLOADS / f"{name}{'-' + Path(case).stem if case else ''}{EXPORT_SUFFIX.get(name, '.out')}"


def _best_values(run_dir: Path) -> dict[str, Any]:
    rows = read_rows(run_dir, strict=False)
    if trades(rows):  # nobody chose its first: the point of its standing pick
        try:
            picks.entries(run_dir.parent.parent)
        except picks.LedgerUnreadable as exc:  # not "none chosen": which one is, is not known
            raise HarnessError(f"runs/{run_dir.name}: {' '.join(str(exc).split())}") from None
        standing = picks.answer(run_dir.parent.parent, run_dir.name) or {}
        chosen = next((row for row in rows if str(row.get("id")) == standing.get("id")), None)
        if chosen is None:
            raise HarnessError(f"runs/{run_dir.name}: {NOT_CHOSEN}")
        return dict(chosen.get("params") or {})
    best = rank(rows, 1)
    if not best:
        raise HarnessError(f"runs/{run_dir.name}: the run has no result to export yet")
    return dict(best[0].get("params") or {})


def write_exports(root: str | Path, run_dir: str | Path, values: dict[str, Any] | None = None, *,
                  names: list[str] | None = None, case: str | None = None, folder: Path | None = None) -> list[Path]:
    """The harness's exports of `values` (the run's best when None) into
    `runs/<id>/downloads/`, by the harness's runner: every export that applies
    to what the study tunes (settings, data), a per-case export (`requests`)
    once per case -- or only `names`, for `case` alone when given. Exports
    written from other values are removed first, so what is in the folder is
    always of one set of values. With `folder` they are written there, and the
    run's own stay as they are. Returns the files written; raises
    `ExportFailed` when the runner does not write one."""
    root, run_dir = Path(root), Path(run_dir)
    study, harness = load_study(root), study_harness(root)
    if names is None:
        tuned = run_study_of(root, run_dir)
        kinds = ({"settings"} if tuned.tuned_settings() else set()) | ({"data"} if tuned.data else set())
        names = [name for name, export in harness.exports.items() if export.applies_to in kinds]
        cases = tuned.training + tuned.test
        if not names:  # a code study tunes nothing an export writes
            return []
    else:
        cases = [case] if case else []
    if values is None:
        values = _best_values(run_dir)
    scratch = folder or run_dir / DOWNLOADS
    scratch.mkdir(exist_ok=True)
    stored = scratch / "values.json"
    try:
        same = json.loads(stored.read_text(encoding="utf-8")) == values
    except (OSError, ValueError):
        same = False
    if not same:
        for old in scratch.iterdir():
            if old.is_file() and old != stored:
                old.unlink()
    stored.write_text(json.dumps(values, indent=2), encoding="utf-8")
    runner = runner_command(study, harness, str(root / "harness" / "runner.py"))
    written = []
    for name in names:
        for one in (cases if name == "requests" else [case] if case else [None]):
            out = scratch / export_path(run_dir, name, one).name
            argv = runner + ["export", "--format", name, "--values", str(stored), "--study", str(run_dir / STUDY_RUN),
                             "--out", str(out)]
            if one:
                argv += ["--case", str((root / one).resolve())]
            done = subprocess.run(argv, cwd=run_dir, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=EXPORT_TIMEOUT_S, creationflags=no_window_flags())
            if done.returncode != 0 or not out.is_file():
                said = (done.stderr.strip().splitlines() or ["no message"])[-1]
                raise ExportFailed(f"the export {name} failed: {said}")
            written.append(out)
    return written


def _write_exports(run_dir: Path, log: Callable[[str], None], up: str = UP) -> None:
    """The exports of the run's best, so a finished run always has its files;
    the answer stands without them when the runner cannot write one. The study
    folder is `up` from the run's folder."""
    root = run_dir
    for _ in up.split("/"):
        root = root.parent
    try:
        write_exports(root, run_dir)
    except Exception as exc:  # noqa: BLE001 - an export is a convenience, the verdict is the result
        log(f"final check: the exports could not be written: {exc}")


def _final_check(study: Study, plan: Plan, config: Any, run_dir: Path, job: Job, log: Callable[[str], None], *,
                 extend: bool = True, up: str = UP, tradeoff: Path | None = None) -> None:
    """The best against the starting point on the held-back cases; with
    `extend`, more runs per case while time remains and the answer is open.
    `up` is the way from the run's folder to the study's (`GROUP_UP` for a
    group's folder of a per-group run). A search that stopped before its
    first round has nothing to check, and says so (`not_run_words`): never
    that the starting point stayed the best, which no round looked into. A
    study that trades measures ends with its curve (`tradeoff`, its document)
    and what its picks said so far (`_picked`); before its first pick, the
    search picks a point by itself when its study says so (`_first_pick`),
    else nothing is checked: no combination is its answer before a person
    picks one."""
    search, traded = job.state.get("search") or {}, _trades(config)
    written = {"tradeoff": tradeoff.name} if tradeoff else {}
    picked = _picked(run_dir.parent.parent, run_dir.name, written) if traded else None
    if picked is not None:
        _write_exports(run_dir, log, up)
        job.finish("done", final=picked)
        return
    if search.get("generations") == 0 and search.get("stop_reason") != NO_SEARCH:
        if read_jsonl(run_dir / "runs.jsonl") and not traded:
            _write_exports(run_dir, log, up)  # today's settings, as for any finished run
        job.finish("done", final={"skipped": f"{NOT_RUN}: {not_run_words(search.get('stop_reason'))}",
                                  "not_run": True, **written})
        return
    if traded:
        if not _first_pick(study, run_dir, job, search, written, log):
            job.finish("done", final={"skipped": NOT_CHECKED, **written})
        return
    if not study.test:
        _write_exports(run_dir, log, up)
        job.finish("done", final={"skipped": "no cases were held back, so there is no final check"})
        return
    rows = read_rows(run_dir)
    best = rank(rows, 1)
    if not best or best[0].get("operator") == "human-seed":
        if best:
            _write_exports(run_dir, log, up)
        job.finish("done", final={"skipped": "the starting point stayed the best: there is nothing to check"})
        return
    job.update(phase="check")
    stop = RunStop(run_dir)
    stop.start(0.0)
    try:
        comparison, seeds = _extend_check(
            study, plan, config, run_dir, job, log, stop=stop.event,
            time_left_s=_time_left(job, plan) if extend else (lambda: 0.0), up=up, extend=extend,
        )
    except ConfirmStopped:
        job.finish("stopped", final={"stopped": True})
        return
    finally:
        stop.close()
    (cid, result), = comparison.per_candidate.items()
    decision = _decision(result)
    _write_exports(run_dir, log, up)
    final = {"candidate": cid, "confirmed": decision == "use", "decision": decision,
             "seeds": seeds, "comparison": "confirm/final/comparison.json"}
    if up == UP:  # a warm-started study in a library home: the same runs against the harness defaults'
        try:
            _against_defaults(run_dir.parent.parent, run_dir, study, comparison, decision, log)
        except Exception as exc:  # noqa: BLE001 - a line beside the answer can never cost the answer
            log(f"final check: {DEFAULTS_LABEL}: not measured: {type(exc).__name__}: {exc}")
    if search.get("converged") and extend:
        final["saved"] = _saved(job, plan, search, result, added=seeds - _first_seeds(plan))
    job.finish("done", final=final)


# ---------------------------------------------------------------------------
# the check of a pick
# ---------------------------------------------------------------------------


def _picked(root: Path, run_id: str, written: dict[str, Any]) -> dict[str, Any] | None:
    """`job.json`'s `final` of a run that trades measures, once the check of a
    pick of it is finished: its standing pick (`picks.answer`), every finished
    one, the one that is not, and the document (`written`)."""
    standing = picks.answer(root, run_id)
    if standing is None:
        return None
    open_ = picks.unfinished(root, run=run_id)
    return {"candidate": standing["id"], "confirmed": standing["decision"] == "use", "decision": standing["decision"],
            "seeds": standing["seeds"], "comparison": f"confirm/{standing['label']}/comparison.json", "pick": standing["n"],
            "picks": picks.finished(root, run_id), **written, **({"unfinished": open_["n"]} if open_ is not None else {})}


def _kept_pick(root: Path, run_id: str, study: Study, earlier: Any, written: Path | None = None) -> dict[str, Any]:
    """`job.finish`'s `final` of a run that trades measures, taken up again (resumed, continued), whose session ends
    otherwise than by its final check (stopped, aborted, failed): its standing pick (`_picked`), so that a checked
    pick's answer stays the run's on every page; what the run said before (`earlier`) when the ledger cannot be read
    and that was a pick's. Nothing for a run without a finished pick, nor for one with one goal."""
    if not study.trades:
        return {}
    try:
        final = _picked(root, run_id, {"tradeoff": written.name} if written else {})
        if final is None and isinstance(earlier, dict) and earlier.get("pick") is not None:
            try:
                picks.entries(root)
            except picks.LedgerUnreadable:  # `job.json` is the word on a checked pick while the ledger is torn
                final = earlier
    except Exception:  # noqa: BLE001 - how the session ended is written whatever the ledger says
        return {}
    return {"final": final} if final is not None else {}


def _first_pick(study: Study, run_dir: Path, job: Job, search: dict[str, Any], written: dict[str, Any],
                log: Callable[[str], None]) -> bool:
    """The search's own first pick (`study.pick` "bend" or "levels"), checked in its job as a pick by hand is
    (`check_pick`), when the search neither was aborted nor stopped on request, and the run has no pick of its
    own yet: a run continued after picks picks nothing by itself. Whatever refuses it (three picks used, one
    unfinished, the lock, the ledger, too few held-back cases, no such point) ends the run `done` with the
    sentence why, and spends nothing; so does a first point that is the starting point, or equals it within
    every tolerance (`picks.EQUAL`: its answer is "keep"). False when nothing was picked, and the run is left
    to end as one that waits."""
    if study.pick not in ("bend", "levels") or search.get("aborted") or search.get("stop_reason") == "stopped on request":
        return False
    root, run_id = run_dir.parent.parent, run_dir.name
    try:
        if any(entry["run"] == run_id for entry in picks.entries(root)):
            return False
        plan = picks.first_pick(root, run_id)
        if isinstance(plan, str):
            final: dict[str, Any] = {"skipped": plan}
            if plan == picks.EQUAL:
                final.update(decision="keep", candidate=_first_ranked(run_dir, written))
            job.finish("done", final={**final, **written})
            return True
        check_pick(root, run_id, plan, by=study.pick, job=job, log=log)
    except picks.PickRefused as exc:
        if job.state.get("phase") == "failed":  # refused after its pick was recorded: finished another time
            raise
        log(f"no point was picked: {exc}")
        job.finish("done", final={"skipped": " ".join(str(exc).split()), **written})
    return True


def _first_ranked(run_dir: Path, written: dict[str, Any]) -> str | None:
    """The first point in the order of the run's trade-off document (`written`), None without one."""
    try:
        document = json.loads((run_dir / str(written["tradeoff"])).read_text(encoding="utf-8"))
        return next(str(p["id"]) for p in document["points"] if p.get("rank") == 1)
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return None


def check_pick(root: str | Path, run_id: str, plan: picks.PickPlan | None, *, by: str = "person", job: Job | None = None,
               log: Callable[[str], None] = print) -> dict[str, Any]:
    """The check of one picked point on the held-back cases (design 9): `plan`
    (`picks.plan_pick`), or, None, the pick of the run whose check was stopped
    or died, finished with the roles and the level it started with. `by` says
    who picked; `job` is the run's own when its search picked for itself.

    In this order, so that whenever the process dies the same pick is finished
    and none is lost from the count: the pick in the study's ledger, the run in
    phase `check`, the comparison declared with its roles, the runs. Its answer
    is read at most twice (`_extend_check`), the runs of a read that was not
    written down are read again and not run again, and the study's lock is held
    all the while. Refused (`picks.PickRefused`) before anything is written.
    Returns the final `job.json`."""
    root = Path(root)
    with picks.study_lock(root):
        return _check_pick(root, run_id, plan, by=by, job=job, log=log)


def _check_pick(root: Path, run_id: str, plan: picks.PickPlan | None, *, by: str = "person", job: Job | None = None,
                log: Callable[[str], None] = print) -> dict[str, Any]:
    """`check_pick`, the study's lock held."""
    run_dir = root / "runs" / run_id
    state = read_job(run_dir)
    if state is None:
        raise picks.PickRefused(f"run {run_id} has no readable {JOB}, so no point of it can be checked")
    _nobody_else(root, run_dir, state)
    # A pick to finish was declared after its search ended, also when its process died before `job.json` said so.
    picks.searched(run_id, state, inside=job is not None or plan is None)
    try:
        study, config = run_study_of(root, run_dir), load_config(run_dir / CONFIG)
        if not study.trades:
            raise picks.PickRefused("this run has one goal, so its final check is the check")
        entry = picks.unfinished(root, run=run_id) if plan is None else picks.draft(root, run_dir, plan, by=by)
        if entry is None:
            raise picks.PickRefused(f"no check of run {run_id} is waiting to be finished")
        planned = _planned_check(root, run_dir, study, config, entry)
        stored = stored_check(run_dir, planned)
        if plan is None and (stored is None or stored.looks < 2):  # what is read for good is not asked again
            picks.same_check(root, run_dir, entry["id"], entry["settings"], entry["cases"],
                             fix=f"put it back to finish the check of pick {picks.place(entry)}", n=entry["n"])
    except picks.PickRefused:
        raise
    except (OSError, ValueError, HarnessError) as exc:  # nothing is written yet: no pick is spent
        raise picks.PickRefused(" ".join(str(exc).split())) from None
    if plan is not None:
        entry = picks.declare(root, run_dir, plan, by=by)
    elif entry["state"] != "checking":
        picks.update(root, entry["n"], state="checking")
    stored_plan = state.get("plan") or _read_plan(run_dir)
    if job is None:
        (run_dir / STOP_REQUEST).unlink(missing_ok=True)
        before = {key: value for key, value in state.items() if key not in ("error", "check")}
        job = Job.resume(run_dir, {**before, "plan": stored_plan}, "check")
    else:
        job.update(phase="check")
    stop = RunStop(run_dir)
    stop.start(0.0)
    try:
        try:
            comparison = _read_pick(root, study, stored_plan, config, run_dir, job, log, entry, planned, stop=stop.event)
        except ConfirmStopped:
            picks.update(root, entry["n"], state="stopped", active_s=_active_s(run_dir, entry))
            written = _write_tradeoff(root, run_dir, study, log)
            kept = {"tradeoff": written.name} if written else {}
            job.finish("stopped", final=_picked(root, run_id, kept) or {"stopped": True, "pick": entry["n"], **kept})
            return job.state
        (_cid, result), = comparison.per_candidate.items()
        picks.update(root, entry["n"], state="done", decision=_decision(result), reads=comparison.looks,
                     seeds=len(comparison.seeds), active_s=_active_s(run_dir, entry), finished_at=_now(),
                     limited_by=(job.state.get("check") or {}).get("limited_by"))
        _final_check(study, _check_plan(stored_plan, study), config, run_dir, job, log,
                     tradeoff=_write_tradeoff(root, run_dir, study, log))
    except Exception as exc:  # noqa: BLE001 - job.json must say how the job ended; the pick is finished another time
        try:  # the seconds this session ran count, also when it died (the lock is still held)
            if any(e["n"] == entry["n"] and e["state"] != "done" for e in picks.entries(root)):
                picks.update(root, entry["n"], active_s=_active_s(run_dir, entry))
        except Exception as more:  # noqa: BLE001 - a ledger that cannot be written then is no reason to hide `exc`
            log(f"the seconds of pick {entry['n']}'s check could not be recorded: {more}")
        job.finish("failed", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        stop.close()
    return job.state


def _nobody_else(root: Path, run_dir: Path, state: dict[str, Any]) -> None:
    """Refuse while another process searches or checks in this run."""
    from evolvekit.app import jobs
    from evolvekit.lock import RunLock, lock_owner_alive

    owner = RunLock(run_dir).read() or {}
    if jobs.going(run_dir, state) or (owner.get("pid") not in (None, os.getpid()) and lock_owner_alive(owner)):
        raise picks.PickRefused(f"run {run_dir.name} has not ended yet; wait for it (evolvekit study wait {root.name})")


def _planned_check(root: Path, run_dir: Path, study: Study, config: Any, entry: dict[str, Any]) -> Comparison:
    """The comparison that checks the pick `entry`, as it is declared. Of the
    same point under other roles (`reread_of`) it is the whole answer, read
    from the runs of the earlier pick."""
    from evolvekit.confirm import _first_judged, _run_noise_of, _with_instances

    pick = picks.as_compared(entry)
    if entry.get("reread_of") is not None:
        earlier = next(e for e in picks.entries(root) if e["n"] == entry["reread_of"])
        return read_again(root / earlier["comparison"], label=entry["label"], measures=entry["judged"], pick=pick)
    start = next((row for row in reversed(read_rows(run_dir, strict=False)) if row.get("operator") == SEED_OPERATOR), None)
    if start is None:
        raise picks.PickRefused(f"run {run_dir.name} has no starting point to compare with")
    judged = _first_judged(entry["judged"])
    stage = _with_instances(config, config.final_stage, [f"{UP}/{case}" for case in study.test])
    return Comparison(
        label=entry["label"], objective=str(judged["kpi"]), direction=str(judged["direction"]), stage=stage.id, seeds=[],
        instances=list(stage.instance_names()), baseline_id=str(start["id"]), candidates=[entry["id"]],
        measures=entry["judged"], pick=pick, run_noise=_run_noise_of(start, str(judged["kpi"])))


def _read_pick(root: Path, study: Study, stored_plan: dict[str, Any], config: Any, run_dir: Path, job: Job,
               log: Callable[[str], None], entry: dict[str, Any], planned: Comparison, *, stop: threading.Event) -> Comparison:
    """The answer of the pick `entry`: from what is stored of it, else measured."""
    folder = run_dir / "confirm" / entry["label"]
    stored = stored_check(run_dir, planned)
    if stored is not None and stored.looks >= 1:
        _atomic_write(folder / "comparison.md", render_markdown(stored))  # it may have died before this
    else:
        declare_check(run_dir, planned)
    if stored is not None and stored.looks >= 2:
        return stored
    if entry.get("reread_of") is not None:
        if stored is not None and stored.looks >= 1:
            return stored
        store(folder, planned)
        return planned

    def read(config: Any, run_dir: Path, *, seeds: list[int], label: str, **how: Any) -> Comparison:
        try:
            runs = json.loads((folder / "results.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            runs = []
        if not complete_runs(runs, configurations=[BASELINE, entry["id"]], instances=planned.instances, seeds=seeds):
            return confirm(config, run_dir, seeds=seeds, label=label, candidates=entry["id"], measures=entry["judged"],
                           pick=planned.pick, cache_dir=run_dir / "confirm" / "picks" / "cache", **how)
        # Every run of this read is there, and it was not written down: a run that failed stays failed.
        before = stored_check(run_dir, planned)
        found = read_again(folder / "comparison.json", label=label, measures=entry["judged"], pick=planned.pick, seeds=seeds,
                           looks=before.looks + (set(before.seeds) != set(seeds)))
        store(folder, found)
        return found

    plan = _check_plan(stored_plan, study)
    comparison, _seeds = _extend_check(
        study, plan, config, run_dir, job, log, stop=stop, confirm=read, label=entry["label"],
        time_left_s=partial(_second_read_s, run_dir, stored_plan, plan, len(study.test), entry),
        extend=entry["ordinal"] in picks.SECOND_READ, first=stored if stored is not None and stored.looks >= 1 else None,
        begun=entry.get("begun"), on_second=lambda count: picks.update(root, entry["n"], begun=count))
    return comparison


def _second_read_s(run_dir: Path, stored: dict[str, Any], plan: Plan, cases: int, entry: dict[str, Any]) -> float:
    """The seconds the second read of a pick may take (Decision 15): what the
    study's plan keeps for its final check (`final_check_s`; a plan without it:
    what its first read is planned to take), and never less than the first read
    took. Asked once, after that."""
    planned = stored.get("final_check_s")
    if isinstance(planned, bool) or not isinstance(planned, (int, float)):
        planned = math.ceil(2 * cases * _first_seeds(plan) / plan.workers) * plan.run_s
    return max(float(planned), _active_s(run_dir, entry))


def _active_s(run_dir: Path, entry: dict[str, Any]) -> float:
    """The seconds the check of a pick has run so far, all its sessions."""
    from evolvekit.events import read_events
    from evolvekit.stopping import active_seconds

    return round(active_seconds(read_events(run_dir / "confirm" / entry["label"])), 1)


AGAINST_DEFAULTS = "against_defaults.json"
"""In `confirm/final/`: a warm-started study's final check against the harness defaults' runs (A4.3c)."""
DEFAULTS_LABEL = "against the harness defaults"
DEFAULTS_ID = "defaults"
STARTING_POINT = "starting point"
NO_DEFAULTS = "no finished study on this application started from the harness defaults"
OTHER_CASES = "it held back other cases"
NO_SHARED_RUNS = "its final check has no runs on the same cases and runs"
OTHER_TIME = "it ran at another time per case"
OTHER_VERSION = "it ran on another version of the harness"
UNREADABLE = "the other studies could not be read"


def defaults_comparison(comparison: Any, decision: str, theirs: list[dict[str, Any]], *,
                        key_of_ours: Callable[[str], str | None],
                        key_of_theirs: Callable[[str], str | None]) -> Any:
    """The final check's runs of the side its `decision` names -- the candidate on `use`, else the
    starting point (the warm study's own baseline runs) -- against `theirs`, the baseline runs of a
    study that started from the harness defaults (its `results.json`), paired run by run on the
    same case (`key_of_*`: an instance's case content, None when unknown) and the same check seed:
    a `Comparison` labelled `DEFAULTS_LABEL`, analysed once by the one rule (`confirm.analysed`),
    never extended, no Holm. It is information about the same runs: its decision decides nothing.
    Returns why not instead (`OTHER_CASES`: fewer than two held-back cases in common;
    `NO_SHARED_RUNS`: fewer than two with a check seed both ran on every one of them)."""
    from evolvekit.confirm import BASELINE, Comparison, analysed

    cid = comparison.candidates[0]
    ours_config, side = (cid, cid) if decision == "use" else (BASELINE, STARTING_POINT)
    instance_of: dict[str, str] = {}
    for instance in comparison.instances:
        key = key_of_ours(str(instance))
        if key is not None:
            instance_of.setdefault(key, str(instance))

    def by_case(runs: list[dict[str, Any]], config: str, key_of: Callable[[str], str | None]) -> dict:
        out: dict[str, dict[int, list[dict[str, Any]]]] = {}
        for run in runs:
            if not isinstance(run, dict) or run.get("configuration") != config:
                continue
            key = key_of(str(run.get("instance")))
            if key is not None:
                out.setdefault(key, {}).setdefault(int(run["seed"]), []).append(run)
        return out

    mine, other = by_case(list(comparison.runs), ours_config, key_of_ours), by_case(theirs, BASELINE, key_of_theirs)
    shared = [key for key in instance_of if key in other]
    if len(shared) < 2:
        return OTHER_CASES
    both = {key: set(mine.get(key, {})) & set(other[key]) for key in shared}
    cases = [key for key in shared if both[key]]
    seeds = sorted(set.intersection(*(both[key] for key in cases))) if cases else []
    if len(cases) < 2 or not seeds:
        return NO_SHARED_RUNS
    runs = [{**run, "configuration": name, "instance": instance_of[key]}
            for key in cases for seed in seeds
            for name, kept in ((BASELINE, other), (side, mine)) for run in kept[key][seed]]
    return analysed(Comparison(
        label=DEFAULTS_LABEL, objective=comparison.objective, direction=comparison.direction, stage=comparison.stage,
        seeds=seeds, instances=[instance_of[key] for key in cases], baseline_id=DEFAULTS_ID, candidates=[side],
        runs=runs, levels=list(comparison.levels or []), prior=comparison.prior))


def chain_words(name: str) -> str:
    """Why the line is not measured when a study that started from the defaults chose this study's
    starting point on the same held-back cases (decisions 15c and 17): measured against that study,
    it says use for no true difference in about 92 %; against a later study from the defaults on
    those cases, about 77 % when the cases vary more than the runs (10 % the other way round)."""
    return f"{name} chose this study's starting point on these same held-back cases, so they cannot tell"


def unseen_words(slug: str) -> str:
    """Why the line is not measured when a study this one's starting point came from cannot be
    seen (deleted, in the trash, not finished: `memory.warm_chain_unseen`): it may have come from
    the defaults study, and a line that cannot rule that out is not measured (decision 15c)."""
    return (f"the study this one's starting point came from ({slug}) can no longer be read, so these held-back "
            "cases may have chosen it")


def defaults_line(against: Any, decision: str, *, name: str, reuses: bool,
                  chose: str | None = None, unseen: str | None = None) -> dict[str, Any]:
    """`against_defaults.json` of a `defaults_comparison` result: why not when it is a reason;
    not measured either when the defaults study (`name`) is in this study's own warm-start chain
    (`reuses`): its final check chose what is compared on these same cases, so the comparison
    replays that choice (decision 15c; `reuses` is kept for engineers); nor when `chose` names the
    chain's root, a study from the defaults that held back any of the same cases
    (`memory.chain_defaults_study`): every later study from the defaults carries, on those cases,
    the case effects it chose on (decision 17); else the comparison, `measured: true`, with the
    `side` compared. `unseen`: the study on the chain that cannot be seen, when that alone makes
    `reuses` (`memory.warm_chain_unseen`): the reason names it instead."""
    if isinstance(against, str):
        return {"measured": False, "why": against}
    if reuses and chose is None and unseen is not None:
        return {"measured": False, "why": unseen_words(unseen), "reuses": True}
    if reuses or chose is not None:
        return {"measured": False, "why": chain_words(chose if chose is not None else name), "reuses": True}
    return {"measured": True, **against.to_json(), "side": "candidate" if decision == "use" else STARTING_POINT,
            "reuses": False}


def _against_defaults(root: Path, run_dir: Path, study: Study, comparison: Any, decision: str,
                      log: Callable[[str], None]) -> None:
    """A warm-started settings study in a library home (`root.parent.name == "studies"`): its
    final check set against the harness defaults, written to `confirm/final/against_defaults.json`
    -- `defaults_comparison` of the latest study that started from them (`memory.defaults_study`)
    (`defaults_line`) with `measured: true`, `side` ("candidate" or "starting point") and
    `numbers_from` `{study, name, run, cases, seeds}`; else `{"measured": false, "why": ...}` --
    also when that study ran at another time per case or on another harness version, or is in
    this one's warm-start chain (`memory.in_warm_chain`, `reuses: true`) (decision 15), or the
    chain's root started from the defaults and held back any of the same cases
    (`memory.chain_defaults_study`, decision 17).
    Information beside the answer: it never changes `final`; any failure, the write included, is
    logged and is "not measured" (or no file), never raised."""
    if study.warm is None or study.code is not None or root.parent.name != "studies":
        return
    from types import SimpleNamespace

    from evolvekit.harness import memory

    digests: dict[Path, str | None] = {}

    def key_in(folder: Path, held_back: list[str]) -> Callable[[str], str | None]:
        # The check names a held-back case as its stage's `instance_names()` does over `UP/<case>`:
        # the file's stem when the stems tell the cases apart, else `UP/<case>` as written.
        named = {f"{UP}/{case}": case for case in held_back}
        stems = [Path(case).stem for case in held_back]
        if len(set(stems)) == len(stems):
            named.update(zip(stems, held_back))

        def key(instance: str) -> str | None:
            name = named.get(instance)
            if name is None:
                return None
            path = folder / name
            if path not in digests:
                digests[path] = memory.case_digest(path)
            return digests[path]
        return key

    try:
        home = SimpleNamespace(root=root.parent.parent, studies_dir=root.parent)
        cases = [root / case for case in study.test]
        found = memory.defaults_study(home, study, cases)
        chose = memory.chain_defaults_study(home, study, cases) if found is not None else None
        if found is None:
            document: dict[str, Any] = {"measured": False, "why": NO_DEFAULTS}
        else:
            other, results = found
            if other.study.limits.time_per_case_s != study.limits.time_per_case_s:
                document = {"measured": False, "why": OTHER_TIME}
            elif other.pinned.version != study.harness_version:
                document = {"measured": False, "why": OTHER_VERSION}
            else:
                theirs = json.loads(results.read_text(encoding="utf-8"))
                if not isinstance(theirs, list):
                    raise ValueError(f"{results} holds no list of runs")
                against = defaults_comparison(comparison, decision, theirs, key_of_ours=key_in(root, list(study.test)),
                                              key_of_theirs=key_in(other.root, list(other.study.test)))
                document = defaults_line(against, decision, name=other.name,
                                         reuses=memory.in_warm_chain(home, study, other.slug),
                                         chose=chose.name if chose is not None else None,
                                         unseen=memory.warm_chain_unseen(home, study, other.slug))
                if document["measured"]:
                    document["numbers_from"] = {"study": other.slug, "name": other.name, "run": other.run,
                                                "cases": len(against.instances), "seeds": len(against.seeds)}
    except Exception as exc:  # noqa: BLE001 - a line beside the answer: the final check's answer stands
        log(f"final check: {DEFAULTS_LABEL}: the other studies could not be read: {type(exc).__name__}: {exc}")
        document = {"measured": False, "why": UNREADABLE}
    try:
        _atomic_write(run_dir / "confirm" / "final" / AGAINST_DEFAULTS, json.dumps(document, indent=1))
    except Exception as exc:  # noqa: BLE001 - the same: no line, and the answer stands
        log(f"final check: {DEFAULTS_LABEL}: not written: {type(exc).__name__}: {exc}")
        return
    if document["measured"]:
        numbers = document["numbers_from"]
        log(f"final check: {DEFAULTS_LABEL}: {numbers['study']}'s runs on {numbers['cases']} held-back cases, "
            f"{numbers['seeds']} runs each, read once, for information")
    else:
        log(f"final check: {DEFAULTS_LABEL}: not measured ({document['why']})")


def _first_seeds(plan: Plan) -> int:
    """The runs per case of the final check's first read (`_extend_check`)."""
    return max(1, min(int(plan.check_seeds), len(CHECK_SEEDS)))


def _saved(job: Job, plan: Plan, search: dict[str, Any], result: dict[str, Any], *, added: int) -> dict[str, Any]:
    """`final.saved` of a search that settled: the seconds of search it left
    unspent (`s`: the plan's search seconds, `job.json`'s, less the active
    seconds at convergence, `search.used_s`; never below 0), whether the
    final check spent them (`spent`: its one extension added runs, which the
    unspent time paid for -- `_time_left` counts from the run's start, capped at
    12 runs per case) and `why`: `extended`; `cases` (only more held-back
    cases could firm up the answer: `check.limited_by`); `answered` (the first
    read already gave the answer: not `keep`, or every run alike); `at_cap`
    (no run could be added: every case already had 12, the time left paid for
    none, or a stop was asked for). `result` is the last read: when nothing
    was added, the first."""
    stored = (job.state.get("plan") or {}).get("search_s")
    search_s = float(stored) if isinstance(stored, (int, float)) and not isinstance(stored, bool) else plan.search_s
    used = search.get("used_s")
    saved_s = max(0.0, search_s - (float(used) if isinstance(used, (int, float)) else search_s))
    if added > 0:
        why = "extended"
    elif (job.state.get("check") or {}).get("limited_by") == "cases":
        why = "cases"
    elif _decision(result) != "keep" or result.get("identical"):
        why = "answered"
    else:
        why = "at_cap"
    return {"s": round(saved_s), "spent": added > 0, "why": why}
