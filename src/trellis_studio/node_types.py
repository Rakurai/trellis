"""Where the installed ComfyUI node types come from. The studio is composed with a source."""

from typing import Protocol

from trellis_studio.completeness import NodeTypeAvailability


class NodeTypeSource(Protocol):
    async def installed_node_types(self) -> NodeTypeAvailability: ...

