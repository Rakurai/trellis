"""Loopback API. Mutations acknowledge accepted work independently of projection."""

import asyncio
import logging
import os
import re
import tempfile
import traceback
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, BinaryIO

import httpx
from fastapi import FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from filelock import Timeout
from loam.adapter import MediaFacts, MediaFrameError
from loam.client import Client, Refused
from loam.reader import Reader, ReaderError
from sse_starlette import EventSourceResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import Message as ASGIMessage
from starlette.types import Receive, Scope
from starlette.types import Send as ASGISend

from trellis_studio.activity import Feed, Message
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.api import (
    Ack,
    Action,
    ApiFailure,
    Directories,
    DirectoryEntry,
    RecentProject,
    ScalarFields,
    Send,
    StudioState,
    Upload,
    UploadedWorkflow,
    WorkflowFile,
    WorkflowListing,
    field_path,
)
from trellis_studio.attachments import PNG_SIGNATURE
from trellis_studio.comfyui import project_settings
from trellis_studio.drafts import wire_controls
from trellis_studio.errors import InvalidAction, StudioError
from trellis_studio.last_project import (
    forget_recent_project,
    read_last_project,
    read_recent_projects,
    write_last_project,
)
from trellis_studio.loopback import LoopbackOnlyMiddleware
from trellis_studio.media import TRANSIENT_ISSUES, verified_still
from trellis_studio.searches import OptimusFailure
from trellis_studio.settings import Settings, read_settings
from trellis_studio.studio import Studio
from trellis_studio.tabs import IndexProblem
from trellis_studio.workflow_files import StaleWorkflow, capture, list_workflows, retained_source
from trellis_studio.workspaces import WorkspaceError

BUILT_WEB_APP = Path(__file__).resolve().parents[2] / "web" / "dist"
Json = dict[str, Any]
logger = logging.getLogger("trellis_studio.api")
FAILURES: dict[int | str, dict[str, Any]] = {
    code: {"model": ApiFailure} for code in [404, 409, 422, 500, 502, 503, 504]
}


def failure(code: int, message: str, ref: str | None = None) -> JSONResponse:
    return JSONResponse({"errors": [{"field": "studio", "message": message}], "correlation_id": ref}, code)


def report(exc: Exception, operation: str) -> str:
    """Record traceback locations, never exception arguments, submitted data or locals."""
    ref = uuid.uuid4().hex[:12]
    frames = " > ".join(f"{Path(f.filename).name}:{f.lineno}:{f.name}" for f in traceback.extract_tb(exc.__traceback__))
    logger.error("Studio %s failed [%s] %s %s", operation, ref, type(exc).__name__, frames)
    return ref


def recent_views(home: Path) -> list[RecentProject]:
    """Omit absent projects without changing the stored paths."""
    projects = []
    for path in read_recent_projects(home):
        try:
            name = Reader(path).project.name
        except (ReaderError, OSError):
            continue
        else:
            projects.append(RecentProject(path=path, name=name, available=True))
    return projects


def list_directories(path: Path) -> Directories:
    """The visible subdirectories of a local directory, marking those that already hold a project."""
    if not path.is_dir():
        raise InvalidAction(f"{path} is not a directory.")
    try:
        children = sorted(
            (child for child in path.iterdir() if not child.name.startswith(".") and child.is_dir()),
            key=lambda child: child.name.casefold(),
        )
    except OSError as exc:
        raise InvalidAction(f"{path} cannot be listed ({exc.strerror or type(exc).__name__}).") from exc
    entries = [
        DirectoryEntry(name=child.name, path=str(child), project=(child / "project.json").is_file())
        for child in children
    ]
    return Directories(path=str(path), parent=None if path.parent == path else str(path.parent), entries=entries)


def seed_integers(args: Json) -> None:
    """Only declared randomness starts use a decimal transport. Patches preserve JSON types."""
    for section in ("draft", "mandate"):
        value = args.get(section)
        if not value:
            continue
        for owner in (value, value.get("review") or {}, value.get("lock") or {}):
            if "controls" in owner:
                owner["controls"] = wire_controls(owner["controls"])
            if "prior_controls" in owner:
                owner["prior_controls"] = wire_controls(owner["prior_controls"])


UPLOAD_LIMIT = 64 * 1024 * 1024


class RequestFaults(BaseHTTPMiddleware):
    """Pass SSE directly to the socket so its write timeout covers slow browsers."""

    async def __call__(self, scope: Scope, receive: Receive, send: ASGISend) -> None:
        if scope["type"] == "http" and scope["path"] == "/api/upload":
            incoming = receive
            remaining = UPLOAD_LIMIT + 64 * 1024  # multipart framing

            async def bounded() -> ASGIMessage:
                nonlocal remaining
                chunk = await incoming()
                remaining -= len(chunk.get("body", b""))
                if remaining < 0:
                    raise HTTPException(413, "Upload exceeds the 64 MiB limit.")
                return chunk

            await self.app(scope, bounded, send)
            return
        if scope["type"] == "http" and scope["path"] == "/api/activity":
            await self.app(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


class ActivityStream(EventSourceResponse):
    media_type = "text/event-stream"


def create_app(
    web_root: Path = BUILT_WEB_APP,
    *,
    project_path: Path | None = None,
    agent: AgentRuntime | None = None,
    settings: Settings | None = None,
    home: Path | None = None,
) -> FastAPI:
    prefs = home or Path(os.getenv("TRELLIS_HOME", str(Path.home())))
    config = settings or read_settings()
    project_root = config.project_root or prefs / "Trellis"
    workflow_dir = config.workflow_dir
    if workflow_dir is None and config.comfyui:
        workflow_dir = config.comfyui / "user" / "default" / "workflows"
    client = Client()
    mutations = asyncio.Lock()
    studio: Studio | None = None
    preparing: Path | None = None
    problem = ""
    feed = Feed(empty=True)

    async def switch(path: Path) -> None:
        nonlocal studio, problem, feed
        if studio and studio.root == path:
            return
        new = await asyncio.to_thread(Studio, path, client, None if config.missing else agent, config)
        old, studio = studio, new
        feed.disconnect_all()
        feed = new.feed
        feed.start(client, new.project)
        new.comfyui.open()
        problem = ""
        if old:
            await old.close()
        await asyncio.to_thread(write_last_project, prefs, str(path))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        nonlocal problem
        initial = project_path or read_last_project(prefs)
        if initial and (project_path is not None or (Path(initial) / "project.json").is_file()):
            try:
                await switch(await asyncio.to_thread(Path(initial).resolve))
            except (ReaderError, IndexProblem, OSError, Timeout) as exc:
                problem = f"Could not reopen {initial}. {exc}"
        yield
        feed.disconnect_all()
        if studio:
            await studio.close()

    app = FastAPI(lifespan=lifespan, responses=FAILURES)

    async def faults(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        try:
            return await call_next(request)
        except Exception as exc:
            ref = report(exc, request.method)
            return failure(500, f"Unexpected Studio error [{ref}]. Refresh project history before retrying.", ref)

    app.add_middleware(RequestFaults, dispatch=faults)
    app.add_middleware(LoopbackOnlyMiddleware)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {"errors": [{"field": field_path(e["loc"]), "message": e["msg"]} for e in exc.errors()]}, 422
        )

    async def expected(request: Request, exc: Exception) -> JSONResponse:
        if isinstance(exc, StaleWorkflow):
            return JSONResponse({"errors": [{"field": "workflow.version", "message": str(exc)}]}, 422)
        if isinstance(exc, Refused):
            return JSONResponse(
                {
                    "errors": [
                        dict(field=re.sub(r"\[(\d+)\]", r".\1", e["field"]), message=e["message"]) for e in exc.errors
                    ]
                },
                422,
            )
        if isinstance(exc, Timeout):
            return failure(409, "Another Studio has this project open.")
        if isinstance(exc, httpx.HTTPError):
            ref = report(exc, "Loam request")
            if isinstance(exc, httpx.TimeoutException):
                return failure(504, f"Loam timed out [{ref}]. Check project history before resubmitting.", ref)
            if isinstance(exc, httpx.ConnectError):
                return failure(503, f"Loam unavailable [{ref}].", ref)
            return failure(502, f"Loam request failed [{ref}]. Check project history before resubmitting.", ref)
        if isinstance(exc, OptimusFailure):
            return failure(502, str(exc))
        if isinstance(exc, IndexProblem):
            return failure(409, str(exc))
        return failure(422, str(exc))

    for error in (
        ReaderError,
        InvalidAction,
        OptimusFailure,
        StudioError,
        WorkspaceError,
        IndexProblem,
        Timeout,
        Refused,
        httpx.HTTPError,
    ):
        app.add_exception_handler(error, expected)

    def opened(project: str | None = None) -> Studio:
        current = studio
        if current is None or (project is not None and project != current.project):
            raise InvalidAction("The selected project changed. Refresh the Studio.")
        return current

    @app.get(
        "/api/activity",
        response_class=ActivityStream,
        responses={200: {"model": Message, "content": {"text/event-stream": {"schema": {"type": "object"}}}}},
    )
    async def activity() -> ActivityStream:
        """One named SSE message per JSON value, starting with a complete snapshot."""
        return ActivityStream(feed.stream(), send_timeout=3, ping=10)

    @app.get("/api/state", response_model_exclude_unset=True)
    async def state() -> StudioState:
        selected = studio
        data: Json = dict(
            project=None,
            preparing_workflow=selected is not None and selected.root == preparing,
            adapters=[],
            description={},
            limits={},
            suggested_directory=str(project_root),
            recent_projects=[view.model_dump() for view in await asyncio.to_thread(recent_views, prefs)],
            tabs=[],
            active=None,
            changes=[],
            activity=[],
            workspaces=[],
            optimus=None,
            agent=agent is not None and not config.missing,
            service=False,
            errors=[problem] if problem else [],
        )
        try:
            status = await client.status()
            data["service"] = status["ready"]
            adapters = [a["name"] for a in status["adapters"] if "error" not in a]
            data["adapters"] = adapters
            data["errors"].extend(a["error"] for a in status["adapters"] if "error" in a)
            data["limits"] = await client.limits()
            if adapters:
                data["description"] = await client.describe(selected.adapter if selected else adapters[0])
        except (Refused, httpx.HTTPError) as exc:
            data["service"] = False
            data["errors"].append(f"Loam unavailable ({type(exc).__name__}). Showing saved evidence.")
        if selected:
            await selected.update(data)
        if studio is not selected:
            raise InvalidAction("Project changed during refresh.")
        return StudioState.model_validate(data)

    async def check_seconds(seconds: object) -> None:
        if seconds is None:
            return
        ceiling = (await client.limits()).get("ceilings", {}).get("seconds")
        if (
            isinstance(seconds, bool)
            or not isinstance(seconds, int | float)
            or seconds <= 0
            or (ceiling is not None and seconds > ceiling)
        ):
            raise InvalidAction("Choose a positive request time within the service limit.")

    async def mutate(action: str, args: Json) -> Ack:
        nonlocal studio, feed, problem, preparing
        identifier = None
        if action in ("open_project", "create"):
            path = await asyncio.to_thread(lambda: Path(args["path"]).expanduser().resolve())
            workflow = None
            if action == "create":
                if raw := args.get("workflow"):
                    selection = UploadedWorkflow(**raw) if "content" in raw else WorkflowFile(**raw)
                    workflow = await asyncio.to_thread(capture, selection, workflow_dir)
                await check_seconds(args.get("defaults", {}).get("trellis_request_seconds"))
                described = await client.describe(args["adapter"])
                uses_comfyui = "comfyui_url" in described.get("settings", {})
                own = await asyncio.to_thread(project_settings, path, {}) if uses_comfyui else {}
                await client.create(str(path), args["name"], args["adapter"], own, args.get("defaults", {}))
            # Refreshes may see the new project before its initial draft is ready.
            preparing = path if workflow else None
            try:
                await switch(path)
                if workflow:
                    project = opened(str(path))
                    project.drafts.defaults = args.get("defaults", {})
                    try:
                        saved = await asyncio.to_thread(workflow.retain, path)
                    except (OSError, StudioError):
                        problem = "Project created. Could not save the workflow. Choose Import workflow to try again."
                    else:
                        await project.drafts.prepare(project.tabs.active, {"path": saved})
            finally:
                preparing = None
        elif action == "project_defaults":
            project = opened(args["project"])
            await check_seconds(args.get("seconds"))
            defaults = await asyncio.to_thread(lambda: Reader(project.root).project.defaults)
            key = "samples" if "samples" in defaults and "count" not in defaults else "count"
            defaults[key] = args["count"]
            if args.get("seconds") is None:
                defaults.pop("trellis_request_seconds", None)
            else:
                defaults["trellis_request_seconds"] = args["seconds"]
            await client.update(project.project, defaults=defaults)
            project.drafts.defaults = defaults
        elif action == "forget_recent":
            await asyncio.to_thread(forget_recent_project, prefs, args["path"])
        elif action == "close_project":
            previous = opened(args["project"])
            studio = None
            feed = Feed(empty=True)
            await previous.close()
        else:
            current = opened(args["project"])
            if action == "prepare" and args.get("path"):
                draft = current.tabs.get(args["tab"])["draft"] if args.get("draft_id") else None
                workspace = draft.get("workspace") if draft else args.get("workspace")
                if not workspace:
                    source = WorkflowFile(path=args["path"], version=args.get("version"))
                    args["path"] = await asyncio.to_thread(retained_source, current.root, source, workflow_dir)
            seed_integers(args)
            identifier = await current.act(action, args)
            if action == "save":
                tab = current.tabs.get(args["tab"])
                draft = tab["draft"]
                return Ack(
                    action=action,
                    id=identifier,
                    draft_id=draft["draft_id"],
                    revision=draft["revision"],
                    failed_inputs=tab["failed_inputs"],
                    failed_overrides=tab["failed_overrides"],
                )
        return Ack(action=action, id=identifier, draft_id=None, revision=None)

    @app.get("/api/workflows")
    def workflows(path: str = "") -> WorkflowListing:
        return list_workflows(workflow_dir, path)

    @app.get("/api/directories")
    def directories(path: str = "") -> Directories:
        """Browse local directories for the project chooser. Only loopback callers reach this."""
        start = Path(path).expanduser() if path else (project_root if project_root.is_dir() else prefs)
        return list_directories(start.resolve())

    @app.post("/api/action", response_model_exclude_unset=True)
    async def act(body: Action) -> Ack:
        if isinstance(body, Send):
            async with mutations:
                await opened(body.project).send(body)
            return Ack(action=body.action, id=None, draft_id=None, revision=None)
        args = body.model_dump(mode="json", exclude_unset=True, by_alias=True)
        if body.action in ("stop", "stop_search", "stop_reply"):
            return await mutate(body.action, args)
        async with mutations:
            return await mutate(body.action, args)

    @app.get("/api/uploads")
    async def uploads(project: str) -> list[Upload]:
        owner = opened(project)
        files = await asyncio.to_thread(owner.attachments.uploads)
        # The picker is explicit. Never inspect the input directory during project open or refresh.
        for index, item in enumerate(files):
            if item.media_type.startswith(("image/", "video/")):
                facts = await owner.media.inspect(await asyncio.to_thread(owner.attachments.file, item.id))
                files[index] = item.model_copy(update={"media": facts})
        return files

    async def chunks(file: BinaryIO, signature: bytes) -> AsyncIterator[bytes]:
        yield signature
        while chunk := await asyncio.to_thread(file.read, 1024 * 1024):
            yield chunk

    async def publish_input(
        owner: Studio,
        request: Request,
        stream: AsyncIterator[bytes],
        name: str,
        *,
        media_only: bool = False,
        still_only: bool = False,
    ) -> Upload:
        store = owner.attachments
        with tempfile.NamedTemporaryFile(dir=owner.root, prefix=".upload-", suffix=".part") as staged:
            path = Path(staged.name)
            large = False
            signature = b""
            async for chunk in stream:
                if len(signature) < len(PNG_SIGNATURE):
                    signature += chunk[: len(PNG_SIGNATURE) - len(signature)]
                if not large and staged.tell() + len(chunk) > UPLOAD_LIMIT:
                    if not (still_only or media_only):
                        raise HTTPException(413, "Upload exceeds the 64 MiB limit.")
                    remaining = UPLOAD_LIMIT - staged.tell()
                    await asyncio.to_thread(staged.write, chunk[:remaining])
                    await asyncio.to_thread(staged.flush)
                    if not await asyncio.to_thread(verified_still, path, complete=False):
                        raise HTTPException(413, "Only still images may exceed 64 MiB.")
                    large = True
                    chunk = chunk[remaining:]
                await asyncio.to_thread(staged.write, chunk)
            await asyncio.to_thread(staged.flush)
            if (large or still_only) and not await asyncio.to_thread(verified_still, path, complete=True):
                raise HTTPException(415, "Choose a decodable still image.")
            facts = await owner.media.inspect(path)
            if facts.issue in TRANSIENT_ISSUES:
                raise HTTPException(
                    503, "Inspection temporarily unavailable. Retry the upload.", headers={"Retry-After": "1"}
                )
            if (large or still_only) and facts.kind != "image":
                raise HTTPException(415, "Choose a still image.")
            verified = facts.media_type if facts.media_type.startswith(("image/", "video/")) else None
            destination = await asyncio.to_thread(
                store.destination, name, signature, media_only=media_only, verified_type=verified
            )
            if await request.is_disconnected():
                raise InvalidAction("Upload was interrupted.")
            async with mutations:
                if opened(owner.project) is not owner:
                    raise InvalidAction("The selected project changed. Choose the file again.")
                published = await asyncio.to_thread(store.publish, path, destination, name)
                if published.media_type.startswith(("image/", "video/")):
                    return published.model_copy(update={"media": facts})
                return published

    @app.post("/api/upload")
    async def upload(request: Request, file: UploadFile, project: str = Form()) -> Upload:
        owner = opened(project)
        signature = await file.read(len(PNG_SIGNATURE))
        return await publish_input(owner, request, chunks(file.file, signature), file.filename or "")

    @app.post(
        "/api/upload-still",
        openapi_extra={
            "requestBody": {"required": True, "content": {"*/*": {"schema": {"type": "string", "format": "binary"}}}}
        },
    )
    async def upload_still(request: Request, project: str, name: str) -> Upload:
        """Stream large stills directly to project scratch, without a second multipart spool."""
        return await publish_input(opened(project), request, request.stream(), name, still_only=True)

    @app.post("/api/import-input")
    async def import_input(request: Request, project: str, path: str) -> Upload:
        """Import a retained external or legacy original on explicit operator request."""
        owner = opened(project)
        source = owner.file(path)
        if not source.is_file() or source.is_symlink():
            raise InvalidAction("Choose an existing file.")
        if source.is_relative_to(owner.root / "comfy/input") or source.is_relative_to(owner.root / "comfy/output"):
            raise InvalidAction("This file is already shared with ComfyUI.")
        with source.open("rb") as stream:
            signature = await asyncio.to_thread(stream.read, len(PNG_SIGNATURE))
            return await publish_input(owner, request, chunks(stream, signature), source.name, media_only=True)

    @app.get("/api/scalars")
    async def scalars(project: str, change: str) -> ScalarFields:
        from trellis_studio.bindings import scalar_fields

        return await scalar_fields(opened(project).root, change)

    def original(owner: Studio, path: str) -> Path:
        file = owner.file(path)
        if not file.is_file():
            raise HTTPException(404, "File unavailable")
        return file

    @app.get("/api/media")
    async def media(path: str, project: str) -> MediaFacts:
        owner = opened(project)
        return await owner.media.inspect(await asyncio.to_thread(original, owner, path))

    @app.get("/api/poster")
    async def poster(path: str, project: str) -> Response:
        owner = opened(project)
        file = await asyncio.to_thread(original, owner, path)
        try:
            frame = await owner.media.poster(file)
        except ValueError as exc:
            if isinstance(exc, MediaFrameError) and exc.issue in TRANSIENT_ISSUES:
                raise HTTPException(503, str(exc), headers={"Retry-After": "1"}) from exc
            raise HTTPException(404, "No poster available") from exc
        return Response(frame.content, media_type=frame.media_type, headers={"Cache-Control": "private, no-store"})

    @app.get("/api/file")
    async def document(path: str, project: str, download: bool = False, still: bool = False) -> FileResponse:
        owner = opened(project)
        file = await asyncio.to_thread(original, owner, path)
        media_type = "application/octet-stream"
        if not download:
            facts = await owner.media.inspect(file)
            if facts.issue in TRANSIENT_ISSUES:
                raise HTTPException(503, facts.reason, headers={"Retry-After": "1"})
            if still and (facts.kind != "image" or facts.issue):
                raise HTTPException(415, "No still image available.")
            if facts.kind in {"image", "video"} and facts.issue is None:
                media_type = facts.media_type
        return FileResponse(
            file,
            media_type=media_type,
            filename=file.name,
            content_disposition_type="attachment" if media_type == "application/octet-stream" else "inline",
            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
        )

    if (web_root / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_root, html=True))
    return app
