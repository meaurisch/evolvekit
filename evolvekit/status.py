"""One document that says how a run is doing. Every view renders it.

`build_status(run_dir)` is a pure function of the files in a run directory:
`runs.jsonl`, `usage.jsonl`, `events.jsonl`, `heartbeat.json`, `.lock` and
`archive.json`. It starts nothing, writes nothing and needs no config file --
`run_started` events make a run directory describe itself. `status` prints it
as text, `status --json` dumps it, and the dashboard serves the same document
and draws it, so a human, a script and an agent can never be told three
different things about one run.

The document is organised around the questions somebody supervising an
expensive run actually asks:

    health      is it alive, stalled, finished or dead -- and if it stopped, why?
                which generation of how many, how many evaluations are done, in
                flight and failed, how long has it run and how long will it take?
    progress    the baseline, the best so far, the improvement in percent, and
                how much of that is noise
    best        what the best candidate *is*: its code, its diff against the
                seed, its parameters against the defaults
    parameters  which declared parameters the search has actually moved, where
                in their ranges it has been, and how strongly each one goes
                with the score
    instances   where the best candidate wins against the baseline and where
                it loses
    failures    what went wrong: the command line, the instance and seed, the
                tail of stderr, and where the full logs are

Everything in it is plain JSON: no `NaN`, no `Infinity`, nothing a browser's
`JSON.parse` would refuse. A section that cannot be computed says why instead
of raising, and a bug in one section is reported under `errors` rather than
allowed to blank the rest.
"""

from __future__ import annotations

import difflib
import json
import math
import operator
import random
from array import array
from datetime import datetime, timezone
from functools import cached_property, lru_cache
from pathlib import Path
from statistics import fmean, median, stdev
from typing import Any, Callable, Mapping, Sequence

from evolvekit.economics import DEFAULT_WINDOW, series
from evolvekit.evaluate.balance import HELD_OPEN, BalanceBook, described_measures, trades, unscored, viewed
from evolvekit.evaluate.levels import K as LEVEL_STEPS
<<<<<<< HEAD
from evolvekit.evaluate.noise import NOISE_FILE, Noise
from evolvekit.evaluate.tradeoff import Measure, pct_of, unit_of
=======
from evolvekit.evaluate.noise import run_noise
>>>>>>> 4b7e10467d24fd651109ef22d374344954786049
from evolvekit.events import TERMINAL_EVENTS, _jsonable, read_events, read_heartbeat
from evolvekit.leaderboard import (
    RANKED,
    competes,
    fitness_of,
    rank,
    read_reevaluations,
    read_rows,
    run_holdout_penalty,
    view_rows,
    viewed_archive,
)
from evolvekit.ledger import read_jsonl
from evolvekit.lock import lock_owner_alive, pid_alive
from evolvekit.search.params import current_values, declared_ranges
from evolvekit.stats import log_gain, paired_summary, pct_from_log, per_instance_means, ranks, spearman

__all__ = ["SCHEMA", "build_status", "candidate_detail", "candidate_details", "candidate_events", "heartbeat_stale", "life_note", "render_text",
           "round_spread_s"]

SCHEMA = 2

HOST_LOAD_MIN_RUN_S = 5.0
"""Evaluator runs shorter than this are not judged for host load: over a
fraction of a second, starting the process and the timer's granularity say
more than the machine does."""
"""Bumped when a key changes meaning or disappears. Adding keys does not."""

STALL_AFTER_BEATS = 4
STALL_AFTER_MIN_S = 20.0
"""A heartbeat this many intervals old (and at least this many seconds) while
its process is alive means the process is not getting to run."""

OVERDUE_GRACE_S = 60.0
"""An evaluation still in flight this long after its own timeout is stuck."""

QUIET_AFTER_RUNS = 2.0
"""A live run that has finished nothing for this many typical run lengths is
quiet: it is working, but later than its own pace says it should be."""

ROUNDS_Z = 1.28
"""How many standard deviations the time of the rounds still to come may be off: 80 % of a normal one."""
ROUNDS_VARY_MIN = 0.05
"""The least a round's length is taken to vary, as a share of the median round."""

LOG_TAIL = 40
TRADED = "the goal is a trade-off: see progress.tradeoff"
"""Why nothing says by how much the best of a run that trades measures improved."""
SEED_OPERATOR = "human-seed"


def heartbeat_stale(age_s: float | None, interval_s: float | None) -> bool:
    """Whether a heartbeat this old, of a process that beats every `interval_s`
    seconds, says that the process is not getting to run."""
    return age_s is not None and age_s > max(STALL_AFTER_MIN_S, STALL_AFTER_BEATS * (interval_s or 5.0))


def round_spread_s(durations: Sequence[float], rounds: int) -> float | None:
    """By how many seconds the time of `rounds` more rounds may be off, either
    way, when each is taken to be the median of the finished ones' `durations`:
    `ROUNDS_Z * s * sqrt(rounds)`, with `s` the standard deviation of the
    durations, at least `ROUNDS_VARY_MIN` of their median. `None` until two
    rounds have finished."""
    if len(durations) < 2:
        return None
    return ROUNDS_Z * max(stdev(durations), ROUNDS_VARY_MIN * median(durations)) * math.sqrt(max(0, rounds))


def life_note(health: Mapping[str, Any], *, stopped_by_person: bool = False) -> str:
    """How a run is doing, in one word, from its `health`: `gone` (the process
    died, or a run that is not live was cut off and no person stopped it),
    `silent` (alive but it stopped reporting, or a run is far past its limit),
    `quiet` (running, but nothing has finished for `QUIET_AFTER_RUNS` typical
    runs), else `ok`. While the AI writes changes and nothing is in flight,
    nothing can finish, so a run in that phase is never quiet."""
    state = health.get("state")
    if state == "crashed" or (state == "interrupted" and not stopped_by_person):
        return "gone"
    if state == "stalled":
        return "silent"
    typical, quiet = health.get("typical_run_s"), health.get("quiet_s")
    writing = health.get("phase") == "breeding" and not (health.get("evaluations") or {}).get("in_flight")
    if (
        state == "running" and not writing
        and isinstance(typical, (int, float)) and isinstance(quiet, (int, float))
        and quiet > QUIET_AFTER_RUNS * typical
    ):
        return "quiet"
    return "ok"


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------


def build_status(
    run_dir: str | Path, *, now: datetime | None = None, log_tail: int = LOG_TAIL
) -> dict[str, Any]:
    """The status document for `run_dir`. Never raises, never creates anything."""
    directory = Path(run_dir)
    moment = now or datetime.now(timezone.utc)
    document: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_at": moment.isoformat(timespec="milliseconds"),
        "run_dir": str(directory.resolve()) if directory.is_dir() else str(directory),
        "errors": [],
    }
    if not directory.is_dir():
        document["health"] = {
            "state": "missing",
            "detail": f"there is no run directory at {directory}",
        }
        return document

    # Pooled with the best's re-evaluations, and the hold-out veto as a resumed
    # run applies it: no view names a candidate the search keeps out. The
    # rounds read the rows as written, with each re-evaluation from its round on.
    # Of a run that trades measures, every score is under its one view balance.
    raw = list(read_jsonl(directory / "runs.jsonl"))
    book: BalanceBook | None = None
    held = False
    if trades(raw):
        try:
            book = BalanceBook.seen(directory)
            raw = viewed(raw, book)
        except OSError:  # held open by another program: no scores for now, and the document says so
            raw, held = unscored(raw), True
            document["errors"].append(HELD_OPEN)
    reevaluations = read_reevaluations(directory)
    penalty = run_holdout_penalty(directory) if reevaluations else 0.0
    rows = view_rows(raw, reevaluations, holdout_penalty=penalty)
    usage = list(read_jsonl(directory / "usage.jsonl"))
    events = read_events(directory)
    run = _Run(directory, rows, usage, events, moment,
               written=view_rows(raw, []) if reevaluations else rows,
               reevaluations=reevaluations, holdout_penalty=penalty, book=book, held=held)

    sections: tuple[tuple[str, Callable[[], Any]], ...] = (
        ("objective", run.objective),
        ("health", run.health),
        ("progress", run.progress),
        ("best", run.best),
        ("parameters", run.parameters),
        ("instances", run.instances),
        ("failures", run.failures),
        ("candidates", run.candidates),
        ("archive", run.archive),
        ("spend", run.spend),
        ("log_tail", lambda: run.log_tail(log_tail)),
    )
    for name, build in sections:
        try:
            document[name] = build()
        except Exception as exc:  # noqa: BLE001 - one broken view must not blank the rest
            document[name] = None
            document["errors"].append(f"{name}: {type(exc).__name__}: {exc}")
    return _jsonable(document)


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------


def _parse_ts(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _noise_note(clear: bool, worse: bool) -> str:
    if clear:
        return ""
    if worse:
        return " (the interval lies below zero: the best is behind the baseline on these seeds, beyond the noise)"
    return " (the interval includes zero: not distinguishable from noise)"


def _judged(summary: Mapping[str, Any]) -> tuple[str, bool, bool]:
    """The verdict on a `paired_summary`: clear when its 95 % interval lies
    above zero, worse when it lies below, within noise otherwise -- the rule
    `confirm` states, on the same summary."""
    low, high = summary["ci95"]
    clear, worse = low > 0, high < 0
    return ("clear" if clear else "worse" if worse else "within noise"), clear, worse


def _spread(values: Sequence[float]) -> dict[str, Any]:
    """n, mean, sd and standard error. `sd` needs two samples; one sample is a
    number with no error bar, and the document says so rather than printing 0."""
    n = len(values)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "sem": None}
    mean = fmean(values)
    if n < 2:
        return {"n": n, "mean": mean, "sd": None, "sem": None}
    sd = stdev(values)
    if sd <= 1e-12 * max(1.0, abs(mean)):
        sd = 0.0  # 100 * x / x is not always exactly 100; that is arithmetic, not spread
    return {"n": n, "mean": mean, "sd": sd, "sem": sd / math.sqrt(n)}


# The rank correlation lives in `stats`, which the screening controller reads too.
_ranks, _spearman = ranks, spearman


def _correlation_ratio(groups: Sequence[Any], ys: Sequence[float]) -> float | None:
    """How much of the ranking a *categorical* value goes with: the square root
    of the between-category share of the variance of the ranks.

    For two categories that is exactly the absolute rank correlation, so a
    choice and a number can share one importance axis. With more categories the
    share is shrunk for their number first -- k categories "explain"
    (k-1)/(n-1) of pure noise, and a ten-way choice must not look important
    just for being ten-way.
    """
    keys = [json.dumps(g, sort_keys=True, default=str) for g in groups]
    n, k = len(ys), len(set(keys))
    if n < 3 or k < 2 or n <= k or len(set(ys)) < 2:
        return None
    ranks = _ranks(ys)
    mean = fmean(ranks)
    total = sum((r - mean) ** 2 for r in ranks)
    if not total:
        return None
    by_category: dict[str, list[float]] = {}
    for key, value in zip(keys, ranks):
        by_category.setdefault(key, []).append(value)
    share = sum(len(v) * (fmean(v) - mean) ** 2 for v in by_category.values()) / total
    if k > 2:
        share = 1.0 - (1.0 - share) * (n - 1) / (n - k)
    return math.sqrt(min(1.0, max(0.0, share)))


PERMUTATIONS = 999
"""Shuffles behind a setting's permutation p (A4.3, S9)."""
PERMUTATION_MIN_N = 5
"""Fewer fully evaluated combinations than this give no p: five values have only 120 orders."""


@lru_cache(maxsize=2)
def _shuffles(rounds: tuple[int, ...]) -> tuple[array, ...]:
    """`PERMUTATIONS` orders of the positions `0..n-1`, each moving positions only among those of the
    same round (`rounds[i]` is position i's round, numbered by first appearance), drawn by
    `random.Random(0)` from scratch: a fresh draw per call would give the same orders, so they are
    kept for the run's settings to share, and no setting's p depends on the order they come in."""
    rng = random.Random(0)
    groups: dict[int, list[int]] = {}
    for i, label in enumerate(rounds):
        groups.setdefault(label, []).append(i)
    shuffled = [g for g in groups.values() if len(g) > 1]
    order = list(range(len(rounds)))
    out = []
    for _ in range(PERMUTATIONS):
        if len(shuffled) == 1 and len(shuffled[0]) == len(order):
            rng.shuffle(order)
        else:
            for positions in shuffled:
                values = [order[i] for i in positions]
                rng.shuffle(values)
                for i, value in zip(positions, values):
                    order[i] = value
        out.append(array("I", order))
    return tuple(out)


def _permutation_p(
    xs: Sequence[Any],
    ys: Sequence[float],
    statistic: Callable[[Sequence[Any], Sequence[float]], float | None] | None = None,
    *,
    rounds: Sequence[Any] | None = None,
    centre: bool = False,
) -> float | None:
    """How often the scores, shuffled within each round, go with the value at least as strongly
    as they do: p = (1 + count) / (1 + PERMUTATIONS), ties counted as extreme (A4.3, S9).

    `statistic` None is the absolute Spearman correlation, computed as one dot product of the
    centred value ranks with the shuffled score ranks (ranks are precomputed: shuffling scores
    shuffles their ranks); else `statistic(xs, shuffled ys)`, as `_correlation_ratio` for a choice of
    more than two. `rounds` are the groups shuffled within (`_importance` passes sibling groups,
    children of one parent in one round: decision 16); `centre` centres the value ranks within each
    group first, so the statistic compares members of a group only (`_sibling_rho`). `rounds=None`
    is one group; when every group has a single value nothing can move and p is 1. None below
    `PERMUTATION_MIN_N` values or when the statistic has no value."""
    n = len(ys)
    if n < PERMUTATION_MIN_N or len(xs) != n:
        return None
    labels: dict[str, int] = {}
    keys = [0] * n if rounds is None else [labels.setdefault(json.dumps(r, default=str), len(labels)) for r in rounds]
    orders = _shuffles(tuple(keys))
    if statistic is None:
        if _spearman(list(xs), list(ys)) is None:
            return None
        rx, ry = _ranks(list(xs)), _ranks(list(ys))
        if centre:
            sums: dict[int, list[float]] = {}
            for key, r in zip(keys, rx):
                sums.setdefault(key, []).append(r)
            means = {key: fmean(v) for key, v in sums.items()}
            cx = [r - means[key] for key, r in zip(keys, rx)]
            if not any(abs(c) > 1e-12 for c in cx):
                return None
        else:
            mean = fmean(rx)
            cx = [r - mean for r in rx]
        my = fmean(ry)
        scale = math.sqrt(sum(c * c for c in cx) * sum((r - my) ** 2 for r in ry))
        observed = abs(sum(map(operator.mul, cx, ry)))
        floor = observed - 1e-12 * scale
        count = sum(
            1 for order in orders
            if abs(sum(map(operator.mul, cx, map(ry.__getitem__, order)))) >= floor
        )
    else:
        first = statistic(xs, ys)
        if first is None:
            return None
        count = 0
        for order in orders:
            value = statistic(xs, [ys[j] for j in order])
            count += value is not None and value >= first - 1e-12
    return (1 + count) / (1 + PERMUTATIONS)


CATEGORICAL = ("bool", "choice")
COVERAGE_BINS = 10
DRAWN_ANEW = ("param_lhs", "param_lhs_typed", "param_tpe", "param_cross")
"""Operators whose child's values are drawn afresh (or taken from a mate), not moved from the parent's:
their change from the parent carries the parent's own level, so they give no move (decision 16)."""


def _siblings(
    item: Mapping[str, Any],
    observed: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]],
    by_id: Mapping[str, Mapping[str, Any]],
    values_of: Callable[[Mapping[str, Any] | None], Mapping[str, Any]],
) -> list[tuple[Any, float, str]]:
    """The children a setting's importance compares (decision 16): per child `(its value's change
    from its parent's, the ranking score's change from the parent's, its sibling group)`, for the
    children that share their round and their parent with at least one other.

    The change of the value is along the scale the search samples on (its position, so a log-scale
    setting moves by its logarithm; the raw difference when a value lies outside the declared
    range), the change of slot for a bool or a two-way choice, and, for a choice of more than two,
    the value itself -- its categories have no order to subtract. A child that kept its parent's
    value is compared too (a change of 0): a switch that matters is otherwise only ever moved one
    way. A child drawn anew (`DRAWN_ANEW`) has no change of its own and is left out. Both sides
    must be fully evaluated (a ranked child; a parent that was not rejected and has a score)."""
    name, categorical = item["name"], item.get("type") in CATEGORICAL
    categories = _Parameters.categories(item)
    out: list[tuple[Any, float, str]] = []
    for row, values in observed:
        if name not in values or not competes(row) or fitness_of(row) is None or not row.get("parent_id"):
            continue
        if row.get("operator") in DRAWN_ANEW:
            continue
        parent = by_id.get(str(row["parent_id"]))
        if parent is None or parent.get("rejected") or fitness_of(parent) is None:
            continue
        before = values_of(parent)
        if name not in before:
            continue
        new, old = values[name], before[name]
        if categorical:
            if new not in categories or old not in categories:
                continue
            moved: Any = new if len(categories) > 2 else categories.index(new) - categories.index(old)
        else:
            a, b = _Parameters.position(item, new), _Parameters.position(item, old)
            if a is None or b is None:
                a, b = _number(new), _number(old)
            if a is None or b is None:
                continue
            moved = a - b
        group = json.dumps([row.get("generation"), str(row["parent_id"])], default=str)
        out.append((moved, fitness_of(row) - fitness_of(parent), group))
    sizes: dict[str, int] = {}
    for _, _, group in out:
        sizes[group] = sizes.get(group, 0) + 1
    return [child for child in out if sizes[child[2]] > 1]


def _sibling_rho(xs: Sequence[float], ys: Sequence[float], groups: Sequence[Any]) -> float | None:
    """The rank correlation between the value's change and the score's change among siblings: the
    value ranks are centred within each sibling group, so only children of one parent in one round
    are set against each other. None without a change that differs between siblings."""
    if len(ys) < 3 or len(set(ys)) < 2:
        return None
    rx, ry = _ranks(list(xs)), _ranks(list(ys))
    members: dict[Any, list[float]] = {}
    for group, r in zip(groups, rx):
        members.setdefault(group, []).append(r)
    means = {group: fmean(v) for group, v in members.items()}
    cx = [r - means[group] for group, r in zip(groups, rx)]
    my = fmean(ry)
    den = math.sqrt(sum(c * c for c in cx) * sum((r - my) ** 2 for r in ry))
    if den <= 1e-12:
        return None
    return sum(map(operator.mul, cx, ry)) / den


def _sibling_ratio(groups: Sequence[Any]) -> Callable[[Sequence[Any], Sequence[float]], float | None]:
    """For a choice of more than two: the share of the score changes' rank variance within sibling
    groups that lies between the values the siblings took (square root)."""

    def ratio(values: Sequence[Any], ys: Sequence[float]) -> float | None:
        if len(ys) < 3 or len(set(ys)) < 2:
            return None
        ranks = _ranks(list(ys))
        by_group: dict[Any, list[float]] = {}
        cells: dict[tuple[Any, str], list[float]] = {}
        for group, value, r in zip(groups, values, ranks):
            by_group.setdefault(group, []).append(r)
            cells.setdefault((group, json.dumps(value, sort_keys=True, default=str)), []).append(r)
        means = {group: fmean(v) for group, v in by_group.items()}
        within = sum((r - means[group]) ** 2 for group, r in zip(groups, ranks))
        between = sum(len(v) * (fmean(v) - means[group]) ** 2 for (group, _), v in cells.items())
        return math.sqrt(min(1.0, between / within)) if within > 1e-12 and between > 1e-12 else None

    return ratio


def _importance(
    item: Mapping[str, Any],
    observed: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]],
    by_id: Mapping[str, Mapping[str, Any]],
    values_of: Callable[[Mapping[str, Any] | None], Mapping[str, Any]],
) -> dict[str, Any]:
    """How strongly moving a setting went with the score moving, among siblings (decision 16), with
    its permutation p.

    Raw values cannot be shuffled honestly: children of one elite share both its value of the
    setting and its quality from the others, so a setting that does nothing went with the score in
    40-63 % of lineage-shaped searches. Children of one parent in one round can: each one's change
    from the parent is compared with its siblings' only, and the score changes are shuffled within
    each sibling group. `value` is |the sibling rank correlation| of the value's change and the
    score's change (for a choice of more than two, the sibling correlation ratio), `sign` its
    direction, `n` the children compared, `p` against `PERMUTATIONS` shuffles (None under
    `PERMUTATION_MIN_N` children). The lineage simulations in tests/test_status.py measure the
    rates under the null and with a real effect."""
    children = _siblings(item, observed, by_id, values_of)
    xs, ys, groups = [c[0] for c in children], [c[1] for c in children], [c[2] for c in children]
    many = item.get("type") in CATEGORICAL and len(_Parameters.categories(item)) > 2
    if many:
        statistic = _sibling_ratio(groups)
        strength, sign = statistic(xs, ys), 0
        p_value = _permutation_p(xs, ys, statistic, rounds=groups) if strength is not None else None
    else:
        rho = _sibling_rho(xs, ys, groups)
        strength, sign = (abs(rho) if rho is not None else None), ((1 if rho > 0 else -1) if rho else 0)
        p_value = _permutation_p(xs, ys, rounds=groups, centre=True) if strength is not None else None
    method = (
        "among children of one parent in one round, "
        + ("the rank correlation ratio between the value each took and the change of its ranking score "
           "from the parent's (square root)" if many else
           "the absolute rank correlation between each one's change of the value from the parent's and the "
           "change of its ranking score")
        + ", fully evaluated children only; children drawn anew are left out"
    )
    return {"method": method, "value": strength, "sign": sign, "n": len(children),
            "p": p_value, "shuffles": PERMUTATIONS}


class _Parameters:
    """The parameters a run tunes, and how to read them off a recorded row.

    A run declares them in one of two ways. With `problem.parameters` the typed
    space is in `run_started` and each row carries its configuration as data
    (`params`). Without it, numeric ranges sit on a `# PARAMS: {...}` line of
    the seed block and the values are read back out of each candidate's code.
    Everything downstream -- the diff against the default, the coverage, the
    importance -- is the same code for both.
    """

    def __init__(self, described: Mapping[str, Any], seed: Mapping[str, Any] | None) -> None:
        declared = [
            dict(item)
            for item in described.get("parameters") or []
            if isinstance(item, Mapping) and item.get("name")
        ]
        self.typed = bool(declared)
        if self.typed:
            self.items = declared
            self._defaults = {item["name"]: item.get("default") for item in declared}
        else:
            seed_block = str((seed or {}).get("block") or "")
            ranges = declared_ranges(seed_block)
            self._defaults = current_values(seed_block, set(ranges))
            self.items = [
                {
                    "name": name, "type": "number", "low": low, "high": high, "log": False,
                    "choices": [], "default": self._defaults.get(name), "help": None,
                }
                for name, (low, high) in sorted(ranges.items())
            ]
        self._names = {item["name"] for item in self.items}

    def __bool__(self) -> bool:
        return bool(self.items)

    def values(self, row: Mapping[str, Any] | None) -> dict[str, Any]:
        if row is None:
            return {}
        if self.typed:
            params = row.get("params")
            return dict(params) if isinstance(params, Mapping) else {}
        return current_values(str(row.get("block") or ""), self._names)

    @staticmethod
    def categories(item: Mapping[str, Any]) -> list[Any]:
        return [False, True] if item.get("type") == "bool" else list(item.get("choices") or [])

    @classmethod
    def position(cls, item: Mapping[str, Any], value: Any) -> float | None:
        """Where `value` sits in the declared range, 0..1 -- along the scale the
        search samples on, so a log-scale parameter is placed by its logarithm
        and a category by its slot. Views draw this; none re-derives it."""
        if value is None:
            return None
        if item.get("type") in CATEGORICAL:
            categories = cls.categories(item)
            if value not in categories:
                return None
            return (categories.index(value) + 0.5) / len(categories)
        low, high = _number(item.get("low")), _number(item.get("high"))
        number = _number(value)
        if low is None or high is None or number is None or not high > low:
            return None
        if item.get("log") and low > 0 and number > 0:
            fraction = (math.log(number) - math.log(low)) / (math.log(high) - math.log(low))
        else:
            fraction = (number - low) / (high - low)
        return min(1.0, max(0.0, fraction))

    def diff(self, row: Mapping[str, Any] | None) -> list[dict[str, Any]]:
        """Each parameter's value in `row` beside its default."""
        values = self.values(row)
        return [
            {
                "name": item["name"],
                "type": item.get("type"),
                "default": self._defaults.get(item["name"]),
                "value": values.get(item["name"]),
                "changed": item["name"] in values
                and values.get(item["name"]) != self._defaults.get(item["name"]),
                "low": item.get("low"),
                "high": item.get("high"),
                "log": bool(item.get("log")),
                "choices": list(item.get("choices") or []),
                "default_position": self.position(item, self._defaults.get(item["name"])),
                "value_position": self.position(item, values.get(item["name"])),
            }
            for item in self.items
        ]


def _improvement_pct(baseline: float | None, value: float | None, direction: str) -> float | None:
    """Positive means better, whichever way the objective points."""
    if baseline is None or value is None or baseline == 0:
        return None
    gain = (baseline - value) if direction == "minimize" else (value - baseline)
    return 100.0 * gain / abs(baseline)


# --------------------------------------------------------------------------
# the projection
# --------------------------------------------------------------------------


class _Run:
    """The files of one run directory, read once, and the views over them."""

    def __init__(
        self,
        directory: Path,
        rows: list[dict[str, Any]],
        usage: list[dict[str, Any]],
        events: list[dict[str, Any]],
        now: datetime,
        *,
        written: list[dict[str, Any]] | None = None,
        reevaluations: Sequence[Mapping[str, Any]] = (),
        holdout_penalty: float = 0.0,
        book: BalanceBook | None = None,
        held: bool = False,
    ) -> None:
        self.directory = directory
        self.book = book
        """The balances of a run that trades measures (`work/balance.json`); `held`: it could not be read."""
        self.held = held
        self.rows = rows
        """Pooled with the best's re-evaluations (`leaderboard.view_rows`)."""
        self.written = rows if written is None else written
        """The rows as written (the veto replayed), which the rounds read."""
        self.reevaluations = list(reevaluations)
        self.holdout_penalty = holdout_penalty
        self._as_of: dict[int, list[dict[str, Any]]] = {}
        self.usage = usage
        self.events = events
        self.now = now
        self.by_id = {str(r.get("id")): r for r in rows}
        self.started = [e for e in events if e.get("type") == "run_started"]
        self.described = self.started[-1] if self.started else {}
        # The last seed row: a run that aborted on its seed evaluates it again
        # when it is run again, and the attempt that worked is the baseline.
        self.seed = next((r for r in reversed(rows) if r.get("operator") == SEED_OPERATOR), None)
        self.space = _Parameters(self.described, self.seed)
        ranked = rank(rows, 1)
        self.best_row = ranked[0] if ranked else None
        self._samples: dict[str, dict[int, float]] | None = None

    # -- objective ---------------------------------------------------------

    def objective(self) -> dict[str, Any]:
        stage = self._per_instance_stage
        normalised = stage is not None and stage.get("normalize") == "baseline"
        return {
            "name": self.described.get("objective"),
            "direction": self.described.get("direction"),
            "known": bool(self.described),
            # With `normalize: baseline` every value of the objective is a mean
            # of per-instance percentages: the baseline is 100 by definition.
            "unit": "% of the baseline, per instance" if normalised else None,
            # Of a trade-off the objective is its first measure.
            **({"tradeoff": True} if self._traded else {}),
        }

    @property
    def _objective_name(self) -> str | None:
        return self.described.get("objective")

    @property
    def _direction(self) -> str:
        return self.described.get("direction") or "maximize"

    @cached_property
    def _traded(self) -> bool:
        """Whether the run trades measures: no score or number says by how much its best is ahead."""
        return bool(self.described.get("measures")) or trades(self.rows)

    @property
    def _final_stage(self) -> str | None:
        for stage in self.described.get("stages") or []:
            if stage.get("final"):
                return stage.get("id")
        return None

    def _objective_of(self, row: Mapping[str, Any] | None) -> float | None:
        if row is None or not self._objective_name:
            return None
        return _number((row.get("kpis") or {}).get(self._objective_name))

    # -- health ------------------------------------------------------------

    def _session_events(self) -> dict[str, list[dict[str, Any]]]:
        sessions: dict[str, list[dict[str, Any]]] = {}
        for event in self.events:
            sessions.setdefault(str(event.get("session")), []).append(event)
        return sessions

    def _elapsed(self, sessions: Mapping[str, list[dict[str, Any]]], live: str | None) -> float:
        """Seconds the run has actually been running, all sessions added up. A
        session that died is counted up to the last thing it managed to write."""
        total = 0.0
        for session, items in sessions.items():
            begin = _parse_ts(items[0].get("ts"))
            end = self.now if session == live else _parse_ts(items[-1].get("ts"))
            if begin and end:
                total += max(0.0, (end - begin).total_seconds())
        return total

    def health(self) -> dict[str, Any]:
        sessions = self._session_events()
        last_session = str(self.events[-1].get("session")) if self.events else None
        last_items = sessions.get(last_session or "", [])
        closing = next(
            (e for e in reversed(last_items) if e.get("type") in TERMINAL_EVENTS), None
        )
        heartbeat = read_heartbeat(self.directory) or {}
        # A run holds `.lock` for as long as it lives and removes it on the way
        # out, so "no lock" is "not running" whatever else is true -- including
        # when the old pid has since been handed to an unrelated process.
        lock = _read_json(self.directory / ".lock") or {}
        lock_pid = int(lock.get("pid") or 0)
        alive = bool(lock_pid) and lock_owner_alive(lock)
        # The pid exists but started after the lock was written: recycled.
        pid_reused = bool(lock_pid) and not alive and pid_alive(lock_pid)
        pid = lock_pid or int(heartbeat.get("pid") or self.described.get("pid") or 0)

        beat_at = _parse_ts(heartbeat.get("ts"))
        beat_age = (self.now - beat_at).total_seconds() if beat_at else None
        interval = _number(heartbeat.get("interval_s")) or 5.0

        in_flight = self._in_flight(last_items) if closing is None and alive else []
        overdue = [
            e for e in in_flight
            if e["timeout_s"] is not None and e["running_s"] > e["timeout_s"] + OVERDUE_GRACE_S
        ]

        if not self.events and not self.rows:
            state, detail = "empty", "nothing has been recorded in this directory yet"
        elif not self.events:
            state = "running" if alive else "unknown"
            detail = (
                "this directory has no event log (written by an older evolvekit); "
                + ("its lock is held by a live process" if state == "running"
                   else "it cannot be told from here how the run ended")
            )
        elif closing is not None:
            kind = closing["type"]
            state = {"run_finished": "finished", "run_interrupted": "interrupted"}.get(
                kind, "crashed"
            )
            reason = str(closing.get("stop_reason"))
            detail = {
                # "stopped on request" says it already; "stopped: stopped on request" stutters.
                "finished": reason if reason.startswith("stopped") else f"stopped: {reason}",
                "interrupted": "interrupted by the user (Ctrl+C); run the same command to resume",
                "crashed": f"crashed: {closing.get('error')}",
            }[state]
        elif not alive:
            state = "crashed"
            detail = (
                f"process {pid} is gone and left no closing event -- its pid now belongs to "
                "another process, started after the run's lock. It was killed, or the "
                "machine went down. Run the same command to resume"
                if pid_reused
                else f"process {pid or '?'} is gone and left no closing event: it was killed, "
                "or the machine went down. Run the same command to resume"
            )
        elif heartbeat_stale(beat_age, interval):
            state = "stalled"
            detail = (
                f"process {pid} is alive but its last heartbeat is {beat_age:.0f} s old: it is "
                "suspended, or the machine slept. A wall-clock-limited evaluation that "
                "was in flight cannot be trusted"
            )
        elif overdue:
            worst = max(overdue, key=lambda e: e["running_s"])
            state = "stalled"
            detail = (
                f"{worst['candidate_id']} has been in stage {worst['stage']} for "
                f"{worst['running_s']:.0f} s against a timeout of {worst['timeout_s']:.0f} s"
            )
        else:
            state = "running"
            detail = f"process {pid} is alive, phase: {heartbeat.get('phase') or 'unknown'}"

        live = last_session if state in ("running", "stalled") else None
        finished = [e for e in self.events if e.get("type") == "eval_finished"]
        # Stopped with the run (its time limit, a stop request) is not failed.
        stopped = [e for e in finished if e.get("abandoned")]
        finished = [e for e in finished if not e.get("abandoned")]
        by_stage: dict[str, dict[str, int]] = {}
        for event in finished:
            slot = by_stage.setdefault(str(event.get("stage")), {"done": 0, "failed": 0})
            slot["failed" if not event.get("ok") else "done"] += 1

        first = self.described.get("first_generation")
        planned = self.described.get("generations_planned")
        last_planned = (first + planned - 1) if isinstance(first, int) and isinstance(planned, int) else None
        done_generations = [
            int(e["generation"]) for e in self.events
            if e.get("type") == "generation_finished" and isinstance(e.get("generation"), int)
        ]
        current = heartbeat.get("generation") if live else None
        if current is None:
            current = max(
                [int(r.get("generation", 0)) for r in self.rows if isinstance(r.get("generation"), int)]
                + done_generations,
                default=None,
            )

        stage_now = (
            self._stage_in_progress(last_items, in_flight) if closing is None and alive else None
        )
        elapsed = self._elapsed(sessions, live)
        open_typical = (stage_now or {}).get("typical_run_s")
        over_s, over_of_s = self._over_limit(in_flight)
        health = {
            "state": state,
            "detail": detail,
            "pid": pid or None,
            "pid_alive": alive,
            "phase": heartbeat.get("phase"),
            "heartbeat_age_s": beat_age,
            "heartbeat_interval_s": interval if heartbeat else None,
            "stop_reason": closing.get("stop_reason") if closing else None,
            "sessions": len(sessions),
            "resumed": len(sessions) > 1 or bool(self.described.get("resumed")),
            "started_at": self.events[0].get("ts") if self.events else None,
            "last_event_at": self.events[-1].get("ts") if self.events else None,
            "elapsed_s": elapsed,
            "generation": {
                "current": current,
                "last_finished": max(done_generations, default=None),
                "last_planned": last_planned,
            },
            "evaluations": {
                "done": sum(1 for e in finished if e.get("ok")),
                "cached": sum(1 for e in finished if e.get("ok") and e.get("cached")),
                "failed": sum(1 for e in finished if not e.get("ok")),
                "total": len(finished),
                "in_flight": len(in_flight),
                # Started and never finished: stopped with the run, or cut off
                # by a session that ended without a word. Paid for, not failed.
                "abandoned": self._abandoned(sessions, live) + len(stopped),
                "by_stage": by_stage,
                "failure_reasons": self._failure_reasons(finished),
            },
            "in_flight": in_flight,
            "host": self._host_load(finished),
            "stage": stage_now,
            "eta": self._budget_capped(self._eta(last_planned, done_generations, live is not None, stage_now), elapsed),
            "limits": self._limits(last_planned, done_generations, elapsed),
            "longest": self._longest(in_flight),
            "over_limit_s": over_s,
            "over_limit_of_s": over_of_s,
            "quiet_s": self._quiet_s(sessions.get(live, []) if live else None),
            "typical_run_s": open_typical if open_typical is not None else self._last_typical_run_s(),
        }
        health["note"] = life_note(health)
        return health

    @staticmethod
    def _longest(in_flight: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
        """The run in flight with the largest share of its own limit, else the
        one running longest."""
        if not in_flight:
            return None
        limited = [f for f in in_flight if f.get("timeout_s")]
        pick = (
            max(limited, key=lambda f: f["running_s"] / f["timeout_s"])
            if limited else max(in_flight, key=lambda f: f["running_s"])
        )
        return {"running_s": pick["running_s"], "timeout_s": pick.get("timeout_s")}

    @staticmethod
    def _over_limit(in_flight: Sequence[Mapping[str, Any]]) -> tuple[float | None, float | None]:
        """By how much the worst run in flight is past its own limit, and that
        limit; `(None, None)` when none is."""
        past, limit = max(((f["running_s"] - f["timeout_s"], f["timeout_s"]) for f in in_flight if f.get("timeout_s")),
                          default=(0.0, None))
        return (past, limit) if past > 0 else (None, None)

    def _quiet_s(self, items: Sequence[Mapping[str, Any]] | None) -> float | None:
        """Seconds since the live session last finished a run, or since its
        first event when it has finished none."""
        if items is None:
            return None
        finished = next((e for e in reversed(items) if e.get("type") == "eval_finished"), None)
        since = _parse_ts((finished or items[0]).get("ts"))
        return max(0.0, (self.now - since).total_seconds()) if since else None

    def _last_typical_run_s(self) -> float | None:
        """The typical run of the last stage that has one."""
        for stage in reversed(self.described.get("stages") or []):
            typical = self._typical_run_s(stage.get("id"))
            if typical is not None:
                return typical
        return None

    def _budget_capped(self, eta: dict[str, Any], elapsed_s: float) -> dict[str, Any]:
        """The generations' estimate, unless `budget.max_hours` ends the run
        sooner -- which is how a time-planned run (the app's) stops."""
        cap = _number((self.described.get("budget") or {}).get("max_hours"))
        seconds = _number(eta.get("seconds"))
        if cap is None or seconds is None:
            return eta
        left = max(0.0, cap * 3600.0 - elapsed_s)
        if left >= seconds:
            return eta
        durations = self._generation_durations()
        return {**eta, "seconds": left,
                "spread_s": median(durations) if len(durations) > 1 else None,  # it ends within a round of its time
                "at": datetime.fromtimestamp(self.now.timestamp() + left, timezone.utc).isoformat(timespec="seconds"),
                "basis": f"the time budget (budget.max_hours, {cap:g} h) ends the run before its last planned generation"}

    def _stage_in_progress(
        self, items: Sequence[Mapping[str, Any]], in_flight: Sequence[Mapping[str, Any]]
    ) -> dict[str, Any] | None:
        """The stage the live session is in the middle of: how many of its runs
        are done, and how long the rest should take. A generation of a slow
        solver is hours; without this it is a progress bar with no length."""
        opened: Mapping[str, Any] | None = None
        for event in items:
            if event.get("type") == "stage_started":
                opened = event
            elif event.get("type") == "stage_finished":
                opened = None
        if opened is None:
            return None
        stage, private = opened.get("stage"), bool(opened.get("private"))
        candidates = [str(c) for c in opened.get("candidates") or []]
        per_candidate = int(opened.get("runs_per_candidate") or 1)
        workers = max(1, int(opened.get("workers") or 1))
        done: dict[str, set] = {c: set() for c in candidates}
        out: set[str] = set()   # failed for good: their remaining runs are never started
        failed_runs: dict[tuple, str] = {}
        for event in items:
            if (
                event.get("type") != "eval_finished" or event.get("stage") != stage
                or bool(event.get("private")) != private or int(event.get("seq") or 0) < int(opened.get("seq") or 0)
            ):
                continue
            cid, run = str(event.get("candidate_id")), (event.get("instance"), event.get("seed"))
            if cid not in done:
                continue
            if event.get("ok"):
                done[cid].add(run)
                failed_runs.pop((cid, run), None)
            else:
                failed_runs[(cid, run)] = cid
        flying = {(str(f.get("candidate_id")), (f.get("instance"), f.get("seed"))) for f in in_flight}
        out = {cid for key, cid in failed_runs.items() if key not in flying}
        out |= {  # raced out: their remaining runs are never started either
            str(e.get("candidate_id")) for e in items
            if e.get("type") == "raced_out" and e.get("stage") == stage
            and int(e.get("seq") or 0) >= int(opened.get("seq") or 0)
        }
        runs_done = sum(len(runs) for runs in done.values())
        left = sum(per_candidate - len(runs) for cid, runs in done.items() if cid not in out)
        typical = self._typical_run_s(stage)
        remaining = None
        if typical is not None:
            in_progress = sum(max(0.0, typical - float(f.get("running_s") or 0.0)) for f in in_flight)
            unstarted = max(0, left - len(in_flight))
            remaining = (in_progress + unstarted * typical) / workers
        return {
            "id": stage,
            "private": private,
            "since": opened.get("ts"),
            "candidates": len(candidates),
            "candidates_out": len(out),
            "runs_planned": per_candidate * len(candidates),
            "runs_done": runs_done,
            "runs_left": left,
            "workers": workers,
            "typical_run_s": typical,
            "remaining_s": remaining,
        }

    def _typical_run_s(self, stage: Any) -> float | None:
        """The median duration of this stage's successful runs so far. For a
        time-limited solver that is the time limit, to within a second."""
        durations = [
            float(e["duration_s"]) for e in self.events
            if e.get("type") == "eval_finished" and e.get("ok") and e.get("stage") == stage
            and not e.get("cached")  # a lookup took no time and says nothing about a run
            and _number(e.get("duration_s")) is not None
        ]
        return median(durations) if durations else None

    def _host_load(self, finished: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Was the machine busy with something else while evaluations ran?

        Each run records the busy share of all logical CPUs over its lifetime.
        What this run's own workers explain is `workers / cpus` (for a
        single-threaded solver); a run that saw clearly more than both that and
        its stage's typical value shared the machine with something. For a
        time-limited solver that is a worse score for no fault of the candidate.
        """
        cpus = self.described.get("cpus")
        measured = [
            e for e in finished
            if not e.get("cached") and _number(e.get("host_busy")) is not None
            # Starting a process and the timer's granularity dominate a short
            # run: fifteen 0.15 s runs on a quiet machine read 0.13 to 0.41.
            and (_number(e.get("duration_s")) or 0.0) >= HOST_LOAD_MIN_RUN_S
        ]
        if not isinstance(cpus, int) or cpus < 1 or not measured:
            return {"available": False, "flagged": 0, "stages": []}
        margin = max(0.08, 0.75 / cpus)  # about one more busy logical CPU
        workers = {s.get("id"): int(s.get("workers") or 1) for s in self.described.get("stages") or []}
        stages, flagged_total, examples = [], 0, []
        for stage_id in dict.fromkeys(str(e.get("stage")) for e in measured):
            values = [(e, float(e["host_busy"])) for e in measured if str(e.get("stage")) == stage_id]
            explained = min(1.0, workers.get(stage_id, 1) / cpus)
            typical = median(v for _, v in values)
            threshold = max(explained, typical) + margin
            flagged = [(e, v) for e, v in values if v > threshold]
            flagged_total += len(flagged)
            examples += [
                {"candidate_id": e.get("candidate_id"), "stage": stage_id, "instance": e.get("instance"),
                 "seed": e.get("seed"), "host_busy": v, "ts": e.get("ts")}
                for e, v in flagged[-5:]
            ]
            stages.append({
                "id": stage_id, "n": len(values), "explained": explained, "typical": typical,
                "flagged": len(flagged),
                "busier_throughout": typical > explained + margin,
            })
        return {
            "available": True,
            "cpus": cpus,
            "margin": margin,
            "flagged": flagged_total,
            "measured": len(measured),
            "stages": stages,
            "examples": examples[-8:],
            "why": (
                "the share of all logical CPUs that were busy during each evaluator run, against "
                "what this run's workers explain. For a time-limited solver, other work on the "
                "machine is a worse score for no fault of the candidate"
            ),
        }

    @staticmethod
    def _failure_reasons(finished: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Failures counted by stage and message, most frequent first: ten
        crashes with one exit code are one problem, not ten."""
        counts: dict[tuple[str, str], int] = {}
        for event in finished:
            if not event.get("ok"):
                key = (str(event.get("stage")), str(event.get("failure") or "failed"))
                counts[key] = counts.get(key, 0) + 1
        return [
            {"stage": stage, "failure": failure, "count": count}
            for (stage, failure), count in sorted(counts.items(), key=lambda kv: -kv[1])
        ]

    def _open_evaluations(self, items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        open_: dict[tuple, dict[str, Any]] = {}
        for event in items:
            key = (
                event.get("candidate_id"), event.get("stage"), event.get("seed"),
                event.get("private"), event.get("instance"), event.get("attempt"),
            )
            if event.get("type") == "eval_started":
                open_[key] = dict(event)
            elif event.get("type") == "eval_finished":
                open_.pop(key, None)
        return list(open_.values())

    def _in_flight(self, items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        result = []
        for event in self._open_evaluations(items):
            since = _parse_ts(event.get("ts"))
            result.append(
                {
                    "candidate_id": event.get("candidate_id"),
                    "stage": event.get("stage"),
                    "instance": event.get("instance"),
                    "attempt": event.get("attempt"),
                    "seed": event.get("seed"),
                    "private": bool(event.get("private")),
                    "since": event.get("ts"),
                    "running_s": (self.now - since).total_seconds() if since else 0.0,
                    "timeout_s": _number(event.get("timeout_s")),
                }
            )
        return result

    def _abandoned(self, sessions: Mapping[str, list[dict[str, Any]]], live: str | None) -> int:
        """Evaluations that were started and never finished because their
        session ended first. That work was paid for and lost."""
        return sum(
            len(self._open_evaluations(items))
            for session, items in sessions.items()
            if session != live
        )

    def _generation_durations(self) -> list[float]:
        return [
            float(e["duration_s"]) for e in self.events
            if e.get("type") == "generation_finished"
            and int(e.get("generation") or 0) > 0
            and _number(e.get("duration_s")) is not None
        ]

    def _eta(
        self,
        last_planned: int | None,
        done: Sequence[int],
        live: bool,
        stage: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not live:
            return {"seconds": None, "at": None, "spread_s": None, "basis": "the run is not running"}
        if last_planned is None:
            return {"seconds": None, "at": None, "spread_s": None, "basis": "the plan is unknown"}
        remaining = last_planned - max(done, default=0)
        durations = self._generation_durations()
        if remaining <= 0:
            return {"seconds": 0.0, "at": None, "spread_s": None, "basis": "the last planned generation has finished"}
        if not durations:
            left = _number((stage or {}).get("remaining_s"))
            return {
                "seconds": None,
                "at": None,
                "spread_s": None,
                "stage_seconds": left,
                "basis": (
                    f"{remaining} generation(s) to go; none has finished yet, so there is nothing to "
                    "extrapolate the run from"
                    + (f". The stage in progress has about {left:.0f} s left" if left is not None else "")
                ),
            }
        typical = median(durations)
        seconds = typical * remaining
        basis = (
            f"{remaining} generation(s) to go x the median of {len(durations)} finished "
            f"({typical:.0f} s)"
        )
        started = [e for e in self.events if e.get("type") == "generation_started"]
        current = started[-1] if started else None
        if current is not None and int(current.get("generation") or 0) not in done:
            # The generation in progress is not a whole one any more: what is
            # left of it is the larger of "the median minus what it has used"
            # and what its current stage still has to run.
            began = _parse_ts(current.get("ts"))
            used = (self.now - began).total_seconds() if began else 0.0
            left = max(0.0, typical - used, float((stage or {}).get("remaining_s") or 0.0))
            seconds = typical * (remaining - 1) + left
            basis = (
                f"{left:.0f} s left of the generation in progress, then {remaining - 1} more x the "
                f"median of {len(durations)} finished ({typical:.0f} s)"
            )
        return {
            "seconds": seconds,
            "at": datetime.fromtimestamp(self.now.timestamp() + seconds, timezone.utc).isoformat(timespec="seconds"),
            "spread_s": round_spread_s(durations, remaining),
            "basis": basis + ". An upper bound on the plan: a stop rule can end it sooner",
        }

    def _limits(self, last_planned: int | None, done: Sequence[int], elapsed_s: float = 0.0) -> list[dict[str, Any]]:
        """How far along each stopping criterion is."""
        limits: list[dict[str, Any]] = []
        if last_planned is not None:
            limits.append({"name": "generations", "used": max(done, default=0), "cap": last_planned, "unit": ""})
        budget = self.described.get("budget") or {}
        if _number(budget.get("max_hours")) is not None:
            # Active time across sessions, as the run itself counts it.
            limits.append({"name": "budget.max_hours", "used": elapsed_s / 3600.0, "cap": budget["max_hours"], "unit": "hours"})
        usd = sum(float(u.get("usd", 0.0) or 0.0) for u in self.usage)
        tokens = sum(int(u.get("input_tokens", 0) or 0) + int(u.get("output_tokens", 0) or 0) for u in self.usage)
        if _number(budget.get("max_usd")) is not None:
            limits.append({"name": "budget.max_usd", "used": usd, "cap": budget["max_usd"], "unit": "USD"})
        if _number(budget.get("max_tokens")) is not None:
            limits.append({"name": "budget.max_tokens", "used": tokens, "cap": budget["max_tokens"], "unit": "tokens"})
        final = self._final_stage
        if final and _number(budget.get("max_full_evals_per_day")) is not None:
            today = self.now.date().isoformat()
            # The cap counts candidates admitted to the final stage, however many
            # runs (seeds, instances, retries) that turns into.
            used = len({
                e.get("candidate_id") for e in self.events
                if e.get("type") == "eval_started" and e.get("stage") == final
                and not e.get("private") and str(e.get("ts", ""))[:10] == today
            })
            limits.append({"name": "budget.max_full_evals_per_day", "used": used, "cap": budget["max_full_evals_per_day"], "unit": "today"})
        stop = self.described.get("stop") or {}
        if _number(stop.get("patience")) is not None:
            limits.append({"name": "stop.patience", "used": self._flat_generations(stop.get("epsilon")), "cap": stop["patience"], "unit": "flat generations"})
        return limits

    def _flat_generations(self, configured: Any) -> int:
        """The stop policy's own flat count, from the last `generation_finished`
        event (`flat_generations`, with the epsilon it used as `stop_epsilon`).
        A run whose events predate it: the series read with the configured
        epsilon, or the automatic one's floor (1e-6) when it is automatic."""
        last = next((e for e in reversed(self.events) if e.get("type") == "generation_finished"), None)
        recorded = None if last is None else last.get("flat_generations")
        if isinstance(recorded, int) and not isinstance(recorded, bool):
            return recorded
        epsilon = _number(configured)
        if epsilon is None:
            epsilon = 1e-6
        flat = 0
        for point in self._series(epsilon):
            flat = 0 if point.improved else flat + 1
        return flat

    def _series(self, epsilon: float) -> list[Any]:
        """The economics series the search's stop policy reads (`economics.series`):
        the rows as written, each re-evaluation of the best from its round on."""
        return series(self.written, self.usage, window=DEFAULT_WINDOW, epsilon=epsilon,
                      reevaluations=self.reevaluations, holdout_penalty=self.holdout_penalty)

    def _rows_as_of(self, generation: int) -> list[dict[str, Any]]:
        """The rows as they stood at the end of round `generation`: pooled with
        the re-evaluations made up to it (earlier rounds keep their values)."""
        count = sum(1 for e in self.reevaluations if _round_of(e) <= generation)
        if count == len(self.reevaluations):
            return self.rows
        if count not in self._as_of:
            self._as_of[count] = view_rows(self.written, self.reevaluations[:count],
                                           holdout_penalty=self.holdout_penalty)
        return self._as_of[count]

    # -- progress ----------------------------------------------------------

    def _objective_samples(self) -> dict[str, dict[Any, float]]:
        """`{candidate: {run: objective}}` from the final stage's public runs:
        the individual draws behind each mean, which is where the noise shows.
        A run is a seed -- or, on a per-instance stage, an `(instance, seed)`."""
        if self._samples is not None:
            return self._samples
        samples: dict[str, dict[Any, float]] = {}
        name, final = self._objective_name, self._final_stage
        for event in self.events:
            if event.get("type") != "eval_finished" or not event.get("ok") or event.get("private"):
                continue
            if final is not None and event.get("stage") != final:
                continue
            value = _number((event.get("kpis") or {}).get(name)) if name else None
            if value is None:
                continue
            seed = int(event.get("seed") or 0)
            run = (str(event["instance"]), seed) if event.get("instance") is not None else seed
            samples.setdefault(str(event.get("candidate_id")), {})[run] = value
        self._samples = samples
        return samples

    @property
    def _per_instance_stage(self) -> Mapping[str, Any] | None:
        """The final stage's description, when it runs once per instance."""
        for stage in self.described.get("stages") or []:
            if stage.get("final") and stage.get("instances"):
                return stage
        return None

    def _draws(self, candidate_id: str) -> list[float] | None:
        """The values whose spread is this candidate's uncertainty, in the
        objective's own units -- or `None` when there is no honest one.

        On a per-instance stage the runs are *different instances*; their raw
        spread is the difference between instances, which is no noise at all.
        With `normalize: baseline` the objective is a mean of per-instance
        percentages, and those are the draws. Without it the objective is a
        mean over scales, and nothing scale-free has the objective's units.
        """
        samples = self._objective_samples()
        draws = samples.get(candidate_id, {})
        stage = self._per_instance_stage
        if stage is None:
            return list(draws.values())
        baseline = self._per_instance(str((self.seed or {}).get("id")))
        if stage.get("normalize") != "baseline" or not baseline:
            return None
        by_instance: dict[str, list[float]] = {}
        for (instance, _seed), value in draws.items():
            by_instance.setdefault(instance, []).append(value)
        return [
            100.0 * fmean(values) / fmean(baseline[instance])
            for instance, values in by_instance.items()
            if baseline.get(instance) and fmean(baseline[instance]) > 0
        ]

    def _measured(self, row: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        draws = self._draws(str(row.get("id")))
        spread = _spread(draws) if draws is not None else {
            "n": len(self._objective_samples().get(str(row.get("id")), {})), "sd": None, "sem": None,
        }
        return {
            "id": row.get("id"),
            "generation": row.get("generation"),
            "score": _number(row.get("score")),
            "fitness": fitness_of(row),
            "objective": self._objective_of(row),
            "n": spread["n"],
            "sd": spread["sd"],
            "sem": spread["sem"],
        }

    def _verdict(self, baseline: Mapping[str, Any] | None, best: Mapping[str, Any] | None) -> dict[str, Any]:
        """Is the improvement more than the dice? A paired comparison over the
        seeds both candidates were run on -- the same seeds, so most of what
        the instance and the seed contribute cancels out."""
        if self._traded:
            return {"verdict": "none", "why": TRADED}
        if not baseline or not best or baseline.get("id") == best.get("id"):
            return {"verdict": "none", "why": "the best candidate is the baseline"}
        samples = self._objective_samples()
        a, b = samples.get(str(baseline["id"]), {}), samples.get(str(best["id"]), {})
        shared = sorted(set(a) & set(b), key=str)
        if self._per_instance_stage is not None and len(shared) >= 2:
            return self._verdict_per_instance(a, b, shared)
        if len(shared) < 2:
            return {
                "verdict": "unknown",
                "why": (
                    "each score is a single evaluator run, so there is no spread to judge it "
                    "against. Set `seeds: N` on the final stage, or confirm on fresh seeds"
                ),
                "n": len(shared),
            }
        sign = 1.0 if self._direction == "minimize" else -1.0
        summary = paired_summary(per_instance_means({s: sign * (a[s] - b[s]) for s in shared}))
        if summary["n"] < 2:  # runs that name one instance, on a stage not described per instance
            return {
                "verdict": "unknown",
                "why": "fewer than two instances to compare: one instance run many times is one case",
                "n": summary["n"],
            }
        verdict, clear, worse = _judged(summary)
        low, high = summary["ci95"]
        return {
            "verdict": verdict,
            "why": (
                f"paired over {summary['n']} case(s): mean gain {summary['mean']:.6g}, "
                f"95 % interval {low:.6g} to {high:.6g}" + (_noise_note(clear, worse))
                + ". These are the seeds the search selected on, so even a clear "
                "result is optimistic until it is confirmed on seeds it never saw"
            ),
            "n": summary["n"],
            "mean_gain": summary["mean"],
            "sd_gain": summary["sd"],
            "ci95": summary["ci95"],
        }

    def _verdict_per_instance(
        self, a: Mapping[Any, float], b: Mapping[Any, float], shared: Sequence[Any]
    ) -> dict[str, Any]:
        """Paired over instances: each `(instance, seed)` gain is the log ratio
        to the baseline's value on that same run -- so a large instance and a
        small one count alike, and halving and doubling are one step either
        way -- averaged over the seeds within its instance, as `confirm` does;
        the mean and the interval are shown in percent of the baseline. A run
        with a value of 0 or below on either side has no log ratio and is left
        out. The instance is the case: one instance run on many seeds is one
        case, not many."""
        direction = "minimize" if self._direction == "minimize" else "maximize"
        gains = {
            run: gain for run in shared
            if (gain := log_gain(a[run], b[run], direction)) is not None
        }
        summary = paired_summary(per_instance_means(gains))
        if summary["n"] < 2:
            return {
                "verdict": "unknown",
                "why": "fewer than two instances to compare: one instance run many times is one case",
                "n": summary["n"],
            }
        verdict, clear, worse = _judged(summary)  # on the log interval: the same side of zero as in percent
        mean = pct_from_log(summary["mean"], direction)
        low, high = (pct_from_log(end, direction) for end in summary["ci95"])
        return {
            "verdict": verdict,
            "why": (
                f"paired over {len(gains)} shared run(s) on {summary['n']} instance(s): mean gain "
                f"{mean:.6g} % per instance, 95 % interval {low:.6g} to {high:.6g} %"
                + (_noise_note(clear, worse))
                + ". These are the instances and seeds the search selected on, so even a clear "
                "result is optimistic until it is confirmed on seeds it never saw"
            ),
            "n": summary["n"],
            "unit": "percent of the baseline (from log ratios), per instance",
            "mean_gain": mean,
            "ci95": [low, high],
            # The spread is on the log scale: kept there, never beside the percent figures.
            "log": {"mean_gain": summary["mean"], "sd_gain": summary["sd"], "ci95": summary["ci95"]},
        }

    def progress(self) -> dict[str, Any]:
        baseline, best = self._measured(self.seed), self._measured(self.best_row)
        direction, traded = self._direction, self._traded
        per_generation = []
        running: Mapping[str, Any] | None = None
        generations = sorted({int(r.get("generation", 0)) for r in self.rows if isinstance(r.get("generation"), int)})
        for generation in generations:
            if self.reevaluations:
                # As the search saw it at the end of the round: its best among
                # the rows of this round or earlier, pooled as of then.
                running = None
                for row in self._rows_as_of(generation):
                    if not isinstance(row.get("generation"), int) or row["generation"] > generation:
                        continue
                    if not competes(row) or fitness_of(row) is None:
                        continue
                    if running is None or fitness_of(row) > fitness_of(running):
                        running = row
            else:
                for row in self.rows:
                    if row.get("generation") != generation or not competes(row) or fitness_of(row) is None:
                        continue
                    if running is None or fitness_of(row) > fitness_of(running):
                        running = row
            measured = self._measured(running)
            per_generation.append(
                {
                    "generation": generation,
                    "elapsed_s": self._elapsed_at_generation_end(generation),
                    "best_id": measured["id"] if measured else None,
                    "best_fitness": measured["fitness"] if measured else None,
                    "best_objective": measured["objective"] if measured else None,
                    "sem": measured["sem"] if measured else None,
                    "improvement_pct": None if traded else _improvement_pct(
                        baseline["objective"] if baseline else None,
                        measured["objective"] if measured else None,
                        direction,
                    ),
                }
            )
        return {
            "baseline": baseline,
            "best": best,
            "improvement": {
                "pct": None if traded else _improvement_pct(
                    baseline["objective"] if baseline else None,
                    best["objective"] if best else None,
                    direction,
                ),
                "objective_abs": (
                    None if traded or not baseline or not best or baseline["objective"] is None or best["objective"] is None
                    else (baseline["objective"] - best["objective"]) * (1 if direction == "minimize" else -1)
                ),
                "score_abs": (
                    None if not baseline or not best or baseline["fitness"] is None or best["fitness"] is None
                    else best["fitness"] - baseline["fitness"]
                ),
                **self._verdict(baseline, best),
            },
            "series": per_generation,
            "generations": self._generation_ribbon(per_generation),
            "spread": self._spread_basis(),
            "screening": self._screening_agreement(),
            "levels": self._levels(),
            "noise": self._noise(),
            "tradeoff": self._tradeoff(),
        }

    def _tradeoff(self) -> dict[str, Any]:
        """`evaluate.score.measures`: the curve, i.e. the combinations with
        full data no other beats on every measure beyond the noise, the best
        gain on each measure over it against the starting point, and both as
        they grew round by round. Rows are judged as the search and
        `tradeoff.json` judge them (`BalanceBook.progress`); `gain` is in the
        measure's `unit`, positive when better. No number of it is a score."""
        def nothing(why: str) -> dict[str, Any]:
            return self._with_picks({"available": False, "why": why, "measures": [], "curve": 0, "ids": [], "best": {},
                                     "series": []})

        if not self._traded:
            return {"available": False, "why": "the run trades no measures (evaluate.score.measures)", "measures": [],
                    "curve": 0, "ids": [], "best": {}, "series": []}
        if self.held:
            return nothing(HELD_OPEN)
        unfinished = "the starting point has not finished the full cases yet"
        if self._session_ended:
            seed = self.seed or {}
            broke = seed.get("gated") and not (seed.get("rejected") or seed.get("last_failure"))
            unfinished = ("the starting point breaks a limit of the study" if broke else
                          "the run ended before the starting point had finished the full cases")
        if not any(row.get("stage_measures") for row in self.rows):
            return nothing(unfinished)
        book = self.book
        if book is None:
            return nothing("the run's balances (work/balance.json) are not on record, so its scores have no one scale and "
                           "are not shown")
        if book.view is None or book.start is None:
            return nothing(unfinished)
        book = book.of(described_measures(self.described.get("measures") or []), self._final_stage)
        if book is None:
            return nothing("the run's balances (work/balance.json) are of other measures than the run's")
        measures, start = book.measures, book.start
        gains, rounds = book.progress(self.rows, noise=Noise.load(self.directory / "work" / NOISE_FILE))

        def pct(m: Measure, ids: Sequence[str]) -> float | None:
            return pct_of(max((gains[i][m.kpi] for i in ids), default=None), m, start)

        ids = rounds[-1][1] if rounds else ()
        kpis, best = [m.kpi for m in measures], {}
        for k, m in enumerate(measures):
            if ids:  # of equal ones the one ahead on the next measure, as `tradeoff.suggested` names an end
                end = max(ids, key=lambda i: tuple(gains[i][kpi] for kpi in kpis[k:] + kpis[:k]))
                gain_pct = pct(m, [end])
                best[m.kpi] = {"id": end, "gain": gain_pct if unit_of(m, start) == "log" else gains[end][m.kpi],
                               "gain_pct": gain_pct}
        return self._with_picks({
            "available": True,
            "why": "the combinations with full data that no other beats on every measure, beyond the noise; gains are "
                   "against the starting point",
            "measures": [
                {"kpi": m.kpi, "says": m.says or m.kpi, "direction": m.direction,
                 "unit": "%" if unit_of(m, start) == "log" else m.unit, "compared": unit_of(m, start)}
                for m in measures
            ],
            "curve": len(ids),
            "ids": list(ids),
            "best": best,
            "series": [
                {"generation": number, "curve": len(on), "changed": self._curve_changed(number),
                 "best_gain_pct": {m.kpi: pct(m, on) for m in measures}}
                for number, on in rounds
            ],
        })

    def _with_picks(self, found: dict[str, Any]) -> dict[str, Any]:
        """`found` with `picks`, the picks of the study the run is in (its `picks.json`, two folders up,
        `harness.picks`): `{"allowed", "used": [{"n", "id", "decision", "comparison"}]}`; `null` when the
        file cannot be read, and absent while it lists none. Every entry, also one that spent none of the
        held-back cases the study holds now: this document reads no case, so how many picks count and are left
        is the verdict's (`picks.counting`), never `allowed` minus this list."""
        from evolvekit.confirm import PICKS_ALLOWED
        from evolvekit.harness import picks

        try:
            entries = picks.entries(self.directory.parent.parent)
        except picks.LedgerUnreadable:
            return {**found, "picks": None}
        if entries:
            found["picks"] = {"allowed": PICKS_ALLOWED,
                              "used": [{key: entry.get(key) for key in ("n", "id", "decision", "comparison")}
                                       for entry in entries]}
        return found

    def _curve_changed(self, generation: int) -> bool | None:
        """Whether a round added to the trade-off beyond the noise, as its
        event says it, else as the book has it (a run killed in between);
        None while the round is not closed."""
        said = self._curve_flags.get(generation)
        return said if said is not None or self.book is None else self.book.changed(generation)

    @cached_property
    def _curve_flags(self) -> dict[int, bool]:
        """`generation -> curve_changed`, by the last event of each round that has it."""
        return {
            event["generation"]: event["curve_changed"] for event in self.events
            if event.get("type") == "generation_finished" and isinstance(event.get("curve_changed"), bool)
        }

    def _noise(self) -> dict[str, Any]:
        """The run's noise estimate at the final stage (`work/noise.json`,
        `evaluate/noise.py`): per measure the one-side noise of one run the
        search's comparisons read, the across-seed one, the relative one, and
        where it came from. No file: `source: none`, nothing measured."""
        final = self._final_stage
        described = next(
            (s for s in self.described.get("stages") or [] if isinstance(s, Mapping) and s.get("id") == final), {}
        )
        seeds = described.get("seeds")
        runs = seeds if isinstance(seeds, int) and not isinstance(seeds, bool) and seeds >= 1 else 1
        return {"stage": final, **run_noise(self.directory, final)[1], "runs_per_candidate": runs}

    def _levels(self) -> dict[str, Any]:
        """`evaluate.score.levels`, level by level: the baseline against the
        best, the difference in tolerance steps from the seed's value (the
        steps the score counts), and which level decides. A run that ranks by
        one objective says so."""
        described = [
            dict(item) for item in self.described.get("levels") or []
            if isinstance(item, Mapping) and item.get("kpi")
        ]
        if not described:
            return {
                "available": False,
                "levels": [],
                "why": "the run ranks by one objective, not by goals in order of importance (evaluate.score.levels)",
            }
        anchor = (_read_json(self.directory / "work" / "levels.json") or {}).get(self._final_stage or "") or {}
        tolerances = anchor.get("tolerances") or {}
        base_kpis = (self.seed or {}).get("kpis") or {}
        best_kpis = (self.best_row or {}).get("kpis") or {}
        rows, deciding, parts = [], None, []
        for index, level in enumerate(described):
            kpi, last = str(level["kpi"]), index == len(described) - 1
            sign = 1.0 if level.get("direction") == "maximize" else -1.0
            base, best = _number(base_kpis.get(kpi)), _number(best_kpis.get(kpi))
            difference = best - base if base is not None and best is not None else None
            tolerance_abs = None if last else _number(tolerances.get(kpi))
            steps = state = None
            if difference is not None and last:
                gain = sign * difference
                state = "better" if gain > 0 else "worse" if gain < 0 else "equal"
            elif difference is not None and tolerance_abs:
                steps = int(max(-LEVEL_STEPS, min(LEVEL_STEPS, round(sign * difference / tolerance_abs))))
                state = "better" if steps > 0 else "worse" if steps < 0 else "equal"
            pct = _improvement_pct(base, best, str(level.get("direction")))
            rows.append({
                "level": index + 1, "kpi": kpi, "direction": level.get("direction"),
                "tolerance": level.get("tolerance"), "relative": bool(level.get("relative")),
                "tolerance_abs": tolerance_abs, "baseline": base, "best": best, "difference": difference,
                "difference_pct": 100.0 * difference / abs(base) if difference is not None and base else None,
                "improvement_pct": pct, "steps": steps, "state": state,
            })
            if deciding is None and state is not None:
                if state == "equal" and not last:
                    tolerance = level.get("tolerance")
                    within = f"{100 * tolerance:g} %" if level.get("relative") else f"{tolerance:g}"
                    parts.append(f"equal on level {index + 1} ({kpi}, within {within})")
                elif state != "equal":
                    deciding = index + 1
                    change = f"{pct:+.2f} %" if pct is not None else f"{sign * difference:+.6g}"
                    parts.append(f"{state} on level {index + 1} ({kpi}, {change})")
                else:
                    parts.append(f"equal on level {index + 1} ({kpi}) as well")
        if self.best_row is None or self.seed is None:
            verdict = "nothing has finished the final stage yet"
        elif self.best_row.get("id") == self.seed.get("id"):
            verdict = "the best candidate is the baseline"
        else:
            verdict = ", ".join(parts) or "not comparable: a level's value is missing"
        saturated = self._saturated(described, anchor)
        return {
            "available": True,
            "levels": rows,
            "deciding": deciding,
            "verdict": verdict,
            "saturated": saturated,
            "warning": (
                f"{len(saturated)} candidate(s) differ from the seed by more than {LEVEL_STEPS:,} tolerance "
                "steps on a level. Beyond that the steps saturate and such candidates can tie: widen that "
                "level's tolerance"
                if saturated else None
            ),
            "why": (
                "a level is compared in steps of its tolerance, counted from the seed's value; the first "
                "level that is not in the seed's step decides"
            ),
        }

    def _saturated(self, described: Sequence[Mapping[str, Any]], anchor: Mapping[str, Any]) -> list[str]:
        """Competing candidates more than K steps from the seed on some level."""
        values, tolerances = anchor.get("values") or {}, anchor.get("tolerances") or {}
        found = []
        for row in self.rows:
            if not competes(row):
                continue
            kpis = row.get("kpis") or {}
            for level in described[:-1]:
                kpi = str(level["kpi"])
                tolerance, base, value = _number(tolerances.get(kpi)), _number(values.get(kpi)), _number(kpis.get(kpi))
                if tolerance and base is not None and value is not None and abs(value - base) / tolerance >= LEVEL_STEPS:
                    found.append(str(row.get("id")))
                    break
        return found

    def _elapsed_at_generation_end(self, generation: int) -> float | None:
        """Evaluation wall clock spent when `generation` finished: the sum of the
        generations' own durations, so that a night between two sessions does
        not count. What a slow run is paid in is hours, not generations."""
        durations = self._durations_by_generation
        if generation not in durations:
            return None
        return sum(sum(values) for g, values in durations.items() if g <= generation)

    @cached_property
    def _durations_by_generation(self) -> dict[int, list[float]]:
        """`generation -> [duration_s, ...]` from every `generation_finished`
        event (a resumed generation can finish in two sessions). Read once per
        document, not once per generation."""
        durations: dict[int, list[float]] = {}
        for event in self.events:
            if event.get("type") != "generation_finished" or not isinstance(event.get("generation"), int):
                continue
            value = _number(event.get("duration_s"))
            durations.setdefault(event["generation"], []).extend([value] if value is not None else [])
        return durations

    @cached_property
    def _session_ended(self) -> bool:
        """Whether the last session said how it ended (finished, interrupted,
        crashed) -- as opposed to still running, or killed without a word."""
        for event in reversed(self.events):
            if event.get("type") in TERMINAL_EVENTS:
                return True
            if event.get("type") == "run_started":
                return False
        return False

    @cached_property
    def _finished_by_candidate(self) -> dict[str, list[Mapping[str, Any]]]:
        """Every `eval_finished` event, by candidate id, read once. The views
        that look at one candidate at a time used to scan the whole event log
        per candidate: 33 s per document at 2,900 candidates, rebuilt about
        once a second while a dashboard is open -- inside the run's process."""
        index: dict[str, list[Mapping[str, Any]]] = {}
        for event in self.events:
            if event.get("type") == "eval_finished":
                index.setdefault(str(event.get("candidate_id")), []).append(event)
        return index

    def _screening_agreement(self) -> dict[str, Any]:
        """Does a cheap stage predict the expensive one?

        A cascade bets that it does: whoever a short screening run ranks first
        gets the full budget. Every promoted candidate has a score at both
        stages, so the bet can be checked -- by the rank correlation between
        the two, stage pair by stage pair. Only promoted candidates can be
        compared, and they are the best by the earlier stage: the range is
        restricted, which pulls a correlation towards zero. Read a high value
        as agreement, and a low one as "look", not as proof of disagreement.
        """
        stages = [s.get("id") for s in self.described.get("stages") or [] if s.get("kind") == "command"]
        pairs = []
        for earlier, later in zip(stages, stages[1:]):
            points = []
            for row in self.rows:
                scores = row.get("stage_scores") or {}
                a, b = _number(scores.get(earlier)), _number(scores.get(later))
                if a is None or b is None or row.get("rejected") or row.get("last_failure"):
                    continue
                points.append({"id": row.get("id"), "earlier": a, "later": b, "is_seed": row.get("operator") == SEED_OPERATOR})
            rho = _spearman([p["earlier"] for p in points], [p["later"] for p in points])
            if rho is None:
                verdict = "too few candidates have been through both stages to say"
            elif rho >= 0.6:
                verdict = "the earlier stage ranks candidates much as the later one does"
            elif rho >= 0.2:
                verdict = "the earlier stage agrees with the later one only loosely"
            else:
                verdict = "the earlier stage does not predict the later one: it may be promoting the wrong candidates"
            pairs.append({"earlier": earlier, "later": later, "n": len(points), "spearman": rho, "verdict": verdict, "points": points})
        return {
            "available": bool(pairs),
            "pairs": pairs,
            "why": (
                "rank correlation of the scores at two consecutive stages, over the candidates that reached "
                "both. Those are the ones the earlier stage liked best, so the range is restricted and the "
                "correlation understates the agreement"
            ),
        }

    def _spread_basis(self) -> dict[str, Any]:
        """What every `sd` and `sem` in this section is the spread *of*."""
        stage = self._per_instance_stage
        if stage is None:
            return {"across": "seeds", "available": True}
        if stage.get("normalize") == "baseline":
            return {
                "across": "instances",
                "available": True,
                "why": "each instance's value in percent of the baseline's, as the objective counts it",
            }
        return {
            "across": "instances",
            "available": False,
            "why": (
                "the objective is a plain mean over instances of different scale "
                "(`normalize: none`), and the spread between instances is not noise"
            ),
        }

    def _generation_ribbon(self, per_generation: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """One entry per generation from 0 to the last planned one: finished,
        in progress or still to come, whether it moved the best, how long it
        took and how many of its evaluations failed."""
        finished = {
            int(e["generation"]): e for e in self.events
            if e.get("type") == "generation_finished" and isinstance(e.get("generation"), int)
        }
        started = {
            int(e["generation"]) for e in self.events
            if e.get("type") == "generation_started" and isinstance(e.get("generation"), int)
        }
        failed: dict[int, int] = {}
        for event in self.events:
            if event.get("type") == "eval_finished" and not event.get("ok") and not event.get("abandoned"):
                row = self.by_id.get(str(event.get("candidate_id")))
                generation = (row or {}).get("generation")
                if generation is None:  # not recorded yet: its id says which generation
                    text = str(event.get("candidate_id") or "")
                    generation = int(text[1:4]) if text[1:4].isdigit() else None
                if generation is not None:
                    failed[int(generation)] = failed.get(int(generation), 0) + 1
        best_by_generation = {int(p["generation"]): p for p in per_generation}
        first = self.described.get("first_generation")
        planned = self.described.get("generations_planned")
        last_planned = first + planned - 1 if isinstance(first, int) and isinstance(planned, int) else 0
        last = max([last_planned, *finished, *started, *best_by_generation], default=0)
        ribbon, previous_best = [], None
        for generation in range(0, last + 1):
            point = best_by_generation.get(generation)
            best_id = point.get("best_id") if point else None
            event = finished.get(generation)
            state = "done" if event or (generation not in started and point) else (
                "current" if generation in started else "planned"
            )
            ribbon.append(
                {
                    "generation": generation,
                    "state": state,
                    "improved": (generation > 0 and self._curve_changed(generation) is True if self._traded else
                                 bool(best_id) and previous_best is not None and best_id != previous_best),
                    "duration_s": _number((event or {}).get("duration_s")),
                    "children": (event or {}).get("children"),
                    "failed": failed.get(generation, 0),
                    "best_objective": point.get("best_objective") if point else None,
                }
            )
            previous_best = best_id or previous_best
        return ribbon

    # -- best --------------------------------------------------------------

    def _lineage(self, candidate_id: str, limit: int = 12) -> list[str]:
        chain, seen = [], {candidate_id}
        current = self.by_id.get(candidate_id)
        while current and current.get("parent_id") and len(chain) < limit:
            parent = str(current["parent_id"])
            chain.append(parent)
            if parent in seen:
                break
            seen.add(parent)
            current = self.by_id.get(parent)
        return chain

    def best(self) -> dict[str, Any] | None:
        row = self.best_row
        if row is None:
            return None
        block = str(row.get("block") or "")
        seed_block = str((self.seed or {}).get("block") or "")
        diff = "".join(
            difflib.unified_diff(
                seed_block.splitlines(keepends=True),
                block.splitlines(keepends=True),
                fromfile=f"seed ({(self.seed or {}).get('id', '?')})",
                tofile=f"best ({row.get('id')})",
                n=2,
            )
        )
        return {
            "id": row.get("id"),
            "generation": row.get("generation"),
            "operator": row.get("operator"),
            "model": row.get("model"),
            "lineage": self._lineage(str(row.get("id"))),
            "is_seed": bool(self.seed) and row.get("id") == self.seed.get("id"),
            "kpis": row.get("kpis") or {},
            "kpi_cv": row.get("kpi_cv") or {},
            "replicates": int(row.get("replicates") or 0),
            "public_score": _number(row.get("public_score")),
            "private_score": _number(row.get("private_score")),
            "generalization_gap": _number(row.get("generalization_gap")),
            "block": block,
            "diff_vs_seed": diff,
            "parameters": self.space.diff(row),
        }

    # -- parameters --------------------------------------------------------

    def parameters(self) -> dict[str, Any]:
        if not self.space:
            return {
                "available": False,
                "why": (
                    "the run declares no `problem.parameters` and its seed block has no "
                    "`# PARAMS: {...}` line, so there are no named parameters to follow"
                ),
                "items": [],
            }
        observed = [
            (row, values)
            for row in self.rows
            if not row.get("rejected")
            for values in [self.space.values(row)]
            if values
        ]
        best_values = self.space.values(self.best_row)
        items = [
            self._parameter(item, observed, best_values.get(item["name"]))
            for item in self.space.items
        ]
        items.sort(key=lambda item: -(item["importance"]["value"] or 0.0))
        return {
            "available": True,
            "typed": self.space.typed,
            "why": (
                "a correlation over a few dozen evaluations says where to look, not what is true: "
                "it misses interactions and non-monotone effects"
            ),
            "items": items,
        }

    def _parameter(
        self,
        item: Mapping[str, Any],
        observed: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]],
        best: Any,
    ) -> dict[str, Any]:
        name, categorical = item["name"], item.get("type") in CATEGORICAL
        categories = _Parameters.categories(item)
        points = [
            {
                "id": row.get("id"),
                "value": values[name],
                "position": _Parameters.position(item, values[name]),
                "fitness": fitness_of(row),
                "objective": self._objective_of(row),
                "competes": competes(row),
            }
            for row, values in observed
            if name in values
        ]
        importance = _importance(item, observed, self.by_id, self.space.values)
        labels = [str(c).lower() if isinstance(c, bool) else str(c) for c in categories] or None
        low, high = _number(item.get("low")), _number(item.get("high"))
        if item.get("type") == "int" and low is not None and high is not None and 0 <= high - low < COVERAGE_BINS:
            # An integer with a handful of values gets a cell per value: ten
            # cells over eight integers would show two holes nothing can fill.
            labels = [str(v) for v in range(int(low), int(high) + 1)]
            bins = [0] * len(labels)
            for point in points:
                slot = _number(point["value"])
                if slot is not None and 0 <= int(slot - low) < len(bins):
                    bins[int(slot - low)] += 1
        else:
            bins = [0] * (len(categories) if categorical else COVERAGE_BINS)
            for point in points:
                if point["position"] is not None:
                    bins[min(len(bins) - 1, int(point["position"] * len(bins)))] += 1
        levels = []
        for category in categories:
            members = [
                p
                for p in points
                if p["value"] == category and isinstance(p["value"], bool) == isinstance(category, bool)
            ]
            scored = [p["objective"] for p in members if p["competes"] and p["objective"] is not None]
            levels.append(
                {
                    "value": category,
                    "n": len(members),
                    "n_scored": len(scored),
                    "mean_objective": fmean(scored) if scored else None,
                    "best_objective": (
                        (min(scored) if self._direction == "minimize" else max(scored)) if scored else None
                    ),
                }
            )
        return {
            "name": name,
            "type": item.get("type"),
            "help": item.get("help"),
            "low": item.get("low"),
            "high": item.get("high"),
            "log": bool(item.get("log")),
            "choices": list(item.get("choices") or []),
            "default": item.get("default"),
            "default_position": _Parameters.position(item, item.get("default")),
            "best": best,
            "best_position": _Parameters.position(item, best),
            "distinct_values": len({json.dumps(p["value"], sort_keys=True, default=str) for p in points}),
            "coverage": bins,
            "coverage_labels": labels,
            "levels": levels if categorical else None,
            "importance": importance,
            "points": points,
        }

    # -- instances ---------------------------------------------------------

    def _vector(self, candidate_id: str) -> tuple[str, list[float | None]] | None:
        """The per-instance list the evaluator reported for the final stage.

        Position is identity: an instance the evaluator reported as `null` (or
        `NaN`, which the event log writes as `null`) keeps its place as `None`,
        so every later instance is still compared with itself."""
        final, objective = self._final_stage, self._objective_name or ""
        per_seed: dict[str, list[list[float | None]]] = {}
        for event in self._finished_by_candidate.get(candidate_id, ()):
            if (
                event.get("type") != "eval_finished" or not event.get("ok") or event.get("private")
                or str(event.get("candidate_id")) != candidate_id
                or (final is not None and event.get("stage") != final)
            ):
                continue
            for name, values in (event.get("vector_kpis") or {}).items():
                if isinstance(values, list) and values:
                    per_seed.setdefault(name, []).append([_number(v) for v in values])
        if not per_seed:
            return None
        name = next((n for n in per_seed if objective and objective in n), sorted(per_seed)[0])
        runs = [r for r in per_seed[name] if len(r) == len(per_seed[name][0])]

        def mean(column: tuple[float | None, ...]) -> float | None:
            known = [v for v in column if v is not None]
            return fmean(known) if known else None

        return name, [mean(column) for column in zip(*runs)]

    def _per_instance(self, candidate_id: str) -> dict[str, list[float]]:
        """The objective of every successful final-stage run of a per-instance
        stage, by instance name: one value per seed."""
        final, objective = self._final_stage, self._objective_name or ""
        values: dict[str, dict[Any, float]] = {}
        for event in self._finished_by_candidate.get(candidate_id, ()):
            if (
                event.get("type") != "eval_finished" or not event.get("ok") or event.get("private")
                or event.get("instance") is None
                or str(event.get("candidate_id")) != candidate_id
                or (final is not None and event.get("stage") != final)
            ):
                continue
            value = _number((event.get("kpis") or {}).get(objective))
            if value is not None:  # keyed by seed: a retry replaces the attempt before it
                values.setdefault(str(event["instance"]), {})[event.get("seed")] = value
        return {name: list(by_seed.values()) for name, by_seed in values.items()}

    def _instances_by_name(self) -> dict[str, Any] | None:
        base = self._per_instance(str(self.seed.get("id")))
        best = self._per_instance(str(self.best_row.get("id")))
        shared = [name for name in base if name in best]
        if not shared:
            return None
        # As the stage lists them, not in the order the runs happened to finish.
        declared = list((self._per_instance_stage or {}).get("instances") or [])
        shared.sort(key=lambda name: declared.index(name) if name in declared else len(declared))
        rows, wins, losses = [], 0, 0
        for index, name in enumerate(shared):
            a, b = _spread(base[name]), _spread(best[name])
            delta = _improvement_pct(a["mean"], b["mean"], self._direction)
            wins += 1 if (delta or 0) > 0 else 0
            losses += 1 if (delta or 0) < 0 else 0
            rows.append(
                {
                    "instance": index, "name": name, "baseline": a["mean"], "best": b["mean"],
                    "improvement_pct": delta, "baseline_runs": a["n"], "best_runs": b["n"],
                    "baseline_sd": a["sd"], "best_sd": b["sd"],
                }
            )
        return {
            "available": True,
            "kpi": self._objective_name,
            "assumes": "one run per instance and seed; each value is the mean over that instance's seeds",
            "best_id": self.best_row.get("id"),
            "baseline_id": self.seed.get("id"),
            "wins": wins,
            "losses": losses,
            "ties": len(rows) - wins - losses,
            "rows": rows,
        }

    def instances(self) -> dict[str, Any]:
        unavailable = {
            "available": False,
            "rows": [],
            "why": (
                "the final stage neither runs per instance (`instances:` on the stage) nor "
                "reports a per-instance list KPI (e.g. `\"cost_per_instance\": [..]`). "
                "With either, the breakdown appears here"
            ),
        }
        if self._traded:  # of the first at equal weights, on the first measure alone
            return {"available": False, "rows": [], "why": TRADED}
        if not self.seed or not self.best_row:
            if self._session_ended:
                return {
                    "available": False,
                    "rows": [],
                    "why": (
                        "the run ended without any candidate finishing the final stage, so "
                        "there is nothing to compare. The failures section says why"
                    ),
                }
            # Not "this run cannot show it": nothing has been through the final
            # stage yet. With a slow solver that is the first hour of every run.
            return {
                "available": False,
                "rows": [],
                "why": (
                    "nothing has finished the final stage yet. The comparison appears with the "
                    "first candidate that beats the baseline"
                ),
            }
        named = self._instances_by_name()
        if named is not None:
            return named
        base, best = self._vector(str(self.seed.get("id"))), self._vector(str(self.best_row.get("id")))
        if not base or not best or base[0] != best[0] or len(base[1]) != len(best[1]):
            return unavailable
        lower_is_better = self._direction == "minimize"
        rows, wins, losses, ties = [], 0, 0, 0
        for index, (a, b) in enumerate(zip(base[1], best[1])):
            if a is None or b is None:  # nothing to compare on this instance
                rows.append({"instance": index, "baseline": a, "best": b, "improvement_pct": None})
                continue
            delta = _improvement_pct(a, b, "minimize" if lower_is_better else "maximize")
            wins += 1 if (delta or 0) > 0 else 0
            losses += 1 if (delta or 0) < 0 else 0
            ties += 1 if not delta else 0
            rows.append({"instance": index, "baseline": a, "best": b, "improvement_pct": delta})
        return {
            "available": True,
            "kpi": base[0],
            "assumes": f"`{base[0]}` points the same way as the objective ({self._direction})",
            "best_id": self.best_row.get("id"),
            "baseline_id": self.seed.get("id"),
            "wins": wins,
            "losses": losses,
            "ties": ties,  # an instance with a value missing on either side is none of the three
            "rows": rows,
        }

    # -- failures ----------------------------------------------------------

    def failures(self) -> list[dict[str, Any]]:
        def run_of(event: Mapping[str, Any]) -> tuple:
            return (
                event.get("candidate_id"), event.get("stage"), event.get("seed"),
                bool(event.get("private")), event.get("instance"),
            )

        made_up_for = {
            run_of(e) for e in self.events if e.get("type") == "eval_finished" and e.get("ok")
        }
        found: list[dict[str, Any]] = []
        for event in self.events:
            # An evaluation stopped with the run (`abandoned`) did not fail.
            if event.get("type") == "eval_finished" and not event.get("ok") and not event.get("abandoned"):
                row = self.by_id.get(str(event.get("candidate_id"))) or {}
                found.append(
                    {
                        "kind": "evaluation",
                        "ts": event.get("ts"),
                        "candidate_id": event.get("candidate_id"),
                        "generation": row.get("generation"),
                        "stage": event.get("stage"),
                        "instance": event.get("instance"),
                        "attempt": event.get("attempt"),
                        # A retry of the same run went through: the candidate
                        # lost time to this, not its evaluation.
                        "recovered": run_of(event) in made_up_for,
                        "seed": event.get("seed"),
                        "holdout": bool(event.get("private")),
                        "failure": event.get("failure"),
                        "duration_s": _number(event.get("duration_s")),
                        "argv": event.get("argv") or [],
                        "stderr_tail": event.get("stderr_tail") or "",
                        "stdout_tail": event.get("stdout_tail") or "",
                        "stderr_log": event.get("stderr_log"),
                        "stdout_log": event.get("stdout_log"),
                    }
                )
            elif event.get("type") == "candidate_bred" and not event.get("ok") and not event.get("novelty"):
                found.append(
                    {
                        "kind": "operator",
                        "ts": event.get("ts"),
                        "candidate_id": event.get("candidate_id"),
                        "generation": event.get("generation"),
                        "stage": None,
                        "failure": event.get("reason"),
                        "operator": event.get("operator"),
                    }
                )
        for row in self.rows:
            if row.get("rejected") and not row.get("novelty") and row.get("stages_reached") == [] and row.get("operator") != SEED_OPERATOR:
                if any(f["candidate_id"] == row.get("id") for f in found):
                    continue
                found.append(
                    {
                        "kind": "static",
                        "ts": row.get("created_at"),
                        "candidate_id": row.get("id"),
                        "generation": row.get("generation"),
                        "stage": "static",
                        "failure": row.get("reject_reason"),
                        "stderr_tail": row.get("last_failure") or "",
                    }
                )
        found.sort(key=lambda f: str(f.get("ts") or ""), reverse=True)
        return found

    # -- candidates, archive, spend, log -----------------------------------

    def candidates(self) -> list[dict[str, Any]]:
        durations: dict[str, float] = {}
        for event in self.events:
            if event.get("type") == "eval_finished" and _number(event.get("duration_s")) is not None:
                key = str(event.get("candidate_id"))
                durations[key] = durations.get(key, 0.0) + float(event["duration_s"])
        samples = self._objective_samples()
        result = []
        for row in self.rows:
            cid = str(row.get("id"))
            stages = row.get("stages_reached") or []
            draws = self._draws(cid)
            spread = _spread(draws) if draws is not None else {"n": len(samples.get(cid, {})), "sd": None}
            result.append(
                {
                    "id": cid,
                    "generation": row.get("generation"),
                    "operator": row.get("operator"),
                    "parent_id": row.get("parent_id"),
                    "score": _number(row.get("score")),
                    "fitness": fitness_of(row),
                    "objective": self._objective_of(row),
                    "n": spread["n"],
                    "sd": spread["sd"],
                    "competes": competes(row),
                    "rejected": bool(row.get("rejected")),
                    "novelty": row.get("novelty"),
                    "reason": row.get("reject_reason") or _first_line(row.get("last_failure")),
                    "raced_out": row.get("raced_out"),
                    # Not in `reason`: a view reads a reason as "failed", and a
                    # candidate that broke a gate did not fail -- it is not competing.
                    "gated": row.get("gated"),
                    # Apart too: kept out by the hold-out (`evaluate.holdout_veto`), not failed.
                    "veto": row.get("veto"),
                    "deepest_stage": stages[-1] if stages else None,
                    "evaluation_s": durations.get(cid),
                    "usd": _number(row.get("usd")),
                    "cell": row.get("cell"),
                    "is_seed": row.get("operator") == SEED_OPERATOR,
                    "is_best": bool(self.best_row) and row.get("id") == self.best_row.get("id"),
                }
            )
        return result

    def archive(self) -> dict[str, Any]:
        snapshot = viewed_archive(_read_json(self.directory / "archive.json") or {}, self.rows)
        return {
            "occupancy": snapshot.get("occupancy"),
            "descriptors": snapshot.get("descriptors") or [],
            "cells": [
                {k: cell.get(k) for k in ("coord", "label", "elite_id", "fitness", "occupants")}
                for cell in snapshot.get("cells") or []
            ],
            "updated": snapshot.get("updated"),
        }

    def spend(self) -> dict[str, Any]:
        usd = sum(float(u.get("usd", 0.0) or 0.0) for u in self.usage)
        tokens_in = sum(int(u.get("input_tokens", 0) or 0) for u in self.usage)
        tokens_out = sum(int(u.get("output_tokens", 0) or 0) for u in self.usage)
        evaluator_s = sum(
            float(e["duration_s"]) for e in self.events
            if e.get("type") == "eval_finished" and _number(e.get("duration_s")) is not None
        )
        return {
            "usd": usd,
            "calls": len(self.usage),
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "evaluator_s": evaluator_s,
        }

    def log_tail(self, limit: int) -> list[dict[str, Any]]:
        lines = [e for e in self.events if e.get("type") == "log"]
        return [{"ts": e.get("ts"), "message": e.get("message")} for e in lines[-limit:]]


def _unified(before: str, after: str, label_before: str, label_after: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=label_before,
            tofile=label_after,
            n=2,
        )
    )


def candidate_detail(run_dir: str | Path, candidate_id: str) -> dict[str, Any] | None:
    """Everything about one candidate: the part of the picture that is too big
    to poll. Its code, its diff against its parent and against the seed, and
    every evaluator run it cost, with the command line and the logs.

    `None` when the run directory holds no such candidate.
    """
    return candidate_details(run_dir, [candidate_id]).get(candidate_id)


def candidate_details(
    run_dir: str | Path, candidate_ids: Sequence[str] | None = None
) -> dict[str, dict[str, Any]]:
    """`candidate_detail` for many candidates (all of them by default) from one
    read of the run's files. The export asks for every candidate; asking one at
    a time re-read `runs.jsonl` and the event log per candidate, which grew
    quadratically -- about 35 minutes for a run of 2,900 candidates."""
    directory = Path(run_dir)
    rows = {str(r.get("id")): r for r in read_rows(directory, strict=False)}
    seed = next((r for r in reversed(list(rows.values())) if r.get("operator") == SEED_OPERATOR), None)
    events = read_events(directory)
    finished: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        if event.get("type") == "eval_finished":
            finished.setdefault(str(event.get("candidate_id")), []).append(event)
    described = next((e for e in reversed(events) if e.get("type") == "run_started"), {})
    space = _Parameters(described, seed)
    wanted = list(rows) if candidate_ids is None else candidate_ids
    return {
        cid: _candidate_detail(cid, rows, seed, space, finished.get(cid, []))
        for cid in wanted
        if cid in rows
    }


def _candidate_detail(
    candidate_id: str,
    rows: Mapping[str, dict[str, Any]],
    seed: Mapping[str, Any] | None,
    space: "_Parameters",
    finished: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    row = rows[candidate_id]
    parent = rows.get(str(row.get("parent_id")))
    block = str(row.get("block") or "")
    seed_block = str((seed or {}).get("block") or "")
    detail = {
        "id": candidate_id,
        "generation": row.get("generation"),
        "operator": row.get("operator"),
        "model": row.get("model"),
        "parent_id": row.get("parent_id"),
        "inspiration_ids": row.get("inspiration_ids") or [],
        "created_at": row.get("created_at"),
        "score": _number(row.get("score")),
        "fitness": fitness_of(row),
        "public_score": _number(row.get("public_score")),
        "private_score": _number(row.get("private_score")),
        "competes": competes(row),
        "rejected": bool(row.get("rejected")),
        "novelty": row.get("novelty"),
        "reject_reason": row.get("reject_reason"),
        "last_failure": row.get("last_failure"),
        "gated": row.get("gated"),
        "veto": row.get("veto"),
        "stages_reached": row.get("stages_reached") or [],
        "stage_scores": row.get("stage_scores") or {},
        "kpis": row.get("kpis") or {},
        "kpi_cv": row.get("kpi_cv") or {},
        "feedback": row.get("feedback") or {},
        "block": block,
        "diff_vs_parent": (
            _unified(str(parent.get("block") or ""), block, f"parent ({parent.get('id')})", candidate_id)
            if parent
            else ""
        ),
        "diff_vs_seed": (
            _unified(seed_block, block, f"seed ({seed.get('id')})", candidate_id)
            if seed and seed.get("id") != candidate_id
            else ""
        ),
        "parameters": space.diff(row),
        "evaluations": _evaluations(finished),
    }
    return _jsonable(detail)


def _evaluations(finished: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Every evaluator run of a candidate, from its `eval_finished` events."""
    return [
        {
            key: event.get(key)
            for key in (
                "ts", "stage", "instance", "attempt", "seed", "private", "ok", "duration_s", "host_busy", "cached", "kpis", "failure",
                "stderr_tail", "stdout_tail", "argv", "stdout_log", "stderr_log",
            )
        }
        for event in finished
    ]


def candidate_events(run_dir: str | Path, candidate_id: str) -> dict[str, Any] | None:
    """What the event log alone says of a candidate that `runs.jsonl` does not
    name (yet): the keys of `candidate_detail` it can fill -- its runs, where
    it came from, why it was refused when drawn -- and no parameters, KPIs or
    stages. `None` when no event names it."""
    events = read_events(Path(run_dir))
    own = [e for e in events if e.get("candidate_id") == candidate_id]
    if not own:
        return None
    bred = next((e for e in own if e.get("type") == "candidate_bred"), {})
    refused = bred.get("ok") is False
    return _jsonable({
        "id": candidate_id, "generation": bred.get("generation"), "operator": bred.get("operator"),
        "parent_id": bred.get("parent_id"), "rejected": refused, "reject_reason": bred.get("reason") if refused else None,
        "last_failure": None, "gated": None, "stages_reached": [], "kpis": {}, "parameters": [],
        "evaluations": _evaluations([e for e in own if e.get("type") == "eval_finished"]),
    })


def _first_line(text: Any) -> str | None:
    lines = str(text or "").strip().splitlines()
    return lines[0] if lines else None


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


# --------------------------------------------------------------------------
# the terminal view
# --------------------------------------------------------------------------


def _duration(seconds: Any) -> str:
    value = _number(seconds)
    if value is None:
        return "n/a"
    if value < 90:
        return f"{value:.0f} s"
    if value < 5400:
        return f"{value / 60:.0f} min"
    return f"{value / 3600:.1f} h"


def _fmt(value: Any, digits: int = 6) -> str:
    number = _number(value)
    return "n/a" if number is None else f"{number:.{digits}g}"


def render_text(document: Mapping[str, Any]) -> str:
    """The same document, for a terminal. Nothing here is computed: a line that
    is not in the JSON is not in the text either."""
    health = document.get("health") or {}
    lines = [
        f"run dir      : {document.get('run_dir')}",
        f"state        : {str(health.get('state', '?')).upper()} -- {health.get('detail', '')}",
    ]
    if health.get("state") in ("missing", "empty"):
        return "\n".join(lines)

    generation = health.get("generation") or {}
    evaluations = health.get("evaluations") or {}
    eta = health.get("eta") or {}
    lines.append(
        f"generation   : {generation.get('current', 'n/a')}"
        + (f" of {generation['last_planned']}" if generation.get("last_planned") is not None else "")
        + f"   sessions: {health.get('sessions', 0)}"
    )
    lines.append(
        f"evaluations  : {evaluations.get('done', 0)} done"
        + (f" ({evaluations['cached']} looked up in the cache)" if evaluations.get("cached") else "")
        + f", {evaluations.get('in_flight', 0)} in flight, "
        f"{evaluations.get('failed', 0)} failed"
        + (
            f", {evaluations['abandoned']} abandoned (the run was stopped, or a session ended, "
            "before they finished)"
            if evaluations.get("abandoned") else ""
        )
    )
    lines.append(
        f"elapsed      : {_duration(health.get('elapsed_s'))}   eta: {_duration(eta.get('seconds'))}"
        + (f"  ({eta.get('basis')})" if eta.get("seconds") is None and eta.get("basis") else "")
    )
    host = health.get("host") or {}
    for entry in host.get("stages") or []:
        if entry.get("flagged") or entry.get("busier_throughout"):
            lines.append(
                f"  host load  : stage {entry.get('id')}: {entry.get('flagged')} of {entry.get('n')} run(s) "
                f"shared the machine with something else (typically {entry.get('typical'):.0%} of all CPUs busy; "
                f"this run's workers explain {entry.get('explained'):.0%})"
                + (" -- busier than explained throughout: a multi-threaded solver, or other work" if entry.get("busier_throughout") else "")
            )
    stage = health.get("stage")
    if stage:
        lines.append(
            f"  stage      : {stage.get('id')}" + (" (hold-out)" if stage.get("private") else "")
            + f" -- {stage.get('runs_done')} of {stage.get('runs_planned')} run(s) done"
            + (f" for {stage.get('candidates')} candidates" if (stage.get("candidates") or 0) > 1 else "")
            + (f", {stage.get('workers')} at a time" if (stage.get("workers") or 1) > 1 else "")
            + (f", about {_duration(stage.get('remaining_s'))} left" if stage.get("remaining_s") is not None else "")
        )
    for flight in health.get("in_flight") or []:
        lines.append(
            f"  in flight  : {flight.get('candidate_id')} stage {flight.get('stage')}"
            + (f" instance {flight.get('instance')}" if flight.get("instance") is not None else "")
            + f" seed {flight.get('seed')}"
            + (f" (attempt {flight.get('attempt') + 1})" if flight.get("attempt") else "")
            + (" (hold-out)" if flight.get("private") else "")
            + f", {_duration(flight.get('running_s'))} of {_duration(flight.get('timeout_s'))}"
        )
    for limit in health.get("limits") or []:
        lines.append(f"  limit      : {limit.get('name')} {_fmt(limit.get('used'))} of {_fmt(limit.get('cap'))} {limit.get('unit', '')}".rstrip())

    progress = document.get("progress") or {}
    objective = document.get("objective") or {}
    baseline, best = progress.get("baseline") or {}, progress.get("best") or {}
    improvement = progress.get("improvement") or {}
    label = f"{objective.get('name') or 'objective'} ({objective.get('direction') or '?'})"
    lines.append(f"objective    : {label}")
    tradeoff = progress.get("tradeoff") or {}
    if tradeoff.get("available"):
        lines.append(f"trade-off    : {_tradeoff_words(tradeoff)}")
        lines.append(f"ranked       : {RANKED}")
    lines.append(f"baseline     : {baseline.get('id', 'n/a')}  {_fmt(baseline.get('objective'))}  (n={baseline.get('n', 0)})")
    traded = bool(objective.get("tradeoff"))  # nothing is the best of a trade-off, or has improved by so much
    lines.append(f"{'first ' if traded else 'best  '}       : {best.get('id', 'n/a')}  {_fmt(best.get('objective'))}  "
                 f"(n={best.get('n', 0)}, generation {best.get('generation', 'n/a')}{'; at equal weights' if traded else ''})")
    pct = _number(improvement.get("pct"))
    if not traded:
        lines.append(
            f"improvement  : {'n/a' if pct is None else f'{pct:+.2f} %'}  [{improvement.get('verdict', 'unknown')}] {improvement.get('why', '')}"
        )
    levels = progress.get("levels") or {}
    if levels.get("available"):
        lines.append(f"levels       : {levels.get('verdict')}")
        for level in levels.get("levels") or []:
            change = _number(level.get("improvement_pct"))
            lines.append(
                f"  level {level.get('level')}    : {level.get('kpi')} ({level.get('direction')}) "
                f"baseline {_fmt(level.get('baseline'))} best {_fmt(level.get('best'))}"
                + (f" ({change:+.2f} %)" if change is not None else "")
                + f" -- {level.get('state') or 'n/a'}"
                + (
                    f", {level['steps']:+d} step(s) of {_fmt(level.get('tolerance_abs'))}"
                    if isinstance(level.get("steps"), int) else ""
                )
            )
        if levels.get("warning"):
            lines.append(f"  warning    : {levels['warning']}")
    failures = document.get("failures") or []
    lines.append(f"failures     : {len(failures)}" + ("" if not failures else "  (most recent first)"))
    for failure in failures[:5]:
        lines.append(
            f"  {failure.get('kind')}: {failure.get('candidate_id')} stage {failure.get('stage')}"
            + (f" instance {failure.get('instance')}" if failure.get("instance") is not None else "")
            + (f" seed {failure.get('seed')}" if failure.get("seed") is not None else "")
            + f" -- {failure.get('failure')}"
            + (" (a retry went through)" if failure.get("recovered") else "")
        )
    spend = document.get("spend") or {}
    lines.append(
        f"spend        : ${_fmt(spend.get('usd'), 4)} over {spend.get('calls', 0)} call(s); "
        f"evaluator time {_duration(spend.get('evaluator_s'))}"
    )
    for error in document.get("errors") or []:
        lines.append(f"view error   : {error}")
    return "\n".join(lines)


def _tradeoff_words(tradeoff: Mapping[str, Any]) -> str:
    """"11 combinations on the curve; deliveries per hour up to 4.1 % higher, cost up to 2.0 % lower than the starting point"."""
    count, best = tradeoff.get("curve") or 0, tradeoff.get("best") or {}
    size = f"{count} combination{'' if count == 1 else 's'} on the curve"
    parts, without = [], []
    for m in tradeoff.get("measures") or []:
        end = best.get(m["kpi"]) or {}
        gain, pct = _number(end.get("gain")), _number(end.get("gain_pct"))
        if gain is None or not gain > 0:
            without.append(str(m["says"]))
        else:
            said = f"{_fmt(gain, 3)} {m.get('unit') or ''}".rstrip() if pct is None else (
                f"{pct:.1f} %" if pct >= 0.05 else f"{pct:.1g} %")
            parts.append(f"{m['says']} up to {said} {m['direction']}")
    if not parts:
        return f"{size}; no gain on any measure yet"
    return (f"{size}; {', '.join(parts)} than the starting point"
            + (f"; no gain on {' or '.join(without)} yet" if without else ""))


def _round_of(entry: Mapping[str, Any]) -> int:
    try:
        return int(entry.get("generation") or 0)
    except (TypeError, ValueError):
        return 0
