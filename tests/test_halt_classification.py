"""Halt classification is pure policy: tested with hand-written stderr and visible codes."""

from __future__ import annotations

import pytest
from conftest import FIXTURES

from trellis.clo import classify_halt, final_error
from trellis.models import HaltClass

PROGRESS = '{"run_id":"run-1","experiment_id":null,"phase":"halt","message":"stopping"}'


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("transient_halt", "retryable"),
        ("role_halt", "needs-operator"),
        ("observer_halt", "needs-operator"),
        ("NO_EXPERIMENTS", "unclassified"),
        ("something_new", "unclassified"),
        (None, "unclassified"),
    ],
)
def test_halt_code_maps_to_the_class_of_action_it_needs(
    code: str | None, expected: HaltClass
) -> None:
    assert classify_halt(code) == expected


def test_the_final_error_is_the_last_object_with_a_code() -> None:
    stderr = (
        f"{PROGRESS}\n"
        '{"code":"role_halt","message":"first","details":null}\n'
        "ExperimentalWarning: a library warning\n"
        '{"code":"transient_halt","message":"second","details":null}\n'
    )

    error = final_error(stderr)

    assert error is not None
    assert (error.code, error.message) == ("transient_halt", "second")


def test_progress_events_warnings_and_truncated_json_are_not_errors() -> None:
    stderr = f'{PROGRESS}\n  skill = Skill(name=prefix)\n{{"code":"transient_halt","mess'


    assert final_error(stderr) is None


def test_an_object_without_both_code_and_message_strings_is_not_an_error() -> None:
    assert final_error('{"code":"role_halt"}\n{"code":7,"message":"x"}') is None


def test_the_spike_fixture_for_a_real_halt_yields_the_transient_code() -> None:
    stderr = (FIXTURES / "optimize-unreachable.stderr").read_text()

    error = final_error(stderr)

    assert error is not None
    assert error.code == "transient_halt"
    assert error.message.startswith("transient call failure after 3 retries")
