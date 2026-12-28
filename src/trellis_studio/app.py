"""The studio application: routes over the open project, and the one place its parts are composed."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.attachments import Attachments, AttachmentView
from trellis_studio.branches import Branches, BranchView, RunningView, Threads
from trellis_studio.errors import ErrorBody, ErrorKind, ErrorResponse, StudioError
from trellis_studio.iteration_documents import Exploration, HistoryPage, Iteration, Unreadable
from trellis_studio.iterations import Iterations
from trellis_studio.last_project import read_last_project, write_last_project
from trellis_studio.lifecycle import Lifecycle
from trellis_studio.loopback import LoopbackOnlyMiddleware
from trellis_studio.open_card import DraftEdit, OpenCard, OpenCards, Verdict
from trellis_studio.optimus import Optimus, RunResult
from trellis_studio.project_git import ProjectGit
from trellis_studio.project_store import HeldProject, ProjectView, create_project, open_project, state_directory
from trellis_studio.records import ExplorationDetail, RecordDetail, RecordPage, Records
from trellis_studio.settings import Settings, read_settings
from trellis_studio.thread import MessageAccepted, StopAccepted, ThreadView
from trellis_studio.watcher import Events, stream, watch

logger = logging.getLogger("trellis_studio")

BUILT_WEB_APP = Path(__file__).resolve().parents[2] / "web" / "dist"

_STATUS = {
    ErrorKind.DIRECTORY_NOT_EMPTY: 409,
    ErrorKind.RECORD_REFUSED: 422,
    ErrorKind.PROJECT_ALREADY_OPEN: 409,
    ErrorKind.NO_PROJECT_OPEN: 409,
    ErrorKind.INVALID_DIRECTORY: 422,
    ErrorKind.DIRECTORY_MISSING: 404,
    ErrorKind.DIRECTORY_UNREADABLE: 422,
    ErrorKind.NOT_A_TRELLIS_PROJECT: 422,
    ErrorKind.PROJECT_OPEN_ELSEWHERE: 409,
    ErrorKind.START_REFUSED: 422,
    ErrorKind.OPTIMUS_UNAVAILABLE: 502,
    ErrorKind.OUTPUT_NOT_FOUND: 404,
    ErrorKind.REPLY_IN_PROGRESS: 409,
    ErrorKind.REPLY_NOT_FOUND: 404,
    ErrorKind.REPLY_NOT_ACTIVE: 409,
    ErrorKind.THREAD_UNREADABLE: 500,
    ErrorKind.BRANCH_NOT_FOUND: 404,
    ErrorKind.CARD_NOT_FOUND: 404,
    ErrorKind.NO_OPEN_CARD: 404,
    ErrorKind.RUN_ACTIVE: 409,
    ErrorKind.CARD_RUNNING: 409,
    ErrorKind.NOT_RUNNING: 409,
    ErrorKind.ATTACHMENT_INVALID: 422,
    ErrorKind.ATTACHMENT_NOT_FOUND: 404,
    ErrorKind.INVALID_BRANCH_NAME: 422,
    ErrorKind.BRANCH_EXISTS: 409,
    ErrorKind.BRANCH_PROTECTED: 409,
    ErrorKind.NOT_APPROVABLE: 409,
    ErrorKind.TARGET_MOVED: 409,
    ErrorKind.INTEGRATE_REFUSED: 422,
    ErrorKind.REPLY_RUNNING: 409,
    ErrorKind.DRAFT_INVALID: 422,
}

_OPTIMUS_STATUS = {"refusal": 422, "abandonment": 422, "halt": 502, "interruption": 503}
"""The status each of Optimus's error categories implies; any other category is a bad gateway."""
_OTHER_OPTIMUS_STATUS = 502


class StudioView(BaseModel):
    project: ProjectView | None
    open_failure: ErrorBody | None
    suggested_directory: str
    missing_settings: list[str]
    """Environment variables the Studio Agent and the builder need that are not set."""


class DirectoryRequest(BaseModel):
    directory: str


class BranchList(BaseModel):
    branches: list[BranchView]
    run: RunningView | None


class CreateBranchRequest(BaseModel):
    name: str
    source: str = Field(alias="from")
    """The card to branch from. An integration branch starts at Main's tip whatever this says."""
    integrates: str | None = None
    """The card to bring into Main; makes this an integration branch."""
    parent: str | None = None
    """The branch whose conversation the new one shares. Default: the branch that holds the card."""


class Approved(BaseModel):
    commit: str


def _not_blank(text: str) -> str:
    if not text.strip():
        raise ValueError("The message is blank.")
    return text


class SendRequest(BaseModel):
    text: Annotated[str, AfterValidator(_not_blank)]
    attachments: list[str] = []


class ThreadChangedEvent(BaseModel):
    """A branch's conversation changed. The client reads the thread itself."""

    branch: str
    revision: int


def _declared_failures(*kinds: ErrorKind, optimus: bool = False) -> dict[int | str, dict[str, object]]:
    """The statuses `kinds` map to; `optimus` adds the ones a refusal carrying Optimus's error document can answer."""
    statuses = {_STATUS[kind] for kind in kinds}
    if optimus:
        statuses |= {*_OPTIMUS_STATUS.values(), _OTHER_OPTIMUS_STATUS}
    return {status: {"model": ErrorResponse} for status in sorted(statuses)}


class OpenCardView(BaseModel):
    open: OpenCard | None
    last_run: RunResult | None
    """What the branch's last run said when it ended, in Optimus's own words."""


@dataclass
class _Project:
    """An open project's parts."""

    held: HeldProject
    events: Events
    branches: Branches
    git: ProjectGit
    records: Records
    iterations: Iterations
    lifecycle: Lifecycle
    attachments: Attachments
    open_cards: OpenCards
    threads: Threads
    observe: Callable[[], object]
    watcher: asyncio.Task[None] | None = None


def create_app(
    web_root: Path = BUILT_WEB_APP,
    project_path: Path | None = None,
    agent: AgentRuntime | None = None,
    settings: Settings | None = None,
    poll_seconds: float = 1.0,
) -> FastAPI:
    """`agent` is the Studio Agent runtime wired by the caller; None means no runtime is available. `settings` come
    from the environment unless given. `poll_seconds` is how often the studio looks for changes it did not make."""
    configured = settings or read_settings()
    optimus = Optimus(configured)
    suggested_directory = str(Path.home() / "trellis-projects" / "my-project")
    home = Path.home()
    project: _Project | None = None
    open_failure: ErrorBody | None = None
    opening = asyncio.Lock()

    def build(held: HeldProject) -> _Project:
        path = Path(held.view.path)
        state = state_directory(path)
        events = Events()
        branches = Branches(path, state / "threads")
        git = ProjectGit(path)
        records = Records(optimus, path)
        iterations = Iterations(optimus, path)
        attachments = Attachments(state / "attachments", optimus)
        open_cards = OpenCards(path, branches, git, attachments, optimus, lambda: events.publish("branches", {}))
        open_cards.adopt()

        def operations(branch: str) -> Callable[[], StudioOperations]:
            return lambda: StudioOperations(branch, branches, git, iterations, open_cards, attachments)

        def thread_changed(branch: str, revision: int) -> None:
            events.publish("thread", ThreadChangedEvent(branch=branch, revision=revision).model_dump())

        def observe() -> object:
            open_cards.refresh()
            open_cards.settle()
            tips = branches.tips()
            run = open_cards.running()
            return tips, run.branch if run else None, {name: open_cards.view(name) for name in tips}

        threads = Threads(branches, state / "agent", agent, operations, thread_changed)
        open_cards.watch_replies(threads.replying)
        lifecycle = Lifecycle(path, branches, git, records, open_cards, optimus)
        return _Project(
            held, events, branches, git, records, iterations, lifecycle, attachments, open_cards, threads, observe
        )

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
            if project is not None:
                if project.watcher is not None:
                    project.watcher.cancel()
                    await asyncio.gather(project.watcher, return_exceptions=True)
                await project.threads.close()
                project.held.release()

    app = FastAPI(title="Trellis Studio", lifespan=lifespan)
    app.add_middleware(LoopbackOnlyMiddleware)

    async def hold(operation: str, directory: str, acquire: Callable[[str], Awaitable[HeldProject]]) -> ProjectView:
        """Take a project for this studio, logging the operation once at its start, failure or completion."""
        nonlocal project, open_failure
        started = time.monotonic()
        logger.info("%s project started: %s", operation, directory)
        try:
            async with opening:
                if project is not None:
                    raise StudioError(ErrorKind.PROJECT_ALREADY_OPEN, "A project is already open.")
                held = await acquire(directory)
                try:
                    parts = await asyncio.to_thread(build, held)
                    events = parts.events
                    parts.watcher = asyncio.create_task(
                        watch(parts.observe, lambda: events.publish("branches", {}), poll_seconds)
                    )
                    project = parts
                except BaseException:
                    held.release()
                    raise
        except StudioError as error:
            elapsed = time.monotonic() - started
            logger.warning("%s project failed: %s (%s) after %.3fs", operation, directory, error.kind.value, elapsed)
            raise
        except Exception:
            elapsed = time.monotonic() - started
            logger.exception("%s project failed: %s (unexpected) after %.3fs", operation, directory, elapsed)
            raise
        open_failure = None
        await asyncio.to_thread(write_last_project, home, project.held.view.path)
        view = project.held.view
        logger.info("%s project completed: %s after %.3fs", operation, view.path, time.monotonic() - started)
        return view

    def open_project_parts() -> _Project:
        if project is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return project

    def known(branch: str) -> _Project:
        found = open_project_parts()
        found.branches.require(branch)
        return found

    @app.exception_handler(StudioError)
    def studio_error(_: Request, error: StudioError) -> JSONResponse:
        body = ErrorResponse(error=ErrorBody(kind=error.kind, message=error.message, optimus=error.optimus))
        if error.optimus is None:
            status = _STATUS[error.kind]
        else:
            # An error document without a category is the caller contract's: its code says what went wrong, and
            # every one of them refuses the request.
            fallback = _OTHER_OPTIMUS_STATUS if error.optimus.category else 422
            status = _OPTIMUS_STATUS.get(error.optimus.category, fallback)
        return JSONResponse(body.model_dump(mode="json", exclude_none=True), status_code=status)

    @app.get("/api/studio")
    def studio() -> StudioView:
        return StudioView(
            project=project.held.view if project else None,
            open_failure=open_failure,
            suggested_directory=suggested_directory,
            missing_settings=list(configured.missing),
        )

    @app.post(
        "/api/projects",
        status_code=201,
        responses=_declared_failures(
            ErrorKind.DIRECTORY_NOT_EMPTY,
            ErrorKind.INVALID_DIRECTORY,
            ErrorKind.START_REFUSED,
            ErrorKind.OPTIMUS_UNAVAILABLE,
            ErrorKind.PROJECT_ALREADY_OPEN,
        ),
    )
    async def create(request: DirectoryRequest) -> ProjectView:
        async def acquire(directory: str) -> HeldProject:
            return await create_project(directory, optimus.start)

        return await hold("Create", request.directory, acquire)

    @app.post(
        "/api/projects/open",
        responses=_declared_failures(
            ErrorKind.DIRECTORY_MISSING,
            ErrorKind.DIRECTORY_UNREADABLE,
            ErrorKind.NOT_A_TRELLIS_PROJECT,
            ErrorKind.INVALID_DIRECTORY,
            ErrorKind.PROJECT_OPEN_ELSEWHERE,
            ErrorKind.PROJECT_ALREADY_OPEN,
        ),
    )
    async def open_existing(request: DirectoryRequest) -> ProjectView:
        return await hold("Open", request.directory, open_project)

    @app.get(
        "/api/project/branches",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    async def list_branches() -> BranchList:
        found = open_project_parts()
        run = found.open_cards.running()
        views = await asyncio.to_thread(found.lifecycle.views, run)
        return BranchList(branches=views, run=run)

    @app.get(
        "/api/project/row-kinds",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    async def row_kinds() -> dict[str, Any]:
        """The row kinds and measurements the project's plugin declares, as `clo schema row-kinds` printed them."""
        found = open_project_parts()
        return await asyncio.to_thread(optimus.row_kinds, Path(found.held.view.path))

    @app.get(
        "/api/project/plugin-inputs",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    async def plugin_inputs() -> dict[str, Any]:
        """The inputs the project's plugin declares, as `clo schema plugin` printed them."""
        found = open_project_parts()
        return {"inputs": await asyncio.to_thread(optimus.plugin_inputs, Path(found.held.view.path))}

    @app.post(
        "/api/project/branches",
        status_code=201,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.INVALID_BRANCH_NAME,
            ErrorKind.BRANCH_EXISTS,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.CARD_NOT_FOUND,
            ErrorKind.RECORD_REFUSED,
            ErrorKind.THREAD_UNREADABLE,
            optimus=True,
        ),
    )
    async def create_branch(request: CreateBranchRequest) -> BranchView:
        found = open_project_parts()
        return await asyncio.to_thread(
            found.lifecycle.create, request.name, request.source, request.integrates, request.parent
        )

    @app.post(
        "/api/project/branches/{branch:path}/approve",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.NOT_APPROVABLE,
            ErrorKind.TARGET_MOVED,
            ErrorKind.RUN_ACTIVE,
            ErrorKind.INTEGRATE_REFUSED,
            ErrorKind.OPTIMUS_UNAVAILABLE,
            ErrorKind.RECORD_REFUSED,
            optimus=True,
        ),
    )
    async def approve(branch: str) -> Approved:
        found = known(branch)
        commit = await asyncio.to_thread(found.lifecycle.approve, branch)
        await found.threads.forget(branch)
        await asyncio.to_thread(found.open_cards.discard, branch)
        return Approved(commit=commit)

    @app.get(
        "/api/project/branches/{branch:path}/card",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND),
    )
    async def branch_card(branch: str) -> OpenCardView:
        found = known(branch)
        open_card = await asyncio.to_thread(found.open_cards.view, branch)
        last_run = await asyncio.to_thread(found.open_cards.last_run, branch)
        return OpenCardView(open=open_card, last_run=last_run)

    @app.put(
        "/api/project/branches/{branch:path}/card",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.NO_OPEN_CARD,
            ErrorKind.CARD_RUNNING,
            ErrorKind.REPLY_RUNNING,
            ErrorKind.ATTACHMENT_INVALID,
            ErrorKind.ATTACHMENT_NOT_FOUND,
            ErrorKind.DRAFT_INVALID,
        ),
    )
    async def edit_card(branch: str, form: DraftEdit) -> OpenCard:
        return await asyncio.to_thread(known(branch).open_cards.edit, branch, form)

    @app.post(
        "/api/project/branches/{branch:path}/card/validate",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.NO_OPEN_CARD,
            ErrorKind.DRAFT_INVALID,
            ErrorKind.RECORD_REFUSED,
            ErrorKind.OPTIMUS_UNAVAILABLE,
            optimus=True,
        ),
    )
    async def validate_card(branch: str) -> Verdict:
        """Optimus's verdict on the stored change draft, built as the request Approve & Go will send."""
        return await asyncio.to_thread(known(branch).open_cards.validate, branch)

    @app.get(
        "/api/project/branches/{branch:path}/history",
        response_model_exclude_unset=True,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    async def branch_history(branch: str, page: Annotated[int, Query(ge=1)] = 1) -> HistoryPage:
        """One page of the branch's Iterations and Explorations, newest first as Optimus orders them."""
        return await asyncio.to_thread(open_project_parts().iterations.page, branch, page)

    @app.get(
        "/api/project/items/{identifier}",
        response_model_exclude_unset=True,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    async def item(identifier: str) -> Iteration | Exploration | Unreadable:
        """One Iteration or Exploration, or an Exploration's try by its own id."""
        return await asyncio.to_thread(open_project_parts().iterations.item, identifier)

    @app.get(
        "/api/project/items/{identifier}/file",
        response_class=Response,
        responses={
            200: {"content": {"*/*": {}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN, ErrorKind.OUTPUT_NOT_FOUND, ErrorKind.RECORD_REFUSED, optimus=True
            ),
        },
    )
    async def item_file(identifier: str, path: str) -> Response:
        """A file inside one of the item's runs' output directories, or its artifact; anything else is refused."""
        content, media_type = await asyncio.to_thread(open_project_parts().iterations.file, identifier, path)
        return Response(content, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})

    @app.get(
        "/api/project/branches/{branch:path}/records",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.RECORD_REFUSED, optimus=True
        ),
    )
    async def branch_records(
        branch: str, before: str | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 20
    ) -> RecordPage:
        found = known(branch)
        return await asyncio.to_thread(found.records.page, branch, before, limit)

    @app.get(
        "/api/project/records/{commit}",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    async def record(commit: str) -> RecordDetail:
        return await asyncio.to_thread(open_project_parts().records.detail, commit)

    @app.get(
        "/api/project/records/{commit}/outputs/{output_id}/image",
        response_class=Response,
        responses={
            200: {"content": {"image/*": {}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN, ErrorKind.OUTPUT_NOT_FOUND, ErrorKind.RECORD_REFUSED, optimus=True
            ),
        },
    )
    async def record_image(commit: str, output_id: str) -> Response:
        content, media_type = await asyncio.to_thread(open_project_parts().records.image, commit, output_id)
        return Response(content, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})

    @app.get(
        "/api/project/explorations/{optimization_id}",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    async def exploration(optimization_id: str) -> ExplorationDetail:
        return await asyncio.to_thread(open_project_parts().records.exploration, optimization_id)

    @app.post(
        "/api/project/branches/{branch:path}/card/submit",
        status_code=202,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.NO_OPEN_CARD,
            ErrorKind.RUN_ACTIVE,
            ErrorKind.OPTIMUS_UNAVAILABLE,
            ErrorKind.DRAFT_INVALID,
            ErrorKind.RECORD_REFUSED,
            optimus=True,
        ),
    )
    async def submit(branch: str) -> None:
        await asyncio.to_thread(known(branch).open_cards.submit, branch)

    @app.post(
        "/api/project/branches/{branch:path}/card/stop",
        status_code=202,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.NOT_RUNNING),
    )
    async def stop(branch: str) -> None:
        await asyncio.to_thread(known(branch).open_cards.stop, branch)

    @app.delete(
        "/api/project/branches/{branch:path}/card",
        status_code=204,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.CARD_RUNNING),
    )
    async def cancel(branch: str) -> None:
        await asyncio.to_thread(known(branch).open_cards.cancel, branch)

    # Declared after the card routes: a branch's name may hold slashes, so this path would otherwise take theirs.
    @app.delete(
        "/api/project/branches/{branch:path}",
        status_code=204,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.BRANCH_PROTECTED),
    )
    async def delete_branch(branch: str) -> None:
        found = known(branch)
        found.lifecycle.check_deletable(branch)
        await found.threads.forget(branch)
        await asyncio.to_thread(found.lifecycle.delete, branch)

    @app.get(
        "/api/project/branches/{branch:path}/thread",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.THREAD_UNREADABLE
        ),
    )
    async def thread(branch: str) -> ThreadView:
        return await known(branch).threads.of(branch).view()

    @app.post(
        "/api/project/branches/{branch:path}/thread/messages",
        status_code=202,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.ATTACHMENT_NOT_FOUND,
            ErrorKind.REPLY_IN_PROGRESS,
            ErrorKind.THREAD_UNREADABLE,
        ),
    )
    async def send_message(branch: str, request: SendRequest) -> MessageAccepted:
        found = known(branch)
        for attachment in request.attachments:
            await asyncio.to_thread(found.attachments.file, attachment)
        return await found.threads.of(branch).send(request.text, request.attachments)

    @app.post(
        "/api/project/branches/{branch:path}/thread/replies/{reply_id}/stop",
        status_code=202,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.REPLY_NOT_FOUND,
            ErrorKind.REPLY_NOT_ACTIVE,
            ErrorKind.THREAD_UNREADABLE,
        ),
    )
    async def stop_reply(branch: str, reply_id: str) -> StopAccepted:
        return await known(branch).threads.of(branch).stop(reply_id)

    @app.post(
        "/api/project/branches/{branch:path}/attachments",
        status_code=201,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.ATTACHMENT_INVALID,
            ErrorKind.OPTIMUS_UNAVAILABLE,
        ),
    )
    async def attach(branch: str, file: UploadFile) -> AttachmentView:
        found = known(branch)
        content = await file.read()
        return await asyncio.to_thread(found.attachments.save, file.filename or "", content)

    @app.get(
        "/api/project/attachments/{attachment_id}",
        response_class=Response,
        responses={
            200: {"content": {"application/octet-stream": {}}},
            **_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.ATTACHMENT_NOT_FOUND),
        },
    )
    async def attachment(attachment_id: str) -> Response:
        found = open_project_parts().attachments
        view = await asyncio.to_thread(found.view, attachment_id)
        content = await asyncio.to_thread(found.file(attachment_id).read_bytes)
        shown = view.media_type if view.media_type.startswith("image/") else "text/plain; charset=utf-8"
        return Response(content, media_type=shown, headers={"X-Content-Type-Options": "nosniff"})

    @app.get(
        "/api/project/events",
        response_class=EventSourceResponse,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN),
    )
    async def events(found: Annotated[_Project, Depends(open_project_parts)]) -> AsyncIterator[ServerSentEvent]:
        """`ready`, then `branches` when refs, the run or an open card changed (refetch them) and `thread` with the
        branch and revision after each change of a conversation."""
        async for name, data in stream(found.events):
            yield ServerSentEvent(event=name, data=data)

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
