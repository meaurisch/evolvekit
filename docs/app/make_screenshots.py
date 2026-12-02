"""The pictures of the app that README.md and docs/app.md show (`SHOTS`).

    python docs/app/make_screenshots.py
    python docs/app/make_screenshots.py --only combinations --only the-run
    python docs/app/make_screenshots.py --home LIBRARY --study SLUG [--compare SLUG] [--running SLUG] --out FOLDER

Without `--home` the pictures are of made-up studies: the script writes them with `tests/made_up_studies.py` into a
temporary folder (`LIBRARIES`; a minute or two), the running ones kept alive by a child process each, and ends those and
removes the folder when it is done, also when a picture fails. With `--home` they are of a person's own library, with a
finished study SLUG, optionally a second finished one (Compare, and what *keep* looks like) and one that runs right now;
the pictures of states it names no study for are left out. Such pictures show what the studies say: look before you
commit them. The app is served on a free port inside this process, and a Chromium browser (Edge or Chrome) in headless
mode takes each picture, with a profile of its own and without motion. A picture of a page that was not whole yet (`whole`:
it loads, it could not be read, its documents have not arrived, Pepper's bubble is open) is taken again, three times at
most; until one is, the picture that is there stays. A browser that gives no picture is ended, with all it started.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Iterator, NamedTuple

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "tests")]

from evolvekit.app.server import TOKEN_HEADER, AppServer  # noqa: E402
from evolvekit.evaluate.process import _spawn  # noqa: E402
from made_up_studies import Library  # noqa: E402

BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/chromium", "/usr/bin/google-chrome",
)
DESKTOP, PHONE = 1280, 500
"""PHONE is the narrowest window a headless Edge or Chrome lays out at (about 490
px): given less, it lays the page out that wide anyway and crops the picture.
The page itself is checked down to 360 px in a browser that emulates a phone."""
ENDS_S, WRITTEN_S = 120.0, 60.0
"""How long the browser may take to end, and how long after that its picture to be there."""


class Shot(NamedTuple):
    """One picture per theme, `<name>-<theme>.png`. In `route`, `{use}`, `{keep}`, … is the study of that state, and
    `{best}` the number of the best combination of `use`. `library` is the one of `LIBRARIES` that has it."""

    name: str
    route: str
    window: tuple[int, int] = (DESKTOP, 900)
    themes: tuple[str, ...] = ("light",)
    library: int = 0

    @property
    def finished(self) -> bool:
        """Of a study that has its answer."""
        return bool(re.match(r"#/study/\{(use|keep|big)\}", self.route))


LIBRARIES = (("running", "use", "keep"), ("big", "silent", "gone"))
"""The states that are made up: a library of what Home, Set up and Compare show, and one of the rest."""

# The windows end where a card does, with Pepper beside the words where there is room.
SHOTS = (
    Shot("home", "#/", (DESKTOP, 920)),
    Shot("start", "#/start"),
    Shot("setup", "#/setup/{use}", (DESKTOP, 940)),
    Shot("compare", "#/compare?a={use}&b={keep}", (DESKTOP, 1400)),
    Shot("overview-running", "#/study/{running}", (DESKTOP, 1140), ("light", "dark")),
    Shot("overview-use", "#/study/{use}", (DESKTOP, 1202), ("light", "dark")),
    Shot("overview-keep", "#/study/{keep}", (DESKTOP, 1340), ("dark",)),
    Shot("combinations", "#/study/{use}?view=combinations", (DESKTOP, 1120)),
    Shot("combination", "#/study/{use}?view=combinations&n={best}", (DESKTOP, 1000)),
    Shot("the-run", "#/study/{use}?view=run", (DESKTOP, 1690)),
    Shot("phone-running", "#/study/{running}", (PHONE, 1640), ("dark",)),
    Shot("phone-use", "#/study/{use}", (PHONE, 1925)),
    Shot("phone-use", "#/study/{use}", (PHONE, 980), ("dark",)),
    Shot("phone-combinations", "#/study/{use}?view=combinations", (PHONE, 1300)),
    Shot("combinations-big", "#/study/{big}?view=combinations", (DESKTOP, 1120), ("dark",), library=1),
    Shot("silent", "#/study/{silent}", (DESKTOP, 576), library=1),
    Shot("gone", "#/study/{gone}", (DESKTOP, 622), library=1),
)


def taken(studies: dict[str, str | None]) -> list[Shot]:
    """The pictures of a person's library: those whose studies were named."""
    known = {state: slug for state, slug in studies.items() if slug}
    out = []
    for shot in SHOTS:
        with contextlib.suppress(KeyError):
            shot.route.format(best=0, **known)
            out.append(shot)
    return out


def best_of(server: AppServer, study: str) -> int:
    """The number of the study's best combination, as its table has it; 0, the starting point, where there is none."""
    request = urllib.request.Request(f"{server.url}api/studies/{study}/combinations", headers={TOKEN_HEADER: server.token})
    with urllib.request.urlopen(request, timeout=60) as answer:
        rows = json.load(answer)["rows"]
    return next((row["n"] for row in rows if row["best"]), 0)


def _settled(path: Path, ready, timeout: float = 60.0) -> bool:
    """Wait until `ready()` holds and `path` stops changing, or the timeout."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        if ready():
            now = path.stat().st_size if path.is_file() else None
            if now == last:
                return True
            last = now
        time.sleep(0.5)
    return False


def whole(dom: str, *, finished: bool = False) -> str:
    """What the page that was photographed lacks, by its markup; empty when it is whole. `finished`: of a study that has
    its answer."""
    main = re.search(r'<main id="main"[^>]*>', dom)
    if not main or 'id="page-title"' not in dom:
        return "it was not drawn"
    if "aria-busy" in main[0] or 'class="loading"' in dom:
        return "it was still loading"
    if "Something went wrong" in dom or "could not be read" in dom:
        return "it could not be read"
    if "No tries to show" in dom or "No combinations to show" in dom:
        return "its documents had not arrived"
    if finished and "No answer yet" in dom:
        return "its answer had not arrived"
    return "Pepper's bubble was open" if 'class="pep-bubble"' in dom else ""


def take(browser: str, url: str, window: tuple[int, int], target: Path, *, finished: bool = False) -> None:
    """The page at `url`, whole, as a picture. The one at `target` is replaced by a whole one only."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".taking-", dir=target.parent, ignore_cleanup_errors=True) as folder:
        picture = Path(folder).resolve() / target.name
        for _ in range(3):
            lacks = whole(_take(browser, url, window, picture), finished=finished)
            if not lacks:
                picture.replace(target)
                return
            print(f"{target.name}: {lacks}, again", flush=True)
    sys.exit(f"{target.name}: {lacks}")


def _command(browser: str, url: str, window: tuple[int, int], target: Path, profile: Path) -> list[str]:
    return [
        browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--disable-extensions",
        "--force-prefers-reduced-motion", "--force-device-scale-factor=1", f"--user-data-dir={profile}",
        f"--window-size={window[0]},{window[1]}", "--virtual-time-budget=15000", "--dump-dom", f"--screenshot={target}", url,
    ]


def _take(browser: str, url: str, window: tuple[int, int], target: Path) -> str:
    """The page at `url` as a picture; its markup as it was then."""
    target.unlink(missing_ok=True)
    # A profile of its own each time: a browser that finds its profile in use
    # hands the page to that instance. And Edge's launcher returns at once, the
    # picture a few seconds later: wait for the file, then for the browser to
    # let go of the profile. What it says goes to files, so that nothing waits
    # on a pipe, and all it started ends with it (`process._spawn`).
    folder = Path(tempfile.mkdtemp(prefix="evk-shot-"))
    profile, said, wrong = folder / "profile", folder / "said", folder / "wrong"
    profile.mkdir()
    try:
        with said.open("wb") as out, wrong.open("wb") as err:
            tree = _spawn(_command(browser, url, window, target, profile), stdin=subprocess.DEVNULL, stdout=out, stderr=err)
        try:
            _ended(tree, ENDS_S)
            if not _settled(target, lambda: target.is_file() and target.stat().st_size > 0, WRITTEN_S):
                words = wrong.read_text(encoding="utf-8", errors="replace") or said.read_text(encoding="utf-8", errors="replace")
                sys.exit(f"{target.name} was not written: {words.strip()[-300:]}")
            _settled(profile, lambda: not (profile / "lockfile").exists())
            return said.read_text(encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            sys.exit(f"{target.name}: the browser did not end in {ENDS_S:.0f} s")
        finally:
            tree.watch()
            tree.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                tree.proc.wait(timeout=10)
            tree.close()
    finally:
        _remove(folder)


def _ended(tree, timeout: float) -> None:
    """Wait for the process that was started, following what it starts; `subprocess.TimeoutExpired` when it does not end."""
    until = time.monotonic() + timeout
    while True:
        try:
            tree.proc.wait(timeout=max(0.0, min(until - time.monotonic(), tree.watch_interval())))
            return
        except subprocess.TimeoutExpired:
            if time.monotonic() >= until:
                raise
            tree.watch()


def _remove(folder: Path) -> None:
    """Remove it, as soon as what was ended has let go of its files."""
    for _ in range(40):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.25)


@contextlib.contextmanager
def made_up(states: tuple[str, ...]) -> Iterator[Path]:
    """A library of these made-up studies. Its running ones go on slowly, so that every picture is of nearly the state
    they were written in, and end with it. Where one does not, the library is left, with the `stop` file that ends it."""
    folder = Path(tempfile.mkdtemp(prefix="evk-pictures-"))
    left = False
    try:
        library = Library(folder / "home", pace_s=45, minutes=60)
        try:
            library.write(list(states))
            yield folder / "home"
        finally:
            left = True
            library.close()
            left = False
    finally:
        if not left:
            shutil.rmtree(folder, ignore_errors=True)


def photograph(home: Path, shots: list[Shot], studies: dict[str, str], browser: str, out: Path) -> None:
    """Take these pictures of the library `home`; `studies` is the study of each state."""
    server = AppServer(home, port=0)
    server.start()
    try:
        best = best_of(server, studies["use"]) if any("{best}" in shot.route for shot in shots) else 0
        for shot in shots:
            for theme in shot.themes:
                target = out / f"{shot.name}-{theme}.png"
                route = shot.route.format(best=best, **studies)
                take(browser, f"{server.url}?theme={theme}&token={server.token}{route}", shot.window, target, finished=shot.finished)
                print(target.name, flush=True)
    finally:
        server.stop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--home", type=Path, help="a person's own library, in place of the made-up studies")
    parser.add_argument("--study", help="with --home: a finished study in the library")
    parser.add_argument("--running", help="with --home: a study that is running now")
    parser.add_argument("--compare", help="with --home: a second finished study, for Compare")
    parser.add_argument("--only", action="append", choices=sorted({shot.name for shot in SHOTS}), help="only this picture (again for more)")
    parser.add_argument("--out", type=Path, default=HERE)
    parser.add_argument("--browser", default=next((b for b in BROWSERS if Path(b).exists()), None))
    args = parser.parse_args(argv)
    named = {"use": args.study, "running": args.running, "keep": args.compare}
    if not args.home and any(named.values()):
        parser.error("--study, --running and --compare are of a person's own library: they need --home")
    if args.home and not args.study:
        parser.error("--home needs --study")
    shots = [shot for shot in taken(named) if not args.only or shot.name in args.only]
    if args.home and not shots:
        parser.error(f"no study is named for {', '.join(args.only)}: nothing to take")
    if not args.browser:
        sys.exit("no Chromium browser found: give --browser PATH")
    if args.home:
        photograph(args.home, shots, {state: slug for state, slug in named.items() if slug}, args.browser, args.out)
        return 0
    for number, states in enumerate(LIBRARIES):
        shots = [shot for shot in SHOTS if shot.library == number and (not args.only or shot.name in args.only)]
        if shots:
            with made_up(states) as home:
                photograph(home, shots, {state: state for state in states}, args.browser, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
