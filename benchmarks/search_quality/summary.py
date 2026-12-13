"""What the benchmark's records say: per problem and over all of them, with ranges over the studies.

Every range is a 95 % bootstrap interval over the studies (2000 resamples, a fixed seed): of a mean, or of the mean
difference between two methods on the same studies (the same problem, seed and budget, so the same cases). Over all
problems the studies are resampled within each problem.

    regret        percentage points under the most there is to gain (0 = the known best was found); lower is better
    true          the real gain over today's values, in percent
    claimed       what the search said it gains
    overstated    a study's claim counts as overstated when it is above `OVER` times the truth and more than `SLACK`
                  points above it (a claim of anything over a true loss counts)
"""

from __future__ import annotations

import random
from collections import defaultdict
from math import fsum
from statistics import fmean
from typing import Any, Callable, Iterable

OVER = 1.5
"""The plan's target (Table 4): a claimed gain within 1.5 times the confirmed one."""
SLACK = 0.1
"""Percentage points a claim may be above the truth before it counts as overstated at all."""
RESAMPLES = 2000

Record = dict[str, Any]
BUDGET_ORDER = ("short", "medium", "long")


def _order(key: tuple) -> tuple:
    """Groups in the order of the budgets' sizes, then as they sort."""
    budget = key[0]
    return (BUDGET_ORDER.index(budget) if budget in BUDGET_ORDER else len(BUDGET_ORDER), *key)


def _sorted(groups: dict[tuple, list[Record]]) -> list[tuple[tuple, list[Record]]]:
    return sorted(groups.items(), key=lambda item: _order(item[0]))


def overstated(record: Record) -> bool:
    claimed, true = float(record["claimed"]), float(record["true"])
    return claimed > true + SLACK and claimed > OVER * max(true, 0.0)


def interval(groups: list[list[float]], *, seed: int = 0) -> tuple[float, float, float]:
    """The mean of all values and its 95 % bootstrap interval, resampling within each group."""
    groups = [group for group in groups if group]
    values = [value for group in groups for value in group]
    if not values:
        return (float("nan"),) * 3
    rng = random.Random(seed)
    means = []
    for _ in range(RESAMPLES):
        total = 0.0
        for group in groups:
            # fsum, not sum: the built-in adds floats differently from Python 3.12 on, and a bound can print differently
            total += fsum(rng.choices(group, k=len(group)))
        means.append(total / len(values))
    means.sort()
    return fmean(values), means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]


def _by(records: Iterable[Record], *keys: str) -> dict[tuple, list[Record]]:
    out: dict[tuple, list[Record]] = defaultdict(list)
    for record in records:
        out[tuple(record[key] for key in keys)].append(record)
    return out


def method_rows(records: list[Record]) -> list[dict[str, Any]]:
    """One row per budget, arm, problem (and `all`) and method."""
    rows = []
    for (budget, arm), part in _sorted(_by(records, "budget", "arm")):
        problems = sorted({record["problem"] for record in part})
        for problem in [*problems, "all"]:
            chosen = [r for r in part if problem == "all" or r["problem"] == problem]
            for (method,), mine in sorted(_by(chosen, "method").items()):
                groups = list(_by(mine, "problem").values())

                def of(key: str | Callable[[Record], float]) -> tuple[float, float, float]:
                    read = key if callable(key) else (lambda record: float(record[key]))
                    return interval([[read(r) for r in group] for group in groups])

                true, claimed = fmean(r["true"] for r in mine), fmean(r["claimed"] for r in mine)
                rows.append({
                    "budget": budget, "arm": arm, "problem": problem, "method": method, "studies": len(mine),
                    "regret": of("regret"), "true": of("true"), "claimed": claimed,
                    "claimed_over_true": claimed / true if true > 0.05 else None,
                    "overstated": fmean(1.0 if overstated(r) else 0.0 for r in mine),
                    "above_truth": fmean(1.0 if r["claimed"] > r["true"] + SLACK else 0.0 for r in mine),
                    "worse_than_today": fmean(1.0 if r["true"] < -0.05 else 0.0 for r in mine),
                    "runs": fmean(r["runs"] for r in mine), "combinations": fmean(r["combinations"] for r in mine),
                })
    return rows


def paired_rows(records: list[Record], ours: str = "evolvekit") -> list[dict[str, Any]]:
    """evolvekit against each other method on the same studies: the mean difference in regret (below 0: evolvekit is
    nearer the best), its range, and in how many studies each was nearer by more than 0.05 points."""
    rows = []
    for (budget, arm), part in _sorted(_by(records, "budget", "arm")):
        problems = sorted({record["problem"] for record in part})
        mine = {(r["problem"], r["seed"]): r for r in part if r["method"] == ours}
        for other in sorted({r["method"] for r in part} - {ours}):
            theirs = {(r["problem"], r["seed"]): r for r in part if r["method"] == other}
            for problem in [*problems, "all"]:
                groups = []
                for name in problems if problem == "all" else [problem]:
                    groups.append([mine[key]["regret"] - theirs[key]["regret"] for key in sorted(mine)
                                   if key[0] == name and key in theirs])
                diffs = [value for group in groups for value in group]
                if not diffs:
                    continue
                rows.append({"budget": budget, "arm": arm, "problem": problem, "against": other, "studies": len(diffs),
                             "difference": interval(groups), "nearer": sum(1 for d in diffs if d < -0.05),
                             "further": sum(1 for d in diffs if d > 0.05)})
    return rows


def check_rows(records: list[Record]) -> list[dict[str, Any]]:
    """evolvekit's final check, per budget and problem: what it answered, and what was true when it did."""
    rows = []
    shipped = [r for r in records if r["method"] == "evolvekit" and r["arm"] == "shipped"]
    for (budget,), part in _sorted(_by(shipped, "budget")):
        problems = sorted({record["problem"] for record in part})
        for problem in [*problems, "all"]:
            mine = [r for r in part if problem == "all" or r["problem"] == problem]
            checked = [r for r in mine if r.get("decision")]
            use = [r for r in checked if r["decision"] == "use"]
            real = [r for r in mine if r["true"] > 0.05]
            rows.append({
                "budget": budget, "problem": problem, "studies": len(mine),
                "use": len(use), "keep": sum(1 for r in checked if r["decision"] == "keep"),
                "worse": sum(1 for r in checked if r["decision"] == "worse"), "not_moved": len(mine) - len(checked),
                "use_without_gain": sum(1 for r in use if r["true"] <= 0.0),
                "real_gains": len(real), "real_gains_use": sum(1 for r in real if r.get("decision") == "use"),
                "claimed": fmean(r["claimed"] for r in checked) if checked else None,
                "checked": fmean(r["checked"] for r in checked) if checked else None,
                "true": fmean(r["true"] for r in checked) if checked else None,
                "early_stops": sum(1 for r in mine if str(r["stop"]).startswith("converged")),
                "rounds": fmean(r["rounds"] for r in mine),
            })
    return rows


def early_stop_rows(records: list[Record]) -> list[dict[str, Any]]:
    """What ending early costs evolvekit's search: its regret as shipped minus its regret with the early stop left
    out, on the same studies (above 0: the early stop cost that much), and the runs each used."""
    rows = []
    ours = [r for r in records if r["method"] == "evolvekit"]
    for (budget,), part in _sorted(_by(ours, "budget")):
        problems = sorted({record["problem"] for record in part})
        shipped = {(r["problem"], r["seed"]): r for r in part if r["arm"] == "shipped"}
        full = {(r["problem"], r["seed"]): r for r in part if r["arm"] == "full"}
        for problem in [*problems, "all"]:
            names = problems if problem == "all" else [problem]
            keys = [key for key in sorted(shipped) if key[0] in names and key in full]
            if not keys:
                continue
            groups = [[shipped[key]["regret"] - full[key]["regret"] for key in keys if key[0] == name] for name in names]
            rows.append({
                "budget": budget, "problem": problem, "studies": len(keys),
                "early_stops": sum(1 for key in keys if str(shipped[key]["stop"]).startswith("converged")),
                "shipped": fmean(shipped[key]["regret"] for key in keys), "full": fmean(full[key]["regret"] for key in keys),
                "cost": interval(groups),
                "runs_shipped": fmean(shipped[key]["runs"] for key in keys), "runs_full": fmean(full[key]["runs"] for key in keys),
            })
    return rows


def operator_rows(records: list[Record]) -> list[dict[str, Any]]:
    """Which operator proposed evolvekit's final combination, per budget and arm, over all problems."""
    rows = []
    ours = [r for r in records if r["method"] == "evolvekit"]
    for (budget, arm), part in _sorted(_by(ours, "budget", "arm")):
        counts: dict[str, int] = defaultdict(int)
        for record in part:
            counts[str(record.get("best_operator"))] += 1
        rows.append({"budget": budget, "arm": arm, "studies": len(part), **dict(sorted(counts.items()))})
    return rows


def summarise(records: list[Record]) -> dict[str, Any]:
    return {"methods": method_rows(records), "paired": paired_rows(records), "check": check_rows(records),
            "early_stop": early_stop_rows(records), "operators": operator_rows(records)}


# ---------------------------------------------------------------------------
# as text
# ---------------------------------------------------------------------------


def _range(triple: tuple[float, float, float], digits: int = 2) -> str:
    mean, low, high = triple
    return f"{mean:.{digits}f} ({low:.{digits}f} to {high:.{digits}f})"


def _share(value: float) -> str:
    return f"{100 * value:.0f} %"


def table(header: list[str], lines: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(line) + " |" for line in lines]
    return "\n".join(out)


def methods_table(summary: dict[str, Any], budget: str, arm: str) -> str:
    rows = [r for r in summary["methods"] if r["budget"] == budget and r["arm"] == arm]
    lines = []
    for row in rows:
        ratio = "n/a" if row["claimed_over_true"] is None else f"{row['claimed_over_true']:.2f}"
        lines.append([row["problem"], row["method"], str(row["studies"]), _range(row["regret"]), _range(row["true"]),
                      f"{row['claimed']:.2f}", ratio, _share(row["overstated"]), _share(row["worse_than_today"]),
                      f"{row['combinations']:.0f}"])
    return table(["Problem", "Method", "Studies", "Short of the best (points)", "True gain (%)", "Claimed (%)",
                  "Claimed / true", "Overstated", "Worse than today", "Combinations"], lines)


def paired_table(summary: dict[str, Any], budget: str, arm: str) -> str:
    rows = [r for r in summary["paired"] if r["budget"] == budget and r["arm"] == arm]
    lines = [[row["problem"], row["against"], str(row["studies"]), _range(row["difference"]), str(row["nearer"]),
              str(row["further"])] for row in rows]
    return table(["Problem", "Against", "Studies", "evolvekit's regret minus theirs (points)", "evolvekit nearer",
                  "evolvekit further"], lines)


def check_table(summary: dict[str, Any]) -> str:
    def number(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.2f}"

    lines = [[row["budget"], row["problem"], str(row["studies"]), str(row["use"]), str(row["keep"]), str(row["worse"]),
              str(row["not_moved"]), str(row["use_without_gain"]), f"{row['real_gains_use']} of {row['real_gains']}",
              number(row["claimed"]), number(row["checked"]), number(row["true"]), str(row["early_stops"])]
             for row in summary["check"]]
    return table(["Budget", "Problem", "Studies", "use", "keep", "worse", "Stayed on today's", "use without a gain",
                  "Real gains that got use", "Search claimed (%)", "Check measured (%)", "True (%)", "Ended early"], lines)


def early_stop_table(summary: dict[str, Any]) -> str:
    lines = [[row["budget"], row["problem"], str(row["studies"]), str(row["early_stops"]), f"{row['shipped']:.2f}",
              f"{row['full']:.2f}", _range(row["cost"]), f"{row['runs_shipped']:.0f}", f"{row['runs_full']:.0f}"]
             for row in summary["early_stop"]]
    return table(["Budget", "Problem", "Studies", "Ended early", "Short of the best, as shipped", "Without the early stop",
                  "What ending early cost (points)", "Runs, as shipped", "Runs without"], lines)


def text(summary: dict[str, Any]) -> str:
    parts = []
    pairs = sorted({(r["budget"], r["arm"]) for r in summary["methods"]}, key=_order)
    for budget, arm in pairs:
        parts += [f"## {budget} budget, {arm} arm", "", methods_table(summary, budget, arm), "",
                  paired_table(summary, budget, arm), ""]
    parts += ["## evolvekit's final check", "", check_table(summary), "", "## What ending early costs evolvekit's search", "",
              early_stop_table(summary), "", "## Which operator proposed the final combination", ""]
    names = sorted({key for row in summary["operators"] for key in row} - {"budget", "arm", "studies"})
    parts.append(table(["Budget", "Arm", "Studies", *names],
                       [[row["budget"], row["arm"], str(row["studies"]), *[str(row.get(name, 0)) for name in names]]
                        for row in summary["operators"]]))
    return "\n".join(parts) + "\n"
