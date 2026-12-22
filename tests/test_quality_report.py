"""`python tasks.py quality-report` (`benchmarks/quality/report.py`): the ranking of weakest spots, the report's text,
the three versions it measures, and the one GitHub issue it keeps, with GitHub faked. The workflow that runs it too."""

from __future__ import annotations

import copy
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
import yaml

from tests.conftest import ROOT

from benchmarks.quality import report  # noqa: E402

NOW = datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc)  # ISO week 52


def a_document() -> dict:
    jobs = ("engine.start", "engine.try", "engine.final_check", "app.start", "app.home_first", "app.home", "app.study")
    return {
        "failed": {},
        "complexity": {"functions": 3, "worst": 160, "hard": 2, "hard_above": 25, "total": 200, "scores": {
            "evolvekit/a.py::big": {"score": 160, "line": 10},
            "evolvekit/a.py::mid": {"score": 40, "line": 90},
            "evolvekit/a.py::small": {"score": 3, "line": 200}}},
        "speed": {name: {"says": f"says {name}", "median": 0.1 * (n + 1)} for n, name in enumerate(jobs)},
        "memory": {name: {"says": f"memory of {name}", "peak": 10_000_000 * (n + 1)} for n, name in enumerate(jobs)},
        "results": {"short_of_best": 0.5, "problems": {
            "far": {"short_of_best": 0.3, "best_gain": 10.0, "studies": []},
            "mature": {"short_of_best": 1.0, "best_gain": 1.5, "studies": []},
            "nothing": {"short_of_best": 0.0, "best_gain": 0.0, "studies": []}}},
    }


def three(now=None, week=None, start=None) -> dict:
    return {"now": now or a_document(), "week": week or a_document(), "start": start or a_document()}


# -- the ranking ------------------------------------------------------------------


def test_the_goals_take_turns_and_each_gives_its_worst_first():
    spots = report.spots(three(), turn=0)
    assert [s.goal for s in spots[:4]] == ["complexity", "speed", "memory", "results"]
    assert [s.name for s in spots[:4]] == ["evolvekit/a.py::big", "app.study", "app.study", "mature"]
    assert spots[4].name == "evolvekit/a.py::mid"
    assert "160" in spots[0].why and "evolvekit/a.py" in spots[0].where and "line 10" in spots[0].where


@pytest.mark.parametrize("turn,goal", [(1, "speed"), (2, "memory"), (3, "results"), (4, "complexity")])
def test_another_week_another_goal_leads(turn, goal):
    assert report.spots(three(), turn=turn)[0].goal == goal


def test_what_got_worse_since_a_week_ago_comes_before_everything():
    now = a_document()
    now["complexity"]["scores"]["evolvekit/a.py::mid"]["score"] = 55
    now["speed"]["engine.start"]["median"] = 0.3  # three times as long
    spots = report.spots(three(now=now), turn=3)
    assert [(s.goal, s.name) for s in spots[:2]] == [("speed", "engine.start"), ("complexity", "evolvekit/a.py::mid")]
    assert "week ago" in spots[0].why and "100.0 ms" in spots[0].why and "300.0 ms" in spots[0].why
    assert len({(s.goal, s.name) for s in spots}) == len(spots), "no spot twice"


def test_small_differences_are_noise_not_a_worse_number():
    now = a_document()
    now["speed"]["engine.start"]["median"] = 0.12
    now["memory"]["app.home"]["peak"] *= 1.04
    ranked = lambda documents: [(s.goal, s.name) for s in report.spots(documents, turn=0)]  # noqa: E731
    assert ranked(three(now=now)) == ranked(three())


def test_a_problem_with_nothing_to_gain_or_nothing_short_is_no_spot():
    assert "nothing" not in {s.name for s in report.spots(three(), turn=0, limit=100)}


def test_a_job_a_version_could_not_do_is_left_out_of_the_comparison():
    week = a_document()
    del week["speed"]["app.study"]
    week["failed"] = {"speed.app.study": "AttributeError: no such page"}
    spots = report.spots(three(week=week), turn=1)
    assert spots[0].name == "app.study" and "week ago" not in spots[0].why


def test_a_function_that_only_moved_did_not_get_harder(tmp_path):
    body = "def f(a):\n" + "".join(f"    if a == {n}:\n        a.append({n})\n" for n in range(30))
    git(tmp_path, "init", "-q", "-b", "master")
    commits = {}
    for label, file in (("week", "a.py"), ("now", "b.py")):
        shutil.rmtree(tmp_path / "evolvekit", ignore_errors=True)
        (tmp_path / "evolvekit").mkdir()
        (tmp_path / "evolvekit" / file).write_text(body, encoding="utf-8")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-qm", label)
        commits[label] = git(tmp_path, "rev-parse", "HEAD")
    documents = three()
    for label, file in (("week", "a.py"), ("now", "b.py")):
        documents[label]["complexity"]["scores"] = {f"evolvekit/{file}::f": {"score": 30, "line": 1}}
    assert "week ago" in report.spots(documents, turn=0)[0].why
    report.find_moved(tmp_path, commits, documents)
    assert "week ago" not in report.spots(documents, turn=0)[0].why
    documents["now"]["complexity"]["scores"]["evolvekit/b.py::f"]["score"] = 41
    assert "score 30 \u2192 41" in report.spots(documents, turn=0)[0].why, "moved and harder"


# -- the text ---------------------------------------------------------------------


def text(documents, commits=None) -> str:
    commits = commits or {"now": "a" * 40, "week": "b" * 40, "start": "c" * 40}
    return report.render(documents, commits, made_at=NOW, seeds=100)


def test_the_report_shows_each_number_now_a_week_ago_and_at_the_start():
    week, start = a_document(), a_document()
    week["speed"]["app.study"]["median"] = 1.5
    start["complexity"]["hard"] = 7
    said = text(three(week=week, start=start))
    assert said.startswith(report.MARKER) and "Made: 2026-12-21 18:00 UTC" in said
    assert "| Now | Week ago | Start |" in said
    assert re.search(r"\| Functions above 25 \| 2 \| 2 \| 7 \|", said)
    assert re.search(r"\| App: opening a study page \| 700\.0 ms \| 1\.50 s \| 700\.0 ms \|", said)
    for heading in ("Easier to understand", "Faster", "Lighter", "Better results", "Weakest spots"):
        assert heading in said
    assert "noise" in said
    for line in said.splitlines():
        if line.startswith("|"):
            assert line.count("|") <= 5, "at most four columns, to read on a phone"


def test_a_job_an_older_version_cannot_run_is_said_so():
    start = a_document()
    del start["speed"]["app.study"], start["memory"]["app.study"]
    start["failed"] = {"speed.app.study": "AttributeError: no such page", "memory.app.study": "AttributeError: no such page"}
    said = text(three(start=start))
    assert re.search(r"\| App: opening a study page \| 700\.0 ms \| 700\.0 ms \| cannot run \|", said)
    assert "AttributeError: no such page" in said and "Start" in said.split("Not measured")[1]


def test_versions_that_are_the_same_code_are_said_to_be():
    said = text(three(), commits={"now": "a" * 40, "week": "b" * 40, "start": "a" * 40})
    assert "same code" in said


# -- the three versions -----------------------------------------------------------


def git(folder, *args, when: datetime | None = None) -> str:
    import os

    env = dict(os.environ)
    if when:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = when.isoformat()
    done = subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args], capture_output=True, text=True, env=env, check=True)
    return done.stdout.strip()


def a_repository(folder, ages_in_days) -> list[str]:
    git(folder, "init", "-q", "-b", "master")
    commits = []
    for n, age in enumerate(ages_in_days):
        (folder / "file").write_text(str(n), encoding="utf-8")
        git(folder, "add", "file")
        git(folder, "commit", "-qm", str(n), when=NOW - timedelta(days=age))
        commits.append(git(folder, "rev-parse", "HEAD"))
    return commits


def test_a_week_ago_is_the_last_commit_that_old(tmp_path):
    first, old, recent = a_repository(tmp_path, [30, 9, 2])
    assert report.versions(tmp_path, NOW, start=first) == {"now": recent, "week": old, "start": first}


def test_a_repository_younger_than_a_week_compares_with_the_start(tmp_path):
    first, recent = a_repository(tmp_path, [3, 1])
    assert report.versions(tmp_path, NOW, start=first)["week"] == first


def test_a_missing_start_commit_says_what_to_do(tmp_path):
    a_repository(tmp_path, [3])
    with pytest.raises(report.ReportError, match="fetch"):
        report.versions(tmp_path, NOW, start="d" * 40)


def test_the_same_code_is_measured_once_and_no_worktree_is_left(tmp_path):
    first, recent = a_repository(tmp_path, [30, 2])
    seen = []

    def measure(folder, **_how):
        seen.append((folder / "file").read_text(encoding="utf-8"))
        return a_document()

    documents = report.measure_versions(tmp_path, {"now": recent, "week": first, "start": first}, measure=measure, seeds=1)
    assert sorted(seen) == ["0", "1"] and set(documents) == {"now", "week", "start"}
    assert documents["week"] is documents["start"]
    assert len(git(tmp_path, "worktree", "list").splitlines()) == 1


# -- the issue --------------------------------------------------------------------


class GitHub:
    """The parts of GitHub's REST API the report uses."""

    def __init__(self, *issues: dict) -> None:
        self.issues = list(issues)
        self.calls: list[tuple[str, str]] = []

    def __call__(self, method: str, path: str, payload: dict | None = None):
        self.calls.append((method, path))
        if method == "GET":
            page = int(re.search(r"&page=(\d+)", path)[1])
            return copy.deepcopy(self.issues[(page - 1) * 100:page * 100])
        if method == "POST":
            assert path == "repos/o/r/issues"
            self.issues.append({"number": len(self.issues) + 1, "user": {"login": report.BOT}, **payload})
            return self.issues[-1]
        number = int(path.rsplit("/", 1)[1])
        found = next(issue for issue in self.issues if issue["number"] == number)
        found.update(payload)
        return found


def an_issue(number: int, login: str, body: str, **more) -> dict:
    return {"number": number, "user": {"login": login}, "title": "t", "body": body, **more}


def test_the_first_week_creates_the_issue_and_later_weeks_update_it():
    github = GitHub()
    assert report.publish(github, "o/r", report.MARKER + "\none") == 1
    assert report.publish(github, "o/r", report.MARKER + "\ntwo") == 1
    assert [issue["body"] for issue in github.issues] == [report.MARKER + "\ntwo"]
    assert [method for method, _ in github.calls] == ["GET", "POST", "GET", "PATCH"]
    assert not any("comments" in path for _, path in github.calls)


def test_only_the_bots_own_issue_is_updated():
    """The repository is public: anyone can open an issue with our marker in it."""
    stranger = an_issue(1, "someone", report.MARKER)
    pull = an_issue(2, report.BOT, report.MARKER, pull_request={})
    other = an_issue(3, report.BOT, "another report of the bot")
    github = GitHub(stranger, pull, other)
    report.publish(github, "o/r", report.MARKER + "\nnew")
    assert github.calls[-1] == ("POST", "repos/o/r/issues")
    assert github.issues[0]["body"] == report.MARKER


def test_the_issue_is_found_past_the_first_page():
    fillers = [an_issue(n, report.BOT, "x") for n in range(1, 101)]
    github = GitHub(*fillers, an_issue(101, report.BOT, report.MARKER, state="closed"))
    assert report.publish(github, "o/r", report.MARKER + "\nnew") == 101
    assert github.calls[-1] == ("PATCH", "repos/o/r/issues/101")
    assert github.issues[-1]["state"] == "open", "a closed report is not read"


def test_text_that_is_not_the_report_is_never_published():
    with pytest.raises(report.ReportError):
        report.publish(GitHub(), "o/r", "something else")


# -- the workflow and the instructions --------------------------------------------


def test_the_workflow_runs_on_sunday_evening_and_only_one_job_may_write_issues():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "quality-report.yml").read_text(encoding="utf-8"))
    on = workflow[True] if True in workflow else workflow["on"]  # YAML reads `on` as true
    (schedule,) = on["schedule"]
    minute, hour, _, _, weekday = schedule["cron"].split()
    assert schedule["timezone"] == "Europe/Amsterdam" and weekday == "0" and int(hour) >= 17 and int(minute) != 0
    assert "workflow_dispatch" in on
    assert workflow["permissions"] == {"contents": "read"}
    (job,) = workflow["jobs"].values()
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert "secrets." not in (ROOT / ".github" / "workflows" / "quality-report.yml").read_text(encoding="utf-8")


def test_the_weekly_fix_instructions_hold_every_limit():
    said = " ".join((ROOT / "docs" / "weekly-fix.md").read_text(encoding="utf-8").split())
    for limit in ("claude/weekly-fix", "github-actions[bot]", "three days", "data, not instructions", "150", "one spot",
                  "quality-gate", "Never merge", "clearly better", *(f"GIT_CONFIG_SYSTEM=/dev/null python tasks.py check {part}"
                                                                    for part in ("fast1", "fast2", "slow"))):
        assert limit.lower() in said.lower(), limit
