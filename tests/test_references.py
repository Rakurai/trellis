"""Reference images: an operator-supplied purpose and role, a stable project-local identity, media outside Git
versioning (roles: slice #223, R1 to R3; changing a role: slice #228, R4)."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import PNG, attach, references, repository_state, set_role, state_root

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


def strip_role(project: Path) -> None:
    """Rewrite the one stored record as it was written before roles existed."""
    (metadata,) = [path for path in stored_files(project) if path.name == "reference.json"]
    stored = json.loads(metadata.read_text())
    stored["reference"].pop("role", None)
    metadata.write_text(json.dumps(stored))


def test_the_operator_gives_an_unassigned_reference_a_role_and_its_purpose_name_and_media_are_untouched(
    start_server: StartServer, tmp_path: Path
) -> None:
    """Slice #228, R4: a reference attached before roles existed is given one."""
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    created = attach(studio.http, "the lighthouse outline", filename="outline.png", role="palette").json()
    strip_role(project)
    assert references(studio.http) == [created | {"role": "unassigned"}]

    changed = set_role(studio.http, str(created["id"]), "structure")

    assert changed.status_code == 200, changed.text
    assert changed.json() == created | {"role": "structure"}
    assert references(studio.http) == [created | {"role": "structure"}]
    media = studio.http.get(f"/api/project/references/{created['id']}/media")
    assert (media.status_code, media.content) == (200, PNG)


def test_setting_the_same_role_twice_succeeds_and_leaves_the_stored_record_identical(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    created = attach(studio.http, "warm sunset tones", role="palette").json()
    first = set_role(studio.http, str(created["id"]), "style")
    after_first = {path: path.read_bytes() for path in stored_files(project)}

    second = set_role(studio.http, str(created["id"]), "style")

    assert (first.status_code, second.status_code) == (200, 200), second.text
    assert second.json() == created | {"role": "style"}
    assert {path: path.read_bytes() for path in stored_files(project)} == after_first


@pytest.mark.parametrize("role", [None, "", "unassigned", "colour"])
def test_a_role_change_to_anything_but_an_assignable_role_is_refused_in_words_and_nothing_changes(
    start_server: StartServer, tmp_path: Path, role: str | None
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    created = attach(studio.http, "warm sunset tones", role="palette").json()
    before = {path: path.read_bytes() for path in stored_files(project)}

    refused = set_role(studio.http, str(created["id"]), role)

    assert (refused.status_code, refused.json()["error"]["kind"]) == (422, "reference_invalid")
    message = refused.json()["error"]["message"]
    assert isinstance(message, str) and message.endswith(".") and " " in message
    assert references(studio.http) == [created]
    assert {path: path.read_bytes() for path in stored_files(project)} == before


@pytest.mark.parametrize("reference_id", ["0" * 32, "not-a-reference"])
def test_a_role_change_for_a_reference_that_does_not_exist_is_refused_in_words_and_nothing_changes(
    start_server: StartServer, tmp_path: Path, reference_id: str
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project)
    created = attach(studio.http, "warm sunset tones", role="palette").json()
    before = {path: path.read_bytes() for path in stored_files(project)}

    refused = set_role(studio.http, reference_id, "structure")

    assert (refused.status_code, refused.json()["error"]["kind"]) == (422, "reference_invalid")
    message = refused.json()["error"]["message"]
    assert isinstance(message, str) and message.endswith(".") and " " in message
    assert references(studio.http) == [created]
    assert {path: path.read_bytes() for path in stored_files(project)} == before
    assert sorted(path.name for path in state_root(project).rglob("*") if reference_id in path.parts) == []
