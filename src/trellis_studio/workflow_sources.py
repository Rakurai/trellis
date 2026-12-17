"""What changed in a project's committed workflow sources between two revisions.

The sources are `template.json` (node id to `class_type` and `inputs`) and the producer's surface documents under
`surfaces/` (surface file, node id, input name, value). Each source is read from pinned bytes and compared with its
counterpart independently, so a template-only edit and a surface-only edit are both reported whatever the other source
says. The summary describes edits to the sources, not the effective rendered workflow.

Reading is bounded and safe: size and depth are limited before any data expands, duplicate keys, aliases, anchors,
explicit tags, non-finite numbers and values outside JSON are refused, and nothing is constructed from a tag.
"""

import json
from collections.abc import Iterator, Mapping
from typing import Literal

import yaml
from pydantic import BaseModel, JsonValue

TEMPLATE_PATH = "template.json"
SURFACE_PATHS = tuple(f"surfaces/{name}" for name in ("prompts.yaml", "sampler.yaml", "model.yaml", "misc.yaml"))
SOURCE_PATHS = (TEMPLATE_PATH, *SURFACE_PATHS)
MAX_SOURCE_BYTES = 262_144
MAX_DEPTH = 32
_MAX_EVENTS = 50_000

Change = Literal["added", "changed", "removed"]
Inputs = dict[str, dict[str, JsonValue]]
"""Node id to input name to value."""


class SourceMissing(Exception):
    """A source one revision records is absent from the other."""


class SourceUnreadable(Exception):
    """A source is oversized, not a plain file, malformed or of an unsupported structure."""


class WorkflowChange(BaseModel):
    node: str
    class_type: str | None
    """The node's class in the selected template, else the base's; null when neither template has the node."""
    input: str
    change: Change
    before: JsonValue
    after: JsonValue
    """An absent side is null."""


def _plain(value: object, depth: int = 0) -> JsonValue:
    """The value if it is JSON data of bounded depth with finite numbers and string keys, else unreadable."""
    if depth > MAX_DEPTH:
        raise SourceUnreadable
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise SourceUnreadable
        return value
    if isinstance(value, list):
        return [_plain(item, depth + 1) for item in value]
    if isinstance(value, dict):
        converted: dict[str, JsonValue] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise SourceUnreadable
            converted[key] = _plain(item, depth + 1)
        return converted
    raise SourceUnreadable


def _text(content: bytes) -> str:
    if len(content) > MAX_SOURCE_BYTES:
        raise SourceUnreadable
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        raise SourceUnreadable from None


def _json_depth_ok(text: str) -> bool:
    """Nesting depth of JSON text, counted outside strings before any value is built."""
    depth = 0
    in_string = escaped = False
    for character in text:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
        elif character in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return False
        elif character in "]}":
            depth -= 1
    return True


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise SourceUnreadable
    return dict(pairs)


def _refuse_constant(_: str) -> object:
    raise SourceUnreadable


def _load_json(content: bytes) -> object:
    text = _text(content)
    if not _json_depth_ok(text):
        raise SourceUnreadable
    try:
        return json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_refuse_constant)
    except (ValueError, RecursionError):
        raise SourceUnreadable from None


class _UniqueKeyLoader(yaml.SafeLoader):
    """The safe loader, refusing a mapping that states a key twice."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[object, object]:
        keys = [self.construct_object(key_node, deep=True) for key_node, _ in node.value]
        try:
            if len(set(keys)) != len(keys):
                raise SourceUnreadable
        except TypeError:
            raise SourceUnreadable from None
        return super().construct_mapping(node, deep)


def _check_events(text: str) -> None:
    """Refuse aliases, anchors, explicit tags, excess depth and excess size from the event stream, which builds no
    value, so nothing is expanded before the limits hold."""
    depth = 0
    for count, event in enumerate(yaml.parse(text, Loader=yaml.SafeLoader), start=1):
        if count > _MAX_EVENTS or isinstance(event, yaml.AliasEvent):
            raise SourceUnreadable
        if getattr(event, "anchor", None) is not None or getattr(event, "tag", None) is not None:
            raise SourceUnreadable
        if isinstance(event, yaml.CollectionStartEvent):
            depth += 1
            if depth > MAX_DEPTH:
                raise SourceUnreadable
        elif isinstance(event, yaml.CollectionEndEvent):
            depth -= 1


def _load_yaml(content: bytes) -> object:
    text = _text(content)
    try:
        _check_events(text)
        return yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - a SafeLoader subclass
    except (yaml.YAMLError, ValueError, TypeError, RecursionError):
        raise SourceUnreadable from None


def _node_inputs(document: JsonValue) -> Inputs:
    if not isinstance(document, dict):
        raise SourceUnreadable
    nodes: Inputs = {}
    for node, value in document.items():
        if not isinstance(value, dict):
            raise SourceUnreadable
        nodes[node] = value
    return nodes


def read_template(content: bytes) -> tuple[Inputs, dict[str, str]]:
    """The template's inputs by node and its class type by node."""
    document = _plain(_load_json(content))
    if not isinstance(document, dict):
        raise SourceUnreadable
    inputs: Inputs = {}
    classes: dict[str, str] = {}
    for node, body in document.items():
        if not isinstance(body, dict):
            raise SourceUnreadable
        declared = body.get("inputs", {})
        class_type = body.get("class_type")
        if not isinstance(declared, dict) or (class_type is not None and not isinstance(class_type, str)):
            raise SourceUnreadable
        inputs[node] = declared
        if class_type is not None:
            classes[node] = class_type
    return inputs, classes


def read_surface(content: bytes) -> Inputs:
    """A surface document's inputs by node. The document must be a mapping of node ids to mappings."""
    return _node_inputs(_plain(_load_yaml(content)))


def _changes(before: Inputs, after: Inputs) -> Iterator[tuple[str, str, Change, JsonValue, JsonValue]]:
    for node in before.keys() | after.keys():
        old, new = before.get(node, {}), after.get(node, {})
        for name in old.keys() | new.keys():
            if name not in new:
                yield node, name, "removed", old[name], None
            elif name not in old:
                yield node, name, "added", None, new[name]
            elif json.dumps(old[name], sort_keys=True) != json.dumps(new[name], sort_keys=True):
                yield node, name, "changed", old[name], new[name]


def summarize_edits(base: Mapping[str, bytes | None], selected: Mapping[str, bytes | None]) -> list[WorkflowChange]:
    """The added, changed and removed inputs between two revisions' sources, ordered by node then input.

    Each source is compared with its own counterpart, so a template edit stands even when a surface states the same
    input, and a surface deletion stands even when the template has a default. A source one revision lacks and the
    other has is `SourceMissing`; one that cannot be read safely is `SourceUnreadable`, which wins when both occur.
    A value both sources report changing identically is listed once.
    """
    missing = unreadable = False
    changes: list[tuple[str, str, Change, JsonValue, JsonValue]] = []
    classes: dict[str, str] = {}
    base_classes: dict[str, str] = {}
    for path in SOURCE_PATHS:
        old, new = base.get(path), selected.get(path)
        if old is None and new is None:
            missing = missing or path == TEMPLATE_PATH
            continue
        if old is None or new is None:
            missing = True
            continue
        try:
            if path == TEMPLATE_PATH:
                (old_inputs, base_classes), (new_inputs, classes) = read_template(old), read_template(new)
            else:
                old_inputs, new_inputs = read_surface(old), read_surface(new)
        except SourceUnreadable:
            unreadable = True
            continue
        changes.extend(_changes(old_inputs, new_inputs))
    if unreadable:
        raise SourceUnreadable
    if missing:
        raise SourceMissing
    ordered = sorted(changes, key=lambda change: (change[0], change[1]))
    listed: list[WorkflowChange] = []
    for node, name, kind, before, after in ordered:
        change = WorkflowChange(
            node=node,
            class_type=classes.get(node, base_classes.get(node)),
            input=name,
            change=kind,
            before=before,
            after=after,
        )
        if change not in listed:
            listed.append(change)
    return listed
