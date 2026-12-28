"""Opening and creating a project: a folder Optimus says is a project, held by one studio."""

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock, Timeout
from pydantic import BaseModel

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.optimus import Optimus, StartRequest
from trellis_studio.project_documents import Project

logger = logging.getLogger("trellis_studio")

LOCK_FILE = "studio.lock"


class CreateRequest(BaseModel):
    """What the operator gives to create a project."""

    directory: str
    name: str | None = None
    """The project's name; the folder's name when absent."""
    plugin: str | None = None
    """The plugin to start with; the first one Optimus lists when absent."""
    initial_artifact: str | None = None


class ProjectView(BaseModel):
    name: str
    path: str


@dataclass
class HeldProject:
    """An open project and the lock that keeps other studios out of it; release it when the project closes."""

    view: ProjectView
    lock: FileLock
    project: Project
    """The answer Optimus gave as the project was opened or started: the first the studio knows of its branches."""

    def release(self) -> None:
        self.lock.release()


def state_directory(project: Path) -> Path:
    """Where Trellis keeps its state: `.trellis/` in the project folder."""
    return project / ".trellis"


def _invalid(directory: str, reason: str) -> StudioError:
    return StudioError(ErrorKind.INVALID_DIRECTORY, f"{directory} {reason}. Choose a different directory.")


def _absolute(directory: str) -> Path:
    if not directory or not Path(directory).is_absolute():
        raise _invalid(directory, "is not an absolute path")
    return Path(directory).resolve()


def _unreadable(directory: str) -> StudioError:
    return StudioError(
        ErrorKind.DIRECTORY_UNREADABLE,
        f"{directory} cannot be read by the studio. Fix its permissions, or choose a different directory.",
    )


def _hold(directory: str, path: Path, project: Project) -> HeldProject:
    lock = FileLock(state_directory(path) / LOCK_FILE, timeout=0, thread_local=False)
    try:
        state_directory(path).mkdir(exist_ok=True)
        lock.acquire()
    except Timeout as error:
        raise StudioError(
            ErrorKind.PROJECT_OPEN_ELSEWHERE,
            f"{directory} is open in another studio. Close the project there, or choose a different directory.",
        ) from error
    except OSError as error:
        raise _unreadable(directory) from error
    return HeldProject(ProjectView(name=project.project, path=str(path)), lock, project)


def _create(request: CreateRequest, optimus: Optimus) -> HeldProject:
    path = _absolute(request.directory)
    if path.exists() and not path.is_dir():
        raise _invalid(request.directory, "is not a directory")
    plugin = request.plugin or optimus.plugins()[0]
    try:
        if path.is_dir() and any(path.iterdir()):
            raise StudioError(
                ErrorKind.DIRECTORY_NOT_EMPTY,
                f"{request.directory} already contains files. Choose a different directory or stop.",
            )
        path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise _invalid(request.directory, "cannot be created") from error
    started = StartRequest(
        folder=str(path), name=request.name or path.name, plugin=plugin, initial_artifact=request.initial_artifact
    )
    return _hold(request.directory, path, optimus.start(started))


def _open(directory: str, optimus: Optimus) -> HeldProject:
    path = _absolute(directory)
    if not path.exists():
        raise StudioError(
            ErrorKind.DIRECTORY_MISSING, f"{directory} does not exist. Check the path, or choose a different directory."
        )
    if not path.is_dir():
        raise _invalid(directory, "is not a directory")
    try:
        next(path.iterdir(), None)
    except OSError as error:
        raise _unreadable(directory) from error
    return _hold(directory, path, optimus.status(path))


async def create_project(request: CreateRequest, optimus: Optimus) -> HeldProject:
    """Make the directory, have Optimus start a project in it, and hold it, or raise a StudioError."""
    return await asyncio.to_thread(_create, request, optimus)


async def open_project(directory: str, optimus: Optimus) -> HeldProject:
    """Open the project Optimus finds at an absolute directory and hold its lock, or raise a StudioError."""
    return await asyncio.to_thread(_open, directory, optimus)
