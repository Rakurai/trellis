"""`start` and `restart` refuse a target that is not scaffold-valid, before anything is launched."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from helpers import ORIGINAL_BRANCH, run_git, status_when, trellis_cli

from trellis import operations
from trellis.errors import ScaffoldInvalidError, SetupNotConfirmedError
from trellis.operations import restart_run, start_run

# The error strings the fake `clo scaffold-check` reports for its `invalid` mode. Slice 4 (S4-R2)
# keeps them out of Trellis's error text: a refusal gives their count, never `clo`'s words.
INVALID_ERRORS = ["Surface file not found: prompts/system.md", "Surface directory not found: tools"]
INVALID_REFUSAL = "2 scaffold checks failed"


def assert_nothing_launched(target: Path, runs: int = 0) -> None:
    assert not (target / ".trellis" / "lock").exists()
    assert len(list((target / ".trellis" / "runs").glob("*.json"))) == runs
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH
    assert run_git(target, "branch", "--list", "clo/experiments/*") == ""


def test_a_valid_target_is_checked_in_the_target_and_the_run_proceeds(
    target: Path, fake_clo: Callable[[str], None], scaffold_log: Path
) -> None:
    fake_clo("done")

    start_run(target)

    status_when(target, lambda s: s.state == "done")
    checked = scaffold_log.read_text().splitlines()
    assert [Path(line).resolve() for line in checked] == [target.resolve()]


def test_start_refuses_an_invalid_scaffold_and_gives_the_count_not_the_text(
    target: Path, fake_scaffold: Callable[[str], None]
) -> None:
    fake_scaffold("invalid")

    with pytest.raises(ScaffoldInvalidError) as refusal:
        start_run(target)

    assert INVALID_REFUSAL in str(refusal.value)
    for error in INVALID_ERRORS:
        assert error not in str(refusal.value)
    assert_nothing_launched(target)


def test_a_scaffold_check_error_object_also_refuses_and_names_its_code_not_its_message(
    target: Path, fake_scaffold: Callable[[str], None]
) -> None:
    fake_scaffold("error")

    with pytest.raises(ScaffoldInvalidError, match="MANIFEST_NOT_FOUND") as refusal:
        start_run(target)

    assert "No manifest found" not in str(refusal.value)
    assert_nothing_launched(target)


def test_restart_refuses_an_invalid_scaffold_and_leaves_the_halted_run_restartable(
    target: Path, fake_clo: Callable[[str], None], fake_scaffold: Callable[[str], None]
) -> None:
    fake_clo("halt")
    start_run(target)
    status_when(target, lambda s: s.state == "halted")
    fake_scaffold("invalid")

    with pytest.raises(ScaffoldInvalidError, match=INVALID_REFUSAL):
        restart_run(target)

    assert not (target / ".trellis" / "lock").exists()
    assert len(list((target / ".trellis" / "runs").glob("*.json"))) == 1
    fake_scaffold("valid")
    assert restart_run(target).previous_run_id is not None


def test_the_setup_confirmation_gate_is_one_seam_that_start_honors(
    target: Path, fake_clo: Callable[[str], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: Path) -> None:
        raise SetupNotConfirmedError("setup is not confirmed")

    monkeypatch.setattr(operations, "require_confirmed_setup", refuse)

    with pytest.raises(SetupNotConfirmedError):
        start_run(target)

    assert_nothing_launched(target)


def test_the_cli_shows_a_refused_start_as_an_error_with_the_failure_count(
    target: Path, fake_scaffold: Callable[[str], None]
) -> None:
    fake_scaffold("invalid")

    result = trellis_cli("start", str(target))

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert INVALID_REFUSAL in result.stderr
    for error in INVALID_ERRORS:
        assert error not in result.stderr
    assert_nothing_launched(target)
