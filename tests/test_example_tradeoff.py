"""The trade-off example (`examples/trade-off/`): a harness with a made-up delivery planner whose measures
pull against each other, and a study on it that ends with its curve."""

from __future__ import annotations

import json
import re
import runpy
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from evolvekit.cli import main
from evolvekit.config import build_config
from evolvekit.evaluate.balance import BALANCE_FILE
from evolvekit.harness.check import check_harness
from evolvekit.harness.compile import compile_study
from evolvekit.harness.execute import read_job
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.plan import Plan
from evolvekit.harness.study import load_study, save_study, study_from_template, study_problems
from evolvekit.ledger import read_jsonl

pytestmark = pytest.mark.usefixtures("search_as_recorded")  # the trade-offs here are counted in

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "examples" / "trade-off"
SAMPLES = sorted((HARNESS / "samples").glob("*.json"))


@pytest.fixture(scope="module")
def planner():
    sys.path.insert(0, str(HARNESS / "kit"))
    try:
        import planner
        yield planner
    finally:
        sys.path.remove(str(HARNESS / "kit"))
        sys.modules.pop("planner", None)


def orders_of(sample: Path) -> list[dict]:
    orders = json.loads(sample.read_text(encoding="utf-8"))["orders"]
    return [{**order, "order_id": number} for number, order in enumerate(orders, 1)]


START = {"vehicles": 5, "batch": 3.0, "detour": 0.25, "buffer_min": 4.0}


def test_the_example_is_a_harness_that_passes_its_check_without_an_application(capsys):
    harness = load_harness(HARNESS)
    assert harness.id == "trade-off" and set(harness.templates) == {"trade-off"} and len(SAMPLES) == 5
    assert [(s.parameter.default, name) for name, s in harness.settings.items()] == [(v, k) for k, v in START.items()]
    assert {name: (k.direction, k.positive) for name, k in harness.kpis.items() if name != "km"} == {
        "deliveries_per_hour": ("higher", True), "cost": ("lower", True), "waiting_h": ("lower", False)}
    assert main(["harness", "check", str(HARNESS)]) == 0, "nothing to install: it is checked with this Python"
    assert "FAIL" not in capsys.readouterr().out
    assert all(check.ok for check in check_harness(HARNESS, samples=len(SAMPLES)))


def test_the_samples_are_what_their_script_writes(tmp_path):
    script = tmp_path / "make_samples.py"
    shutil.copy(HARNESS / "samples" / "make_samples.py", script)
    runpy.run_path(str(script), run_name="__main__")
    for sample in SAMPLES:
        assert (tmp_path / sample.name).read_text(encoding="utf-8") == sample.read_text(encoding="utf-8")


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda p: p.stem)
def test_a_faster_day_costs_more_and_traffic_is_the_seed_s(sample, planner):
    orders = orders_of(sample)
    few, start, many = (planner.plan(orders, **{**START, "vehicles": n}, seed=0) for n in (3, 5, 12))
    per_hour = [plan["deliveries"] / plan["day_hours"] for plan in (few, start, many)]
    assert per_hour[0] < per_hour[1] < per_hour[2]
    assert few["cost"] < start["cost"] < many["cost"]
    assert planner.plan(orders, **START, seed=0) == start, "the same seed gives the same numbers"
    again = planner.plan(orders, **START, seed=1)
    assert again["cost"] != start["cost"] and again["cost"] == pytest.approx(start["cost"], rel=0.05)
    assert sorted(d["order_id"] for d in start["drops"]) == [o["order_id"] for o in orders], "every order is dropped once"


def a_study(home: Path) -> Path:
    """A study from the template: three days to learn from, two held back, 4 rounds of 4 combinations."""
    assert main(["study", "new", "Deliveries", "--harness", str(HARNESS), "--template", "trade-off", "--app", sys.executable,
                 "--home", str(home)]) == 0
    root = home / "studies" / "deliveries"
    for sample in SAMPLES:
        shutil.copy(sample, root / "cases" / sample.name)
    study = load_study(root)
    study.training, study.test = ([f"cases/{p.name}" for p in group] for group in (SAMPLES[:3], SAMPLES[3:]))
    study.plan = {"auto": False, "children": 4, "generations": 4}
    save_study(study, root)
    return root


def test_a_study_from_the_template_ends_with_its_curve(tmp_path, capsys):
    root = a_study(tmp_path / "home")
    assert main(["study", "check", "deliveries", "--home", str(tmp_path / "home")]) == 0
    assert main(["study", "run", str(root), "--run-id", "r1"]) == 0
    run = root / "runs" / "r1"
    job = read_job(run)
    assert job["phase"] == "done" and job["final"]["tradeoff"] == "tradeoff.json" and job["search"]["generations"] == 4
    rows = list(read_jsonl(run / "runs.jsonl"))
    assert len(rows) == 1 + 4 * 4 and not any(row["last_failure"] for row in rows)
    document = json.loads((run / "tradeoff.json").read_text(encoding="utf-8"))
    curve = [point for point in document["points"] if point["on_curve"]]
    assert len(curve) >= 2
    gains = [(p["gain_pct"]["deliveries_per_hour"], p["gain_pct"]["cost"]) for p in curve]
    fastest, cheapest = max(gains), max(gains, key=lambda gain: gain[1])
    assert fastest[0] > cheapest[0] and fastest[1] < cheapest[1], "the two pull against each other"
    for one in zip(*gains):  # measured: 76 points on the deliveries per hour and 132 on the cost
        assert max(one) - min(one) > 10, "the curve spans both measures"
    assert all("waiting_h" in p["values"] and "km" in p["values"] for p in curve), "every measure is kept"
    book = json.loads((run / "work" / BALANCE_FILE).read_text(encoding="utf-8"))
    assert [book["rounds"][str(n)]["weights"]["deliveries_per_hour"] for n in (1, 2, 3)] == [0.95, 0.05, 0.5]
    assert set(book["view"]["front"]) == {p["id"] for p in curve}


def test_a_point_of_the_example_s_curve_is_picked_and_checked_end_to_end(tmp_path, capsys, monkeypatch):
    """The README's way: the study runs to its curve and waits; its bend is shown as a pick (`study pick --show`,
    which records nothing), refused while another session holds the claim on a pick's launch
    (`picks.launching`), then checked by `study pick` itself. Its launcher starts `python -m evolvekit.app.job
    STUDY RUN --pick ID`; here `jobs._launch` runs that in this process, as `tests/test_cli_study.py` does,
    while the study's claim is held. The run's verdict is that pick's, at the level its comparison was declared
    with. Measured on this machine: 11 to 14 s in all (the brief allows 60, not asserted), about 8 s of it the
    search and 6 s the pick's 48 held-back runs."""
    from evolvekit import confirm
    from evolvekit.app import job as job_process
    from evolvekit.app import jobs
    from evolvekit.harness import picks

    home = tmp_path / "home"
    root = a_study(home)
    assert main(["study", "run", str(root), "--run-id", "r1"]) == 0
    run = root / "runs" / "r1"
    assert read_job(run)["final"] == {"skipped": "no point of the trade-off has been checked", "tradeoff": "tradeoff.json"}
    document = json.loads((run / "tradeoff.json").read_text(encoding="utf-8"))
    bend = next(s["id"] for s in document["suggested"] if s["why"] == "the bend")
    assert bend != document["start"]["id"]

    capsys.readouterr()
    assert main(["study", "pick", "deliveries", bend, "--show", "--json", "--home", str(home)]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["id"] == bend and plan["pick"] == {"n": 1, "ordinal": 1, "allowed": 3, "finishes": False}
    assert "must_gain" in {role["role"] for role in plan["roles"].values()}
    assert not (root / "picks.json").exists(), "--show records nothing"

    claim = root / jobs.PICK_CLAIM
    claim.write_text("{}", encoding="utf-8")  # another session is launching a pick of this study
    monkeypatch.setattr(jobs, "_launch", lambda *a, **k: pytest.fail("nothing is launched"))
    assert main(["study", "pick", "deliveries", bend, "--json", "--home", str(home)]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == jobs.LAUNCHING.format(study="deliveries")
    assert not (root / "picks.json").exists() and read_job(run)["phase"] == "done", "the refusal wrote nothing"
    claim.unlink()

    launched = []

    def launch(home_, root_, run_dir, extra, **_how):
        assert claim.exists(), "the launch holds the study's claim"
        launched.append(extra)
        assert job_process.main([str(root_), run_dir.name, *extra]) == 0
        return 4242

    monkeypatch.setattr(jobs, "_launch", launch)
    assert main(["study", "pick", "deliveries", bend, "--home", str(home)]) == 0
    assert "started the check of pick 1 of 3 (run r1)" in capsys.readouterr().out.splitlines()
    assert launched == [["--pick", bend]] and not claim.exists()
    entry, = picks.entries(root)
    assert (entry["n"], entry["id"], entry["by"], entry["state"]) == (1, bend, "person", "done")
    assert entry["level"] == 1 - confirm.pick_alpha(2, 2), "two held-back cases: the stricter level"
    compared = json.loads((root / entry["comparison"]).read_text(encoding="utf-8"))
    assert compared["pick"]["level"] == entry["level"] and compared["looks"] in (1, 2)
    job = read_job(run)
    assert job["phase"] == "done" and job["final"]["pick"] == 1 and job["final"]["candidate"] == bend

    capsys.readouterr()
    main(["study", "verdict", "deliveries", "--json", "--home", str(home)])
    verdict = json.loads(capsys.readouterr().out)
    assert verdict["pick"] == 1 and verdict["decision"] in ("use", "keep", "worse")
    assert verdict["line"].split(":", 1)[0] == verdict["decision"].capitalize()
    assert verdict["picks"]["left"] == 2 and [used["id"] for used in verdict["picks"]["used"]] == [bend]
    assert f"{100 * entry['level']:g} %" in verdict["rule"], "the rule says its comparison's own level"


def test_the_three_measures_of_the_readme_compile_with_their_limit(tmp_path):
    readme = (HARNESS / "README.md").read_text(encoding="utf-8")
    goals = [yaml.safe_load(block) for block in re.findall(r"```yaml\n(.*?)```", readme, re.S)]
    two, goal = (block["goal"] for block in goals)
    assert goal["measures"][2] == {"kpi": "waiting_h", "direction": "lower", "at_worst": "20 %"}
    assert {"measures": goal["measures"][:2]} == two == yaml.safe_load((HARNESS / "templates" / "trade-off.yaml").read_text(encoding="utf-8"))["goal"]
    root = a_study(tmp_path / "home")
    path = root / "study.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump({**document, "goal": goal}, sort_keys=False), encoding="utf-8")
    study, harness = load_study(root), load_harness(HARNESS)
    assert study_problems(study, harness, root=root) == []
    raw, _ = compile_study(study, harness, Plan.fixed(), root=root)
    measures = build_config(raw, base_dir=root / "runs" / "r1").evaluate.score.measures
    assert [(m.kpi, m.positive, m.at_worst) for m in measures] == [
        ("deliveries_per_hour", True, None), ("cost", True, None), ("waiting_h", False, (0.2, True))]
    template = study_from_template(harness, "trade-off", "T")
    assert [m.kpi for m in template.measures] == [m.kpi for m in measures[:2]], "the template trades the first two"


def test_the_start_waits_so_that_a_share_of_it_can_be_given_up(planner):
    """`at_worst: "20 %"` is a share of the starting point's waiting, which must not be 0."""
    for sample in SAMPLES:
        drops = planner.plan(orders_of(sample), **START, seed=0)["drops"]
        assert any(d["waited_min"] > 60 for d in drops)


# -- the manual ------------------------------------------------------------------


def _part(path: Path, heading: str) -> str:
    """The section of a Markdown file under `heading`, up to the next of its level or above."""
    text = path.read_text(encoding="utf-8")
    level = len(heading) - len(heading.lstrip("#"))
    assert text.count(f"\n{heading}\n") == 1, f"{path.name}: {heading}"
    body = text.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"^#{{1,{level}}} ", body, maxsplit=1, flags=re.M)[0]


REFERENCE = ROOT / "docs" / "reference.md"


def test_the_manual_names_every_key_of_a_trade_off_and_all_that_does_not_go_with_it():
    said = _part(REFERENCE, "### A trade-off: `evaluate.score.measures`")
    for key in ("kpi", "direction", "positive", "says", "at_worst", "relative"):
        assert f"`{key}`" in said, key
    for refused in ("problem.tree", "search.reevaluate_best_every", "stop.target", "stop.epsilon", "stop.max_usd_since_improvement",
                    "stop.min_gain_per_usd", "private_inputs", "private_instances", "race", "evaluate.penalties", "normalize", "kept_kpis",
                    "evaluate.score.levels", "evaluate.score.weights"):
        assert f"`{refused}`" in said, refused
    assert "0.95" in said and "0.132" in said and "tradeoff_toys.py" in said
    for rate in ("8 %", "24 %"):
        assert f"about {rate}" not in said, "the rates of a score that is one number"
    for number in ("84.3", "75.9", "-0.0141", "-0.0374", "95.8", "86.8", "-0.0226", "-0.0420", "51.5", "41.8", "-0.0340", "92.7", "64.8", "+0.0229", "+0.0065", "28 of 30", "21 of 30"):
        assert number.replace("-", "−") in said and number.lstrip("+") in (ROOT / "benchmarks" / "tradeoff_toys.py").read_text(
            encoding="utf-8"), f"{number}: the benchmark's own"


def test_the_links_to_the_manual_s_trade_off_section_lead_there():
    def anchor(heading: str) -> str:
        return re.sub(r"[^a-z0-9 -]", "", heading.lstrip("# ").lower()).replace(" ", "-")

    anchors = {anchor(line) for line in REFERENCE.read_text(encoding="utf-8").splitlines() if line.startswith("#")}
    pages = [HARNESS / "README.md", *(ROOT / "docs").glob("*.md")]
    linked = {(page.name, target) for page in pages
              for target in re.findall(r"\((?:[./]*(?:docs/)?reference\.md)?#([^)]+)\)", page.read_text(encoding="utf-8"))
              if target.startswith(("a-trade-off", "a-run-that-trades"))}
    assert {target for _, target in linked} <= anchors
    section = _part(REFERENCE, "### A trade-off: `evaluate.score.measures`")
    own = set(re.findall(r"\(#([^)]+)\)", section))
    assert len(own) >= 5 and own <= anchors, own - anchors
    for page in ("README.md", "new-experiment.md", "app.md", "reference.md"):
        assert (page, "a-trade-off-evaluatescoremeasures") in linked, page


def test_what_an_agent_reads_names_the_goal_of_a_trade_off():
    shared = (ROOT / "evolvekit" / "skills" / "shared" / "evolvekit.md").read_text(encoding="utf-8")
    assert "`goal.measures`" in shared and "`at_worst`" in shared
    keys = [line for line in REFERENCE.read_text(encoding="utf-8").splitlines() if line.startswith("| `goal.measures` |")]
    assert len(keys) == 2, "the keys of a study.yaml and of a re-rank's goal file"
    assert "confirm" in _part(REFERENCE, "### A trade-off: `evaluate.score.measures`")
