"""An attach that is interrupted part way leaves no listed reference, which the route tests cannot reach."""

import asyncio
from pathlib import Path

from thread_support import PNG
from trellis_studio.references import ReferenceStore


def test_media_left_without_metadata_by_a_crash_is_not_listed_and_the_next_attach_succeeds(tmp_path: Path) -> None:
    root = tmp_path / "references"
    (root / ("a" * 32)).mkdir(parents=True)
    (root / ("a" * 32) / "media").write_bytes(PNG)
    store = ReferenceStore(root)

    assert asyncio.run(store.attached()) == []
    created = asyncio.run(store.attach("structure", "structure", "pose.png", PNG))

    assert [r.id for r in asyncio.run(store.attached())] == [created.id]
