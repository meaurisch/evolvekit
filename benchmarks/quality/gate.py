"""Refuses a version of evolvekit that is clearly slower, heavier, harder to follow or worse at searching than another one.

    python tasks.py quality-gate                    this checkout against the code it would be merged into (origin/master)
    python tasks.py quality-gate ../older           ... against the evolvekit in that folder
    python tasks.py quality-gate ../before --event event.json    a pull request: the text in GitHub's event file counts too

Both are measured here and now, with this checkout's measuring code. `docs/reference.md`, "The gate", says what counts as
worse. Exit code 0: it may pass; 1: refused; 2: nothing was compared.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.quality import judge, pair, request  # noqa: E402
from benchmarks.quality.judge import BROKEN, FINE, UNCOMPARED, WORSE, Number  # noqa: E402
from benchmarks.quality.request import LINE, WEEKLY_FIX, WHY, Reasons, Request, plain  # noqa: E402

TARGET = "origin/master"


@dataclass
class Answer:
    """What the gate says, and why."""

    numbers: list[Number]
    reasons: Reasons
    forbidden: list[str] = field(default_factory=list)
    """What this weekly fix did and may not."""
    same: bool = False
    """There was nothing to measure: `evolvekit/` is the same in both."""
    retried: list[str] = field(default_factory=list)
    """What failed at first and worked at the second try."""

    def of(self, verdict: str) -> list[Number]:
        return [number for number in self.numbers if number.verdict == verdict]

    @property
    def unexplained(self) -> list[Number]:
        return [number for number in self.of(WORSE) if number.name not in self.reasons.given]

    @property
    def refused(self) -> bool:
        return bool(self.unexplained or self.of(BROKEN) or self.forbidden)


def decide(numbers: list[Number], asked: Request, changes: list[tuple[str, str]], same: bool = False) -> Answer:
    worse, broken = ([number.name for number in numbers if number.verdict == verdict] for verdict in (WORSE, BROKEN))
    given = request.reasons(asked.text, worse, broken)
    answer = Answer(numbers, given, same=same)
    if asked.weekly_fix:
        answer.forbidden = request.not_for_a_weekly_fix(changes)
        if given.lines:
            answer.forbidden.append(f"its text has a line \"{LINE}\": it may never make a number worse")
        answer.forbidden += [f"{number.name}: not compared ({plain(number.why)}), and it has to prove every number"
                             for number in answer.of(UNCOMPARED)]
        answer.reasons = Reasons()
    return answer


# -- in words -----------------------------------------------------------------------


def _headline(answer: Answer) -> str:
    if answer.refused:
        worse, broken = len(answer.unexplained), len(answer.of(BROKEN))
        why = [f"{worse} {'number is' if worse == 1 else 'numbers are'} clearly worse"] if worse else []
        why += [f"{broken} {'job' if broken == 1 else 'jobs'} can no longer be measured"] if broken else []
        why += ["a weekly fix may not do this"] if answer.forbidden else []
        return f"REFUSED: {'; '.join(why)}."
    if answer.same:
        return "PASSED: evolvekit/ is the same in both versions, so there was nothing to measure."
    explained = len(answer.reasons.given)
    if explained:
        return f"PASSED with a written reason: {explained} {'number is' if explained == 1 else 'numbers are'} worse on purpose."
    return "PASSED: no number is clearly worse."


def _parts(answer: Answer) -> list[tuple[str, list[str]]]:
    """What there is to say besides the headline: titles with lines."""
    def worse(number: Number) -> str:
        return f"{number.name}: {number.before} -> {number.after}, {number.change} ({number.why}). {number.says}"

    explained = [number for number in answer.of(WORSE) if number.name in answer.reasons.given]
    return [part for part in (
        ("Clearly worse", [worse(number) for number in answer.unexplained]),
        ("Can no longer be measured", [f"{number.name}: {plain(number.why)}. {number.says}" for number in answer.of(BROKEN)]),
        ("Not for a weekly fix", answer.forbidden),
        ("Worse on purpose, with the reason from the pull request's text",
         [f"{worse(number)}. Reason: {answer.reasons.given[number.name]}" for number in explained]),
        ("Not compared, so nothing is known about it",
         [f"{number.name}: {plain(number.why)}. {number.says}" for number in answer.of(UNCOMPARED)]),
        ("Failed at first, worked at the second try", answer.retried),
        ("Lines in the pull request's text that do not count", answer.reasons.ignored),
        ("What to do", _advice(answer)),
    ) if part[1]]


def _advice(answer: Answer) -> list[str]:
    found = []
    if answer.of(BROKEN):
        found.append("Make the job work again: it works in the version this is compared with. When evolvekit is now called in "
                     "another way, change the job in benchmarks/quality/jobs.py in this same pull request.")
    if answer.unexplained and not answer.forbidden:
        found.append("Make the number good again. If it has to be worse, say why in the pull request's text, one line for each "
                     "number, like the line below with the reason filled in and an empty line above it. Saving the text runs this check again.")
        found += [f"{LINE} {number.name}: {WHY}" for number in answer.unexplained]
    if answer.forbidden:
        found.append(f"A branch that starts with {WEEKLY_FIX} is a weekly fix. Take these changes out, or open a pull request "
                     "from another branch.")
    return found


def text(answer: Answer) -> str:
    lines = [_headline(answer)]
    for title, found in _parts(answer):
        lines += ["", title, *(f"  {line}" for line in found)]
    rows = [(n.name, n.before, n.after, n.change, n.verdict) for n in answer.numbers if n.before]
    if rows:
        wide = [max(len(row[column]) for row in rows) for column in range(5)]
        lines += ["", "Every number (before, after)"]
        lines += ["  " + "  ".join(f"{cell:<{w}}" for cell, w in zip(row, wide)).rstrip() for row in rows]
    return "\n".join(lines)


def _code(cell: str) -> str:
    """Text that shows as it is on GitHub's page, whatever is in it."""
    return "`" + cell.replace("`", "'").replace("|", "¦") + "`"


def page(answer: Answer) -> str:
    """The same for the job's summary page."""
    lines = [f"## Quality gate\n\n**{_headline(answer)}**"]
    for title, found in _parts(answer):
        lines += ["", f"### {title}", "", *(f"- {_code(line)}" for line in found)]
    if answer.numbers and not answer.same:
        lines += ["", "### Every number", "", "| Number | Before | After | Change | |", "|---|---|---|---|---|"]
        lines += [f"| {_code(n.name)} | {n.before} | {n.after} | {n.change} | {n.verdict if n.verdict == FINE else f'**{n.verdict}**'} |"
                  for n in answer.numbers]
    return "\n".join(lines) + "\n"


# -- the command --------------------------------------------------------------------


def same_code(base: Path, code: Path) -> bool:
    def files(folder: Path) -> dict[str, bytes]:
        return {path.relative_to(folder).as_posix(): path.read_bytes() for path in (folder / "evolvekit").rglob("*")
                if path.is_file() and "__pycache__" not in path.parts}

    return files(base) == files(code)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tasks.py quality-gate", description=__doc__.splitlines()[0])
    parser.add_argument("base", nargs="?", default=TARGET,
                        help=f"what to compare this checkout with: a folder with another one, or a branch or commit it would be "
                             f"merged into (default: {TARGET}); of a branch, the commit where this one left it")
    parser.add_argument("--event", type=Path, help="GitHub's event file of the pull request: its text and its branch count")
    parser.add_argument("--summary", type=Path, help="add the answer to this file, as Markdown")
    parser.add_argument("--out", type=Path, help="save all that was measured in this JSON file: {before, after}")
    parser.add_argument("--always", action="store_true", help="measure also when evolvekit/ is the same in both")
    args = parser.parse_args(argv)
    folder = Path(args.base)
    try:
        with contextlib.nullcontext(folder) if folder.is_dir() else request.checked_out(
                ROOT, request.left(ROOT, args.base)) as base:
            return compare(base, args)
    except subprocess.CalledProcessError as exc:
        print(f"error: {args.base} is no folder, and git cannot use it: {plain(exc.stderr)}", file=sys.stderr)
        return 2


def compare(base: Path, args: argparse.Namespace) -> int:
    if not (base / "evolvekit" / "__init__.py").is_file():
        print(f"error: {base} is not a checkout of evolvekit: it has no evolvekit/__init__.py", file=sys.stderr)
        return 2
    try:
        asked = request.of_event(args.event) if args.event else request.of_checkout(ROOT)
        changes = request.changed_files(base, ROOT) if asked.weekly_fix else []
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"error: the pull request could not be read: {type(exc).__name__}: {plain(str(exc))}", file=sys.stderr)
        return 2
    numbers, retried, same = [], [], not args.always and same_code(base, ROOT)
    if not same:
        before, after = pair.measure_both(base, ROOT, say=lambda line: print(plain(line), file=sys.stderr, flush=True))
        numbers = judge.judge(before, after, base, ROOT)
        retried = [f"{name}, in the {which} version: {plain(why)}" for which, found in (("older", before), ("new", after))
                   for name, why in found["retried"].items()]
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps({"before": before, "after": after}) + "\n", encoding="utf-8", newline="\n")
    answer = decide(numbers, asked, changes, same)
    answer.retried = retried
    print(text(answer))
    if args.summary:
        with open(args.summary, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(page(answer))
    return 1 if answer.refused else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Windows writes to a pipe in the system's code page
        stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
