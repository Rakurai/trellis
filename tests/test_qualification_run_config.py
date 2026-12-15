"""A check that an element must be absent or present is fully specified by a detection threshold (slice #86, R4)."""

import pytest

from baseline_support import EVALUATION_VERSION, BaselineProject, SubstituteEngine, complete_run_config, open_studio


def config_with_threshold(threshold: dict[str, object]) -> dict[str, object]:
    return complete_run_config(
        evaluation={
            "version": EVALUATION_VERSION,
            "checks": [
                {
                    "id": "no-watermark",
                    "label": "No watermark",
                    "kind": "required",
                    "scope": "per_output",
                    "measure": "watermark",
                    "threshold": threshold,
                    "evidence": "detection",
                }
            ],
        }
    )


@pytest.mark.parametrize("state", ["absent", "present"])
def test_a_required_detection_check_counts_as_fully_specified_so_the_version_can_be_approved(
    baseline: BaselineProject, engine: SubstituteEngine, state: str
) -> None:
    baseline.commit(config_with_threshold({"kind": "detection", "holds_when": state}))
    with open_studio(baseline.path, engine) as studio:
        shown = studio.get("/api/project/run-config").json()

    assert shown["problems"] == []
    assert shown["can_approve"] is True


@pytest.mark.parametrize(
    "threshold",
    [
        {"kind": "detection", "holds_when": "sometimes"},
        {"kind": "detection", "holds_when": "absent", "value": 1.0},
        {},
    ],
)
def test_a_threshold_that_is_neither_a_score_nor_a_detection_state_is_a_visible_failure(
    baseline: BaselineProject, engine: SubstituteEngine, threshold: dict[str, object]
) -> None:
    baseline.commit(config_with_threshold(threshold))
    with open_studio(baseline.path, engine) as studio:
        response = studio.get("/api/project/run-config")

    assert response.status_code == 422
    assert response.json()["error"]["kind"] == "run_config_invalid"
