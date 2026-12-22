# Agent guide — evolvekit

Conventions for ANY coding agent (vendor-neutral).

- Never push to `master`: branch, push, open a PR, and let a maintainer merge.
  The `.githooks/pre-push` hook enforces it — enable it once per clone with
  `git config core.hooksPath .githooks` (needs `gitleaks` on `PATH`).
- Entry points: `python tasks.py test | full | run | check | lint | dist | quality | quality-gate | quality-report`
  — never invent others. `check` (lint, then every test) is the CI gate; run it before a PR.
- No console windows on Windows. A process with no console (started with
  `DETACHED_PROCESS`, or under `pythonw.exe`) makes Windows open a visible
  window for every console program it starts, even the interpreter a venv's
  `python.exe` starts in its place. So never use `DETACHED_PROCESS` or
  `CREATE_NEW_CONSOLE`. To start a process that outlives its caller, use
  `evolvekit.app.detach.spawn_detached`, which gives it a hidden console.
  Product code passes `creationflags=detach.no_window_flags()` on every start.
  Tests may call `subprocess` plainly: they run with a console.
  `tests/test_no_window.py` enforces this. The suite runs without windows from
  any shell, in the background too: `python tasks.py test`.
- Never commit secrets. Copy `.env.example` to `.env` (gitignored) and fill it
  in; evolvekit reads secrets from the environment only.
- The README is the front page: what evolvekit is, what it can do, how to
  start. Keep it short. Every command, `study.yaml` key and config option is
  documented in [docs/reference.md](docs/reference.md), the manual; a new
  command or key goes there, and in the README only when it changes the
  overview. To set up a new experiment, start from
  [docs/new-experiment.md](docs/new-experiment.md) and copy the closest
  directory under `examples/`.
- To put an application behind evolvekit for studies, write a harness:
  [docs/harness-authoring.md](docs/harness-authoring.md). Inside a harness
  folder, its own `AGENTS.md` governs, and `evolvekit harness check` must pass.
