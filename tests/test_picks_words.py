"""What a picked point's check says (task 7 of plan v2-1c): the verdict document, the run's status, the list card, the
results and the report of a study whose run had picks, and `study verdict` and `study status`. All data is made up: the
picks are checked through `test_picks_run`'s application, in this process."""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timedelta, timezone

import pytest

from evolvekit.app import jobs, report, tries
from evolvekit.app.server import _run_stamp
from evolvekit.app.verdict import build_verdict
from evolvekit.cli import main
from evolvekit.confirm import PICK_CHANCE_IS, PICKS_ALLOWED, pick_rule_words
from evolvekit.harness import picks
from evolvekit.events import read_events
from evolvekit.harness.execute import continue_study, read_job
from evolvekit.stopping import active_seconds
from evolvekit.harness.study import load_study
from evolvekit.status import build_status
from test_picks import ran  # noqa: F401  (a fixture)
from test_picks_run import (KEEP, USE, World, execute_stop, pick, points, root, set_to, stops,  # noqa: F401  (fixtures)
                            world)

SLUG = "toy-depot"
MEASURE_KEYS = {"kpi", "label", "unit", "direction", "role", "allowed", "allowed_pct", "mean_pct", "ci95_pct", "range90_pct",
                "worst_pct", "bound_pct", "tied", "by_signs", "range_pct", "range_name", "chance", "chance_words",
                "gain_chance", "judged", "read_on", "compared_in", "difference"}
USED_KEYS = {"n", "ordinal", "run", "id", "by", "decision", "line", "roles", "comparison", "seeds", "reads", "at"}
PICK = ("Pick a point of the trade-off to check it on the held-back cases (evolvekit study pick toy-depot <id>), or keep "
        "today's settings.")


def strict(document) -> str:
    return json.dumps(document, allow_nan=False)


def said_by(argv: list[str], capsys) -> list[str]:
    capsys.readouterr()
    assert main(argv) == 0
    return capsys.readouterr().out.splitlines()


# -- before a pick ----------------------------------------------------------------------------------


def test_a_run_no_point_of_which_is_checked_says_to_pick_one(root):  # noqa: F811
    document = build_verdict(root, "r1")
    assert (document["decision"], document["line"], document["advice"]) == (
        "skipped", "No point of the trade-off has been checked.", PICK)
    assert document["picks"] == {"allowed": 3, "used": [], "left": 3} and document["pick"] is None
    assert "measures" not in document and "rule" not in document
    status = jobs.status(root, "r1", build_status)
    assert status["sentence"] == "Finished: pick a point to check it on the held-back cases."
    assert (status["can_pick"], status["picks"], status["can_check"]) == (True, document["picks"], False)
    assert status["best"]["line"].endswith(" No point has been checked.")
    assert "picks" not in build_status(root / "runs" / "r1")["progress"]["tradeoff"], "absent without entries"
    results = jobs.results(root, "r1", build_status)
    assert (results["final"]["line"], results["final"]["advice"]) == (document["line"], document["advice"])
    assert results["final"]["roles"] is None and results["changed"] == [] and results["downloads"] == [
        {"name": "report", "label": "The report as a file (report.html)"}]


def test_a_torn_ledger_reads_as_no_picks_and_no_pick_possible(root):  # noqa: F811
    (root / "picks.json").write_text("{", encoding="utf-8")
    document = build_verdict(root, "r1")
    assert document["picks"] is None and document["decision"] == "skipped"
    assert document["advice"].startswith("Keep today's settings: toy-depot/picks.json cannot be read, so no point can be "
                                         "checked: ")
    status = jobs.status(root, "r1", build_status)
    assert (status["picks"], status["can_pick"]) == (None, False)
    assert status["sentence"] == "Finished: no point has been checked."
    assert build_status(root / "runs" / "r1")["progress"]["tradeoff"]["picks"] is None
    card = jobs.state_line(root, load_study(root), build_status)
    assert card["picks_left"] is None and card["verdict"]["line"] == document["line"]
    strict(document), strict(status), strict(card)


# -- a use, then a keep -----------------------------------------------------------------------------


@pytest.fixture
def two_picks(root, world):  # noqa: F811
    """Pick 1 says use, pick 2 keep: the run's standing pick is pick 1 (a later keep never hides an earlier use)."""
    one, two = points(root)[:2]
    set_to(world, USE)
    pick(root, one)
    set_to(world, KEEP)
    pick(root, two)
    assert [e["decision"] for e in picks.entries(root)] == ["use", "keep"]
    return root


def test_the_document_is_the_standing_pick_s(two_picks):
    root = two_picks  # noqa: F811
    document = build_verdict(root, "r1")
    first, second = picks.entries(root)
    comparison = json.loads((root / first["comparison"]).read_text(encoding="utf-8"))
    result = comparison["per_candidate"][first["id"]]
    assert (document["decision"], document["pick"]) == ("use", 1)
    assert document["line"] == f"Use: {result['measures']['verdict']}."
    assert document["advice"] == ("Use the settings of pick 1: they are probably better on cases the search never saw, "
                                  "on the terms you set.")
    assert document["rule"] == pick_rule_words(comparison["pick"]["level"])
    assert "95 %" not in document["rule"] and "99.4 %" in document["rule"], "the level the comparison was declared with"
    assert document["picks"]["allowed"] == PICKS_ALLOWED and document["picks"]["left"] == 1
    used = document["picks"]["used"]
    assert [set(u) for u in used] == [USED_KEYS, USED_KEYS]
    assert [(u["n"], u["run"], u["id"], u["decision"], u["by"]) for u in used] == [
        (1, "r1", first["id"], "use", "person"), (2, "r1", second["id"], "keep", "person")]
    assert used[0]["line"] == document["line"] and used[1]["line"].startswith("Keep: ")
    assert used[0]["at"] == first["finished_at"] and used[1]["roles"] == second["roles"]
    rows = document["measures"]
    assert [set(row) for row in rows] == [MEASURE_KEYS] * len(rows) and sum(row["read_on"] for row in rows) == 1
    assert [row["kpi"] for row in rows] == ["total", "picked_count"] and all(row["judged"] for row in rows)
    assert [row["role"] for row in rows] == ["must_gain", "may_lose"] and rows[1]["allowed_pct"] == pytest.approx(3.0)
    read = next(row for row in rows if row["read_on"])
    assert document["measure"] == {k: read[k] for k in ("kpi", "label", "unit", "direction")}
    assert document["numbers_from"]["kpi"] == read["kpi"] and document["chance"] == read["chance"]
    assert document["chance_words"] == read["chance_words"] and document["mean_pct"] == read["mean_pct"]
    assert [row["name"] for row in document["by_case"]] == ["cases/s2.json", "cases/s3.json", "cases/s4.json"] or [
        row["name"] for row in document["by_case"]] == ["s2", "s3", "s4"]
    held = document["held_back"]  # master's counts of the rows (stage 3a): of the measure the answer is read on
    assert {key: held[key] for key in ("cases", "runs_per_case")} == {"cases": 3, "runs_per_case": 3}
    assert sum(held[key] for key in ("better", "worse", "same", "failed")) == 3
    rows = document["by_case"]
    for outcome in ("better", "worse", "same", "failed"):
        assert held[outcome] == sum(row["outcome"] == outcome for row in rows), outcome
    # The rows are of the measure read on (items picked, about 0.15 % more), not of the first (total, about 5.8 % less).
    assert read["kpi"] == document["numbers_from"]["kpi"] == "picked_count"
    assert sum(row["change_pct"] for row in rows) / len(rows) == pytest.approx(read["mean_pct"], abs=0.01)
    assert all(row["best"] > row["start"] for row in rows), "more items picked: higher is the measure's gain"
    assert document["changed"], "the settings of pick 1 against the starting point's"
    assert "why_keep" not in document
    strict(document)


def test_the_page_the_card_the_status_and_the_command_line_say_the_document_s_words(two_picks, capsys):
    root = two_picks  # noqa: F811
    document = build_verdict(root, "r1")
    results = jobs.results(root, "r1", build_status)
    final = results["final"]
    assert (final["line"], final["advice"], final["decision"]) == (document["line"], document["advice"], "use")
    assert final["roles"] == picks.entries(root)[0]["roles"] and final["picks"] == document["picks"]
    assert final["recheck"] is None and "read_twice" not in final, "no check of a pick again (decision 19)"
    assert results["changed"] and {d["name"] for d in results["downloads"]} > {"report"}
    assert "was checked on 3 held-back cases" in results["summary_text"]
    assert results["headline"] != document["line"] and "No point has been checked" not in results["headline"]
    status = jobs.status(root, "r1", build_status)
    assert status["sentence"] == "Finished." and status["picks"] == document["picks"] and status["can_pick"] is True
    assert not status["best"]["line"].endswith("No point has been checked.")
    card = jobs.state_line(root, load_study(root), build_status)
    assert card["line"] == "finished · probably better on the terms you set (pick 1) · 1 pick left"
    assert (card["decision"], card["pick"], card["picks_left"]) == ("use", 1, 1)
    assert (card["verdict"]["line"], card["verdict"]["advice"]) == (document["line"], document["advice"])
    home = str(root.parents[1])
    assert said_by(["study", "verdict", SLUG, "--home", home], capsys)[:3] == [document["line"], document["advice"],
                                                                                  document["chance_is"]]
    assert said_by(["study", "status", SLUG, "--home", home], capsys)[:3] == [card["line"], document["line"],
                                                                                 document["advice"]]
    page = jobs.report_html(results)
    assert document["line"] in page and "The final check" in page
    strict(results), strict(status), strict(card)


def test_a_trade_off_has_no_rule_before_a_pick_and_the_standing_pick_s_after(root, world):  # noqa: F811
    """No rule decides a trade-off until a pick of it is checked: the status's `rule` and `rule_note` are None, as the
    results' are. After a pick they are the standing pick's rule and what its chance is (`PICK_CHANCE_IS`), never the
    one-measure rule's "chance of a gain", nor a sentence that reads every measure in the first one's direction."""
    status, final = jobs.status(root, "r1", build_status), jobs.results(root, "r1", build_status)["final"]
    assert (status["rule"], status["rule_note"]) == (None, None)
    assert (final.get("rule"), final.get("rule_note")) == (None, None)
    set_to(world, USE)
    pick(root, points(root)[0])
    status, final = jobs.status(root, "r1", build_status), jobs.results(root, "r1", build_status)["final"]
    document = build_verdict(root, "r1")
    assert status["rule"] == final["rule"] == document["rule"] and status["rule"].startswith(pick_rule_words(0.99)[:40])
    assert status["rule_note"] == final["rule_note"] == document["chance_is"] == PICK_CHANCE_IS
    for words in (status["rule"], status["rule_note"]):
        assert "chance of a gain" not in words and "items picked than" not in words, words


def test_the_report_has_a_table_of_the_judged_measures_and_a_line_per_pick(two_picks):
    root = two_picks  # noqa: F811
    document = build_verdict(root, "r1")
    text = report.render_report(document, jobs.results(root, "r1", build_status), root=root)
    lines = text.splitlines()
    assert lines[4] == document["line"] and document["advice"] in lines
    assert "## Measures judged" in lines and "## Picks of this study" in lines
    table = lines[lines.index("## Measures judged") + 2:]
    assert table[0].startswith("| Measure | Role |") and len([row for row in table[2:4] if row.startswith("| ")]) == 2
    picked = lines[lines.index("## Picks of this study") + 2:][:2]
    assert picked == [f"- Pick {u['n']} ({u['id']}, run r1): {u['line']}" for u in document["picks"]["used"]]
    assert "## What changed (recommended)" in lines
    assert "Least sure measure: " in text and ", " + document["chance_words"] + " chance that it " in text
    assert "Chance that every judged measure passes" not in text, "the number is no joint chance"
    # A fresh reader's notes: what the chance is, beside the rule; better or worse in the goal's sense; the pick's
    # own column and the measure its outcome is on.
    from evolvekit.confirm import PICK_CHANCE_IS

    assert document["chance_is"] == PICK_CHANCE_IS
    assert lines[lines.index(f"The rule: {document['rule']}") + 2] == PICK_CHANCE_IS
    assert "(this study may check three points)" in document["rule"]
    assert all(row.split("|")[3].strip().endswith(("(better)", "(worse)", "the same")) for row in table[2:4])
    fact = next(line for line in lines if line.startswith("- Change in "))
    assert re.search(r"\d % (lower|higher) \((better|worse)\), ", fact), fact
    held = lines[lines.index("## Held-back cases") + 2]
    label = document["measure"]["label"]
    assert held.startswith("| Case | Start (mean of ") and "| Pick 1 (mean of " in held and f"| Outcome on {label} |" in held
    assert not re.search(r"\b\d+ in \d+\b|\bodds\b", text)


def _said_everywhere(root):  # noqa: F811
    """The verdict document, the report and the page's caption (node) of run r1's standing pick."""
    from test_app_page import _node

    document = build_verdict(root, "r1")
    text = report.render_report(document, jobs.results(root, "r1", build_status), root=root)
    final = jobs.results(root, "r1", build_status)["final"]
    caption = _node(f"var f = {json.dumps(final)}; process.stdout.write(JSON.stringify(EK.pickCaption(f)));")
    return document, text, final, caption


def test_a_pick_s_range_is_its_own_in_the_document_the_report_and_the_page(root, world):  # noqa: F811
    """Statistician 4, N1: read by the posterior, a pick's range is at its own level: the document's `range_pct`
    (named `range_name`), the report's figure and table and the page's caption start at the same low end, the
    sentence's "at least"; the posterior's 90 % range is the report's nowhere."""
    set_to(world, USE)
    pick(root, points(root)[0])
    document, text, final, caption = _said_everywhere(root)
    assert document["by_signs"] is False and document["range_pct"][0] == document["bound_pct"]
    assert document["range_pct"] == final["range_pct"] and document["range_name"] == final["range_name"]
    name, (low, high) = document["range_name"], document["range_pct"]
    assert name.endswith(" % sure of each end") and "90 % range" not in text and f"| Likely range ({name}) |" in text
    fact = next(line for line in text.splitlines() if line.startswith("- Change in "))
    assert fact.endswith(f"({name}).")
    assert report._between(low, high, document["measure"]["direction"]) in fact, "its low end is the bound's"
    assert f" Likely range ({name}) |" in text, "the table's column is the pick's own range"
    assert f"({name})" in caption
    read = next(row for row in document["measures"] if row["read_on"])
    assert read["range_pct"] == document["range_pct"] and read["range_name"] == name


def test_a_pick_read_by_its_signs_has_no_range_in_the_document_the_report_or_the_page(root, world):  # noqa: F811
    """N1: the same pick's comparison made of whole counts, one less on every held-back case from 10, 11 and 12
    (read by its signs): no range anywhere, and each says the signs read it."""
    from evolvekit.confirm import BASELINE, _analyse, comparison_of

    set_to(world, USE)
    pick(root, points(root)[0])
    entry = picks.entries(root)[-1]
    path = root / entry["comparison"]
    comparison = comparison_of(json.loads(path.read_text(encoding="utf-8")))
    cid = comparison.candidates[0]
    comparison.runs = [{"configuration": who, "instance": instance, "seed": seed, "ok": True,
                        "kpis": {"total": float(10 + i - (who != BASELINE)), "picked_count": float(20 + i)}}
                       for i, instance in enumerate(comparison.instances) for seed in comparison.seeds
                       for who in (BASELINE, cid)]
    comparison.per_candidate = {}
    _analyse(comparison)
    path.write_text(json.dumps(comparison.to_json()), encoding="utf-8")
    document, text, final, caption = _said_everywhere(root)
    assert document["by_signs"] is True
    assert {document[k] for k in ("range_pct", "range_name", "bound_pct", "range90_pct", "worst_pct")} == {None}
    assert final["range_pct"] is None and final["range90"] is None
    assert all(row["range90_pct"] is None and row["range_pct"] is None for row in document["measures"]
               if row["by_signs"])
    assert "range (" not in text and "read by the signs of its held-back cases: no range." in text
    assert "| read by its signs |" in text
    assert caption.endswith("Read by the signs of its 3 held-back cases: no range")
    assert "read by the signs of its 3 held-back cases" in document["line"]


def test_a_case_the_starting_point_never_finished_is_said_left_out_everywhere(root, world):  # noqa: F811
    """Question A: the same pick's comparison, the starting point failing every run of the last held-back case. That
    case is left out of the check, and the document, the report, the results, the card and the status say so alike."""
    from evolvekit.confirm import BASELINE, _analyse, comparison_of

    set_to(world, USE)
    pick(root, points(root)[0])
    entry = picks.entries(root)[-1]
    path = root / entry["comparison"]
    comparison = comparison_of(json.loads(path.read_text(encoding="utf-8")))
    cid, last = comparison.candidates[0], comparison.instances[-1]
    gains = {"total": (0.94, 0.93, 0.95), "picked_count": (1.001, 1.002, 1.0)}  # each case its own, none alike
    comparison.runs = [{"configuration": who, "instance": instance, "seed": seed,
                        "ok": not (who == BASELINE and instance == last),
                        "kpis": {} if who == BASELINE and instance == last else {
                            kpi: (100.0 + i) * (1.0 if who == BASELINE else gains[kpi][i] * (1 + seed % 7 / 1e4))
                            for kpi in gains}}
                       for i, instance in enumerate(comparison.instances) for seed in comparison.seeds
                       for who in (BASELINE, cid)]
    comparison.per_candidate = {}
    _analyse(comparison)
    path.write_text(json.dumps(comparison.to_json()), encoding="utf-8")
    said = "1 held-back case is left out: the starting point finished none of its runs there"
    document, text, final, _ = _said_everywhere(root)
    assert said in document["line"] and document["left_out"] == 1
    assert document["line"] in text and final["line"] == document["line"]
    rows = comparison.per_candidate[comparison.candidates[0]]["measures"]["measures"]
    assert all(row["n"] == len(comparison.instances) - 1 for row in rows), "the case is in no measure's count"
    card = jobs.state_line(root, load_study(root), build_status)
    assert " · 1 held-back case left out" in card["line"] and card["verdict"]["line"] == document["line"]
    status = jobs.status(root, "r1", build_status)
    assert status["picks"] == document["picks"]
    strict(document), strict(card)


def test_a_keep_standing_pick_says_the_picks_left(root, world):  # noqa: F811
    set_to(world, KEEP)
    pick(root, points(root)[0])
    document = build_verdict(root, "r1")
    assert document["decision"] == "keep" and document["line"].startswith("Keep: ")
    assert document["advice"].endswith(" You have 2 picks left.")
    card = jobs.state_line(root, load_study(root), build_status)
    assert card["line"] == "finished · not proven on the held-back cases (pick 1) · 2 picks left" and card["tone"] == "warn"
    for other in points(root)[1:3]:
        pick(root, other)
    document = build_verdict(root, "r1")
    assert document["advice"].endswith(" The three picks are used; a new study that holds back other cases can check more.")
    status = jobs.status(root, "r1", build_status)
    assert status["can_pick"] is False and status["picks"]["left"] == 0


# -- the study's picks, across runs -------------------------------------------------------------------


def test_a_pick_in_one_run_changes_the_picks_left_on_the_card_of_another(root, world):  # noqa: F811
    shutil.copytree(root / "runs" / "r1", root / "runs" / "r2")
    study = load_study(root)
    before = jobs.run_line(root, study, root / "runs" / "r2")
    assert before["picks_left"] == 3 and before["decision"] == "skipped"
    stamp = _run_stamp(root / "runs" / "r2")
    set_to(world, USE)
    pick(root, points(root)[0])
    assert _run_stamp(root / "runs" / "r2") != stamp, "the status document of r2 is built again"
    after = jobs.run_line(root, study, root / "runs" / "r2")
    assert after["picks_left"] == 2 and after["decision"] == "skipped", "a kept card is not read again"
    other = build_verdict(root, "r2")
    assert other["picks"]["left"] == 2 and other["pick"] is None and other["picks"]["used"][0]["run"] == "r1"
    assert build_status(root / "runs" / "r2")["progress"]["tradeoff"]["picks"] == {
        "allowed": 3, "used": [{"n": 1, "id": points(root)[0], "decision": "use",
                                "comparison": "runs/r1/confirm/pick-1/comparison.json"}]}


# -- while a pick is checked, and one not finished ----------------------------------------------------


def test_while_a_pick_is_checked(root, world):  # noqa: F811
    seen = {}

    def look(w: World) -> None:
        if len(w.runs) == 4 and not seen:
            seen["status"] = jobs.status(root, "r1", build_status)
            seen["card"] = jobs.run_line(root, load_study(root), root / "runs" / "r1", build_status)
            seen["digest"] = tries.digest(root / "runs" / "r1")

    set_to(world, USE)
    world.on_run = look
    pick(root, points(root)[0])
    status, card = seen["status"], seen["card"]
    assert status["phase"] == "check" and status["sentence"] == "Checking pick 1 of 3 on the held-back cases."
    plan = read_job(root / "runs" / "r1")["plan"]
    assert 0 < status["time"]["left_s"] <= 2 * plan["final_check_s"], "from the pick's start, twice its final check"
    assert status["can_pick"] is False and status["can_check"] is False
    assert " · checking pick 1 of 3" in card["line"] and card["check"]["done"] >= 1
    assert seen["digest"]["check"] is None or seen["digest"]["check"]["chance"] is None
    done = tries.digest(root / "runs" / "r1")["check"]
    assert done is not None and done["pairs"] > 0 and done["chance"] is None, "no chance of the objective alone"


def test_a_pick_not_finished_is_checked_before_anything_else(root, world):  # noqa: F811
    set_to(world, USE)
    world.on_run = lambda w: execute_stop(root) if len(w.runs) == 3 else None
    job = pick(root, points(root)[0])
    assert job["phase"] == "stopped" and job["final"]["pick"] == 1 and "comparison" not in job["final"]
    status = jobs.status(root, "r1", build_status)
    assert (status["can_check"], status["can_resume"], status["can_continue"], status["can_pick"]) == (
        True, False, False, False)
    document = build_verdict(root, "r1")
    assert document["decision"] == "stopped" and document["line"] == "The final check was stopped before it finished."
    assert document["picks"]["used"][0]["line"] is None and document["picks"]["left"] == 2


# -- how long it took --------------------------------------------------------------------------------


def test_a_trade_off_took_its_search_and_its_checks_not_the_days_between(two_picks):
    root = two_picks  # noqa: F811
    run = root / "runs" / "r1"
    job = read_job(run)
    start = datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc)
    job.update(started_at=start.isoformat(), search_finished_at=(start + timedelta(minutes=30)).isoformat(),
               finished_at=(start + timedelta(days=3)).isoformat())
    (run / "job.json").write_text(json.dumps(job), encoding="utf-8")
    ledger = json.loads((root / "picks.json").read_text(encoding="utf-8"))
    for entry, seconds in zip(ledger["entries"], (100.0, 20.0)):
        entry["active_s"] = seconds
    (root / "picks.json").write_text(json.dumps(ledger), encoding="utf-8")
    assert build_verdict(root, "r1")["elapsed_s"] == pytest.approx(1800.0 + 120.0)
    assert jobs.status(root, "r1", build_status)["time"]["used_s"] == pytest.approx(1920.0)
    assert jobs.results(root, "r1", build_status)["context"]["took"] == "32 min"


def test_a_run_continued_after_a_pick_counts_its_search_sessions_and_each_check_once(root, world, monkeypatch):  # noqa: F811
    set_to(world, USE)
    pick(root, points(root)[0])
    monkeypatch.undo()  # the continued search runs the toy itself
    run = root / "runs" / "r1"
    job = continue_study(root, "r1", hours=0.001, log=lambda _m: None)
    assert job["phase"] == "done" and job["final"]["pick"] == 1
    job["started_at"] = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()  # the first session, days ago
    (run / "job.json").write_text(json.dumps(job), encoding="utf-8")
    entry, = picks.entries(root)
    expected = active_seconds(read_events(run)) + entry["active_s"]
    assert len({e.get("session") for e in read_events(run)}) == 2, "the search's two sessions, and no check's"
    assert build_verdict(root, "r1")["elapsed_s"] == pytest.approx(expected) and expected < 3600
    assert jobs.status(root, "r1", build_status)["time"]["used_s"] == pytest.approx(expected)


# -- fix round 1 ---------------------------------------------------------------------------------------


def test_a_checked_pick_is_said_by_every_reader_also_when_picks_json_is_torn(root, world, capsys):  # noqa: F811
    set_to(world, USE)
    pick(root, points(root)[0])
    roles = picks.entries(root)[0]["roles"]
    (root / "picks.json").write_text("{", encoding="utf-8")
    document = build_verdict(root, "r1")
    assert (document["decision"], document["pick"], document["picks"]) == ("use", 1, None)
    assert document["line"].startswith("Use: ") and document["advice"].startswith("Use the settings of pick 1:")
    status = jobs.status(root, "r1", build_status)
    assert status["sentence"] == "Finished." and "No point has been checked" not in status["best"]["line"]
    assert (status["picks"], status["can_pick"], status["can_resume"], status["can_continue"]) == (None, False, False, False)
    results = jobs.results(root, "r1", build_status)
    assert results["final"]["roles"] == roles and (results["final"]["line"], results["final"]["advice"]) == (
        document["line"], document["advice"])
    assert "was checked on 3 held-back cases" in results["summary_text"] and "not run" not in results["summary_text"]
    page = jobs.report_html(results)
    assert "The final check" in page and "Held back, and not run" not in page
    card = jobs.state_line(root, load_study(root), build_status)
    assert card["line"] == "finished · probably better on the terms you set (pick 1)" and card["picks_left"] is None
    home = str(root.parents[1])
    assert said_by(["study", "verdict", SLUG, "--home", home], capsys)[:2] == [document["line"], document["advice"]]
    assert said_by(["study", "status", SLUG, "--home", home], capsys)[:3] == [card["line"], document["line"],
                                                                                 document["advice"]]
    strict(document), strict(status), strict(results), strict(card)


def test_a_live_pick_is_said_by_its_number_also_when_picks_json_is_torn(root, world):  # noqa: F811
    import os

    set_to(world, USE)
    world.on_run = lambda w: execute_stop(root) if len(w.runs) == 3 else None
    pick(root, points(root)[0])
    run = root / "runs" / "r1"
    job = read_job(run)
    job.update(phase="check", pid=os.getpid(), check={"seeds": 3, "label": "pick-1", "pick": 1})
    (run / "job.json").write_text(json.dumps(job), encoding="utf-8")
    (root / "picks.json").write_text("{", encoding="utf-8")
    status = jobs.status(root, "r1", build_status)
    assert status["phase"] == "check" and status["sentence"] == "Checking pick 1 of 3 on the held-back cases."
    assert (status["can_resume"], status["can_continue"], status["can_check"]) == (False, False, False)
    assert jobs._pick_open(run) is True, "not known is not none"


def test_the_time_left_of_a_pick_counts_from_its_session(root):  # noqa: F811
    now = datetime.now(timezone.utc)
    entry = {"n": 1, "started_at": (now - timedelta(days=1)).isoformat()}
    left, _ = jobs._pick_left(entry, {"final_check_s": 100.0}, {"resumed_at": (now - timedelta(seconds=10)).isoformat()})
    assert 185.0 <= left <= 190.0
    left, _ = jobs._pick_left(entry, {"final_check_s": 100.0}, {})
    assert left == 0.0
    assert jobs._pick_left({"n": 1}, {"final_check_s": 100.0}, {}) == (None, None)


def test_a_check_that_dies_by_an_exception_records_its_seconds(root, world):  # noqa: F811
    set_to(world, USE)

    def die(w: World) -> None:
        if len(w.runs) == 1:  # this session began 5 s before
            events = root / "runs" / "r1" / "confirm" / "pick-1" / "events.jsonl"
            with events.open("a", encoding="utf-8") as handle:
                for at in ("10:00:00", "10:00:05"):
                    handle.write(json.dumps({"type": "x", "session": "before", "ts": f"2026-11-30T{at}+00:00"}) + "\n")
        if len(w.runs) == 4:
            raise RuntimeError("the computer fell over")

    world.on_run = die
    with pytest.raises(RuntimeError):
        pick(root, points(root)[0])
    entry, = picks.entries(root)
    assert entry["state"] == "checking" and entry["active_s"] >= 5.0
    assert read_job(root / "runs" / "r1")["phase"] == "failed"


def test_the_progress_of_a_pick_whose_start_runs_are_shared_reaches_its_planned_runs(root, world):  # noqa: F811
    """The starting point's runs of a second pick come from the shared cache and are counted as done."""
    set_to(world, USE)
    one, two = points(root)[:2]
    pick(root, one)
    world.runs.clear()
    seen = []
    world.on_run = lambda w: seen.append(jobs._check_progress(root / "runs" / "r1", read_job(root / "runs" / "r1"),
                                                              read_job(root / "runs" / "r1")["plan"], load_study(root)))
    pick(root, two)
    assert not world.of("start"), "its starting point ran no run"
    job = read_job(root / "runs" / "r1")
    done = jobs._check_progress(root / "runs" / "r1", {**job, "check": {"seeds": 3, "label": "pick-2", "pick": 2}},
                                job["plan"], load_study(root))
    assert done == {"done": 18, "planned": 18}
    finished = [e for e in read_events(root / "runs" / "r1" / "confirm" / "pick-2") if e.get("type") == "eval_finished"]
    assert sum(1 for e in finished if e.get("cached") and e.get("candidate_id") == "baseline") == 9
    counts = [s["done"] for s in seen]
    assert counts == sorted(counts) and counts[-1] >= 16, counts


# -- the final review ----------------------------------------------------------------------------------


def _learned(root):  # noqa: F811
    from evolvekit.app.store import Home
    from evolvekit.harness import memory
    from evolvekit.harness.manifest import load_harness

    return memory.learned(Home(root.parents[1]), load_harness(root / "harness").id)


@pytest.mark.parametrize("call", ["continue", "resume"])
@pytest.mark.parametrize("how", ["stopped", "aborted", "failed"])
def test_a_checked_pick_stays_the_answer_when_its_run_taken_up_again_ends_early(root, world, monkeypatch, call, how):  # noqa: F811
    """I1 of the final review: a "use" pick, then a continuation (or a resume) of its run that is stopped, aborted or
    fails. The verdict, the status, the downloads and the memory still say the pick."""
    from types import SimpleNamespace

    from evolvekit.harness import execute
    from evolvekit.harness.execute import resume_study

    set_to(world, USE)
    pick(root, points(root)[0])
    run = root / "runs" / "r1"
    before, values, learned = build_verdict(root, "r1"), execute._best_values(run), _learned(root)
    assert (before["decision"], before["pick"]) == ("use", 1) and [s["decision"] for s in learned["studies"]] == ["use"]

    def search(self, generations=None):
        if how == "failed":
            raise RuntimeError("the application fell over")
        return SimpleNamespace(stop_reason="stopped on request" if how == "stopped" else "every run failed",
                               generations=0, aborted=how == "aborted", best_id=None, best=None)

    monkeypatch.setattr("evolvekit.search.driver.Driver.run", search)
    monkeypatch.setattr(execute, "_best_id", lambda summary, traded: None)
    go = {"continue": lambda: continue_study(root, "r1", hours=0.001, log=lambda _m: None),
          "resume": lambda: resume_study(root, "r1", log=lambda _m: None)}[call]
    if how == "failed":
        with pytest.raises(RuntimeError):
            go()
    else:
        go()
    job = read_job(run)
    assert job["phase"] == ("stopped" if how == "stopped" else "failed")
    assert (job["final"]["pick"], job["final"]["decision"]) == (1, "use")
    after = build_verdict(root, "r1")
    assert {k: after[k] for k in ("decision", "pick", "line", "advice", "chance_words", "rule")} == {
        k: before[k] for k in ("decision", "pick", "line", "advice", "chance_words", "rule")}
    status = jobs.status(root, "r1", build_status)
    assert "No point has been checked" not in status["best"]["line"]
    assert execute._best_values(run) == values
    assert [(s["decision"], s["line"]) for s in _learned(root)["studies"]] == [
        (s["decision"], s["line"]) for s in learned["studies"]]


def test_a_side_of_compare_that_is_a_pick_has_the_verdict_s_chance_words(two_picks):
    """I2 of the final review: Compare captions a pick's chance with the verdict's `chance_words` (at the
    comparison's own level); the page never makes a level of its own."""
    from evolvekit.app import compare
    from evolvekit.app.store import Home

    root = two_picks  # noqa: F811
    document = build_verdict(root, "r1")
    side = compare.compare(Home(root.parents[1]), f"{SLUG}/r1", f"{SLUG}/r1", build_status)["a"]["final"]
    assert side["chance_words"] == document["chance_words"] and side["chance_words"]
    assert side["numbers_from"] == document["numbers_from"] and "role" in side["numbers_from"]
    # Task 4 of plan v2-1d: the pick and the study's picks, the verdict's, so the side heads "Pick 1 of 3: Use".
    assert (side["pick"], side["picks"]) == (document["pick"], document["picks"]) and side["pick"] == 1
    assert side["picks"]["allowed"] == PICKS_ALLOWED and side["picks"]["used"][0]["ordinal"] == 1


def test_a_pick_is_said_by_its_place_among_the_picks_that_count(root, world, capsys):  # noqa: F811
    """M1 of the final review: once a study's held-back cases changed, a pick's number in `picks.json` (`n`, the key
    and its folder) and its place among the picks that count (`ordinal`, "pick 1 of 3") differ. Every sentence for
    people says the place. Made up here: the one pick's place is set to 2."""
    set_to(world, USE)
    pick(root, points(root)[0])
    ledger = json.loads((root / "picks.json").read_text(encoding="utf-8"))
    ledger["entries"][0]["ordinal"] = 2
    (root / "picks.json").write_text(json.dumps(ledger), encoding="utf-8")
    path = root / ledger["entries"][0]["comparison"]
    comparison = json.loads(path.read_text(encoding="utf-8"))
    comparison["pick"]["ordinal"] = 2
    path.write_text(json.dumps(comparison), encoding="utf-8")
    document = build_verdict(root, "r1")
    assert document["pick"] == 1 and document["picks"]["used"][0]["ordinal"] == 2, "n stays the key"
    assert document["advice"].startswith("Use the settings of pick 2:")
    card = jobs.state_line(root, load_study(root), build_status)
    assert card["line"] == "finished · probably better on the terms you set (pick 2) · 2 picks left" and card["pick"] == 1
    text = report.render_report(document, jobs.results(root, "r1", build_status), root=root)
    assert f"- Pick 2 ({ledger['entries'][0]['id']}, run r1): " in text and "- Pick 1 (" not in text
