"""One studio per project: two real studio processes, a real crash, and no change to the project's committed state."""

from collections.abc import Callable
from pathlib import Path

import httpx

from conftest import StudioProcess, git, make_project
from thread_support import repository_state as snapshot

StartStudio = Callable[..., StudioProcess]


def open_in(studio: StudioProcess, directory: Path) -> httpx.Response:
    return studio.http.post("/api/projects/open", json={"directory": str(directory)})


def test_a_project_open_in_one_studio_is_reported_as_open_elsewhere_by_a_second(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    first, second = start_studio(), start_studio()
    assert open_in(first, target).status_code == 200
    held = snapshot(target)

    response = open_in(second, target)

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["kind"] == "project_open_elsewhere"
    assert str(target) in error["message"]
    assert snapshot(target) == held
    assert second.http.get("/api/studio").json()["project"] is None
    assert first.http.get("/api/studio").json()["project"]["path"] == str(target.resolve())


def test_a_project_created_by_one_studio_is_held_against_a_second(start_studio: StartStudio, tmp_path: Path) -> None:
    target = tmp_path / "created"
    first, second = start_studio(), start_studio()
    first.http.post("/api/projects", json={"directory": str(target)}).raise_for_status()

    response = open_in(second, target)

    assert response.status_code == 409
    assert response.json()["error"]["kind"] == "project_open_elsewhere"
    assert git(target, "status", "--porcelain") == ""
