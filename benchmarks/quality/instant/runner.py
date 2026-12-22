"""A made-up application with a known best (depth 30, rate 0.6, careful on), answered by a formula in this process."""

import json
import random

import evk_harness as evk


def read_case(path):
    with open(path, encoding="utf-8") as handle:
        return evk.Case({}, native=json.load(handle), summary="made up")


def solve(case, settings, time_limit_s, seed):
    size = case.native["size"]
    loss = abs(settings["depth"] - 30) / 30 + abs(settings["rate"] - 0.6) + (0.0 if settings["careful"] else 0.3)
    noise = random.Random("{}|{}|{}".format(size, seed, sorted(settings.items()))).gauss(0.0, 0.002)
    return {"cost": size * (1 + loss / 10) * (1 + noise)}


def solution_tables(case, solution):
    return {"summary": [solution]}


if __name__ == "__main__":
    evk.main(globals())
