"""What ComfyUI has installed, shaped for the agent as names only.

ComfyUI's answers carry author-written text (descriptions, display names, categories), module names and host paths.
None of that is read here: a node type is the key ComfyUI registers it under, a model is its folder and file name, and
the only version is ComfyUI's own. A name that is not a plain file name is counted and never shown, because the shape is
what bounds a name the agent might read as an instruction.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,99}")
_VERSION = re.compile(r"[0-9][A-Za-z0-9.+\-]{0,31}")
_SEPARATORS = re.compile(r"[/\\]")

UNAVAILABLE_NODE_TYPES = "ComfyUI could not say which node types are installed just now. This is not an empty list."
UNAVAILABLE_MODELS = "ComfyUI could not say which models are installed just now. This is not an empty list."


class ResourceSource(Protocol):
    """The raw reads of ComfyUI's HTTP API. None means ComfyUI could not answer in the shape the endpoint has."""

    async def node_type_keys(self) -> list[str] | None: ...

    async def model_files(self) -> dict[str, list[object]] | None: ...

    async def reported_version(self) -> object | None: ...


@dataclass(frozen=True)
class Section:
    content: dict[str, object]
    listed: int
    unlisted: int


def _unavailable(message: str) -> Section:
    return Section({"state": "unavailable", "message": message}, 0, 0)


def version_of(reported: object) -> str | None:
    return reported if isinstance(reported, str) and _VERSION.fullmatch(reported) else None


def node_types_section(keys: Sequence[str] | None) -> Section:
    if keys is None:
        return _unavailable(UNAVAILABLE_NODE_TYPES)
    names = sorted({key for key in keys if _NAME.fullmatch(key)})
    unlisted = sum(1 for key in keys if not _NAME.fullmatch(key))
    return Section({"state": "listed", "names": names, "unlisted": unlisted}, len(names), unlisted)


def models_section(folders: dict[str, list[object]] | None) -> Section:
    if folders is None:
        return _unavailable(UNAVAILABLE_MODELS)
    shown: set[tuple[str, str]] = set()
    unlisted = 0
    for folder, files in folders.items():
        for file in files:
            name = _SEPARATORS.split(file)[-1] if isinstance(file, str) else ""
            if _NAME.fullmatch(folder) and _NAME.fullmatch(name):
                shown.add((folder, name))
            else:
                unlisted += 1
    models = [{"folder": folder, "name": name} for folder, name in sorted(shown)]
    return Section({"state": "listed", "models": models, "unlisted": unlisted}, len(models), unlisted)
