"""The ComfyUI boundary: the only module that knows what a ComfyUI workflow means.

`ComfyUIInspector` is the studio's `NodeTypeSource`: it asks the running ComfyUI which node types are installed
(`GET /object_info`). Reading the workflow is the completeness rule's concern.
"""

import os
from urllib.parse import urlsplit

import httpx

from trellis_studio.completeness import NodeTypeAvailability, NodeTypesInstalled, NodeTypesUnavailable

DEFAULT_ADDRESS = "http://127.0.0.1:8188"
ADDRESS_VARIABLE = "TRELLIS_COMFYUI_URL"

# PROVISIONAL (slice #120, A15): `docs/model.md` does not say these count as installed; the merge worker's rule did.
# Node types the ComfyUI frontend draws but the server does not register, so /object_info never lists them.
_FRONTEND_ONLY_NODE_TYPES = frozenset({"Reroute", "PrimitiveNode", "Note", "MarkdownNote"})


class ComfyUIAddressInvalid(ValueError):
    """The configured ComfyUI address is not an http(s) URL; the message names the setting."""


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

    async def installed_node_types(self) -> NodeTypeAvailability:
        """The node types ComfyUI has installed, or unavailable (never none installed) when it cannot say."""
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
                response = await client.get(f"{self._address}/object_info")
                response.raise_for_status()
                catalogue = response.json()
        except (httpx.HTTPError, ValueError):
            message = f"ComfyUI at {self._address} could not be reached to check the workflow."
            return NodeTypesUnavailable(reason=message)
        if not isinstance(catalogue, dict):
            return NodeTypesUnavailable(reason=f"ComfyUI at {self._address} returned an unreadable node list.")
        return NodeTypesInstalled(frozenset(catalogue) | _FRONTEND_ONLY_NODE_TYPES)
