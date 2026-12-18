"""An approved run config's checks reach the engine as the goal it supports (live baseline slice 1), through real routes
with the substitute engine as a separate process. Score axes are the goal's axes; a required, optional or forbidden
element goes to the goal field of that name, never to the axes, so the engine judges it and records the outcome."""

import json

from attempt_support import approve, check, config_with
from baseline_support import BaselineProject, SubstituteEngine, open_studio


def test_score_axes_are_sent_as_axes_and_elements_as_the_goals_required_optional_and_forbidden_elements(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(
        config_with(
            check("sharp", "sharpness"),
            check("hat", "hat", "required_element"),
            check("scarf", "scarf", "optional_element"),
            check("clean", "watermark", "forbidden_element"),
        )
    )
    with open_studio(baseline.path, engine) as studio:
        approve(studio, version)
        (launch,) = engine.await_launches(1)

    goal = json.loads((launch.target / "goal.yaml").read_text())
    assert [axis["name"] for axis in goal["axes"]] == ["sharpness"]
    assert goal["required_elements"] == [{"name": "hat"}]
    assert goal["optional_elements"] == [{"name": "scarf"}]
    assert goal["forbidden_elements"] == [{"name": "watermark"}]
