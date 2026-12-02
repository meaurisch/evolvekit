"""Regenerate the samples: made-up days of deliveries around a depot at (0, 0).

    python examples/trade-off/samples/make_samples.py

Seeded, so the files it writes are always the same.
"""

import json
import math
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIZES = {"monday-24": 24, "tuesday-28": 28, "wednesday-32": 32, "thursday-36": 36, "friday-40": 40}


def main() -> None:
    for index, (name, count) in enumerate(SIZES.items()):
        rng = random.Random(9100 + index)
        orders = []
        for _ in range(count):
            away, angle = rng.uniform(2.0, 11.0), rng.uniform(0.0, 2.0 * math.pi)
            orders.append({"x": round(away * math.cos(angle), 2), "y": round(away * math.sin(angle), 2),
                           "size": round(rng.uniform(0.5, 1.6), 1), "ready_min": round(rng.uniform(0.0, 90.0))})
        text = json.dumps({"name": name, "orders": orders}, indent=1)
        (HERE / f"{name}.json").write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
