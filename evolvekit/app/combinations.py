"""Every combination of a run as one row, and the file of them.

The document behind the Study page's *Combinations* table, read from the run's
own files (`GET .../combinations`, `docs/app.md` "For developers"):

    {run, live, bakeoff, measures, settings, start, counts, rows}

* `measures` -- `{name, label, unit, direction, goal, help}` of every measure
  of the study; `goal` says it is the first goal;
* `settings` -- `{name, label, type, today, today_text, low, high, choices,
  help}` of every tuned setting and data change, in the study's order;
  `today` is the starting point's value and `today_text` that value as the
  results document writes `old_text`. A code study has none: its rows carry
  `diff_stat` (`{added, removed, files}`, `files` a count) instead;
* `start` -- the starting point, `{id, n, measures, quick_measures, settings,
  cases}`: `quick_measures` are its measures on the quick look's cases, what a
  quick row is read against;
* `counts` -- `{all, running, full, quick, failed, out}`; every row has exactly
  one state, so they add up to `all`;
* `rows` -- one per combination, the starting point left out:
  `{id, n, round, state, why, why_kind, reason, same_as, came_from, came_from_start, by,
  finished_s, best, checked, change_pct, measures, on, today, settings, texts,
  differs, cases}`.

A row's `state` is the first that holds:

* `running` -- of the round a live search is in, and not yet measured. The
  search records a round once all of it is back, so until then an id of the
  round has no row; it stays `running` unless the events show that its quick
  look ended and it was not taken further (`out` when its runs broke a
  guardrail, else `quick`: why is not recorded yet), or that it was refused
  when drawn;
* `out` -- never measured (refused as a repeat or by a rule, an answer that
  could not be applied, cut off by a stop before it had a result), or measured
  and not counted (a guardrail, the cases held out of the search, a rule the
  harness refused it by with exit code 2, the same result as another);
* `failed` -- its runs did not finish. What such a row keeps is an earlier
  stage's, so it shows no figure and no measures. A run that failed and worked
  on its retry makes nothing failed;
* `quick` -- it did not finish the last stage: not taken further, raced out, or
  cut off by a stop with a result on some case;
* `full` -- the rest.

`why` is one plain sentence (empty for `full` and `running`), from what the
engine recorded and never invented; `why_kind` is `time`, `error`, `rule`,
`twin`, `quick`, `stopped` or `None`, the kinds `reasons` counts. `reason` is
the `key` of its reason (`reason_key`): the rows of a reason are its `ids`. A
`full`, a `running` and a `quick` row have none. `same_as` is the `{id, n}` of the combination, or of the starting
point, whose values (in a code study: whose change) a repeat has; `None` on every other row, and where the run does
not say which. A twin by its results alone has none: its values are its own.

`change_pct` is the one figure of a combination everywhere (`tries.change_of`),
positive when better; `measures` are the averages on the same cases, a missing
one left out and never estimated. `on` is the number of cases they are over
(`None` without measures, where the events do not say, and when they are not
all over as many). Every row but a
`full` one also has `today`, the starting point's `measures` on those very
cases: one it does not have on each of them is left out. `texts` are the values
of the data changes in words, as the results document writes `new_text`
(`verdict.data_text`). `cases` counts the study's cases by the goal's
value against the starting point's (`lower`, `higher`, `same`, not better and
worse), or `failed`, at the furthest stage it reached; `by_case` has them in the
study's own order. `finished_s` is when its last run finished, in the seconds
the run had been running. `by` is `"search"` for a value drawn without a model,
`"ai"` for one a model wrote. `best` marks the row `verdict.best_so_far` names,
and `checked` the one the final check checked, with the verdict document's
decision; on every other row, and until the verdict decides, it is `None`. Of a
run that trades measures, `checked` is on every combination with a finished pick
of the run, the decision of its latest (`_picked`).

`core` is the document without `checked`, so the verdict document can read it;
it is cached on the stamps of the run's files. `document` adds `checked`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import threading
from pathlib import Path
from statistics import fmean
from typing import Any

from evolvekit.app import AppError, jobs, tries, verdict
from evolvekit.candidate import SEED_OPERATOR
from evolvekit.config import KNOWN_OPERATORS, MODEL_FREE_OPERATORS
from evolvekit.harness import HarnessError
from evolvekit.harness.compile import CONFIG, STUDY_RUN, _parameters, base_settings
from evolvekit.harness.execute import is_per_group, run_study_of
from evolvekit.harness.manifest import load_harness
from evolvekit.harness.study import resolve_kpi
from evolvekit.leaderboard import replay_veto, seed_private

__all__ = ["by_case", "core", "declared", "document", "failed_runs", "guardrail_text", "reason_key", "reasons", "to_csv",
           "values_of", "written_params"]

STATES = ("running", "full", "quick", "failed", "out")
DECIDED = ("use", "keep", "worse", "single")
"""The verdict's decisions a checked row carries: an answer, not the lack of one."""
ERROR_CHARS = 120
ERROR = "_error"
"""A row's failure as data, `{message, ran}`, on the core's rows of `why_kind` `error`, for `reasons`; not served."""
CUT = "_cut"
"""Set on the core's `twin` rows of a round that was cut off and that nothing goes on with, for `reasons`; not served."""
FILES = (*tries.READ_FILES, "job.json", "plan.json", CONFIG, STUDY_RUN, "study.yaml")
MAX_CACHED = 16
"""The cores kept, the one read longest ago dropped first: the verdict of every finished run on Home reads one."""
_CONSTRAINT = re.compile(
    r'breaks? the constraint (?:"(.+?)"(?=\r?$| \(`)|`(.+?)`(?=\r?$| \())'
    r'|cannot check the constraint (?:"(.+?)"(?=: )|`(.+?)`(?= \())', re.M)
"""A broken rule in the engine's sentence (`space.Constraint.broken_by`) or the harness's (`evk_harness`): its text
ends at the quote that the end of the line or the rest of the sentence follows, not at a quote inside it."""
_STAGE = re.compile(r"stage (?P<stage>[^:\s]+): (?P<text>.*?)(?: \(instance (?P<case>(?:(?! \(instance ).)+?)(?:, seed \d+)?\))?\s*$")
"""The first line of a row's `last_failure`: the engine names the stage and, per case, the case it failed on."""
_SENTENCES = [(re.compile(pattern), words) for pattern, words in (
    (r"daily full-evaluation cap reached", "the day's limit on full looks was reached"),
    (r"evaluator reported no (.+), which the score or a gate is computed from \(.*", r"the run did not report \1"),
    (r"KPI (.+?) was (.+); a KPI must be a finite number\. .*", r"\1 was \2, not a finite number"),
    (r"KPI (.+?) was (.+); KPIs must be numbers or lists of numbers", r"\1 was \2, not a number"),
    (r"evaluator output contained no (?:'kpis' mapping|scalar KPI)", "the run reported no measure"),
    (r"seed \d+ reported (?:no|\d+ values of) `(.+?)`, seed \d+ reported \d+(?: values of `.+`)?",
     "the runs of a case reported different numbers of \\1"),
)]
"""The engine's own sentences with words the page does not use, each matched whole: every other text -- a rule, an
application's error, a path -- is somebody else's and is shown as it is."""
AI_OPERATORS = (frozenset(KNOWN_OPERATORS) - MODEL_FREE_OPERATORS) | {"agent", "big_step"}
"""The operators a model wrote a change with: the configured ones, and the names the engine records an agent's
(`agent_patch`) and a big step's that never applied (`big_step/big_step`) under."""

_cache: dict[tuple[str, bool, bool], tuple[tuple[Any, ...], dict[str, Any]]] = {}
_guard = threading.Lock()


# ---------------------------------------------------------------------------
# the words
# ---------------------------------------------------------------------------


def _first_line(text: Any) -> str:
    return next((part.strip() for part in re.split(r"[\r\n]+", str(text or "")) if part.strip()), "")


def _plain(text: Any) -> str:
    """The first line of `text` as it is, one space between words, at most `ERROR_CHARS` characters and no full stop."""
    line = re.sub(r"\s+", " ", _first_line(text) or "no reason was recorded").rstrip(".")
    return line if len(line) <= ERROR_CHARS else line[:ERROR_CHARS - 1] + "…"


def _message(failure: Any) -> str:
    """A failure as people read it: `_plain`, and an engine's own sentence in the page's words (`_SENTENCES`)."""
    line = _first_line(failure)
    for pattern, words in _SENTENCES:
        found = pattern.fullmatch(line)
        if found:
            return _plain(found.expand(words))
    return _plain(line)


def _parts(last_failure: str) -> tuple[str, str, str | None]:
    """`(stage, failure, case)` of a row's `last_failure`; the failure is as its run's own event says it."""
    line = _first_line(last_failure)
    found = _STAGE.fullmatch(line)
    return (found["stage"], found["text"], found["case"]) if found else ("", line, None)


def _limit_text(seconds: float) -> str:
    return f"{seconds:g} s" if 0 < seconds < 1 else jobs._duration(seconds)


def _kind_of(failure: Any) -> str:
    """The kind of a failed run, from its first line without the case it names (`_parts`), as
    `jobs._failures_in_words` reads it: `time`, `rule` (exit code 2, what the harness contract says for a broken
    rule) or `error`."""
    low = str(failure or "").split("\n", 1)[0].lower()
    if "timed out" in low or "timeout" in low or "no result after" in low:
        return "time"
    return "rule" if re.search(r"\bexit code 2\b", low) else "error"


def reason_key(kind: str, state: str | None = None, message: str = "") -> str:
    """The key of a reason, for an address: its kind, and for an error also what tells one message (and whether a run
    of it started) from another. It is made from the message, so it stays while a live run finds more reasons."""
    if kind != "error":
        return kind
    return "error-" + hashlib.sha1(f"{state}\n{message}".encode("utf-8", "backslashreplace")).hexdigest()[:8]


def guardrail_text(study: Any, harness: Any, rail: Any) -> str:
    """A guardrail of the study as people read it: *Longest leg at most 5 km*."""
    try:
        resolved = resolve_kpi(study, harness, rail.kpi)
    except KeyError:
        resolved = {}
    bound = f"at most {rail.max:g}" if rail.max is not None else f"at least {rail.min:g}"
    return " ".join(part for part in (resolved.get("says") or rail.kpi, bound, resolved.get("unit")) if part)


def _count(number: int, of: int) -> str:
    return f"{number} of {of} case{'s' if of != 1 else ''}"


# ---------------------------------------------------------------------------
# one run
# ---------------------------------------------------------------------------


class _Run:
    """What every row of a run is made from, worked out once."""

    def __init__(self, root: Path, run_dir: Path, job: dict[str, Any], searching: bool) -> None:
        self.root, self.run_dir, self.job = root, run_dir, job
        pinned = run_dir
        if not (run_dir / "study.yaml").is_file() and run_dir.parent.name == "groups":
            pinned = run_dir.parents[1]  # a group that has not begun: the run's own study
        self.study, self.harness = run_study_of(root, pinned), load_harness(root / "harness")
        self.reading = reading = tries.reading_of(run_dir)
        self.goal = jobs._goal(self.study, self.harness)
        self.names = self._case_names()
        self.start_id, self.seed = reading.start_id, reading.seed_row
        self.final = reading.final_stage
        rows = replay_veto(reading.rows, reference=seed_private(reading.raw))
        self.rows = {str(r["id"]): r for r in rows if r.get("id") and r.get("operator") != SEED_OPERATOR}
        self.starts = {str(r.get("id")) for r in rows if r.get("operator") == SEED_OPERATOR} | {self.start_id}
        self.searching = searching and not reading.closed
        self.code = self.study.code is not None
        self.plan = jobs._plan(run_dir, job)
        self._pending: dict[str, dict[str, Any]] | None = None
        self._limit_s: float | None = None
        self.measures = self._measures()
        self.settings = [] if self.code else self._settings()
        self.today = {s["name"]: s["today"] for s in self.settings}
        self.changes = {name: (change.mode, jobs._today(root, self.harness, change)) for name, change in self.study.data.items()}
        self._start_values: dict[tuple[str, str], dict[str, float]] = {}

    # -- the head of the document ------------------------------------------

    def _case_names(self) -> list[str]:
        """The study's cases in its own order, as the run's events name them (a file's stem)."""
        described = (self.reading.started[-1].get("stages") if self.reading.started else None) or []
        for stage in described:
            if isinstance(stage, dict) and stage.get("final") and len(stage.get("instances") or []) == len(self.study.training):
                return [str(name) for name in stage["instances"]]
        stems = [Path(case).stem for case in self.study.training]
        return stems if len(set(stems)) == len(stems) else list(self.study.training)

    def _measures(self) -> list[dict[str, Any]]:
        out = []
        for name in self.study.kpis:
            try:
                resolved = resolve_kpi(self.study, self.harness, name)
            except KeyError:
                continue
            out.append({"name": name, "label": resolved.get("says") or name, "unit": resolved.get("unit") or "",
                        "direction": resolved.get("direction", "lower"), "goal": name == self.goal["kpi"],
                        "help": jobs._kpi_help(self.study, self.harness, name)})
        return out

    def _settings(self) -> list[dict[str, Any]]:
        names = self.study.tunables()
        specs = declared(self.root, self.study, self.harness, self.reading)
        params = (self.seed or {}).get("params") or {}
        today = {name: params.get(name, (specs.get(name) or {}).get("default")) for name in names}
        words = {c["name"]: c for c in verdict._changed(self.root, self.study, self.harness, {"params": today}, None)}
        return [{"name": name, "label": words[name]["label"], "type": (specs.get(name) or {}).get("type"),
                 "today": today[name], "today_text": words[name]["old_text"] if today[name] is not None else "",
                 "low": (specs.get(name) or {}).get("low"), "high": (specs.get(name) or {}).get("high"),
                 "choices": list((specs.get(name) or {}).get("choices") or []), "help": words[name]["help"]}
                for name in names]

    # -- what a row shows --------------------------------------------------

    def at_stage(self, cid: str, stage: str) -> tuple[dict[str, float], dict[str, float]]:
        """Every measure `cid` has at `stage`, the average over the cases it finished there, and the starting point's
        over the same cases, where it has it on each of them."""
        own, today = {}, {}
        for name in (m["name"] for m in self.measures):
            values = self.reading.case_values(cid, stage, name)
            if not values:
                continue
            own[name] = fmean(values.values())
            base = self.start_values(stage, name)
            if all(case in base for case in values):
                today[name] = fmean(base[case] for case in values)
        return own, today

    def start_values(self, stage: str, name: str) -> dict[str, float]:
        """The starting point's `case_values` of a measure at a stage: every row of that stage asks for them."""
        key = (stage, name)
        if key not in self._start_values:
            self._start_values[key] = self.reading.case_values(self.start_id, stage, name) if self.start_id else {}
        return self._start_values[key]

    def in_row(self, row: dict[str, Any]) -> dict[str, float]:
        """Every measure a row keeps, the plain one (`<name>_raw`) before a goal kept as a share of the start."""
        kept, out = row.get("kpis") or {}, {}
        for name in (m["name"] for m in self.measures):
            value = kept.get(f"{name}_raw", kept.get(name))
            if jobs._finite(value):
                out[name] = value
        return out

    def measured(self, cid: str, row: dict[str, Any]) -> tuple[dict[str, float], int | None, dict[str, float]]:
        """`(measures, on, today)` of a row."""
        if row.get("last_failure"):
            return {}, None, {}  # what it keeps is an earlier stage's
        stage, ran = self.reading.furthest(cid), self.reading.runs.get(cid) or {}
        if self.reading.full_look(cid, row):
            own, start = self.in_row(row), self.in_row(self.seed or {})
            at, today = self.final, {name: start[name] for name in own if name in start}
        elif stage is None:  # on which cases nobody says
            return self.in_row(row), None, {}
        else:
            own, today = self.at_stage(cid, stage)
            at = stage
        # Over how many cases each measure is: the events' word, else every study case of a full look.
        over = {sum(1 for by_run in (ran.get(at) or {}).values() if any(name in kpis for kpis in by_run.values())) for name in own}
        over = over - {0} or {len(self.names)}
        return own, over.pop() if own and len(over) == 1 else None, today

    def cells(self, cid: str | None) -> list[tuple[str, str | None, float | None, float | None]]:
        """`(case, outcome, start, value)` per study case in the study's order, at the furthest stage `cid` reached."""
        units = self.reading.units.get(cid or "") or {}
        ran = {stage for stage, _case, _run in units}
        stage = next((s for s in reversed(self.reading.stage_order) if s in ran), None)
        failed = {case for (at, case, run), unit in units.items() if at == stage and not unit["ok"] and not run[1]}
        # A case with a value is not failed because another run of it was.
        own = self.reading.case_values(cid, stage, self.goal["kpi"]) if cid and stage else {}
        base = self.start_values(stage, self.goal["kpi"]) if stage else {}
        return [(case, _outcome(base[case], own[case]) if case in own and case in base else
                 "failed" if case in failed and case not in own else None, base.get(case), own.get(case)) for case in self.names]

    def cases(self, cid: str | None) -> dict[str, Any]:
        by_case = [{"case": case, "outcome": outcome} for case, outcome, _start, _value in self.cells(cid)]
        outcomes = [c["outcome"] for c in by_case]
        return {"of": len(self.names), **{k: outcomes.count(k) for k in ("lower", "higher", "same", "failed")},
                "by_case": by_case}

    def look(self, cid: str) -> int | None:
        """On how many cases `cid` has a result at the furthest stage it reached; `None` without one."""
        stage = self.reading.furthest(cid)
        return len(self.reading.case_values(cid, stage, self.goal["kpi"])) if stage else None

    def name_of(self, cid: Any) -> str:
        if cid is not None and cid in self.starts:
            return "the starting point"
        number = tries.number_of(cid)
        return f"combination {number}" if number is not None else "another combination"

    # -- the state and the reason ------------------------------------------

    def judge(self, cid: str, row: dict[str, Any]) -> tuple[str, str | None, str, dict[str, Any] | None]:
        """`(state, why_kind, why, error)` of a combination from its row, or from what stands in for one
        (`stand_in`); `error` is the failure behind an `error`, `{message, ran}`, for `reasons`."""
        if row.get("rejected"):
            return ("out", *self._refused(row))
        failure = row.get("last_failure")
        if failure and _kind_of(_parts(str(failure))[1]) == "rule":
            return "out", "rule", f"Broke a rule: {_rule_text(str(failure))}.", None
        if row.get("gated"):
            return "out", "rule", f"Broke a rule: {self._guardrail(cid, str(row['gated']))}.", None
        if row.get("veto"):
            return ("out", "rule", "Kept out: worse than the starting point on the cases held out of the search.", None)
        if failure:
            return ("failed", *self._failed(cid, str(failure)))
        if not self.reading.full_look(cid, row):
            return "quick", "quick", self._quick(cid, row), None
        return "full", None, "", None

    def _refused(self, row: dict[str, Any]) -> tuple[str, str, dict[str, Any] | None]:
        reason = str(row.get("reject_reason") or row.get("last_failure") or "")
        if row.get("novelty") in ("no_op", "duplicate"):
            what = "change" if self.code else "values"
            return "twin", f"The same {what} as {self.name_of(row.get('twin_id'))}.", None
        if row.get("behaviour_twin_id") or row.get("novelty") == "behavioural":
            return "twin", f"{_SAME_RESULT}{self.name_of(row.get('behaviour_twin_id'))} on every run so far.", None
        broken = _CONSTRAINT.search(reason)
        if broken:
            return "rule", f"Broke a rule: {_plain(next(filter(None, broken.groups())))}.", None
        message = _message(reason if row.get("reject_reason") else _parts(reason)[1])
        return "error", f"{_NOT_TRIED_WORDS}{message}.", {"message": message, "ran": False}

    def _guardrail(self, cid: str, gated: str) -> str:
        """The guardrails `cid` broke, as the study says them; the engine keeps one sum of them, so which is read
        from its runs' measures."""
        if not gated.startswith("guardrail_violation"):
            return _plain(gated)
        texts, broken = self._guardrails(cid)
        named = broken or (texts if len(texts) == 1 else [])
        return " and ".join(named) if named else "a guardrail of the study"

    def _guardrails(self, cid: str) -> tuple[list[str], list[str]]:
        """Every guardrail of the study as text, and those the runs of `cid` broke."""
        runs = [kpis for stage in (self.reading.runs.get(cid) or {}).values() for by_run in stage.values()
                for kpis in by_run.values()]
        texts, broken = [], []
        for rail in self.study.guardrails:
            text = guardrail_text(self.study, self.harness, rail)
            texts.append(text)
            values = [kpis[rail.kpi] for kpis in runs if rail.kpi in kpis]
            if any((rail.max is not None and v > rail.max) or (rail.min is not None and v < rail.min) for v in values):
                broken.append(text)
        return texts, broken

    def _failed(self, cid: str, failure: str) -> tuple[str, str, dict[str, Any] | None]:
        at, text, named = _parts(failure)
        kind = _kind_of(text)
        cases = [case for (stage, case, run), unit in (self.reading.units.get(cid) or {}).items()
                 if not unit["ok"] and not run[1] and at in ("", stage) and _kind_of(unit["failure"]) == kind]
        cases, error = list(dict.fromkeys(cases)) or ([named] if named else []), None
        if kind == "time":
            said = f"did not come back in time ({_limit_text(self._limit(at))})"
            if not cases:
                return kind, f"A run {said}.", None
        else:
            error = {"message": _message(text), "ran": bool(cases)}
            said = f"ended with an error: {error['message']}"
            if not cases:
                return kind, f"{_NOT_TRIED_WORDS}{error['message']}.", error
        return kind, (f"A run on {cases[0]} {said}." if len(cases) == 1 else f"Runs on {len(cases)} cases {said}."), error

    def _limit(self, stage: str) -> float:
        """The time a case gets at `stage`, in seconds: a quick look can have its own, shorter one."""
        if stage and stage != self.final and self.plan.get("screen_time_limit_s"):
            return float(self.plan["screen_time_limit_s"])
        if self._limit_s is None:
            compiled = jobs._read(self.run_dir / STUDY_RUN) or {}
            self._limit_s = float(compiled.get("time_limit_s") or self.study.limits.time_per_case_s)
        return self._limit_s

    def _quick(self, cid: str, row: dict[str, Any]) -> str:
        cases, of = self.look(cid), len(self.names)
        if row.get("cut_off"):
            return f"The run stopped after {_count(cases or 0, of)}."
        if row.get("raced_out"):
            return (f"Stopped after {_count(cases, of)}: it was clearly behind." if cases else
                    "Stopped early: it was clearly behind.")
        on = f" on {_count(cases, of)}" if cases else ""
        if row.get("unrecorded"):
            return f"Stopped after a quick look{on}."  # why is not recorded yet
        return f"Stopped after a quick look{on}: others of its round were ahead there."

    # -- combinations without a row ----------------------------------------

    def unrecorded(self) -> list[str]:
        """The ids the events name and no row does yet (or ever will): drawn or run, the starting point left out."""
        ids = dict.fromkeys([*self.reading.bred, *self.reading.begun_h])
        return [cid for cid in ids if cid and cid not in self.rows and cid not in self.starts
                and (cid in self.reading.bred or self.round(cid) > 0)]

    def round(self, cid: str) -> int:
        bred = self.reading.bred.get(cid)
        if bred is not None:
            return tries.round_of(bred)
        found = re.match(r"g(\d+)-", cid)
        return int(found.group(1)) if found else 0

    def stand_in(self, cid: str) -> tuple[dict[str, Any], bool]:
        """`(row, running)`: what the events say of a combination without a row, in a row's keys."""
        bred = self.reading.bred.get(cid) or self._bred_as_pending(cid)
        out = {"id": cid, "generation": self.round(cid), "operator": bred.get("operator"), "parent_id": bred.get("parent_id"),
               "params": None, "competes": False, "unrecorded": True}
        if bred.get("ok") is False:  # refused when it was drawn: nothing of it will run
            reason = str(bred.get("reason") or "")
            twins = re.findall(r"g\d+-c\d+", reason)
            return {**out, "rejected": True, "novelty": bred.get("novelty"), "reject_reason": reason,
                    "twin_id": twins[-1] if twins else None}, False
        out["params"] = self._written_params(cid)
        left = self._left_behind(cid)
        if left and self._guardrails(cid)[1]:
            # What its row will say: the search drops it before it compares the round's quick looks.
            return {**out, "gated": "guardrail_violation"}, False
        if self.searching and self.round(cid) == (self.reading.round_now or 0):
            if not left:
                return out, True
            lost = next((unit["failure"] for (stage, case, run), unit in reversed(list((self.reading.units.get(cid) or {}).items()))
                         if not unit["ok"] and not run[1]), None)
            return {**out, "last_failure": lost}, False
        return {**out, "cut_off": not left or not self.look(cid)}, False

    def _left_behind(self, cid: str) -> bool:
        """Whether a later stage of its round started without `cid`, which was in an earlier one."""
        order, began, own = self.reading.stage_order, -1, self.round(cid)
        for number, stage, ids in self.reading.stages_started:
            if number != own:
                continue
            if cid in ids:
                began = order.index(stage)
            elif 0 <= began < order.index(stage):
                return True
        return False

    def _bred_as_pending(self, cid: str) -> dict[str, Any]:
        if self._pending is None:
            children = (jobs._read(self.run_dir / "pending.json") or {}).get("children") or []
            self._pending = {str(c.get("id")): c for c in children if isinstance(c, dict)}
        return {k: v for k, v in (self._pending.get(cid) or {}).items() if k in ("operator", "parent_id")}

    def _written_params(self, cid: str) -> dict[str, Any] | None:
        """The settings the evaluation wrote for a combination that has no row yet."""
        return None if self.code else written_params(self.run_dir, cid)

    # -- a row -------------------------------------------------------------

    def row(self, cid: str, row: dict[str, Any], running: bool, best: str | None) -> dict[str, Any]:
        state, kind, why, error = self.judge(cid, row)
        if running:
            state, kind, why, error = "running", None, "", None
        elif row.get("cut_off") and not self.look(cid):
            state, kind, why = "out", "stopped", "The run stopped before it was measured."
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        settings = {name: params[name] for name in self.today if name in params}
        parent = row.get("parent_id")
        ended = self.reading.ended_s.get(cid)
        measures, on, today = ({}, None, {}) if running else self.measured(cid, row)
        out = {
            "id": cid, "n": tries.number_of(cid), "round": tries.round_of(row), "state": state, "why": why, "why_kind": kind,
            "reason": reason_key(kind, state, (error or {}).get("message", "")) if kind not in (None, "quick") else None,
            "same_as": self.same_as(row) if kind == "twin" else None,
            "came_from": {"id": parent, "n": tries.number_of(parent)} if parent and parent not in self.starts else None,
            "came_from_start": bool(parent) and parent in self.starts, "by": _drawn_by(row.get("operator")),
            "finished_s": None if running or ended is None else round(ended, 3), "best": cid == best,
            "change_pct": None if running else tries.change_of(self.reading, cid, row, self.goal),
            "measures": measures, "on": on, "settings": settings,
            "texts": {name: verdict.data_text(values, mode, settings[name]) for name, (mode, values) in self.changes.items()
                      if name in settings},
            "differs": [name for name, value in settings.items() if value != self.today[name]],
            "cases": self.cases(cid),
        }
        if state != "full":
            out["today"] = today
        if self.code:
            out["diff_stat"] = self._diff_stat(row)
        if error:
            out[ERROR] = error
        if kind == "twin" and row.get("unrecorded") and not self.searching:
            out[CUT] = True
        return out

    def same_as(self, row: dict[str, Any]) -> dict[str, Any] | None:
        """`{id, n}` of what a repeat repeats: the starting point by the id the document gives it."""
        twin = str(row.get("twin_id") or "") if row.get("novelty") in ("no_op", "duplicate") else ""
        cid = self.start_id if twin and twin in self.starts else twin
        number = tries.number_of(cid) if cid else None
        return {"id": cid, "n": number} if number is not None else None

    def _diff_stat(self, row: dict[str, Any]) -> dict[str, int] | None:
        from evolvekit import tree  # only a code study reads a diff

        block = row.get("block")
        parent = self.rows.get(str(row.get("parent_id")))
        if not isinstance(block, str) or (row.get("rejected") and not row.get("novelty") and parent is not None
                                          and parent.get("block") == block):
            return None  # not written yet, or an answer that could not be applied: the block is its parent's
        stat = tree.diff_stat(block)
        return {"added": stat["added"], "removed": stat["removed"], "files": len(stat["files"])}

    def start(self) -> dict[str, Any]:
        order = self.reading.stage_order
        quick = order[0] if order and order[0] != self.final else None
        return {"id": self.start_id, "n": tries.number_of(self.start_id), "measures": self.in_row(self.seed or {}),
                "quick_measures": self.at_stage(self.start_id, quick)[0] if self.start_id and quick else {},
                "settings": dict(self.today), "cases": self.cases(self.start_id)}


def declared(root: Path, study: Any, harness: Any, reading: tries.Reading) -> dict[str, dict[str, Any]]:
    """Every tuned setting and data change as the run described it when it started: its `type`, `default`, and
    the range the study declared (`low` and `high`, or `choices`). Before that, what the study compiles to."""
    started = reading.started
    specs = {str(p["name"]): p for p in (started[-1].get("parameters") if started else None) or []
             if isinstance(p, dict) and p.get("name")}
    if any(name not in specs for name in study.tunables()):
        try:
            specs = {**_parameters(study, harness, base_settings(study, harness, root)), **specs}
        except HarnessError:
            pass
    return specs


def _outcome(start: float, value: float) -> str:
    if start == 0:
        return "same" if value == 0 else "lower" if value < 0 else "higher"
    if abs(value - start) / abs(start) * 100.0 < verdict.SAME_PCT:
        return "same"
    return "lower" if value < start else "higher"


def _drawn_by(operator: Any) -> str | None:
    """`search` or `ai`; None for the starting point and an operator the engine does not know. A big step is
    recorded as `big_step/<how it was written>`."""
    name = str(operator or "").removeprefix("big_step/")
    return "search" if name in MODEL_FREE_OPERATORS else "ai" if name in AI_OPERATORS else None


def _rule_text(failure: str) -> str:
    """The rule a run refused with exit code 2 broke: its own text when the harness says which, else its sentence."""
    broken = _CONSTRAINT.search(failure)
    if broken:
        return _plain(next(filter(None, broken.groups())))
    lines = [line.strip() for line in failure.splitlines() if line.strip()]
    return _plain(lines[-1]) if len(lines) > 1 else "a rule of the study"


# ---------------------------------------------------------------------------
# the document
# ---------------------------------------------------------------------------


def core(root: Path, run_dir: Path, job: dict[str, Any]) -> dict[str, Any]:
    """The combinations of the run in `run_dir` (a run's folder, or one group's of a per-group run) in the
    state `job` (`jobs.phase`) says, without `checked`. Cached on the stamps of the run's files; whether the
    run is live is part of the key, because a process that dies writes nothing. One launched for its final check
    (`jobs.in_check`) does not search. Callers do not change it."""
    root, run_dir = Path(root), Path(run_dir)
    live = job.get("phase") in jobs.ACTIVE
    searching = job.get("phase") in ("starting", "search") and not jobs.in_check(run_dir, job.get("phase"))
    key, stamp = (str(run_dir.resolve()), live, searching), tries._stamp(run_dir, FILES)
    with _guard:
        hit = _cache.get(key)
        if hit and hit[0] == stamp:
            _cache[key] = _cache.pop(key)  # the last one read
            return hit[1]
    built = _build(root, run_dir, job, live, searching)
    with _guard:
        _cache.pop(key, None)
        while len(_cache) >= MAX_CACHED:
            _cache.pop(next(iter(_cache)))
        _cache[key] = (stamp, built)
    return built


def _build(root: Path, run_dir: Path, job: dict[str, Any], live: bool, searching: bool) -> dict[str, Any]:
    run = _Run(root, run_dir, job, searching)
    bakeoff = jobs.bakeoff_refs_of(run_dir, job) is not None
    rows: list[dict[str, Any]] = []
    if not bakeoff:
        best = verdict.best_so_far(run_dir, run.goal, run.reading.rows, job)["id"]
        rows = [run.row(cid, row, False, best) for cid, row in run.rows.items()]
        rows += [run.row(cid, *run.stand_in(cid), best) for cid in run.unrecorded()]
        rows.sort(key=lambda r: (r["n"] is None, r["n"] or 0, r["id"]))
    states = [r["state"] for r in rows]
    return verdict._clean({
        "run": run_dir.name, "live": live, "bakeoff": bakeoff, "measures": run.measures, "settings": run.settings,
        "start": run.start(), "counts": {"all": len(rows), **{state: states.count(state) for state in STATES}}, "rows": rows,
    })


def by_case(root: Path, run_dir: Path, job: dict[str, Any], cid: str) -> list[dict[str, Any]]:
    """`[{case, outcome, change_pct}]` of one combination: its row's cells, in the study's order, with by how many
    percent the goal's value is better than the starting point's on the case; `None` where it was not run, where its
    run failed, and where no percent can be said."""
    run = _Run(Path(root), Path(run_dir), job, False)
    return verdict._clean([{"case": case, "outcome": outcome, "change_pct": None if outcome in (None, "failed") else
                            _positive_zero(jobs._improvement(start, value, run.goal["direction"]))}
                           for case, outcome, start, value in run.cells(cid)])


def values_of(run_dir: Path, cid: str) -> dict[str, Any]:
    """The values a combination was run with, of every setting: its row's, or of one without a row what its evaluation
    wrote. Empty where the run kept none (a repeat, a refused answer); a 404 for an id the run does not have."""
    run_dir = Path(run_dir)
    reading = tries.reading_of(run_dir)
    row = next((r for r in reversed(reading.rows) if str(r.get("id")) == cid), None)
    if row is not None:
        values = row.get("params")
    elif cid and (cid in reading.bred or cid in reading.begun_h):
        values = written_params(run_dir, cid)
    else:
        raise AppError(f"there is no combination {cid!r} in this run", 404)
    return dict(values) if isinstance(values, dict) else {}


def written_params(run_dir: Path, cid: str) -> dict[str, Any] | None:
    """The settings the evaluation wrote for a combination that has no row yet."""
    return jobs._read(run_dir / "work" / "candidates" / f"{cid}.params.json") if Path(cid).name == cid else None


def _positive_zero(value: float | None) -> float | None:
    return None if value is None else value + 0.0  # never -0.0


def document(root: Path, run: str, group: str | None = None) -> dict[str, Any]:
    """The combinations document of `run`; a run per kind of case is read from one group's folder (`group`, else
    the one `jobs._group_folder` picks), and a *use* it still holds back is on no row."""
    root = Path(root)
    run_dir = jobs.run_folder(root, run)
    job = jobs.phase(run_dir)
    folder, name = run_dir, None
    if is_per_group(run_dir, job):
        picked = jobs._group_folder(run_dir, job, group)
        if picked is not None:
            name, folder = picked
            job = jobs.phase(folder)
    built = core(root, folder, job)
    marks = _picked(root, run_dir, run) if name is None else None
    if marks is None:
        candidate, decision = _checked(root, run, name, job)
        marks = {candidate: decision} if candidate is not None else {}
    return {**built, "run": run,
            "rows": [{**{k: v for k, v in r.items() if k not in (ERROR, CUT)}, "checked": marks.get(r["id"])} for r in built["rows"]]}


def _picked(root: Path, run_dir: Path, run: str) -> dict[str, str] | None:
    """Of a run that trades measures, each combination with a finished pick of the run in the study's `picks.json`
    (`picks.finished`, whatever held-back cases it was checked on: the row is about this run) and the decision of its
    latest by the ledger's `n`; none while none is finished. None for a run that trades no measures, and where there is
    no ledger or it cannot be read: the final check's (`_checked`) then."""
    from evolvekit.harness import picks

    if not (Path(root) / picks.PICKS).is_file():  # no pick was ever declared: the study's own file is not read
        return None
    try:
        if not run_study_of(root, run_dir).trades:
            return None
        found = picks.finished(root, run)
    except (OSError, ValueError, HarnessError):  # picks.LedgerUnreadable among them
        return None
    marks: dict[str, str] = {}
    for entry in sorted(found, key=lambda e: e["n"]):
        marks.pop(entry["id"], None)
        if entry.get("decision") in DECIDED:
            marks[entry["id"]] = entry["decision"]
    return marks


def _checked(root: Path, run: str, group: str | None, job: dict[str, Any]) -> tuple[str | None, str | None]:
    """The combination the final check checked and the verdict document's decision on it; None while the check
    runs, without an answer, and for a group whose answer the run still holds back."""
    candidate = (job.get("final") or {}).get("candidate")
    if not candidate or job.get("phase") in jobs.ACTIVE or job.get("bakeoff"):
        return None, None
    said = verdict.build_verdict(root, run)
    decision = ((said.get("groups") or {}).get(group) or {} if group else said).get("decision")
    return (str(candidate), decision) if decision in DECIDED else (None, None)


# ---------------------------------------------------------------------------
# the reasons
# ---------------------------------------------------------------------------


def failed_runs(run_dir: Path) -> list[dict[str, Any]]:
    """Every failed run of the search, `{id, stage, case, failure, retried}`: what the status document counts as
    failed (a run called off with the run is none). `retried`: the same run worked on a later try."""
    return list(tries.reading_of(Path(run_dir)).failures)


_REASON_WORDS = {
    "time": "Runs did not come back in time.",
    "rule": "Broke a rule of the study.",
    "stopped": "The run stopped before they were measured.",
    "retried": "Failed, then worked on a second try.",
}
_NOT_TRIED = "Could not try"
"""The label of an error that kept a combination from being run."""
_NOT_TRIED_WORDS = "Could not be tried: "
_NOT_TRIED_TODO = "Nothing to do: the search went on without it."
_REASON_LABELS = {"time": "Out of time", "error": "Ended with error", "rule": "Broke a rule", "twin": "Same as another",
                  "stopped": "Run stopped", "retried": "Worked on retry"}


_SAME_RESULT = "The same result as "
"""How the sentence of a twin by its results begins; another twin's says whose values (or change) it has."""


def reasons(document: dict[str, Any], failures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What went wrong, `[{key, label, kind, state, words, todo, runs, combinations, ids}]`, most combinations first:
    one per kind of `why_kind` (never `quick`), and within `error` one per message. `key` (`reason_key`) tells them
    apart and `label` says each in up to three words. `document` is `core`'s, whose rows keep their failure as data;
    of the served one an `error` no run had is said in its row's sentence.
    The words of `twin` say both kinds of it with their counts when both occur (`_twin_words`).
    `ids` are the document's rows whose `reason` is the key, `{id, n}` in the table's order, and `combinations` how
    many; `runs` are the failed runs (`failures`: `failed_runs`) of that kind and message, each in exactly one
    reason, so they add up to the runs that failed: a run that worked on its retry is in `retried` (no state, no
    combination), and one of the starting point or of the round in progress counts as a run and in no
    combination. `todo` is `jobs._failures_in_words`'s; of an error that kept its combinations from being run,
    whose output nobody has, it is that there is nothing to do."""
    about: dict[str, tuple[str, str | None, str]] = {}  # key -> its kind, its state, an error's message
    runs: dict[str, int] = {}
    ids: dict[str, list[dict[str, Any]]] = {}
    ran: set[str] = set()  # a run of the combination did start
    verbatim: set[str] = set()  # the row's sentence is all there is
    twins: list[dict[str, Any]] = []
    for failure in failures:
        kind = "retried" if failure["retried"] else _kind_of(failure["failure"])
        state = {"retried": None, "rule": "out"}.get(kind, "failed")
        message = _message(failure["failure"]) if kind == "error" else ""
        key = reason_key(kind, state, message)
        about[key], runs[key] = (kind, state, message), runs.get(key, 0) + 1
    for row in document["rows"]:
        key, kind, error = row["reason"], row["why_kind"], row.get(ERROR) or {}
        if key is None:
            continue
        if key not in about:
            about[key] = (kind, row["state"], error.get("message", row["why"]) if kind == "error" else "")
            if kind == "error" and not error:
                verbatim.add(key)
        ids.setdefault(key, []).append({"id": row["id"], "n": row["n"]})
        if error.get("ran"):
            ran.add(key)
        if kind == "twin":
            twins.append(row)
    out = []
    for key in dict.fromkeys([*ids, *runs]):
        kind, state, message = about[key]
        words = (message if key in verbatim else _twin_words(twins) if kind == "twin"
                 else _reason_words(kind, message, key in ran or key in runs))
        out.append({"key": key, "label": _NOT_TRIED if (kind, state) == ("error", "out") else _REASON_LABELS[kind], "kind": kind, "state": state,
                    "todo": _NOT_TRIED_TODO if kind == "error" and words.startswith(_NOT_TRIED_WORDS) else _todo(kind, message),
                    "runs": runs.get(key, 0), "combinations": len(ids.get(key, [])), "ids": ids.get(key, []), "words": words})
    return sorted(out, key=lambda r: (-r["combinations"], -r["runs"], r["kind"], r["words"]))


def _reason_words(kind: str, message: str, ran: bool) -> str:
    if kind == "error":
        return f"Runs ended with an error: {message}." if ran else f"{_NOT_TRIED_WORDS}{message}."
    return _REASON_WORDS[kind]


def _twin_words(rows: list[dict[str, Any]]) -> str:
    """What the twins share with another combination: its values (in a code study its change), which `how_it_ran` counts
    in the finished rounds, so those of a round that was cut off are apart (`CUT`, the core's rows), or its result on
    every run. A count each, but where they are all of one kind."""
    what = "change" if any(r["why"].startswith("The same change") for r in rows) else "values"
    values = [r for r in rows if not r["why"].startswith(_SAME_RESULT)]
    cut, results = sum(1 for r in values if r.get(CUT)), len(rows) - len(values)
    if not results and cut in (0, len(values)):
        return f"The same {what} as another combination."
    if not values:
        return f"{_SAME_RESULT}another combination on every run."
    parts = [f"{len(values) - cut} had the {what} of another combination" if cut < len(values) else "",
             f"{cut} {'more' if cut < len(values) else f'had the {what} of another combination'} in the round that was cut off" if cut else "",
             f"{results} gave the same result on every run" if results else ""]
    return ", ".join(filter(None, parts)) + "."


def _todo(kind: str, message: str) -> str:
    if kind not in ("time", "error", "rule"):
        return ""
    low = message.lower()
    failure = {"time": "timeout", "rule": "exit code 2"}.get(
        kind, message if "exit code 3" in low or "cannot read" in low else "failed")
    return jobs._failures_in_words([{"failure": failure, "count": 1}], 0.0)[0]["todo"]


# ---------------------------------------------------------------------------
# the file
# ---------------------------------------------------------------------------


def to_csv(document: dict[str, Any], rows: list[dict[str, Any]] | None = None) -> bytes:
    """`combinations.csv`: the starting point, then every row (or `rows`), one line each, in UTF-8 with a byte
    order mark so that Excel opens it with a double-click. Numbers have a point and no thousands mark; a switch
    is `on` or `off`; text that a spreadsheet would run (it begins with `=`, `+`, `-` or `@`) gets a leading `'`."""
    measures = [m["name"] for m in document["measures"]]
    settings = [s["name"] for s in document["settings"]]
    start = document["start"]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    heads = [f"{m['name']} ({m['unit']})" if m["unit"] else m["name"] for m in document["measures"]]
    writer.writerow([_cell(c) for c in ["number", "state", "why", "round", "came_from", *heads, "change_pct", *settings]])

    def line(head: list[Any], values: dict[str, Any], change: float | None, chosen: dict[str, Any]) -> None:
        writer.writerow([_cell(c) for c in [*head, *(values.get(m) for m in measures), change,
                                            *(chosen.get(s) for s in settings)]])

    line([start["n"], "starting point", "", 0, None], start["measures"], 0.0 if start["measures"] else None, start["settings"])
    for row in document["rows"] if rows is None else rows:
        came = row["came_from"]["n"] if row["came_from"] else start["n"] if row["came_from_start"] else None
        line([row["n"], row["state"], row["why"], row["round"], came], row["measures"], row["change_pct"], row["settings"])
    return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, (int, float)):
        return repr(value)
    text = str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text
