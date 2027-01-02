"""Read a selected workflow once. Only the retained project copy goes to Loam."""

import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from trellis_studio.api import UploadedWorkflow, WorkflowEntry, WorkflowFile, WorkflowListing
from trellis_studio.atomic_file import write_bytes_atomically
from trellis_studio.attachments import Attachments
from trellis_studio.errors import InvalidAction

WORKFLOW_LIMIT = 64 * 1024 * 1024


def _version(info: os.stat_result) -> str:
    return f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}"


def _inside(root: Path | None, path: Path) -> Path:
    if root is None or not path.is_relative_to(root):
        raise InvalidAction("Choose a workflow inside the configured folder.")
    return path


def list_workflows(root: Path | None, path: str) -> WorkflowListing:
    if root is None:
        raise InvalidAction("Set TRELLIS_WORKFLOW_DIR to browse workflows, or enter a path or upload a file.")
    try:
        here = _inside(root, (root / path).resolve(strict=True))
        entries = []
        for child in here.iterdir():
            if child.name.startswith(".") or child.is_symlink():
                continue
            info = child.stat()
            folder = stat.S_ISDIR(info.st_mode)
            if folder or (stat.S_ISREG(info.st_mode) and child.suffix.lower() == ".json"):
                entries.append(
                    WorkflowEntry(
                        name=child.name, path=str(child), directory=folder, version=None if folder else _version(info)
                    )
                )
        entries.sort(key=lambda e: (not e.directory, e.name.casefold()))
        return WorkflowListing(path=str(here), parent=None if here == root else str(here.parent), entries=entries)
    except InvalidAction:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise InvalidAction("Cannot list this workflow folder. Choose another source.") from exc


@dataclass(frozen=True)
class Capture:
    name: str
    data: bytes

    def retain(self, project: Path) -> str:
        files = Attachments(project)
        destination = files.destination(self.name, self.data[:8])
        write_bytes_atomically(destination, self.data)
        return str(destination.relative_to(project))


class StaleWorkflow(InvalidAction):
    """A workflow no longer matches the file the operator chose."""


def _read(source: WorkflowFile, root: Path | None, project: Path | None) -> Capture:
    path = Path(source.path).expanduser()
    if project and not path.is_absolute():
        path = _inside(project, (project / path).resolve())
    path = path.resolve(strict=True)
    if source.version is not None:
        _inside(root, path)
    elif path.is_dir():
        path = _inside(path, (path / "workflow.json").resolve(strict=True))
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise InvalidAction("Choose a regular workflow file.")
    before = _version(info)
    if source.version is not None and source.version != before:
        raise StaleWorkflow("The workflow changed. Select it again.")
    with path.open("rb") as f:
        data = f.read(WORKFLOW_LIMIT + 1)
        if _version(os.fstat(f.fileno())) != before or _version(path.stat()) != before:
            raise StaleWorkflow("The workflow changed while reading. Select it again.")
    return Capture(path.name, data)


def capture(source: WorkflowFile | UploadedWorkflow, root: Path | None, project: Path | None = None) -> Capture:
    try:
        if isinstance(source, UploadedWorkflow):
            saved = Capture(Path(source.name).name, source.content.encode())
        else:
            saved = _read(source, root, project)
        if len(saved.data) > WORKFLOW_LIMIT:
            raise InvalidAction("Workflow exceeds the 64 MiB limit.")
        if saved.name.startswith(".") or not saved.name.lower().endswith(".json"):
            raise InvalidAction("Choose a JSON workflow file.")
        graph = json.loads(saved.data)
        if not isinstance(graph, dict) or not graph:
            raise InvalidAction("Expected a non-empty workflow object.")
        return saved
    except InvalidAction:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        if isinstance(source, WorkflowFile) and source.version is not None and isinstance(exc, OSError):
            raise StaleWorkflow("The selected workflow is unavailable. Select it again.") from exc
        raise InvalidAction("Could not read the selected JSON workflow. Select it again.") from exc


def is_snapshot(source: str) -> bool:
    path = Path(source)
    return len(path.parts) == 4 and path.parts[:2] == (".trellis", "attachments")


def retained_source(project: Path, source: WorkflowFile, root: Path | None) -> str:
    """Uploads and previous snapshots are already independent copies."""
    path = Path(source.path)
    if (
        source.version is None
        and is_snapshot(source.path)
        and Attachments(project).file(path.parts[2]) == project / path
    ):
        return source.path
    return capture(source, root, project).retain(project)
