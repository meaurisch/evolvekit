"""How good evolvekit's own code is, in numbers: easier to understand, faster, lighter, better results.

`python tasks.py quality [FOLDER]` (`measure.py`) measures the evolvekit in FOLDER, this checkout by default, and
writes one JSON file. The measuring code is always this checkout's, so two versions are compared with one ruler.

    complexity.py   the score of every function (complexipy)
    jobs.py         the everyday jobs that are timed and whose memory is measured
    worker.py       one process of the measuring, with the evolvekit of FOLDER loaded
    peak.py         evolvekit's command line, with the most memory it used written down
    measure.py      all of it, the file it makes, and the command
    words.py        the file in plain words
    gate.py         `python tasks.py quality-gate`: not built yet
    report.py       `python tasks.py quality-report`: not built yet
"""
