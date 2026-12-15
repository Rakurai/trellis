"""Image input slots and outputs as the run config contract names them, from approval to the engine launch (slice #120,
R3). A slot is a `LoadImage` or `LoadImageMask` node named by its title or, with none, by its type and node id; the
outputs are `SaveImage` nodes. The studio's source of node types is the production `ComfyUIInspector` over a fake
ComfyUI, so no second rule for slots or outputs can stand in for the completeness rule."""

import json
from pathlib import Path

import httpx

from baseline_support import PNG, REFERENCE, BaselineProject, SubstituteEngine, complete_run_config, open_studio
from trellis_studio.comfyui import ComfyUIInspector

MASK_REFERENCE = "cd" * 16
CATALOGUE: dict[str, object] = {"LoadImage": {}, "LoadImageMask": {}, "SaveImage": {}, "PreviewImage": {}}


def comfyui() -> ComfyUIInspector:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=CATALOGUE))
    return ComfyUIInspector("http://comfy.test:8188", transport)


def workflow(*nodes: dict[str, object]) -> bytes:
    return json.dumps({"nodes": list(nodes), "links": []}, indent=1).encode()


def image_input(node_id: int, node_type: str, title: str | None = None) -> dict[str, object]:
    node: dict[str, object] = {"id": node_id, "type": node_type, "inputs": [], "outputs": []}
    if title:
        node["title"] = title
    return node


def output(node_id: int, node_type: str = "SaveImage") -> dict[str, object]:
    return {"id": node_id, "type": node_type, "inputs": [{"name": "images", "type": "IMAGE", "link": None}]}


def bound(*slots_by_reference: tuple[str, str]) -> list[dict[str, str]]:
    return [{"reference_id": ref, "purpose": "structure", "slot": slot} for ref, slot in slots_by_reference]


def test_a_mask_input_without_a_title_is_a_slot_named_by_its_type_and_id_and_the_launch_binds_that_name(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.add_reference(MASK_REFERENCE, b"\x89PNG\r\n\x1a\nthe-mask")
    document = workflow(image_input(4, "LoadImage", "Pose"), image_input(12, "LoadImageMask"), output(9))
    config = complete_run_config(bindings=bound((REFERENCE, "Pose"), (MASK_REFERENCE, "LoadImageMask 12")))
    version = baseline.commit(config, document)
    with open_studio(baseline.path, engine, comfyui()) as studio:
        shown = studio.get("/api/project/run-config").json()
        started = studio.post("/api/project/approvals", json={"version": version}).json()
        (launch,) = engine.await_launches(1)

    assert (shown["complete"], shown["problems"]) == (True, [])
    assert [(b["slot"], b["reference"]) for b in started["bindings"]] == [
        ("Pose", REFERENCE),
        ("LoadImageMask 12", MASK_REFERENCE),
    ]
    assert [b["slot"] for b in launch.bindings] == ["Pose", "LoadImageMask 12"]
    assert [Path(b["reference_file"]).read_bytes() for b in launch.bindings] == [PNG, b"\x89PNG\r\n\x1a\nthe-mask"]


def test_an_input_named_by_its_node_id_alone_is_not_a_slot_so_the_mask_is_unbound_and_the_binding_unknown(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    document = workflow(image_input(12, "LoadImageMask"), output(9))
    version = baseline.commit(complete_run_config(bindings=bound((REFERENCE, "12"))), document)
    with open_studio(baseline.path, engine, comfyui()) as studio:
        shown = studio.get("/api/project/run-config").json()
        refused = studio.post("/api/project/approvals", json={"version": version})

    named = {(problem["kind"], problem["message"]) for problem in shown["problems"]}
    assert {kind for kind, _ in named} == {"slot_unbound", "binding_slot_unknown"}
    assert any("LoadImageMask 12" in message for _, message in named)
    assert refused.status_code == 422
    assert refused.json()["error"]["kind"] == "run_config_incomplete"
    assert engine.launch_count() == 0


def test_a_workflow_whose_only_output_is_not_a_save_image_node_is_incomplete_and_never_approved(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    document = workflow(image_input(4, "LoadImage", "Pose"), output(9, "PreviewImage"))
    version = baseline.commit(complete_run_config(bindings=bound((REFERENCE, "Pose"))), document)
    with open_studio(baseline.path, engine, comfyui()) as studio:
        shown = studio.get("/api/project/run-config").json()
        refused = studio.post("/api/project/approvals", json={"version": version})

    assert shown["can_approve"] is False
    assert [problem["kind"] for problem in shown["problems"]] == ["no_output_node"]
    assert refused.status_code == 422
    assert refused.json()["error"]["kind"] == "run_config_incomplete"
    assert engine.launch_count() == 0


def test_two_inputs_with_one_title_are_ambiguous_and_the_version_cannot_be_approved(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    document = workflow(image_input(4, "LoadImage", "Pose"), image_input(5, "LoadImageMask", "Pose"), output(9))
    version = baseline.commit(complete_run_config(bindings=bound((REFERENCE, "Pose"))), document)
    with open_studio(baseline.path, engine, comfyui()) as studio:
        shown = studio.get("/api/project/run-config").json()
        refused = studio.post("/api/project/approvals", json={"version": version})

    assert [problem["kind"] for problem in shown["problems"]] == ["slot_name_ambiguous"]
    assert refused.status_code == 422
    assert engine.launch_count() == 0
