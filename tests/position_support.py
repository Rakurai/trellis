"""Helpers for the conversation position and trusted-content tests: conversing through the real thread with the fake
agent, reading the thread's revision from its route, and a node type source the test can hold mid-request."""

import asyncio
import threading
from dataclasses import dataclass, field

from fastapi.testclient import TestClient

from baseline_support import wait_until
from fake_agent import FakeAgent
from proposal_support import FakeNodeTypes
from trellis_studio.completeness import NodeTypeAvailability

THREAD = "/api/project/conversations/integration"
EMPTY = {"kind": "empty"}
UNKNOWN = {"kind": "unknown"}


def at_revision(revision: int) -> dict[str, object]:
    return {"kind": "at_revision", "revision": revision}


def thread_revision(studio: TestClient) -> int:
    return int(studio.get(THREAD).json()["revision"])


def converse(studio: TestClient, agent: FakeAgent, number: int, text: str, answer: str = "Understood.") -> None:
    """Send the `number`th message and let its reply stream one chunk and complete. The thread then holds four more
    records: the message, the reply's start, its text and its end."""
    assert studio.post(f"{THREAD}/messages", json={"text": text}).status_code == 202
    reply = agent.reply(number)
    reply.emit(answer)
    reply.complete()
    wait_until(lambda: studio.get(THREAD).json()["entries"][-1]["state"] == "completed", "the reply to complete")


@dataclass
class GatedNodeTypes(FakeNodeTypes):
    """Holds the node type check of a request until the test lets it go, so the test decides what happens between the
    moment a request arrives and the moment it is judged."""

    entered: threading.Event = field(default_factory=threading.Event)
    release: threading.Event = field(default_factory=threading.Event)
    armed: bool = False

    async def installed_node_types(self) -> NodeTypeAvailability:
        if self.armed:
            self.entered.set()
            await asyncio.to_thread(self.release.wait, 30)
        return self.availability
