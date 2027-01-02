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


def test_absent_recent_is_hidden_and_returns_on_refresh(browser: TestClient, base: Path) -> None:
    project = base / "work" / "trial"
    assert browser.post("/api/action", json={"action": "close_project", "project": str(project)}).is_success
    away = project.rename(base / "away")
    assert browser.get("/api/state").json()["recent_projects"] == []
    assert read_recent_projects(base / "home") == [str(project)]
    away.rename(project)
    assert [r["path"] for r in browser.get("/api/state").json()["recent_projects"]] == [str(project)]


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


def test_absent_last_project_is_silent_and_never_opens_a_different_recent(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = base / "other"
    other.mkdir()
    (other / "project.json").write_text('{"name":"Other","adapter":"synthetic"}')
    absent = str(base / "absent")
    write_last_project(base, str(other))
    write_last_project(base, absent)
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": False, "adapters": []}))
    with TestClient(create_app(home=base), base_url="http://127.0.0.1", client=("127.0.0.1", 14567)) as http:
        state = http.get("/api/state").json()
        assert state["project"] is None and absent not in str(state)
        assert [r["path"] for r in state["recent_projects"]] == [str(other)]
        assert read_last_project(base) == absent
        assert http.post("/api/action", json={"action": "open_project", "path": absent}).is_error


def test_create_with_workflow_retries_from_project_copy_and_requires_file_choice(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    import httpx

    from trellis_studio.settings import read_settings

    flows = base / "flows"
    folder = flows / "examples"
    folder.mkdir(parents=True)
    (flows / "outside").symlink_to(base)
    workflow = folder / "Bird.json"
    workflow.write_text('{"nodes":[]}')
    root = base / "work"
    project = root / "bird"
    settings = read_settings({"TRELLIS_PROJECT_ROOT": str(root), "TRELLIS_WORKFLOW_DIR": str(flows)})
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": False, "adapters": []}))
    monkeypatch.setattr(Client, "describe", AsyncMock(return_value={}))
    monkeypatch.setattr(Client, "limits", AsyncMock(return_value={}))

    def create(path: str, *args: object) -> None:
        Path(path).mkdir(parents=True)
        (Path(path) / "project.json").write_text('{"name":"Bird","adapter":"synthetic"}')

    monkeypatch.setattr(Client, "create", AsyncMock(side_effect=create))
    chosen = {"location": "project", "path": "comfy/input/custom.png"}
    inferred = {"location": "project", "path": "comfy/input/example.png"}
    review: dict[str, object] = {"handle": "held", "inputs": {"ref": inferred}, "controls": {}}
    started, release = Event(), Event()
    prepared = iter([review, {**review, "handle": "again"}])

    async def prepare_workflow(*args: object) -> dict[str, object]:
        if not started.is_set():
            started.set()
            assert await asyncio.to_thread(release.wait, 5)
            raise httpx.ConnectError("starting")
        return next(prepared)

    prepare = AsyncMock(side_effect=prepare_workflow)
    monkeypatch.setattr(Client, "prepare", prepare)
    monkeypatch.setattr(Client, "discard", AsyncMock(return_value={}))
    app = create_app(home=base / "prefs", settings=settings)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 14567)) as http:
        assert http.get("/api/state").json()["suggested_directory"] == str(root)
        assert http.get("/api/workflows", params={"path": str(flows / "outside")}).status_code == 422
        (entry,) = http.get("/api/workflows").json()["entries"]
        source = {"path": entry["path"]}
        (file,) = http.get("/api/workflows", params=source).json()["entries"]
        request = {
            "action": "create",
            "adapter": "synthetic",
            "path": str(project),
            "name": "Bird",
            "workflow": {"path": str(workflow), "version": file["version"]},
        }
        raw = b'{"nodes":[{"seed":9007199254740993}]}'
        workflow.write_bytes(raw)
        stale = http.post("/api/action", json=request)
        assert stale.status_code == 422 and stale.json()["errors"][0]["field"] == "workflow.version"
        assert not project.exists()
        (fresh,) = http.get("/api/workflows", params=source).json()["entries"]
        request["workflow"] = {"path": str(workflow), "version": fresh["version"]}
        with ThreadPoolExecutor(max_workers=1) as pool:
            creating = pool.submit(http.post, "/api/action", json=request)
            try:
                assert started.wait(5)
                assert http.get("/api/state").json().get("preparing_workflow")
            finally:
                release.set()
            response = creating.result()
        assert response.is_success, response.text
        workflow.unlink()
        state = http.get("/api/state").json()
        assert not state.get("preparing_workflow")
        draft = state["tabs"][0]["draft"]
        saved = draft["prepare_source"]["path"]
        assert not Path(saved).is_absolute() and (project / saved).read_bytes() == raw
        assert draft["execution"] is None and draft["review"]["unresolved"]
        context = {"project": str(project), "tab": state["active"]}
        retry = {**context, "action": "prepare", "path": saved, "draft_id": draft["draft_id"], "revision": 1}
        assert http.post("/api/action", json=retry).is_success
        draft = http.get("/api/state").json()["tabs"][0]["draft"]
        assert draft["inputs"] == {} and draft["review"]["unresolved"][0]["field"] == "inputs.ref"
        assert http.post("/api/action", json={**context, "action": "submit", "draft": draft}).status_code == 422
        draft["inputs"]["ref"] = chosen
        ack = http.post("/api/action", json={**context, "action": "save", "draft": draft})
        assert http.post("/api/action", json={**retry, "revision": ack.json()["revision"]}).is_success
        assert http.get("/api/state").json()["tabs"][0]["draft"]["inputs"]["ref"] == chosen
        assert all(call.args[1] == {"path": saved} for call in prepare.await_args_list)
