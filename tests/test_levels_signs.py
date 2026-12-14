"""Levels read zero spread by signs, as the one-measure check does: gains that are all the same say
little of so few held-back cases, and a range of zero width is no range."""
from __future__ import annotations

import math

import pytest

from evolvekit.confirm import BASELINE, Comparison, _analyse, render_markdown


def _compare(base: float, mine: float, cases: int, *, tolerance: float | None = None):
    """A one-level goal (the last level has no tolerance) on `cases` held-back cases, every one moving the same."""
    levels = [{"kpi": "late", "direction": "minimize", "tolerance": tolerance, "relative": False}]
    comparison = Comparison(label="x", objective="late", direction="minimize", stage="full", seeds=[0],
                            instances=[f"i{i}" for i in range(cases)], baseline_id="seed", candidates=["c"], levels=levels)
    for i in range(cases):
        comparison.runs.append({"configuration": BASELINE, "instance": f"i{i}", "seed": 0, "ok": True,
                                "kpis": {"late": base}})
        comparison.runs.append({"configuration": "c", "instance": f"i{i}", "seed": 0, "ok": True, "kpis": {"late": mine}})
    _analyse(comparison)
    return comparison


def _row(comparison: Comparison) -> dict:
    return comparison.per_candidate["c"]["levels"]["levels"][0]


def test_two_cases_each_one_unit_better_are_not_a_use():
    comparison = _compare(1.0, 0.0, 2)  # a baseline of 1 and a candidate of 0: read in the measure's own units
    row = _row(comparison)
    assert row["unit"] != "percent"
    assert row["chance"] == 0.75 and row["tied"] is True and row["range90"] is None
    assert comparison.per_candidate["c"]["levels"]["decision"] == "keep"
    assert "read by the signs of its 2 held-back cases" in comparison.per_candidate["c"]["levels"]["verdict"]


def test_three_cases_each_5_percent_better_are_not_a_use():
    comparison = _compare(100.0, 95.0, 3)
    row = _row(comparison)
    assert row["unit"] == "percent"
    assert row["chance"] == pytest.approx(0.875) and row["tied"] is True and row["range90"] is None
    assert comparison.per_candidate["c"]["levels"]["decision"] == "keep"
    assert "read by the signs of its 3 held-back cases" in comparison.per_candidate["c"]["levels"]["verdict"]


def test_five_cases_each_better_are_a_use_and_five_worse_are_worse():
    use = _compare(100.0, 95.0, 5).per_candidate["c"]["levels"]
    assert use["decision"] == "use" and use["levels"][0]["chance"] == pytest.approx(1 - 1 / 32)
    assert _compare(1.0, 0.0, 5).per_candidate["c"]["levels"]["decision"] == "use"
    assert _compare(95.0, 100.0, 5).per_candidate["c"]["levels"]["decision"] == "worse"


def test_a_level_with_spread_is_read_as_before():
    row = _row(_compare(100.0, 95.0, 1))  # one case: no chance
    assert row["tied"] is False
    levels = [{"kpi": "cost", "direction": "minimize", "tolerance": None, "relative": False}]
    comparison = Comparison(label="x", objective="cost", direction="minimize", stage="full", seeds=[0],
                            instances=[f"i{i}" for i in range(4)], baseline_id="seed", candidates=["c"], levels=levels)
    for i in range(4):
        comparison.runs.append({"configuration": BASELINE, "instance": f"i{i}", "seed": 0, "ok": True, "kpis": {"cost": 100.0}})
        comparison.runs.append({"configuration": "c", "instance": f"i{i}", "seed": 0, "ok": True,
                                "kpis": {"cost": 100 * math.exp(-0.05 - 0.002 * i)}})
    _analyse(comparison)
    row = comparison.per_candidate["c"]["levels"]["levels"][0]
    assert row["tied"] is False and row["range90"] is not None and row["chance"] > 0.99


def test_the_report_of_a_tied_level_says_the_signs_and_gives_no_range():
    text = render_markdown(_compare(100.0, 95.0, 3))
    assert "The same on every held-back case: 5.0 % better, read by the signs of its 3 held-back cases" in text
    assert "between 5.0 % and 5.0 %" not in text
