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
* `area`: how much of the trade-off a set of combinations covers, from a
  reference corner (`corner`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

from evolvekit.stats import margin_log, t_scale

__all__ = [
    "Measure", "Start", "MeasureNoise", "unit_of", "gain_of", "gains", "margin_of", "measure_noise",
    "noise_from_rows", "beats", "curve", "ranges", "balance_score", "area", "area_share", "corner",
]

SUM_SHARE = 0.05
"""The weight of the sum term of `balance_score`: enough to break ties of the
worst-off measure, too little to choose against it."""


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
    sign, base, number = _sign(m), _base(m, start), _number(value)
    if base is None or number is None:
        return None
    if unit_of(m, start) == "absolute":
        return _number(sign * (number - base))
    return sign * (math.log(number) - math.log(base)) if number > 0 else None


def gains(rows: Iterable[Any], measures: Sequence[Measure], start: Start) -> dict[str, dict[str, float | None]]:
    """Per row id, the gain on every measure; a measure a row lacks is None."""
    found: dict[str, dict[str, float | None]] = {}
    for row in rows:
        values = _field(row, "kpis") or {}
        found[_field(row, "id")] = {m.kpi: gain_of(m, start, values.get(m.kpi)) for m in measures}
    return found


# -- noise -----------------------------------------------------------------


def margin_of(noise: MeasureNoise, runs: int) -> float:
    """`2 * sigma / sqrt(runs)`, widened to Student's t at the estimate's
    degrees of freedom: two equal combinations' means over `runs` runs differ
    with an sd of `sqrt 2 * sigma / sqrt(runs)`, so the margin is `z = sqrt 2`
    sd of the difference -- the form of `Cascade._noise_margin` -- and one
    given one of them is ahead by more than it 7.9 % of the time. 0 without
    noise."""
    if not noise.sigma > 0:
        return 0.0
    return 2.0 * noise.sigma / math.sqrt(max(1, runs)) * t_scale(math.sqrt(2.0), noise.df)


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
    the noise larger than this) and the same relative noise on each. No noise
    is claimed (`MeasureNoise()`) with fewer than two runs per case, without a
    cv, or at a starting value of 0, which a relative spread says nothing
    about."""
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


def _ahead(a: Mapping[str, float], b: Mapping[str, float], margins: Mapping[str, float]) -> bool:
    """`beats` for two that have every measure."""
    ahead = False
    for kpi, margin in margins.items():
        if a[kpi] < b[kpi]:
            return False
        if a[kpi] > b[kpi] + margin:
            ahead = True
    return ahead


def beats(a: Mapping[str, float | None], b: Mapping[str, float | None], margins: Mapping[str, float]) -> bool:
    """Whether `a` is at least as good as `b` on every measure of `margins`
    and better on one by more than that measure's margin. False when either
    lacks a measure. At margins of 0 this is the literal rule."""
    return _whole(a, margins) and _whole(b, margins) and _ahead(a, b, margins)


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
    known: dict[int, Mapping[str, float]] = {}

    def at(n: int) -> Mapping[str, float]:
        if n not in known:
            known[n] = margins(n)
        return known[n]

    kpis = list(at(1))
    whole = {i: gain for i, gain in gains.items() if _whole(gain, kpis)}

    def wins(a: str, b: str) -> bool:
        return _ahead(whole[a], whole[b], at(min(runs.get(a, 1), runs.get(b, 1))))

    on = [i for i in whole if not any(wins(other, i) for other in whole if other != i)]
    members = set(on)
    beaten = {i: next(top for top in on if wins(top, i)) for i in whole if i not in members}
    return on, beaten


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
    and increasing in every gain. Needs a gain on every measure."""
    parts = []
    for m in measures:
        low, high = ranges[m.kpi]
        parts.append(((gain[m.kpi] - low) / (high - low), weights[m.kpi]))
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
