"""A finished run of a study, read again under another goal: `evolvekit study
rerank`.

It runs nothing and changes nothing the search wrote. `parse_goal` reads the
goal file, `pool` the run's own files (`runs.jsonl` with its re-evaluations,
`events.jsonl`, `work/noise.json`, the compiled `evolvekit.yaml` and the study
the run was started with), and `rerank` hands both to `evaluate/tradeoff.py`
and writes its document as `runs/<id>/tradeoff.<goal file>.json`.

A goal file says, in YAML, a `goal` with one of

    measures: [{kpi, direction, at_worst}, ...]       1 to 3, with an optional
    balance: {kpi: weight, ...}
    levels: [{kpi, direction, equal_within}, ...]     1 to 4, as in study.yaml

and, when the limits are other than the study's, `guardrails` as in
study.yaml (`[]`: none). Every `kpi` is a measure of the study or its harness.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import fmean
from typing import Any, Iterable, Mapping, Sequence

import yaml

from evolvekit.candidate import SEED_OPERATOR
from evolvekit.config import MAX_LEVELS, ConfigError, StageConfig, load_config, reserved_kpi
from evolvekit.evaluate import tradeoff
from evolvekit.evaluate.noise import NOISE_FILE, Noise
from evolvekit.evaluate.tradeoff import Goal, Level, Measure, MeasureNoise, Row, Start
from evolvekit.events import read_events
from evolvekit.harness import HarnessError
from evolvekit.harness.compile import CONFIG
from evolvekit.harness.execute import BAKEOFF, JOB, is_per_group, run_study_of, study_harness
from evolvekit.harness.manifest import Harness
from evolvekit.harness.study import Guardrail, Study, parse_within, resolve_kpi
from evolvekit.leaderboard import read_rows
from evolvekit.ledger import _atomic_write, read_jsonl

__all__ = ["CANNOT", "Pool", "measures_of", "parse_goal", "pool", "rerank", "words"]

NO_START = "the starting point has no full-case results in this run, so nothing can be compared with it"
BREAKS = "breaks a limit"
"""What a combination the search kept out is said to do when its runs do not say where."""
CANNOT = (
    "A re-rank reorders what the search found under its own goal; it runs nothing.",
    "Combinations that only reached the quick look have no full-case results and cannot be on the curve.",
    "A combination picked here needs a final check of its own, which counts as one of the study's three picks: "
    "the held-back cases are the same.",
)
"""What a re-rank cannot do, under the command's output."""


# ---------------------------------------------------------------------------
# the goal file
# ---------------------------------------------------------------------------


def _mapping(value: Any, path: str) -> Mapping[Any, Any]:
    if not isinstance(value, Mapping):
        raise HarnessError(f"{path}: expected a mapping, got {value!r}")
    return value


def _keys(data: Mapping[Any, Any], known: Sequence[str], path: str) -> None:
    for key in data:
        if key not in known:
            raise HarnessError(f"{path}: unknown key {str(key)!r}; known keys are {', '.join(known)}")


def _listed(value: Any, path: str, what: str, most: int | None = None) -> list[Any]:
    if not isinstance(value, list) or (most is not None and not 1 <= len(value) <= most):
        raise HarnessError(f"{path}: expected a list of {what}, got {value!r}")
    return value


def _amount(value: Any, path: str) -> float:
    number = _finite(value)
    if number is None:
        raise HarnessError(f"{path}: expected a number, got {value!r}")
    return number


def _within(value: Any, path: str) -> tuple[float, bool] | None:
    try:
        found = parse_within(value)
        if found is not None and not math.isfinite(found[0]):
            raise ValueError(f"expected a finite number, got {value!r}")
    except (ValueError, OverflowError) as exc:
        raise HarnessError(f"{path}: {exc}") from None
    return found


def measures_of(study: Study, harness: Harness) -> dict[str, Measure]:
    """Every measure a run of `study` records, by name, with how it is read:
    the study's own, then the harness's others (the names a runner keeps for
    itself are none: `config.reserved_kpi`)."""
    found: dict[str, Measure] = {}
    for name in study.kpis:
        try:
            said = resolve_kpi(study, harness, name)
        except KeyError:
            raise HarnessError(f"kpis.{name}: the harness has no such measure any more") from None
        found[name] = Measure(name, said["direction"], said["says"], said["unit"], bool(said["positive"]))
    for name, kpi in harness.kpis.items():
        if name not in found and not reserved_kpi(name):
            found[name] = Measure(name, kpi.direction, kpi.label, kpi.unit, kpi.positive)
    return found


def _changes_with_data(study: Study, harness: Harness, name: str) -> bool:
    """Whether a data change of the study moves what `name` is measured with."""
    own = study.kpis.get(name)
    kpi = harness.kpis.get(name) if own is None or own.kind == "harness" else None
    return bool(study.data) and kpi is not None and kpi.changes_with_levers


def parse_goal(raw: Mapping, study: Study, harness: Harness) -> tuple[Goal, list[Guardrail] | None]:
    """The goal of a goal file (the module says what it can hold) and its
    limits, None when it names none: then the study's are in force. A
    `HarnessError` in a sentence that names the key."""
    _keys(raw, ("goal", "guardrails"), "goal file")
    if raw.get("goal") is None:
        raise HarnessError("goal: say what to rank by, with measures or with levels")
    spec = _mapping(raw["goal"], "goal")
    _keys(spec, ("measures", "levels", "balance"), "goal")
    if ("measures" in spec) == ("levels" in spec):
        raise HarnessError("goal: give either measures or levels, one of them")
    known = measures_of(study, harness)

    def measure(entry: Mapping[Any, Any], path: str) -> Measure:
        name = entry.get("kpi")
        if not isinstance(name, str) or not name:
            raise HarnessError(f"{path}.kpi: name a measure, got {name!r}")
        if name not in known:
            raise HarnessError(
                f"{path}.kpi: {name!r} is not a measure of the study or of its harness; they have {', '.join(known)}")
        return known[name]

    def entries(key: str, most: int, also: str) -> list[tuple[Measure, tuple[float, bool] | None]]:
        found: list[tuple[Measure, tuple[float, bool] | None]] = []
        for index, entry in enumerate(_listed(spec[key], f"goal.{key}", f"1 to {most} {key}", most)):
            path = f"goal.{key}[{index}]"
            entry = _mapping(entry, path)
            _keys(entry, ("kpi", "direction", also), path)
            m = measure(entry, path)
            if any(m.kpi == other.kpi for other, _ in found):
                raise HarnessError(f"{path}.kpi: {m.kpi} is named twice")
            if _changes_with_data(study, harness, m.kpi):
                raise HarnessError(
                    f"{path}.kpi: {m.says} changes with the data changes this study tries, so a gain in it may only mean "
                    "that the application saw different data; take a measure of the untouched request")
            if entry.get("direction") not in ("lower", "higher"):
                raise HarnessError(f"{path}.direction: must be 'lower' or 'higher', got {entry.get('direction')!r}")
            within = _within(entry.get(also), f"{path}.{also}")
            found.append((Measure(m.kpi, entry["direction"], m.says, m.unit, m.positive,
                                  within if also == "at_worst" else None), within))
        return found

    if "levels" in spec:
        if spec.get("balance") is not None:
            raise HarnessError("goal.balance: only with measures; levels say their own order")
        given = entries("levels", MAX_LEVELS, "equal_within")
        for index, (_, within) in enumerate(given[:-1]):
            if within is None:
                raise HarnessError(f"goal.levels[{index}].equal_within: say when two results count as equal on this level "
                                   "(e.g. '1 %'), so the next level can decide")
        if len(given) > 1 and given[-1][1] is not None:
            raise HarnessError(f"goal.levels[{len(given) - 1}].equal_within: the last level decides whatever is left, so "
                               "it has no tolerance")
        goal = Goal(tuple(m for m, _ in given[:3]), tuple(Level(m.kpi, m.direction, within) for m, within in given))
    else:
        measures, balance = tuple(m for m, _ in entries("measures", 3, "at_worst")), None
        if spec.get("balance") is not None:
            weights, balance = _mapping(spec["balance"], "goal.balance"), {}
            if set(weights) != {m.kpi for m in measures}:
                raise HarnessError("goal.balance: give each measure of the goal one weight, and no other")
            for m in measures:
                balance[m.kpi] = _amount(weights[m.kpi], f"goal.balance.{m.kpi}")
                if not balance[m.kpi] > 0:
                    raise HarnessError(f"goal.balance.{m.kpi}: a weight must be above 0, got {weights[m.kpi]!r}")
        goal = Goal(measures, balance=balance)

    if "guardrails" not in raw:
        return goal, None
    limits = []
    for index, entry in enumerate(_listed(raw["guardrails"], "guardrails", "limits ([] for none)")):
        path = f"guardrails[{index}]"
        entry = _mapping(entry, path)
        _keys(entry, ("kpi", "max", "min"), path)
        m = measure(entry, path)
        if (entry.get("max") is None) == (entry.get("min") is None):
            raise HarnessError(f"{path}: give `max` or `min`, one of them")
        limits.append(Guardrail(
            kpi=m.kpi,
            max=None if entry.get("max") is None else _amount(entry["max"], f"{path}.max"),
            min=None if entry.get("min") is None else _amount(entry["min"], f"{path}.min"),
        ))
    return goal, limits


def _goal_file(path: Path) -> Mapping[Any, Any]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise HarnessError(f"{path}: the goal file cannot be read: {exc.strerror or exc}") from None
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        raise HarnessError(f"{path.name}: not valid YAML: {_line(exc)}") from None
    raw = {} if raw is None else _mapping(raw, path.name)
    _keys(raw, ("goal", "guardrails"), path.name)
    return raw


def _line(exc: BaseException) -> str:
    """An error's message on one line."""
    return " ".join(str(exc).split())


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Pool:
    """A run as `tradeoff.document` takes it: one `Row` per combination that
    was run, the starting point as its row was written (not pooled with later
    runs of it), the noise of every measure of `rules`, and the starting
    point's values per case."""

    rows: list[Row]
    start: Start
    noise: dict[str, MeasureNoise]
    rules: dict[str, Measure]
    study: Study
    harness: Harness
    per_case: dict[str, list[float]] = field(default_factory=dict)


def _finite(value: Any) -> float | None:
    """`value` as a finite float, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _is_twin(row: Mapping[str, Any]) -> bool:
    """Stopped because an earlier combination gave the same results."""
    return bool(row.get("rejected")) and row.get("behaviour_twin_id") is not None


def _full_data(row: Mapping[str, Any], final: str) -> bool:
    """Whether the row's values are of every case: it finished the final
    stage. A twin that did (`_is_twin`) counts: it was run like any other."""
    kpis = row.get("kpis") or {}
    return (final in (row.get("stages_reached") or []) and (not row.get("rejected") or _is_twin(row))
            and not row.get("last_failure") and not row.get("raced_out")
            and bool(kpis) and all(_finite(value) is not None for value in kpis.values()))


_Runs = dict[tuple[Any, Any], Mapping[str, Any]]
"""One combination's runs at the final stage: the numbers of the last finished attempt, by `(case, run)`."""


def _runs(run_dir: Path, final: str) -> dict[str, _Runs]:
    found: dict[str, _Runs] = {}
    for event in read_events(run_dir):
        if (event.get("type") == "eval_finished" and event.get("ok") and not event.get("private")
                and event.get("stage") == final):
            runs = found.setdefault(str(event.get("candidate_id")), {})
            runs[(event.get("instance"), event.get("seed"))] = event.get("kpis") or {}
    return found


def _asked(stage: StageConfig) -> list[tuple[Any, int]]:
    """Every `(case, run)` of the final stage; the case is None on a stage of one command."""
    cases: Sequence[Any] = stage.instance_names() if stage.fans_out else (None,)
    return [(case, run) for case in cases for run in range(stage.seeds)]


def _said(value: float) -> str:
    """A value for people: whole, with one decimal from 1000, else six digits."""
    if value == int(value) and abs(value) < 1e15:
        return f"{int(value):,}"
    return f"{value:,.1f}" if 1000 <= abs(value) < 1e15 else f"{value:.6g}"


def _broken(runs: _Runs, limits: Iterable[Guardrail], rules: Mapping[str, Measure],
            asked: Sequence[tuple[Any, int]]) -> tuple[str | None, str | None]:
    """The first limit the combination breaks on a run of a case, and the
    first limit's measure that its runs lack on one, each in words or None."""
    missing = None
    for rail in limits:
        says = rules[rail.kpi].says if rail.kpi in rules else rail.kpi
        for case, run in asked:
            value = _finite(runs.get((case, run), {}).get(rail.kpi))
            if value is None:
                missing = missing or f"{says} was not recorded"
                continue
            if rail.max is not None and value > rail.max:
                bound, word = rail.max, "at most"
            elif rail.min is not None and value < rail.min:
                bound, word = rail.min, "at least"
            else:
                continue
            shown, limit = _said(value), _said(bound)
            if shown == limit:  # too close to tell apart in a few digits
                shown, limit = f"{value!r}", f"{bound!r}"
            where = f" on {case}" if case is not None else ""
            return f"{says} = {shown}{where} (limit: {word} {limit})", missing
    return None, missing


def pool(run_dir: Path, *, limits: list[Guardrail] | None) -> Pool:
    """The run in `run_dir` as a pool, under `limits` (None: the study's, as
    the search judged them). A `HarnessError` in a sentence when it cannot be
    read, or has no starting point to compare with."""
    run_dir = Path(run_dir)
    root = run_dir.parent.parent
    study, harness = run_study_of(root, run_dir), study_harness(root)
    rules = measures_of(study, harness)
    try:
        config = load_config(run_dir / CONFIG)
    except (OSError, ValueError, ConfigError) as exc:
        raise HarnessError(f"run {run_dir.name}: its {CONFIG} cannot be read: {_line(exc)}") from None
    final, objective = config.final_stage, config.evaluate.score.objective
    try:
        written = {str(row["id"]): row for row in read_jsonl(run_dir / "runs.jsonl")}
        pooled = {str(row["id"]): row for row in read_rows(run_dir)}
        first = next((row for row in reversed(list(written.values()))
                      if row.get("operator") == SEED_OPERATOR and _full_data(row, final.id)), None)
        runs = _runs(run_dir, final.id)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HarnessError(f"run {run_dir.name}: its rows cannot be read: {_line(exc)}") from None
    if first is None:
        raise HarnessError(NO_START)
    start_id, asked = str(first["id"]), _asked(final)
    normalised = objective if final.normalize == "baseline" else None

    def numbers(row: Mapping[str, Any], *, shown: bool = False) -> dict[str, float]:
        """The row's declared measures: as compared (a normalised one in percent of the starting
        point, case by case) or, `shown`, each in its own units."""
        own = row.get("kpis") or {}
        found = {}
        for name in rules:
            raw = f"{name}_raw"
            value = _finite(own.get(raw if shown and name == normalised and raw in own else name))
            if value is not None:
                found[name] = value
        return found

    def broke(row: Mapping[str, Any], full: bool) -> str | None:
        """The limit the row breaks, in words: judged run by run under other limits than the study's;
        else as the search judged it, its runs saying where. A twin was stopped before that."""
        own = runs.get(str(row["id"]), {})
        if limits is not None and full:
            breach, missing = _broken(own, limits, rules, asked)
            return breach or missing
        violation = _finite((row.get("kpis") or {}).get("guardrail_violation")) or 0.0
        if not row.get("gated") and not (full and _is_twin(row) and violation > 0):
            return None
        if limits is not None:
            return f"{BREAKS} of the study"  # what stopped it before the full cases, where `limits` cannot be judged
        return (_broken(own, study.guardrails, rules, asked)[0] if full else None) or BREAKS

    rows, counted = [], []
    for name, row in pooled.items():
        if row.get("rejected") and not _is_twin(row):
            continue  # never run: a repeat of another combination, or refused before it ran
        if row.get("operator") == SEED_OPERATOR:
            if name != start_id:
                continue  # the starting point, once more
            row = first
        full = _full_data(row, final.id)
        if full:
            counted.append(row)
        number, replicates = row.get("generation"), row.get("replicates")
        rows.append(Row(
            id=name, round=number if isinstance(number, int) else 0, settings=dict(row.get("params") or {}),
            kpis=numbers(row), shown=numbers(row, shown=True), full_data=full, broke=broke(row, full),
            runs=replicates if isinstance(replicates, int) and replicates > 0 else final.seeds,
        ))

    start, measures = Start(start_id, numbers(first)), list(rules.values())
    estimate = Noise.load(run_dir / "work" / NOISE_FILE)
    if estimate.known(final.id):
        noise = tradeoff.measure_noise(measures, start, sd=lambda kpi: estimate.sd(final.id, kpi),
                                       df=lambda kpi: estimate.df(final.id, kpi))
    else:
        noise = tradeoff.noise_from_rows(counted, measures, start, cases=len(final.instances) if final.fans_out else 1,
                                         seeds=final.seeds)
    per_case: dict[str, list[float]] = {}
    for kpi in rules if final.fans_out else ():
        values = [_finite(runs.get(start_id, {}).get(key, {}).get(kpi)) for key in asked]
        known = [value for value in values if value is not None]
        if len(known) == len(asked):
            per_case[kpi] = [fmean(known[i:i + final.seeds]) for i in range(0, len(known), final.seeds)]
    return Pool(rows, start, noise, rules, study, harness, per_case)


def _run_dir(root: Path, run: str) -> Path:
    """The folder of a run that can be ranked again, else a `HarnessError` in
    a sentence."""
    from evolvekit.app import AppError, jobs

    try:
        run_dir = jobs._run_dir(root, run)  # noqa: SLF001 - the one check of a run's name
    except AppError as exc:
        raise HarnessError(str(exc)) from None
    study, job = run_study_of(root, run_dir), jobs.phase(run_dir)
    if job.get("bakeoff") or (run_dir / BAKEOFF).is_file():
        raise HarnessError(f"run {run} compared branches without a search, so it has no combinations to rank again")
    if study.code is not None:
        raise HarnessError(f"run {run} changed the application's source; only a run that tuned settings or data changes "
                           "can be ranked again")
    if study.schedule is not None:
        raise HarnessError(f"run {run} belongs to a campaign, which cannot be ranked again yet")
    if study.per_group or is_per_group(run_dir, job):
        raise HarnessError(f"run {run} searched each kind of case on its own, so its combinations have no one ranking")
    if job.get("phase") in (*jobs.ACTIVE, "queued"):
        raise HarnessError(f"run {run} has not ended yet; wait for it (evolvekit study wait {root.name})")
    if job.get("phase") not in ("done", "stopped", "failed"):
        raise HarnessError(f"run {run} has no readable {JOB}, so it does not say whether it has ended")
    return run_dir


def rerank(root: Path, run_id: str, goal_file: Path) -> tuple[Path, dict]:
    """The run `run_id` of the study in `root` under the goal of `goal_file`:
    the document's path and the document. The path is
    `runs/<id>/tradeoff.<stem>.json`, the goal file's name reduced to letters,
    digits, `_` and `-` (none left: `goal`), written over when it is there."""
    root, goal_file = Path(root), Path(goal_file)
    run_dir = _run_dir(root, run_id)
    raw = _goal_file(goal_file)
    goal, limits = parse_goal(raw, run_study_of(root, run_dir), study_harness(root))
    found = pool(run_dir, limits=limits)
    try:
        document = tradeoff.document(study=root.name, goal=goal, start=found.start, rows=found.rows, noise=found.noise,
                                     rules=found.rules, per_case=found.per_case)
    except ValueError as exc:
        raise HarnessError(str(exc)) from None
    stem = re.sub(r"[^A-Za-z0-9_-]", "", goal_file.stem) or "goal"
    path = run_dir / f"tradeoff.{stem}.json"
    _atomic_write(path, json.dumps(document, indent=2, allow_nan=False) + "\n")
    return path, document


# ---------------------------------------------------------------------------
# for people
# ---------------------------------------------------------------------------


def _gain(point: Mapping[str, Any], measure: Mapping[str, Any], start: Mapping[str, Any]) -> str:
    """A measure of a point: its gain in percent, or its value where a
    percentage says nothing."""
    kpi, says = measure["kpi"], measure["says"]
    pct, value, base = point["gain_pct"].get(kpi), point["values"].get(kpi), start["values"].get(kpi)
    if pct is not None:
        return f"{says} {pct + 0.0:+.1f} %"
    if value is None or base is None:
        return f"{says} not recorded"
    return f"{says} {_said(value)} (the starting point: {_said(base)})"


def words(document: Mapping[str, Any]) -> list[str]:
    """The document as the command prints it: a line per point of the curve
    (and the first in the order, when it is off it), the notes, and what a
    re-rank cannot do."""
    start, measures = document["start"], document["goal"]["measures"]
    why: dict[str, list[str]] = {}
    for entry in document["suggested"]:
        why.setdefault(entry["id"], []).append(entry["why"])

    def line(point: Mapping[str, Any]) -> str:
        more = [*(["the starting point"] if point["id"] == start["id"] else []), *why.get(point["id"], [])]
        if point["rank"] is not None:
            more.append("first in this order" if point["rank"] == 1 else f"number {point['rank']} in this order")
        if not point["on_curve"]:
            more.append("off the curve")
        gains = ", ".join(_gain(point, m, start) for m in measures)
        return f"  {point['id']}  {gains}" + (f"  ({'; '.join(more)})" if more else "")

    on = [point for point in document["points"] if point["on_curve"]]
    on.sort(key=lambda point: point["rank"] or 0)
    first = [point for point in document["points"] if point["rank"] == 1 and not point["on_curve"]]
    said = ["no combination is on the curve"]
    if on:
        said = ["the curve: the gain of each combination against the starting point, + in the goal's direction",
                *map(line, on)]
    return [*said, *map(line, first), *document["notes"], *CANNOT]
