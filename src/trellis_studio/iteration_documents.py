"""The caller contract's Iteration, Exploration and History documents, as Optimus's `clo history` and `clo show` print
them.

The models mirror Optimus's `src/clo/models/caller.py`. They are read, never derived: a key beyond the contract passes
through, and an optional field keeps the contract's default. Vocabularies Optimus may extend stay plain strings; the
states and phases the contract closes are literals, so a document outside them is named unreadable.
"""

from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

State = Literal["running", "finished", "failed", "stopped"]
Phase = Literal["proposing", "building", "checking", "executing", "scoring", "recording"]
Verdict = Literal["met", "unmet", "inconclusive"]
AnswerValue = bool | int | float | str


class _Document(BaseModel):
    model_config = ConfigDict(extra="allow")


class Bounds(_Document):
    min: int | float | None = None
    max: int | float | None = None


class Question(_Document):
    question_id: str
    text: str
    answer_type: str
    source: str
    subject_scope: str
    measurement: str | None = None
    units: str | None = None
    bounds: Bounds | None = None
    allowed_values: list[AnswerValue] | None = None
    kind_id: str | None = None


class Predicate(_Document):
    comparator: str
    threshold: AnswerValue


class Summary(_Document):
    summary_id: str
    question_id: str
    operation: str
    predicate: Predicate | None = None


class Objective(_Document):
    summary_id: str
    sense: str


class Mechanical(_Document):
    comparator: str
    threshold: int | float
    type: Literal["mechanical"]
    summary_id: str
    relative: str | None = None


class Interpretive(_Document):
    type: Literal["interpretive"]
    text: str
    reference: str | None = None


Condition = Annotated[Mechanical | Interpretive, Field(discriminator="type")]


class Assessment(_Document):
    condition: Condition
    status: Verdict
    reason: str


class Reduction(_Document):
    summary_id: str
    value: int | float | None
    total: int
    available: int
    missing: int


class RoleUsage(_Document):
    role: str
    model: str | None
    elapsed_seconds: int | float
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: int | float | None = None


class Identity(_Document):
    plugin: str
    revision: str


class Sample(_Document):
    number: int
    files: list[str]
    settings: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class Answer(_Document):
    question: str
    file: str | None = None
    sample: int | None = None
    note: str | None = None
    value: AnswerValue


class UnavailableAnswer(_Document):
    question: str
    file: str | None = None
    sample: int | None = None
    note: str | None = None
    unavailable: str


class Run(_Document):
    id: str
    state: State
    phase: Phase
    output_dir: str
    requested: int
    realized: int
    file_count: int
    samples: list[Sample]
    answers: list[Answer | UnavailableAnswer]
    summaries: list[Reduction]
    usage: list[RoleUsage]
    error: str | None
    limitation: str | None = None


class Edit(_Document):
    summary: str
    diff: str


class _Assignment(_Document):
    branch: str
    context: str = ""
    questions: list[Question]
    summaries: list[Summary] = Field(default_factory=list)
    sample_count: int
    inputs: dict[str, str] = Field(default_factory=dict)
    controls: dict[str, Any] = Field(default_factory=dict)
    reference: str | None = None


class Iteration(_Assignment):
    id: str
    kind: Literal["iteration"]
    previous: str | None
    state: State
    started_at: AwareDatetime
    ended_at: AwareDatetime | None
    phase: Phase
    request: str | None
    reason: str | None = None
    change: Edit | None
    repairs: list[str]
    artifact: str | None = None
    plugin: Identity
    runs: list[Run]
    combined: list[Reduction] = Field(default_factory=list)
    assessments: list[Assessment] = Field(default_factory=list)
    usage: list[RoleUsage]
    lesson: str | None
    error: str | None
    actions: list[str]


class Exploration(_Assignment):
    goal: str
    scope: str
    max_tries: int
    first_idea: str | None = None
    objective: Objective | None = None
    conditions: list[Condition] = Field(default_factory=list)
    source: str | None = None
    id: str
    kind: Literal["exploration"]
    state: State
    started_at: AwareDatetime
    ended_at: AwareDatetime | None
    phase: Phase
    assessments: list[Assessment]
    target: Verdict | None
    stop_reason: str | None
    start: str | None
    baseline: Run | None = None
    tries: list[Iteration]
    choices: list[str]
    selected: str | None
    usage: list[RoleUsage]
    error: str | None
    actions: list[str]


class Unreadable(BaseModel):
    """A document Trellis cannot read, standing in its place so the others still show."""

    kind: Literal["unreadable"]
    id: str | None
    message: str


class HistoryPage(BaseModel):
    branch: str
    page: int
    next_page: int | None
    items: list[Iteration | Exploration | Unreadable]


def _why(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(part) for part in found['loc'])}: {found['msg']}" for found in error.errors())


def read_item(document: Any) -> Iteration | Exploration | Unreadable:
    """`document` as the Iteration or Exploration it is, or the unreadable stand-in that names why it is not."""
    identifier = document.get("id") if isinstance(document, dict) else None
    name = identifier if isinstance(identifier, str) else None
    if not isinstance(document, dict):
        return Unreadable(kind="unreadable", id=None, message="The document is not an object.")
    try:
        match document.get("kind"):
            case "iteration":
                return Iteration.model_validate(document)
            case "exploration":
                return Exploration.model_validate(document)
            case other:
                message = f"kind: {other!r} is neither an iteration nor an exploration."
                return Unreadable(kind="unreadable", id=name, message=message)
    except ValidationError as error:
        return Unreadable(kind="unreadable", id=name, message=_why(error))
