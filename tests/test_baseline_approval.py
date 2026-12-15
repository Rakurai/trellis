"""Approving a baseline run config (slice #65, R1-R6; slice #120, R2): real routes and real Git, with the substitute
engine as a separate process and a fake source of installed ComfyUI node types. A version is a commit on the proposal
ref. No real render."""

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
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


def test_simultaneous_approvals_of_one_version_start_a_single_attempt(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    competitors = 8
    together = threading.Barrier(competitors)

    def approve_together() -> Response:
        together.wait()
        return approve(studio, version)

    with open_studio(baseline.path, engine) as studio:
        with ThreadPoolExecutor(competitors) as pool:
            responses = [future.result() for future in [pool.submit(approve_together) for _ in range(competitors)]]
        assert {response.status_code for response in responses} == {200}
        attempt_ids = {response.json()["attempt_id"] for response in responses}
        assert len(attempt_ids) == 1
        engine.await_launches(1)
        engine.release_render()
        await_complete(studio, attempt_ids.pop())
    assert engine.launch_count() == 1


def test_a_branch_has_at_most_one_active_attempt_and_the_next_version_waits_for_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    first_version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first = approve(studio, first_version).json()
        engine.await_launches(1)
        second_version = baseline.commit(complete_run_config(budget={"seeds": [99], "output_count": 1}))

        refused = approve(studio, second_version)

        assert refused.status_code == 409
        assert refused.json()["error"]["kind"] == "branch_has_active_attempt"
        engine.release_render()
        finished = await_complete(studio, first["attempt_id"])
        assert finished["run_config_version"] == first_version

        later = approve(studio, second_version)

        assert later.status_code == 200
        assert later.json()["attempt_id"] != first["attempt_id"]
        assert later.json()["run_config_version"] == second_version
        engine.await_launches(2)
    assert engine.launch_count() == 2


Setup = Callable[[BaselineProject, FakeNodeTypes], dict[str, object]]


def without_load_image_installed(node_types: FakeNodeTypes) -> dict[str, object]:
    node_types.availability = NodeTypesInstalled(INSTALLED - {"LoadImage"})
    return complete_run_config()


INCOMPLETE_CASES: list[tuple[str, Setup, list[tuple[str, str]]]] = [
    (
        "an image input slot with no binding",
        lambda _project, _node_types: complete_run_config(bindings=[]),
        [("slot_unbound", SLOT)],
    ),
    (
        "a binding to a reference that does not exist",
        lambda _project, _node_types: complete_run_config(
            bindings=[{"reference_id": "ref-gone", "purpose": "structure", "slot": SLOT}]
        ),
        [("reference_missing", "ref-gone")],
    ),
    (
        "no seeds",
        lambda _project, _node_types: complete_run_config(budget={"seeds": [], "output_count": 1}),
        [("seeds_missing", "seeds")],
    ),
    (
        "no output count",
        lambda _project, _node_types: complete_run_config(budget={"seeds": [1234]}),
        [("output_count_invalid", "output")],
    ),
    (
        "only an optional target",
        lambda _project, _node_types: complete_run_config(
            evaluation={
                "version": EVALUATION_VERSION,
                "checks": [
                    {
                        "id": "nice-to-have",
                        "label": "Nice to have",
                        "kind": "optional_target",
                        "scope": "aggregate",
                        "measure": "aesthetic",
                        "threshold": {"kind": "score", "direction": "at_least", "value": 0.9},
                        "evidence": "axis_score",
                    }
                ],
            }
        ),
        [("no_required_check", "required")],
    ),
    (
        "a required check with no threshold",
        lambda _project, _node_types: complete_run_config(
            evaluation={
                "version": EVALUATION_VERSION,
                "checks": [
                    {
                        "id": "half-written",
                        "label": "Half written",
                        "kind": "required",
                        "scope": "per_output",
                        "measure": "aesthetic",
                    }
                ],
            }
        ),
        [("check_underspecified", "half-written")],
    ),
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


def test_a_version_edited_after_it_was_shown_cannot_be_approved(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    shown_version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        assert studio.get("/api/project/run-config").json()["version"] == shown_version
        edited_version = baseline.commit(complete_run_config(budget={"seeds": [7], "output_count": 1}))

        refused = approve(studio, shown_version)

        assert refused.status_code == 409
        assert refused.json()["error"]["kind"] == "version_not_current"
        assert studio.get("/api/project/run-config").json()["version"] == edited_version
    assert engine.launch_count() == 0


def test_a_commit_that_is_not_a_version_of_the_run_config_cannot_be_approved(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    elsewhere = git(baseline.path, "rev-parse", "main")
    with open_studio(baseline.path, engine) as studio:
        for version in (elsewhere, "0" * 40):
            refused = approve(studio, version)
            assert refused.status_code == 409
            assert refused.json()["error"]["kind"] == "version_not_current"
    assert engine.launch_count() == 0


def test_approval_discloses_the_number_of_renders_and_no_cost(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        shown = studio.get("/api/project/run-config").json()

    assert shown["render_count"] == 1
    assert shown["problems"] == []
    assert not {"cost", "price", "estimate", "duration"} & shown.keys()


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
        # None of these can start a render: they store a reference or a proposal version, or talk to the agent.
        ("post", "/api/project/references"),
        ("post", "/api/project/proposal/versions"),
        ("post", "/api/project/conversations/integration/messages"),
        ("post", "/api/project/conversations/integration/replies/{reply_id}/stop"),
    }
