"""The view of one Main revision: its workflow, verdicts, source and outputs, read from the revision commit.

The workflow and the evidence are the commit's own files, so the view survives the engine's run files. Whether an
output's image can be shown comes from the attempt's retained image now.
"""

import json
import logging
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ValidationError

from trellis_studio.approval import CheckVerdictView, ReasonView, ResultSlot, slot_view
from trellis_studio.attempt_store import AttemptStore, OutputRecord, SlotStatus
from trellis_studio.conversation_position import ConversationPosition
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.main_store import (
    EVIDENCE_RECORD,
    UNREADABLE_MESSAGE,
    WORKFLOW_FILE,
    MainStore,
    Revision,
)
from trellis_studio.proposal import WorkflowGraph, workflow_graph
from trellis_studio.qualification import Cause, Verdict

logger = logging.getLogger("trellis_studio")


class EvidenceImage(BaseModel):
    attempt_id: str
    slot_id: str
    sha256: str


class EvidenceOutput(OutputRecord):
    """A retained output as Main's evidence records it, with the image it was committed with."""

    image: EvidenceImage | None


class Evidence(BaseModel):
    format: Literal[1]
    evaluation_version: str
    verdicts: list[CheckVerdictView]
    outputs: list[EvidenceOutput]
    aggregates: dict[str, float] | None


class RevisionSource(BaseModel):
    attempt_id: str
    link: str
    conversation_position: ConversationPosition


class RevisionView(BaseModel):
    number: int
    commit: str
    run_config_version: str
    evaluation_version: str
    workflow: WorkflowGraph
    verdicts: list[CheckVerdictView]
    missed_optional_targets: list[ReasonView]
    source: RevisionSource
    outputs: list[ResultSlot]


def missed_optional_targets(verdicts: list[CheckVerdictView]) -> list[ReasonView]:
    """The optional checks that did not pass, with the cause: failed, or unverified for want of evidence."""
    return [
        ReasonView(
            check_id=v.check_id,
            label=v.label,
            slot_id=v.slot_id,
            cause=Cause.FAILED if v.verdict is Verdict.FAILED else Cause.MISSING_EVIDENCE,
        )
        for v in verdicts
        if v.kind == "optional" and v.verdict is not Verdict.PASSED
    ]


def _unreadable(why: str) -> StudioError:
    logger.error("Main revision could not be read: %s", why)
    return StudioError(ErrorKind.MAIN_UNREADABLE, UNREADABLE_MESSAGE)


def read_revision(main: MainStore, attempts: AttemptStore, number: str) -> RevisionView:
    """The view of revision `number`, or `revision_not_found`, or `main_unreadable` when its files cannot be read."""
    revision = main.revision(number)
    return _view(main, attempts, revision)


@dataclass(frozen=True)
class RevisionEvidence:
    """What a revision's commit recorded of its result, and the slots whose retained image can be read now."""

    revision: Revision
    evidence: Evidence
    readable: frozenset[str]


def read_evidence(main: MainStore, attempts: AttemptStore, number: str) -> RevisionEvidence:
    """The evidence of revision `number`, `revision_not_found` when none, `main_unreadable` when it cannot be read."""
    return _evidence(main, attempts, main.revision(number))


def _evidence(main: MainStore, attempts: AttemptStore, revision: Revision) -> RevisionEvidence:
    stored_evidence = main.blob(revision.commit, EVIDENCE_RECORD)
    if stored_evidence is None:
        raise _unreadable("a revision file is missing")
    try:
        evidence = Evidence.model_validate_json(stored_evidence)
    except (ValueError, ValidationError) as error:
        raise _unreadable("a revision file is invalid") from error
    if any(o.status is SlotStatus.SCORED and o.scores is None for o in evidence.outputs):
        raise _unreadable("a scored output has no scores")
    readable = frozenset(
        output.slot_id
        for output in evidence.outputs
        if output.image is not None and attempts.read_image(output.image.attempt_id, output.image.slot_id) is not None
    )
    return RevisionEvidence(revision, evidence, readable)


def _view(main: MainStore, attempts: AttemptStore, revision: Revision) -> RevisionView:
    record = revision.record
    stored_workflow = main.blob(revision.commit, WORKFLOW_FILE)
    if stored_workflow is None:
        raise _unreadable("a revision file is missing")
    try:
        graph = workflow_graph(json.loads(stored_workflow))
    except ValueError as error:
        raise _unreadable("a revision file is invalid") from error
    if graph is None:
        raise _unreadable("the workflow is invalid")
    found = _evidence(main, attempts, revision)
    evidence, readable = found.evidence, set(found.readable)
    slots = [
        slot_view(
            output.image.attempt_id if output.image is not None else record.source_attempt,
            output,
            readable,
        )
        for output in evidence.outputs
    ]
    return RevisionView(
        number=record.number,
        commit=revision.commit,
        run_config_version=record.run_config_version,
        evaluation_version=record.evaluation_version,
        workflow=graph,
        verdicts=evidence.verdicts,
        missed_optional_targets=missed_optional_targets(evidence.verdicts),
        source=RevisionSource(
            attempt_id=record.source_attempt,
            link=f"/results/{record.source_attempt}",
            conversation_position=record.conversation_position,
        ),
        outputs=slots,
    )
