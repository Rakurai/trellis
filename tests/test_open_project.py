"""Opening and creating a project through Optimus's `status`, `schema` and `start`, with real routes and the fake `clo`.
Every refusal is distinct, shows Optimus's own code and message when Optimus gave them, and changes nothing."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from clo_support import FakeClo
from conftest import git, make_project


def open_project(client: TestClient, directory: Path | str) -> Response:
    return client.post("/api/projects/open", json={"directory": str(directory)})


def create_project(client: TestClient, directory: Path, **fields: object) -> Response:
    body = {"directory": str(directory), "name": "Lighthouse", "plugin": "example-image", "initial_artifact": None}
    return client.post("/api/projects", json={**body, **fields})


def test_creating_a_project_sends_optimus_the_start_request_and_opens_what_it_made(
    client: TestClient, fake_clo: FakeClo, tmp_path: Path
) -> None:
    target = tmp_path / "created"

    response = create_project(client, target, plugin="sketch")

    assert response.status_code == 201 and response.json()["path"] == str(target.resolve())
    assert response.json()["name"] == "Lighthouse"
    (call,) = fake_clo.calls("clo", "start")
    assert call["argv"] == ["start", "--request", "-", "--output", "json"]
    request = call["request"]
    assert isinstance(request, dict)
    assert (request["folder"], request["name"], request["plugin"]) == (str(target.resolve()), "Lighthouse", "sketch")
    assert request.get("initial_artifact") is None
    assert client.get("/api/studio").json()["project"]["path"] == str(target.resolve())
    assert [branch["name"] for branch in client.get("/api/project/branches").json()["branches"]] == ["main"]
    assert client.get("/api/project/branches/main/card").json() == {"open": None}


def test_a_starting_artifact_is_passed_to_optimus_as_the_path_the_operator_gave(
    client: TestClient, fake_clo: FakeClo, tmp_path: Path
) -> None:
    artifact = tmp_path / "seed.json"
    artifact.write_text("{}")

    response = create_project(client, tmp_path / "created", initial_artifact=str(artifact))

    assert response.status_code == 201
    (call,) = fake_clo.calls("clo", "start")
    request = call["request"]
    assert isinstance(request, dict) and request["initial_artifact"] == str(artifact)
    branch = client.get("/api/project/branches").json()["branches"][0]
    assert branch["current"] is None and branch["has_initial_artifact"]


def test_the_plugin_choices_are_the_enum_of_the_start_form_with_its_first_entry_as_the_default(
    client: TestClient, fake_clo: FakeClo
) -> None:
    listed = client.get("/api/plugins")

    assert listed.status_code == 200
    assert listed.json() == {"plugins": ["example-image", "sketch"], "default": "example-image"}
    (call,) = fake_clo.calls("clo", "schema")
    assert call["request"] == {"action": "start"}

    fake_clo.script(plugins=["zeta", "alpha"])
    assert client.get("/api/plugins").json() == {"plugins": ["zeta", "alpha"], "default": "zeta"}


def test_a_refused_plugin_list_keeps_optimuss_words_and_a_form_without_plugin_choices_is_not_an_empty_list(
    client: TestClient, fake_clo: FakeClo
) -> None:
    fake_clo.script(schema={"start-form": {"fail": {"code": "BUSY", "message": "Optimus is busy."}}})
    refused = client.get("/api/plugins")
    assert refused.status_code == 422
    assert refused.json()["error"]["message"] == "Optimus is busy."
    assert refused.json()["error"]["optimus"]["code"] == "BUSY"

    unusable = {"action": "start", "fields": {"type": "object", "properties": {}}, "defaults": {}, "limits": {}}
    fake_clo.script(schema={"start-form": {**unusable, "inputs": [], "row_kinds": []}})
    unreadable = client.get("/api/plugins")
    assert unreadable.status_code == 422
    assert "plugin" in unreadable.json()["error"]["message"]


def test_a_refused_start_shows_optimuss_code_and_message_and_opens_nothing(
    client: TestClient, fake_clo: FakeClo, tmp_path: Path
) -> None:
    fake_clo.script(start={"fail": {"code": "INVALID_REQUEST", "message": "The folder is not fit to start."}})

    response = create_project(client, tmp_path / "created")

    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["kind"], error["message"]) == ("start_refused", "The folder is not fit to start.")
    assert error["optimus"]["code"] == "INVALID_REQUEST"
    assert client.get("/api/studio").json()["project"] is None


def test_a_plugin_optimus_does_not_list_is_refused_in_its_words(client: TestClient, tmp_path: Path) -> None:
    response = create_project(client, tmp_path / "created", plugin="not-installed")

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["message"] == "The plugin is not installed."
    assert error["optimus"]["code"] == "INVALID_REQUEST"
    assert client.get("/api/studio").json()["project"] is None


def test_creating_in_a_directory_with_files_is_refused_and_leaves_them(
    client: TestClient, fake_clo: FakeClo, tmp_path: Path
) -> None:
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "notes.txt").write_text("keep me\n")

    response = create_project(client, tmp_path / "taken")

    assert (response.status_code, response.json()["error"]["kind"]) == (409, "directory_not_empty")
    assert (tmp_path / "taken" / "notes.txt").read_text() == "keep me\n"
    assert fake_clo.calls("clo", "start") == []


def refuse_missing(root: Path) -> Path:
    return root / "never-existed"


def refuse_plain_directory(root: Path) -> Path:
    plain = root / "plain"
    plain.mkdir()
    (plain / "notes.txt").write_text("keep me\n")
    return plain


def refuse_repository_without_manifest(root: Path) -> Path:
    repository = root / "unmarked"
    repository.mkdir()
    git(repository, "init", "-b", "main")
    (repository / "README.md").write_text("existing\n")
    return repository


def refuse_directory_inside_a_project(root: Path) -> Path:
    inside = make_project(root / "outer") / "inside"
    inside.mkdir()
    return inside


@pytest.mark.parametrize(
    ("prepare", "status", "kind"),
    [
        (refuse_missing, 404, "directory_missing"),
        (refuse_plain_directory, 422, "not_a_project"),
        (refuse_repository_without_manifest, 422, "not_a_project"),
        (refuse_directory_inside_a_project, 422, "not_a_project"),
    ],
)
def test_a_folder_that_is_not_a_project_is_refused_in_optimuss_words_and_left_unchanged(
    client: TestClient, tmp_path: Path, prepare: Callable[[Path], Path], status: int, kind: str
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    target = prepare(root)
    before = sorted(root.rglob("*"))

    response = open_project(client, target)

    assert response.status_code == status
    error = response.json()["error"]
    assert error["kind"] == kind
    assert str(target) in error["message"]
    if kind == "not_a_project":
        assert error["message"] == f"No Optimus project at {target.resolve()}."
        assert error["optimus"]["code"] == "NOT_A_PROJECT"
    assert sorted(root.rglob("*")) == before
    assert client.get("/api/studio").json()["project"] is None
    assert client.get("/api/project/branches").status_code == 409


def test_any_other_refusal_of_status_shows_optimuss_code_and_message_and_opens_nothing(
    client: TestClient, fake_clo: FakeClo, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    fake_clo.script(status={"fail": {"code": "BUSY", "message": "Another run holds the project."}})

    response = open_project(client, target)

    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["kind"], error["message"]) == ("record_refused", "Another run holds the project.")
    assert error["optimus"]["code"] == "BUSY"
    assert client.get("/api/studio").json()["project"] is None
    assert not (target / ".trellis").exists()


def test_a_status_answer_that_breaks_the_contract_fails_the_open_with_its_cause(
    client: TestClient, fake_clo: FakeClo, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    fake_clo.script(status={"project": str(target), "plugin": "example-image", "branches": []})

    response = open_project(client, target)

    assert response.status_code == 422
    assert response.json()["error"]["kind"] == "record_refused"
    assert "watch" in response.json()["error"]["message"]
    assert client.get("/api/studio").json()["project"] is None
