"""`evolvekit/app/tries.py`: every try of a run, digested for the Study page."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evolvekit.app.tries import digest

T0 = "2026-01-01T00:00:00+00:00"


def at(minutes: float) -> str:
    h, m = divmod(int(minutes), 60)
    return f"2026-01-01T{h:02d}:{m:02d}:00+00:00"


def write(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(i) + "\n" for i in items), encoding="utf-8")


def evaluation(cid, stage, case, value, minute, seed=0, ok=True):
    return [{"type": "eval_started", "ts": at(minute - 1), "candidate_id": cid, "stage": stage, "instance": case, "seed": seed},
            {"type": "eval_finished", "ts": at(minute), "candidate_id": cid, "stage": stage, "instance": case, "seed": seed,
             "ok": ok, "kpis": {"cost": value} if ok else {}}]


def a_run(tmp_path: Path, *, finished=True, minimize=True) -> Path:
    run = tmp_path / "runs" / "20260101-000000"
    events = [{"type": "run_started", "ts": T0, "objective": "cost", "direction": "minimize" if minimize else "maximize",
               "parameters": [{"name": "depth", "type": "int", "low": 1, "high": 9, "default": 3, "log": False, "choices": []}]},
              {"type": "generation_started", "ts": T0, "generation": 0},
              {"type": "stage_started", "ts": T0, "stage": "screen"}]
    # the starting point: 100 on a, 200 on b (quick look); and 300 on c in the full look
    events += evaluation("g000-c0001", "screen", "a", 100, 2) + evaluation("g000-c0001", "screen", "b", 200, 3)
    events += [{"type": "stage_started", "ts": at(3), "stage": "full"}]
    events += (evaluation("g000-c0001", "full", "a", 100, 5) + evaluation("g000-c0001", "full", "b", 200, 6)
               + evaluation("g000-c0001", "full", "c", 300, 7))
    events += [{"type": "generation_started", "ts": at(10), "generation": 1}]
    # combination 2: a big quick look (20 % on both), never a full look
    events += evaluation("g001-c0002", "screen", "a", 80, 12) + evaluation("g001-c0002", "screen", "b", 160, 13)
    # combination 3: a small but full look: 1 %, 2 %, 3 %; two runs on c average to 3 %
    events += evaluation("g001-c0003", "screen", "a", 99, 14) + evaluation("g001-c0003", "screen", "b", 196, 15)
    events += (evaluation("g001-c0003", "full", "a", 99, 20) + evaluation("g001-c0003", "full", "b", 196, 21)
               + evaluation("g001-c0003", "full", "c", 288, 22, seed=0) + evaluation("g001-c0003", "full", "c", 294, 23, seed=1))
    # combination 4: failed everywhere
    events += evaluation("g001-c0004", "screen", "a", None, 24, ok=False)
    if finished:
        events += [{"type": "run_finished", "ts": at(30)}]
    else:
        # combination 5 still running: one of two quick-look cases done
        events += evaluation("g001-c0005", "screen", "a", 90, 26)
        events += [{"type": "eval_started", "ts": at(27), "candidate_id": "g001-c0005", "stage": "screen", "instance": "b", "seed": 0}]
    write(run / "events.jsonl", events)
    write(run / "runs.jsonl", [
        {"id": "g000-c0001", "generation": 0, "operator": "human-seed", "parent_id": None, "params": {"depth": 3}},
        {"id": "g001-c0002", "generation": 1, "operator": "param_local", "parent_id": "g000-c0001", "params": {"depth": 7}, "competes": False},
        {"id": "g001-c0003", "generation": 1, "operator": "param_local", "parent_id": "g000-c0001", "params": {"depth": 4}},
        {"id": "g001-c0004", "generation": 1, "operator": "param_local", "parent_id": "g000-c0001", "params": {"depth": 9}, "rejected": True},
    ])
    return run


def test_a_try_is_measured_against_the_starting_point_case_by_case(tmp_path):
    d = digest(a_run(tmp_path))
    assert d["available"] and d["full_stage"] == "full" and d["cases"] == ["a", "b", "c"] and d["quick_cases"] == 2
    by = {c["id"]: c for c in d["combinations"]}
    quick, full, failed = by["g001-c0002"], by["g001-c0003"], by["g001-c0004"]
    assert quick["full"] is False and quick["pct"] == pytest.approx(20.0)
    assert quick["excluded"] is None, "a healthy quick look keeps its ordinary unchecked dot"
    assert full["full"] is True and full["pct"] == pytest.approx(2.0), "1 %, 2 % and 3 % (the mean of two runs on c)"
    assert full["cases"]["full"] == {"a": pytest.approx(1.0), "b": pytest.approx(2.0), "c": pytest.approx(3.0)}
    assert failed["failed"] is True and failed["pct"] is None
    assert by["g000-c0001"]["base"] is True and d["base"] == "g000-c0001"
    assert full["params"] == {"depth": 4} and d["parameters"][0]["name"] == "depth"
    assert d["done"] is True and d["running"] == []
    assert [r["round"] for r in d["rounds"]] == [0, 1]


def test_the_best_so_far_line_counts_full_looks_only(tmp_path):
    d = digest(a_run(tmp_path))
    assert [b["id"] for b in d["best"]] == ["g000-c0001", "g001-c0003"], "the 20 % quick look never sets the line"
    assert d["best"][-1]["pct"] == pytest.approx(2.0)
    assert {c["id"] for c in d["combinations"] if c["best"]} == {"g001-c0003"}


def test_a_full_look_half_done_never_sets_the_best_so_far_line(tmp_path):
    """Persona round 1, F3: the app's best so far fell (8.99 %, then 7.97 %) while the best stayed: a
    full look half done counted as the mean of the cases it had. It counts once it finished (its row)."""
    run = a_run(tmp_path, finished=False)
    with (run / "events.jsonl").open("a", encoding="utf-8") as handle:
        for item in evaluation("g001-c0006", "full", "a", 50, 28):  # 50 % on its first case, two to go
            handle.write(json.dumps(item) + "\n")
    d = digest(run)
    assert next(c for c in d["combinations"] if c["id"] == "g001-c0006")["pct"] == pytest.approx(50.0)
    assert [b["id"] for b in d["best"]] == ["g000-c0001", "g001-c0003"], "not before its row is written"


def test_better_means_higher_when_the_goal_is_to_maximise(tmp_path):
    d = digest(a_run(tmp_path, minimize=False))
    by = {c["id"]: c for c in d["combinations"]}
    assert by["g001-c0002"]["pct"] == pytest.approx(-20.0)
    assert [b["id"] for b in d["best"]] == ["g000-c0001"], "nothing beat the starting point"


@pytest.mark.parametrize("minimize", [True, False])
@pytest.mark.parametrize("excluded", [
    {"gated": "Safety limit exceeded", "competes": False},
    {"gated": "Safety limit exceeded"},
    {"competes": False, "veto": "holdout below the seed"},
])
def test_excluded_full_looks_never_displace_the_eligible_best(tmp_path, minimize, excluded):
    from evolvekit.app.verdict import best_so_far

    run = tmp_path / "run"
    direction = "minimize" if minimize else "maximize"
    # The warm start uses depth 7, not the default 3. Its measured cost is
    # 0.4; changes are relative percent, not percentage points.
    values = [0.4, 0.36 if minimize else 0.44, 0.2 if minimize else 0.6]
    ids = ["g000-c0001", "g001-c0002", "g001-c0003"]
    events = [{"type": "run_started", "ts": T0, "objective": "cost", "direction": direction,
               "parameters": [{"name": "depth", "default": 3}]},
              {"type": "stage_started", "ts": T0, "stage": "full"}]
    rows = []
    for i, (cid, value) in enumerate(zip(ids, values)):
        events += evaluation(cid, "full", "sample", value, 2 + i * 2)
        rows.append({"id": cid, "operator": "human-seed" if i == 0 else "param_local",
                     "params": {"depth": 7}, "rejected": False, "competes": True,
                     "kpis": {"cost": value}, "score": -value if minimize else value})
    rows[-1].pop("competes")
    rows[-1].update(excluded)
    write(run / "events.jsonl", events)
    write(run / "runs.jsonl", rows)
    (run / "study.yaml").write_text("warm: {from: earlier, run: previous}\n", encoding="utf-8")

    d = digest(run)
    assert [b["id"] for b in d["best"]] == ids[:2]
    assert d["best"][-1]["pct"] == pytest.approx(10.0)
    blocked = next(c for c in d["combinations"] if c["id"] == ids[-1])
    assert blocked["excluded"] and not blocked["failed"] and not blocked["best"]
    assert blocked["pct"] == pytest.approx(50.0), "the excluded raw result can still be inspected"
    status_best = best_so_far(run, {"kpi": "cost", "direction": "lower" if minimize else "higher"},
                              rows=rows, job={"phase": "search"})
    assert status_best["id"] == d["best"][-1]["id"]
    assert status_best["pct"] == pytest.approx(d["best"][-1]["pct"])


def test_a_running_try_says_how_far_it_got(tmp_path):
    d = digest(a_run(tmp_path, finished=False))
    assert d["done"] is False
    assert d["running"] == [{"id": "g001-c0005", "stage": "screen", "since_h": pytest.approx(25 / 60, abs=1e-3),
                             "start_s": 25 * 60.0, "done": 1, "need": 2, "full": False}]


def test_the_final_check_as_far_as_it_got(tmp_path):
    run = a_run(tmp_path)
    check = []
    for case, base, new in (("x", 100, 98), ("y", 200, 194), ("z", 300, 297)):
        check += [{"type": "eval_finished", "candidate_id": "baseline", "instance": case, "seed": 0, "ok": True, "kpis": {"cost": base}},
                  {"type": "eval_finished", "candidate_id": "g001-c0003", "instance": case, "seed": 0, "ok": True, "kpis": {"cost": new}}]
    write(run / "confirm" / "final" / "events.jsonl", [{"type": "confirm_started", "runs_per_candidate": 2}] + check)
    c = digest(run)["check"]
    assert c["pairs"] == 3 and c["cases"] == 3 and c["runs_per_case"] == 2
    assert c["per_case"] == {"x": pytest.approx(2.0), "y": pytest.approx(3.0), "z": pytest.approx(1.0)}
    assert c["mean"] == pytest.approx(2.0, abs=0.01) and c["ci95"][0] < 2.0 < c["ci95"][1]
    from evolvekit.confirm import verdict_summary
    from evolvekit.stats import log_gain

    own = verdict_summary([log_gain(b, n, "minimize") for b, n in ((100, 98), (200, 194), (300, 297))],
                          direction="minimize")
    mine = (c["mean"], c["ci95"], c["chance"], c["worst"])
    assert mine == (own["mean"], own["ci95"], own["chance"], own["worst"]), \
        "the verdict's own quantity: log gains through verdict_summary, not a mean of percentages"


def test_a_run_with_nothing_yet_is_empty_not_an_error(tmp_path):
    run = tmp_path / "runs" / "x"
    run.mkdir(parents=True)
    assert digest(run)["available"] is False
    write(run / "events.jsonl", [{"type": "run_started", "ts": T0, "objective": "cost", "direction": "minimize", "parameters": []}])
    d = digest(run)
    assert d["available"] is True and d["combinations"] == []


def test_the_digest_is_rebuilt_when_the_run_changes(tmp_path):
    run = a_run(tmp_path, finished=False)
    assert digest(run)["done"] is False
    with (run / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "eval_finished", "ts": at(28), "candidate_id": "g001-c0005", "stage": "screen", "instance": "b",
                                 "seed": 0, "ok": True, "kpis": {"cost": 180}}) + "\n")
        handle.write(json.dumps({"type": "run_finished", "ts": at(30)}) + "\n")
    assert digest(run)["done"] is True


def test_one_combination_in_full_through_the_api(tmp_path):
    """GET …/tries/{combination}: what it set and every run of it, for the Study page's details drawer
    (it replaces the old dashboard's candidate view)."""
    import http.client

    from evolvekit.app.server import AppServer

    server = AppServer(tmp_path / "home", port=0)
    server.start()
    try:
        def get(path):
            connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=60)
            connection.request("GET", path, headers={"Host": f"127.0.0.1:{server.port}", "X-Evolvekit-Token": server.token})
            response = connection.getresponse()
            body = json.loads(response.read())
            connection.close()
            return response.status, body

        slug = server.home.create_study("demo-tour", "tune", "Tries")
        a_run(server.home.study_root(slug))
        status, detail = get(f"/api/studies/{slug}/tries/g001-c0003?run=20260101-000000")
        assert status == 200 and detail["id"] == "g001-c0003" and detail["parent_id"] == "g000-c0001"
        assert len(detail["evaluations"]) == 6 and all(e["ok"] for e in detail["evaluations"])
        assert "block" not in detail, "the page gets what it shows, not the run's internals"
        status, _ = get(f"/api/studies/{slug}/tries/g999-c9999?run=20260101-000000")
        assert status == 404
        status, digest = get(f"/api/studies/{slug}/tries?run=20260101-000000")
        assert {c["id"]: c["failed_runs"] for c in digest["combinations"]}["g001-c0004"] == 1

        run = server.home.study_root(slug) / "runs" / "20260101-000000"
        events = [json.loads(line) for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        for event in events:
            if event.get("type") == "run_started":
                event["objective"] = "tour_length"
            if "kpis" in event and "cost" in event["kpis"]:
                event["kpis"] = {"tour_length": event["kpis"]["cost"]}
        for case in ("a", "b", "c"):
            events += evaluation("g002-c0006", "full", case, 1, 29)
            events[-1]["kpis"] = {"tour_length": 1}
        write(run / "events.jsonl", events)
        rows = [json.loads(line) for line in (run / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
        for row, value in zip(rows, (200, 120, 195.3333, 1000)):
            row.update(kpis={"tour_length": value}, score=-value, competes=row["id"] in ("g000-c0001", "g001-c0003"))
        rows.append({"id": "g002-c0006", "score": -1, "kpis": {"tour_length": 1}, "rejected": False,
                     "competes": False, "gated": "Safety limit exceeded"})
        write(run / "runs.jsonl", rows)
        status, chart = get(f"/api/studies/{slug}/tries?run=20260101-000000")
        status_code, summary = get(f"/api/studies/{slug}/status?run=20260101-000000")
        assert status == status_code == 200
        assert chart["best"][-1]["id"] == summary["best"]["id"] == "g001-c0003"
        assert next(c for c in chart["combinations"] if c["id"] == "g002-c0006")["excluded"]
    finally:
        server.stop()


def rounds_run(tmp_path: Path) -> tuple[Path, list[dict]]:
    """Three rounds: the plain averages and the mean of each case's change say different figures."""
    run = tmp_path / "runs" / "20260101-000000"
    looks = {"g000-c0001": (0, (100, 900)), "g001-c0002": (1, (90, 900)), "g001-c0003": (1, (99, 880)),
             "g002-c0004": (2, (110, 890)), "g003-c0005": (3, (80, 880))}
    events = [{"type": "run_started", "ts": T0, "objective": "cost", "direction": "minimize", "parameters": []},
              {"type": "stage_started", "ts": T0, "stage": "full"}]
    rows = []
    for i, (cid, (round_, values)) in enumerate(looks.items()):
        for k, (case, value) in enumerate(zip("ab", values)):
            events += evaluation(cid, "full", case, value, 2 + 10 * round_ + i + k)
        share = sum(100 * v / s for v, s in zip(values, (100, 900))) / 2
        rows.append({"id": cid, "generation": round_, "operator": "human-seed" if not i else "param_local", "params": {},
                     "kpis": {"cost": share, "cost_raw": sum(values) / 2}, "score": -share, "competes": True,
                     "stages_reached": ["full"]})
    events += [{"type": "generation_finished", "ts": at(9 + 10 * r), "generation": r} for r in range(3)]
    write(run / "events.jsonl", events)
    write(run / "runs.jsonl", rows[:-1])  # round 3 is still running
    return run, rows


def test_a_try_carries_the_one_figure_of_the_strip(tmp_path):
    from evolvekit.app.verdict import best_so_far

    run, rows = rounds_run(tmp_path)
    by = {c["id"]: c for c in digest(run)["combinations"]}
    assert by["g001-c0002"]["pct"] == pytest.approx(5.0) and by["g001-c0002"]["change_pct"] == pytest.approx(1.0), \
        "the mean of each case's change stays; the figure beside it is the change of the plain averages"
    assert by["g000-c0001"]["change_pct"] == 0.0
    assert by["g003-c0005"]["change_pct"] == pytest.approx(4.0), "not recorded yet: over the cases it was run on"
    strip = best_so_far(run, {"kpi": "cost", "direction": "lower"}, rows=rows[:-1], job={"phase": "search"})
    assert by[strip["id"]]["change_pct"] == strip["pct"]


def test_a_quick_looks_change_is_against_the_same_cases_and_stage(tmp_path):
    by = {c["id"]: c for c in digest(a_run(tmp_path))["combinations"]}
    assert by["g001-c0002"]["change_pct"] == pytest.approx(20.0), "240 of 300 on the quick look's two cases"
    assert by["g001-c0004"]["change_pct"] is None, "without a result"


def test_the_best_line_ends_at_the_strips_figure(tmp_path):
    from evolvekit.app.verdict import best_so_far

    run, rows = rounds_run(tmp_path)
    line = digest(run)["best_line"]
    assert [(p["round"], p["id"], p["n"], p["h"]) for p in line] == [
        (0, "g000-c0001", 1, pytest.approx(9 / 60, abs=1e-3)), (1, "g001-c0002", 2, pytest.approx(19 / 60, abs=1e-3)),
        (2, "g001-c0002", 2, pytest.approx(29 / 60, abs=1e-3))], "one point per finished round, none while one runs"
    assert [p["change_pct"] for p in line] == [0.0, pytest.approx(1.0), pytest.approx(1.0)]
    strip = best_so_far(run, {"kpi": "cost", "direction": "lower"}, rows=rows[:-1], job={"phase": "search"})
    assert (line[-1]["id"], line[-1]["change_pct"]) == (strip["id"], strip["pct"])
    write(run / "runs.jsonl", rows)
    with (run / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "generation_finished", "ts": at(45), "generation": 3}) + "\n")
    assert digest(run)["best_line"][-1] == {"h": 0.75, "s": 2700.0, "id": "g003-c0005", "n": 5, "round": 3, "change_pct": pytest.approx(4.0)}


def test_the_best_line_is_pooled_as_of_now(tmp_path):
    run, rows = rounds_run(tmp_path)
    digest(run)
    write(run / "reevaluations.jsonl", [{"id": "g001-c0002", "score": -103.0, "prior_runs": 1,
                                         "kpis": {"cost": 103.0, "cost_raw": 515.0}}])
    line = digest(run)["best_line"]
    assert [p["id"] for p in line] == ["g000-c0001", "g001-c0003", "g001-c0003"], "the best was run again, and fell behind"


# ---------------------------------------------------------------------------
# the timeline's seconds, and one combination in full
# ---------------------------------------------------------------------------


def test_the_digests_seconds_are_the_timelines(tmp_path, monkeypatch):
    """Two sessions, a day apart: the chart and the timeline count the same active seconds, no second of the gap."""
    from evolvekit.app import combinations, jobs, tries
    from test_app_combinations import A, B, add, cid_of, run_of, stage_started
    from test_app_progress import Scene, moment

    scene = Scene(tmp_path, monkeypatch)
    scene.round_2()  # its last event is at minute 27
    day = 24 * 60

    def late(event: dict, minutes: float) -> dict:
        return {**event, "ts": moment(day + minutes).isoformat()}

    again = [late({"type": "run_started", "objective": "tour_length", "direction": "minimize"}, 0),
             late({"type": "generation_started", "generation": 2}, 1),
             late(stage_started("screen", [cid_of(18, 2)], 0), 1)]
    for case, begun, ended in ((A, 2, 4), (B, 5, None)):
        start, end = run_of(cid_of(18, 2), "screen", case, 99, 1)
        again += [late(start, begun)] + ([late(end, ended)] if ended else [])
    add(scene.run_dir / "events.jsonl", again)
    scene.session("s2")
    scene.job(resumed_at=moment(day).isoformat())
    scene.beat(day + 5.5, generation=2)
    status, d = scene.status(day + 5.5), tries.digest(scene.run_dir)
    assert d["restarts_s"] == [27 * 60] and d["restarts"] == [24.0], "the wall hours stay as they were"
    starts = {s["round"]: s["start_s"] for s in status["timeline"] if "round" in s}
    assert {r["round"]: r["start_s"] for r in d["rounds"]} == {0: starts[0], 1: starts[1]} == {0: 0, 1: 600}
    assert [p["s"] for p in d["best_line"]] == [s["s"] for s in status["best"]["steps"]] == [480, 1260]
    table = {r["id"]: r["finished_s"] for r in combinations.core(scene.root, scene.run_dir, jobs.phase(scene.run_dir))["rows"]}
    ended_s = {c["id"]: c["end_s"] for c in d["combinations"] if not c["base"]}
    assert ended_s[cid_of(18, 2)] == (27 + 4) * 60 and all(table[cid] in (s, None) for cid, s in ended_s.items())
    running = {r["id"]: r["start_s"] for r in d["running"]}
    assert running[cid_of(18, 2)] == (27 + 2) * 60 and running[cid_of(17, 2)] == 27 * 60
    assert max([*ended_s.values(), *running.values(), *d["restarts_s"]]) < status["time"]["now_s"] == 32.5 * 60


def test_a_digest_of_a_run_with_nothing_yet_has_the_restarts_too(tmp_path):
    run = tmp_path / "runs" / "x"
    run.mkdir(parents=True)
    assert digest(run)["restarts_s"] == []


def test_a_run_from_before_the_rounds_were_written_starts_a_round_with_its_first_run(tmp_path):
    run = a_run(tmp_path)
    events = [json.loads(line) for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    write(run / "events.jsonl", [e for e in events if e["type"] != "generation_started"])
    assert [r["start_s"] for r in digest(run)["rounds"]] == [60.0, 11 * 60.0]


def test_a_combination_whose_last_run_has_no_time_has_no_second(tmp_path):
    run = a_run(tmp_path)
    events = [json.loads(line) for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    for e in events:
        if e.get("candidate_id") == "g001-c0004":
            e["ts"] = None
    write(run / "events.jsonl", events)
    assert {c["id"]: c["end_s"] for c in digest(run)["combinations"]}["g001-c0004"] is None


def detail(root: Path, cid: str) -> dict:
    """`GET .../tries/{id}`."""
    from types import SimpleNamespace

    from evolvekit.app import api
    from test_app_combinations import RUN

    home = SimpleNamespace(load=lambda slug: (root, None, None))
    return api.try_of(SimpleNamespace(home=home, params={"slug": root.name, "combination": cid}, query={"run": RUN}))


def test_a_combination_without_a_row_is_answered_from_its_events(tmp_path, monkeypatch):
    from evolvekit.app import AppError
    from test_app_combinations import A, B, C, a_run, a_second_round, a_study, cid_of

    root = a_study(tmp_path)
    a_run(root, phase="search", more_events=a_second_round(), monkeypatch=monkeypatch)
    said = detail(root, cid_of(15, 2))
    assert [(e["stage"], e["instance"], e["ok"]) for e in said["evaluations"]] == [
        ("screen", A, True), ("screen", B, True), ("full", A, True)]
    assert said["id"] == cid_of(15, 2) and said["generation"] == 2 and said["operator"] == "param_local"
    assert said["parent_id"] == "g000-c0001" and said["kpis"] == {} and said["parameters"] == [] and said["diff"] is None
    assert said["rejected"] is False and said["by_case"] == [
        {"case": A, "outcome": "lower", "change_pct": pytest.approx(10.0)},
        {"case": B, "outcome": None, "change_pct": None}, {"case": C, "outcome": None, "change_pct": None}]
    waits = detail(root, cid_of(18, 2))
    assert waits["evaluations"] == [] and {c["outcome"] for c in waits["by_case"]} == {None}, "drawn, not yet run"
    refused = detail(root, cid_of(19, 2))
    assert refused["rejected"] is True and refused["reject_reason"].startswith("duplicate")
    assert set(said) == set(detail(root, cid_of(3))), "the same keys as of a combination with a row"
    with pytest.raises(AppError) as none:
        detail(root, cid_of(99, 2))
    assert none.value.status == 404


def test_one_combinations_cases_are_its_rows_cells_in_the_studys_order(tmp_path):
    from evolvekit.app import combinations
    from test_app_combinations import A, B, C, RUN, a_run, a_study, cid_of

    root = a_study(tmp_path)
    a_run(root)
    assert detail(root, cid_of(3))["by_case"] == [{"case": A, "outcome": "lower", "change_pct": pytest.approx(1.0)},
                                                  {"case": B, "outcome": "lower", "change_pct": pytest.approx(2.0)},
                                                  {"case": C, "outcome": "lower", "change_pct": pytest.approx(3.0)}]
    failed = detail(root, cid_of(11))["by_case"]
    assert [c["outcome"] for c in failed] == ["lower", None, "failed"]
    assert [c["change_pct"] for c in failed] == [pytest.approx(5.0), None, None]
    for r in combinations.document(root, RUN)["rows"]:
        cells = [{"case": c["case"], "outcome": c["outcome"]} for c in detail(root, r["id"])["by_case"]]
        assert cells == r["cases"]["by_case"], r["id"]


def test_a_run_whose_study_cannot_be_read_still_gives_its_combination(tmp_path):
    from test_app_combinations import a_run as run_of_study, a_study, cid_of

    root = a_study(tmp_path)
    (run_of_study(root) / "study.yaml").write_text("study: 99\n", encoding="utf-8")
    said = detail(root, cid_of(3))
    assert said["by_case"] == [] and len(said["evaluations"]) == 5
