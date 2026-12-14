"""One studio per project: two real studio processes, a real crash, and no change to the project's committed state."""

import signal
from collections.abc import Callable
from pathlib import Path

import httpx

from conftest import StudioProcess, git, make_project
from test_open_project import snapshot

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


def test_holding_a_project_leaves_its_committed_state_untouched(start_studio: StartStudio, tmp_path: Path) -> None:
    target = make_project(tmp_path / "project")
    head = git(target, "rev-parse", "HEAD")

    assert open_in(start_studio(), target).status_code == 200

    assert git(target, "rev-parse", "HEAD") == head
    assert git(target, "rev-list", "--count", "--all") == "1"
    assert git(target, "status", "--porcelain") == ""
    assert git(target, "ls-tree", "-r", "--name-only", "HEAD") == "trellis-project.json"


def test_the_second_studio_can_still_open_a_different_project(start_studio: StartStudio, tmp_path: Path) -> None:
    held = make_project(tmp_path / "held")
    free = make_project(tmp_path / "free")
    first, second = start_studio(), start_studio()
    open_in(first, held)
    assert open_in(second, held).status_code == 409

    assert open_in(second, free).status_code == 200


def test_a_lock_left_by_a_studio_that_was_killed_does_not_block_opening(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    first, second = start_studio(), start_studio()
    assert open_in(first, target).status_code == 200
    first.kill()

    response = open_in(second, target)

    assert response.status_code == 200
    assert response.json()["path"] == str(target.resolve())
    assert git(target, "status", "--porcelain") == ""


def test_a_project_created_by_one_studio_is_held_against_a_second(start_studio: StartStudio, tmp_path: Path) -> None:
    target = tmp_path / "created"
    first, second = start_studio(), start_studio()
    first.http.post("/api/projects", json={"directory": str(target)}).raise_for_status()

    response = open_in(second, target)

    assert response.status_code == 409
    assert response.json()["error"]["kind"] == "project_open_elsewhere"
    assert git(target, "status", "--porcelain") == ""


def test_a_project_created_by_a_studio_that_was_killed_can_be_opened(start_studio: StartStudio, tmp_path: Path) -> None:
    target = tmp_path / "created"
    first, second = start_studio(), start_studio()
    first.http.post("/api/projects", json={"directory": str(target)}).raise_for_status()
    first.process.send_signal(signal.SIGKILL)
    first.process.wait(timeout=10)

    assert open_in(second, target).status_code == 200
