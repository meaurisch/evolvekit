"""The verdict document (`evolvekit/app/verdict.py`): one document for the
final check's answer, that the page, `study verdict` and `study report`
render from -- on hand-written runs, and once on a real demo-tour study."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from test_app_results import document_of, finished_run, study_with_runs

from evolvekit.app import jobs
from evolvekit.app.verdict import DECISIONS, _chance_words, build_verdict

RUN = "20260101-000000"
START_STAYED_BEST = "the starting point stayed the best: there is nothing to check"
NOTHING_HELD_BACK = "no cases were held back, so there is no final check"


def _job(run_dir: Path, final: dict) -> None:
    """Rewrites the run's `job.json` with `final` in place of the final check."""
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    job["final"] = final
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")


def _run_of(tmp_path: Path, decision: str) -> tuple[Path, str]:
    """A study whose one run ends in `decision`, written by hand."""
    root, _ = study_with_runs(tmp_path)
    run_dir = root / "runs" / RUN
    if decision in ("use", "keep", "worse", "single"):
        finished_run(run_dir, decision=decision)
    elif decision == "pending":
        finished_run(run_dir, check=False)
    elif decision == "stopped":
        finished_run(run_dir, check=False)
        _job(run_dir, {"stopped": True})
    elif decision == "skipped":
        finished_run(run_dir, check=False)
        _job(run_dir, {"skipped": NOTHING_HELD_BACK})
    elif decision == "none":
        finished_run(run_dir, check=False)
        _job(run_dir, {"skipped": START_STAYED_BEST})
    else:
        raise AssertionError(decision)
    return root, RUN


@pytest.fixture
def run_of(tmp_path):
    return lambda decision: _run_of(tmp_path, decision)


@pytest.fixture
def use_run(tmp_path):
    return _run_of(tmp_path, "use")


def test_verdict_keys_and_schema(use_run):
    root, run = use_run
    v = build_verdict(root, run)
    assert v["schema"] == 2 and v["decision"] in DECISIONS
    assert set(v) >= {"study", "run", "phase", "line", "advice", "measure", "held_back", "rule", "by_case", "changed", "files"}
    assert v["study"] == root.name and v["run"] == run and v["phase"] == "done" and v["decision"] == "use"
    assert v["measure"]["kpi"] == "tour_length" and v["measure"]["direction"] == "lower"
    assert v["held_back"] == {"cases": 1, "runs_per_case": 3, "better": 1, "worse": 0, "same": 0, "failed": 0}
    assert v["learned_from"]["cases"] == 3 and v["learned_from"]["pct"] == pytest.approx(4.2)
    assert v["mean_pct"] == pytest.approx(4.2) and v["chance"] == pytest.approx(0.97)
    assert [row["outcome"] for row in v["by_case"]] == ["better"]
    assert {c["name"] for c in v["changed"]} == {"restart_after", "accept_worse"}
    assert all(set(c) == {"name", "label", "from", "to", "low", "high", "choices"} for c in v["changed"])
    assert v["started_at"] and v["finished_at"] and v["elapsed_s"] == pytest.approx(12 * 60)
    assert v["rounds"] == 2 and v["combinations"] == 2
    assert build_verdict(root) == v, "the latest run, when none is named"


@pytest.mark.parametrize("decision", ["use", "keep", "worse", "single", "pending", "stopped", "skipped", "none"])
def test_page_line_equals_verdict_line(decision, run_of):
    root, run = run_of(decision)
    v = build_verdict(root, run)
    assert v["decision"] == decision
    r = jobs.results(root, run, document_of)
    assert r["final"]["line"] == v["line"] and r["final"]["advice"] == v["advice"]


@pytest.mark.parametrize("decision", ["keep", "worse", "single", "pending", "stopped", "skipped", "none"])
def test_advice_says_keep_todays_settings_unless_use(decision, run_of):
    """The action outright, as the app says it: anything but `use` keeps today's settings, with why after the colon."""
    v = build_verdict(*run_of(decision))
    assert v["advice"].startswith("Keep today's settings"), v["advice"]
    assert ": " in v["advice"], "the reason after the colon"


def test_page_held_back_rows_equal_the_verdict_rows(use_run):
    """One figure: the page's held-back table takes its change from the verdict
    document (the paired mean over the final check's runs), not from the two means."""
    root, run = use_run
    path = root / "runs" / run / "confirm" / "final" / "comparison.json"
    comparison = json.loads(path.read_text(encoding="utf-8"))
    held = comparison["instances"][0]
    comparison["per_candidate"]["c1"]["per_instance"] = [
        {"instance": held, "pairs": 3, "baseline": 50.0, "candidate": 47.9, "improvement_pct": 4.78}]
    path.write_text(json.dumps(comparison), encoding="utf-8")
    v = build_verdict(root, run)
    rows = jobs.results(root, run, document_of)["by_case"]["held"]
    assert [r["case"] for r in rows] == [r["name"] for r in v["by_case"]]
    for page, doc in zip(rows, v["by_case"]):
        assert {k: page[k] for k in ("start", "best", "change_pct")} == {k: doc[k] for k in ("start", "best", "change_pct")}
    assert rows[0]["change_pct"] == pytest.approx(4.78)


def test_results_learned_figure_is_the_verdict_learned_from(use_run):
    """The chosen combination's chip reads the verdict's own learned-from figure
    (the change of the plain averages), not the search's average of per-case changes."""
    root, run = use_run
    path = root / "runs" / run / "runs.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows[0]["kpis"].update({"tour_length": 1.0, "tour_length_raw": 100.0})
    rows[1]["kpis"].update({"tour_length": 0.9257, "tour_length_raw": 92.5})
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    v = build_verdict(root, run)
    r = jobs.results(root, run, document_of)
    assert v["learned_from"]["pct"] == pytest.approx(7.5)
    assert r["learned_pct"] == v["learned_from"]["pct"]
    assert r["improvement_pct"] == pytest.approx(7.5), "one search figure: the Tries plot reads the same one"


def test_the_search_figure_is_one_on_every_surface(use_run):
    """persona p5, K1: report.html said 3.8 % where the Study page said 1.8 % -- the status document's mean of
    per-case changes against the change of the plain averages. The page's status, the results, the HTML report
    and the Markdown (report and summary) give the verdict's learned-from figure."""
    from evolvekit.app.report import render_report

    root, run = use_run
    path = root / "runs" / run / "runs.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows[0]["kpis"].update({"tour_length": 1.0, "tour_length_raw": 100.0})
    rows[1]["kpis"].update({"tour_length": 0.9257, "tour_length_raw": 92.5})
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    v = build_verdict(root, run)
    page = jobs.results(root, run, document_of)
    assert v["learned_from"]["pct"] == pytest.approx(7.5)
    figure = "7.5 % lower"
    assert figure in jobs.status(root, run, document_of)["best"]["says"]
    for name, text in (("html report", jobs.report_html(page)), ("markdown report", render_report(v, page)),
                       ("summary", page["summary_text"])):
        assert "4.2 % lower tour length than" not in text, name
        assert figure in text, name


def test_advice_for_use_says_use(use_run):
    assert build_verdict(*use_run)["advice"].startswith("Use the new settings")


def test_verdict_combinations_count_the_starting_point(use_run):
    """`combinations` counts every combination measured, the starting point among them (stable meaning)."""
    v = build_verdict(*use_run)
    assert v["combinations"] == 2, "the starting point and c1"


def test_verdict_pending_has_no_numbers(run_of):
    v = build_verdict(*run_of("pending"))
    assert v["decision"] == "pending"
    assert not {"mean_pct", "ci95_pct", "worst_pct", "chance", "chance_words"} & set(v)


def test_verdict_stopped_check(run_of):
    v = build_verdict(*run_of("stopped"))
    assert v["decision"] == "stopped" and "mean_pct" not in v


def test_verdict_skipped_names_reason(run_of):
    v = build_verdict(*run_of("skipped"))
    assert v["decision"] == "skipped" and v["reason"].startswith("no cases") and "mean_pct" not in v


def test_verdict_none_when_start_stayed_best(run_of):
    v = build_verdict(*run_of("none"))
    assert v["decision"] == "none" and v["reason"] == START_STAYED_BEST


def test_verdict_single_case(run_of):
    """The decision first, as every other decision leads with its word; the advice says why."""
    v = build_verdict(*run_of("single"))
    assert v["decision"] == "single" and v["line"].startswith("Not proven, one held-back case: ")
    assert v["line"].endswith(" lower tour length."), v["line"]
    assert "one held-back case is too few cases to tell" in v["advice"]


@pytest.mark.parametrize("decision", ["use", "keep", "worse", "single", "skipped", "none"])
def test_home_card_carries_the_verdict_line_and_advice(decision, run_of):
    """One world: the Home card's figure line and second line are the verdict's
    own, and its label is the state line's words, never "better" unless the
    verdict's line says so."""
    root, run = run_of(decision)
    v = build_verdict(root, run)
    card = jobs.run_line(root, None, root / "runs" / run, document_of)
    assert card["verdict"]["line"] == v["line"] and card["verdict"]["advice"] == v["advice"]
    assert card["verdict"]["decision"] == v["decision"]
    says = card["verdict"]["says"]
    assert card["line"].startswith("finished · " + says), (card["line"], says)
    if "better" not in v["line"].lower():
        assert "better" not in says
    assert jobs.run_line(root, None, root / "runs" / run).get("verdict") is None, "a list of runs does not pay for it"


def test_verdict_levels_mark_the_deciding_level(use_run):
    root, run = use_run
    path = root / "runs" / run / "confirm" / "final" / "comparison.json"
    comparison = json.loads(path.read_text(encoding="utf-8"))
    row = {"direction": "minimize", "unit": "percent", "n": 1, "wins": 1, "losses": 0, "clear": True}
    comparison["per_candidate"]["c1"]["levels"] = {
        "levels": [{**row, "level": 1, "kpi": "tour_length", "mean_difference": 0.0, "ci95": None, "state": "equal"},
                   {**row, "level": 2, "kpi": "longest_leg", "mean_difference": 3.3, "ci95": [1.0, 5.6], "state": "better"}],
        "deciding": 2, "verdict": "equal on level 1 (tour_length within 1 %), better on level 2 (longest_leg): clear",
        "confirmed": True}
    path.write_text(json.dumps(comparison), encoding="utf-8")
    v = build_verdict(root, run)
    assert sum(level["deciding"] for level in v["levels"]) == 1
    assert [level["kpi"] for level in v["levels"] if level["deciding"]] == ["longest_leg"]
    assert v["measure"]["kpi"] == "longest_leg" and v["decision"] == "use"
    assert jobs.results(root, run, document_of)["final"]["line"] == v["line"]


def _level_two_decides(root: Path, run: str, decision: str) -> dict:
    """Level 1 equal, level 2 decides `decision`: the rows as `_analyse_levels` writes them (A1.5)."""
    path = root / "runs" / run / "confirm" / "final" / "comparison.json"
    comparison = json.loads(path.read_text(encoding="utf-8"))
    row = {"direction": "minimize", "unit": "percent", "n": 3, "wins": 2, "losses": 1, "tolerance": None}
    second = ({"mean_difference": 6.0, "ci95": [2.0, 10.0], "worst": 3.1, "chance": 0.99, "state": "better"}
              if decision == "use" else
              {"mean_difference": -6.0, "ci95": [-10.0, -2.0], "worst": -9.0, "chance": 0.01, "state": "worse"})
    comparison["per_candidate"]["c1"]["levels"] = {
        "levels": [{**row, "level": 1, "kpi": "tour_length", "mean_difference": 0.1, "ci95": [-0.4, 0.6],
                    "worst": -0.3, "chance": 0.55, "state": "equal", "clear": False, "tolerance": 0.01},
                   {**row, "level": 2, "kpi": "longest_leg", "clear": True, **second}],
        "deciding": 2, "read_on": 2, "decision": decision, "confirmed": decision == "use",
        "verdict": f"equal on level 1 (tour_length within 1 %), {second['state']} on level 2 (longest_leg): clear"}
    path.write_text(json.dumps(comparison), encoding="utf-8")
    return comparison["per_candidate"]["c1"]["levels"]["levels"][1]


@pytest.mark.parametrize("decision", ["use", "worse"])
def test_the_numbers_on_the_page_are_the_deciding_levels(run_of, decision):
    """A1.5 fix round 1, I1/I3: level 1 equal, level 2 decides: the page's chance, range and
    "at worst" are level 2's, never level 1's, and say which level they are."""
    root, run = run_of(decision)
    second = _level_two_decides(root, run, decision)
    v = build_verdict(root, run)
    assert v["decision"] == decision and v["measure"]["kpi"] == "longest_leg"
    assert v["chance"] == second["chance"] and v["ci95_pct"] == second["ci95"] and v["worst_pct"] == second["worst"]
    assert v["mean_pct"] == second["mean_difference"]
    assert v["numbers_from"] == {"level": 2, "kpi": "longest_leg", "unit": "percent", "deciding": True}
    assert v["chance_words"] == _chance_words(second["chance"])
    assert v["line"].startswith("Probably better" if decision == "use" else "Worse")
    deciding = [level for level in v["levels"] if level["deciding"]]
    assert len(deciding) == 1 and deciding[0]["worst_pct"] == second["worst"], "the 5 % quantile, not the range's end"
    assert deciding[0]["chance"] == second["chance"]
    assert jobs.results(root, run, document_of)["final"]["line"] == v["line"]


@pytest.mark.parametrize("decision", ["use", "worse"])
def test_the_home_card_of_goals_in_order_draws_the_deciding_levels_range(run_of, decision):
    """I3: the card's mean, range and chance (words.js draws the range from them) are the level the
    answer is read on, as the verdict document's, never the first measure's summary."""
    root, run = run_of(decision)
    second = _level_two_decides(root, run, decision)
    v = build_verdict(root, run)
    card = jobs.run_line(root, None, root / "runs" / run)
    assert card["ci95"] == second["ci95"] == v["ci95_pct"]
    assert card["mean"] == second["mean_difference"] == v["mean_pct"]
    assert card["chance"] == second["chance"] == v["chance"] and card["n"] == second["n"]


def test_verdict_never_contains_nan(use_run):
    root, run = use_run
    path = root / "runs" / run / "confirm" / "final" / "comparison.json"
    comparison = json.loads(path.read_text(encoding="utf-8"))
    comparison["per_candidate"]["c1"]["summary"]["worst"] = float("nan")
    path.write_text(json.dumps(comparison), encoding="utf-8")
    v = build_verdict(root, run)
    json.dumps(v, allow_nan=False)


def test_verdict_files_list_existing_downloads(use_run):
    root, run = use_run
    assert build_verdict(root, run)["files"] == []
    folder = root / "runs" / run / "downloads"
    folder.mkdir()
    (folder / "settings.json").write_text("{}", encoding="utf-8")
    (folder / "values.json").write_text("{}", encoding="utf-8")
    assert build_verdict(root, run)["files"] == [f"runs/{run}/downloads/settings.json"], "relative to the study folder"


@pytest.mark.parametrize("p,words", [(0.996, "almost certain"), (0.95, "about 95 %"), (0.897, "about 90 %"), (0.947, "under 95 %"),
                                     (0.5, "about 50 %"), (0.04, "about 4 %"), (None, ""),
                                     (0.98, "about 98 %"), (0.96, "about 96 %"), (0.003, "less than 1 %")])
def test_chance_words_table(p, words):
    assert _chance_words(p) == words


SAME_SETTINGS = ("No difference in any run: every run of this change gave exactly today's result, so the study "
                 "may not exercise it: the setting may not reach the program.")


def _same_run(tmp_path: Path, *, flagged: bool, apart: bool = False) -> tuple[Path, str]:
    """A finished run whose final check gave the best exactly the starting point's result in every
    run, on two held-back cases. `flagged`: the comparison says so itself (`identical`), as `confirm`
    writes it now; else only its runs show it, as in a comparison written before. `apart`: one run
    differs, so it is an ordinary result."""
    root, run = _run_of(tmp_path, "keep")
    folder = root / "runs" / run / "confirm" / "final"
    seeds, cases = [1001, 1002, 1003], ["town-40", "region-60"]
    rows = []
    for case in cases:
        for seed in seeds:
            value = 50.0 + seed / 1000
            rows.append({"configuration": "baseline", "instance": case, "seed": seed, "ok": True, "kpis": {"tour_length": value}})
            rows.append({"configuration": "c1", "instance": case, "seed": seed, "ok": True,
                         "kpis": {"tour_length": value - (0.1 if apart and seed == 1003 else 0.0)}})
    (folder / "results.json").write_text(json.dumps(rows), encoding="utf-8")
    summary = {"n": 2, "mean": 0.0, "sd": 0.0, "ci95": [-0.0, 0.0], "chance": 0.5, "worst": -0.0}
    result = {"summary": summary, "per_instance": [{"instance": c, "improvement_pct": 0.0} for c in cases]}
    if flagged:
        result["identical"] = not apart
    (folder / "comparison.json").write_text(json.dumps({
        "objective": "tour_length", "direction": "minimize", "seeds": seeds, "instances": cases,
        "per_candidate": {"c1": result}}), encoding="utf-8")
    return root, run


@pytest.mark.parametrize("flagged", [True, False])
def test_a_change_no_run_told_from_today_has_no_figures(tmp_path, capsys, flagged):
    """Persona round 1, B2: every paired run gave exactly today's result, and the verdict still said
    "a chance of about 10 in 20 of a gain ... between -0.0 % worse and 0.0 % better". Now: keep, the
    line that says nothing changed in any run, and no chance or range anywhere -- the document, the
    page, the report and `study status`."""
    from evolvekit.app.report import render_report
    from evolvekit.cli import main

    root, run = _same_run(tmp_path, flagged=flagged)
    v = build_verdict(root, run)
    assert v["decision"] == "keep" and v["line"] == SAME_SETTINGS
    assert v["advice"] == "Keep today's settings (Demo tour's own defaults) for now: nothing in these runs tells the change from today's."
    assert not {"mean_pct", "ci95_pct", "worst_pct", "chance", "chance_words", "levels"} & set(v)
    page = jobs.results(root, run, document_of)["final"]
    assert page["line"] == SAME_SETTINGS and page.get("mean") is None and page.get("chance") is None
    report = render_report(v)
    assert SAME_SETTINGS in report and "95 % interval" not in report and "Chance of a gain" not in report
    capsys.readouterr()
    assert main(["study", "status", root.name, "--home", str(root.parents[1])]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "finished · no difference in any run" and out[1] == SAME_SETTINGS


def test_one_run_apart_is_an_ordinary_result(tmp_path):
    root, run = _same_run(tmp_path, flagged=False, apart=True)
    v = build_verdict(root, run)
    assert v["line"] != SAME_SETTINGS and v["line"].startswith("Not proven on 2 held-back cases: ")
    assert "chance" in v and "-0.0" not in v["line"], "F6: a bound that rounds to zero has no sign"


def test_the_no_difference_line_names_what_may_not_reach_the_program():
    from evolvekit.app.verdict import no_difference_line

    assert no_difference_line("code change") == (
        "No difference in any run: every run of this change gave exactly today's result, so the study may not "
        "exercise it: a fixed setting, or a code path these cases never reach, can leave a change without effect."), "persona round 2, D7: a code path these cases never reach, not only a fixed setting"
    assert no_difference_line("settings") == SAME_SETTINGS
    assert no_difference_line("data changes").endswith(" may not exercise it: the data change may not reach the program.")


@pytest.mark.parametrize("low,high,words", [
    (-0.0, 0.0, "about the same"),
    (-0.04, 0.03, "about the same"),
    (0.0, -0.0, "about the same"),
    (-1.26, 2.0, "somewhere between 1.3 % worse and 2.0 % better"),
    (-3.0, -0.04, "likely between 0.0 % and 3.0 % worse"),
])
def test_a_range_that_rounds_to_zero_never_says_minus_zero(low, high, words):
    """Persona round 1, F6: "-0.0 % worse"."""
    from evolvekit.app.report import _between
    from evolvekit.app.verdict import _span, number_text

    assert _span(low, high) == words
    assert "-0.0" not in _between(low, high, "lower") and "-0.0" not in _between(low, high, "higher")
    assert number_text(-0.04) == "0.0" and number_text(-0.06) == "-0.1" and number_text(-0.0, 3) == "0.000"


def _short_run(tmp_path: Path, *, ai: bool, stop: str, generations: int = 2) -> tuple[Path, str]:
    import yaml

    root, run = _run_of(tmp_path, "keep")
    run_dir = root / "runs" / run
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    job["plan"] = {"hours": 0.167, "rounds": 11, "combinations": 132}
    job["search"] = {"generations": generations, "stop_reason": stop, "aborted": False}
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    with (run_dir / "runs.jsonl").open("a", encoding="utf-8") as handle:
        for n in range(23):  # 25 combinations, the starting point among them
            handle.write(json.dumps({"id": f"x{n}", "operator": "mutate", "score": -99.0, "kpis": {"tour_length": 99.0}}) + "\n")
    copy = run_dir / "study.yaml"
    data = yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))
    data["budget"]["ai"] = {"enabled": ai, "max_usd": 1.0}
    copy.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return root, run


TIME_LIMIT = "time limit: another round would not finish within 0.1484 h (0.12 h used; a round has taken up to 0.07 h)"


def test_a_search_that_ran_short_of_its_plan_says_so(tmp_path, capsys):
    """Persona round 1, F2: the plan said 11 rounds and 132 combinations; 2 rounds and 25 ran, the time
    ran out, and nobody said so afterwards."""
    from evolvekit.app.report import render_report
    from evolvekit.cli import _say_verdict

    root, run = _short_run(tmp_path, ai=True, stop=TIME_LIMIT)
    v = build_verdict(root, run)
    said = ("Ran 2 of the 11 planned rounds (25 combinations, about 132 planned): the time ran out; "
            "the AI's replies took longer than the plan assumed.")
    assert v["how_it_ran"] == said and v["planned"] == {"rounds": 11, "combinations": 132}
    page = jobs.results(root, run, document_of)  # the Study page's Details say how it ran, in the same words
    assert page["how_it_ran"] == said and page["planned"] == {"rounds": 11, "combinations": 132}
    report = render_report(v)
    how = report.split("## How it ran", 1)[1]
    assert said.rstrip(".") in how and "- Rounds:" not in how and "- Combinations tried:" not in how
    capsys.readouterr()
    _say_verdict(v)
    assert capsys.readouterr().out.splitlines()[-2:] == [said, "AI: $0.00 of $1.00"], "then what the AI spent (D3)"
    assert build_verdict(*_short_run(tmp_path / "b", ai=False, stop=TIME_LIMIT))["how_it_ran"].endswith(
        "the time ran out; the rounds took longer than the plan assumed.")


def test_a_plan_that_happened_says_nothing_of_it(tmp_path):
    v = build_verdict(*_short_run(tmp_path, ai=True, stop=TIME_LIMIT, generations=11))
    assert "how_it_ran" not in v


@pytest.mark.parametrize("stop,generations,why", [
    ("stopped on request", 2, "stopped"),
    ("time limit reached: 0.17 h of active run time, budget.max_hours is 0.1484 h", 5, "the search time was used"),
    ("no improvement for 3 rounds", 4, "the search stopped early (no improvement for 3 rounds)"),
])
def test_fewer_rounds_than_planned_always_say_how_much_ran(tmp_path, stop, generations, why):
    """Persona p4, H7: how much of the plan ran, whenever fewer rounds ran than planned -- not only
    when the time ran out -- with the reason from the stop."""
    v = build_verdict(*_short_run(tmp_path, ai=False, stop=stop, generations=generations))
    assert v["how_it_ran"] == f"Ran {generations} of the 11 planned rounds (25 combinations, about 132 planned): {why}."


def test_combinations_that_repeated_one_already_tried_are_said(tmp_path):
    """Persona p4: every planned round ran, yet fewer combinations than planned -- the ones that
    repeated a combination already tried were not measured again."""
    root, run = _short_run(tmp_path, ai=False, stop="the plan's rounds are done", generations=11)
    same = ("duplicate: structurally identical to x1", "duplicate: structurally identical to x1",
            "no-op: structurally identical to its parent x1")
    with (root / "runs" / run / "runs.jsonl").open("a", encoding="utf-8") as handle:
        for n, reason in enumerate(same):
            handle.write(json.dumps({"id": f"d{n}", "operator": "param_cross", "rejected": True, "reject_reason": reason}) + "\n")
    assert build_verdict(root, run)["how_it_ran"] == (
        "Ran all 11 planned rounds (25 combinations, about 132 planned); 3 of the combinations tried repeated "
        "one already tried and were not measured again."), "what it knows, not the whole shortfall (m6)"


@pytest.mark.parametrize("why,line", [
    ("extended", "The time the search saved went to the final check: more runs per held-back case, read once more."),
    ("cases", "The time the search saved (about 20 min) was not spent: only more held-back cases could firm up "
              "this answer, not more runs."),
    ("answered", "The time the search saved (about 20 min) was not spent: the final check's first read already "
                 "gave the answer."),
    ("at_cap", "The time the search saved (about 20 min) was not spent: no more runs could be added to the final "
               "check."),
])
def test_a_settled_search_says_so_and_where_its_time_went(tmp_path, why, line):
    """A4.1: the search ended early because it settled -- a fact about the search, never about
    the result -- and the verdict says where the time it saved went (`final.saved.why`)."""
    root, run = _short_run(tmp_path, ai=False, stop="converged: no round gained beyond the noise for 4 rounds",
                           generations=5)
    job_path = root / "runs" / run / "job.json"
    job = json.loads(job_path.read_text(encoding="utf-8"))
    job["search"].update(converged=True, flat_rounds=4, window=3, used_s=2400.0)
    job["final"]["saved"] = {"s": 1200, "spent": why == "extended", "why": why}
    job_path.write_text(json.dumps(job), encoding="utf-8")
    v = build_verdict(root, run)
    assert v["how_it_ran"] == ("Ran 5 of the 11 planned rounds (25 combinations, about 132 planned): the search "
                               "settled (no round gained beyond the noise for 4 rounds in a row), so it ended early.")
    assert v["converged"] == {"rounds": 5, "planned": 11, "saved_s": 1200, "spent": why == "extended", "line": line}
    assert "better" not in v["converged"]["line"] and "better" not in v["how_it_ran"]


def test_a_search_that_did_not_settle_has_no_converged_key(tmp_path):
    v = build_verdict(*_short_run(tmp_path, ai=False, stop=TIME_LIMIT))
    assert "converged" not in v
    root, run = _short_run(tmp_path / "b", ai=False, stop="converged: no round gained beyond the noise for 3 rounds")
    job_path = root / "runs" / run / "job.json"
    job = json.loads(job_path.read_text(encoding="utf-8"))
    job["search"].update(converged=True, window=3)
    job_path.write_text(json.dumps(job), encoding="utf-8")
    v = build_verdict(root, run)
    assert v["converged"] == {"rounds": 2, "planned": 11, "saved_s": None, "spent": False, "line": ""}, \
        "settled, but the final check said nothing of the time (stopped, or skipped)"


def _settled_run(tmp_path: Path, saved: dict) -> tuple[Path, str]:
    root, run = _short_run(tmp_path, ai=False, stop="converged: no round gained beyond the noise for 3 rounds",
                           generations=5)
    job_path = root / "runs" / run / "job.json"
    job = json.loads(job_path.read_text(encoding="utf-8"))
    job["search"].update(converged=True, flat_rounds=3, window=3, used_s=600.0)
    job["final"]["saved"] = saved
    job_path.write_text(json.dumps(job), encoding="utf-8")
    return root, run


def test_where_the_saved_time_went_is_said_wherever_the_verdict_is_read(tmp_path, capsys):
    """Right after `how_it_ran`: the page's results (and its HTML report), the report's How it ran,
    and `study verdict`."""
    from evolvekit.app.report import render_report
    from evolvekit.cli import _say_verdict

    root, run = _settled_run(tmp_path, {"s": 1200, "spent": False, "why": "cases"})
    v = build_verdict(root, run)
    line = v["converged"]["line"]
    assert line.startswith("The time the search saved (about 20 min) was not spent")
    page = jobs.results(root, run, document_of)
    assert page["saved_line"] == line
    html = jobs.report_html(page)
    assert html.index(v["how_it_ran"].split(":")[0]) < html.index("The time the search saved")
    how = render_report(v).split("## How it ran", 1)[1]
    assert how.index(v["how_it_ran"].rstrip(".")) < how.index(line.rstrip("."))
    capsys.readouterr()
    _say_verdict(v)
    out = capsys.readouterr().out.splitlines()
    assert out[out.index(v["how_it_ran"]) + 1] == line


def test_nothing_saved_is_nothing_to_say(tmp_path, capsys):
    """M2: with 0 s saved the line is empty: never "about 0 min", never time that went to the check."""
    from evolvekit.app.report import render_report
    from evolvekit.cli import _say_verdict

    for why in ("extended", "cases", "answered", "at_cap"):
        root, run = _settled_run(tmp_path / why, {"s": 0, "spent": why == "extended", "why": why})
        v = build_verdict(root, run)
        assert v["converged"]["saved_s"] == 0 and v["converged"]["line"] == "", why
        page = jobs.results(root, run, document_of)
        assert "saved_line" not in page
        assert "The time the search saved" not in render_report(v) + jobs.report_html(page)
        capsys.readouterr()
        _say_verdict(v)
        assert "The time the search saved" not in capsys.readouterr().out


def _two_held_back(tmp_path: Path, changes: tuple[float, ...] = (3.1, 8.2), ci: tuple[float, float] = (-26.7, 37.9),
                   decision: str = "keep", direction: str | None = None) -> tuple[Path, str]:
    """Persona p4's Monday answer: a keep on held-back cases that each came out better, with a range
    that still allows a loss."""
    import yaml

    root, run = _run_of(tmp_path, decision)
    run_dir = root / "runs" / run
    if direction is not None:
        data = yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))
        data["goal"] = {"levels": [{"kpi": "tour_length", "direction": direction}]}
        (root / "study.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    cases = [f"cases/held-{i}.json" for i in range(len(changes))]
    folder = run_dir / "confirm" / "final"
    mean = sum(changes) / len(changes)
    folder.joinpath("comparison.json").write_text(json.dumps({
        "seeds": [1001, 1002, 1003], "instances": cases,
        "per_candidate": {"c1": {
            "summary": {"n": len(changes), "mean": mean, "ci95": list(ci), "chance": 0.85, "worst": ci[0]},
            "per_instance": [{"instance": c, "pairs": 3, "improvement_pct": x} for c, x in zip(cases, changes)]}},
    }), encoding="utf-8")
    rows = []
    for case, change in zip(cases, changes):
        for seed in (1001, 1002, 1003):
            rows.append({"configuration": "baseline", "instance": case, "seed": seed, "ok": True,
                         "kpis": {"tour_length": 50.0, "longest_leg": 3.0}})
            rows.append({"configuration": "c1", "instance": case, "seed": seed, "ok": True,
                         "kpis": {"tour_length": 50.0 * (1 - change / 100), "longest_leg": 3.0}})
    folder.joinpath("results.json").write_text(json.dumps(rows), encoding="utf-8")
    return root, run


WHY_KEEP = ("Every held-back case was lower (3.1 % and 8.2 %), but with only 2 cases the range is too wide "
            "to rule out a loss: hold back more cases for a firmer answer.")


def test_a_keep_whose_held_back_cases_all_improved_says_why(tmp_path, capsys):
    """Persona p4, H2: both held-back cases came out lower, yet the headline says "at worst 26.7 %
    worse". One plain sentence after the verdict's line says why it is still keep -- on the page,
    the card, the report and `study verdict`."""
    from evolvekit.app.report import render_report
    from evolvekit.cli import _say_verdict
    from evolvekit.harness.study import load_study

    root, run = _two_held_back(tmp_path)
    v = build_verdict(root, run)
    assert v["decision"] == "keep" and v["why_keep"] == WHY_KEEP
    page = jobs.results(root, run, document_of)
    assert page["why_keep"] == WHY_KEEP and page["final"]["why_keep"] == WHY_KEEP
    card = jobs.run_line(root, load_study(root), root / "runs" / run, document_of)
    assert card["verdict"]["why_keep"] == WHY_KEEP
    report = render_report(v).split("## Verdict", 1)[1]
    assert report.index(v["line"]) < report.index(WHY_KEEP) < report.index(v["advice"])
    capsys.readouterr()
    _say_verdict(v)
    assert capsys.readouterr().out.splitlines()[:3] == [v["line"], WHY_KEEP, v["advice"]]
    text = page["summary_text"].splitlines()  # the text to paste: right after the final check's line (I2)
    at = text.index(f"Final check: {v['line']}")
    assert text[at + 1] == WHY_KEEP


def test_why_keep_names_three_cases_at_most_and_the_goals_direction(tmp_path):
    three = build_verdict(*_two_held_back(tmp_path / "a", changes=(3.1, 4.0, 8.2), direction="higher"))
    assert three["why_keep"].startswith("Every held-back case was higher (3.1 %, 4.0 % and 8.2 %), but with only 3 cases")
    four = build_verdict(*_two_held_back(tmp_path / "b", changes=(3.1, 4.0, 8.2, 1.0)))
    assert four["why_keep"] == ("Every one of the 4 held-back cases was lower, but with only 4 cases the range is too "
                                "wide to rule out a loss: hold back more cases for a firmer answer.")


@pytest.mark.parametrize("changes,ci,decision", [
    ((3.1, -2.0), (-26.7, 37.9), "keep"),   # a case went the other way
    ((3.1, 8.2), (0.5, 9.0), "keep"),       # the range rules out a loss
    ((3.1, 8.2), (1.0, 9.0), "use"),
    ((-3.1, -8.2), (-12.0, -1.0), "worse"),
])
def test_why_keep_is_only_on_a_keep_that_could_still_be_a_loss(tmp_path, changes, ci, decision):
    v = build_verdict(*_two_held_back(tmp_path, changes=changes, ci=ci, decision=decision))
    assert "why_keep" not in v


RAW_SEED, RAW_BEST = 7.888410522186774, 7.408278547681725
"""The persona's run: the starting point's and the best's plain averages over the cases learned from."""


def test_the_best_so_far_is_one_figure_that_never_moves_while_the_best_stays(tmp_path, monkeypatch, capsys):
    """Persona round 1, F3: the app said "Best so far: 8.99 % better" while `study status` said "0.4 %
    lower", and the app's figure fell. One function gives the best so far: on the cases learned from,
    on the base of the verdict's learned-from figure -- the status document's `best.pct`, `study
    status`'s line and, once the run is done, `learned_from.pct` agree."""
    import os

    from evolvekit.app.verdict import best_so_far
    from evolvekit.cli import main
    from evolvekit.harness.study import load_study

    root, run = _run_of(tmp_path, "keep")
    run_dir = root / "runs" / run
    rows = [  # `tour_length` is each case as a percentage of the starting point's, averaged: another base
        {"id": "seed", "operator": "human-seed", "score": -100.0, "kpis": {"tour_length": 100.0, "tour_length_raw": RAW_SEED}},
        {"id": "g1", "operator": "mutate", "score": -99.6, "kpis": {"tour_length": 99.6, "tour_length_raw": 7.867}},
        {"id": "c1", "operator": "mutate", "score": -93.6, "kpis": {"tour_length": 93.6, "tour_length_raw": RAW_BEST}},
    ]
    (run_dir / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    learned = (RAW_SEED - RAW_BEST) / RAW_SEED * 100
    done = build_verdict(root, run)
    assert done["learned_from"]["pct"] == pytest.approx(learned)
    goal = jobs._goal(load_study(root), jobs.load_harness(root / "harness"))  # noqa: SLF001
    assert best_so_far(run_dir, goal) == {"id": "c1", "pct": pytest.approx(learned)}
    # The same run while it searches, with a status document whose own figure is on the other base.
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    job.update(phase="search", pid=os.getpid(), started_at=jobs._now().isoformat())  # noqa: SLF001
    job.pop("final"), job.pop("search")
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)

    def status(_run_dir: Path) -> dict:
        return {"progress": {"best": {"id": "c1"}, "improvement": {"pct": 6.4, "verdict": "within noise"}}}

    best = jobs.status(root, run, status)["best"]
    assert best["pct"] == pytest.approx(learned)
    # The app's strip and card say it in `study status`'s words, from the server: never formatted twice.
    assert best["id"] == "c1" and best["says"] == "6.1 % lower tour length"
    card = jobs.run_line(root, load_study(root), run_dir, status)
    assert card["best_pct"] == pytest.approx(learned) and " · 6.1 % lower tour length so far, not checked yet" in card["line"]
    assert card["best_says"] == "6.1 % lower tour length"
    # A combination still being measured has no row yet: the figure stays until it has one.
    with (run_dir / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "eval_finished", "candidate_id": "g2-half", "instance": "a", "ok": True,
                                 "kpis": {"tour_length": 1.0}}) + "\n")
    assert best_so_far(run_dir, goal)["pct"] == pytest.approx(learned)
    monkeypatch.setattr("evolvekit.cli.build_status", status)
    capsys.readouterr()
    assert main(["study", "status", root.name, "--home", str(root.parents[1])]) == 0
    assert "6.1 % lower tour length so far" in capsys.readouterr().out


@pytest.mark.parametrize("decision,checked", [("keep", True), ("pending", False), ("stopped", False)])
def test_a_finished_runs_best_is_said_in_finished_words(tmp_path, decision, checked):
    """Persona round 2, D5: after the verdict the Study page's Details still said "So far ... The results
    say whether it held". A finished run's best line is past: the search's best, on the cases it learned
    from, and whether the final check is the answer or it was never checked."""
    root, run = _run_of(tmp_path, decision)
    run_dir = root / "runs" / run
    rows = [
        {"id": "seed", "operator": "human-seed", "score": -100.0, "kpis": {"tour_length": 100.0, "tour_length_raw": RAW_SEED}},
        {"id": "c1", "operator": "mutate", "score": -93.6, "kpis": {"tour_length": 93.6, "tour_length_raw": RAW_BEST}},
    ]
    (run_dir / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    def status(_run_dir: Path) -> dict:
        return {"progress": {"best": {"id": "c1"}, "improvement": {"pct": 6.4, "verdict": "within noise"}}}

    line = jobs.status(root, run, status)["best"]["line"]
    assert not line.startswith("So far") and "The results say whether it held" not in line, line
    assert line.startswith("The search's best was 6.1 % lower tour length than the starting point"), line
    assert "on the 3 cases the search learned from" in line, line
    if checked:
        assert line.endswith("The final check's verdict is the answer on the cases the search never saw."), line
    else:
        assert line.endswith("It was not checked on cases the search never saw."), line


def test_a_done_run_without_its_comparison_does_not_point_to_a_final_check(tmp_path):
    """The verdict says "There is no final check for this run"; the best line must not name one."""
    root, run = _run_of(tmp_path, "keep")
    run_dir = root / "runs" / run
    rows = [
        {"id": "seed", "operator": "human-seed", "score": -100.0, "kpis": {"tour_length": 100.0, "tour_length_raw": RAW_SEED}},
        {"id": "c1", "operator": "mutate", "score": -93.6, "kpis": {"tour_length": 93.6, "tour_length_raw": RAW_BEST}},
    ]
    (run_dir / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    for found in run_dir.rglob("comparison.json"):
        found.unlink()

    def status(_run_dir: Path) -> dict:
        return {"progress": {"best": {"id": "c1"}, "improvement": {"pct": 6.4, "verdict": "within noise"}}}

    line = jobs.status(root, run, status)["best"]["line"]
    assert line.endswith("It was not checked on cases the search never saw."), line
    assert "final check" not in line, line


@pytest.mark.slow
def test_final_check_writes_exports(tmp_path):
    from evolvekit.harness.execute import run_study
    from evolvekit.harness.library import create_study
    from evolvekit.harness.study import load_study, save_study

    repo = Path(__file__).resolve().parents[1]
    demo = repo / "harnesses" / "demo-tour"
    folder = tmp_path / "study"
    create_study(folder, demo, "Demo settings", "tune")
    for sample in sorted((demo / "samples").glob("*.json")):
        shutil.copy(sample, folder / "cases" / sample.name)
    study = load_study(folder)
    study.application_path = str(repo / "examples" / "cli-solver" / "solver.py")
    study.training = ["cases/north-south-30.json", "cases/town-40.json", "cases/county-50.json"]
    study.test = ["cases/region-60.json"]
    study.limits.time_per_case_s = 0.5
    study.budget.hours = 0.01
    study.plan = {"auto": False, "children": 4, "generations": 3}
    save_study(study, folder)
    job = run_study(folder, "r1", log=lambda _m: None)
    assert job["phase"] == "done", job
    downloads = folder / "runs" / "r1" / "downloads"
    assert (downloads / "settings_json.json").is_file() and (downloads / "settings_flags.txt").is_file()
    assert "--neighbours" in (downloads / "settings_flags.txt").read_text(encoding="utf-8")
    v = build_verdict(folder, "r1")
    assert {"runs/r1/downloads/settings_json.json", "runs/r1/downloads/settings_flags.txt"} <= set(v["files"])


SPENT = [0.1308835, 0.084216, 0.0062953, 0.0539862, 0.0552962, 0.0546002, 0.0148953, 0.0072853, 0.0530502, 0.0568059,
         0.0107453, 0.0534011, 0.0297458, 0.051386, 0.00534, 0.0380658, 0.0511728, 0.00543, 0.0098885, 0.062312,
         0.0151285, 0.00568, 0.0130085, 0.00535]
"""Persona round 2's usage.jsonl: 24 AI changes, $0.87 in all of its $1 cap."""


def _usage(run_dir: Path, rows: list[dict]) -> None:
    (run_dir / "usage.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_the_ai_spend_is_a_fact_of_the_verdict_the_report_and_the_status(tmp_path, capsys):
    """Persona round 2, D3: "$0.87 of my $1, summed from usage.jsonl, is not shown anywhere". It is a fact,
    not a claim: the verdict document's `spent`, the report's How it ran, `study verdict`, `study status`."""
    from evolvekit.app.report import render_report
    from evolvekit.cli import main

    root, run = _short_run(tmp_path, ai=True, stop="no improvement for 3 rounds", generations=11)
    run_dir = root / "runs" / run
    _usage(run_dir, [{"operator": "diff", "provider": "claude-cli", "usd": usd, "input_tokens": 1000, "output_tokens": 50}
                     for usd in SPENT])
    v = build_verdict(root, run)
    assert v["spent"] == {"usd": pytest.approx(sum(SPENT)), "cap_usd": 1.0, "line": "AI: $0.87 of $1.00",
                          "requests": len(SPENT), "tokens_in": 1000 * len(SPENT), "tokens_out": 50 * len(SPENT),
                          "tokens": 1050 * len(SPENT)}
    assert "- AI: $0.87 of $1.00" in render_report(v).split("## How it ran", 1)[1]
    assert jobs.results(root, run, document_of)["spent"] == v["spent"], "the page's Details read the same"
    home = str(root.parents[1])
    for argv in (["study", "verdict", root.name], ["study", "status", root.name]):
        capsys.readouterr()
        assert main([*argv, "--home", home]) == 0
        assert capsys.readouterr().out.splitlines()[-1] == "AI: $0.87 of $1.00"
    # A run that counts requests, not dollars: how many; a run without AI says nothing of it.
    _usage(run_dir, [{"operator": "diff", "provider": "copilot-cli", "usd": 0.0, "requests": 1.0, "input_tokens": 7}] * 3
           + [{"operator": "diff", "provider": "copilot-cli", "usd": 0.0}])
    assert build_verdict(root, run)["spent"] == {"requests": 4.0, "line": "AI: 4 requests", "tokens_in": 21, "tokens_out": 0,
                                               "tokens": 21}
    assert "spent" not in build_verdict(*_short_run(tmp_path / "b", ai=False, stop="no improvement for 3 rounds"))


def test_a_live_search_carries_its_ai_spend(tmp_path, monkeypatch):
    """D3: the status document says the spend while the run searches, for the app's strip."""
    import os

    import yaml

    root, run = _short_run(tmp_path, ai=True, stop="")
    run_dir = root / "runs" / run
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    job.update({"phase": "search", "pid": os.getpid(), "started_at": jobs._now().isoformat()})  # noqa: SLF001
    job.pop("finished_at", None)
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)
    _usage(run_dir, [{"operator": "agent_patch", "provider": "claude-cli", "usd": 0.42}])
    assert jobs.status(root, run, document_of)["spent"] == {
        "usd": 0.42, "cap_usd": 1.0, "line": "AI: $0.42 of $1.00", "requests": 1, "tokens_in": 0, "tokens_out": 0, "tokens": 0}
    copy = run_dir / "study.yaml"
    data = yaml.safe_load(copy.read_text(encoding="utf-8"))
    data["budget"]["ai"] = {"enabled": False}
    copy.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    assert jobs.status(root, run, document_of)["spent"] is None


def test_why_keep_is_never_given_when_the_goal_has_levels(tmp_path):
    """Fix round 1, I1: with goals in order of importance the range and the rows are the first
    measure's, while another level may be what kept it: no why_keep."""
    root, run = _two_held_back(tmp_path)
    path = root / "runs" / run / "confirm" / "final" / "comparison.json"
    comparison = json.loads(path.read_text(encoding="utf-8"))
    comparison["per_candidate"]["c1"]["levels"] = {
        "confirmed": False, "verdict": "equal on tour length, worse on longest leg", "deciding": 2,
        "levels": [{"level": 1, "kpi": "tour_length", "direction": "minimize", "state": "equal", "unit": "percent",
                    "mean_difference": 5.6, "ci95": [-26.7, 37.9]},
                   {"level": 2, "kpi": "longest_leg", "direction": "minimize", "state": "worse", "unit": "percent",
                    "mean_difference": -3.0, "ci95": [-5.0, -1.0]}]}
    path.write_text(json.dumps(comparison), encoding="utf-8")
    v = build_verdict(root, run)
    assert v["decision"] == "keep" and v.get("levels") and "why_keep" not in v
    assert "why_keep" not in jobs.results(root, run, document_of)["final"]


# -- a search that did not run (persona p5, J1) -----------------------------------

NOT_RUN = "the search did not run: there was not enough time left for its first round"


def _not_run(tmp_path: Path) -> tuple[Path, str]:
    """The intern's first run: the starting point measured, then the time limit refused round 1."""
    root, run = _run_of(tmp_path, "pending")
    run_dir = root / "runs" / run
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    job["plan"] = {"hours": 0.167, "rounds": 4, "combinations": 48}
    job["search"] = {"generations": 0, "stop_reason": "time limit: another round would not finish within 0.124 h "
                     "(0.01 h used; a round has taken up to 0.12 h)", "best_id": "seed", "aborted": False}
    job["final"] = {"skipped": NOT_RUN, "not_run": True}
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    rows = [json.loads(line) for line in (run_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    (run_dir / "runs.jsonl").write_text(json.dumps(rows[0]) + "\n", encoding="utf-8")  # the starting point only
    (run_dir / "evolvekit.yaml").write_text("{}\n", encoding="utf-8")  # compiled: the run can go on
    return root, run


def test_the_final_check_of_a_search_that_did_not_run_says_why(tmp_path):
    from evolvekit.harness.execute import Job, _final_check, not_run_words

    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    (run_dir / "runs.jsonl").write_text('{"id": "seed", "operator": "human-seed", "score": -100.0}\n', encoding="utf-8")
    job = Job(run_dir, run_id="r1", study="s", plan={})
    job.update(search={"generations": 0, "aborted": False, "best_id": "seed",
                       "stop_reason": "time limit: another round would not finish within 0.124 h (0.01 h used; "
                                      "a round has taken up to 0.12 h)"})
    _final_check(None, None, None, run_dir, job, lambda line: None)  # type: ignore[arg-type]
    assert job.state["phase"] == "done" and job.state["final"] == {"skipped": NOT_RUN, "not_run": True}
    assert not_run_words("budget.max_full_evals_per_day reached: 94 of 94") == (
        "today's limit on full runs was reached before its first round")
    assert not_run_words("the AI budget was used up: $0.01 of $1.00 left") == "the AI budget was used up before its first round"


def test_a_search_that_did_not_run_never_says_it_found_nothing_better(tmp_path):
    from evolvekit.app.report import render_report
    from evolvekit.harness.study import load_study

    root, run = _not_run(tmp_path)
    v = build_verdict(root, run)
    assert v["line"] == "The search did not run: there was not enough time left for its first round."
    assert v["advice"] == ("Keep today's settings (Demo tour's own defaults) for now: nothing was searched yet. "
                           "Continue the run to give the search its time.")
    assert v["decision"] == "skipped" and v["not_run"] is True
    page = jobs.results(root, run, document_of)
    assert page["headline"] == v["line"] and page["final"]["not_run"] and page["can_continue"] is True
    words = [render_report(v, page), jobs.report_html(page), page["summary_text"]]
    card = jobs.run_line(root, load_study(root), root / "runs" / run, document_of)  # Past runs and Home's card
    assert card["line"] == "finished · the search did not run" and card["not_run"] and card["decision"] == "skipped"
    assert card["can_continue"] is True and card["continue_h"] > 0 and card["scheduled"] is False  # Home continues it
    assert card["verdict"]["line"] == v["line"]
    for text in words + [card["line"], card["verdict"]["advice"]]:
        assert "found nothing better" not in text and "stayed the best" not in text and "beat your starting" not in text
    assert all(v["line"] in text for text in words)
    assert v["how_it_ran"] == "None of the 4 planned rounds ran: only today's settings were measured."
    assert v["learned_from"]["pct"] is None, "a search that did not run learned nothing"
    ran = jobs.report_html(page)
    assert "Combinations tried" not in ran and "How it ran</div><div class='v'>None of the 4 planned rounds ran" in ran, "as the Markdown"
    counted = jobs.report_html({k: v for k, v in page.items() if k != "how_it_ran"})
    assert "Combinations tried</div><div class='v'>0, plus today&#x27;s settings" in counted, "M5"


@pytest.mark.parametrize("what,said", [
    ("settings", "only today's settings were measured"),
    ("code change", "only today's code was measured"),
    ("data changes", "only the data as it is was measured"),
    ("combination of settings and data changes", "only today's settings and data were measured"),
])
def test_a_search_that_did_not_run_names_what_was_measured(what, said):
    # Persona p5 fix round 1, M2: by what the study changes; nothing at all when the starting point was cut short.
    from evolvekit.app.verdict import how_it_ran

    job = {"search": {"generations": 0, "stop_reason": "time limit: its first round would not finish within 0.124 h"}}
    plan = {"rounds": 4, "combinations": 48}
    assert how_it_ran(job, plan, 1, False, what=what) == f"None of the 4 planned rounds ran: {said}."
    assert how_it_ran(job, plan, 0, False, what=what) == "None of the 4 planned rounds ran: nothing was measured."


def test_the_seed_cut_by_the_time_limit_is_said_in_its_own_words():
    from evolvekit.harness.execute import not_run_words

    assert not_run_words("time limit reached: 0.12 h of active run time, budget.max_hours is 0.124 h") == (
        "the time ran out before its first round")
    assert not_run_words("time limit: its first round would not finish within 0.124 h (…)") == (
        "there was not enough time left for its first round")


def test_a_time_below_the_harness_own_is_said_in_the_report_and_the_plan(use_run):
    """persona p5, K2: 5 s a case against the harness's 1 min was never said. Below the harness's own time per
    case the verdict, the HTML report, the Markdown and the summary say it, once, in the same words."""
    from evolvekit.app.report import render_report
    from evolvekit.harness.study import load_study, save_study

    root, run = use_run
    note = "Tuned at 1 s a case; Demo tour's own time is 2 s: settings found here may not hold at a longer time limit."
    assert "time_note" not in build_verdict(root, run), "the study's time is the harness's own"
    study = load_study(root)
    study.limits.time_per_case_s = 1
    save_study(study, root)
    v = build_verdict(root, run)
    page = jobs.results(root, run, document_of)
    assert v["time_note"] == note and page["time_note"] == note
    html = jobs.report_html(page)
    assert html.count("Tuned at 1 s a case") == 1 and "Demo tour&#x27;s own time is 2 s" in html
    assert note.rstrip(".") in render_report(v, page) and note in page["summary_text"]
    study.limits.time_per_case_s = 5
    save_study(study, root)
    assert "time_note" not in build_verdict(root, run), "above the harness's own time: nothing to say"


def test_a_check_limited_by_its_cases_says_so_in_place_of_more_runs(run_of):
    root, run = run_of("keep")
    job_path = root / "runs" / run / "job.json"
    job = json.loads(job_path.read_text(encoding="utf-8"))
    job["check"] = {"seeds": 3, "limited_by": "cases"}
    job_path.write_text(json.dumps(job), encoding="utf-8")
    v = build_verdict(root, run)
    assert v["limited_by"] == "cases"
    assert v["why_keep"] == ("The answer is set by the held-back cases, not by the runs: hold back more cases "
                             "for a firmer answer.")
    assert jobs.results(root, run, document_of)["final"]["line"] == v["line"]


def test_the_app_says_why_a_candidate_that_failed_runs_is_not_use():
    """Decision 14a in the app's line: keep, and the runs it failed that the starting point finished."""
    from evolvekit.app.verdict import _final_words
    from test_confirm import _crashing

    comparison = _crashing().to_json()
    words = _final_words({"final": {"candidate": "c", "comparison": "x"}}, comparison,
                         {"kpi": "cost", "says": "cost", "direction": "lower"}, "settings")
    assert words["decision"] == "keep" and words["state"] == "unclear"
    assert words["line"].startswith("Not proven on 4 held-back cases: it failed 4 runs the starting point finished; ")
    assert words["failed_more"] == 4, "the page's caption reads it (R6)"


def test_a_keep_just_above_five_percent_never_reads_like_worse():
    """Decision 14b: worse is at 5 %, so a keep's chance just above it says which side it is on."""
    assert _chance_words(0.052) == "over 5 %" and _chance_words(0.05) == "about 5 %"
    assert _chance_words(0.04) == "about 4 %" and _chance_words(0.08) == "about 8 %"


def _a1_run(tmp_path: Path) -> tuple[Path, dict]:
    """A finished use run whose final check carries A1's posterior (`verdict_summary`)."""
    from evolvekit.confirm import verdict_summary

    root, _ = study_with_runs(tmp_path)
    summary = verdict_summary([0.05, 0.08, 0.06, 0.045, 0.07], direction="minimize")
    finished_run(root / "runs" / RUN, decision="use", summary=summary)
    return root, summary


def test_the_verdict_document_carries_the_90_range_its_low_end_worst(tmp_path):
    """Decision 15: `range90_pct` is the range a person is shown, its low end `worst_pct`; `ci95_pct`
    stays for engineers. The page's `final` and the Home card read the 90 % range."""
    root, summary = _a1_run(tmp_path)
    v = build_verdict(root, RUN)
    assert v["range90_pct"] == summary["range90"] and v["range90_pct"][0] == v["worst_pct"]
    assert v["ci95_pct"] == summary["ci95"] and v["ci95_pct"] != v["range90_pct"]
    assert "its 90 % range is" in v["line"] and "95 %" not in v["line"]
    assert jobs.results(root, RUN, document_of)["final"]["range90"] == v["range90_pct"]
    card = jobs.run_line(root, None, root / "runs" / RUN)
    assert card["range90"] == v["range90_pct"] and card["ci95"] == v["ci95_pct"]


def test_a_verdict_written_before_a1_has_no_90_range(use_run):
    """Decision 15: a pre-A1 check keeps its own 95 % range; there is no 90 % range to show."""
    root, _ = use_run
    v = build_verdict(root, RUN)
    assert v["ci95_pct"] and v.get("range90_pct") is None
    assert jobs.run_line(root, None, root / "runs" / RUN)["range90"] is None


def test_the_90_range_is_rebuilt_from_the_posterior_when_the_key_is_missing(tmp_path):
    """Dropping `range90` from an A1 summary gives the same range back, its low end the summary's `worst`."""
    from evolvekit.app.verdict import range90_of

    _, summary = _a1_run(tmp_path)
    rebuilt = range90_of({k: v for k, v in summary.items() if k != "range90"})
    assert rebuilt == pytest.approx(summary["range90"]) and rebuilt[0] == pytest.approx(summary["worst"])


def test_posterior_interval90_is_symmetric_about_its_mean_and_its_low_end_is_the_5_percent_quantile():
    from evolvekit.stats import Posterior

    post = Posterior(n=5, mu=0.06, scale=0.01, df=4)
    low, high = post.interval90()
    assert low == post.quantile_low(0.05) and low < post.mu < high
    assert high - post.mu == pytest.approx(post.mu - low)
    assert post.p_above(low) == pytest.approx(0.95)


def test_an_end_that_rounds_to_zero_reads_about_the_same_never_0_0_worse():
    from evolvekit.app.verdict import _span

    assert _span(-0.02, 3.0) == "somewhere between about the same and 3.0 % better"
    assert _span(-2.0, 0.03) == "somewhere between 2.0 % worse and about the same"
    assert "0.0" not in _span(-0.04, 0.04)
    assert _span(-1.0, 2.0) == "somewhere between 1.0 % worse and 2.0 % better"


def test_a_keep_line_gives_the_middle_figure_in_the_use_lines_words(tmp_path):
    """A1's keep line leads with the posterior mean as the use line says it, then its chance and 90 % range."""
    from evolvekit.confirm import verdict_summary

    root, _ = study_with_runs(tmp_path)
    summary = verdict_summary([0.05, -0.02, 0.06, -0.03, 0.04], direction="minimize")
    finished_run(root / "runs" / RUN, decision="keep", summary=summary)
    line = build_verdict(root, RUN)["line"]
    middle = line.split("held-back cases: ", 1)[1].split(",", 1)[0]
    assert middle.endswith(("lower cost", "lower", "higher", "worse")) or " % " in middle, line
    assert f"{abs(summary['mean']):.1f} %" in middle, line
    assert "a chance of" in line and "its 90 % range is" in line and line.endswith(".")


# -- against the harness defaults (A4.3c, S11) ---------------------------------

DEFAULTS_LINE = "On the same held-back cases, against the harness defaults ({whose}): "


def _library_study(home, name: str, *, warm: str | None = None, held: int = 3) -> Path:
    """A demo study in `home` with the sample cases, `held` of them held back; `warm` marks it
    warm-started from the study of that short name -- made here when the home has none: a
    finished study that started from a value set by hand, so not from the harness defaults."""
    import yaml

    if warm and not (home.studies_dir / warm).exists():
        source = home.study_root(home.create_study("demo-tour", "tune", warm))
        assert source.name == warm
        _edit_yaml(source / "study.yaml",
                   lambda d: d["vary"]["settings"].update(neighbours={"tune": True, "start": 10}))
        finished_run(source / "runs" / RUN, check=False)
    slug = home.create_study("demo-tour", "tune", name)
    home.use_samples(slug)
    home.split(slug, held)
    root = home.study_root(slug)
    if warm:
        data = yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))
        data["warm"] = {"from": warm, "run": RUN, "at": "2026-01-01T00:12:00+00:00"}
        (root / "study.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return root


def _edited_cases(root: Path) -> None:
    """The study's case files keep their names but not their content."""
    for case in (root / "cases").glob("*.json"):
        case.write_text(case.read_text(encoding="utf-8") + "\n", encoding="utf-8")


def _confirm_names(cases: list[str]) -> list[str]:
    """The held-back cases named as the final check names them: `confirm` reads the stage's
    `instance_names()` over `../../<case>` -- each file's stem when the stems tell them apart
    (pre-merge testing: the tests named them `../../<case>`, which the product never writes)."""
    from evolvekit.config import StageConfig

    stage = StageConfig(id="full", kind="command", instances=tuple(f"../../{case}" for case in cases))
    return list(stage.instance_names())


def _checked(root: Path, started: str, *, base: list[float], best: list[float], decision: str = "keep",
             seeds: tuple[int, ...] = (1001, 1002, 1003)) -> tuple[Path, list[dict]]:
    """A finished run whose final check ran the starting point at `base[i]` and the best (`c1`) at
    `best[i]` on held-back case i (plus a little per run), naming the cases as `confirm` does."""
    from evolvekit.harness.study import load_study

    run_dir = root / "runs" / (started[:10].replace("-", "") + "-" + started[11:19].replace(":", ""))
    finished_run(run_dir, decision=decision, started=started)
    rows = []
    for i, name in enumerate(_confirm_names(load_study(root).test)):
        for j, seed in enumerate(seeds):
            rows += [{"configuration": "baseline", "instance": name, "seed": seed, "ok": True,
                      "kpis": {"tour_length": base[i] + 0.3 * j}},
                     {"configuration": "c1", "instance": name, "seed": seed, "ok": True,
                      "kpis": {"tour_length": best[i] + 0.2 * j}}]
    (run_dir / "confirm" / "final" / "results.json").write_text(json.dumps(rows), encoding="utf-8")
    return run_dir, rows


def _against(root: Path, run_dir: Path, rows: list[dict], decision: str) -> dict:
    """`execute._against_defaults` after the warm study's final check, then its verdict."""
    from evolvekit.confirm import Comparison
    from evolvekit.harness import execute
    from evolvekit.harness.study import load_study

    study = load_study(root)
    comparison = Comparison(label="final", objective="tour_length", direction="minimize", stage="full",
                            seeds=sorted({r["seed"] for r in rows}), instances=_confirm_names(study.test),
                            baseline_id="seed", candidates=["c1"], runs=rows)
    said: list[str] = []
    execute._against_defaults(root, run_dir, study, comparison, decision, said.append)
    assert bool(said) is (study.warm is not None), "the log says what it compared, or why not"
    return build_verdict(root, run_dir.name)


def _paired_chance(theirs: list[dict], ours: list[dict], side: str) -> float:
    import math

    from evolvekit.confirm import verdict_summary

    gains = []
    for case in sorted({r["instance"] for r in ours}):
        d = {r["seed"]: r["kpis"]["tour_length"] for r in theirs
             if r["instance"] == case and r["configuration"] == "baseline"}
        mine = {r["seed"]: r["kpis"]["tour_length"] for r in ours if r["instance"] == case and r["configuration"] == side}
        gains.append(sum(math.log(d[s] / mine[s]) for s in d) / len(d))
    return verdict_summary(gains, direction="minimize")["chance"]


@pytest.mark.parametrize("decision, side", [("use", "c1"), ("keep", "baseline")])
def test_a_warm_started_verdict_adds_the_line_against_the_defaults(tmp_path, capsys, decision, side):
    """The side compared is what the verdict tells a person to run: the new settings on use, else the
    starting point (the warm study's own baseline runs: the previous winner)."""
    from evolvekit.app.report import render_report
    from evolvekit.app.store import Home
    from evolvekit.cli import _say_verdict

    home = Home(tmp_path / "home")
    summer = _library_study(home, "Summer")
    _, theirs = _checked(summer, "2026-01-01T00:00:00+00:00", base=[50.0, 60.0, 70.0], best=[49.0, 59.0, 69.0])
    autumn = _library_study(home, "Autumn", warm="spring")
    run_dir, ours = _checked(autumn, "2026-01-02T00:00:00+00:00", base=[49.0, 58.0, 69.5], best=[47.0, 56.0, 67.0],
                             decision=decision)
    plain = build_verdict(autumn, run_dir.name)
    assert "against_defaults" not in plain, "no line before the final check wrote it"
    v = _against(autumn, run_dir, ours, decision)
    got = v["against_defaults"]
    assert got["measured"] is True and got["line"].startswith(DEFAULTS_LINE.format(whose=got["side"])), got
    assert got["chance"] == pytest.approx(_paired_chance(theirs, ours, side)), "verdict_summary of the paired log gains"
    assert got["decision"] in ("use", "keep", "worse") and got["range90_pct"] and got["mean_pct"] is not None
    assert got["from"] == {"study": summer.name, "name": "Summer", "run": "20260101-000000", "cases": 3, "seeds": 3}
    assert got["side"] == ("the new settings" if decision == "use" else "the starting point")
    assert "does not change what this study recommends" in got["note"] and "Summer" in got["note"]
    assert "reuses" not in got and "chose this study's starting point" not in got["note"], \
        "Autumn did not start from Summer's winner"
    assert {k: v[k] for k in ("decision", "line", "advice")} == {k: plain[k] for k in ("decision", "line", "advice")}, \
        "information about the same runs: the study's own answer is unchanged"
    if got["decision"] == "use":
        assert "than the harness defaults" in got["line"] and "your starting point" not in got["line"]
    saved = json.loads((run_dir / "confirm" / "final" / "against_defaults.json").read_text(encoding="utf-8"))
    assert saved["label"] == "against the harness defaults" and saved["looks"] == 1 and saved["baseline_id"] == "defaults"
    assert saved["numbers_from"] == got["from"] and saved["reuses"] is False
    # Wherever the verdict is read, the line is the document's.
    report = render_report(v)
    assert report.index(v["advice"]) < report.index(got["line"]) < report.index("## Held-back cases")
    page = jobs.results(autumn, run_dir.name, document_of)
    assert page["against_defaults"] == got
    assert "On the same held-back cases, against the harness defaults" in jobs.report_html(page)
    capsys.readouterr()
    _say_verdict(v)
    out = capsys.readouterr().out.splitlines()
    assert out[out.index(v["advice"]) + 1] == got["line"], "information after the answer and what to do about it"


def _edit_yaml(path: Path, change) -> None:
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _not_measured(tmp_path: Path, why: str) -> dict:
    from evolvekit.app.store import Home

    home = Home(tmp_path / "home")
    if why != "no defaults study":
        summer = _library_study(home, "Summer", held=1 if why == "other cases" else 3)
        seeds = (2001, 2002, 2003) if why == "no shared runs" else (1001, 1002, 1003)
        _checked(summer, "2026-01-01T00:00:00+00:00", base=[50.0, 60.0, 70.0], best=[49.0, 59.0, 69.0], seeds=seeds)
        if why == "other time per case":
            _edit_yaml(summer / "study.yaml", lambda d: d.setdefault("limits", {}).update(time_per_case_s=7))
        if why == "other harness version":
            _edit_yaml(summer / "harness" / "harness.yaml", lambda d: d.update(version="0.9.0"))
    autumn = _library_study(home, "Autumn", warm="spring")
    if why == "same names other content":
        _edited_cases(autumn)
    run_dir, ours = _checked(autumn, "2026-01-02T00:00:00+00:00", base=[49.0, 58.0, 69.5], best=[47.0, 56.0, 67.0],
                             decision="use")
    return _against(autumn, run_dir, ours, "use")


@pytest.mark.parametrize("why, reason", [
    ("no defaults study", "no finished study on this application started from the harness defaults"),
    ("other cases", "it held back other cases"),
    ("same names other content", "it held back other cases"),
    ("no shared runs", "its final check has no runs on the same cases and runs"),
    ("other time per case", "it ran at another time per case"),
    ("other harness version", "it ran on another version of the harness"),
])
def test_against_the_defaults_is_not_measured_when_the_cases_differ(tmp_path, why, reason):
    v = _not_measured(tmp_path, why)
    got = v["against_defaults"]
    assert got == {"measured": False, "why": reason, "line": f"Against the harness defaults: not measured ({reason})."}
    assert v["decision"] == "use", "the study's own answer stands"


def test_the_defaults_study_that_held_back_the_same_cases_is_preferred(tmp_path):
    from evolvekit.app.store import Home

    home = Home(tmp_path / "home")
    summer = _library_study(home, "Summer")
    _checked(summer, "2026-01-01T00:00:00+00:00", base=[50.0, 60.0, 70.0], best=[49.0, 59.0, 69.0])
    spring = _library_study(home, "Spring", held=1)
    _edited_cases(spring)
    _checked(spring, "2026-01-01T06:00:00+00:00", base=[50.0], best=[49.0])
    autumn = _library_study(home, "Autumn", warm="spring")
    run_dir, ours = _checked(autumn, "2026-01-02T00:00:00+00:00", base=[49.0, 58.0, 69.5], best=[47.0, 56.0, 67.0])
    got = _against(autumn, run_dir, ours, "keep")["against_defaults"]
    assert got["measured"] is True and got["from"]["study"] == summer.name, "the later Spring held back other cases"


def test_a_study_that_is_not_warm_started_has_no_line_against_the_defaults(tmp_path):
    from evolvekit.app.store import Home

    home = Home(tmp_path / "home")
    summer = _library_study(home, "Summer")
    _checked(summer, "2026-01-01T00:00:00+00:00", base=[50.0, 60.0, 70.0], best=[49.0, 59.0, 69.0])
    plain = _library_study(home, "Autumn")
    run_dir, ours = _checked(plain, "2026-01-02T00:00:00+00:00", base=[49.0, 58.0, 69.5], best=[47.0, 56.0, 67.0],
                             decision="use")
    v = _against(plain, run_dir, ours, "use")
    assert "against_defaults" not in v and not (run_dir / "confirm" / "final" / "against_defaults.json").exists()


@pytest.mark.parametrize("through", [False, True])
def test_in_the_warm_studys_own_chain_the_line_against_the_defaults_is_not_measured(tmp_path, through):
    """Decision 15c (revised): Autumn started from the defaults study's winner -- directly, or
    through a study warm-started from it -- on the same held-back cases, so the line would replay
    that choice (about 92 % use for no true difference): not measured, by the study's display
    name, no number; `reuses` is kept in the file for engineers."""
    from evolvekit.app.store import Home

    home = Home(tmp_path / "home")
    summer = _library_study(home, "Depot summer")
    _checked(summer, "2026-01-01T00:00:00+00:00", base=[50.0, 60.0, 70.0], best=[49.0, 59.0, 69.0], decision="use")
    start = summer.name
    if through:
        spring = _library_study(home, "Depot spring", warm=summer.name)
        _checked(spring, "2026-01-01T06:00:00+00:00", base=[49.0, 59.0, 69.0], best=[48.0, 58.0, 68.0],
                 decision="use")
        start = spring.name
    autumn = _library_study(home, "Autumn", warm=start)
    run_dir, ours = _checked(autumn, "2026-01-02T00:00:00+00:00", base=[49.0, 58.0, 69.5], best=[47.0, 56.0, 67.0])
    v = _against(autumn, run_dir, ours, "keep")
    reason = "Depot summer chose this study's starting point on these same held-back cases, so they cannot tell"
    assert v["against_defaults"] == {"measured": False, "why": reason,
                                     "line": f"Against the harness defaults: not measured ({reason})."}
    saved = json.loads((run_dir / "confirm" / "final" / "against_defaults.json").read_text(encoding="utf-8"))
    assert saved == {"measured": False, "why": reason, "reuses": True}


@pytest.mark.parametrize("root_cases", ["the same", "other"])
def test_a_later_defaults_study_is_not_measured_when_the_chains_root_held_back_the_same_cases(tmp_path, root_cases):
    """Decision 17: Depot summer (from the defaults) chose Autumn's starting point; Depot winter,
    later and also from the defaults, is the study the line would be read against. A case's effect
    is the same in every study, so on the cases Depot summer held back too the line would replay
    its choice (about 77 % use for no true difference when the cases vary more than the runs): not
    measured, naming Depot summer. When Depot summer held back other cases, Depot winter's line is
    measured."""
    from evolvekit.app.store import Home

    home = Home(tmp_path / "home")
    summer = _library_study(home, "Depot summer")
    if root_cases == "other":
        _edited_cases(summer)
    _checked(summer, "2026-01-01T00:00:00+00:00", base=[50.0, 60.0, 70.0], best=[49.0, 59.0, 69.0], decision="use")
    winter = _library_study(home, "Depot winter")
    _checked(winter, "2026-01-01T06:00:00+00:00", base=[50.5, 60.5, 70.5], best=[50.0, 60.0, 70.0])
    autumn = _library_study(home, "Autumn", warm=summer.name)
    run_dir, ours = _checked(autumn, "2026-01-02T00:00:00+00:00", base=[49.0, 58.0, 69.5], best=[47.0, 56.0, 67.0])
    got = _against(autumn, run_dir, ours, "keep")["against_defaults"]
    if root_cases == "other":
        assert got["measured"] is True and got["from"]["name"] == "Depot winter"
        return
    reason = "Depot summer chose this study's starting point on these same held-back cases, so they cannot tell"
    assert got == {"measured": False, "why": reason, "line": f"Against the harness defaults: not measured ({reason})."}


<<<<<<< HEAD
@pytest.mark.parametrize("what, keep", [("settings", "Keep today's settings"), ("data changes", "Keep today's data"),
                                        ("combination of settings and data changes", "Keep today's settings and data")])
def test_a_trade_off_says_that_no_point_was_checked_and_what_to_do(what, keep):
    from evolvekit.app.verdict import _final_words

    goal = {"kpi": "cost", "says": "cost and speed", "direction": "lower", "tradeoff": True}
    line = "No point of the trade-off has been checked."
    skipped = {"final": {"skipped": "no point of the trade-off has been checked", "tradeoff": "tradeoff.json"}}
    can = {"study": "depot", "can_pick": True, "why": None, "picks": {"allowed": 3, "used": [], "left": 3}}
    pick = (f"Pick a point of the trade-off to check it on the held-back cases (evolvekit study pick depot <id>), or "
            f"{keep[:1].lower() + keep[1:]}.")
    assert _final_words(skipped, None, goal, what, "Toy's own defaults", picked=can) == {
        "state": "skipped", "line": line, "advice": pick}
    assert _final_words({}, None, goal, what, picked=can) == {"state": "missing", "line": line, "advice": pick}
    cannot = {**can, "can_pick": False,
              "why": "the three picks of this study are used; a new study that holds back other cases can check more"}
    assert _final_words(skipped, None, goal, what, picked=cannot)["advice"] == f"{keep}: {cannot['why']}."
    assert _final_words(skipped, None, goal, what)["advice"] == f"{keep} for now."
    not_run = {"final": {"skipped": NOT_RUN, "not_run": True}}
    assert _final_words(not_run, None, goal, what)["line"].startswith("The search did not run")
    for picked in (can, cannot, None):
        assert "later version" not in _final_words(skipped, None, goal, what, picked=picked)["advice"]


REFUSED = "a point is checked on at least two held-back cases, and this study holds back one"


@pytest.mark.parametrize("can_pick", [False, True])
def test_a_refused_automatic_pick_is_the_line(can_pick):
    """Its sentence why, in place of "No point of the trade-off has been checked." (task 6's refusals)."""
    from evolvekit.app.verdict import _decision_word, _final_words

    goal = {"kpi": "cost", "says": "cost and speed", "direction": "lower", "tradeoff": True}
    job = {"final": {"skipped": REFUSED, "tradeoff": "tradeoff.json"}}
    picked = {"study": "depot", "can_pick": can_pick, "why": None if can_pick else REFUSED}
    words = _final_words(job, None, goal, "settings", picked=picked)
    assert words["line"] == "A point is checked on at least two held-back cases, and this study holds back one."
    assert words["advice"] == ("Pick a point of the trade-off to check it on the held-back cases (evolvekit study pick "
                               "depot <id>), or keep today's settings." if can_pick else "Keep today's settings for now.")
    assert _decision_word(words, job["final"]) == "skipped"
    equal = {"final": {"skipped": "the best point equals the starting point within the tolerances", "decision": "keep",
                       "candidate": "g001-c0002", "tradeoff": "tradeoff.json"}}
    words = _final_words(equal, None, goal, "settings", picked=picked)
    assert words["line"] == "The best point equals the starting point within the tolerances."
    assert words["advice"].startswith("Keep today's settings: the point first in the goal's order differs")
    assert ("Pick a point" in words["advice"]) is can_pick
    assert _decision_word(words, equal["final"]) == "keep", "the levels run without a deciding level"


# -- a pick's check, in words ----------------------------------------------------------------------------


PICK_GOAL = {"kpi": "rate", "says": "deliveries per hour and cost", "direction": "higher", "tradeoff": True,
             "first": "deliveries per hour"}
LEFT_2 = {"study": "depot", "can_pick": True, "why": None, "picks": {"allowed": 3, "used": [], "left": 2}}


def _pick_words(measures, gains=None, *, given=None, picked=LEFT_2, n=1, by="person", **kwargs):
    """`_final_words` of a pick's comparison made of `gains` (log gains per case, per measure) or of `given` runs
    (`test_confirm_measures.compared`)."""
    from test_confirm_measures import compared, values

    from evolvekit.app.verdict import _final_words

    if given is None:
        by_kpi = {m["kpi"]: m["direction"] for m in measures}
        given = {kpi: values(d, by_kpi[kpi]) for kpi, d in gains.items()}
    comparison = compared(measures, given, **kwargs).to_json()
    comparison["pick"] = {**comparison["pick"], "n": n, "ordinal": n, "by": by}  # declared with both
    result = comparison["per_candidate"]["c"]
    job = {"final": {"candidate": "c", "decision": result["decision"], "pick": n, "comparison": "x"}}
    return _final_words(job, comparison, PICK_GOAL, "settings", picked=picked), result


def _two():
    from test_confirm_measures import measure

    return [measure("rate"), measure("cost", "may_lose", "3 %")]


def _gains(kind: str) -> dict:
    from test_confirm_measures import M, _at_least, gains_with

    return {"use": {"rate": _at_least(2.1, "maximize"), "cost": gains_with(0.99, at=-M)},
            "keep": {"rate": gains_with(0.9), "cost": gains_with(0.99, at=-M)},
            "worse": {"rate": [-g for g in _at_least(2.0, "maximize")], "cost": gains_with(0.99, at=-M)}}[kind]


def test_a_use_of_a_pick_says_its_measures_and_the_settings_of_the_pick():
    from evolvekit.confirm import pick_rule_words

    words, result = _pick_words(_two(), _gains("use"), n=2)
    assert result["decision"] == "use" and words["decision"] == "use" and words["state"] == "confirmed"
    assert words["line"] == ("Use: deliveries per hour gains at least 2.1 %, and cost loses no more than the 3 % you "
                             "allowed (chance 99 %).")
    assert words["line"] == f"Use: {result['measures']['verdict']}.", "Task 2's sentence, exactly"
    assert words["advice"] == ("Use the settings of pick 2: they are probably better on cases the search never saw, on "
                               "the terms you set.")
    assert words["rule"] == pick_rule_words(result["measures"]["level"])
    row = result["measures"]["measures"][result["measures"]["read_on"] - 1]
    assert words["numbers_from"] == {"measure": result["measures"]["read_on"], "kpi": row["kpi"], "role": row["role"],
                                     "allowed": row["allowed"], "unit": "percent"}
    assert words["chance"] == result["measures"]["chance"] and words["chance_words"] == "99 %"
    assert (words["mean"], words["range90"], words["worst_pct"]) == (row["mean_difference"], row["range90"], row["worst"])


def test_a_keep_and_a_worse_of_a_pick_name_the_measure_read_and_the_picks_left():
    words, result = _pick_words(_two(), _gains("keep"))
    assert words["decision"] == "keep" and words["state"] == "unclear"
    assert words["line"] == f"Keep: {result['measures']['verdict']}."
    assert words["line"].startswith("Keep: a gain on deliveries per hour is not shown (chance ")
    assert words["advice"] == "Keep today's settings for now: the gain is not proven. You have 2 picks left."
    words, result = _pick_words(_two(), _gains("worse"), picked={**LEFT_2, "picks": {"allowed": 3, "used": [], "left": 1}})
    assert words["decision"] == "worse" and words["line"].startswith("Worse: loses on deliveries per hour")
    assert words["advice"] == ("Keep today's settings: the new settings did worse on cases the search never saw. You have "
                               "1 pick left.")
    words, _ = _pick_words(_two(), _gains("keep"),
                           picked={**LEFT_2, "can_pick": False, "picks": {"allowed": 3, "used": [], "left": 0}})
    assert words["advice"] == ("Keep today's settings for now: the gain is not proven. The three picks are used; a new "
                               "study that holds back other cases can check more.")
    words, _ = _pick_words(_two(), _gains("keep"), picked={"picks": None})
    assert words["advice"] == "Keep today's settings for now: the gain is not proven.", "no ledger, no count"


def test_picks_left_that_cannot_be_picked_now_say_why():
    why = "held-back cases cases/a.json and cases/b.json have the same content; keep only one of each in the study"
    words, _ = _pick_words(_two(), _gains("keep"), picked={**LEFT_2, "can_pick": False, "why": why})
    assert words["advice"] == ("Keep today's settings for now: the gain is not proven. You have 2 picks left, but no "
                               f"point can be picked now: {why}.")


def test_a_finished_pick_whose_check_cannot_be_read_says_so_in_the_report():
    from evolvekit.app.report import render_report

    verdict = {"study": "depot", "line": "Use: x.", "decision": "use", "picks": {"allowed": 3, "left": 1, "used": [
        {"n": 1, "id": "a", "run": "r1", "decision": "use", "line": "Use: x."},
        {"n": 2, "id": "b", "run": "r1", "decision": "keep", "line": None},
        {"n": 3, "id": "c", "run": "r2", "decision": None, "line": None}]}}
    lines = render_report(verdict).splitlines()
    picked = lines[lines.index("## Picks of this study") + 2:][:3]
    assert picked == ["- Pick 1 (a, run r1): Use: x.", "- Pick 2 (b, run r1): its check cannot be read",
                      "- Pick 3 (c, run r2): its check is not finished"]
    assert not any(line.endswith(": keep") for line in lines)


def test_a_pick_its_chances_would_pass_alone_but_not_as_one_of_three_says_so():
    from test_confirm_measures import gains_with, measure

    words, result = _pick_words([measure("rate")], {"rate": gains_with(0.97)})
    assert result["holm"]["own"] == "use" and result["holm"]["passed"] is False and words["decision"] == "keep"
    assert words["line"] == ("Keep: as the only check it would pass, but a pick needs 98.33 %: "
                             f"{result['measures']['verdict']}."), "the level its comparison was declared with"
    words, result = _pick_words([measure("rate")], {"rate": gains_with(0.97)}, level=0.994)
    assert words["line"].startswith("Keep: as the only check it would pass, but a pick needs 99.4 %: ")


def test_a_use_that_failed_more_runs_is_keep_in_its_own_sentence():
    from test_confirm_measures import TWO, USE_TWO, _per_run

    given = {kpi: _per_run(v) for kpi, v in USE_TWO.items()}
    for kpi in given:
        given[kpi][0] = [given[kpi][0][0], given[kpi][0][1], (given[kpi][0][2][0], None)]
    words, result = _pick_words(TWO, given=given, seeds=(0, 1, 2), level=0.97)
    assert result["decision"] == "keep" and words["decision"] == "keep" and words["failed_more"] == 1
    assert words["line"] == "Keep: passes on the results, but it failed 1 run the starting point finished."


def test_a_pick_that_failed_more_runs_is_never_said_to_pass_as_the_only_check():
    """Its chances alone would pass at 95 % and not at the level; its failed runs keep it either way."""
    from test_confirm_measures import _at_least, measure, values

    good = values(_at_least(2.1, "maximize"), "maximize")
    per_run = [[pair, pair, (pair[0], None) if i in (1, 2) else pair] for i, pair in enumerate(good)]
    words, result = _pick_words([measure("rate")], given={"rate": per_run}, seeds=(0, 1, 2))
    assert result["holm"]["own"] == "use" and result["holm"]["passed"] is False and words["failed_more"] == 2
    assert words["line"] == f"Keep: {result['measures']['verdict']}; it failed 2 runs the starting point finished."


def test_a_pick_no_run_of_which_differed_has_no_figures():
    from evolvekit.app.verdict import no_difference_line

    words, result = _pick_words(_two(), {"rate": [0.0] * 4, "cost": [0.0] * 4})
    assert result["identical"] and words["state"] == "same" and words["decision"] == "keep"
    assert words["line"] == no_difference_line("settings")
    assert (words["mean"], words["range90"], words["chance"], words["chance_words"]) == (None, None, None, "")
    assert words["advice"].endswith("You have 2 picks left.")


def test_a_measure_without_a_chance_is_read_and_no_chance_is_claimed():
    from test_confirm_measures import values

    given = {"rate": values([-0.03, -0.031, -0.029, -0.032], "maximize"),
             "cost": [(100.0, 99.0), (None, None), (None, None), (None, None)]}
    words, result = _pick_words(_two(), given=given)
    assert result["measures"]["chance"] is None and words["decision"] == "keep", "never worse beside a missing chance"
    assert words["chance"] is None and words["chance_words"] == ""
    assert words["numbers_from"]["kpi"] == "cost"
    assert words["line"] == "Keep: cost could not be compared: fewer than two held-back cases have a result."


def test_a_measure_in_its_own_units_gives_no_percent():
    from test_confirm_measures import _at_least, measure, values

    given = {"rate": values(_at_least(2.1, "maximize"), "maximize"),
             "cost": [(0.0, -0.01), (0.0, -0.02), (0.0, -0.03), (0.0, -0.01)]}
    words, result = _pick_words([measure("rate"), measure("cost")], given=given)
    rows = result["measures"]["measures"]
    assert rows[1]["unit"] == "absolute" and result["measures"]["read_on"] == 2, "the gain in its own units is read"
    assert (words["mean"], words["range90"], words["worst_pct"]) == (None, None, None)
    assert words["numbers_from"]["unit"] == "absolute" and words["chance"] == rows[1]["chance"]


def test_three_measures_and_a_levels_pick():
    from test_confirm_measures import _at_least, measure

    from evolvekit.app.verdict import LEVELS_PICK
    from evolvekit.confirm import pick_rule_words

    three = [measure("rate"), measure("cost", "may_lose", "2.5 %"), measure("late")]
    words, result = _pick_words(three, {"rate": _at_least(2.1, "maximize"), "cost": [0.02, 0.03, 0.025, 0.035],
                                        "late": _at_least(0.6, "minimize")}, by="levels")
    assert words["decision"] == "use" and words["line"] == f"Use: {result['measures']['verdict']}."
    assert words["rule"] == pick_rule_words(result["measures"]["level"]) + LEVELS_PICK
    assert words["rule"].endswith("(this study may check three points). The order and the tolerances of the "
                                  "goal say which.")


def test_no_line_or_advice_of_a_pick_speaks_in_odds():
    import re

    said = []
    for kind in ("use", "keep", "worse"):
        words, _ = _pick_words(_two(), _gains(kind))
        said += [words["line"], words["advice"], words["rule"], words["chance_words"]]
    for text in said:
        assert text and not re.search(r"\b\d+ in \d+\b|\bodds\b", text), text
=======
# -- the keys the Study page reads (stage 3a): when the best was found, how many came near, why keep


NEW_KEYS = {"found", "near", "measures", "why_not_search", "check"}
COUNTS = ("better", "worse", "same", "failed")
MEANS = {"use": 4.2, "keep": 1.2, "worse": -4.2, "single": 4.2}


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _edit(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def _noise(run_dir: Path, sd: float = 1.0, *, kpi: str = "tour_length", **stage) -> None:
    """The run's noise: one run of a combination varies by `sd` percent."""
    across = {"a": {"runs": 3, "mean": 100.0, "var": sd * sd}}
    _write(run_dir / "work" / "noise.json",
           {"schema": 2, "stages": {"full": {"kpis": {kpi: {"across": across, "runs": {}}}, **stage}}})


def _checked_run(run_dir: Path, decision: str, candidate: str, *, mean: float | None = None, looks: int | None = 1,
                 legs: tuple[float, float] = (3.0, 3.1)) -> None:
    """The final check of a run on two held-back cases, the second of them the same as at the starting point."""
    mean = MEANS[decision] if mean is None else mean
    cases = ["county-50", "city-9"][:1 if decision == "single" else 2]
    changes = [2 * mean, 0.0][:len(cases)]
    summary = {"n": len(cases), "mean": mean, "ci95": [mean - 1, mean + 1], "worst": mean - 1,
               "chance": {"use": 0.97, "worse": 0.02}.get(decision, 0.5)}
    _write(run_dir / "confirm" / "final" / "comparison.json", {
        "seeds": [1001, 1002, 1003], "instances": cases, **({} if looks is None else {"looks": looks}),
        "per_candidate": {candidate: {"summary": summary, "per_instance": [
            {"instance": c, "pairs": 3, "improvement_pct": x} for c, x in zip(cases, changes)]}}})
    _write(run_dir / "confirm" / "final" / "results.json", [
        {"configuration": who, "instance": case, "seed": s, "ok": True,
         "kpis": {"tour_length": 50.0 * (1 - x / 100 if who == candidate else 1), "longest_leg": leg}}
        for case, x in zip(cases, changes) for who, leg in zip(("baseline", candidate), legs) for s in (1001, 1002, 1003)])


def _searched(tmp_path: Path, decision: str = "keep", *, rounds: int = 4, noise: float | None = 1.0, phase: str = "done",
              monkeypatch=None, **check) -> tuple[Path, str]:
    """A run whose search found its best, combination 3 (2.3 % lower), in round 1, and what its final check came to."""
    from test_app_combinations import a_run, a_study, cid_of, row

    root = a_study(tmp_path)
    more = [row(15, (99, 197, 293), round_=2), row(16, (99, 198, 296), round_=2)]
    final = {"decision": decision, "candidate": cid_of(3), "confirmed": decision == "use", "seeds": 3,
             "comparison": "confirm/final/comparison.json"}
    if decision not in MEANS:
        final = {"stopped": {"stopped": True}, "skipped": {"skipped": NOTHING_HELD_BACK},
                 "none": {"skipped": START_STAYED_BEST}}.get(decision)
    run_dir = a_run(root, phase=phase, more_rows=more, final=final, monkeypatch=monkeypatch)
    _edit(run_dir / "job.json", lambda job: job.update(search={"generations": rounds, "best_id": cid_of(3), "aborted": False}))
    if noise is not None:
        _noise(run_dir, noise)
    if decision in MEANS:
        _checked_run(run_dir, decision, cid_of(3), **check)
    return root, RUN


def _document_of(_run_dir: Path) -> dict:
    """The status document of `_searched`: its best is combination 3."""
    return {"progress": {"best": {"id": "g001-c0003"}}}


def test_the_verdict_says_in_which_round_the_best_was_found(tmp_path):
    root, run = _searched(tmp_path)
    v = build_verdict(root, run)
    assert v["found"] == {"round": 1, "of": 4, "rounds_since": 3,
                          "line": "The best was found in round 1 of 4. The last 3 rounds found nothing better."}
    assert jobs.results(root, run, _document_of)["found"] == v["found"]


@pytest.mark.parametrize("rounds, line", [
    (1, "The best was found in round 1 of 1."),
    (2, "The best was found in round 1 of 2. The last round found nothing better."),
])
def test_the_last_round_and_no_round_since_are_said_so(tmp_path, rounds, line):
    found = build_verdict(*_searched(tmp_path, rounds=rounds))["found"]
    assert found["line"] == line and found["rounds_since"] == rounds - 1


def test_found_is_absent_when_the_starting_point_stayed_the_best_or_no_round_ran(tmp_path):
    assert not {"found", "near"} & set(build_verdict(*_searched(tmp_path / "a", "none")))
    assert not {"found", "near"} & set(build_verdict(*_not_run(tmp_path / "b")))
    root, run = _searched(tmp_path / "c", "stopped")
    _edit(root / "runs" / run / "job.json", lambda job: job["search"].update(best_id="g000-c0001"))
    assert not {"found", "near"} & set(build_verdict(root, run)), "the starting point is the best"


def test_found_of_a_run_whose_process_died_counts_the_rounds_that_finished(tmp_path):
    root, run = _searched(tmp_path, "pending")
    _edit(root / "runs" / run / "job.json", lambda job: job.pop("search"))
    found = build_verdict(root, run)["found"]
    assert found["round"] == 1 and found["of"] == 1, "the one round with an end in the events"


def test_a_continuation_that_died_has_the_best_it_found_not_the_one_of_the_session_before(tmp_path, monkeypatch):
    """`job.json` still has the search of the session before, whose best was 2.3 % lower in round 1; the continuation
    found 30 % lower in round 2, and its process is gone."""
    from evolvekit.app import combinations
    from evolvekit.status import build_status
    from test_app_combinations import A, B, C, T0, a_run, a_study, at, bred, cid_of, row, run_of, stage_started

    cid = cid_of(20, 2)
    more = [{"type": "run_finished", "ts": at(22)}, {"type": "run_started", "ts": at(30)},
            {"type": "generation_started", "ts": at(30), "generation": 2}, bred(20, 2), stage_started("full", [cid], 31)]
    for k, (case, value) in enumerate([(A, 70), (B, 140), (C, 210)]):
        more += run_of(cid, "full", case, value, 33 + k)
    more += [{"type": "generation_finished", "ts": at(40), "generation": 2},
             {"type": "generation_started", "ts": at(41), "generation": 3}]
    root = a_study(tmp_path)
    run_dir = a_run(root, phase="search", more_events=more, more_rows=[row(20, (70, 140, 210), round_=2)])
    _edit(run_dir / "job.json", lambda job: job.update(
        search={"stop_reason": "time", "generations": 1, "best_id": cid_of(3), "aborted": False}, started_at=T0,
        continued_at=at(30), resumed_at=at(30), hours_added=1.0))
    for alive in (True, False):
        monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: alive)
        best = jobs.status(root, RUN, build_status)["best"]
        assert best["id"] == cid and best["pct"] == best["steps"][-1]["pct"] == pytest.approx(30.0)
        assert best["found"]["words"] == "found in round 2" + (", the last one finished" if alive else "")
        assert [r["id"] for r in combinations.document(root, RUN)["rows"] if r["best"]] == [cid]
    v = build_verdict(root, RUN)
    assert v["found"]["line"] == "The best was found in round 2 of 2." and v["learned_from"]["pct"] == pytest.approx(30.0)
    # Before a round of its own is written, the best is the one the session before ended with.
    _edit(run_dir / "job.json", lambda job: job["search"].update(generations=2))
    assert build_verdict(root, RUN)["learned_from"]["pct"] == pytest.approx(7 / 3)


def test_near_counts_full_looks_only_and_not_the_best_itself(tmp_path):
    """Combination 15 is 1.8 % lower, 16 is 1.2 %, 5 is worse; 2 (a quick look), 11 (failed) and 13 (kept out) did
    better than the best and count for nothing."""
    root, run = _searched(tmp_path / "a")
    near = build_verdict(root, run)["near"]
    assert near == {"count": 1, "within_pct": 1.0, "floor_pct": pytest.approx(7 / 3 - 1.0),
                    "line": "1 other combination came within 1.0 % of it."}
    assert jobs.results(root, run, _document_of)["near"] == near
    near = build_verdict(*_searched(tmp_path / "b", noise=1.44))["near"]
    assert near["within_pct"] == 1.4 and near["line"] == "2 other combinations came within 1.4 % of it."
    near = build_verdict(*_searched(tmp_path / "c", noise=0.01))["near"]
    assert (near["count"], near["within_pct"]) == (0, 0.1), "never narrower than one step of the figures shown"
    assert near["line"] == "No other combination came within 0.1 % of it."


def test_near_counts_no_full_look_that_did_much_better_on_the_averages(tmp_path):
    """The search ranks by each case's change, and the figure shown is of the plain averages: 17 and 18 rank under the
    best's 2.3 % and are 4.3 % and 3.0 % lower."""
    from test_app_combinations import row

    root, run = _searched(tmp_path)
    with (root / "runs" / run / "runs.jsonl").open("a", encoding="utf-8") as rows:
        for number, values in ((17, (108, 198, 268)), (18, (104, 200, 278))):
            rows.write(json.dumps(row(number, values, round_=2)) + "\n")
    assert build_verdict(root, run)["near"]["count"] == 2, "15 below the best and 18 above it; 17 is too far above"


@pytest.mark.parametrize("why", ["no file", "no source", "another measure", "one run repeats itself", "levels", "none"])
def test_near_is_absent_without_a_measured_noise_of_the_goal(tmp_path, why):
    import yaml

    root, run = _searched(tmp_path, "none" if why == "none" else "keep", noise=None if why == "no file" else 1.0)
    run_dir = root / "runs" / run
    if why == "no source":
        _write(run_dir / "work" / "noise.json", {"schema": 2, "stages": {"full": {"kpis": {}}}})
    elif why == "another measure":
        _noise(run_dir, kpi="longest_leg")
    elif why == "one run repeats itself":  # its degrees of freedom are infinite: the 0.0 was never measured
        _noise(run_dir, repeatable=True)
    elif why == "levels":
        data = yaml.safe_load((run_dir / "study.yaml").read_text(encoding="utf-8"))
        data["goal"] = {"levels": [{"kpi": "tour_length", "direction": "lower", "equal_within": "1%"},
                                   {"kpi": "longest_leg", "direction": "lower"}]}
        (run_dir / "study.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    assert "near" not in build_verdict(root, run)


def test_the_status_document_and_the_verdict_read_one_noise(tmp_path):
    from evolvekit.status import build_status

    root, run = _searched(tmp_path, noise=1.44)
    noise = build_status(root / "runs" / run)["progress"]["noise"]
    assert noise["cv"]["tour_length"] == pytest.approx(0.0144)
    assert build_verdict(root, run)["near"]["within_pct"] == round(100 * noise["cv"]["tour_length"], 1)


def test_the_held_back_cases_are_counted_by_their_outcome(tmp_path):
    root, run = _searched(tmp_path, "keep")
    v = build_verdict(root, run)
    assert v["held_back"] == {"cases": 1, "runs_per_case": 3, "better": 1, "worse": 0, "same": 1, "failed": 0}
    assert sorted(row["outcome"] for row in v["by_case"]) == ["better", "same"]
    assert jobs.results(root, run, _document_of)["held_back"] == v["held_back"]


@pytest.mark.parametrize("decision", ["pending", "stopped", "skipped", "none"])
def test_without_held_back_rows_no_outcome_is_counted(decision, run_of):
    assert not set(COUNTS) & set(build_verdict(*run_of(decision))["held_back"])


@pytest.mark.parametrize("phase, spec, said", [
    ("done", ("use", "keep"), True), ("stopped", ("keep", "worse"), True),
    ("check", ("use", "keep"), False), ("failed", ("use", "keep"), False),  # an answer is held back
    ("check", ("keep", "worse"), False),  # none is held back, but the run is live
])
def test_a_run_per_kind_of_case_counts_its_held_back_cases_once_no_answer_is_held(tmp_path, monkeypatch, phase, spec, said):
    from test_per_group import _run_phase, per_group_run

    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)  # the run's process lives
    root, run_dir = per_group_run(tmp_path, {"small": (spec[0], 2), "large": (spec[1], 2)})
    _run_phase(run_dir, phase)
    v = build_verdict(root, "r1")
    outcomes = [row.get("outcome") for row in v["by_case"]]  # none on the rows of an answer held back
    assert v["held_back"] == {"cases": 4, "runs_per_case": 3,
                              **({name: outcomes.count(name) for name in COUNTS} if said else {})}
    assert v["held_back"]["cases"] == len(outcomes) == 4


def _tuned(root: Path) -> dict[str, dict]:
    from evolvekit.harness.manifest import load_harness

    return {s.name: s.parameter.describe() for s in load_harness(root / "harness").settings.values()}


def test_what_changed_says_the_range_the_study_declared_and_what_stayed(use_run):
    root, run = use_run
    v, page, harness = build_verdict(root, run), jobs.results(root, run, document_of), _tuned(root)
    rows = {c["name"]: c for c in v["changed"]}
    assert (rows["restart_after"]["low"], rows["restart_after"]["high"], rows["restart_after"]["choices"]) == (
        harness["restart_after"]["low"], harness["restart_after"]["high"], [])
    every = {c["name"]: c for c in page["changed"]}
    assert every["init"]["choices"] == harness["init"]["choices"] and every["init"]["low"] is None
    assert v["unchanged"] == [c["label"] for c in page["changed"] if not c["changed"]] and len(v["unchanged"]) == 2
    assert page["unchanged"] == v["unchanged"]


def test_the_range_is_the_one_the_run_itself_recorded(tmp_path):
    root, run = _searched(tmp_path)
    path = root / "runs" / run / "events.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    for p in first["parameters"]:
        if p["name"] == "neighbours":
            p.update(low=5, high=17)
    path.write_text("\n".join([json.dumps(first), *lines[1:]]) + "\n", encoding="utf-8")
    changed = {c["name"]: c for c in build_verdict(root, run)["changed"]}
    assert (changed["neighbours"]["low"], changed["neighbours"]["high"]) == (5, 17)


def test_a_code_change_has_no_range_and_no_setting_that_stayed(tmp_path):
    from dataclasses import replace

    from evolvekit.harness.study import CodeVary, load_study, save_study

    root, run = _searched(tmp_path)
    copy = root / "runs" / run
    save_study(replace(load_study(copy), settings={}, data={}, code=CodeVary(from_ref="working")), copy)
    v = build_verdict(root, run)
    assert "unchanged" not in v
    assert all(set(c) == {"name", "label", "from", "to"} for c in v["changed"])


def test_why_the_answer_is_not_the_searchs_figure_is_said_on_a_keep(tmp_path):
    root, run = _searched(tmp_path / "a")
    v = build_verdict(root, run)
    assert v["why_not_search"] == (
        "The search showed 2.3 % on the cases it learned from, and it picked the best of many tries there; "
        "the held-back cases, which it never saw, are the answer: 1.2 %.")
    assert jobs.results(root, run, _document_of)["why_not_search"] == v["why_not_search"]
    worse = build_verdict(*_searched(tmp_path / "b", mean=-0.4))
    assert worse["why_not_search"].endswith("are the answer: 0.4 % higher."), "the goal's own word"
    level = build_verdict(*_searched(tmp_path / "c", mean=-0.01))
    assert level["why_not_search"].endswith("are the answer: 0.0 %.")


@pytest.mark.parametrize("decision", ["use", "worse", "single", "pending", "stopped", "skipped", "none"])
def test_why_not_search_is_never_on_a_use(tmp_path, decision):
    """Nor on any other decision than keep."""
    v = build_verdict(*_searched(tmp_path, decision))
    assert v["decision"] == decision and "why_not_search" not in v


@pytest.mark.parametrize("mean", [2.34, 2.5, 5.0])
def test_why_not_search_needs_a_held_back_figure_below_the_searchs(tmp_path, mean):
    """A keep whose held-back figure is the search's 2.3 % or more: there is no difference to explain."""
    v = build_verdict(*_searched(tmp_path, mean=mean))
    assert v["decision"] == "keep" and "why_not_search" not in v


@pytest.mark.parametrize("values", [(101, 202, 303), (100, 200, 300), (100, 200, 299.94)])
def test_why_not_search_needs_a_gain_on_the_cases_learned_from(tmp_path, values):
    from test_app_combinations import cid_of, row

    root, run = _searched(tmp_path)
    path = root / "runs" / run / "runs.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows = [row(3, values) if r["id"] == cid_of(3) else r for r in rows]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert "why_not_search" not in build_verdict(root, run), "no gain, or one that reads 0.0 %"


def test_why_not_search_is_not_said_of_a_change_no_run_told_from_today(tmp_path):
    v = build_verdict(*_same_run(tmp_path, flagged=True))
    assert v["decision"] == "keep" and not {"why_not_search", "measures"} & set(v)


def _level_rows(root: Path, run: str, read_on: int) -> None:
    from test_app_combinations import cid_of

    row = {"direction": "minimize", "unit": "percent", "n": 2, "wins": 1, "losses": 1, "tolerance": None, "ci95": [-1.0, 3.0],
           "range90": [-0.5, 2.5], "worst": -0.5, "chance": 0.6, "state": "open", "clear": False, "mean_difference": 1.2}
    _edit(root / "runs" / run / "confirm" / "final" / "comparison.json", lambda c: c["per_candidate"][cid_of(3)].update(levels={
        "levels": [{**row, "level": 1, "kpi": "tour_length"}, {**row, "level": 2, "kpi": "longest_leg"}],
        "deciding": None, "read_on": read_on, "decision": "keep", "confirmed": False, "verdict": "not clear"}))


@pytest.mark.parametrize("read_on, said", [(1, True), (2, False)])
def test_why_not_search_with_goals_in_order_is_the_first_levels_only(tmp_path, read_on, said):
    """The search's figure is the first goal's: never set against another level's."""
    root, run = _searched(tmp_path)
    _level_rows(root, run, read_on)
    v = build_verdict(root, run)
    assert v["decision"] == "keep" and v["numbers_from"]["level"] == read_on
    assert ("why_not_search" in v) is said


def test_every_measure_is_compared_on_the_held_back_cases_the_goal_first(tmp_path):
    root, run = _searched(tmp_path)
    v, page = build_verdict(root, run), jobs.results(root, run, _document_of)
    goal, leg = v["measures"][0], next(m for m in v["measures"] if m["name"] == "longest_leg")
    assert goal == {"name": "tour_length", "label": goal["label"], "unit": goal["unit"], "direction": "lower", "goal": True,
                    "start": pytest.approx(50.0), "best": pytest.approx(49.4), "change_pct": pytest.approx(1.2),
                    "outcome": "better"}
    assert [m["goal"] for m in v["measures"]] == [True] + [False] * (len(v["measures"]) - 1)
    assert (leg["start"], leg["best"], leg["outcome"]) == (pytest.approx(3.0), pytest.approx(3.1), "worse")
    assert page["measures"] == v["measures"]
    assert {k["name"]: k["outcome"] for k in page["kpis"]} == {m["name"]: m["outcome"] for m in v["measures"]}
    assert leg["change_pct"] == pytest.approx(-100 / 30), "higher, and lower is better"
    assert {k["name"]: k["change_pct"] for k in page["kpis"]} == {m["name"]: m["change_pct"] for m in v["measures"]}
    for row in page["kpis"]:
        said = next(m for m in v["measures"] if m["name"] == row["name"])
        assert (said["start"], said["best"]) == (row["test"]["start"], row["test"]["best"])


@pytest.mark.parametrize("legs, outcome", [
    ((3.0, 3.001), "same"), ((3.0, 2.9), "better"), ((0.0, 0.0), "same"), ((0.0, 1.0), "worse"), ((3.0, None), None)])
def test_a_measures_outcome_is_by_its_own_direction(tmp_path, legs, outcome):
    v = build_verdict(*_searched(tmp_path, legs=legs))
    leg = next(m for m in v["measures"] if m["name"] == "longest_leg")
    assert leg["outcome"] == outcome
    change = (legs[0] - legs[1]) / legs[0] * 100 if legs[0] and legs[1] is not None else None
    assert leg["change_pct"] == (None if change is None else pytest.approx(change)), "none from 0, none without both values"


def _held_back_mean(root: Path, run: str, mean: float) -> None:
    from test_app_combinations import cid_of

    _edit(root / "runs" / run / "confirm" / "final" / "comparison.json",
          lambda c: c["per_candidate"][cid_of(3)]["summary"].update(mean=mean, worst=mean - 1, ci95=[mean - 1, mean + 1]))


@pytest.mark.parametrize("mean, outcome", [(0.9, "better"), (0.02, "same"), (-0.4, "worse")])
def test_the_goals_row_is_the_decisions_own_figure(tmp_path, mean, outcome):
    """The answer is the mean of the cases' paired changes, which the plain averages (1.2 %) are not: the row shows
    the strip's number, and its word follows it."""
    root, run = _searched(tmp_path)
    _held_back_mean(root, run, mean)
    v, page = build_verdict(root, run), jobs.results(root, run, _document_of)
    goal = v["measures"][0]
    assert goal["change_pct"] == v["mean_pct"] == page["final"]["mean"] == mean and goal["outcome"] == outcome
    assert (goal["start"], goal["best"]) == (pytest.approx(50.0), pytest.approx(49.4)), "the averages stay"
    row = next(k for k in page["kpis"] if k["name"] == "tour_length")
    assert (row["change_pct"], row["outcome"]) == (mean, outcome)


def _two_goals(root: Path, run: str) -> None:
    import yaml

    copy = root / "runs" / run / "study.yaml"
    data = yaml.safe_load(copy.read_text(encoding="utf-8"))
    data["goal"] = {"levels": [{"kpi": "tour_length", "direction": "lower", "equal_within": "1%"},
                               {"kpi": "longest_leg", "direction": "lower"}]}
    copy.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _first_level(root: Path, run: str, **fields) -> None:
    from test_app_combinations import cid_of

    _edit(root / "runs" / run / "confirm" / "final" / "comparison.json",
          lambda c: c["per_candidate"][cid_of(3)]["levels"]["levels"][0].update(fields))


@pytest.mark.parametrize("read_on", [1, 2])
def test_with_goals_in_order_each_goals_row_is_its_own_levels_figure(tmp_path, read_on):
    root, run = _searched(tmp_path)  # the plain averages: 1.2 % lower, the longest leg 3.3 % higher
    _two_goals(root, run)
    _level_rows(root, run, read_on)
    _first_level(root, run, mean_difference=0.7)
    v, page = build_verdict(root, run), jobs.results(root, run, _document_of)
    goal, leg = v["measures"][:2]
    assert (goal["change_pct"], leg["change_pct"]) == (0.7, 1.2) and leg["outcome"] == "better"
    assert v["mean_pct"] == (0.7, 1.2)[read_on - 1], "the row of the level it is read on is the strip's number"
    assert page["numbers_from"] == v["numbers_from"] and page["numbers_from"]["level"] == read_on
    assert page["measure"] == v["measure"] and page["measure"]["kpi"] == ("tour_length", "longest_leg")[read_on - 1]


def test_a_goal_compared_in_its_own_units_has_no_percent(tmp_path):
    root, run = _searched(tmp_path)
    _two_goals(root, run)
    _level_rows(root, run, 1)
    _first_level(root, run, unit="absolute")
    v = build_verdict(root, run)
    assert v["mean_pct"] is None and v["measures"][0]["change_pct"] is None and v["measures"][0]["outcome"] == "better"


@pytest.mark.parametrize("direction, outcome", [("higher", "better"), ("lower", "worse")])
def test_a_second_goals_measure_follows_the_studys_direction_not_the_harnesss(tmp_path, direction, outcome):
    """The study chooses each goal's direction; the harness says lower for the longest leg."""
    import yaml

    root, run = _searched(tmp_path)  # the longest leg rises from 3.0 to 3.1
    copy = root / "runs" / run / "study.yaml"
    data = yaml.safe_load(copy.read_text(encoding="utf-8"))
    data["goal"] = {"levels": [{"kpi": "tour_length", "direction": "lower", "equal_within": "1%"},
                               {"kpi": "longest_leg", "direction": direction}]}
    copy.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    v, page = build_verdict(root, run), jobs.results(root, run, _document_of)
    leg = next(m for m in v["measures"] if m["name"] == "longest_leg")
    assert (leg["direction"], leg["outcome"], leg["goal"]) == (direction, outcome, False)
    row = next(k for k in page["kpis"] if k["name"] == "longest_leg")
    assert (row["direction"], row["outcome"]) == ("lower", outcome), "the old key as it was, the outcome the study's"


def test_a_goal_to_raise_is_better_when_it_rises(tmp_path):
    import yaml

    root, run = _searched(tmp_path, mean=-1.2)
    _held_back_mean(root, run, 1.2)  # as a check that reads the goal upwards writes it
    copy = root / "runs" / run / "study.yaml"
    data = yaml.safe_load(copy.read_text(encoding="utf-8"))
    data["goal"] = {"levels": [{"kpi": "tour_length", "direction": "higher"}]}
    copy.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    goal = build_verdict(root, run)["measures"][0]
    assert (goal["direction"], goal["outcome"]) == ("higher", "better"), "the study's own goal, as the line reads it"
    assert goal["change_pct"] == 1.2


@pytest.mark.parametrize("decision", ["pending", "stopped", "skipped", "none"])
def test_no_measure_is_compared_without_an_answer(tmp_path, decision):
    root, run = _searched(tmp_path, decision)
    v, page = build_verdict(root, run), jobs.results(root, run, _document_of)
    for document in (v, page):
        assert not {"measures", "check"} & set(document)
    assert page["kpis"] and all("outcome" not in k for k in page["kpis"])


@pytest.mark.parametrize("looks, read", [(1, "read once"), (2, "read twice"), (3, "read 3 times")])
def test_the_check_says_how_much_it_ran_and_how_often_it_was_read(tmp_path, looks, read):
    root, run = _searched(tmp_path, "keep", looks=looks)
    events = root / "runs" / run / "confirm" / "final" / "events.jsonl"
    events.write_text("".join(json.dumps(e) + "\n" for e in [
        {"type": "run_started", "ts": "2026-01-01T01:00:00+00:00", "session": "s", "pid": 7},
        {"type": "run_finished", "ts": "2026-01-01T01:12:30+00:00", "session": "s", "pid": 7}]), encoding="utf-8")
    v = build_verdict(root, run)
    assert v["check"] == {"elapsed_s": pytest.approx(750.0), "runs_per_case": 3, "reads": looks,
                          "line": f"2 held-back cases, 3 runs each, {read}."}
    assert jobs.results(root, run, _document_of)["check"] == v["check"]


@pytest.mark.parametrize("cases, runs, line", [
    (5, 6, "5 held-back cases, 6 runs each, read once."), (5, 1, "5 held-back cases, 1 run each, read once."),
    (1, 3, "1 held-back case, 3 runs, read once.")])
def test_the_check_in_one_line(cases, runs, line):
    from evolvekit.app.verdict import _check_line

    assert _check_line(cases, runs, 1) == line


def test_a_check_without_its_events_has_no_time(tmp_path):
    assert build_verdict(*_searched(tmp_path))["check"]["elapsed_s"] is None


def test_a_check_that_does_not_say_how_often_it_was_read_has_no_key(tmp_path):
    """An answer written before the check counted its reads: how often it was read is not known."""
    assert "check" not in build_verdict(*_searched(tmp_path, looks=None))


def test_a_second_check_has_its_own_seconds(tmp_path):
    """A check run again days later (more runs, another process) says what it took, not the week between."""
    root, run = _searched(tmp_path, "keep", looks=2)
    events = root / "runs" / run / "confirm" / "final" / "events.jsonl"
    events.write_text("".join(json.dumps(e) + "\n" for pid, day in ((7, "01"), (8, "09")) for e in [
        {"type": "run_started", "ts": f"2026-01-{day}T01:00:00+00:00", "session": day, "pid": pid},
        {"type": "run_finished", "ts": f"2026-01-{day}T01:00:40+00:00", "session": day, "pid": pid}]), encoding="utf-8")
    assert build_verdict(root, run)["check"]["elapsed_s"] == pytest.approx(40.0)


@pytest.mark.parametrize("phase", ["search", "check"])
def test_while_a_run_is_live_none_of_the_new_keys_is_there(tmp_path, monkeypatch, phase):
    v = build_verdict(*_searched(tmp_path, "pending", phase=phase, monkeypatch=monkeypatch))
    assert v["phase"] == phase and v["decision"] == "pending"
    assert not NEW_KEYS & set(v)


@pytest.mark.parametrize("decision", ["use", "keep", "worse", "single", "pending", "stopped", "skipped", "none"])
def test_the_new_keys_never_change_the_decision_the_line_or_the_advice(tmp_path, decision):
    with_them = build_verdict(*_searched(tmp_path / "a", decision))
    without = {"looks": None} if decision in MEANS else {}
    root, run = _searched(tmp_path / "b", decision, noise=None, **without)
    _edit(root / "runs" / run / "job.json", lambda job: job["search"].pop("generations"))
    (root / "runs" / run / "events.jsonl").unlink()
    bare = build_verdict(root, run)
    for key in ("decision", "line", "advice", "schema"):
        assert with_them[key] == bare[key], key
    assert with_them["decision"] == decision
    assert not {"near", "check"} & set(bare)
    if decision in MEANS:
        assert {"near", "check", "found", "measures"} <= set(with_them)


def test_a_legacy_run_has_only_the_keys_its_files_say_and_still_a_document(use_run):
    """No rounds on its rows, no noise and no count of the check's reads: what is left is read from the check's
    runs. Without those too there is none of the new keys."""
    root, run = use_run
    v = build_verdict(root, run)
    assert NEW_KEYS & set(v) == {"measures"} == NEW_KEYS & set(jobs.results(root, run, document_of))
    assert v["held_back"] == {"cases": 1, "runs_per_case": 3, "better": 1, "worse": 0, "same": 0, "failed": 0}
    (root / "runs" / run / "confirm" / "final" / "results.json").unlink()
    v = build_verdict(root, run)
    assert v["decision"] == "use" and v["line"].startswith("Probably better")
    assert not NEW_KEYS & set(v) and v["held_back"] == {"cases": 1, "runs_per_case": 3}
    assert not NEW_KEYS & set(jobs.results(root, run, document_of))


def test_a_file_that_means_nothing_takes_no_answer_with_it(tmp_path, monkeypatch, capsys):
    from evolvekit.app import combinations

    def broken(*args):
        raise ValueError("no such thing")

    root, run = _searched(tmp_path, "keep")
    monkeypatch.setattr(combinations, "core", broken)
    v = build_verdict(root, run)
    assert v["decision"] == "keep" and "near" not in v and "found" in v


@pytest.mark.parametrize("decision", ["use", "keep", "worse", "single", "none", "pending", "stopped", "skipped"])
def test_the_change_of_a_measure_is_there_only_with_the_answers_figures(tmp_path, decision):
    root, run = _searched(tmp_path, decision)
    v, page = build_verdict(root, run), jobs.results(root, run, _document_of)
    if decision in MEANS:
        assert v["measures"][0]["change_pct"] == v["mean_pct"]
        assert all("change_pct" in row for row in page["kpis"])
    else:
        assert "measures" not in v and not any("change_pct" in row for row in page["kpis"])
>>>>>>> 4b7e10467d24fd651109ef22d374344954786049
