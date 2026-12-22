"""Cards and card detail as Optimus's `clo history` and `clo show` return them: read, never derived or ranked."""

from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.optimus import Optimus


class RecordCard(BaseModel):
    """One card in a branch's history. Vocabularies stay the plain strings Optimus wrote."""

    status: Literal["card"] = "card"
    kind: str
    commit: str
    time: datetime
    branch: str
    project_name: str | None = None
    platform: str | None = None
    try_id: str | None = None
    request: str | None = None
    optimization_id: str | None = None
    state: str | None = None
    goal: str | None = None
    target: str | None = None
    reserves_target: bool | None = None
    stop_reason: str | None = None
    target_status: str | None = None
    selected_commit: str | None = None
    counts: dict[str, int] | None = None
    summaries: list["Summary"] | None = None
    measurement_status: str | None = None


class UnreadableRecord(BaseModel):
    """A history entry that failed validation, with the reason."""

    status: Literal["unreadable"] = "unreadable"
    commit: str | None = None
    message: str


class RecordPage(BaseModel):
    cards: list[RecordCard | UnreadableRecord]
    """In the order `clo history` returned them: oldest first within the page."""
    next_before: str | None = None
    """The commit to pass as `before` for the next older page; None when no older card remains."""


class Summary(BaseModel):
    summary_id: str
    value: Any = None
    total: int | None = None
    available: int | None = None
    missing: int | None = None


class RecordRequest(BaseModel):
    instruction: str | None = None
    context: str | None = None


class Output(BaseModel):
    output_id: str
    sample_id: str | None = None
    media_type: str | None = None


class Observation(BaseModel):
    subject: dict[str, Any] = {}
    question_id: str
    source: str | None = None
    availability: str
    value: Any = None
    """Whatever Optimus recorded, false, zero and empty included."""
    reason: str | None = None


class Question(BaseModel):
    question_id: str
    text: str | None = None
    answer_type: str | None = None


class Rubric(BaseModel):
    questions: list[Question] = []
    summaries: list[dict[str, Any]] = []


class Diff(BaseModel):
    against: str | None = None
    paths: list[str] = []
    patch: str = ""


class RecordDetail(BaseModel):
    kind: str
    commit: str
    time: datetime
    branch: str
    try_id: str | None = None
    request: RecordRequest | None = None
    hypothesis: str | None = None
    intervention: str | None = None
    outputs: list[Output] = []
    observations: list[Observation] = []
    summaries: list[Summary] = []
    measurement_status: str | None = None
    lesson: str | None = None
    lesson_absent_reason: str | None = None
    diff: Diff | None = None
    rubric: Rubric | None = None


class TryMember(BaseModel):
    """A completed try of an exploration."""

    status: Literal["try"] = "try"
    commit: str
    time: datetime
    try_id: str
    ordinal: int
    request: RecordRequest | None = None
    hypothesis: str | None = None
    measurement_status: str | None = None
    counts: dict[str, int] | None = None


class AbandonedMember(BaseModel):
    """A try Optimus gave up on, with why."""

    status: Literal["abandoned"] = "abandoned"
    commit: str
    time: datetime
    try_id: str
    ordinal: int
    request: RecordRequest | None = None
    hypothesis: str | None = None
    failed_stage: str
    reason: str | None = None
    diagnostic: str | None = None
    lesson: str | None = None
    counts: dict[str, int] | None = None


class ExplorationEnd(BaseModel):
    commit: str
    time: datetime | None = None
    stop_reason: str | None = None
    target_status: str | None = None
    counts: dict[str, int] | None = None


class Selection(BaseModel):
    commit: str
    selected_commit: str | None = None


class Adoption(BaseModel):
    commit: str
    target: str | None = None
    selected_commit: str | None = None
    end_commit: str | None = None


class ExplorationDetail(BaseModel):
    """One exploration as Optimus recorded it; members keep the document's order."""

    optimization_id: str
    state: str | None = None
    found_via: str | None = None
    target: str | None = None
    reserves_target: bool | None = None
    goal: str | None = None
    target_conditions: list[dict[str, Any]] | None = None
    budget: int | None = None
    controls: dict[str, Any] | None = None
    members: list[TryMember | AbandonedMember | UnreadableRecord]
    end: ExplorationEnd | None = None
    selection: Selection | None = None
    adoption: Adoption | None = None


RecordCard.model_rebuild()

_MEMBER_MODELS: dict[str, type[TryMember | AbandonedMember]] = {
    "optimization_try": TryMember,
    "abandoned_member": AbandonedMember,
}


def _member(entry: Any) -> TryMember | AbandonedMember | UnreadableRecord:
    commit = entry.get("commit") if isinstance(entry, dict) else None
    commit = commit if isinstance(commit, str) else None
    kind = entry.get("kind") if isinstance(entry, dict) else None
    model = _MEMBER_MODELS.get(kind) if isinstance(kind, str) else None
    if model is None:
        return UnreadableRecord(commit=commit, message=f"Not a member of an exploration: kind {kind!r}.")
    try:
        return model.model_validate(entry)
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        return UnreadableRecord(commit=commit, message=problems)


def _malformed(commit: str, error: ValidationError) -> StudioError:
    return StudioError(ErrorKind.RECORD_REFUSED, f"{commit}: {error.errors()[0]['msg']}")


class Records:
    def __init__(self, optimus: Optimus, project: Path) -> None:
        self._optimus = optimus
        self._project = project

    def page(self, branch: str, before: str | None, limit: int) -> RecordPage:
        document = self._optimus.history(self._project, branch, limit, before)
        if not isinstance(document, dict) or not isinstance(document.get("cards"), list):
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{branch}: Optimus returned no list of cards.")
        entries = document["cards"]
        cards: list[RecordCard | UnreadableRecord] = []
        for entry in entries:
            try:
                cards.append(RecordCard.model_validate(entry))
            except ValidationError as error:
                commit = entry.get("commit") if isinstance(entry, dict) else None
                problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
                cards.append(UnreadableRecord(commit=commit if isinstance(commit, str) else None, message=problems))
        return RecordPage(cards=cards, next_before=document.get("next_before"))

    def exploration(self, optimization_id: str) -> ExplorationDetail:
        document = self._optimus.show(self._project, optimization_id, "record")
        record = document.get("record") if isinstance(document, dict) else None
        if not isinstance(record, dict):
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{optimization_id}: Optimus returned no record.")
        start = record.get("start")
        if not isinstance(start, dict):
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{optimization_id}: Optimus returned no start.")
        members = record.get("members")
        if not isinstance(members, list):
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{optimization_id}: Optimus returned no members.")
        try:
            return ExplorationDetail.model_validate(
                {
                    **record,
                    "goal": start.get("goal"),
                    "target_conditions": start.get("target_conditions"),
                    "budget": start.get("budget"),
                    "controls": start.get("effective_controls"),
                    "members": [_member(entry) for entry in members],
                }
            )
        except ValidationError as error:
            raise _malformed(optimization_id, error) from error

    def detail(self, commit: str) -> RecordDetail:
        views = {}
        for view in ("record", "diff", "rubric"):
            document = self._optimus.show(self._project, commit, view)
            if not isinstance(document, dict):
                raise StudioError(ErrorKind.RECORD_REFUSED, f"{commit}: Optimus returned no {view} view.")
            views[view] = document.get(view)
        record = views["record"]
        if not isinstance(record, dict):
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{commit}: Optimus returned no record.")
        try:
            return RecordDetail.model_validate({**record, "diff": views["diff"], "rubric": views["rubric"]})
        except ValidationError as error:
            raise _malformed(commit, error) from error
