"""One studio per project: two real studio processes and a real crash. The lock is the system's, in `.trellis/`."""

from collections.abc import Callable
from pathlib import Path

import httpx

from conftest import StudioProcess, make_project

StartStudio = Callable[..., StudioProcess]


def open_in(studio: StudioProcess, directory: Path) -> httpx.Response:
    return studio.http.post("/api/projects/open", json={"directory": str(directory)})


def test_a_project_open_in_one_studio_is_refused_with_its_cause_by_a_second_and_the_lock_names_no_process(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    first, second = start_studio(), start_studio()
    assert open_in(first, target).status_code == 200

    response = open_in(second, target)

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["kind"] == "project_open_elsewhere"
    assert str(target) in error["message"] and "another studio" in error["message"]
    assert second.http.get("/api/studio").json()["project"] is None
    assert first.http.get("/api/studio").json()["project"]["path"] == str(target.resolve())
    held = [path for path in (target / ".trellis").rglob("*") if path.is_file()]
    assert held, "the studio holds its lock in .trellis/"
    assert not any(str(first.process.pid).encode() in path.read_bytes() for path in held)


def test_after_the_first_studio_is_killed_the_project_opens_in_another(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    first, second = start_studio(), start_studio()
    assert open_in(first, target).status_code == 200
    assert open_in(second, target).status_code == 409

    first.kill()

    assert open_in(second, target).status_code == 200
    assert second.http.get("/api/studio").json()["project"]["path"] == str(target.resolve())
