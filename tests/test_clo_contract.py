"""Contract test: the real `clo` halts the way the fake `clo` assumes it does.

Not a smoke test: the endpoint is a closed local port and the credentials are dummies, so
nothing leaves the machine and nothing is spent. It needs `clo` on PATH and a sibling optimus
checkout holding the example target, and is skipped with that reason otherwise.
"""

from __future__ import annotations

import shutil
import socket
from pathlib import Path

import pytest
from conftest import optimus_example
from helpers import ORIGINAL_BRANCH, run_git, status_when

from trellis.clo import scaffold_check
from trellis.operations import start_run

EXAMPLE = optimus_example()
HALT_TIMEOUT_SECONDS = 120.0

pytestmark = [
    pytest.mark.skipif(shutil.which("clo") is None, reason="clo is not on PATH"),
    pytest.mark.skipif(
        EXAMPLE is None, reason="optimus's invoice-extractor example was not found (set OPTIMUS_REPO)"
    ),
]


def closed_local_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def copy_example(tmp_path: Path) -> Path:
    assert EXAMPLE is not None
    copy = tmp_path / "invoice-extractor"
    shutil.copytree(EXAMPLE, copy)
    run_git(copy, "init", "-b", ORIGINAL_BRANCH)
    run_git(copy, "add", ".")
    run_git(copy, "commit", "-m", "example copy")
    return copy


def test_the_real_scaffold_check_accepts_the_example_and_reports_a_broken_copy(
    tmp_path: Path,
) -> None:
    copy = copy_example(tmp_path)
    assert scaffold_check(copy).valid is True
    assert scaffold_check(copy).errors == ()

    (copy / "plugin" / "prompts" / "main.md").unlink()
    report = scaffold_check(copy)

    assert report.valid is False
    assert any("plugin/prompts/main.md" in error for error in report.errors)


def test_an_unreachable_endpoint_halts_the_real_clo_as_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy = copy_example(tmp_path)
    # Azure wins over the OpenAI-compatible settings when both exist, so remove it.
    monkeypatch.delenv("AZURE_AI_PROJECT_ENDPOINT", raising=False)
    monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{closed_local_port()}/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-not-a-real-key")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "dummy-not-a-real-key")

    start_run(copy)

    halted = status_when(copy, lambda s: s.state == "halted", HALT_TIMEOUT_SECONDS)
    assert halted.halt_code == "transient_halt"
    assert halted.halt_class == "retryable"
    assert halted.record.exit_code == 2
