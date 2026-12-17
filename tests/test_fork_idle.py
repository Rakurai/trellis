"""A fork is idle and has no execution path (slice #170, R9), through real routes and real Git, with the engine a
substitute process whose launches are counted and a node type source that counts how often ComfyUI is asked.

- The fork command reads and writes without launching: no engine launch, no question to ComfyUI and no agent
  request. Viewing the fork, its conversation, its proposal line and its location launches nothing either.
- A version that exists only on a fork's line is refused by approve and by Run again, in words, with the reason
  `fork_is_idle` (409), before any currency or completeness check. Nothing launches.
- The studio's exact set of mutating routes grows by the fork command, in slice #184 the fork's message and stop
  routes, in slice #198 the title route, which rewrites one field of a fork's own record, and Main acceptance's accept
  route (#169), and nothing else, so no new route can start a render.
"""

from pathlib import Path

from fastapi.routing import APIRoute

from attempt_support import APPROVALS, approve, run_again
from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from fake_agent import FakeAgent
from fork_support import (
    FORKS,
    CountingNodeTypes,
    edit_record,
    error_of,
    failed_attempt,
    finish_attempt,
    fork_ref,
    get_fork,
    post_fork,
)
from trellis_studio.app import create_app

MUTATING = {
    ("POST", "/api/projects"),
    ("POST", "/api/projects/open"),
    ("POST", "/api/project/conversations/integration/messages"),
    ("POST", "/api/project/conversations/integration/replies/{reply_id}/stop"),
    ("POST", "/api/project/references"),
    ("PUT", "/api/project/references/{reference_id}/role"),
    ("POST", "/api/project/proposal/versions"),
    ("PUT", "/api/project/location"),
    ("POST", "/api/project/approvals"),
    ("POST", "/api/project/attempts/{attempt_id}/run-again"),
    ("POST", "/api/project/forks"),
    ("POST", "/api/project/forks/{fork_id}/messages"),
    ("POST", "/api/project/forks/{fork_id}/replies/{reply_id}/stop"),
    # Accepting only reads the retained attempt, the proposal blobs and Main; it never reaches the engine (#169).
    ("POST", "/api/project/attempts/{attempt_id}/acceptance"),
    ("PUT", "/api/project/forks/{fork_id}/title"),
    # Registering and deleting a trusted value only touches the credential store and its handle record.
    ("PUT", "/api/project/trusted/{handle}"),
    ("DELETE", "/api/project/trusted/{handle}"),
}


def fork_only_version(project: Path, fork_id: str, inherited: str) -> str:
    """A version on the fork's line that the Integration line does not hold, as a later slice's save will make."""
    tree = git(project, "rev-parse", f"{inherited}^{{tree}}")
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    child = git(project, *identity, "commit-tree", tree, "-p", inherited, "-m", "A later version on the fork")
    git(project, "update-ref", fork_ref(fork_id), child, inherited)
    return child


def test_forking_and_viewing_a_fork_launches_nothing_and_asks_neither_comfyui_nor_the_agent(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    node_types = CountingNodeTypes()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, node_types=node_types, agent=agent) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        launches, asked = engine.launch_count(), node_types.calls

        shown = post_fork(studio, "request-0001", attempt_id)
        post_fork(studio, "request-0001", attempt_id)

        assert shown.status_code == 200
        assert (engine.launch_count(), node_types.calls, agent.requests) == (launches, asked, [])
        fork_id = shown.json()["fork_id"]
        assert get_fork(studio, fork_id).status_code == 200
        assert studio.get(f"{FORKS}/{fork_id}/conversation").status_code == 200
        assert studio.get(f"{FORKS}/{fork_id}/proposal/versions").status_code == 200
        assert studio.put("/api/project/location", json={"location": f"forks/{fork_id}"}).status_code == 200
        assert engine.launch_count() == launches
        assert agent.requests == []


def test_approving_or_running_again_a_version_that_exists_only_on_a_forks_line_is_refused_and_launches_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = failed_attempt(studio, engine, version)
        fork_id = post_fork(studio, "request-0001", attempt_id).json()["fork_id"]
        child = fork_only_version(baseline.path, fork_id, version)

        approval = approve(studio, child)
        edit_record(baseline, attempt_id, lambda body: body.update(run_config_version=child))
        again = run_again(studio, attempt_id)

        for refused in (approval, again):
            status, kind, message = error_of(refused)
            assert (status, kind) == (409, "fork_is_idle")
            assert len(message.split()) >= 4
    assert engine.launch_count() == 1


def test_a_fork_only_version_is_refused_as_idle_before_the_operators_real_render_confirmation_is_asked_for(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = failed_attempt(studio, engine, version)
        fork_id = post_fork(studio, "request-0001", attempt_id).json()["fork_id"]
        child = fork_only_version(baseline.path, fork_id, version)

        approval = studio.post(APPROVALS, json={"version": child, "confirmed_real_render": False})
        edit_record(baseline, attempt_id, lambda body: body.update(run_config_version=child))
        again = studio.post(f"/api/project/attempts/{attempt_id}/run-again", json={"confirmed_real_render": False})

        for refused in (approval, again):
            assert error_of(refused)[:2] == (409, "fork_is_idle")
    assert engine.launch_count() == 1


def test_the_forks_inherited_version_is_still_the_integration_versions_and_approving_it_there_is_unchanged(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        post_fork(studio, "request-0001", attempt_id).raise_for_status()

        assert approve(studio, version).json()["attempt_id"] == attempt_id
    assert engine.launch_count() == 1


def test_the_only_new_mutating_routes_are_the_fork_command_its_conversation_and_title_and_start_no_render() -> None:
    mutating = {
        (method, route.path)
        for route in create_app().routes
        if isinstance(route, APIRoute)
        for method in route.methods or set()
        if method in {"POST", "PUT", "PATCH", "DELETE"}
    }

    assert mutating == MUTATING
