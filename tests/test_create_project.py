"""Creating a project: real routes, real git, no simulated boundaries (nothing here calls an engine or agent)."""

import json
import os
import stat
from collections.abc import Callable, Iterator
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


def test_studio_without_a_project_suggests_a_default_location(client: TestClient, home: Path) -> None:
    body = client.get("/api/studio").json()

    assert body == {
        "project": None,
        "location": None,
        "open_failure": None,
        "suggested_directory": str(home / "trellis-projects" / "my-project"),
    }
    assert not (home / "trellis-projects").exists()


def test_create_in_a_new_nested_directory_opens_a_project_with_empty_main(
    client: TestClient, tmp_path: Path
) -> None:
    target = tmp_path / "parents" / "do" / "not" / "exist" / "lighthouse"

    response = client.post("/api/projects", json={"directory": str(target)})

    expected_project = {
        "name": "lighthouse",
        "path": str(target.resolve()),
        "main": {"kind": "empty", "revision_count": 0},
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


def test_created_repository_shares_no_history_with_the_repository_that_contains_it(
    client: TestClient, tmp_path: Path
) -> None:
    outer = tmp_path / "outer"
    outer.mkdir()
    git(outer, "init", "-b", "main")
    git(outer, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--allow-empty", "-m", "outer")
    outer_head = git(outer, "rev-parse", "HEAD")
    target = outer / "inner-project"

    client.post("/api/projects", json={"directory": str(target)}).raise_for_status()

    assert Path(git(target, "rev-parse", "--show-toplevel")).resolve() == target.resolve()
    inner_commits = set(git(target, "rev-list", "--all").split())
    assert outer_head not in inner_commits
    assert git(outer, "rev-parse", "HEAD") == outer_head
    assert git(outer, "rev-list", "--count", "--all") == "1"


def test_creation_ignores_user_git_configuration_for_signing_and_default_branch(
    client: TestClient, tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = home / "gitconfig"
    config.write_text("[commit]\n\tgpgsign = true\n[init]\n\tdefaultBranch = trunk\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    target = tmp_path / "project"

    response = client.post("/api/projects", json={"directory": str(target)})

    assert response.status_code == 201
    assert git(target, "symbolic-ref", "--short", "HEAD") == "main"
    assert git(target, "rev-list", "--count", "HEAD") == "1"


def test_an_existing_empty_directory_is_accepted(client: TestClient, tmp_path: Path) -> None:
    target = tmp_path / "empty"
    target.mkdir()

    assert client.post("/api/projects", json={"directory": str(target)}).status_code == 201
    assert git(target, "ls-tree", "-r", "--name-only", "HEAD") == MARKER


def populate_files(root: Path) -> None:
    (root / "notes.txt").write_bytes(b"keep me\n")
    (root / "sub").mkdir()
    (root / "sub" / "data.bin").write_bytes(bytes(range(256)))


def populate_hidden_only(root: Path) -> None:
    (root / ".env").write_bytes(b"SECRET=1\n")


def populate_git_repository(root: Path) -> None:
    git(root, "init", "-b", "main")
    (root / "README.md").write_bytes(b"existing\n")
    git(root, "add", "README.md")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "existing")


@pytest.mark.parametrize(
    "populate", [populate_files, populate_hidden_only, populate_git_repository]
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


def test_after_a_refusal_the_operator_can_create_in_a_different_directory(
    client: TestClient, tmp_path: Path
) -> None:
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "notes.txt").write_text("x")
    client.post("/api/projects", json={"directory": str(occupied)})

    response = client.post("/api/projects", json={"directory": str(tmp_path / "fresh")})

    assert response.status_code == 201
    assert response.json()["name"] == "fresh"


def test_a_path_that_is_a_file_is_refused_without_change(client: TestClient, tmp_path: Path) -> None:
    target = tmp_path / "a-file"
    target.write_bytes(b"data")

    response = client.post("/api/projects", json={"directory": str(target)})

    assert response.status_code == 422
    assert response.json()["error"]["kind"] == "invalid_directory"
    assert target.read_bytes() == b"data"
    assert client.get("/api/studio").json()["project"] is None


def test_a_relative_path_is_refused_and_creates_nothing(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    response = client.post("/api/projects", json={"directory": "relative/project"})

    assert response.status_code == 422
    assert response.json()["error"]["kind"] == "invalid_directory"
    assert list(tmp_path.iterdir()) == [tmp_path / "home"]


def test_only_one_project_is_open_and_a_second_creation_changes_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    opened = client.post("/api/projects", json={"directory": str(first)}).json()

    response = client.post("/api/projects", json={"directory": str(second)})

    assert response.status_code == 409
    assert response.json()["error"]["kind"] == "project_already_open"
    assert not second.exists()
    assert client.get("/api/studio").json()["project"] == opened


def test_the_integration_thread_is_unavailable_until_a_project_is_open(client: TestClient) -> None:
    response = client.get("/api/project/conversations/integration")

    assert response.status_code == 409
    assert response.json()["error"]["kind"] == "no_project_open"


def test_user_git_hooks_do_not_block_creation(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    reject = hooks / "pre-commit"
    reject.write_text("#!/bin/sh\nexit 1\n")
    reject.chmod(0o755)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.hooksPath")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", str(hooks))
    target = tmp_path / "project"

    response = client.post("/api/projects", json={"directory": str(target)})

    assert response.status_code == 201
    assert git(target, "rev-list", "--count", "HEAD") == "1"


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


@pytest.fixture
def unreadable_directory(tmp_path: Path) -> Iterator[Path]:
    if os.geteuid() == 0:
        pytest.skip("permission checks do not apply to root")
    target = tmp_path / "locked-down"
    target.mkdir()
    target.chmod(0)
    yield target
    target.chmod(0o755)


def test_an_existing_directory_the_studio_cannot_read_is_refused_in_words_and_left_unchanged(
    client: TestClient, tmp_path: Path, unreadable_directory: Path
) -> None:
    response = client.post("/api/projects", json={"directory": str(unreadable_directory)})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["kind"] == "directory_unreadable"
    assert str(unreadable_directory) in error["message"]
    assert "permissions" in error["message"]
    assert stat.S_IMODE(unreadable_directory.stat().st_mode) == 0
    assert client.get("/api/studio").json()["project"] is None
    unreadable_directory.chmod(0o755)
    assert list(unreadable_directory.iterdir()) == []
    unreadable_directory.chmod(0)

    elsewhere = client.post("/api/projects", json={"directory": str(tmp_path / "fresh")})
    assert elsewhere.status_code == 201
