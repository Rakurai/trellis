"""The studio application."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from trellis_studio.agent.runtime import AgentRuntime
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
    state_directory,
)
from trellis_studio.references import MAX_BYTES, ReferenceStore, ReferenceView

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
    ErrorKind.REFERENCE_INVALID: 422,
    ErrorKind.REFERENCE_TOO_LARGE: 413,
    ErrorKind.REFERENCE_NOT_FOUND: 404,
    ErrorKind.REFERENCE_UNREADABLE: 500,
}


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


class ReferenceList(BaseModel):
    references: list[ReferenceView]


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
    web_root: Path = BUILT_WEB_APP, project_path: Path | None = None, agent: AgentRuntime | None = None
) -> FastAPI:
    """`agent` is the Studio Agent runtime wired by the caller; None means no runtime is available."""
    suggested_directory = str(Path.home() / "trellis-projects" / "my-project")
    home = Path.home()
    held: HeldProject | None = None
    references: ReferenceStore | None = None
    open_failure: ErrorBody | None = None
    opening = asyncio.Lock()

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
        nonlocal held, references, open_failure
        started = time.monotonic()
        logger.info("%s project started: %s", operation, directory)
        try:
            async with opening:
                if held is not None:
                    raise StudioError(ErrorKind.PROJECT_ALREADY_OPEN, "A project is already open.")
                held = await acquire(directory)
                references = ReferenceStore(state_directory(Path(held.view.path)) / "references")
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

    def open_references() -> ReferenceStore:
        if references is None:
            raise StudioError(ErrorKind.NO_PROJECT_OPEN, "No project is open.")
        return references

    @app.post(
        "/api/project/references",
        status_code=201,
        responses=_declared_failures(
            ErrorKind.NO_PROJECT_OPEN, ErrorKind.REFERENCE_INVALID, ErrorKind.REFERENCE_TOO_LARGE
        ),
    )
    async def attach_reference(file: UploadFile, purpose: Annotated[str, Form()]) -> ReferenceView:
        store = open_references()
        content = await file.read(MAX_BYTES + 1)
        return await store.attach(purpose, file.filename or "", content)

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
