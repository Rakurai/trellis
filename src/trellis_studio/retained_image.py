"""The images a recorded experiment retains, each verified alone, or the reason one cannot be shown (slices #234, #244).

The producer's manifest and output identities carry the experiment id, which repeats in every run, so they cannot
attribute an image to a run. The record's own `CLO-Output-Dir` trailer does: it must be `<run>/<experiment>` of the
record, the directory read must be exactly that one under the target's `clo/output`, and the manifest and the file's
digest must then state the experiment. Nothing is guessed from filenames, directory listings or evaluator results, and
nothing is written. Producer shapes are translated here; the rest of the studio sees only `ImageUnavailableReason`.

A record whose location, manifest or replica structure cannot be trusted has no readable output. Inside a trusted
structure every output slot is judged on its own: its identity must state this experiment and the replica it sits in
and be stated once there, its file must stay inside the experiment's directory with the manifest's digest and be a PNG,
and a file two verified slots both claim is attributed to neither. A failing slot never changes another.
"""

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal, assert_never, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError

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


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")  # the producer adds fields additively; none else is read


class _Identity(_Strict):
    run_id: str
    replica_index: int
    node_id: str
    output_index: int


OutputStatus = Literal[
    "scored", "render_failed", "evaluator_failed_with_image", "evaluator_failed_without_image", "missing"
]


class _Output(_Strict):
    identity: _Identity
    status: OutputStatus
    file: str | None = None
    sha256: str | None = None
    scores: Any = None
    detections: Any = None
    checks: Any = None


class _Replica(_Strict):
    replica_index: int
    outputs: list[_Output]


class _Manifest(_Strict):
    layout_version: int
    run_id: str
    replicas: list[_Replica]
    failure: Any = None
    prose: Any = None


DetectionVerdict = Literal["present", "absent", "not_judged"]


class OutputCheck(BaseModel):
    name: str
    status: str
    reason: str | None = None


class OutputEvidence(BaseModel):
    """What the manifest records for one output slot, as stated. Each part is absent where the record has none."""

    scores: dict[str, float] | None
    checks: list[OutputCheck]
    detections: dict[str, DetectionVerdict] | None
    """Each element the producer judged, with its verdict as stated; None when the record has no detections."""
    error: str | None
    """The error text the manifest's prose records for this very slot, under `prose.outputs` at
    `replica-<replica>/<node>-<index>`. Replicas that share a node and index have their own entries."""


class RecordedManifest(BaseModel):
    """What the manifest states about the whole result: the failure it records and its prose, as stated."""

    failure: dict[str, Any] | None
    prose: dict[str, Any] | None


@dataclass(frozen=True)
class OutputSlot:
    """One output slot of the record's manifest: where it sits, the producer's status label, and its verified PNG
    bytes or the reason it has none."""

    replica: int
    node: str
    index: int
    status: OutputStatus
    content: bytes | ImageUnavailableReason
    evidence: OutputEvidence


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


def _directories(project: Path, location: RecordedLocation) -> tuple[Path, Path]:
    """The record's own experiment directory and the output root it must stay inside, both real."""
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
    return real_directory, real_root


def _owned(experiment: str, replica: _Replica) -> list[bool]:
    """For each slot of the replica, whether its identity belongs where it sits: this experiment, this replica, a
    node the output route can name, and stated once. An identity stated twice is ambiguous, so neither is owned."""
    belongs = [
        item.identity.run_id == experiment
        and item.identity.replica_index == replica.replica_index
        and "/" not in item.identity.node_id
        for item in replica.outputs
    ]
    counts = Counter(
        (item.identity.node_id, item.identity.output_index)
        for item, belong in zip(replica.outputs, belongs, strict=True)
        if belong
    )
    return [
        belong and counts[(item.identity.node_id, item.identity.output_index)] == 1
        for item, belong in zip(replica.outputs, belongs, strict=True)
    ]


def _entries(value: object) -> list[dict[str, Any]]:
    return [entry for entry in value if isinstance(entry, dict)] if isinstance(value, list) else []


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _evidence(item: _Output, replica: int, owned: bool, prose: object) -> OutputEvidence:
    """The slot's recorded scores, checks and detections, and its prose error, each as the manifest states it. The prose
    error is keyed by the slot's own replica, node and index, so a slot whose identity is not its own has none."""
    scores = (
        {
            name: float(value)
            for name, value in item.scores.items()
            if isinstance(value, int | float) and not isinstance(value, bool)
        }
        if isinstance(item.scores, dict)
        else None
    )
    checks = [
        OutputCheck(name=entry["name"], status=entry["status"], reason=_text(entry.get("reason")))
        for entry in _entries(item.checks)
        if isinstance(entry.get("name"), str) and isinstance(entry.get("status"), str)
    ]
    detections = (
        {element: verdict for element, verdict in item.detections.items() if verdict in get_args(DetectionVerdict)}
        if isinstance(item.detections, dict)
        else None
    )
    outputs = prose.get("outputs") if isinstance(prose, dict) else None
    key = f"replica-{replica}/{item.identity.node_id}-{item.identity.output_index}"
    error = _text(outputs.get(key)) if owned and isinstance(outputs, dict) else None
    return OutputEvidence(scores=scores, checks=checks, detections=detections, error=error)


def _slot_content(item: _Output, owned: bool, real_directory: Path, real_root: Path) -> tuple[bytes, Path]:
    if not owned:
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)
    if item.file is None:
        raise _Unavailable(ImageUnavailableReason.MISSING_FILE)
    image = _real(real_directory / item.file)
    _confine(image, real_directory, real_root)
    content = _read(image)
    if item.sha256 is None or hashlib.sha256(content).hexdigest() != item.sha256.lower():
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)
    if not content.startswith(_PNG_SIGNATURE):
        raise _Unavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)
    return content, image


def _slots(project: Path, location: RecordedLocation) -> list[OutputSlot]:
    real_directory, real_root = _directories(project, location)
    manifest = _manifest(real_directory, real_root)
    if manifest.run_id != location.experiment:
        raise _Unavailable(ImageUnavailableReason.IDENTITY_MISMATCH)
    indices = [replica.replica_index for replica in manifest.replicas]
    if len(set(indices)) != len(indices):
        raise _Unavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)

    judged: list[tuple[OutputSlot, Path | None]] = []
    for replica in manifest.replicas:
        for item, owned in zip(replica.outputs, _owned(location.experiment, replica), strict=True):
            content: bytes | ImageUnavailableReason
            try:
                content, path = _slot_content(item, owned, real_directory, real_root)
            except _Unavailable as failure:
                content, path = failure.reason, None
            identity = item.identity
            slot = OutputSlot(
                replica.replica_index,
                identity.node_id,
                identity.output_index,
                item.status,
                content,
                _evidence(item, replica.replica_index, owned, manifest.prose),
            )
            judged.append((slot, path))
    # A file two verified slots claim cannot be attributed to either, so neither keeps it.
    claims = Counter(path for _, path in judged if path is not None)
    shared = ImageUnavailableReason.IDENTITY_MISMATCH
    return [
        replace(slot, content=shared) if path is not None and claims[path] > 1 else slot for slot, path in judged
    ]


def read_outputs(project: Path, location: RecordedLocation) -> list[OutputSlot] | ImageUnavailableReason:
    """Every output slot of the record's manifest in manifest order, each verified alone, or why the record's
    structure cannot be trusted at all. Never raises for a bad target."""
    try:
        return _slots(project, location)
    except _Unavailable as failure:
        return failure.reason


def read_image(project: Path, location: RecordedLocation) -> bytes | ImageUnavailableReason:
    """The verified PNG bytes of a record with exactly one output slot, or why there are none. A record with no slot
    or several has no single image: each of its slots is read by `read_outputs`."""
    slots = read_outputs(project, location)
    if isinstance(slots, ImageUnavailableReason):
        return slots
    if len(slots) != 1:
        return ImageUnavailableReason.UNSUPPORTED_LAYOUT
    return slots[0].content


def read_manifest(project: Path, location: RecordedLocation) -> RecordedManifest | None:
    """The failure and prose the record's manifest states, or None when its manifest cannot be read from the record's
    own output location. Independent of whether any image verifies."""
    try:
        real_directory, real_root = _directories(project, location)
        manifest = _manifest(real_directory, real_root)
    except _Unavailable:
        return None
    if manifest.run_id != location.experiment:
        return None
    failure, prose = manifest.failure, manifest.prose
    return RecordedManifest(
        failure=failure if isinstance(failure, dict) else None, prose=prose if isinstance(prose, dict) else None
    )
