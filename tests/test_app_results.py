"""The results page in words (`evolvekit/app/jobs.py`): the final check and
what to do about it, a check with more runs, the goal case by case, the
failures, and a summary to paste -- on made-up runs, without running any."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from evolvekit.app import jobs
from evolvekit.confirm import _t95, paired_summary

GOAL = {"kpi": "cost", "says": "real cost", "label": "Real cost", "direction": "lower"}
PLAN = {"workers": 3, "run_s": 20.4}


def comparison(ci, mean=2.0, cases=3, seeds=3, summary=None):
    """A comparison as a run written it before it said the chance of a gain:
    mean, interval and spread only (the spread is what the interval implies)."""
    if summary is None:
        summary = {"n": cases, "mean": mean, "ci95": ci}
        if ci is not None:
            summary["sd"] = (ci[1] - ci[0]) / 2 / _t95(cases - 1) * math.sqrt(cases)
    return {"seeds": list(range(1001, 1001 + seeds)), "instances": ["a", "b", "c"][:cases],
            "per_candidate": {"c1": {"summary": summary}}}


def words(ci, mean=2.0, what="settings", baseline="", **job):
    return jobs._final_words({"final": {"candidate": "c1", **job}}, comparison(ci, mean), GOAL, what, baseline)


def words_for(differences, what="settings", baseline="", **job):
    """The words for the real statistics of per-case differences, in %."""
    summary = paired_summary(differences)
    return jobs._final_words({"final": {"candidate": "c1", **job}}, comparison(None, cases=summary["n"], summary=summary),
                             GOAL, what, baseline)


def test_a_worst_case_that_rounds_to_nothing_is_said_as_about_the_same():
    tiny = jobs._final_words({"final": {"candidate": "c1", "decision": "use"}},
                             comparison([-0.02, 10.6], 5.3, cases=2), GOAL, "settings")
    assert tiny["line"].endswith("; at worst about the same as your starting point."), tiny["line"]
    assert "0.0 %" not in tiny["line"]


def test_the_final_check_decides_with_the_chance_and_the_worst_case():
    use = words_for([1.3, 0.6, 1.9], what="settings", baseline="PyVRP's own defaults")
    assert use["state"] == "confirmed" and use["decision"] == "use"
    assert use["chance_words"] == "about 96 %"
    assert use["line"] == ("Probably better: 1.3 % lower real cost on 3 held-back cases, a chance of about 96 %; "
                           "at worst 0.3 % worse than your starting point (PyVRP's own defaults).")
    assert use["advice"] == "Use the new settings: they are probably better on cases the search never saw."
    assert use["rule"].startswith("The app says use it when"), "a summary written before A1 states its own rule"
    assert use["chance"] == pytest.approx(0.961, abs=0.001) and use["worst_pct"] == pytest.approx(-0.35, abs=0.01)
    sure = words_for([5.0, 5.2, 4.8])
    assert sure["line"] == ("Probably better: 5.0 % lower real cost on 3 held-back cases, almost certain; "
                            "at least 4.5 % better than your starting point.")
    keep = words_for([-9.0, 11.5, -0.4])
    assert keep["state"] == "unclear" and keep["decision"] == "keep"
    assert keep["line"].startswith("Not proven on 3 held-back cases: a chance of about 54 % of a gain; at worst 24.9 % worse")
    assert keep["advice"] == "Keep today's settings for now: the gain is not proven."
    worse = words_for([-1.5, -1.0, -1.2, -0.8])
    assert worse["state"] == "worse" and worse["decision"] == "worse"
    assert worse["line"].startswith("Worse on 4 held-back cases: 1.1 % higher real cost, a chance of less than 1 % of a gain")
    assert words_for([0.4])["state"] == "single" and words_for([0.4])["decision"] == "single"
    assert words_for([3.0, 3.1, 2.9, -1.4])["decision"] == "keep", "the chance is high, the worst case beyond 1 %"
    assert jobs._chance_words(0.999) == "almost certain" and jobs._chance_words(0.02) == "about 2 %" and jobs._chance_words(0.98) == "about 98 %"
    assert jobs._chance_words(0.5) == "about 50 %" and jobs._chance_words(None) == ""
    assert jobs._chance_words(0.947) == "under 95 %", "a keep never reads like the rule's 95 %"
    assert jobs._chance_words(0.9) == "about 90 %" and jobs._chance_words(0.897) == "about 90 %"
    decided = words_for([-9.0, 11.5, -0.4], decision="use")
    assert decided["decision"] == "use" and decided["state"] == "confirmed", "the run's own decision, when it has one"


def test_the_final_check_says_what_to_do():
    unclear = words([-10.1, 11.5], 0.7)
    assert unclear["state"] == "unclear" and unclear["decision"] == "keep"
    assert unclear["line"] == ("Not proven on 3 held-back cases: a chance of about 60 % of a gain; at worst 10.1 % worse "
                               "(somewhere between 10.1 % worse and 11.5 % better).")
    assert unclear["advice"] == "Keep today's settings for now: the gain is not proven."
    confirmed = words([1.2, 5.0], 3.1)
    assert confirmed["line"] == ("Probably better: 3.1 % lower real cost on 3 held-back cases, a chance of about 99 %; "
                                 "at least 1.2 % better than your starting point.")
    assert confirmed["advice"] == "Use the new settings: they are probably better on cases the search never saw."
    worse = words([-8.0, -1.0], -4.0)
    assert worse["line"] == ("Worse on 3 held-back cases: 4.0 % higher real cost, a chance of about 2 % of a gain "
                             "(likely between 1.0 % and 8.0 % worse).")
    assert worse["advice"] == "Keep today's settings: the new settings did worse on cases the search never saw."
    single = words(None, 2.0)
    assert single["line"] == "Not proven, one held-back case: 2.0 % lower real cost.", "the decision first"
    assert single["advice"].startswith("Keep today's settings: one held-back case is too few cases to tell")
    assert words([-1.0, 2.0], 0.5, what="data changes")["advice"].startswith("Keep today's data")
    assert words([-1.0, 2.0], 0.5, baseline="PyVRP's own defaults")["advice"] == \
        "Keep today's settings (PyVRP's own defaults) for now: the gain is not proven.", "named, when it is known"
    kept = jobs._final_words({"final": {"skipped": "the starting point stayed the best: there is nothing to check"}},
                             None, GOAL, "settings")
    assert kept["advice"] == "Keep today's settings: the search found nothing better."


def test_an_open_answer_can_be_checked_again_with_twice_the_runs():
    offer = jobs._recheck({"state": "unclear"}, PLAN, comparison([-1.0, 2.0]))
    assert offer["seeds"] == 6
    assert offer["seconds"] == pytest.approx(6 * 20.4), "2 sides x 3 cases x 3 more seeds, 3 at a time"
    assert offer["label"] == "Check again with 6 runs per case instead of 3 (about 2 min)"
    budget = {**PLAN, "hours": 0.5}
    within = jobs._recheck({"state": "unclear"}, budget, comparison([-1.0, 2.0]), used_s=25 * 60)
    assert within["why"].startswith("The study then takes about 27 min of its 30 min.") and not within["over"]
    over = jobs._recheck({"state": "unclear"}, budget, comparison([-1.0, 2.0]), used_s=29 * 60)
    assert over["why"].startswith("The study then takes about 31 min: more than its 30 min.") and over["over"]
    # A check that added runs on its own is offered more from where it got to, and nothing past the 12 seeds there are.
    grown = jobs._recheck({"state": "unclear"}, PLAN, comparison([-1.0, 2.0], seeds=7))
    assert grown["seeds"] == 12 and grown["label"].startswith("Check again with 12 runs per case instead of 7")
    assert jobs._recheck({"state": "unclear"}, PLAN, comparison([-1.0, 2.0], seeds=12)) is None
    assert jobs._recheck({"state": "confirmed"}, PLAN, comparison([1.0, 2.0])) is None, "a settled answer"
    assert jobs._recheck({"state": "unclear"}, PLAN, comparison([-1.0, 2.0], seeds=12)) is None, "no seeds left"
    read_twice = {**comparison([-1.0, 2.0]), "looks": 2}
    assert jobs._recheck({"state": "unclear"}, PLAN, read_twice) is None, "after an extension: its two reads"
    assert jobs._recheck({"state": "unclear"}, PLAN, {**comparison([-1.0, 2.0]), "looks": 1}) is not None
    assert jobs._recheck({"state": "unclear"}, PLAN, comparison([-1.0, 2.0]), limited=True) is None,         "limited by its cases: the page says to hold back more cases, not to check again"
    assert "two reads" in jobs.READ_TWICE


def test_a_comparison_written_before_a1_keeps_its_rule_sentence():
    """Fix round 2: the rule the page states is the rule that decided."""
    from evolvekit.confirm import LEGACY_RULE_WORDS, RULE_WORDS, verdict_summary

    assert words_for([1.0, 1.6, 0.25], decision="use")["rule"] == LEGACY_RULE_WORDS
    summary = verdict_summary([0.01, 0.016, 0.0025], direction="minimize")
    fresh = jobs._final_words({"final": {"candidate": "c1"}}, comparison(None, cases=3, summary=summary), GOAL, "settings")
    assert fresh["rule"] == RULE_WORDS


@pytest.mark.parametrize("legacy", [True, False])
def test_the_status_says_the_rule_that_decided(tmp_path, legacy):
    """One sentence, one function: the status route's `rule` is the results' `final.rule`."""
    from evolvekit.confirm import LEGACY_RULE_WORDS, RULE_WORDS, verdict_summary
    from evolvekit.status import build_status

    root, _ = study_with_runs(tmp_path)
    run_dir = root / "runs" / "20260101-000000"
    finished_run(run_dir, summary=None if legacy else verdict_summary([0.01, 0.016, 0.0025], direction="minimize"))
    said = jobs.status(root, run_dir.name, build_status)["rule"]
    assert said == (LEGACY_RULE_WORDS if legacy else RULE_WORDS) == jobs.results(root, run_dir.name, build_status)["final"]["rule"]


@pytest.mark.parametrize(("what", "direction", "says"), [
    ("settings", "lower", "that the new settings have lower real cost than today's."),
    ("settings", "higher", "that the new settings have higher real cost than today's."),
    ("combination of settings and data changes", "lower", "that the new settings and data have lower real cost than today's."),
    ("data changes", "lower", "that the changed data has lower real cost than today's."),
    ("code change", "lower", "that the change has lower real cost than today's code."),
])
def test_the_note_at_the_rule_says_what_the_chance_is_of(what, direction, says):
    """What is counted as a gain, in the goal's own words; with several goals, or branches, the rule's measure."""
    from evolvekit.app.verdict import rule_note

    goal, lead = {**GOAL, "direction": direction}, "The chance of a gain is how likely the final check's runs make "
    assert rule_note(goal, what) == lead + "it " + says
    assert rule_note(goal, what, several=True) == lead + "a gain by the rule's measure."
    assert rule_note({"kpi": "", "says": "the goal", "direction": "lower"}, what) == lead + "a gain by the rule's measure."
    for said in (rule_note(goal, what), rule_note(goal, what, several=True)):
        assert "better" not in said and " use" not in said


@pytest.mark.parametrize("says", ["routes", "late stops", "idle time"])
def test_the_note_at_the_rule_is_english_for_a_measure_of_many(says):
    """No article before a measure's name: "a lower routes" is none."""
    from evolvekit.app.verdict import rule_note

    said = rule_note({"kpi": "n", "says": says, "direction": "lower"}, "settings")
    assert said.endswith(f"it that the new settings have lower {says} than today's.")


def test_the_note_at_the_rule_is_one_sentence_on_the_status_and_in_the_results(tmp_path):
    """And there is none where nothing decides: in the results it is beside `rule`, on the status route `null` as `rule` is."""
    from dataclasses import replace

    from evolvekit.app.verdict import rule_note
    from evolvekit.harness.study import GoalLevel, load_study, save_study
    from evolvekit.status import build_status

    root, _ = study_with_runs(tmp_path)
    run_dir = root / "runs" / "20260101-000000"
    finished_run(run_dir)

    def said():
        final = jobs.results(root, run_dir.name, build_status)["final"]
        assert ("rule" in final) == ("rule_note" in final)
        return jobs.status(root, run_dir.name, build_status)["rule_note"], final.get("rule_note")

    tour = {"kpi": "tour_length", "says": "tour length", "direction": "lower"}
    assert said() == (rule_note(tour, "settings"),) * 2 and "have lower tour length than today's." in said()[0]
    study = load_study(root)
    save_study(replace(study, goal=[*study.goal, GoalLevel(kpi="longest_leg", direction="lower")]), root)
    assert said() == (rule_note(tour, "settings", several=True),) * 2
    save_study(study, root)
    (run_dir / "bakeoff.json").write_text('{"refs": ["a", "b"]}', encoding="utf-8")
    assert said() == (rule_note(tour, "settings", several=True),) * 2, "a bake-off"
    (run_dir / "bakeoff.json").unlink()
    save_study(replace(study, test=[]), root)
    finished_run(run_dir, check=False)
    status, final = said()
    assert jobs.status(root, run_dir.name, build_status)["rule"] is status is final is None


def test_an_answer_read_twice_is_not_checked_a_third_time(tmp_path):
    """Fix round 2 (decision 13b): the app refuses a recheck of an answer read twice, as a conflict."""
    from evolvekit.app import AppError

    root, home = study_with_runs(tmp_path)
    finished_run(root / "runs" / "20260101-000000", decision="keep", looks=2)
    with pytest.raises(AppError) as refused:
        jobs.resume_final_check(home, root, "20260101-000000", seeds=6)
    assert refused.value.status == 409 and str(refused.value) == jobs.READ_TWICE


def test_a_comparison_written_before_a1_keeps_its_words():
    """Decision 13d: "under 95 %" only for a summary that carries the posterior."""
    legacy = words_for([1.0, 1.6, 0.25], decision="use")
    assert legacy["chance"] == pytest.approx(0.932, abs=0.002) and legacy["posterior"] is False
    assert legacy["chance_words"] == "about 93 %" and "a chance of about 93 %" in legacy["line"]
    assert jobs._chance_words(0.948) == "under 95 %" and jobs._chance_words(0.948, posterior=False) == "about 95 %"
    assert jobs._chance_words(0.897, posterior=False) == "under 90 %", "the old rule's own guard"
    from evolvekit.confirm import verdict_summary

    summary = verdict_summary([0.01, 0.016, 0.0025], direction="minimize")
    fresh = jobs._final_words({"final": {"candidate": "c1"}}, comparison(None, cases=3, summary=summary), GOAL, "settings")
    assert fresh["posterior"] is True and fresh["decision"] == "keep" and fresh["chance_words"] == "about 93 %"
    assert "at worst" in fresh["line"] and "its 90 % range is" in fresh["line"], \
        "at worst is the 5 % quantile; the range's ends are named as the range"


def _a1_words(gains: list[float], decision: str | None = None) -> tuple[dict, dict]:
    """The words of an A1 summary (`verdict_summary`) of per-case log gains, and the summary."""
    from evolvekit.confirm import verdict_summary

    summary = verdict_summary(gains, direction="minimize")
    job = {"candidate": "c1", **({"decision": decision} if decision else {})}
    return (jobs._final_words({"final": job}, comparison(None, cases=summary["n"], summary=summary), GOAL, "settings"),
            summary)


def test_the_pages_range_is_the_90_range_whose_low_end_is_at_least():
    """Decision 15 (persona round 1): the planner read "at least 4.5 % better" beside a bar from 4.0 %.
    The range a person sees is the 90 % range, named so, and its low end is "at least" to the digit."""
    use, summary = _a1_words([0.05, 0.08, 0.06, 0.045, 0.07])
    assert summary["range90"][0] == summary["worst"], "one number: the 5 % quantile"
    assert summary["ci95"][0] < summary["range90"][0] < summary["range90"][1] < summary["ci95"][1]
    assert use["decision"] == "use" and use["range90"] == summary["range90"] and use["worst_pct"] == summary["worst"]
    low, high = (f"{abs(v):.1f}" for v in summary["range90"])
    assert f"at least {low} % better than your starting point on average over 5 held-back cases" in use["line"]
    assert f"its 90 % range is likely between {low} % and {high} % better" in use["line"], use["line"]
    assert "95 %" not in use["line"]
    keep, summary = _a1_words([-0.09, 0.11, -0.004])
    low, high = f"{abs(summary['range90'][0]):.1f}", f"{summary['range90'][1]:.1f}"
    assert keep["decision"] == "keep"
    assert f"at worst {low} % worse; its 90 % range is somewhere between {low} % worse and {high} % better" in keep["line"]
    worse, summary = _a1_words([-0.05, -0.08, -0.06, -0.045])
    assert worse["decision"] == "worse" and "(its 90 % range is likely between" in worse["line"], worse["line"]


def test_a_use_states_its_chance_in_figures():
    """Decision 15: "almost certain" alone gives no figure; a use always says its chance in percent."""
    sure, summary = _a1_words([0.05, 0.051, 0.049, 0.05, 0.0505])
    assert summary["chance"] >= 0.995 and sure["decision"] == "use"
    assert "a chance of over 99 % (almost certain)" in sure["line"], sure["line"]
    likely, summary = _a1_words([0.05, 0.02, 0.06, -0.01, 0.04])
    assert likely["decision"] == "use" and f"a chance of {likely['chance_words']};" in likely["line"], likely["line"]
    assert likely["chance_words"].endswith(" %")


def test_a_comparison_written_before_a1_keeps_its_own_range():
    """Decision 15: a pre-A1 summary has no 90 % range; it keeps its 95 % range and its words."""
    legacy = words_for([5.0, 5.2, 4.8])
    assert legacy["posterior"] is False and legacy["range90"] is None and legacy["ci95"]
    assert legacy["line"] == ("Probably better: 5.0 % lower real cost on 3 held-back cases, almost certain; "
                              "at least 4.5 % better than your starting point.")


def test_the_goal_case_by_case_counts_only_runs_both_finished():
    runs = [
        {"configuration": "baseline", "instance": "a", "seed": 1, "ok": True, "kpis": {"cost": 100.0}},
        {"configuration": "c1", "instance": "a", "seed": 1, "ok": True, "kpis": {"cost": 90.0}},
        {"configuration": "baseline", "instance": "a", "seed": 2, "ok": True, "kpis": {"cost": 110.0}},
        {"configuration": "c1", "instance": "a", "seed": 2, "ok": False, "kpis": {}},
        {"configuration": "baseline", "instance": "b", "seed": 1, "ok": True, "kpis": {"cost": 50.0}},
        {"configuration": "c1", "instance": "b", "seed": 1, "ok": True, "kpis": {"cost": 55.0}},
    ]
    assert jobs._by_case(runs, "baseline", "c1", "cost", "lower") == [
        {"case": "a", "start": 100.0, "best": 90.0, "runs": 1, "failed": 1, "change_pct": 10.0},
        {"case": "b", "start": 50.0, "best": 55.0, "runs": 1, "failed": 0, "change_pct": -10.0},
    ]
    start, best = jobs._means(jobs._paired(runs, "baseline", "c1"))
    assert (start, best) == ({"cost": 75.0}, {"cost": 72.5}), "the unfinished pair counts on neither side"


def test_a_label_inside_a_sentence():
    assert jobs._in_sentence("Real cost") == "real cost"
    assert jobs._in_sentence("Cost as PyVRP counts it") == "cost as PyVRP counts it"
    assert jobs._in_sentence("PyVRP's objective") == "PyVRP's objective"
    assert jobs._in_sentence("KPI total") == "KPI total"


def test_runs_that_overran_are_explained_against_the_time_limit():
    (said,) = jobs._failures_in_words([{"failure": "Timeout after 60s", "count": 13, "stage": "full"}], 20.0)
    assert said["count"] == 13
    assert said["message"] == "Did not come back in time: each case gets 20 s, and a run still going at 60 s is stopped"
    assert said["todo"].startswith("Your time limit is applied")
    (refused,) = jobs._failures_in_words([{"failure": "exit code 2", "count": 2, "stage": "full"}], 20.0)
    assert refused["message"] == "Broke a rule of the study" and refused["todo"].endswith("Nothing to do.")


def test_a_summary_to_paste():
    data = {
        "study": "PyVRP: tune solver settings", "harness": "PyVRP", "run": "20260927-005503",
        "headline": "The best settings found give 2.0 % lower real cost than your starting point on the cases the search learned from.",
        "final": words([-10.1, 11.5], 0.7),
        "context": {"time_per_case_s": 20.0, "hours": 0.5},
        "cases": {"training": ["cases/a.json", "cases/b.json"], "test": ["cases/c.json"]},
        "changed": [
            {"name": "max_penalty", "label": "Highest penalty", "old_text": "100000", "new_text": "1087.78", "changed": True},
            {"name": "num_neighbours", "label": "Neighbours", "old_text": "50", "new_text": "50", "changed": False},
        ],
    }
    data["context"]["compared_with"] = "PyVRP's own defaults"
    assert jobs._summary_text(data).splitlines() == [
        "PyVRP: tune solver settings (PyVRP), run 20260927-005503",
        "Answer: Keep today's settings for now: the gain is not proven.",
        "The app says use it when the chance of a gain is at least 90 % and the worst plausible case is within 1 % of today.",
        "Set-up: 20 s per case, 30 min in total; the search learned from 2 cases and was checked on 1 held-back case."
        " Compared with PyVRP's own defaults.",
        "Search: " + data["headline"],
        "Final check: " + data["final"]["line"],
        "What changed:",
        "- Highest penalty (max_penalty): 100000 -> 1087.78",
        "Tried, and kept as they were: num_neighbours.",
    ]


def test_values_are_written_as_people_write_them():
    assert [jobs._describe_value(v) for v in (1248920.0, 100000, 2455, 0.923184, 1087.78, True, False, 0.00001234)] == \
        ["1,248,920", "100,000", "2,455", "0.923184", "1,087.78", "on", "off", "1.23e-05"]


def test_the_starting_point_is_named():
    from evolvekit.harness.manifest import load_harness
    from evolvekit.harness.study import SettingChoice, Study

    harness = load_harness(Path(__file__).resolve().parents[1] / "harnesses" / "pyvrp")
    study = Study(name="x", harness_id="pyvrp", harness_version=harness.version)
    study.settings = {"max_penalty": SettingChoice("tune")}
    assert jobs._baseline(study, harness, {"params": {"max_penalty": 100000.0}}) == "PyVRP's own defaults"
    assert jobs._baseline(study, harness, {"params": {"max_penalty": 5000.0}}) == "your starting settings"
    study.inputs = {"solver_settings": "inputs/today.json"}
    assert jobs._baseline(study, harness, {"params": {}}) == "the settings in today.json"


def test_a_data_change_is_shown_in_the_values_it_makes_and_a_rule_compares_them(tmp_path):
    import sqlite3

    from evolvekit.app import assistant
    from evolvekit.app.store import Home
    from evolvekit.harness.execute import preview
    from evolvekit.harness.manifest import load_harness
    from evolvekit.harness.study import load_study

    home = Home(tmp_path / "home")
    slug = home.create_study("demo-tour", "tune", "Weights")
    solver = Path(__file__).resolve().parents[1] / "examples" / "cli-solver" / "solver.py"
    change = {"lever": "stop_weights", "column": "weight", "mode": "scale", "low": 0.5, "high": 2.0, "start": 1.0}
    home.save_step(slug, {"application": {"path": str(solver), "version": ""},
                          "limits": {"time_per_case_s": 0.5, "retries": 1, "runs_per_case": 1},
                          "vary": {"settings": {}, "data": {"north": {**change, "where": "tag = 'north'"},
                                                            "south": {**change, "where": "tag = 'south'"}}}})
    home.use_samples(slug)
    root = home.study_root(slug)
    assert preview(root)["ok"]
    study, harness = load_study(root), load_harness(root / "harness")
    db = sqlite3.connect(root / "preview" / "tables.sqlite")
    north = sorted({r[0] for r in db.execute("SELECT weight FROM orig_stops WHERE tag = 'north'")})
    south = db.execute("SELECT MIN(weight), MAX(weight) FROM orig_stops WHERE tag = 'south'").fetchone()
    db.close()
    assert jobs._today(root, harness, study.data["north"]) == north, "the untouched values, on the smallest case"
    assert jobs._changed_values([2.0, 3.0], "scale", 1.5) == [3.0, 4.5] and jobs._changed_values([2.0], "add", 1) == [3.0]
    assert jobs._span_text([2.0, 3.0]) == "2–3" and jobs._span_text([2.5]) == "2.5"
    # The rule "keep one value above another" is SQL over the changed data, as the page writes it.
    rule = lambda a, b: {"kind": "constraint", "says": f"{a} above {b}", "sql":  # noqa: E731
                         f"SELECT (SELECT MIN(\"weight\") FROM \"stops\" WHERE tag = '{a}') > (SELECT MAX(\"weight\") FROM \"stops\" WHERE tag = '{b}')"}
    holds = min(north) > south[1]
    checked = assistant.check_card(rule("north", "south"), study, harness, root, {})
    assert checked["ok"] is holds, checked


# -- a study's runs, each with its verdict


def finished_run(run_dir: Path, *, check: bool = True, decision: str = "use", mean: float = 4.2,
                 started: str = "2026-01-01T00:00:00+00:00", held: str = "cases/town-40.json",
                 summary: dict | None = None, looks: int | None = None) -> None:
    """A finished run written by hand: a seed and a best in `runs.jsonl`, and
    -- with `check` -- a final check that found the best `mean` % better on
    one held-back case (`decision` says what the run made of it). The summary is
    one written before A1 unless `summary` is given; `looks` is written when given."""
    import json

    run_dir.mkdir(parents=True, exist_ok=True)
    final = {"candidate": "c1", "confirmed": decision == "use", "decision": decision, "seeds": 3,
             "comparison": "confirm/final/comparison.json"} if check else None
    job = {"phase": "done", "pid": 2 ** 22 + 7, "started_at": started, "finished_at": started.replace("T00:00", "T00:12"),
           "plan": {"hours": 0.2, "rounds": 2, "generations": 2}, "search": {"generations": 2, "aborted": False}}
    if final:
        job["final"] = final
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    (run_dir / "events.jsonl").write_text("{}\n", encoding="utf-8")
    seed = {"neighbours": 8, "restart_after": 2000, "accept_worse": 0.0, "init": "random"}
    best = {**seed, "restart_after": 13000, "accept_worse": 0.017}
    (run_dir / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"id": "seed", "operator": "human-seed", "score": -100.0, "params": seed, "kpis": {"tour_length": 100.0, "longest_leg": 4.0}},
        {"id": "c1", "operator": "mutate", "score": -95.8, "params": best, "kpis": {"tour_length": 95.8, "longest_leg": 4.1}},
    ]) + "\n", encoding="utf-8")
    if not check:
        return
    folder = run_dir / "confirm" / "final"
    folder.mkdir(parents=True)
    worst = mean - 1.2
    written = {
        "seeds": [1001, 1002, 1003], "instances": [held],
        "per_candidate": {"c1": {"summary": summary or {"n": 1, "mean": mean, "ci95": [worst, mean + 1.2],
                                                          "chance": 0.97, "worst": worst}}},
    }
    if looks is not None:
        written["looks"] = looks
    (folder / "comparison.json").write_text(json.dumps(written), encoding="utf-8")
    rows = []
    for seed_no in (1001, 1002, 1003):
        rows.append({"configuration": "baseline", "instance": held, "seed": seed_no, "ok": True, "kpis": {"tour_length": 50.0, "longest_leg": 3.0}})
        rows.append({"configuration": "c1", "instance": held, "seed": seed_no, "ok": True,
                     "kpis": {"tour_length": 50.0 * (1 - mean / 100), "longest_leg": 3.1}})
    (folder / "results.json").write_text(json.dumps(rows), encoding="utf-8")


def document_of(_run_dir: Path) -> dict:
    """The status document of a hand-written run: the best is `c1`, 4.2 % better on the cases learned from."""
    return {"progress": {"best": {"id": "c1"}, "improvement": {"pct": 4.2, "verdict": "better"}}}


def study_with_runs(tmp_path: Path, name: str = "Tours") -> tuple[Path, object]:
    """A demo study with the sample cases, one held back; no runs yet."""
    from evolvekit.app.store import Home

    home = Home(tmp_path / "home")
    slug = home.create_study("demo-tour", "tune", name)
    home.use_samples(slug)
    home.split(slug, 1)
    return home.study_root(slug), home


def test_every_run_of_a_study_has_its_line_and_kind(tmp_path):
    from evolvekit.harness.study import load_study

    root, _ = study_with_runs(tmp_path)
    study = load_study(root)
    assert jobs.runs(root) == [] and jobs.state_line(root, study)["kind"] == "draft"
    finished_run(root / "runs" / "20260101-000000", decision="use")
    finished_run(root / "runs" / "20260102-000000", started="2026-01-02T00:00:00+00:00", check=False)
    finished_run(root / "runs" / "20260103-000000", started="2026-01-03T00:00:00+00:00", decision="keep", mean=0.4)
    listed = jobs.runs(root)
    assert [r["id"] for r in listed] == ["20260101-000000", "20260102-000000", "20260103-000000"], "oldest first"
    assert [r["kind"] for r in listed] == ["finished"] * 3
    assert listed[0]["line"] == "finished · probably better: 4.2 % lower tour length"
    assert listed[1]["line"] == "finished · not proven on the held-back cases", "no final check: nothing proven"
    assert listed[2]["line"] == "finished · not proven on the held-back cases" and listed[2]["tone"] == "warn"
    assert all(r["phase"] == "done" and r["started_at"] and r["finished_at"] for r in listed)
    # One run's words on their own, and the card's: the latest run's.
    first = jobs.run_line(root, study, root / "runs" / "20260101-000000")
    assert {k: first[k] for k in ("kind", "run", "line")} == {
        "kind": "finished", "run": "20260101-000000", "line": "finished · probably better: 4.2 % lower tour length"}
    # ... and the facts the page draws the card from: the decision, its numbers, Pepper's phase from them.
    assert first["decision"] == "use" and first["phase"] == "done" and first["what"] == "settings"
    assert first["mean"] is not None and first["n"] >= 1
    last = jobs.run_line(root, study, root / "runs" / "20260103-000000")
    assert last["decision"] == "keep" and last["mean"] == 0.4
    assert [r["decision"] for r in listed] == ["use", "keep", "keep"]
    state = jobs.state_line(root, study)
    assert state.pop("earlier")["run"] == "20260101-000000", "persona round 3, E4: a later keep names the earlier use"
    assert state == jobs.run_line(root, study, root / "runs" / "20260103-000000")
    assert jobs.state_line(root, study)["run"] == "20260103-000000"


def test_a_running_run_says_its_round_and_a_manual_plan_no_stale_time(tmp_path, monkeypatch):
    import json
    import os
    import re

    import yaml

    from evolvekit.harness.study import load_study

    root, _ = study_with_runs(tmp_path)
    run_dir = root / "runs" / "20260101-000000"
    run_dir.mkdir(parents=True)
    now = jobs._now()  # noqa: SLF001
    job = {"phase": "search", "pid": os.getpid(), "started_at": now.isoformat(), "plan": {"hours": 1.0, "rounds": 6}}
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    (run_dir / "events.jsonl").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)

    def status(_run_dir: Path) -> dict:
        return {"health": {"generation": {"last_finished": 1}}}

    line = jobs.run_line(root, load_study(root), run_dir, status)["line"]
    assert re.fullmatch(r"running · round 2 of 6 · (60|59) min left", line), line
    # Rounds set by hand stop the search, not the hours: no "time left" from the hours.
    job["plan"] = {"hours": 1.0, "rounds": 2, "adjusted": ["generations"]}
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    assert jobs.run_line(root, load_study(root), run_dir, status)["line"] == "running · round 2 of 2"
    # ... also read from the study when the plan does not say.
    job["plan"] = {"hours": 1.0, "rounds": 2}
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    data = yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))
    data["plan"] = {"auto": False, "children": 2, "generations": 2}
    (root / "study.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    assert jobs.run_line(root, load_study(root), run_dir, status)["line"] == "running · round 2 of 2"


def test_a_run_with_no_round_yet_says_it_is_starting_round_1(tmp_path, monkeypatch):
    import json
    import os

    from evolvekit.harness.study import load_study

    root, _ = study_with_runs(tmp_path)
    run_dir = root / "runs" / "20260101-000000"
    run_dir.mkdir(parents=True)
    job = {"phase": "search", "pid": os.getpid(), "started_at": jobs._now().isoformat(),  # noqa: SLF001
           "plan": {"hours": 1.0, "rounds": 2, "adjusted": ["generations"]}}
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)
    study = load_study(root)
    assert jobs.run_line(root, study, run_dir, lambda _d: {})["line"] == "running · starting round 1 of 2"
    assert jobs.state_line(root, study, lambda _d: {})["line"] == "running · starting round 1 of 2"
    job["plan"] = {"hours": 1.0, "adjusted": ["generations"]}
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    assert jobs.run_line(root, study, run_dir, lambda _d: {})["line"].startswith("running · starting")
    assert "round" not in jobs.run_line(root, study, run_dir, lambda _d: {})["line"], "no plan: no round number"


def test_a_running_run_says_how_far_it_got_only_when_asked(tmp_path, monkeypatch):
    import json
    import os

    from evolvekit.harness.study import load_study

    root, _ = study_with_runs(tmp_path)
    run_dir = root / "runs" / "20260101-000000"
    run_dir.mkdir(parents=True)
    now = jobs._now()  # noqa: SLF001
    (run_dir / "job.json").write_text(json.dumps({"phase": "search", "pid": os.getpid(), "started_at": now.isoformat(),
                                                   "plan": {"hours": 1.0}}), encoding="utf-8")
    (run_dir / "events.jsonl").write_text("{}\n", encoding="utf-8")
    # The best so far is read from the rows of the finished combinations (`verdict.best_so_far`): 4.2 % here.
    (run_dir / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"id": "seed", "operator": "human-seed", "score": -100.0, "kpis": {"tour_length": 100.0}},
        {"id": "c1", "operator": "mutate", "score": -95.8, "kpis": {"tour_length": 95.8}}]) + "\n", encoding="utf-8")
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)
    study = load_study(root)
    plain = jobs.run_line(root, study, run_dir)
    assert plain["kind"] == "running" and plain["line"].startswith("running · ") and "so far" not in plain["line"]
    told = jobs.run_line(root, study, run_dir, document_of)
    # Nothing says "better" before the final check: the measure's direction, and that it is not checked.
    assert told["line"].endswith(" · 4.2 % lower tour length so far, not checked yet")
    assert "better" not in told["line"]
    assert jobs.runs(root)[0]["line"] == plain["line"], "the list does not read the status document"


def test_the_runs_route_says_each_runs_state_now(tmp_path):
    """Persona round 1, F4: the Study page kept "Past runs (1)" and a finished run as "running · 10 min
    left" until the engineer went Home and back. `GET /api/studies/<slug>/runs` is what the page asks
    while it is open: every run as it is now, the newest named, with no status document read."""
    import json

    from evolvekit.app.server import AppServer
    from test_app_server import call

    root, home = study_with_runs(tmp_path)
    finished_run(root / "runs" / "20260101-000000")
    server = AppServer(home.root, port=0)
    server.start()
    try:
        status, body = call(server, "GET", f"/api/studies/{root.name}/runs")
        assert status == 200 and body["latest"] == "20260101-000000"
        assert [(r["id"], r["kind"]) for r in body["runs"]] == [("20260101-000000", "finished")]
        # A bake-off started from the terminal: a new run, waiting for its turn.
        newer = root / "runs" / "20260102-000000"
        newer.mkdir(parents=True)
        (newer / "job.json").write_text(json.dumps({"phase": "queued", "started_at": "2026-01-02T00:00:00+00:00"}),
                                        encoding="utf-8")
        status, body = call(server, "GET", f"/api/studies/{root.name}/runs")
        assert body["latest"] == "20260102-000000" and [r["kind"] for r in body["runs"]] == ["finished", "queued"]
        # ...and once it ended, its line is the finished one.
        finished_run(newer, started="2026-01-02T00:00:00+00:00", decision="keep", mean=0.4)
        status, body = call(server, "GET", f"/api/studies/{root.name}/runs")
        assert body["runs"][-1]["kind"] == "finished" and body["runs"][-1]["line"] == "finished · not proven on the held-back cases"
        assert call(server, "GET", "/api/studies/nope/runs")[0] == 404
    finally:
        server.stop()


GATE_PLAN = {"hours": 0.167, "rounds": 11, "combinations": 132, "max_hours": 0.14845444444444447, "search_s": 534.436}
"""Persona round 2's plan: 11 rounds in ten minutes; its first round took 227.7 s."""


def _live_search(tmp_path: Path, monkeypatch, plan: dict | None = None) -> tuple[Path, Path]:
    import json
    import os

    root, _ = study_with_runs(tmp_path)
    run_dir = root / "runs" / "20260101-000000"
    run_dir.mkdir(parents=True)
    job = {"phase": "search", "pid": os.getpid(), "started_at": jobs._now().isoformat(),  # noqa: SLF001
           "plan": dict(GATE_PLAN if plan is None else plan)}
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    (run_dir / "events.jsonl").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)
    return root, run_dir


def _rounds_done(*ends: float):
    """A status document after len(ends) - 1 rounds: `ends` are the active seconds when each ended, the
    starting point's first (`progress.series`' `elapsed_s`)."""
    def document(_run_dir: Path) -> dict:
        return {"health": {"generation": {"last_finished": len(ends) - 1}},
                "progress": {"series": [{"generation": g, "elapsed_s": end} for g, end in enumerate(ends)]}}
    return document


def test_after_its_first_round_a_live_search_says_how_many_planned_rounds_its_pace_buys(tmp_path, monkeypatch, capsys):
    """Persona round 2, D1: "about 11 rounds" were planned and 2 ran; after round 1 (227.7 s) the run can
    tell: 534.4 s of search, 232.8 s used, a round takes 227.7 s -> one more round, so 2 of the 11."""
    from evolvekit import cli
    from evolvekit.harness.study import load_study

    root, run_dir = _live_search(tmp_path, monkeypatch)
    said = "At this pace the time buys about 2 of the 11 planned rounds."
    after_one = _rounds_done(5.077, 232.789)
    pace = jobs.status(root, run_dir.name, after_one)["pace"]
    assert pace == {"rounds": 2, "planned": 11, "line": said}
    card = jobs.run_line(root, load_study(root), run_dir, after_one)
    assert card["pace"] == pace and said not in card["line"]
    monkeypatch.setattr(cli, "build_status", after_one)
    capsys.readouterr()
    assert cli.main(["study", "status", root.name, "--home", str(root.parents[1])]) == 0
    assert said in capsys.readouterr().out.splitlines()[1:], "study status says it under the card's line"
    # Before the first round ends there is no pace to go by; a pace that buys the plan says nothing.
    assert jobs.status(root, run_dir.name, _rounds_done(5.077))["pace"] is None
    assert jobs.status(root, run_dir.name, _rounds_done(5.0, 50.0))["pace"] is None
    # The longest of the last two rounds sets the pace, as the search's own time limit does.
    assert jobs.status(root, run_dir.name, _rounds_done(5.0, 50.0, 250.0))["pace"]["rounds"] == 3


def test_the_pace_reads_rounds_left_from_job_json():
    """A4.1: the run re-plans after every round and writes `plan.rounds_left`;
    the pace says that number (one source), not its own reading of the series."""
    job = {"phase": "search"}
    series = [{"generation": 0, "elapsed_s": 5.0}, {"generation": 1, "elapsed_s": 50.0},
              {"generation": 2, "elapsed_s": 95.0}]
    plan = {"rounds": 11, "rounds_done": 2, "rounds_left": 3, "max_hours": 1}
    assert jobs.pace(series, plan, job) == {
        "rounds": 5, "planned": 11, "line": "At this pace the time buys about 5 of the 11 planned rounds."}
    assert jobs.pace(series, {**plan, "rounds_left": 9}, job) is None, "the plan's rounds will run"
    legacy = {"rounds": 11, "max_hours": 1}  # a run from before A4: the series estimate stays
    assert jobs.pace(series, legacy, job) is None  # 2 + floor(3505 / 45) rounds buy the plan
    assert jobs.pace(series, {**legacy, "max_hours": 0.05}, job)["rounds"] == 3  # 2 + floor(85 / 45)
    assert jobs.pace(series, {**plan, "adjusted": ["rounds"]}, job) is None, "rounds set by hand stop it"


def test_a_search_without_a_time_plan_or_set_by_hand_has_no_pace(tmp_path, monkeypatch):
    root, run_dir = _live_search(tmp_path, monkeypatch, plan={**GATE_PLAN, "adjusted": ["rounds"]})
    assert jobs.status(root, run_dir.name, _rounds_done(5.077, 232.789))["pace"] is None


THIN_ONE = "With 1 held-back case a 'use' is unlikely: the worst case stays wide. Hold back more cases for a firmer answer."


def test_the_thin_final_check_note_is_in_the_study_the_plan_and_the_status(tmp_path, monkeypatch):
    """Persona round 2, D2: the study's document, its plan and a run's status carry `notes` (one held
    back here), so the app can say it on Review and start and on the Study page before and during the run."""
    from evolvekit.app.server import AppServer
    from test_app_server import call

    root, run_dir = _live_search(tmp_path, monkeypatch)
    assert jobs.status(root, run_dir.name, _rounds_done(5.077))["notes"] == [THIN_ONE]
    server = AppServer(root.parents[1], port=0)
    server.start()
    try:
        status, body = call(server, "GET", f"/api/studies/{root.name}")
        assert status == 200 and body["notes"] == [THIN_ONE]
        status, body = call(server, "GET", f"/api/studies/{root.name}/plan")
        assert status == 200 and body["notes"] == [THIN_ONE] and body["summary"].endswith(THIN_ONE)
    finally:
        server.stop()


def test_the_runs_route_reads_a_finished_runs_check_once(tmp_path, monkeypatch):
    """I1: the open Study page asks for the runs every 5 s. A finished run's line is read from its final
    check once, then kept while its job and its check's files stay as they are: a second call reads
    neither comparison.json nor results.json. A rewritten check is read again."""
    import json
    import os

    root, _ = study_with_runs(tmp_path)
    run_dir = root / "runs" / "20260101-000000"
    finished_run(run_dir, decision="keep", mean=0.4)
    first = jobs.runs(root)
    read: list[str] = []
    real_read, real_list = jobs._read, jobs._read_list  # noqa: SLF001

    def spy_read(path):
        read.append(Path(path).name)
        return real_read(path)

    def spy_list(path):
        read.append(Path(path).name)
        return real_list(path)

    monkeypatch.setattr(jobs, "_read", spy_read)
    monkeypatch.setattr(jobs, "_read_list", spy_list)
    assert jobs.runs(root) == first
    assert not {"comparison.json", "results.json"} & set(read), read
    path = run_dir / "confirm" / "final" / "comparison.json"
    comparison = json.loads(path.read_text(encoding="utf-8"))
    comparison["per_candidate"]["c1"]["identical"] = True
    path.write_text(json.dumps(comparison), encoding="utf-8")
    stamp = path.stat().st_mtime_ns + 10_000_000
    os.utime(path, ns=(stamp, stamp))
    assert jobs.runs(root)[0]["line"] == "finished · no difference in any run", "a check written again is read again"
    assert "comparison.json" in read


def test_the_runs_route_says_how_often_to_ask(tmp_path, monkeypatch):
    """I1: the runs route's `poll_s` is the page's interval: 5 s while a run is live (it notices the end
    within one), 10 s when none is (it notices a run started from the terminal)."""
    from types import SimpleNamespace

    from evolvekit.app import api
    from evolvekit.app.store import Home

    def asked(root: Path) -> dict:
        return api.runs_of(SimpleNamespace(home=Home(root.parents[1]), params={"slug": root.name}))

    done, _ = study_with_runs(tmp_path / "done")
    finished_run(done / "runs" / "20260101-000000")
    assert asked(done)["poll_s"] == 10
    live, _ = _live_search(tmp_path / "live", monkeypatch)
    assert asked(live)["poll_s"] == 5


def test_while_the_ai_writes_a_rounds_changes_the_status_says_how_many(tmp_path, monkeypatch):
    """Persona round 2 (for D4): round 1 sat at "Getting ready: preparing the runs." for 3.5 minutes while
    the AI wrote 12 changes. The run's events say how many are written (`candidate_bred` since the round's
    `generation_started`, of its `children_planned`); the status says so until the round's runs start."""
    import json

    root, run_dir = _live_search(tmp_path, monkeypatch)
    events = [{"type": "run_started"}, {"type": "generation_started", "generation": 0, "children_planned": 0},
              {"type": "stage_started", "stage": "full"}, {"type": "generation_finished", "generation": 0},
              {"type": "generation_started", "generation": 1, "children_planned": 12}]
    events += [{"type": "candidate_bred", "generation": 1, "ok": n != 3} for n in range(7)]
    (run_dir / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    status = jobs.status(root, run_dir.name, _rounds_done(5.077))
    assert status["writing"] == {"done": 7, "planned": 12} and status["now"] == "Writing changes: 7 of 12."
    with (run_dir / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "stage_started", "stage": "full"}) + "\n")
    assert jobs.status(root, run_dir.name, _rounds_done(5.077))["writing"] is None, "the round's runs started"


def test_a_study_without_ai_never_says_it_writes_changes(tmp_path, monkeypatch):
    """Persona p5, J6: "Writing changes: 12 of 12." on a study with AI off -- its children are drawn by the
    operators that call no model, in an instant."""
    import json

    root, run_dir = _live_search(tmp_path, monkeypatch)
    events = [{"type": "run_started"}, {"type": "generation_started", "generation": 0, "children_planned": 0},
              {"type": "stage_started", "stage": "full"}, {"type": "generation_finished", "generation": 0},
              {"type": "generation_started", "generation": 1, "children_planned": 12}]
    events += [{"type": "candidate_bred", "generation": 1, "ok": True, "operator": "param_local"} for _ in range(12)]
    (run_dir / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    status = jobs.status(root, run_dir.name, _rounds_done(5.077))
    assert status["writing"] is None and not status["now"].startswith("Writing changes")
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    assert jobs.writing(run_dir, {**job, "plan": {**(job.get("plan") or {}), "ai_change_s": 0.0}}) is None
    with (run_dir / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "candidate_bred", "generation": 1, "ok": True, "operator": "diff"}) + "\n")
    assert jobs.writing(run_dir, {**job, "plan": {"ai_change_s": 10.0}}) == {"done": 12, "planned": 12}


def test_a_continuations_card_says_how_much_more_time_it_was_given(tmp_path, monkeypatch):
    import json

    from evolvekit.harness.study import load_study

    root, run_dir = _live_search(tmp_path, monkeypatch)
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    moment = "2026-11-09T02:06:46+00:00"
    (run_dir / "job.json").write_text(json.dumps({**job, "resumed_at": moment, "continued_at": moment,
                                                  "hours_added": 0.167}), encoding="utf-8")
    card = jobs.run_line(root, load_study(root), run_dir)
    assert card["continued"] and card["added_h"] == 0.167 and card["restarted"] is False
    (run_dir / "job.json").write_text(json.dumps({**job, "resumed_at": moment}), encoding="utf-8")
    card = jobs.run_line(root, load_study(root), run_dir)
    assert card["continued"] and card["added_h"] is None and card["restarted"] is True


# -- what the Study page's plan found missing (stage 3a)


def _answered(tmp_path: Path, decision: str = "keep"):
    from test_verdict import _searched

    return _searched(tmp_path, decision)


def _best_of_it(_run_dir: Path) -> dict:
    return {"progress": {"best": {"id": "g001-c0003"}}}


def test_the_results_say_which_measure_the_answer_is_read_on(tmp_path):
    from evolvekit.app.verdict import build_verdict

    root, run = _answered(tmp_path)
    page, document = jobs.results(root, run, _best_of_it), build_verdict(root, run)
    assert page["measure"] == document["measure"] == {"kpi": "tour_length", "label": "Tour length", "unit": "km", "direction": "lower"}
    assert "numbers_from" not in page and "numbers_from" not in document, "only with goals in order of importance"


def test_the_results_held_back_rows_say_their_outcome(tmp_path):
    from evolvekit.app.verdict import build_verdict

    root, run = _answered(tmp_path)
    page, document = jobs.results(root, run, _best_of_it), build_verdict(root, run)
    assert [(r["case"], r["outcome"]) for r in page["by_case"]["held"]] == [(r["name"], r["outcome"]) for r in document["by_case"]]
    assert sorted(r["outcome"] for r in page["by_case"]["held"]) == ["better", "same"]
    assert all("outcome" not in r for r in page["by_case"]["learned"])


def test_while_a_run_goes_again_its_old_answers_rows_say_no_outcome(tmp_path, monkeypatch):
    import json

    root, run = _answered(tmp_path, "use")
    path = root / "runs" / run / "job.json"
    job = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**job, "phase": "check"}), encoding="utf-8")
    monkeypatch.setattr(jobs, "run_alive", lambda *a, **k: True)
    page = jobs.results(root, run, _best_of_it)
    assert page["by_case"]["held"] and all("outcome" not in r for r in page["by_case"]["held"])
    assert not any("change_pct" in row for row in page["kpis"])


def test_the_guardrails_are_rules_in_the_tables_words(tmp_path):
    from evolvekit.app import combinations

    root, run = _answered(tmp_path)
    page = jobs.results(root, run, _best_of_it)
    assert page["rules"] == ["neighbours at most 20", "Longest leg at most 5 km"]
    why = next(r["why"] for r in combinations.document(root, run)["rows"] if r["n"] == 7)
    assert why == f"Broke a rule: {page['rules'][1]}.", "one function"
    assert "Rules a combination had to keep: neighbours at most 20; Longest leg at most 5 km.\n" in page["summary_text"]
    report = jobs.report_html(page)
    assert "<h2>Rules a combination had to keep</h2>" in report and "<li>Longest leg at most 5 km</li>" in report


def test_a_study_without_rules_has_none(tmp_path):
    root, _ = study_with_runs(tmp_path)
    finished_run(root / "runs" / "20260101-000000")
    page = jobs.results(root, "20260101-000000", document_of)
    assert page["rules"] == [] and "Rules" not in page["summary_text"]


def test_the_set_up_is_the_runs_own_never_todays(tmp_path):
    """The study was pointed at another application and other cases after the run, and its harness is a newer one."""
    from dataclasses import replace

    from evolvekit.harness.manifest import load_harness
    from evolvekit.harness.study import load_study, save_study

    root, run = _answered(tmp_path)
    copy = root / "runs" / run
    study, harness = load_study(copy), load_harness(root / "harness")
    save_study(replace(study, application_path="C:\\Program Files\\Solver\\solver.py", application_version="2.1"), copy)
    cases = {"training": list(study.training), "test": list(study.test)}
    save_study(replace(load_study(root), application_path="D:/other.py", application_version="9", training=[], test=[]), root)
    context = jobs.results(root, run, _best_of_it)["context"]
    assert context["application"] == {"name": harness.application.label, "version": "2.1"}
    assert context["harness"] == {"title": "Demo tour", "version": harness.version} and context["cases"] == cases
    manifest = root / "harness" / "harness.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(f"version: {harness.version}", "version: 9.9.9")
                        .replace("title: Demo tour", "title: Renamed"), encoding="utf-8")
    context = jobs.results(root, run, _best_of_it)["context"]
    assert context["harness"] == {"title": "demo-tour", "version": harness.version}, "another version's words are not its own"
    assert context["application"] == {"name": "solver.py", "version": "2.1"}


def test_a_set_up_the_run_did_not_record_is_null(tmp_path):
    from dataclasses import replace

    from evolvekit.harness.study import load_study, save_study

    root, _ = study_with_runs(tmp_path)
    save_study(replace(load_study(root), application_path="D:/solver.py", application_version="9"), root)
    copy = root / "runs" / "20260101-000000"
    finished_run(copy)  # from before a run kept its own study.yaml

    def context() -> dict:
        return jobs.results(root, copy.name, document_of)["context"]

    assert [context()[key] for key in ("application", "harness", "cases")] == [None] * 3
    save_study(replace(load_study(root), application_path="", application_version=""), copy)
    assert context()["application"] is None and context()["harness"]["title"] == "Demo tour"
    save_study(replace(load_study(root), application_path="D:/solver.py", application_version=""), copy)
    assert context()["application"]["version"] is None and context()["application"]["name"]
