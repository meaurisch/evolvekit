"""`evolvekit study rerank`: a finished run read again under another goal (`evolvekit/harness/rerank.py`).

One toy study runs once; every test reads a copy of it."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import sys
from pathlib import Path
from statistics import fmean

import pytest
import yaml

from evolvekit.cli import main
from evolvekit.evaluate import tradeoff
from evolvekit.evaluate.balance import BalanceBook
from evolvekit.evaluate.noise import Noise
from evolvekit.evaluate.tradeoff import Goal, Level, Measure, Row, Start
from evolvekit.harness import HarnessError
from evolvekit.harness.execute import read_job, run_study
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.rerank import parse_goal, pool, rerank
from evolvekit.harness.study import Guardrail, load_study, save_study
from harness_toy import MANIFEST, TEMPLATES, write_toy_harness

SLUG, RUN = "toy-depot", "r1"
TOTAL = Measure("total", "lower", "Total", "", True)
PICKED = Measure("picked_count", "higher", "Items picked")
MOVED = Measure("value_moved", "lower", "Value moved")
RULES = {m.kpi: m for m in (TOTAL, PICKED, MOVED)}

ONE = {"goal": {"measures": [{"kpi": "picked_count", "direction": "higher"}]}}
TWO = {"goal": {"measures": [{"kpi": "total", "direction": "lower"}, {"kpi": "picked_count", "direction": "higher"}]}}
BALANCE = {"goal": {**TWO["goal"], "balance": {"total": 1, "picked_count": 3}}}
THREE = {"goal": {"measures": [*TWO["goal"]["measures"], {"kpi": "value_moved", "direction": "lower"}]}}
LEVELS = {"goal": {"levels": [{"kpi": "picked_count", "direction": "higher", "equal_within": 0.6},
                              {"kpi": "total", "direction": "lower"}]}}
GOALS = {"one": ONE, "two": TWO, "balance": BALANCE, "three": THREE, "levels": LEVELS}


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    """A library home with one finished toy study: the more items it picks, the higher the total, so the two
    trade. A limit on the total keeps some combinations out; one run per case, and no time in the numbers."""
    base = tmp_path_factory.mktemp("rerank")
    manifest = {**MANIFEST, "time_limit": {"accepts": False, "default_s": 30, "min_s": 1}}
    toy = write_toy_harness(base / "toy", manifest=manifest,
                            templates={"tune": {**TEMPLATES["tune"], "guardrails": [{"kpi": "total", "max": 32}]}})
    runner = (toy / "runner.py").read_text(encoding="utf-8")
    assert '* settings["factor"]\n' in runner
    (toy / "runner.py").write_text(
        runner.replace('* settings["factor"]\n', '* settings["factor"] + 3 * len(picked)\n'), encoding="utf-8")
    sdk = (toy / "evk_harness.py").read_text(encoding="utf-8")
    assert "round(solve_s, 3)" in sdk
    (toy / "evk_harness.py").write_text(sdk.replace("round(solve_s, 3)", "0.0"), encoding="utf-8")
    home = base / "home"
    assert main(["study", "new", "Toy depot", "--harness", str(toy), "--template", "tune", "--home", str(home)]) == 0
    folder = home / "studies" / SLUG
    for sample in sorted((toy / "samples").glob("*.json")):
        shutil.copy(sample, folder / "cases" / sample.name)
    study = load_study(folder)
    study.application_path = sys.executable
    study.limits.time_per_case_s, study.limits.runs_per_case = 30, 1
    study.training, study.test = ["cases/s0.json", "cases/s1.json"], ["cases/s2.json"]
    study.budget.hours = 0.5
    study.plan = {"auto": False, "children": 5, "generations": 3}
    save_study(study, folder)
    job = run_study(folder, RUN, log=lambda _m: None)
    assert job["phase"] == "done", job
    return home


@pytest.fixture
def home(ran, tmp_path):
    target = tmp_path / "home"
    shutil.copytree(ran, target)
    return target


def _run_dir(home: Path) -> Path:
    return home / "studies" / SLUG / "runs" / RUN


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _rows(home: Path) -> list[dict]:
    return _lines(_run_dir(home) / "runs.jsonl")


def _rewrite(home: Path, change, name: str = "runs.jsonl") -> None:
    path = _run_dir(home) / name
    rows = [row for row in (change(dict(row)) for row in _lines(path)) if row is not None]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8", newline="\n")


def _goal(home: Path, raw, name: str = "goal.yaml") -> Path:
    path = home.parent / name
    path.write_text(raw if isinstance(raw, str) else yaml.safe_dump(raw), encoding="utf-8")
    return path


def _cli(home: Path, goal: Path, *extra: str) -> int:
    return main(["study", "rerank", SLUG, "--goal", str(goal), "--home", str(home), *extra])


def _document(home: Path, raw, capsys, name: str = "goal.yaml") -> dict:
    path = _goal(home, raw, name)
    capsys.readouterr()
    code = _cli(home, path, "--json")
    out, err = capsys.readouterr()
    assert code == 0, err
    return json.loads(out, parse_constant=lambda word: pytest.fail(f"{word} in the document"))


def _full(row: dict) -> bool:
    twin = row["behaviour_twin_id"] is not None
    return ("full" in row["stages_reached"] and (not row["rejected"] or twin) and not row["last_failure"]
            and not row["raced_out"])


def _tried(rows: list[dict]) -> list[dict]:
    return [r for r in rows if not r["rejected"] or r["behaviour_twin_id"]]


def _own_pool(home: Path, *, limits=None) -> tuple[list[Row], Start, dict, dict]:
    """The pool as a reader of the files alone builds it."""
    rows = []
    for r in _tried(_rows(home)):
        kpis = {k: r["kpis"][k] for k in RULES if k in r["kpis"]}
        shown = {**kpis, **({"total": r["kpis"]["total_raw"]} if "total_raw" in r["kpis"] else {})}
        broke = "broke" if r["gated"] or r["kpis"].get("guardrail_violation", 0) > 0 else None
        if limits is not None:
            broke = "broke" if r["id"] in limits else None
        rows.append(Row(r["id"], r["generation"], r["params"], kpis, shown, _full(r), broke, 1))
    first = [r for r in _rows(home) if r["operator"] == "human-seed"][-1]
    start = Start(first["id"], {k: first["kpis"][k] for k in RULES})
    noise = Noise.load(_run_dir(home) / "work" / "noise.json")
    found = tradeoff.measure_noise(list(RULES.values()), start, sd=lambda k: noise.sd("full", k),
                                   df=lambda k: noise.df("full", k))
    per_case: dict[str, dict[str, list[float]]] = {}
    for e in _lines(_run_dir(home) / "events.jsonl"):
        if e["type"] == "eval_finished" and e["candidate_id"] == start.id and e["ok"]:
            for k in RULES:
                per_case.setdefault(k, {}).setdefault(e["instance"], []).append(e["kpis"][k])
    return rows, start, found, {k: [fmean(by[case]) for case in ("s0", "s1")] for k, by in per_case.items()}


def _own_goal(raw: dict) -> Goal:
    spec = raw["goal"]
    if "levels" in spec:
        levels = (Level("picked_count", "higher", (0.6, False)), Level("total", "lower"))
        return Goal((PICKED, TOTAL), levels)
    return Goal(tuple(RULES[m["kpi"]] for m in spec["measures"]), balance=spec.get("balance"))


# -- the ranking ------------------------------------------------------------------------


def test_the_toy_study_has_what_the_tests_below_read(ran):
    rows = _rows(ran)
    assert any(r["gated"] for r in rows) and any(_full(r) and not r["gated"] for r in rows)
    assert len({r["kpis"]["picked_count"] for r in rows if _full(r)}) >= 3
    assert all("total_raw" in r["kpis"] for r in rows if _full(r)), "compared per case, as a percentage of the start"


@pytest.mark.parametrize("name", list(GOALS))
def test_the_order_is_the_trade_off_module_s_on_the_rows_as_they_stand_in_the_files(home, capsys, name):
    raw = GOALS[name]
    doc = _document(home, raw, capsys)
    rows, start, noise, per_case = _own_pool(home)
    goal = _own_goal(raw)
    expected = [i for i, _ in tradeoff.rank(rows, goal, start, noise=noise, per_case=per_case)]
    ranked = sorted((p for p in doc["points"] if p["rank"]), key=lambda p: p["rank"])
    assert [p["id"] for p in ranked] == expected
    assert bool(expected) is (name not in ("two", "three")), "two or three measures without a balance have no order"
    found = tradeoff.gains([r for r in rows if r.full_data and not r.broke], goal.measures, start)
    margins = lambda n: {m.kpi: tradeoff.margin_of(noise[m.kpi], n) for m in goal.measures}  # noqa: E731
    on, beaten = tradeoff.curve(found, margins, runs={r.id: r.runs for r in rows})
    assert [p["id"] for p in doc["points"] if p["on_curve"]] == on and on
    assert {p["id"]: p["beaten_by"] for p in doc["points"] if p["beaten_by"]} == beaten
    assert doc["schema"] == 1 and doc["study"] == SLUG and doc["start"]["id"] == start.id
    assert [p["id"] for p in doc["points"]] == [r.id for r in rows]


def test_the_document_is_written_beside_the_run_s_own_files_and_is_what_json_prints(home, capsys):
    doc = _document(home, TWO, capsys, "cost and picks.yaml")  # a path with spaces
    path = _run_dir(home) / "tradeoff.costandpicks.json"
    assert json.loads(path.read_text(encoding="utf-8")) == doc
    assert b"\r" not in path.read_bytes()
    point = next(p for p in doc["points"] if p["id"] == doc["start"]["id"])
    first = next(r for r in _rows(home) if r["id"] == doc["start"]["id"])
    assert point["values"] == {"total": first["kpis"]["total_raw"], "picked_count": first["kpis"]["picked_count"],
                               "value_moved": 0.0} == doc["start"]["values"]
    assert point["settings"] == first["params"]
    assert set(point["gain_pct"]) == set(point["noise_pct"]) == set(RULES)


def test_nothing_the_search_wrote_changes(home, capsys):
    root = home / "studies" / SLUG
    def read():
        return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    before = read()
    for name, raw in GOALS.items():
        _document(home, raw, capsys, f"{name}.yaml")
        assert _cli(home, _goal(home, raw, f"{name}.yaml")) == 0
    after = read()
    new = {str(p.name) for p in set(after) - set(before)}
    assert new == {f"tradeoff.{name}.json" for name in GOALS}
    assert {p: after[p] for p in before} == before
    assert {"events.jsonl", "runs.jsonl", "job.json"} <= {p.name for p in before}


def test_stems_are_made_of_letters_digits_and_dashes(home):
    root = home / "studies" / SLUG
    for name, expected in (("a.b c.yaml", "tradeoff.abc.json"), ("é.yaml", "tradeoff.goal.json"),
                           ("x_1-y", "tradeoff.x_1-y.json")):
        path, _ = rerank(root, RUN, _goal(home, ONE, name))
        assert path == root / "runs" / RUN / expected and path.is_file()


def test_the_words_on_the_screen(home, capsys):
    goal = _goal(home, TWO, "two.yaml")
    capsys.readouterr()
    assert _cli(home, goal) == 0
    out, err = capsys.readouterr()
    assert err == ""
    doc = json.loads((_run_dir(home) / "tradeoff.two.json").read_text(encoding="utf-8"))
    said = out.splitlines()
    for p in doc["points"]:
        mine = [line for line in said if line.startswith(f"  {p['id']}")]
        assert len(mine) == (1 if p["on_curve"] else 0), p["id"]
        if p["on_curve"]:
            for m in doc["goal"]["measures"]:
                assert f"{m['says']} {p['gain_pct'][m['kpi']]:+.1f} %" in mine[0]
            for s in doc["suggested"]:
                assert (s["why"] in mine[0]) == any(t["id"] == p["id"] and t["why"] == s["why"] for t in doc["suggested"])
    assert any("the starting point" in line for line in said)
    for note in doc["notes"]:
        assert note in said
    assert "A re-rank reorders what the search found under its own goal; it runs nothing." in said
    assert any("only reached the quick look" in line for line in said)
    assert any("final check" in line and "three" in line for line in said)
    assert str(_run_dir(home) / "tradeoff.two.json") in out
    assert not re.search(r"\b(better|use|used|kpi|seed|generation|baseline|config|instance)\b", out, re.I), out


def test_an_order_s_first_combination_is_on_the_screen_also_when_it_is_off_the_curve(home, capsys):
    """Levels count what is within a tolerance as equal, so their first need not be on the curve."""
    raw = {"goal": {"levels": [{"kpi": "picked_count", "direction": "higher", "equal_within": 100},
                               {"kpi": "total", "direction": "higher"}]}}
    doc = _document(home, raw, capsys)
    first = next(p for p in doc["points"] if p["rank"] == 1)
    assert _cli(home, home.parent / "goal.yaml") == 0
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if line.startswith(f"  {first['id']}"))
    assert "first in this order" in line and ("off the curve" in line) is (not first["on_curve"])


# -- the starting point, re-evaluations, twins and rows without full data ------------------


def test_the_starting_point_is_read_as_written_and_the_others_with_their_re_evaluations(home, capsys):
    rows = _rows(home)
    start = [r for r in rows if r["operator"] == "human-seed"][-1]
    other = next(r for r in rows if _full(r) and not r["gated"] and r["operator"] != "human-seed")
    entries = [{"id": r["id"], "generation": 1, "seed": 2000 + n, "stage": "full", "prior_runs": 1, "score": r["score"],
                "kpis": {**r["kpis"], "total": r["kpis"]["total"] + 10, "total_raw": r["kpis"]["total_raw"] + 4},
                "at": "2026-01-01T00:00:00+00:00"} for n, r in enumerate((start, other))]
    (_run_dir(home) / "reevaluations.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    found = pool(_run_dir(home), limits=None)
    by_id = {row.id: row for row in found.rows}
    assert by_id[start["id"]].kpis["total"] == found.start.values["total"] == start["kpis"]["total"] == 100.0
    assert by_id[start["id"]].shown["total"] == start["kpis"]["total_raw"] and by_id[start["id"]].runs == 1
    assert by_id[other["id"]].kpis["total"] == pytest.approx(other["kpis"]["total"] + 5)
    assert by_id[other["id"]].shown["total"] == pytest.approx(other["kpis"]["total_raw"] + 2)
    assert by_id[other["id"]].runs == 2
    doc = _document(home, LEVELS, capsys)
    assert doc["start"]["values"]["total"] == start["kpis"]["total_raw"]


def test_the_start_s_values_per_case_are_raw_and_set_the_last_level_s_scale(home):
    found = pool(_run_dir(home), limits=None)
    _, _, _, per_case = _own_pool(home)
    assert found.per_case == per_case and len(per_case["total"]) == 2
    start = next(row for row in found.rows if row.id == found.start.id)
    assert fmean(per_case["total"]) == pytest.approx(start.shown["total"]) != start.kpis["total"]


def test_rows_without_full_data_are_points_without_values_and_never_ranked(home, capsys):
    ids = [r["id"] for r in _rows(home) if _full(r) and not r["gated"] and r["operator"] != "human-seed"][:5]
    changes = [{"stages_reached": ["static", "screen"], "kpis": {"total": 1.0}},
               {"last_failure": "stage full: it fell over"},
               {"raced_out": "behind"},
               {"rejected": True, "behaviour_twin_id": "g000-c0001", "stages_reached": ["static", "screen"]},
               {"kpis": {"total": float("inf"), "picked_count": 3.0}}]
    what = dict(zip(ids, changes))
    assert len(what) == 5
    _rewrite(home, lambda r: {**r, **what.get(r["id"], {})})
    doc = _document(home, ONE, capsys)
    points = {p["id"]: p for p in doc["points"]}
    for i in ids:
        assert points[i]["values"] == {} and not points[i]["full_data"], i
        assert points[i]["rank"] is None and not points[i]["on_curve"]


def test_a_twin_that_reached_the_full_cases_counts_and_a_combination_never_run_does_not(home, capsys):
    ok = [r["id"] for r in _rows(home) if _full(r) and not r["gated"] and r["operator"] != "human-seed"]
    over = next(r["id"] for r in _rows(home) if r["gated"] and _full(r))
    twin, never = ok[0], ok[1]
    start = next(r["id"] for r in _rows(home) if r["operator"] == "human-seed")
    changes = {
        twin: {"rejected": True, "behaviour_twin_id": start, "competes": False},
        never: {"rejected": True, "novelty": "duplicate", "twin_id": start, "stages_reached": [], "kpis": {}, "params": None},
        # a twin is stopped before the limits are judged: its own violation says it
        over: {"rejected": True, "behaviour_twin_id": start, "competes": False, "gated": None},
    }
    _rewrite(home, lambda r: {**r, **changes.get(r["id"], {})})
    doc = _document(home, ONE, capsys)
    points = {p["id"]: p for p in doc["points"]}
    assert points[twin]["full_data"] and points[twin]["rank"]
    assert never not in points
    assert points[over]["full_data"] and points[over]["broke"].startswith("Total = ") and points[over]["rank"] is None


AHEAD = {"total": 50.0, "picked_count": 99.0, "guardrail_violation": 0.0}
WIDE = {"total": 50.0, "picked_count": 99.0, "guardrail_violation": 1.0}
GAVE_UP = {"total": 120.0, "picked_count": 99.0, "guardrail_violation": 0.0}
HELD = {"total": 108.0, "picked_count": 99.0, "guardrail_violation": 0.0}


@pytest.mark.parametrize("change, kpis, on", [
    ({}, AHEAD, True),
    ({"gated": "guardrail_violation = 1 > 0"}, WIDE, False),
    ({"rejected": True, "behaviour_twin_id": "over"}, AHEAD, True),  # a repeat of a gated one, with no violation itself
    ({"rejected": True, "behaviour_twin_id": "over"}, WIDE, False),
    ({"rejected": True, "behaviour_twin_id": "start"}, GAVE_UP, False),
    ({"rejected": True, "behaviour_twin_id": "start"}, HELD, True),
    ({}, GAVE_UP, False),
])
def test_the_search_and_the_document_have_the_same_curve_of_the_same_pool(home, capsys, change, kpis, on):
    rows = _rows(home)
    ids = {"over": next(r["id"] for r in rows if r["gated"] and _full(r)),
           "start": next(r["id"] for r in rows if r["operator"] == "human-seed")}
    mine = next(r["id"] for r in rows if _full(r) and not r["gated"] and r["id"] != ids["start"])
    change = {**change, **({"behaviour_twin_id": ids[change["behaviour_twin_id"]]} if "behaviour_twin_id" in change else {})}
    _rewrite(home, lambda r: {**r, **change, "kpis": {**r["kpis"], **kpis}} if r["id"] == mine else r)
    goal = {"goal": {"measures": [{"kpi": "total", "direction": "lower", "at_worst": "10 %"}, *TWO["goal"]["measures"][1:]]}}
    doc = _document(home, goal, capsys)
    measures = (Measure("total", "lower", "Total", "", True, (0.1, True)), PICKED)
    book = BalanceBook(home / "balance.json", measures, 1, "full")
    rows = [{**r, "stage_measures": {"full": {m.kpi: r["kpis"].get(m.kpi) for m in measures}}} for r in _rows(home)]
    book.set_start("full", next(r for r in rows if r["id"] == ids["start"])["stage_measures"]["full"])
    front = book.open_round(99, rows, noise=Noise.load(_run_dir(home) / "work" / "noise.json")).front
    assert list(front) == [p["id"] for p in doc["points"] if p["on_curve"]]
    assert (mine in front) is on


def test_a_row_written_twice_is_one_point(home, capsys):
    rows = _rows(home)
    with (_run_dir(home) / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(rows[-1]) + "\n")
    doc = _document(home, ONE, capsys)
    ids = [p["id"] for p in doc["points"]]
    assert len(ids) == len(set(ids))


# -- the noise -------------------------------------------------------------------------


def test_the_noise_is_the_run_s_own_and_else_what_the_rows_say(home):
    """A fan-out stage's `kpi_cv` is a mean over its cases; a stage of one command has one value per run."""
    work = _run_dir(home) / "work" / "noise.json"
    _rewrite(home, lambda r: {**r, "kpi_cv": {"total": 0.04, "picked_count": 0.1} if _full(r) else {}, "replicates": 2})
    path = _run_dir(home) / "evolvekit.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["evaluate"]["stages"][-1]["seeds"] = 2
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    known = pool(_run_dir(home), limits=None)
    noise = Noise.load(work)
    assert noise.known("full")
    assert known.noise == tradeoff.measure_noise(
        list(RULES.values()), known.start, sd=lambda k: noise.sd("full", k), df=lambda k: noise.df("full", k))
    work.unlink()
    rows = [r for r in _rows(home) if _full(r)]
    found = pool(_run_dir(home), limits=None)
    said = tradeoff.noise_from_rows(rows, list(RULES.values()), found.start, cases=2, seeds=2)
    assert found.noise == {k: said[k] for k in ("total", "picked_count")} and found.noise["total"].sigma > 0
    stage = config["evaluate"]["stages"][-1]
    del stage["instances"]
    stage.update(inputs=["../../cases/s0.json"], command=stage["command"].replace("{instance}", "{inputs}"))
    for key in ("normalize", "workers", "retries", "pin_cpus"):
        stage.pop(key, None)
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    one = pool(_run_dir(home), limits=None)
    said = tradeoff.noise_from_rows(rows, list(RULES.values()), one.start, cases=1, seeds=2)
    assert one.noise == {k: said[k] for k in ("total", "picked_count")} != found.noise
    assert one.per_case == {}


# -- limits ------------------------------------------------------------------------------


def _breaches(home: Path, kpi: str, *, low: float = -math.inf, high: float = math.inf) -> set[str]:
    found = set()
    for e in _lines(_run_dir(home) / "events.jsonl"):
        if e["type"] == "eval_finished" and e["ok"] and e["stage"] == "full" and not low <= e["kpis"][kpi] <= high:
            found.add(e["candidate_id"])
    return found


def test_a_limit_on_a_kept_measure_removes_exactly_the_combinations_that_breach_it_on_a_case(home, capsys):
    raw = {**TWO, "guardrails": [{"kpi": "picked_count", "min": 1}, {"kpi": "total", "max": 1000}]}
    doc = _document(home, raw, capsys)
    broke = {p["id"]: p["broke"] for p in doc["points"] if p["broke"]}
    assert set(broke) == _breaches(home, "picked_count", low=1) and broke
    for said in broke.values():
        assert re.fullmatch(r"Items picked = 0 on s[01] \(limit: at least 1\)", said)
    rows, start, noise, per_case = _own_pool(home, limits=set(broke))
    goal = _own_goal(TWO)
    found = tradeoff.gains([r for r in rows if r.full_data and not r.broke], goal.measures, start)
    margins = lambda n: {m.kpi: tradeoff.margin_of(noise[m.kpi], n) for m in goal.measures}  # noqa: E731
    on, _ = tradeoff.curve(found, margins, runs={r.id: 1 for r in rows})
    assert [p["id"] for p in doc["points"] if p["on_curve"]] == on


def test_a_limit_taken_out_admits_the_combinations_it_kept_out(home, capsys):
    gated = {r["id"] for r in _rows(home) if r["gated"] and _full(r)}
    kept = _document(home, ONE, capsys)
    assert {p["id"] for p in kept["points"] if p["broke"]} >= gated
    assert all(re.fullmatch(r"Total = [\d.]+ on s[01] \(limit: at most 32\)", p["broke"])
               for p in kept["points"] if p["id"] in gated)
    free = _document(home, {**ONE, "guardrails": []}, capsys)
    assert not any(p["broke"] for p in free["points"])
    assert gated <= {p["id"] for p in free["points"] if p["rank"]}


def test_a_gated_combination_without_the_events_to_say_where_breaks_a_limit(home, capsys):
    (_run_dir(home) / "events.jsonl").write_text("", encoding="utf-8")
    gated = {r["id"] for r in _rows(home) if r["gated"]}
    doc = _document(home, ONE, capsys)
    assert {p["id"]: p["broke"] for p in doc["points"] if p["broke"]} == {i: "breaks a limit" for i in gated}
    limited = _document(home, {**ONE, "guardrails": [{"kpi": "picked_count", "min": 1}]}, capsys)
    full = {r["id"] for r in _rows(home) if _full(r)}
    assert {p["broke"] for p in limited["points"] if p["id"] in full} == {"Items picked was not recorded"}
    assert limited["suggested"] == []


def test_the_last_attempt_of_a_case_is_the_one_judged_and_a_held_back_or_failed_run_is_not(home, capsys):
    start = next(r["id"] for r in _rows(home) if r["operator"] == "human-seed")
    events = _lines(_run_dir(home) / "events.jsonl")
    mine = [e for e in events if e["type"] == "eval_finished" and e["candidate_id"] == start and e["stage"] == "full"]
    first = {**mine[0], "kpis": {**mine[0]["kpis"], "picked_count": 0}}  # an earlier attempt
    private = {**mine[0], "kpis": {**mine[0]["kpis"], "picked_count": 0}, "private": True}
    failed = {**mine[0], "kpis": {"picked_count": 0}, "ok": False}
    screen = {**mine[0], "kpis": {**mine[0]["kpis"], "picked_count": 0}, "stage": "screen"}
    (_run_dir(home) / "events.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in [first, *events, private, failed, screen]), encoding="utf-8")
    raw = {**ONE, "guardrails": [{"kpi": "picked_count", "min": 1}]}
    doc = _document(home, raw, capsys)
    assert next(p for p in doc["points"] if p["id"] == start)["broke"] is None
    (_run_dir(home) / "events.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in [*events, first]), encoding="utf-8")
    doc = _document(home, raw, capsys)
    assert next(p for p in doc["points"] if p["id"] == start)["broke"] == (
        f"Items picked = 0 on {first['instance']} (limit: at least 1)")


def test_a_combination_not_recorded_on_every_case_is_not_said_to_hold_a_limit(home, capsys):
    full = {r["id"] for r in _rows(home) if _full(r)}
    _rewrite(home, lambda e: None if e["type"] == "eval_finished" and e.get("instance") == "s1" else e, "events.jsonl")
    doc = _document(home, {**ONE, "guardrails": [{"kpi": "picked_count", "min": -1}]}, capsys)
    assert {p["broke"] for p in doc["points"] if p["id"] in full} == {"Items picked was not recorded"}


def test_a_gated_combination_of_the_screen_keeps_the_study_s_limit_under_other_limits(home, capsys):
    gated = next(r["id"] for r in _rows(home) if r["gated"])
    _rewrite(home, lambda r: {**r, "stages_reached": ["static", "screen"]} if r["id"] == gated else r)
    doc = _document(home, {**ONE, "guardrails": []}, capsys)
    point = next(p for p in doc["points"] if p["id"] == gated)
    assert point["broke"] == "breaks a limit of the study" and not point["full_data"]


def _broke(home: Path, capsys, raw, name: str) -> str | None:
    return next(p["broke"] for p in _document(home, raw, capsys)["points"] if p["id"] == name)


def test_a_re_rank_s_own_at_worst_decides_on_what_the_search_kept_out_for_it(home, capsys):
    """Only on a combination with full data whose one fault is the search's `at_worst`."""
    gave = "gives up more than 8 % on Total"
    rows = _rows(home)
    name = max((r for r in rows if _full(r) and not r["gated"]), key=lambda r: r["kpis"]["picked_count"])["id"]
    start = next(r for r in rows if r["operator"] == "human-seed")
    _rewrite(home, lambda r: {**r, "gated": gave} if r["id"] == name else r)
    lost = next(r for r in rows if r["id"] == name)["kpis"]["total_raw"] - start["kpis"]["total_raw"]
    assert lost > 0

    def goal(**at_worst) -> dict:
        return {"goal": {"measures": [{"kpi": "total", "direction": "lower", **at_worst}, TWO["goal"]["measures"][1]]}}

    assert _broke(home, capsys, goal(), name) is None, "without one nothing is too much"
    assert _broke(home, capsys, goal(at_worst=2 * lost), name) is None
    assert _broke(home, capsys, goal(at_worst=lost / 2), name) == f"gives up more than {lost / 2:.10g} on Total"
    assert name in {p["id"] for p in _document(home, ONE, capsys)["points"] if p["rank"]}
    kept = {row.id: row.broke for row in pool(_run_dir(home), limits=None).rows}
    assert kept[name] == gave, "as the search judged it, for the study's own document"
    assert {row.id: row.broke for row in pool(_run_dir(home), limits=None, own_at_worst=True).rows} == {**kept, name: None}


def test_what_breaks_another_limit_too_or_has_no_full_data_stays_out_of_a_re_rank(home, capsys):
    gave = "gives up more than 8 % on Total"
    over = next(r["id"] for r in _rows(home) if r["gated"] and _full(r))
    fine = next(r["id"] for r in _rows(home) if _full(r) and not r["gated"] and r["operator"] != "human-seed")
    _rewrite(home, lambda r: {**r, "gated": gave} if r["id"] in (over, fine) else r)
    assert re.fullmatch(r"Total = [\d.]+ on s[01] \(limit: at most 32\)", _broke(home, capsys, ONE, over)), "the study's limit"
    (_run_dir(home) / "events.jsonl").write_text("", encoding="utf-8")
    assert _broke(home, capsys, ONE, over) == "breaks a limit", "by its own count, where its runs do not say where"
    assert _broke(home, capsys, ONE, fine) is None
    _rewrite(home, lambda r: {**r, "stages_reached": ["static", "screen"]} if r["id"] == fine else r)
    assert _broke(home, capsys, ONE, fine) == gave, "its values of the full cases are not known"


def _guarded(home: Path, **guards: dict) -> None:
    path = home / "studies" / SLUG / "harness" / "harness.yaml"
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    for name, guard in guards.items():
        manifest["kpis"][name]["guard"] = guard
    path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")


def test_a_goal_measure_that_does_not_count_broken_rules_asks_for_its_limit(home, capsys):
    def notes(raw) -> list[str]:
        return [note for note in _document(home, raw, capsys)["notes"] if "broken rules" in note]

    assert notes(TWO) == []
    _guarded(home, total={"kpi": "picked_count", "min": 1}, picked_count={"kpi": "total", "max": 30.5})
    said = "Total does not count broken rules: add a limit on Items picked (at least 1)"
    other = "Items picked does not count broken rules: add a limit on Total (at most 30.5)"
    assert notes(TWO) == [said], "the study's own limit is on the total"
    assert notes(LEVELS) == [said]
    assert notes({**TWO, "guardrails": []}) == [said, other], "the goal file's limits are in the study's place"
    assert notes({**TWO, "guardrails": [{"kpi": "picked_count", "max": 99}]}) == [other]
    assert notes({**TWO, "guardrails": [{"kpi": "picked_count", "min": 2}, {"kpi": "total", "max": 1000}]}) == []
    assert notes(ONE) == []
    assert _cli(home, _goal(home, TWO)) == 0
    assert said in capsys.readouterr().out.splitlines()


def test_a_measure_of_the_study_s_own_has_no_guard_of_the_harness(home):
    from evolvekit.harness.rerank import _unguarded, measures_of
    from evolvekit.harness.study import StudyKpi

    _guarded(home, total={"kpi": "picked_count", "min": 1}, value_moved={"kpi": "picked_count", "min": 1})
    folder = home / "studies" / SLUG
    study, harness = load_study(folder), load_harness(folder / "harness")
    goal = Goal((TOTAL, PICKED, MOVED))
    assert len(_unguarded(goal, [], study, harness, measures_of(study, harness))) == 2
    study.kpis["total"] = StudyKpi("sql", says="Own total", direction="lower", sql="SELECT 1")
    assert _unguarded(goal, [], study, harness, measures_of(study, harness)) == [
        "Value moved does not count broken rules: add a limit on Items picked (at least 1)"]
    four = (Level("picked_count", "higher", (1.0, False)), Level("total", "lower", (1.0, False)),
            Level("other", "lower", (1.0, False)), Level("value_moved", "lower"))
    assert len(_unguarded(Goal((PICKED, TOTAL), four), [], study, harness, RULES)) == 1, "the fourth level too"


# -- a measure the rows do not have -------------------------------------------------------


def test_a_run_without_a_measure_says_how_many_have_it_and_has_an_empty_curve(home, capsys):
    """Review focus 4: a study from before the measures were kept."""
    def strip(r):
        return {**r, "kpis": {k: v for k, v in r["kpis"].items() if k != "picked_count"}}
    _rewrite(home, strip)
    full = sum(_full(r) for r in _rows(home))
    for raw in (TWO, ONE, BALANCE, LEVELS):
        doc = _document(home, raw, capsys)
        assert f"0 of {full} combinations have Items picked" in doc["notes"]
        assert "the starting point has no Items picked, so nothing can be compared with it on that" in doc["notes"]
        assert not any(p["on_curve"] or p["rank"] for p in doc["points"]) and doc["suggested"] == []
    assert _cli(home, _goal(home, TWO)) == 0
    assert "no combination is on the curve" in capsys.readouterr().out


def test_a_start_of_0_has_no_percentage_and_the_screen_shows_the_value(home, capsys):
    doc = _document(home, {"goal": {"measures": [{"kpi": "value_moved", "direction": "lower"}]}}, capsys)
    assert all(p["gain_pct"]["value_moved"] is None for p in doc["points"] if p["full_data"])
    assert _cli(home, home.parent / "goal.yaml") == 0
    out = capsys.readouterr().out
    assert "Value moved 0 (the starting point: 0)" in out and "None" not in out


# -- what is refused -----------------------------------------------------------------------


def _refused(home: Path, goal: Path, capsys, *extra: str) -> str:
    capsys.readouterr()
    before = sorted(p.name for p in _run_dir(home).iterdir())
    assert _cli(home, goal, *extra) == 2
    out, err = capsys.readouterr()
    assert out == "" and "Traceback" not in err and len(err.strip().splitlines()) == 1, err
    assert sorted(p.name for p in _run_dir(home).iterdir()) == before
    return err.strip().removeprefix("error: ")


def test_a_run_whose_starting_point_has_no_full_case_results_is_refused(home, capsys):
    said = "the starting point has no full-case results in this run, so nothing can be compared with it"
    goal = _goal(home, ONE)
    _rewrite(home, lambda r: {**r, "last_failure": "stage full: it fell over"} if r["operator"] == "human-seed" else r)
    assert _refused(home, goal, capsys) == said
    _rewrite(home, lambda r: None if r["operator"] == "human-seed" else r)
    assert _refused(home, goal, capsys) == said
    (_run_dir(home) / "runs.jsonl").unlink()
    assert _refused(home, goal, capsys) == said


def test_a_run_still_going_is_refused_and_a_dead_or_stopped_one_is_not(home, capsys):
    goal, job = _goal(home, ONE), _run_dir(home) / "job.json"
    done = json.loads(job.read_text(encoding="utf-8"))
    going = f"run {RUN} has not ended yet; wait for it (evolvekit study wait {SLUG})"
    for phase in ("search", "check"):
        job.write_text(json.dumps({**done, "phase": phase, "pid": os.getpid(), "started_at": "2999-01-01T00:00:00+00:00"}),
                       encoding="utf-8")
        assert _refused(home, goal, capsys) == going
    dead = 2 ** 22 + 7
    for phase, pid in (("search", dead), ("stopped", dead), ("failed", dead)):
        job.write_text(json.dumps({**done, "phase": phase, "pid": pid}), encoding="utf-8")
        assert _cli(home, goal) == 0
    capsys.readouterr()
    job.unlink()
    assert _refused(home, goal, capsys, "--run", RUN) == f"run {RUN} has no readable job.json, so it does not say whether it has ended"
    (_run_dir(home) / "queued.json").write_text("{}", encoding="utf-8")
    assert _refused(home, goal, capsys) == going


def test_the_kinds_of_run_that_cannot_be_ranked_again(home, capsys):
    goal, run_dir = _goal(home, ONE), _run_dir(home)
    own = (run_dir / "study.yaml").read_text(encoding="utf-8")
    (run_dir / "bakeoff.json").write_text('{"refs": ["a"]}', encoding="utf-8")
    assert _refused(home, goal, capsys) == (
        f"run {RUN} compared branches without a search, so it has no combinations to rank again")
    (run_dir / "bakeoff.json").unlink()

    def pinned(**changes):
        (run_dir / "study.yaml").write_text(yaml.safe_dump({**yaml.safe_load(own), **changes}), encoding="utf-8")

    pinned(vary={"code": {"repo": "C:/src", "from": "HEAD"}})
    assert _refused(home, goal, capsys) == (
        f"run {RUN} changed the application's source; only a run that tuned settings or data changes can be ranked again")
    pinned(schedule={"windows": [{"days": ["sat"], "from": "00:00", "to": "06:00"}], "until": "2027-01-01"})
    assert _refused(home, goal, capsys) == f"run {RUN} belongs to a campaign, which cannot be ranked again yet"
    pinned(per_group=True)
    per_group = f"run {RUN} searched each kind of case on its own, so its combinations have no one ranking"
    assert _refused(home, goal, capsys) == per_group
    (run_dir / "study.yaml").write_text(own, encoding="utf-8")
    (run_dir / "groups").mkdir()
    assert _refused(home, goal, capsys) == per_group


def test_a_run_or_a_study_that_is_not_there(home, capsys):
    goal = _goal(home, ONE)
    assert "nope" in _refused(home, goal, capsys, "--run", "nope")
    assert _refused(home, goal, capsys, "--run", "../r1").startswith("there is no run '../r1'")
    assert main(["study", "rerank", "no-such", "--goal", str(goal), "--home", str(home)]) == 1  # as the other commands
    assert "no study" in capsys.readouterr().err
    shutil.rmtree(_run_dir(home))
    (home / "studies" / SLUG / "runs" / RUN).mkdir()
    assert _refused(home, goal, capsys) == "the study has not been started yet"


def test_a_run_whose_files_cannot_be_read(home, capsys):
    goal, run_dir = _goal(home, ONE), _run_dir(home)
    config = run_dir / "evolvekit.yaml"
    own = config.read_bytes()
    for text in ("evaluate: [", "evaluate: {}"):
        config.write_text(text, encoding="utf-8")
        assert _refused(home, goal, capsys).startswith(f"run {RUN}: its evolvekit.yaml cannot be read: ")
    config.unlink()
    assert _refused(home, goal, capsys).startswith(f"run {RUN}: its evolvekit.yaml cannot be read: ")
    config.write_bytes(own)
    with (run_dir / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("5\n")
    assert _refused(home, goal, capsys).startswith(f"run {RUN}: its rows cannot be read: ")


@pytest.mark.parametrize("change", [
    {"kpis": [1]}, {"kpis": 5}, {"params": [1]}, {"stages_reached": 3}, {"stages_reached": "full"}, {"kpi_cv": [1]},
    {"id": None}])
def test_a_damaged_row_that_is_not_the_start_is_one_sentence(home, capsys, change):
    other = next(r["id"] for r in _rows(home) if _full(r) and not r["gated"] and r["operator"] != "human-seed")
    _rewrite(home, lambda r: {**r, **change} if r["id"] == other else r)
    assert _refused(home, _goal(home, ONE), capsys).startswith(f"run {RUN}: its rows cannot be read: ")


@pytest.mark.parametrize("change", [{"kpis": [1]}, {"kpis": "x"}, {"instance": ["s0"]}, {"seed": [0]}])
def test_a_damaged_event_is_one_sentence(home, capsys, change):
    def damage(e):
        return {**e, **change} if e["type"] == "eval_finished" and e["stage"] == "full" else e
    _rewrite(home, damage, "events.jsonl")
    raw = {**ONE, "guardrails": [{"kpi": "picked_count", "min": 1}]}
    for goal in (ONE, raw):
        assert _refused(home, _goal(home, goal), capsys).startswith(f"run {RUN}: its events cannot be read: ")


def test_a_damaged_re_evaluation_is_one_sentence(home, capsys):
    row = next(r for r in _rows(home) if _full(r) and r["operator"] != "human-seed")
    (_run_dir(home) / "reevaluations.jsonl").write_text(json.dumps({
        "id": row["id"], "prior_runs": 1, "score": 1.0, "kpis": [1]}) + "\n", encoding="utf-8")
    assert _refused(home, _goal(home, ONE), capsys).startswith(f"run {RUN}: its rows cannot be read: ")


def test_a_study_file_or_a_harness_that_cannot_be_read_is_one_sentence(home, capsys):
    goal, run_dir = _goal(home, ONE), _run_dir(home)
    own = (run_dir / "study.yaml").read_bytes()
    for text in (b"study: [", b"\xff\xfe\x00", b"study: 7", b"5", b"study: 1\ncases: {training: 5}"):
        (run_dir / "study.yaml").write_bytes(text)
        assert _refused(home, goal, capsys).startswith(f"run {RUN}: its study.yaml cannot be read: "), text
    (run_dir / "study.yaml").write_bytes(own)
    (home / "studies" / SLUG / "harness" / "harness.yaml").write_text("harness: [", encoding="utf-8")
    assert _refused(home, goal, capsys).startswith(f"run {RUN}: its harness cannot be read: ")


def test_values_too_far_apart_to_be_ranked_are_a_sentence(home, capsys):
    other = next(r["id"] for r in _rows(home) if _full(r) and not r["gated"] and r["operator"] != "human-seed")
    _rewrite(home, lambda r: {**r, "kpis": {**r["kpis"], "value_moved": 1.7e308 if r["id"] == other else -1.7e308}}
             if _full(r) else r)
    raw = {"goal": {"levels": [{"kpi": "value_moved", "direction": "lower", "equal_within": 1},
                               {"kpi": "total", "direction": "lower"}]}}
    assert _refused(home, _goal(home, raw), capsys) == (
        f"{other}: its values lie too far from the starting point's to be ranked under this goal")


GOAL_PROBLEMS = [
    ("goal: [", "goal.yaml: not valid YAML"),
    ("- 1", "goal.yaml: expected a mapping"),
    ("", "goal: say what to rank by"),
    ("guardrails: []", "goal: say what to rank by"),
    ({**ONE, "limits": 1}, "goal.yaml: unknown key 'limits'"),
    ("1: 2\ngoal: {measures: []}\nx: 3", "goal.yaml: unknown key '1'"),
    ({"goal": 3}, "goal: expected a mapping"),
    ({"goal": {}}, "goal: give either measures or levels"),
    ({"goal": {**ONE["goal"], **LEVELS["goal"]}}, "goal: give either measures or levels"),
    ({"goal": {**ONE["goal"], "rank": 1}}, "goal: unknown key 'rank'"),
    ({"goal": {"measures": 3}}, "goal.measures: expected a list of 1 to 3 measures"),
    ({"goal": {"measures": []}}, "goal.measures: expected a list of 1 to 3 measures"),
    ({"goal": {"measures": THREE["goal"]["measures"] * 2}}, "goal.measures: expected a list of 1 to 3 measures"),
    ({"goal": {"measures": ["total"]}}, "goal.measures[0]: expected a mapping"),
    ({"goal": {"measures": [{"direction": "lower"}]}}, "goal.measures[0].kpi: name a measure"),
    ({"goal": {"measures": [{"kpi": ["total"], "direction": "lower"}]}}, "goal.measures[0].kpi: name a measure"),
    ({"goal": {"measures": [{"kpi": "cost", "direction": "lower"}]}},
     "goal.measures[0].kpi: 'cost' is not a measure of the study or of its harness; they have"),
    ({"goal": {"measures": [{"kpi": "total"}]}}, "goal.measures[0].direction: must be 'lower' or 'higher'"),
    ({"goal": {"measures": [{"kpi": "total", "direction": "up"}]}}, "goal.measures[0].direction: must be 'lower' or 'higher'"),
    ({"goal": {"measures": [{"kpi": "total", "direction": "lower", "max": 1}]}}, "goal.measures[0]: unknown key 'max'"),
    ({"goal": {"measures": [{"kpi": "total", "direction": "lower"}] * 2}}, "goal.measures[1].kpi: total is named twice"),
    ({"goal": {"measures": [{"kpi": "total", "direction": "lower", "at_worst": "much"}]}}, "goal.measures[0].at_worst: "),
    ({"goal": {"measures": [{"kpi": "total", "direction": "lower", "at_worst": float("inf")}]}},
     "goal.measures[0].at_worst: "),
    ({"goal": {"measures": [{"kpi": "total", "direction": "lower", "at_worst": 10 ** 400}]}}, "goal.measures[0].at_worst: "),
    ({"goal": {**TWO["goal"], "balance": 2}}, "goal.balance: expected a mapping"),
    ({"goal": {**TWO["goal"], "balance": {"total": "much", "picked_count": 1}}}, "goal.balance.total: expected a number"),
    ({"goal": {**TWO["goal"], "balance": {"total": 1}}}, "goal.balance: give each measure of the goal one weight"),
    ({"goal": {**TWO["goal"], "balance": {"total": 1, "picked_count": 0}}}, "goal.balance.picked_count: "),
    ({"goal": {**TWO["goal"], "balance": {"total": 1, "picked_count": 1000}}}, "total: its share of the balance"),
    ({"goal": {**LEVELS["goal"], "balance": {"total": 1, "picked_count": 1}}}, "goal.balance: only with measures"),
    ({"goal": {"levels": []}}, "goal.levels: expected a list of 1 to 4 levels"),
    ({"goal": {"levels": [{"kpi": "total", "direction": "lower", "at_worst": 1}]}}, "goal.levels[0]: unknown key 'at_worst'"),
    ({"goal": {"levels": [{"kpi": "total", "direction": "lower"}, {"kpi": "picked_count", "direction": "higher"}]}},
     "goal.levels[0].equal_within: say when two results count as equal"),
    ({"goal": {"levels": [{"kpi": "total", "direction": "lower", "equal_within": "1 %"},
                          {"kpi": "picked_count", "direction": "higher", "equal_within": 1}]}},
     "goal.levels[1].equal_within: the last level"),
    ({**ONE, "guardrails": 3}, "guardrails: expected a list"),
    ("goal: {measures: [{kpi: total, direction: lower}]}\nguardrails:", "guardrails: expected a list"),
    ({**ONE, "guardrails": [{"kpi": "cost", "max": 1}]}, "guardrails[0].kpi: 'cost' is not a measure"),
    ({**ONE, "guardrails": [{"kpi": "total"}]}, "guardrails[0]: give `max` or `min`, one of them"),
    ({**ONE, "guardrails": [{"kpi": "total", "max": 1, "min": 0}]}, "guardrails[0]: give `max` or `min`, one of them"),
    ({**ONE, "guardrails": [{"kpi": "total", "max": True}]}, "guardrails[0].max: expected a number"),
    ({**ONE, "guardrails": [{"kpi": "total", "max": float("nan")}]}, "guardrails[0].max: expected a number"),
    ({**ONE, "guardrails": [{"kpi": "total", "most": 1}]}, "guardrails[0]: unknown key 'most'"),
]


@pytest.mark.parametrize("raw,said", GOAL_PROBLEMS, ids=[str(n) for n in range(len(GOAL_PROBLEMS))])
def test_a_goal_file_that_cannot_be_read_is_one_sentence_that_names_the_key(home, capsys, raw, said):
    assert _refused(home, _goal(home, raw), capsys).startswith(said)


def test_a_goal_file_that_is_not_there_or_no_text(home, capsys):
    missing = home.parent / "no goal.yaml"
    assert _refused(home, missing, capsys).startswith(f"{missing}: the goal file cannot be read: ")
    assert _refused(home, home.parent, capsys).startswith(f"{home.parent}: the goal file cannot be read: ")
    binary = home.parent / "b.yaml"
    binary.write_bytes(b"\xff\xfe\x00goal")
    assert _refused(home, binary, capsys).startswith("b.yaml: not valid YAML")


# -- parse_goal alone -----------------------------------------------------------------------


@pytest.fixture
def loaded(ran):
    folder = ran / "studies" / SLUG
    return load_study(folder), load_harness(folder / "harness")


def test_a_goal_file_becomes_the_module_s_goal(loaded):
    raw = {"goal": {"measures": [{"kpi": "total", "direction": "lower", "at_worst": "5 %"},
                                 {"kpi": "picked_count", "direction": "lower"}], "balance": {"total": 2, "picked_count": 1}},
           "guardrails": [{"kpi": "picked_count", "min": 1}, {"kpi": "total", "max": 9.5}]}
    goal, limits = parse_goal(raw, *loaded)
    assert goal == Goal((Measure("total", "lower", "Total", "", True, (0.05, True)),
                         Measure("picked_count", "lower", "Items picked")),  # the goal's own direction
                        balance={"total": 2.0, "picked_count": 1.0})
    assert limits == [Guardrail("picked_count", min=1.0), Guardrail("total", max=9.5)]
    assert parse_goal(LEVELS, *loaded) == (Goal((PICKED, TOTAL), (
        Level("picked_count", "higher", (0.6, False)), Level("total", "lower"))), None)
    assert parse_goal({**ONE, "guardrails": []}, *loaded) == (Goal((PICKED,)), [])


def test_a_measure_the_data_changes_distort_cannot_be_a_goal_of_a_study_that_tries_them(loaded):
    from evolvekit.harness.study import DataChange

    study, harness = loaded
    raw = {"goal": {"measures": [{"kpi": "value_moved", "direction": "lower"}]}}
    assert parse_goal(raw, study, harness)[0].measures == (MOVED,)
    study.data = {"a": DataChange("item_values", "scale", 0.5, 2.0, 1.0, column="value")}
    for goal, where in ((raw, "goal.measures[0].kpi"),
                        ({"goal": {"levels": [{"kpi": "value_moved", "direction": "lower"}]}}, "goal.levels[0].kpi")):
        with pytest.raises(HarnessError) as said:
            parse_goal(goal, study, harness)
        assert str(said.value).startswith(f"{where}: Value moved changes with the data changes this study tries")


def test_a_sum_with_a_measure_the_data_changes_distort_cannot_be_a_goal_either(loaded):
    from evolvekit.harness.study import MOVED_BY_DATA, DataChange, StudyKpi

    study, harness = loaded
    study.kpis = {**study.kpis, "value_moved": StudyKpi("harness"),
                  "both": StudyKpi("weighted", says="Both", weighted={"total": 1.0, "value_moved": 0.5})}
    raw = {"goal": {"measures": [{"kpi": "both", "direction": "lower"}]}}
    assert [m.kpi for m in parse_goal(raw, study, harness)[0].measures] == ["both"]
    study.data = {"a": DataChange("item_values", "scale", 0.5, 2.0, 1.0, column="value")}
    with pytest.raises(HarnessError) as said:
        parse_goal(raw, study, harness)
    assert str(said.value) == f"goal.measures[0].kpi: Both {MOVED_BY_DATA}"


def test_the_study_s_own_measures_come_first_and_a_reserved_name_is_none(loaded):
    study, harness = loaded
    from dataclasses import replace

    from evolvekit.harness.rerank import measures_of
    from evolvekit.harness.study import StudyKpi

    study.kpis = {**study.kpis, "a_value": StudyKpi("sql", says="Value of kind a", direction="higher", unit="kg", sql="x"),
                  "picked_count": StudyKpi("sql", says="Own picks", direction="lower", sql="x")}
    harness = replace(harness, kpis={**harness.kpis, "solve_s": replace(harness.kpis["total"], name="solve_s")})
    assert measures_of(study, harness) == {
        "total": TOTAL, "a_value": Measure("a_value", "higher", "Value of kind a", "kg"),
        "picked_count": Measure("picked_count", "lower", "Own picks"), "value_moved": MOVED}


def test_a_run_with_a_job_is_left_as_it_is(home):
    before = read_job(_run_dir(home))
    rerank(home / "studies" / SLUG, RUN, _goal(home, ONE))
    assert read_job(_run_dir(home)) == before


def test_every_key_of_the_document_is_in_the_manuals(home, capsys):
    root = Path(__file__).resolve().parents[1]
    keys = set()
    for raw in (BALANCE, LEVELS):
        doc = _document(home, raw, capsys)
        keys |= {*doc, *doc["goal"], *doc["goal"]["measures"][0], *doc["points"][0], *doc["start"], *doc["suggested"][0],
                 *doc["picks"]}
    for path in (root / "docs" / "app.md", root / "evolvekit" / "skills" / "shared" / "evolvekit.md"):
        text = path.read_text(encoding="utf-8")
        section = text[text.index("The trade-off document"):]
        assert not [key for key in keys if f"`{key}`" not in section and f'"{key}"' not in section], path
    manual = (root / "docs" / "reference.md").read_text(encoding="utf-8")
    for key in ("goal.measures", "goal.balance", "goal.levels", "guardrails"):
        assert f"| `{key}` |" in manual[manual.index("### Re-ranking a finished study"):]


def test_a_value_at_the_limit_holds_it(home):
    """The two limits of a study are closed, as the runner judges them."""
    from evolvekit.harness.rerank import _broken

    runs = {("s0", 0): {"total": 32.0, "picked_count": 1}, ("s1", 0): {"total": 32.00000001, "picked_count": 2}}
    at = [Guardrail("total", max=32.0), Guardrail("picked_count", min=1.0)]
    assert _broken(runs, at, RULES, [("s0", 0)]) == (None, None)
    assert _broken(runs, at, RULES, list(runs)) == ("Total = 32.00000001 on s1 (limit: at most 32.0)", None)
    assert _broken({(None, 0): {"total": 12345.678}}, at[:1], RULES, [(None, 0)])[0] == (
        "Total = 12,345.7 (limit: at most 32)")
    assert _broken(runs, at, RULES, [("s0", 0), ("s0", 1)]) == (None, "Total was not recorded")


def test_the_levels_are_anchored_with_the_start_s_values_per_case(home, monkeypatch):
    given = {}
    real = tradeoff.document
    monkeypatch.setattr(tradeoff, "document", lambda **kw: given.update(kw) or real(**kw))
    rerank(home / "studies" / SLUG, RUN, _goal(home, LEVELS))
    assert given["per_case"] == _own_pool(home)[3] and given["per_case"]["total"]


# -- re-evaluations that lack a measure, two runs per case ---------------------------------


def _reevaluated(home: Path, row: dict, lacking: list[tuple[str, ...]]) -> None:
    """`reevaluations.jsonl` with one entry per item of `lacking`: the row's numbers, without those measures."""
    entries = [{"id": row["id"], "generation": 1, "seed": 2000 + n, "stage": "full", "prior_runs": 1 + n,
                "score": row["score"], "kpis": {k: v for k, v in row["kpis"].items() if k not in gone}, "at": "x"}
               for n, gone in enumerate(lacking)]
    (_run_dir(home) / "reevaluations.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")


def test_a_combination_counts_the_runs_its_least_measured_measure_has(home, capsys):
    """Three runs again, none of which counted the items: that number is still of one run."""
    row = next(r for r in _rows(home) if _full(r) and not r["gated"] and r["operator"] != "human-seed")
    work = _run_dir(home) / "work" / "noise.json"
    kept = json.loads(work.read_text(encoding="utf-8"))
    stage = kept["stages"]["full"]
    stage["repeatable"] = False
    stage["kpis"]["picked_count"]["across"] = {"(calibration)": {"runs": 3, "mean": 2.0, "var": 0.01}}
    work.write_text(json.dumps(kept), encoding="utf-8")
    gone = ("picked_count",)

    def read() -> tuple[int, float]:
        doc = _document(home, TWO, capsys)
        point = next(p for p in doc["points"] if p["id"] == row["id"])
        return next(r.runs for r in pool(_run_dir(home), limits=None).rows if r.id == row["id"]), point["noise_pct"]["picked_count"]

    runs, once = read()
    assert runs == 1 and once > 0
    _reevaluated(home, row, [gone, gone, gone])
    assert read() == (1, pytest.approx(once))
    _reevaluated(home, row, [(), (), ()])
    assert read() == (4, pytest.approx(once / 2))
    _reevaluated(home, row, [(), gone, gone])
    assert read()[0] == 2, "the one that carries it, and the first run"


def test_a_late_run_that_carries_a_measure_alone_is_pooled_unevenly_and_counts_no_more_than_it_tells(home):
    """The row's mean weighs the old value with the three runs the entry says: (3 a + b) / 4 has the variance of
    1.6 runs, less than the two behind it."""
    row = next(r for r in _rows(home) if _full(r) and not r["gated"] and r["operator"] != "human-seed")
    _reevaluated(home, row, [("picked_count",), ("picked_count",), ()])
    assert next(r.runs for r in pool(_run_dir(home), limits=None).rows if r.id == row["id"]) == 1


def test_a_measure_a_row_never_had_does_not_lower_its_runs(home):
    row = next(r for r in _rows(home) if _full(r) and not r["gated"] and r["operator"] != "human-seed")
    _rewrite(home, lambda r: {**r, "kpis": {k: v for k, v in r["kpis"].items() if k != "picked_count"}}
             if r["id"] == row["id"] else r)
    _reevaluated(home, row, [(), ()])
    assert next(r.runs for r in pool(_run_dir(home), limits=None).rows if r.id == row["id"]) == 3


def test_a_measure_nothing_was_estimated_of_has_no_noise_rather_than_0(home, capsys):
    """`noise_pct` 0 says two equal combinations always read the same; null, that nobody knows."""
    work = _run_dir(home) / "work" / "noise.json"
    kept = json.loads(work.read_text(encoding="utf-8"))
    assert kept["stages"]["full"]["repeatable"] is True

    def noise() -> dict:
        doc = _document(home, TWO, capsys)
        return next(p for p in doc["points"] if p["id"] == doc["start"]["id"])["noise_pct"]

    assert noise()["total"] == 0.0, "a repeatable stage: a measured 0"
    kept["stages"]["full"]["repeatable"] = False
    del kept["stages"]["full"]["kpis"]["picked_count"]
    work.write_text(json.dumps(kept), encoding="utf-8")
    assert noise()["picked_count"] is None and noise()["total"] is not None
    kept["stages"]["full"].update(repeatable=True, kpis={}, vectors={})
    work.write_text(json.dumps(kept), encoding="utf-8")
    assert noise()["total"] == 0.0 and noise()["picked_count"] is None, "the check says nothing about a kept measure"
    work.unlink()
    assert noise() == {"total": None, "picked_count": None, "value_moved": None}
    doc = _document(home, TWO, capsys)
    assert any(p["on_curve"] for p in doc["points"])


def test_a_kept_measure_s_noise_on_a_repeatable_stage_is_the_calibration_s(home, capsys):
    """Decision 8: a kept measure takes no part in the repeatability check, so the 0 of a repeatable stage is not its."""
    work = _run_dir(home) / "work" / "noise.json"

    def read(values: list[float]) -> dict:
        estimate = Noise.load(work)
        assert estimate.repeatable("full") is True
        estimate.calibrate("full", {"picked_count": values}, instance=None, instances=1)
        estimate.save()
        return pool(_run_dir(home), limits=None).noise

    found = read([5.0, 9.0, 7.0])
    assert found["picked_count"] == tradeoff.MeasureNoise(2.0, 2.0)
    assert found["total"] == tradeoff.MeasureNoise(0.0, math.inf), "the study's own: a measured 0"
    doc = _document(home, TWO, capsys)
    assert next(p for p in doc["points"] if p["id"] == doc["start"]["id"])["noise_pct"]["picked_count"] > 0
    assert not any("is not known" in note for note in doc["notes"])
    assert read([5.0, 5.0, 5.0])["picked_count"] == tradeoff.MeasureNoise(0.0, math.inf)
    assert read([5.0, 5.0, 7.0])["picked_count"] == tradeoff.MeasureNoise(0.0, math.inf), "the third is another run number"
    assert read([5.0, 5.0 + 1e-11, 7.0])["picked_count"] == tradeoff.MeasureNoise(0.0, math.inf), "to nine digits"
    found = read([5.0, 5.01, 5.0])["picked_count"]
    assert found.sigma == pytest.approx(0.01 / math.sqrt(3)) and found.df == 2.0, "the same number gave another value"
    assert read([5.0, 5.0 + 1e-6, 5.0])["picked_count"].sigma > 0

    raw = json.loads(work.read_text(encoding="utf-8"))
    del raw["stages"]["full"]["kpis"]["picked_count"]
    work.write_text(json.dumps(raw), encoding="utf-8")
    found = pool(_run_dir(home), limits=None).noise
    assert "picked_count" not in found and found["total"] == tradeoff.MeasureNoise(0.0, math.inf)
    doc = _document(home, TWO, capsys)
    said = "the noise of Items picked is not known, so any difference in it counts"
    assert said in doc["notes"] and not any("noise of Total" in note for note in doc["notes"])
    assert _cli(home, home.parent / "goal.yaml") == 0
    assert said in capsys.readouterr().out.splitlines()

    # two runs per case: the paired estimate is the measure's own, whatever the check compared
    raw["stages"]["full"]["kpis"]["picked_count"] = {"across": {}, "runs": {
        "a": {"seeds": [0, 1], "values": [1.0, 2.0]}, "b": {"seeds": [0, 1], "values": [4.0, 3.0]}}}
    work.write_text(json.dumps(raw), encoding="utf-8")
    assert pool(_run_dir(home), limits=None).noise["picked_count"] == tradeoff.MeasureNoise(1.0, 1.0)


def test_two_runs_per_case_are_judged_one_by_one_and_averaged_per_case(home, capsys):
    path = _run_dir(home) / "evolvekit.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    stage = config["evaluate"]["stages"][-1]
    stage["seeds"] = 2
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    start = next(r["id"] for r in _rows(home) if r["operator"] == "human-seed")
    raw = {**ONE, "guardrails": [{"kpi": "total", "max": 1000}]}
    full = {r["id"] for r in _rows(home) if _full(r)}
    doc = _document(home, raw, capsys)
    assert {p["broke"] for p in doc["points"] if p["id"] in full} == {"Total was not recorded"}, "its second runs are missing"

    once = [e for e in _lines(_run_dir(home) / "events.jsonl") if e["type"] == "eval_finished" and e["stage"] == "full"]
    again = [{**e, "seed": 1, "kpis": {**e["kpis"], "total": e["kpis"]["total"] + (2 if e["instance"] == "s0" else 4)}}
             for e in reversed(once)]
    again = [{**e, "kpis": {**e["kpis"], "total": 5000.0}} if e["candidate_id"] != start and e["instance"] == "s1" else e
             for e in again]

    def write(events):
        (_run_dir(home) / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")

    write([*again, *once])
    assert pool(_run_dir(home), limits=None).per_case["total"] == [21.5 + 1, 25.0 + 2]
    doc = _document(home, raw, capsys)
    broke = {p["id"]: p["broke"] for p in doc["points"] if p["id"] in full}
    assert broke.pop(start) is None and set(broke.values()) == {"Total = 5,000 on s1 (limit: at most 1,000)"}

    del stage["instances"]  # a stage of one command: its runs have no case
    stage.update(inputs=["../../cases/s0.json"], command=stage["command"].replace("{instance}", "{inputs}"))
    for key in ("normalize", "workers", "retries", "pin_cpus"):
        stage.pop(key, None)
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    write([{k: v for k, v in e.items() if k not in ("instance", "attempt")} for e in [*once, *again]
           if e["instance"] == "s1"])
    doc = _document(home, raw, capsys)
    broke = {p["id"]: p["broke"] for p in doc["points"] if p["id"] in full}
    assert broke.pop(start) is None and set(broke.values()) == {"Total = 5,000 (limit: at most 1,000)"}


def test_a_failed_second_writing_of_the_start_does_not_hide_the_first(home, capsys):
    first = next(r for r in _rows(home) if r["operator"] == "human-seed")
    with (_run_dir(home) / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({**first, "rejected": True, "last_failure": "it fell over", "kpis": {}}) + "\n")
    doc = _document(home, ONE, capsys)
    assert doc["start"]["id"] == first["id"] and doc["start"]["values"]["picked_count"] == first["kpis"]["picked_count"]
    assert next(p for p in doc["points"] if p["id"] == first["id"])["full_data"]
