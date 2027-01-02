"""Typed HTTP contract between Studio and its browser.

One definition of every request, state view and failure that crosses `/api`. The browser's types are generated
from the schema these models produce. Loam owns the evidence records reused here and Optimus owns its report;
this module only adds the Studio-specific views, removes what the browser must not receive (artifact text, full
submitted graphs) and fixes the action vocabulary.

Open data (adapter controls, settings, descriptions) is `JsonObject`: values the browser edits or displays but
never interprets. Everything else is an explicit model.
"""

import os
from collections.abc import Sequence
from typing import Annotated, Literal

from loam.adapter import MediaFacts, MediaSaver, MediaSlot
from loam.models import (
    Answer,
    BuilderBatch,
    Companion,
    Correction,
    Diagnostic,
    DiagnosticRef,
    ExecutionSpec,
    FileDelta,
    Inputs,
    Output,
    Question,
    Record,
    Rubric,
    Subject,
    Submission,
    Summarized,
    Summary,
    Usage,
)
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue, StrictInt, model_validator

from trellis_studio.agent.pictures import PictureSource
from trellis_studio.thread import ThreadView

JsonObject = dict[str, JsonValue]
Seed = int | str
"""A seed: an integer, or its decimal string when it exceeds what a browser number holds exactly."""
Value = bool | int | float | str


def _absolute(path: str) -> str:
    if not os.path.isabs(path):
        raise ValueError("Use an absolute path")
    return path


AbsolutePath = Annotated[str, AfterValidator(_absolute)]


class Strict(BaseModel):
    """An immutable request model that refuses unknown keys."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Open(BaseModel):
    """An immutable model that keeps unknown keys, for records whose extensions belong to another owner."""

    model_config = ConfigDict(frozen=True, extra="allow")
    __pydantic_extra__: dict[str, JsonValue] = Field(init=False)


# ---- failures and acknowledgements --------------------------------------------------------------------------


class FieldError(Strict):
    field: str
    message: str


class ApiFailure(Strict):
    """Every refusal the browser receives. `field` is a dotted path, or a stable area name when no field applies."""

    errors: list[FieldError]
    correlation_id: str | None = None


class Ack(Strict):
    """What a mutation did. `id` names a created or affected record; the draft pair names the saved draft."""

    action: str
    id: str | None
    draft_id: str | None
    revision: int | None
    failed_inputs: list[str] = Field(default_factory=list)
    failed_overrides: list[str] = Field(default_factory=list)


class Upload(Strict):
    media: MediaFacts | None = None
    name: str
    path: str
    id: str
    media_type: str
    size: int


# ---- controls and drafts ------------------------------------------------------------------------------------


class Randomness(Open):
    """One random source and how it varies across executions. Large seeds travel as decimal strings."""

    path: str = ""
    policy: str = ""
    start: Seed = 0


class Controls(Open):
    """Present typed file declarations and randomness while preserving adapter-specific properties."""

    slots: list[MediaSlot] | None = None
    savers: list[MediaSaver] | None = None

    randomness: list[Randomness] | None = None
    frozen: JsonValue = None


class DraftPredicate(Strict):
    op: str = ""
    value: Value | None = None


class DraftSummary(Strict):
    id: str = ""
    question: str = ""
    operation: str = ""
    predicate: DraftPredicate | None = None


class DraftQuestion(Strict):
    """A question as edited. Values may be incomplete or invalid until the operator submits."""

    id: str = ""
    text: str = ""
    scope: str = "sample"
    type: str = "text"
    method: str = "measure"
    measurement: str | None = None
    unit: str | None = None
    parameters: JsonObject = Field(default_factory=dict)
    min: float | str | None = None
    max: float | str | None = None
    choices: list[JsonValue] = Field(default_factory=list)


class DraftRubric(Strict):
    questions: list[DraftQuestion] = Field(default_factory=list)
    summaries: list[DraftSummary] = Field(default_factory=list)


class DraftExecution(Strict):
    count: int | str = 1
    inputs: JsonObject = Field(default_factory=dict)
    scoring: str | DraftRubric = "original"


class DraftSource(Open):
    """Instruction text, adapter edits or a review handle; `kind` says which. Other keys keep a retried source."""

    kind: str
    instruction: str | None = None
    edits: list[JsonValue] | None = None
    handle: str | None = None


class PathSource(Strict):
    path: str


class SubmissionSource(Strict):
    submission_of: str


PrepareSource = PathSource | SubmissionSource


class Review(Open):
    """A captured review. Imports require explicit assignment of files inferred from names."""

    handle: str | None = None
    artifact: str | None = None
    inputs: Inputs = Field(default_factory=dict)
    controls: Controls = Field(default_factory=Controls)
    companions: list[Companion] = Field(default_factory=list)
    diff: list[FileDelta] = Field(default_factory=list)
    unresolved: list[FieldError] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SampleLock(Strict):
    sample: str
    run: str
    output: str
    path: str
    inputs: JsonObject
    controls: Controls
    prior_inputs: JsonObject
    prior_overrides: JsonObject
    prior_controls: Controls
    prior_count: int


class ScalarField(Strict):
    node: str
    class_type: str
    field: str
    path: str
    value: str | int | float | bool
    type: Literal["integer", "number", "text", "boolean"]
    min: int | float | None = None
    max: int | float | None = None
    choices: list[str] = Field(default_factory=list)


class ScalarFields(Strict):
    fields: list[ScalarField]
    warning: str | None


class Draft(Strict):
    """An operator draft. `draft_id` and `revision` identify the saved content; a replacement gets a fresh id.

    Optional keys default to null or empty. Dump with `exclude_unset=True` to keep absent keys absent."""

    draft_id: str
    revision: StrictInt = Field(ge=1)
    source: DraftSource
    lock: SampleLock | None = None
    parent: str | None = None
    references: list[str] = Field(default_factory=list)
    context: str = ""
    summary: str | None = None
    limits: JsonObject = Field(default_factory=dict)
    inputs: JsonObject = Field(default_factory=dict)
    controls: Controls = Field(default_factory=Controls)
    rubric: DraftRubric = Field(default_factory=DraftRubric)
    execution: DraftExecution | None = None
    workspace: str | None = None
    retry_of: str | None = None
    # A retry retains the original submission kind alongside its editable source.
    kind: Literal["import", "candidate", "edits", "instruction"] | None = None
    review: Review | None = None
    prepare_source: PrepareSource | None = None
    reviewed_source: PrepareSource | None = None
    confirmed: dict[str, str | None] | None = None


# ---- optimus ------------------------------------------------------------------------------------------------


class Objective(Strict):
    summary_id: str
    sense: Literal["minimize", "maximize"]


class MechanicalCondition(Strict):
    type: Literal["mechanical"]
    summary_id: str
    comparator: Literal["lt", "le", "eq", "ne", "ge", "gt"]
    threshold: float
    relative: Literal["difference", "fractional_reduction", "fractional_increase"] | None = None


class InterpretiveCondition(Strict):
    type: Literal["interpretive"]
    text: str
    reference: str | None = None


Condition = Annotated[MechanicalCondition | InterpretiveCondition, Field(discriminator="type")]


class Mandate(Strict):
    """A bounded exploration, as Contract 4 defines it. Defaults are resolved by Studio before sending."""

    start: str | None = None
    donor: str | None = None
    references: list[str] = Field(default_factory=list)
    goal: str
    scope: str
    context: str = ""
    first_idea: str | None = None
    max_tries: int = Field(gt=0)
    seconds: float | None = Field(default=None, gt=0)
    inputs: Inputs = Field(default_factory=dict)
    execution_inputs: Inputs = Field(default_factory=dict)
    controls: Controls = Field(default_factory=Controls)
    samples: int = Field(default=1, gt=0)
    work_limits: JsonObject = Field(default_factory=dict)
    rubric: Rubric = Field(default_factory=Rubric)
    objective: Objective | None = None
    conditions: list[Condition] = Field(default_factory=list)


class RecordedObjective(Open):
    summary_id: str
    sense: Literal["minimize", "maximize"]
    value: Value | None = None
    baseline_value: Value | None = None


class Evidence(Open):
    summary_id: str | None = None
    question: Question | None
    files: list[str] = Field(default_factory=list)
    reference: str | None = None
    summary: Summary | None = None
    subjects: list[Subject] = Field(default_factory=list)
    answer_ids: list[str] = Field(default_factory=list)
    contributing_ids: list[str] = Field(default_factory=list)
    total: int = 0
    available: int = 0
    missing: int = 0
    value: Value | list[Value] | None = None
    baseline_value: Value | None = None
    comparison: JsonValue = None


class ConditionResult(Open):
    condition: int
    result: Literal["met", "unmet", "inconclusive"]
    evidence: Evidence | None = None
    rationale: str = ""


class Assessment(Open):
    at: str
    lesson: str | None = None
    reason: str = ""
    objective: RecordedObjective | None = None
    conditions: list[ConditionResult] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    verdict: Literal["met", "unmet", "inconclusive"] | None = None
    rationale: str = ""


class OptimusUsage(Open):
    """Usage by operation and role. Unknown quantities stay null."""

    operation: str | None = None
    role: str = ""
    model: str | None = None
    elapsed_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None


class ReportUsage(Open):
    reasoning: list[OptimusUsage] = Field(default_factory=list)
    loam: dict[str, list[Usage]] = Field(default_factory=dict)


class Baseline(Open):
    run: str
    observations: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class Try(Open):
    number: int
    started_at: str
    ended_at: str | None = None
    basis: str | None = None
    references: list[str] = Field(default_factory=list)
    prescription: str = ""
    reason: str = ""
    rubric: Rubric = Field(default_factory=Rubric)
    change: str | None = None
    runs: list[str] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    outcome: Literal["completed", "failed", "stopped", "refused"] | None = None
    diagnostics: list[Diagnostic | DiagnosticRef | FieldError] = Field(default_factory=list)
    lesson: str | None = None
    assessments: list[Assessment] = Field(default_factory=list)
    usage: dict[str, list[Usage]] = Field(default_factory=dict)


class Attainment(Strict):
    try_number: int
    assessment: Assessment


class Report(Open):
    """An exploration report, including partial results and dismissed explorations."""

    id: str
    mandate: Mandate
    accepted_at: str
    started_at: str | None = None
    ended_at: str | None = None
    phase: str = ""
    baseline: Baseline | None = None
    tries: list[Try] = Field(default_factory=list)
    last_assessment: Assessment | None = None
    attainment: Attainment | None = None
    verdict: Literal["met", "unmet", "inconclusive"] | None = None
    alternatives: list[str] = Field(default_factory=list)
    usage: ReportUsage = Field(default_factory=ReportUsage)
    limitations: list[str] = Field(default_factory=list)
    active: list[str] = Field(default_factory=list)
    interruptions: list[str] = Field(default_factory=list)
    stop_reason: Literal["target", "budget", "strategic", "operator", "failure"] | None = None
    explanation: str | None = None


class Listing(Open):
    """A row of `clo list`. Only the identity is required: progress is Optimus's to describe."""

    id: str
    goal: str = ""
    error: str | None = None
    start: str | None = None
    donor: str | None = None
    progress: JsonValue = None
    stop_reason: str | None = None


class OptimusActivity(Open):
    active: list[str] = Field(default_factory=list)
    id: str
    state: Literal["running", "stopping"]
    phase: str = ""
    try_number: int | None = None


class OptimusDescription(Open):
    defaults: JsonObject | None = None


class Optimus(Strict):
    """Optional exploration state. `records` holds every report, dismissed ones included; `dismissed` names them.

    `activity` is null when live status is unknown. `stale` marks a view older than the latest refresh attempt
    and `error` the sanitized reason the last refresh failed."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    description: OptimusDescription | None
    rows: list[Listing] = Field(alias="list")
    activity: list[OptimusActivity] | None
    records: list[Report]
    dismissed: list[str]
    stale: bool = False
    error: str | None = None


# ---- evidence -----------------------------------------------------------------------------------------------


class Activity(Strict):
    """One queued or active Loam operation."""

    id: str
    kind: Literal["change", "run", "observation"]
    state: Literal["queued", "active", "stopping"]
    phase: str = ""


class OutputView(Output):
    media: MediaFacts | None = None
    present: bool = True


class SampleView(BaseModel):
    """A sample without its submitted graph. `submitted_seeds` maps each seed's path to its decimal string."""

    id: str
    number: int
    outcome: Literal["completed", "failed"] | None = None
    facts: JsonObject = Field(default_factory=dict)
    submitted_seeds: dict[str, str] = Field(default_factory=dict)
    outputs: list[str] = Field(default_factory=list)


class RunCounts(BaseModel):
    requested: int
    completed: int
    failed: int
    unfinished: int
    outputs: int
    missing_outputs: int


class RunView(Record):
    change: str
    origin: Literal["construction", "execute"]
    requested: int = 0
    inputs: Inputs = Field(default_factory=dict)
    effective_inputs: Inputs = Field(default_factory=dict)
    settings: JsonObject = Field(default_factory=dict)
    samples: list[SampleView]
    outputs: list[OutputView]
    limitation: str | None = None
    queued: bool
    interrupted: bool = False
    late_files: list[str] = Field(default_factory=list)
    missing_outputs: list[str] = Field(default_factory=list)
    counts: RunCounts


class Unanswered(BaseModel):
    subject: Subject
    question: str


class ObservationView(Record):
    source_run: str | None = None
    rubric: Rubric = Field(default_factory=Rubric)
    subjects: list[Subject] = Field(default_factory=list)
    answers: list[Answer] = Field(default_factory=list)
    queued: bool
    interrupted: bool = False
    unanswered: list[Unanswered] = Field(default_factory=list)


class AnswerView(Answer):
    """An answer with the observation that holds it."""

    observation: str | None = None


class SummaryRow(BaseModel):
    """A summary definition and either its result or why it could not be computed."""

    comparison: int
    definition: Summary
    result: Summarized | None = None
    error: str | None = None


class Coverage(BaseModel):
    total: int
    available: int
    missing: int


class CombinedRow(BaseModel):
    subject: Subject
    state: Literal["value", "unavailable", "unanswered"]
    answer: AnswerView | None = None
    newer_unavailable: list[AnswerView] = Field(default_factory=list)


class Combined(BaseModel):
    """The latest available answer per subject for one distinct question, never counting a retry twice."""

    question: Question
    question_ids: list[str]
    scope: Literal["run", "sample", "output"]
    subjects: list[CombinedRow]
    coverage: Coverage
    summaries: list[SummaryRow]


class FirstExecution(Strict):
    request_id: str | None = None
    count: int
    rubric: DraftRubric
    run: str | None = None


class Evaluation(Strict):
    effective: DraftRubric
    observations: list[str]
    subjects: list[Subject]
    blocked: str | None = None
    warning: str | None = None
    pending: FirstExecution | None = None


class ChangeView(Record):
    """A Contract 1 change with its evidence. The artifact text is read through `/api/file` instead."""

    parent: str | None
    references: list[str]
    submission: Submission
    rubric: Rubric = Field(default_factory=Rubric)
    artifact: str | None = None
    controls: str | None = None
    companions: list[Companion] = Field(default_factory=list)
    diff: list[FileDelta] = Field(default_factory=list)
    summary: str | None = None
    builder_batch: BuilderBatch | None = None
    warnings: list[str] = Field(default_factory=list)
    corrections: list[Correction] = Field(default_factory=list)
    queued: bool
    interrupted: bool = False
    artifact_present: bool
    eligible: bool
    evaluation: Evaluation | None = None
    repeat_inputs: Inputs = Field(default_factory=dict)
    effective_controls: Controls = Field(default_factory=Controls)
    runs: list[RunView]
    observations: list[ObservationView]
    combined: list[Combined]
    paths: dict[str, str] = Field(default_factory=dict)


# ---- state --------------------------------------------------------------------------------------------------


class Attempt(BaseModel):
    """The marker for a tip that is not an eligible basis, or is no longer shown by the reader."""

    change: str
    outcome: str | None
    artifact: bool
    missing: bool
    parent: str | None


class BranchChange(Strict):
    change: str
    prior: list[str]


class GroupTry(Strict):
    linked: bool = False
    number: int
    change: str


class ExplorationGroup(Strict):
    finished: bool = False
    search: str
    start: str | None
    tries: list[GroupTry]
    adopted: str | None
    dismissed: bool
    follow_up: str | None


class AgentEdit(BaseModel):
    draft_id: str
    revision: int
    reply_id: str
    summary: str


class Tab(BaseModel):
    """A branch with oldest-first entries. Its split basis belongs to another branch."""

    undo: AgentEdit | None = None
    failed_inputs: list[str] = Field(default_factory=list)
    failed_overrides: list[str] = Field(default_factory=list)

    basis: str | None = None
    entries: list[BranchChange | ExplorationGroup] = Field(default_factory=list)
    external: bool = False
    id: str
    title: str
    tip: str | None
    pending: str | None
    draft: Draft | None
    replying: bool = False
    parent_tab: str | None = None
    parent: str | None = None
    attempt: Attempt | None = None
    outcome: str | None = None
    thread: ThreadView | None = None


class Workspace(BaseModel):
    tab: str | None = None
    published: str | None = None
    id: str
    parent: str | None = None
    path: str
    limitations: list[str] = Field(default_factory=list)
    previews: list[str] = Field(default_factory=list)
    rubric: DraftRubric = Field(default_factory=DraftRubric)
    available: bool


class Project(BaseModel):
    activity_scope: str | None = None
    name: str
    adapter: str
    settings: JsonObject = Field(default_factory=dict)
    defaults: JsonObject = Field(default_factory=dict)
    path: str


class ComfyUIStatus(BaseModel):
    """The project's own ComfyUI instance. `message` says how to recover a stopped one."""

    status: Literal["starting", "ready", "stopped"]
    url: str
    message: str | None


class RecentProject(BaseModel):
    """A project the operator opened before. `available` is false when its directory no longer holds a project."""

    path: str
    name: str
    available: bool


class DirectoryEntry(BaseModel):
    name: str
    path: str
    project: bool


class Directories(BaseModel):
    """The visible subdirectories of `path` for the project chooser. `parent` is null at the filesystem root."""

    path: str
    parent: str | None
    entries: list[DirectoryEntry]


class WorkflowEntry(BaseModel):
    name: str
    path: str
    directory: bool
    version: str | None


class WorkflowListing(BaseModel):
    path: str
    parent: str | None
    entries: list[WorkflowEntry]


class MethodParameter(Open):
    name: str
    type: Literal["text", "number", "integer", "boolean", "choices", "reference"]
    required: bool = False
    default: JsonValue = None


class CatalogMethod(Open):
    name: str
    description: str
    scope: Literal["run", "sample", "output"]
    evidence: str
    parameters: list[MethodParameter]
    outputs: list[Question]


class AdapterDescription(Open):
    methods: list[CatalogMethod] = Field(default_factory=list)


class StudioState(BaseModel):
    preparing_workflow: bool = Field(default_factory=bool)
    project: Project | None
    adapters: list[str]
    description: AdapterDescription
    limits: JsonObject
    suggested_directory: str
    archived: list[Tab] = Field(default_factory=list)
    recent_projects: list[RecentProject] = Field(default_factory=list)
    tabs: list[Tab]
    active: str | None
    changes: list[ChangeView]
    activity: list[Activity]
    workspaces: list[Workspace]
    agent: bool
    service: bool
    errors: list[str]
    optimus: Optimus | None = None
    comfyui: ComfyUIStatus | None = None


# ---- actions ------------------------------------------------------------------------------------------------


class Command(Strict):
    """An action on an open project. `project` is that project's absolute directory."""

    project: AbsolutePath


class TabCommand(Command):
    tab: str


class OptionalTabCommand(Command):
    tab: str | None = None


class WorkflowFile(Strict):
    path: str
    version: str | None = None


class UploadedWorkflow(Strict):
    name: str
    content: str


class Create(Strict):
    workflow: WorkflowFile | UploadedWorkflow | None = None
    action: Literal["create"]
    path: str
    name: str
    adapter: str
    defaults: JsonObject = Field(default_factory=dict)


class ProjectDefaults(Command):
    action: Literal["project_defaults"]
    count: StrictInt = Field(ge=1)
    seconds: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class OpenProject(Strict):
    action: Literal["open_project"]
    path: str


class ForgetRecent(Strict):
    """Remove a project from the recent list. The project itself is untouched."""

    action: Literal["forget_recent"]
    path: str


class CloseProject(Command):
    action: Literal["close_project"]


class Explore(OptionalTabCommand):
    action: Literal["explore"]
    mandate: Mandate


class StopSearch(OptionalTabCommand):
    action: Literal["stop_search"]
    id: str


class Dismiss(OptionalTabCommand):
    action: Literal["dismiss"]
    id: str


class Adopt(TabCommand):
    action: Literal["adopt"]
    id: str
    change: str


class Select(TabCommand):
    action: Literal["select"]


class Open_(OptionalTabCommand):
    """Open a tab on `tip`, or a blank one when `tip` is null. `from` names the tab it continues."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    action: Literal["open"]
    tip: str | None = None
    from_: str | None = Field(default=None, alias="from")


class Rename(TabCommand):
    action: Literal["rename"]
    title: str = Field(min_length=1, max_length=100)


class Archive(TabCommand):
    action: Literal["archive"]


class Restore(TabCommand):
    action: Literal["restore"]


class DiscardEvaluations(TabCommand):
    """Forget only the displayed unsuccessful first execution. Older requests have no request ID."""

    action: Literal["discard_evaluations"]
    change: str
    request_id: str | None
    run: str | None


class AddEvaluations(TabCommand):
    action: Literal["add_evaluations"]
    change: str
    rubric: DraftRubric
    subjects: list[Subject]
    count: StrictInt | None = Field(default=None, ge=1)


class LockSample(TabCommand):
    action: Literal["lock_sample"]
    change: str
    sample: str
    output: str
    branch: bool = False


class ForkDraft(TabCommand):
    action: Literal["fork_draft"]
    draft_id: str
    revision: StrictInt = Field(ge=1)


class Execute(OptionalTabCommand):
    action: Literal["execute"]
    change: str
    count: int = Field(default=1, ge=1)


class Stop(OptionalTabCommand):
    action: Literal["stop"]
    id: str


class CreateWorkspace(OptionalTabCommand):
    action: Literal["workspace"]
    change: str


class RemoveWorkspace(OptionalTabCommand):
    action: Literal["remove_workspace"]
    workspace: str


class Send(TabCommand):
    action: Literal["send"]
    basis: str | None
    pictures: list[PictureSource] = Field(default_factory=list, max_length=4)
    text: str
    attachments: list[str] = Field(default_factory=list)


class InputNotice(TabCommand):
    action: Literal["input_notice"]
    failed: bool
    override: bool
    draft_id: str
    revision: int
    name: str


class UndoEdit(TabCommand):
    action: Literal["undo_edit"]
    draft_id: str
    revision: int


class StopReply(TabCommand):
    action: Literal["stop_reply"]
    id: str


class NewDraft(TabCommand):
    inputs: JsonObject = Field(default_factory=dict)
    action: Literal["draft"]
    instruction: str | None = None
    kind: Literal["instruction", "edits", "retry", "fix"]
    change: str | None = None


class Prepare(TabCommand):
    """Capture a candidate. `draft_id` and `revision` together name the existing draft whose review is refreshed."""

    action: Literal["prepare"]
    version: str | None = None
    path: str
    workspace: str | None = None
    draft_id: str | None = None
    revision: StrictInt | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _both_or_neither(self) -> "Prepare":
        if (self.draft_id is None) != (self.revision is None):
            raise ValueError("Give draft_id and revision together")
        return self


class Refresh(TabCommand):
    action: Literal["refresh"]
    draft_id: str
    revision: StrictInt = Field(ge=1)


class Cancel(TabCommand):
    action: Literal["cancel"]
    draft_id: str
    revision: StrictInt = Field(ge=1)


class Save(TabCommand):
    action: Literal["save"]
    draft: Draft


class Submit(TabCommand):
    """Approve the complete displayed draft. It must equal the saved draft, id and revision included."""

    action: Literal["submit"]
    draft: Draft


Action = Annotated[
    Create
    | OpenProject
    | ProjectDefaults
    | ForgetRecent
    | CloseProject
    | Explore
    | StopSearch
    | Dismiss
    | Adopt
    | Select
    | Open_
    | Rename
    | Archive
    | Restore
    | AddEvaluations
    | DiscardEvaluations
    | LockSample
    | ForkDraft
    | Execute
    | Stop
    | CreateWorkspace
    | RemoveWorkspace
    | Send
    | InputNotice
    | UndoEdit
    | StopReply
    | NewDraft
    | Prepare
    | Refresh
    | Cancel
    | Save
    | Submit,
    Field(discriminator="action"),
]

ACTIONS = (
    "create",
    "open_project",
    "project_defaults",
    "forget_recent",
    "close_project",
    "explore",
    "stop_search",
    "dismiss",
    "adopt",
    "select",
    "open",
    "rename",
    "archive",
    "restore",
    "add_evaluations",
    "discard_evaluations",
    "lock_sample",
    "fork_draft",
    "execute",
    "stop",
    "workspace",
    "remove_workspace",
    "send",
    "input_notice",
    "undo_edit",
    "stop_reply",
    "draft",
    "prepare",
    "refresh",
    "cancel",
    "save",
    "submit",
)


# ---- request failures ---------------------------------------------------------------------------------------


def field_path(location: Sequence[str | int]) -> str:
    """A dotted path for a validation location, without the transport prefix or the action tag."""
    parts = [str(part) for part in location]
    if parts and parts[0] == "body":
        parts = parts[1:]
    if parts and parts[0] in ACTIONS:
        parts = parts[1:]
    if parts and parts[0] in ("draft", "mandate") and len(parts) > 1:
        parts = parts[1:]
    return ".".join(parts) or "request"


__all__ = [
    "ACTIONS",
    "Ack",
    "Action",
    "Activity",
    "Answer",
    "AnswerView",
    "Assessment",
    "Baseline",
    "ChangeView",
    "Combined",
    "Condition",
    "Controls",
    "Draft",
    "ExecutionSpec",
    "ApiFailure",
    "FieldError",
    "JsonObject",
    "Mandate",
    "ObservationView",
    "Optimus",
    "OptimusActivity",
    "Question",
    "Report",
    "Review",
    "Rubric",
    "RunView",
    "SampleView",
    "Seed",
    "StudioState",
    "SummaryRow",
    "Tab",
    "Try",
    "Upload",
    "Usage",
    "field_path",
]
