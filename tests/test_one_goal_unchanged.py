"""A study of one goal proposes what it proposed before the two-goal search change.

`data/one_goal_proposals_master_3f43447.json` holds every combination three seeded one-goal runs proposed
(operator and settings, in the order the archive holds them), recorded by running this same toy study on master
at 3f43447, before the change. A change to the one-goal search fails this test. All data is made up.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_tradeoff_search import World, a_config, a_run

RECORDED = Path(__file__).parent / "data" / "one_goal_proposals_master_3f43447.json"
ONE_GOAL = {"objective": "cost", "direction": "minimize"}


def proposals(tmp_path, seed):
    driver, _ = a_run(tmp_path, config=a_config(tmp_path, generations=6, score=ONE_GOAL, search={"seed": seed}))
    return [[c.operator, {k: (round(v, 6) if isinstance(v, float) else v) for k, v in c.params.items()}]
            for c in driver.archive if c.params]


@pytest.mark.parametrize("seed", ["1", "4", "9"])
def test_a_study_of_one_goal_proposes_what_master_proposed(seed, tmp_path, monkeypatch):
    World().install(monkeypatch)
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))[seed]
    assert len(recorded) == 37
    assert proposals(tmp_path, int(seed)) == recorded
