"""Shared fixtures. Everything here is offline and deterministic."""

from __future__ import annotations

import multiprocessing.spawn  # noqa: F401  (see below)
import os
import sys
from pathlib import Path

import pytest

# `multiprocessing.spawn` reads `sys.executable` once, when it is first imported. Some tests
# stand an empty `pythonw.exe` in for it and run code that imports the module; had that been
# the first import, every later process pool of the session would start that file (Windows:
# WinError 193). Imported here, it keeps the real interpreter.

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# A run's search seed is random in the app; the suite pins it to 1 (what every run used before)
# so a test of a whole search sees the same combinations every time, in this process and in the
# processes it starts. Set here, at import, because session- and module-scoped fixtures run
# searches before any function-scoped fixture could. Tests of the seed itself unset it.
os.environ["EVOLVEKIT_SEED"] = "1"

EXAMPLES_ROOT = ROOT / "examples"
EXAMPLE_DIR = EXAMPLES_ROOT / "binpacking"
EXAMPLE_CONFIG = EXAMPLE_DIR / "evolvekit.yaml"


@pytest.fixture(autouse=True)
def _no_developer_secrets(monkeypatch):
    """The suite is offline: it must neither need nor read the real keys in a
    developer's `.env`. Tests of the loader itself switch it back on."""
    monkeypatch.setenv("EVOLVEKIT_NO_DOTENV", "1")


@pytest.fixture(scope="session")
def example_root() -> Path:
    """`examples/`, for tests that assert across both worked examples."""
    return EXAMPLES_ROOT


@pytest.fixture(scope="session")
def example_dir() -> Path:
    return EXAMPLE_DIR


@pytest.fixture(scope="session")
def example_config_path() -> Path:
    return EXAMPLE_CONFIG


@pytest.fixture(scope="session")
def skeleton_source() -> str:
    return (EXAMPLE_DIR / "skeleton.py").read_text(encoding="utf-8")


@pytest.fixture
def minimal_raw(tmp_path: Path) -> dict:
    """A minimal valid config document plus a skeleton file on disk."""
    skeleton = tmp_path / "skeleton.py"
    skeleton.write_text(
        "# EVOLVE-BLOCK-START\ndef f():\n    return 1\n# EVOLVE-BLOCK-END\n",
        encoding="utf-8",
    )
    return {
        "problem": {"skeleton": "skeleton.py"},
        "evaluate": {
            "stages": [{"id": "static", "kind": "builtin-static"}],
            "score": {"objective": "value"},
        },
        "models": {
            "small": {"provider": "fake", "model": "s", "options": {"responses": ["x"]}},
            "strong": {"provider": "fake", "model": "b", "options": {"responses": ["x"]}},
        },
    }


@pytest.fixture(scope="session")
def made_up_library(tmp_path_factory):
    """`(library, documents, stderr)`: every made-up study but `big` (`made_up_studies.py`), the documents the app gave
    of each right after it was written, and what it printed to stderr meanwhile. Its children have ended: the files
    are for reading. It takes about 35 s (55 s on a busy machine), once, when a test first asks for it: mark that test `slow`."""
    import contextlib
    import io

    import made_up_studies

    said = io.StringIO()
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("EVOLVEKIT_NO_DOTENV", "1")
        patch.setattr("evolvekit.app.progress._said", set())  # a fault is printed once per process
        # A run every two minutes: nothing a test reads of a running study moves.
        library = made_up_studies.Library(tmp_path_factory.mktemp("made up") / "home", minutes=10, pace_s=120)
        try:
            library.write([state for state in made_up_studies.STATES if state != "big"])
            with contextlib.redirect_stderr(said):
                found = made_up_studies.documents(library)
        finally:
            library.close()
    return library, found, said.getvalue()


@pytest.fixture(scope="session")
def study_documents(made_up_library):
    """`{state: {"study", "harness", "runs", "status", "tries", "results", "combinations", "verdict"}}` of every made-up
    study but `big`, as the JSON API gives them (`made_up_studies.documents`). Do not change them: they are the session's."""
    return made_up_library[1]


@pytest.fixture(scope="module")
def search_as_recorded():
    """A study that trades measures, searched as it was when a module's numbers were written: the one-goal
    operator shares and no spread at the start. For modules that count in what such a search found (which point
    is the bend, how many rounds); the shares and the spread have their own tests (`test_spread_rounds`) and the
    benchmark (`benchmarks/search_quality/tradeoff.py`). Use: `pytestmark = pytest.mark.usefixtures(...)`."""
    from evolvekit.harness import compile as compiled

    patch = pytest.MonkeyPatch()
    patch.setattr(compiled, "OPERATORS_TRADED", dict(compiled.OPERATORS))
    patch.setattr(compiled, "SPREAD_COMBINATIONS_TRADED", 0)
    yield
    patch.undo()
