"""Malformed records fail as TrellisErrors, and one corrupt record cannot break `status`."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from helpers import status_when, trellis_cli

from trellis import runstore
from trellis.errors import RecordError, TrellisError
from trellis.models import RunRecord
from trellis.operations import get_status, restart_run, start_run

BAD_STAMP = "20260301T000000-bad000"


def record(run_id: str, started_at: datetime) -> RunRecord:
    return RunRecord(run_id=run_id, original_branch="trunk", supervisor_pid=1, started_at=started_at)


def corrupt(target: Path, run_id: str = BAD_STAMP) -> str:
    runstore.runs_dir(target).mkdir(parents=True, exist_ok=True)
    runstore.record_path(target, run_id).write_text("{not json, with a secret-looking value")
    return f"{run_id}.json"


def test_a_malformed_record_raises_a_trellis_error_naming_the_file_not_its_content(
    tmp_path: Path,
) -> None:
    name = corrupt(tmp_path)

    with pytest.raises(RecordError) as failure:
        runstore.read_record(tmp_path, BAD_STAMP)

    assert isinstance(failure.value, TrellisError)
    assert name in str(failure.value)
    assert "secret-looking" not in str(failure.value)


def test_a_record_that_parses_but_has_the_wrong_shape_is_also_a_record_error(
    tmp_path: Path,
) -> None:
    runstore.runs_dir(tmp_path).mkdir(parents=True)
    runstore.record_path(tmp_path, "r1").write_text(json.dumps({"run_id": "r1"}))

    with pytest.raises(RecordError, match=r"r1\.json"):
        runstore.read_record(tmp_path, "r1")


def test_the_latest_run_is_ordered_by_start_time_before_run_id(tmp_path: Path) -> None:
    # Ids carry whole seconds only: two runs in one second can sort against their start order.
    earlier = datetime(2026, 1, 1, 0, 0, 0, 100, tzinfo=UTC)
    later = datetime(2026, 1, 1, 0, 0, 0, 900, tzinfo=UTC)
    runstore.write_record(tmp_path, record("20260101T000000-ffffff", earlier))
    runstore.write_record(tmp_path, record("20260101T000000-aaaaaa", later))

    assert runstore.latest_run_id(tmp_path) == "20260101T000000-aaaaaa"


def test_runs_started_at_the_same_instant_order_by_run_id(tmp_path: Path) -> None:
    same = datetime(2026, 1, 1, tzinfo=UTC)
    runstore.write_record(tmp_path, record("20260101T000000-aaaaaa", same))
    runstore.write_record(tmp_path, record("20260101T000000-bbbbbb", same))

    assert runstore.latest_run_id(tmp_path) == "20260101T000000-bbbbbb"


def test_scan_skips_a_corrupt_record_and_names_it(tmp_path: Path) -> None:
    runstore.write_record(tmp_path, record("r1", datetime(2026, 1, 1, tzinfo=UTC)))
    name = corrupt(tmp_path)

    scan = runstore.scan_runs(tmp_path)

    assert scan.latest_run_id == "r1"
    assert scan.skipped_records == (name,)


def test_scan_fails_when_every_record_is_corrupt_and_is_empty_only_when_there_are_none(
    tmp_path: Path,
) -> None:
    assert runstore.scan_runs(tmp_path).latest_run_id is None
    name = corrupt(tmp_path)

    with pytest.raises(RecordError, match=name):
        runstore.scan_runs(tmp_path)


def test_status_reports_the_latest_readable_run_and_the_file_it_skipped(tmp_path: Path) -> None:
    runstore.write_record(tmp_path, record("r1", datetime(2026, 1, 1, tzinfo=UTC)))
    name = corrupt(tmp_path)

    status = get_status(tmp_path)

    assert status is not None
    assert status.run_id == "r1"
    assert status.skipped_records == (name,)


def test_the_cli_status_shows_the_skipped_file_and_still_succeeds(tmp_path: Path) -> None:
    runstore.write_record(tmp_path, record("r1", datetime(2026, 1, 1, tzinfo=UTC)))
    name = corrupt(tmp_path)

    shown = trellis_cli("status", str(tmp_path))
    as_json = trellis_cli("status", str(tmp_path), "--json")

    assert shown.returncode == 0, shown.stderr
    assert name in shown.stdout
    assert json.loads(as_json.stdout)["skipped_records"] == [name]


def test_the_cli_status_of_only_corrupt_records_is_an_error_not_a_traceback(
    tmp_path: Path,
) -> None:
    name = corrupt(tmp_path)

    result = trellis_cli("status", str(tmp_path))

    assert result.returncode == 1
    assert result.stderr.startswith("trellis:")
    assert name in result.stderr
    assert "Traceback" not in result.stderr


def test_restart_skips_a_corrupt_record_and_notes_it_in_the_new_run(
    target: Path, fake_clo: Callable[[str], None]
) -> None:
    fake_clo("halt")
    first = start_run(target)
    status_when(target, lambda s: s.state == "halted")
    name = corrupt(target)

    second = restart_run(target)

    assert second.previous_run_id == first.run_id
    assert second.skipped_records == (name,)
