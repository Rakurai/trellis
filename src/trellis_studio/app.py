"""The studio application."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from trellis_studio.approval import ApprovalService, AttemptView
from trellis_studio.comfyui import ComfyUIInspector, WorkflowInspector, address_from_environment
from trellis_studio.engine_adapter import EngineAdapter
from trellis_studio.errors import ErrorBody, ErrorKind, ErrorResponse, StudioError
from trellis_studio.last_project import read_last_project, write_last_project
from trellis_studio.loopback import LoopbackOnlyMiddleware
from trellis_studio.project_store import (
    LOCATIONS,
    HeldProject,
    ProjectView,
    create_project,
    open_project,
    record_location,
)
from trellis_studio.run_config import RunConfigView

logger = logging.getLogger("trellis_studio")

BUILT_WEB_APP = Path(__file__).resolve().parents[2] / "web" / "dist"

_STATUS = {
    ErrorKind.DIRECTORY_NOT_EMPTY: 409,
    ErrorKind.PROJECT_ALREADY_OPEN: 409,
    ErrorKind.NO_PROJECT_OPEN: 409,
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
    ErrorKind.OUTPUT_CAPACITY_EXCEEDED: 422,
    ErrorKind.VERSION_NOT_CURRENT: 409,
    ErrorKind.BRANCH_HAS_ACTIVE_ATTEMPT: 409,
    ErrorKind.ATTEMPT_NOT_FOUND: 404,
    ErrorKind.ENGINE_UNAVAILABLE: 502,
    ErrorKind.COMFYUI_UNREACHABLE: 502,
    ErrorKind.ENGINE_REPORT_MALFORMED: 502,
    ErrorKind.OUTPUT_NOT_FOUND: 404,
}

DEFAULT_ENGINE_COMMAND = ("clo",)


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


class Message(BaseModel):
    id: str
    text: str


class ConversationView(BaseModel):
    id: str
    title: str
    messages: list[Message]


def _declared_failures(*kinds: ErrorKind) -> dict[int | str, dict[str, object]]:
    return {status: {"model": ErrorResponse} for status in sorted({_STATUS[kind] for kind in kinds})}


def create_app(
    web_root: Path = BUILT_WEB_APP,
    project_path: Path | None = None,
    engine_command: Sequence[str] | None = None,
    workflow_inspector: WorkflowInspector | None = None,
) -> FastAPI:
    if workflow_inspector is None:
        workflow_inspector = ComfyUIInspector(address_from_environment())
    suggested_directory = str(Path.home() / "trellis-projects" / "my-project")
    home = Path.home()
    held: HeldProject | None = None
    open_failure: ErrorBody | None = None
    opening = asyncio.Lock()
    approvals: ApprovalService | None = None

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
            if held is not None:
                held.release()

    app = FastAPI(title="Trellis Studio", lifespan=lifespan)
    app.add_middleware(LoopbackOnlyMiddleware)

    async def hold(operation: str, directory: str, acquire: Callable[[str], Awaitable[HeldProject]]) -> ProjectView:
        """Take a project for this studio, logging the operation once at its start, failure or completion."""
        nonlocal held, open_failure
        started = time.monotonic()
        logger.info("%s project started: %s", operation, directory)
        try:
            async with opening:
                if held is not None:
                    raise StudioError(ErrorKind.PROJECT_ALREADY_OPEN, "A project is already open.")
                held = await acquire(directory)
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
        return held.view

    def approval_service() -> ApprovalService:
        nonlocal approvals
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        if approvals is None:
            adapter = EngineAdapter(engine_command or DEFAULT_ENGINE_COMMAND)
            approvals = ApprovalService(held, adapter, workflow_inspector)
        return approvals

    @app.exception_handler(StudioError)
    def studio_error(_: Request, error: StudioError) -> JSONResponse:
        body = ErrorResponse(error=ErrorBody(kind=error.kind, message=error.message))
        return JSONResponse(body.model_dump(mode="json"), status_code=_STATUS[error.kind])

    @app.get("/api/studio")
    def studio() -> StudioView:
        return StudioView(
            project=held.view if held else None,
            location=held.location if held else None,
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

    @app.get(
        "/api/project/conversations/integration",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN),
    )
    def integration_conversation() -> ConversationView:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return ConversationView(id="integration", title="Integration", messages=[])

    @app.put(
        "/api/project/location",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.LOCATION_NOT_FOUND),
    )
    async def view_location(request: LocationRequest) -> LocationView:
        if held is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        if request.location not in LOCATIONS:
            raise StudioError(ErrorKind.LOCATION_NOT_FOUND, f"There is no location named {request.location}.")
        await record_location(held, request.location)
        return LocationView(location=request.location)

    @app.get(
        "/api/project/run-config",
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
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN,
            ErrorKind.RUN_CONFIG_MISSING,
            ErrorKind.RUN_CONFIG_INVALID,
            ErrorKind.RUN_CONFIG_INCOMPLETE,
            ErrorKind.OUTPUT_CAPACITY_EXCEEDED,
            ErrorKind.VERSION_NOT_CURRENT,
            ErrorKind.BRANCH_HAS_ACTIVE_ATTEMPT,
            ErrorKind.ENGINE_UNAVAILABLE,
            ErrorKind.COMFYUI_UNREACHABLE,
            ErrorKind.ENGINE_REPORT_MALFORMED,
        ),
    )
    async def approve(request: ApprovalRequest) -> AttemptView:
        return await approval_service().approve(request.version)

    @app.get(
        "/api/project/attempts/{attempt_id}",
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.ATTEMPT_NOT_FOUND, ErrorKind.ENGINE_REPORT_MALFORMED
        ),
    )
    async def attempt(attempt_id: str) -> AttemptView:
        return await approval_service().attempt(attempt_id)

    @app.get(
        "/api/project/attempts/{attempt_id}/outputs/{slot_id}/image",
        response_class=Response,
        responses={
            200: {"content": {"image/png": {}}},
            **_declared_failures(ErrorKind.NO_PROJECT_OPEN, ErrorKind.ATTEMPT_NOT_FOUND, ErrorKind.OUTPUT_NOT_FOUND),
        },
    )
    async def output_image(attempt_id: str, slot_id: str) -> Response:
        return Response(await approval_service().output_image(attempt_id, slot_id), media_type="image/png")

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
