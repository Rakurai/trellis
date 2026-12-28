"""Opening and creating a project: a Git repository whose Main holds `clo/manifest.json`, held by one studio."""

import asyncio
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock, Timeout
from pydantic import BaseModel

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import git_command, git_environment

logger = logging.getLogger("trellis_studio")

LOCK_FILE = "studio.lock"
MANIFEST = "clo/manifest.json"


class ProjectView(BaseModel):
    name: str
    path: str


@dataclass
class HeldProject:
    """An open project and the lock that keeps other studios out of it; release it when the project closes."""

    view: ProjectView
    lock: FileLock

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


def _hold(directory: str, path: Path) -> HeldProject:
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
    return HeldProject(ProjectView(name=path.name, path=str(path)), lock)


def _create(directory: str, start: Callable[[Path, str], None]) -> HeldProject:
    path = _absolute(directory)
    if path.exists() and not path.is_dir():
        raise _invalid(directory, "is not a directory")
    try:
        if path.is_dir() and any(path.iterdir()):
            raise StudioError(
                ErrorKind.DIRECTORY_NOT_EMPTY,
                f"{directory} already contains files. Choose a different directory or stop.",
            )
        path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise _invalid(directory, "cannot be created") from error
    start(path, path.name)
    return _hold(directory, path)


def _open(directory: str) -> HeldProject:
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
    toplevel = subprocess.run(
        git_command(path, "rev-parse", "--show-toplevel"), env=git_environment(), capture_output=True, text=True
    )
    manifest = subprocess.run(
        git_command(path, "cat-file", "-e", f"main:{MANIFEST}"), env=git_environment(), capture_output=True
    )
    if toplevel.returncode != 0 or Path(toplevel.stdout.strip()).resolve() != path or manifest.returncode != 0:
        raise StudioError(
            ErrorKind.NOT_A_TRELLIS_PROJECT,
            f"{directory} is not a Trellis project: it must be the top folder of a Git repository whose main branch "
            f"holds {MANIFEST}. Choose a different directory, or create a project instead.",
        )
    return _hold(directory, path)


async def create_project(directory: str, start: Callable[[Path, str], None]) -> HeldProject:
    """Make the directory, run `clo start` in it through `start`, and hold it, or raise a StudioError."""
    return await asyncio.to_thread(_create, directory, start)


async def open_project(directory: str) -> HeldProject:
    """Open the existing project at an absolute directory and hold its lock, or raise a StudioError."""
    return await asyncio.to_thread(_open, directory)
