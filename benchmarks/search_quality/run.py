"""The benchmark's runs: every method on every problem, study by study, and what is true of each answer.

One *study* is a problem, a seed and a budget in hours. Its seed draws the cases and the noise, and seeds every
method's own random stream, so the methods of one study meet the same cases. Per study, two arms:

    shipped   evolvekit's search as a study runs it (it may end early when it has settled), then its final check;
              random search and Optuna with as many application runs as that search used
    full      evolvekit's search with the early stop left out, for the plan's whole search time; random search and
              Optuna with as many runs as that used

"As many runs" is the equal budget: the runs a search used (the starting point, the noise check's, every combination
on every case to learn from), divided by the cases to learn from, is the number of combinations the other two try.

A record is one method's answer in one arm of one study:

    true          what its combination really gains over today's values, in percent (`Problem.true_gain`)
    regret        how far that is under the most there is to gain, in percentage points (0 = the known best)
    claimed       what the search said it gains
    held_back     what it gains on the study's held-back cases without noise (evolvekit's final check estimates this)
    runs, combinations, moved; for evolvekit also rounds, stop, decision, checked, check_runs
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from .baselines import optuna_search, random_search
from .problems import PROBLEMS, World
from .study import run_study

ARMS = ("shipped", "full")
METHODS = ("evolvekit", "optuna", "random")
BUDGETS = {"short": 4.0, "medium": 8.0, "long": 16.0}
"""Hours of a study at one minute a case, one run at a time: the plan turns them into rounds (4 h: about 6 rounds of
6 combinations; 8 h: about 6 rounds of 12; 16 h: about 13 rounds of 12)."""


def _truth(world: World, answer: dict[str, Any]) -> dict[str, Any]:
    problem = world.problem
    true = problem.true_gain(answer["settings"])
    return {"true": true, "regret": problem.best_gain - true, "held_back": world.gain_on(answer["settings"], world.test),
            "claimed": answer["claimed"], "moved": answer["moved"], "combinations": answer["combinations"]}


def one_study(problem_name: str, seed: int, budget: str, *, methods: tuple[str, ...] = METHODS,
              arms: tuple[str, ...] = ARMS, keep: Path | None = None) -> list[dict[str, Any]]:
    """Every method's record for one study, both arms. `keep`: a folder to leave evolvekit's study folders in."""
    problem, hours = PROBLEMS[problem_name], BUDGETS[budget]
    records = []
    scratch = Path(tempfile.mkdtemp(prefix="search-quality-")) if keep is None else keep
    try:
        for arm in arms:
            world = World(problem, seed)
            ours = run_study(world, hours, scratch / f"{problem_name}-{budget}-{seed}-{arm}", early_stop=arm == "shipped",
                             check=arm == "shipped")
            base = {"problem": problem_name, "seed": seed, "budget": budget, "arm": arm}
            records.append({**base, "method": "evolvekit", **_truth(world, ours), "runs": ours["runs"],
                            **{k: ours[k] for k in ("rounds", "stop", "best_operator", "best_round", "decision", "checked",
                                                       "check_runs")}})
            combinations = ours["runs"] // problem.training
            for method, search in (("optuna", optuna_search), ("random", random_search)):
                if method not in methods:
                    continue
                world = World(problem, seed)
                records.append({**base, "method": method, **_truth(world, search(world, combinations)),
                                "runs": world.runs.get("search", 0)})
    finally:
        if keep is None:
            shutil.rmtree(scratch, ignore_errors=True)
    return records


def _one(task: tuple[str, int, str]) -> list[dict[str, Any]]:
    return one_study(*task)


def run_all(problems: list[str], seeds: int, budgets: list[str], *, workers: int = 1,
            said: Any = print) -> list[dict[str, Any]]:
    tasks = [(problem, seed, budget) for budget in budgets for problem in problems for seed in range(1, seeds + 1)]
    records: list[dict[str, Any]] = []
    began = time.perf_counter()
    if workers <= 1:
        results = map(_one, tasks)
        for done, result in enumerate(results, 1):
            records.extend(result)
            if done % 10 == 0 or done == len(tasks):
                said(f"{done} of {len(tasks)} studies, {time.perf_counter() - began:.0f} s")
        return records
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for done, result in enumerate(pool.map(_one, tasks, chunksize=1), 1):
            records.extend(result)
            if done % 25 == 0 or done == len(tasks):
                said(f"{done} of {len(tasks)} studies, {time.perf_counter() - began:.0f} s")
    return records


def write_records(records: list[dict[str, Any]], path: Path) -> None:
    """One JSON object per line, numbers rounded to four decimals."""
    def tidy(value: Any) -> Any:
        if isinstance(value, str) and value.startswith(("time limit reached", "converged")):
            return value.split(":")[0]  # how a search ended, without its numbers
        return round(value, 4) if isinstance(value, float) else value

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps({key: tidy(value) for key, value in record.items()}, sort_keys=True) + "\n")


def read_records(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
