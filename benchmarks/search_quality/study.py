"""evolvekit's own search of a made-up problem: a real settings study, with the application answered in this process.

`run_study(world, hours, folder)` writes a harness for the problem and a study on it (cases to learn from, cases held
back, every setting tuned, one run per case, no AI help), plans it as the app would for `hours` (`plan.make_plan`),
compiles it (`compile.write_run`), searches it with the engine's `Driver` under the study's own round hook (so a
search that has settled ends early, as a study's does) and runs the engine's final check on the held-back cases
(`execute._final_check`). That is `execute.run_study` line for line, except that the plan's timing is given instead of
measured by a preview run.

What is replaced while it runs (`engine`), so a change of these is a change here -- the same list as
`tests/made_up_studies.py`'s `engine`, which this follows:

    evaluate.stages._execute_once        the application: `World.run` answers, no process is started
    evaluate.stages._resolve_parameters  a combination's values, read in this process (with `static_checks`)
    evaluate.stages.HostLoad             no load measurement
    evaluate.cache.EvalCache             nothing is cached: a run asked for again is run again
    evaluate.fanout.ThreadPoolExecutor   one run after another, so a study is the same every time
    events.EventLog.emit                 the log kept open (opening it per event is most of a search's time here)
    ledger.Ledger.write_trace            no traces

A study's clock is the one thing not real: every run says it took its time limit and takes a millisecond, so the
engine's own time stop never fires. The benchmark keeps the clock instead (`run_s` a run, one run at a time): the
search starts no round that its time (`plan.search_s`) would not let finish, and the final check may add runs only
while the study's hours last, as in a study on a real clock.

Two things differ from a study as the app compiles it, both on purpose: `search.seed` is the study's seed instead of
the app's (a new random one per run; the benchmark needs the same draw every time it is repeated), and `early_stop=False` leaves out the
round hook's "the search has settled" (the diagnostic arm: what the early stop costs or saves).
"""

from __future__ import annotations

import contextlib
import functools
import json
import os
import shlex
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

import yaml

from evolvekit.config import load_config
from evolvekit.evaluate import cache as eval_cache, fanout, stages as eval_stages
from evolvekit.evaluate.types import StageOutcome
from evolvekit.events import EventLog, _jsonable
from evolvekit.harness import execute
from evolvekit.harness.compile import CONFIG, write_run
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.plan import Plan, make_plan
from evolvekit.harness.sdk import SDK_PATH
from evolvekit.harness.study import Study, require_valid, save_study
from evolvekit.ledger import Ledger, read_jsonl
from evolvekit.leaderboard import rank, read_rows
from evolvekit.search.driver import Driver

from .problems import Problem, World

TIME_PER_CASE_S = 60.0
"""A case's time limit in the made-up studies; only the plan reads it."""
OVERHEAD_S = 0.4
KPI = "cost"

RUNNER = '''"""The benchmark's applications are answered inside the benchmark: this runner is never started."""
raise SystemExit("the search-quality benchmark's harness cannot be run: see benchmarks/search_quality/study.py")
'''


def kpis_of(problem: Any) -> tuple[str, ...]:
    """What a run of `problem` reports: the cost, and for a problem of two goals its second measure too."""
    return tuple(getattr(problem, "measures", (KPI,)))


def goal_of(problem: Any) -> dict[str, Any]:
    """One goal, or the trade-off between a problem's measures (all lower is better)."""
    kpis = kpis_of(problem)
    if len(kpis) == 1:
        return {"levels": [{"kpi": KPI, "direction": "lower"}]}
    return {"measures": [{"kpi": kpi, "direction": "lower"} for kpi in kpis]}


def harness_manifest(problem: Problem) -> dict[str, Any]:
    settings = {}
    for name, spec in problem.settings.items():
        settings[name] = {**spec, "label": name, "group": "Settings", "help": f"The setting {name}.", "recommended": True}
    return {
        "harness": 1, "id": f"bench-{problem.name}", "version": "1.0.0", "title": f"Benchmark: {problem.name}",
        "summary": f"A made-up application ({problem.says}). Nothing is ever solved.",
        "application": {"kind": "python", "label": "Any Python", "help": "It is never started."},
        "cases": {"label": "case", "formats": [".json"], "describe": "A JSON object with the case's name."},
        "time_limit": {"accepts": True, "default_s": TIME_PER_CASE_S, "min_s": 1},
        "seeds": True,
        "settings": settings,
        "tables": {"summary": {"source": "solution", "columns": {
            kpi: {"type": "float", "describe": f"The {kpi}"} for kpi in kpis_of(problem)}}},
        "kpis": {kpi: {"label": kpi.capitalize(), "direction": "lower", "positive": True, "sql": f"SELECT {kpi} FROM summary"}
                 for kpi in kpis_of(problem)},
        "defaults": {"time_per_case_s": TIME_PER_CASE_S, "retries": 1, "budget_hours": 1, "test_share": 0.3, "runs_per_case": 1},
    }


def write_study(world: World, hours: float, folder: Path) -> Study:
    """The study folder: the harness pinned in it, a file per case, `study.yaml`."""
    problem = world.problem
    harness = folder / "harness"
    harness.mkdir(parents=True)
    (harness / "harness.yaml").write_text(yaml.safe_dump(harness_manifest(problem), sort_keys=False), encoding="utf-8")
    shutil.copy(SDK_PATH, harness / "evk_harness.py")
    (harness / "runner.py").write_text(RUNNER, encoding="utf-8")
    (folder / "cases").mkdir()
    for case in world.cases:
        (folder / "cases" / f"{case}.json").write_text(json.dumps({"name": case}), encoding="utf-8")
    study = Study.parse({
        "study": 1, "name": f"{problem.name} {world.seed}", "harness": {"id": f"bench-{problem.name}", "version": "1.0.0"},
        "application": {"path": sys.executable, "version": "1.0"},
        "cases": {"training": [f"cases/{c}.json" for c in world.training], "test": [f"cases/{c}.json" for c in world.test]},
        "vary": {"settings": dict.fromkeys(problem.settings, "tune")},
        "kpis": {kpi: {"from": "harness"} for kpi in kpis_of(problem)}, "goal": goal_of(problem),
        "limits": {"time_per_case_s": TIME_PER_CASE_S, "retries": 1, "runs_per_case": 1},
        "budget": {"hours": hours, "ai": {"enabled": False}},
        "plan": {"auto": True, "workers": 1, "pin_cpus": []}, "step": 7,
    })
    save_study(study, folder)
    return study


def plan_of(problem: Problem, hours: float) -> Plan:
    """The automatic plan of a study on `problem` given `hours`, one run at a time."""
    return make_plan(training=problem.training, test=problem.held_back, runs_per_case=1, time_limit_s=TIME_PER_CASE_S,
                     hours=hours, overhead_s=OVERHEAD_S, measured_s=TIME_PER_CASE_S + OVERHEAD_S,
                     overrides={"workers": 1, "pin_cpus": []})


@contextlib.contextmanager
def engine(world: World) -> Iterator[None]:
    """The engine with `world` for its application (see the module's list of what is replaced)."""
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
            logs[self.path].write(json.dumps(event, ensure_ascii=False) + "\n")
            logs[self.path].flush()
            return event

    def execute_once(candidate_path: Path, stage: Any, *, seed: int, unit: Any = None, out_path: Path, **_: Any) -> StageOutcome:
        cid = candidate_path.name.split(".")[0]
        what = "check" if "confirm" in out_path.parts else "search"
        said = world.run(resolved[cid], unit.name, seed, what=what)
        kpis = {k: round(v, 6) for k, v in (said if isinstance(said, dict) else {KPI: said}).items()}
        return StageOutcome(stage_id=stage.id, ok=True, duration_s=TIME_PER_CASE_S + OVERHEAD_S, kpis=kpis,
                            text_feedback=" ".join(f"{k} {v:.6g}" for k, v in kpis.items()))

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
    load.return_value.start.return_value.stop.return_value = 0.0
    load.return_value.stop.return_value = 0.0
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
          mock.patch.object(fanout, "ThreadPoolExecutor", lambda max_workers, **more: ThreadPoolExecutor(1, **more))):
        try:
            yield
        finally:
            for log in logs.values():
                log.close()


def _round_hook(world: World, plan: Plan, settled: Any) -> Any:
    """The study's round hook on the benchmark's clock: no round is started that the search's time would not let
    finish (a round is `children` combinations on every case to learn from); else `settled`'s answer, when given."""
    round_runs = plan.children * world.problem.training

    def on_round(generation: int) -> str | None:
        used_s = world.runs.get("search", 0) * plan.run_s
        if generation >= 1 and used_s + round_runs * plan.run_s > plan.search_s:
            return f"time limit reached: {used_s / 3600:.2f} h of the search's {plan.search_s / 3600:.2f} h (the benchmark's clock)"
        return settled(generation) if settled is not None else None

    return on_round


def run_study(world: World, hours: float, folder: Path, *, check: bool = True, early_stop: bool = True,
              search: dict[str, Any] | None = None) -> dict[str, Any]:
    """One whole study on `world` in the new folder `folder`. Returns what it said and what is true of it:

        settings      the combination it ended on (today's when nothing beat them)
        moved         whether that is another combination than today's
        claimed       the gain the search says it has, in percent, from the cases it learned from (0 when not moved)
        runs          the application runs the search used: the starting point's, the noise check's, every combination's
        combinations  the combinations the search tried, the starting point among them
        rounds, stop  the rounds the search ran, and why it ended
        best_operator, best_round   what proposed that combination (`human-seed`: today's values), and in which round
        decision      the final check's answer (`use`, `keep`, `worse`), or None when there was nothing to check
        checked       the gain the final check measured on the held-back cases, in percent (None without a check)
        check_runs    the runs the final check used
    """
    problem = world.problem
    study = write_study(world, hours, folder)
    harness = load_harness(folder / "harness")
    require_valid(study, harness, root=folder)
    plan = plan_of(problem, hours)
    run_dir = write_run(study, harness, plan, folder, "bench", log=lambda _line: None)
    compiled = yaml.safe_load((run_dir / CONFIG).read_text(encoding="utf-8"))
    compiled["search"]["seed"] = world.seed
    compiled["search"].update(search or {})  # an experiment's own search keys, over the compiled ones
    (run_dir / CONFIG).write_text(yaml.safe_dump(compiled, sort_keys=False, allow_unicode=True), encoding="utf-8")
    job = execute.Job(run_dir, run_id="bench", study=study.name, plan=plan.to_json())
    said: list[str] = []
    with engine(world):
        config = load_config(run_dir / CONFIG)
        settled = execute._round_hook(run_dir, job, plan, log=said.append) if early_stop else None
        summary = Driver(config, run_dir=run_dir, log=said.append, on_round=_round_hook(world, plan, settled)).run()
        job.update(search=execute._searched(job, summary, summary.generations))
        if summary.aborted:
            raise RuntimeError(f"the search of {study.name} failed: {summary.stop_reason}")
        searched = world.runs.get("search", 0)
        rows = read_rows(run_dir)
        best = rank(rows, 1)[0]
        seed = next(row for row in rows if row.get("operator") == "human-seed")
        if check:
            # The check's first look is paid for by the plan; it may add runs with the hours the search left unused.
            spent_s = searched * plan.run_s + plan.final_check_s
            job.state.update(started_at=(datetime.now(timezone.utc) - timedelta(seconds=spent_s)).isoformat())
            execute._final_check(study, plan, config, run_dir, job, said.append)
    moved = best.get("operator") != "human-seed"
    out: dict[str, Any] = {
        "settings": dict(best["params"]), "moved": moved,
        "claimed": _claimed(best, seed) if moved else 0.0,
        "runs": searched, "combinations": sum(1 for row in rows if row.get("params")),
        "rounds": summary.generations, "stop": summary.stop_reason,
        "best_operator": best.get("operator"), "best_round": best.get("generation"),
        "decision": None, "checked": None, "check_runs": world.runs.get("check", 0),
    }
    final = job.state.get("final") or {}
    if final.get("decision"):
        comparison = json.loads((run_dir / final["comparison"]).read_text(encoding="utf-8"))
        (result,) = comparison["per_candidate"].values()
        out.update(decision=final["decision"], checked=_checked(result), check_seeds=final.get("seeds"))
    return out


def _claimed(best: dict[str, Any], seed: dict[str, Any]) -> float:
    """What the search says the best gains over the starting point, in percent: from the scores it ranks by."""
    ours, theirs = float(best["score"]), float(seed["score"])
    return 100.0 * (ours - theirs) / abs(theirs) if theirs else 0.0


def _checked(result: dict[str, Any]) -> float | None:
    summary = result.get("summary") or {}
    value = summary.get("mean_pct", summary.get("mean"))
    return None if value is None else float(value)


def events_of(run_dir: Path) -> list[dict[str, Any]]:
    return list(read_jsonl(run_dir / "events.jsonl"))
