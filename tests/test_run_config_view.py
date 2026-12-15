"""The run config view: what the newest proposal version shows and why it cannot be approved yet (slice #120, R2)."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baseline_support import BaselineProject, complete_run_config
from conftest import LOOPBACK_BASE_URL, git
from proposal_support import FakeNodeTypes
from test_baseline_approval import INCOMPLETE_CASES, Setup
from trellis_studio.node_types import NodeTypeSource


@contextmanager
def view_studio(project: Path, node_types: NodeTypeSource | None = None) -> Iterator[TestClient]:
    from trellis_studio.app import create_app

    app = create_app(project_path=project, node_types=node_types or FakeNodeTypes())
    with TestClient(app, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)) as client:
        yield client


@pytest.mark.parametrize(
    ("setup", "named"), [case[1:] for case in INCOMPLETE_CASES], ids=[case[0] for case in INCOMPLETE_CASES]
)
def test_each_incomplete_case_is_shown_with_the_named_item_and_cannot_be_approved(
    baseline: BaselineProject, setup: Setup, named: list[tuple[str, str]]
) -> None:
    node_types = FakeNodeTypes()
    baseline.commit(setup(baseline, node_types))
    with view_studio(baseline.path, node_types) as studio:
        shown = studio.get("/api/project/run-config").json()

    assert shown["complete"] is False
    assert shown["can_approve"] is False
    for kind, fragment in named:
        assert any(problem["kind"] == kind and fragment in problem["message"] for problem in shown["problems"])


def test_a_complete_run_config_shows_its_version_and_render_count_with_no_cost(baseline: BaselineProject) -> None:
    version = baseline.commit()
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config").json()

    assert shown == {
        "branch": "integration",
        "version": version,
        "complete": True,
        "problems": [],
        "render_count": 1,
        "can_approve": True,
        "attempt_id": None,
        "attempts": [],
        "can_run_again": False,
    }


def test_the_version_is_the_newest_commit_of_the_proposal_ref_whatever_else_is_committed(
    baseline: BaselineProject,
) -> None:
    first = baseline.commit()
    (baseline.path / "notes.txt").write_text("unrelated")
    git(baseline.path, "add", "notes.txt")
    git(baseline.path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "Unrelated")
    with view_studio(baseline.path) as studio:
        shown_first = studio.get("/api/project/run-config").json()["version"]
        second = baseline.commit(complete_run_config(budget={"seeds": [7], "output_count": 1}))
        assert studio.get("/api/project/run-config").json()["version"] == second
    assert shown_first == first
    assert first != second
    assert git(baseline.path, "rev-parse", "refs/trellis/proposal/integration~1") == first


def test_the_view_reads_committed_content_and_not_the_working_tree(baseline: BaselineProject) -> None:
    version = baseline.commit()
    (baseline.path / "run-config.json").write_text(json.dumps(complete_run_config(budget={"seeds": []})))
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config").json()

    assert shown["version"] == version
    assert shown["complete"] is True


def test_a_run_config_on_the_integration_branch_is_not_a_version(baseline: BaselineProject) -> None:
    """Slice #120, R2: approval once read `run-config.json` from a branch named `integration`; it no longer does."""
    git(baseline.path, "checkout", "-b", "integration")
    (baseline.path / "run-config.json").write_text(json.dumps(complete_run_config()))
    (baseline.path / "workflows").mkdir()
    (baseline.path / "workflows" / "baseline.json").write_bytes(b'{"nodes": [], "links": []}')
    git(baseline.path, "add", "run-config.json", "workflows")
    git(baseline.path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "Old arrangement")
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 404
    assert shown.json()["error"]["kind"] == "run_config_missing"


def test_a_project_with_no_proposal_version_is_a_visible_absence(baseline: BaselineProject) -> None:
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 404
    assert shown.json()["error"]["kind"] == "run_config_missing"


def test_a_run_config_that_does_not_parse_is_a_visible_failure_not_an_empty_config(baseline: BaselineProject) -> None:
    baseline.commit({"workflow": {"path": "workflow.json"}, "budget": "not an object"})
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 422
    assert shown.json()["error"]["kind"] == "run_config_invalid"


def test_a_file_that_is_not_json_is_a_visible_failure(baseline: BaselineProject) -> None:
    baseline.commit()
    baseline.commit_text("{ broken")
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 422
    assert shown.json()["error"]["kind"] == "run_config_invalid"


def test_a_workflow_that_is_not_in_the_tree_is_named_as_a_problem(baseline: BaselineProject) -> None:
    baseline.commit(complete_run_config(workflow={"path": "missing-workflow.json"}))
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config").json()

    assert shown["can_approve"] is False
    assert any(
        problem["kind"] == "workflow_unreadable" and "missing-workflow.json" in problem["message"]
        for problem in shown["problems"]
    )


def test_the_view_needs_an_open_project() -> None:
    from trellis_studio.app import create_app

    with TestClient(
        create_app(node_types=FakeNodeTypes()), base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)
    ) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 409
    assert shown.json()["error"]["kind"] == "no_project_open"

