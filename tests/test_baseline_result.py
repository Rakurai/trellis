"""The baseline attempt's progress and retained result (slice #65, R7 and R8), against the substitute engine."""

import shutil
from typing import Any

from fastapi.testclient import TestClient

from baseline_support import (
    EVALUATION_VERSION,
    BaselineProject,
    SubstituteEngine,
    open_studio,
    wait_until,
)
from conftest import git
from substitute_engine import SCORES, fake_png
from test_baseline_approval import approve

ATTEMPT = "/api/project/attempts"


def finished_attempt(studio: TestClient, attempt_id: str) -> dict[str, Any]:
    wait_until(lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete")
    body: dict[str, Any] = studio.get(f"{ATTEMPT}/{attempt_id}").json()
    return body


def test_the_result_has_a_slot_per_declared_output_and_keeps_its_images_after_the_engine_files_are_gone(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = approve(studio, version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        before = finished_attempt(studio, attempt_id)

        shutil.rmtree(launch.run_dir)
        after = studio.get(f"{ATTEMPT}/{attempt_id}").json()
        image_url = after["result"]["slots"][0]["image"]["url"]
        image = studio.get(image_url)

    assert after == before
    assert after["result"]["evaluation_version"] == EVALUATION_VERSION
    assert after["result"]["slots"] == [
        {
            "slot_id": "output-1",
            "index": 1,
            "status": "scored",
            "scores": {"aesthetic": SCORES["aesthetic"]},
            "image": {"kind": "available", "url": f"{ATTEMPT}/{attempt_id}/outputs/output-1/image"},
        }
    ]
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content == fake_png(1234)
    assert git(baseline.path, "status", "--porcelain") == ""
