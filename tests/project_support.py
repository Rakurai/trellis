"""Helpers for the project lifecycle tests."""

import stat
from pathlib import Path


def snapshot(root: Path) -> dict[str, tuple[bytes | None, int]]:
    """Every entry under root with its bytes (None for directories) and permission bits."""
    entries: dict[str, tuple[bytes | None, int]] = {}
    for path in sorted(root.rglob("*")):
        mode = stat.S_IMODE(path.stat().st_mode)
        entries[str(path.relative_to(root))] = (path.read_bytes() if path.is_file() else None, mode)
    return entries
