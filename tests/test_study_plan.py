"""The automatic plan (`evolvekit/harness/plan.py`), against hand-computed cases."""

from __future__ import annotations

import math
import random
from datetime import datetime

import pytest
from _strength import reps

from evolvekit.harness.plan import Plan, make_plan, plan_notes


def _plan(**kwargs):
    defaults = dict(training=5, test=3, runs_per_case=1, time_limit_s=20, overhead_s=1, hours=2, workers=3,
                    pin_cpus=[2, 4, 6])
    return make_plan(**{**defaults, **kwargs})


def test_without_screening_every_combination_runs_on_every_case():
    plan = _plan()
    # T = 21; one check seed costs ceil(2*3/3) * 21 = 42 and 15 % of 2 h (1080 s)
    # pays for 25: capped at k = 12. C = ceil(2*3*12/3) * 21 = 504; S = 0.95 *
    # 7200 - 504 = 6336; B = ceil(5/3) * 21 = 42; R(12) = ceil(12*5/3) * 21 = 420
    # -> 14.99 rounds.
    assert (plan.run_s, plan.final_check_s, plan.search_s, plan.seed_round_s) == (21, 504, 6336, 42)
    assert (plan.children, plan.round_s, plan.rounds) == (12, 420, 14)
    assert plan.generations == 15 + 2 and not plan.screening
    assert plan.max_hours == pytest.approx(6336 / 3600)
    assert (plan.workers, plan.pin_cpus, plan.check_seeds) == (3, (2, 4, 6), 12)


def test_with_six_cases_or_more_a_screen_comes_first():
    plan = _plan(training=9)
    # q = min(4, ceil(9/3)) = 3 at a quarter of the limit (5 s + 1 s);
    # R(12) = ceil(12*3/3) * 6 + ceil(2*9/3) * 21 = 72 + 126 = 198.
    assert plan.screening and (plan.screen_cases, plan.screen_time_limit_s, plan.screen_run_s) == (3, 5.0, 6.0)
    assert (plan.children, plan.round_s) == (12, 198)
    assert plan.seed_round_s == 63 and plan.rounds == int((6336 - 63) / 198)


@pytest.mark.parametrize("kwargs", [dict(training=5), dict(training=9, time_limit_s=8), dict(training=9, accepts_time_limit=False)])
def test_no_screen_without_six_cases_and_a_ten_second_limit_the_application_keeps(kwargs):
    assert not _plan(**kwargs).screening


def test_fewer_combinations_when_twelve_would_leave_fewer_than_six_rounds():
    plan = _plan(hours=0.5)
    # 15 % of half an hour (270 s) pays for 6 check seeds at 42 s: C = ceil(36/3)
    # * 21 = 252, S = 1710 - 252 = 1458, B = 42: c = 12 gives (1458-42)/420 = 3.4
    # rounds, c = 6 (ceil(30/3)*21 = 210) gives 6.7 -- the largest with at least 6.
    assert (plan.check_seeds, plan.children, plan.rounds) == (6, 6, 6)


def test_three_rounds_are_accepted_when_six_are_out_of_reach():
    plan = _plan(hours=0.35)
    # S = 1197 - 126 = 1071; c = 4: ceil(20/3)*21 = 147 -> 7.0 rounds... c = 12: 2.4
    assert plan.rounds >= 3 and not plan.blocked


def test_two_check_seeds_when_three_do_not_fit():
    plan = _plan(training=3, test=6, time_limit_s=60, overhead_s=0, hours=0.5)
    # k = 3: C = ceil(36/3)*60 = 720, S = 990, B = 60, R(4) = 240 -> 3.9 rounds: fits (3+).
    assert plan.check_seeds == 3
    tight = _plan(training=3, test=6, time_limit_s=60, overhead_s=0, hours=0.42)
    # k = 3: C = 720, S = 1436.4 - 720 = 716.4 -> (716.4-60)/240 = 2.7 < 3;
    # k = 2: C = 480, S = 956.4 -> 3.7 rounds.
    assert tight.check_seeds == 2 and not tight.blocked and tight.rounds == 3


def test_a_plan_with_fewer_than_three_rounds_is_blocked_with_three_ways_out():
    plan = _plan(training=10, time_limit_s=120, hours=1)
    # T = 121, C = 726 (k = 2: 484), B = 484, R(4) = 6 * 31 + 7 * 121 = 1033: 2.1 (2.4) rounds.
    assert plan.blocked.startswith("With these choices the search gets fewer than 3 rounds")
    assert plan.ways_out[0] == "Let the search learn from at most 7 cases."
    assert plan.ways_out[1].startswith("Give each case at most ") and plan.ways_out[2].startswith("Allow at least ")
    assert len(plan.ways_out) == 3 and plan.summary() == plan.blocked


def test_a_blocked_plans_time_fixes_are_buttons_with_their_values():
    # Persona p5, J4: "Give each case at most 19 s" was text to retype under Time; now it is a button that sets
    # the value, and the reason sentence is said once (`blocked_reason`, the ways after it).
    plan = _plan(training=10, time_limit_s=20, hours=0.1)
    assert plan.blocked
    fixes = {fix["kind"]: fix for fix in plan.way_fixes}
    seconds = fixes["time_per_case"]["seconds"]
    assert f"Give each case at most {seconds:g} s." in plan.ways_out
    assert fixes["time_per_case"]["label"] == f"Give each case {seconds:g} s"
    minutes = round(fixes["hours"]["hours"] * 60)
    assert plan.ways_out[-1] == f"Allow at least {minutes} minutes in total."
    assert fixes["hours"]["label"] == f"Allow {minutes} minutes"
    assert not _plan(training=10, time_limit_s=20, hours=fixes["hours"]["hours"]).blocked, "the button's value works"
    data = plan.to_json()
    assert data["blocked_reason"] == "With these choices the search gets fewer than 3 rounds, too few to learn anything."
    assert data["way_fixes"] == [dict(f) for f in plan.way_fixes]
    assert not any(fix["label"].startswith("Let the search") for fix in data["way_fixes"]), "which cases is a choice"
    assert _plan().to_json()["blocked_reason"] == "" and _plan().way_fixes == ()


def test_the_last_way_out_is_said_in_minutes_below_an_hour_and_a_half():
    short = _plan(training=10, time_limit_s=20, hours=0.1)
    assert short.blocked and short.ways_out[-1].endswith("minutes in total.")
    assert _plan(training=10, time_limit_s=120, hours=1).ways_out[-1].endswith("hours in total.")


def test_an_expert_who_sets_the_rounds_is_not_blocked():
    blocked = _plan(training=10, time_limit_s=120, hours=1)
    assert blocked.blocked
    decided = _plan(training=10, time_limit_s=120, hours=1, overrides={"children": 2, "generations": 2})
    assert not decided.blocked and decided.ways_out == () and decided.generations == 2


def test_when_the_final_check_alone_is_too_long_the_way_out_is_fewer_test_cases():
    plan = _plan(training=2, test=10, time_limit_s=60, hours=0.5)
    # Two workers; the final check alone is ceil(60/2) x 61 s = 30.5 min, more
    # than the half hour: no number of training cases can help. With 5 test
    # cases it is 15 x 61 s, which leaves (795 - 61) / 244 = 3.0 rounds.
    assert plan.blocked and plan.ways_out[0] == "Hold back at most 5 cases for the final check."
    assert not any(way.startswith("Use at most ") for way in plan.ways_out)


def test_only_ways_out_that_work_are_offered():
    plan = _plan(training=10, time_limit_s=600, hours=1)
    # Ten 10-minute cases do not fit an hour whatever the sets: only a shorter
    # time per case or more hours help.
    assert [way.split(" at ")[0] for way in plan.ways_out] == ["Give each case", "Allow"]


def test_the_plan_in_words():
    plan = _plan()
    text = plan.summary(datetime(2026, 9, 26, 15, 40))
    assert text == (
        "about 14 rounds, about 168 combinations tried, a final check on 3 held-back cases with 12 runs each "
        "(≈ 8 min); done around 17:40."
    )
    assert "no final check" in _plan(test=0).summary(datetime(2026, 9, 26, 15, 40))


def test_an_expert_can_adjust_the_numbers():
    plan = _plan(overrides={"children": 5, "generations": 9, "workers": 2})
    assert (plan.children, plan.generations, plan.workers, plan.pin_cpus) == (5, 9, 2, (2, 4))
    assert set(plan.adjusted) == {"children", "generations", "workers"}


def test_workers_never_exceed_the_runs():
    plan = _plan(training=2, workers=7, pin_cpus=[1, 2, 3, 4, 5, 6, 7])
    assert plan.workers == 2 and plan.pin_cpus == (1, 2)


def test_resource_overrides_are_used_before_estimating_the_budget():
    actual = _plan(overrides={"workers": 1, "pin_cpus": []})
    expected = _plan(workers=1, pin_cpus=[])
    assert actual.workers == 1 and actual.pin_cpus == ()
    assert actual.final_check_s == expected.final_check_s
    assert actual.round_s == expected.round_s
    assert actual.search_s == expected.search_s
    assert actual.rounds == expected.rounds


@pytest.mark.parametrize("auto", [True, False])
def test_study_resource_overrides_apply_to_auto_and_manual_plans(tmp_path, auto):
    from evolvekit.harness.execute import plan_for
    from evolvekit.harness.manifest import load_harness
    from evolvekit.harness.study import study_from_template
    from harness_toy import write_toy_harness

    harness = load_harness(write_toy_harness(tmp_path / "toy"))
    study = study_from_template(harness, "tune", "Resources")
    study.training = ["a.json", "b.json", "c.json"]
    study.test = ["held.json"]
    study.plan = {"auto": auto, "workers": 1, "pin_cpus": [], "children": 2}
    actual = plan_for(study, harness, {"wall_s": 5}, operators={})
    expected = make_plan(training=3, test=1, runs_per_case=study.limits.runs_per_case,
                         time_limit_s=study.limits.time_per_case_s, hours=study.budget.hours,
                         measured_s=5, workers=1, pin_cpus=[],
                         overrides={} if auto else {"children": 2})
    assert actual.workers == 1 and actual.pin_cpus == ()
    assert (actual.round_s, actual.final_check_s, actual.rounds) == (expected.round_s, expected.final_check_s, expected.rounds)
    if not auto:
        assert actual.children == 2


@pytest.mark.parametrize("pins", [None, "2", [True], [-1], [1, 1]])
def test_invalid_cpu_pinning_is_not_silently_ignored(pins):
    with pytest.raises(ValueError, match="plan.pin_cpus"):
        _plan(overrides={"pin_cpus": pins})


def test_an_application_that_does_not_stop_itself_is_planned_on_what_it_took():
    plan = _plan(accepts_time_limit=False, measured_s=12, time_limit_s=60)
    assert plan.run_s == 12
    assert _plan(accepts_time_limit=False, measured_s=90, time_limit_s=60).run_s == 60


def test_a_long_study_gives_its_check_more_runs_per_case():
    plan = make_plan(training=5, test=3, runs_per_case=1, time_limit_s=20, hours=2.0, workers=4)
    # One check seed costs ceil(2*3/4) * 20 = 40 s; 15 % of two hours is 1080 s:
    # 27 would fit, the twelve seeds there are cap it. C = ceil(72/4) * 20 = 360,
    # S = 6840 - 360 = 6480, B = 40, R(12) = 300 -> 21.5 rounds.
    assert plan.check_seeds == 12 and plan.rounds >= 6
    assert "with 12 runs each" in plan.summary()


def test_a_short_study_gives_its_check_fewer_runs_per_case_never_below_three():
    half_hour = make_plan(training=5, test=3, runs_per_case=1, time_limit_s=20, hours=0.5, workers=4)
    # 15 % of half an hour is 270 s: floor(270 / 40) = 6 seeds. C = ceil(36/4) * 20
    # = 180, S = 1710 - 180 = 1530, B = 40; c = 9 (ceil(45/4) * 20 = 240) gives
    # 6.2 rounds, the first with at least 6, so six seeds stand.
    assert half_hour.check_seeds == 6 and half_hour.rounds >= 6 and not half_hour.blocked
    quarter_hour = make_plan(training=5, test=3, runs_per_case=1, time_limit_s=20, hours=0.25, workers=4)
    # 135 s buys 3 seeds (3.4): the floor of three; C = 100, S = 755, c = 4 -> 7.1 rounds.
    assert quarter_hour.check_seeds == 3 and quarter_hour.rounds >= 6


GATE = dict(training=5, test=2, runs_per_case=1, time_limit_s=2, overhead_s=0.294, hours=0.167, workers=3,
            pin_cpus=[2, 4, 6])
"""Persona round 2's code study: 5 cases learned from, 2 held back, 2 s a case, ten minutes."""


def test_the_plan_of_a_study_with_ai_counts_the_time_of_each_ai_change():
    """Persona round 2, D1: the plan promised about 11 rounds and 132 combinations; 2 rounds and 25 ran,
    because each AI change took time the plan ignored (agent_patch about 19 s, diff about 8 s)."""
    from evolvekit.harness.compile import OPERATORS_CODE, OPERATORS_CODE_AGENT, OPERATORS_WITH_AI
    from evolvekit.harness.plan import AGENT_CHANGE_S, AI_CHANGE_S, ai_seconds

    assert (AI_CHANGE_S, AGENT_CHANGE_S) == (10.0, 30.0)
    assert ai_seconds(OPERATORS_CODE_AGENT) == (20.0, 20.0)  # half agent_patch, half diff: 20 s a child
    assert ai_seconds(OPERATORS_CODE) == (10.0, 10.0)
    assert ai_seconds(OPERATORS_WITH_AI) == pytest.approx((3.0, 10.0))  # 3 in 10 children ask the AI
    assert ai_seconds({"param_lhs": 1.0}) == (0.0, 0.0) and ai_seconds(None) == (0.0, 0.0)

    before = make_plan(**GATE)
    assert (before.children, before.rounds, before.ai_change_s) == (12, 11, 0.0), "without AI: today's plan"
    plan = make_plan(**GATE, operators=OPERATORS_CODE_AGENT)
    # T = 2.294; with 20 s of AI a child, R(c) = ceil(5c/3) * T + 20c. No c reaches 6 rounds at any number of
    # check seeds (k = 3: C = 4T, S = 571.14 - 9.18 = 561.96, B = 2T, R(4) = 7T + 80 = 96.06 -> 5.8), so 3 rounds
    # with k = 3: c = 7 gives R = 12T + 140 = 167.53 -> 3.3; c = 8 gives 14T + 160 = 192.12 -> 2.9.
    assert (plan.check_seeds, plan.children, plan.rounds, plan.combinations) == (3, 7, 3, 21)
    assert plan.round_s == pytest.approx(12 * 2.294 + 140) and plan.ai_change_s == 20.0
    assert plan.to_json()["ai_change_s"] == 20.0
    settings = make_plan(**GATE, operators=OPERATORS_WITH_AI)  # a settings study with AI: 3 s a child
    assert settings.round_s == pytest.approx(math.ceil(settings.children * 5 / 3) * 2.294 + 3.0 * settings.children)
    assert settings.ai_change_s == 10.0


def test_the_plan_line_names_the_ai_assumption():
    from evolvekit.harness.compile import OPERATORS_CODE_AGENT

    plan = make_plan(**GATE, operators=OPERATORS_CODE_AGENT)
    text = plan.summary(datetime(2026, 11, 8, 5, 38))
    assert text.startswith("about 3 rounds, about 21 combinations tried (assumes about 20 s for each AI change), "
                           "a final check on 2 held-back cases with 3 runs each")
    assert "assumes about" not in make_plan(**GATE).summary(), "no AI, no assumption"


THIN = "With 2 held-back cases a 'use' is unlikely: the worst case stays wide. Hold back more cases for a firmer answer."


def test_too_few_held_back_cases_for_a_firm_answer_is_a_note_with_the_plan():
    """Persona round 2, D2: nobody said before the run that 2 held-back cases can practically never reach
    "use"; examples/cli-solver/README.md says so ("Hold back more instances than that for a claim")."""
    from evolvekit.harness.plan import THIN_CHECK_CASES, plan_notes

    assert THIN_CHECK_CASES == 3 and plan_notes(2) == [THIN]
    assert plan_notes(1) == [THIN.replace("2 held-back cases", "1 held-back case")]
    assert plan_notes(0) == [] and plan_notes(3) == [], "no final check, or enough cases: no note"
    plan = make_plan(**GATE)
    assert plan.notes == [THIN] and plan.to_json()["notes"] == [THIN]
    assert plan.summary(datetime(2026, 11, 8, 5, 38)).endswith("; done around 05:48. " + THIN)
    assert THIN not in _plan().summary(), "three held back: no note"


# -- the plan re-estimated from the rounds measured (A4.1, P3) ----------------

def _record(generation, duration_s, breed_s=10.0, children=4, *, legacy=False, adopted=False):
    from evolvekit.harness.plan import RoundRecord

    return RoundRecord(generation, duration_s, breed_s, children, -9.0, None, 0.0, None, None, legacy, adopted)


def test_replan_reads_the_median_round_and_the_measured_ai_seconds():
    from dataclasses import replace

    from evolvekit.harness.plan import Measured, Plan, RoundRecord, replan

    plan = replace(Plan.fixed(children=4), search_s=3600.0)
    records = [RoundRecord(0, 50.0, 0.0, 0, -10.0, None, 0.0, None, None, False)] + [
        RoundRecord(g, d, 10.0, 4, -9.0, None, 0.0, None, None, False) for g, d in ((1, 100.0), (2, 120.0), (3, 300.0))]
    got = replan(plan, Measured(tuple(records), used_s=600.0))
    # eval median(90, 110, 290) = 110; AI 30 s over 12 children = 2.5 s; a round 110 + 4 * 2.5 = 120 s
    assert got.measured_round_s == 120.0 and got.measured_ai_child_s == 2.5
    assert got.rounds_done == 3 and got.rounds_left == 25 and got.rounds == plan.rounds
    assert got.to_json()["rounds_left"] == 25 and got.to_json()["measured"] == {"round_s": 120.0, "ai_child_s": 2.5}
    assert (got.round_s, got.ai_child_s, got.children, got.search_s) == (
        plan.round_s, plan.ai_child_s, plan.children, plan.search_s), "the planned numbers stay as planned"


def test_replan_before_the_first_round_changes_nothing():
    from evolvekit.harness.plan import Measured, Plan, replan

    plan = Plan.fixed()
    assert replan(plan, Measured((), used_s=0.0)) == plan and plan.to_json()["rounds_left"] is None
    assert plan.to_json()["rounds_done"] == 0 and plan.to_json()["measured"] is None
    assert replan(plan, Measured((_record(0, 50.0, 0.0, 0),), used_s=50.0)) == plan, "the starting point is no round"


def test_replan_leaves_adopted_and_legacy_rounds_out_of_the_ai_seconds():
    """Decision 9: an adopted round (its children were written by the session
    before: `adopted`) and a round from before A4 (no `breed_s`) paid no
    measured AI time; counting their children would understate it. A written
    round whose writing took under a millisecond still counts."""
    from dataclasses import replace

    from evolvekit.harness.plan import Measured, Plan, replan

    plan = replace(Plan.fixed(children=4), search_s=3600.0)
    records = (_record(1, 110.0, 10.0), _record(2, 90.0, 0.0, adopted=True), _record(3, 120.0, 0.0, legacy=True))
    got = replan(plan, Measured(records, used_s=1000.0))
    # AI 10 s over round 1's 4 children = 2.5 s; eval median(100, 90, 120) = 100; a round 100 + 4 * 2.5 = 110 s
    assert got.measured_ai_child_s == 2.5 and got.measured_round_s == 110.0
    assert got.rounds_done == 3 and got.rounds_left == 23  # floor(2600 / 110)
    only_adopted = replan(plan, Measured((_record(1, 90.0, 0.0, adopted=True),), used_s=100.0))
    assert only_adopted.measured_ai_child_s == 0.0 and only_adopted.measured_round_s == 90.0
    quick = replan(plan, Measured((_record(1, 100.0, 0.0), _record(2, 100.0, 8.0)), used_s=0.0))
    assert quick.measured_ai_child_s == 1.0, "a written round of 0.000 s counts its children: 8 s over 8"
    spent = replan(plan, Measured((_record(1, 90.0, 0.0),), used_s=4000.0))
    assert spent.rounds_left == 0, "never fewer than none"


def test_round_records_read_legacy_events_without_inventing_progress():
    from evolvekit.harness.plan import round_records

    events = [{"type": "generation_finished", "generation": 1, "duration_s": 5.0, "children": 4, "best_fitness": -3.0}]
    (r,) = round_records(events)
    assert r.legacy and r.best == -3.0 and r.breed_s == 0.0 and r.noise_sd == 0.0 and r.tpe_ratio is None
    assert r.rebased is None and r.breadth_at_ceiling is None and not r.adopted


def test_round_records_count_a_resumed_round_once_from_its_last_event():
    from evolvekit.harness.plan import round_records

    events = [
        {"type": "generation_finished", "generation": 2, "duration_s": 7.0, "children": 4, "best_fitness": -1.0,
         "round_best": -2.0, "breed_s": 1.5, "noise_sd": 0.3, "tpe_ratio": None, "breadth_at_ceiling": None},
        {"type": "generation_started", "generation": 1},
        {"type": "generation_finished", "generation": 1, "duration_s": 5.0, "children": 4, "best_fitness": -3.0,
         "round_best": -3.0, "breed_s": 1.0, "noise_sd": 0.2, "tpe_ratio": 0.5, "breadth_at_ceiling": False},
        {"type": "generation_finished", "generation": 1, "duration_s": 6.0, "children": 4, "best_fitness": -3.0,
         "round_best": -3.0, "breed_s": 0.0, "adopted": True, "noise_sd": 0.2, "tpe_ratio": None,
         "breadth_at_ceiling": False},
        {"type": "generation_finished", "generation": "x"},
    ]
    first, second = round_records(events)
    assert (first.generation, first.duration_s, first.breed_s, first.legacy, first.adopted) == (1, 6.0, 0.0, False, True)
    assert not second.adopted
    assert (second.best, second.rebased, second.noise_sd) == (-2.0, -1.0, 0.3), "a re-evaluation pooled the best"
    assert first.rebased is None and first.breadth_at_ceiling is False


def _events(path, rows):
    import json

    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _finished(generation, ts, **fields):
    return {"type": "generation_finished", "session": "s", "ts": f"2026-11-14T10:{ts}+00:00", "generation": generation,
            "duration_s": 100.0, "breed_s": 10.0, "adopted": False, "children": 4, "round_best": 1.0,
            "best_fitness": 1.0, **fields}


def test_the_round_hook_writes_the_replan_beside_the_planned_numbers(tmp_path):
    from dataclasses import replace

    from evolvekit.harness.execute import Job, _round_hook, read_job

    _events(tmp_path / "events.jsonl", [_finished(0, "00:00", breed_s=0.0, children=1), _finished(1, "01:40")])
    job = Job(tmp_path, run_id="r", study="s", plan={"rounds": 7, "children": 4, "search_s": 3600.0})
    plan = replace(Plan.fixed(children=4), search_s=3600.0)
    assert _round_hook(tmp_path, job, plan, log=lambda _m: None)(1) is None
    # 100 s used; a round 90 + 4 * 2.5 = 100 s -> floor(3500 / 100) = 35
    written = read_job(tmp_path)["plan"]
    assert written == {"rounds": 7, "children": 4, "search_s": 3600.0, "rounds_done": 1, "rounds_left": 35,
                       "measured": {"round_s": 100.0, "ai_child_s": 2.5}}


def test_the_round_hook_logs_a_file_it_cannot_read_or_write_and_still_answers(tmp_path, monkeypatch):
    from dataclasses import replace

    from evolvekit import events as events_module
    from evolvekit.harness.execute import Job, _round_hook

    _events(tmp_path / "events.jsonl", [_finished(1, "01:40")])
    job = Job(tmp_path, run_id="r", study="s", plan={"rounds": 7})
    plan = replace(Plan.fixed(children=4), search_s=3600.0)
    said: list[str] = []

    def refuse(**_fields):
        raise OSError("disk full")

    monkeypatch.setattr(job, "update", refuse)
    assert _round_hook(tmp_path, job, plan, log=said.append)(1) is None
    assert len(said) == 1 and "job.json could not be rewritten" in said[0] and "disk full" in said[0]

    def unreadable(_run_dir):
        raise OSError("locked")

    monkeypatch.setattr(events_module, "read_events", unreadable)
    assert _round_hook(tmp_path, job, plan, log=said.append)(2) is None
    assert "events.jsonl could not be read" in said[1] and "locked" in said[1]


def test_a_resumed_run_replans_from_its_stored_plan_else_from_the_compiled_run():
    from types import SimpleNamespace

    from evolvekit.harness.execute import _stored_plan

    config = SimpleNamespace(budget=SimpleNamespace(max_hours=0.5), search=SimpleNamespace(children_per_generation=5))
    stored = _stored_plan({"children": 6, "search_s": 1200.0, "rounds": 3}, config)
    assert (stored.children, stored.search_s) == (6, 1200.0)
    fallback = _stored_plan({}, config)
    assert (fallback.children, fallback.search_s) == (5, 1800.0)
    odd = _stored_plan({"children": 0, "search_s": "x"}, SimpleNamespace(budget=SimpleNamespace(max_hours=None),
                                                                        search=SimpleNamespace(children_per_generation=4)))
    assert (odd.children, odd.search_s) == (4, 0.0)


# -- a settled search ends early (A4.1, P1) ------------------------------------

def _rec(g, best, *, sd=1.0, tpe=None, ceiling=None, rebased=None, legacy=False, big_steps=0):
    from evolvekit.harness.plan import RoundRecord

    return RoundRecord(g, 10.0, 1.0, 8, best, rebased, sd, tpe, ceiling, legacy, big_steps=big_steps)


def test_convergence_needs_window_flat_rounds():
    from evolvekit.harness.plan import CONVERGE_MIN_ROUNDS, converged

    assert CONVERGE_MIN_ROUNDS == 3
    flat = [_rec(0, 0.0)] + [_rec(g, 0.5) for g in range(1, 4)]          # 0.5 < bar + 1 sd: flat
    got = converged(flat, planned_rounds=6)
    assert got.converged and (got.flat_rounds, got.window) == (3, 3)      # window max(3, ceil(6 / 3)) = 3
    assert got.reason == "converged: no round gained beyond the noise for 3 rounds"
    assert not converged(flat[:3], planned_rounds=6).converged
    assert converged(flat, planned_rounds=12).window == 4
    assert not converged(flat, planned_rounds=12).converged
    gained = flat[:2] + [_rec(2, 1.6)] + flat[3:]
    assert converged(gained, planned_rounds=6).flat_rounds == 1
    assert not converged([], planned_rounds=6).converged and not converged(flat[:1], planned_rounds=6).converged


def test_a_sub_noise_step_never_moves_the_bar():
    from evolvekit.harness.plan import converged

    steps = [_rec(0, 0.0)] + [_rec(g, 0.4 * g) for g in range(1, 5)]   # 0.4, 0.8 flat; 1.2 > 0 + 1: counted
    assert converged(steps, planned_rounds=6).flat_rounds == 1


def test_a_re_evaluation_moves_the_bar_never_the_count():
    from evolvekit.harness.plan import converged

    # Round 1 gains (2.0 > 0 + 1); its re-evaluation pools the best down to 0.5, so 1.6 in round 2 counts.
    rounds = [_rec(0, 0.0), _rec(1, 2.0, rebased=0.5), _rec(2, 1.6)]
    assert converged(rounds, planned_rounds=6).flat_rounds == 0
    # A re-evaluation in a flat round leaves the count as it was.
    flat = [_rec(0, 0.0), _rec(1, 0.5, rebased=0.2), _rec(2, 0.5)]
    assert converged(flat, planned_rounds=6).flat_rounds == 2


def test_convergence_is_the_first_leg_alone():
    """Decision 4: neither TPE's proposal scores nor the breadth's ceiling is read."""
    from evolvekit.harness.plan import converged

    rising_tpe = [_rec(0, 0.0)] + [_rec(g, 0.0, tpe=float(g), ceiling=False) for g in range(1, 4)]
    assert converged(rising_tpe, planned_rounds=6).converged


def test_convergence_waits_until_the_big_steps_have_been_tried():
    """As `StopPolicy` holds a plateau open (`stop.min_big_steps`): the big steps
    tried in the flat rounds count; one before the bar last moved does not."""
    from evolvekit.harness.plan import converged

    flat = [_rec(0, 0.0)] + [_rec(g, 0.0) for g in range(1, 4)]
    assert converged(flat, planned_rounds=6, min_big_steps=0).converged
    assert not converged(flat, planned_rounds=6, min_big_steps=1).converged
    one = flat[:2] + [_rec(2, 0.0, big_steps=1)] + flat[3:]
    assert converged(one, planned_rounds=6, min_big_steps=1).converged
    before = [_rec(0, 0.0), _rec(1, 2.0, big_steps=1)] + [_rec(g, 2.0) for g in range(2, 5)]
    assert not converged(before, planned_rounds=6, min_big_steps=1).converged, "it came before the bar moved"


def test_a_legacy_round_in_the_window_never_converges():
    from evolvekit.harness.plan import converged

    flat = [_rec(0, 0.0)] + [_rec(g, 0.0) for g in range(1, 5)]
    assert converged(flat, planned_rounds=6).converged
    assert not converged(flat[:3] + [_rec(3, 0.0, legacy=True)] + flat[4:], planned_rounds=6).converged
    assert converged([_rec(0, 0.0, legacy=True), _rec(1, 0.0, legacy=True)] + flat[2:],
                     planned_rounds=6).converged, "only the last `window` rounds are read"


def _settles_within(rng, *, step: float, children: int = 8, rounds: int = 6) -> bool:
    """One simulated search (sd 1 per measured child): the best child's true
    value rises `step` a round, the others sit |N(0, 1)| below it (`step` 0:
    every child exactly as good); `round_best` is the running maximum of the
    measured values, as the driver's archive best is. Whether `converged`
    holds after some round within `rounds`, as the round hook asks it."""
    from evolvekit.harness.plan import converged

    best = rng.gauss(0.0, 1.0)
    records = [_rec(0, best)]
    for g in range(1, rounds + 1):
        top = g * step
        truths = [top] + [top - (abs(rng.gauss(0.0, 1.0)) if step else 0.0) for _ in range(children - 1)]
        best = max(best, max(t + rng.gauss(0.0, 1.0) for t in truths))
        records.append(_rec(g, best))
        if converged(records, planned_rounds=rounds).converged:
            return True
    return False


def _settled_rate(step: float, trials: int = 4000, **kwargs) -> tuple[float, float]:
    rng = random.Random(20261114)
    rate = sum(_settles_within(rng, step=step, **kwargs) for _ in range(trials)) / trials
    return rate, math.sqrt(rate * (1 - rate) / trials)


def test_a_flat_search_is_called_converged_within_its_rounds_in_over_90_percent():
    """Every child exactly as good as the best (true values 0, one run's measured sd 1), 8 children
    a round, 6 planned rounds. Estimate 95.4 % +- 0.33 (builder check, 4000 trials); measured here
    95.45 % +- 0.33 on 4000 trials (random.Random(20261114)); asserts > 90 %, prints the rate."""
    rate, se = _settled_rate(0.0)
    print(f"flat search called settled: {rate:.2%} +- {se:.2%}")
    assert rate > 0.90


def test_a_search_gaining_one_noise_sd_a_round_is_called_converged_in_under_10_percent():
    """The best child's true value rises 1 sd a round, the other seven sit |N(0, 1)| below it;
    measured with sd 1; 6 planned rounds. Estimate 4.5 % +- 0.33 (0.2-1.2 % at 12 planned
    rounds); measured here 3.60 % +- 0.29 on 4000 trials; asserts < 10 %, prints the rate."""
    rate, se = _settled_rate(1.0)
    print(f"1 sd a round called settled: {rate:.2%} +- {se:.2%}")
    assert rate < 0.10


def test_a_search_gaining_half_a_noise_sd_a_round_is_called_converged_in_about_half():
    """The same at 0.5 sd a round, 8 children (decision 4: pinned at 8; 4 children measures
    57 %, too near 60): estimate 50.5 % +- 0.79 (46-57 % over 4-12 children, 6 or 12 planned
    rounds); measured here 50.38 % +- 0.79 on 4000 trials. Asserts the band [40, 60] % and prints
    it: the documented cost of a one-sd bar."""
    rate, se = _settled_rate(0.5)
    print(f"0.5 sd a round called settled: {rate:.2%} +- {se:.2%}")
    assert 0.40 <= rate <= 0.60


def test_a_search_gaining_a_quarter_noise_sd_a_round_is_called_converged_in_over_70_percent():
    """Decision 4's documented cost: at 0.25 sd a round (1.5 sd over 6 rounds) the search is
    called settled in most studies. Estimate 81-84 % at 6 planned rounds (builder check); measured
    here 81.38 % +- 0.62 on 4000 trials; asserts > 70 %, prints the rate."""
    rate, se = _settled_rate(0.25)
    print(f"0.25 sd a round called settled: {rate:.2%} +- {se:.2%}")
    assert rate > 0.70


# -- a trade-off study settles when its curve stops growing ---------------------

def _curve(g, changed, *, big_steps=0, legacy=False, flat=None):
    """A round of a study that trades measures: no best, and whether it added to the curve."""
    from evolvekit.harness.plan import RoundRecord

    return RoundRecord(g, 10.0, 1.0, 8, None, None, 1.0, None, None, legacy, big_steps=big_steps, curve_changed=changed,
                       flat_generations=flat)


def _curves(*flags):
    return [_curve(g, flag) for g, flag in enumerate(flags)]


def test_a_trade_off_s_round_is_flat_when_it_adds_nothing_to_the_curve():
    from evolvekit.harness.plan import converged

    got = converged(_curves(True, True, False, False, False), planned_rounds=6)
    assert got.converged and (got.flat_rounds, got.window) == (3, 3)
    assert got.reason == "converged: no round added to the trade-off for 3 rounds"
    growing = converged(_curves(True, True, True, True, True, True), planned_rounds=6)
    assert not growing.converged and growing.flat_rounds == 0 and growing.reason == "", "no best is no flat round"
    broken = converged(_curves(True, False, False, True, False), planned_rounds=6)
    assert not broken.converged and broken.flat_rounds == 1
    assert converged(_curves(True, False, False, False), planned_rounds=6).converged, "nothing but the starting point"
    assert not converged(_curves(True), planned_rounds=6).converged


@pytest.mark.parametrize("measures, planned, window", [(2, 6, 3), (2, 12, 4), (3, 6, 4), (3, 12, 4), (2, 30, 10), (3, 30, 10)])
def test_the_window_holds_a_full_turn_of_the_first_balances(measures, planned, window):
    from types import SimpleNamespace

    from evolvekit.harness.execute import _min_rounds
    from evolvekit.harness.plan import converged

    config = SimpleNamespace(evaluate=SimpleNamespace(score=SimpleNamespace(measures=("m",) * measures)))
    least = _min_rounds(config)
    assert least == measures + 1
    flat = _curves(True, *[False] * window)
    assert converged(flat, planned_rounds=planned, min_rounds=least).window == window
    assert converged(flat, planned_rounds=planned, min_rounds=least).converged
    assert not converged(flat[:-1], planned_rounds=planned, min_rounds=least).converged


def test_a_study_of_one_measure_keeps_its_window():
    from types import SimpleNamespace

    from evolvekit.harness.execute import _min_rounds
    from evolvekit.harness.plan import CONVERGE_MIN_ROUNDS, converged

    assert _min_rounds(SimpleNamespace(evaluate=SimpleNamespace(score=SimpleNamespace(measures=())))) == 3
    assert _min_rounds(SimpleNamespace()) == CONVERGE_MIN_ROUNDS == 3
    assert _rec(1, 0.5).curve_changed is None, "a round of one measure says nothing of a curve"
    flat = [_rec(0, 0.0)] + [_rec(g, 0.5) for g in range(1, 4)]
    assert converged(flat, planned_rounds=6, min_rounds=3) == converged(flat, planned_rounds=6)


def test_a_round_that_does_not_say_whether_the_curve_grew_is_not_flat():
    """Nothing is called flat from missing data: such a round starts the count again."""
    from evolvekit.harness.plan import converged

    assert converged(_curves(True, False, None, False, False), planned_rounds=6).flat_rounds == 2
    assert not converged(_curves(True, False, False, None), planned_rounds=6).converged
    flat = _curves(True, False, False, False, False)
    assert converged(flat, planned_rounds=6).converged
    old = [*flat[:3], _curve(3, False, legacy=True), flat[4]]
    assert not converged(old, planned_rounds=6).converged, "a round from before A4 among the last `window`"
    earlier = [_curve(0, None, legacy=True), _curve(1, None, legacy=True), *flat[2:]]
    assert converged(earlier, planned_rounds=6).converged, "only the last `window` rounds are read"


def test_a_settled_trade_off_waits_for_its_big_steps():
    from evolvekit.harness.plan import converged

    flat = _curves(True, True, False, False, False)
    assert not converged(flat, planned_rounds=6, min_big_steps=1).converged
    tried = [*flat[:3], _curve(3, False, big_steps=1), flat[4]]
    assert converged(tried, planned_rounds=6, min_big_steps=1).converged
    before = [flat[0], _curve(1, True, big_steps=1), *flat[2:]]
    assert not converged(before, planned_rounds=6, min_big_steps=1).converged, "it came before the curve last grew"


def _lost(lost, *flags):
    """The records of a run whose rounds had these flags, without the round `lost`; each says the driver's own flat count."""
    records, flat = [], 0
    for g, flag in enumerate(flags):
        flat = 0 if flag else flat + 1
        records.append(_curve(g, flag, flat=flat))
    return [r for r in records if r.generation != lost]


def _settles_at(records):
    from evolvekit.harness.plan import converged

    asked = range(1, records[-1].generation + 1)
    return next((g for g in asked if any(r.generation == g for r in records)
                 and converged([r for r in records if r.generation <= g], planned_rounds=6).converged), None)


def test_a_lost_round_never_makes_a_trade_off_settle_early():
    """A run killed between a round's rows and its `generation_finished` has no record of the round."""
    from evolvekit.harness.plan import converged

    got = converged(_lost(4, True, True, False, False, True, False), planned_rounds=6)
    assert not got.converged and got.flat_rounds == 1, "round 4 added to the curve: one flat round, not three"
    silent = [_curve(g, flag) for g, flag in ((0, True), (1, True), (2, False), (3, False), (5, False))]
    got = converged(silent, planned_rounds=6)
    assert not got.converged and got.flat_rounds == 0, "a record that says no count: the round after the gap is not flat"
    assert converged([*silent, _curve(6, False), _curve(7, False)], planned_rounds=6).flat_rounds == 2
    assert not converged(_lost(1, True, True, False, False), planned_rounds=6).converged
    # A count a record cannot have earned is not believed.
    high = [_curve(0, True), _curve(1, True), _curve(3, False, flat=9)]
    assert converged(high, planned_rounds=6).flat_rounds == 2


@pytest.mark.parametrize("lost", [1, 2, 3, 4, 5, 6, 7])
def test_a_lost_round_settles_a_trade_off_at_most_one_round_later(lost):
    flags = (True, True, False, True, False, False, False, False, False)
    assert _settles_at(_lost(None, *flags)) == 6
    assert _settles_at(_lost(lost, *flags)) == (7 if lost == 6 else 6)


def test_the_big_steps_of_a_round_before_a_gap_that_grew_the_curve_do_not_count():
    from evolvekit.harness.plan import converged

    flat = [_curve(0, True), _curve(1, False, big_steps=1, flat=1), _curve(3, False, flat=3), _curve(4, False, flat=4)]
    assert converged(flat, planned_rounds=6, min_big_steps=1).converged, "nothing grew in round 2"
    grew = [_curve(0, True), _curve(1, False, big_steps=1, flat=1), *[_curve(g, False, flat=g - 2) for g in (3, 4, 5)]]
    assert converged(grew, planned_rounds=6).converged and not converged(grew, planned_rounds=6, min_big_steps=1).converged


def test_a_study_of_one_measure_counts_over_a_lost_round_as_before():
    from evolvekit.harness.plan import converged

    assert converged([_rec(0, 0.0), _rec(1, 0.5), _rec(3, 0.5), _rec(4, 0.5)], planned_rounds=6).flat_rounds == 3


def _traded(generation, changed):
    return {"type": "generation_finished", "session": "s", "ts": f"2026-11-30T10:{generation:02d}:00+00:00",
            "generation": generation, "duration_s": 60.0, "breed_s": 5.0, "adopted": False, "children": 4,
            "round_best": None, "best_fitness": None, "noise_sd": 0.5, "big_steps": 0, "balance_round": generation,
            "curve": 3, "curve_changed": changed}


def test_a_round_s_record_says_whether_the_curve_grew():
    from evolvekit.harness.plan import round_records

    events = [_traded(0, True), _traded(1, False), _traded(2, None), _traded(3, 1), _traded(1, True)]
    records = round_records(events)
    assert [r.curve_changed for r in records] == [True, True, None, None], "the last event of a round counts"
    assert not any(r.legacy for r in records) and [r.best for r in records] == [None] * 4
    assert [r.curve_changed for r in round_records([_finished(1, "01:40")])] == [None]


def test_the_round_hook_ends_a_trade_off_that_has_settled_and_no_other(tmp_path):
    from dataclasses import replace

    from evolvekit.harness.execute import Job, _round_hook, read_job

    plan = replace(Plan.fixed(children=4, generations=8), search_s=3600.0)  # 6 rounds planned

    def asked(name, flags, **kw):
        (tmp_path / name).mkdir()
        _events(tmp_path / name / "events.jsonl", [_traded(g, flag) for g, flag in enumerate(flags)])
        job = Job(tmp_path / name, run_id="r", study="s", plan={"rounds": 6, "search_s": 3600.0})
        return _round_hook(tmp_path / name, job, plan, log=lambda _m: None, **kw)(len(flags) - 1), job

    said, _ = asked("growing", [True] * 6, min_rounds=3)
    assert said is None, "a round without a best is no flat round"
    said, _ = asked("two", [True, True, False, False, False], min_rounds=3)
    assert said == "converged: no round added to the trade-off for 3 rounds"
    search = read_job(tmp_path / "two")["search"]
    assert (search["converged"], search["flat_rounds"], search["window"]) == (True, 3, 3)
    said, job = asked("three", [True, True, False, False, False], min_rounds=4)
    assert said is None and "search" not in job.state
    said, job = asked("three-more", [True, False, False, False, False], min_rounds=4)
    assert said == "converged: no round added to the trade-off for 4 rounds" and job.state["search"]["window"] == 4
    # The study's config says that it trades measures, whatever its records say.
    said, job = asked("unsaid", [None] * 6, min_rounds=3, traded=True)
    assert said is None and "search" not in job.state


def test_the_round_hook_says_nothing_of_a_trade_off_whose_last_round_is_not_on_record(tmp_path):
    """Round 5 was recorded, and its event was not: whether it added to the curve is not known."""
    from dataclasses import replace

    from evolvekit.harness.execute import Job, _round_hook

    plan = replace(Plan.fixed(children=4, generations=8), search_s=3600.0)
    _events(tmp_path / "events.jsonl", [_traded(g, flag) for g, flag in enumerate([True, True, False, False, False])])
    job = Job(tmp_path, run_id="r", study="s", plan={})
    hook = _round_hook(tmp_path, job, plan, traded=True, log=lambda _m: None)
    assert hook(5) is None and "search" not in job.state
    assert hook(4) == "converged: no round added to the trade-off for 3 rounds"


def _on_an_outward_curve(radius, depth=0.0):
    """Two measures: a random point of a quarter circle around the starting point, or up to about `depth` inside it."""
    def truth(rng, number):
        angle = rng.uniform(0, math.pi / 2)
        reach = radius * (1 - (abs(rng.gauss(0, depth)) if depth else 0.0))
        return reach * math.cos(angle), reach * math.sin(angle)

    return truth


@pytest.mark.slow
@pytest.mark.stats
def test_how_often_a_trade_off_study_is_called_settled(monkeypatch, tmp_path):
    """The rates `docs/reference.md` gives (its other cells are this simulation's too), each printed with its SE: 1000
    made-up studies a cell (the reference's: 2000) through the book and `converged` (`test_balance.settled_share`). 8 combinations a round with
    full data and a known noise, but where a cell says otherwise; beside a cell, what its bounds were set from (2000 studies).
    The 1000 studies a cell run under EVOLVEKIT_TEST_STRENGTH=full; the quick count is 250, at which every bound still lies
    more than 2 SE from the rate it was set from (the nearest: 87.4 % against 83 %, 2.1 SE)."""
    from test_balance import settled_share

    two, three, trials = ("a", "b"), ("a", "b", "c"), reps(1000, 250)
    cells = [
        # what, its arguments, the least and the most the share may be
        ("flat, two measures, 6 rounds", dict(kpis=two, rounds=6, drift=(0, 0)), 0.90, 1.0),  # 97.2 % (8000 studies)
        ("flat, three measures, 6 rounds", dict(kpis=three, rounds=6, drift=(0,) * 3), 0.70, 0.83),  # 76.5 %
        ("flat, three measures, 12 rounds", dict(kpis=three, rounds=12, drift=(0,) * 3), 0.95, 1.0),  # 100 %
        ("+1 sd a round on both, 6 rounds", dict(kpis=two, rounds=6, drift=(1, 1)), 0.0, 0.06),  # 0.4 %
        ("+0.5 sd a round on both, 6 rounds", dict(kpis=two, rounds=6, drift=(0.5, 0.5)), 0.25, 0.45),  # 33.8 %
        ("+1 sd a round on one of two, 12 rounds", dict(kpis=two, rounds=12, drift=(1, 0)), 0.0, 0.08),  # 1.2 %
        ("flat, two measures, 6 rounds, 2 degrees of freedom", dict(kpis=two, rounds=6, drift=(0, 0), df=2), 0.83, 0.92),  # 87.4 %
        ("+1 sd a round on one of two, 12 rounds, 2 degrees of freedom",
         dict(kpis=two, rounds=12, drift=(1, 0), df=2), 0.01, 0.08),  # 4.9 % (21 500 studies)
        ("+1 sd a round on one of two, 6 rounds, 2 degrees of freedom, 2 a round",
         dict(kpis=two, rounds=6, drift=(1, 0), df=2, each=2), 0.20, 0.32),  # 26.0 %
        ("random points of a curve of 10 sd, two measures, 12 rounds",
         dict(kpis=two, rounds=12, drift="arc10", truth=_on_an_outward_curve(10)), 0.95, 1.0),  # 98.9 %
        ("no noise, at most 20 % or so inside a smooth curve, two measures, 6 rounds, 2 a round",
         dict(kpis=two, rounds=6, drift="depth 0.2", truth=_on_an_outward_curve(1, 0.2), sd=0.0, each=2), 0.0, 0.05),  # 1.1 %
    ]
    for what, how, least, most in cells:
        share = settled_share(monkeypatch, tmp_path, trials=trials, **how)
        print(f"{what}: called settled {share:.2%} +- {math.sqrt(share * (1 - share) / trials):.2%}")
        assert least <= share <= most, what


def test_the_plan_of_a_trade_off_keeps_the_check_s_time_and_promises_none():
    now = datetime(2026, 11, 8, 5, 38)
    one, traded = make_plan(**{**GATE, "test": 1}), make_plan(**{**GATE, "test": 1}, traded=True)
    assert "a final check on 1 held-back case with " in one.summary(now) and one.summary(now).endswith(THIN.replace("2 held-back cases", "1 held-back case"))
    said = traded.summary(now)
    assert "kept for checking a point you pick on 1 held-back case (no point is checked yet); done around" in said
    assert make_plan(**{**GATE, "test": 1}, traded=True, pick="wait").summary(now) == said
    assert "final check" not in said and "unlikely" not in said and traded.notes == [] == traded.to_json()["notes"]
    assert {**one.to_json(), "notes": []} == traded.to_json(), "the numbers are the same, and no key is new"
    assert "no point can be checked (no case is held back)" in make_plan(**{**GATE, "test": 0}, traded=True).summary(now)
    assert plan_notes(1) and plan_notes(1, traded=True) == []


@pytest.mark.parametrize("pick", ["bend", "levels"])
def test_the_plan_of_a_trade_off_whose_search_picks_first_says_its_final_check(pick):
    """Task 6: a search that picks its first point itself checks it at the end, and hears the notes a check hears."""
    now = datetime(2026, 11, 8, 5, 38)
    one, picked = make_plan(**{**GATE, "test": 1}), make_plan(**{**GATE, "test": 1}, traded=True, pick=pick)
    said = picked.summary(now)
    assert f"a final check of the point picked on 1 held-back case with {one.check_seeds} runs each (≈ " in said, said
    assert "kept for" not in said and "no point is checked yet" not in said
    assert picked.notes == one.notes == plan_notes(1, traded=True, pick=pick) != []
    assert picked.to_json() == one.to_json(), "the numbers are the same, and no key is new"
    assert "no point can be checked (no case is held back)" in make_plan(**{**GATE, "test": 0}, traded=True,
                                                                         pick=pick).summary(now)


def test_a_blocked_plan_of_a_trade_off_holds_back_cases_for_a_point():
    blocked = {"training": 1, "test": 40, "runs_per_case": 1, "time_limit_s": 60, "hours": 0.5, "workers": 1}
    one, traded = make_plan(**blocked), make_plan(**blocked, traded=True)
    assert any(way.endswith("for the final check.") for way in one.ways_out)
    assert [way.replace("for the final check.", "to check a point on.") for way in one.ways_out] == list(traded.ways_out)
    assert "final check" not in traded.summary()
