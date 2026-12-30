"""The per-user records of the last open project and recent projects, kept in ~/.trellis outside any project."""

import logging
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from trellis_studio.atomic_file import write_json_atomically

logger = logging.getLogger("trellis_studio")

RECENT_LIMIT = 10


class LastProject(BaseModel):
    path: str


class RecentProjects(BaseModel):
    paths: list[str] = Field(default_factory=list)


def _record_file(home: Path) -> Path:
    return home / ".trellis" / "last-loam-project.json"


def _recent_file(home: Path) -> Path:
    return home / ".trellis" / "recent-loam-projects.json"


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


def read_recent_projects(home: Path) -> list[str]:
    """Recently opened project directories, newest first. An unusable record is logged and read as empty."""
    record = _recent_file(home)
    try:
        content = RecentProjects.model_validate_json(record.read_bytes())
    except FileNotFoundError:
        return []
    except (OSError, ValidationError) as error:
        logger.warning("Ignoring the recent-projects record %s: %s", record, error)
        return []
    return [path for path in content.paths if Path(path).is_absolute()]


def write_last_project(home: Path, project: str) -> None:
    """Record the project as last and most recent; a failure is logged and never fails the open or create."""
    try:
        write_json_atomically(_record_file(home), LastProject(path=project))
        others = [path for path in read_recent_projects(home) if path != project]
        write_json_atomically(_recent_file(home), RecentProjects(paths=[project, *others][:RECENT_LIMIT]))
    except OSError:
        logger.exception("Could not record the last project in %s", _record_file(home))


def forget_recent_project(home: Path, project: str) -> None:
    """Remove a project from the recent list, and from the last-project pointer when it is that project.

    Project contents are never touched."""
    remaining = [path for path in read_recent_projects(home) if path != project]
    write_json_atomically(_recent_file(home), RecentProjects(paths=remaining))
    if read_last_project(home) == project:
        _record_file(home).unlink(missing_ok=True)
