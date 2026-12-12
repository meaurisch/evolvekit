"""The cascade of a run that trades measures (`evaluate.score.measures`): the starting
values per stage, the round's score, a value that cannot be compared, what may be
given up (`at_worst`), and twins.

Two stages (a screen and the full cases) of two runs each. A combination's settings
*are* its results (`cs`, `ss`: cost and speed at the screen; `cf`, `sf`: on the full
cases), so every number below is derived by hand. All data is made up.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest

from evolvekit.candidate import SEED_OPERATOR, Candidate, splice_block
from evolvekit.config import build_config
from evolvekit.evaluate import stages
from evolvekit.evaluate.balance import BALANCE_FILE, Balance, BalanceBook
from evolvekit.evaluate.cascade import Cascade
from evolvekit.evaluate.process import BoundedRun
from evolvekit.evaluate.tradeoff import MeasureNoise, margin_of
from evolvekit.stats import t_scale

COST = {"kpi": "cost", "direction": "minimize", "positive": True, "says": "waiting time"}
SPEED = {"kpi": "speed", "direction": "maximize", "positive": True, "says": "deliveries per hour"}
DRIFT = {**SPEED, "positive": False, "says": "drift"}
START = {"cs": 10.0, "ss": 8.0, "cf": 100.0, "sf": 50.0}


class World:
    """The program: what a run of a stage reports of the settings, and how the runs spread."""

    def __init__(self):
        self.apart = {}
        """Per measure, how far the two runs lie from their mean."""
        self.says: dict[str, float] = {}
        """What every run reports of a measure, instead of the settings'."""
        self.drift = 0.0
        """Added once more with every run: the same program on the same seed gives other numbers."""
        self.runs = 0

    def run(self, argv, *, stdout_path: Path, stderr_path: Path, **_):
        stage, seed, *flags = argv[1:]
        case = Path(flags.pop(0)).stem if len(flags) % 2 else ""  # a stage that runs per case
        p = {flag[2:]: float(value) for flag, value in zip(flags[::2], flags[1::2])}
        self.runs += 1
        side = 1 if int(seed) % 2 == 0 else -1
        said = {"cost": p["cs" if stage == "screen" else "cf"], "speed": p["ss" if stage == "screen" else "sf"]}
        said = {kpi: value + side * self.apart.get(kpi, 0.0) + self.drift * self.runs for kpi, value in said.items()}
        share = {"small": 0.5, "large": 1.5}.get(case, 1.0)  # the two cases' mean is the setting
        said = {**{kpi: value * share for kpi, value in said.items()}, **self.says}
        crashed = case == "large" and said["speed"] < 0
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
        stdout_path.write_text("" if crashed else json.dumps({**said, "trucks": 4}), encoding="utf-8")
        stderr_path.write_text("", encoding="utf-8")
        return BoundedRun(3 if crashed else 0, False, 0.0)

    @staticmethod
    def configured(candidate_path: Path, timeout: float):
        module: dict = {}
        exec(compile(candidate_path.read_text(encoding="utf-8"), "candidate", "exec"), module)
        return module["configure"](), None


@pytest.fixture
def world(monkeypatch):
    made = World()
    monkeypatch.setattr(stages, "run_bounded", made.run)
    monkeypatch.setattr(stages, "_resolve_parameters", World.configured)
    return made


def a_config(tmp_path, measures=(COST, SPEED), *, start=START, promote=None, seeds=2, cases=(), **evaluate):
    def stage(name, **extra):
        per_case = {"instances": list(cases)} if cases and name == "full" else {}
        return {"id": name, "kind": "command", "kpis_from": "stdout", "timeout": 60, "seeds": seeds,
                "command": f"solver {name} {{seed}} {'{instance} ' if per_case else ''}{{params}}", **per_case, **extra}

    score = {"measures": list(measures)} if measures else {"objective": "cost", "direction": "minimize"}
    return build_config({
        "problem": {"description": "made up", "parameters": {
            name: {"type": "float", "low": -1000.0, "high": 1000.0, "default": value} for name, value in start.items()
        }},
        "evaluate": {
            "stages": [{"id": "static", "kind": "builtin-static"},
                       stage("screen", promote=promote or {"top_k_per_generation": 9}), stage("full")],
            "score": score, "cache": False, **evaluate,
        },
        "search": {"operators": {"param_lhs": 1.0}, "seed": 7},
    }, base_dir=tmp_path)


def a_cascade(tmp_path, config, **kw):
    return Cascade(config, work_dir=tmp_path / "run" / "work", **kw)


def settled(cid, generation=1, operator="param_lhs", *, config, start=START, **settings):
    problem = config.problem
    block = problem.parameters.render_block({**start, **settings})
    source = splice_block(problem.skeleton_source(), block, problem.block_start, problem.block_end)
    return Candidate(id=cid, generation=generation, block=block, source=source, operator=operator)


def seeded(cascade, cid="seed", start=START, **settings):
    candidate = settled(cid, 0, SEED_OPERATOR, config=cascade.config, start=start, **settings)
    return cascade.evaluate_generation([candidate])[cid]


def tried(cascade, *names, generation=1, start=START, **settings):
    """The results of one round of combinations with these settings (the only one's, when one is named)."""
    each = {name: settings.get(name, settings) for name in names}
    found = cascade.evaluate_generation(
        [settled(name, generation, config=cascade.config, start=start, **each[name]) for name in names])
    return found[names[0]] if len(names) == 1 else found


ROUND = Balance(1, {"cost": 0.75, "speed": 0.25}, {"cost": (0.0, 0.5), "speed": (0.0, 0.25)})


def under(cascade, balance=ROUND):
    cascade.book.current = balance
    return cascade


def on_disk(tmp_path):
    return json.loads((tmp_path / "run" / "work" / BALANCE_FILE).read_text(encoding="utf-8"))


# -- the book, the starting point, the score -------------------------------------


def test_a_run_of_one_measure_has_no_book_and_no_new_key_on_a_row(world, tmp_path):
    cascade = a_cascade(tmp_path, a_config(tmp_path, measures=None))
    result = seeded(cascade)
    assert cascade.book is None and cascade.noise.book is None
    assert result.stage_measures == {}
    assert not (tmp_path / "run" / "work" / BALANCE_FILE).exists()
    row = settled("c1", config=cascade.config).to_record()
    assert "stage_measures" not in row and "balance_round" not in row
    assert set(result.behaviour_values["full"]) == {"kpis", "vectors", "score"}


def test_a_candidate_keeps_its_measures_per_stage_and_its_round_on_its_row_and_back(world, tmp_path):
    candidate = settled("c1", config=a_config(tmp_path))
    assert candidate.stage_measures == {} and candidate.balance_round is None
    candidate.stage_measures, candidate.balance_round = {"full": {"cost": 1.0, "speed": 2.0}}, 3
    row = json.loads(json.dumps(candidate.to_record()))
    assert row["stage_measures"] == {"full": {"cost": 1.0, "speed": 2.0}} and row["balance_round"] == 3
    again = Candidate.from_record(row)
    assert again.stage_measures == candidate.stage_measures and again.balance_round == 3


def test_the_starting_point_scores_0_at_every_stage_and_writes_its_values_there(world, tmp_path):
    cascade = a_cascade(tmp_path, a_config(tmp_path))
    result = seeded(cascade)
    assert result.score == 0.0 and result.stage_scores == {"screen": 0.0, "full": 0.0}
    assert result.public_score == 0.0 and result.ranking_score == 0.0 and result.penalty_total == 0.0
    assert result.competes and result.gated is None
    starts = {"screen": {"cost": 10.0, "speed": 8.0}, "full": {"cost": 100.0, "speed": 50.0}}
    assert result.stage_measures == starts
    assert on_disk(tmp_path)["starts"] == starts


def test_the_book_of_a_resumed_run_is_read_back_and_is_the_noise_s(world, tmp_path):
    config = a_config(tmp_path)
    first = a_cascade(tmp_path, config)
    seeded(first)
    resumed = a_cascade(tmp_path, config)
    assert isinstance(resumed.book, BalanceBook) and resumed.noise.book is resumed.book
    assert resumed.book.starts == first.book.starts and resumed.book.seed == 7
    assert [(m.kpi, m.direction) for m in resumed.book.measures] == [("cost", "lower"), ("speed", "higher")]


def test_a_second_starting_point_replaces_the_values_of_the_first(world, tmp_path):
    cascade = a_cascade(tmp_path, a_config(tmp_path))
    seeded(cascade)
    again = seeded(cascade, "seed2", cs=20.0, cf=150.0)
    assert again.score == 0.0
    assert on_disk(tmp_path)["starts"] == {"screen": {"cost": 20.0, "speed": 8.0}, "full": {"cost": 150.0, "speed": 50.0}}


def test_a_score_is_of_the_stage_s_own_start_and_the_round_s_ranges(world, tmp_path):
    cascade = a_cascade(tmp_path, a_config(tmp_path))
    seeded(cascade)
    under(cascade)
    result = tried(cascade, "c1", cs=8.0, ss=7.0, cf=80.0, sf=60.0)
    # The screen: cost 10 -> 8 is +log(1.25), speed 8 -> 7 is -log(8/7), a loss: times its weight.
    f_cost, f_speed = math.log(10 / 8) / 0.5, math.log(7 / 8) / 0.25
    screen = min(f_cost / 0.75, f_speed * 0.25) + 0.05 * (f_cost + f_speed)
    f_cost, f_speed = math.log(100 / 80) / 0.5, math.log(60 / 50) / 0.25
    full = min(f_cost / 0.75, f_speed / 0.25) + 0.05 * (f_cost + f_speed)
    assert screen < 0 < full
    assert result.stage_scores == {"screen": pytest.approx(screen), "full": pytest.approx(full)}
    assert result.score == result.public_score == result.ranking_score == pytest.approx(full)
    assert result.penalty_total == 0.0 and result.penalty_terms == {}
    assert result.stage_measures == {"screen": {"cost": 8.0, "speed": 7.0}, "full": {"cost": 80.0, "speed": 60.0}}
    assert result.kpis["cost"] == 80.0, "the merged measures are the full cases'"


def test_the_round_s_score_is_what_the_screen_promotes_by(world, tmp_path):
    cascade = under_seeded(world, tmp_path, promote={"top_k_per_generation": 1})
    found = tried(cascade, "slow", "fast", generation=1, **{
        "slow": {"cs": 9.0, "ss": 9.0}, "fast": {"cs": 9.9, "ss": 12.0}})
    assert found["slow"].stage_scores["screen"] > found["fast"].stage_scores["screen"]
    assert "full" in found["slow"].stages_reached and "full" not in found["fast"].stages_reached
    assert found["fast"].stage_measures == {"screen": {"cost": 9.9, "speed": 12.0}}

    cascade.book.current = Balance(2, {"cost": 0.25, "speed": 0.75}, ROUND.ranges)
    found = tried(cascade, "slow2", "fast2", generation=2, **{
        "slow2": {"cs": 9.0, "ss": 8.8}, "fast2": {"cs": 9.85, "ss": 12.1}})
    # 0.21 / 0.25 = 0.84 against 0.38 / 0.75 = 0.51; and 0.030 / 0.25 = 0.12 against 1.66 / 0.75.
    assert "full" in found["slow2"].stages_reached
    assert "full" not in found["fast2"].stages_reached


def under_seeded(world, tmp_path, balance=ROUND, start=START, log=None, on_event=None, **config):
    cascade = a_cascade(tmp_path, a_config(tmp_path, start=start, **config), log=log, on_event=on_event)
    assert seeded(cascade, start=start).competes
    return under(cascade, balance)


def test_the_promotion_band_is_twice_the_sd_of_the_round_s_score_widened_to_student_s_t(world, tmp_path):
    world.apart = {"cost": 0.5, "speed": 0.2}
    cascade = under_seeded(world, tmp_path)
    tried(cascade, "c1", cs=8.0)
    score = cascade.config.evaluate.score
    cascade.noise.set_repeatable("screen", False)
    sd, df = cascade.noise.score_sd("screen", score, 2), cascade.noise.score_df("screen", score)
    assert sd > 0 and df == 2, "two candidates of two runs"
    assert cascade._noise_margin("screen", 2) == pytest.approx(2 * sd * t_scale(math.sqrt(2.0), 2))
    cascade.book.current = None
    assert cascade._noise_margin("screen", 2) == 0.0


def test_a_starting_point_evaluated_under_a_balance_before_its_full_values_are_known_scores_0(world, tmp_path):
    cascade = under(a_cascade(tmp_path, a_config(tmp_path)))
    result = seeded(cascade)
    assert result.stage_scores["screen"] == 0.0 and result.last_failure is None
    assert result.stage_measures["screen"] == {"cost": 10.0, "speed": 8.0}


# -- a value that cannot be compared ------------------------------------------------


@pytest.mark.parametrize("value, said", [(0.0, "0"), (-2.5, "-2.5")])
def test_a_positive_measure_at_0_or_below_is_a_failed_combination_with_a_sentence(world, tmp_path, value, said):
    events = []
    cascade = under_seeded(world, tmp_path, on_event=lambda type, **fields: events.append((type, fields)))
    events.clear()
    result = tried(cascade, "c1", cs=9.9, sf=value)
    assert result.last_failure == (
        f"stage full: speed is {said} on the stage's cases, and the measure is declared positive")
    assert result.score == cascade.config.evaluate.failure_score and math.isfinite(result.score)
    assert not result.competes and result.gated is None and not result.rejected
    assert result.stages_reached == ["static", "screen"] and set(result.stage_measures) == {"screen"}
    failed = {f["stage"]: f["failed"] for type, f in events if type == "stage_finished"}
    assert failed == {"screen": 0, "full": 1}, "counted as a failure of the stage"
    assert "c1" not in cascade.signatures.values["full"]


def test_a_failed_screen_never_reaches_the_full_cases(world, tmp_path):
    result = tried(under_seeded(world, tmp_path), "c1", cs=-1.0)
    assert result.last_failure.startswith("stage screen: cost is -1 on the stage's cases")
    assert result.stages_reached == ["static"] and result.stage_measures == {}


def test_a_measure_that_is_not_declared_positive_may_be_0_or_below(world, tmp_path):
    cascade = under_seeded(world, tmp_path, measures=(COST, DRIFT))
    result = tried(cascade, "c1", cs=9.9, sf=-3.0)
    assert result.last_failure is None
    f_speed = (-3.0 - 50.0) / 0.25
    assert result.score == pytest.approx(f_speed * 0.25 + 0.05 * f_speed)


def test_a_starting_point_at_0_at_the_screen_is_no_failure_and_neither_is_a_child_that_ties_it(world, tmp_path):
    """Review focus 2: no logarithm at the screen; the gain is the first order at the full cases' value, 50."""
    start = {**START, "ss": 0.0}
    cascade = under_seeded(world, tmp_path, start=start)
    tie = tried(cascade, "tie", start=start, cs=9.0)
    assert tie.last_failure is None
    assert tie.stage_scores["screen"] == pytest.approx(0.0 + 0.05 * math.log(10 / 9) / 0.5), "a tie on speed: 0"
    below = tried(cascade, "below", generation=2, start=start, cs=9.0, ss=-5.0)
    f_speed = (-5.0 / 50.0) / 0.25
    assert below.last_failure is None
    assert below.stage_scores["screen"] == pytest.approx(f_speed * 0.25 + 0.05 * (math.log(10 / 9) / 0.5 + f_speed))


def test_the_starting_point_s_own_0_on_the_full_cases_makes_the_unit_a_difference_and_fails_nobody(world, tmp_path):
    start = {**START, "sf": 0.0}
    cascade = under_seeded(world, tmp_path, start=start)
    result = tried(cascade, "c1", start=start, cf=90.0, sf=-1.0, ss=-1.0)
    assert result.last_failure is None
    f_cost, f_speed = math.log(100 / 90) / 0.5, -1.0 / 0.25
    assert result.stage_scores["full"] == pytest.approx(f_speed * 0.25 + 0.05 * (f_cost + f_speed))


def test_a_stage_the_starting_point_has_no_values_of_fails_the_combination_and_does_not_raise(world, tmp_path):
    cascade = under_seeded(world, tmp_path)
    del cascade.book.starts["screen"]
    result = tried(cascade, "c1", cs=8.0)
    assert result.last_failure == (
        "stage screen: the starting point has no values of the goal's measures on the stage's cases, so nothing can "
        "be compared with it")


@pytest.mark.parametrize("says, named", [
    ({"speed": 1e308}, "speed is 1e+308"),
    ({"speed": -1e308}, "speed is -1e+308"),
    ({"speed": 1e308, "cost": 1e308}, "cost is 1e+308"),  # +inf and -inf together
])
def test_a_value_whose_score_no_number_holds_is_a_failed_combination_with_a_sentence(world, tmp_path, says, named):
    toll = {**COST, "positive": False}
    cascade = under_seeded(world, tmp_path, measures=(toll, DRIFT), seeds=1)
    world.says = says
    result = tried(cascade, "c1")
    start = "8" if named.startswith("speed") else "10"
    assert result.last_failure == (
        f"stage screen: {named} on the stage's cases, which cannot be compared with the starting point's {start}")
    assert result.score == cascade.config.evaluate.failure_score and not result.competes
    assert result.stage_measures == {} and result.stage_scores == {}


# -- what may be given up (`at_worst`) ---------------------------------------------


def given(measure, value, relative=False):
    return {**measure, "at_worst": {"value": value, "relative": relative}}


@pytest.mark.parametrize("measures, inside, outside, said", [
    ((given(COST, 0.1, True), SPEED), {"cs": 10.99}, {"cs": 11.01}, "gives up more than 10 % on waiting time"),
    ((given(COST, 3), SPEED), {"cs": 12.99}, {"cs": 13.01}, "gives up more than 3 on waiting time"),
    ((COST, given(SPEED, 0.25, True)), {"ss": 6.01}, {"ss": 5.99}, "gives up more than 25 % on deliveries per hour"),
    ((COST, given(SPEED, 1.5)), {"ss": 6.51}, {"ss": 6.49}, "gives up more than 1.5 on deliveries per hour"),
    ((COST, given(DRIFT, 0.5, True)), {"ss": 4.01}, {"ss": 3.99}, "gives up more than 50 % on drift"),
    ((COST, given(DRIFT, 9)), {"ss": -0.99}, {"ss": -1.01}, "gives up more than 9 on drift"),
    ((given({**COST, "says": ""}, 0.1, True), SPEED), {"cs": 10.99}, {"cs": 11.01}, "gives up more than 10 % on cost"),
])
def test_what_gives_up_too_much_at_the_screen_is_gated_against_the_screen_s_own_start(
    world, tmp_path, measures, inside, outside, said
):
    cascade = under_seeded(world, tmp_path, measures=measures)
    found = tried(cascade, "in", "out", **{"in": inside, "out": {**outside, "cf": 90.0}})
    assert found["in"].gated is None and "full" in found["in"].stages_reached
    out = found["out"]
    assert out.gated == said
    assert out.stages_reached == ["static", "screen"] and not out.competes
    assert out.last_failure is None and not out.rejected
    assert out.score == out.stage_scores["screen"] < 0, "it keeps its score for the record"


def test_what_gives_up_too_much_on_the_full_cases_is_gated_there(world, tmp_path):
    cascade = under_seeded(world, tmp_path, measures=(given(COST, 0.1, True), SPEED))
    found = tried(cascade, "in", "out", **{"in": {"cs": 9.9, "cf": 109.9}, "out": {"cs": 9.8, "cf": 110.1}})
    assert found["in"].gated is None and found["in"].competes
    assert found["out"].gated == "gives up more than 10 % on waiting time"
    assert found["out"].stages_reached == ["static", "screen", "full"] and not found["out"].competes
    assert set(found["out"].stage_measures) == {"screen", "full"}


def test_an_evaluate_gate_is_said_before_what_is_given_up(world, tmp_path):
    cascade = under_seeded(world, tmp_path, measures=(given(COST, 0.1, True), SPEED), gates=[{"kpi": "cost", "max": 120}])
    found = tried(cascade, "a", "b", **{"a": {"cs": 9.9, "cf": 130.0}, "b": {"cs": 9.8, "cf": 115.0}})
    assert found["a"].gated == "cost = 130 > 120"
    assert found["b"].gated == "gives up more than 10 % on waiting time"


def test_the_starting_point_gives_up_nothing_not_even_on_a_second_evaluation(world, tmp_path):
    cascade = under_seeded(world, tmp_path, measures=(given(COST, 0.1, True), SPEED))
    again = seeded(cascade, "seed2", cs=99.0, cf=999.0)
    assert again.gated is None and again.competes


def noisy(cascade, **sds):
    """The run's noise as the gate asks for it: an sd per `<stage>_<measure>`, with 10 degrees of freedom."""
    cascade.noise.sd = lambda key, kpi: sds.get(f"{key}_{kpi}", 0.0)
    cascade.noise.df = lambda key, kpi: 10.0 if sds.get(f"{key}_{kpi}", 0.0) > 0 else math.inf


def test_a_loss_inside_the_margin_of_the_stage_s_own_noise_is_not_gated(world, tmp_path):
    """One run's cost varies by 0.2 at the screen, 2 % of the 10 there: the margin is in units of the screen's own
    start (of the 100 on the full cases it would be a tenth of that), and over the stage's two runs."""
    cascade = under_seeded(world, tmp_path, measures=(given(COST, 0.1, True), SPEED))
    noisy(cascade, screen_cost=0.2)
    margin = margin_of(MeasureNoise(0.02, 10.0), 2)
    assert margin == pytest.approx(2 * 0.02 / math.sqrt(2) * margin_of(MeasureNoise(1.0, 10.0), 1) / 2)
    edge = 10.0 * 1.1 * math.exp(margin)
    found = tried(cascade, "in", "out", **{"in": {"cs": edge - 1e-6}, "out": {"cs": edge + 1e-6}})
    assert edge > 11.2
    assert found["in"].gated is None
    assert found["out"].gated == "gives up more than 10 % on waiting time"


def test_the_screen_s_noise_says_nothing_of_the_full_cases(world, tmp_path):
    cascade = under_seeded(world, tmp_path, measures=(given(COST, 0.1, True), SPEED))
    noisy(cascade, screen_cost=5.0)
    assert tried(cascade, "c1", cs=12.0, cf=110.1).gated == "gives up more than 10 % on waiting time"
    noisy(cascade, full_cost=2.0)
    assert tried(cascade, "c2", generation=2, cf=110.2).gated is None


def test_where_the_stage_s_start_is_below_0_the_limit_and_the_noise_are_of_the_full_cases_size(world, tmp_path):
    """Screen speed starts at -4, the full cases' at 50: the gain is (v + 4) / 50, 25 % of 4 is 1 unit, and 0.1 of
    noise is 0.1 / 50."""
    start = {**START, "ss": -4.0}
    cascade = under_seeded(world, tmp_path, start=start, measures=(COST, given(SPEED, 0.25, True)))
    noisy(cascade, screen_speed=0.1)
    edge = -5.0 - 50.0 * margin_of(MeasureNoise(0.1 / 50.0, 10.0), 2)
    found = tried(cascade, "in", "out", start=start, **{"in": {"ss": edge + 1e-6}, "out": {"ss": edge - 1e-6}})
    assert found["in"].gated is None
    assert found["out"].gated == "gives up more than 25 % on deliveries per hour"


def test_a_share_of_0_is_not_applied_and_is_said_once_per_stage(world, tmp_path):
    start, said = {**START, "ss": 0.0}, []
    measures = (given(COST, 0.1, True), given(SPEED, 0.1, True))
    cascade = under_seeded(world, tmp_path, start=start, measures=measures, log=said.append)
    said.clear()
    found = tried(cascade, "a", "b", start=start, **{"a": {"ss": -3.0}, "b": {"ss": -4.0, "cs": 12.0}})
    tried(cascade, "c", generation=2, start=start, ss=-5.0)
    assert found["a"].gated is None and "full" in found["a"].stages_reached
    assert found["b"].gated == "gives up more than 10 % on waiting time", "the other limit stands"
    assert [line for line in said if "limit" in line] == [
        "stage screen: the limit on deliveries per hour could not be read because the starting point has the value 0"]


def test_the_noise_is_read_only_of_a_measure_that_has_a_limit(world, tmp_path):
    cascade, asked = under_seeded(world, tmp_path, measures=(COST, given(SPEED, 0.5, True))), []
    cascade.noise.df = lambda key, kpi: asked.append(kpi) or math.inf
    tried(cascade, "c1", cs=9.0, cf=90.0)
    assert asked == ["speed", "speed"], "once per stage"


def test_a_number_given_up_is_applied_at_a_start_of_0(world, tmp_path):
    start, said = {**START, "ss": 0.0}, []
    cascade = under_seeded(world, tmp_path, start=start, measures=(COST, given(SPEED, 2)), log=said.append)
    found = tried(cascade, "in", "out", start=start, **{"in": {"ss": -1.99}, "out": {"ss": -2.01}})
    assert found["in"].gated is None
    assert found["out"].gated == "gives up more than 2 on deliveries per hour"
    assert not [line for line in said if "limit" in line]


# -- twins ---------------------------------------------------------------------------


def wall_clock(world, cost=0.0, speed=0.0):
    """Runs that differ by seed and, in the seventh digit, by run: not repeatable."""
    world.apart, world.drift = {"cost": cost, "speed": speed}, 1e-7


def noisy_run(world, tmp_path, cost=0.1, speed=0.0, **config):
    wall_clock(world, cost, speed)
    cascade = under_seeded(world, tmp_path, **config)
    assert cascade.noise.repeatable("screen") is False
    return cascade


def test_within_the_noise_and_no_better_on_any_measure_is_a_twin_whatever_the_stored_score(world, tmp_path):
    cascade = noisy_run(world, tmp_path, cost=0.1, speed=0.1)
    index = cascade.signatures.values["screen"]
    assert index["seed"].measures == {"cost": pytest.approx(10.0, abs=1e-4), "speed": pytest.approx(8.0, abs=1e-4)}
    index["seed"] = replace(index["seed"], score=-1e9)  # of another balance: not "at least as good"
    result = tried(cascade, "c1", cs=10.02, ss=7.98)
    assert result.behaviour_twin_id == "seed"
    assert result.reject_reason == "behavioural duplicate of seed at stage screen"


@pytest.mark.parametrize("ahead", [{"cs": 9.98, "ss": 7.9}, {"cs": 10.1, "ss": 8.02}])
def test_ahead_on_one_measure_is_no_twin_whatever_the_stored_score(world, tmp_path, ahead):
    cascade = noisy_run(world, tmp_path, cost=0.1, speed=0.1)
    index = cascade.signatures.values["screen"]
    index["seed"] = replace(index["seed"], score=1e9)
    result = tried(cascade, "c1", cf=90.0, **ahead)
    assert result.stage_scores["screen"] < 0, "behind by the round's score, and still no twin"
    assert result.behaviour_twin_id is None and result.competes


def test_the_noise_of_any_goal_measure_makes_a_stage_noisy(world, tmp_path):
    """The first measure is exact; only the second varies. The exact rule would never find a twin here."""
    world.apart, world.drift = {"cost": 0.0, "speed": 0.1}, 0.0
    cascade = under_seeded(world, tmp_path)
    cascade.noise.set_repeatable("screen", False)
    assert cascade.noise.sd("screen", "cost") == 0.0 and cascade.noise.sd("screen", "speed") > 0
    assert tried(cascade, "c1", ss=7.98, cf=90.0).behaviour_twin_id == "seed"


def test_an_entry_is_kept_with_its_stage_s_measures_and_a_row_brings_them_back(world, tmp_path):
    from evolvekit.evaluate.signature import Behaviour

    cascade = noisy_run(world, tmp_path, cost=0.1, speed=0.1)
    result = tried(cascade, "c1", cs=8.0, cf=90.0)
    kept = result.behaviour_values
    assert kept["screen"]["measures"] == result.stage_measures["screen"]
    assert kept["full"]["measures"] == result.stage_measures["full"]
    for stage in ("screen", "full"):
        assert Behaviour.from_json(json.loads(json.dumps(kept[stage]))) == cascade.signatures.values[stage]["c1"]


def test_on_a_repeatable_stage_a_twin_is_exact(world, tmp_path):
    cascade = under_seeded(world, tmp_path)
    assert cascade.noise.repeatable("screen") is True
    twin = tried(cascade, "c1")
    assert twin.behaviour_twin_id == "seed" and twin.stages_reached == ["static", "screen"]
    assert tried(cascade, "c2", generation=2, cs=10.001, cf=100.001).behaviour_twin_id is None


def test_a_twin_s_measures_are_kept_like_anyone_s(world, tmp_path):
    assert tried(under_seeded(world, tmp_path), "c1").stage_measures == {"screen": {"cost": 10.0, "speed": 8.0}}


def test_a_goal_measure_is_hashed_at_nine_digits_whatever_the_digits_of_the_others(world, tmp_path):
    """At three digits 9.998 reads 10.0: a child ahead on a goal measure would be a twin of what it is ahead of."""
    cascade = under_seeded(world, tmp_path, signature_digits=3)
    assert cascade.noise.repeatable("screen") is True
    assert tried(cascade, "ahead", cs=9.998, cf=90.0).behaviour_twin_id is None
    same = tried(cascade, "same", generation=2, cs=10.0 - 1e-12)
    assert same.kpis["cost"] != 10.0 and same.behaviour_twin_id == "seed"


# -- a stage that runs per case ----------------------------------------------------------

CASES = ["small.json", "large.json"]


def per_case(world, tmp_path, **config):
    for name in CASES:
        (tmp_path / name).write_text("{}", encoding="utf-8")
    return under_seeded(world, tmp_path, cases=CASES, **config)


def test_a_stage_that_runs_per_case_is_scored_by_its_means(world, tmp_path):
    result = tried(per_case(world, tmp_path), "c1", cs=9.0, cf=80.0, sf=60.0)
    f_cost, f_speed = math.log(100 / 80) / 0.5, math.log(60 / 50) / 0.25
    assert result.stage_measures["full"] == {"cost": 80.0, "speed": 60.0}
    assert result.score == pytest.approx(min(f_cost / 0.75, f_speed / 0.25) + 0.05 * (f_cost + f_speed))
    assert result.behaviour_values["full"]["vectors"]["cost_per_instance"] == [40.0, 120.0]


def test_the_margin_of_a_stage_that_runs_per_case_is_of_the_noise_of_its_mean(world, tmp_path):
    cascade = per_case(world, tmp_path, measures=(given(COST, 0.1, True), SPEED))
    noisy(cascade, full_cost=2.0)
    edge = 110.0 * math.exp(margin_of(MeasureNoise(0.02, 10.0), 2))
    found = tried(cascade, "in", "out", **{"in": {"cs": 9.9, "cf": edge - 1e-6}, "out": {"cs": 9.8, "cf": edge + 1e-6}})
    assert found["in"].gated is None and found["in"].competes
    assert found["out"].gated == "gives up more than 10 % on waiting time"


def test_a_twin_on_a_stage_that_runs_per_case_is_within_the_noise_of_every_case_and_no_better(world, tmp_path):
    wall_clock(world, 1.0, 1.0)
    cascade = per_case(world, tmp_path)
    assert cascade.noise.repeatable("full") is False
    twin = tried(cascade, "twin", cs=5.0, cf=100.2, sf=49.8)
    assert twin.reject_reason == "behavioural duplicate of seed at stage full"
    ahead = tried(cascade, "ahead", generation=2, cs=4.0, cf=99.8, sf=49.8)
    assert ahead.behaviour_twin_id is None and ahead.competes


def test_a_case_that_fails_leaves_no_values_of_its_stage(world, tmp_path):
    result = tried(per_case(world, tmp_path), "c1", cs=9.0, sf=-1.0)
    assert result.last_failure.startswith("stage full: ") and not result.competes
    assert set(result.stage_measures) == {"screen"} and set(result.stage_scores) == {"screen"}


# -- a goal measure in `signature_ignore` -----------------------------------------------


def test_goal_measures_are_never_ignored(tmp_path):
    ignore = ["speed", "speed_per_instance", "runtime_s"]
    traded = a_config(tmp_path, signature_ignore=ignore).evaluate
    assert traded.signature_ignore == tuple(ignore), "as written"
    assert traded.ignored_kpis == ("runtime_s",)
    alone = a_config(tmp_path, measures=None, signature_ignore=ignore).evaluate
    assert alone.ignored_kpis == tuple(ignore)


def test_a_goal_measure_in_the_ignore_list_is_scored_kept_gated_and_compared(world, tmp_path):
    """Review focus 4."""
    cascade = under_seeded(world, tmp_path, measures=(COST, given(SPEED, 0.5, True)), signature_ignore=["speed", "trucks"])
    apart = tried(cascade, "apart", ss=7.0, sf=49.0)
    assert apart.behaviour_twin_id is None, "the same but for the ignored measure is another behaviour"
    assert apart.stage_measures["screen"] == {"cost": 10.0, "speed": 7.0}
    assert apart.behaviour_values["screen"]["kpis"] == {"cost": 10.0, "speed": 7.0}
    f_speed = math.log(7 / 8) / 0.25
    assert apart.stage_scores["screen"] == pytest.approx(f_speed * 0.25 + 0.05 * f_speed)
    assert tried(cascade, "same", generation=2, ss=7.0).behaviour_twin_id == "apart"
    assert tried(cascade, "low", generation=2, ss=3.0).gated == "gives up more than 50 % on deliveries per hour"


def test_a_goal_measure_in_the_ignore_list_that_varies_makes_the_stage_not_repeatable(world, tmp_path, monkeypatch):
    real = world.run

    def varying(argv, **kw):
        found = real(argv, **kw)
        said = json.loads(kw["stdout_path"].read_text(encoding="utf-8"))
        kw["stdout_path"].write_text(json.dumps({**said, "speed": said["speed"] + 1e-3 * world.runs}), encoding="utf-8")
        return found

    monkeypatch.setattr(stages, "run_bounded", varying)
    ignore = {"signature_ignore": ["speed"]}
    traded = a_cascade(tmp_path / "a", a_config(tmp_path, **ignore))
    seeded(traded)
    assert traded.noise.repeatable("screen") is False
    alone = a_cascade(tmp_path / "b", a_config(tmp_path, measures=None, **ignore))
    seeded(alone)
    assert alone.noise.repeatable("screen") is True, "as ever"
