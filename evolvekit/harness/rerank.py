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
from evolvekit.config import MAX_LEVELS, ConfigError, EvaluateConfig, StageConfig, load_config, reserved_kpi
from evolvekit.evaluate import tradeoff
from evolvekit.evaluate.noise import NOISE_FILE, Noise
from evolvekit.evaluate.signature import round_significant
from evolvekit.evaluate.tradeoff import (GIVES_UP, Goal, Level, Measure, MeasureNoise, Row, Start, has_full_data, is_twin,
                                         over_limit)
from evolvekit.events import read_events
from evolvekit.harness import HarnessError, picks
from evolvekit.harness.compile import CONFIG
from evolvekit.harness.execute import BAKEOFF, JOB, is_per_group, read_job, run_study_of, study_harness
from evolvekit.harness.manifest import Harness
from evolvekit.harness.study import MOVED_BY_DATA, Guardrail, Study, finite_within, moved_by_data, resolve_kpi
from evolvekit.leaderboard import read_reevaluations, read_rows
from evolvekit.ledger import _atomic_write, read_jsonl

__all__ = ["CANNOT", "NoStart", "Pool", "document_name", "document_of", "measures_of", "parse_goal", "pool", "rerank",
           "study_goal", "words", "write"]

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


class NoStart(HarnessError):
    """The run's starting point has no full-case results (`NO_START`)."""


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
        return finite_within(value)
    except ValueError as exc:
        raise HarnessError(f"{path}: {exc}") from None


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
            if moved_by_data(study, harness, m.kpi):
                raise HarnessError(f"{path}.kpi: {m.says} {MOVED_BY_DATA}")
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


def study_goal(study: Study, harness: Harness) -> Goal:
    """The goal of a study that trades measures, or of one whose goals in
    order are searched as a trade-off of their levels (`study.fold`), as a
    goal file that names the same measures or levels has it."""
    return parse_goal({"goal": study.to_yaml()["goal"]}, study, harness)[0]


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
    runs of it), the noise of the measures of `rules` something was estimated
    of, and the starting point's values per case."""

    rows: list[Row]
    start: Start
    noise: dict[str, MeasureNoise]
    rules: dict[str, Measure]
    study: Study
    harness: Harness
    per_case: dict[str, list[float]] = field(default_factory=dict)
    unchanged: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """By combination, the measures whose every run at the last stage gave exactly the starting point's value."""


def _finite(value: Any) -> float | None:
    """`value` as a finite float, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


_Runs = dict[tuple[Any, Any], Mapping[str, Any]]
"""One combination's runs at the final stage: the numbers of the last finished attempt, by `(case, run)`."""


def _shaped(record: Any, what: str, **shapes: type | tuple[type, ...]) -> Mapping[str, Any]:
    """`record` when it is a JSON object whose fields have the shapes a run
    writes (a field may be missing or null), else a `ValueError`: the one
    check that lets everything after it read them without asking again."""
    if not isinstance(record, Mapping):
        raise ValueError(f"{what} is no JSON object")
    for key, shape in shapes.items():
        if record.get(key) is not None and not isinstance(record[key], shape):
            raise ValueError(f"{what} has an unreadable {key!r}")
    return record


def _written(run_dir: Path) -> list[Mapping[str, Any]]:
    """The rows of `runs.jsonl`, checked."""
    rows = [_shaped(row, f"row {number}", kpis=Mapping, kpi_cv=Mapping, params=Mapping, stages_reached=list)
            for number, row in enumerate(read_jsonl(run_dir / "runs.jsonl"), start=1)]
    for number, row in enumerate(rows, start=1):
        if row.get("id") is None:
            raise ValueError(f"row {number} has no id")
    return rows


def _runs(run_dir: Path, final: str) -> dict[str, _Runs]:
    found: dict[str, _Runs] = {}
    for number, event in enumerate(read_events(run_dir), start=1):
        _shaped(event, f"event {number}")
        if (event.get("type") == "eval_finished" and event.get("ok") and not event.get("private")
                and event.get("stage") == final):
            _shaped(event, f"event {number}", kpis=Mapping, instance=str, seed=int)
            runs = found.setdefault(str(event.get("candidate_id")), {})
            runs[(event.get("instance"), event.get("seed"))] = event.get("kpis") or {}
    return found


def _runs_behind(row: Mapping[str, Any], again: Sequence[Mapping[str, Any]], kpis: Iterable[str], seeds: int) -> int:
    """The runs per case behind a combination's values: the fewest behind any
    of `kpis` it has. `row` is as written, `again` its re-evaluations, which
    `leaderboard.pool_rows` pools measure by measure: a mean `a` and one more
    run `b` become `(n a + b) / (n + 1)`, with `n` the runs the entry says were
    before it, and an entry that lacks the measure leaves `a` as it is. In
    units of one run's variance the mean's variance v goes to `(n^2 v + 1) /
    (n + 1)^2`, and 1 / v runs have it: the count of the runs when every entry
    carries the measure (or the last ones only lack it), and less when a later
    one alone does, which is weighed as if the others had too."""
    replicates = row.get("replicates")
    first = replicates if isinstance(replicates, int) and replicates > 0 else seeds
    if _finite(row.get("score")) is None:
        return first  # nothing is pooled into a row without a score
    least = math.inf
    for kpi in kpis:
        if _finite((row.get("kpis") or {}).get(kpi)) is None:
            continue
        variance = 1.0 / first
        for entry in again:
            before = entry.get("prior_runs")
            if (isinstance(before, int) and not isinstance(before, bool) and before >= 1
                    and _finite(entry.get("score")) is not None and _finite((entry.get("kpis") or {}).get(kpi)) is not None):
                share = before / (before + 1)
                variance = share**2 * variance + (1.0 - share) ** 2
        least = min(least, 1.0 / variance)
    return max(1, math.floor(least + 1e-9)) if math.isfinite(least) else first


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


def _calibrated(estimate: Noise, stage: str, kpi: str, digits: int) -> tuple[float, float] | None:
    """The sd and the degrees of freedom of a kept measure on a repeatable
    stage, from the starting point's extra runs: 0 when the first two, of the
    same run number, agree to the digits the repeatability check compares (as
    for the study's own measures there: every combination runs on the same
    numbers, whatever another one gives), None when there are none."""
    found = estimate.calibration(stage, kpi)
    if found is None:
        return None
    sd, df, values = found
    repeats = len(values) >= 2 and round_significant(values[0], digits) == round_significant(values[1], digits)
    return (0.0, math.inf) if repeats else (sd, df)


def _noise(run_dir: Path, final: StageConfig, evaluate: EvaluateConfig, measures: Sequence[Measure], start: Start,
           rows: Sequence[Mapping[str, Any]]) -> dict[str, MeasureNoise]:
    """The noise of every measure something was estimated of; one that is not
    in it is unknown (its `noise_pct` is null), not 0.

    The run's own estimate stands when it knows the stage at all (`known`),
    not only when the pool its accessors read has data (`read_known`): on a
    repeatable stage they read the paired pool, which one run per case leaves
    empty, and 0 is the answer there, the one the search's own rules read (the
    same combination gives the same numbers). With `read_known` such a run
    would be read from its rows, whose spread between a case's runs is not
    what two combinations differ by when they share the runs. Off a repeatable
    stage, infinite degrees of freedom say that nothing was estimated.

    A kept measure takes no part in the check that made the stage repeatable
    (`noise.record_check`), so that 0 is not its: without a paired estimate it
    has what the calibration says of it (`_calibrated`), or is unknown."""
    estimate = Noise.load(run_dir / "work" / NOISE_FILE)
    repeatable = estimate.repeatable(final.id) is True
    if not (estimate.known(final.id) or repeatable):
        found = tradeoff.noise_from_rows(rows, measures, start, cases=len(final.instances) if final.fans_out else 1,
                                         seeds=final.seeds)
        return {kpi: noise for kpi, noise in found.items() if math.isfinite(noise.df)}
    said: dict[str, tuple[float, float]] = {}
    for m in measures:
        sd, df = estimate.sd(final.id, m.kpi), estimate.df(final.id, m.kpi)
        own: tuple[float, float] | None = (sd, df)
        if not math.isfinite(df):
            if not repeatable:
                own = None
            elif m.kpi in evaluate.kept_kpis:
                own = _calibrated(estimate, final.id, m.kpi, evaluate.signature_digits)
        if own is not None:
            said[m.kpi] = own
    return tradeoff.measure_noise([m for m in measures if m.kpi in said], start, sd=lambda kpi: said[kpi][0],
                                  df=lambda kpi: said[kpi][1])


def _study(root: Path, run_dir: Path) -> Study:
    """The study the run was started with."""
    try:
        return run_study_of(root, run_dir)
    except (OSError, ValueError, TypeError, AttributeError, RecursionError) as exc:
        raise HarnessError(f"run {run_dir.name}: its study.yaml cannot be read: {_line(exc)}") from None


def _harness(root: Path, run_dir: Path) -> Harness:
    """The harness pinned in the study."""
    try:
        return study_harness(root)
    except (OSError, ValueError) as exc:
        raise HarnessError(f"run {run_dir.name}: its harness cannot be read: {_line(exc)}") from None


def pool(run_dir: Path, *, limits: list[Guardrail] | None, own_at_worst: bool = False) -> Pool:
    """The run in `run_dir` as a pool, under `limits` (None: the study's, as
    the search judged them). `own_at_worst`: the pool is read under a goal
    that says itself what may be given up, so a combination with full data
    whose one fault is the search's `at_worst` breaks nothing here
    (`tradeoff._broken` judges it by that goal's). A `HarnessError` in a
    sentence when it cannot be read, or has no starting point to compare
    with."""
    run_dir = Path(run_dir)
    root = run_dir.parent.parent
    study, harness = _study(root, run_dir), _harness(root, run_dir)
    rules = measures_of(study, harness)
    try:
        config = load_config(run_dir / CONFIG)
    except (OSError, ValueError, ConfigError) as exc:
        raise HarnessError(f"run {run_dir.name}: its {CONFIG} cannot be read: {_line(exc)}") from None
    final, objective = config.final_stage, config.evaluate.score.objective
    try:
        raw = _written(run_dir)
        pooled = {str(row["id"]): row for row in read_rows(run_dir, strict=False)}  # refuses a damaged re-evaluation itself
        again: dict[str, list[Mapping[str, Any]]] = {}
        for entry in read_reevaluations(run_dir):
            again.setdefault(str(entry.get("id")), []).append(_shaped(entry, "a re-evaluation", kpis=Mapping))
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HarnessError(f"run {run_dir.name}: its rows cannot be read: {_line(exc)}") from None
    try:
        runs = _runs(run_dir, final.id)
    except (OSError, ValueError) as exc:
        raise HarnessError(f"run {run_dir.name}: its events cannot be read: {_line(exc)}") from None
    # The last written with full data: a later writing of it that failed hides nothing.
    first = next((row for row in reversed(raw) if row.get("operator") == SEED_OPERATOR and has_full_data(row, final.id)), None)
    if first is None:
        raise NoStart(NO_START)
    start_id, asked = str(first["id"]), _asked(final)
    written = {str(row["id"]): row for row in raw}
    normalised = objective if final.normalize == "baseline" else None

    def numbers(row: Mapping[str, Any], *, shown: bool = False) -> dict[str, float]:
        """The row's declared measures: as compared (a normalised one in percent of the starting
        point, case by case) or, `shown`, each in its own units."""
        own = row.get("kpis") or {}
        found = {}
        for name in rules:
            plain = f"{name}_raw"
            value = _finite(own.get(plain if shown and name == normalised and plain in own else name))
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
        if not over_limit(row, final.id, config.evaluate.gates):
            return None
        if limits is not None:
            return f"{BREAKS} of the study"  # what stopped it before the full cases, where `limits` cannot be judged
        alone = False
        if str(row.get("gated") or "").startswith(GIVES_UP):
            if not (own_at_worst and full):
                return str(row["gated"])  # an `at_worst` of the search's goal: a sentence of its own
            alone = not (_finite((row.get("kpis") or {}).get("guardrail_violation")) or 0.0) > 0
        return (_broken(own, study.guardrails, rules, asked)[0] if full else None) or (None if alone else BREAKS)

    rows, counted = [], []
    for name, row in pooled.items():
        more: list[Mapping[str, Any]] = again.get(name, [])
        if row.get("operator") == SEED_OPERATOR:
            if name != start_id:
                continue  # the starting point, once more
            row, more = first, []
        elif row.get("rejected") and not is_twin(row):
            continue  # never run: a repeat of another combination, or refused before it ran
        full = has_full_data(row, final.id)
        if full:
            counted.append(row)
        number = row.get("generation")
        rows.append(Row(
            id=name, round=number if isinstance(number, int) else 0, settings=dict(row.get("params") or {}),
            kpis=numbers(row), shown=numbers(row, shown=True), full_data=full, broke=broke(row, full),
            runs=_runs_behind(first if name == start_id else written[name], more, rules, final.seeds),
        ))

    start, measures = Start(start_id, numbers(first)), list(rules.values())
    noise = _noise(run_dir, final, config.evaluate, measures, start, counted)
    per_case: dict[str, list[float]] = {}
    for kpi in rules if final.fans_out else ():
        values = [_finite(runs.get(start_id, {}).get(key, {}).get(kpi)) for key in asked]
        known = [value for value in values if value is not None]
        if len(known) == len(asked):
            per_case[kpi] = [fmean(known[i:i + final.seeds]) for i in range(0, len(known), final.seeds)]
    unchanged: dict[str, tuple[str, ...]] = {}
    for row in rows:
        own, base = runs.get(row.id, {}), runs.get(start_id, {})
        same = tuple(kpi for kpi in rules if asked and all(
            (a := _finite(own.get(key, {}).get(kpi))) is not None and (b := _finite(base.get(key, {}).get(kpi))) is not None
            and abs(a - b) <= 1e-12 * max(1.0, abs(a), abs(b)) for key in asked))
        if same and row.id != start_id:
            unchanged[row.id] = same
    return Pool(rows, start, noise, rules, study, harness, per_case, unchanged)


def _run_dir(root: Path, run: str) -> Path:
    """The folder of a run that can be ranked again, else a `HarnessError` in
    a sentence."""
    from evolvekit.app import AppError, jobs

    try:
        run_dir = jobs.run_folder(root, run)
    except AppError as exc:
        raise HarnessError(str(exc)) from None
    study, job = _study(root, run_dir), jobs.phase(run_dir)
    if job.get("phase") == "starting" and jobs.launched_here(run_dir):
        # This process is the launch under way (`job.py --pick`): its own start is no sign that the run goes.
        # "starting" stands only for a run without a job or one whose job ended, so job.json says the rest.
        job = read_job(run_dir) or {}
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


def _unguarded(goal: Goal, limits: Sequence[Guardrail], study: Study, harness: Harness,
               rules: Mapping[str, Measure]) -> list[str]:
    """A note per measure of the goal that, as its harness says (`Kpi.guard`),
    does not count broken rules, when no limit in force is on the measure that
    does: combinations that break rules would be on the curve unsaid."""
    limited, found = {limit.kpi for limit in limits}, []
    for name in dict.fromkeys([*(m.kpi for m in goal.measures), *(level.kpi for level in goal.levels)]):
        own, kpi = study.kpis.get(name), harness.kpis.get(name)
        guard = kpi.guard if kpi is not None and (own is None or own.kind == "harness") else None
        if guard is None or guard["kpi"] in limited:
            continue
        says = rules[guard["kpi"]].says if guard["kpi"] in rules else harness.kpis[guard["kpi"]].label
        bound = f"at least {_said(guard['min'])}" if "min" in guard else f"at most {_said(guard['max'])}"
        found.append(f"{kpi.label} does not count broken rules: add a limit on {says} ({bound})")
    return found


def document_of(found: Pool, goal: Goal, *, study: str, limits: list[Guardrail] | None = None,
                picks: Mapping[str, Any] | None = tradeoff.NO_PICKS, notes: Iterable[str] = ()) -> dict[str, Any]:
    """The trade-off document of a pool read under `limits`, with the study's
    `picks` (`picks.used`) and with `notes` after its own."""
    unguarded = _unguarded(goal, found.study.guardrails if limits is None else limits, found.study, found.harness, found.rules)
    try:
        return tradeoff.document(study=study, goal=goal, start=found.start, rows=found.rows, noise=found.noise,
                                 rules=found.rules, per_case=found.per_case, picks=picks, notes=[*unguarded, *notes])
    except ValueError as exc:
        raise HarnessError(str(exc)) from None


def write(path: Path, document: Mapping[str, Any]) -> Path:
    """`document` at `path`, in one step."""
    _atomic_write(path, json.dumps(document, indent=2, allow_nan=False) + "\n")
    return path


def document_name(goal_file: Path) -> str:
    """The file name of the trade-off document under `goal_file`:
    `tradeoff.<stem>.json`, the goal file's name reduced to letters, digits,
    `_` and `-` (none left: `goal`)."""
    return f"tradeoff.{re.sub(r'[^A-Za-z0-9_-]', '', goal_file.stem) or 'goal'}.json"


def rerank(root: Path, run_id: str, goal_file: Path) -> tuple[Path, dict]:
    """The run `run_id` of the study in `root` under the goal of `goal_file`:
    the document's path (`document_name`, in the run's folder, written over
    when it is there) and the document. What the goal says may be given up
    decides, not what the search's goal said."""
    root, goal_file = Path(root), Path(goal_file)
    run_dir = _run_dir(root, run_id)
    raw = _goal_file(goal_file)
    study = _study(root, run_dir)
    goal, limits = parse_goal(raw, study, _harness(root, run_dir))
    document = document_of(pool(run_dir, limits=limits, own_at_worst=True), goal, study=root.name, limits=limits,
                           picks=picks.used(root, study))
    return write(run_dir / document_name(goal_file), document), document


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
