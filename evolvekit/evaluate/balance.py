"""The balance of a round: how much each measure of a trade-off counts while a
round is searched, and the book that keeps it.

A study that trades two or three measures (`evaluate.score.measures`) has no
one score. Every round has a **balance** instead, weights that sum to 1
(`balance_weights`: the ends and the middle first, then a low-discrepancy
sequence), and scores every combination by `tradeoff.balance_score` of its
gains in units of the curve's ranges. Weights and ranges are fixed for the
round and written before it breeds, so that a resumed run scores as the one it
resumes. What is not the search reads every row under one fixed balance, the
**view** (round 0: equal weights over the ranges of the curve as of the last
closed round), because scores of two rounds are no numbers of one scale.

`BalanceBook` is `work/balance.json`:

    {"schema": 1, "final": "<stage>",
     "measures": [{"kpi", "direction", "positive"}],
     "starts": {stage: {kpi: value}},
     "view": {"weights", "ranges"} | null,
     "rounds": {"<r>": {"weights", "ranges", "front", "changed", "reference"}}}

`starts` are the starting point's values per stage: gains at a stage are
against its own there, in the one unit the final stage's values decide
(`tradeoff.gain_from`). `open_round` writes a round's weights, ranges and the
curve they were read from (`front`), `close_round` whether the round added to
the curve by more than noise (`changed`) and the curve a later round must add
to (`reference`). A round that did not keeps the reference it was judged by:
slow progress adds up instead of moving the bar along with itself.
"""

from __future__ import annotations

import json
import math
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Sequence

from evolvekit.candidate import SEED_OPERATOR
from evolvekit.evaluate import tradeoff
from evolvekit.evaluate.tradeoff import Measure, MeasureNoise, Start, breaks_limit, has_full_data
from evolvekit.ledger import _atomic_write

if TYPE_CHECKING:  # annotations only
    from evolvekit.config import ScoreConfig
    from evolvekit.evaluate.noise import Noise

__all__ = ["BALANCE_FILE", "Balance", "BalanceBook", "balance_weights", "measures_of", "rescored", "under_view", "viewed"]

BALANCE_FILE = "balance.json"
SCHEMA = 1
READ_RETRIES = 5
READ_PAUSE_S = 0.1
"""On Windows a file that is being replaced or scanned cannot be read for a
moment. That is not a run without balances, so it is tried again."""

GOLDEN = 0.6180339887498949
"""1 / the golden ratio: the step of the sequence of two measures."""
PLASTIC = 1.324717957244746
"""The root of x^3 = x + 1: the steps of three are 1 / x and 1 / x^2."""

_DIRECTION = {"maximize": "higher", "minimize": "lower"}


def balance_weights(seed: int, round: int, kpis: Sequence[str]) -> dict[str, float]:
    """The weights of `round`, each at least 0.05 and 1 together, from
    `search.seed` alone (a stream of its own: the run's is never drawn from).

    Round 0 (or below) is the view: equal weights. Two measures: 0.95, 0.05
    and 0.5 for the first, then a golden-ratio sequence over [0.05, 0.95], of
    which ten in a row leave no gap over 0.132. Three: 0.9 on each in turn,
    then equal, then the sequence of the plastic number over the triangle
    (points of the unit square beyond its diagonal folded back over it)."""
    if not 2 <= len(kpis) <= 3:
        raise ValueError(f"a balance is between two or three measures, got {len(kpis)}")
    if round <= 0:
        return {kpi: 1.0 / len(kpis) for kpi in kpis}
    stream = random.Random(f"{seed}/balance")
    u, v = stream.random(), stream.random()
    if len(kpis) == 2:
        first = {1: 0.95, 2: 0.05, 3: 0.5}.get(round)
        if first is None:
            first = 0.05 + 0.9 * ((u + (round - 3) * GOLDEN) % 1.0)
        shares = (first, 1.0 - first)
    elif round <= 3:
        shares = tuple(0.9 if k == round - 1 else 0.05 for k in range(3))
    elif round == 4:
        shares = (1.0 / 3.0,) * 3
    else:
        u, v = (u + (round - 4) / PLASTIC) % 1.0, (v + (round - 4) / PLASTIC**2) % 1.0
        if u + v > 1.0:
            u, v = 1.0 - u, 1.0 - v
        shares = tuple(0.05 + 0.85 * part for part in (u, v, 1.0 - u - v))
    return dict(zip(kpis, shares))


def measures_of(score: "ScoreConfig") -> tuple[Measure, ...]:
    """The measures of a trade-off as `tradeoff` reads them; none without one."""
    return tuple(
        Measure(m.kpi, _DIRECTION[m.direction], says=m.says, positive=m.positive, at_worst=m.at_worst)
        for m in score.measures
    )


@dataclass(frozen=True)
class Balance:
    """The weights of a round and the ranges its gains are read in units of;
    `front`: the ids on the curve the ranges were read from. Round 0 is the
    view."""

    round: int
    weights: dict[str, float]
    ranges: dict[str, tuple[float, float]]
    front: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return {"weights": dict(self.weights), "ranges": {kpi: list(span) for kpi, span in self.ranges.items()}}


# -- the file --------------------------------------------------------------


def _text(path: Path) -> str | None:
    """The file's text; None when there is no file. Whatever else keeps it
    from being read is an error, not an empty book."""
    for attempt in range(READ_RETRIES + 1):
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except PermissionError as exc:
            if attempt == READ_RETRIES:
                raise PermissionError(
                    exc.errno, f"{path.name} is held open by another program and cannot be read; close that program "
                    "and run the same command again", str(path)
                ) from exc
            time.sleep(READ_PAUSE_S)
    raise AssertionError("not reached")


def _compact(value: Any) -> str:
    return json.dumps(value, allow_nan=False)


def _lines(entries: Mapping[str, Any]) -> str:
    """A JSON object with a line per entry."""
    if not entries:
        return "{}"
    return "{\n" + ",\n".join(f" {_compact(key)}: {_compact(value)}" for key, value in entries.items()) + "\n}"


def _finite(value: Any) -> float:
    number = tradeoff._number(value)
    if number is None:
        raise ValueError(f"not a number: {value!r}")
    return number


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"not an object: {value!r}")
    return value


def _ids(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(each, str) for each in value):
        raise ValueError(f"no list of ids: {value!r}")
    return list(value)


def _per_measure(value: Any, kpis: Sequence[str]) -> dict[str, Any]:
    if set(_object(value)) != set(kpis):
        raise ValueError(f"not one entry per measure: {value!r}")
    return {kpi: value[kpi] for kpi in kpis}


def _span(value: Any) -> tuple[float, float]:
    low, high = (_finite(each) for each in value)
    if not low < high:
        raise ValueError(f"an empty range: {value!r}")
    return low, high


def _read_balance(round: int, raw: dict[str, Any], kpis: Sequence[str]) -> Balance:
    weights = {kpi: _finite(weight) for kpi, weight in _per_measure(raw["weights"], kpis).items()}
    if not min(weights.values()) > 0:
        raise ValueError(f"a weight that is not above 0: {weights!r}")
    ranges = {kpi: _span(span) for kpi, span in _per_measure(raw["ranges"], kpis).items()}
    return Balance(round, weights, ranges, tuple(_ids(raw.get("front", []))))


@dataclass
class _Closed:
    """What `close_round` found: whether the round added to the curve, and the
    ids a later round must add to."""

    changed: bool
    reference: tuple[str, ...]


def _read_closed(raw: dict[str, Any]) -> _Closed:
    if not isinstance(raw["changed"], bool):
        raise ValueError(f"changed: {raw['changed']!r}")
    return _Closed(raw["changed"], tuple(_ids(raw["reference"])))


# -- the book --------------------------------------------------------------


class BalanceBook:
    """The balances of a run, round by round (see the module)."""

    def __init__(self, path: Path, measures: Iterable[Measure], seed: int, final: str) -> None:
        self.path = Path(path)
        self.measures = tuple(measures)
        self.seed = seed
        self.final = final
        self.current: Balance | None = None
        """The balance of the round; None before round 1, when every score is 0."""
        self.view: Balance | None = None
        """The one balance everything outside the search reads rows under."""
        self.on_curve: tuple[str, ...] = ()
        """The ids on the curve as of the round closed last in this process."""
        self.unsaved = False
        """The file was held open the last time it was to be written. The next
        writing has the whole book, and a run that ends before it has the rows
        to rebuild it from (`restore`): no reason to end a search."""
        self.starts: dict[str, dict[str, float]] = {}
        self._opened: dict[int, Balance] = {}
        self._closed: dict[int, _Closed] = {}
        self._measured: dict[str, Mapping[str, Mapping[str, float]]] = {}

    @classmethod
    def load(cls, path: Path, measures: Iterable[Measure], seed: int, final: str) -> "BalanceBook":
        """The book kept at `path`; empty when there is none, when any of it
        is not as it is written, or when it is of other measures or another
        final stage. An `OSError` when there is one that cannot be read."""
        book = cls(path, measures, seed, final)
        kept = cls._read(book.path)
        if kept is None or kept.final != final or kept._names() != book._names():
            return book
        kept.measures, kept.seed = book.measures, seed
        return kept

    @classmethod
    def _read(cls, path: Path) -> "BalanceBook | None":
        try:
            text = _text(path)
            if text is None:
                return None
            payload = _object(json.loads(text))
            if payload["schema"] != SCHEMA or not isinstance(payload["final"], str):
                return None
            measures = [
                Measure(str(m["kpi"]), m["direction"], positive=m["positive"] is True) for m in payload["measures"]
            ]
            if not 2 <= len(measures) <= 3 or any(m.direction not in _DIRECTION.values() for m in measures):
                return None
            kpis = [m.kpi for m in measures]
            book = cls(path, measures, 0, payload["final"])
            for stage, values in _object(payload["starts"]).items():
                book.starts[stage] = {kpi: _finite(value) for kpi, value in _per_measure(values, kpis).items()}
            for number, raw in _object(payload["rounds"]).items():
                n, raw = int(number), _object(raw)
                if "weights" in raw:
                    book._opened[n] = _read_balance(n, raw, kpis)
                if "changed" in raw:
                    book._closed[n] = _read_closed(raw)
            if payload["view"] is not None:
                book.view = _read_balance(0, _object(payload["view"]), kpis)
        except (ValueError, TypeError, KeyError, RecursionError):
            return None
        return book

    def _names(self) -> list[dict[str, Any]]:
        return [{"kpi": m.kpi, "direction": m.direction, "positive": m.positive} for m in self.measures]

    def save(self) -> bool:
        """Write the book; False while another program holds the file open
        (`_atomic_write` tries for a second)."""
        try:
            self._write()
        except PermissionError:
            self.unsaved = True
            return False
        self.unsaved = False
        return True

    def _write(self) -> None:
        rounds: dict[str, dict[str, Any]] = {}
        for number in sorted({*self._opened, *self._closed}):
            entry = rounds[str(number)] = {}
            opened, closed = self._opened.get(number), self._closed.get(number)
            if opened is not None:
                entry.update(opened.to_json(), front=list(opened.front))
            if closed is not None:
                entry.update(changed=closed.changed, reference=list(closed.reference))
        head = {"schema": SCHEMA, "final": self.final, "measures": self._names(), "starts": self.starts,
                "view": None if self.view is None else self.view.to_json()}
        _atomic_write(self.path, _lines(head)[:-2] + f',\n "rounds": {_lines(rounds)}\n}}\n')

    # -- the starting point ------------------------------------------------

    @property
    def start(self) -> Start | None:
        """The starting point's values at the final stage, which decide each
        measure's unit; None until they are known."""
        values = self.starts.get(self.final)
        return None if values is None else Start("", values)

    def _known_start(self) -> Start:
        start = self.start
        if start is None:
            raise ValueError("the starting point has no full-case results, so there is nothing to balance against")
        return start

    def set_start(self, stage: str, values: Mapping[str, float]) -> None:
        """Keep the starting point's values at `stage`; the last ones stand."""
        kept: dict[str, float] = {}
        for m in self.measures:
            number = tradeoff._number(values.get(m.kpi))
            if number is None:
                raise ValueError(f"{m.kpi}: the starting point has no number on it at {stage}, got {values.get(m.kpi)!r}")
            kept[m.kpi] = number
        if self.starts.get(stage) != kept:
            self.starts[stage] = kept
            self.save()

    def new_start(self) -> None:
        """The starting point is run (again): nothing written so far is of it.
        One that fails at a later stage must not leave its first values beside
        the later ones of another."""
        self.starts, self.current, self.view, self.on_curve = {}, None, None, ()
        self._opened, self._closed, self._measured = {}, {}, {}
        if self.path.exists():
            self.save()

    # -- gains and scores ----------------------------------------------------

    def gains(self, stage: str, values: Mapping[str, float]) -> dict[str, float] | None:
        """The gain on every measure at `stage`, against the starting point's
        own values there; None when one has none, or a start is not known."""
        start, bases = self.start, self.starts.get(stage)
        if start is None or bases is None:
            return None
        found: dict[str, float] = {}
        for m in self.measures:
            gain = tradeoff.gain_from(m, start, bases[m.kpi], values.get(m.kpi))
            if gain is None:
                return None
            found[m.kpi] = gain
        return found

    def score(self, stage: str, values: Mapping[str, float], balance: Balance | None = None) -> float:
        """The score of a combination's values at `stage` under `balance`, the
        round's when none is given; 0 before the first. The starting point's
        is the score of zero gains at any stage. A `ValueError` when a measure
        has no gain, or the score is one no number holds."""
        balance = balance or self.current
        if balance is None:
            return 0.0
        gain = self.gains(stage, values)
        if gain is None:
            raise ValueError(f"{stage}: no gain on every measure, so there is no score under a balance")
        score = math.inf
        try:
            score = tradeoff.balance_score(gain, balance.ranges, balance.weights, self.measures)
        except (OverflowError, ValueError):  # a sum beyond the numbers, or of both infinities
            pass
        if not math.isfinite(score):
            raise ValueError(f"{stage}: a score no number holds")
        return score

    # -- the rounds ----------------------------------------------------------

    def round(self, number: int) -> Balance | None:
        """The balance of a round as it was written; None when it was not."""
        return self._opened.get(number)

    def changed(self, number: int) -> bool | None:
        """Whether round `number` added to the curve; None when it is not closed."""
        closed = self._closed.get(number)
        return None if closed is None else closed.changed

    def note(self, rows: Iterable[Mapping[str, Any]]) -> None:
        """Remember the rows' measures per stage, which `points` reads. What
        `open_round` and `close_round` are given is noted by them; a resumed
        run that sets `current` itself notes its rows first."""
        for row in rows:
            if row.get("operator") != SEED_OPERATOR and row.get("stage_measures"):
                self._measured[str(row["id"])] = row["stage_measures"]

    def points(self, stage: str) -> list[dict[str, float]]:
        """The gains at `stage` of the starting point (0 on every measure) and
        of the current balance's front members that ran it: where promotion
        and the elite rule read the score, and so where its noise is."""
        if self.start is None:
            return []
        found = [{m.kpi: 0.0 for m in self.measures}]
        for name in self.current.front if self.current is not None else ():
            values = self._measured.get(name, {}).get(stage)
            gain = None if values is None else self.gains(stage, values)
            if gain is not None:
                found.append(gain)
        return found

    def open_round(self, number: int, rows: Iterable[Mapping[str, Any]], *, noise: "Noise") -> Balance:
        """The balance of round `number`, from now on the current one: as it
        was written, else drawn over the curve of the earlier rounds' `rows`
        and written."""
        if number < 1:
            raise ValueError(f"the rounds that have a balance start at 1, got {number}")
        rows = list(rows)
        self.note(rows)
        if number not in self._opened:
            self._opened[number] = self._drawn(number, rows, noise)
            self.save()
        self.current = self._opened[number]
        return self.current

    def close_round(self, number: int, rows: Iterable[Mapping[str, Any]], *, noise: "Noise") -> bool:
        """Whether round `number` added to the curve by more than noise
        (`tradeoff.grows` at `SETTLED_Z`), written with the curve a later round
        must add to: the whole curve as of now (a copy of its ids) when it did,
        else the one it was judged by. Moves the view. Round 0 is the starting
        point and counts as a change. A round that was closed stays as it was.
        Not for a starting point that failed: there is nothing to compare."""
        if number in self._closed:
            return self._closed[number].changed
        rows = list(rows)
        self.note(rows)
        changed = self._close(number, rows, noise)
        self.save()
        return changed

    def restore(
        self, starts: Mapping[str, Mapping[str, float]], flags: Mapping[int, bool], rows: Iterable[Mapping[str, Any]],
        last: int, *, noise: "Noise",
    ) -> None:
        """Rebuild what is missing of a book whose last recorded round is
        `last`: from `starts`, the starting point's values per stage as its row
        has them, the `flags` its rounds were closed with as far as they are on
        record (they stand, whatever today's noise would say), and the `rows`.
        The reference of a round that changed is the curve as of then. A round
        without a flag is closed anew, but `last`: that is the caller's, as of
        any run that ended there. The balance of `last` is drawn again from the
        rows before it. What the book has stays as it is."""
        rows = list(rows)
        self.note(rows)
        if self.start is None:
            kpis = [m.kpi for m in self.measures]
            self.starts = {stage: {kpi: _finite(values[kpi]) for kpi in kpis}
                           for stage, values in starts.items() if all(kpi in values for kpi in kpis)}
        for number in range(last + 1):
            if number not in self._closed and (number in flags or number < last):
                self._close(number, rows, noise, flags.get(number))
        if last >= 1 and last not in self._opened:
            self._opened[last] = self._drawn(last, rows, noise)
        self.save()

    def _close(
        self, number: int, rows: Sequence[Mapping[str, Any]], noise: "Noise", recorded: bool | None = None
    ) -> bool:
        """`close_round` of a round that is not closed; `recorded`: what it was closed with."""
        spread = self._spread(noise)
        found = self._standing(rows, number, spread)
        front = self._curve(found, spread)
        if number <= 0:
            changed = True
            reference = [i for i, row in found.items() if row.row.get("operator") == SEED_OPERATOR][-1:]
        else:
            before = max((n for n in self._closed if n < number), default=None)
            reference = [] if before is None else list(self._closed[before].reference)
            against = [found[i] for i in reference if i in found]
            new = [each for each in found.values() if _generation(each.row) == number]
            runs = min((each.runs for each in (*new, *against)), default=1)
            margins = self._margins(spread, runs, tradeoff.SETTLED_Z)
            changed = recorded
            if changed is None:
                changed = tradeoff.grows([each.gain for each in new], [each.gain for each in against], margins)
            if changed:
                reference = front
        self._closed[number] = _Closed(changed, tuple(reference))
        self.view = self._over(0, found, front, spread)
        self.on_curve = tuple(front)
        return changed

    def _spread(self, noise: "Noise") -> dict[str, MeasureNoise]:
        """The noise per measure of one run at the final stage, in gains."""
        return tradeoff.measure_noise(
            self.measures, self._known_start(),
            sd=lambda kpi: noise.sd(self.final, kpi), df=lambda kpi: noise.df(self.final, kpi),
        )

    def _standing(
        self, rows: Sequence[Mapping[str, Any]], last: int, spread: Mapping[str, MeasureNoise]
    ) -> "dict[str, _Standing]":
        """The combinations up to round `last` that can be on the curve, by
        id, as the document has them: full data, a gain on every measure and
        no limit broken (`tradeoff.breaks_limit`), each as last written; of
        several writings of the starting point the last with full data."""
        whole = {str(row["id"]): row for row in rows if _generation(row) <= last}
        whole = {i: row for i, row in whole.items() if has_full_data(row, self.final)}
        first = next((row for row in reversed(whole.values()) if row.get("operator") == SEED_OPERATOR), None)
        start = Start("" if first is None else first["id"], self._known_start().values)
        found: dict[str, _Standing] = {}
        margins: dict[int, dict[str, float]] = {}  # by run count: a t quantile is not cheap
        for i, row in whole.items():
            if row.get("operator") == SEED_OPERATOR and row is not first:
                continue
            values = (row.get("stage_measures") or {}).get(self.final)
            gain = None if values is None else self.gains(self.final, values)
            if gain is None:
                continue
            each = _Standing(row, gain)
            runs = each.runs if first is None else min(each.runs, _Standing(first, {}).runs)
            if runs not in margins:
                margins[runs] = self._margins(spread, runs)
            if not breaks_limit(row, self.final, self.measures, start, start.values, gain, margins[runs]):
                found[i] = each
        return found

    def _margins(self, spread: Mapping[str, MeasureNoise], runs: int, z: float = 2.0) -> dict[str, float]:
        return {m.kpi: tradeoff.margin_of(spread[m.kpi], runs, z) for m in self.measures}

    def _curve(self, found: "Mapping[str, _Standing]", spread: Mapping[str, MeasureNoise]) -> list[str]:
        on, _ = tradeoff.curve(
            {i: each.gain for i, each in found.items()},
            lambda runs: self._margins(spread, runs),
            runs={i: each.runs for i, each in found.items()},
        )
        return on

    def _drawn(self, number: int, rows: Sequence[Mapping[str, Any]], noise: "Noise") -> Balance:
        """The balance of round `number` over the curve of the rounds before it."""
        spread = self._spread(noise)
        found = self._standing(rows, number - 1, spread)
        return self._over(number, found, self._curve(found, spread), spread)

    def _over(
        self, number: int, found: "Mapping[str, _Standing]", front: Sequence[str], spread: Mapping[str, MeasureNoise]
    ) -> Balance:
        """The weights of `number` over the ranges of the curve `front`."""
        spans = tradeoff.ranges([found[i].gain for i in front], spread, self.measures, self._known_start())
        weights = balance_weights(self.seed, number, [m.kpi for m in self.measures])
        return Balance(number, weights, spans, tuple(front) if number > 0 else ())


def _generation(row: Mapping[str, Any]) -> int:
    return int(row.get("generation") or 0)


@dataclass(frozen=True)
class _Standing:
    """A row that can be on the curve, with its gains at the final stage."""

    row: Mapping[str, Any]
    gain: dict[str, float]

    @property
    def runs(self) -> int:
        """The runs per case behind its means: the final stage's, for every row alike."""
        return int(self.row.get("replicates") or 1)


# -- rows under one balance --------------------------------------------------


def rescored(
    stage_measures: Mapping[str, Mapping[str, float]], *, failed: bool, stages: Sequence[str], book: BalanceBook,
    balance: Balance | None,
) -> tuple[dict[str, float], float | None]:
    """The stage scores of a combination under `balance` (None: the book's
    current one), and its score: that of the deepest of `stages` it has
    measures of. None for a score that stays the row's own: a failed
    combination's, or when the deepest stage gives no gain. A stage without a
    gain, or with a score no number holds, has no score."""
    scores: dict[str, float] = {}
    for stage, values in stage_measures.items():
        if book.gains(stage, values) is not None:
            try:
                scores[stage] = book.score(stage, values, balance)
            except ValueError:
                continue
    deepest = next((stage for stage in reversed(stages) if stage in stage_measures), None)
    return scores, None if failed or deepest is None else scores.get(deepest)


def under_view(rows: Sequence[dict], run_dir: Path) -> list[dict]:
    """`rows` of `runs.jsonl` with every score under the run's view balance,
    as copies: each row was written with the score of its own round, and
    numbers of two rounds are not of one scale. `rows` itself when the run has
    no view (one that trades no measures, or whose starting point has not
    finished). A row without measures was never run and stays as it is; a
    failed one keeps its score, and one the view cannot score has none. A
    score that was absent stays absent."""
    book = BalanceBook._read(Path(run_dir) / "work" / BALANCE_FILE)
    if book is None or book.view is None:
        return rows  # type: ignore[return-value]
    return viewed(rows, book)


def viewed(rows: Sequence[dict], book: BalanceBook) -> list[dict]:
    """`under_view` by the run's own book, which a running search has at hand."""
    if book.view is None:
        return rows  # type: ignore[return-value]
    return [_viewed(row, book) if row.get("stage_measures") else row for row in rows]


def _viewed(row: dict, book: BalanceBook) -> dict:
    scores, score = rescored(
        row["stage_measures"], failed=bool(row.get("last_failure")), stages=row.get("stages_reached") or (),
        book=book, balance=book.view,
    )
    shown = {**row, "stage_scores": scores}
    if not row.get("last_failure"):
        shown.update({key: score for key in ("score", "public_score", "ranking_score") if row.get(key) is not None})
    shown["behaviour_values"] = {
        stage: {**kept, "score": scores[stage]} if stage in scores else kept
        for stage, kept in (row.get("behaviour_values") or {}).items()
    }
    return shown
