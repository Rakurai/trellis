"""Per-open-project inspection. Callers authorize files before each lookup, including cache hits."""

import asyncio
import mimetypes
from pathlib import Path

from loam.adapter import MediaFacts, MediaFrame, MediaInspector, load
from loam.client import Refused
from PIL import Image

TRANSIENT_ISSUES = {"busy", "cancelled", "unavailable"}


def verified_still(path: Path, *, complete: bool) -> bool:
    """Only an identified image may cross the movie limit. Decode the complete still before publication."""
    if not complete:
        # Pillow requires the complete containers for these two formats. Their signatures
        # permit continued streaming only. The final check still decodes the entire still.
        with path.open("rb") as stream:
            header = stream.read(16)
        if header[:4] == b"RIFF" and header[8:12] == b"WEBP" and header[12:16] in (b"VP8 ", b"VP8L", b"VP8X"):
            return True
        if header[4:12] == b"ftypavif":
            return True
    try:
        with Image.open(path) as image:
            mime = image.get_format_mimetype()
            if not mime or not mime.startswith("image/"):
                return False
            if complete:
                if getattr(image, "is_animated", False):
                    return False
                image.load()
            return True
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        return False


def _fallback(path: Path) -> MediaFacts:
    """Still viewing stays available with no installed adapter. Never promise movie playback by suffix."""
    try:
        with Image.open(path) as image:
            if image.format and image.format in Image.MIME:
                return MediaFacts("image", Image.MIME[image.format], image.width, image.height)
    except (Image.DecompressionBombError, OSError, ValueError):
        pass
    with path.open("rb") as stream:
        header = stream.read(12)
    movie = header[4:8] == b"ftyp" or (mimetypes.guess_type(path.name)[0] or "").startswith("video/")
    return MediaFacts(
        "video" if movie else "unknown",
        "application/octet-stream",
        issue="decoder",
        reason="The workflow adapter cannot inspect this file.",
    )


class Media:
    """Keep only bounded derived data. A project switch discards the cache and the adapter."""

    def __init__(self, adapter: str) -> None:
        self._adapter = adapter
        self._inspector: MediaInspector | None = None
        self._loaded = False
        self._facts: dict[tuple[Path, int, int], MediaFacts] = {}
        self._posters: dict[tuple[Path, int, int], MediaFrame] = {}
        self._lookup = asyncio.Lock()
        self._preview = asyncio.Lock()

    async def _get(self) -> MediaInspector | None:
        if not self._loaded:
            try:
                candidate = await asyncio.to_thread(load, self._adapter)
            except (Refused, ImportError):
                candidate = None
            if isinstance(candidate, MediaInspector):
                self._inspector = candidate
            self._loaded = True
        return self._inspector

    @staticmethod
    async def _key(path: Path) -> tuple[Path, int, int]:
        stat = await asyncio.to_thread(path.stat)
        return path, stat.st_size, stat.st_mtime_ns

    async def inspect(self, path: Path) -> MediaFacts:
        key = await self._key(path)
        async with self._lookup:
            if key in self._facts:
                return self._facts[key]
            inspector = await self._get()
            facts = await inspector.inspect_media(path) if inspector else await asyncio.to_thread(_fallback, path)
            if facts.issue in TRANSIENT_ISSUES:
                return facts
            if len(self._facts) >= 256:
                del self._facts[next(iter(self._facts))]
            self._facts[key] = facts
            return facts

    async def frame(self, path: Path, time_seconds: float) -> MediaFrame:
        inspector = await self._get()
        if inspector is None:
            raise ValueError("Frame sampling is unavailable for this adapter.")
        return await inspector.media_frame(path, time_seconds)

    async def poster(self, path: Path) -> MediaFrame:
        key = await self._key(path)
        async with self._preview:
            if key not in self._posters:
                frame = await self.frame(path, 0)
                if len(self._posters) >= 32:
                    del self._posters[next(iter(self._posters))]
                self._posters[key] = frame
            return self._posters[key]
