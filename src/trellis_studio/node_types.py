"""Where the installed ComfyUI node types come from. The studio is composed with a source; none is built yet."""

from typing import Protocol

from trellis_studio.completeness import NodeTypeAvailability, NodeTypesUnavailable


class NodeTypeSource(Protocol):
    async def installed_node_types(self) -> NodeTypeAvailability: ...


class NoNodeTypeSource:
    """The default until a real source exists: the node types are unavailable, never read as none installed."""

    async def installed_node_types(self) -> NodeTypeAvailability:
        return NodeTypesUnavailable()
