"""Loopback API for one open Studio."""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from filelock import Timeout
from loam.client import Client, Refused
from loam.reader import ReaderError

from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.errors import StudioError
from trellis_studio.last_project import read_last_project, write_last_project
from trellis_studio.loopback import LoopbackOnlyMiddleware
from trellis_studio.settings import Settings, read_settings
from trellis_studio.studio import Studio

BUILT_WEB_APP = Path(__file__).resolve().parents[2] / "web" / "dist"
Json = dict[str, Any]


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
    client = Client()
    lock = asyncio.Lock()
    studio: Studio | None = None
    problem = ""

    async def switch(path: Path) -> None:
        nonlocal studio, problem
        problem = ""
        if studio and studio.root == path:
            return
        new = Studio(path, client, None if config.missing else agent, config.clo)
        if studio:
            await studio.close()
        studio = new
        write_last_project(prefs, str(path))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        nonlocal problem
        initial = project_path or read_last_project(prefs)
        if initial:
            try:
                await switch(await asyncio.to_thread(Path(initial).resolve))
            except (ReaderError, ValueError, OSError, Timeout) as exc:
                problem = f"Could not reopen {initial}. {exc}"
        yield
        if studio:
            await studio.close()

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(LoopbackOnlyMiddleware)

    async def fail(request: Request, exc: Exception) -> JSONResponse:
        message = "Another Studio has this project open." if isinstance(exc, Timeout) else str(exc)
        errors = exc.errors if isinstance(exc, Refused) else [{"field": "studio", "message": message}]
        return JSONResponse({"errors": errors}, 422)

    for failure in (ReaderError, ValueError, OSError, Timeout, KeyError, StudioError, httpx.HTTPError):
        app.add_exception_handler(failure, fail)

    async def snapshot() -> Json:
        state: Json = dict(
            project=None,
            adapters=[],
            description={},
            limits={},
            suggested_directory=str(prefs / "Projects"),
            tabs=[],
            active=None,
            changes=[],
            activity=[],
            workspaces=[],
            agent=agent is not None and not config.missing,
            service=False,
            errors=[problem] if problem else [],
        )
        try:
            status = await client.status()
            state["service"] = status["ready"]
            state["adapters"] = [a["name"] for a in status["adapters"] if "error" not in a]
            state["errors"].extend(a["error"] for a in status["adapters"] if "error" in a)
            state["limits"] = await client.limits()
            if state["adapters"]:
                adapter = studio.snapshot.get("project", {}).get("adapter") if studio else None
                state["description"] = await client.describe(adapter or state["adapters"][0])
        except (Refused, httpx.HTTPError) as exc:
            state["errors"].append(f"Loam unavailable. {exc}")
        if studio:
            await studio.update(state)
        return state

    def opened() -> Studio:
        if studio is None:
            raise ValueError("Open a project first.")
        return studio

    @app.get("/api/state")
    async def state() -> Json:
        async with lock:
            return await snapshot()

    @app.post("/api/action")
    async def act(args: Json) -> Json:
        nonlocal studio
        async with lock:
            action = args["action"]
            if action == "close_project":
                await opened().close()
                studio = None
            elif action in ("open_project", "create"):
                path = await asyncio.to_thread(lambda: Path(args["path"]).expanduser().resolve())
                if action == "create":
                    await client.create(str(path), args["name"], args["adapter"], args["settings"], args["defaults"])
                await switch(path)
            else:
                await opened().act(action, args)
            return await snapshot()

    @app.post("/api/upload")
    async def upload(file: UploadFile) -> Json:
        store = opened().attachments
        item = store.save(file.filename or "", await file.read())
        return dict(item.model_dump(), path=str(store.file(item.id)))

    @app.get("/api/file")
    def document(path: str) -> FileResponse:
        file = opened().file(path)
        if not file.is_file():
            raise HTTPException(404, "File unavailable")
        return FileResponse(file)

    if (web_root / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_root, html=True))
    return app
