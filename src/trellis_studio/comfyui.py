"""The ComfyUI boundary: the only module that knows what a ComfyUI workflow means.

Callers read an inspection through the protocols below, so any object with the same attributes (a production report
or a test fake) is accepted. `ComfyUIInspector` is the production implementation: it asks the running ComfyUI which
node types are installed (`GET /object_info`) and reads the UI-format workflow itself.

PROVISIONAL (slice #65): `docs/model.md` does not define slot naming. An image input slot is a `LoadImage` node, and
its name is the node's title, falling back to its id. Reconcile with the proposal feature.
"""

import json
import os
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from trellis_studio.completeness import NodeTypeAvailability, NodeTypesInstalled, NodeTypesUnavailable

DEFAULT_ADDRESS = "http://127.0.0.1:8188"
ADDRESS_VARIABLE = "TRELLIS_COMFYUI_URL"
IMAGE_SLOT_NODE_TYPE = "LoadImage"

# PROVISIONAL (slice #120, A15): `docs/model.md` does not say these count as installed; the merge worker's rule did.
# Node types the ComfyUI frontend draws but the server does not register, so /object_info never lists them.
_FRONTEND_ONLY_NODE_TYPES = frozenset({"Reroute", "PrimitiveNode", "Note", "MarkdownNote"})


class WorkflowProblem(Protocol):
    """A structural problem ComfyUI reports with a workflow; `kind` is ComfyUI's own open vocabulary."""

    @property
    def kind(self) -> str: ...

    @property
    def detail(self) -> str: ...


class WorkflowInspection(Protocol):
    @property
    def image_slots(self) -> frozenset[str]: ...

    @property
    def problems(self) -> tuple[WorkflowProblem, ...]: ...


class WorkflowInspector(Protocol):
    async def inspect(self, workflow: bytes) -> WorkflowInspection:
        """Report the image input slots the workflow needs and any structural problems."""
        ...


class ComfyUIAddressInvalid(ValueError):
    """The configured ComfyUI address is not an http(s) URL; the message names the setting."""


class ComfyUIUnreachable(Exception):
    """ComfyUI could not be asked, so the workflow could not be checked. The message is safe to show."""


@dataclass(frozen=True)
class Problem:
    kind: str
    detail: str


@dataclass(frozen=True)
class Inspection:
    image_slots: frozenset[str]
    problems: tuple[Problem, ...]


def validate_address(address: str) -> str:
    """The address without a trailing slash, or `ComfyUIAddressInvalid` naming the setting."""
    parts = urlsplit(address)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ComfyUIAddressInvalid(f"{ADDRESS_VARIABLE} must be an http or https address, not {address!r}.")
    return address.rstrip("/")


def address_from_environment() -> str:
    return validate_address(os.environ.get(ADDRESS_VARIABLE, DEFAULT_ADDRESS))


class ComfyUIInspector:
    def __init__(self, address: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._address = validate_address(address)
        self._transport = transport

    async def inspect(self, workflow: bytes) -> Inspection:
        installed = await self._catalogue()
        try:
            document = json.loads(workflow)
        except ValueError:
            return Inspection(frozenset(), (Problem("workflow_unreadable", "The workflow is not valid JSON."),))
        nodes = document.get("nodes") if isinstance(document, dict) else None
        if not isinstance(nodes, list):
            return Inspection(
                frozenset(), (Problem("workflow_unreadable", "The workflow is not a ComfyUI UI-format workflow."),)
            )
        nodes = [node for node in nodes if isinstance(node, dict)]
        links = document.get("links")
        return Inspection(
            frozenset(_slot_name(node) for node in nodes if node.get("type") == IMAGE_SLOT_NODE_TYPE),
            (*_uninstalled(nodes, installed), *_unresolved_links(nodes, links if isinstance(links, list) else [])),
        )

    async def installed_node_types(self) -> NodeTypeAvailability:
        """The node types ComfyUI has installed, or unavailable (never none installed) when it cannot say."""
        try:
            catalogue = await self._catalogue()
        except ComfyUIUnreachable as error:
            return NodeTypesUnavailable(reason=str(error))
        return NodeTypesInstalled(catalogue | _FRONTEND_ONLY_NODE_TYPES)

    async def _catalogue(self) -> frozenset[str]:
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
                response = await client.get(f"{self._address}/object_info")
                response.raise_for_status()
                catalogue = response.json()
        except (httpx.HTTPError, ValueError) as error:
            message = f"ComfyUI at {self._address} could not be reached to check the workflow."
            raise ComfyUIUnreachable(message) from error
        if not isinstance(catalogue, dict):
            raise ComfyUIUnreachable(f"ComfyUI at {self._address} returned an unreadable node list.")
        return frozenset(catalogue)


def _label(node: dict[str, Any]) -> str:
    return f"{node.get('type')} node {node.get('id')}"


def _slot_name(node: dict[str, Any]) -> str:
    title = node.get("title")
    return title if isinstance(title, str) and title else str(node.get("id"))


def _uninstalled(nodes: list[dict[str, Any]], installed: frozenset[str]) -> list[Problem]:
    return [
        Problem("node_type_not_installed", f"{_label(node)} uses a node type ComfyUI does not have installed.")
        for node in nodes
        if isinstance(node.get("type"), str)
        and node["type"] not in installed
        and node["type"] not in _FRONTEND_ONLY_NODE_TYPES
    ]


def _unresolved_links(nodes: list[dict[str, Any]], links: list[Any]) -> list[Problem]:
    node_ids = {node.get("id") for node in nodes}
    resolved = {
        link[0]
        for link in links
        if isinstance(link, list) and len(link) >= 5 and link[1] in node_ids and link[3] in node_ids
    }
    problems = []
    for node in nodes:
        for item in node.get("inputs") or []:
            link = item.get("link") if isinstance(item, dict) else None
            if link is not None and link not in resolved:
                problems.append(
                    Problem("unresolved_link", f"Input {item.get('name')!r} of {_label(node)} has no valid link.")
                )
    return problems
