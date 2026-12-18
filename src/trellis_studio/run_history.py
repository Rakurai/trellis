"""A project's recorded runs, experiments and comparisons, read-only, from the installed Optimus read commands.

The facts come from `optimus_cli`: a run is what `clo runs` lists, an experiment what `clo history` lists for it and an
experiment's parent diff what `clo show` reports. Nothing is read from a run branch or a commit message, so a clone that
holds only remote-tracking refs reads the same. Git supplies only the workflow sources of a commit and the diff of a
base the operator chose. Nothing here checks out, writes or picks a run for the caller. It is reached only through the
project-store boundary.

A run's id is opaque to a client and stable: it is derived from the CLI's run id alone, so it survives a restart, a
branch that advances and a branch that is rewound. An experiment is selected by that id and its commit, never by name
or by the latest tip.
"""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from pydantic import BaseModel, Field

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import git_command, git_environment
from trellis_studio.optimus_cli import (
    CliBaseline,
    CliRecord,
    CliRun,
    DiffTooLarge,
    read_history,
    read_runs,
    read_shown,
)
from trellis_studio.recorded_evidence import ImageUnavailableReason, OutputStatus, RecordedOutput, RecordedResult
from trellis_studio.retained_image import (
    OUTPUT_ROOT,
    AvailableImage,
    ExperimentImage,
    OutputEvidence,
    RecordedManifest,
    evidence_of,
    read_manifest,
    read_output_record,
    unavailable,
)
from trellis_studio.workflow_sources import (
    MAX_SOURCE_BYTES,
    SOURCE_PATHS,
    SourceMissing,
    SourceUnreadable,
    WorkflowChange,
    summarize_edits,
)

_COMMIT = re.compile(r"[0-9a-f]{40}")
MAX_DIFF_BYTES = 1_048_576
"""The largest raw diff the comparison shows: 1 MiB, four times one workflow source's limit, so any pair of ordinary
sources fits. A larger diff is reported as `diff_too_large`, never clipped."""


class ExperimentEntry(BaseModel):
    commit: str
    experiment: str
    outcome: str
    eligible: bool | None
    """The CLI's eligibility of the record, or None for an incomplete record that states none: never inferred."""


class MeasuredBaseline(BaseModel):
    status: Literal["measured"] = "measured"
    commit: str
    primary_metric: str | None
    primary_value: float | None
    """None when the record states no primary score: an absence, never zero."""


class BaselineNotRecorded(BaseModel):
    status: Literal["not_recorded"] = "not_recorded"


RunBaseline = Annotated[MeasuredBaseline | BaselineNotRecorded, Field(discriminator="status")]


class RunView(BaseModel):
    id: str
    branch: str
    baseline: RunBaseline
    experiments: list[ExperimentEntry]


class RunList(BaseModel):
    runs: list[RunView]


class RunReference(BaseModel):
    id: str
    branch: str


class ExperimentOutput(BaseModel):
    """One output slot of the record's manifest: the producer's identity, its status label as stated, its own image
    and the evidence the manifest records for it."""

    replica: int
    node: str
    index: int
    result: OutputStatus
    image: ExperimentImage
    evidence: OutputEvidence
    """What the manifest records for the slot, whether or not its image can be shown."""


class Abandonment(BaseModel):
    reason: str | None
    """The record's `abandon_reason` as stated, or None when it states none or an empty one."""


class MeasureTaken(BaseModel):
    status: Literal["measured"] = "measured"
    value: float


class MeasureUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"


MeasureSide = Annotated[MeasureTaken | MeasureUnavailable, Field(discriminator="status")]


class Metric(BaseModel):
    """One metric of the record, before and after, over the names either of its two sets states."""

    name: str
    before: MeasureSide
    after: MeasureSide


class ExperimentView(BaseModel):
    run: RunReference
    commit: str
    experiment: str
    outcome: str
    eligible: bool | None
    hypothesis: str | None
    lesson: str | None
    metrics: list[Metric]
    abandonment: Abandonment | None
    """Why the record was abandoned. Separate from `image`: an abandoned record with no media still has both."""
    manifest: RecordedManifest | None
    """What the record's manifest states about the whole result, or None when its output location is not readable."""
    image: ExperimentImage
    """The image of a record with one output slot. A record with several has no single image, so it is unavailable
    and each slot's own image is in `outputs`."""
    outputs: list[ExperimentOutput]


class BaselineView(BaseModel):
    """A run's measured baseline in the shape of an experiment, with the same image and output-slot unions."""

    run: RunReference
    commit: str
    primary_metric: str | None
    primary_value: float | None
    image: ExperimentImage
    outputs: list[ExperimentOutput]


def _run_id(cli_run: str) -> str:
    return "r" + cli_run.encode().hex()


def _cli_run_id(run_id: str) -> str | None:
    """The CLI's run id an opaque id stands for, or None when it stands for none."""
    if not run_id.startswith("r"):
        return None
    try:
        return bytes.fromhex(run_id[1:]).decode()
    except ValueError:
        return None


def _reference(run: CliRun) -> RunReference:
    return RunReference(id=_run_id(run.run_id), branch=run.ref)


def _not_found_run() -> StudioError:
    return StudioError(ErrorKind.RUN_NOT_FOUND, "There is no run with that identifier.")


def _history(project: Path, cli_run: str | None) -> list[CliRecord]:
    records = None if cli_run is None else read_history(project, cli_run)
    if records is None:
        raise _not_found_run()
    return records


def _run(project: Path, run_id: str) -> tuple[list[CliRun], CliRun]:
    runs = read_runs(project)
    run = next((run for run in runs if _run_id(run.run_id) == run_id), None)
    if run is None:
        raise _not_found_run()
    return runs, run


def _record(records: list[CliRecord], commit: str) -> CliRecord:
    record = next((record for record in records if record.commit_sha == commit), None)
    if record is None:
        raise StudioError(ErrorKind.EXPERIMENT_NOT_FOUND, "That run records no experiment with that commit.")
    return record


def has_recorded_run(project: Path) -> bool:
    """True when the CLI lists a run for the repository. A command that fails reads as none."""
    try:
        return bool(read_runs(project))
    except StudioError:
        return False


def list_runs(project: Path) -> RunList:
    listed: list[RunView] = []
    for run in read_runs(project):
        records = read_history(project, run.run_id)
        if records is None:
            continue
        baseline: MeasuredBaseline | BaselineNotRecorded = (
            BaselineNotRecorded()
            if run.baseline is None
            else MeasuredBaseline(
                commit=run.baseline.commit_sha,
                primary_metric=run.baseline.primary_metric,
                primary_value=run.baseline.primary_score,
            )
        )
        entries = [
            ExperimentEntry(
                commit=record.commit_sha,
                experiment=record.experiment_id,
                outcome=record.outcome,
                eligible=record.eligible,
            )
            for record in records
        ]
        listed.append(RunView(id=_run_id(run.run_id), branch=run.ref, baseline=baseline, experiments=entries))
    return RunList(runs=listed)


def _output_url(prefix: str, output: RecordedOutput) -> str:
    identity = output.identity
    return f"{prefix}/outputs/{identity.replica_index}/{quote(identity.node_id, safe='')}/{identity.output_index}/image"


def _shown(image: Path | ImageUnavailableReason, url: str) -> ExperimentImage:
    return unavailable(image) if isinstance(image, ImageUnavailableReason) else AvailableImage(url=url)


def _shown_outputs(
    record: RecordedResult | ImageUnavailableReason, prefix: str
) -> tuple[ExperimentImage, list[ExperimentOutput]]:
    """The single image and the per-slot outputs of a record's manifest. `prefix` is the record's URL, whose
    `/image` is the single image of a record with one slot."""
    if isinstance(record, ImageUnavailableReason):
        return unavailable(record), []
    slots = record.outputs
    image = (
        _shown(slots[0].image, f"{prefix}/image")
        if len(slots) == 1
        else unavailable(ImageUnavailableReason.UNSUPPORTED_LAYOUT)
    )
    # A record with one slot shows that slot under its single-image link, so `outputs[0].image` is `image`.
    outputs = [
        ExperimentOutput(
            replica=slot.identity.replica_index,
            node=slot.identity.node_id,
            index=slot.identity.output_index,
            result=slot.status,
            image=image if len(slots) == 1 else _shown(slot.image, _output_url(prefix, slot)),
            evidence=evidence_of(slot),
        )
        for slot in slots
    ]
    return image, outputs


def _bytes(record: RecordedResult | ImageUnavailableReason, key: tuple[int, str, int] | None) -> bytes:
    """The bytes of the verified image under this replica, node and index (or of the single slot when `key` is None),
    or output_not_found. A slot has an identity of its own, so no other slot's bytes ever stand in."""
    found = (
        []
        if isinstance(record, ImageUnavailableReason)
        else [
            slot.image
            for slot in record.outputs
            if key is None or (slot.identity.replica_index, slot.identity.node_id, slot.identity.output_index) == key
        ]
    )
    if len(found) == 1 and isinstance(found[0], Path):
        try:
            return found[0].read_bytes()
        except OSError:
            pass
    raise StudioError(ErrorKind.OUTPUT_NOT_FOUND, "That record has no such output to show.")


def _side(measures: dict[str, float], name: str) -> MeasureSide:
    return MeasureTaken(value=measures[name]) if name in measures else MeasureUnavailable()


def _metrics(before: dict[str, float], after: dict[str, float]) -> list[Metric]:
    return [
        Metric(name=name, before=_side(before, name), after=_side(after, name))
        for name in sorted(before.keys() | after.keys())
    ]


def _experiment_prefix(run: CliRun, commit: str) -> str:
    return f"/api/project/runs/{_run_id(run.run_id)}/experiments/{commit}"


def read_experiment(project: Path, run_id: str, commit: str) -> ExperimentView:
    _, run = _run(project, run_id)
    record = _record(_history(project, run.run_id), commit)
    image, outputs = _shown_outputs(
        read_output_record(project, record.output_subpath), _experiment_prefix(run, commit)
    )
    return ExperimentView(
        run=_reference(run),
        commit=record.commit_sha,
        experiment=record.experiment_id,
        outcome=record.outcome,
        eligible=record.eligible,
        hypothesis=record.hypothesis or None,
        lesson=record.lesson or None,
        metrics=_metrics(record.metrics_before, record.metrics_after),
        abandonment=Abandonment(reason=record.abandon_reason or None) if record.outcome == "abandoned" else None,
        manifest=read_manifest(project, record.output_subpath),
        image=image,
        outputs=outputs,
    )


def _output_record(project: Path, run_id: str, commit: str) -> RecordedResult | ImageUnavailableReason:
    """The manifest of the record's own output location, from the run's history alone."""
    record = _record(_history(project, _cli_run_id(run_id)), commit)
    return read_output_record(project, record.output_subpath)


def read_experiment_image(project: Path, run_id: str, commit: str) -> bytes:
    """The PNG bytes of a one-slot experiment, or output_not_found when it has no single verified image."""
    return _bytes(_output_record(project, run_id, commit), None)


def read_experiment_output(project: Path, run_id: str, commit: str, replica: int, node: str, index: int) -> bytes:
    """The PNG bytes of one output slot, verified again now, or output_not_found."""
    return _bytes(_output_record(project, run_id, commit), (replica, node, index))


def _baseline_record(project: Path, baseline: CliBaseline) -> RecordedResult | ImageUnavailableReason:
    """The manifest of the location the baseline's evidence names, and never of another.

    No evidence, or evidence outside the output root, names no location: `not_recorded`. Evidence that is a directory
    is the location itself and must hold the manifest. Any other evidence, a file whether or not it is still there, is
    read through the nearest directory above it, under the output root, that holds one. A named location with no
    manifest is recorded but without media: `missing_file`, and no neighbour or earlier attempt stands in.
    """
    if baseline.evidence_ref is None:
        return ImageUnavailableReason.NOT_RECORDED
    path = Path(baseline.evidence_ref)
    try:
        relative = path.relative_to(OUTPUT_ROOT)
    except ValueError:
        return ImageUnavailableReason.NOT_RECORDED
    if path.is_absolute() or ".." in relative.parts or relative == Path("."):
        return ImageUnavailableReason.NOT_RECORDED
    located = project / OUTPUT_ROOT / relative
    if located.is_dir():
        candidates = [relative]
    else:
        candidates = [directory for directory in relative.parents if directory != Path(".")]
    for directory in candidates:
        if (project / OUTPUT_ROOT / directory / "manifest.json").is_file():
            return read_output_record(project, directory.as_posix())
    return ImageUnavailableReason.MISSING_FILE


def _measured(project: Path, run_id: str) -> tuple[CliRun, CliBaseline]:
    """The run and its measured baseline. A run without a measured baseline has none."""
    _, run = _run(project, run_id)
    if run.baseline is None:
        raise StudioError(ErrorKind.BASELINE_NOT_FOUND, "That run records no measured baseline.")
    return run, run.baseline


def read_baseline(project: Path, run_id: str) -> BaselineView:
    run, baseline = _measured(project, run_id)
    image, outputs = _shown_outputs(
        _baseline_record(project, baseline),
        f"/api/project/runs/{_run_id(run.run_id)}/baseline",
    )
    return BaselineView(
        run=_reference(run),
        commit=baseline.commit_sha,
        primary_metric=baseline.primary_metric,
        primary_value=baseline.primary_score,
        image=image,
        outputs=outputs,
    )


def read_baseline_image(project: Path, run_id: str) -> bytes:
    """The PNG bytes of a one-slot baseline, or output_not_found when it has no single verified image."""
    _, baseline = _measured(project, run_id)
    return _bytes(_baseline_record(project, baseline), None)


def read_baseline_output(project: Path, run_id: str, replica: int, node: str, index: int) -> bytes:
    """The PNG bytes of one baseline output slot, verified again now, or output_not_found."""
    _, baseline = _measured(project, run_id)
    return _bytes(_baseline_record(project, baseline), (replica, node, index))


BaseKind = Literal["experiment", "baseline"]
ConstraintStatus = Literal["passed", "failed", "unverified"]
_CONSTRAINT_STATUSES = ("passed", "failed", "unverified")


class MeasuredParent(BaseModel):
    """The automatic base: the commit the record names as its measured parent, when its run records it."""

    status: Literal["measured_parent"] = "measured_parent"
    run: RunReference
    commit: str
    experiment: str | None
    kind: BaseKind
    basis: Literal["recorded"] = "recorded"


class SelectedBase(BaseModel):
    status: Literal["selected"] = "selected"
    run: RunReference
    commit: str
    experiment: str | None
    kind: BaseKind


class BaseUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    reason: Literal["unresolved_parent"] = "unresolved_parent"


ComparisonBase = Annotated[MeasuredParent | SelectedBase | BaseUnavailable, Field(discriminator="status")]


class EditsAvailable(BaseModel):
    status: Literal["available"] = "available"
    changes: list[WorkflowChange]


class EditsUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    reason: Literal["base_missing", "source_missing", "source_unreadable"]


ComparisonEdits = Annotated[EditsAvailable | EditsUnavailable, Field(discriminator="status")]


class DiffAvailable(BaseModel):
    status: Literal["available"] = "available"
    text: str
    """The unified diff of the two revisions, at most `MAX_DIFF_BYTES`; empty when nothing changed. A larger diff is
    `DiffUnavailable` with `diff_too_large`."""


class DiffUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    reason: Literal["base_missing", "diff_too_large"] = "base_missing"


ComparisonDiff = Annotated[DiffAvailable | DiffUnavailable, Field(discriminator="status")]


class Measure(BaseModel):
    name: str
    selected: MeasureSide
    base: MeasureSide


class ConstraintCheck(BaseModel):
    name: str
    status: ConstraintStatus


class ComparedRecord(BaseModel):
    commit: str
    experiment: str


class ComparisonView(BaseModel):
    """One experiment against its comparison base. Nothing here is commit prose."""

    selected: ComparedRecord
    base: ComparisonBase
    edits: ComparisonEdits
    diff: ComparisonDiff
    measures: list[Measure]
    checks: list[ConstraintCheck]
    evidence_ref: str | None


@dataclass(frozen=True)
class _Anchor:
    run: CliRun
    commit: str
    experiment: str | None
    kind: BaseKind
    measures: dict[str, float]
    """The base record's after-set: the experiment's `metrics_after` or the baseline's own metrics."""


_UNRESOLVED = BaseUnavailable()


def _anchor_of(run: CliRun, records: list[CliRecord], commit: str, *, besides: str | None = None) -> _Anchor | None:
    """The run's measured baseline or experiment that this commit records, or None."""
    if run.baseline is not None and run.baseline.commit_sha == commit:
        return _Anchor(run, commit, None, "baseline", run.baseline.metrics)
    record = next((item for item in records if item.commit_sha == commit and item.commit_sha != besides), None)
    return None if record is None else _Anchor(run, commit, record.experiment_id, "experiment", record.metrics_after)


def _git(project: Path, *args: str) -> bytes:
    command = git_command(project, *args)
    command.insert(1, "--no-optional-locks")
    result = subprocess.run(command, env=git_environment(), capture_output=True)
    if result.returncode != 0:
        raise StudioError(ErrorKind.NOT_A_TRELLIS_PROJECT, "The repository's runs cannot be read.")
    return result.stdout


def _git_bounded(project: Path, limit: int, *args: str) -> bytes | None:
    """Git's output when it fits `limit` bytes, None when it does not. At most `limit + 1` bytes are ever buffered:
    Git is stopped as soon as the output passes the limit."""
    command = git_command(project, *args)
    command.insert(1, "--no-optional-locks")
    with subprocess.Popen(
        command, env=git_environment(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as process:
        assert process.stdout is not None
        output = process.stdout.read(limit + 1)
        if len(output) > limit:
            process.kill()
            return None
        if process.wait() != 0:
            raise StudioError(ErrorKind.NOT_A_TRELLIS_PROJECT, "The repository's runs cannot be read.")
    return output


def _source_blobs(project: Path, commit: str) -> dict[str, bytes | None]:
    """The workflow sources of a commit's own tree, by path, None where the tree lacks one. Only regular files within
    the byte limit are read, by object id from the pinned commit, so no link is followed and no filter runs."""
    listing = _git(project, "ls-tree", "-z", "--long", commit, "--", *SOURCE_PATHS)
    found: dict[str, bytes | None] = dict.fromkeys(SOURCE_PATHS)
    for entry in listing.decode(errors="replace").split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        fields = meta.split()
        if path not in found:
            continue
        if len(fields) != 4 or fields[0] not in ("100644", "100755") or fields[1] != "blob":
            raise SourceUnreadable
        if not fields[3].isdigit() or int(fields[3]) > MAX_SOURCE_BYTES:
            raise SourceUnreadable
        found[path] = _git(project, "cat-file", "blob", fields[2])
    return found


def _edits(project: Path, base: str, selected: str) -> ComparisonEdits:
    try:
        return EditsAvailable(changes=summarize_edits(_source_blobs(project, base), _source_blobs(project, selected)))
    except SourceMissing:
        return EditsUnavailable(reason="source_missing")
    except SourceUnreadable:
        return EditsUnavailable(reason="source_unreadable")


def _diff(project: Path, base: str, selected: str) -> DiffAvailable | DiffUnavailable:
    text = _git_bounded(
        project,
        MAX_DIFF_BYTES,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-renames",
        base,
        selected,
        "--",
        "surfaces/",
        "template.json",
    )
    if text is None:
        return DiffUnavailable(reason="diff_too_large")
    return DiffAvailable(text=text.decode(errors="replace"))


def _checks(constraints: dict[str, str]) -> list[ConstraintCheck]:
    """The record's constraints in the CLI's order; a status outside the closed set reads as unverified."""
    return [
        ConstraintCheck(name=name, status=status if status in _CONSTRAINT_STATUSES else "unverified")  # type: ignore[arg-type]
        for name, status in constraints.items()
    ]


def _chosen(project: Path, runs: list[CliRun], run: CliRun, records: list[CliRecord], base: str) -> _Anchor:
    """The commit some run records, as an experiment or measured baseline. Anything else is base_not_found and no other
    revision replaces it."""
    found = _anchor_of(run, records, base) if _COMMIT.fullmatch(base) else None
    if found is None and _COMMIT.fullmatch(base):
        for other in runs:
            if other != run:
                found = _anchor_of(other, read_history(project, other.run_id) or [], base)
                if found is not None:
                    break
    if found is None:
        raise StudioError(ErrorKind.BASE_NOT_FOUND, "No run records a revision with that commit to compare with.")
    return found


def _recorded_diff(project: Path, run: CliRun, record: CliRecord) -> ComparisonDiff:
    """The CLI's own patch from the measured parent, verbatim."""
    shown = read_shown(project, run.run_id, record.experiment_id)
    if isinstance(shown, DiffTooLarge):
        return DiffUnavailable(reason="diff_too_large")
    if shown.commit_sha != record.commit_sha or shown.measured_parent != record.measured_parent:
        # The run changed between `history` and `show`: this patch is another commit's, or from another parent.
        raise StudioError(ErrorKind.EXPERIMENT_NOT_FOUND, "That run no longer records that experiment as it was read.")
    if len((shown.diff or "").encode()) > MAX_DIFF_BYTES:
        return DiffUnavailable(reason="diff_too_large")
    if shown.changed_paths is None:
        return DiffUnavailable()
    return DiffAvailable(text=shown.diff or "")


def read_comparison(project: Path, run_id: str, commit: str, base: str | None) -> ComparisonView:
    """The selected experiment against its measured parent, or against `base` when one is chosen.

    The automatic base is the commit the record names as its measured parent when its run records that commit; any
    other, or none, is unresolved and nothing replaces it. Its diff is the CLI's. A chosen `base` is any commit some
    run records, compared in Git.
    """
    runs, run = _run(project, run_id)
    records = _history(project, run.run_id)
    record = _record(records, commit)
    anchor = (
        _chosen(project, runs, run, records, base)
        if base is not None
        else _anchor_of(run, records, record.measured_parent, besides=commit) if record.measured_parent else None
    )
    base_view: ComparisonBase
    edits: ComparisonEdits
    diff: ComparisonDiff
    if anchor is None:
        base_view, edits, diff = _UNRESOLVED, EditsUnavailable(reason="base_missing"), DiffUnavailable()
        anchor_measures: dict[str, float] = {}
    else:
        reference = _reference(anchor.run)
        base_view = (
            SelectedBase(run=reference, commit=anchor.commit, experiment=anchor.experiment, kind=anchor.kind)
            if base is not None
            else MeasuredParent(
                run=reference, commit=anchor.commit, experiment=anchor.experiment, kind=anchor.kind
            )
        )
        edits = _edits(project, anchor.commit, commit)
        diff = _diff(project, anchor.commit, commit) if base is not None else _recorded_diff(project, run, record)
        anchor_measures = anchor.measures
    names = sorted(record.metrics_after.keys() | anchor_measures.keys())
    return ComparisonView(
        selected=ComparedRecord(commit=commit, experiment=record.experiment_id),
        base=base_view,
        edits=edits,
        diff=diff,
        measures=[
            Measure(name=name, selected=_side(record.metrics_after, name), base=_side(anchor_measures, name))
            for name in names
        ],
        checks=_checks(record.constraints),
        evidence_ref=record.evidence_ref,
    )
