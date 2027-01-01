"""Saved editable workspaces: independent of Loam's evidence, owned and recorded by Trellis."""

import json
import secrets
from pathlib import Path
from typing import Any

from loam.client import Client
from pydantic import BaseModel, ConfigDict

from trellis_studio.atomic_file import write_bytes_atomically
from trellis_studio.comfyui import directories
from trellis_studio.tabs import IndexProblem

MEDIA_SUFFIXES = {".mp4", ".mov", ".webm", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif"}
SUBDIRECTORY = "Trellis"


class _Item(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    id: str
    parent: str | None = None
    tab: str | None = None
    limitations: list[str] = []
    rubric: dict[str, Any] | None = None


class _Index(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    workspaces: list[_Item]


class WorkspaceError(ValueError):
    """A workspace request that cannot be honored."""


class Workspaces:
    """The workspaces of one project: metadata in `.trellis/workspaces.json`, files in the adapter's own locations."""

    def __init__(self, project: Path, settings: dict[str, Any]) -> None:
        self.project = Path(project)
        self.settings = {**settings, **directories(self.project)} if "comfyui_url" in settings else settings
        self.record = self.project / ".trellis" / "workspaces.json"

    def _setting(self, key: str) -> Path | None:
        value = self.settings.get(key)
        if not isinstance(value, str) or not value:
            return None
        path = Path(value).expanduser()
        return path if path.is_absolute() else self.project / path

    def _directory(self, key: str, base: str | None = None) -> Path | None:
        path = self._setting(key)
        if path is None:
            return None
        return path / SUBDIRECTORY if base is None else path / SUBDIRECTORY / base

    @property
    def workflows(self) -> Path | None:
        """The directory ComfyUI lists workflows from, when the project names one."""
        return self._setting("workflows_dir")

    def _workflow(self, identifier: str) -> Path | None:
        directory = self._directory("workflows_dir")
        return None if directory is None else directory / f"{identifier}.json"

    def _previews_directory(self, identifier: str) -> Path | None:
        return self._directory("output_dir", identifier)

    def problem(self) -> str | None:
        """Recovery instructions if the record exists but is unreadable or invalid, else None."""
        try:
            self._load()
        except IndexProblem as error:
            return str(error)
        return None

    def _load(self) -> list[dict[str, Any]]:
        """The stored items. A missing record means none; an unreadable or invalid one raises `IndexProblem` and is
        never replaced, so nothing writes until the operator has corrected it."""
        try:
            raw = self.record.read_bytes()
        except FileNotFoundError:
            return []
        except OSError:
            raise IndexProblem(self.record, "workspace index") from None
        try:
            index = _Index.model_validate_json(raw)
            items = list(json.loads(raw)["workspaces"])
        except ValueError:  # pydantic's ValidationError is one
            raise IndexProblem(self.record, "workspace index") from None
        if len({item.id for item in index.workspaces}) != len(index.workspaces):
            raise IndexProblem(self.record, "workspace index")
        return items

    def _save(self, items: list[dict[str, Any]]) -> None:
        write_bytes_atomically(self.record, (json.dumps({"workspaces": items}, indent=2) + "\n").encode())

    def _previews(self, identifier: str) -> list[str]:
        directory = self._previews_directory(identifier)
        if directory is None or not directory.is_dir():
            return []
        found = [
            p for p in directory.rglob("*") if p.is_file() and not p.is_symlink() and p.suffix.lower() in MEDIA_SUFFIXES
        ]
        found.sort(key=lambda p: (p.stat().st_mtime, str(p)), reverse=True)
        return [str(p.relative_to(self.project)) for p in found if p.resolve().is_relative_to(self.project)]

    def views(self) -> list[dict[str, Any]]:
        """Every saved workspace, newest first, with the files that exist now."""
        result = []
        for item in reversed(self._load()):
            identifier = item["id"]
            path = self._workflow(identifier)
            result.append(
                {
                    "id": identifier,
                    "parent": item.get("parent"),
                    "tab": item.get("tab"),
                    "path": str(path) if path is not None else "",
                    "limitations": [str(x) for x in item.get("limitations", [])],
                    "previews": self._previews(identifier),
                    "rubric": item.get("rubric") or {},
                    "available": path is not None and path.is_file() and not path.is_symlink(),
                }
            )
        return result

    async def copy(self, client: Client, change: str) -> tuple[str, list[str]]:
        """Write an editable copy of `change` into a fresh workflow file before committing any branch change."""
        items = self._load()
        taken = {item["id"] for item in items}
        identifier = f"{change}-{secrets.token_hex(3)}"
        while identifier in taken:
            identifier = f"{change}-{secrets.token_hex(3)}"
        destination = self._workflow(identifier)
        if destination is None:
            raise WorkspaceError("The project has no workflows_dir setting.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        returned = await client.editable_copy(str(self.project), change, str(destination))
        limitations = _limitations(returned)
        if not destination.is_file():
            raise WorkspaceError("The editable copy was not written to the workspace location.")
        return identifier, limitations

    def attach(self, identifier: str, change: str, tab: str, limitations: list[str], rubric: dict[str, Any]) -> None:
        items = self._load()
        items.append(dict(id=identifier, parent=change, tab=tab, limitations=limitations, rubric=rubric))
        self._save(items)

    def remove(self, identifier: str) -> None:
        """Forget a workspace. Its workflow and preview files stay where they are."""
        items = self._load()
        kept = [item for item in items if item["id"] != identifier]
        if len(kept) != len(items):
            self._save(kept)

    def rubric(self, identifier: str, rubric: dict[str, Any]) -> None:
        """Replace the rubric kept with a workspace."""
        items = self._load()
        for item in items:
            if item["id"] == identifier:
                item["rubric"] = rubric
                self._save(items)
                return
        raise WorkspaceError(f"Unknown workspace {identifier}.")


def _limitations(returned: Any) -> list[str]:
    if isinstance(returned, dict):
        returned = returned.get("limitations", [])
    if isinstance(returned, list):
        return [str(x) for x in returned]
    return []
