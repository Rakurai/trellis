"""The per-user record of the last open project and a project path given at startup, with real processes and git."""

from collections.abc import Callable
from pathlib import Path

from conftest import StudioProcess

StartStudio = Callable[..., StudioProcess]


def project_view(path: Path) -> dict[str, object]:
    return {"name": path.name, "path": str(path.resolve())}


def test_a_restarted_studio_given_no_path_reopens_the_recorded_project(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = tmp_path / "lighthouse"
    first = start_studio()
    first.http.post("/api/projects", json={"directory": str(target)}).raise_for_status()
    first.kill()

    body = start_studio().http.get("/api/studio").json()

    assert body["project"] == project_view(target)
    assert body["open_failure"] is None


def test_a_startup_path_that_cannot_be_opened_is_reported_and_the_recorded_project_is_not_opened_instead(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    recorded_project = tmp_path / "lighthouse"
    first = start_studio()
    first.http.post("/api/projects", json={"directory": str(recorded_project)}).raise_for_status()
    first.kill()

    body = start_studio(tmp_path / "gone").http.get("/api/studio").json()

    assert body["project"] is None
    assert body["open_failure"] is not None
