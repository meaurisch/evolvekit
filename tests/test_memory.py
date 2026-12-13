"""What finished studies learned (`evolvekit/harness/memory.py`), on made-up runs."""

from __future__ import annotations

import functools
import json
import math
import random
import shutil
from pathlib import Path
from statistics import fmean

import pytest
import yaml
from _strength import reps
from test_app_results import finished_run

from evolvekit.app.store import Home
from evolvekit.harness import memory
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.study import load_study

STARTS = {"neighbours": 8, "restart_after": 2000, "accept_worse": 0.0, "init": "random"}


def finished(home, docs, name, *, decision, best=None, importance=None, finished_at, start=None, template="tune",
             run="r1", mean=4.2) -> Path:
    """A study of the demo tour with one finished run; `docs` gets the run's status document."""
    slug = home.create_study("demo-tour", template, name)
    root = home.studies_dir / slug
    run_dir = root / "runs" / run
    finished_run(run_dir, decision=decision, mean=mean, started=f"{finished_at}T00:00:00+00:00")
    best, importance, start = best or {}, importance or {}, {**STARTS, **(start or {})}
    rows = [json.loads(line) for line in (run_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    rows[1]["params"] = {**rows[1]["params"], **best}
    (run_dir / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    items = [{"name": n, "default": start.get(n), "best": best.get(n),
              "importance": {"value": importance[n][0] if n in importance else None,
                             "n": importance[n][1] if n in importance else 0,
                             # (value, n, p); a pair is a status item from before A4.3, without `p`
                             **({"p": importance[n][2]} if len(importance.get(n, ())) > 2 else {})}}
             for n in [*importance, *[b for b in best if b not in importance]]]
    docs[run_dir] = {"parameters": {"available": True, "items": items}}
    return root


def again(root, **kw):
    shutil.rmtree(root / "runs" / "r1" / "confirm")
    finished_run(root / "runs" / "r1", started="2026-10-01T00:00:00+00:00", **kw)


def test_importance_pools_only_studies_whose_correlation_beat_chance(tmp_path):
    """Decision 2 (A4.3, S9): a setting's strength is shown when its studies' permutation p's,
    combined by Fisher's rule, are under 0.1; it is then the mean |rho| over every study with at
    least five fully evaluated combinations, not only over those that beat chance on their own."""
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "One", decision="keep", importance={"neighbours": (0.6, 20, 0.01), "init": (0.3, 20, 0.5)},
             finished_at="2026-10-01")
    finished(home, docs, "Two", decision="keep", importance={"neighbours": (0.2, 20, 0.4), "init": (0.4, 20, 0.3)},
             finished_at="2026-10-08")
    finished(home, docs, "Three", decision="keep", importance={"neighbours": (0.9, 3, 0.001)}, finished_at="2026-10-15")
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    n = got["settings"]["neighbours"]
    assert n["tuned_in"] == 3 and n["importance"] == pytest.approx(0.4) and n["importance_n"] == 2
    assert n["importance_of"] == 2, "the study of three combinations is too small to count"
    assert n["importance_p"] == pytest.approx(0.004 * (1 - math.log(0.004)))  # Fisher's rule, two studies
    init = got["settings"]["init"]
    assert init["importance"] is None and init["importance_n"] == 0 and init["importance_of"] == 2
    assert init["importance_p"] >= memory.IMPORTANCE_P == 0.1
    assert [s["name"] for s in got["studies"]] == ["One", "Two", "Three"]


def test_a_status_item_from_before_the_permutation_p_counts_as_not_shown(tmp_path):
    """Legacy split: an item without `importance.p` joins Fisher's rule as p = 1 -- it is counted, and
    it tells nothing from chance."""
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "One", decision="keep", importance={"neighbours": (0.6, 20)}, finished_at="2026-10-01")
    n = memory.learned(home, "demo-tour", document_of=docs.get)["settings"]["neighbours"]
    assert n["importance"] is None and n["importance_of"] == 1 and n["importance_p"] == pytest.approx(1.0)
    assert memory._combined_p([0.01, None]) == pytest.approx(memory._combined_p([0.01, 1.0]))
    assert memory._combined_p([]) is None


def test_a_setting_no_study_could_tell_from_chance_is_not_reranked(tmp_path):
    """Three studies, the template tunes `recommended`: restart_after went with the measure most
    strongly (0.9) but never beat chance, so it keeps the harness's rank order behind the settings
    with a strength."""
    home, docs = Home(tmp_path / "my home"), {}
    shown = {"accept_worse": (0.7, 20, 0.01), "init": (0.6, 20, 0.02), "neighbours": (0.5, 20, 0.03),
             "restart_after": (0.9, 20, 0.6)}
    finished(home, docs, "Spring", decision="use", best={"neighbours": 12}, importance=shown, finished_at="2026-10-01")
    finished(home, docs, "Summer", decision="keep", importance=shown, finished_at="2026-10-08")
    finished(home, docs, "Autumn", decision="keep", importance=shown, finished_at="2026-10-15")
    facts = memory.learned(home, "demo-tour", document_of=docs.get)["settings"]
    assert facts["restart_after"]["importance"] is None and facts["restart_after"]["importance_of"] == 3
    slug = home.create_study("demo-tour", "tune", "Winter")
    winter = home.study_root(slug)
    warmed, _ = memory.warm_start(home, load_harness(winter / "harness"), load_study(winter), document_of=docs.get)
    assert warmed.warm.ranked == ["accept_worse", "init", "neighbours", "restart_after"]


@functools.cache
def _null_studies(trials: int = 2000, studies: int = 3, rows: int = 8) -> tuple:
    """`trials` sets of `studies` null studies of `rows` ranked rows (independent value and score),
    each as (|rho|, p) through `status._permutation_p`; random.Random(99003), a seed of its
    own (the builder check drew 20261114: Fisher 8.50 % +- 0.62, the design's rule 25.65 % +- 0.98)."""
    from evolvekit import stats, status

    rng = random.Random(99003)
    out = []
    for _ in range(trials):
        one = []
        for _ in range(studies):
            xs = [rng.random() for _ in range(rows)]
            ys = [rng.gauss(0.0, 1.0) for _ in range(rows)]
            one.append((abs(stats.spearman(xs, ys)), status._permutation_p(xs, ys)))
        out.append(tuple(one))
    return tuple(out)


def test_a_setting_that_does_nothing_is_shown_in_about_8_percent_after_three_studies():
    """The product's rule (decision 2): three null studies of 8 rows each through status._permutation_p
    and `memory._pooled` (Fisher's combined p < 0.1); 2000 seeded trials. Measured 7.10 % +- 0.57;
    asserts [5.0, 11.0] %."""
    trials = _null_studies()
    shown = sum(memory._pooled([(r, 20, p) for r, p in one])["importance"] is not None for one in trials)
    rate = shown / len(trials)
    print(f"null setting shown after three studies (Fisher): {rate:.2%} +- {math.sqrt(rate * (1 - rate) / len(trials)):.2%}")
    assert 0.05 <= rate <= 0.11


def test_under_the_designs_rule_a_setting_that_does_nothing_would_be_shown_in_about_26_percent_after_three_studies():
    """The design's rule, kept as a measured comparison (decision 2 departs from it): pool |rho| over
    the studies whose own p < 0.1. Same 2000 seeded trials as the Fisher test. Measured
    23.95 % +- 0.95, the pooled |rho| when shown 0.74 (a real rho = 0.5 setting's is 0.77, builder
    check); asserts [22, 30] %."""
    trials = _null_studies()
    pooled = [[r for r, p in one if p < memory.IMPORTANCE_P] for one in trials]
    shown = [fmean(rs) for rs in pooled if rs]
    rate = len(shown) / len(trials)
    print(f"null setting shown after three studies (design's rule): {rate:.2%} +- "
          f"{math.sqrt(rate * (1 - rate) / len(trials)):.2%}; pooled |rho| when shown {fmean(shown):.2f}")
    assert 0.22 <= rate <= 0.30
    assert fmean(shown) > 0.6, "what it would rank: noise as strong as a real effect"


@pytest.mark.slow
@pytest.mark.stats
def test_a_setting_that_does_nothing_in_lineage_shaped_searches_is_shown_in_about_10_percent_after_three_studies():
    """Decision 16 on the product's path: three lineage-shaped null studies (`test_status.lineage_rows`,
    10 rounds of 8) read through `status._importance` and pooled by `memory._pooled`; 1000 seeded trials
    (random.Random(20261118)). Measured 10.0 % +- 0.95 (under the earlier moved-only reading 7.9 % +- 0.85);
    asserts [7, 13.5] %. The 1000 trials run under EVOLVEKIT_TEST_STRENGTH=full; the quick count is 450,
    at which the band's near edge (3 points from 10 %) is still more than 2 SE (1.4 points) away."""
    from test_status import lineage_importance, lineage_rows

    rng, trials = random.Random(20261118), reps(1000, 450)
    shown = 0
    for _ in range(trials):
        studies = [lineage_importance(lineage_rows(rng)) for _ in range(3)]
        shown += memory._pooled([(s["value"], s["n"], s["p"]) for s in studies])["importance"] is not None
    rate = shown / trials
    print(f"null setting shown after three lineage studies (Fisher): {rate:.2%} +- {math.sqrt(rate * (1 - rate) / trials):.2%}")
    assert 0.07 <= rate <= 0.135


def test_winners_only_from_use_studies(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "Spring", decision="use", best={"neighbours": 12}, finished_at="2026-10-01")
    finished(home, docs, "Summer", decision="keep", best={"neighbours": 20}, finished_at="2026-10-08")
    n = memory.learned(home, "demo-tour", document_of=docs.get)["settings"]["neighbours"]
    assert n["winners"] == [{"value": 12, "study": "spring", "finished_at": "2026-10-01T00:12:00+00:00"}]
    assert n["direction"] == "up", "from the starting value 8"


def test_direction_mixed_and_none(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "Spring", decision="use", best={"neighbours": 12, "init": "nearest"}, finished_at="2026-10-01")
    finished(home, docs, "Summer", decision="use", best={"neighbours": 5, "init": "random"}, finished_at="2026-10-08")
    got = memory.learned(home, "demo-tour", document_of=docs.get)["settings"]
    assert got["neighbours"]["direction"] == "mixed"
    assert got["init"]["direction"] is None and len(got["init"]["winners"]) == 2


def test_learned_says_where_the_searches_leaned(tmp_path):
    """Persona p4, H4: after three studies with no winner the planner had nothing to try. `leaned` is
    the median of the settings studies' search-best values (the most common value of a choice; none on
    a tie), whatever their verdicts; a code study's best never counts."""
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "One", decision="keep", best={"neighbours": 4, "init": "nearest", "accept_worse": 0.02},
             finished_at="2026-10-01")
    finished(home, docs, "Two", decision="keep", best={"neighbours": 12, "init": "nearest", "accept_worse": 0.04},
             finished_at="2026-10-08")
    finished(home, docs, "Three", decision="use", best={"neighbours": 5, "init": "random"}, finished_at="2026-10-15")
    finished(home, docs, "Code", decision="keep", best={"neighbours": 30, "init": "random"}, finished_at="2026-10-20",
             template="faster")
    got = memory.learned(home, "demo-tour", document_of=docs.get)["settings"]
    assert got["neighbours"]["leaned"] == 5
    assert got["init"]["leaned"] == "nearest"
    assert got["accept_worse"]["leaned"] == pytest.approx(0.03)


def test_learned_leans_nowhere_on_a_tie_or_with_no_best(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "One", decision="keep", best={"neighbours": 4, "init": "nearest"},
             importance={"restart_after": (0.3, 20)}, finished_at="2026-10-01")
    finished(home, docs, "Two", decision="keep", best={"neighbours": 7, "init": "random"}, finished_at="2026-10-08")
    got = memory.learned(home, "demo-tour", document_of=docs.get)["settings"]
    assert got["init"]["leaned"] is None, "one each way: no lean"
    assert got["neighbours"]["leaned"] == 4, "a whole-number setting: the lower middle of an even count"
    assert got["restart_after"]["leaned"] is None, "no search-best value"


def test_learned_ignores_settings_the_harness_no_longer_has(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    root = finished(home, docs, "Depot spring", decision="use", best={"neighbours": 12, "old_knob": 3}, finished_at="2026-10-01")
    pinned = yaml.safe_load((root / "harness" / "harness.yaml").read_text(encoding="utf-8"))
    pinned["version"] = "1.0.0"
    pinned["settings"]["old_knob"] = {"type": "int", "low": 1, "high": 9, "default": 2, "label": "Old knob"}
    pinned["settings"]["neighbours"]["high"] = 20
    (root / "harness" / "harness.yaml").write_text(yaml.safe_dump(pinned, sort_keys=False), encoding="utf-8")
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert "old_knob" not in got["settings"]
    assert got["settings"]["neighbours"]["winners"] == [] and got["settings"]["neighbours"]["tuned_in"] == 0
    assert got["notes"] == ["old_knob (in Depot spring) is not a setting of Demo tour 1.1.0 any more: left out",
                            "neighbours: its range changed since Depot spring (2–20, now 2–30): that study's figures are left out"]


def test_learned_lists_code_studies_and_bakeoffs_without_settings_facts(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "Faster", decision="use", best={"neighbours": 30}, finished_at="2026-10-01", template="faster")
    root = finished(home, docs, "Branches", decision="keep", best={"neighbours": 25}, finished_at="2026-10-08")
    job = json.loads((root / "runs" / "r1" / "job.json").read_text(encoding="utf-8"))
    job["bakeoff"] = [{"ref": "a"}]
    (root / "runs" / "r1" / "job.json").write_text(json.dumps(job), encoding="utf-8")
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert [(s["name"], s["kind"]) for s in got["studies"]] == [("Faster", "code"), ("Branches", "bakeoff")]
    assert got["studies"][0]["decision"] == "use" and got["studies"][1]["decision"] != "use"
    assert got["studies"][0]["line"]
    assert got["settings"] == {}


def test_learned_takes_each_studys_newest_done_run(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    root = finished(home, docs, "Tours", decision="use", best={"neighbours": 12}, finished_at="2026-10-01", run="r1")
    for run, decision, day in (("r2", "keep", "2026-10-02"), ("r3", "use", "2026-10-03")):
        finished_run(root / "runs" / run, decision=decision, started=f"{day}T00:00:00+00:00")
        docs[root / "runs" / run] = docs[root / "runs" / "r1"]
    job = json.loads((root / "runs" / "r3" / "job.json").read_text(encoding="utf-8"))
    job["phase"] = "stopped"
    (root / "runs" / "r3" / "job.json").write_text(json.dumps(job), encoding="utf-8")
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert [(s["run"], s["decision"]) for s in got["studies"]] == [("r2", "keep")]
    assert got["settings"]["neighbours"]["winners"] == []


def test_learned_empty_home(tmp_path):
    assert memory.learned(Home(tmp_path / "my home"), "demo-tour") == {"studies": [], "settings": {}, "notes": []}


def test_archived_included_and_trash_excluded(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    kept = finished(home, docs, "Kept", decision="keep", importance={"neighbours": (0.5, 20)}, finished_at="2026-10-01")
    gone = finished(home, docs, "Gone", decision="keep", importance={"neighbours": (0.5, 20)}, finished_at="2026-10-02")
    home.set_archived(kept.name, True)
    home.delete_study(gone.name)
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert [s["name"] for s in got["studies"]] == ["Kept"]


def test_damaged_run_folder_is_skipped(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "Fine", decision="keep", importance={"neighbours": (0.5, 20)}, finished_at="2026-10-01")
    root = finished(home, docs, "Broken", decision="keep", finished_at="2026-10-02")
    (root / "runs" / "r1" / "job.json").write_text("{ garbage", encoding="utf-8")
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert [s["name"] for s in got["studies"]] == ["Fine"]


def test_words_follow_a_changed_run_and_a_failed_read_is_not_kept(tmp_path, monkeypatch):
    from evolvekit.app import verdict

    home, docs = Home(tmp_path / "my home"), {}
    root = finished(home, docs, "Tours", decision="use", finished_at="2026-10-01")
    assert memory.learned(home, "demo-tour", document_of=docs.get)["studies"][0]["decision"] == "use"
    again(root, decision="keep")
    assert memory.learned(home, "demo-tour", document_of=docs.get)["studies"][0]["decision"] == "keep"
    real = verdict.build_verdict
    monkeypatch.setattr(verdict, "build_verdict", lambda *a, **k: (_ for _ in ()).throw(OSError("locked")))
    again(root, decision="use", mean=7.0)
    assert memory.learned(home, "demo-tour", document_of=docs.get)["studies"][0]["decision"] == ""
    monkeypatch.setattr(verdict, "build_verdict", real)
    assert memory.learned(home, "demo-tour", document_of=docs.get)["studies"][0]["decision"] == "use"


@pytest.mark.parametrize("edit, note", [
    (lambda s: s["neighbours"].update(type="float"),
     "neighbours: its type changed since Old (float, now int): that study's figures are left out"),
    (lambda s: s["restart_after"].update(log=False),
     "restart_after: its scale changed since Old (linear, now log): that study's figures are left out"),
    (lambda s: s["init"].update(choices=["random", "nearest", "greedy"]),
     "init: its choices changed since Old (random, nearest, greedy, now random, nearest): that study's figures are left out"),
])
def test_type_scale_and_choice_changes_leave_the_figures_out(tmp_path, edit, note):
    home, docs = Home(tmp_path / "my home"), {}
    root = finished(home, docs, "Old", decision="use", finished_at="2026-10-01",
                    best={"neighbours": 12, "restart_after": 5000, "init": "random"})
    pinned = yaml.safe_load((root / "harness" / "harness.yaml").read_text(encoding="utf-8"))
    edit(pinned["settings"])
    (root / "harness" / "harness.yaml").write_text(yaml.safe_dump(pinned, sort_keys=False), encoding="utf-8")
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert got["notes"] == [note]


@pytest.mark.parametrize("decision, mean", [("single", 4.2), ("worse", -3.0), ("keep", 0.0)])
def test_no_winner_unless_the_verdict_says_use(tmp_path, decision, mean):
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "Tours", decision=decision, best={"neighbours": 12}, finished_at="2026-10-01", mean=mean)
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert got["studies"][0]["decision"] != "use"
    assert got["settings"]["neighbours"]["winners"] == []


def test_data_changes_in_the_status_items_are_not_settings(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    root = finished(home, docs, "Both", decision="use", best={"neighbours": 12, "stop_weight": 1.5}, finished_at="2026-10-01")
    study = yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))
    study.setdefault("vary", {})["data"] = {"stop_weight": {"lever": "weights", "mode": "scale", "low": 1, "high": 2, "start": 1}}
    (root / "study.yaml").write_text(yaml.safe_dump(study, sort_keys=False), encoding="utf-8")
    shutil_copy = root / "runs" / "r1" / "study.yaml"
    shutil_copy.write_text(yaml.safe_dump(study, sort_keys=False), encoding="utf-8")
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert "stop_weight" not in got["settings"] and got["notes"] == []


def test_a_study_that_trades_measures_is_listed_and_adds_up_nothing(tmp_path):
    """Its "best" is the first at equal weights, which nobody chose: no lean, no strength, and no study
    that came after a winner."""
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "One", decision="use", best={"neighbours": 4}, importance={"neighbours": (0.6, 20, 0.01)},
             finished_at="2026-10-01")
    alone = memory.learned(home, "demo-tour", document_of=docs.get)["settings"]
    root = finished(home, docs, "Traded", decision="keep", best={"neighbours": 40}, importance={"neighbours": (0.9, 20, 0.001)},
                    finished_at="2026-10-08")
    slug = home.create_study("demo-tour", "tune", "Next")
    study, weight = load_study(home.study_root(slug)), {}
    for traded in (False, True):
        if traded:
            path = root / "study.yaml"
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            raw["goal"] = {"measures": [{"kpi": "tour_length", "direction": "lower"}, {"kpi": "longest_leg", "direction": "lower"}]}
            for target in (path, root / "runs" / "r1" / "study.yaml"):
                target.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        weight[traded] = memory.priors_for(home, study, slug=slug, document_of=docs.get)["neighbours"]["studies_since"]
    assert weight == {False: 1, True: 0}
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    assert got["settings"] == alone and alone["neighbours"]["leaned"] == 4
    (listed,) = [s for s in got["studies"] if s["name"] == "Traded"]
    assert listed["kind"] == "settings" and listed["not_run"] is False, "its search did run"


def test_a_study_whose_search_did_not_run_is_listed_and_adds_up_nothing(tmp_path):
    """Persona p5 fix round 1, I2: a run that stopped before its first round "found" the starting point; it
    stays in the studies with its line, and is no study that tuned, ranked or leaned anywhere."""
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "One", decision="keep", best={"neighbours": 4}, importance={"neighbours": (0.6, 20, 0.01)},
             finished_at="2026-10-01")
    root = finished(home, docs, "Idle", decision="keep", best={"neighbours": 8}, importance={"neighbours": (0.1, 20)},
                    finished_at="2026-10-08")
    job_path = root / "runs" / "r1" / "job.json"
    job = json.loads(job_path.read_text(encoding="utf-8"))
    job["search"] = {"generations": 0, "aborted": False, "stop_reason": "time limit: …"}
    job["final"] = {"skipped": "the search did not run: there was not enough time left for its first round",
                    "not_run": True}
    job_path.write_text(json.dumps(job), encoding="utf-8")
    got = memory.learned(home, "demo-tour", document_of=docs.get)
    idle = next(s for s in got["studies"] if s["name"] == "Idle")
    assert idle["line"].startswith("The search did not run") and idle["not_run"] is True
    n = got["settings"]["neighbours"]
    assert n["tuned_in"] == 1 and n["importance"] == pytest.approx(0.6) and n["leaned"] == 4


# -- the prior: what it decays for, and how alike the cases are (A4.3, S11) ----


def _tunes_only(root, *names) -> None:
    """The study (and so its runs, which keep no copy here) tunes `names` alone; the rest at their defaults."""
    study = yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))
    study["vary"]["settings"] = {n: ("tune" if n in names else "default") for n in study["vary"]["settings"]}
    (root / "study.yaml").write_text(yaml.safe_dump(study, sort_keys=False), encoding="utf-8")


def _job(root, **changes) -> None:
    path = root / "runs" / "r1" / "job.json"
    job = json.loads(path.read_text(encoding="utf-8"))
    job.update(changes)
    path.write_text(json.dumps(job), encoding="utf-8")


def _new_study(home, name="Winter"):
    slug = home.create_study("demo-tour", "tune", name)
    return slug, load_study(home.study_root(slug))


def test_the_prior_decays_only_for_settings_studies_that_tuned_the_setting(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "A", decision="use", best={"neighbours": 12, "restart_after": 13000}, finished_at="2026-10-01")
    b = finished(home, docs, "B", decision="keep", best={"restart_after": 9000}, finished_at="2026-10-08")
    _tunes_only(b, "restart_after")
    finished(home, docs, "C", decision="keep", best={"neighbours": 30}, finished_at="2026-10-15", template="faster")
    d = finished(home, docs, "D", decision="keep", best={"neighbours": 25}, finished_at="2026-10-22")
    _job(d, bakeoff=[{"ref": "a"}])
    e = finished(home, docs, "E", decision="keep", best={"neighbours": 8}, finished_at="2026-10-29")
    _job(e, search={"generations": 0, "aborted": False, "stop_reason": "time limit: …"},
         final={"skipped": "the search did not run", "not_run": True})
    f = finished(home, docs, "F", decision="keep", best={"neighbours": 20, "restart_after": 5000},
                 finished_at="2026-11-05")
    _job(f, per_group=True)
    assert [(s["name"], s["kind"], s["not_run"]) for s in memory.learned(home, "demo-tour", document_of=docs.get)["studies"]] \
        == [("A", "settings", False), ("B", "settings", False), ("C", "code", False), ("D", "bakeoff", False),
            ("E", "settings", True), ("F", "per_group", False)]
    slug, study = _new_study(home)
    got = memory.priors_for(home, study, slug=slug, document_of=docs.get)
    assert got == {"neighbours": {"value": 12, "weight": 0.5, "studies_since": 0, "similarity": 1.0, "left_out": []},
                   "restart_after": {"value": 13000, "weight": 0.25, "studies_since": 1, "similarity": 1.0,
                                     "left_out": []}}, \
        "only B tuned restart_after since A; C is a code study, D a bake-off, E did not search, F per group"


def test_the_prior_shrinks_for_unlike_cases(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    won = finished(home, docs, "A", decision="use", best={"neighbours": 12}, finished_at="2026-10-01")
    slug, study = _new_study(home)
    new = home.study_root(slug)
    # four cases a study, sd 1, sampling correction 1: a shift of sqrt(2) is d² = 1, of 3 is d² = 8
    base = [9.0, 9.0, 11.0, 11.0]

    def cases(shift, fleet=3.0):
        return {f"c{i}": {"mean_x": v + shift, "mean_fleet": fleet} for i, v in enumerate(base)}

    alike, one_sd, far = cases(0.0), cases(math.sqrt(2.0), fleet=5.0), cases(3.0)
    seen = []

    def features(of_new):
        def read(root, s):
            seen.append(Path(root))
            return of_new if Path(root) == new else (alike if Path(root) == won else None)
        return read

    def prior(of_new):
        return memory.priors_for(home, study, slug=slug, document_of=docs.get, features=features(of_new)).get("neighbours")

    assert prior(alike) == {"value": 12, "weight": 0.5, "studies_since": 0, "similarity": 1.0,
                            "left_out": ["mean_fleet"]}
    assert sorted(seen) == sorted([won, new]), "the winner's cases against the new study's, each read once"
    shrunk = prior(one_sd)
    assert shrunk["weight"] == pytest.approx(0.5 * math.exp(-0.5)) and shrunk["similarity"] == round(math.exp(-0.5), 3)
    assert shrunk["left_out"] == ["mean_fleet"], "a fixed fleet size that differs is named, and drops nothing"
    assert prior(None) == {"value": 12, "weight": 0.5, "studies_since": 0, "similarity": 1.0, "left_out": []}, \
        "no cases kept on one side: no shrink"
    assert prior(far) is None, "a factor that takes the weight under 0.05 drops the prior"
    assert memory.priors_for(home, study, document_of=docs.get)["neighbours"]["similarity"] == 1.0, \
        "without the study's folder name there is nothing to compare: no shrink"


def test_the_new_studys_features_are_read_only_when_a_winner_needs_them(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "A", decision="keep", best={"neighbours": 12}, finished_at="2026-10-01")
    slug, study = _new_study(home)

    def never(root, s):
        raise AssertionError("no use study: nothing to compare the cases with")

    assert memory.priors_for(home, study, slug=slug, document_of=docs.get, features=never) == {}
    finished(home, docs, "B", decision="use", best={"neighbours": 12, "restart_after": 13000}, finished_at="2026-10-08")
    reads = []
    got = memory.priors_for(home, study, slug=slug, document_of=docs.get,
                            features=lambda root, s: reads.append(Path(root)))
    assert set(got) == {"neighbours", "restart_after"} and reads == [home.study_root(slug)], \
        "the new study's features once; with none there, the winner's are not read either"


# -- the study that started from the harness defaults (A4.3c, S11) ------------


def _edit(root, change) -> None:
    study = yaml.safe_load((root / "study.yaml").read_text(encoding="utf-8"))
    change(study)
    (root / "study.yaml").write_text(yaml.safe_dump(study, sort_keys=False), encoding="utf-8")


def test_the_defaults_study_is_the_latest_settings_study_that_started_from_the_harness_defaults(tmp_path):
    home, docs = Home(tmp_path / "my home"), {}
    first = finished(home, docs, "A", decision="use", finished_at="2026-10-01")
    second = finished(home, docs, "B", decision="keep", finished_at="2026-10-08")
    warm = finished(home, docs, "C", decision="use", finished_at="2026-10-15")
    _edit(warm, lambda s: s.update(warm={"from": "a", "run": "r1", "at": "2026-10-01T00:00:00+00:00"}))
    started = finished(home, docs, "D", decision="keep", finished_at="2026-10-22")
    _edit(started, lambda s: s["vary"]["settings"].update(neighbours={"tune": True, "start": 10}))
    fixed = finished(home, docs, "E", decision="keep", finished_at="2026-10-29")
    _edit(fixed, lambda s: s["vary"]["settings"].update(neighbours={"fixed": 10}))
    finished(home, docs, "F", decision="use", finished_at="2026-11-01", template="faster")
    not_run = finished(home, docs, "G", decision="keep", finished_at="2026-11-02")
    _job(not_run, search={"generations": 0, "aborted": False, "stop_reason": "time limit: …"},
         final={"skipped": "the search did not run", "not_run": True})
    per_group = finished(home, docs, "H", decision="keep", finished_at="2026-11-03")
    _job(per_group, per_group=True)
    slug, study = _new_study(home)
    cases = [home.study_root(slug) / case for case in study.test]
    got = memory.defaults_study(home, study, cases)
    assert got is not None and got[0].root == second, \
        "C was warm-started, D set a start by hand, E fixed a setting, F is a code study, G did not search, H per group"
    assert got[1] == second / "runs" / "r1" / "confirm" / "final" / "results.json"
    (got[1]).unlink()
    assert memory.defaults_study(home, study, cases)[0].root == first, "a study without its final check's runs is passed over"
    (first / "runs" / "r1" / "confirm" / "final" / "results.json").unlink()
    assert memory.defaults_study(home, study, cases) is None


def test_the_warm_chain_counts_a_study_it_cannot_see(tmp_path):
    """Decision 15c: a study on the way that is gone (deleted, in the trash) or not finished might
    have come from the defaults study: it counts as the chain, so the line is not measured."""
    from evolvekit.harness.study import Warm

    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "A", decision="use", finished_at="2026-10-01")
    other = finished(home, docs, "B", decision="use", finished_at="2026-10-08")
    _edit(other, lambda s: s["vary"]["settings"].update(neighbours={"tune": True, "start": 10}))
    slug, study = _new_study(home)

    def warm(from_slug):
        return Warm(from_slug=from_slug, run="r1", at="2026-10-08T00:00:00+00:00")

    study.warm = warm("a")
    assert memory.in_warm_chain(home, study, "a")
    study.warm = warm("b")
    assert not memory.in_warm_chain(home, study, "a"), "B started from a value set by hand: its chain ends there"
    _edit(other, lambda s: s.update(warm={"from": "a", "run": "r1", "at": "2026-10-01T00:00:00+00:00"}))
    assert memory.in_warm_chain(home, study, "a"), "through B, warm-started from A"
    study.warm = warm("gone")
    assert memory.in_warm_chain(home, study, "a"), "a study it cannot see counts as the chain"
    shutil.rmtree(other / "runs")
    study.warm = warm("b")
    assert memory.in_warm_chain(home, study, "a"), "an unfinished study too"


def test_the_warm_chain_names_the_study_it_cannot_see_so_the_line_says_why(tmp_path):
    """Pre-merge testing: a chain that may run through `slug` only because a study on the way cannot
    be seen says so: the defaults line then names that, never "<slug> chose this study's starting
    point", which would assert a chain that may not exist."""
    from evolvekit.harness.execute import chain_words, defaults_line, unseen_words
    from evolvekit.harness.study import Warm

    home, docs = Home(tmp_path / "my home"), {}
    finished(home, docs, "A", decision="use", finished_at="2026-10-01")
    other = finished(home, docs, "B", decision="use", finished_at="2026-10-08")
    _edit(other, lambda s: s.update(warm={"from": "a", "run": "r1", "at": "2026-10-01T00:00:00+00:00"}))
    slug, study = _new_study(home)
    study.warm = Warm(from_slug="b", run="r1", at="2026-10-08T00:00:00+00:00")
    assert memory.warm_chain_unseen(home, study, "a") is None, "A is reached through B: seen all the way"
    study.warm = Warm(from_slug="a", run="r1", at="2026-10-08T00:00:00+00:00")
    assert memory.warm_chain_unseen(home, study, "a") is None
    study.warm = Warm(from_slug="gone", run="r1", at="2026-10-08T00:00:00+00:00")
    assert memory.warm_chain_unseen(home, study, "a") == "gone"

    seen = defaults_line(object(), "use", name="Depot summer", reuses=True)
    assert seen == {"measured": False, "why": chain_words("Depot summer"), "reuses": True}
    gap = defaults_line(object(), "use", name="Depot summer", reuses=True, unseen="gone")
    assert gap == {"measured": False, "why": unseen_words("gone"), "reuses": True}
    assert "Depot summer" not in gap["why"] and "(gone)" in gap["why"]
