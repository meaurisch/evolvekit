"""`python tasks.py quality-report`: ranks the weakest spots and shows each number now, a week ago and at the start.

    python tasks.py quality-report                     writes runs/quality-report.md
    python tasks.py quality-report --publish FILE      puts that text in the repository's one report issue (the workflow)

It measures three commits of `master` on this machine, one after another, with this checkout's measuring code: today's,
the last one that is a week old, and the one the measuring started from. Nothing is kept between runs: times from two
machines cannot be compared. No model is used anywhere.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.quality import functions, measure as measuring, words  # noqa: E402
from benchmarks.quality.jobs import JOBS, NO_WINDOW  # noqa: E402
from benchmarks.quality.request import checked_out  # noqa: E402
from benchmarks.search_quality.problems import PROBLEMS  # noqa: E402

START = "0f7357c2d3bf8899172320d55e91c84104168c93"
"""The code the measuring started from."""
SEEDS = 100
"""Studies per search-quality problem: ten times the default, so a small change in the search shows."""
OUT = ROOT / "runs" / "quality-report.md"
MARKER = "<!-- evolvekit-quality-report -->"
TITLE = "Code quality report"
BOT = "github-actions[bot]"
BODY_LIMIT = 65536
"""GitHub takes no longer text in an issue."""
SPOTS = 10
GOALS = ("complexity", "speed", "memory", "results")
NOISE_SPEED = 0.25
"""A time this much longer is a worse number; less is the machine (`docs/reference.md`, "How steady it is")."""
NOISE_MEMORY = 0.05
NOISE_RESULTS = 0.05
"""Percentage points."""
VERSIONS = {"now": "Now", "week": "Week ago", "start": "Start"}

Document = dict[str, Any]
Documents = dict[str, Document]


class ReportError(Exception):
    """Why there is no report, in one line."""


# -- the three versions -----------------------------------------------------------


def _git(repository: Path, *args: str) -> str | None:
    done = subprocess.run(["git", "-C", str(repository), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", creationflags=NO_WINDOW)
    return done.stdout.strip() if done.returncode == 0 else None


def versions(repository: Path, now: datetime, start: str = START) -> dict[str, str]:
    """The commits to measure. `origin/master` where there is one: the checkout itself may be on another branch."""
    master = next((ref for ref in ("origin/master", "master") if _git(repository, "rev-parse", "--verify", "-q", ref)), None)
    fetch = "fetch the whole history first: git fetch --unshallow origin, or git fetch origin master"
    if master is None:
        raise ReportError(f"there is no master here; {fetch}")
    if _git(repository, "rev-parse", "--is-shallow-repository") == "true":
        raise ReportError(f"this clone has only part of the history; {fetch}")
    if _git(repository, "rev-parse", "--verify", "-q", f"{start}^{{commit}}") is None:
        raise ReportError(f"the starting commit {start[:7]} is not here; {fetch}")
    before = (now - timedelta(days=7)).isoformat()
    week = _git(repository, "rev-list", "-1", "--first-parent", f"--before={before}", master)
    return {"now": _git(repository, "rev-parse", master) or "", "week": week or start, "start": start}


def measure_versions(repository: Path, commits: dict[str, str], *, seeds: int, quick: bool = False,
                     say: measuring.Say = lambda _line: None,
                     measure: Callable[..., Document] | None = None) -> Documents:
    """One document (`measure.py`) per version. The same commit is measured once: the same code has the same numbers."""
    measure = measure or measuring.measure
    found: dict[str, Document] = {}
    with tempfile.TemporaryDirectory(prefix="quality-versions-", ignore_cleanup_errors=True) as folder:
        for label, commit in commits.items():
            if commit in found:
                continue
            tree = Path(folder).resolve() / label
            if _git(repository, "worktree", "add", "--detach", str(tree), commit) is None:
                raise ReportError(f"could not check out {commit[:7]}")
            try:
                say(f"== {VERSIONS[label]}: {commit[:7]}")
                found[commit] = measure(tree, seeds=seeds, quick=quick, say=say)
            finally:
                _git(repository, "worktree", "remove", "--force", str(tree))
    return {label: found[commit] for label, commit in commits.items()}


def find_moved(repository: Path, commits: dict[str, str], documents: Documents) -> None:
    """Put in today's document which functions are last week's under another name: `complexity.moved`, `{now: then}`. They
    did not get harder by moving."""
    now, week = (_get(documents[label], "complexity", "scores") for label in ("now", "week"))
    if not now or not week or commits["now"] == commits["week"]:
        return
    try:
        with checked_out(repository, commits["now"]) as code, checked_out(repository, commits["week"]) as base:
            documents["now"]["complexity"]["moved"] = functions.found_back(week, now, base, code)
    except subprocess.CalledProcessError as exc:
        raise ReportError(f"could not check out the versions again: {exc.stderr.strip()}") from None


# -- the weakest spots ------------------------------------------------------------


@dataclass(frozen=True)
class Spot:
    goal: str
    name: str
    """The function, job or problem."""
    where: str
    why: str


def _get(document: Document, *path: str) -> Any:
    for key in path:
        document = (document or {}).get(key)
    return document


def _job_name(job: str) -> str:
    return JOBS[job].says if job in JOBS else job


def _function(document: Document, name: str) -> str:
    file, _, function = name.partition("::")
    return f"`{function}` in `{file}`, line {_get(document, 'complexity', 'scores')[name]['line']}"


def _job(job: str, document: Document, goal: str) -> str:
    says = _get(document, goal, job, "says") or job
    return f"job `{job}` ({says}); how it runs is in `benchmarks/quality/jobs.py`"


def _problem(name: str) -> str:
    says = PROBLEMS[name].says if name in PROBLEMS else name
    return f"search problem `{name}`: {says} (`benchmarks/search_quality/problems.py`)"


def _ordinal(n: int) -> str:
    return "" if n == 0 else {1: "2nd ", 2: "3rd "}.get(n, f"{n + 1}th ")


def _worse(documents: Documents) -> list[Spot]:
    """What got clearly worse since a week ago, by how many times the noise it is."""
    now, week = documents["now"], documents["week"]
    found: list[tuple[float, Spot]] = []
    scores = _get(now, "complexity", "scores") or {}
    before, moved = _get(week, "complexity", "scores"), _get(now, "complexity", "moved") or {}
    if before:
        for name, f in scores.items():
            was = before.get(moved.get(name, name), {}).get("score")
            if f["score"] > f.get("hard_above", 25) and (was is None or f["score"] > was):
                said = f"new; score {f['score']}" if was is None else f"score {was} → {f['score']}"
                found.append(((f["score"] - max(was or 0, 25)) / 25, Spot(
                    "complexity", name, _function(now, name), f"Got harder since a week ago: {said}.")))
    for goal, key, noise, say in (("speed", "median", NOISE_SPEED, words.seconds),
                                  ("memory", "peak", NOISE_MEMORY, words.megabytes)):
        for job, entry in (now.get(goal) or {}).items():
            was = _get(week, goal, job, key)
            if was and entry[key] > was * (1 + noise):
                change = entry[key] / was - 1
                found.append((change / noise, Spot(goal, job, _job(job, now, goal),
                                                   f"Got worse since a week ago: {say(was)} → {say(entry[key])} (+{change:.0%}).")))
    for name, entry in (_get(now, "results", "problems") or {}).items():
        was = _get(week, "results", "problems", name, "short_of_best")
        if was is not None and entry["short_of_best"] > was + NOISE_RESULTS:
            change = entry["short_of_best"] - was
            found.append((change / NOISE_RESULTS, Spot(
                "results", name, _problem(name),
                f"Got worse since a week ago: {was:.2f} → {entry['short_of_best']:.2f} points short of the best answer.")))
    return [spot for _, spot in sorted(found, key=lambda pair: (-pair[0], pair[1].goal, pair[1].name))]


def _standing(now: Document) -> dict[str, list[Spot]]:
    """Each goal's weak spots as they are today, the worst first."""
    scores = _get(now, "complexity", "scores") or {}
    above = _get(now, "complexity", "hard_above") or 25
    hard = sorted((n for n, f in scores.items() if f["score"] > above), key=lambda n: (-scores[n]["score"], n))
    found = {"complexity": [Spot("complexity", name, _function(now, name), (
        f"The {_ordinal(i)}hardest of {len(hard)} functions above {above}: score {scores[name]['score']}."))
        for i, name in enumerate(hard)]}
    for goal, key, say, most in (("speed", "median", words.seconds, "slowest"),
                                 ("memory", "peak", words.megabytes, "heaviest")):
        entries = now.get(goal) or {}
        order = sorted(entries, key=lambda job: (-entries[job][key], job))
        found[goal] = [Spot(goal, job, _job(job, now, goal),
                            f"The {_ordinal(i)}{most} of {len(order)} jobs: {say(entries[job][key])}.")
                       for i, job in enumerate(order)]
    problems = {n: p for n, p in (_get(now, "results", "problems") or {}).items()
                if p["best_gain"] > 0 and p["short_of_best"] > 0.01}
    share = {n: p["short_of_best"] / p["best_gain"] for n, p in problems.items()}
    found["results"] = [Spot("results", name, _problem(name), (
        f"Ends {problems[name]['short_of_best']:.2f} points short of the best answer: {share[name]:.0%} of the "
        f"{problems[name]['best_gain']:.2f} there are to gain."))
        for name in sorted(share, key=lambda n: (-share[n], n))]
    return found


def spots(documents: Documents, *, turn: int, limit: int = SPOTS) -> list[Spot]:
    """The ranking. First what got clearly worse since a week ago. Then the goals take turns, each giving its worst
    spot, then its second worst, and so on; `turn` says which goal goes first."""
    ranked = _worse(documents)
    taken = {(s.goal, s.name) for s in ranked}
    standing = _standing(documents["now"])
    order = [GOALS[(turn + i) % len(GOALS)] for i in range(len(GOALS))]
    for depth in range(max((len(s) for s in standing.values()), default=0)):
        ranked += [standing[goal][depth] for goal in order
                   if depth < len(standing[goal]) and (goal, standing[goal][depth].name) not in taken]
    return ranked[:limit]


def turn_of(made_at: datetime) -> int:
    """The goal that leads changes every week, so a spot nothing can be done about does not stay on top."""
    return made_at.isocalendar().week % len(GOALS)


# -- the words --------------------------------------------------------------------


def _cell(documents: Documents, label: str, failed: str, path: tuple[str, ...], say: Callable[[Any], str]) -> str:
    document = documents[label]
    value = _get(document, *path)
    if value is not None:
        return say(value)
    return "cannot run" if failed in document["failed"] else "—"


def _table(documents: Documents, first: str, rows: list[tuple[str, str, tuple[str, ...], Callable[[Any], str]]]) -> list[str]:
    """Rows of `(what, its key in "failed", path in a document, how to say it)`."""
    lines = [f"| {first} | {' | '.join(VERSIONS.values())} |", "|---|---|---|---|"]
    lines += [f"| {what} | " + " | ".join(_cell(documents, v, failed, path, say) for v in VERSIONS) + " |"
              for what, failed, path, say in rows]
    return lines


def _keys(documents: Documents, *path: str) -> list[str]:
    """The names found in any version, today's order first."""
    found: dict[str, None] = {}
    for document in documents.values():
        found.update(dict.fromkeys(_get(document, *path) or {}))
    return list(found)


def _numbers(documents: Documents) -> list[str]:
    lines = ["## Easier to understand", "", "How hard functions are to follow. Lower is better.", ""]
    lines += _table(documents, "Number", [
        (f"Functions above {_get(documents['now'], 'complexity', 'hard_above') or 25}", "complexity", ("complexity", "hard"), str),
        ("Hardest function's score", "complexity", ("complexity", "worst"), str),
        ("All functions", "complexity", ("complexity", "functions"), str)])
    for goal, title, explains, key, say in (
            ("speed", "Faster", "How long each job takes. Lower is better.", "median", words.seconds),
            ("memory", "Lighter", "The most memory each job uses. Lower is better.", "peak", words.megabytes)):
        jobs = _keys(documents, goal)
        jobs += [n.removeprefix(f"{goal}.") for d in documents.values() for n in d["failed"]
                 if n.startswith(f"{goal}.") and n.removeprefix(f"{goal}.") not in jobs]
        lines += ["", f"## {title}", "", explains, ""]
        lines += _table(documents, "Job", [(_job_name(job), f"{goal}.{job}", (goal, job, key), say)
                                           for job in dict.fromkeys(jobs)])
    problems = _keys(documents, "results", "problems")
    lines += ["", "## Better results", "", "Points short of the best known answer. 0 is best.", ""]
    lines += _table(documents, "Problem", [
        ("All problems", "results", ("results", "short_of_best"), lambda v: f"{v:.3f}"),
        *((name, f"results.{name}", ("results", "problems", name, "short_of_best"), lambda v: f"{v:.3f}")
          for name in problems)])
    return lines


def render(documents: Documents, commits: dict[str, str], *, made_at: datetime, seeds: int) -> str:
    """The report as Markdown, for a phone: short lines and tables of four columns."""
    lines = [MARKER, f"Made: {made_at:%Y-%m-%d %H:%M} UTC", ""]
    for label, says in VERSIONS.items():
        same = next((VERSIONS[other] for other in VERSIONS if other != label and commits[other] == commits[label]), None)
        lines.append(f"- {says}: `{commits[label][:7]}`" + (f" (same code as {same}, measured once)" if same else ""))
    broken = len(documents["now"]["failed"])
    if broken:
        lines += ["", f"**Warning: {broken} measurements of today's code failed. See \"Not measured\".**"]
    lines += ["", "## Weakest spots", "", "What got worse this week comes first. Then the four goals take turns.", ""]
    ranked = spots(documents, turn=turn_of(made_at))
    for number, spot in enumerate(ranked, 1):
        goal = {"complexity": "Easier to understand", "speed": "Faster", "memory": "Lighter",
                "results": "Better results"}[spot.goal]
        lines += [f"{number}. **{goal}.** {spot.where}.", f"   {spot.why}"]
    if not ranked:
        lines.append("Nothing to rank.")
    lines += ["", *_numbers(documents)]
    failed = [f"- {VERSIONS[label]}, `{name}`: {why}" for label, d in documents.items() for name, why in d["failed"].items()]
    if failed:
        lines += ["", "## Not measured", "", *failed]
    lines += ["", "## How to read this", "",
              "- All versions were measured in this one run, on one machine, by today's measuring code.",
              f"- Small differences in time are noise. A time counts as worse from +{NOISE_SPEED:.0%}, memory from "
              f"+{NOISE_MEMORY:.0%}.",
              f"- Search quality uses {seeds} studies per problem.",
              "- More: \"The quality of evolvekit's own code\" in `docs/reference.md`."]
    return "\n".join(lines) + "\n"


# -- the issue --------------------------------------------------------------------


Api = Callable[..., Any]


def github(token: str, base: str = "https://api.github.com") -> Api:
    def call(method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        request = urllib.request.Request(
            f"{base}/{path}", method=method, data=None if payload is None else json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                     "User-Agent": "evolvekit-quality-report", "X-GitHub-Api-Version": "2022-11-28"})
        with urllib.request.urlopen(request, timeout=60) as answer:
            return json.load(answer)

    return call


def _issue(api: Api, repository: str) -> int | None:
    """The number of the report's issue: opened by GitHub's own bot, with our marker. Anyone may write an issue with
    the marker in a public repository, so the marker alone says nothing."""
    page = 1
    while True:
        found = api("GET", f"repos/{repository}/issues?creator=github-actions%5Bbot%5D&state=all&per_page=100&page={page}")
        for issue in sorted(found, key=lambda i: i["number"]):
            if issue["user"]["login"] == BOT and "pull_request" not in issue and (issue.get("body") or "").startswith(MARKER):
                return issue["number"]
        if len(found) < 100:
            return None
        page += 1


def publish(api: Api, repository: str, body: str) -> int:
    """Put the report in the one issue, opening it the first time. No comments, never a second issue."""
    if not body.startswith(MARKER):
        raise ReportError("this file is not a quality report: it does not start with the report's marker")
    if len(body) > BODY_LIMIT:
        body = body[:BODY_LIMIT - 40] + "\n\n(cut: too long for an issue)\n"
    number = _issue(api, repository)
    if number is None:
        return api("POST", f"repos/{repository}/issues", {"title": TITLE, "body": body})["number"]
    api("PATCH", f"repos/{repository}/issues/{number}", {"body": body, "state": "open"})
    return number


# -- the command ------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tasks.py quality-report", description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT, help="the Markdown file to write (default: runs/quality-report.md)")
    parser.add_argument("--seeds", type=int, default=SEEDS, help=f"studies per search-quality problem (default {SEEDS})")
    parser.add_argument("--quick", action="store_true", help="every job once, to see that it works; not for comparing")
    parser.add_argument("--publish", type=Path, metavar="FILE",
                        help="measure nothing: put FILE in the report issue of $GITHUB_REPOSITORY, with $GITHUB_TOKEN")
    args = parser.parse_args(argv)
    if args.seeds < 1:
        parser.error("--seeds must be at least 1")
    say = lambda line: print(line, file=sys.stderr, flush=True)  # noqa: E731
    try:
        if args.publish:
            token, repository = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
            if not token or not repository:
                raise ReportError("--publish needs GITHUB_TOKEN and GITHUB_REPOSITORY")
            print(f"issue #{publish(github(token), repository, args.publish.read_text(encoding='utf-8'))}")
            return 0
        made_at = datetime.now(timezone.utc)
        commits = versions(ROOT, made_at)
        seeds = 1 if args.quick else args.seeds
        documents = measure_versions(ROOT, commits, seeds=seeds, quick=args.quick, say=say)
        find_moved(ROOT, commits, documents)
        text = render(documents, commits, made_at=made_at, seeds=seeds)
    except ReportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    print(f"wrote {args.out}")
    now = documents["now"]
    if not any(now.get(goal) for goal in GOALS):
        print("error: nothing of today's code could be measured", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
