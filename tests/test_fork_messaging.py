"""Messaging in a fork (slice #184, R1 and the failure part of R6), through real routes and real Git, with the engine a
substitute process and the Studio Agent runtime a fake. No real agent call. The contract is in `fork_support`.

- A message in a fork is recorded in the fork's own log, answered, streamed and stoppable as in the Integration thread:
  one reply at a time per thread, a stop reaches only its own reply, and a fork and the Integration thread, or two
  forks, can each have a reply streaming at once.
- A reply with no end and no live task is partial after a shutdown, and reopening starts no agent.
- An unavailable agent or a failed reply shows the existing wording, keeps the conversation and the proposal, and the
  fork can be messaged again.
- The project event stream names the fork in the `thread` events of its conversation.
"""

from collections.abc import Callable

import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from fake_agent import FakeAgent
from fork_support import (
    FORKS,
    error_of,
    finish_attempt,
    fork_converse,
    fork_directory,
    fork_entries,
    fork_send,
    fork_stop,
    fork_versions,
    forked_after_one_exchange,
    integration_entries,
    integration_log,
    last_reply,
    parent_send,
    parent_stop,
    post_fork,
    refs_of,
    snapshot,
    state_dir,
)
from position_support import converse
from studio_server import Studio
from thread_support import THREAD

StartServer = Callable[..., Studio]
UNAVAILABLE = "The Studio Agent is not available, so this message was not answered."
STOPPED_EARLY = "The Studio Agent stopped before it finished this reply."


def test_a_message_in_the_fork_is_recorded_answered_and_streamed_in_the_forks_own_thread(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        parent = snapshot(state_dir(baseline.path) / "threads" / "integration")
        before = fork_entries(studio, fork_id)

        accepted = fork_send(studio, fork_id, "Try red")

        assert accepted.status_code == 202
        assert set(accepted.json()) == {"message_id", "reply_id"}
        sent = fork_entries(studio, fork_id)
        assert [entry["kind"] for entry in sent[len(before) :]] == ["operator", "agent"]
        assert sent[-2]["text"] == "Try red"
        assert (sent[-1]["id"], sent[-1]["state"], sent[-1]["text"]) == (accepted.json()["reply_id"], "streaming", "")
        reply = agent.reply(3)
        assert reply.request.text == "Try red"
        reply.emit("Red ")
        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["text"] == "Red ", "the first text to stream")
        reply.emit("works.")
        reply.complete()
        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["state"] == "completed", "the reply to complete")

        assert last_reply(fork_entries(studio, fork_id))["text"] == "Red works."
        assert snapshot(state_dir(baseline.path) / "threads" / "integration") == parent
        assert studio.get(f"{FORKS}/{fork_id}/conversation").json()["revision"] == 5 + 5


def test_a_fork_and_the_integration_thread_stream_at_once_and_a_stop_reaches_only_its_own_reply(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        sent_to_fork = fork_send(studio, fork_id, "In the fork").json()
        sent_to_parent = parent_send(studio, "In the parent").json()
        in_fork, in_parent = agent.reply(3), agent.reply(4)
        assert in_fork.request.text == "In the fork" and in_parent.request.text == "In the parent"
        assert last_reply(fork_entries(studio, fork_id))["state"] == "streaming"
        assert integration_entries(studio)[-1]["state"] == "streaming"

        again = fork_send(studio, fork_id, "A second message while one reply runs")
        assert error_of(again)[:2] == (409, "reply_in_progress")
        assert error_of(parent_stop(studio, sent_to_fork["reply_id"]))[:2] == (404, "reply_not_found")
        assert error_of(fork_stop(studio, fork_id, sent_to_parent["reply_id"]))[:2] == (404, "reply_not_found")

        stopped = fork_stop(studio, fork_id, sent_to_fork["reply_id"])

        assert stopped.status_code == 202
        assert stopped.json() == {"reply_id": sent_to_fork["reply_id"], "state": "stopping"}
        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["state"] == "stopped", "the fork's reply to stop")
        assert (in_fork.interrupt_calls, in_parent.interrupt_calls) == (1, 0)
        assert integration_entries(studio)[-1]["state"] == "streaming"
        assert error_of(fork_stop(studio, fork_id, sent_to_fork["reply_id"]))[:2] == (409, "reply_not_active")
        in_parent.complete()
        wait_until(lambda: integration_entries(studio)[-1]["state"] == "completed", "the parent's reply to complete")
        assert fork_send(studio, fork_id, "After the stop").status_code == 202


def test_two_forks_each_have_a_reply_streaming_at_once(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        first, attempt_id, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        second = str(post_fork(studio, "request-0002", attempt_id).json()["fork_id"])

        assert fork_send(studio, first, "In the first").status_code == 202
        assert fork_send(studio, second, "In the second").status_code == 202

        assert last_reply(fork_entries(studio, first))["state"] == "streaming"
        assert last_reply(fork_entries(studio, second))["state"] == "streaming"
        agent.reply(3).emit("One")
        agent.reply(4).emit("Two")
        agent.reply(3).complete()
        agent.reply(4).complete()
        wait_until(
            lambda: [last_reply(fork_entries(studio, fork))["text"] for fork in (first, second)] == ["One", "Two"],
            "both replies to finish",
        )
        texts = {entry["text"] for fork in (first, second) for entry in fork_entries(studio, fork) if "text" in entry}
        assert "In the second" in texts and "Two" in texts


def test_a_fork_reply_cut_short_by_a_shutdown_is_partial_when_reopened_and_reopening_starts_no_agent(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        assert fork_send(studio, fork_id, "Try red").status_code == 202
        agent.reply(3).emit("Red wi")
        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["text"] == "Red wi", "the text to stream")

    reopened_agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=reopened_agent) as reopened:
        shown = last_reply(fork_entries(reopened, fork_id))

        assert (shown["state"], shown["text"]) == ("partial", "Red wi")
        assert reopened_agent.requests == []
        assert fork_send(reopened, fork_id, "Try again").status_code == 202
        assert len(reopened_agent.requests) == 1


@pytest.mark.parametrize(
    ("case", "wording"), [("unavailable", UNAVAILABLE), ("failed", STOPPED_EARLY)], ids=["unavailable", "failed"]
)
def test_an_unavailable_agent_or_a_failed_reply_shows_the_existing_wording_and_keeps_the_conversation_and_proposal(
    baseline: BaselineProject, engine: SubstituteEngine, case: str, wording: str
) -> None:
    seeding_agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=seeding_agent) as seeding:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, seeding, seeding_agent)
    agent = FakeAgent()
    if case == "failed":
        agent.refuse_with = RuntimeError("raw runner text")
    with open_studio(baseline.path, engine, agent=None if case == "unavailable" else agent) as studio:
        versions, refs = fork_versions(studio, fork_id), refs_of(baseline.path)
        before = fork_entries(studio, fork_id)

        assert fork_send(studio, fork_id, "Try red").status_code == 202

        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["state"] == "failed", "the reply to fail")
        shown = fork_entries(studio, fork_id)
        assert shown[: len(before)] == before
        assert shown[-2]["text"] == "Try red"
        assert shown[-1]["failure"]["what_failed"] == wording
        assert shown[-1]["failure"]["what_still_works"].strip()
        assert (fork_versions(studio, fork_id), refs_of(baseline.path)) == (versions, refs)
        assert fork_send(studio, fork_id, "Try once more").status_code == 202


def test_the_event_stream_announces_each_change_of_a_forks_thread_under_the_fork_id(
    baseline: BaselineProject, engine: SubstituteEngine, start_server: StartServer
) -> None:
    seeding_agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=seeding_agent) as seeding:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, seeding, seeding_agent)
    agent = FakeAgent()
    studio = start_server(baseline.path, agent)
    parent_log = integration_log(baseline.path).read_bytes()

    with studio.events() as stream:
        name, ready = stream.next_event()
        assert name == "ready" and "integration" in ready["threads"]  # type: ignore[operator]

        assert studio.http.post(f"{FORKS}/{fork_id}/messages", json={"text": "Try red"}).status_code == 202
        agent.reply(1).emit("Red")
        agent.reply(1).complete()

        seen: list[tuple[str, int]] = []
        while not seen or seen[-1][1] < 9:  # five records copied, a message, a reply start, its text and its end
            name, data = stream.next_event()
            assert name == "thread", name
            seen.append((str(data["thread"]), int(data["revision"])))  # type: ignore[call-overload]
        assert {thread for thread, _ in seen} == {fork_id}
        assert [revision for _, revision in seen] == sorted({revision for _, revision in seen})
    assert integration_log(baseline.path).read_bytes() == parent_log
    assert fork_directory(baseline.path, fork_id).is_dir()


def test_finishing_a_result_and_forking_with_no_conversation_still_lets_the_fork_be_messaged(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])

        fork_converse(studio, agent, fork_id, 1, "Start here", "Started.")

        assert [entry["kind"] for entry in fork_entries(studio, fork_id)] == ["fork_divider", "operator", "agent"]
        assert integration_entries(studio) == []
        converse(studio, agent, 2, "Parent only")
        assert [entry.get("text") for entry in fork_entries(studio, fork_id)][1:2] == ["Start here"]
        assert studio.get(THREAD).json()["revision"] == 4
