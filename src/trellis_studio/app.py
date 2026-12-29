"""The studio application: routes over the open project, and the one place its parts are composed."""

import asyncio
import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.attachments import Attachments, AttachmentView
from trellis_studio.branches import Branches, BranchView, RunningView, Threads
from trellis_studio.errors import ErrorBody, ErrorKind, ErrorResponse, StudioError
from trellis_studio.iteration_documents import Exploration, HistoryPage, Iteration
from trellis_studio.iterations import Iterations
from trellis_studio.last_project import read_last_project, write_last_project
from trellis_studio.loopback import LoopbackOnlyMiddleware
from trellis_studio.open_card import DraftEdit, OpenCard, OpenCards
from trellis_studio.optimus import Optimus
from trellis_studio.project_store import (
    CreateRequest,
    HeldProject,
    ProjectView,
    create_project,
    open_project,
    state_directory,
)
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
    ErrorKind.NOT_A_PROJECT: 422,
    ErrorKind.PROJECT_OPEN_ELSEWHERE: 409,
    ErrorKind.START_REFUSED: 422,
    ErrorKind.OPTIMUS_UNAVAILABLE: 502,
    ErrorKind.OUTPUT_NOT_FOUND: 404,
    ErrorKind.OUTPUT_UNREADABLE: 500,
    ErrorKind.REPLY_IN_PROGRESS: 409,
    ErrorKind.REPLY_NOT_FOUND: 404,
    ErrorKind.REPLY_NOT_ACTIVE: 409,
    ErrorKind.THREAD_UNREADABLE: 500,
    ErrorKind.BRANCH_NOT_FOUND: 404,
    ErrorKind.NO_OPEN_CARD: 404,
    ErrorKind.RUN_ACTIVE: 409,
    ErrorKind.CARD_RUNNING: 409,
    ErrorKind.NOT_RUNNING: 409,
    ErrorKind.ATTACHMENT_INVALID: 422,
    ErrorKind.ATTACHMENT_NOT_FOUND: 404,
    ErrorKind.REPLY_RUNNING: 409,
    ErrorKind.DRAFT_INVALID: 422,
    ErrorKind.OPERATION_NOT_OFFERED: 409,
}


class StudioView(BaseModel):
    project: ProjectView | None
    open_failure: ErrorBody | None
    suggested_directory: str
    missing_settings: list[str]
    """Environment variables the Studio Agent and the builder need that are not set."""


class PluginList(BaseModel):
    plugins: list[str]
    default: str


class DirectoryRequest(BaseModel):
    directory: str


class ProjectActivity(BaseModel):
    branch: str
    operation: str
    on: str
    can_stop: bool = False


class BranchRequest(BaseModel):
    iteration: str
    name: str


class RunRequest(BaseModel):
    iteration: str
    count: int


class ApplyRequest(BaseModel):
    exploration: str
    iteration: str


class DiscardBranch(BaseModel):
    branch: str


class DiscardExploration(BaseModel):
    exploration: str


class BranchList(BaseModel):
    activity: ProjectActivity | None = None
    default_branch: str
    branches: list[BranchView]
    run: RunningView | None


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
        statuses |= {422, 502}
    return {status: {"model": ErrorResponse} for status in sorted(statuses)}


class OpenCardView(BaseModel):
    open: OpenCard | None


@dataclass
class _Project:
    """An open project's parts."""

    held: HeldProject
    events: Events
    branches: Branches
    iterations: Iterations
    attachments: Attachments
    open_cards: OpenCards
    threads: Threads
    watcher: asyncio.Task[None] | None = None
    tree_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def retire(self, branch: str) -> None:
        await self.threads.forget(branch)
        await asyncio.to_thread(self.open_cards.discard, branch)
        self.events.publish("retired", {"branch": branch})

    async def refresh(self) -> None:
        """Follow external branches too, including changes made while the studio was closed."""
        async with self.tree_lock:
            try:
                await asyncio.to_thread(self.branches.refresh, required=True)
                records = await asyncio.to_thread(self.branches.conversations)
                for branch in self.branches.answer.branches:
                    origin = branch.from_
                    if branch.name in records or origin is None or origin.branch not in records:
                        continue
                    source = await asyncio.to_thread(self.iterations.item, origin.iteration)
                    await asyncio.to_thread(
                        self.branches.inherit, branch.name, origin.branch, source.ended_at or source.started_at
                    )
                    records.add(branch.name)
                for removed in records.difference(self.branches.names()):
                    await self.retire(removed)
            except StudioError as error:
                logger.warning("Could not refresh conversations: %s", error.message)


def create_app(
    web_root: Path = BUILT_WEB_APP,
    project_path: Path | None = None,
    agent: AgentRuntime | None = None,
    settings: Settings | None = None,
    poll_seconds: float = 0.35,
) -> FastAPI:
    """`agent` is the Studio Agent runtime wired by the caller; None means no runtime is available. `settings` come
    from the environment unless given. `poll_seconds` is how often the studio looks for changes it did not make."""
    configured = settings or read_settings()
    optimus = Optimus(configured)
    home = Path(os.environ.get("TRELLIS_HOME") or Path.home()).expanduser()
    suggested_directory = str(home / "trellis-projects" / "my-project")
    project: _Project | None = None
    open_failure: ErrorBody | None = None
    opening = asyncio.Lock()

    def build(held: HeldProject) -> _Project:
        path = Path(held.view.path)
        state = state_directory(path)
        events = Events()
        branches = Branches(state / "threads", held.project, lambda: optimus.status(path))
        iterations = Iterations(optimus, path)
        attachments = Attachments(state / "attachments", optimus)
        open_cards = OpenCards(path, branches, attachments, optimus, lambda: events.publish("branches", {}))

        def operations(branch: str) -> Callable[[], StudioOperations]:
            return lambda: StudioOperations(branch, branches, iterations, open_cards, attachments)

        replying: set[str] = set()

        def thread_changed(branch: str, revision: int) -> None:
            active = threads.replying(branch)
            if active != (branch in replying):
                (replying.add if active else replying.discard)(branch)
                events.publish("branches", {})
            events.publish("thread", ThreadChangedEvent(branch=branch, revision=revision).model_dump())

        threads = Threads(branches, state / "agent", agent, operations, thread_changed)
        open_cards.watch_replies(threads.replying)
        return _Project(held, events, branches, iterations, attachments, open_cards, threads)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        nonlocal open_failure
        startup_directory = str(project_path) if project_path else read_last_project(home)
        if startup_directory is not None:
            try:
                await hold("Open", startup_directory, open_directory)
            except StudioError as error:
                open_failure = ErrorBody(kind=error.kind, message=error.message, optimus=error.optimus)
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

    async def open_directory(directory: str) -> HeldProject:
        return await open_project(directory, optimus)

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
                        watch(Path(held.project.watch), parts.refresh, events, poll_seconds)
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

    async def known(branch: str) -> _Project:
        found = open_project_parts()
        await asyncio.to_thread(found.branches.require, branch)
        return found

    @app.exception_handler(StudioError)
    def studio_error(_: Request, error: StudioError) -> JSONResponse:
        body = ErrorResponse(error=ErrorBody(kind=error.kind, message=error.message, optimus=error.optimus))
        status = _STATUS[error.kind]
        return JSONResponse(body.model_dump(mode="json", exclude_none=True), status_code=status)

    @app.get("/api/studio")
    def studio() -> StudioView:
        return StudioView(
            project=project.held.view if project else None,
            open_failure=open_failure,
            suggested_directory=suggested_directory,
            missing_settings=list(configured.missing),
        )

    @app.get(
        "/api/plugins",
        responses=_declared_failures(ErrorKind.RECORD_REFUSED, ErrorKind.OPTIMUS_UNAVAILABLE, optimus=True),
    )
    async def list_plugins() -> PluginList:
        """The plugins Optimus can start a project with, with no project open; the first is the default."""
        listed = await asyncio.to_thread(optimus.plugins)
        return PluginList(plugins=listed, default=listed[0] if listed else "")

    @app.post(
        "/api/projects",
        status_code=201,
        responses=_declared_failures(
            ErrorKind.DIRECTORY_NOT_EMPTY,
            ErrorKind.INVALID_DIRECTORY,
            ErrorKind.START_REFUSED,
            ErrorKind.RECORD_REFUSED,
            ErrorKind.OPTIMUS_UNAVAILABLE,
            ErrorKind.PROJECT_ALREADY_OPEN,
        ),
    )
    async def create(request: CreateRequest) -> ProjectView:
        async def acquire(_: str) -> HeldProject:
            return await create_project(request, optimus)

        return await hold("Create", request.directory, acquire)

    @app.post(
        "/api/projects/open",
        responses=_declared_failures(
            ErrorKind.DIRECTORY_MISSING,
            ErrorKind.DIRECTORY_UNREADABLE,
            ErrorKind.NOT_A_PROJECT,
            ErrorKind.RECORD_REFUSED,
            ErrorKind.INVALID_DIRECTORY,
            ErrorKind.PROJECT_OPEN_ELSEWHERE,
            ErrorKind.PROJECT_ALREADY_OPEN,
        ),
    )
    async def open_existing(request: DirectoryRequest) -> ProjectView:
        return await hold("Open", request.directory, open_directory)

    @app.get(
        "/api/project/branches",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    def list_branches() -> BranchList:
        found = open_project_parts()
        found.branches.ensure_current()
        project = found.branches.answer
        reported = project.running
        activity = None
        run = None
        if reported:
            item = found.iterations.item(reported.on)
            if reported.operation in ("change", "optimize"):
                found.open_cards.accepted(item.branch)
            activity = ProjectActivity(
                branch=item.branch, operation=reported.operation, on=reported.on, can_stop=reported.can_stop
            )
            if reported.can_stop:
                run = RunningView(branch=item.branch, started_at=item.started_at)
        return BranchList(
            default_branch=project.default_branch,
            branches=found.branches.views(activity.branch if activity else None),
            run=run,
            activity=activity,
        )

    @app.get(
        "/api/project/branches/{branch:path}/form",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, optimus=True),
    )
    async def draft_form(
        branch: str, action: Literal["change", "explore", "integrate"] = "change", source: str | None = None
    ) -> dict[str, Any]:
        return await asyncio.to_thread((await known(branch)).open_cards.form, branch, action, source)

    @app.get("/api/project/form", responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, optimus=True))
    def action_form(
        action: Literal["branch", "run", "apply", "discard"],
        iteration: str | None = None,
        exploration: str | None = None,
        branch: str | None = None,
    ) -> dict[str, Any]:
        context = {"action": action, "iteration": iteration, "exploration": exploration, "branch": branch}
        return optimus.call(
            "schema", Path(open_project_parts().held.view.path), {k: v for k, v in context.items() if v is not None}
        )

    def operate(branch: str, command: str, request: BranchRequest | RunRequest | ApplyRequest) -> None:
        found = open_project_parts()
        found.branches.require(branch)
        path = Path(found.held.view.path)
        try:
            if isinstance(request, BranchRequest):
                origin = found.iterations.item(request.iteration)
                optimus.call(command, path, request.model_dump())
                found.branches.inherit(request.name, branch, origin.ended_at or origin.started_at)
            else:
                optimus.call(command, path, request.model_dump())
        finally:
            found.branches.refresh()
            found.events.publish("branches", {})

    action_errors = _declared_failures(
        ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.RECORD_REFUSED, optimus=True
    )

    @app.post("/api/project/branches/{branch:path}/branch", responses=action_errors)
    async def new_branch(branch: str, request: BranchRequest) -> None:
        async with open_project_parts().tree_lock:
            await asyncio.to_thread(operate, branch, "branch", request)

    @app.post("/api/project/discard", responses=action_errors)
    async def discard(request: DiscardBranch | DiscardExploration) -> None:
        found = open_project_parts()
        async with found.tree_lock:
            await asyncio.to_thread(optimus.call, "discard", Path(found.held.view.path), request.model_dump())
            await asyncio.to_thread(found.branches.refresh)
            if isinstance(request, DiscardBranch):
                await found.retire(request.branch)
            found.events.publish("branches", {})

    @app.post("/api/project/branches/{branch:path}/run", responses=action_errors)
    def more_samples(branch: str, request: RunRequest) -> None:
        operate(branch, "run", request)

    @app.post("/api/project/branches/{branch:path}/apply", responses=action_errors)
    def apply_choice(branch: str, request: ApplyRequest) -> None:
        operate(branch, "apply", request)

    @app.get(
        "/api/project/branches/{branch:path}/card",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND),
    )
    async def branch_card(branch: str) -> OpenCardView:
        found = await known(branch)
        open_card = await asyncio.to_thread(found.open_cards.view, branch)
        return OpenCardView(open=open_card)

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
        return await asyncio.to_thread((await known(branch)).open_cards.edit, branch, form)

    @app.get(
        "/api/project/branches/{branch:path}/history",
        response_model_exclude_unset=True,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.RECORD_REFUSED, optimus=True
        ),
    )
    async def branch_history(branch: str, page: Annotated[int, Query(ge=1)] = 1) -> HistoryPage:
        """One page of the branch's Iterations and Explorations, newest first as Optimus orders them."""
        found = open_project_parts()

        def read() -> HistoryPage:
            try:
                return found.iterations.page(branch, page)
            except StudioError as error:
                if error.optimus is None or error.optimus.code != "NOT_FOUND":
                    raise
                # The branch is gone: read the list again so the page's re-read no longer lists it.
                found.branches.refresh(required=True)
                raise StudioError(ErrorKind.BRANCH_NOT_FOUND, error.message) from None

        return await asyncio.to_thread(read)

    @app.get(
        "/api/project/items/{identifier}",
        response_model_exclude_unset=True,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.RECORD_REFUSED, optimus=True),
    )
    async def item(identifier: str) -> Iteration | Exploration:
        """One Iteration or Exploration, or an Exploration's try by its own id."""
        return await asyncio.to_thread(open_project_parts().iterations.item, identifier)

    @app.get(
        "/api/project/items/{identifier}/file",
        response_class=Response,
        responses={
            200: {"content": {"*/*": {}}},
            **_declared_failures(
                ErrorKind.NO_PROJECT_OPEN,
                ErrorKind.OUTPUT_NOT_FOUND,
                ErrorKind.OUTPUT_UNREADABLE,
                ErrorKind.RECORD_REFUSED,
                optimus=True,
            ),
        },
    )
    async def item_file(identifier: str, path: str) -> Response:
        """A file inside one of the item's runs' output directories, or its artifact; anything else is refused."""
        content, media_type = await asyncio.to_thread(open_project_parts().iterations.file, identifier, path)
        headers = {"X-Content-Type-Options": "nosniff"}
        # SVG is an image type but can carry script, so only raster images serve inline.
        if not media_type.startswith("image/") or media_type == "image/svg+xml":
            headers["Content-Security-Policy"] = "sandbox"
            headers["Content-Disposition"] = "attachment"
        return Response(content, media_type=media_type, headers=headers)

    @app.post(
        "/api/project/branches/{branch:path}/card/submit",
        status_code=202,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.BRANCH_NOT_FOUND,
            ErrorKind.OPERATION_NOT_OFFERED,
            ErrorKind.NO_OPEN_CARD,
            ErrorKind.RUN_ACTIVE,
            ErrorKind.OPTIMUS_UNAVAILABLE,
            ErrorKind.DRAFT_INVALID,
            ErrorKind.RECORD_REFUSED,
            optimus=True,
        ),
    )
    async def submit(branch: str) -> None:
        await asyncio.to_thread((await known(branch)).open_cards.submit, branch)

    @app.post(
        "/api/project/branches/{branch:path}/card/stop",
        status_code=202,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.NOT_RUNNING),
    )
    async def stop(branch: str) -> None:
        await asyncio.to_thread((await known(branch)).open_cards.stop, branch)

    @app.delete(
        "/api/project/branches/{branch:path}/card",
        status_code=204,
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.CARD_RUNNING),
    )
    async def cancel(branch: str) -> None:
        await asyncio.to_thread((await known(branch)).open_cards.cancel, branch)

    @app.get(
        "/api/project/branches/{branch:path}/thread",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.BRANCH_NOT_FOUND, ErrorKind.THREAD_UNREADABLE
        ),
    )
    async def thread(branch: str) -> ThreadView:
        return await (await known(branch)).threads.of(branch).view()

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
        found = await known(branch)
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
        return await (await known(branch)).threads.of(branch).stop(reply_id)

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
        found = await known(branch)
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
        """`ready`, then `branches` when the branch list, the run or an open card changed (refetch them) and `thread`
        with the branch and revision after each change of a conversation. `retired` clears the removed branch."""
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
