"""The status document: one answer for the terminal, for `--json` and for the
dashboard.

Most tests here build a run directory by hand -- a few events, a lock, a
heartbeat -- because the states that matter most (running, stalled, died
without a word) are exactly the ones a finished test run is never in.
"""

from __future__ import annotations

import json
import math
import os
import random
import statistics
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from _strength import reps

from evolvekit.cli import main
from evolvekit.config import load_config
from evolvekit.search.driver import Driver
from evolvekit.status import SCHEMA, build_status, life_note, render_text, round_spread_s
from tests.conftest import EXAMPLE_CONFIG

NOW = datetime(2026, 9, 19, 12, 0, 0, tzinfo=timezone.utc)


def _ts(seconds_ago: float) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).isoformat(timespec="milliseconds")


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


STAGES = [
    {"id": "static", "kind": "builtin-static", "timeout_s": 30, "seeds": 1, "final": False},
    {"id": "full", "kind": "command", "timeout_s": 600, "seeds": 1, "final": True},
]


class RunDir:
    """A run directory written by hand, one event at a time."""

    def __init__(self, path: Path, *, pid: int | None = None, session: str = "s1") -> None:
        self.path = path
        self.path.mkdir(parents=True, exist_ok=True)
        self.pid = os.getpid() if pid is None else pid
        self.session = session
        self.seq = 0

    def event(self, type: str, seconds_ago: float, **fields) -> None:
        self.seq += 1
        record = {
            "seq": self.seq, "ts": _ts(seconds_ago), "session": self.session,
            "pid": self.pid, "type": type, **fields,
        }
        with (self.path / "events.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    def started(self, seconds_ago: float, *, planned: int = 5, first: int = 1, **extra) -> None:
        self.event(
            "run_started", seconds_ago, objective="cost", direction="minimize",
            stages=STAGES, first_generation=first, generations_planned=planned,
            resumed=first > 1,
            budget={"max_usd": 2.0, "max_tokens": 1000, "max_full_evals_per_day": 8},
            stop={"patience": 4, "epsilon": 0.0}, **extra,
        )

    def lock(self) -> None:
        (self.path / ".lock").write_text(json.dumps({"pid": self.pid}), encoding="utf-8")

    def heartbeat(self, seconds_ago: float, **state) -> None:
        payload = {"ts": _ts(seconds_ago), "pid": self.pid, "session": self.session,
                   "interval_s": 5.0, "beats": 3, **state}
        (self.path / "heartbeat.json").write_text(json.dumps(payload), encoding="utf-8")

    def row(self, cid: str, generation: int, cost: float, **extra) -> None:
        record = {
            "id": cid, "generation": generation, "block": f"COST = {cost}\n",
            "operator": "human-seed" if generation == 0 else "rewrite",
            "score": -cost, "kpis": {"cost": cost}, "rejected": False, "competes": True,
            "stages_reached": ["static", "full"], **extra,
        }
        with (self.path / "runs.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    def evaluation(self, cid: str, seconds_ago: float, cost: float, *, seed: int = 0,
                   duration: float = 10.0, **extra) -> None:
        common = {"candidate_id": cid, "stage": "full", "seed": seed, "private": False}
        self.event("eval_started", seconds_ago + duration, timeout_s=600, **common)
        self.event("eval_finished", seconds_ago, ok=True, duration_s=duration,
                   kpis={"cost": cost}, **common, **extra)


# -- is it alive? ----------------------------------------------------------


def test_a_directory_that_does_not_exist_is_reported_and_not_created(tmp_path):
    document = build_status(tmp_path / "typo")
    assert document["health"]["state"] == "missing"
    assert not (tmp_path / "typo").exists()


def test_an_empty_directory_is_empty(tmp_path):
    assert build_status(tmp_path)["health"]["state"] == "empty"


def test_a_run_with_a_live_owner_and_a_fresh_heartbeat_is_running(tmp_path):
    run = RunDir(tmp_path)
    run.started(100)
    run.event("generation_started", 90, generation=1, children_planned=3)
    run.event("eval_started", 40, candidate_id="g001-c0002", stage="full", seed=0,
              private=False, timeout_s=600)
    run.lock()
    run.heartbeat(2, phase="evaluating", generation=1)

    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "running" and health["pid_alive"] is True
    assert health["generation"] == {"current": 1, "last_finished": None, "last_planned": 5}
    assert health["evaluations"]["in_flight"] == 1
    (flight,) = health["in_flight"]
    assert flight["candidate_id"] == "g001-c0002" and flight["stage"] == "full"
    assert flight["running_s"] == pytest.approx(40.0) and flight["timeout_s"] == 600
    assert health["elapsed_s"] == pytest.approx(100.0)


def test_a_live_process_whose_heartbeat_went_quiet_is_stalled(tmp_path):
    run = RunDir(tmp_path)
    run.started(4000)
    run.lock()
    run.heartbeat(1800, phase="evaluating")
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "stalled"
    assert "1800 s old" in health["detail"] and "slept" in health["detail"]


@pytest.mark.skipif(
    sys.platform not in ("win32", "linux"), reason="process start times are read on Windows and Linux"
)
def test_a_pid_handed_to_a_process_younger_than_the_lock_is_not_the_owner(tmp_path):
    """A run killed with its `.lock` left behind, whose pid Windows (or a
    reboot) has since given to an unrelated process: that process started after
    the lock was written, so it cannot be the run -- which crashed, and did not
    merely stall."""
    run = RunDir(tmp_path)
    run.started(4000)
    (tmp_path / ".lock").write_text(
        json.dumps({"pid": os.getpid(), "started": "2000-01-01T00:00:00+00:00"}), encoding="utf-8"
    )
    run.heartbeat(1800, phase="evaluating")
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "crashed" and health["pid_alive"] is False
    assert "another process" in health["detail"]


def test_an_evaluation_far_past_its_timeout_is_a_stall_too(tmp_path):
    run = RunDir(tmp_path)
    run.started(2000)
    run.event("eval_started", 900, candidate_id="g001-c0002", stage="full", seed=0,
              private=False, timeout_s=600)
    run.lock()
    run.heartbeat(1, phase="evaluating")
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "stalled" and "timeout of 600 s" in health["detail"]


def test_a_run_whose_process_vanished_without_a_closing_event_crashed(tmp_path):
    run = RunDir(tmp_path, pid=_dead_pid())
    run.started(500)
    run.event("eval_started", 300, candidate_id="g001-c0002", stage="full", seed=0,
              private=False, timeout_s=600)
    run.lock()  # a killed process leaves its lock behind
    run.heartbeat(290, phase="evaluating")

    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "crashed" and "left no closing event" in health["detail"]
    assert health["in_flight"] == [], "a dead process has nothing in flight"
    assert health["evaluations"]["abandoned"] == 1
    # Counted up to the last thing it wrote, not up to now.
    assert health["elapsed_s"] == pytest.approx(200.0)


def test_a_reused_pid_cannot_make_a_finished_run_look_alive(tmp_path):
    """No lock file means not running, whoever owns the pid today."""
    run = RunDir(tmp_path)  # this very process: certainly alive
    run.started(500)
    run.heartbeat(1, phase="evaluating")
    assert build_status(tmp_path, now=NOW)["health"]["state"] == "crashed"


@pytest.mark.parametrize(
    "closing, fields, state, fragment",
    [
        ("run_finished", {"stop_reason": "stop.patience reached"}, "finished", "stop.patience reached"),
        ("run_interrupted", {}, "interrupted", "Ctrl+C"),
        ("run_crashed", {"error": "KeyError: 'x'"}, "crashed", "KeyError: 'x'"),
    ],
)
def test_a_session_that_said_how_it_ended_is_believed(tmp_path, closing, fields, state, fragment):
    run = RunDir(tmp_path)
    run.started(100)
    run.event(closing, 10, **fields)
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == state and fragment in health["detail"]
    assert health["elapsed_s"] == pytest.approx(90.0)


def test_a_directory_from_before_the_event_log_is_unknown_not_wrong(tmp_path):
    RunDir(tmp_path).row("g000-c0001", 0, 100.0)
    document = build_status(tmp_path, now=NOW)
    assert document["health"]["state"] == "unknown"
    assert "older evolvekit" in document["health"]["detail"]
    assert document["progress"]["baseline"]["id"] == "g000-c0001"


# -- quiet, silent, gone ---------------------------------------------------


def _live_run(tmp_path, *, last_finished: float | None = None, duration: float = 10.0, **beat):
    """A live run whose last run finished `last_finished` seconds ago."""
    run = RunDir(tmp_path)
    run.started(500)
    if last_finished is not None:
        run.evaluation("g001-c0001", last_finished, 5.0, duration=duration)
    run.lock()
    run.heartbeat(2, **{"phase": "evaluating", "generation": 1, **beat})
    return run


def test_a_run_whose_runs_finish_on_time_is_ok(tmp_path):
    _live_run(tmp_path, last_finished=5)
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "running" and health["note"] == "ok"
    assert health["quiet_s"] == pytest.approx(5.0) and health["typical_run_s"] == pytest.approx(10.0)


def test_nothing_finished_for_twice_a_typical_run_is_quiet(tmp_path):
    _live_run(tmp_path, last_finished=19)
    assert build_status(tmp_path, now=NOW)["health"]["note"] == "ok"
    (tmp_path / "events.jsonl").unlink()
    _live_run(tmp_path, last_finished=21)
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["note"] == "quiet" and health["quiet_s"] == pytest.approx(21.0)


def test_without_a_typical_run_length_nothing_is_quiet(tmp_path):
    _live_run(tmp_path)
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["typical_run_s"] is None and health["note"] == "ok"
    assert health["quiet_s"] == pytest.approx(500.0), "since the session's first event"


def test_an_old_heartbeat_of_a_live_process_is_silent(tmp_path):
    run = _live_run(tmp_path, last_finished=5)
    run.heartbeat(1800, phase="evaluating")
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "stalled" and health["note"] == "silent"
    assert health["over_limit_s"] is None and health["over_limit_of_s"] is None


def test_a_run_a_minute_past_its_limit_is_silent(tmp_path):
    run = _live_run(tmp_path)
    run.event("eval_started", 661, candidate_id="g001-c0002", stage="full", seed=0,
              private=False, timeout_s=600)
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["note"] == "silent" and health["over_limit_s"] == pytest.approx(61.0)
    assert health["over_limit_of_s"] == 600, "the limit of that run"


def test_the_limit_said_is_of_the_run_past_its_own_by_the_most(tmp_path):
    run = _live_run(tmp_path)
    for cid, running, limit in (("g001-c0002", 700, 600), ("g001-c0003", 150, 30), ("g001-c0004", 900, None)):
        run.event("eval_started", running, candidate_id=cid, stage="full", seed=0, private=False,
                  **({"timeout_s": limit} if limit else {}))
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["over_limit_s"] == pytest.approx(120.0) and health["over_limit_of_s"] == 30


def test_a_process_that_is_gone_is_gone(tmp_path):
    run = RunDir(tmp_path, pid=_dead_pid())
    run.started(500)
    run.lock()
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "crashed" and health["note"] == "gone"
    assert health["quiet_s"] is None, "a run that is not live has no quiet time"


def test_a_run_a_person_interrupted_is_not_gone(tmp_path):
    run = RunDir(tmp_path)
    run.started(100)
    run.event("run_interrupted", 10)
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["state"] == "interrupted" and health["note"] == "gone"
    assert life_note(health) == "gone"
    assert life_note(health, stopped_by_person=True) == "ok"


def test_a_finished_run_is_ok(tmp_path):
    run = RunDir(tmp_path)
    run.started(100)
    run.event("run_finished", 10, stop_reason="stop.patience reached")
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["note"] == "ok" and health["longest"] is None and health["over_limit_s"] is None


def test_a_run_writing_its_changes_is_not_quiet(tmp_path):
    _live_run(tmp_path, last_finished=100, phase="breeding")
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["quiet_s"] == pytest.approx(100.0) and health["note"] == "ok"


def test_the_longest_run_in_flight_is_said_with_its_limit(tmp_path):
    run = _live_run(tmp_path)
    run.event("eval_started", 100, candidate_id="g001-c0002", stage="full", seed=0,
              private=False, timeout_s=600)
    run.event("eval_started", 20, candidate_id="g001-c0003", stage="full", seed=0,
              private=False, timeout_s=30)
    health = build_status(tmp_path, now=NOW)["health"]
    assert health["longest"] == {"running_s": pytest.approx(20.0), "timeout_s": 30}
    assert health["over_limit_s"] is None


def test_the_total_of_runs_is_the_finished_and_the_failed(tmp_path):
    run = _live_run(tmp_path)
    run.event("eval_finished", 50, candidate_id="g001-c0002", stage="full", seed=0,
              private=False, ok=False, attempt=1, duration_s=3.0)
    run.evaluation("g001-c0002", 40, 5.0)
    run.event("eval_finished", 30, candidate_id="g001-c0004", stage="full", seed=0,
              private=False, ok=False, abandoned=True, duration_s=3.0)
    evaluations = build_status(tmp_path, now=NOW)["health"]["evaluations"]
    assert (evaluations["done"], evaluations["failed"], evaluations["total"]) == (1, 1, 2)


# -- how long will it take? ------------------------------------------------


def test_the_eta_extrapolates_the_median_generation_and_says_so(tmp_path):
    run = RunDir(tmp_path)
    run.started(100, planned=5)
    run.event("generation_finished", 95, generation=0, duration_s=5.0)  # the seed: not typical
    run.event("generation_finished", 70, generation=1, duration_s=10.0)
    run.event("generation_finished", 40, generation=2, duration_s=30.0)
    run.lock()
    run.heartbeat(1, phase="breeding", generation=3)
    eta = build_status(tmp_path, now=NOW)["health"]["eta"]
    assert eta["seconds"] == pytest.approx(60.0)  # 3 to go x median(10, 30)
    assert "3 generation(s) to go" in eta["basis"] and "stop rule" in eta["basis"]
    assert eta["spread_s"] == pytest.approx(1.28 * 200 ** 0.5 * 3 ** 0.5), "two that took 10 and 30 s, three to go"


def test_a_time_budget_that_ends_the_run_first_shortens_the_eta(tmp_path):
    run = RunDir(tmp_path)
    run.event("run_started", 100, objective="cost", direction="minimize", stages=STAGES, first_generation=1,
              generations_planned=5, resumed=False, budget={"max_hours": 120 / 3600}, stop={"patience": 4, "epsilon": 0.0})
    run.event("generation_finished", 95, generation=0, duration_s=5.0)
    run.event("generation_finished", 70, generation=1, duration_s=10.0)
    run.event("generation_finished", 40, generation=2, duration_s=30.0)
    run.lock()
    run.heartbeat(1, phase="breeding", generation=3)
    eta = build_status(tmp_path, now=NOW)["health"]["eta"]
    assert eta["seconds"] == pytest.approx(20.0, abs=2.0), "120 s of budget, 100 used: before the 60 s the generations need"
    assert "time budget" in eta["basis"]
    assert eta["spread_s"] == 20.0, "it ends within a round of its time"


def test_no_eta_is_invented_before_a_generation_has_finished(tmp_path):
    run = RunDir(tmp_path)
    run.started(100, planned=5)
    run.lock()
    run.heartbeat(1, phase="evaluating", generation=1)
    eta = build_status(tmp_path, now=NOW)["health"]["eta"]
    assert eta["seconds"] is None and "nothing to extrapolate" in eta["basis"] and eta["spread_s"] is None


def test_the_spread_of_rounds_needs_two_and_is_never_nothing():
    assert round_spread_s([], 3) is None and round_spread_s([600.0], 3) is None
    assert round_spread_s([600.0, 600.0], 4) == pytest.approx(1.28 * 0.05 * 600 * 2), "rounds of one length may still vary"
    assert round_spread_s([600.0, 700.0], 0) == 0.0


def test_every_stopping_criterion_reports_how_far_along_it_is(tmp_path):
    run = RunDir(tmp_path)
    run.started(100, planned=5)
    run.row("g000-c0001", 0, 100.0)
    run.row("g001-c0002", 1, 100.0)  # flat
    run.row("g002-c0003", 2, 100.0)  # flat
    run.event("generation_finished", 10, generation=2, duration_s=5.0)
    (tmp_path / "usage.jsonl").write_text(
        json.dumps({"generation": 1, "usd": 0.5, "input_tokens": 300, "output_tokens": 50}) + "\n",
        encoding="utf-8",
    )
    limits = {l["name"]: l for l in build_status(tmp_path, now=NOW)["health"]["limits"]}
    assert (limits["generations"]["used"], limits["generations"]["cap"]) == (2, 5)
    assert limits["budget.max_usd"]["used"] == pytest.approx(0.5)
    assert limits["budget.max_tokens"]["used"] == 350
    assert (limits["stop.patience"]["used"], limits["stop.patience"]["cap"]) == (2, 4)


def _rising_by_less_than_the_noise(tmp_path, **finished):
    run = RunDir(tmp_path)
    run.event("run_started", 100, objective="cost", direction="minimize", stages=STAGES,
              first_generation=1, generations_planned=5, resumed=False,
              budget={"max_usd": 2.0}, stop={"patience": 4, "epsilon": None})
    for generation, cost in enumerate((100.0, 99.8, 99.6)):   # each step 0.2, the noise epsilon 0.5
        run.row(f"g00{generation}-c000{generation + 1}", generation, cost)
    run.event("generation_finished", 10, generation=2, duration_s=5.0, **finished)
    return {l["name"]: l for l in build_status(tmp_path, now=NOW)["health"]["limits"]}


def test_the_flat_count_is_the_stop_policys_own_with_the_epsilon_it_used(tmp_path):
    """The policy recorded 2 flat generations against epsilon 0.5 (no ratchet:
    99.6 is 0.4 above 100.0); a reading of the series with epsilon 0 says 0."""
    limits = _rising_by_less_than_the_noise(tmp_path, flat_generations=2, stop_epsilon=0.5)
    assert limits["stop.patience"]["used"] == 2


def test_a_run_from_before_the_recorded_flat_count_is_read_from_the_series(tmp_path):
    """No `flat_generations` on the event: the series with the automatic
    epsilon's floor (1e-6), where each 0.2 step is an improvement."""
    assert _rising_by_less_than_the_noise(tmp_path)["stop.patience"]["used"] == 0


# -- is it improving, and is that real? ------------------------------------


def _two_candidates(tmp_path, baseline_costs, best_costs):
    run = RunDir(tmp_path)
    run.started(1000)
    run.row("g000-c0001", 0, sum(baseline_costs) / len(baseline_costs))
    run.row("g001-c0002", 1, sum(best_costs) / len(best_costs), parent_id="g000-c0001")
    for seed, cost in enumerate(baseline_costs):
        run.evaluation("g000-c0001", 900 - seed, cost, seed=seed)
    for seed, cost in enumerate(best_costs):
        run.evaluation("g001-c0002", 500 - seed, cost, seed=seed)
    return build_status(tmp_path, now=NOW)["progress"]


def test_improvement_is_a_percentage_of_the_baseline_in_the_objectives_own_units(tmp_path):
    progress = _two_candidates(tmp_path, [200.0], [190.0])
    assert progress["baseline"]["objective"] == 200.0 and progress["best"]["objective"] == 190.0
    assert progress["improvement"]["pct"] == pytest.approx(5.0)
    assert progress["improvement"]["objective_abs"] == pytest.approx(10.0)
    assert [p["improvement_pct"] for p in progress["series"]] == [pytest.approx(0.0), pytest.approx(5.0)]


def test_a_single_sample_is_never_called_an_improvement_or_a_failure_to_improve(tmp_path):
    improvement = _two_candidates(tmp_path, [200.0], [190.0])["improvement"]
    assert improvement["verdict"] == "unknown" and "seeds: N" in improvement["why"]


def test_a_gain_that_holds_on_every_shared_seed_is_clear(tmp_path):
    progress = _two_candidates(tmp_path, [200.0, 210.0, 190.0], [190.0, 199.0, 181.0])
    assert progress["best"]["n"] == 3 and progress["best"]["sd"] is not None
    improvement = progress["improvement"]
    assert improvement["verdict"] == "clear" and improvement["n"] == 3
    assert improvement["ci95"][0] > 0
    assert "never saw" in improvement["why"], "selection bias has to be named"
    assert "3 case(s)" in improvement["why"] and "seed(s)" not in improvement["why"], "n counts cases"


def test_the_schema_is_2_since_the_live_verdict_counts_cases_not_runs():
    """A0 (D3) dropped `progress.improvement.t` and made `n` count cases: a
    key that changed meaning or disappeared bumps the schema."""
    assert SCHEMA == 2


def test_the_live_verdict_calls_pure_noise_clear_about_2_5_percent_of_the_time():
    """Design §10: the live verdict's error rate, simulated. Null gains over 3
    instances x 2 seeds, judged as `status` judges them (per-instance means,
    then the 95 % interval): "clear" is the one-sided 2.5 % tail. The old rule,
    t >= 2 over every run, called the same noise clear far more often (D3)."""
    import random

    from evolvekit.stats import paired_summary, per_instance_means

    rng, trials, clear, old_clear = random.Random(0), 20_000, 0, 0
    for _ in range(trials):
        gains = {(i, s): rng.gauss(0.0, 1.0) for i in range(3) for s in range(2)}
        if paired_summary(per_instance_means(gains))["ci95"][0] > 0:
            clear += 1
        runs = list(gains.values())
        mean, sd = sum(runs) / len(runs), statistics.stdev(runs)
        if mean / (sd / math.sqrt(len(runs))) >= 2:
            old_clear += 1
    assert 0.015 <= clear / trials <= 0.035
    assert old_clear / trials > 0.04, "the old rule over-called noise"


def test_a_gain_smaller_than_the_seed_to_seed_swing_is_within_noise(tmp_path):
    improvement = _two_candidates(
        tmp_path, [200.0, 210.0, 190.0], [230.0, 170.0, 197.0]
    )["improvement"]
    assert improvement["verdict"] == "within noise"
    assert improvement["pct"] == pytest.approx(0.5)  # a number that looks like progress


def test_a_seed_evaluated_again_after_an_abort_is_the_baseline(tmp_path):
    """A run whose seed failed aborts; run again, it evaluates the seed again
    and records a second seed row. The baseline is the attempt that worked,
    not the one that failed."""
    from evolvekit.status import candidate_detail

    run = RunDir(tmp_path)
    run.started(1000)
    run.row("g000-c0001", 0, 1000.0, competes=False, last_failure="stage full: exit code 1")
    run.row("g000-c0002", 0, 200.0)
    run.row("g001-c0003", 1, 190.0, parent_id="g000-c0002")
    progress = build_status(tmp_path, now=NOW)["progress"]
    assert progress["baseline"]["id"] == "g000-c0002"
    assert progress["improvement"]["pct"] == pytest.approx(5.0)
    assert "seed (g000-c0002)" in candidate_detail(tmp_path, "g001-c0003")["diff_vs_seed"]


def test_gains_that_do_not_vary_are_judged_in_the_direction_of_their_mean(tmp_path):
    """The best losing by exactly 1 on every shared seed has no spread, and the
    verdict used to read "mean gain -1, t = inf ... within noise"."""
    run = RunDir(tmp_path)
    run.started(1000)
    # Ranked best (its recorded score says so, e.g. through the hold-out-aware
    # ranking), yet behind the baseline on every seed both were run on.
    run.row("g000-c0001", 0, 200.0)
    run.row("g001-c0002", 1, 190.0, parent_id="g000-c0001")
    for seed, (base, best) in enumerate([(200.0, 201.0), (210.0, 211.0), (190.0, 191.0)]):
        run.evaluation("g000-c0001", 900 - seed, base, seed=seed)
        run.evaluation("g001-c0002", 500 - seed, best, seed=seed)
    improvement = build_status(tmp_path, now=NOW)["progress"]["improvement"]
    assert improvement["verdict"] == "worse"
    assert improvement["ci95"] == [pytest.approx(-1.0), pytest.approx(-1.0)] and "within noise" not in improvement["why"]


def test_gains_that_do_not_vary_and_help_are_clear(tmp_path):
    improvement = _two_candidates(tmp_path, [200.0, 210.0, 190.0], [199.0, 209.0, 189.0])["improvement"]
    assert improvement["verdict"] == "clear" and improvement["ci95"][0] == pytest.approx(1.0)


def test_the_live_verdict_and_the_final_check_agree_when_no_run_failed(tmp_path):
    """D3: `status` judged t >= 2 over every (instance, seed) run; `confirm`
    judged a 95 % interval over per-instance means. Same runs, same answer now.
    Only for a run directory with no failed pairs: `confirm` counts a pair one
    side failed as that side's loss, and `status` does not impute failures.
    The live verdict is the frequentist interval; the final check's decision
    is the posterior's, and its frequentist block is the same test."""
    from evolvekit.confirm import confirm
    from tests.test_confirm import _write_config, _write_run

    config_path = _write_config(tmp_path, seeds=2)
    run_dir = _write_run(tmp_path, config_path, {"g003-c0012": {"params": {"x": -0.05}, "score": -95.0}})
    # Seed 1002 is the one the solver fails on (medium, x != 0): left out, so no pair failed.
    comparison = confirm(load_config(config_path), run_dir, seeds=[1001, 1003], label="same", log=lambda m: None)
    assert all(r["ok"] for r in comparison.runs), "the agreement is claimed for runs without failures"
    summary = comparison.per_candidate["g003-c0012"]["summary"]["frequentist"]

    run = RunDir(run_dir)
    stages = [STAGES[0], {**STAGES[1], "instances": ["small", "medium", "large"]}]
    run.event("run_started", 1000, objective="cost", direction="minimize", stages=stages,
              first_generation=1, generations_planned=5, budget={}, stop={})
    names = {"baseline": "g000-c0001", "g003-c0012": "g003-c0012"}
    for r in comparison.runs:
        run.event("eval_finished", 900, candidate_id=names[r["configuration"]], stage="full", seed=r["seed"],
                  private=False, instance=r["instance"], ok=r["ok"], duration_s=1.0, kpis=r["kpis"])
    improvement = build_status(run_dir, now=NOW)["progress"]["improvement"]

    assert improvement["n"] == summary["n"] == 3
    assert improvement["mean_gain"] == pytest.approx(summary["mean"])
    assert improvement["ci95"] == pytest.approx(summary["ci95"])
    expected = "clear" if summary["ci95"][0] > 0 else "worse" if summary["ci95"][1] < 0 else "within noise"
    assert improvement["verdict"] == expected == "clear"
    assert "never saw" in improvement["why"], "the selection caveat stays"


def test_the_live_verdict_per_instance_averages_log_ratios(tmp_path):
    """S4 in status too: halving on one instance and doubling on another is no gain."""
    run = RunDir(tmp_path)
    stages = [STAGES[0], {**STAGES[1], "instances": ["a", "b"]}]
    run.event("run_started", 1000, objective="cost", direction="minimize", stages=stages,
              first_generation=1, generations_planned=5, budget={}, stop={})
    run.row("g000-c0001", 0, 100.0)
    run.row("g001-c0002", 1, 90.0, parent_id="g000-c0001")
    for seed in range(2):
        for instance, mine in (("a", 50.0), ("b", 200.0)):
            for cid, cost in (("g000-c0001", 100.0), ("g001-c0002", mine)):
                run.event("eval_finished", 900, candidate_id=cid, stage="full", seed=seed, private=False,
                          instance=instance, ok=True, duration_s=1.0, kpis={"cost": cost})
    improvement = build_status(tmp_path, now=NOW)["progress"]["improvement"]
    assert improvement["n"] == 2 and improvement["mean_gain"] == pytest.approx(0.0, abs=1e-9)


def test_one_instance_run_many_times_is_one_case_not_many(tmp_path):
    run = RunDir(tmp_path)
    stages = [STAGES[0], {**STAGES[1], "instances": ["a"]}]
    run.event("run_started", 1000, objective="cost", direction="minimize", stages=stages,
              first_generation=1, generations_planned=5, budget={}, stop={})
    run.row("g000-c0001", 0, 100.0)
    run.row("g001-c0002", 1, 90.0, parent_id="g000-c0001")
    for seed in range(3):
        for cid, cost in (("g000-c0001", 100.0 + seed), ("g001-c0002", 90.0 + seed)):
            run.event("eval_finished", 900, candidate_id=cid, stage="full", seed=seed, private=False,
                      instance="a", ok=True, duration_s=1.0, kpis={"cost": cost})
    improvement = build_status(tmp_path, now=NOW)["progress"]["improvement"]
    assert improvement["verdict"] == "unknown" and improvement["n"] == 1
    assert "one instance run many times is one case" in improvement["why"]


# -- what is the best, and how does it differ? ------------------------------

PARAM_BLOCK = '# PARAMS: {{"ALPHA": [0.0, 10.0], "STEPS": [1, 9]}}\nALPHA = {alpha}\nSTEPS = {steps}\n'


def _sweep(tmp_path):
    run = RunDir(tmp_path)
    run.started(1000)
    run.row("g000-c0001", 0, 50.0, block=PARAM_BLOCK.format(alpha=5.0, steps=3))
    for i, (alpha, steps, cost) in enumerate(
        [(1.0, 3, 90.0), (3.0, 8, 70.0), (6.0, 2, 40.0), (8.0, 5, 20.0), (9.5, 7, 10.0)], start=2
    ):
        run.row(f"g001-c{i:04d}", 1, cost, parent_id="g000-c0001",
                block=PARAM_BLOCK.format(alpha=alpha, steps=steps))
    return build_status(tmp_path, now=NOW)


def test_a_vetoed_candidate_is_never_the_best(tmp_path):
    run = RunDir(tmp_path)
    run.started(1000)
    run.row("g000-c0001", 0, 200.0)
    run.row("g001-c0002", 1, 150.0, parent_id="g000-c0001", competes=False,
            veto="holdout below the seed's -195")
    run.row("g001-c0003", 1, 190.0, parent_id="g000-c0001")
    assert build_status(tmp_path, now=NOW)["progress"]["best"]["id"] == "g001-c0003"


def test_a_row_written_before_the_veto_is_judged_by_it(tmp_path):
    """`competes: true` was stored, but its hold-out is below the seed's: the
    resumed search keeps it out, so status must not name it either."""
    run = RunDir(tmp_path)
    run.started(1000)
    run.row("g000-c0001", 0, 200.0, private_score=-200.0)
    run.row("g001-c0002", 1, 150.0, parent_id="g000-c0001", private_score=-210.0)
    run.row("g001-c0003", 1, 190.0, parent_id="g000-c0001", private_score=-195.0)
    document = build_status(tmp_path, now=NOW)
    assert document["progress"]["best"]["id"] == "g001-c0003"
    kept = next(c for c in document["candidates"] if c["id"] == "g001-c0002")
    assert kept["competes"] is False and kept["veto"] == "holdout below the seed's -200"
    # What the dashboard's "Unfinished" and "Kept out by the hold-out" filters split on.
    others = [c for c in document["candidates"] if c["id"] != "g001-c0002"]
    assert all(c["veto"] is None for c in others)


def test_the_best_candidate_comes_with_its_diff_and_its_parameters(tmp_path):
    best = _sweep(tmp_path)["best"]
    assert best["id"] == "g001-c0006" and best["lineage"] == ["g000-c0001"]
    assert "-ALPHA = 5.0" in best["diff_vs_seed"] and "+ALPHA = 9.5" in best["diff_vs_seed"]
    alpha = next(p for p in best["parameters"] if p["name"] == "ALPHA")
    assert (alpha["default"], alpha["value"], alpha["changed"]) == (5.0, 9.5, True)
    assert (alpha["low"], alpha["high"]) == (0.0, 10.0)


def test_parameters_are_ranked_by_how_strongly_they_go_with_the_score(tmp_path):
    parameters = _sweep(tmp_path)["parameters"]
    assert parameters["available"] is True
    names = [item["name"] for item in parameters["items"]]
    assert names == ["ALPHA", "STEPS"], "ALPHA orders the scores perfectly; STEPS does not"
    alpha = parameters["items"][0]
    assert alpha["importance"]["value"] == pytest.approx(1.0) and alpha["importance"]["n"] == 5, "five children moved it"
    assert alpha["importance"]["sign"] == 1  # a higher ALPHA goes with a higher score
    assert sum(alpha["coverage"]) == 6 and alpha["coverage"][9] == 1
    assert alpha["distinct_values"] == 6
    assert "interactions" in parameters["why"]


TYPED = [
    {"name": "K", "type": "int", "low": 1, "high": 20, "default": 1},
    {"name": "MODE", "type": "choice", "choices": ["a", "b", "c"], "default": "a"},
]


def _typed_run(path: Path, rows: list[tuple[int, int, str, float]], *, parameters=TYPED) -> dict:
    """A typed run: one row per (generation, K, MODE, cost)."""
    run = RunDir(path)
    run.started(1000, parameters=parameters)
    for i, (generation, k, mode, cost) in enumerate(rows, start=1):
        run.row(f"g{generation:03d}-c{i:04d}", generation, cost, params={"K": k, "MODE": mode},
                **({"parent_id": "g000-c0001"} if generation else {}))
    return build_status(path, now=NOW)


ORDERED = [(0, 1, "a", 80.0), *[(1, k, mode, 80.0 - 10 * i)
                                for i, (k, mode) in enumerate([(2, "a"), (3, "a"), (4, "b"), (5, "b"),
                                                               (6, "b"), (7, "c"), (8, "c")], start=1)]]


def test_importance_carries_a_permutation_p_with_999_shuffles(tmp_path):
    """A4.3 (S9), decision 16: the strength is read off each child's change from its parent, set
    against its siblings' (here the seven children of the starting point, one round), with how often
    999 shuffles go with it as strongly: p = (1 + count) / 1000; none under five children compared."""
    from evolvekit import status

    assert status.PERMUTATIONS == 999 and status.PERMUTATION_MIN_N == 5
    items = {i["name"]: i for i in _typed_run(tmp_path / "eight", ORDERED)["parameters"]["items"]}
    k = items["K"]["importance"]
    assert k["value"] == pytest.approx(1.0) and k["n"] == 7 and k["shuffles"] == 999 and k["sign"] == 1
    assert k["p"] <= 0.01 and round(k["p"] * 1000) == pytest.approx(k["p"] * 1000)
    mode = items["MODE"]["importance"]
    assert mode["n"] == 7, "the two children that kept the starting point's 'a' are compared too"
    assert mode["value"] > 0.8 and mode["shuffles"] == 999 and 0 < mode["p"] <= 1, "a three-way choice gets a p too"
    few = {i["name"]: i for i in _typed_run(tmp_path / "four", ORDERED[:4])["parameters"]["items"]}
    assert few["K"]["importance"]["value"] == pytest.approx(1.0) and few["K"]["importance"]["n"] == 3
    assert few["K"]["importance"]["p"] is None and few["K"]["importance"]["shuffles"] == 999


def test_the_permutation_p_is_the_same_whatever_order_the_settings_come_in(tmp_path):
    from evolvekit import status

    a = ([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0], [3.0, 1.0, 4.0, 1.5, 5.0, 9.0, 2.0])
    b = ([7.0, 1.0, 2.0, 6.0, 3.0, 5.0, 4.0], [2.0, 7.0, 1.0, 8.0, 2.5, 8.5, 0.5])
    first = (status._permutation_p(*a), status._permutation_p(*b))
    second = (status._permutation_p(*b), status._permutation_p(*a))
    assert first == second[::-1]
    forward = {i["name"]: i["importance"]["p"] for i in _typed_run(tmp_path / "f", ORDERED)["parameters"]["items"]}
    backward = {i["name"]: i["importance"]["p"]
                for i in _typed_run(tmp_path / "b", ORDERED, parameters=TYPED[::-1])["parameters"]["items"]}
    assert forward == backward


def _null_rate(rng, rows: int, trials: int) -> float:
    from evolvekit import status

    hits = 0
    for _ in range(trials):
        xs = [rng.random() for _ in range(rows)]
        ys = [rng.gauss(0.0, 1.0) for _ in range(rows)]
        hits += status._permutation_p(xs, ys) < 0.1
    return hits / trials


def test_the_permutation_p_is_below_0_1_in_about_10_percent_of_null_studies():
    """Independent value and score, 8 ranked rows, 2000 seeded trials (random.Random(20261114)).
    Builder check 9.35 % +- 0.65; measured here 9.65 % +- 0.66; asserts [7.5, 11.5] %. At 5 rows the
    discreteness gives less (builder 8.0 % +- 0.6, here 8.40 % +- 0.62): asserts <= 11 %."""
    import random

    rng = random.Random(20261114)
    eight, five = _null_rate(rng, 8, 2000), _null_rate(rng, 5, 2000)
    se8, se5 = math.sqrt(eight * (1 - eight) / 2000), math.sqrt(five * (1 - five) / 2000)
    print(f"P(p < 0.1) under the null: 8 rows {eight:.2%} +- {se8:.2%}; 5 rows {five:.2%} +- {se5:.2%}")
    assert 0.075 <= eight <= 0.115
    assert five <= 0.11


LINEAGE_ITEMS = {"float": {"name": "X", "type": "float", "low": 0.0, "high": 1.0},
                 "bool": {"name": "X", "type": "bool", "default": False}}


def lineage_rows(rng, *, kind: str = "float", effect: float = 0.0, rounds: int = 10, children: int = 8,
                 settings: int = 6, top: int = 3, drawn: float = 0.4, step: float = 0.3, noise: float = 0.5) -> list[dict]:
    """A lineage-shaped search, as the driver writes its rows (the A4 statistician's shapes): each round
    breeds `children` from the `top` elites so far; a share `drawn` are drawn anew (`param_tpe`: a new
    value and a new quality from the other settings), the rest are `param_local` moves of 1-3 of
    `settings` settings (X moves with chance 2/settings: by sd 0.1, or a bool flips) inheriting the
    parent's quality plus a step. The score is that quality + `effect` * X + noise (sd `noise`): X does
    nothing at `effect` 0."""
    start = False if kind == "bool" else 0.5
    rows = [{"id": "c0", "generation": 0, "parent_id": None, "operator": "human-seed", "params": {"X": start},
             "q": 0.0, "score": rng.gauss(0.0, noise), "competes": True}]
    for g in range(1, rounds + 1):
        elites = sorted(rows, key=lambda r: -r["score"])[:top]
        for _ in range(children):
            parent = rng.choice(elites)
            px = parent["params"]["X"]
            if rng.random() < drawn:
                x = rng.random() < 0.5 if kind == "bool" else rng.random()
                q, operator = rng.gauss(-0.5, 1.0), "param_tpe"
            else:
                moves = rng.random() < rng.randint(1, 3) / settings
                if kind == "bool":
                    x = (not px) if moves else px
                else:
                    x = min(1.0, max(0.0, px + rng.gauss(0.0, 0.1))) if moves else px
                q, operator = parent["q"] + rng.gauss(0.0, step), "param_local"
            rows.append({"id": f"c{len(rows)}", "generation": g, "parent_id": parent["id"], "operator": operator,
                         "params": {"X": x}, "q": q, "score": q + effect * float(x) + rng.gauss(0.0, noise),
                         "competes": True})
    return rows


def lineage_importance(rows: list[dict], kind: str = "float") -> dict:
    """`importance` of X for these rows, through the function `_parameter` calls."""
    from evolvekit import status

    return status._importance(LINEAGE_ITEMS[kind], [(r, r["params"]) for r in rows], {r["id"]: r for r in rows},
                              lambda r: dict(r["params"]) if r else {})


def _rate(hits: int, n: int) -> tuple[float, float]:
    rate = hits / n
    return rate, math.sqrt(rate * (1 - rate) / n)


def _lineage_rate(seed: int, trials: int, **kw) -> tuple[float, float, float, int]:
    """P(p < 0.1) of X over `trials` lineage searches, the raw values' within-round reading beside it,
    and how many searches had a p."""
    from evolvekit import status

    rng = random.Random(seed)
    hits = raw = n = 0
    kind = kw.get("kind", "float")
    for _ in range(trials):
        rows = lineage_rows(rng, **kw)
        got = lineage_importance(rows, kind)
        if got["p"] is None:
            continue
        n += 1
        hits += got["p"] < 0.1
        ranked = rows[1:]
        raw += (status._permutation_p([float(r["params"]["X"]) for r in ranked], [r["score"] for r in ranked],
                                      rounds=[r["generation"] for r in ranked]) or 1.0) < 0.1
    rate, se = _rate(hits, n)
    return rate, se, raw / n, n


@pytest.mark.stats
def test_a_setting_that_does_nothing_in_a_lineage_shaped_search_reads_p_below_0_1_in_about_10_percent():
    """Decision 16: children of one elite share its value and its quality, so the raw values cannot be
    shuffled -- a setting that does nothing went with the score in 40-63 % of such searches. Siblings
    can: 10 rounds of 8, 1000 seeded trials (random.Random(20261116)). Measured 11.1 % +- 1.0 (other shapes
    of the statistician's: 6.9-12.0 %); the raw values shuffled within rounds on the same searches
    60.2 %. Asserts [7.5, 14] % and the raw >= 45 %. The 1000 trials run under
    EVOLVEKIT_TEST_STRENGTH=full; the quick count is 550, at which both edges of the band still lie
    more than 2 SE from 11.1 %."""
    trials = reps(1000, 550)
    rate, se, raw, n = _lineage_rate(20261116, trials)
    print(f"null number, lineage: siblings {rate:.2%} +- {se:.2%}; raw within rounds {raw:.2%} ({n} of {trials} had a p)")
    assert 0.075 <= rate <= 0.14
    assert raw >= 0.45


@pytest.mark.slow
@pytest.mark.stats
def test_a_switch_that_does_nothing_in_a_lineage_shaped_search_reads_p_below_0_1_in_about_10_percent():
    """The same for a bool, which a search moves one way more than the other: 1000 seeded trials
    (random.Random(20261119)). Measured 10.1 % +- 1.0 (raw values within rounds: 19.4 %); asserts
    [7, 13.5] %. The 1000 trials run under EVOLVEKIT_TEST_STRENGTH=full; the quick count is 450, at
    which both edges still lie more than 2 SE from 10.1 %."""
    trials = reps(1000, 450)
    rate, se, raw, n = _lineage_rate(20261119, trials, kind="bool")
    print(f"null switch, lineage: siblings {rate:.2%} +- {se:.2%}; raw within rounds {raw:.2%} ({n} of {trials} had a p)")
    assert 0.07 <= rate <= 0.135


@pytest.mark.slow
@pytest.mark.stats
def test_a_setting_that_matters_in_a_lineage_shaped_search_reads_p_below_0_1_in_about_40_percent():
    """Power: X moves the score by 5 over its range, ten noise sds (a local move of sd 0.1 then shifts the
    score by about 0.5, against a score change's noise of about 0.8); 500 seeded trials
    (random.Random(20261117)). Measured 39.4 % +- 2.2; asserts [30, 48] %. Small effects at small steps are
    not found: the reading says where to look, not what is true. The 500 trials run under
    EVOLVEKIT_TEST_STRENGTH=full; the quick count is 150 (the near edge, 8.6 points, is 2.2 SE away)."""
    trials = reps(500, 150)
    rate, se, _, n = _lineage_rate(20261117, trials, effect=5.0)
    print(f"real number (effect 5), lineage: p < 0.1 in {rate:.2%} +- {se:.2%} ({n} of {trials})")
    assert 0.30 <= rate <= 0.48


@pytest.mark.slow
@pytest.mark.stats
def test_a_switch_that_matters_in_a_lineage_shaped_search_reads_p_below_0_1_in_about_55_percent():
    """Power for a bool worth one noise sd (0.5): 500 seeded trials (random.Random(20261120)). Measured
    55.0 % +- 2.2; asserts [45, 65] %. The 500 trials run under EVOLVEKIT_TEST_STRENGTH=full; the quick
    count is 120 (either edge, 10 points, is 2.2 SE away)."""
    trials = reps(500, 120)
    rate, se, _, n = _lineage_rate(20261120, trials, kind="bool", effect=0.5)
    print(f"real switch (effect 0.5), lineage: p < 0.1 in {rate:.2%} +- {se:.2%} ({n} of {trials})")
    assert 0.45 <= rate <= 0.65


def test_only_siblings_are_compared_and_a_child_drawn_anew_is_left_out():
    """A child counts (`n`) when it shares its round and its parent with another counted child; one that
    kept its parent's value is compared too (a change of 0). A `param_tpe` or `param_lhs` child's value
    is drawn afresh: its change from the parent would carry the parent's own level back in."""
    rows = [{"id": "c0", "generation": 0, "parent_id": None, "params": {"X": 0.5}, "score": 0.0},
            {"id": "c1", "generation": 1, "parent_id": "c0", "operator": "param_local", "params": {"X": 0.6},
             "score": 1.0},
            {"id": "c2", "generation": 1, "parent_id": "c0", "operator": "param_local", "params": {"X": 0.5},
             "score": 2.0},
            {"id": "c3", "generation": 1, "parent_id": "c0", "operator": "param_tpe", "params": {"X": 0.9},
             "score": 3.0},
            {"id": "c4", "generation": 2, "parent_id": "c1", "operator": "rewrite", "params": {"X": 0.4},
             "score": 0.5},
            {"id": "c5", "generation": 2, "parent_id": "gone", "operator": "param_local", "params": {"X": 0.1},
             "score": 0.5}]
    got = lineage_importance(rows)
    assert got["n"] == 2 and got["p"] is None, "c1 and c2 are siblings; c3 was drawn, c4 has none, c5's parent is gone"
    assert got["value"] is None, "two points are not a correlation"


@pytest.mark.slow
def test_the_permutation_p_on_300_rows_and_8_settings_stays_quick():
    """Review focus 5: a long run's status page stays quick -- precomputed ranks, one dot product per
    shuffle, the shuffles drawn once per run's rounds. Losing any of the three costs several times
    the work. Judged against this machine's own speed (`_speed`), where the bound was one second:
    a desktop takes 0.9 s, and a shared runner took 2 s with nothing lost."""
    import random

    from _speed import cpu_s, unit_s

    from evolvekit import status

    rng = random.Random(7)
    rounds = [g for g in range(30) for _ in range(10)]
    ys = [rng.gauss(0.0, 1.0) for _ in rounds]
    settings = [[rng.random() for _ in rounds] for _ in range(7)] + [[rng.choice("abc") for _ in rounds]]
    ps = []

    def every_setting():
        ps[:] = [status._permutation_p(xs, ys, None if i < 7 else status._correlation_ratio, rounds=rounds)
                 for i, xs in enumerate(settings)]

    unit = unit_s()
    took = cpu_s(every_setting, before=status._shuffles.cache_clear)  # from nothing each time: the shuffles too
    print(f"8 settings x 300 rows: {took:.3f} s, {took / unit:.1f} units")
    assert all(p is not None for p in ps)
    assert took < 15 * unit


def test_a_problem_without_declared_parameters_says_so(tmp_path):
    run = RunDir(tmp_path)
    run.started(10)
    run.row("g000-c0001", 0, 50.0)
    parameters = build_status(tmp_path, now=NOW)["parameters"]
    assert parameters["available"] is False and "# PARAMS" in parameters["why"]


# -- where does it win and lose? -------------------------------------------


def test_a_per_instance_list_kpi_becomes_a_win_loss_breakdown(tmp_path):
    run = RunDir(tmp_path)
    run.started(1000)
    run.row("g000-c0001", 0, 100.0)
    run.row("g001-c0002", 1, 95.0, parent_id="g000-c0001")
    run.evaluation("g000-c0001", 900, 100.0, vector_kpis={"cost_per_instance": [100.0, 200.0, 50.0]})
    run.evaluation("g001-c0002", 500, 95.0, vector_kpis={"cost_per_instance": [90.0, 210.0, 50.0]})
    instances = build_status(tmp_path, now=NOW)["instances"]
    assert instances["available"] is True and instances["kpi"] == "cost_per_instance"
    assert (instances["wins"], instances["losses"], instances["ties"]) == (1, 1, 1)
    assert [r["improvement_pct"] for r in instances["rows"]] == [
        pytest.approx(10.0), pytest.approx(-5.0), pytest.approx(0.0)
    ]


def test_an_instance_without_a_value_keeps_every_other_instance_in_its_place(tmp_path):
    """An evaluator reports `null` for an instance it found nothing feasible
    on. Dropping it moved every later value up one place: the card compared
    instance 1's baseline with instance 2's best and showed a win that never
    happened."""
    run = RunDir(tmp_path)
    run.started(1000)
    run.row("g000-c0001", 0, 100.0)
    run.row("g001-c0002", 1, 95.0, parent_id="g000-c0001")
    run.evaluation("g000-c0001", 900, 100.0, vector_kpis={"cost_per_instance": [5.0, None, 7.0, 8.0]})
    run.evaluation("g001-c0002", 500, 95.0, vector_kpis={"cost_per_instance": [5.0, 4.0, None, 8.0]})
    instances = build_status(tmp_path, now=NOW)["instances"]
    assert instances["available"] is True
    rows = {r["instance"]: r for r in instances["rows"]}
    assert (rows[1]["baseline"], rows[1]["best"], rows[1]["improvement_pct"]) == (None, 4.0, None)
    assert (rows[2]["baseline"], rows[2]["best"], rows[2]["improvement_pct"]) == (7.0, None, None)
    assert (instances["wins"], instances["losses"], instances["ties"]) == (0, 0, 2)


class _CountingEvents(list):
    """The event log, counting how often it is read from end to end."""

    scans = 0

    def __iter__(self):
        _CountingEvents.scans += 1
        return super().__iter__()


def _per_instance_run(path: Path, candidates: int) -> None:
    run = RunDir(path)
    stages = [STAGES[0], {**STAGES[1], "instances": ["a", "b", "c"], "normalize": "baseline"}]
    run.event("run_started", 1000, objective="cost", direction="minimize", stages=stages,
              first_generation=1, generations_planned=5, budget={}, stop={})
    for index in range(candidates):
        cid = f"g{min(index, 1):03d}-c{index + 1:04d}"
        run.row(cid, min(index, 1), 100.0 - index * 0.01)
        for instance in ("a", "b", "c"):
            run.event("eval_finished", 900, candidate_id=cid, stage="full", seed=0, private=False,
                      instance=instance, ok=True, duration_s=1.0, kpis={"cost": 100.0 - index * 0.01})


def test_the_status_document_reads_the_event_log_a_fixed_number_of_times(tmp_path, monkeypatch):
    """Views that look at one candidate at a time used to scan the whole log
    per candidate: 33 s per document at 2,900 candidates, rebuilt about once a
    second inside the run's own process while a dashboard was open."""
    from evolvekit import status as status_module

    real = status_module.read_events
    monkeypatch.setattr(status_module, "read_events", lambda d: _CountingEvents(real(d)))
    scans = {}
    for candidates in (10, 40):
        _per_instance_run(tmp_path / str(candidates), candidates)
        _CountingEvents.scans = 0
        build_status(tmp_path / str(candidates), now=NOW)
        scans[candidates] = _CountingEvents.scans
    assert scans[40] == scans[10], f"scans grow with the number of candidates: {scans}"


def test_the_export_reads_the_run_once_not_once_per_candidate(tmp_path, monkeypatch):
    from evolvekit import status as status_module
    from evolvekit.dashboard import export_html

    _per_instance_run(tmp_path / "run", 30)
    real, calls = status_module.read_events, []
    monkeypatch.setattr(status_module, "read_events", lambda d: calls.append(d) or real(d))
    export_html(tmp_path / "run", tmp_path / "report.html")
    assert len(calls) <= 2, f"{len(calls)} reads of the event log for 30 candidates"


def test_without_a_per_instance_kpi_the_breakdown_explains_how_to_get_one(tmp_path):
    run = RunDir(tmp_path)
    run.started(10)
    run.row("g000-c0001", 0, 50.0)
    instances = build_status(tmp_path, now=NOW)["instances"]
    assert instances["available"] is False and "per-instance list KPI" in instances["why"]


# -- what went wrong? -------------------------------------------------------


def test_failures_carry_everything_needed_to_reproduce_them(tmp_path):
    run = RunDir(tmp_path)
    run.started(1000)
    run.row("g001-c0002", 1, 0.0, competes=False, last_failure="stage full: exit code 139")
    run.event("eval_started", 610, candidate_id="g001-c0002", stage="full", seed=2,
              private=True, timeout_s=600)
    run.event("eval_finished", 600, candidate_id="g001-c0002", stage="full", seed=2,
              private=True, ok=False, duration_s=10.0, failure="exit code 139",
              stderr_tail="Segmentation fault", argv=["./solver", "--instance", "c101.txt"],
              stderr_log="work/stage_out/g001-c0002.full.private.seed2.stderr.log")
    run.event("candidate_bred", 300, candidate_id="g002-c0003", generation=2, operator="diff",
              ok=False, novelty=None, reason="could not apply response: no SEARCH block matched")
    run.event("candidate_bred", 200, candidate_id="g002-c0004", generation=2, operator="diff",
              ok=False, novelty="duplicate", reason="duplicate: structurally identical")

    failures = build_status(tmp_path, now=NOW)["failures"]
    assert [f["kind"] for f in failures] == ["operator", "evaluation"], "most recent first; a duplicate is not a failure"
    evaluation = failures[1]
    assert evaluation["candidate_id"] == "g001-c0002" and evaluation["generation"] == 1
    assert (evaluation["stage"], evaluation["seed"], evaluation["holdout"]) == ("full", 2, True)
    assert evaluation["failure"] == "exit code 139" and "Segmentation" in evaluation["stderr_tail"]
    assert evaluation["argv"] == ["./solver", "--instance", "c101.txt"]
    assert evaluation["stderr_log"].endswith(".stderr.log")


# -- one broken view must not blank the rest -------------------------------


def test_a_bug_in_one_section_is_reported_and_the_others_survive(tmp_path, monkeypatch):
    from evolvekit import status as status_module

    run = RunDir(tmp_path)
    run.started(10)
    run.row("g000-c0001", 0, 50.0)
    monkeypatch.setattr(
        status_module._Run, "parameters", lambda self: (_ for _ in ()).throw(KeyError("boom"))
    )
    document = build_status(tmp_path, now=NOW)
    assert document["parameters"] is None
    assert any("parameters: KeyError" in error for error in document["errors"])
    assert document["progress"]["baseline"]["objective"] == 50.0


def test_the_document_is_strict_json_even_when_the_run_recorded_nonsense(tmp_path):
    run = RunDir(tmp_path)
    run.started(10)
    with (tmp_path / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"id": "g000-c0001", "generation": 0, "block": "", "operator": "human-seed", '
                     '"score": NaN, "kpis": {"cost": Infinity}}\n')
    document = build_status(tmp_path, now=NOW)
    text = json.dumps(document, allow_nan=False)  # raises if a NaN got through
    assert json.loads(text)["schema"] == SCHEMA


# -- a real run, and the command line --------------------------------------


@pytest.fixture(scope="module")
def finished_run(tmp_path_factory):
    config = load_config(EXAMPLE_CONFIG)
    config = replace(config, search=replace(config.search, scratchpad_every=0))
    run_dir = tmp_path_factory.mktemp("status-demo")
    summary = Driver(config, run_dir=run_dir).run(generations=2)
    return run_dir, summary


@pytest.mark.slow
def test_a_finished_run_reports_what_the_run_itself_reported(finished_run):
    run_dir, summary = finished_run
    document = build_status(run_dir)
    assert document["errors"] == []
    health = document["health"]
    assert health["state"] == "finished" and health["stop_reason"] == summary.stop_reason
    assert health["generation"]["last_finished"] == 2 == health["generation"]["last_planned"]
    assert health["evaluations"]["in_flight"] == 0 and health["evaluations"]["done"] > 0
    assert document["objective"] == {"name": "excess_pct", "direction": "minimize", "known": True, "unit": None}
    progress = document["progress"]
    assert progress["baseline"]["objective"] == pytest.approx(5.871, abs=0.001)
    assert progress["best"]["id"] == summary.best.id
    assert progress["improvement"]["pct"] > 0
    assert document["best"]["diff_vs_seed"].startswith("--- seed")
    assert len(document["candidates"]) == summary.candidates
    assert sum(c["is_best"] for c in document["candidates"]) == 1
    assert document["spend"]["calls"] == int(summary.totals["calls"])
    assert document["spend"]["evaluator_s"] > 0
    assert any(line["message"].startswith("gen 2") for line in document["log_tail"])
    assert document["instances"]["available"] is True  # bins_per_instance


@pytest.mark.slow
def test_status_json_is_the_document_and_the_text_view_is_made_from_it(finished_run, capsys):
    run_dir, _summary = finished_run
    assert main(["status", "--run-dir", str(run_dir), "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["schema"] == SCHEMA and document["health"]["state"] == "finished"

    assert main(["status", "--run-dir", str(run_dir)]) == 0
    text = capsys.readouterr().out
    assert "state        : FINISHED -- stopped: generations exhausted" in text
    assert "improvement  : +" in text
    assert render_text(build_status(run_dir)).splitlines()[1] in text


def test_status_on_a_mistyped_directory_fails_and_leaves_no_trace(tmp_path, capsys):
    assert main(["status", "--run-dir", str(tmp_path / "typo")]) == 1
    assert "MISSING" in capsys.readouterr().out
    assert main(["status", "--run-dir", str(tmp_path / "typo"), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["health"]["state"] == "missing"
    assert not (tmp_path / "typo").exists()


# -- the rhythm of the run, and what is failing most -----------------------


def test_the_generation_ribbon_covers_the_plan_and_marks_what_moved_the_best(tmp_path):
    run = RunDir(tmp_path)
    run.started(1000, planned=5)
    run.row("g000-c0001", 0, 100.0)
    run.row("g001-c0002", 1, 90.0, parent_id="g000-c0001")   # a new best
    run.row("g002-c0003", 2, 95.0, parent_id="g001-c0002")   # not one
    for generation, ago in ((0, 900), (1, 700), (2, 500)):
        run.event("generation_started", ago + 50, generation=generation, children_planned=1)
        run.event("generation_finished", ago, generation=generation, duration_s=50.0, children=1)
    run.event("generation_started", 100, generation=3, children_planned=1)
    run.event("eval_finished", 60, candidate_id="g003-c0004", stage="full", seed=0, private=False,
              ok=False, failure="exit code 134", duration_s=2.0)
    ribbon = build_status(tmp_path, now=NOW)["progress"]["generations"]
    assert [g["generation"] for g in ribbon] == [0, 1, 2, 3, 4, 5]
    assert [g["state"] for g in ribbon] == ["done", "done", "done", "current", "planned", "planned"]
    assert [g["improved"] for g in ribbon] == [False, True, False, False, False, False]
    assert ribbon[1]["duration_s"] == 50.0 and ribbon[1]["best_objective"] == 90.0
    # The failed child has no row yet -- its generation is still running -- but
    # its id says where it belongs.
    assert ribbon[3]["failed"] == 1


def test_failures_are_counted_by_reason_because_ten_crashes_are_one_problem(tmp_path):
    run = RunDir(tmp_path)
    run.started(100)
    for i, (stage, failure) in enumerate(
        [("full", "exit code 134"), ("proxy", "timeout after 60s"), ("full", "exit code 134")]
    ):
        run.event("eval_finished", 50 - i, candidate_id=f"g001-c000{i + 2}", stage=stage, seed=0,
                  private=False, ok=False, failure=failure, duration_s=1.0)
    reasons = build_status(tmp_path, now=NOW)["health"]["evaluations"]["failure_reasons"]
    assert reasons == [
        {"stage": "full", "failure": "exit code 134", "count": 2},
        {"stage": "proxy", "failure": "timeout after 60s", "count": 1},
    ]


def test_the_run_directory_is_reported_as_an_absolute_path(tmp_path, monkeypatch):
    RunDir(tmp_path / "run").started(10)
    monkeypatch.chdir(tmp_path)
    assert build_status("run", now=NOW)["run_dir"] == str((tmp_path / "run").resolve())


# -- what watching a real, slow run asked for ------------------------------


def test_before_anything_is_recorded_the_per_instance_card_says_wait_not_cannot(tmp_path):
    run = RunDir(tmp_path)
    run.started(100)
    run.lock()
    run.heartbeat(1)
    instances = build_status(tmp_path, now=NOW)["instances"]
    assert instances["available"] is False
    assert instances["why"].startswith("nothing has finished the final stage yet")


def test_a_finished_run_where_nothing_finished_the_final_stage_does_not_say_wait(tmp_path):
    run = RunDir(tmp_path)
    run.started(100)
    run.row("g000-c0001", 0, 1000.0, competes=False, last_failure="stage full: exit code 1")
    run.event("run_finished", 10, stop_reason="aborted: the seed failed its own evaluation")
    why = build_status(tmp_path, now=NOW)["instances"]["why"]
    assert "yet" not in why and "ended" in why


def test_the_first_generation_has_a_time_left_too_the_stage_knows(tmp_path):
    run = RunDir(tmp_path)
    run.started(2000, planned=3)
    run.lock()
    run.heartbeat(1)
    run.event("generation_started", 1500, generation=1)
    run.event("stage_started", 1500, stage="full", private=False, workers=1,
              candidates=["g001-c0002"], runs_per_candidate=3)
    common = {"candidate_id": "g001-c0002", "stage": "full", "seed": 0, "private": False, "attempt": 0}
    run.event("eval_started", 1500, instance="a", timeout_s=900, **common)
    run.event("eval_finished", 900, instance="a", ok=True, duration_s=600.0, kpis={"cost": 95.0}, **common)
    run.event("eval_started", 300, instance="b", timeout_s=900, **common)
    eta = build_status(tmp_path, now=NOW)["health"]["eta"]
    assert eta["seconds"] is None, "no generation has finished: the run as a whole cannot be extrapolated"
    assert eta["stage_seconds"] == pytest.approx(300.0 + 600.0), "half of `b`, and all of `c`"
    assert "The stage in progress has about 900 s left" in eta["basis"]


def test_best_so_far_is_also_told_by_the_clock(tmp_path):
    run = RunDir(tmp_path)
    run.started(10_000)
    run.row("g000-c0001", 0, 100.0)
    run.event("generation_finished", 9000, generation=0, duration_s=1000.0)
    run.row("g001-c0002", 1, 98.0)
    run.event("generation_finished", 4000, generation=1, duration_s=5000.0)
    run.row("g002-c0003", 2, 99.0)  # generation 2 is still running
    series = build_status(tmp_path, now=NOW)["progress"]["series"]
    assert [(p["generation"], p["elapsed_s"]) for p in series] == [(0, 1000.0), (1, 6000.0), (2, None)]


def test_whether_the_cheap_stage_predicts_the_expensive_one_can_be_read_off(tmp_path):
    run = RunDir(tmp_path)
    run.event("run_started", 5000, objective="cost", direction="minimize", first_generation=1, generations_planned=3,
              stages=[{"id": "static", "kind": "builtin-static"}, {"id": "screen", "kind": "command"},
                      {"id": "full", "kind": "command", "final": True}])
    scores = {"g000-c0001": (-100.0, -100.0), "g001-c0002": (-99.0, -98.5), "g001-c0003": (-97.0, -97.2),
              "g002-c0004": (-98.0, -99.1), "g002-c0005": (-103.0, None)}
    for cid, (screen, full) in scores.items():
        stage_scores = {"screen": screen, **({"full": full} if full is not None else {})}
        run.row(cid, int(cid[1:4]), 100.0, stage_scores=stage_scores)
    screening = build_status(tmp_path, now=NOW)["progress"]["screening"]
    pair = screening["pairs"][0]
    assert (pair["earlier"], pair["later"], pair["n"]) == ("screen", "full", 4), "the unpromoted one has nothing to compare"
    assert pair["spearman"] == pytest.approx(0.8)
    assert pair["verdict"].startswith("the earlier stage ranks candidates much as")
    assert "range is restricted" in screening["why"]


def test_the_rank_correlation_is_the_one_in_stats():
    """`status` reads the agreement with `stats.spearman`, the function the
    screening controller reads it with: average ranks for ties, `None` when a
    side does not vary or there are fewer than three points."""
    from evolvekit import stats, status

    assert status._spearman is stats.spearman and status._ranks is stats.ranks
    assert stats.ranks([3.0, 1.0, 3.0, 2.0]) == [3.5, 1.0, 3.5, 2.0]
    assert stats.spearman([1.0, 2.0, 3.0, 4.0], [10.0, 30.0, 20.0, 40.0]) == pytest.approx(0.8)
    assert stats.spearman([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) is None and stats.spearman([1.0, 2.0], [2.0, 1.0]) is None


# -- progress.noise ----------------------------------------------------------


def _noise_file(run_dir: Path, stages: dict) -> None:
    (run_dir / "work").mkdir(parents=True, exist_ok=True)
    (run_dir / "work" / "noise.json").write_text(json.dumps({"schema": 2, "stages": stages}), encoding="utf-8")


def test_progress_reports_the_noise_per_measure(tmp_path):
    run = RunDir(tmp_path)
    run.started(100)
    run.row("g000-c0001", 0, 100.0)
    _noise_file(tmp_path, {"full": {"repeatable": False, "kpis": {
        "cost": {"across": {"g001-c0002": {"runs": 3, "mean": 100.0, "var": 4.0}}}}, "vectors": {}}})
    noise = build_status(tmp_path, now=NOW)["progress"]["noise"]
    assert noise["sd"] == {"cost": pytest.approx(2.0)} and noise["source"] == "replicates"
    assert noise["sd_across"] == {"cost": pytest.approx(2.0)} and noise["repeatable"] is False
    assert noise["cv"] == {"cost": pytest.approx(0.02)} and noise["stage"] == "full"
    assert noise["runs_per_candidate"] == 1


def test_progress_reports_the_paired_noise_on_a_repeatable_stage(tmp_path):
    from evolvekit.evaluate.noise import Noise
    from evolvekit.evaluate.types import StageOutcome

    def runs(values):
        return StageOutcome(stage_id="full", ok=True, kpis={"cost": statistics.fmean(values)},
                            kpi_var={"cost": statistics.variance(values)}, seed_runs={"cost": list(values)},
                            seed_list=(0, 1, 2), runs=3)

    run = RunDir(tmp_path)
    run.event("run_started", 100, objective="cost", direction="minimize", first_generation=1, generations_planned=3,
              stages=[{"id": "full", "kind": "command", "seeds": 3, "final": True}])
    run.row("g000-c0001", 0, 100.0)
    (tmp_path / "work").mkdir()
    noise = Noise(tmp_path / "work" / "noise.json")
    noise.observe("full", "g000-c0001", runs([100.0, 105.0, 95.0]), is_seed=True)
    noise.observe("full", "g001-c0002", runs([99.1, 103.9, 95.0]))
    noise.set_repeatable("full", True)
    noise.save()
    shown = build_status(tmp_path, now=NOW)["progress"]["noise"]
    assert shown["source"] == "paired" and shown["repeatable"] is True and shown["runs_per_candidate"] == 3
    d = [99.1 - 100.0, 103.9 - 105.0, 95.0 - 95.0]
    assert shown["sd"]["cost"] == pytest.approx(math.sqrt(statistics.variance(d) / 2))
    assert shown["sd_across"]["cost"] > shown["sd"]["cost"]
    json.dumps(shown, allow_nan=False)


def test_progress_says_none_without_a_noise_file(tmp_path):
    run = RunDir(tmp_path)
    run.started(100)
    run.row("g000-c0001", 0, 100.0)
    assert build_status(tmp_path, now=NOW)["progress"]["noise"] == {
        "stage": "full", "repeatable": None, "source": "none", "sd": {}, "sd_across": {}, "cv": {},
        "runs_per_candidate": 1}
