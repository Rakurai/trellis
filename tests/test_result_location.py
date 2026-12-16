"""A recorded result is a workspace location (slice #165, R3), decided by the backend, through real routes and Git.

Wire contract (no model change). A result's location identifier is `results/<attemptId>` in the `location` of
`PUT /api/project/location`, of its response, and of `GET /api/studio`, so the root address redirects to it. It exists
only while the attempt exists. Any other identifier, including one that names no attempt or is malformed, is refused as
`location_not_found` with a message in words, and is never recorded. A recorded location that no longer resolves is
reported as `integration` by `GET /api/studio`, on the running studio and after a restart.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from test_baseline_approval import approve, await_complete

LOCATION = "/api/project/location"
STORED = Path(".git") / "trellis-studio" / "location.json"


def completed_attempt(studio: TestClient, baseline: BaselineProject, engine: SubstituteEngine) -> str:
    attempt_id = str(approve(studio, baseline.commit()).json()["attempt_id"])
    engine.await_launches(1)
    engine.release_render()
    await_complete(studio, attempt_id)
    return attempt_id


def stored(project: Path) -> dict[str, Any]:
    content: dict[str, Any] = json.loads((project / STORED).read_text())
    return content


def current_location(studio: TestClient) -> str:
    return str(studio.get("/api/studio").json()["location"])


def test_viewing_a_result_records_it_outside_git_and_the_root_returns_to_it_after_a_restart(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        attempt_id = completed_attempt(studio, baseline, engine)
        head = git(baseline.path, "rev-parse", "HEAD")

        response = studio.put(LOCATION, json={"location": f"results/{attempt_id}"})

        assert response.status_code == 200
        assert response.json() == {"location": f"results/{attempt_id}"}
        assert current_location(studio) == f"results/{attempt_id}"
    assert stored(baseline.path) == {"format": 1, "location": f"results/{attempt_id}"}
    assert git(baseline.path, "rev-parse", "HEAD") == head
    assert git(baseline.path, "status", "--porcelain") == ""
    with open_studio(baseline.path, engine) as reopened:
        assert current_location(reopened) == f"results/{attempt_id}"


@pytest.mark.parametrize("identifier", ["no-such-attempt", "", "../x", "a/b"])
def test_a_result_location_naming_no_attempt_is_explained_in_words_and_never_recorded(
    baseline: BaselineProject, engine: SubstituteEngine, identifier: str
) -> None:
    with open_studio(baseline.path, engine) as studio:
        attempt_id = completed_attempt(studio, baseline, engine)
        studio.put(LOCATION, json={"location": f"results/{attempt_id}"}).raise_for_status()

        response = studio.put(LOCATION, json={"location": f"results/{identifier}"})

        assert response.status_code == 404
        error = response.json()["error"]
        assert error["kind"] == "location_not_found"
        assert error["message"].endswith(".") and " " in error["message"]
        assert current_location(studio) == f"results/{attempt_id}"
    assert stored(baseline.path) == {"format": 1, "location": f"results/{attempt_id}"}


def test_a_recorded_result_that_no_longer_exists_sends_the_root_to_integration_while_running_and_after_a_restart(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        attempt_id = completed_attempt(studio, baseline, engine)
        studio.put(LOCATION, json={"location": f"results/{attempt_id}"}).raise_for_status()
        shutil.rmtree(baseline.path / ".git" / "trellis-studio" / "attempts" / attempt_id)

        assert current_location(studio) == "integration"
        assert studio.put(LOCATION, json={"location": f"results/{attempt_id}"}).status_code == 404
    with open_studio(baseline.path, engine) as reopened:
        assert current_location(reopened) == "integration"
