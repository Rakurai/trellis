"""Small durable-file helper shared by the per-user record and the project-local state files."""

import os
import tempfile
from pathlib import Path

from pydantic import BaseModel


def write_bytes_atomically(path: Path, content: bytes) -> None:
    """Replace `path` with `content` so a reader sees the old file or the new one, never a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def write_json_atomically(path: Path, content: BaseModel) -> None:
    """Replace `path` with `content` as JSON, with the guarantee of `write_bytes_atomically`."""
    write_bytes_atomically(path, (content.model_dump_json() + "\n").encode())
