"""One balance for every reader of a run that trades measures, and what its progress says.

Each round of such a run scores under its own balance, so the scores in `runs.jsonl` are numbers of
different scales. Nothing outside the search may read them: every reader sees the rows under the one
fixed view. The test of that is the scramble: with every stored score replaced by a random number,
every document, every list and the next round of a resumed run are the same. All data is made up.
"""

from __future__ import annotations

import json
import math
import random
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from evolvekit import leaderboard
from evolvekit.app import jobs, tries
from evolvekit.app.server import STATUS_FILES, AppServer, _run_stamp
from evolvekit.app.verdict import best_so_far, build_verdict
from evolvekit.candidate import SEED_OPERATOR
from evolvekit.cli import main
from evolvekit.config import build_config
from evolvekit.dashboard import PAGE, export_html
from evolvekit.economics import series
from evolvekit.evaluate import balance as balance_module
from evolvekit.evaluate import tradeoff
from evolvekit.evaluate.balance import BALANCE_FILE, HELD_OPEN, BalanceBook, shown, trades, under_view
from evolvekit.evaluate.noise import Noise
from evolvekit.evaluate.tradeoff import MeasureNoise, curve, curve_by_round, margin_of
from evolvekit.events import read_events
from evolvekit.harness import HarnessError
from evolvekit.harness.execute import write_exports
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.rerank import pool
from evolvekit.harness.study import load_study, save_study
from evolvekit.leaderboard import rank, read_rows
from evolvekit.ledger import read_jsonl
from evolvekit.search.driver import Driver
from evolvekit.status import build_status, candidate_details, render_text
from _speed import cpu_s, unit_s
from harness_toy import write_toy_harness
from test_tradeoff_search import Filmed, Killed, World, the_rows

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
TOTAL = {"kpi": "total", "direction": "minimize", "positive": True, "says": "cost",
         "at_worst": {"value": 0.12, "relative": True}}
PICKED = {"kpi": "picked_count", "direction": "maximize", "positive": True, "says": "deliveries per hour"}
SLUG = "toy-depot"
SCORES = ("score", "public_score", "ranking_score")
NOTHING = {"measures": [], "curve": 0, "ids": [], "best": {}, "series": []}


class Shop(World):
    """`World` in the toy harness's measures, with some settings that crash; `broken`: stages that always do."""

    broken: frozenset = frozenset()

    def solve(self, stage, seed, p):
        said = super().solve(stage, seed, p)
        return {"total": said["cost"], "picked_count": said["speed"], "trucks": said["trucks"]}

    def run(self, argv, **kw):
        stage, flags = argv[1], argv[3:]
        p = {flag[2:]: value for flag, value in zip(flags[::2], flags[1::2])}
        crashes = p["mode"] == "c" and int(p["n"]) > (4 if stage == "full" else 14)
        self.fail = {stage} if crashes or stage in self.broken else set()
        return super().run(argv, **kw)


def raw_config(*, score=None, generations=5):
    def stage(name, **extra):
        return {"id": name, "kind": "command", "kpis_from": "stdout", "timeout": 60, "seeds": 2, **extra,
                "command": f"solver {name} {{seed}} {{params}}"}

    return {
        "problem": {"description": "Tune four settings.", "parameters": {
            "x": {"type": "float", "low": 0.0, "high": 1.0, "default": 0.3},
            "y": {"type": "float", "low": 0.0, "high": 1.0, "default": 0.2},
            "n": {"type": "int", "low": 1, "high": 20, "default": 4},
            "mode": {"type": "choice", "choices": ["a", "b", "c"], "default": "a"},
        }},
        "evaluate": {
            "stages": [{"id": "static", "kind": "builtin-static"},
                       stage("screen", promote={"top_k_per_generation": 4, "adapt": True}), stage("full")],
            "score": score or {"measures": [TOTAL, PICKED]},
        },
        "search": {
            "operators": {"param_lhs": 0.25, "param_local": 0.5, "param_tpe": 0.25},
            "children_per_generation": 8, "generations": generations, "seed": 16,
        },
        "budget": {"max_full_evals_per_day": 500}, "stop": {"patience": 20},
    }


def a_home(base: Path) -> Path:
    """A library home with a toy study whose goal is the trade-off."""
    toy = write_toy_harness(base / "toy")
    home = base / "home"
    assert main(["study", "new", "Toy depot", "--harness", str(toy), "--template", "tune", "--home", str(home)]) == 0
    folder = home / "studies" / SLUG
    for sample in sorted((toy / "samples").glob("*.json")):
        shutil.copy(sample, folder / "cases" / sample.name)
    study = load_study(folder)
    study.application_path = sys.executable
    study.training, study.test = ["cases/s0.json", "cases/s1.json"], ["cases/s2.json"]
    study.budget.hours = 0.5
    save_study(study, folder)
    path = folder / "study.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["kpis"] = {"total": {"from": "harness"}, "picked_count": {"from": "harness"}}
    document["goal"] = {"measures": [{"kpi": "total", "direction": "lower", "at_worst": "12 %"},
                                     {"kpi": "picked_count", "direction": "higher"}]}
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    assert len(load_study(folder).measures) == 2
    return home


@pytest.fixture(scope="module")
def films(tmp_path_factory):
    """A finished search, and copies of it taken on the way: after the starting point, in the middle of
    round 2, and with the rows of round 2 written but the round not closed."""
    base = tmp_path_factory.mktemp("readers")
    home = a_home(base)
    film = {name: base / name for name in ("0 finished", "mid-round", "2 recorded")}
    with pytest.MonkeyPatch.context() as patch:
        Shop().install(patch)
        # The toy world needs a round that adds nothing to the curve: that is the one mix a round (a mix for every
        # combination, the default, keeps finding something). The default is tested in `test_tradeoff_mixes.py`.
        patch.setattr(Driver, "_breed_mixed", lambda self, generation, plan: self._breed_shared(generation, plan))
        Filmed(build_config(raw_config(), base_dir=base), run_dir=base / "done", film=film).run()
    for folder in (base / "done", *film.values()):
        (folder / "evolvekit.yaml").write_text(yaml.safe_dump(raw_config(), sort_keys=False), encoding="utf-8")
        shutil.copy(home / "studies" / SLUG / "study.yaml", folder / "study.yaml")
        job = {"phase": "stopped", "pid": 2 ** 22 + 7, "plan": {"hours": 0.5, "rounds": 5, "generations": 5},
               "started_at": "2026-11-30T08:00:00+00:00", "finished_at": "2026-11-30T09:00:00+00:00",
               "search": {"generations": 5, "aborted": False, "stop_reason": "5 rounds ran",
                          "best_id": next(r["id"] for r in reversed(the_rows(folder)) if r["competes"])}}
        if folder.name == "done":
            job.update(phase="done", final={"skipped": "no point of the trade-off has been checked"})
        (folder / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return base


@pytest.fixture
def world(monkeypatch):
    return Shop().install(monkeypatch)


@pytest.fixture
def home(films, tmp_path):
    shutil.copytree(films / "home", tmp_path / "home")
    return tmp_path / "home"


def placed(films, home, name) -> Path:
    run = home / "studies" / SLUG / "runs" / "r1"
    shutil.copytree(films / name, run)
    return run


def a_goal(root):
    return jobs._goal(load_study(root), load_harness(root / "harness"))


def scramble(run_dir: Path) -> int:
    """Every stored score of every row, failed ones included, replaced by a random number: how many there were."""
    rng, count, rows = random.Random(1), 0, []
    for row in read_jsonl(run_dir / "runs.jsonl"):
        holders = [(row, key) for key in SCORES if row.get(key) is not None]
        holders += [(row["stage_scores"], stage) for stage in row.get("stage_scores") or {}]
        holders += [(kept, "score") for kept in (row.get("behaviour_values") or {}).values()]
        for holder, key in holders:
            holder[key] = rng.uniform(-50, 50)
        count += len(holders)
        rows.append(row)
    (run_dir / "runs.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8", newline="\n")
    path = run_dir / "archive.json"  # in the scores of the round it was written in
    archive = json.loads(path.read_text(encoding="utf-8"))
    for cell in archive["cells"]:
        cell["fitness"], cell["score"] = rng.uniform(-50, 50), rng.uniform(-50, 50)
    path.write_text(json.dumps(archive), encoding="utf-8")
    return count


def readers(run_dir: Path, capsys) -> dict:
    """What every reader of a run says."""
    root, told = run_dir.parents[1], {}
    tries._cache.clear()
    document = build_status(run_dir, now=NOW)
    assert document["errors"] == []
    told["status"], told["text"] = document, render_text(document)
    board = run_dir / "board.html"
    for argv in (["status"], ["leaderboard", "--html", str(board)]):
        assert main([*argv, "--run-dir", str(run_dir)]) == 0
        told[argv[0]] = capsys.readouterr().out
    told["html"] = board.read_text(encoding="utf-8")
    board.unlink()
    rows = read_rows(run_dir)
    told["rows"] = rows
    told["markdown"] = leaderboard.render_markdown(rows, usage=list(read_jsonl(run_dir / "usage.jsonl")))
    told["rank"] = [(r["id"], r["score"], r["ranking_score"]) for r in rank(rows, 99)]
    told["series"] = [vars(point) for point in series(rows)]
    told["tries"] = tries.digest(run_dir)
    told["details"] = candidate_details(run_dir)
    told["best so far"] = best_so_far(run_dir, a_goal(root))
    told["jobs"] = jobs.status(root, "r1", lambda d: build_status(d, now=NOW))
    told["results"] = jobs.results(root, "r1", lambda d: build_status(d, now=NOW))
    told["verdict"] = build_verdict(root, "r1")
    read = pool(run_dir, limits=None)
    told["trade-off"] = a_document(read)
    return json.loads(json.dumps(told, default=str))


def a_document(read):
    goal = tradeoff.Goal(tuple(read.rules[k] for k in ("total", "picked_count")))
    return tradeoff.document(study="s", goal=goal, start=read.start, rows=read.rows, noise=read.noise, rules=read.rules)


def same(one, other, path=""):
    """The first difference, said with its path."""
    if isinstance(one, dict) and isinstance(other, dict):
        assert list(one) == list(other), path
        for key in one:
            if key not in ("generated_at", "now_h", "end_h"):
                same(one[key], other[key], f"{path}/{key}")
    elif isinstance(one, list) and isinstance(other, list):
        assert len(one) == len(other), path
        for n, (a, b) in enumerate(zip(one, other)):
            same(a, b, f"{path}/{n}")
    else:
        assert one == other, path


# -- the scramble -----------------------------------------------------------


def test_the_search_has_all_that_no_reader_may_read(films):
    rows = the_rows(films / "done")
    assert [r for r in rows if r.get("last_failure") and r.get("stage_measures") and r["score"] is not None]
    assert [r for r in rows if r.get("last_failure") and not r.get("stage_measures") and r["score"] is not None]
    assert [r for r in rows if r["gated"]] and [r for r in rows if r["behaviour_twin_id"]]
    assert {r["balance_round"] for r in rows if "balance_round" in r} == {0, 1, 2, 3, 4, 5}


@pytest.mark.parametrize("name", ["done", "mid-round", "2 recorded", "0 finished"])
def test_no_reader_reads_a_score_of_another_round(name, films, home, capsys):
    run = placed(films, home, name)
    before = readers(run, capsys)
    assert scramble(run) >= (5 if name == "0 finished" else 40)
    same(before, readers(run, capsys))


@pytest.mark.parametrize("name", ["mid-round", "2 recorded"])
def test_the_next_round_of_a_resumed_run_reads_none_either(name, films, world, tmp_path):
    kept = ("id", "operator", "parent_id", "inspiration_ids", "params", "score", "stage_scores", "stage_measures", "cell",
            "gated", "competes", "rejected", "behaviour_twin_id")
    stands, bred = [], []
    for number in (0, 1):
        run = tmp_path / f"run{number}"
        shutil.copytree(films / name, run)
        if number:
            assert scramble(run) > 40
        driver = Filmed(build_config(raw_config(), base_dir=films), run_dir=run, kill_at_breed=4)
        with pytest.raises(Killed):
            driver.run()
        for stand in driver.stands.values():  # a failed one has its failure score, which is in no comparison
            stand["scores"] = {i: v for i, v in stand["scores"].items() if not driver.by_id[i].last_failure}
        stands.append(json.loads(json.dumps({str(k): v for k, v in driver.stands.items()}, default=str, skipkeys=True)))
        bred.append([{k: r.get(k) for k in kept} for r in the_rows(run) if r["generation"] == 3])
    assert len(bred[0]) == 8 and list(stands[0]) == ["3", "4"]
    same(stands[0], stands[1])
    same(bred[0], bred[1])


def test_every_row_a_reader_gets_is_under_the_view_and_a_failed_one_has_no_score(films):
    run = films / "done"
    rows, book = the_rows(run), BalanceBook._read(run / "work" / BALANCE_FILE)
    for row, seen in zip(rows, read_rows(run, veto=False)):
        assert seen["id"] == row["id"]
        if row.get("last_failure") or not row.get("stage_measures"):
            assert [seen[k] for k in SCORES] == [None] * 3, row["id"]
        else:
            deepest = [s for s in row["stages_reached"] if s in row["stage_measures"]][-1]
            assert seen["score"] == book.score(deepest, row["stage_measures"][deepest], book.view)
        assert set(seen["stage_scores"]) == set(row.get("stage_measures") or {})
        for stage, kept in (seen.get("behaviour_values") or {}).items():
            assert kept.get("score") == seen["stage_scores"].get(stage)


def test_a_run_of_one_measure_is_read_as_it_always_was(world, tmp_path):
    config = raw_config(score={"objective": "total", "direction": "minimize"}, generations=1)
    run = tmp_path / "run"
    Driver(build_config(config, base_dir=tmp_path), run_dir=run).run()
    rows = the_rows(run)
    (run / "work" / BALANCE_FILE).write_text('{"schema": 1}', encoding="utf-8")  # not this run's: not read
    assert not trades(rows) and under_view(rows, run) is rows
    assert shown(rows, run)[0] is rows and shown(rows, run)[1] is None
    document = build_status(run)
    found = document["progress"]["tradeoff"]
    assert found == {"available": False, "why": "the run trades no measures (evaluate.score.measures)", **NOTHING}
    assert list(document["objective"]) == ["name", "direction", "known", "unit"]
    assert document["progress"]["improvement"]["why"] != "the goal is a trade-off: see progress.tradeoff"
    assert "trade-off" not in render_text(document) and "equal weights" not in leaderboard.render_html(rows)
    assert leaderboard.render_markdown(rows).startswith("| # | id |")


# -- before there is a view, and when it cannot be read --------------------------


def no_score(document):
    progress = document["progress"]
    assert progress["best"] is None
    assert (progress["baseline"]["score"], progress["baseline"]["fitness"]) == (None, None)
    assert document["candidates"] and all((c["score"], c["fitness"]) == (None, None) for c in document["candidates"])
    assert all(cell["fitness"] is None for cell in document["archive"]["cells"])
    assert all(point["best_fitness"] is None for point in progress["series"])
    assert not [point for pair in progress["screening"]["pairs"] for point in pair["points"]]
    assert progress["improvement"]["score_abs"] is None
    assert {k: progress["tradeoff"][k] for k in ("available", *NOTHING)} == {"available": False, **NOTHING}


@pytest.mark.parametrize("damage", ["gone", "damaged"])
def test_without_the_view_no_score_is_shown_rather_than_scores_of_several_rounds(damage, films, home, capsys):
    run = placed(films, home, "done")
    path = run / "work" / BALANCE_FILE
    if damage == "gone":
        path.unlink()
    else:
        path.write_text("{", encoding="utf-8")
    document = build_status(run)
    assert document["errors"] == []
    no_score(document)
    assert document["progress"]["tradeoff"]["why"] == (
        "the run's balances (work/balance.json) are not on record, so its scores have no one scale and are not shown")
    readers(run, capsys)
    assert rank(read_rows(run), 5) == []


ENDED = "the run ended before the starting point had finished the full cases"


def test_before_the_starting_point_has_finished(world, tmp_path):
    class Dies(Driver):
        def _evaluate_and_record(self, *a, **kw):
            raise Killed

    with pytest.raises(Killed):
        Dies(build_config(raw_config(), base_dir=tmp_path), run_dir=tmp_path / "run").run()
    ended = build_status(tmp_path / "run")
    assert ended["errors"] == [] and ended["candidates"] == []
    assert ended["progress"]["tradeoff"] == {"available": False, "why": ENDED, **NOTHING}
    events = tmp_path / "run" / "events.jsonl"
    lines = [line for line in events.read_text(encoding="utf-8").splitlines() if '"run_crashed"' not in line]
    events.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert build_status(tmp_path / "run")["progress"]["tradeoff"] == {
        "available": False, "why": "the starting point has not finished the full cases yet", **NOTHING}


@pytest.mark.parametrize("stage", ["screen", "full"])
def test_a_starting_point_that_failed_has_no_scale(stage, world, tmp_path, capsys):
    world.broken = frozenset({stage})
    Driver(build_config(raw_config(), base_dir=tmp_path), run_dir=tmp_path / "run").run()
    document = build_status(tmp_path / "run")
    assert document["errors"] == []
    no_score(document)
    assert document["progress"]["tradeoff"]["why"] == ENDED
    for command in ("status", "leaderboard"):
        assert main([command, "--run-dir", str(tmp_path / "run")]) == 0


@pytest.mark.parametrize("stage", ["screen", "full"])
def test_a_starting_point_that_breaks_a_limit_has_no_curve_and_the_status_says_why(stage, world, tmp_path, capsys):
    """Its limits are judged stage by stage; whichever it breaks is the reason, not cases it had no chance to finish."""
    raw = raw_config()
    raw["evaluate"]["gates"] = [{"kpi": "trucks", "max": 0}]
    if stage == "full":  # the screen's own values never break it
        solve = Shop.solve
        world.solve = lambda name, seed, p: {**solve(world, name, seed, p), **({"trucks": 0} if name == "screen" else {})}
    run = tmp_path / "run"
    Driver(build_config(raw, base_dir=tmp_path), run_dir=run).run()
    seed = next(row for row in the_rows(run) if row["operator"] == SEED_OPERATOR)
    assert seed["gated"].startswith("trucks = ") and ("full" in seed["stages_reached"]) == (stage == "full")
    document = build_status(run)
    assert document["errors"] == []
    assert document["progress"]["tradeoff"] == {
        "available": False, "why": "the starting point breaks a limit of the study", **NOTHING}
    assert main(["status", "--run-dir", str(run)]) == 0
    # A session that runs it again has not judged it yet.
    events = run / "events.jsonl"
    started = next(json.loads(line) for line in events.read_text(encoding="utf-8").splitlines() if '"run_started"' in line)
    with events.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({**started, "seq": 10_000, "session": "again"}) + "\n")
    assert build_status(run)["progress"]["tradeoff"]["why"] == "the starting point has not finished the full cases yet"


@pytest.fixture
def held(monkeypatch):
    """`work/balance.json` is held open by another program, as Windows says it."""
    real = Path.read_text
    state = SimpleNamespace(on=True, asked=0)

    def read_text(self, *a, **kw):
        if self.name == BALANCE_FILE and state.on:
            state.asked += 1
            raise PermissionError(13, "in use", str(self))
        return real(self, *a, **kw)

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(balance_module.time, "sleep", lambda s: None)
    return state


def test_a_balance_file_held_open_shows_no_scores_says_so_and_fails_no_poll(films, home, held, capsys):
    run = placed(films, home, "done")
    root = run.parents[1]
    tries._cache.clear()
    document = build_status(run, now=NOW)
    assert document["errors"] == [HELD_OPEN] and held.asked
    no_score(document)
    assert document["progress"]["tradeoff"]["why"] == HELD_OPEN
    assert document["health"]["state"] == "finished" and document["instances"] is not None
    assert HELD_OPEN in render_text(document)
    for argv in (["status"], ["leaderboard"], ["leaderboard", "--html", str(run / "x.html")]):
        assert main([*argv, "--run-dir", str(run)]) == 0
        assert HELD_OPEN in capsys.readouterr().out
    answer = jobs.status(root, "r1", build_status)
    assert answer["best"]["pct"] is None and answer["best"]["line"] == HELD_OPEN[:1].upper() + HELD_OPEN[1:] + "."
    assert jobs.results(root, "r1", build_status)["learned_pct"] is None
    assert build_verdict(root, "r1")["learned_from"]["pct"] is None
    assert best_so_far(run, a_goal(root)) == {"id": None, "pct": None}
    asked = held.asked
    assert tries.digest(run)["available"] and held.asked == asked, "the tries read no score"
    assert candidate_details(run)
    export_html(run, run / "page.html")
    assert pool(run, limits=None).rows, "a re-rank reads no score"
    with pytest.raises(OSError, match="held open"):
        read_rows(run)  # what acts on a score does not act on none
    held.on = False
    assert build_status(run, now=NOW)["errors"] == []


def test_the_app_builds_a_document_again_that_could_not_read_the_view(films, home, held):
    run = placed(films, home, "done")
    server = SimpleNamespace(lock=threading.Lock(), _status_cache={})
    assert AppServer.status_document(server, run)["errors"] == [HELD_OPEN]
    held.on = False  # and no file of the run has changed
    document = AppServer.status_document(server, run)
    assert document["errors"] == [] and document["progress"]["tradeoff"]["available"]
    assert AppServer.status_document(server, run) is document


def test_the_view_is_a_reason_to_build_the_document_again(films, home):
    assert f"work/{BALANCE_FILE}" in STATUS_FILES
    run = placed(films, home, "done")
    before, path = _run_stamp(run), run / "work" / BALANCE_FILE
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert _run_stamp(run) != before


# -- what a run that trades measures says ------------------------------------------


def test_nothing_says_by_how_much_the_best_at_equal_weights_improved(films):
    run = films / "done"
    document = build_status(run)
    progress, first = document["progress"], rank(read_rows(run), 1)[0]
    assert progress["best"]["id"] == document["best"]["id"] == first["id"]
    assert progress["best"]["fitness"] == first["ranking_score"]
    assert progress["improvement"] == {
        "pct": None, "objective_abs": None, "score_abs": progress["best"]["fitness"] - progress["baseline"]["fitness"],
        "verdict": "none", "why": "the goal is a trade-off: see progress.tradeoff"}
    assert [p["improvement_pct"] for p in progress["series"]] == [None] * 6
    fitness = [p["best_fitness"] for p in progress["series"]]
    assert fitness == sorted(fitness) and fitness[-1] == progress["best"]["fitness"], "one scale"
    flags = {e["generation"]: e["curve_changed"] for e in read_events(run) if e["type"] == "generation_finished"}
    assert {False, True} == set(flags.values())
    assert [g["improved"] for g in progress["generations"]] == [n > 0 and flags[n] for n in range(6)]


def test_nothing_says_where_the_first_at_equal_weights_wins_and_loses(tmp_path):
    """Per case, on the first measure alone, it would say by how much one combination improved."""
    run = a_tradeoff_run(tmp_path / "run", [{"kpi": "cost", "direction": "minimize"}, {"kpi": "speed", "direction": "maximize"}],
                         {"a": (1, {"cost": 9.0, "speed": 6.0})}, starts={"cost": 10.0, "speed": 5.0})
    with (run / "events.jsonl").open("a", encoding="utf-8") as events:
        for name, cost in (("s", 10.0), ("a", 9.0)):
            for case in ("north", "south"):
                events.write(json.dumps({"type": "eval_finished", "candidate_id": name, "stage": "full", "instance": case,
                                         "seed": 0, "ok": True, "kpis": {"cost": cost, "speed": 5.0}}) + "\n")
    document = build_status(run)
    assert document["errors"] == [] and document["best"]["id"] == "a"
    assert document["instances"] == {"available": False, "rows": [], "why": "the goal is a trade-off: see progress.tradeoff"}
    assert document["objective"]["tradeoff"] is True


DRAWS = r"""
globalThis.Node = class {};
const node = () => Object.assign(new Node(), { style: { setProperty() {} }, kids: [], setAttribute() {}, addEventListener() {}, removeEventListener() {},
  append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; }, replaceWith() {}, focus() {},
  classList: { add() {}, remove() {}, toggle() {} }, dataset: {}, clientWidth: 900, querySelectorAll: () => [],
  querySelector: () => null, getBoundingClientRect: () => ({}) });
const text = (n) => n == null ? "" : typeof n === "object" ? (n.kids || []).map(text).join(" ") + " " + (n.textContent || "") : String(n);
globalThis.document = { ...node(), createElement: node, createElementNS: node, createTextNode: (t) => String(t), getElementById: node,
  documentElement: node(), body: node() };
globalThis.window = globalThis; globalThis.location = { search: "", hash: "", pathname: "/" };
globalThis.history = { replaceState() {} }; globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ addEventListener() {} });
globalThis.setInterval = globalThis.setTimeout = globalThis.queueMicrotask = globalThis.requestAnimationFrame = () => 0;
globalThis.fetch = () => new Promise(() => {}); globalThis.EventSource = class {}; globalThis.ResizeObserver = class { observe() {} };
const [script, doc] = JSON.parse(require("fs").readFileSync(0, "utf8"));
const draw = new Function(script + ";return (doc) => { ui.doc = doc; const both = (f) => [true, false].map((t) => { ui.chartTable = t; return f(doc); });"
  + "return [renderBest(doc), both(renderProgress), renderCandidates(doc), drawProgress(doc, 900)]; };")();
process.stdout.write(draw(doc).flat(9).map(text).join(" "));
"""


def drawn(page, document):
    """What the page writes of `document`: its best, its progress as a chart and as a table, and its list, onto nodes that only
    keep their text."""
    script = page[page.index("<script>") + len("<script>"): page.rindex("</script>")]
    done = subprocess.run(["node", "-e", DRAWS], input=json.dumps([script, document]), capture_output=True, text=True,
                          encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-1500:]
    return done.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the page's script")
def test_the_dashboard_hands_out_no_best_of_a_trade_off(films):
    page = PAGE.read_text(encoding="utf-8")
    assert "const traded = (doc) => !!doc.objective?.tradeoff;" in page
    assert page.count(leaderboard.RANKED) == 1 and "First at equal weights" in page
    assert "const copy = tr ? null :" in page
    assert page.count("improvement(base, ") == 4 and page.count("(tr ? \"\" : ") == 2, "the detail and the point of a chart too"
    for words in ('traded(doc) ? "finished, nothing added to the trade-off" : "finished, no improvement"',
                  "const isBest = !traded(doc) && p.id === doc.best?.id", '${traded(doc) ? FIRST : "best"} ${val(current.best)}',
                  '"Per instance", traded(doc) ? "The goal is a trade-off: no candidate is the best." : '):
        assert page.count(words) == 1, words
    document = build_status(films / "done")
    assert document["objective"]["tradeoff"] is True
    for doc, is_one in ((document, False), ({**document, "objective": {**document["objective"], "tradeoff": None}}, True)):
        said = drawn(page, doc)
        for words in ("Best configuration", "Copy parameters as JSON", "Copy code", "vs baseline", "current best", "best is"):
            assert (words in said) is is_one, words
        assert ("First at equal weights" in said) is not is_one and (leaderboard.RANKED in said) is not is_one


def test_the_screening_s_pairs_are_both_under_the_view(films):
    run = films / "done"
    book, rows = BalanceBook._read(run / "work" / BALANCE_FILE), {r["id"]: r for r in the_rows(run)}
    (pair,) = build_status(run)["progress"]["screening"]["pairs"]
    assert pair["n"] >= 5
    for point in pair["points"]:
        measured = rows[point["id"]]["stage_measures"]
        assert point["earlier"] == book.score("screen", measured["screen"], book.view)
        assert point["later"] == book.score("full", measured["full"], book.view)


def test_the_archive_s_cells_are_under_the_view_while_the_search_runs(films):
    run = films / "2 recorded"
    written = json.loads((run / "archive.json").read_text(encoding="utf-8"))
    seen = {r["id"]: r["ranking_score"] for r in read_rows(run)}
    shown_cells = build_status(run)["archive"]["cells"]
    assert written["balance_round"] == 1
    assert [c["fitness"] for c in shown_cells] == [seen[c["elite"]] for c in written["cells"]]
    assert [c["fitness"] for c in shown_cells] != [c["fitness"] for c in written["cells"]]
    cells = leaderboard.viewed_archive(written, read_rows(run))["cells"]
    assert [c["score"] for c in cells] == [c["fitness"] for c in cells] == [c["fitness"] for c in shown_cells]


def test_a_list_by_score_says_what_it_is_ranked_at(films, home, capsys):
    run = placed(films, home, "done")
    assert leaderboard.RANKED == "ranked at equal weights; the trade-off is in `progress.tradeoff`"
    assert main(["status", "--run-dir", str(run)]) == 0
    said = capsys.readouterr().out
    assert said.count(leaderboard.RANKED) == 2  # the document's text, and the list below it
    assert "\nbest " not in said and said.count("\nfirst        : ") == 2, "nothing is the best of a trade-off"
    assert main(["leaderboard", "--run-dir", str(run), "--html", str(run / "b.html")]) == 0
    assert capsys.readouterr().out.startswith(leaderboard.RANKED + "\n\n| # |")
    assert leaderboard.RANKED in (run / "b.html").read_text(encoding="utf-8")


def test_the_run_ends_with_the_board_under_the_view(world, tmp_path, capsys):
    path = tmp_path / "evolvekit.yaml"
    path.write_text(yaml.safe_dump(raw_config(generations=2)), encoding="utf-8")
    assert main(["run", "--config", str(path), "--run-dir", str(tmp_path / "run"), "--quiet"]) == 0
    out = capsys.readouterr().out
    best = rank(read_rows(tmp_path / "run"), 1)[0]
    assert leaderboard.RANKED in out and f"| 1 | {best['id']} " in out and f"| {best['score']:.6g} |" in out
    assert f"\nfirst       : {best['id']}  {best['score']:.6g}  (at equal weights)\n" in out
    assert "best score" not in out and "best rank" not in out and "\nimprovement" not in out, "nothing is the best of a trade-off"


def test_the_app_names_no_best_of_a_trade_off(films, home, capsys):
    run = placed(films, home, "done")
    root, best_id = run.parents[1], json.loads((run / "job.json").read_text(encoding="utf-8"))["search"]["best_id"]
    rows = the_rows(run)  # the one the search ended on differs in a setting the study tunes
    for row in rows:
        row["params"] = {**(row["params"] or {}), "threshold": 7.5 if row["id"] == best_id else 3.0}
    (run / "runs.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    assert best_id not in (rows[0]["id"], None)
    tries._cache.clear()
    results = jobs.results(root, "r1", build_status)
    assert (results["best_id"], results["is_seed"], results["improvement_pct"], results["learned_pct"]) == (
        None, False, None, None)
    assert results["headline"] == "No point of the trade-off has been checked."
    assert results["by_case"]["learned"] == [] and not [row for row in results["changed"] if row["changed"]]
    assert [k["training"]["best"] for k in results["kpis"]] == [None] * len(results["kpis"])
    assert [d["name"] for d in results["downloads"]] == ["report"]
    document = build_verdict(root, "r1")
    assert document["learned_from"]["pct"] is None and not [row for row in document["changed"] if row["changed"]]
    assert best_so_far(run, a_goal(root)) == {"id": None, "pct": None}
    answer = jobs.status(root, "r1", build_status)["best"]
    assert (answer["id"], answer["pct"], answer["says"]) == (None, None, None)
    digest = tries.digest(run)
    assert digest["combinations"] and digest["best"] == [] and not [c for c in digest["combinations"] if c["best"]]
    with pytest.raises(HarnessError, match="no combination has been chosen yet"):
        write_exports(root, run)
    with pytest.raises(jobs.AppError, match="no combination has been chosen yet"):
        jobs.download(root, "r1", "settings_json", build_status)
    with pytest.raises(jobs.AppError, match="no combination has been chosen yet"):
        jobs.next_study(None, root, "r1")
    assert b"No point of the trade-off" in jobs.download(root, "r1", "report", build_status)[0]
    assert main(["export", "--run-dir", str(run)]) == 1
    assert "no combination has been chosen yet" in capsys.readouterr().err
    chosen = rank(read_rows(run), 1)[0]
    assert main(["export", "--run-dir", str(run), "--candidate", chosen["id"], "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out) == chosen["params"]


def test_the_run_s_own_log_compares_no_scores_of_rounds(films):
    lines = [e["message"].strip() for e in read_events(films / "done") if e["type"] == "log" and "economics" in e["message"]]
    assert lines == ["economics  cum=$0.0000"] * 5


def test_a_try_that_gives_up_too_much_says_so_in_one_sentence(films, home):
    run = placed(films, home, "done")
    tries._cache.clear()
    gated = {r["id"]: r["gated"] for r in the_rows(run) if r["gated"]}
    assert set(gated.values()) == {"gives up more than 12 % on cost"}
    excluded = {c["id"]: c["excluded"] for c in tries.digest(run)["combinations"] if c["id"] in gated}
    assert excluded == dict.fromkeys(gated, "Gives up more than 12 % on cost")


# -- progress.tradeoff ----------------------------------------------------------------


def test_progress_tradeoff_s_keys(films):
    found = build_status(films / "done")["progress"]["tradeoff"]
    assert found == json.loads(json.dumps(found, allow_nan=False))
    assert list(found) == ["available", "why", "measures", "curve", "ids", "best", "series"]
    assert found["available"] is True
    assert found["measures"] == [
        {"kpi": "total", "says": "cost", "direction": "lower", "unit": "%", "compared": "log"},
        {"kpi": "picked_count", "says": "deliveries per hour", "direction": "higher", "unit": "%", "compared": "log"}]
    assert found["curve"] == len(found["ids"]) == len(set(found["ids"])) >= 4
    assert list(found["best"]) == ["total", "picked_count"]
    for best in found["best"].values():
        assert list(best) == ["id", "gain", "gain_pct"] and best["id"] in found["ids"]
        assert best["gain"] == best["gain_pct"] > 0
    assert [p["generation"] for p in found["series"]] == [0, 1, 2, 3, 4, 5]
    assert all(list(p) == ["generation", "curve", "changed", "best_gain_pct"] for p in found["series"])
    assert found["series"][0] == {
        "generation": 0, "curve": 1, "changed": True, "best_gain_pct": {"total": 0.0, "picked_count": 0.0}}
    assert found["series"][-1]["curve"] == found["curve"]
    assert found["series"][-1]["best_gain_pct"] == {kpi: best["gain_pct"] for kpi, best in found["best"].items()}
    for kpi in found["best"]:
        gains = [p["best_gain_pct"][kpi] for p in found["series"]]
        assert gains == sorted(gains)


def test_progress_tradeoff_is_the_document_s_curve_and_the_book_s(films, home):
    run = placed(films, home, "done")
    found, document = build_status(run)["progress"]["tradeoff"], a_document(pool(run, limits=None))
    points, book = {p["id"]: p for p in document["points"]}, BalanceBook._read(run / "work" / BALANCE_FILE)
    assert set(found["ids"]) == set(book.view.front) == {p["id"] for p in document["points"] if p["on_curve"]}
    for kpi, best in found["best"].items():
        assert best["gain_pct"] == pytest.approx(points[best["id"]]["gain_pct"][kpi])
        assert best["gain_pct"] == pytest.approx(max(points[i]["gain_pct"][kpi] for i in found["ids"]))


def test_after_the_starting_point_alone_the_curve_is_it(films):
    document = build_status(films / "0 finished")
    found, seed = document["progress"]["tradeoff"], the_rows(films / "0 finished")[0]["id"]
    assert found["available"] and (found["curve"], found["ids"]) == (1, [seed])
    assert found["best"] == {kpi: {"id": seed, "gain": 0.0, "gain_pct": 0.0} for kpi in ("total", "picked_count")}
    assert [p["changed"] for p in found["series"]] == [True]
    assert "trade-off    : 1 combination on the curve; no gain on any measure yet" in render_text(document).splitlines()


def test_a_round_that_is_not_closed_has_not_said_whether_the_curve_changed(films):
    found = build_status(films / "2 recorded")["progress"]
    assert [p["changed"] for p in found["tradeoff"]["series"]] == [True, True, None]
    assert [g["improved"] for g in found["generations"]][:3] == [False, True, False]


def test_progress_tradeoff_in_the_text(films):
    document = build_status(films / "done")
    found, lines = document["progress"]["tradeoff"], render_text(document).splitlines()
    cost, speed = (found["best"][k]["gain_pct"] for k in ("total", "picked_count"))
    assert (f"trade-off    : {found['curve']} combinations on the curve; cost up to {cost:.1f} % lower, deliveries per hour "
            f"up to {speed:.1f} % higher than the starting point") in lines
    best = document["progress"]["best"]
    assert [line for line in lines if line.startswith(("best ", "improvement ", "first "))] == [
        f"first        : {best['id']}  {best['objective']:.6g}  (n={best['n']}, generation {best['generation']}; "
        "at equal weights)"]
    assert "better" not in "\n".join(lines) and "improve" not in "\n".join(lines)


def a_tradeoff_run(folder: Path, measures, values, *, starts, rows=()):
    """A run directory written by hand. `values`: per id its round and its measures; `rows`: more of them, with what else
    their row says."""
    (folder / "work").mkdir(parents=True)
    described = [{"positive": False, "says": "", "at_worst": None, **m} for m in measures]
    started = {"type": "run_started", "objective": measures[0]["kpi"], "direction": measures[0]["direction"],
               "measures": described, "session": "s", "seq": 1,
               "stages": [{"id": "full", "kind": "command", "final": True, "seeds": 1}]}
    (folder / "events.jsonl").write_text(json.dumps(started) + "\n", encoding="utf-8")

    def row(name, number, own, **extra):
        return {"id": name, "generation": number, "operator": "param_lhs", "score": 1.0, "ranking_score": 1.0,
                "public_score": 1.0, "stages_reached": ["full"], "kpis": own, "stage_scores": {"full": 1.0},
                "stage_measures": {"full": {m["kpi"]: own[m["kpi"]] for m in measures}}, "balance_round": number,
                "competes": True, "rejected": False, "replicates": 1, **extra}

    written = [row("s", 0, starts, operator=SEED_OPERATOR), *(row(i, n, own) for i, (n, own) in values.items()),
               *(row(i, n, own, **extra) for i, n, own, extra in rows)]
    (folder / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in written), encoding="utf-8")
    direction = {"minimize": "lower", "maximize": "higher"}
    book = BalanceBook(folder / "work" / BALANCE_FILE, [
        tradeoff.Measure(m["kpi"], direction[m["direction"]], positive=m.get("positive", False)) for m in measures], 1, "full")
    book.set_start("full", starts)
    for number in (0, max(n for n, _ in values.values())):
        book.close_round(number, written, noise=Noise())
    return folder


def test_a_measure_whose_starting_value_is_0_has_a_gain_and_no_percentage(tmp_path):
    run = a_tradeoff_run(tmp_path / "run", [{"kpi": "late", "direction": "minimize", "says": "lateness"},
                                            {"kpi": "cost", "direction": "minimize", "positive": True, "says": "cost"}],
                         {"a": (1, {"late": -0.25, "cost": 100.0}), "b": (1, {"late": 0.5, "cost": 90.0})},
                         starts={"late": 0.0, "cost": 100.0})
    document = build_status(run)
    assert document["errors"] == []
    found = document["progress"]["tradeoff"]
    assert found["measures"][0] == {"kpi": "late", "says": "lateness", "direction": "lower", "unit": "", "compared": "absolute"}
    assert found["best"]["late"] == {"id": "a", "gain": 0.25, "gain_pct": None}
    assert found["best"]["cost"]["id"] == "b" and found["best"]["cost"]["gain_pct"] == pytest.approx(10.0)
    assert [p["best_gain_pct"]["late"] for p in found["series"]] == [None, None]
    assert "lateness up to 0.25 lower, cost up to 10.0 % lower than the starting point" in render_text(document)


def test_a_measure_compared_in_its_own_units_has_its_unit(tmp_path):
    """Task 4 of plan v2-1d (Decision 11): `progress.tradeoff.measures[].unit` is the measure's own unit, as the run
    describes it (`run_started`), where it was empty: "%" for a measure compared in percent, else its unit, as
    `tradeoff.document` words it, so the app, the CLI and `tradeoff.json` agree. Made up: lateness in stops."""
    run = a_tradeoff_run(tmp_path / "run", [{"kpi": "late", "direction": "minimize", "says": "lateness", "unit": "stops"},
                                            {"kpi": "cost", "direction": "minimize", "positive": True, "says": "cost",
                                             "unit": "EUR"}],
                         {"a": (1, {"late": -0.25, "cost": 100.0}), "b": (1, {"late": 0.5, "cost": 90.0})},
                         starts={"late": 0.0, "cost": 100.0})
    document = build_status(run)
    found = document["progress"]["tradeoff"]
    assert [(m["unit"], m["compared"]) for m in found["measures"]] == [("stops", "absolute"), ("%", "log")]
    late, cost = (tradeoff.Measure("late", "lower", unit="stops"), tradeoff.Measure("cost", "lower", unit="EUR", positive=True))
    start = tradeoff.Start("s", {"late": 0.0, "cost": 100.0})
    assert [("%" if tradeoff.unit_of(m, start) == "log" else m.unit) for m in (late, cost)] == ["stops", "%"]
    assert "lateness up to 0.25 stops lower, cost up to 10.0 % lower than the starting point" in render_text(document)


def test_what_breaks_a_limit_or_was_stopped_is_not_on_the_curve_and_a_twin_with_full_data_is(tmp_path):
    twin = {"rejected": True, "behaviour_twin_id": "s", "competes": False}
    run = a_tradeoff_run(
        tmp_path / "run",
        [{"kpi": "cost", "direction": "minimize", "positive": True, "at_worst": {"value": 0.1, "relative": True}},
         {"kpi": "speed", "direction": "maximize", "positive": True}],
        {"a": (1, {"cost": 100.0, "speed": 6.0}), "lost": (1, {"cost": 150.0, "speed": 50.0})},
        starts={"cost": 100.0, "speed": 5.0},
        rows=[("gated", 1, {"cost": 10.0, "speed": 60.0}, {"gated": "missed = 2 > 0", "competes": False}),
              ("crashed", 1, {"cost": 10.0, "speed": 60.0}, {"last_failure": "x", "competes": False}),
              ("twin", 1, {"cost": 90.0, "speed": 5.0}, twin),
              ("double", 1, {"cost": 80.0, "speed": 5.0, "guardrail_violation": 1.0}, twin)])
    found = build_status(run)["progress"]["tradeoff"]
    assert found["ids"] == ["a", "twin"] and found["best"]["cost"]["id"] == "twin"


def test_the_book_of_other_measures_is_not_the_run_s(tmp_path):
    run = a_tradeoff_run(tmp_path / "run", [{"kpi": "cost", "direction": "minimize"}, {"kpi": "speed", "direction": "maximize"}],
                         {"a": (1, {"cost": 9.0, "speed": 6.0})}, starts={"cost": 10.0, "speed": 5.0})
    event = json.loads((run / "events.jsonl").read_text(encoding="utf-8"))
    event["measures"][1]["kpi"] = "noise"
    (run / "events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
    document = build_status(run)
    assert document["errors"] == [] and document["progress"]["tradeoff"]["available"] is False


@pytest.mark.parametrize("gains, said", [
    ({"cost": 2.04, "speed": 4.0}, "2 combinations on the curve; cost up to 2.0 % lower, speed up to 4.0 % higher than the "
                                   "starting point"),
    ({"cost": 0.0, "speed": 4.0}, "2 combinations on the curve; speed up to 4.0 % higher than the starting point; no gain on "
                                  "cost yet"),
    ({"cost": -10.0, "speed": 0.0004}, "2 combinations on the curve; speed up to 0.0004 % higher than the starting point; no "
                                       "gain on cost yet"),
    ({"cost": -10.0, "speed": 0.0}, "2 combinations on the curve; no gain on any measure yet"),
    ({}, "2 combinations on the curve; no gain on any measure yet"),
])
def test_the_text_says_up_to_only_of_a_gain(gains, said):
    measures = [{"kpi": k, "says": k, "unit": "%", "direction": way} for k, way in (("cost", "lower"), ("speed", "higher"))]
    best = {k: {"id": "a", "gain": v, "gain_pct": v} for k, v in gains.items()}
    document = {"progress": {"tradeoff": {"available": True, "measures": measures, "curve": 2, "best": best}}}
    assert f"trade-off    : {said}" in render_text(document).splitlines()


# -- the curve, round by round ------------------------------------------------------------


@pytest.mark.parametrize("seed", range(30))
def test_the_curve_grown_round_by_round_is_the_curve_of_the_whole_pool(seed):
    rng = random.Random(seed)
    kpis = ("a", "b", "c")[: rng.choice((2, 3))]
    noise = {k: MeasureNoise(rng.choice((0.0, 0.1, 0.4)), rng.choice((2.0, math.inf))) for k in kpis}
    gains, runs, rounds = {}, {}, []
    for number in range(rng.randint(2, 9)):
        rounds.append([f"{number}-{n}" for n in range(rng.randint(0, 12))])
        for name in rounds[-1]:
            gains[name] = {k: rng.choice((rng.gauss(0, 1), float(rng.randint(-2, 2)))) for k in kpis}
            if rng.random() < 0.05:
                gains[name][kpis[0]] = None
            runs[name] = rng.choice((1, 1, 2, 5))

    def margins(n):
        return {k: margin_of(noise[k], n) for k in kpis}

    grown = curve_by_round(rounds, gains, margins, runs=runs)
    assert len(grown) == len(rounds)
    for number, on in enumerate(grown):
        so_far = {i: gains[i] for names in rounds[: number + 1] for i in names}
        assert on == curve(so_far, margins, runs=runs)[0], number


def on_an_arc(rng, share):
    """A point of the unit arc for a `share` of the time, else one inside it."""
    t, r = rng.random() * math.pi / 2, 1.0 if rng.random() < share else 0.8 * rng.random()
    return {"a": r * math.cos(t), "b": r * math.sin(t)}


def test_300_rows_of_40_rounds_stay_quick(tmp_path):
    rng = random.Random(5)
    run = a_tradeoff_run(tmp_path / "run", [{"kpi": "a", "direction": "maximize"}, {"kpi": "b", "direction": "maximize"}],
                         {f"c{n}": (1 + n * 40 // 300, on_an_arc(rng, 0.3)) for n in range(300)}, starts={"a": 0.0, "b": 0.0})
    documents = []
    unit = unit_s()
    took = cpu_s(lambda: documents.append(build_status(run)), before=balance_module._grown.cache_clear)
    document = documents[-1]
    print(f"the status of 300 rows: {took:.3f} s, {took / unit:.1f} units")
    found = document["progress"]["tradeoff"]
    assert document["errors"] == [] and len(found["series"]) == 41 and found["curve"] > 60
    # Judged against this machine's own speed (`_speed`), where the bound was one second: the curve of each
    # of the 40 rounds is grown from the round before (`curve_by_round`), not built again from the first row.
    assert took < 2 * unit


def test_3000_full_rows_with_a_third_on_the_curve_stay_quick_and_are_grown_once(tmp_path):
    rng = random.Random(3)
    book = BalanceBook(tmp_path / "none.json", [tradeoff.Measure("a", "higher"), tradeoff.Measure("b", "higher")], 1, "full")
    book.starts = {"full": {"a": 0.0, "b": 0.0}}
    rows = []
    for n in range(3000):
        own = on_an_arc(rng, 0.3)
        rows.append({"id": f"c{n}", "generation": n // 75, "operator": "param_lhs", "kpis": own, "stages_reached": ["full"],
                     "stage_measures": {"full": own}})
    made = []
    unit = unit_s()
    took = cpu_s(lambda: made.append(book.progress(rows, noise=Noise())), before=balance_module._grown.cache_clear)
    gains, rounds = made[-1]
    print(f"the progress of 3000 rows: {took:.3f} s, {took / unit:.1f} units")
    assert took < 12 * unit, "judged against this machine's own speed (`_speed`), where the bound was 3 s"
    assert len(gains) == 3000 and len(rounds) == 40 and 800 < len(rounds[-1][1]) < 1000
    assert book.progress(rows, noise=Noise()) == (gains, rounds)
    assert balance_module._grown.cache_info().hits == 1
