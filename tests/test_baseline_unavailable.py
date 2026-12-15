"""A retained image that has gone missing from the project shows as unavailable (slice #96, R5).

Wire contract: a slot's `image` is `{kind: "available", url}` while the retained file can be read and
`{kind: "unavailable"}` once it cannot. The rest of the attempt, including every other slot, its scores and the
verdicts, is unchanged and opens with a 200. The image route answers `output_not_found` for the lost image.
The first test needs only scored outputs; the second adds an evaluation failure with an image, so it also needs the
partial-render reading and is expected to pass last. That the images stay available after the engine's working files
are gone is covered by `test_baseline_result.py` and `test_baseline_partial.py`.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from baseline_support import (
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    batch_config,
    open_studio,
    wait_until,
)
from substitute_engine import fake_png
from test_baseline_qualification import at_least, check

ATTEMPT = "/api/project/attempts"


def retained_image(project: Path, attempt_id: str, slot_id: str) -> Path:
    return project / ".git" / "trellis-studio" / "attempts" / attempt_id / "outputs" / f"{slot_id}.png"


def complete_attempt(
    studio: TestClient, engine: SubstituteEngine, version: str
) -> tuple[str, dict[str, Any]]:
    attempt_id = studio.post("/api/project/approvals", json={"version": version}).json()["attempt_id"]
    engine.await_launches(1)
    engine.release_render()
    wait_until(lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete")
    return attempt_id, studio.get(f"{ATTEMPT}/{attempt_id}").json()


def test_a_retained_image_that_has_gone_missing_is_unavailable_and_the_rest_of_the_result_still_opens(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(2, monkeypatch)
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id, before = complete_attempt(studio, engine, version)
        retained_image(baseline.path, attempt_id, "output-1").unlink()

        response = studio.get(f"{ATTEMPT}/{attempt_id}")
        lost = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/image")
        kept = studio.get(response.json()["result"]["slots"][1]["image"]["url"])

    after = response.json()
    assert response.status_code == 200
    first, second = after["result"]["slots"]
    assert first["image"] == {"kind": "unavailable"}
    assert first["scores"] == before["result"]["slots"][0]["scores"]
    assert second == before["result"]["slots"][1]
    assert kept.content == fake_png(22)
    assert after["result"]["verdicts"] == before["result"]["verdicts"]
    assert after["result"]["qualification"] == before["result"]["qualification"]
    assert lost.status_code == 404
    assert lost.json()["error"]["kind"] == "output_not_found"


def test_an_evaluation_failure_whose_retained_image_has_gone_missing_is_unavailable_and_keeps_its_status(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(2, monkeypatch)
    engine.report(outputs=[{"status": "evaluation_failed_with_image"}, {}])
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id, _ = complete_attempt(studio, engine, version)
        retained_image(baseline.path, attempt_id, "output-1").unlink()

        response = studio.get(f"{ATTEMPT}/{attempt_id}")

    assert response.status_code == 200
    assert response.json()["result"]["slots"][0] == {
        "slot_id": "output-1",
        "index": 1,
        "status": "evaluation_failed_with_image",
        "image": {"kind": "unavailable"},
    }
