from __future__ import annotations

import json
import os
import signal
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from helpers import ORIGINAL_BRANCH, run_git

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "spike-results" / "fixtures"
FAKE_CLO = Path(__file__).parent / "fakes" / "fake_clo.py"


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

    def select(scenario: str) -> None:
        monkeypatch.setenv("FAKE_CLO_SCENARIO", scenario)

    select("sleep")
    return select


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
        record = json.loads(record_file.read_text())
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
