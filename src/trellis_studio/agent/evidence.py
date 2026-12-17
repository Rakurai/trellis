"""The one reader of recorded evidence for the Studio Agent: attempts, Main's revisions and forks, as projections.

It composes the stores the agent may read and answers typed projections of what they recorded: identifiers, labels,
thresholds, scores, detections, checks, aggregates, failure details and fork titles, exactly as stored. Verdicts come
from `approval.result_view`, so the agent is told what the operator is told. Records the stores cannot read raise the
errors in `UNREADABLE`.
"""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from pydantic import ValidationError

from trellis_studio.agent.projections import (
    AvailableImage,
    DamagedForkListing,
    ForkListing,
    MainRevisionListing,
    OutputImage,
    ReadDetection,
    ReadyForkListing,
    ResultBody,
    ResultOutput,
    ResultReading,
    ResultVerdict,
    RevisionOutput,
    RevisionReading,
    RevisionVerdict,
    UnavailableImage,
)
from trellis_studio.approval import ScoredSlot, error_details_view, result_view
from trellis_studio.attempt_store import (
    Attempt,
    AttemptRecordInvalid,
    AttemptStore,
    RetainedDetection,
    RetainedImage,
    RetainedOutput,
    RetainedUnavailable,
    SlotStatus,
)
from trellis_studio.errors import StudioError
from trellis_studio.explanations import explanation_text
from trellis_studio.main_revision import read_evidence
from trellis_studio.main_store import MainStore, MainUnreadable
from trellis_studio.run_config import Check, CheckScope, RunConfig, ScoreThreshold

UNREADABLE = (AttemptRecordInvalid, MainUnreadable, StudioError, ValidationError, OSError)
"""What reading a record can raise. The operation answers each in fixed words and logs the class only."""


class RunConfigSource(Protocol):
    async def run_config(self, version_id: str) -> RunConfig: ...


@dataclass(frozen=True)
class ReadyForkRecord:
    fork_id: str
    origin_attempt_id: str
    run_config_version: str
    created_at: datetime
    title: str | None = None
    """The title the operator sees. A record that states none is listed as damaged."""


@dataclass(frozen=True)
class DamagedForkRecord:
    fork_id: str


class ForkRecords(Protocol):
    async def fork_records(self) -> list[ReadyForkRecord | DamagedForkRecord]:
        """Every fork the records name, in the order of the fork list."""
        ...


class EvidenceReader:
    def __init__(
        self,
        attempts: AttemptStore,
        main: MainStore,
        proposal: RunConfigSource,
        forks: Callable[[], ForkRecords],
    ) -> None:
        self._attempts = attempts
        self._main = main
        self._proposal = proposal
        self._forks = forks
        """Supplied as a provider because the fork service is composed with this reader."""

    async def result(self, attempt_id: str) -> ResultReading | None:
        """The attempt as the agent reads it, or None when no attempt has this identifier."""
        attempt = await asyncio.to_thread(self._attempts.read, attempt_id)
        if attempt is None:
            return None
        body: ResultBody | None = None
        if attempt.result is not None:
            checks = (await self._proposal.run_config(attempt.run_config_version)).evaluation.checks
            readable = await asyncio.to_thread(self._attempts.readable_slots, attempt)
            body = _body(attempt, checks, readable)
        code = attempt.result.explanation if attempt.result is not None else None
        return ResultReading(
            attempt_id=attempt.attempt_id,
            state=attempt.state,
            run_config_version=attempt.run_config_version,
            explanation=code,
            explanation_text=explanation_text(code) if code is not None else None,
            error_details=error_details_view(attempt.result),
            result=body,
        )

    async def output_image(self, attempt_id: str, slot_id: str) -> RetainedImage | RetainedUnavailable:
        """One retained output image, read only from the attempt's own directory and verified against its record."""
        return await asyncio.to_thread(self._attempts.read_retained_image, attempt_id, slot_id)

    async def main_revision(self, number: int) -> RevisionReading:
        """The revision as its commit recorded it. `StudioError` says the number names none or Main cannot be read."""
        found = await asyncio.to_thread(read_evidence, self._main, self._attempts, str(number))
        record, evidence = found.revision.record, found.evidence
        return RevisionReading(
            number=record.number,
            source_attempt=record.source_attempt,
            run_config_version=record.run_config_version,
            evaluation_version=record.evaluation_version,
            verdicts=[
                RevisionVerdict(
                    check_id=verdict.check_id,
                    label=verdict.label,
                    kind=verdict.kind,
                    scope=verdict.scope,
                    slot_id=verdict.slot_id,
                    verdict=verdict.verdict,
                )
                for verdict in evidence.verdicts
            ],
            outputs=[
                RevisionOutput(
                    slot_id=output.slot_id,
                    index=output.index,
                    status=output.status,
                    scores=output.scores,
                    detections=_detections(output.detections),
                    image=(
                        AvailableImage(attempt_id=output.image.attempt_id, slot_id=output.image.slot_id)
                        if output.image is not None and output.slot_id in found.readable
                        else UnavailableImage()
                    ),
                )
                for output in evidence.outputs
            ],
            aggregates=evidence.aggregates,
        )

    async def main_revisions(self) -> list[MainRevisionListing]:
        revisions = await asyncio.to_thread(self._main.revisions)
        return [
            MainRevisionListing(
                number=revision.record.number,
                source_attempt=revision.record.source_attempt,
                run_config_version=revision.record.run_config_version,
            )
            for revision in revisions
        ]

    async def forks(self) -> list[ForkListing]:
        return [_fork_listing(record) for record in await self._forks().fork_records()]


def _fork_listing(record: ReadyForkRecord | DamagedForkRecord) -> ForkListing:
    """A fork whose record is not a whole, valid one is listed as damaged under the name the record has."""
    if isinstance(record, DamagedForkRecord) or record.title is None:
        return DamagedForkListing(fork_id=record.fork_id)
    try:
        return ReadyForkListing(
            fork_id=record.fork_id,
            title=record.title,
            origin_attempt_id=record.origin_attempt_id,
            run_config_version=record.run_config_version,
            created_at=record.created_at,
        )
    except ValidationError:
        return DamagedForkListing(fork_id=record.fork_id)


def _detections(recorded: Sequence[RetainedDetection] | None) -> list[ReadDetection] | None:
    if recorded is None:
        return None
    return [ReadDetection(element=item.element, evidence=item.evidence) for item in recorded]


def _body(attempt: Attempt, checks: list[Check], readable: set[str]) -> ResultBody:
    result = attempt.result
    if result is None:
        raise AssertionError("A result body is read from a result.")
    view = result_view(attempt, checks, readable)
    by_id = {check.id: check for check in checks}
    placeholder = view.evidence.kind in ("placeholder", "unjudged", "unfamiliar")
    scored = {slot.slot_id: slot.scores for slot in view.slots if isinstance(slot, ScoredSlot)}
    verdicts = []
    for judged in view.verdicts:
        check = by_id[judged.check_id]
        score = None
        if isinstance(check.threshold, ScoreThreshold) and check.measure is not None and not placeholder:
            if check.scope is CheckScope.AGGREGATE:
                score = (result.aggregates or {}).get(check.measure)
            else:
                score = scored.get(judged.slot_id or "", {}).get(check.measure)
        verdicts.append(
            ResultVerdict(
                check_id=judged.check_id,
                label=judged.label,
                kind=judged.kind,
                scope=judged.scope,
                measure=check.measure,
                threshold=check.threshold,
                slot_id=judged.slot_id,
                verdict=judged.verdict,
                score=score,
            )
        )
    return ResultBody(
        evidence=view.evidence.kind,
        qualifies=view.qualification.qualifies,
        aggregates=result.aggregates,
        checks=view.checks,
        outputs=[_output(attempt.attempt_id, output, readable) for output in result.outputs],
        verdicts=verdicts,
        unreadable_evidence=result.unreadable_evidence,
    )


def _output(attempt_id: str, output: RetainedOutput, readable: set[str]) -> ResultOutput:
    image: OutputImage = (
        AvailableImage(attempt_id=attempt_id, slot_id=output.slot_id)
        if output.slot_id in readable
        else UnavailableImage()
    )
    return ResultOutput(
        slot_id=output.slot_id,
        index=output.index,
        status=output.status,
        scores=output.scores,
        detections=_detections(output.detections),
        checks=None if output.status is SlotStatus.MISSING else (output.checks or []),
        image=image,
        recorded_detections=output.recorded_detections,
        missing_evidence=output.missing_evidence,
        metrics=output.metrics,
        unreadable_evidence=output.unreadable_evidence,
    )
