"""A fork's conversation and its parent's never share a later message (slice #184, R4), through real routes and real
Git, with the engine a substitute process and the Studio Agent runtime a fake. The contract is in `fork_support`.

A message sent in the parent after the fork point never appears in the fork, including while a reply in either thread
is streaming and in the fork's first request to the agent. A message in the fork never appears in the parent. Both are
checked in the views and on disk.
"""

from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from fake_agent import FakeAgent
from fork_support import (
    fork_directory,
    fork_entries,
    fork_send,
    forked_after_one_exchange,
    history_of,
    integration_entries,
    integration_log,
    last_reply,
    parent_send,
    stored_lines,
)

PARENT = "PARENT-ONLY-MESSAGE"
FORK = "FORK-ONLY-MESSAGE"


def texts(entries: list[dict[str, object]]) -> str:
    return " ".join(str(entry.get("text", "")) for entry in entries)


def test_messages_after_the_fork_point_stay_in_their_own_thread_while_replies_stream_in_both(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        assert parent_send(studio, PARENT).status_code == 202  # sent after the fork exists, its reply still streaming

        assert fork_send(studio, fork_id, FORK).status_code == 202
        agent.reply(3).emit("parent streaming")
        agent.reply(4).emit("fork streaming")
        wait_until(lambda: "fork streaming" in texts(fork_entries(studio, fork_id)), "the fork's text to stream")
        wait_until(lambda: "parent streaming" in texts(integration_entries(studio)), "the parent's text to stream")

        assert PARENT not in texts(fork_entries(studio, fork_id)) and "parent streaming" not in texts(
            fork_entries(studio, fork_id)
        )
        assert FORK not in texts(integration_entries(studio)) and "fork streaming" not in texts(
            integration_entries(studio)
        )
        agent.reply(3).complete()
        agent.reply(4).complete()
        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["state"] == "completed", "the fork's reply")
        wait_until(lambda: integration_entries(studio)[-1]["state"] == "completed", "the parent's reply")

        fork_log = (fork_directory(baseline.path, fork_id) / "turns.jsonl").read_bytes()
        parent_log = integration_log(baseline.path).read_bytes()
        assert PARENT.encode() not in fork_log and b"parent streaming" not in fork_log
        assert FORK.encode() not in parent_log and b"fork streaming" not in parent_log
        assert stored_lines(fork_directory(baseline.path, fork_id) / "turns.jsonl")[:4] == stored_lines(
            integration_log(baseline.path)
        )[:4]
        assert "Later in the parent" not in texts(fork_entries(studio, fork_id))
        assert len(integration_entries(studio)) == 6  # two earlier exchanges and this one, and nothing from the fork


def test_a_parent_message_sent_before_the_forks_first_message_never_reaches_the_agent_in_the_fork(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        assert parent_send(studio, PARENT).status_code == 202

        assert fork_send(studio, fork_id, FORK).status_code == 202

        request = agent.reply(4).request
        assert request.text == FORK
        assert history_of(request) == [("operator", "Make it brighter"), ("agent", "Brighter it is.", False, ())]
