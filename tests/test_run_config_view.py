"""The run config view: what the newest proposal version shows and why it cannot be approved yet (slice #120, R2)."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

from baseline_support import BaselineProject
from conftest import LOOPBACK_BASE_URL
from proposal_support import FakeNodeTypes
from trellis_studio.completeness import NodeTypeSource


@contextmanager
def view_studio(project: Path, node_types: NodeTypeSource | None = None) -> Iterator[TestClient]:
    from trellis_studio.app import create_app

    app = create_app(project_path=project, node_types=node_types or FakeNodeTypes())
    with TestClient(app, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)) as client:
        yield client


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
