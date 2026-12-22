"""Which functions of a new version got clearly harder to follow than they were.

A function is held against itself in the older version. One that moved to another file or class, or was renamed, is found
back by its body, so it is not a new function. A bigger code base is no reason to complain: only single functions count.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from benchmarks.quality.complexity import HARD, Scores

HARDER = 5
"""An existing function is clearly harder to follow when its score rises by at least this much..."""
EASY = 15
"""...and ends above this: up to here a function is easy enough, whatever it was."""
SAME = 0.6
"""A function that is gone and a new one are the same function when at least this share of their lines is."""


@dataclass(frozen=True)
class Harder:
    name: str
    line: int
    score: int
    was: int | None
    """None for a new function."""
    was_named: str
    """Its name in the older version; the same as `name` unless it moved or was renamed."""


class Bodies:
    """The lines of the functions of a checkout, without their first line and without indentation."""

    def __init__(self, code: Path) -> None:
        self.code = code
        self._files: dict[str, dict[int, list[str]]] = {}

    def of(self, name: str, line: int) -> list[str]:
        file = name.split("::")[0]
        if file not in self._files:
            self._files[file] = self._read(self.code / file)
        return self._files[file].get(line, [])

    @staticmethod
    def _read(path: Path) -> dict[int, list[str]]:
        from complexipy import file_complexity

        lines = path.read_text(encoding="utf-8").splitlines()
        functions = file_complexity(str(path), no_ignore=True, with_plans=False).functions
        return {f.line_start: [line.strip() for line in lines[f.line_start:f.line_end] if line.strip()] for f in functions}


def _alone(scores: Scores, other: Scores) -> set[str]:
    """The functions of `scores` that `other` has no counterpart for by name. Of several functions of one name in a file
    (`f`, `f#2`), when their number changed, it is not known which is which: then none has one."""
    def count(found: Scores) -> dict[str, int]:
        many: dict[str, int] = {}
        for name in found:
            plain = re.sub(r"#\d+$", "", name)
            many[plain] = many.get(plain, 0) + 1
        return many

    here, there = count(scores), count(other)
    return {name for name in scores if here[re.sub(r"#\d+$", "", name)] != there.get(re.sub(r"#\d+$", "", name))}


def _found_back(before: Scores, after: Scores, old: Bodies, new: Bodies) -> dict[str, str]:
    """`{new name: old name}` of the functions that moved or were renamed, the most alike first, each used once. Only the
    new ones that could be complained about are looked for."""
    gone, came = _alone(before, after), {name for name in _alone(after, before) if after[name]["score"] > EASY}
    alike = []
    for name in sorted(came):
        body = SequenceMatcher(None, autojunk=False)
        body.set_seq2(new.of(name, after[name]["line"]))
        for other in sorted(gone):
            body.set_seq1(old.of(other, before[other]["line"]))
            if body.real_quick_ratio() >= SAME and body.quick_ratio() >= SAME and body.ratio() >= SAME:
                alike.append((-body.ratio(), name, other))
    pairs: dict[str, str] = {}
    for _, name, other in sorted(alike):
        if name not in pairs and other not in pairs.values():
            pairs[name] = other
    return pairs


def harder(before: Scores, after: Scores, base: Path, code: Path) -> list[Harder]:
    """The functions of `code` that are clearly harder to follow than in `base`, the hardest first."""
    back = _found_back(before, after, Bodies(base), Bodies(code))
    new = _alone(after, before)
    found = []
    for name, function in after.items():
        was_named = back.get(name) if name in new else name
        was, score = before[was_named]["score"] if was_named else None, function["score"]
        if score > HARD if was is None else score > EASY and score - was >= HARDER:
            found.append(Harder(name, function["line"], score, was, was_named or name))
    return sorted(found, key=lambda one: (-one.score, one.name))
