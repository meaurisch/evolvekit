"""Easier to understand: complexipy's cognitive complexity of every function in a checkout's `evolvekit/`.

A function is named `<file>::<function>`, a method `<file>::<Class>::<method>`; a second function of the same name in a
file is `<name>#2`. A function inside another counts towards the outer one, as complexipy scores it. Comments that ask
complexipy to skip a function are not obeyed: a number that can be switched off in the code measures nothing.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

HARD = 25
"""A function above this score counts as hard to follow."""

Scores = dict[str, dict[str, int]]


def scores(code: Path) -> Scores:
    """`{name: {"score", "line"}}` of every function in `code`'s `evolvekit/`, by name."""
    from complexipy import file_complexity

    found: Scores = {}
    for path in sorted((code / "evolvekit").rglob("*.py")):
        where, seen = path.relative_to(code).as_posix(), Counter()
        functions = file_complexity(str(path), no_ignore=True, with_plans=False).functions
        for function in sorted(functions, key=lambda f: f.line_start):
            seen[function.name] += 1
            again = f"#{seen[function.name]}" if seen[function.name] > 1 else ""
            found[f"{where}::{function.name}{again}"] = {"score": function.complexity, "line": function.line_start}
    return dict(sorted(found.items()))


def summary(found: Scores) -> dict[str, Any]:
    every = [f["score"] for f in found.values()]
    return {"functions": len(every), "total": sum(every), "worst": max(every, default=0),
            "hard": sum(score > HARD for score in every), "hard_above": HARD}
