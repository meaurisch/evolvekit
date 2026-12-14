"""YAML -> validated dataclasses.

One public entry point, `load_config(path)`. Every validation failure raises
`ConfigError` naming the offending key path, because a config typo that only
shows up three hours into a run is exactly the kind of waste this project
exists to avoid.
"""

from __future__ import annotations

import math
import os
import re
import shlex
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Mapping

import yaml

from evolvekit import resources
from evolvekit.space import ParameterSpace, SpaceError

__all__ = [
    "ConfigError",
    "DEFAULT_SIGNATURE_DIGITS",
    "DEFAULT_SIGNATURE_IGNORE",
    "reserved_kpi",
    "Config",
    "ProblemConfig",
    "TreeConfig",
    "StageConfig",
    "PromoteRule",
    "LevelConfig",
    "MAX_LEVELS",
    "ScoreConfig",
    "PenaltyConfig",
    "GateConfig",
    "EvaluateConfig",
    "DescriptorConfig",
    "ArchiveConfig",
    "ModelConfig",
    "ModelsConfig",
    "BudgetConfig",
    "StopConfig",
    "GainPerUsdRule",
    "SearchConfig",
    "AdaptiveChildrenConfig",
    "NearDuplicateConfig",
    "NoveltyConfig",
    "NEAR_METHODS",
    "load_config",
    "build_config",
    "deep_merge",
]


class ConfigError(ValueError):
    """Raised for any malformed or missing configuration value."""


# --------------------------------------------------------------------------
# small typed getters -- every one reports the full key path on failure
# --------------------------------------------------------------------------


def _require(mapping: dict[str, Any], key: str, path: str) -> Any:
    if key not in mapping:
        raise ConfigError(f"{path}.{key}: required key is missing")
    return mapping[key]


def _as_mapping(value: Any, path: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: expected a mapping, got {type(value).__name__}")
    return value


def _as_list(value: Any, path: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"{path}: expected a list, got {type(value).__name__}")
    return value


def _as_str(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path}: expected a non-empty string, got {value!r}")
    return value


def _as_float(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{path}: expected a number, got {value!r}")
    return float(value)


def _as_int(value: Any, path: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{path}: expected an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise ConfigError(f"{path}: must be >= {minimum}, got {value}")
    return value


def _as_positive(value: Any, path: str) -> float:
    number = _as_float(value, path)
    if number <= 0:
        raise ConfigError(f"{path}: must be > 0, got {number}")
    return number


def _as_bullets(value: Any, path: str) -> tuple[str, ...]:
    """A list of non-empty one-line strings, or a block of text split on lines.

    Accepting both shapes is deliberate: `tools:` reads naturally as a YAML
    list, but a hand-written config that used a `|` block should not be a
    validation error three keys into a file that is otherwise fine.
    """
    if value is None:
        return ()
    if isinstance(value, str):
        return tuple(
            line.strip().lstrip("-").strip()
            for line in value.splitlines()
            if line.strip()
        )
    items = _as_list(value, path)
    return tuple(
        " ".join(_as_str(item, f"{path}[{i}]").split())
        for i, item in enumerate(items)
    )


def _reject_unknown(mapping: dict[str, Any], known: set[str], path: str) -> None:
    extra = sorted(set(mapping) - known)
    if extra:
        raise ConfigError(
            f"{path}: unknown key(s) {extra}; known keys are {sorted(known)}"
        )


DEFAULT_FORBIDDEN_IMPORTS = (
    "os",
    "sys",
    "subprocess",
    "socket",
    "shutil",
    "importlib",
    "ctypes",
    "pathlib",
    "requests",
    "urllib",
    "http",
    "pickle",
)

DEFAULT_SIGNATURE_DIGITS = 9
"""Significant digits every KPI is rounded to before it is fingerprinted.
Enough that two genuinely different behaviours never collide, few enough that
the last bits of a float sum cannot separate two identical ones. On a noisy
stage twins are judged by the run's noise instead (`evaluate/signature.py`)."""

REMOVED_SIGNATURE_DIGITS_STOCHASTIC = (
    "evaluate.signature_digits_stochastic: behaviour twins are now judged by the run's noise; "
    "remove signature_digits_stochastic (a child is a twin when every measure is within the "
    "noise of an earlier candidate that scored at least as well; see 'The novelty filters' "
    "in docs/reference.md)"
)
"""Why the key is refused: three digits called 0.3 % apart a twin under a
0.1 % noise and 1.5 % apart novel under a 2 % one (A2.2)."""

DEFAULT_SIGNATURE_IGNORE: tuple[str, ...] = (
    "runtime_s",
    "complexity",
    "static_problems",
)
"""KPIs left out of the behaviour signature: anything timing- or size-related.
How long a candidate took and how big its block is are not part of what it
*did* -- and a re-expression of the parent usually differs in exactly those
two numbers and in nothing else."""

RESERVED_KPIS = ("guardrail_violation", "solve_s", *DEFAULT_SIGNATURE_IGNORE)
RESERVED_KPI_SUFFIXES = ("_raw", "_per_instance", "_pct_of_baseline")


def reserved_kpi(name: str) -> bool:
    """Whether `name` is one the engine or a harness's runner gives a meaning of
    its own, so that no kept measure (`evaluate.kept_kpis`) can have it."""
    return name in RESERVED_KPIS or name.endswith(RESERVED_KPI_SUFFIXES)


# --------------------------------------------------------------------------
# problem
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class TreeConfig:
    """A source tree the search may change (design §5.3): a candidate is a
    unified diff against `base`, checked out as a git worktree.

    `repo` is a folder inside a git repository (absolute); `open` the files a
    candidate may change, as globs relative to it. `base` is a commit by the
    time a config is loaded: a ref is resolved once, here. `working` is
    refused: a snapshot per load would let a run and its final check start
    from different files; a study pins it when it writes the run (`write_run`).
    """

    repo: Path
    base: str
    open: tuple[str, ...]
    build: str = ""
    """Run in a candidate's tree before it is used (`builtin-build`). With a
    build, the driver evaluates one candidate at a time."""
    build_timeout_s: float = 600.0
    app: str = ""
    """The program inside a candidate's tree, as `{tree}/...`: what `{app}` is."""
    python: str = field(default_factory=lambda: resources.python_argv()[0])
    """The interpreter `{python}` stands for in `build`: the study's application
    Python for a python harness, evolvekit's own otherwise."""

    @staticmethod
    def parse(raw: Any, path: str = "problem.tree") -> "TreeConfig":
        data = _as_mapping(raw, path)
        _reject_unknown(data, {"repo", "base", "open", "build", "build_timeout_s", "app", "python"}, path)
        repo = _as_str(_require(data, "repo", path), f"{path}.repo")
        if not (PurePosixPath(repo).is_absolute() or PureWindowsPath(repo).is_absolute()):
            raise ConfigError(f"{path}.repo: give the full path to the source folder; {repo!r} is relative")
        base = _as_str(_require(data, "base", path), f"{path}.base").strip()
        files = _as_list(data.get("open"), f"{path}.open")
        if not files:
            raise ConfigError(f"{path}.open: name at least one file the search may change")
        open_ = tuple(_as_str(v, f"{path}.open[{i}]").strip() for i, v in enumerate(files))
        build = data.get("build") or ""
        if not isinstance(build, str):
            raise ConfigError(f"{path}.build: expected a command, got {build!r}")
        app = data.get("app") or ""
        if not isinstance(app, str):
            raise ConfigError(f"{path}.app: expected a path such as '{{tree}}/solver.py', got {app!r}")
        timeout = _as_positive(data.get("build_timeout_s", 600.0), f"{path}.build_timeout_s")
        python = data.get("python", resources.python_argv()[0])
        if not isinstance(python, str) or not python.strip():
            raise ConfigError(f"{path}.python: expected the path of a Python interpreter, got {python!r}")
        # Only a tree problem needs git: imported here, never for a skeleton.
        from evolvekit import tree

        try:
            located = tree.Repo(repo)
        except tree.TreeError as exc:
            raise ConfigError(f"{path}.repo: {exc}") from None
        if base.strip() == "working":
            # A snapshot per load: a run and its final check could start from different files.
            raise ConfigError(f"{path}.base: pin a commit; studies do this for you")
        try:
            base = tree.resolve_commit(located, base)
        except tree.TreeError as exc:
            raise ConfigError(f"{path}.base: {exc}") from None
        return TreeConfig(repo=Path(repo), base=base, open=open_, build=build.strip(),
                          build_timeout_s=timeout, app=app.strip(), python=python.strip())


@dataclass(frozen=True)
class ProblemConfig:
    """The human-written skeleton and the fenced region the loop may rewrite.

    `description` is prose. The three fields under it are structure, and they
    exist because the second real Phase C circle-packing run produced fifteen
    hand-placed arrangements and not one time-bounded local search: the
    skeleton offered `deadline()`, `expired()` and `TIME_BUDGET_S`, and nothing
    in the prompt said so in a place the model could not skim past. Prose in
    the middle of a paragraph is skimmable; a section headed "Tools available
    to your block" is not.
    """

    skeleton: Path | None
    """`None` when `parameters` is set: the skeleton is then generated."""
    language: str = "python"
    block_start: str = "# EVOLVE-BLOCK-START"
    block_end: str = "# EVOLVE-BLOCK-END"
    description: str = ""
    tools: tuple[str, ...] = ()
    """What the evolve block may call or rely on: helpers in the fixed part,
    time-budget constants, allowed imports. One bullet each."""
    constraints: tuple[str, ...] = ()
    """What the block must not do. One bullet each."""
    what_counts_as_new: str = ""
    """One or two sentences saying what kind of change actually alters the
    decisions this problem's evaluator measures -- the problem-specific half of
    the framework's problem-agnostic "you re-expressed the same rule" note."""
    required_functions: tuple[str, ...] = ()
    forbidden_imports: tuple[str, ...] = DEFAULT_FORBIDDEN_IMPORTS
    parameters: ParameterSpace | None = None
    """A typed search space (`evolvekit/space.py`), for tuning the parameters of
    an external command. It replaces `skeleton`: the one function a candidate
    may change, `configure()`, is generated from it, its values are validated
    in the static stage and handed to the stage command as `{params}`."""
    tree: TreeConfig | None = None
    """A source tree (`TreeConfig`): it replaces `skeleton`, and a candidate is
    a diff against its base commit instead of an evolve block."""

    def skeleton_source(self) -> str:
        """The skeleton's text: the user's file, or the generated one (none for a tree)."""
        if self.tree is not None:
            return ""
        if self.parameters is not None:
            return self.parameters.render_skeleton(self.block_start, self.block_end)
        assert self.skeleton is not None  # `parse` guarantees one of the two
        return self.skeleton.read_text(encoding="utf-8")

    @staticmethod
    def parse(raw: Any, base_dir: Path) -> "ProblemConfig":
        data = _as_mapping(raw, "problem")
        known = {
            "skeleton",
            "language",
            "block_start",
            "block_end",
            "description",
            "tools",
            "constraints",
            "what_counts_as_new",
            "required_functions",
            "forbidden_imports",
            "parameters",
            "parameter_constraints",
            "tree",
        }
        _reject_unknown(data, known, "problem")
        parameters: ParameterSpace | None = None
        skeleton: Path | None = None
        tree: TreeConfig | None = None
        if data.get("tree") is not None:
            if data.get("skeleton") is not None or data.get("parameters") is not None:
                # Code and tuned settings in one candidate are left for later (Decision D6).
                raise ConfigError("problem: give one of `skeleton`, `parameters` or `tree`")
            if data.get("parameter_constraints") is not None:
                raise ConfigError(
                    "problem.parameter_constraints: conditions on the values of `problem.parameters`, "
                    "and this config declares none. Declare the parameters, or remove the constraints"
                )
            tree = TreeConfig.parse(data["tree"])
        elif data.get("parameters") is not None:
            if data.get("skeleton") is not None:
                raise ConfigError(
                    "problem: give either `skeleton` (a program with an evolve block) "
                    "or `parameters` (a typed space; the skeleton is generated), not both"
                )
            try:
                parameters = ParameterSpace.parse(data["parameters"]).with_constraints(
                    data.get("parameter_constraints")
                )
            except SpaceError as exc:
                raise ConfigError(str(exc)) from None
        elif data.get("parameter_constraints") is not None:
            raise ConfigError(
                "problem.parameter_constraints: conditions on the values of `problem.parameters`, "
                "and this config declares none. Declare the parameters, or remove the constraints"
            )
        else:
            if data.get("skeleton") is None:
                raise ConfigError("problem: give one of `skeleton`, `parameters` or `tree`")
            skeleton = base_dir / _as_str(data["skeleton"], "problem.skeleton")
            if not skeleton.is_file():
                raise ConfigError(f"problem.skeleton: no such file: {skeleton}")
        language = data.get("language", "python")
        if language != "python":
            raise ConfigError(
                "problem.language: only 'python' is supported in Phase A, "
                f"got {language!r}"
            )
        forbidden = data.get("forbidden_imports")
        return ProblemConfig(
            skeleton=skeleton,
            language=language,
            block_start=_as_str(
                data.get("block_start", "# EVOLVE-BLOCK-START"), "problem.block_start"
            ),
            block_end=_as_str(
                data.get("block_end", "# EVOLVE-BLOCK-END"), "problem.block_end"
            ),
            description=str(data.get("description", "")),
            tools=_as_bullets(data.get("tools"), "problem.tools"),
            constraints=_as_bullets(data.get("constraints"), "problem.constraints"),
            what_counts_as_new=str(data.get("what_counts_as_new", "") or "").strip(),
            required_functions=tuple(
                _as_str(v, f"problem.required_functions[{i}]")
                for i, v in enumerate(
                    _as_list(
                        data.get("required_functions"), "problem.required_functions"
                    )
                )
            )
            or (("configure",) if parameters is not None else ()),
            parameters=parameters,
            tree=tree,
            forbidden_imports=(
                DEFAULT_FORBIDDEN_IMPORTS
                if forbidden is None
                else tuple(
                    _as_str(v, f"problem.forbidden_imports[{i}]")
                    for i, v in enumerate(
                        _as_list(forbidden, "problem.forbidden_imports")
                    )
                )
            ),
        )


# --------------------------------------------------------------------------
# evaluate
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PromoteRule:
    """How many of a generation's candidates move on to the next stage."""

    top_k_per_generation: int | None = None
    archive_percentile: float | None = None
    adapt: bool = False
    """Let the run move `top_k_per_generation` (`search/screening.py`): one more
    a round while this stage agrees only weakly with the next, and the stage
    passed over once it disagrees. A study's screen sets it."""

    @staticmethod
    def parse(raw: Any, path: str) -> "PromoteRule":
        data = _as_mapping(raw, path)
        if not data:
            return PromoteRule()
        _reject_unknown(data, {"top_k_per_generation", "archive_percentile", "adapt"}, path)
        top_k = data.get("top_k_per_generation")
        percentile = data.get("archive_percentile")
        if top_k is None and percentile is None:
            raise ConfigError(
                f"{path}: set top_k_per_generation or archive_percentile "
                "(or omit `promote` to promote everything)"
            )
        rule = PromoteRule(
            top_k_per_generation=(
                None
                if top_k is None
                else _as_int(top_k, f"{path}.top_k_per_generation", minimum=1)
            ),
            archive_percentile=(
                None
                if percentile is None
                else _as_float(percentile, f"{path}.archive_percentile")
            ),
            adapt=_as_flag(data.get("adapt", False), f"{path}.adapt"),
        )
        if rule.adapt and rule.top_k_per_generation is None:
            raise ConfigError(
                f"{path}.adapt: adapts `top_k_per_generation`, which this rule does not set"
            )
        if rule.archive_percentile is not None and not (
            0.0 <= rule.archive_percentile <= 100.0
        ):
            raise ConfigError(f"{path}.archive_percentile: must be within [0, 100]")
        return rule

    def describe(self) -> str:
        parts = []
        if self.top_k_per_generation is not None:
            parts.append(f"top {self.top_k_per_generation}/generation")
        if self.archive_percentile is not None:
            parts.append(f"score >= archive p{self.archive_percentile:g}")
        return " or ".join(parts) if parts else "all"


STAGE_KINDS = ("builtin-static", "builtin-build", "command")
NORMALIZE_MODES = ("baseline", "none")
KPI_SOURCES = ("file", "stdout")


@dataclass(frozen=True)
class RaceRule:
    """When a candidate stops being worth its remaining instances.

    A stage that runs per instance measures every candidate on the same
    instances in the same order. Once a candidate has finished `after` of them
    and is, on exactly those, more than `margin_pct` percent behind the best
    candidate so far, finishing the other instances would cost their full price
    to confirm what is already known. It is *raced out*: its remaining runs are
    never started, it keeps the score of the stage before, and it does not
    compete -- the same standing as a candidate that was not promoted.

    With ten-minute runs, `after: 4` of ten instances saves an hour of solver
    time per losing candidate. The margin is the protection against noise: set
    it to a few times what two runs of the same configuration differ by.
    """

    after: int
    margin_pct: float = 1.0

    @staticmethod
    def parse(raw: Any, path: str) -> "RaceRule | None":
        if raw is None:
            return None
        data = _as_mapping(raw, path)
        _reject_unknown(data, {"after", "margin_pct"}, path)
        margin = _as_float(data.get("margin_pct", 1.0), f"{path}.margin_pct")
        if margin < 0:
            raise ConfigError(f"{path}.margin_pct: must be >= 0, got {margin}")
        return RaceRule(after=_as_int(_require(data, "after", path), f"{path}.after", minimum=1), margin_pct=margin)


@dataclass(frozen=True)
class StageConfig:
    """One rung of the evaluation cascade."""

    id: str
    kind: str
    command: str = ""
    inputs: tuple[str, ...] = ()
    private_inputs: tuple[str, ...] = ()
    timeout: float = 60.0
    """Per *run*, not per stage. With `seeds: 3` a stage may take three times
    this long in total and each individual run is still killed at `timeout`."""
    promote: PromoteRule = field(default_factory=PromoteRule)
    import_check: bool = True
    max_per_day: int | None = None
    seeds: int = 1
    """How many times to run this stage, with `{seed}` set to 0, 1, ... N-1.

    For a deterministic evaluator, 1 -- anything else is paying N times for the
    same answer. For a stochastic one (a solver with a random restart, a
    resampled instance draw), N > 1 turns a single noisy sample into a mean
    plus a per-KPI coefficient of variation, which is the difference between
    "this candidate is better" and "this candidate got a good roll".
    """
    instances: tuple[str, ...] = ()
    """Run the command once per instance (and per seed), `{instance}` set to
    each in turn, instead of once for the whole set. The framework then knows
    what the evaluator otherwise keeps to itself: which instance a failure
    happened on, how every instance compares with the baseline, and that the
    runs are independent -- so they can be spread over `workers`, retried one
    at a time, and found again after a crash. A pattern (`data/*.vrp`) is
    expanded relative to the config file; anything else is handed over as it
    is written, so an instance does not have to be a file."""
    private_instances: tuple[str, ...] = ()
    """The hold-out counterpart of `instances`, as `private_inputs` is of `inputs`."""
    workers: int = 1
    """How many instance runs are in flight at once. For a time-limited solver
    this is a statement about the *objective*: two runs sharing a core each get
    less done in their time limit than they would alone. Never more than the
    machine has physical cores to give; see `pin_cpus`."""
    pin_cpus: tuple[int, ...] = ()
    """Logical CPUs to pin the workers to, one each. With simultaneous
    multithreading, naming one logical CPU per physical core (`[2, 4, 6]`)
    keeps two runs from sharing a core, and leaving a core out keeps one free
    for the operating system and for evolvekit itself. Checked against the
    machine when the stage runs (`missing_cpus`), not when the config is read."""
    retries: int = 0
    """Run a failed instance run again, this many times, before the stage
    fails. For the solver that crashes once in a hundred runs."""
    race: "RaceRule | None" = None
    """Stop a candidate that is already clearly behind (`instances` only): see
    `RaceRule`. Off unless configured."""
    kpis_from: str = "file"
    """Where the command reports. `file`: the JSON object it writes to `{out}`.
    `stdout`: the last line of its standard output that is a JSON object,
    wherever it is in the log and however long it is --
    what a solver that was not written for evolvekit usually already does.
    Either way the object may be the solver's own: its numbers and booleans
    are the KPIs, its strings and nested objects are left alone."""
    kpi_patterns: tuple[tuple[str, str], ...] = ()
    """`(kpi, regular expression)`: numbers picked out of what the command
    prints, for a program that reports in text. One capturing group; the last
    match counts, because a solver logs its progress before its result. Applied
    line by line (`re.MULTILINE`): `^` and `$` are the start and end of a line."""
    normalize: str = "baseline"
    """How per-instance values of the objective combine (`instances` only).
    `baseline`: each instance counts as a percentage of what the seed candidate
    reached on it, so the seed scores 100 and an instance ten times the size of
    the others does not decide the search on its own. `none`: the plain mean."""

    @property
    def stochastic(self) -> bool:
        return self.seeds > 1

    @property
    def fans_out(self) -> bool:
        return bool(self.instances)

    def missing_cpus(self) -> str | None:
        """Why `pin_cpus` cannot be honoured on *this* machine, or `None`.

        Not checked when the config is read: a config written for the 8-CPU
        machine a benchmark runs on has to load on the 4-CPU laptop it is
        edited, extended and tested on. It is checked where it matters -- by the
        stage, before its first run -- because a run pinned to a CPU that is not
        there runs unpinned, and a time-limited solver sharing a core scores
        worse than one that has it.
        """
        if not self.pin_cpus:
            return None
        if hasattr(os, "sched_getaffinity"):
            # Linux: the CPUs this process may use, which in a container or a
            # cpuset is fewer than the machine has.
            allowed = os.sched_getaffinity(0)
            missing = sorted(set(self.pin_cpus) - allowed)
            if missing:
                return (
                    f"stage {self.id!r}: pin_cpus: CPU {missing[0]} does not exist on this machine "
                    f"or is not available to this process (it may use {sorted(allowed)}); "
                    "change pin_cpus for this machine, or remove it"
                )
            return None
        available = os.cpu_count()
        if available is not None and max(self.pin_cpus) >= available:
            return (
                f"stage {self.id!r}: pin_cpus: CPU {max(self.pin_cpus)} does not exist on this "
                f"machine (it has {available}, numbered from 0); change pin_cpus for this "
                "machine, or remove it"
            )
        return None

    def instance_names(self, private: bool = False) -> tuple[str, ...]:
        """Short names for `instances`, for people: the file's stem when that
        tells them apart, the entry as written when it does not."""
        entries = self.private_instances if private else self.instances
        stems = tuple(Path(entry.replace("\\", "/")).stem or entry for entry in entries)
        return stems if len(set(stems)) == len(stems) else tuple(entries)

    @staticmethod
    def parse(raw: Any, index: int, *, default_normalize: str = "baseline") -> "StageConfig":
        path = f"evaluate.stages[{index}]"
        data = _as_mapping(raw, path)
        known = {
            "id",
            "kind",
            "command",
            "inputs",
            "private_inputs",
            "timeout",
            "promote",
            "import_check",
            "max_per_day",
            "seeds",
            "instances",
            "private_instances",
            "workers",
            "pin_cpus",
            "retries",
            "normalize",
            "kpis_from",
            "kpi_patterns",
            "race",
        }
        _reject_unknown(data, known, path)
        stage_id = _as_str(_require(data, "id", path), f"{path}.id")
        kind = _as_str(data.get("kind", "command"), f"{path}.kind")
        if kind not in STAGE_KINDS:
            raise ConfigError(
                f"{path}.kind: must be one of {list(STAGE_KINDS)}, got {kind!r}"
            )
        command = str(data.get("command", ""))
        kpis_from = _as_str(data.get("kpis_from", "file"), f"{path}.kpis_from")
        if kpis_from not in KPI_SOURCES:
            raise ConfigError(
                f"{path}.kpis_from: must be one of {list(KPI_SOURCES)}, got {kpis_from!r}"
            )
        kpi_patterns = _parse_kpi_patterns(data.get("kpi_patterns"), f"{path}.kpi_patterns")
        if kind == "builtin-build":
            # It runs `problem.tree.build` for `problem.tree.build_timeout_s`
            # (`_tree_rules`), and has no score to promote by.
            for key, where in (("command", "problem.tree.build"), ("timeout", "problem.tree.build_timeout_s")):
                if key in data:
                    raise ConfigError(f"{path}.{key}: a builtin-build stage takes it from {where}; remove `{key}`")
            if data.get("promote") is not None:
                raise ConfigError(
                    f"{path}.promote: the build stage has no score to rank by, so it promotes everything "
                    "that builds; remove the `promote` key"
                )
        if kind == "command":
            if not command.strip():
                raise ConfigError(f"{path}.command: required when kind is 'command'")
            # `{candidate}` is required too, unless `problem.parameters` hands the
            # configuration over as `{params}`: see `_check_parameter_placeholders`.
            if "{out}" not in command and kpis_from == "file" and not kpi_patterns:
                raise ConfigError(
                    f"{path}.command: must contain the {{out}} placeholder -- the path the "
                    "command writes its result JSON to. A program that prints its result "
                    "instead needs `kpis_from: stdout` (the last JSON object it prints) or "
                    "`kpi_patterns` (numbers picked out of its text)"
                )
        max_per_day = data.get("max_per_day")
        seeds = _as_int(data.get("seeds", 1), f"{path}.seeds", minimum=1)
        if seeds > 1:
            if kind != "command":
                raise ConfigError(
                    f"{path}.seeds: only a 'command' stage can be run more than "
                    f"once; stage {stage_id!r} is {kind!r}"
                )
            if "{seed}" not in command:
                raise ConfigError(
                    f"{path}.seeds: {seeds} runs were asked for but the command "
                    "has no {seed} placeholder, so every run would be identical; "
                    "add {seed} to the command or set seeds: 1"
                )
        instances = tuple(
            _as_str(v, f"{path}.instances[{i}]")
            for i, v in enumerate(_as_list(data.get("instances"), f"{path}.instances"))
        )
        private_instances = tuple(
            _as_str(v, f"{path}.private_instances[{i}]")
            for i, v in enumerate(
                _as_list(data.get("private_instances"), f"{path}.private_instances")
            )
        )
        workers = _as_int(data.get("workers", 1), f"{path}.workers", minimum=1)
        retries = _as_int(data.get("retries", 0), f"{path}.retries", minimum=0)
        pin_cpus = tuple(
            _as_int(v, f"{path}.pin_cpus[{i}]", minimum=0)
            for i, v in enumerate(_as_list(data.get("pin_cpus"), f"{path}.pin_cpus"))
        )
        normalize = _as_str(data.get("normalize", default_normalize), f"{path}.normalize")
        if normalize not in NORMALIZE_MODES:
            raise ConfigError(
                f"{path}.normalize: must be one of {list(NORMALIZE_MODES)}, got {normalize!r}"
            )
        if instances:
            if kind != "command":
                raise ConfigError(
                    f"{path}.instances: only a 'command' stage runs per instance; "
                    f"stage {stage_id!r} is {kind!r}"
                )
            if "{instance}" not in command:
                raise ConfigError(
                    f"{path}.instances: {len(instances)} instance(s) are listed but the "
                    "command has no {instance} placeholder, so every run would solve the "
                    "same thing; add {instance} to the command"
                )
        else:
            if "{instance}" in command:
                raise ConfigError(
                    f"{path}.command: uses {{instance}} but the stage lists no `instances`"
                )
            for key, given in (
                ("race", data.get("race") is not None),
                ("private_instances", bool(private_instances)),
                ("workers", workers > 1),
                ("pin_cpus", bool(pin_cpus)),
                ("retries", retries > 0),
            ):
                if given:
                    raise ConfigError(
                        f"{path}.{key}: only applies to a stage that lists `instances` -- "
                        "the runs of such a stage are independent, which is what makes "
                        "them safe to spread, retry and hold out"
                    )
        if pin_cpus:
            if len(set(pin_cpus)) != len(pin_cpus):
                raise ConfigError(f"{path}.pin_cpus: lists a CPU twice: {list(pin_cpus)}")
            if len(pin_cpus) < workers:
                raise ConfigError(
                    f"{path}.pin_cpus: {workers} workers cannot each have a CPU of their "
                    f"own out of {len(pin_cpus)}; list at least {workers} or lower `workers`"
                )
            # Whether the CPUs exist is a question about the machine the stage
            # runs on, not about the config: see `missing_cpus`.
        return StageConfig(
            id=stage_id,
            kind=kind,
            command=command,
            instances=instances,
            private_instances=private_instances,
            workers=workers,
            pin_cpus=pin_cpus,
            retries=retries,
            normalize=normalize,
            kpis_from=kpis_from,
            kpi_patterns=kpi_patterns,
            race=RaceRule.parse(data.get("race"), f"{path}.race"),
            inputs=tuple(
                _as_str(v, f"{path}.inputs[{i}]")
                for i, v in enumerate(_as_list(data.get("inputs"), f"{path}.inputs"))
            ),
            private_inputs=tuple(
                _as_str(v, f"{path}.private_inputs[{i}]")
                for i, v in enumerate(
                    _as_list(data.get("private_inputs"), f"{path}.private_inputs")
                )
            ),
            timeout=_as_positive(data.get("timeout", 60), f"{path}.timeout"),
            promote=PromoteRule.parse(data.get("promote"), f"{path}.promote"),
            import_check=bool(data.get("import_check", True)),
            max_per_day=(
                None
                if max_per_day is None
                else _as_int(max_per_day, f"{path}.max_per_day", minimum=1)
            ),
            seeds=seeds,
        )


def _as_flag(value: Any, path: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{path}: expected true or false, got {value!r}")
    return value


def _parse_kpi_patterns(raw: Any, path: str) -> tuple[tuple[str, str], ...]:
    if raw is None:
        return ()
    data = _as_mapping(raw, path)
    if not data:
        raise ConfigError(f"{path}: expected a non-empty mapping of KPI name to regular expression")
    patterns = []
    for name, pattern in data.items():
        text = _as_str(pattern, f"{path}.{name}")
        try:
            groups = re.compile(text).groups
        except re.error as exc:
            raise ConfigError(f"{path}.{name}: not a valid regular expression: {exc}") from None
        if groups != 1:
            raise ConfigError(
                f"{path}.{name}: needs exactly one capturing group -- the number -- and has "
                f"{groups}: {text!r}"
            )
        patterns.append((str(name), text))
    return tuple(patterns)


MAX_LEVELS = 4
"""More levels would leave the combined score's integer part beyond what a
double holds exactly: see `evaluate/levels.py`."""

DIRECTIONS = ("maximize", "minimize")


@dataclass(frozen=True)
class LevelConfig:
    """One goal of `evaluate.score.levels`, in order of importance.

    `tolerance` is how far apart two values may be and still count as equal on
    this level -- required on every level but the last, which decides whatever
    the levels above it leave equal. `relative: true` makes it a fraction of
    the seed's value (0.01 is "within 1 %")."""

    kpi: str
    direction: str
    tolerance: float | None = None
    relative: bool = False

    def describe(self) -> dict[str, Any]:
        return {
            "kpi": self.kpi, "direction": self.direction,
            "tolerance": self.tolerance, "relative": self.relative,
        }


def _parse_levels(raw: Any) -> tuple[LevelConfig, ...]:
    if raw is None:
        return ()
    path = "evaluate.score.levels"
    items = _as_list(raw, path)
    if len(items) < 2:
        raise ConfigError(
            f"{path}: needs at least two levels. One level is a plain goal: set "
            "evaluate.score.objective and direction instead"
        )
    if len(items) > MAX_LEVELS:
        raise ConfigError(
            f"{path}: at most {MAX_LEVELS} levels (so that the combined score stays exact in "
            f"double precision), got {len(items)}"
        )
    levels = []
    for index, item in enumerate(items):
        where = f"{path}[{index}]"
        data = _as_mapping(item, where)
        _reject_unknown(data, {"kpi", "direction", "tolerance", "relative"}, where)
        direction = _as_str(_require(data, "direction", where), f"{where}.direction")
        if direction not in DIRECTIONS:
            raise ConfigError(f"{where}.direction: must be 'maximize' or 'minimize', got {direction!r}")
        last = index == len(items) - 1
        tolerance = data.get("tolerance")
        relative = _as_flag(data.get("relative", False), f"{where}.relative")
        if last and tolerance is not None:
            raise ConfigError(
                f"{where}.tolerance: the last level has none -- it decides whatever the levels "
                "above it leave equal"
            )
        if not last and tolerance is None:
            raise ConfigError(
                f"{where}.tolerance: required on every level but the last: how far apart two "
                "values may be and still count as equal (with `relative: true`, a fraction of the "
                "seed's value, e.g. 0.01 for 1 %)"
            )
        if tolerance is None and relative:
            raise ConfigError(f"{where}.relative: only with a tolerance, and the last level has none")
        if tolerance is not None:
            tolerance = _as_positive(tolerance, f"{where}.tolerance")
        levels.append(
            LevelConfig(
                kpi=_as_str(_require(data, "kpi", where), f"{where}.kpi"),
                direction=direction,
                tolerance=tolerance,
                relative=relative,
            )
        )
    names = [level.kpi for level in levels]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise ConfigError(f"{path}: names {twice[0]!r} more than once; each level is a different KPI")
    return tuple(levels)


@dataclass(frozen=True)
class MeasureConfig:
    """One measure of a trade-off (`evaluate.score.measures`).

    `positive`: its value is above 0 by its nature, so a gain on it is read as
    a ratio. `says`: the words for people, empty for the KPI's own name.
    `unit`: its own unit, words for people too (a gain in the measure's own
    units is said in it), empty for none.
    `at_worst`: `(value, relative)`, the most a candidate may lose on it
    against the seed -- a fraction of the seed's value when relative, else in
    the KPI's own units."""

    kpi: str
    direction: str
    positive: bool = False
    says: str = ""
    at_worst: tuple[float, bool] | None = None
    unit: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "kpi": self.kpi, "direction": self.direction, "positive": self.positive, "says": self.says, "unit": self.unit,
            "at_worst": None if self.at_worst is None else {"value": self.at_worst[0], "relative": self.at_worst[1]},
        }


def _parse_at_worst(raw: Any, path: str) -> tuple[float, bool] | None:
    if raw is None:
        return None
    data = _as_mapping(raw, path)
    _reject_unknown(data, {"value", "relative"}, path)
    try:
        value = _as_positive(_require(data, "value", path), f"{path}.value")
    except OverflowError:  # a whole number no float holds
        value = math.inf
    if not math.isfinite(value):
        raise ConfigError(f"{path}.value: expected a finite number, got {data['value']}")
    return value, _as_flag(data.get("relative", False), f"{path}.relative")


def _parse_measures(raw: Any) -> tuple[MeasureConfig, ...]:
    if raw is None:
        return ()
    path = "evaluate.score.measures"
    items = _as_list(raw, path)
    if not 2 <= len(items) <= 3:
        raise ConfigError(
            f"{path}: a trade-off is between two or three measures, got {len(items)}. For one measure, "
            "set evaluate.score.objective and direction instead"
        )
    measures = []
    for index, item in enumerate(items):
        where = f"{path}[{index}]"
        data = _as_mapping(item, where)
        _reject_unknown(data, {"kpi", "direction", "positive", "says", "unit", "at_worst"}, where)
        direction = _as_str(_require(data, "direction", where), f"{where}.direction")
        if direction not in DIRECTIONS:
            raise ConfigError(f"{where}.direction: must be 'maximize' or 'minimize', got {direction!r}")
        says = data.get("says", "")
        if not isinstance(says, str):
            raise ConfigError(f"{where}.says: expected words, got {says!r}")
        unit = data.get("unit", "")
        if not isinstance(unit, str):
            raise ConfigError(f"{where}.unit: expected words, got {unit!r}")
        measures.append(
            MeasureConfig(
                kpi=_as_str(_require(data, "kpi", where), f"{where}.kpi"),
                direction=direction,
                positive=_as_flag(data.get("positive", False), f"{where}.positive"),
                says=says.strip(),
                at_worst=_parse_at_worst(data.get("at_worst"), f"{where}.at_worst"),
                unit=unit.strip(),
            )
        )
    names = [measure.kpi for measure in measures]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise ConfigError(f"{path}: names {twice[0]!r} more than once; each is a different KPI")
    return tuple(measures)


@dataclass(frozen=True)
class ScoreConfig:
    """Objective KPI, direction and per-KPI weights. Higher score is better.

    Or, with `levels`, goals in order of importance (`evaluate/levels.py`):
    `objective` and `direction` are then level 1's, and are what reports
    lead with. Or, with `measures`, a trade-off between two or three of them
    (`evaluate/tradeoff.py`): `objective` and `direction` are the first's."""

    objective: str
    direction: str = "maximize"
    weights: dict[str, float] = field(default_factory=dict)
    levels: tuple[LevelConfig, ...] = ()
    measures: tuple[MeasureConfig, ...] = ()

    @staticmethod
    def parse(raw: Any) -> "ScoreConfig":
        data = _as_mapping(raw, "evaluate.score")
        _reject_unknown(
            data, {"objective", "direction", "weights", "levels", "measures"}, "evaluate.score"
        )
        measures = _parse_measures(data.get("measures"))
        if measures:
            lead = measures[0]
            for key, mine in (("objective", lead.kpi), ("direction", lead.direction)):
                given = data.get(key, mine)
                if given != mine:
                    raise ConfigError(
                        f"evaluate.score.{key}: with `measures` the {key} is the first measure's "
                        f"({mine!r}), got {given!r}; remove it, or make it match"
                    )
            if data.get("levels") is not None:
                raise ConfigError(
                    "evaluate.score.levels: cannot be combined with `measures` -- levels put the KPIs in order, and "
                    "a trade-off keeps them side by side; keep one of the two"
                )
            if data.get("weights"):
                raise ConfigError(
                    "evaluate.score.weights: cannot be combined with `measures` -- the balance between them changes "
                    "every round. For one fixed balance, use weights alone"
                )
            return ScoreConfig(
                objective=lead.kpi, direction=lead.direction, weights={lead.kpi: 1.0}, measures=measures
            )
        levels = _parse_levels(data.get("levels"))
        if levels:
            first = levels[0]
            objective = data.get("objective", first.kpi)
            direction = data.get("direction", first.direction)
            if objective != first.kpi:
                raise ConfigError(
                    f"evaluate.score.objective: with `levels` the objective is level 1's KPI "
                    f"({first.kpi!r}), got {objective!r}; remove it, or make it match"
                )
            if direction != first.direction:
                raise ConfigError(
                    f"evaluate.score.direction: with `levels` the direction is level 1's "
                    f"({first.direction!r}), got {direction!r}; remove it, or make it match"
                )
            if data.get("weights"):
                raise ConfigError(
                    "evaluate.score.weights: cannot be combined with `levels`, which already say "
                    "how the KPIs rank. For a weighted sum, report it as a KPI of its own and make "
                    "that a level"
                )
            return ScoreConfig(objective=first.kpi, direction=first.direction, weights={first.kpi: 1.0}, levels=levels)
        objective = _as_str(
            _require(data, "objective", "evaluate.score"), "evaluate.score.objective"
        )
        direction = _as_str(
            data.get("direction", "maximize"), "evaluate.score.direction"
        )
        if direction not in ("maximize", "minimize"):
            raise ConfigError(
                "evaluate.score.direction: must be 'maximize' or 'minimize', "
                f"got {direction!r}"
            )
        weights_raw = _as_mapping(data.get("weights"), "evaluate.score.weights")
        weights = {
            _as_str(k, "evaluate.score.weights key"): _as_float(
                v, f"evaluate.score.weights.{k}"
            )
            for k, v in weights_raw.items()
        }
        if not weights:
            weights = {objective: 1.0}
        if objective not in weights:
            raise ConfigError(
                "evaluate.score.weights: must include the objective KPI "
                f"{objective!r}; got {sorted(weights)}"
            )
        return ScoreConfig(
            objective=objective, direction=direction, weights=weights
        )


PENALTY_SCALES = ("linear", "log1p")


@dataclass(frozen=True)
class PenaltyConfig:
    """A gate violation expressed as a subtractive term -- never a None score."""

    kpi: str
    weight: float = 1.0
    scale: str = "linear"

    @staticmethod
    def parse(raw: Any, index: int) -> "PenaltyConfig":
        path = f"evaluate.penalties[{index}]"
        data = _as_mapping(raw, path)
        _reject_unknown(data, {"kpi", "weight", "scale"}, path)
        scale = _as_str(data.get("scale", "linear"), f"{path}.scale")
        if scale not in PENALTY_SCALES:
            raise ConfigError(
                f"{path}.scale: must be one of {list(PENALTY_SCALES)}, got {scale!r}"
            )
        weight = _as_float(data.get("weight", 1.0), f"{path}.weight")
        if weight < 0:
            raise ConfigError(
                f"{path}.weight: must be >= 0 (penalties always subtract), "
                f"got {weight}"
            )
        return PenaltyConfig(
            kpi=_as_str(_require(data, "kpi", path), f"{path}.kpi"),
            weight=weight,
            scale=scale,
        )


def _check_levels(score: ScoreConfig, stages: tuple[StageConfig, ...], data: dict[str, Any]) -> None:
    """What `evaluate.score.levels` cannot be combined with, said per key."""
    if data.get("penalties"):
        raise ConfigError(
            "evaluate.penalties: cannot be combined with evaluate.score.levels -- a penalty "
            "subtracted from the combined score would move it between levels. Make the "
            "penalised KPI a level of its own, or a gate (evaluate.gates)"
        )
    for index, stage in enumerate(stages):
        if stage.race is not None:
            raise ConfigError(
                f"evaluate.stages[{index}].race: cannot be combined with evaluate.score.levels: a "
                "race compares one objective, and levels have several"
            )
        if stage.fans_out and stage.normalize != "none":
            raise ConfigError(
                f"evaluate.stages[{index}].normalize: must be `none` with evaluate.score.levels "
                "(the default there): the levels compare plain means over instances, and "
                "`baseline` would restate level 1 alone as a percentage"
            )


def _check_measures(score: ScoreConfig, stages: tuple[StageConfig, ...], data: dict[str, Any]) -> None:
    """What `evaluate.score.measures` cannot be combined with, said per key."""
    if not score.measures:
        return
    if data.get("penalties"):
        raise ConfigError(
            "evaluate.penalties: cannot be combined with evaluate.score.measures -- a penalty has no place in "
            "a balance of gains. Make the penalised KPI a measure of its own, or a gate (evaluate.gates)"
        )
    for index, stage in enumerate(stages):
        where = f"evaluate.stages[{index}]"
        if stage.race is not None:
            raise ConfigError(
                f"{where}.race: cannot be combined with evaluate.score.measures: a race compares one "
                "objective, and a trade-off has several"
            )
        if stage.fans_out and stage.normalize != "none":
            raise ConfigError(
                f"{where}.normalize: must be `none` with evaluate.score.measures (the default there): every "
                "measure is a plain mean over instances, and `baseline` would restate the first alone as a "
                "percentage"
            )
        for key, given in (("private_inputs", stage.private_inputs), ("private_instances", stage.private_instances)):
            if given:
                raise ConfigError(
                    f"{where}.{key}: cannot be combined with evaluate.score.measures: a hold-out is judged by "
                    "one score, and a trade-off's balance changes every round"
                )


def _check_one_score_keys(config: "Config") -> None:
    """The keys outside `evaluate` that `evaluate.score.measures` cannot be
    combined with: each compares one score across rounds, and a trade-off's is
    another one every round."""
    if not config.evaluate.score.measures:
        return
    if config.problem.tree is not None:
        raise ConfigError(
            "problem.tree: cannot be combined with evaluate.score.measures -- a source tree is searched with "
            "one measure or with levels"
        )
    stop = config.stop
    for key, given in (
        ("search.reevaluate_best_every", config.search.reevaluate_best_every > 0),
        ("stop.target", stop.target is not None),
        ("stop.epsilon", stop.epsilon is not None),
        ("stop.max_usd_since_improvement", stop.max_usd_since_improvement is not None),
        ("stop.min_gain_per_usd", stop.min_gain_per_usd is not None),
    ):
        if given:
            raise ConfigError(
                f"{key}: cannot be combined with evaluate.score.measures -- it compares one score across rounds, "
                "and the balance between the measures changes every round"
            )


@dataclass(frozen=True)
class GateConfig:
    """`evaluate.gates`: a KPI condition every candidate has to meet to compete.

    A penalty makes a violation expensive; a gate makes it disqualifying. "No
    required task left unserved" is not a cost to trade against distance -- a
    plan that breaks it is not a plan anybody would use, however cheap. So it
    is checked after every command stage on the stage's aggregated KPIs, and a
    candidate that breaks it keeps its score for the record but is not
    promoted and never competes.
    """

    kpi: str
    max: float | None = None
    min: float | None = None

    def broken_by(self, kpis: Mapping[str, float]) -> str | None:
        """`"missed = 2 > 0"` when `kpis` break the gate, else `None`. A KPI
        that is absent is not judged here: `required_kpis` has already made
        its absence a failed run."""
        value = kpis.get(self.kpi)
        if value is None:
            return None
        if self.max is not None and value > self.max:
            return f"{self.kpi} = {value:g} > {self.max:g}"
        if self.min is not None and value < self.min:
            return f"{self.kpi} = {value:g} < {self.min:g}"
        return None

    def describe(self) -> dict[str, Any]:
        return {"kpi": self.kpi, "max": self.max, "min": self.min}

    @staticmethod
    def parse(raw: Any, index: int) -> "GateConfig":
        path = f"evaluate.gates[{index}]"
        data = _as_mapping(raw, path)
        _reject_unknown(data, {"kpi", "max", "min"}, path)
        kpi = _as_str(_require(data, "kpi", path), f"{path}.kpi")
        has_max, has_min = data.get("max") is not None, data.get("min") is not None
        if has_max == has_min:
            raise ConfigError(
                f"{path}: give exactly one of `max` or `min` (a range is two gates), got "
                f"{'both' if has_max else 'neither'}"
            )
        return GateConfig(
            kpi=kpi,
            max=_as_float(data["max"], f"{path}.max") if has_max else None,
            min=_as_float(data["min"], f"{path}.min") if has_min else None,
        )


@dataclass(frozen=True)
class EvaluateConfig:
    stages: tuple[StageConfig, ...]
    score: ScoreConfig
    penalties: tuple[PenaltyConfig, ...] = ()
    gates: tuple[GateConfig, ...] = ()
    """KPI conditions a candidate has to meet to compete: see `GateConfig`."""
    failure_score: float = -1000.0
    holdout_penalty: float = 0.0
    """How hard a private hold-out that does worse than the public set is
    punished in the *ranking* score. The raw public and private scores are
    always kept; only the quantity the search ranks by is discounted. At the
    default 0 the ranking score is the public score: a non-zero value makes the
    hold-out a fitness term, which the search then selects on until it is no
    longer held out."""
    holdout_veto: bool = True
    """Whether a candidate whose private score is below the seed's private
    score is kept from competing (`cascade.holdout_veto`). The comparison is
    `private < seed's private - margin`, the margin the hold-out's noise
    (`Cascade.holdout_margin`); with no noise estimate it is 0, the literal rule."""
    signature_digits: int = DEFAULT_SIGNATURE_DIGITS
    signature_ignore: tuple[str, ...] = DEFAULT_SIGNATURE_IGNORE
    """The behaviour signature: which KPIs it is built from and how precisely.
    See `evolvekit/evaluate/signature.py`."""
    kept_kpis: tuple[str, ...] = ()
    """Measures recorded on every run; never scored, gated, compared or shown
    to a model. A run that lacks one does not fail."""
    cache: bool = True
    """Keep every successful evaluator run under `work/cache/` and look an
    identical one up instead of running it again (`evaluate/cache.py`). Off for
    an evaluator whose answer to the same question is meant to change."""

    @property
    def ignored_kpis(self) -> tuple[str, ...]:
        """`signature_ignore` as it is applied (the behaviour signature, the
        twin rule, the seed run again): less the measures of a trade-off, in
        both spellings, which are never ignored -- a difference in a measure
        that is searched for is a difference in behaviour."""
        goals = {name for m in self.score.measures for name in (m.kpi, f"{m.kpi}_per_instance")}
        return tuple(name for name in self.signature_ignore if name not in goals)

    @property
    def required_kpis(self) -> tuple[str, ...]:
        """KPIs every command-stage run must report: the objective, every
        level's, every traded measure's and every gate's. A run that leaves one out has not been
        judged, so it fails -- a gate on a KPI nobody reports would otherwise
        pass everything, silently."""
        return tuple(
            dict.fromkeys(
                [
                    self.score.objective,
                    *(level.kpi for level in self.score.levels),
                    *(measure.kpi for measure in self.score.measures),
                    *(gate.kpi for gate in self.gates),
                ]
            )
        )

    @staticmethod
    def parse(raw: Any) -> "EvaluateConfig":
        data = _as_mapping(raw, "evaluate")
        if "signature_digits_stochastic" in data:
            raise ConfigError(REMOVED_SIGNATURE_DIGITS_STOCHASTIC)
        _reject_unknown(
            data,
            {
                "stages",
                "score",
                "penalties",
                "failure_score",
                "holdout_penalty",
                "holdout_veto",
                "signature_digits",
                "signature_ignore",
                "kept_kpis",
                "cache",
                "gates",
            },
            "evaluate",
        )
        raw_ignore = data.get("signature_ignore")
        signature_ignore = (
            DEFAULT_SIGNATURE_IGNORE
            if raw_ignore is None
            else tuple(
                _as_str(v, f"evaluate.signature_ignore[{i}]")
                for i, v in enumerate(_as_list(raw_ignore, "evaluate.signature_ignore"))
            )
        )
        holdout_penalty = _as_float(
            data.get("holdout_penalty", 0.0), "evaluate.holdout_penalty"
        )
        if holdout_penalty < 0:
            raise ConfigError(
                "evaluate.holdout_penalty: must be >= 0 (it only ever subtracts), "
                f"got {holdout_penalty}"
            )
        stages_raw = _as_list(
            _require(data, "stages", "evaluate"), "evaluate.stages"
        )
        if not stages_raw:
            raise ConfigError("evaluate.stages: at least one stage is required")
        score = ScoreConfig.parse(_require(data, "score", "evaluate"))
        # Levels compare plain means over instances: `normalize: baseline`
        # rewrites only the objective, and would put level 1 on a different
        # scale from the others. The measures of a trade-off likewise.
        default_normalize = "none" if score.levels or score.measures else "baseline"
        stages = tuple(
            StageConfig.parse(s, i, default_normalize=default_normalize) for i, s in enumerate(stages_raw)
        )
        if score.levels:
            _check_levels(score, stages, data)
        _check_measures(score, stages, data)
        ids = [s.id for s in stages]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ConfigError(f"evaluate.stages: duplicate stage id(s) {duplicates}")
        if stages[0].kind != "builtin-static":
            raise ConfigError(
                "evaluate.stages[0].kind: the first stage must be 'builtin-static' "
                "(it is the only stage allowed to hard-reject a candidate)"
            )
        if len(stages) > 1 and stages[0].promote != PromoteRule():
            raise ConfigError(
                "evaluate.stages[0].promote: the static stage has no score to rank "
                "by, so it must promote everything it does not reject; remove the "
                "`promote` key"
            )
        for i, stage in enumerate(stages):
            if stage.kind == "builtin-build" and i != 1:
                raise ConfigError(f"evaluate.stages[{i}].kind: builtin-build comes right after the static stage")
            if stage.kind == "builtin-build" and not any(s.kind == "command" for s in stages[i + 1:]):
                raise ConfigError(f"evaluate.stages[{i}]: a build stage needs a command stage after it")
        for i, stage in enumerate(stages[:-1]):
            if stage.private_inputs:
                raise ConfigError(
                    f"evaluate.stages[{i}].private_inputs: only the final stage "
                    "may declare a private hold-out"
                )
        for i, stage in enumerate(stages):
            if not stage.promote.adapt:
                continue
            # The screening controller compares this stage's ranking with the
            # next command stage's (`search/screening.py`): it needs one.
            if i == len(stages) - 1:
                raise ConfigError(
                    f"evaluate.stages[{i}].promote.adapt: the final stage promotes to no later stage, so "
                    "there is no ranking to check its screen against; set it on a screening stage before it"
                )
            if stages[i + 1].kind != "command":
                raise ConfigError(
                    f"evaluate.stages[{i}].promote.adapt: the next stage ({stages[i + 1].id}) is not a "
                    "command stage, so it gives no score to check this stage's ranking against"
                )
        penalties = tuple(
            PenaltyConfig.parse(p, i)
            for i, p in enumerate(
                _as_list(data.get("penalties"), "evaluate.penalties")
            )
        )
        gates = tuple(
            GateConfig.parse(g, i)
            for i, g in enumerate(_as_list(data.get("gates"), "evaluate.gates"))
        )
        kept_kpis = tuple(
            _as_str(v, f"evaluate.kept_kpis[{i}]")
            for i, v in enumerate(_as_list(data.get("kept_kpis"), "evaluate.kept_kpis"))
        )
        read = {
            score.objective,
            *score.weights,
            *(level.kpi for level in score.levels),
            *(measure.kpi for measure in score.measures),
            *(penalty.kpi for penalty in penalties),
            *(gate.kpi for gate in gates),
        }
        for i, name in enumerate(kept_kpis):
            if name in read:
                raise ConfigError(
                    f"evaluate.kept_kpis[{i}]: {name!r} is scored or gated; a kept measure is only "
                    "recorded, so leave it out of the list"
                )
            if reserved_kpi(name):
                raise ConfigError(
                    f"evaluate.kept_kpis[{i}]: {name!r} is a name evolvekit gives a meaning of its own; "
                    "leave it out of the list"
                )
        return EvaluateConfig(
            stages=stages,
            score=score,
            penalties=penalties,
            gates=gates,
            failure_score=_as_float(
                data.get("failure_score", -1000.0), "evaluate.failure_score"
            ),
            holdout_penalty=holdout_penalty,
            holdout_veto=_as_flag(data.get("holdout_veto", True), "evaluate.holdout_veto"),
            cache=_as_flag(data.get("cache", True), "evaluate.cache"),
            signature_digits=_as_int(
                data.get("signature_digits", DEFAULT_SIGNATURE_DIGITS),
                "evaluate.signature_digits",
                minimum=1,
            ),
            signature_ignore=signature_ignore,
            kept_kpis=tuple(dict.fromkeys(kept_kpis)),
        )


# --------------------------------------------------------------------------
# models
# --------------------------------------------------------------------------

PROVIDER_NAMES = ("azure", "openrouter", "claude-cli", "copilot-cli", "fake")


@dataclass(frozen=True)
class ModelConfig:
    """One routing slot (`small` or `strong`): backend, model id and prices."""

    role: str
    provider: str
    model: str
    price_in_per_mtok: float = 0.0
    price_out_per_mtok: float = 0.0
    max_tokens: int = 2048
    temperature: float = 1.0
    options: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def parse(raw: Any, role: str) -> "ModelConfig":
        path = f"models.{role}"
        data = _as_mapping(raw, path)
        known = {
            "provider",
            "model",
            "price_in_per_mtok",
            "price_out_per_mtok",
            "max_tokens",
            "temperature",
            "options",
        }
        _reject_unknown(data, known, path)
        provider = _as_str(_require(data, "provider", path), f"{path}.provider")
        if provider not in PROVIDER_NAMES:
            raise ConfigError(
                f"{path}.provider: must be one of {list(PROVIDER_NAMES)}, "
                f"got {provider!r}"
            )
        price_in = _as_float(
            data.get("price_in_per_mtok", 0.0), f"{path}.price_in_per_mtok"
        )
        price_out = _as_float(
            data.get("price_out_per_mtok", 0.0), f"{path}.price_out_per_mtok"
        )
        for name, value in (
            ("price_in_per_mtok", price_in),
            ("price_out_per_mtok", price_out),
        ):
            if value < 0:
                raise ConfigError(f"{path}.{name}: must be >= 0, got {value}")
        temperature = _as_float(data.get("temperature", 1.0), f"{path}.temperature")
        if not 0.0 <= temperature <= 2.0:
            raise ConfigError(
                f"{path}.temperature: must be within [0, 2], got {temperature}"
            )
        model = _require(data, "model", path)
        if provider in ("claude-cli", "copilot-cli") and isinstance(model, str) and not model.strip():
            model = ""
        else:
            model = _as_str(model, f"{path}.model")
        return ModelConfig(
            role=role,
            provider=provider,
            model=model,
            price_in_per_mtok=price_in,
            price_out_per_mtok=price_out,
            max_tokens=_as_int(
                data.get("max_tokens", 2048), f"{path}.max_tokens", minimum=1
            ),
            temperature=temperature,
            options=_as_mapping(data.get("options"), f"{path}.options"),
        )


@dataclass(frozen=True)
class ModelsConfig:
    small: ModelConfig
    strong: ModelConfig
    embed: ModelConfig | None = None
    """The optional third slot, used only by `search.novelty.near.method:
    embedding`. It is a full `ModelConfig` because the ledger prices an
    embedding call exactly the way it prices a completion: from the table.
    Only `price_in_per_mtok` is ever read -- embeddings emit no output tokens."""

    @staticmethod
    def parse(raw: Any) -> "ModelsConfig":
        data = _as_mapping(raw, "models")
        _reject_unknown(data, {"small", "strong", "embed"}, "models")
        embed = data.get("embed")
        return ModelsConfig(
            small=ModelConfig.parse(_require(data, "small", "models"), "small"),
            strong=ModelConfig.parse(_require(data, "strong", "models"), "strong"),
            embed=None if embed is None else ModelConfig.parse(embed, "embed"),
        )

    def by_role(self, role: str) -> ModelConfig:
        if role == "small":
            return self.small
        if role == "strong":
            return self.strong
        if role == "embed":
            if self.embed is None:
                raise ConfigError("models.embed: no embedding slot is configured")
            return self.embed
        raise ConfigError(f"unknown model role {role!r}")


# --------------------------------------------------------------------------
# budget / stop / search
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class BudgetConfig:
    max_usd: float = 1.0
    max_tokens: int = 1_000_000
    max_full_evals_per_day: int = 20
    # Consecutive backend failures (rate limit, session cap, outage) before the
    # run halts instead of breeding children into a dead provider.
    max_consecutive_provider_errors: int = 3
    max_hours: float | None = None
    """The run's active time across sessions (`evolvekit/stopping.py`): no
    generation is started that would not finish within it, and one still
    running when it is reached is stopped and finished on resume. Off by
    default."""

    @staticmethod
    def parse(raw: Any) -> "BudgetConfig":
        data = _as_mapping(raw, "budget")
        _reject_unknown(
            data,
            {
                "max_usd",
                "max_tokens",
                "max_full_evals_per_day",
                "max_consecutive_provider_errors",
                "max_hours",
            },
            "budget",
        )
        return BudgetConfig(
            max_hours=(
                None if data.get("max_hours") is None
                else _as_positive(data["max_hours"], "budget.max_hours")
            ),
            max_usd=_as_positive(data.get("max_usd", 1.0), "budget.max_usd"),
            max_tokens=_as_int(
                data.get("max_tokens", 1_000_000), "budget.max_tokens", minimum=1
            ),
            max_full_evals_per_day=_as_int(
                data.get("max_full_evals_per_day", 20),
                "budget.max_full_evals_per_day",
                minimum=1,
            ),
            max_consecutive_provider_errors=_as_int(
                data.get("max_consecutive_provider_errors", 3),
                "budget.max_consecutive_provider_errors",
                minimum=1,
            ),
        )


@dataclass(frozen=True)
class GainPerUsdRule:
    """`stop.min_gain_per_usd`: stop when the exchange rate goes bad.

    `threshold` is in score units per USD over a `window`-generation sliding
    window. Off unless the key is present -- there is no defensible default
    for "how much score is a dollar worth" on a problem the framework has
    never seen.
    """

    window: int
    threshold: float

    @staticmethod
    def parse(raw: Any) -> "GainPerUsdRule | None":
        if raw is None:
            return None
        path = "stop.min_gain_per_usd"
        data = _as_mapping(raw, path)
        if not data:
            return None
        _reject_unknown(data, {"window", "threshold"}, path)
        return GainPerUsdRule(
            window=_as_int(data.get("window", 3), f"{path}.window", minimum=1),
            threshold=_as_float(
                _require(data, "threshold", path), f"{path}.threshold"
            ),
        )


@dataclass(frozen=True)
class StopConfig:
    patience: int = 5
    epsilon: float | None = None
    """How far a generation's best must beat the run's best to count as an
    improvement. `None` (`null` or absent, the default) is automatic:
    `StopPolicy.epsilon_now`, half the noise of one finished candidate's score,
    with floors `1e-6` and `1e-9 * |best|`."""
    target: float | None = None
    min_big_steps: int = 0
    max_usd_since_improvement: float | None = None
    """Stop once this much has been spent since the archive-best last moved.
    `null` (the default) is off. Like `patience` but denominated in money,
    which is the unit the plateau actually costs."""
    min_gain_per_usd: GainPerUsdRule | None = None

    @property
    def economics_window(self) -> int:
        """The sliding window the economics series is computed over."""
        return self.min_gain_per_usd.window if self.min_gain_per_usd else 3

    @staticmethod
    def parse(raw: Any) -> "StopConfig":
        data = _as_mapping(raw, "stop")
        _reject_unknown(
            data,
            {
                "patience",
                "epsilon",
                "target",
                "min_big_steps",
                "max_usd_since_improvement",
                "min_gain_per_usd",
            },
            "stop",
        )
        epsilon = data.get("epsilon")
        if epsilon is not None:
            epsilon = _as_float(epsilon, "stop.epsilon")
        if epsilon is not None and epsilon < 0:
            raise ConfigError(f"stop.epsilon: must be >= 0, got {epsilon}")
        target = data.get("target")
        max_usd = data.get("max_usd_since_improvement")
        if max_usd is not None:
            max_usd = _as_positive(max_usd, "stop.max_usd_since_improvement")
        return StopConfig(
            patience=_as_int(data.get("patience", 5), "stop.patience", minimum=1),
            epsilon=epsilon,
            target=None if target is None else _as_float(target, "stop.target"),
            min_big_steps=_as_int(
                data.get("min_big_steps", 0), "stop.min_big_steps", minimum=0
            ),
            max_usd_since_improvement=max_usd,
            min_gain_per_usd=GainPerUsdRule.parse(data.get("min_gain_per_usd")),
        )


@dataclass(frozen=True)
class AdaptiveChildrenConfig:
    """`search.adaptive_children`: let the run decide how wide to search.

    Absent by default. When present, `search.children_per_generation` becomes
    the starting point and this becomes the rule that moves it -- up on
    stagnation, back down once the search is climbing again.
    """

    min: int
    max: int
    grow_after: int = 2
    shrink_after: int = 1

    @staticmethod
    def parse(raw: Any) -> "AdaptiveChildrenConfig | None":
        if raw is None:
            return None
        path = "search.adaptive_children"
        data = _as_mapping(raw, path)
        if not data:
            return None
        _reject_unknown(data, {"min", "max", "grow_after", "shrink_after"}, path)
        low = _as_int(_require(data, "min", path), f"{path}.min", minimum=1)
        high = _as_int(_require(data, "max", path), f"{path}.max", minimum=1)
        if high < low:
            raise ConfigError(f"{path}: max must be >= min, got {high} < {low}")
        return AdaptiveChildrenConfig(
            min=low,
            max=high,
            grow_after=_as_int(
                data.get("grow_after", 2), f"{path}.grow_after", minimum=1
            ),
            shrink_after=_as_int(
                data.get("shrink_after", 1), f"{path}.shrink_after", minimum=1
            ),
        )


NEAR_METHODS = ("local", "embedding", "off")


@dataclass(frozen=True)
class NearDuplicateConfig:
    """The similarity gate between the exact structure hash and the evaluator.

    `local` needs nothing and costs nothing. `embedding` needs a `models.embed`
    slot on a backend that has an embeddings API, and bills every call.
    """

    method: str = "local"
    threshold: float = 0.97
    model: str = ""
    """Embedding model. Empty means "whatever `models.embed.model` says",
    which is the normal case; set it only to use a different model from the
    one the slot names."""

    @property
    def enabled(self) -> bool:
        return self.method != "off"

    @staticmethod
    def parse(raw: Any) -> "NearDuplicateConfig":
        path = "search.novelty.near"
        data = _as_mapping(raw, path)
        _reject_unknown(data, {"method", "threshold", "model"}, path)
        method = _as_str(data.get("method", "local"), f"{path}.method")
        if method not in NEAR_METHODS:
            raise ConfigError(
                f"{path}.method: must be one of {list(NEAR_METHODS)}, got {method!r}"
            )
        threshold = _as_float(data.get("threshold", 0.97), f"{path}.threshold")
        if not 0.0 <= threshold <= 1.0:
            raise ConfigError(
                f"{path}.threshold: must be within [0, 1], got {threshold}"
            )
        return NearDuplicateConfig(
            method=method,
            threshold=threshold,
            model=str(data.get("model", "") or ""),
        )


BEHAVIOURAL_MODES = ("on", "off", "auto")


@dataclass(frozen=True)
class NoveltyConfig:
    """Everything under `search.novelty`. Today that is the near-duplicate gate
    and the behavioural-duplicate switch."""

    near: NearDuplicateConfig = field(default_factory=NearDuplicateConfig)
    behavioural: str = "on"
    """`on` (default): every command stage is fingerprinted and checked against
    every prior signature at that stage (by the run's noise on a stage that
    is not repeatable and has an estimate, `evaluate/signature.py`). `off`:
    skip the fingerprinting and the check entirely. `auto`: do not check a
    stochastic stage (`seeds > 1`) while it says nothing a twin could be
    judged by -- its noise is still 0 and it is not known to be repeatable
    (the seed run again says so). What such a stage did is still kept, so
    the seed is a twin target once the check starts. A deterministic stage
    is checked either way."""

    @staticmethod
    def parse(raw: Any) -> "NoveltyConfig":
        data = _as_mapping(raw, "search.novelty")
        _reject_unknown(data, {"near", "behavioural"}, "search.novelty")
        behavioural = _as_str(
            data.get("behavioural", "on"), "search.novelty.behavioural"
        )
        if behavioural not in BEHAVIOURAL_MODES:
            raise ConfigError(
                "search.novelty.behavioural: must be one of "
                f"{list(BEHAVIOURAL_MODES)}, got {behavioural!r}"
            )
        return NoveltyConfig(
            near=NearDuplicateConfig.parse(data.get("near")),
            behavioural=behavioural,
        )


KNOWN_OPERATORS = (
    "diff", "rewrite", "crossover", "param_lhs", "param_local", "param_cross", "param_tpe", "agent_patch",
)
TYPED_SPACE_OPERATORS = frozenset({"param_local", "param_cross", "param_tpe"})
"""Operators that are arithmetic on a declared `problem.parameters` space."""

MODEL_FREE_OPERATORS = frozenset({"param_lhs"}) | TYPED_SPACE_OPERATORS
"""Operators that never call a model. A search made only of these needs no
provider, no key and no `models` section -- and must never reach for one."""


@dataclass(frozen=True)
class DescriptorConfig:
    """One axis of the MAP-Elites grid: a KPI or a parameter, a bin count and a range.

    `range: auto` (or an omitted range) lets the archive bin a KPI axis by the
    quantiles of the values it has seen, re-binning what it already holds when
    its members double. Any KPI the evaluator emits works; `complexity` is
    emitted by the static stage for free. A `param` axis (`{param: name}`)
    names a declared `problem.parameters` entry instead: its range is known, so
    it is fixed equal-width bins over the parameter's unit scale `[0, 1]`.
    """

    kpi: str = ""
    bins: int = 4
    lo: float | None = None
    hi: float | None = None
    param: str | None = None

    @property
    def auto(self) -> bool:
        return self.lo is None or self.hi is None

    @property
    def name(self) -> str:
        """What the axis is called: the parameter's name, else the KPI's."""
        return self.param if self.param is not None else self.kpi

    @staticmethod
    def parse(raw: Any, index: int) -> "DescriptorConfig":
        path = f"search.archive.descriptors[{index}]"
        data = _as_mapping(raw, path)
        _reject_unknown(data, {"kpi", "param", "bins", "range"}, path)
        bins = _as_int(data.get("bins", 4), f"{path}.bins", minimum=1)
        if ("kpi" in data) == ("param" in data):
            raise ConfigError(
                f"{path}: give one of `kpi` or `param` -- a KPI the evaluator emits, "
                "or the name of one of problem.parameters"
            )
        if "param" in data:
            if data.get("range", "auto") not in (None, "auto"):
                raise ConfigError(
                    f"{path}.range: a parameter axis spans the parameter's range; leave `range` out"
                )
            return DescriptorConfig(
                bins=bins, lo=0.0, hi=1.0, param=_as_str(data["param"], f"{path}.param")
            )
        raw_range = data.get("range", "auto")
        lo = hi = None
        if raw_range not in (None, "auto"):
            bounds = _as_list(raw_range, f"{path}.range")
            if len(bounds) != 2:
                raise ConfigError(
                    f"{path}.range: expected [lo, hi] or 'auto', got {raw_range!r}"
                )
            lo = _as_float(bounds[0], f"{path}.range[0]")
            hi = _as_float(bounds[1], f"{path}.range[1]")
            if not lo < hi:
                raise ConfigError(f"{path}.range: must satisfy lo < hi, got {bounds}")
        return DescriptorConfig(
            kpi=_as_str(_require(data, "kpi", path), f"{path}.kpi"),
            bins=bins,
            lo=lo,
            hi=hi,
        )


DEFAULT_DESCRIPTORS = (DescriptorConfig(kpi="complexity", bins=4),)


@dataclass(frozen=True)
class ArchiveConfig:
    """The MAP-Elites grid: descriptor axes plus a global top-k."""

    descriptors: tuple[DescriptorConfig, ...] = DEFAULT_DESCRIPTORS
    top_k: int = 20
    descriptors_given: bool = False
    """`search.archive.descriptors` was written in the config. When it was not
    and the config declares `problem.parameters`, the root parse replaces the
    default with the first two parameters (`_default_parameter_axes`)."""

    @staticmethod
    def parse(raw: Any) -> "ArchiveConfig":
        data = _as_mapping(raw, "search.archive")
        _reject_unknown(data, {"descriptors", "top_k"}, "search.archive")
        raw_descriptors = _as_list(
            data.get("descriptors"), "search.archive.descriptors"
        )
        given = tuple(DescriptorConfig.parse(d, i) for i, d in enumerate(raw_descriptors))
        descriptors = given or DEFAULT_DESCRIPTORS
        names = [d.name for d in descriptors]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise ConfigError(
                f"search.archive.descriptors: duplicate kpi(s) or parameter(s) {duplicates}: "
                "every axis needs a name of its own"
            )
        return ArchiveConfig(
            descriptors=descriptors,
            top_k=_as_int(data.get("top_k", 20), "search.archive.top_k", minimum=1),
            descriptors_given=bool(given),
        )


PARAMETER_AXES = 2
"""A tuning run's default grid: its first two declared parameters, 4 bins each."""


def _default_parameter_axes(config: "Config") -> "Config":
    """`search.archive.descriptors` against `problem.parameters` and `evaluate.kept_kpis`.

    Given: every `param` axis must name a declared parameter. Not given, with a
    declared space: the first two parameters (one when there is one), 4 fixed
    bins each over the unit scale. A tuning candidate's `complexity` is the
    size of a generated block whose shape never changes, so the default axis
    would put every candidate in one cell.
    """
    archive = config.search.archive
    space = config.problem.parameters
    if archive.descriptors_given:
        for index, axis in enumerate(archive.descriptors):
            if axis.param is None:
                if axis.kpi in config.evaluate.kept_kpis:
                    raise ConfigError(
                        f"search.archive.descriptors[{index}].kpi: {axis.kpi!r} is in evaluate.kept_kpis; "
                        "a kept measure is only recorded, so it cannot shape the search"
                    )
                continue
            path = f"search.archive.descriptors[{index}].param"
            if space is None:
                raise ConfigError(
                    f"{path}: names a parameter, and this config declares no problem.parameters"
                )
            if axis.param not in space.names:
                raise ConfigError(
                    f"{path}: {axis.param!r} is not a parameter; the parameters are {space.names}"
                )
        return config
    if space is None:
        return config
    axes = tuple(
        DescriptorConfig(bins=4, lo=0.0, hi=1.0, param=name) for name in space.names[:PARAMETER_AXES]
    )
    return replace(config, search=replace(config.search, archive=replace(archive, descriptors=axes)))


@dataclass(frozen=True)
class SearchConfig:
    children_per_generation: int = 4
    generations: int = 10
    big_step_every: int = 5
    seed: int = 0
    operators: dict[str, float] = field(
        default_factory=lambda: {"diff": 0.6, "rewrite": 0.4}
    )
    archive: ArchiveConfig = field(default_factory=ArchiveConfig)
    parents_per_generation: int = 0
    """0 means "one sampled parent per child"."""
    inspirations: int = 2
    scratchpad_every: int = 5
    novelty_retry: bool = True
    novelty: NoveltyConfig = field(default_factory=NoveltyConfig)
    adaptive_children: AdaptiveChildrenConfig | None = None
    reevaluate_best_every: int = 0
    """Every N rounds the archive's best runs once more at the final stage on a
    fresh seed, and its runs are pooled (`leaderboard.read_rows`); 0 is off."""
    spread_rounds: int = 0
    """The first N rounds are a spread over the whole box: every child takes
    the next row of the run's Latin hypercube (`param_lhs`), whatever the
    operator shares say. 0 is off. Only on a space that can be spread over
    (`problem.parameters`, or a `# PARAMS` block)."""
    selection_temperature: float = 1.0
    """tau in the archive's parent weight `sigmoid(z(fitness) / tau) / (1 + c)`:
    below 1 the fitter elites are drawn harder, above 1 softer; > 0."""

    @property
    def llm_operators(self) -> list[str]:
        """The operators with a share that call a model, by name."""
        return sorted(
            name
            for name, share in self.operators.items()
            if share > 0 and name not in MODEL_FREE_OPERATORS
        )

    @property
    def uses_llm(self) -> bool:
        """False for a run made only of model-free operators. Such a run plans
        no big steps, refreshes no scratchpad and needs no `models`: all three
        are model calls, whatever the operator shares say."""
        return bool(self.llm_operators)

    @property
    def takes_big_steps(self) -> bool:
        """A big step *is* a call to the strong model, so there are none in a
        run without one, and none when `big_step_every` is 0 -- scheduled or on
        a plateau. `stop.min_big_steps` is then not waited for either."""
        return self.uses_llm and self.big_step_every > 0

    def parents_wanted(self, children: int) -> int:
        return self.parents_per_generation or children

    @staticmethod
    def parse(raw: Any) -> "SearchConfig":
        data = _as_mapping(raw, "search")
        known = {
            "children_per_generation",
            "generations",
            "big_step_every",
            "seed",
            "operators",
            "archive",
            "parents_per_generation",
            "inspirations",
            "scratchpad_every",
            "novelty_retry",
            "novelty",
            "adaptive_children",
            "reevaluate_best_every",
            "selection_temperature",
            "spread_rounds",
        }
        if "parent_top_k" in data:
            raise ConfigError(
                "search.parent_top_k: removed -- it never did anything; "
                "the elites a parent is drawn from are search.archive.top_k"
            )
        _reject_unknown(data, known, "search")
        ops_raw = _as_mapping(data.get("operators"), "search.operators")
        operators = {
            _as_str(k, "search.operators key"): _as_float(v, f"search.operators.{k}")
            for k, v in ops_raw.items()
        }
        if not operators:
            operators = {"diff": 0.6, "rewrite": 0.4}
        unknown_ops = sorted(set(operators) - set(KNOWN_OPERATORS))
        if unknown_ops:
            raise ConfigError(
                f"search.operators: unknown operator(s) {unknown_ops}; "
                f"known operators are {list(KNOWN_OPERATORS)}"
            )
        if any(v < 0 for v in operators.values()):
            raise ConfigError("search.operators: shares must be >= 0")
        if sum(operators.values()) <= 0:
            raise ConfigError(
                "search.operators: at least one operator must have a share > 0"
            )
        temperature = _as_float(data.get("selection_temperature", 1.0), "search.selection_temperature")
        if not 0.0 < temperature < float("inf"):
            raise ConfigError(f"search.selection_temperature: must be a finite number > 0, got {temperature:g}")
        return SearchConfig(
            children_per_generation=_as_int(
                data.get("children_per_generation", 4),
                "search.children_per_generation",
                minimum=1,
            ),
            generations=_as_int(
                data.get("generations", 10), "search.generations", minimum=1
            ),
            big_step_every=_as_int(
                data.get("big_step_every", 5), "search.big_step_every", minimum=0
            ),
            seed=_as_int(data.get("seed", 0), "search.seed"),
            spread_rounds=_as_int(data.get("spread_rounds", 0), "search.spread_rounds", minimum=0),
            operators=operators,
            archive=ArchiveConfig.parse(data.get("archive")),
            parents_per_generation=_as_int(
                data.get("parents_per_generation", 0),
                "search.parents_per_generation",
                minimum=0,
            ),
            inspirations=_as_int(
                data.get("inspirations", 2), "search.inspirations", minimum=0
            ),
            scratchpad_every=_as_int(
                data.get("scratchpad_every", 5), "search.scratchpad_every", minimum=0
            ),
            novelty_retry=bool(data.get("novelty_retry", True)),
            novelty=NoveltyConfig.parse(data.get("novelty")),
            adaptive_children=AdaptiveChildrenConfig.parse(
                data.get("adaptive_children")
            ),
            reevaluate_best_every=_as_int(
                data.get("reevaluate_best_every", 0), "search.reevaluate_best_every", minimum=0
            ),
            selection_temperature=temperature,
        )


# --------------------------------------------------------------------------
# root
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Config:
    problem: ProblemConfig
    evaluate: EvaluateConfig
    models: ModelsConfig | None
    """`None` only when `search.uses_llm` is false: see `_parse_models`."""
    budget: BudgetConfig
    stop: StopConfig
    search: SearchConfig
    base_dir: Path
    source: Path | None = None

    @property
    def final_stage(self) -> StageConfig:
        return self.evaluate.stages[-1]


def build_config(raw: Any, *, base_dir: Path, source: Path | None = None) -> Config:
    """Validate an already-parsed YAML document. Split out so tests can skip I/O."""
    data = _as_mapping(raw, "<root>")
    if not data:
        raise ConfigError("<root>: config is empty")
    _reject_unknown(
        data,
        {"extends", "problem", "evaluate", "models", "budget", "stop", "search"},
        "<root>",
    )
    data = {k: v for k, v in data.items() if k != "extends"}
    search = SearchConfig.parse(data.get("search"))
    config = Config(
        problem=ProblemConfig.parse(_require(data, "problem", "<root>"), base_dir),
        evaluate=EvaluateConfig.parse(_require(data, "evaluate", "<root>")),
        models=_parse_models(data.get("models"), search),
        budget=BudgetConfig.parse(data.get("budget")),
        stop=StopConfig.parse(data.get("stop")),
        search=search,
        base_dir=base_dir,
        source=source,
    )
    _check_one_score_keys(config)
    config = _tree_rules(config)
    config = _default_parameter_axes(config)
    _check_embedding_route(config)
    _check_parameter_placeholders(config)
    _check_typed_operators(config)
    _check_reevaluation(config)
    if config.evaluate.score.levels and config.stop.target is not None:
        raise ConfigError(
            "stop.target: cannot be combined with evaluate.score.levels -- the combined score "
            "counts steps between levels, not a quantity a target could be stated in"
        )
    return _expand_instance_patterns(config)


def _tree_rules(config: Config) -> Config:
    """What a tree problem changes about the rest of a config.

    The similarity gate (`search.novelty.near`) compares code structure, and a
    candidate's block is a diff: it is switched off rather than refused, so a
    config written with the default (`local`) still loads. A build makes the
    driver evaluate one candidate at a time, so `top_k_per_generation` would
    rank a round of one and promote everyone: refused. A `builtin-build` stage
    runs that build, under its timeout; without a build it has nothing to run.
    The AI operators on a tree are `diff` and `agent_patch` (decision 37):
    `rewrite`, `crossover`, `big_step` and scheduled big steps are refused, and
    `agent_patch` (a coding agent editing the tree) is refused without one,
    and with a copilot-cli strong model (not verified against a real CLI yet).
    """
    tree = config.problem.tree
    for index, stage in enumerate(config.evaluate.stages):
        if stage.kind == "builtin-build" and (tree is None or not tree.build):
            raise ConfigError(
                f"evaluate.stages[{index}]: a builtin-build stage runs problem.tree.build, and the problem gives none"
            )
    if tree is None:
        if config.search.operators.get("agent_patch", 0) > 0:
            raise ConfigError(
                "search.operators.agent_patch: agent_patch changes a source tree, and this problem has none "
                "(problem.tree)"
            )
        return config
    for name in ("crossover", "rewrite"):
        if config.search.operators.get(name, 0) > 0:
            raise ConfigError(
                f"search.operators.{name}: does not work on a source tree (problem.tree); "
                "a code study's AI operator is diff -- give it this share"
            )
    if (config.search.operators.get("agent_patch", 0) > 0 and config.models is not None
            and config.models.strong.provider == "copilot-cli"):
        # Its `act` argv has never run against a real Copilot CLI, and it has no git deny rules.
        raise ConfigError(
            "search.operators.agent_patch: agent_patch with copilot-cli is not verified yet; "
            "use claude-cli for it, or the diff operator"
        )
    if config.search.takes_big_steps:
        raise ConfigError(
            "search.big_step_every: big steps do not work on a source tree (problem.tree); set it to 0"
        )
    if tree.build:
        listed = config.evaluate.stages
        if len(listed) < 2 or listed[1].kind != "builtin-build":
            # Else the search would never build, and the trees' code would not be what runs.
            raise ConfigError('`problem.tree.build` needs `{"kind": "builtin-build"}` at `evaluate.stages[1]`')
        stages = tuple(replace(stage, timeout=tree.build_timeout_s) if stage.kind == "builtin-build" else stage
                       for stage in config.evaluate.stages)
        config = replace(config, evaluate=replace(config.evaluate, stages=stages))
        for index, stage in enumerate(config.evaluate.stages):
            if stage.promote.adapt:
                raise ConfigError(
                    f"evaluate.stages[{index}].promote.adapt: cannot be used with `problem.tree.build`: "
                    "candidates are built one at a time, so a round's top k is of one and there is no "
                    "screen to adapt; remove `adapt`"
                )
            if stage.promote.top_k_per_generation is not None:
                raise ConfigError(
                    f"evaluate.stages[{index}]: `promote.top_k_per_generation` cannot be used with "
                    "`problem.tree.build`: candidates are built one at a time. Use "
                    "`promote.archive_percentile` instead"
                )
    novelty = config.search.novelty
    if novelty.near.method == "off":
        return config
    near = replace(novelty.near, method="off")
    return replace(config, search=replace(config.search, novelty=replace(novelty, near=near)))


def _expand_instance_patterns(config: Config) -> Config:
    """`data/*.vrp` means the files that are there; say so now if there are none.

    Only an entry with a wildcard is looked up. Anything else is handed to the
    command as written, because an instance need not be a file: a benchmark
    name the solver resolves itself is as good.
    """

    def expand(entries: tuple[str, ...], path: str) -> tuple[str, ...]:
        expanded: list[str] = []
        for index, entry in enumerate(entries):
            if not any(ch in entry for ch in "*?["):
                expanded.append(entry)
                continue
            matches = sorted(
                p.relative_to(config.base_dir).as_posix() for p in config.base_dir.glob(entry)
            )
            if not matches:
                raise ConfigError(
                    f"{path}[{index}]: the pattern {entry!r} matches no file under "
                    f"{config.base_dir}"
                )
            expanded.extend(matches)
        duplicates = sorted({e for e in expanded if expanded.count(e) > 1})
        if duplicates:
            raise ConfigError(f"{path}: lists {duplicates[0]!r} more than once")
        return tuple(expanded)

    stages = tuple(
        replace(
            stage,
            instances=expand(stage.instances, f"evaluate.stages[{i}].instances"),
            private_instances=expand(
                stage.private_instances, f"evaluate.stages[{i}].private_instances"
            ),
        )
        if stage.fans_out
        else stage
        for i, stage in enumerate(config.evaluate.stages)
    )
    return replace(config, evaluate=replace(config.evaluate, stages=stages))


PARAMETER_PLACEHOLDERS = ("{params}", "{params_json}")


def _check_typed_operators(config: Config) -> None:
    if config.problem.parameters is not None:
        return
    for name in sorted(TYPED_SPACE_OPERATORS):
        if config.search.operators.get(name, 0) > 0:
            raise ConfigError(
                f"search.operators.{name}: works on a declared parameter space, and this "
                "config declares none. Add `problem.parameters` (name, type, range, default "
                "of what may be tuned), or use `param_lhs` with a `# PARAMS:` line"
            )


def _check_reevaluation(config: Config) -> None:
    """`search.reevaluate_best_every` runs the best again on a fresh seed: the
    final stage has to be a command that takes one. Not on a source tree: the
    best's tree is gone by then, and a build would have to run again."""
    if config.search.reevaluate_best_every <= 0:
        return
    final = config.final_stage
    if final.kind != "command" or "{seed}" not in final.command:
        raise ConfigError(
            "search.reevaluate_best_every: runs the best again at the final stage on a fresh seed, so the "
            f"final stage ({final.id!r}) has to be a command with a {{seed}} placeholder; add {{seed}} to "
            "its command or set reevaluate_best_every: 0"
        )
    if config.problem.tree is not None:
        raise ConfigError(
            "search.reevaluate_best_every: does not work on a source tree (problem.tree) yet; set it to 0"
        )


def _check_parameter_placeholders(config: Config) -> None:
    """A stage command and `problem.parameters` have to know about each other.

    Both halves are mistakes that would otherwise cost a run: a command with
    `{params}` and no declared space has nothing to substitute, and a declared
    space that no command mentions means every candidate runs the same solver
    configuration and the search optimises noise.
    """
    declared = config.problem.parameters is not None
    tree = config.problem.tree
    for index, stage in enumerate(config.evaluate.stages):
        if stage.kind != "command":
            continue
        path = f"evaluate.stages[{index}].command"
        uses = [p for p in PARAMETER_PLACEHOLDERS if p in stage.command]
        if uses and not declared:
            raise ConfigError(
                f"{path}: uses {uses[0]} but `problem.parameters` declares no "
                "parameters to substitute"
            )
        if tree is not None:
            # `{candidate}` is the candidate's tree, `{app}` the program inside it.
            # With a build, the tree is installed where the command finds it.
            if "{app}" in stage.command and not tree.app:
                raise ConfigError(f"{path}: uses {{app}} but problem.tree.app names no program")
            if not tree.build and "{candidate}" not in stage.command and "{app}" not in stage.command:
                raise ConfigError(
                    f"{path}: must contain the {{candidate}} placeholder (the candidate's tree) or "
                    "{app} (the program inside it, problem.tree.app)"
                )
            continue
        if not declared and "{candidate}" not in stage.command:
            raise ConfigError(f"{path}: must contain the {{candidate}} placeholder")
        if declared and not uses and "{candidate}" not in stage.command:
            raise ConfigError(
                f"{path}: never receives the configuration. Add {{params}} (expands to "
                "`--flag value` pairs), {params_json} (the path of a JSON file with the "
                "values) or {candidate} (the generated Python module)"
            )
        embedded = embedded_params(stage.command)
        if embedded is not None:
            raise ConfigError(f"{path}: {embedded}")


def embedded_params(command: str) -> str | None:
    """What is wrong with a `{params}` that is part of a larger argument, or `None`.

    `{params}` expands to *several* arguments, one `--flag value` pair per
    parameter. Inside a larger one (`--opts={params}`, `"x {params}"`) it could
    only be pasted in as one string with spaces in it, which no option parser
    reads as the configuration. Shared with `build_argv`, so the command line
    and the config check cannot disagree about what a token is.
    """
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return None  # an unbalanced quote: `build_argv` says so on the first run
    for token in tokens:
        if "{params}" in token and token != "{params}":
            return (
                f"{{params}} must be an argument of its own, and here it is part of {token!r}. "
                "It expands to several arguments (`--flag value` pairs) that cannot be pasted "
                "into one; write it as a separate word, or use {params_json} -- the path of a "
                "JSON file with the values -- for a program that takes its configuration as "
                "one argument"
            )
    return None


def _parse_models(raw: Any, search: SearchConfig) -> ModelsConfig | None:
    """`models` is required exactly when something will call one."""
    if raw is not None:
        return ModelsConfig.parse(raw)
    if not search.uses_llm:
        return None
    raise ConfigError(
        f"<root>.models: required, because search.operators gives a share to "
        f"{search.llm_operators}, which call a model. For a run that calls none, "
        "give a share only to `param_lhs` (a share of 0 switches an inherited "
        "operator off); such a run needs no `models` section at all"
    )


def _check_embedding_route(config: Config) -> None:
    """Reject an embedding novelty gate that cannot possibly work.

    Both failures here would otherwise surface as an exception from inside the
    search loop, after the seed had been evaluated and the first children paid
    for. A config error costs nothing.

    A config without a `models` section at all -- a run of model-free
    operators -- is the first case, not an exception to it: it used to be let
    through and died in `Driver()` on `None.by_role`.
    """
    near = config.search.novelty.near
    if near.method != "embedding":
        return
    if config.models is None:
        raise ConfigError(
            "search.novelty.near.method: 'embedding' calls an embedding model, and this "
            "config has no `models` section. Add a models.embed slot naming a backend "
            "with an embeddings API, or set the method to 'local' (costs nothing) or "
            "'off'"
        )
    slot = config.models.embed
    if slot is None:
        raise ConfigError(
            "search.novelty.near.method: 'embedding' requires a models.embed "
            "slot naming a backend with an embeddings API"
        )
    if slot.provider in ("claude-cli", "copilot-cli"):
        raise ConfigError(
            f"models.embed.provider: {slot.provider!r} has no embeddings API; use "
            "'azure' or 'openrouter', or set search.novelty.near.method to "
            "'local'"
        )


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML: {exc}") from exc
    return _as_mapping(raw, "<root>")


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """`override` on top of `base`. Two mappings merge key by key; anything
    else replaces outright -- including a `null`, which is how a child config
    clears an inherited mapping (`options: null`)."""
    merged = dict(base)
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = deep_merge(current, value)
        else:
            merged[key] = value
    return merged


def _resolve_document(path: Path, seen: tuple[Path, ...] = ()) -> dict[str, Any]:
    """Read one config file and fold it onto whatever it `extends`.

    A variant config (a real-provider run of an example, say) should differ
    from its base in the handful of keys it actually changes, not by being a
    copy that drifts. `extends` is a path relative to the file that declares
    it; every other relative path -- `problem.skeleton`, a stage command's cwd
    -- still resolves against the file that was *loaded*, so a base and its
    variant belong in the same directory.
    """
    if path in seen:
        chain = " -> ".join(p.name for p in (*seen, path))
        raise ConfigError(f"extends: circular chain {chain}")
    data = _read_yaml(path)
    parent = data.get("extends")
    if parent is None:
        return data
    parent_path = (path.parent / _as_str(parent, "extends")).resolve()
    if not parent_path.is_file():
        raise ConfigError(f"extends: no such file: {parent_path}")
    return deep_merge(_resolve_document(parent_path, (*seen, path)), data)


def load_config(path: str | Path) -> Config:
    """Read `path` (and anything it `extends`) and return a validated `Config`."""
    config_path = Path(path).resolve()
    raw = _resolve_document(config_path)
    return build_config(raw, base_dir=config_path.parent, source=config_path)
