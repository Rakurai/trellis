"""Uploaded files, kept by id under the project's state directory. An id is global: a branch's messages and cards
name attachments, and nothing is copied.

A ComfyUI UI export is stored converted to the API workflow, so what the builder receives is what was stored.
"""

import json
import mimetypes
import shutil
import tempfile
import uuid
from pathlib import Path

from pydantic import BaseModel

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.optimus import Optimus

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class AttachmentView(BaseModel):
    id: str
    name: str
    media_type: str
    size: int


def _is_ui_export(content: bytes) -> bool:
    try:
        document = json.loads(content)
    except ValueError:
        return False
    return isinstance(document, dict) and "nodes" in document and "links" in document


class Attachments:
    def __init__(self, root: Path, optimus: Optimus) -> None:
        self._root = root
        self._optimus = optimus

    def save(self, filename: str, content: bytes) -> AttachmentView:
        """Store the bytes under a new id, converting a UI export. Blocking: it can run `comfy-opt`."""
        name = Path(filename).name
        if not name or name.startswith("."):
            raise StudioError(ErrorKind.ATTACHMENT_INVALID, "The file has no usable name. Rename it and try again.")
        directory = self._root / uuid.uuid4().hex
        directory.mkdir(parents=True)
        try:
            if _is_ui_export(content):
                with tempfile.TemporaryDirectory() as scratch:
                    source = Path(scratch) / "export.json"
                    source.write_bytes(content)
                    self._optimus.convert(source, directory / name)
            else:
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

    def view(self, attachment_id: str) -> AttachmentView:
        file = self.file(attachment_id)
        content = file.read_bytes()
        media_type = "image/png" if content.startswith(PNG_SIGNATURE) else mimetypes.guess_type(file.name)[0]
        return AttachmentView(
            id=attachment_id, name=file.name, media_type=media_type or "application/octet-stream", size=len(content)
        )
