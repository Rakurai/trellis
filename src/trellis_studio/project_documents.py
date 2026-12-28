"""The caller contract's Project document and Start form, as Optimus's `clo status`, `clo start` and `clo schema` print
them.

The models mirror Optimus's `src/clo/models/caller.py`. Like `iteration_documents`, they are read, never derived: a key
beyond the contract passes through, and a document that breaks the contract fails the read with its cause named.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class _Document(BaseModel):
    model_config = ConfigDict(extra="allow")


class Origin(_Document):
    branch: str
    iteration: str


class Branch(_Document):
    name: str
    from_: Origin | None = Field(alias="from")
    current: str | None
    actions: list[str]


class Running(_Document):
    operation: str
    on: str
    can_stop: bool


class Project(_Document):
    project: str
    plugin: str
    initial_artifact: str | None = None
    watch: str
    default_branch: str
    running: Running | None
    branches: list[Branch]


def _why(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(part) for part in found['loc'])}: {found['msg']}" for found in error.errors())


def read_project(document: Any) -> Project:
    """`document` as the Project it is. Raises `ValueError` naming the field and reason if not."""
    try:
        return Project.model_validate(document)
    except ValidationError as error:
        raise ValueError(_why(error)) from error


def read_plugins(document: Any) -> list[str]:
    """The plugins a Start form offers: the `enum` of its `plugin` field. Raises `ValueError` naming `plugin` when the
    form lists none, so an unusable form is never an empty list."""
    fields = document.get("fields") if isinstance(document, dict) else None
    properties = fields.get("properties") if isinstance(fields, dict) else None
    plugin = properties.get("plugin") if isinstance(properties, dict) else None
    listed = plugin.get("enum") if isinstance(plugin, dict) else None
    if not isinstance(listed, list) or not listed or not all(isinstance(entry, str) for entry in listed):
        raise ValueError("fields.properties.plugin: the form lists no plugin to choose from.")
    return listed
