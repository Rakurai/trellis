"""Studio HTTP behavior with Loam replaced at the client boundary."""

import json
import threading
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

    assert send("prepare", path="/example.json").is_success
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
            assert client.get("/api/file", params={"path": uploaded[key]}).content == png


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
    assert send("draft", tab=tab, kind="instruction").is_success
    assert send("archive", tab=tab).is_success
    archived = browser.get("/api/state").json()["archived"]
    assert next(item for item in archived if item["id"] == tab)["draft"]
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


def test_agent_edit_is_labeled_after_undo_and_never_submits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from collections.abc import AsyncIterator

    from trellis_studio.agent.runtime import AgentReply, Completed, ReplyEvent, ReplyRequest

    class Agent:
        async def start_reply(self, request: ReplyRequest) -> AgentReply:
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
    finished = threading.Event()
    finish = Thread._finish

    async def signal(thread: Thread, end: Any) -> None:
        await finish(thread, end)
        finished.set()

    monkeypatch.setattr(Thread, "_finish", signal)
    app = create_app(home=tmp_path, project_path=tmp_path, agent=Agent(), settings=Settings(clo=""))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 14567)) as client:
        state = client.get("/api/state").json()
        context = {"project": state["project"]["path"], "tab": state["active"]}
        payload = {**context, "action": "send", "text": "Try four samples", "basis": None}
        assert not client.post("/api/action", json={**payload, "pictures": ["project.json"]}).is_success
        assert client.post("/api/action", json=payload).is_success
        assert finished.wait(3)
        tab = client.get("/api/state").json()["tabs"][0]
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
    source = {"path": str(preview), "workspace": item["id"]}
    response = send("prepare", **source)
    assert response.is_success, response.text
    prepare.assert_awaited_once_with(project, {"path": str(preview)}, "c1")
    draft = browser.get("/api/state").json()["tabs"][0]["draft"]
    prepare.return_value = {"handle": None, "unresolved": [{"field": "source.path", "message": "No prompt metadata"}]}
    refused = send("prepare", path=str(preview), draft_id=draft["draft_id"], revision=draft["revision"])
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
    assert retired["published"] == "c2" and retired["previews"] == [str(preview)]
    assert cold["active"] == tab and cold["tabs"][0]["tip"] == "c2"
    assert browser.get("/api/file", params={"path": str(canvas)}).content == b"later divergence"
    assert send("prepare", **source).status_code == 422
    assert send("workspace", change="c2").is_success
    fresh, prior = browser.get("/api/state").json()["workspaces"]
    assert prior == retired and fresh["tab"] == tab and Path(fresh["path"]).read_text() == "c2"


@pytest.mark.parametrize(("decision", "basis"), [("adopt", "D"), ("dismiss", "B")])
def test_exploration_preserves_the_decided_basis_and_single_followup_offline(
    browser: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, decision: str, basis: str
) -> None:
    from project_support import AT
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
    assert draft["parent"] == basis and draft["inputs"]["image"]["path"] == f"/{basis}/photo.png"
    draft["source"]["instruction"] = "Follow up"
    send("save", draft=draft)
    draft["revision"] += 1
    monkeypatch.setattr(Client, "change", AsyncMock(return_value={"id": "F"}))
    send("submit", draft=draft)
    workflow(tmp_path, "F", basis)
    browser.get("/api/state").raise_for_status()
    send("open", tip=basis, **{"from": tab})
    cold = reopen(browser, project)
    assert cold["optimus"] is None
    original, split = cold["tabs"]
    assert original["id"] == tab and original["tip"] == "F"
    assert split["tip"] == basis and not split["entries"]
    _, group, followup = original["entries"]
    assert group["follow_up"] == followup["change"] == "F"
