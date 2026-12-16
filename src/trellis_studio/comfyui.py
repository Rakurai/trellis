"""The ComfyUI boundary: the only module that knows what a ComfyUI workflow means.

`ComfyUIInspector` is the studio's `NodeTypeSource`: it asks the running ComfyUI which node types are installed
(`GET /object_info`). Reading the workflow is the completeness rule's concern.
"""

import logging
import os
from urllib.parse import quote, urlsplit

import httpx

from trellis_studio.completeness import NodeTypeAvailability, NodeTypesInstalled, NodeTypesUnavailable

# httpx logs each request's full URL at INFO, which would put ComfyUI's address in the log.
logging.getLogger("httpx").setLevel(logging.WARNING)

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

    async def node_type_keys(self) -> list[str] | None:
        """The keys of `/object_info` and nothing else in it, or None when ComfyUI cannot answer in that shape."""
        catalogue = await self._get("/object_info")
        return list(catalogue) if isinstance(catalogue, dict) else None

    async def model_files(self) -> dict[str, list[object]] | None:
        """Each model folder ComfyUI lists with the files it lists in it, or None when any read fails."""
        folders = await self._get("/models")
        if not isinstance(folders, list) or not all(isinstance(folder, str) for folder in folders):
            return None
        found: dict[str, list[object]] = {}
        for folder in folders:
            if folder in ("", ".", ".."):
                return None
            files = await self._get(f"/models/{quote(folder, safe='')}")
            if not isinstance(files, list):
                return None
            found[folder] = files
        return found

    async def reported_version(self) -> object | None:
        """`system.comfyui_version` from `/system_stats`, the only field read there, or None."""
        stats = await self._get("/system_stats")
        system = stats.get("system") if isinstance(stats, dict) else None
        return system.get("comfyui_version") if isinstance(system, dict) else None

    async def _get(self, path: str) -> object | None:
        """The JSON ComfyUI answers a GET with, or None. Nothing of a failure is kept: it can hold ComfyUI text."""
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
                response = await client.get(f"{self._address}{path}")
                response.raise_for_status()
                body: object = response.json()
        except (httpx.HTTPError, ValueError):
            return None
        return body
