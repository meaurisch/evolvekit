"""The trade-off of a run as the app serves it (`jobs.tradeoff`, `GET /api/studies/{slug}/tradeoff`): the document as
written, with the study's picks now, the table's numbers of its points, the run's documents under other goals and
whether a point can be picked; and the one sentence of a run that has none. All data is made up: toy studies searched
once in this process (`test_picks.ran`, and `one` and `unfolded` below)."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from evolvekit.app import AppError, api, combinations, jobs
from evolvekit.app.store import Home
from evolvekit.app.verdict import build_verdict
from evolvekit.harness import rerank
from evolvekit.harness.execute import run_study
from evolvekit.status import build_status
from test_picks import GAIN, LOSE, an_entry, goal_file, held_back, ran, snapshot, some_point, write_ledger  # noqa: F401
from test_tradeoff_study import LOWER_TOTAL, MORE_PICKED, SLUG, a_home

SERVED = ("picks", "served", "others", "can_pick", "why_not")
"""The keys the route lays over the document as written; the points and the start gain `n`."""
RERANKED = "A pick is checked under the study's own goal; to pick under this one, use evolvekit study pick --goal FILE."


@pytest.fixture
def root(ran, tmp_path):  # noqa: F811
    shutil.copytree(ran, tmp_path / "home")
    return tmp_path / "home" / "studies" / SLUG


def asked(root: Path, document_of=build_status, **query) -> tuple[int, object]:
    """What `GET /api/studies/<slug>/tradeoff?<query>` answers, through the route table and JSON as it is sent:
    `(200, document)`, or the refusal's `(status, sentence)`."""
    path = f"/api/studies/{root.name}/tradeoff"
    for method, pattern, handle in api.ROUTES:
        match = pattern.fullmatch(path)
        if method == "GET" and match:
            req = SimpleNamespace(home=Home(root.parents[1]), params=match.groupdict(), query=query,
                                  server=SimpleNamespace(status_document=document_of))
            try:
                return 200, json.loads(json.dumps(handle(req), allow_nan=False))
            except AppError as exc:
                return exc.status, str(exc)
    raise LookupError(path)


def served(root: Path, **query) -> dict:
    status, document = asked(root, **query)
    assert status == 200, document
    assert isinstance(document, dict)
    return document


def on_disk(root: Path, name: str = "tradeoff.json") -> dict:
    return json.loads((root / "runs" / "r1" / name).read_text(encoding="utf-8"))


def as_written(document: dict) -> dict:
    """The served document without what the route lays over it."""
    out = {key: value for key, value in document.items() if key not in SERVED}
    out["points"] = [{k: v for k, v in p.items() if k != "n"} for p in document["points"]]
    out["start"] = {k: v for k, v in document["start"].items() if k != "n"}
    if "better" in out:
        out["better"] = {k: v for k, v in out["better"].items() if k not in ("says", "row")}
    return out


def job_says(root: Path, **change) -> None:
    path = root / "runs" / "r1" / "job.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **change}), encoding="utf-8")


def searching(root: Path, phase: str = "search") -> None:
    """The run goes again, in this process: a continuation's search, or a pick's check."""
    job_says(root, phase=phase, pid=os.getpid(), resumed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))


# -- served -----------------------------------------------------------------------------------------


def test_the_served_document_is_the_file_with_the_study_s_picks_now_and_the_table_s_numbers(root):
    before = snapshot(root)
    document = served(root, run="r1")
    assert as_written(document) == {k: v for k, v in on_disk(root).items() if k != "picks"}
    assert document["picks"] == build_verdict(root, "r1")["picks"], "the tab and the strip agree"
    assert document["picks"]["used"] == [] and document["picks"]["allowed"] == 3
    table = combinations.document(root, "r1")
    numbers = {row["id"]: row["n"] for row in table["rows"]}
    assert document["start"]["n"] == table["start"]["n"] is not None
    for point in document["points"]:
        expected = table["start"]["n"] if point["id"] == document["start"]["id"] else numbers.get(point["id"])
        assert point["n"] == expected, point["id"]
    assert any(point["n"] is not None for point in document["points"] if point["id"] != document["start"]["id"])
    assert (document["can_pick"], document["why_not"]) == (True, None)
    assert document["others"] == []
    written = datetime.fromtimestamp((root / "runs" / "r1" / "tradeoff.json").stat().st_mtime, timezone.utc)
    assert document["served"] == {"run": "r1", "goal": None, "written": written.isoformat(timespec="seconds"),
                                  "searching": False}
    assert served(root) == document, "the latest run without ?run="
    assert snapshot(root) == before, "the route writes nothing"


def test_the_better_points_are_said_by_their_numbers_in_the_table(root):
    document = served(root, run="r1")
    numbers = {p["id"]: p["n"] for p in document["points"]}
    ids = document["better"]["ids"]
    assert ids and ids == [p["id"] for p in document["points"] if p["beats_start"]]
    says = document["better"]["says"]
    assert says.startswith(f"{len(ids)} points are better than today on every measure, beyond the noise: combinations ")
    assert all(str(numbers[i]) in says for i in ids) and not any(i in says for i in ids)


def test_a_point_the_table_has_no_row_for_has_no_number(root):
    path = root / "runs" / "r1" / "tradeoff.json"
    document = on_disk(root)
    document["points"].append({**document["points"][-1], "id": "g999-c9999"})
    path.write_text(json.dumps(document), encoding="utf-8")
    assert served(root)["points"][-1]["n"] is None


def test_a_pick_recorded_since_is_named_while_the_file_stays_as_it_was(root):
    path = root / "runs" / "r1" / "tradeoff.json"
    file = path.read_bytes()
    point = some_point(root)
    write_ledger(root, an_entry(1, id=point, cases=held_back(root), decision=None, state="checking",
                                roles={"total": GAIN.to_json(), "picked_count": LOSE(0.03).to_json()}))
    document = served(root)
    assert [(p["n"], p["run"], p["id"]) for p in document["picks"]["used"]] == [(1, "r1", point)]
    assert document["picks"] == build_verdict(root, "r1")["picks"]
    assert document["can_pick"] is False and document["why_not"], "a pick is still being checked"
    assert path.read_bytes() == file


def checked_picks(root: Path) -> list[str]:
    """Three points of the run that the table has a row for, with picks of them in the ledger, out of their order: the
    first picked twice (keep, then worse), the second once (use), the third still checked; a pick of another run's."""
    start = on_disk(root)["start"]["id"]
    rows = {row["id"] for row in combinations.document(root, "r1")["rows"]}
    ids = [p["id"] for p in on_disk(root)["points"] if p["id"] != start and p["id"] in rows][:3]
    assert len(ids) == 3
    found = [an_entry(3, id=ids[0], decision="worse"), an_entry(1, id=ids[0], decision="keep"),
             an_entry(2, id=ids[1], decision="use"), an_entry(4, id=ids[2], decision=None, state="checking"),
             an_entry(5, id=ids[2], run="r0", decision="use", comparison="runs/r0/confirm/pick-5/comparison.json")]
    for entry in found:
        path = root / entry["comparison"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    write_ledger(root, *found)
    return ids


def test_each_checked_pick_of_the_run_says_its_answer_on_its_own_row(root):
    ids = checked_picks(root)
    checked = {row["id"]: row["checked"] for row in combinations.document(root, "r1")["rows"]}
    assert (checked.pop(ids[0]), checked.pop(ids[1])) == ("worse", "use"), "the latest finished pick by its number"
    assert set(checked.values()) == {None}, "one still checked, and another run's pick, say nothing here"
    searching(root, "check")  # a pick's check goes on: the finished ones keep their answers
    assert {row["id"]: row["checked"] for row in combinations.document(root, "r1")["rows"]}[ids[1]] == "use"


def test_a_ledger_that_cannot_be_read_marks_no_pick_on_the_table(root):
    checked_picks(root)
    (root / "picks.json").write_text("{", encoding="utf-8")
    assert {row["checked"] for row in combinations.document(root, "r1")["rows"]} == {None}


def test_an_unreadable_ledger_serves_no_picks_and_says_why(root):
    (root / "picks.json").write_text("{", encoding="utf-8")
    document = served(root)
    assert document["picks"] is None and document["can_pick"] is False
    assert document["why_not"].startswith(f"{root.name}/picks.json cannot be read")


def test_a_re_ranked_document_is_served_by_its_goal_listed_and_offers_no_pick(root):
    rerank.rerank(root, "r1", goal_file(root, {"measures": [MORE_PICKED, LOWER_TOTAL]}, name="more picked.yaml"))
    main = served(root)
    says = " and ".join(m["says"] for m in on_disk(root, "tradeoff.morepicked.json")["goal"]["measures"])
    assert main["others"] == [{"goal": "morepicked", "says": says}]
    assert main["can_pick"] is True
    for asked_as in ("morepicked", "more picked.yaml"):
        other = served(root, goal=asked_as)
        assert as_written(other) == {k: v for k, v in on_disk(root, "tradeoff.morepicked.json").items() if k != "picks"}
        assert other["served"]["goal"] == "morepicked" and other["others"] == main["others"]
        assert (other["can_pick"], other["why_not"]) == (False, RERANKED)
        assert other["picks"] == main["picks"]
    assert asked(root, goal="cheaper") == (404, "There is no trade-off of this run under cheaper.")
    (root / "runs" / "r1" / "tradeoff.broken.json").write_text("{", encoding="utf-8")
    assert served(root)["others"] == [{"goal": "broken", "says": None}, *main["others"]]
    assert asked(root, goal="broken")[0] == 409


def test_the_file_is_served_while_the_run_searches_again_and_while_a_pick_is_checked(root):
    searching(root)
    document = served(root)
    assert document["served"]["searching"] is True
    assert document["can_pick"] is False and document["why_not"] == "run r1 has not ended yet"
    searching(root, "check")
    assert served(root)["served"]["searching"] is False


def test_a_torn_document_is_a_409_with_its_error(root):
    (root / "runs" / "r1" / "tradeoff.json").write_text('{"schema": 1, "points": [', encoding="utf-8")
    status, said = asked(root)
    assert status == 409 and said.startswith("The trade-off of this run cannot be read: Expecting value")
    assert said.endswith(".") and not said.endswith("..") and "\n" not in said
    (root / "runs" / "r1" / "tradeoff.json").write_text("[]", encoding="utf-8")
    assert asked(root) == (409, "The trade-off of this run cannot be read: it is not a trade-off document.")


def test_a_run_unknown_to_the_study_is_a_404(root):
    assert asked(root, run="r9") == (404, "there is no run 'r9' in this study")


# -- absent -----------------------------------------------------------------------------------------


def test_a_run_in_its_first_search_draws_the_trade_off_when_it_ends(root):
    (root / "runs" / "r1" / "tradeoff.json").unlink()
    searching(root)
    assert asked(root) == (404, "The trade-off is drawn when the search ends.")


def test_a_finished_run_without_a_document_says_why_from_its_status(root):
    (root / "runs" / "r1" / "tradeoff.json").unlink()
    assert asked(root) == (404, "This run has no trade-off to draw."), "the status has a curve: no reason of its own"
    why = "the run ended before the starting point had finished the full cases"

    def status_of(run_dir: Path) -> dict:
        found = build_status(run_dir)
        found["progress"]["tradeoff"] = {**found["progress"]["tradeoff"], "available": False, "why": why}
        return found

    assert asked(root, status_of) == (404, "The run ended before the starting point had finished the full cases.")


@pytest.fixture(scope="module")
def one(tmp_path_factory):
    """The home of a finished study of one measure."""
    root = a_home(tmp_path_factory.mktemp("one"), {"levels": [LOWER_TOTAL]}, generations=1) / "studies" / SLUG
    assert run_study(root, "r1", log=lambda _m: None)["phase"] == "done"
    return root.parents[1]


@pytest.fixture(scope="module")
def unfolded(tmp_path_factory):
    """The home of a finished study of goals in order that holds back one case, so it was not searched as a trade-off."""
    goal = {"levels": [{**LOWER_TOTAL, "equal_within": "1 %"}, MORE_PICKED]}
    root = a_home(tmp_path_factory.mktemp("unfolded"), goal, generations=1) / "studies" / SLUG
    assert run_study(root, "r1", log=lambda _m: None)["phase"] == "done"
    return root.parents[1]


def documents(root: Path) -> list[str]:
    """What the page reads of a run, as sent."""
    return [json.dumps(document, allow_nan=False) for document in (
        jobs.status(root, "r1", build_status), jobs.results(root, "r1", build_status), combinations.document(root, "r1"))]


def test_a_one_measure_run_does_not_trade_measures_and_its_documents_stay_as_they_were(one, tmp_path):
    shutil.copytree(one, tmp_path / "home")
    root = tmp_path / "home" / "studies" / SLUG
    before, files = documents(root), snapshot(root)
    assert asked(root) == (404, "This run does not trade measures.")
    assert asked(root, run="r1", goal="other") == (404, "There is no trade-off of this run under other.")
    assert documents(root) == before and snapshot(root) == files


def test_a_run_of_goals_in_order_not_searched_as_a_trade_off_says_why(unfolded, tmp_path):
    shutil.copytree(unfolded, tmp_path / "home")
    root = tmp_path / "home" / "studies" / SLUG
    assert asked(root) == (404, "This run does not trade measures: a point is checked on at least two held-back cases, "
                                "and this study holds back one.")


def test_a_run_from_before_the_folding_that_could_be_folded_now_says_only_that_it_does_not_trade(unfolded, tmp_path):
    """Its copy of `study.yaml` has goals in order and no `pick`, and nothing would keep it from being folded today:
    it has no reason on record."""
    shutil.copytree(unfolded, tmp_path / "home")
    root = tmp_path / "home" / "studies" / SLUG
    items = json.loads((root / "cases" / "s2.json").read_text(encoding="utf-8"))["items"]
    (root / "cases" / "s3.json").write_text(json.dumps({"items": [{**i, "value": i["value"] + 3} for i in items]}),
                                            encoding="utf-8")
    pinned = root / "runs" / "r1" / "study.yaml"
    text = pinned.read_text(encoding="utf-8")
    assert "pick:" not in text and "cases/s2.json" in text
    pinned.write_text(text.replace("- cases/s2.json", "- cases/s2.json\n  - cases/s3.json", 1), encoding="utf-8")
    assert asked(root) == (404, "This run does not trade measures.")
