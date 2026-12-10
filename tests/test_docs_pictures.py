"""The pictures of the README and the manuals: every one that is named is there, and `docs/app/` has none that nobody names.

Historical plans and designs (`docs/superpowers/`) name the pictures of their day and are not read."""

from __future__ import annotations

import importlib.util
import os
import re
import signal
import sys
import time
from pathlib import Path

import pytest

import made_up_studies
from evolvekit.lock import pid_alive

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "docs" / "app"
DOCUMENTS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
NAMED = re.compile(r'!\[(?P<alt>[^\]]*)\]\((?P<md>[^)\s]+)\)|(?:src|srcset)="(?P<html>[^"\s]+)"')
"""A picture in Markdown, or in the HTML that GitHub shows (`<img src>`, `<source srcset>`)."""


def _pictures(document: Path) -> list[Path]:
    names = [m["md"] or m["html"] for m in NAMED.finditer(document.read_text(encoding="utf-8"))]
    return [(document.parent / name).resolve() for name in names if "://" not in name]


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("make_screenshots", APP / "make_screenshots.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_picture_that_a_document_names_is_there():
    named = {document.name: _pictures(document) for document in DOCUMENTS}
    assert named["README.md"] and named["app.md"]
    assert not [(name, str(p)) for name, pictures in named.items() for p in pictures if not p.is_file()]


def test_every_picture_of_the_app_is_named_by_a_document():
    named = {p for document in DOCUMENTS for p in _pictures(document)}
    assert not [p.name for p in sorted(APP.glob("*.png")) if p.resolve() not in named]


def test_no_picture_is_owed_and_each_has_words_of_its_own():
    text = (ROOT / "docs" / "app.md").read_text(encoding="utf-8")
    assert "<!-- picture" not in text
    words = [m["alt"] for m in NAMED.finditer(text) if m["md"]]
    assert all(len(alt) >= 4 for alt in words) and len(set(words)) == len(words)


def test_the_script_takes_the_pictures_that_are_there_from_states_the_library_has(script):
    assert {f"{s.name}-{theme}.png" for s in script.SHOTS for theme in s.themes} == {p.name for p in APP.glob("*.png")}
    written = [state for states in script.LIBRARIES for state in states]
    assert set(written) <= set(made_up_studies.STATES) and len(set(written)) == len(written)
    needed = {re.sub("[{}]", "", state) for s in script.SHOTS for state in re.findall(r"\{[a-z]+\}", s.route)} - {"best"}
    assert needed <= set(written)
    assert {name for s in script.SHOTS for name in [s.name] if s.library != 0} <= {"combinations-big", "silent", "gone"}, \
        "Home is over the finished studies and the one that runs"


def test_a_persons_library_gives_the_pictures_of_the_studies_that_were_named(script):
    names = {s.name for s in script.taken({"use": "mine", "running": None, "keep": None})}
    assert {"home", "start", "setup", "overview-use", "combinations", "combination", "the-run"} <= names
    assert not names & {"overview-running", "overview-keep", "compare", "combinations-big", "silent", "gone"}
    assert {"overview-running", "overview-keep", "compare"} <= {s.name for s in script.taken({"use": "a", "running": "b", "keep": "c"})}


def test_a_page_that_is_not_whole_is_photographed_again_and_never_kept(script, monkeypatch, tmp_path):
    def page(words="", main='<main id="main">'):
        return main + '<h1 id="page-title">Tours</h1>' + words + "</main>"

    assert script.whole(page()) == ""
    assert [script.whole(dom) for dom in ("", page(main='<main id="main" aria-busy="true">'), page("<p>Something went wrong</p>"),
                                          page('<div class="pep-bubble">'), '<main id="main"><p class="loading">')] == [
        "it was not drawn", "it was still loading", "it could not be read", "Pepper's bubble was open", "it was not drawn"]
    for words in ("No tries to show.", "No combinations to show."):
        assert script.whole(page(f"<p>{words}</p>")) == "its documents had not arrived", words
    early = page("<p>No answer yet</p>")
    assert script.whole(early) == "" and script.whole(early, finished=True) == "its answer had not arrived"

    def photographs(*doms):
        pages = iter(doms)

        def one(browser, url, window, target):
            target.write_bytes(b"picture")
            return next(pages)
        monkeypatch.setattr(script, "_take", one)

    target = tmp_path / "a.png"
    target.write_bytes(b"committed")
    photographs("", early, page())
    script.take("edge", "url", (1, 1), target, finished=True)
    assert target.read_bytes() == b"picture", "the third one was whole"
    target.write_bytes(b"committed")
    for dom, why in (("", "it was not drawn"), (early, "its answer had not arrived")):
        photographs(dom, dom, dom)
        with pytest.raises(SystemExit, match=f"a.png: {why}"):
            script.take("edge", "url", (1, 1), target, finished=True)
        assert target.read_bytes() == b"committed", "the picture that is there is kept"
    assert [p.name for p in tmp_path.iterdir()] == ["a.png"], "and nothing is left beside it"


def test_a_picture_of_a_study_with_an_answer_is_known_to_be_one(script):
    """Not of a running one, whose strip says *No answer yet* in its final check, nor of Home, where one that runs is too."""
    finished = {shot.name for shot in script.SHOTS if shot.finished}
    assert {"overview-use", "overview-keep", "phone-use", "combinations", "combination", "combinations-big", "the-run"} <= finished
    assert not finished & {"home", "start", "setup", "compare", "overview-running", "phone-running", "silent", "gone"}


BROWSER = """
import pathlib, subprocess, sys, time
mode, profile, folder = sys.argv[1], pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])
hold = ("import os, pathlib, sys, time; f = open(sys.argv[1] + '/held', 'w'); "
        "pathlib.Path(sys.argv[2], 'child').write_text(str(os.getpid())); time.sleep(90)")
subprocess.Popen([sys.executable, "-c", hold, str(profile), str(folder)])
while not (folder / "child").is_file() or not (folder / "child").read_text():
    time.sleep(0.05)
if mode == "hangs":
    time.sleep(90)
"""


@pytest.mark.parametrize(("mode", "why"), [("hangs", "the browser did not end"), ("returns", "a.png was not written")])
def test_a_browser_that_gives_no_picture_is_ended_whole_and_its_profile_is_gone(script, monkeypatch, tmp_path, mode, why):
    """Made up: one that hangs, and a launcher that returns at once, as Edge's does; a child of either holds the profile."""
    profiles = []

    def command(browser, url, window, target, profile):
        profiles.append(profile)
        return [sys.executable, str(tmp_path / "browser.py"), mode, str(profile), str(tmp_path)]

    (tmp_path / "browser.py").write_text(BROWSER, encoding="utf-8")
    monkeypatch.setattr(script, "_command", command)
    monkeypatch.setattr(script, "ENDS_S", 3.0 if mode == "hangs" else 30.0)
    monkeypatch.setattr(script, "WRITTEN_S", 1.0)
    try:
        with pytest.raises(SystemExit, match=why):
            script._take("edge", "url", (1, 1), tmp_path / "a.png")
        child = int((tmp_path / "child").read_text())
        until = time.monotonic() + 5
        while pid_alive(child) and time.monotonic() < until:
            time.sleep(0.05)
        assert not pid_alive(child) and len(profiles) == 1 and not profiles[0].exists()
    finally:
        if (tmp_path / "child").is_file() and pid_alive(int((tmp_path / "child").read_text())):
            os.kill(int((tmp_path / "child").read_text()), signal.SIGTERM)


def test_a_library_whose_children_do_not_end_is_left_with_its_stop_file(script, monkeypatch, tmp_path):
    """The file is what still ends them."""
    class Made:
        def __init__(self, home, **how):
            self.home = home
            home.mkdir()

        def write(self, states):
            pass

        def close(self):
            (self.home / "stop").write_text("stop\n", encoding="utf-8")
            raise RuntimeError("still running: [7]; the file is left in place to end them")

    monkeypatch.setattr(script, "Library", Made)
    monkeypatch.setattr(script.tempfile, "tempdir", str(tmp_path))
    with pytest.raises(RuntimeError, match="still running"), script.made_up(("running",)) as home:
        pass
    assert (home / "stop").is_file()


@pytest.mark.parametrize("given", [["--study", "a"], ["--running", "a"], ["--compare", "a"], ["--only", "home", "--study", "a"],
                                   ["--home", "lib"], ["--home", "lib", "--study", "a", "--only", "combinations-big"],
                                   ["--home", "lib", "--study", "a", "--only", "overview-running"]])
def test_flags_that_would_take_nothing_or_be_ignored_are_an_error(script, monkeypatch, capsys, given):
    monkeypatch.setattr(script, "photograph", lambda *_: pytest.fail("a picture"))
    monkeypatch.setattr(script, "made_up", lambda *_: pytest.fail("a library"))
    with pytest.raises(SystemExit) as ended:
        script.main([*given, "--browser", "none"])
    assert ended.value.code == 2 and "error: " in capsys.readouterr().err


def test_the_library_and_the_server_end_when_a_picture_fails(script, monkeypatch, tmp_path):
    ended, homes = [], []

    class Made:
        def __init__(self, home, **how):
            self.home, self.how = home, how
            homes.append(home)
            assert home.parent.is_dir()

        def write(self, states):
            self.states = states

        def close(self):
            ended.append(("library", self.states[0]))

    class Served:
        def __init__(self, home, port):
            self.url, self.token = "http://127.0.0.1:1/", "t"

        def start(self):
            pass

        def stop(self):
            ended.append("server")

    def fails(*_args, **_how):
        raise SystemExit("home-light.png was not written")

    monkeypatch.setattr(script, "Library", Made)
    monkeypatch.setattr(script, "AppServer", Served)
    monkeypatch.setattr(script, "take", fails)
    monkeypatch.setattr(script, "best_of", lambda *_: 1)
    with pytest.raises(SystemExit):
        script.main(["--out", str(tmp_path), "--browser", "none"])
    assert ended[-2:] == ["server", ("library", "running")]
    assert homes and not homes[0].parent.exists(), "the temporary folder is gone"
