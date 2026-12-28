"""The adapter to Optimus (`clo`): the one place that builds its command lines and reads its output.

Optimus's own words stay visible: a refusal carries the message of the error Optimus printed, never a paraphrase.
"""

import json
import os
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from trellis_studio.errors import ErrorKind, OptimusFailure, StudioError
from trellis_studio.project_documents import Project, read_plugins, read_project
from trellis_studio.settings import Settings


class ErrorDocument(OptimusFailure):
    """The caller contract's Error; keys beyond these are ignored."""

    message: str


class StartRequest(BaseModel):
    """The caller contract's StartRequest: the folder to make a project, its name, plugin and optional artifact."""

    folder: str
    name: str
    plugin: str
    initial_artifact: str | None = None


_CALL_KINDS = {
    "INVALID_REQUEST": ErrorKind.DRAFT_INVALID,
    "BUSY": ErrorKind.RUN_ACTIVE,
    "NOT_A_PROJECT": ErrorKind.NOT_A_PROJECT,
}


def document_in(text: str) -> ErrorDocument | None:
    """The error `text` holds: the whole text as one JSON object, else its last line that is one; None when none is."""
    candidates = [text.strip(), *reversed(text.splitlines())]
    for candidate in candidates:
        try:
            return ErrorDocument.model_validate_json(candidate)
        except ValidationError:
            continue
    return None


class Optimus:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _environment(self) -> Mapping[str, str]:
        extra = {} if self._settings.comfyui_url is None else {"COMFYUI_URL": self._settings.comfyui_url}
        return {**os.environ, **extra}

    def _run(
        self,
        command: list[str],
        cwd: Path,
        refusal: ErrorKind,
        kinds: Mapping[str, ErrorKind] | None = None,
        *,
        stdin: str | None = None,
    ) -> str:
        """Run a command to completion in its own session and return its standard output. A failure carries Optimus's
        own message and error, and for a code in `kinds`, the kind that code stands for."""
        try:
            done = subprocess.run(
                command,
                cwd=cwd,
                env=self._environment(),
                capture_output=True,
                text=True,
                input=stdin,
                start_new_session=True,
            )
        except OSError as error:
            raise StudioError(
                ErrorKind.OPTIMUS_UNAVAILABLE, f"{command[0]} could not be started. Check TRELLIS_CLO and PATH."
            ) from error
        if done.returncode != 0:
            document = document_in(done.stderr)
            if document is None:
                raise StudioError(refusal, done.stderr.strip() or f"{command[0]} exited {done.returncode}.")
            failure = OptimusFailure.model_validate(document.model_dump(include=set(OptimusFailure.model_fields)))
            raise StudioError((kinds or {}).get(failure.code, refusal), document.message, failure)
        return done.stdout

    def _json(self, command: str, out: str) -> Any:
        try:
            return json.loads(out)
        except ValueError as error:
            raise StudioError(ErrorKind.RECORD_REFUSED, f"clo {command} printed no JSON document.") from error

    def _project(self, document: str, command: str) -> Project:
        try:
            return read_project(json.loads(document))
        except ValueError as error:
            message = f"clo {command} printed a Project Trellis cannot read: {error}"
            raise StudioError(ErrorKind.RECORD_REFUSED, message) from error

    def call(self, command: str, project: Path, request: dict[str, Any] | None = None) -> dict[str, Any]:
        """`clo <command> --project <project> --output json`, with `--request -` and the request on standard input when
        one is supplied. Blocking. The result is the JSON object Optimus printed."""
        arguments = [self._settings.clo, command, "--project", str(project), "--output", "json"]
        if request is not None:
            arguments += ["--request", "-"]
        stdin = None if request is None else json.dumps(request)
        out = self._run(arguments, project, ErrorKind.RECORD_REFUSED, _CALL_KINDS, stdin=stdin)
        document = self._json(command, out)
        if not isinstance(document, dict):
            raise StudioError(ErrorKind.RECORD_REFUSED, f"clo {command} printed no JSON object.")
        return document

    def status(self, directory: Path) -> Project:
        """`clo status --project <directory>`: the Project Optimus finds there. A folder that is no project is
        `NOT_A_PROJECT`; any other refusal keeps Optimus's code and message."""
        command = [self._settings.clo, "status", "--project", str(directory), "--output", "json"]
        out = self._run(command, directory, ErrorKind.RECORD_REFUSED, _CALL_KINDS)
        return self._project(out, "status")

    def start(self, request: StartRequest) -> Project:
        """`clo start --request -`, outside any project: make the folder a project and answer with its Project."""
        command = [self._settings.clo, "start", "--request", "-", "--output", "json"]
        out = self._run(command, Path.home(), ErrorKind.START_REFUSED, stdin=request.model_dump_json())
        return self._project(out, "start")

    def plugins(self) -> list[str]:
        """The plugins `clo schema` offers for `start`, in Optimus's order, read outside any project."""
        command = [self._settings.clo, "schema", "--request", "-", "--output", "json"]
        out = self._run(command, Path.home(), ErrorKind.RECORD_REFUSED, stdin=json.dumps({"action": "start"}))
        try:
            return read_plugins(self._json("schema", out))
        except ValueError as error:
            message = f"clo schema printed a start form Trellis cannot read: {error}"
            raise StudioError(ErrorKind.RECORD_REFUSED, message) from error

    def read_history(self, project: Path, branch: str, page: int) -> Any:
        """`clo history`: one page of the branch's Iterations and Explorations as Optimus printed it."""
        return self.call("history", project, {"branch": branch, "page": page})

    def read_item(self, project: Path, identifier: str) -> Any:
        """`clo show`: one Iteration or Exploration (or a try, by its own id) as Optimus printed it."""
        return self.call("show", project, {"id": identifier})
