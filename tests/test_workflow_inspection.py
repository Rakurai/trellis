"""Studio can see effective inputs alongside the same workflow it can patch."""

import asyncio
import json
from typing import Any

import pytest

from trellis_studio.agent import studio_operations
from trellis_studio.agent.studio_operations import StudioOperations


def test_inspection_uses_the_requested_workflow_and_distinguishes_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    class Inspector:
        async def inspect_workflow(self, settings: Any, graph: Any, controls: Any, inputs: Any) -> str:
            return json.dumps([graph["image"], controls["slot"], inputs])

    monkeypatch.setattr(studio_operations, "load", lambda name: Inspector())
    draft = {
        "parent": "base",
        "source": {"kind": "edits", "edits": [{"op": "replace", "path": "/image", "value": "edited"}]},
        "controls": {"slot": "photo"},
        "inputs": {"photo": {"path": "uploads/first.jpg"}},
        "execution": {"inputs": {"photo": [{"path": "uploads/second.jpg"}]}},
    }
    state = {
        "project": {"adapter": "example", "settings": {}},
        "agent_draft": draft,
        "changes": [
            {
                "id": "base",
                "artifact": "base.json",
                "effective_controls": {"slot": "old"},
                "submission": {"inputs": {"old": {"path": "original/before.jpg"}}},
            }
        ],
    }
    tool = StudioOperations("t", lambda: state, lambda *_: None, lambda _: (b'{"image":"example"}', "application/json"))
    tool.briefing({})
    current = asyncio.run(tool.read_artifact({})).content
    assert current["workflow"] == {"image": "edited"}
    assert json.loads(str(current["inspection"])) == ["edited", "photo", {"photo": ["second.jpg"]}]
    assert current["render_overrides"] == {"photo": {"build": "first.jpg", "render": ["second.jpg"]}}
    base = asyncio.run(tool.read_artifact({"id": "base"})).content
    assert json.loads(str(base["inspection"])) == ["example", "old", {"old": "before.jpg"}]
    assert "render_overrides" not in base


def test_capture_still_pages_when_inspection_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    class Inspector:
        async def inspect_workflow(self, settings: Any, graph: Any, controls: Any, inputs: Any) -> str:
            calls.append(inputs)
            raise OSError("unavailable")

    monkeypatch.setattr(studio_operations, "load", lambda name: Inspector())
    text = json.dumps({"padding": "a" * 6050})
    state = {
        "project": {"adapter": "example", "settings": {}},
        "agent_draft": {
            "source": {"kind": "import"},
            "review": {"artifact": "captured.json", "inputs": {"photo": {"path": "uploads/a.png"}}},
        },
    }
    tool = StudioOperations("t", lambda: state, lambda *_: None, lambda _: (text.encode(), "application/json"))
    tool.briefing({})
    first = asyncio.run(tool.read_artifact({})).content
    last = asyncio.run(tool.read_artifact({"offset": first["next_offset"]})).content
    assert str(first["text"]) + str(last["text"]) == text
    assert calls == [{"photo": "a.png"}]
