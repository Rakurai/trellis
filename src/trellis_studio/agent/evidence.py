"""The one reader of recorded evidence for the Studio Agent: attempts, Main's revisions and forks, as projections.

It composes the stores the agent may read and answers typed projections of what they recorded: identifiers, labels,
scores, detections, checks, aggregates, failure details and fork titles, exactly as the engine recorded them. Results
come from `approval.result_view`, so the agent is told what the operator is told. Records the stores cannot read
raise the errors in `UNREADABLE`.
"""

import asyncio
from collections.abc import Callable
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
    ReadyForkListing,
    ResultBody,
    ResultOutput,
    ResultReading,
    RevisionOutput,
    RevisionReading,
    UnavailableImage,
)
from trellis_studio.approval import error_details_view, result_view
from trellis_studio.attempt_store import (
    Attempt,
    AttemptRecordInvalid,
    AttemptStore,
    RetainedImage,
    RetainedOutput,
    RetainedUnavailable,
)
from trellis_studio.errors import StudioError
from trellis_studio.explanations import explanation_text
from trellis_studio.main_revision import read_evidence
from trellis_studio.main_store import MainStore, MainUnreadable

UNREADABLE = (AttemptRecordInvalid, MainUnreadable, StudioError, ValidationError, OSError)
"""What reading a record can raise. The operation answers each in fixed words and logs the class only."""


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
        forks: Callable[[], ForkRecords],
    ) -> None:
        self._attempts = attempts
        self._main = main
        self._forks = forks
        """Supplied as a provider because the fork service is composed with this reader."""

    async def result(self, attempt_id: str) -> ResultReading | None:
        """The attempt as the agent reads it, or None when no attempt has this identifier."""
        attempt = await asyncio.to_thread(self._attempts.read, attempt_id)
        if attempt is None:
            return None
        body: ResultBody | None = None
        if attempt.result is not None:
            readable = await asyncio.to_thread(self._attempts.readable_slots, attempt)
            body = _body(attempt, readable)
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
            outputs=[
                RevisionOutput(
                    slot_id=output.slot_id,
                    index=output.index,
                    status=output.status,
                    scores=output.scores,
                    checks=output.checks,
                    detections=output.detections,
                    image=(
                        AvailableImage(attempt_id=output.image.attempt_id, slot_id=output.image.slot_id)
                        if output.image is not None and output.slot_id in found.readable
                        else UnavailableImage()
                    ),
                )
                for output in evidence.outputs
            ],
            aggregates=evidence.aggregates,
            checks=evidence.checks,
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


def _body(attempt: Attempt, readable: set[str]) -> ResultBody:
    result = attempt.result
    if result is None:
        raise AssertionError("A result body is read from a result.")
    view = result_view(attempt, readable)
    return ResultBody(
        evidence=view.evidence.kind,
        aggregates=result.aggregates,
        checks=view.checks,
        outputs=[_output(attempt.attempt_id, output, readable) for output in result.outputs],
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
        checks=output.checks,
        image=image,
        detections=output.detections,
        missing_evidence=output.missing_evidence,
        metrics=output.metrics,
        unreadable_evidence=output.unreadable_evidence,
    )
