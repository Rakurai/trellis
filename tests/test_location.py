"""The last viewed location: a project-local durable file outside Git versioning, and the locations that exist."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from conftest import git, make_project
from test_open_project import snapshot

MakeClient = Callable[..., TestClient]


def location_file(project: Path) -> Path:
    return project / ".git" / "trellis-studio" / "location.json"


def put_location(client: TestClient, location: str) -> Response:
    return client.put("/api/project/location", json={"location": location})


def test_with_no_project_open_there_is_no_location_and_none_can_be_recorded(client: TestClient) -> None:
    assert client.get("/api/studio").json()["location"] is None

    response = put_location(client, "integration")

    assert response.status_code == 409
    assert response.json()["error"]["kind"] == "no_project_open"


def test_a_project_opens_at_integration_and_viewing_it_is_recorded_outside_git(
    client: TestClient, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    client.post("/api/projects/open", json={"directory": str(target)}).raise_for_status()
    assert client.get("/api/studio").json()["location"] == "integration"
    head, tree = git(target, "rev-parse", "HEAD"), git(target, "ls-tree", "-r", "HEAD")
    before = {path: entry for path, entry in snapshot(target).items() if not path.startswith(".git")}

    response = put_location(client, "integration")

    assert response.status_code == 200
    assert response.json() == {"location": "integration"}
    assert json.loads(location_file(target).read_text()) == {"format": 1, "location": "integration"}
    assert sorted(entry.name for entry in location_file(target).parent.iterdir()) == ["location.json"]
    assert git(target, "rev-parse", "HEAD") == head
    assert git(target, "ls-tree", "-r", "HEAD") == tree
    assert git(target, "status", "--porcelain", "--ignored") == ""
    assert {path: entry for path, entry in snapshot(target).items() if not path.startswith(".git")} == before


def test_a_location_that_does_not_exist_is_refused_in_words_and_nothing_is_recorded(
    client: TestClient, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    client.post("/api/projects/open", json={"directory": str(target)}).raise_for_status()

    response = put_location(client, "nowhere")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["kind"] == "location_not_found"
    assert "nowhere" in error["message"]
    assert not location_file(target).exists()
    assert client.get("/api/studio").json()["location"] == "integration"


@pytest.mark.parametrize(
    "content",
    [
        "",
        "not json",
        "[]",
        '{"format": 2, "location": "integration"}',
        '{"format": 1, "location": "branch-9"}',
        '{"format": 1}',
    ],
)
def test_a_location_file_the_studio_cannot_use_opens_the_project_at_integration_and_is_repaired_by_viewing(
    client: TestClient, tmp_path: Path, content: str
) -> None:
    target = make_project(tmp_path / "project")
    location_file(target).parent.mkdir()
    location_file(target).write_text(content)

    response = client.post("/api/projects/open", json={"directory": str(target)})

    assert response.status_code == 200
    assert client.get("/api/studio").json()["location"] == "integration"
    put_location(client, "integration").raise_for_status()
    assert json.loads(location_file(target).read_text()) == {"format": 1, "location": "integration"}
