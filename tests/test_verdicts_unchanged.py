"""Today's verdicts, pinned: comparisons of every kind against their golden.

A change that is not about them (a pick among several measures) may not move
one of their numbers, write a new key in their results or say a word more.
`golden/verdicts.json` was made on the commit before the picks; a change that
means to change a verdict makes it anew:

    python tests/test_verdicts_unchanged.py

Every comparison is made of seeded runs by the real `_analyse` (and
`apply_holm`). Words and keys are compared exactly, numbers to a relative
1e-9: a logarithm's last bits differ between machines.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evolvekit.app.verdict import _final_words  # noqa: E402
from evolvekit.confirm import (  # noqa: E402
    BASELINE, LEGACY_RULE_WORDS, RULE_WORDS, Comparison, _analyse, _pct_summary, apply_holm, decision_of,
    paired_summary, render_markdown, runs_can_help)

GOLDEN = Path(__file__).parent / "golden" / "verdicts.json"
SEED = 20261130
RUNS = 3

ALL_RUNS = [(case, run) for case in range(4) for run in range(RUNS)]

GAIN = (0.030, 0.022, 0.035, 0.026)
MIXED = (0.030, -0.012, 0.021, -0.015)
LOSS = tuple(-g for g in GAIN)

ONE_MEASURE = {
    "use": {"gains": GAIN},
    "keep": {"gains": MIXED},
    "worse": {"gains": LOSS},
    "single": {"gains": (0.030,)},
    "none": {"gains": GAIN, "c_fails": [(i, s) for i in range(4) for s in range(RUNS)]},
    "identical": {"gains": (0.0,) * 4, "noise": 0.0},
    # Every case 25 % better, to the last bits: zero spread is read by the signs (question B), 93.75 %, keep.
    "the same gain on every case": {"gains": (math.log(1.25),) * 4, "noise": 0.0},
    "failed more": {"gains": GAIN, "c_fails": [(i, 2) for i in range(4)]},
    "a value of 0": {"gains": GAIN, "zero": [(0, 0)]},
    "a pair both failed": {"gains": GAIN, "c_fails": [(1, 1)], "start_fails": [(1, 1)]},
    "one shared pair on four cases": {"gains": GAIN, "c_fails": ALL_RUNS[1:]},
}

LEVELS = [
    {"kpi": "cost", "direction": "minimize", "tolerance": 0.02, "relative": True},
    {"kpi": "late", "direction": "minimize", "tolerance": 0.5, "relative": False},
    {"kpi": "rate", "direction": "maximize", "tolerance": None, "relative": False},
]
EQUAL = (0.003, -0.002, 0.001, -0.001)
THREE_LEVELS = {
    "first decides": {"cost": (0.080, 0.065, 0.090, 0.072), "late": MIXED, "rate": LOSS},
    "second decides": {"cost": EQUAL, "late": (0.25, 0.22, 0.28, 0.24), "rate": LOSS},
    "undecided": {"cost": (0.060, -0.030, 0.045, -0.010), "late": GAIN, "rate": GAIN},
    "absolute unit": {"cost": EQUAL, "late": None, "rate": GAIN},
}
LEVELS_WITH_GAPS = {
    # On "first decides" unless gains are given: the failed run must turn a use the last level would say.
    "failed more": {"gains": {"cost": EQUAL, "late": EQUAL, "rate": GAIN}, "c_fails": [(0, 2)]},
    "the start failed": {"start_fails": [(0, 2), (2, 1)]},
    "one case": {"cases": 1},
    "one shared pair": {"cases": 1, "c_fails": [(0, 1), (0, 2)]},
    "one shared pair on four cases": {"c_fails": ALL_RUNS[1:]},
    "no pair": {"c_fails": ALL_RUNS},
}

CLEAR, CLOSE, OPEN = GAIN, (0.030, 0.010, 0.002, 0.020), MIXED
"""A family's members: a use that Holm passes, a use it does not, a keep."""
LEGACY = {"legacy use": (0.020, 0.006, -0.002, 0.012), "legacy keep": MIXED, "legacy worse": (-0.020, -0.006, 0.002, -0.012)}


def _comparison(candidates, cases: int, *, objective: str = "cost", direction: str = "minimize", levels=()) -> Comparison:
    return Comparison(label="final", objective=objective, direction=direction, stage="full",
                      seeds=list(range(100, 100 + RUNS)), instances=[f"case-{i}" for i in range(cases)],
                      baseline_id="g000-c0001", candidates=list(candidates), levels=[dict(level) for level in levels])


def _record(comparison: Comparison, who: str, case: int, run: int, kpis: dict | None) -> None:
    comparison.runs.append({"configuration": who, "instance": f"case-{case}", "seed": 100 + run,
                            "ok": kpis is not None, "kpis": kpis or {}})


def _one_measure(candidates: dict, *, direction: str = "minimize", noise: float = 0.002, c_fails=(), start_fails=(),
                 zero=()) -> Comparison:
    """A comparison by one measure, not analysed: each candidate's gains per case on the log scale, with a run's noise."""
    rng, sign = random.Random(SEED), -1.0 if direction == "minimize" else 1.0
    objective = "cost" if direction == "minimize" else "rate"
    cases = len(next(iter(candidates.values())))
    comparison = _comparison(candidates, cases, objective=objective, direction=direction)
    for case in range(cases):
        for run in range(RUNS):
            start = round(100.0 * (1 + case) * math.exp(rng.gauss(0.0, noise)), 4)
            _record(comparison, BASELINE, case, run, None if (case, run) in start_fails else
                    {objective: 0.0 if (case, run) in zero else start})
            for cid, gains in candidates.items():
                mine = round(start * math.exp(sign * (gains[case] + rng.gauss(0.0, noise))), 4)
                _record(comparison, cid, case, run, None if (case, run) in c_fails else {objective: mine})
    return comparison


def _by_levels(candidates: dict, *, cases: int = 4, c_fails=(), start_fails=()) -> Comparison:
    """The same by `LEVELS`; "late" of None is a whole number that falls to 0."""
    rng = random.Random(SEED)
    comparison = _comparison(candidates, cases, levels=LEVELS)
    for case in range(cases):
        for run in range(RUNS):
            start = {"cost": round(100.0 * (1 + case) * math.exp(rng.gauss(0.0, 0.002)), 4),
                     "late": float(4 + case), "rate": round(50.0 * math.exp(rng.gauss(0.0, 0.002)), 4)}
            _record(comparison, BASELINE, case, run, None if (case, run) in start_fails else start)
            for cid, gains in candidates.items():
                mine = {}
                for kpi, sign in (("cost", -1.0), ("late", -1.0), ("rate", 1.0)):
                    moved = rng.gauss(0.0, 0.002)
                    mine[kpi] = (float(rng.choice((0, 1))) if gains[kpi] is None else
                                 round(start[kpi] * math.exp(sign * (gains[kpi][case] + moved)), 4))
                _record(comparison, cid, case, run, None if (case, run) in c_fails else mine)
    return comparison


def _analysed(comparison: Comparison, family: str | None = None) -> Comparison:
    _analyse(comparison)
    if family:
        apply_holm(comparison.per_candidate, what=family)
    return comparison


def _legacy(gains) -> Comparison:
    """A comparison as it was written before A1: a t interval and a Wilcoxon test, no posterior."""
    comparison = _analysed(_one_measure({"c": gains}, noise=0.001))
    result = comparison.per_candidate["c"]
    result["summary"] = _pct_summary(paired_summary(result["log_gains"]), comparison.direction)
    result["finished_only"] = dict(result["summary"])
    result.pop("identical")
    return comparison


def comparisons() -> dict[str, Comparison]:
    made = {}
    for name, given in ONE_MEASURE.items():
        rest = {k: v for k, v in given.items() if k != "gains"}
        for direction in ("minimize", "maximize"):
            made[f"{name}, {direction}"] = _analysed(_one_measure({"c": given["gains"]}, direction=direction, **rest))
    for name, gains in THREE_LEVELS.items():
        made[f"levels: {name}"] = _analysed(_by_levels({"c": gains}))
    for name, given in LEVELS_WITH_GAPS.items():
        rest = {k: v for k, v in given.items() if k != "gains"}
        made[f"levels: {name}"] = _analysed(_by_levels({"c": given.get("gains", THREE_LEVELS["first decides"])}, **rest))
    three = {"one": CLEAR, "two": CLOSE, "three": OPEN}
    for what in ("branches", "kinds of case"):
        made[f"three {what}"] = _analysed(_one_measure(three, noise=0.001), what)
    made["three branches by levels"] = _analysed(_by_levels(
        {"one": THREE_LEVELS["first decides"], "two": {"cost": EQUAL, "late": EQUAL, "rate": CLOSE},
         "three": THREE_LEVELS["undecided"]}), "branches")
    made.update({name: _legacy(gains) for name, gains in LEGACY.items()})
    return made


def said(comparison: Comparison) -> dict:
    """What a comparison says, to the file, to the engineer and to the planner, in its JSON form."""
    document = comparison.to_json()
    goal = {"kpi": comparison.objective, "says": "the total", "label": "The total",
            "direction": "lower" if comparison.direction == "minimize" else "higher"}
    out = {"comparison": document, "markdown": render_markdown(comparison), "candidates": {}}
    for cid, result in comparison.per_candidate.items():
        decision = decision_of(result)
        job = {"final": {"candidate": cid, "decision": decision}}
        out["candidates"][cid] = {
            "decision_of": decision, "runs_can_help": runs_can_help(result),
            "words": _final_words(job, document, goal, "settings", "width 8"),
        }
    return json.loads(json.dumps(out))


def _differences(want, got, where: str = "") -> list[str]:
    if isinstance(want, dict) and isinstance(got, dict):
        found = [f"{where}: {key!r} is {'missing' if key in want else 'new'}" for key in sorted({*want} ^ {*got})]
        return found + [d for key in want if key in got for d in _differences(want[key], got[key], f"{where}.{key}")]
    if isinstance(want, list) and isinstance(got, list):
        found = [] if len(want) == len(got) else [f"{where}: {len(got)} entries, not {len(want)}"]
        return found + [d for i, (w, g) in enumerate(zip(want, got)) for d in _differences(w, g, f"{where}[{i}]")]
    if isinstance(want, float) and isinstance(got, float):
        same = math.isclose(want, got, rel_tol=1e-9)
    else:
        same = type(want) is type(got) and want == got
    return [] if same else [f"{where}: {got!r}, not {want!r}"]


@pytest.fixture(scope="module")
def made() -> dict[str, Comparison]:
    return comparisons()


@pytest.fixture(scope="module")
def golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_every_verdict_is_unchanged(made, golden):
    assert list(made) == list(golden)
    differences = [d for name, comparison in made.items() for d in _differences(golden[name], said(comparison), name)]
    assert not differences, "\n".join(differences[:20])


def test_the_golden_verdicts_are_the_ones_they_are_named(golden):
    """A golden in which everything reads keep would pin nothing."""
    expected = {"use": "use", "keep": "keep", "worse": "worse", "single": "single", "none": "none", "identical": "keep",
                "failed more": "keep", "a value of 0": "use", "a pair both failed": "use",
                "one shared pair on four cases": "worse"}
    for name, decision in expected.items():
        for direction in ("minimize", "maximize"):
            assert golden[f"{name}, {direction}"]["candidates"]["c"]["decision_of"] == decision, name
    for direction in ("minimize", "maximize"):
        def result(name):
            return golden[f"{name}, {direction}"]["comparison"]["per_candidate"]["c"]

        assert result("identical")["identical"] is True and result("failed more")["candidate_failed_pairs"] == 4
        assert result("a value of 0")["nonpositive_pairs"] == 1 and result("a pair both failed")["both_failed_pairs"] == 1
    level = {name: golden[f"levels: {name}"]["comparison"]["per_candidate"]["c"]["levels"] for name in THREE_LEVELS}
    assert {name: (v["deciding"], v["decision"]) for name, v in level.items()} == {
        "first decides": (1, "use"), "second decides": (2, "use"), "undecided": (1, "keep"), "absolute unit": (2, "use")}
    assert level["absolute unit"]["levels"][1]["unit"] == "absolute" and level["undecided"]["levels"][0]["state"] == "undecided"
    gaps = {name: golden[f"levels: {name}"]["comparison"]["per_candidate"]["c"] for name in LEVELS_WITH_GAPS}
    assert {name: (r["levels"]["deciding"], r["levels"]["decision"], r["candidate_failed_pairs"], r["baseline_failed_pairs"])
            for name, r in gaps.items()} == {
        "failed more": (3, "keep", 1, 0), "the start failed": (1, "use", 0, 2), "one case": (1, "keep", 0, 0),
        "one shared pair": (1, "keep", 2, 0), "one shared pair on four cases": (1, "worse", 11, 0),
        "no pair": (None, "keep", 12, 0)}
    demoted = gaps["failed more"]["levels"]
    assert demoted["levels"][2]["clear"] is True and demoted["levels"][2]["chance"] >= 0.95, "a use but for its failed run"
    assert gaps["one case"]["levels"]["levels"][0]["n"] == 1 and gaps["no pair"]["levels"]["levels"][0]["state"] == "unknown"
    for name, what in (("three branches", "branches"), ("three kinds of case", "kinds of case"),
                       ("three branches by levels", "branches")):
        family = golden[name]["comparison"]["per_candidate"]
        assert [family[c]["holm"] for c in ("one", "two", "three")] == [
            {"k": 3, "what": what, "own": "use", "passed": True}, {"k": 3, "what": what, "own": "use", "passed": False},
            {"k": 3, "what": what, "own": "keep", "passed": False}], name
        assert [golden[name]["candidates"][c]["decision_of"] for c in ("one", "two", "three")] == ["use", "keep", "keep"]
    for name in LEGACY:
        entry = golden[name]
        assert entry["candidates"]["c"]["decision_of"] == name.split()[1], name
        assert entry["candidates"]["c"]["words"]["rule"] == LEGACY_RULE_WORDS, name
        assert LEGACY_RULE_WORDS in entry["markdown"] and RULE_WORDS not in entry["markdown"], name
    assert 0.9 <= golden["legacy use"]["comparison"]["per_candidate"]["c"]["summary"]["chance"] < 0.95, \
        "a use only by the rule it was decided by"


def test_a_changed_number_word_or_key_is_a_difference():
    want = {"chance": 0.95, "line": "Not proven", "k": 3}
    assert _differences(want, {**want, "chance": 0.95 * (1 + 1e-12)}) == []
    assert _differences(want, {**want, "chance": 0.95 * (1 + 1e-8)}) and _differences(want, {**want, "line": "Not proven."})
    assert _differences(want, {**want, "k": 3.0}) == [".k: 3.0, not 3"]
    assert _differences(want, {**want, "level": 0.95}) == [": 'level' is new"]
    assert _differences(want, {"chance": 0.95, "k": 3}) == [": 'line' is missing"]


if __name__ == "__main__":
    GOLDEN.parent.mkdir(exist_ok=True)
    GOLDEN.write_text(json.dumps({name: said(c) for name, c in comparisons().items()}, indent=1) + "\n",
                      encoding="utf-8", newline="\n")
