"""The production workflow inspector, against a fake ComfyUI at the HTTP boundary (no real ComfyUI)."""

import asyncio
import json

import httpx
import pytest

from trellis_studio.comfyui import (
    ADDRESS_VARIABLE,
    ComfyUIAddressInvalid,
    ComfyUIInspector,
    ComfyUIUnreachable,
    address_from_environment,
)

INSTALLED: dict[str, object] = {"LoadImage": {}, "KSampler": {}, "SaveImage": {}}


def fake_comfyui(catalogue: dict[str, object] | None = None) -> httpx.MockTransport:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/object_info"
        return httpx.Response(200, json=INSTALLED if catalogue is None else catalogue)

    return httpx.MockTransport(respond)


def workflow(nodes: list[dict[str, object]], links: list[list[object]]) -> bytes:
    return json.dumps({"nodes": nodes, "links": links}).encode()


def load_image(node_id: int, title: str | None = None) -> dict[str, object]:
    node: dict[str, object] = {"id": node_id, "type": "LoadImage", "inputs": []}
    if title:
        node["title"] = title
    return node


def save_image(node_id: int, link: int | None) -> dict[str, object]:
    return {"id": node_id, "type": "SaveImage", "inputs": [{"name": "images", "type": "IMAGE", "link": link}]}


def inspector(transport: httpx.MockTransport) -> ComfyUIInspector:
    return ComfyUIInspector("http://comfy.test:8188/", transport)


def test_a_valid_workflow_reports_no_problems_and_its_image_slots() -> None:
    document = workflow([load_image(1, "subject"), save_image(2, 7)], [[7, 1, 0, 2, 0, "IMAGE"]])

    inspection = asyncio.run(inspector(fake_comfyui()).inspect(document))

    assert inspection.problems == ()
    assert inspection.image_slots == frozenset({"subject"})


def test_an_unresolved_link_is_a_problem_naming_the_input() -> None:
    document = workflow([load_image(1), save_image(2, 9)], [])

    inspection = asyncio.run(inspector(fake_comfyui()).inspect(document))

    assert [problem.kind for problem in inspection.problems] == ["unresolved_link"]
    assert "images" in inspection.problems[0].detail
    assert "node 2" in inspection.problems[0].detail


def test_an_uninstalled_node_type_is_a_problem_naming_the_type() -> None:
    document = workflow([{"id": 3, "type": "FancyUpscale", "inputs": []}, {"id": 4, "type": "Reroute"}], [])

    inspection = asyncio.run(inspector(fake_comfyui()).inspect(document))

    assert [problem.kind for problem in inspection.problems] == ["node_type_not_installed"]
    assert "FancyUpscale" in inspection.problems[0].detail


def test_an_image_slot_without_a_title_is_named_by_the_node_id() -> None:
    document = workflow([load_image(5), load_image(6, "face")], [])

    inspection = asyncio.run(inspector(fake_comfyui()).inspect(document))

    assert inspection.image_slots == frozenset({"5", "face"})


def test_a_file_that_is_not_a_workflow_is_a_problem_not_a_crash() -> None:
    for content in (b"not json", b'{"prompt": {}}'):
        inspection = asyncio.run(inspector(fake_comfyui()).inspect(content))
        assert [problem.kind for problem in inspection.problems] == ["workflow_unreadable"]


def test_comfyui_being_unreachable_is_a_typed_failure() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ComfyUIUnreachable, match=r"comfy\.test:8188"):
        asyncio.run(inspector(httpx.MockTransport(refuse)).inspect(workflow([], [])))


def test_a_comfyui_error_response_is_the_same_typed_failure() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(500))

    with pytest.raises(ComfyUIUnreachable):
        asyncio.run(inspector(transport).inspect(workflow([], [])))


def test_a_bad_address_is_named_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ADDRESS_VARIABLE, "localhost:8188")

    with pytest.raises(ComfyUIAddressInvalid, match=ADDRESS_VARIABLE):
        address_from_environment()


def test_the_default_address_is_local_comfyui(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ADDRESS_VARIABLE, raising=False)

    assert address_from_environment() == "http://127.0.0.1:8188"
