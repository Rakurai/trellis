"""Qualification as pure policy (slice #86, R1-R6): checks and reported evidence in, verdicts and a reason out.

The interface these tests fix is `trellis_studio.qualification`:

    qualify(checks, slots, aggregates) -> Qualification

`checks` are run config `Check` values, `slots` are `PresentSlot(slot_id, scores, detections)` or
`MissingSlot(slot_id)` in slot order, and `aggregates` is the engine's per-measure aggregate scores or None when it
reported none. `scores` and `detections` are None when the engine reported no evidence of that kind; `detections` is
the set of detected element names, so an empty set means the engine looked and found none. A `Qualification` holds
`verdicts` (`CheckVerdict(check_id, slot_id, verdict)`, `slot_id` None for an aggregate check), `qualifies` and
`reasons` (`Reason(check_id, slot_id, cause)`), one per required check that does not hold.
"""

from typing import Any

import pytest

from trellis_studio.qualification import MissingSlot, PresentSlot, qualify
from trellis_studio.run_config import Check


def check(
    id_: str,
    measure: str,
    threshold: dict[str, Any],
    *,
    kind: str = "required",
    scope: str = "per_output",
) -> Check:
    kind = "optional_target" if kind == "optional" else kind
    return Check.model_validate(
        {"id": id_, "label": id_, "kind": kind, "scope": scope, "measure": measure, "threshold": threshold}
    )


def at_least(value: float) -> dict[str, Any]:
    return {"kind": "score", "direction": "at_least", "value": value}


def at_most(value: float) -> dict[str, Any]:
    return {"kind": "score", "direction": "at_most", "value": value}


def scored(slot_id: str, **scores: float) -> PresentSlot:
    return PresentSlot(slot_id, scores=scores, detections=None)


def verdicts(result: Any) -> dict[tuple[str, str | None], str]:
    return {(v.check_id, v.slot_id): str(v.verdict) for v in result.verdicts}


def reasons(result: Any) -> list[tuple[str, str | None, str]]:
    return [(r.check_id, r.slot_id, str(r.cause)) for r in result.reasons]


def test_a_passing_aggregate_does_not_hide_one_output_that_fails_its_per_output_check() -> None:
    checks = [
        check("floor", "aesthetic", at_least(0.7)),
        check("median", "aesthetic", at_least(0.7), scope="aggregate"),
    ]
    slots = [scored("output-1", aesthetic=0.9), scored("output-2", aesthetic=0.9), scored("output-3", aesthetic=0.3)]

    result = qualify(checks, slots, {"aesthetic": 0.9})

    assert verdicts(result) == {
        ("floor", "output-1"): "passed",
        ("floor", "output-2"): "passed",
        ("floor", "output-3"): "failed",
        ("median", None): "passed",
    }
    assert result.qualifies is False
    assert reasons(result) == [("floor", "output-3", "failed")]


@pytest.mark.parametrize(
    ("threshold", "reported", "expected"),
    [
        (at_least(0.7), 0.7, "passed"),
        (at_least(0.7), 0.69, "failed"),
        (at_most(0.4), 0.4, "passed"),
        (at_most(0.4), 0.41, "failed"),
        (at_most(0.4), 0.0, "passed"),
    ],
)
def test_a_check_holds_at_its_own_threshold_in_its_own_direction(
    threshold: dict[str, Any], reported: float, expected: str
) -> None:
    result = qualify([check("c", "m", threshold)], [scored("output-1", m=reported)], None)

    assert verdicts(result) == {("c", "output-1"): expected}
    assert result.qualifies is (expected == "passed")


def test_each_check_is_judged_against_its_own_threshold_with_no_composite() -> None:
    checks = [check("strict", "a", at_least(0.9)), check("lenient", "b", at_least(0.1))]

    result = qualify(checks, [scored("output-1", a=0.5, b=0.95)], None)

    assert verdicts(result) == {("strict", "output-1"): "failed", ("lenient", "output-1"): "passed"}
    assert result.qualifies is False
    assert reasons(result) == [("strict", "output-1", "failed")]


@pytest.mark.parametrize(
    "slot",
    [
        pytest.param(PresentSlot("output-1", scores=None, detections=None), id="no scores reported"),
        pytest.param(scored("output-1", other=0.99), id="the measure is not among the scores"),
        pytest.param(MissingSlot("output-1"), id="the slot is missing"),
    ],
)
def test_a_check_without_evidence_of_its_kind_is_unverified_and_never_passes(slot: Any) -> None:
    result = qualify([check("c", "aesthetic", at_most(1.0))], [slot], {"aesthetic": 0.0})

    assert verdicts(result) == {("c", "output-1"): "unverified"}
    assert result.qualifies is False
    assert reasons(result) == [("c", "output-1", "missing_evidence")]


def test_an_aggregate_never_satisfies_a_per_output_check_and_outputs_never_satisfy_an_aggregate_check() -> None:
    checks = [
        check("each", "aesthetic", at_least(0.1)),
        check("overall", "adherence", at_least(0.1), scope="aggregate"),
    ]
    slots = [scored("output-1", adherence=0.9)]

    result = qualify(checks, slots, {"aesthetic": 0.9})

    assert verdicts(result) == {("each", "output-1"): "unverified", ("overall", None): "unverified"}
    assert reasons(result) == [("each", "output-1", "missing_evidence"), ("overall", None, "missing_evidence")]


def test_an_aggregate_check_with_no_aggregates_reported_is_unverified() -> None:
    result = qualify([check("overall", "m", at_least(0), scope="aggregate")], [scored("output-1", m=1.0)], None)

    assert verdicts(result) == {("overall", None): "unverified"}


def test_an_aggregate_check_is_judged_once_against_the_reported_aggregate() -> None:
    checks = [check("overall", "m", at_most(0.5), scope="aggregate")]

    result = qualify(checks, [scored("output-1", m=0.1), scored("output-2", m=0.1)], {"m": 0.8})

    assert verdicts(result) == {("overall", None): "failed"}
    assert reasons(result) == [("overall", None, "failed")]


@pytest.mark.parametrize(
    ("state", "detected", "expected"),
    [
        ("absent", frozenset[str](), "passed"),
        ("absent", frozenset({"watermark"}), "failed"),
        ("absent", frozenset({"logo"}), "passed"),
        ("present", frozenset({"watermark"}), "passed"),
        ("present", frozenset[str](), "failed"),
    ],
)
def test_a_detection_check_holds_when_the_element_is_in_the_state_it_requires(
    state: str, detected: frozenset[str], expected: str
) -> None:
    slot = PresentSlot("output-1", scores=None, detections=detected)

    result = qualify([check("no-watermark", "watermark", {"kind": "detection", "holds_when": state})], [slot], None)

    assert verdicts(result) == {("no-watermark", "output-1"): expected}
    assert result.qualifies is (expected == "passed")


@pytest.mark.parametrize("state", ["absent", "present"])
def test_a_missing_detection_report_is_no_evidence_for_either_state(state: str) -> None:
    slot = PresentSlot("output-1", scores={"watermark": 0.0}, detections=None)

    result = qualify([check("c", "watermark", {"kind": "detection", "holds_when": state})], [slot], {"watermark": 0.0})

    assert verdicts(result) == {("c", "output-1"): "unverified"}
    assert reasons(result) == [("c", "output-1", "missing_evidence")]


def test_a_missed_optional_target_stays_visible_and_never_disqualifies() -> None:
    checks = [
        check("floor", "m", at_least(0.5)),
        check("nice", "m", at_least(0.99), kind="optional"),
        check("unknowable", "other", at_least(0.5), kind="optional"),
    ]

    result = qualify(checks, [scored("output-1", m=0.8)], None)

    assert verdicts(result) == {
        ("floor", "output-1"): "passed",
        ("nice", "output-1"): "failed",
        ("unknowable", "output-1"): "unverified",
    }
    assert result.qualifies is True
    assert reasons(result) == []


@pytest.mark.parametrize(
    "checks",
    [
        pytest.param([], id="no check at all"),
        pytest.param([check("nice", "m", at_least(0.99), kind="optional")], id="only a missed optional target"),
    ],
)
def test_a_result_with_no_required_check_qualifies_vacuously_even_when_a_slot_is_missing(checks: list[Check]) -> None:
    """Confirmed by the lead: qualification means every required check holds, so with none there is nothing to fail,
    and a slot that no required check covers cannot make the result unqualified. The completeness rule keeps such a run
    config from being approved at all, so this pins the policy and not a reachable product state."""
    result = qualify(checks, [scored("output-1", m=0.1), MissingSlot("output-2")], None)

    assert result.qualifies is True
    assert reasons(result) == []


def test_a_result_qualifies_only_when_every_required_check_holds_for_every_slot_it_covers() -> None:
    checks = [check("floor", "m", at_least(0.5)), check("cap", "n", at_most(0.5), scope="aggregate")]

    qualifying = qualify(checks, [scored("output-1", m=0.6), scored("output-2", m=0.5)], {"n": 0.5})
    one_slot_missing = qualify(checks, [scored("output-1", m=0.6), MissingSlot("output-2")], {"n": 0.5})

    assert qualifying.qualifies is True
    assert reasons(qualifying) == []
    assert one_slot_missing.qualifies is False
    assert verdicts(one_slot_missing)[("floor", "output-2")] == "unverified"
    assert verdicts(one_slot_missing)[("cap", None)] == "unverified"
    assert reasons(one_slot_missing) == [("floor", "output-2", "missing_evidence"), ("cap", None, "missing_evidence")]


def test_the_reason_names_every_required_check_and_slot_that_does_not_hold_and_its_cause() -> None:
    checks = [check("floor", "m", at_least(0.5)), check("sharp", "s", at_least(0.5))]
    slots = [scored("output-1", m=0.1, s=0.9), scored("output-2", m=0.9)]

    result = qualify(checks, slots, None)

    assert reasons(result) == [
        ("floor", "output-1", "failed"),
        ("sharp", "output-2", "missing_evidence"),
    ]
