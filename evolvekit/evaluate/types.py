"""Result types for the evaluation cascade.

The central invariant, and the whole reason this package exists: `EvalResult.score`
is always a finite float. A gate violation is a penalty, a crashed command is
`evaluate.failure_score`, and only stage 0 may additionally set `rejected`.
`None` scores are what starved v1's search of gradient.
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ["StageOutcome", "EvalResult"]


@dataclass
class StageOutcome:
    """What one rung of the cascade produced."""

    stage_id: str
    ok: bool
    kpis: dict[str, float] = field(default_factory=dict)
    vector_kpis: dict[str, list[float]] = field(default_factory=dict)
    """List-valued KPIs, e.g. one entry per evaluated instance. They never
    reach the score (which needs scalars) -- they exist so the behaviour
    signature can be per-instance instead of per-mean."""
    kpi_cv: dict[str, float | None] = field(default_factory=dict)
    """Per-KPI coefficient of variation across the runs of a `seeds: N` stage.
    Empty for a single run. Zero for a KPI every run agreed on."""
    kpi_var: dict[str, float] = field(default_factory=dict)
    """Per scalar KPI, the sample variance (n - 1) of *one run* of the
    stage-level value, over the seeds of a `seeds: N` stage. On a per-instance
    stage, `fmean(vector_var[<kpi>_per_instance]) / M` over its M instances.
    Empty with one seed. What `evaluate/noise.py` pools."""
    vector_var: dict[str, list[float]] = field(default_factory=dict)
    """Per vector KPI, per element, the sample variance over seeds; on a
    per-instance stage `<kpi>_per_instance` holds each instance's, in raw
    units (`<obj>_pct_of_baseline` its percent twin). Empty with one seed."""
    seed_runs: dict[str, list[float]] = field(default_factory=dict)
    """Per scalar KPI, the value of each seed's run, in the order of `seed_list`
    (filled with one seed too: the seed's run is the reference of a pair)."""
    seed_vectors: dict[str, list[list[float]]] = field(default_factory=dict)
    """Per vector KPI, per seed, the vector that seed's run reported."""
    seed_list: tuple[int, ...] = ()
    """The seeds that were run, in order."""
    instance_durations: list[float] = field(default_factory=list)
    """On a per-instance stage: per instance, the mean duration of its runs."""
    runs: int = 1
    """How many times this stage's command was executed (`stage.seeds`)."""
    text_feedback: str = ""
    """Optional prose from the evaluator, truncated to `stages.FEEDBACK_LIMIT`.
    The KPIs say what a candidate scored; this is where an evaluator says which
    instance it lost on, or that it used a tenth of its time budget."""
    score: float | None = None
    failure: str | None = None
    stderr: str = ""
    stdout: str = ""
    duration_s: float = 0.0
    skipped: bool = False
    private: bool = False
    params: dict[str, object] | None = None
    """The configuration a candidate resolved to, when the problem declares
    `problem.parameters`: set by the static stage, which is where it is
    validated -- before it can cost any solver time."""
    argv: tuple[str, ...] = ()
    """The command line that was run, for the failure report: "which instance,
    which seed, which flags" is the first question about a crashed solver."""
    stdout_log: str = ""
    stderr_log: str = ""
    """Where the run's complete output was kept (`evaluate/process.py`)."""
    raced_out: str | None = None
    """Set on a per-instance stage's outcome when the candidate was stopped by
    the stage's `race` rule: how many instances it had finished and how far
    behind it was. Not a failure -- nothing went wrong."""
    host_busy: float | None = None
    """The share of all logical CPUs that were busy -- with anything -- while
    this run was going (`evaluate/hostload.py`). `None` for a lookup, and on a
    platform that cannot say."""
    cached: bool = False
    """Looked up in `work/cache/` rather than run: the same candidate, stage,
    instance and seed had already been evaluated (`evaluate/cache.py`)."""
    abandoned: bool = False
    """Stopped, or never started, because the run was stopped -- its time
    limit or a stop request (`evolvekit/stopping.py`). Not a failure: nothing
    went wrong, and the resumed run evaluates it again."""
    instance_names: tuple[str, ...] = ()
    """For a stage that runs per instance: the instances, in the order of every
    `<kpi>_per_instance` list in `vector_kpis`."""


@dataclass
class EvalResult:
    """The finalised verdict for one candidate."""

    score: float
    rejected: bool = False
    reject_reason: str | None = None
    kpis: dict[str, float] = field(default_factory=dict)
    kpi_cv: dict[str, float | None] = field(default_factory=dict)
    """The spread of each KPI over a stochastic stage's runs, merged across
    stages the way `kpis` is. Recorded, never scored: the search ranks by the
    mean, and this is here so a human can see when the mean was a coin toss."""
    penalty_total: float = 0.0
    penalty_terms: dict[str, float] = field(default_factory=dict)
    stage_scores: dict[str, float] = field(default_factory=dict)
    stage_measures: dict[str, dict[str, float]] = field(default_factory=dict)
    """With `evaluate.score.measures`: per command stage reached, the values of
    the traded measures there (`kpis` keeps only the deepest stage's). What a
    score of another round's balance is computed from. Empty in any other run."""
    stages_reached: list[str] = field(default_factory=list)
    outcomes: list[StageOutcome] = field(default_factory=list)
    public_score: float | None = None
    private_score: float | None = None
    generalization_gap: float | None = None
    ranking_score: float | None = None
    """`score` discounted by the hold-out gap; see `scoring.ranking_score`."""
    last_failure: str | None = None
    feedback: dict[str, str] = field(default_factory=dict)
    """The `text_feedback` each command stage reported, keyed by stage id. Only
    the deepest non-empty one reaches a prompt; the rest are kept for the record
    and for `preflight`."""
    behaviour_signatures: dict[str, str] = field(default_factory=dict)
    """One fingerprint per command stage reached; see `evaluate/signature.py`."""
    behaviour_values: dict[str, dict] = field(default_factory=dict)
    """Per command stage reached, what the noise twin rule compares:
    `{"kpis": {...}, "vectors": {...}, "score": float}`, the compared numbers
    rounded to `signature_digits` and the stage score (`signature.Behaviour`);
    with `evaluate.score.measures` the traded measures too (`"measures"`)."""
    behaviour_twin_id: str | None = None
    """The earlier candidate this one behaved identically to, if any. Set
    together with `rejected`: a twin keeps its KPIs and its score for the
    record, but buys no further stages and never enters the archive."""
    params: dict[str, object] | None = None
    """The validated configuration (see `StageOutcome.params`), as data."""
    raced_out: str | None = None
    """Why the final stage was not finished, when that was the stage's `race`
    rule and not a failure."""
    gated: str | None = None
    """The gate this candidate broke (`evaluate.gates`), as `"missed = 2 > 0"`,
    or the traded measure it loses too much on (`at_worst`), as `"gives up more
    than 10 % on cost"`. It keeps its score, is not promoted and does not
    compete; nothing failed."""
    veto: str | None = None
    """Why a candidate that finished the final stage does not compete, when
    that is its hold-out: `"holdout below the seed's <value>"`
    (`evaluate.holdout_veto`). `None` for every other candidate."""
    holdout_margin: float | None = None
    """The noise margin its hold-out was judged with (`Cascade.holdout_margin`):
    `0.0` with no noise estimate, the literal rule. `None` when it did not
    finish with a hold-out score."""
    abandoned: str | None = None
    """Why its evaluation did not finish, when the run was stopped in the
    middle of it (`evolvekit/stopping.py`). The driver records nothing of such
    a generation; the resumed run evaluates it again."""
    competes: bool = False
    """True once the candidate has finished the final stage -- hold-out
    included -- without a failure; see `cascade.finished_final_stage`. Only such
    a score is comparable with another, so only such a candidate is ranked,
    archived or bred from. `score` stays finite either way."""
    commit: str | None = None
    """For a tree problem: the commit of the candidate's tree, once it was made."""

    @property
    def max_kpi_cv(self) -> float:
        """The noisiest KPI's spread, or 0.0. One number for a summary line."""
        return max((v for v in self.kpi_cv.values() if v is not None), default=0.0)

    @property
    def deepest_stage(self) -> str | None:
        return self.stages_reached[-1] if self.stages_reached else None
