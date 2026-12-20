"""The model step's order for a study that trades measures: by the trade-off itself.

`param_tpe` (`search/tuning.py`) splits everything tried into a few good
configurations and the rest, and proposes where the good ones are dense
relative to the rest. In a study of one goal the split follows the rank score.
In a study that trades two or three measures that score is one round's mix of
them (`evaluate/balance.py`), so the good set is what that one mix favours,
and a small study of six rounds sees six mixes. With `tuning.TRADEOFF_MODEL`
on, the split follows the trade-off instead: what lies on the best curve is
good, whatever mix the round has.

`tradeoff_ranked` orders the observations that carry their gains
(`Observation.goals`, higher better on each) by curve: first those no other
beats on every measure at once, then those only the first beat, and so on.
Where the good set ends inside one curve, the places left go to the points
that add most to the area the chosen ones cover, one at a time, so the good
set spreads along the curve instead of crowding at one part of it.
Observations without gains (screened out, raced out, failed) follow, in the
order of their rank score, as before.

Borrow first. This is the idea behind Optuna's multi-objective TPE sampler
(Ozaki et al., 2020 and 2022): non-dominated rank, and a tie broken by the
contribution to the hypervolume. Optuna (MIT licence, runs locally, no
telemetry, actively maintained) passed the privacy, quality and security check
and was the default. On 2026-12-20 the maintainer chose to build the idea
inside evolvekit instead and keep Optuna out of evolvekit as a search engine,
for one goal and for two: it stays only the benchmark's yardstick. This module
is written from the idea; no Optuna code is copied. Unlike Optuna, the good
configurations are not weighed by their contribution: every good one counts
once, as in a study of one goal.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:  # annotations only: `tuning` imports this module
    from evolvekit.search.tuning import Observation

__all__ = ["tradeoff_ranked", "curves", "hypervolume"]

MARGIN = 0.1
"""The corner the area is measured from lies this share of each measure's
range below the worst value among the tied points (1 where the range is 0),
so the worst of them still adds an area of its own."""


def tradeoff_ranked(observations: Sequence["Observation"], wanted: int | None = None) -> list["Observation"]:
    """`observations` best first by the trade-off. Those with gains on two or
    more measures come first, by curve; inside the curve where the first
    `wanted` places run out (`tuning.n_good` of all observations when not
    given), those places go one at a time to the point that adds the most area.
    The rest of that curve and later curves keep their given order. Those
    without gains follow by rank score, highest first, the given order on a tie."""
    from evolvekit.search.tuning import n_good

    traded = [o for o in observations if o.goals is not None and len(o.goals) >= 2]
    width = {len(o.goals) for o in traded}  # type: ignore[arg-type]
    if len(width) > 1:
        raise ValueError(f"observations carry gains on different numbers of measures: {sorted(width)}")
    known = {id(o) for o in traded}
    rest = sorted((o for o in observations if id(o) not in known), key=lambda o: -o.fitness)
    wanted = n_good(len(observations)) if wanted is None else wanted
    ranked: list[Observation] = []
    for curve in curves([o.goals for o in traded]):  # type: ignore[misc]
        members = [traded[i] for i in curve]
        room = wanted - len(ranked)
        if 0 < room < len(members):
            members = _spread_first([o.goals for o in members], room, members)  # type: ignore[misc]
        ranked += members
    return ranked + rest


def curves(points: Sequence[Sequence[float]]) -> list[list[int]]:
    """The indices of `points`, curve by curve (higher is better on every
    measure): first those no other point beats, then those only the first
    beat, and so on. Inside a curve, in the given order. Equal points share a
    curve."""
    left = list(range(len(points)))
    out: list[list[int]] = []
    while left:
        curve = [i for i in left if not any(_beats(points[j], points[i]) for j in left)]
        out.append(curve)
        left = [i for i in left if i not in curve]
    return out


def hypervolume(points: Sequence[Sequence[float]], corner: Sequence[float]) -> float:
    """The volume the points cover from `corner` (higher is better): the union
    of the boxes between the corner and each point. Exact, by slices along the
    last measure; a point not above the corner on every measure covers nothing."""
    inside = [tuple(p) for p in points if all(x > c for x, c in zip(p, corner))]
    if not inside:
        return 0.0
    if len(corner) == 1:
        return max(p[0] for p in inside) - corner[0]
    inside.sort(key=lambda p: -p[-1])
    total = 0.0
    for k, point in enumerate(inside):
        below = inside[k + 1][-1] if k + 1 < len(inside) else corner[-1]
        height = point[-1] - below
        if height > 0:
            total += height * hypervolume([p[:-1] for p in inside[: k + 1]], corner[:-1])
    return total


def _beats(a: Sequence[float], b: Sequence[float]) -> bool:
    """`a` is no worse than `b` on any measure and better on one."""
    return all(x >= y for x, y in zip(a, b)) and any(x > y for x, y in zip(a, b))


def _spread_first(goals: list[Sequence[float]], room: int, members: list["Observation"]) -> list["Observation"]:
    """`members` reordered so the first `room` are chosen greedily by the area
    each adds to those chosen before it; the others follow in the given order.
    A tie goes to the earlier member."""
    corner = []
    for m in range(len(goals[0])):
        values = [g[m] for g in goals]
        span = max(values) - min(values)
        corner.append(min(values) - (MARGIN * span if span > 0 else 1.0))
    chosen: list[int] = []
    for _ in range(room):
        base = hypervolume([goals[i] for i in chosen], corner)
        best, gain = -1, -1.0
        for i in range(len(members)):
            if i in chosen:
                continue
            added = hypervolume([goals[j] for j in chosen] + [goals[i]], corner) - base
            if added > gain:
                best, gain = i, added
        chosen.append(best)
    return [members[i] for i in chosen] + [m for i, m in enumerate(members) if i not in chosen]
