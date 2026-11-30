"""How much of a trade-off does a search find? Whole runs on two made-up problems.

    python benchmarks/tradeoff_toys.py                          # both problems, ten runs each
    python benchmarks/tradeoff_toys.py --seeds 3 --problem two
    python benchmarks/tradeoff_toys.py --noise 0.03

Every measure is a positive cost `exp(-g_k)` to make small, with

    g_k = 0.4 * s_k^2 - 0.4 * d        d = mean |x_i - 0.7| over two further settings in [0, 1]

two     s = (t, 1 - t), from t = 0.15, x = 0.4
three   s = (t, (1 - t) u, (1 - t)(1 - u)), from t = u = 0.15, x = 0.4

so that the best of the trade-off is known: everything with d = 0. It bends
inwards everywhere: halfway between two ends is worse than the ends' average
on every measure, and no weighted sum ranks it first. A study's operators
without a model, 8 combinations a round, 20 rounds, all in this process.
`--noise` is the sd of one run's log cost, not repeatable.

Compared are the score a study searches with, the worst-off measure under the
round's balance (`tradeoff.balance_score`), and a weighted sum in its place
(`weighted_sum`; the balances, the ranges and everything else stay). Reported
are the TRUE gains of all that was evaluated, per 24, 48, 96 and 160 runs, as
mean and standard error over the runs:

area 0, area 10   the share of the known curve's area, from a corner at the
                  starting point and 10 % below it
bend gap          per combination, how far it is ahead of the middle of the known
                  curve (behind: below 0) on the measure where it is least so; of
                  all combinations, the largest
arms              per measure, the best gain as a share of the known best

The grid of three measures' known curve is coarse, and its area too small:
three's shares are up to about 2 % (area 10) or 3 % (area 0) too high, relative.

What it shows, without noise (160 runs, seeds 0 to 29 unless it says 0 to 9):
the score a study searches with reaches the bend, by which a mean bend gap of at
least -0.03 with two measures and -0.035 with three is meant, the bounds its
tests hold it to. Its bend gap is -0.0141 +- 0.0013 and -0.0226 +- 0.0016; the
weighted sum's, -0.0374 +- 0.0030 and -0.0420 +- 0.0025 (0 to 9), reaches neither.
Paired by seed the score is ahead by 0.0233 +- 0.0034 with two, in 26 of 30, and
by 0.0176 +- 0.0020 with three, in 10 of 10 (0 to 9). With two, on seeds 30 to 37
and asked before any of them was run, it is ahead by 0.0255 +- 0.0075, in 7 of 8.

At noise 0.03 (seeds 100 to 129, asked before any of them was run; no test): with
two measures the score's bend gap is -0.0232 +- 0.0020, inside the bound, and the
weighted sum's -0.0461 +- 0.0029; paired, +0.0229 +- 0.0035, ahead in 28 of 30.
With three it is -0.0340 +- 0.0023, which cannot be told from the bound, and
-0.0406 +- 0.0017; paired, +0.0065 +- 0.0032, ahead in 21 of 30: 2.0 standard
errors, weak evidence of a small difference.

What it does not show: that the score finds more of the trade-off. The weighted
sum covers as much area or more without noise, because two good ends cover most
of it (two measures, area 0: 84.3 +- 1.6 % against 75.9 +- 1.3 %; three, 0 to 9:
51.5 +- 5.1 % against 41.8 +- 3.2 %), and its arms are longer (two: 95.8 and 94.7 %
against 86.8 and 85.8 %; three, 0 to 9: 92.7, 86.0 and 81.8 % against 86.2, 74.3
and 64.8 %). At noise 0.03 the score's area less the weighted sum's, paired, in
points: two measures -1.6 +- 2.1 (area 0) and +1.4 +- 1.3 (area 10); three -7.8 +-
3.7 and -4.2 +- 2.5. Its arms less the weighted sum's: two -8.0 +- 1.1 and -3.8 +-
1.6; three -7.0 +- 1.4, -11.0 +- 3.8 and -11.9 +- 4.1. And all of it is said of
these two problems, not of trade-offs in general.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import random
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean, stdev
from typing import Callable, Iterator, Mapping, Sequence
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evolvekit.config import build_config  # noqa: E402
from evolvekit.evaluate import cascade, noise, stages, tradeoff  # noqa: E402
from evolvekit.evaluate.tradeoff import Measure, Start, area_share, corner, has_full_data  # noqa: E402
from evolvekit.evaluate.types import StageOutcome  # noqa: E402
from evolvekit.harness.compile import OPERATORS  # noqa: E402
from evolvekit.search.driver import Driver  # noqa: E402

CHILDREN, ROUNDS = 8, 20
REPORTED = (3, 6, 12, 20)
"""The rounds that are reported: 24, 48, 96 and 160 runs."""
CORNERS = (0.0, 10.0)
PARTS = 40
"""The steps of three measures' triangle grid."""


# -- the problems ------------------------------------------------------------


@dataclass(frozen=True)
class Problem:
    """One made-up problem: its settings' starting values, the shares `s` of
    its measures, and the shares of its known curve."""

    name: str
    start: dict[str, float]
    shares: Callable[[Mapping[str, float]], tuple[float, ...]]
    known_shares: tuple[tuple[float, ...], ...]

    @property
    def kpis(self) -> tuple[str, ...]:
        return tuple(f"cost{k + 1}" for k in range(len(self.known_shares[0])))

    @property
    def measures(self) -> tuple[Measure, ...]:
        return tuple(Measure(kpi, "lower", positive=True) for kpi in self.kpis)

    @property
    def parameters(self) -> dict[str, dict]:
        return {name: {"type": "float", "low": 0.0, "high": 1.0, "default": value} for name, value in self.start.items()}

    def costs(self, values: Mapping[str, float]) -> dict[str, float]:
        """The measures of a combination, without noise."""
        off = fmean(abs(values[name] - 0.7) for name in ("x1", "x2"))
        return {kpi: math.exp(0.4 * off - 0.4 * s * s) for kpi, s in zip(self.kpis, self.shares(values))}

    @property
    def started(self) -> Start:
        return Start("start", self.costs(self.start))

    def gains(self, costs: Mapping[str, float]) -> tuple[float, ...]:
        start = self.started
        return tuple(tradeoff.gain_of(m, start, costs[m.kpi]) for m in self.measures)  # type: ignore[misc]

    def gains_at(self, shares: Sequence[float]) -> tuple[float, ...]:
        """The gains of the known curve at `shares`: d = 0."""
        return self.gains({kpi: math.exp(-0.4 * s * s) for kpi, s in zip(self.kpis, shares)})

    @property
    def known(self) -> list[tuple[float, ...]]:
        return [self.gains_at(shares) for shares in self.known_shares]

    @property
    def middle(self) -> tuple[float, ...]:
        """The middle of the known curve: equal shares."""
        size = len(self.kpis)
        return self.gains_at([1.0 / size] * size)

    @property
    def best(self) -> tuple[float, ...]:
        """The best gain there is on each measure: the known curve's ends."""
        return tuple(max(column) for column in zip(*self.known))


PROBLEMS = {
    "two": Problem(
        "two", {"t": 0.15, "x1": 0.4, "x2": 0.4}, lambda v: (v["t"], 1.0 - v["t"]),
        tuple((i / 400, 1.0 - i / 400) for i in range(401)),
    ),
    "three": Problem(
        "three", {"t": 0.15, "u": 0.15, "x1": 0.4, "x2": 0.4},
        lambda v: (v["t"], (1.0 - v["t"]) * v["u"], (1.0 - v["t"]) * (1.0 - v["u"])),
        tuple((i / PARTS, j / PARTS, (PARTS - i - j) / PARTS) for i in range(PARTS + 1) for j in range(PARTS + 1 - i)),
    ),
}


def bend_gap(problem: Problem, found: Sequence[Sequence[float]]) -> float:
    """How far what was found stays behind the middle of the known curve: the
    largest over the combinations of the smallest difference over the
    measures. 0 when the middle itself was found, below it when no
    combination is at least as good on every measure."""
    return max(min(g - m for g, m in zip(gains, problem.middle)) for gains in found)


# -- a run in this process ---------------------------------------------------


@contextlib.contextmanager
def in_process(solve: Callable[[Mapping[str, float], int], Mapping[str, float]]) -> Iterator[None]:
    """A command stage calls `solve(settings, seed)` instead of starting its
    program, and a combination's own module is run here to say its settings."""

    def run(path, stage, *, configuration, seeds=None, **_) -> StageOutcome:
        values = json.loads(configuration.json_path.read_text(encoding="utf-8"))
        wanted = tuple(seeds) if seeds is not None else tuple(range(stage.seeds))
        outcomes = [StageOutcome(stage_id=stage.id, ok=True, kpis=dict(solve(values, seed))) for seed in wanted]
        if len(outcomes) > 1:
            return stages._combine(outcomes, wanted)
        single = outcomes[0]
        single.seed_runs = {kpi: [value] for kpi, value in single.kpis.items()}
        single.seed_list = wanted
        return single

    def configured(path: Path, timeout: float):
        module: dict = {}
        exec(compile(path.read_text(encoding="utf-8"), path.name, "exec"), module)
        return module["configure"](), None

    with mock.patch.object(cascade, "run_command_stage", run), mock.patch.object(stages, "_resolve_parameters", configured):
        yield


@contextlib.contextmanager
def weighted_sum() -> Iterator[None]:
    """The round's score as a weighted sum, `sum_k w_k f_k + 0.05 sum_k f_k`,
    and the search's estimate of that score's noise with it, except the
    first-order last resort (`noise._first_order`): it is asked here
    only without noise, where it is 0 in either form."""

    def score(gain, ranges, weights, measures) -> float:
        total = 0.0
        for m in measures:
            low, high = ranges[m.kpi]
            total += (weights[m.kpi] + tradeoff.SUM_SHARE) * (gain[m.kpi] - low) / (high - low)
        return total

    with mock.patch.object(tradeoff, "balance_score", score), mock.patch.object(noise, "balance_score", score):
        yield


def search(problem: Problem, seed: int, *, noise: float = 0.0, rounds: int = ROUNDS) -> list[tuple[int, tuple[float, ...]]]:
    """One whole run: per combination with full data, the starting point
    included, its round and its true gains."""
    shake = random.Random(f"{seed}/noise")

    def solve(values: Mapping[str, float], _seed: int) -> dict[str, float]:
        costs = problem.costs(values)
        return {kpi: cost * math.exp(shake.gauss(0.0, noise)) for kpi, cost in costs.items()} if noise else costs

    with tempfile.TemporaryDirectory(prefix="tradeoff-toys-", ignore_cleanup_errors=True) as folder:
        config = build_config({
            "problem": {"parameters": problem.parameters},
            "evaluate": {
                "stages": [{"id": "static", "kind": "builtin-static"},
                           {"id": "full", "kind": "command", "kpis_from": "stdout", "timeout": 60,
                            "command": "solver {seed} {params_json}"}],
                "score": {"measures": [
                    {"kpi": kpi, "direction": "minimize", "positive": True, "says": kpi} for kpi in problem.kpis]},
            },
            "search": {"operators": dict(OPERATORS), "children_per_generation": CHILDREN, "generations": rounds,
                       "seed": seed, "big_step_every": 0, "scratchpad_every": 0,
                       "archive": {"descriptors": [{"param": name, "bins": 4} for name in list(problem.start)[:2]]}},
            "budget": {"max_full_evals_per_day": rounds * CHILDREN + 10},
            "stop": {"patience": rounds},
        }, base_dir=Path(folder))
        run = Path(folder) / "run"
        with in_process(solve):
            Driver(config, run_dir=run, log=lambda message: None).run()
        rows = [json.loads(line) for line in (run / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    return [(row["generation"], problem.gains(problem.costs(row["params"]))) for row in rows if has_full_data(row, "full")]


def figures(problem: Problem, found: Sequence[Sequence[float]]) -> dict[str, float]:
    """What is reported of the gains `found`, in the order of the table."""
    said = {
        f"area {pct:g}": area_share(found, problem.known, corner(problem.measures, problem.started, pct))
        for pct in CORNERS
    }
    said["bend gap"] = bend_gap(problem, found)
    for k, best in enumerate(problem.best):
        said[f"arm {k + 1}"] = max(gains[k] for gains in found) / best
    return said


def by_round(problem: Problem, seed: int, *, noise: float = 0.0, rounds: Sequence[int] = REPORTED) -> list[dict[str, float]]:
    """`figures` of one run as of each of `rounds`, with how many
    combinations had full data by then."""
    run = search(problem, seed, noise=noise, rounds=max(rounds))
    seen = [[gains for number, gains in run if number <= last] for last in rounds]
    return [{"runs": len(found) - 1.0, **figures(problem, found)} for found in seen]


def mean_se(values: Sequence[float]) -> tuple[float, float]:
    return fmean(values), stdev(values) / math.sqrt(len(values)) if len(values) > 1 else math.nan


def _cell(name: str, values: Sequence[float]) -> str:
    mean, se = mean_se(values)
    scale, digits = (1.0, "+.4f") if name == "bend gap" else (100.0, ".1f")
    if name == "runs":
        return f"{mean:.0f}"
    spread = "–" if math.isnan(se) else f"{scale * se:{digits.lstrip('+')}}"
    return f"{scale * mean:{digits}} ± {spread}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--problem", choices=[*PROBLEMS, "all"], default="all")
    parser.add_argument("--noise", type=float, default=0.0)
    args = parser.parse_args(argv)
    if args.seeds < 1:
        parser.error(f"--seeds: at least 1 run of the search is needed, got {args.seeds}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for name, problem in PROBLEMS.items():
        if args.problem not in (name, "all"):
            continue
        print(f"\n{name} measures, noise {args.noise:g}, {args.seeds} runs of the search: mean ± SE (areas and arms in %)")
        for label, form in (("worst-off", contextlib.nullcontext), ("weighted sum", weighted_sum)):
            with form():
                runs = [by_round(problem, seed, noise=args.noise) for seed in range(args.seeds)]
            columns = list(runs[0][0])
            if label == "worst-off":
                print("| score | " + " | ".join(columns) + " |")
                print("|---|" + "--:|" * len(columns))
            for at in zip(*runs):
                print(f"| {label} | " + " | ".join(_cell(c, [each[c] for each in at]) for c in columns) + " |", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
