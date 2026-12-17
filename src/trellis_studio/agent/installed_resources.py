"""What ComfyUI has installed, shaped for the agent as names.

A node type is the key ComfyUI registers it under, a model is its folder and the file name ComfyUI lists, and the only
version is ComfyUI's own. Names are kept exactly, with their subdirectories, spaces and Unicode. The descriptions,
display names, categories and module names that ComfyUI's answers also carry are not read.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

_VERSION = re.compile(r"[0-9][A-Za-z0-9.+\-]{0,31}")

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


def _unavailable(message: str) -> Section:
    return Section({"state": "unavailable", "message": message}, 0)


def version_of(reported: object) -> str | None:
    return reported if isinstance(reported, str) and _VERSION.fullmatch(reported) else None


def node_types_section(keys: Sequence[str] | None) -> Section:
    if keys is None:
        return _unavailable(UNAVAILABLE_NODE_TYPES)
    names = sorted(set(keys))
    return Section({"state": "listed", "names": names}, len(names))


def models_section(folders: dict[str, list[object]] | None) -> Section:
    """Each model as its folder and the file name ComfyUI lists, subdirectory included. An entry that is not a file
    name means the folder's listing is not the shape the endpoint has, so the whole section is unavailable."""
    if folders is None:
        return _unavailable(UNAVAILABLE_MODELS)
    shown: set[tuple[str, str]] = set()
    for folder, files in folders.items():
        for file in files:
            if not isinstance(file, str) or not file:
                return _unavailable(UNAVAILABLE_MODELS)
            shown.add((folder, file))
    models = [{"folder": folder, "name": name} for folder, name in sorted(shown)]
    return Section({"state": "listed", "models": models}, len(models))
