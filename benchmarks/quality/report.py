"""`python tasks.py quality-report`: ranks the weakest spots and shows each number now, last week and at the start. Not built yet."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    print("error: python tasks.py quality-report is not built yet", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
