"""An attach that is interrupted part way leaves no listed reference, which the route tests cannot reach."""

import asyncio
from pathlib import Path

import pytest

from thread_support import PNG
from trellis_studio import references
from trellis_studio.references import ReferenceStore


def test_an_attach_interrupted_after_the_media_is_written_lists_nothing_and_leaves_no_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ReferenceStore(tmp_path / "references")

    def interrupted(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(references, "write_json_atomically", interrupted)
    with pytest.raises(OSError, match="disk full"):
        asyncio.run(store.attach("structure", "pose.png", PNG))
    monkeypatch.undo()

    assert asyncio.run(store.attached()) == []
    assert not any((tmp_path / "references").rglob("*"))


def test_media_left_without_metadata_by_a_crash_is_not_listed_and_the_next_attach_succeeds(tmp_path: Path) -> None:
    root = tmp_path / "references"
    (root / ("a" * 32)).mkdir(parents=True)
    (root / ("a" * 32) / "media").write_bytes(PNG)
    store = ReferenceStore(root)

    assert asyncio.run(store.attached()) == []
    created = asyncio.run(store.attach("structure", "pose.png", PNG))

    assert [r.id for r in asyncio.run(store.attached())] == [created.id]
