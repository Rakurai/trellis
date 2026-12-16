"""The agent in a fork works on the fork's proposal line and cannot launch anything (slice #184, R3 and R5), through
real routes and real Git, with the engine a substitute process and the Studio Agent runtime a fake. No real agent call.

- Reads address the fork's newest version, never the Integration tip. A draft saves a version whose parent is the
  previous fork version, with the compare-and-swap rule of Integration, and the fork thread records the note.
- The Integration ref, Main, the source attempt record and the source thread are byte-identical afterwards, the new
  version is current in the fork, and the inherited one stays in the fork's version list.
- Every agent tool call leaves the engine's launch count unchanged, the tool allow-list is Integration's, and a version
  made on the fork's line is still refused by approval.
"""

import json
from typing import Any

from agent_support import draft_input
from baseline_support import (
    REFERENCE,
    SLOT,
    WORKFLOW_BYTES,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    open_studio,
)
from conftest import git
from fake_agent import FakeAgent
from fork_support import (
    INTEGRATION_REF,
    error_of,
    finish_attempt,
    fork_entries,
    fork_ref,
    fork_send,
    fork_versions,
    integration_versions,
    last_reply,
    post_fork,
    refs_of,
    snapshot,
    state_dir,
)
from position_support import converse
from test_baseline_approval import approve
from test_baseline_restart import record_of
from thread_support import repository_state
from trellis_studio.agent.claude_runtime import build_options


def revision(based_on: str | None, constraint: str) -> dict[str, object]:
    """A draft of the committed run config with one constraint added."""
    draft = draft_input(
        based_on=based_on,
        workflow=json.loads(WORKFLOW_BYTES),
        bindings=[(REFERENCE, SLOT)],
        checks=complete_run_config()["evaluation"]["checks"],  # type: ignore[index]
        seeds=[1234],
        output_count=1,
    )
    draft["constraints"] = [constraint]
    return draft


def project_state(baseline: BaselineProject, attempt_id: str) -> tuple[Any, ...]:
    """Everything a fork must leave as it was: the Integration ref, Main, the working tree, the source attempt record
    and the Integration thread's files."""
    return (
        git(baseline.path, "rev-parse", INTEGRATION_REF),
        git(baseline.path, "rev-parse", "main"),
        repository_state(baseline.path),
        record_of(baseline, attempt_id).read_bytes(),
        snapshot(state_dir(baseline.path) / "threads" / "integration"),
    )


def test_a_draft_in_the_fork_saves_one_version_on_the_forks_line_and_changes_nothing_of_the_source(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        converse(studio, agent, 1, "Make it brighter")
        attempt_id = finish_attempt(studio, engine, version)
        newer = baseline.commit(complete_run_config(constraints=["A later integration edit"]))
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        launches, state = engine.launch_count(), project_state(baseline, attempt_id)
        integration, refs = integration_versions(studio), refs_of(baseline.path)
        assert fork_versions(studio, fork_id)[0] == version != newer

        assert fork_send(studio, fork_id, "Make it calmer").status_code == 202
        reply = agent.reply(2)
        read = reply.call("read_proposal_version", {"version_id": None})
        saved = reply.call("draft_run_config", revision(version, "Keep it calm"))
        reply.emit("Drafted.")
        reply.complete()

        assert read.content["id"] == version
        assert saved.refused is False and saved.content["created"] is True
        new = str(saved.content["version_id"])
        assert git(baseline.path, "rev-parse", f"{new}^") == version
        assert git(baseline.path, "rev-parse", fork_ref(fork_id)) == new
        assert project_state(baseline, attempt_id) == state
        assert {ref for ref, commit in refs_of(baseline.path).items() if commit != refs.get(ref)} == {fork_ref(fork_id)}
        assert fork_versions(studio, fork_id)[:2] == [new, version]
        assert integration_versions(studio) == integration
        assert studio.get(f"/api/project/forks/{fork_id}/proposal/versions/{new}").json()["source"] == "agent"
        notes = last_reply(fork_entries(studio, fork_id))["notes"]
        assert notes == [{"kind": "draft_saved", "version_id": new, "created": True}]
        assert engine.launch_count() == launches


def test_a_draft_based_on_a_superseded_version_is_refused_and_the_next_one_builds_on_the_newest(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        assert fork_send(studio, fork_id, "Two drafts").status_code == 202
        reply = agent.reply(1)
        first = reply.call("draft_run_config", revision(version, "First"))
        stale = reply.call("draft_run_config", revision(version, "Second"))
        newest = str(first.content["version_id"])
        third = reply.call("draft_run_config", revision(newest, "Third"))
        reply.complete()

        assert stale.refused is True and stale.content["reason"] == "proposal_changed"
        assert git(baseline.path, "rev-parse", f"{third.content['version_id']}^") == newest
        kinds = [note["kind"] for note in last_reply(fork_entries(studio, fork_id))["notes"]]
        assert kinds == ["draft_saved", "draft_refused", "draft_saved"]
        assert fork_versions(studio, fork_id)[:3] == [third.content["version_id"], newest, version]
        assert refs_of(baseline.path)[INTEGRATION_REF] == version


def test_every_agent_tool_call_in_a_fork_leaves_the_launch_count_unchanged_and_its_tool_list_is_integrations(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        converse(studio, agent, 1, "Before")
        attempt_id = finish_attempt(studio, engine, version)
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        launches = engine.launch_count()

        assert fork_send(studio, fork_id, "Use every tool").status_code == 202
        reply = agent.reply(2)
        reply.call("list_references")
        reply.call("read_proposal_version", {"version_id": version})
        reply.call("draft_run_config", revision(version, "Drafted"))
        reply.call("draft_run_config", draft_input(workflow="not json"))
        reply.complete()

        assert engine.launch_count() == launches
        wanted = build_options(agent.requests[0], lambda _line: None)
        used = build_options(agent.requests[1], lambda _line: None)
        assert used.allowed_tools == wanted.allowed_tools
        assert sorted(used.mcp_servers) == sorted(wanted.mcp_servers)  # type: ignore[arg-type]


def test_a_version_the_agent_made_in_a_fork_is_still_refused_by_approval_and_launches_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        assert fork_send(studio, fork_id, "Draft one").status_code == 202
        reply = agent.reply(1)
        new = str(reply.call("draft_run_config", revision(version, "Only in the fork")).content["version_id"])
        reply.complete()

        refused = approve(studio, new)

        assert error_of(refused)[:2] == (409, "fork_is_idle")
    assert engine.launch_count() == 1
