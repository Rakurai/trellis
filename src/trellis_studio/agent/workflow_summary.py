"""What the agent sees of a stored workflow at a glance: structure and every widget value, in the stored order.

The summary is light by design (no layout, no node properties). It states how long the stored text is, so the original
is one `read_workflow_text` call away whenever its exact form matters.
"""

from trellis_studio.proposal import WorkflowGraph


def _widget_values(node: dict[str, object]) -> list[object]:
    raw = node.get("widgets_values")
    values = list(raw.values()) if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    return values


def summarize(graph: WorkflowGraph, document: object, original_characters: int) -> dict[str, object]:
    """The graph's nodes, links and slots with each node's widget values as stored, in source order."""
    stored = document.get("nodes") if isinstance(document, dict) else None
    widgets: dict[str, list[object]] = {
        str(node.get("id")): _widget_values(node) for node in stored or [] if isinstance(node, dict)
    }
    nodes: list[dict[str, object]] = [
        {"id": node.id, "type": node.type, "title": node.title, "widget_values": widgets.get(node.id, [])}
        for node in graph.nodes
    ]
    return {
        "nodes": nodes,
        "links": [link.model_dump(mode="json") for link in graph.links],
        "image_slots": graph.image_slots,
        "original_characters": original_characters,
    }
