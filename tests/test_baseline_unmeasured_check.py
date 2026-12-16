"""An optional check with no `measure` (assumption A14, PROVISIONAL, slice #120). `docs/model.md` says a check's measure
is what the engine observes, and the completeness rule only requires one of a required check. It does not say how an
optional check without one reaches the engine. Until the lead settles it, the studio sends the engine nothing for such
a check and the check is unverified, so it never passes and never disqualifies. The assumption lives in one place, the
engine adapter's launch, and these tests are the only others that know it."""

import json
from typing import Any

from baseline_support import (
    EVALUATION_VERSION,
    BaselineProject,
    SubstituteEngine,
    as_retained_before_evaluator_kinds,
    complete_run_config,
    open_studio,
    wait_until,
)
from test_baseline_approval import approve
from test_baseline_qualification import at_least, check


def test_an_optional_check_with_no_measure_is_not_sent_to_the_engine_and_is_unverified_without_disqualifying(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    unmeasured = {"id": "nice-to-have", "label": "Nice to have", "kind": "optional_target", "scope": "aggregate"}
    checks = [check("floor", "aesthetic", at_least(0.5)), unmeasured]
    version = baseline.commit(complete_run_config(evaluation={"version": EVALUATION_VERSION, "checks": checks}))
    with open_studio(baseline.path, engine) as studio:
        shown = studio.get("/api/project/run-config").json()
        attempt_id = approve(studio, version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        url = f"/api/project/attempts/{attempt_id}"
        wait_until(lambda: studio.get(url).json()["state"] == "complete", "the attempt to complete")
        as_retained_before_evaluator_kinds(baseline.path, attempt_id)
        result: dict[str, Any] = studio.get(url).json()["result"]

    sent = json.loads((launch.target / "goal.yaml").read_text())["axes"]
    assert shown["complete"] is True
    assert sent == [{"name": "aesthetic", "description": "aesthetic", "weight": 1}]
    verdicts = {v["check_id"]: v["verdict"] for v in result["verdicts"]}
    assert verdicts == {"floor": "passed", "nice-to-have": "unverified"}
    assert result["qualification"] == {"qualifies": True, "reasons": []}
