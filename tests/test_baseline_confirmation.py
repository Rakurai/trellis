"""The operator's confirmation of the real render (live baseline slice 2, R1 and R2), through real routes and real
Git, with the substitute engine as a separate process. No real render.

Wire contract (Pydantic owns it; the generated OpenAPI document and TypeScript types are regenerated, never edited).

- `POST /api/project/approvals` takes `{version, confirmed_real_render}` and
  `POST /api/project/attempts/{attempt_id}/run-again` takes `{confirmed_real_render}`. The flag is `false` when it is
  absent, and the run-again body may be omitted. The flag is the operator's confirmation after the disclosure that the
  run makes one real render through comfy-opt and ComfyUI.
- A request that would start a render without `confirmed_real_render: true` is refused with the declared failure kind
  `real_render_not_confirmed` (HTTP 422) and a plain message, and starts and records nothing: no import, no engine
  process, no attempt record.
- A request that starts nothing needs no confirmation: approving a version that already has an attempt answers that
  original attempt, and Run again on an attempt that already has a successor answers the successor, exactly as without
  the flag. An unknown attempt is still `attempt_not_found`.
"""

from pathlib import Path

import pytest
from httpx2 import Response

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from test_baseline_approval import APPROVALS, approve
from test_baseline_run_again import fail_attempt, run_again

RUN_CONFIG = "/api/project/run-config"
NOT_CONFIRMED = "real_render_not_confirmed"


def attempts_directory(baseline: BaselineProject) -> Path:
    return baseline.path / ".git" / "trellis-studio" / "attempts"


def recorded_attempts(baseline: BaselineProject) -> list[str]:
    directory = attempts_directory(baseline)
    return sorted(entry.name for entry in directory.iterdir()) if directory.exists() else []


def assert_refused_and_nothing_started(response: Response, baseline: BaselineProject, engine: SubstituteEngine) -> None:
    assert response.status_code == 422
    assert response.json()["error"]["kind"] == NOT_CONFIRMED
    assert "real render" in response.json()["error"]["message"]
    assert engine.imports() == []
    assert engine.launch_count() == 0


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"version": "{version}"}, id="no confirmation"),
        pytest.param({"version": "{version}", "confirmed_real_render": False}, id="confirmation declined"),
    ],
)
def test_approving_without_the_confirmation_is_refused_and_starts_and_records_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, body: dict[str, object]
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        refused = studio.post(APPROVALS, json={k: version if v == "{version}" else v for k, v in body.items()})
        shown = studio.get(RUN_CONFIG).json()

    assert_refused_and_nothing_started(refused, baseline, engine)
    assert recorded_attempts(baseline) == []
    assert shown["can_approve"] is True and shown["attempt_id"] is None and shown["attempts"] == []


def test_the_confirmation_is_what_starts_the_render_and_a_refusal_does_not_use_it_up(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        studio.post(APPROVALS, json={"version": version})
        approved = approve(studio, version)
        engine.await_launches(1)

    assert approved.status_code == 200
    assert approved.json()["state"] == "running"
    assert engine.launch_count() == 1
    assert len(recorded_attempts(baseline)) == 1


def test_retrying_the_approval_of_a_version_that_has_an_attempt_needs_no_confirmation_and_starts_nothing_new(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first = approve(studio, version).json()["attempt_id"]
        engine.await_launches(1)
        retried = studio.post(APPROVALS, json={"version": version})

    assert retried.status_code == 200
    assert retried.json()["attempt_id"] == first
    assert engine.launch_count() == 1


@pytest.mark.parametrize("body", [pytest.param(None, id="no body"), pytest.param({}, id="no flag"),
                                  pytest.param({"confirmed_real_render": False}, id="declined")])
def test_run_again_without_the_confirmation_is_refused_and_records_and_starts_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, body: dict[str, object] | None
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        refused = studio.post(f"/api/project/attempts/{first_id}/run-again", json=body)
        shown = studio.get(RUN_CONFIG).json()

    assert refused.status_code == 422
    assert refused.json()["error"]["kind"] == NOT_CONFIRMED
    assert "real render" in refused.json()["error"]["message"]
    assert engine.launch_count() == 1
    assert len(engine.imports()) == 1
    assert recorded_attempts(baseline) == [first_id]
    assert [a["attempt_id"] for a in shown["attempts"]] == [first_id]
    assert shown["can_run_again"] is True


def test_the_confirmation_is_what_starts_the_second_render(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        studio.post(f"/api/project/attempts/{first_id}/run-again")
        second = run_again(studio, first_id)
        engine.await_launches(2)

    assert second.status_code == 200
    assert second.json()["attempt_id"] != first_id
    assert engine.launch_count() == 2


def test_run_again_on_an_attempt_that_already_has_a_successor_answers_it_without_a_confirmation(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        successor = run_again(studio, first_id).json()["attempt_id"]
        engine.await_launches(2)
        retried = studio.post(f"/api/project/attempts/{first_id}/run-again")

    assert retried.status_code == 200
    assert retried.json()["attempt_id"] == successor
    assert engine.launch_count() == 2


def test_an_unknown_attempt_is_still_not_found_without_the_confirmation(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        response = studio.post("/api/project/attempts/nothing-here/run-again")

    assert response.status_code == 404
    assert response.json()["error"]["kind"] == "attempt_not_found"

