"""The balance of a round: the sequence of weights, the per-stage starting values,
`work/balance.json`, opening and closing a round, the view, and how often a search
is called settled.

Numbers are derived by hand where a hand can; the rates are measured by a seeded
simulation through the real book. All data is made up.
"""

from __future__ import annotations

import ast
import copy
import json
import math
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from evolvekit.config import GateConfig, ScoreConfig
from evolvekit.evaluate import balance, tradeoff
from evolvekit.evaluate.balance import (
    BALANCE_FILE,
    Balance,
    BalanceBook,
    balance_weights,
    measures_of,
    rescored,
    under_view,
)
from evolvekit.evaluate.tradeoff import Measure
from evolvekit.harness.execute import _min_rounds
from evolvekit.harness.plan import converged, round_records

COST = Measure("cost", "lower", says="cost", positive=True)
SPEED = Measure("speed", "higher", says="deliveries per hour", positive=True)
DRIFT = Measure("drift", "higher", says="drift")  # may be 0 or below
TWO = (COST, SPEED)
SEED = "human-seed"
STARTS = {"screen": {"cost": 10.0, "speed": 8.0}, "full": {"cost": 100.0, "speed": 50.0}}


class Spread:
    """The run's noise as the book asks for it: an sd per measure at the final stage, and the degrees of freedom."""

    def __init__(self, df=math.inf, **sds):
        self.sds, self._df = sds, df

    def sd(self, key, kpi):
        assert key == "full"
        return self.sds.get(kpi, 0.0)

    def df(self, key, kpi):
        assert key == "full"
        return self._df


EXACT = Spread()


def a_book(tmp_path, measures=TWO, seed=7, starts=STARTS):
    book = BalanceBook(tmp_path / "work" / BALANCE_FILE, measures, seed, "full")
    for stage, values in starts.items():
        book.set_start(stage, values)
    return book


def again(book, measures=TWO, seed=7, final="full"):
    return BalanceBook.load(book.path, measures, seed, final)


def a_row(name, number, full=None, screen=None, **more):
    """A row as `Candidate.to_record` writes it, with what the book reads."""
    measured = {stage: dict(values) for stage, values in (("screen", screen), ("full", full)) if values}
    return {
        "id": name, "generation": number, "operator": "lhs", "stages_reached": ["static", *measured], "rejected": False,
        "behaviour_twin_id": None, "last_failure": None, "raced_out": None, "gated": None, "replicates": 1 if full else 0,
        "kpis": dict(full or screen or {}), "stage_measures": measured, **more,
    }


def a_seed(name="s0"):
    return a_row(name, 0, full=STARTS["full"], screen=STARTS["screen"], operator=SEED)


def values(cost, speed):
    return {"cost": cost, "speed": speed}


def test_the_module_imports_neither_the_harness_nor_the_app():
    with open(balance.__file__, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    named = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            named |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            named.add(node.module)
    assert not [name for name in named if name.startswith(("evolvekit.harness", "evolvekit.app", "evolvekit.search"))]


# -- the sequence of balances ----------------------------------------------


def test_the_first_balances_of_two_measures_are_the_ends_and_the_middle():
    pair = ("cost", "speed")
    assert balance_weights(7, 1, pair) == pytest.approx({"cost": 0.95, "speed": 0.05})
    assert balance_weights(7, 2, pair) == pytest.approx({"cost": 0.05, "speed": 0.95})
    assert balance_weights(7, 3, pair) == pytest.approx({"cost": 0.5, "speed": 0.5})
    u = random.Random("7/balance").random()
    first = 0.05 + 0.9 * ((u + 0.6180339887498949) % 1.0)
    assert balance_weights(7, 4, pair) == pytest.approx({"cost": first, "speed": 1.0 - first})
    second = 0.05 + 0.9 * ((u + 2 * 0.6180339887498949) % 1.0)
    assert balance_weights(7, 5, pair)["cost"] == pytest.approx(second)


def test_the_first_balances_of_three_measures_are_the_corners_and_the_middle():
    three = ("a", "b", "c")
    for n, lead in enumerate(three, start=1):
        assert balance_weights(7, n, three) == pytest.approx({k: 0.9 if k == lead else 0.05 for k in three})
    assert balance_weights(7, 4, three) == pytest.approx(dict.fromkeys(three, 1 / 3))
    stream, g = random.Random("7/balance"), 1.324717957244746
    u, v = (stream.random() + 1 / g) % 1.0, (stream.random() + 1 / g**2) % 1.0
    if u + v > 1:
        u, v = 1 - u, 1 - v
    assert balance_weights(7, 5, three) == pytest.approx(
        {"a": 0.05 + 0.85 * u, "b": 0.05 + 0.85 * v, "c": 0.05 + 0.85 * (1 - u - v)})


def test_the_view_s_balance_is_equal_weights():
    assert balance_weights(7, 0, ("a", "b")) == {"a": 0.5, "b": 0.5}
    assert balance_weights(7, -1, ("a", "b", "c")) == pytest.approx(dict.fromkeys("abc", 1 / 3))


@pytest.mark.parametrize("kpis", [("a", "b"), ("a", "b", "c")])
@pytest.mark.parametrize("seed", range(5))
def test_every_balance_gives_each_measure_5_pct_and_sums_to_1(kpis, seed):
    state = random.getstate()
    for number in range(0, 205):
        weights = balance_weights(seed, number, kpis)
        assert tuple(weights) == kpis
        assert min(weights.values()) >= 0.05 - 1e-12
        assert math.fsum(weights.values()) == pytest.approx(1.0, abs=1e-12)
        assert weights == balance_weights(seed, number, kpis)
    assert random.getstate() == state
    assert balance_weights(seed, 9, kpis) != balance_weights(seed + 1, 9, kpis)


@pytest.mark.parametrize("seed", range(20))
def test_ten_balances_in_a_row_leave_no_gap_of_15_pct_of_the_weight(seed):
    line = [balance_weights(seed, number, ("a", "b"))["a"] for number in range(4, 214)]
    for first in range(200):
        seen = sorted([0.05, *line[first:first + 10], 0.95])
        assert max(b - a for a, b in zip(seen, seen[1:])) < 0.15


def test_three_measures_balances_fill_the_triangle():
    """Of 64 in a row, every one of the triangle's 16 equal parts gets 2 or more (4 on average)."""
    for seed in range(5):
        parts: dict[tuple, int] = {}
        for number in range(5, 69):
            w = balance_weights(seed, number, ("a", "b", "c"))
            part = tuple(min(3, int(4 * (w[k] - 0.05) / 0.85)) for k in "abc")
            parts[part] = parts.get(part, 0) + 1
        assert len(parts) == 16 and min(parts.values()) >= 2


def test_a_trade_off_is_between_two_or_three_measures():
    for kpis in ((), ("a",), ("a", "b", "c", "d")):
        with pytest.raises(ValueError, match="two or three"):
            balance_weights(7, 4, kpis)


def test_measures_of_reads_the_config_in_the_arithmetic_s_words():
    score = ScoreConfig.parse({"measures": [
        {"kpi": "cost", "direction": "minimize", "positive": True, "says": "cost", "at_worst": {"value": 0.1, "relative": True}},
        {"kpi": "drift", "direction": "maximize"},
    ]})
    assert measures_of(score) == (
        Measure("cost", "lower", says="cost", positive=True, at_worst=(0.1, True)), Measure("drift", "higher"))
    assert measures_of(ScoreConfig.parse({"objective": "cost"})) == ()


# -- starts, gains and the score -------------------------------------------


def test_gains_at_a_stage_are_against_the_start_s_own_values_there(tmp_path):
    book = a_book(tmp_path)
    assert book.gains("full", values(50.0, 100.0)) == pytest.approx({"cost": math.log(2), "speed": math.log(2)})
    assert book.gains("screen", values(5.0, 16.0)) == pytest.approx({"cost": math.log(2), "speed": math.log(2)})
    for stage, start in STARTS.items():
        assert book.gains(stage, start) == {"cost": 0.0, "speed": 0.0}
    assert book.gains("full", {"cost": 50.0}) is None
    assert book.gains("full", values(0.0, 50.0)) is None  # a positive measure at 0
    assert book.gains("elsewhere", values(50.0, 100.0)) is None


def test_a_screen_where_the_start_is_0_has_gains_in_the_study_s_unit(tmp_path):
    book = a_book(tmp_path, starts={"screen": values(0.0, 8.0), "full": STARTS["full"]})
    assert book.gains("screen", values(0.0, 8.0)) == {"cost": 0.0, "speed": 0.0}  # a tie at 0 is a gain of 0
    assert book.gains("screen", values(5.0, 8.0))["cost"] == pytest.approx(-0.05)
    assert book.gains("screen", values(-5.0, 8.0))["cost"] == pytest.approx(0.05)
    # the other way round: a final start of 0 makes the unit absolute, at the screen too
    other = a_book(tmp_path / "other", starts={"screen": values(10.0, 8.0), "full": values(0.0, 50.0)})
    assert other.gains("screen", values(7.0, 8.0))["cost"] == pytest.approx(3.0)


def test_no_gain_before_the_start_s_final_values_are_known(tmp_path):
    book = a_book(tmp_path, starts={"screen": STARTS["screen"]})
    assert book.gains("screen", STARTS["screen"]) is None and book.start is None
    assert book.score("screen", STARTS["screen"]) == 0.0
    assert book.points("screen") == []
    for call in (lambda: book.open_round(1, [], noise=EXACT), lambda: book.close_round(0, [], noise=EXACT)):
        with pytest.raises(ValueError, match="starting point"):
            call()


def test_a_starting_value_must_be_a_number(tmp_path):
    book = a_book(tmp_path)
    for wrong in ({"cost": 1.0}, values(math.nan, 1.0), values(None, 1.0)):
        with pytest.raises(ValueError, match="starting point"):
            book.set_start("full", wrong)
    assert book.starts == STARTS


def test_the_last_start_wins_and_is_on_disk_at_once(tmp_path):
    book = a_book(tmp_path)
    book.set_start("full", {"cost": 80.0, "speed": 40.0, "other": 1.0})
    assert book.starts["full"] == values(80.0, 40.0)
    assert again(book).starts == {"screen": STARTS["screen"], "full": values(80.0, 40.0)}


def test_every_score_is_0_before_the_first_balance(tmp_path):
    book = a_book(tmp_path)
    assert book.current is None and book.view is None
    assert book.score("full", values(50.0, 100.0)) == 0.0


def test_the_score_is_the_balance_score_of_the_gains_under_the_round(tmp_path, monkeypatch):
    book = a_book(tmp_path)
    book.close_round(0, [a_seed()], noise=EXACT)
    now = book.open_round(1, [a_seed()], noise=EXACT)
    child = values(98.0, 50.5)
    f = [math.log(100 / 98) / 0.01, math.log(50.5 / 50) / 0.01]
    assert book.score("full", child) == pytest.approx(min(f[0] / 0.95, f[1] / 0.05) + 0.05 * sum(f))
    screen = values(9.9, 7.9)
    f = [math.log(10 / 9.9) / 0.01, math.log(7.9 / 8) / 0.01]
    assert book.score("screen", screen) == pytest.approx(min(f[0] / 0.95, f[1] * 0.05) + 0.05 * sum(f))
    zero = tradeoff.balance_score({"cost": 0.0, "speed": 0.0}, now.ranges, now.weights, TWO)
    assert book.score("full", STARTS["full"]) == book.score("screen", STARTS["screen"]) == zero
    other = Balance(0, {"cost": 0.5, "speed": 0.5}, now.ranges)
    assert book.score("full", child, other) != book.score("full", child)
    with pytest.raises(ValueError, match="no gain"):
        book.score("full", values(0.0, 50.0))
    monkeypatch.setattr(tradeoff, "balance_score", lambda *args: 42.0)
    assert book.score("full", child) == 42.0


# -- opening a round -------------------------------------------------------


def the_rows():
    return [
        a_seed(),
        a_row("a", 1, full=values(90.0, 49.0), screen=values(9.0, 8.0)),
        a_row("b", 1, full=values(101.0, 55.0), screen=values(10.0, 9.0)),
        a_row("c", 2, full=values(105.0, 48.0), screen=values(11.0, 7.0)),  # beaten by the start
        a_row("d", 2, screen=values(1.0, 99.0)),  # never past the screen
    ]


def test_round_1_has_the_start_alone_and_ranges_of_1_pct(tmp_path):
    book = a_book(tmp_path)
    now = book.open_round(1, [a_seed()], noise=EXACT)
    assert now == Balance(1, balance_weights(7, 1, ("cost", "speed")), {"cost": (0.0, 0.01), "speed": (0.0, 0.01)}, ("s0",))
    assert book.current is now


def test_open_round_by_hand(tmp_path):
    book = a_book(tmp_path)
    now = book.open_round(3, the_rows(), noise=EXACT)
    assert now.front == ("s0", "a", "b")
    assert now.ranges["cost"] == pytest.approx((-math.log(1.01), math.log(100 / 90)))
    assert now.ranges["speed"] == pytest.approx((math.log(49 / 50), math.log(1.1)))
    said = json.loads(book.path.read_text(encoding="utf-8"))
    assert said["schema"] == 1 and said["final"] == "full" and said["view"] is None
    assert said["measures"] == [{"kpi": "cost", "direction": "lower", "positive": True},
                                {"kpi": "speed", "direction": "higher", "positive": True}]
    assert said["starts"] == STARTS
    assert set(said["rounds"]) == {"3"} and set(said["rounds"]["3"]) == {"weights", "ranges", "front"}
    assert again(book).round(3) == now and again(book).current is None
    assert again(book).round(2) is None


def test_the_front_is_the_curve_with_the_two_sd_margin(tmp_path):
    rows = [a_seed(), a_row("a", 1, full=values(98.5, 50.0), replicates=4), a_row("b", 1, full=values(97.0, 50.0), replicates=4)]
    rows[0]["replicates"] = 4
    # b's cost is 1.5 % below a's and 3 % below the start's; the margin is 2 * 2 % / sqrt(4) = 2 %
    book = a_book(tmp_path)
    assert book.open_round(2, rows, noise=Spread(cost=2.0)).front == ("a", "b")
    wider = a_book(tmp_path / "wider")
    assert wider.open_round(2, rows, noise=Spread(cost=2.0, df=2)).front == ("s0", "a", "b")  # 1.57 times it


def test_a_range_is_at_least_two_sd_of_one_run(tmp_path):
    book = a_book(tmp_path)
    assert book.open_round(1, [a_seed()], noise=Spread(cost=3.0)).ranges["cost"] == pytest.approx((0.0, 0.06))


def test_nothing_without_full_data_beyond_a_limit_or_of_the_round_itself_is_on_the_front(tmp_path):
    far = values(50.0, 100.0)
    rows = the_rows() + [
        a_row("failed", 2, full=far, last_failure="crashed"),
        a_row("gated", 2, full=far, gated="missed = 2 > 0"),
        a_row("repeat over a limit", 2, full=far, rejected=True, behaviour_twin_id="a",
              kpis={**far, "guardrail_violation": 1.0}),
        a_row("no gain", 2, full=values(0.0, 100.0)),
        a_row("no measures", 2, full=far, stage_measures={}),
        a_row("this round's", 3, full=far),
    ]
    book = a_book(tmp_path)
    assert book.open_round(3, rows, noise=EXACT).front == ("s0", "a", "b")
    for other in ("a", "gated"):  # a repeat is judged by its own numbers
        repeat = a_row("repeat", 2, full=values(90.0, 49.0), rejected=True, behaviour_twin_id=other)
        book = a_book(tmp_path / other)
        assert book.open_round(3, [*rows, repeat], noise=EXACT).front == ("s0", "a", "b", "repeat")


def test_a_repeat_that_breaks_a_gate_of_the_config_is_off_the_front(tmp_path):
    """A repeat is stopped before `evaluate.gates` is judged, so its row says nothing of a gate on a
    measure of the config's own: the book judges its numbers against the gates itself (issue 108)."""
    gate, far = GateConfig("missed", max=0), values(50.0, 100.0)
    rows = the_rows() + [
        a_row("gated", 2, full=far, gated="missed = 2 > 0", kpis={**far, "missed": 2.0}),
        a_row("repeat", 2, full=far, rejected=True, behaviour_twin_id="gated", kpis={**far, "missed": 2.0}),
        a_row("fine repeat", 2, full=values(90.0, 49.0), rejected=True, behaviour_twin_id="gated",
              kpis={**values(90.0, 49.0), "missed": 0.0}),
    ]
    book = BalanceBook(tmp_path / "work" / BALANCE_FILE, TWO, 7, "full", gates=(gate,))
    for stage, start in STARTS.items():
        book.set_start(stage, start)
    assert book.open_round(3, rows, noise=EXACT).front == ("s0", "a", "b", "fine repeat")
    book.close_round(3, rows, noise=EXACT)
    loaded = BalanceBook.load(book.path, TWO, 7, "full", gates=(gate,))  # the file does not keep the gates
    assert loaded.gates == (gate,)
    assert loaded.open_round(4, rows, noise=EXACT).front == ("s0", "a", "b", "fine repeat")


def test_what_gives_up_too_much_is_off_the_front_the_ranges_the_reference_and_the_growth(tmp_path):
    limited = (COST, Measure("speed", "higher", positive=True, at_worst=(0.1, True)))
    rows = the_rows()
    book = a_book(tmp_path, limited)
    book.close_round(0, rows, noise=EXACT)
    rows += [a_row("out", 3, full=values(50.0, 44.0)),  # gives up 12 %
             a_row("repeat", 3, full=values(50.0, 44.0), rejected=True, behaviour_twin_id="a")]
    book.close_round(2, rows, noise=EXACT)
    plain = book.view
    assert book.close_round(3, rows, noise=EXACT) is False
    assert book.view == plain and "out" not in entry(book, 3)["reference"]
    assert book.open_round(4, rows, noise=EXACT).front == ("s0", "a", "b")
    wide = a_book(tmp_path / "wide", limited)  # 12 % is within 10 % and the noise margin of 2 * 2 %
    assert {"out", "repeat"} <= set(wide.open_round(4, rows, noise=Spread(speed=1.0)).front)
    once = a_row("s1", 0, full=values(99.0, 1.0), operator=SEED)  # a starting point of before: not a combination
    first = a_book(tmp_path / "again", limited)
    assert first.open_round(4, [once, *rows], noise=EXACT).front == ("s0", "a", "b")


def test_the_last_writing_of_a_row_is_the_one_that_counts(tmp_path):
    rows = [*the_rows(), a_row("a", 2, full=values(50.0, 100.0), last_failure="crashed")]
    assert a_book(tmp_path).open_round(3, rows, noise=EXACT).front == ("s0", "b")


def test_a_resumed_round_reads_its_balance_back_although_the_noise_and_the_rows_have_moved(tmp_path):
    book = a_book(tmp_path)
    written = book.open_round(3, the_rows(), noise=EXACT)
    resumed = again(book)
    more = [*the_rows(), a_row("e", 2, full=values(50.0, 100.0))]
    assert resumed.open_round(3, more, noise=Spread(cost=50.0)) == written
    assert resumed.current == written == resumed.round(3)
    assert resumed.score("full", values(95.0, 52.0)) == book.score("full", values(95.0, 52.0))


def test_the_balances_of_a_book_loaded_from_disk_are_the_same(tmp_path):
    book = a_book(tmp_path)
    for number in range(1, 8):
        mine = book.open_round(number, [a_seed()], noise=EXACT)
        assert again(book).round(number) == mine
    assert again(book).open_round(8, [a_seed()], noise=EXACT) == book.open_round(8, [a_seed()], noise=EXACT)


def test_round_0_has_no_balance_to_open(tmp_path):
    book = a_book(tmp_path)
    with pytest.raises(ValueError):
        book.open_round(0, [a_seed()], noise=EXACT)
    book.close_round(0, [a_seed()], noise=EXACT)
    assert book.round(0) is None


# -- closing a round -------------------------------------------------------


def entry(book, number):
    return json.loads(book.path.read_text(encoding="utf-8"))["rounds"][str(number)]


def test_round_0_closes_with_the_start_as_the_reference_and_the_first_view(tmp_path):
    book = a_book(tmp_path)
    assert book.close_round(0, [a_seed()], noise=EXACT) is True
    assert entry(book, 0) == {"changed": True, "reference": ["s0"]}
    assert book.view == Balance(0, {"cost": 0.5, "speed": 0.5}, {"cost": (0.0, 0.01), "speed": (0.0, 0.01)}, ("s0",))
    assert again(book).view == book.view


def test_a_round_that_adds_to_the_curve_moves_the_reference_and_one_that_does_not_keeps_it(tmp_path):
    book = a_book(tmp_path)
    rows = [a_seed()]
    book.close_round(0, rows, noise=EXACT)
    book.open_round(1, rows, noise=EXACT)
    rows += [a_row("a", 1, full=values(90.0, 49.0)), a_row("x", 1, full=values(101.0, 49.0))]
    assert book.close_round(1, rows, noise=EXACT) is True
    assert entry(book, 1)["reference"] == ["s0", "a"]
    assert entry(book, 1)["weights"] == balance_weights(7, 1, ("cost", "speed"))  # the round's balance is kept
    book.open_round(2, rows, noise=EXACT)
    rows += [a_row("y", 2, full=values(95.0, 48.0)), a_row("z", 2, screen=values(1.0, 99.0))]
    assert book.close_round(2, rows, noise=EXACT) is False
    assert entry(book, 2)["reference"] == ["s0", "a"]
    rows.append(a_row("again", 3, full=values(90.0, 49.0)))  # equal to a member: on the curve, and adds nothing
    assert book.close_round(3, rows, noise=EXACT) is False
    rows.append(a_row("gated", 4, full=values(10.0, 490.0), gated="missed = 2 > 0"))
    assert book.close_round(4, rows, noise=EXACT) is False
    assert book.close_round(5, rows, noise=EXACT) is False  # a round without a combination
    assert again(book).close_round(5, rows, noise=EXACT) is False


def test_a_member_lost_from_the_curve_makes_no_growth_of_its_own(tmp_path):
    book = a_book(tmp_path)
    rows = [a_seed(), a_row("a", 1, full=values(90.0, 50.0))]
    book.close_round(0, rows, noise=EXACT)
    assert book.close_round(1, rows, noise=EXACT) is True
    assert entry(book, 1)["reference"] == ["a"]


def test_growth_within_the_noise_is_none_until_it_adds_up(tmp_path):
    """No ratchet: the reference stays at the last round that grew the curve, so slow progress crosses the margin of
    1.75 sd (0.0175) in the third round of 0.006 and not in the second."""
    book = a_book(tmp_path)
    rows = [a_seed()]
    noise = Spread(cost=1.0)
    book.close_round(0, rows, noise=noise)
    changed = []
    for number in range(1, 7):
        rows.append(a_row(f"c{number}", number, full=values(100.0 * math.exp(-0.006 * number), 50.0)))
        changed.append(book.close_round(number, rows, noise=noise))
    assert changed == [False, False, True, False, False, True]
    assert entry(book, 2)["reference"] == ["s0"]


@pytest.mark.parametrize("df", [math.inf, 11, 2])
def test_the_settled_margin_does_not_move_with_the_degrees_of_freedom(tmp_path, df):
    """1.75 sd of the estimate as it is. A wider one on a poor estimate would call an improving search settled more often."""
    for moved, grew in ((0.0174, False), (0.0176, True)):
        book, start = a_book(tmp_path, starts={"full": {"cost": 100.0, "drift": 5.0}}, measures=(COST, DRIFT)), {"cost": 100.0, "drift": 5.0}
        rows = [a_row("s0", 0, full=start, operator=SEED)]
        noise = Spread(df, cost=1.0)  # 1 % of 100
        book.close_round(0, rows, noise=noise)
        rows.append(a_row("a", 1, full={"cost": 100.0 * math.exp(-moved), "drift": 5.0}))
        assert book.close_round(1, rows, noise=noise) is grew


def test_closing_a_round_twice_says_what_it_said_and_writes_nothing(tmp_path):
    book = a_book(tmp_path)
    rows = [a_seed(), a_row("a", 1, full=values(90.0, 49.0))]
    book.close_round(0, rows, noise=EXACT)
    assert book.close_round(1, rows, noise=EXACT) is True
    written = book.path.read_bytes()
    rows.append(a_row("b", 1, full=values(50.0, 100.0)))
    for same in (book, again(book)):
        assert same.close_round(1, rows, noise=Spread(cost=50.0)) is True
        assert same.close_round(0, rows, noise=EXACT) is True
    assert book.path.read_bytes() == written


def test_a_round_s_verdict_does_not_read_later_rounds(tmp_path):
    book = a_book(tmp_path)
    rows = [a_seed(), a_row("a", 1, full=values(90.0, 49.0)), a_row("b", 2, full=values(80.0, 60.0))]
    book.close_round(0, rows, noise=EXACT)
    book.close_round(1, rows, noise=EXACT)
    assert entry(book, 1)["reference"] == ["s0", "a"]
    assert book.close_round(2, rows, noise=EXACT) is True
    assert entry(book, 2)["reference"] == ["b"]


def test_the_reference_is_a_copy_of_the_curve_not_the_pool(tmp_path):
    """A list that grew with the rows would cover each new round by itself."""
    book = a_book(tmp_path)
    rows = [a_seed()]
    book.close_round(0, rows, noise=EXACT)
    first = book.open_round(1, rows, noise=EXACT)
    rows.append(a_row("a", 1, full=values(90.0, 51.0)))
    book.close_round(1, rows, noise=EXACT)
    kept = entry(book, 1)["reference"]
    book.open_round(2, rows, noise=EXACT)
    rows += [a_row("b", 2, full=values(80.0, 52.0)), a_row("c", 2, full=values(85.0, 40.0))]
    book.close_round(2, rows, noise=EXACT)
    assert kept == entry(book, 1)["reference"] == ["a"] and first.front == ("s0",)
    assert entry(book, 2)["reference"] == ["b"]


def test_the_view_moves_with_every_closed_round_and_not_with_the_balance(tmp_path):
    book = a_book(tmp_path)
    rows = [a_seed()]
    book.close_round(0, rows, noise=EXACT)
    first = book.view
    book.open_round(1, rows, noise=EXACT)
    rows += [a_row("a", 1, full=values(90.0, 49.0)), a_row("b", 1, full=values(101.0, 55.0))]
    assert book.view == first
    book.close_round(1, rows, noise=EXACT)
    assert book.view.weights == {"cost": 0.5, "speed": 0.5} and book.view.round == 0
    assert book.view.ranges["cost"] == pytest.approx((-math.log(1.01), math.log(100 / 90)))
    book.close_round(2, rows, noise=Spread(cost=20.0))  # a flat round, at another noise
    assert book.view.ranges["cost"][1] - book.view.ranges["cost"][0] == pytest.approx(0.4)
    assert again(book).view == book.view


# -- the points the score's noise is read at --------------------------------


def test_points_are_the_start_and_the_front_at_the_stage_asked(tmp_path):
    book = a_book(tmp_path)
    assert book.points("full") == [{"cost": 0.0, "speed": 0.0}]  # before round 1
    rows = the_rows()
    del rows[2]["stage_measures"]["screen"]
    book.open_round(3, rows, noise=EXACT)
    assert book.points("full") == [{"cost": 0.0, "speed": 0.0}, book.gains("full", values(90.0, 49.0)),
                                   book.gains("full", values(101.0, 55.0))]
    assert book.points("screen") == [{"cost": 0.0, "speed": 0.0}, book.gains("screen", values(9.0, 8.0))]


def test_a_resumed_book_has_the_points_back_once_it_is_told_the_rows(tmp_path):
    book = a_book(tmp_path)
    book.open_round(3, the_rows(), noise=EXACT)
    resumed = again(book)
    resumed.note(the_rows())
    resumed.current = resumed.round(3)
    assert resumed.points("full") == book.points("full") and len(resumed.points("full")) == 3


# -- the file ---------------------------------------------------------------


def test_a_missing_or_unreadable_file_loads_empty(tmp_path):
    book = a_book(tmp_path)
    book.close_round(0, the_rows(), noise=EXACT)
    book.open_round(1, the_rows(), noise=EXACT)
    good = json.loads(book.path.read_text(encoding="utf-8"))
    assert again(book).starts == STARTS

    def empty():
        loaded = again(book)
        return loaded.starts == {} and loaded.view is None and loaded.round(1) is None and loaded.current is None

    def change(*path, to):
        wrong = copy.deepcopy(good)
        place = wrong
        for step in path[:-1]:
            place = place[step]
        place[path[-1]] = to
        book.path.write_text(json.dumps(wrong), encoding="utf-8")

    for text in ("", "{", "[]", "null", "7", '{"schema": 1}', "\x00"):
        book.path.write_text(text, encoding="utf-8")
        assert empty(), text
    for path, to in (
        (("schema",), 2), (("measures",), None), (("measures",), []), (("measures", 0, "direction"), "up"), (("starts",), []),
        (("starts", "full"), {"cost": 1.0}), (("starts", "full", "cost"), "1"), (("starts", "full", "cost"), math.nan),
        (("rounds",), [1]), (("rounds", "1"), None), (("rounds", "1", "weights"), {"cost": 1.0}),
        (("rounds", "1", "weights", "cost"), 0.0), (("rounds", "1", "weights", "cost"), True),
        (("rounds", "1", "ranges", "cost"), [1.0]), (("rounds", "1", "ranges", "cost"), [1.0, 1.0]),
        (("rounds", "1", "ranges", "cost"), [0.0, math.inf]), (("rounds", "1", "front"), "s0"), (("rounds", "1", "front"), [1]),
        (("rounds", "0", "changed"), "yes"), (("rounds", "0", "reference"), None), (("rounds", "x"), {}),
        (("view",), 3), (("view", "weights"), {}), (("final",), None),
    ):
        change(*path, to=to)
        assert empty(), (path, to)
    book.path.unlink()
    assert empty()
    change("schema", to=1)
    assert not empty()


def test_a_file_that_is_held_open_for_a_moment_is_read_again_and_is_never_taken_for_no_file(tmp_path, monkeypatch):
    book = a_book(tmp_path)
    book.close_round(0, [a_seed()], noise=EXACT)
    read, pauses, calls = Path.read_text, [], []

    def held(times):
        calls.clear()
        pauses.clear()

        def read_text(path, *args, **kwargs):
            calls.append(path)
            if len(calls) <= times:
                raise PermissionError(13, "in use")
            return read(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", read_text)

    monkeypatch.setattr(balance.time, "sleep", pauses.append)
    held(3)
    assert again(book).starts == STARTS and len(calls) == 4
    held(99)
    with pytest.raises(PermissionError):
        again(book)
    assert len(pauses) == 5 and sum(pauses) == pytest.approx(0.5)
    held(99)
    with pytest.raises(PermissionError):
        under_view([a_seed()], tmp_path)


def test_every_round_is_one_line_of_the_file(tmp_path):
    book = a_book(tmp_path)
    book.close_round(0, the_rows(), noise=EXACT)
    for number in (1, 2, 3):
        book.open_round(number, the_rows(), noise=EXACT)
        book.close_round(number, the_rows(), noise=EXACT)
    lines = book.path.read_text(encoding="utf-8").splitlines()
    assert sum('"reference"' in line for line in lines) == 4 and len(lines) < 16


def test_a_file_for_other_measures_or_another_final_stage_loads_empty(tmp_path):
    book = a_book(tmp_path)
    book.open_round(1, [a_seed()], noise=EXACT)
    for measures in ((SPEED, COST), (COST, DRIFT), (COST, Measure("speed", "higher")),
                     (COST, Measure("speed", "lower", positive=True)), (COST, SPEED, DRIFT)):
        assert again(book, measures).starts == {}
    assert again(book, final="other").starts == {}
    # the words and the limit of a measure are no part of it
    assert again(book, (Measure("cost", "lower", says="euros", positive=True, at_worst=(0.1, True)), SPEED)).starts == STARTS


def test_a_loaded_book_that_was_lost_starts_over(tmp_path):
    book = a_book(tmp_path)
    book.path.write_text("{", encoding="utf-8")
    fresh = again(book)
    for stage, start in STARTS.items():
        fresh.set_start(stage, start)
    fresh.close_round(0, [a_seed()], noise=EXACT)
    assert again(book).starts == STARTS and again(book).view == fresh.view


# -- a book that was lost, a start that is run again, a file held open --------


def a_search(book, rounds=6, noise=EXACT, upto=None):
    """Rounds of two combinations, of which the odd ones grow the curve; the flags they were closed with."""
    rows, flags = [a_seed()], {}
    flags[0] = book.close_round(0, rows, noise=noise)
    for number in range(1, rounds + 1):
        book.open_round(number, rows, noise=noise)
        grown = 3.0 * ((number + 1) // 2)
        rows += [a_row(f"a{number}", number, full=values(100.0 - grown, 50.0), screen=values(9.0, 8.0)),
                 a_row(f"b{number}", number, full=values(100.0, 50.0 + grown), screen=values(10.0, 8.5))]
        if upto is None or number <= upto:
            flags[number] = book.close_round(number, rows, noise=noise)
    return rows, flags


@pytest.mark.parametrize("known", [(0, 1, 2, 3, 4, 5, 6), (0, 1, 2, 5), ()])
def test_a_lost_book_is_rebuilt_from_the_rows_and_the_recorded_flags(tmp_path, known):
    """Whatever flags are on record, the rebuilt ones are the live ones, and so is all the rest."""
    book = a_book(tmp_path)
    rows, flags = a_search(book)
    assert flags == {0: True, 1: True, 2: False, 3: True, 4: False, 5: True, 6: False}
    lost = BalanceBook(tmp_path / "lost" / BALANCE_FILE, TWO, 7, "full")
    lost.restore(STARTS, {n: flags[n] for n in known}, rows, 6, noise=EXACT)
    assert lost.starts == book.starts and lost.round(6) == book.round(6)
    last = 6 if 6 in known else 5  # the last round without a record is the driver's to close
    assert {n: lost.changed(n) for n in range(7)} == {**{n: flags[n] for n in range(last + 1)}, **({} if last == 6 else {6: None})}
    for number in range(last + 1):
        assert entry(lost, number)["reference"] == entry(book, number)["reference"]
    if last == 6:
        assert lost.view == book.view
    assert again(lost).starts == STARTS and again(lost).round(6) == book.round(6)
    assert lost.close_round(6, rows, noise=EXACT) is flags[6] and lost.view == book.view
    assert lost.open_round(7, rows, noise=EXACT) == book.open_round(7, rows, noise=EXACT)


def test_a_recorded_flag_stands_where_today_s_noise_would_say_otherwise(tmp_path):
    book = a_book(tmp_path)
    rows, flags = a_search(book, 4)
    lost = BalanceBook(tmp_path / "lost" / BALANCE_FILE, TWO, 7, "full")
    loud = Spread(cost=90.0, speed=90.0)  # no round would add anything by so much noise
    lost.restore(STARTS, flags, rows, 4, noise=loud)
    assert {n: lost.changed(n) for n in range(5)} == flags
    unrecorded = BalanceBook(tmp_path / "other" / BALANCE_FILE, TWO, 7, "full")
    unrecorded.restore(STARTS, {}, rows, 4, noise=loud)
    assert [unrecorded.changed(n) for n in range(4)] == [True, False, False, False]


def test_a_restored_round_is_drawn_from_the_rows_before_it(tmp_path):
    book = a_book(tmp_path)
    rows, flags = a_search(book, 2, upto=1)
    lost = BalanceBook(tmp_path / "lost" / BALANCE_FILE, TWO, 7, "full")
    lost.restore(STARTS, flags, [*rows, a_row("z", 2, full=values(1.0, 900.0))], 2, noise=EXACT)
    assert lost.round(2) == book.round(2) and lost.round(1) is None and lost.changed(2) is None


def test_what_a_book_has_is_not_rebuilt(tmp_path):
    book = a_book(tmp_path)
    rows, _ = a_search(book, 3, upto=2)
    before = [entry(book, n) for n in range(3)], book.round(3)
    book.restore(STARTS, {n: n == 2 for n in range(3)}, rows, 3, noise=Spread(cost=9.0))
    assert ([entry(book, n) for n in range(3)], book.round(3)) == before


def test_restoring_holds_no_list_that_grows_with_the_rows(tmp_path):
    book = BalanceBook(tmp_path / "work" / BALANCE_FILE, TWO, 7, "full")
    rows, flags = a_search(a_book(tmp_path / "live"), 3)
    starts = {stage: dict(kept) for stage, kept in STARTS.items()}
    book.restore(starts, flags, rows, 3, noise=EXACT)
    kept = entry(book, 3)["reference"]
    starts["full"]["cost"] = 1.0
    rows.append(a_row("z", 4, full=values(1.0, 900.0)))
    assert book.starts == STARTS and entry(book, 3)["reference"] == kept
    assert book.close_round(4, rows, noise=EXACT) is True  # and the new round is not covered by itself


def test_a_start_that_is_run_again_starts_the_book_over(tmp_path):
    """One that fails after the screen leaves the screen's new value alone, not beside the old full one."""
    book = a_book(tmp_path)
    a_search(book, 2)
    book.new_start()
    assert (book.starts, book.start, book.view, book.current, book.round(1), book.changed(0)) == ({}, None, None, None, None, None)
    book.set_start("screen", values(20.0, 4.0))
    found = again(book)
    assert found.starts == {"screen": values(20.0, 4.0)} and found.start is None and found.round(1) is None


def test_the_view_has_the_curve_of_the_last_closed_round_also_when_it_is_read_back(tmp_path):
    book = a_book(tmp_path)
    a_search(book, 1)
    assert book.view.front == again(book).view.front == ("a1", "b1")


def test_a_book_that_cannot_be_written_for_now_goes_on_and_is_written_whole_the_next_time(tmp_path, monkeypatch):
    book = a_book(tmp_path)
    rows = [a_seed()]
    written = book.path.read_bytes()

    def held(path, text):
        raise PermissionError(13, "in use")

    with monkeypatch.context() as patch:
        patch.setattr(balance, "_atomic_write", held)
        assert book.close_round(0, rows, noise=EXACT) is True
        now = book.open_round(1, rows, noise=EXACT)
    assert book.unsaved and book.current is now and book.path.read_bytes() == written
    assert book.save() and not book.unsaved
    assert again(book).round(1) == now and again(book).changed(0) is True


def test_a_book_that_stays_held_open_says_what_to_do(tmp_path, monkeypatch):
    book = a_book(tmp_path)

    def held(path, *args, **kwargs):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(Path, "read_text", held)
    monkeypatch.setattr(balance.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError, match="balance.json is held open by another program"):
        again(book)


def test_a_row_the_view_cannot_score_shows_no_score_of_another_round(tmp_path):
    book = a_book(tmp_path, (DRIFT, Measure("toll", "lower", says="toll")), starts={"full": {"drift": 1.0, "toll": 1.0}})
    book.close_round(0, [a_row("s0", 0, full={"drift": 1.0, "toll": 1.0}, operator=SEED)], noise=EXACT)
    row = a_row("far", 1, full={"drift": 1e308, "toll": 1.0}, score=5.0, public_score=5.0, ranking_score=5.0, stage_scores={"full": 5.0})
    (shown,) = under_view([row], tmp_path)
    assert (shown["score"], shown["public_score"], shown["ranking_score"], shown["stage_scores"]) == (None, None, None, {})
    failed = {**row, "last_failure": "crashed", "score": -1e9, "stage_measures": {"full": {"drift": 2.0, "toll": 1.0}}}
    (shown,) = under_view([failed], tmp_path)
    assert (shown["score"], shown["public_score"], shown["ranking_score"]) == (None, None, None)
    assert shown["stage_scores"] == {"full": book.score("full", {"drift": 2.0, "toll": 1.0}, book.view)}


# -- rows under one balance --------------------------------------------------


def a_viewed_run(tmp_path):
    book = a_book(tmp_path)
    book.close_round(0, [a_seed()], noise=EXACT)
    book.open_round(1, [a_seed()], noise=EXACT)
    book.close_round(1, the_rows(), noise=EXACT)
    return book


def test_rescored_scores_every_stage_and_the_deepest_one_is_the_score(tmp_path):
    book = a_viewed_run(tmp_path)
    measured = {"full": values(90.0, 49.0), "screen": values(9.0, 8.0)}
    scores, score = rescored(measured, failed=False, stages=("static", "screen", "full"), book=book, balance=book.view)
    assert scores == {stage: book.score(stage, measured[stage], book.view) for stage in measured}
    assert score == scores["full"]
    only, score = rescored({"screen": measured["screen"]}, failed=False, stages=("static", "screen", "full"), book=book,
                           balance=book.view)
    assert set(only) == {"screen"} and score == scores["screen"]
    assert rescored(measured, failed=True, stages=("screen", "full"), book=book, balance=book.view) == (scores, None)
    assert rescored({}, failed=False, stages=("screen",), book=book, balance=book.view) == ({}, None)
    current, _ = rescored(measured, failed=False, stages=("screen", "full"), book=book, balance=None)
    assert current["full"] == book.score("full", measured["full"])  # no balance named: the round's
    # a stage that gives no gain any more (a starting point run again) has no score, and raises nothing
    scores, score = rescored({**measured, "full": values(0.0, 1.0)}, failed=False, stages=("screen", "full"), book=book,
                             balance=book.view)
    assert set(scores) == {"screen"} and score is None


def test_a_score_no_number_holds_is_an_error_and_is_left_out_of_a_rescoring(tmp_path):
    """What passed in one round may be out of reach of another's balance: that stage has no score in it."""
    book = a_book(tmp_path, (DRIFT, Measure("toll", "lower", says="toll")), starts={"full": {"drift": 1.0, "toll": 1.0}})
    far = Balance(1, {"drift": 0.5, "toll": 0.5}, {"drift": (0.0, 0.1), "toll": (0.0, 0.1)})
    for drift, toll in ((1e308, 1.0), (-1e308, 1.0), (1e308, 1e308)):
        with pytest.raises(ValueError, match="no number holds"):
            book.score("full", {"drift": drift, "toll": toll}, far)
        measured = {"full": {"drift": drift, "toll": toll}}
        assert rescored(measured, failed=False, stages=["full"], book=book, balance=far) == ({}, None)


def test_under_view_puts_every_row_on_one_scale(tmp_path):
    book = a_viewed_run(tmp_path)
    rows = []
    for row in the_rows():
        row.update(score=random.random(), public_score=random.random(), ranking_score=None, stage_scores={"screen": 5.0, "full": 6.0})
        row["behaviour_values"] = {stage: {"kpis": {"cost": 1.0}, "vectors": {}, "score": 9.0} for stage in row["stage_measures"]}
        rows.append(row)
    rows[1]["last_failure"] = "crashed"
    rows[2]["ranking_score"] = 3.0
    refused = {"id": "r", "generation": 1, "score": None, "rejected": True, "stage_measures": {}, "stage_scores": {}}
    never_ran = {"id": "q", "generation": 1, "score": -1e9, "last_failure": "crashed", "balance_round": 1}
    before = copy.deepcopy(rows)
    seen = under_view([*rows, refused, never_ran], tmp_path)
    assert rows == before and never_ran["score"] == -1e9  # copies
    assert seen[-2] == refused and seen[-1] == {**never_ran, "score": None}
    for row, shown in zip(rows, seen):
        expected = {stage: book.score(stage, measured, book.view) for stage, measured in row["stage_measures"].items()}
        assert shown["stage_scores"] == expected
        assert {stage: kept["score"] for stage, kept in shown["behaviour_values"].items()} == expected
        assert all(kept["kpis"] == {"cost": 1.0} for kept in shown["behaviour_values"].values())
        if row["last_failure"]:
            assert shown["score"] is None and shown["public_score"] is None
        else:
            deepest = expected.get("full", expected["screen"])
            assert shown["score"] == shown["public_score"] == deepest
            assert shown["ranking_score"] == (deepest if row["ranking_score"] is not None else None)
        touched = {"score", "public_score", "ranking_score", "stage_scores", "behaviour_values"}
        assert {k: v for k, v in shown.items() if k not in touched} == {k: v for k, v in row.items() if k not in touched}


def test_without_a_view_the_rows_of_a_trade_off_have_no_score_and_any_other_run_s_are_themselves(tmp_path):
    """Scores of several rounds have no one scale: no score rather than one of each."""
    rows = [{**row, "score": 3.0, "stage_scores": {"full": 3.0}, "behaviour_values": {"full": {"kpis": {}, "score": 3.0}}}
            for row in the_rows()]
    plain = [{"id": "a", "generation": 1, "score": 1.5}]

    def seen():
        assert under_view(plain, tmp_path) is plain
        return [(r["score"], r["stage_scores"], r["behaviour_values"]) for r in under_view(rows, tmp_path)]

    nothing = [(None, {}, {"full": {"kpis": {}}})] * len(rows)
    assert seen() == nothing  # no file
    book = a_book(tmp_path)
    assert seen() == nothing  # no view yet
    book.path.write_text("{", encoding="utf-8")
    assert seen() == nothing  # damaged
    assert all(row["score"] == 3.0 for row in rows)


# -- how often a search is called settled -------------------------------------


def settled_share(monkeypatch, tmp_path, *, kpis, rounds, drift=None, truth=None, trials=400, each=8, sd=1.0, df=math.inf):
    """The share of `trials` made-up searches called settled at some round by the product's own rule: the round is
    closed by the book, `plan.converged` reads the rounds' events, with the window of a study of these measures.
    `each` combinations a round with full data; their true values in round r are `drift[k] * (r - 1)` on measure k, or
    `truth(rng, r)`; their noise is normal, independent, with an `sd` of 1 on every measure; the start is one more
    combination, at 0.
    The book knows the noise (`df` infinite), or has one estimate of it per measure with `df` degrees of freedom, drawn
    once per search (`s^2 = chi^2_df / df`, independent per measure) and kept, as a calibration of the start is; other
    models of the estimate give other rates."""
    monkeypatch.setattr(balance, "_atomic_write", lambda path, text: None)
    measures = tuple(Measure(kpi, "higher") for kpi in kpis)
    min_rounds = _min_rounds(SimpleNamespace(evaluate=SimpleNamespace(score=SimpleNamespace(measures=measures))))
    rng, settled = random.Random(f"{kpis}/{rounds}/{drift}"), 0
    for trial in range(trials):
        def draw(number):
            if truth is not None:
                at = truth(rng, number) if number else (0.0,) * len(kpis)
            else:
                at = [max(0, number - 1) * move for move in drift]
            return {kpi: rng.gauss(mean, sd) for kpi, mean in zip(kpis, at)}

        known = {kpi: sd if math.isinf(df) else sd * math.sqrt(rng.gammavariate(df / 2, 2 / df)) for kpi in kpis}
        noise = Spread(df, **known)
        book = BalanceBook(tmp_path / "none.json", measures, trial, "full")
        first = draw(0)
        book.set_start("full", first)
        rows = [a_row("s0", 0, full=first, operator=SEED)]
        events = []

        def close(number):
            events.append({"type": "generation_finished", "generation": number, "round_best": None, "best_fitness": None,
                           "curve_changed": book.close_round(number, rows, noise=noise)})

        close(0)
        for number in range(1, rounds + 1):
            rows += [a_row(f"{number}-{n}", number, full=draw(number)) for n in range(each)]
            close(number)
            if converged(round_records(events), planned_rounds=rounds, min_rounds=min_rounds).converged:
                settled += 1
                break
    return settled / trials


def test_a_flat_search_of_two_measures_is_called_settled_within_6_rounds_more_than_90_pct_of_the_time(monkeypatch, tmp_path):
    assert settled_share(monkeypatch, tmp_path, kpis=("a", "b"), rounds=6, drift=(0, 0)) > 0.90


def test_a_flat_search_of_three_measures_is_called_settled_within_12_rounds_more_than_95_pct_of_the_time(monkeypatch, tmp_path):
    assert settled_share(monkeypatch, tmp_path, kpis=("a", "b", "c"), rounds=12, drift=(0, 0, 0)) > 0.95


def test_a_gain_of_1_sd_a_round_on_every_measure_is_called_settled_less_than_6_pct_of_the_time(monkeypatch, tmp_path):
    assert settled_share(monkeypatch, tmp_path, kpis=("a", "b"), rounds=6, drift=(1, 1)) < 0.06


def test_a_gain_of_1_sd_a_round_on_one_of_two_measures_is_called_settled_within_12_rounds_less_than_8_pct_of_the_time(
    monkeypatch, tmp_path,
):
    assert settled_share(monkeypatch, tmp_path, kpis=("a", "b"), rounds=12, drift=(1, 0), trials=250) < 0.08
