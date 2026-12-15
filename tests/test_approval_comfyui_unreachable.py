"""ComfyUI being unreachable while a run config is checked keeps its own explanation, and is never read as "no node
types installed" (slices #65 and #120, R4). The source is the production `ComfyUIInspector` over a fake ComfyUI at the
HTTP boundary."""

import httpx
from fastapi.testclient import TestClient

from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from conftest import LOOPBACK_BASE_URL
from trellis_studio.comfyui import ComfyUIInspector

ADDRESS = "http://comfy.test:8188"


def comfyui(reachable: bool) -> ComfyUIInspector:
    def respond(request: httpx.Request) -> httpx.Response:
        if not reachable:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json={"LoadImage": {}, "SaveImage": {}})

    return ComfyUIInspector(ADDRESS, httpx.MockTransport(respond))


def test_an_unreachable_comfyui_is_told_to_the_operator_and_starts_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine, comfyui(reachable=False)) as studio:
        shown = studio.get("/api/project/run-config")
        refused = studio.post("/api/project/approvals", json={"version": version})

    for response in (shown, refused):
        assert response.status_code == 502
        assert response.json()["error"]["kind"] == "comfyui_unreachable"
        assert "comfy.test:8188" in response.json()["error"]["message"]
        assert "could not be reached" in response.json()["error"]["message"]
    assert engine.launch_count() == 0


def test_a_reachable_comfyui_that_has_every_node_type_makes_a_complete_version_approvable(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine, comfyui(reachable=True)) as studio:
        shown = studio.get("/api/project/run-config").json()
        approved = studio.post("/api/project/approvals", json={"version": version})

    assert (shown["version"], shown["complete"], shown["can_approve"]) == (version, True, True)
    assert approved.status_code == 200
    assert len(engine.await_launches(1)) == 1


def test_an_attempt_is_read_without_asking_comfyui_so_it_survives_comfyui_being_down(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    from trellis_studio.app import create_app

    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = studio.post("/api/project/approvals", json={"version": version}).json()["attempt_id"]
        engine.await_launches(1)
        engine.release_render()
        wait_until(
            lambda: studio.get(f"/api/project/attempts/{attempt_id}").json()["state"] == "complete",
            "the attempt to complete",
        )
        finished = studio.get(f"/api/project/attempts/{attempt_id}").json()

    down = create_app(project_path=baseline.path, engine_command=engine.command, node_types=comfyui(reachable=False))
    with TestClient(down, base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000)) as reopened:
        shown = reopened.get(f"/api/project/attempts/{attempt_id}")
        again = reopened.post("/api/project/approvals", json={"version": version})

    assert shown.status_code == 200
    assert shown.json() == finished
    assert again.status_code == 200
    assert again.json()["attempt_id"] == attempt_id
    assert engine.launch_count() == 1
