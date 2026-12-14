"""A never-drafted or partly drafted project reopens without loss; an interrupted creation is refused."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import MARKER_FILE, StudioProcess, git, make_project
from test_open_project import snapshot

StartStudio = Callable[..., StudioProcess]


def working_files(root: Path) -> dict[str, tuple[bytes | None, int]]:
    return {path: entry for path, entry in snapshot(root).items() if not path.startswith(".git")}


def init_only(root: Path) -> None:
    root.mkdir()
    git(root, "init", "-b", "main")


def marker_written(root: Path) -> None:
    init_only(root)
    (root / MARKER_FILE).write_text('{"format": 1}\n')


def marker_staged(root: Path) -> None:
    marker_written(root)
    git(root, "add", MARKER_FILE)


def marker_untracked_beside_another_commit(root: Path) -> None:
    init_only(root)
    (root / "notes.txt").write_text("first")
    git(root, "add", "notes.txt")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "something else")
    (root / MARKER_FILE).write_text('{"format": 1}\n')


@pytest.mark.parametrize(
    "interrupted_after",
    [init_only, marker_written, marker_staged, marker_untracked_beside_another_commit],
    ids=lambda step: step.__name__,
)
def test_a_creation_interrupted_before_the_marker_commit_is_refused_as_not_a_trellis_project_and_left_alone(
    client: TestClient, tmp_path: Path, interrupted_after: Callable[[Path], None]
) -> None:
    target = tmp_path / "interrupted"
    interrupted_after(target)
    before = snapshot(target)

    response = client.post("/api/projects/open", json={"directory": str(target)})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["kind"] == "not_a_trellis_project"
    assert str(target) in error["message"]
    assert client.get("/api/studio").json()["project"] is None
    assert snapshot(target) == before


def test_a_created_project_never_drafted_reopens_unchanged_after_the_studio_is_killed(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = tmp_path / "lighthouse"
    first = start_studio()
    first.http.post("/api/projects", json={"directory": str(target)}).raise_for_status()
    first.kill()
    files, head = working_files(target), git(target, "rev-parse", "HEAD")

    second = start_studio(target)

    body = second.http.get("/api/studio").json()
    assert body["project"] == {
        "name": "lighthouse",
        "path": str(target.resolve()),
        "main": {"kind": "empty", "revision_count": 0},
    }
    assert second.http.get("/api/project/conversations/integration").json() == {
        "id": "integration",
        "title": "Integration",
        "revision": 0,
        "entries": [],
    }
    assert working_files(target) == files
    assert git(target, "rev-parse", "HEAD") == head
    assert git(target, "rev-list", "--count", "--all") == "1"
    assert git(target, "status", "--porcelain") == ""


def test_a_partly_drafted_project_reopens_with_every_file_and_staged_change_unchanged(
    client: TestClient, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    (target / "drafts").mkdir()
    (target / "drafts" / "baseline.json").write_text('{"half": "written"')
    (target / "staged.txt").write_text("staged")
    git(target, "add", "staged.txt")
    files, status, head = working_files(target), git(target, "status", "--porcelain"), git(target, "rev-parse", "HEAD")

    response = client.post("/api/projects/open", json={"directory": str(target)})

    assert response.status_code == 200
    assert client.get("/api/project/conversations/integration").json()["entries"] == []
    assert client.get("/api/studio").json()["project"]["main"] == {"kind": "empty", "revision_count": 0}
    assert working_files(target) == files
    assert git(target, "status", "--porcelain") == status
    assert git(target, "rev-parse", "HEAD") == head
