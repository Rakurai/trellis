"""The one image a recorded experiment retains, or the reason it cannot be shown (slice #234, S1.3, R4).

The producer's manifest and output identities carry the experiment id, which repeats in every run, so they cannot
attribute an image to a run. The record's own `CLO-Output-Dir` trailer does: it must be `<run>/<experiment>` of the
record, the directory read must be exactly that one under the target's `clo/output`, and the manifest and the file's
digest must then state the experiment. Nothing is guessed from filenames, directory listings or evaluator results, and
nothing is written. Producer shapes are translated here; the rest of the studio sees only `ImageUnavailableReason`.
"""

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal, assert_never

from pydantic import BaseModel, Field, ValidationError

SUPPORTED_LAYOUT = 1
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_MANIFEST_FILE = "manifest.json"


class ImageUnavailableReason(StrEnum):
    NOT_RECORDED = "not_recorded"
    MISSING_FILE = "missing_file"
    UNSAFE_PATH = "unsafe_path"
    IDENTITY_MISMATCH = "identity_mismatch"
    UNSUPPORTED_LAYOUT = "unsupported_layout"


def explain(reason: ImageUnavailableReason) -> str:
    """Words for the operator. They name the reason only: no host path, manifest text or parse error."""
    match reason:
        case ImageUnavailableReason.NOT_RECORDED:
            return "This record does not name where its image was kept, so none is shown."
        case ImageUnavailableReason.MISSING_FILE:
            return "The record names an image location, but the manifest or the image file is not there."
        case ImageUnavailableReason.UNSAFE_PATH:
            return "The image location leaves the target's output directory, so it is not read."
        case ImageUnavailableReason.IDENTITY_MISMATCH:
            return "What is stored at the image location does not match this record, so it is not shown."
        case ImageUnavailableReason.UNSUPPORTED_LAYOUT:
            return "The stored results use a layout this studio does not read, so no image is shown."
        case _ as unreachable:
            assert_never(unreachable)


class AvailableImage(BaseModel):
    status: Literal["available"] = "available"
    media_type: Literal["image/png"] = "image/png"
    url: str


class UnavailableImage(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    reason: ImageUnavailableReason
    message: str


ExperimentImage = Annotated[AvailableImage | UnavailableImage, Field(discriminator="status")]


def unavailable(reason: ImageUnavailableReason) -> UnavailableImage:
    return UnavailableImage(reason=reason, message=explain(reason))


@dataclass(frozen=True)
class RecordedLocation:
    """What one commit's message says about where its experiment's output was kept."""

    run: str
    experiment: str
    output_dir: str | None
    ambiguous: bool
    """True when the message states different values for an identity line, so no value can be trusted."""


class _Identity(BaseModel):
    run_id: str


class _Output(BaseModel):
    identity: _Identity
    file: str
    sha256: str


class _Replica(BaseModel):
    outputs: list[_Output]


class _Manifest(BaseModel):
    layout_version: int
    run_id: str
    replicas: list[_Replica]


class _Unavailable(Exception):
    def __init__(self, reason: ImageUnavailableReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


def _segments_are_plain(name: str) -> bool:
    return all(part not in ("", ".", "..") and "\\" not in part and "\0" not in part for part in name.split("/"))


def _confine(real: Path, directory: Path, root: Path) -> None:
    """Leaving the output directory is unsafe; staying inside it but outside this experiment's directory is not it."""
    if not real.is_relative_to(root):
        raise _Unavailable(ImageUnavailableReason.UNSAFE_PATH)
    if not real.is_relative_to(directory):
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)


def _real(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError, ValueError) as error:
        raise _Unavailable(ImageUnavailableReason.UNSAFE_PATH) from error


def _read(path: Path, limit: int | None = None) -> bytes:
    try:
        if not path.is_file():
            raise _Unavailable(ImageUnavailableReason.MISSING_FILE)
        with path.open("rb") as handle:
            return handle.read() if limit is None else handle.read(limit + 1)
    except OSError as error:
        raise _Unavailable(ImageUnavailableReason.MISSING_FILE) from error


def _manifest(real_directory: Path, real_root: Path) -> _Manifest:
    path = _real(real_directory / _MANIFEST_FILE)
    _confine(path, real_directory, real_root)
    raw = _read(path, MAX_MANIFEST_BYTES)
    unsupported = _Unavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise unsupported
    try:
        document = json.loads(raw)
    except ValueError as error:
        raise unsupported from error
    if not isinstance(document, dict) or type(document.get("layout_version")) is not int:
        raise unsupported
    if document["layout_version"] != SUPPORTED_LAYOUT:
        raise unsupported
    try:
        return _Manifest.model_validate(document)
    except ValidationError as error:
        raise unsupported from error


def _image_bytes(project: Path, location: RecordedLocation) -> bytes:
    if location.ambiguous:
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)
    if location.output_dir is None:
        raise _Unavailable(ImageUnavailableReason.NOT_RECORDED)
    if not _segments_are_plain(location.run) or not _segments_are_plain(location.experiment):
        raise _Unavailable(ImageUnavailableReason.UNSAFE_PATH)
    if "/" in location.experiment:
        raise _Unavailable(ImageUnavailableReason.UNSAFE_PATH)
    if location.output_dir != f"{location.run}/{location.experiment}":
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)

    target = _real(project)
    real_root = _real(target / "clo" / "output")
    if real_root != target / "clo" / "output":
        raise _Unavailable(ImageUnavailableReason.UNSAFE_PATH)
    directory = real_root.joinpath(*location.run.split("/"), location.experiment)
    real_directory = _real(directory)
    if not real_directory.is_relative_to(real_root):
        raise _Unavailable(ImageUnavailableReason.UNSAFE_PATH)
    if real_directory != directory:
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)

    manifest = _manifest(real_directory, real_root)
    outputs = [output for replica in manifest.replicas for output in replica.outputs]
    if len(outputs) != 1:
        raise _Unavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)
    output = outputs[0]
    if manifest.run_id != location.experiment or output.identity.run_id != location.experiment:
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)

    image = _real(real_directory / output.file)
    _confine(image, real_directory, real_root)
    content = _read(image)
    if hashlib.sha256(content).hexdigest() != output.sha256.lower():
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)
    if not content.startswith(_PNG_SIGNATURE):
        raise _Unavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)
    return content


def read_image(project: Path, location: RecordedLocation) -> bytes | ImageUnavailableReason:
    """The verified PNG bytes the record's own location holds, or why there are none. Never raises for a bad target."""
    try:
        return _image_bytes(project, location)
    except _Unavailable as failure:
        return failure.reason
