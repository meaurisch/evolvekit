"""Today's search, pinned: three small searches with one score against their golden.

A change that is not about them (a trade-off between several measures) may not
draw from their random stream, change one of their numbers, write a new key on
their rows or say more in their events. `golden/one_measure_search.json` was made on the commit before
the trade-offs; a change that means to change the search makes it anew:

    python tests/test_search_unchanged.py

Numbers are compared to a relative 1e-9: a logarithm's last bits differ between
machines (a search's settings are written to six digits, so they do not).
"""

from __future__ import annotations

import json
import math
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evolvekit.config import build_config  # noqa: E402
from evolvekit.evaluate import stages  # noqa: E402
from evolvekit.evaluate.process import BoundedRun  # noqa: E402
from evolvekit.events import read_events  # noqa: E402
from evolvekit.search.driver import Driver  # noqa: E402

GOLDEN = Path(__file__).parent / "golden" / "one_measure_search.json"

PASSING = ("created_at", "commit", "tokens_in", "tokens_out", "usd")
"""Keys of a row that say when or on what it ran: they must be there, whatever they say."""

PASSING_EVENT = ("seq", "ts", "session", "pid", "duration_s", "breed_s")

SEARCHES = {
    "one measure": {"objective": "cost", "direction": "minimize"},
    "weights": {"objective": "cost", "direction": "minimize", "weights": {"cost": 1.0, "late": 0.25}},
    "levels": {"levels": [{"kpi": "cost", "direction": "minimize", "tolerance": 0.02, "relative": True},
                          {"kpi": "late", "direction": "minimize"}]},
}


def _solve(stage: str, seed: int, p: dict) -> dict:
    """Two measures that pull against each other, a screen that sees part of the
    cost, and a difference between the two runs that depends on the settings."""
    x, y, n = float(p["x"]), float(p["y"]), int(p["n"])
    cost = 10.0 + (x - 0.3) ** 2 + (0.0 if stage == "screen" else 2.0 * (y - 0.6) ** 2)
    cost += 0.05 * abs(n - 7) + (0.5 if p["mode"] == "a" else 0.0)
    cost += (0.02 if seed else -0.02) * (1.0 + x * y)
    return {"cost": cost, "late": 5.0 + 3.0 * x - 2.0 * y * y + 0.01 * n + 0.015 * seed * (x - y)}


def _run_here(argv, *, stdout_path: Path, stderr_path: Path, **_):
    """The program as a function: the searches' 170 processes take a minute on a busy machine."""
    stage, seed, *flags = argv[1:]
    settings = {flag[2:]: value for flag, value in zip(flags[::2], flags[1::2])}
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stdout_path.write_text(json.dumps(_solve(stage, int(seed), settings)), encoding="utf-8")
    stderr_path.write_text("", encoding="utf-8")
    return BoundedRun(0, False, 0.0)


def _configured_here(candidate_path: Path, timeout: float):
    """The same for the combination's own module."""
    module: dict = {}
    exec(compile(candidate_path.read_text(encoding="utf-8"), "candidate", "exec"), module)
    return module["configure"](), None


def _raw(score: dict) -> dict:
    def stage(name: str, **extra) -> dict:
        return {"id": name, "kind": "command", "kpis_from": "stdout", "timeout": 60, "seeds": 2, **extra,
                "command": f"solver {name} {{seed}} {{params}}"}

    return {
        "problem": {"description": "Tune four settings.", "parameters": {
            "x": {"type": "float", "low": 0.0, "high": 1.0, "default": 0.8},
            "y": {"type": "float", "low": 0.0, "high": 1.0, "default": 0.2},
            "n": {"type": "int", "low": 1, "high": 20, "default": 4},
            "mode": {"type": "choice", "choices": ["a", "b", "c"], "default": "a"},
        }},
        "evaluate": {
            "stages": [{"id": "static", "kind": "builtin-static"},
                       stage("screen", promote={"top_k_per_generation": 2, "adapt": True}),
                       stage("full")],
            "score": score,
        },
        "search": {
            "operators": {"param_lhs": 0.25, "param_local": 0.25, "param_tpe": 0.25, "param_cross": 0.25},
            "children_per_generation": 4, "generations": 4, "seed": 3,
        },
        "stop": {"patience": 20},
    }


def _searched(score: dict, folder: Path, **driver) -> dict:
    """The rows and the finished rounds of one search, in their JSON form, how often
    each type of event was written, and the keys of what the run said it is.
    `driver`: keyword arguments of the `Driver`."""
    run = folder / "run"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(stages, "run_bounded", _run_here)
        patch.setattr(stages, "_resolve_parameters", _configured_here)
        Driver(build_config(_raw(score), base_dir=folder), run_dir=run, log=lambda line: None, **driver).run()
    rows = [json.loads(line) for line in (run / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    events = list(read_events(run))
    rounds = [e for e in events if e.get("type") == "generation_finished"]
    started = next(e for e in events if e.get("type") == "run_started")
    return {
        "row_keys": [list(keys) for keys in sorted({tuple(sorted(row)) for row in rows})],
        "rows": [{k: v for k, v in row.items() if k not in PASSING} for row in rows],
        "rounds": [{k: v for k, v in e.items() if k not in PASSING_EVENT} for e in rounds],
        "events": dict(sorted(Counter(e["type"] for e in events).items())),
        "problem_keys": sorted(started["problem"]),
    }


def _differences(want, got, where: str = "") -> list[str]:
    if isinstance(want, dict) and isinstance(got, dict):
        found = [f"{where}: {key!r} is {'missing' if key in want else 'new'}" for key in sorted({*want} ^ {*got})]
        return found + [d for key in want if key in got for d in _differences(want[key], got[key], f"{where}.{key}")]
    if isinstance(want, list) and isinstance(got, list):
        found = [] if len(want) == len(got) else [f"{where}: {len(got)} entries, not {len(want)}"]
        return found + [d for i, (w, g) in enumerate(zip(want, got)) for d in _differences(w, g, f"{where}[{i}]")]
    if isinstance(want, float) and isinstance(got, float):
        same = math.isclose(want, got, rel_tol=1e-9, abs_tol=1e-12)
    else:
        same = type(want) is type(got) and want == got
    return [] if same else [f"{where}: {got!r}, not {want!r}"]


@pytest.mark.parametrize("name", SEARCHES)
def test_one_measure_search_is_unchanged(name, tmp_path):
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))[name]
    differences = _differences(want, _searched(SEARCHES[name], tmp_path), name)
    assert not differences, "\n".join(differences[:20])


@pytest.mark.parametrize("name", SEARCHES)
def test_one_measure_search_is_unchanged_with_a_mix_for_every_combination(name, tmp_path):
    """`own_mixes` is of a trade-off: a search with one score has no mix to give a combination."""
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))[name]
    differences = _differences(want, _searched(SEARCHES[name], tmp_path, own_mixes=True), name)
    assert not differences, "\n".join(differences[:20])


def test_the_golden_searches_do_what_they_pin():
    """Five rounds, the four operators, a screen that stops children, noise: a
    golden of a search that did nothing would pin nothing."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert list(golden) == list(SEARCHES)
    for name, search in golden.items():
        rows = search["rows"]
        assert len(rows) == 17 and len(search["rounds"]) == 5, name
        assert len({r["operator"] for r in rows[1:]}) == 4, name
        assert any(r["kpi_cv"] for r in rows) and any(not r["competes"] for r in rows), name
        assert any(r["competes"] for r in rows[1:]) and len({r["score"] for r in rows}) > 8, name


def test_a_changed_number_or_key_is_a_difference():
    want = {"rows": [{"score": 1.0, "a": 1}]}
    assert _differences(want, {"rows": [{"score": 1.0 + 1e-12, "a": 1}]}) == []
    assert _differences(want, {"rows": [{"score": 1.0000001, "a": 1}]}) == [".rows[0].score: 1.0000001, not 1.0"]
    assert _differences(want, {"rows": [{"score": 1.0}]}) == [".rows[0]: 'a' is missing"]
    assert _differences(want, {"rows": [{"score": 1.0, "a": 1, "b": 2}]}) == [".rows[0]: 'b' is new"]
    assert _differences(want, {"rows": []}) == [".rows: 0 entries, not 1"]


if __name__ == "__main__":
    made = {}
    for title, rule in SEARCHES.items():
        with tempfile.TemporaryDirectory() as scratch:
            made[title] = _searched(rule, Path(scratch))
    GOLDEN.parent.mkdir(exist_ok=True)
    GOLDEN.write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8", newline="\n")
