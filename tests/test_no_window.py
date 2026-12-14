"""No console window for a program the app or a run starts (`detach.no_window_flags`): under
`pythonw.exe` (the logon task) or a detached app or run there is no console to share, so each
console program would open a window of its own."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from evolvekit.app import detach

ROOT = Path(__file__).resolve().parents[1] / "evolvekit"
CREATE_NO_WINDOW = 0x08000000

CALL_SITES = {
    "app/api.py": 1, "app/detach.py": 1, "app/detect.py": 1, "app/store.py": 1,
    "evaluate/stages.py": 2, "evaluate/process.py": 2, "harness/check.py": 1, "harness/discover.py": 2,
    "harness/execute.py": 1, "harness/pr.py": 1, "harness/probe.py": 2, "providers/claude_cli.py": 2,
    "providers/copilot_cli.py": 1, "tree.py": 1,
}
"""Each module's calls that start a console program, and how many. `evaluate/process.py`'s are
the Windows tree's (`run_bounded`: the runner's command stages, `agent_run`); its POSIX ones need
no flag."""


def _calls(path: Path) -> list[ast.Call]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        name = ast.unparse(node.func)
        if name in ("subprocess.run", "subprocess.Popen", "self._runner"):
            found.append(node)
    return found


def test_no_window_flags():
    assert detach.no_window_flags() == (CREATE_NO_WINDOW if sys.platform == "win32" else 0)


def test_no_window_flags_follow_the_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert detach.no_window_flags() == CREATE_NO_WINDOW
    monkeypatch.setattr(sys, "platform", "linux")
    assert detach.no_window_flags() == 0


@pytest.mark.parametrize("module", sorted(CALL_SITES))
def test_every_call_site_passes_the_flag(module):
    calls = [c for c in _calls(ROOT / module)
             if not (module == "evaluate/process.py" and any(k.arg == "start_new_session" for k in c.keywords))]
    flagged = [c for c in calls if any(k.arg == "creationflags" and "no_window_flags()" in ast.unparse(k.value)
                                       for k in c.keywords)]
    assert len(flagged) == len(calls) == CALL_SITES[module], [ast.unparse(c)[:120] for c in calls if c not in flagged]


def test_the_flag_reaches_the_calls_on_windows(monkeypatch, tmp_path):
    """Patched `subprocess` and platform: each kind of call carries CREATE_NO_WINDOW."""
    from evolvekit import tree
    from evolvekit.app import detect
    from evolvekit.evaluate import stages
    from evolvekit.harness import discover
    from evolvekit.providers.claude_cli import ClaudeCliProvider

    monkeypatch.setattr(sys, "platform", "win32")
    # With the platform faked, `shutil.which` takes its Windows branch (no `_winapi` on Linux) and
    # `claude` need not be installed: the provider's lookup is the machine-dependent part, so it is fixed.
    monkeypatch.setattr(ClaudeCliProvider, "_resolve", lambda self: self._executable)
    seen: list[tuple[str, int]] = []

    def run(argv, **kwargs):
        seen.append((str(argv[0]), kwargs.get("creationflags", 0)))
        empty = "" if kwargs.get("text") or kwargs.get("encoding") else b""
        return subprocess.CompletedProcess(argv, 0, empty, empty)

    monkeypatch.setattr(subprocess, "run", run)
    tree._git(tmp_path, "status")
    detect._py_launcher()
    discover._ask(["prog"], "--help", 5, "prog")
    stages._import_check(tmp_path / "candidate.py", 5)
    ClaudeCliProvider(runner=run, executable="claude").act_flags()
    assert len(seen) == 5 and all(flags == CREATE_NO_WINDOW for _, flags in seen), seen


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows process tree")
def test_the_windows_tree_starts_with_the_flag(monkeypatch):
    from evolvekit.evaluate import process

    seen = []

    def popen(argv, **kwargs):
        seen.append(kwargs.get("creationflags", 0))
        raise OSError("not started in this test")

    monkeypatch.setattr(process.subprocess, "Popen", popen)
    with pytest.raises(OSError):
        process._WindowsTree.spawn(["prog"], {})
    assert seen and seen[0] & CREATE_NO_WINDOW and seen[0] & 0x00000004, "suspended, and no window"


# -- A process with no console at all ------------------------------------------------------------
# `DETACHED_PROCESS` gives a process no console, and Windows then ignores `CREATE_NO_WINDOW` on it;
# `CREATE_NEW_CONSOLE` gives it a visible one. A console-less process opens a new, visible console
# for every console program it starts without the flag -- the interpreter a venv's `python.exe`
# starts in its place among them, which no flag of ours reaches. So nothing here makes one: a
# process that must outlive its caller gets a hidden console of its own (`detach.spawn_detached`).

DETACHED_PROCESS, CREATE_NEW_CONSOLE = 0x00000008, 0x00000010
REPO = ROOT.parent
CODE = [REPO / "tasks.py", *(p for top in ("evolvekit", "tests", "benchmarks", "harnesses", "examples")
                             for p in sorted((REPO / top).rglob("*.py")))]


def test_a_detached_process_gets_a_hidden_console_not_none():
    assert detach._DETACHED & CREATE_NO_WINDOW
    assert not detach._DETACHED & (DETACHED_PROCESS | CREATE_NEW_CONSOLE)


@pytest.mark.parametrize("path", CODE, ids=lambda p: p.relative_to(REPO).as_posix())
def test_no_code_starts_a_process_without_a_hidden_console(path):
    """By name (`DETACHED_PROCESS`, `CREATE_NEW_CONSOLE`, plain or `subprocess.`'s), outside comments and strings."""
    import io
    import tokenize

    if path == Path(__file__):
        return
    with io.open(path, encoding="utf-8") as f:
        names = [(t.start[0], t.string) for t in tokenize.generate_tokens(f.readline)
                 if t.type == tokenize.NAME and t.string in ("DETACHED_PROCESS", "CREATE_NEW_CONSOLE")]
    assert not names, f"use CREATE_NO_WINDOW (detach.no_window_flags) and, to outlive the caller, detach.spawn_detached: {names}"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles")
def test_a_detached_process_has_a_console_and_it_is_hidden(tmp_path):
    """The real thing: what `spawn_detached` starts has a console (else every console program it started
    would open a window), and no one sees it. Under a venv the code runs in the interpreter the venv's
    `python.exe` started, which is the one that opened a window when its parent had no console."""
    said = tmp_path / "console.txt"
    code = ("import ctypes, sys; k = ctypes.windll.kernel32; w = k.GetConsoleWindow(); "
            "open(sys.argv[1], 'w').write(f'{k.GetConsoleCP()} {ctypes.windll.user32.IsWindowVisible(w) if w else 0}')")
    detach.spawn_detached([detach.python_for_runs(), "-c", code, str(said)], log=tmp_path / "log.txt")
    import time

    until = time.monotonic() + 60
    while not said.exists() or not said.read_text():
        assert time.monotonic() < until, (tmp_path / "log.txt").read_text()
        time.sleep(0.05)
    code_page, visible = map(int, said.read_text().split())
    assert code_page != 0, "no console: each console program it starts would open a window"
    assert not visible, "a console window anyone can see"
