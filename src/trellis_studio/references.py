"""Reference images: operator-supplied media with a purpose, kept inside the project's state directory."""

import asyncio
import logging
import os
import re
import shutil
import stat
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ValidationError

from trellis_studio.atomic_file import write_bytes_atomically, write_json_atomically
from trellis_studio.errors import ErrorKind, StudioError

logger = logging.getLogger("trellis_studio")

MAX_BYTES = 20 * 1024 * 1024
_METADATA = "reference.json"
_MEDIA = "media"
_ID = re.compile(r"[0-9a-f]{32}")


class ReferenceView(BaseModel):
    id: str
    purpose: str
    filename: str
    media_type: str
    size_bytes: int
    added_at: AwareDatetime


class _StoredReference(BaseModel):
    """The metadata file. It is written after the media, so a reference without it was never attached."""

    format: Literal[1]
    sequence: int
    reference: ReferenceView


def _media_type(content: bytes) -> str | None:
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def _base_name(filename: str) -> str:
    return re.split(r"[/\\]", filename)[-1].strip()


def _invalid(message: str) -> StudioError:
    return StudioError(ErrorKind.REFERENCE_INVALID, message)


def _not_found() -> StudioError:
    return StudioError(ErrorKind.REFERENCE_NOT_FOUND, "There is no reference with that identity in this project.")


class ReferenceStore:
    """The references of one open project. Each lives in its own directory under `root`."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._attaching = asyncio.Lock()

    async def attach(self, purpose: str, filename: str, content: bytes) -> ReferenceView:
        """Validate a foreign upload and store it, or raise a StudioError and store nothing."""
        purpose = purpose.strip()
        name = _base_name(filename)
        if not purpose:
            raise _invalid("Say what this reference is for.")
        if not name:
            raise _invalid("The reference has no file name.")
        if len(content) > MAX_BYTES:
            raise StudioError(
                ErrorKind.REFERENCE_TOO_LARGE,
                f"The reference is larger than {MAX_BYTES // (1024 * 1024)} MiB. Choose a smaller image.",
            )
        media_type = _media_type(content)
        if media_type is None:
            raise _invalid("The reference must be a PNG, JPEG, GIF or WebP image.")
        async with self._attaching:
            return await asyncio.to_thread(self._store, purpose, name, media_type, content)

    async def attached(self) -> list[ReferenceView]:
        stored = await asyncio.to_thread(self._read_all)
        return [item.reference for item in stored]

    async def media(self, reference_id: str) -> tuple[bytes, str]:
        """The stored bytes and media type of a reference."""
        return await asyncio.to_thread(self._read_media, reference_id)

    def media_file(self, reference_id: str) -> Path:
        """The stored media file of an attached reference, or `reference_not_found`."""
        if not _ID.fullmatch(reference_id):
            raise _not_found()
        directory = self._root / reference_id
        if self._read(directory) is None:
            raise _not_found()
        return directory / _MEDIA

    def _store(self, purpose: str, filename: str, media_type: str, content: bytes) -> ReferenceView:
        sequence = max((item.sequence for item in self._read_all()), default=0) + 1
        view = ReferenceView(
            id=uuid.uuid4().hex,
            purpose=purpose,
            filename=filename,
            media_type=media_type,
            size_bytes=len(content),
            added_at=datetime.now(UTC),
        )
        directory = self._root / view.id
        try:
            write_bytes_atomically(directory / _MEDIA, content)
            write_json_atomically(directory / _METADATA, _StoredReference(format=1, sequence=sequence, reference=view))
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        logger.info("Reference attached: %s (%s, %d bytes)", view.id, view.media_type, view.size_bytes)
        return view

    def _read_all(self) -> list[_StoredReference]:
        if not self._root.is_dir():
            return []
        stored = [item for directory in self._root.iterdir() if (item := self._read(directory)) is not None]
        return sorted(stored, key=lambda item: item.sequence)

    def _read(self, directory: Path) -> _StoredReference | None:
        """The stored reference, None for a directory an interrupted attach left without metadata."""
        file = directory / _METADATA
        try:
            return _StoredReference.model_validate_json(file.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValidationError) as error:
            logger.error("Reference metadata %s is unreadable: %s", file, type(error).__name__)
            raise StudioError(
                ErrorKind.REFERENCE_UNREADABLE,
                "A stored reference cannot be read. Its files in the project's .git/trellis-studio directory "
                "need to be restored or removed.",
            ) from error

    def _read_media(self, reference_id: str) -> tuple[bytes, str]:
        """The stored image of a reference: its own directory, metadata and media file, each a plain entry reached
        through no link, with metadata naming this reference and media of the recorded size and image type. A missing
        reference is `reference_not_found`; anything else that does not hold is `reference_unreadable`."""
        if not _ID.fullmatch(reference_id):
            raise _not_found()
        directory = self._root / reference_id
        if not os.path.lexists(directory):
            raise _not_found()
        if not (_plain_directory(self._root) and _plain_directory(directory)):
            raise _unreadable_media(reference_id)
        metadata = _read_regular_file(directory / _METADATA)
        if metadata is None:
            if os.path.lexists(directory / _METADATA):
                raise _unreadable_media(reference_id)
            raise _not_found()
        try:
            recorded = _StoredReference.model_validate_json(metadata).reference
        except ValidationError as error:
            raise _unreadable_media(reference_id) from error
        content = _read_regular_file(directory / _MEDIA)
        if (
            recorded.id != reference_id
            or content is None
            or len(content) != recorded.size_bytes
            or _media_type(content) != recorded.media_type
        ):
            raise _unreadable_media(reference_id)
        return content, recorded.media_type


def _unreadable_media(reference_id: str) -> StudioError:
    logger.error("Reference %s is missing, is linked, or is not the image that was attached", reference_id)
    return StudioError(ErrorKind.REFERENCE_UNREADABLE, "A stored reference's image cannot be read.")


def _plain_directory(path: Path) -> bool:
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def _read_regular_file(path: Path) -> bytes | None:
    """The bytes of a regular file that is not reached through a link, or None for anything else."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return None
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            return stream.read()
    except OSError:
        return None
    finally:
        os.close(descriptor)
