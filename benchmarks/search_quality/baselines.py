"""The two searches evolvekit's own is compared with: plain random search, and Optuna.

Both are given a number of combinations to try, today's values first, and see what evolvekit's search sees: every
combination is run once on every case to learn from, and its score is the mean over the cases of its cost as a share
of today's cost on that case (a study's `normalize: baseline`). Both end on the combination with the best score they
saw, and both say what a search says: that score against today's.

Optuna is asked the way its documentation starts a user off: `create_study` with the default sampler (TPE), seeded,
today's values enqueued as the first trial, one objective. It is imported only when it is asked for.
"""

from __future__ import annotations

import math
import random
from typing import Any, Callable

from .problems import Problem, Settings, World


def _score(world: World, settings: Settings, today: dict[str, float]) -> tuple[float, dict[str, float]]:
    """The mean over the training cases of this run's cost as a share of today's (`today`: per case; filled by the
    first call, whose settings are today's)."""
    costs = {case: world.run(settings, case, 0) for case in world.training}
    if not today:
        today.update(costs)
    return sum(costs[case] / today[case] for case in world.training) / len(world.training), costs


def _answer(problem: Problem, tried: list[tuple[float, Settings]]) -> dict[str, Any]:
    """What a search that tried `tried` (today's first) ends on and says."""
    start = tried[0][0]
    best_score, best = min(tried, key=lambda pair: pair[0])
    moved = best_score < start and best != problem.defaults()
    return {"settings": dict(best) if moved else problem.defaults(), "moved": moved,
            "claimed": 100.0 * (start - best_score) / start if moved else 0.0, "combinations": len(tried)}


def draw(problem: Problem, rng: random.Random) -> Settings:
    """A combination drawn evenly from the box (a `log` setting evenly on the log scale)."""
    settings: Settings = {}
    for name, spec in problem.settings.items():
        if spec["type"] == "bool":
            settings[name] = rng.random() < 0.5
        elif spec["type"] == "choice":
            settings[name] = rng.choice(spec["choices"])
        elif spec["type"] == "int":
            low, high = int(spec["low"]), int(spec["high"])
            if spec.get("log"):
                value = int(round(math.exp(rng.uniform(math.log(low - 0.5), math.log(high + 0.5)))))
                settings[name] = min(high, max(low, value))
            else:
                settings[name] = rng.randint(low, high)
        else:
            low, high = float(spec["low"]), float(spec["high"])
            settings[name] = math.exp(rng.uniform(math.log(low), math.log(high))) if spec.get("log") else rng.uniform(low, high)
    return settings


def random_search(world: World, combinations: int) -> dict[str, Any]:
    problem, today = world.problem, {}
    rng = random.Random(f"{problem.name}|random|{world.seed}")
    tried = []
    for index in range(max(1, combinations)):
        settings = problem.defaults() if index == 0 else draw(problem, rng)
        tried.append((_score(world, settings, today)[0], settings))
    return _answer(problem, tried)


def optuna_search(world: World, combinations: int, *, sampler: Callable[[int], Any] | None = None) -> dict[str, Any]:
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    problem, today = world.problem, {}
    tried: list[tuple[float, Settings]] = []

    def objective(trial: Any) -> float:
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
        score = _score(world, settings, today)[0]
        tried.append((score, settings))
        return score

    make = sampler or (lambda seed: optuna.samplers.TPESampler(seed=seed))
    study = optuna.create_study(direction="minimize", sampler=make(world.seed))
    study.enqueue_trial(problem.defaults())
    study.optimize(objective, n_trials=max(1, combinations))
    return _answer(problem, tried)
