"""The per-user record of the last open project, kept in ~/.trellis outside any project."""

import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from trellis_studio.atomic_file import write_json_atomically

logger = logging.getLogger("trellis_studio")


class LastProject(BaseModel):
    format: Literal[1]
    path: str


def _record_file(home: Path) -> Path:
    return home / ".trellis" / "last-project.json"


def read_last_project(home: Path) -> str | None:
    """The recorded project directory, or None when the record is missing or unusable (logged, never reported)."""
    record = _record_file(home)
    try:
        content = LastProject.model_validate_json(record.read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValidationError) as error:
        logger.warning("Ignoring the last-project record %s: %s", record, error)
        return None
    if not content.path or not Path(content.path).is_absolute():
        logger.warning("Ignoring the last-project record %s: its path is not absolute", record)
        return None
    return content.path


def write_last_project(home: Path, project: str) -> None:
    """Record the project; a failure is logged and never fails the open or create that called it."""
    try:
        write_json_atomically(_record_file(home), LastProject(format=1, path=project))
    except OSError:
        logger.exception("Could not record the last project in %s", _record_file(home))
