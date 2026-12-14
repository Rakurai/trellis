"""The project-store boundary: every Git operation and project-file write happens here."""

import asyncio
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from filelock import FileLock, Timeout
from pydantic import BaseModel, ValidationError

from trellis_studio.errors import ErrorKind, StudioError

MARKER_FILE = "trellis-project.json"
LOCK_FILE = "trellis-studio.lock"
_IDENTITY = ("-c", "user.name=Trellis", "-c", "user.email=trellis@localhost")


class ProjectMarker(BaseModel):
    format: Literal[1]


class EmptyMain(BaseModel):
    kind: Literal["empty"] = "empty"
    revision_count: Literal[0] = 0


class ProjectView(BaseModel):
    name: str
    path: str
    main: EmptyMain


def _git_environment() -> dict[str, str]:
    """The process environment minus every Git variable, so user configuration cannot reach Git."""
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    return environment


@dataclass
class HeldProject:
    """An open project and the lock that keeps other studios out of it; release it when the project closes."""

    view: ProjectView
    lock: FileLock

    def release(self) -> None:
        self.lock.release()


def _git_command(directory: Path, *args: str) -> list[str]:
    return [
        "git",
        "-C",
        str(directory),
        *_IDENTITY,
        "-c",
        "commit.gpgsign=false",
        "-c",
        f"core.hooksPath={os.devnull}",
        *args,
    ]


def _git(directory: Path, *args: str) -> None:
    subprocess.run(_git_command(directory, *args), env=_git_environment(), capture_output=True, check=True)


def _invalid(directory: str, reason: str) -> StudioError:
    return StudioError(ErrorKind.INVALID_DIRECTORY, f"{directory} {reason}. Choose a different directory.")


def _first_missing_ancestor(path: Path) -> Path | None:
    missing = None
    for candidate in (path, *path.parents):
        if candidate.exists():
            break
        missing = candidate
    return missing


def _create(directory: str) -> HeldProject:
    if not directory or not Path(directory).is_absolute():
        raise _invalid(directory, "is not an absolute path")
    path = Path(directory).resolve()
    if path.exists() and not path.is_dir():
        raise _invalid(directory, "is not a directory")
    if path.is_dir() and any(path.iterdir()):
        raise StudioError(
            ErrorKind.DIRECTORY_NOT_EMPTY,
            f"{directory} already contains files. Choose a different directory or stop.",
        )
    made = _first_missing_ancestor(path)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        if made is not None:
            shutil.rmtree(made, ignore_errors=True)
        raise _invalid(directory, "cannot be created") from error
    lock: FileLock | None = None
    try:
        _git(path, "init", "--initial-branch=main")
        lock = FileLock(path / ".git" / LOCK_FILE, timeout=0)
        lock.acquire()
        (path / MARKER_FILE).write_text(ProjectMarker(format=1).model_dump_json() + "\n")
        _git(path, "add", MARKER_FILE)
        _git(path, "commit", "--message", "Create Trellis project")
    except (OSError, Timeout, subprocess.CalledProcessError) as error:
        if lock is not None:
            lock.release()
        _remove_made(path, made)
        raise StudioError(
            ErrorKind.PROJECT_CREATION_FAILED, f"Could not create a project in {directory}."
        ) from error
    return HeldProject(ProjectView(name=path.name, path=str(path), main=EmptyMain()), lock)


def _refuse_unless_project_root(directory: str, path: Path) -> None:
    def not_a_project() -> StudioError:
        return StudioError(
            ErrorKind.NOT_A_TRELLIS_PROJECT,
            f"{directory} is not a Trellis project: it must be the top folder of a Git repository that holds "
            f"{MARKER_FILE}. Choose a different directory, or create a project instead.",
        )

    result = subprocess.run(
        _git_command(path, "rev-parse", "--show-toplevel"), env=_git_environment(), capture_output=True, text=True
    )
    if result.returncode != 0 or Path(result.stdout.strip()).resolve() != path:
        raise not_a_project()
    marker = path / MARKER_FILE
    if not marker.is_file():
        raise not_a_project()
    try:
        ProjectMarker.model_validate_json(marker.read_bytes())
    except (ValidationError, OSError) as error:
        raise StudioError(
            ErrorKind.PROJECT_MARKER_INVALID,
            f"{directory} has a {MARKER_FILE} that this studio cannot accept (it must be a JSON object with "
            "format 1). Restore the file from the project's history, or choose a different directory.",
        ) from error


def _open(directory: str) -> HeldProject:
    if not directory or not Path(directory).is_absolute():
        raise _invalid(directory, "is not an absolute path")
    path = Path(directory).resolve()
    if not path.exists():
        raise StudioError(
            ErrorKind.DIRECTORY_MISSING,
            f"{directory} does not exist. Check the path, or choose a different directory.",
        )
    if not path.is_dir():
        raise _invalid(directory, "is not a directory")
    unreadable = StudioError(
        ErrorKind.DIRECTORY_UNREADABLE,
        f"{directory} cannot be read by the studio. Fix its permissions, or choose a different directory.",
    )
    try:
        next(path.iterdir(), None)
    except OSError as error:
        raise unreadable from error
    _refuse_unless_project_root(directory, path)
    lock = FileLock(path / ".git" / LOCK_FILE, timeout=0)
    try:
        lock.acquire()
    except Timeout as error:
        raise StudioError(
            ErrorKind.PROJECT_OPEN_ELSEWHERE,
            f"{directory} is open in another studio. Close the project there, or choose a different directory.",
        ) from error
    except OSError as error:
        raise StudioError(
            ErrorKind.DIRECTORY_UNREADABLE,
            f"{directory} cannot be read by the studio: its lock file could not be created. "
            "Fix the permissions of its .git directory, or choose a different directory.",
        ) from error
    return HeldProject(ProjectView(name=path.name, path=str(path), main=EmptyMain()), lock)


def _remove_made(path: Path, made: Path | None) -> None:
    if made is not None:
        shutil.rmtree(made, ignore_errors=True)
        return
    for entry in path.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)


async def create_project(directory: str) -> HeldProject:
    """Create a project at an absolute, nonexistent or empty directory, or raise a StudioError."""
    return await asyncio.to_thread(_create, directory)


async def open_project(directory: str) -> HeldProject:
    """Open the existing project at an absolute directory and hold its lock, or raise a StudioError."""
    return await asyncio.to_thread(_open, directory)
