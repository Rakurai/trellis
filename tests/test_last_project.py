"""The per-user record of the last open project and a project path given at startup, with real processes and git."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import StudioProcess, make_project

StartStudio = Callable[..., StudioProcess]
MakeClient = Callable[..., TestClient]


def record_file(home: Path) -> Path:
    return home / ".trellis" / "last-project.json"


def write_record(home: Path, content: str) -> None:
    record_file(home).parent.mkdir(exist_ok=True)
    record_file(home).write_text(content)


def recorded(path: Path) -> str:
    return json.dumps({"format": 1, "path": str(path.resolve())})


def project_view(path: Path) -> dict[str, object]:
    main = {"kind": "empty", "revision_count": 0}
    return {"name": path.name, "path": str(path.resolve()), "main": main, "read_only": False}


@pytest.mark.parametrize("how_it_ends", ["crash", "stop"])
def test_a_restarted_studio_given_no_path_reopens_the_recorded_project(
    start_studio: StartStudio, tmp_path: Path, how_it_ends: str
) -> None:
    target = tmp_path / "lighthouse"
    first = start_studio()
    first.http.post("/api/projects", json={"directory": str(target)}).raise_for_status()
    first.kill() if how_it_ends == "crash" else first.stop()

    body = start_studio().http.get("/api/studio").json()

    assert body["project"] == project_view(target)
    assert body["open_failure"] is None
    assert body["location"] == "integration"


def test_a_path_given_at_startup_opens_that_project_and_takes_precedence_over_the_record(
    start_studio: StartStudio, home: Path, tmp_path: Path
) -> None:
    recorded_project, given = make_project(tmp_path / "recorded"), make_project(tmp_path / "given")
    write_record(home, recorded(recorded_project))

    studio = start_studio(given)

    body = studio.http.get("/api/studio").json()
    assert body["project"] == project_view(given)
    assert json.loads(record_file(home).read_text())["path"] == str(given.resolve())
    other = start_studio()
    assert other.http.post("/api/projects/open", json={"directory": str(recorded_project)}).status_code == 200


def test_a_relative_startup_path_is_resolved_against_the_working_directory(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "lighthouse")

    studio = start_studio("lighthouse", cwd=tmp_path)

    assert studio.http.get("/api/studio").json()["project"] == project_view(target)


def test_a_startup_path_that_cannot_be_opened_is_reported_and_the_record_is_not_used_instead(
    start_studio: StartStudio, home: Path, tmp_path: Path
) -> None:
    recorded_project = make_project(tmp_path / "recorded")
    write_record(home, recorded(recorded_project))
    missing = tmp_path / "gone"

    studio = start_studio(missing)

    body = studio.http.get("/api/studio").json()
    assert body["project"] is None
    assert body["location"] is None
    assert body["open_failure"]["kind"] == "directory_missing"
    assert str(missing) in body["open_failure"]["message"]
    assert json.loads(record_file(home).read_text())["path"] == str(recorded_project.resolve())

    opened = studio.http.post("/api/projects/open", json={"directory": str(recorded_project)})
    assert opened.status_code == 200
    assert studio.http.get("/api/studio").json()["open_failure"] is None


@pytest.mark.parametrize(
    "content",
    [
        None,
        "not json",
        '{"format": 1, "path": "relative/project"}',
    ],
)
def test_a_missing_or_malformed_record_means_no_project_recorded_and_says_nothing(
    make_client: MakeClient, home: Path, content: str | None
) -> None:
    if content is not None:
        write_record(home, content)

    body = make_client().get("/api/studio").json()

    assert body["project"] is None
    assert body["open_failure"] is None
    assert body["location"] is None


def test_a_record_that_cannot_be_written_does_not_stop_a_project_opening(
    client: TestClient, home: Path, tmp_path: Path
) -> None:
    (home / ".trellis").write_text("a file where the directory should be")
    target = tmp_path / "lighthouse"

    response = client.post("/api/projects", json={"directory": str(target)})

    assert response.status_code == 201
    assert client.get("/api/studio").json()["project"] == project_view(target)
    assert not any(home.rglob("last-project.json"))
