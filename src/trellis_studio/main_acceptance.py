"""Reviewing a result and accepting it as a Main revision.

Git supplies objects, the ref compare-and-swap and the index and working tree update. The attempt store supplies the
retained record and images, and the proposal blobs are the existing providers. This module supplies
only what is acceptable, the evidence snapshot with its digest, and idempotency. Nothing here contacts ComfyUI, the
engine or an attempt launch, and no Git or engine text reaches a response or a log.
"""

import asyncio
import hashlib
import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from trellis_studio.approval import ResultSlot, ResultView, result_view
from trellis_studio.attempt_store import Attempt, AttemptState, AttemptStore, SlotStatus
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import run_git
from trellis_studio.main_revision import (
    Evidence,
    EvidenceImage,
    EvidenceOutput,
    RevisionSource,
    RevisionView,
    read_revision,
)
from trellis_studio.main_store import (
    EVIDENCE_RECORD,
    MAIN_REF,
    REVISION_RECORD,
    UNREADABLE_MESSAGE,
    WORKFLOW_FILE,
    MainChanged,
    MainStore,
    MainUnreadable,
    Revision,
    RevisionRecord,
)
from trellis_studio.proposal import RUN_CONFIG_FILE, ProposalStore, WorkflowGraph, workflow_graph
from trellis_studio.recorded_evidence import CheckSummary

logger = logging.getLogger("trellis_studio")

_PRESENT_WITH_IMAGE = {SlotStatus.SCORED, SlotStatus.EVALUATION_FAILED_WITH_IMAGE}
_TARGET_MANIFEST = "clo/manifest.json"
_OUTPUT_ROOT = "output_root"
_QUOTED = re.compile(r"'([^']+)'")
_MAIN_CHANGED = "Main has changed since this result was reviewed. Review it again."
_WRITE_FAILED = "Main could not be updated, so nothing was changed. Accept the result again."
_TARGET_UNAVAILABLE = "The runnable target of this result can no longer be read, so it cannot be applied to Main."


class AcceptanceRequest(BaseModel):
    review_token: str


class Acceptable(BaseModel):
    kind: Literal["acceptable"] = "acceptable"


class RunningRefusal(BaseModel):
    kind: Literal["running"] = "running"
    message: str


class InterruptedRefusal(BaseModel):
    kind: Literal["interrupted"] = "interrupted"
    message: str


class WorkflowUnavailableRefusal(BaseModel):
    kind: Literal["workflow_unavailable"] = "workflow_unavailable"
    message: str


class MainHasRevisionRefusal(BaseModel):
    kind: Literal["main_has_revision"] = "main_has_revision"
    message: str
    revision: int


Refusal = Annotated[
    RunningRefusal | InterruptedRefusal | WorkflowUnavailableRefusal | MainHasRevisionRefusal,
    Field(discriminator="kind"),
]


class Refused(BaseModel):
    kind: Literal["refused"] = "refused"
    refusals: list[Refusal]


Offer = Annotated[Acceptable | Refused, Field(discriminator="kind")]


class AcceptanceWarning(BaseModel):
    """What the operator should know before choosing this result. A warning never changes the offer."""

    kind: Literal["check_failed", "check_unverified", "image_unavailable"]
    message: str
    check: str | None  # the engine's name for the check, as recorded
    slot_id: str | None


class AcceptanceEvidence(BaseModel):
    run_config_version: str
    evaluation_version: str
    workflow: WorkflowGraph | None
    checks: dict[str, CheckSummary]
    slots: list[ResultSlot]
    warnings: list[AcceptanceWarning]
    review_token: str


class AcceptanceReview(BaseModel):
    attempt_id: str
    source: RevisionSource
    offer: Offer
    evidence: AcceptanceEvidence | None


@dataclass(frozen=True)
class _Snapshot:
    """What accepting would publish: the evidence, its digest and the Main tip it was computed against."""

    attempt: Attempt
    view: ResultView
    evidence: Evidence
    digest: str
    tip: str
    missing_images: list[str]

    @property
    def token(self) -> str:
        return f"{self.digest}:{self.tip}"


def _where(view: ResultView, slot_id: str | None) -> str:
    if slot_id is None:
        return "All outputs"
    index = next((slot.index for slot in view.slots if slot.slot_id == slot_id), None)
    return f"Output {index}" if index is not None else slot_id


def _warnings(snapshot: _Snapshot) -> list[AcceptanceWarning]:
    """The checks the engine recorded as failed or unverified, then the images already gone. Words only; the
    engine's statuses are repeated and nothing is judged here."""
    view = snapshot.view
    found = [
        AcceptanceWarning(
            kind="check_failed" if check.status == "failed" else "check_unverified",
            message=f"{check.name} {'failed' if check.status == 'failed' else 'could not be verified'} "
            f"for {_where(view, slot.slot_id)}." + (f" {check.reason}" if check.reason else ""),
            check=check.name,
            slot_id=slot.slot_id,
        )
        for slot in view.slots
        for check in slot.checks
        if check.status in ("failed", "unverified")
    ]
    found.extend(
        AcceptanceWarning(
            kind="image_unavailable",
            message=f"The retained image of {_where(view, slot_id)} is no longer available.",
            check=None,
            slot_id=slot_id,
        )
        for slot_id in snapshot.missing_images
    )
    return found


def _published_target(target: dict[str, bytes]) -> dict[str, bytes]:
    """The launched definition as Main holds it: the manifest less the output location, which named temporary
    execution storage. Every other file is byte for byte."""
    try:
        manifest = json.loads(target[_TARGET_MANIFEST])
        manifest["platform_config"].pop(_OUTPUT_ROOT, None)
        return {**target, _TARGET_MANIFEST: (json.dumps(manifest, indent=2) + "\n").encode()}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise StudioError(ErrorKind.RUN_CONFIG_MISSING, _TARGET_UNAVAILABLE) from None


def _main_has_revision(number: int) -> MainHasRevisionRefusal:
    return MainHasRevisionRefusal(
        revision=number, message=f"Main already has revision {number}, so this result cannot be accepted."
    )


class AcceptanceService:
    """The review of a result and the one command that moves Main."""

    def __init__(self, main: MainStore, proposal: ProposalStore) -> None:
        self._main = main
        self._proposal = proposal
        self._attempts = AttemptStore(main.project / ".git")

    async def review(self, attempt_id: str) -> AcceptanceReview:
        """What accepting the result would publish and whether it may be accepted. Changes nothing."""
        attempt = await self._attempt(attempt_id)
        snapshot = await self._snapshot(attempt)
        revisions = await self._revisions()
        workflow = await self._workflow(attempt) if snapshot is not None else None
        refusals = self._refusals(attempt, snapshot, workflow, revisions[-1].record.number if revisions else None)
        offer: Acceptable | Refused = Refused(refusals=refusals) if refusals else Acceptable()
        evidence = None
        if snapshot is not None:
            evidence = AcceptanceEvidence(
                run_config_version=attempt.run_config_version,
                evaluation_version=snapshot.view.evaluation_version,
                workflow=workflow,
                checks=snapshot.view.checks,
                slots=snapshot.view.slots,
                warnings=_warnings(snapshot),
                review_token=snapshot.token,
            )
        return AcceptanceReview(
            attempt_id=attempt.attempt_id,
            source=RevisionSource(
                attempt_id=attempt.attempt_id,
                link=f"/results/{attempt.attempt_id}",
                conversation_position=attempt.conversation_position,
            ),
            offer=offer,
            evidence=evidence,
        )

    async def accept(self, attempt_id: str, token: str) -> RevisionView:
        """Publish the reviewed result as the next revision, or return the revision it already has."""
        attempt = await self._attempt(attempt_id)
        async with self._main.writer:
            revisions = await self._revisions()
            for revision in revisions:
                if revision.record.source_attempt == attempt.attempt_id:
                    return await self._read(str(revision.record.number))
            snapshot = await self._snapshot(attempt)
            latest = revisions[-1].record.number if revisions else None
            workflow = await self._workflow(attempt) if snapshot is not None else None
            refusals = self._refusals(attempt, snapshot, workflow, latest)
            if refusals or snapshot is None:
                logger.warning("acceptance refused attempt=%s kinds=%s", attempt_id, [r.kind for r in refusals])
                raise StudioError(ErrorKind.ACCEPTANCE_REFUSED, " ".join(r.message for r in refusals))
            reviewed_digest, _, reviewed_tip = token.partition(":")
            if reviewed_tip != snapshot.tip:
                raise StudioError(ErrorKind.MAIN_CHANGED, _MAIN_CHANGED)
            if reviewed_digest != snapshot.digest:
                raise StudioError(
                    ErrorKind.ACCEPTANCE_SOURCE_CHANGED,
                    "The result has changed since it was reviewed. Review it again.",
                )
            number = (latest or 0) + 1
            await asyncio.to_thread(self._publish, snapshot, number, await self._blobs(attempt))
            logger.info("main advanced revision=%d attempt=%s", number, attempt_id)
            self._main.announce(MainChanged(revision_count=number, latest_revision=number))
            return await self._read(str(number))

    def _refusals(
        self, attempt: Attempt, snapshot: _Snapshot | None, workflow: WorkflowGraph | None, latest: int | None
    ) -> list[Refusal]:
        """What stops the operator's choice. Quality warnings and an unavailable image are not among them."""
        refusals: list[Refusal] = []
        if attempt.state is AttemptState.RUNNING or snapshot is None and attempt.state is not AttemptState.INTERRUPTED:
            return [RunningRefusal(message="This result is still running, so it cannot be accepted yet.")]
        if attempt.state is AttemptState.INTERRUPTED:
            refusals.append(
                InterruptedRefusal(
                    message="This run was interrupted before the engine reported an end, so it cannot be accepted."
                )
            )
        elif snapshot is not None and workflow is None:
            refusals.append(
                WorkflowUnavailableRefusal(
                    message="The approved workflow of this result can no longer be read, "
                    "so it cannot be applied to Main."
                )
            )
        if latest is not None:
            refusals.append(_main_has_revision(latest))
        return refusals

    async def _attempt(self, attempt_id: str) -> Attempt:
        found = await asyncio.to_thread(self._attempts.read, attempt_id)
        if found is None:
            raise StudioError(ErrorKind.ATTEMPT_NOT_FOUND, "There is no attempt with that identifier.")
        return found

    async def _revisions(self) -> list[Revision]:
        try:
            return await asyncio.to_thread(self._main.revisions)
        except MainUnreadable:
            raise StudioError(ErrorKind.MAIN_UNREADABLE, UNREADABLE_MESSAGE) from None

    async def _read(self, number: str) -> RevisionView:
        return await asyncio.to_thread(read_revision, self._main, self._attempts, number)

    async def _workflow(self, attempt: Attempt) -> WorkflowGraph | None:
        """The approved version's workflow, None when it cannot be read. The engine's run files play no part."""
        stored = await self._proposal.workflow_bytes(attempt.run_config_version)
        if stored is None:
            return None
        try:
            return workflow_graph(json.loads(stored))
        except ValueError:
            return None

    async def _blobs(self, attempt: Attempt) -> tuple[bytes, bytes, dict[str, bytes]]:
        """The approved version's workflow and run config, byte for byte, and the target its launch ran."""
        workflow = await self._proposal.workflow_bytes(attempt.run_config_version)
        run_config = await asyncio.to_thread(self._proposal.blob, attempt.run_config_version, RUN_CONFIG_FILE)
        if workflow is None or run_config is None:
            raise StudioError(ErrorKind.RUN_CONFIG_MISSING, "The run config of this version can no longer be read.")
        target = await asyncio.to_thread(self._attempts.read_launched, attempt.attempt_id)
        if not target or _TARGET_MANIFEST not in target:
            raise StudioError(ErrorKind.RUN_CONFIG_MISSING, _TARGET_UNAVAILABLE)
        return workflow, run_config, _published_target(target)

    async def _snapshot(self, attempt: Attempt) -> _Snapshot | None:
        """The evidence a retained result would publish, None while it has no retained result."""
        result = attempt.result
        if result is None:
            return None
        images = await asyncio.to_thread(self._images, attempt)
        try:
            tip = await asyncio.to_thread(self._main.tip)
        except MainUnreadable:
            raise StudioError(ErrorKind.MAIN_UNREADABLE, UNREADABLE_MESSAGE) from None
        view = result_view(attempt, set(images))
        evidence = Evidence(
            format=1,
            evaluation_version=result.evaluation_version,
            checks=view.checks,
            outputs=[
                EvidenceOutput(
                    **output.model_dump(exclude={"identity", "sha256"}),
                    image=EvidenceImage(
                        attempt_id=attempt.attempt_id,
                        slot_id=output.slot_id,
                        sha256=hashlib.sha256(images[output.slot_id]).hexdigest(),
                    )
                    if output.slot_id in images
                    else None,
                )
                for output in result.outputs
            ],
            aggregates=result.aggregates,
        )
        missing = [
            output.slot_id
            for output in result.outputs
            if output.status in _PRESENT_WITH_IMAGE and output.slot_id not in images
        ]
        digest = hashlib.sha256(evidence.model_dump_json().encode()).hexdigest()
        return _Snapshot(attempt, view, evidence, digest, tip, missing)

    def _images(self, attempt: Attempt) -> dict[str, bytes]:
        """The retained image bytes of every present slot that has one now."""
        found: dict[str, bytes] = {}
        if attempt.result is None:
            return found
        for output in attempt.result.outputs:
            if output.status in _PRESENT_WITH_IMAGE:
                content = self._attempts.read_image(attempt.attempt_id, output.slot_id)
                if content is not None:
                    found[output.slot_id] = content
        return found

    # Publishing: Git plumbing only, on a worker thread under the Main writer.

    def _publish(self, snapshot: _Snapshot, number: int, blobs: tuple[bytes, bytes, dict[str, bytes]]) -> None:
        attempt, tip = snapshot.attempt, snapshot.tip
        record = RevisionRecord(
            format=1,
            number=number,
            run_config_version=attempt.run_config_version,
            evaluation_version=snapshot.evidence.evaluation_version,
            source_attempt=attempt.attempt_id,
            conversation_position=attempt.conversation_position,
        )
        files = {
            **blobs[2],
            WORKFLOW_FILE: blobs[0],
            RUN_CONFIG_FILE: blobs[1],
            REVISION_RECORD: record.model_dump_json().encode(),
            EVIDENCE_RECORD: snapshot.evidence.model_dump_json().encode(),
        }
        target = {path: content for path, content in blobs[2].items() if files[path] is content}
        self._refuse_committed_loss(tip, target)
        tree = self._tree_with(self._git("rev-parse", f"{tip}^{{tree}}", step="tree").stdout.decode().strip(), files)
        commit = self._git(
            "commit-tree",
            tree,
            "-p",
            tip,
            "-m",
            f"Main revision {number}: result {attempt.attempt_id}",
            step="commit",
        ).stdout.decode().strip()
        self._advance(tip, commit, set(files))

    def _refuse_committed_loss(self, tip: str, target: dict[str, bytes]) -> None:
        """Refuse when publishing would replace something the operator committed on Main: a file at a target path
        with other content, a file where the target needs a folder, or a folder where it needs a file. A file
        already identical is no loss. Nothing is written before this passes."""
        listed = self._git("ls-tree", "-r", "-t", "-z", tip, step="tree").stdout
        held: dict[str, tuple[bytes, bytes]] = {}
        for entry in listed.split(b"\0"):
            if entry:
                meta, _, name = entry.partition(b"\t")
                mode, kind, _sha = meta.split()
                held[name.decode()] = (mode, kind)
        blocked: set[str] = set()
        for path, content in target.items():
            parts = path.split("/")
            for depth in range(1, len(parts)):
                folder = "/".join(parts[:depth])
                if folder in held and held[folder][1] != b"tree":
                    blocked.add(folder)
            if path in held:
                mode, kind = held[path]
                if kind == b"tree":
                    blocked.add(path)
                    continue
                sha = self._git("hash-object", "--no-filters", "--stdin", stdin=content, step="blob").stdout
                if mode != b"100644" or kind != b"blob" or sha.decode().strip() != self._sha_at(tip, path):
                    blocked.add(path)
        if blocked:
            logger.warning("acceptance refused: a committed file would be replaced")
            raise StudioError(
                ErrorKind.WORKING_TREE_CONFLICT,
                f"Main was not changed, because {', '.join(sorted(blocked))} is already committed on Main "
                "and would be replaced. Commit it elsewhere or move it, then accept the result again.",
            )

    def _sha_at(self, tip: str, path: str) -> str:
        return self._git("rev-parse", f"{tip}:{path}", step="tree").stdout.decode().strip()

    def _tree_with(self, base: str | None, files: dict[str, bytes]) -> str:
        """`base`'s tree with each file written at its path, nested folders included. What is not named stays."""
        entries: dict[str, bytes] = {}
        if base is not None:
            listed = self._git("ls-tree", "-z", base, step="tree").stdout
            for entry in listed.split(b"\0"):
                if entry:
                    meta, _, name = entry.partition(b"\t")
                    entries[name.decode()] = meta
        folders: dict[str, dict[str, bytes]] = {}
        for path, content in files.items():
            head, separator, rest = path.partition("/")
            if separator:
                folders.setdefault(head, {})[rest] = content
                continue
            stored = self._git("hash-object", "-w", "--no-filters", "--stdin", stdin=content, step="blob")
            entries[head] = f"100644 blob {stored.stdout.decode().strip()}".encode()
        for head, inner in folders.items():
            existing = entries.get(head, b"").split()
            below = existing[2].decode() if len(existing) == 3 and existing[1] == b"tree" else None
            entries[head] = f"040000 tree {self._tree_with(below, inner)}".encode()
        listing = b"".join(meta + b"\t" + name.encode() + b"\0" for name, meta in entries.items())
        return self._git("mktree", "-z", stdin=listing, step="tree").stdout.decode().strip()

    def _advance(self, tip: str, commit: str, published: set[str]) -> None:
        checked_out = self._run("symbolic-ref", "-q", "HEAD")
        if checked_out.returncode == 0 and checked_out.stdout.decode().strip() == MAIN_REF:
            dry = self._run("read-tree", "-m", "-u", "-n", tip, commit)
            if dry.returncode != 0:
                raise self._refused_checkout(dry, published)
            self._move_ref(tip, commit)
            if self._run("read-tree", "-m", "-u", tip, commit).returncode != 0:
                self._run("update-ref", MAIN_REF, tip, commit)
                logger.error("main write failed step=working-tree")
                raise StudioError(ErrorKind.MAIN_WRITE_FAILED, _WRITE_FAILED)
        else:
            self._move_ref(tip, commit)

    def _move_ref(self, tip: str, commit: str) -> None:
        if self._run("update-ref", MAIN_REF, commit, tip).returncode == 0:
            return
        current = self._run("rev-parse", "--verify", "--quiet", MAIN_REF)
        if current.returncode == 0 and current.stdout.decode().strip() != tip:
            raise StudioError(ErrorKind.MAIN_CHANGED, _MAIN_CHANGED)
        logger.error("main write failed step=ref")
        raise StudioError(ErrorKind.MAIN_WRITE_FAILED, _WRITE_FAILED)

    @staticmethod
    def _refused_checkout(dry: subprocess.CompletedProcess[bytes], published: set[str]) -> StudioError:
        text = dry.stderr.decode(errors="replace")
        if "would be overwritten" not in text and "not uptodate" not in text:
            logger.error("main write failed step=working-tree-check")
            return StudioError(ErrorKind.MAIN_WRITE_FAILED, _WRITE_FAILED)
        names = sorted({name for name in _QUOTED.findall(text) if name in published})
        files = ", ".join(names) if names else "a file"
        logger.warning("acceptance refused: a working file would be overwritten")
        return StudioError(
            ErrorKind.WORKING_TREE_CONFLICT,
            f"Main was not changed, because {files} in the working tree would be overwritten. "
            "Commit or move it, then accept the result again.",
        )

    def _run(self, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
        try:
            return run_git(Path(self._main.project), *args, stdin=stdin, check=False)
        except OSError:
            logger.error("main write failed: Git could not be run")
            raise StudioError(ErrorKind.MAIN_WRITE_FAILED, _WRITE_FAILED) from None

    def _git(self, *args: str, stdin: bytes | None = None, step: str) -> subprocess.CompletedProcess[bytes]:
        result = self._run(*args, stdin=stdin)
        if result.returncode != 0:
            logger.error("main write failed step=%s", step)
            raise StudioError(ErrorKind.MAIN_WRITE_FAILED, _WRITE_FAILED)
        return result
