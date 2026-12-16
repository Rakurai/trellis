"""An approval whose engine command cannot be started."""

from pathlib import Path

from fastapi.testclient import TestClient

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import LOOPBACK_BASE_URL
from proposal_support import FakeNodeTypes


def test_an_unavailable_engine_command_is_a_clear_failure_that_leaves_no_active_attempt(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Path
) -> None:
    from trellis_studio.app import create_app
    from trellis_studio.engine_adapter import EngineCommands

    version = baseline.commit()
    missing = ["/nonexistent/engine-command"]
    commands = EngineCommands(missing, missing)
    app = create_app(project_path=baseline.path, engine_commands=commands, node_types=FakeNodeTypes())
    with TestClient(app, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)) as broken:
        refused = broken.post("/api/project/approvals", json={"version": version, "confirmed_real_render": True})
        shown = broken.get("/api/project/run-config").json()

    assert refused.status_code == 502
    assert refused.json()["error"]["kind"] == "engine_unavailable"
    assert "nonexistent" not in refused.json()["error"]["message"]
    assert shown["attempt_id"] is None
    assert shown["can_approve"] is True

    with open_studio(baseline.path, engine) as repaired:
        approved = repaired.post("/api/project/approvals", json={"version": version, "confirmed_real_render": True})
    assert approved.status_code == 200
    assert approved.json()["state"] == "running"
    assert len(engine.await_launches(1)) == 1
