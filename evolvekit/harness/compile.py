"""A study, compiled: an ordinary `evolvekit.yaml`, and the runner's `study-run.json`.

Both land in the run's directory, `<study>/runs/<run-id>/`, and every path in
them is relative to it -- the cases are `../../cases/...`, the runner
`../../harness/runner.py` -- except the application's own, which is the one
thing about a study that belongs to a machine. The config is readable by an
expert and runnable with `python -m evolvekit run`; nothing in it is special
to studies.

    study                                   evolvekit config
    tuned settings, data changes            problem.parameters (help = the harness's `explain`)
    expression constraints                  problem.parameter_constraints
    fixed settings, levers, KPIs, sums,     study-run.json, handed to the runner
      guardrails, SQL constraints
    training cases                          the command stages' instances
    test cases                              the final check only, never the search
    limits.time_per_case_s                  the runner's --time-limit; the stage timeout is
                                            1.5 x the limit + 30 s when the application
                                            stops itself, else the limit itself
    limits.retries / runs_per_case          retries / seeds
    one goal level                          score.objective and direction
    several levels                          score.levels (normalize: none, no racing)
    the measures of a trade-off             score.measures (normalize: none, no racing)
    guardrails                              evaluate.gates: guardrail_violation <= 0
    the harness's other KPIs                study-run.json's kept_kpis and evaluate.kept_kpis:
                                            recorded on every run, read by nothing that decides
    budget.hours                            budget.max_hours (what the plan leaves the search)
    budget.ai                               models, `rewrite` among the operators, budget.max_usd
    the plan                                stages, workers, pin_cpus, children, generations,
                                            and for tuned values the rounds spread over the box
    vary.code (and the harness's code:)     problem.tree (no parameters), the brief in the
                                            description, a builtin-build stage with a build;
                                            write_run pins the base to a commit
"""

from __future__ import annotations

import json
import math
import os
import secrets
import shutil
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable

import yaml

from evolvekit.config import reserved_kpi
from evolvekit.harness import HarnessError
from evolvekit.harness.manifest import Harness
from evolvekit.harness.plan import Plan
from evolvekit.harness.study import Study, parse_within, resolve_kpi
from evolvekit.space import Parameter, SpaceError

__all__ = [
    "compile_study", "new_seed", "write_run", "runner_input", "runner_kpi", "base_settings", "runner_settings", "study_operators",
    "ai_cap_usd",
    "OPERATORS", "OPERATORS_TRADED", "SPREAD_COMBINATIONS_TRADED", "OPERATORS_WITH_AI", "OPERATORS_CODE", "OPERATORS_CODE_AGENT", "OPERATORS_NO_SEARCH",
    "SPREAD_COMBINATIONS", "spread_rounds", "ACT_PROVIDERS", "STUDY_RUN", "CONFIG", "UP", "GROUP_UP", "GROUPS",
]

STUDY_RUN = "study-run.json"
CONFIG = "evolvekit.yaml"

OPERATORS = {"param_local": 0.5, "param_tpe": 0.25, "param_lhs": 0.15, "param_cross": 0.1}
"""Without a model: the mix that worked on the PyVRP benchmark."""

OPERATORS_TRADED = {"param_local": 0.25, "param_tpe": 0.5, "param_lhs": 0.15, "param_cross": 0.1}
"""Without a model, for a study that trades measures: the shares of the local
step and of the model of what was tried, swapped. Each round scores under
another balance, and a local step from that balance's best learns less than
the model does from every combination tried. Measured on
benchmarks/search_quality (tradeoff.py) together with `SPREAD_COMBINATIONS_TRADED`."""

SPREAD_COMBINATIONS = 12
"""A study that tunes values starts with about this many combinations spread
over the whole box before any step from the starting point (`spread_rounds`).
Measured on benchmarks/search_quality: about 12 is what closed the gap to
Optuna on a small budget; 6 did not, and more than a third of the rounds cost
a solver that is already tuned."""


SPREAD_COMBINATIONS_TRADED = 24
"""The spread of a study that trades measures: a curve has two ends to find,
so twice the combinations (still at most a third of the rounds)."""


def spread_rounds(plan: Plan, *, traded: bool = False) -> int:
    """`search.spread_rounds` of a study that tunes values: the rounds that
    hold `SPREAD_COMBINATIONS` combinations (`SPREAD_COMBINATIONS_TRADED` when
    the study trades measures), at most a third of the plan's rounds. None in
    a plan of fewer than three rounds: a spread would be half of such a search
    or all of it, which the benchmark did not measure."""
    wanted = math.ceil((SPREAD_COMBINATIONS_TRADED if traded else SPREAD_COMBINATIONS) / max(1, plan.children))
    return min(wanted, plan.rounds // 3)


OPERATORS_WITH_AI = {"param_local": 0.35, "rewrite": 0.3, "param_tpe": 0.2, "param_lhs": 0.15}

OPERATORS_CODE = {"diff": 1.0}
"""A code study's search: a diff against the base (decision 37: no rewrite,
crossover or big step on a tree)."""

ACT_PROVIDERS = ("claude-cli",)
"""The providers whose coding agent a code study is given (`agent_patch`).
copilot-cli has an `act` too (`providers.base.supports_act`), but it is not
verified against a real Copilot CLI yet: its study searches with `diff` alone,
and `config._tree_rules` refuses `agent_patch` with it."""

OPERATORS_CODE_AGENT = {"agent_patch": 0.5, "diff": 0.5}
"""A code study whose strong model's provider can act (decision 37): the
coding agent beside the diff prompt. The plan's `rewrite` share is not
compiled: `rewrite` does not work on a tree."""

OPERATORS_NO_SEARCH = {"param_lhs": 1.0}
"""A bake-off, or a code study without a model: nothing is generated, and the
config still loads without models (decision D13). The operator is never invoked."""

UP = "../.."
GROUP_UP = "../../../.."
"""From a group's folder of a per-group run (`runs/<id>/groups/<slug>/`) to its study's."""
PRIOR_KEYS = ("value", "weight", "studies_since", "similarity", "left_out")
"""What `study-run.json`'s `priors` keeps of each prior a warm-started run applied (`memory.priors_for`)."""
GROUPS = "groups"
"""`runs/<id>/groups/`: the group folders of a per-group run."""


def ai_cap_usd(study: Study) -> float:
    """The dollars a study's AI may spend in one run (`budget.max_usd` of the
    compiled run): `budget.ai.max_usd`, or 1.0 when the study gives none."""
    cap = float(study.budget.ai_max_usd or 0.0)
    return cap if cap > 0 else 1.0


def study_operators(study: Study, models: dict[str, Any] | None = None, *, bakeoff: bool = False) -> dict[str, float]:
    """The search's operator shares for `study`: what `compile_study` writes as
    `search.operators`, and what the plan counts the AI's time by. With AI, a
    code study whose strong model's provider can act gets the coding agent
    beside the diff prompt; one without `models` is planned as the diff prompt
    alone. A bake-off searches nothing."""
    code = getattr(study, "code", None)
    ai = study.budget.ai_enabled and not (code is not None and bakeoff)
    if code is not None:
        acts = ai and (models or {}).get("strong", {}).get("provider") in ACT_PROVIDERS
        return dict((OPERATORS_CODE_AGENT if acts else OPERATORS_CODE) if ai else OPERATORS_NO_SEARCH)
    return dict(OPERATORS_WITH_AI if ai else OPERATORS_TRADED if study.trades else OPERATORS)
"""From a run's directory to its study's."""


def _quoted(path: str) -> str:
    """A path as one token of a stage command: forward slashes (a backslash is
    an escape to the command parser), quoted when it has a space."""
    posix = path.replace("\\", "/")
    return f'"{posix}"' if " " in posix else posix


def base_settings(study: Study, harness: Harness, root: Path | None) -> dict[str, Any]:
    """Every setting's value when it is not tuned: fixed, else the input
    settings file's, else the harness's default."""
    given = _given_settings(study, harness, root)
    return {name: given[name] if name in given else setting.parameter.coerce(setting.parameter.default)
            for name, setting in harness.settings.items()}


def runner_settings(study: Study, harness: Harness, root: Path | None) -> dict[str, Any]:
    """The settings `study-run.json` hands the runner (`settings.base`). A
    settings study hands every one (`base_settings`). A code study hands only
    the settings the study gives -- fixed in `vary.settings`, or in an input
    settings file -- and leaves the rest to the program: each combination,
    and the starting point, runs with its own code's defaults. A harness
    default passed as a flag would override a default the changed code sets,
    so the change would never run."""
    if study.code is None:
        return base_settings(study, harness, root)
    given = _given_settings(study, harness, root)
    return {name: given[name] for name in harness.settings if name in given}


def _given_settings(study: Study, harness: Harness, root: Path | None) -> dict[str, Any]:
    """The setting values the study itself gives: fixed in `vary.settings`,
    else in an input settings file. No harness default is among them."""
    from_file: dict[str, Any] = {}
    for name, spec in harness.inputs.items():
        if spec.provides != "settings" or name not in study.inputs or root is None:
            continue
        path = root / study.inputs[name]
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HarnessError(f"inputs.{name}: {study.inputs[name]} is not a readable JSON object: {exc}") from None
        if not isinstance(loaded, dict):
            raise HarnessError(f"inputs.{name}: {study.inputs[name]} must hold a JSON object of setting values")
        for key, value in loaded.items():
            key = str(key).lstrip("-").replace("-", "_")
            if key in harness.settings:
                problem = harness.settings[key].parameter.problem_with(value)
                if problem:
                    raise HarnessError(f"inputs.{name}: {key}: {problem}")
                from_file[key] = harness.settings[key].parameter.coerce(value)
    given = {}
    for name, setting in harness.settings.items():
        choice = study.settings.get(name)
        if choice is not None and choice.mode == "fixed":
            given[name] = setting.parameter.coerce(choice.value)
        elif name in from_file:
            given[name] = from_file[name]
    return given


def _parameters(study: Study, harness: Harness, base: dict[str, Any]) -> dict[str, Any]:
    parameters: dict[str, Any] = {}
    for name in study.tuned_settings():
        setting = harness.settings[name]
        parameter, choice = setting.parameter, study.settings[name]
        start = choice.start if choice.start is not None else base[name]
        spec: dict[str, Any] = {"type": parameter.type, "default": start}
        if parameter.numeric:
            low = parameter.low if choice.low is None else choice.low
            high = parameter.high if choice.high is None else choice.high
            if parameter.type == "int":
                low, high = int(math.ceil(low)), int(math.floor(high))  # type: ignore[arg-type]
            if not low <= start <= high:  # type: ignore[operator]
                raise HarnessError(
                    f"vary.settings.{name}: the starting value {start!r} lies outside the range "
                    f"[{low:g}, {high:g}]; widen the range or change the start"
                )
            spec.update({"low": low, "high": high})
            if parameter.log:
                spec["log"] = True
        elif parameter.type == "choice":
            spec["choices"] = list(parameter.choices)
        spec["help"] = setting.explain or setting.help or setting.label
        parameters[name] = spec
    for name, change in study.data.items():
        lever = harness.levers[change.lever]
        what = lever.columns.get(change.column, change.column) if change.column else lever.label
        rows = f" of the rows where {change.where}" if change.where else ""
        verb = {"scale": "a factor on", "set": "the value of", "add": "an amount added to"}[change.mode]
        parameters[name] = {
            "type": "float", "low": change.low, "high": change.high, "default": change.start,
            "help": (change.says or f"{verb} {what} in {lever.table}{rows}") + (f". {lever.explain}" if lever.explain else ""),
        }
    return parameters


def _description(study: Study, harness: Harness) -> str:
    lines = [harness.summary or harness.title, f"Study: {study.name}."]
    goal = []
    if study.pick == "levels" and not study.measures:  # goals in order, searched as a trade-off of their levels
        traded = [f"{'highest' if m.direction == 'higher' else 'lowest'} {resolve_kpi(study, harness, m.kpi)['says']}"
                  for m in study.traded]
        lines.append(f"Goal: first {', then '.join(traded)}; the search explores the trade-off between them.")
    for index, level in enumerate(study.goal if study.pick != "levels" else ()):
        says = resolve_kpi(study, harness, level.kpi)["says"]
        word = "highest" if level.direction == "higher" else "lowest"
        within = parse_within(level.equal_within)
        if within is None:
            goal.append(f"{word} {says}")
        else:
            value, relative = within
            goal.append(f"{word} {says} (counting as equal within {value * 100:g} %)" if relative
                        else f"{word} {says} (counting as equal within {value:g})")
    if study.measures:
        traded = [f"{'highest' if m.direction == 'higher' else 'lowest'} {resolve_kpi(study, harness, m.kpi)['says']}"
                  for m in study.measures]
        lines.append(f"Goal: a trade-off between {', '.join(traded[:-1])} and {traded[-1]}. The balance between them "
                     "changes every round; a gain on one that costs nothing on the others always counts.")
    if goal:
        lines.append("Goal, in order of importance: " + "; then ".join(goal) + ".")
    if study.constraints:
        lines.append("Constraints: " + "; ".join(c.says for c in study.constraints) + ".")
    if study.guardrails:
        lines.append("Must hold on every case: " + "; ".join(
            f"{r.kpi} at most {r.max:g}" if r.max is not None else f"{r.kpi} at least {r.min:g}" for r in study.guardrails
        ) + ".")
    return "\n".join(lines)


def _screen_cases(cases: list[str], count: int, root: Path | None) -> list[str]:
    """`count` training cases spread over their sizes: the smallest, the
    largest and evenly between, so a screen sees the range the search will."""
    if root is not None:
        sized = sorted(cases, key=lambda c: ((root / c).stat().st_size if (root / c).is_file() else 0, c))
    else:
        sized = sorted(cases)
    if count >= len(sized):
        return sized
    if count == 1:
        return [sized[0]]
    picks = sorted({round(i * (len(sized) - 1) / (count - 1)) for i in range(count)})
    return [sized[i] for i in picks]


def compile_study(
    study: Study,
    harness: Harness,
    plan: Plan,
    *,
    root: Path | None = None,
    models: dict[str, Any] | None = None,
    bakeoff: bool = False,
    priors: dict[str, dict] | None = None,
    up: str = UP,
    seed: int = 1,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """`(evolvekit.yaml as a dict, study-run.json as a dict)` for a run of
    `study` in `<root>/runs/<id>/`. `models` is the engine's `models` section
    when the study lets a model take part (`budget.ai`). A code study
    (`vary.code`) compiles to `problem.tree`, its base as the study says it
    (`write_run` pins it); `bakeoff` compiles one that generates nothing.
    `priors` (`memory.priors_for`, a warm-started study's) become
    `problem.parameters[name].prior` for the tuned settings they fit. `up` is
    the way from the run's directory to the study's: `UP`, or four levels for a
    group's folder of a per-group run (`write_run(group=)`)."""
    if plan.blocked:
        raise HarnessError(f"plan: {plan.blocked}")
    code = study.code
    if code is not None and harness.code is None:
        raise HarnessError("vary.code: the harness has no code section, so this study cannot change code")
    base = base_settings(study, harness, root)
    parameters = _parameters(study, harness, base)
    for name, prior in (priors or {}).items():
        if name not in study.tuned_settings() or name not in parameters:
            continue
        spec = {**parameters[name], "prior": {"value": prior.get("value"), "weight": prior.get("weight")}}
        try:
            Parameter.parse(name, spec, f"problem.parameters.{name}")
        except SpaceError:
            continue  # a prior that does not fit the compiled range steers nothing: left out, never a broken run
        parameters[name] = spec
    if code is not None and parameters:
        raise HarnessError("vary: a study changes code or tunes settings, not both yet; fix the settings, "
                           "or vary code alone")
    single = len(study.goal) == 1 and not study.trades
    time_limit = float(study.limits.time_per_case_s)

    def command(limit: float) -> str:
        runner = f"{up}/harness/runner.py"
        values = "" if code is not None else " --values {params_json}"  # a tree has no tuned values
        tail = (
            f"solve --case {{instance}} --seed {{seed}}{values} --study {STUDY_RUN}"
            + (f" --time-limit {limit:g}" if harness.time_limit.accepts else "")
        )
        if harness.application.kind == "python":
            return f"{_quoted(study.application_path)} {runner} {tail}"
        app = "{app}" if code is not None else _quoted(study.application_path)  # the program inside each tree
        return f"{{python}} {runner} --app {app} {tail}"

    def timeout(limit: float) -> float:
        return round(limit * 1.5 + 30, 1) if harness.time_limit.accepts else limit

    cases = [f"{up}/{case}" for case in study.training]
    normalize = "none"
    if single and study.kpis[study.goal[0].kpi].kind == "harness" and harness.kpis[study.goal[0].kpi].positive:
        normalize = "baseline"  # a positive KPI: every case counts equally, as a percentage of the start
    shared = {
        "kind": "command",
        "kpis_from": "stdout",
        "seeds": study.limits.runs_per_case,
        "workers": plan.workers,
        "retries": study.limits.retries,
        "normalize": normalize,
    }
    if plan.pin_cpus:
        shared["pin_cpus"] = list(plan.pin_cpus)
    stages: list[dict[str, Any]] = [{"id": "static", "kind": "builtin-static"}]
    built = code is not None and harness.code is not None and bool(harness.code.build)
    if built:
        stages.append({"id": "build", "kind": "builtin-build"})  # second, after the static stage (D8)
    if plan.screening and not built:  # with a build, one candidate at a time: no screen (D9)
        screened = _screen_cases(study.training, plan.screen_cases, root)
        stages.append({
            "id": "screen", **shared,
            "command": command(plan.screen_time_limit_s),
            "instances": [f"{up}/{case}" for case in screened],
            "timeout": timeout(plan.screen_time_limit_s),
            "promote": {"top_k_per_generation": 2, "adapt": True},  # the run adapts k (search/screening.py)
        })
    stages.append({"id": "full", **shared, "command": command(time_limit), "instances": cases,
                   "timeout": timeout(time_limit)})

    score: dict[str, Any]
    if single:
        level = study.goal[0]
        score = {"objective": level.kpi, "direction": "maximize" if level.direction == "higher" else "minimize"}
    elif study.trades:
        score = {"measures": []}
        for measure in study.traded:  # of goals in order the first three levels; the fourth is recorded, never traded
            said = resolve_kpi(study, harness, measure.kpi)
            entry: dict[str, Any] = {
                "kpi": measure.kpi, "direction": "maximize" if measure.direction == "higher" else "minimize",
                "positive": bool(said["positive"]), "says": said["says"],
                # its own unit, for the words of a gain in it (`progress.tradeoff`), as `tradeoff.json` says it
                **({"unit": said["unit"]} if said.get("unit") else {}),
            }
            within = parse_within(measure.at_worst)
            if within is not None:
                entry["at_worst"] = {"value": within[0], "relative": within[1]}
            score["measures"].append(entry)
    else:
        score = {"levels": []}
        for level in study.goal:
            entry = {"kpi": level.kpi, "direction": "maximize" if level.direction == "higher" else "minimize"}
            within = parse_within(level.equal_within)
            if within is not None:
                entry["tolerance"], entry["relative"] = within[0], within[1]
            score["levels"].append(entry)
    evaluate: dict[str, Any] = {"stages": stages, "score": score}
    if study.guardrails:
        evaluate["gates"] = [{"kpi": "guardrail_violation", "max": 0}]

    ai = study.budget.ai_enabled and not (code is not None and bakeoff)
    if ai and not models:
        raise HarnessError("budget.ai: AI search help is on, and no model is set up (Settings)")
    problem: dict[str, Any]
    if code is not None:
        problem = {"description": _description(study, harness) + "\nWhat to improve: " + code.brief,
                   "tree": _tree(study, harness)}
    else:
        problem = {"description": _description(study, harness), "parameters": parameters}
    operators = study_operators(study, models, bakeoff=bakeoff)
    expressions = [{"expr": c.expr, "says": c.says} for c in study.constraints if c.expr]
    if expressions:
        problem["parameter_constraints"] = expressions
    novelty: dict[str, Any] = {"behavioural": "off" if harness.time_limit.accepts else "auto"}
    if code is not None:
        novelty["near"] = {"method": "off"}  # it compares code structure, and a candidate is a diff
    config: dict[str, Any] = {
        "problem": problem,
        "evaluate": evaluate,
        "search": {
            "operators": dict(operators),
            "children_per_generation": plan.children,
            "generations": plan.generations,
            "seed": seed,
            "big_step_every": 0,
            "scratchpad_every": 0,
            "novelty": novelty,
        },
        "budget": {
            "max_hours": round(plan.max_hours, 4),
            "max_usd": ai_cap_usd(study) if ai else 1.0,
            # Every child that reaches the final stage counts: the default (20
            # a day) would stop a two-hour study in its second round.
            "max_full_evals_per_day": plan.generations * plan.children + 10,
        },
        "stop": {"patience": plan.generations},
    }
    if parameters:
        config["search"]["archive"] = {"descriptors": archive_axes(list(parameters), harness)}
        # Left out when there is none, so such a study compiles as it always did. A study with
        # goals in order has none yet: the benchmark measured the spread on one goal and on a
        # trade-off only.
        spread = spread_rounds(plan, traded=bool(study.trades))
        if spread and (study.trades or len(study.goal) == 1):
            config["search"]["spread_rounds"] = spread
    if ai:
        config["models"] = models
    study_run = runner_input(study, harness, runner_settings(study, harness, root), up=up)
    if study_run.get("kept_kpis"):
        evaluate["kept_kpis"] = list(study_run["kept_kpis"])
    return config, study_run


def archive_axes(names: list[str], harness: Harness) -> list[dict[str, Any]]:
    """`search.archive.descriptors` of a study that tunes: two of the tuned
    values, 4 fixed bins each over their range -- the harness's recommended
    settings first, in its order (the one that matters most first), then the
    rest as the study declares them."""
    ranked = {name: index for index, name in enumerate(harness.recommended)}
    order = sorted(names, key=lambda n: (ranked.get(n, len(ranked)), names.index(n)))
    return [{"param": name, "bins": 4} for name in order[:2]]


def _tree(study: Study, harness: Harness) -> dict[str, Any]:
    """`problem.tree` of a code study: the study's source and base, the files it
    may change (its own subset, else the harness's), and the harness's build
    and program. A python harness builds into the study's application Python,
    which `{python}` stands for (`problem.tree.python`)."""
    code, spec = study.code, harness.code
    assert code is not None and spec is not None
    tree: dict[str, Any] = {"repo": code.repo, "base": code.from_ref, "open": list(code.open or spec.open)}
    if spec.build:
        tree.update({"build": spec.build, "build_timeout_s": spec.build_timeout_s})
        if harness.application.kind == "python" and study.application_path:
            tree["python"] = study.application_path
    if spec.app:
        tree["app"] = spec.app
    return tree


def runner_input(
    study: Study,
    harness: Harness,
    base: dict[str, Any],
    *,
    kpis: dict[str, dict[str, Any]] | None = None,
    guardrails: bool = True,
    up: str = UP,
) -> dict[str, Any]:
    """`study-run.json`: what the runner needs besides the tuned values.
    `kpis` replaces the study's own (the preview measures every KPI the
    harness offers, so the app can show each one's value before it is chosen).
    Without it, `kept_kpis` holds every other KPI of the harness, in its order
    (not a reserved name): the runner reports them beside the study's own, and
    one it cannot compute fails nothing. `up` is the way from the folder the
    runner runs in to the study's."""
    kept = {
        name: runner_kpi({"sql": k.sql, "measure": k.measure, "direction": k.direction})
        for name, k in harness.kpis.items() if name not in study.kpis and not reserved_kpi(name)
    } if kpis is None else {}
    return {
        "study_run": 1,
        "harness": {"id": harness.id, "version": harness.version},
        "name": study.name,
        "time_limit_s": float(study.limits.time_per_case_s),
        "settings": {"base": base, "tuned": study.tuned_settings()},
        "levers": {
            name: {
                "lever": change.lever, "table": harness.levers[change.lever].table,
                "column": change.column or None, "where": change.where, "mode": change.mode,
                "code": harness.levers[change.lever].code,
                "integer": bool(change.column) and harness.tables[harness.levers[change.lever].table].columns[change.column].type == "int",
            }
            for name, change in study.data.items()
        },
        "constraints": [c.to_yaml() for c in study.constraints],
        "kpis": kpis if kpis is not None else {
            name: runner_kpi(resolve_kpi(study, harness, name)) for name in study.kpis
        },
        **({"kept_kpis": kept} if kept else {}),
        "guardrails": [
            {"kpi": r.kpi, **({"max": r.max} if r.max is not None else {}), **({"min": r.min} if r.min is not None else {})}
            for r in study.guardrails
        ] if guardrails else [],
        "inputs": {name: f"{up}/{path}" for name, path in study.inputs.items()},
        "tables": harness.declared(),
    }


def runner_kpi(resolved: dict[str, Any]) -> dict[str, Any]:
    """A resolved KPI (`study.resolve_kpi`) as the runner reads it."""
    kpi: dict[str, Any] = {"direction": resolved["direction"]}
    for key in ("sql", "params", "measure", "weighted"):
        if resolved.get(key):
            kpi[key] = resolved[key]
    return kpi


FOLDED = "pick: levels\n"
"""The line a folded study's pinned copy gains (`study.fold`): its run is a trade-off of its levels."""


def _pin(study: Study, source: Path, run_dir: Path) -> None:
    """The run's copy of `study.yaml` (`source`) as it was when it started. Of a study folded into a trade-off
    of its levels (`pick: levels`) that its file does not say, the copy is the file and the line `FOLDED`,
    when that reads as `study` and the file names no `pick` of its own (the line would make it twice); else
    `study` written whole. A copy of goals in order without `pick` is a run from before the folding, and reads
    as one."""
    if study.pick != "levels":
        shutil.copyfile(source, run_dir / "study.yaml")
        return
    from evolvekit.harness.study import save_study

    text = source.read_bytes().decode("utf-8")
    try:
        said = yaml.safe_load(text)
    except yaml.YAMLError:
        said = None
    names_pick = isinstance(said, dict) and "pick" in said  # also `pick:` with nothing after it
    for pinned in (text,) if names_pick else (text, text + ("" if text.endswith("\n") or not text else "\n") + FOLDED):
        try:
            same = Study.parse(yaml.safe_load(pinned)) == study
        except (HarnessError, yaml.YAMLError, ValueError, TypeError):
            same = False
        if same:
            (run_dir / "study.yaml").write_bytes(pinned.encode("utf-8"))
            return
    save_study(study, run_dir)


def new_seed() -> int:
    """A search seed for a new run: random, from the operating system, in 1 ... 2**31 - 1.
    The environment variable `EVOLVEKIT_SEED` (a whole number of 1 or more) pins it instead,
    for the test suite and for repeating a run's draw from outside."""
    pinned = os.environ.get("EVOLVEKIT_SEED", "").strip()
    if pinned:
        if not pinned.isdigit() or int(pinned) < 1:
            raise HarnessError(f"EVOLVEKIT_SEED: expected a whole number of 1 or more, got {pinned!r}")
        return int(pinned)
    return secrets.randbelow(2**31 - 1) + 1


def write_run(
    study: Study,
    harness: Harness,
    plan: Plan,
    root: Path,
    run_id: str,
    *,
    models: dict[str, Any] | None = None,
    bakeoff: bool = False,
    log: Callable[[str], None] | None = None,
    group: str | None = None,
    seed: int | None = None,
) -> Path:
    """Compile `study` into `<root>/runs/<run_id>/` and return that directory.
    The run keeps a copy of `study.yaml` as it was when it started, so what
    the run says about itself (its cases, goal, choices) stays true when the
    study is edited afterwards. A code study's base is pinned here, once, to a
    commit (a ref as it is now; `working` as a snapshot of the working tree),
    so the run means the same tree whenever its config is loaded again. A
    warm-started study in a library home gets its priors (`memory.priors_for`)
    here too, so the weights count the studies finished before this run, and
    `study-run.json`'s `priors` records each one applied (`PRIOR_KEYS`); when
    the other studies cannot be read, it says `"priors": "not applied: <why>"`
    and `log` (stderr when None) says it in a line.

    With `group` (a per-group run, design §6.4), the folder is
    `<root>/runs/<run_id>/groups/<slug_of(group)>/`, every path is compiled
    four levels up (`GROUP_UP`), and its `study.yaml` is `study` itself, that
    group's cases, not a copy of the study folder's.

    `seed` is the search's. None draws a new one (`new_seed`), so two runs of
    one study draw different combinations; it is written into `evolvekit.yaml`
    (`search.seed`) and into `study-run.json` (`seed`), so a run can be repeated
    exactly and a resumed or continued run keeps its own."""
    if study.code is not None:  # the bake-off writes runs without study_problems' search check
        repo = study.code.repo
        if not repo:
            raise HarnessError("vary.code.repo: give the full path to the source; the study names none")
        if not (PurePosixPath(repo).is_absolute() or PureWindowsPath(repo).is_absolute()):
            raise HarnessError(f"vary.code.repo: give the full path to the source; {repo!r} is relative")
    priors, not_applied = None, ""
    if study.warm is not None and study.code is None and root.parent.name == "studies":
        # A warm-started study in a library home: a prior around each winner, halved for each later
        # study that tuned the setting and shrunk for unlike cases (computed now, so a run started
        # later counts the studies finished before it).
        from types import SimpleNamespace

        from evolvekit.harness import memory

        try:
            priors = memory.priors_for(SimpleNamespace(root=root.parent.parent, studies_dir=root.parent), study,
                                       slug=root.name)
        except (HarnessError, OSError, ValueError) as exc:  # other studies that cannot be read: the run goes on without
            priors, not_applied = None, f"not applied: {exc}"
    up = UP if group is None else GROUP_UP
    seed = new_seed() if seed is None else seed
    config, study_run = compile_study(study, harness, plan, root=root, models=models, bakeoff=bakeoff, priors=priors,
                                      up=up, seed=seed)
    study_run["seed"] = seed
    if priors is not None:  # the priors the run applied, as `priors_for` gave them, for engineers
        compiled = config["problem"].get("parameters") or {}
        study_run["priors"] = {name: {key: prior.get(key) for key in PRIOR_KEYS}
                               for name, prior in priors.items() if "prior" in (compiled.get(name) or {})}
    if not_applied:
        study_run["priors"] = not_applied
        (log or (lambda line: print(line, file=sys.stderr, flush=True)))(
            f"the warm start's prior is {not_applied}; the search draws over the whole range alone")
    spec = config["problem"].get("tree")
    if spec is not None:
        from evolvekit import tree  # only a code study needs git

        try:
            located = tree.Repo(spec["repo"])
        except tree.TreeError as exc:
            raise HarnessError(f"vary.code.repo: {exc}") from None
        try:
            spec["base"] = tree.resolve_base(located, spec["base"])
        except tree.TreeError as exc:
            raise HarnessError(f"vary.code.from: {exc}") from None
    run_dir = root / "runs" / run_id
    source = f"{up}/study.yaml"
    if group is not None:
        from evolvekit.harness.groups import slug_of
        from evolvekit.harness.study import save_study

        run_dir = run_dir / GROUPS / slug_of(group)
        run_dir.mkdir(parents=True, exist_ok=True)
        save_study(study, run_dir)  # the group's own cases: what its run says about itself
        source = f"study.yaml (the cases of {group})"
    run_dir.mkdir(parents=True, exist_ok=True)
    if group is None and (root / "study.yaml").is_file():
        _pin(study, root / "study.yaml", run_dir)
    (run_dir / CONFIG).write_text(
        f"# Compiled from {source} by evolvekit. Runnable as it is:\n"
        f"#   python -m evolvekit run --config {CONFIG} --run-dir .\n"
        + yaml.safe_dump(config, sort_keys=False, allow_unicode=True, width=110),
        encoding="utf-8", newline="\n",
    )
    (run_dir / STUDY_RUN).write_text(json.dumps(study_run, indent=2) + "\n", encoding="utf-8", newline="\n")
    (run_dir / "plan.json").write_text(json.dumps(plan.to_json(), indent=2) + "\n", encoding="utf-8", newline="\n")
    return run_dir
