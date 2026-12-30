"""The project stream survives absent consumers and replaces only the reconnecting producer."""

import asyncio
import json
from collections.abc import AsyncGenerator

from claude_agent_sdk import AssistantMessage, ToolUseBlock
from loam.activity import HISTORY, Event, Message, Snapshot
from loam.client import Client

from trellis_studio.activity import Feed
from trellis_studio.agent.claude_runtime import activity


def test_lagging_browser_rejoins_with_current_reply_and_bounded_history() -> None:
    async def scenario() -> None:
        feed = Feed()
        slow = feed.stream()
        assert json.loads(str((await anext(slow)).data))["items"] == []
        feed.reply("t", "r", "accepted", "Reply started")
        for i in range(HISTORY):
            feed.reply("t", "r", "phase", f"Phase {i}")
        feed.reply("t", "r", "tool", "Latest tool", "detail")
        assert await anext(slow, None) is None
        returning = feed.stream()
        snapshot = json.loads(str((await anext(returning)).data))
        assert snapshot["gap"] and len(snapshot["history"]) == snapshot["history_limit"] == HISTORY
        assert snapshot["history"][0]["label"] == "Phase 1"
        assert snapshot["history"][-1]["label"] == "Latest tool"
        assert snapshot["items"][0]["phase"] == "Latest tool"
        await feed.close()
        assert await anext(returning, None) is None

    asyncio.run(scenario())


def test_loam_replacement_preserves_studio_history_and_scopes() -> None:
    class Service(Client):
        async def stream(self, project: str) -> AsyncGenerator[Message]:
            event = Event(
                id="c",
                root="c",
                change_id="c",
                at="2026-01-10T09:00:01Z",
                label="Change completed",
                kind="completed",
                level="summary",
            )
            yield Snapshot(items=[], history=[event], gap=False)
            yield Snapshot(items=[], history=[event], gap=True)
            await asyncio.Event().wait()

    async def scenario() -> None:
        feed = Feed()
        feed.reply("t", "c", "accepted", "Studio reply started")
        reader = feed.stream()
        initial = json.loads(str((await anext(reader)).data))
        assert initial["loam"] == "connecting"
        feed.start(Service(), "/private/example")
        await anext(reader)
        latest = await anext(reader)
        assert isinstance(latest.data, str)
        assert "/private/example" not in latest.data
        replacement = json.loads(latest.data)
        assert replacement["scope"] == initial["scope"]
        assert replacement["loam"] == "live" and replacement["gap"]
        assert [e["source"] for e in replacement["history"]] == ["Loam", "Studio"]
        assert replacement["items"] == initial["items"]
        await feed.close()
        assert await anext(reader, None) is None

    asyncio.run(scenario())


def test_sdk_reports_only_known_tool_names_without_arguments() -> None:
    message = AssistantMessage(
        content=[
            ToolUseBlock(id="a", name="mcp__trellis__read_draft", input={"text": "private"}),
            ToolUseBlock(id="b", name="private", input={}),
        ],
        model="local",
    )
    details = activity(message)
    assert "read_draft" in details[0].label
    assert "private" not in str(details)
