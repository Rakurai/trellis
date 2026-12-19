"""Opening and creating a project: real routes, real git and the fake `clo`; every refusal is distinct and changes
nothing."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from clo_support import FakeClo
from conftest import git, make_project
from thread_support import repository_state

Populate = Callable[[Path], None]


def open_project(client: TestClient, directory: Path | str) -> Response:
    return client.post("/api/projects/open", json={"directory": str(directory)})


def test_opening_a_project_shows_it_as_the_open_project_with_no_cards_yet(client: TestClient, tmp_path: Path) -> None:
    target = make_project(tmp_path / "lighthouse")

    response = open_project(client, target)

    expected = {"name": "lighthouse", "path": str(target.resolve())}
    assert response.status_code == 200 and response.json() == expected
    assert client.get("/api/studio").json()["project"] == expected
    branches = client.get("/api/project/branches").json()
    assert [(b["name"], b["main"], b["running"]) for b in branches["branches"]] == [("main", True, False)]
    assert branches["run"] is None
    assert client.get("/api/project/branches/main/cards").json()["cards"] == []


def test_creating_a_project_runs_clo_start_and_leaves_a_setup_commit_that_is_not_a_card(
    client: TestClient, fake_clo: FakeClo, tmp_path: Path
) -> None:
    target = tmp_path / "created"

    response = client.post("/api/projects", json={"directory": str(target)})

    assert response.status_code == 201 and response.json()["name"] == "created"
    (call,) = fake_clo.calls("clo", "start")
    assert call["argv"] == ["start", "--platform", "comfy-opt", "--project", "created", "-o", "json"]
    assert git(target, "log", "--format=%s") == "clo: start"
    assert client.get("/api/project/branches/main/cards").json()["cards"] == []
    assert git(target, "status", "--porcelain") == ""


def test_a_refused_start_is_reported_in_clos_words_and_opens_nothing(
    client: TestClient, fake_clo: FakeClo, tmp_path: Path
) -> None:
    fake_clo.script(start={"fail": {"code": "START_REFUSED", "message": "The directory is not fit to start."}})

    response = client.post("/api/projects", json={"directory": str(tmp_path / "created")})

    assert response.status_code == 422
    assert response.json()["error"] == {"kind": "start_refused", "message": "The directory is not fit to start."}
    assert client.get("/api/studio").json()["project"] is None


def test_creating_in_a_directory_with_files_is_refused_and_leaves_them(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "notes.txt").write_text("keep me\n")

    response = client.post("/api/projects", json={"directory": str(tmp_path / "taken")})

    assert (response.status_code, response.json()["error"]["kind"]) == (409, "directory_not_empty")
    assert (tmp_path / "taken" / "notes.txt").read_text() == "keep me\n"


def test_a_trailing_slash_or_symlinked_path_opens_the_project_at_its_resolved_location(
    client: TestClient, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "real")
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)

    response = open_project(client, f"{link}/")

    assert response.status_code == 200
    assert response.json()["path"] == str(target.resolve())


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
    git(repository, "add", "README.md")
    git(repository, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "existing")
    return repository


def refuse_directory_inside_a_project(root: Path) -> Path:
    inside = make_project(root / "outer") / "inside"
    inside.mkdir()
    return inside


@pytest.mark.parametrize(
    ("prepare", "status", "kind"),
    [
        (refuse_missing, 404, "directory_missing"),
        (refuse_plain_directory, 422, "not_a_trellis_project"),
        (refuse_repository_without_manifest, 422, "not_a_trellis_project"),
        (refuse_directory_inside_a_project, 422, "not_a_trellis_project"),
    ],
)
def test_a_directory_that_is_not_an_openable_project_is_refused_in_words_and_left_unchanged(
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
    assert sorted(root.rglob("*")) == before
    assert client.get("/api/studio").json()["project"] is None
    assert client.get("/api/project/branches").status_code == 409


def test_a_path_that_is_a_file_or_is_relative_is_refused_as_an_invalid_directory(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_file = tmp_path / "a-file"
    a_file.write_bytes(b"data")
    project = make_project(tmp_path / "project")
    monkeypatch.chdir(project)
    before = repository_state(project)

    for directory in (str(a_file), ".", "relative/path", ""):
        response = open_project(client, directory)
        assert response.status_code == 422
        assert response.json()["error"]["kind"] == "invalid_directory"
    assert a_file.read_bytes() == b"data" and repository_state(project) == before
    assert client.get("/api/studio").json()["project"] is None


def test_the_studio_names_the_required_variables_that_are_not_set(
    make_client: Callable[..., TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert make_client().get("/api/studio").json()["missing_settings"] == ["ANTHROPIC_API_KEY"]

    monkeypatch.setenv("ANTHROPIC_API_KEY", "set")
    assert make_client().get("/api/studio").json()["missing_settings"] == []
