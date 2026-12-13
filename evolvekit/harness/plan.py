"""The automatic plan: how many combinations, how many rounds, on how many
workers, for the hours a study is given.

Inputs: n training cases, m test cases, r runs per case, T the wall time of
one run (the preview's, scaled to the chosen time limit), H the hours, and w
workers (physical cores but one, at most n * r; `evolvekit/cpus.py`).

    final check      C = ceil(2 * m * k / w) * T          k check seeds, see below
    search           S = 0.95 * H - C
    starting point   B = ceil(n * r / w) * T
    one round        R = ceil(c * q * r / w) * T_q + ceil(2 * n * r / w) * T + c * A    with screening
                     R = ceil(c * n * r / w) * T + c * A                                without

A is the time the AI takes per child, on average: the children of a round are
written one after another before any of them runs, so a study with AI pays c
times A every round (`ai_seconds`: AI_CHANGE_S for a reply to the diff or the
rewrite prompt, AGENT_CHANGE_S for the coding agent, 0 for the operators that
call no model). A study without AI has A = 0: its plan is the plan it always had.

Screening -- every combination first on q = min(4, ceil(n / 3)) cases at a
quarter of the time limit, the best two on everything -- needs n >= 6 and a
time limit of at least 10 s that the application keeps. The final check gets
up to CHECK_SHARE = 15 % of the hours: one check seed costs ceil(2 * m / w)
* T, and k starts at kmax = max(3, min(12, floor(0.15 * H / that))) and
falls to 3 while the search cannot get 6 rounds, then 3 at 3 rounds, then 2
at 6 and at 3. c, the combinations per round, is the largest value in 4..12
that leaves at least 6 rounds, else at least 3; with fewer than 3 the plan
is blocked, with three concrete ways out. The engine gets `generations = ceil((S - B) / R) + 2`, `budget.max_hours
= S / 3600` -- which is what stops the search -- and `stop.patience` equal to
the generations, so the run uses the time it is given.

Re-planned from the rounds measured (`replan`, after every round of a study's
search): over the rounds so far (the starting point not among them)

    evaluation       E = median(duration - breed)          breed: the round's writing time
    AI per child     A' = sum(breed) / sum(children)       adopted and pre-A4 rounds left out
    one round        R' = E + c * A'
    rounds left      floor((S - used) / R')                used: the active seconds so far

`used` is what `budget.max_hours` counts (`stopping.active_seconds`). The
planned numbers stay as planned; `rounds_done`, `rounds_left` and the measured
round go beside them in `job.json`.

A search that has settled ends early (`converged`): no round's best gained
more than the noise sd over the bar for W = max(CONVERGE_MIN_ROUNDS,
ceil(rounds / 3)) rounds in a row -- ceil(rounds / 2) once a round has
gained (`CONVERGE_GAINED`) -- and in a run that takes big steps
`stop.min_big_steps` of them were tried in those rounds. One sd, against
`StopPolicy`'s half sd: the stop policy keeps a run going on any likely
step, this rule ends one only when the steps have stopped. Its price: a
search gaining a quarter of the noise sd a round is called settled in most
studies (`docs/reference.md` gives the measured rates).

A study that trades measures has no one best. Its round is flat when it added
no combination to the trade-off beyond the noise (`RoundRecord.curve_changed`,
from `BalanceBook.close_round`), and W is at least one more than its measures
(`min_rounds`): a full turn of the first balances.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping

from evolvekit.cpus import plan_workers
# The AI's time per change is the engine's too: the run's first round is projected with it (`stopping`).
from evolvekit.stopping import AGENT_CHANGE_S, AI_CHANGE_S, ai_seconds

__all__ = ["Plan", "make_plan", "ai_seconds", "plan_notes", "AI_CHANGE_S", "AGENT_CHANGE_S", "CHECK_SEEDS",
           "CHECK_SHARE", "DEFAULT_CHECK_SEEDS", "THIN_CHECK_CASES", "RoundRecord", "Measured", "round_records",
           "replan", "CONVERGE_MIN_ROUNDS", "CONVERGE_GAINED", "Convergence", "converged"]

CHECK_SEEDS = tuple(range(1001, 1013))
"""The seeds of the final check: never among the search's own (0 .. r-1).
A plan uses the first k -- as many as CHECK_SHARE of the hours pays for, at
least DEFAULT_CHECK_SEEDS, or 2 if those do not fit; a final check run again
with more takes the next ones."""
DEFAULT_CHECK_SEEDS = 3
CHECK_SHARE = 0.15
"""The share of the hours the final check may take."""

MIN_ROUNDS, GOOD_ROUNDS = 3, 6
CHILDREN = range(4, 13)

BLOCKED_REASON = "With these choices the search gets fewer than 3 rounds, too few to learn anything."
"""The first sentence of a blocked plan; its ways out follow it (`Plan.blocked`)."""

THIN_CHECK_CASES = 3
"""Below this many held-back cases a "use" is unlikely even for a real gain:
examples/cli-solver/README.md, step 4 -- with only two held-back cases, "not
distinguishable" is the likely outcome even for a real gain; "Hold back more
instances than that for a claim"."""


def plan_notes(test_cases: int, *, traded: bool = False, pick: str = "") -> list[str]:
    """What a study should hear before it runs, besides the plan: with fewer
    than THIN_CHECK_CASES held-back cases (but some), that a "use" is unlikely.
    A note, not a warning: the study may run as it is. One that trades measures
    (`traded`) and waits for a person to pick a point (`pick` "wait" or "")
    hears none of it: no point of it is checked before one is picked. One whose
    search picks the first point itself (`pick` "bend" or "levels") does."""
    if (traded and pick not in ("bend", "levels")) or not 0 < test_cases < THIN_CHECK_CASES:
        return []
    return [f"With {test_cases} held-back case{'s' if test_cases != 1 else ''} a 'use' is unlikely: the worst case "
            "stays wide. Hold back more cases for a firmer answer."]


def check_notes(test_cases: int) -> list[str]:
    """`plan_notes` said again after the final check, where the answer is acted
    on (`study pr` and the PR's body): with fewer than THIN_CHECK_CASES
    held-back cases (but some), that the answer is thin. A fact about the check,
    not a claim about the change."""
    if not 0 < test_cases < THIN_CHECK_CASES:
        return []
    return [f"The final check had only {test_cases} held-back case{'s' if test_cases != 1 else ''}: its worst case "
            "stays wide, so this answer is thin. Hold back more cases for a firmer answer."]


@dataclass(frozen=True)
class Plan:
    workers: int
    pin_cpus: tuple[int, ...]
    children: int
    generations: int
    rounds: int
    """How many rounds (generations after the starting point) the hours buy."""
    screening: bool
    screen_cases: int
    screen_time_limit_s: float
    run_s: float
    screen_run_s: float
    final_check_s: float
    search_s: float
    seed_round_s: float
    round_s: float
    check_seeds: int
    hours: float
    test_cases: int = 0
    blocked: str = ""
    """Why the study cannot start as it stands, with the ways out; empty when it can."""
    ways_out: tuple[str, ...] = ()
    way_fixes: tuple[dict[str, Any], ...] = ()
    """The ways out a button can take, each `{"kind", "label", ...}`: `time_per_case`
    with its `seconds` ("Give each case 19 s"), `hours` with its `hours` ("Allow 30
    minutes"). The ways about which cases to learn from or hold back are not here:
    which cases is the person's choice."""
    adjusted: tuple[str, ...] = ()
    """The numbers an expert set by hand under "Adjust"."""
    ai_change_s: float = 0.0
    """The seconds the plan assumes for each AI change (`ai_seconds`); 0 without AI."""
    ai_child_s: float = 0.0
    """The AI's seconds per child of a round, on average: what each round pays for it."""
    rounds_done: int = 0
    """The rounds the search has finished (`replan`); 0 before the first."""
    rounds_left: int | None = None
    """The rounds the time left buys at the measured pace (`replan`); None before the first round."""
    measured_round_s: float | None = None
    """One round as the rounds so far measured it (`replan`): their median evaluation plus the AI's seconds."""
    measured_ai_child_s: float | None = None
    """The AI's seconds per child as the rounds so far measured them (`replan`)."""
    traded: bool = False
    """The study trades measures: the final check's time is kept for checking a point."""
    pick: str = ""
    """Who picks the first point of a trade-off (`study.pick`): "wait" or "" a person, "bend" or "levels" the search."""

    @property
    def notes(self) -> list[str]:
        """`plan_notes` for this plan's held-back cases."""
        return plan_notes(self.test_cases, traded=self.traded, pick=self.pick)

    @property
    def max_hours(self) -> float:
        return self.search_s / 3600.0

    @property
    def combinations(self) -> int:
        return self.rounds * self.children

    @staticmethod
    def fixed(children: int = 4, generations: int = 3, workers: int = 1, pin: tuple[int, ...] = ()) -> "Plan":
        """A plan with given numbers and no timing: for checks and tests."""
        return Plan(
            workers=workers, pin_cpus=tuple(pin), children=children, generations=generations,
            rounds=max(0, generations - 2), screening=False, screen_cases=0, screen_time_limit_s=0.0,
            run_s=1.0, screen_run_s=1.0, final_check_s=0.0, search_s=3600.0, seed_round_s=1.0,
            round_s=1.0, check_seeds=3, hours=1.0,
        )

    def summary(self, now: datetime | None = None, *, when: str | None = None) -> str:
        """The plan in words, for the study's Limits step. A study with AI says
        the time it assumes for each AI change, and a study with too few
        held-back cases for a firm answer ends with that note (`notes`); one that
        trades measures says what its check's time is kept for (`traded`), or,
        when its search picks the first point itself (`pick`), what it checks.
        `when` replaces "done around 17:34": a study with a schedule says when
        it starts and ends on its windows (`scheduler.plan_window`)."""
        if self.blocked:
            return self.blocked
        moment = (now or datetime.now()) + timedelta(hours=self.hours)
        done = when or f"done around {moment:%H:%M}"
        check = (
            f"a final check on {self.test_cases} held-back case{'s' if self.test_cases != 1 else ''} "
            f"with {self.check_seeds} run{'s' if self.check_seeds != 1 else ''} each (≈ {_minutes(self.final_check_s)})"
            if self.test_cases else "no final check (no case is held back)"
        )
        if self.traded and self.pick in ("bend", "levels"):
            check = (
                f"a final check of the point picked on {self.test_cases} held-back case{'s' if self.test_cases != 1 else ''} "
                f"with {self.check_seeds} run{'s' if self.check_seeds != 1 else ''} each (≈ {_minutes(self.final_check_s)})"
                if self.test_cases else "no point can be checked (no case is held back)"
            )
        elif self.traded:
            check = (
                f"{_minutes(self.final_check_s)} kept for checking a point you pick on {self.test_cases} held-back "
                f"case{'s' if self.test_cases != 1 else ''} (no point is checked yet)"
                if self.test_cases else "no point can be checked (no case is held back)"
            )
        assumes = f" (assumes about {self.ai_change_s:g} s for each AI change)" if self.ai_change_s else ""
        return " ".join([
            f"about {self.rounds} round{'s' if self.rounds != 1 else ''}, about {self.combinations} combinations "
            f"tried{assumes}, {check}; {done}.", *self.notes])

    def to_json(self) -> dict[str, Any]:
        return {
            "workers": self.workers, "pin_cpus": list(self.pin_cpus), "children": self.children,
            "generations": self.generations, "rounds": self.rounds, "combinations": self.combinations,
            "screening": self.screening, "screen_cases": self.screen_cases,
            "screen_time_limit_s": self.screen_time_limit_s, "run_s": self.run_s,
            "round_s": self.round_s,
            "final_check_s": self.final_check_s, "search_s": self.search_s, "max_hours": self.max_hours,
            "check_seeds": self.check_seeds, "hours": self.hours, "test_cases": self.test_cases,
            "blocked": self.blocked, "blocked_reason": BLOCKED_REASON if self.blocked else "",
            "ways_out": list(self.ways_out), "way_fixes": [dict(fix) for fix in self.way_fixes],
            "adjusted": list(self.adjusted),
            "ai_change_s": self.ai_change_s, "notes": self.notes,
            **self.measured_json(),
        }

    def measured_json(self) -> dict[str, Any]:
        """The keys `replan` fills: `rounds_done`, `rounds_left` and `measured`
        (null until the first round)."""
        measured = None
        if self.measured_round_s is not None:
            measured = {"round_s": self.measured_round_s, "ai_child_s": self.measured_ai_child_s}
        return {"rounds_done": self.rounds_done, "rounds_left": self.rounds_left, "measured": measured}


@dataclass(frozen=True)
class RoundRecord:
    """One round as its `generation_finished` event recorded it (`round_records`)."""
    generation: int
    duration_s: float
    breed_s: float
    children: int
    best: float | None
    """The best as the round measured it (`round_best`; before A4 `best_fitness`)."""
    rebased: float | None
    """`best_fitness` when it differs from `round_best` (a re-evaluation pooled the best), else None."""
    noise_sd: float
    """The noise the round was judged with (before A4: 0.0)."""
    tpe_ratio: float | None
    breadth_at_ceiling: bool | None
    legacy: bool
    """The event is from before A4 (it has no `round_best`)."""
    adopted: bool = False
    """The round's children were written by an earlier session (`pending.json`): no writing time measured."""
    big_steps: int = 0
    """The round's children planned as big steps (`big_steps`; 0 before A4)."""
    curve_changed: bool | None = None
    """Whether the round added to the trade-off (`evaluate.score.measures`); None for any other run."""
    flat_generations: int | None = None
    """The stop policy's own flat count after the round (`flat_generations`): read after a lost round only."""
    spread: bool = False
    """The round was a spread over the whole box (`search.spread_rounds`), not a step from the best."""


@dataclass(frozen=True)
class Measured:
    records: tuple[RoundRecord, ...]
    """Every round recorded, the starting point's (generation 0) included when present."""
    used_s: float
    """The search's active seconds so far (`stopping.active_seconds`): what `budget.max_hours` counts."""


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def round_records(events: Iterable[Mapping[str, Any]]) -> list[RoundRecord]:
    """One record per generation from its last `generation_finished` event (a
    resumed generation counts once), ordered by generation. An event from
    before A4 reads as `legacy`: its best is `best_fitness`, its writing time
    and noise 0, nothing else known -- it invents no progress."""
    last: dict[int, Mapping[str, Any]] = {}
    for event in events:
        generation = event.get("generation")
        if event.get("type") == "generation_finished" and isinstance(generation, int) \
                and not isinstance(generation, bool):
            last[generation] = event
    records = []
    for generation in sorted(last):
        event = last[generation]
        legacy = "round_best" not in event
        fitness = _number(event.get("best_fitness"))
        best = fitness if legacy else _number(event.get("round_best"))
        ceiling, changed = event.get("breadth_at_ceiling"), event.get("curve_changed")
        stagnant = event.get("flat_generations")
        records.append(RoundRecord(
            generation=generation, duration_s=_number(event.get("duration_s")) or 0.0,
            breed_s=_number(event.get("breed_s")) or 0.0, children=int(_number(event.get("children")) or 0),
            best=best, rebased=fitness if fitness is not None and fitness != best else None,
            noise_sd=_number(event.get("noise_sd")) or 0.0, tpe_ratio=_number(event.get("tpe_ratio")),
            breadth_at_ceiling=ceiling if isinstance(ceiling, bool) else None, legacy=legacy,
            adopted=event.get("adopted") is True, big_steps=int(_number(event.get("big_steps")) or 0),
            curve_changed=changed if isinstance(changed, bool) else None,
            flat_generations=stagnant if isinstance(stagnant, int) and not isinstance(stagnant, bool) else None,
            spread=event.get("spread") is True,
        ))
    return records


def replan(plan: Plan, measured: Measured) -> Plan:
    """`plan` with the rounds done, the rounds left and the measured round (the
    module docstring); unchanged before the first round. An adopted round (its
    children written by an earlier session, `adopted`) and a
    round from before A4 paid no measured AI time, so they stay out of the AI's
    seconds per child; their evaluation counts."""
    rounds = [r for r in measured.records if r.generation >= 1]
    if not rounds:
        return plan
    eval_s = statistics.median(r.duration_s - r.breed_s for r in rounds)
    paid = [r for r in rounds if not (r.legacy or r.adopted)]
    children = sum(r.children for r in paid)
    ai_child_s = sum(r.breed_s for r in paid) / children if children else 0.0
    round_s = eval_s + plan.children * ai_child_s
    left = max(0, math.floor((plan.search_s - measured.used_s) / round_s)) if round_s > 0 else 0
    return replace(plan, rounds_done=max(r.generation for r in rounds), rounds_left=left,
                   measured_round_s=round_s, measured_ai_child_s=ai_child_s)


def _minutes(seconds: float) -> str:
    if seconds < 90:
        return f"{max(1, round(seconds))} s"
    if seconds < 5400:
        return f"{round(seconds / 60)} min"
    return f"{seconds / 3600:.1f} h"


@dataclass
class _Shape:
    n: int
    m: int
    r: int
    time_limit_s: float
    overhead_s: float
    accepts_time_limit: bool
    measured_s: float
    hours: float
    workers: int
    pin: tuple[int, ...] = field(default_factory=tuple)
    ai_s: float = 0.0
    """The AI's seconds per child (`ai_seconds`)."""

    def run_s(self, time_limit: float | None = None) -> float:
        limit = self.time_limit_s if time_limit is None else time_limit
        if self.accepts_time_limit:
            return limit + self.overhead_s
        # An application that does not stop itself runs as long as it runs:
        # what the preview measured, never more than the kill limit.
        return min(self.measured_s, limit)


def _layout(shape: _Shape, children: int, check_seeds: int, screening: bool) -> dict[str, float]:
    n, m, r, w = shape.n, shape.m, shape.r, shape.workers
    run = shape.run_s()
    final = math.ceil(2 * m * check_seeds / w) * run if m else 0.0
    search = 0.95 * shape.hours * 3600.0 - final
    seed = math.ceil(n * r / w) * run
    q = min(4, math.ceil(n / 3))
    screen_run = shape.run_s(shape.time_limit_s / 4)
    if screening:
        round_s = math.ceil(children * q * r / w) * screen_run + math.ceil(2 * n * r / w) * run
    else:
        round_s = math.ceil(children * n * r / w) * run
    round_s += children * shape.ai_s  # the children are written one after another, before any runs
    return {"final": final, "search": search, "seed": seed, "round": round_s, "q": q, "screen_run": screen_run,
            "rounds": (search - seed) / round_s if round_s > 0 else 0.0}


def _check_attempts(shape: _Shape) -> list[tuple[int, int]]:
    """(check seeds, rounds wanted) in the order the plan tries them: as many
    seeds as CHECK_SHARE of the hours pays for, down to 3, each at 6 rounds;
    then 3 at 3 rounds; then 2 at 6 and at 3. With no held-back case the
    check costs nothing and 3 seeds stand."""
    kmax = DEFAULT_CHECK_SEEDS
    if shape.m:
        seed_cost = math.ceil(2 * shape.m / shape.workers) * shape.run_s()
        if seed_cost > 0:
            kmax = max(DEFAULT_CHECK_SEEDS, min(len(CHECK_SEEDS), math.floor(CHECK_SHARE * shape.hours * 3600.0 / seed_cost)))
    attempts = [(k, GOOD_ROUNDS) for k in range(kmax, DEFAULT_CHECK_SEEDS - 1, -1)]
    attempts.append((DEFAULT_CHECK_SEEDS, MIN_ROUNDS))
    attempts.extend([(2, GOOD_ROUNDS), (2, MIN_ROUNDS)])
    return attempts


def make_plan(
    *,
    training: int,
    test: int,
    runs_per_case: int,
    time_limit_s: float,
    hours: float,
    overhead_s: float = 0.0,
    measured_s: float | None = None,
    accepts_time_limit: bool = True,
    workers: int | None = None,
    pin_cpus: tuple[int, ...] | list[int] | None = None,
    overrides: Mapping[str, Any] | None = None,
    operators: Mapping[str, float] | None = None,
    traded: bool = False,
    pick: str = "",
) -> Plan:
    """The plan for a study (see the module docstring). `overhead_s` is what a
    run takes beyond its time limit (loading the case, starting the
    interpreter), from the preview; `measured_s` is the preview's whole run,
    for an application that does not stop itself; `operators` the search's
    operator shares, whose AI time each round pays (`ai_seconds`); `traded`
    and `pick` change the plan's words only (`Plan.traded`, `Plan.pick`)."""
    n, m, r = max(1, training), max(0, test), max(1, runs_per_case)
    overrides = dict(overrides or {})
    if workers is None:
        workers, pin = plan_workers(n * r)
    else:
        pin = list(pin_cpus or [])
    if "workers" in overrides:
        workers = int(overrides["workers"])
    if "pin_cpus" in overrides:
        chosen_pins = overrides["pin_cpus"]
        if (not isinstance(chosen_pins, (list, tuple))
                or any(isinstance(cpu, bool) or not isinstance(cpu, int) or cpu < 0 for cpu in chosen_pins)
                or len(set(chosen_pins)) != len(chosen_pins)):
            raise ValueError("plan.pin_cpus must be a list of distinct nonnegative CPU IDs, or [] to disable pinning")
        pin = list(chosen_pins)
    workers = max(1, min(workers, n * r))
    shape = _Shape(
        n=n, m=m, r=r, time_limit_s=float(time_limit_s), overhead_s=max(0.0, float(overhead_s)),
        accepts_time_limit=accepts_time_limit,
        measured_s=float(measured_s if measured_s is not None else time_limit_s),
        hours=float(hours), workers=workers, pin=tuple(pin[:workers]), ai_s=ai_seconds(operators)[0],
    )
    screening = n >= 6 and accepts_time_limit and time_limit_s >= 10
    if "screening" in overrides:
        screening = bool(overrides["screening"]) and n >= 2 and accepts_time_limit
    chosen = None
    for check_seeds, enough in _check_attempts(shape):
        for children in reversed(CHILDREN):
            layout = _layout(shape, children, check_seeds, screening)
            if layout["rounds"] >= enough:
                chosen = (children, check_seeds, layout)
                break
        if chosen:
            break
    blocked, ways_out, way_fixes = "", (), ()
    if chosen is None:
        chosen = (min(CHILDREN), 3, _layout(shape, min(CHILDREN), 3, screening))
        ways = _ways(shape, screening, "to check a point on" if traded else "for the final check")
        ways_out = tuple(text for text, _ in ways)
        way_fixes = tuple(fix for _, fix in ways if fix is not None)
        blocked = BLOCKED_REASON + " " + " ".join(ways_out)
    children, check_seeds, layout = chosen
    adjusted = []
    if "children" in overrides:
        children = max(1, int(overrides["children"]))
        layout = _layout(shape, children, check_seeds, screening)
        adjusted.append("children")
    rounds = max(0, math.floor(layout["rounds"]))
    generations = max(1, math.ceil(max(0.0, layout["search"] - layout["seed"]) / layout["round"]) + 2) if layout["round"] > 0 else 3
    if "rounds" in overrides:
        # The rounds people are shown; the engine gets the same headroom as
        # an automatic plan, and the hours still stop it.
        rounds = max(1, int(overrides["rounds"]))
        generations = rounds + 2
        adjusted.append("rounds")
        blocked, ways_out, way_fixes = "", (), ()  # an expert who sets the rounds has decided
    elif "generations" in overrides:
        generations = max(1, int(overrides["generations"]))
        rounds = generations
        adjusted.append("generations")
        blocked, ways_out, way_fixes = "", (), ()
    if "workers" in overrides:
        adjusted.append("workers")
    if "pin_cpus" in overrides:
        adjusted.append("pin_cpus")
    plan = Plan(
        workers=shape.workers, pin_cpus=shape.pin, children=children, generations=generations, rounds=rounds,
        screening=screening, screen_cases=layout["q"] if screening else 0,
        screen_time_limit_s=shape.time_limit_s / 4 if screening else 0.0,
        run_s=shape.run_s(), screen_run_s=layout["screen_run"], final_check_s=layout["final"],
        search_s=max(0.0, layout["search"]), seed_round_s=layout["seed"], round_s=layout["round"],
        check_seeds=check_seeds, hours=shape.hours, test_cases=m, blocked=blocked, ways_out=ways_out,
        way_fixes=way_fixes,
        adjusted=tuple(adjusted), ai_change_s=ai_seconds(operators)[1], ai_child_s=shape.ai_s, traded=traded,
        pick=pick,
    )
    return plan


def _ways(shape: _Shape, screening: bool, why_held: str) -> list[tuple[str, dict[str, Any] | None]]:
    """Three concrete ways to at least 3 rounds, each changing one thing: its
    sentence (`Plan.ways_out`) and the fix a button makes of it
    (`Plan.way_fixes`), or None. `why_held`: what cases are held back for."""
    ways: list[tuple[str, dict[str, Any] | None]] = []
    for n in range(shape.n - 1, 0, -1):
        trial = replace(shape, n=n, workers=max(1, min(shape.workers, n * shape.r)))
        if _layout(trial, min(CHILDREN), 3, screening and n >= 6)["rounds"] >= MIN_ROUNDS:
            ways.append((f"Let the search learn from at most {n} case{'s' if n != 1 else ''}.", None))
            break
    else:
        # No number of training cases helps: the final check alone is too
        # long. Fewer held-back cases shorten it.
        for m in range(shape.m - 1, -1, -1):
            if _layout(replace(shape, m=m), min(CHILDREN), 3, screening)["rounds"] >= MIN_ROUNDS:
                ways.append((f"Hold back at most {m} case{'s' if m != 1 else ''} {why_held}.", None))
                break
    if shape.accepts_time_limit:
        limit = shape.time_limit_s
        while limit > 1:
            limit = max(1.0, math.floor(limit * 0.8))
            trial = replace(shape, time_limit_s=limit)
            if _layout(trial, min(CHILDREN), 3, screening and limit >= 10)["rounds"] >= MIN_ROUNDS:
                ways.append((f"Give each case at most {limit:g} s.",
                             {"kind": "time_per_case", "seconds": limit, "label": f"Give each case {limit:g} s"}))
                break
    layout = _layout(shape, min(CHILDREN), 3, screening)
    hours = (MIN_ROUNDS * layout["round"] + layout["seed"] + layout["final"]) / 0.95 / 3600.0
    quarters = math.ceil(hours * 4) / 4
    amount = f"{round(quarters * 60)} minutes" if quarters < 1.5 else f"{quarters:g} hours"
    ways.append((f"Allow at least {amount} in total.", {"kind": "hours", "hours": quarters, "label": f"Allow {amount}"}))
    return ways


CONVERGE_MIN_ROUNDS = 3
"""The fewest flat rounds in a row that can call a search settled (`converged`); a study of several
measures asks for more (`execute._min_rounds`)."""


CONVERGE_GAINED = 2
"""A search of one goal that has gained (a round moved the bar) is settled after ceil(rounds / 2) flat
rounds, not ceil(rounds / 3): where there is something to find, a slow gain under noise goes on
between flat rounds. Measured on benchmarks/search_quality at about 120 combinations: on a solver
that is already tuned the final pick is 0.10 points nearer the best for 12 % more runs, and a
search that never gained ends as early as before."""


@dataclass(frozen=True)
class Convergence:
    converged: bool
    flat_rounds: int
    """The rounds in a row, up to the last, whose best gained no more than the noise over the bar (or, in a
    study that trades measures, that added nothing to the trade-off)."""
    window: int
    """The flat rounds it takes: max(`min_rounds`, ceil(planned rounds / 3)), or of rounds / 2 once a round of
    a one-goal search has gained (`CONVERGE_GAINED`)."""
    reason: str
    """The stop reason when `converged` (engine words: the log and `search.stop_reason`), else empty."""


def converged(records: Iterable[RoundRecord], *, planned_rounds: int, min_big_steps: int = 0,
              min_rounds: int = CONVERGE_MIN_ROUNDS, traded: bool = False) -> Convergence:
    """Whether the search has settled (the module docstring). The bar is the
    starting point's best; a round whose best beats the bar by more than
    `max(1e-6, 1e-9 * |bar|, noise_sd)` moves it there and starts the count
    again, any other round adds one; a re-evaluation (`rebased`) moves the
    bar, never the count (`StopPolicy.rebase`). In a study that trades
    measures (`traded`, or a round that says `curve_changed`) there is no bar:
    a round that says it added nothing to the trade-off adds one, any other
    starts the count again. There a round that does not follow the one before
    it (a run killed before the round's event has no record of it) may come
    after one that grew the curve: its count is the stop policy's own
    (`flat_generations`, which has the lost round from the book), never more
    than if every lost round were flat, and without one it is not flat.
    A round that was a spread over the whole box (`spread`,
    `search.spread_rounds`) and did not move the bar is not counted as flat:
    it took no step from the best, so it cannot show that the steps stopped.
    Once a round of a one-goal search has moved the bar, the window is
    max(`min_rounds`, ceil(planned rounds / `CONVERGE_GAINED`)): a search that
    found something is given longer than one that never did.
    Settled: `window` flat rounds (at least `min_rounds`), with at least
    `min_big_steps` big steps tried among them (0 for a run that takes none)
    and no round from before A4 among the last `window`: no progress is
    inferred from missing data. TPE's scores and the breadth are not read
    (decision 4)."""
    records = list(records)
    window = max(min_rounds, math.ceil(planned_rounds / 3))
    start = next((r for r in records if r.generation == 0), None)
    bar = start.best if start is not None else None
    flat = big_steps = 0
    gained = False
    rounds = [r for r in records if r.generation >= 1]
    traded = traded or any(r.curve_changed is not None for r in rounds)
    before = 0
    for r in rounds:
        lost, before = r.generation - before - 1, r.generation
        if traded and lost and r.curve_changed is False:
            most = flat + lost + 1
            flat = min(max(0, r.flat_generations or 0), most)
            big_steps = (big_steps if flat == most else 0) + (r.big_steps if flat else 0)
            continue
        if traded:
            moved = r.curve_changed is not False
        else:
            margin = max(1e-6, 1e-9 * abs(bar) if bar is not None else 0.0, r.noise_sd)
            moved = r.best is not None and (bar is None or r.best > bar + margin)
            bar = r.best if moved else bar
            gained = gained or (moved and start is not None)
        if moved:
            flat = big_steps = 0
        elif not r.spread:
            # A spread round that found nothing says nothing about whether the steps have
            # stopped: none was taken. It neither adds to the count nor starts it again.
            flat += 1
            big_steps += r.big_steps
        if r.rebased is not None:
            bar = r.rebased
    if gained:
        window = max(min_rounds, math.ceil(planned_rounds / CONVERGE_GAINED))
    settled = (flat >= window and big_steps >= min_big_steps
               and not any(r.legacy for r in rounds[-window:]))
    what = "added to the trade-off" if traded else "gained beyond the noise"
    reason = f"converged: no round {what} for {flat} rounds" if settled else ""
    return Convergence(converged=settled, flat_rounds=flat, window=window, reason=reason)
