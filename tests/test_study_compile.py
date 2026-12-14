"""A study compiled into an ordinary evolvekit config and the runner's
`study-run.json` (`evolvekit/harness/compile.py`)."""

from __future__ import annotations

import json

import pytest
import yaml

from evolvekit.config import build_config
from evolvekit.harness import HarnessError
from evolvekit.harness.compile import OPERATORS, OPERATORS_WITH_AI, compile_study, runner_input, write_run
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.plan import Plan, make_plan
from evolvekit.harness.study import Study
from harness_toy import MANIFEST, TEMPLATES, write_toy_harness
from test_study import APPLICATION, EXAMPLE, TRADED, _study_folder, _with


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return load_harness(write_toy_harness(tmp_path_factory.mktemp("h") / "toy"))


PLAN = Plan.fixed(children=6, generations=9, workers=3, pin=(2, 4, 6))


def _compile(tmp_path, harness, document=EXAMPLE, plan=PLAN, **kwargs):
    root = _study_folder(tmp_path, document)
    return compile_study(Study.parse(document), harness, plan, root=root, **kwargs)


def test_the_compiled_config_is_an_ordinary_evolvekit_config(tmp_path, harness):
    config, _ = _compile(tmp_path, harness)
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    loaded = build_config(config, base_dir=run_dir)
    assert loaded.problem.parameters.names == ["threshold", "factor", "a_values", "b_boost"]
    assert [c.text for c in loaded.problem.parameters.constraints] == ["a_values <= 2 * factor"]
    assert loaded.evaluate.score.levels[0].kpi == "picked_count"
    assert loaded.evaluate.gates[0].kpi == "guardrail_violation"
    assert loaded.budget.max_hours == pytest.approx(PLAN.max_hours, rel=1e-3)


def test_what_may_change_becomes_the_parameters(tmp_path, harness):
    config, _ = _compile(tmp_path, harness)
    parameters = config["problem"]["parameters"]
    # A tuned setting: the harness's range, starting at the input settings
    # file's value (4.0), explained the way the harness explains it.
    assert parameters["threshold"] == {"type": "float", "default": 4.0, "low": 0.0, "high": 10.0,
                                       "help": "Items whose value exceeds the threshold are picked."}
    assert parameters["factor"]["low"] == 0.8 and parameters["factor"]["high"] == 1.5 and parameters["factor"]["default"] == 1.0
    assert "crash" not in parameters, "a fixed setting is not tuned"
    assert parameters["a_values"]["type"] == "float" and parameters["a_values"]["default"] == 1.0
    assert "a factor on value in items of the rows where kind = 'a'" in parameters["a_values"]["help"]


def test_the_stages_run_the_harness_once_per_training_case(tmp_path, harness):
    config, _ = _compile(tmp_path, harness)
    static, full = config["evaluate"]["stages"]
    assert static == {"id": "static", "kind": "builtin-static"}
    assert full["instances"] == ["../../cases/a.json", "../../cases/b.json", "../../cases/c.json"]
    assert full["command"] == (
        f"{APPLICATION} ../../harness/runner.py solve --case {{instance}} --seed {{seed}} "
        "--values {params_json} --study study-run.json --time-limit 5"
    )
    assert (full["seeds"], full["retries"], full["workers"], full["pin_cpus"]) == (2, 1, 3, [2, 4, 6])
    assert full["timeout"] == 5 * 1.5 + 30 and full["kpis_from"] == "stdout" and full["normalize"] == "none"
    assert "../../cases/d.json" not in json.dumps(config), "the test cases never reach the search"


def test_a_screen_runs_first_when_the_plan_says_so(tmp_path, harness):
    document = _with(cases__training=[f"cases/t{i}.json" for i in range(9)], limits__time_per_case_s=20)
    plan = make_plan(training=9, test=1, runs_per_case=2, time_limit_s=20, overhead_s=1, hours=3, workers=3, pin_cpus=[2, 4, 6])
    config, _ = _compile(tmp_path, harness, document, plan)
    screen = config["evaluate"]["stages"][1]
    assert screen["id"] == "screen" and screen["promote"] == {"top_k_per_generation": 2, "adapt": True}
    assert len(screen["instances"]) == plan.screen_cases == 3 and screen["command"].endswith("--time-limit 5")
    assert screen["timeout"] == 5 * 1.5 + 30


def test_one_goal_level_is_the_objective_and_a_positive_kpi_counts_every_case_alike(tmp_path, harness):
    document = _with(goal={"levels": [{"kpi": "total", "direction": "lower"}]}, guardrails=[])
    config, _ = _compile(tmp_path, harness, document)
    assert config["evaluate"]["score"] == {"objective": "total", "direction": "minimize"}
    assert config["evaluate"]["stages"][1]["normalize"] == "baseline"
    assert "gates" not in config["evaluate"]


def test_levels_carry_their_tolerances(tmp_path, harness):
    config, _ = _compile(tmp_path, harness)
    assert config["evaluate"]["score"] == {"levels": [
        {"kpi": "picked_count", "direction": "maximize", "tolerance": 0.1, "relative": True},
        {"kpi": "penalty", "direction": "minimize"},
    ]}


def test_the_search_and_its_limits(tmp_path, harness):
    config, _ = _compile(tmp_path, harness)
    assert config["search"]["operators"] == OPERATORS and "models" not in config
    assert (config["search"]["children_per_generation"], config["search"]["generations"]) == (6, 9)
    assert config["stop"]["patience"] == 9
    assert config["budget"]["max_full_evals_per_day"] == 9 * 6 + 10
    assert config["search"]["novelty"] == {"behavioural": "off"}
    assert "spread_rounds" not in config["search"], "two goals in order: the spread is measured on one goal only"
    one_goal = _with(goal={"levels": [{"kpi": "total", "direction": "lower"}]}, guardrails=[])
    config, _ = _compile(tmp_path / "one", harness, one_goal)
    assert config["search"]["spread_rounds"] == 2  # 12 combinations of 6 a round, within a third of the 7 rounds


def test_ai_search_help_needs_a_model(tmp_path, harness):
    document = _with(budget={"hours": 1, "ai": {"enabled": True, "max_usd": 3.0}})
    with pytest.raises(HarnessError, match="budget.ai: AI search help is on, and no model is set up"):
        _compile(tmp_path, harness, document)
    models = {"small": {"provider": "fake", "model": "s"}, "strong": {"provider": "fake", "model": "s"}}
    config, _ = _compile(tmp_path, harness, document, models=models)
    assert config["search"]["operators"] == OPERATORS_WITH_AI and config["models"] == models
    assert config["budget"]["max_usd"] == 3.0


def test_study_run_json_holds_everything_static(tmp_path, harness):
    _, study_run = _compile(tmp_path, harness)
    assert study_run["settings"] == {"base": {"threshold": 4.0, "factor": 1.0, "crash": False},
                                     "tuned": ["threshold", "factor"]}
    assert study_run["levers"]["a_values"] == {"lever": "item_values", "table": "items", "column": "value",
                                               "where": "kind = 'a'", "mode": "scale", "code": False, "integer": False}
    assert study_run["levers"]["b_boost"]["code"] is True and study_run["levers"]["b_boost"]["column"] is None
    assert study_run["kpis"]["total"] == {"direction": "lower", "sql": "SELECT total FROM summary"}
    assert study_run["kpis"]["picked_count"] == {"direction": "higher", "measure": True}
    assert study_run["kpis"]["a_value"]["params"] == {"kind": "a"}
    assert study_run["kpis"]["penalty"] == {"direction": "lower", "weighted": {"heavy": 1.0, "a_value": 0.5}}
    assert study_run["constraints"][1] == {"says": "No item above 50", "sql": "SELECT COUNT(*) = 0 FROM items WHERE value > 50"}
    assert study_run["guardrails"] == [{"kpi": "total", "max": 500.0}]
    assert study_run["inputs"] == {"start": "../../inputs/start.json"}
    assert study_run["tables"]["items"]["value"] == "float" and study_run["time_limit_s"] == 5


def test_a_start_outside_the_range_is_refused(tmp_path, harness):
    root = _study_folder(tmp_path)
    (root / "inputs" / "start.json").write_text(json.dumps({"factor": 1.9}), encoding="utf-8")
    document = _with(vary__settings__factor={"tune": True, "low": 0.8, "high": 1.5})
    with pytest.raises(HarnessError, match=r"vary\.settings\.factor: the starting value 1\.9 lies outside the range"):
        compile_study(Study.parse(document), harness, PLAN, root=root)


def test_a_blocked_plan_does_not_compile(tmp_path, harness):
    blocked = make_plan(training=3, test=3, runs_per_case=1, time_limit_s=600, hours=0.2, workers=1)
    with pytest.raises(HarnessError, match="plan: With these choices"):
        _compile(tmp_path, harness, plan=blocked)


def test_a_program_harness_runs_the_runner_under_evolvekit_with_the_program_named(tmp_path, harness):
    program = harness.__class__(**{**harness.__dict__, "application": harness.application.__class__(
        kind="program", label="A solver", probe="{app} --version")})
    config, _ = _compile(tmp_path, program, _with(application__path="C:/Program Files/Solver/solver.exe"))
    assert config["evaluate"]["stages"][1]["command"].startswith(
        '{python} ../../harness/runner.py --app "C:/Program Files/Solver/solver.exe" solve --case {instance}'
    )


def test_write_run_puts_the_config_the_runner_input_and_the_plan_in_the_run_directory(tmp_path, harness):
    root = _study_folder(tmp_path)
    run_dir = write_run(Study.parse(EXAMPLE), harness, PLAN, root, "20260926-1740")
    assert run_dir == root / "runs" / "20260926-1740"
    config = yaml.safe_load((run_dir / "evolvekit.yaml").read_text(encoding="utf-8"))
    assert build_config(config, base_dir=run_dir).final_stage.id == "full"
    assert json.loads((run_dir / "study-run.json").read_text())["harness"] == {"id": "toy", "version": "1.0.0"}
    assert json.loads((run_dir / "plan.json").read_text())["children"] == 6


def test_a_settings_study_spreads_its_archive_over_two_tuned_settings_in_recommended_order(tmp_path):
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["settings"]["threshold"]["recommended"] = 2
    manifest["settings"]["factor"]["recommended"] = 1
    ranked = load_harness(write_toy_harness(tmp_path / "h" / "toy", manifest=manifest))
    assert ranked.recommended == ["factor", "threshold"]
    config, _ = _compile(tmp_path, ranked)
    assert config["search"]["archive"] == {"descriptors": [{"param": "factor", "bins": 4},
                                                           {"param": "threshold", "bins": 4}]}
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    assert [d.param for d in build_config(config, base_dir=run_dir).search.archive.descriptors] == ["factor", "threshold"]


def test_a_recommended_setting_comes_first_then_the_declared_order(tmp_path):
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["settings"]["threshold"].pop("recommended")
    ranked = load_harness(write_toy_harness(tmp_path / "h" / "toy", manifest=manifest))
    config, _ = _compile(tmp_path, ranked)
    assert [d["param"] for d in config["search"]["archive"]["descriptors"]] == ["factor", "threshold"]


def test_without_recommended_settings_the_first_two_declared_become_the_axes(tmp_path, harness):
    document = _with(vary__settings={"crash": {"fixed": False}}, constraints=[])
    config, _ = _compile(tmp_path, harness, document)
    assert [d["param"] for d in config["search"]["archive"]["descriptors"]] == ["a_values", "b_boost"]


# -- every measure the harness declares is kept ----------------------------------


def _on_total():
    return _with(kpis={"total": {"from": "harness"}}, goal={"levels": [{"kpi": "total", "direction": "lower"}]},
                 guardrails=[], constraints=[])


def test_every_other_measure_of_the_harness_is_kept(tmp_path, harness):
    config, study_run = _compile(tmp_path, harness, _on_total())
    assert study_run["kpis"] == {"total": {"direction": "lower", "sql": "SELECT total FROM summary"}}
    assert study_run["kept_kpis"] == {
        "picked_count": {"direction": "higher", "measure": True},
        "value_moved": {"direction": "lower", "sql": harness.kpis["value_moved"].sql},
    }
    assert list(study_run["kept_kpis"]) == ["picked_count", "value_moved"], "in the harness's order"
    assert config["evaluate"]["kept_kpis"] == ["picked_count", "value_moved"]
    assert config["evaluate"]["score"] == {"objective": "total", "direction": "minimize"}
    assert "gates" not in config["evaluate"] and "signature_ignore" not in config["evaluate"]
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    loaded = build_config(config, base_dir=run_dir).evaluate
    assert loaded.kept_kpis == ("picked_count", "value_moved") and loaded.required_kpis == ("total",)
    assert loaded.signature_ignore == ("runtime_s", "complexity", "static_problems")


def test_a_measure_the_study_has_is_not_kept_beside_it(tmp_path, harness):
    config, study_run = _compile(tmp_path, harness)  # total and picked_count are the study's own
    assert list(study_run["kept_kpis"]) == config["evaluate"]["kept_kpis"] == ["value_moved"]
    assert set(study_run["kpis"]) == set(EXAMPLE["kpis"])


def test_a_harness_with_one_measure_keeps_nothing(tmp_path):
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["kpis"] = {"total": manifest["kpis"]["total"]}
    single = load_harness(write_toy_harness(tmp_path / "h" / "toy", manifest=manifest,
                                            templates={"tune": TEMPLATES["tune"]}))
    config, study_run = _compile(tmp_path, single, _on_total())
    assert "kept_kpis" not in study_run and "kept_kpis" not in config["evaluate"]


def test_the_preview_and_the_groups_ask_for_their_own_measures_alone(harness):
    study = Study.parse(_on_total())
    assert "kept_kpis" in runner_input(study, harness, {})
    assert "kept_kpis" not in runner_input(study, harness, {}, kpis={}, guardrails=False)


def test_a_reserved_name_is_not_kept(tmp_path):
    manifest = json.loads(json.dumps(MANIFEST))
    for name in ("solve_s", "guardrail_violation", "runtime_s", "complexity", "static_problems",
                 "total_raw", "x_per_instance", "y_pct_of_baseline"):
        manifest["kpis"][name] = {"label": name, "direction": "lower", "sql": "SELECT 1"}
    odd = load_harness(write_toy_harness(tmp_path / "h" / "toy", manifest=manifest))
    config, study_run = _compile(tmp_path, odd, _on_total())
    assert list(study_run["kept_kpis"]) == config["evaluate"]["kept_kpis"] == ["picked_count", "value_moved"]


# -- a trade-off --------------------------------------------------------------


def test_a_trade_off_compiles_to_the_engine_s_measures(tmp_path, harness):
    document = _with(goal=TRADED, kpis={"picked_count": {"from": "harness"}, "total": {"from": "harness"}})
    config, study_run = _compile(tmp_path, harness, document)
    evaluate = config["evaluate"]
    assert evaluate["score"] == {"measures": [
        {"kpi": "picked_count", "direction": "maximize", "positive": False, "says": "Items picked"},
        {"kpi": "total", "direction": "minimize", "positive": True, "says": "Total",
         "at_worst": {"value": 0.1, "relative": True}},
    ]}
    assert evaluate["stages"][-1]["normalize"] == "none"
    assert evaluate["kept_kpis"] == ["value_moved"] == list(study_run["kept_kpis"]), "the goal's measures are not kept"
    assert evaluate["gates"] == [{"kpi": "guardrail_violation", "max": 0}]
    built = build_config(config, base_dir=tmp_path).evaluate
    assert [m.kpi for m in built.score.measures] == ["picked_count", "total"]
    assert built.required_kpis == ("picked_count", "total", "guardrail_violation")


def test_a_traded_limit_in_the_measure_s_own_units_and_a_measure_of_the_study(tmp_path, harness):
    goal = {"measures": [{"kpi": "total", "direction": "lower", "at_worst": 25}, {"kpi": "heavy", "direction": "lower"},
                         {"kpi": "a_value", "direction": "higher"}]}
    config, _ = _compile(tmp_path, harness, _with(goal=goal))
    assert config["evaluate"]["score"]["measures"] == [
        {"kpi": "total", "direction": "minimize", "positive": True, "says": "Total",
         "at_worst": {"value": 25.0, "relative": False}},
        {"kpi": "heavy", "direction": "minimize", "positive": False, "says": "Weight of the heavy items", "unit": "kg"},
        {"kpi": "a_value", "direction": "maximize", "positive": False, "says": "Value of kind a"},
    ]
    assert "Goal: a trade-off between lowest Total, lowest Weight of the heavy items and highest Value of kind a. " in (
        config["problem"]["description"])


def test_a_traded_measure_with_a_unit_compiles_with_it(tmp_path):
    """Task 4 of plan v2-1d: a measure's own unit (the harness's `unit`) reaches the engine's measures, so the run's
    status words a measure compared in its own units as `tradeoff.json` does; one without a unit compiles as before."""
    import copy

    manifest = copy.deepcopy(MANIFEST)
    manifest["kpis"]["picked_count"]["unit"] = "items"
    harness = load_harness(write_toy_harness(tmp_path / "h", manifest=manifest))
    config, _ = _compile(tmp_path / "s", harness, _with(goal=TRADED, kpis={"picked_count": {"from": "harness"},
                                                                          "total": {"from": "harness"}}))
    measures = config["evaluate"]["score"]["measures"]
    assert measures[0] == {"kpi": "picked_count", "direction": "maximize", "positive": False, "says": "Items picked",
                           "unit": "items"}
    assert "unit" not in measures[1], "no unit: as before"
    assert build_config(config, base_dir=tmp_path).evaluate.score.measures[0].unit == "items"


def test_the_description_says_the_trade_off(tmp_path, harness):
    config, _ = _compile(tmp_path, harness, _with(goal=TRADED))
    assert ("Goal: a trade-off between highest Items picked and lowest Total. The balance between them changes every "
            "round; a gain on one that costs nothing on the others always counts.") in config["problem"]["description"]
    assert "in order of importance" not in config["problem"]["description"]


# -- goals in order, folded into a trade-off of their levels (Task 6 of plan v2-1c) --------------------

FOUR = {"levels": [{"kpi": "picked_count", "direction": "higher", "equal_within": "10 %"},
                   {"kpi": "total", "direction": "lower", "equal_within": 5},
                   {"kpi": "heavy", "direction": "lower", "equal_within": "1 %"},
                   {"kpi": "a_value", "direction": "higher"}]}


def test_a_folded_study_compiles_its_first_three_levels_to_the_engine_s_measures(tmp_path, harness):
    document = _with(goal=FOUR, pick="levels", cases__test=["cases/d.json", "cases/e.json"])
    config, study_run = _compile(tmp_path, harness, document)
    evaluate = config["evaluate"]
    assert evaluate["score"] == {"measures": [
        {"kpi": "picked_count", "direction": "maximize", "positive": False, "says": "Items picked"},
        {"kpi": "total", "direction": "minimize", "positive": True, "says": "Total"},
        {"kpi": "heavy", "direction": "minimize", "positive": False, "says": "Weight of the heavy items", "unit": "kg"},
    ]}, "no at_worst: what may be given up is the order itself"
    assert evaluate["stages"][-1]["normalize"] == "none"
    assert "a_value" in study_run["kpis"] and "a_value" not in json.dumps(evaluate["score"]), "recorded, never traded"
    assert evaluate["kept_kpis"] == list(study_run["kept_kpis"]) == ["value_moved"]
    built = build_config(config, base_dir=tmp_path).evaluate
    assert [m.kpi for m in built.score.measures] == ["picked_count", "total", "heavy"]
    description = config["problem"]["description"]
    assert ("Goal: first highest Items picked, then lowest Total, then lowest Weight of the heavy items; the search "
            "explores the trade-off between them.") in description
    assert "in order of importance" not in description and "The balance between them" not in description


def test_the_same_study_unfolded_compiles_its_levels_as_before(tmp_path, harness):
    config, _ = _compile(tmp_path, harness, _with(goal=FOUR, cases__test=["cases/d.json", "cases/e.json"]))
    assert [level["kpi"] for level in config["evaluate"]["score"]["levels"]] == ["picked_count", "total", "heavy",
                                                                                 "a_value"]
    assert "Goal, in order of importance: highest Items picked (counting as equal within 10 %)" in (
        config["problem"]["description"])


def _pinned(tmp_path, harness, text: str | None = None, **changes):
    """The run's copy of a study folded into a trade-off of its levels, whose `study.yaml` is `text` (as saved,
    when None)."""
    from evolvekit.harness.study import fold, load_study_file, save_study

    document = _with(cases__test=["cases/d.json", "cases/e.json"], **changes)
    root = _study_folder(tmp_path, document)
    save_study(Study.parse(document), root)
    if text is not None:
        (root / "study.yaml").write_text(text, encoding="utf-8", newline="\n")
    study = fold(Study.parse(yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))), harness)
    run_dir = write_run(study, harness, PLAN, root, "r1")
    return root, (run_dir / "study.yaml").read_text(encoding="utf-8"), load_study_file(run_dir / "study.yaml"), study


def test_a_folded_run_s_copy_of_the_study_is_its_file_and_one_line(tmp_path, harness):
    root, pinned, read, study = _pinned(tmp_path, harness)
    assert study.pick == "levels" and read == study
    assert pinned == (root / "study.yaml").read_text(encoding="utf-8") + "pick: levels\n"
    assert "pick:" not in (root / "study.yaml").read_text(encoding="utf-8"), "the study folder's own file stays as it is"


def test_a_file_that_ends_in_a_comment_without_a_line_end_gains_the_line_on_its_own(tmp_path, harness):
    text = yaml.safe_dump(Study.parse(_with(cases__test=["cases/d.json", "cases/e.json"])).to_yaml(), sort_keys=False)
    root, pinned, read, study = _pinned(tmp_path, harness, text + "# my last words")
    assert pinned == text + "# my last words\npick: levels\n" and read == study


def test_a_file_the_line_cannot_be_added_to_is_written_whole(tmp_path, harness):
    """A study written in one flow block: a line after it is no YAML."""
    text = json.dumps(Study.parse(_with(cases__test=["cases/d.json", "cases/e.json"])).to_yaml(), indent=1)
    root, pinned, read, study = _pinned(tmp_path, harness, text)
    assert read == study and read.pick == "levels" and pinned.startswith("study: 1\n")


def test_a_file_that_says_pick_already_is_copied_as_it_is(tmp_path, harness):
    text = yaml.safe_dump({**Study.parse(_with(cases__test=["cases/d.json", "cases/e.json"])).to_yaml(),
                           "pick": "levels"}, sort_keys=False)
    root, pinned, read, study = _pinned(tmp_path, harness, text)
    assert pinned == text and read == study


def test_an_unfolded_study_s_copy_is_its_file(tmp_path, harness):
    root = _study_folder(tmp_path)
    (root / "study.yaml").write_text(yaml.safe_dump(EXAMPLE, sort_keys=False) + "# kept\n", encoding="utf-8")
    run_dir = write_run(Study.parse(EXAMPLE), harness, PLAN, root, "r1")
    assert (run_dir / "study.yaml").read_bytes() == (root / "study.yaml").read_bytes()


def test_a_file_with_an_empty_pick_is_written_whole_and_never_names_pick_twice(tmp_path, harness):
    text = yaml.safe_dump(Study.parse(_with(cases__test=["cases/d.json", "cases/e.json"])).to_yaml(), sort_keys=False)
    root, pinned, read, study = _pinned(tmp_path, harness, text + "pick:\n")
    assert read == study and read.pick == "levels"
    assert pinned.count("pick:") == 1 and pinned.startswith("study: 1\n"), "written whole, one pick"


def _first_draws(run_dir, count=5):
    """What the search's random stream gives first for the run in `run_dir`, as the driver seeds it."""
    from evolvekit.search.driver import _random_stream

    config = build_config(yaml.safe_load((run_dir / "evolvekit.yaml").read_text(encoding="utf-8")), base_dir=run_dir)
    rng = _random_stream(config.search.seed, 0)
    return config.search.seed, [rng.random() for _ in range(count)]


def test_two_runs_of_one_study_get_different_seeds_and_first_draws(tmp_path, harness, monkeypatch):
    monkeypatch.delenv("EVOLVEKIT_SEED")
    root = _study_folder(tmp_path, EXAMPLE)
    study = Study.parse(EXAMPLE)
    first = write_run(study, harness, PLAN, root, "r1")
    second = write_run(study, harness, PLAN, root, "r2")
    one, draws_one = _first_draws(first)
    two, draws_two = _first_draws(second)
    assert one != two and draws_one != draws_two
    for run_dir, seed in ((first, one), (second, two)):  # the run's own record says it
        assert json.loads((run_dir / "study-run.json").read_text(encoding="utf-8"))["seed"] == seed


def test_a_run_compiled_again_with_its_recorded_seed_draws_the_same(tmp_path, harness, monkeypatch):
    monkeypatch.delenv("EVOLVEKIT_SEED")
    root = _study_folder(tmp_path, EXAMPLE)
    study = Study.parse(EXAMPLE)
    seed, draws = _first_draws(write_run(study, harness, PLAN, root, "r1"))
    again = write_run(study, harness, PLAN, root, "r2", seed=seed)
    assert _first_draws(again) == (seed, draws)
    assert (again / "evolvekit.yaml").read_text(encoding="utf-8") == (root / "runs" / "r1" / "evolvekit.yaml").read_text(encoding="utf-8")


def test_compiling_with_seed_1_is_what_it_always_was(tmp_path, harness):
    config, _ = _compile(tmp_path, harness)
    assert config["search"]["seed"] == 1
    assert _compile(tmp_path, harness, seed=1)[0] == config
    assert _compile(tmp_path, harness, seed=7)[0]["search"]["seed"] == 7


def test_the_environment_pins_the_seed_of_a_new_run(tmp_path, harness, monkeypatch):
    from evolvekit.harness.compile import new_seed

    monkeypatch.setenv("EVOLVEKIT_SEED", "42")
    assert new_seed() == 42
    monkeypatch.setenv("EVOLVEKIT_SEED", "zero")
    with pytest.raises(HarnessError, match="EVOLVEKIT_SEED"):
        new_seed()
