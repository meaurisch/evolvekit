"""A study run as a process of its own, started by the app and outliving it.

    python -m evolvekit.app.job STUDY_FOLDER RUN_ID            the search, then the final check
    python -m evolvekit.app.job STUDY_FOLDER RUN_ID --check    the final check again, after a stop
    python -m evolvekit.app.job STUDY_FOLDER RUN_ID --check --seeds 6    ... with 6 runs per case
    python -m evolvekit.app.job STUDY_FOLDER RUN_ID --resume   the search again from where it stopped, then the check
    python -m evolvekit.app.job STUDY_FOLDER RUN_ID --continue --hours 2    a finished search on for 2 hours more, then the check again
    python -m evolvekit.app.job STUDY_FOLDER RUN_ID --bakeoff  the branches in runs/<id>/bakeoff.json against the starting point
    python -m evolvekit.app.job STUDY_FOLDER RUN_ID --pick ID [--gain M]... [--may-lose M=3%]... [--report M]... [--goal FILE]
                                                         the point ID of the run's trade-off, checked on the held-back cases
    python -m evolvekit.app.job STUDY_FOLDER RUN_ID --pick ID --finish N    pick N of ID, whose check is not finished

Everything it does is `evolvekit.harness.execute`; this module only reads the
models the app chose (`runs/<id>/models.json`, when AI search help is on) and
reports the end in `job.json` -- including a failure before the run began.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

from evolvekit.app import awake
from evolvekit.harness.execute import (
    JOB,
    Job,
    check_pick,
    continue_study,
    final_check,
    read_job,
    resume_study,
    run_bakeoff,
    run_study,
)
from evolvekit.harness.picks import PickRefused, allowances, finishes, plan_pick


def _pick(root: Path, run: str, args: argparse.Namespace, log) -> dict:
    """`--pick`: planned again here, as `jobs.pick` planned it, and checked under the study's lock
    (`check_pick`), which refuses whatever changed since (`PickRefused`) before anything is written. The
    same point as the run's pick whose check is not finished, without other roles, finishes that one; with
    `--finish N` only that one, pick N, is finished, and a pick that was finished meanwhile is refused."""
    goal = Path(args.goal) if args.goal else None
    may_lose = allowances(args.may_lose)
    entry = finishes(root, run, args.pick, gain=args.gain, may_lose=may_lose, goal_file=goal, report=args.report)
    if args.finish is not None:
        if entry is None or entry["n"] != args.finish:
            raise PickRefused(f"pick {args.finish} ({args.pick}) of run {run} is not waiting to be finished any more")
        return check_pick(root, run, None, log=log)
    if entry is not None:
        return check_pick(root, run, None, log=log)
    plan = plan_pick(root, run, args.pick, gain=args.gain, may_lose=may_lose, goal_file=goal, report=args.report)
    return check_pick(root, run, plan, by="person", log=log)


def _written(run_dir: Path) -> bytes | None:
    """The run's `job.json` as it is: a session that began has written it. Not `picks.json`, which another
    session may write meanwhile (a pick declared first, the race a put-back launch is for)."""
    try:
        return (run_dir / JOB).read_bytes()
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evolvekit.app.job")
    parser.add_argument("study")
    parser.add_argument("run")
    parser.add_argument("--check", action="store_true", help="run the final check again")
    parser.add_argument("--seeds", type=int, default=None, help="with --check: runs per case")
    parser.add_argument("--resume", action="store_true", help="continue a stopped or dead search where it was")
    parser.add_argument("--continue", dest="more", action="store_true", help="a finished search on, with --hours more")
    parser.add_argument("--hours", type=float, default=None, help="with --continue: how much more time")
    parser.add_argument("--bakeoff", action="store_true", help="compare the branches in bakeoff.json, with no search")
    parser.add_argument("--pick", metavar="ID", help="check this point of the run's trade-off on the held-back cases")
    parser.add_argument("--gain", action="append", default=[], metavar="MEASURE", help="with --pick: it must improve")
    parser.add_argument("--may-lose", action="append", default=[], metavar="MEASURE=AMOUNT",
                        help="with --pick: it may worsen by up to AMOUNT (3%% of the starting point's value, or a number in its units)")
    parser.add_argument("--report", action="append", default=[], metavar="MEASURE",
                        help="with --pick: shown, not judged")
    parser.add_argument("--goal", metavar="FILE", help="with --pick: under the goal of this file (the study's first pick only)")
    parser.add_argument("--finish", type=int, metavar="N", help="with --pick: finish pick N, and nothing else")
    args = parser.parse_args(argv)
    root = Path(args.study).resolve()
    run_dir = root / "runs" / args.run

    def log(message: str) -> None:
        print(message, flush=True)

    if args.more and args.hours is None:
        parser.error("--continue needs --hours")
    before = _written(run_dir)
    try:
        # A scheduled session keeps the computer awake through its window (and a final check past
        # it), from its span file; every kind of session, and the request ends with the run (D46).
        with awake.keeping_awake(run_dir):
            if args.bakeoff:
                job = run_bakeoff(root, args.run, log=log)
            elif args.pick is not None:
                job = _pick(root, args.run, args, log)
            elif args.check:
                job = final_check(root, args.run, seeds=args.seeds, log=log)
            else:
                models_path = run_dir / "models.json"
                models = json.loads(models_path.read_text(encoding="utf-8")) if models_path.is_file() else None
                if args.more:
                    job = continue_study(root, args.run, hours=args.hours, models=models, log=log)
                else:
                    run = resume_study if args.resume else run_study
                    job = run(root, args.run, models=models, log=log)
    except PickRefused as exc:
        print(f"error: {exc}", file=sys.stderr, flush=True)
        if _written(run_dir) != before:  # refused once its check had begun: the launch was a session of the run
            return 1
        from evolvekit.app.jobs import put_back_launch  # here: a run that goes well has no use for it

        try:  # it never began: the run is as it was, and so is what it says
            put_back_launch(run_dir)  # nor is a launch that did nothing a session of it
        except OSError as more:  # held by a reader on Windows: the launch stays recorded, the refusal is said
            print(f"{run_dir.name}/launch.json could not be put back: {more}", file=sys.stderr, flush=True)
        return 1
    except Exception as exc:  # noqa: BLE001 - job.json must say how it ended, whatever ended it
        from evolvekit.app.jobs import going  # here: a run that goes well has no use for it

        traceback.print_exc()
        state = read_job(run_dir)
        if state is None or (state.get("phase") not in ("failed", "done", "stopped") and not going(run_dir, state)):
            # It ended before the run began (compiling, the preview): nothing wrote job.json yet.
            run_dir.mkdir(parents=True, exist_ok=True)
            Job.resume(run_dir, state or {"run_id": args.run}, "failed").finish(
                "failed", error=f"{type(exc).__name__}: {exc}")
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return 1
    log(f"{JOB}: {job.get('phase')}")
    return 0 if job.get("phase") in ("done", "stopped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
