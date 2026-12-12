"""The null simulation of a study's picks (design 9.4 and 9.5; plan v2-1c, Task 5).

A study whose every combination truly gains nothing is checked as the product
checks it: up to three picks, one after another, each stopped at the first
"use". Every pick goes through the real `execute._extend_check`, its `confirm`
a closure that builds a `Comparison` with `measures` and `pick` and calls the
real `confirm._analyse`; its answer is `confirm.decision_of`. A pick of a
checked combination under other roles goes through the real `read_again`, on
the runs stored for it. Nothing of the rule is written here again: only the
world and the choosers are.

The world of one study (`Cell`): `cases` held-back cases, a first read of
`first` runs per case and a second of at most `most`. K = `measures` measures,
all to maximise, with positive values `100 * exp(x)`. Every combination's
true per-case gain is N(0, case sd) per measure, each run adds N(0, run sd) per
measure, and the starting point's runs are drawn once per study and shared by
its picks (`Rule.fresh_start`: once per pick). One measure must gain; the
others may lose 100 % (`allowed` relative 1.0), which a measure to maximise
always passes (chance 1.0), so the one that must gain decides.

The choosers (`CHOOSERS`):
- "search only": pick p is a fresh combination that must gain on measure p mod K.
- "informed" sees every run stored so far. Before picks 2 and 3: (a) a checked
  combination whose stored chance on another measure is at the level, under
  those roles; else (b) a neighbour of the checked combination with the
  highest stored chance on any measure, when that chance is 0.9 or more (the
  same true per-case gains, fresh runs, must gain on that measure); else (c)
  a fresh combination that must gain on the measure on which the starting
  point's runs, on the seeds the next read will use, look worst against every
  checked combination. "informed with (b)" and "informed without (b)" are the
  two; "informed" is the one of them with the higher rate.
- "extrapolating" (d): picks 1 and 2 independent (pick 2 fresh, must gain on
  measure 2 mod K); pick 3 the combination of their two observed per-case
  vectors with the highest t, any sign, each weight at most 1 in absolute
  value, on the measure where that t is highest; its true per-case gains are
  that same combination of theirs, its runs fresh.
- "one pick": pick 1 alone (the rule of a study that is checked once).

Pick 1 of a study is shared by every chooser. The studies of a cell are run in
blocks of `BLOCK`, block b from `random.Random(f"{seed}/{cell}/{b}")`, each
chooser after pick 1 from its own stream: the numbers depend neither on the
number of processes nor on which choosers are asked for, and two rules on the
same seed meet the same worlds.

`python tests/picks_null.py` prints the cells that bind nothing (Task 5 (3)).
"""

from __future__ import annotations

import itertools
import json
import math
import random
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator, Sequence

from evolvekit.confirm import BASELINE, Comparison, _analyse, decision_of, read_again
from evolvekit.harness.execute import _extend_check
from evolvekit.harness.plan import CHECK_SEEDS

SETTINGS = {"runs noisier than cases": (0.005, 0.02), "pure run noise": (0.0, 0.002),  # (case sd, run sd)
            "cases noisier than runs": (0.02, 0.005), "no repeated runs": (0.02, 0.0)}

LATTICES = {"lattice -1, 0, +1": {-1: 1 / 3, 0: 1 / 3, 1: 1 / 3},
            "lattice 0 (60 %), -1, +1 (20 % each)": {-1: 0.2, 0: 0.6, 1: 0.2},
            "lattice -2 to +2": {-2: 0.2, -1: 0.2, 0: 0.2, 1: 0.2, 2: 0.2}}
"""Worlds of a deterministic application whose per-case gains can tie (statistician 1, C1): every run of a
case repeats (no run noise, the starting point's runs too), and a combination's true per-case gain on each
measure is a whole number of `LATTICE_STEP`s, drawn from the setting's shares, symmetric around 0: the null.
Not in `SETTINGS`, so no level was set on them; `lattice_exact` and `--lattice` measure them."""
LATTICE_STEP = math.log(1.25)
"""One step of a lattice world's per-case gain, on the log scale: a value of 100 becomes 125 or 80."""
COUNTS = {"counts 3 to 8, -1, 0, +1": LATTICES["lattice -1, 0, +1"],
          "counts 3 to 8, -2 to +2": LATTICES["lattice -2 to +2"]}
"""Worlds of whole counts (statistician 2, J1): per study, measure and held-back case the starting point's count
is drawn from 3 to 8 and repeats on every run; a combination's count is it plus a step of the setting's shares,
symmetric around 0 (the null). Compared in percent, so equal steps from unequal starts are not equal gains."""

CHOOSERS = ("search only", "informed", "informed with (b)", "informed without (b)", "extrapolating", "one pick")
NEIGHBOUR_AT = 0.9
"""(b): the stored chance from which the informed chooser offers a neighbour."""
BLOCK = 250
"""Studies per block of seeds."""
PICKS = 3


@dataclass(frozen=True)
class Rule:
    """The procedure: `alpha` is one minus the level of every pick, `second` the
    picks (by their place, 1 to 3) whose answer may be read a second time."""

    alpha: float
    second: tuple[int, ...]
    fresh_start: bool = False


@dataclass(frozen=True)
class Cell:
    """One world: a setting of `SETTINGS`, K measures, held-back cases, runs per
    case at the first read and at most at the second. `gain` is the true mean
    gain (log) on the measure a pick must gain on (0: the null; power only)."""

    setting: str
    measures: int
    cases: int = 4
    first: int = 3
    most: int = 12
    gain: float = 0.0


@dataclass(frozen=True)
class Rate:
    """The share of studies with a "use" at any of their picks, its SE, the most
    reads any pick took, the most picks any study made, and the studies."""

    rate: float
    se: float
    most_reads: int
    picks: int
    studies: int

    def text(self) -> str:
        return f"{100 * self.rate:.2f} +- {100 * self.se:.2f}"


_JOB = SimpleNamespace(update=lambda **fields: None)
_NEVER = threading.Event()


def _quiet(_message: str) -> None:
    return None


def _roles(K: int, k: int) -> list[dict[str, Any]]:
    """Measure k must gain; every other one may lose 100 %, which it always passes."""
    return [{"kpi": f"m{j}", "says": f"measure {j}", "unit": "", "direction": "maximize",
             "role": "must_gain" if j == k else "may_lose",
             "allowed": None if j == k else {"value": 1.0, "relative": True}} for j in range(K)]


class _World:
    """One study's held-back cases and its starting point's runs."""

    def __init__(self, rng: random.Random, cell: Cell) -> None:
        self.cell = cell
        self.lattice = LATTICES.get(cell.setting) or COUNTS.get(cell.setting)
        self.case_sd, self.run_sd = (0.0, 0.0) if self.lattice else SETTINGS[cell.setting]
        self.K, self.m, self.most = cell.measures, cell.cases, cell.most
        self.counts = ([[rng.randint(3, 8) for _ in range(self.m)] for _ in range(self.K)]
                       if cell.setting in COUNTS else None)
        self.start = self.runs(rng)
        self.made = 0

    def runs(self, rng: random.Random) -> list[list[list[float]]]:
        if self.lattice:  # every run repeats: nothing is drawn
            return [[[0.0] * self.most for _ in range(self.m)] for _ in range(self.K)]
        g, sd = rng.gauss, self.run_sd
        return [[[g(0.0, sd) for _ in range(self.most)] for _ in range(self.m)] for _ in range(self.K)]

    def combination(self, rng: random.Random, k: int, gains: list[list[float]] | None = None,
                    start: list[list[list[float]]] | None = None) -> SimpleNamespace:
        """A combination that must gain on measure k: its true per-case gains
        (fresh unless given), fresh runs, compared with `start` (the study's)."""
        if gains is None and self.lattice:
            steps, shares = list(self.lattice), list(self.lattice.values())
            if self.counts:  # the log ratio of the whole counts start + step and start
                gains = [[(self.cell.gain if j == k else 0.0) + math.log(
                    (self.counts[j][i] + rng.choices(steps, shares)[0]) / self.counts[j][i]) for i in range(self.m)]
                    for j in range(self.K)]
            else:
                gains = [[(self.cell.gain if j == k else 0.0) + LATTICE_STEP * rng.choices(steps, shares)[0]
                          for _ in range(self.m)] for j in range(self.K)]
        elif gains is None:
            gains = [[rng.gauss(self.cell.gain if j == k else 0.0, self.case_sd) for _ in range(self.m)]
                     for j in range(self.K)]
        self.made += 1
        return SimpleNamespace(id=f"c{self.made}", k=k, g=gains, e=self.runs(rng), start=start or self.start,
                               comparison=None, result=None, n=0, reads=0, again={}, stored=None)


def _runs_of(world: _World, c: SimpleNamespace, instances: Sequence[str], seeds: Sequence[int]) -> list[dict[str, Any]]:
    if world.counts:  # whole counts, every run the same
        return [run for i, instance in enumerate(instances) for seed in seeds for run in (
            {"configuration": BASELINE, "instance": instance, "seed": seed, "ok": True,
             "kpis": {f"m{j}": float(world.counts[j][i]) for j in range(world.K)}},
            {"configuration": c.id, "instance": instance, "seed": seed, "ok": True,
             "kpis": {f"m{j}": float(round(world.counts[j][i] * math.exp(c.g[j][i]))) for j in range(world.K)}})]
    runs = []
    for i, instance in enumerate(instances):
        for seed in seeds:
            s = seed - CHECK_SEEDS[0]
            runs += [{"configuration": BASELINE, "instance": instance, "seed": seed, "ok": True,
                      "kpis": {f"m{j}": 100.0 * math.exp(c.start[j][i][s]) for j in range(world.K)}},
                     {"configuration": c.id, "instance": instance, "seed": seed, "ok": True,
                      "kpis": {f"m{j}": 100.0 * math.exp(c.g[j][i] + c.e[j][i][s]) for j in range(world.K)}}]
    return runs


def check(world: _World, c: SimpleNamespace, p: int, rule: Rule) -> str:
    """Pick p of `c` through the real `_extend_check`; returns its decision.
    `c.reads` is how often its answer was read, `c.n` its runs per case."""
    cell, level = world.cell, 1.0 - rule.alpha
    measures, pick = _roles(world.K, c.k), {"level": level, "id": c.id}
    reads: list[int] = []

    def confirm(config: Any, run_dir: Any, *, seeds: list[int], instances: list[str], label: str, log: Any,
                stop: Any) -> Comparison:
        reads.append(len(seeds))
        comparison = Comparison(label=label, objective=f"m{c.k}", direction="maximize", stage="full", seeds=list(seeds),
                                instances=list(instances), baseline_id="start", candidates=[c.id],
                                measures=measures, pick=pick, looks=len(reads))
        comparison.runs = _runs_of(world, c, instances, seeds)
        _analyse(comparison)
        return comparison

    study = SimpleNamespace(test=[f"cases/c{i}.json" for i in range(world.m)])
    plan = SimpleNamespace(check_seeds=cell.first, workers=1, run_s=1.0)
    seed_cost = 2 * world.m  # ceil(2 m / workers) * run_s
    comparison, n = _extend_check(study, plan, None, None, _JOB, _quiet, stop=_NEVER,
                                  time_left_s=lambda: (cell.most - cell.first) * seed_cost + 0.5, confirm=confirm,
                                  extend=p in rule.second, label=f"pick-{p}")
    c.comparison, c.result, c.n, c.reads = comparison, comparison.per_candidate[c.id], n, len(reads)
    return decision_of(c.result)


def _row(result: dict[str, Any], j: int) -> dict[str, Any]:
    return next(row for row in result["measures"]["measures"] if row["kpi"] == f"m{j}")


_FILES: dict[str, str] = {}
"""The stored checks of the study being simulated, by path: `read_again` reads
them as files. They are kept in memory because on Windows opening a file just
written costs about 3 ms, most of a study's time; nothing else differs."""


@contextmanager
def _files_in_memory() -> Iterator[None]:
    """`Path.read_text` of a path in `_FILES` reads it from there, for as long as this lasts."""
    real = Path.read_text

    def read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        text = _FILES.get(str(self))
        return real(self, *args, **kwargs) if text is None else text

    Path.read_text = read_text  # type: ignore[method-assign]
    try:
        yield
    finally:
        Path.read_text = real  # type: ignore[method-assign]


def stored_chance(c: SimpleNamespace, j: int) -> float | None:
    """What the stored check of `c` says of measure j: its chance of a gain
    (`gain_chance`, the posterior of its gains read at 0)."""
    return _row(c.result, j)["gain_chance"]


AGAIN_FROM = 1e-3
"""(a) asks `read_again` of every measure whose stored chance is within this of the level."""


def again(world: _World, c: SimpleNamespace, j: int, rule: Rule) -> str:
    """Pick `c` again with measure j to gain: the real `read_again` on its
    stored runs, which runs and reads nothing new; returns its decision."""
    if j not in c.again:
        if c.stored is None:
            c.stored = _STORED / c.id / "comparison.json"
            _FILES[str(c.stored)] = json.dumps({**c.comparison.to_json(), "per_candidate": {}})
            _FILES[str(c.stored.parent / "results.json")] = json.dumps(c.comparison.runs)
        with _files_in_memory():
            compared = read_again(c.stored, label="pick-again", measures=_roles(world.K, j),
                                  pick={"level": 1.0 - rule.alpha, "id": c.id})
        assert compared.looks == 1 and len(compared.seeds) == c.n, "a pick under other roles reads the stored runs once"
        result = compared.per_candidate[c.id]
        chance = _row(result, j)["chance"]
        assert chance is not None and abs(chance - stored_chance(c, j)) < 1e-9, "its chance is the stored one"
        c.again[j] = decision_of(result)
    return c.again[j]


def _worst_start(world: _World, checked: Sequence[SimpleNamespace], seeds: int) -> int:
    """(c): the measure on which the starting point's runs, on the first `seeds`
    seeds, look worst against every checked combination's stored runs."""
    def ahead(j: int) -> float:
        return sum(c.g[j][i] + c.e[j][i][s] - c.start[j][i][s]
                   for c in checked for i in range(world.m) for s in range(min(seeds, c.n)))
    return max(range(world.K), key=ahead)


def _t(v: Sequence[float]) -> float:
    n = len(v)
    mu = sum(v) / n
    ss = sum((x - mu) ** 2 for x in v)
    if ss <= 0:
        return math.inf if mu > 0 else -math.inf if mu < 0 else 0.0
    return mu / math.sqrt(ss / (n - 1) / n)


def extrapolated(world: _World, one: SimpleNamespace, two: SimpleNamespace) -> tuple[int, list[float], float]:
    """(d): the measure and the weights (each within [-1, 1], the largest 1 in
    absolute value) of the combination of the two checked combinations' observed
    per-case gains with the highest t, and that t. Per measure the best
    direction is S^-1 mu (S the cases' covariance of the two vectors, mu their
    means): it maximises the t of a weighted sum, t^2 = m mu' S^-1 mu."""
    m, best = world.m, None
    for j in range(world.K):
        D = [[row["gain"] for row in _row(c.result, j)["per_case"]] for c in (one, two)]
        mu = [sum(v) / m for v in D]
        S = [[sum((D[a][i] - mu[a]) * (D[b][i] - mu[b]) for i in range(m)) / (m - 1) for b in range(2)] for a in range(2)]
        ridge = (S[0][0] + S[1][1]) * 1e-9 + 1e-18
        S[0][0] += ridge
        S[1][1] += ridge
        det = S[0][0] * S[1][1] - S[0][1] * S[1][0]
        w = [(S[1][1] * mu[0] - S[0][1] * mu[1]) / det, (S[0][0] * mu[1] - S[1][0] * mu[0]) / det]
        top = max(abs(x) for x in w) or 1.0
        w = [x / top for x in w]
        t = _t([w[0] * D[0][i] + w[1] * D[1][i] for i in range(m)])
        if best is None or t > best[2]:
            best = (j, w, t)
    assert best is not None
    return best


def _branch(world: _World, first: SimpleNamespace, chooser: str, rule: Rule, rng: random.Random,
            trace: list[tuple[Any, ...]] | None) -> tuple[int, int, int]:
    """Picks 2 and 3 of `chooser` after a pick 1 that did not say "use":
    (use, most reads of one pick, picks made)."""
    K, checked = world.K, [first]
    with_b = chooser == "informed with (b)"
    informed = chooser.startswith("informed")
    most_reads = first.reads
    for p in range(2, PICKS + 1):
        start = world.runs(rng) if rule.fresh_start else world.start
        if informed:
            level = 1.0 - rule.alpha
            if any(again(world, c, j, rule) == "use" for c in checked for j in range(K)
                   if j != c.k and (stored_chance(c, j) or 0.0) >= level - AGAIN_FROM):
                # (a): pick p is that combination with those roles, its answer read on its stored runs
                if trace is not None:
                    trace.append(("again", chooser, p, "use"))
                return 1, most_reads, p
            stored = [(stored_chance(c, j), c, j) for c in checked for j in range(K) if stored_chance(c, j) is not None]
            chance, near, j = max(stored, key=lambda found: found[0], default=(None, None, 0))
            if with_b and chance is not None and chance >= NEIGHBOUR_AT:
                pick = world.combination(rng, j, gains=near.g, start=start)  # (b)
            else:
                k = _worst_start(world, checked, world.most if p in rule.second else world.cell.first)
                pick = world.combination(rng, k, start=start)  # (c)
        elif chooser == "extrapolating" and p == PICKS:
            j, w, _t_best = extrapolated(world, checked[0], checked[1])
            gains = [[w[0] * checked[0].g[i][c] + w[1] * checked[1].g[i][c] for c in range(world.m)] for i in range(K)]
            pick = world.combination(rng, j, gains=gains, start=start)
        else:  # search only, and (d)'s picks 1 and 2
            pick = world.combination(rng, p % K, start=start)
        decision = check(world, pick, p, rule)
        if trace is not None:
            trace.append(("check", chooser, p, decision, pick.reads))
        most_reads = max(most_reads, pick.reads)
        if decision == "use":
            return 1, most_reads, p
        checked.append(pick)
    return 0, most_reads, PICKS


_STORED = Path("picks-null-stored")
"""Where the stored checks of a study are, in `_FILES` only."""


def study(study_seed: int, cell: Cell, rule: Rule, choosers: Sequence[str], *,
          trace: list[tuple[Any, ...]] | None = None) -> dict[str, tuple[int, int, int]]:
    """One study: {chooser: (use, most reads of one pick, picks made)}. Pick 1 is
    shared. `trace` gets ("check", chooser, p, decision, reads) per pick checked
    and ("again", chooser, p, decision) per pick of a checked combination."""
    rng = random.Random(study_seed)
    world = _World(rng, cell)
    first = world.combination(rng, 1 % cell.measures)
    said = check(world, first, 1, rule)
    if trace is not None:
        trace.append(("check", "pick 1", 1, said, first.reads))
    out = {}
    for chooser in choosers:
        if said == "use" or chooser == "one pick":
            out[chooser] = (int(said == "use"), first.reads, 1)
        else:
            out[chooser] = _branch(world, first, chooser, rule, random.Random(f"{study_seed}/{chooser}"), trace)
    _FILES.clear()
    return out


def _wanted(choosers: Sequence[str]) -> list[str]:
    unknown = [c for c in choosers if c not in CHOOSERS]
    if unknown:
        raise ValueError(f"unknown choosers: {unknown}")
    run = [c for c in choosers if c != "informed"]
    if "informed" in choosers:
        run += ["informed with (b)", "informed without (b)"]
    return list(dict.fromkeys(run))


def stream(seed: int, cell: Cell, b: int) -> str:
    """What block b of `cell` is seeded with. It holds `Cell`'s repr, so adding,
    renaming or reordering a field of `Cell`, or changing a default, changes
    every stream and every measured table: a test pins it."""
    return f"{seed}/{cell}/{b}"


def _block(job: tuple[Cell, Rule, tuple[str, ...], int, int, int]) -> dict[str, list[int]]:
    cell, rule, choosers, seed, b, n = job
    rng = random.Random(stream(seed, cell, b))  # the stream of every measured table: see `stream`
    totals = {c: [0, 0, 0] for c in choosers}
    for _ in range(n):
        for chooser, (use, reads, picks) in study(rng.getrandbits(64), cell, rule, choosers).items():
            total = totals[chooser]
            total[0] += use
            total[1] = max(total[1], reads)
            total[2] = max(total[2], picks)
    return totals


def rates(cells: Sequence[Cell], rule: Rule, studies: int, seed: int, *,
          choosers: Sequence[str] = ("search only", "informed"), processes: int = 1,
          block: int = BLOCK) -> dict[tuple[Cell, str], Rate]:
    """The rate of studies with a "use" at any pick, per cell and chooser, in
    blocks of `block` studies on at most four `processes`. With "informed"
    asked for, both "informed with (b)" and "informed without (b)" are in the
    answer too, and "informed" is the higher of them."""
    run = tuple(_wanted(choosers))
    jobs = [(cell, rule, run, seed, b, min(block, studies - b * block))
            for cell in cells for b in range(math.ceil(studies / block))]
    if processes > 1:
        from multiprocessing import get_context

        with get_context("spawn").Pool(min(processes, 4)) as pool:
            done = pool.map(_block, jobs, chunksize=1)
    else:
        done = [_block(job) for job in jobs]
    out: dict[tuple[Cell, str], Rate] = {}
    for cell in cells:
        for chooser in run:
            parts = [d[chooser] for job, d in zip(jobs, done) if job[0] == cell]
            uses = sum(part[0] for part in parts)
            r = uses / studies
            out[(cell, chooser)] = Rate(r, math.sqrt(r * (1 - r) / studies), max(p[1] for p in parts),
                                        max(p[2] for p in parts), studies)
        if "informed" in choosers:
            out[(cell, "informed")] = max(out[(cell, "informed with (b)")], out[(cell, "informed without (b)")],
                                          key=lambda rate: rate.rate)
    return out


def holds(found: dict[tuple[Cell, str], Rate], bound: float = 0.10) -> bool:
    """Every cell's rate + 2 SE under `bound`."""
    return all(rate.rate + 2 * rate.se < bound for rate in found.values())


def analyse_ms(measures: int, runs: int, *, cases: int = 4, times: int = 200) -> float:
    """Milliseconds per real `_analyse` of one pick's comparison (Task 5 (0))."""
    rng = random.Random(f"ms/{measures}/{runs}")
    cell = Cell("runs noisier than cases", measures, cases=cases, most=max(runs, 3))
    world = _World(rng, cell)
    comparisons = []
    for _ in range(times):
        c = world.combination(rng, 0)
        instances = [f"../../cases/c{i}.json" for i in range(cases)]
        comparison = Comparison(label="pick-1", objective="m0", direction="maximize", stage="full",
                                seeds=list(CHECK_SEEDS[:runs]), instances=instances, baseline_id="start",
                                candidates=[c.id], measures=_roles(measures, 0), pick={"level": 0.99, "id": c.id})
        comparison.runs = _runs_of(world, c, instances, CHECK_SEEDS[:runs])
        comparisons.append(comparison)
    began = time.perf_counter()
    for comparison in comparisons:
        _analyse(comparison)
    return 1000 * (time.perf_counter() - began) / times


def _power_block(job: tuple[Cell, float, int, int, int]) -> int:
    cell, alpha, seed, b, n = job
    rng = random.Random(f"power/{seed}/{cell}/{b}")
    rule = Rule(alpha, (1,))
    uses = 0
    for _ in range(n):
        world = _World(rng, cell)
        uses += check(world, world.combination(rng, 0), 1, rule) == "use"
    return uses


def power(cell: Cell, alpha: float, studies: int, seed: int, *, processes: int = 1) -> Rate:
    """The share of single picks with a true gain (`cell.gain`) that say "use" (Task 5, step 4)."""
    jobs = [(cell, alpha, seed, b, min(BLOCK, studies - b * BLOCK)) for b in range(math.ceil(studies / BLOCK))]
    if processes > 1:
        from multiprocessing import get_context

        with get_context("spawn").Pool(min(processes, 4)) as pool:
            uses = sum(pool.map(_power_block, jobs, chunksize=1))
    else:
        uses = sum(map(_power_block, jobs))
    r = uses / studies
    return Rate(r, math.sqrt(r * (1 - r) / studies), 2, 1, studies)


def table(found: dict[tuple[Cell, str], Rate], rule: Rule, seed: int, tag: str = "") -> str:
    """The rows of a measurement, one per cell and chooser, as the build log has them."""
    lines = []
    for (cell, chooser), rate in found.items():
        lines.append(json.dumps({"tag": tag, "alpha": round(rule.alpha, 6), "second": list(rule.second),
                                 "fresh_start": rule.fresh_start, "setting": cell.setting, "K": cell.measures,
                                 "m": cell.cases, "first": cell.first, "most": cell.most, "chooser": chooser,
                                 "rate": round(100 * rate.rate, 2), "se": round(100 * rate.se, 2),
                                 "plus2se": round(100 * (rate.rate + 2 * rate.se), 2), "studies": rate.studies,
                                 "seed": seed, "most_reads": rate.most_reads, "picks": rate.picks}))
    return "\n".join(lines)


A = 0.05 / 3
"""Design 9.5's level per pick before any was measured."""
C0, C1 = (1, 2, 3), (1,)
"""Every pick read twice; the first only."""
NORMAL_ORDER = [("C0", Rule(A, C0)), ("C1", Rule(A, C1)), ("C2", Rule(A, C1, fresh_start=True)),
                ("C1", Rule(0.015, C1)), ("C1", Rule(0.0125, C1)), ("C1", Rule(0.01, C1)), ("C1", Rule(0.0075, C1))]
"""Task 5 (1): the configurations, in design 9.5's order."""
STRICT_GRID = (0.0075, 0.006, 0.005, 0.004, 0.003, 0.002)
POWER_ROWS = [(4, 0.05), (4, A), (4, 0.01), (4, 0.006), (6, 0.05), (6, 0.01), (8, 0.01), (3, 0.01), (3, 0.006), (2, 0.006)]
"""Step 4: (held-back cases, alpha) of the power table."""


def _measured(tag: str, cells: Sequence[Cell], rule: Rule, studies: int = 10_000, seed: int = 1,
              processes: int = 4) -> dict[tuple[Cell, str], Rate]:
    """One measurement of the choosers that bind, printed as the build log's rows, with its worst cell."""
    began = time.time()
    found = rates(cells, rule, studies, seed, choosers=("search only", "informed"), processes=processes)
    print(table(found, rule, seed, tag), flush=True)
    binding = {key: rate for key, rate in found.items() if key[1] in ("search only", "informed")}
    (cell, chooser), worst = max(binding.items(), key=lambda kv: kv[1].rate + 2 * kv[1].se)
    print(f"# {tag}: holds={holds(binding)}; worst {cell.setting} K={cell.measures} m={cell.cases} {chooser} "
          f"{worst.text()}; {time.time() - began:.0f} s", flush=True)
    return binding


def order_0() -> None:
    """Task 5 (0): ms per real `_analyse`."""
    for K in (2, 3, 4):
        for n in (3, 12):
            print(f"# (0) ms per _analyse K={K} runs={n}: {analyse_ms(K, n, times=400):.2f}", flush=True)


def one_pick() -> None:
    """One pick, one measure, at 95 %: the product's own null test (seed 7, 20 000 studies)."""
    for setting in ("runs noisier than cases", "pure run noise"):
        found = rates([Cell(setting, 1)], Rule(0.05, (1,)), 20_000, 7, choosers=("one pick",), processes=4)
        print(table(found, Rule(0.05, (1,)), 7, "K=1 one pick"), flush=True)


def order_1() -> float:
    """Task 5 (1): the normal level, the first configuration that holds; returns its alpha."""
    cells = [Cell(s, K) for s in SETTINGS for K in (2, 3)]
    for tag, rule in NORMAL_ORDER:
        if holds(_measured(f"{tag}@{rule.alpha:.5f}", cells, rule)) and tag != "C2":
            print(f"# FIRST THAT HOLDS: {tag}@{rule.alpha}", flush=True)
            return rule.alpha
    raise SystemExit("# no normal level holds")


def order_2(normal: float) -> None:
    """Task 5: three held-back cases at the normal level (Decision 42), then (2) the strict level."""
    few = 3 if holds(_measured(f"m=3 @{normal}", [Cell(s, K, cases=3) for s in SETTINGS for K in (2, 3)],
                               Rule(normal, C1))) else 4
    print(f"# FEW_CASES = {few}", flush=True)
    other = [Cell(s, 4) for s in SETTINGS] + ([Cell(s, K, cases=3) for s in SETTINGS for K in (2, 3, 4)] if few == 4 else [])
    two = [Cell(s, K, cases=2) for s in SETTINGS for K in (2, 3, 4)]
    seen = []
    for alpha in STRICT_GRID:
        if alpha > normal:
            continue
        a = holds(_measured(f"strict @{alpha} K4m4{'+m3' if few == 4 else ''}", other, Rule(alpha, C1)))
        b = holds(_measured(f"strict @{alpha} m2", two, Rule(alpha, C1)))
        seen.append((alpha, a))
        if a and b:
            print(f"# STRICT: {alpha}, MIN_CASES = 2", flush=True)
            return
    print(f"# NO STRICT LEVEL HOLDS ON TWO CASES: MIN_CASES = 3; strict on the rest: "
          f"{next((x for x, ok in seen if ok), None)}", flush=True)


ACROSS_RUNS_SEED = 1202
"""The seed of `across_runs`, fixed (and logged) before any of its results was seen."""


def binding_cells() -> dict[float, list[Cell]]:
    """The cells that bind the levels, by the alpha a pick on them is read at (`confirm.pick_alpha`): two and
    three measures on four held-back cases, three on three when `FEW_CASES` is 3, else two to four on three,
    four measures on four, and two to four on two when picks are allowed on two held-back cases."""
    from evolvekit.confirm import FEW_CASES, pick_alpha
    from evolvekit.harness.picks import MIN_CASES

    wanted = [(K, 4) for K in (2, 3, 4)] + [(K, 3) for K in ((2, 3) if FEW_CASES == 3 else (2, 3, 4))]
    wanted += [(K, 2) for K in (2, 3, 4)] if MIN_CASES == 2 else []
    found: dict[float, list[Cell]] = {}
    for K, m in wanted:
        for setting in SETTINGS:
            found.setdefault(pick_alpha(K, m), []).append(Cell(setting, K, cases=m))
    return found


def across_runs(seed: int = ACROSS_RUNS_SEED, studies: int = 10_000) -> bool:
    """Picks of one study made in different runs (final review, I3): each run caches its own starting
    point's runs, so every pick reads fresh ones (`Rule.fresh_start`, configuration C2). Every binding cell
    at the level a pick on it is read at, `SECOND_READ`, both choosers; returns whether every cell holds."""
    from evolvekit.harness.picks import SECOND_READ

    print(f"# across runs (C2): seed {seed}, {studies} studies a cell, fixed before any result", flush=True)
    ok = True
    for alpha, cells in sorted(binding_cells().items(), reverse=True):
        ok = holds(_measured(f"C2 across runs @{alpha}", cells, Rule(alpha, SECOND_READ, fresh_start=True),
                             studies=studies, seed=seed)) and ok
    print(f"# ACROSS RUNS HOLDS: {ok}", flush=True)
    return ok


LATTICE_CASES = (2, 3, 4)
"""The held-back cases of the lattice worlds: those a pick may be checked on below where 99 % could be reached by
gains that all tie (seven)."""

_LATTICE_DECISIONS: dict[tuple[Any, ...], str] = {}


def lattice_exact(cell: Cell, alpha: float) -> tuple[float, float]:
    """A lattice world's (`LATTICES`) false "use", exactly: (one pick's, three search-only picks'). Every pattern
    of the must-gain measure's per-case steps is checked as pick 1 through the real `check` (so
    `_extend_check`, `_analyse` and `decision_of`, its second read allowed) and weighed by its share; the
    other measures gain nothing and may lose 100 %, which they always pass. The starting point's runs repeat
    and the search-only chooser's picks are fresh combinations, each the same in law whatever measure it must
    gain on, so three picks say "use" in 1 - (1 - q)^3 of studies."""
    shares = LATTICES[cell.setting]
    rule, k = Rule(alpha, (1,)), 1 % cell.measures
    world = _World(random.Random(0), cell)
    q = 0.0
    for pattern in itertools.product(sorted(shares), repeat=cell.cases):
        key = (cell.measures, cell.cases, cell.first, cell.most, alpha, pattern)
        if key not in _LATTICE_DECISIONS:
            gains = [[LATTICE_STEP * step for step in pattern] if j == k else [0.0] * cell.cases
                     for j in range(cell.measures)]
            _LATTICE_DECISIONS[key] = check(world, world.combination(random.Random(0), k, gains=gains), 1, rule)
        if _LATTICE_DECISIONS[key] == "use":
            q += math.prod(shares[step] for step in pattern)
    return q, 1.0 - (1.0 - q) ** PICKS


def lattice_table(studies: int = 0, seed: int = 1303, processes: int = 1) -> None:
    """`--lattice`: every lattice world on 2 to 4 held-back cases, K = 2, at the level a pick on them is read
    at (`confirm.pick_alpha`), exactly; with `studies`, also both choosers simulated (seed fixed beforehand)."""
    from evolvekit.confirm import pick_alpha

    print(f"# lattice worlds: exact; simulated: {studies} studies a cell, seed {seed}", flush=True)
    for setting in LATTICES:
        for m in LATTICE_CASES:
            cell, alpha = Cell(setting, 2, cases=m), pick_alpha(2, m)
            one, three = lattice_exact(cell, alpha)
            line = (f"{setting} | m={m} | level {100 * (1 - alpha):.4g} % | one pick {100 * one:.2f} % | "
                    f"three search-only picks {100 * three:.2f} %")
            if studies:
                found = rates([cell], Rule(alpha, (1,)), studies, seed, choosers=("search only", "informed"),
                              processes=processes)
                line += "".join(f" | {chooser} {found[(cell, chooser)].text()}"
                                for chooser in ("search only", "informed with (b)", "informed without (b)"))
            print(line, flush=True)


WHOLE_STEP_SEED = 2606
"""The seed of `whole_steps`, fixed (and logged) before any of its results was seen."""
WHOLE_STEP_CELLS = [Cell("lattice -2 to +2", 3, cases=4), Cell("lattice -2 to +2", 2, cases=4),
                    Cell("lattice -1, 0, +1", 3, cases=5), Cell("lattice -2 to +2", 3, cases=5),
                    Cell("lattice -1, 0, +1", 3, cases=6), Cell("lattice -2 to +2", 3, cases=6),
                    Cell("counts 3 to 8, -1, 0, +1", 2, cases=4), Cell("counts 3 to 8, -1, 0, +1", 3, cases=4),
                    Cell("counts 3 to 8, -2 to +2", 2, cases=4), Cell("counts 3 to 8, -2 to +2", 3, cases=4)]
"""Statistician 2's cells of measures in whole steps, where the posterior's normal model read near-ties as 99 %:
three measures on four held-back cases, five and six cases, and whole counts from unequal starts."""


def whole_steps(seed: int = WHOLE_STEP_SEED, studies: int = 10_000, processes: int = 3) -> bool:
    """`--whole-steps`: both choosers on `WHOLE_STEP_CELLS`, each at the level a pick on it is read at, the
    second read for `SECOND_READ`; returns whether every cell holds."""
    from evolvekit.confirm import pick_alpha
    from evolvekit.harness.picks import SECOND_READ

    print(f"# whole steps: seed {seed}, {studies} studies a cell, fixed before any result", flush=True)
    ok = True
    for cell in WHOLE_STEP_CELLS:
        alpha = pick_alpha(cell.measures, cell.cases)
        ok = holds(_measured(f"whole steps @{alpha}", [cell], Rule(alpha, SECOND_READ), studies=studies, seed=seed,
                             processes=processes)) and ok
    print(f"# WHOLE STEPS HOLD: {ok}", flush=True)
    return ok


def power_table() -> None:
    """Step 4: one pick, a true gain of 3 % (log 1.03), runs noisier than cases, 2000 studies, seed 4."""
    for most in (6, 12):
        for m, alpha in POWER_ROWS:
            r = power(Cell("runs noisier than cases", 2, cases=m, most=most, gain=math.log(1.03)), alpha, 2000, 4, processes=4)
            print(f"power m={m} level={100 * (1 - alpha):.4g} % 3->{most}: {r.text()} (2000, seed 4)", flush=True)


def _non_binding(normal: float, C1: tuple[int, ...], studies: int = 10_000, seed: int = 1, processes: int = 4) -> None:
    """Task 5 (3): what binds nothing, printed once for the build log, at the normal level."""
    settings = list(SETTINGS)
    runs = [
        ("(d) extrapolating, m = 4", Rule(normal, C1), [Cell(s, K) for s in settings for K in (2, 3)], ("extrapolating",)),
        ("K = 4 at the normal level", Rule(normal, C1), [Cell(s, 4) for s in settings], ("search only", "informed")),
        ("m = 8", Rule(normal, C1), [Cell(s, K, cases=8) for s in settings for K in (2, 3)], ("search only", "informed")),
        ("first read of 2 runs", Rule(normal, C1), [Cell(s, K, first=2) for s in settings for K in (2, 3)],
         ("search only", "informed")),
        ("second read of 6 runs (the product's allowance)", Rule(normal, C1),
         [Cell(s, K, most=6) for s in settings for K in (2, 3)], ("search only", "informed")),
    ]
    for tag, rule, cells, choosers in runs:
        began = time.time()
        found = rates(cells, rule, studies, seed, choosers=choosers, processes=processes)
        print(table(found, rule, seed, tag), flush=True)
        print(f"# {tag}: {time.time() - began:.0f} s", flush=True)


if __name__ == "__main__":
    import argparse

    from evolvekit.confirm import PICK_ALPHA
    from evolvekit.harness.picks import SECOND_READ

    parser = argparse.ArgumentParser(description="The null simulation of a study's picks (plan v2-1c, Task 5). "
                                     "Without an option: the cells that bind nothing, (3).")
    parser.add_argument("--order", choices=["0", "1", "2"], help="(0) ms per _analyse; (1) the normal level; "
                        "(2) three held-back cases and the strict level, at PICK_ALPHA")
    parser.add_argument("--one-pick", action="store_true", help="one pick, one measure, at 95 %% (seed 7)")
    parser.add_argument("--power", action="store_true", help="the power table (seed 4)")
    parser.add_argument("--across-runs", action="store_true",
                        help=f"picks made in different runs (fresh starting runs, C2) on every binding cell at its "
                             f"level (seed {ACROSS_RUNS_SEED})")
    parser.add_argument("--lattice", action="store_true",
                        help="worlds whose per-case gains can tie (deterministic runs, 2 to 4 held-back cases), "
                             "exactly; with --lattice-studies N also simulated (seed 1303)")
    parser.add_argument("--lattice-studies", type=int, default=0, help="studies a cell of --lattice's simulation")
    parser.add_argument("--whole-steps", action="store_true",
                        help=f"both choosers on measures in whole steps (seed {WHOLE_STEP_SEED}, --studies a cell)")
    parser.add_argument("--processes", type=int, default=4, help="processes of --lattice's simulation (at most 4)")
    parser.add_argument("--studies", type=int, default=10_000, help="studies a cell of (3) and of --across-runs")
    args = parser.parse_args()
    if args.lattice:
        lattice_table(args.lattice_studies, processes=args.processes)
    elif args.whole_steps:
        whole_steps(studies=args.studies, processes=min(args.processes, 4))
    elif args.across_runs:
        across_runs(studies=args.studies)
    elif args.order == "0":
        order_0()
    elif args.order == "1":
        order_1()
    elif args.order == "2":
        order_2(PICK_ALPHA)
    elif args.one_pick:
        one_pick()
    elif args.power:
        power_table()
    else:
        _non_binding(PICK_ALPHA, SECOND_READ, studies=args.studies)
