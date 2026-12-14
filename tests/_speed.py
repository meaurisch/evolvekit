"""Speed guards that do not depend on how fast the machine is.

A speed guard protects a property of the code ("the shuffles are drawn once", "the curve is not
rebuilt row by row"): losing it makes the work many times slower. A bound in seconds also fails when
nothing was lost and the machine is merely slow or busy -- a shared CI runner, a laptop under load.
So a guard here is a ratio, both sides measured in the same process, moments apart:

    assert cpu_s(work) < 12 * unit_s()

`unit_s` is what a fixed piece of plain Python costs on this machine now; `cpu_s` is what the work
costs. Both count the process's own CPU time (waiting for a turn on a busy machine is not counted)
and both take the best of a few repeats (a repeat that was interrupted, or ran on a cold cache, is
not the code's speed). A slow machine stretches both sides alike, so the ratio stays what the code
makes it.
"""

from __future__ import annotations

import time
from collections.abc import Callable

_UNIT_LOOPS = 300_000


def _unit() -> None:
    """Arithmetic, a list, a sort and dictionary look-ups: what the guarded code is made of."""
    seen: dict[int, int] = {}
    values = []
    x = 7
    for i in range(_UNIT_LOOPS):
        x = (x * 1103515245 + 12345) % 2147483648
        values.append(x * 0.5)
        seen[x & 1023] = i
    values.sort()
    sum(values[i] * values[-i] for i in range(0, len(values), 3))


def cpu_s(work: Callable[[], object], *, repeats: int = 3, before: Callable[[], object] | None = None) -> float:
    """The CPU seconds `work()` takes: the best of `repeats`. `before()` runs ahead of each repeat
    and is not counted (clear a cache there, so that every repeat does the whole work)."""
    best = float("inf")
    for _ in range(repeats):
        if before is not None:
            before()
        began = time.process_time()
        work()
        best = min(best, time.process_time() - began)
    return best


def unit_s() -> float:
    """What the fixed piece of plain Python costs on this machine now, in CPU seconds (about
    0.1 s on a 2020s desktop). Measure it next to the work it is compared with."""
    return cpu_s(_unit, repeats=5)
