"""`python tasks.py quality-gate`: compares a pull request's numbers with those of the code it would be merged into. Not built yet."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    print("error: python tasks.py quality-gate is not built yet", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
