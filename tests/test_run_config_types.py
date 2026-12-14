"""The run config types hold the shapes `docs/model.md` fixes: no weight on a check, stable persisted values."""

import pytest
from pydantic import ValidationError

from run_config_support import complete_config, no_watermark_check
from trellis_studio.run_config import Check, RunConfig


def test_a_check_with_a_weight_is_refused() -> None:
    body = no_watermark_check().model_dump(mode="json") | {"weight": 2}

    with pytest.raises(ValidationError):
        Check.model_validate(body)


def test_a_forbidden_element_is_a_required_check_that_holds_when_the_detection_is_absent() -> None:
    assert no_watermark_check().model_dump(mode="json") == {
        "id": "no-watermark",
        "label": "Has no watermark",
        "kind": "required",
        "scope": "per_output",
        "measure": "watermark",
        "threshold": {"kind": "detection", "holds_when": "absent"},
        "evidence": "detection",
    }


def test_a_score_threshold_states_its_direction_and_a_run_config_survives_json() -> None:
    config = complete_config()

    body = config.model_dump(mode="json")

    assert body["evaluation"]["checks"][0]["threshold"] == {"kind": "score", "value": 0.7, "direction": "at_least"}
    assert body["intended_change"] == {"kind": "baseline_only"}
    assert RunConfig.model_validate_json(config.model_dump_json()) == config
