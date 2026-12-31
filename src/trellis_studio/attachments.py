"""Uploaded files, kept by id under the project's state directory. An id is global: a tab's messages and cards
name attachments, and nothing is copied.

The bytes are stored exactly as uploaded and never change, so a retained card can always read them again.
"""

import mimetypes
import shutil
import uuid
from pathlib import Path

from pydantic import BaseModel

from trellis_studio.errors import ErrorKind, StudioError

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class AttachmentView(BaseModel):
    id: str
    name: str
    media_type: str
    size: int


class Attachments:
    def __init__(self, root: Path) -> None:
        self._root = root

    def save(self, filename: str, content: bytes) -> AttachmentView:
        """Store the bytes untouched under a new id."""
        name = Path(filename).name
        if not name or name.startswith("."):
            raise StudioError(ErrorKind.ATTACHMENT_INVALID, "The file has no usable name. Rename it and try again.")
        directory = self._root / uuid.uuid4().hex
        directory.mkdir(parents=True)
        try:
            (directory / name).write_bytes(content)
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return self.view(directory.name)

    def file(self, attachment_id: str) -> Path:
        directory = self._root / attachment_id
        found = next(directory.iterdir(), None) if directory.is_dir() and attachment_id.isalnum() else None
        if found is None:
            raise StudioError(ErrorKind.ATTACHMENT_NOT_FOUND, "There is no attachment with that identifier.")
        return found

    def uploads(self) -> list[AttachmentView]:
        """Only files stored by this project, including earlier Chat uploads."""
        if not self._root.is_dir():
            return []
        return [
            self.view(folder.name)
            for folder in self._root.iterdir()
            if folder.is_dir() and folder.name.isalnum() and any(folder.iterdir())
        ]

    def view(self, attachment_id: str) -> AttachmentView:
        file = self.file(attachment_id)
        with file.open("rb") as stream:
            signature = stream.read(len(PNG_SIGNATURE))
        media_type = "image/png" if signature == PNG_SIGNATURE else mimetypes.guess_type(file.name)[0]
        return AttachmentView(
            id=attachment_id,
            name=file.name,
            media_type=media_type or "application/octet-stream",
            size=file.stat().st_size,
        )
