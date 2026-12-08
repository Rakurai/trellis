"""`clo`'s message text stays in the capture; the record holds a code and a fixed Trellis phrase."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from helpers import status_when, trellis_cli, wait_for

from trellis.operations import start_run

# From the captured halt in spike-results/fixtures/optimize-unreachable.stderr.
MESSAGE = "transient call failure after 3 retries"
# The tail window of the capture reads (`runstore.read_stderr_tail`) is 256 KiB; the fake writes
# 300 KiB of noise.


def test_the_record_file_holds_the_code_and_a_fixed_phrase_but_not_the_message(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    record = start_run(target)
    halted = status_when(target, lambda s: s.state == "halted")

    on_disk = (target / ".trellis" / "runs" / f"{record.run_id}.json").read_text()

    assert MESSAGE not in on_disk
    assert json.loads(on_disk)["reason"] == "clo reported transient_halt"
    assert halted.reason == "clo reported transient_halt"


def test_status_reads_the_message_from_the_capture_at_report_time(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    start_run(target)

    halted = status_when(target, lambda s: s.state == "halted")

    assert halted.halt_message is not None
    assert halted.halt_message.startswith(MESSAGE)


def test_a_run_that_is_not_halted_reports_no_message(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    start_run(target)

    live = status_when(target, lambda s: s.progress is not None)

    assert live.state == "running"
    assert live.halt_message is None


def test_a_halt_without_an_error_object_has_a_phrase_and_no_message(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt-no-error")
    start_run(target)

    halted = status_when(target, lambda s: s.state == "halted")

    assert halted.reason == "clo exited with code 1"
    assert halted.halt_message is None


def test_the_cli_status_and_follow_show_the_message_to_the_operator(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    assert trellis_cli("start", str(target)).returncode == 0
    wait_for(lambda: "halted" in trellis_cli("status", str(target)).stdout or None)

    status = trellis_cli("status", str(target))
    follow = trellis_cli("follow", str(target))

    assert f"halt message: {MESSAGE}" in status.stdout
    assert f"halt message: {MESSAGE}" in follow.stdout
    assert "reason: clo reported transient_halt" in status.stdout


def test_an_error_object_far_before_the_end_of_the_capture_is_not_read(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt-buried")
    start_run(target)

    halted = status_when(target, lambda s: s.state == "halted")

    assert halted.halt_code is None
    assert halted.halt_class == "unclassified"
    assert halted.reason == "clo exited with code 2"


def test_a_final_error_object_after_a_large_capture_is_still_classified(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt-noisy")
    start_run(target)

    halted = status_when(target, lambda s: s.state == "halted")

    assert halted.halt_code == "transient_halt"
    assert halted.halt_class == "retryable"
    assert halted.halt_message is not None
    assert halted.halt_message.startswith(MESSAGE)
