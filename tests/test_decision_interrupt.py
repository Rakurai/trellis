"""A choice only the operator can make ends the reply at once and stays with the conversation.

The agent runtime is replaced at its boundary. The thread, its turn log and the Studio operations are real."""

import asyncio
import threading
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from trellis_studio.agent.operations import OperationResult
from trellis_studio.agent.runtime import (
    AgentReply,
    Completed,
    Failed,
    FailureKind,
    Interrupted,
    ReplyEvent,
    ReplyRequest,
    TextDelta,
)
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.thread import AgentEntry, OperatorEntry, ReplyState, Thread

PENDING = [{"op": "remove", "path": "/x"}]
SWITCH = {"text": "warmer"}
LIMIT = "Studio reached its turn limit."


class _Agent:
    """Ends its reply when released, or when an interrupt succeeds and `honors` it."""

    def __init__(self, script: Sequence[ReplyEvent] = (), *, honors: bool = True, failing_interrupts: int = 0) -> None:
        self.script, self.honors, self.failing_interrupts = script, honors, failing_interrupts
        self.requests: list[ReplyRequest] = []
        self.started, self.interrupted, self.release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        self.finished = asyncio.Event()
        self.interrupts = 0

    async def start_reply(self, request: ReplyRequest) -> AgentReply:
        task = asyncio.current_task()
        assert task
        task.add_done_callback(lambda _: self.finished.set())
        self.requests.append(request)
        self.started.set()
        return self

    async def events(self) -> AsyncIterator[ReplyEvent]:
        await self.release.wait()
        for event in self.script or [Interrupted() if self.interrupts else Completed()]:
            yield event

    async def interrupt(self) -> None:
        self.interrupts += 1
        self.interrupted.set()
        if self.interrupts <= self.failing_interrupts:
            raise RuntimeError("The runtime could not interrupt.")
        if self.honors:
            self.release.set()

    def next_reply(self) -> None:
        for event in (self.started, self.interrupted, self.finished):
            event.clear()
        self.interrupts = 0


class _Tab:
    def __init__(self, tmp_path: Path, agent: _Agent, source: dict[str, Any] | None = None) -> None:
        self.agent = agent
        self.saved: list[dict[str, Any]] = []
        self.reading = threading.Event()
        self.gate = threading.Event()
        self.gate.set()
        self.save_error = False
        self.directory, self.agent_directory = tmp_path / "thread", tmp_path / "agent"
        self.draft: dict[str, Any] = {
            "parent": "B",
            "inputs": {},
            "references": [],
            "controls": {"frozen": ["/frozen"]},
            "source": source or {"kind": "edits", "edits": PENDING},
        }

    def snapshot(self) -> dict[str, Any]:
        return {"agent_draft": self.draft, "changes": [{"id": "B", "artifact": "b.json"}]}

    def read(self, path: str) -> tuple[bytes, str]:
        self.reading.set()
        self.gate.wait(2)
        return b'{"node": 1, "x": 1, "frozen": 1}', "application/json"

    def thread(self) -> Thread:
        def save(patch: dict[str, Any], draft_id: str | None, revision: int | None) -> None:
            if self.save_error:
                raise RuntimeError("The draft store is unavailable.")
            self.saved.append(patch)
            self.draft = {**self.draft, **patch}
            thread.edited(thread.reply_id or "", "Warmer edits")

        def operations() -> StudioOperations:
            return StudioOperations("t", self.snapshot, save, self.read)

        thread = Thread(self.directory, self.agent_directory, self.agent, operations, branch="t")
        return thread


async def _ended(tab: _Tab) -> None:
    await asyncio.wait_for(tab.agent.finished.wait(), 2)


async def _last(thread: Thread) -> AgentEntry:
    entry = (await thread.view()).entries[-1]
    assert isinstance(entry, AgentEntry)
    return entry


async def _ask(tab: _Tab, thread: Thread) -> tuple[StudioOperations, OperationResult]:
    await thread.send("Warmer", [], basis="B")
    await asyncio.wait_for(tab.agent.started.wait(), 2)
    ops = tab.agent.requests[-1].operations
    assert isinstance(ops, StudioOperations)
    return ops, await ops.edit("draft_instruction", SWITCH)


@pytest.mark.parametrize(
    ("agent", "state", "text"),
    [
        (_Agent(), ReplyState.COMPLETED, ""),
        (_Agent([TextDelta("Switching now."), Completed()], honors=False), ReplyState.COMPLETED, "Switching now."),
        (_Agent([Failed(FailureKind.REPLY_FAILED, LIMIT)], honors=False), ReplyState.FAILED, ""),
        (_Agent([Completed()], honors=False, failing_interrupts=1), ReplyState.COMPLETED, ""),
    ],
    ids=["interrupted", "late text", "limit", "interrupt fails"],
)
def test_the_question_ends_the_reply_once_and_survives_reopening_however_the_runtime_ends(
    tmp_path: Path, agent: _Agent, state: ReplyState, text: str
) -> None:
    tab = _Tab(tmp_path, agent)

    async def scenario() -> None:
        thread = tab.thread()
        ops, asked = await _ask(tab, thread)
        assert asked.refused and asked.decision and "pending exact edits" in asked.decision
        assert (await ops.edit("draft_context", {"add": "more"})).refused  # admission closed immediately
        await asyncio.wait_for(agent.interrupted.wait(), 2)
        agent.release.set()
        await _ended(tab)
        assert agent.interrupts == 1 and tab.saved == []
        for view in (await thread.view(), await _closed_and_reopened(tab, thread)):
            operator, answer = view.entries
            assert isinstance(operator, OperatorEntry) and isinstance(answer, AgentEntry)
            assert (answer.question, answer.state, answer.text) == (asked.decision, state, text)
            assert (answer.failure.detail if answer.failure else None) == (
                LIMIT if state is ReplyState.FAILED else None
            )
        agent.next_reply()
        reopened = tab.thread()
        await reopened.send("Keep them", [], basis="B")
        await _ended(tab)
        # The answer reaches the next reply with the question, and the question stays on its own reply.
        assert agent.requests[-1].question == asked.decision and agent.requests[-1].text == "Keep them"
        entries = (await reopened.view()).entries
        assert [e.kind for e in entries] == ["operator", "agent", "operator", "agent"]
        first, second = entries[1], entries[3]
        assert isinstance(first, AgentEntry) and isinstance(second, AgentEntry)
        assert first.question == asked.decision and second.question is None
        await reopened.close()

    asyncio.run(scenario())


async def _closed_and_reopened(tab: _Tab, thread: Thread) -> Any:
    await thread.close()
    return await tab.thread().view()


def test_a_failed_interrupt_leaves_manual_stop_distinct_and_keeps_the_question(tmp_path: Path) -> None:
    agent = _Agent(honors=True, failing_interrupts=1)
    tab = _Tab(tmp_path, agent)

    async def scenario() -> None:
        thread = tab.thread()
        _, asked = await _ask(tab, thread)
        await asyncio.wait_for(agent.interrupted.wait(), 2)
        assert (await _last(thread)).state is ReplyState.STREAMING  # the question alone is not a Stop
        await thread.stop((await _last(thread)).id)
        await _ended(tab)
        answer = await _last(thread)
        assert (answer.state, answer.question, agent.interrupts) == (ReplyState.STOPPED, asked.decision, 2)
        await thread.close()

    asyncio.run(scenario())


def test_an_admitted_write_finishes_and_keeps_its_edit_and_undo_summary_when_the_question_is_raised(
    tmp_path: Path,
) -> None:
    agent = _Agent()
    tab = _Tab(tmp_path, agent)
    tab.gate.clear()

    async def scenario() -> None:
        thread = tab.thread()
        await thread.send("Warmer", [], basis="B")
        await asyncio.wait_for(agent.started.wait(), 2)
        ops = agent.requests[0].operations
        edit = asyncio.create_task(ops.edit("withdraw_edit", {"index": 0}))
        assert await asyncio.to_thread(tab.reading.wait, 2)  # the write is admitted and under way
        asked = await ops.edit("draft_instruction", SWITCH)
        await asyncio.wait_for(agent.interrupted.wait(), 2)
        assert not agent.finished.is_set()  # the reply waits for the write
        tab.gate.set()
        saved = await edit
        await _ended(tab)
        assert asked.decision and not saved.refused and len(tab.saved) == 1
        answer = await _last(thread)
        assert tab.draft["source"]["edits"] == []
        assert (answer.question, answer.edit_summary) == (None, "Warmer edits")
        await thread.close()
        reopened = await tab.thread().view()
        assert [(e.question, e.edit_summary) for e in reopened.entries if isinstance(e, AgentEntry)] == [
            (None, "Warmer edits")
        ]

    asyncio.run(scenario())


def test_a_fixable_argument_a_protection_or_a_service_error_never_stops_the_reply(tmp_path: Path) -> None:
    agent = _Agent()
    tab = _Tab(tmp_path, agent)

    async def scenario() -> None:
        thread = tab.thread()
        await thread.send("Warmer", [], basis="B")
        await asyncio.wait_for(agent.started.wait(), 2)
        ops = agent.requests[0].operations
        tab.save_error = True
        refusals = [
            await ops.edit("draft_edits", {"ops": [{"op": "add", "path": "/n"}], "summary": "T"}),
            await ops.edit("draft_edits", {"ops": [{"op": "replace", "path": "/frozen", "value": 1}], "summary": "T"}),
            await ops.edit("draft_context", {"add": "more"}),
        ]
        assert [r.refused and r.decision is None for r in refusals] == [True] * 3
        assert [str(r.content["message"])[:4] for r in refusals][:2] == ["Fix:"] * 2
        assert not str(refusals[2].content["message"]).startswith("Ask:")
        tab.save_error = False
        assert not (await ops.edit("draft_context", {"add": "more"})).refused  # still admitted, nothing latched
        agent.release.set()
        await _ended(tab)
        assert agent.interrupts == 0
        answer = await _last(thread)
        assert (answer.state, answer.question) == (ReplyState.COMPLETED, None)
        await thread.close()

    asyncio.run(scenario())


def test_the_inverse_switch_and_a_reviewed_capture_follow_the_same_rule(tmp_path: Path) -> None:
    async def scenario() -> None:
        instruction = _Tab(tmp_path / "a", _Agent(), {"kind": "instruction", "instruction": "Make it warmer"})
        thread = instruction.thread()
        await thread.send("Exact", [], basis="B")
        await asyncio.wait_for(instruction.agent.started.wait(), 2)
        ops = instruction.agent.requests[0].operations
        edits = {"ops": [{"op": "remove", "path": "/node"}], "summary": "T"}
        asked = await ops.edit("draft_edits", edits)
        assert asked.decision and "builder instruction" in asked.decision
        await thread.close()
        assert (await _last(instruction.thread())).question == asked.decision
        reviewed = _Tab(tmp_path / "b", _Agent(), {"kind": "candidate", "handle": "h"})
        reviewed.draft["review"] = {"handle": "h"}
        thread = reviewed.thread()
        await thread.send("Replace it", [], basis="B")
        await asyncio.wait_for(reviewed.agent.started.wait(), 2)
        ops = reviewed.agent.requests[0].operations
        for consent in (None, "edits"):
            refusal = await ops.edit("draft_instruction", {**SWITCH, "replace_source": consent})
            assert refusal.refused and refusal.decision is None and "use_input" in str(refusal.content["message"])
        await thread.close()

    asyncio.run(scenario())


def test_an_answer_on_a_different_draft_cannot_authorize_replacing_its_pending_edits(tmp_path: Path) -> None:
    tab = _Tab(tmp_path, _Agent())

    async def scenario() -> None:
        thread = tab.thread()
        await _ask(tab, thread)
        await _ended(tab)
        await thread.close()
        tab.draft["draft_id"] = "another"
        tab.agent = _Agent()
        reopened = tab.thread()
        assert (await _last(reopened)).question is None
        await reopened.send("Yes", [], basis="B")
        await asyncio.wait_for(tab.agent.started.wait(), 2)
        request = tab.agent.requests[-1]
        assert request.question is None
        answer = await request.operations.edit("draft_instruction", {**SWITCH, "replace_source": "edits"})
        assert answer.decision and not tab.saved
        await _ended(tab)
        assert (await _last(reopened)).question == answer.decision
        await reopened.close()

    asyncio.run(scenario())
