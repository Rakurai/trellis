"""A fork that cannot complete says why and changes nothing, through real routes, real Git and real files, with the
engine a substitute process.

The causes are told apart by kind (see `fork_support`): an unknown attempt and a running attempt are covered in
`test_fork_result`. Here: an unreadable run config version commit and an unreadable or too short source log when the
position needs it. Each leaves every file and ref byte-identical and shows no fork, and the same request works once the
cause is repaired. Damage the position does not reach is not a cause.
"""

import logging
from pathlib import Path

import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from fake_agent import FakeAgent
from fork_support import (
    edit_record,
    error_of,
    finish_attempt,
    fork_id_for,
    get_fork,
    integration_log,
    post_fork,
    refs_of,
    snapshot,
    state_dir,
)
from position_support import at_revision, converse

RAW = ("Errno", "fatal:", "bad object", "ValidationError", "validation error", "Traceback")


def state_of(project: Path) -> tuple[object, object]:
    return snapshot(state_dir(project)), refs_of(project)


def assert_no_raw_text(message: str, caplog: pytest.LogCaptureFixture, project: Path) -> None:
    assert not any(text in message for text in RAW) and str(project) not in message
    assert not any(text in caplog.text for text in RAW)
    assert all(record.exc_info is None for record in caplog.records)


def test_a_run_config_version_whose_commit_cannot_be_read_names_that_cause_and_changes_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        edit_record(baseline, attempt_id, lambda body: body.update(run_config_version="0" * 40))
        before = state_of(baseline.path)
        caplog.set_level(logging.DEBUG)
        caplog.clear()

        refused = post_fork(studio, "request-0001", attempt_id)

        status, kind, message = error_of(refused)
        assert (status, kind) == (422, "fork_run_config_unreadable")
        assert_no_raw_text(message, caplog, baseline.path)
        assert state_of(baseline.path) == before
        assert error_of(get_fork(studio, fork_id_for("request-0001")))[:2] == (404, "fork_not_found")

        edit_record(baseline, attempt_id, lambda body: body.update(run_config_version=version))
        assert post_fork(studio, "request-0001", attempt_id).status_code == 200


def test_a_source_log_that_cannot_be_read_where_the_position_reaches_fails_and_changes_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        converse(studio, agent, 1, "First")
        attempt_id = finish_attempt(studio, engine, version)
    log = integration_log(baseline.path)
    good = log.read_bytes()
    lines = good.splitlines(keepends=True)
    log.write_bytes(lines[0] + b"this line is no turn log record\n" + b"".join(lines[2:]))
    with open_studio(baseline.path, engine) as reopened:
        before = state_of(baseline.path)
        caplog.set_level(logging.DEBUG)
        caplog.clear()

        refused = post_fork(reopened, "request-0001", attempt_id)

        status, kind, message = error_of(refused)
        assert (status, kind) == (500, "fork_source_log_unreadable")
        assert_no_raw_text(message, caplog, baseline.path)
        assert state_of(baseline.path) == before
        assert error_of(get_fork(reopened, fork_id_for("request-0001")))[:2] == (404, "fork_not_found")

        log.write_bytes(good)
        assert post_fork(reopened, "request-0001", attempt_id).status_code == 200


def test_damage_in_the_source_log_that_the_position_does_not_reach_is_not_a_cause(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        converse(studio, agent, 1, "First")
        attempt_id = finish_attempt(studio, engine, version)
        converse(studio, agent, 2, "Second")
    with integration_log(baseline.path).open("ab") as log:
        log.write(b"this line is no turn log record\n")

    with open_studio(baseline.path, engine) as reopened:
        shown = post_fork(reopened, "request-0001", attempt_id)

    assert shown.status_code == 200
    assert shown.json()["prefix"]["records"] == 4


def test_a_position_beyond_the_source_log_is_refused_and_changes_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        converse(studio, agent, 1, "First")
        attempt_id = finish_attempt(studio, engine, version)
        edit_record(baseline, attempt_id, lambda body: body.update(conversation_position=at_revision(9)))
        before = state_of(baseline.path)

        refused = post_fork(studio, "request-0001", attempt_id)

        assert error_of(refused)[:2] == (500, "fork_source_log_unreadable")
        assert state_of(baseline.path) == before
