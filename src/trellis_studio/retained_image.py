"""The images a recorded experiment retains, each verified alone, or the reason one cannot be shown.

The record's `output_subpath` (from `clo history`) names the project-relative directory, under the target's
`clo/output`, that holds its manifest and media. It is read as written: Optimus gives each execution its own
directory, so the name says nothing about the experiment id and is never compared with one. The shared reader
(`recorded_evidence.read_record`) decodes the manifest and checks every named file against the producer's digest; this
module only presents that to history. Nothing is guessed from filenames or directory listings, and nothing is written.
The rest of the studio sees only `ImageUnavailableReason`.
"""

from pathlib import Path
from typing import Annotated, Any, Literal, assert_never

from pydantic import BaseModel, Field

from trellis_studio.recorded_evidence import (
    DetectionObservation,
    ImageUnavailableReason,
    RecordedCheck,
    RecordedMissingEvidence,
    RecordedOutput,
    RecordedResult,
    RecordUnavailable,
    read_record,
)

OUTPUT_ROOT = Path("clo") / "output"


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


class OutputEvidence(BaseModel):
    """What the manifest records for one output slot, as stated. Each part is absent where the record has none."""

    scores: dict[str, float] | None
    checks: list[RecordedCheck]
    detections: dict[str, DetectionObservation] | None
    """Each element the producer judged, with its verdict as stated; None when the record has no detections."""
    missing_evidence: list[RecordedMissingEvidence] | None
    """The evidence the output lacked, with the reason as stated; an entry about the whole output has no target."""
    error: str | None
    """The error text the manifest's prose records for this very slot."""


class RecordedManifest(BaseModel):
    """What the manifest states about the whole result: the failure it records and its prose, as stated."""

    failure: dict[str, Any] | None
    prose: dict[str, Any] | None


def evidence_of(output: RecordedOutput) -> OutputEvidence:
    return OutputEvidence(
        scores=output.scores,
        checks=list(output.checks or ()),
        detections=output.observed.detections,
        missing_evidence=None if output.observed.missing_evidence is None else list(output.observed.missing_evidence),
        error=output.error,
    )


def read_output_record(project: Path, output_dir: str | None) -> RecordedResult | ImageUnavailableReason:
    """The manifest of the project-relative directory a record names, or why it cannot be read. Never raises for a
    bad target. A directory that resolves outside `clo/output` is unsafe."""
    if output_dir is None:
        return ImageUnavailableReason.NOT_RECORDED
    root = (project / OUTPUT_ROOT).resolve()
    try:
        return read_record(root / output_dir, root)
    except RecordUnavailable as failure:
        return failure.reason


def read_manifest(project: Path, output_dir: str | None) -> RecordedManifest | None:
    """The failure and prose the record's manifest states, or None when it cannot be read. Independent of whether
    any image verifies."""
    record = read_output_record(project, output_dir)
    if isinstance(record, ImageUnavailableReason):
        return None
    failure = None if record.failure is None else record.failure.model_dump(exclude_none=True)
    return RecordedManifest(failure=failure, prose=record.prose)
