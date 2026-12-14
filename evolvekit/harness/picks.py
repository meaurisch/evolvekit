"""Picks: a point of a trade-off, with a role per measure, to be checked on the
held-back cases.

`plan_pick` says what a pick would be, or refuses it in a sentence: the point
is read from the run's trade-off document, its roles are pre-filled from the
search's own numbers (`prefill`) and changed as asked. It writes nothing.

The picks of a study are counted in one file, `<study>/picks.json`, across its
runs and goals, because the held-back cases are what a check spends. It is read
by `entries`, `counting`, `unfinished`, `family`, `used`, `finished`, `answer`,
and written by `declare` and `update` under the study's one lock
(`study_lock`). An entry is written before the first held-back case runs for it
and never removed; of it only how far its check came changes (`MOVING`).
"""

from __future__ import annotations

import json
import math
import os
import socket
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterator, Mapping, Sequence

from evolvekit.confirm import BASELINE, PICKS_ALLOWED, _allowed_words, pick_alpha
from evolvekit.config import LevelConfig
from evolvekit.evaluate import tradeoff
from evolvekit.evaluate.levels import level_steps, make_anchor
from evolvekit.harness import HarnessError
from evolvekit.harness.study import Study, finite_within
from evolvekit.leaderboard import read_rows
from evolvekit.ledger import REPLACE_ATTEMPTS, REPLACE_PAUSE_S, _atomic_write
from evolvekit.lock import lock_owner_alive

if TYPE_CHECKING:
    from evolvekit.harness.manifest import Harness

__all__ = ["EQUAL", "LedgerUnreadable", "MIN_CASES", "PICKS", "PickNotFound", "PickPlan", "PickRefused", "Role",
           "SECOND_READ", "STAYED", "allowance", "allowances", "answer", "counting", "declare", "draft", "entries", "entry_plan", "family",
           "finished", "finishes", "first_pick", "same_check", "place", "plan_pick", "prefill", "roles_of_levels", "searched",
           "study_lock", "unfinished", "update", "used"]

PICKS = "picks.json"
LOCK = "picks.lock"
SCHEMA = 1
ROLES = ("must_gain", "may_lose", "report")
STATES = ("checking", "stopped", "done")

MIN_CASES = 2
"""The held-back cases a pick needs, each of other content: below two there is no chance to read."""

SECOND_READ: tuple[int, ...] = (1,)
"""The picks of a study, by `ordinal`, whose answer may be read a second time:
the first only, design 9.5's first lever, measured by the null simulation of the
picks (`tests/picks_null.py`, decision 22 of plan v2-1c)."""

MOVING = frozenset({"state", "finished_at", "active_s", "seeds", "begun", "reads", "decision", "limited_by"})
"""What of an entry changes while it is checked. Everything else was fixed when it was declared."""

NO_GAIN = "no gain was beyond the noise in the search"
"""The note on a plan whose "must gain" is not a gain the search showed."""

_WORDS = {1: "one", 2: "two", 3: "three", 4: "four"}
_DIRECTION = {"lower": "minimize", "higher": "maximize"}


def place(entry: Mapping[str, Any]) -> int:
    """How a pick is said in words for people: its place among the study's picks that count (`ordinal`, the
    "1" of "pick 1 of 3"). `n`, its number in `picks.json`, is the key: of its folder `confirm/pick-<n>`, of
    `job.json`'s `final.pick`, of the verdict's `pick` and of `--finish N`. The two differ only once the
    study's held-back cases changed and earlier picks stopped counting."""
    return int(entry.get("ordinal") or entry["n"])


class PickRefused(HarnessError):
    """A pick that cannot be checked, in one sentence."""


class LedgerUnreadable(PickRefused):
    """`picks.json` is there and cannot be read: how many picks are used is not known, so none can be checked."""


class PickNotFound(PickRefused):
    """A pick of a run, or of a point of it, that is not there (the API's 404; any other refusal is a 409)."""


# ---------------------------------------------------------------------------
# roles
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Role:
    """What a check has to show of one measure: a gain ("must_gain"), or no
    loss beyond `value` ("may_lose": a fraction of the starting point's value
    when `relative`, else in the measure's own units); "report" is not judged."""

    role: str
    value: float | None = None
    relative: bool = True

    def words(self, says: str, unit: str = "") -> str:
        if self.role == "must_gain":
            return f"{says} must improve"
        if self.role == "may_lose":
            return f"{says} may worsen by up to {_allowed_words({'value': self.value, 'relative': self.relative}, unit)}"
        return f"{says} is only shown, not judged"

    def to_json(self) -> dict[str, Any]:
        return {"role": self.role, "value": self.value, "relative": self.relative}

    @staticmethod
    def from_json(raw: Any) -> "Role":
        """The role `to_json` wrote; a `ValueError` for anything else."""
        if not isinstance(raw, Mapping) or raw.get("role") not in ROLES:
            raise ValueError(f"{raw!r} is no role")
        if raw["role"] != "may_lose":
            return Role(raw["role"])
        value, relative = tradeoff._number(raw.get("value")), raw.get("relative")
        if value is None or value < 0 or not isinstance(relative, bool):
            raise ValueError(f"{dict(raw)!r:.80} does not say how much may be lost")
        return Role("may_lose", value, relative)


def _says(m: tradeoff.Measure) -> str:
    return m.says or m.kpi


def _base(m: tradeoff.Measure, start: tradeoff.Start) -> float:
    """The size of the starting point's value, 0 when it has none."""
    return abs(start.values.get(m.kpi) or 0.0)


def _most(m: tradeoff.Measure, start: tradeoff.Start, relative: bool) -> float:
    """The measure's `at_worst` as an allowance of that kind: infinite without
    one, and where the two kinds cannot be converted (a starting value of 0)."""
    if m.at_worst is None:
        return math.inf
    value, given = m.at_worst
    if given == relative:
        return value
    base = _base(m, start)
    if not base:
        return math.inf
    return value / base if relative else value * base


def _gains(kpi: str, gains: Mapping[str, Any], margins: Mapping[str, Any]) -> bool:
    """Whether the search showed a gain on the measure, beyond its noise."""
    return gains[kpi] > (margins.get(kpi) or 0.0)


def _two_digits_up(value: float) -> float:
    """`value` (above 0) rounded up to two significant digits, not on the last bits of a float; itself where that
    would be more than a float holds."""
    exact = Decimal(value)
    place = exact.adjusted() - 1
    found = float(f"{math.ceil(exact.scaleb(-place) - Decimal('1e-9'))}e{place}")
    return found if math.isfinite(found) else value


def _may_lose(point: Mapping[str, Any], m: tradeoff.Measure, start: tradeoff.Start, gain: float,
              margin: float) -> Role | None:
    """The loss the search saw and one noise margin, rounded up, and never
    above `at_worst`: in percent, or in the measure's units where it is
    compared as a difference and a percentage says nothing, or is all of the
    starting point's value where higher is better. None when nothing says how
    much that is."""
    gain_pct = point["gain_pct"].get(m.kpi)
    if gain_pct is not None:
        pct = max(0.0, -gain_pct) + (point["noise_pct"].get(m.kpi) or 0.0)
        x = max(1.0, math.ceil(2.0 * pct - 1e-9) / 2.0)
        value = min(x / 100.0, _most(m, start, True))
        if m.direction != "higher" or value < 1:
            return Role("may_lose", value, True)
    if tradeoff.unit_of(m, start) == "log":
        return None  # all of it, which judges nothing; and the gain is a logarithm, not an amount
    amount = max(0.0, -gain) + margin
    if not 0 < amount < math.inf:
        return None
    return Role("may_lose", min(_two_digits_up(amount), _most(m, start, False)), False)


def prefill(point: Mapping[str, Any], measures: Sequence[tradeoff.Measure], start: tradeoff.Start, *,
            gains: Mapping[str, float], margins: Mapping[str, float]) -> dict[str, Role | None]:
    """A role per measure from the search's own numbers of `point` (an entry of
    a trade-off document's `points`): `gains` and `margins` (`tradeoff.gain_of`,
    `margin_of`) by measure, in its unit. A gain beyond its margin must gain;
    any other measure may lose what `_may_lose` says, None when nothing does.
    When no measure gains beyond its noise, the one nearest to it must gain:
    the largest gain in margins, and among measures without a margin (whose
    gain is 0 or a loss) the largest in percent."""
    found: dict[str, Role | None] = {}
    for m in measures:
        if _gains(m.kpi, gains, margins):
            found[m.kpi] = Role("must_gain")
        else:
            found[m.kpi] = _may_lose(point, m, start, gains[m.kpi], margins.get(m.kpi) or 0.0)

    def nearest(m: tradeoff.Measure) -> tuple[float, float]:
        gain, margin, pct = gains[m.kpi], margins.get(m.kpi) or 0.0, point["gain_pct"].get(m.kpi)
        return (gain / margin if margin > 0 else 0.0 if gain >= 0 else -math.inf), -math.inf if pct is None else pct

    if measures and not any(_gains(m.kpi, gains, margins) for m in measures):
        found[max(measures, key=nearest).kpi] = Role("must_gain")
    return found


def roles_of_levels(point: Mapping[str, Any], goal: tradeoff.Goal, start_row: Mapping[str, Any], *,
                    per_case: Mapping[str, Sequence[float]] | None = None) -> dict[str, Role] | None:
    """The roles of a pick of `point` (an entry of a trade-off document) under a goal of levels in order
    (design 10, decision 11 of plan v2-1c), read as `tradeoff.rank` reads it: `level_steps` of the point's
    shown values against the anchor of the starting point's (`start_row`, its entry; `per_case` the pool's
    values of it per case). The deciding level is the first whose step is not 0 (half a tolerance or more
    apart), else the last when the point is better there; it must gain. Each level above it may lose up to
    its `equal_within`, in its units where the starting value is 0; the levels below are reported. None when
    there is no deciding level, or a value of a level is missing."""
    levels = goal.levels
    values, base = point.get("values") or {}, start_row.get("values") or {}
    kpis = [level.kpi for level in levels]
    if len(levels) < 2 or any(tradeoff._number(values.get(kpi)) is None or tradeoff._number(base.get(kpi)) is None
                              for kpi in kpis):
        return None
    configs = [LevelConfig(level.kpi, _DIRECTION[level.direction], *(level.equal_within or (None, False)))
               for level in levels]
    anchor = make_anchor(configs, {kpi: float(base[kpi]) for kpi in kpis}, per_case)
    steps = level_steps(configs, anchor, {kpi: float(values[kpi]) for kpi in kpis})
    deciding = next((index for index, step in enumerate(steps) if step != 0), None)
    if deciding is None:
        last = levels[-1]
        gain = (1.0 if last.direction == "higher" else -1.0) * (float(values[last.kpi]) - float(base[last.kpi]))
        if not gain > 0:
            return None
        deciding = len(levels) - 1
    roles: dict[str, Role] = {}
    for index, level in enumerate(levels):
        if index < deciding:
            value, relative = level.equal_within  # type: ignore[misc]  # every level but the last has one
            roles[level.kpi] = Role("may_lose", value, relative and float(base[level.kpi]) != 0)
        else:
            roles[level.kpi] = Role("must_gain") if index == deciding else Role("report")
    return roles


def allowance(text: str, m: tradeoff.Measure, start: tradeoff.Start) -> Role:
    """"may lose" as it is asked for: "3 %" of the starting point's value, or a
    number in the measure's own units. Refused, naming the measure, when it is
    neither, or is no limit on this measure."""
    says = _says(m)
    try:
        given = finite_within(text)
    except ValueError as exc:
        raise PickRefused(f"{says}: {exc}") from None
    if given is None:
        raise PickRefused(f"{says}: say how much it may lose")
    role = Role("may_lose", *given)
    if role.relative and not _base(m, start):
        raise PickRefused(f"{says}: its starting value is 0, so a percentage of it says nothing; give a number in its units")
    log = tradeoff.unit_of(m, start) == "log"
    if role.relative and m.direction == "higher" and given[0] >= 1:
        raise PickRefused(f"{says}: it can lose at most everything, so what it may lose has to be under 100 %" if log else
                          f"{says}: it is compared as a difference, so 100 % or more of its starting value is said as a "
                          "number in its units")
    if log and not role.relative and m.direction == "higher" and given[0] >= _base(m, start):
        whole = _allowed_words({"value": _base(m, start), "relative": False}, m.unit)
        raise PickRefused(f"{says}: it can lose at most everything, so what it may lose has to be under its starting value, "
                          f"{whole}")
    if given[0] > _most(m, start, role.relative) * (1 + 1e-12):
        most = _allowed_words({"value": m.at_worst[0], "relative": m.at_worst[1]}, m.unit)
        raise PickRefused(f"{says}: the goal allows a loss of at most {most}")
    return role


# ---------------------------------------------------------------------------
# the plan of a pick
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PickPlan:
    """A pick as it would be checked. Nothing is recorded by making one."""

    id: str
    settings: dict[str, Any]
    goal: str
    """The file name of the trade-off document of its goal."""
    cases: list[dict[str, Any]]
    """The run's held-back cases, `{"name", "digest"}`."""
    measures: tuple[tradeoff.Measure, ...]
    """The goal's measures, in its order."""
    roles: dict[str, Role]
    prefilled: dict[str, Role]
    """The roles as pre-filled; a measure the search says nothing of has none."""
    gain_pct: dict[str, float | None]
    noise_pct: dict[str, float | None]
    notes: tuple[str, ...] = ()
    reread_of: int | None = None
    """The pick whose stored runs answer this one."""

    def judged(self) -> list[dict[str, Any]]:
        """The measures as a comparison is declared with (`Comparison.measures`):
        the judged ones in the goal's order, then the reported ones."""
        ordered = sorted(self.measures, key=lambda m: self.roles[m.kpi].role == "report")
        found = []
        for m in ordered:
            role = self.roles[m.kpi]
            allowed = {"value": role.value, "relative": role.relative} if role.role == "may_lose" else None
            found.append({"kpi": m.kpi, "says": _says(m), "unit": m.unit, "direction": _DIRECTION[m.direction],
                          "role": role.role, "allowed": allowed})
        return found

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id, "settings": self.settings, "goal": self.goal, "cases": self.cases,
            "measures": [{"kpi": m.kpi, "says": _says(m), "unit": m.unit, "direction": m.direction} for m in self.measures],
            "roles": {kpi: role.to_json() for kpi, role in self.roles.items()},
            "prefilled": {kpi: role.to_json() for kpi, role in self.prefilled.items()},
            "words": [self.roles[m.kpi].words(_says(m), m.unit) for m in self.measures],
            "gain_pct": self.gain_pct, "noise_pct": self.noise_pct, "notes": list(self.notes), "reread_of": self.reread_of,
        }


def _listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _cases(root: Path, study: Study) -> list[dict[str, Any]]:
    """The study's held-back cases as an entry of the ledger holds them."""
    from evolvekit.harness import memory

    return [{"name": case, "digest": memory.case_digest(Path(root) / case)} for case in study.test]


def _different(cases: Sequence[Mapping[str, Any]]) -> int:
    """How many of the held-back cases are of other content than the rest."""
    return len({case["digest"] or case["name"] for case in cases})


def _enough(cases: Sequence[Mapping[str, Any]]) -> None:
    """Refuse fewer than `MIN_CASES` held-back cases of other content than the rest."""
    different = _different(cases)
    if different < MIN_CASES:
        raise PickRefused(f"a point is checked on at least {_WORDS[MIN_CASES]} held-back cases, and this study holds back "
                          f"{_WORDS.get(different, different) if different else 'none'}")


def _one_of_each(cases: Sequence[Mapping[str, Any]]) -> None:
    """Refuse held-back cases of which two or more share their content: the
    check would count that content once per file, while the level a pick is
    judged at counts it once (`_different`). Measured, such a study says a
    false "use" in 22 to 30 % of studies with the informed chooser, and in 9.5
    to 15 % with the search-only one (decision 22 of plan v2-1c)."""
    groups: dict[str, list[str]] = {}
    for case in cases:
        groups.setdefault(case["digest"] or case["name"], []).append(case["name"])
    same = [_listed(names) for names in groups.values() if len(names) > 1]
    if same:
        raise PickRefused(f"held-back cases {same[0]} have the same content"
                          + "".join(f", and so do {names}" for names in same[1:])
                          + "; keep only one of each in the study before a point is picked")


def plan_pick(root: Path, run_id: str, point: str, *, gain: Sequence[str] = (), may_lose: Mapping[str, str] | None = None,
              goal_file: Path | None = None, report: Sequence[str] = ()) -> PickPlan:
    """What a pick of `point` of the run `run_id` would check: under the run's
    own goal, or the one of `goal_file` (as `study rerank` reads it; the
    study's first pick only), with the pre-filled roles changed by `gain` (the
    measures that must gain), `may_lose` (an `allowance` by measure) and
    `report` (the measures shown, not judged; one must still gain).
    Nothing is run or written; what cannot be checked is refused in one
    sentence (`PickRefused`; `PickNotFound` when the run or the point is not there)."""
    from evolvekit.app import AppError, jobs
    from evolvekit.harness import rerank
    from evolvekit.harness.execute import read_job

    root = Path(root)
    try:
        jobs.run_folder(root, run_id)
    except AppError as exc:
        raise PickNotFound(str(exc)) from None
    try:
        run_dir = rerank._run_dir(root, run_id)  # noqa: SLF001
        searched(run_id, read_job(run_dir) or {})
        return _plan(root, run_dir, point, gain=gain, may_lose=may_lose or {}, goal_file=goal_file, report=report)
    except PickRefused:
        raise
    except HarnessError as exc:
        raise PickRefused(str(exc)) from None


def allowances(asked: Sequence[str]) -> dict[str, str]:
    """`--may-lose` as it is given on a command line, `MEASURE=AMOUNT` each (`cost=3%`), by measure; refused
    in a sentence when one is not of that form, or a measure is named twice. The amounts are read by `allowance`."""
    found: dict[str, str] = {}
    for text in asked:
        kpi, given, amount = str(text).partition("=")
        kpi, amount = kpi.strip(), amount.strip()
        if not given or not kpi or not amount:
            raise PickRefused(f"--may-lose {text}: say a measure and how much it may lose, as cost=3%")
        if kpi in found:
            raise PickRefused(f"--may-lose names {kpi} twice")
        found[kpi] = amount
    return found


def finishes(root: Path, run_id: str, point: str, *, gain: Sequence[str] = (), may_lose: Mapping[str, str] | None = None,
             goal_file: Path | None = None, report: Sequence[str] = ()) -> dict[str, Any] | None:
    """The run's pick whose check is not finished, when a pick of `point` asks for that one: the same point,
    and no roles, or roles and a goal it has (an `allowance` read as the same amount). None for any other
    pick, which `plan_pick` judges (and refuses while that one is not finished). Its ledger as `entries`."""
    from evolvekit.harness import rerank

    entry = unfinished(Path(root), run=run_id)
    if entry is None or entry["id"] != point:
        return None
    if goal_file is not None and rerank.document_name(Path(goal_file)) != entry.get("goal"):
        return None
    roles = {kpi: Role.from_json(raw) for kpi, raw in entry["roles"].items()}
    if any(roles.get(kpi) != Role("must_gain") for kpi in gain) or any(roles.get(kpi) != Role("report") for kpi in report):
        return None
    for kpi, text in (may_lose or {}).items():
        try:
            given = finite_within(text)
        except ValueError:
            return None
        if given is None or roles.get(kpi) != Role("may_lose", *given):
            return None
    return entry


def entry_plan(root: Path, entry: Mapping[str, Any]) -> PickPlan:
    """The plan of a pick as the ledger holds it (`entry`, as `entries` reads it): the point, its settings,
    goal, held-back cases and roles as they were declared, its measures in the order of its roles, with the
    names and units it was judged in (`judged`); what the search showed of it (`gain_pct`, `noise_pct`) as
    the run's trade-off document of its goal says, None where that says nothing. Its roles are the ones it
    is pre-filled with: they are not changed any more. A `ValueError` for an entry that does not say them."""
    judged = {m["kpi"]: m for m in entry.get("judged") or [] if isinstance(m, Mapping) and "kpi" in m}
    ways = {way: direction for direction, way in _DIRECTION.items()}
    measures = []
    for kpi in entry["roles"]:
        said = judged.get(kpi) or {}
        if said.get("direction") not in ways:
            raise ValueError(f"pick {entry['n']} does not say which way is better on {kpi}")
        measures.append(tradeoff.Measure(kpi, ways[said["direction"]], says=str(said.get("says") or ""),
                                         unit=str(said.get("unit") or "")))
    roles = {kpi: Role.from_json(raw) for kpi, raw in entry["roles"].items()}
    try:
        shown = json.loads((Path(root) / "runs" / str(entry["run"]) / str(entry.get("goal"))).read_text(encoding="utf-8"))
        point = next((p for p in shown.get("points") or [] if isinstance(p, Mapping) and p.get("id") == entry["id"]), {})
    except (OSError, ValueError, AttributeError, RecursionError):
        point = {}
    return PickPlan(
        id=str(entry["id"]), settings=dict(entry["settings"]), goal=str(entry.get("goal")), cases=list(entry.get("cases") or []),
        measures=tuple(measures), roles=roles, prefilled=dict(roles),
        gain_pct={m.kpi: (point.get("gain_pct") or {}).get(m.kpi) for m in measures},
        noise_pct={m.kpi: (point.get("noise_pct") or {}).get(m.kpi) for m in measures},
        reread_of=entry.get("reread_of"))


def searched(run_id: str, job: Mapping[str, Any], *, inside: bool = False) -> None:
    """Refuse a run (its `job.json`) whose search has not ended by itself;
    `inside` the run's own process, the phase is still the search's."""
    search = job.get("search") or {}
    if not search or (job.get("phase") == "search" and not inside):  # ended from outside: only its process is gone
        raise PickRefused(f"the search of run {run_id} has not ended, so no point can be checked yet")
    if search.get("aborted"):
        raise PickRefused(f"the search of run {run_id} was aborted: {search.get('stop_reason')}")


STAYED = "the starting point stayed the best: there is nothing to check"
"""Why a run whose first point in the goal's order is the starting point checks nothing (`first_pick`)."""
EQUAL = "the best point equals the starting point within the tolerances"
"""Why a run whose first point in the goal's order differs from the start on no level checks nothing (`first_pick`)."""
NO_BEND = "the trade-off has no bend, so the search picked no point by itself"


def _no_value(point: Mapping[str, Any], goal: tradeoff.Goal, start_row: Mapping[str, Any]) -> str | None:
    """The words of the first level on which `point` or the starting point (`start_row`) has no value; None when
    both have one on every level."""
    values, base = point.get("values") or {}, start_row.get("values") or {}
    for level in goal.levels:
        if tradeoff._number(values.get(level.kpi)) is None or tradeoff._number(base.get(level.kpi)) is None:  # noqa: SLF001
            said = next((_says(m) for m in goal.measures if m.kpi == level.kpi), level.kpi)
            first = said.split(" ", 1)[0]  # inside a sentence: "Items picked" -> "items picked"; "KPI" stays
            return said[0].lower() + said[1:] if first[:1].isupper() and first[1:] == first[1:].lower() else said
    return None


def first_pick(root: Path, run_id: str) -> PickPlan | str:
    """The first pick the search of run `run_id` makes by itself, as its study's `pick` says (its own copy,
    `execute.run_study_of`): the bend of its trade-off (`bend`), or the first point in the order of its levels
    (`levels`), with the roles pre-filled. A sentence instead when there is nothing to check: the first point
    is the starting point (`STAYED`), or equals it within every tolerance (`EQUAL`). Refused (`PickRefused`)
    as a pick by hand is, and when there is no such point. Asked inside the run's own process, whose phase is
    still the search's: whether the search ended so that a point may be picked is the caller's."""
    from evolvekit.harness import rerank

    root = Path(root)
    run_dir = root / "runs" / run_id
    try:
        study, harness = rerank._study(root, run_dir), rerank._harness(root, run_dir)  # noqa: SLF001
        if study.pick not in ("bend", "levels") or not study.trades:
            raise PickRefused("this run waits for a person to pick a point")
        found = rerank.pool(run_dir, limits=None)
        goal = rerank.study_goal(study, harness)
        document = rerank.document_of(found, goal, study=root.name)
    except PickRefused:
        raise
    except HarnessError as exc:
        raise PickRefused(str(exc)) from None
    start = document["start"]["id"]
    if study.pick == "bend":
        point = next((entry["id"] for entry in document["suggested"] if entry["why"] == "the bend"), None)
        if point is None:
            raise PickRefused(NO_BEND)
        if point == start:
            raise PickRefused("the bend of the trade-off is the starting point, so there is nothing to check")
    else:
        ranked = sorted((entry for entry in document["points"] if entry["rank"] is not None), key=lambda e: e["rank"])
        if not ranked:
            raise PickRefused("no point is ranked in the order of the goal's levels, so the search picked none")
        point = ranked[0]["id"]
        if point == start:
            return STAYED
        missing = _no_value(ranked[0], goal, document["start"])
        if missing is not None:  # no value is not "equal within the tolerances"
            raise PickRefused(f"the first point in the order of the goal's levels has no value of {missing}, so the search "
                              "picked none")
        if roles_of_levels(ranked[0], goal, document["start"], per_case=found.per_case) is None:
            return EQUAL
    try:
        return _plan(root, run_dir, point, gain=(), may_lose={}, goal_file=None)
    except PickRefused:
        raise
    except HarnessError as exc:
        raise PickRefused(str(exc)) from None


def _plan(root: Path, run_dir: Path, point: str, *, gain: Sequence[str], may_lose: Mapping[str, str],
          goal_file: Path | None, report: Sequence[str] = ()) -> PickPlan:
    """`plan_pick` of a run that is known to be one that can be picked from."""
    from evolvekit.harness import rerank
    from evolvekit.harness.execute import TRADEOFF

    study, harness = rerank._study(root, run_dir), rerank._harness(root, run_dir)  # noqa: SLF001
    if not study.trades:
        raise PickRefused("this run has one goal, so its final check is the check")
    cases = _cases(root, study)
    _enough(cases)
    for case in cases:
        if case["digest"] is None:
            raise PickRefused(f"held-back case {case['name']} cannot be read, so no point can be checked")
    _one_of_each(cases)
    before = counting(root, cases)
    _room(root, run_dir.name, before)
    goal, limits = _goal(study, harness, before, goal_file)
    rules = rerank.measures_of(study, harness)
    measures = (*goal.measures, *(replace(rules[level.kpi], direction=level.direction) for level in goal.levels[3:]))
    _in_family(before, measures, rules)

    found = rerank.pool(run_dir, limits=limits, own_at_worst=goal_file is not None)
    document = rerank.document_of(found, goal, study=root.name, limits=limits)
    entry = _point(document, run_dir.name, point)
    row = next(row for row in found.rows if row.id == point)
    gains: dict[str, float] = {}
    margins: dict[str, float] = {}
    for m in measures:
        mine = tradeoff.gain_of(m, found.start, row.kpis.get(m.kpi))
        if mine is None:
            raise PickRefused(f"{_says(m)} of {point} cannot be compared with the starting point's, so {point} cannot be "
                              "checked on it")
        gains[m.kpi] = mine
        margins[m.kpi] = tradeoff.margin_of(found.noise[m.kpi], row.runs) if m.kpi in found.noise else 0.0

    # Goals in order pre-fill by their order (`roles_of_levels`); where that says nothing, by the search's numbers.
    prefilled: dict[str, Role | None] = dict(roles_of_levels(entry, goal, document["start"], per_case=found.per_case)
                                             or prefill(entry, measures, found.start, gains=gains, margins=margins))
    roles = _changed(prefilled, measures, found.start, gain=gain, may_lose=may_lose, report=report)
    notes = () if any(_gains(m.kpi, gains, margins) for m in measures) else (NO_GAIN,)
    notes += tuple(unchanged_note(_says(m), _different(cases)) for m in measures
                   if roles[m.kpi].role == "may_lose" and m.kpi in found.unchanged.get(point, ()))
    return PickPlan(
        id=point, settings=entry["settings"], goal=TRADEOFF if goal_file is None else rerank.document_name(Path(goal_file)),
        cases=cases, measures=measures, roles=roles,
        prefilled={kpi: role for kpi, role in prefilled.items() if role is not None},
        gain_pct={m.kpi: entry["gain_pct"].get(m.kpi) for m in measures},
        noise_pct={m.kpi: entry["noise_pct"].get(m.kpi) for m in measures}, notes=notes,
        reread_of=_reread_of(root, run_dir.name, point, entry["settings"], measures, roles, cases, before),
    )


def _room(root: Path, run_id: str, before: Sequence[Mapping[str, Any]]) -> None:
    """Refuse a pick while another is unfinished, and the fourth."""
    open_ = _unfinished(root, before)
    if open_ is not None:
        where = "" if open_["run"] == run_id else f" of run {open_['run']}"
        raise PickRefused(f"pick {place(open_)} ({open_['id']}){where} is not finished: finish its check first")
    if len(before) >= PICKS_ALLOWED:
        raise PickRefused(f"the {_WORDS[PICKS_ALLOWED]} picks of this study are used; a new study that holds back other "
                          "cases can check more")


def _in_family(before: Sequence[Mapping[str, Any]], measures: Sequence[tradeoff.Measure],
               rules: Mapping[str, tradeoff.Measure]) -> None:
    """Refuse a pick that judges a measure the study's first pick did not."""
    known = family(before)
    outside = [_says(m) for m in measures if known is not None and m.kpi not in known]
    if outside:
        raise PickRefused(f"{_family_words(known, rules)}, and {_listed(outside)} {'is' if len(outside) == 1 else 'are'} "
                          "none of them")


def _family_words(known: Sequence[str], rules: Mapping[str, tradeoff.Measure]) -> str:
    return f"the picks of this study judge {_listed([_says(rules[kpi]) if kpi in rules else kpi for kpi in known])}"


def _goal(study: Study, harness: "Harness", before: Sequence[Mapping[str, Any]],
          goal_file: Path | None) -> tuple[tradeoff.Goal, list[Any] | None]:
    """The goal of a pick and its limits (None: the study's)."""
    from evolvekit.harness import rerank

    if goal_file is None:
        return rerank.study_goal(study, harness), None
    _first_only(before, rerank.measures_of(study, harness))
    goal, limits = rerank.parse_goal(rerank._goal_file(Path(goal_file)), study, harness)  # noqa: SLF001
    if len(goal.levels) > 3:
        raise PickRefused("a pick under a goal file judges at most three measures")
    return goal, limits


def _first_only(before: Sequence[Mapping[str, Any]], rules: Mapping[str, tradeoff.Measure]) -> None:
    """Refuse a goal file for any pick but the first."""
    known = family(before)
    if known is not None:
        raise PickRefused(f"only the first pick can be under a goal file; {_family_words(known, rules)}")


def _point(document: Mapping[str, Any], run_id: str, point: str) -> Mapping[str, Any]:
    """The point of the trade-off document that can be checked, else the sentence why it cannot."""
    from evolvekit.harness import rerank

    entry = next((p for p in document["points"] if p["id"] == point), None)
    if entry is None:
        raise PickNotFound(f"this run has no point {point}")
    if point == document["start"]["id"]:
        raise PickRefused("that is the starting point")
    if not entry["full_data"]:
        raise PickRefused(f"{point} has no full-case results, so it cannot be checked")
    if entry["broke"] is not None:
        # Without a limit to name, the sentence is whole already.
        broke = entry["broke"] if entry["broke"].startswith(rerank.BREAKS) else f"breaks a limit: {entry['broke']}"
        raise PickRefused(f"{point} {broke}")
    return entry


def unchanged_note(says: str, cases: int) -> str:
    """The plan's note on a measure that may lose and that the search shows exactly unchanged on every case
    of the point: on the held-back cases too it can then show no more than the sign-flip bound of that many
    cases, 1 - 2^-n, short of the chance a pick needs below seven held-back cases (eight at the strict
    level); reported, it is shown and not judged. The level itself is asked only when a pick is declared."""
    from evolvekit.confirm import chance_pct

    most = chance_pct(1.0 - 0.5 ** cases, level=1.0, worse=0.0)
    return (f"{says} was exactly the starting point's on every case of the search: if it is on the {cases} "
            f"held-back cases too, they can show at most {most} that it loses no more, and a pick on such a measure "
            "says use only on seven held-back cases or more (eight at the strict level); to show it without judging "
            "it, set it to only shown (--report)")


def _changed(prefilled: Mapping[str, Role | None], measures: Sequence[tradeoff.Measure], start: tradeoff.Start, *,
             gain: Sequence[str], may_lose: Mapping[str, str], report: Sequence[str] = ()) -> dict[str, Role]:
    """The pre-filled roles with the changes asked for: `report` names measures shown, not judged."""
    by_name = {m.kpi: m for m in measures}
    for kpi in (*gain, *may_lose, *report):
        if kpi not in by_name:
            raise PickRefused(f"{kpi} is not a measure of this goal; it has {_listed(list(by_name))}")
    for kpi in may_lose:
        if kpi in gain:
            raise PickRefused(f"{_says(by_name[kpi])}: either it must improve or it may worsen, not both")
    for kpi in report:
        if kpi in gain or kpi in may_lose:
            raise PickRefused(f"{_says(by_name[kpi])}: a measure that is only shown is not judged, so it neither must "
                              "improve nor may worsen")
    roles: dict[str, Role] = {}
    for m in measures:
        role = prefilled[m.kpi]
        if m.kpi in report:
            role = Role("report")
        elif m.kpi in gain:
            role = Role("must_gain")
        elif m.kpi in may_lose:
            role = allowance(may_lose[m.kpi], m, start)
        if role is None:
            why = "" if _base(m, start) else " (its starting value is 0)"
            raise PickRefused(f"{_says(m)}: say how much it may lose{why}")
        roles[m.kpi] = role
    if not any(role.role == "must_gain" for role in roles.values()):
        raise PickRefused(f"a check has to show a gain: say which must improve, {' or '.join(_says(m) for m in measures)}")
    return roles


def _directions(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Which way is better on each measure of a pick, as its entry says it: nothing of one it does not."""
    judged = entry.get("judged")
    return {m["kpi"]: m["direction"] for m in (judged if isinstance(judged, list) else ())
            if isinstance(m, Mapping) and isinstance(m.get("kpi"), str) and m.get("direction") in _DIRECTION.values()}


def _reread_of(root: Path, run_id: str, point: str, settings: Mapping[str, Any], measures: Sequence[tradeoff.Measure],
               roles: Mapping[str, Role], cases: Sequence[Mapping[str, Any]],
               before: Sequence[Mapping[str, Any]]) -> int | None:
    """The first finished pick of the same point of the same run whose stored
    runs answer a pick of it; refused when the point was checked with the same
    roles, each in the same direction, or its settings under another name."""
    ways = {m.kpi: _DIRECTION[m.direction] for m in measures}
    same: list[Mapping[str, Any]] = []
    for entry in before:
        if entry["settings"] != settings:
            continue
        if entry["run"] != run_id:
            raise PickRefused(f"pick {place(entry)} checked these settings in run {entry['run']}")
        if entry["id"] != point:
            raise PickRefused(f"pick {place(entry)} checked these settings as {entry['id']}")
        theirs = {kpi: Role.from_json(raw) for kpi, raw in entry["roles"].items()}
        if theirs == roles and all(ways.get(kpi, way) == way for kpi, way in _directions(entry).items()):
            raise PickRefused(f"pick {place(entry)} checked that point with these roles")
        same.append(entry)
    wanted = [kpi for kpi, role in roles.items() if role.role != "report"]
    return next((entry["n"] for entry in same
                 if entry["state"] == "done" and _on_these(entry, cases) and _has_runs(root, entry, wanted)), None)


def _on_these(entry: Mapping[str, Any], cases: Sequence[Mapping[str, Any]]) -> bool:
    """Whether the pick was checked on `cases` as they are now: a held-back
    case changed since then has no stored runs."""
    left, more = list(_spent(entry) or []), []
    if len(left) != len(cases):
        return False
    for case in cases:  # each of theirs answers one of these, by its content first
        one = next((one for one in left if case["digest"] and one.get("digest") == case["digest"]), None)
        if one is None:
            more.append(case)
        else:
            left.remove(one)
    for case in more:
        one = next((one for one in left if _same_case(one, case)), None)
        if one is None:
            return False
        left.remove(one)
    return True


def _has_runs(root: Path, entry: Mapping[str, Any], kpis: Sequence[str]) -> bool:
    """Whether the stored runs of a finished pick have numbers of every one of
    `kpis`, on both sides: each has a run that finished, and every such run them all."""
    try:
        runs = json.loads((Path(root) / str(entry["comparison"])).with_name("results.json").read_text(encoding="utf-8"))
        for side in (BASELINE, entry["id"]):
            finished = [run["kpis"] for run in runs if run["configuration"] == side and run["ok"]]
            if not finished or any(tradeoff._number(found.get(kpi)) is None for found in finished for kpi in kpis):
                return False
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False


# ---------------------------------------------------------------------------
# the ledger, read
# ---------------------------------------------------------------------------


def _entry(raw: Any) -> dict[str, Any]:
    """An entry of the ledger with the fields everything here reads, else a `ValueError`."""
    if not isinstance(raw, dict):
        raise ValueError("an entry is no object")
    n = raw.get("n")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("an entry has no number")
    for key in ("run", "id"):
        if not isinstance(raw.get(key), str) or not raw[key]:
            raise ValueError(f"pick {n} has no {key}")
    if not isinstance(raw.get("settings"), dict) or not isinstance(raw.get("roles"), dict) or not raw["roles"]:
        raise ValueError(f"pick {n} has no settings or no roles")
    for role in raw["roles"].values():
        Role.from_json(role)
    if raw.get("state") not in STATES:
        raise ValueError(f"pick {n} has the state {raw.get('state')!r}")
    return raw


def entries(root: Path) -> list[dict[str, Any]]:
    """Every pick of the study in `root`, in their order; none without a ledger."""
    path = Path(root).absolute() / PICKS
    try:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        if not isinstance(raw, dict) or type(raw.get("schema")) is not int or raw["schema"] != SCHEMA:
            raise ValueError("it is of another version of evolvekit")
        if not isinstance(raw.get("entries"), list):
            raise ValueError("it has no list of picks")
        return [_entry(each) for each in raw["entries"]]
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        why = " ".join(str(getattr(exc, "strerror", None) or exc).split())
        raise LedgerUnreadable(f"{path.parent.name}/{PICKS} cannot be read, so no point can be checked: {why}") from None


def _spent(entry: Mapping[str, Any]) -> list[Mapping[str, Any]] | None:
    """The held-back cases of a pick; None when it does not say them all."""
    cases = entry.get("cases")
    if not isinstance(cases, list) or not cases or not all(
            isinstance(case, Mapping) and (case.get("digest") or case.get("name")) for case in cases):
        return None
    return cases


def _same_case(one: Mapping[str, Any], other: Mapping[str, Any]) -> bool:
    """Whether two cases are one: by content, by name where a content cannot be read."""
    if one.get("digest") and other.get("digest"):
        return one["digest"] == other["digest"]
    return bool(one.get("name")) and one.get("name") == other.get("name")


def _counts(entry: Mapping[str, Any], cases: Sequence[Mapping[str, Any]]) -> bool:
    spent = _spent(entry)
    return spent is None or any(_same_case(one, case) for one in spent for case in cases)


def counting(root: Path, cases: Sequence[Mapping[str, Any]], *, read: Sequence[dict[str, Any]] | None = None
             ) -> list[dict[str, Any]]:
    """The picks that spent one of `cases` (`{"name", "digest"}`): that is what
    the study's picks are counted by, whatever run they were of and whether it
    is still there. `read`: the ledger's `entries`, when the caller read them already."""
    return [entry for entry in (entries(root) if read is None else read) if _counts(entry, cases)]


def _run_started(run_dir: Path) -> str | None:
    """When the run in `run_dir` first started, as its `job.json` keeps it through every resume and continuation:
    what tells it from a run made later under the same id. None when it does not say."""
    from evolvekit.harness.execute import read_job

    moment = (read_job(run_dir) or {}).get("started_at")
    return moment if isinstance(moment, str) and moment else None


def _of_its_run(root: Path, entry: Mapping[str, Any]) -> bool:
    """Whether the run the pick was declared in is still there: its folder, and in it the run that started when
    the pick says (`run_started`), not one made under its id after that run was deleted. A pick from before
    picks said so, and a run whose `job.json` does not say when it started, go by the folder alone."""
    run_dir = Path(root) / "runs" / entry["run"]
    if not run_dir.is_dir():
        return False
    declared_in, there = entry.get("run_started"), _run_started(run_dir)
    return declared_in is None or there is None or declared_in == there


def _unfinished(root: Path, found: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """The first of `found` that is not done, of a run that is still there (`_of_its_run`): the others cannot be
    finished."""
    return next((entry for entry in found if entry["state"] != "done" and _of_its_run(root, entry)), None)


def unfinished(root: Path, *, run: str | None = None, cases: Sequence[Mapping[str, Any]] | None = None,
               read: Sequence[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The pick whose check is not finished, of `run` only when it is given,
    and of those that spent one of `cases` when they are (`read`: as `counting`)."""
    every = entries(root) if read is None else read
    found = every if cases is None else counting(root, cases, read=every)
    return _unfinished(root, [entry for entry in found if run is None or entry["run"] == run])


def family(found: Sequence[Mapping[str, Any]]) -> tuple[str, ...] | None:
    """The measures the picks of a study may judge: those of its first one's
    goal. None before it."""
    return tuple(found[0]["roles"]) if found else None


def used(root: Path, study: Study) -> dict[str, Any] | None:
    """The study's picks as its documents say them; None when the ledger cannot be read."""
    try:
        found = counting(root, _cases(root, study))
    except LedgerUnreadable:
        return None
    return {"allowed": PICKS_ALLOWED,
            "used": [{key: entry.get(key) for key in ("n", "run", "id", "roles", "decision", "comparison")}
                     for entry in found],
            "left": max(0, PICKS_ALLOWED - len(found))}


def finished(root: Path, run: str, *, read: Sequence[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The finished picks of a run, in their order: those whose comparison is
    there, as it is not when the run was deleted (also when another was made
    under its name since). `read`: as `counting`."""
    return [entry for entry in (entries(root) if read is None else read)
            if entry["run"] == run and entry["state"] == "done" and isinstance(entry.get("comparison"), str)
            and (Path(root) / entry["comparison"]).is_file()]


def answer(root: Path, run: str, *, read: Sequence[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The run's standing pick: its latest "use", else its latest finished one;
    None without one, or when the ledger cannot be read (`read`: as `counting`)."""
    try:
        found = finished(root, run, read=read)
    except LedgerUnreadable:
        return None
    use = [entry for entry in found if entry.get("decision") == "use"]
    return (use or found or [None])[-1]


# ---------------------------------------------------------------------------
# the ledger, written
# ---------------------------------------------------------------------------

_HELD: dict[Path, str] = {}
"""The locks this process holds, each with what its file says."""

_LEFT: dict[Path, str] = {}
"""The locks this process let go of and could not delete (`_let_go`), each with what its file says: its own
leftovers, which it takes again (`_take`)."""

GOING = "another check of this study is going"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _lock_path(root: Path) -> Path:
    return Path(root).absolute() / LOCK


def _made(path: Path, text: str) -> bool:
    """Make the lock, with its content in the same breath; False when there is one."""
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            return False
        except PermissionError as exc:  # Windows, of a file that is being deleted
            if attempt == REPLACE_ATTEMPTS - 1:
                raise PickRefused(f"{path.parent.name}/{LOCK} cannot be made: {exc.strerror}") from None
            time.sleep(REPLACE_PAUSE_S)
    try:
        os.write(handle, text.encode("utf-8"))
    finally:
        os.close(handle)
    return True


def _owner(path: Path, text: str) -> dict[str, Any]:
    """What a lock says of who holds it. One that cannot be read may be held: refused."""
    try:
        said = json.loads(text)
        if isinstance(said, dict) and type(said.get("pid")) is int and isinstance(said.get("host"), str):
            return said
    except ValueError:
        pass
    raise PickRefused(f"{path.parent.name}/{LOCK} cannot be read; if no check of this study is going, delete it")


def _reclaim(path: Path, text: str) -> None:
    """Take away a lock whose process is gone. It is moved aside and looked at
    again: one that says something else was made since by somebody who found
    the same, and is put back -- unless a newer one is there by now, which
    stays (the one moved aside is then nobody's: its writes are refused)."""
    aside = path.with_name(f"{LOCK}.{uuid.uuid4().hex}")
    try:
        os.rename(path, aside)
    except OSError:
        raise PickRefused(GOING) from None
    try:
        if aside.read_text(encoding="utf-8") == text:
            return
        try:
            os.link(aside, path)  # never over another
        except FileExistsError:
            pass
        except OSError:  # a file system without links
            if not path.exists():
                os.rename(aside, path)
        raise PickRefused(GOING)
    except OSError:
        raise PickRefused(GOING) from None
    finally:
        aside.unlink(missing_ok=True)


BEING_MADE_S = 5.0
"""A lock without content younger than this is being written by its maker."""


def _left_behind(path: Path) -> str | None:
    """What the lock at `path` says when it is one this process let go of and could not delete, and still is
    that one: then it is this process's to take again. Asked once: whoever asks next finds it held."""
    text = _LEFT.pop(path, None)
    try:
        return text if text is not None and path.read_text(encoding="utf-8") == text else None
    except (OSError, ValueError):
        return None


def _take(path: Path) -> str:
    if _holds(path):
        raise PickRefused(GOING)  # this process holds it, whatever its clock says of its age
    left = _left_behind(path)
    if left is not None:
        return left  # its own, with nobody in it: held again as it is, and let go of at the end as any other
    text = json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "started": _now(), "token": uuid.uuid4().hex})
    if not _made(path, text):
        try:
            found = path.read_text(encoding="utf-8")
            young = not found and time.time() - path.stat().st_mtime < BEING_MADE_S
        except (OSError, ValueError):
            raise PickRefused(GOING) from None  # it was just let go of, or is being written
        if young:
            raise PickRefused(GOING)
        owner = _owner(path, found)
        if owner["host"] != socket.gethostname():
            raise PickRefused(f"{GOING} on {owner['host']}; if it is not, delete {path.parent.name}/{LOCK}")
        if lock_owner_alive(owner):
            raise PickRefused(GOING)
        _reclaim(path, found)
        if not _made(path, text):
            raise PickRefused(GOING)
    return text


def _holds(path: Path) -> bool:
    """Whether the lock at `path` is the one this process made."""
    try:
        return path in _HELD and path.read_text(encoding="utf-8") == _HELD[path]
    except (OSError, ValueError):
        return False


def _let_go(path: Path) -> None:
    """Remove this process's lock, and no other. One that cannot be deleted (Windows: another program, a virus
    scanner, holds the file all the while) stays, with this process in it: it is remembered as left behind
    (`_LEFT`), so that this process is not shut out by its own lock until it ends."""
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            if _holds(path):
                path.unlink(missing_ok=True)
            break
        except PermissionError:  # somebody is reading it
            if attempt < REPLACE_ATTEMPTS - 1:
                time.sleep(REPLACE_PAUSE_S)
    else:
        _LEFT[path] = _HELD[path]
    _HELD.pop(path, None)


@contextmanager
def study_lock(root: Path) -> Iterator[None]:
    """The study's picks in one hand: whoever writes `picks.json` holds this
    from before it reads it to the end of its check. Refused while somebody
    does (`PickRefused`); the lock of a process that is gone is taken over."""
    path = _lock_path(root)
    text = _take(path)
    _HELD[path] = text
    try:
        yield
    finally:
        _let_go(path)


def _write(root: Path, found: Sequence[Mapping[str, Any]]) -> None:
    path = _lock_path(root)
    if not _holds(path):
        raise PickRefused(f"{path.parent.name}/{LOCK} is not this check's any more, so nothing was recorded")
    _atomic_write(path.with_name(PICKS), json.dumps({"schema": SCHEMA, "entries": list(found)}, indent=1, allow_nan=False) + "\n")


def same_check(root: Path, run_dir: Path, point: str, settings: Mapping[str, Any], cases: Sequence[Mapping[str, Any]],
               *, fix: str, n: int | None = None) -> None:
    """Refuse to check `point` when the run has no such point with `settings`
    (any more), or `cases` are not the held-back cases as they are now; `fix`
    says what to do then. `n`: the pick to finish, which cannot be of another
    point; it ends when its run's folder is deleted."""
    row = next((row for row in read_rows(run_dir, strict=False) if str(row["id"]) == point), None)
    if row is None or tradeoff._plain(row.get("params") or {}) != settings:
        if n is not None:
            raise PickRefused(f"run {run_dir.name} has no point {point} with the settings pick {n} started with, so its "
                              f"check cannot be finished; it ends when the folder of run {run_dir.name} is deleted")
        raise PickRefused(f"run {run_dir.name} has no point {point} with these settings any more")
    from evolvekit.harness import memory

    for case in cases:
        if memory.case_digest(Path(root) / case["name"]) != case["digest"]:
            raise PickRefused(f"held-back case {case['name']} is not what it was; {fix}")


def draft(root: Path, run_dir: Path, plan: PickPlan, *, by: str) -> dict[str, Any]:
    """The ledger's entry of `plan` as `declare` would write it, or the sentence
    why not: whatever `plan_pick` refused is asked again of the study as it is now."""
    from evolvekit.harness import rerank
    from evolvekit.harness.execute import TRADEOFF

    root, run_dir = Path(root), Path(run_dir)
    try:
        study, harness = rerank._study(root, run_dir), rerank._harness(root, run_dir)  # noqa: SLF001
        rules = rerank.measures_of(study, harness)
        if [case["name"] for case in plan.cases] != list(study.test):
            raise PickRefused("the held-back cases are not those of this pick; plan it again")
        same_check(root, run_dir, plan.id, plan.settings, plan.cases, fix="plan this pick again")
        _enough(plan.cases)  # asked again, as `_plan` asks it: a plan may be made by hand
        _one_of_each(plan.cases)
        found = entries(root)
        before = [entry for entry in found if _counts(entry, plan.cases)]
        _room(root, run_dir.name, before)
        if plan.goal != TRADEOFF:
            _first_only(before, rules)
        _in_family(before, plan.measures, rules)
        reread = _reread_of(root, run_dir.name, plan.id, plan.settings, plan.measures, plan.roles, plan.cases, before)
    except PickRefused:
        raise
    except HarnessError as exc:
        raise PickRefused(str(exc)) from None
    if reread != plan.reread_of:
        raise PickRefused("the picks of this study are not what they were when this one was planned; plan it again")
    n = 1 + max((entry["n"] for entry in found), default=0)
    label = f"pick-{n}"
    comparison = run_dir / "confirm" / label / "comparison.json"
    if comparison.exists():
        raise PickRefused(f"run {run_dir.name} has a check of pick {n} that {PICKS} does not list, so how many picks are "
                          "used is not known")
    now = _now()
    entry = {
        "n": n, "ordinal": 1 + len(before), "run": run_dir.name, "run_started": _run_started(run_dir), "id": plan.id,
        "settings": plan.settings, "by": by,
        "goal": plan.goal, "roles": {m.kpi: plan.roles[m.kpi].to_json() for m in plan.measures}, "judged": plan.judged(),
        "level": 1 - pick_alpha(len(family(before) or plan.measures), _different(plan.cases)), "fixed_at": now,
        "label": label, "comparison": comparison.relative_to(root).as_posix(), "reread_of": reread, "cases": plan.cases,
        "state": "checking", "started_at": now, "finished_at": None, "active_s": 0.0, "seeds": None, "begun": None,
        "reads": 0, "decision": None, "limited_by": None,
    }
    return json.loads(json.dumps(entry, allow_nan=False))


def declare(root: Path, run_dir: Path, plan: PickPlan, *, by: str) -> dict[str, Any]:
    """Record the pick, with its roles and its level, before anything of it
    runs; returns its entry. Inside `study_lock`; refused as `draft` says."""
    entry = draft(root, run_dir, plan, by=by)
    _write(root, [*entries(root), entry])
    return entry


def update(root: Path, n: int, **fields: Any) -> None:
    """Record how far the check of pick `n` came (`MOVING`). Inside `study_lock`."""
    fixed = sorted(set(fields) - MOVING)
    if fixed:
        raise ValueError(f"a pick's {_listed(fixed)} {'is' if len(fixed) == 1 else 'are'} fixed when it is declared")
    found = entries(root)
    if not any(entry["n"] == n for entry in found):
        raise ValueError(f"there is no pick {n}")
    _write(root, [{**entry, **fields} if entry["n"] == n else entry for entry in found])


def as_compared(entry: Mapping[str, Any]) -> dict[str, Any]:
    """The pick as its comparison holds it (`Comparison.pick`)."""
    return {key: entry[key] for key in ("n", "ordinal", "id", "level", "by", "goal")}
