"""Made-up applications with a known best answer, for the search-quality benchmark.

A `Problem` is a settings study on an application nobody has to run: a box of
settings (whole numbers, fractions, switches, choices), today's values, and a
formula that says how many percent worse than the best possible every
combination is (`loss`). A `World` is one study on it: a handful of cases drawn
for a seed, some to learn from and some held back, and the noise of each run.

    cost(settings, case, run) = size(case) x (1 + (loss(settings) + lean(case, settings)) / 100) x (1 + noise)

`lean` is what makes cases differ: each case prefers slightly other values
than the average case does. It is zero at today's values and zero on average
over all the cases there could be, so the truth about a combination -- what it
gains on cases nobody has seen yet -- is `loss` alone, and is known exactly:

    true gain (percent) = 100 x (1 - (100 + loss(settings)) / (100 + loss(today)))

Nothing here knows about evolvekit, Optuna or random search: they all ask a
`World` for the cost of a run and are all judged by `Problem.true_gain`.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Callable

Settings = dict[str, Any]


def unit(spec: dict[str, Any], value: Any) -> float:
    """A setting's value on its own 0..1 scale (a `log` setting on the log scale)."""
    kind = spec["type"]
    if kind == "bool":
        return 1.0 if value else 0.0
    if kind == "choice":
        choices = spec["choices"]
        return choices.index(value) / max(1, len(choices) - 1)
    low, high = float(spec["low"]), float(spec["high"])
    if spec.get("log"):
        return (math.log(float(value)) - math.log(low)) / (math.log(high) - math.log(low))
    return (float(value) - low) / (high - low)


@dataclass(frozen=True)
class Problem:
    name: str
    says: str
    settings: dict[str, dict[str, Any]]
    """Per setting, as a harness declares it: `type`, the range or the choices, `default` (today's value)."""
    loss: Callable[[dict[str, float], Settings], float]
    """Percent worse than the best possible, from the settings on their 0..1 scales and as they are. Never below 0."""
    best: Settings
    """A combination with loss 0: the known best answer."""
    leaning: tuple[str, ...]
    """The settings a case can prefer other values of than the average case."""
    case_sd: float
    """How strongly: the sd, in percent, of a case's lean over a setting's whole range."""
    run_sd: float
    """The sd of one run's noise, in percent of the cost."""
    training: int = 5
    held_back: int = 3

    def defaults(self) -> Settings:
        return {name: spec["default"] for name, spec in self.settings.items()}

    def units(self, settings: Settings) -> dict[str, float]:
        return {name: unit(spec, settings[name]) for name, spec in self.settings.items()}

    def loss_of(self, settings: Settings) -> float:
        return max(0.0, float(self.loss(self.units(settings), settings)))

    def true_gain(self, settings: Settings) -> float:
        """Percent the cost falls against today's values, on the average case, without noise."""
        return 100.0 * (1.0 - (100.0 + self.loss_of(settings)) / (100.0 + self.loss_of(self.defaults())))

    @property
    def best_gain(self) -> float:
        """The most there is to gain: the true gain of `best`."""
        return self.true_gain(self.best)


@dataclass
class World:
    """One study on `problem`: its cases (drawn for `seed`) and its runs. Asking for the same run twice gives another
    result, as an application under a time limit does; the order of the asking decides which, so a study is the
    same every time it is run the same way."""

    problem: Problem
    seed: int
    runs: dict[str, int] = field(default_factory=dict)
    """How many runs were asked for, by what for (`search`, `check`)."""
    _asked: dict[tuple, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        problem = self.problem
        self.cases = [f"case-{i + 1:02d}" for i in range(problem.training + problem.held_back)]
        self.training, self.test = self.cases[:problem.training], self.cases[problem.training:]
        draw = random.Random(f"{problem.name}|cases|{self.seed}")
        self.size = {case: 100.0 * math.exp(draw.gauss(0.0, 0.5)) for case in self.cases}
        self.leans = {case: {name: draw.gauss(0.0, problem.case_sd) for name in problem.leaning} for case in self.cases}
        self._today = problem.units(problem.defaults())

    def lean(self, case: str, units: dict[str, float]) -> float:
        return sum(weight * (units[name] - self._today[name]) for name, weight in self.leans[case].items())

    def expected(self, settings: Settings, case: str) -> float:
        """The cost of `settings` on `case` without the run's noise."""
        units = self.problem.units(settings)
        return self.size[case] * (1.0 + (self.problem.loss_of(settings) + self.lean(case, units)) / 100.0)

    def run(self, settings: Settings, case: str, run_seed: int, *, what: str = "search") -> float:
        """The cost one run reports."""
        key = (tuple(sorted((k, repr(v)) for k, v in settings.items())), case, run_seed)
        again = self._asked[key] = self._asked.get(key, 0) + 1
        self.runs[what] = self.runs.get(what, 0) + 1
        noise = random.Random(f"{self.problem.name}|run|{self.seed}|{key}|{again}").gauss(0.0, self.problem.run_sd / 100.0)
        return self.expected(settings, case) * (1.0 + noise)

    def gain_on(self, settings: Settings, cases: list[str]) -> float:
        """Percent the cost falls against today's values on `cases`, each case counting equally, without noise."""
        today = self.problem.defaults()
        ratios = [self.expected(settings, case) / self.expected(today, case) for case in cases]
        return 100.0 * (1.0 - sum(ratios) / len(ratios))


# ---------------------------------------------------------------------------
# the problems
# ---------------------------------------------------------------------------


def _bowl(units: dict[str, float], targets: dict[str, tuple[float, float]]) -> float:
    """Each setting costs up to its weight, by the square of its distance from its target (the far end = the weight)."""
    total = 0.0
    for name, (target, weight) in targets.items():
        total += weight * ((units[name] - target) / max(target, 1.0 - target)) ** 2
    return total


def _at(spec: dict[str, Any], target: float) -> Any:
    """The value of a number setting at `target` on its 0..1 scale (a whole number: the nearest)."""
    low, high = float(spec["low"]), float(spec["high"])
    value = math.exp(math.log(low) + target * (math.log(high) - math.log(low))) if spec.get("log") else low + target * (high - low)
    return int(round(value)) if spec["type"] == "int" else value


def _snapped(settings: dict[str, dict[str, Any]], targets: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
    """`targets` with each whole-number setting's target moved onto a value it can take, so the best is reachable."""
    return {name: (unit(settings[name], _at(settings[name], target)), weight) for name, (target, weight) in targets.items()}


TOUR = {
    "neighbours": {"type": "int", "low": 2, "high": 30, "default": 8},
    "restart_after": {"type": "int", "low": 100, "high": 50000, "default": 2000, "log": True},
    "accept_worse": {"type": "float", "low": 0.0, "high": 0.05, "default": 0.0},
    "cooling": {"type": "float", "low": 0.8, "high": 0.9999, "default": 0.99},
    "init": {"type": "choice", "choices": ["random", "nearest", "savings"], "default": "random"},
    "or_opt": {"type": "bool", "default": False},
}


def _far() -> Problem:
    targets = _snapped(TOUR, {"neighbours": (0.68, 3.0), "restart_after": (0.77, 2.5), "accept_worse": (0.24, 3.0),
                              "cooling": (0.35, 1.5)})
    start = {"random": 2.0, "nearest": 0.4, "savings": 0.0}

    def loss(units: dict[str, float], settings: Settings) -> float:
        return _bowl(units, targets) + start[settings["init"]] + (0.0 if settings["or_opt"] else 1.0)

    best = {**{name: _at(TOUR[name], target) for name, (target, _) in targets.items()}, "init": "savings", "or_opt": True}
    return Problem("far", "today's values are far from the best: six settings, a smooth bowl, little noise",
                   TOUR, loss, best, ("neighbours", "restart_after", "accept_worse", "cooling"), case_sd=0.6, run_sd=0.4)


def _ridge() -> Problem:
    """The settings work together: the best number of neighbours depends on the switch, and two fractions are only
    good together (a narrow valley across the box). Judging one setting at a time is misled here."""
    other = _snapped(TOUR, {"restart_after": (0.6, 1.5)})

    def loss(units: dict[str, float], settings: Settings) -> float:
        wanted = 0.75 if settings["or_opt"] else 0.25
        valley = 12.0 * (units["accept_worse"] + units["cooling"] - 1.0) ** 2 + 1.5 * (units["accept_worse"] - 0.7) ** 2
        return (4.0 * (units["neighbours"] - wanted) ** 2 + valley + _bowl(units, other)
                + (0.0 if settings["or_opt"] else 0.8) + {"random": 0.6, "nearest": 0.0, "savings": 0.3}[settings["init"]])

    best = {"neighbours": 23, "restart_after": _at(TOUR["restart_after"], 0.6), "accept_worse": 0.035,
            "cooling": 0.8 + 0.3 * (0.9999 - 0.8), "init": "nearest", "or_opt": True}
    return Problem("ridge", "the settings work together: a narrow valley, and a switch that moves another setting's best",
                   TOUR, loss, best, ("neighbours", "accept_worse", "cooling"), case_sd=0.6, run_sd=0.4)


def _mature_settings() -> dict[str, dict[str, Any]]:
    settings: dict[str, dict[str, Any]] = {}
    for index in range(4):
        settings[f"share_{index + 1}"] = {"type": "float", "low": 0.0, "high": 1.0, "default": 0.5}
    settings["pool_size"] = {"type": "int", "low": 2, "high": 64, "default": 12}
    settings["kick_every"] = {"type": "int", "low": 50, "high": 5000, "default": 400, "log": True}
    for index in range(4):
        settings[f"switch_{index + 1}"] = {"type": "bool", "default": True}
    settings["repair"] = {"type": "choice", "choices": ["greedy", "regret", "random"], "default": "greedy"}
    settings["mode"] = {"type": "choice", "choices": ["std", "fast", "deep"], "default": "std"}
    return settings


MATURE = _mature_settings()
_SWITCH_OFF = {"switch_1": -0.3, "switch_2": 0.8, "switch_3": 0.6, "switch_4": 0.4}
"""What switching each off costs (percent); negative: off is better."""
_REPAIR = {"greedy": 0.0, "regret": -0.2, "random": 1.5}
_MODE = {"std": 0.0, "fast": 0.9, "deep": 0.3}


def _mature(name: str, says: str, moved: dict[str, float], *, gains: bool) -> Problem:
    """A solver somebody has tuned already: twelve settings, most other values harmful, and the noise of a run as
    large as what is left to gain. `moved`: how far (on the 0..1 scale) the best lies from today's value."""
    today = {n: unit(MATURE[n], MATURE[n]["default"]) for n in ("share_1", "share_2", "share_3", "share_4", "pool_size", "kick_every")}
    weights = {"share_1": 6.0, "share_2": 5.0, "share_3": 4.0, "share_4": 3.0, "pool_size": 4.0, "kick_every": 3.0}
    targets = _snapped(MATURE, {n: (today[n] + moved.get(n, 0.0), weights[n]) for n in today})
    switch_off = _SWITCH_OFF if gains else {k: abs(v) for k, v in _SWITCH_OFF.items()}
    repair = _REPAIR if gains else {k: abs(v) for k, v in _REPAIR.items()}
    floor = min(0.0, *switch_off.values()) + min(repair.values())

    def loss(units: dict[str, float], settings: Settings) -> float:
        total = _bowl(units, targets) + repair[settings["repair"]] + _MODE[settings["mode"]] - floor
        return total + sum(cost for key, cost in switch_off.items() if not settings[key])

    best = {**{n: _at(MATURE[n], target) for n, (target, _) in targets.items()},
            **{key: cost > 0 for key, cost in switch_off.items()},
            "repair": min(repair, key=repair.get), "mode": "std"}
    return Problem(name, says, MATURE, loss, best, ("share_1", "share_2", "pool_size", "kick_every"), case_sd=0.5, run_sd=0.5)


def _many() -> Problem:
    """Twenty settings of which four matter."""
    settings = {
        "neighbours": TOUR["neighbours"], "restart_after": TOUR["restart_after"], "accept_worse": TOUR["accept_worse"],
        "init": TOUR["init"],
        **{f"extra_{i + 1:02d}": {"type": "float", "low": 0.0, "high": 1.0, "default": 0.5} for i in range(8)},
        **{f"count_{i + 1}": {"type": "int", "low": 1, "high": 20, "default": 10} for i in range(4)},
        **{f"flag_{i + 1}": {"type": "bool", "default": False} for i in range(4)},
    }
    targets = _snapped(settings, {"neighbours": (0.68, 3.0), "restart_after": (0.77, 2.5), "accept_worse": (0.24, 3.0)})
    start = {"random": 1.5, "nearest": 0.3, "savings": 0.0}

    def loss(units: dict[str, float], chosen: Settings) -> float:
        return _bowl(units, targets) + start[chosen["init"]]

    best = {**{name: spec["default"] for name, spec in settings.items()},
            **{name: _at(settings[name], target) for name, (target, _) in targets.items()}, "init": "savings"}
    return Problem("many", "twenty settings of which four matter", settings, loss, best,
                   ("neighbours", "restart_after", "accept_worse"), case_sd=0.6, run_sd=0.4)


PROBLEMS: dict[str, Problem] = {problem.name: problem for problem in (
    _far(),
    _ridge(),
    _mature("mature", "a solver somebody tuned already: twelve settings, about 1.5 % left to gain, noise as large",
            {"share_1": 0.18, "share_2": -0.15, "share_3": 0.10, "pool_size": 0.12}, gains=True),
    _mature("nothing", "the same solver with nothing left to gain: today's values are the best", {}, gains=False),
    _many(),
)}
