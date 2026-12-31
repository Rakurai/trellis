"""Opening and returning: recent projects and folder browsing, with Loam replaced at the client boundary."""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from loam.client import Client

from trellis_studio.app import create_app
from trellis_studio.last_project import read_last_project, read_recent_projects, write_last_project
from trellis_studio.settings import Settings


@pytest.fixture
def base(tmp_path: Path) -> Path:
    """The resolved temporary directory, which is how Studio names every path."""
    return tmp_path.resolve()


@pytest.fixture
def browser(base: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    project = base / "work" / "trial"
    project.mkdir(parents=True)
    (project / "project.json").write_text('{"name":"Trial Project","adapter":"synthetic","defaults":{}}')
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": False, "adapters": []}))
    monkeypatch.setattr(Client, "limits", AsyncMock(return_value={}))
    app = create_app(home=base / "home", project_path=project, settings=Settings(clo=""))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 14567)) as client:
        yield client


def test_recents_list_newest_first_without_duplicates(base: Path) -> None:
    for project in ("/a", "/b", "/a"):
        write_last_project(base, project)

    assert read_recent_projects(base) == ["/a", "/b"]


def test_removing_a_recent_project_leaves_the_project_and_stops_reopening_it(browser: TestClient, base: Path) -> None:
    project = base / "work" / "trial"
    shown = browser.get("/api/state").json()["recent_projects"]
    assert [(r["path"], r["name"], r["available"]) for r in shown] == [(str(project), "Trial Project", True)]

    assert browser.post("/api/action", json={"action": "forget_recent", "path": str(project)}).is_success

    assert browser.get("/api/state").json()["recent_projects"] == []
    assert read_last_project(base / "home") is None
    assert (project / "project.json").is_file()


def test_a_recent_project_that_disappeared_is_reported_unavailable(browser: TestClient, base: Path) -> None:
    project = base / "work" / "trial"
    assert browser.post("/api/action", json={"action": "close_project", "project": str(project)}).is_success
    (project / "project.json").unlink()

    assert [r["available"] for r in browser.get("/api/state").json()["recent_projects"]] == [False]


def test_browsing_lists_visible_folders_and_marks_projects(browser: TestClient, base: Path) -> None:
    work = base / "work"
    (work / ".hidden").mkdir()
    (work / "notes.txt").write_text("not a folder")

    listing = browser.get("/api/directories", params={"path": str(work)}).json()

    assert listing["path"] == str(work)
    assert listing["parent"] == str(base)
    assert listing["entries"] == [{"name": "trial", "path": str(work / "trial"), "project": True}]


def test_browsing_a_missing_folder_is_refused_with_its_name(browser: TestClient, base: Path) -> None:
    refused = browser.get("/api/directories", params={"path": str(base / "absent")})

    assert refused.status_code == 422
    assert "absent" in refused.json()["errors"][0]["message"]
