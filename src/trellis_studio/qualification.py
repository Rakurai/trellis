"""Qualification as pure policy: run config checks and reported evidence in, verdicts and reasons out.

No I/O, no clock, no Git and no knowledge of the engine's manifest. Each check is judged on its own against its own
threshold; nothing is averaged, weighted or combined into a composite. A check without evidence of its kind is
unverified and never passes. An aggregate check covers every slot, so it is unverified whenever any slot is missing,
however well the engine scored the aggregate.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from trellis_studio.run_config import Check, DetectionThreshold, ScoreThreshold


class Verdict(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    UNVERIFIED = "unverified"


class Cause(StrEnum):
    FAILED = "failed"
    MISSING_EVIDENCE = "missing_evidence"


@dataclass(frozen=True)
class PresentSlot:
    """An output the engine reported. `None` means no evidence of that kind; an empty set means none detected."""

    slot_id: str
    scores: Mapping[str, float] | None
    detections: frozenset[str] | None


@dataclass(frozen=True)
class MissingSlot:
    slot_id: str


Slot = PresentSlot | MissingSlot


@dataclass(frozen=True)
class CheckVerdict:
    check_id: str
    slot_id: str | None
    verdict: Verdict


@dataclass(frozen=True)
class Reason:
    check_id: str
    slot_id: str | None
    cause: Cause


@dataclass(frozen=True)
class Qualification:
    verdicts: tuple[CheckVerdict, ...]
    qualifies: bool
    reasons: tuple[Reason, ...]


def _judge_score(threshold: ScoreThreshold, score: float | None) -> Verdict:
    if score is None:
        return Verdict.UNVERIFIED
    holds = score >= threshold.value if threshold.direction == "at_least" else score <= threshold.value
    return Verdict.PASSED if holds else Verdict.FAILED


def _judge_detection(threshold: DetectionThreshold, detections: frozenset[str] | None, element: str) -> Verdict:
    if detections is None:
        return Verdict.UNVERIFIED
    detected = element in detections
    return Verdict.PASSED if detected == (threshold.state == "present") else Verdict.FAILED


def _judge_slot(check: Check, slot: Slot) -> Verdict:
    if isinstance(slot, MissingSlot):
        return Verdict.UNVERIFIED
    match check.threshold:
        case ScoreThreshold():
            score = None if slot.scores is None else slot.scores.get(check.measure)
            return _judge_score(check.threshold, score)
        case DetectionThreshold():
            return _judge_detection(check.threshold, slot.detections, check.measure)
        case None:
            return Verdict.UNVERIFIED


def _judge_aggregate(check: Check, aggregates: Mapping[str, float] | None) -> Verdict:
    match check.threshold:
        case ScoreThreshold():
            score = None if aggregates is None else aggregates.get(check.measure)
            return _judge_score(check.threshold, score)
        case DetectionThreshold() | None:
            return Verdict.UNVERIFIED


def qualify(
    checks: Sequence[Check], slots: Sequence[Slot], aggregates: Mapping[str, float] | None
) -> Qualification:
    verdicts: list[CheckVerdict] = []
    reasons: list[Reason] = []
    any_missing = any(isinstance(slot, MissingSlot) for slot in slots)
    for check in checks:
        judged: list[CheckVerdict]
        if check.scope == "aggregate":
            verdict = Verdict.UNVERIFIED if any_missing else _judge_aggregate(check, aggregates)
            judged = [CheckVerdict(check.id, None, verdict)]
        else:
            judged = [CheckVerdict(check.id, slot.slot_id, _judge_slot(check, slot)) for slot in slots]
        verdicts.extend(judged)
        if check.kind == "required":
            reasons.extend(
                Reason(v.check_id, v.slot_id, Cause.FAILED if v.verdict is Verdict.FAILED else Cause.MISSING_EVIDENCE)
                for v in judged
                if v.verdict is not Verdict.PASSED
            )
    return Qualification(verdicts=tuple(verdicts), qualifies=not reasons, reasons=tuple(reasons))
