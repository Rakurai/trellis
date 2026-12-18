"""Project text sent from Integration or a fork reaches the Studio Agent runtime as written and reopens as written,
and a fork inherits its source's conversation only up to the recorded position (project-content R1). Real
routes and real Git, the engine a substitute process and the runtime a fake. Only synthetic text and files.

The project's state directory also holds an unrelated synthetic file. Sending and reopening leave it untouched.
"""

from pathlib import Path
from typing import Any

import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from fake_agent import FakeAgent
from fork_support import finish_attempt, fork_converse, fork_entries, history_of, post_fork, state_dir
from position_support import converse
from thread_support import THREAD

TEXTS = [
    "Use the checkpoint named lighthouse-v2 and keep the seed at 424242.",
    "My notes say token=sk-synthetic-0000-aaaa-bbbb-cccc, a made-up string, and Password: not-a-real-password.",
    "First line\n\nSecond line — with ünïcode ✓ and {braces} and <angle> brackets",
]
UNRELATED_FILE = "unrelated-notes.bin"
UNRELATED_CONTENT = b"\x00 synthetic bytes that are not any message \xff"


def leave_unrelated_file(project: Path) -> Path:
    path = state_dir(project) / UNRELATED_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(UNRELATED_CONTENT)
    return path


def operator_texts(entries: list[dict[str, Any]]) -> list[object]:
    return [entry["text"] for entry in entries if entry["kind"] == "operator"]


@pytest.mark.parametrize("text", TEXTS, ids=["plain", "credential-shaped", "multiline"])
def test_integration_text_reaches_the_runtime_as_written_and_reopens_as_written(
    baseline: BaselineProject, engine: SubstituteEngine, text: str
) -> None:
    unrelated = leave_unrelated_file(baseline.path)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        accepted = studio.post(f"{THREAD}/messages", json={"text": text})
        assert accepted.status_code == 202, accepted.text
        reply = agent.reply(1)
        assert agent.requests[0].text == text
        reply.emit("Noted.")
        reply.complete()
        wait_until(lambda: studio.get(THREAD).json()["entries"][-1]["state"] == "completed", "the reply to complete")
        assert operator_texts(studio.get(THREAD).json()["entries"]) == [text]

    with open_studio(baseline.path, engine, agent=FakeAgent()) as reopened:
        entries = reopened.get(THREAD).json()["entries"]
        assert [(entry["kind"], entry["text"]) for entry in entries] == [("operator", text), ("agent", "Noted.")]
    assert unrelated.read_bytes() == UNRELATED_CONTENT


def test_a_fork_sends_its_text_as_written_and_inherits_the_conversation_only_to_the_recorded_position(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    unrelated = leave_unrelated_file(baseline.path)
    inherited, after_the_result, forks_own = TEXTS
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        version = baseline.commit()
        converse(studio, agent, 1, inherited, "Brighter it is.")
        attempt = finish_attempt(studio, engine, version)
        converse(studio, agent, 2, after_the_result, "Noted.")
        fork_id = str(post_fork(studio, "request-0001", attempt).json()["fork_id"])

        fork_converse(studio, agent, fork_id, 3, forks_own, "Red it is.")

        sent = agent.requests[2]
        assert sent.text == forks_own
        assert history_of(sent) == [("operator", inherited), ("agent", "Brighter it is.", False, ())]
        assert operator_texts(fork_entries(studio, fork_id)) == [inherited, forks_own]

    with open_studio(baseline.path, engine, agent=FakeAgent()) as reopened:
        assert operator_texts(fork_entries(reopened, fork_id)) == [inherited, forks_own]
    assert unrelated.read_bytes() == UNRELATED_CONTENT
