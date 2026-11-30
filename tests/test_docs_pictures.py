"""The pictures of the README and the manuals: every one that is named is there, and `docs/app/` has none that nobody names.

Historical plans and designs (`docs/superpowers/`) name the pictures of their day and are not read."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

import made_up_studies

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
    taken = iter(["", page()])
    monkeypatch.setattr(script, "_take", lambda *_: next(taken))
    script.take("edge", "url", (1, 1), tmp_path / "a.png")
    monkeypatch.setattr(script, "_take", lambda *_: "")
    with pytest.raises(SystemExit, match="a.png: it was not drawn"):
        script.take("edge", "url", (1, 1), tmp_path / "a.png")


def test_the_library_and_the_server_end_when_a_picture_fails(script, monkeypatch, tmp_path):
    ended = []

    class Made:
        def __init__(self, home, **how):
            self.home, self.how = home, how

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
