"""Approving a baseline run config (slice #65, R1-R6; slice #120, R2): real routes and real Git, with the substitute
engine as a separate process and a fake source of installed ComfyUI node types. A version is a commit on the proposal
ref. No real render."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from baseline_support import (
    EVALUATION_VERSION,
    PNG,
    REFERENCE,
    SLOT,
    WORKFLOW_BYTES,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    open_studio,
    wait_until,
)
from conftest import git
from proposal_support import INSTALLED, FakeNodeTypes
from trellis_studio.completeness import NodeTypesInstalled

APPROVALS = "/api/project/approvals"


def approve(studio: TestClient, version: str) -> Response:
    return studio.post(APPROVALS, json={"version": version})


def attempt_state(studio: TestClient, attempt_id: str) -> str:
    return str(studio.get(f"/api/project/attempts/{attempt_id}").json()["state"])


def await_complete(studio: TestClient, attempt_id: str) -> dict[str, Any]:
    wait_until(lambda: attempt_state(studio, attempt_id) == "complete", "the attempt to complete")
    body: dict[str, Any] = studio.get(f"/api/project/attempts/{attempt_id}").json()
    return body


def test_approving_a_complete_run_config_starts_one_attempt_and_its_result_opens_from_a_stable_link(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        shown = studio.get("/api/project/run-config").json()
        assert shown["version"] == version
        assert shown["complete"] is True
        assert shown["can_approve"] is True

        response = approve(studio, version)

        assert response.status_code == 200
        started = response.json()
        assert started["state"] == "running"
        assert started["link"] == f"/results/{started['attempt_id']}"
        assert len(engine.await_launches(1)) == 1
        engine.release_render()
        finished = await_complete(studio, started["attempt_id"])
    assert finished["result"] is not None

    git(baseline.path, "branch", "-m", "main", "renamed-after-approval")
    with open_studio(baseline.path, engine) as reopened:
        assert reopened.get(f"/api/project/attempts/{started['attempt_id']}").json() == finished
    assert engine.launch_count() == 1


def test_retrying_the_same_approval_returns_the_same_attempt_and_launches_once(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first = approve(studio, version).json()
        second = approve(studio, version).json()
        assert second["attempt_id"] == first["attempt_id"]
        engine.await_launches(1)
        engine.release_render()
        await_complete(studio, first["attempt_id"])
        third = approve(studio, version).json()
        assert third["attempt_id"] == first["attempt_id"]
    assert engine.launch_count() == 1


Setup = Callable[[BaselineProject, FakeNodeTypes], dict[str, object]]


def without_load_image_installed(node_types: FakeNodeTypes) -> dict[str, object]:
    node_types.availability = NodeTypesInstalled(INSTALLED - {"LoadImage"})
    return complete_run_config()


INCOMPLETE_CASES: list[tuple[str, Setup, list[tuple[str, str]]]] = [
    (
        "a workflow using a node type ComfyUI does not have installed",
        lambda _project, node_types: without_load_image_installed(node_types),
        [("node_type_not_installed", "LoadImage")],
    ),
    (
        "two missing pieces at once",
        lambda _project, _node_types: complete_run_config(
            budget={"seeds": [], "output_count": 1},
            bindings=[{"reference_id": "ref-gone", "purpose": "structure", "slot": SLOT}],
        ),
        [("seeds_missing", "seeds"), ("reference_missing", "ref-gone")],
    ),
]


@pytest.mark.parametrize(
    ("setup", "named"), [case[1:] for case in INCOMPLETE_CASES], ids=[case[0] for case in INCOMPLETE_CASES]
)
def test_an_incomplete_run_config_cannot_be_approved_and_each_missing_piece_is_named(
    baseline: BaselineProject, engine: SubstituteEngine, setup: Setup, named: list[tuple[str, str]]
) -> None:
    node_types = FakeNodeTypes()
    version = baseline.commit(setup(baseline, node_types))
    with open_studio(baseline.path, engine, node_types) as studio:
        shown = studio.get("/api/project/run-config").json()
        refused = approve(studio, version)

    assert shown["complete"] is False
    assert shown["can_approve"] is False
    assert refused.status_code == 422
    assert refused.json()["error"]["kind"] == "run_config_incomplete"
    for kind, fragment in named:
        assert any(problem["kind"] == kind and fragment in problem["message"] for problem in shown["problems"])
        assert fragment in refused.json()["error"]["message"]
    assert engine.launch_count() == 0


def test_an_approval_declaring_more_outputs_than_the_engine_supports_is_refused_before_launch(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit(complete_run_config(budget={"seeds": [1, 2], "output_count": 2}))
    with open_studio(baseline.path, engine) as studio:
        shown = studio.get("/api/project/run-config").json()
        refused = approve(studio, version)

    assert shown["render_count"] == 2
    assert shown["can_approve"] is False
    assert [problem["kind"] for problem in shown["problems"]] == ["output_capacity_exceeded"]
    assert refused.status_code == 422
    error = refused.json()["error"]
    assert error["kind"] == "output_capacity_exceeded"
    assert "2" in error["message"]
    assert "1" in error["message"]
    assert engine.launch_count() == 0


def test_the_attempt_records_what_was_approved_and_the_engine_runs_exactly_the_committed_workflow(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    (baseline.path / "workflows").mkdir()
    (baseline.path / "workflows" / "baseline.json").write_bytes(b'{"uncommitted": "edit"}')
    with open_studio(baseline.path, engine) as studio:
        attempt = approve(studio, version).json()
        (launch,) = engine.await_launches(1)

    assert attempt["run_config_version"] == version
    assert attempt["seeds"] == [1234]
    assert attempt["output_count"] == 1
    assert attempt["bindings"] == [{"slot": SLOT, "reference": REFERENCE, "purpose": "structure"}]
    assert launch.workflow == WORKFLOW_BYTES
    assert launch.seeds == [1234]
    assert launch.output_count == 1
    assert launch.evaluation_version == EVALUATION_VERSION
    assert [binding["slot"] for binding in launch.bindings] == [SLOT]
    assert Path(launch.bindings[0]["reference_file"]).read_bytes() == PNG


def test_viewing_drafting_and_navigating_never_start_a_render(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        studio.get("/api/studio")
        studio.get("/api/project/run-config")
        studio.put("/api/project/location", json={"location": "integration"})
        studio.get("/api/project/conversations/integration")
        studio.get("/api/project/attempts/no-such-attempt")
        baseline.commit(complete_run_config(budget={"seeds": [5], "output_count": 1}))
        studio.get("/api/project/run-config")

    assert engine.launch_count() == 0


def test_approval_and_run_again_are_the_only_operations_that_can_start_a_render(tmp_path: Path) -> None:
    """A new state-changing operation fails this until its author shows it cannot start a render."""
    from trellis_studio.app import create_app

    mutating = {
        (method, path)
        for path, operations in create_app(web_root=tmp_path).openapi()["paths"].items()
        for method in operations
        if method in {"post", "put", "patch", "delete"}
    }

    assert mutating == {
        ("post", "/api/projects"),
        ("post", "/api/projects/open"),
        ("put", "/api/project/location"),
        ("post", "/api/project/approvals"),
        ("post", "/api/project/attempts/{attempt_id}/run-again"),
        # Accepting only reads the retained attempt, the proposal blobs and Main; it never reaches the engine (#169).
        ("post", "/api/project/attempts/{attempt_id}/acceptance"),
        # None of these can start a render: they store a reference, a proposal version or a fork workspace, which has
        # no engine adapter in its dependencies, or they talk to the agent.
        ("post", "/api/project/forks"),
        ("post", "/api/project/references"),
        ("post", "/api/project/proposal/versions"),
        ("post", "/api/project/conversations/integration/messages"),
        ("post", "/api/project/conversations/integration/replies/{reply_id}/stop"),
        # A fork's thread is the same agent conversation with the same tool allow-list, which has no launch tool.
        ("post", "/api/project/forks/{fork_id}/messages"),
        ("post", "/api/project/forks/{fork_id}/replies/{reply_id}/stop"),
        # Renaming rewrites the title in a fork's own record and nothing else; it has no engine adapter to reach (#198).
        ("put", "/api/project/forks/{fork_id}/title"),
    }
