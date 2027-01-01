"""Exact-edit receipts report the effect of the submitted batch on the workflow, not on earlier pending edits."""

import asyncio
import json
from copy import deepcopy
from typing import Any

from trellis_studio.agent.studio_operations import StudioOperations

WORKFLOW = {"47": {"class": "Node"}, "a/b": {"~": 1}, "flag": True, "n": 1}


def tool(edits: list[dict[str, Any]] | None = None) -> tuple[StudioOperations, dict[str, Any]]:
    draft: dict[str, Any] = {
        "parent": "c1",
        "draft_id": "d",
        "revision": 1,
        "source": {"kind": "edits", "edits": list(edits or [])},
        "controls": {"randomness": [{"path": "/n", "policy": "fixed"}]},
    }

    def save(patch: dict[str, Any], identifier: object, revision: object) -> None:
        draft.update(patch)
        draft["revision"] += 1

    operations = StudioOperations(
        "tab",
        lambda: {
            "agent_draft": deepcopy(draft),
            "changes": [{"id": "c1", "artifact": "w.json"}],
            "description": {"policies": ["fixed", "random", "increment"]},
        },
        save,
        lambda path: (json.dumps(WORKFLOW).encode(), "application/json"),
    )
    operations.briefing({})
    return operations, draft


def submit(operations: StudioOperations, *ops: dict[str, Any]) -> Any:
    return asyncio.run(operations.edit("draft_edits", {"ops": list(ops), "summary": "Change."}))


def test_a_batch_repeating_a_pending_edit_is_saved_as_unchanged() -> None:
    pending = {"op": "replace", "path": "/n", "value": 2}
    operations, draft = tool([pending])
    result = submit(operations, {"op": "replace", "path": "/n", "value": 2})
    assert not result.refused and result.content["workflow_changed"] is False
    assert len(draft["source"]["edits"]) == 2
    assert draft["controls"]["randomness"][0]["policy"] == "fixed"
    assert submit(operations, {"op": "replace", "path": "/n", "value": 2.0}).content["workflow_changed"] is False


def test_a_batch_that_differs_from_pending_edits_is_changed_and_bool_is_not_int() -> None:
    operations, _ = tool([{"op": "replace", "path": "/n", "value": 2}])
    assert submit(operations, {"op": "replace", "path": "/n", "value": 3}).content["workflow_changed"] is True
    operations, _ = tool()
    assert submit(operations, {"op": "replace", "path": "/flag", "value": 1}).content["workflow_changed"] is True
    operations, _ = tool()
    assert submit(operations, {"op": "replace", "path": "/flag", "value": True}).content["workflow_changed"] is False


def test_escaped_pointers_apply_and_a_nested_edit_under_a_missing_parent_is_explained() -> None:
    operations, draft = tool()
    assert submit(operations, {"op": "replace", "path": "/a~1b/~0", "value": 2}).content["workflow_changed"] is True
    failed = submit(
        operations,
        {"op": "replace", "path": "/n", "value": 9},
        {"op": "add", "path": "/48/_meta/title", "value": "SECRET-PAYLOAD"},
    )
    message = str(failed.content["message"])
    assert failed.refused and "source.edits.2" in message and "/48/_meta/title" in message
    assert "parent /48 does not exist" in message and "complete object at /48" in message
    assert "SECRET-PAYLOAD" not in message
    assert len(draft["source"]["edits"]) == 1


def test_invalid_array_index_does_not_suggest_adding_an_object() -> None:
    operations, _ = tool()
    failed = submit(
        operations,
        {"op": "add", "path": "/items", "value": []},
        {"op": "add", "path": "/items/2/name", "value": "item"},
    )
    assert failed.refused and "array index" in str(failed.content["message"])


def test_seed_warning_reflects_final_graph_and_returns_if_a_fix_is_withdrawn() -> None:
    operations, draft = tool()
    control = {"path": "/n", "policy": "increment", "start": 7}
    seeded = asyncio.run(operations.edit("draft_seed", control))
    assert not seeded.refused and "warning" not in seeded.content
    conflict = submit(operations, {"op": "replace", "path": "/n", "value": 8})
    assert not conflict.refused and "/n" in str(conflict.content["warning"])
    assert draft["controls"]["randomness"] == [control]
    corrected = submit(operations, {"op": "replace", "path": "/n", "value": 7})
    assert not corrected.refused and "warning" not in corrected.content
    removed = asyncio.run(operations.edit("withdraw_edit", {"index": 1, "summary": "Keep earlier change."}))
    assert not removed.refused and "warning" in removed.content
    restored = submit(operations, {"op": "replace", "path": "/n", "value": 1})
    assert not restored.refused and "warning" not in restored.content


def test_seed_control_warns_without_rewriting_pending_manual_edit_and_recovers() -> None:
    manual = {"op": "replace", "path": "/n", "value": 9007199254740993}
    operations, draft = tool([manual])
    changed = asyncio.run(operations.edit("draft_seed", {"path": "/n", "policy": "random", "start": 0}))
    assert not changed.refused and "draft_seed" in str(changed.content["warning"])
    assert draft["source"]["edits"] == [manual]
    fixed = asyncio.run(operations.edit("draft_seed", {"path": "/n", "policy": "fixed", "start": manual["value"]}))
    assert not fixed.refused and "warning" not in fixed.content
    assert draft["source"]["edits"] == [manual]
    draft["controls"]["randomness"][0]["start"] = str(manual["value"])
    asyncio.run(operations.read_draft({}))
    saved = submit(operations, {"op": "replace", "path": "/flag", "value": False})
    assert not saved.refused and "warning" not in saved.content
