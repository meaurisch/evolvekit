"""A study of goals in order (`goal.levels`): folded into a trade-off of its levels when it can be, and run and checked
as before when it cannot (per group, a schedule, code, one held-back case, `run_test`), or when it was made before.

`golden/levels_unfolded.json` was made on the commit before the folding: what such a study compiles to, and the
verdict document of a levels run started before and resumed after. A change that means to change one makes it anew:

    python tests/test_levels_study.py

All data is made up: the toy harness, where more items picked cost a higher total.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
for where in (ROOT, Path(__file__).resolve().parent):
    if str(where) not in sys.path:
        sys.path.insert(0, str(where))

from evolvekit.harness import execute  # noqa: E402
from evolvekit.harness import study as studies  # noqa: E402
from evolvekit.harness.compile import compile_study  # noqa: E402
from evolvekit.harness.manifest import load_harness  # noqa: E402
from evolvekit.harness.plan import Plan  # noqa: E402
from evolvekit.harness.study import Study, load_study, save_study, study_from_template  # noqa: E402

pytestmark = pytest.mark.usefixtures("search_as_recorded")  # the trade-offs here are counted in

GOLDEN = Path(__file__).parent / "golden" / "levels_unfolded.json"
DEMO = ROOT / "harnesses" / "demo-tour"
SOURCE = (ROOT / "examples" / "cli-solver").resolve()
LEVELS = {"levels": [{"kpi": "total", "direction": "lower", "equal_within": "50 %"},
                     {"kpi": "picked_count", "direction": "higher"}]}
NIGHTS = {"windows": [{"days": ["mon", "tue", "wed", "thu", "fri"], "from": "01:00", "to": "06:00"}]}
QUIET = {"log": lambda _m: None}


def _plain(value, *paths: str):
    """`value` as JSON, with each of `paths` (this machine's) said as a word."""
    text = json.dumps(value, sort_keys=True)
    for n, path in enumerate(paths):
        for form in {path, Path(path).as_posix(), json.dumps(path)[1:-1]}:
            text = text.replace(form, f"<path {n}>")
    return json.loads(text)


def _folded(study: Study, harness) -> Study:
    """The study as a run of it is compiled: folded where the folding is (not on the commit before it)."""
    fold = getattr(studies, "fold", None)
    return study if fold is None else fold(study, harness)


def _levels_document(**more) -> dict:
    from test_study import EXAMPLE

    document = json.loads(json.dumps(EXAMPLE))
    document["cases"]["test"] = ["cases/d.json", "cases/e.json", "cases/f.json"]
    document.update(more)
    return document


def _compiled(tmp_path: Path) -> dict:
    """What a levels study that cannot be folded compiles to, by why it cannot."""
    from harness_toy import write_toy_harness
    from test_study import APPLICATION, _study_folder

    toy = load_harness(write_toy_harness(tmp_path / "toy"))
    found = {}
    for name, document in {"per group": _levels_document(per_group=True), "schedule": _levels_document(schedule=NIGHTS),
                           "one held-back case": _levels_document(cases={**_levels_document()["cases"],
                                                                         "test": ["cases/d.json"]})}.items():
        root = _study_folder(tmp_path / name.replace(" ", "-"), document)
        study = _folded(Study.parse(document), toy)
        config, run = compile_study(study, toy, Plan.fixed(children=6, generations=9, workers=2), root=root)
        found[name] = _plain({"config": config, "study_run": run}, APPLICATION)
    demo = load_harness(DEMO)
    code = study_from_template(demo, "faster", "F")
    code.code.repo, code.training, code.test = str(SOURCE), ["cases/a.json", "cases/b.json"], ["cases/c.json", "cases/d.json"]
    code.goal = [studies.GoalLevel("tour_length", "lower", "1 %"), studies.GoalLevel("longest_leg", "lower")]
    config, run = compile_study(_folded(code, demo), demo, Plan.fixed(), bakeoff=True)
    found["code"] = _plain({"config": config, "study_run": run}, str(SOURCE))
    return found


def _a_levels_home(base: Path) -> Path:
    """The toy study of two levels with three held-back cases, as `test_tradeoff_study` makes its homes."""
    from test_tradeoff_study import SLUG, a_home

    root = a_home(base, LEVELS, generations=3) / "studies" / SLUG
    items = json.loads((root / "cases" / "s2.json").read_text(encoding="utf-8"))["items"]
    for n in (3, 4):
        (root / "cases" / f"s{n}.json").write_text(
            json.dumps({"items": [{**item, "value": item["value"] + n} for item in items]}), encoding="utf-8")
    study = load_study(root)
    study.test = [f"cases/s{n}.json" for n in (2, 3, 4)]
    save_study(study, root)
    return root


def _run_test_config(base: Path) -> dict:
    """The config `run_test` writes of a levels study that could be folded: it never is."""
    from evolvekit import preflight

    root = _a_levels_home(base)
    original = preflight.preflight
    preflight.preflight = lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("not run"))
    try:
        with pytest.raises(RuntimeError, match="not run"):
            execute.run_test(root)
    finally:
        preflight.preflight = original
    config = yaml.safe_load((root / "preview" / "test-run" / "evolvekit.yaml").read_text(encoding="utf-8"))
    return _plain(config, sys.executable)


def _stopping(run_dir: Path):
    def log(message: str) -> None:
        if message.startswith("gen 1 "):
            (run_dir / execute.STOP_REQUEST).write_text("stop", encoding="utf-8")
    return log


VOLATILE = {"started_at", "finished_at", "resumed_at", "updated_at", "at", "elapsed_s", "duration_s", "active_s",
            "search_s", "seconds", "when", "pid", "took", "wall_s", "used_s"}


def _steady(value):
    """A document without what changes from one run to the next: times and process numbers."""
    if isinstance(value, dict):
        return {key: _steady(each) for key, each in value.items() if key not in VOLATILE}
    if isinstance(value, list):
        return [_steady(each) for each in value]
    return value


def _resumed_verdict(base: Path) -> dict:
    """The verdict document of a levels run that was started on the commit before the folding (its config with
    `score.levels`, its pinned study without `pick`), stopped in its search, and resumed."""
    from evolvekit.app.verdict import build_verdict

    root = _a_levels_home(base)
    run = root / "runs" / "r1"
    run.mkdir(parents=True)
    fold = getattr(studies, "fold", None)
    if fold is not None:  # started before: nothing folds it
        setattr(execute, "fold", lambda study, harness: study)
    try:
        job = execute.run_study(root, "r1", log=_stopping(run))
    finally:
        if fold is not None:
            setattr(execute, "fold", fold)
    assert job["phase"] == "stopped", job
    assert "levels" in yaml.safe_load((run / "evolvekit.yaml").read_text(encoding="utf-8"))["evaluate"]["score"]
    job = execute.resume_study(root, "r1", **QUIET)
    assert job["phase"] == "done", job
    return _plain(_steady(build_verdict(root, "r1")), str(root), sys.executable)


def make(base: Path) -> dict:
    return {"compiled": _compiled(base / "compiled"), "run_test": _run_test_config(base / "test"),
            "resumed": _resumed_verdict(base / "resumed")}


@pytest.fixture(scope="module")
def golden():
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_a_levels_study_that_cannot_be_folded_compiles_as_before(tmp_path, golden):
    assert _compiled(tmp_path) == golden["compiled"]


def test_run_test_never_folds(tmp_path, golden):
    assert _run_test_config(tmp_path) == golden["run_test"]


def test_a_levels_run_from_before_ends_with_the_verdict_it_had(tmp_path, golden):
    assert _resumed_verdict(tmp_path) == golden["resumed"]


# -- whole runs: who picks first ---------------------------------------------------------------------

HELD_BACK = ("s2", "s3", "s4")
USE = {"total": 0.06, "picked_count": 0.06}
KEEP = {"total": 0.0, "picked_count": 0.0}
"""What the held-back runs of a picked point gain (log gains): clearly on both measures, and nothing."""


class HeldBack:
    """The application on the held-back cases: the starting point gives 100 of each measure, any other
    combination `gains` of it, each run a little noisy; the search's own cases run the toy as they are."""

    def __init__(self, real, gains: dict) -> None:
        self.real, self.gains, self.runs = real, gains, []

    def __call__(self, argv, **how):
        given = dict(zip(argv, argv[1:]))
        case = Path(str(given.get("--case", ""))).stem
        if case not in HELD_BACK:
            return self.real(argv, **how)
        import math
        import random

        from evolvekit.evaluate.process import BoundedRun

        settings = json.loads(Path(how["cwd"], given["--values"]).read_text(encoding="utf-8"))
        start = settings["threshold"] == 3.0 and settings["factor"] == 1.0
        self.runs.append((start, case, given["--seed"]))
        kpis = {"guardrail_violation": 0.0, "solve_s": 0.0, "value_moved": 0.0}
        for kpi, sign in (("total", -1.0), ("picked_count", 1.0)):
            noise = random.Random(f"{case}/{given['--seed']}/{start}/{kpi}").gauss(0.0, 0.002)
            kpis[kpi] = 100.0 * math.exp(sign * ((0.0 if start else self.gains[kpi]) + noise))
        how["stderr_path"].write_text("", encoding="utf-8")
        how["stdout_path"].write_text(json.dumps({"kpis": kpis}) + "\n", encoding="utf-8")
        return BoundedRun(0, False, 0.0)


@contextlib.contextmanager
def held_back_gains(gains: dict):
    from evolvekit.evaluate import stages

    with pytest.MonkeyPatch.context() as patch:
        world = HeldBack(stages.run_bounded, gains)
        patch.setattr(stages, "run_bounded", world)
        yield world


def _home_of(root: Path) -> Path:
    return root.parents[1]


@pytest.fixture(scope="module")
def levels_ran(tmp_path_factory):
    """A study of two levels with three held-back cases, run once: it folds, and its search picks by itself."""
    root = _a_levels_home(tmp_path_factory.mktemp("levels"))
    with held_back_gains(USE):
        job = execute.run_study(root, "r1", **QUIET)
    return _home_of(root), job


@pytest.fixture
def levels_root(levels_ran, tmp_path):
    shutil.copytree(levels_ran[0], tmp_path / "home")
    return tmp_path / "home" / "studies" / "toy-depot"


def test_a_study_of_two_levels_ends_in_a_verdict_without_waiting(levels_ran, levels_root):
    from evolvekit.app.verdict import build_verdict
    from evolvekit.harness import picks
    from evolvekit.ledger import read_jsonl

    job, run = levels_ran[1], levels_root / "runs" / "r1"
    entry, = picks.entries(levels_root)
    assert (entry["by"], entry["run"], entry["state"], entry["n"]) == ("levels", "r1", "done", 1)
    assert set(entry["roles"]) == {"total", "picked_count"} and entry["decision"] == "use"
    assert job["phase"] == "done" and job["final"]["pick"] == 1 and job["final"]["decision"] == "use", job
    assert job["final"]["tradeoff"] == "tradeoff.json" and job["search"]["best_id"] is None
    document = json.loads((run / "tradeoff.json").read_text(encoding="utf-8"))
    first = next(p for p in document["points"] if p["rank"] == 1)
    assert entry["id"] == first["id"] and [lv["kpi"] for lv in document["goal"]["levels"]] == ["total", "picked_count"]
    assert any("balance_round" in row for row in read_jsonl(run / "runs.jsonl")), "the search traded its levels"
    config = yaml.safe_load((run / "evolvekit.yaml").read_text(encoding="utf-8"))
    assert [m["kpi"] for m in config["evaluate"]["score"]["measures"]] == ["total", "picked_count"]
    pinned = (run / "study.yaml").read_text(encoding="utf-8")
    assert pinned == (levels_root / "study.yaml").read_text(encoding="utf-8") + "pick: levels\n"
    assert "pick:" not in (levels_root / "study.yaml").read_text(encoding="utf-8")
    verdict = build_verdict(levels_root, "r1")
    assert verdict["decision"] == "use" and verdict["tradeoff"] == "runs/r1/tradeoff.json"
    assert job["plan"]["notes"] == [], "three held-back cases: no note that a use is unlikely"


def test_a_run_of_goals_in_order_says_its_goal_in_their_order(levels_root):
    from evolvekit.app import jobs

    study = execute.run_study_of(levels_root, levels_root / "runs" / "r1")
    goal = jobs._goal(study, execute.study_harness(levels_root))  # noqa: SLF001
    assert goal == {"kpi": "total", "says": "total, then items picked", "label": "Total, then items picked",
                    "direction": "lower", "first": "total", "tradeoff": True}


def _unpicked(root: Path) -> None:
    """The run as its search left it: no pick of it in the ledger, no check of it."""
    (root / "picks.json").unlink(missing_ok=True)
    shutil.rmtree(root / "runs" / "r1" / "confirm", ignore_errors=True)


def test_a_first_point_equal_to_the_start_within_the_tolerances_is_kept_and_spends_no_pick(levels_root, monkeypatch):
    from evolvekit.app.verdict import build_verdict
    from evolvekit.harness import picks

    _unpicked(levels_root)
    monkeypatch.setattr(picks, "roles_of_levels", lambda *a, **k: None)
    job = execute.final_check(levels_root, "r1", **QUIET)
    document = json.loads((levels_root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))
    first = next(p["id"] for p in document["points"] if p["rank"] == 1)
    assert job["phase"] == "done" and job["final"] == {"skipped": picks.EQUAL, "decision": "keep", "candidate": first,
                                                       "tradeoff": "tradeoff.json"}
    assert picks.entries(levels_root) == [] and not (levels_root / "runs" / "r1" / "confirm").exists()
    verdict = build_verdict(levels_root, "r1")
    assert verdict["decision"] == "keep" and "measures" not in verdict and "mean_pct" not in verdict
    assert verdict["line"] == "The best point equals the starting point within the tolerances."


def test_a_first_point_without_a_value_on_a_level_is_said_so_and_spends_no_pick(levels_root, monkeypatch):
    """M4 of the final review: a missing value is not "equal to the start within the tolerances"."""
    from evolvekit.app.verdict import build_verdict
    from evolvekit.harness import picks, rerank

    _unpicked(levels_root)
    own = rerank.document_of

    def without(found, goal, **how):
        document = own(found, goal, **how)
        next(p for p in document["points"] if p["rank"] == 1)["values"]["picked_count"] = None
        return document

    monkeypatch.setattr(rerank, "document_of", without)
    job = execute.final_check(levels_root, "r1", **QUIET)
    said = "the first point in the order of the goal's levels has no value of items picked, so the search picked none"
    assert job["phase"] == "done" and job["final"] == {"skipped": said, "tradeoff": "tradeoff.json"}
    assert picks.entries(levels_root) == [] and not (levels_root / "runs" / "r1" / "confirm").exists()
    verdict = build_verdict(levels_root, "r1")
    assert verdict["line"] == said[0].upper() + said[1:] + "." and "within the tolerances" not in verdict["advice"]


def test_a_first_point_that_is_the_starting_point_checks_nothing(levels_root, monkeypatch):
    from evolvekit.harness import picks, rerank

    _unpicked(levels_root)
    own = rerank.document_of

    def start_first(found, goal, **how):
        document = own(found, goal, **how)
        for point in document["points"]:
            point["rank"] = 1 if point["id"] == document["start"]["id"] else point["rank"] and point["rank"] + 1
        return document

    monkeypatch.setattr(rerank, "document_of", start_first)
    job = execute.final_check(levels_root, "r1", **QUIET)
    assert job["final"] == {"skipped": "the starting point stayed the best: there is nothing to check",
                            "tradeoff": "tradeoff.json"} and picks.entries(levels_root) == []


def test_memory_adds_up_a_use_of_a_traded_study(levels_root):
    from evolvekit.app.store import Home
    from evolvekit.harness import memory, picks

    learned = memory.learned(Home(_home_of(levels_root)), "toy")
    entry, = picks.entries(levels_root)
    assert [s["decision"] for s in learned["studies"]] == ["use"]
    for name in ("threshold", "factor"):
        assert learned["settings"][name]["winners"] == [
            {"value": entry["settings"][name], "study": "toy-depot", "finished_at": learned["studies"][0]["finished_at"]}]


@pytest.fixture(scope="module")
def bend_ran(tmp_path_factory):
    """A trade-off of two measures whose search picks the bend, with three held-back cases, run once with a torn
    ledger: its own pick is refused, and the run is as its search left it."""
    from test_tradeoff_study import TWO

    root = _a_levels_home(tmp_path_factory.mktemp("bend"))
    study = load_study(root)
    study.goal, study.measures, study.pick = [], [studies.GoalMeasure(m["kpi"], m["direction"]) for m in TWO], "bend"
    save_study(study, root)
    (root / "picks.json").write_text("{torn", encoding="utf-8")
    job = execute.run_study(root, "r1", **QUIET)
    return _home_of(root), job


@pytest.fixture
def bend_root(bend_ran, tmp_path):
    shutil.copytree(bend_ran[0], tmp_path / "home")
    root = tmp_path / "home" / "studies" / "toy-depot"
    (root / "picks.json").unlink()
    return root


def test_a_torn_ledger_ends_the_run_done_with_its_sentence(bend_ran):
    job = bend_ran[1]
    assert job["phase"] == "done" and set(job["final"]) == {"skipped", "tradeoff"}, job
    assert job["final"]["skipped"].startswith("toy-depot/picks.json cannot be read, so no point can be checked")
    assert not (bend_ran[0] / "studies" / "toy-depot" / "runs" / "r1" / "confirm").exists()


def test_the_search_picks_the_bend(bend_root):
    from evolvekit.harness import picks

    with held_back_gains(USE) as world:
        job = execute.final_check(bend_root, "r1", **QUIET)
    document = json.loads((bend_root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))
    bend = next(s["id"] for s in document["suggested"] if s["why"] == "the bend")
    entry, = picks.entries(bend_root)
    assert (entry["by"], entry["id"], job["final"]["pick"], job["phase"]) == ("bend", bend, 1, "done")
    assert world.runs, "its check ran on the held-back cases"
    before = (bend_root / "runs" / "r1" / "job.json").read_bytes()
    with pytest.raises(picks.PickRefused, match="every pick of run r1 is finished, so no check of it is waiting"):
        execute.final_check(bend_root, "r1", **QUIET)
    assert len(picks.entries(bend_root)) == 1, "a run with a pick picks nothing more"
    assert (bend_root / "runs" / "r1" / "job.json").read_bytes() == before


def test_a_traded_study_s_keep_is_listed_and_adds_nothing(bend_root):
    from evolvekit.app.store import Home
    from evolvekit.harness import memory

    with held_back_gains(KEEP):
        assert execute.final_check(bend_root, "r1", **QUIET)["final"]["decision"] == "keep"
    learned = memory.learned(Home(_home_of(bend_root)), "toy")
    assert [s["decision"] for s in learned["studies"]] == ["keep"] and learned["settings"] == {}


def _refused(root: Path) -> dict:
    from evolvekit.harness import picks

    job = execute.final_check(root, "r1", **QUIET)
    assert job["phase"] == "done" and set(job["final"]) == {"skipped", "tradeoff"}, job
    assert not (root / "runs" / "r1" / "confirm").exists() and not [
        e for e in picks.entries(root) if e["run"] == "r1"], "nothing is spent"
    return job["final"]


def test_a_bend_that_does_not_exist_ends_the_run_done(bend_root, monkeypatch):
    from evolvekit.evaluate import tradeoff
    from evolvekit.harness import picks

    monkeypatch.setattr(tradeoff, "_bend", lambda *a: None)
    assert _refused(bend_root)["skipped"] == picks.NO_BEND


def test_a_full_ledger_ends_the_run_done(bend_root):
    from test_picks import another, write_ledger

    write_ledger(bend_root, *(another(bend_root, n, run=f"old{n}") for n in (1, 2, 3)))
    assert _refused(bend_root)["skipped"] == ("the three picks of this study are used; a new study that holds back "
                                              "other cases can check more")


def test_one_held_back_case_ends_the_run_done(bend_root):
    run = bend_root / "runs" / "r1"
    study = execute.run_study_of(bend_root, run)
    study.test = study.test[:1]
    save_study(study, run)
    assert _refused(bend_root)["skipped"] == "a point is checked on at least two held-back cases, and this study holds back one"


def test_held_back_cases_that_share_content_end_the_run_done(bend_root):
    shutil.copy(bend_root / "cases" / "s2.json", bend_root / "cases" / "s4.json")
    assert _refused(bend_root)["skipped"] == ("held-back cases cases/s2.json and cases/s4.json have the same content; "
                                              "keep only one of each in the study before a point is picked")


def test_a_search_stopped_on_request_picks_nothing_by_itself(bend_root):
    from evolvekit.harness import picks

    path = bend_root / "runs" / "r1" / "job.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state.update(phase="stopped", search={**state["search"], "stop_reason": "stopped on request"})
    path.write_text(json.dumps(state), encoding="utf-8")
    job = execute.final_check(bend_root, "r1", **QUIET)
    assert job["final"] == {"skipped": execute.NOT_CHECKED, "tradeoff": "tradeoff.json"} and picks.entries(bend_root) == []


def test_a_study_that_waits_picks_nothing(bend_root):
    from evolvekit.harness import picks

    run = bend_root / "runs" / "r1"
    study = execute.run_study_of(bend_root, run)
    study.pick = "wait"
    save_study(study, run)
    job = execute.final_check(bend_root, "r1", **QUIET)
    assert job["final"] == {"skipped": execute.NOT_CHECKED, "tradeoff": "tradeoff.json"} and picks.entries(bend_root) == []


def test_a_goal_changed_by_the_assistant_drops_a_pick_that_does_not_go_with_it(bend_root):
    from evolvekit.app import assistant

    assert load_study(bend_root).pick == "bend"
    assistant.apply_card(bend_root, {"kind": "goal", "levels": [{"kpi": "total", "direction": "lower"}]})
    assert load_study(bend_root).pick == "" and "pick:" not in (bend_root / "study.yaml").read_text(encoding="utf-8")


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        made = make(Path(folder))
    GOLDEN.write_text(json.dumps(made, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {GOLDEN}")
