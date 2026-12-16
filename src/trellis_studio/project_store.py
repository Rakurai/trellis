"""The project-store boundary: every Git operation and project-file write happens here."""

import asyncio
import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from filelock import FileLock, Timeout
from pydantic import BaseModel, ValidationError

from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.attempt_store import AttemptStore
from trellis_studio.errors import ErrorKind, StudioError

logger = logging.getLogger("trellis_studio")

MARKER_FILE = "trellis-project.json"
LOCK_FILE = "trellis-studio.lock"
DEFAULT_LOCATION = "integration"
RESULT_PREFIX = "results/"
_IDENTITY = ("-c", "user.name=Trellis", "-c", "user.email=trellis@localhost")


class ProjectMarker(BaseModel):
    format: Literal[1]


class StoredLocation(BaseModel):
    format: Literal[1]
    location: str


class EmptyMain(BaseModel):
    kind: Literal["empty"] = "empty"
    revision_count: Literal[0] = 0


class ProjectView(BaseModel):
    name: str
    path: str
    main: EmptyMain


def git_environment() -> dict[str, str]:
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
    location: str = DEFAULT_LOCATION

    def release(self) -> None:
        self.lock.release()


def git_command(directory: Path, *args: str) -> list[str]:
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


def run_git(
    directory: Path,
    *args: str,
    stdin: bytes | None = None,
    check: bool = True,
    author: tuple[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run Git in `directory` with the fixed Trellis identity and no user configuration, signing or hooks.

    `author` is a (name, email) that replaces the author of a commit this call makes; the committer stays Trellis.
    """
    environment = git_environment()
    if author is not None:
        environment["GIT_AUTHOR_NAME"], environment["GIT_AUTHOR_EMAIL"] = author
    return subprocess.run(
        git_command(directory, *args), env=environment, input=stdin, capture_output=True, check=check
    )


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
    if path.is_dir():
        try:
            occupied = any(path.iterdir())
        except OSError as error:
            raise StudioError(
                ErrorKind.DIRECTORY_UNREADABLE,
                f"{directory} cannot be read by the studio. Fix its permissions, or choose a different directory.",
            ) from error
        if occupied:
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
        run_git(path, "init", "--initial-branch=main")
        lock = FileLock(path / ".git" / LOCK_FILE, timeout=0, thread_local=False)
        lock.acquire()
        (path / MARKER_FILE).write_text(ProjectMarker(format=1).model_dump_json() + "\n")
        run_git(path, "add", MARKER_FILE)
        run_git(path, "commit", "--message", "Create Trellis project")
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
        git_command(path, "rev-parse", "--show-toplevel"), env=git_environment(), capture_output=True, text=True
    )
    if result.returncode != 0 or Path(result.stdout.strip()).resolve() != path:
        raise not_a_project()
    committed = subprocess.run(
        git_command(path, "show", f"HEAD:{MARKER_FILE}"), env=git_environment(), capture_output=True
    )
    if committed.returncode != 0:
        raise not_a_project()
    try:
        ProjectMarker.model_validate_json(committed.stdout)
    except ValidationError as error:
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
    lock = FileLock(path / ".git" / LOCK_FILE, timeout=0, thread_local=False)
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
    return HeldProject(ProjectView(name=path.name, path=str(path), main=EmptyMain()), lock, _read_location(path))


def state_directory(project: Path) -> Path:
    """Where Trellis keeps project state that is outside Git versioning and out of the working tree."""
    return project / ".git" / "trellis-studio"


def _location_file(path: Path) -> Path:
    return state_directory(path) / "location.json"


def _read_location(path: Path) -> str:
    """The stored location, or the default when the file is missing or unusable (logged, repaired by viewing)."""
    file = _location_file(path)
    try:
        stored = StoredLocation.model_validate_json(file.read_bytes())
    except FileNotFoundError:
        return DEFAULT_LOCATION
    except (OSError, ValidationError) as error:
        logger.warning("Ignoring the location file %s: %s", file, error)
        return DEFAULT_LOCATION
    if not location_exists(path, stored.location):
        logger.warning("Ignoring the location file %s: %s no longer resolves", file, stored.location)
        return DEFAULT_LOCATION
    return stored.location


def location_exists(project: Path, location: str) -> bool:
    """The one decision point: Integration, or a result whose attempt exists in the project."""
    if location == DEFAULT_LOCATION:
        return True
    if location.startswith(RESULT_PREFIX):
        return AttemptStore(project / ".git").exists(location.removeprefix(RESULT_PREFIX))
    return False


def current_location(held: HeldProject) -> str:
    """The recorded location while it resolves, otherwise Integration."""
    if location_exists(Path(held.view.path), held.location):
        return held.location
    return DEFAULT_LOCATION


def _write_location(path: Path, location: str) -> None:
    """Record the viewed location inside the Git directory; a failure is logged and never fails the view."""
    try:
        write_json_atomically(_location_file(path), StoredLocation(format=1, location=location))
    except OSError:
        logger.exception("Could not record the location in %s", _location_file(path))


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


async def record_location(held: HeldProject, location: str) -> None:
    """Remember the viewed location in the held project, or raise location_not_found when it does not exist."""
    if not await asyncio.to_thread(location_exists, Path(held.view.path), location):
        raise StudioError(ErrorKind.LOCATION_NOT_FOUND, f"There is no location named {location}.")
    held.location = location
    await asyncio.to_thread(_write_location, Path(held.view.path), location)


INTEGRATION_BRANCH = "integration"
