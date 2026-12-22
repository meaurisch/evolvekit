"""One process of the measuring, with the evolvekit that is measured. `measure.py` starts it, with PYTHONPATH that folder.

    worker.py prepare --job engine|app --work DIR             make what the jobs work on (`jobs.py`)
    worker.py time    --job NAME --work DIR -o FILE ...       pyperf's runner on one job (it starts this file again)
    python -X tracemalloc worker.py memory --job NAME --work DIR --out FILE    the most memory of one job, in bytes
    worker.py search  --job PROBLEM --seeds N --out FILE      evolvekit's search on a search-quality problem
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_evolvekit() -> None:
    """Import the evolvekit of PYTHONPATH's folder, and everything else of the repository from this checkout: the other
    folder may hold its own `benchmarks` and `tests`, and the measuring code must be the same for both."""
    import evolvekit

    folder = Path(os.environ["PYTHONPATH"]).resolve()
    if folder not in Path(evolvekit.__file__).resolve().parents:
        raise RuntimeError(f"evolvekit was loaded from {evolvekit.__file__}, not from {folder}")
    sys.path[0] = str(ROOT)


def time_job() -> None:
    import pyperf

    from benchmarks.quality.jobs import JOBS

    def hand_on(command: list[str], args: object) -> None:
        command.extend(["--job", args.job, "--work", args.work])

    runner = pyperf.Runner(loops=1, program_args=(__file__, "time"), add_cmdline_args=hand_on)
    runner.argparser.add_argument("--job", required=True)
    runner.argparser.add_argument("--work", required=True)
    args = runner.parse_args()
    ready: list = []

    def times(loops: int) -> float:
        if not ready:
            ready.append(JOBS[args.job].ready(Path(args.work), [sys.executable, "-m", "evolvekit"]))
        return sum(ready[0]() for _ in range(loops))

    runner.bench_time_func(args.job, times)


def memory_of(name: str, work: Path) -> int:
    from benchmarks.quality.jobs import HERE, JOBS

    job = JOBS[name]
    if job.command:
        with tempfile.TemporaryDirectory(prefix="quality-") as folder:
            said = Path(folder) / "peak"
            job.ready(work, [sys.executable, "-X", "tracemalloc", str(HERE / "peak.py"), str(said)])()
            return int(said.read_text(encoding="utf-8"))
    once = job.ready(work, [])
    tracemalloc.reset_peak()  # getting ready is not the job
    once()
    return tracemalloc.get_traced_memory()[1]


def search(problem: str, seeds: int) -> list[float]:
    """How many percentage points short of the known best evolvekit's answer is, study by study."""
    from benchmarks.search_quality.run import one_study

    records = [one_study(problem, seed, "short", methods=(), arms=("shipped",)) for seed in range(1, seeds + 1)]
    return [round(record["regret"], 6) for (record,) in records]


def main() -> None:
    import argparse

    what = sys.argv.pop(1)
    load_evolvekit()
    if what == "time":
        return time_job()
    parser = argparse.ArgumentParser()
    parser.add_argument("--job")
    parser.add_argument("--work", type=Path)
    parser.add_argument("--seeds", type=int)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if what == "prepare":
        from benchmarks.quality import jobs

        {"engine": jobs.prepare_engine, "app": jobs.prepare_app}[args.job](args.work)
        return None
    found = memory_of(args.job, args.work) if what == "memory" else search(args.job, args.seeds)
    args.out.write_text(json.dumps(found), encoding="utf-8")


if __name__ == "__main__":
    main()
