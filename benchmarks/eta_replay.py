"""Is the end a study says the end it has? Recorded runs, replayed round by round.

    python benchmarks/eta_replay.py RUN_DIR...      # runs/<id> folders of finished studies

Every run is read again as it was at the end of each round from the second on:
its event log cut off there, in a folder of its own, with the plan of its own
`job.json` (else `plan.json`). What the app then said of the end
(`progress.end_of`: `at`, give or take `spread_s`) is held against the moment
the run really finished. Reported per run and in all:

rounds      the round ends replayed (the second to the last)
held        how many of them had the true end inside `at` +- `spread_s`
half width  the median of `spread_s`, as a share of the time that was said to be left
off by      the median distance of `at` from the true end, as the same share

The target is 80 % held (`docs/superpowers/specs/2026-11-29-v2-study-page-design.md`,
section 9); a run that stopped, failed or was searched on is no use for it, and
is said and left out.
`tests/test_eta_replay.py` does the same over made-up runs.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evolvekit.app import progress  # noqa: E402
from evolvekit.harness.study import load_study  # noqa: E402
from evolvekit.status import build_status  # noqa: E402

LIVE_PLAN = ("rounds_done", "rounds_left", "measured")
"""What a run writes into its plan while it searches: not known yet at an earlier round."""


@dataclass
class Boundary:
    round: int
    left_s: float
    """The time that was said to be left."""
    spread_s: float
    off_s: float
    """`at` less the true end."""

    @property
    def held(self) -> bool:
        return abs(self.off_s) <= self.spread_s

    @property
    def width(self) -> float:
        return self.spread_s / max(1.0, self.left_s)


def _lines(path: Path) -> list[dict[str, Any]]:
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def why_not(run_dir: Path) -> str | None:
    """Why a run says nothing about the end a study has; None when it does."""
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    if job.get("phase") != "done" or not job.get("finished_at"):
        return "it did not finish"
    if job.get("resumed_at"):
        return "it was resumed or searched on"
    if not (run_dir / "study.yaml").is_file() or not (run_dir / "events.jsonl").is_file():
        return "its study or its events are missing"
    return None


def replay(run_dir: Path, scratch: Path) -> tuple[list[Boundary], int]:
    """What was said at the end of every round from the second on, against the true end, and at how many of them
    there was nothing to hold against it (no end, or no range). `scratch` is an empty folder, used for the run as it
    was."""
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    plan = job.get("plan") or json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    plan = {key: value for key, value in plan.items() if key not in LIVE_PLAN}
    end = datetime.fromisoformat(job["finished_at"])
    study = load_study(run_dir)
    root = scratch / "study"
    folder = root / "runs" / run_dir.name
    folder.mkdir(parents=True)
    shutil.copyfile(run_dir / "study.yaml", folder / "study.yaml")
    state = {"phase": "search", "started_at": job["started_at"], "plan": plan}
    (folder / "job.json").write_text(json.dumps(state), encoding="utf-8")
    (folder / ".lock").write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    events, out, skipped = _lines(run_dir / "events.jsonl"), [], 0
    for index, event in enumerate(events):
        number = event.get("generation")
        if event.get("type") != "generation_finished" or not isinstance(number, int) or number < 2:
            continue
        now = datetime.fromisoformat(event["ts"])
        (folder / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events[:index + 1]), encoding="utf-8")
        (folder / "heartbeat.json").write_text(json.dumps(
            {"ts": event["ts"], "pid": os.getpid(), "interval_s": 5.0, "phase": "evaluating"}), encoding="utf-8")
        eta = progress.end_of(
            root, folder, state, study=study, plan=plan, document=build_status(folder, now=now),
            document_of=lambda _folder: {}, rounds={"done": number, "planned": int(plan.get("rounds") or 0)})
        if eta["at"] is None or eta["spread_s"] is None:
            skipped += 1
            continue
        at = datetime.fromisoformat(eta["at"])
        out.append(Boundary(number, (at - now).total_seconds(), float(eta["spread_s"]), (at - end).total_seconds()))
    return out, skipped


def summary(name: str, boundaries: list[Boundary]) -> str:
    held = sum(b.held for b in boundaries)
    share = f"{100 * held / len(boundaries):.0f} %" if boundaries else "-"
    width = f"{100 * median(b.width for b in boundaries):.0f} %" if boundaries else "-"
    off = f"{100 * median(abs(b.off_s) / max(1.0, b.left_s) for b in boundaries):.0f} %" if boundaries else "-"
    return f"{name:<32} {len(boundaries):>6} {held:>6} {share:>7} {width:>11} {off:>8}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay the end recorded runs said, against the end they had.")
    parser.add_argument("run_dirs", nargs="+", type=Path, metavar="RUN_DIR", help="a finished run's folder (runs/<id>)")
    args = parser.parse_args(argv)
    print(f"{'run':<32} {'rounds':>6} {'held':>6} {'share':>7} {'half width':>11} {'off by':>8}")
    every: list[Boundary] = []
    for run_dir in args.run_dirs:
        name = f"{run_dir.resolve().parents[1].name}/{run_dir.name}"
        reason = why_not(run_dir) if (run_dir / "job.json").is_file() else "it has no job.json"
        if reason:
            print(f"{name:<32} left out: {reason}")
            continue
        with tempfile.TemporaryDirectory() as scratch:
            found, skipped = replay(run_dir, Path(scratch))
        note = f"  ({skipped} round end{'s' if skipped != 1 else ''} without an end or a range, left out)" if skipped else ""
        print(summary(name, found) + note)
        every += found
    print(summary("all", every))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
