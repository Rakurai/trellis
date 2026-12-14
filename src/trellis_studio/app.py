"""The studio application."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from trellis_studio.errors import ErrorBody, ErrorKind, ErrorResponse, StudioError
from trellis_studio.loopback import LoopbackOnlyMiddleware
from trellis_studio.project_store import HeldProject, ProjectView, create_project, open_project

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
}


class StudioView(BaseModel):
    project: ProjectView | None
    suggested_directory: str


class CreateProjectRequest(BaseModel):
    directory: str


class OpenProjectRequest(BaseModel):
    directory: str


class Message(BaseModel):
    id: str
    text: str


class ConversationView(BaseModel):
    id: str
    title: str
    messages: list[Message]


def _declared_failures(*kinds: ErrorKind) -> dict[int | str, dict[str, object]]:
    return {status: {"model": ErrorResponse} for status in sorted({_STATUS[kind] for kind in kinds})}


def create_app(web_root: Path = BUILT_WEB_APP, project_path: Path | None = None) -> FastAPI:
    suggested_directory = str(Path.home() / "trellis-projects" / "my-project")
    held: HeldProject | None = None
    opening = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if held is not None:
                held.release()

    app = FastAPI(title="Trellis Studio", lifespan=lifespan)
    app.add_middleware(LoopbackOnlyMiddleware)

    async def hold(operation: str, directory: str, acquire: Callable[[str], Awaitable[HeldProject]]) -> ProjectView:
        """Take a project for this studio, logging the operation once at its start, failure or completion."""
        nonlocal held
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
        logger.info("%s project completed: %s after %.3fs", operation, held.view.path, time.monotonic() - started)
        return held.view

    @app.exception_handler(StudioError)
    def studio_error(_: Request, error: StudioError) -> JSONResponse:
        body = ErrorResponse(error=ErrorBody(kind=error.kind, message=error.message))
        return JSONResponse(body.model_dump(mode="json"), status_code=_STATUS[error.kind])

    @app.get("/api/studio")
    def studio() -> StudioView:
        return StudioView(project=held.view if held else None, suggested_directory=suggested_directory)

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

    if (web_root / "index.html").is_file():
        _serve_web_app(app, web_root.resolve())

    return app


def _serve_web_app(app: FastAPI, web_root: Path) -> None:
    """Serve the built assets, falling back to index.html for client-side routes. API paths never fall back."""

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)
        asset = (web_root / path).resolve()
        if asset.is_file() and asset.is_relative_to(web_root):
            return FileResponse(asset)
        return FileResponse(web_root / "index.html")
