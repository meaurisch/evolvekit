"""How hard the statistical simulation tests work.

A simulation test repeats many seeded null (or noise) studies to measure a rate. Its claim was
measured at a count -- "4000 studies, rate + 2 SE under 10 %" -- and that count is its full
strength. By default the tests run a quick count instead: one small enough to keep the gate
short, and still large enough that every band the test asserts lies at least two standard errors
from the rate it was measured at (a quick count never loosens a bound). A claim that needs the
full count to hold at all ("two standard errors clear") is not run quickly: it is skipped, and its
fast guard runs instead.

    EVOLVEKIT_TEST_STRENGTH=full   every simulation at its full count, every full-only claim run

Every such test is marked `stats`, so a job of its own can run them at full strength:
`EVOLVEKIT_TEST_STRENGTH=full python -m pytest -m stats`.
"""

from __future__ import annotations

import os

import pytest

FULL = os.environ.get("EVOLVEKIT_TEST_STRENGTH", "").strip().lower() == "full"
"""Whether the simulations run at full strength."""


def reps(full: int, quick: int) -> int:
    """`full` under EVOLVEKIT_TEST_STRENGTH=full, else `quick`."""
    return full if FULL else quick


full_only = pytest.mark.skipif(
    not FULL, reason="a claim that holds only at its full count: run with EVOLVEKIT_TEST_STRENGTH=full")
"""For a claim that fewer repeats cannot make honestly (its quick twin is the fast guard)."""
