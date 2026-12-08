from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from helpers import ORIGINAL_BRANCH, run_git

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "spike-results" / "fixtures"
FAKE_CLO = Path(__file__).parent / "fakes" / "fake_clo.py"


def optimus_example() -> Path | None:
    """Find optimus's `invoice-extractor` example, or None when no checkout can be found.

    In order: `$OPTIMUS_REPO` (the optimus checkout); the checkout above the `clo` executable on
    PATH (`<optimus>/.venv/bin/clo`); the `optimus` directory beside this repository's main
    checkout, which also holds from inside a git worktree of it.
    """
    relative = Path("examples") / "invoice-extractor"
    roots: list[Path] = []
    if os.environ.get("OPTIMUS_REPO"):
        roots.append(Path(os.environ["OPTIMUS_REPO"]))
    clo = shutil.which("clo")
    if clo is not None:
        roots.append(Path(clo).parent.parent.parent)
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if common.returncode == 0:
        roots.append(Path(common.stdout.strip()).parent.parent / "optimus")
    roots.append(REPO.parent / "optimus")
    return next((root / relative for root in roots if (root / relative).is_dir()), None)


@pytest.fixture
def fake_clo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Put a fake `clo` first on PATH. Returns a function that selects its scenario."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    clo = bin_dir / "clo"
    clo.write_text(
        f"#!{sys.executable}\nimport runpy\nrunpy.run_path({str(FAKE_CLO)!r}, run_name='__main__')\n"
    )
    clo.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CLO_FIXTURES", str(FIXTURES))
    monkeypatch.setenv("FAKE_CLO_CHILD_PIDFILE", str(tmp_path / "clo-child.pid"))
    monkeypatch.setenv("FAKE_CLO_SCAFFOLD_LOG", str(tmp_path / "scaffold-check.log"))
    monkeypatch.delenv("FAKE_CLO_SCAFFOLD", raising=False)

    def select(scenario: str) -> None:
        monkeypatch.setenv("FAKE_CLO_SCENARIO", scenario)

    select("sleep")
    return select


@pytest.fixture
def fake_scaffold(fake_clo: Callable[[str], None], monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Select the fake `clo scaffold-check` result: valid, invalid or error."""

    def select(mode: str) -> None:
        monkeypatch.setenv("FAKE_CLO_SCAFFOLD", mode)

    return select


@pytest.fixture
def scaffold_log(fake_clo: Callable[[str], None], tmp_path: Path) -> Path:
    """The file listing the working directory of each fake `clo scaffold-check` call."""
    return tmp_path / "scaffold-check.log"


@pytest.fixture
def child_pidfile(tmp_path: Path) -> Path:
    return tmp_path / "clo-child.pid"


@pytest.fixture
def target(tmp_path: Path) -> Iterator[Path]:
    """A real git repository on branch `trunk` with one commit; leaked processes are killed."""
    repo = tmp_path / "target"
    repo.mkdir()
    run_git(repo, "init", "-b", ORIGINAL_BRANCH)
    (repo / "goal.yaml").write_text("goal: example\n")
    run_git(repo, "add", "goal.yaml")
    run_git(repo, "commit", "-m", "initial")
    yield repo
    for record_file in (repo / ".trellis" / "runs").glob("*.json"):
        try:
            record = json.loads(record_file.read_text())
        except ValueError:
            continue
        for pid_key in ("clo_pid", "supervisor_pid"):
            pid = record.get(pid_key)
            if pid:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
    for pid_file in tmp_path.glob("*.pid"):
        try:
            os.kill(int(pid_file.read_text()), signal.SIGKILL)
        except (ProcessLookupError, ValueError):
            pass
