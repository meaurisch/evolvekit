"""The search-quality benchmark for two goals: how much of the best possible trade-off a search finds.

A `TwoGoal` problem is a `Problem` with two formulas: how many percent worse than the best possible a combination
is on the cost, and on a second measure (`late`). Lower is better for both, and they pull the settings apart, so
there is no best combination, only a best curve: the combinations no other beats on both measures at once.

    python -m benchmarks.search_quality.tradeoff              # both problems, 50 studies each, three budgets
    python -m benchmarks.search_quality.tradeoff --summarise  # the tables again, from results/tradeoff/records.jsonl

What a method hands in is its curve: the combinations it would show, each with what it says the combination gains
on either measure against today's values. What is true of each is known exactly (`TwoGoal.true_gains`), and so is
the best possible curve (`reference`). The mark:

    share       the area the method's curve covers, by its true gains, as a share of the area the best possible
                curve covers (both from the corner where each measure is as bad as it gets on that best curve).
                1 is the best possible curve; the area a method only claims counts for nothing
    claimed     the same share by what the method says its points gain
    false both  how many points of the curve are said to beat today's values on both measures and truly do not

evolvekit's side is a real study of two measures (`study.py`'s engine, the automatic plan, the search with the
round hook of a study that trades), and its curve is `tradeoff.json`'s. It runs three ways: `evolvekit` as it is,
`evolvekit-today` as it was before 2026-12-20 (one mix of the measures for a whole round, a model step that ranks
by the round's score: `search_of_2026_12_14`), and `evolvekit-before` as it was before 2026-12-14.

evolvekit's study then goes on to its answer, as a study whose `pick` is `bend` does: the search picks the bend of
its curve by itself, with the roles the app fills in (`picks.first_pick`), and the engine's final check reads that
pick on the held-back cases (`execute._final_check`, the check's runs on the study's clock as in `study.run_study`).
What is marked of it (`pick_marks`):

    right       the pick's roles hold for its true gains: each measure that must gain truly gains, each that may
                lose truly loses no more than it may. "use" is then the right answer, "keep" a miss
    decision    the check's answer: `use`, `keep`, `worse`; None when nothing was checked (`pick_skipped` says why)
    wrong use   "use" for a pick whose roles do not truly hold
    checked     the gain the check measured on each measure, in percent, beside the claim and the truth

`evolvekit-before` and the other methods stop at their curve. `evolvekit-today` goes on to its pick too, so the
baseline of the picks report stays in the kept records.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import shutil
import tempfile
import time
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

from .baselines import draw
from .problems import TOUR, Settings, _at, unit
from .run import BUDGETS, read_records, write_records
from .summary import interval

MEASURES = ("cost", "late")
METHODS = ("evolvekit", "evolvekit-today", "evolvekit-before", "optuna-nsga2", "optuna-tpe", "random")
RESULTS = Path(__file__).parent / "results" / "tradeoff"

Bowl = dict[str, tuple[float, float]]
"""Per number setting: its best place on the 0..1 scale, and what the far end costs (percent)."""


@dataclass(frozen=True)
class TwoGoal:
    name: str
    says: str
    settings: dict[str, dict[str, Any]]
    bowls: dict[str, Bowl]
    """Per measure, what its number settings cost by their distance from that measure's best place."""
    fixed: dict[str, dict[str, dict[Any, float]]]
    """Per measure, what each value of a switch or a choice costs (percent)."""
    leaning: tuple[str, ...]
    case_sd: float
    run_sd: float
    training: int = 5
    held_back: int = 3
    measures: tuple[str, ...] = MEASURES

    def defaults(self) -> Settings:
        return {name: spec["default"] for name, spec in self.settings.items()}

    def units(self, settings: Settings) -> dict[str, float]:
        return {name: unit(spec, settings[name]) for name, spec in self.settings.items()}

    def loss_of(self, settings: Settings) -> dict[str, float]:
        """Percent worse than that measure's best possible, per measure."""
        units, said = self.units(settings), {}
        for measure in self.measures:
            total = sum(weight * ((units[name] - target) / max(target, 1.0 - target)) ** 2
                        for name, (target, weight) in self.bowls[measure].items())
            said[measure] = total + sum(costs[settings[name]] for name, costs in self.fixed[measure].items())
        return said

    def true_gains(self, settings: Settings) -> tuple[float, ...]:
        """Percent each measure falls against today's values, on the average case, without noise."""
        ours, today = self.loss_of(settings), self.loss_of(self.defaults())
        return tuple(100.0 * (1.0 - (100.0 + ours[m]) / (100.0 + today[m])) for m in self.measures)


@dataclass
class World:
    """One study on a `TwoGoal` problem: its cases and its runs (`problems.World`, for two measures)."""

    problem: TwoGoal
    seed: int
    runs: dict[str, int] = field(default_factory=dict)
    _asked: dict[tuple, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        problem = self.problem
        self.cases = [f"case-{i + 1:02d}" for i in range(problem.training + problem.held_back)]
        self.training, self.test = self.cases[:problem.training], self.cases[problem.training:]
        rng = random.Random(f"{problem.name}|cases|{self.seed}")
        self.size = {(case, m): 100.0 * math.exp(rng.gauss(0.0, 0.5)) for case in self.cases for m in problem.measures}
        self.leans = {(case, m): {name: rng.gauss(0.0, problem.case_sd) for name in problem.leaning}
                      for case in self.cases for m in problem.measures}
        self._today = problem.units(problem.defaults())

    def expected(self, settings: Settings, case: str) -> dict[str, float]:
        units, loss = self.problem.units(settings), self.problem.loss_of(settings)
        said = {}
        for m in self.problem.measures:
            lean = sum(weight * (units[name] - self._today[name]) for name, weight in self.leans[(case, m)].items())
            said[m] = self.size[(case, m)] * (1.0 + (loss[m] + lean) / 100.0)
        return said

    def run(self, settings: Settings, case: str, run_seed: int, *, what: str = "search") -> dict[str, float]:
        """What one run reports, per measure; each measure has its own noise."""
        key = (tuple(sorted((k, repr(v)) for k, v in settings.items())), case, run_seed)
        again = self._asked[key] = self._asked.get(key, 0) + 1
        self.runs[what] = self.runs.get(what, 0) + 1
        said = self.expected(settings, case)
        for m in self.problem.measures:
            rng = random.Random(f"{self.problem.name}|run|{self.seed}|{key}|{again}|{m}")
            said[m] *= 1.0 + rng.gauss(0.0, self.problem.run_sd / 100.0)
        return said


# ---------------------------------------------------------------------------
# the problems
# ---------------------------------------------------------------------------


def _snapped(settings: dict[str, dict[str, Any]], bowl: Bowl) -> Bowl:
    return {name: (unit(settings[name], _at(settings[name], target)), weight) for name, (target, weight) in bowl.items()}


def _today(settings: dict[str, dict[str, Any]], name: str) -> float:
    return unit(settings[name], settings[name]["default"])


def _trade() -> TwoGoal:
    """Today's values are poor on both measures: there are combinations better on both, and then a real trade."""
    cost = _snapped(TOUR, {"neighbours": (0.68, 3.0), "restart_after": (0.77, 2.5), "accept_worse": (0.24, 3.0), "cooling": (0.35, 1.5)})
    late = _snapped(TOUR, {"neighbours": (0.25, 3.0), "restart_after": (0.77, 1.0), "accept_worse": (0.70, 2.5), "cooling": (0.35, 1.0)})
    fixed = {"cost": {"init": {"random": 2.0, "nearest": 0.4, "savings": 0.0}, "or_opt": {False: 1.0, True: 0.0}},
             "late": {"init": {"random": 1.0, "nearest": 0.0, "savings": 0.8}, "or_opt": {False: 0.0, True: 0.6}}}
    return TwoGoal("trade", "today's values are poor on both measures: first a gain on both, then a real trade",
                   TOUR, {"cost": cost, "late": late}, fixed, ("neighbours", "restart_after", "accept_worse", "cooling"),
                   case_sd=0.6, run_sd=0.4)


def _tuned() -> TwoGoal:
    """Today's values are the best there is for the cost: every other point of the best curve pays cost for the
    second measure. Whoever says a combination beats today's values on both is wrong."""
    numbers = ("neighbours", "restart_after", "accept_worse", "cooling")
    cost = {name: (_today(TOUR, name), weight) for name, weight in zip(numbers, (3.0, 2.5, 3.0, 1.5))}
    late = _snapped(TOUR, {"neighbours": (0.70, 3.0), "accept_worse": (0.60, 2.5), "cooling": (0.50, 1.0)})
    fixed = {"cost": {"init": {"random": 0.0, "nearest": 0.5, "savings": 0.9}, "or_opt": {False: 0.0, True: 0.7}},
             "late": {"init": {"random": 0.9, "nearest": 0.0, "savings": 0.4}, "or_opt": {False: 0.8, True: 0.0}}}
    return TwoGoal("tuned", "today's values are the best for the cost: the second measure can only be bought with cost",
                   TOUR, {"cost": cost, "late": late}, fixed, ("neighbours", "accept_worse", "cooling"),
                   case_sd=0.6, run_sd=0.4)


PROBLEMS: dict[str, TwoGoal] = {problem.name: problem for problem in (_trade(), _tuned())}


# ---------------------------------------------------------------------------
# the truth: the best possible curve, and the area a curve covers
# ---------------------------------------------------------------------------


def front(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The points no other point beats on both (higher is better for both), by the first, descending."""
    kept: list[tuple[float, float]] = []
    for a, b in sorted(set(points), key=lambda p: (-p[0], -p[1])):
        if not kept or b > kept[-1][1]:
            kept.append((a, b))
    return kept


def area(points: list[tuple[float, float]], corner: tuple[float, float]) -> float:
    """The area between `corner` and the points that beat it on both (the hypervolume, for two measures)."""
    total, floor = 0.0, corner[1]
    for a, b in front([p for p in points if p[0] > corner[0] and p[1] > corner[1]]):
        total += (a - corner[0]) * (b - floor)
        floor = b
    return total


def reference(problem: TwoGoal, steps: int = 400) -> list[tuple[float, float]]:
    """The best possible curve, by its true gains: for every weighting of the two measures and every value of the
    switches and choices, the numbers that are best for that weighting (each has a closed form: the bowls are
    squares), whole numbers on the nearest value they can take on either side."""
    names = sorted({name for bowl in problem.bowls.values() for name in bowl})
    others = [name for name in problem.settings if name not in names]
    pools = [[]]
    for name in others:
        spec = problem.settings[name]
        values = [False, True] if spec["type"] == "bool" else list(spec["choices"])
        pools = [[*pool, (name, value)] for pool in pools for value in values]
    found: list[tuple[float, float]] = []
    for step in range(steps + 1):
        share = step / steps
        numbers: dict[str, list[Any]] = {}
        for name in names:
            pull = total = 0.0
            for measure, weight_of in zip(problem.measures, (share, 1.0 - share)):
                if name in problem.bowls[measure]:
                    target, weight = problem.bowls[measure][name]
                    force = weight_of * weight / max(target, 1.0 - target) ** 2
                    pull, total = pull + force * target, total + force
            spec = problem.settings[name]
            place = pull / total if total else unit(spec, spec["default"])
            value = _at(spec, place)
            numbers[name] = [value] if spec["type"] != "int" else sorted(
                {min(int(spec["high"]), max(int(spec["low"]), value + d)) for d in (-1, 0, 1)})
        combos: list[Settings] = [{}]
        for name in names:
            combos = [{**combo, name: value} for combo in combos for value in numbers[name]]
        for combo in combos:
            for pool in pools:
                found.append(problem.true_gains({**combo, **dict(pool)}))  # type: ignore[arg-type]
    return front(found)


_REFERENCE: dict[str, tuple[list[tuple[float, float]], tuple[float, float], float]] = {}


def truth_of(problem: TwoGoal) -> tuple[list[tuple[float, float]], tuple[float, float], float]:
    """The best possible curve, the corner the areas are counted from, and the area that curve covers."""
    if problem.name not in _REFERENCE:
        best = reference(problem)
        corner = (min(a for a, _ in best) - 1e-9, min(b for _, b in best) - 1e-9)
        _REFERENCE[problem.name] = (best, corner, area(best, corner))
    return _REFERENCE[problem.name]


def marks(problem: TwoGoal, curve: list[dict[str, Any]]) -> dict[str, Any]:
    """What is true of a method's `curve`: a list of `{settings, claimed: (cost gain, late gain)}`."""
    _best, corner, whole = truth_of(problem)
    true = [problem.true_gains(point["settings"]) for point in curve]
    claimed = [tuple(point["claimed"]) for point in curve]
    both = [(c, t) for c, t in zip(claimed, true) if c[0] > 0 and c[1] > 0]
    # Of those, the ones whose gain is beyond the point's own noise on both (a method that states none has none).
    sure = [(c, t) for (c, t), point in zip(zip(claimed, true), curve)
            if all(c[i] > max(0.0, (point.get("noise") or (0.0, 0.0))[i]) for i in range(2))]
    really = [t for t in true if t[0] > 0 and t[1] > 0]
    return {
        "share": area(list(true), corner) / whole, "claimed_share": area(list(claimed), corner) / whole,
        "points": len(curve), "said_both": len(both), "false_both": sum(1 for _, t in both if not (t[0] > 0 and t[1] > 0)),
        "true_both": len(really),
        "sure_both": len(sure), "false_sure": sum(1 for _, t in sure if not (t[0] > 0 and t[1] > 0)),
        # Of the points truly better on both, the one whose smaller gain is largest: what a careful user could take.
        "best_both": max((min(t) for t in really), default=0.0),
    }


# ---------------------------------------------------------------------------
# the methods
# ---------------------------------------------------------------------------


BEFORE: dict[str, Any] = {"spread": 0, "search": {"operators": {"param_local": 0.5, "param_tpe": 0.25, "param_lhs": 0.15,
                                                                "param_cross": 0.1}}}
"""The trade-off search as it was before 2026-12-14: no spread at the start, the one-goal operator shares (and
the one mix a round and the score's model step of `search_of_2026_12_14`)."""


@contextmanager
def search_of_2026_12_14() -> Iterator[None]:
    """The trade-off search as it was before 2026-12-20, for the runs of `evolvekit-today` and `evolvekit-before`:
    one mix of the two measures for a whole round (`Driver._breed_shared` in place of `_breed_mixed`), and a model
    step that ranks by the round's score, not by the curve (`tuning.tradeoff_ranked` as the order of the score).
    Both are two small seams of the search, swapped for the length of one study and put back."""
    from evolvekit.search import tuning
    from evolvekit.search.driver import Driver

    mixed, ranked = Driver._breed_mixed, tuning.tradeoff_ranked
    Driver._breed_mixed = lambda self, generation, plan: self._breed_shared(generation, plan)  # type: ignore[method-assign]
    tuning.tradeoff_ranked = lambda usable, split: sorted(usable, key=lambda o: -o.fitness)  # type: ignore[assignment]
    try:
        yield
    finally:
        Driver._breed_mixed, tuning.tradeoff_ranked = mixed, ranked  # type: ignore[method-assign]


def evolvekit_curve(world: World, hours: float, folder: Path, *, spread: int | None = None,
                    shape: tuple[int, int] | None = None, search: dict[str, Any] | None = None,
                    pick: bool = False, as_before: bool = False) -> dict[str, Any]:
    """A real study of two measures on `world`; its curve is `tradeoff.json`'s. For trials: `spread` rounds at the
    start in place of the compiled ones (0: none), `shape` (rounds, combinations a round) in place of the plan's,
    `search` keys over the compiled ones, `as_before` the search of before 2026-12-20 (`search_of_2026_12_14`). With `pick`, the study's `pick` is `bend` and it goes on to its final
    check: the search picks the bend and the engine checks it on the held-back cases (`pick` in what is returned,
    `_pick_of`). The pick changes no combination the search tries: `pick` changes the plan's words only."""
    from evolvekit.config import load_config
    from evolvekit.harness import execute
    from evolvekit.harness.compile import CONFIG, write_run
    from evolvekit.harness.manifest import load_harness
    from evolvekit.harness.study import Study, require_valid, save_study
    from evolvekit.search.driver import Driver

    from . import study as bench

    problem = world.problem
    study = bench.write_study(world, hours, folder)  # type: ignore[arg-type]
    if pick:
        study = Study.parse({**study.to_yaml(), "pick": "bend"})
        save_study(study, folder)
    harness = load_harness(folder / "harness")
    require_valid(study, harness, root=folder)
    plan = bench.plan_of(problem, hours)  # type: ignore[arg-type]
    if shape:  # a trial: the same combinations in other rounds
        import dataclasses
        plan = dataclasses.replace(plan, rounds=shape[0], generations=shape[0], children=shape[1])
    run_dir = write_run(study, harness, plan, folder, "bench", log=lambda _line: None)
    compiled = yaml.safe_load((run_dir / CONFIG).read_text(encoding="utf-8"))
    compiled["search"]["seed"] = world.seed
    compiled["search"].update(search or {})
    if spread:
        compiled["search"]["spread_rounds"] = int(spread)
    elif spread == 0:
        compiled["search"].pop("spread_rounds", None)
    (run_dir / CONFIG).write_text(yaml.safe_dump(compiled, sort_keys=False, allow_unicode=True), encoding="utf-8")
    job = execute.Job(run_dir, run_id="bench", study=study.name, plan=plan.to_json())
    said: list[str] = []
    with bench.engine(world), search_of_2026_12_14() if as_before else nullcontext():  # type: ignore[arg-type]
        config = load_config(run_dir / CONFIG)
        settled = execute._round_hook(run_dir, job, plan, min_rounds=execute._min_rounds(config),
                                      traded=execute._trades(config), log=said.append)
        summary = Driver(config, run_dir=run_dir, log=said.append,
                         on_round=bench._round_hook(world, plan, settled)).run()  # type: ignore[arg-type]
        if summary.aborted:
            raise RuntimeError(f"the search of {study.name} failed: {summary.stop_reason}")
        written = execute.write_tradeoff(folder, run_dir, study, harness)
        if pick:
            # As `study.run_study`: the check's first look is paid for by the plan; it may add runs with the hours
            # the search left unused, on the benchmark's clock.
            job.update(search=execute._searched(job, summary, summary.generations))
            spent_s = world.runs.get("search", 0) * plan.run_s + plan.final_check_s
            job.state.update(started_at=(datetime.now(timezone.utc) - timedelta(seconds=spent_s)).isoformat())
            execute._final_check(study, plan, config, run_dir, job, said.append, tradeoff=written)
    document = json.loads(written.read_text(encoding="utf-8")) if written else {"points": [], "suggested": []}
    curve = [{"settings": point["settings"], "claimed": tuple(point["gain_pct"][m] for m in problem.measures),
              "noise": tuple(point["noise_pct"].get(m) or 0.0 for m in problem.measures)}
             for point in document["points"] if point.get("on_curve")]
    bend = next((s["id"] for s in document.get("suggested") or [] if s.get("why") == "the bend"), None)
    bend_point = next((p for p in document["points"] if p["id"] == bend), None)
    return {"curve": curve, "runs": world.runs.get("search", 0), "rounds": summary.generations,
            "stop": summary.stop_reason, "combinations": len(document["points"]),
            "bend": problem.true_gains(bend_point["settings"]) if bend_point else None,
            **({"pick": _pick_of(problem, folder, run_dir, job.state.get("final") or {}, document,
                                 world.runs.get("check", 0))} if pick else {})}


def _pick_of(problem: TwoGoal, folder: Path, run_dir: Path, final: dict[str, Any], document: dict[str, Any],
             check_runs: int) -> dict[str, Any]:
    """What the study's own pick was and what its final check answered (`final`, `job.json`'s), by measure: its
    role (`must_gain`, or `may_lose` with the share of today's value it may lose), the gain the search claimed, the
    gain the check measured on the held-back cases, all in percent. Nothing but why when nothing was checked."""
    if not final.get("pick"):
        return {"skipped": final.get("skipped") or "nothing was checked", "decision": final.get("decision"),
                "check_runs": check_runs}
    entry = next(e for e in json.loads((folder / "picks.json").read_text(encoding="utf-8"))["entries"]
                 if e["n"] == final["pick"])
    comparison = json.loads((run_dir / final["comparison"]).read_text(encoding="utf-8"))
    (result,) = comparison["per_candidate"].values()
    checked = {m["kpi"]: m["mean_difference"] for m in result["measures"]["measures"]}
    point = next(p for p in document["points"] if p["id"] == entry["id"])
    roles = {}
    for m in problem.measures:
        role = entry["roles"][m]
        if role["role"] == "may_lose" and not role["relative"]:
            raise RuntimeError(f"{m} may lose an amount in its own units; the benchmark's measures are in percent")
        roles[m] = (role["role"], role["value"])
    return {"id": entry["id"], "settings": entry["settings"], "decision": final["decision"], "roles": roles,
            "claimed": {m: point["gain_pct"][m] for m in problem.measures}, "checked": checked,
            "check_runs": check_runs, "seeds": final.get("seeds")}


def right(problem: TwoGoal, settings: Settings, roles: dict[str, tuple[str, float | None]]) -> bool:
    """Whether a pick's roles hold for its true gains: each measure that must gain truly gains, each that may lose
    truly loses no more than its share of today's value (`value`: 0.02 is 2 %). Then "use" is the right answer."""
    true = dict(zip(problem.measures, problem.true_gains(settings)))
    for m, (role, value) in roles.items():
        if role == "must_gain" and not true[m] > 0:
            return False
        if role == "may_lose" and true[m] < -100.0 * float(value or 0.0):
            return False
    return True


def pick_marks(problem: TwoGoal, pick: dict[str, Any]) -> dict[str, Any]:
    """A record's fields for the study's own pick (`_pick_of`): flat, so that `write_records` rounds them."""
    if "skipped" in pick:
        return {"pick_decision": pick["decision"], "pick_skipped": pick["skipped"], "check_runs": pick["check_runs"]}
    true = dict(zip(problem.measures, problem.true_gains(pick["settings"])))
    said: dict[str, Any] = {"pick_decision": pick["decision"], "pick_right": right(problem, pick["settings"], pick["roles"]),
                            "check_runs": pick["check_runs"], "check_seeds": pick["seeds"]}
    for m in problem.measures:
        role, value = pick["roles"][m]
        said.update({f"role_{m}": role, f"may_lose_{m}": value, f"pick_{m}": true[m],
                     f"claim_{m}": pick["claimed"][m], f"check_{m}": pick["checked"][m]})
    return said


def _measured(world: World, settings: Settings, today: dict[tuple[str, str], float]) -> tuple[float, float]:
    """Per measure, the mean over the cases to learn from of this run's value as a share of today's on that case."""
    problem = world.problem
    values = {case: world.run(settings, case, 0) for case in world.training}
    if not today:
        today.update({(case, m): values[case][m] for case in world.training for m in problem.measures})
    return tuple(sum(values[case][m] / today[(case, m)] for case in world.training) / len(world.training)  # type: ignore[return-value]
                 for m in problem.measures)


def _curve_of(tried: list[tuple[tuple[float, float], Settings]]) -> list[dict[str, Any]]:
    """The combinations no other beats on both measured scores, with what they are said to gain against today's
    (the first tried)."""
    start = tried[0][0]
    said = [(tuple(100.0 * (start[i] - score[i]) / start[i] for i in range(2)), settings) for score, settings in tried]
    kept = set(front([gains for gains, _ in said]))  # type: ignore[misc]
    curve, seen = [], set()
    for gains, settings in said:
        if gains in kept and gains not in seen:
            seen.add(gains)
            curve.append({"settings": dict(settings), "claimed": gains})
    return curve


def random_curve(world: World, combinations: int) -> dict[str, Any]:
    problem, today = world.problem, {}
    rng = random.Random(f"{problem.name}|random|{world.seed}")
    tried = []
    for index in range(max(1, combinations)):
        settings = problem.defaults() if index == 0 else draw(problem, rng)  # type: ignore[arg-type]
        tried.append((_measured(world, settings, today), settings))
    return {"curve": _curve_of(tried), "combinations": len(tried)}


def optuna_curve(world: World, combinations: int, sampler: str) -> dict[str, Any]:
    """Optuna with two objectives, today's values enqueued first: `nsga2` (what it uses for several objectives when
    none is named) or `tpe` (its multi-objective TPE)."""
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    problem, today = world.problem, {}
    tried: list[tuple[tuple[float, float], Settings]] = []

    def objective(trial: Any) -> tuple[float, float]:
        settings: Settings = {}
        for name, spec in problem.settings.items():
            if spec["type"] == "bool":
                settings[name] = trial.suggest_categorical(name, [False, True])
            elif spec["type"] == "choice":
                settings[name] = trial.suggest_categorical(name, list(spec["choices"]))
            elif spec["type"] == "int":
                settings[name] = trial.suggest_int(name, int(spec["low"]), int(spec["high"]), log=bool(spec.get("log")))
            else:
                settings[name] = trial.suggest_float(name, float(spec["low"]), float(spec["high"]), log=bool(spec.get("log")))
        score = _measured(world, settings, today)
        tried.append((score, settings))
        return score

    make: Callable[[int], Any] = {"nsga2": lambda seed: optuna.samplers.NSGAIISampler(seed=seed),
                                  "tpe": lambda seed: optuna.samplers.TPESampler(seed=seed)}[sampler]
    study = optuna.create_study(directions=["minimize", "minimize"], sampler=make(world.seed))
    study.enqueue_trial(problem.defaults())
    study.optimize(objective, n_trials=max(1, combinations))
    return {"curve": _curve_of(tried), "combinations": len(tried)}


# ---------------------------------------------------------------------------
# the runs
# ---------------------------------------------------------------------------


def one_study(problem_name: str, seed: int, budget: str, methods: tuple[str, ...] = METHODS) -> list[dict[str, Any]]:
    """Every method's record for one study. The others get the application runs evolvekit's own search used."""
    problem, hours = PROBLEMS[problem_name], BUDGETS[budget]
    base = {"problem": problem_name, "seed": seed, "budget": budget}
    records = []
    scratch = Path(tempfile.mkdtemp(prefix="search-quality-two-"))
    try:
        combinations = 0
        for method in ("evolvekit", "evolvekit-today", "evolvekit-before"):
            if method not in methods and method != "evolvekit":
                continue
            world = World(problem, seed)
            ours = evolvekit_curve(world, hours, scratch / method, **{
                "evolvekit": {"pick": True}, "evolvekit-today": {"as_before": True, "pick": True},
                "evolvekit-before": {**BEFORE, "as_before": True}}[method])
            bend = ours["bend"]
            records.append({**base, "method": method, **marks(problem, ours["curve"]), "runs": ours["runs"],
                            "combinations": ours["combinations"], "rounds": ours["rounds"], "stop": ours["stop"],
                            "bend_cost": bend[0] if bend else None, "bend_late": bend[1] if bend else None,
                            **(pick_marks(problem, ours["pick"]) if "pick" in ours else {})})
            if method == "evolvekit":
                combinations = ours["runs"] // problem.training
        for method, search in (("optuna-nsga2", lambda w, n: optuna_curve(w, n, "nsga2")),
                               ("optuna-tpe", lambda w, n: optuna_curve(w, n, "tpe")), ("random", random_curve)):
            if method not in methods:
                continue
            world = World(problem, seed)
            theirs = search(world, combinations)
            records.append({**base, "method": method, **marks(problem, theirs["curve"]),
                            "runs": world.runs.get("search", 0), "combinations": theirs["combinations"]})
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return records


def _one(task: tuple[str, int, str]) -> list[dict[str, Any]]:
    return one_study(*task)


def run_all(problems: list[str], seeds: int, budgets: list[str], *, workers: int = 1, said: Any = print) -> list[dict[str, Any]]:
    tasks = [(problem, seed, budget) for budget in budgets for problem in problems for seed in range(1, seeds + 1)]
    records: list[dict[str, Any]] = []
    began = time.perf_counter()
    with ProcessPoolExecutor(max_workers=max(1, workers)) as pool:
        for done, result in enumerate(pool.map(_one, tasks, chunksize=1), 1):
            records.extend(result)
            if done % 25 == 0 or done == len(tasks):
                said(f"{done} of {len(tasks)} studies, {time.perf_counter() - began:.0f} s")
    return records


# ---------------------------------------------------------------------------
# the tables
# ---------------------------------------------------------------------------


def _range(value: tuple[float, float, float], digits: int = 2) -> str:
    return f"{value[0]:.{digits}f} ({value[1]:.{digits}f} to {value[2]:.{digits}f})"


def text(records: list[dict[str, Any]]) -> str:
    """The tables, as markdown: per budget and problem every method's share of the best possible trade-off, and
    evolvekit against each other method on the same studies."""
    by = {(r["budget"], r["problem"], r["method"], r["seed"]): r for r in records}
    budgets = [b for b in BUDGETS if any(k[0] == b for k in by)]
    problems = [p for p in PROBLEMS if any(k[1] == p for k in by)]
    methods = [m for m in METHODS if any(k[2] == m for k in by)]
    lines: list[str] = []
    for budget in budgets:
        lines += [f"## {budget} budget", "",
                  "| Problem | Method | Studies | Share of the best trade-off | Claimed share | Points on its curve | "
                  "Said better on both | Of those, not true | Combinations |", "|---|---|---|---|---|---|---|---|---|"]
        for problem in problems:
            for method in methods:
                rows = [r for (b, p, m, _), r in by.items() if (b, p, m) == (budget, problem, method)]
                if not rows:
                    continue
                n = len(rows)
                said, false = sum(r["said_both"] for r in rows), sum(r["false_both"] for r in rows)
                lines.append(
                    f"| {problem} | {method} | {n} | {_range(interval([[r['share'] for r in rows]]))} | "
                    f"{sum(r['claimed_share'] for r in rows) / n:.2f} | {sum(r['points'] for r in rows) / n:.1f} | "
                    f"{said / n:.1f} | {f'{100 * false / said:.0f} %' if said else 'n/a'} | "
                    f"{sum(r['combinations'] for r in rows) / n:.0f} |")
        lines += ["", "| Problem | Against | Studies | evolvekit's share minus theirs | evolvekit ahead | evolvekit behind |",
                  "|---|---|---|---|---|---|"]
        for problem in problems:
            for method in methods:
                if method == "evolvekit":
                    continue
                pairs = [(by[(budget, problem, "evolvekit", seed)]["share"], r["share"])
                         for (b, p, m, seed), r in by.items()
                         if (b, p, m) == (budget, problem, method) and (budget, problem, "evolvekit", seed) in by]
                if pairs:
                    lines.append(f"| {problem} | {method} | {len(pairs)} | {_range(interval([[a - b for a, b in pairs]]))} | "
                                 f"{sum(a > b + 1e-9 for a, b in pairs)} | {sum(a < b - 1e-9 for a, b in pairs)} |")
        for method in ("evolvekit", "evolvekit-today"):
            table = pick_table([r for (b, _p, m, _s), r in by.items() if b == budget and m == method], problems)
            if table:
                lines += ["", f"Pick and final check of {method}:", "", *table]
        lines.append("")
    return "\n".join(lines)


VARIANTS = RESULTS / "variants.jsonl"
"""What the two variants of the 2026-12-20 round and both together scored (`evolvekit-weightings`, `evolvekit-model`,
`evolvekit-both`), on the studies of `records.jsonl`: one mix of the measures for each combination of a round, the
model step ranking by the curve, and both. They ran on the commit that had them behind switches (the merge of
claude/two-goal-search-weightings and claude/two-goal-search-model); the switches are gone, so this file is kept,
not rerun. `evolvekit-both` is the search `evolvekit` is now, and its shares are the same."""


def variants_text(records: list[dict[str, Any]], variants: list[dict[str, Any]]) -> str:
    """Per budget, each variant's share of the best trade-off against `evolvekit-today` on the same studies, both
    problems together (a paired 95 % bootstrap interval, resampled within each problem), with Optuna's multi-goal
    TPE for reference."""
    by = {(r["budget"], r["problem"], r["method"], r["seed"]): r["share"] for r in [*records, *variants]}
    lines = ["| Budget | Method | Studies | Share of the best trade-off | Against evolvekit-today |", "|---|---|---|---|---|"]
    for budget in BUDGETS:
        for method in ("evolvekit-today", "evolvekit-weightings", "evolvekit-model", "evolvekit-both", "optuna-tpe"):
            seeds = {p: sorted(k[3] for k in by if k[:3] == (budget, p, method)) for p in PROBLEMS}
            share = interval([[by[(budget, p, method, s)] for s in seeds[p]] for p in PROBLEMS])
            paired = "" if method == "evolvekit-today" else _range(interval(
                [[by[(budget, p, method, s)] - by[(budget, p, "evolvekit-today", s)] for s in seeds[p]] for p in PROBLEMS]))
            lines.append(f"| {budget} | {method} | {sum(len(v) for v in seeds.values())} | {_range(share)} | {paired} |")
    return "\n".join(lines)


def before_after_text(records: list[dict[str, Any]]) -> str:
    """Per budget, both problems together: the share of the best trade-off of `evolvekit-today` and of `evolvekit`, the
    change (paired, 95 % bootstrap), Optuna's multi-goal TPE, evolvekit minus it (today's minus it too), random search.
    The table of a report (`docs/20261220-search-two-goals-own-mixes-and-curve-model.md`) is this text."""
    by = {(r["budget"], r["problem"], r["method"], r["seed"]): r for r in records}

    def level(budget: str, method: str) -> float:
        return interval([[r["share"] for (b, p, m, _s), r in by.items() if (b, p, m) == (budget, problem, method)]
                         for problem in PROBLEMS])[0]

    def paired(budget: str, a: str, b: str) -> str:
        return _range(interval([[by[(budget, p, a, s)]["share"] - by[(budget, p, b, s)]["share"]
                                 for s in sorted(k[3] for k in by if k[:3] == (budget, p, a))] for p in PROBLEMS]))

    lines = ["| Budget | Combinations | Today | Now | Change | Optuna multi-goal TPE | Today minus Optuna TPE | "
             "Now minus Optuna TPE | Random search |", "|---|---|---|---|---|---|---|---|---|"]
    for budget in BUDGETS:
        combinations = sum(r["combinations"] for (b, _p, m, _s), r in by.items() if (b, m) == (budget, "evolvekit")) / (
            sum(1 for (b, _p, m, _s) in by if (b, m) == (budget, "evolvekit")))
        lines.append(f"| {budget} | {combinations:.0f} | {level(budget, 'evolvekit-today'):.2f} | {level(budget, 'evolvekit'):.2f} | "
                     f"{paired(budget, 'evolvekit', 'evolvekit-today')} | {level(budget, 'optuna-tpe'):.2f} | "
                     f"{paired(budget, 'evolvekit-today', 'optuna-tpe')} | {paired(budget, 'evolvekit', 'optuna-tpe')} | "
                     f"{level(budget, 'random'):.2f} |")
    return "\n".join(lines)


def _share(hits: list[bool]) -> str:
    return f"{sum(hits)} of {len(hits)}" if hits else "none"


def _off(rows: list[dict[str, Any]], said: str) -> str:
    """The mean of what `said` (`check` or `claim`) gives minus the truth, per measure, in percentage points."""
    if not rows:
        return "n/a"
    return " / ".join(f"{sum(r[f'{said}_{m}'] - r[f'pick_{m}'] for r in rows) / len(rows):+.2f}" for m in MEASURES)


def pick_table(rows: list[dict[str, Any]], problems: list[str]) -> list[str]:
    """evolvekit's own pick (the bend) and its final check, per problem and both together: how many picks were
    truly right by their roles, how many of those the check said "use" for (with its 95 % bootstrap interval,
    resampled within each problem), how many "use" answers were wrong, and what the check and the search said of
    the pick's gain against the truth."""
    if not any("pick_decision" in r for r in rows):
        return []
    lines = ["| Problem | Studies | Checked | Pick truly right | Of those, \"use\" | \"use\" | Of \"use\", wrong | "
             "\"keep\" | \"worse\" | Check minus truth, cost / late | Claim minus truth, cost / late | Check runs |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for problem in [*problems, "both"]:
        part = [r for r in rows if problem == "both" or r["problem"] == problem]
        if not part:
            continue
        checked = [r for r in part if "pick_right" in r]
        right = [r for r in checked if r["pick_right"]]
        groups = [[1.0 if r["pick_decision"] == "use" else 0.0 for r in right if r["problem"] == p] for p in problems]
        found = _range(interval(groups), 2) if right else "n/a"
        use = [r for r in checked if r["pick_decision"] == "use"]
        lines.append(
            f"| {problem} | {len(part)} | {len(checked)} | {len(right)} | {found} | {len(use)} | "
            f"{_share([not r['pick_right'] for r in use])} | {sum(r['pick_decision'] == 'keep' for r in checked)} | "
            f"{sum(r['pick_decision'] == 'worse' for r in checked)} | {_off(checked, 'check')} | {_off(checked, 'claim')} | "
            f"{sum(r['check_runs'] for r in part) / len(part):.0f} |")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmarks.search_quality.tradeoff", description=__doc__.split("\n")[0])
    parser.add_argument("--seeds", type=int, default=50)
    parser.add_argument("--problem", action="append", choices=sorted(PROBLEMS))
    parser.add_argument("--budget", action="append", choices=list(BUDGETS))
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--summarise", action="store_true", help="write the tables again from the kept records")
    args = parser.parse_args(argv)
    path = args.out / "records.jsonl"
    if not args.summarise:
        records = run_all(args.problem or list(PROBLEMS), args.seeds, args.budget or list(BUDGETS), workers=args.workers)
        write_records(records, path)
    said = text(read_records(path))
    (args.out / "summary.md").write_text(said + "\n", encoding="utf-8", newline="\n")
    print(said)
    (args.out / "before-after.md").write_text(before_after_text(read_records(path)) + "\n", encoding="utf-8", newline="\n")
    if (args.out / "variants.jsonl").exists():
        (args.out / "variants.md").write_text(variants_text(read_records(path), read_records(args.out / "variants.jsonl")) + "\n",
                                              encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
