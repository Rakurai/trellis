"""The guarded read of a file an Iteration or Exploration names.

A file is readable only when its path, resolved through `..` and symlinks, lies inside one of the shown item's runs'
`output_dir` or is the item's `artifact`. The card, the file route and the agent's read tools share this one function.
"""

import mimetypes
from pathlib import Path

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.iteration_documents import Exploration, Iteration


def _locations(item: Iteration | Exploration) -> tuple[list[Path], list[Path]]:
    """The resolved directories and artifacts `item` allows."""
    iterations: list[Iteration] = []
    directories: list[str] = []
    match item:
        case Iteration():
            iterations = [item]
        case Exploration():
            iterations = list(item.tries)
            directories = [item.baseline.output_dir] if item.baseline is not None else []
    directories += [run.output_dir for iteration in iterations for run in iteration.runs]
    artifacts = [iteration.artifact for iteration in iterations if iteration.artifact is not None]
    return (
        [Path(name).resolve() for name in directories if Path(name).is_absolute()],
        [Path(name).resolve() for name in artifacts if Path(name).is_absolute()],
    )


def read_item_file(item: Iteration | Exploration, path: str) -> tuple[bytes, str]:
    """The bytes and media type of the file at the absolute `path`, only when `item` allows it.

    Raises `output_not_found` for a relative path, a path outside every allowed location, a directory and a file that
    is not there, and `output_unreadable` with the system's reason for a file that is there and cannot be read.
    """
    refused = StudioError(ErrorKind.OUTPUT_NOT_FOUND, "The file is not one this item names.")
    requested = Path(path)
    if not requested.is_absolute():
        raise refused
    try:
        resolved = requested.resolve()
    except (OSError, ValueError) as error:
        raise refused from error
    directories, artifacts = _locations(item)
    if resolved not in artifacts and not any(resolved.is_relative_to(directory) for directory in directories):
        raise refused
    return read_artifact(resolved)


def read_artifact(resolved: Path) -> tuple[bytes, str]:
    """Read an absolute file already authorized by an Optimus document."""
    refused = StudioError(ErrorKind.OUTPUT_NOT_FOUND, "The workflow or output file was not found.")
    try:
        if not resolved.is_absolute() or not resolved.is_file():
            raise refused
        content = resolved.read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError, ValueError) as error:
        raise refused from error
    except OSError as error:
        reason = error.strerror or type(error).__name__
        raise StudioError(ErrorKind.OUTPUT_UNREADABLE, f"The file could not be read: {reason}.") from error
    media_type = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
    return content, media_type
