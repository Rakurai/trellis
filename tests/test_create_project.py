"""Creating a project: real routes, real git, no simulated boundaries (nothing here calls an engine or agent)."""

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import git

MARKER = "trellis-project.json"


def snapshot(root: Path) -> dict[str, bytes | None]:
    """Every entry under root with its bytes (None for directories), for byte-identity checks."""
    entries: dict[str, bytes | None] = {}
    for path in sorted(root.rglob("*")):
        entries[str(path.relative_to(root))] = path.read_bytes() if path.is_file() else None
    return entries


def test_create_in_a_new_nested_directory_opens_a_project_with_empty_main(
    client: TestClient, tmp_path: Path
) -> None:
    target = tmp_path / "parents" / "do" / "not" / "exist" / "lighthouse"

    response = client.post("/api/projects", json={"directory": str(target)})

    expected_project = {
        "name": "lighthouse",
        "path": str(target.resolve()),
        "main": {"kind": "empty", "revision_count": 0},
        "read_only": False,
    }
    assert response.status_code == 201
    assert response.json() == expected_project
    assert client.get("/api/studio").json()["project"] == expected_project
    assert client.get("/api/project/conversations/integration").json() == {
        "id": "integration",
        "title": "Integration",
        "revision": 0,
        "entries": [],
    }


def test_created_repository_is_valid_with_the_marker_as_its_only_committed_file(
    client: TestClient, tmp_path: Path
) -> None:
    target = tmp_path / "project"
    client.post("/api/projects", json={"directory": str(target)}).raise_for_status()

    assert Path(git(target, "rev-parse", "--show-toplevel")).resolve() == target.resolve()
    git(target, "fsck", "--strict")
    assert git(target, "rev-list", "--count", "HEAD") == "1"
    assert git(target, "ls-tree", "-r", "--name-only", "HEAD") == MARKER
    assert json.loads(git(target, "show", f"HEAD:{MARKER}")) == {"format": 1}
    assert git(target, "status", "--porcelain") == ""
    assert git(target, "symbolic-ref", "--short", "HEAD") == "main"


def test_an_existing_empty_directory_is_accepted(client: TestClient, tmp_path: Path) -> None:
    target = tmp_path / "empty"
    target.mkdir()

    assert client.post("/api/projects", json={"directory": str(target)}).status_code == 201
    assert git(target, "ls-tree", "-r", "--name-only", "HEAD") == MARKER


def populate_hidden_only(root: Path) -> None:
    (root / ".env").write_bytes(b"SECRET=1\n")


def populate_git_repository(root: Path) -> None:
    git(root, "init", "-b", "main")
    (root / "README.md").write_bytes(b"existing\n")
    git(root, "add", "README.md")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "existing")


@pytest.mark.parametrize(
    "populate", [populate_hidden_only, populate_git_repository]
)
def test_a_directory_that_already_holds_files_is_refused_and_left_byte_identical(
    client: TestClient, tmp_path: Path, populate: Callable[[Path], None]
) -> None:
    target = tmp_path / "occupied"
    target.mkdir()
    populate(target)
    before = snapshot(target)

    response = client.post("/api/projects", json={"directory": str(target)})

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["kind"] == "directory_not_empty"
    assert str(target) in error["message"]
    assert "already contains files" in error["message"]
    assert "different directory" in error["message"]
    assert snapshot(target) == before
    assert client.get("/api/studio").json()["project"] is None


def test_a_relative_path_is_refused_and_creates_nothing(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    response = client.post("/api/projects", json={"directory": "relative/project"})

    assert response.status_code == 422
    assert response.json()["error"]["kind"] == "invalid_directory"
    assert list(tmp_path.iterdir()) == [tmp_path / "home"]


def test_simultaneous_creations_open_exactly_one_project(client: TestClient, tmp_path: Path) -> None:
    targets = [tmp_path / "left", tmp_path / "right"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda target: client.post("/api/projects", json={"directory": str(target)}), targets)
        )

    assert sorted(response.status_code for response in responses) == [201, 409]
    created = [target for target in targets if target.exists()]
    assert len(created) == 1
    assert client.get("/api/studio").json()["project"]["path"] == str(created[0].resolve())
