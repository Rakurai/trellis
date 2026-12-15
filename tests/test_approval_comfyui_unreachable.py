"""ComfyUI being unreachable while a run config is checked is reported as such (slice #65, engine-unavailable)."""

from fastapi.testclient import TestClient

from baseline_support import BaselineProject, SubstituteEngine
from conftest import LOOPBACK_BASE_URL
from trellis_studio.comfyui import ComfyUIUnreachable


class UnreachableInspector:
    async def inspect(self, workflow: bytes) -> None:
        raise ComfyUIUnreachable("ComfyUI at http://comfy.test:8188 could not be reached to check the workflow.")


def test_an_unreachable_comfyui_is_told_to_the_operator_and_starts_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    from trellis_studio.app import create_app

    version = baseline.commit()
    app = create_app(project_path=baseline.path, engine_command=["unused"], workflow_inspector=UnreachableInspector())  # type: ignore[arg-type]
    with TestClient(app, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)) as studio:
        shown = studio.get("/api/project/run-config")
        refused = studio.post("/api/project/approvals", json={"version": version})

    for response in (shown, refused):
        assert response.status_code == 502
        assert response.json()["error"]["kind"] == "comfyui_unreachable"
        assert "could not be reached" in response.json()["error"]["message"]
    assert engine.launch_count() == 0
