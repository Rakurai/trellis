"""A fork's agent session is rebuilt from its turn log (slice #184, R2 and R7), through real routes and real Git, with
the engine a substitute process and the Studio Agent runtime a fake. No real agent call. The contract is in
`fork_support`.

- Creating a fork touches no agent session. The fork's first message starts a new session under a fresh id, with no
  resume, carrying the fork's prefix as typed prior turns; later messages resume that session by id with nothing extra,
  including after a restart. The source's session id appears nowhere in what the fork stores or sends.
- An empty, unknown or out-of-range position carries no prior turns, and the divider is never one.
- A position recorded mid-reply carries that reply as cut off, and a saved draft is carried as its version.
"""

import json
from typing import Any

import pytest

from agent_support import draft_input
from baseline_support import (
    REFERENCE,
    SLOT,
    WORKFLOW_BYTES,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    open_studio,
    wait_until,
)
from fake_agent import FakeAgent
from fork_support import (
    edit_record,
    finish_attempt,
    fork_converse,
    fork_directory,
    fork_entries,
    fork_send,
    forked_after_one_exchange,
    history_of,
    integration_entries,
    last_reply,
    post_fork,
    session_id_of,
    session_of,
    snapshot,
    state_dir,
)
from position_support import at_revision, converse, thread_revision
from thread_support import THREAD


def test_the_first_fork_message_starts_a_new_session_with_the_prefix_and_later_messages_resume_it_by_id(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        source = session_of(baseline.path, "integration")
        parent = snapshot(state_dir(baseline.path) / "threads" / "integration")
        assert len(agent.requests) == 2  # creating the fork asked the agent for nothing

        fork_converse(studio, agent, fork_id, 3, "Try red", "Red it is.")

        first = agent.requests[2]
        assert first.text == "Try red"
        assert first.resume is False
        assert first.session_id != source["session_id"]
        assert history_of(first) == [("operator", "Make it brighter"), ("agent", "Brighter it is.", False, ())]
        stored = session_of(baseline.path, fork_id)
        assert (stored["session_id"], stored["session_established"]) == (first.session_id, True)

        fork_converse(studio, agent, fork_id, 4, "And blue", "Blue too.")

        second = agent.requests[3]
        assert (second.resume, second.session_id, history_of(second)) == (True, first.session_id, [])
        assert snapshot(state_dir(baseline.path) / "threads" / "integration") == parent
    after_restart = FakeAgent()
    with open_studio(baseline.path, engine, agent=after_restart) as reopened:
        assert session_of(baseline.path, fork_id) == stored

        fork_converse(reopened, after_restart, fork_id, 1, "After the restart", "Still here.")

        third = after_restart.requests[0]
        assert (third.resume, third.session_id, history_of(third)) == (True, first.session_id, [])


def test_a_fork_that_has_not_been_messaged_holds_no_established_session_and_none_of_the_sources(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        source = session_of(baseline.path, "integration")["session_id"]

        stored = fork_directory(baseline.path, fork_id) / "thread.json"
        if stored.exists():
            assert json.loads(stored.read_text())["session_established"] is False
            assert json.loads(stored.read_text())["session_id"] != source
        fork_converse(studio, agent, fork_id, 3, "Try red")

    assert session_of(baseline.path, fork_id)["session_id"] != source
    for path in sorted(fork_directory(baseline.path, fork_id).rglob("*")):
        assert path.is_dir() or source.encode() not in path.read_bytes(), f"{path.name} holds the source's session"
    assert all(request.session_id != source for request in agent.requests[2:])


@pytest.mark.parametrize("case", ["empty", "unknown", "beyond"])
def test_an_empty_unknown_or_out_of_range_position_carries_no_prior_turns_and_the_divider_is_not_one(
    baseline: BaselineProject, engine: SubstituteEngine, case: str
) -> None:
    agent = FakeAgent()
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        if case != "empty":
            converse(studio, agent, 1, "Before approval")
        attempt_id = finish_attempt(studio, engine, version)
        if case == "unknown":
            edit_record(baseline, attempt_id, lambda body: body.pop("conversation_position"))
        if case == "beyond":
            edit_record(baseline, attempt_id, lambda body: body.update(conversation_position=at_revision(9)))
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        number = len(agent.requests) + 1

        fork_converse(studio, agent, fork_id, number, "First in the fork")

        request = agent.requests[-1]
        assert (request.text, request.resume, history_of(request)) == ("First in the fork", False, [])
        assert request.session_id != session_id_of(baseline.path, "integration")


def test_a_position_recorded_mid_reply_carries_that_reply_as_cut_off_and_the_fork_never_continues_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        assert studio.post(f"{THREAD}/messages", json={"text": "Describe it"}).status_code == 202
        reply = agent.reply(1)
        reply.emit("Par")
        wait_until(lambda: thread_revision(studio) == 3, "the reply's first text to be recorded")
        attempt_id = finish_attempt(studio, engine, version)
        reply.emit("ent")
        reply.complete()
        wait_until(lambda: integration_entries(studio)[-1]["state"] == "completed", "the reply to complete")
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])

        fork_converse(studio, agent, fork_id, 2, "Go on", "Going on.")

        assert history_of(agent.requests[1]) == [("operator", "Describe it"), ("agent", "Par", True, ())]
        assert [entry.get("text") for entry in fork_entries(studio, fork_id)][1] == "Par"
        assert fork_entries(studio, fork_id)[1]["state"] == "partial"


def agent_draft(baseline: BaselineProject) -> dict[str, Any]:
    """A draft that revises the committed version by relabelling its check, so it saves a ready version."""
    config = complete_run_config()
    checks = [{**check, "label": "Keep it calm"} for check in config["evaluation"]["checks"]]  # type: ignore[index]
    return draft_input(
        based_on=baseline.newest(),
        workflow=json.loads(WORKFLOW_BYTES),
        bindings=[(REFERENCE, SLOT)],
        checks=checks,
        seeds=[1234],
        output_count=1,
    )


def test_a_saved_draft_in_the_prefix_is_carried_as_the_version_it_made_and_a_refused_one_is_not(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        assert studio.post(f"{THREAD}/messages", json={"text": "Calm it down"}).status_code == 202
        reply = agent.reply(1)
        refused = reply.call("draft_run_config", draft_input(workflow="not json"))
        saved = reply.call("draft_run_config", agent_draft(baseline))
        reply.emit("Drafted.")
        reply.complete()
        wait_until(lambda: integration_entries(studio)[-1]["state"] == "completed", "the reply to complete")
        assert refused.refused is True and saved.content["created"] is True
        attempt_id = finish_attempt(studio, engine, str(saved.content["version_id"]))
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])

        fork_converse(studio, agent, fork_id, 2, "Looks good")

        assert history_of(agent.requests[1]) == [
            ("operator", "Calm it down"),
            ("agent", "Drafted.", False, (saved.content["version_id"],)),
        ]
        assert last_reply(fork_entries(studio, fork_id))["state"] == "completed"


def test_an_unestablished_fork_session_carries_the_forks_own_earlier_turns_too_until_a_reply_establishes_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent(announce_session=False)  # no reply announces a session, so the fork's stays unestablished
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, _, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        fork_converse(studio, agent, fork_id, 3, "Try red", "Red it is.")

        assert fork_send(studio, fork_id, "And blue").status_code == 202

        second = agent.reply(4).request
        assert (second.resume, second.session_id) == (False, agent.requests[2].session_id)
        assert history_of(second) == [
            ("operator", "Make it brighter"),
            ("agent", "Brighter it is.", False, ()),
            ("operator", "Try red"),
            ("agent", "Red it is.", False, ()),
        ]
