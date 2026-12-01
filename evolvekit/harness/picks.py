"""Picks: a point of a trade-off, with a role per measure, to be checked on the
held-back cases.

`plan_pick` says what a pick would be, or refuses it in a sentence: the point
is read from the run's trade-off document, its roles are pre-filled from the
search's own numbers (`prefill`) and changed as asked. It writes nothing.

The picks of a study are counted in one file, `<study>/picks.json`, across its
runs and goals, because the held-back cases are what a check spends. It is read
here: `entries`, `counting`, `unfinished`, `family`, `used`.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from evolvekit.confirm import BASELINE, PICKS_ALLOWED, _allowed_words
from evolvekit.evaluate import tradeoff
from evolvekit.harness import HarnessError
from evolvekit.harness.study import Study, finite_within

if TYPE_CHECKING:
    from evolvekit.harness.manifest import Harness

__all__ = ["LedgerUnreadable", "MIN_CASES", "PICKS", "PickPlan", "PickRefused", "Role", "allowance", "counting", "entries",
           "family", "plan_pick", "prefill", "unfinished", "used"]

PICKS = "picks.json"
SCHEMA = 1
ROLES = ("must_gain", "may_lose", "report")
STATES = ("checking", "stopped", "done")

MIN_CASES = 2
"""The held-back cases a pick needs, each of other content: below two there is no chance to read."""

NO_GAIN = "no gain was beyond the noise in the search"
"""The note on a plan whose "must gain" is not a gain the search showed."""

_WORDS = {1: "one", 2: "two", 3: "three", 4: "four"}
_DIRECTION = {"lower": "minimize", "higher": "maximize"}


class PickRefused(HarnessError):
    """A pick that cannot be checked, in one sentence."""


class LedgerUnreadable(PickRefused):
    """`picks.json` is there and cannot be read: how many picks are used is not known, so none can be checked."""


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
            return f"{says} must gain"
        if self.role == "may_lose":
            return f"{says} may lose up to {_allowed_words({'value': self.value, 'relative': self.relative}, unit)}"
        return f"{says} is reported, not judged"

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


def plan_pick(root: Path, run_id: str, point: str, *, gain: Sequence[str] = (), may_lose: Mapping[str, str] | None = None,
              goal_file: Path | None = None) -> PickPlan:
    """What a pick of `point` of the run `run_id` would check: under the run's
    own goal, or the one of `goal_file` (as `study rerank` reads it; the
    study's first pick only), with the pre-filled roles changed by `gain` (the
    measures that must gain) and `may_lose` (an `allowance` by measure).
    Nothing is run or written; what cannot be checked is refused in one
    sentence (`PickRefused`)."""
    from evolvekit.harness import rerank
    from evolvekit.harness.execute import read_job

    root = Path(root)
    try:
        run_dir = rerank._run_dir(root, run_id)  # noqa: SLF001
        job = read_job(run_dir) or {}
        search = job.get("search") or {}
        if not search or job.get("phase") == "search":  # ended from outside: only its process is gone
            raise PickRefused(f"the search of run {run_id} has not ended, so no point can be checked yet")
        if search.get("aborted"):
            raise PickRefused(f"the search of run {run_id} was aborted: {search.get('stop_reason')}")
        return _plan(root, run_dir, point, gain=gain, may_lose=may_lose or {}, goal_file=goal_file)
    except PickRefused:
        raise
    except HarnessError as exc:
        raise PickRefused(str(exc)) from None


def _plan(root: Path, run_dir: Path, point: str, *, gain: Sequence[str], may_lose: Mapping[str, str],
          goal_file: Path | None) -> PickPlan:
    """`plan_pick` of a run that is known to be one that can be picked from."""
    from evolvekit.harness import rerank
    from evolvekit.harness.execute import TRADEOFF

    study, harness = rerank._study(root, run_dir), rerank._harness(root, run_dir)  # noqa: SLF001
    if not study.measures:
        raise PickRefused("this run has one goal, so its final check is the check")
    cases = _cases(root, study)
    different = len({case["digest"] or case["name"] for case in cases})
    if different < MIN_CASES:
        raise PickRefused(f"a point is checked on at least {_WORDS[MIN_CASES]} held-back cases, and this study holds back "
                          f"{different or 'none'}")
    for case in cases:
        if case["digest"] is None:
            raise PickRefused(f"held-back case {case['name']} cannot be read, so no point can be checked")
    before = counting(root, cases)
    _room(root, run_dir.name, before)
    goal, limits = _goal(study, harness, before, goal_file)
    rules = rerank.measures_of(study, harness)
    measures = (*goal.measures, *(replace(rules[level.kpi], direction=level.direction) for level in goal.levels[3:]))
    known = family(before)
    outside = [_says(m) for m in measures if known is not None and m.kpi not in known]
    if outside:
        raise PickRefused(f"{_family_words(known, rules)}, and {_listed(outside)} {'is' if len(outside) == 1 else 'are'} "
                          "none of them")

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

    prefilled = prefill(entry, measures, found.start, gains=gains, margins=margins)
    roles = _changed(prefilled, measures, found.start, gain=gain, may_lose=may_lose)
    notes = () if any(_gains(m.kpi, gains, margins) for m in measures) else (NO_GAIN,)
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
        raise PickRefused(f"pick {open_['n']} ({open_['id']}){where} is not finished: finish its check first")
    if len(before) >= PICKS_ALLOWED:
        raise PickRefused(f"the {_WORDS[PICKS_ALLOWED]} picks of this study are used; a new study that holds back other "
                          "cases can check more")


def _family_words(known: Sequence[str], rules: Mapping[str, tradeoff.Measure]) -> str:
    return f"the picks of this study judge {_listed([_says(rules[kpi]) if kpi in rules else kpi for kpi in known])}"


def _goal(study: Study, harness: "Harness", before: Sequence[Mapping[str, Any]],
          goal_file: Path | None) -> tuple[tradeoff.Goal, list[Any] | None]:
    """The goal of a pick and its limits (None: the study's)."""
    from evolvekit.harness import rerank

    if goal_file is None:
        return rerank.study_goal(study, harness), None
    known = family(before)
    if known is not None:
        raise PickRefused("only the first pick can be under a goal file; "
                          f"{_family_words(known, rerank.measures_of(study, harness))}")
    goal, limits = rerank.parse_goal(rerank._goal_file(Path(goal_file)), study, harness)  # noqa: SLF001
    if len(goal.levels) > 3:
        raise PickRefused("a pick under a goal file judges at most three measures")
    return goal, limits


def _point(document: Mapping[str, Any], run_id: str, point: str) -> Mapping[str, Any]:
    """The point of the trade-off document that can be checked, else the sentence why it cannot."""
    from evolvekit.harness import rerank

    entry = next((p for p in document["points"] if p["id"] == point), None)
    if entry is None:
        raise PickRefused(f"this run has no point {point}")
    if point == document["start"]["id"]:
        raise PickRefused("that is the starting point")
    if not entry["full_data"]:
        raise PickRefused(f"{point} has no full-case results, so it cannot be checked")
    if entry["broke"] is not None:
        # Without a limit to name, the sentence is whole already.
        broke = entry["broke"] if entry["broke"].startswith(rerank.BREAKS) else f"breaks a limit: {entry['broke']}"
        raise PickRefused(f"{point} {broke}")
    return entry


def _changed(prefilled: Mapping[str, Role | None], measures: Sequence[tradeoff.Measure], start: tradeoff.Start, *,
             gain: Sequence[str], may_lose: Mapping[str, str]) -> dict[str, Role]:
    """The pre-filled roles with the changes asked for."""
    by_name = {m.kpi: m for m in measures}
    for kpi in (*gain, *may_lose):
        if kpi not in by_name:
            raise PickRefused(f"{kpi} is not a measure of this goal; it has {_listed(list(by_name))}")
    for kpi in may_lose:
        if kpi in gain:
            raise PickRefused(f"{_says(by_name[kpi])}: either it must gain or it may lose, not both")
    roles: dict[str, Role] = {}
    for m in measures:
        role = prefilled[m.kpi]
        if m.kpi in gain:
            role = Role("must_gain")
        elif m.kpi in may_lose:
            role = allowance(may_lose[m.kpi], m, start)
        if role is None:
            why = "" if _base(m, start) else " (its starting value is 0)"
            raise PickRefused(f"{_says(m)}: say how much it may lose{why}")
        roles[m.kpi] = role
    if not any(role.role == "must_gain" for role in roles.values()):
        raise PickRefused(f"a check has to show a gain: say which must gain, {' or '.join(_says(m) for m in measures)}")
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
            raise PickRefused(f"pick {entry['n']} checked these settings in run {entry['run']}")
        if entry["id"] != point:
            raise PickRefused(f"pick {entry['n']} checked these settings as {entry['id']}")
        theirs = {kpi: Role.from_json(raw) for kpi, raw in entry["roles"].items()}
        if theirs == roles and all(ways.get(kpi, way) == way for kpi, way in _directions(entry).items()):
            raise PickRefused(f"pick {entry['n']} checked that point with these roles")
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


def counting(root: Path, cases: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The picks that spent one of `cases` (`{"name", "digest"}`): that is what
    the study's picks are counted by, whatever run they were of and whether it
    is still there."""
    return [entry for entry in entries(root) if _counts(entry, cases)]


def _unfinished(root: Path, found: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """The first of `found` that is not done, of a run whose folder is still there: the others cannot be finished."""
    return next((entry for entry in found
                 if entry["state"] != "done" and (Path(root) / "runs" / entry["run"]).is_dir()), None)


def unfinished(root: Path, *, run: str | None = None, cases: Sequence[Mapping[str, Any]] | None = None
               ) -> dict[str, Any] | None:
    """The pick whose check is not finished, of `run` only when it is given,
    and of those that spent one of `cases` when they are."""
    found = entries(root) if cases is None else counting(root, cases)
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
