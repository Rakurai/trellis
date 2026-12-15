"""A branch is released when its engine died leaving an unreadable report (slice #138, R1-R3), through real routes and
real Git, with the substitute engine as a separate process and killed. No real render.

The wire contract is unchanged: an attempt whose engine process is gone and whose `status.json` or `manifest.json` is
malformed or unreadable is recorded as `interrupted` exactly as one whose engine died with no report (slice #109):
`progress` null, a `result` in which every declared slot is `missing`, the evaluation version the approved run config
declares, no retained image, and no relaunch. The branch is released, so Approve and Run again judge it as any
interrupted attempt. Reading the attempt, reading the run config, Approve and Run again each reconcile it, so each is
tried as the first request to meet it. While the engine process is alive an unreadable report stays a typed failure
(`engine_report_malformed`, nothing recorded, still running), in tests/test_baseline_trust.py. Nothing the engine wrote
reaches a response, a record or a log; the log names the attempt and a fixed reason.
"""

import logging
from collections.abc import Callable

import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from test_baseline_restart import RUN_CONFIG, await_status
from test_baseline_trust import ATTEMPT, Surfaces, assert_trusted_values_absent, marker

GARBAGE = f'{{"state": "{marker("engine-garbage")}", "outputs": [ {marker("x")}'


@pytest.mark.parametrize("damaged", ["status.json", "manifest.json"])
@pytest.mark.parametrize("first_request", ["attempt", "run_config", "approve", "run_again"])
def test_an_engine_that_died_leaving_an_unreadable_report_is_interrupted_and_releases_the_branch(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    caplog: pytest.LogCaptureFixture,
    damaged: str,
    first_request: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        attempt_id = seen.approve(version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        await_status(launch.run_dir, state="running")
        engine.kill(attempt_id)
        engine.await_exit(attempt_id)
        (launch.run_dir / damaged).write_text(GARBAGE)

        first: dict[str, Callable[[], int]] = {
            "attempt": lambda: seen.get(f"{ATTEMPT}/{attempt_id}").status_code,
            "run_config": lambda: seen.get(RUN_CONFIG).status_code,
            "approve": lambda: seen.approve(version).status_code,
            "run_again": lambda: seen.run_again(attempt_id).status_code,
        }
        assert first[first_request]() == 200
        shown = seen.get(f"{ATTEMPT}/{attempt_id}").json()
        config = seen.get(RUN_CONFIG).json()
        approved_again = seen.approve(version)

    assert shown["state"] == "interrupted"
    assert shown["progress"] is None
    assert shown["result"]["slots"] == [{"slot_id": "output-1", "index": 1, "status": "missing"}]
    assert shown["result"]["qualification"]["qualifies"] is False
    assert approved_again.status_code == 200
    if first_request == "run_again":
        assert config["attempt_id"] != attempt_id  # the successor is now the latest
        launched = engine.await_launches(2)
        assert {i.run_id for i in launched} == {attempt_id, config["attempt_id"]}
        engine.release_render()  # let the successor finish rather than leave it waiting
    else:
        assert config["attempt_id"] == attempt_id and config["can_approve"] is False
        assert config["can_run_again"] is True
        assert engine.launch_count() == 1  # nothing relaunched it
    assert any(attempt_id in r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING)
    assert_trusted_values_absent(seen, baseline.path, caplog.text, [attempt_id])


def test_run_again_after_an_unreadable_report_runs_a_new_attempt_to_completion(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        first = seen.approve(version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        await_status(launch.run_dir, state="running")
        engine.kill(first)
        engine.await_exit(first)
        (launch.run_dir / "status.json").write_text(GARBAGE)

        second = seen.run_again(first).json()["attempt_id"]
        engine.await_launches(2)
        engine.release_render()
        finished = seen.await_state(second, "complete")

    assert second != first
    assert [slot["status"] for slot in finished["result"]["slots"]] == ["scored"]
