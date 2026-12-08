"""Halt classification and restart through the real supervisor, real git and the fake clo."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from helpers import ORIGINAL_BRANCH, run_git, status_when

from trellis.errors import RestartRefusedError
from trellis.models import HaltClass
from trellis.operations import restart_run, start_run, stop_run


@pytest.mark.parametrize(
    ("scenario", "code", "halt_class", "message_part"),
    [
        ("halt", "transient_halt", "retryable", "transient call failure after 3 retries"),
        ("halt-role", "role_halt", "needs-operator", "could not produce valid structured output"),
        ("halt-observer", "observer_halt", "needs-operator", "policy check failed"),
    ],
)
def test_a_halt_records_the_original_code_and_message_with_its_class(
    target: Path,
    fake_clo: Callable[[str], None],
    scenario: str,
    code: str,
    halt_class: HaltClass,
    message_part: str,
) -> None:
    fake_clo(scenario)
    start_run(target)

    halted = status_when(target, lambda s: s.state == "halted")

    assert halted.halt_code == code
    assert halted.halt_class == halt_class
    # Slice 4 changes the asserted behavior (S4-R2): the record holds a fixed Trellis phrase and the
    # code, and the message comes from the capture at report time.
    assert halted.reason == f"clo reported {code}"
    assert halted.halt_message is not None
    assert message_part in halted.halt_message
    assert halted.record.halt_code == code
    assert message_part not in halted.record.model_dump_json()


def test_a_non_zero_exit_without_an_error_object_is_unclassified(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt-no-error")
    start_run(target)

    halted = status_when(target, lambda s: s.state == "halted")

    assert halted.halt_code is None
    assert halted.halt_class == "unclassified"
    assert halted.record.exit_code == 1
    assert halted.reason == "clo exited with code 1"


def test_restart_after_a_halt_starts_a_linked_run_from_the_original_branch(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    first = start_run(target)
    status_when(target, lambda s: s.state == "halted")
    assert run_git(target, "branch", "--show-current") != ORIGINAL_BRANCH

    second = restart_run(target)

    assert second.run_id != first.run_id
    assert second.previous_run_id == first.run_id
    assert second.original_branch == ORIGINAL_BRANCH
    again = status_when(target, lambda s: s.run_id == second.run_id and s.state == "halted")
    assert again.record.previous_run_id == first.run_id
    assert again.halt_class == "retryable"


def test_restart_after_a_stop_starts_a_linked_run(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    first = start_run(target)
    status_when(target, lambda s: s.progress is not None and s.progress.phase == "baseline")
    stop_run(target, term_timeout=5)

    second = restart_run(target)

    assert second.previous_run_id == first.run_id
    assert second.original_branch == ORIGINAL_BRANCH
    assert status_when(target, lambda s: s.run_id == second.run_id).state in {"running", "pending"}


@pytest.mark.parametrize("scenario", ["sleep", "done"])
def test_restart_is_refused_unless_the_latest_run_halted_or_stopped(
    target: Path, fake_clo: Callable[[str], None], scenario: str
) -> None:
    fake_clo(scenario)
    start_run(target)
    expected = "running" if scenario == "sleep" else "done"
    status_when(target, lambda s: s.state == expected)

    with pytest.raises(RestartRefusedError, match=expected):
        restart_run(target)

    assert len(list((target / ".trellis" / "runs").glob("*.json"))) == 1


def test_restart_is_refused_when_nothing_was_ever_run(target: Path) -> None:
    with pytest.raises(RestartRefusedError, match="no run"):
        restart_run(target)
