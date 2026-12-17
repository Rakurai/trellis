"""The Studio Agent's operations over the open project's stores: the one place the agent reads or writes anything.

An instance serves one reply. It runs each call to completion even if the caller is cancelled, so a stopped reply
ends with one whole version and its note, and it refuses every call once the reply has ended.
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from pydantic import ValidationError

from trellis_studio.agent import workflow_repair
from trellis_studio.agent.arguments import (
    DraftArguments,
    InstalledResourcesArguments,
    ReadArguments,
    ReadResultArguments,
    ReadWorkflowTextArguments,
    describe_problems,
)
from trellis_studio.agent.evidence import UNREADABLE, EvidenceReader
from trellis_studio.agent.installed_resources import (
    ResourceSource,
    models_section,
    node_types_section,
    version_of,
)
from trellis_studio.agent.operations import (
    DRAFT_RUN_CONFIG,
    LIST_FORKS,
    LIST_INSTALLED_RESOURCES,
    LIST_MAIN_REVISIONS,
    LIST_REFERENCES,
    READ_IMAGE,
    READ_MAIN_REVISION,
    READ_PROPOSAL_VERSION,
    READ_RESULT,
    READ_WORKFLOW_TEXT,
    OperationResult,
    Refusal,
)
from trellis_studio.agent.projections import BindingListing, ReferenceListing
from trellis_studio.agent.workflow_summary import summarize
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.proposal import BindingRequest, ProposalStore, Revising, SaveRequest, StaleBasis
from trellis_studio.references import ReferenceStore

logger = logging.getLogger("trellis_studio")

_FAILED = (
    "Trellis could not complete this operation because of an internal error. Read the proposal again to see "
    "whether anything changed before you continue."
)
_NO_ATTEMPT = "There is no attempt with that identifier. Ask the operator which result they mean."
_BAD_KIND = (
    'The arguments are not valid. Pass exactly one field, kind, as "node_types", "models" or null for both. '
    "Correct them and call again."
)
_ENDED = "This reply has ended, so the operation did nothing."
_NO_WORKFLOW = "That version has no stored workflow to read. Read the newest version with a null version_id."
_PAST_THE_END = "The offset is past the end of the text. Ask again with the next_offset an earlier page returned."
PAGE_CHARACTERS = 50_000
"""The most characters one page of workflow text holds. The next page is one call away."""


@dataclass(frozen=True)
class DraftSavedOutcome:
    version_id: str
    created: bool


@dataclass(frozen=True)
class DraftRefusedOutcome:
    message: str


DraftOutcome = DraftSavedOutcome | DraftRefusedOutcome
DraftRecorder = Callable[[DraftOutcome], Awaitable[None]]
"""Records a draft's outcome in the thread. It has returned before the operation does."""


class ReplyOperations(Protocol):
    """One reply's operations and how the thread ends them."""

    async def list_references(self) -> OperationResult: ...

    async def read_proposal_version(self, arguments: object) -> OperationResult: ...

    async def draft_run_config(self, arguments: object) -> OperationResult: ...

    async def read_result(self, arguments: object) -> OperationResult: ...

    async def list_main_revisions(self) -> OperationResult: ...

    async def list_forks(self) -> OperationResult: ...

    async def list_installed_resources(self, arguments: object) -> OperationResult: ...

    async def read_workflow_text(self, arguments: object) -> OperationResult: ...

    async def read_main_revision(self, arguments: object) -> OperationResult: ...

    async def read_image(self, arguments: object) -> OperationResult: ...

    def end(self) -> None:
        """Refuse every call from now on."""

    async def close(self) -> None:
        """End the operations, then wait for every call under way to settle."""


def refused(reason: Refusal, message: str) -> OperationResult:
    return OperationResult(refused=True, content={"kind": "refused", "reason": reason.value, "message": message})


class NoOperations:
    """For a thread composed without a project's stores: every call is refused."""

    async def list_references(self) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def read_proposal_version(self, arguments: object) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def draft_run_config(self, arguments: object) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def read_result(self, arguments: object) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def list_main_revisions(self) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def list_forks(self) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def list_installed_resources(self, arguments: object) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def read_workflow_text(self, arguments: object) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def read_main_revision(self, arguments: object) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    async def read_image(self, arguments: object) -> OperationResult:
        return refused(Refusal.UNAVAILABLE, _ENDED)

    def end(self) -> None:
        return None

    async def close(self) -> None:
        return None


@dataclass(frozen=True)
class _Done:
    result: OperationResult
    summary: str
    """Outcome and counts for the log. Never arguments, results or text from either."""


def _unreadable(what: str, error: Exception) -> _Done:
    """A record the operation needs cannot be read: fixed words, and the class of the failure only in the log."""
    logger.warning("Agent operation could not read %s: %s", what, type(error).__name__)
    message = f"Trellis could not read {what} just now, so it cannot say what it holds. Tell the operator and go on."
    return _Done(refused(Refusal.UNAVAILABLE, message), "refused (unavailable)")


def _short(version_id: str) -> str:
    return version_id[:7]


def _changed(newest: str | None) -> str:
    if newest is None:
        return "No version exists yet, so based_on must be null. Nothing was saved."
    return (
        f"The newest version is {_short(newest)} (id {newest}), and this draft was not based on it. Nothing was "
        "saved. Read the newest version with read_proposal_version, then draft again with based_on set to its id."
    )


class StudioOperations:
    def __init__(
        self,
        references: ReferenceStore,
        proposal: ProposalStore,
        record: DraftRecorder,
        evidence: EvidenceReader,
        resources: ResourceSource,
    ) -> None:
        self._references = references
        self._proposal = proposal
        self._record = record
        self._evidence = evidence
        self._resources = resources
        self._ended = False
        self._running: set[asyncio.Task[OperationResult]] = set()

    def end(self) -> None:
        self._ended = True

    async def close(self) -> None:
        self.end()
        if self._running:
            await asyncio.wait(set(self._running))

    async def list_references(self) -> OperationResult:
        return await self._run(LIST_REFERENCES, self._list)

    async def read_proposal_version(self, arguments: object) -> OperationResult:
        return await self._run(READ_PROPOSAL_VERSION, lambda: self._read(arguments))

    async def draft_run_config(self, arguments: object) -> OperationResult:
        return await self._run(DRAFT_RUN_CONFIG, lambda: self._draft(arguments))

    async def read_result(self, arguments: object) -> OperationResult:
        return await self._run(READ_RESULT, lambda: self._result(arguments))

    async def list_main_revisions(self) -> OperationResult:
        return await self._run(LIST_MAIN_REVISIONS, self._main_revisions)

    async def list_forks(self) -> OperationResult:
        return await self._run(LIST_FORKS, self._forks)

    async def list_installed_resources(self, arguments: object) -> OperationResult:
        return await self._run(LIST_INSTALLED_RESOURCES, lambda: self._installed(arguments))

    async def read_workflow_text(self, arguments: object) -> OperationResult:
        return await self._run(READ_WORKFLOW_TEXT, lambda: self._workflow_text(arguments))

    async def read_main_revision(self, arguments: object) -> OperationResult:
        return await self._run(READ_MAIN_REVISION, self._no_project)

    async def read_image(self, arguments: object) -> OperationResult:
        return await self._run(READ_IMAGE, self._no_project)

    async def _no_project(self) -> _Done:
        """TEMPORARY: the storage-backed read of Main revisions and images arrives with the next change."""
        return _Done(refused(Refusal.UNAVAILABLE, _ENDED), "refused (unavailable)")

    async def _run(self, name: str, body: Callable[[], Awaitable[_Done]]) -> OperationResult:
        if self._ended:
            logger.info("Agent operation %s: refused (reply ended)", name)
            return refused(Refusal.UNAVAILABLE, _ENDED)
        task = asyncio.create_task(self._execute(name, body))
        self._running.add(task)
        task.add_done_callback(self._running.discard)
        return await asyncio.shield(task)

    async def _execute(self, name: str, body: Callable[[], Awaitable[_Done]]) -> OperationResult:
        started = time.monotonic()
        try:
            done = await body()
        except Exception as error:
            logger.error(
                "Agent operation %s failed unexpectedly: %s after %.3fs",
                name,
                type(error).__name__,
                time.monotonic() - started,
            )
            if name == DRAFT_RUN_CONFIG:
                await self._record_quietly(DraftRefusedOutcome(_FAILED))
            return refused(Refusal.UNAVAILABLE, _FAILED)
        logger.info("Agent operation %s: %s after %.3fs", name, done.summary, time.monotonic() - started)
        return done.result

    async def _record_quietly(self, outcome: DraftOutcome) -> None:
        try:
            await self._record(outcome)
        except Exception as error:
            logger.error("Agent draft outcome could not be recorded: %s", type(error).__name__)

    async def _list(self) -> _Done:
        attached = await self._references.attached()
        listing = [ReferenceListing.of(reference).model_dump(mode="json") for reference in attached]
        content: dict[str, object] = {"references": listing}
        return _Done(OperationResult(refused=False, content=content), f"{len(attached)} references")

    async def _result(self, arguments: object) -> _Done:
        try:
            attempt_id = ReadResultArguments.model_validate(arguments).attempt_id
        except ValidationError as error:
            return _Done(refused(Refusal.INVALID_INPUT, describe_problems(error)), "refused (invalid_input)")
        try:
            reading = await self._evidence.result(attempt_id)
        except UNREADABLE as error:
            return _unreadable("the attempt record", error)
        if reading is None:
            return _Done(refused(Refusal.NOT_FOUND, _NO_ATTEMPT), "refused (not_found)")
        content: dict[str, object] = reading.model_dump(mode="json")
        return _Done(OperationResult(refused=False, content=content), f"read ({reading.state.value})")

    async def _main_revisions(self) -> _Done:
        try:
            revisions = await self._evidence.main_revisions()
        except UNREADABLE as error:
            return _unreadable("Main", error)
        content: dict[str, object] = {"revisions": [revision.model_dump(mode="json") for revision in revisions]}
        return _Done(OperationResult(refused=False, content=content), f"{len(revisions)} revisions")

    async def _forks(self) -> _Done:
        try:
            forks = await self._evidence.forks()
        except UNREADABLE as error:
            return _unreadable("the forks", error)
        content: dict[str, object] = {"forks": [fork.model_dump(mode="json") for fork in forks]}
        return _Done(OperationResult(refused=False, content=content), f"{len(forks)} forks")

    async def _installed(self, arguments: object) -> _Done:
        try:
            kind = InstalledResourcesArguments.model_validate(arguments).kind
        except ValidationError:
            return _Done(refused(Refusal.INVALID_INPUT, _BAD_KIND), "refused (invalid_input)")
        content: dict[str, object] = {
            "kind": "installed_resources",
            "comfyui_version": version_of(await self._resources.reported_version()),
        }
        counts: list[str] = []
        if kind in (None, "node_types"):
            nodes = node_types_section(await self._resources.node_type_keys())
            content["node_types"] = nodes.content
            counts.append(f"node types {nodes.content['state']} {nodes.listed}")
        if kind in (None, "models"):
            models = models_section(await self._resources.model_files())
            content["models"] = models.content
            counts.append(f"models {models.content['state']} {models.listed}")
        return _Done(OperationResult(refused=False, content=content), "read (" + ", ".join(counts) + ")")

    async def _workflow_text(self, arguments: object) -> _Done:
        try:
            wanted = ReadWorkflowTextArguments.model_validate(arguments)
        except ValidationError as error:
            return _Done(refused(Refusal.INVALID_INPUT, describe_problems(error)), "refused (invalid_input)")
        version_id = wanted.version_id if wanted.version_id is not None else await self._proposal.newest()
        if version_id is None:
            return _Done(OperationResult(refused=False, content={"kind": "none"}), "no version")
        try:
            text = await self._proposal.stored_workflow_text(version_id)
        except StudioError as error:
            if error.kind is not ErrorKind.PROPOSAL_VERSION_NOT_FOUND:
                raise
            message = "There is no proposal version with that id. Read the newest with a null version_id."
            return _Done(refused(Refusal.NOT_FOUND, message), "refused (not_found)")
        if text is None:
            return _Done(refused(Refusal.NOT_FOUND, _NO_WORKFLOW), "refused (not_found)")
        offset = wanted.offset or 0
        if offset > len(text):
            return _Done(refused(Refusal.INVALID_INPUT, _PAST_THE_END), "refused (invalid_input)")
        end = min(offset + PAGE_CHARACTERS, len(text))
        content: dict[str, object] = {
            "kind": "workflow_text",
            "version_id": version_id,
            "text": text[offset:end],
            "offset": offset,
            "next_offset": end if end < len(text) else None,
            "total_characters": len(text),
        }
        counts = f"{end - offset} of {len(text)} characters"
        return _Done(OperationResult(refused=False, content=content), f"read ({counts})")

    async def _read(self, arguments: object) -> _Done:
        try:
            wanted = ReadArguments.model_validate(arguments).version_id
        except ValidationError as error:
            return _Done(refused(Refusal.INVALID_INPUT, describe_problems(error)), "refused (invalid_input)")
        version_id = wanted if wanted is not None else await self._proposal.newest()
        if version_id is None:
            return _Done(OperationResult(refused=False, content={"kind": "none"}), "no version")
        try:
            version = await self._proposal.version(version_id)
        except StudioError as error:
            if error.kind is not ErrorKind.PROPOSAL_VERSION_NOT_FOUND:
                raise
            message = "There is no proposal version with that id. Read the newest with a null version_id."
            return _Done(refused(Refusal.NOT_FOUND, message), "refused (not_found)")
        text = await self._proposal.workflow_text(version_id) if version.graph is not None else None
        workflow = summarize(version.graph, _parsed(text), len(text)) if version.graph is not None and text else None
        run_config = version.run_config.model_dump(mode="json") if version.run_config is not None else None
        if run_config is not None and version.run_config is not None:
            run_config["bindings"] = [
                BindingListing.of(binding).model_dump(mode="json") for binding in version.run_config.bindings
            ]
        content: dict[str, object] = {
            "kind": "version",
            "id": version.id,
            "source": version.source,
            "readiness": version.readiness.model_dump(mode="json"),
            "run_config": run_config,
            "workflow": workflow,
        }
        nodes = len(version.graph.nodes) if version.graph is not None else 0
        return _Done(OperationResult(refused=False, content=content), f"read ({nodes} nodes)")

    async def _draft(self, arguments: object) -> _Done:
        try:
            draft = DraftArguments.model_validate(arguments)
        except ValidationError as error:
            return await self._refuse_draft(Refusal.INVALID_INPUT, describe_problems(error))
        newest = await self._proposal.newest()
        if draft.based_on != newest:
            return await self._refuse_draft(Refusal.PROPOSAL_CHANGED, _changed(newest))
        text: str | None = None
        if draft.workflow is not None:
            document, reason = workflow_repair.checked(draft.workflow)
            if document is None:
                return await self._refuse_draft(Refusal.WORKFLOW_INVALID, reason)
            text = await self._kept_text(newest, document) or workflow_repair.stored_text(document)
        elif newest is None:
            return await self._refuse_draft(
                Refusal.PROPOSAL_INVALID, "The first draft must include the workflow. Nothing was saved."
            )
        request = SaveRequest(
            workflow=text,
            bindings=[BindingRequest(reference_id=item.reference_id, slot=item.slot) for item in draft.bindings],
            checks=draft.checks,
            seeds=draft.seeds,
            output_count=draft.output_count,
            constraints=draft.constraints,
        )
        try:
            saved = await self._proposal.save(request, "agent", Revising(draft.based_on))
        except StaleBasis as stale:
            return await self._refuse_draft(Refusal.PROPOSAL_CHANGED, _changed(stale.newest))
        except StudioError as error:
            if error.kind is ErrorKind.WORKFLOW_INVALID:
                return await self._refuse_draft(Refusal.WORKFLOW_INVALID, error.message)
            if error.kind is ErrorKind.PROPOSAL_INVALID:
                return await self._refuse_draft(Refusal.PROPOSAL_INVALID, error.message)
            raise
        await self._record(DraftSavedOutcome(saved.version.id, saved.created))
        content: dict[str, object] = {
            "kind": "saved",
            "created": saved.created,
            "version_id": saved.version.id,
            "readiness": saved.version.readiness.model_dump(mode="json"),
        }
        outcome = "saved" if saved.created else "unchanged"
        counts = f"{len(draft.bindings)} bindings, {len(draft.checks)} checks"
        return _Done(OperationResult(refused=False, content=content), f"{outcome} ({counts})")

    async def _kept_text(self, newest: str | None, document: dict[str, object]) -> str | None:
        """The revised version's own text when the drafted workflow says the same, so nothing changes by formatting."""
        if newest is None:
            return None
        stored = await self._proposal.workflow_text(newest)
        return stored if stored is not None and _parsed(stored) == document else None

    async def _refuse_draft(self, reason: Refusal, message: str) -> _Done:
        await self._record(DraftRefusedOutcome(message))
        return _Done(refused(reason, message), f"refused ({reason.value})")


def _parsed(text: str | None) -> object:
    try:
        return json.loads(text) if text is not None else None
    except ValueError:
        return None
