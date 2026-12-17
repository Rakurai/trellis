"""The studio application."""

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, Query, Request, UploadFile
from fastapi import Path as PathParam
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from trellis_studio.agent.evidence import EvidenceReader
from trellis_studio.agent.installed_resources import ResourceSource
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.approval import ApprovalService, AttemptView
from trellis_studio.attempt_store import AttemptStore
from trellis_studio.comfyui import ComfyUIInspector, address_from_environment
from trellis_studio.engine_adapter import EngineAdapter, EngineCommands
from trellis_studio.errors import ErrorBody, ErrorKind, ErrorResponse, StudioError
from trellis_studio.fork import REQUEST_ID_PATTERN, ForkList, ForkService, ForkView
from trellis_studio.last_project import read_last_project, write_last_project
from trellis_studio.loopback import LoopbackOnlyMiddleware
from trellis_studio.main_acceptance import AcceptanceRequest, AcceptanceReview, AcceptanceService
from trellis_studio.main_revision import RevisionView, read_revision
from trellis_studio.main_store import MainChanged, MainStore
from trellis_studio.node_types import NodeTypeSource
from trellis_studio.project_store import (
    FORK_LOCATION,
    HeldProject,
    ProjectView,
    create_project,
    current_location,
    open_project,
    read_run_baseline,
    read_run_baseline_image,
    read_run_baseline_output,
    read_run_comparison,
    read_run_experiment,
    read_run_experiment_image,
    read_run_experiment_output,
    read_runs,
    record_location,
    state_directory,
)
from trellis_studio.proposal import ProposalStore, SaveRequest, SaveResult, VersionList, VersionView
from trellis_studio.references import MAX_BYTES, AssignableRole, ReferenceStore, ReferenceView
from trellis_studio.retained_download import DownloadListing
from trellis_studio.run_config_view import RunConfigView
from trellis_studio.run_history import BaselineView, ComparisonView, ExperimentView, RunList
from trellis_studio.thread import (
    INTEGRATION_TITLE,
    THREAD_ID,
    ForkThreadView,
    MessageAccepted,
    StopAccepted,
    Thread,
    ThreadView,
)
from trellis_studio.trusted import HANDLE_PATTERN, TrustedListing, TrustedOutcome, TrustedStore

logger = logging.getLogger("trellis_studio")

BUILT_WEB_APP = Path(__file__).resolve().parents[2] / "web" / "dist"

_STATUS = {
    ErrorKind.DIRECTORY_NOT_EMPTY: 409,
    ErrorKind.PROJECT_ALREADY_OPEN: 409,
    ErrorKind.NO_PROJECT_OPEN: 409,
    ErrorKind.PROJECT_READ_ONLY: 409,
    ErrorKind.INVALID_DIRECTORY: 422,
    ErrorKind.DIRECTORY_MISSING: 404,
    ErrorKind.DIRECTORY_UNREADABLE: 422,
    ErrorKind.NOT_A_TRELLIS_PROJECT: 422,
    ErrorKind.PROJECT_MARKER_INVALID: 422,
    ErrorKind.PROJECT_OPEN_ELSEWHERE: 409,
    ErrorKind.PROJECT_CREATION_FAILED: 500,
    ErrorKind.LOCATION_NOT_FOUND: 404,
    ErrorKind.RUN_CONFIG_MISSING: 404,
    ErrorKind.RUN_CONFIG_INVALID: 422,
    ErrorKind.RUN_CONFIG_INCOMPLETE: 422,
    ErrorKind.REAL_RENDER_NOT_CONFIRMED: 422,
    ErrorKind.OUTPUT_CAPACITY_EXCEEDED: 422,
    ErrorKind.VERSION_NOT_CURRENT: 409,
    ErrorKind.FORK_IS_IDLE: 409,
    ErrorKind.BRANCH_HAS_ACTIVE_ATTEMPT: 409,
    ErrorKind.ATTEMPT_NOT_FOUND: 404,
    ErrorKind.ATTEMPT_NOT_FAILED: 409,
    ErrorKind.ENGINE_UNAVAILABLE: 502,
    ErrorKind.COMFYUI_UNREACHABLE: 502,
    ErrorKind.ENGINE_REPORT_MALFORMED: 502,
    ErrorKind.OUTPUT_NOT_FOUND: 404,
    ErrorKind.OUTPUT_CHANGED: 409,
    ErrorKind.OUTPUT_NOT_DOWNLOADABLE: 422,
    ErrorKind.REFERENCE_INVALID: 422,
    ErrorKind.REFERENCE_TOO_LARGE: 413,
    ErrorKind.REFERENCE_NOT_FOUND: 404,
    ErrorKind.REFERENCE_UNREADABLE: 500,
    ErrorKind.REPLY_IN_PROGRESS: 409,
    ErrorKind.REPLY_NOT_FOUND: 404,
    ErrorKind.REPLY_NOT_ACTIVE: 409,
    ErrorKind.THREAD_UNREADABLE: 500,
    ErrorKind.WORKFLOW_INVALID: 422,
    ErrorKind.PROPOSAL_INVALID: 422,
    ErrorKind.PROPOSAL_VERSION_NOT_FOUND: 404,
    ErrorKind.PROPOSAL_UNREADABLE: 500,
    ErrorKind.FORK_SOURCE_RUNNING: 409,
    ErrorKind.FORK_RUN_CONFIG_UNREADABLE: 422,
    ErrorKind.FORK_SOURCE_LOG_UNREADABLE: 500,
    ErrorKind.FORK_WRITE_FAILED: 500,
    ErrorKind.FORK_REQUEST_CONFLICT: 409,
    ErrorKind.FORK_NOT_FOUND: 404,
    ErrorKind.FORK_DAMAGED: 500,
    ErrorKind.FORK_TITLE_INVALID: 422,
    ErrorKind.REVISION_NOT_FOUND: 404,
    ErrorKind.MAIN_UNREADABLE: 500,
    ErrorKind.ACCEPTANCE_REFUSED: 409,
    ErrorKind.ACCEPTANCE_SOURCE_CHANGED: 409,
    ErrorKind.MAIN_CHANGED: 409,
    ErrorKind.WORKING_TREE_CONFLICT: 409,
    ErrorKind.MAIN_WRITE_FAILED: 500,
    ErrorKind.TRUSTED_ENTRY_INVALID: 422,
    ErrorKind.TRUSTED_STORE_UNAVAILABLE: 503,
    ErrorKind.TRUSTED_ENTRY_FAILED: 500,
    ErrorKind.TRUSTED_VALUE_DETECTED: 422,
    ErrorKind.TRUSTED_HANDLE_NOT_FOUND: 404,
    ErrorKind.RUN_NOT_FOUND: 404,
    ErrorKind.EXPERIMENT_NOT_FOUND: 404,
    ErrorKind.BASELINE_NOT_FOUND: 404,
    ErrorKind.BASE_NOT_FOUND: 404,
}

TRUSTED_PATH = "/api/project/trusted"
_ROLE_PATH = re.compile(r"/api/project/references/[^/]+/role")

DEFAULT_ENGINE_COMMANDS = EngineCommands(import_command=("comfy-opt",), evaluate_command=("clo",))


class StudioView(BaseModel):
    project: ProjectView | None
    location: str | None
    open_failure: ErrorBody | None
    suggested_directory: str


class LocationRequest(BaseModel):
    location: str


class LocationView(BaseModel):
    location: str


class CreateProjectRequest(BaseModel):
    directory: str


class OpenProjectRequest(BaseModel):
    directory: str


class ApprovalRequest(BaseModel):
    version: str
    confirmed_real_render: bool = False


class RunAgainRequest(BaseModel):
    confirmed_real_render: bool = False


class ReferenceList(BaseModel):
    references: list[ReferenceView]


class ReferenceRoleRequest(BaseModel):
    role: AssignableRole


def _not_blank(text: str) -> str:
    if not text.strip():
        raise ValueError("The message is blank.")
    return text


class TrustedValueRequest(BaseModel):
    """The value arrives only in this body and is held as a secret, so no repr or log line carries it."""

    model_config = ConfigDict(extra="forbid")

    value: Annotated[SecretStr, Field(min_length=1)]


class SendRequest(BaseModel):
    text: Annotated[str, AfterValidator(_not_blank)]


class ForkRequest(BaseModel):
    """`request_id` is chosen by the client when the operator acts, so a retry of one action repeats it."""

    request_id: Annotated[str, Field(pattern=REQUEST_ID_PATTERN)]
    attempt_id: str


class TitleRequest(BaseModel):
    """The title as typed. The fork service trims and checks it, so a refusal is the studio's own error body."""

    title: str


class ForkEvent(BaseModel):
    """A fork became visible. It carries only the fork's identifier; the client reads the fork itself."""

    fork_id: str


class ReadyEvent(BaseModel):
    threads: dict[str, int]


class ThreadChangedEvent(BaseModel):
    thread: str
    revision: int


class ProposalChangedEvent(BaseModel):
    """A new proposal version exists. It carries the newest version's identifier and no content."""

    newest: str


class MainChangedEvent(BaseModel):
    """Main advanced. It carries the revision count and the newest revision's number and no content."""

    revision_count: int
    latest_revision: int


def _declared_failures(*kinds: ErrorKind) -> dict[int | str, dict[str, object]]:
    return {status: {"model": ErrorResponse} for status in sorted({_STATUS[kind] for kind in kinds})}


def _declared_message_failures(*kinds: ErrorKind) -> dict[int | str, dict[str, object]]:
    """The failures of a message route. Its 422 is either a refusal of the message's content or, for a blank message,
    the framework's validation error, so the document names both bodies."""
    responses = _declared_failures(*kinds)
    responses[422] = {
        "description": "Unprocessable Content",
        "content": {
            "application/json": {
                "schema": {
                    "anyOf": [
                        {"$ref": "#/components/schemas/ErrorResponse"},
                        {"$ref": "#/components/schemas/HTTPValidationError"},
                    ]
                }
            }
        },
    }
    return responses


def _read_only() -> StudioError:
    return StudioError(
        ErrorKind.PROJECT_READ_ONLY,
        "This project is read-only: it was opened for browsing, so Studio actions such as messages, references, "
        "trusted values, drafts, branching, approval and runs are unavailable. Browse its recorded runs, or open a "
        "Trellis project to use them.",
    )


def create_app(
    web_root: Path = BUILT_WEB_APP,
    project_path: Path | None = None,
    agent: AgentRuntime | None = None,
    node_types: NodeTypeSource | None = None,
    resources: ResourceSource | None = None,
    engine_commands: EngineCommands | None = None,
) -> FastAPI:
    """`agent` is the Studio Agent runtime wired by the caller; None means no runtime is available.

    `node_types` is where proposal readiness learns which node types are installed; None composes the
    `ComfyUIInspector` at the address in the environment, read once here.

    `resources` is where the agent reads what ComfyUI has installed; None composes the `ComfyUIInspector` at the
    same address.

    `engine_commands` import and launch the render engine; None composes `comfy-opt` and `clo`.
    """
    comfyui_address = address_from_environment()
    node_source = node_types if node_types is not None else ComfyUIInspector(comfyui_address)
    resource_source = resources if resources is not None else ComfyUIInspector(comfyui_address)
    suggested_directory = str(Path.home() / "trellis-projects" / "my-project")
    home = Path.home()
    held: HeldProject | None = None
    references: ReferenceStore | None = None
    proposal: ProposalStore | None = None
    thread: Thread | None = None
    open_failure: ErrorBody | None = None
    opening = asyncio.Lock()
    approvals: ApprovalService | None = None
    forks: ForkService | None = None
    main: MainStore | None = None
    acceptances: AcceptanceService | None = None
    trusted: TrustedStore | None = None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        nonlocal open_failure
        startup_directory = str(project_path) if project_path else read_last_project(home)
        if startup_directory is not None:
            try:
                await hold("Open", startup_directory, open_project)
            except StudioError as error:
                open_failure = ErrorBody(kind=error.kind, message=error.message)
        try:
            yield
        finally:
            if thread is not None:
                await thread.close()
            if forks is not None:
                await forks.close()
            if held is not None:
                held.release()

    app = FastAPI(title="Trellis Studio", lifespan=lifespan)
    app.add_middleware(LoopbackOnlyMiddleware)

    async def hold(operation: str, directory: str, acquire: Callable[[str], Awaitable[HeldProject]]) -> ProjectView:
        """Take a project for this studio, logging the operation once at its start, failure or completion."""
        nonlocal held, references, proposal, main, thread, forks, trusted, open_failure
        started = time.monotonic()
        logger.info("%s project started: %s", operation, directory)
        try:
            async with opening:
                if held is not None:
                    raise StudioError(ErrorKind.PROJECT_ALREADY_OPEN, "A project is already open.")
                held = await acquire(directory)
                state = state_directory(Path(held.view.path))
                references = ReferenceStore(state / "references")
                proposal = ProposalStore(Path(held.view.path), references, node_source)
                main = MainStore(Path(held.view.path))
                attempts = AttemptStore(Path(held.view.path) / ".git")
                evidence = EvidenceReader(attempts, main, proposal, open_forks)
                store = trusted = TrustedStore(state)
                thread = Thread(
                    state / "threads" / THREAD_ID,
                    state / "agent",
                    agent,
                    lambda record: StudioOperations(references, proposal, record, store, evidence, resource_source),
                    trusted=store,
                )
                forks = ForkService(
                    Path(held.view.path),
                    attempts,
                    references,
                    node_source,
                    store,
                    evidence,
                    resource_source,
                    agent,
                )
        except StudioError as error:
            elapsed = time.monotonic() - started
            logger.warning("%s project failed: %s (%s) after %.3fs", operation, directory, error.kind.value, elapsed)
            raise
        except Exception:
            elapsed = time.monotonic() - started
            logger.exception("%s project failed: %s (unexpected) after %.3fs", operation, directory, elapsed)
            raise
        open_failure = None
        await asyncio.to_thread(write_last_project, home, held.view.path)
        logger.info("%s project completed: %s after %.3fs", operation, held.view.path, time.monotonic() - started)
        return held.view.model_copy(update={"main": await asyncio.to_thread(main.summary)})

    def refuse_read_only() -> None:
        """The guard of every route that changes a project, its state under `.git`, a trusted value or an agent
        conversation. It runs before the route looks at any identifier, and before any writer, lock, state directory
        or store write."""
        if held is not None and held.view.read_only:
            raise _read_only()

    def approval_service() -> ApprovalService:
        """The service behind the approval, attempt and run-config routes. It reconciles a recorded attempt with the
        engine's report and writes what it finds, so a read-only project never gets one."""
        nonlocal approvals
        if held is not None and held.view.read_only:
            raise _read_only()
        if held is None or proposal is None or references is None or thread is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        if approvals is None:
            adapter = EngineAdapter(engine_commands or DEFAULT_ENGINE_COMMANDS, comfyui_address)
            approvals = ApprovalService(held, adapter, proposal, references, thread)
        return approvals

    @app.exception_handler(StudioError)
    def studio_error(_: Request, error: StudioError) -> JSONResponse:
        body = ErrorResponse(error=ErrorBody(kind=error.kind, message=error.message))
        return JSONResponse(body.model_dump(mode="json"), status_code=_STATUS[error.kind])

    @app.exception_handler(RequestValidationError)
    async def scrub_trusted_validation(request: Request, error: RequestValidationError) -> Response:
        """Validation detail echoes the submitted input, so the trusted routes answer with fixed words only."""
        names_role = any(item["loc"][-1:] == ("role",) for item in error.errors())
        if request.url.path == "/api/project/references" and names_role:
            refusal = ErrorResponse(
                error=ErrorBody(
                    kind=ErrorKind.REFERENCE_INVALID,
                    message="Choose what this reference is for: subject, structure, pose, palette, style, texture "
                    "or other.",
                )
            )
            return JSONResponse(refusal.model_dump(mode="json"), status_code=_STATUS[ErrorKind.REFERENCE_INVALID])
        if request.method == "PUT" and _ROLE_PATH.fullmatch(request.url.path):
            refusal = ErrorResponse(
                error=ErrorBody(
                    kind=ErrorKind.REFERENCE_INVALID,
                    message="Choose a role for this reference: subject, structure, pose, palette, style, texture "
                    "or other.",
                )
            )
            return JSONResponse(refusal.model_dump(mode="json"), status_code=_STATUS[ErrorKind.REFERENCE_INVALID])
        if not request.url.path.startswith(TRUSTED_PATH):
            return await request_validation_exception_handler(request, error)
        refusal = ErrorResponse(
            error=ErrorBody(
                kind=ErrorKind.TRUSTED_ENTRY_INVALID,
                message="The handle or value is not valid. A handle is 1 to 64 letters, digits, underscores or "
                "hyphens, and the value is sent as non-empty text in the request body.",
            )
        )
        return JSONResponse(refusal.model_dump(mode="json"), status_code=_STATUS[ErrorKind.TRUSTED_ENTRY_INVALID])

    @app.get("/api/studio")
    def studio() -> StudioView:
        return StudioView(
            project=held.view.model_copy(update={"main": main.summary()}) if held and main else None,
            location=current_location(held) if held else None,
            open_failure=open_failure,
            suggested_directory=suggested_directory,
        )

    @app.post(
        "/api/projects",
        status_code=201,
        responses=_declared_failures(
            ErrorKind.DIRECTORY_NOT_EMPTY,
            ErrorKind.INVALID_DIRECTORY,
            ErrorKind.PROJECT_CREATION_FAILED,
        ),
    )
    async def create(request: CreateProjectRequest) -> ProjectView:
        return await hold("Create", request.directory, create_project)

    @app.post(
        "/api/projects/open",
        responses=_declared_failures(
            ErrorKind.DIRECTORY_MISSING,
            ErrorKind.DIRECTORY_UNREADABLE,
            ErrorKind.NOT_A_TRELLIS_PROJECT,
            ErrorKind.PROJECT_MARKER_INVALID,
            ErrorKind.INVALID_DIRECTORY,
            ErrorKind.PROJECT_OPEN_ELSEWHERE,
            ErrorKind.PROJECT_ALREADY_OPEN,
        ),
    )
    async def open_existing(request: OpenProjectRequest) -> ProjectView:
        return await hold("Open", request.directory, open_project)

    def open_thread() -> Thread:
        if thread is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return thread

    @app.get(
        "/api/project/conversations/integration",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.THREAD_UNREADABLE),
    )
    async def integration_conversation() -> ThreadView:
        thread_for_view = open_thread()
        if held is not None and held.view.read_only:
            # No Studio conversation exists on a read-only project, and loading one would repair its log.
            return ThreadView(id=THREAD_ID, title=INTEGRATION_TITLE, revision=0, entries=[])
        return await thread_for_view.view()

    @app.post(
        "/api/project/conversations/integration/messages",
        status_code=202,
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_message_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.REPLY_IN_PROGRESS,
            ErrorKind.THREAD_UNREADABLE,
            ErrorKind.TRUSTED_VALUE_DETECTED,
            ErrorKind.TRUSTED_STORE_UNAVAILABLE,
        ),
    )
    async def send_message(request: SendRequest) -> MessageAccepted:
        return await open_thread().send(request.text)

    @app.post(
        "/api/project/conversations/integration/replies/{reply_id}/stop",
        status_code=202,
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.REPLY_NOT_FOUND,
            ErrorKind.REPLY_NOT_ACTIVE,
            ErrorKind.THREAD_UNREADABLE,
        ),
    )
    async def stop_reply(reply_id: str) -> StopAccepted:
        return await open_thread().stop(reply_id)

    def open_proposal() -> ProposalStore:
        if proposal is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return proposal

    def open_forks() -> ForkService:
        if forks is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return forks

    def open_main() -> MainStore:
        if main is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return main

    @app.get(
        "/api/project/events",
        response_class=EventSourceResponse,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN),
    )
    async def events(
        watched: Annotated[Thread, Depends(open_thread)],
        versions: Annotated[ProposalStore, Depends(open_proposal)],
        made: Annotated[ForkService, Depends(open_forks)],
        mains: Annotated[MainStore, Depends(open_main)],
    ) -> AsyncIterator[ServerSentEvent]:
        """`ready` with each thread's revision, then `thread` after each change of Integration's or a fork's
        conversation, `proposal` after each new version, `fork` once when a fork becomes visible and `main` after
        each advance of Main."""
        if held is not None and held.view.read_only:
            # Nothing on a read-only project changes, and loading its conversation would repair a torn log.
            yield ServerSentEvent(event="ready", data=ReadyEvent(threads={THREAD_ID: 0}))
            await asyncio.Event().wait()
        with (
            versions.announcements() as created,
            made.announcements() as forked,
            made.thread_changes() as fork_threads,
            mains.announcements() as advanced,
        ):
            changes = watched.watch()
            try:
                yield ServerSentEvent(event="ready", data=ReadyEvent(threads={THREAD_ID: await anext(changes)}))
                next_change = asyncio.ensure_future(anext(changes))
                next_version = asyncio.ensure_future(created.get())
                next_fork = asyncio.ensure_future(forked.get())
                next_fork_thread = asyncio.ensure_future(fork_threads.get())
                next_advance = asyncio.ensure_future(advanced.get())
                try:
                    while True:
                        await asyncio.wait(
                            {next_change, next_version, next_fork, next_fork_thread, next_advance},
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                        if next_advance.done():
                            changed: MainChanged = next_advance.result()
                            yield ServerSentEvent(
                                event="main",
                                data=MainChangedEvent(
                                    revision_count=changed.revision_count, latest_revision=changed.latest_revision
                                ),
                            )
                            next_advance = asyncio.ensure_future(advanced.get())
                        if next_fork_thread.done():
                            thread_id, fork_revision = next_fork_thread.result()
                            yield ServerSentEvent(
                                event="thread", data=ThreadChangedEvent(thread=thread_id, revision=fork_revision)
                            )
                            next_fork_thread = asyncio.ensure_future(fork_threads.get())
                        if next_version.done():
                            newest = next_version.result()
                            yield ServerSentEvent(event="proposal", data=ProposalChangedEvent(newest=newest))
                            next_version = asyncio.ensure_future(created.get())
                        if next_fork.done():
                            fork_id = next_fork.result()
                            yield ServerSentEvent(event="fork", data=ForkEvent(fork_id=fork_id))
                            next_fork = asyncio.ensure_future(forked.get())
                        if next_change.done():
                            revision = next_change.result()
                            yield ServerSentEvent(
                                event="thread", data=ThreadChangedEvent(thread=THREAD_ID, revision=revision)
                            )
                            next_change = asyncio.ensure_future(anext(changes))
                finally:
                    next_change.cancel()
                    next_version.cancel()
                    next_fork.cancel()
                    next_fork_thread.cancel()
                    next_advance.cancel()
                    await asyncio.gather(
                        next_change, next_version, next_fork, next_fork_thread, next_advance, return_exceptions=True
                    )
            finally:
                await changes.aclose()

    def open_references() -> ReferenceStore:
        if references is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return references

    @app.post(
        "/api/project/references",
        status_code=201,
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY,
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.REFERENCE_INVALID,
            ErrorKind.REFERENCE_TOO_LARGE,
        ),
    )
    async def attach_reference(
        file: UploadFile, purpose: Annotated[str, Form()], role: Annotated[AssignableRole, Form()]
    ) -> ReferenceView:
        store = open_references()
        content = await file.read(MAX_BYTES + 1)
        return await store.attach(purpose, role, file.filename or "", content)

    @app.put(
        "/api/project/references/{reference_id}/role",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY,
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.REFERENCE_INVALID,
            ErrorKind.REFERENCE_UNREADABLE,
        ),
    )
    async def change_reference_role(reference_id: str, request: ReferenceRoleRequest) -> ReferenceView:
        return await open_references().set_role(reference_id, request.role)

    @app.get(
        "/api/project/references",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.REFERENCE_UNREADABLE),
    )
    async def list_references() -> ReferenceList:
        return ReferenceList(references=await open_references().attached())

    @app.get(
        "/api/project/references/{reference_id}/media",
        response_class=Response,
        responses={
            200: {"content": {"image/*": {"schema": {"type": "string", "format": "binary"}}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN, ErrorKind.REFERENCE_NOT_FOUND, ErrorKind.REFERENCE_UNREADABLE
            ),
        },
    )
    async def reference_media(reference_id: str) -> Response:
        content, media_type = await open_references().media(reference_id)
        return Response(content, media_type=media_type)

    def open_trusted() -> TrustedStore:
        if trusted is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return trusted

    @app.get(
        TRUSTED_PATH,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.TRUSTED_STORE_UNAVAILABLE, ErrorKind.TRUSTED_ENTRY_FAILED
        ),
    )
    async def list_trusted() -> TrustedListing:
        store = open_trusted()
        if held is not None and held.view.read_only:
            # A read-only project holds no trusted handles, and its credential store is never consulted.
            return TrustedListing(store_available=False, handles=[])
        return await store.listing()

    @app.put(
        TRUSTED_PATH + "/{handle}",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.TRUSTED_ENTRY_INVALID,
            ErrorKind.TRUSTED_STORE_UNAVAILABLE,
            ErrorKind.TRUSTED_ENTRY_FAILED,
        ),
    )
    async def register_trusted(
        handle: Annotated[str, PathParam(pattern=HANDLE_PATTERN)], request: TrustedValueRequest
    ) -> TrustedOutcome:
        return await open_trusted().register(handle, request.value)

    @app.delete(
        TRUSTED_PATH + "/{handle}",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.TRUSTED_ENTRY_INVALID,
            ErrorKind.TRUSTED_HANDLE_NOT_FOUND,
            ErrorKind.TRUSTED_STORE_UNAVAILABLE,
            ErrorKind.TRUSTED_ENTRY_FAILED,
        ),
    )
    async def delete_trusted(handle: Annotated[str, PathParam(pattern=HANDLE_PATTERN)]) -> TrustedOutcome:
        return await open_trusted().delete(handle)

    @app.post(
        "/api/project/proposal/versions",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.WORKFLOW_INVALID,
            ErrorKind.PROPOSAL_INVALID,
            ErrorKind.REFERENCE_UNREADABLE,
            ErrorKind.PROPOSAL_UNREADABLE,
        ),
    )
    async def save_proposal(request: SaveRequest) -> SaveResult:
        return await open_proposal().save(request)

    @app.get(
        "/api/project/proposal/versions",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.PROPOSAL_UNREADABLE),
    )
    async def list_proposal_versions() -> VersionList:
        return VersionList(versions=await open_proposal().versions())

    @app.get(
        "/api/project/proposal/versions/{version_id}",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.PROPOSAL_VERSION_NOT_FOUND, ErrorKind.PROPOSAL_UNREADABLE
        ),
    )
    async def proposal_version(version_id: str) -> VersionView:
        return await open_proposal().version(version_id)

    @app.post(
        "/api/project/forks",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.ATTEMPT_NOT_FOUND,
            ErrorKind.FORK_SOURCE_RUNNING,
            ErrorKind.FORK_RUN_CONFIG_UNREADABLE,
            ErrorKind.FORK_SOURCE_LOG_UNREADABLE,
            ErrorKind.FORK_WRITE_FAILED,
            ErrorKind.FORK_REQUEST_CONFLICT,
            ErrorKind.FORK_DAMAGED,
        ),
    )
    async def make_fork(request: ForkRequest) -> ForkView:
        return await open_forks().create(request.request_id, request.attempt_id)

    @app.get(
        "/api/project/forks",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN),
    )
    async def list_forks() -> ForkList:
        service = open_forks()
        if held is not None and held.view.read_only:
            return ForkList(forks=[])
        return await service.listing()

    @app.put(
        "/api/project/forks/{fork_id}/title",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.FORK_NOT_FOUND,
            ErrorKind.FORK_DAMAGED,
            ErrorKind.FORK_TITLE_INVALID,
            ErrorKind.FORK_WRITE_FAILED,
            ErrorKind.ATTEMPT_NOT_FOUND,
            ErrorKind.FORK_RUN_CONFIG_UNREADABLE,
        ),
    )
    async def rename_fork(fork_id: str, request: TitleRequest) -> ForkView:
        return await open_forks().rename(fork_id, request.title)

    @app.get(
        "/api/project/forks/{fork_id}",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.FORK_NOT_FOUND,
            ErrorKind.FORK_DAMAGED,
            ErrorKind.ATTEMPT_NOT_FOUND,
            ErrorKind.FORK_RUN_CONFIG_UNREADABLE,
        ),
    )
    async def fork(fork_id: str) -> ForkView:
        return await open_forks().view(fork_id)

    @app.get(
        "/api/project/forks/{fork_id}/conversation",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.FORK_NOT_FOUND, ErrorKind.FORK_DAMAGED, ErrorKind.THREAD_UNREADABLE
        ),
    )
    async def fork_conversation(fork_id: str) -> ForkThreadView:
        return await open_forks().conversation(fork_id)

    @app.post(
        "/api/project/forks/{fork_id}/messages",
        status_code=202,
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_message_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.FORK_NOT_FOUND,
            ErrorKind.FORK_DAMAGED,
            ErrorKind.REPLY_IN_PROGRESS,
            ErrorKind.THREAD_UNREADABLE,
            ErrorKind.TRUSTED_VALUE_DETECTED,
            ErrorKind.TRUSTED_STORE_UNAVAILABLE,
        ),
    )
    async def send_fork_message(fork_id: str, request: SendRequest) -> MessageAccepted:
        return await open_forks().send(fork_id, request.text)

    @app.post(
        "/api/project/forks/{fork_id}/replies/{reply_id}/stop",
        status_code=202,
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.FORK_NOT_FOUND,
            ErrorKind.FORK_DAMAGED,
            ErrorKind.REPLY_NOT_FOUND,
            ErrorKind.REPLY_NOT_ACTIVE,
            ErrorKind.THREAD_UNREADABLE,
        ),
    )
    async def stop_fork_reply(fork_id: str, reply_id: str) -> StopAccepted:
        return await open_forks().stop(fork_id, reply_id)

    @app.get(
        "/api/project/forks/{fork_id}/proposal/versions",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.FORK_NOT_FOUND, ErrorKind.FORK_DAMAGED, ErrorKind.PROPOSAL_UNREADABLE
        ),
    )
    async def fork_proposal_versions(fork_id: str) -> VersionList:
        return VersionList(versions=await (await open_forks().proposal_line(fork_id)).versions())

    @app.get(
        "/api/project/forks/{fork_id}/proposal/versions/{version_id}",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.FORK_NOT_FOUND,
            ErrorKind.FORK_DAMAGED,
            ErrorKind.PROPOSAL_VERSION_NOT_FOUND,
            ErrorKind.PROPOSAL_UNREADABLE,
        ),
    )
    async def fork_proposal_version(fork_id: str, version_id: str) -> VersionView:
        return await (await open_forks().proposal_line(fork_id)).version(version_id)

    @app.get(
        "/api/project/main/revisions/{number}",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.REVISION_NOT_FOUND, ErrorKind.MAIN_UNREADABLE
        ),
    )
    async def main_revision(number: str) -> RevisionView:
        store = open_main()
        attempts = AttemptStore(Path(store.project) / ".git")
        return await asyncio.to_thread(read_revision, store, attempts, number)

    def acceptance_service() -> AcceptanceService:
        nonlocal acceptances
        if main is None or proposal is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        if acceptances is None:
            acceptances = AcceptanceService(main, proposal)
        return acceptances

    @app.get(
        "/api/project/attempts/{attempt_id}/acceptance",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.ATTEMPT_NOT_FOUND,
            ErrorKind.RUN_CONFIG_MISSING,
            ErrorKind.RUN_CONFIG_INVALID,
            ErrorKind.MAIN_UNREADABLE,
        ),
    )
    async def review_acceptance(attempt_id: str) -> AcceptanceReview:
        return await acceptance_service().review(attempt_id)

    @app.post(
        "/api/project/attempts/{attempt_id}/acceptance",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.ATTEMPT_NOT_FOUND,
            ErrorKind.RUN_CONFIG_MISSING,
            ErrorKind.RUN_CONFIG_INVALID,
            ErrorKind.MAIN_UNREADABLE,
            ErrorKind.ACCEPTANCE_REFUSED,
            ErrorKind.ACCEPTANCE_SOURCE_CHANGED,
            ErrorKind.MAIN_CHANGED,
            ErrorKind.WORKING_TREE_CONFLICT,
            ErrorKind.MAIN_WRITE_FAILED,
        ),
    )
    async def accept_result(attempt_id: str, request: AcceptanceRequest) -> RevisionView:
        return await acceptance_service().accept(attempt_id, request.review_token)

    @app.get(
        "/api/project/runs",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN),
    )
    async def project_runs() -> RunList:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return await read_runs(held)

    @app.get(
        "/api/project/runs/{run_id}/baseline",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.RUN_NOT_FOUND, ErrorKind.BASELINE_NOT_FOUND
        ),
    )
    async def project_baseline(run_id: str) -> BaselineView:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return await read_run_baseline(held, run_id)

    @app.get(
        "/api/project/runs/{run_id}/baseline/image",
        response_class=Response,
        responses={
            200: {"content": {"image/png": {}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN,
                ErrorKind.RUN_NOT_FOUND,
                ErrorKind.BASELINE_NOT_FOUND,
                ErrorKind.OUTPUT_NOT_FOUND,
            ),
        },
    )
    async def project_baseline_image(run_id: str) -> Response:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return Response(await read_run_baseline_image(held, run_id), media_type="image/png")

    @app.get(
        "/api/project/runs/{run_id}/baseline/outputs/{replica}/{node}/{index}/image",
        response_class=Response,
        responses={
            200: {"content": {"image/png": {}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN,
                ErrorKind.RUN_NOT_FOUND,
                ErrorKind.BASELINE_NOT_FOUND,
                ErrorKind.OUTPUT_NOT_FOUND,
            ),
        },
    )
    async def project_baseline_output(run_id: str, replica: int, node: str, index: int) -> Response:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        content = await read_run_baseline_output(held, run_id, replica, node, index)
        return Response(content, media_type="image/png")

    @app.get(
        "/api/project/runs/{run_id}/experiments/{commit}",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.RUN_NOT_FOUND, ErrorKind.EXPERIMENT_NOT_FOUND
        ),
    )
    async def project_experiment(run_id: str, commit: str) -> ExperimentView:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return await read_run_experiment(held, run_id, commit)

    @app.get(
        "/api/project/runs/{run_id}/experiments/{commit}/comparison",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.RUN_NOT_FOUND,
            ErrorKind.EXPERIMENT_NOT_FOUND,
            ErrorKind.BASE_NOT_FOUND,
        ),
    )
    async def project_experiment_comparison(run_id: str, commit: str, base: str | None = None) -> ComparisonView:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return await read_run_comparison(held, run_id, commit, base)

    @app.get(
        "/api/project/runs/{run_id}/experiments/{commit}/image",
        response_class=Response,
        responses={
            200: {"content": {"image/png": {}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN,
                ErrorKind.RUN_NOT_FOUND,
                ErrorKind.EXPERIMENT_NOT_FOUND,
                ErrorKind.OUTPUT_NOT_FOUND,
            ),
        },
    )
    async def project_experiment_image(run_id: str, commit: str) -> Response:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return Response(await read_run_experiment_image(held, run_id, commit), media_type="image/png")

    @app.get(
        "/api/project/runs/{run_id}/experiments/{commit}/outputs/{replica}/{node}/{index}/image",
        response_class=Response,
        responses={
            200: {"content": {"image/png": {}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN,
                ErrorKind.RUN_NOT_FOUND,
                ErrorKind.EXPERIMENT_NOT_FOUND,
                ErrorKind.OUTPUT_NOT_FOUND,
            ),
        },
    )
    async def project_experiment_output(run_id: str, commit: str, replica: int, node: str, index: int) -> Response:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        content = await read_run_experiment_output(held, run_id, commit, replica, node, index)
        return Response(content, media_type="image/png")

    @app.put(
        "/api/project/location",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.LOCATION_NOT_FOUND, ErrorKind.FORK_DAMAGED),
    )
    async def view_location(request: LocationRequest) -> LocationView:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        fork_location = FORK_LOCATION.fullmatch(request.location)
        if fork_location is not None:
            await open_forks().exists(fork_location.group(1))
        await record_location(held, request.location)
        return LocationView(location=request.location)

    @app.get(
        "/api/project/run-config",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.RUN_CONFIG_MISSING,
            ErrorKind.RUN_CONFIG_INVALID,
            ErrorKind.COMFYUI_UNREACHABLE,
        ),
    )
    async def run_config() -> RunConfigView:
        return await approval_service().view()

    @app.post(
        "/api/project/approvals",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.RUN_CONFIG_MISSING,
            ErrorKind.RUN_CONFIG_INVALID,
            ErrorKind.RUN_CONFIG_INCOMPLETE,
            ErrorKind.OUTPUT_CAPACITY_EXCEEDED,
            ErrorKind.REAL_RENDER_NOT_CONFIRMED,
            ErrorKind.VERSION_NOT_CURRENT,
            ErrorKind.FORK_IS_IDLE,
            ErrorKind.BRANCH_HAS_ACTIVE_ATTEMPT,
            ErrorKind.ENGINE_UNAVAILABLE,
            ErrorKind.COMFYUI_UNREACHABLE,
            ErrorKind.ENGINE_REPORT_MALFORMED,
            ErrorKind.THREAD_UNREADABLE,
        ),
    )
    async def approve(request: ApprovalRequest) -> AttemptView:
        return await approval_service().approve(request.version, confirmed=request.confirmed_real_render)

    @app.post(
        "/api/project/attempts/{attempt_id}/run-again",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.PROJECT_READ_ONLY, ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.ATTEMPT_NOT_FOUND,
            ErrorKind.REAL_RENDER_NOT_CONFIRMED,
            ErrorKind.VERSION_NOT_CURRENT,
            ErrorKind.FORK_IS_IDLE,
            ErrorKind.BRANCH_HAS_ACTIVE_ATTEMPT,
            ErrorKind.ATTEMPT_NOT_FAILED,
            ErrorKind.RUN_CONFIG_MISSING,
            ErrorKind.RUN_CONFIG_INVALID,
            ErrorKind.RUN_CONFIG_INCOMPLETE,
            ErrorKind.OUTPUT_CAPACITY_EXCEEDED,
            ErrorKind.ENGINE_UNAVAILABLE,
            ErrorKind.COMFYUI_UNREACHABLE,
            ErrorKind.ENGINE_REPORT_MALFORMED,
            ErrorKind.THREAD_UNREADABLE,
        ),
    )
    async def run_again(attempt_id: str, request: RunAgainRequest | None = None) -> AttemptView:
        confirmed = request is not None and request.confirmed_real_render
        return await approval_service().run_again(attempt_id, confirmed=confirmed)

    @app.get(
        "/api/project/attempts/{attempt_id}",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.ATTEMPT_NOT_FOUND,
            ErrorKind.ENGINE_REPORT_MALFORMED,
            ErrorKind.RUN_CONFIG_INVALID,
        ),
    )
    async def attempt(attempt_id: str) -> AttemptView:
        return await approval_service().attempt(attempt_id)

    @app.get(
        "/api/project/attempts/{attempt_id}/outputs/{slot_id}/image",
        dependencies=[Depends(refuse_read_only)],
        response_class=Response,
        responses={
            200: {"content": {"image/png": {}}},
            **_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.ATTEMPT_NOT_FOUND, ErrorKind.OUTPUT_NOT_FOUND),
        },
    )
    async def output_image(attempt_id: str, slot_id: str) -> Response:
        return Response(await approval_service().output_image(attempt_id, slot_id), media_type="image/png")

    @app.get(
        "/api/project/attempts/{attempt_id}/downloads",
        dependencies=[Depends(refuse_read_only)],
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.ATTEMPT_NOT_FOUND),
    )
    async def output_downloads(attempt_id: str) -> DownloadListing:
        return await approval_service().downloads(attempt_id)

    @app.get(
        "/api/project/attempts/{attempt_id}/outputs/{slot_id}/download",
        dependencies=[Depends(refuse_read_only)],
        response_class=Response,
        responses={
            200: {"content": {"image/png": {}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN,
                ErrorKind.ATTEMPT_NOT_FOUND,
                ErrorKind.OUTPUT_NOT_FOUND,
                ErrorKind.OUTPUT_CHANGED,
                ErrorKind.OUTPUT_NOT_DOWNLOADABLE,
            ),
        },
    )
    async def output_download(
        attempt_id: str, slot_id: str, sha256: Annotated[str | None, Query(max_length=128)] = None
    ) -> Response:
        image = await approval_service().download(attempt_id, slot_id, sha256)
        return Response(
            image.content,
            media_type="image/png",
            headers={
                "Content-Disposition": f'attachment; filename="{image.filename}"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    if (web_root / "index.html").is_file():
        app.mount("/", _WebApp(directory=web_root, html=True))

    return app


class _WebApp(StaticFiles):
    """The built assets, falling back to index.html for client-side routes. API paths never fall back."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            if path == "api" or path.startswith("api/"):
                raise HTTPException(status_code=404)
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or path == "api" or path.startswith("api/"):
                raise
            return await super().get_response("index.html", scope)
