"""`study.yaml`: one analysis on top of a harness, and what keeps it from running."""

from __future__ import annotations

import json
import sys
from datetime import time
from pathlib import Path

import pytest

from evolvekit.harness import HarnessError
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.schedule import Schedule
from evolvekit.harness.study import (
    MOVED_BY_DATA,
    CodeVary,
    GoalMeasure,
    Study,
    check_templates,
    load_study,
    parse_within,
    save_study,
    study_from_template,
    study_problems,
)
from harness_toy import TEMPLATES, write_toy_harness

APPLICATION = Path(sys.executable).as_posix()
"""A study's application must be an absolute path that exists: this interpreter is one."""

EXAMPLE = {
    "study": 1,
    "name": "Item values for the March lists",
    "harness": {"id": "toy", "version": "1.0.0"},
    "template": "values",
    "application": {"path": APPLICATION, "version": "3.12.1"},
    "cases": {"training": ["cases/a.json", "cases/b.json", "cases/c.json"], "test": ["cases/d.json"]},
    "inputs": {"start": "inputs/start.json"},
    "vary": {
        "settings": {"threshold": "tune", "factor": {"tune": True, "low": 0.8, "high": 1.5, "start": 1.0},
                     "crash": {"fixed": False}},
        "data": {"a_values": {"lever": "item_values", "column": "value", "where": "kind = 'a'", "mode": "scale",
                              "low": 0.5, "high": 2.0, "start": 1.0},
                 "b_boost": {"lever": "boost", "where": "kind = 'b'", "mode": "add", "low": 0, "high": 5, "start": 0}},
    },
    "constraints": [
        {"says": "Values of kind a at most double the factor", "expr": "a_values <= 2 * factor"},
        {"says": "No item above 50", "sql": "SELECT COUNT(*) = 0 FROM items WHERE value > 50"},
    ],
    "kpis": {
        "total": {"from": "harness"},
        "picked_count": {"from": "harness"},
        "a_value": {"template": "kind_value", "params": {"kind": "a"}},
        "heavy": {"says": "Weight of the heavy items", "direction": "lower", "unit": "kg",
                  "sql": "SELECT TOTAL(weight) FROM items WHERE weight > 1",
                  "rows_sql": "SELECT id, weight FROM items WHERE weight > 1"},
        "penalty": {"says": "Heavy weight, plus half the value of a", "direction": "lower",
                    "weighted": {"heavy": 1.0, "a_value": 0.5}},
    },
    "goal": {"levels": [{"kpi": "picked_count", "direction": "higher", "equal_within": "10 %"},
                        {"kpi": "penalty", "direction": "lower"}]},
    "guardrails": [{"kpi": "total", "max": 500}],
    "limits": {"time_per_case_s": 5, "retries": 1, "runs_per_case": 2},
    "budget": {"hours": 0.5, "ai": {"enabled": False, "max_usd": 2.0}},
    "plan": {"auto": True},
    "step": 5,
}


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return load_harness(write_toy_harness(tmp_path_factory.mktemp("h") / "toy"))


def _study_folder(tmp_path, document=EXAMPLE):
    for case in [*document["cases"]["training"], *document["cases"]["test"]]:
        (tmp_path / case).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / case).write_text('{"items": []}', encoding="utf-8")
    (tmp_path / "inputs").mkdir(exist_ok=True)
    (tmp_path / "inputs" / "start.json").write_text(json.dumps({"threshold": 4.0}), encoding="utf-8")
    return tmp_path


def test_the_example_study_is_ready_to_run(tmp_path, harness):
    study = Study.parse(EXAMPLE)
    assert study.tunables() == ["threshold", "factor", "a_values", "b_boost"]
    assert study_problems(study, harness, root=_study_folder(tmp_path)) == []


def test_a_study_survives_a_round_trip_through_its_file(tmp_path):
    study = Study.parse(EXAMPLE)
    save_study(study, tmp_path)
    assert load_study(tmp_path) == study
    assert not list(tmp_path.glob("*.tmp")), "written atomically"


def test_a_new_study_from_a_template_starts_from_the_harness_defaults(harness):
    study = study_from_template(harness, "tune", "Settings for March")
    assert study.template == "tune" and study.tuned_settings() == ["threshold", "factor"]
    assert [level.kpi for level in study.goal] == ["total"]
    assert (study.limits.time_per_case_s, study.budget.hours) == (5, 0.05)
    blank = study_from_template(harness, None, "Blank")
    assert blank.tunables() == [] and blank.goal == []
    with pytest.raises(HarnessError, match="the harness has no template 'nope'"):
        study_from_template(harness, "nope", "x")


def _with(**changes):
    document = json.loads(json.dumps(EXAMPLE))
    for dotted, value in changes.items():
        keys = dotted.split("__")
        target = document
        for key in keys[:-1]:
            target = target[int(key)] if isinstance(target, list) else target[key]
        target[keys[-1]] = value
    return document


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"vary__settings__speed": "tune"}, "vary.settings.speed: the harness has no setting 'speed'"),
        ({"vary__settings__crash": {"fixed": "yes"}}, "vary.settings.crash.fixed: expected true or false"),
        ({"vary__settings__factor": {"tune": True, "low": 0.1, "high": 1.5}}, "vary.settings.factor: the range must lie within [0.5, 2]"),
        ({"vary__settings__factor": {"tune": True, "low": 0.8, "high": 1.5, "start": 1.9}},
         "vary.settings.factor.start: 1.9 lies outside the range [0.8, 1.5]"),
        ({"vary__data__a_values__lever": "prices"}, "vary.data.a_values.lever: the harness has no data change 'prices'"),
        ({"vary__data__a_values__column": "weight"}, "vary.data.a_values.column: item_values changes ['value'], not 'weight'"),
        ({"vary__data__a_values__mode": "square"}, "vary.data.a_values.mode: item_values can ['scale', 'set', 'add'], not 'square'"),
        ({"vary__data__a_values__where": "colour = 'red'"}, "vary.data.a_values.where: does not run on table items: no such column: colour"),
        ({"vary__data__a_values__start": 3.0}, "vary.data.a_values.start: 3 lies outside [0.5, 2]"),
        ({"vary__data__threshold": EXAMPLE["vary"]["data"]["a_values"]}, "vary.data.threshold: 'threshold' is the name of a setting"),
        ({"constraints__0__expr": "speed < 2"}, "constraints[0].expr: 'speed' is not something the study tunes"),
        ({"constraints__0__expr": "a_values <"}, "constraints[0].expr: not a valid expression"),
        ({"constraints__1__sql": "SELECT COUNT(*) FROM itemz"}, "constraints[1].sql: does not run against the tables: no such table: itemz"),
        ({"kpis__distance": {"from": "harness"}}, "kpis.distance: the harness has no ready-made measure 'distance'"),
        ({"kpis__a_value__params": {}}, "kpis.a_value.params: fill in ['kind']"),
        ({"kpis__heavy__sql": "SELECT TOTAL(wieght) FROM items"}, "kpis.heavy.sql: does not run against the tables: no such column: wieght"),
        ({"kpis__penalty__weighted": {"heavy": 1.0, "missing": 2}}, "kpis.penalty.weighted.missing: a weighted sum adds up measures of the study"),
        ({"goal__levels__1__kpi": "speed"}, "goal.levels[1].kpi: 'speed' is not a measure of the study"),
        ({"goal__levels__0__equal_within": None}, "goal.levels[0].equal_within: say when two results count as equal"),
        ({"goal__levels__1__equal_within": "1 %"}, "goal.levels[1].equal_within: the last level decides whatever is left"),
        ({"goal__levels__0__equal_within": "a bit"}, "goal.levels[0].equal_within: expected a tolerance such as '1 %'"),
        ({"guardrails": [{"kpi": "total", "max": 1, "min": 0}]}, "guardrails[0]: give `max` or `min`, one of them"),
        ({"guardrails": [{"kpi": "speed", "max": 1}]}, "guardrails[0].kpi: 'speed' is not a measure of the study"),
        ({"cases__test": ["cases/a.json"]}, "cases.test: cases/a.json is in both sets"),
        ({"cases__training": ["C:/elsewhere/a.json"]}, "cases.training: 'C:/elsewhere/a.json' must be a path inside the study folder"),
        ({"cases__training": ["../a.json"]}, "cases.training: '../a.json' must be a path inside the study folder"),
        ({"cases__training": []}, "cases.training: the search needs at least one case to learn from"),
        ({"inputs__weights": "inputs/w.json"}, "inputs.weights: the harness takes no input called 'weights'"),
        ({"limits__time_per_case_s": 0.5}, "limits.time_per_case_s: at least 1 s"),
        ({"application__path": ""}, "application: say where the application is"),
        ({"application__path": "venv/bin/python"}, "application: give the full path to the application"),
        ({"application__path": "C:/nowhere/python.exe"}, "application: there is nothing at C:/nowhere/python.exe any more"),
        ({"name": ""}, "name: give the study a name"),
    ],
)
def test_what_keeps_a_study_from_running_is_said_per_key(tmp_path, harness, changes, message):
    document = _with(**changes)
    problems = study_problems(Study.parse(document), harness, root=_study_folder(tmp_path, document))
    assert any(problem.startswith(message) for problem in problems), problems


def test_a_second_run_of_a_case_needs_a_seed(tmp_path, harness):
    unseeded = harness.__class__(**{**harness.__dict__, "seeds": False})
    problems = study_problems(Study.parse(EXAMPLE), unseeded, root=_study_folder(tmp_path))
    assert "limits.runs_per_case: the application takes no seed" in problems[0]


def test_the_shape_of_the_document_is_checked_when_it_is_read():
    with pytest.raises(HarnessError, match=r"<study>: unknown key\(s\) \['colour'\]"):
        Study.parse({**EXAMPLE, "colour": "blue"})
    with pytest.raises(HarnessError, match="kpis.total: give one of `from: harness`, `template`, `sql` or `weighted`"):
        Study.parse(_with(kpis__total={"says": "nothing else"}))
    with pytest.raises(HarnessError, match="constraints.0.: give `expr`|constraints\\[0\\]: give `expr`"):
        Study.parse(_with(constraints=[{"says": "x"}]))


@pytest.mark.parametrize(
    "text, expected",
    [("1 %", (0.01, True)), ("2.5%", (0.025, True)), (0.5, (0.5, False)), ("0.5", (0.5, False)), (None, None)],
)
def test_equal_within_is_relative_or_absolute(text, expected):
    result = parse_within(text)
    assert result == (pytest.approx(expected[0]), expected[1]) if expected else result is None


@pytest.mark.parametrize("text", ["a bit", 0, "-1 %", True])
def test_equal_within_refuses_what_is_no_tolerance(text):
    with pytest.raises(ValueError):
        parse_within(text)


def test_study_yaml_keeps_its_schedule():
    nights = {"days": ["mon", "tue", "wed", "thu", "fri"], "from": "01:00", "to": "06:00"}
    study = Study.parse({**EXAMPLE, "schedule": {"windows": [nights]}})
    assert study.schedule.windows[0].start == time(1, 0)
    assert study.to_yaml()["schedule"] == Schedule.parse({"windows": [nights]}).to_yaml()
    assert "schedule" not in Study.parse(EXAMPLE).to_yaml()


# -- goal.measures: a trade-off ----------------------------------------------

TRADED = {"measures": [{"kpi": "picked_count", "direction": "higher"},
                       {"kpi": "total", "direction": "lower", "at_worst": "10 %"}]}
"""A trade-off of two measures of the toy study."""


def _trading(*measures, **changes):
    return _with(goal={"measures": list(measures)} if measures else TRADED, **changes)


def test_a_study_names_the_measures_it_trades_off(tmp_path, harness):
    study = Study.parse(_trading())
    assert study.goal == []
    assert study.measures == [GoalMeasure("picked_count", "higher"), GoalMeasure("total", "lower", "10 %")]
    assert study_problems(study, harness, root=_study_folder(tmp_path)) == []
    assert study.to_yaml()["goal"] == TRADED
    assert Study.parse(study.to_yaml()) == study
    save_study(study, tmp_path)
    assert load_study(tmp_path) == study
    beside_none = Study.parse(_with(goal={**TRADED, "levels": []}))
    assert beside_none.measures == study.measures and beside_none.goal == []


def test_a_study_with_levels_is_written_as_before(harness):
    study = Study.parse(EXAMPLE)
    assert study.measures == [] and study.to_yaml()["goal"] == EXAMPLE["goal"]
    assert study_from_template(harness, None, "Blank").to_yaml()["goal"] == {"levels": []}


@pytest.mark.parametrize("goal, message", [
    ({**EXAMPLE["goal"], **TRADED},
     r"^goal\.measures: cannot be written together with goal\.levels; keep one of them$"),
    ({"measures": [{"kpi": "total", "direction": "lower", "equal_within": 1}]}, r"^goal\.measures\[0\]: unknown key"),
    ({"measures": ["total"]}, r"^goal\.measures\[0\]: expected a mapping"),
    ({"measures": {"kpi": "total"}}, r"^goal\.measures: expected a list"),
])
def test_a_goal_that_is_no_trade_off_is_refused_when_read(goal, message):
    with pytest.raises(HarnessError, match=message):
        Study.parse(_with(goal=goal))


TWO_OR_THREE = "goal.measures: a trade-off is between two or three measures; for one, use goal.levels"


@pytest.mark.parametrize("measures, problem", [
    ([{"kpi": "total", "direction": "lower"}], TWO_OR_THREE),
    ([{"kpi": k, "direction": "lower"} for k in ("total", "picked_count", "heavy", "a_value")], TWO_OR_THREE),
    ([{"kpi": "total", "direction": "lower"}, {"kpi": "nope", "direction": "lower"}],
     "goal.measures[1].kpi: 'nope' is not a measure of the study"),
    ([{"kpi": "total", "direction": "lower"}, {"direction": "lower"}],
     "goal.measures[1].kpi: '' is not a measure of the study"),
    ([{"kpi": "total", "direction": "down"}, {"kpi": "heavy", "direction": "lower"}],
     "goal.measures[0].direction: must be 'lower' or 'higher'"),
    ([{"kpi": "total"}, {"kpi": "heavy", "direction": "lower"}],
     "goal.measures[0].direction: must be 'lower' or 'higher'"),
    ([{"kpi": "total", "direction": "lower"}, {"kpi": "total", "direction": "higher"}],
     "goal.measures: each is a different measure"),
    ([{"kpi": "total", "direction": "lower"}, {"kpi": "heavy", "direction": "lower", "at_worst": "much"}],
     "goal.measures[1].at_worst: expected a tolerance such as '1 %' or 0.5, got 'much'"),
    ([{"kpi": "total", "direction": "lower"}, {"kpi": "heavy", "direction": "lower", "at_worst": 0}],
     "goal.measures[1].at_worst: a tolerance must be above 0, got 0"),
    ([{"kpi": "total", "direction": "lower"}, {"kpi": "heavy", "direction": "lower", "at_worst": "inf"}],
     "goal.measures[1].at_worst: expected a finite number, got 'inf'"),
    ([{"kpi": "total", "direction": "lower"}, {"kpi": "heavy", "direction": "lower", "at_worst": 10 ** 400}],
     f"goal.measures[1].at_worst: expected a finite number, got {10 ** 400}"),
])
def test_what_is_wrong_with_a_trade_off(tmp_path, harness, measures, problem):
    study = Study.parse(_trading(*measures))
    assert study_problems(study, harness, root=_study_folder(tmp_path)) == [problem]


def test_a_measure_its_own_data_changes_move_cannot_be_traded(tmp_path, harness):
    moved = _trading({"kpi": "total", "direction": "lower"}, {"kpi": "value_moved", "direction": "lower"},
                     kpis__value_moved={"from": "harness"})
    said = ("goal.measures[1].kpi: Value moved changes with the data changes this study tries, so a gain in it may only "
            "mean that the application saw different data; take a measure of the untouched request")
    assert study_problems(Study.parse(moved), harness, root=_study_folder(tmp_path)) == [said]
    moved["vary"]["data"], moved["constraints"] = {}, []
    assert study_problems(Study.parse(moved), harness, root=_study_folder(tmp_path)) == []


def test_a_sum_of_a_measure_its_own_data_changes_move_cannot_be_traded(tmp_path, harness):
    moved = _trading({"kpi": "total", "direction": "lower"}, {"kpi": "both", "direction": "lower"},
                     kpis__value_moved={"from": "harness"},
                     kpis__both={"says": "Heavy weight and value moved", "weighted": {"heavy": 1.0, "value_moved": 0.5}})
    root = _study_folder(tmp_path)
    said = f"goal.measures[1].kpi: Heavy weight and value moved {MOVED_BY_DATA}"
    assert study_problems(Study.parse(moved), harness, root=root) == [said]
    moved["vary"]["data"], moved["constraints"] = {}, []
    assert study_problems(Study.parse(moved), harness, root=root) == []
    untouched = _trading({"kpi": "total", "direction": "lower"}, {"kpi": "penalty", "direction": "lower"})
    assert study_problems(Study.parse(untouched), harness, root=root) == [], "a sum of other measures may be traded"


def test_a_goal_is_needed_in_one_form_or_the_other(tmp_path, harness):
    root = _study_folder(tmp_path)
    missing = "goal: say what the search should improve"
    assert missing in study_problems(Study.parse(_with(goal={})), harness, root=root)
    assert missing not in study_problems(Study.parse(_trading()), harness, root=root)


@pytest.mark.parametrize("field, value, with_what", [
    ("code", CodeVary(repo="/source", brief="faster"), "a code study"),
    ("schedule", Schedule.parse({"windows": [{"days": ["sat"], "from": "08:00", "to": "20:00"}]}), "a schedule"),
    ("per_group", True, "a run per kind of case"),
])
def test_what_a_trade_off_does_not_go_together_with(tmp_path, harness, field, value, with_what):
    study = Study.parse(_trading())
    setattr(study, field, value)
    said = f"goal.measures: a trade-off goal and {with_what} do not go together yet"
    assert said in study_problems(study, harness, root=_study_folder(tmp_path))
    study.measures, study.goal = [], Study.parse(EXAMPLE).goal
    assert said not in study_problems(study, harness, root=_study_folder(tmp_path))


def test_a_template_may_name_the_measures_to_trade_off(tmp_path):
    templates = {"trade": {**TEMPLATES["values"], "goal": TRADED}}
    found = load_harness(write_toy_harness(tmp_path / "toy", templates=templates))
    assert study_from_template(found, "trade", "x").measures == Study.parse(_trading()).measures
    templates["trade"] = {**templates["trade"], "goal": {"measures": TRADED["measures"][:1]}}
    with pytest.raises(HarnessError, match=r"templates/trade\.yaml: " + TWO_OR_THREE.replace(".", r"\.")):
        load_harness(write_toy_harness(tmp_path / "broken", templates=templates))


@pytest.mark.parametrize("folder", sorted((Path(__file__).parents[1] / "harnesses").glob("*/harness.yaml")),
                         ids=lambda p: p.parent.name)
def test_every_shipped_template_still_has_no_problem(folder):
    check_templates(load_harness(folder.parent, check_templates=False))


# -- pick: who picks the first point, and goals in order folded (Task 6 of plan v2-1c) ------------------

def _levels(test=("cases/d.json", "cases/e.json", "cases/f.json"), **changes):
    """The example's two levels, with three held-back cases: a study that folds."""
    return _with(cases={"training": EXAMPLE["cases"]["training"], "test": list(test)}, **changes)


def test_pick_is_read_written_and_left_out_when_not_said(tmp_path):
    study = Study.parse(_levels(pick="levels"))
    assert study.pick == "levels" and study.to_yaml()["pick"] == "levels"
    assert list(study.to_yaml()).index("pick") == list(study.to_yaml()).index("goal") + 1
    save_study(study, tmp_path)
    assert load_study(tmp_path) == study
    assert "pick" not in Study.parse(EXAMPLE).to_yaml() and Study.parse(EXAMPLE).pick == ""


def test_pick_is_a_key_of_a_template_and_of_a_saved_step(tmp_path):
    from evolvekit.app import store
    from evolvekit.harness.study import TEMPLATE_KEYS

    assert "pick" in TEMPLATE_KEYS and "pick" in store.STEP_KEYS and "pick" in store.OPTIONAL_KEYS
    templates = {"trade": {**TEMPLATES["values"], "goal": TRADED, "pick": "bend"}}
    found = load_harness(write_toy_harness(tmp_path / "toy", templates=templates))
    assert study_from_template(found, "trade", "x").pick == "bend"
    assert study_from_template(found, None, "x").pick == ""


def test_what_a_study_trades():
    measures, levels = Study.parse(_trading()), Study.parse(_levels())
    assert measures.trades and measures.traded == measures.measures
    assert not levels.trades and levels.traded == []
    folded = Study.parse(_levels(pick="levels"))
    assert folded.trades and folded.traded == [GoalMeasure("picked_count", "higher"), GoalMeasure("penalty", "lower")]
    four = Study.parse(_levels(pick="levels", goal={"levels": [
        {"kpi": k, "direction": "lower", "equal_within": "1 %"} for k in ("total", "picked_count", "heavy")]
        + [{"kpi": "a_value", "direction": "lower"}]}))
    assert [m.kpi for m in four.traded] == ["total", "picked_count", "heavy"], "the fourth level is never traded"
    assert all(m.at_worst is None for m in four.traded)


ONE_LEVEL = {"levels": [{"kpi": "total", "direction": "lower"}]}
SATURDAYS = {"windows": [{"days": ["sat"], "from": "08:00", "to": "20:00"}]}


@pytest.mark.parametrize("changes, problem", [
    ({"pick": "maybe"}, "pick: must be 'wait', 'bend' or 'levels', got 'maybe'"),
    ({"pick": "levels", "goal": ONE_LEVEL}, "pick: says which point of a trade-off is checked first; this goal has none"),
    ({"pick": "bend", "goal": ONE_LEVEL}, "pick: says which point of a trade-off is checked first; this goal has none"),
    ({"pick": "levels", "goal": TRADED},
     "pick: levels picks the first point in the order of goal.levels, and this goal trades measures; pick wait or bend"),
    ({"pick": "wait"}, "pick: wait is for a goal of measures; a goal of levels picks the first point in its order "
                       "(pick: levels), or leave pick out"),
    ({"pick": "bend"}, "pick: bend is for a goal of measures; a goal of levels picks the first point in its order "
                       "(pick: levels), or leave pick out"),
    ({"pick": "levels", "per_group": True},
     "pick: levels: goals in order and a run per kind of case are not searched as a trade-off yet"),
    ({"pick": "levels", "schedule": SATURDAYS}, "pick: levels: goals in order and a schedule are not searched as a "
                                                "trade-off yet"),
    ({"pick": "levels", "test": ["cases/d.json"]},
     "pick: levels: a point is checked on at least two held-back cases, and this study holds back one"),
])
def test_a_pick_that_does_not_go_with_the_study_is_a_problem(tmp_path, harness, changes, problem):
    changes = dict(changes)
    document = _levels(changes.pop("test", ("cases/d.json", "cases/e.json", "cases/f.json")), **changes)
    found = study_problems(Study.parse(document), harness, root=_study_folder(tmp_path, document))
    assert problem in found and sum(p.startswith("pick") for p in found) == 1, found


def test_pick_goes_with_its_goal(tmp_path, harness):
    for document in (_levels(pick="levels"), _levels(goal=TRADED, pick="wait"), _levels(goal=TRADED, pick="bend")):
        assert study_problems(Study.parse(document), harness, root=_study_folder(tmp_path, document)) == []


def _moved_levels(**changes) -> dict:
    document = _levels(goal={"levels": [{"kpi": "value_moved", "direction": "lower", "equal_within": 1},
                                        {"kpi": "total", "direction": "lower"}]}, **changes)
    document["kpis"]["value_moved"] = {"from": "harness"}
    return document


def test_a_level_the_data_changes_move_refuses_an_explicit_pick_of_levels(tmp_path, harness):
    document = _moved_levels(pick="levels")
    found = study_problems(Study.parse(document), harness, root=_study_folder(tmp_path, document))
    assert f"pick: levels: Value moved {MOVED_BY_DATA}" in found


def test_a_code_study_is_not_folded(harness):
    from evolvekit.harness.study import fold, fold_problem

    study = Study.parse(_levels())
    study.code = CodeVary(repo="/source", brief="faster")
    assert fold_problem(study, harness) == "goals in order and a code study are not searched as a trade-off yet"
    assert fold(study, harness).pick == ""


def test_fold_decides_who_picks_first(harness):
    from evolvekit.harness.study import fold

    levels = Study.parse(_levels())
    assert fold(levels, harness).pick == "levels" and levels.pick == "", "a copy: the study itself is not changed"
    assert fold(Study.parse(_trading()), harness).pick == "wait"
    assert fold(Study.parse(_with(goal=TRADED, pick="bend")), harness).pick == "bend"
    assert fold(Study.parse(EXAMPLE), harness).pick == "", "one held-back case: as before"
    assert fold(Study.parse(_levels(goal=ONE_LEVEL)), harness).pick == ""
    folded = fold(levels, harness)
    assert folded == Study.parse(_levels(pick="levels")) and fold(folded, harness) == folded


@pytest.mark.parametrize("changes, why", [
    ({"goal": ONE_LEVEL}, "a goal of one level has nothing to trade"),
    ({"goal": TRADED}, "the goal trades measures, so it has no levels to pick by"),
    ({"per_group": True}, "goals in order and a run per kind of case are not searched as a trade-off yet"),
    ({"schedule": SATURDAYS}, "goals in order and a schedule are not searched as a trade-off yet"),
    ({"test": ["cases/d.json"]}, "a point is checked on at least two held-back cases, and this study holds back one"),
    ({"test": []}, "a point is checked on at least two held-back cases, and this study holds back none"),
])
def test_fold_leaves_a_study_it_cannot_fold_as_it_is(harness, changes, why):
    from evolvekit.harness.study import fold, fold_problem

    study = Study.parse(_levels(**changes))
    assert fold_problem(study, harness) == why
    assert fold(study, harness).pick == ("wait" if study.measures else "")


def test_fold_of_a_level_the_data_changes_move(harness):
    from evolvekit.harness.study import fold, fold_problem

    study = Study.parse(_moved_levels())
    assert fold_problem(study, harness) == f"Value moved {MOVED_BY_DATA}" and fold(study, harness).pick == ""
    study.data = {}
    assert fold_problem(study, harness) is None and fold(study, harness).pick == "levels"


def test_a_template_of_levels_compiles_both_ways(tmp_path, monkeypatch):
    from evolvekit.harness import compile as compiling

    seen = []
    own = compiling.compile_study
    monkeypatch.setattr(compiling, "compile_study",
                        lambda study, *a, **k: seen.append((study.pick, study.test)) or own(study, *a, **k))
    templates = {"two": {**TEMPLATES["values"], "goal": {"levels": [
        {"kpi": "picked_count", "direction": "higher", "equal_within": "10 %"}, {"kpi": "total", "direction": "lower"}]},
        "kpis": {"picked_count": {"from": "harness"}, "total": {"from": "harness"}}}}
    load_harness(write_toy_harness(tmp_path / "toy", templates=templates))
    assert seen == [("", []), ("levels", ["cases/c.case", "cases/d.case"])], "stand-in held-back cases for the fold only"
    seen.clear()
    load_harness(write_toy_harness(tmp_path / "one", templates={"one": TEMPLATES["tune"], "trade": {
        **TEMPLATES["values"], "goal": TRADED}}))
    assert seen == [("", []), ("", [])], "a template that does not fold compiles as written, with no held-back case"
