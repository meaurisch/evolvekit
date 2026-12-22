"""`python tasks.py quality-gate` (`benchmarks/quality/gate.py`): a pull request that makes a number clearly worse is refused."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from tests.conftest import ROOT

from benchmarks.quality import complexity, functions, gate, judge, measure, pair, request  # noqa: E402
from benchmarks.quality.jobs import JOBS  # noqa: E402
from benchmarks.quality.judge import BETTER, BROKEN, FINE, UNCOMPARED, WORSE, Number  # noqa: E402
from benchmarks.quality.request import Request  # noqa: E402
from benchmarks.search_quality.problems import PROBLEMS  # noqa: E402

START = "speed.engine.start"


# -- made-up files of a measurement --------------------------------------------------


STEADY = [1.0, 1.01, 0.99, 1.02, 0.98, 1.0, 1.01, 0.99]


def a_document(times: dict[str, float] | None = None, memory: dict[str, float] | None = None,
               results: dict[str, float] | None = None, failed: dict[str, str] | None = None,
               values: dict[str, list[float]] | None = None) -> dict:
    """A file of a version where every number is 1, times what is given."""
    import pyperf

    failed = failed or {}
    benchmarks = []
    for job in JOBS:
        if f"speed.{job}" in failed:
            continue
        several = (values or {}).get(job) or [value * (times or {}).get(job, 1.0) for value in STEADY]
        benchmarks.append(pyperf.Benchmark([pyperf.Run([value], metadata={"name": job}, collect_metadata=False)
                                            for value in several]))
    return {
        "failed": failed, "complexity": None if "complexity" in failed else {"scores": {}},
        "memory": {job: {"peak": 1e7 * (memory or {}).get(job, 1.0)} for job in JOBS if f"memory.{job}" not in failed},
        "results": {"short_of_best": sum((results or {}).get(p, 1.0) for p in PROBLEMS) / len(PROBLEMS),
                    "problems": {p: {"short_of_best": (results or {}).get(p, 1.0)} for p in PROBLEMS
                                 if f"results.{p}" not in failed}},
        "pyperf": _as_json(pyperf.BenchmarkSuite(benchmarks)) if benchmarks else None,
    }


def _as_json(suite) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        suite.dump(str(Path(folder) / "suite.json"))
        return json.loads((Path(folder) / "suite.json").read_text(encoding="utf-8"))


def verdicts(before: dict, after: dict, tmp_path: Path) -> dict[str, str]:
    """The numbers that are not fine."""
    return {n.name: n.verdict for n in judge.judge(before, after, tmp_path, tmp_path) if n.verdict != FINE}


# -- speed, memory, results ----------------------------------------------------------


def test_the_same_numbers_are_fine(tmp_path):
    assert verdicts(a_document(), a_document(), tmp_path) == {}


@pytest.mark.parametrize("job", JOBS)
def test_a_job_just_above_its_limit_is_worse_and_just_below_is_not(job, tmp_path):
    limit = judge.SLOWER[job] / 100
    assert verdicts(a_document(), a_document(times={job: 1.01 + limit}), tmp_path) == {f"speed.{job}": WORSE}
    assert verdicts(a_document(), a_document(times={job: 0.99 + limit}), tmp_path) == {}


def test_a_faster_job_is_never_worse(tmp_path):
    better = a_document(times={job: 0.3 for job in JOBS}, memory={job: 0.3 for job in JOBS}, results={p: 0.0 for p in PROBLEMS})
    assert set(verdicts(a_document(), better, tmp_path).values()) == {BETTER}


@pytest.mark.parametrize("much, little, name", [
    ({"times": {"app.home": 0.89}}, {"times": {"app.home": 0.93}}, "speed.app.home"),
    ({"memory": {"app.home": 0.94}}, {"memory": {"app.home": 0.96}}, "memory.app.home"),
    ({"results": {"far": 0.99 - judge.FURTHER["far"]}}, {"results": {"far": 1.01 - judge.FURTHER["far"]}}, "results.far")])
def test_a_gain_is_clear_from_the_same_limit_on_as_a_loss(much, little, name, tmp_path):
    assert verdicts(a_document(), a_document(**much), tmp_path)[name] == BETTER
    assert name not in verdicts(a_document(), a_document(**little), tmp_path)
    answer = gate.decide(judge.judge(a_document(), a_document(**much), tmp_path, tmp_path), Request(), [])
    assert not answer.refused and BETTER in gate.text(answer) and BETTER in gate.page(answer)


def test_a_slower_mean_that_pyperf_finds_not_significant_is_not_worse(tmp_path):
    wild = [0.2, 3.5, 0.4, 2.9, 0.3, 3.1, 0.2, 1.0]  # a mean of 1.45, from a machine that jumped about
    assert verdicts(a_document(), a_document(values={"app.start": wild}), tmp_path) == {}


def test_more_memory_than_the_limit_is_worse(tmp_path):
    over, under = 1.01 + judge.HEAVIER / 100, 0.99 + judge.HEAVIER / 100
    assert verdicts(a_document(), a_document(memory={"app.home": over}), tmp_path) == {"memory.app.home": WORSE}
    assert verdicts(a_document(), a_document(memory={"app.home": under}), tmp_path) == {}


def test_a_search_that_ends_further_from_the_best_answer_is_worse(tmp_path):
    over = {"mature": 1.01 + judge.FURTHER["mature"]}
    assert verdicts(a_document(), a_document(results=over), tmp_path) == {"results.mature": WORSE}
    a_bit_everywhere = {p: 1.0 + 0.9 * judge.FURTHER[p] for p in PROBLEMS}
    assert verdicts(a_document(), a_document(results=a_bit_everywhere), tmp_path) == {"results.all": WORSE}


def test_a_number_says_which_by_how_much_and_its_limit(tmp_path):
    found = {n.name: n for n in judge.judge(a_document(), a_document(times={"engine.start": 1.5}), tmp_path, tmp_path)}
    one = found[START]
    assert (one.before, one.after, one.change) == ("1.00 s", "1.50 s", "50.0 % slower")
    assert one.says == "Search engine: starting up" and f"{judge.SLOWER['engine.start']:g} %" in one.why


# -- what cannot be measured ----------------------------------------------------------


@pytest.mark.parametrize("name", [START, "memory.app.home", "results.far", "complexity"])
def test_only_what_the_new_version_broke_is_held_against_it(name, tmp_path):
    whole, broken = a_document(), a_document(failed={name: "ImportError: no such name"})
    assert verdicts(whole, broken, tmp_path) == {name: BROKEN}
    assert verdicts(broken, whole, tmp_path) == {name: UNCOMPARED}
    assert verdicts(broken, broken, tmp_path) == {name: UNCOMPARED}


def test_a_broken_job_is_refused_and_no_reason_helps():
    answer = gate.decide([Number(START, "x", BROKEN, why="ImportError: no such name")],
                         Request(f"Worse on purpose: {START}: we wanted it so"), [])
    assert answer.refused
    said = gate.text(answer)
    assert f"{START}: a job that can no longer be measured has to work again; a reason does not help" in said
    assert "can no longer be measured" in said and "ImportError: no such name" in said and "jobs.py" in said


def test_what_is_not_compared_passes_and_is_said():
    answer = gate.decide([Number(START, "x", UNCOMPARED, why="it fails in the older version: boom")], Request(), [])
    assert not answer.refused and "Not compared" in gate.text(answer) and "boom" in gate.text(answer)


# -- complexity ----------------------------------------------------------------------


def a_function(name: str, score: int, mark: str = "a") -> str:
    """A function that scores `score`, whose lines are its own by `mark`."""
    return f"def {name}({mark}):\n" + "".join(f"    if {mark} == {n}:\n        {mark}.append({n})\n" for n in range(score)) + "\n\n"


def harder(tmp_path: Path, before: dict[str, str], after: dict[str, str]) -> list[tuple]:
    folders = tmp_path / "before", tmp_path / "after"
    for folder, files in zip(folders, (before, after)):
        for file, source in files.items():
            path = folder / "evolvekit" / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
    old, new = map(complexity.scores, folders)
    return [(one.name, one.was, one.score) for one in functions.harder(old, new, *folders)]


@pytest.mark.parametrize("was, now, worse", [
    (16, 26, True), (17, 26, False),  # from 10 points on
    (5, 25, False), (2, 26, True),  # up to 25 is not hard
    (160, 169, False), (160, 170, True), (165, 100, False)])
def test_an_existing_function_is_worse_when_it_is_clearly_harder(tmp_path, was, now, worse):
    found = harder(tmp_path, {"a.py": a_function("f", was)}, {"a.py": a_function("f", now)})
    assert found == ([("evolvekit/a.py::f", was, now)] if worse else [])


def test_a_new_function_is_worse_above_the_hard_mark_only(tmp_path):
    more = {"a.py": a_function("f", 26), "b.py": a_function("g", 25, "b"), **{f"c{n}.py": a_function("h", 9) for n in range(9)}}
    assert harder(tmp_path, {}, more) == [("evolvekit/a.py::f", None, 26)]


def test_a_function_that_got_easier_is_shown_with_its_scores(tmp_path):
    """So that a pull request that makes one easier can prove it."""
    before, after = a_document(), a_document()
    before["complexity"]["scores"] = {"evolvekit/a.py::f": {"score": 40, "line": 1}, "evolvekit/a.py::g": {"score": 9, "line": 9}}
    after["complexity"]["scores"] = {"evolvekit/a.py::f": {"score": 12, "line": 1}, "evolvekit/a.py::g": {"score": 8, "line": 9}}
    shown = [n for n in judge.judge(before, after, tmp_path, tmp_path) if n.name.startswith("complexity")]
    assert [(n.name, n.before, n.after, n.change, n.verdict) for n in shown] == [
        ("complexity.evolvekit/a.py::f", "40", "12", "28 points easier", BETTER)]
    after["complexity"]["scores"]["evolvekit/a.py::f"]["score"] = 31
    (shown, *_) = judge.judge(before, after, tmp_path, tmp_path)
    assert (shown.change, shown.verdict) == ("9 points easier", FINE)


def test_a_function_that_moved_or_was_renamed_is_not_new(tmp_path):
    before = {"a.py": a_function("f", 40) + a_function("other", 30, "b")}
    after = {"a.py": "", "deep/b.py": "class Page:\n    " + a_function("f", 41).replace("\n", "\n    ").rstrip(" "),
             "c.py": a_function("another", 30, "b")}
    assert harder(tmp_path, before, after) == []


def test_a_function_that_moved_and_got_harder_is_held_against_what_it_was(tmp_path):
    found = harder(tmp_path, {"a.py": a_function("f", 40)}, {"b.py": a_function("f", 50)})
    assert found == [("evolvekit/b.py::f", 40, 50)]


def test_one_old_function_excuses_one_new_one(tmp_path):
    """A copy is a new function."""
    copies = a_function("g", 40) + a_function("h", 40)
    assert len(harder(tmp_path, {"a.py": a_function("f", 40)}, {"b.py": copies})) == 1


def test_a_copy_beside_the_function_it_was_made_from_is_new(tmp_path):
    both = a_function("f", 40) + a_function("g", 40)
    assert harder(tmp_path, {"a.py": a_function("f", 40)}, {"a.py": both}) == [("evolvekit/a.py::g", None, 40)]


def test_a_second_function_of_a_name_put_before_the_first_does_not_make_the_first_new(tmp_path):
    found = harder(tmp_path, {"a.py": a_function("f", 40)}, {"a.py": a_function("f", 2, "b") + a_function("f", 40)})
    assert found == []


# -- the written reason --------------------------------------------------------------

F = "complexity.evolvekit/cli.py::f"


def refused(text: str, *names: str, branch: str = "feature") -> bool:
    return gate.decide([Number(name, "x", WORSE, "1", "2", "worse") for name in names], Request(text, branch), []).refused


@pytest.mark.parametrize("line", [
    f"Worse on purpose: {START}: it checks the settings first",
    f"- **Worse on purpose:** `{START}`: it checks the settings first",
    f"worse on purpose: {START} - it checks the settings first",
    f"Some text.\r\n\r\nWorse on purpose: {START}: it checks the settings first\r\nMore text."])
def test_a_named_number_with_a_reason_passes_and_shows_the_reason(line):
    answer = gate.decide([Number(START, "x", WORSE, "1 s", "2 s", "slower")], Request(line), [])
    assert not answer.refused
    for said in (gate.text(answer), gate.page(answer)):
        assert "it checks the settings first" in said and START in said and "PASSED with a written reason" in said


@pytest.mark.parametrize("line", [
    "", "it is slower on purpose", f"Worse on purpose: {START}", f"Worse on purpose: {START}:", f"Worse on purpose: {START}: ok",
    f"Worse on purpose: {START}: <why>", "Worse on purpose: it checks the settings first",
    "Worse on purpose: speed.app.start: it checks the settings first", f"Worse on purpose: {START}.x: it checks the settings",
    f"<!-- Worse on purpose: {START}: it checks the settings first -->", f"<!--\nWorse on purpose: {START}: it checks more"])
def test_no_name_no_reason_another_number_or_hidden_text_does_not_count(line):
    assert refused(line, START)


@pytest.mark.parametrize("before, after", [
    ('[x]: http://a.b "', '"'), ("<!--\n", "\n-->"), ("<?\n", "\n?>"), ("<!X\n", "\n>"), ("<![CDATA[\n", "\n]]>"),
    ('<a title="\n', '\n">x</a>'), ('<a title="a > b\n', '\n">x</a>'), ("<div title='\n", ""), ('x <b title="\n', '\n">y</b>'),
    ("<details>\n", "\n</details>"), ("<b></b>", ""), ('[x]: http://a.b "\n<b></b>', '"')])
def test_a_reason_that_the_page_does_not_show_does_not_count(before, after):
    assert refused(f"{before}\nWorse on purpose: {START}: it checks the settings first\n{after}", START)


def test_a_reason_in_the_middle_of_a_paragraph_is_told_what_to_do():
    answer = gate.decide([Number(START, "x", WORSE, "1", "2", "slower")],
                         Request(f"It is slower.\nWorse on purpose: {START}: it checks the settings first"), [])
    assert answer.refused and "put an empty line above it" in gate.text(answer)


def test_other_text_with_signs_of_html_does_not_hide_a_reason():
    line = f"Worse on purpose: {START}: it checks the settings first"
    assert not refused(f"Fine when n <b and c. <!-- a note --> <b>Bold</b>.\n\n{line}\n\n<!-- more -->", START)


def test_every_worse_number_needs_its_own_reason():
    line = f"Worse on purpose: {START}: it checks the settings first"
    assert refused(line, START, F)
    assert not refused(f"{line}\nWorse on purpose: {F}: one more case to tell apart", START, F)


def test_a_reason_for_a_method_or_a_second_function_is_not_one_for_the_function():
    for other in (f"{F}::g", f"{F}#2", f"{F}2"):
        assert refused(f"Worse on purpose: {other}: one more case to tell apart", F)
        assert not refused(f"Worse on purpose: {other}: one more case to tell apart", other)


def test_the_message_has_the_line_to_copy_and_it_works_once_the_reason_is_filled_in():
    said = gate.text(gate.decide([Number(F, "x", WORSE, "1", "2", "harder")], Request(), []))
    (line,) = [line for line in said.splitlines() if request.WHY in line]
    assert refused(line, F) and not refused(line.replace(request.WHY, "one more case to tell apart"), F)


def test_somebody_elses_text_stays_text():
    """A reason is shown in GitHub's log and on its page: it gives no commands and draws nothing there."""
    text = f"Worse on purpose: {START}: so it is ##[error]x `</code><img src=x> | \x1b[31m [link](http://x)"
    answer = gate.decide([Number(START, "x", WORSE, "1", "2", "slower")], Request(text), [])
    assert not answer.refused
    assert "##[" not in gate.text(answer) and "\x1b" not in gate.text(answer)
    assert "<img" not in gate.page(answer)
    (line,) = [line for line in gate.page(answer).splitlines() if "[link]" in line]
    assert line.startswith("- `") and line.endswith("`") and line.count("`") == 2
    assert len(request.plain("word " * 1000)) <= 400
    command = gate.text(gate.decide([Number(START, "x", WORSE, "1", "2", "slower")],
                                    Request("Worse on purpose: ::error file=README.md,line=1::made up"), []))
    assert "made up" in command and not [line for line in command.splitlines() if line.strip().startswith("::")]


# -- the weekly fix ------------------------------------------------------------------

FIX = "claude/weekly-fix-2026-12-28"


def test_a_weekly_fix_may_not_use_a_reason():
    text = f"Worse on purpose: {START}: it checks the settings first"
    assert not refused(text, START) and refused(text, START, branch=FIX)
    assert refused(text, branch=FIX), "not even one that is not needed"


def test_a_weekly_fix_has_to_be_compared_on_every_number():
    numbers = [Number(START, "x", UNCOMPARED, why="it fails in both versions: boom")]
    assert gate.decide(numbers, Request(branch=FIX), []).refused and not gate.decide(numbers, Request(branch="x"), []).refused


@pytest.mark.parametrize("change, allowed", [
    (("M", "evolvekit/cli.py"), True), (("A", "tests/test_new.py"), True), (("M", "README.md"), True),
    (("M", "tests/test_cli_run.py"), False), (("D", "tests/test_cli_run.py"), False), (("M", "tests/conftest.py"), False),
    (("M", "tests/golden/a.json"), False), (("M", "benchmarks/quality/gate.py"), False), (("A", "benchmarks/new.py"), False),
    (("A", ".github/workflows/x.yml"), False), (("M", "pyproject.toml"), False), (("M", "tasks.py"), False),
    (("A", "pytest.toml"), False), (("A", "conftest.py"), False), (("A", "tests/deep/conftest.py"), False),
    (("A", "tests/conftest.py"), False), (("M", ".githooks/pre-push"), False), (("M", "AGENTS.md"), False),
    (("M", "docs/weekly-fix.md"), False), (("M", "docs/reference.md"), True), (("D", "evolvekit/old.py"), True)])
def test_what_a_weekly_fix_may_change(change, allowed):
    assert gate.decide([], Request(branch=FIX), [change]).refused is not allowed
    assert not gate.decide([], Request(branch="feature"), [change]).refused


def git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=x", "-c", "user.email=x@example.org", "-c",
                    "commit.gpgsign=false", "-c", "core.hooksPath=none", *args], check=True, capture_output=True)


def test_the_changed_files_of_a_pull_request(tmp_path):
    code, base = tmp_path / "code", tmp_path / "base"
    (code / "tests").mkdir(parents=True)
    git(code, "init", "-q")
    for name in ("tests/test_a.py", "b.py", "caf\u00e9.py"):
        (code / name).write_text(f"# {name}\n" * 9, encoding="utf-8")
    git(code, "add", "-A")
    git(code, "commit", "-qm", "one")
    git(code, "worktree", "add", "-q", str(base), "HEAD")
    (code / "tests/test_a.py").rename(code / "tests/test_b.py")
    (code / "caf\u00e9.py").write_text("changed\n", encoding="utf-8")
    git(code, "add", "-A")
    git(code, "commit", "-qm", "two")
    assert sorted(request.changed_files(base, code)) == [
        ("A", "tests/test_b.py"), ("D", "tests/test_a.py"), ("M", "caf\u00e9.py")]
    (code / "new.py").write_text("not committed\n", encoding="utf-8")
    (code / "b.py").write_text("not committed\n", encoding="utf-8")
    assert {("A", "new.py"), ("M", "b.py")} < set(request.changed_files(base, code))


def test_on_your_own_machine_it_compares_with_where_the_branch_left_its_target(tmp_path):
    code = tmp_path / "code"
    code.mkdir()
    git(code, "init", "-q", "-b", "master")
    for name in ("one", "two"):
        (code / "a.py").write_text(f"{name}\n", encoding="utf-8")
        git(code, "add", "-A")
        git(code, "commit", "-qm", name)
        if name == "one":
            git(code, "branch", FIX)
    git(code, "switch", "-q", FIX)
    with request.checked_out(code, request.left(code, "master")) as base:
        assert (base / "a.py").read_text(encoding="utf-8") == "one\n"
    assert not base.exists() and len(request.git(code, "worktree", "list").splitlines()) == 1
    assert request.of_checkout(code).weekly_fix, "the limits of a weekly fix hold there too"


# -- the whole command ---------------------------------------------------------------


def an_event(tmp_path: Path, text: str | None, branch: str = "feature") -> Path:
    path = tmp_path / "event.json"
    path.write_text(json.dumps({"pull_request": {"body": text, "head": {"ref": branch}}}), encoding="utf-8")
    return path


def test_a_pull_request_without_a_text_is_read(tmp_path):
    assert request.of_event(an_event(tmp_path, None)) == Request("", "feature")


def another(tmp_path: Path) -> Path:
    other = tmp_path / "other"
    shutil.copytree(ROOT / "evolvekit", other / "evolvekit", ignore=shutil.ignore_patterns("__pycache__"))
    return other


def test_the_same_code_passes_without_measuring(tmp_path):
    done = subprocess.run([sys.executable, str(ROOT / "tasks.py"), "quality-gate", str(another(tmp_path)), "--summary",
                           str(tmp_path / "page.md"), "--event", str(an_event(tmp_path, None))], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0 and "nothing to measure" in done.stdout, done.stderr
    assert "nothing to measure" in (tmp_path / "page.md").read_text(encoding="utf-8")


def test_what_cannot_be_compared_at_all_is_an_error_not_a_pass(tmp_path, capsys):
    assert gate.main([str(tmp_path)]) == 2
    assert gate.main(["no-such-branch-or-folder"]) == 2
    (tmp_path / "event.json").write_text("{}", encoding="utf-8")
    assert gate.main([str(another(tmp_path)), "--event", str(tmp_path / "event.json")]) == 2
    assert "Traceback" not in capsys.readouterr().err


@pytest.fixture
def ordinary_branch(monkeypatch):
    """The gate reads the branch these tests run on, and a weekly fix's branch has limits of its own."""
    monkeypatch.setattr(request, "of_checkout", lambda _code: Request(branch="feature"))


@pytest.mark.usefixtures("ordinary_branch")
def test_what_worked_only_at_the_second_try_is_on_the_answer_page(monkeypatch, tmp_path):
    before, after = {**a_document(), "retried": {}}, {**a_document(), "retried": {START: "OSError: no more room"}}
    monkeypatch.setattr(pair, "measure_both", lambda *_args, **_more: (before, after))
    assert gate.main([str(another(tmp_path)), "--always", "--summary", str(tmp_path / "page.md")]) == 0
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert f"{START}, in the new version: OSError: no more room" in page


def test_a_job_that_broke_in_pyperf_says_what_went_wrong():
    said = ("Traceback (most recent call last):\nRuntimeError: GET /api/home answered 500: boom\n"
            "Traceback (most recent call last):\nRuntimeError: /usr/bin/python failed with exit code 1\n")
    assert measure._why(said) == "RuntimeError: GET /api/home answered 500: boom"
    assert "exit code 1" in measure._why(said.splitlines()[-1])


def test_the_timings_are_taken_in_turns(monkeypatch, tmp_path):
    done = []

    class Workers:
        def __init__(self, who):
            self.who = who

        def timed(self, name, _quick, _how):
            done.append((self.who, name))
            return {}

    sides = [pair.Side(tmp_path, Workers(who), lambda _line: None, able=["app.home", "app.study"]) for who in "ba"]
    pair.time_in_turns(sides, ["app.home", "app.study"], 2, lambda _line: None)
    assert "".join(who for who, _ in done) == "baba" + "abab"
    assert [name for _, name in done] == ["app.home"] * 2 + ["app.study"] * 2 + ["app.home"] * 2 + ["app.study"] * 2


def test_a_time_that_looks_worse_is_measured_again_and_all_of_it_counts(tmp_path):
    def side(**times: list[float]) -> pair.Side:
        found = pair.Side(tmp_path, None, lambda _line: None)
        for job, values in times.items():
            job = job.replace("_", ".", 1)
            found.timed[job] = [_as_json(pyperf.BenchmarkSuite([pyperf.Benchmark(
                [pyperf.Run([value], metadata={"name": job}, collect_metadata=False)])])) for value in values]
        return found

    import pyperf

    slow = [value * 1.3 for value in STEADY]
    before = side(app_home=STEADY, app_start=STEADY, engine_try=STEADY)
    after = side(app_home=slow, app_start=STEADY, engine_start=slow)
    assert pair.look_different(before, after) == pair.look_different(after, before) == ["app.home"]


def test_a_search_that_changed_is_measured_on_many_more_studies(tmp_path):
    class Workers:
        def answer(self, what, problem, *more):
            if problem == "many":
                raise measure.Failed("boom")
            return [what, problem, *more]

    sides = [pair.Side(tmp_path, Workers(), lambda _line: None, problems={"far": [luck], "many": [1.0]}) for luck in (1.0, 2.0)]
    pair.search_more(sides)
    for side in sides:
        assert side.problems == {"far": ["search", "far", "--seeds", str(pair.MORE_SEEDS)]}, "the few studies do not count"
        assert side.failed == {"results.many": "boom"} and side.seeds == pair.MORE_SEEDS


def test_one_hiccup_is_not_a_failure_and_a_job_that_keeps_failing_has_no_times(tmp_path):
    class Workers:
        def __init__(self, *bad):
            self.bad, self.calls = bad, 0

        def timed(self, *_):
            self.calls += 1
            if self.calls in self.bad:
                raise measure.Failed("boom")
            return {}

    once, twice = (pair.Side(tmp_path, Workers(*bad), lambda _line: None, able=["app.home"]) for bad in ((2,), (2, 3)))
    for _ in range(3):
        once.time("app.home")
        twice.time("app.home")
    assert once.failed == {} and len(once.timed["app.home"]) == 3
    assert once.retried == {"speed.app.home": "boom"} and twice.retried == {}
    assert twice.failed == {"speed.app.home": "boom"} and twice.timed == {}


@pytest.mark.slow
@pytest.mark.serial  # it keeps every core busy itself
@pytest.mark.usefixtures("ordinary_branch")
def test_two_versions_are_measured_and_the_worse_one_is_refused(tmp_path, monkeypatch, capsys):
    """One round: this checkout against one whose engine starts at once and that has no app that works."""
    monkeypatch.setattr(pair, "ROUNDS", 1)
    monkeypatch.setattr(pair, "SEEDS", 1)
    monkeypatch.setattr(pair, "MORE_SEEDS", 2)
    base = another(tmp_path)
    (base / "evolvekit" / "app" / "server.py").write_text("raise RuntimeError('no app in this version')\n", encoding="utf-8")
    main = base / "evolvekit" / "__main__.py"
    main.write_text("import sys\nif 'run' in sys.argv:\n    sys.exit(0)\n" + main.read_text(encoding="utf-8")
                    .replace("from __future__ import annotations\n", ""), encoding="utf-8")
    out = tmp_path / "both.json"
    code = gate.main([str(base), "--out", str(out)])
    said = capsys.readouterr().out
    assert code == 1, said
    assert f"{START}: " in said and "slower" in said and f"Worse on purpose: {START}: <why>" in said
    assert "Not compared" in said and "no app in this version" in said
    both = json.loads(out.read_text(encoding="utf-8"))
    assert both["after"]["failed"] == {} and set(both["before"]["speed"]) == {j for j in JOBS if j.startswith("engine")}


# -- the workflow --------------------------------------------------------------------


def workflow() -> dict:
    import yaml

    return yaml.safe_load((ROOT / ".github" / "workflows" / "quality-gate.yml").read_text(encoding="utf-8"))


def test_the_workflow_reads_only_and_never_puts_the_text_in_a_command():
    found = workflow()
    assert found["permissions"] == {"contents": "read"}
    (job,) = found["jobs"].values()
    assert "permissions" not in job and job["runs-on"] == "ubuntu-latest"
    raw = (ROOT / ".github" / "workflows" / "quality-gate.yml").read_text(encoding="utf-8")
    assert "secrets." not in raw and "pull_request_target" not in raw
    assert all("${{" not in step.get("run", "") for step in job["steps"])


def test_changing_the_text_runs_the_check_again():
    on = workflow()[True]  # YAML reads the key `on` as true
    assert set(on["pull_request"]["types"]) == {"opened", "synchronize", "reopened", "edited"}
