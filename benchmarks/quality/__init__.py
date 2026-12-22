"""How good evolvekit's own code is, in numbers: easier to understand, faster, lighter, better results.

`python tasks.py quality [FOLDER]` (`measure.py`) measures the evolvekit in FOLDER, this checkout by default, and
writes one JSON file. The measuring code is always this checkout's, so two versions are compared with one ruler.

    complexity.py   the score of every function (complexipy)
    jobs.py         the everyday jobs that are timed and whose memory is measured
    worker.py       one process of the measuring, with the evolvekit of FOLDER loaded
    peak.py         evolvekit's command line, with the most memory it used written down
    measure.py      all of it, the file it makes, and the command
    words.py        the file in plain words
    pair.py         two versions measured side by side, for the gate
    functions.py    which functions got clearly harder to follow
    judge.py        which numbers are clearly worse, and the limits
    request.py      what counts of a pull request besides its code: the written reasons, and what a weekly fix may not do
    gate.py         `python tasks.py quality-gate`: refuses a version that is clearly worse
    report.py       `python tasks.py quality-report`: ranks the weakest spots and shows how the numbers move; the weekly workflow runs it
"""
