"""The engine adapter reads an unreadable report from an engine that is gone (slice #138, R1-R4, A12), against the real
substitute engine process where a process is needed.

The interface these tests fix, all of it in the adapter module and nothing new in its signatures: `read(run)` returns
`Interrupted(outputs=())` when the process identified by `run.process` is gone (it does not exist, it is a zombie, or
its id is held by a process with another start time) and the engine's status or manifest is malformed or unreadable.
That holds whatever else the files say: outputs the status records as finished are not kept when the report is
unreadable, because a malformed report cannot be told from a partly written one. While the process is alive the same
files still raise `MalformedReport` (tests/test_engine_adapter.py, tests/test_engine_adapter_liveness.py), and a
manifest that reads decides the report whatever the process is doing.

R3: the adapter's log line for this case names the run id and a fixed reason, never what the file held.
"""

import asyncio
import json
import logging
import os
import signal
import sys
from pathlib import Path

import pytest

from baseline_support import SubstituteEngine, gone_identity, identity_of_another_start, wait_until
from test_engine_adapter import MALFORMED_REPORTS, request, write_report
from test_engine_adapter_liveness import recorded, reported
from trellis_studio.engine_adapter import EngineAdapter, Interrupted, LaunchedRun

ENGINE_TEXT = "ENGINE-FREE-TEXT-9c2d"


@pytest.mark.parametrize(("status", "manifest"), MALFORMED_REPORTS)
def test_a_malformed_status_or_manifest_of_a_process_that_is_gone_is_interrupted_with_no_outputs(
    tmp_path: Path, status: str | None, manifest: str | None
) -> None:
    run_dir = write_report(tmp_path, status, manifest)

    report = asyncio.run(EngineAdapter([sys.executable]).read(LaunchedRun("run-1", run_dir, gone_identity())))

    assert report == Interrupted(outputs=())


@pytest.mark.parametrize(("status", "manifest"), MALFORMED_REPORTS)
def test_a_process_id_held_by_a_process_with_another_start_time_is_gone_for_an_unreadable_report_too(
    tmp_path: Path, status: str | None, manifest: str | None
) -> None:
    run_dir = write_report(tmp_path, status, manifest)

    run = LaunchedRun("run-1", run_dir, identity_of_another_start())

    report = asyncio.run(EngineAdapter([sys.executable]).read(run))

    assert report == Interrupted(outputs=())


def test_a_killed_engine_whose_status_is_unreadable_is_interrupted_with_no_outputs(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    adapter = EngineAdapter(engine.command)
    status = tmp_path / "run" / "status.json"

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path / "run"))
        wait_until(lambda: status.exists(), "the engine's first status")
        os.kill(run.process.pid, signal.SIGKILL)
        status.write_text(f'{{"state": "running", "outputs": [ {ENGINE_TEXT}')
        assert await reported(adapter, run, Interrupted) == Interrupted(outputs=())

    asyncio.run(scenario())


def test_a_killed_engine_whose_manifest_is_unreadable_keeps_none_of_the_outputs_its_status_recorded(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    engine.report(crash_after=1)
    adapter = EngineAdapter(engine.command)
    run_dir = tmp_path / "run"

    async def scenario() -> None:
        run = await adapter.launch(request(run_dir))
        engine.release_render()
        wait_until(lambda: recorded(run_dir / "status.json") == 1, "one output recorded")
        assert json.loads((run_dir / "status.json").read_text())["outputs"][0]["status"] == "scored"
        os.kill(run.process.pid, signal.SIGKILL)
        os.waitpid(run.process.pid, 0)  # the engine is our child: reaping it leaves the process wholly gone
        (run_dir / "manifest.json").write_text(f'{{"evaluation_version": {ENGINE_TEXT}')
        assert await reported(adapter, run, Interrupted) == Interrupted(outputs=())

    asyncio.run(scenario())


def test_the_log_for_an_unreadable_report_of_a_gone_process_names_the_run_and_repeats_none_of_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    run_dir = write_report(tmp_path, f'{{"state": "{ENGINE_TEXT}", "outputs": [ {ENGINE_TEXT}', None)

    with caplog.at_level(logging.DEBUG):
        report = asyncio.run(EngineAdapter([sys.executable]).read(LaunchedRun("run-1", run_dir, gone_identity())))

    assert report == Interrupted(outputs=())
    assert any("run-1" in r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING)
    assert ENGINE_TEXT not in caplog.text
    assert str(run_dir) not in caplog.text
