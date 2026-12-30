"""Saved editable workspaces: independent of Loam's evidence, owned and recorded by Trellis."""

import json
import secrets
from pathlib import Path
from typing import Any

from trellis_studio.atomic_file import write_bytes_atomically

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif"}
SUBDIRECTORY = "Trellis"


class WorkspaceError(ValueError):
    """A workspace request that cannot be honored."""


class Workspaces:
    """The workspaces of one project: metadata in `.trellis/workspaces.json`, files in the adapter's own locations."""

    def __init__(self, project: Path, settings: dict[str, Any]) -> None:
        self.project = Path(project)
        self.settings = settings
        self.record = self.project / ".trellis" / "workspaces.json"

    def _directory(self, key: str, base: str | None = None) -> Path | None:
        value = self.settings.get(key)
        if not isinstance(value, str) or not value:
            return None
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = self.project / path
        return path / SUBDIRECTORY if base is None else path / SUBDIRECTORY / base

    def _workflow(self, identifier: str) -> Path | None:
        directory = self._directory("workflows_dir")
        return None if directory is None else directory / f"{identifier}.json"

    def _previews_directory(self, identifier: str) -> Path | None:
        return self._directory("output_dir", identifier)

    def _load(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.record.read_text())
        except (OSError, ValueError):
            return []
        items = data.get("workspaces") if isinstance(data, dict) else None
        return (
            [item for item in items if isinstance(item, dict) and isinstance(item.get("id"), str)]
            if isinstance(items, list)
            else []
        )

    def _save(self, items: list[dict[str, Any]]) -> None:
        write_bytes_atomically(self.record, (json.dumps({"workspaces": items}, indent=2) + "\n").encode())

    def _previews(self, identifier: str) -> list[str]:
        directory = self._previews_directory(identifier)
        if directory is None or not directory.is_dir():
            return []
        found = [
            p for p in directory.rglob("*") if p.is_file() and not p.is_symlink() and p.suffix.lower() in IMAGE_SUFFIXES
        ]
        found.sort(key=lambda p: (p.stat().st_mtime, str(p)), reverse=True)
        return [str(p) for p in found]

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
                    "path": str(path) if path is not None else "",
                    "limitations": [str(x) for x in item.get("limitations", [])],
                    "previews": self._previews(identifier),
                    "rubric": item.get("rubric") or {},
                    "available": path is not None and path.is_file(),
                }
            )
        return result

    async def create(self, change: str, rubric: dict[str, Any]) -> str:
        """Write an editable copy of `change` into a fresh workflow file and record it."""
        from loam.client import Client  # imported lazily: only creation needs the service

        items = self._load()
        taken = {item["id"] for item in items}
        identifier = f"{change}-{secrets.token_hex(3)}"
        while identifier in taken:
            identifier = f"{change}-{secrets.token_hex(3)}"
        destination = self._workflow(identifier)
        if destination is None:
            raise WorkspaceError("The project has no workflows_dir setting.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        returned = await Client().editable_copy(str(self.project), change, str(destination))
        limitations = _limitations(returned)
        if not destination.is_file():
            raise WorkspaceError("The editable copy was not written to the workspace location.")
        items.append({"id": identifier, "parent": change, "limitations": limitations, "rubric": rubric})
        self._save(items)
        return identifier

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
