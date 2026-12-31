"""A reply starts only on the draft basis the operator saw, however a refresh moves it while the send is under way."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from trellis_studio.agent.operations import OperationResult
from trellis_studio.agent.runtime import AgentReply, Completed, Interrupted, ReplyEvent, ReplyRequest
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.errors import InvalidAction
from trellis_studio.thread import AgentEntry, Thread, ThreadRecord


class _Agent:
    def __init__(self) -> None:
        self.requests: list[ReplyRequest] = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.stopped = False
        self.finished = asyncio.Event()

    async def start_reply(self, request: ReplyRequest) -> AgentReply:
        task = asyncio.current_task()
        assert task
        task.add_done_callback(lambda _: self.finished.set())
        self.requests.append(request)
        self.started.set()
        return self

    async def events(self) -> AsyncIterator[ReplyEvent]:
        await self.release.wait()
        yield Interrupted() if self.stopped else Completed()

    async def interrupt(self) -> None:
        self.stopped = True
        self.release.set()


class _Tab:
    """A tab whose draft parent a refresh can move; `moves` is applied when the thread awaits its session."""

    def __init__(self, tmp_path: Path, parent: str | None) -> None:
        self.parent = parent
        self.moves: tuple[str | None] | None = None
        self.agent = _Agent()
        self.operations: list[StudioOperations] = []
        self.saved: list[dict[str, Any]] = []
        self.directory = tmp_path / "thread"
        self.agent_directory = tmp_path / "agent"

    def draft(self) -> dict[str, Any]:
        return {"agent_draft": {"parent": self.parent, "inputs": {}, "source": {"kind": "instruction"}}}

    def thread(self) -> Thread:
        def operations() -> StudioOperations:
            ops = StudioOperations("t", self.draft, lambda patch, *_: self.saved.append(patch), lambda path: (b"", ""))
            self.operations.append(ops)
            return ops

        tab = self

        class Refreshed(Thread):
            async def _session(self) -> ThreadRecord:
                session = await super()._session()
                if tab.moves is not None:
                    (tab.parent,), tab.moves = tab.moves, None
                return session

        return Refreshed(self.directory, self.agent_directory, self.agent, operations, branch="t")


@pytest.mark.parametrize(("shown", "actual", "moved_to"), [("B", "B", "C"), (None, None, "B"), ("B", "B", None)])
def test_a_refresh_during_send_refuses_without_recording_anything(
    tmp_path: Path, shown: str | None, actual: str | None, moved_to: str | None
) -> None:
    tab = _Tab(tmp_path, actual)
    tab.moves = (moved_to,)

    async def scenario() -> None:
        thread = tab.thread()
        with pytest.raises(InvalidAction):
            await thread.send("Warmer", [], basis=shown)
        assert (await thread.view()).entries == []
        await thread.close()
        assert (await tab.thread().view()).entries == []

    asyncio.run(scenario())

    assert tab.agent.requests == []


def test_a_matching_basis_is_recorded_and_the_reply_keeps_that_basis_after_a_later_refresh(tmp_path: Path) -> None:
    tab = _Tab(tmp_path, "B")

    async def scenario() -> list[OperationResult]:
        thread = tab.thread()
        await thread.send("Warmer", [], basis="B")
        await asyncio.wait_for(tab.agent.started.wait(), 2)
        tab.parent = "C"
        ops = tab.operations[0]
        results = [
            await ops.read_draft({}),
            await ops.read_artifact({}),
            await ops.edit("draft_instruction", {"text": "warmer"}),
        ]
        await thread.close()
        reopened = await tab.thread().view()
        assert [entry.kind for entry in reopened.entries] == ["operator", "agent"]
        return results

    results = asyncio.run(scenario())

    assert all(result.refused and "basis changed" in str(result.content["message"]) for result in results)
    assert tab.saved == []
    assert tab.agent.requests[0].briefing["draft"]["parent"] == "B"


def test_pending_edits_raise_a_visible_choice_before_studio_replies(tmp_path: Path) -> None:
    class PendingEdits(_Tab):
        def draft(self) -> dict[str, Any]:
            source = {"kind": "edits", "edits": [{"op": "remove", "path": "/node"}]}
            return {"agent_draft": {"parent": self.parent, "inputs": {}, "source": source}}

    tab = PendingEdits(tmp_path, "B")

    async def scenario() -> None:
        thread = tab.thread()
        accepted = await thread.send("Warmer", [], basis="B")
        await asyncio.wait_for(tab.agent.started.wait(), 2)
        result = await tab.agent.requests[0].operations.edit("draft_instruction", {"text": "warmer"})
        live = (await thread.view()).entries[-1]
        assert result.refused and not tab.saved
        assert isinstance(live, AgentEntry) and live.text == ""
        assert live.question and "pending exact edits" in live.question
        await thread.stop(accepted.reply_id)
        await asyncio.wait_for(tab.agent.finished.wait(), 2)
        await thread.close()
        reopened = tab.thread()
        stopped = (await reopened.view()).entries[-1]
        assert isinstance(stopped, AgentEntry) and stopped.question == live.question
        tab.agent.started.clear()
        await reopened.send("Keep them", [], basis="B")
        await asyncio.wait_for(tab.agent.started.wait(), 2)
        assert [turn.text for turn in tab.agent.requests[-1].history] == ["Warmer"]
        await reopened.close()

    asyncio.run(scenario())
