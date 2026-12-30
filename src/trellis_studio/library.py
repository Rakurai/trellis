"""Copies of the project's changes in ComfyUI's own workflow list, for inspection.

ComfyUI lists only files under its user directory, so every ended change with an artifact gets an openable copy at
`<workflows_dir>/Changes/<number>-<summary>-<id>.json`. Existing copies are never rewritten or read back: the
operator may edit one freely, and the recorded artifact stays with Loam.
"""

import asyncio
import logging
import re
import time
from pathlib import Path
from typing import Any

import httpx
from loam.client import Client, Refused

Json = dict[str, Any]
SUBDIRECTORY = "Changes"
RETRY_SECONDS = 300
logger = logging.getLogger("trellis_studio")


def file_name(number: int, change: Json) -> str:
    """Readable and sortable in ComfyUI's list. The trailing ID is what identifies the change."""
    title = change["summary"] or change["submission"]["source"].get("instruction") or change["submission"]["kind"]
    slug = re.sub(r"[^a-z0-9]+", "-", str(title).lower())[:48].strip("-")
    return f"{number:03}-{slug or 'change'}-{change['id'][:8]}.json"


def missing(directory: Path, changes: list[Json]) -> list[tuple[str, Path]]:
    """The change ID and destination of each copy not yet in `directory`, oldest first. `changes` is newest first."""
    present = {path.stem.rpartition("-")[2] for path in directory.glob("*.json")}
    return [
        (change["id"], directory / file_name(number, change))
        for number, change in enumerate(reversed(changes), 1)
        if change["eligible"] and change["id"][:8] not in present
    ]


class Library:
    """Writes missing copies in the background, one pass at a time."""

    def __init__(self, project: str, client: Client) -> None:
        self.project = project
        self.client = client
        self.task: asyncio.Task[None] | None = None
        self.failed = 0
        self.limitations: dict[str, str] = {}
        self.retry_at = 0.0
        self.tried: set[str] = set()

    def refresh(self, workflows: Path, changes: list[Json]) -> None:
        """Start a pass when a copy is missing. Copies that failed wait for the next retry."""
        if self.task and not self.task.done():
            return
        if time.monotonic() >= self.retry_at:
            self.tried.clear()
        wanted = [item for item in missing(workflows / SUBDIRECTORY, changes) if item[0] not in self.tried]
        if wanted:
            self.task = asyncio.create_task(self._copy(wanted))

    async def _copy(self, wanted: list[tuple[str, Path]]) -> None:
        for change, destination in wanted:
            try:
                result = await self.client.editable_copy(self.project, change, str(destination))
                self.limitations.pop(change, None)
                if warnings := result.get("limitations"):
                    self.limitations[change] = f"ComfyUI copy {change} · " + " · ".join(warnings)
            except (Refused, httpx.HTTPError) as error:
                logger.warning("No ComfyUI copy of change %s: %s", change, type(error).__name__)
                if isinstance(error, Refused):
                    self.limitations[change] = f"ComfyUI copy {change} · {error}"
                self.tried.add(change)
                self.retry_at = time.monotonic() + RETRY_SECONDS
        self.failed = len(self.tried)

    async def close(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
