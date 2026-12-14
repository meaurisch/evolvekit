"""Picks: the roles of a point of a trade-off, the plan of a pick, the ledger as it is read
(`evolvekit/harness/picks.py`). All data is made up; one toy study runs once, and the tests read copies of it."""

from __future__ import annotations

import json
import math
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from evolvekit import confirm
from evolvekit.evaluate import tradeoff
from evolvekit.evaluate.tradeoff import Goal, Level, Measure, MeasureNoise, Start
from evolvekit.harness import HarnessError, execute, memory, picks, rerank
from evolvekit.harness.execute import read_job, run_study, study_harness
from evolvekit.harness.picks import LedgerUnreadable, PickPlan, PickRefused, Role, allowance, plan_pick, prefill
from evolvekit.harness.study import load_study, save_study
from evolvekit.ledger import read_jsonl
from test_tradeoff_study import CAPPED, LOWER_TOTAL, MORE_PICKED, a_home, a_study

pytestmark = pytest.mark.usefixtures("search_as_recorded")  # the trade-offs here are counted in

COST = Measure("cost", "lower", "cost", "EUR", True)
RATE = Measure("rate", "higher", "deliveries per hour", "1/h", True)
WAIT = Measure("wait", "lower", "waiting time", "h", False)
START = Start("g000-c0000", {"cost": 200.0, "rate": 50.0, "wait": 0.0})
GAIN, LOSE = Role("must_gain"), lambda value, relative=True: Role("may_lose", value, relative)


# -- roles ------------------------------------------------------------------------------


@pytest.mark.parametrize("role, words", [
    (Role("must_gain"), "cost must improve"),
    (Role("may_lose", 0.03), "cost may worsen by up to 3 %"),
    (Role("may_lose", 0.025), "cost may worsen by up to 2.5 %"),
    (Role("may_lose", 0.5, False), "cost may worsen by up to 0.5 h"),
    (Role("report"), "cost is only shown, not judged"),
])
def test_a_role_in_words_and_through_json(role, words):
    assert role.words("cost", "h") == words
    assert Role.from_json(json.loads(json.dumps(role.to_json()))) == role


def test_an_allowance_without_a_unit_has_no_trailing_space():
    assert Role("may_lose", 12.0, False).words("cost") == "cost may worsen by up to 12"


@pytest.mark.parametrize("raw", [
    None, "must_gain", {}, {"role": "gain"}, {"role": "may_lose"}, {"role": "may_lose", "value": 0.1},
    {"role": "may_lose", "value": "0.1", "relative": True}, {"role": "may_lose", "value": True, "relative": True},
    {"role": "may_lose", "value": math.nan, "relative": True}, {"role": "may_lose", "value": -0.1, "relative": True},
    {"role": "may_lose", "value": 10 ** 400, "relative": True},
])
def test_what_is_no_role_is_refused(raw):
    with pytest.raises(ValueError):
        Role.from_json(raw)


def at_worst(m: Measure, within) -> Measure:
    return Measure(m.kpi, m.direction, m.says, m.unit, m.positive, within)


def a_point(**numbers) -> tuple[dict, dict, dict]:
    """A point with `(gain %, noise %)` per measure, and its gains and margins in the log unit."""
    logs = {m.kpi: (lambda pct, d=m.direction: -math.log(1 - pct / 100) if d == "lower" else math.log(1 + pct / 100))
            for m in (COST, RATE)}
    point = {"id": "g001-c0001", "gain_pct": {k: g for k, (g, _) in numbers.items()},
             "noise_pct": {k: n for k, (_, n) in numbers.items()}}
    return (point, {k: logs[k](g) for k, (g, _) in numbers.items()},
            {k: logs[k](n or 0.0) for k, (_, n) in numbers.items()})


def roles_of(measures, **numbers) -> dict:
    point, gains, margins = a_point(**numbers)
    return prefill(point, measures, START, gains=gains, margins=margins)


@pytest.mark.parametrize("gain, noise, within, expected", [
    (4.0, 1.5, None, GAIN),
    (-2.1, 0.6, None, LOSE(0.03)),
    (0.2, 0.5, None, LOSE(0.01)),
    (-2.1, 0.6, (0.02, True), LOSE(0.02)),
    (-2.1, 0.6, (4.0, False), LOSE(0.02)),       # 4 EUR of the starting point's 200 EUR
    (-0.2, 0.0, (0.004, True), LOSE(0.004)),     # an `at_worst` under the floor of 1 %
    (-0.5, 0.0, None, LOSE(0.01)),
    (-2.0, 0.5, None, LOSE(0.025)),
    (-2.0000000000000004, 0.5000000000000002, None, LOSE(0.025)),
    (-2.0, None, None, LOSE(0.02)),              # no noise known
    (-2.01, 0.5, None, LOSE(0.03)),
    (-150.0, 2.0, None, LOSE(1.52)),             # lower is better: more than all of it can be lost
])
def test_the_pre_filled_role_of_a_measure(gain, noise, within, expected):
    """Beside a measure that gains, so that nothing else makes `cost` one that must."""
    found = roles_of([at_worst(COST, within), RATE], cost=(gain, noise), rate=(9.0, 1.0))
    assert found == {"cost": expected, "rate": GAIN}


def test_a_gain_of_exactly_its_margin_is_not_beyond_it():
    point, gains, _ = a_point(cost=(2.0, 2.0), rate=(9.0, 1.0))
    margins = {"cost": gains["cost"], "rate": 0.0}
    assert prefill(point, [COST, RATE], START, gains=gains, margins=margins)["cost"] == LOSE(0.02)


def test_without_a_percentage_the_allowance_is_in_the_measure_s_units():
    def waiting(gain: float, margin: float, within=None) -> Role | None:
        point, gains, margins = a_point(rate=(9.0, 1.0))
        point["gain_pct"]["wait"] = point["noise_pct"]["wait"] = None
        return prefill(point, [RATE, at_worst(WAIT, within)], START, gains={**gains, "wait": gain},
                       margins={**margins, "wait": margin})["wait"]

    assert waiting(-0.31, 0.02) == LOSE(0.33, False)
    assert waiting(-0.301, 0.0) == LOSE(0.31, False)
    assert waiting(-0.28, 0.01) == LOSE(0.29, False), "not 0.3 from the last bit of a sum"
    assert waiting(0.01, 0.02) == LOSE(0.02, False)
    assert waiting(-0.996, 0.0) == LOSE(1.0, False) and waiting(-1234.0, 0.0) == LOSE(1300.0, False)
    assert waiting(-0.31, 0.02, (0.2, False)) == LOSE(0.2, False)
    assert waiting(-0.31, 0.02, (0.2, True)) == LOSE(0.33, False), "a share of 0 limits nothing"
    assert waiting(0.0, 0.0) is None
    assert waiting(0.5, 0.2) == GAIN


def test_no_gain_beyond_the_noise_makes_the_one_nearest_to_it_gain():
    assert roles_of([COST, RATE], cost=(0.9, 1.0), rate=(0.8, 2.0)) == {"cost": GAIN, "rate": LOSE(0.02)}
    assert roles_of([COST, RATE], cost=(0.9, 3.0), rate=(0.8, 1.0)) == {"cost": LOSE(0.03), "rate": GAIN}, "not the larger one"
    assert roles_of([COST, RATE], cost=(-3.0, 0.0), rate=(-1.0, 0.0)) == {"cost": LOSE(0.03), "rate": GAIN}, "without a margin"
    assert roles_of([COST, RATE], cost=(0.0, 0.0), rate=(0.0, 0.0)) == {"cost": GAIN, "rate": LOSE(0.01)}, "the first of equals"
    assert roles_of([COST, RATE], cost=(-3.0, 0.0), rate=(-1.0, 2.0))["rate"] == GAIN
    assert roles_of([COST, RATE], cost=(0.0, 0.0), rate=(-1.0, 2.0))["cost"] == GAIN


def test_the_rounding_holds_at_the_ends_of_what_a_float_can_be():
    assert picks._two_digits_up(5e-324) == 5e-324 and picks._two_digits_up(1.04e-310) >= 1.04e-310
    assert picks._two_digits_up(1.79e308) == 1.79e308, "never infinite"
    assert picks._two_digits_up(1e-5) == 1e-5 and picks._two_digits_up(9.95) == 10.0


def test_a_difference_of_the_whole_start_value_is_allowed_in_the_measure_s_units():
    """Compared as a difference there is more than everything to lose: a share of 100 % or more is said as an amount."""
    stock, start = Measure("stock", "higher", "stock", "t"), Start("s", {"rate": 50.0, "stock": 20.0})
    point, gains, margins = a_point(rate=(9.0, 1.0))

    def allowed(gain: float, margin: float, within=None) -> Role | None:
        pct = {"stock": 100 * gain / 20.0}, {"stock": 100 * margin / 20.0}
        said = {"gain_pct": {**point["gain_pct"], **pct[0]}, "noise_pct": {**point["noise_pct"], **pct[1]}}
        return prefill(said, [RATE, at_worst(stock, within)], start, gains={**gains, "stock": gain},
                       margins={**margins, "stock": margin})["stock"]

    assert allowed(-18.0, 3.0) == LOSE(21.0, False) and allowed(-30.0, 0.0) == LOSE(30.0, False)
    assert allowed(-18.0, 1.0) == LOSE(0.95), "under it, as any other"
    assert allowed(-18.0, 3.0, (1.02, True)) == LOSE(20.4, False)
    assert allowed(-18.0, 3.0, (0.5, True)) == LOSE(0.5)
    with pytest.raises(PickRefused) as said:
        allowance("100 %", stock, start)
    assert str(said.value) == ("stock: it is compared as a difference, so 100 % or more of its starting value is said as a "
                               "number in its units")
    assert allowance("25", stock, start) == LOSE(25.0, False)


def test_an_allowance_of_everything_is_none():
    """Where higher is better nothing is left to lose at 100 %: such a role would judge nothing."""
    found = roles_of([COST, RATE], cost=(9.0, 1.0), rate=(-60.0, 45.0))
    assert found == {"cost": GAIN, "rate": None}


# -- an allowance as it is asked for -------------------------------------------------------


@pytest.mark.parametrize("text, m, expected", [
    ("3%", COST, LOSE(0.03)), ("3 %", COST, LOSE(0.03)), ("0.5", COST, LOSE(0.5, False)), (0.5, COST, LOSE(0.5, False)),
    ("120 %", COST, LOSE(1.2)), ("99 %", RATE, LOSE(0.99)), ("49.9", RATE, LOSE(49.9, False)),
    ("300", COST, LOSE(300.0, False)), ("0.5", WAIT, LOSE(0.5, False)),
    ("2 %", at_worst(COST, (0.02, True)), LOSE(0.02)), ("2 %", at_worst(COST, (4.0, False)), LOSE(0.02)),
    ("4", at_worst(COST, (0.02, True)), LOSE(4.0, False)), ("0.5", at_worst(WAIT, (0.1, True)), LOSE(0.5, False)),
])
def test_an_allowance_is_read(text, m, expected):
    assert allowance(text, m, START) == expected


@pytest.mark.parametrize("text, m, said", [
    ("2.1 %", at_worst(COST, (0.02, True)), "cost: the goal allows a loss of at most 2 %"),
    ("2.1 %", at_worst(COST, (4.0, False)), "cost: the goal allows a loss of at most 4 EUR"),
    ("4.1", at_worst(COST, (0.02, True)), "cost: the goal allows a loss of at most 2 %"),
    ("4.1", at_worst(COST, (4.0, False)), "cost: the goal allows a loss of at most 4 EUR"),
    ("100 %", RATE, "deliveries per hour: it can lose at most everything, so what it may lose has to be under 100 %"),
    ("50", RATE, "deliveries per hour: it can lose at most everything, so what it may lose has to be under its starting "
                 "value, 50 1/h"),
    ("3 %", WAIT, "waiting time: its starting value is 0, so a percentage of it says nothing; give a number in its units"),
    ("much", COST, "cost: expected a tolerance such as '1 %' or 0.5, got 'much'"),
    ("0", COST, "cost: a tolerance must be above 0, got '0'"), ("-1 %", COST, "cost: a tolerance must be above 0, got '-1 %'"),
    ("inf", COST, "cost: expected a finite number, got 'inf'"), (None, COST, "cost: say how much it may lose"),
])
def test_an_allowance_that_is_none_is_refused_by_the_measure_s_name(text, m, said):
    with pytest.raises(PickRefused) as refused:
        allowance(text, m, START)
    assert str(refused.value) == said


# -- what a plan judges ---------------------------------------------------------------------


def a_plan(roles: dict[str, Role], measures=(COST, RATE, WAIT)) -> PickPlan:
    return PickPlan("g001-c0001", {"x": 1}, "tradeoff.json", [{"name": "a", "digest": None}], tuple(measures), roles, {},
                    {}, {})


def test_the_judged_measures_come_first_in_the_form_a_comparison_is_declared_with(tmp_path):
    plan = a_plan({"cost": Role("report"), "rate": LOSE(0.03), "wait": GAIN})
    assert plan.judged() == [
        {"kpi": "rate", "says": "deliveries per hour", "unit": "1/h", "direction": "maximize", "role": "may_lose",
         "allowed": {"value": 0.03, "relative": True}},
        {"kpi": "wait", "says": "waiting time", "unit": "h", "direction": "minimize", "role": "must_gain", "allowed": None},
        {"kpi": "cost", "says": "cost", "unit": "EUR", "direction": "minimize", "role": "report", "allowed": None},
    ]
    pick = {"n": 1, "ordinal": 1, "id": plan.id, "level": 0.98, "by": "person", "goal": plan.goal}
    path = confirm.declare(tmp_path, confirm.Comparison("pick-1", "wait", "minimize", "full", [], ["a"], START.id, [plan.id],
                                                        measures=plan.judged(), pick=pick))
    assert json.loads(path.read_text(encoding="utf-8"))["measures"] == plan.judged()


# -- the ledger, read -------------------------------------------------------------------------


CASE_A, CASE_B, CASE_C = ({"name": f"cases/{c}.json", "digest": c * 64} for c in "abc")


def an_entry(n: int = 1, **more) -> dict:
    return {"n": n, "ordinal": n, "run": "r1", "id": f"g00{n}-c0001", "settings": {"x": n}, "state": "done", "decision": "keep",
            "reread_of": None, "label": f"pick-{n}", "comparison": f"runs/r1/confirm/pick-{n}/comparison.json",
            "roles": {"cost": GAIN.to_json(), "rate": LOSE(0.03).to_json()}, "cases": [CASE_A, CASE_B], **more}


def write_ledger(root: Path, *found, **over) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "picks.json"
    path.write_text(json.dumps({"schema": 1, "entries": list(found), **over}), encoding="utf-8")
    return path


def test_no_ledger_is_no_pick(tmp_path):
    assert picks.entries(tmp_path) == [] == picks.counting(tmp_path, [CASE_A])
    assert picks.unfinished(tmp_path) is None and picks.family([]) is None


@pytest.mark.parametrize("text, why", [
    ("", "Expecting value"), ('{"schema": 1, "entries": [', "Expecting value"), ("[]", "another version"),
    ('{"schema": 2, "entries": []}', "another version"), ('{"schema": true, "entries": []}', "another version"),
    ('{"entries": []}', "another version"), ('{"schema": 1}', "no list of picks"),
    ('{"schema": 1, "entries": [1]}', "an entry is no object"), (b"\xff\xfe", "utf-8"),
])
def test_a_torn_ledger_or_one_of_another_schema_refuses_every_pick(tmp_path, text, why):
    path = tmp_path / "picks.json"
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    for read in (lambda: picks.entries(tmp_path), lambda: picks.counting(tmp_path, [CASE_A]),
                 lambda: picks.unfinished(tmp_path), lambda: picks.unfinished(tmp_path, cases=[CASE_A])):
        with pytest.raises(LedgerUnreadable) as refused:
            read()
        said = str(refused.value)
        assert said.startswith(f"{tmp_path.name}/picks.json cannot be read, so no point can be checked: ") and why in said
        assert "\n" not in said


@pytest.mark.parametrize("broken", [
    {"n": "1"}, {"n": True}, {"n": 0}, {"run": ""}, {"run": None}, {"id": 3}, {"settings": None}, {"roles": {}},
    {"roles": {"cost": {"role": "gain"}}}, {"state": "open"},
    {"roles": {"cost": {"role": "may_lose", "value": 10 ** 400, "relative": False}}},
])
def test_an_entry_that_lacks_what_is_read_of_it_makes_the_ledger_unreadable(tmp_path, broken):
    write_ledger(tmp_path, an_entry(1), {**an_entry(2), **broken})
    with pytest.raises(LedgerUnreadable):
        picks.entries(tmp_path)


def test_a_ledger_that_cannot_be_opened_is_unreadable(tmp_path):
    (tmp_path / "picks.json").mkdir()
    with pytest.raises(LedgerUnreadable):
        picks.entries(tmp_path)


def test_a_pick_counts_when_it_spent_one_of_the_held_back_cases(tmp_path):
    def counts(entry_cases, cases=(CASE_B, CASE_C)) -> bool:
        write_ledger(tmp_path, an_entry(1, cases=entry_cases))
        return bool(picks.counting(tmp_path, cases))

    moved = {"name": "cases/z.json", "digest": CASE_B["digest"]}
    changed = {"name": CASE_B["name"], "digest": "e" * 64}
    unread = {"name": CASE_B["name"], "digest": None}
    assert counts([CASE_A, CASE_B]) and not counts([CASE_A])
    assert counts([moved]), "the same content under another name"
    assert not counts([changed]), "another content under the same name"
    assert counts([unread]) and counts([CASE_B], [unread]), "by name where a content cannot be read"
    assert not counts([{"name": CASE_A["name"], "digest": None}])
    assert not counts([{**CASE_A, "name": None}], [{"name": None, "digest": None}]), "two unnamed cases are not one"
    for unreadable in ([], None, "cases", [None], [{}], [CASE_A, 3]):
        assert counts(unreadable), "which cases it spent is not known"


def test_a_pick_of_a_deleted_run_counts_and_is_never_unfinished(tmp_path):
    write_ledger(tmp_path, an_entry(1, state="checking"), an_entry(2, run="r2", state="stopped"))
    assert [e["n"] for e in picks.counting(tmp_path, [CASE_A])] == [1, 2] and picks.unfinished(tmp_path) is None
    (tmp_path / "runs" / "r2").mkdir(parents=True)
    assert picks.unfinished(tmp_path)["n"] == 2
    assert picks.unfinished(tmp_path, run="r2")["n"] == 2 and picks.unfinished(tmp_path, run="r1") is None
    (tmp_path / "runs" / "r1").mkdir()
    assert picks.unfinished(tmp_path)["n"] == 1 and picks.unfinished(tmp_path, run="r2")["n"] == 2
    assert picks.unfinished(tmp_path, cases=[CASE_A])["n"] == 1 and picks.unfinished(tmp_path, cases=[CASE_C]) is None


def test_the_family_is_the_first_counting_pick_s(tmp_path):
    other = an_entry(1, cases=[CASE_C], roles={"wait": GAIN.to_json()})
    first = an_entry(2, roles={"rate": GAIN.to_json(), "cost": Role("report").to_json()})
    write_ledger(tmp_path, other, first, an_entry(3, roles={"rate": GAIN.to_json()}))
    assert picks.family(picks.counting(tmp_path, [CASE_A])) == ("rate", "cost")
    assert picks.family(picks.entries(tmp_path)) == ("wait",)


# -- a finished study --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    """The home of a finished study of two measures with three held-back cases; at most 8 % of total may be given up."""
    root = a_study(tmp_path_factory.mktemp("picks"), CAPPED, generations=3)
    items = json.loads((root / "cases" / "s2.json").read_text(encoding="utf-8"))["items"]
    for n in (3, 4):
        (root / "cases" / f"s{n}.json").write_text(
            json.dumps({"items": [{**item, "value": item["value"] + n} for item in items]}), encoding="utf-8")
    study = load_study(root)
    study.test = [f"cases/s{n}.json" for n in (2, 3, 4)]
    save_study(study, root)
    assert run_study(root, "r1", log=lambda _m: None)["phase"] == "done"
    return root.parents[1]


@pytest.fixture
def root(ran, tmp_path):
    shutil.copytree(ran, tmp_path / "home")
    return tmp_path / "home" / "studies" / "toy-depot"


def the_points(root: Path) -> dict[str, dict]:
    return {p["id"]: p for p in json.loads((root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))["points"]}


def some_point(root: Path) -> str:
    """A point of the curve that is not the start."""
    return next(i for i, p in the_points(root).items() if p["on_curve"] and any(p["gain_pct"].values()))


def a_gated(root: Path) -> str:
    """A combination with full data the search kept out for what it gives up."""
    return next(i for i, p in the_points(root).items()
                if p["full_data"] and str(p["broke"]).startswith("gives up more than"))


def start_id(root: Path) -> str:
    return json.loads((root / "runs" / "r1" / "tradeoff.json").read_text(encoding="utf-8"))["start"]["id"]


def rewrite(root: Path, name: str, **change) -> None:
    path = root / "runs" / "r1" / "runs.jsonl"
    rows = [{**r, **change} if r["id"] == name else r for r in read_jsonl(path)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def job_says(root: Path, **change) -> None:
    path = root / "runs" / "r1" / "job.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **change}), encoding="utf-8")


def goal_file(root: Path, goal: dict, name: str = "my goal.yaml", **more) -> Path:
    path = root.parents[2] / name
    path.write_text(yaml.safe_dump({"goal": goal, **more}), encoding="utf-8")
    return path


def held_back(root: Path) -> list[dict]:
    return [{"name": f"cases/s{n}.json", "digest": memory.case_digest(root / "cases" / f"s{n}.json")} for n in (2, 3, 4)]


def entry_of(root: Path, plan: PickPlan, n: int = 1, **more) -> dict:
    return an_entry(n, id=plan.id, settings=plan.settings, roles={k: r.to_json() for k, r in plan.roles.items()},
                    cases=plan.cases, **more)


def another(root: Path, n: int = 1, **more) -> dict:
    """An entry of a point that is not one of the run's."""
    return an_entry(n, **{"cases": held_back(root), "settings": {"x": n}, "roles": TRADED, **more})


TRADED = {"total": GAIN.to_json(), "picked_count": LOSE(0.03).to_json()}


def refused(root: Path, point: str, run: str = "r1", **how) -> str:
    with pytest.raises(PickRefused) as said:
        plan_pick(root, run, point, **how)
    assert "\n" not in str(said.value)
    return str(said.value)


def snapshot(root: Path) -> dict:
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_a_plan_is_made_of_the_search_s_numbers_and_writes_nothing(root):
    before = snapshot(root)
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    said = the_points(root)[point]
    assert snapshot(root) == before
    assert (plan.id, plan.settings, plan.goal, plan.reread_of) == (point, said["settings"], "tradeoff.json", None)
    assert plan.cases == held_back(root) and all(case["digest"] for case in plan.cases)
    assert [m.kpi for m in plan.measures] == ["total", "picked_count"]
    assert plan.gain_pct == {k: said["gain_pct"][k] for k in ("total", "picked_count")}
    assert plan.noise_pct == {k: said["noise_pct"][k] for k in ("total", "picked_count")}
    assert plan.roles == plan.prefilled and "must_gain" in {r.role for r in plan.roles.values()}
    for kpi, role in plan.roles.items():
        assert (role.role == "must_gain") is (plan.gain_pct[kpi] > (plan.noise_pct[kpi] or 0.0)), kpi
    assert plan.notes == ()
    document = json.loads(json.dumps(plan.to_json()))
    assert document["roles"] == {k: r.to_json() for k, r in plan.roles.items()}
    assert document["words"] == [plan.roles["total"].words("Total"), plan.roles["picked_count"].words("Items picked")]
    assert {m["kpi"]: m["direction"] for m in document["measures"]} == {"total": "lower", "picked_count": "higher"}
    confirm._check_roles(plan.judged(), {"level": 0.98, "id": point}, [point])


def test_every_point_that_stands_can_be_picked_also_off_the_curve_and_a_twin(root):
    points = the_points(root)
    standing = [i for i, p in points.items() if p["full_data"] and not p["broke"] and i != start_id(root)]
    off = [i for i in standing if not points[i]["on_curve"]]
    assert off
    for point in standing:
        plan_pick(root, "r1", point)
    rewrite(root, off[0], rejected=True, behaviour_twin_id=start_id(root), competes=False)
    assert plan_pick(root, "r1", off[0]).id == off[0]


def test_a_point_that_gains_nothing_beyond_the_noise_says_so(root):
    point = some_point(root)
    start = next(r for r in read_jsonl(root / "runs" / "r1" / "runs.jsonl") if r["id"] == start_id(root))
    rewrite(root, point, kpis=start["kpis"])
    plan = plan_pick(root, "r1", point)
    assert plan.roles == {"total": GAIN, "picked_count": LOSE(0.01)}
    assert plan.notes == ("no gain was beyond the noise in the search",)


# -- what is refused ------------------------------------------------------------------------------


def test_a_point_that_cannot_be_checked_is_refused_in_one_sentence(root):
    point, gated = some_point(root), a_gated(root)
    assert refused(root, "g009-c0099") == "this run has no point g009-c0099"
    assert refused(root, start_id(root)) == "that is the starting point"
    assert refused(root, gated) == f"{gated} breaks a limit: gives up more than 8 % on Total"
    rewrite(root, point, gated="guardrail_violation 2 > 0")
    assert refused(root, point) == f"{point} breaks a limit", "no limit to name, no 'breaks a limit: breaks a limit'"
    rewrite(root, point, gated=None, stages_reached=["static", "screen"])
    said = f"{point} has no full-case results, so it cannot be checked"
    assert refused(root, point) == said
    rewrite(root, point, stages_reached=["static", "screen", "full"], last_failure="it fell over")
    assert refused(root, point) == said, "it may have failed there"


def test_a_point_without_a_gain_on_a_goal_measure_is_refused(root):
    point = some_point(root)
    row = next(r for r in read_jsonl(root / "runs" / "r1" / "runs.jsonl") if r["id"] == point)
    rewrite(root, point, kpis={k: v for k, v in row["kpis"].items() if k != "picked_count"})
    assert refused(root, point) == (
        f"Items picked of {point} cannot be compared with the starting point's, so {point} cannot be checked on it")


def test_a_run_that_cannot_be_picked_from_is_refused(root, tmp_path):
    point, pinned = some_point(root), root / "runs" / "r1" / "study.yaml"
    text = pinned.read_text(encoding="utf-8")

    def with_(**change) -> str:
        pinned.write_text(yaml.safe_dump({**yaml.safe_load(text), **change}), encoding="utf-8")
        return refused(root, point)

    cases = yaml.safe_load(text)["cases"]
    at_least = "a point is checked on at least two held-back cases, and this study holds back "
    assert with_(cases={**cases, "test": ["cases/s2.json"]}) == f"{at_least}one"
    assert with_(cases={**cases, "test": []}) == f"{at_least}none"
    assert with_(goal={"levels": [LOWER_TOTAL]}) == "this run has one goal, so its final check is the check"
    assert "searched each kind of case on its own" in with_(per_group=True)
    pinned.write_text(text, encoding="utf-8")
    assert refused(root, point, "r9") == "there is no run 'r9' in this study"
    (root / "runs" / "r1" / "bakeoff.json").write_text("{}", encoding="utf-8")
    assert "compared branches without a search" in refused(root, point)


def test_a_search_that_has_not_ended_or_was_aborted_is_refused(root):
    point, search = some_point(root), read_job(root / "runs" / "r1")["search"]
    (root / "runs" / "r1" / "study-launch.json").unlink(missing_ok=True)
    for change in ({"phase": "search"}, {"phase": "failed", "search": None}, {"phase": "stopped", "search": {}}):
        job_says(root, **{"search": search, "pid": 0, **change})
        assert refused(root, point) == "the search of run r1 has not ended, so no point can be checked yet", change
    job_says(root, phase="failed", search={**search, "aborted": True, "stop_reason": "provider failing"})
    assert refused(root, point) == "the search of run r1 was aborted: provider failing"
    for phase in ("done", "stopped", "failed", "check"):  # a check that died
        job_says(root, phase=phase, search=search)
        assert plan_pick(root, "r1", point).id == point


def test_a_run_whose_files_cannot_be_read_is_refused_in_the_sentence_of_a_re_rank(root):
    point = some_point(root)
    (root / "runs" / "r1" / "runs.jsonl").write_text('[1]\n', encoding="utf-8")
    assert refused(root, point).startswith("run r1: its rows cannot be read")


def test_a_torn_ledger_refuses_every_pick_and_writes_nothing(root):
    (root / "picks.json").write_text('{"schema": 1, "ent', encoding="utf-8")
    before = snapshot(root)
    assert refused(root, some_point(root)).startswith("toy-depot/picks.json cannot be read, so no point can be checked: ")
    assert snapshot(root) == before and picks.used(root, load_study(root)) is None


def test_an_unfinished_pick_is_finished_first_in_whatever_run_it_is(root):
    point = some_point(root)
    write_ledger(root, another(root, 1), another(root, 2, state="stopped", id="g003-c0011"), another(root, 3))
    assert refused(root, point) == "pick 2 (g003-c0011) is not finished: finish its check first", "before the count"
    shutil.copytree(root / "runs" / "r1", root / "runs" / "20260101-000000")
    write_ledger(root, another(root, 2, state="checking", id="g003-c0011", run="20260101-000000"))
    assert refused(root, point) == (
        "pick 2 (g003-c0011) of run 20260101-000000 is not finished: finish its check first")
    write_ledger(root, another(root, 2, state="checking", run="gone"))
    assert plan_pick(root, "r1", point).id == point, "a deleted run's blocks nothing"
    write_ledger(root, another(root, 2, state="checking", cases=[CASE_A]))
    assert plan_pick(root, "r1", point).id == point, "nor does one of other held-back cases"


def test_three_picks_are_all_of_a_study_also_across_runs_and_deleted_ones(root):
    point = some_point(root)
    write_ledger(root, another(root, 1), another(root, 2, run="gone"), another(root, 3, cases=[CASE_A]))
    assert plan_pick(root, "r1", point).id == point
    assert picks.used(root, load_study(root)) == {"allowed": 3, "left": 1, "used": [
        {"n": n, "run": run, "id": f"g00{n}-c0001", "roles": TRADED, "decision": "keep",
         "comparison": f"runs/r1/confirm/pick-{n}/comparison.json"} for n, run in ((1, "r1"), (2, "gone"))]}
    write_ledger(root, another(root, 1), another(root, 2, run="gone"), another(root, 3), another(root, 4, cases=[CASE_A]))
    assert refused(root, point) == (
        "the three picks of this study are used; a new study that holds back other cases can check more")
    assert picks.used(root, load_study(root))["left"] == 0


def test_a_study_without_a_pick_has_three(root):
    assert picks.used(root, load_study(root)) == {"allowed": 3, "used": [], "left": 3}


# -- the same point, the same settings ---------------------------------------------------------------


def stored_runs(root: Path, n: int, kpis=("total", "picked_count"), **over) -> None:
    folder = root / "runs" / "r1" / "confirm" / f"pick-{n}"
    folder.mkdir(parents=True, exist_ok=True)
    runs = [{"configuration": c, "instance": f"s{i}", "seed": 1, "ok": True, "kpis": dict.fromkeys(kpis, 1.0), **over}
            for c in ("baseline", some_point(root)) for i in (2, 3, 4)]
    runs.append({"configuration": "baseline", "instance": "s2", "seed": 2, "ok": False, "kpis": {}})
    (folder / "results.json").write_text(json.dumps(runs), encoding="utf-8")


def test_the_same_point_with_equal_roles_is_refused_also_when_they_are_only_pre_filled(root):
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    write_ledger(root, entry_of(root, plan))
    assert refused(root, point) == "pick 1 checked that point with these roles"
    kpi = next(k for k, r in plan.roles.items() if r.role == "may_lose")
    share = plan.roles[kpi].value
    assert refused(root, point, may_lose={kpi: f"{100 * share:g}%"}) == "pick 1 checked that point with these roles"


def test_the_same_point_with_other_roles_is_read_from_the_first_finished_pick_s_runs(root):
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    kpi = next(k for k, r in plan.roles.items() if r.role == "may_lose")
    other = {"may_lose": {kpi: "7 %"}}
    write_ledger(root, entry_of(root, plan))
    assert plan_pick(root, "r1", point, **other).reread_of is None, "nothing is stored"
    stored_runs(root, 1, kpis=("total",))
    assert plan_pick(root, "r1", point, **other).reread_of is None, "a judged measure is not in the stored runs"
    stored_runs(root, 1, kpis=("total", "picked_count", "more"))
    assert plan_pick(root, "r1", point, **other).reread_of == 1
    second = entry_of(root, plan_pick(root, "r1", point, may_lose={kpi: "6 %"}), 2)
    stored_runs(root, 2)
    write_ledger(root, {**entry_of(root, plan), "state": "checking", "run": "r1"}, second)
    assert refused(root, point, **other).startswith("pick 1 (")
    write_ledger(root, entry_of(root, plan), second)
    assert plan_pick(root, "r1", point, **other).reread_of == 1, "the first"
    (root / "runs" / "r1" / "confirm" / "pick-1" / "results.json").write_text("[{", encoding="utf-8")
    assert plan_pick(root, "r1", point, **other).reread_of == 2, "the first that is there"


def test_stored_runs_answer_only_when_finished_and_on_the_cases_as_they_are(root):
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    kpi = next(k for k, r in plan.roles.items() if r.role == "may_lose")
    stored_runs(root, 1)
    other, name = {**plan.roles, kpi: LOSE(0.07)}, (root, "r1", point, plan.settings)
    for state, n in (("done", 1), ("stopped", None), ("checking", None)):
        found = [entry_of(root, plan, state=state)]
        assert picks._reread_of(*name, plan.measures, other, plan.cases, found) == n, "a finished pick's only"
    changed = [{**plan.cases[0], "digest": "e" * 64}, *plan.cases[1:]]
    write_ledger(root, {**entry_of(root, plan), "cases": changed})
    assert plan_pick(root, "r1", point, may_lose={kpi: "7 %"}).reread_of is None
    write_ledger(root, {**entry_of(root, plan), "cases": None})
    assert plan_pick(root, "r1", point, may_lose={kpi: "7 %"}).reread_of is None, "it is not known what it ran on"


def test_the_cases_a_pick_ran_on_are_compared_one_by_one(root):
    plan = plan_pick(root, "r1", some_point(root))
    (one, two, three), on = plan.cases, lambda theirs, ours: picks._on_these({"cases": theirs}, ours)
    assert on([three, one, two], plan.cases)
    assert not on([one, one, two], plan.cases) and not on([one, two, three], [one, one, two]), "each as often"
    assert on([one, one, two], [two, one, one]) and not on([one, one, two], [one, two, two])
    blind = {**one, "digest": None}
    assert on([blind, two, three], plan.cases) and not on([blind, blind, three], plan.cases)


@pytest.mark.parametrize("change", [{"ok": False}, {"kpis": {"total": 1.0, "picked_count": math.nan}},
                                    {"kpis": {"total": 1.0, "picked_count": None}}, {"kpis": {"total": 1.0}},
                                    {"kpis": {"total": 10 ** 400, "picked_count": 1.0}}])
@pytest.mark.parametrize("side", [0, 1])
def test_a_re_read_needs_numbers_of_both_sides(root, side, change):
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    kpi = next(k for k, r in plan.roles.items() if r.role == "may_lose")
    write_ledger(root, entry_of(root, plan))
    stored_runs(root, 1)
    assert plan_pick(root, "r1", point, may_lose={kpi: "7 %"}).reread_of == 1
    path = root / "runs" / "r1" / "confirm" / "pick-1" / "results.json"
    which = ("baseline", point)[side]
    runs = [{**r, **change} if r["configuration"] == which else r for r in json.loads(path.read_text(encoding="utf-8"))]
    path.write_text(json.dumps(runs), encoding="utf-8")
    assert plan_pick(root, "r1", point, may_lose={kpi: "7 %"}).reread_of is None


def test_equal_roles_the_other_way_round_are_other_roles(root):
    point = some_point(root)
    plan = plan_pick(root, "r1", point, gain=["total", "picked_count"])
    both = {"gain": ["total", "picked_count"]}
    entry = {**entry_of(root, plan), "judged": plan.judged()}
    stored_runs(root, 1)
    write_ledger(root, entry)
    assert refused(root, point, **both) == "pick 1 checked that point with these roles"
    turned = [{**m, "direction": "maximize"} for m in plan.judged()]
    write_ledger(root, {**entry, "judged": turned})
    assert plan_pick(root, "r1", point, **both).reread_of == 1
    for unsaid in (None, "x", [1], [{"kpi": "total"}]):
        write_ledger(root, {**entry, "judged": unsaid})
        assert refused(root, point, **both) == "pick 1 checked that point with these roles", "an entry that does not say it"


def test_settings_are_the_same_as_numbers_and_in_any_order(root):
    point = some_point(root)
    rewrite(root, point, params={"threshold": 4.0, "factor": 1})
    plan = plan_pick(root, "r1", point)
    write_ledger(root, {**entry_of(root, plan), "settings": json.loads('{"factor": 1.0, "threshold": 4}')})
    assert refused(root, point) == "pick 1 checked that point with these roles"
    write_ledger(root, {**entry_of(root, plan), "settings": {"factor": 1.0, "threshold": 4.5}})
    assert plan_pick(root, "r1", point).id == point


def test_held_back_cases_of_one_content_are_one(root):
    point = some_point(root)
    for n in (3, 4):
        shutil.copy(root / "cases" / "s2.json", root / "cases" / f"s{n}.json")
    assert refused(root, point) == "a point is checked on at least two held-back cases, and this study holds back one"


SAME = "keep only one of each in the study before a point is picked"


def test_held_back_cases_that_share_content_are_refused(root):
    """I1 of Task 5's review: the level counts a content once, the check would count each file, and the
    false "use" of such a study was measured at 22 to 30 %. Two contents in three files are still enough
    cases, so this is the sentence; one content in three is too few, and that sentence comes first."""
    point = some_point(root)
    shutil.copy(root / "cases" / "s2.json", root / "cases" / "s4.json")
    before = snapshot(root)
    assert refused(root, point) == f"held-back cases cases/s2.json and cases/s4.json have the same content; {SAME}"
    assert snapshot(root) == before
    for n in (5, 6):
        shutil.copy(root / "cases" / "s3.json", root / "cases" / f"s{n}.json")
    pinned = root / "runs" / "r1" / "study.yaml"  # the run's own copy of the study says which cases are held back
    run = yaml.safe_load(pinned.read_text(encoding="utf-8"))
    test = [*run["cases"]["test"], "cases/s5.json", "cases/s6.json"]
    pinned.write_text(yaml.safe_dump({**run, "cases": {**run["cases"], "test": test}}), encoding="utf-8")
    assert refused(root, point) == (f"held-back cases cases/s2.json and cases/s4.json have the same content, and so do "
                                    f"cases/s3.json, cases/s5.json and cases/s6.json; {SAME}")
    for n in (3, 5, 6):
        shutil.copy(root / "cases" / "s2.json", root / "cases" / f"s{n}.json")
    assert refused(root, point) == "a point is checked on at least two held-back cases, and this study holds back one"


def test_a_plan_over_held_back_cases_that_share_content_is_never_declared(root):
    plan = plan_pick(root, "r1", some_point(root))
    shutil.copy(root / "cases" / "s2.json", root / "cases" / "s4.json")
    plan = replace(plan, cases=picks._cases(root, load_study(root)))  # noqa: SLF001  (made by hand: plan_pick refuses it)
    before = snapshot(root)
    with pytest.raises(PickRefused) as said, picks.study_lock(root):
        picks.declare(root, root / "runs" / "r1", plan, by="person")
    assert str(said.value) == f"held-back cases cases/s2.json and cases/s4.json have the same content; {SAME}"
    assert snapshot(root) == before


def test_a_plan_over_too_few_different_held_back_cases_is_never_declared(root):
    """The final review: `declare` asks again what `plan_pick` asks, also of a plan made by hand: too few held-back
    cases of other content is that sentence, before the one of cases that share content."""
    plan = plan_pick(root, "r1", some_point(root))
    for n in (3, 4):
        shutil.copy(root / "cases" / "s2.json", root / "cases" / f"s{n}.json")
    plan = replace(plan, cases=picks._cases(root, load_study(root)))  # noqa: SLF001  (made by hand: plan_pick refuses it)
    before = snapshot(root)
    with pytest.raises(PickRefused) as said, picks.study_lock(root):
        picks.declare(root, root / "runs" / "r1", plan, by="person")
    assert str(said.value) == "a point is checked on at least two held-back cases, and this study holds back one"
    assert snapshot(root) == before


def test_a_held_back_case_whose_file_is_gone_is_refused(root):
    (root / "cases" / "s3.json").unlink()
    assert refused(root, some_point(root)) == "held-back case cases/s3.json cannot be read, so no point can be checked"
    (root / "cases" / "s4.json").unlink()
    (root / "cases" / "s2.json").unlink()
    assert refused(root, some_point(root)) == "held-back case cases/s2.json cannot be read, so no point can be checked", (
        "cases that cannot be read count by their names")


def test_the_same_settings_in_another_run_or_under_another_id_are_refused(root):
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    write_ledger(root, {**entry_of(root, plan), "run": "20260101-000000"})
    kpi = next(k for k, r in plan.roles.items() if r.role == "may_lose")
    said = "pick 1 checked these settings in run 20260101-000000"
    assert refused(root, point) == said and refused(root, point, may_lose={kpi: "7 %"}) == said, "also with other roles"
    write_ledger(root, {**entry_of(root, plan), "id": "g003-c0011"})
    assert refused(root, point) == "pick 1 checked these settings as g003-c0011"
    write_ledger(root, {**entry_of(root, plan), "settings": {"x": 1}, "id": point})
    assert plan_pick(root, "r1", point).reread_of is None, "a run made anew under a deleted one's name: another point"


# -- the changes ----------------------------------------------------------------------------------------


def test_the_roles_can_be_changed(root):
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    lost = next(k for k, r in plan.roles.items() if r.role == "may_lose")
    won = next(k for k, r in plan.roles.items() if r.role == "must_gain")
    changed = plan_pick(root, "r1", point, gain=[lost], may_lose={won: "2 %"})
    assert changed.roles == {lost: GAIN, won: LOSE(0.02)} and changed.prefilled == plan.roles
    assert list(changed.roles) == ["total", "picked_count"], "the goal's order"
    assert plan_pick(root, "r1", point, may_lose={lost: 0.5}).roles[lost] == LOSE(0.5, False)
    assert plan_pick(root, "r1", point, gain=["total", "picked_count"]).roles == {"total": GAIN, "picked_count": GAIN}


def test_a_change_that_cannot_be_is_refused_by_the_measure_s_name(root):
    point = some_point(root)
    assert refused(root, point, gain=["total"], may_lose={"total": "2 %"}) == (
        "Total: either it must improve or it may worsen, not both")
    assert refused(root, point, gain=["value_moved"]) == (
        "value_moved is not a measure of this goal; it has total and picked_count")
    assert refused(root, point, may_lose={"wait": "2 %"}).startswith("wait is not a measure of this goal")
    assert refused(root, point, may_lose={"total": "2 %", "picked_count": "2 %"}) == (
        "a check has to show a gain: say which must improve, Total or Items picked")
    assert refused(root, point, gain=["picked_count"], may_lose={"total": "9 %"}) == (
        "Total: the goal allows a loss of at most 8 %")
    assert refused(root, point, gain=["total"], may_lose={"picked_count": "100 %"}) == (
        "Items picked: it is compared as a difference, so 100 % or more of its starting value is said as a number in its units")
    assert refused(root, point, may_lose={"total": "much"}).startswith("Total: expected a tolerance")


def test_a_measure_can_be_reported_and_the_level_stays_that_of_the_family(root):
    """Statistician 2, J3: `report` shows a measure without judging it. One must still gain; the family, and so
    the level, is the goal's measures, not the judged ones."""
    point = some_point(root)
    plan = plan_pick(root, "r1", point, gain=["total"], report=["picked_count"])
    assert plan.roles == {"total": GAIN, "picked_count": Role("report")}
    assert [m["role"] for m in plan.judged()] == ["must_gain", "report"]
    assert "Items picked is only shown, not judged" in plan.to_json()["words"]
    assert refused(root, point, gain=["total"], report=["total"]) == (
        "Total: a measure that is only shown is not judged, so it neither must improve nor may worsen")
    assert refused(root, point, report=["total", "picked_count"]) == (
        "a check has to show a gain: say which must improve, Total or Items picked")
    assert refused(root, point, report=["wait"]).startswith("wait is not a measure of this goal")
    with picks.study_lock(root):
        entry = picks.declare(root, root / "runs" / "r1", plan, by="person")
    assert entry["level"] == 1 - confirm.pick_alpha(2, 3), "two measures in the family, one judged"
    assert picks.family(picks.entries(root)) == ("total", "picked_count")


def test_finishing_a_pick_reads_its_reported_measures_too(root):
    point = some_point(root)
    plan = plan_pick(root, "r1", point, gain=["total"], report=["picked_count"])
    with picks.study_lock(root):
        picks.declare(root, root / "runs" / "r1", plan, by="person")
    assert picks.finishes(root, "r1", point, gain=["total"], report=["picked_count"])["n"] == 1
    assert picks.finishes(root, "r1", point, report=["total"]) is None


def test_the_plan_notes_a_measure_that_may_lose_and_the_search_shows_unchanged(root, monkeypatch):
    """J3: a may-lose measure the point leaves exactly as it was on every case of the search caps a pick on
    three held-back cases at 1 - 1/8 (88 %): the plan says so, and that it may be reported. Not once it is."""
    point = some_point(root)
    real = rerank.pool
    monkeypatch.setattr(rerank, "pool", lambda *a, **kw: replace(real(*a, **kw), unchanged={point: ("picked_count",)}))
    plan = plan_pick(root, "r1", point, gain=["total"], may_lose={"picked_count": "3 %"})
    said = [note for note in plan.notes if note.startswith("Items picked")]
    assert said == ["Items picked was exactly the starting point's on every case of the search: if it is on the 3 "
                    "held-back cases too, they can show at most 88 % that it loses no more, and a pick on such a "
                    "measure says use only on seven held-back cases or more (eight at the strict level); to show it "
                    "without judging it, set it to only shown (--report)"]
    assert not any(n.startswith("Items picked") for n in plan_pick(
        root, "r1", point, gain=["total"], report=["picked_count"]).notes)
    assert not any(n.startswith("Total") for n in plan.notes), "a measure that must gain is not noted"


def test_the_pool_knows_the_measures_a_combination_left_exactly_as_they_were(root):
    point, start = some_point(root), start_id(root)
    path = root / "runs" / "r1" / "events.jsonl"
    events = list(read_jsonl(path))
    final = next(e["stage"] for e in events if e.get("type") == "eval_finished" and e.get("candidate_id") == point)
    of_start = {(e.get("instance"), e.get("seed")): e["kpis"] for e in events if e.get("type") == "eval_finished"
                and e.get("candidate_id") == start and e.get("stage") == final and e.get("ok")}
    for e in events:
        if e.get("type") == "eval_finished" and e.get("candidate_id") == point and e.get("stage") == final:
            e["kpis"] = {**e["kpis"], "picked_count": of_start[(e.get("instance"), e.get("seed"))]["picked_count"]}
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    found = rerank.pool(root / "runs" / "r1", limits=None)
    assert "picked_count" in found.unchanged[point] and "total" not in found.unchanged[point]
    assert start not in found.unchanged


def test_a_start_of_0_needs_to_be_told_what_may_be_lost(root):
    """Nothing the search measured says how much: no loss and no noise on a starting value of 0."""
    point, start = some_point(root), start_id(root)
    rows = {r["id"]: r for r in read_jsonl(root / "runs" / "r1" / "runs.jsonl")}
    for name in (point, start):
        rewrite(root, name, kpis={**rows[name]["kpis"], "picked_count": 0.0, "total": 30.0 if name == point else 33.0})
    assert refused(root, point) == "Items picked: say how much it may lose (its starting value is 0)"
    assert refused(root, point, may_lose={"picked_count": "2 %"}).startswith("Items picked: its starting value is 0, so")
    plan = plan_pick(root, "r1", point, may_lose={"picked_count": "0.5"})
    assert plan.roles == {"total": GAIN, "picked_count": LOSE(0.5, False)} and "picked_count" not in plan.prefilled
    assert plan_pick(root, "r1", point, gain=["picked_count"]).roles["picked_count"] == GAIN


# -- a goal file, and the family ------------------------------------------------------------------------


def test_the_first_pick_can_be_under_a_goal_file(root):
    point = some_point(root)
    before = snapshot(root)
    plan = plan_pick(root, "r1", point, goal_file=goal_file(root, {"measures": [MORE_PICKED]}))
    assert plan.goal == "tradeoff.mygoal.json" and [m.kpi for m in plan.measures] == ["picked_count"]
    assert plan.roles == {"picked_count": GAIN}, "the only measure there is"
    three = {"measures": [LOWER_TOTAL, MORE_PICKED, {"kpi": "value_moved", "direction": "lower"}]}
    assert set(plan_pick(root, "r1", point, goal_file=goal_file(root, three), may_lose={"value_moved": "1"}).roles) == {
        "total", "picked_count", "value_moved"}
    levels = {"levels": [{**MORE_PICKED, "equal_within": 0.5}, LOWER_TOTAL]}
    assert set(plan_pick(root, "r1", point, goal_file=goal_file(root, levels)).roles) == {"picked_count", "total"}
    assert snapshot(root) == before


def test_a_goal_file_that_cannot_be_used_is_refused(root):
    point = some_point(root)
    assert refused(root, point, goal_file=root / "no.yaml").endswith("No such file or directory")
    assert "not a measure" in refused(root, point, goal_file=goal_file(root, {"measures": [{"kpi": "x", "direction": "lower"}]}))
    limit = [{"kpi": "total", "max": 0.001}]
    assert refused(root, point, goal_file=goal_file(root, {"measures": [MORE_PICKED]}, guardrails=limit)).startswith(
        f"{point} breaks a limit: Total = ")


def test_a_goal_file_of_four_levels_is_refused(root, monkeypatch):
    four = Goal((), tuple(Level(k, "lower") for k in "abcd"))
    monkeypatch.setattr(rerank, "parse_goal", lambda *a: (four, None))
    assert refused(root, some_point(root), goal_file=goal_file(root, {"levels": []})) == (
        "a pick under a goal file judges at most three measures")


def test_a_run_s_own_fourth_level_is_judged_too(root, monkeypatch):
    rules = rerank.measures_of(load_study(root), study_harness(root))
    levels = tuple(Level(k, d, (0.1, True)) for k, d in (("picked_count", "higher"), ("total", "lower"), ("value_moved", "lower")))
    four = Goal((rules["picked_count"], rules["total"], rules["value_moved"]), (*levels, Level("extra", "higher")))
    monkeypatch.setattr(rerank, "study_goal", lambda *a: four)
    monkeypatch.setattr(rerank, "measures_of", lambda *a: {**rules, "extra": Measure("extra", "lower", "Extra", "", True)})
    rows = read_jsonl(root / "runs" / "r1" / "runs.jsonl")
    path = root / "runs" / "r1" / "runs.jsonl"
    path.write_text("".join(json.dumps({**r, "kpis": {**r["kpis"], "extra": 5.0 + (r["id"] != start_id(root))}}) + "\n"
                            for r in rows), encoding="utf-8")
    plan = plan_pick(root, "r1", some_point(root), may_lose={"value_moved": "1"}, gain=["extra"])
    assert list(plan.roles) == ["picked_count", "total", "value_moved", "extra"]
    assert plan.measures[3].direction == "higher", "as its level says"
    assert plan.roles["extra"] == GAIN and plan.gain_pct["extra"] == pytest.approx(20.0)
    assert plan.prefilled["extra"] == Role("report"), "goals in order pre-fill by their order (Task 6): below, reported"


def test_later_picks_judge_the_first_one_s_measures(root):
    point = some_point(root)
    write_ledger(root, another(root, 1))
    assert plan_pick(root, "r1", point).id == point, "the run's own goal is inside"
    assert refused(root, point, goal_file=goal_file(root, {"measures": [MORE_PICKED]})) == (
        "only the first pick can be under a goal file; the picks of this study judge Total and Items picked")
    write_ledger(root, another(root, 1, roles={**TRADED, "value_moved": GAIN.to_json()}))
    assert plan_pick(root, "r1", point).id == point, "a first pick of more measures"
    assert refused(root, point, goal_file=goal_file(root, {"measures": [MORE_PICKED]})) == (
        "only the first pick can be under a goal file; the picks of this study judge Total, Items picked and Value moved")
    write_ledger(root, another(root, 1, roles={"total": GAIN.to_json(), "value_moved": GAIN.to_json()}))
    assert refused(root, point) == (
        "the picks of this study judge Total and Value moved, and Items picked is none of them")
    write_ledger(root, another(root, 1, roles={"value_moved": GAIN.to_json(), "gone": GAIN.to_json()}))
    assert refused(root, point) == (
        "the picks of this study judge Value moved and gone, and Total and Items picked are none of them")
    write_ledger(root, another(root, 1, roles={"value_moved": GAIN.to_json()}, cases=[CASE_A]))
    assert plan_pick(root, "r1", point, goal_file=goal_file(root, {"measures": [MORE_PICKED]})).id == point, (
        "a pick of other held-back cases makes no family")


def test_a_goal_file_s_own_at_worst_decides_on_a_point_the_search_kept_out(root):
    gated = a_gated(root)
    own = the_points(root)[gated]["broke"]
    assert own == "gives up more than 8 % on Total" and refused(root, gated).endswith(own)
    wider = {"measures": [{**LOWER_TOTAL, "at_worst": "90 %"}, MORE_PICKED]}
    assert plan_pick(root, "r1", gated, goal_file=goal_file(root, wider)).id == gated
    assert plan_pick(root, "r1", gated, goal_file=goal_file(root, {"measures": [LOWER_TOTAL, MORE_PICKED]})).id == gated
    tighter = {"measures": [{**LOWER_TOTAL, "at_worst": "1 %"}, MORE_PICKED]}
    assert refused(root, gated, goal_file=goal_file(root, tighter)) == f"{gated} breaks a limit: gives up more than 1 % on Total"
    execute.write_tradeoff(root, root / "runs" / "r1", load_study(root), study_harness(root))
    assert the_points(root)[gated]["broke"] == own, "the study's own document keeps the search's gate"


def test_under_the_run_s_own_goal_the_search_s_word_stands(root):
    """Also where the numbers of today would let the point pass: the run's document says that it broke a limit."""
    point = some_point(root)
    rewrite(root, point, gated="gives up more than 8 % on Total")
    assert refused(root, point) == f"{point} breaks a limit: gives up more than 8 % on Total"
    assert plan_pick(root, "r1", point, goal_file=goal_file(root, {"measures": CAPPED})).id == point


def test_a_study_of_one_measure_has_no_pick(tmp_path):
    root = a_home(tmp_path, {"levels": [LOWER_TOTAL]}, generations=1) / "studies" / "toy-depot"
    run_study(root, "r1", log=lambda _m: None)
    assert refused(root, "g001-c0001") == "this run has one goal, so its final check is the check"


def test_a_refusal_is_a_harness_error():
    assert issubclass(PickRefused, HarnessError) and issubclass(LedgerUnreadable, PickRefused)


def test_a_gain_is_read_against_the_noise_of_the_runs_the_point_has(root, monkeypatch):
    point = some_point(root)
    kpi = next(k for k, g in plan_pick(root, "r1", point).gain_pct.items() if g > 0)
    found = rerank.pool(root / "runs" / "r1", limits=None)
    gain = tradeoff.gain_of(found.rules[kpi], found.start, next(r for r in found.rows if r.id == point).kpis[kpi])
    noise = {**found.noise, kpi: MeasureNoise(gain)}  # a margin of two gains at one run, of half a gain at sixteen

    def with_runs(runs: int) -> PickPlan:
        rows = [replace(r, runs=runs) if r.id == point else r for r in found.rows]
        monkeypatch.setattr(rerank, "pool", lambda *a, **kw: replace(found, rows=rows, noise=noise))
        return plan_pick(root, "r1", point)

    assert with_runs(16).notes == () and with_runs(16).roles[kpi] == GAIN
    assert with_runs(1).notes == ("no gain was beyond the noise in the search",)


# -- the roles of a pick under goals in order (Task 6, design 10, decision 11) -----------------------

LEVELLED = Goal((), (Level("cost", "lower", (0.10, True)), Level("rate", "higher", (2.0, False)), Level("wait", "lower")))
"""Cost first, equal within 10 % (20 at the start's 200); then deliveries per hour, within 2; then waiting time."""
BASE = {"id": "start", "values": {"cost": 200.0, "rate": 50.0, "wait": 4.0}}


def levelled(goal: Goal = LEVELLED, start: dict = BASE, **values) -> dict | None:
    return picks.roles_of_levels({"id": "p", "values": {**start["values"], **values}}, goal, start)


def test_the_first_level_apart_from_the_start_decides_and_those_above_it_may_lose_their_tolerance():
    # Steps (0, +2): cost 6 higher is 0.3 of a tolerance; 4 more deliveries are two tolerances.
    assert levelled(cost=206.0, rate=54.0, wait=9.0) == {"cost": LOSE(0.10), "rate": GAIN, "wait": Role("report")}


def test_a_first_level_a_step_apart_decides_alone():
    assert levelled(cost=180.0, rate=10.0, wait=99.0) == {"cost": GAIN, "rate": Role("report"), "wait": Role("report")}
    assert levelled(cost=211.0)["cost"] == GAIN, "half a tolerance or more is a step: ranking and role agree"


def test_with_no_level_apart_the_last_decides_when_it_is_better():
    assert levelled(cost=201.0, rate=49.5, wait=3.9) == {"cost": LOSE(0.10), "rate": LOSE(2.0, False), "wait": GAIN}


def test_a_point_equal_to_the_start_on_every_level_has_no_roles():
    assert levelled(cost=201.0, rate=49.5) is None, "the last level is not better: nothing to check"
    assert levelled(wait=4.5) is None
    assert levelled(cost=None) is None, "a level without a value: nothing is said"


def test_a_starting_value_of_0_allows_its_tolerance_in_the_measure_s_units():
    goal = Goal((), (Level("wait", "lower", (0.5, False)), Level("cost", "lower")))
    zero = {"id": "start", "values": {"wait": 0.0, "cost": 200.0}}
    assert levelled(goal, zero, wait=0.2, cost=150.0) == {"wait": LOSE(0.5, False), "cost": GAIN}
    relative = Goal((), (Level("wait", "lower", (0.1, True)), Level("cost", "lower")))
    assert levelled(relative, zero, wait=0.04, cost=150.0) == {"wait": LOSE(0.1, False), "cost": GAIN}, (
        "a share of 0 is no amount: the tolerance is read in units, as the ranking reads it")


def test_four_levels_may_be_decided_on_the_fourth():
    goal = Goal((), (*LEVELLED.levels[:2], Level("wait", "lower", (1.0, False)), Level("late", "lower")))
    start = {"id": "start", "values": {**BASE["values"], "late": 10.0}}
    assert levelled(goal, start, cost=203.0, rate=50.5, wait=4.2, late=9.0) == {
        "cost": LOSE(0.10), "rate": LOSE(2.0, False), "wait": LOSE(1.0, False), "late": GAIN}


def test_a_hand_pick_of_a_run_of_goals_in_order_is_pre_filled_by_its_order(root, monkeypatch):
    levels = (Level("total", "lower", (0.5, True)), Level("picked_count", "higher"))
    rules = rerank.measures_of(load_study(root), study_harness(root))
    monkeypatch.setattr(rerank, "study_goal", lambda *a: Goal((rules["total"], rules["picked_count"]), levels))
    point = some_point(root)
    plan = plan_pick(root, "r1", point)
    document = rerank.document_of(rerank.pool(root / "runs" / "r1", limits=None), Goal(
        (rules["total"], rules["picked_count"]), levels), study=root.name)
    entry = next(p for p in document["points"] if p["id"] == point)
    assert plan.prefilled == plan.roles == picks.roles_of_levels(entry, Goal((), levels), document["start"])
