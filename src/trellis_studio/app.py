"""The studio application."""

import asyncio
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from trellis_studio.errors import ErrorBody, ErrorKind, ErrorResponse, StudioError
from trellis_studio.loopback import LoopbackOnlyMiddleware
from trellis_studio.project_store import ProjectView, create_project

BUILT_WEB_APP = Path(__file__).resolve().parents[2] / "web" / "dist"

_STATUS = {
    ErrorKind.DIRECTORY_NOT_EMPTY: 409,
    ErrorKind.PROJECT_ALREADY_OPEN: 409,
    ErrorKind.NO_PROJECT_OPEN: 409,
    ErrorKind.INVALID_DIRECTORY: 422,
    ErrorKind.PROJECT_CREATION_FAILED: 500,
}


class StudioView(BaseModel):
    project: ProjectView | None
    suggested_directory: str


class CreateProjectRequest(BaseModel):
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


def create_app(web_root: Path = BUILT_WEB_APP) -> FastAPI:
    suggested_directory = str(Path.home() / "trellis-projects" / "my-project")
    app = FastAPI(title="Trellis Studio")
    app.add_middleware(LoopbackOnlyMiddleware)
    open_project: ProjectView | None = None
    creation = asyncio.Lock()

    @app.exception_handler(StudioError)
    def studio_error(_: Request, error: StudioError) -> JSONResponse:
        body = ErrorResponse(error=ErrorBody(kind=error.kind, message=error.message))
        return JSONResponse(body.model_dump(mode="json"), status_code=_STATUS[error.kind])

    @app.get("/api/studio")
    def studio() -> StudioView:
        return StudioView(project=open_project, suggested_directory=suggested_directory)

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
        nonlocal open_project
        async with creation:
            if open_project is not None:
                raise StudioError(ErrorKind.PROJECT_ALREADY_OPEN, "A project is already open.")
            open_project = await create_project(request.directory)
            return open_project

    @app.get(
        "/api/project/conversations/integration",
        responses=_declared_failures(ErrorKind.NO_PROJECT_OPEN),
    )
    def integration_conversation() -> ConversationView:
        if open_project is None:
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
