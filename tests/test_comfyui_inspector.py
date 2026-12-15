"""The production source of installed node types, against a fake ComfyUI at the HTTP boundary (no real ComfyUI).

Slice #120, R4: `ComfyUIInspector` is the `NodeTypeSource` the studio composes. It answers which node types ComfyUI
has installed and nothing else; links, node types, slot names and outputs are judged by the completeness rule.
"""

import asyncio

import httpx
import pytest

from trellis_studio.comfyui import (
    ADDRESS_VARIABLE,
    ComfyUIAddressInvalid,
    ComfyUIInspector,
    address_from_environment,
)
from trellis_studio.completeness import NodeTypeAvailability, NodeTypesInstalled, NodeTypesUnavailable

INSTALLED: dict[str, object] = {"LoadImage": {}, "KSampler": {}, "SaveImage": {}}
FRONTEND_ONLY = {"Reroute", "PrimitiveNode", "Note", "MarkdownNote"}


def inspector(transport: httpx.MockTransport) -> ComfyUIInspector:
    return ComfyUIInspector("http://comfy.test:8188/", transport)


def answered(transport: httpx.MockTransport) -> NodeTypeAvailability:
    return asyncio.run(inspector(transport).installed_node_types())


def test_the_installed_node_types_are_the_ones_comfyui_lists_plus_those_only_its_frontend_draws() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/object_info"
        return httpx.Response(200, json=INSTALLED)

    assert answered(httpx.MockTransport(respond)) == NodeTypesInstalled(frozenset(INSTALLED) | FRONTEND_ONLY)


def test_comfyui_being_unreachable_is_unavailable_and_never_none_installed_and_says_where_it_looked() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    found = answered(httpx.MockTransport(refuse))

    assert isinstance(found, NodeTypesUnavailable)
    assert "comfy.test:8188" in (found.reason or "")
    assert "could not be reached" in (found.reason or "")


@pytest.mark.parametrize(
    "response",
    [
        pytest.param(httpx.Response(500), id="a comfyui error response"),
        pytest.param(httpx.Response(200, content=b"not json"), id="a reply that is not json"),
        pytest.param(httpx.Response(200, json=["LoadImage"]), id="a node list that is not a catalogue"),
    ],
)
def test_a_comfyui_reply_that_cannot_be_read_is_unavailable_not_an_empty_catalogue(response: httpx.Response) -> None:
    found = answered(httpx.MockTransport(lambda request: response))

    assert isinstance(found, NodeTypesUnavailable)
    assert "comfy.test:8188" in (found.reason or "")


def test_a_bad_address_is_named_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ADDRESS_VARIABLE, "localhost:8188")

    with pytest.raises(ComfyUIAddressInvalid, match=ADDRESS_VARIABLE):
        address_from_environment()


def test_the_default_address_is_local_comfyui(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ADDRESS_VARIABLE, raising=False)

    assert address_from_environment() == "http://127.0.0.1:8188"
