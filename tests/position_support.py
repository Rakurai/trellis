"""Helpers for the conversation position and trusted-content tests: conversing through the real thread with the fake
agent, and reading the thread's revision from its route."""

from fastapi.testclient import TestClient

from baseline_support import wait_until
from fake_agent import FakeAgent

THREAD = "/api/project/conversations/integration"
EMPTY = {"kind": "empty"}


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
