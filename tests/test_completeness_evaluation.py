"""Completeness conditions about the budget and the checks, and the judgment of a fully stated config."""

import pytest

from run_config_support import complete_config, judge, named, no_watermark_check, prompt_check, style_preference
from trellis_studio.completeness import ProblemCode


@pytest.mark.parametrize("count", [None, 0, -1])
def test_an_output_count_below_one_is_named(count: int | None) -> None:
    config = complete_config()
    config.budget.output_count = count

    assert named(judge(config)) == [(ProblemCode.OUTPUT_COUNT_INVALID, "output count")]


def test_a_config_with_only_elements_has_nothing_to_score_and_is_named() -> None:
    config = complete_config()
    config.evaluation.checks = [no_watermark_check(), style_preference()]

    assert named(judge(config)) == [(ProblemCode.NO_SCORE_AXIS, "evaluation")]


@pytest.mark.parametrize("measure", [None, "  "])
def test_a_check_with_no_measure_is_named(measure: str | None) -> None:
    config = complete_config()
    config.evaluation.checks[1] = no_watermark_check().model_copy(update={"measure": measure})

    assert named(judge(config)) == [(ProblemCode.CHECK_UNDERSPECIFIED, "no-watermark.measure")]


def test_two_checks_with_one_identifier_are_named() -> None:
    config = complete_config()
    config.evaluation.checks[1] = no_watermark_check().model_copy(update={"id": "prompt-adherence"})

    assert named(judge(config)) == [(ProblemCode.CHECK_ID_DUPLICATE, "prompt-adherence")]


def test_an_element_listed_twice_is_named_because_the_engine_refuses_such_a_goal() -> None:
    config = complete_config()
    config.evaluation.checks.append(prompt_check().model_copy(update={"id": "again", "kind": "required_element"}))
    config.evaluation.checks[1] = no_watermark_check().model_copy(update={"measure": "prompt_adherence"})

    assert named(judge(config)) == [(ProblemCode.CHECK_MEASURE_DUPLICATE, "prompt_adherence")]
