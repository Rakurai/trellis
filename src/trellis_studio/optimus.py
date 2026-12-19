"""The adapter to Optimus (`clo`) and comfy-opt: the one place that builds their command lines and reads their output.

A sibling's own words stay visible: a refusal carries the `CLIError` message Optimus printed, never a paraphrase.
"""

import fcntl
import json
import os
import subprocess
from collections.abc import Mapping
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.settings import Settings

LOCK = Path(".clo-worktrees") / "run.lock"
DEFAULT_POLICY = Path(__file__).with_name("policy.default.yaml")
RENDER_UNCHANGED = "Render the workflow unchanged."


class RunError(BaseModel):
    """Optimus's own `CLIError`: the last line of a run's standard error, when it is one."""

    code: str
    message: str


class RunResult(BaseModel):
    """What the run printed on standard output, as recorded: its own stop reason and any scoring error."""

    stop_reason: str | None = None
    scoring_error: str | None = None


def error_in(text: str) -> RunError | None:
    """The `CLIError` that is the last non-empty line of `text`, or None when that line is anything else."""
    last = next((line for line in reversed(text.splitlines()) if line.strip()), None)
    try:
        return None if last is None else RunError.model_validate_json(last)
    except ValidationError:
        return None


def read_error(file: Path) -> RunError | None:
    return error_in(file.read_text(errors="replace")) if file.is_file() else None


def read_result(file: Path) -> RunResult | None:
    """The last standard-output line that is a JSON object, or None when the run printed none."""
    lines = file.read_text(errors="replace").splitlines() if file.is_file() else []
    for line in reversed(lines):
        try:
            return RunResult.model_validate(json.loads(line))
        except (ValueError, ValidationError):
            continue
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

    def _run(self, command: list[str], cwd: Path, refusal: ErrorKind) -> None:
        try:
            done = subprocess.run(command, cwd=cwd, env=self._environment(), capture_output=True, text=True)
        except OSError as error:
            raise StudioError(
                ErrorKind.OPTIMUS_UNAVAILABLE, f"{command[0]} could not be started. Check TRELLIS_CLO and PATH."
            ) from error
        if done.returncode != 0:
            reported = error_in(done.stderr)
            raise StudioError(refusal, reported.message if reported else f"{command[0]} exited {done.returncode}.")

    def start(self, directory: Path, name: str) -> None:
        command = [self._settings.clo, "start", "--platform", "comfy-opt", "--project", name]
        self._run(command, directory, ErrorKind.START_REFUSED)

    def convert(self, source: Path, output: Path) -> None:
        """A ComfyUI UI export as an API workflow at `output`."""
        command = [self._settings.comfy_opt, "import", str(source), "--output", str(output)]
        self._run(command, output.parent, ErrorKind.ATTACHMENT_INVALID)

    def launch(
        self,
        project: Path,
        branch: str,
        instruction: str | None,
        experiment: bool,
        files: Mapping[str, Path],
        out: Path,
        err: Path,
    ) -> subprocess.Popen[bytes]:
        """Start one detached run: it outlives the studio, and its output goes to `out` and `err`."""
        command = [self._settings.clo, "optimize", "--branch", branch]
        if experiment:
            command.append("--experiment")
        if instruction is not None:
            command += ["--instruction", instruction]
        for destination, source in files.items():
            command += ["--file", f"{destination}={source}"]
        command += ["-o", "json"]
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
        analyst = {
            key: value
            for key, value in (("model", self._settings.analyst_model), ("base_url", self._settings.analyst_base_url))
            if value
        }
        if analyst:
            document["platform_policy"]["analyst"] = {**analyst, "api_key_env": "COMFY_OPT_ANALYST_API_KEY"}
        return yaml.safe_dump(document, sort_keys=False)

