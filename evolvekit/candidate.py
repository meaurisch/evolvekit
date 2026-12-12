"""The candidate record and the EVOLVE-BLOCK splicing that produces one.

The record carries `parent_id`, `inspiration_ids`, `operator` and `model` from
day one even though Phase A only ever fills the first and third: Phase B's
MAP-Elites archive and crossover operator read exactly these fields, and
back-filling a JSONL log after the fact is not a thing anyone enjoys.
"""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any

__all__ = [
    "Candidate",
    "SEED_OPERATOR",
    "BlockError",
    "extract_block",
    "splice_block",
    "complexity_of",
    "block_hash",
]


SEED_OPERATOR = "human-seed"
"""The `operator` of the candidate the run started from: the baseline every
improvement is measured against."""


class BlockError(ValueError):
    """The skeleton's EVOLVE-BLOCK markers are missing or malformed."""


def extract_block(source: str, start: str, end: str) -> tuple[str, str, str]:
    """Split `source` into (prefix, block, suffix) around the marker pair."""
    starts = [i for i, line in enumerate(source.splitlines()) if line.strip() == start]
    ends = [i for i, line in enumerate(source.splitlines()) if line.strip() == end]
    if len(starts) != 1 or len(ends) != 1:
        raise BlockError(
            f"expected exactly one {start!r} and one {end!r} line, "
            f"found {len(starts)} and {len(ends)}"
        )
    if ends[0] <= starts[0]:
        raise BlockError(f"{end!r} appears before {start!r}")
    lines = source.splitlines(keepends=True)
    prefix = "".join(lines[: starts[0] + 1])
    block = "".join(lines[starts[0] + 1 : ends[0]])
    suffix = "".join(lines[ends[0] :])
    return prefix, block, suffix


def splice_block(source: str, new_block: str, start: str, end: str) -> str:
    """Return `source` with its evolve block replaced by `new_block`."""
    prefix, _, suffix = extract_block(source, start, end)
    body = new_block if new_block.endswith("\n") else new_block + "\n"
    return prefix + body + suffix


def complexity_of(block: str) -> int:
    """AST node count -- the Phase B archive's second grid axis."""
    try:
        return sum(1 for _ in ast.walk(ast.parse(block)))
    except (SyntaxError, ValueError):  # ValueError: a null byte, or a lone surrogate (a diff's non-UTF-8 byte)
        return -1


def block_hash(block: str) -> str:
    """Stable 12-hex fingerprint of a block, for de-duplication."""
    normalised = "\n".join(
        line.rstrip() for line in block.strip().splitlines() if line.strip()
    )
    return hashlib.sha256(normalised.encode("utf-8", errors="surrogateescape")).hexdigest()[:12]


@dataclass
class Candidate:
    """One point in the search space, plus everything the ledger records."""

    id: str
    generation: int
    block: str
    source: str
    operator: str
    model: str = ""
    provider: str = ""
    parent_id: str | None = None
    inspiration_ids: list[str] = field(default_factory=list)
    role: str = "small"
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    # filled in by the cascade
    score: float | None = None
    rejected: bool = False
    reject_reason: str | None = None
    kpis: dict[str, float] = field(default_factory=dict)
    kpi_cv: dict[str, float | None] = field(default_factory=dict)
    """How much each KPI moved between the runs of a `seeds: N` stage. Empty
    when every stage ran once, which is the deterministic-evaluator case."""
    penalty_total: float = 0.0
    stage_scores: dict[str, float] = field(default_factory=dict)
    stage_measures: dict[str, dict[str, float]] = field(default_factory=dict)
    """With `evaluate.score.measures`: per command stage reached, the values of
    the traded measures there, from which every round's balance scores it anew.
    Empty, and not on the row, in any other run."""
    balance_round: int | None = None
    """With `evaluate.score.measures`: the round whose balance the scores of
    its row are under, the one it was evaluated in. `None`, and not on the
    row, in any other run."""
    stages_reached: list[str] = field(default_factory=list)
    public_score: float | None = None
    private_score: float | None = None
    generalization_gap: float | None = None
    ranking_score: float | None = None
    """What the search ranks by: the public score discounted by the hold-out
    gap (`evaluate.holdout_penalty`). At the default penalty of 0 it equals the
    public score; the hold-out acts through `veto` instead. The raw scores
    above are never touched."""
    last_failure: str | None = None
    feedback: dict[str, str] = field(default_factory=dict)
    """What each command stage's evaluator said in prose, keyed by stage id. A
    failure artefact says why a candidate did not run; this says what it did
    when it did. The deepest non-empty entry is what the next prompt shows."""
    tokens_in: int = 0
    tokens_out: int = 0
    usd: float = 0.0
    # -- Phase B: archive placement and the novelty filter -----------------
    cell: list[int] | None = None
    novelty: str | None = None
    """`None`; `"no_op"` (structurally identical to its parent) or
    `"duplicate"` (structurally identical to another archived candidate),
    both caught before any evaluation; `"behavioural"` -- structurally
    different, but it produced identical KPIs to an earlier candidate at some
    stage, so it was stopped there; or `"near"` -- similar to but not identical
    to an earlier candidate, which is the one verdict that does **not** reject:
    a near-duplicate is evaluated and flagged."""
    twin_id: str | None = None
    near_twin_id: str | None = None
    """The archived candidate this one came closest to, when the similarity
    gate flagged it. Set together with `similarity` and `novelty="near"`."""
    similarity: float | None = None
    """Cosine similarity to `near_twin_id`, by whichever method
    `search.novelty.near.method` names."""
    behaviour_twin_id: str | None = None
    """The earlier candidate whose behaviour this one reproduced: exactly, or
    within the run's noise on a noisy stage (`evaluate/signature.py`)."""
    behaviour_signatures: dict[str, str] = field(default_factory=dict)
    """One fingerprint per command stage reached, keyed by stage id."""
    behaviour_values: dict[str, dict] = field(default_factory=dict)
    """Per command stage reached, the numbers the noise twin rule compared and
    the stage score (`{"kpis", "vectors", "score"}`, and with
    `evaluate.score.measures` the traded `"measures"`): what a resumed run
    compares later children with. Empty on a row written before it."""
    params: dict[str, Any] | None = None
    """The configuration this candidate resolved to, as data, when the problem
    declares `problem.parameters`. Validated by the static stage; what the
    stage commands were given; what `status`, the dashboard and the model-free
    operators read instead of parsing code."""
    raced_out: str | None = None
    """Why the final stage was not finished, when that was the stage's `race`
    rule: the candidate was clearly behind after a few instances."""
    gated: str | None = None
    """The gate it broke (`evaluate.gates`), as `"missed = 2 > 0"`, or what it
    gives up too much of (`at_worst` of a traded measure): it is not
    competing, and nothing failed. `None` for every other candidate."""
    veto: str | None = None
    """`"holdout below the seed's <value>"` when the candidate finished the
    final stage but its private score is below the seed's
    (`evaluate.holdout_veto`): it does not compete. `None` otherwise."""
    holdout_margin: float | None = None
    """The noise margin the veto judged its hold-out with (`0.0`: the literal
    rule). `None` on a row that did not finish with a hold-out score, and on
    a row written before the margin existed, which is judged literally."""
    replicates: int = 0
    """How many runs its final-stage score is the mean of: the final stage's
    `seeds` when recorded. 0 is unknown (a row written before it), read as the
    final stage's `seeds`; the archive's elite rule reads it as equal to any."""
    competes: bool = True
    """False when the candidate did not finish the final stage -- a failed
    evaluation, a proxy-only candidate, a final stage skipped by the daily cap,
    a hold-out run that failed -- or finished it with a hold-out below the
    seed's (`veto`, `evaluate.holdout_veto`). It keeps its finite `score` for
    the record, but the candidate is never ranked, archived or bred from. True
    by default because a row written before this field existed says nothing
    either way; `Driver.resume` settles those with
    `cascade.finished_final_stage`, and applies the veto to every row."""
    commit: str | None = None
    """For a tree problem (`problem.tree`): the commit the candidate's diff made
    on the base -- the base itself for the empty diff. `None` for a skeleton,
    and for a candidate refused before its tree was made."""

    @property
    def complexity(self) -> int:
        return complexity_of(self.block)

    @property
    def block_hash(self) -> str:
        return block_hash(self.block)

    @property
    def fitness(self) -> float | None:
        """The quantity the archive, the parent sampler and the leaderboard use."""
        return self.ranking_score if self.ranking_score is not None else self.score

    def to_record(self) -> dict[str, Any]:
        """Flat JSON row for `runs.jsonl` -- the source file itself is not inlined."""
        record = asdict(self)
        record.pop("source", None)
        if not self.stage_measures:
            record.pop("stage_measures")
        if self.balance_round is None:
            record.pop("balance_round")
        record["complexity"] = self.complexity
        record["block_hash"] = self.block_hash
        return record

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "Candidate":
        """Rebuild a candidate from a `runs.jsonl` row.

        `source` is not stored, so it comes back empty; the archive only ever
        needs the block, the scores and the lineage. Splice the block back into
        the skeleton to get a runnable module.
        """
        fields = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        data = {k: v for k, v in record.items() if k in fields}
        data.setdefault("source", "")
        for key in ("id", "generation", "block", "operator"):
            if key not in data:
                raise BlockError(f"run record is missing {key!r}")
        return cls(**data)  # type: ignore[arg-type]
