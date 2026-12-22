"""Uniform entry points: python tasks.py test|full|run|check|lint|stats|dist|quality|quality-gate|quality-report.

`test` is the fast loop for local iteration: everything except tests marked
`slow` (driver-level runs and a couple of timing-sensitive ones). `full` runs
every test, unfiltered. `lint` runs ruff's mistake-only rules. `check` is
`lint` and then `full`, and it is what CI calls, so it must never lose
coverage `test` skips. CI splits it in two jobs that together are `check`:
`check fast` (lint, then the tests `test` runs) and `check slow` (the rest).
`check fast1` and `check fast2` are `check fast` in halves, for the slow
Windows runner: the test files dealt out one by one, lint in the first half.

Every test run is two passes: the tests spread over the machine's cores
(pytest-xdist, one file to a worker so a file's shared fixtures are built
once), then the tests marked `serial` one at a time -- they assert wall-clock
bounds, count processes or size a study's rounds from measured time, and a busy
machine would fail them.

`stats` runs the statistical simulations (marker `stats`) at full strength
(EVOLVEKIT_TEST_STRENGTH=full): the gate runs them with fewer repeats. A
scheduled CI workflow runs it weekly.

`run` drives the bin-packing example for a few generations against the `fake`
provider: no network, no keys, a few seconds, and a leaderboard at the end.

`dist` builds the Windows app with PyInstaller (the `dist` extra): the folder
`dist/evolvekit-app/`, its zip `dist/evolvekit-app-<version>-win64.zip`, and the
PyVRP harness's zip beside it (packaging/README.md). It is never part of
`check`.

`quality` measures evolvekit's own code -- how hard its functions are to follow,
how fast and how light its everyday jobs are, how good its search is -- of this
checkout or of the folder given to it, and saves the numbers as one JSON file
(benchmarks/quality). `quality-gate FOLDER` measures this checkout beside the one
in FOLDER and fails when a number is clearly worse: a CI workflow calls it on
every pull request. `quality-report` ranks the weakest spots and shows each
number now, a week ago and at the start: a CI workflow calls it every week.
"""

import importlib.metadata
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXAMPLE = ROOT / "examples" / "binpacking" / "evolvekit.yaml"
RUN_DIR = ROOT / "runs" / "demo"


def _pytest(*extra_args, env=None, empty_ok=False):
    rc = subprocess.call(
        [sys.executable, "-m", "pytest", "-q", *extra_args], cwd=str(ROOT), env=env
    )
    # pytest exit 5 = no tests collected: tolerated before tests exist, and for
    # a pass whose selection is empty (no `serial` test among the chosen ones).
    return 0 if rc == 5 and (empty_ok or not (ROOT / "tests").is_dir()) else rc


def _two_passes(marks=None, env=None, files=()):
    """The tests `marks` selects (all, when None): in parallel, then the
    `serial` ones alone. Both passes run even when the first fails. `files`
    narrows both passes to those test files (all of `tests/`, when empty)."""
    def both(extra):
        return f"({marks}) and {extra}" if marks else extra
    spread = _pytest("-n", "auto", "--dist", "loadfile", "-m", both("not serial"), *files, env=env, empty_ok=True)
    alone = _pytest("-m", both("serial"), *files, env=env, empty_ok=True)
    return spread or alone


HALVES = 2


def test_files(half):
    """The test files of half `half` (1 or 2): every file once, dealt out in
    name order, so the halves together are all of `tests/` and never overlap."""
    files = sorted((ROOT / "tests").glob("test_*.py"))
    return [str(path.relative_to(ROOT)) for path in files[half - 1 :: HALVES]]


def test(half=None):
    return _two_passes("not slow", files=test_files(half) if half else ())


def full():
    return _two_passes()


def stats():
    import os

    return _two_passes("stats", env={**os.environ, "EVOLVEKIT_TEST_STRENGTH": "full"})


def run():
    if RUN_DIR.is_dir():
        # The ledger is append-only, so the demo starts from a clean directory.
        import shutil

        shutil.rmtree(RUN_DIR)
    return subprocess.call(
        [
            sys.executable,
            "-m",
            "evolvekit",
            "run",
            "--config",
            str(EXAMPLE),
            "--run-dir",
            str(RUN_DIR),
        ],
        cwd=str(ROOT),
    )


def lint():
    """Undefined names, unused imports and variables, syntax errors: the rules
    that only ever find mistakes. Style is not checked, on purpose -- adopting a
    formatter is a decision for the whole repository, not for a drive-by."""
    paths = [p for p in ("evolvekit", "tests", "examples", "benchmarks", "harnesses", "tasks.py") if (ROOT / p).exists()]
    return subprocess.call(
        [sys.executable, "-m", "ruff", "check", "--select", "F,E9", *paths], cwd=str(ROOT)
    )


def check(part=None):
    """The CI gate: lint, then every test. The tests run even when lint fails,
    so one push reports both; either failing fails the gate. `fast` is lint and
    the tests `test` runs, `slow` the slow tests: the two parts are the gate."""
    if part == "slow":
        return _two_passes("slow")
    halves = {f"fast{n}": n for n in range(1, HALVES + 1)}
    if part not in (None, "fast", *halves):
        print(f"error: check takes fast, fast1, fast2, slow or nothing, not {part!r}", file=sys.stderr)
        return 2
    # Lint once: with the whole of fast, or with the first half.
    linted = lint() if halves.get(part, 1) == 1 else 0
    tested = full() if part is None else test(halves.get(part))
    return linted or tested


def _pyproject() -> dict:
    with open(ROOT / "pyproject.toml", "rb") as handle:
        return tomllib.load(handle)


def project_version() -> str:
    """`[project].version` of pyproject.toml."""
    return _pyproject()["project"]["version"]


def zip_name(version: str) -> str:
    return f"evolvekit-app-{version}-win64.zip"


def pinned_pyinstaller() -> str | None:
    """The `X.Y.Z` of `pyinstaller==X.Y.Z` in the `dist` extra."""
    for requirement in _pyproject()["project"].get("optional-dependencies", {}).get("dist", []):
        match = re.fullmatch(r"\s*pyinstaller\s*==\s*([0-9][0-9A-Za-z.]*)\s*", requirement, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def _pyinstaller_version() -> str | None:
    try:
        return importlib.metadata.version("pyinstaller")
    except importlib.metadata.PackageNotFoundError:
        return None


def _megabytes(size: int) -> float:
    return size / (1024 * 1024)


def dist():
    """The Windows app: PyInstaller's one-folder build, zipped, and the PyVRP
    harness's zip beside it (it is not bundled)."""
    if sys.platform != "win32":
        print("error: dist builds the Windows app; on macOS and Linux install with  pipx install evolvekit",
              file=sys.stderr)
        return 2
    install = '.venv\\Scripts\\python.exe -m pip install -e ".[dist]"'
    pinned = pinned_pyinstaller()
    if pinned is None:
        print("error: the dist extra has no exact pin for pyinstaller: write pyinstaller==X.Y.Z in pyproject.toml "
              "(packaging/README.md says how to choose it)", file=sys.stderr)
        return 2
    found = _pyinstaller_version()
    if found is None:
        print(f"error: the dist extra is not installed: {install}", file=sys.stderr)
        return 2
    if found != pinned:
        print(f"error: PyInstaller {found} is installed, the dist extra pins {pinned}: {install}", file=sys.stderr)
        return 2
    out = ROOT / "dist"
    folder = out / "evolvekit-app"
    target = out / zip_name(project_version())
    target.unlink(missing_ok=True)  # with the old folder: a failed build leaves no stale zip
    if folder.exists():
        try:
            shutil.rmtree(folder)
        except PermissionError:
            print("error: dist\\evolvekit-app is in use -- an evolvekit-app.exe or evolvekit-cli.exe from it is "
                  "still running; stop it (evolvekit-cli.exe app stop) and build again", file=sys.stderr)
            return 1
    built = subprocess.call(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(out),
         "--workpath", str(ROOT / "build" / "pyinstaller"), str(ROOT / "packaging" / "evolvekit-app.spec")],
        cwd=str(ROOT),
    )
    if built:
        return built
    unpacked = 0
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                unpacked += path.stat().st_size
                archive.write(path, f"evolvekit-app/{path.relative_to(folder).as_posix()}")
    print(f"wrote {target}: {_megabytes(target.stat().st_size):.1f} MB ({_megabytes(unpacked):.0f} MB unpacked)",
          flush=True)  # before the pack's own line
    for old in out.glob("pyvrp-*.zip"):
        old.unlink()
    return subprocess.call(
        [sys.executable, "-m", "evolvekit", "harness", "pack", str(ROOT / "harnesses" / "pyvrp"), "--out", str(out)],
        cwd=str(ROOT),
    )


def _quality(module, args):
    # By path, in the caller's folder: a folder or file it names is its own.
    return subprocess.call([sys.executable, str(ROOT / "benchmarks" / "quality" / module), *args])


def quality(*args):
    return _quality("measure.py", args)


def quality_gate(*args):
    return _quality("gate.py", args)


def quality_report(*args):
    return _quality("report.py", args)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    tasks = {"test": test, "full": full, "run": run, "check": check, "lint": lint, "stats": stats, "dist": dist,
             "quality": quality, "quality-gate": quality_gate, "quality-report": quality_report}
    given = {"check": sys.argv[2:3]}.get(cmd, sys.argv[2:] if cmd.startswith("quality") else [])
    sys.exit(tasks[cmd](*given))
