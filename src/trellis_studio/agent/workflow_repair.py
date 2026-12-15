"""Making a drafted workflow checkable: the stale link counters the spike found, and what a refusal should say."""

import json

from trellis_studio.completeness import is_ui_workflow

REFUSED = (
    "The workflow is not a ComfyUI UI-format workflow, which is a JSON object whose \"nodes\" and \"links\" are "
    "lists. Nothing was saved. Send it in UI format, as ComfyUI's Save exports it."
)
REFUSED_API_FORMAT = (
    "The workflow is in ComfyUI's API format (nodes keyed by id, each with a class_type), which Trellis does not "
    "accept. Nothing was saved. Send it in UI format, with \"nodes\" and \"links\" lists, as ComfyUI's Save exports it."
)
REFUSED_TEXT = (
    "The workflow text is not valid JSON, so it is not a ComfyUI UI-format workflow. Nothing was saved. Send a JSON "
    "object with \"nodes\" and \"links\" lists, or the same as JSON text."
)


def _identifier(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _looks_like_api_format(document: object) -> bool:
    if not isinstance(document, dict) or not document:
        return False
    return all(isinstance(node, dict) and "class_type" in node for node in document.values())


def checked(workflow: object) -> tuple[dict[str, object] | None, str]:
    """The UI-format document with its counters repaired, or None and the reason in words."""
    document = workflow
    if isinstance(workflow, str):
        try:
            document = json.loads(workflow)
        except ValueError:
            return None, REFUSED_TEXT
    if not isinstance(document, dict) or not is_ui_workflow(document):
        return None, REFUSED_API_FORMAT if _looks_like_api_format(document) else REFUSED
    return repaired(document), ""


def repaired(document: dict[str, object]) -> dict[str, object]:
    """A copy whose `last_node_id` and `last_link_id` are at least the largest identifier present."""
    nodes, links = document["nodes"], document["links"]
    assert isinstance(nodes, list) and isinstance(links, list)
    largest_node = max((_identifier(node.get("id")) for node in nodes if isinstance(node, dict)), default=0)
    largest_link = max((_identifier(link[0]) for link in links if isinstance(link, list) and link), default=0)
    return document | {
        "last_node_id": max(_identifier(document.get("last_node_id")), largest_node),
        "last_link_id": max(_identifier(document.get("last_link_id")), largest_link),
    }


def stored_text(document: dict[str, object]) -> str:
    return json.dumps(document, indent=2) + "\n"
