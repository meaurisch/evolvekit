"""`evolvekit harness check` (`evolvekit/harness/check.py`) and the
application probe (`evolvekit/harness/probe.py`)."""

from __future__ import annotations

import json
import random
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from evolvekit.harness import HarnessError
from evolvekit.harness.check import _random_settings, _trap, check_harness, exit_code, render
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.probe import probe_application, version_matches, version_words
from harness_toy import MANIFEST, write_toy_harness

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "harnesses" / "demo-tour"
SOLVER = ROOT / "examples" / "cli-solver" / "solver.py"


@pytest.mark.parametrize(
    "version, specifier, expected",
    [
        ("0.14.0", ">=0.14,<0.15", True),
        ("0.15.1", ">=0.14,<0.15", False),
        ("0.13.9", ">=0.14", False),
        ("1.2.7", "==1.2.*", True),
        ("1.3.0", "==1.2.*", False),
        ("2.0", "!=2.0", False),
        ("1.4.2", "~=1.4", True),
        ("2.0.0", "~=1.4", False),
        ("0.14.0rc1", ">=0.14", True),
        ("1.0", "", True),
        ("1.0", "about 1", False),
    ],
)
def test_version_specifiers(version, specifier, expected):
    assert version_matches(version, specifier) is expected


@pytest.mark.parametrize(
    "specifier, words",
    [(">=0.14,<0.15", "0.14.x"), ("==1.2.*", "1.2.x"), (">=2", "2 or later"),
     (">=1.2,<2", "1.2 or later, before 2"), ("~=1.4", "~=1.4")],
)
def test_version_specifiers_in_words(specifier, words):
    assert version_words(specifier) == words


def test_a_python_application_is_asked_for_its_module(tmp_path):
    toy = load_harness(write_toy_harness(tmp_path / "toy"))
    assert probe_application(toy, sys.executable).ok, "no module required: any Python will do"
    wants = dict(MANIFEST, application={"kind": "python", "label": "Python with a solver",
                                        "requires": {"module": "surely_not_installed_here", "version": ">=1"}})
    harness = load_harness(write_toy_harness(tmp_path / "wants", manifest=wants))
    probe = probe_application(harness, sys.executable)
    assert not probe.ok and probe.message.endswith(", no surely_not_installed_here")
    assert probe.message.startswith(f"Python {sys.version_info.major}.{sys.version_info.minor}")
    assert not probe_application(harness, str(tmp_path / "nowhere.exe")).ok


def test_a_program_is_probed_with_its_command():
    demo = load_harness(DEMO)
    probe = probe_application(demo, str(SOLVER))
    assert probe.ok and probe.version == "1.0" and probe.message == "The example solver (solver.py) 1.0 found"
    wrong = probe_application(demo, str(ROOT / "tasks.py"))
    assert not wrong.ok and "does not look like The example solver" in wrong.message


@pytest.mark.slow
def test_the_demo_harness_passes_its_check():
    checks = check_harness(DEMO, str(SOLVER))
    failed = [c for c in checks if not c.ok]
    assert not failed, render(failed)
    ids = {c.id for c in checks}
    assert {"manifest", "probe", "describe", "trap", "random"} <= ids
    # Levers and exports are checked on the first sample, in name order.
    assert "sample.county-50.json.lever.stop_weights.weight" in ids
    assert "sample.county-50.json.export.requests" in ids
    assert "sample.region-60.json.kpis" in ids and "sample.region-60.json.tables" in ids
    assert exit_code(checks) == 0
    document = json.loads(render(checks, as_json=True))
    assert document["ok"] is True and set(document["checks"][0]) == {"id", "ok", "message", "fix", "severity"}


def _demo_copy(tmp_path: Path, **edit) -> Path:
    target = tmp_path / "demo"
    shutil.copytree(DEMO, target)
    manifest = yaml.safe_load((target / "harness.yaml").read_text(encoding="utf-8"))
    manifest["code"]["repo"] = str(ROOT / "examples" / "cli-solver")  # relative, it would name a folder near the copy
    for dotted, value in edit.items():
        keys = dotted.split("__")
        node = manifest
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = value
    (target / "harness.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    return target


@pytest.mark.slow
def test_a_setting_the_application_no_longer_has_is_drift(tmp_path):
    broken = _demo_copy(tmp_path, settings__turbo={"type": "bool", "default": False, "label": "Turbo", "help": "Faster."})
    checks = check_harness(broken, str(SOLVER), samples=1)
    messages = [c.message for c in checks if c.severity == "failure"]
    assert "settings.turbo: the harness declares 'turbo', and the installed application no longer has it" in messages
    assert exit_code(checks) == 2


@pytest.mark.slow
def test_a_declared_column_the_runner_does_not_produce_is_found(tmp_path):
    broken = _demo_copy(tmp_path, tables__summary__columns__speed={"type": "float", "describe": "Not produced"})
    checks = check_harness(broken, str(SOLVER), samples=1)
    messages = [c.message for c in checks if c.severity == "failure"]
    assert messages == ["tables.summary.columns.speed: declared, and the runner's rows have no such key"]


def test_the_comparability_trap_is_a_warning(tmp_path):
    broken = _demo_copy(tmp_path)
    template = yaml.safe_load((broken / "templates" / "stop-weights.yaml").read_text(encoding="utf-8"))
    template["kpis"]["solver_length"] = {"from": "harness"}
    template["goal"]["levels"] = [{"kpi": "solver_length", "direction": "lower"}]
    (broken / "templates" / "stop-weights.yaml").write_text(yaml.safe_dump(template), encoding="utf-8")
    checks = check_harness(broken, str(tmp_path / "no-solver-here.py"))
    trap = [c for c in checks if c.id == "trap.stop-weights"]
    assert trap and trap[0].severity == "warning" and "changes with the data changes it tries" in trap[0].message


def test_a_program_harness_needs_its_program():
    checks = check_harness(DEMO)
    assert checks[-1].id == "probe" and checks[-1].fix == "give --app PATH"


def test_a_manifest_mistake_stops_the_check_at_once(tmp_path):
    broken = _demo_copy(tmp_path, kpis__tour_length__sql="SELECT lenght FROM summary")
    checks = check_harness(broken, str(SOLVER))
    assert len(checks) == 1 and checks[0].id == "manifest"
    assert "no such column: lenght" in checks[0].message and exit_code(checks) == 2


def test_a_python_harness_frozen_needs_its_app(tmp_path, monkeypatch):
    from test_resources import fake_bundle

    toy = write_toy_harness(tmp_path / "toy")                      # a python harness
    fake_bundle(monkeypatch, tmp_path / "evolvekit app")
    checks = check_harness(toy)
    assert checks[-1].id == "probe" and not checks[-1].ok
    assert checks[-1].message == "a python harness is checked against the application's Python"
    assert checks[-1].fix == "give --app <the application's Python>"


def test_random_vectors_respect_template_constraints_without_intersecting_templates():
    harness = replace(load_harness(DEMO), templates={
        "short": {"constraints": [{"says": "Few neighbours", "expr": "neighbours < 5"}]},
        "long": {"constraints": [{"says": "Many neighbours", "expr": "neighbours > 25"}]},
    })
    rng = random.Random(7)
    for _ in range(10):
        values, constraints = _random_settings(harness, rng)
        assert values["neighbours"] < 5 or values["neighbours"] > 25
        assert len(constraints) == 1
        assert constraints[0]["says"] == ("Few neighbours" if values["neighbours"] < 5 else "Many neighbours")


def test_impossible_random_constraints_fail_explicitly():
    harness = replace(load_harness(DEMO), templates={
        "impossible": {"constraints": [{"says": "Impossible", "expr": "neighbours < 0"}]},
    })
    with pytest.raises(HarnessError, match="after 1000 draws"):
        _random_settings(harness, random.Random(7))


def test_a_sampled_domains_sql_constraints_reach_the_runner(tmp_path, monkeypatch):
    from evolvekit.harness import check

    constraints = [{"says": "Enough neighbours", "expr": "neighbours >= 2"},
                   {"says": "A valid sample", "sql": "SELECT 1"}]
    harness = replace(load_harness(DEMO), templates={"domain": {"constraints": constraints}})
    values, matched = _random_settings(harness, random.Random(7))
    assert matched == constraints, "SQL is not sampled in Python, but must still be enforced by the runner"
    monkeypatch.setattr(check, "_random_settings", lambda *_: (values, matched))
    seen = []
    solve = check._Runner.solve

    def capture(self, case, study_run, values, name, limit):
        if name.startswith("random-"):
            seen.append(study_run["constraints"])
        return solve(self, case, study_run, values, name, limit)

    monkeypatch.setattr(check._Runner, "solve", capture)
    checks = check_harness(DEMO, str(SOLVER), samples=1)
    assert next(c for c in checks if c.id == "random").ok, render(checks)
    assert seen == [constraints] * 3


def test_the_comparability_trap_reads_a_trade_off_s_measures(tmp_path):
    broken = _demo_copy(tmp_path)
    template = yaml.safe_load((broken / "templates" / "stop-weights.yaml").read_text(encoding="utf-8"))
    template["kpis"]["solver_length"] = {"from": "harness"}
    template["goal"] = {"measures": [{"kpi": "tour_length", "direction": "lower"},
                                     {"kpi": "solver_length", "direction": "lower"}]}
    trap = _trap(SimpleNamespace(templates={"stop-weights": template}, kpis=load_harness(broken).kpis))
    assert [(c.id, c.severity) for c in trap] == [("trap.stop-weights", "warning")]
    assert "its goal is solver_length" in trap[0].message
    template["kpis"]["both"] = {"weighted": {"tour_length": 1, "solver_length": 2}}
    template["goal"] = {"levels": [{"kpi": "both", "direction": "lower"}]}
    summed = _trap(SimpleNamespace(templates={"stop-weights": template}, kpis=load_harness(broken).kpis))
    assert [c.message for c in summed] == [c.message for c in trap], "a part of a weighted sum, as `moved_by_data` reads it"
