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
from datetime import datetime
from pathlib import Path

from pydantic import AwareDatetime, BaseModel, ValidationError

from trellis_studio.completeness import is_ui_workflow
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.project_store import run_git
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
RUN_CONFIG_FILE = "run-config.json"
WORKFLOW_FILE = "workflows/baseline.json"
_ID = re.compile(r"[0-9a-f]{40}")
_NOT_A_UI_WORKFLOW = (
    "The workflow is not a ComfyUI UI-format workflow. Export it from ComfyUI with Save (not Save (API Format)) "
    "and choose that file."
)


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


class VersionSummary(BaseModel):
    id: str
    saved_at: AwareDatetime


class VersionView(BaseModel):
    id: str
    saved_at: AwareDatetime
    run_config: RunConfig | None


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


class ProposalStore:
    """The proposal versions of one open project. Saves are serialized and move the ref only from what they read."""

    def __init__(self, project: Path, references: ReferenceStore) -> None:
        self._project = project
        self._references = references
        self._saving = asyncio.Lock()

    async def save(self, request: SaveRequest) -> SaveResult:
        """Store the request as the next version, or return the current one when nothing changed."""
        started = time.monotonic()
        logger.info("Proposal save started")
        try:
            async with self._saving:
                known = {reference.id: reference.purpose for reference in await self._references.attached()}
                result = await asyncio.to_thread(self._save, request, known)
        except StudioError as error:
            logger.warning(
                "Proposal save failed (%s) after %.3fs", error.kind.value, time.monotonic() - started
            )
            raise
        except Exception:
            logger.exception("Proposal save failed (unexpected) after %.3fs", time.monotonic() - started)
            raise
        logger.info(
            "Proposal save completed: version %s (%s) after %.3fs",
            result.version.id,
            "created" if result.created else "unchanged",
            time.monotonic() - started,
        )
        return result

    async def versions(self) -> list[VersionSummary]:
        """Every version, newest first."""
        return await asyncio.to_thread(self._summaries)

    async def version(self, version_id: str) -> VersionView:
        """The version with this identifier, or `proposal_version_not_found` when it is not in the proposal line."""
        return await asyncio.to_thread(self._view, version_id)

    def _git(self, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
        try:
            return run_git(self._project, *args, stdin=stdin, check=False)
        except OSError as error:
            raise _unreadable("The project's Git repository could not be run.") from error

    def _git_ok(self, *args: str, stdin: bytes | None = None) -> bytes:
        result = self._git(*args, stdin=stdin)
        if result.returncode != 0:
            logger.error("Git %s failed with status %d", args[0], result.returncode)
            raise _unreadable("The project's Git repository could not be read or written for the proposal versions.")
        return result.stdout

    def _head(self) -> str | None:
        """The newest version's commit id, or None when no version exists yet."""
        result = self._git("rev-parse", "--verify", "--quiet", f"{PROPOSAL_REF}^{{commit}}")
        if result.returncode == 1:
            return None
        if result.returncode != 0:
            logger.error("Git rev-parse failed with status %d", result.returncode)
            raise _unreadable("The project's Git repository could not be read for the proposal versions.")
        return result.stdout.decode().strip()

    def _log(self) -> list[tuple[str, datetime]]:
        head = self._head()
        if head is None:
            return []
        lines = self._git_ok("log", "--format=%H %cI", head).decode().splitlines()
        return [(line.split(" ")[0], datetime.fromisoformat(line.split(" ")[1])) for line in lines]

    def _summaries(self) -> list[VersionSummary]:
        return [VersionSummary(id=version_id, saved_at=saved_at) for version_id, saved_at in self._log()]

    def _blob(self, commit: str, path: str) -> bytes | None:
        result = self._git("show", f"{commit}:{path}")
        return result.stdout if result.returncode == 0 else None

    def _read_config(self, commit: str) -> RunConfig | None:
        stored = self._blob(commit, RUN_CONFIG_FILE)
        if stored is None:
            return None
        try:
            return RunConfig.model_validate_json(stored)
        except ValidationError:
            return None

    def _view(self, version_id: str) -> VersionView:
        entries = dict(self._log()) if _ID.fullmatch(version_id) else {}
        if version_id not in entries:
            raise StudioError(
                ErrorKind.PROPOSAL_VERSION_NOT_FOUND, "There is no proposal version with that identity in this project."
            )
        return VersionView(id=version_id, saved_at=entries[version_id], run_config=self._read_config(version_id))

    def _save(self, request: SaveRequest, known: dict[str, str]) -> SaveResult:
        head = self._head()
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
        if head is not None and current == config and self._blob(head, WORKFLOW_FILE) == workflow.encode():
            return SaveResult(created=False, version=self._view(head))
        commit = self._commit(head, config, workflow)
        return SaveResult(created=True, version=self._view(commit))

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
        stored = self._blob(head, WORKFLOW_FILE)
        if stored is None or self._read_config(head) is None:
            raise _invalid("The current version cannot be read, so its workflow cannot be kept. Choose a workflow.")
        return stored.decode()

    def _blob_id(self, content: bytes) -> str:
        return self._git_ok("hash-object", "-w", "--no-filters", "--stdin", stdin=content).decode().strip()

    def _tree(self, entries: str) -> str:
        return self._git_ok("mktree", stdin=entries.encode()).decode().strip()

    def _commit(self, parent: str | None, config: RunConfig, workflow: str) -> str:
        """Write the version's objects and move the ref only if it still holds `parent`."""
        config_blob = self._blob_id(_serialize(config))
        workflows = self._tree(f"100644 blob {self._blob_id(workflow.encode())}\tbaseline.json\n")
        tree = self._tree(f"100644 blob {config_blob}\t{RUN_CONFIG_FILE}\n040000 tree {workflows}\tworkflows\n")
        parents = ["-p", parent] if parent is not None else []
        commit = self._git_ok("commit-tree", tree, *parents, "-m", "Save proposal version").decode().strip()
        moved = self._git("update-ref", PROPOSAL_REF, commit, parent or "")
        if moved.returncode != 0:
            raise _invalid("The proposal changed while it was being saved. Save again.")
        return commit
