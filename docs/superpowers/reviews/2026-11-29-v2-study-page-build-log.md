# Study page (v2 stage 3) — build log

The running log of the session that builds
[the study page design](../specs/2026-11-29-v2-study-page-design.md): one entry per pull request
with the decisions taken, the gate counts, the measurements and the link. The session prompt is
[docs/superpowers/design/2026-11-29-v2-study-page-session-prompt.md](../design/2026-11-29-v2-study-page-session-prompt.md).

## Step 0 — a clean start (2026-11-29)

- The design's pull request #92 and the engine lane's #91 were merged when the session began, so the
  base is **`master` at f68cbe8** ("Merge pull request #92"), and the first branch is
  `v2/3a-study-page-data`, in a worktree of its own (`.claude/worktrees/v2-3-build`).
- `git status --porcelain` was empty. `user.email`, `user.name` and `core.hooksPath` as required;
  `gitleaks` on `PATH`.
- "python" is the project's `.venv/Scripts/python.exe` with `PYTHONPATH` set to the worktree and
  `EVOLVEKIT_PYVRP_PYTHON` to the main checkout's `.venv-pyvrp`; the git-ignored
  `benchmarks/pyvrp_hard/instances/` copied from the main checkout.
- Other sessions shared this machine all day (the engine lane's build, another project's benchmarks
  on three cores). Gates were started when the processor was below 35 % for 40 s, or after an hour
  of waiting; a timing test that fails under load is run again alone before anything is concluded.
