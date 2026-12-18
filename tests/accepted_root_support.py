"""Helpers for the accepted-root tests: what an approved launch's target held, what Main's tree holds, the attempt's
temporary execution storage, and the installed Optimus CLI run from a shell.

Expectations about the published target are read from the target the engine was actually given at launch
(`Invocation.target`), never retyped, so they follow what was approved. Three things the engine's import leaves in a
target are its own scaffolding and are not part of the runnable definition: the setup brief `AGENTS.md`, the ignore file
`.gitignore` and the empty-folder placeholder `input/.gitkeep`. The operator's own files may use those names.
"""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from baseline_support import Invocation
from conftest import git

IMPORT_SCAFFOLDING = frozenset({"AGENTS.md", ".gitignore", "input/.gitkeep"})
STUDIO_FILES = frozenset(
    {"trellis-project.json", "workflow.json", "run-config.json", "main-revision.json", "main-evidence.json"}
)
OUTPUT_ROOT = "output_root"


def target_definition(target: Path) -> dict[str, bytes]:
    """Every file the launch's target held that defines what runs, by path relative to the target, with its bytes."""
    found: dict[str, bytes] = {}
    for path in sorted(target.rglob("*")):
        name = path.relative_to(target).as_posix()
        if path.is_file() and ".git" not in path.relative_to(target).parts and name not in IMPORT_SCAFFOLDING:
            found[name] = path.read_bytes()
    return found


def launch_manifest_from(launched: dict[str, bytes]) -> dict[str, object]:
    """The manifest among a launched target's files, less the output root that named temporary storage."""
    manifest: dict[str, object] = json.loads(launched["clo/manifest.json"])
    configured = manifest["platform_config"]
    assert isinstance(configured, dict)
    configured.pop(OUTPUT_ROOT)
    return manifest


def tree_files(project: Path, ref: str) -> set[str]:
    """Every file path in `ref`'s tree, at any depth."""
    return set(git(project, "ls-tree", "-r", "--name-only", ref).splitlines())


def attempt_directory(project: Path, attempt_id: str) -> Path:
    return project / ".git" / "trellis-studio" / "attempts" / attempt_id


def drop_temporary_storage(project: Path, attempt_id: str, launch: Invocation) -> None:
    """Remove what an attempt's execution used: the import target and the engine's run directory."""
    for directory in (launch.target, launch.run_dir):
        shutil.rmtree(directory)
    remaining = sorted(path.name for path in attempt_directory(project, attempt_id).iterdir())
    assert "target" not in remaining and "run" not in remaining, remaining


@dataclass(frozen=True)
class Shell:
    """What `clo` printed and how it ended."""

    code: int
    stdout: str


def run_clo(project: Path, *command: str) -> Shell:
    """Run the installed `clo` (the stand-in on the search path) at `project`, as an operator does from a shell."""
    done = subprocess.run(
        ["clo", *command, "-d", str(project), "-o", "json"],
        env=os.environ,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    return Shell(done.returncode, done.stdout)


def cli_checks(project: Path) -> list[str]:
    """The `scaffold-check` calls the stand-in has seen at this project, whoever made them."""
    log = project.parent / f"{project.name}.clo-checks.jsonl"
    return log.read_text().splitlines() if log.exists() else []
