"""What the thread says about the agent's drafts, and what an ended or interrupted reply leaves behind."""

import asyncio
import subprocess
import threading
from pathlib import Path

import httpx
import pytest

from agent_support import (
    StartServer,
    complete_draft,
    draft_input,
    identifier,
    start_session,
    workflow_document,
)
from conftest import make_project
from fake_agent import FakeAgent
from proposal_support import INSTALLED, VERSIONS, FakeNodeTypes, save_body, saved, version_ids, workflow_text
from thread_support import attach, entries, send, stop
from trellis_studio.agent.runtime import FailureKind
from trellis_studio.completeness import NodeTypeAvailability, NodeTypesInstalled


class BlockingNodeTypes:
    """Holds the studio inside an operation, after it has begun, until the test lets it go."""

    def __init__(self) -> None:
        self.blocking = False
        self.reached = threading.Event()
        self.release = threading.Event()

    async def installed_node_types(self) -> NodeTypeAvailability:
        if self.blocking:
            self.reached.set()
            await asyncio.to_thread(self.release.wait, 30)
        return NodeTypesInstalled(INSTALLED)


def agent_notes(http: httpx.Client) -> list[dict[str, object]]:
    agent = [entry for entry in entries(http) if entry["kind"] == "agent"]
    assert len(agent) == 1
    notes = agent[0]["notes"]
    assert isinstance(notes, list)
    return notes


def test_a_saved_draft_is_reported_in_the_thread_by_trellis_with_the_version_it_made(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    reference = attach(session.http, "structure").json()["id"]

    first = session.reply.call("draft_run_config", complete_draft(reference))
    again = complete_draft(reference, based_on=str(first.content["version_id"]))
    unchanged = session.reply.call("draft_run_config", again)

    assert agent_notes(session.http) == [
        {"kind": "draft_saved", "version_id": first.content["version_id"], "created": True},
        {"kind": "draft_saved", "version_id": first.content["version_id"], "created": False},
    ]
    assert unchanged.content["created"] is False


def test_a_refused_draft_is_reported_in_the_thread_in_words_and_creates_no_version(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    refused = session.reply.call("draft_run_config", draft_input(workflow="not json"))

    assert refused.refused is True
    notes = agent_notes(session.http)
    assert notes == [{"kind": "draft_refused", "message": refused.content["message"]}]
    assert str(notes[0]["message"]).strip()
    assert version_ids(session.http) == []


def test_reading_does_not_add_a_note_and_a_reply_without_drafts_has_none(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    session.reply.call("list_references")
    session.reply.call("read_proposal_version", {"version_id": None})

    assert agent_notes(session.http) == []


def test_the_notes_are_restored_with_the_thread_when_the_project_is_reopened(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    drafted = session.reply.call("draft_run_config", draft_input(workflow=workflow_document()))
    session.reply.call("draft_run_config", draft_input(workflow="not json"))
    with session.studio.events() as stream:
        session.reply.complete()
        stream.wait_for_revision(5)
    before = agent_notes(session.http)
    session.studio.stop()

    reopened = start_server(session.project, FakeAgent(), FakeNodeTypes())

    assert agent_notes(reopened.http) == before
    assert before[0]["version_id"] == drafted.content["version_id"]
    assert version_ids(reopened.http) == [drafted.content["version_id"]]


@pytest.mark.parametrize("ending", ["stopped", "failed", "crashed"])
def test_a_reply_that_stops_or_fails_after_a_draft_leaves_the_saved_version_and_its_note(
    start_server: StartServer, tmp_path: Path, ending: str
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    drafted = session.reply.call("draft_run_config", draft_input(workflow=workflow_document()))
    reply_id = entries(session.http)[1]["id"]

    with session.studio.events() as stream:
        if ending == "stopped":
            stop(session.http, reply_id)
            stream.wait_for_revision(5)
        elif ending == "failed":
            session.reply.fail(FailureKind.REPLY_FAILED)
            stream.wait_for_revision(4)
        else:
            session.reply.crash(RuntimeError("RAW-RUNNER-TEXT"))
            stream.wait_for_revision(4)

    state = [entry["state"] for entry in entries(session.http) if entry["kind"] == "agent"]
    assert state == [{"stopped": "stopped", "failed": "failed", "crashed": "failed"}[ending]]
    assert version_ids(session.http) == [drafted.content["version_id"]]
    assert [note["kind"] for note in agent_notes(session.http)] == ["draft_saved"]
    assert session.http.get(f"{VERSIONS}/{drafted.content['version_id']}").json()["readiness"]["kind"] == "incomplete"
    assert send(session.http, "Continue").status_code == 202


def test_a_reply_stopped_while_a_draft_is_being_saved_ends_with_one_whole_version_and_its_note(
    start_server: StartServer, tmp_path: Path
) -> None:
    blocking = BlockingNodeTypes()
    session = start_session(start_server, tmp_path, blocking)
    reference = attach(session.http, "structure").json()["id"]
    reply_id = entries(session.http)[1]["id"]
    blocking.blocking = True

    pending = session.reply.start_call("draft_run_config", complete_draft(reference))
    assert blocking.reached.wait(20), "the draft never reached the node type source"
    with session.studio.events() as stream:
        assert stop(session.http, reply_id).status_code == 202
        blocking.release.set()
        pending.result(30)
        stream.wait_for_revision(5)

    ids = version_ids(session.http)
    assert len(ids) == 1
    version = session.http.get(f"{VERSIONS}/{ids[0]}").json()
    assert version["readiness"] == {"kind": "ready"}
    assert version["run_config"]["budget"] == {"seeds": [11, 12], "output_count": 2}
    assert [(entry["kind"], entry.get("state")) for entry in entries(session.http)] == [
        ("operator", None),
        ("agent", "stopped"),
    ]
    assert agent_notes(session.http) == [{"kind": "draft_saved", "version_id": ids[0], "created": True}]
    subprocess.run(["git", "fsck", "--strict"], cwd=session.project, check=True, capture_output=True)


def test_a_shutdown_while_a_draft_is_being_saved_waits_for_it_and_keeps_its_note_for_the_reopened_project(
    start_server: StartServer, tmp_path: Path
) -> None:
    blocking = BlockingNodeTypes()
    session = start_session(start_server, tmp_path, blocking)
    reference = attach(session.http, "structure").json()["id"]
    blocking.blocking = True

    session.reply.start_call("draft_run_config", complete_draft(reference))
    assert blocking.reached.wait(20), "the draft never reached the node type source"
    releasing = threading.Timer(1.5, blocking.release.set)
    releasing.start()
    session.studio.stop()
    releasing.join()

    reopened = start_server(session.project, FakeAgent(), FakeNodeTypes())
    ids = version_ids(reopened.http)
    assert len(ids) == 1
    assert agent_notes(reopened.http) == [{"kind": "draft_saved", "version_id": ids[0], "created": True}]
    subprocess.run(["git", "fsck", "--strict"], cwd=session.project, check=True, capture_output=True)


def test_a_shutdown_after_a_stop_while_a_draft_is_still_being_saved_keeps_its_note_for_the_reopened_project(
    start_server: StartServer, tmp_path: Path
) -> None:
    blocking = BlockingNodeTypes()
    session = start_session(start_server, tmp_path, blocking)
    reference = attach(session.http, "structure").json()["id"]
    reply_id = entries(session.http)[1]["id"]
    blocking.blocking = True

    session.reply.start_call("draft_run_config", complete_draft(reference))
    assert blocking.reached.wait(20), "the draft never reached the node type source"
    assert stop(session.http, reply_id).status_code == 202
    releasing = threading.Timer(1.5, blocking.release.set)
    releasing.start()
    session.studio.stop()
    releasing.join()

    reopened = start_server(session.project, FakeAgent(), FakeNodeTypes())
    ids = version_ids(reopened.http)
    assert len(ids) == 1
    assert agent_notes(reopened.http) == [{"kind": "draft_saved", "version_id": ids[0], "created": True}]


def test_versions_saved_before_the_runtime_became_unavailable_stay_intact_and_the_failure_is_explained(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project, None, FakeNodeTypes())
    first = saved(studio.http, save_body(workflow_text(), seeds=[1]))

    assert send(studio.http, "Draft a baseline").status_code == 202
    with studio.events() as stream:
        stream.wait_for_revision(3)

    failed = entries(studio.http)[1]
    assert failed["state"] == "failed" and failed["failure"]["kind"] == "runtime_unavailable"  # type: ignore[index]
    assert failed["failure"]["what_still_works"]  # type: ignore[index]
    assert version_ids(studio.http) == [identifier(first)]
