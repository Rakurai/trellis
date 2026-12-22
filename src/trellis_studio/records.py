"""Cards and card detail as Optimus's `clo history` and `clo show` return them: read, never derived or ranked."""

import re
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, ValidationError

from trellis_studio.errors import ErrorKind, OptimusFailure, StudioError
from trellis_studio.optimus import Optimus

_COMMIT = re.compile(r"[0-9a-f]{40}")
NOT_A_RECORD = "NOT_A_RECORD"


class RecordRef(BaseModel):
    """What branching, exploring and integrating need to know of a card: its commit, its time and its title."""

    commit: str
    time: datetime
    title: str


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


class EvidenceReference(BaseModel):
    """Where Optimus recorded an output's image: sent back to `clo evidence`, never to the client."""

    path: str
    media_type: str
    digest: str


class ContractOutput(BaseModel):
    output_id: str
    sample_id: str | None = None
    media_type: str | None = None
    evidence: EvidenceReference


class ImageAvailable(BaseModel):
    status: Literal["available"] = "available"
    url: str
    media_type: str


class ImageUnavailable(BaseModel):
    """Optimus does not vouch for the image; `outcome` is its word, as written."""

    status: Literal["unavailable"] = "unavailable"
    outcome: str
    media_type: str
    digest: str


class ImageUnresolved(BaseModel):
    """The image could not be asked about: the evidence call was refused or its answer was unusable."""

    status: Literal["unresolved"] = "unresolved"
    message: str
    optimus: OptimusFailure | None = None


Image = Annotated[ImageAvailable | ImageUnavailable | ImageUnresolved, Field(discriminator="status")]


class Output(BaseModel):
    output_id: str
    sample_id: str | None = None
    media_type: str | None = None
    image: Image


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


class _RecordFields(BaseModel):
    kind: str
    commit: str
    time: datetime
    branch: str
    try_id: str | None = None
    execution_id: str | None = None
    request: RecordRequest | None = None
    hypothesis: str | None = None
    intervention: str | None = None
    observations: list[Observation] = []
    summaries: list[Summary] = []
    measurement_status: str | None = None
    lesson: str | None = None
    lesson_absent_reason: str | None = None
    diff: Diff | None = None
    rubric: Rubric | None = None


class RecordDetail(_RecordFields):
    outputs: list[Output] = []


class _ContractRecord(_RecordFields):
    outputs: list[ContractOutput] = []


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


def card_title(
    commit: str, kind: str | None, instruction: str | None, optimization_id: str | None, project_name: str | None
) -> str:
    """A card's title from what Optimus recorded: a change's instruction, else what the card is, else its commit."""
    if kind == "change" and instruction is not None and instruction.strip():
        return instruction.strip().splitlines()[0]
    if kind == "project_setup":
        return f"Project setup {project_name}"
    if optimization_id is not None:
        return f"Exploration {optimization_id}"
    return f"Card {commit[:7]}"


def _title(commit: str, record: dict[str, Any]) -> str:
    request = record.get("request")
    instruction = request.get("instruction") if isinstance(request, dict) else None
    name, optimization = record.get("project_name"), record.get("optimization_id")
    return card_title(
        commit,
        record.get("kind"),
        instruction if isinstance(instruction, str) else None,
        optimization if isinstance(optimization, str) else None,
        name if isinstance(name, str) else None,
    )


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

    def _record(self, commit: str) -> dict[str, Any]:
        document = self._optimus.show(self._project, commit, "record")
        record = document.get("record") if isinstance(document, dict) else None
        if not isinstance(record, dict):
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{commit}: Optimus returned no record.")
        return record

    def _contract(self, commit: str, record: dict[str, Any]) -> _ContractRecord:
        try:
            return _ContractRecord.model_validate(record)
        except ValidationError as error:
            raise _malformed(commit, error) from error

    def _resolve(self, record: _ContractRecord, outputs: list[ContractOutput]) -> list[Any]:
        """`clo evidence`'s result for each of `outputs`, in order. Raises `StudioError` when Optimus refuses."""
        identity = {
            "commit": record.commit,
            "try_id": record.try_id,
            "execution_id": record.execution_id,
        }
        references = [
            {
                "evidence": output.evidence.model_dump(),
                "identity": {
                    key: value
                    for key, value in {**identity, "sample_id": output.sample_id, "output_id": output.output_id}.items()
                    if value is not None
                },
            }
            for output in outputs
        ]
        document = self._optimus.evidence(self._project, references)
        results = document.get("results") if isinstance(document, dict) else None
        if not isinstance(results, list) or len(results) != len(outputs):
            raise StudioError(ErrorKind.RECORD_REFUSED, "Optimus returned no result for each image asked about.")
        return results

    def _image(self, commit: str, output: ContractOutput, result: Any) -> Image:
        outcome = result.get("outcome") if isinstance(result, dict) else None
        if not isinstance(outcome, str):
            return ImageUnresolved(message=f"Optimus gave no outcome for the image of {output.output_id}.")
        path = result.get("path")
        if outcome != "ok":
            named = output.evidence
            return ImageUnavailable(outcome=outcome, media_type=named.media_type, digest=named.digest)
        if not isinstance(path, str) or not path:
            return ImageUnresolved(message=f"Optimus reported the image of {output.output_id} ok but named no file.")
        media_type = result.get("media_type")
        return ImageAvailable(
            url=f"/api/project/records/{commit}/outputs/{output.output_id}/image",
            media_type=media_type if isinstance(media_type, str) else output.evidence.media_type,
        )

    def _images(self, parsed: _ContractRecord) -> list[Image]:
        """One image state per output, in order; a refused or unusable evidence call leaves each unresolved."""
        if not parsed.outputs:
            return []
        try:
            results = self._resolve(parsed, parsed.outputs)
            pairs = zip(parsed.outputs, results, strict=True)
            return [self._image(parsed.commit, output, result) for output, result in pairs]
        except StudioError as error:
            return [ImageUnresolved(message=error.message, optimus=error.optimus) for _ in parsed.outputs]

    def reference(self, commit: str) -> RecordRef:
        """The commit, time and title of a card, from one `clo show`. Only a full commit id is asked about."""
        if not _COMMIT.fullmatch(commit):
            raise StudioError(ErrorKind.CARD_NOT_FOUND, "There is no card with that identifier.")
        record = self._record(commit)
        try:
            time = datetime.fromisoformat(str(record.get("time")))
        except ValueError as error:
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{commit}: Optimus gave the record no time.") from error
        return RecordRef(commit=commit, time=time, title=_title(commit, record))

    def has_image(self, commit: str) -> bool:
        """Whether Optimus vouches for at least one output image of the record. A commit Optimus did not write has
        none; any other failure is raised."""
        try:
            parsed = self._contract(commit, self._record(commit))
        except StudioError as error:
            if error.optimus is not None and error.optimus.code == NOT_A_RECORD:
                return False
            raise
        if not parsed.outputs:
            return False
        results = self._resolve(parsed, parsed.outputs)
        return any(
            isinstance(self._image(parsed.commit, output, result), ImageAvailable)
            for output, result in zip(parsed.outputs, results, strict=True)
        )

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
        parsed = self._contract(commit, record)
        images = self._images(parsed)
        outputs = [
            Output(output_id=o.output_id, sample_id=o.sample_id, media_type=o.media_type, image=image)
            for o, image in zip(parsed.outputs, images, strict=True)
        ]
        try:
            return RecordDetail.model_validate(
                {**record, "outputs": outputs, "diff": views["diff"], "rubric": views["rubric"]}
            )
        except ValidationError as error:
            raise _malformed(commit, error) from error

    def image(self, commit: str, output_id: str) -> tuple[bytes, str]:
        """The bytes of one output's image and their media type, read only from the file Optimus names for it, inside
        the project, when it says `ok`."""
        parsed = self._contract(commit, self._record(commit))
        output = next((o for o in parsed.outputs if o.output_id == output_id), None)
        if output is None:
            raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, f"{commit} has no output {output_id}.")
        result = self._resolve(parsed, [output])[0]
        image = self._image(parsed.commit, output, result)
        if not isinstance(image, ImageAvailable) or not image.media_type.startswith("image/"):
            raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, f"The image of {output_id} is not available.")
        named = Path(result["path"])
        root = self._project.resolve()
        target = (root / named).resolve()
        if named.is_absolute() or not target.is_relative_to(root):
            raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, f"The image of {output_id} is not inside the project.")
        try:
            return target.read_bytes(), image.media_type
        except OSError as error:
            raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, f"The image of {output_id} cannot be read.") from error
