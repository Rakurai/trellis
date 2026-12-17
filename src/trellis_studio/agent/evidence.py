"""The one reader of recorded evidence for the Studio Agent: attempts, Main's revisions and forks, as projections.

It composes the stores the agent may read and answers only typed projections of identifiers, closed vocabularies and
numbers. Verdicts come from `approval.result_view`, so the agent is told what the operator is told, and never the
engine's words, the operator's labels or a host path. Records the stores cannot read raise the errors in `UNREADABLE`.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from pydantic import ValidationError

from trellis_studio.agent.projections import (
    DamagedForkListing,
    ForkListing,
    MainRevisionListing,
    ReadyForkListing,
    ResultBody,
    ResultOutput,
    ResultReading,
    ResultVerdict,
    identifier_or,
)
from trellis_studio.approval import ScoredSlot, result_view
from trellis_studio.attempt_store import Attempt, AttemptRecordInvalid, AttemptStore
from trellis_studio.errors import StudioError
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
        """The attempt as the agent may read it, or None when no attempt has this identifier."""
        attempt = await asyncio.to_thread(self._attempts.read, attempt_id)
        if attempt is None:
            return None
        body: ResultBody | None = None
        if attempt.result is not None:
            checks = (await self._proposal.run_config(attempt.run_config_version)).evaluation.checks
            body = _body(attempt, checks)
        return ResultReading(
            attempt_id=attempt.attempt_id,
            state=attempt.state,
            run_config_version=attempt.run_config_version,
            explanation=attempt.result.explanation if attempt.result is not None else None,
            result=body,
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
        listing: list[ForkListing] = []
        for position, record in enumerate(await self._forks().fork_records(), start=1):
            placeholder = f"fork-{position}"
            if isinstance(record, DamagedForkRecord):
                listing.append(DamagedForkListing(fork_id=identifier_or(record.fork_id, placeholder)))
                continue
            try:
                listing.append(
                    ReadyForkListing(
                        fork_id=record.fork_id,
                        origin_attempt_id=record.origin_attempt_id,
                        run_config_version=record.run_config_version,
                        created_at=record.created_at,
                    )
                )
            except ValidationError:
                listing.append(DamagedForkListing(fork_id=placeholder))
        return listing


def _body(attempt: Attempt, checks: list[Check]) -> ResultBody:
    result = attempt.result
    if result is None:
        raise AssertionError("A result body is read from a result.")
    view = result_view(attempt, checks, set())
    by_id = {check.id: check for check in checks}
    placeholder = view.evidence.kind in ("placeholder", "unjudged", "unfamiliar")
    scored = {slot.slot_id: slot.scores for slot in view.slots if isinstance(slot, ScoredSlot)}
    positions = {check.id: position for position, check in enumerate(checks, start=1)}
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
                check_id=identifier_or(judged.check_id, f"check-{positions[judged.check_id]}"),
                slot_id=judged.slot_id,
                verdict=judged.verdict,
                score=score,
            )
        )
    return ResultBody(
        evidence=view.evidence.kind,
        qualifies=view.qualification.qualifies,
        outputs=[ResultOutput(slot_id=slot.slot_id, index=slot.index, status=slot.status) for slot in view.slots],
        verdicts=verdicts,
    )
