"""Completeness conditions about the budget and the checks, and the judgment of a fully stated config."""

import pytest

from run_config_support import (
    complete_config,
    judge,
    median_style_target,
    named,
    no_watermark_check,
    prompt_check,
)
from trellis_studio.completeness import ProblemCode
from trellis_studio.run_config import (
    Check,
    CheckScope,
    DetectionState,
    DetectionThreshold,
    Direction,
    EvidenceKind,
    ScoreThreshold,
)


@pytest.mark.parametrize("count", [None, 0, -1])
def test_an_output_count_below_one_is_named_and_no_output_is_reported_unscored(count: int | None) -> None:
    config = complete_config()
    config.budget.output_count = count

    assert named(judge(config)) == [(ProblemCode.OUTPUT_COUNT_INVALID, "output count")]


def test_an_aggregate_check_never_scores_an_output_for_a_per_output_requirement() -> None:
    config = complete_config()
    config.evaluation.checks = [
        prompt_check().model_copy(update={"scope": CheckScope.AGGREGATE}),
        median_style_target(),
    ]

    assert named(judge(config)) == [
        (ProblemCode.OUTPUT_UNSCORED, "1"),
        (ProblemCode.OUTPUT_UNSCORED, "2"),
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("measure", None),
        ("measure", "  "),
        ("threshold", None),
        ("evidence", None),
    ],
)
def test_a_required_check_missing_a_piece_names_that_piece(field: str, value: object) -> None:
    config = complete_config()
    config.evaluation.checks[0] = prompt_check().model_copy(update={field: value})

    result = judge(config)

    assert named(result) == [(ProblemCode.CHECK_UNDERSPECIFIED, f"prompt-adherence.{field}")]


@pytest.mark.parametrize(
    ("threshold", "evidence"),
    [
        (ScoreThreshold(value=0.5, direction=Direction.AT_MOST), EvidenceKind.DETECTION),
        (DetectionThreshold(holds_when=DetectionState.PRESENT), EvidenceKind.AXIS_SCORE),
    ],
)
def test_a_threshold_that_its_evidence_kind_cannot_supply_is_named(
    threshold: ScoreThreshold | DetectionThreshold, evidence: EvidenceKind
) -> None:
    config = complete_config()
    mismatched: Check = prompt_check().model_copy(update={"threshold": threshold, "evidence": evidence})
    config.evaluation.checks[0] = mismatched

    assert named(judge(config)) == [(ProblemCode.CHECK_EVIDENCE_MISMATCH, "prompt-adherence")]


def test_two_checks_with_one_identifier_are_named() -> None:
    config = complete_config()
    config.evaluation.checks[1] = no_watermark_check().model_copy(update={"id": "prompt-adherence"})

    assert named(judge(config)) == [(ProblemCode.CHECK_ID_DUPLICATE, "prompt-adherence")]
