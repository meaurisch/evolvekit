"""A study that trades measures, from its start to its end: it ends with its curve.

Such a study has no one answer, so nothing is checked on the held-back cases and nothing is exported:
the run ends with `tradeoff.json`, which is the search's own curve and what `study rerank` makes of the
same goal. All data is made up: the toy harness, where more items picked cost a higher total.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from evolvekit.app import assistant, jobs, report, work
from evolvekit.app.api import _document as study_document
from evolvekit.app.compare import compare
from evolvekit.app.store import Home
from evolvekit.app.verdict import build_verdict
from evolvekit.cli import main
from evolvekit.evaluate.balance import BALANCE_FILE, BalanceBook
from evolvekit.harness import execute, rerank
from evolvekit.harness.execute import (continue_study, final_check, read_job, resume_study, run_study, study_harness)
from evolvekit.harness.study import load_study, save_study
from evolvekit.ledger import read_jsonl
from evolvekit.status import build_status
from evolvekit.stopping import STOP_REQUEST
from harness_toy import MANIFEST, TEMPLATES, write_toy_harness

SLUG = "toy-depot"
LOWER_TOTAL = {"kpi": "total", "direction": "lower"}
MORE_PICKED = {"kpi": "picked_count", "direction": "higher"}
TWO = [LOWER_TOTAL, MORE_PICKED]
CAPPED = [{**LOWER_TOTAL, "at_worst": "8 %"}, MORE_PICKED]
THREE = [*TWO, {"kpi": "value_moved", "direction": "lower"}]
LINE = "No point of the trade-off has been checked."
ADVICE = "Keep today's settings: a point is checked on at least two held-back cases, and this study holds back one."
"""What to do: of this study, which holds back one case, no point can be picked (`verdict.pick_state`)."""
SKIPPED = "no point of the trade-off has been checked"
QUIET = {"log": lambda _m: None}


def a_home(base: Path, goal: dict, generations: int = 2) -> Path:
    """A library home with a toy study: two training cases, one held back, one run per case, no time in the numbers."""
    manifest = {**MANIFEST, "time_limit": {"accepts": False, "default_s": 30, "min_s": 1}}
    names = {m["kpi"] for m in goal.get("measures") or goal["levels"]}
    template = {**TEMPLATES["tune"], "kpis": {name: {"from": "harness"} for name in MANIFEST["kpis"] if name in names},
                "goal": goal}
    toy = write_toy_harness(base / "toy", manifest=manifest, templates={"tune": template})
    runner = (toy / "runner.py").read_text(encoding="utf-8")
    (toy / "runner.py").write_text(
        runner.replace('* settings["factor"]\n', '* settings["factor"] + 3 * len(picked)\n'), encoding="utf-8")
    sdk = (toy / "evk_harness.py").read_text(encoding="utf-8")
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
    study.plan = {"auto": False, "children": 4, "generations": generations}
    save_study(study, folder)
    return home


def a_study(base: Path, measures, generations: int = 2) -> Path:
    root = a_home(base, {"measures": measures}, generations) / "studies" / SLUG
    assert [m.kpi for m in load_study(root).measures] == [m["kpi"] for m in measures]
    return root


def the_document(run_dir: Path) -> dict:
    return json.loads((run_dir / "tradeoff.json").read_text(encoding="utf-8"),
                      parse_constant=lambda word: pytest.fail(f"{word} in the document"))


def on_curve(document: dict) -> set[str]:
    return {p["id"] for p in document["points"] if p["on_curve"]}


def the_front(run_dir: Path) -> set[str]:
    return set(BalanceBook._read(run_dir / "work" / BALANCE_FILE).view.front)


def stopping_after(run_dir: Path, text: str):
    """A log that asks for a stop at the first line that has `text`."""
    def log(message: str) -> None:
        if text in message:
            (run_dir / STOP_REQUEST).write_text("stop", encoding="utf-8")
    return log


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    """The home of a finished study of two measures, run through the command line; at most 8 % of total may be given up."""
    root = a_study(tmp_path_factory.mktemp("traded"), CAPPED, generations=3)
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        assert main(["study", "run", str(root), "--run-id", "r1"]) == 0
    assert said.getvalue().splitlines()[-3:] == [
        "study run r1: done", f"final check: {SKIPPED}", f"the trade-off: {root / 'runs' / 'r1' / 'tradeoff.json'}"]
    return root.parents[1]


@pytest.fixture
def root(ran, tmp_path):
    shutil.copytree(ran, tmp_path / "home")
    return tmp_path / "home" / "studies" / SLUG


# -- how it ends ----------------------------------------------------------------------


def test_the_study_ends_with_its_curve_and_nothing_checked_or_exported(root):
    run = root / "runs" / "r1"
    job = read_job(run)
    assert job["phase"] == "done" and job["final"] == {"skipped": SKIPPED, "tradeoff": "tradeoff.json"}
    assert job["search"]["best_id"] is None and job["search"]["generations"] == 3
    assert not (run / "confirm").exists() and not (run / "downloads").exists()
    document = the_document(run)
    assert (document["schema"], document["study"]) == (1, SLUG)
    assert [(m["kpi"], m["says"], m["direction"], m["at_worst"]) for m in document["goal"]["measures"]] == [
        ("total", "Total", "lower", {"value": 0.08, "relative": True}), ("picked_count", "Items picked", "higher", None)]
    assert document["picks"] == {"allowed": 3, "used": [], "left": 3}
    assert len(on_curve(document)) >= 2 and document["suggested"]


def test_the_document_s_curve_is_the_search_s_the_status_document_s_and_rerank_s(root, tmp_path, capsys):
    run = root / "runs" / "r1"
    document = the_document(run)
    assert on_curve(document) == the_front(run) == set(build_status(run)["progress"]["tradeoff"]["ids"])
    goal = tmp_path / "same.yaml"
    goal.write_text(yaml.safe_dump({"goal": {"measures": CAPPED}}), encoding="utf-8")
    capsys.readouterr()
    assert main(["study", "rerank", SLUG, "--goal", str(goal), "--home", str(root.parents[1]), "--json"]) == 0
    again = json.loads(capsys.readouterr().out)
    assert {**again, "notes": None} == {**document, "notes": None}
    assert document["notes"][:len(again["notes"])] == again["notes"]
    assert the_document(run) == document, "a re-rank leaves the run's own document as it is"


def test_the_notes_say_what_was_checked_how_long_the_search_ran_and_what_broke_a_limit(root):
    document = the_document(root / "runs" / "r1")
    broke = [p for p in document["points"] if p["broke"]]
    assert broke
    count = f"{len(broke)} combination{'s' if len(broke) != 1 else ''} broke a limit you set"
    assert document["notes"][-3:] == ["no point has been checked on the held-back cases",
                                      "the search ran 3 rounds and ended because the planned rounds were done", count]


def test_a_combination_kept_out_for_what_it_gives_up_says_so(root):
    run = root / "runs" / "r1"
    gated = {r["id"] for r in read_jsonl(run / "runs.jsonl") if r["gated"]}
    broke = {p["id"]: p["broke"] for p in the_document(run)["points"] if p["broke"]}
    assert gated and gated <= set(broke)
    assert set(broke.values()) == {"gives up more than 8 % on Total"}
    said = jobs.status(root, "r1", build_status)
    noun = "1 combination gave up too much on total and does not count." if len(gated) == 1 else (
        f"{len(gated)} combinations gave up too much on total and do not count.")
    assert said["gated_line"] == noun


@pytest.mark.parametrize("reason, words", [
    ("generations exhausted", "the planned rounds were done"),
    ("the run directory already holds its 3 planned generation(s); `--generations K` runs K more",
     "the planned rounds were done"),
    ("converged: no round added to the trade-off for 3 rounds", "it settled: no round added to the trade-off beyond the noise"),
    ("stop.patience reached: no combination added to the trade-off for 5 generation(s)",
     "it settled: no round added to the trade-off beyond the noise"),
    ("time limit reached (0.5 h)", "its time was used"),
    ("time limit: round 4 would not finish", "its time was used"),
    ("stopped on request", "it was stopped"),
    ("the AI budget was used up: $1.00 of $1.00", "the AI budget was used up"),
    ("budget.max_full_evals_per_day reached (500)", "the day's limit on full runs was reached"),
])
def test_how_a_search_stopped_in_words(reason, words):
    assert execute._ended_words({"stop_reason": reason, "generations": 1}) == (
        f"the search ran 1 round and ended because {words}")


def test_a_stop_without_plain_words_is_quoted_and_none_is_left_out():
    assert execute._ended_words({"stop_reason": "the moon.", "generations": 2}) == "the search ran 2 rounds and ended (the moon)"
    assert execute._ended_words({"generations": 0}) == "the search ran 0 rounds"
    assert execute._ended_words({}) == ""


# -- what the app and the command line say --------------------------------------------


def test_the_verdict_document_is_skipped_and_claims_nothing(root, capsys):
    document = build_verdict(root, "r1")
    assert (document["decision"], document["line"], document["advice"]) == ("skipped", LINE, ADVICE)
    assert document["reason"] == SKIPPED and document["tradeoff"] == "runs/r1/tradeoff.json"
    assert "mean_pct" not in document and "rule" not in document
    assert not {"found", "near", "why_not_search"} & set(document), "no point of a trade-off is the search's best"
    assert document["files"] == [] and document["changed"] == []
    text = report.render_report(document, jobs.results(root, "r1", build_status), root=root)
    for word in ("nothing better", "nothing was held back", "stayed the best", "Probably", "95 %", "What changed",
                 "Nothing changed"):
        assert word not in json.dumps(document) + text
    capsys.readouterr()
    assert main(["study", "verdict", SLUG, "--home", str(root.parents[1])]) == 0
    assert capsys.readouterr().out.splitlines() == [LINE, ADVICE, "the trade-off: runs/r1/tradeoff.json"]


def test_the_state_line_and_study_status_say_that_no_point_was_checked(root, capsys):
    card = jobs.state_line(root, load_study(root), build_status)
    assert card["line"] == "finished · no point of the trade-off has been checked"
    assert (card["decision"], card["verdict"]["line"], card["verdict"]["advice"]) == ("skipped", LINE, ADVICE)
    assert card["goal"] == {"says": "total and items picked", "label": "Total and items picked", "direction": "lower",
                            "tradeoff": True}
    capsys.readouterr()
    assert main(["study", "status", SLUG, "--home", str(root.parents[1])]) == 0
    assert capsys.readouterr().out.splitlines()[:3] == [card["line"], LINE, ADVICE]


def test_the_run_s_status_says_what_is_on_the_trade_off(root):
    said, document = jobs.status(root, "r1", build_status), the_document(root / "runs" / "r1")
    found = on_curve(document) - {document["start"]["id"]}
    best = {kpi: max(p["gain_pct"][kpi] for p in document["points"] if p["on_curve"]) for kpi in ("total", "picked_count")}
    assert (said["phase"], said["sentence"], said["series"]) == ("done", "Finished: no point has been checked.", [])
    assert (said["best"]["pct"], said["best"]["says"], said["best"]["id"]) == (None, None, None)
    assert best["total"] > 0 and best["picked_count"] > 0
    assert said["best"]["line"] == (
        f"The search found {len(found)} combination{'s' if len(found) != 1 else ''} no other beats on every measure: "
        f"total up to {best['total']:.1f} % lower, items picked up to {best['picked_count']:.1f} % higher than the starting "
        "point (Toy's own defaults), on the 2 cases the search learned from (one run each). No point has been checked.")
    assert said["goal"]["tradeoff"] is True and said["can_check"] is False
    assert said["final"]["tradeoff"] == "tradeoff.json"
    assert said["rule"] is None and said["rule_note"] is None, "no rule decides a trade-off: no point of it is checked"


def test_the_results_the_report_and_the_summary_do_not_say_a_case_was_checked(root):
    results = jobs.results(root, "r1", build_status)
    assert (results["headline"], results["final"]["line"], results["final"]["advice"]) == (LINE, LINE, ADVICE)
    assert results["final"]["state"] == "skipped" and not results["final"].get("recheck")
    assert "was checked on" not in results["summary_text"] and "1 held-back case was not run" in results["summary_text"]
    page = jobs.report_html(results)
    assert "nothing was held back" not in page and LINE in page
    assert "The final check" not in page and ">Best<" not in page and ">Start<" in page, "nothing was checked, or is the best"
    assert "What changed" not in page and "Held back, and not run: s2." in page and "Held back for the final check" not in page
    markdown = report.render_report(build_verdict(root, "r1"), results, root=root)
    assert markdown.splitlines()[-1] == "- runs/r1/tradeoff.json"


def test_the_starting_point_is_not_handed_out_as_what_the_search_found(root):
    results = jobs.results(root, "r1", build_status)
    assert results["changed"] == [] and "kept as they were" not in results["summary_text"]
    said = json.dumps(assistant._run_words(jobs.status(root, "r1", build_status), results))
    assert "(kept)" not in said and "what changed" not in said and "95 %" not in said + results["summary_text"]


def test_the_engine_s_words_promise_no_check_of_a_trade_off(root, capsys, monkeypatch):
    """Before the run, while it goes and after it: the time of a check is kept, and no point is checked yet. The setup
    page's own words: `test_app_page.py`, the Goal row and the plan bar."""
    home = root.parents[1]
    assert jobs.status(root, "r1", build_status)["notes"] == []
    server = SimpleNamespace(status_document=build_status)
    monkeypatch.setattr(work, "preview_state", lambda *args: None)
    monkeypatch.setattr(work, "test_run_state", lambda *args: None)
    assert study_document(SimpleNamespace(home=Home(home), server=server), SLUG)["notes"] == []
    for command in (["check", SLUG], ["compile", SLUG]):
        assert main(["study", *command, "--home", str(home)]) == 0
        said = capsys.readouterr().out
        assert "is unlikely" not in said and "a final check" not in said, said
    assert "kept for checking a point you pick on 1 held-back case (no point is checked yet)" in said
    plan = execute.plan_for(load_study(root), study_harness(root), {})
    assert plan.notes == [] == plan.to_json()["notes"] and "a final check" not in plan.summary()
    logged: list[str] = []
    continue_study(root, "r1", hours=0.0005, log=logged.append)
    assert [line for line in logged if line.endswith(", then the trade-off again")]


def test_a_compare_reads_the_goal_as_a_trade_off(root):
    both = compare(Home(root.parents[1]), f"{SLUG}/r1", f"{SLUG}/r1")
    assert both["a"]["goal"] == {"says": "total and items picked", "direction": "lower", "tradeoff": True}
    assert both["same_goal"] is True


@pytest.mark.parametrize("goal", [{"levels": [LOWER_TOTAL]}, {"measures": THREE}], ids=["its first measure", "one more"])
def test_a_trade_off_and_another_goal_that_starts_with_the_same_measure_are_not_the_same(root, goal):
    shutil.copytree(root / "runs" / "r1", root / "runs" / "r2")
    pinned = root / "runs" / "r2" / "study.yaml"
    document = yaml.safe_load(pinned.read_text(encoding="utf-8"))
    document["goal"] = goal
    document["kpis"]["value_moved"] = {"from": "harness"}
    pinned.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    both = compare(Home(root.parents[1]), f"{SLUG}/r1", f"{SLUG}/r2")
    assert both["same_goal"] is False


def test_the_order_of_a_trade_off_s_measures_makes_no_other_goal(root):
    shutil.copytree(root / "runs" / "r1", root / "runs" / "r2")
    pinned = root / "runs" / "r2" / "study.yaml"
    document = yaml.safe_load(pinned.read_text(encoding="utf-8"))
    document["goal"]["measures"].reverse()
    pinned.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    assert compare(Home(root.parents[1]), f"{SLUG}/r1", f"{SLUG}/r2")["same_goal"] is True


def test_no_final_check_can_be_asked_for_while_no_point_is_chosen(root):
    with pytest.raises(jobs.AppError, match="no combination has been chosen yet"):
        jobs.resume_final_check(Home(root.parents[1]), root, "r1")


def test_a_run_that_is_not_done_says_it_too(root):
    run = root / "runs" / "r1"
    job = read_job(run)
    del job["final"]
    (run / "job.json").write_text(json.dumps({**job, "phase": "stopped"}), encoding="utf-8")
    document = build_verdict(root, "r1")
    assert (document["line"], document["advice"], document["decision"]) == (LINE, ADVICE, "pending")
    assert document["tradeoff"] == "runs/r1/tradeoff.json", "a stopped run has one too"
    assert report.render_report(document).splitlines()[-1] == "- runs/r1/tradeoff.json"
    said = jobs.status(root, "r1", build_status)
    assert said["can_check"] is False and said["best"]["line"].startswith("The search found ")


def test_a_live_run_says_what_is_on_the_trade_off_so_far(root, monkeypatch):
    run = root / "runs" / "r1"
    written = the_document(run)
    count = len(on_curve(written) - {written["start"]["id"]})
    noun = f"{count} combination{'s' if count != 1 else ''}"
    document = build_status(run)
    (run / "job.json").write_text(json.dumps({**read_job(run), "phase": "search", "final": None}), encoding="utf-8")
    monkeypatch.setattr(jobs, "phase", read_job)  # the process that searches is not there
    card = jobs.run_line(root, None, run, lambda _d: document)
    assert card["line"].endswith(f" · {noun} on the trade-off so far, not checked yet") and "best_says" not in card
    assert card["tradeoff_says"] == f"{noun} on the trade-off"
    said = jobs.status(root, "r1", lambda _d: document)
    line = said["best"]["line"]
    assert said["sentence"] == "Searching along the trade-off." and build_verdict(root, "r1")["tradeoff"] is None
    assert line.startswith(f"So far {noun} no other beats") and "the search learns from" in line
    assert line.endswith(" No point has been checked.")
    (run / "runs.jsonl").write_text("", encoding="utf-8")
    assert jobs.status(root, "r1", build_status)["best"]["line"] == "Nothing on the trade-off yet."
    assert "trade-off" not in jobs.run_line(root, None, run, build_status)["line"]


# -- every way to end -----------------------------------------------------------------


@pytest.mark.serial
def test_stopped_resumed_continued_and_checked_again_each_write_the_curve(tmp_path):
    root = a_study(tmp_path, TWO, generations=3)
    run = root / "runs" / "r1"
    run.mkdir(parents=True)
    job = run_study(root, "r1", log=stopping_after(run, "gen 2  balance"))
    assert job["phase"] == "stopped" and job["search"]["stop_reason"] == "stopped on request", job
    assert 1 <= job["search"]["generations"] < 3 and "final" not in job
    stopped = the_document(run)
    assert on_curve(stopped) == set(build_status(run)["progress"]["tradeoff"]["ids"])
    assert stopped["notes"][-1].endswith("ended because it was stopped")

    job = resume_study(root, "r1", **QUIET)
    assert job["phase"] == "done" and job["final"] == {"skipped": SKIPPED, "tradeoff": "tradeoff.json"}, job
    resumed = the_document(run)
    assert len(resumed["points"]) > len(stopped["points"]) and on_curve(resumed) == the_front(run)
    assert resumed["notes"][-1] == "the search ran 3 rounds and ended because the planned rounds were done"

    job = continue_study(root, "r1", hours=0.001, **QUIET)
    assert job["phase"] == "done" and job["search"]["best_id"] is None, job
    assert job["search"]["generations"] > 3 and job["final"]["tradeoff"] == "tradeoff.json"
    continued = the_document(run)
    assert on_curve(continued) == the_front(run)
    assert f"the search ran {job['search']['generations']} rounds" in continued["notes"][-1]

    (run / "tradeoff.json").unlink()
    again = final_check(root, "r1", **QUIET)
    assert again["phase"] == "done" and again["final"] == job["final"]
    assert the_document(run) == continued and not (run / "confirm").exists()


def test_a_study_of_three_measures_ends_with_its_curve(tmp_path):
    root = a_study(tmp_path, THREE, generations=1)
    job = run_study(root, "r1", **QUIET)
    document = the_document(root / "runs" / "r1")
    assert job["phase"] == "done" and len(document["goal"]["measures"]) == 3
    assert on_curve(document) == the_front(root / "runs" / "r1")
    assert jobs.status(root, "r1", build_status)["best"]["line"].count("No point has been checked.") == 1


def test_a_document_that_cannot_be_written_is_a_line_in_the_log_and_never_a_failed_job(tmp_path):
    root = a_study(tmp_path, TWO, generations=1)
    (root / "runs" / "r1" / "tradeoff.json").mkdir(parents=True)
    said: list[str] = []
    job = run_study(root, "r1", log=said.append)
    assert job["phase"] == "done" and job["final"] == {"skipped": SKIPPED}
    assert [line for line in said if line.startswith("the trade-off could not be written: ")]
    assert build_verdict(root, "r1")["tradeoff"] is None


def test_an_earlier_document_does_not_stay_where_none_could_be_written(root, monkeypatch):
    run = root / "runs" / "r1"

    def refuse(path, document):
        raise PermissionError("it is open in another program")

    monkeypatch.setattr(rerank, "write", refuse)
    said: list[str] = []
    assert execute._write_tradeoff(root, run, load_study(root), said.append) is None
    assert said == ["the trade-off could not be written: it is open in another program"] and not (run / "tradeoff.json").exists()


def held(monkeypatch):
    """`tradeoff.json` held open by another program: it cannot be removed."""
    own = Path.unlink

    def unlink(self, *args, **kw):
        if self.name == "tradeoff.json":
            raise PermissionError("held open")
        return own(self, *args, **kw)

    monkeypatch.setattr(Path, "unlink", unlink)


def test_a_document_held_open_is_a_line_in_the_log(root, monkeypatch):
    held(monkeypatch)
    monkeypatch.setattr(rerank, "write", lambda path, document: (_ for _ in ()).throw(PermissionError("held open")))
    said: list[str] = []
    job = final_check(root, "r1", log=said.append)
    assert job["phase"] == "done" and job["final"] == {"skipped": SKIPPED}
    assert "an earlier tradeoff.json could not be removed: held open" in said
    assert build_verdict(root, "r1")["tradeoff"] is None, "what is there is of an earlier end"


@pytest.mark.parametrize("again", [lambda root, log: resume_study(root, "r1", log=log),
                                   lambda root, log: continue_study(root, "r1", hours=0.001, log=log)],
                         ids=["resumed", "continued"])
@pytest.mark.parametrize("locked", [False, True])
def test_a_search_that_is_aborted_writes_no_document_and_leaves_no_earlier_one(root, monkeypatch, again, locked):
    run = root / "runs" / "r1"
    aborted = SimpleNamespace(stop_reason="provider failing", generations=0, best=None, aborted=True, converged=False)
    monkeypatch.setattr("evolvekit.search.driver.Driver.run", lambda self, *args, **kw: aborted)
    if locked:
        held(monkeypatch)
    said: list[str] = []
    job = again(root, said.append)
    assert job["phase"] == "failed" and "final" not in job
    assert (run / "tradeoff.json").exists() is locked
    assert ("an earlier tradeoff.json could not be removed: held open" in said) is locked


def test_a_first_search_that_is_aborted_writes_no_document(tmp_path, monkeypatch):
    root = a_study(tmp_path, TWO, generations=1)
    from evolvekit.search.driver import Driver

    own = Driver.run

    def run(self, *args, **kw):
        summary = own(self, *args, **kw)
        summary.aborted = True
        return summary

    monkeypatch.setattr(Driver, "run", run)
    assert run_study(root, "r1", **QUIET)["phase"] == "failed"
    assert not (root / "runs" / "r1" / "tradeoff.json").exists()


def test_a_start_that_breaks_a_limit_is_not_counted_among_the_combinations(root):
    run = root / "runs" / "r1"
    before = the_document(run)["notes"][-1]
    rows = [{**r, "gated": "guardrail_violation 1 > 0"} if r["operator"] == "human-seed" else r
            for r in read_jsonl(run / "runs.jsonl")]
    (run / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    execute.write_tradeoff(root, run, load_study(root), study_harness(root))
    document = the_document(run)
    assert next(p for p in document["points"] if p["id"] == document["start"]["id"])["broke"]
    assert document["notes"][-1] == before


def test_a_run_without_full_case_results_of_the_start_has_no_document(root):
    run = root / "runs" / "r1"
    rows = [{**r, "stages_reached": r["stages_reached"][:-1]} if r["operator"] == "human-seed" else r
            for r in read_jsonl(run / "runs.jsonl")]
    (run / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (run / "tradeoff.json").unlink()
    assert execute.write_tradeoff(root, run, load_study(root), study_harness(root)) is None
    assert not (run / "tradeoff.json").exists()


def test_a_search_that_did_not_run_says_so_and_exports_nothing(root):
    run = root / "runs" / "r1"
    start = [r for r in read_jsonl(run / "runs.jsonl") if r["operator"] == "human-seed"]
    (run / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in start), encoding="utf-8")
    job = read_job(run)
    job["search"].update(generations=0, stop_reason="time limit reached (0.5 h)")
    (run / "job.json").write_text(json.dumps(job), encoding="utf-8")
    said: list[str] = []
    job = final_check(root, "r1", log=said.append)
    assert job["final"]["not_run"] is True and not [line for line in said if "exports" in line]
    assert not (run / "downloads").exists() and not (run / "tradeoff.json").exists(), "nothing ran but the starting point"
    assert "tradeoff" not in job["final"]
    assert build_verdict(root, "r1")["line"].startswith("The search did not run")
    assert jobs.status(root, "r1", build_status)["best"]["line"].startswith("Nothing on the trade-off: the search did not run")


def test_a_study_of_levels_ends_as_before(tmp_path):  # of one measure: test_study_run.py
    root = a_home(tmp_path, {"levels": [{**LOWER_TOTAL, "equal_within": "50 %"}, MORE_PICKED]}, generations=1) / "studies" / SLUG
    job = run_study(root, "r1", **QUIET)
    run = root / "runs" / "r1"
    assert job["phase"] == "done" and job["search"]["best_id"]
    assert not (run / "tradeoff.json").exists() and "tradeoff" not in json.dumps([job, build_verdict(root, "r1")])
    assert job["final"].get("decision") or "stayed the best" in job["final"]["skipped"]
    said = jobs.status(root, "r1", build_status)
    assert "tradeoff" not in said["goal"] and "trade-off" not in json.dumps(said)
    assert execute.write_tradeoff(root, run, load_study(root), study_harness(root)) is None
