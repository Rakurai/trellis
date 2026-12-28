"""Control of the fake `clo` and `comfy-opt` (`fake_clo.py`) from a test, and polling for what it does."""

import json
import subprocess
import time
from collections.abc import Callable
from pathlib import Path


def wait_until(condition: Callable[[], bool], what: str, timeout: float = 20) -> None:
    """Poll for an effect of another process or thread. Tests order work by what they observe, not by delay."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)


class FakeClo:
    """The directory `$FAKE_CLO_DIR` names: the script the fake follows and the calls it logged."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def script(self, **content: object) -> None:
        (self.directory / "script.json").write_text(json.dumps(content))

    def calls(self, program: str | None = None, command: str | None = None) -> list[dict[str, object]]:
        log = self.directory / "calls.jsonl"
        found = [json.loads(line) for line in log.read_text().splitlines()] if log.is_file() else []
        return [
            call
            for call in found
            if (program is None or call["program"] == program) and (command is None or call["argv"][:1] == [command])
        ]

    def commands_besides(self, *allowed: str) -> list[str]:
        """The `clo` commands called that are not among `allowed`, so a test can say which calls are the only ones."""
        return [str(call["argv"][0]) for call in self.calls("clo") if call["argv"][0] not in allowed]  # type: ignore[index]

    def wait_until_holding(self) -> None:
        wait_until((self.directory / "holding").exists, "the fake run to hold")

    def release(self) -> None:
        (self.directory / "release").write_text("")

    def wait_until_status_holding(self) -> None:
        """Wait until a `status` call is in flight under the script's `status_hold`."""
        wait_until((self.directory / "status-holding").exists, "a status read to be in flight")

    def release_status(self) -> None:
        (self.directory / "status-release").write_text("")


def start_project(directory: Path, plugin: str = "example-image") -> Path:
    """A project as `clo start` makes it from the contract's StartRequest: the fake's own repository holds the manifest
    in a setup commit. Nothing in the studio may read that repository."""
    directory.mkdir(parents=True)
    request = {"folder": str(directory), "name": directory.name, "plugin": plugin}
    subprocess.run(
        ["clo", "start", "--request", "-", "--output", "json"],
        cwd=directory,
        input=json.dumps(request),
        text=True,
        capture_output=True,
        check=True,
    )
    return directory


def optimize(project: Path, branch: str = "main", *arguments: str) -> None:
    """One finished run of the fake `clo optimize`, following its current script."""
    subprocess.run(["clo", "optimize", "--branch", branch, *arguments, "-o", "json"], cwd=project, check=True)
