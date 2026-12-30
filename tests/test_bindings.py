"""Scalar fields and sample locks through a fake installed adapter and synthetic records."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from project_support import ADAPTER, AT, SEED, change, write
from trellis_studio import bindings
from trellis_studio.drafts import execution
from trellis_studio.errors import InvalidAction

FIELD = {
    "node": "3",
    "class_type": "KSampler",
    "field": "steps",
    "path": "/3/inputs/steps",
    "value": 20,
    "type": "integer",
}
RANDOMNESS = {"path": "/3/inputs/seed", "policy": "increment", "start": 1}
ARGS = {"change": "c1", "sample": "s1", "output": "o1"}


class Adapter:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    async def scalar_fields(self, settings: Any, graph: Any, controls: Any) -> tuple[list[Any], str | None]:
        self.calls.append((settings, graph, controls))
        return [FIELD], "Some nodes are unknown."

    def lock_controls(self, graph: Any, controls: Any, submitted: Any) -> Any:
        self.calls.append((graph, controls, submitted))
        if not submitted:
            raise ValueError("No seed was recorded.")
        fixed = {"path": "/3/inputs/seed", "policy": "fixed", "start": SEED}
        return {"randomness": [fixed], "frozen": ["/3/inputs/cfg"]}


@pytest.fixture
def adapter(monkeypatch: pytest.MonkeyPatch) -> Adapter:
    fake = Adapter()
    monkeypatch.setattr(bindings, "load", lambda name: fake)
    monkeypatch.setattr(bindings, "WorkflowEditor", Adapter)
    return fake


def project(root: Path, *, inputs: dict[str, Any] | None = None, submitted: dict[str, Any] | None = None) -> None:
    write(root / "project.json", {"name": "synthetic", "adapter": "synthetic", "settings": {"url": "x"}})
    change(root, "c1")
    path = root / "changes" / "c1"
    record = json.loads((path / "change.json").read_text())
    record.update(artifact="changes/c1/workflow.json", controls="changes/c1/controls.json")
    record["submission"] = {"kind": "instruction", "inputs": inputs or {}}
    write(path / "change.json", record)
    write(path / "workflow.json", {"3": {"inputs": {"steps": 20}}})
    write(path / "controls.json", {"randomness": [RANDOMNESS]})
    write(path / "runs" / "r1" / "submitted" / "s1.json", {"3": {"inputs": {"seed": SEED}}})
    sample = {
        "id": "s1",
        "number": 1,
        "outcome": "completed",
        "submitted": {"file": "s1.json"} if submitted is None else submitted,
    }
    output = {"id": "o1", "sample": "s1", "path": "changes/c1/runs/r1/outputs/a.png", "media_type": "image/png"}
    run = {"id": "r1", "adapter": ADAPTER, "accepted_at": AT, "started_at": AT, "ended_at": AT}
    write(
        path / "runs" / "r1" / "run.json",
        {**run, "outcome": "completed", "change": "c1", "origin": "construction", "requested": 1, "inputs": {}}
        | {"samples": [sample], "outputs": [output]},
    )


def draft() -> dict[str, Any]:
    return {
        "draft_id": "d",
        "revision": 1,
        "parent": "c1",
        "source": {"kind": "instruction", "instruction": ""},
        "inputs": {"photo": {"location": "external", "path": "/old"}},
        "controls": {"randomness": []},
        "execution": {**execution(4), "inputs": {"photo": {"location": "external", "path": "/o"}}},
    }


def fields(root: Path, change_id: str) -> Any:
    return asyncio.run(bindings.scalar_fields(root, change_id))


def test_scalar_fields_reads_retained_graph(tmp_path: Path, adapter: Adapter) -> None:
    project(tmp_path)
    result = fields(tmp_path, "c1")
    assert [f.path for f in result.fields] == ["/3/inputs/steps"]
    assert result.warning == "Some nodes are unknown."
    assert adapter.calls == [({"url": "x"}, {"3": {"inputs": {"steps": 20}}}, {"randomness": [RANDOMNESS]})]


def test_scalar_fields_explains_missing_graph_and_unknown_change(tmp_path: Path, adapter: Adapter) -> None:
    project(tmp_path)
    (tmp_path / "changes/c1/workflow.json").unlink()
    assert fields(tmp_path, "c1").warning
    with pytest.raises(InvalidAction):
        fields(tmp_path, "nope")


def test_scalar_fields_without_editor_adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project(tmp_path)
    monkeypatch.setattr(bindings, "load", lambda name: object())
    result = fields(tmp_path, "c1")
    assert result.fields == [] and result.warning


def test_lock_sample_prepares_draft(tmp_path: Path, adapter: Adapter) -> None:
    (tmp_path / "in.png").write_bytes(b"x")
    base = {"photo": {"location": "project", "path": "in.png"}}
    project(tmp_path, inputs=base)
    result = bindings.lock_sample(tmp_path, ARGS, draft())
    lock = result["lock"]
    assert (lock["sample"], lock["run"], lock["output"]) == ("s1", "r1", "o1")
    assert lock["inputs"] == base
    assert lock["prior_count"] == 4 and lock["prior_inputs"] == draft()["inputs"]
    assert lock["prior_overrides"] == draft()["execution"]["inputs"]
    assert lock["prior_controls"] == {"randomness": []}
    assert result["controls"]["randomness"][0]["start"] == SEED
    assert result["controls"]["frozen"] == ["/3/inputs/cfg"]
    assert result["inputs"] == {**draft()["inputs"], **base}
    assert result["execution"] == {"count": 1, "inputs": {}, "scoring": "original"}
    assert adapter.calls[0][0] == {"3": {"inputs": {"seed": SEED}}}


def test_lock_sample_applies_run_overrides(tmp_path: Path, adapter: Adapter) -> None:
    (tmp_path / "in.png").write_bytes(b"x")
    project(tmp_path, inputs={"photo": {"location": "project", "path": "in.png"}})
    record = json.loads((tmp_path / "changes/c1/runs/r1/run.json").read_text())
    record["inputs"] = {"photo": {"location": "project", "path": "other.png"}}
    write(tmp_path / "changes/c1/runs/r1/run.json", record)
    with pytest.raises(InvalidAction, match="photo"):
        bindings.lock_sample(tmp_path, ARGS, draft())
    (tmp_path / "other.png").write_bytes(b"y")
    assert bindings.lock_sample(tmp_path, ARGS, draft())["lock"]["inputs"]["photo"]["path"] == "other.png"


@pytest.mark.parametrize(
    "args",
    [{**ARGS, "sample": "nope"}, {**ARGS, "output": "nope"}, {**ARGS, "change": "nope"}],
)
def test_lock_sample_rejects_unknown_evidence(tmp_path: Path, adapter: Adapter, args: dict[str, Any]) -> None:
    project(tmp_path)
    with pytest.raises(InvalidAction):
        bindings.lock_sample(tmp_path, args, draft())


def test_lock_sample_rejects_wrong_parent_and_foreign_output(tmp_path: Path, adapter: Adapter) -> None:
    project(tmp_path)
    with pytest.raises(InvalidAction, match="belong"):
        bindings.lock_sample(tmp_path, ARGS, {**draft(), "parent": "other"})
    record = json.loads((tmp_path / "changes/c1/runs/r1/run.json").read_text())
    record["outputs"][0]["sample"] = "s2"
    write(tmp_path / "changes/c1/runs/r1/run.json", record)
    with pytest.raises(InvalidAction, match="not produced"):
        bindings.lock_sample(tmp_path, ARGS, draft())


def test_lock_sample_reports_missing_or_insufficient_evidence(tmp_path: Path, adapter: Adapter) -> None:
    project(tmp_path)
    (tmp_path / "changes/c1/runs/r1/submitted/s1.json").unlink()
    with pytest.raises(InvalidAction, match="cannot be read"):
        bindings.lock_sample(tmp_path, ARGS, draft())
    project(tmp_path, submitted={})
    with pytest.raises(InvalidAction):
        bindings.lock_sample(tmp_path, ARGS, draft())
    project(tmp_path, submitted={"file": "s1.json", "values": 1})
    adapter.lock_controls = lambda *_: (_ for _ in ()).throw(ValueError("No seed was recorded."))  # type: ignore[method-assign]
    with pytest.raises(InvalidAction, match="No seed"):
        bindings.lock_sample(tmp_path, ARGS, draft())


def test_lock_routes_preserve_edited_draft_and_wire_seed_digits(
    tmp_path: Path, adapter: Adapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from fastapi.testclient import TestClient
    from loam.client import Client

    from trellis_studio.app import create_app
    from trellis_studio.settings import Settings

    project(tmp_path)
    write(tmp_path / "changes/c1/controls.json", {"randomness": [{**RANDOMNESS, "start": SEED + 1}]})
    monkeypatch.setattr(Client, "status", AsyncMock(return_value={"ready": False, "adapters": []}))
    monkeypatch.setattr(Client, "limits", AsyncMock(return_value={}))
    accepted = AsyncMock(return_value={"id": "c2"})
    monkeypatch.setattr(Client, "change", accepted)
    app = create_app(home=tmp_path, project_path=tmp_path, settings=Settings(clo=""))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 14567)) as browser:
        current = browser.get("/api/state").json()
        context = {"project": current["project"]["path"], "tab": current["active"]}

        def post(action: str, **args: Any) -> Any:
            return browser.post("/api/action", json={**context, "action": action, **args})

        assert post("draft", kind="instruction").is_success
        assert post("lock_sample", **ARGS).is_success
        draft = browser.get("/api/state").json()["tabs"][0]["draft"]
        draft["source"]["instruction"] = "Increase contrast"
        for controls in (draft["controls"], draft["lock"]["controls"], draft["lock"]["prior_controls"]):
            row = controls["randomness"][0]
            row["start"] = str(row["start"])
        ack = post("save", draft=draft)
        assert ack.is_success, ack.text
        draft["revision"] = ack.json()["revision"]
        assert post("lock_sample", **ARGS).json()["errors"][0]["field"] == "branch"
        assert post("lock_sample", branch=True, **ARGS).is_success
        state = browser.get("/api/state").json()
        assert state["active"] != context["tab"]
        original = next(t for t in state["tabs"] if t["id"] == context["tab"])
        assert original["draft"]["source"]["instruction"] == "Increase contrast"
        assert post("submit", draft=draft).is_success
        assert accepted.await_args is not None
        request = accepted.await_args.args[1]
        assert request["controls"]["randomness"][0]["start"] == SEED and "lock" not in request
