"""Reference images: an operator-supplied purpose, a stable project-local identity, media outside Git versioning."""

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


def test_references_get_distinct_identities_even_for_identical_files(start_server: StartServer, tmp_path: Path) -> None:
    studio = start_server(make_project(tmp_path / "project"))

    first = attach(studio.http, "structure").json()
    second = attach(studio.http, "palette").json()

    assert first["id"] != second["id"]
    assert [(r["id"], r["purpose"]) for r in references(studio.http)] == [
        (first["id"], "structure"),
        (second["id"], "palette"),
    ]


def test_a_reference_keeps_its_identity_purpose_and_media_after_the_project_is_reopened(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    first = start_server(project)
    created = attach(first.http, "palette").json()
    first.stop()

    agent = FakeAgent()
    second = start_server(project, agent)

    assert references(second.http) == [created]
    assert second.http.get(f"/api/project/references/{created['id']}/media").content == PNG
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


def test_an_oversized_reference_is_refused_in_words_and_nothing_is_stored(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio = start_server(make_project(tmp_path / "project"))

    response = attach(studio.http, "structure", content=PNG + b"\0" * (20 * 1024 * 1024))

    assert (response.status_code, response.json()["error"]["kind"]) == (413, "reference_too_large")
    assert references(studio.http) == []


def test_an_unknown_reference_is_not_found_and_attaching_needs_an_open_project(
    start_server: StartServer, tmp_path: Path
) -> None:
    open_studio = start_server(make_project(tmp_path / "project"))
    closed_studio = start_server(None)

    missing = open_studio.http.get("/api/project/references/no-such-reference/media")
    closed = attach(closed_studio.http, "structure")

    assert (missing.status_code, missing.json()["error"]["kind"]) == (404, "reference_not_found")
    assert (closed.status_code, closed.json()["error"]["kind"]) == (409, "no_project_open")
