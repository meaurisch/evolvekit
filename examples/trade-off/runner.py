"""The trade-off harness: a made-up delivery planner (kit/planner.py) behind the
harness SDK (evk_harness.py, beside this file).

There is nothing to install: the planner is part of the harness and runs in any
Python. This runner reads a day of orders into the `orders` table, plans it and
turns the plan into the `trips`, `drops` and `summary` tables.
"""

import json

import evk_harness as evk
from kit import planner

SETTINGS = {"vehicles": 5, "batch": 3.0, "detour": 0.25, "buffer_min": 4.0}
"""The planner's settings and their defaults, which harness.yaml declares."""


def read_case(path):
    with open(path, "r", encoding="utf-8") as handle:
        day = json.load(handle)
    if not isinstance(day, dict) or not isinstance(day.get("orders"), list) or not day["orders"]:
        raise ValueError("a day of deliveries is a JSON object with a list of `orders`")
    orders = [
        {"order_id": number, "x": float(o["x"]), "y": float(o["y"]), "size": float(o["size"]),
         "ready_min": float(o["ready_min"])}
        for number, o in enumerate(day["orders"], 1)
    ]
    return evk.Case({"orders": orders}, native=day, summary="{} orders".format(len(orders)))


def solve(case, settings, time_limit_s, seed):
    chosen = dict(SETTINGS, **settings)
    return planner.plan(case.tables["orders"], seed=seed, **chosen)


def solution_tables(case, solution):
    summary = {name: solution[name] for name in ("deliveries", "day_hours", "km", "cost")}
    return {"trips": solution["trips"], "drops": solution["drops"], "summary": [summary]}


def discover():
    return {"version": planner.__version__, "settings": {name: {"default": value} for name, value in SETTINGS.items()}}


if __name__ == "__main__":
    evk.main(globals())
