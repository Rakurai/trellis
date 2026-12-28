"""The adapter to Optimus (`clo`) and comfy-opt: the one place that builds their command lines and reads their output.

A sibling's own words stay visible: a refusal carries the `CLIError` message Optimus printed, never a paraphrase.
"""

import fcntl
import json
import os
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from trellis_studio.errors import ErrorKind, OptimusFailure, StudioError
from trellis_studio.project_documents import Project, read_plugins, read_project
from trellis_studio.settings import Settings

LOCK = Path(".clo-worktrees") / "run.lock"
DEFAULT_POLICY = Path(__file__).with_name("policy.default.yaml")
RENDER_UNCHANGED = "Render the workflow unchanged."


class RunError(BaseModel):
    """Optimus's own `CLIError`, one line of a run's standard error among the render server's log lines."""

    code: str
    message: str


class Durable(BaseModel):
    commit: str


class ErrorDocument(OptimusFailure):
    """Optimus's error document as the caller contract spells it; keys beyond these are ignored."""

    message: str
    lesson: str | None = None
    last_durable: Durable | None = None
    details: dict[str, Any] | None = None


class StartRequest(BaseModel):
    """The caller contract's StartRequest: the folder to make a project, its name, plugin and optional artifact."""

    folder: str
    name: str
    plugin: str
    initial_artifact: str | None = None


class IntegrateResult(BaseModel):
    """The part of what `clo integrate` printed that Trellis uses: the squash commit on the target."""

    commit_sha: str


_INTEGRATE_REFUSALS = {"TARGET_MOVED": ErrorKind.TARGET_MOVED, "RUN_IN_PROGRESS": ErrorKind.RUN_ACTIVE}


class ValidationProblem(BaseModel):
    """One error of Optimus's verdict: where in the request, which rule and what to do."""

    path: str
    code: str
    correction: str


class Effective(BaseModel):
    sample_count: int


class ValidateResult(BaseModel):
    """The part of `clo validate` Trellis uses: whether the request holds, its errors and the sample count Optimus
    would apply."""

    valid: bool
    errors: list[ValidationProblem]
    effective: Effective


class RunResult(BaseModel):
    """What the run printed on standard output, as recorded: its own stop reason and any scoring error."""

    stop_reason: str | None = None
    scoring_error: str | None = None


def error_in(text: str) -> RunError | None:
    """The last line of `text` that is a `CLIError`, or None when no line is one."""
    for line in reversed(text.splitlines()):
        try:
            return RunError.model_validate_json(line)
        except ValidationError:
            continue
    return None


def document_in(text: str) -> ErrorDocument | None:
    """The last line of `text` that is an error document, or None when no line is one."""
    for line in reversed(text.splitlines()):
        try:
            return ErrorDocument.model_validate_json(line)
        except ValidationError:
            continue
    return None


def read_document(file: Path) -> ErrorDocument | None:
    """The error document a finished call printed to `file`, or None when it printed none."""
    return document_in(file.read_text(errors="replace")) if file.is_file() else None


def read_success(file: Path, operation: str) -> dict[str, Any] | None:
    """The success document of `operation` a finished call printed to `file`, or None when it printed none."""
    try:
        document = json.loads(file.read_text(errors="replace"))
    except (FileNotFoundError, ValueError):
        return None
    ok = isinstance(document, dict) and document.get("operation") == operation and "commit" in document
    return document if ok else None


def read_error(file: Path) -> RunError | None:
    return error_in(file.read_text(errors="replace")) if file.is_file() else None


def read_result(file: Path) -> RunResult | None:
    """The JSON document a finished run printed, or None when it printed none."""
    try:
        return RunResult.model_validate_json(file.read_bytes())
    except (FileNotFoundError, ValidationError):
        return None


def lock_held(project: Path) -> bool:
    """Whether a run holds the project's run lock. Never call it around a Submit: a probe can fail the starting run."""
    try:
        handle = os.open(project / LOCK, os.O_RDWR)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(handle)
    return False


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
        documented: bool = False,
    ) -> str:
        """Run a command to completion and return its standard output. A failure carries Optimus's own message and,
        for a code in `kinds`, the kind that code stands for. With `documented`, a failure that printed an error
        document carries all of it."""
        try:
            done = subprocess.run(
                command, cwd=cwd, env=self._environment(), capture_output=True, text=True, input=stdin
            )
        except OSError as error:
            raise StudioError(
                ErrorKind.OPTIMUS_UNAVAILABLE, f"{command[0]} could not be started. Check TRELLIS_CLO and PATH."
            ) from error
        if done.returncode != 0:
            if documented and (document := document_in(done.stderr)) is not None:
                failure = OptimusFailure.model_validate(document.model_dump(include=set(OptimusFailure.model_fields)))
                raise StudioError(refusal, document.message, failure)
            reported = error_in(done.stderr)
            kind = (kinds or {}).get(reported.code, refusal) if reported else refusal
            raise StudioError(kind, reported.message if reported else f"{command[0]} exited {done.returncode}.")
        return done.stdout

    def _project(self, document: str, command: str) -> Project:
        try:
            return read_project(json.loads(document))
        except ValueError as error:
            message = f"clo {command} printed a Project Trellis cannot read: {error}"
            raise StudioError(ErrorKind.RECORD_REFUSED, message) from error

    def status(self, directory: Path) -> Project:
        """`clo status --project <directory>`: the Project Optimus finds there. A folder that is no project is
        `NOT_A_PROJECT`; any other refusal keeps Optimus's code and message."""
        command = [self._settings.clo, "status", "--project", str(directory), "--output", "json"]
        try:
            out = self._run(command, directory, ErrorKind.RECORD_REFUSED, documented=True)
        except StudioError as error:
            if error.optimus is not None and error.optimus.code == "NOT_A_PROJECT":
                raise StudioError(ErrorKind.NOT_A_PROJECT, error.message, error.optimus) from error
            raise
        return self._project(out, "status")

    def start(self, request: StartRequest) -> Project:
        """`clo start --request -`: make the folder a project and answer with its Project."""
        command = [self._settings.clo, "start", "--request", "-", "--output", "json"]
        out = self._run(
            command, Path(request.folder), ErrorKind.START_REFUSED, stdin=request.model_dump_json(), documented=True
        )
        return self._project(out, "start")

    def plugins(self) -> list[str]:
        """The plugins `clo schema` offers for `start`, in Optimus's order, read outside any project."""
        command = [self._settings.clo, "schema", "--request", "-", "--output", "json"]
        out = self._run(
            command, Path.home(), ErrorKind.RECORD_REFUSED, stdin=json.dumps({"action": "start"}), documented=True
        )
        try:
            return read_plugins(json.loads(out))
        except ValueError as error:
            message = f"clo schema printed a start form Trellis cannot read: {error}"
            raise StudioError(ErrorKind.RECORD_REFUSED, message) from error

    def integrate(self, project: Path, branch: str, into: str, message: str) -> IntegrateResult:
        """Squash `branch` into `into` and delete it. Optimus's refusals reach the caller in its own words."""
        command = [self._settings.clo, "integrate", "--branch", branch, "--into", into, "--message", message]
        out = self._run([*command, "-o", "json"], project, ErrorKind.INTEGRATE_REFUSED, _INTEGRATE_REFUSALS)
        try:
            return IntegrateResult.model_validate_json(out)
        except ValidationError as error:
            raise StudioError(ErrorKind.INTEGRATE_REFUSED, "clo integrate printed no commit.") from error

    def _document(self, command: list[str], project: Path, stdin: str | None = None) -> Any:
        """The JSON document a read command printed; a refusal is Optimus's own message and error document."""
        out = self._run([*command, "-o", "json"], project, ErrorKind.RECORD_REFUSED, stdin=stdin, documented=True)
        try:
            return json.loads(out)
        except ValueError as error:
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{command[1]} printed no JSON document.") from error

    def show(self, project: Path, ref: str, view: str) -> Any:
        """`clo show <ref> --view <view>`: one view as Optimus returned it. Only the rubric view is read this way."""
        return self._document([self._settings.clo, "show", ref, "--view", view], project)

    def read_history(self, project: Path, branch: str, page: int) -> Any:
        """`clo history --request -`: one page of the branch's Iterations and Explorations as Optimus printed it."""
        return self._contract("history", project, {"branch": branch, "page": page})

    def read_item(self, project: Path, identifier: str) -> Any:
        """`clo show --request -`: one Iteration or Exploration (or a try, by its own id) as Optimus printed it."""
        return self._contract("show", project, {"id": identifier})

    def _contract(self, command: str, project: Path, request: Mapping[str, Any]) -> Any:
        """A read on the caller contract's transport: the request's JSON on standard input, the document on output."""
        arguments = [self._settings.clo, command, "--request", "-", "--output", "json"]
        out = self._run(arguments, project, ErrorKind.RECORD_REFUSED, stdin=json.dumps(request), documented=True)
        try:
            return json.loads(out)
        except ValueError as error:
            raise StudioError(ErrorKind.RECORD_REFUSED, f"{command} printed no JSON document.") from error

    def row_kinds(self, project: Path) -> Any:
        """`clo schema row-kinds`: the plugin's row kinds and measurements, exactly as Optimus printed them."""
        return self._document([self._settings.clo, "schema", "row-kinds"], project)["schema"]

    def plugin_inputs(self, project: Path) -> Any:
        """`clo schema plugin`: the inputs the active plugin declares, exactly as Optimus printed them."""
        return self._document([self._settings.clo, "schema", "plugin"], project)["schema"]["inputs"]

    def rubric(self, project: Path, branch: str) -> Any:
        """`clo show <branch> --view rubric`: the rubric at the branch tip, as Optimus returned it."""
        return self.show(project, branch, "rubric")["rubric"]

    def validate(self, project: Path, operation: str, request: Mapping[str, Any]) -> ValidateResult:
        """`clo validate <operation> --request -`: Optimus's verdict on a request. A refusal keeps Optimus's words; a
        verdict that cannot be read is a failure, never a pass."""
        command = [self._settings.clo, "validate", operation, "--request", "-"]
        document = self._document(command, project, json.dumps(request))
        try:
            return ValidateResult.model_validate(document)
        except ValidationError as error:
            message = "clo validate printed a verdict Trellis cannot read."
            raise StudioError(ErrorKind.RECORD_REFUSED, message) from error

    def convert(self, source: Path, output: Path) -> None:
        """A ComfyUI UI export as an API workflow at `output`."""
        command = [self._settings.comfy_opt, "import", str(source), "--output", str(output)]
        self._run(command, output.parent, ErrorKind.ATTACHMENT_INVALID)

    def launch(
        self,
        project: Path,
        branch: str,
        instruction: str | None,
        files: Mapping[str, Path],
        out: Path,
        err: Path,
    ) -> subprocess.Popen[bytes]:
        """Start one detached experiment run: it outlives the studio, and its output goes to `out` and `err`."""
        command = [self._settings.clo, "optimize", "--branch", branch, "--experiment"]
        if instruction is not None:
            command += ["--instruction", instruction]
        for destination, source in files.items():
            command += ["--file", f"{destination}={source}"]
        return self._detach([*command, "-o", "json"], project, out, err)

    def change(self, project: Path, request: Path, out: Path, err: Path) -> subprocess.Popen[bytes]:
        """Start one detached `clo change` on the request document in `request`; its two documents go to `out` and
        `err`."""
        command = [self._settings.clo, "change", "--request", str(request), "-o", "json"]
        return self._detach(command, project, out, err)

    def _detach(self, command: list[str], project: Path, out: Path, err: Path) -> subprocess.Popen[bytes]:
        """Start `command` in its own session, so a SIGINT to its process group reaches it and its children."""
        with out.open("wb") as stdout, err.open("wb") as stderr:
            try:
                return subprocess.Popen(
                    command, cwd=project, env=self._environment(), stdout=stdout, stderr=stderr, start_new_session=True
                )
            except OSError as error:
                raise StudioError(
                    ErrorKind.OPTIMUS_UNAVAILABLE, f"{command[0]} could not be started. Check TRELLIS_CLO and PATH."
                ) from error

    def policy(self) -> str:
        """The first `clo/policy.yaml`: the packaged defaults with the models the environment names."""
        document = yaml.safe_load(DEFAULT_POLICY.read_text())
        if self._settings.builder_model:
            document["optimizer"] = {"model": self._settings.builder_model}
        model, base_url = self._settings.analyst_model, self._settings.analyst_base_url
        if model and base_url:  # comfy-opt needs both; without them images stay unscored
            document["platform_policy"]["analyst"] = {"base_url": base_url, "model": model}
        return yaml.safe_dump(document, sort_keys=False)

