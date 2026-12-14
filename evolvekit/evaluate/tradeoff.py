"""The arithmetic of a trade-off between two or three measures. Pure: numbers
in, numbers out -- no files, no clock, no randomness.

Everything is read as a *gain against the starting point*, positive when the
goal's direction is served. A gain's unit is fixed per measure for the whole
study, by the starting point alone (`unit_of`):

    log       s * (log v - log b)     a measure declared positive, b > 0
    absolute  s * (v - b)             any other

with `v` the combination's value, `b` the starting point's and `s` = +1 for
"higher" and -1 for "lower". On it stand:

* `beats`: at least as good on every measure and better on one by more than
  that measure's noise margin (`margin_of`); `curve`: what no other beats;
* `balance_score`: one number per combination under a balance of weights, in
  units of the curve's own ranges (`ranges`);
* `rank`: the order of a pool under one measure, levels or a balance;
  `suggested`: the ends of the curve and its bend;
* `area`: how much of the trade-off a set of combinations covers, from a
  reference corner (`corner`);
* `document`: all of it as one JSON-ready document, `tradeoff.json`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable, Mapping, Sequence

from evolvekit.config import LevelConfig
from evolvekit.evaluate.levels import level_score, make_anchor
from evolvekit.stats import margin_log, pct_from_log, t_scale

__all__ = [
    "Measure", "Start", "MeasureNoise", "unit_of", "gain_of", "gain_from", "gains", "margin_of", "measure_noise",
    "noise_from_rows", "beats", "curve", "curve_by_round", "grows", "SETTLED_Z", "ranges", "balance_score", "area",
    "area_share", "corner",
    "Level", "Goal", "Row", "is_twin", "has_full_data", "over_limit", "loses_too_much",
    "gives_up", "breaks_limit", "GIVES_UP", "gives_up_sentence", "unread_limit", "unread_limit_sentence", "rank", "suggested",
    "pct_of", "document",
]

SUM_SHARE = 0.05
"""The weight of the sum term of `balance_score`: enough to break ties of the
worst-off measure, too little to choose against it."""

LEAST_SHARE = 0.05
"""The least share of a balance a measure may have."""

SETTLED_Z = 1.75
"""The margin of `grows` in sd of one combination: by how much a new one must
be ahead of each member of the curve to be more than noise. `BalanceBook`
takes it of the estimate as it is, not widened to Student's t as the margins of
`beats` and of a limit are: those guard what is said of a combination, where a
margin too small errs. This one ends a search, where a margin too large does:
at 2 degrees of freedom a search that gains 1 sd a round on one of two measures
was called settled two to four times as often with the widening as without."""


@dataclass(frozen=True)
class Measure:
    """One traded measure: its name, which way is better, and how it is read."""

    kpi: str
    direction: str
    """"higher" | "lower"."""
    says: str = ""
    unit: str = ""
    positive: bool = False
    at_worst: tuple[float, bool] | None = None
    """`(value, relative)`: how much may be given up, as `study.parse_within` reads it."""


@dataclass(frozen=True)
class Start:
    """The starting point: its id and its row's values."""

    id: str
    values: dict[str, float]


@dataclass(frozen=True)
class MeasureNoise:
    """The noise of one run of a measure's stage-level value, in the gain's
    unit, and the degrees of freedom it was estimated with."""

    sigma: float = 0.0
    df: float = math.inf


# -- gains -----------------------------------------------------------------


def _number(value: Any) -> float | None:
    """`value` as a finite float, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _field(row: Any, name: str) -> Any:
    """`name` of a row, be it a mapping (a line of `runs.jsonl`) or an object."""
    return row.get(name) if isinstance(row, Mapping) else getattr(row, name, None)


def _sign(m: Measure) -> float:
    if m.direction == "higher":
        return 1.0
    if m.direction == "lower":
        return -1.0
    raise ValueError(f"{m.kpi}: direction must be 'higher' or 'lower', got {m.direction!r}")


def _base(m: Measure, start: Start) -> float | None:
    return _number(start.values.get(m.kpi))


def unit_of(m: Measure, start: Start) -> str:
    """"log" when the measure is declared positive and the starting point's
    value is above 0, else "absolute": one unit per measure for the study."""
    base = _base(m, start)
    return "log" if m.positive and base is not None and base > 0 else "absolute"


def gain_of(m: Measure, start: Start, value: float | None) -> float | None:
    """The gain of `value` over the starting point's, positive when better.
    None where there is none: no finite value on either side or, in the log
    unit, a value at or below 0."""
    base = _base(m, start)
    return None if base is None else gain_from(m, start, base, value)


def gain_from(m: Measure, start: Start, base: float, value: float | None) -> float | None:
    """The gain of `value` over `base`, the starting point's value on other
    cases (a screen's), in the study's one unit for the measure (`unit_of`:
    `start` holds the values on all cases). In the log unit

        s * (log v - log base)      base > 0; None for v <= 0
        s * (v - base) / b          base <= 0, where there is no log: the first
                                    order of the line above at b, the starting
                                    point's value on all cases (above 0)

    and `s * (v - base)` in the absolute one. At `base = b` it is `gain_of`."""
    sign, whole, origin, number = _sign(m), _base(m, start), _number(base), _number(value)
    if whole is None or origin is None or number is None:
        return None
    if unit_of(m, start) == "absolute":
        return _number(sign * (number - origin) + 0.0)  # + 0.0: never -0.0
    if origin <= 0:
        return _number(sign * (number - origin) / whole + 0.0)
    return sign * (math.log(number) - math.log(origin)) + 0.0 if number > 0 else None


def gains(rows: Iterable[Any], measures: Sequence[Measure], start: Start) -> dict[str, dict[str, float | None]]:
    """Per row id, the gain on every measure; a measure a row lacks is None."""
    found: dict[str, dict[str, float | None]] = {}
    for row in rows:
        values = _field(row, "kpis") or {}
        found[_field(row, "id")] = {m.kpi: gain_of(m, start, values.get(m.kpi)) for m in measures}
    return found


# -- noise -----------------------------------------------------------------


def margin_of(noise: MeasureNoise, runs: int, z: float = 2.0) -> float:
    """`z * sigma / sqrt(runs)`, widened to Student's t at the estimate's
    degrees of freedom: two equal combinations' means over `runs` runs differ
    with an sd of `sqrt 2 * sigma / sqrt(runs)`, so the margin is `z / sqrt 2`
    sd of the difference -- at the default 2 the form of
    `Cascade._noise_margin` -- and one given one of them is ahead by more than
    it 7.9 % of the time (at the default; `1 - Phi(z / sqrt 2)`). The settled
    rule takes `SETTLED_Z` at infinite degrees of freedom, so that nothing is
    widened (10.8 % with a known noise, more with a poor estimate). With
    unequal run counts and the margin of the smaller, as a pair is compared, at
    most that often (3.4 % at 1 run against 5). 0 without noise."""
    if not noise.sigma > 0:
        return 0.0
    return z * noise.sigma / math.sqrt(max(1, runs)) * t_scale(z * math.sqrt(0.5), noise.df)


def measure_noise(
    measures: Sequence[Measure], start: Start, *, sd: Callable[[str], float], df: Callable[[str], float]
) -> dict[str, MeasureNoise]:
    """The noise per measure from the run's own estimate, `sd` and `df` per
    measure name in the measure's units (`Noise.sd` / `Noise.df` at the final
    stage). In the log unit the sd is divided by the starting point's value,
    the first-order sd of `log v`. An sd that is no number above 0 is none."""
    found = {}
    for m in measures:
        sigma = _number(sd(m.kpi)) or 0.0
        if unit_of(m, start) == "log":
            sigma /= _base(m, start) or 1.0
        found[m.kpi] = MeasureNoise(max(0.0, sigma), df(m.kpi))
    return found


def noise_from_rows(
    rows: Iterable[Any], measures: Sequence[Measure], start: Start, *, cases: int, seeds: int
) -> dict[str, MeasureNoise]:
    """The noise per measure from the rows' `kpi_cv` alone, for a run that has
    no estimate of its own.

    A row's `kpi_cv` is the mean over the cases of the sd of `seeds` runs over
    their mean. The sd of S runs is low on average by the factor `c4(S) =
    sqrt(2 / (S-1)) * Gamma(S/2) / Gamma((S-1)/2)` (0.798 at 2 runs, 0.886 at
    3) and has the variance `(1 - c4^2) * sigma^2`, so the mean of M cases'
    sds has the mean square `sigma^2 * (c4^2 + (1 - c4^2) / M)`. Divided by
    that, the relative sd of one run of the stage value is

        sqrt(mean over rows of kpi_cv^2 / (c4^2 + (1 - c4^2) / cases) / cases)

    (its square is unbiased; the divisor is 1 at one case, where the mean is
    one sd, and falls to c4^2 with many). In the absolute unit it is taken of
    the starting point's value. The degrees of freedom are `(seeds - 1) * rows
    * cases`, those of a pooled variance; an estimate from sds has a little
    less. It assumes cases of similar size (one that dominates the mean makes
    the noise larger than this), and it ASSUMES that their spread is about
    equal: cases that differ much, or that always give the same value (a cv of
    0), make it too small, e.g. 0.71 times the sd when half the cases are
    exact. `kpi_cv` is a mean over cases only for a stage that runs per case
    (a stage of one command has one value per run: `cases` must be 1 for it),
    and `fanout._combine` drops a case whose cv is None. No noise is claimed
    (`MeasureNoise()`) with fewer than two runs per case, without a cv, or at
    a starting value of 0, which a relative spread says nothing about."""
    rows = list(rows)
    found = {}
    for m in measures:
        cvs = [cv for cv in (_number((_field(row, "kpi_cv") or {}).get(m.kpi)) for row in rows) if cv is not None]
        base = _base(m, start)
        if seeds < 2 or cases < 1 or not cvs or not base:
            found[m.kpi] = MeasureNoise()
            continue
        c4 = math.sqrt(2.0 / (seeds - 1)) * math.exp(math.lgamma(seeds / 2.0) - math.lgamma((seeds - 1) / 2.0))
        divisor = c4**2 + (1.0 - c4**2) / cases
        sigma = math.sqrt(math.fsum(cv**2 for cv in cvs) / len(cvs) / divisor / cases)
        if unit_of(m, start) == "absolute":
            sigma *= abs(base)
        found[m.kpi] = MeasureNoise(sigma, float((seeds - 1) * len(cvs) * cases))
    return found


# -- the curve -------------------------------------------------------------


def _whole(gain: Mapping[str, float | None], kpis: Iterable[str]) -> bool:
    """Whether `gain` has a number on every one of `kpis`."""
    return all(_number(gain.get(kpi)) is not None for kpi in kpis)


def _ahead(a: Sequence[float], b: Sequence[float], margins: Iterable[float]) -> bool:
    """`beats` for two that have every measure, measure by measure."""
    ahead = False
    for mine, other, margin in zip(a, b, margins):
        if mine < other:
            return False
        if mine > other + margin:
            ahead = True
    return ahead


def beats(a: Mapping[str, float | None], b: Mapping[str, float | None], margins: Mapping[str, float]) -> bool:
    """Whether `a` is at least as good as `b` on every measure of `margins`
    and better on one by more than that measure's margin. False when either
    lacks a measure. At margins of 0 this is the literal rule."""
    if not (_whole(a, margins) and _whole(b, margins)):
        return False
    return _ahead([a[kpi] for kpi in margins], [b[kpi] for kpi in margins], margins.values())


def curve(
    gains: Mapping[str, Mapping[str, float | None]],
    margins: Callable[[int], Mapping[str, float]],
    *,
    runs: Mapping[str, int],
) -> tuple[list[str], dict[str, str]]:
    """The ids no other beats, in the order given, and per beaten id the first
    member of the curve that beats it. `margins(n)` gives the margin per
    measure for means over `n` runs, each at least 0 and never larger for more
    runs (as `margin_of` is); a pair is compared at the smaller of its two run
    counts (`runs`; an id not in it counts as one run, the widest margin). An
    id that lacks a measure is in neither.

    Some member of the curve beats every beaten id. Write `m(p, q)` for the
    margin of a pair. If a beats b and b beats c, then a >= b >= c on every
    measure. When a's run count is at most c's, the pair (a, b) has no more
    runs than (a, c), so on the measure where a > b + m(a, b): a > c + m(a, b)
    >= c + m(a, c). Otherwise (b, c) has no more runs than (a, c), and on the
    measure where b > c + m(b, c): a > c + m(b, c) >= c + m(a, c). So a beats
    c: the relation is transitive, and irreflexive because a margin is at least
    0. A finite set ordered so has, above each beaten element, one that
    nothing beats."""
    kpis = list(margins(1))
    known: dict[int, tuple[float, ...]] = {}

    def at(n: int) -> tuple[float, ...]:
        if n not in known:
            margin = margins(n)
            known[n] = tuple(margin[kpi] for kpi in kpis)
        return known[n]

    whole = {i: tuple(gain[kpi] for kpi in kpis) for i, gain in gains.items() if _whole(gain, kpis)}
    count = {i: runs.get(i, 1) for i in whole}

    def wins(a: str, b: str) -> bool:
        return _ahead(whole[a], whole[b], at(min(count[a], count[b])))

    # What beats a combination is at least as good on every measure and better
    # on one, so it comes before it in this order, and so does the member of
    # the curve that beats it: the members so far are all there is to ask.
    members: list[str] = []
    for i in sorted(whole, key=lambda i: whole[i], reverse=True):
        if not any(wins(top, i) for top in members):
            members.append(i)
    chosen = set(members)
    on = [i for i in whole if i in chosen]
    beaten = {i: next(top for top in on if wins(top, i)) for i in whole if i not in chosen}
    return on, beaten


def curve_by_round(
    rounds: Iterable[Iterable[str]],
    gains: Mapping[str, Mapping[str, float | None]],
    margins: Callable[[int], Mapping[str, float]],
    *,
    runs: Mapping[str, int],
) -> list[list[str]]:
    """The curve as of each of `rounds` (the ids that came with it): `curve`
    of everything up to it, grown. Every beaten combination has a member of
    the curve that beats it (see there), so a new one is asked of the members
    so far and of the new ones that stay, and a member that leaves is beaten
    by one of those."""
    kpis = list(margins(1))
    known: dict[int, tuple[float, ...]] = {}
    whole: dict[str, tuple[float, ...]] = {}

    def wins(a: str, b: str) -> bool:
        n = min(runs.get(a, 1), runs.get(b, 1))
        if n not in known:
            margin = margins(n)
            known[n] = tuple(margin[kpi] for kpi in kpis)
        return _ahead(whole[a], whole[b], known[n])

    def beaten(i: str) -> bool:
        for top in members:
            if whole[top][0] < whole[i][0]:
                break  # behind on the first measure, as are the rest: none of them beats it
            if wins(top, i):
                return True
        return any(wins(top, i) for top in stay)

    members: list[str] = []
    """The highest first gain first."""
    stay: list[str] = []
    found = []
    for names in rounds:
        new = {i: tuple(gains[i][kpi] for kpi in kpis) for i in names if _whole(gains[i], kpis)}
        whole.update(new)
        stay = []
        for i in sorted(new, key=lambda i: whole[i], reverse=True):
            if not beaten(i):
                stay.append(i)
        members = [i for i in members if not any(wins(top, i) for top in stay)] + stay
        members.sort(key=lambda i: whole[i], reverse=True)
        chosen = set(members)
        found.append([i for i in whole if i in chosen])
    return found


def grows(
    new: Sequence[Mapping[str, float]], reference: Sequence[Mapping[str, float]], margins: Mapping[str, float]
) -> bool:
    """Whether a combination of `new` adds to the curve `reference` by more
    than noise: no one member of it covers the combination, i.e. reaches its
    gain within the margin on every measure (`p_k <= q_k + margins_k`). An
    empty curve is grown by anything. One that lacks a measure of `margins` is
    neither. At margins of 0: whether the curve gains a member that is no
    exact duplicate of one."""
    covering = [q for q in reference if _whole(q, margins)]
    return any(
        not any(all(p[kpi] <= q[kpi] + margin for kpi, margin in margins.items()) for q in covering)
        for p in new if _whole(p, margins)
    )


# -- one number under a balance --------------------------------------------


def ranges(
    gains_on_curve: Iterable[Mapping[str, float | None]],
    noise: Mapping[str, MeasureNoise],
    measures: Sequence[Measure],
    start: Start,
) -> dict[str, tuple[float, float]]:
    """Per measure the lowest and the highest gain over the curve's
    combinations (one mapping each) and the starting point (gain 0). A range
    is at least the larger of two sd of one run and 1 % of the starting value
    (0.01 in the log unit, 0.01 of its size as a difference, 1 when that is
    0): a narrower one is raised at its top."""
    points = list(gains_on_curve)
    found = {}
    for m in measures:
        seen = [0.0] + [g for g in (_number(point.get(m.kpi)) for point in points) if g is not None]
        low, high = min(seen), max(seen)
        one_pct = 0.01 if unit_of(m, start) == "log" else 0.01 * abs(_base(m, start) or 0.0) or 1.0
        floor = max(2.0 * noise.get(m.kpi, MeasureNoise()).sigma, one_pct)
        found[m.kpi] = (low, high if high - low >= floor else low + floor)
    return found


def _weight(weights: Mapping[str, float], kpi: str) -> float:
    weight = _number(weights.get(kpi))
    if weight is None or not weight > 0:
        raise ValueError(f"{kpi}: the weight of a measure must be above 0, got {weights.get(kpi)!r}")
    return weight


def balance_score(
    gain: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    weights: Mapping[str, float],
    measures: Sequence[Measure],
) -> float:
    """The worst-off measure under the balance `weights` (each above 0), plus
    a small share of the sum, in units of the curve's ranges:

        f_k = (g_k - lo_k) / (hi_k - lo_k)
        score = min_k(f_k / w_k  if f_k >= 0  else  f_k * w_k) + 0.05 * sum_k f_k

    The worst-off form ranks first a point of a curve that bends inwards,
    which no weighted sum does; the sum breaks ties towards better on every
    measure. Below the range a division would make a loss on the *least*
    important measure count most; the product keeps the score continuous at 0
    and increasing in every gain. A `ValueError` without a gain on every
    measure, or with a weight that is no number above 0."""
    parts = []
    for m in measures:
        weight, mine = _weight(weights, m.kpi), _number(gain.get(m.kpi))
        if mine is None:
            raise ValueError(f"{m.kpi}: no gain, so there is no score under a balance")
        low, high = ranges[m.kpi]
        parts.append(((mine - low) / (high - low), weight))
    worst = min(f / w if f >= 0 else f * w for f, w in parts)
    return worst + SUM_SHARE * math.fsum(f for f, _ in parts)


# -- the area --------------------------------------------------------------


def _area2(points: Iterable[tuple[float, ...]]) -> float:
    """The union of `[0, x] x [0, y]`: the best y so far from the widest x in,
    each higher y adding a strip of its own width."""
    total = top = 0.0
    for x, y in sorted(points, reverse=True):
        if y > top:
            total += x * (y - top)
            top = y
    return total


def area(points: Iterable[Sequence[float]], corner: Sequence[float]) -> float:
    """The volume of the union of the boxes from `corner` to each point that
    is past it on every measure, for 1, 2 or 3 measures. A point another one
    dominates adds exactly 0."""
    size = len(corner)
    if not 1 <= size <= 3:
        raise ValueError(f"an area is taken over 1 to 3 measures, got {size}")
    boxes = []
    for point in points:
        if len(point) != size:
            raise ValueError(f"the corner has {size} measures and a point has {len(point)}")
        if all(p > c for p, c in zip(point, corner)):
            boxes.append(tuple(p - c for p, c in zip(point, corner)))
    if not boxes:
        return 0.0
    if size == 1:
        return max(box[0] for box in boxes)
    if size == 2:
        return _area2(boxes)
    # From the highest third measure down: what the boxes reaching that high
    # add to the 2-D area, times their height.
    total = covered = 0.0
    for height in sorted({box[2] for box in boxes}, reverse=True):
        now = _area2(box[:2] for box in boxes if box[2] >= height)
        total += height * (now - covered)
        covered = now
    return total


def area_share(
    found: Iterable[Sequence[float]], known: Iterable[Sequence[float]], corner: Sequence[float]
) -> float:
    """The area of `found` over that of `known`, 0 when the known area is 0.
    Not clipped: above 1 says that more was found than was known."""
    whole = area(known, corner)
    return area(found, corner) / whole if whole > 0 else 0.0


def corner(measures: Sequence[Measure], start: Start, pct: float) -> tuple[float, ...]:
    """The gains of a point that loses `pct` percent of the starting point's
    value on every measure, in the measures' order: the reference corner of
    `area` (0: the starting point). In the absolute unit that is a share of
    the starting value's size, so 0 at a starting value of 0."""
    if not 0 <= pct < 100:
        raise ValueError(f"a corner lies 0 to under 100 percent below the starting point, got {pct}")
    found = []
    for m in measures:
        if unit_of(m, start) == "log":
            low = margin_log(pct, "maximize" if _sign(m) > 0 else "minimize")
        else:
            low = -pct / 100.0 * abs(_base(m, start) or 0.0)
        found.append(low + 0.0)  # never -0.0
    return tuple(found)


# -- the goal and the pool -------------------------------------------------


@dataclass(frozen=True)
class Level:
    """One goal of several in order of importance; two values within
    `equal_within` (`(value, relative)`, as `study.parse_within` reads it)
    count as equal on it. The last level needs none."""

    kpi: str
    direction: str
    equal_within: tuple[float, bool] | None = None


@dataclass(frozen=True)
class Goal:
    """What a pool is ranked under: one to three traded `measures`, with a
    `balance` (a weight per measure) or with `levels` (one to four, in order
    of importance; `measures` are then the first three levels', in their
    order). A field left empty is not part of the goal."""

    measures: tuple[Measure, ...]
    levels: tuple[Level, ...] = ()
    balance: dict[str, float] | None = None


@dataclass(frozen=True)
class Row:
    """A combination as the caller reads it from its row: `kpis` are what
    gains are read from, `shown` what a person reads. They differ only for a
    normalised measure, which is compared in percent of the starting point's
    value case by case and shown in its own units. `broke` is the limit it
    breaks, in words for people; `runs` the runs per case behind its means."""

    id: str
    round: int
    settings: dict[str, Any]
    kpis: dict[str, float]
    shown: dict[str, float]
    full_data: bool
    broke: str | None
    runs: int


_STATS_DIRECTION = {"higher": "maximize", "lower": "minimize"}


def _check_allowed(kpi: str, key: str, pair: tuple[float, bool] | None) -> None:
    number = None if pair is None else _number(pair[0])
    if pair is not None and (number is None or not number > 0):
        raise ValueError(f"{kpi}: {key} must be a finite number above 0, got {pair[0]!r}")


def _check(goal: Goal) -> None:
    """A goal nothing can be ranked under, as a `ValueError` in a sentence."""
    if not 1 <= len(goal.measures) <= 3:
        raise ValueError(f"a goal trades 1 to 3 measures, got {len(goal.measures)}")
    for names in ([m.kpi for m in goal.measures], [level.kpi for level in goal.levels]):
        for kpi in names:
            if names.count(kpi) > 1:
                raise ValueError(f"{kpi}: named twice in the goal")
    for m in goal.measures:
        _check_allowed(m.kpi, "at_worst", m.at_worst)
    for level in goal.levels:
        _check_allowed(level.kpi, "equal_within", level.equal_within)
    if goal.levels:
        if goal.balance is not None:
            raise ValueError("balance: cannot be given together with levels; keep one of them")
        if len(goal.levels) > 4:
            raise ValueError(f"a goal in order of importance has 1 to 4 levels, got {len(goal.levels)}")
        for level in goal.levels:
            if level.direction not in _STATS_DIRECTION:
                raise ValueError(f"{level.kpi}: direction must be 'higher' or 'lower', got {level.direction!r}")
        if [(m.kpi, m.direction) for m in goal.measures] != [(v.kpi, v.direction) for v in goal.levels[:3]]:
            raise ValueError("the measures of a goal with levels are its first three levels, in their order")
        for level in goal.levels[:-1]:
            if level.equal_within is None:
                raise ValueError(f"{level.kpi}: say when two results count as equal, so that the next level can decide")


def _weights(goal: Goal) -> dict[str, float]:
    """The balance, summing to 1."""
    given = goal.balance or {}
    if set(given) != {m.kpi for m in goal.measures}:
        raise ValueError("balance: give each measure of the goal one weight, and no other")
    weights = {m.kpi: _weight(given, m.kpi) for m in goal.measures}
    total = sum(weights.values())
    if math.isinf(total):
        raise ValueError("balance: the weights are too large to be shares of one whole")
    shares = {kpi: weight / total for kpi, weight in weights.items()}
    for kpi, share in shares.items():
        if share < LEAST_SHARE - 1e-12:
            raise ValueError(
                f"{kpi}: its share of the balance is {100 * share:.3g} %, and each measure's must be at least "
                f"{100 * LEAST_SHARE:g} %"
            )
    return shares


def _margins(goal: Goal, noise: Mapping[str, MeasureNoise]) -> Callable[[int], dict[str, float]]:
    return lambda runs: {m.kpi: margin_of(noise.get(m.kpi, MeasureNoise()), runs) for m in goal.measures}


def _start_row(rows: Sequence[Row], start: Start) -> Row | None:
    return next((row for row in rows if row.id == start.id and row.full_data), None)


# -- who counts --------------------------------------------------------------


def is_twin(row: Mapping[str, Any]) -> bool:
    """Whether a row of `runs.jsonl` was stopped because an earlier
    combination gave the same results."""
    return bool(row.get("rejected")) and row.get("behaviour_twin_id") is not None


def has_full_data(row: Mapping[str, Any], final: str) -> bool:
    """Whether the values of a row of `runs.jsonl` are of every case: it
    finished the final stage. A twin that did (`is_twin`) counts: it was run
    like any other. Whether it breaks a limit is another question
    (`breaks_limit`)."""
    kpis = row.get("kpis") or {}
    return (final in (row.get("stages_reached") or []) and (not row.get("rejected") or is_twin(row))
            and not row.get("last_failure") and not row.get("raced_out")
            and bool(kpis) and all(_number(value) is not None for value in kpis.values()))


# -- limits, and what may be given up ----------------------------------------


def over_limit(row: Mapping[str, Any], final: str, gates: Iterable[Any] = ()) -> bool:
    """Whether a row of `runs.jsonl` says itself that it breaks a limit: it
    was gated, or it is a twin with full data and a violation of its own -- a
    twin is stopped before its limits are judged, and is judged by its own
    numbers, not by the combination it repeats. So no gate was judged for it
    either: `gates`, the config's `evaluate.gates` (anything with their
    `broken_by`), are judged here on the twin's numbers, as the search would
    have. A study's gate is on `guardrail_violation`, which needs none."""
    if row.get("gated"):
        return True
    if not (is_twin(row) and has_full_data(row, final)):
        return False
    kpis = row.get("kpis") or {}
    if (_number(kpis.get("guardrail_violation")) or 0.0) > 0:
        return True
    return any(gate.broken_by(kpis) is not None for gate in gates)


def _lowest_gain(m: Measure, start: Start, base: float) -> float | None:
    """The gain over `base` (`gain_from`) at which a combination has given up
    exactly `m.at_worst`; None when there is no limit, when a share of a value
    of 0 is asked for, or when all of a positive measure may be given up."""
    whole = _base(m, start)
    if m.at_worst is None or whole is None:
        return None
    value, relative = m.at_worst
    log = unit_of(m, start) == "log"
    if log and base > 0:
        if not relative:
            value /= base
        if _sign(m) > 0 and value >= 1:
            return None
        return margin_log(100.0 * value, _STATS_DIRECTION[m.direction])
    if relative:
        if base == 0:
            return None
        value *= abs(base)
    # A difference: in the log unit, over the starting point's value on all
    # cases, as `gain_from` has it at a base at or below 0.
    return -value / whole if log else -value


def loses_too_much(m: Measure, start: Start, base: float, gain: float, margin: float) -> bool:
    """Whether a combination's `gain` over `base`, the starting point's value
    on the cases asked about, is a loss beyond `m.at_worst` by more than the
    noise `margin`. With `p` a share and `a` in the measure's own units:

        log unit, base > 0    gain < -log(1 + p) - margin        lower is better
                              gain <  log(1 - p) - margin        higher is better
                              an `a` with p = a / base; never at p >= 1 when
                              higher is better
        any other             gain < -p * |base| - margin, gain < -a - margin

    In the log unit the second form's `p * |base|` and `a` are over the
    starting point's value on all cases, as the gain is (`gain_from`). A share
    of a base of 0 is not applied."""
    low = _lowest_gain(m, start, base)
    return low is not None and gain < low - margin


def gives_up(
    measures: Sequence[Measure], start: Start, bases: Mapping[str, float | None], gain: Mapping[str, float | None],
    margins: Mapping[str, float],
) -> Measure | None:
    """The first measure on which a combination's `gain` is a loss beyond its
    `at_worst` (`loses_too_much` over the starting point's `bases`)."""
    for m in measures:
        mine, base = gain.get(m.kpi), bases.get(m.kpi)
        if mine is not None and base is not None and loses_too_much(m, start, base, mine, margins[m.kpi]):
            return m
    return None


def breaks_limit(
    row: Mapping[str, Any], final: str, measures: Sequence[Measure], start: Start, bases: Mapping[str, float | None],
    gain: Mapping[str, float | None], margins: Mapping[str, float], *, gates: Iterable[Any] = (),
) -> bool:
    """The one rule for a combination with full data that breaks a limit, and
    so is not on the curve, in its ranges or ranked: `over_limit` (with the
    config's `gates`, for a twin), or it `gives_up` too much -- which the
    starting point (`start.id`) never does. (The document asks both halves
    apart: it says which.)"""
    if over_limit(row, final, gates):
        return True
    return row.get("id") != start.id and gives_up(measures, start, bases, gain, margins) is not None


GIVES_UP = "gives up more than "
"""How the sentence of a combination beyond an `at_worst` starts: it is whole, where another limit's is a name and a number."""


def gives_up_sentence(m: Measure) -> str:
    """The sentence of a combination beyond `m.at_worst`."""
    value, relative = m.at_worst or (0.0, False)
    allowed = f"{100 * value:.10g} %" if relative else f"{value:.10g}"
    return f"{GIVES_UP}{allowed} on {m.says or m.kpi}"


def unread_limit(m: Measure, base: float | None) -> bool:
    """Whether the `at_worst` of `m` is a share of `base`, the starting
    point's value, and that is 0: it is not applied (`loses_too_much`)."""
    return m.at_worst is not None and m.at_worst[1] and base == 0


def unread_limit_sentence(says: str) -> str:
    """What is said of a limit that is not applied (`unread_limit`)."""
    return f"the limit on {says} could not be read because the starting point has the value 0"


def _broken(rows: Sequence[Row], goal: Goal, start: Start, noise: Mapping[str, MeasureNoise]) -> list[str | None]:
    """Per row the limit it breaks, in words, else None: the row's own
    (`Row.broke`), else the first measure of the goal on which a row with full
    data loses more than `at_worst` by more than the noise margin (at the
    smaller of its and the starting point's run counts, as in `curve`). The
    starting point never breaks an `at_worst`."""
    first = _start_row(rows, start)
    bases = {}
    for m in goal.measures:
        # In its own units, which an absolute `at_worst` is in: a normalised
        # measure's value there differs from the one it is compared in.
        shown = _number(first.shown.get(m.kpi)) if first else None
        own = unit_of(m, start) == "absolute" or shown is None or not shown > 0
        bases[m.kpi] = _base(m, start) if own else shown
    found = []
    for row in rows:
        broke = row.broke
        if broke is None and row.full_data and row.id != start.id:
            margins = _margins(goal, noise)(min(row.runs, first.runs) if first else row.runs)
            gain = {m.kpi: gain_of(m, start, row.kpis.get(m.kpi)) for m in goal.measures}
            lost = gives_up(goal.measures, start, bases, gain, margins)
            broke = None if lost is None else gives_up_sentence(lost)
        found.append(broke)
    return found


# -- ranking ---------------------------------------------------------------


def rank(
    rows: Iterable[Row],
    goal: Goal,
    start: Start,
    *,
    noise: Mapping[str, MeasureNoise],
    per_case: Mapping[str, Sequence[float]] | None = None,
) -> list[tuple[str, float]]:
    """The pool under `goal`: `(id, score)`, highest first, ties in the rows'
    order. One measure (or one level) is ranked by gain; measures with a
    balance by `balance_score` over the curve's `ranges`; measures without one
    have no ranking. Two to four levels are ranked by `levels.level_score` of
    the rows' shown values, anchored at the starting point's: a level counts
    as a study written with it would, in the measure's own units, also where
    the search compared the measure in percent case by case. `per_case` holds
    the starting point's values per case, also as shown, for the last level's
    scale.

    Not ranked: a row without full data, one that breaks a limit or an
    `at_worst`, and one that lacks a measure. `rows` must hold the starting
    point's row with full data (the caller refuses a pool without it: no level
    has an anchor then, and an absolute `at_worst` is read at `start.values`),
    and that row and `start` are as written, not pooled with later runs of it:
    it is what the search was anchored at. A `ValueError` in a sentence when
    the goal cannot be read, or when a value lies so far from the starting
    point's that its score is no number."""
    _check(goal)
    rows = list(rows)
    standing = [row for row, broke in zip(rows, _broken(rows, goal, start, noise)) if row.full_data and broke is None]
    if len(goal.levels) > 1:
        scores = _level_scores(standing, goal.levels, _start_row(rows, start), per_case)
    else:
        kpis = [m.kpi for m in goal.measures]
        found = gains(standing, goal.measures, start)
        whole = {i: gain for i, gain in found.items() if _whole(gain, kpis)}
        if goal.balance is not None:
            weights = _weights(goal)
            on, _ = curve(found, _margins(goal, noise), runs={row.id: row.runs for row in standing})
            spans = ranges([found[i] for i in on], noise, goal.measures, start)
            scores = [(i, _score_of(i, balance_score, gain, spans, weights, goal.measures)) for i, gain in whole.items()]
        elif len(kpis) == 1:
            scores = [(i, gain[kpis[0]]) for i, gain in whole.items()]
        else:
            scores = []
    return sorted(scores, key=lambda pair: -pair[1])


def _level_scores(
    rows: Sequence[Row], levels: Sequence[Level], first: Row | None, per_case: Mapping[str, Sequence[float]] | None
) -> list[tuple[str, float]]:
    kpis = [level.kpi for level in levels]
    if first is None or not _whole(first.shown, kpis):
        return []
    configs = []
    for level in levels:
        value, relative = level.equal_within or (None, False)
        configs.append(LevelConfig(level.kpi, _STATS_DIRECTION[level.direction], value, relative))
    anchor = make_anchor(configs, first.shown, per_case)
    return [
        (row.id, _score_of(row.id, level_score, configs, anchor, row.shown)) for row in rows if _whole(row.shown, kpis)
    ]


def _score_of(name: str, score: Callable[..., float], *args: Any) -> float:
    """`score(*args)`, or a `ValueError` in a sentence when it is no number:
    a difference, or a difference over a tolerance or a range, that overflows."""
    try:
        number = _number(score(*args))
    except (ArithmeticError, ValueError):
        number = None
    if number is None:
        raise ValueError(f"{name}: its values lie too far from the starting point's to be ranked under this goal")
    return number


# -- the suggested points --------------------------------------------------


def suggested(
    curve_ids: Sequence[str],
    gains: Mapping[str, Mapping[str, float]],
    goal: Goal,
    ranges: Mapping[str, tuple[float, float]],
    says: Mapping[str, str],
) -> list[dict[str, str]]:
    """The points of the curve worth a look, `{"id", "why"}`: the best on each
    measure by gain (ties: the one ahead on the next measure, after the last
    the first; then the order), and the bend. Nothing is chosen by it."""
    if not curve_ids:
        return []
    kpis = [m.kpi for m in goal.measures]
    found, ends = [], []
    for k, m in enumerate(goal.measures):
        order = kpis[k:] + kpis[:k]
        end = max(curve_ids, key=lambda i: tuple(gains[i][kpi] for kpi in order))  # the first of equal ones
        ends.append(end)
        found.append({"id": end, "why": f"{'best' if m.direction == 'higher' else 'lowest'} {says.get(m.kpi) or m.kpi}"})
    places = {i: tuple((gains[i][k] - ranges[k][0]) / (ranges[k][1] - ranges[k][0]) for k in kpis) for i in curve_ids}
    bend = _bend(places, [places[end] for end in ends])
    if bend is not None:
        found.append({"id": bend, "why": "the bend"})
    return [entry for n, entry in enumerate(found) if entry not in found[:n]]


def _bend(places: Mapping[str, tuple[float, ...]], ends: Sequence[tuple[float, ...]]) -> str | None:
    """The point farthest on the better side from the line (two measures) or
    the plane (three) through `ends`; None when there is no such line or
    plane, when its normal, turned towards better, does not point up on every
    measure, or when no point lies beyond it."""
    if len(ends) == 2:
        (ax, ay), (bx, by) = ends
        normal = (ay - by, bx - ax)
    elif len(ends) == 3:
        (ax, ay, az), (bx, by, bz) = (tuple(q - p for p, q in zip(ends[0], end)) for end in ends[1:])
        normal = (ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx)
    else:
        return None
    length = math.hypot(*normal)
    if not length > 1e-12:
        return None
    if math.fsum(normal) < 0:
        length = -length
    unit = [n / length for n in normal]
    if not min(unit) > 1e-12:
        return None
    best, farthest = None, 1e-9
    for i, place in places.items():
        distance = math.fsum(n * (p - e) for n, p, e in zip(unit, place, ends[0]))
        if distance > farthest:
            best, farthest = i, distance
    return best


# -- the document ----------------------------------------------------------


def pct_of(gain: float | None, m: Measure, start: Start) -> float | None:
    """A gain (or a margin) in percent of the starting point's value; None
    where that says nothing (a starting value of 0) or is no finite number."""
    if gain is None:
        return None
    if unit_of(m, start) == "absolute":
        base = _base(m, start)
        return _number(100.0 * gain / abs(base)) if base else None
    try:
        return _number(pct_from_log(gain, _STATS_DIRECTION[m.direction]))
    except OverflowError:
        return None


def _within(pair: tuple[float, bool] | None) -> dict[str, Any] | None:
    return None if pair is None else {"value": pair[0], "relative": pair[1]}


def _readings(goal: Goal, rules: Mapping[str, Measure]) -> dict[str, Measure]:
    """How each measure of the document is read: the goal's as the goal says,
    the others as declared (`rules`)."""
    found = {m.kpi: m for m in goal.measures}
    for level in goal.levels[3:]:
        found[level.kpi] = replace(rules.get(level.kpi) or Measure(level.kpi, level.direction), direction=level.direction)
    for kpi, m in rules.items():
        found.setdefault(kpi, m)
    return found


def _values(row: Row | None, reading: Iterable[str]) -> dict[str, float]:
    """The shown values of a row with full data; a measure it lacks is left out."""
    if row is None or not row.full_data:
        return {}
    numbers = {kpi: _number(row.shown.get(kpi)) for kpi in reading}
    return {kpi: number for kpi, number in numbers.items() if number is not None}


def _plain(value: Any) -> Any:
    """A deep copy that strict JSON can say: a float that is no finite number
    is None, a tuple a list."""
    if isinstance(value, Mapping):
        return {str(key): _plain(each) for key, each in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(each) for each in value]
    return None if isinstance(value, float) and not math.isfinite(value) else value


NO_PICKS: Mapping[str, Any] = {}


def document(
    *,
    study: str,
    goal: Goal,
    start: Start,
    rows: Iterable[Row],
    noise: Mapping[str, MeasureNoise],
    rules: Mapping[str, Measure],
    per_case: Mapping[str, Sequence[float]] | None = None,
    picks: Mapping[str, Any] | None = NO_PICKS,
    notes: Iterable[str] = (),
) -> dict[str, Any]:
    """The trade-off document, schema 1: JSON-ready, without a NaN or an
    infinity. Every row is a point, the starting point's included (one row per
    id; that row as written, like `start`, and with full data: without it
    `start` has no values here, see `rank`). `picks` is what the study's picks
    are (None: they cannot be read). `rules` says how each measure the
    study and the harness declare is read, by name: a point with full data
    holds exactly those and the goal's. One without has no values: its cases
    and time limit were others. It is never on the curve, ranked or suggested,
    nor is one that breaks a limit or an `at_worst`."""
    _check(goal)
    rows = list(rows)
    reading = _readings(goal, rules)
    says = {kpi: m.says or kpi for kpi, m in reading.items()}
    broken = _broken(rows, goal, start, noise)
    full = [row for row in rows if row.full_data]
    standing = [row for row, broke in zip(rows, broken) if row.full_data and broke is None]
    ranked = {i: n for n, (i, _) in enumerate(rank(rows, goal, start, noise=noise, per_case=per_case), start=1)}
    found = gains(standing, goal.measures, start)
    on, beaten = curve(found, _margins(goal, noise), runs={row.id: row.runs for row in standing})
    members = set(on)
    spans = ranges([found[i] for i in on], noise, goal.measures, start)

    points = []
    better: list[str] = []
    for row, broke in zip(rows, broken):
        gain_pct: dict[str, float | None] = {}
        noise_pct: dict[str, float | None] = {}
        beyond = row.full_data and broke is None and row.id != start.id
        beyond_unknown = False
        for kpi, m in reading.items() if row.full_data else ():
            gain = gain_of(m, start, row.kpis.get(kpi))
            margin = margin_of(noise[kpi], row.runs) if gain is not None and kpi in noise else None
            gain_pct[kpi], noise_pct[kpi] = pct_of(gain, m, start), pct_of(margin, m, start)
        for m in goal.measures:
            gain = gain_of(reading[m.kpi], start, row.kpis.get(m.kpi)) if row.full_data else None
            if m.kpi not in noise:
                beyond_unknown = True  # nothing estimated: no gain in it is counted as beyond the noise
            elif gain is None or not gain > margin_of(noise[m.kpi], row.runs):
                beyond = False
        beyond = beyond and not beyond_unknown
        if beyond:
            better.append(row.id)
        stands = row.full_data and broke is None
        points.append({
            "id": row.id,
            "settings": _plain(row.settings),
            "round": row.round,
            "values": _values(row, reading),
            "gain_pct": gain_pct,
            "noise_pct": noise_pct,
            "beats_start": beyond,
            "full_data": row.full_data,
            "on_curve": stands and row.id in members,
            "beaten_by": beaten.get(row.id) if stands else None,
            "broke": broke,
            "rank": ranked.get(row.id) if stands else None,
        })

    said: dict[str, Any] = {"measures": [
        {
            "kpi": m.kpi, "says": says[m.kpi], "direction": m.direction,
            "unit": "%" if unit_of(m, start) == "log" else m.unit,
            "compared": unit_of(m, start), "at_worst": _within(m.at_worst),
        }
        for m in goal.measures
    ]}
    if goal.levels:
        said["levels"] = [
            {"kpi": v.kpi, "says": says[v.kpi], "direction": v.direction, "equal_within": _within(v.equal_within)}
            for v in goal.levels
        ]
    if goal.balance is not None:
        said["balance"] = _weights(goal)

    return {
        "schema": 1,
        "study": study,
        "goal": said,
        "start": {"id": start.id, "values": _values(_start_row(rows, start), reading)},
        "points": points,
        "better": {
            "ids": better,
            "unknown": [says[m.kpi] for m in goal.measures if m.kpi not in noise],
        },
        "suggested": suggested(on, found, goal, spans, says),
        "picks": None if picks is None else _plain(picks) if picks else {"allowed": 3, "used": []},
        "notes": [*_notes(goal, start, rows, full, reading, says, noise, len(on)), *notes],
    }


BETTER_ROW = "better than today on every measure, beyond the noise"
"""What the Note of a point that beats the starting point beyond the noise says."""


def better_sentence(better: Mapping[str, Any], name_of: Callable[[str], str]) -> str:
    """The sentence the trade-off page opens with, from a document's `better`
    (`ids`: the points better than the starting point on every measure of the
    goal by more than that point's own noise margin, `unknown`: the measures of
    the goal whose noise was not estimated, which no point is counted beyond).
    `name_of` says a point as the reader knows it (its number in the
    Combinations table)."""
    ids = [str(i) for i in better.get("ids") or []]
    unknown = [str(u) for u in better.get("unknown") or []]
    if unknown:  # a measure without noise: no point is counted as beyond it, so none is named
        return (f"No point is counted as better than today on every measure beyond the noise: the noise of "
                f"{', '.join(unknown)} is not known.")
    if not ids:
        return "No point is better than today on every measure beyond the noise: each one gives something up."
    names = [name_of(i) for i in ids]
    listed = names[0] if len(names) < 2 else ", ".join(names[:-1]) + " and " + names[-1]
    count = "1 point is" if len(ids) == 1 else f"{len(ids)} points are"
    return f"{count} {BETTER_ROW}: combination{'' if len(ids) == 1 else 's'} {listed}."


def _count(number: int, of: int | None = None) -> str:
    """"1 combination", "2 combinations", "1 of 3 combinations"."""
    noun = "combination" if (number if of is None else of) == 1 else "combinations"
    return f"{number} {noun}" if of is None else f"{number} of {of} {noun}"


CURVE_NOTE = ("A combination is left off the curve only when another is at least as good on every measure and clearly "
              "better, by more than the noise, on one.")
"""How the curve is drawn, where the noise is counted: a note of the document, which the page puts behind an (i)
"How the curve is drawn". It holds among the combinations that break no limit and have every measure."""


def counts_note(tried: int, full: int, on_curve: int, with_start: bool) -> str:
    """The document's counts in one line: "37 combinations tried (the starting point among them) · 36 measured on
    every case · 12 of those on the curve". Every count holds the starting point when it is among the rows, which
    the line says, as "How it ran" counts it; the Combinations table lists the others (one fewer)."""
    among = " (the starting point among them)" if with_start else ""
    return f"{_count(tried)} tried{among} · {full} measured on every case · {on_curve} of those on the curve"


def _notes(
    goal: Goal, start: Start, rows: Sequence[Row], full: Sequence[Row], reading: Mapping[str, Measure],
    says: Mapping[str, str], noise: Mapping[str, MeasureNoise], on_curve: int,
) -> list[str]:
    """What a reader of the document must know, in sentences: first the counts in one line (`counts_note`), then,
    where the noise is counted, how the curve is drawn (`CURVE_NOTE`, which the page shows behind an (i))."""
    found = [counts_note(len(rows), len(full), on_curve, start.id in {row.id for row in rows})]
    if any(noise.get(m.kpi, MeasureNoise()).sigma > 0 for m in goal.measures):
        found.append(CURVE_NOTE)
    for m in goal.measures:
        if m.kpi not in noise and any(_number(row.kpis.get(m.kpi)) is not None for row in full):
            found.append(f"the noise of {says[m.kpi]} is not known, so any difference in it counts")
    asked = {m.kpi for m in goal.measures} | {level.kpi for level in goal.levels}
    lacking: dict[int, list[str]] = {}  # how many combinations have it: the measures outside the goal
    for kpi, m in reading.items():
        if kpi in asked and _number(start.values.get(kpi)) is None:
            found.append(f"the starting point has no {says[kpi]}, so nothing can be compared with it on that")
        having = sum(_number(row.kpis.get(kpi)) is not None for row in full)
        if having < len(full) and kpi in asked:
            found.append(f"{_count(having, len(full))} {'has' if having == 1 else 'have'} {says[kpi]}")
        elif having < len(full):
            lacking.setdefault(having, []).append(says[kpi])
        below = sum(number <= 0 for number in (_number(row.kpis.get(kpi)) for row in full) if number is not None)
        if below and unit_of(m, start) == "log":
            found.append(f"{_count(below)} {'has' if below == 1 else 'have'} a value of {says[kpi]} at or below 0, which "
                         "cannot be compared as a percentage")
        pairs = ((_number(row.kpis.get(kpi)), _number(row.shown.get(kpi))) for row in full)
        if any(compared is not None and shown is not None and compared != shown for compared, shown in pairs):
            found.append(f"{says[kpi]} is compared per case, each case counting the same")
    if lacking:
        listed = (f"{', '.join(names)} ({'each ' if len(names) > 1 else ''}in {having} of {len(full)})"
                  for having, names in lacking.items())
        found.append(f"measures outside the goal that some combinations lack: {'; '.join(listed)}")
    for m in goal.measures:
        if unread_limit(m, _base(m, start)):
            found.append(unread_limit_sentence(says[m.kpi]))
    return found
