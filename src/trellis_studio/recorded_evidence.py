"""What comfy-opt recorded about a run, read by the one reader both Studio's attempts and external browsing use.

`read_record` decodes a run directory's `manifest.json` (the shapes are in `tests/engine_shapes/`), whether that
directory is an attempt's evaluation directory or the `clo/output/...` directory a commit's `CLO-Output-Dir` names.
Callers keep what is theirs: the adapter its process liveness and status file, run history its Git lookup.

The manifest's own `run_id` and each output's identity are compared with each other (and with the caller's real run id
when it has one), never with a directory name. Every path the manifest names must resolve inside the caller's `root`,
and an image is shown only when its file's sha256 is the producer's digest for that output.

The recorded values travel through retention into the attempt record, the attempt view and the Studio Agent's reads.
They are evidence beside Studio's own verdicts and never decide one. The vocabularies are the engine's: a check's
`status` is carried as written (`passed`, `failed` or `unverified`). An optional record stated in a form this module
does not know is named in an `unreadable` list beside the output or run it belongs to, so it reads as stated and
unusable, never as absent. It never affects an image or a score.
"""

import hashlib
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, ValidationError

SUPPORTED_LAYOUT = 1
MANIFEST_FILE = "manifest.json"


class RecordedCheck(BaseModel):
    """One of an output's checks: its name, its status, and the reason the engine gave (`reason` is None when it gave
    none, as for a passed check)."""

    model_config = ConfigDict(frozen=True, strict=True)

    name: str
    status: str
    reason: str | None = None


class CheckSummary(BaseModel):
    """One check name across the run's outputs: its overall status and how many outputs passed, failed or were
    unverified."""

    model_config = ConfigDict(frozen=True, strict=True)

    status: str
    passed: int
    failed: int
    unverified: int


class RecordedFailure(BaseModel):
    """What the engine recorded about a failure or about unscored outputs. A status file states the failure's `phase`,
    `code`, `message` and `node_id`; a manifest states `phase` and `code` and its `prose`. A field the record does not
    state is None."""

    model_config = ConfigDict(frozen=True, strict=True)

    phase: str | None = None
    code: str | None = None
    message: str | None = None
    node_id: str | None = None
    prose: dict[str, JsonValue] | None = None


DetectionObservation = Literal["present", "absent", "not_judged"]

class RecordedMissingEvidence(BaseModel):
    """Evidence an output lacked: the `kind` of evidence and the `target` it was wanted for, as written. An entry
    about the whole output, such as `analyst_not_configured`, has no target."""

    model_config = ConfigDict(frozen=True, strict=True)

    kind: str
    target: str | None = None


class RecordedObservations(BaseModel):
    """What the engine recorded of one output beside its checks: the element-by-element `detections` observation
    (`present`, `absent` or `not_judged`, kept apart from the positive elements Studio qualifies on), the evidence the
    output lacked, and its numeric metrics. A field the record does not state is None; `[]` and `{}` are stated empty.
    `unreadable` names every optional record of the output, checks included, stated in a form not read."""

    model_config = ConfigDict(frozen=True, strict=True)

    detections: dict[str, DetectionObservation] | None = None
    missing_evidence: tuple[RecordedMissingEvidence, ...] | None = None
    metrics: dict[str, float] | None = None
    unreadable: tuple[str, ...] = ()


class ImageUnavailableReason(StrEnum):
    NOT_RECORDED = "not_recorded"
    MISSING_FILE = "missing_file"
    UNSAFE_PATH = "unsafe_path"
    IDENTITY_MISMATCH = "identity_mismatch"
    UNSUPPORTED_LAYOUT = "unsupported_layout"


class RecordUnavailable(Exception):
    """The run directory has no manifest this reader accepts, for `reason`."""

    def __init__(self, reason: ImageUnavailableReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


OutputStatus = Literal[
    "scored", "render_failed", "evaluator_failed_with_image", "evaluator_failed_without_image", "missing"
]


@dataclass(frozen=True)
class OutputIdentity:
    """The producer's identity of one output. It travels to retention so a position alone never reassigns media."""

    run_id: str
    replica_index: int
    node_id: str
    output_index: int


class StatedFailure(BaseModel):
    """A failure as a status file or manifest states it."""

    model_config = ConfigDict(strict=True, extra="ignore")

    phase: str | None = None
    code: str | None = None
    message: str | None = None
    node_id: str | int | None = None


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")  # the engine adds fields additively


class _Identity(_Strict):
    run_id: str
    replica_index: int
    node_id: str
    output_index: int


class _Item(_Strict):
    identity: _Identity
    status: OutputStatus
    file: str | None = None
    sha256: str | None = None
    scores: dict[str, float] | None = None
    # Optional records are held as written and judged one by one, so one in an unknown form costs only itself.
    checks: JsonValue = None
    detections: JsonValue = None
    missing_evidence: JsonValue = None
    metrics: JsonValue = None


class _Replica(_Strict):
    replica_index: int
    outputs: list[_Item]


class _Evaluator(_Strict):
    kind: str


class _Manifest(_Strict):
    layout_version: int
    run_id: str
    state: Literal["complete", "failed"]
    evaluator: _Evaluator
    replicas: list[_Replica]
    aggregates: dict[str, float] | None = None
    checks: JsonValue = None
    failure: StatedFailure | None = None
    prose: JsonValue = None


_Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
_OUTPUT_RECORDS: dict[str, TypeAdapter[Any]] = {
    "checks": TypeAdapter(list[RecordedCheck]),
    "detections": TypeAdapter(dict[str, DetectionObservation]),
    "missing_evidence": TypeAdapter(list[RecordedMissingEvidence]),
    "metrics": TypeAdapter(dict[str, _Number]),
}
_RUN_RECORDS: dict[str, TypeAdapter[Any]] = {
    "checks": TypeAdapter(dict[str, CheckSummary]),
    "prose": TypeAdapter(dict[str, JsonValue]),
}


def _stated(
    adapters: dict[str, TypeAdapter[Any]], written: dict[str, JsonValue], unreadable: list[str]
) -> dict[str, Any]:
    """Each stated record in the form the engine's shape gives it; a record in another form is named, not read."""
    kept: dict[str, Any] = {}
    for name, adapter in adapters.items():
        value = written.get(name)
        if value is None:
            continue
        try:
            kept[name] = adapter.validate_python(value, strict=True)
        except ValidationError:
            unreadable.append(name)
    return kept


@dataclass(frozen=True)
class RecordedOutput:
    """One output slot of the manifest. `image` is the verified file or the reason there is none."""

    identity: OutputIdentity
    status: OutputStatus
    scores: dict[str, float] | None
    checks: tuple[RecordedCheck, ...] | None  # None: the output states none
    observed: RecordedObservations
    image: Path | ImageUnavailableReason
    error: str | None
    """The manifest prose's error text for this slot, under `prose.outputs` at `replica-<replica>/<node>-<index>`."""


@dataclass(frozen=True)
class RecordedResult:
    run_id: str
    state: Literal["complete", "failed"]
    evaluator_kind: str
    outputs: tuple[RecordedOutput, ...]
    """In replica order, then the manifest's order within a replica."""
    aggregates: dict[str, float] | None
    failure: StatedFailure | None
    checks: dict[str, CheckSummary] | None = field(default=None)
    prose: dict[str, JsonValue] | None = field(default=None)
    unreadable: tuple[str, ...] = ()


def _inside(path: Path, root: Path) -> Path:
    try:
        real = path.resolve()
    except (OSError, RuntimeError, ValueError):
        raise RecordUnavailable(ImageUnavailableReason.UNSAFE_PATH) from None
    if not real.is_relative_to(root):
        raise RecordUnavailable(ImageUnavailableReason.UNSAFE_PATH)
    return real


def _digest(file: Path) -> str:
    sha = hashlib.sha256()
    with file.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            sha.update(chunk)
    return sha.hexdigest()


def _image(directory: Path, root: Path, item: _Item) -> Path | ImageUnavailableReason:
    """The output's own file when it is inside `root`, a regular file and the file the producer's digest describes."""
    if item.file is None:
        return ImageUnavailableReason.MISSING_FILE
    try:
        image = _inside(directory / item.file, root)
        if not image.is_file():
            return ImageUnavailableReason.MISSING_FILE
        if item.sha256 is None or _digest(image) != item.sha256.lower():
            return ImageUnavailableReason.IDENTITY_MISMATCH
    except RecordUnavailable as failure:
        return failure.reason
    except OSError:
        return ImageUnavailableReason.MISSING_FILE
    return image


def _output(directory: Path, root: Path, item: _Item, prose: dict[str, JsonValue] | None) -> RecordedOutput:
    unreadable: list[str] = []
    stated = _stated(_OUTPUT_RECORDS, {name: getattr(item, name) for name in _OUTPUT_RECORDS}, unreadable)
    metrics = stated.get("metrics")
    observed = RecordedObservations(
        detections=stated.get("detections"),
        missing_evidence=None if "missing_evidence" not in stated else tuple(stated["missing_evidence"]),
        metrics=None if metrics is None else {name: float(value) for name, value in metrics.items()},
        unreadable=tuple(unreadable),
    )
    identity = OutputIdentity(
        item.identity.run_id, item.identity.replica_index, item.identity.node_id, item.identity.output_index
    )
    outputs = None if prose is None else prose.get("outputs")
    error = (
        outputs.get(f"replica-{identity.replica_index}/{identity.node_id}-{identity.output_index}")
        if isinstance(outputs, dict)
        else None
    )
    return RecordedOutput(
        identity,
        item.status,
        item.scores,
        None if "checks" not in stated else tuple(stated["checks"]),
        observed,
        _image(directory, root, item),
        error if isinstance(error, str) else None,
    )


def read_record(directory: Path, root: Path, run_id: str | None = None) -> RecordedResult:
    """The run directory's manifest. `root` is the resolved directory every path the manifest names must stay inside.
    `run_id` is the producer's identity of the run when the caller launched it; otherwise the manifest and its outputs
    only have to agree with each other: each output states the manifest's run id and the replica it sits in, once.
    Raises `RecordUnavailable` when no manifest can be accepted."""
    path = _inside(directory / MANIFEST_FILE, root)
    try:
        text = path.read_text()
    except FileNotFoundError:
        raise RecordUnavailable(ImageUnavailableReason.MISSING_FILE) from None
    except (OSError, UnicodeDecodeError):
        raise RecordUnavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT) from None
    try:
        manifest = _Manifest.model_validate_json(text)
    except ValidationError:
        raise RecordUnavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT) from None
    indices = [replica.replica_index for replica in manifest.replicas]
    if (
        manifest.layout_version != SUPPORTED_LAYOUT
        or len(set(indices)) != len(indices)
        or (manifest.state == "complete" and manifest.failure is not None)
    ):
        raise RecordUnavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)
    if run_id is not None and manifest.run_id != run_id:
        raise RecordUnavailable(ImageUnavailableReason.IDENTITY_MISMATCH)
    unreadable: list[str] = []
    kept = _stated(_RUN_RECORDS, {"checks": manifest.checks, "prose": manifest.prose}, unreadable)
    prose = kept.get("prose")
    outputs: list[RecordedOutput] = []
    stated: set[tuple[int, str, int]] = set()
    for replica in manifest.replicas:
        for item in replica.outputs:
            identity = item.identity
            key = (identity.replica_index, identity.node_id, identity.output_index)
            if identity.run_id != manifest.run_id or identity.replica_index != replica.replica_index or key in stated:
                raise RecordUnavailable(ImageUnavailableReason.IDENTITY_MISMATCH)
            stated.add(key)
            outputs.append(_output(directory, root, item, prose))
    return RecordedResult(
        manifest.run_id,
        manifest.state,
        manifest.evaluator.kind,
        tuple(outputs),
        manifest.aggregates,
        manifest.failure,
        kept.get("checks"),
        prose,
        tuple(unreadable),
    )
