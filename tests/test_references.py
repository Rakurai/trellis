"""Reference images: an operator-supplied purpose and role, a stable project-local identity, media outside Git
versioning (roles: slice #223, R1 to R3)."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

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


def test_a_reference_is_attached_with_the_role_the_operator_chose_beside_its_purpose(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)

    response = attach(studio.http, "warm sunset tones", role="palette")

    assert response.status_code == 201, response.text
    created = response.json()
    assert (created["role"], created["purpose"]) == ("palette", "warm sunset tones")
    assert references(studio.http) == [created]


@pytest.mark.parametrize("role", [None, "", "unassigned", "colour"])
def test_a_reference_without_an_assignable_role_is_refused_in_words_and_nothing_is_stored(
    start_server: StartServer, tmp_path: Path, role: str | None
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    kept = attach(studio.http, "structure", role="structure").json()
    files = stored_files(project)

    refused = attach(studio.http, "warm sunset tones", role=role)

    assert (refused.status_code, refused.json()["error"]["kind"]) == (422, "reference_invalid")
    message = refused.json()["error"]["message"]
    assert isinstance(message, str) and message.endswith(".") and " " in message
    assert references(studio.http) == [kept]
    assert stored_files(project) == files


def test_a_reference_stored_before_roles_existed_reads_as_unassigned_and_its_file_is_not_rewritten(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    created = attach(studio.http, "structure").json()
    (metadata,) = [path for path in stored_files(project) if path.name == "reference.json"]
    stored = json.loads(metadata.read_text())
    stored["reference"].pop("role", None)
    metadata.write_text(json.dumps(stored))
    before = metadata.read_bytes()

    listed = references(studio.http)
    later = attach(studio.http, "warm sunset tones", role="palette")

    assert later.status_code == 201, later.text
    assert listed == [created | {"role": "unassigned"}]
    assert metadata.read_bytes() == before
