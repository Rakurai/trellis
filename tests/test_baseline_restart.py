"""Surviving a restart and showing an interrupted attempt (slice #109, R1-R7), through real routes. The substitute
engine is a separate process that outlives each studio; a studio is closed and reopened with `open_studio`.

Wire contract (Pydantic owns it). `state` gains a terminal value, `interrupted`, beside `running` and `complete`. An
interrupted attempt has `progress` null and a `result` of the same shape as a complete attempt's, built from what the
engine finished: a slot it finished is kept with its status, scores and retained image, and every other declared slot is
`missing`. The result's `evaluation_version` is the one the approved run config declares, because no manifest reported
one (as in A8). Qualification is derived as for any result, so a check over a missing slot is `unverified`
(`missing_evidence`) and the result does not qualify. Approving the same version again returns the interrupted attempt.
It is terminal, so it does not hold the branch, and it is never relaunched.

Assumptions (PROVISIONAL, all of them kept at the adapter; none is stated by docs/model.md or the spec):

- A10. While it runs, the engine records each output it has finished in `status.json` as `outputs`, a list of manifest
  output entries in the shape of A5, in the order they finished. With no manifest, that is the only durable evidence of
  what a run that died finished. The substitute engine documents the same.
- A11. Identity of the engine process is its process id together with the operating system's start time of that
  process. The attempt record keeps both, as `engine.process_id` and `engine.process_started_at` (an aware ISO 8601
  instant). A process id that is held by a process with another start time is not the engine, and neither is a
  process that has ended, including one that has ended but is not yet reaped.
- A12. The report is read after the process is observed gone, never before. A manifest decides finished whatever the
  process is doing, and a terminal `failed` status with no manifest is a run that ended without output (A9) whatever the
  process is doing. Only a run with neither, whose process is gone, is interrupted. A malformed status or manifest is a
  typed failure while the process is alive; when the process is gone it is interrupted with no outputs (slice #138).
"""

import json
import logging
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from baseline_support import (
    EVALUATION_VERSION,
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    batch_config,
    complete_run_config,
    open_studio,
    wait_until,
)
from substitute_engine import SCORES, fake_png
from test_baseline_approval import approve
from test_baseline_qualification import at_least, check

ATTEMPT = "/api/project/attempts"
RUN_CONFIG = "/api/project/run-config"


def view(studio: TestClient, attempt_id: str) -> dict[str, Any]:
    body: dict[str, Any] = studio.get(f"{ATTEMPT}/{attempt_id}").json()
    return body


def await_state(studio: TestClient, attempt_id: str, state: str) -> dict[str, Any]:
    wait_until(lambda: view(studio, attempt_id)["state"] == state, f"the attempt to be {state}")
    return view(studio, attempt_id)


def await_status(run_dir: Path, **fields: object) -> None:
    def written() -> bool:
        try:
            status = json.loads((run_dir / "status.json").read_text())
        except (FileNotFoundError, ValueError):
            return False
        return all(status.get(key) == value for key, value in fields.items())

    wait_until(written, f"the engine's status {fields}")


def started_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> tuple[str, Path, str]:
    """Approve, and return the attempt id, the engine's run directory and its run id once it reports running."""
    attempt_id = approve(studio, version).json()["attempt_id"]
    wait_until(
        lambda: engine.launch_count() > 0 and any(i.run_id == attempt_id for i in engine.invocations()),
        "the attempt's engine launch",
    )
    run_dir = next(i.run_dir for i in engine.invocations() if i.run_id == attempt_id)
    await_status(run_dir, state="running")
    return attempt_id, run_dir, attempt_id


def record_of(baseline: BaselineProject, attempt_id: str) -> Path:
    return baseline.path / ".git" / "trellis-studio" / "attempts" / attempt_id / "attempt.json"


def reasons(attempt: dict[str, Any]) -> list[tuple[str, str | None, str]]:
    return [(r["check_id"], r["slot_id"], r["cause"]) for r in attempt["result"]["qualification"]["reasons"]]


def test_a_restart_while_the_engine_runs_shows_the_same_attempt_and_its_progress_and_launches_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        attempt_id, _, _ = started_attempt(first, engine, version)

    with open_studio(baseline.path, engine) as reopened:
        shown = view(reopened, attempt_id)

        assert shown["attempt_id"] == attempt_id
        assert shown["state"] == "running"
        assert shown["progress"] == {"completed": 0, "total": 1}
        assert shown["result"] is None
        assert approve(reopened, version).json()["attempt_id"] == attempt_id
        assert engine.launch_count() == 1

        engine.release_render()
        finished = await_state(reopened, attempt_id, "complete")

    assert finished["result"]["slots"][0]["status"] == "scored"
    assert engine.launch_count() == 1


@pytest.mark.parametrize("lingers", [False, True])
def test_an_engine_that_finishes_while_the_studio_is_offline_shows_its_retained_result_on_the_first_read(
    baseline: BaselineProject, engine: SubstituteEngine, lingers: bool
) -> None:
    if lingers:
        engine.linger_after_finishing()
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        attempt_id, run_dir, run_id = started_attempt(first, engine, version)
    engine.release_render()
    await_status(run_dir, state="succeeded")
    if not lingers:
        assert engine.await_exit(run_id) == 0

    with open_studio(baseline.path, engine) as reopened:
        shown = view(reopened, attempt_id)
        image = reopened.get(shown["result"]["slots"][0]["image"]["url"])

    assert shown["state"] == "complete"
    assert shown["progress"] is None
    assert shown["result"]["slots"] == [
        {
            "slot_id": "output-1",
            "index": 1,
            "status": "scored",
            "scores": SCORES,
            "image": {"kind": "available", "url": f"{ATTEMPT}/{attempt_id}/outputs/output-1/image"},
        }
    ]
    assert [(v["check_id"], v["verdict"]) for v in shown["result"]["verdicts"]] == [("aesthetic-floor", "passed")]
    assert shown["result"]["qualification"] == {"qualifies": True, "reasons": []}
    assert image.content == fake_png(1234)
    assert engine.launch_count() == 1
    if lingers:
        engine.release_exit()
        assert engine.await_exit(run_id) == 0  # it ended by itself and nothing signalled it


@pytest.mark.parametrize("studio_is_open", [True, False])
def test_an_engine_that_is_gone_before_any_terminal_report_is_interrupted_and_never_relaunched(
    baseline: BaselineProject, engine: SubstituteEngine, studio_is_open: bool
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        attempt_id, run_dir, run_id = started_attempt(first, engine, version)
        if studio_is_open:
            engine.kill(run_id)
            seen = await_state(first, attempt_id, "interrupted")
    if not studio_is_open:
        engine.kill(run_id)
    engine.await_exit(run_id)

    with open_studio(baseline.path, engine) as reopened:
        shown = view(reopened, attempt_id)
        again = approve(reopened, version)
        config = reopened.get(RUN_CONFIG).json()

    assert shown["state"] == "interrupted"
    assert shown["attempt_id"] == attempt_id
    assert shown["progress"] is None
    assert shown["result"]["evaluation_version"] == EVALUATION_VERSION
    assert shown["result"]["slots"] == [{"slot_id": "output-1", "index": 1, "status": "missing"}]
    assert shown["result"]["qualification"]["qualifies"] is False
    assert reasons(shown) == [("aesthetic-floor", "output-1", "missing_evidence")]
    assert [v["verdict"] for v in shown["result"]["verdicts"]] == ["unverified"]
    assert again.status_code == 200
    assert again.json() == shown
    assert config["attempt_id"] == attempt_id and config["can_approve"] is False
    if studio_is_open:
        assert seen == shown
    assert engine.launch_count() == 1
    assert run_dir.exists()


def test_a_run_that_ended_failed_with_no_output_is_complete_with_missing_slots_and_not_interrupted(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(ending="failed")
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        attempt_id, run_dir, run_id = started_attempt(first, engine, version)
    engine.release_render()
    await_status(run_dir, state="failed")
    assert engine.await_exit(run_id) == 0

    with open_studio(baseline.path, engine) as reopened:
        shown = view(reopened, attempt_id)

    assert shown["state"] == "complete"
    assert [slot["status"] for slot in shown["result"]["slots"]] == ["missing"]


def test_a_manifest_decides_finished_even_when_the_status_still_says_running_and_the_process_is_gone(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(ending="manifest_then_crash")
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        attempt_id, run_dir, run_id = started_attempt(first, engine, version)
    engine.release_render()
    wait_until(lambda: (run_dir / "manifest.json").exists(), "the engine's manifest")
    engine.release_exit()
    assert engine.await_exit(run_id) == 1

    with open_studio(baseline.path, engine) as reopened:
        shown = view(reopened, attempt_id)

    assert json.loads((run_dir / "status.json").read_text())["state"] == "running"
    assert shown["state"] == "complete"
    assert [slot["status"] for slot in shown["result"]["slots"]] == ["scored"]


def test_an_interrupted_batch_keeps_the_outputs_the_engine_finished_and_shows_the_rest_missing(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(3, monkeypatch)
    engine.report(crash_after=2)
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as first:
        attempt_id, run_dir, run_id = started_attempt(first, engine, version)
        engine.release_render()
        await_status(run_dir, state="running", completed=2)
        engine.release_exit()
        assert engine.await_exit(run_id) == 1

    with open_studio(baseline.path, engine) as reopened:
        shown = view(reopened, attempt_id)
        shutil.rmtree(run_dir)
        after = view(reopened, attempt_id)
        slots = shown["result"]["slots"]
        kept = [reopened.get(slot["image"]["url"]).content for slot in slots[:2]]

    assert shown["state"] == "interrupted"
    assert after == shown
    assert [(s["slot_id"], s["index"], s["status"]) for s in slots] == [
        ("output-1", 1, "scored"),
        ("output-2", 2, "scored"),
        ("output-3", 3, "missing"),
    ]
    assert slots[0]["scores"] == SCORES
    assert slots[2] == {"slot_id": "output-3", "index": 3, "status": "missing"}
    assert kept == [fake_png(11), fake_png(22)]
    verdicts = {v["slot_id"]: v["verdict"] for v in shown["result"]["verdicts"]}
    assert verdicts == {"output-1": "passed", "output-2": "passed", "output-3": "unverified"}
    assert shown["result"]["qualification"]["qualifies"] is False
    assert reasons(shown) == [("floor", "output-3", "missing_evidence")]
    assert engine.launch_count() == 1


def test_an_interrupted_attempt_that_finished_every_output_qualifies_from_that_evidence_and_says_interrupted(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    """Slice #120, R7: the engine died after finishing its output and before its manifest; the state stays
    `interrupted` and the verdict is the one the finished evidence gives."""
    engine.report(crash_after=1)
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        attempt_id, run_dir, run_id = started_attempt(first, engine, version)
        engine.release_render()
        await_status(run_dir, state="running", completed=1)
        engine.release_exit()
        assert engine.await_exit(run_id) == 1

    with open_studio(baseline.path, engine) as reopened:
        shown = view(reopened, attempt_id)

    assert shown["state"] == "interrupted"
    assert [slot["status"] for slot in shown["result"]["slots"]] == ["scored"]
    assert shown["result"]["qualification"] == {"qualifies": True, "reasons": []}
    assert [v["verdict"] for v in shown["result"]["verdicts"]] == ["passed"]


def test_an_aggregate_check_of_an_interrupted_attempt_stays_unverified_because_no_aggregates_were_reported(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(crash_after=1)
    checks = [
        check("floor", "aesthetic", at_least(0.5)),
        check("median", "aesthetic", at_least(0.5), scope="aggregate"),
    ]
    version = baseline.commit(complete_run_config(evaluation={"version": EVALUATION_VERSION, "checks": checks}))
    with open_studio(baseline.path, engine) as first:
        attempt_id, run_dir, run_id = started_attempt(first, engine, version)
        engine.release_render()
        await_status(run_dir, state="running", completed=1)
        engine.release_exit()
        assert engine.await_exit(run_id) == 1

    with open_studio(baseline.path, engine) as reopened:
        shown = view(reopened, attempt_id)

    assert shown["state"] == "interrupted"
    assert shown["result"]["qualification"]["qualifies"] is False
    assert reasons(shown) == [("median", None, "missing_evidence")]


def test_a_different_process_that_reuses_the_engines_process_id_does_not_keep_the_attempt_running(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        attempt_id, _, run_id = started_attempt(first, engine, version)
        engine.kill(run_id)
    engine.await_exit(run_id)
    stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        record = json.loads(record_of(baseline, attempt_id).read_text())
        record["engine"]["process_id"] = stranger.pid
        record["engine"]["process_started_at"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
        record_of(baseline, attempt_id).write_text(json.dumps(record))

        with open_studio(baseline.path, engine) as reopened:
            shown = view(reopened, attempt_id)

        assert shown["state"] == "interrupted"
        assert stranger.poll() is None  # the process that holds the number was never signalled
    finally:
        stranger.kill()
        stranger.wait(timeout=10)


def test_a_slow_engine_that_is_still_alive_is_never_interrupted_however_long_its_status_stays_unchanged(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        attempt_id, run_dir, _ = started_attempt(first, engine, version)
    stale_status = (run_dir / "status.json").read_text()

    for _ in range(3):
        with open_studio(baseline.path, engine) as reopened:
            assert view(reopened, attempt_id)["state"] == "running"
    assert (run_dir / "status.json").read_text() == stale_status
    assert engine.launch_count() == 1
    engine.release_render()
    with open_studio(baseline.path, engine) as last:
        await_state(last, attempt_id, "complete")


def test_an_interrupted_attempt_does_not_hold_the_branch_and_recovery_signals_no_other_process(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Path
) -> None:
    first_version = baseline.commit()
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    stray = engine.launch_stray(tmp_path / "another-run", "another-run")
    try:
        engine.await_launches(1)
        with open_studio(baseline.path, engine) as studio:
            attempt_id, run_dir, run_id = started_attempt(studio, engine, first_version)
            engine.kill(run_id)
            interrupted = await_state(studio, attempt_id, "interrupted")
            second_version = baseline.commit(complete_run_config(budget={"seeds": [99], "output_count": 1}))

            later = approve(studio, second_version)

            assert later.status_code == 200
            assert later.json()["attempt_id"] != attempt_id
            assert approve(studio, first_version).json() == interrupted
        assert bystander.poll() is None
        assert stray.poll() is None
        engine.release_render()
        assert stray.wait(timeout=30) == 0  # it finished by itself, so nothing signalled it
        assert run_dir.exists()
    finally:
        bystander.kill()
        bystander.wait(timeout=10)
        if stray.poll() is None:
            stray.kill()
            stray.wait(timeout=10)


def test_a_record_less_attempt_directory_is_reported_once_by_name_and_ignored_and_its_engine_is_left_alone(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    version = baseline.commit()
    orphan = baseline.path / ".git" / "trellis-studio" / "attempts" / "0123456789abcdef0123456789abcdef"
    stray = engine.launch_stray(orphan / "run", "orphaned-run")
    try:
        engine.await_launches(1)
        with caplog.at_level(logging.INFO, logger="trellis_studio"), open_studio(baseline.path, engine) as studio:
            approved = approve(studio, version)
            attempt_id = approved.json()["attempt_id"]
            engine.await_launches(2)
            for _ in range(3):
                view(studio, attempt_id)
                studio.get(RUN_CONFIG)
            unknown = studio.get(f"{ATTEMPT}/{orphan.name}")
            assert stray.poll() is None
            engine.release_render()
            finished = await_state(studio, attempt_id, "complete")

        assert approved.status_code == 200
        assert unknown.status_code == 404
        assert finished["result"]["slots"][0]["status"] == "scored"
        assert stray.wait(timeout=30) == 0  # it finished by itself and nothing signalled it
        assert orphan.is_dir()
        assert len([r for r in caplog.records if orphan.name in r.getMessage()]) == 1
        assert engine.launch_count() == 2
    finally:
        if stray.poll() is None:
            stray.kill()
            stray.wait(timeout=10)
