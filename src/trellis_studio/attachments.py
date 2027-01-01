"""Project inputs are shared with ComfyUI. Private attachments retain their original identifiers."""

import mimetypes
import os
import uuid
from pathlib import Path

from trellis_studio.api import Upload
from trellis_studio.errors import ErrorKind, StudioError

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _media_type(name: str, signature: bytes) -> str:
    if signature == PNG_SIGNATURE:
        return "image/png"
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


class Attachments:
    def __init__(self, project: Path) -> None:
        self._project = project
        self._private = project / ".trellis" / "attachments"
        self._inputs = project / "comfy" / "input"

    def destination(
        self, filename: str, signature: bytes, *, media_only: bool = False, verified_type: str | None = None
    ) -> Path:
        """Choose the destination before streaming into a temporary file on the same volume."""
        name = Path(filename).name
        if not name or name.startswith("."):
            raise StudioError(ErrorKind.ATTACHMENT_INVALID, "The file has no usable name. Rename it and try again.")
        kind = verified_type or _media_type(name, signature)
        shared = kind.startswith(("image/", "video/"))
        if media_only and not shared:
            raise StudioError(ErrorKind.ATTACHMENT_INVALID, "Choose an image or movie to import.")
        directory = self._inputs if shared else self._private / uuid.uuid4().hex
        if directory.resolve() != directory:
            raise StudioError(ErrorKind.ATTACHMENT_INVALID, "Choose a project without linked upload directories.")
        directory.mkdir(parents=True, exist_ok=True)
        name = name.replace("\\", "_").replace(":", "_")
        if shared and mimetypes.guess_type(name)[0] != kind:
            name += mimetypes.guess_extension(kind) or ""
        return directory / name

    def publish(self, staged: Path, destination: Path, original: str) -> Upload:
        """Atomically expose complete bytes without replacing a native or concurrent upload."""
        try:
            os.link(staged, destination)
        except FileExistsError:
            destination = destination.with_name(f"{uuid.uuid4().hex}--{destination.name}")
            os.link(staged, destination)
        relative = destination.relative_to(self._project)
        identity = str(relative) if destination.parent == self._inputs else destination.parent.name
        return self.view(identity).model_copy(update={"name": Path(original).name})

    def file(self, attachment_id: str) -> Path:
        """Shared IDs are project paths. Legacy and non-media IDs name a private directory."""
        if attachment_id.isalnum():
            folder = self._private / attachment_id
            if folder.is_dir() and not folder.is_symlink():
                for file in folder.iterdir():
                    if self._available(file):
                        return file
        else:
            path = self._project / attachment_id
            if (
                not Path(attachment_id).is_absolute()
                and path.parent == self._inputs
                and self._available(path)
                and self._is_media(path)
            ):
                return path
        raise StudioError(ErrorKind.ATTACHMENT_NOT_FOUND, "There is no attachment with that identifier.")

    def _available(self, path: Path) -> bool:
        return not path.name.startswith(".") and not path.is_symlink() and path.is_file() and path.resolve() == path

    @staticmethod
    def _is_media(path: Path) -> bool:
        return (mimetypes.guess_type(path.name)[0] or "").startswith(("image/", "video/"))

    def uploads(self) -> list[Upload]:
        """List native additions alongside Trellis uploads, without a second media index."""
        results: list[Upload] = []
        if self._inputs.is_dir():
            results.extend(
                self.view(str(path.relative_to(self._project)))
                for path in sorted(self._inputs.iterdir())
                if self._is_media(path) and self._available(path)
            )
        if self._private.is_dir():
            results.extend(
                self.view(folder.name)
                for folder in self._private.iterdir()
                if folder.name.isalnum()
                and folder.is_dir()
                and not folder.is_symlink()
                and any(self._available(file) for file in folder.iterdir())
            )
        return results

    def view(self, attachment_id: str) -> Upload:
        file = self.file(attachment_id)
        name = file.name
        signature = b""
        if file.parent != self._inputs:
            with file.open("rb") as stream:
                signature = stream.read(len(PNG_SIGNATURE))
        return Upload(
            id=attachment_id,
            path=str(file.relative_to(self._project)),
            name=name,
            media_type=_media_type(name, signature),
            size=file.stat().st_size,
        )
