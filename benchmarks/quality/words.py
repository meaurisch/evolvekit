"""The file of `measure.py` in plain words."""

from __future__ import annotations

from typing import Any

HARDEST = 5


def seconds(value: float) -> str:
    return f"{value:.2f} s" if value >= 1 else f"{value * 1000:.1f} ms"


def megabytes(value: float) -> str:
    return f"{value / 1e6:.1f} MB"


def _table(rows: list[tuple[str, str]]) -> list[str]:
    wide = max((len(says) for says, _ in rows), default=0)
    return [f"  {says:<{wide}}  {value}" for says, value in rows]


def text(document: dict[str, Any]) -> str:
    code, settings = document["code"], document["settings"]
    which = f"evolvekit {code['version'] or ''}".strip() + (f", commit {code['commit'][:7]}" if code["commit"] else "")
    lines = [f"{which}{' with changes' if code['changed'] else ''}, in {code['folder']}",
             f"measured in {document['seconds']:.0f} s"]
    if settings["quick"]:
        lines.append("QUICK: every job ran once. These numbers are not for comparing.")
    found = document["complexity"]
    if found:
        lines += ["", "Easier to understand (cognitive complexity per function, lower is better)",
                  f"  {found['hard']} of {found['functions']} functions score above {found['hard_above']}; the hardest:"]
        hardest = sorted(found["scores"].items(), key=lambda item: (-item[1]["score"], item[0]))[:HARDEST]
        lines += [f"  {f['score']:>5}  {name}" for name, f in hardest]
    if document["speed"]:
        lines += ["", "Faster (median time, and how far single times spread around the mean; lower is better)"]
        lines += _table([(job["says"], f"{seconds(job['median'])} ± {seconds(job['stdev'])}") for job in document["speed"].values()])
    if document["memory"]:
        lines += ["", "Lighter (the most memory Python had in use, lower is better)"]
        lines += _table([(job["says"], megabytes(job["peak"])) for job in document["memory"].values()])
    results = document["results"]
    if results:
        lines += ["", "Better results (how far the search ends from the known best answer, in percentage points; 0 is the best)",
                  *_table([("all problems", f"{results['short_of_best']:.3f}"),
                           *((f"problem {name}", f"{p['short_of_best']:.3f} of the {p['best_gain']:.2f} there is to gain")
                             for name, p in results["problems"].items())])]
    if document["failed"]:
        lines += ["", "Not measured", *(f"  {name}: {why}" for name, why in document["failed"].items())]
    return "\n".join(lines)
