# v2 stage 1, trade-offs — build log

The running log of the session that builds stage 1 of v2 from
[the trade-offs design](../specs/2026-11-29-v2-tradeoffs-design.md), started from
[its session prompt](../design/2026-11-29-v2-tradeoffs-session-prompt.md): one entry per project with
the decisions taken, the gate counts, the benchmark tables, the statistician review's rounds and the
PR link. Format as in [the algorithms build log](2026-11-08-algorithms-build-log.md).

## Step 0 — a clean start (2026-11-29)

- Worktree `.claude/worktrees/v2-1-tradeoffs`, `git status --porcelain` empty. The spec's pull request
  (#91) is merged, so the base is **`master` at ddb4ef7** ("Merge pull request #91"); `v2/1a-keep` is
  cut from it.
- `user.email` and `user.name` as required; the pre-push hook path is set.
- Python is the main checkout's `.venv/Scripts/python.exe` with `PYTHONPATH` set to the worktree and
  `EVOLVEKIT_PYVRP_PYTHON` set to the main checkout's `.venv-pyvrp`; the git-ignored
  `benchmarks/pyvrp_hard/instances/` was copied in.
- The app lane's spec (`2026-11-29-v2-study-page-design.md`) exists on `v2/3-study-page`: the
  trade-off gets a tab of its own on the Study page, drawn only when the study has two or more goals;
  its content is left to this lane.
