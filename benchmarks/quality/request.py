"""What the gate reads of a pull request besides its code: the written reasons in its text, and what a weekly fix may not do.

The text and the branch name are written by strangers too. They come in as data, out of the file GitHub makes of the event,
and go out through `plain`.
"""

from __future__ import annotations

import contextlib
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from benchmarks.quality.jobs import NO_WINDOW

LINE = "Worse on purpose:"
HIDDEN = "\0"
WHY = "<why>"
"""What the example in the message has in the place of the reason."""
WEEKLY_FIX = "claude/weekly-fix"
FOR_A_FIX = re.compile(r"evolvekit/.+|docs/(?!weekly-fix\.md$).+|README\.md")
"""The files a weekly fix may change, besides new test files: `NEW_TEST`."""
NEW_TEST = re.compile(r"tests/test_[^/]*\.py")

_ATTRIBUTES = r"""(?:"[^"]*(?:"|\Z)|'[^']*(?:'|\Z)|[^'">])*"""
UNSEEN = re.compile(
    r"<!--.*?(?:-->|\Z)|<\?.*?(?:\?>|\Z)|<!\[CDATA\[.*?(?:\]\]>|\Z)|<![a-z].*?(?:>|\Z)"
    r"|<(details|script|style|template|title)\b.*?(?:</\1\s*>|\Z)"
    rf"|^[ ]{{0,3}}</?[a-z]{_ATTRIBUTES}(?:>|\Z)|</?[a-z]{_ATTRIBUTES}>", re.DOTALL | re.IGNORECASE | re.MULTILINE)
"""What a page does not show of a pull request's text, or only after a click: HTML comments, tags and the like."""


@dataclass(frozen=True)
class Request:
    text: str = ""
    branch: str = ""

    @property
    def weekly_fix(self) -> bool:
        return self.branch.startswith(WEEKLY_FIX)


def of_event(path: Path) -> Request:
    """The pull request of GitHub's event file."""
    pull = json.loads(path.read_text(encoding="utf-8"))["pull_request"]
    return Request(pull.get("body") or "", pull["head"]["ref"])


def of_checkout(code: Path) -> Request:
    """The pull request this checkout would make: no text yet, and its branch."""
    try:
        return Request(branch=git(code, "branch", "--show-current").strip())
    except (OSError, subprocess.SubprocessError):
        return Request()  # not a git checkout


def plain(text: str, most: int = 400) -> str:
    """Somebody else's text as one harmless line: no line breaks, no commands for GitHub's log, not endless."""
    line = "".join(sign if sign.isprintable() else " " for sign in " ".join(text.split()))
    line = line.replace("##[", "[").lstrip(": ")  # `::error` at the start of a line is a command too
    return line if len(line) <= most else line[: most - 1] + "…"


@dataclass
class Reasons:
    given: dict[str, str] = field(default_factory=dict)
    """`{number: reason}`, for the numbers that need one."""
    ignored: list[str] = field(default_factory=list)
    """The lines that count for nothing, each with why."""
    lines: int = 0


def reasons(text: str, needed: list[str], broken: list[str] | None = None) -> Reasons:
    """The written reasons in a pull request's text, for the numbers that are worse; `broken` are the jobs that can no longer
    be measured, for which there is none. A line is

        Worse on purpose: speed.engine.start: it now checks the settings before it starts

    A reason is there to be read, so hidden text does not count. A line counts at the start of a paragraph only (after an
    empty line or another such line): in the middle of one it can be part of a link that no page shows."""
    found, starts = Reasons(), True
    for raw in UNSEEN.sub(HIDDEN, text).splitlines():
        line = raw.strip().lstrip("-*+> ").replace("`", "").replace("**", "")
        if not line.lower().startswith(LINE.lower()):
            starts = not raw.strip()
            continue
        found.lines += 1
        rest = line[len(LINE):].replace(HIDDEN, "").strip()
        if not starts:
            found.ignored.append(f"{plain(rest) or 'a line'}: put an empty line above it")
            continue
        number, stuck = (next((n for n in names if re.match(re.escape(n) + r"(?=\s|:(?!:)|$)", rest)), None)
                         for names in (needed, broken or []))
        if stuck is not None:
            found.ignored.append(f"{stuck}: a job that can no longer be measured has to work again; a reason does not help")
            continue
        if number is None:
            found.ignored.append(f"{plain(rest) or 'an empty line'}: this names no number that is worse")
            continue
        reason = rest[len(number):].lstrip(" :-–—=").strip()
        if len(re.findall(r"[^\W\d_]{2,}", reason)) < 2:
            found.ignored.append(f"{number}: named without a reason")
        else:
            found.given[number] = plain(reason)
    return found


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, encoding="utf-8", check=True,
                          timeout=60, creationflags=NO_WINDOW).stdout


def changed_files(base: Path, code: Path) -> list[tuple[str, str]]:
    """`(A, M, D or T, path)` of every file in `code` that differs from the commit checked out in `base`, committed or not.
    A renamed file is one that is gone and a new one."""
    commit = git(base, "rev-parse", "HEAD").strip()
    parts = git(code, "diff", "--name-status", "--no-renames", "-z", commit).split("\0")
    new = git(code, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return list(zip(parts[::2], parts[1::2])) + [("A", path) for path in new if path]


def left(code: Path, target: str) -> str:
    """The commit where the branch of `code` left `target`."""
    return git(code, "merge-base", "HEAD", target).strip()


@contextlib.contextmanager
def checked_out(code: Path, commit: str) -> Iterator[Path]:
    """A commit of the repository of `code`, in a folder of its own while it is needed."""
    with tempfile.TemporaryDirectory(prefix="evolvekit-gate-", ignore_cleanup_errors=True) as folder:
        where = Path(folder) / "before"
        git(code, "worktree", "add", "--detach", str(where), commit)
        try:
            yield where
        finally:
            git(code, "worktree", "remove", "--force", str(where))


def not_for_a_weekly_fix(changes: list[tuple[str, str]]) -> list[str]:
    """What a weekly fix changed and may not: one line for each file."""
    return [f"{plain(path)}: it may change only evolvekit/, docs/ (not weekly-fix.md) and README.md, and add new test files "
            "tests/test_*.py" for kind, path in changes
            if not (FOR_A_FIX.fullmatch(path) or kind == "A" and NEW_TEST.fullmatch(path))]
