"""The run config view: what the integration branch's current run config shows and why it cannot be approved yet."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baseline_support import (
    RUN_CONFIG_FILE,
    BaselineProject,
    FakeInspector,
    Inspection,
    complete_run_config,
)
from conftest import LOOPBACK_BASE_URL, git
from test_baseline_approval import INCOMPLETE_CASES, Setup


@contextmanager
def view_studio(project: Path, inspector: FakeInspector | None = None) -> Iterator[TestClient]:
    from trellis_studio.app import create_app

    app = create_app(project_path=project, workflow_inspector=inspector or FakeInspector())
    with TestClient(app, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)) as client:
        yield client


@pytest.mark.parametrize(
    ("setup", "named"), [case[1:] for case in INCOMPLETE_CASES], ids=[case[0] for case in INCOMPLETE_CASES]
)
def test_each_incomplete_case_is_shown_with_the_named_item_and_cannot_be_approved(
    baseline: BaselineProject, setup: Setup, named: list[tuple[str, str]]
) -> None:
    inspector = FakeInspector()
    baseline.commit(setup(baseline, inspector))
    with view_studio(baseline.path, inspector) as studio:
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
    }


def test_the_version_is_the_latest_commit_touching_the_run_config_or_its_workflow(baseline: BaselineProject) -> None:
    baseline.commit()
    (baseline.path / "notes.txt").write_text("unrelated")
    git(baseline.path, "add", "notes.txt")
    git(baseline.path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "Unrelated")
    with view_studio(baseline.path) as studio:
        first = studio.get("/api/project/run-config").json()["version"]
        second = baseline.commit(complete_run_config(budget={"seeds": [7], "output_count": 1}))
        assert studio.get("/api/project/run-config").json()["version"] == second
    assert first != second
    assert first != git(baseline.path, "rev-parse", "integration~1")


def test_the_view_reads_committed_content_and_not_the_working_tree(baseline: BaselineProject) -> None:
    version = baseline.commit()
    (baseline.path / RUN_CONFIG_FILE).write_text(json.dumps(complete_run_config(budget={"seeds": []})))
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config").json()

    assert shown["version"] == version
    assert shown["complete"] is True


def test_a_branch_without_a_run_config_is_a_visible_absence(baseline: BaselineProject) -> None:
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 404
    assert shown.json()["error"]["kind"] == "run_config_missing"


def test_a_run_config_that_does_not_parse_is_a_visible_failure_not_an_empty_config(baseline: BaselineProject) -> None:
    baseline.commit({"workflow": "workflow.json", "budget": "not an object"})
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 422
    assert shown.json()["error"]["kind"] == "run_config_invalid"


def test_a_file_that_is_not_json_is_a_visible_failure(baseline: BaselineProject) -> None:
    baseline.commit()
    (baseline.path / RUN_CONFIG_FILE).write_text("{ broken")
    git(baseline.path, "add", RUN_CONFIG_FILE)
    git(baseline.path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "Break it")
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 422
    assert shown.json()["error"]["kind"] == "run_config_invalid"


def test_a_workflow_that_is_not_in_the_tree_is_named_as_a_problem(baseline: BaselineProject) -> None:
    baseline.commit(complete_run_config(workflow="missing-workflow.json"))
    with view_studio(baseline.path) as studio:
        shown = studio.get("/api/project/run-config").json()

    assert shown["can_approve"] is False
    assert any(
        problem["kind"] == "workflow_invalid" and "missing-workflow.json" in problem["message"]
        for problem in shown["problems"]
    )


def test_the_workflow_inspector_receives_the_committed_workflow_bytes(baseline: BaselineProject) -> None:
    from baseline_support import WORKFLOW_BYTES

    received: list[bytes] = []

    class Recording(FakeInspector):
        async def inspect(self, workflow: bytes) -> Inspection:
            received.append(workflow)
            return await super().inspect(workflow)

    baseline.commit()
    with view_studio(baseline.path, Recording()) as studio:
        studio.get("/api/project/run-config")

    assert received == [WORKFLOW_BYTES]


def test_a_studio_without_a_workflow_inspector_names_the_missing_configuration(baseline: BaselineProject) -> None:
    from trellis_studio.app import create_app
    from trellis_studio.run_config import WorkflowInspectorNotConfigured

    baseline.commit()
    app = create_app(project_path=baseline.path)
    with TestClient(
        app, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000), raise_server_exceptions=True
    ) as studio, pytest.raises(WorkflowInspectorNotConfigured):
        studio.get("/api/project/run-config")


def test_the_view_needs_an_open_project() -> None:
    from trellis_studio.app import create_app

    with TestClient(
        create_app(workflow_inspector=FakeInspector()), base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)
    ) as studio:
        shown = studio.get("/api/project/run-config")

    assert shown.status_code == 409
    assert shown.json()["error"]["kind"] == "no_project_open"

