"""The project-store boundary: every Git operation and project-file write happens here."""

import asyncio
import os
import shutil
import subprocess
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from trellis_studio.errors import ErrorKind, StudioError

MARKER_FILE = "trellis-project.json"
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


def _git(directory: Path, *args: str) -> None:
    command = [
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
    subprocess.run(command, env=_git_environment(), capture_output=True, check=True)


def _invalid(directory: str, reason: str) -> StudioError:
    return StudioError(ErrorKind.INVALID_DIRECTORY, f"{directory} {reason}. Choose a different directory.")


def _first_missing_ancestor(path: Path) -> Path | None:
    missing = None
    for candidate in (path, *path.parents):
        if candidate.exists():
            break
        missing = candidate
    return missing


def _create(directory: str) -> ProjectView:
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
    try:
        _git(path, "init", "--initial-branch=main")
        (path / MARKER_FILE).write_text(ProjectMarker(format=1).model_dump_json() + "\n")
        _git(path, "add", MARKER_FILE)
        _git(path, "commit", "--message", "Create Trellis project")
    except (OSError, subprocess.CalledProcessError) as error:
        _remove_made(path, made)
        raise StudioError(
            ErrorKind.PROJECT_CREATION_FAILED, f"Could not create a project in {directory}."
        ) from error
    return ProjectView(name=path.name, path=str(path), main=EmptyMain())


def _remove_made(path: Path, made: Path | None) -> None:
    if made is not None:
        shutil.rmtree(made, ignore_errors=True)
        return
    for entry in path.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)


async def create_project(directory: str) -> ProjectView:
    """Create a project at an absolute, nonexistent or empty directory, or raise a StudioError."""
    return await asyncio.to_thread(_create, directory)
