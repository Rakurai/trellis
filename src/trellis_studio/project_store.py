"""The project-store boundary: every Git operation and project-file write happens here."""

import asyncio
import logging
import re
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
from trellis_studio.git_support import git_command, git_environment, run_git
from trellis_studio.main_store import EmptyMain, MainStore, MainSummary
from trellis_studio.run_history import (
    BaselineView,
    ComparisonView,
    ExperimentView,
    RunList,
    has_recorded_run,
    list_runs,
    read_baseline,
    read_baseline_image,
    read_baseline_output,
    read_comparison,
    read_experiment,
    read_experiment_image,
    read_experiment_output,
)

logger = logging.getLogger("trellis_studio")

MARKER_FILE = "trellis-project.json"
LOCK_FILE = "trellis-studio.lock"
DEFAULT_LOCATION = "integration"
FORK_LOCATION = re.compile(r"forks/(f[0-9a-f]{24})")
"""A fork workspace's location. It exists only while the fork has its record."""
RESULT_PREFIX = "results/"
REVISION_PREFIX = "main/revisions/"


class ProjectMarker(BaseModel):
    format: Literal[1]


class StoredLocation(BaseModel):
    format: Literal[1]
    location: str


class ProjectView(BaseModel):
    name: str
    path: str
    main: MainSummary
    read_only: bool
    """True only for an external Optimus target, which is held for browsing: every route that changes it refuses."""


@dataclass
class HeldProject:
    """An open project and the lock that keeps other studios out of it; release it when the project closes."""

    view: ProjectView
    lock: FileLock | None
    """None for an external Optimus target, which is held passively: no lock file and no state under `.git`."""
    location: str = DEFAULT_LOCATION

    def release(self) -> None:
        if self.lock is not None:
            self.lock.release()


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
    return HeldProject(ProjectView(name=path.name, path=str(path), main=EmptyMain(), read_only=False), lock)


def _refuse_unless_project_root(directory: str, path: Path) -> bool:
    """Refuse a directory that is neither a project nor an Optimus target; True when it is an external target."""

    def not_a_project() -> StudioError:
        return StudioError(
            ErrorKind.NOT_A_TRELLIS_PROJECT,
            f"{directory} is not a Trellis project or an Optimus target: it must be the top folder of a Git "
            f"repository that holds {MARKER_FILE}, or of one that holds recorded Optimus runs. Choose a different "
            "directory, or create a project instead.",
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
        if has_recorded_run(path):
            return True
        raise not_a_project()
    try:
        ProjectMarker.model_validate_json(committed.stdout)
    except ValidationError as error:
        raise StudioError(
            ErrorKind.PROJECT_MARKER_INVALID,
            f"{directory} has a {MARKER_FILE} that this studio cannot accept (it must be a JSON object with "
            "format 1). Restore the file from the project's history, or choose a different directory.",
        ) from error
    return False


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
    if _refuse_unless_project_root(directory, path):
        return HeldProject(ProjectView(name=path.name, path=str(path), main=EmptyMain(), read_only=True), None)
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
    return HeldProject(
        ProjectView(name=path.name, path=str(path), main=EmptyMain(), read_only=False), lock, _read_location(path)
    )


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
    """The one decision point: Integration, a result, a Main revision or a fork, each only while it resolves."""
    if location == DEFAULT_LOCATION:
        return True
    if location.startswith(RESULT_PREFIX):
        return AttemptStore(project / ".git").exists(location.removeprefix(RESULT_PREFIX))
    if location.startswith(REVISION_PREFIX):
        return MainStore(project).revision_exists(location.removeprefix(REVISION_PREFIX))
    fork = FORK_LOCATION.fullmatch(location)
    if fork is not None:
        return (state_directory(project) / "threads" / fork.group(1) / "fork.json").exists()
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
    if held.lock is None:
        return
    await asyncio.to_thread(_write_location, Path(held.view.path), location)


INTEGRATION_BRANCH = "integration"


async def read_runs(held: HeldProject) -> RunList:
    """The open project's recorded runs; a Studio project has none."""
    return await asyncio.to_thread(list_runs, Path(held.view.path))


async def read_run_experiment(held: HeldProject, run_id: str, commit: str) -> ExperimentView:
    """One experiment of one run, or run_not_found or experiment_not_found."""
    return await asyncio.to_thread(read_experiment, Path(held.view.path), run_id, commit)


async def read_run_experiment_image(held: HeldProject, run_id: str, commit: str) -> bytes:
    """The PNG bytes one experiment's record locates, read off the event loop, or output_not_found."""
    return await asyncio.to_thread(read_experiment_image, Path(held.view.path), run_id, commit)


async def read_run_experiment_output(
    held: HeldProject, run_id: str, commit: str, replica: int, node: str, index: int
) -> bytes:
    """The PNG bytes of one output slot of an experiment, read off the event loop, or output_not_found."""
    return await asyncio.to_thread(
        read_experiment_output, Path(held.view.path), run_id, commit, replica, node, index
    )


async def read_run_comparison(held: HeldProject, run_id: str, commit: str, base: str | None) -> ComparisonView:
    """One experiment against its measured parent or a chosen base, or run_not_found, experiment_not_found or
    base_not_found."""
    return await asyncio.to_thread(read_comparison, Path(held.view.path), run_id, commit, base)


async def read_run_baseline(held: HeldProject, run_id: str) -> BaselineView:
    """One run's measured baseline, or run_not_found or baseline_not_found."""
    return await asyncio.to_thread(read_baseline, Path(held.view.path), run_id)


async def read_run_baseline_image(held: HeldProject, run_id: str) -> bytes:
    """The PNG bytes a baseline's record locates, read off the event loop, or output_not_found."""
    return await asyncio.to_thread(read_baseline_image, Path(held.view.path), run_id)


async def read_run_baseline_output(held: HeldProject, run_id: str, replica: int, node: str, index: int) -> bytes:
    """The PNG bytes of one baseline output slot, read off the event loop, or output_not_found."""
    return await asyncio.to_thread(read_baseline_output, Path(held.view.path), run_id, replica, node, index)
