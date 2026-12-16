"""A registered trusted value reaches nothing the agent is sent (slice #205, R4), through real routes and real Git, with
the engine a substitute process, the Studio Agent runtime a fake and the credential store in memory. No real agent
call. The route contract is in `trusted_support` and `fork_support`.

One boundary checks the text assembled for each agent call, by exact match against every registered value, before the
runtime sees it and before a message is stored: the operator's message in the Integration thread and in a fork, the
prior turns of a fork's rebuilt session, and the result of each agent tool.
"""

import json
import logging

import pytest

from agent_support import draft_input
from baseline_support import REFERENCE, BaselineProject, SubstituteEngine, complete_run_config, open_studio, wait_until
from fake_agent import FakeAgent
from fork_support import (
    finish_attempt,
    fork_directory,
    fork_entries,
    fork_send,
    history_of,
    integration_entries,
    integration_log,
    parent_send,
    post_fork,
    state_dir,
    stored_lines,
)
from position_support import converse
from thread_support import THREAD, state_root
from trusted_support import (
    CANARY,
    HANDLE,
    MemoryKeyring,
    Response,
    error_kind,
    everything_under,
    register,
    unregister,
)


def detected(response: Response) -> None:
    """The response is the refusal: a fixed kind, words, and nothing of the value."""
    assert response.status_code == 422
    assert error_kind(response) == "trusted_value_detected"
    assert CANARY not in response.text
    assert response.json()["error"]["message"]


def test_a_message_that_contains_a_registered_value_is_refused_before_it_is_stored_or_sent(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        assert register(studio, HANDLE, CANARY).status_code == 200

        for text in (CANARY, f"before {CANARY} after"):
            detected(parent_send(studio, text))

        assert studio.get(THREAD).json()["revision"] == 0
        assert integration_entries(studio) == []
        assert agent.requests == []
        assert not [path for path, text in everything_under(state_root(baseline.path)).items() if CANARY in text]
        assert CANARY not in caplog.text
        assert parent_send(studio, "Draw a lighthouse").status_code == 202  # the project stays usable
        assert agent.reply(1).request.text == "Draw a lighthouse"


def test_a_message_that_names_the_handle_is_accepted_and_reaches_the_agent_as_typed(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        register(studio, HANDLE, CANARY)

        assert parent_send(studio, f"Use the trusted handle {HANDLE} for the key").status_code == 202

        assert agent.reply(1).request.text == f"Use the trusted handle {HANDLE} for the key"


def test_the_check_covers_every_registered_value_and_follows_a_replace_or_a_delete(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        register(studio, "first", "first-secret-value")
        register(studio, "second", "second-secret-value")

        assert parent_send(studio, "mentions second-secret-value here").status_code == 422
        register(studio, "second", "replacement-value")
        converse(studio, agent, 1, "second-secret-value is no longer registered")
        assert parent_send(studio, "now replacement-value appears").status_code == 422
        unregister(studio, "second")
        converse(studio, agent, 2, "replacement-value is deleted")
        assert parent_send(studio, "first-secret-value again").status_code == 422


def test_a_registered_value_cannot_be_checked_when_the_store_cannot_be_read_so_the_message_is_refused_in_words(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    credential_store: MemoryKeyring,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        register(studio, HANDLE, CANARY)
        credential_store.read_failure = RuntimeError(f"the keychain is locked for {CANARY}")

        response = parent_send(studio, "Draw a lighthouse")

        assert (response.status_code, error_kind(response)) == (503, "trusted_store_unavailable")
        assert CANARY not in response.text + caplog.text
        assert agent.requests == []
        assert integration_entries(studio) == []


def test_a_fork_refuses_a_message_that_contains_a_registered_value_before_it_is_stored_or_sent(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        version = baseline.commit()
        converse(studio, agent, 1, "Make it brighter", "Brighter it is.")
        attempt_id = finish_attempt(studio, engine, version)
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        register(studio, HANDLE, CANARY)
        before = fork_entries(studio, fork_id)
        before_log = stored_lines(fork_directory(baseline.path, fork_id) / "turns.jsonl")

        detected(fork_send(studio, fork_id, f"The key is {CANARY}"))

        assert fork_entries(studio, fork_id) == before
        assert stored_lines(fork_directory(baseline.path, fork_id) / "turns.jsonl") == before_log
        assert len(agent.requests) == 1  # only the Integration exchange before the fork
        fork_files = everything_under(fork_directory(baseline.path, fork_id))
        assert not [path for path, text in fork_files.items() if CANARY in text]
        assert CANARY not in caplog.text
        assert fork_send(studio, fork_id, f"Use {HANDLE}").status_code == 202
        assert agent.reply(2).request.text == f"Use {HANDLE}"


def test_inherited_content_that_now_matches_is_withheld_from_the_forks_new_session_and_the_stored_thread_is_unchanged(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        version = baseline.commit()
        converse(studio, agent, 1, "Make it brighter", "Brighter it is.")
        converse(studio, agent, 2, f"My codename is {CANARY}", "Noted.")
        attempt_id = finish_attempt(studio, engine, version)
        converse(studio, agent, 3, "Later in the parent", "Understood.")
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        assert register(studio, HANDLE, CANARY).status_code == 200  # registered after the conversation was written
        fork_log = fork_directory(baseline.path, fork_id) / "turns.jsonl"
        stored_before, parent_before = stored_lines(fork_log), stored_lines(integration_log(baseline.path))
        shown_before = fork_entries(studio, fork_id)

        assert fork_send(studio, fork_id, "Continue from here").status_code == 202
        request = agent.reply(4).request

        carried = history_of(request)
        assert carried, "the fork's other inherited turns still reach its new session"
        assert ("operator", "Make it brighter") in carried
        assert ("agent", "Brighter it is.", False, ()) in carried
        assert not [turn for turn in carried if CANARY in json.dumps(turn)]
        assert CANARY not in request.text
        assert stored_lines(fork_log)[: len(stored_before)] == stored_before  # the inherited records are untouched
        assert fork_entries(studio, fork_id)[: len(shown_before)] == shown_before
        assert CANARY in json.dumps(fork_entries(studio, fork_id)[: len(shown_before)])  # history is not rewritten
        assert stored_lines(integration_log(baseline.path)) == parent_before


def test_a_tool_result_that_contains_a_registered_value_is_withheld_by_the_boundary(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    reference = state_dir(baseline.path) / "references" / REFERENCE / "reference.json"
    stored = json.loads(reference.read_text())
    stored["reference"]["purpose"] = f"the structure for {CANARY}"
    reference.write_text(json.dumps(stored))
    baseline.commit(complete_run_config(constraints=[f"keep {CANARY} out"]))
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        assert parent_send(studio, "Look around").status_code == 202
        reply = agent.reply(1)
        control = reply.call("read_proposal_version", {"version_id": None})
        assert control.refused is False and CANARY in json.dumps(control.content)  # nothing is registered yet
        register(studio, HANDLE, CANARY)

        listing = reply.call("list_references")
        version = reply.call("read_proposal_version", {"version_id": None})

        assert listing.refused is False  # the projection no longer carries the purpose, so nothing is withheld
        assert CANARY not in json.dumps(listing.content)
        assert version.refused is True  # the backstop still withholds a result that holds a value, whole
        assert version.content["kind"] == "refused"
        assert version.content["reason"] == "trusted_value_withheld"
        assert CANARY not in json.dumps(version.content)
        assert CANARY not in caplog.text
        reply.complete()


def test_after_the_agent_calls_every_tool_the_value_is_in_no_outgoing_content_stored_thread_error_or_log(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    baseline.commit(complete_run_config(constraints=[f"keep {CANARY} out"]))
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        register(studio, HANDLE, CANARY)
        responses = [parent_send(studio, f"My key is {CANARY}")]
        assert parent_send(studio, f"Please use {HANDLE}").status_code == 202
        reply = agent.reply(1)
        results = [
            reply.call("list_references"),
            reply.call("read_proposal_version", {"version_id": None}),
            reply.call("list_trusted_handles"),
            reply.call("draft_run_config", draft_input()),
        ]
        reply.emit("Understood.")
        reply.complete()
        wait_until(lambda: integration_entries(studio)[-1]["state"] == "completed", "the reply")
        responses.append(studio.get(THREAD))

        surfaces = {
            "a response": " ".join(response.text for response in responses),
            "a tool result": json.dumps([result.content for result in results]),
            "a request to the agent": " ".join(f"{request.text} {history_of(request)}" for request in agent.requests),
            "a log line": caplog.text,
            **{f"file {name}": text for name, text in everything_under(state_root(baseline.path)).items()},
        }

    leaking = [name for name, text in surfaces.items() if CANARY in text]
    assert leaking == []
    assert HANDLE in surfaces["a tool result"]  # the agent can discuss the handle
