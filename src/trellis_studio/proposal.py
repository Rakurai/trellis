"""Versions of the baseline proposal, kept as commits on a dedicated ref of the project repository.

A version never changes, so its commit id is its identity. Git plumbing writes each version without touching the
working tree, the index or the checked-out branch.
"""

import asyncio
import hashlib
import json
import logging
import re
import subprocess
import time
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from trellis_studio.completeness import (
    NodeTypeAvailability,
    Problem,
    WorkflowFound,
    WorkflowNotFound,
    WorkflowRead,
    assess,
    image_slot_names,
    is_ui_workflow,
)
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import run_git
from trellis_studio.node_types import NodeTypeSource
from trellis_studio.references import ReferenceStore
from trellis_studio.run_config import (
    BaselineOnly,
    Budget,
    Check,
    Evaluation,
    ReferenceBinding,
    RunConfig,
    WorkflowRef,
)

logger = logging.getLogger("trellis_studio")

PROPOSAL_REF = "refs/trellis/proposal/integration"
PROPOSAL_REF_PREFIX = "refs/trellis/proposal/"
RUN_CONFIG_FILE = "run-config.json"
WORKFLOW_FILE = "workflows/baseline.json"
_ID = re.compile(r"[0-9a-f]{40}")
AGENT_AUTHOR = ("Trellis Studio Agent", "studio-agent@localhost")
"""The author of a version the Studio Agent drafted. The committer stays the fixed Trellis identity."""

Source = Literal["operator", "agent"]
"""Who made a version: the operator's own save or the Studio Agent's draft. One closed vocabulary."""
_NOT_A_UI_WORKFLOW = (
    "The workflow is not a ComfyUI UI-format workflow. Export it from ComfyUI with Save (not Save (API Format)) "
    "and choose that file."
)


@dataclass(frozen=True)
class Revising:
    """A save that revises one version and must find it still the newest. None means no version exists yet."""

    based_on: str | None


class StaleBasis(Exception):
    """A save revised a version that is no longer the newest. Nothing was saved."""

    def __init__(self, newest: str | None) -> None:
        super().__init__("The version this save revised is not the newest.")
        self.newest = newest


class CommitUnusable(Exception):
    """A commit a new line would start at is unreadable or holds no readable run config. Nothing was written."""


class BindingRequest(BaseModel):
    reference_id: str
    slot: str


class SaveRequest(BaseModel):
    """The whole editable state. A `workflow` of None keeps the current version's workflow."""

    workflow: str | None
    bindings: list[BindingRequest]
    checks: list[Check]
    seeds: list[int]
    output_count: int | None
    constraints: list[str]


class Ready(BaseModel):
    kind: Literal["ready"] = "ready"


class Incomplete(BaseModel):
    kind: Literal["incomplete"] = "incomplete"
    problems: list[Problem]


class Unreadable(BaseModel):
    kind: Literal["unreadable"] = "unreadable"
    message: str


Readiness = Annotated[Ready | Incomplete | Unreadable, Field(discriminator="kind")]


class GraphNode(BaseModel):
    id: str
    type: str
    title: str | None


class GraphLink(BaseModel):
    from_node: str
    to_node: str
    type: str


class WorkflowGraph(BaseModel):
    nodes: list[GraphNode]
    links: list[GraphLink]
    image_slots: list[str]


class VersionSummary(BaseModel):
    id: str
    saved_at: AwareDatetime
    source: Source
    readiness: Readiness


class VersionView(BaseModel):
    id: str
    saved_at: AwareDatetime
    source: Source
    readiness: Readiness
    run_config: RunConfig | None
    graph: WorkflowGraph | None


class SaveResult(BaseModel):
    created: bool
    version: VersionView


class VersionList(BaseModel):
    versions: list[VersionSummary]


def _unreadable(message: str) -> StudioError:
    return StudioError(ErrorKind.PROPOSAL_UNREADABLE, message)


def _invalid(message: str) -> StudioError:
    return StudioError(ErrorKind.PROPOSAL_INVALID, message)


def _evaluation_version(checks: list[Check]) -> str:
    """The same checks keep one identifier and a different set gets another."""
    canonical = json.dumps([check.model_dump(mode="json") for check in checks], sort_keys=True, separators=(",", ":"))
    return "checks-" + hashlib.sha256(canonical.encode()).hexdigest()[:16]


def _serialize(config: RunConfig) -> bytes:
    return (config.model_dump_json(indent=2) + "\n").encode()


@dataclass(frozen=True)
class _Environment:
    """What every version is assessed against, read once per request."""

    node_types: NodeTypeAvailability
    reference_ids: frozenset[str]


@dataclass(frozen=True)
class _VersionSources:
    """The completeness rule's sources for one stored version: its own workflow, never the working tree."""

    store: "ProposalStore"
    commit: str
    environment: _Environment

    async def read_workflow(self, path: str) -> WorkflowRead:
        stored = await asyncio.to_thread(self.store.blob, self.commit, path)
        if stored is None:
            return WorkflowNotFound()
        try:
            return WorkflowFound(json.loads(stored))
        except ValueError:
            return WorkflowNotFound()

    async def installed_node_types(self) -> NodeTypeAvailability:
        return self.environment.node_types

    async def reference_ids(self) -> Collection[str]:
        return self.environment.reference_ids


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def workflow_graph(document: object) -> WorkflowGraph | None:
    if not isinstance(document, dict) or not is_ui_workflow(document):
        return None
    nodes = [node for node in document["nodes"] if isinstance(node, dict)]
    links = [link for link in document["links"] if isinstance(link, list) and len(link) >= 6]
    return WorkflowGraph(
        nodes=[GraphNode(id=str(node.get("id")), type=_text(node.get("type")) or "", title=_text(node.get("title")))
               for node in nodes],
        links=[GraphLink(from_node=str(link[1]), to_node=str(link[3]), type=str(link[5])) for link in links],
        image_slots=list(dict.fromkeys(image_slot_names(document))),
    )


class ProposalStore:
    """The proposal versions of one line of one open project. Saves are serialized and move the ref only from what
    they read. `ref` is the line: Integration's by default, or a fork's own."""

    def __init__(
        self, project: Path, references: ReferenceStore, node_types: NodeTypeSource, ref: str = PROPOSAL_REF
    ) -> None:
        self._ref = ref
        self._project = project
        self._references = references
        self._node_types = node_types
        self._saving = asyncio.Lock()
        self._announced: set[asyncio.Queue[str]] = set()

    @contextmanager
    def announcements(self) -> Iterator[asyncio.Queue[str]]:
        """The identifier of each version created while the caller holds this, in order. Released on every exit."""
        queue: asyncio.Queue[str] = asyncio.Queue()
        self._announced.add(queue)
        try:
            yield queue
        finally:
            self._announced.discard(queue)

    async def save(
        self, request: SaveRequest, source: Source = "operator", revising: Revising | None = None
    ) -> SaveResult:
        """Store the request as the next version, or return the current one when nothing changed.

        With `revising`, the save is refused with `StaleBasis` unless that version is still the newest.
        """
        started = time.monotonic()
        logger.info("Proposal save started")
        try:
            async with self._saving:
                known = {reference.id: reference.purpose for reference in await self._references.attached()}
                created, commit = await asyncio.to_thread(self._save, request, known, source, revising)
            if created:
                for queue in self._announced:
                    queue.put_nowait(commit)
            version = await self.version(commit)
        except StaleBasis:
            logger.warning("Proposal save refused (stale basis) after %.3fs", time.monotonic() - started)
            raise
        except StudioError as error:
            logger.warning("Proposal save failed (%s) after %.3fs", error.kind.value, time.monotonic() - started)
            raise
        except Exception:
            logger.exception("Proposal save failed (unexpected) after %.3fs", time.monotonic() - started)
            raise
        logger.info(
            "Proposal save completed: version %s (%s) after %.3fs",
            version.id,
            "created" if created else "unchanged",
            time.monotonic() - started,
        )
        return SaveResult(created=created, version=version)

    async def versions(self) -> list[VersionSummary]:
        """Every version, newest first, each assessed on its own stored files."""
        log = await asyncio.to_thread(self._log)
        environment = await self._environment()
        summaries: list[VersionSummary] = []
        for version_id, saved_at, source in log:
            config = await asyncio.to_thread(self._read_config, version_id)
            readiness = await self._readiness(version_id, config, environment)
            summaries.append(VersionSummary(id=version_id, saved_at=saved_at, source=source, readiness=readiness))
        return summaries

    async def create_line_at(self, commit: str) -> None:
        """Point this line's ref at an existing commit, replacing whatever an interrupted request left there.

        Refused with `CommitUnusable` when the commit is unreadable or holds no readable run config. Moves no other
        ref and touches neither the working tree, the index nor the checked-out branch.
        """
        async with self._saving:
            await asyncio.to_thread(self._create_line_at, commit)

    async def only_on_a_fork_line(self, version_id: str) -> bool:
        """Whether the version is reachable from a fork's line and not from the Integration line."""
        return await asyncio.to_thread(self._only_on_a_fork_line, version_id)

    async def newest(self) -> str | None:
        """The newest version's identifier, or None while no version exists."""
        return await asyncio.to_thread(self._head)

    async def workflow_text(self, version_id: str) -> str | None:
        """The version's stored workflow text, exactly as saved, or None when it has none."""
        stored = await asyncio.to_thread(self.blob, version_id, WORKFLOW_FILE)
        return stored.decode(errors="replace") if stored is not None else None

    async def stored_workflow_text(self, version_id: str) -> str | None:
        """The stored text of a version in the proposal line, or `proposal_version_not_found` for any other name."""
        await asyncio.to_thread(self._stamp, version_id)
        return await self.workflow_text(version_id)

    async def workflow_bytes(self, version_id: str) -> bytes | None:
        """The version's workflow exactly as stored, or None when it has none. Never the decoded text."""
        config = await asyncio.to_thread(self._read_config, version_id)
        path = config.workflow.path if config is not None else WORKFLOW_FILE
        return await asyncio.to_thread(self.blob, version_id, path)

    async def run_config(self, version_id: str) -> RunConfig:
        """The run config stored at the version. It consults neither ComfyUI nor the ref's head.

        Raises `run_config_missing` when the commit holds none and `run_config_invalid` when it cannot be read.
        """
        stored = await asyncio.to_thread(self.blob, version_id, RUN_CONFIG_FILE)
        if stored is None:
            raise StudioError(ErrorKind.RUN_CONFIG_MISSING, "The run config of this version can no longer be read.")
        try:
            return RunConfig.model_validate_json(stored)
        except ValidationError as error:
            raise StudioError(
                ErrorKind.RUN_CONFIG_INVALID,
                f"The run config of this version is not readable ({error.error_count()} "
                f"problem{'s' if error.error_count() != 1 else ''}). Save the proposal again.",
            ) from error

    async def version(self, version_id: str) -> VersionView:
        """The version with this identifier, or `proposal_version_not_found` when it is not in the proposal line."""
        saved_at, source = await asyncio.to_thread(self._stamp, version_id)
        config = await asyncio.to_thread(self._read_config, version_id)
        readiness = await self._readiness(version_id, config, await self._environment())
        graph = await asyncio.to_thread(self._graph, version_id, config)
        return VersionView(
            id=version_id, saved_at=saved_at, source=source, readiness=readiness, run_config=config, graph=graph
        )

    async def _environment(self) -> _Environment:
        node_types = await self._node_types.installed_node_types()
        references = await self._references.attached()
        return _Environment(node_types, frozenset(reference.id for reference in references))

    async def _readiness(self, commit: str, config: RunConfig | None, environment: _Environment) -> Readiness:
        if config is None:
            return Unreadable(message="This version's saved run config cannot be read, so it cannot be shown as ready.")
        completeness = await assess(config, _VersionSources(self, commit, environment))
        return Incomplete(problems=completeness.problems) if completeness.problems else Ready()

    def _graph(self, commit: str, config: RunConfig | None) -> WorkflowGraph | None:
        stored = self.blob(commit, config.workflow.path) if config is not None else None
        if stored is None:
            return None
        try:
            return workflow_graph(json.loads(stored))
        except ValueError:
            return None

    def _git(
        self, *args: str, stdin: bytes | None = None, author: tuple[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        try:
            return run_git(self._project, *args, stdin=stdin, check=False, author=author)
        except OSError as error:
            raise _unreadable("The project's Git repository could not be run.") from error

    def _git_ok(self, *args: str, stdin: bytes | None = None, author: tuple[str, str] | None = None) -> bytes:
        result = self._git(*args, stdin=stdin, author=author)
        if result.returncode != 0:
            logger.error("Git %s failed with status %d", args[0], result.returncode)
            raise _unreadable("The project's Git repository could not be read or written for the proposal versions.")
        return result.stdout

    def _head(self) -> str | None:
        """The newest version's commit id, or None when no version exists yet."""
        result = self._git("rev-parse", "--verify", "--quiet", f"{self._ref}^{{commit}}")
        if result.returncode == 1:
            return None
        if result.returncode != 0:
            logger.error("Git rev-parse failed with status %d", result.returncode)
            raise _unreadable("The project's Git repository could not be read for the proposal versions.")
        return result.stdout.decode().strip()

    def _create_line_at(self, commit: str) -> None:
        if not _ID.fullmatch(commit) or self._read_config(commit) is None:
            raise CommitUnusable
        self._git_ok("update-ref", self._ref, commit)

    def _is_ancestor(self, commit: str, ref: str) -> bool:
        """Whether `ref` exists and reaches `commit`."""
        if self._git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode != 0:
            return False
        result = self._git("merge-base", "--is-ancestor", commit, ref)
        if result.returncode not in (0, 1):
            logger.error("Git merge-base failed with status %d", result.returncode)
            raise _unreadable("The project's Git repository could not be read for the proposal versions.")
        return result.returncode == 0

    def _only_on_a_fork_line(self, version_id: str) -> bool:
        if not _ID.fullmatch(version_id) or self._git("cat-file", "-e", f"{version_id}^{{commit}}").returncode != 0:
            return False
        if self._is_ancestor(version_id, PROPOSAL_REF):
            return False
        names = self._git_ok("for-each-ref", "--format=%(refname)", PROPOSAL_REF_PREFIX).decode().splitlines()
        return any(self._is_ancestor(version_id, name) for name in names if name != PROPOSAL_REF)

    def _log(self) -> list[tuple[str, datetime, Source]]:
        head = self._head()
        if head is None:
            return []
        lines = self._git_ok("log", "--format=%H %cI %ae", head).decode().splitlines()
        entries = [line.split(" ") for line in lines]
        return [
            (version_id, datetime.fromisoformat(saved_at), "agent" if email == AGENT_AUTHOR[1] else "operator")
            for version_id, saved_at, email in entries
        ]

    def blob(self, commit: str, path: str) -> bytes | None:
        result = self._git("show", f"{commit}:{path}")
        return result.stdout if result.returncode == 0 else None

    def _read_config(self, commit: str) -> RunConfig | None:
        stored = self.blob(commit, RUN_CONFIG_FILE)
        if stored is None:
            return None
        try:
            return RunConfig.model_validate_json(stored)
        except ValidationError:
            return None

    def _stamp(self, version_id: str) -> tuple[datetime, Source]:
        entries = {entry[0]: entry[1:] for entry in self._log()} if _ID.fullmatch(version_id) else {}
        if version_id not in entries:
            raise StudioError(
                ErrorKind.PROPOSAL_VERSION_NOT_FOUND, "There is no proposal version with that identity in this project."
            )
        return entries[version_id]

    def _save(
        self, request: SaveRequest, known: dict[str, str], source: Source, revising: Revising | None
    ) -> tuple[bool, str]:
        head = self._head()
        if revising is not None and revising.based_on != head:
            raise StaleBasis(head)
        current = self._read_config(head) if head is not None else None
        workflow = self._workflow_text(request, head)
        slots = [binding.slot for binding in request.bindings]
        if len(set(slots)) != len(slots):
            raise _invalid("A workflow image input can have only one reference. Remove the duplicate binding.")
        if any(binding.reference_id not in known for binding in request.bindings):
            raise _invalid("A bound reference is not attached to this project. Attach it, or choose another.")
        config = RunConfig(
            workflow=WorkflowRef(path=WORKFLOW_FILE),
            bindings=[
                ReferenceBinding(
                    reference_id=binding.reference_id, purpose=known[binding.reference_id], slot=binding.slot
                )
                for binding in request.bindings
            ],
            intended_change=BaselineOnly(),
            evaluation=Evaluation(version=_evaluation_version(request.checks), checks=request.checks),
            budget=Budget(seeds=request.seeds, output_count=request.output_count),
            constraints=request.constraints,
        )
        if head is not None and current == config and self.blob(head, WORKFLOW_FILE) == workflow.encode():
            return False, head
        return True, self._commit(head, config, workflow, source)

    def _workflow_text(self, request: SaveRequest, head: str | None) -> str:
        if request.workflow is not None:
            try:
                document: object = json.loads(request.workflow)
            except ValueError:
                document = None
            if not is_ui_workflow(document):
                raise StudioError(ErrorKind.WORKFLOW_INVALID, _NOT_A_UI_WORKFLOW)
            return request.workflow
        if head is None:
            raise _invalid("Choose a workflow file for the first version.")
        stored = self.blob(head, WORKFLOW_FILE)
        if stored is None or self._read_config(head) is None:
            raise _invalid("The current version cannot be read, so its workflow cannot be kept. Choose a workflow.")
        return stored.decode()

    def _blob_id(self, content: bytes) -> str:
        return self._git_ok("hash-object", "-w", "--no-filters", "--stdin", stdin=content).decode().strip()

    def _tree(self, entries: str) -> str:
        return self._git_ok("mktree", stdin=entries.encode()).decode().strip()

    def _commit(self, parent: str | None, config: RunConfig, workflow: str, source: Source) -> str:
        """Write the version's objects and move the ref only if it still holds `parent`."""
        config_blob = self._blob_id(_serialize(config))
        workflows = self._tree(f"100644 blob {self._blob_id(workflow.encode())}\tbaseline.json\n")
        tree = self._tree(f"100644 blob {config_blob}\t{RUN_CONFIG_FILE}\n040000 tree {workflows}\tworkflows\n")
        parents = ["-p", parent] if parent is not None else []
        author = AGENT_AUTHOR if source == "agent" else None
        written = self._git_ok("commit-tree", tree, *parents, "-m", "Save proposal version", author=author)
        commit = written.decode().strip()
        moved = self._git("update-ref", self._ref, commit, parent or "")
        if moved.returncode != 0:
            raise _invalid("The proposal changed while it was being saved. Save again.")
        return commit
