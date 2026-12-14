"""Opening an existing project: real routes and real git; every refusal is distinct and changes nothing."""

import logging
import os
import stat
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from conftest import MARKER_FILE, git, make_project

Populate = Callable[[Path], None]


def snapshot(root: Path) -> dict[str, tuple[bytes | None, int]]:
    """Every entry under root with its bytes (None for directories) and permission bits."""
    entries: dict[str, tuple[bytes | None, int]] = {}
    for path in sorted(root.rglob("*")):
        mode = stat.S_IMODE(path.stat().st_mode)
        entries[str(path.relative_to(root))] = (path.read_bytes() if path.is_file() else None, mode)
    return entries


def open_project(client: TestClient, directory: Path | str) -> Response:
    return client.post("/api/projects/open", json={"directory": str(directory)})


def test_opening_a_project_shows_the_same_workspace_state_as_a_created_one(
    client: TestClient, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "lighthouse")

    response = open_project(client, target)

    expected_project = {
        "name": "lighthouse",
        "path": str(target.resolve()),
        "main": {"kind": "empty", "revision_count": 0},
    }
    assert response.status_code == 200
    assert response.json() == expected_project
    assert client.get("/api/studio").json()["project"] == expected_project
    assert client.get("/api/project/conversations/integration").json() == {
        "id": "integration",
        "title": "Integration",
        "revision": 0,
        "entries": [],
    }


def test_opening_leaves_history_committed_files_and_working_tree_status_unchanged(
    client: TestClient, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    head = git(target, "rev-parse", "HEAD")
    tree = git(target, "ls-tree", "-r", "HEAD")
    refs = git(target, "for-each-ref")

    assert open_project(client, target).status_code == 200

    assert git(target, "rev-parse", "HEAD") == head
    assert git(target, "ls-tree", "-r", "HEAD") == tree
    assert git(target, "for-each-ref") == refs
    assert git(target, "rev-list", "--count", "--all") == "1"
    assert git(target, "status", "--porcelain") == ""
    assert (target / MARKER_FILE).read_text() == '{"format": 1}\n'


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


def refuse_moved(root: Path) -> Path:
    moved = make_project(root / "before")
    moved.rename(root / "after")
    return moved


def refuse_plain_directory(root: Path) -> Path:
    plain = root / "plain"
    plain.mkdir()
    (plain / "notes.txt").write_text("keep me\n")
    return plain


def refuse_repository_without_marker(root: Path) -> Path:
    repository = root / "unmarked"
    repository.mkdir()
    git(repository, "init", "-b", "main")
    (repository / "README.md").write_text("existing\n")
    git(repository, "add", "README.md")
    git(repository, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "existing")
    return repository


def refuse_directory_inside_a_project(root: Path) -> Path:
    project = make_project(root / "outer")
    inside = project / "inside"
    inside.mkdir()
    return inside


def refuse_marker_without_repository(root: Path) -> Path:
    marked = root / "marker-only"
    marked.mkdir()
    (marked / MARKER_FILE).write_text('{"format": 1}\n')
    return marked


@pytest.mark.parametrize(
    ("prepare", "status", "kind"),
    [
        (refuse_missing, 404, "directory_missing"),
        (refuse_moved, 404, "directory_missing"),
        (refuse_plain_directory, 422, "not_a_trellis_project"),
        (refuse_repository_without_marker, 422, "not_a_trellis_project"),
        (refuse_directory_inside_a_project, 422, "not_a_trellis_project"),
        (refuse_marker_without_repository, 422, "not_a_trellis_project"),
    ],
)
def test_a_directory_that_is_not_an_openable_project_is_refused_in_words_and_left_unchanged(
    client: TestClient, tmp_path: Path, prepare: Callable[[Path], Path], status: int, kind: str
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    target = prepare(root)
    before = snapshot(root)

    response = open_project(client, target)

    assert response.status_code == status
    error = response.json()["error"]
    assert error["kind"] == kind
    assert str(target) in error["message"]
    assert snapshot(root) == before
    assert client.get("/api/studio").json()["project"] is None
    assert client.get("/api/project/conversations/integration").status_code == 409


@pytest.mark.parametrize(
    "marker", ["not json", "[1]", '{"format": 2}', "{}"]
)
def test_a_marker_the_studio_cannot_accept_is_reported_as_a_marker_problem_and_nothing_opens(
    client: TestClient, tmp_path: Path, marker: str
) -> None:
    target = make_project(tmp_path / "project")
    (target / MARKER_FILE).write_text(marker)
    git(target, "add", MARKER_FILE)
    git(target, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "change marker")
    before = snapshot(target)

    response = open_project(client, target)

    assert response.status_code == 422
    assert response.json()["error"]["kind"] == "project_marker_invalid"
    assert snapshot(target) == before
    assert client.get("/api/studio").json()["project"] is None


@pytest.fixture
def unreadable(tmp_path: Path) -> Iterator[Path]:
    if os.geteuid() == 0:
        pytest.skip("permission checks do not apply to root")
    target = make_project(tmp_path / "locked-down")
    target.chmod(0)
    yield target
    target.chmod(0o755)


def test_a_directory_the_studio_cannot_read_is_refused_and_its_permissions_are_unchanged(
    client: TestClient, unreadable: Path
) -> None:
    response = open_project(client, unreadable)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["kind"] == "directory_unreadable"
    assert str(unreadable) in error["message"]
    assert stat.S_IMODE(unreadable.stat().st_mode) == 0
    assert client.get("/api/studio").json()["project"] is None


def test_a_path_that_is_a_file_or_is_relative_is_refused_as_an_invalid_directory(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_file = tmp_path / "a-file"
    a_file.write_bytes(b"data")
    monkeypatch.chdir(make_project(tmp_path / "project"))

    for directory in (str(a_file), ".", "relative/path", ""):
        response = open_project(client, directory)
        assert response.status_code == 422
        assert response.json()["error"]["kind"] == "invalid_directory"
    assert a_file.read_bytes() == b"data"
    assert client.get("/api/studio").json()["project"] is None


def test_each_refusal_has_its_own_message_so_the_operator_can_tell_the_causes_apart(
    client: TestClient, tmp_path: Path
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    bad_marker = make_project(root / "bad-marker")
    (bad_marker / MARKER_FILE).write_text("not json")
    git(bad_marker, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-am", "break the marker")
    causes = {
        "missing": refuse_missing(root),
        "plain": refuse_plain_directory(root),
        "marker": bad_marker,
    }
    messages = {
        name: open_project(client, path).json()["error"]["message"].replace(str(path), "<dir>")
        for name, path in causes.items()
    }

    assert len(set(messages.values())) == len(messages)
    assert all(message.strip() for message in messages.values())


def test_after_a_refusal_the_operator_can_open_a_project(client: TestClient, tmp_path: Path) -> None:
    assert open_project(client, tmp_path / "never-existed").status_code == 404
    target = make_project(tmp_path / "project")

    response = open_project(client, target)

    assert response.status_code == 200
    assert response.json()["name"] == "project"


def test_with_a_project_open_a_second_open_is_refused_and_the_first_stays_open(
    client: TestClient, tmp_path: Path
) -> None:
    first = make_project(tmp_path / "first")
    second = make_project(tmp_path / "second")
    assert open_project(client, first).status_code == 200

    response = open_project(client, second)

    assert response.status_code == 409
    assert response.json()["error"]["kind"] == "project_already_open"
    assert client.get("/api/studio").json()["project"]["path"] == str(first.resolve())


def test_creating_with_a_project_opened_is_refused(client: TestClient, tmp_path: Path) -> None:
    first = make_project(tmp_path / "first")
    assert open_project(client, first).status_code == 200

    response = client.post("/api/projects", json={"directory": str(tmp_path / "fresh")})

    assert response.status_code == 409
    assert response.json()["error"]["kind"] == "project_already_open"
    assert not (tmp_path / "fresh").exists()


def test_simultaneous_opens_open_exactly_one_project(client: TestClient, tmp_path: Path) -> None:
    targets = [make_project(tmp_path / "left"), make_project(tmp_path / "right")]

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda target: open_project(client, target), targets))

    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(target for target, response in zip(targets, responses, strict=True) if response.status_code == 200)
    assert client.get("/api/studio").json()["project"]["path"] == str(winner.resolve())


def test_opening_and_refusing_are_logged_with_their_outcome(
    client: TestClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    missing = tmp_path / "never-existed"
    target = make_project(tmp_path / "project")

    open_project(client, missing)
    open_project(client, target)

    studio_records = [record for record in caplog.records if record.name.startswith("trellis_studio")]
    failure = [record for record in studio_records if "directory_missing" in record.getMessage()]
    completion = [record for record in studio_records if str(target.resolve()) in record.getMessage()]
    assert failure and completion
    assert all(record.levelno < logging.ERROR for record in completion)
