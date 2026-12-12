"""The prompt skeleton: a stable prefix and a bounded body.

Two messages, always in this shape:

    system  role + protocol + problem context + the frozen skeleton
            -- byte-identical across a whole run, so prefix caching works
    user    parent block + score breakdown + what was tried on this parent
            + operator instruction
            -- bounded; nothing here grows with the number of generations

Deliberately absent, per the post-mortem: verbatim source of the top-3
candidates, a 400-line brief, and a separate reflection call. The feedback the
model gets is the parent's own score breakdown and a ledger of the parent's
last children: what each changed (computed locally) and what came of it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from evolvekit.candidate import Candidate
from evolvekit.config import Config
from evolvekit.evaluate.types import EvalResult

__all__ = [
    "build_messages",
    "system_prompt",
    "problem_sections",
    "user_prompt",
    "Inspiration",
    "LedgerEntry",
    "LEDGER_LINES",
    "LEDGER_LINE_LIMIT",
    "OPERATOR_INSTRUCTIONS",
    "big_step_reason",
    "FAILURE_LIMIT",
    "FEEDBACK_LIMIT",
    "FEEDBACK_LINES",
    "SCRATCHPAD_LIMIT",
    "latest_feedback",
]

FAILURE_LIMIT = 2000

FEEDBACK_LIMIT = 2000
FEEDBACK_LINES = 20
"""The evaluator's own note, bounded twice: the framework already truncated it
to 2,000 characters when it read the stage output, and the prompt takes at most
twenty lines of that. Bounded on both axes because the size of a run's prompts
must not depend on how chatty somebody's evaluator is feeling."""

SCRATCHPAD_LIMIT = 40
"""The meta-scratchpad is bounded in lines, not characters, because the whole
point of it is that it stays a short list of lessons."""


@dataclass(frozen=True)
class Inspiration:
    """An elite from another cell, offered to the prompt.

    Only `crossover` carries `block`; every other operator sees the delta
    summary alone. That is the proposal's rule -- "what changed and why, not
    the code" -- with the one exception that crossover cannot be performed
    without seeing both sides. On a tree problem the block is a diff, and it
    is what "what changed" is, so there every operator is given it
    (`tree_prompts`).
    """

    id: str
    summary: str
    score_line: str
    block: str | None = None


LEDGER_LINES = 5
LEDGER_LINE_LIMIT = 160
"""The ledger of what was tried on a parent: at most five lines, each at most
160 characters as printed (its `- ` bullet included), so the prompt does not
grow with the run however many children a parent has had."""

_BULLET = "- "
_CUT = "..."


def _one_line(text: str) -> str:
    """Every whitespace run -- newlines, U+2028/U+2029, `\\x85` included -- as one space."""
    return re.sub(r"\s+", " ", text).strip()


@dataclass(frozen=True)
class LedgerEntry:
    """One child of the parent: who it is, which operator made it, what it
    changed (`None`: nothing was applied) and what came of it, in words."""

    id: str
    operator: str
    change: str | None
    outcome: str

    def line(self) -> str:
        """One physical line that fits `LEDGER_LINE_LIMIT` once bulleted. Too
        long, the change is cut first (down to `...`), then the outcome; a cut
        outcome that was quoted keeps its closing backtick."""
        limit = LEDGER_LINE_LIMIT - len(_BULLET)
        head = f"`{_one_line(self.id)}` {_one_line(self.operator)}"
        outcome = _one_line(self.outcome)
        if self.change is None:
            fixed = len(head) + len(" -> ")
            return f"{head} -> {_cut_outcome(outcome, limit - fixed)}"[:limit]
        change = _one_line(self.change)
        fixed = len(head) + len(": ") + len(" -> ") + len(outcome)
        if fixed + len(change) <= limit:
            return f"{head}: {change} -> {outcome}"
        room = limit - fixed
        if room >= len(_CUT):
            return f"{head}: {change[: room - len(_CUT)]}{_CUT} -> {outcome}"
        fixed = len(head) + len(": ") + len(_CUT) + len(" -> ")
        return f"{head}: {_CUT} -> {_cut_outcome(outcome, limit - fixed)}"[:limit]


def _cut_outcome(outcome: str, room: int) -> str:
    if len(outcome) <= room:
        return outcome
    tail = _CUT + "`" if outcome.endswith("`") else _CUT
    return outcome[: max(0, room - len(tail))] + tail


def _ledger_section(ledger: Sequence[LedgerEntry]) -> str:
    """"## What was tried on this parent", or nothing when the parent has no
    recorded child: at most `LEDGER_LINES` entries, newest first."""
    entries = list(ledger)[:LEDGER_LINES]
    if not entries:
        return ""
    lines = "\n".join(f"{_BULLET}{entry.line()}" for entry in entries)
    return (
        "\n## What was tried on this parent\n"
        "Newest first: child, operator, what it changed -> what came of it "
        "(score change against this parent).\n"
        f"{lines}\n"
    )

_PROTOCOL = """\
You improve one fenced region of a Python file. The rest of the file is fixed \
and you must not restate it.

Hard rules:
- Return ONLY the new contents of the evolve block, in the requested format.
- Keep every function the block already defines, with the same names and \
signatures; the fixed skeleton calls them.
- Standard library only. No I/O, no imports of os/sys/subprocess/pathlib.
- No explanation outside the code or diff blocks. No commentary, no preamble.
"""

_DIFF_FORMAT = """\
Reply with one or more SEARCH/REPLACE blocks and nothing else:

<<<<<<< SEARCH
(text copied exactly from the current block)
=======
(the replacement text)
>>>>>>> REPLACE

The SEARCH text must match the current block character for character. Prefer \
two or three small, surgical blocks over one large one.
"""

_REWRITE_FORMAT = """\
Reply with the complete new block inside a single ```python fence and nothing \
else.
"""

OPERATOR_INSTRUCTIONS = {
    "diff": (
        "Make one focused improvement to the heuristic. Change as little as "
        "possible while plausibly improving the score."
    ),
    "rewrite": (
        "Rewrite the block. Keep what evidently works in the parent and replace "
        "the part you believe is limiting the score."
    ),
    "big_step": (
        "This is a big step. Propose a "
        "structurally different heuristic rather than a tweak of the parent. "
        "Reason about why the parent's scoring rule mis-ranks its options, then "
        "write a rule based on a different principle."
    ),
    "crossover": (
        "Combine the two blocks below. Take the mechanism that evidently works "
        "in the current block and the idea that evidently works in the "
        "inspiration, and write one block that has both. It must be a genuine "
        "combination, not either parent restated."
    ),
}


def big_step_reason(
    *, scheduled: bool, every: int, stagnant: int, previous: LedgerEntry | None = None, traded: bool = False
) -> str:
    """Why this big step is being taken: the trigger that fired. The schedule
    wins when both hold, since the step would have come anyway. With an
    earlier big step in the run, its ledger line follows: what it tried and
    what came of it. `traded`: the run trades measures, so what stands still
    is its trade-off."""
    if scheduled:
        reason = f"This big step is scheduled: one every {every} generation(s)."
    else:
        what = "the search has not improved" if not traded else "nothing was added to the trade-off"
        reason = f"This big step is due because {what} for {stagnant} generation(s)."
    if previous is None:
        return reason
    line = previous.line()
    # A cut line ends in `...`, a quoted failure in its backtick: no full stop after either.
    end = "" if line.endswith((_CUT, "`")) else "."
    return f"{reason} The previous big step: {line}{end}"


def _bullet_section(title: str, items: "tuple[str, ...] | list[str]") -> str:
    """One optional `## title` section built from a bullet list, or nothing.

    Everything here comes from `problem:` in the config, which does not change
    during a run, so the section is as cacheable as the rest of the system
    prompt. An empty list renders nothing at all rather than an empty heading:
    a section saying "- none" is a section the model has to read.
    """
    if not items:
        return ""
    body = "\n".join(f"- {item}" for item in items)
    return f"\n## {title}\n{body}\n"


def _prose_section(title: str, text: str) -> str:
    body = text.strip()
    return f"\n## {title}\n{body}\n" if body else ""


def _parameter_section(config: Config) -> str:
    """The declared space, so that a model proposes values that will validate.

    A configuration outside its declared range is rejected by the static stage
    before it costs any solver time; saying the ranges here is cheaper still.
    """
    space = config.problem.parameters
    if space is None:
        return ""
    lines = []
    for p in space:
        if p.numeric:
            domain = f"{p.type} in [{p.low:g}, {p.high:g}]" + (", log scale" if p.log else "")
        elif p.type == "bool":
            domain = "bool"
        else:
            domain = "one of " + ", ".join(repr(c) for c in p.choices)
        lines.append(f"- `{p.name}`: {domain}; default {p.default!r}" + (f" -- {p.help}" if p.help else ""))
    constraints = ""
    if space.constraints:
        constraints = (
            "\nConstraints on these values (a configuration that breaks one is rejected before "
            "it is evaluated):\n"
            + "\n".join(
                f"- `{c.text}`" if c.says == c.text else f"- {c.says}: `{c.text}`"
                for c in space.constraints
            )
            + "\n"
        )
    return (
        "\n## Parameters `configure()` returns\n"
        + "\n".join(lines)
        + "\nReturn a dict with these keys. A value outside its range, or an unknown key, "
        "is rejected before it is evaluated. `configure()` may compute its values, but it "
        "takes no arguments and must return plain numbers, booleans and strings.\n"
        + constraints
    )


def system_prompt(config: Config, skeleton_prefix: str, skeleton_suffix: str) -> str:
    """The cache-friendly half. Identical for every call in a run."""
    return f"""\
You are an optimisation engineer evolving a single heuristic.

{problem_sections(config)}
## The fixed skeleton (you may NOT change this)
```python
{skeleton_prefix.rstrip()}
    ...your block goes here...
{skeleton_suffix.rstrip()}
```

## Protocol
{_PROTOCOL}"""


def problem_sections(config: Config) -> str:
    """The problem's own sections of the system prompt (`## Problem` to `## Scoring`),
    without the skeleton: what a tree problem's prompt shares with a skeleton's."""
    problem = config.problem
    description = problem.description.strip() or (
        "Improve the evolve block so the evaluator's score goes up."
    )
    # Named, headed sections rather than sentences buried in the description.
    # The second Phase C circle-packing run is the reason: every one of its
    # fifteen candidates was a hand-placed arrangement, because the one
    # sentence that mentioned the skeleton's time-bounded-search helpers sat in
    # the middle of a paragraph about the referee.
    tools = _bullet_section("Tools your block may call and rely on", problem.tools)
    constraints = _bullet_section("Constraints", problem.constraints)
    novelty = _prose_section("What counts as a new candidate here", problem.what_counts_as_new)
    parameters = _parameter_section(config)
    objective = config.evaluate.score
    direction = "higher is better" if objective.direction == "maximize" else "lower is better"
    penalties = (
        "\n".join(
            f"- {p.kpi} (weight {p.weight:g}, {p.scale}) is subtracted from the score"
            for p in config.evaluate.penalties
        )
        or "- none"
    )
    scoring = (
        f"Objective KPI: `{objective.objective}` ({direction}). Reported score is always "
        "maximised, so a larger reported score is always better."
    )
    if objective.measures:
        named = [f"`{m.kpi}` ({'higher' if m.direction == 'maximize' else 'lower'} is better)"
                 for m in objective.measures]
        scoring = (
            f"Objective: a trade-off between {', '.join(named[:-1])} and {named[-1]}. The score is the round's "
            "balance of them: the gain against the starting point on the measure that is worst off under the "
            "round's weights. The weights change every round, so a larger score is better within a round, and "
            "scores of two rounds do not compare. "
            "A gain on one measure that costs nothing on the others always counts."
        )
    return f"""\
## Problem
{description}
{tools}{constraints}{novelty}{parameters}
## Scoring
{scoring}
Penalties (violations lower the score, they never invalidate a candidate):
{penalties}
"""


def _score_breakdown(result: EvalResult | None, parent: Candidate, *, kept: Sequence[str] = ()) -> str:
    """`kept` (`evaluate.kept_kpis`) are the measures no model is shown."""
    score = result.score if result is not None else parent.score
    if score is None:
        return "No score yet -- this is the first candidate."
    lines = [f"score: {score:.6g} (higher is better)"]
    kpis = result.kpis if result is not None else parent.kpis
    kpis = {k: v for k, v in kpis.items() if k not in kept}
    if kpis:
        lines.append(
            "kpis: "
            + ", ".join(f"{k}={v:.6g}" for k, v in sorted(kpis.items()))
        )
    terms = result.penalty_terms if result is not None else {}
    active = {k: v for k, v in terms.items() if v}
    if active:
        lines.append(
            "penalties applied: "
            + ", ".join(f"-{v:.6g} from {k}" for k, v in sorted(active.items()))
        )
    stages = result.stages_reached if result is not None else parent.stages_reached
    if stages:
        lines.append(f"stages reached: {', '.join(stages)}")
    gap = result.generalization_gap if result is not None else parent.generalization_gap
    if gap is not None:
        lines.append(f"public-minus-private gap: {gap:+.6g}")
    return "\n".join(lines)


def latest_feedback(result: EvalResult | None, parent: Candidate) -> str:
    """The deepest stage's `text_feedback` for this parent, or `""`.

    Deepest rather than first: the proxy stage's note is about five instances
    and the full stage's about twenty, so if the candidate got as far as the
    second one then the second one is the truth. `stages_reached` is already in
    cascade order, which makes the answer a reverse scan over it.
    """
    feedback = (result.feedback if result is not None else parent.feedback) or {}
    if not feedback:
        return ""
    stages = (
        result.stages_reached if result is not None else parent.stages_reached
    ) or []
    for stage_id in reversed(stages):
        note = feedback.get(stage_id, "").strip()
        if note:
            return note
    # No stage list -- a record written before stages were logged, say. Take
    # whatever there is rather than dropping a note that exists.
    return next((v.strip() for v in feedback.values() if v.strip()), "")


def _feedback_section(result: EvalResult | None, parent: Candidate) -> str:
    """What the evaluator said about this parent, in the evaluator's own words.

    The score breakdown above it is a vector of numbers, and a vector of
    numbers cannot say "you lost on the Weibull instances" or "you used 0.1 %
    of your time budget". OpenEvolve found stage artefacts to be the single
    most useful thing a prompt can carry; this is the same channel for a stage
    that *succeeded*.
    """
    note = latest_feedback(result, parent)
    if not note:
        return ""
    body = "\n".join(note.splitlines()[:FEEDBACK_LINES])[:FEEDBACK_LIMIT]
    return f"\n## Evaluator notes\n{body}\n"


def _inspiration_section(inspirations: "list[Inspiration] | tuple[Inspiration, ...]") -> str:
    if not inspirations:
        return ""
    lines = ["\n## Other candidates in the archive (do not copy them verbatim)"]
    for item in inspirations:
        lines.append(f"- `{item.id}` -- {item.summary} [{item.score_line}]")
        if item.block is not None:
            lines.append(f"\n```python\n{item.block.rstrip()}\n```\n")
    return "\n".join(lines) + "\n"


def _scratchpad_section(scratchpad: str | None) -> str:
    if not scratchpad or not scratchpad.strip():
        return ""
    lines = scratchpad.strip().splitlines()[:SCRATCHPAD_LIMIT]
    return "\n## Notes from earlier generations\n" + "\n".join(lines) + "\n"


def user_prompt(
    parent: Candidate,
    result: EvalResult | None,
    operator: str,
    *,
    best_score: float | None = None,
    inspirations: "list[Inspiration] | tuple[Inspiration, ...]" = (),
    scratchpad: str | None = None,
    extra_instruction: str | None = None,
    ledger: Sequence[LedgerEntry] = (),
    kept: Sequence[str] = (),
) -> str:
    """The bounded half. Size does not grow with the run.

    The parent's own failure artefact is not shown: a parent always finished
    its evaluation, so that section was always empty. What failed is what the
    parent's children did, and `ledger` says it."""
    instruction = OPERATOR_INSTRUCTIONS.get(
        operator, OPERATOR_INSTRUCTIONS["rewrite"]
    )
    if extra_instruction:
        instruction = f"{instruction}\n\n{extra_instruction.strip()}"
    fmt = _DIFF_FORMAT if operator == "diff" else _REWRITE_FORMAT

    context = ""
    if best_score is not None and (result.score if result else parent.score) is not None:
        current = result.score if result else parent.score
        assert current is not None
        delta = current - best_score
        context = (
            f"\nBest score in the archive so far: {best_score:.6g} "
            f"(this parent is {delta:+.6g} against it).\n"
        )

    return f"""\
## Current block (generation {parent.generation}, operator that produced it: {parent.operator})
```python
{parent.block.rstrip()}
```

## How it scored
{_score_breakdown(result, parent, kept=kept)}
{_feedback_section(result, parent)}\
{context}{_inspiration_section(inspirations)}{_scratchpad_section(scratchpad)}\
{_ledger_section(ledger)}
## Your task
{instruction}

{fmt}"""


def build_messages(
    config: Config,
    *,
    skeleton_prefix: str,
    skeleton_suffix: str,
    parent: Candidate,
    result: EvalResult | None,
    operator: str,
    best_score: float | None = None,
    inspirations: "list[Inspiration] | tuple[Inspiration, ...]" = (),
    scratchpad: str | None = None,
    extra_instruction: str | None = None,
    ledger: Sequence[LedgerEntry] = (),
) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": system_prompt(config, skeleton_prefix, skeleton_suffix),
        },
        {
            "role": "user",
            "content": user_prompt(
                parent,
                result,
                operator,
                best_score=best_score,
                inspirations=inspirations,
                scratchpad=scratchpad,
                extra_instruction=extra_instruction,
                ledger=ledger,
                kept=config.evaluate.kept_kpis,
            ),
        },
    ]
