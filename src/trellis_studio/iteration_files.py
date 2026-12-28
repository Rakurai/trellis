"""The guarded read of a file an Iteration or Exploration names.

A file is readable only when its path, resolved through `..` and symlinks, lies inside one of the shown item's runs'
`output_dir` or is the item's `artifact`. The card, the file route and the agent's read tools share this one function.
"""

import mimetypes
from pathlib import Path

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.iteration_documents import Exploration, Iteration, Unreadable


def _locations(item: Iteration | Exploration | Unreadable) -> tuple[list[Path], list[Path]]:
    """The resolved directories and artifacts `item` allows; an item Trellis cannot read allows nothing."""
    iterations: list[Iteration] = []
    directories: list[str] = []
    match item:
        case Iteration():
            iterations = [item]
        case Exploration():
            iterations = list(item.tries)
            directories = [item.baseline.output_dir] if item.baseline is not None else []
        case Unreadable():
            pass
    directories += [run.output_dir for iteration in iterations for run in iteration.runs]
    artifacts = [iteration.artifact for iteration in iterations if iteration.artifact is not None]
    return (
        [Path(name).resolve() for name in directories if Path(name).is_absolute()],
        [Path(name).resolve() for name in artifacts if Path(name).is_absolute()],
    )


def read_item_file(item: Iteration | Exploration | Unreadable, path: str) -> tuple[bytes, str]:
    """The bytes and media type of the file at the absolute `path`, only when `item` allows it.

    Raises `output_not_found` for a relative path, a path outside every allowed location, a directory, and a file that
    is missing or unreadable.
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
    try:
        if not resolved.is_file():
            raise refused
        content = resolved.read_bytes()
    except OSError as error:
        raise refused from error
    media_type = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
    return content, media_type
