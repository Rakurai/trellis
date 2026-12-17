"""Reference images: an operator-supplied purpose, a stable project-local identity and media outside Git versioning."""

from collections.abc import Callable
from pathlib import Path

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import PNG, attach, references, repository_state, state_root

StartServer = Callable[..., Studio]


def test_an_attached_reference_has_its_purpose_a_stable_identity_and_its_media_outside_git(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    before = repository_state(project)
    agent = FakeAgent()
    studio = start_server(project, agent)

    response = attach(studio.http, "structure", filename="../../pose.png")

    assert response.status_code == 201
    created = response.json()
    assert created["purpose"] == "structure"
    assert created["filename"] == "pose.png"
    assert created["media_type"] == "image/png"
    assert created["size_bytes"] == len(PNG)
    assert references(studio.http) == [created]
    media = studio.http.get(f"/api/project/references/{created['id']}/media")
    assert (media.status_code, media.content, media.headers["content-type"]) == (200, PNG, "image/png")
    assert state_root(project).is_dir() and any(state_root(project).rglob("*"))
    assert repository_state(project) == before
    assert not (tmp_path / "pose.png").exists()
    assert agent.requests == []


def test_a_reference_without_a_purpose_or_an_image_is_refused_and_nothing_is_stored(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)

    blank = attach(studio.http, "   ")
    not_an_image = attach(studio.http, "structure", content=b"just some text", filename="notes.png")

    assert (blank.status_code, blank.json()["error"]["kind"]) == (422, "reference_invalid")
    assert (not_an_image.status_code, not_an_image.json()["error"]["kind"]) == (422, "reference_invalid")
    assert references(studio.http) == []
    assert not any(path.is_file() for path in state_root(project).rglob("*") if "references" in path.parts)



def stored_files(project: Path) -> list[Path]:
    return sorted(path for path in state_root(project).rglob("*") if path.is_file() and "references" in path.parts)


def test_a_reference_sent_without_a_purpose_is_refused_and_nothing_is_stored(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    files = stored_files(project)

    refused = studio.http.post("/api/project/references", files={"file": ("pose.png", PNG)})

    assert refused.status_code == 422
    assert references(studio.http) == []
    assert stored_files(project) == files
