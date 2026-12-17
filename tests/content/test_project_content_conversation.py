"""Original project content in a conversation: the agent's instructions, what the operator's thread shows, a session
that continues or is rebuilt, a fork's own line, and the operator's authority over everything the agent reads.

The studio, its stores and its routes are real, the Studio Agent runtime is the fake of `tests/fake_agent.py` and tool
calls cross the SDK's in-process tool server. No model is called and no engine renders.
"""

import base64
import json
import logging
from pathlib import Path

import pytest

from baseline_support import REFERENCE, WORKFLOW_BYTES, BaselineProject, SubstituteEngine, open_studio, wait_until
from content_support import PROMPT, appears_in, conversing, described, image_blocks, original_text, thread_entries
from evidence_support import judged_attempt, retitled_fork, revisions_of
from fake_agent import FakeAgent
from fork_support import (
    fork_entries,
    fork_send,
    history_of,
    last_reply,
    parent_send,
    post_fork,
    refs_of,
    snapshot,
)
from substitute_engine import fake_png
from thread_support import THREAD
from trellis_studio.agent.operations import OPERATION_NAMES
from trellis_studio.agent.prompt import render


def test_the_instructions_tell_the_agent_how_to_read_original_text_images_evidence_and_long_answers() -> None:
    instructions = render()

    for name in OPERATION_NAMES:
        assert name in instructions, name
    for guidance in ("next_offset", "error_details", "reference_id", "attempt_id", "slot_id"):
        assert guidance in instructions, guidance


@pytest.mark.parametrize("session", ["resumed", "rebuilt"])
def test_the_operators_thread_keeps_the_brief_conversation_and_a_later_reply_reads_the_same_original_content(
    baseline: BaselineProject, engine: SubstituteEngine, session: str
) -> None:
    original = original_text()
    baseline.commit(workflow=original.encode())
    agent = FakeAgent(announce_session=session == "resumed")
    with open_studio(baseline.path, engine, agent=agent) as studio:
        first = conversing(studio, agent, "What is the prompt?")
        text = first.call_through_sdk("read_workflow_text", {"version_id": None, "offset": None})
        image = first.call_through_sdk("read_image", {"reference_id": REFERENCE, "attempt_id": None, "slot_id": None})
        first.emit("The prompt is the golden-hour lighthouse.")
        first.complete()
        wait_until(lambda: last_reply(thread_entries(studio))["state"] == "completed", "the first reply")

        assert parent_send(studio, "And the negative prompt?").status_code == 202
        second = agent.reply(2)
        again = second.call_through_sdk("read_workflow_text", {"version_id": None, "offset": None})
        shown = json.dumps(thread_entries(studio))

    assert described(text)["text"] == original and described(again) == described(text)
    assert len(image_blocks(image)) == 1
    assert not appears_in(PROMPT, shown) and base64.b64encode(b"reference-image-bytes").decode() not in shown
    assert [(entry["kind"], entry.get("text")) for entry in thread_entries(studio)][:2] == [
        ("operator", "What is the prompt?"),
        ("agent", "The prompt is the golden-hour lighthouse."),
    ]
    request = agent.requests[1]
    assert request.resume is (session == "resumed")
    if session == "rebuilt":
        assert history_of(request) == [
            ("operator", "What is the prompt?"),
            ("agent", "The prompt is the golden-hour lighthouse.", False, ()),
        ]


def test_a_read_that_is_refused_leaves_the_reply_and_the_thread_to_carry_on(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent, "Show me the reference")
        (baseline.path / ".git" / "trellis-studio" / "references" / REFERENCE / "media").unlink()

        refused = reply.call_through_sdk("read_image", {"reference_id": REFERENCE, "attempt_id": None, "slot_id": None})
        reply.emit("I could not open that reference.")
        reply.complete()
        wait_until(lambda: last_reply(thread_entries(studio))["state"] == "completed", "the reply")
        thread = studio.get(THREAD)

    assert refused.is_error is True and described(refused)["reason"] == "unavailable"
    assert thread.status_code == 200
    assert last_reply(thread.json()["entries"])["text"] == "I could not open that reference."


def test_a_fork_reads_its_own_line_and_the_projects_retained_images_but_not_a_newer_version_of_the_integration_line(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    original = WORKFLOW_BYTES.decode()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        version, attempt_id = judged_attempt(studio, baseline, engine)
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        newer = baseline.commit(workflow=original_text("a later integration prompt").encode())
        assert fork_send(studio, fork_id, "Look at the original").status_code == 202
        reply = agent.reply(1)
        wait_until(lambda: bool(fork_entries(studio, fork_id)), "the fork's message")

        own = reply.call_through_sdk("read_workflow_text", {"version_id": None, "offset": None})
        origin = reply.call("read_workflow_text", {"version_id": version, "offset": None})
        outside = reply.call("read_workflow_text", {"version_id": newer, "offset": None})
        image = reply.call_through_sdk(
            "read_image", {"reference_id": None, "attempt_id": attempt_id, "slot_id": "output-1"}
        )

    assert described(own)["text"] == original
    assert origin.refused is False and origin.content["text"] == original
    assert outside.refused is True and outside.content["reason"] == "not_found"
    assert base64.b64decode(image_blocks(image)[0].data) == fake_png(1234, 0)


def test_every_read_through_the_tool_boundary_leaves_runs_records_refs_and_logs_as_they_were(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    caplog.set_level(logging.DEBUG)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        version, attempt_id = judged_attempt(studio, baseline, engine)
        retitled_fork(studio, attempt_id)
        revisions_of(baseline, version, attempt_id)
        launched = engine.launch_count()
        state = baseline.path / ".git" / "trellis-studio"
        before = (refs_of(baseline.path), snapshot(state / "attempts"), snapshot(state / "references"))
        caplog.clear()  # what the reads log is under test; the studio's own opening of the project is not
        calls: dict[str, dict[str, object]] = {
            "list_references": {},
            "read_proposal_version": {"version_id": version},
            "read_workflow_text": {"version_id": version, "offset": None},
            "read_result": {"attempt_id": attempt_id},
            "list_main_revisions": {},
            "read_main_revision": {"number": 1},
            "list_forks": {},
            "list_installed_resources": {"kind": None},
            "read_image": {"reference_id": None, "attempt_id": attempt_id, "slot_id": "output-1"},
        }
        assert set(calls) | {"draft_run_config"} == set(OPERATION_NAMES)

        crossed = {name: reply.call_through_sdk(name, arguments) for name, arguments in calls.items()}

        after = (refs_of(baseline.path), snapshot(state / "attempts"), snapshot(state / "references"))
        read_log = caplog.text

    assert {name: result.is_error for name, result in crossed.items()} == dict.fromkeys(calls, False)
    assert after == before
    assert engine.launch_count() == launched
    for private in (PROMPT, str(tmp_path), base64.b64encode(fake_png(1234, 0)).decode()):
        assert not appears_in(private, read_log)
    for name in calls:
        assert any(name in record.getMessage() for record in caplog.records), name


def test_the_thread_after_all_reads_holds_only_the_conversation(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit(workflow=original_text().encode())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent, "Summarize everything")
        reply.call_through_sdk("read_workflow_text", {"version_id": None, "offset": None})
        reply.call_through_sdk("read_image", {"reference_id": REFERENCE, "attempt_id": None, "slot_id": None})
        reply.emit("Summary.")
        reply.complete()
        wait_until(lambda: last_reply(thread_entries(studio))["state"] == "completed", "the reply")

        found = thread_entries(studio)

    assert [entry["kind"] for entry in found] == ["operator", "agent"]
    assert found[1]["text"] == "Summary."
