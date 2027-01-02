"""Studio HTTP behavior with Loam replaced at the client boundary."""

import json
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from loam.client import Client

from trellis_studio.app import create_app
from trellis_studio.settings import Settings
from trellis_studio.thread import Thread

Json = dict[str, Any]


@pytest.fixture
def browser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    (tmp_path / "project.json").write_text('{"name":"trial","adapter":"synthetic","defaults":{"count":3}}')
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": False, "adapters": []}))
    monkeypatch.setattr(Client, "limits", AsyncMock(return_value={}))
    app = create_app(home=tmp_path, project_path=tmp_path, settings=Settings(clo=""))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 14567)) as client:
        yield client


def test_approval_is_exact_and_survives_a_failed_refresh(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    seed = 9007199254740993
    path = "/5/inputs/seed"
    review = {
        "handle": "h1",
        "controls": {"randomness": [{"path": path, "start": seed, "policy": "fixed"}]},
        "inputs": {},
        "unresolved": [{"field": "controls.randomness.0.policy", "message": "Confirm policy"}],
    }
    monkeypatch.setattr(Client, "prepare", AsyncMock(return_value=review))
    change = AsyncMock(return_value={"id": "c1"})
    monkeypatch.setattr(Client, "change", change)
    initial = browser.get("/api/state").json()
    context = {"project": initial["project"]["path"], "tab": initial["active"]}

    def send(action: str, **args: Any) -> Any:
        return browser.post("/api/action", json={**context, "action": action, **args})

    source = tmp_path / "example.json"
    source.write_text('{"nodes":[]}')
    assert send("prepare", path=str(source)).is_success
    draft = browser.get("/api/state").json()["tabs"][0]["draft"]
    assert draft["execution"] is None
    assert draft["controls"]["randomness"][0]["start"] == seed
    for owner in (draft, draft["review"]):
        owner["controls"]["randomness"][0]["start"] = str(seed)
    assert send("submit", draft=draft).status_code == 422
    draft["confirmed"] = {path: "h1"}
    ack = send("save", draft=draft)
    assert ack.is_success, ack.text
    assert send("submit", draft=draft).status_code == 422
    draft["revision"] = ack.json()["revision"]

    def broken(*args: Any, **kwargs: Any) -> None:
        raise ValueError("private-canary")

    monkeypatch.setattr("trellis_studio.studio.evidence", broken)
    approved = send("submit", draft=draft)
    assert approved.json()["id"] == "c1", approved.text
    assert change.await_args is not None
    assert change.await_args.args[1]["controls"]["randomness"][0]["start"] == seed
    stored_tab = json.loads((tmp_path / ".trellis" / "tabs.json").read_text())["tabs"][0]
    assert (stored_tab["pending"], stored_tab["draft"]) == ("c1", None)
    failure = browser.get("/api/state")
    assert failure.status_code == 500
    assert failure.json()["correlation_id"] in caplog.text
    assert "private-canary" not in failure.text + caplog.text
    assert send("submit", draft=draft).status_code == 422
    change.assert_awaited_once()


def test_stop_does_not_wait_for_projection(browser: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    entered = threading.Event()
    release = threading.Event()

    def busy(*args: Any, **kwargs: Any) -> list[Json]:
        entered.set()
        assert release.wait(5)
        return []

    initial = browser.get("/api/state").json()
    project = initial["project"]["path"]
    monkeypatch.setattr("trellis_studio.studio.evidence", busy)
    stop = AsyncMock()
    monkeypatch.setattr(Client, "stop", stop)
    with ThreadPoolExecutor() as pool:
        loading = pool.submit(browser.get, "/api/state")
        try:
            assert entered.wait(2)
            response = browser.post("/api/action", json={"project": project, "action": "stop", "id": "r2"})
            assert response.is_success
            stop.assert_awaited_once_with(project, "r2")
        finally:
            release.set()
        assert loading.result().is_success


def test_retry_reopens_and_approves_exact_edits(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    project = str(tmp_path.resolve())
    patch = [{"op": "replace", "path": "/seed", "value": 9007199254740993}]
    change_file = tmp_path / "changes" / "c1" / "change.json"
    change_file.parent.mkdir(parents=True)
    change_file.write_text(
        json.dumps(
            {
                "id": "c1",
                "adapter": {"name": "synthetic", "revision": "1"},
                "accepted_at": "2026-01-01T00:00:00Z",
                "started_at": "2026-01-01T00:00:00Z",
                "ended_at": "2026-01-01T00:00:01Z",
                "outcome": "failed",
                "submission": {"kind": "edits", "source": {"edits": patch}},
            }
        )
    )
    state = browser.get("/api/state").json()
    owner = next(item for item in state["tabs"] if item["tip"] == "c1")
    assert browser.post("/api/action", json={"action": "select", "tab": owner["id"], "project": project}).is_success
    retry = {"action": "draft", "kind": "retry", "tab": owner["id"], "change": "c1", "project": project}
    assert browser.post("/api/action", json=retry).is_success
    state = browser.get("/api/state").json()
    tab = next(item for item in state["tabs"] if item["id"] == state["active"])
    draft = tab["draft"]
    assert draft["retry_of"] == "c1"
    change = AsyncMock(return_value={"id": "c2"})
    monkeypatch.setattr(Client, "change", change)
    submit = {"action": "submit", "tab": tab["id"], "draft": draft, "project": project}
    assert browser.post("/api/action", json=submit).json()["id"] == "c2"
    assert change.await_args is not None
    assert change.await_args.args[1]["source"] == {"kind": "edits", "edits": patch}


def test_sample_default_and_dotted_field_refusal(browser: TestClient) -> None:
    state = browser.get("/api/state").json()
    context = {"project": state["project"]["path"], "tab": state["active"]}
    assert browser.post("/api/action", json={**context, "action": "draft", "kind": "instruction"}).is_success
    draft = browser.get("/api/state").json()["tabs"][0]["draft"]
    assert draft["execution"]["count"] == 3
    draft["controls"] = {"randomness": [{"path": "a", "policy": []}]}
    response = browser.post("/api/action", json={**context, "action": "save", "draft": draft})
    assert response.status_code == 422
    assert [item["field"] for item in response.json()["errors"]] == ["controls.randomness.0.policy"]


def test_send_defaults_to_no_attachments(browser: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Client, "equipment", AsyncMock(return_value=[]))
    send = AsyncMock()
    monkeypatch.setattr(Thread, "send", send)
    state = browser.get("/api/state").json()
    payload = {"action": "send", "project": state["project"]["path"], "tab": state["active"], "text": "Hello"}
    assert browser.post("/api/action", json=payload).status_code == 422
    assert browser.post("/api/action", json={**payload, "basis": None}).is_success
    send.assert_awaited_once_with("Hello", [], basis=None, pictures=[], labels={}, equipment=())


def test_send_checks_the_selected_run_and_role(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from project_support import run_with_sample, write

    workflow(tmp_path, "B")
    run_with_sample(tmp_path, "B")
    run = tmp_path / "changes/B/runs/r1/run.json"
    image = "comfy/output/Loam/managed/scope/file.png"
    record = json.loads(run.read_text())
    record["outputs"] = [{"id": "f1", "sample": "s1", "path": image, "media_type": "image/png"}]
    write(run, record)
    monkeypatch.setattr(Client, "equipment", AsyncMock(return_value=[]))
    send = AsyncMock()
    monkeypatch.setattr(Thread, "send", send)
    state = browser.get("/api/state").json()
    payload = dict(action="send", project=state["project"]["path"], tab=state["active"], text="Look", basis="B")
    picture = dict(kind="output", path=image, change="B", run="r1")
    for invalid in (image, {"path": image}, {**picture, "run": "r2"}, {**picture, "kind": "late"}):
        assert browser.post("/api/action", json={**payload, "pictures": [invalid]}).status_code == 422
    assert browser.post("/api/action", json={**payload, "pictures": [picture]}).is_success
    send.assert_awaited_once()
    assert send.await_args
    (selected,) = send.await_args.kwargs["pictures"]
    assert (selected.run, selected.change, selected.kind, selected.path) == ("r1", "B", "output", image)


def test_message_attachment_label_reads_uploaded_bytes_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from base64 import b64decode
    from collections.abc import AsyncIterator

    from trellis_studio.agent.operations import OperationResult
    from trellis_studio.agent.runtime import AgentReply, Completed, ReplyEvent, ReplyRequest

    png = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    results: list[OperationResult] = []
    ready = threading.Event()

    class Agent:
        async def start_reply(self, request: ReplyRequest) -> AgentReply:
            for path in ("a1", "project.json", ".trellis/tabs.json", ".trellis/attachments/../tabs.json"):
                results.append(await request.operations.read_attachment({"path": path}))
            ready.set()
            return self

        async def events(self) -> AsyncIterator[ReplyEvent]:
            yield Completed()

        async def interrupt(self) -> None:
            pass

    (tmp_path / "project.json").write_text('{"name":"trial","adapter":"synthetic"}')
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": False, "adapters": []}))
    monkeypatch.setattr(Client, "limits", AsyncMock(return_value={}))
    monkeypatch.setattr(Client, "equipment", AsyncMock(return_value=[]))
    app = create_app(home=tmp_path, project_path=tmp_path, agent=Agent(), settings=Settings(clo=""))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 14567)) as client:
        state = client.get("/api/state").json()
        uploaded = client.post(
            "/api/upload", data={"project": state["project"]["path"]}, files={"file": ("sky.png", png, "image/png")}
        ).json()
        assert client.post(
            "/api/action",
            json={
                "action": "send",
                "basis": None,
                "project": state["project"]["path"],
                "tab": state["active"],
                "text": "Start from this",
                "attachments": [uploaded["id"]],
            },
        ).is_success
        assert ready.wait(3)
        image = results[0].image
        assert image is not None and image.media_type == "image/png" and image.data == png
        assert all(result.refused for result in results[1:])
        for key in ("path", "id"):
            assert client.get("/api/file", params={"project": str(tmp_path), "path": uploaded[key]}).content == png


def test_repeat_uses_reviewed_overrides_after_a_different_external_run(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from project_support import change, run_with_sample

    change(tmp_path, "c")
    run_with_sample(tmp_path, "c")
    path = tmp_path / "changes/c/change.json"
    record = json.loads(path.read_text())
    first = {"location": "project", "path": "first/photo.png"}
    second = {"location": "project", "path": "second/photo.png"}
    record["submission"].update(inputs={"image": first, "other": first}, execution={"inputs": {"image": second}})
    path.write_text(json.dumps(record))
    external = path.parent / "runs/r1/run.json"
    external.write_text(json.dumps(dict(json.loads(external.read_text()), origin="execute")))
    state = browser.get("/api/state").json()
    row = state["changes"][0]
    assert row["runs"][0]["effective_inputs"] == {"image": first, "other": first}
    assert row["repeat_inputs"] == {"image": second, "other": first}
    execute = AsyncMock(return_value={"id": "r2"})
    monkeypatch.setattr(Client, "execute", execute)
    response = browser.post(
        "/api/action", json=dict(action="execute", project=state["project"]["path"], change="c", count=2)
    )
    assert response.json()["id"] == "r2"
    assert execute.await_args is not None
    assert execute.await_args.args[1]["execution"]["inputs"] == {"image": second}


def test_only_confirmed_interruption_releases_tab_without_replay(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx

    from project_support import change

    change(tmp_path, "c")
    state = browser.get("/api/state").json()
    project = state["project"]["path"]

    def send(action: str, **args: Any) -> Any:
        return browser.post("/api/action", json=dict(action=action, project=project, **args))

    assert send("open", tip="c").is_success
    tab = browser.get("/api/state").json()["active"]
    assert send("draft", tab=tab, kind="instruction", instruction="Sunrise").is_success
    assert send("archive", tab=tab).is_success
    archived = browser.get("/api/state").json()["archived"]
    assert next(item for item in archived if item["id"] == tab)["draft"]["source"]["instruction"] == "Sunrise"
    assert send("restore", tab=tab).is_success
    draft = next(t["draft"] for t in browser.get("/api/state").json()["tabs"] if t["id"] == tab)
    submit = AsyncMock(return_value={"id": "abandoned"})
    monkeypatch.setattr(Client, "change", submit)
    assert send("submit", tab=tab, draft=draft).is_success
    change(tmp_path, "abandoned")
    path = tmp_path / "changes/abandoned/change.json"
    path.write_text(json.dumps(dict(json.loads(path.read_text()), parent="c", outcome=None, ended_at=None)))
    original = path.read_bytes()
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": True, "adapters": []}))
    monkeypatch.setattr(
        Client,
        "activity",
        AsyncMock(
            side_effect=[
                httpx.ConnectError("offline"),
                [{"id": "abandoned", "state": "active", "kind": "change"}],
                [],
                [],
            ]
        ),
    )
    for expected in ("abandoned", "abandoned", None):
        state = browser.get("/api/state").json()
        assert next(t["pending"] for t in state["tabs"] if t["id"] == tab) == expected
    assert next(c for c in state["changes"] if c["id"] == "abandoned")["interrupted"]
    assert send("draft", tab=tab, kind="instruction").is_success
    assert next(t["draft"]["parent"] for t in browser.get("/api/state").json()["tabs"] if t["id"] == tab) == "c"
    assert path.read_bytes() == original
    submit.assert_awaited_once()


def test_switching_while_reading_an_upload_stores_no_bytes_in_either_project(
    browser: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    from starlette.datastructures import UploadFile

    source = browser.get("/api/state").json()["project"]["path"]
    destination = tmp_path / "another"
    destination.mkdir()
    (destination / "project.json").write_text('{"name":"another","adapter":"synthetic"}')
    reading, resume = threading.Event(), threading.Event()
    original = UploadFile.read

    async def paused(file: UploadFile, size: int = -1) -> bytes:
        reading.set()
        assert await asyncio.to_thread(resume.wait, 5)
        return await original(file, size)

    monkeypatch.setattr(UploadFile, "read", paused)
    files = {"file": ("input.png", b"\x00\xff\x01", "image/png")}
    with ThreadPoolExecutor() as pool:
        uploading = pool.submit(browser.post, "/api/upload", files=files, data={"project": source})
        try:
            assert reading.wait(3)
            assert browser.post("/api/action", json={"action": "open_project", "path": str(destination)}).is_success
        finally:
            resume.set()
        assert uploading.result().status_code == 422
    assert browser.post("/api/upload", files=files, data={"project": source}).status_code == 422
    assert browser.post("/api/upload", files=files).status_code == 422
    for root in (tmp_path, destination):
        assert not list((root / ".trellis" / "attachments").glob("*/*"))
        assert not list((root / "comfy/input").glob("*"))


def test_defaults_keep_unrelated_keys_and_existing_draft_under_the_service_ceiling(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "project.json"
    path.write_text(json.dumps({"name": "trial", "adapter": "synthetic", "defaults": {"samples": 4, "other": 7}}))
    monkeypatch.setattr(Client, "limits", AsyncMock(return_value={"ceilings": {"seconds": 30}}))
    update = AsyncMock()
    monkeypatch.setattr(Client, "update", update)
    initial = browser.get("/api/state").json()
    context = {"project": initial["project"]["path"]}
    assert browser.post(
        "/api/action", json={**context, "tab": initial["active"], "action": "draft", "kind": "instruction"}
    ).is_success
    draft = browser.get("/api/state").json()["tabs"][0]["draft"]
    assert draft["execution"]["count"] == 4 and draft["limits"] == {}
    request = {**context, "action": "project_defaults", "count": 3}
    assert browser.post("/api/action", json={**request, "seconds": 31}).status_code == 422
    update.assert_not_called()
    assert browser.post("/api/action", json={**request, "seconds": 15}).is_success
    update.assert_awaited_once_with(
        context["project"], defaults={"samples": 3, "other": 7, "trellis_request_seconds": 15}
    )
    assert browser.get("/api/state").json()["tabs"][0]["draft"] == draft


def test_search_decisions_wait_for_a_terminal_report(browser: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from trellis_studio.searches import Searches

    monkeypatch.setattr(Searches, "act", AsyncMock(return_value="search"))
    initial = browser.get("/api/state").json()
    context = {"project": initial["project"]["path"], "tab": initial["active"]}
    mandate = {"goal": "kite", "scope": "colour", "max_tries": 1, "start": None}
    assert browser.post("/api/action", json={**context, "action": "explore", "mandate": mandate}).is_success
    for decision in ({"action": "adopt", "change": "C"}, {"action": "dismiss"}):
        refused = browser.post("/api/action", json={**context, **decision, "id": "search"})
        assert refused.status_code == 422 and "finish" in refused.text
    assert browser.post("/api/action", json={**context, "action": "draft", "kind": "instruction"}).status_code == 422


@pytest.mark.parametrize(
    "attempt", [{"picture": "comfy/output/raw.mp4"}, {"picture": "p1", "replaces": ""}, {"from_input": "  "}]
)
def test_withdrawing_a_failed_assignment_after_reopen_preserves_undo_and_never_submits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, attempt: dict[str, str]
) -> None:
    from collections.abc import AsyncIterator

    from trellis_studio.agent.runtime import AgentReply, Completed, ReplyEvent, ReplyRequest

    class Agent:
        async def start_reply(self, request: ReplyRequest) -> AgentReply:
            from mcp.client.client import Client as ToolClient

            from trellis_studio.agent.tools import tool_server

            async with ToolClient(tool_server(request.operations)["instance"]) as tools:
                result = await tools.call_tool("use_input", {"name": "film", **attempt})
                assert result.is_error
            await request.operations.edit("draft_samples", {"count": 4})
            return self

        async def events(self) -> AsyncIterator[ReplyEvent]:
            yield Completed()

        async def interrupt(self) -> None:
            pass

    (tmp_path / "project.json").write_text('{"name":"trial","adapter":"synthetic"}')
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": False, "adapters": []}))
    monkeypatch.setattr(Client, "limits", AsyncMock(return_value={}))
    monkeypatch.setattr(Client, "equipment", AsyncMock(return_value=[]))
    submit = AsyncMock()
    monkeypatch.setattr(Client, "change", submit)
    app = create_app(home=tmp_path, project_path=tmp_path, agent=Agent(), settings=Settings(clo=""))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 14567)) as client:
        state = client.get("/api/state").json()
        context = {"project": state["project"]["path"], "tab": state["active"]}
        payload = {**context, "action": "send", "text": "Use the film and try four samples", "basis": None}
        assert not client.post("/api/action", json={**payload, "pictures": ["project.json"]}).is_success
        assert client.post("/api/action", json=payload).is_success
        deadline = time.monotonic() + 3
        while (tab := client.get("/api/state").json()["tabs"][0])["replying"]:
            assert time.monotonic() < deadline, "Agent did not finish"
        tab = reopen(client, context["project"])["tabs"][0]
        draft = tab["draft"]
        assert tab["failed_inputs"] == ["film"] and draft["inputs"] == {}
        dismiss = {
            **context,
            "action": "input_notice",
            "failed": False,
            "override": False,
            "name": "film",
            "draft_id": draft["draft_id"],
            "revision": draft["revision"],
        }
        assert client.post("/api/action", json={**dismiss, "revision": 0}).status_code == 422
        assert client.post("/api/action", json=dismiss).is_success
        restored = reopen(client, context["project"])["tabs"][0]
        assert not restored["failed_inputs"] and restored["draft"] == draft and restored["undo"] == tab["undo"]
        undo = tab["undo"]
        assert undo["reply_id"] == tab["thread"]["entries"][-1]["id"]
        assert tab["draft"]["execution"]["count"] == 4
        assert client.post(
            "/api/action",
            json={**context, "action": "undo_edit", "draft_id": undo["draft_id"], "revision": undo["revision"]},
        ).is_success
        restored = client.get("/api/state").json()["tabs"][0]
        assert restored["draft"] is None and restored["undo"] is None
        assert restored["thread"]["entries"][-1]["edit_summary"] == undo["summary"]
        submit.assert_not_called()


def workflow(root: Path, identifier: str, parent: str | None = None) -> None:
    from project_support import change, write

    change(root, identifier)
    directory = root / "changes" / identifier
    record = directory / "change.json"
    data = json.loads(record.read_text())
    data.update(parent=parent, artifact=f"changes/{identifier}/workflow.json")
    data["submission"]["inputs"] = {"image": {"location": "external", "path": f"/{identifier}/photo.png"}}
    write(record, data)
    write(directory / "workflow.json", {})


def reopen(browser: TestClient, project: str) -> Json:
    assert browser.post("/api/action", json={"action": "close_project", "project": project}).is_success
    result = browser.post("/api/action", json={"action": "open_project", "path": project})
    assert result.is_success, result.text
    cold: Json = browser.get("/api/state").json()
    return cold


def test_publish_an_earlier_preview_after_a_different_save(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "project.json").write_text(
        '{"name":"trial","adapter":"synthetic","settings":{"workflows_dir":"wf","output_dir":"out"}}'
    )
    workflow(tmp_path, "c1")
    initial = browser.get("/api/state").json()
    project = initial["project"]["path"]
    tab = initial["active"]

    def send(action: str, **args: Any) -> Any:
        return browser.post("/api/action", json={"action": action, "project": project, "tab": tab, **args})

    def editable(root: str, change: str, destination: str) -> Json:
        Path(destination).write_text(change)
        return {}

    monkeypatch.setattr(Client, "editable_copy", AsyncMock(side_effect=editable))
    result = send("workspace", change="c1")
    assert result.is_success, (initial["changes"], initial["errors"], result.text)
    state = browser.get("/api/state").json()
    (item,) = state["workspaces"]
    assert state["active"] == item["tab"] == tab
    preview = tmp_path / "out" / "Trellis" / item["id"] / "earlier.png"
    preview.parent.mkdir(parents=True)
    preview.write_bytes(b"preview")
    canvas = Path(item["path"])
    canvas.write_text("another save")
    review = {
        "handle": "captured",
        "inputs": {"image": {"location": "external", "path": "/bound/photo.png"}},
        "controls": {},
    }
    prepare = AsyncMock(return_value=review)
    monkeypatch.setattr(Client, "prepare", prepare)
    source = {"path": str(preview.relative_to(tmp_path)), "workspace": item["id"]}
    response = send("prepare", **source)
    assert response.is_success, response.text
    prepare.assert_awaited_once_with(project, {"path": source["path"]}, "c1")
    draft = browser.get("/api/state").json()["tabs"][0]["draft"]
    prepare.return_value = {"handle": None, "unresolved": [{"field": "source.path", "message": "No prompt metadata"}]}
    refused = send("prepare", path=source["path"], draft_id=draft["draft_id"], revision=draft["revision"])
    assert refused.status_code == 422 and "previous review is retained" in refused.text
    assert browser.get("/api/state").json()["tabs"][0]["draft"] == draft
    canvas.write_text("later divergence")
    approve = AsyncMock(return_value={"id": "c2"})
    monkeypatch.setattr(Client, "change", approve)
    accepted = send("submit", draft=draft)
    assert accepted.is_success, accepted.text
    assert approve.await_args
    request = approve.await_args.args[1]
    assert request["parent"] == "c1" and request["source"] == {"kind": "candidate", "handle": "captured"}
    assert request["execution"]["scoring"] == "original" and request["inputs"] == review["inputs"]
    workflow(tmp_path, "c2", "c1")
    cold = reopen(browser, project)
    (retired,) = cold["workspaces"]
    assert retired["published"] == "c2" and retired["previews"] == [source["path"]]
    assert cold["active"] == tab and cold["tabs"][0]["tip"] == "c2"
    assert browser.get("/api/file", params={"project": project, "path": str(canvas)}).content == b"later divergence"
    assert send("prepare", **source).status_code == 422
    assert send("workspace", change="c2").is_success
    fresh, prior = browser.get("/api/state").json()["workspaces"]
    assert prior == retired and fresh["tab"] == tab and Path(fresh["path"]).read_text() == "c2"


@pytest.mark.parametrize(("decision", "basis"), [("adopt", "D"), ("dismiss", "B")])
def test_exploration_preserves_the_decided_basis_and_single_followup_offline(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, decision: str, basis: str
) -> None:
    from project_support import AT, run_with_sample, write
    from trellis_studio.searches import Searches

    workflow(tmp_path, "B")
    state = browser.get("/api/state").json()
    project = state["project"]["path"]
    tab = state["active"]

    def send(action: str, **args: Any) -> None:
        result = browser.post("/api/action", json={"project": project, "tab": tab, "action": action, **args})
        assert result.is_success, result.text

    mandate = {"start": "B", "goal": "Kite", "scope": "Sky", "max_tries": 4, "rubric": state["changes"][0]["rubric"]}
    monkeypatch.setattr(Searches, "act", AsyncMock(return_value="search"))
    send("explore", mandate=mandate)
    for parent, child in zip("BCD", "CDE", strict=True):
        workflow(tmp_path, child, parent)
    # The middle try has a retained input and a result in the shared tree.
    record = tmp_path / "changes/D/change.json"
    candidate = json.loads(record.read_text())
    source_path = "comfy/input/photo.png"
    image = "comfy/output/Loam/managed/scope/8_00001_.png"
    for path in (source_path, image):
        (tmp_path / path).parent.mkdir(parents=True)
        (tmp_path / path).write_bytes(path.encode())
    candidate["submission"]["inputs"] = {"image": {"location": "project", "path": source_path}}
    write(record, candidate)
    run_with_sample(tmp_path, "D")
    run = tmp_path / "changes/D/runs/r1/run.json"
    result = json.loads(run.read_text())
    result["outputs"] = [{"id": "f1", "sample": "s1", "path": image, "media_type": "image/png"}]
    write(run, result)

    # Close the original before relocating the project so an old absolute path cannot work.
    assert browser.post("/api/action", json={"action": "close_project", "project": project}).is_success
    moved = tmp_path / "moved"
    moved.mkdir()
    for folder in ("changes", "comfy", ".trellis", "project.json"):
        (tmp_path / folder).rename(moved / folder)
    project = str(moved)
    assert browser.post("/api/action", json={"action": "open_project", "path": project}).is_success
    attempts = [{"number": n, "started_at": AT, "change": c} for n, c in enumerate("CDE", 1)]
    attempts.append(
        {
            "number": 4,
            "started_at": AT,
            "outcome": "refused",
            "diagnostics": [{"field": "inputs", "message": "missing"}],
        }
    )
    report = {"id": "search", "accepted_at": AT, "ended_at": AT, "mandate": mandate, "tries": attempts}
    with monkeypatch.context() as patch:
        patch.setattr(
            Searches, "poll", lambda _: dict(description=None, list=[], activity=[], records=[report], dismissed=[])
        )
        assert (
            browser.get("/api/state").json()["optimus"]["records"][0]["tries"][-1]["diagnostics"][0]["field"]
            == "inputs"
        )
        send(decision, id="search", **({"change": "D"} if decision == "adopt" else {}))
    send("draft", kind="instruction")
    draft = browser.get("/api/state").json()["tabs"][0]["draft"]
    assert draft["parent"] == basis
    if decision == "adopt":
        assert draft["inputs"] == {"image": {"location": "project", "path": source_path}}
        for path in (source_path, image):
            assert browser.get("/api/file", params={"path": path, "project": project}).content == path.encode()
    else:
        assert draft["inputs"]["image"]["path"] == "/B/photo.png"
    draft["source"]["instruction"] = "Follow up"
    send("save", draft=draft)
    draft["revision"] += 1
    monkeypatch.setattr(Client, "change", AsyncMock(return_value={"id": "F"}))
    send("submit", draft=draft)
    workflow(moved, "F", basis)
    browser.get("/api/state").raise_for_status()
    send("open", tip=basis, **{"from": tab})
    cold = reopen(browser, project)
    assert cold["optimus"] is None
    original, split = cold["tabs"]
    assert original["id"] == tab and original["tip"] == "F"
    assert split["tip"] == basis and not split["entries"]
    _, group, followup = original["entries"]
    assert group["follow_up"] == followup["change"] == "F"


def test_switching_during_readiness_rejects_the_other_branches_conversation(
    browser: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from trellis_studio.comfyui import ComfyUI

    state = browser.get("/api/state").json()
    project = state["project"]["path"]
    first = state["active"]
    assert browser.post("/api/action", json={"project": project, "action": "open", "tip": None}).is_success
    entered, release = threading.Event(), threading.Event()

    async def readiness(self: ComfyUI) -> None:
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)

    monkeypatch.setattr(ComfyUI, "view", readiness)
    with ThreadPoolExecutor() as pool:
        loading = pool.submit(browser.get, "/api/state")
        try:
            assert entered.wait(2)
            assert browser.post("/api/action", json={"project": project, "action": "select", "tab": first}).is_success
        finally:
            release.set()
        stale = loading.result()
        assert stale.status_code == 422 and "changed during refresh" in stale.text
    refreshed = browser.get("/api/state").json()
    assert refreshed["active"] == first
    assert [t["id"] for t in refreshed["tabs"] if t.get("thread")] == [first]


@pytest.mark.parametrize("operation", ["ordinary", "manual", "explore", "execute", "split", "retry"])
def test_approval_rechecks_inherited_evaluations_after_the_displayed_snapshot(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    from project_support import ADAPTER, AT, QUESTION, write
    from trellis_studio.searches import Searches

    workflow(tmp_path, "c1")
    if operation == "retry":
        workflow(tmp_path, "failed", "c1")
        file = tmp_path / "changes" / "failed" / "change.json"
        record = json.loads(file.read_text())
        record.update(outcome="failed", submission={"kind": "instruction", "source": {"instruction": "try again"}})
        write(file, record)
    state = browser.get("/api/state").json()
    project = state["project"]["path"]
    tab = state["active"]
    service = AsyncMock(return_value={"id": "next"})
    monkeypatch.setattr(Client, "execute", service)
    monkeypatch.setattr(Client, "change", service)
    search = AsyncMock(return_value="new")
    monkeypatch.setattr(Searches, "act", search)

    def send(action: str, **args: Any) -> Any:
        return browser.post("/api/action", json={"action": action, "project": project, "tab": tab, **args})

    if operation == "split":
        assert send("open", tip="c1", **{"from": tab}).is_success
        tab = browser.get("/api/state").json()["active"]
    if operation == "manual":
        canvas = tmp_path / "wf" / "Trellis" / "w.json"
        write(canvas, {})
        write(tmp_path / "project.json", dict(name="trial", adapter="synthetic", settings={"workflows_dir": "wf"}))
        write(tmp_path / ".trellis" / "workspaces.json", {"workspaces": [dict(id="w", parent="c1", tab=tab)]})
        browser.get("/api/state").raise_for_status()
        monkeypatch.setattr(Client, "prepare", AsyncMock(return_value={"handle": "held", "controls": {}, "inputs": {}}))
        assert send("prepare", workspace="w", path=str(canvas)).is_success
    elif operation not in ("explore", "execute"):
        assert send("draft", kind="retry" if operation == "retry" else "instruction").is_success
    draft = next(t for t in browser.get("/api/state").json()["tabs"] if t["id"] == tab)["draft"]
    if draft and operation != "retry":
        draft["context"] = "keep these edits"
        saved = send("save", draft=draft)
        assert saved.is_success
        draft["revision"] = saved.json()["revision"]

    # An accepted observation lands before Studio's next refresh.
    write(
        tmp_path / "observations" / "o9.json",
        dict(
            id="o9",
            adapter=ADAPTER,
            accepted_at=AT,
            started_at=AT,
            ended_at=AT,
            outcome="completed",
            subjects=[],
            rubric={"questions": [{**QUESTION, "id": "q2", "text": "Height"}]},
        ),
    )
    write(tmp_path / ".trellis" / "evaluations.json", {"changes": {"c1": {"observations": ["o9"]}}})
    if operation == "explore":
        result = send(
            "explore",
            mandate={
                "start": "c1",
                "goal": "bright",
                "scope": "colour",
                "max_tries": 1,
                "rubric": state["changes"][0]["rubric"],
            },
        )
    elif operation == "execute":
        result = send("execute", change="c1", count=1)
    else:
        result = send("submit", draft=draft)
    if operation in ("retry", "split"):
        assert result.is_success, result.text
        assert service.await_args and [q["id"] for q in service.await_args.args[1]["rubric"]["questions"]] == ["q1"]
    else:
        assert result.status_code == 422 and "criteria changed" in result.text, result.text
        service.assert_not_awaited()
        search.assert_not_awaited()
        if draft:
            assert browser.get("/api/state").json()["tabs"][0]["draft"] == draft


@pytest.mark.parametrize("outcome", ["refused", "interrupted", "settled", "interrupted_leaf"])
def test_discard_recovers_rendering_and_preserves_leaf_only_evaluation(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    from loam.client import Refused

    from project_support import ADAPTER, AT, QUESTION, write

    workflow(tmp_path, "c1")
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": True, "adapters": []}))
    activity = AsyncMock(return_value=[])
    monkeypatch.setattr(Client, "activity", activity)
    execute = AsyncMock(return_value={"id": "r1"})
    monkeypatch.setattr(Client, "execute", execute)
    state = browser.get("/api/state").json()
    context = {"project": state["project"]["path"], "tab": state["active"], "change": "c1"}

    def send(action: str, **args: Any) -> Any:
        return browser.post("/api/action", json={**context, "action": action, **args})

    def current() -> Json:
        changes = browser.get("/api/state").json()["changes"]
        return next(c for c in changes if c["id"] == "c1")

    full = state["changes"][0]["evaluation"]["effective"]
    full["questions"].append({**QUESTION, "id": "q2", "text": "Height"})
    request = {"count": 1, "rubric": full, "subjects": []}
    execute.side_effect = Refused([{"field": "execution", "message": "Refused."}])
    assert send("add_evaluations", **request).status_code == 422
    stale = current()["evaluation"]["pending"]["request_id"]
    if outcome == "refused":
        assert send("add_evaluations", **request).status_code == 422
    else:
        execute.side_effect = None
        assert send("add_evaluations", **request).is_success
        write(
            tmp_path / "changes" / "c1" / "runs" / "r1" / "run.json",
            dict(id="r1", adapter=ADAPTER, accepted_at=AT, started_at=AT, origin="execute", change="c1", requested=1),
        )
    if outcome != "interrupted_leaf":
        workflow(tmp_path, "c2", "c1")
    response = current()
    pending = response["evaluation"]["pending"]
    target = {"request_id": pending["request_id"], "run": pending.get("run")}
    assert send("discard_evaluations", request_id=stale, run=None).status_code == 422
    if outcome != "refused":
        assert response["runs"][0]["interrupted"]
        activity.return_value = [dict(id="r1", kind="run", state="active")]
        assert send("discard_evaluations", **target).status_code == 422
        activity.return_value = []
    if outcome == "settled":
        write(
            tmp_path / "observations" / "o1.json",
            dict(id="o1", adapter=ADAPTER, accepted_at=AT, source_run="r1", rubric=full, subjects=[]),
        )
        assert send("discard_evaluations", **target).status_code == 422
        assert current()["evaluation"]["observations"] == ["o1"]
        return
    assert send("discard_evaluations", **target).is_success
    reopen(browser, context["project"])
    after = current()["evaluation"]
    assert not after["pending"]
    if outcome != "interrupted_leaf":
        assert "c2 continues" in after["blocked"]
        assert send("add_evaluations", **request).status_code == 422
    execute.side_effect = None
    execute.return_value = {"id": "r2"}
    assert send("execute", count=1).json()["id"] == "r2"
    assert execute.await_args and execute.await_args.args[1]["execution"]["scoring"] == "original"

    if outcome == "interrupted_leaf":
        write(
            tmp_path / "changes" / "c1" / "runs" / "r2" / "run.json",
            dict(
                id="r2",
                adapter=ADAPTER,
                accepted_at=AT,
                started_at=AT,
                ended_at=AT,
                outcome="completed",
                origin="execute",
                change="c1",
                requested=1,
                samples=[dict(id="s2", number=1, outcome="completed")],
            ),
        )
        observe = AsyncMock(return_value={"id": "o2"})
        monkeypatch.setattr(Client, "observe", observe)
        ready = current()["evaluation"]
        assert not ready["blocked"] and ready["subjects"] == [
            {"kind": "run", "id": "r2"},
            {"kind": "sample", "id": "s2"},
        ]
        addition = {"rubric": full, "subjects": ready["subjects"]}
        activity.return_value = [dict(id="r1", kind="run", state="active")]
        assert current()["evaluation"]["blocked"]
        assert send("add_evaluations", **addition).status_code == 422
        activity.side_effect = Refused([{"field": "activity", "message": "No activity available."}])
        assert current()["evaluation"]["blocked"]
        assert send("add_evaluations", **addition).status_code == 422
        observe.assert_not_awaited()
        activity.side_effect = None
        activity.return_value = []
        assert not current()["evaluation"]["blocked"]
        assert send("add_evaluations", **addition).json()["id"] == "o2"
        assert observe.await_args and observe.await_args.args[1]["subjects"] == [{"kind": "sample", "id": "s2"}]


def test_initial_upload_can_be_reused_without_a_render_override(browser: TestClient) -> None:
    state = browser.get("/api/state").json()
    project = {"project": state["project"]["path"]}
    uploaded = browser.post("/api/upload", data=project, files={"file": ("sky.png", b"photo")}).json()
    assert browser.get("/api/uploads", params=project).json() == [uploaded]
    assert browser.get("/api/uploads", params={"project": "/elsewhere"}).status_code == 422
    assert uploaded["path"] == "comfy/input/sky.png"
    inputs = {"sky": {"location": "project", "path": uploaded["path"]}}
    request = dict(project, action="draft", tab=state["active"], kind="instruction", inputs=inputs)
    assert browser.post("/api/action", json=request).is_success
    draft = browser.get("/api/state").json()["tabs"][0]["draft"]
    assert draft["inputs"] == inputs
    assert not draft["execution"].get("inputs")


def test_inputs_are_published_once_and_shared_with_the_native_picker(browser: TestClient, tmp_path: Path) -> None:
    project = {"project": str(tmp_path)}
    inputs = tmp_path / "comfy/input"
    inputs.mkdir(parents=True)
    (inputs / "sky.png").write_bytes(b"native")
    (inputs / "escape.png").symlink_to(tmp_path / "project.json")
    upload = browser.post("/api/upload", data=project, files={"file": ("sky.png", b"trellis")}).json()
    assert (inputs / "sky.png").read_bytes() == b"native"
    assert (tmp_path / upload["path"]).read_bytes() == b"trellis"
    assert not (tmp_path / ".trellis/attachments").exists()
    available = browser.get("/api/uploads", params=project).json()
    assert {file["path"] for file in available} == {"comfy/input/sky.png", upload["path"]}
    assert browser.get("/api/file", params={**project, "path": "comfy/input/sky.png"}).content == b"native"
    assert browser.get("/api/file", params={"path": upload["path"]}).status_code == 422
    assert browser.get("/api/file", params={"project": "/other", "path": upload["path"]}).status_code == 422
    assert not browser.get("/api/file", params={**project, "path": "comfy/input/escape.png"}).is_success


def test_import_legacy_images_explicitly_and_keep_non_images_private(browser: TestClient, tmp_path: Path) -> None:
    project = {"project": str(tmp_path)}
    legacy = tmp_path / ".trellis/attachments/abc/legacy.jpg"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"old")
    assert browser.get("/api/file", params={**project, "path": "abc"}).content == b"old"
    imported = browser.post("/api/import-input", params={**project, "path": str(legacy.relative_to(tmp_path))})
    assert imported.json()["path"] == "comfy/input/legacy.jpg"
    assert (tmp_path / imported.json()["path"]).read_bytes() == legacy.read_bytes()
    assert not browser.post("/api/import-input", params={**project, "path": imported.json()["path"]}).is_success
    document = browser.post("/api/upload", data=project, files={"file": ("flow.json", b"{}")}).json()
    assert document["path"].startswith(".trellis/attachments/")
    assert not browser.post("/api/import-input", params={**project, "path": document["path"]}).is_success
    assert {file.name for file in (tmp_path / "comfy/input").iterdir()} == {"legacy.jpg"}


def test_png_signature_survives_unrecognized_suffix(browser: TestClient, tmp_path: Path) -> None:
    project = {"project": str(tmp_path)}
    content = b"\x89PNG\r\n\x1a\nimage"
    photo = browser.post("/api/upload", data=project, files={"file": ("photo.bin", content)}).json()
    assert photo["name"] == "photo.bin" and photo["path"].endswith(".png")
    assert browser.get("/api/file", params={**project, "path": photo["id"]}).content == content


def test_authorized_movie_range_download_and_poster(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from loam.adapter import MediaFacts, MediaFrame

    from trellis_studio.media import Media

    async def inspect(self: Media, path: Path) -> MediaFacts:
        return MediaFacts("video", "video/mp4", duration_seconds=2.0, has_audio=False)

    async def frame(self: Media, path: Path, time_seconds: float) -> MediaFrame:
        return MediaFrame(b"poster", "image/jpeg", 0, 0, "1/12")

    monkeypatch.setattr(Media, "inspect", inspect)
    monkeypatch.setattr(Media, "frame", frame)
    target = tmp_path / "comfy/input/clip.mp4"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"0123456789")
    source = {"project": str(tmp_path), "path": "comfy/input/clip.mp4"}
    for endpoint in ("file", "poster", "media"):
        assert browser.get(f"/api/{endpoint}", params={**source, "project": "/stale"}).status_code == 422
    assert browser.get("/api/media", params=source).json()["duration_seconds"] == 2
    poster = browser.get("/api/poster", params=source)
    assert poster.content == b"poster" and "no-store" in poster.headers["cache-control"]
    part = browser.get("/api/file", params=source, headers={"Range": "bytes=4-6"})
    assert part.status_code == 206 and part.content == b"456"
    assert "no-store" in part.headers["cache-control"]
    assert part.headers["content-type"] == "video/mp4" and part.headers["content-range"] == "bytes 4-6/10"
    assert browser.get("/api/file", params=source, headers={"Range": "bytes=30-"}).status_code == 416
    download = browser.get("/api/file", params={**source, "download": "true"})
    assert download.content == target.read_bytes() and part.headers["etag"] == download.headers["etag"]
    assert download.headers["content-disposition"].startswith("attachment")


def test_movie_identity_does_not_depend_on_the_filename(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from loam.adapter import MediaFacts

    from trellis_studio.media import Media

    async def movie(self: Media, path: Path) -> MediaFacts:
        return MediaFacts("video", "video/mp4", has_audio=True)

    monkeypatch.setattr(Media, "inspect", movie)
    project = {"project": str(tmp_path)}
    originals = [b"first", b"second"]
    for content in originals:
        result = browser.post("/api/upload", data=project, files={"file": ("photo.jpg", content, "image/jpeg")})
        assert result.is_success and result.json()["name"] == "photo.jpg"
        item = result.json()
        assert item["id"] == item["path"] and item["path"].endswith(".mp4")
        assert (tmp_path / item["path"]).read_bytes() == content
    (tmp_path / "comfy/input/native.jpg").write_bytes(b"third")
    listing = browser.get("/api/uploads", params=project).json()
    assert len(listing) == 3 and all(item["media"]["kind"] == "video" for item in listing)
    assert all(item["media"]["has_audio"] for item in listing)
    source = {**project, "path": "comfy/input/native.jpg"}
    assert browser.get("/api/file", params={**source, "still": "true"}).status_code == 415
    assert browser.get("/api/file", params={**source, "download": "true"}).content == b"third"


def test_large_request_or_file_leaves_no_partial_upload(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("trellis_studio.app.UPLOAD_LIMIT", 64)
    for size in (65, 70_000):
        result = browser.post("/api/upload", data={"project": str(tmp_path)}, files={"file": ("clip.mp4", b"x" * size)})
        assert result.status_code == 413
    assert not list(tmp_path.glob(".upload-*"))
    assert not list((tmp_path / "comfy/input").glob("*"))


def test_large_still_stream_shares_original_but_rejects_disguised_movie_and_broken_image(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from io import BytesIO

    from PIL import Image

    monkeypatch.setattr("trellis_studio.app.UPLOAD_LIMIT", 128)
    buffer = BytesIO()
    Image.new("RGB", (32, 32), "red").save(buffer, format="PNG", compress_level=0)
    still = buffer.getvalue()
    assert len(still) > 128
    params = {"project": str(tmp_path), "name": "sky.png"}
    for content, status in ((b"\x00\x00\x00\x18ftypisom" + bytes(1024), 413), (still[:256], 415)):
        response = browser.post(
            "/api/upload-still", params=params, content=content, headers={"Content-Type": "image/png"}
        )
        assert response.status_code == status
    result = browser.post("/api/upload-still", params=params, content=still)
    assert result.is_success, result.text
    assert result.json()["id"] == "comfy/input/sky.png"
    assert (tmp_path / "comfy/input/sky.png").read_bytes() == still
    webp = BytesIO()
    Image.frombytes("L", (64, 64), bytes(range(256)) * 16).save(webp, format="WEBP", quality=95)
    assert len(webp.getvalue()) > 128
    result = browser.post("/api/upload-still", params={**params, "name": "sky.webp"}, content=webp.getvalue())
    assert result.is_success, result.text
    assert (tmp_path / "comfy/input/sky.webp").read_bytes() == webp.getvalue()
    assert not list(tmp_path.glob(".upload-*"))


def test_busy_inspection_recovers_without_changing_the_file(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from loam.adapter import MediaFacts, MediaFrame

    class Decoder:
        busy = True

        async def inspect_media(self, path: Path) -> MediaFacts:
            if self.busy:
                return MediaFacts("unknown", "application/octet-stream", issue="busy", reason="Decoder busy")
            return MediaFacts("video", "video/mp4", duration_seconds=3)

        async def media_frame(self, path: Path, time_seconds: float) -> MediaFrame:
            return MediaFrame(b"poster", "image/jpeg", 0, 0, "1/12")

    decoder = Decoder()
    monkeypatch.setattr("trellis_studio.media.load", lambda _: decoder)
    source = {"project": str(tmp_path), "path": "comfy/input/clip.mp4"}
    target = tmp_path / source["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"clip")
    assert browser.get("/api/media", params=source).json()["issue"] == "busy"
    project = {"project": str(tmp_path)}
    files = {"file": ("take.dat", b"take")}
    assert browser.post("/api/upload", data=project, files=files).status_code == 503
    assert not list(tmp_path.rglob("take.dat*"))
    decoder.busy = False
    uploaded = browser.post("/api/upload", data=project, files=files).json()
    assert uploaded["path"] == "comfy/input/take.dat.mp4"
    assert browser.get("/api/media", params=source).json()["duration_seconds"] == 3
    assert browser.get("/api/file", params=source).headers["content-type"] == "video/mp4"


def test_reopening_distinguishes_a_rejected_batch_and_preserves_verified_movie_evidence(
    browser: TestClient, tmp_path: Path
) -> None:
    from project_support import run_with_sample, write

    workflow(tmp_path, "first")
    run_with_sample(tmp_path, "first")
    run_file = tmp_path / "changes/first/runs/r1/run.json"
    run = json.loads(run_file.read_text())
    clip = "comfy/output/clip.mp4"
    output = tmp_path / clip
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"stored output")
    run["outputs"] = [{"id": "clip", "path": clip, "media_type": "video/mp4", "sample": "s1"}]
    run["samples"][0]["facts"] = {
        "media": {clip: {"kind": "video", "media_type": "video/mp4", "duration_seconds": 0.04, "frame_count": 1}}
    }
    write(run_file, run)
    workflow(tmp_path, "second", "first")
    path = tmp_path / "changes/second/change.json"
    failed = json.loads(path.read_text())
    failed.update(outcome="failed", builder_batch="rejected", warnings=["Disconnected loader 4"])
    write(path, failed)
    project = browser.get("/api/state").json()["project"]["path"]
    changes = {change["id"]: change for change in reopen(browser, project)["changes"]}
    assert changes["second"]["builder_batch"] == "rejected" and changes["second"]["artifact_present"]
    assert changes["second"]["warnings"] == ["Disconnected loader 4"]
    assert changes["first"].get("builder_batch") is None
    result = changes["first"]["runs"][0]["outputs"][0]
    assert result["path"] == clip and result["present"] and result["media"]["frame_count"] == 1


def test_browser_assignment_notices_follow_each_binding_through_unrelated_saves_and_reopen(browser: TestClient) -> None:
    state = browser.get("/api/state").json()
    context = {"project": state["project"]["path"], "tab": state["active"]}

    def send(action: str, **args: Any) -> Json:
        response = browser.post("/api/action", json={**context, "action": action, **args})
        assert response.is_success, response.text
        tab: Json = browser.get("/api/state").json()["tabs"][0]
        if action == "save":
            ack = response.json()
            assert ack["failed_inputs"] == tab["failed_inputs"]
            assert ack["failed_overrides"] == tab["failed_overrides"]
        return tab

    draft = send("draft", kind="instruction")["draft"]
    for override in (False, True):
        send(
            "input_notice",
            name="source",
            failed=True,
            override=override,
            draft_id=draft["draft_id"],
            revision=draft["revision"],
        )
    send("save", draft={**draft, "summary": "Changed title"})
    tab = reopen(browser, context["project"])["tabs"][0]
    assert tab["failed_inputs"] == tab["failed_overrides"] == ["source"]
    binding = {"source": {"location": "project", "path": "comfy/output/retained.png"}}
    tab = send("save", draft={**tab["draft"], "inputs": binding})
    assert not tab["failed_inputs"] and tab["failed_overrides"] == ["source"]
    draft = tab["draft"]
    tab = send("save", draft={**draft, "execution": {**draft["execution"], "inputs": binding}})
    assert not tab["failed_overrides"]
