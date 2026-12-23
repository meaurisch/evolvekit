"""`python tasks.py quality` (`benchmarks/quality`): the four goals of a checkout, printed and saved as one file."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import tasks
from tests.conftest import ROOT

from benchmarks.quality import complexity, jobs, measure, words  # noqa: E402

KEPT = ROOT / "benchmarks" / "search_quality" / "results"


def a_checkout(folder: Path, source: str) -> Path:
    (folder / "evolvekit" / "app").mkdir(parents=True)
    (folder / "evolvekit" / "app" / "page.py").write_text(source, encoding="utf-8")
    return folder


# -- easier to understand ---------------------------------------------------------

NESTED = "def f(a, b):\n    if a:\n        if b:\n            return 1\n    return 0\n"


def test_every_function_has_its_score_under_its_file_and_name(tmp_path):
    code = a_checkout(tmp_path, NESTED + "\n\nclass Page:\n    def show(self):\n        return 1\n")
    assert complexity.scores(code) == {
        "evolvekit/app/page.py::Page::show": {"score": 0, "line": 9},
        "evolvekit/app/page.py::f": {"score": 3, "line": 1},
    }


def test_a_comment_cannot_hide_a_function_from_its_score(tmp_path):
    code = a_checkout(tmp_path, NESTED.replace("b):", "b):  # complexipy: ignore", 1))
    assert complexity.scores(code)["evolvekit/app/page.py::f"]["score"] == 3


def test_two_functions_of_one_name_are_both_kept(tmp_path):
    code = a_checkout(tmp_path, NESTED + "\n\ndef f():\n    return 2\n")
    assert {name: found["score"] for name, found in complexity.scores(code).items()} == {
        "evolvekit/app/page.py::f": 3, "evolvekit/app/page.py::f#2": 0}


def test_the_summary_counts_the_hard_functions():
    scores = {"a": {"score": 26, "line": 1}, "b": {"score": 25, "line": 1}, "c": {"score": 0, "line": 1}}
    assert complexity.summary(scores) == {"functions": 3, "total": 51, "worst": 26, "hard": 1, "hard_above": 25}


# -- the whole command ------------------------------------------------------------


def quality(*args: object) -> tuple[int, str]:
    done = subprocess.run([sys.executable, str(ROOT / "tasks.py"), "quality", *map(str, args)], capture_output=True,
                          text=True, encoding="utf-8", timeout=600)
    return done.returncode, done.stdout + done.stderr


def kept_records() -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(KEPT.iterdir()) if p.is_file()}


@pytest.mark.slow
@pytest.mark.serial  # it keeps every core busy itself
def test_one_command_measures_another_folder_on_all_four_goals(tmp_path):
    """Quick: every job once. The other folder is this code with one more function, so its numbers are its own."""
    other, before = tmp_path / "other", kept_records()
    shutil.copytree(ROOT / "evolvekit", other / "evolvekit", ignore=shutil.ignore_patterns("__pycache__"))
    (other / "evolvekit" / "extra.py").write_text(NESTED, encoding="utf-8")
    out = tmp_path / "numbers.json"
    code, said = quality(other, "--quick", "--out", out)
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["failed"] == {} and code == 0, said
    assert document["format"] == measure.FORMAT and document["settings"]["quick"] is True
    assert document["code"]["folder"] == str(other.resolve())
    assert document["complexity"]["scores"]["evolvekit/extra.py::f"]["score"] == 3
    names = {"engine.start", "engine.try", "engine.final_check", "app.start", "app.home_first", "app.home", "app.study"}
    assert set(document["speed"]) == set(document["memory"]) == names
    assert all(job["median"] > 0 and job["values"] for job in document["speed"].values())
    assert all(job["peak"] > 100_000 for job in document["memory"].values())
    assert set(document["results"]["problems"]) == {"far", "ridge", "mature", "nothing", "many"}
    assert {b.get_name() for b in measure.pyperf_suite(document)} == names, "pyperf can read its part back"
    assert kept_records() == before, "the benchmark's kept records are not touched"
    assert not list(other.rglob("__pycache__")), "nothing is written into the folder that is measured"
    for goal in ("Easier to understand", "Faster", "Lighter", "Better results"):
        assert goal in said


@pytest.mark.slow
@pytest.mark.serial
def test_a_job_the_code_cannot_do_is_named_and_the_rest_is_measured(tmp_path):
    """It also proves that the other folder's evolvekit is the one that runs: this checkout's app works."""
    other, out = tmp_path / "other", tmp_path / "numbers.json"
    shutil.copytree(ROOT / "evolvekit", other / "evolvekit", ignore=shutil.ignore_patterns("__pycache__"))
    (other / "evolvekit" / "app" / "server.py").write_text("raise RuntimeError('no app in this version')\n", encoding="utf-8")
    code, said = quality(other, "--quick", "--out", out)
    document = json.loads(out.read_text(encoding="utf-8"))
    assert code == 1
    apps = {"app.start", "app.home_first", "app.home", "app.study"}
    assert set(document["failed"]) == {f"{goal}.{job}" for goal in ("speed", "memory") for job in apps}
    assert all("no app in this version" in why for why in document["failed"].values()), document["failed"]
    assert set(document["speed"]) == {"engine.start", "engine.try", "engine.final_check"} == set(document["memory"])
    assert document["results"]["problems"] and "no app in this version" in said


def test_the_apps_jobs_never_measure_their_memory_at_the_same_time(tmp_path):
    """They share one library, and Windows refuses to replace a file there that another app has open."""
    lock, running, together, asked = threading.Lock(), [], [], []

    def answer(_what, name, *_more, **_options):
        with lock:
            asked.append(name)
            running.append(name)
            together.append([one for one in running if one.startswith("app.")])
        time.sleep(0.05)
        with lock:
            running.remove(name)
        return 1

    memory, problems = measure.side_by_side(SimpleNamespace(work=tmp_path, answer=answer), list(measure.JOBS),
                                            lambda _what, step: step(), 1)
    assert max(len(apps) for apps in together) == 1, "two apps on one library"
    assert list(memory) == list(measure.JOBS) and list(problems) == list(measure.PROBLEMS)
    assert sorted(asked) == sorted([*measure.JOBS, *measure.PROBLEMS])


AN_APP = """
import socket, sys, time
answer, ends = sys.argv[1:3]
door = socket.create_server(("127.0.0.1", 0))
print(f"http://127.0.0.1:{door.getsockname()[1]}/?token=key", flush=True)
for said in (b"HTTP/1.1 200 OK\\r\\nContent-Length: 2\\r\\n\\r\\nhi", answer.encode().decode("unicode_escape").encode()):
    caller, _ = door.accept()
    caller.recv(65536)
    caller.sendall(said)
    caller.close()
if ends == "stays":
    time.sleep(60)
"""
CUT_OFF = r"HTTP/1.1 200 OK\r\nContent-Length: 18\r\n\r\n"


def an_app(tmp_path, answer: str, ends: str):
    """`app.start` on an app that gives this answer when it is asked to stop, and then ends or stays."""
    (tmp_path / "app.py").write_text(AN_APP, encoding="utf-8")
    return jobs.app_start(tmp_path, [sys.executable, str(tmp_path / "app.py"), answer, ends])


@pytest.mark.parametrize("answer", [CUT_OFF, ""], ids=["cut off", "none"])
def test_an_app_that_is_gone_before_its_last_answer_is_sent_has_stopped(tmp_path, answer):
    assert an_app(tmp_path, answer, "ends")() > 0


@pytest.mark.parametrize("answer", [CUT_OFF, "", CUT_OFF + "x" * 18], ids=["cut off", "none", "whole"])
def test_an_app_that_does_not_end_fails_its_job(monkeypatch, tmp_path, answer):
    monkeypatch.setattr(jobs, "WAIT_S", 2)
    with pytest.raises(subprocess.TimeoutExpired):
        an_app(tmp_path, answer, "stays")()


def test_an_app_that_refuses_to_stop_fails_its_job(tmp_path):
    with pytest.raises(RuntimeError, match="answered 403"):
        an_app(tmp_path, r"HTTP/1.1 403 No\r\nContent-Length: 0\r\n\r\n", "stays")()


def test_a_folder_without_evolvekit_is_refused(tmp_path):
    code, said = quality(tmp_path)
    assert code == 2 and "evolvekit" in said and "Traceback" not in said


def test_what_it_says_is_utf8_whatever_the_system_writes_in(tmp_path):
    """Windows gives a pipe the system's code page, which broke on the first sign outside ASCII."""
    folder = tmp_path / "caf\u00e9 \u2713"
    folder.mkdir()
    done = subprocess.run([sys.executable, str(ROOT / "tasks.py"), "quality", str(folder)], capture_output=True, timeout=60,
                          env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert done.returncode == 2 and folder.name in done.stderr.decode("utf-8"), done.stderr


def test_secrets_do_not_reach_what_is_measured(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    env = measure.environment(tmp_path / "code", tmp_path / "scratch")
    assert not {"OPENROUTER_API_KEY", "GITHUB_TOKEN"} & set(env)
    assert env["PYTHONPATH"] == str(tmp_path / "code")


# -- the words --------------------------------------------------------------------


def test_numbers_are_said_in_units_people_read():
    assert words.seconds(0.0123) == "12.3 ms" and words.seconds(2.345) == "2.35 s"
    assert words.megabytes(35_400_000) == "35.4 MB"


# -- the entry points -------------------------------------------------------------


def test_the_measuring_tools_are_bounded_like_ruff():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for tool in ("complexipy", "pyperf"):
        assert re.search(rf'"{tool}>=[\d.]+,<[\d.]+"', pyproject), tool


def test_the_new_entry_points_are_in_agents_md_and_the_manual():
    line = next(line for line in (ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines() if "Entry points" in line)
    manual = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
    for command in ("quality", "quality-gate", "quality-report"):
        assert command in line and f"`python tasks.py {command}" in manual
    assert tasks.quality and tasks.quality_gate and tasks.quality_report
