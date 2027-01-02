"""Operator intent: approval binds to the exact draft revision shown, and nothing supersedes it silently.

The Loam client is replaced at the service boundary; drafts, tabs and agent operations are real.
"""

import asyncio
import copy
import json
from pathlib import Path
from typing import Any

import pytest
from loam.client import Refused

from trellis_studio.agent.operations import OperationResult
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.drafts import Drafts, execution
from trellis_studio.errors import InvalidAction
from trellis_studio.tabs import Tabs

Json = dict[str, Any]
SEED = "9007199254740993"


class Workspaces:
    def views(self) -> list[Json]:
        return []

    def rubric(self, workspace: str, rubric: Json) -> None:
        raise AssertionError("no workspace expected")


class FakeClient:
    """Records what the service receives. `gate` holds a call open so a test can act mid-flight."""

    def __init__(self, review: Json | None = None) -> None:
        self.review = review or {"handle": "h1", "controls": {}, "inputs": {}, "unresolved": []}
        self.submitted: list[Json] = []
        self.discarded: list[str] = []
        self.gate: asyncio.Event | None = None
        self.entered = asyncio.Event()

    async def prepare(self, project: str, source: Json, parent: str | None) -> Json:
        self.entered.set()
        if self.gate:
            await self.gate.wait()
        return dict(self.review)

    async def change(self, project: str, request: Json) -> Json:
        self.entered.set()
        if self.gate:
            await self.gate.wait()
        self.submitted.append(request)
        return {"id": "c1"}

    async def discard(self, project: str, handle: str) -> None:
        self.discarded.append(handle)


def make(
    tmp_path: Path, client: FakeClient | None = None, workspaces: Workspaces | None = None
) -> tuple[Drafts, FakeClient, str]:
    fake = client or FakeClient()
    tabs = Tabs(tmp_path)
    drafts = Drafts(tmp_path, tabs, workspaces or Workspaces(), fake)  # type: ignore[arg-type]
    return drafts, fake, tabs.active


def stored(drafts: Drafts, tab: str) -> Json:
    draft = drafts.tabs.get(tab)["draft"]
    assert isinstance(draft, dict)
    return draft


async def open_draft(drafts: Drafts, tab: str) -> Json:
    await drafts.edit("draft", tab, {"kind": "instruction"})
    return stored(drafts, tab)


def test_saves_advance_the_revision_by_one_and_a_replacement_gets_a_new_identity(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, _, tab = make(tmp_path)
        first = await open_draft(drafts, tab)
        assert first["revision"] == 1
        await drafts.edit("save", tab, {"draft": {**first, "context": "ui"}})
        second = stored(drafts, tab)
        assert (second["draft_id"], second["revision"], second["context"]) == (first["draft_id"], 2, "ui")
        drafts.agent_save(tab, {"context": "agent"}, second["draft_id"], 2)
        assert stored(drafts, tab)["revision"] == 3
        await drafts.edit("cancel", tab, {"draft_id": first["draft_id"], "revision": 3})
        assert (await open_draft(drafts, tab))["draft_id"] != first["draft_id"]

    asyncio.run(scenario())


def test_a_delayed_browser_save_cannot_overwrite_an_agent_edit(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, _, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)
        drafts.agent_save(tab, {"context": "agent wrote this"}, shown["draft_id"], 1)
        with pytest.raises(InvalidAction):
            await drafts.edit("save", tab, {"draft": {**shown, "context": "stale browser text"}})
        assert stored(drafts, tab)["context"] == "agent wrote this"

    asyncio.run(scenario())


def test_approval_accepts_a_browser_number_but_not_another_type_or_a_rounded_seed(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)
        await drafts.edit("save", tab, {"draft": {**shown, "limits": {"n": 7.0, "seed": 9007199254740993}}})
        saved = stored(drafts, tab)
        for limits in ({"n": True, "seed": 9007199254740993}, {"n": "7", "seed": 9007199254740993}):
            with pytest.raises(InvalidAction):
                await drafts.edit("submit", tab, {"draft": {**saved, "limits": limits}})
        with pytest.raises(InvalidAction):
            await drafts.edit("submit", tab, {"draft": {**saved, "limits": {"n": 7, "seed": 9007199254740992.0}}})
        assert client.submitted == []
        browser_view = {**saved, "limits": json.loads(json.dumps({"n": 7, "seed": 9007199254740993}))}
        assert await drafts.edit("submit", tab, {"draft": browser_view}) == "c1"
        assert [r["limits"] for r in client.submitted] == [saved["limits"]]
        assert type(client.submitted[0]["limits"]["n"]) is float

    asyncio.run(scenario())


def test_a_publication_must_run_fresh_with_its_original_rubric_and_shows_its_diff(tmp_path: Path) -> None:
    review = {"handle": "h1", "artifact": "cap.json", "diff": [{"path": "n"}], "controls": {}, "inputs": {}}

    class Published(Workspaces):
        def views(self) -> list[Json]:
            return [{"id": "w", "parent": "p", "rubric": {}, "path": "a.json", "available": True}]

        def rubric(self, workspace: str, rubric: Json) -> None:
            pass

    async def scenario() -> None:
        drafts, client, initial = make(tmp_path, FakeClient(review), Published())
        await drafts.edit("prepare", initial, {"path": "a.json"})
        tab = drafts.tabs.active
        operations = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab)},
            lambda *args: None,
            lambda path: ((tmp_path / path).read_bytes(), "application/json"),
        )
        operations.briefing({})
        (tmp_path / "cap.json").write_text("captured")
        (tmp_path / "a.json").write_text("later canvas")
        root = (await operations.read_artifact({})).content
        assert root["text"] == "captured" and "diff" not in root
        await drafts.edit("prepare", initial, {"path": "a.json", "workspace": "w"})
        tab = drafts.tabs.active
        draft = stored(drafts, tab)
        assert draft["source"]["kind"] == "candidate" and draft["rubric"] == {}
        operations.briefing({})
        shown = (await operations.read_artifact({})).content
        assert (shown["text"], shown["diff"]) == ("captured", [{"path": "n"}])
        replacement = await operations.edit("draft_instruction", {"text": "new", "replace_source": "edits"})
        assert replacement.refused and str(replacement.content["message"]).startswith("Fix:")
        assert replacement.decision is None and operations.question is None
        for refused in (None, {**draft["execution"], "scoring": "none"}, {**draft["execution"], "scoring": {}}):
            await drafts.edit("save", tab, {"draft": {**stored(drafts, tab), "execution": refused}})
            with pytest.raises(Refused) as caught:
                await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
            assert [e["field"] for e in caught.value.errors] == ["execution"]
        assert client.submitted == []
        await drafts.edit("save", tab, {"draft": {**stored(drafts, tab), "execution": execution()}})
        assert await drafts.edit("submit", tab, {"draft": stored(drafts, tab)}) == "c1"
        assert client.submitted[0]["execution"]["scoring"] == "original"

    asyncio.run(scenario())


def test_approval_of_an_older_view_is_refused_and_nothing_is_submitted(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)
        drafts.agent_save(tab, {"context": "newer"}, shown["draft_id"], 1)
        with pytest.raises(InvalidAction):
            await drafts.edit("submit", tab, {"draft": shown})
        with pytest.raises(InvalidAction):
            await drafts.edit("submit", tab, {"draft": {**stored(drafts, tab), "revision": True}})
        assert client.submitted == []

    asyncio.run(scenario())


def test_an_agent_write_during_approval_is_refused_and_the_reviewed_content_is_submitted(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)
        client.gate = asyncio.Event()
        approval = asyncio.create_task(drafts.edit("submit", tab, {"draft": shown}))
        await client.entered.wait()
        with pytest.raises(InvalidAction):
            drafts.agent_save(tab, {"context": "too late"}, shown["draft_id"], 1)
        client.gate.set()
        assert await approval == "c1"
        assert client.submitted[0]["context"] == ""
        # Approval ended: the tab is writable again once a new draft exists.
        assert tab not in drafts.approving

    asyncio.run(scenario())


def test_a_failed_approval_keeps_the_draft_and_releases_the_agent_block(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)

        async def fail(project: str, request: Json) -> Json:
            raise RuntimeError("service down")

        client.change = fail  # type: ignore[method-assign]
        with pytest.raises(RuntimeError):
            await drafts.edit("submit", tab, {"draft": shown})
        assert stored(drafts, tab) == shown
        drafts.agent_save(tab, {"context": "ok"}, shown["draft_id"], 1)

    asyncio.run(scenario())


def test_unresolved_items_block_approval_until_the_operator_resolves_them(tmp_path: Path) -> None:
    review = {
        "handle": "h1",
        "controls": {"randomness": [{"path": "/1/seed", "policy": "fixed"}]},
        "inputs": {},
        "unresolved": [
            {"field": "inputs.image", "message": "Choose an image."},
            {"field": "controls.randomness.0.policy", "message": "Choose a policy."},
            {"field": "controls.frozen.0", "message": "Unknown source."},
        ],
    }

    async def scenario() -> None:
        drafts, client, tab = make(tmp_path, FakeClient(review))
        await drafts.edit("prepare", tab, {"path": "a.json"})
        draft = stored(drafts, tab)
        with pytest.raises(Refused) as caught:
            await drafts.edit("submit", tab, {"draft": draft})
        assert [e["field"] for e in caught.value.errors] == [
            "inputs.image",
            "controls.randomness.0.policy",
            "controls.frozen.0",
        ]
        decided = {
            **draft,
            "inputs": {"image": {"location": "project", "path": "pics/a.png"}},
            "controls": {"randomness": [{"path": "/1/seed", "policy": "fixed"}]},
            "confirmed": {"/1/seed": "h1"},
        }
        await drafts.edit("save", tab, {"draft": decided})
        with pytest.raises(Refused) as caught:
            await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
        assert [e["field"] for e in caught.value.errors] == ["controls.frozen.0"]
        assert client.submitted == []

    asyncio.run(scenario())


def test_a_refresh_answered_after_the_draft_changed_does_not_replace_it(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        await drafts.edit("prepare", tab, {"path": "a.json"})
        shown = stored(drafts, tab)
        client.gate = asyncio.Event()
        client.entered.clear()
        refresh = asyncio.create_task(
            drafts.edit("refresh", tab, {"path": "b.json", "draft_id": shown["draft_id"], "revision": 1})
        )
        await client.entered.wait()
        drafts.agent_save(tab, {"context": "agent"}, shown["draft_id"], 1)
        client.gate.set()
        with pytest.raises(InvalidAction):
            await refresh
        assert stored(drafts, tab)["context"] == "agent"
        assert client.discarded == ["h1"]

    asyncio.run(scenario())


def test_the_agent_writes_against_the_revision_it_was_shown(tmp_path: Path) -> None:
    async def scenario() -> list[OperationResult]:
        drafts, _, tab = make(tmp_path)
        await open_draft(drafts, tab)
        operations = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab)},
            lambda edit, draft_id, revision: drafts.agent_save(tab, edit, draft_id, revision),
            lambda path: (b"", "text/plain"),
        )
        operations.briefing({})
        first = await operations.edit("draft_context", {"add": "one"})
        current = stored(drafts, tab)
        await drafts.edit("save", tab, {"draft": {**current, "context": "operator"}})
        second = await operations.edit("draft_context", {"add": "two"})
        assert stored(drafts, tab)["context"] == "operator"
        await operations.read_draft({})
        assert not (await operations.edit("draft_context", {"add": "three"})).refused
        assert stored(drafts, tab)["context"] == "operator\nthree"
        return [first, second]

    first, second = asyncio.run(scenario())
    assert not first.refused
    assert second.refused and str(second.content["message"]).startswith("Stale:")


def test_two_tool_edits_preserve_inputs_and_capture(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, _, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)
        row = {"path": "/5/inputs/seed", "start": 9007199254740993, "policy": "fixed"}
        controls = {"randomness": [row], "frozen": ["/4/inputs/name"], "images": {"3": "image"}}
        execution = {"count": 1, "inputs": {"data": {"location": "project", "path": "data"}}, "scoring": "none"}
        draft = {**shown, "controls": controls, "execution": execution}
        await drafts.edit("save", tab, {"draft": draft})
        operations = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab), "description": {"policies": ["increment", "fixed"]}},
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (b"", "text/plain"),
        )
        operations.briefing({})
        assert not (await operations.edit("draft_seed", {"path": row["path"], "policy": "increment"})).refused
        assert not (await operations.edit("draft_samples", {"count": 5})).refused
        saved = stored(drafts, tab)
        assert saved["controls"] == {**controls, "randomness": [{**row, "policy": "increment"}]}
        assert saved["execution"] == {**execution, "count": 5}
        assert saved["source"] == shown["source"]
        invalid = await operations.edit("draft_samples", {"count": 0})
        assert invalid.refused and str(invalid.content["message"]).startswith("Fix:")
        assert saved == stored(drafts, tab)
        frozen = {**controls, "frozen": [row["path"]]}
        await drafts.edit("save", tab, {"draft": {**saved, "controls": frozen}})
        await operations.read_draft({})
        before = stored(drafts, tab)
        for patch in ({"policy": "increment"}, {"policy": "fixed", "start": 7}):
            error = await operations.edit("draft_seed", {"path": row["path"], **patch})
            assert error.refused and "frozen" in str(error.content["message"])
            assert stored(drafts, tab) == before

    asyncio.run(scenario())


def test_rubric_tools_use_catalog_labels_and_predicates(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, _, tab = make(tmp_path)
        measured = dict(
            id="completed", text="Completed", scope="run", type="boolean", method="measure", measurement="completed"
        )
        snapshot = {
            "description": {
                "methods": [
                    dict(name="stats", parameters=[], outputs=[measured], scope="run"),
                    dict(
                        name="rating",
                        scope="output",
                        parameters=[
                            dict(name="text", type="text", required=True),
                            dict(name="reference", type="reference", required=False),
                        ],
                        outputs=[dict(id="answer", method="judge", type="number")],
                    ),
                ]
            },
            "changes": [{"id": "c1", "runs": [{"outputs": [{"path": "p.png", "media_type": "image/png"}]}]}],
        }
        operations = StudioOperations(
            tab,
            lambda: dict(snapshot, agent_draft=drafts.tabs.get(tab)["draft"] or drafts.fresh(None)),
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (b"", "text/plain"),
        )
        operations.briefing({"a1": ".trellis/attachments/id/photo.png"})
        unknown = await operations.edit("set_question", dict(method="stats", output="completed", id="q1"))
        assert unknown.refused and "omit id" in str(unknown.content["message"]).lower()
        added = await operations.edit(
            "set_question", dict(method="stats", output="completed", summaries=[dict(operation="fraction")])
        )
        assert not added.refused, added
        initial = stored(drafts, tab)["rubric"]
        assert initial["questions"][0]["scope"] == "run"
        assert initial["summaries"][0]["predicate"] == {"op": "eq", "value": True}
        args = dict(method="rating", output="answer", parameters={"text": "Similarity", "reference": "a1"})
        refused = await operations.edit("set_question", dict(args, summaries=[dict(operation="fraction")]))
        assert refused.refused and "predicate" in str(refused.content["message"])
        assert stored(drafts, tab)["rubric"] == initial
        for label, path in [("a1", ".trellis/attachments/id/photo.png"), ("c1/1", "p.png")]:
            result = await operations.edit(
                "set_question",
                dict(
                    args,
                    parameters=dict(text="Similarity", reference=label),
                    summaries=[dict(operation="fraction", predicate=dict(op="ge", value=4)), dict(operation="median")],
                ),
            )
            assert not result.refused, result
            before = stored(drafts, tab)["rubric"]
            question = before["questions"][-1]
            assert question["parameters"]["reference"] == {"location": "project", "path": path}
            revised = await operations.edit(
                "set_question", dict(args, id=question["id"], parameters={"text": "Revised"})
            )
            assert not revised.refused, revised
            after = stored(drafts, tab)["rubric"]
            assert after["questions"][-1] == dict(question, text="Revised")
            assert after["summaries"] == before["summaries"]
            assert not (await operations.edit("remove_question", {"id": question["id"]})).refused
            assert stored(drafts, tab)["rubric"] == initial

    asyncio.run(scenario())


def test_only_explicitly_assigned_photo_and_named_reference_persist_through_approval(tmp_path: Path) -> None:
    from loam.validation import validate_inputs

    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        await open_draft(drafts, tab)
        labels = {"a1": "comfy/input/sky.jpg", "a2": "comfy/input/another-sky.jpg"}
        (tmp_path / "comfy/input").mkdir(parents=True)
        (tmp_path / labels["a1"]).write_bytes(b"first photo")
        (tmp_path / labels["a2"]).write_bytes(b"second photo")
        operations = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab), "changes": [{"id": "donor", "eligible": True}]},
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (b"", "text/plain"),
        )
        operations.briefing(labels)
        assert not (await operations.edit("add_reference", {"change": "donor"})).refused
        for text in ("Keep the colors", "Keep the colors and the clouds"):
            assert not (await operations.edit("draft_instruction", {"text": text})).refused
        assert not stored(drafts, tab)["inputs"]
        assert not (await operations.edit("use_input", {"name": "sky", "picture": "a2"})).refused
        shown = Tabs(tmp_path).get(tab)["draft"]
        assert await drafts.edit("submit", tab, {"draft": shown}) == "c1"
        request = client.submitted[0]
        assert request["references"] == ["donor"]
        errors: list[dict[str, str]] = []
        bindings = validate_inputs(request["inputs"], "inputs", tmp_path, errors)
        assert not errors
        assert {name: (tmp_path / item["path"]).read_bytes() for name, item in bindings.items()} == {
            "sky": b"second photo",
        }

    asyncio.run(scenario())


@pytest.mark.parametrize("kind", ["fix", "retry"])
def test_reopened_recovery_keeps_the_right_parent_and_instruction(tmp_path: Path, kind: str) -> None:
    drafts, _, _ = make(tmp_path)
    tab = drafts.tabs.open("failed")
    drafts.changes = {
        "failed": {
            "id": "failed",
            "eligible": True,
            "outcome": "failed",
            "parent": "base",
            "references": [],
            "rubric": {},
            "submission": {"kind": "instruction", "source": {"instruction": "Add a kite"}},
            "diagnostics": [{"message": "Missing image"}],
            "corrections": [
                {
                    "number": 1,
                    "stage": "execution",
                    "cause": {"message": "Invalid output index"},
                    "additional_causes": [{"message": "Expected 48 channels", "details": {"node": "node-42"}}],
                }
            ],
        },
    }
    asyncio.run(drafts.new(tab, kind, None))
    drafts.tabs.open(None)
    reopened, _, _ = make(tmp_path)
    draft = stored(reopened, tab)
    if kind == "fix":
        assert draft["parent"] == "failed"
        assert draft["source"]["instruction"] == ""
        assert "Add a kite" in draft["context"] and "Missing image" in draft["context"]
        assert "Invalid output index" in draft["context"] and "execution" in draft["context"]
        assert "Expected 48 channels" in draft["context"] and "node-42" in draft["context"]
    else:
        assert draft["parent"] == "base"
        assert draft["retry_of"] == "failed"
        assert draft["source"]["instruction"] == "Add a kite"


def test_retry_accumulates_only_applicable_edits_against_the_original_parent(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, _ = make(tmp_path)
        tab = drafts.tabs.open("failed")
        first = {"op": "add", "path": "/nodes/new", "value": {"size": 1}}
        drafts.changes = {
            "base": {"id": "base", "artifact": "base.json"},
            "failed": {
                "id": "failed",
                "artifact": "failed.json",
                "outcome": "failed",
                "parent": "base",
                "references": [],
                "rubric": {},
                "submission": {"kind": "edits", "source": {"edits": [first]}},
            },
        }
        await drafts.new(tab, "retry", None)
        files = {"base.json": b'{"nodes":{}}', "failed.json": b"{}"}
        ops = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab), "changes": list(drafts.changes.values())},
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (files[path], "application/json"),
        )
        ops.briefing({})
        resize = {"op": "replace", "path": "/nodes/new/size", "value": 2}
        rename = {"op": "move", "from": "/nodes/new", "path": "/nodes/renamed"}
        assert not (await ops.edit("draft_edits", {"ops": [resize], "summary": "Resize."})).refused
        before = stored(drafts, tab)
        bad = await ops.edit("draft_edits", {"ops": [rename, resize], "summary": "Rename then resize."})
        assert bad.refused and "source.edits.3" in str(bad.content["message"])
        assert stored(drafts, tab) == before
        assert not (await ops.edit("draft_edits", {"ops": [rename], "summary": "Resize and rename."})).refused
        assert (await ops.read_artifact({})).content["workflow"] == {"nodes": {"renamed": {"size": 2}}}
        assert (await ops.read_artifact({"id": "base"})).content["workflow"] == {"nodes": {}}
        with pytest.raises(InvalidAction):
            await drafts.edit("submit", tab, {"draft": before})
        assert not client.submitted
        await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
        assert client.submitted[0]["source"] == {"kind": "edits", "edits": [first, resize, rename]}

    asyncio.run(scenario())


def undo_of(drafts: Drafts, tab: str) -> dict[str, object] | None:
    undo = drafts.tabs.get(tab)["undo"]
    assert undo is None or isinstance(undo, dict)
    return undo


def undo_args(drafts: Drafts, tab: str) -> dict[str, Any]:
    draft = stored(drafts, tab)
    return {"draft_id": draft["draft_id"], "revision": draft["revision"]}


def test_undo_restores_the_draft_before_the_reply_and_survives_reopening(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, _, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)
        await drafts.edit("save", tab, {"draft": {**shown, "context": "operator note"}})
        saved = stored(drafts, tab)
        drafts.agent_save(tab, {"context": "agent note"}, saved["draft_id"], saved["revision"], "r1")
        mid = stored(drafts, tab)
        drafts.agent_save(tab, {"summary": "Brighter"}, mid["draft_id"], mid["revision"], "r1")
        after = stored(drafts, tab)

        undo = undo_of(drafts, tab)
        assert undo is not None
        assert (undo["draft_id"], undo["revision"], undo["reply_id"]) == (after["draft_id"], after["revision"], "r1")
        assert "agent note" in str(undo["summary"]) and "Brighter" in str(undo["summary"])

        reopened = Drafts(tmp_path, Tabs(tmp_path), drafts.workspaces, drafts.client)
        assert undo_of(reopened, tab) == undo
        await reopened.edit("undo_edit", tab, undo_args(reopened, tab))
        restored = stored(reopened, tab)
        assert (restored["context"], restored["summary"]) == ("operator note", None)
        assert (restored["draft_id"], restored["revision"]) == (saved["draft_id"], after["revision"] + 1)
        assert undo_of(reopened, tab) is None
        with pytest.raises(InvalidAction):
            await reopened.edit("undo_edit", tab, undo_args(reopened, tab))

    asyncio.run(scenario())


def test_an_operator_edit_retires_undo_and_keeps_both_drafts_intact(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, _, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)
        drafts.agent_save(tab, {"context": "agent"}, shown["draft_id"], 1, "r1")
        stale = undo_args(drafts, tab)
        agent_draft = stored(drafts, tab)
        await drafts.edit("save", tab, {"draft": {**agent_draft, "context": "newer typing"}})
        assert undo_of(drafts, tab) is None
        with pytest.raises(InvalidAction):
            await drafts.edit("undo_edit", tab, stale)
        assert stored(drafts, tab)["context"] == "newer typing"

    asyncio.run(scenario())


def test_undo_with_a_superseded_revision_is_refused_and_a_later_reply_replaces_it(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, _, tab = make(tmp_path)
        shown = await open_draft(drafts, tab)
        drafts.agent_save(tab, {"context": "first reply"}, shown["draft_id"], 1, "r1")
        first = undo_args(drafts, tab)
        drafts.agent_save(tab, {"context": "second reply"}, first["draft_id"], first["revision"], "r2")
        with pytest.raises(InvalidAction):
            await drafts.edit("undo_edit", tab, first)
        await drafts.edit("undo_edit", tab, undo_args(drafts, tab))
        assert stored(drafts, tab)["context"] == "first reply"

    asyncio.run(scenario())


def test_undoing_an_agent_created_draft_removes_it_and_cancel_or_approval_retires_undo(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        drafts.agent_save(tab, {"context": "from nothing"}, None, None, "r1")
        assert undo_of(drafts, tab) is not None
        await drafts.edit("undo_edit", tab, undo_args(drafts, tab))
        assert drafts.tabs.get(tab)["draft"] is None

        drafts.agent_save(tab, {"context": "again"}, None, None, "r2")
        await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
        assert client.submitted and undo_of(drafts, tab) is None

    asyncio.run(scenario())


Q1 = {"id": "q1", "type": "boolean", "method": "m", "parameters": {"n": 1}}
S1 = {"id": "s1", "question": "q1", "operation": "fraction", "predicate": {"op": "eq", "value": True}}
RUBRIC: Json = {"questions": [Q1], "summaries": [S1]}
EXTRA = {"id": "q2", "type": "boolean", "method": "m", "parameters": {"n": 2}}


def change(identifier: str, parent: str | None = None, **more: Any) -> Json:
    return {
        "id": identifier,
        "parent": parent,
        "eligible": True,
        "references": [],
        "artifact": "a",
        "rubric": copy.deepcopy(RUBRIC),
        "submission": {"kind": "instruction", "source": {"instruction": "x"}},
        **more,
    }


def project(tmp_path: Path, *changes: Json, client: FakeClient | None = None) -> tuple[Drafts, FakeClient, str]:
    drafts, fake, _ = make(tmp_path, client)
    tabs = drafts.tabs
    drafts.changes = {c["id"]: c for c in changes}
    tabs.refresh(list(changes))
    return drafts, fake, tabs.open(changes[-1]["id"])


def with_rubric(draft: Json, rubric: Json) -> Json:
    return {"draft": {**draft, "rubric": rubric}}


def test_a_continuation_inherits_the_effective_rubric_and_cannot_drop_it(tmp_path: Path) -> None:
    extended = {"questions": [Q1, EXTRA], "summaries": [S1]}
    drafts, _, tab = project(tmp_path, change("c0", evaluation={"effective": extended}))

    async def scenario() -> None:
        shown = await open_draft(drafts, tab)
        assert shown["rubric"] == extended
        added = {**extended, "questions": [Q1, EXTRA, {**EXTRA, "id": "q3"}]}
        await drafts.edit("save", tab, with_rubric(shown, added))
        saved = stored(drafts, tab)
        with pytest.raises(InvalidAction):
            await drafts.edit("save", tab, with_rubric(saved, RUBRIC))
        with pytest.raises(InvalidAction):
            drafts.agent_save(tab, {"rubric": RUBRIC}, saved["draft_id"], saved["revision"])
        assert stored(drafts, tab)["revision"] == saved["revision"]

    asyncio.run(scenario())


def test_approval_refuses_when_extension_records_are_missing(tmp_path: Path) -> None:
    flagged = {"effective": RUBRIC, "warning": "Record x is gone"}
    drafts, client, tab = project(tmp_path, change("c0", evaluation=flagged))

    async def scenario() -> None:
        shown = await open_draft(drafts, tab)
        with pytest.raises(Refused):
            await drafts.edit("submit", tab, {"draft": shown})
        assert client.submitted == []

    asyncio.run(scenario())


def test_fork_copies_an_ordinary_draft_and_moves_a_prepared_capture(tmp_path: Path) -> None:
    drafts, client, tab = project(tmp_path, change("c0"))

    async def scenario() -> None:
        shown = await open_draft(drafts, tab)
        await drafts.edit("fork_draft", tab, {"draft_id": shown["draft_id"], "revision": shown["revision"]})
        branch = drafts.tabs.active
        assert branch != tab
        copied = stored(drafts, branch)
        assert copied["draft_id"] != shown["draft_id"] and copied["context"] == shown["context"]
        assert stored(drafts, tab)["draft_id"] == shown["draft_id"]
        assert drafts.tabs.get(branch)["parent"] == "c0"

        await drafts.edit("save", branch, with_rubric(copied, {"questions": [], "summaries": []}))

        await drafts.edit("cancel", branch, {"draft_id": copied["draft_id"], "revision": 2})
        await drafts.prepare(tab, {"path": "w.json"})
        prepared = stored(drafts, drafts.tabs.active)
        origin = drafts.tabs.active
        await drafts.edit("fork_draft", origin, {"draft_id": prepared["draft_id"], "revision": prepared["revision"]})
        moved = drafts.tabs.active
        holders = [t["id"] for t in drafts.tabs.views() if (t["draft"] or {}).get("review", {}).get("handle") == "h1"]
        assert holders == [moved] and drafts.tabs.get(origin)["draft"] is None
        assert client.discarded == []

    asyncio.run(scenario())


@pytest.mark.parametrize("advanced", [True, False])
def test_workspace_review_splits_from_original_basis_after_other_work(tmp_path: Path, advanced: bool) -> None:
    class Copies(Workspaces):
        def views(self) -> list[Json]:
            return [{"id": "w", "parent": "b", "tab": own, "path": "w.json", "available": True, "rubric": {}}]

    drafts, client, own = make(tmp_path, workspaces=Copies())
    basis: Json = {
        "id": "b",
        "parent": None,
        "eligible": True,
        "artifact": True,
        "outcome": "completed",
        "submission": {"execution": {"inputs": {"image": "override"}}},
    }
    drafts.tabs.accepted(own, "b")
    drafts.tabs.refresh([basis])
    drafts.changes = {"b": basis}

    async def scenario() -> None:
        if advanced:
            drafts.tabs.accepted(own, "c")
            drafts.tabs.refresh([basis, {**basis, "id": "c", "parent": "b"}])
        client.gate = asyncio.Event()
        args = {"workspace": "w", "path": "w.json"}
        task = asyncio.create_task(drafts.prepare(own, args))
        await client.entered.wait()
        if not advanced:
            drafts.agent_save(own, {"context": "agent wrote this"}, None, None)
        client.gate.set()
        await task
        split = drafts.tabs.active
        assert split != own
        shown = stored(drafts, split)
        assert shown["parent"] == "b" and shown["execution"]["inputs"] == {}
        if advanced:
            assert drafts.tabs.get(own)["tip"] == "c"
        else:
            assert stored(drafts, own)["context"] == "agent wrote this"
        for patch in (
            {"workspace": "other"},
            {"source": {"kind": "candidate", "handle": "stolen"}},
            {"prepare_source": {"path": "elsewhere"}},
        ):
            with pytest.raises(InvalidAction):
                await drafts.edit("save", split, {"draft": {**shown, **patch}})
        drafts.tabs.close(split)
        with pytest.raises(InvalidAction):
            await drafts.prepare(own, args)

    asyncio.run(scenario())


def test_source_switch_requires_explicit_displacement_and_reports_the_actual_title(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, _ = make(tmp_path)
        tab = drafts.tabs.open("base")
        drafts.changes = {"base": {"id": "base", "artifact": "base.json"}}
        await open_draft(drafts, tab)

        def reply(identifier: str) -> StudioOperations:
            ops = StudioOperations(
                tab,
                lambda: {"agent_draft": stored(drafts, tab), "changes": list(drafts.changes.values())},
                lambda patch, key, revision: drafts.agent_save(tab, patch, key, revision, identifier),
                lambda path: (b'{"sampler":"a","scheduler":"b","prompt":"c"}', "application/json"),
            )
            ops.briefing({})
            return ops

        sampler = {"op": "replace", "path": "/sampler", "value": "dpmpp_2m"}
        first = {"ops": [sampler], "summary": "Switch sampler"}
        assert not (await reply("one").edit("draft_edits", first)).refused
        shown = stored(drafts, tab)
        await drafts.edit("save", tab, {"draft": {**shown, "execution": execution(3)}})
        drafts, client, tab = make(tmp_path)
        drafts.changes = {"base": {"id": "base", "artifact": "base.json"}}
        scheduler = {"op": "replace", "path": "/scheduler", "value": "karras"}
        prompt = {"op": "replace", "path": "/prompt", "value": "a" * 120}
        second = reply("two")
        await second.edit("draft_edits", {"ops": [scheduler], "summary": "Sampler and scheduler"})
        title = "Sampler, scheduler and prompt"
        saved = await second.edit("draft_edits", {"ops": [prompt], "summary": title})
        assert saved.content["summary"] == title and saved.content["operations"] == 3
        before = stored(drafts, tab)
        assert before["execution"]["count"] == 3
        assert before["source"]["edits"] == [sampler, scheduler, prompt]
        undo = undo_of(drafts, tab)
        third = reply("three")
        instruction = {"text": "Adjust lighting", "summary": "Lighting"}
        refused = await third.edit("draft_instruction", instruction)
        assert refused.refused and refused.decision and third.question == refused.decision
        assert stored(drafts, tab) == before and undo_of(drafts, tab) == undo
        assert (await third.edit("draft_instruction", {**instruction, "replace_source": "edits"})).refused
        assert stored(drafts, tab) == before  # the asking reply is closed; the operator's answer starts the next one
        receipt = await reply("three, answered").edit("draft_instruction", {**instruction, "replace_source": "edits"})
        loss = str(receipt.content["removed"])
        assert "dpmpp_2m" in loss and "/prompt" in loss and prompt["value"] not in loss
        assert receipt.content["summary"] == "Lighting" and receipt.content["operations"] == 0
        assert stored(drafts, tab)["source"] == {"kind": "instruction", "instruction": instruction["text"]}
        await drafts.edit("undo_edit", tab, undo_args(drafts, tab))
        assert stored(drafts, tab)["source"] == before["source"]
        again = await reply("four").edit("draft_instruction", {**instruction, "replace_source": "edits"})
        assert again.content["summary"] == "Lighting"
        await drafts.edit("save", tab, {"draft": {**stored(drafts, tab), "summary": "Mine"}})
        fifth = reply("five")
        refused = await fifth.edit("draft_edits", first)
        assert refused.refused and refused.decision and fifth.question == refused.decision
        converted = await reply("five, answered").edit("draft_edits", {**first, "replace_source": "instruction"})
        assert instruction["text"] in str(converted.content["removed"]) and converted.content["summary"] == "Mine"
        await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
        assert client.submitted[0]["summary"] == "Mine" and client.submitted[0]["source"]["edits"] == [sampler]

    asyncio.run(scenario())


def test_withdrawal_replays_remaining_patch_without_binding_photos_or_submitting_empty_edits(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, _ = make(tmp_path)
        tab = drafts.tabs.open("base")
        drafts.changes = {"base": {"id": "base", "artifact": "base.json"}}
        await drafts.new(tab, "edits", None)
        ops = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab), "changes": list(drafts.changes.values())},
            lambda patch, key, revision: drafts.agent_save(tab, patch, key, revision),
            lambda path: (b"{}", "application/json"),
        )
        ops.briefing({})
        add = {"op": "add", "path": "/item", "value": {"size": 1}}
        resize = {"op": "replace", "path": "/item/size", "value": 2}
        edits = [add, resize, {**resize, "value": 3}]
        assert not (await ops.edit("draft_edits", {"ops": edits, "summary": "Add and resize"})).refused
        ops.briefing({"a1": "inputs/photo.jpg"})
        before = stored(drafts, tab)
        for index in (0, 3):
            refused = await ops.edit("withdraw_edit", {"index": index, "summary": "Resize"})
            assert refused.refused and str(refused.content["message"]).startswith("Fix:")
            assert stored(drafts, tab) == before
        removed = await ops.edit("withdraw_edit", {"index": 1, "summary": "Add and set size to 3"})
        assert removed.content["operations"] == 2
        assert stored(drafts, tab)["source"]["edits"] == [add, edits[2]]
        await ops.edit("withdraw_edit", {"index": 1, "summary": "Add item"})
        await ops.edit("withdraw_edit", {"index": 0})
        empty = stored(drafts, tab)
        assert empty["source"] == {"kind": "edits", "edits": []}
        assert empty["summary"] is None and empty["inputs"] == before["inputs"]
        with pytest.raises(Refused):
            await drafts.edit("submit", tab, {"draft": empty})
        assert not client.submitted
        await drafts.edit("undo_edit", tab, undo_args(drafts, tab))
        assert stored(drafts, tab)["summary"] == "Add item"

    asyncio.run(scenario())


def test_selected_picture_is_only_supplied_by_explicit_request(tmp_path: Path) -> None:
    from trellis_studio.agent.pictures import RunPicture, resolve

    async def scenario() -> None:
        picture = {"path": "out.png", "sample": "s", "media_type": "image/png"}
        changes = [change("first", runs=[{"id": "r", "outputs": [picture]}]), change("tip", "first")]
        drafts, client, tab = project(tmp_path, *changes)
        original = await open_draft(drafts, tab)
        prior = {"original": {"location": "project", "path": "old.png"}}
        await drafts.edit("save", tab, {"draft": {**original, "inputs": prior}})
        ops = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab), "changes": changes},
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (b"image", "image/png"),
        )
        source = RunPicture(kind="output", change="first", run="r", path="out.png")
        ops.briefing({}, resolve({"changes": changes}, [source]))
        assert (await ops.read_attachment({"path": "p1"})).image
        assert not (await ops.edit("draft_instruction", {"text": "Frame the print"})).refused
        assert (await ops.edit("use_input", {"picture": "p1", "name": "original"})).refused
        assert (await ops.edit("use_input", {"picture": "p2", "name": "print"})).refused
        assert stored(drafts, tab)["inputs"] == prior

        result = await ops.edit("use_input", {"picture": "p1", "name": "print"})
        assert not result.refused and result.content["parent"] == "tip"
        assert result.content["inputs"] == ["original", "print"]
        await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
        request = client.submitted[0]
        assert request["inputs"] == {**prior, "print": {"location": "project", "path": "out.png"}}
        assert request["parent"] == "tip" and request["execution"] == original["execution"]

    asyncio.run(scenario())


def test_agent_cannot_remove_an_inherited_check_by_retrying(tmp_path: Path) -> None:
    drafts, _, tab = project(tmp_path, change("c0"))

    async def scenario() -> None:
        await open_draft(drafts, tab)
        ops = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab)},
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (b"", "text/plain"),
        )
        ops.briefing({})
        blocked = await ops.edit("remove_question", {"id": Q1["id"]})
        assert blocked.refused and "New branch" in str(blocked.content["message"])
        assert blocked.decision is None and ops.question is None
        assert stored(drafts, tab)["rubric"] == RUBRIC

    asyncio.run(scenario())


def test_capture_accepts_upload_and_existing_input_without_guessing_names_or_confirming_seeds(tmp_path: Path) -> None:
    loose = {"location": "external", "path": "/photos/photo.png"}
    review = {
        "handle": "capture",
        "controls": {
            "images": {"17": "17", "12": "portrait", "7": "copy"},
            "randomness": [{"path": "/1/seed", "policy": "fixed"}],
        },
        "inputs": {},
        "unresolved": [{"field": f"inputs.{name}", "message": "Choose a photo."} for name in ("17", "portrait", "copy")]
        + [{"field": "controls.randomness.0.policy", "message": "Choose policy."}],
    }

    async def scenario() -> None:
        drafts, client, tab = make(tmp_path, FakeClient(review))
        await drafts.edit("prepare", tab, {"path": "a.json"})
        capture = stored(drafts, tab)
        await drafts.edit("save", tab, {"draft": {**capture, "inputs": {"photo": loose}}})
        listed = {"u1a": "uploads/1a/photo.png", "u2b": "uploads/2b/photo.png"}
        ops = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab)},
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (b"image", "image/png"),
            lambda: listed,
        )
        briefing = ops.briefing({})
        assert briefing["draft"]["missing_images"] == ["17", "copy", "portrait"]
        assert (await ops.edit("use_input", {"picture": "u2b", "name": "17"})).refused
        page = await ops.read_draft({"uploads_from": 0})
        assert page.content["uploads"] == {"u1a": "photo.png", "u2b": "photo.png"}
        assert (await ops.read_attachment({"path": "u1a"})).refused
        assert (await ops.read_attachment({"path": listed["u1a"]})).refused
        assert (await ops.edit("use_input", {"picture": "u2b", "name": "photo"})).refused
        assert not (await ops.edit("use_input", {"picture": "u2b", "name": "17"})).refused
        assert not (await ops.edit("use_input", {"from_input": "photo", "name": "portrait"})).refused
        assert not (await ops.edit("use_input", {"from_input": "portrait", "name": "copy"})).refused
        assert (await ops.edit("use_input", {"picture": "u1a", "name": "17"})).refused
        saved = stored(drafts, tab)
        assert saved["inputs"] == {
            "17": {"location": "project", "path": listed["u2b"]},
            "portrait": loose,
            "copy": loose,
        }
        assert saved["source"] == capture["source"] and saved["review"] == review
        with pytest.raises(Refused) as blocked:
            await drafts.edit("submit", tab, {"draft": saved})
        assert [e["field"] for e in blocked.value.errors] == ["controls.randomness.0.policy"]
        assert not client.submitted

    asyncio.run(scenario())


def test_exact_approval_caps_empty_variation_without_changing_instruction_defaults(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        drafts.defaults = {"count": 4}
        drafts.changes["basis"] = {"id": "basis", "effective_controls": {"randomness": []}}
        assert drafts.fresh("basis", "instruction")["execution"]["count"] == 4
        tab = drafts.tabs.open("basis", tab)
        exact = drafts.fresh("basis", "edits")
        assert exact["execution"]["count"] == 1
        opened = await open_draft(drafts, tab)
        exact["source"]["edits"] = [{"path": "n.value", "value": 2}]
        await drafts.edit("save", tab, {"draft": {**opened, **exact, "execution": execution(4)}})
        await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
        assert client.submitted[0]["execution"]["count"] == 1

    asyncio.run(scenario())


def test_an_occupied_input_is_replaced_only_by_naming_its_file_and_the_receipt_shows_effective_files(
    tmp_path: Path,
) -> None:
    old = {"location": "project", "path": "uploads/a/old.mp4"}
    review = {"handle": "capture", "controls": {"images": {"5": "film"}, "randomness": []}, "inputs": {}}
    review["unresolved"] = []

    async def scenario() -> None:
        drafts, client, tab = make(tmp_path, FakeClient(review))
        await drafts.edit("prepare", tab, {"path": "a.json"})
        capture = stored(drafts, tab)
        await drafts.edit("save", tab, {"draft": {**capture, "inputs": {"film": old}}})
        listed = {"u1": "uploads/b/new.mp4"}
        ops = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab)},
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (b"image", "image/png"),
            lambda: listed,
        )
        shown = ops.briefing({})["draft"]
        assert shown["input_files"]["film"] == {"build": old["path"], "render_override": None, "effective": old["path"]}
        await ops.read_draft({"uploads_from": 0})

        unnamed = await ops.edit("use_input", {"picture": "u1", "name": "film"})
        assert unnamed.refused and old["path"] in str(unnamed.content["message"])
        stale = await ops.edit("use_input", {"picture": "u1", "name": "film", "replaces": "uploads/z/other.mp4"})
        assert stale.refused and old["path"] in str(stale.content["message"])
        assert (await ops.edit("use_input", {"picture": "u1", "name": "stray"})).refused
        assert stored(drafts, tab)["inputs"] == {"film": old}

        result = await ops.edit("use_input", {"picture": "u1", "name": "film", "replaces": old["path"]})
        assert not result.refused and "warning" not in result.content
        assert result.content["files"] == {
            "film": {
                "before": {"build": old["path"], "render_override": None, "effective": old["path"]},
                "after": {"build": listed["u1"], "render_override": None, "effective": listed["u1"]},
            }
        }
        await drafts.edit("undo_edit", tab, undo_args(drafts, tab))
        assert stored(drafts, tab)["inputs"] == {"film": old}
        assert stored(drafts, tab)["execution"] == capture["execution"]
        ops.briefing({})
        await ops.read_draft({"uploads_from": 0})
        reapplied = await ops.edit("use_input", {"picture": "u1", "name": "film", "replaces": old["path"]})
        assert not reapplied.refused
        await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
        assert client.submitted[0]["inputs"] == {"film": {"location": "project", "path": listed["u1"]}}
        assert client.submitted[0]["execution"] == capture["execution"]

    asyncio.run(scenario())


def test_replacing_a_build_input_leaves_a_render_override_and_flags_it(tmp_path: Path) -> None:
    old = {"location": "project", "path": "uploads/a/old.mp4"}
    kept = {"location": "project", "path": "uploads/c/kept.mp4"}
    review = {"handle": "capture", "controls": {"images": {"5": "film"}, "randomness": []}, "inputs": {}}
    review["unresolved"] = []

    async def scenario() -> None:
        drafts, _, tab = make(tmp_path, FakeClient(review))
        await drafts.edit("prepare", tab, {"path": "a.json"})
        capture = stored(drafts, tab)
        override = {"count": 1, "inputs": {"film": kept}, "scoring": "original"}
        await drafts.edit("save", tab, {"draft": {**capture, "inputs": {"film": old}, "execution": override}})
        ops = StudioOperations(
            tab,
            lambda: {"agent_draft": stored(drafts, tab)},
            lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
            lambda path: (b"image", "image/png"),
            lambda: {"u1": "uploads/b/new.mp4"},
        )
        ops.briefing({})
        await ops.read_draft({"uploads_from": 0})
        result = await ops.edit("use_input", {"picture": "u1", "name": "film", "replaces": old["path"]})
        files: Any = result.content["files"]
        assert files["film"]["after"] == {
            "build": "uploads/b/new.mp4",
            "render_override": kept["path"],
            "effective": kept["path"],
        }
        assert "film" in str(result.content["warning"])
        assert stored(drafts, tab)["execution"] == override
        await drafts.edit("undo_edit", tab, undo_args(drafts, tab))
        assert stored(drafts, tab)["inputs"] == {"film": old}

    asyncio.run(scenario())


def _ops(drafts: Drafts, tab: str, listed: dict[str, str]) -> StudioOperations:
    return StudioOperations(
        tab,
        lambda: {"agent_draft": stored(drafts, tab)},
        lambda patch, identifier, revision: drafts.agent_save(tab, patch, identifier, revision),
        lambda path: (b"image", "image/png"),
        lambda: listed,
    )


def test_a_review_supplied_file_is_named_as_the_before_of_a_replacement_and_an_override_is_flagged(
    tmp_path: Path,
) -> None:
    old = {"location": "project", "path": "uploads/a/old.mp4"}
    kept = {"location": "project", "path": "uploads/c/kept.mp4"}
    review = {"handle": "capture", "controls": {"images": {"5": "film"}, "randomness": []}, "inputs": {"film": old}}
    review["unresolved"] = []

    async def scenario() -> None:
        drafts, _, tab = make(tmp_path, FakeClient(review))
        await drafts.edit("prepare", tab, {"path": "a.json"})
        capture = stored(drafts, tab)
        override = {"count": 1, "inputs": {"film": kept}, "scoring": "original"}
        await drafts.edit("save", tab, {"draft": {**capture, "inputs": {}, "execution": override}})
        ops = _ops(drafts, tab, {"u1": "uploads/b/new.mp4"})
        assert ops.briefing({})["draft"]["input_files"]["film"]["build"] == old["path"]
        await ops.read_draft({"uploads_from": 0})
        result = await ops.edit("use_input", {"picture": "u1", "name": "film", "replaces": old["path"]})
        assert not result.refused
        files: Any = result.content["files"]
        assert files["film"] == {
            "before": {"build": old["path"], "render_override": kept["path"], "effective": kept["path"]},
            "after": {"build": "uploads/b/new.mp4", "render_override": kept["path"], "effective": kept["path"]},
        }
        assert "warning" in result.content
        saved = str(result.content["saved"])
        assert all(name in saved for name in ("old.mp4", "new.mp4", "kept.mp4"))

    asyncio.run(scenario())


def test_an_ordinary_draft_shows_populated_input_files_and_replaces_a_video_through_approval(tmp_path: Path) -> None:
    old = {"location": "project", "path": "uploads/a/old.mp4"}
    kept = {"location": "project", "path": "uploads/c/kept.mp4"}

    async def scenario() -> None:
        drafts, client, tab = make(tmp_path)
        opened = await open_draft(drafts, tab)
        controls = {"images": {"5": "film"}, "randomness": []}
        override = {**execution(1), "inputs": {"film": kept}}
        ordinary = {**opened, "controls": controls, "inputs": {"film": old}, "execution": override}
        await drafts.edit("save", tab, {"draft": ordinary})
        ops = _ops(drafts, tab, {"u1": "uploads/b/new.mp4"})
        shown = ops.briefing({})["draft"]
        assert shown["input_files"] == {
            "film": {"build": old["path"], "render_override": kept["path"], "effective": kept["path"]}
        }
        await ops.read_draft({"uploads_from": 0})
        result = await ops.edit("use_input", {"picture": "u1", "name": "film", "replaces": old["path"]})
        assert not result.refused
        files: Any = result.content["files"]
        assert files["film"]["before"]["build"] == old["path"]
        assert files["film"]["after"]["build"] == "uploads/b/new.mp4"
        assert "warning" in result.content
        await drafts.edit("save", tab, {"draft": {**stored(drafts, tab), "execution": {**override, "inputs": {}}}})
        await drafts.edit("submit", tab, {"draft": stored(drafts, tab)})
        assert client.submitted[0]["inputs"] == {"film": {"location": "project", "path": "uploads/b/new.mp4"}}

    asyncio.run(scenario())


def test_an_ordinary_draft_without_files_shows_no_input_files(tmp_path: Path) -> None:
    async def scenario() -> None:
        drafts, _, tab = make(tmp_path)
        await open_draft(drafts, tab)
        assert "input_files" not in _ops(drafts, tab, {}).briefing({})["draft"]

    asyncio.run(scenario())
