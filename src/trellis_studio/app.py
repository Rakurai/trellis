"""The studio application."""

from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from trellis_studio.loopback import LoopbackOnlyMiddleware


class ProjectView(BaseModel):
    name: str
    path: str


class StudioView(BaseModel):
    project: ProjectView | None
    suggested_directory: str


def create_app() -> FastAPI:
    suggested_directory = str(Path.home() / "trellis-projects" / "my-project")
    app = FastAPI(title="Trellis Studio")
    app.add_middleware(LoopbackOnlyMiddleware)

    @app.get("/api/studio")
    def studio() -> StudioView:
        return StudioView(project=None, suggested_directory=suggested_directory)

    return app
