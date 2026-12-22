"""Throwaway: the search's model step guesses at random."""
from pathlib import Path

path = Path("evolvekit/search/operators.py")
source = path.read_text(encoding="utf-8")
path.write_text(source + '''

def param_tpe(space, parent, observations, *, seed, taken=(), scale=STEP_SCALE):
    return _rendered(space, dict(latin_rows(space, 1, random.Random(seed))[0][0]), "param_tpe")
''', encoding="utf-8")
