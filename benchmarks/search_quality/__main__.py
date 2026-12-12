"""Is evolvekit's search any good? Its search, random search and Optuna on problems whose best answer is known.

    python -m benchmarks.search_quality                      every problem, 50 studies each, every budget (half an hour)
    python -m benchmarks.search_quality --seeds 5 --problem far --budget short
    python -m benchmarks.search_quality --summarise          the tables again from the records kept in results/

Needs Optuna (in the `dev` extra: `pip install -e ".[dev]"`); it calls no model and no network. The records go to
`benchmarks/search_quality/results/records.jsonl` and the tables to `summary.md` beside it (`--out` for another
folder). See `README.md` in this folder for what is measured and how to read it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.search_quality.problems import PROBLEMS  # noqa: E402
from benchmarks.search_quality.run import BUDGETS, read_records, run_all, write_records  # noqa: E402
from benchmarks.search_quality.summary import summarise, text  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmarks.search_quality", description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, default=50, help="studies per problem and budget (default 50)")
    parser.add_argument("--problem", action="append", choices=sorted(PROBLEMS), help="only this problem (may repeat)")
    parser.add_argument("--budget", action="append", choices=list(BUDGETS), help="only this budget (may repeat)")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2), help="processes at a time")
    parser.add_argument("--out", type=Path, default=RESULTS, help="the folder for records.jsonl and summary.md")
    parser.add_argument("--summarise", action="store_true", help="run nothing: the tables from the records in --out")
    args = parser.parse_args(argv)
    records_path = args.out / "records.jsonl"
    if args.summarise:
        records = read_records(records_path)
    else:
        records = run_all(args.problem or list(PROBLEMS), args.seeds, args.budget or list(BUDGETS), workers=args.workers,
                          said=lambda line: print(line, file=sys.stderr, flush=True))
        write_records(records, records_path)
        records = read_records(records_path)  # the tables are of the records as kept
    summary = summarise(records)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")
    (args.out / "summary.md").write_text(text(summary), encoding="utf-8", newline="\n")
    print(text(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
