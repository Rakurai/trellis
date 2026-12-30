"""Inspection copies of changes in ComfyUI's workflow list."""

import asyncio
from pathlib import Path
from typing import Any

import httpx
from loam.client import Client

from trellis_studio.library import Library


def change(identifier: str, summary: str | None, eligible: bool = True) -> dict[str, Any]:
    submission = {"kind": "import", "source": {}}
    return {"id": identifier, "summary": summary, "submission": submission, "eligible": eligible}


def write_copy(path: Path) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text("{}")


class Loam(Client):
    def __init__(self, broken: str = "") -> None:
        super().__init__()
        self.broken = broken
        self.calls: list[str] = []

    async def editable_copy(self, project: str, change: str, destination: str) -> dict[str, Any]:
        self.calls.append(change)
        if change == self.broken:
            raise httpx.ConnectError("offline")
        await asyncio.to_thread(write_copy, Path(destination))
        return {"limitations": ["A reference was missing."]}


def test_each_ended_change_gets_one_copy_and_an_edited_copy_survives(tmp_path: Path) -> None:
    async def scenario() -> None:
        loam = Loam()
        library = Library("/project", loam)
        changes = [change("c" * 32, None, False), change("b" * 32, "Add fog, softly"), change("a" * 32, None)]
        library.refresh(tmp_path, changes)
        assert library.task
        await library.task
        copies = tmp_path / "Changes"
        names = sorted(p.name for p in copies.iterdir())
        assert names == ["001-import-aaaaaaaa.json", "002-add-fog-softly-bbbbbbbb.json"]
        edited = copies / "001-import-aaaaaaaa.json"
        edited.write_text("edited")
        library.refresh(tmp_path, changes)
        await library.task
        assert edited.read_text() == "edited"
        assert len(loam.calls) == 2

    asyncio.run(scenario())


def test_a_failed_copy_is_reported_and_waits_without_blocking_others(tmp_path: Path) -> None:
    async def scenario() -> None:
        loam = Loam(broken="a" * 32)
        library = Library("/project", loam)
        changes = [change("b" * 32, "Works"), change("a" * 32, "Fails")]
        for _ in range(2):
            library.refresh(tmp_path, changes)
            assert library.task
            await library.task
        assert loam.calls == ["a" * 32, "b" * 32]
        assert library.failed == 1
        assert "A reference was missing." in library.limitations["b" * 32]

    asyncio.run(scenario())
