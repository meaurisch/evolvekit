"""evolvekit's command line, and the most memory Python had in use while it ran.

    python -X tracemalloc benchmarks/quality/peak.py FILE ARGS...      `python -m evolvekit ARGS...`; the bytes go to FILE
"""

import runpy
import sys
import tracemalloc

if __name__ == "__main__":
    target = sys.argv[1]
    sys.argv = ["evolvekit", *sys.argv[2:]]
    del sys.path[0]  # this folder: `python -m evolvekit` does not have it
    try:
        runpy.run_module("evolvekit", run_name="__main__", alter_sys=True)
    finally:
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(str(tracemalloc.get_traced_memory()[1]))
