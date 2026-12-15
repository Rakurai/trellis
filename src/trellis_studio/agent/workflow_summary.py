"""What the agent may see of a stored workflow: structure and non-text widget values, never text.

Without a node's schema a free-text value cannot be told from a model name or a path, so every string widget value
is withheld and counted.
"""

from trellis_studio.proposal import WorkflowGraph


def _widget_values(node: dict[str, object]) -> list[object]:
    raw = node.get("widgets_values")
    values = list(raw.values()) if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    return values


def summarize(graph: WorkflowGraph, document: object) -> dict[str, object]:
    """The graph's nodes, links and slots with each node's numeric and boolean widget values."""
    stored = document.get("nodes") if isinstance(document, dict) else None
    widgets: dict[str, list[object]] = {
        str(node.get("id")): _widget_values(node) for node in stored or [] if isinstance(node, dict)
    }
    nodes: list[dict[str, object]] = []
    for node in graph.nodes:
        values = widgets.get(node.id, [])
        nodes.append(
            {
                "id": node.id,
                "type": node.type,
                "title": node.title,
                "widget_values": [value for value in values if isinstance(value, bool | int | float)],
                "text_values_withheld": sum(1 for value in values if isinstance(value, str)),
            }
        )
    return {
        "nodes": nodes,
        "links": [link.model_dump(mode="json") for link in graph.links],
        "image_slots": graph.image_slots,
    }
